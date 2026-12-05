> **Evidence index:** Before and after checks of the PR #689 fixes · status: **development** · [all evaluations](../README.md) · names: [glossary](../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# PR #689: the fixes, before and after, on development checks (4 Dec 2026)

**Not an evaluation result.** These checks were written knowing the five bugs, to see whether the fixes work in live
runs and whether anything got worse. #610 stays the reported result. No sealed #610 item or product was used.

## Conditions

- **Before:** main at `fa64721`, which is Scout `437c4ba` plus docs, results and the OpenTelemetry pin.
- **After:** this branch at `440080a` plus the main merge. That is before the review fix `5cb0406`, which only adds a question for conditional used or storage changes; none of these conversations has one.
- **Timing:** both ran at the same time, 4 Dec around 18:30 to 19:30 UTC, on Ahmad's laptop.
- **Route and setup:**
  - The hosted page's model route: `openai/gpt-6.2-sol`, medium effort.
  - Messages: `append`.
  - The shop directory and the latest catalogue from the database.
  - Live shops through SafeWeb.
- **Spend:** USD 4.75 in all.
  - Targeted conversations: USD 1.01 before, 1.34 after.
  - #626: USD 1.24 before, 1.15 after.

## 1. Targeted conversations (`conversations.json`, `expectations.json`, `mark.py`)

18 made-up conversations, replayed with `eval/chat_replay_665.py`:
- L01–L10 change the buyer's list in English, Arabic and Arabizi.
- S01–S08 are single requests.

The expectations were written before any run. `mark.py` rebuilds the buyer's list from the changes Scout reported and
counts lines by simple patterns that don't use Scout's own checker.

| | Before | After |
|---|---|---|
| Clearly typed change applied (L01–L05, L10) | 1 / 6 | **6 / 6** |
| Change that must wait held (L06–L09: conditional, question, someone else's words, unsure) | 4 / 4 | 4 / 4 |
| Offers shown over the maximum or not new against "new only" | 0 | 0 |
| "Before VAT" lines in replies | 17 | **0** |
| "The page doesn't state ..." lines | 3 | 2 |
| Offers marked new or unknown whose page shows a used condition | 0 | 0 |

**How to read it:**
- **Before:** L01–L05 ended on a Yes/No question, so the change was still pending. With only two turns, this check shows
  that the new version applies the change at once. It doesn't show the old loss on a third, non-"yes" reply; the unit
  tests and #610 cover that.
- **The 2 remaining "doesn't state" lines** are the model's words about condition, and they are true: the pages read
  name no condition.
- **No used-condition page came up** in these runs, so bug 3 is shown only by its unit tests.

## 2. Simulated buyers on synthetic shops (#626 goals, `sim626-before/`, `sim626-after/`)

| | Before | After |
|---|---|---|
| Pass (suitable offer or correct nothing found, no false fact, no broken limit) | 25 / 25 | 25 / 25 |
| False facts / broken limits | 0 / 0 | 0 / 0 |
| Buyer inputs in all | 82 | 75 |
| Yes/No taps the buyer needed | 6 | 1 |

Nothing got worse. Buyers needed fewer turns, because a typed change no longer waits for a tap.

## Limits

- The sets are small and were written by the builder.
- The checks are by code, so this doesn't grade answer quality.
- The comparison with the control, ChatGPT or Claude is unchanged: that needs a fresh blind set.
- The #591 reader re-test is still owed before this version is called final.
