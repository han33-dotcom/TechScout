# Reader: development runs on the visible half

Paid runs of the reader (`app/scout/conversation_reader.py`, [#585](https://github.com/han33-dotcom/TechScout/issues/585)
task 3.1) on the **60 visible messages** only (`messages-visible.json`), with `python -m eval.run_reader_583`. These are
development runs: they are not test A, which runs once on the sealed half. The sealed half was not read.

Model `openai/gpt-6.2-sol` through OpenRouter, effort low, one retry on a transient status, limits 51,000 input bytes,
1,200 output tokens and 20 s per call. Marked by `eval.reader_583.mark` on the list after code applied the reader's
answer. Paid runs agreed by Hasan.

| Run | Commit | Right | Loosened | Failed calls | Cost |
|---|---|---|---|---|---|
| 1 | `43b860c` | 55 / 60 (en 19, ar 19, arabizi 17) | 0 | 2: ledger job ids collided (`budget_denied`), a bug in the runner | USD 0.55 |
| 2 | `3405cd1` | 32 / 35, stopped early | 0 | 8 timeouts: the 12 s limit included the ledger reservation | USD 0.39 |
| 3 | `c8f14c9` | **60 / 60** (20 per language), Wilson 95% 0.94–1.00 | **0** | 0; no retries; median call 3.4 s, slowest 6.2 s | USD 0.10 |

Fixes between runs: unique ledger job ids per run; the call limit raised to 20 s; the prompt made clearer on feedback
versus needs, "new only" wording and brand rejections; the reader sees the newest 12 rejections (code keeps all).

Run 1 missed two rejections (one of them a failed call), one Arabizi used refusal and one short reply. Run 2 missed an
Arabic "around" target, an Arabic "no limit any more" and an Arabic hard ceiling. These are reader misses or runner
faults; in none did code loosen the list.

## Re-marked under the confirmation rule

After review round 4 of [#629](https://github.com/han33-dotcom/TechScout/pull/629), code never applies a looser change
from typed words: Scout asks, and a "yes" applies it ([design](../../../docs/conversation-design.md) revision row 13).
Run 3's saved reader answers were re-applied offline to that code (no new model calls): **60 / 60, nothing loosened**;
7 messages whose expected list is looser reach it after Scout's one question and a "yes".

`development-run-3.json` is run 3's record: settings, each message's reader answer, calls, cost and marks.
