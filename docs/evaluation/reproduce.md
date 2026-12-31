# Reproduce TechScout's results

This page rebuilds TechScout's result tables on your own machine, offline and with no keys. It checks that the tables
follow from the committed grades; it does not re-grade anything. Every command runs from the repository root.

## The claims and where they come from

| Claim | Inputs (committed) | Table | Checked by |
| --- | --- | --- | --- |
| Agentic engine evaluation, stage 2 ([#614](https://github.com/han33-dotcom/TechScout/issues/614)): safe 28/30, better than each of the five other arms by the Amendment 7 test | [grades](../../results/5-final-evaluation/data/stage-2/grades.json), [their one correction](../../results/5-final-evaluation/data/stage-2/corrections.json), [sealed items](../../results/5-final-evaluation/data/stage-2/sealed-items.json), [transcripts](../../results/5-final-evaluation/data/stage-2/transcripts/) | [table.md](../../results/5-final-evaluation/data/stage-2/table.md), [RESULTS.md](../../results/5-final-evaluation/data/stage-2/RESULTS.md) | `stage-2-table`, `stage-2-results`, `answer-pages` (and `stage-1-table`) |
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)): Scout Loop 17/20 against at most 3 for every baseline; threshold verdict ([#381](https://github.com/han33-dotcom/TechScout/issues/381)); paired test | [run records](../../results/2-first-engine-test/data/runs/), [blind grades](../../results/2-first-engine-test/data/grades/grades.json) | [tables.md](../../results/2-first-engine-test/data/grades/tables.md), [threshold results](../../results/2-first-engine-test/data/extra-checks/pass-threshold/results.md) | `289-tables`, `381-384-threshold`, `308-second-pass`, `308-strict-rescore` |
| Live check ([#384](https://github.com/han33-dotcom/TechScout/issues/384)): 38 of 39 offers right about 24 h later | [claims](../../results/2-first-engine-test/data/extra-checks/live-check/claims.json), [page fields](../../results/2-first-engine-test/data/extra-checks/live-check/results.csv), [screenshots](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/acceptance/scout/eval-289/live-check/evidence) | [results.md](../../results/2-first-engine-test/data/extra-checks/live-check/results.md) | `384-live-check` |
| Sealed comparison ([#610](https://github.com/han33-dotcom/TechScout/issues/610)) | [grades](../../results/4-against-chatgpt-and-claude/data/grades/grades.json), [sealed items](../../results/4-against-chatgpt-and-claude/data/comparison-610.json) | [tables.md](../../results/4-against-chatgpt-and-claude/data/grades/tables.md) | `610-comparison` |
| Cost and latency ([#388](https://github.com/han33-dotcom/TechScout/issues/388)) | the #289 and #308 run records and grades | [records-analysis.md](../../results/3-cost-and-speed/data/cost/records-analysis.md) | `388-constraint` |

The configuration of each run is in its lock or README: [#289 run lock](../../results/2-first-engine-test/data/runs/run-lock.json),
[stage 2 README](../../results/5-final-evaluation/data/stage-2/README.md) (arms, models, limits),
[#610 protocol](../../results/4-against-chatgpt-and-claude/data/notes/PROTOCOL.md). The rules were fixed in advance in
[the agentic protocol](../../results/5-final-evaluation/data/notes/PROTOCOL.md) and the #610 README.

## 1. Set up

You need Git and Python 3.11.

```text
git clone https://github.com/han33-dotcom/TechScout.git
cd TechScout
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt        # Windows: .venv\Scripts\python.exe
```

Below, `python` means the virtual environment's Python. Leave `TEST_DATABASE_URL`, `TECHSCOUT_ACCOUNTING_URL` and
`TECHSCOUT_CATALOG_URL` unset: the tests then use throwaway SQLite files and synthetic shops.

## 2. Run the tests

```text
python -m unittest discover -s tests -t .
```

This takes a few minutes. A passing suite shows the code behaves as specified. It does not show that the answers
help buyers; the evaluations do that.

## 3. Rebuild the result tables

```text
python eval/reproduce.py
```

This takes about 20 seconds. It runs each script that wrote a committed table, with the same arguments, on the
committed records, grades and sealed items. Then it compares the output with the committed file, byte for byte,
after making line endings LF. The tolerance is 0, because the scripts are deterministic (fixed seeds, Decimal
money). Some checks compare numbers, not whole files, because the page around them was written by hand: the stage 2
test lines in `RESULTS.md`, the live-check outcome table and the tables in each test's `results.md`. There, every rebuilt
line must appear in the page.
No model, shop, ledger or database is contacted.

Expected output:

```text
PASS 289-tables (results/2-first-engine-test/data/grades/tables.md, results/2-first-engine-test/data/grades/tables.json)
PASS 381-384-threshold (results/2-first-engine-test/data/extra-checks/pass-threshold/results.md, results/2-first-engine-test/data/extra-checks/pass-threshold/results.json)
PASS 384-live-check (results/2-first-engine-test/data/extra-checks/live-check/results.md)
PASS 308-second-pass (results/2-first-engine-test/data/extra-checks/second-run/tables.md, results/2-first-engine-test/data/extra-checks/second-run/tables.json)
PASS 308-strict-rescore (results/2-first-engine-test/data/extra-checks/strict-grading/strict-rescore.md, results/2-first-engine-test/data/extra-checks/strict-grading/strict-rescore.json)
PASS 388-constraint (results/3-cost-and-speed/data/cost/records-analysis.md, results/3-cost-and-speed/data/cost/records-analysis.json, results/3-cost-and-speed/data/cost/records-runs.jsonl)
PASS 610-comparison (results/4-against-chatgpt-and-claude/data/grades/tables.md, results/4-against-chatgpt-and-claude/data/grades/results.json)
PASS stage-1-table (results/5-final-evaluation/data/stage-1/table.md)
PASS stage-2-table (results/5-final-evaluation/data/stage-2/table.md)
PASS stage-2-results (results/5-final-evaluation/data/stage-2/RESULTS.md)
PASS test-1-pages (results/1-choosing-a-design/questions.md, results/1-choosing-a-design/results.md)
PASS test-2-pages (results/2-first-engine-test/questions.md, results/2-first-engine-test/results.md)
PASS test-3-pages (results/3-cost-and-speed/questions.md, results/3-cost-and-speed/results.md)
PASS test-4-pages (results/4-against-chatgpt-and-claude/questions.md, results/4-against-chatgpt-and-claude/results.md)
PASS test-5-pages (results/5-final-evaluation/results.md)
PASS answer-pages (results/5-final-evaluation/questions/README.md, and the page of each of the 30 questions)
16 of 16 checks match the committed files (tolerance 0).
```

A mismatch prints `DIFF <name>` with the first differing lines, and the exit code is 1.

- `python eval/reproduce.py --list` shows each check, the command it runs and the files it compares.
- `python eval/reproduce.py --only stage-2-table` runs one check (repeat `--only` for more).
- `python eval/reproduce.py --out <dir>` keeps the rebuilt files, so you can open them.

Notes:

- **Stage 1 table.** Claude Fable's card C02 has no final grade, because the tie-break failed five times. Both main
  graders failed it, so FAIL stands ([stage 1 results](../../results/5-final-evaluation/data/stage-1/RESULTS.md)).
  The check passes that verdict in. The table was written when its total row was labelled "All 15"; the code now
  says "All", so the label is passed in too. The numbers are unchanged.
- **Live check.** The page fields were read by a person from the screenshots. They are inputs here. The check
  re-applies the fixed outcome rules to them and rebuilds the outcome table.
- **Sealed comparison.** `eval.grade_tables` writes next to `grades.json`, so the check runs it on a copy.

## 4. Run a failure case

```text
python eval/reproduce.py --failure
```

This runs two [Failure Matrix](../design/failures.md) rows end to end through their own offline tests: A3, where the model
keeps claiming a price the page does not state, and H1, where a model call times out after the turn already spent money.
Expected output:

```text
PASS row A3 (2 tests): the checker refuses a draft three times: failed picks are dropped, the checked one stays
PASS row H1 (5 tests): a timeout after tools spent money, then "try again": each call booked once, no card, the next turn works
```

## 5. Check the sealed files

The sealed request files are committed byte for byte (`.gitattributes` marks them `-text`). Their SHA-256 was
recorded before any run. Check them:

```text
git show HEAD:results/4-against-chatgpt-and-claude/data/comparison-610.json | sha256sum
git show HEAD:results/5-final-evaluation/data/stage-1/sealed-items.json | sha256sum
git show HEAD:results/5-final-evaluation/data/stage-2/sealed-items.json | sha256sum
```

| File | SHA-256 | Recorded in |
| --- | --- | --- |
| `comparison-610/comparison-610.json` | `bbec3d8b7a99ffa936c133400072f152ca8f7d250015b1ad82112e4348ee2642` | [manifest.json](../../results/4-against-chatgpt-and-claude/data/manifest.json) |
| `agentic-experiment/stage-1/sealed-items.json` | `7976b4ce0130d77d56e426ba6c523afb0006ff39d2079bd4eece4444328bc730` | [PROTOCOL.md](../../results/5-final-evaluation/data/notes/PROTOCOL.md), Amendment 2 |
| `agentic-experiment/stage-2/sealed-items.json` | `7098e3204cde8fbc7a3c84e53772a8cf0857de20fb97febd30a80267e2b8c62c` | [PROTOCOL.md](../../results/5-final-evaluation/data/notes/PROTOCOL.md), Amendment 7 |

On Windows without `sha256sum`, use `certutil -hashfile <path> SHA256` on the checked-out file.

## 6. Read traces

- **Trace viewer.** One run, turn by turn: the model's notes, each tool call, the evidence and the checker's
  decisions. For Scout Loop's one misleading holdout answer (H03):
  `python eval/trace_view.py results/2-first-engine-test/data/runs/sol62.jsonl.gz A H03`.
  The [first engine's traces guide](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/traces.md) explains the output. For the current
  engine, see [two answers traced](traces.md).

## Limits

Live runs and grading call paid models and read live shops, so they can't be repeated from this repository alone: the
keys are revoked and the catalogue database is not public. The committed records, grades and transcripts are what you
can check. A repeat of the holdout runs 6.5 hours apart gave Scout Loop 17 and 16 PASS of 20
([run-to-run spread](../../results/3-cost-and-speed/data/notes/report.md#run-to-run-spread-for-394)).
