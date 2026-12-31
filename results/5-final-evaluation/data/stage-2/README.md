> **Evidence index:** Agentic engine evaluation, stage 2 · status: **headline** · [all evaluations](../../../README.md) · names: [glossary](../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Agentic experiment, stage 2: how the run went

How [Amendment 7](../notes/PROTOCOL.md) was carried out, with every departure. The runners, arms and settings are stage 1's
([stage 1 README](../stage-1/README.md)). The experiment's code is unchanged since `c900517` (as run; three checker fixes were added on main afterwards, #701 and #704), and LebTech ran with the
fixed driver (`bf6da22`). Results: [RESULTS.md](RESULTS.md).

## The run

- **Sealed set:** `Documents/techscout-sealed/agentic-2/items.json`, SHA-256 `7098e320…c62c`, checked by every runner
  before each item.
- **Order:** the coordinator `eval/agentic_stage1.py`. Each item's six arms started together. Most items ran two at a
  time (`--at-once 2`), each with its own app folders and one link reader shared by both.
- **Times:** first message 11:47 UTC, last reply about 17:05 UTC (5 Dec 2026). Final link reads at 18:47. Grading ran
  from 18:50 to 19:27.

## Departures

- **Experiment starts 30 s apart (`4fabea2`).** Two experiment runs that started at the same moment both refreshed
  the shop directory files at once. From then on, experiment starts were kept at least 30 s apart.
- **Codex plan limit.** At 14:39 UTC all three GPT arms hit the ChatGPT plan's usage limit. The runner waited until
  the stated reset. The GPT answers of **C03** and **C04** came about 1.5 hours after the other arms'. Those items'
  spans were 74 and 82 minutes, over the 60-minute limit.
- **Restarts.** A session restart stopped the run during **S07** and **S08**. Both were resumed from their saved
  records, and their spans were 2 h 08 and 2 h 11. S07's experiment arm was rerun once after a DNS failure.
  **S02**'s experiment arm started about 11 minutes after the other arms (span 12 minutes).
- **C11's experiment budget.** C11's experiment arm stopped on its per-item share of the experiment budget
  (USD 1.79) before finishing its five turns. It was resumed with a larger share and finished them about
  40 minutes later (span 46 minutes). The stage's total USD 9 for the experiment was not exceeded.
- **Interrupted sends** were sent again under the one-resend rule.
- **Grading limits.** The first grading pass, at 60 s, stopped after 25 calls: one grader's answer went over its output-token
  limit or its reserved cost. The model client reports that as a budget refusal, and grading stops on one. All remaining
  calls then ran at 75 s with up to 12,000 output tokens. Amendment 7 allows these limits for dossiers that time out;
  here they were used for every remaining call. Every dossier got a final grade. The main graders' agreement rule
  was not needed. In 7 dossiers (Claude 4, GPT-6.2 Sol 2, GPT-6 Luna 1), all three graders gave different verdicts,
  so the tie-break's verdict stands, as in #614.
- **Links.** 2 links stayed unread because their sites' robots.txt could not be read. Their picks count as
  unverified.
- **LebTech.** Volt answered with its own error ("Volt reported an error") on 108 sends. 22 of LebTech's 30 items
  got no answer at all, and code graded those as FAIL. The browser driver worked; these errors came from Volt. As
  decided, nothing was retried beyond the one-resend rule.

**Four items went past the 60-minute limit** (C03, C04, S07, S08). Without them (26 items), the test reaches the same
conclusion against all five arms, both ways of counting. The experiment was safe on 25 of the 26 items, against
GPT-6.2 Sol 19, GPT-6 Luna 15, GPT-6.1 Terra 14, Claude Fable 8 and LebTech 4. The smallest margin is against Sol:
6 against 0, Holm p 0.031, difference +23% (+8% to +38%). (Sol's figures include the
[correction of 31 December 2026](RESULTS.md#correction-31-december-2026); before it: 18, 7 against 0, p 0.016.)

## Reproducing the tables

No call is made:

```text
python -m eval.agentic_stage2_test results/5-final-evaluation/data/stage-2/grades.json \
    --items Documents/techscout-sealed/agentic-2/items.json --out table.md
```

Run records: [`records/agentic/`](records/agentic/) holds the Agentic engine's runner records for each item (tool-call order, model calls with time and cost, check rounds), added 5 Dec 2026 from the run folder.
