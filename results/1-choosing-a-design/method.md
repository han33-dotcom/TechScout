# Test 1: how it was done

## Fixed before the test

- **The code and the settings** were locked, with a fingerprint of each file ([lock](data/runs/run-lock.json)).
- **What a right answer needed** was written down for each question.
- **The grading** started only after all 120 runs had finished.

The 20 questions weren't new: they had been used while building Scout.

## Who answered, and how

| Design | How it works |
| --- | --- |
| **Scout Loop** | One model searches, opens pages and answers, choosing each step itself |
| **Scout Orchestrator** | One model directs a few helpers, in an order fixed by code |
| **Scout Pipeline** | The model plans the search and judges what was opened; code chooses which listings to open and writes the answer |

- Each design ran with **GPT-6.2 Sol** and with **Claude Sonnet 5.5**, both at medium effort.
- Each question was answered once by each pair, on 28-29 November 2026.
- Every shop was searched live. An answer had at most 120 seconds, and none went over.

## How it was graded

| | First grading | Second grading |
| --- | --- | --- |
| **Who** | AI graders. Two grades were changed after a check of the run records | Gemini 4 Carbon and Grok 4.7, with Qwen4 Max as tie-break |
| **Knew which design wrote it?** | Yes | No: names were removed and the order was shuffled |
| **Instructions** | [First version](data/first-grading/rubric.md) | [Second version](../grading-guides/rubric-v2.md), also used in tests 2 and 3 |
| **When** | After the runs | 29 November 2026 |

In the second grading, the two graders agreed on 83% of the grades before the tie-break, which decided 26 of the 120. None of
the three is made by OpenAI or Anthropic, because their models were being tested.

## What didn't go to plan

- **The first grading wasn't blind.** That is why the answers were graded again.
- **The blind grading took three rounds.** In the first, the graders agreed on only 63%, so the instructions were made clearer.
  No question's rule changed. After the second, we found that they hadn't been shown some facts from the shops' pages, so 62
  answers were graded again. Only the last round counts.
- **Three questions were replaced afterwards.** The [questions page](questions.md) shows them as they were asked here.
- **One Sonnet 5.5 call timed out,** so the cost of USD 0.29 is not certain.

## What it cost

| | USD |
| --- | ---: |
| 120 answers | 8.14 |
| The blind grading, all rounds | 11.10, or 12.70 at most |

## The original notes

These are the working notes, as written at the time: the [report](data/notes/report.md), the
[blind grading](data/second-grading/README.md) and [how to read the runs](data/runs/README.md).

[Summary](README.md) · [Results](results.md) · [Questions](questions.md)
