# Test 2: the raw data

For checking a detail or rebuilding a table. To understand the test, read the [results](../results.md) instead.

| Folder | What it holds |
| --- | --- |
| `runs/` | Scout's 80 runs, step by step (`sol62.jsonl.gz`), a summary line for each (`rows.jsonl`), and the lock on the code and settings (`run-lock.json`) |
| [`answers-of-others/`](answers-of-others/README.md) | What ChatGPT, Claude and One Souq answered: one file for each question and assistant, and a [log](answers-of-others/run-log.md) |
| [`answers-without-ai/`](answers-without-ai/README.md) | What the simple search answered |
| [`grades/`](grades/README.md) | The blind grading: every grade (`grades.json`), the [tables](grades/tables.md), and exactly what the graders read (`dossiers/`) |
| `extra-checks/` | The [live check](extra-checks/live-check/README.md), the [second run](extra-checks/second-run/README.md), the [strict grading](extra-checks/strict-grading/strict-rescore.md) and the [pass threshold](extra-checks/pass-threshold/results.md) |
| `notes/` | The original [report](notes/report.md) and [run plan](notes/run-plan.md) |

**Names in these files**

| Here | Elsewhere |
| --- | --- |
| Design A, "tool loop" | Scout Loop |
| Design C, "team" | Scout Orchestrator |
| holdout-20 (H01 to H20) | The 20 new questions |
| eval-20 (E01 to E20) | The 20 questions from test 1 |
| PASS, PARTIAL, FAIL | Complete, incomplete, failed |

In the grading folders, `sealed.json` says which answer was whose (kept from the graders), `cache.jsonl` holds every grade as it
came back, and `calls.jsonl` lists the graders' calls with their cost.
