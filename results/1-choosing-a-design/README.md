# Test 1: choosing a design

*28-29 November 2026*

| | In short |
| --- | --- |
| **The question** | How much should the AI model decide, and how much should code decide? |
| **What was compared** | Three designs of our first engine, each with two models (GPT-6.2 Sol and Claude Sonnet 5.5) |
| **On what** | 20 questions, so 120 answers |
| **How it was graded** | First by one AI grader, then again by two graders who didn't know which design wrote the answer |
| **Result** | With GPT-6.2 Sol, the design where the model chooses every step gave **16 of 20** complete answers |
| **What it can't show** | How good the engine is on new questions: these 20 had been used while building it |

## The three designs

| Design | Who decides | Complete (GPT-6.2 Sol) | Complete (Sonnet 5.5) |
| --- | --- | ---: | ---: |
| **Scout Loop** ("A") | The model chooses each step | **16 of 20** | 7 |
| **Scout Orchestrator** ("C") | One model directs others, in an order fixed by code | 11 | 7 |
| **Scout Pipeline** ("B") | Code chooses which listings to open | 5 | 7 |

The second grading gave slightly different numbers but the same order for GPT-6.2 Sol: 18, 12 and 7.

## What's in this folder

| File or folder | What it holds |
| --- | --- |
| [`results.md`](results.md) | The full results |
| [`regrade-blind/`](regrade-blind/README.md) | The second, blind grading, and how it was done |
| `runs/`, `rows.jsonl` | Every run, step by step ([how to read them](runs/README.md)) |
| `grades.json`, `dossiers/`, [`rubric.md`](rubric.md) | The first grading: the grades, what the grader read, and its instructions |
| `run-lock.json` | The exact code and settings, fixed before the runs |

[All tests](../README.md) · Next: [test 2](../2-first-engine-test/README.md)
