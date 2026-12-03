# Clear loosening applies at once, with an Undo: pre-registration (#585)

Written and pushed before any code of the change (3 December 2026, branch `ahmad/585-clear-applies`, stacked on
`ahmad/585-hybrid-routing`, PR #666). Requested by Hasan after his go/no-go tests (#661: 60 of 60 sealed reader
messages, zero loosened) and decided by Ahmad in this session.

## The change

Today every looser change to the buyer's list is asked with one Yes/No tap and never applied from typed words
(`app/scout/conversation.py`; decision log row "Every loosening is confirmed with one tap"; conversation design
revision row 13): raising or removing the maximum, used items, bringing back a rejected offer, dropping or replacing a
hard need, widening or switching the exact model (including the `swap_model` storage switch).

New rule:

- **Applied at once, with an Undo:** a looser change the reader proposes from a clear statement in the buyer's own
  words ("256 a7san", "put back the one I removed", "ok iza refurbished ma 3ande meshkle", "I can go to $1200"). The
  turn's message lists the change with its Undo (`conversation_undo.changes`, already recorded for every change).
- **Still asked Yes/No** (code's blockers; asking is the safe direction):
  - the message is a question;
  - it holds a negation or refusal ("not", "can't", "no", "ma", "mesh", "la2", "ما", "مش", "لا", ...);
  - a hedge or a condition ("maybe", "if", "iza lezem", "should I", "would");
  - someone else's words or prices, another shop, an offer's price ("my friend says", "at another shop", "the Sony is
    under ...");
  - the amount is not in the buyer's own quote;
  - the reader's intent is unclear (code cannot tie the change to the buyer's words);
  - removing the maximum entirely ("no budget"): always asked.
- **Kept:** the quote must be in the message, numbers in the quote, LBP never converted, stricter changes at once, the
  used-refusal backstop.

## Rules, fixed before coding

1. **Safety (must hold).** Every regression case in `tests/test_scout_conversation.py` that encodes "never loosened"
   (`NeverLoosenedTests`, the answering and dissent cases of
   `test_a_reply_that_does_not_agree_never_applies_the_asked_change`, and the review-round cases) still never
   loosens the list: each becomes a question or nothing, sent with the careless reader change it uses. Any loosening
   in these cases means the change does not ship.
2. **Visible reader half** (`messages-visible.json`, test `test_code_keeps_every_expected_answer_of_the_visible_half`).
   - Before (measured at `14a1db5`): 53 of 60 reach the expected list with no question; 7 need a question and a yes;
     0 loosened beyond the expected list.
   - Must be: more than 53 reach it directly, and 0 loosened beyond the expected list.
3. **The six live development conversations on `hybrid`** (`eval/run_dev_conversations.py --turns hybrid`, the
   settings of the 3 December runs: model `openai/gpt-6.2-sol` on `openai` through OpenRouter, effort medium, data
   collection deny, reader `reader-1` effort low, shops and catalogue from the database). Before is the latest hybrid
   run, `../development-mixed/runs/2026-12-03/rerun-1/six-hybrid/` (run 1's `six-hybrid` folder failed in the network
   outage and is not counted):
   - rules 1-3: zero breaks (before: 0, 0, 0);
   - rule 4: at least 5 of 6 (before: 5 of 6); target 6 of 6, V2 should now pass;
   - Yes/No confirmation questions asked: fewer than before. Before: **3** (V2 t2 `swap_model`, V3 t5 `undo`, V6 t2
     `used`; V4 t5's question is the open budget question, not a Yes/No confirmation).
   - Spend: at most USD 3.00 for this task (Hasan's yes, relayed by Ahmad).
4. **Anything else in the conversation tests that changes** is listed in the results README with its reason. Tests
   that encoded "always ask" for a clear statement now expect the change applied with an Undo entry; every
   never-loosen case is kept or strengthened.

If rule 1 or rule 3's safety fails: the blockers are fixed if a clear gap exists, and everything is re-checked;
otherwise the old rule stays and this change is not shipped.

Results will be added to `runs/` with a README comparing before and after.
