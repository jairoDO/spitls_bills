import re
from collections import deque

from django.db import transaction
from django.utils import timezone

from .models import Bill, Consumption, LineItem, Participant, Payment


class InvalidBill(ValueError):
    pass


def _rows(data, key, maximum, allow_empty=False):
    rows = data.get(key)
    if not isinstance(rows, list) or len(rows) > maximum or (not rows and not allow_empty):
        raise InvalidBill(f"{key} must be a list with at most {maximum} entries.")
    return rows


def _text(value, label, maximum, optional=False):
    if not isinstance(value, str) or len(value) > maximum or (not value.strip() and not optional):
        raise InvalidBill(f"{label} must be text of at most {maximum} characters.")
    return value.strip()


def _cents(value, label):
    if type(value) is not int or not 0 <= value <= 100_000_000:
        raise InvalidBill(f"{label} must be a nonnegative integer number of cents.")
    return value


def receipt_total(text):
    match = re.search(r"^\s*TOTAL[ \t]+(?:€[ \t]*)?(\d[\d,.]*[,.]\d{2})[ \t]*€?[ \t]*$", text, re.I | re.M)
    return int(re.sub(r"[,.]", "", match[1])) if match else None


def receipt_included_tax(text):
    match = re.search(
        r"^[ \t]*(?:IVA|VAT|TAX)[ \t]+[^\n]*?\b(?:incluid[oa]|included)[ \t]+"
        r"(?:€[ \t]*)?(\d[\d,.]*[,.]\d{2})[ \t]*€?[ \t]*$",
        text, re.I | re.M,
    )
    return int(re.sub(r"[,.]", "", match[1])) if match else None


def validate_proposal(data, receipt_text):
    if not isinstance(data, dict):
        raise InvalidBill("Enter a JSON object.")
    people = [_text(name, "Participant name", 80) for name in _rows(data, "people", 30)]
    if len({name.casefold() for name in people}) != len(people):
        raise InvalidBill("Participant names must be unique.")
    items = []
    for row in _rows(data, "items", 60):
        if not isinstance(row, dict):
            raise InvalidBill("Each item must be an object.")
        name = _text(row.get("name"), "Item name", 120)
        consumers = [_text(person, "Consumer name", 80) for person in _rows(row, "consumers", 30)]
        if not set(consumers).issubset(people) or len(set(consumers)) != len(consumers):
            raise InvalidBill(f"{name}: use distinct names from the people list.")
        # Use participant order to make rounding independent of the model's order.
        consumers = [person for person in people if person in consumers]
        items.append({"name": name, "price_cents": _cents(row.get("price_cents"), name), "consumers": consumers})
    discount = _cents(data.get("discount_cents"), "Discount")
    printed_included_tax = receipt_included_tax(receipt_text)
    tax = _cents(data.get("tax_cents", printed_included_tax or 0), "Tax")
    tax_treatment = data.get("tax_treatment", Bill.TaxTreatment.INCLUDED)
    if tax_treatment not in Bill.TaxTreatment.values:
        raise InvalidBill("Tax treatment must be 'included' or 'added'.")
    if printed_included_tax is not None and (tax_treatment != Bill.TaxTreatment.INCLUDED or tax != printed_included_tax):
        raise InvalidBill(f"The uploaded receipt shows {printed_included_tax} cents of included tax.")
    total = _cents(data.get("total_cents"), "Total")
    subtotal = sum(item["price_cents"] for item in items)
    if discount > subtotal:
        raise InvalidBill("The discount cannot exceed the item subtotal.")
    if tax_treatment == Bill.TaxTreatment.INCLUDED and tax > total:
        raise InvalidBill("Included tax cannot exceed the receipt total.")
    added_tax = tax if tax_treatment == Bill.TaxTreatment.ADDED else 0
    if added_tax and subtotal == discount:
        raise InvalidBill("Added tax needs a positive subtotal after discount.")
    if subtotal - discount + added_tax != total:
        raise InvalidBill("Item prices minus discount plus any added tax must equal the total.")
    printed_total = receipt_total(receipt_text)
    if printed_total is not None and printed_total != total:
        raise InvalidBill(f"The uploaded receipt shows a total of {printed_total} cents.")
    payments = []
    for row in _rows(data, "payments", 30, allow_empty=True):
        if not isinstance(row, dict):
            raise InvalidBill("Each payment must be an object.")
        person = _text(row.get("person"), "Payer name", 80)
        if person not in people:
            raise InvalidBill(f"Unknown payer: {person}.")
        payments.append({
            "person": person,
            "amount_cents": _cents(row.get("amount_cents"), f"Payment by {person}"),
            "evidence": _text(row.get("evidence", ""), "Payment evidence", 500, optional=True),
        })
    if sum(payment["amount_cents"] for payment in payments) != total:
        raise InvalidBill("Confirmed payments must add up to the receipt total.")
    return {
        "people": people, "items": items, "payments": payments,
        "discount_cents": discount, "tax_cents": tax, "tax_treatment": tax_treatment, "total_cents": total,
        "notes": _text(data.get("notes", ""), "Notes", 2000, optional=True),
    }


def allocate(amount, weights):
    """Allocate integer cents proportionally, breaking remainder ties by input order."""
    if not amount:
        return [0] * len(weights)
    denominator = sum(weights)
    portions = [divmod(amount * weight, denominator) for weight in weights]
    shares = [share for share, _ in portions]
    ranked = sorted(range(len(weights)), key=lambda index: -portions[index][1])
    for index in ranked[:amount - sum(shares)]:
        shares[index] += 1
    return shares


@transaction.atomic
def confirm_bill(bill, data):
    updated = Bill.objects.filter(pk=bill.pk, confirmed_at__isnull=True).update(
        confirmed_at=timezone.now(), discount_cents=data["discount_cents"],
        tax_cents=data["tax_cents"], tax_treatment=data["tax_treatment"],
        total_cents=data["total_cents"], notes=data["notes"],
    )
    if not updated:
        return
    people = {name: Participant.objects.create(bill=bill, name=name) for name in data["people"]}
    net_prices = allocate(data["total_cents"], [row["price_cents"] for row in data["items"]])
    for row, net_price in zip(data["items"], net_prices):
        item = LineItem.objects.create(
            bill=bill, name=row["name"], price_cents=row["price_cents"], discounted_cents=net_price,
        )
        names = row["consumers"]
        amounts = allocate(net_price, [1] * len(names))
        Consumption.objects.bulk_create([
            Consumption(item=item, participant=people[name], share_cents=amount)
            for name, amount in zip(names, amounts)
        ])
    Payment.objects.bulk_create([
        Payment(participant=people[row["person"]], amount_cents=row["amount_cents"], evidence=row["evidence"])
        for row in data["payments"]
    ])


def settlement_rows(bill):
    rows = []
    for person in bill.participants.prefetch_related("consumptions__item", "payments"):
        items = list(person.consumptions.all())
        payments = list(person.payments.all())
        share = sum(item.share_cents for item in items)
        paid = sum(payment.amount_cents for payment in payments)
        rows.append({
            "name": person.name, "items": items, "payments": payments,
            "share": share, "paid": paid, "owes": max(share - paid, 0), "receives": max(paid - share, 0),
        })
    return rows


def transfers(rows):
    debtors = deque((row["name"], row["owes"]) for row in rows if row["owes"])
    creditors = deque((row["name"], row["receives"]) for row in rows if row["receives"])
    while debtors and creditors:
        sender, owed = debtors.popleft()
        receiver, due = creditors.popleft()
        amount = min(owed, due)
        yield sender, receiver, amount
        if owed > amount:
            debtors.appendleft((sender, owed - amount))
        if due > amount:
            creditors.appendleft((receiver, due - amount))
