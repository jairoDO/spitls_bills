# Bill splitter — run and explain the MVP

## Run with Docker Compose

```bash
test -f .env || cp .env.example .env
docker compose up --build --wait
docker compose exec ollama sh -c 'ollama pull "$OLLAMA_MODEL"'
```

Open http://127.0.0.1:8011. Django applies migrations on startup. The first model
download can take a while. The model and SQLite database are stored in separate
Docker volumes. Ollama runs in the Compose network and requires no API key.
Use **Open the reviewed example** to demo the calculation while the model downloads.
Change `APP_PORT` in `.env` if port 8011 is already in use.

```bash
docker compose run --rm --no-deps web python manage.py test
docker compose down
```

## Run locally

Use Python 3.12 and Django 5.2. The app uses SQLite and one local Ollama model.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver 127.0.0.1:8010
```

Open http://127.0.0.1:8010. Run Ollama locally with `qwen2.5:7b` installed. Use
`OLLAMA_MODEL` to select a different installed local model. No API key is required.

## Demo

1. Upload `examples/demo-receipt.txt` and paste `examples/demo-chat.md`, or select **Analyze the sample dinner**.
2. Review the draft against the two sources. The JSON uses integer cents. Check especially
   that Luis and Sara have no coffee, Marta has no wine, and the proposed tip is separate.
   `examples/dinner-reviewed.json` is a reference reviewed draft you can paste if needed.
3. Confirm the draft. The page lists each person's items, share, prior payments and balance,
   and tells you the transfers that settle those balances.

For the reference draft, Ana paid €97.74 and should receive €77.73. Luis owes €17.10,
Marta €15.59, Pablo €22.25, and Sara €22.79.

## Tax and discount assumptions

The reviewed bill stores `discount_cents`, `tax_cents`, and `tax_treatment`.
These fields can be edited on review. Use the actual amounts printed on the receipt.
Item amounts are line totals before the bill-level discount. The adjustment is
applied proportionally across those lines.

- `included`: item subtotal − discount = total. The reported tax is already in the total.
- `added`: item subtotal − discount + tax = total.

The sample receipt has a 1,086-cent discount and 889 cents of included VAT, so the
amount to split is still 9,774 cents. A receipt without a tax line can use zero tax.

## Explain the build

In a demo: “I upload a bill and paste the chat. Ollama turns those two sources into an
editable draft. After I check it, Django saves the confirmed records in SQLite and
calculates who owes whom. The tests verify that no cents disappear in the split.”

- Django handles the upload, forms, review, and results, and stores data in SQLite.
  `Bill` retains the source text and the original model draft. Confirmed records are
  represented by `Participant`, `LineItem`, `Consumption`, and `Payment`.
- `bills/extraction.py` makes one request to local Ollama to turn the receipt and chat
  into a structured proposal. Inference can be wrong, so the review step is explicit and
  supports manual entry if the model is unavailable.
- `bills/settlement.py` validates totals and names, allocates the shared discount in cents,
  and assigns leftover cents consistently. It writes the reviewed records in a database
  transaction. The database keeps amounts paid separate from what each friend consumed.

The MVP supports UTF-8 text receipts in euros, equal shares per selected item, and dinners
already paid in full. The sample treats cake portions as equal and keeps the suggested tip
out of the receipt total. The server is for a local demo; the SQLite database is Git-ignored.

```bash
python manage.py check
python manage.py test
```
