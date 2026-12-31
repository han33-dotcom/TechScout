# Test 3: how it was done

It has two parts.

| | Part 1: cost and time | Part 2: time limits |
| --- | --- | --- |
| **What** | Computed from the saved runs of tests 1 and 2. Nothing new was run | 72 new runs with limits of 60, 90 and 120 seconds |
| **Design** | Mainly Scout Loop and Scout Orchestrator | Scout Loop only |
| **Questions** | The 20 new ones of test 2, twice, for the main figures | 8 used while building Scout, three times for each limit |
| **Model** | GPT-6.2 Sol, medium effort | The same |

## Fixed before the time-limit runs

- **What a right answer needed,** for each of the 8 questions ([rules](../questions/development-expectations.json)).
- **The shop catalogue,** the same saved one as in test 2.
- **Everything except the time limit.** The points where Scout had to stop searching and start writing moved with the limit.
- **The order.** Each try covered all three limits, in an order that changed with every question.

## How it was graded

As in test 2: every answer went into one shuffled pile, and Gemini 4 Carbon and Grok 4.7 graded it by the same
[instructions](../grading-guides/rubric-v2.md). Qwen4 Max decided when they disagreed, which was 30 of 72 times.

## How the cost is counted

- **Every run counts,** complete or not.
- **Money that isn't certain is kept apart.** When a call is cut off, we can't know what it cost. If all of that had been
  charged, a complete answer would cost USD 0.178, 0.224 and 0.328 at the three limits.

## What didn't go to plan

- **The budget was raised twice,** from USD 10 to 14 and then to about 16.50, to finish the third try and the grading.
- **One run crashed and one hung.** Both were repeated, and the money they used is counted in the total below.
- **The third try ran the next morning,** with part of the second, so the time of day differs between tries.

## What it cost

| | USD, certain | USD, not certain |
| --- | ---: | ---: |
| The 72 runs | 6.61 | 4.06 |
| One crashed run | 0.06 | 0.29 |
| Grading | 3.72 | 0.87 |
| **Total** | **10.39** | **5.22** |

## The original notes

These are the working notes, as written at the time: the [report](data/notes/report.md) on both parts, and the notes on the
[time-limit runs](data/time-limits/README.md).

[Summary](README.md) · [Results](results.md) · [Questions](questions.md)
