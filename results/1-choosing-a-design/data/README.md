# Test 1: the raw data

For checking a detail or rebuilding a table. To understand the test, read the [results](../results.md) instead.

| Folder | What it holds |
| --- | --- |
| [`runs/`](runs/README.md) | The 120 runs, step by step (`*.jsonl.gz`), a summary line for each (`rows.jsonl`), and the lock on the code and settings (`run-lock.json`) |
| `first-grading/` | The first grading: every grade (`grades.json`), the graders' [instructions](first-grading/rubric.md), and what they read (`dossiers/`) |
| [`second-grading/`](second-grading/README.md) | The blind grading: every grade (`grades.json`), the [summary](second-grading/summary.md), the [comparison](second-grading/comparison.md) with the first one, and exactly what the graders read (`dossiers/`) |
| `notes/` | The original [report](notes/report.md) |

**Names in these files**

| Here | Elsewhere |
| --- | --- |
| Design A, "loop" | Scout Loop |
| Design B, "pipeline" | Scout Pipeline |
| Design C, "team" | Scout Orchestrator |
| `sol62`, `sonnet55` | GPT-6.2 Sol, Claude Sonnet 5.5 |
| eval-20 (E01 to E20) | The 20 questions |
| PASS, PARTIAL, FAIL | Complete, incomplete, failed |

In `second-grading/`, `sealed.json` says which answer was whose (kept from the graders), `cache.jsonl` holds every grade as it
came back, and `calls.jsonl` lists the graders' calls with their cost.
