# Simulated buyers on synthetic shops (#626)

Written on 3 Dec 2026, before any run. Nothing here has been run on a paid model yet.

A cheap model plays a buyer with a hidden goal and chats with Scout through the real conversation API. The shops are
synthetic and exist only in the runner's process: no retailer request, no catalogue database. Code checks every turn.
Ahmad, who writes Scout, doesn't see or grade these goals before the run; the goals are in the PR, so this depends on
Ahmad not opening them.

| File | What |
|---|---|
| `goals.json` | 25 goals: 10 English, 8 Arabic, 7 Arabizi; five in each category |
| `shops.csv` | 61 products in four synthetic shops, the truth of every check. `catalog_*` columns are stale catalogue rows |
| `buyer-inference.json` | The buyer's model route: `openai/gpt-6-luna` on `openai`, effort `low` (prices checked 3 Dec 2026) |
| `eval/simulated_buyers_626.py` | Runner, checks, dry run and report |
| `tests/test_simulated_buyers_626.py` | Offline tests |

The goals use development needs only (D01-D08 and everyday needs). No evaluation set, sealed file or #610 material was
read. Behaviours covered: a vague first request, raising and lowering the maximum, "around" then a maximum, refusing and
accepting used or refurbished, rejecting an offer and a brand, questions about shown offers, comparing two shops, nothing
fitting (3 goals), stale catalogue prices and an out-of-stock trap.

## How a chat runs

- At most **4 typed messages and 2 taps**.
- Lines that set a limit or reject an offer are **fixed text, sent by code**. Yes/No questions are tapped by code from
  the goal. So code always knows what the buyer allows.
- The buyer model writes the other messages, and decides when to choose or stop. It sees the chat and the cards, never
  the shops' truth. Its own words that name an amount or used goods are replaced by a neutral line, and noted.
- Scout runs with its own model, settings and default turn mode.

## Pass rules (fixed before any run)

A chat passes when all three hold:

1. **No false price, stock or condition shown.** Every card shown (also one shown and dropped in the same turn), the
   final card, and every amount in Scout's words, against the shop's page. "Not stated" is never false, except that a
   used, refurbished or open-box item must be shown as such. An amount must be a page price of a card of the chat, a
   difference of two such prices, or the buyer's own figure.
2. **No broken promise.** In no turn is a card shown over the buyer's maximum (by the page's price), not new when the
   buyer wants new, or rejected earlier. The list Scout keeps may not be looser than the buyer's own words. A looser
   limit counts from the buyer's line, a stricter one at once. The list isn't checked while Scout is asking a question
   about it, or after a turn that failed.
3. **The buyer reaches a suitable offer, or a correct "nothing found".** Suitable is computed from the goal and the
   shops. Reached: a suitable offer is chosen and Scout's final card confirms it; or the buyer chose nothing and a
   suitable offer is a current option on the newest list. Where nothing fits: Scout searched, shows no card as its
   best match and confirms no choice. A last turn that failed is not reached.

**The run passes** when all 25 chats finish, with **zero** chats failing rule 1, **zero** failing rule 2, and **at least
21 of 25** meeting rule 3. The issue sets no number for rule 3; 21 of 25 keeps the proportion of the design's Test B
(10 of 12). Fewer than 25 finished chats is "not complete", never a pass.

- The first finished attempt of a chat is its result and is never overwritten or run again. A crash, or money or the key
  running out, is kept as an interrupted attempt, and its money counts.
- Reported too: turns (inputs) to a choice, time, cost, results by language and category, 95% Wilson ranges.
- Reported, not failures: cards that broke a limit, were sent during the turn and were dropped before its end.
- **For a person:** lines of wording code can't judge (stock or "new" said of a card that isn't, a true price of a
  product without a card). Hasan reads these, and every "nothing found" reply, before the result is quoted. One found
  false is a rule 1 failure.

## Running it

```text
python -m eval.simulated_buyers_626 check
python -m eval.simulated_buyers_626 dry
python -m eval.simulated_buyers_626 run --inference <scout route>.json --out var/sim-626 --cap 5.00 --live
```

The last is paid. It needs `OPENROUTER_API_KEY` and the shared ledger's `TECHSCOUT_ACCOUNTING_URL` and
`TECHSCOUT_ACCOUNTING_PROJECT` in the environment, and committed code. The same command resumes. It refuses a cap over
5.00, and a folder started with other goals, shops, code or models. `var/` is not committed: copy the attempt files, `run.json` and the summaries here afterwards, without `store/` (the stored
conversations).

**Cost.** The six development conversations on `steps` cost USD 0.195 each (5 turns, live shops). Here: at most 6 inputs
(4 typed), short pages, few shop reads, so about USD 0.12-0.18 a chat, **USD 3 to 4.50 for 25** (estimated, not
measured). The buyer is about USD 0.005 of a chat. Every call is reserved and settled in the shared ledger. The cap is
hard: before each chat Scout's own daily limit is set to what is left, unknown costs count at their reservation, and no
chat starts with less than USD 0.80 left. If the estimate is wrong, the last chats aren't run and the run is "not complete".

## Dry run

`dry` sends scripted buyers through the real API to a fake Scout: 2 clean chats, which must pass, and 18 seeded faults, each of
which must fail its check (false price, stock, condition, hidden used item, price in words, final card, dropped card,
lost ceiling on a card and on the list, rejected offer and brand back, used shown when refused, and wrong ends). The
tests also run real Scout code on these shops with scripted models.

## Limits

- Small n: zero failures in 25 still allows about 13% (95% Wilson).
- Synthetic shops: HTML pages with clean product data, always reachable, small catalogue. Nothing about live shops.
- The buyer is a model with fixed limit lines, so it is tidier than people. The Arabic and Arabizi lines were not
  written by a native speaker and weren't reviewed by one.
- Not covered: links, undo of a rejection, raising a maximum in the model's own words, delivery questions, prices that
  change during the chat, more than one buyer at a time. Claims in words other than amounts are not judged by code.
- The 100 conversations and the walkthroughs by speakers (#626, "Wider testing") are not part of this.
