# Test 2: how it was done

## Fixed before the test

- **The code, the settings and the shop catalogue** were locked, with a fingerprint of each file
  ([lock](data/runs/run-lock.json)). The runner refused to start if anything had changed.
- **The 20 new questions** had never been used while building Scout. What a right answer needed was kept in a separate file
  that nobody opened until every answer was in.
- **The bar** Scout had to meet ([pass threshold](../../docs/evaluation/pass-threshold.md)) and the plan for the
  [live check](data/extra-checks/live-check/README.md) were written before any grade was read.

## Who answered, and how

| Assistant | How it was used |
| --- | --- |
| **Scout Loop, Scout Orchestrator** | Our first engine in two designs, both with GPT-6.2 Sol. One run for each question, the two designs back to back |
| **ChatGPT** | On its website, signed out, with web search on |
| **Claude** | On its website with web search, a new private chat for each question |
| **One Souq search, One Souq Ask AI** | A Lebanese comparison site: its search page, and its assistant |
| **Simple search, no AI model** | Our own catalogue: match the words, take the cheapest |

Scout ran on 30 November 2026 between 14:01 and 15:22 UTC, and the others between 15:55 and 18:26. ChatGPT, Claude and One Souq
were used by hand in a browser. The first offer of each answer was checked on the shop's page within about a minute.

## How it was graded

- All 278 answers went into one shuffled pile, with the names removed.
- **Two AI graders** (Gemini 4 Carbon and Grok 4.7) graded every answer against the shops' pages. **A third** (Qwen4 Max)
  decided when they disagreed, which happened on 59 answers. None is made by OpenAI or Anthropic, because their models were being
  tested.
- Their [instructions](../grading-guides/rubric-v2.md) were fixed before.
- Before the tie-break, the two agreed on 86% of the grades and on 90% of the "misleading" marks.

## Extra checks

| Check | Why | When it was planned |
| --- | --- | --- |
| [Live check](data/extra-checks/live-check/README.md) | Were the offers still true on the shops' pages a day later? | Before the grades |
| [Second run](data/extra-checks/second-run/README.md) | The two designs were too close to tell apart | Before the test, for exactly this case |
| [Strict grading](data/extra-checks/strict-grading/strict-rescore.md) | Did the grading favour Scout? | **After** seeing the grades |

## What didn't go to plan

- **One Souq's assistant** reached its daily limit, so its last two questions have no answer. They aren't counted against it.
- **The graders saw only the first 400 characters** of a shop's description. Four answers were marked misleading for claims the
  full page supports. The grades stand, and later tests showed the whole passage.
- **A planned comparison with a person searching by hand** was dropped before it started.
- **One offer of the live check couldn't be opened,** because of the shop's security certificate.
- **The lock was first saved to the wrong branch.** It was made again, for the same code, before any run.

## What it cost

| | USD |
| --- | ---: |
| Scout's 80 runs | 5.61 |
| Grading 278 answers | 7.41 to 9.19 |
| The second run, with its grading | 4.80 |

## The original notes

These are the working notes, as written at the time: the [full report](data/notes/report.md), the
[run plan](data/notes/run-plan.md), the [grading notes](data/grades/README.md) and the
[log of the other assistants](data/answers-of-others/run-log.md).

[Summary](README.md) · [Results](results.md) · [Questions](questions.md)
