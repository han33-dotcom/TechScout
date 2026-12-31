# Test 3: the raw data

For checking a detail or rebuilding a table. To understand the test, read the [results](../results.md) instead.

| Folder | What it holds |
| --- | --- |
| `cost/` | Cost and time of the runs in tests 1 and 2: the [tables](cost/records-analysis.md), the same as data (`records-analysis.json`), and one line for each run (`records-runs.jsonl`) |
| [`time-limits/`](time-limits/README.md) | The 72 runs with different time limits: the [tables and chart](time-limits/varied.md), every answer (`reports/`), and the grades with what the graders read (`grades/`) |
| `notes/` | The original [report](notes/report.md) |

**Names in these files**

| Here | Elsewhere |
| --- | --- |
| Design A, Design C | Scout Loop, Scout Orchestrator |
| T60, T90, T120 | The time limits, in seconds |
| D01 to D08 | The 8 questions of the time-limit runs |
| #272, #289, #308 | Test 1, test 2, and test 2's second run |
| PASS, PARTIAL, FAIL | Complete, incomplete, failed |
