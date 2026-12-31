# Test 1: results

**Letting the model decide each step worked best, but only with GPT-6.2 Sol.** With Sonnet 5.5, the three designs gave the
same number of complete answers.

Each section below links to the full numbers. For the questions and every grade, see [questions](questions.md).

## Which design worked best?

**Scout Loop with GPT-6.2 Sol, in both gradings.** The second grading was blind: the graders didn't know which design wrote an
answer.

| Model | Design | Complete | Incomplete | Failed | Misleading | Complete, second grading | Misleading, second grading | Middle time |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GPT-6.2 Sol | **Scout Loop** | 16 | 3 | 1 | 0 | 18 | 0 | 48 s |
| GPT-6.2 Sol | Scout Orchestrator | 11 | 8 | 1 | 0 | 12 | 2 | 41 s |
| GPT-6.2 Sol | Scout Pipeline | 5 | 11 | 4 | 2 | 7 | 5 | 25 s |
| Sonnet 5.5 | Scout Loop | 7 | 11 | 2 | 0 | 10 | 0 | 41 s |
| Sonnet 5.5 | Scout Orchestrator | 7 | 7 | 6 | 2 | 10 | 2 | 37 s |
| Sonnet 5.5 | Scout Pipeline | 7 | 9 | 4 | 4 | 5 | 4 | 23 s |

- Each row is 20 answers.
- **Misleading** answers are counted among the failed ones.
- **Scout Loop never misled the buyer,** with either model and in either grading.
- **Scout Pipeline was the fastest** and also the one that misled most.

*Full tables: [first grading](data/notes/report.md#totals), [second grading](data/second-grading/summary.md).*

## Do the two gradings agree?

**On the winner, yes. On single answers, only partly.** They gave the same grade to 72% of the answers.

The second one was stricter about stock: calling a listing "in stock" without proof became misleading. It was more lenient
with clearly labelled alternatives. That second point helped Scout Pipeline and Scout Orchestrator most, so their numbers
there may be a little high.

*Every changed grade: [comparison](data/second-grading/comparison.md).*

## What did it cost?

| Design, 20 answers | GPT-6.2 Sol | Sonnet 5.5 |
| --- | ---: | ---: |
| Scout Loop | USD 2.58 | USD 2.99 |
| Scout Orchestrator | USD 0.65 | USD 0.67 |
| Scout Pipeline | USD 0.64 | USD 0.61 |

Scout Loop cost four to five times as much as the others. [Test 3](../3-cost-and-speed/README.md) looks at whether that is worth
it.

## What went wrong

In the first grading, 67 of the 120 answers weren't complete:

| What happened | Answers | Main cause |
| --- | ---: | --- |
| The right listing was found but not opened | 18 | Shops refused about a third of our page visits, because we asked too often |
| The listing was judged wrongly | 12 | Placeholder prices, such as a laptop at $5.19, were taken as real |
| No right listing was found | 10 | Weak search words, or a product hardly sold in Lebanon |
| A fact couldn't be proven | 2 | The shop published no price |
| Something else | 25 | No question asked when one was needed, replies without reasons, or a model's output that code couldn't read |

*Every cause: [original report](data/notes/report.md#failures-by-stage-partial-and-fail-67-runs).*

## What we did next

- **Kept** Scout Loop and Scout Orchestrator with GPT-6.2 Sol. **Dropped** Scout Pipeline and Sonnet 5.5.
- **Searched a saved catalogue first,** instead of every shop live, so shops refused fewer visits.
- **Replaced three questions** (E12, E15 and E19), because the products were hardly sold in Lebanon.

## What this test can't show

- **Quality on new questions.** We had used these 20 while building Scout.
- **Small differences.** 20 answers for each design give wide ranges, and each question was answered once.
- **That Sonnet 5.5 is a weaker model in general.** It was only tested inside Scout.

[Summary](README.md) · [Questions](questions.md) · [Method](method.md)
