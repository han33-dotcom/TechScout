# Test 3: results

**A complete answer from Scout Loop, the design we chose, cost about 10 US cents and took about 40 seconds.** Giving it more
time raised the cost without clearly improving the answers.

Each section below links to the full numbers.

## What does a complete answer cost?

These are the 20 new questions of test 2, each answered twice by both designs.

| Design | Complete | Cost of an answer | Cost of a complete answer | Middle time | Longest time |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Scout Loop** | 33 of 40 | USD 0.084 | USD 0.102 | 41 s | 65 s |
| Scout Orchestrator | 29 of 40 | USD 0.051 | USD 0.070 | 48 s | 61 s |

The **cost of a complete answer** is everything spent, including on answers that weren't complete, divided by the complete ones.

*Full tables: [cost and time](data/cost/records-analysis.md).*

## Is the more expensive design worth it?

**We thought so.** Over the 40 answers, Scout Loop gave 4 more complete ones for USD 1.34 more: about **33 cents for each extra
complete answer**. For someone buying a phone or a laptop, a right answer is worth more than that.

With a strict limit of 8 cents for each question it would be the other way round. Scout Loop would have passed that limit in 20
of 40 answers, and Scout Orchestrator never.

## Does more time help?

**Not clearly.** Scout Loop answered 8 other questions with three time limits, three times each.

| Time limit | Complete | First, second and third try | Cost of an answer | Cost of a complete answer | Middle time |
| --- | ---: | --- | ---: | ---: | ---: |
| 60 seconds | 14 of 24 | 7, 4, 3 | USD 0.068 | USD 0.116 | 46 s |
| 90 seconds | 16 of 24 | 5, 5, 6 | USD 0.101 | USD 0.151 | 49 s |
| 120 seconds | 14 of 24 | 5, 5, 4 | USD 0.107 | USD 0.183 | 54 s |

- **The differences in complete answers are too small to mean anything.**
- **The cost does change.** At 60 seconds, an answer cost 37% less than at 120.
- **But 60 seconds was less steady.** Complete answers ranged from 7 to 3 of 8 between tries, and three answers were cut off
  before the model had finished.

*Full tables and a chart: [time limits](data/time-limits/varied.md).*

## What made some answers slow?

**Single calls to the model that took too long, not the time limit.** A call is stopped after 25 seconds. That happened in 11 of
the 72 runs, and each time it added about 25 seconds.

## What we decided

**We kept Scout Loop, and the limit of 120 seconds.** 60 seconds was cheaper, but the same question should get an equally good
answer each time.

## What this test can't show

- **Small differences.** Each time limit has only 24 answers, from 8 questions.
- **Quality on new questions.** The 8 questions had been used while building Scout.
- **Precise grades.** On those 8 questions the two graders agreed on only 58% of grades before the tie-break.
- **The cost today.** These are the model's prices of 30 November 2026.

[Summary](README.md) · [Questions](questions.md) · [Method](method.md)
