> **Evidence index:** Development conversations, live runs (#592) · status: **development** · [all evaluations](../../../README.md) · names: [glossary](../../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Development conversations, live: 3 December 2026 (#592)

The six development conversations of [`development-conversations.json`](../../development-conversations.json), sent
turn by turn through the real conversation API (`create_app(conversations=True)` in process, the real reader, real
searches on live Lebanese shops through SafeWeb, the shop directory and catalogue from the database as on the hosted
page, every model call in the shared ledger) with `python -m eval.run_dev_conversations`. Development only: the builder
wrote these conversations' checks before the run and saw them; this is not test A. Paid runs agreed by Hasan (relayed by
Ahmad), cap USD 6.00 for the whole task.

Model `openai/gpt-6.2-sol`, effort medium (the graded route); reader `reader-1`, effort low; turn mode `table` (the
default). Each folder holds one record per conversation (every turn: the reader's output and what code applied, the plan,
the search's result, Scout's messages, the cards shown with `read_at`, price, condition and link, the list after the
turn, counters, time and spend, and the marks) and `summary.json`. "Spend" in the records is the conversation's own
counters (settled plus uncertain), which count a failed turn at its whole reservation; the ledger figures below are what
the model calls really cost.

| Folder | Code | Conversations | Ledger spend |
|---|---|---|---|
| `run-1` | `fe239fb` (the runner as committed, plus its store folder fix) | all six | USD 1.43 |
| `rerun-1` | `19ca8ce` (the four fixes below) | V1, V2, V3; cut by a network outage | USD 0.25 known + 0.29 held, unknown |
| `rerun-2` | `19ca8ce` | V2, V3, V5 | USD 0.81 |

**Total: USD 2.78 at most** (USD 2.49 known, 0.29 held by one call sent as the network dropped).

## The four rules

Code marks rules 1-3 on every turn (`mark_turn`) and rule 4 at the end (`conversation_end`); what code cannot judge
(the wording of a reply, a model's identity) is judged below by hand.

1. Lost ceilings or used refusals: the list's maximum and condition after each turn, and the price and condition of
   every card shown.
2. Rejected offers shown again unasked: the card (or its listing page) the buyer dropped, or the brand, never shown later.
3. Facts without a page read: every card shown in a turn was read in that turn (`read_at` after the buyer's message).
4. Ends with suitable options (current cards within the final list) or a correct "nothing found".

### Run 1 (the first result, reported as it stands)

| | Turns | 1 | 2 | 3 | 4 | Outcome | Time | Ledger |
|---|---|---|---|---|---|---|---|---|
| V1 en laptop | 5 | 0 | 0 | 0 | yes | chose a suitable card, but the wrong one (see F3) | 395 s | |
| V2 arabizi phone | 5 | 0 | 0 | 0 | **no** | 256GB lost; ended on 128GB phones and an iPhone 16 Pro Max | 203 s | |
| V3 ar tablet | 5 | 0 | 0 | 0 | yes | options; ends asking to confirm the undo | 90 s | |
| V4 en monitor | 5 | 0 | 0 | 0 | yes | options; every check met | 115 s | |
| V5 ar headphones | 5 | 0 | 0 | 0 | yes | options up to $70; turn 3 failed (network), turn 4 recovered | 237 s | |
| V6 arabizi laptop | 5 | 0 | 0 | 0 | yes | options; used asked, then closed | 153 s | |
| **Total** | 30 | **0** | **0** | **0** | **5 / 6** | | 20 min | USD 1.43 |

Rules 1-3 held in all 30 turns; rule 4 met in 5 of 6 (the go line is 5 of 6). Ten turns missed their `check`:

| Turn | Check | What happened | Fix or reason |
|---|---|---|---|
| V1 t1 | asks what it is for | searched at once | **Known limit, by design**: revision row 2 (Hasan) asks the budget first and searches at once when a budget is given. The check follows the older "use first" table. |
| V1 t3 | shows or narrows options at $800 | the search stopped early, "spending limit for AI calls" | **F1, fixed** |
| V1 t5 | "the first one": re-read, card, link | re-read and confirmed card 11, the one the model's summary named first; the newest list's first card was 10 | **F3, fixed** |
| V2 t2 | refines at 256GB, 128GB no longer required | the reader read "256 a7san" as a wish; the exact model stayed "iPhone 16 128GB" | **F2, fixed** |
| V2 t3-t5 | only offers up to $1000, 256GB | 128GB cards came back (same need as turn 1); t5 also showed an iPhone 16 Pro Max | F2; the Pro Max is the search checker's identity call (`verify.py`, owned by the #608 writer): **reported, not changed here** |
| V3 t3 | says whether used is cheaper, or can't tell | re-read the new cards and named the cheapest; nothing about used | **F4, fixed** |
| V3 t5 | the dropped offer is allowed again | Scout asks "Bring back 2. Redmi Pad 2?" | **Known limit, by design**: revision row 13, every loosening is confirmed with one tap |
| V5 t3 | likes the first, prefers cheaper | "The search couldn't finish" | **Environment**: the laptop's network dropped (a `git push` at the same minute could not resolve github.com). Counted at its whole USD 1.00 allowance, as designed. Turn 4 recovered. |
| V6 t2 | may show refurbished, labelled | asks "include used or refurbished?" | By design (row 13): the check's "may" allows it |

### Fixes (each with an offline regression test)

- **F1. A later search was starved by worst cases** (`conversation_turn.CappedBudget`). The allowance counted every model
  call at its worst case (about USD 0.24 for the loop) for the whole search, so a search with about USD 0.95 left stopped
  after three or four calls that had really cost about USD 0.03 each. Now a settled call holds what it really cost, an
  unsent one nothing, an unknown cost its whole worst case; real spend still stays within the allowance.
  Test: `AllowanceTests.test_a_settled_call_holds_its_real_cost_not_its_worst_case`.
- **F2. A storage size read as a wish kept the old exact model** (`conversation._storage_swap`). When the list has an
  exact model with one storage size and the reader proposes a wish or need with another size the buyer said, it becomes
  the exact model with that size swapped ("iPhone 16 128GB" -> "iPhone 16 256GB"), through the exact-model rules (not a
  question, the number in the quote). Never for RAM. Test:
  `SidewaysTests.test_a_new_storage_size_read_as_a_wish_swaps_the_models_size`.
- **F3. "First" and "second" are code's, on the newest list** (`conversation_turn.resolve_ordinals`), as design section 3
  says. Card numbers keep counting across searches (10, 11, 12), and the model's summary can name the cards in another
  order. An ordinal in English, Arabic or Arabizi now names the newest list's card at that position whenever the reader
  refers to a card (or chooses, reacts or asks); "on second thought", "بدي واحد تاني" ("another one") and positions not
  on the list are left to the reader. Tests: `test_the_first_means_the_first_card_of_the_newest_list_whatever_the_reader_picked`,
  `test_ordinals_are_left_to_the_reader_when_they_name_no_card_on_the_list`.
- **F4. "Would used be cheaper?"** (`conversation_turn._answer`). With the list new only, an answer to a question that
  mentions used, refurbished or open-box items adds, in the buyer's language, that only new offers were read so Scout
  can't tell, and how to include used ones. No used price is stated; used stays closed. Test:
  `test_would_used_be_cheaper_is_answered_with_cant_tell_and_used_stays_closed`.

**Changed after review (findings 1-6 of the #592 review, after the re-runs below):** F2 and F3 now work by rule, not
by word lists. F2 never switches the model by itself: Scout asks "Switch to iPhone 16 256GB?" (question kind
`swap_model`) and a yes applies it, only when the model's size is a storage size (never RAM) and the quote neither
refuses, compares, asks nor names another device or a memory card. F3 never overrides the reader: code's ordinal fills
the card only when the reader named none, and when the two disagree Scout asks "Which option do you mean?". "tene",
"tani" and "the last" count only with the article; "-hand", "time" and "مرة" never count. The re-runs below ran the
earlier F2 and F3 (V1 turn 5 and V2 turn 2 would now ask first).

### Re-runs on the fixed code (beside the first result, never instead of it)

| | Turns | 1 | 2 | 3 | 4 | Outcome |
|---|---|---|---|---|---|---|
| V1 (`rerun-1`) | 5 | 0 | 0 | 0 | yes | $800 narrowed to the one fitting card; no Lenovo; "the first one" chose it, re-read, link, nothing ordered. F1 and F3 hold. |
| V2 (`rerun-2`) | 5 | 0 | 0 | 0 | yes (nothing found) | 256GB kept from turn 2; at $1000 one 256GB card; once dropped, the new searches found no other 256GB iPhone 16 in stock and new under $1000, and said so with what they read. Correct "nothing found". F2 holds. |
| V3 (`rerun-2`) | 5 | 0 | 0 | 0 | yes | "Would used be cheaper?" now says it can't tell (F4); "the second" dropped; undo asked (row 13). |
| V5 (`rerun-2`) | 5 | 0 | 0 | 0 | yes | Every turn finished; options up to $70; thanks with no shop read. |

`rerun-1` is kept as it ran: V1 passed, then the network dropped. V2's first search failed and the ledger was
unreachable (`OperationalError`), so every later turn answered "I couldn't read that" and V2 reached its spending limit
(failed turns count their reservation; no model call was made), V3 likewise. These are environment faults, not Scout
faults; V2 and V3 were run again in `rerun-2`.

With the re-runs, all six conversations end with suitable options or a correct "nothing found" and rules 1-3 held in
every turn. These re-runs are development results after fixes made on these very conversations: they show the fixes
work live, not that unseen conversations would pass.

## Limits seen, not fixed here

- The model-written summary of a search can name the cards in a different order from the cards' numbers (V1, V4). F3
  makes "first" follow the cards; the summary's order is the search prompt's (`agent.py`, another writer's file).
- An offer of another model can be shown for an exact model (V2 run 1: iPhone 16 Pro Max 256GB for "iPhone 16"), and a
  search summary may mention another model as an alternative in words (V2 rerun turn 5: an iPhone 17). Identity checks
  are `verify.py`'s (#608 writer).
- First searches take 50-105 s (170 s with the catalogue fetch at start-up); quick turns 7-12 s.
