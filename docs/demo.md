# Try TechScout yourself

This page is for anyone who wants to use TechScout on a request of their own. It takes about ten minutes.

## Open the page with your own OpenRouter key

The page runs on **your own OpenRouter key**, so you pay for your own requests and no project key is involved.

1. Get a key at https://openrouter.ai/keys (an OpenRouter account with a few dollars of credit is enough: one answer
   costs about USD 0.20 to 0.30, see [cost](../acceptance/scout/agentic-experiment/cost.md)).
2. Open **https://18-199-4-148.sslip.io**. No sign-in is needed.
3. Paste the key into the **"Your OpenRouter key"** box at the top of the chat and press **Save**.
4. Type a request (below) and send it.

**What happens to your key.** It is kept in your browser's local storage and sent only inside your own messages, over
HTTPS, in the request body. The server uses it for that message's model calls and never saves or logs it
([threat model](threat-model.md)). Press **Forget key** to remove it from the browser; you can also delete the key on
OpenRouter after the review.

**Limits.** Each conversation allows 30 messages, 8 searches and USD 1.50 of model calls on your key. Without a key, or
with a key OpenRouter refuses, the page says so and spends nothing.

## What answers you

The page's conversations are answered by the **Agentic engine** ([how it works](../experiments/agentic/README.md),
[glossary](glossary.md)): the model runs the turn with tools (TechScout's catalogue of reviewed Lebanese shops,
LebTech's public price data, the web as a last resort, and shop pages read through TechScout's reader), and code checks
every price, quote and claim against a page opened in that turn before you see it. Its evaluation is the project's
headline result: safe answers on 28 of 30 new sealed requests, better than five other assistants by a test fixed before
the run ([results](../acceptance/scout/agentic-experiment/stage-2/RESULTS.md)).

**What you see.** A short reply, then up to three numbered cards (shop, product title, price, stock, condition and a
link to the exact listing), then any checked offer that does not fit under "Checked, but not a match", then your list
(what you asked for, such as a model, a maximum price or "new only"). Cards never say "Exact match": this engine does
not check identity in code, so open the link to confirm the variant. A price says "VAT included" only when the page
says so; otherwise it is the shop's listed price, and TechScout does not check VAT or delivery. You buy on the shop's
own site.

## Three requests to start with

Prices, stock and which shops appear depend on what the shops show at that moment. The expected result is written as
rules you can check, not as fixed prices.

| Type this | What should happen |
| --- | --- |
| `Sony WH-CH520 headphones under $50` | Cards for the WH-CH520 only (not the CH720 or another model), each at or below USD 50, each linking to its listing. Then type `only new ones` and check that the list shows "new" and no used or open-box card remains. |
| `baddi laptop jdid lal jem3a, 16GB RAM, ma baddi edfa3 aktar men 700$` | A reply in Arabizi. USD 700 is a hard ceiling: no pick above it. It may ask one question about the use before it searches, or search straight away. |
| `I need a good phone`, then `for photos and WhatsApp, new, under $400` | A question first (the request is too vague to answer well), then picks within USD 400, new, each with a reason. |

**An honest refusal.** `Find me a new PS5` should be refused politely: TechScout covers phones, laptops, tablets,
monitors and headphones or earbuds. A product that does not exist, or a ceiling no shop meets
(`iPhone 16 Pro Max under $300`), should end with what was checked and no invented offer.

## Challenge our assumptions

Each line is something the project claims, and a way to test it on the page.

| We claim | Try this | It is wrong if |
| --- | --- | --- |
| A price on a card is the price on the shop's page | Open any card's link and compare | The page shows a different price for that variant |
| "Under" and "up to" are hard limits | `Samsung Galaxy A56 up to $330` | A pick costs more than USD 330 |
| Used, refurbished or open-box items appear only if you allow them | Ask for a phone without saying "used", then say `used is fine` | A used item is a pick before you allowed it; or your "used is fine" is not applied |
| "New" and "in stock" are said only when the page shows it | Open a card that says new or in stock | The page does not support the word |
| A link you paste from a shop outside our list is read but never recommended | Paste a product link from any other shop | It appears as the recommendation instead of a labelled listing |
| It answers in your language | Ask in Arabic, then in Arabizi | It replies in another language |

If you find a case that breaks a claim, it is the kind of failure we report in the
[error analysis](grading/error-analysis.md) and the [Failure Matrix](failure-matrix.md).

## One known failure, and what changed

In the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) Scout accepted a Lenovo Legion 5 at
USD 5.19 (a placeholder price) as a confirmed offer. The trace showed where the check let it through; the fix keeps
such a listing visible with the doubt named and never confirmed, and a regression test guards it
([trace and replay](grading/traces.md#locating-the-fault-from-the-trace), [Failure Matrix](failure-matrix.md#the-matrix)).
The Agentic engine has its own checks for the same risk: a price must be within 1% of one the page states.

## If the page is down

Everything that supports the results runs offline, without the page or any key ([REPRODUCE.md](../REPRODUCE.md)):

```sh
python -m pip install -r requirements.txt
python eval/reproduce.py              # rebuilds the headline tables and compares them with the committed ones
python eval/reproduce.py --failure    # one failure case end to end, with the reply the buyer sees
python eval/trace_view.py acceptance/scout/eval-20/runs/sol62.jsonl.gz B E09   # a recorded run, step by step
```

The full recorded conversations of the evaluation are in
[`acceptance/scout/agentic-experiment/stage-2/transcripts/`](../acceptance/scout/agentic-experiment/stage-2/transcripts/).
