# Test 5: the raw data

For checking a detail or rebuilding a table. To understand the test, read the [results](../results.md) instead.

| File or folder | What it holds |
| --- | --- |
| [`stage-2/`](stage-2/RESULTS.md) | **The final round, 30 questions:** the original results, every answer (`transcripts/`), every grade (`grades.json`), the [one correction](stage-2/corrections.json), the questions as sealed (`sealed-items.json`), and TechScout's steps (`records/`) |
| [`stage-1/`](stage-1/RESULTS.md) | The first round, 15 questions, in the same form |
| [`cost.md`](cost.md) | How long the answers took and what they cost |
| [`quick-check/`](quick-check/README.md), [`development/`](development/README.md) | Small checks while building the engine. Never proof of quality |
| `notes/` | The original [rules](notes/PROTOCOL.md) with every change, and what the question writer was told ([first round](notes/writer-brief.md), [final round](notes/writer-brief-2.md)) |

**Names in these files**

| Here | Elsewhere |
| --- | --- |
| "The experiment", `agentic` | TechScout |
| `codex_sol`, `codex_terra`, `codex_luna` | GPT-6.2 Sol (the same model on its own), GPT-6.1 Terra, GPT-6 Luna |
| `claude_strongest`, `lebtech` | Claude Fable 5.2, Volt |
| Arm, item, card | Assistant, question, conversation |
| PASS, PARTIAL, FAIL | Complete, incomplete, failed. Safe is the first two together |
| "Not good" and "good" | The two ways of counting offers whose page couldn't be opened |
