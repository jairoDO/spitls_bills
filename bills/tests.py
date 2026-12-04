import json
from unittest.mock import patch

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .extraction import ExtractionError
from .models import Bill, Consumption, Payment
from .settlement import allocate, settlement_rows, transfers


class BillFlowTests(TestCase):
    def setUp(self):
        examples = settings.BASE_DIR / "examples"
        self.receipt = (examples / "demo-receipt.txt").read_bytes()
        self.chat = (examples / "demo-chat.md").read_text(encoding="utf-8")
        self.reviewed = json.loads((examples / "dinner-reviewed.json").read_text(encoding="utf-8"))

    def upload(self, **options):
        return self.client.post(reverse("intake"), {
            "receipt": SimpleUploadedFile("receipt.txt", self.receipt),
            "chat": self.chat,
        }, **options)

    @patch("bills.views.extract_proposal")
    def test_browser_analysis_returns_review_url(self, extract):
        extract.return_value = self.reviewed
        for action in (lambda: self.upload(HTTP_ACCEPT="application/json"),
                       lambda: self.client.post(reverse("sample"), HTTP_ACCEPT="application/json")):
            response = action()
            self.assertEqual(response.status_code, 201)
            review = self.client.get(response.json()["review_url"])
            self.assertContains(review, "Editable draft")
        self.assertEqual(extract.call_count, 2)

    @patch("bills.views.extract_proposal")
    def test_browser_analysis_returns_validation_errors(self, extract):
        response = self.client.post(reverse("intake"), {
            "receipt": SimpleUploadedFile("receipt.pdf", self.receipt),
            "chat": self.chat,
        }, HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 422)
        self.assertIn("Upload a .txt receipt", response.json()["errors"]["receipt"][0]["message"])
        extract.assert_not_called()

    @patch("bills.views.extract_proposal")
    def test_upload_review_and_confirm(self, extract):
        extract.return_value = self.reviewed
        upload = self.upload()
        self.assertEqual(upload.status_code, 302)
        bill = Bill.objects.get()
        self.assertEqual(extract.call_count, 1)
        self.assertIsNone(bill.confirmed_at)
        self.assertFalse(Payment.objects.exists())
        review_page = self.client.get(upload.url)
        self.assertContains(review_page, "Editable draft")
        self.assertIn('"people": [', review_page.context["form"]["details"].value())
        posted = {"details": json.dumps(self.reviewed)}
        result = self.client.post(upload.url, posted, follow=True)
        bill.refresh_from_db()
        self.assertEqual(bill.total_cents, 9774)
        self.assertEqual(bill.tax_cents, 889)
        self.assertEqual(bill.tax_treatment, Bill.TaxTreatment.INCLUDED)
        self.assertEqual(Consumption.objects.count(), 17)
        self.assertContains(result, "Dinner settlement")
        self.assertContains(result, "Included tax €8.89")
        rows = settlement_rows(bill)
        self.assertEqual([row["share"] for row in rows], [2001, 1710, 1559, 2225, 2279])
        self.assertEqual(sum(row["share"] for row in rows), 9774)
        self.assertEqual(rows[0]["paid"], 9774)
        self.assertEqual(list(transfers(rows)), [
            ("Luis", "Ana", 1710), ("Marta", "Ana", 1559),
            ("Pablo", "Ana", 2225), ("Sara", "Ana", 2279),
        ])
        self.client.post(upload.url, posted)
        self.assertEqual(Payment.objects.count(), 1)

    @patch("bills.views.extract_proposal", side_effect=ExtractionError("Ollama unavailable."))
    def test_manual_review_when_model_is_unavailable(self, extract):
        upload = self.upload()
        response = self.client.get(upload.url)
        self.assertContains(response, "Ollama unavailable.")
        self.assertContains(response, "Group chat")
        self.assertEqual(Bill.objects.get().proposal["total_cents"], 9774)

    @patch("bills.views.extract_proposal")
    def test_reject_unreconciled_payments(self, extract):
        extract.return_value = self.reviewed
        upload = self.upload()
        self.reviewed["payments"][0]["amount_cents"] = 9773
        result = self.client.post(upload.url, {"details": json.dumps(self.reviewed)})
        self.assertContains(result, "Confirmed payments must add up")
        self.assertIsNone(Bill.objects.get().confirmed_at)
        self.assertFalse(Payment.objects.exists())

    def test_reject_unsupported_upload(self):
        response = self.client.post(reverse("intake"), {
            "receipt": SimpleUploadedFile("receipt.pdf", self.receipt),
            "chat": self.chat,
        })
        self.assertContains(response, "Upload a .txt receipt")
        self.assertFalse(Bill.objects.exists())

    def test_allocate_handles_remainders_stably(self):
        self.assertEqual(allocate(585, [1, 1, 1, 1]), [147, 146, 146, 146])
        self.assertEqual(allocate(0, [0, 0]), [0, 0])

    def test_added_tax_is_allocated_once_after_discount(self):
        bill = Bill.objects.create(receipt_text="TOTAL 9.90", chat_text="Ana paid €9.90.")
        proposal = {
            "people": ["Ana", "Luis"],
            "items": [{"name": "Dinner", "price_cents": 1000, "consumers": ["Ana", "Luis"]}],
            "discount_cents": 100,
            "tax_cents": 90,
            "tax_treatment": "added",
            "total_cents": 990,
            "payments": [{"person": "Ana", "amount_cents": 990}],
        }
        result = self.client.post(
            reverse("review", args=[bill.pk]), {"details": json.dumps(proposal)}, follow=True,
        )
        bill.refresh_from_db()
        self.assertEqual(bill.tax_treatment, Bill.TaxTreatment.ADDED)
        self.assertContains(result, "Added tax €0.90")
        self.assertEqual(list(transfers(settlement_rows(bill))), [("Luis", "Ana", 495)])

    def test_review_cannot_charge_printed_included_tax_again(self):
        bill = Bill.objects.create(receipt_text=self.receipt.decode(), chat_text=self.chat)
        self.reviewed["tax_treatment"] = "added"
        response = self.client.post(reverse("review", args=[bill.pk]), {"details": json.dumps(self.reviewed)})
        self.assertContains(response, "The uploaded receipt shows 889 cents of included tax.")
        self.assertFalse(Payment.objects.exists())

    @patch("bills.views.extract_proposal")
    def test_reviewed_example_opens_without_ollama(self, extract):
        response = self.client.post(reverse("reviewed_sample"), follow=True)
        self.assertContains(response, "Review the dinner")
        self.assertEqual(Bill.objects.get().proposal["tax_cents"], 889)
        self.assertIsNone(Bill.objects.get().confirmed_at)
        extract.assert_not_called()
