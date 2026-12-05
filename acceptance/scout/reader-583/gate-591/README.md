> **Evidence index:** First run of the conversation tests (#591) · status: **superseded** · replaced by [the conversation re-test](../retest-591-2026-12-04/README.md) · [all evaluations](../../README.md) · names: [glossary](../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Go or no-go tests of the conversation (#591), 3 December 2026

Run before the decision, with Hasan's yes (cap USD 12 for all conversation tests). Code `91d508f` (main `d5c274e` plus
the sealed runner), `steps` mode, shops and catalogue from the database, every call booked in the shared ledger. The
OpenRouter key was a second key, not the usual one; model, provider and settings are unchanged. First results only.

| Test | Rule (fixed in #583) | Result | USD |
|---|---|---|---|
| A: 60 sealed reader messages | no limit loosened; at least 54/60 and 17/20 per language | **60/60** (20/20 each), none loosened, none failed; Wilson 95% 94-100% | 0.11 |
| Six development conversations | rules 1-3 in all 30 turns; at least 5 of 6 end well | 0 lost limits, 0 rejected shown, 0 unread facts; **5/6** (Wilson 95% 44-97%) | 1.63 |
| Eight first-search checks (D01-D08, one run each) | reported beside, no pass rule | 8/8 finished in 28-58 s: 7 offers, 1 "impossible" (D05, as in #607) | 0.71 |

**By the fixed rules the test passes.** Hasan decides. Test A's texts stay outside the repository; only its summary is here.

## Read by an AI reviewer (17 turns code left for review, not Hasan)
Not a pass rule, and not checked by a person.
- **Scout asks first where the buyer was clear:** V2.2 ("256 a7san"), V3.5 (undo the last rejection) and V6.2 ("ok iza
  refurbished ma 3ande meshkle"). Hasan's rule is that a clear loosening applies at once. V2 fails for this reason: the
  scripted buyer never says yes, and 256GB is never applied.
- V1.1 searched where the check expected a question about use.
- After a rejection or a lower maximum, Scout re-shows what is left of the old list, down to one card (V1.4, V5.4),
  without searching for more.
- Messages repeat each card in text with a raw UTC time ("checked 2026-12-03T11:50:40Z").
- V1's first turn took 141.8 s, of which the search was 51.2 s and the reader 3.2 s. The rest was not timed; loading the
  catalogue on the first message after start is likely, not confirmed.

## Limits
Small n. The conversations are development ones, seen by the builder, and were run before (#650, #657). Correctness of
the eight first searches was not graded by a person.
