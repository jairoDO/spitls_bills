from uuid import uuid4

from django.db import models


class Bill(models.Model):
    class TaxTreatment(models.TextChoices):
        INCLUDED = "included", "Included in item prices"
        ADDED = "added", "Added after discount"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    receipt_text = models.TextField()
    chat_text = models.TextField()
    proposal = models.JSONField(default=dict)
    model_name = models.CharField(max_length=150, blank=True)
    extraction_issue = models.CharField(max_length=200, blank=True)
    confirmed_at = models.DateTimeField(null=True)
    discount_cents = models.PositiveIntegerField(default=0)
    tax_cents = models.PositiveIntegerField(default=0)
    tax_treatment = models.CharField(max_length=8, choices=TaxTreatment, default=TaxTreatment.INCLUDED)
    total_cents = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True)


class Participant(models.Model):
    bill = models.ForeignKey(Bill, related_name="participants", on_delete=models.CASCADE)
    name = models.CharField(max_length=80)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["bill", "name"], name="unique_bill_participant"),
        ]


class LineItem(models.Model):
    bill = models.ForeignKey(Bill, related_name="items", on_delete=models.CASCADE)
    name = models.CharField(max_length=120)
    price_cents = models.PositiveIntegerField()
    discounted_cents = models.PositiveIntegerField()

    class Meta:
        ordering = ["pk"]


class Consumption(models.Model):
    item = models.ForeignKey(LineItem, related_name="consumptions", on_delete=models.CASCADE)
    participant = models.ForeignKey(Participant, related_name="consumptions", on_delete=models.CASCADE)
    share_cents = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["item", "participant"], name="unique_item_consumer"),
        ]


class Payment(models.Model):
    participant = models.ForeignKey(Participant, related_name="payments", on_delete=models.CASCADE)
    amount_cents = models.PositiveIntegerField()
    evidence = models.TextField(blank=True)
