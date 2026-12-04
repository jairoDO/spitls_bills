# Bill splitting — implementation and assumptions

## What the MVP does

1. **Extract.** Django accepts a UTF-8 text receipt and a pasted group chat.
   [The Ollama adapter](bills/extraction.py) makes one request and returns a
   structured JSON draft with the receipt lines and amounts, tax, discount,
   participants, consumption, and reported payments. The LLM proposes facts
   from the sources. It does not calculate shares or transfers.
2. **Review.** The user checks the draft against the receipt and chat, corrects
   it if needed, and confirms it. Django retains the source text and the original
   proposal separately from [the confirmed records](bills/models.py).
3. **Settle.** [Python](bills/settlement.py) validates the receipt total,
   participants, and recorded payments. It applies bill-level adjustments,
   allocates shares, and derives transfers from each person's share and payments.
   Django saves the confirmed records in one SQLite transaction.

The MVP uses integer cents throughout its calculations. The proposed
configuration introduces Python `Decimal` for percentage calculations, with
settlement and reconciliation still expressed in exact cents.

## Business rules

Only the settings explicitly described as **implemented** are available today.
The other environment variable names describe the proposed configuration.

| Rule | Default and proposed configuration | Current MVP |
| --- | --- | --- |
| VAT | `TAX_INCLUDED=true` by default when the receipt is silent. Included VAT is reported without adding it to the total. With `false`, use the printed additional tax amount or apply the configured tax rate to the applicable subtotal if the amount is missing. | `tax_treatment` is editable per bill and stored as `included` or `added`, along with `tax_cents`. It uses the tax amount from the receipt or review. Rate-based calculation and the environment setting are proposed. |
| Discounts | Use the discount printed on the receipt and share it proportionally across item lines. | The reviewed bill stores `discount_cents`. Python subtracts it once when reconciling the total. |
| Extra tax or fee | Add a confirmed extra once. `EXTRA_FEE_SPLIT=proportional` allocates by spend. `equal` splits it evenly among participants. | A single aggregate added-tax amount is supported and distributed with the adjusted item total. Separate fees and the `equal` option are proposed. |
| Tip | `TIP_PERCENTAGE=0` by default. Include a confirmed tip once and use `TIP_SPLIT=proportional` by default, with `equal` as an option. A suggestion in the chat is a pending decision. | Proposed tips can be recorded in the review notes. There is no separate tip calculation yet. |
| Shared item | `SHARED_SPLIT=equal` divides the line among its confirmed consumers. The schema can later support weights or percentages. | Equal sharing among the people listed for the item is implemented. The setting and weighted splits are proposed. |
| Unclaimed item | `UNCLAIMED_ITEMS_STRATEGY=split_all` shares it equally among all participants and flags it in the result. `fail` requires manual assignment. `ignore` excludes it from automatic transfers and shows the unallocated amount. | A line without consumers is rejected at confirmation. The configurable strategies and warning are proposed. |
| Rounding | `ROUNDING_REMAINDER=highest_spender` sends residual cents to the person with the largest unrounded share. `first_person` uses participant order. Resolve ties consistently and reconcile to the cent. | Integer allocation gives leftover cents to the largest fractional remainders, with ties resolved using stable input order. The configurable strategies are proposed. |
| LLM provider | `LLM_PROVIDER=ollama` locally, with no API key. OpenAI and Gemini would be optional integrations configured through `LLM_API_KEY`. | Ollama is implemented. `OLLAMA_MODEL` defaults to `qwen2.5:7b` and can select another installed model. The provider switch and hosted adapters are proposed. |

## Worked example

The [reviewed demo](examples/dinner-reviewed.json) has a subtotal of **€108.60**
and a **€10.86** discount, for a total of **€97.74**. The **€8.89** of included VAT
is recorded without changing that total. The chat's proposed cash tip stays
outside the settlement because nobody confirmed a payment. Shared items use
equal shares because the chat gives no portion sizes.

Ana paid **€97.74** and her share is **€20.01**. The other four transfer **€77.73**
to her in total. Each person's item breakdown, amount already paid, and net
balance appear on the results page.

The [Django tests](bills/tests.py) cover included and added tax, reconciliation,
rounding, and the reviewed demo. The read-only review identified remaining edge
cases for Windows line endings, multiple included-tax lines, and interruptions
while reading the Ollama response.
