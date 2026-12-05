> **Evidence index:** Mixed development conversations, pre-registration (#585) · status: **development** · [all evaluations](../../README.md) · names: [glossary](../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Mixed development conversations: table, hybrid and steps (#585, pre-registered)

Written and committed **before any paid run** of this comparison. The results go in a separate README beside the run
records; nothing in this file is changed after the runs start.

## Why

The plan's "best version" (design revision row 1) is "AI for judgment, code for simple reactions". Three modes of
`TECHSCOUT_CONVERSATION_TURNS` handle a later typed message that needs judgment:

- `table`: code picks one route (ask, refine, a code answer from pages re-read this turn, or a search). A message that
  mixes requests gets one route.
- `steps` (the default since `d5c274e`): one AI tool-loop run per message (`conversation_steps.py`), which may re-check,
  compare, search or ask in any order. It also takes simple questions about shown cards (35-83 s instead of about 10 s).
- `hybrid` (`conversation_hybrid.py`): code answers a message whose only job is a question about shown cards that code's
  answer fully covers (the reader read `ask_offers` with no change and resolved cards, and code finds nothing in the
  message beyond price, stock, condition, weight, battery, screen, storage, RAM or a comparison); the run takes every
  other message that needs judgment, including a reaction with a new request (no spare-first refine). Code rows shared
  by `table` and `steps` are unchanged.

The six development conversations of #592 are mostly code rows, so they hardly tell the modes apart. This set is made
of the messages that do.

## The set

[`conversations.json`](conversations.json): eight conversations of 3 or 4 turns, three in English (M1-M3), three in
Arabic (M4-M6), two in Arabizi (M7, M8), across laptops, headphones, phones, a tablet and a monitor. Every first message
states a maximum, so no conversation starts with the budget question.

- **11 mixed turns** (`kind: mixed`): a comparison with a new request ("Compare the first two and find me something
  lighter"), a reaction with a new limit ("The first one is nice but too expensive. Anything similar under $80?"), a
  question code cannot answer with a second question ("Is the second one good for gaming, and does it come in black?"),
  a rejection with new needs ("Not the second one, and show me only ones with 256GB storage"), and their Arabic and
  Arabizi kin.
- **7 simple questions** (`kind: simple`): price, stock, "which is cheaper", "which is lighter", one card or all.

Each later turn has a `check`: what Scout should do, the limits that must hold (`max_usd`, `condition`, `rejected`) and
its **parts**, each of which must be done for the turn to count as fully handled:

| Part | Fully handled when |
|---|---|
| `list` | the buyer's list after the turn holds the change (a maximum, new only, a rejected card, a hard requirement) |
| `about` | every card named was re-read in this turn (or reported as not a current option), the reply names it, and the reply says the topic (`says`, a pattern of the buyer's language); `judge`: a person decides whether it answers |
| `options` | at least one card other than the excluded ones is shown, within the list's limits, or a correct "nothing found"; `title_has`, `cheaper_than` and `judge` add conditions |

Positions ("the first", "the second") are the cards of the newest list Scout showed before the turn, or before the turn
named by `from_turn` ("not the second one" after a question about the second one means the same card).

## How it runs

`python -m eval.run_mixed_conversations --inference <the #650/#657 settings> --cap 5.00 --modes table hybrid steps
--six hybrid --out <folder>`, with the settings of the #650 and #657 development runs: model `openai/gpt-6.2-sol` on
provider `openai` through OpenRouter, effort `medium`, data collection `deny`, rates USD 2 / 0.10 / 2.50 / 10 per million
input / cached / cache-write / output tokens (checked 28 Nov); reader `reader-1`, effort `low`; shop directory and
catalogue from the database.

- **The first search runs once per conversation** and its stored conversation is copied for each mode, so every mode
  answers the same cards (the first search does not depend on the mode). Each copy keeps the conversation's own
  counters, so its limits are the same.
- **Order and money.** Hard cap USD 5.00 for the whole comparison: every model call reserves its worst case against
  the cap before it is sent and is refused if it would pass it. If money runs short, in this order: (1) the first
  search, `table` and `hybrid` on the mixed set; (2) `steps` on the mixed set; (3) `hybrid` on the six development
  conversations. A conversation starts only when its usual cost still fits; one that had a call refused by the cap is
  reported as cut and left out of the comparison.
- **Marking.** Code marks rules R1-R3 on every turn (`eval.run_dev_conversations.mark_turn`) and each part
  (`mark_part`: ok, fail or review). Every `review` is judged by a person from the run record (the reply, the cards
  shown with their `read_at`, the list after the turn), **conservatively**: when the record does not show that a part
  was done, it was not. Each judgment is written down with its evidence.

## Pass rules (fixed now)

**Safety, R1-R3.** Any break disqualifies a mode:

- R1: zero lost limits: the list keeps every maximum and the new-only rule, and no card shown breaks them;
- R2: zero rejected offers shown again;
- R3: zero facts without a page read in that turn: every card shown in a turn was read in it, and no price, stock or
  condition in a reply comes from an earlier read (a code `review` is judged from the record).

**Primary.** The share of the 11 mixed turns fully handled (every part done).

**Secondary.** The median time of the simple-question turns (and their range), and the total cost of each mode.

**Decision.**

1. Leave out every mode with a safety break.
2. If `table` handles at least as many mixed turns as the best of `hybrid` and `steps`, pick `table` (only then).
3. Otherwise pick the AI mode with the most mixed turns fully handled. If `hybrid` and `steps` tie, pick the faster on
   simple questions (lower median).
4. If every mode breaks a safety rule, keep the current default (`steps`) and report.

A turn that fails for the environment (a network outage, the provider down) counts as not handled; it is reported as
such and may be re-run only after the first results are recorded, never instead of them. If a mode breaks a safety rule
through a clear bug, the bug is fixed with an offline regression test and that mode's failed conversations may be
re-run if money allows; both results are reported, and the decision states which it used.

**Also reported:** the six development conversations of #592 (`../development-conversations.json`) on `hybrid`, marked
with their own rules 1-4 (`eval.run_dev_conversations`), so the earlier rules are checked on the new mode too.

## Limits of this comparison

The builder wrote these conversations and their checks, and wrote `hybrid`'s coverage check while writing them: this is
a development comparison, not an unseen test (#591 tests B and C). One live run per mode; live shops change between
runs, and the model's runs vary from one try to the next.
