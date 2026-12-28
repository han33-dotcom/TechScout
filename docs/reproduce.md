# Reproduce TechScout's results

This page rebuilds TechScout's result tables on your own machine, offline and with no keys. It checks that the tables
follow from the committed grades; it does not re-grade anything. Every command runs from the repository root.

## The claims and where they come from

| Claim | Inputs (committed) | Table | Checked by |
| --- | --- | --- | --- |
| Agentic engine evaluation, stage 2 ([#614](https://github.com/han33-dotcom/TechScout/issues/614)): safe 28/30, better than each of the five other arms by the Amendment 7 test | [grades](../acceptance/scout/agentic-experiment/stage-2/grades.json), [sealed items](../acceptance/scout/agentic-experiment/stage-2/sealed-items.json), [transcripts](../acceptance/scout/agentic-experiment/stage-2/transcripts/) | [table.md](../acceptance/scout/agentic-experiment/stage-2/table.md), [RESULTS.md](../acceptance/scout/agentic-experiment/stage-2/RESULTS.md) | `stage-2-table`, `stage-2-results` (and `stage-1-table`) |
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)): Scout Loop 17/20 against at most 3 for every baseline; threshold verdict ([#381](https://github.com/han33-dotcom/TechScout/issues/381)); paired test | [run records](../acceptance/scout/eval-289/runs/), [blind grades](../acceptance/scout/eval-289/grades/grades.json) | [tables.md](../acceptance/scout/eval-289/grades/tables.md), [threshold results](../acceptance/scout/eval-289/threshold-381-384/results.md) | `289-tables`, `381-384-threshold`, `308-second-pass`, `308-strict-rescore` |
| Live check ([#384](https://github.com/han33-dotcom/TechScout/issues/384)): 38 of 39 offers right about 24 h later | [claims](../acceptance/scout/eval-289/live-check/claims.json), [page fields](../acceptance/scout/eval-289/live-check/results.csv), [screenshots](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/acceptance/scout/eval-289/live-check/evidence) | [results.md](../acceptance/scout/eval-289/live-check/results.md) | `384-live-check` |
| Sealed comparison ([#610](https://github.com/han33-dotcom/TechScout/issues/610)) | [grades](../acceptance/scout/comparison-610/grades/grades.json), [sealed items](../acceptance/scout/comparison-610/comparison-610.json) | [tables.md](../acceptance/scout/comparison-610/grades/tables.md) | `610-comparison` |
| Cost and latency ([#388](https://github.com/han33-dotcom/TechScout/issues/388)) | the #289 and #308 run records and grades | [records-analysis.md](../acceptance/scout/constraint/records-analysis.md) | `388-constraint` |

The configuration of each run is in its lock or README: [#289 run lock](../acceptance/scout/eval-289/run-lock.json),
[stage 2 README](../acceptance/scout/agentic-experiment/stage-2/README.md) (arms, models, limits),
[#610 protocol](../acceptance/scout/comparison-610/README.md). The rules were fixed in advance in
[the agentic protocol](../acceptance/scout/agentic-experiment/PROTOCOL.md) and the #610 README.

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
python -m unittest discover -s tests
```

This takes about 10 minutes. A passing suite shows the code behaves as specified. It does not show that the answers
help buyers; the evaluations do that.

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
  graders failed it, so FAIL stands ([stage 1 results](../acceptance/scout/agentic-experiment/stage-1/RESULTS.md)).
  The check passes that verdict in. The table was written when its total row was labelled "All 15"; the code now
  says "All", so the label is passed in too. The numbers are unchanged.
- **Live check.** The page fields were read by a person from the screenshots. They are inputs here. The check
  re-applies the fixed outcome rules to them and rebuilds the outcome table.
- **Sealed comparison.** `eval.grade_tables` writes next to `grades.json`, so the check runs it on a copy.

## 4. Run a failure case

```text
python eval/reproduce.py --failure
```

This runs [Failure Matrix](failure-matrix.md#the-matrix) row F5 (Scout) end to end, through its own test and synthetic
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
| `comparison-610/comparison-610.json` | `bbec3d8b7a99ffa936c133400072f152ca8f7d250015b1ad82112e4348ee2642` | [manifest.json](../acceptance/scout/comparison-610/manifest.json) |
| `agentic-experiment/stage-1/sealed-items.json` | `7976b4ce0130d77d56e426ba6c523afb0006ff39d2079bd4eece4444328bc730` | [PROTOCOL.md](../acceptance/scout/agentic-experiment/PROTOCOL.md), Amendment 2 |
| `agentic-experiment/stage-2/sealed-items.json` | `7098e3204cde8fbc7a3c84e53772a8cf0857de20fb97febd30a80267e2b8c62c` | [PROTOCOL.md](../acceptance/scout/agentic-experiment/PROTOCOL.md), Amendment 7 |

On Windows without `sha256sum`, use `certutil -hashfile <path> SHA256` on the checked-out file.

## 6. Read traces and replay a fault

- **Trace viewer.** One run, turn by turn: the model's notes, each tool call, the evidence and the checker's
  decisions. For Scout Loop's one misleading holdout answer (H03):
  `python eval/trace_view.py acceptance/scout/eval-289/runs/sol62.jsonl.gz A H03`.
  The [traces guide](traces.md) explains the output.
- **Replay before and after a fix.** A recorded checker decision runs offline against any commit:
  `python eval/replay_387.py run tests/fixtures/replay_387/sol62-B-E09.json --code .`
  To replay an old commit, add a `git worktree` for it and pass its folder to `--code`
  ([how](traces.md#replay-before-and-after-the-fix)).

## Limits

Live runs and grading call paid models and read live shops, so they can't be repeated from this repository alone: the
keys are revoked and the catalogue database is not public. The committed records, grades and transcripts are what you
can check. A repeat of the holdout runs 6.5 hours apart gave Scout Loop 17 and 16 PASS of 20
([run-to-run spread](../acceptance/scout/constraint/README.md#run-to-run-spread-for-394)).
