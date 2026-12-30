# Test 2: results

**Scout, our first engine, was far ahead of everything buyers could use at the time, but it missed the bar we had set for
it.** Of the two designs tested, we kept Scout Loop.

Each section below links to the full numbers. For the questions and every grade, see [questions](questions.md).

## On the 20 new questions

| Assistant | Complete | Incomplete | Failed | Misleading | Complete, likely range |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Scout Loop** | 17 of 20 | 2 | 1 | 1 | 64% to 95% |
| Scout Orchestrator | 15 of 20 | 3 | 2 | 2 | 53% to 89% |
| One Souq search | 3 of 20 | 1 | 16 | 16 | 5% to 36% |
| One Souq Ask AI | 3 of 18 | 1 | 14 | 13 | 6% to 39% |
| ChatGPT, with web search | 2 of 20 | 1 | 17 | 16 | 3% to 30% |
| Claude, with web search | 2 of 20 | 0 | 18 | 18 | 3% to 30% |
| Simple search, no AI model | 0 of 20 | 1 | 19 | 16 | 0% to 16% |

- **Misleading** answers are counted among the failed ones. They say something false, or something the graders found no proof
  for.
- **The likely range** shows how much 20 questions can tell: the true rate is probably (95%) inside it.
- One Souq's assistant reached its daily limit, so two questions have no answer from it.

*Full tables: [grades](data/grades/tables.md).*

## Is the lead more than luck?

**Yes.** Compared question by question with the best of the others, Scout Loop alone was complete on 15 and One Souq's search
alone on 1. By the test we fixed in advance, a gap that large is very unlikely to be chance (p = 0.0005). The same holds
against One Souq's assistant (14 against 0).

*Full test: [paired comparison](data/extra-checks/pass-threshold/results.md).*

## Did it meet the bar we had set?

**No.** Before reading any grade, we wrote down four conditions. Both designs failed the first one.

| Condition | Scout Loop | Scout Orchestrator |
| --- | --- | --- |
| No misleading answer | ❌ 1 | ❌ 2 |
| Clearly better than the best of the others | ✅ | ✅ |
| Complete on at least 40% of questions, allowing for luck | ✅ | ✅ |
| Never wrong on answers a buyer could act on directly | ✅ | ❌ 1 of 8 |

Scout Loop's one misleading answer (H03) said a laptop came with Windows 11 Pro. The shop's page does say so, but the graders
saw only its first 400 characters. We kept the grade: changing it afterwards would have defeated the point.

*The bar: [pass threshold](../../docs/evaluation/pass-threshold.md).*

## Did the offers still hold a day later?

**Yes: 38 of 39.** We opened a random sample of Scout's offers on the shops' own pages about 24 hours later. The one error was
a price off by one cent. On 17 of the 39, Scout had said "new" although the page didn't state a condition. That didn't count as
wrong under the rules, but it led us to tighten how the word is used.

*Full check: [live check](data/extra-checks/live-check/results.md).*

## Does it give the same result twice?

**Nearly.** Six hours later, both designs answered the same 20 questions again.

| Design | Complete, first time | Complete, second time | Same grade both times |
| --- | ---: | ---: | ---: |
| **Scout Loop** | 17 | 16 | 16 of 20 |
| Scout Orchestrator | 15 | 14 | 16 of 20 |

*Full comparison: [second run](data/extra-checks/second-run/tables.md).*

## A stricter look: was the first offer simply right?

The graders could see every page Scout had opened, but for the others only a check of their first offer. That could favour
Scout. So, after seeing the grades, we added this check: is the **first offer** the right product, at the right price and in
stock?

| Assistant | Right | Wrong | Couldn't be checked | Made no offer |
| --- | ---: | ---: | ---: | ---: |
| **Scout Loop** | 12 | 0 | 1 | 7 |
| Scout Orchestrator | 13 | 0 | 1 | 6 |
| Claude, with web search | 1 | 3 | 11 | 5 |
| ChatGPT, with web search | 2 | 1 | 10 | 7 |
| One Souq search | 10 | 5 | 5 | 0 |
| One Souq Ask AI | 9 | 4 | 4 | 1 |
| Simple search, no AI model | 5 | 1 | 10 | 4 |

Scout was never wrong here. But **One Souq's search comes much closer on this view,** with 10 right first offers against
Scout Loop's 12. It mostly failed because of what it said around them. ChatGPT and Claude rarely named a Lebanese listing that
could be checked at all.

*Full check: [strict grading](data/extra-checks/strict-grading/strict-rescore.md).*

## Which design we kept

**Scout Loop,** where the model decides each step. It was ahead both times (33 of 40 against 29) and a little faster. That lead
could be luck (p = 0.45), and Scout Orchestrator cost about 40% less.

## What went wrong

Over both runs and both designs, 18 of 80 answers weren't complete:

| What happened | Answers | What we did |
| --- | ---: | --- |
| Too many offers, or offers without a reason | 6 | At most three, each with a reason |
| A cheaper offer was found but never opened (Scout Orchestrator only) | 4 | Dropped that design |
| The page supported the claim, but the graders saw it cut short | 4 | Showed graders the whole text from then on |
| A shop's data contradicted its own page | 2 | Compared the two before claiming "new" or "in stock" |
| Too cautious: good offers were played down (Scout Orchestrator only) | 2 | Dropped that design |

*Every one of them: [full report, section 6](data/notes/report.md#6-shortcomings-and-fixes).*

## What this test can't show

- **Small numbers.** 20 questions give wide ranges.
- **AI graders.** Before the tie-break, the two agreed on 86% of grades.
- **Unequal evidence.** The others' misleading counts are probably too high, for the reason given above.
- **One moment.** Prices and stock were those of 30 November 2026.

[Summary](README.md) · [Questions](questions.md) · [Method](method.md)
