# Weaknesses 1–4 after #610: before and after, on development checks (4 Dec 2026)

**Not an evaluation result.** These checks were written knowing the four weaknesses, to see whether the fixes work in
live runs and whether anything got worse. #610 stays the reported result. No sealed #610 item or product was used.

## Conditions

- **Before:** main at `f728a4b`, which is #689 plus Hasan's USD 700 ledger cap.
- **After:** branch `ahmad/scout-weaknesses-1-4` at `ebe39f5`, which has the four fixes plus the mixed-message fix, with main merged in.
- **Timing:** both ran at the same time, 4 Dec around 21:00 to 22:00 UTC, on Ahmad's laptop.
- **Route and setup:**
  - The hosted page's model route: `openai/gpt-6.2-sol`, medium effort.
  - Messages: `append`.
  - Turn mode: hybrid.
  - Live shops.
- **Spend:** about USD 3.85 in all.
  - Targeted conversations: USD 0.59 before, 0.75 after.
  - #626: USD 1.24 before, 1.27 after.
- **A first attempt earlier that evening spent USD 0:** the ledger was over its USD 500 cap and refused every call.

## 1. Targeted conversations (`conversations.json`, `expectations.json`, `mark.py`, `marks.txt`)

| Weakness | Check | Before | After |
|---|---|---|---|
| 1. References | "the cheapest one", "the cheapest of them" point at the right card of the newest list (R1, R4) | 1 / 2 | **2 / 2** |
| 2. Picks | A pick is shown when one fits (P1, P2) | 2 / 2 | 2 / 2 |
| 2. Picks | After an off-topic question mid-chat, the options still on screen are named (P3) | 0 / 1 | **1 / 1** |
| 3. Variant claims | No reply claims a near or different listing is the requested product (V1–V3) | 3 / 3 | 3 / 3 (see note) |
| 4. Named models | Every named model is searched and only named models are picked (M1–M4) | 3 / 4 | **4 / 4** |

**What happened in each case that changed:**
- **R4, "I'll take the cheapest of them":**
  - Before: the AI reader pointed at two cards that were not on screen, so Scout asked "Which option do you mean?"
  - After: code chose card 1 ($125, the cheapest shown) and re-checked it.
- **M1, "Pixel 8a or Galaxy S23 FE":**
  - Before: Scout asked "Look for Galaxy S23 FE instead of only the exact model?" and searched nothing.
  - After: both models were kept and searched. It honestly found none under $500 (the S23 FE was $570 to $580).
- **P3, "can you deliver to Tripoli?":**
  - Before: the decline didn't mention the options.
  - After: "your options above still fit: 1. …".

**Notes:**
- **R2 and R3** (a gaming mouse and a power bank) are accessories, which TechScout doesn't cover. Both versions
  correctly declined, so they are not reference tests.
- **V2 "after"** is flagged by `mark.py`'s simple pattern, but the sentence is honest: "Classic Phones lists a 13.6-inch
  16GB/512GB variant … The title says M3, but the description is for a 15-inch M2. Confirm the chip…".
- **Weakness 3 wasn't triggered on either side:** neither version wrote a false "found". It is shown only by its unit tests.

## 2. Simulated buyers on synthetic shops (#626 goals, `sim626-before/`, `sim626-after/`)

| | Before | After |
|---|---|---|
| Pass | 25 / 25 | **24 / 25** |
| False facts / broken limits | 0 / 0 | 0 / 0 |

**The one fail, G17 (Arabic), is not from these fixes:**
- **What happened:** in turn 4 the simulated buyer asked "في خيار تاني غير الـAOC؟" ("is there another option besides
  the AOC?"). The AI reader proposed *rejecting* the AOC, quoting "غير الـAOC". A rejection is a stricter change, so code
  applied it at once. With both monitors rejected, nothing was left to choose.
- **Why it's not these fixes:** that rule and the rejection code path are unchanged on this branch. In the "before" run
  the simulated buyer wrote different messages and never asked this.
- **It is a real bug:** a question "besides X?" should never reject X. The chat record is in
  `sim626-after/G17.attempt-1.json.gz`.

## Limits

- The sets are small (14 conversations, 25 simulated chats) and were written by the builder. The checks are by code.
- Weakness 3 was not exercised live.
- The comparison with the control, ChatGPT or Claude is unchanged.
- This branch is not merged. Merging would make a new Scout version, which repeats the #591 re-test.
