# Test 5: the final evaluation

*5 December 2026*

| | In short |
| --- | --- |
| **The question** | Is the new engine better than general AI assistants, than its own model used alone, and than a Lebanese competitor? |
| **Who was tested** | TechScout, GPT-6.2 Sol (the same model on its own), GPT-6.1 Terra, GPT-6 Luna, Claude Fable 5.2, and Volt, LebTech's assistant |
| **On what** | 30 new questions: 18 single questions and 12 conversations of five messages, in English, Arabic and Arabizi. A first round used 15 others |
| **How it was graded** | Two AI graders who didn't know who wrote an answer, with a third as tie-break. The questions stayed sealed until the run. The main measure, "safe", was chosen after the first round but before the 30 questions existed |
| **Result** | TechScout was safe on **28 of 30**, more often than each of the other five |
| **What it can't show** | That TechScout gives *more complete* answers than the same model alone. That lead could be luck |

## Start here

**[The 30 questions and every answer](answers/README.md):** what the buyer asked, what each assistant said, and why it got
its grade.

| Assistant | Safe | Complete | Questions with a wrong claim |
| --- | ---: | ---: | ---: |
| **TechScout** | **28** | **15** | **1** |
| GPT-6.2 Sol, the same model on its own | 21 | 7 | 7 |
| GPT-6.1 Terra | 17 | 5 | 13 |
| GPT-6 Luna | 17 | 7 | 13 |
| Claude Fable 5.2 | 9 | 1 | 20 |
| Volt, LebTech's assistant | 5 | 3 | 1 |

Volt gave no answer on 22 of the 30 questions, because of its own errors that day. One grade was corrected afterwards, in
GPT-6.2 Sol's favour ([why](stage-2/RESULTS.md#correction-31-december-2026)).

## What's in this folder

| File or folder | What it holds |
| --- | --- |
| [`answers/`](answers/README.md) | A readable page for each of the 30 questions |
| [`stage-2/`](stage-2/RESULTS.md) | The final evaluation: results, the statistical test, and the raw answers and grades |
| [`stage-1/`](stage-1/RESULTS.md) | The first round, 15 questions. It decided whether to go on; no claim rests on it |
| [`PROTOCOL.md`](PROTOCOL.md) | The rules, written before the runs, with every later change and its date |
| [`cost.md`](cost.md) | How long the answers took and what they cost |
| [`quick-check/`](quick-check/README.md), [`development/`](development/README.md) | Small checks while building the engine; never proof of quality |
| [`writer-brief.md`](writer-brief.md), [`writer-brief-2.md`](writer-brief-2.md) | What the writer of the sealed questions was told |

In the raw files TechScout is called "the experiment" or `agentic`, a question is an "item", and a conversation is a "card".

Before: [test 4](../4-against-chatgpt-and-claude/README.md) · [All tests](../README.md)
