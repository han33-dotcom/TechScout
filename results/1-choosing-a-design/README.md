# Test 1: choosing a design

*28-29 November 2026*

| | In short |
| --- | --- |
| **The question** | How much should the AI model decide, and how much should code decide? |
| **What was compared** | Three designs of Scout, our first engine, each with two AI models: GPT-6.2 Sol and Claude Sonnet 5.5 |
| **On what** | 20 questions, so 120 answers |
| **How it was graded** | First by AI graders who could see which design wrote each answer, then again by two who couldn't, with a third as tie-break |
| **Result** | With GPT-6.2 Sol, the design where the model decides each step gave **16 of 20** complete answers, the most of all |
| **What it can't show** | How good the engine is on new questions: these 20 had been used while building it |

| Design | Who decides | Complete, with GPT-6.2 Sol | Complete, with Sonnet 5.5 |
| --- | --- | ---: | ---: |
| **Scout Loop** | The model chooses each step | **16 of 20** | 7 of 20 |
| Scout Orchestrator | One model directs others, in an order fixed by code | 11 of 20 | 7 of 20 |
| Scout Pipeline | Code chooses which listings to open | 5 of 20 | 7 of 20 |

We dropped Scout Pipeline and Sonnet 5.5, and took the other two designs to [test 2](../2-first-engine-test/README.md).

## Read more

| Page | What it holds |
| --- | --- |
| [**Results**](results.md) | Every number from both gradings, and what went wrong |
| [**Questions**](questions.md) | All 20 questions, with each design's grade and why |
| [**Method**](method.md) | How it was run and graded, and what didn't go to plan |
| [`data/`](data/README.md) | Everything raw: runs, grades and the original notes |

[All tests](../README.md) · Next: [test 2](../2-first-engine-test/README.md)
