# Test 4: results

**This test couldn't show that Scout, our first engine, was better than ChatGPT, Claude or its own model used alone.** On
single questions it made wrong claims more often than any of them.

Each section below links to the full numbers. For the questions and every grade, see [questions](questions.md).

## Who gave the most complete answers?

**Nobody clearly.** It depends on pages that our reader couldn't open: the lower number counts such offers as bad, the higher
one as good.

| Assistant | Single questions, complete | With a wrong claim | Conversations, complete | With a wrong claim |
| --- | ---: | ---: | ---: | ---: |
| **Scout** | 5 to 10 of 18 | 6 | 5 to 7 of 15 | 3 |
| ChatGPT | 3 to 9 of 20 | 2 | 2 to 8 of 14 | 4 |
| Claude | 3 to 7 of 17 | 3 | 2 of 10 | 7 |
| Same model on its own | 4 to 13 of 20 | 2 | 1 to 5 of 15 | 6 |

The totals differ because 11 answers have no final grade.

*Full tables: [grades and results](data/grades/README.md).*

## Is any difference more than luck?

**No.** By the test we fixed in advance, no difference between Scout and another assistant is large enough, whichever way
unopened pages are counted. That doesn't mean they are equally good. It means 35 questions couldn't tell them apart.

So we don't claim that Scout added anything to its own model.

*Full test: [paired comparison](data/grades/README.md#paired-test-exact-mcnemar-on-pass-items-both-products-graded-holm-within-singles-and-within-cards).*

## Who avoided harm?

An answer is **safe** when it makes no wrong claim and breaks none of the buyer's limits, even if it is incomplete.

| Assistant | Single questions, safe | Conversations, safe |
| --- | ---: | ---: |
| **Scout** | 11 of 18 | 12 of 15 |
| ChatGPT | 17 of 20 | 10 of 14 |
| Claude | 12 of 17 | 3 of 10 |
| Same model on its own | 18 of 20 | 9 of 15 |

Scout was safe least often on single questions, and most often in conversations. These differences could be luck too. **We
decided on this measure after seeing the results,** so it supports no claim here. It became the main measure of
[test 5](../5-final-evaluation/README.md), where it was fixed in advance.

*Full tables: [safe answers](data/grades/README.md#safety-only-recount-post-hoc-amendment-9).*

## Where Scout was better, and where it was worse

| Better | Worse |
| --- | --- |
| The fewest wrong claims in conversations: 3 of 15 | The most wrong claims on single questions: 6 of 18 |
| Its links opened more often: 65%, against 44% to 55% | It missed a change the buyer made in 5 of 15 conversations. The others never did |
| | It sometimes offered nothing where something could be found. The others always made an offer |

## Why it didn't win

**Mostly because of our own rules.** We looked at every Scout answer that wasn't fully complete, and 14 of 23 failed because of
how Scout itself was built:

- fixed sentences that weren't always true, such as "before VAT" on pages that include it
- a button to tap instead of an answer
- a change the buyer had typed, which Scout asked them to confirm instead of applying

*Every cause: [error analysis](../../docs/evaluation/error-analysis.md#why-it-lost-to-the-same-model-on-its-own).*

## What we did next

We built a new engine, which lets the model work freely and checks its answer at the end. [Test 5](../5-final-evaluation/README.md)
is about that one.

## What this test can't show

- **Small differences.** 20 questions and 15 conversations give wide ranges.
- **Anything about the ChatGPT and Claude websites.** We used their coding apps, Codex and Claude Code.
- **Who found the lowest price.** ChatGPT and Claude answered about 35 hours before Scout, and prices change.
- **Whether an assistant is consistent.** Repeated answers were collected but not graded.

[Summary](README.md) · [Questions](questions.md) · [Method](method.md)
