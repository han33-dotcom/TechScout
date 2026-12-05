# Reproduce TechScout's results

This page shows how to check TechScout's main results on your own machine. Most of it runs offline, with no keys.
Tracked in [#394](https://github.com/han33-dotcom/TechScout/issues/394). Names follow the [glossary](docs/glossary.md).

**Version.** Use the commit you checked out (the submission tag is `v1.0-course`). Record it with
`git rev-parse HEAD`. Every command below runs from the repository root.

## The claims and where they come from

| Claim | Inputs (committed) | Table | Checked by |
| --- | --- | --- | --- |
| Agentic engine evaluation, stage 2 ([#614](https://github.com/han33-dotcom/TechScout/issues/614)): safe 28/30, better than each of the five other arms by the Amendment 7 test | [grades](acceptance/scout/agentic-experiment/stage-2/grades.json), [sealed items](acceptance/scout/agentic-experiment/stage-2/sealed-items.json), [transcripts](acceptance/scout/agentic-experiment/stage-2/transcripts/) | [table.md](acceptance/scout/agentic-experiment/stage-2/table.md), [RESULTS.md](acceptance/scout/agentic-experiment/stage-2/RESULTS.md) | `stage-2-table`, `stage-2-results` (and `stage-1-table`) |
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)): Scout Loop 17/20 against at most 3 for every baseline; threshold verdict ([#381](https://github.com/han33-dotcom/TechScout/issues/381)); paired test | [run records](acceptance/scout/eval-289/runs/), [blind grades](acceptance/scout/eval-289/grades/grades.json) | [tables.md](acceptance/scout/eval-289/grades/tables.md), [threshold results](acceptance/scout/eval-289/threshold-381-384/results.md) | `289-tables`, `381-384-threshold`, `308-second-pass`, `308-strict-rescore` |
| Live check ([#384](https://github.com/han33-dotcom/TechScout/issues/384)): 38 of 39 offers right about 24 h later | [claims](acceptance/scout/eval-289/live-check/claims.json), [page fields](acceptance/scout/eval-289/live-check/results.csv), [screenshots](acceptance/scout/eval-289/live-check/evidence/) | [results.md](acceptance/scout/eval-289/live-check/results.md) | `384-live-check` |
| Sealed comparison ([#610](https://github.com/han33-dotcom/TechScout/issues/610)) | [grades](acceptance/scout/comparison-610/grades/grades.json), [sealed items](acceptance/scout/comparison-610/comparison-610.json) | [tables.md](acceptance/scout/comparison-610/grades/tables.md) | `610-comparison` |
| Cost and latency ([#388](https://github.com/han33-dotcom/TechScout/issues/388)) | the #289 and #308 run records and grades | [records-analysis.md](acceptance/scout/constraint/records-analysis.md) | `388-constraint` |

The configuration of each run is in its lock or README: [#289 run lock](acceptance/scout/eval-289/run-lock.json),
[stage 2 README](acceptance/scout/agentic-experiment/stage-2/README.md) (arms, models, limits),
[#610 protocol](acceptance/scout/comparison-610/README.md). The rules were fixed in advance in
[the agentic protocol](acceptance/scout/agentic-experiment/PROTOCOL.md) and the #610 README.

## 1. Set up on a clean machine

You need Git and Python 3.11 (the CI version). Install the dependencies once, while online. After that, everything
in sections 2 to 6 runs offline.

Windows (PowerShell):

```powershell
git clone https://github.com/han33-dotcom/TechScout.git
cd TechScout
git checkout v1.0-course
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Linux or macOS:

```bash
git clone https://github.com/han33-dotcom/TechScout.git
cd TechScout
git checkout v1.0-course
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Below, `python` means the virtual environment's Python (`.venv\Scripts\python.exe` or `.venv/bin/python`).
Leave `TEST_DATABASE_URL`, `TECHSCOUT_ACCOUNTING_URL` and `TECHSCOUT_CATALOG_URL` unset. The tests then use
throwaway SQLite files and synthetic shops.

## 2. Run the tests

The full suite takes about 12 minutes:

```text
python -m unittest discover -s tests -v
```

A fast subset takes about a minute (212 tests, 45 to 60 s on a laptop). It covers the checker, the Failure Matrix,
the tool contracts, the result-table scripts and this reproduction:

```text
python -m unittest tests.test_reproduce tests.test_failure_matrix tests.test_scout_contract tests.test_scout_checker tests.test_tool_contracts tests.test_scout_interface tests.test_agentic_experiment tests.test_agentic_stage1 tests.test_acceptance_rule tests.test_live_check_sample tests.test_apply_381_384 tests.test_tables_289 tests.test_comparison_610 tests.test_constraint_388 tests.test_trace_view
```

Expect `Ran 212 tests` and `OK`. A passing suite shows the code behaves as specified. It does not show that the
answers help buyers; the evaluations below do that.

## 3. Rebuild the result tables

```text
python eval/reproduce.py
```

This takes about 20 seconds. It runs each script that wrote a committed table, with the same arguments, on the
committed records, grades and sealed items. Then it compares the output with the committed file, byte for byte,
after making line endings LF. The tolerance is 0, because the scripts are deterministic (fixed seeds, Decimal
money). Two checks compare numbers, not whole files, because the page around them was written by hand: the stage 2
test lines in `RESULTS.md` and the live-check outcome table. There, every rebuilt line must appear in the page.
No model, shop, ledger or database is contacted.

Expected output:

```text
PASS 289-tables (acceptance/scout/eval-289/grades/tables.md, acceptance/scout/eval-289/grades/tables.json)
PASS 381-384-threshold (acceptance/scout/eval-289/threshold-381-384/results.md, acceptance/scout/eval-289/threshold-381-384/results.json)
PASS 384-live-check (acceptance/scout/eval-289/live-check/results.md)
PASS 308-second-pass (acceptance/scout/eval-289/second-pass/tables.md, acceptance/scout/eval-289/second-pass/tables.json)
PASS 308-strict-rescore (acceptance/scout/eval-289/strict-rescore/strict-rescore.md, acceptance/scout/eval-289/strict-rescore/strict-rescore.json)
PASS 388-constraint (acceptance/scout/constraint/records-analysis.md, acceptance/scout/constraint/records-analysis.json, acceptance/scout/constraint/records-runs.jsonl)
PASS 610-comparison (acceptance/scout/comparison-610/grades/tables.md, acceptance/scout/comparison-610/grades/results.json)
PASS stage-1-table (acceptance/scout/agentic-experiment/stage-1/table.md)
PASS stage-2-table (acceptance/scout/agentic-experiment/stage-2/table.md)
PASS stage-2-results (acceptance/scout/agentic-experiment/stage-2/RESULTS.md)
10 of 10 checks match the committed files (tolerance 0).
```

A mismatch prints `DIFF <name>` with the first differing lines, and the exit code is 1.

- `python eval/reproduce.py --list` shows each check, the command it runs and the files it compares.
- `python eval/reproduce.py --only stage-2-table` runs one check (repeat `--only` for more).
- `python eval/reproduce.py --out <dir>` keeps the rebuilt files, so you can open them.

Notes:

- **Stage 1 table.** Claude Fable's card C02 has no final grade, because the tie-break failed five times. Both main
  graders failed it, so FAIL stands ([stage 1 results](acceptance/scout/agentic-experiment/stage-1/RESULTS.md)).
  The check passes that verdict in. The table was written when its total row was labelled "All 15"; the code now
  says "All", so the label is passed in too. The numbers are unchanged.
- **Live check.** The page fields were read by a person from the screenshots. They are inputs here. The check
  re-applies the fixed outcome rules to them and rebuilds the outcome table.
- **Sealed comparison.** `eval.grade_tables` writes next to `grades.json`, so the check runs it on a copy.

## 4. Run a failure case

```text
python eval/reproduce.py --failure
```

This runs [Failure Matrix](docs/failure-matrix.md#the-matrix) row F5 (Scout) end to end, through its own test and synthetic
shops. A shop's page changed and now reads "Price on request". The scripted model still claims USD 45.00. Scout must
drop the offer, invent no price and tell the buyer nothing was confirmed. The expected text is read from the
matrix row. Expected output:

```text
Failure Matrix row F5: shop page changed, no price on it; the model claims USD 45.00
status: no_match
offers shown: 0
warnings: The model summary mentioned amounts that were not verified: USD 45.00
buyer sees:
  No suitable offer could be confirmed at the shops checked.
  Prices are the shops' listed prices as shown. We don't check VAT or delivery.
expected (docs/failure-matrix.md, row F5): No suitable offer could be confirmed at the shops checked.
  ok   the row's own test passes
  ok   the buyer's message opens with the expected text
  ok   status no_match
  ok   no offer shown
  ok   the claimed 45 is not in the message
  ok   a warning names the unverified amount
PASS F5: no price invented, the offer dropped, the buyer told nothing was confirmed

PASS Agentic engine row A3 (2 tests): the checker refuses a draft three times: failed picks are dropped, the checked one stays
PASS Agentic engine row H1 (5 tests): a timeout after tools spent money, then "try again": each call booked once, no card, the next turn works
```

The last two lines run the Agentic engine's own Failure Matrix rows A3 and H1 (the engine on the TechScout page) through their offline tests.

Every row of the matrix runs with `python -m unittest discover -s tests -p test_failure_matrix.py -v`.

## 5. Check the sealed files

The sealed request files are committed byte for byte (`.gitattributes` marks them `-text`). Their SHA-256 was
recorded before any run. Check them:

```text
git show HEAD:acceptance/scout/comparison-610/comparison-610.json | sha256sum
git show HEAD:acceptance/scout/agentic-experiment/stage-1/sealed-items.json | sha256sum
git show HEAD:acceptance/scout/agentic-experiment/stage-2/sealed-items.json | sha256sum
```

| File | SHA-256 | Recorded in |
| --- | --- | --- |
| `comparison-610/comparison-610.json` | `bbec3d8b7a99ffa936c133400072f152ca8f7d250015b1ad82112e4348ee2642` | [manifest.json](acceptance/scout/comparison-610/manifest.json) |
| `agentic-experiment/stage-1/sealed-items.json` | `7976b4ce0130d77d56e426ba6c523afb0006ff39d2079bd4eece4444328bc730` | [PROTOCOL.md](acceptance/scout/agentic-experiment/PROTOCOL.md), Amendment 2 |
| `agentic-experiment/stage-2/sealed-items.json` | `7098e3204cde8fbc7a3c84e53772a8cf0857de20fb97febd30a80267e2b8c62c` | [PROTOCOL.md](acceptance/scout/agentic-experiment/PROTOCOL.md), Amendment 7 |

On Windows without `sha256sum`, use `certutil -hashfile <path> SHA256` on the checked-out file.

## 6. Read traces and replay a fault

- **Trace viewer.** One run, turn by turn: the model's notes, each tool call, the evidence and the checker's
  decisions. For Scout Loop's one misleading holdout answer (H03):
  `python eval/trace_view.py acceptance/scout/eval-289/runs/sol62.jsonl.gz A H03`.
  The [traces guide](docs/grading/traces.md) explains the output.
- **Replay before and after a fix.** A recorded checker decision runs offline against any commit:
  `python eval/replay_387.py run tests/fixtures/replay_387/sol62-B-E09.json --code .`
  To replay an old commit, add a `git worktree` for it and pass its folder to `--code`
  ([how](docs/grading/traces.md#replay-before-and-after-the-fix)).

## 7. What needs keys

Live runs and grading call paid models and read live shops. They need keys we cannot share. The committed records,
grades and transcripts are what you can check offline.

| Step | Command | Needs | Offline instead |
| --- | --- | --- | --- |
| Live Scout run | `python eval/run_scout.py acceptance/scout/requests/development.json --out var/scout-eval/dev --ids D08` | `OPENROUTER_API_KEY`, `var/inference.json`, ledger (`TECHSCOUT_ACCOUNTING_URL`); catalogue (`TECHSCOUT_CATALOG_URL`) optional | committed run records |
| Holdout runs (#289) | `python eval/run_289.py run` (after `eval/lock_289.py --commit-lock`) | OpenRouter, ledger, catalogue, live shops | [eval-289/runs](acceptance/scout/eval-289/runs/) |
| Blind grading (#289) | `python eval/grade_blind.py grade ... --out <dir>` | OpenRouter, ledger | [grades.json](acceptance/scout/eval-289/grades/grades.json), dossiers and grader calls |
| Agentic engine stages 1 and 2 | `python -m eval.agentic_stage1 run --items FILE --sha256 HEX --out DIR ...` | OpenRouter, ledger, catalogue, live shops, the Codex and Claude Code apps signed in, LebTech's live site | the transcripts and grades in [stage-2/](acceptance/scout/agentic-experiment/stage-2/) |
| Grading the comparisons | `python -m eval.grade_compare grade TRANSCRIPTS --evidence DIR --items FILE --out DIR` | OpenRouter, ledger | committed `grades.json` |
| Live check (#384) | open the 40 sampled pages in a browser | a person and a browser | [results.csv](acceptance/scout/eval-289/live-check/results.csv) and screenshots |

**Expected range for a live rerun.** A live rerun reads today's shop pages, so it will not match the record
exactly. The two holdout passes at the same lock, 6.5 hours apart, give the spread
([run-to-run spread](acceptance/scout/constraint/README.md#run-to-run-spread-for-394)): Scout Loop PASS 17 and 16
of 20, settled spend USD 1.659 and 1.700 (2.5% apart), median latency 41.4 s and 39.9 s. The tolerance, about twice
that spread, is: PASS within ±2 of 20 (15 to 19 for Scout Loop on holdout-20), total spend within ±10%
(about USD 1.49 to 1.82 for 20 runs), and median latency within ±5 s (about 36 to 46 s). Prices and stock change
over days, so the rerun should be close in time to be comparable; shops that changed or left make it differ more.

## Limits

- `eval/reproduce.py` checks that the committed tables follow from the committed grades. It does not re-grade
  anything; grading needs model calls.
- The fast subset and the reproduction were run on Windows with Python 3.13; CI runs Python 3.11 on Linux.
