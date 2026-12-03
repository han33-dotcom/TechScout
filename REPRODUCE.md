# Reproduce TechScout

Track the submission package in [#394](https://github.com/han33-dotcom/TechScout/issues/394).
The commands here work from the repository root. Record the checkout with `git rev-parse HEAD`.
For a submission rerun, check out the tag cited in [the report](docs/report.md) once it is published.

## Set up Python 3.11

### Windows PowerShell

```powershell
py -3.11 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe -m tests.test_failure_matrix ShopFailureRows.test_changed_page_without_a_price_never_gets_an_invented_price
```

### macOS or Linux

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m tests.test_failure_matrix ShopFailureRows.test_changed_page_without_a_price_never_gets_an_invented_price
```

Install the dependencies while online. The failure case and the ordinary unit suite then run without credentials
or network access. Leave `TEST_DATABASE_URL` unset to use disposable local SQLite fixtures. To run the unit
suite, use the same virtual environment Python with `-m unittest discover -s tests -v`.

## Offline failure case

The last command above runs [Failure Matrix row F5](docs/failure-matrix.md#the-matrix). A synthetic shop page
says “Price on request.” A scripted model claims USD 45.00. Scout reads the page, drops the unsupported offer and
returns the buyer message. The test prints the message from the actual run and checks its exact text, a
`no_match` status, zero offers and an unverified-amount warning. Expect the following buyer message.

```text
No suitable offer could be confirmed at the shops checked.
Prices are the listed prices, before VAT and delivery.
```

The runner should report one test and `OK`. A different message or result fails the check.

## Offline results tables

For the previously scored #289 run, [the existing per-arm table tool](eval/tables_289.py) produces
PASS, PARTIAL, FAIL and misleading counts from its published grades. [The #388 analysis tool](eval/constraint_388.py)
produces latency and settled or uncertain spend metrics from the recorded runs. Use only evidence released by
the evaluation owner. Neither tool makes live model or shop calls.

On a checkout with the released records, these commands write the historical results under `var/` and compare
them with the published tables. Run them with the virtual environment's Python. Each `git diff` should give no
output and exit zero. The comparison ignores CRLF versus LF on different operating systems.

```text
python -c "from pathlib import Path; Path('var/reproduce-289').mkdir(parents=True, exist_ok=True)"
python eval/tables_289.py acceptance/scout/eval-289/grades/grades.json --out var/reproduce-289
python eval/constraint_388.py --out var/reproduce-388
git diff --no-index --ignore-cr-at-eol acceptance/scout/eval-289/grades/tables.md var/reproduce-289/tables.md
git diff --no-index --ignore-cr-at-eol acceptance/scout/constraint/records-analysis.md var/reproduce-388/records-analysis.md
```

After the evaluation owner releases the submission inputs, this section needs the exact grades, run records
and report version for the submission, along with a zero-tolerance comparison of the regenerated tables to
the report. The current #613 comparison has its own records and grades.

## Live rerun and independent verification

Reserve the live rerun for development prompts and a slot and spend approved by the evaluation owner. The live
runner requires its inference configuration, a model key and a shared-ledger connection. Keep those values out
of the repository and leave the evaluation sets sealed. The submission command and its acceptable live range
remain pending the evidence cited by the report.

For the final independent rerun, use a clean checkout of the submission tag and record the exact commands,
outputs and any setup friction on #394. Record the full unit-suite result there as well.
