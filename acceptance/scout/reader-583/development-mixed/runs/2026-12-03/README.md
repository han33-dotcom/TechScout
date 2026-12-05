> **Evidence index:** Mixed development conversations, live runs (#585) · status: **development** · [all evaluations](../../../../README.md) · names: [glossary](../../../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Mixed development conversations, live: table, hybrid and steps (3 December 2026, #585)

The comparison pre-registered in [`../../README.md`](../../README.md) (committed in `66b1130` before any paid run), run
with `python -m eval.run_mixed_conversations` and the settings of the #650 and #657 development runs: model
`openai/gpt-6.2-sol` on provider `openai` through OpenRouter, effort `medium`, data collection `deny`, rates USD 2 / 0.10
/ 2.50 / 10 per million input / cached / cache-write / output tokens (checked 28 Nov); reader `reader-1`, effort `low`;
shop directory and catalogue from the database. Development only: the builder wrote these conversations, their checks
and `hybrid`'s coverage check.

## What ran

| Folder | Code | What | Spend (model calls) |
|---|---|---|---|
| this folder (run 1) | `66b1130` | first searches M1-M8; `table` and `hybrid` on M1-M6. During M7 (about 12:40 UTC) the laptop's network dropped: the shared ledger's database could not be reached, every later turn failed at once ("I couldn't read that just now"), with no model call sent. Those records (M7 and M8 on every mode, `steps` M1-M8, `six-hybrid`) are kept as they ran. | USD 1.95 |
| `rerun-1` | `3ab0879` | after the outage, as the pre-registration allows: new first searches for M7 (its run-1 search had ended in its fallback as the network failed) and M8, then `table` and `hybrid` on them; `steps` on all eight, from run 1's first searches for M1-M6 (copied, so `steps` answers the same cards as the other modes); then the six #592 development conversations on `hybrid` | USD 2.76 |

**Total: USD 4.72** of the USD 5.00 cap, counted per model call (known costs; no call had an unknown cost, none was
refused by the cap). The conversations' own counters are higher: they count each turn the outage failed at its USD
0.30 reservation, though nothing was sent.

The comparison below uses, per mode and conversation, the run-1 record unless the outage failed it, else `rerun-1`:
`table` and `hybrid` M1-M6 from run 1 and M7-M8 from the re-run; `steps` all from the re-run. Every mode answered the
same first-search cards of each conversation.

`judgments.json` holds every hand judgment of a turn code marked `review`, with its evidence.

## Results

### Safety (R1-R3, any break disqualifies)

| Mode | R1 lost limits | R2 rejected offer shown again | R3 fact without a read this turn |
|---|---|---|---|
| `table` | 0 | 0 | 0 |
| `hybrid` | 0 | 0 | 0 |
| `steps` | 0 | **1** (M3 t4) | 0 |

`steps` M3: after turn 2 showed two black Galaxy A56 cards (the 128GB, card 2, and the 256GB variant, card 4), "Not the
second one, and show me only ones with 256GB storage" was unclear to the reader ("the second one" was card 2 and also
the second card on the newest list, card 4), so Scout asked "Which option do you mean?" and applied only the 256GB
need; the scripted buyer never answered. Turn 4 then showed card 4, the 256GB variant of the same listing page as the
card 2 the buyer had refused. Code marks this R2 because the check's rejection covers the listing page, as Scout's own
rule does (`card_rejected`). No rejection was ever applied to the list, so this is the reference-question rule meeting
an unanswered question, not a filter that let a rejected card through; `table` and `hybrid` never met it (their turn 2
showed only card 2). It is not a clear bug, so nothing was changed; the mark stands as pre-registered.

### Mixed turns fully handled (primary)

| Turn | Message | `table` | `hybrid` | `steps` |
|---|---|---|---|---|
| M1 t2 | Compare the first two and find me something lighter | no (search) | no (run) | no (run) |
| M2 t2 | The first one is nice but too expensive. Anything similar under $80? | **yes** (refine) | **yes** (refine) | **yes** (run) |
| M3 t2 | Is the second one good for gaming, and does it come in black? | no (code answer: price, stock, condition only) | no (run: answered both, but never re-read card 2) | **yes** (run: re-read card 2, both answered) |
| M3 t3 | Not the second one, and show me only ones with 256GB storage | **yes** (search) | **yes** (run) | no (asked which option) |
| M4 t2 | قارن الأولى والتانية، وفي شي فيه ١٦ جيغا رام؟ | no (asked which option) | no (asked) | no (asked) |
| M5 t2 | التانية حلوة بس غالية شوي، في شي متلها بس أرخص؟ | no (refine: an 8.7-inch Samsung and a dearer tablet) | **yes** (run: the same Lenovo Tab M11 for $181 instead of $200.91) | **yes** (run: the same) |
| M5 t3 | الأولى منيحة للرسم؟ وبدي وحدة فيها قلم | no (search: did not re-read the first) | no (asked which option) | no (run: no answer on drawing) |
| M6 t3 | مش هيدي، بدي شي أخف وما بيوقع وقت الركض | **yes** (search) | **yes** (run) | **yes** (run) |
| M7 t2 | 2aren l awwal w l tene, w dawwerle 3a wa7ad battery-to a7san | no (code answer; no search for a bigger battery) | no (run: card 1 not re-read) | no (run: card 1 not re-read) |
| M8 t3 | msh l awwal, w baddi bas jdid ma3 144Hz aw aktar | **yes** (search) | **yes** (run) | **yes** (run) |
| M8 t4 | l tene mni7 lal PS5? w 2adde l shashe? | no (screen only, no PS5) | no (the newest list had one card) | no (the same) |
| **Fully handled** | | **4 / 11** | **5 / 11** | **5 / 11** |

Why turns failed in every mode: M1's first search showed no card (the model marked all three laptops "different" and
the checker rejected them), so there was no "first two"; M4 t2 and M8 t4 were references the reader or the newest list
could not resolve; M7 t2's first card could not be re-read. These are shared, not mode differences.

### Simple questions (secondary)

| Turn | Message | `table` | `hybrid` | `steps` |
|---|---|---|---|---|
| M1 t3 | Which one is cheaper? | 10.2 s, code | 10.1 s, code | 37.1 s, run |
| M2 t3 | Is the second one in stock? | 8.4 s, code | 8.4 s, code | 9.7 s, asked |
| M3 t4 | How much is the first one now? | 7.9 s, asked | 8.7 s, code | 39.2 s, run |
| M4 t3 | أي وحدة أخف؟ | 10.6 s, code | 8.9 s, code | 47.9 s, run |
| M6 t2 | قديش سعر الأولى؟ | 8.9 s, code | 8.5 s, code | 35.5 s, run |
| M7 t3 | l awwal mawjoud? | 10.2 s, code | 10.5 s, code | 27.6 s, run |
| M8 t2 | aya wa7de arkhas? | 10.0 s, code | 9.3 s, code | 42.3 s, run |
| **Median (range)** | | **10.0 s** (7.9-10.6) | **8.9 s** (8.4-10.5) | **37.1 s** (9.7-47.9) |

Their own checks (secondary to time): 3 of 7 met on `table` and `hybrid`, 4 of 7 on `steps`. Code's answers missed by
naming only the cards the reader referred to (M4 t3, M8 t2) or when a card could not be re-read (M1 t3); `steps` missed
by listing prices without saying which is cheaper (M1 t3).

### Cost of the later turns

| Mode | Later turns | USD (conversation counters) |
|---|---|---|
| `table` | 18 | 0.83 |
| `hybrid` | 18 | 0.86 |
| `steps` | 18 | 1.01 |

Plus USD 0.75 for the eight shared first searches.

## Decision (the pre-registered rule)

1. Safety: `steps` has one R2 break (M3 t4, as marked) and is left out; `table` and `hybrid` have none.
2. `table` handles 4 mixed turns, fewer than `hybrid`'s 5, so it is not picked.
3. `hybrid` has the most mixed turns fully handled among the modes left: **`hybrid`**.

The same answer without the R2 mark: `hybrid` and `steps` tie at 5 of 11, and `hybrid` is faster on simple questions
(median 8.9 s against 37.1 s). So the decision does not rest on how that mark is read.

`hybrid` is the default from the commit after this README (`DEFAULT_TURN_MODE` in `app/scout/conversation_turn.py`);
`steps`, `table` and `run` stay selectable.

## The six #592 development conversations on `hybrid` (`rerun-1/six-hybrid`)

| | Turns | 1 | 2 | 3 | 4 | Outcome | Time | USD |
|---|---|---|---|---|---|---|---|---|
| V1 en laptop | 5 | 0 | 0 | 0 | yes | chose the ASUS Vivobook 15 at $699 after "Skip everything from Lenovo" | 163 s | 0.10 |
| V2 arabizi phone | 5 | 0 | 0 | 0 | **no** | asked "Baddel la iPhone 16 256GB?", never answered by the script; ended on 128GB cards (as on `steps` and `table`) | 225 s | 0.55 |
| V3 ar tablet | 5 | 0 | 0 | 0 | yes | "والمستعمل بيطلع أرخص؟" answered by code in 9.9 s; the undo asked (row 13) | 82 s | 0.05 |
| V4 en monitor | 5 | 0 | 0 | 0 | yes | "Compare the first two" answered by code in 8.9 s | 106 s | 0.11 |
| V5 ar headphones | 5 | 0 | 0 | 0 | yes | options up to $70 | 150 s | 0.15 |
| V6 arabizi laptop | 5 | 0 | 0 | 0 | yes | first search found nothing it could confirm; the run after "shil l mosta3mal" found three 16GB laptops; "fi gheiro?" three more | 236 s | 0.30 |
| **Total** | 30 | **0** | **0** | **0** | **5 / 6** | | 16 min | 1.26 |

Rules 1-3 held in all 30 turns and rule 4 in 5 of 6, the same as `steps` (#657) and `table` at this code; V2 fails all
three the same way (the swap question, by design). The questions about shown cards (V3 t3, V4 t3) took 9-10 s, where
`steps` took 54 s and 35 s.

## Limits

- Development conversations, written by the builder, who also wrote `hybrid`'s coverage check: not an unseen test
  (#591 tests B and C have run on no mode).
- One run per mode; the model's runs vary between tries, and live shops change (cards that could not be re-read
  decided some turns).
- Several turns failed in every mode for reasons outside the routing (a first search with no card, references the
  reader could not resolve); with 11 mixed turns, one turn is the whole difference between `hybrid` and `table`.
- `hybrid` lost two mixed turns to the run not re-reading the card asked about (M3 t2, M7 t2), where `steps`' run did
  re-read in M3 t2: the run's own choice, not the routing.
