# #272 run records

The full records of the 120 runs behind [results.md](../notes/report.md): 20 requests x 3 designs
(A loop, B pipeline, C team) x 2 models (Sol 6.2 medium, Sonnet 5.5 medium), run on 28-29 November
2026 at the locked commit in [run-lock.json](run-lock.json). They were saved to `main` later, for
issue #301, unchanged from the copy the runner wrote (`var/scout-eval/272/`).

## Files

| File | Contents |
| --- | --- |
| `sol62.jsonl.gz` | 60 Sol 6.2 runs, one JSON object per line, ordered by design then request |
| `sonnet55.jsonl.gz` | 60 Sonnet 5.5 runs, same layout |
| `sol62-summary.json`, `sonnet55-summary.json` | The runner's per-model summaries (the same rows as [rows.jsonl](rows.jsonl)) |

The raw records total about 5.1 MB, so they are gzip-compressed (about 0.9 MB).

Each line is:

```json
{"model": "sol62", "arm": "A", "id": "E01", "record": { ... }}
```

`record` is the scout's run report exactly as written, with these keys: `run_id`, `request`,
`status`, `message`, `question`, `offers`, `proposed`, `turns`, `tool_calls`, `model_calls` (with
tokens and USD), `retailer_requests`, `seconds`, `spend`, `fallback`, `warnings`, `prompt_version`,
`observations` (URL, UTC time, SHA-256 and the page data each claim rests on), `searches`, `arm`
and `scope`.

## Reading them

```python
import gzip, json

with gzip.open("results/1-choosing-a-design/data/runs/sol62.jsonl.gz", "rt", encoding="utf-8") as fh:
    runs = [json.loads(line) for line in fh]

e01_a = next(r["record"] for r in runs if r["arm"] == "A" and r["id"] == "E01")
print(e01_a["status"], e01_a["message"])
```

From a shell: `gzip -dc sol62.jsonl.gz | head -n 1`.

## Dossiers and grades

[`../dossiers/`](../first-grading/dossiers/) holds what the graders read: one `E01.md` ... `E20.md` per request,
each with the request, its pass rule and a digest of the six runs (steps, search hits, offers and
the final message). The graders applied [rubric.md](../first-grading/rubric.md). Note that the dossiers include
the pass rules, so a blind re-grade (#309) should build its own inputs from these run records.

`dossiers/grades-1.json` ... `grades-4.json` are the four grader batches as returned (requests
E01-E05, E06-E10, E11-E15 and E16-E20). [`../grades.json`](../first-grading/grades.json) is the final, reviewed
set the results table counts.

## Checks before commit

The records and dossiers were scanned for API keys (`sk-`, bearer tokens, the OpenRouter key and
the other keys in the local environment, matched by value), database URLs (`postgres://`,
`postgresql://`) and email addresses. No key or database URL is present. The only email address is
a shop's public contact address quoted from its own page.
