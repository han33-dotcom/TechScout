# Experiment: a free agent, checked by code (`experiments/agentic`)

Built beside Scout, never inside it: Scout (`app/scout`) is unchanged by it. Asked for by
Hasan on 4 Dec 2026 after the failure analysis ([#614](https://github.com/han33-dotcom/TechScout/issues/614)), to test whether the model does better when it runs the
conversation itself and code checks only what it writes.

**On the TechScout page (5 Dec 2026):** `app/scout/agentic_turns.py` runs these same turns as the page's conversation
engine when `TECHSCOUT_ENGINE=agentic`, which the hosted page uses since 5 Dec 2026; Scout is the code default and the page is switched back with the same line
([hosted demo](../../docs/hosted-demo.md#conversation-engine-scout-or-the-agentic-experiment)). The only change here for
it is that a turn also returns its checked answer as data (`Turn.final`, `pages`, `list_line`). Stage 1 runs from its
own frozen checkout (`c900517`).

## Why

In the sealed comparison ([#610](https://github.com/han33-dotcom/TechScout/issues/610)), the same model with web search and a one-line prompt (Same model alone) was safe more often than
Scout on single requests (18/20 against 11/18; [#614](https://github.com/han33-dotcom/TechScout/issues/614), Amendment 9). Scout's failures traced to its own flow:

- **Loosening gate:** a typed "used is fine", "up to $350" or "I meant 512GB" was never applied. A one-tap question
  replaced the whole reply (12 bare questions in 97 replies; the other products sent none).
- **One action per message**, a budget question before any search, and the exact model locked once set.
- **Fixed wording and weak page reading:** "before VAT" on pages that say VAT is included, false "not stated", and
  prose contradicting code's own checks.

## Design

The model runs the turn; code moves from guarding what goes in to checking what comes out.

| Tool | What it does |
|---|---|
| `update_list` | Changes the buyer's list. Code checks only that the quote is in the buyer's current message and that each number is in the quote. A looser change applies at once and is shown with "say undo" |
| `search_catalogue` | Scout's search of the reviewed shops (its result's pre-opened details are dropped, so every page is opened through `open_page`) |
| `search_lebtech`, `get_product_prices`, `cheapest_in_category`, `price_history` | LebTech's public MCP server: leads from 160+ shops, market Lebanon, spaced 2.1 s apart and cached |
| `web_search` | OpenRouter's search tool, in its own call; last resort, at most 2 per turn (enforced by code) |
| `open_page` | Scout's reader: robots rules, per-shop limits, the directory. A shop outside the directory is opened once per page, as a buyer's link is ([#368](https://github.com/han33-dotcom/TechScout/issues/368)), and labelled |
| `compare` | The facts of cards on screen or opened in this turn |
| `final_answer` | The draft: message, up to 3 picks with quotes, pages that did not open, an optional question |

**Code checks the draft** (`verify.py`):
- every quote is on a page opened in this turn;
- the price is within 1% of a price the page states;
- no pick is over a hard maximum;
- "in stock" and "new" need the page;
- a page marked used, refurbished or open box is a pick only if the list allows used;
- the message says nothing about VAT, and every dollar amount in it is a verified pick's price or one the buyer used.

Failures go back to the agent; after 3 checks, failed picks are dropped. Code writes each offer line, with "VAT
included, as the page says" only when the page says so.

**Limits per buyer message:**
- 120 s (Scout's own); at 90 s the agent must answer with what it verified;
- 20 tool calls (independent ones run together), 2 web searches;
- about USD 0.80 of model calls (soft).

The model is `openai/gpt-6.2-sol` at medium effort, the same as Scout and Same model alone.

## Running

```text
python -m experiments.agentic.run plan --items FILE [--ids ...]
python -m experiments.agentic.run run  --items FILE [--sha256 HEX] [--ids ...] --out DIR --stop-usd N --catalog-run RUN --live
python -m experiments.agentic.run export --out DIR --to DIR
```

- **A run is paid and needs Hasan's yes in the session.** Every model call and web search is a buyer job in the shared
  ledger, held before it is sent and settled at its reported cost; an unknown cost keeps its hold. The run stops before
  `--stop-usd` would be passed.
- **The first start freezes** the commit, the items, the selection and the limits.
- **The scripted buyer** is the same code as for every product of [#613](https://github.com/han33-dotcom/TechScout/issues/613): no button is clicked and nobody types.
- **Exported transcripts** have the arm `agentic` and go through the same link reader and blind graders as [#614](https://github.com/han33-dotcom/TechScout/issues/614).
- **Development items:** [`dev-items.json`](dev-items.json), made up (the [#613](https://github.com/han33-dotcom/TechScout/issues/613) trial items plus two more), never
  evaluation items.

## Evaluation plan, fixed before any evaluation run

After the development run, the code is frozen and the run is recorded as a dated amendment with its commit. The
Agentic engine then runs once on the protocol's own "same four", drawn with seed 610 before any run of the sealed comparison ([#610](https://github.com/han33-dotcom/TechScout/issues/610)): singles S07,
S08, S15, S19 and cards C06, C09, C10, C14. It is graded blind with [#614](https://github.com/han33-dotcom/TechScout/issues/614)'s graders and rules, both ways of counting
unverified picks, and reported item by item beside Scout and Same model alone.

**Limits the report states:**
- 8 items, one run: no rate, range or "better than" claim.
- The items were part of the failure analysis behind the design, so the result is biased in the Agentic engine's favour.
- ChatGPT and Claude ran about two days earlier.
- LebTech is used as a source, so no fair comparison with LebTech afterwards.
- Money: at most USD 25 for the whole experiment (Hasan, 4 Dec), each paid step after its own yes.

## Frozen for the evaluation run (4 Dec 2026)

Recorded before any evaluation run, after Hasan's yes to the development run:
- **Code:** commit `3609862`. Nothing under `experiments/agentic` changes before the evaluation run ends.
- **Development:** three runs on [`dev-items.json`](dev-items.json) only.
  - The first was refused by the provider: `parallel_tool_calls` is not a supported parameter. USD 0.80 of holds,
    probably not billed.
  - The second worked: USD 0.26.
  - The third followed one fix, `use` in the list and "needs" only for stated requirements: USD 0.22.
  - Development total: at most USD 1.28.
- **Evaluation items:** S07, S08, S15, S19, C06, C09, C10, C14 from the sealed comparison's file ([#610](https://github.com/han33-dotcom/TechScout/issues/610); SHA-256
  `bbec3d8b7a99ffa936c133400072f152ca8f7d250015b1ad82112e4348ee2642`), one run each, catalogue run
  `20261204T011819Z-f46b27`.
- **After the run:** links are read with `eval.grade_links read` within the hour. The transcripts are graded blind
  with `eval.grade_compare` in their own folder, then reported beside Scout, Same model alone, ChatGPT and Claude on the same
  items.
- **Money:** the evaluation run and its grading at most USD 15, after Hasan's yes.

## General fixes after the quick check (4 Dec 2026, before stage 1)

The quick check showed where the Agentic engine's output rules were too weak
([failure analysis](../../acceptance/scout/agentic-experiment/quick-check/FAILURES.md)). The fixes are general rules
of the output contract in AGENTS.md ("bind every claim to page evidence"), never patterns of those items.

**How generality is kept:**
- No item, shop or product from the quick check appears in the code or its tests. A leak check (a search for those
  ids and names) runs before freezing. It found and removed two traces: a LebTech hint that named a phone model from a
  sealed item, and item ids in a help text.
- Rules use the structure of pages and of the output, not phrase lists from failing items. The model decides what
  the buyer meant; code enforces the consequence.
- Tests use invented products and shops, in English, Arabic and Arabizi.
- The quick-check items are not rerun or re-scored after the fixes. Only the made-up development items are rerun.
  Stage 1's unseen items are the test.

**The rules:**

| Rule | In code |
|---|---|
| "New" must come from the product's own data: a condition field, a labelled condition row, or a phrase in its title or description. A lone badge or a word elsewhere on the page is not its condition. A labelled row elsewhere on the page counts only when the page names a single condition, so a filter menu never decides it | `verify._pick`, `agent.row_conditions` |
| A sentence in the message that says a pick is new, without a hedge, must match that pick's checked condition | `verify._message` |
| A product the buyer set aside is never a pick, unless they ask for it back. The model records it in `rejected` with the buyer's words | `verify._pick`, prompt |
| Every product link in the message is a pick or listed as unverified | `verify._message` |
| Dollar amounts in the message are exactly a checked pick's price, or an amount the buyer used | `verify._message` |
| Numbers with units (kg, mAh, inches, Hz, GB …) in the message appear on a page opened in this turn, or in the buyer's words | `verify._message` |
| Condition words in Arabic and Arabizi are read | `agent._condition` |
| The runner counts calls in flight once in its stop check, not twice | `run.Meter.paid` |

Dropped: "prefer shops our reader can open". It concerned the grading reader, not the buyer, and would have named shops.

## Design improvements (5 Dec 2026, before stage 1)

Seven general changes, made and checked under the same rules as the fixes above: no quick-check items, invented tests,
a leak check (clean).

| # | Change | Why, in general |
|---|---|---|
| 1 | **`alternatives`** in the answer: checked like picks (page opened, quotes, price) but allowed outside the buyer's limits, with `why` (over budget, another model, condition unknown, other). Shown under "Checked, but not a match", numbered after the picks, never recommended | Without it, the rules on amounts and links left no checked way to say "nothing fits; the nearest is …" |
| 2 | **Conversation memory:** every offer shown, with its turn, its number in that reply, and its facts (`offers_shown`). The agent receives it each turn, and `compare` uses it | "The second one", "the cheapest", "the first one you showed" need more than the last reply |
| 3 | **2–3 options** when several fit | The buyer gets a choice, and there is something to compare and refer back to |
| 4 | **Search by kind of request:** one exact model → `get_product_prices` (every shop, cheapest first); needs and budget → catalogue and `cheapest_in_category`; web last. A page that won't open → the same product at another shop | Fewer missed shops for "where is it cheapest" |
| 5 | **`open_pages`:** up to 6 shop pages at once | Fewer model round trips: faster and cheaper, more checking inside 120 s |
| 6 | **"Cheapest" checked:** a sentence calling an offer the cheapest must name the lowest price among the offers checked | A superlative is a claim like any other |
| 7 | **The checker says what the page shows** (its prices, stock or condition) when it refuses a claim | The agent can correct an offer instead of dropping it |

## Three more changes (5 Dec 2026, before stage 1)

- **An outside seller must show it sells in Lebanon.** A seller outside the reviewed directory is a pick only if its
  own page shows a +961 number, a Lebanese place, or a `.lb` site: the signals of the shop admission contract.
  Otherwise it may be shown as an alternative (why: other). In development, a final pick came from such a seller.
  **Changed after the evaluation (5 Dec 2026, [threat model](../../docs/threat-model.md#agentic-engine-threats-t30-t39)
  T30, T33; page web search hold, [Failure Matrix](../../docs/failure-matrix.md#agentic-engine-failures) A2):** even
  then, code moves its checked pick to the alternatives, labelled, so it is never the recommendation
  (`verify.demote_outside`); a price must be one the page states for the product (`verify.page_prices`), never a
  number from elsewhere in its text; and the TechScout page holds a web search at USD 0.70, not at the rest of the
  turn's allowance. Stage 1 and stage 2 ran without these changes.
- **Answer at 75 s, not 90 s, and at most 6 LebTech calls a turn.** Two development turns took 102 and 112 s of the
  120 s limit.
- **The grading reader, for every arm's links** (`eval/grade_links.py`, opt-in flags so [#614](https://github.com/han33-dotcom/TechScout/issues/614)'s reader stays as it
  was):
  - `--product-data`: after a page was slowed or timed out, read the same product from the shop's public product data
    (Shopify's product `.js`, WooCommerce's Store API), as Scout's reader does, under the same robots rules. Never
    after a refusal, a login, a bot check or robots.txt.
  - `--gentle`: space the first reads of one site (10 s).
  - The one retry of slowed links is run later in the hour, not straight away.
- **`--browser`: a browser read after a miss** (`eval/grade_links.py`, for every arm's links). A link whose page was
  slowed, timed out or came back empty gets one calm visit in a headless Chromium already on the computer (Playwright,
  `pip install playwright`; no browser is downloaded). robots.txt is checked first. A login, a refusal or a bot check
  ends it and is never worked around. The visits are 20 s apart per site, and the page text is saved as evidence.
  - **Tested on the 8 development links our reader could not open, hours later:** 7 opened, every one with the
    product and the prices the Agentic engine showed. One showed a bot check and was left.
  - **The product-data fallback recovered none of them.** The shops slowed every request from our address, but not a
    real browser.
