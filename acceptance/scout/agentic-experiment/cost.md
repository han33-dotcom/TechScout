# Agentic engine evaluation: time and money per item and per safe answer

Built by `python -m eval.agentic_cost` from the committed transcripts, grades and sealed items of stage 1 and stage 2. No call is made. "Safe" is PASS or PARTIAL, with unverified picks counted as not good. Totals that the transcripts do not hold are copied from each stage's RESULTS.md and marked so.

## Stage 1: 15 items (9 singles, 6 five-turn cards)

### Time per reply, every arm

| Arm | Turns | Sends (failed) | Median s per answered turn | p90 s | Median s, first reply | Median s per item, all turns | Web searches |
|---|---|---|---|---|---|---|---|
| Experiment | 39 | 39 (0) | 51 | 94 | 69 | 86 | - |
| Claude Fable 5.2 high | 39 | 39 (0) | 51 | 115 | 79 | 115 | 152 |
| GPT-6.2 Sol high | 39 | 39 (0) | 59 | 103 | 95 | 108 | 202 |
| GPT-6.1 Terra high | 39 | 39 (0) | 23 | 39 | 28 | 39 | 46 |
| GPT-6 Luna high | 39 | 39 (0) | 42 | 75 | 47 | 75 | 76 |
| LebTech Volt | 40 | 71 (62) | 11 | 13 | 11 | 10 | - |

Seconds run from a send to its reply, for the send that was answered (a resend's wait is its own). "Failed" sends errored, hit a plan limit or were interrupted, and were sent again under the one-resend rule. An item's time adds up the answered turns, so waits between turns and before resends are left out. LebTech Volt's times cover only the turns it answered. The Agentic engine's web searches are not in its transcripts.

### The Agentic engine: money per item and per safe answer

| | Value | Source |
|---|---|---|
| Items, turns, answered sends | 15, 39, 39 | transcripts |
| Check rounds per answered send (1 = the first draft passed code's check) | 1: 24, 2: 15 | transcripts, `rounds` |
| Answers forced by the time or tool-call limit | 9 of 39 | transcripts, `forced` |
| Spending in the transcripts (sum of `cost_usd`, every send) | USD 2.98 | transcripts |
| Metered spending, every attempt | USD 2.98 | stage-1/RESULTS.md |
| USD per item (metered / 15) | USD 0.199 | computed |
| USD per turn (metered / 39) | USD 0.076 | computed |
| Safe answers (PASS or PARTIAL), strict PASS | 13/15, 8/15 | grades.json |
| **USD per safe answer** (metered / safe) | **USD 0.229** | computed |
| USD per strict PASS (metered / PASS) | USD 0.372 | computed |

Model calls per turn are not in the exported transcripts: they keep the check rounds, the forced flag and the cost, not the agent's steps. The runner's own records, which list each call, were not committed.

### The other arms at API list prices (stage 1 only)

The apps ran on Hasan's plans, so nothing was billed per answer. Stage 1's RESULTS.md gives list prices per request and per five-turn chat; the totals below multiply them by the item counts, so they are rough.

| Arm | List price, all items | Safe | USD per safe answer | Strict PASS | USD per strict PASS |
|---|---|---|---|---|---|
| Claude Fable 5.2 high | USD 37.38 | 7/15 | USD 5.34 | 2/15 | USD 18.69 |
| GPT-6.2 Sol high | USD 17.61 | 10/15 | USD 1.76 | 4/15 | USD 4.40 |
| GPT-6.1 Terra high | USD 2.34 | 9/15 | USD 0.26 | 3/15 | USD 0.78 |
| GPT-6 Luna high | USD 1.26 | 8/15 | USD 0.16 | 4/15 | USD 0.32 |

LebTech Volt is free to use; its cost to LebTech is unknown.

## Stage 2: 30 items (18 singles, 12 five-turn cards)

### Time per reply, every arm

| Arm | Turns | Sends (failed) | Median s per answered turn | p90 s | Median s, first reply | Median s per item, all turns | Web searches |
|---|---|---|---|---|---|---|---|
| Experiment | 78 | 80 (2) | 48 | 87 | 63 | 93 | - |
| Claude Fable 5.2 high | 78 | 80 (2) | 50 | 118 | 88 | 143 | 314 |
| GPT-6.2 Sol high | 78 | 82 (4) | 62 | 142 | 99 | 149 | 457 |
| GPT-6.1 Terra high | 78 | 80 (2) | 25 | 50 | 33 | 55 | 105 |
| GPT-6 Luna high | 78 | 81 (3) | 37 | 67 | 47 | 70 | 153 |
| LebTech Volt | 78 | 134 (109) | 4 | 46 | 16 | 7 | - |

Seconds run from a send to its reply, for the send that was answered (a resend's wait is its own). "Failed" sends errored, hit a plan limit or were interrupted, and were sent again under the one-resend rule. An item's time adds up the answered turns, so waits between turns and before resends are left out. LebTech Volt's times cover only the turns it answered. The Agentic engine's web searches are not in its transcripts.

### The Agentic engine: money per item and per safe answer

| | Value | Source |
|---|---|---|
| Items, turns, answered sends | 30, 78, 78 | transcripts |
| Check rounds per answered send (1 = the first draft passed code's check) | 1: 62, 2: 15, 3: 1 | transcripts, `rounds` |
| Answers forced by the time or tool-call limit | 9 of 78 | transcripts, `forced` |
| Spending in the transcripts (sum of `cost_usd`, every send) | USD 6.13 | transcripts |
| Metered spending, every attempt | USD 6.17 | stage-2/RESULTS.md |
| USD per item (metered / 30) | USD 0.206 | computed |
| USD per turn (metered / 78) | USD 0.079 | computed |
| Safe answers (PASS or PARTIAL), strict PASS | 28/30, 15/30 | grades.json |
| **USD per safe answer** (metered / safe) | **USD 0.220** | computed |
| USD per strict PASS (metered / PASS) | USD 0.411 | computed |
| Grading, all six arms (not part of the answer's cost) | USD 13.98 | stage-2/RESULTS.md |

Model calls per turn are not in the exported transcripts: they keep the check rounds, the forced flag and the cost, not the agent's steps. The runner's own records, which list each call, were not committed.

The other arms' costs in stage 2 are **unknown**: they ran on plans and their transcripts hold no tokens or prices. Stage 1's list prices are the closest figure.

## What is not known

- The Agentic engine's model calls per turn (only check rounds are exported).
- The apps' cost in stage 2, and their real cost on the plans in both stages.
- Development and the quick check (USD 3.77 and USD 6.96 in PROTOCOL.md) are not spread over these answers.
