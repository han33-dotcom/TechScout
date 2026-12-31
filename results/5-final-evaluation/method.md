# Test 5: how it was done

## Two rounds

| | First round | Final round |
| --- | --- | --- |
| **Questions** | 15: 9 single questions, 6 conversations | 30: 18 single questions, 12 conversations |
| **Purpose** | To decide whether to go on | The result |
| **Main measure** | No claim was allowed | **Safe** answers |

**We chose "safe" as the main measure after seeing the first round,** but before any of the 30 questions existed.

## Fixed before the final round

- **The questions.** A separate AI session wrote them, knowing nothing about TechScout ([its instructions](data/notes/writer-brief-2.md)).
  Hasan reviewed them and changed none. They were then sealed, with their fingerprint recorded. Apart from that
  review, nobody who built the engine had seen them.
- **The engine's code.** It hadn't changed since before the first round.
- **The rules,** including the test that decides who is better ([original](data/notes/PROTOCOL.md)).

## Who answered, and how

| Assistant | How it was used |
| --- | --- |
| **TechScout** | The engine in this repository, with GPT-6.2 Sol at medium effort |
| **GPT-6.2 Sol, GPT-6.1 Terra, GPT-6 Luna** | In the Codex app, at high effort, with web search |
| **Claude Fable 5.2** | In the Claude Code app, at high effort, with web search |
| **Volt** | On LebTech's website, signed out, typed by a script |

- **The buyer was a script.** It sent everyone the same messages by the same rules.
- **All six started each question together,** so that prices and stock would be the same for everyone.
- **An error or an empty reply** was tried once more, and then counted as failed.

## How it was graded

- **Every link in an answer was opened** by our reader, so that graders could compare the answer with the page.
- **Two AI graders** (Gemini 4 Carbon and Grok 4.7) graded all 180 answers in one shuffled pile, without knowing who wrote them.
  **A third** (Qwen4 Max) decided when they disagreed. None is made by OpenAI or Anthropic, because their models were being
  tested.
- Their [instructions](../grading-guides/rubric-comparison.md) are the same as in test 4.
- Code failed the 22 questions that Volt didn't fully answer: a conversation with even one unanswered message counts as failed.

## What didn't go to plan

- **Four questions took longer than the 60 minutes we allowed** (C03, C04, S07 and S08), because of a plan's usage limit and a
  restart. Without them the conclusion is the same against all five.
- **Volt answered with its own errors 108 times,** and didn't fully answer 22 of the 30 questions.
- **One TechScout conversation (C11) stopped** when it reached its share of the budget. It was given more and finished about 40
  minutes later.
- **The graders needed more time** than planned, so most answers were graded with a longer limit.
- **Two links couldn't be read,** because the sites' rules for automated readers couldn't be loaded.
- **One grade was corrected** on 31 December 2026 ([why](data/stage-2/RESULTS.md#correction-31-december-2026)).

## What it cost

| | First round | Final round |
| --- | ---: | ---: |
| TechScout's answers | USD 2.98 | USD 6.17 |
| Everything, with grading | USD 12.78 at most | USD 18.89 at most |

The other assistants ran on paid plans or for free, so they aren't included.

## The original notes

These are the original documents: the [rules](data/notes/PROTOCOL.md) with every change, how the
[first round](data/stage-1/README.md) and the [final round](data/stage-2/README.md) went, and what the question writer was told
([first round](data/notes/writer-brief.md), [final round](data/notes/writer-brief-2.md)).

[Summary](README.md) · [Results](results.md) · [Questions](questions/README.md)
