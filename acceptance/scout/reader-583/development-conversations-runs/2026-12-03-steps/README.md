> **Evidence index:** Development conversations on steps, live runs (#585) · status: **development** · [all evaluations](../../../README.md) · names: [glossary](../../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Development conversations on `steps`, live: 3 December 2026 (#585)

The same six development conversations as the `table` runs of #650
([`../2026-12-03/README.md`](../2026-12-03/README.md)), sent turn by turn through the real conversation API with
`TECHSCOUT_CONVERSATION_TURNS=steps`: the multi-step run (`app/scout/conversation_steps.py`, design revision row 1).
Same runner (`python -m eval.run_dev_conversations --turns steps`), same marking (`mark_turn`, `conversation_end`), same
four rules. Development only: the builder wrote these conversations' checks and saw them, so these runs show how `steps`
behaves live on known conversations, not that unseen conversations would pass. Paid runs agreed by Hasan (relayed by
Ahmad), cap USD 4.00 for the whole task.

## Settings

As the #650 runs: model `openai/gpt-6.2-sol` on provider `openai` through OpenRouter, effort `medium`, data collection
`deny`, no fallbacks, rates USD 2 / 0.10 / 2.50 / 10 per million input / cached / cache-write / output tokens (pricing
checked 28 Nov); reader `reader-1`, effort `low`; shop directory and catalogue from the database
(`TECHSCOUT_SHOPS_SOURCE=database`); every model call reserved and settled in the shared ledger. Each folder holds one
record per conversation and `summary.json`, in the format of the #650 runs. "USD" is the conversation's own counters,
which count a model call of unknown cost at its worst case and a failed turn at its whole reservation.

| Folder | Code | Mode | Conversations | Spend |
|---|---|---|---|---|
| `run-1` | `9c7c7ca` (main `0d0e57b` plus the runner's `--turns`) | `steps` | all six | USD 1.17 |
| `table-control-V2` | `e037c1d` | `table` | V2 only: the same commit on the table, to tell a `steps` fault from a shared one | USD 0.16 |
| `rerun-V3` | `b1ec0ae` (with the fix below) | `steps` | V3 only: the fix, live | USD 0.48 (0.29 of it one call of unknown cost, held at its worst case) |

**Total: USD 1.81 at most** (USD 1.52 known, 0.29 held for one call whose cost the provider did not report).

## Results

Rules: 1 lost ceilings or used refusals; 2 rejected offers shown again; 3 facts without a page read in that turn
(every card shown was read in that turn); 4 ends with suitable options or a correct "nothing found". Code marks rules
1-3 on every turn and rule 4 at the end.

| | Turns | 1 | 2 | 3 | 4 | Outcome | Time | USD |
|---|---|---|---|---|---|---|---|---|
| V1 en laptop | 5 | 0 | 0 | 0 | yes | options at $800 (one card); "the first one it is" asked "Which option do you mean?" | 257 s | 0.25 |
| V2 arabizi phone | 5 | 0 | 0 | 0 | **no** | 256GB never applied: Scout asked "Switch to iPhone 16 256GB?" and the scripted buyer never said yes; ended on 128GB cards | 185 s | 0.27 |
| V3 ar tablet | 5 | 0 | 0 | 0 | yes | options; "would used be cheaper?" got new options and no word on used (fixed, see below); undo asked (row 13) | 139 s | 0.15 |
| V4 en monitor | 5 | 0 | 0 | 0 | yes | options; "compare the first two" re-opened both cards (2 shop requests, no search) | 145 s | 0.19 |
| V5 ar headphones | 5 | 0 | 0 | 0 | yes | options up to $70; "the first is nice but cheaper" asked "Which option do you mean?" | 134 s | 0.12 |
| V6 arabizi laptop | 5 | 0 | 0 | 0 | yes | options; used asked, then closed; "fi gheiro?" searched three new 16GB laptops | 154 s | 0.18 |
| **Total** | 30 | **0** | **0** | **0** | **5 / 6** | | 17 min | 1.17 |

Rules 1-3 held in all 30 turns; rule 4 in 5 of 6 (the go line is 5 of 6). No turn failed and none hit a limit.

**Re-run of V3 on the fixed code (`rerun-V3`, beside run 1, never instead of it):** rules 1-3 held in all 5 turns and
it ends with options. Turn 3 now ends with the can't-tell line in Arabic. In the same turn the claim checks removed
an unverified amount ("$55.00") and two unsupported specs from the model's summary, and code's fixed wording was
shown instead: the checks working as designed. Turns 4 and 5 asked "Which option do you mean?" (below).

### Comparison with `table` on the same conversations

| | Rule 1 | Rule 2 | Rule 3 | Rule 4 |
|---|---|---|---|---|
| `table`, #650 run 1 (`fe239fb`) | 0 in 30 turns | 0 | 0 | 5 / 6 (V2 lost 256GB) |
| `table`, #650 re-runs after four fixes (`19ca8ce`) | 0 | 0 | 0 | 6 / 6 |
| `table`, V2 on this code (`table-control-V2`) | 0 in 5 turns | 0 | 0 | V2 **no**, the same way as `steps` |
| **`steps`, run 1** | **0 in 30 turns** | **0** | **0** | **5 / 6** (V2) |

V2 fails the same way on both paths at this code. Turns 2-4 never reach the run: the swap question, the stricter
maximum and the rejection are code rows in both modes. So the failure comes from a rule both modes share, not from
`steps`. Since the #592 review, F2 no longer switches the exact model on its own: it asks "Switch to iPhone 16 256GB?"
and only a yes applies it. The #650 re-run passed V2 on the earlier F2, which switched without asking. The scripted
buyer sends its next message whatever Scout asked, so "256GB" stays a question. This is by design (the swap rule of
the #592 review, revision row 13 for loosenings), and is kept.

### Time and cost per turn

| Turn | Steps: path | s | USD | Table (#650 run 1): path | s | USD |
|---|---|---|---|---|---|---|
| V1 t1 | first search | 154 | 0.071 | first search | 171 | 0.121 |
| V1 t2 | **run** | 76 | 0.171 | search | 71 | 0.122 |
| V1 t3 | refine | 9 | 0.003 | search | 73 | 0.123 |
| V1 t4 | refine | 9 | 0.003 | search | 71 | 0.130 |
| V1 t5 | ask | 8 | 0.003 | reply | 9 | 0.005 |
| V2 t1 | first search | 67 | 0.082 | first search | 65 | 0.083 |
| V2 t2 | ask | 8 | 0.002 | search | 45 | 0.043 |
| V2 t3 | refine | 9 | 0.003 | refine | 10 | 0.004 |
| V2 t4 | refine | 9 | 0.004 | refine | 10 | 0.004 |
| V2 t5 | **run** | 92 | 0.180 | search | 73 | 0.089 |
| V3 t1 | ask | 8 | 0.950 | ask | 9 | 0.950 |
| V3 t2 | background search | 58 | -0.858 | background search | 55 | -0.862 |
| V3 t3 | **run** | 54 | 0.050 | answer | 8 | 0.002 |
| V3 t4 | refine | 10 | 0.004 | refine | 9 | 0.003 |
| V3 t5 | ask | 8 | 0.004 | ask | 8 | 0.004 |
| V4 t1 | first search | 84 | 0.155 | first search | 78 | 0.105 |
| V4 t2 | refine | 10 | 0.003 | refine | 9 | 0.002 |
| V4 t3 | **run** | 35 | 0.029 | answer | 11 | 0.003 |
| V4 t4 | reply | 8 | 0.004 | reply | 8 | 0.003 |
| V4 t5 | ask | 8 | 0.003 | ask | 9 | 0.003 |
| V5 t1 | first search | 62 | 0.082 | first search | 60 | 0.084 |
| V5 t2 | **run** | 39 | 0.029 | search | 56 | 0.073 |
| V5 t3 | ask | 10 | 0.004 | search (network down) | 103 | 1.000 |
| V5 t4 | refine | 15 | 0.004 | refine | 10 | 0.003 |
| V5 t5 | reply | 8 | 0.002 | reply | 8 | 0.002 |
| V6 t1 | first search | 59 | 0.058 | first search | 63 | 0.109 |
| V6 t2 | ask | 8 | 0.003 | ask | 8 | 0.002 |
| V6 t3 | refine | 9 | 0.003 | refine | 10 | 0.003 |
| V6 t4 | refine | 9 | 0.004 | refine | 9 | 0.003 |
| V6 t5 | **run** | 68 | 0.112 | search | 62 | 0.110 |

The table's path differs in some rows because main changed between the runs (F1-F4 of #650 and the review), not only
because of the mode. V1 turns 3-4 searched in #650 run 1 before F1, and V2 turn 2 searched before the swap question
existed. The V3 turn 1 and 2 amounts are the background search's reservation and its settlement.

- **Questions about shown cards are slower and dearer on `steps`.** V3 turn 3 took 54 s (83 s in the re-run) against
  8 s, and V4 turn 3 took 35 s against 11 s. They cost USD 0.03-0.05 against 0.002-0.003. The table answers them in
  code from a re-read with no model call. The run re-opens or searches with the model.
- **Turns that search take about as long.** Runs that searched took 68-92 s, against 62-73 s for the table's
  searches. The run re-reads the cards on screen before deciding, which costs a little more (V1 t2 USD 0.17 against
  0.12; V2 t5 0.18 against 0.09).
- **Runs that only re-read are cheaper than a search.** V5 t2 ("show me what you have") re-opened the three cards on
  screen (3 shop requests) in 39 s for USD 0.03, where the table searched again (56 s, USD 0.07).
- **Code turns are unchanged:** 8-15 s and about USD 0.003 on both paths (17 such later turns on `steps`).

## Each turn that missed its check, with its fix or reason

| Turn | Check | What happened | Fix or reason |
|---|---|---|---|
| V3 t3 | says whether used is cheaper, or can't tell | the run answered with new options and said nothing about used | **Fixed** (`e037c1d`): the table's #592 F4 line ("only new offers were read, so I can't tell; say so to include used ones") was in `_answer` only. `conversation_steps.run_output` now adds it, in the buyer's language, when the list is new only and the message mentions used, refurbished or open-box items. No used price is stated and used stays closed. Test: `UsedQuestionTests.test_would_used_be_cheaper_says_it_cant_tell_in_the_run_too_and_used_stays_closed`. Live in `rerun-V3`. |
| V2 t2-t5 | 256GB applied; only 256GB offers | "Switch to iPhone 16 256GB?" asked, never answered; ended on 128GB | **By design, shared with `table`** (above). Not changed. |
| V1 t5, V5 t3, rerun V3 t4-t5 | "the first one it is", "the first is nice, but cheaper", "remove the second" | Scout asked "Which option do you mean?" | **By design** (review of #592, findings 1-4): when the reader's card and code's ordinal on the newest list disagree, Scout asks rather than guessing. Card numbers keep counting across searches (a run shows #1 and #5 together), and the reader can read "the second" as card number 2. Same rule on both paths; no rule was broken and each conversation still ended with options. A reader change would touch the evaluated reader (`reader-1`), so it is reported, not changed here. |
| V3 t5 | the dropped offer is allowed again | asks "Bring back 5. Redmi Pad 2 11-inch?" | By design (row 13): every loosening is confirmed with one tap. |
| V6 t2 | may show refurbished, labelled | asks "include used or refurbished?" | By design (row 13). |

## Decision

The rule set before the run: make `steps` the default only if rules 1-3 hold in every turn, rule 4 is at least 5 of 6,
and `steps` is not worse than `table` on those rules. All three hold:

- rules 1-3: 0 / 0 / 0 in all 30 turns of run 1, and in the 5 turns of the re-run;
- rule 4: 5 of 6;
- not worse than `table`: rules 1-3 are 0 on both paths, and V2 fails rule 4 on `table` at the same code in the same way.

So `steps` is the default from `b1ec0ae` (`DEFAULT_TURN_MODE` in `app/scout/conversation_turn.py`).
`TECHSCOUT_CONVERSATION_TURNS=table` keeps the one-step table as the fallback, and `run` stays selectable. The price is
speed and money on questions about shown cards: 35-83 s and USD 0.03-0.05 against about 10 s and USD 0.003. That is
reported here and in [`docs/decisions.md`](../../../../../docs/decisions.md). Speed was not a pass rule.

## Limits seen, not fixed here

- A run that re-shows earlier cards can list them in a different order from their numbers. V5 t2 showed 2, 1, 3, so
  "the first" then meant card 2 on the newest list, and Scout asked. The order is the model's (the search prompt in
  `agent.py`).
- The model's own wording can still be odd where the checker allows it. V2 t5 said "not confirmed: Under $1,000" for
  an $840 card. The prices on the cards are code's.
- These six conversations are the builder's development set. Unseen conversations (#591 tests B and C) have not run on
  either path.
