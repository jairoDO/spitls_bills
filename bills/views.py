import json

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .extraction import ExtractionError, extract_proposal
from .forms import IntakeForm, ReviewForm
from .models import Bill
from .settlement import (
    InvalidBill, confirm_bill, receipt_included_tax, receipt_total, settlement_rows, transfers, validate_proposal,
)


def create_draft(receipt, chat):
    try:
        proposal = extract_proposal(receipt, chat)
    except ExtractionError as exc:
        return Bill.objects.create(
            receipt_text=receipt, chat_text=chat, extraction_issue=str(exc),
            proposal={
                "people": [], "items": [], "discount_cents": 0,
                "tax_cents": receipt_included_tax(receipt) or 0, "tax_treatment": "included",
                "total_cents": receipt_total(receipt) or 0, "payments": [], "notes": "",
            },
        )
    return Bill.objects.create(
        receipt_text=receipt, chat_text=chat, proposal=proposal, model_name=settings.OLLAMA_MODEL,
    )


def draft_response(request, bill):
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"review_url": reverse("review", kwargs={"bill_id": bill.pk})}, status=201)
    return redirect("review", bill_id=bill.pk)


@require_http_methods(["GET", "POST"])
def intake(request):
    if request.method == "POST":
        form = IntakeForm(request.POST, request.FILES)
        if form.is_valid():
            bill = create_draft(form.cleaned_data["receipt"], form.cleaned_data["chat"])
            return draft_response(request, bill)
        if request.headers.get("Accept") == "application/json":
            return JsonResponse({"errors": form.errors.get_json_data()}, status=422)
    else:
        form = IntakeForm()
    return render(request, "bills/intake.html", {"form": form})


def sample_sources():
    examples = settings.BASE_DIR / "examples"
    receipt = (examples / "demo-receipt.txt").read_text(encoding="utf-8")
    chat = (examples / "demo-chat.md").read_text(encoding="utf-8")
    return receipt, chat


@require_POST
def sample(request):
    receipt, chat = sample_sources()
    bill = create_draft(receipt, chat)
    return draft_response(request, bill)


@require_POST
def reviewed_sample(request):
    receipt, chat = sample_sources()
    source = settings.BASE_DIR / "examples" / "dinner-reviewed.json"
    proposal = json.loads(source.read_text(encoding="utf-8"))
    bill = Bill.objects.create(receipt_text=receipt, chat_text=chat, proposal=proposal)
    return redirect("review", bill_id=bill.pk)


@require_http_methods(["GET", "POST"])
def review(request, bill_id):
    bill = get_object_or_404(Bill, pk=bill_id)
    if bill.confirmed_at:
        return redirect("detail", bill_id=bill.pk)
    if request.method == "POST":
        form = ReviewForm(request.POST)
    else:
        proposal = {
            "tax_cents": receipt_included_tax(bill.receipt_text) or 0, "tax_treatment": "included",
            **bill.proposal,
        }
        form = ReviewForm(initial={"details": proposal})
    if request.method == "POST" and form.is_valid():
        try:
            reviewed = validate_proposal(form.cleaned_data["details"], bill.receipt_text)
        except InvalidBill as exc:
            form.add_error("details", str(exc))
        else:
            confirm_bill(bill, reviewed)
            return redirect("detail", bill_id=bill.pk)
    return render(request, "bills/review.html", {"bill": bill, "form": form})


@require_safe
def detail(request, bill_id):
    bill = get_object_or_404(Bill, pk=bill_id)
    if not bill.confirmed_at:
        return redirect("review", bill_id=bill.pk)
    rows = settlement_rows(bill)
    return render(request, "bills/detail.html", {"bill": bill, "rows": rows, "transfers": list(transfers(rows))})
