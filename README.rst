Split the Bill
==============

A full-stack Django app for settling a dinner bill. Upload a text receipt and
paste the group chat. Review what each person consumed and paid, then see who
owes whom and how much.

Quick start
-----------

With Docker and Docker Compose installed, run this from the repository root:

.. code-block:: bash

   test -f .env || cp .env.example .env
   docker compose up --build --wait

Open http://127.0.0.1:8011 and select **Open the reviewed example** to try the
full calculation without downloading a model. Django applies the SQLite
migrations on startup.

To try extraction from the original inputs, download the configured model and
select **Analyze the sample dinner**. Ollama runs locally and needs no API key.
The first download and CPU inference can take a while.

.. code-block:: bash

   docker compose exec ollama sh -c 'ollama pull "$OLLAMA_MODEL"'

To enter a different dinner, upload a UTF-8 ``.txt`` receipt and paste the chat.
You can also use the fictional `sample receipt <examples/demo-receipt.txt>`_
and `sample chat <examples/demo-chat.md>`_ to test the upload form.

What the example should show
----------------------------

The receipt subtotal is **€108.60**, the discount is **€10.86**, and Ana paid
**€97.74**. The **€8.89** of VAT is already included. Ana's own share is
**€20.01**, so she receives **€77.73**.

* Luis → Ana: €17.10
* Marta → Ana: €15.59
* Pablo → Ana: €22.25
* Sara → Ana: €22.79

How it works
------------

1. **Extract.** Django sends the receipt and chat to Ollama in one request.
   `The extraction adapter <bills/extraction.py>`_ gets back an editable JSON
   draft with line-item amounts, participants, consumers, tax, discount, and
   reported payments.
2. **Review.** The user compares the draft with both sources and corrects
   assumptions or misread items. Django keeps the original draft in SQLite
   separately from the confirmed participants, consumptions and payments.
3. **Calculate.** `The Python settlement code <bills/settlement.py>`_
   validates totals and payments, allocates shares in integer cents, and
   computes transfers. The model proposes facts from text. Python applies
   all the money rules.

Assumptions and scope
---------------------

* The receipt is in euros and has been paid in full. Recorded payments must
  reconcile to the receipt total.
* The bill-level discount applies proportionally to the line items. The review
  allows an explicit tax amount and either ``included`` or ``added`` treatment.
  Included tax stays within the total. Additional tax is added once.
* Shared items are split equally among their confirmed consumers. An item
  without a consumer needs a manual assignment before confirmation.
* An unconfirmed tip stays in the notes. The sample's suggested cash tip is
  outside the €97.74 settlement.
* The calculation allocates remaining cents by fractional remainder, with
  stable input order for ties, so all shares sum to the receipt total.

See `IMPLEMENTATION_NOTES.md <IMPLEMENTATION_NOTES.md>`_ for what is implemented,
the proposed configurable policies, and known edge cases.

Configuration and tests
-----------------------

Copy `.env.example <.env.example>`_ to ``.env`` to customize Compose:

* ``APP_PORT=8011`` sets the browser port on localhost.
* ``OLLAMA_MODEL=qwen2.5:7b`` selects the local model. Pull that model before analyzing.
* ``OLLAMA_TIMEOUT_SECONDS=180`` controls the inference request timeout.

The SQLite database and downloaded models use separate Docker volumes. Tax and
discount amounts are configured per bill in the review screen. Tests use a
mocked extraction response, so they run without downloading a model:

.. code-block:: bash

   docker compose run --rm --no-deps web python manage.py test

See `BUILD.md <BUILD.md>`_ for native Python setup and the demo walkthrough.
