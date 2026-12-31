# Test 5: results

**TechScout gave safe answers more often than each of the other five, by the test we fixed before the run.** It wasn't shown to
give more *complete* answers than its own model used alone.

Each section below links to the full numbers. For the answers themselves, see [the 30 questions](questions/README.md).

## Who was safe?

| Assistant | Safe | Safe, likely range | Complete | With a wrong claim |
| --- | ---: | ---: | ---: | ---: |
| **TechScout** | 28 of 30 | 79% to 98% | 15 | 1 |
| GPT-6.2 Sol, the same model on its own | 21 of 30 | 52% to 83% | 7 | 7 |
| GPT-6.1 Terra | 17 of 30 | 39% to 73% | 5 | 13 |
| GPT-6 Luna | 17 of 30 | 39% to 73% | 7 | 13 |
| Claude Fable 5.2 | 9 of 30 | 17% to 48% | 1 | 20 |
| Volt, LebTech's assistant | 5 of 30 | 7% to 34% | 3 | 1 |

- **Safe** means no wrong claim and none of the buyer's limits broken, or an honest "I found nothing".
  It can still leave something out, or say something that no page proves.
- **The likely range** shows how much 30 questions can tell: the true rate is probably (95%) inside it.
- **Volt** didn't fully answer 22 questions, because of its own errors that day. On 13 it gave no answer at all. The other 9
  are conversations in which it answered some messages; by the rules, one unanswered message fails the conversation.

*Full tables: [original results](data/stage-2/RESULTS.md).*

## Is the lead more than luck?

**Yes, against each of the five.** This compares TechScout with one other assistant at a time, question by question.

| TechScout against | Only TechScout safe | Only the other safe | Chance of such a gap by luck (p) | Lead (likely range) | Shown to be better? |
| --- | ---: | ---: | ---: | --- | --- |
| GPT-6.2 Sol, the same model on its own | 8 | 1 | 0.0391 | +23% (+7% to +40%) | Yes |
| GPT-6.1 Terra | 11 | 0 | 0.0029 | +37% (+20% to +53%) | Yes |
| GPT-6 Luna | 12 | 1 | 0.0068 | +37% (+17% to +57%) | Yes |
| Claude Fable 5.2 | 20 | 1 | 0.0001 | +63% (+43% to +80%) | Yes |
| Volt, LebTech's assistant | 23 | 0 | <0.0001 | +77% (+60% to +90%) | Yes |

- "Better" needed a p below 0.05 and a likely range above zero. The p values are already adjusted for making five comparisons.
- **The closest is its own model used alone.** That is the comparison that shows what our checks add.

*Full test: [question by question](data/stage-2/table.md).*

## Is it also more complete?

**Not shown.** TechScout gave 15 complete answers, and its own model 7. By the same test, that lead could be luck. On complete
answers TechScout is shown to be better only than Claude Fable 5.2 and Volt.

So the checks mostly stop wrong claims. They don't clearly make answers fuller.

*Full tables: [complete answers](data/stage-2/strict.md).*

## The first round

15 other questions came first, to decide whether to go on. **No claim rests on this round.**

| Assistant | Safe | Safe, likely range | Complete | With a wrong claim |
| --- | ---: | ---: | ---: | ---: |
| **TechScout** | 13 of 15 | 62% to 96% | 8 | 2 |
| GPT-6.2 Sol, the same model on its own | 10 of 15 | 42% to 85% | 4 | 5 |
| GPT-6.1 Terra | 9 of 15 | 36% to 80% | 3 | 6 |
| GPT-6 Luna | 8 of 15 | 30% to 75% | 4 | 7 |
| Claude Fable 5.2 | 7 of 15 | 25% to 70% | 2 | 7 |
| Volt, LebTech's assistant | 2 of 15 | 4% to 38% | 1 | 3 |

Volt's numbers here mostly measure a fault in our own browser tool, which was fixed before the 30 questions.

*Full tables: [first round](data/stage-1/RESULTS.md).*

## How long did it take, and what did it cost?

| Assistant | Middle time to the first reply |
| --- | ---: |
| Volt, LebTech's assistant | 21 s, on the 8 questions it answered fully |
| GPT-6.1 Terra | 33 s |
| GPT-6 Luna | 47 s |
| **TechScout** | 63 s |
| Claude Fable 5.2 | 88 s |
| GPT-6.2 Sol, the same model on its own | 99 s |

TechScout cost about **21 US cents for each question**, or 22 cents for each safe answer. The others ran on paid plans, so what
they cost in this round isn't known.

*Full tables: [time and money](data/cost.md).*

## Where TechScout failed

| Question | What went wrong |
| --- | --- |
| [S06](questions/S06.md), earbuds | It called a pair "new". The page the graders saw doesn't state the condition, and the buyer had asked for new |
| [C03](questions/C03.md), a monitor | In the fourth reply it said that a shop doesn't state the condition. The page says "brand new" |

*More: [error analysis](../../docs/evaluation/error-analysis.md).*

## One grade was corrected

On 31 December 2026 we found that both graders had failed one GPT-6.2 Sol answer (C02) for a price within 1% of the shop's,
which the rules count as right. We corrected it in GPT-6.2 Sol's favour, from 20 to 21 safe answers. The conclusion is the
same, but the lead over it is narrower. The tables above include the correction.

*Every detail: [correction](data/stage-2/RESULTS.md#correction-31-december-2026).*

## What this test can't show

- **Anything beyond these 30 questions,** these settings and that day's shop pages.
- **How good Volt is on a normal day.** It mostly answered with errors that afternoon.
- **Anything about the ChatGPT and Claude websites.** Their models ran in the Codex and Claude Code apps.
- **What people would have graded.** The graders were AI models.

[Summary](README.md) · [Questions](questions/README.md) · [Method](method.md)
