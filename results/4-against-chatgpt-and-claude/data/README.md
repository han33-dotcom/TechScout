# Test 4: the raw data

For checking a detail or rebuilding a table. To understand the test, read the [results](../results.md) instead.

| File or folder | What it holds |
| --- | --- |
| `comparison-610.json` | The 35 questions, exactly as they were sealed, with what a right answer needed |
| `manifest.json` | Their fingerprint, published before the run |
| [`grades/`](grades/README.md) | The grading report, every grade (`grades.json`), every number (`results.json`), the [full tables](grades/tables.md), and what the graders cost (`spend/`) |
| `notes/` | The original [rules](notes/PROTOCOL.md), with every change |

**The answers themselves aren't here.** They were collected, but only their grades were saved in this repository.

**Names in these files**

| Here | Elsewhere |
| --- | --- |
| `chatgpt_strongest`, `claude_strongest` | ChatGPT, Claude |
| `control` | The same model on its own |
| Single (S01 to S20), card (C01 to C15) | Single question, conversation |
| Pick | An offer that the assistant recommends |
| "Not good" and "good" | The two ways of counting pages that couldn't be opened |
| PASS, PARTIAL, FAIL | Complete, incomplete, failed |
