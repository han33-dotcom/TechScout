# Test 2: the first engine on new questions

*30 November 2026*

| | In short |
| --- | --- |
| **The question** | Does our first engine, Scout, work on questions it has never seen, and is it better than what buyers use today? |
| **What was compared** | Two designs of Scout against ChatGPT and Claude with web search, One Souq's search and its AI assistant, and a simple search with no AI model |
| **On what** | 20 new questions, plus the 20 from test 1 for context |
| **How it was graded** | Two AI graders who didn't know who wrote an answer, with a third as tie-break |
| **Result** | Scout gave **17 of 20** complete answers. Nobody else gave more than 3 |
| **What it can't show** | That Scout met our own bar. We had said in advance that it must give no misleading answer, and it gave one |

| On the 20 new questions | Complete | Misleading |
| --- | ---: | ---: |
| **Scout Loop** (chosen) | **17** | 1 |
| Scout Orchestrator | 15 | 2 |
| One Souq search | 3 | 16 |
| One Souq Ask AI (18 answered) | 3 | 13 |
| ChatGPT with web search | 2 | 16 |
| Claude with web search | 2 | 18 |
| Simple search, no AI model | 0 | 16 |

A day later, 38 of 39 of Scout's offers still matched the shops' pages.

## What's in this folder

| File or folder | What it holds |
| --- | --- |
| [`report.md`](report.md) | The full report, and why Scout Loop was chosen |
| [`grades/`](grades/README.md) | The blind grading, with [every table](grades/tables.md) |
| [`threshold-381-384/`](threshold-381-384/README.md) | The bar we set in advance, and how Scout missed it |
| [`live-check/`](live-check/README.md) | The check of 39 offers a day later |
| [`competitors/`](competitors/README.md), [`rules-baseline/`](rules-baseline/README.md) | What the others answered |
| [`second-pass/`](second-pass/README.md), [`strict-rescore/`](strict-rescore/README.md) | Two extra checks: a repeat of the test, and a stricter grading |
| `runs/`, `run-lock.json` | Scout's runs, and the exact code and settings |

Before: [test 1](../1-choosing-a-design/README.md) · [All tests](../README.md) · Next: [test 3](../3-cost-and-speed/README.md)

---

*The original working notes follow, as written at the time.*

> **Evidence index:** The holdout evaluation (#289): run plan, lock and run records · status: **headline** · [all evaluations](../README.md) · names: [glossary](../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# #289 day-2 runbook: lock and 80 runs

Designs A (tool loop) and C (team) on Sol 6.2 at medium effort, once each over eval-20 (E01-E20) and
holdout-20 (holdout-10 H01-H10, holdout-10b H11-H20): 40 requests x 2 designs = **80 runs**. Each request
runs A and C back to back; the design order alternates (A first on E01, C first on E02, and so on across all
40). The code is [`eval/lock_289.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/eval/lock_289.py) and [`eval/run_289.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/eval/run_289.py).
Grading is blind and done afterwards (#309). The expectations files are read only after all 80 runs finish.

Nothing in this folder exists before day 2 except this README. The lock writes `run-lock.json`, and the
records step writes `runs/`. The #384 live-check protocol (`live-check/README.md`) was added beside it
before the records.

**After the runs (added 30 Nov).** The baselines on the same 40 requests are in
[`competitors/`](competitors/run-log.md) (One Souq search, One Souq Ask AI, ChatGPT search and Claude web
search, #307) and [`rules-baseline/`](rules-baseline/) (#383). All arms were graded blind in one pool in
[`grades/`](grades/README.md) (#460); the per-arm holdout-20 results with Wilson 95% intervals are in
[`grades/tables.md`](grades/tables.md#holdout-20-fresh-the-headline). eval-20 is contaminated and is
reported only for context. A and C were within the grader margin on holdout-20, so the conditional
[second pass](second-pass/README.md) ran (#471). **The graded report and the design choice (A) are in
[report.md](report.md) (#308).**
A manual-search arm (#382) was planned to write `manual/`, but it was dropped before any search was made
and the folder was never created
([reason](https://github.com/han33-dotcom/TechScout/issues/382#issuecomment-7284792778)).

## Before you start

- **Merged on main:** #324 (`catalog_store eval-lock`), #325 and #305, plus #326 if possible. Check that
  `python -m app.scout.catalog_store eval-lock status` prints one JSON line and exits 0, meaning no lock.
- **In the checkout:** `.env` (with `OPENROUTER_API_KEY`) and `var/inference-sol62.json` (effort `medium`).
  Neither is committed.
- **Environment:** the shared ledger variables, and `TECHSCOUT_CATALOG_URL` set to the catalogue
  **writer** login. `pin` and `eval-lock start` write to the catalogue database, so the read-only login
  cannot run them. Never print either variable.
- **Credits:** at least USD 10 on the model provider. A run that hits "insufficient credits" stops the runner.
- **Do not change** code, prompts, `config/scout-shops.json` or the catalogue from the lock until the
  eval-lock ends. Do not start catalogue runs or add shops in that window. The eval-lock guard (#324) and
  the admission freeze (`AGENTS.md`, #310) enforce this.

All commands run from the repository root in PowerShell. Use the virtual environment's Python
(`.venv/Scripts/python.exe` on Windows) wherever these commands show `python`.

## 1. Lock (about 5 minutes)

Start a branch from current main for the lock and the records:

```powershell
git switch -c eval/289-day2 origin/main
```

Pin the newest published full catalogue run at lock time. The store pins one run, and a run holds only the
shops it read, so `--catalog-run latest` picks the newest finished, non-test run with snapshots for at least
90% of the live shops. It skips newer partial runs, such as a manual catch-up of a few new shops, and lists
them in `catalogue.skipped_partial_runs`. `--commit-lock` refuses a run under 90%.

The eval-lock must not start while any catalogue run is in progress. Check both sources below: the
workflow list does not show manual runs from someone's PC, but `catalog_store status` does, as rows with
`"finished_at": null`. The lock lists such runs, started in the last 12 h, in
`catalogue_runs_in_progress`, and `--commit-lock` refuses while there are any.

```powershell
gh run list --workflow catalog.yml --limit 5
```

```powershell
python -m app.scout.catalog_store status --limit 5
```

Do a dry run first, and repeat it just before locking, because shops can still be taken off trial. It
prints the lock and pins, locks and writes nothing. Check:
- `working_tree_clean: true` and the hashes.
- `shops_live` (trial shops are left out) and `shop_flags` (`trial`, `nightly_refresh_off`, `disabled`).
- `catalogue_runs_in_progress` is empty.
- `catalogue.run_id`, which should be the run you expect, with `catalogue.coverage` of at least 0.9, and
  `catalogue.shops` with `age_hours_at_lock`.
- `catalogue.live_without_snapshot`: live shops with no snapshot in this run, which are searched live.
- `catalogue.stale_at_lock` and `catalogue.fresh_only_by_window`: both are normally empty.

```powershell
python eval/lock_289.py --catalog-run latest
```

The scout searches a shop's snapshot only while it is younger than 36 hours, and asks the shop live after
that. So that no shop switches from catalogue to live search part-way through the 80 runs, the runner
raises that limit by the lock's 8-hour window (`catalogue.search_max_age_hours`, 44). Each scored process
also gets `--catalog-run <run_id>`, so it refuses to run on any other catalogue. Start the 80 runs within
the window. The runner warns if a resumed run starts after it.

Then take the lock with the `catalogue.run_id` the last dry run printed, not `latest`, so that a run
finishing in between cannot be pinned unseen. It refuses a dirty tree or a lock that is already active. It
then runs
`catalog_store pin <run_id>` and `catalog_store eval-lock start --issue 289 --catalog-run <run_id>`, and
writes `results/2-first-engine-test/run-lock.json`:

```powershell
python eval/lock_289.py --catalog-run <run_id> --commit-lock
```

Commit the lock, and push it so the lock time is on record before the first run:

```powershell
git add results/2-first-engine-test/run-lock.json; git commit -m "Lock the #289 evaluation"; git push -u origin eval/289-day2
```

## 2. Pinned catalogue and smoke test (about 5 minutes, about USD 0.2)

`fetch` runs the same checks as `run`: the lock is committed, HEAD is the locked commit plus only
lock-folder files, the hashes match and the eval-lock is active for #289 on the locked catalogue run. It
then moves `var/scout-catalog/` aside to `var/scout-catalog.before-289-<time>/`, fetches the pinned run
with `catalog_store fetch var/scout-catalog --run <run_id>` and checks every shop file's SHA-256 against
the lock.

```powershell
python eval/run_289.py fetch
```

Smoke test on development request D08, which is not scored, writing to `var/scout-eval/289-smoke/`. Both
designs should end with status `offers` in under 90 s each.

```powershell
python eval/run_289.py run --smoke --requests results/questions/development.json --ids D08
```

## 3. The 80 runs (about 2-3 hours, about USD 5-6)

Run it in its own terminal and keep the machine awake:

```powershell
python eval/run_289.py run 2>&1 | Tee-Object -FilePath var/scout-eval/289-console.log
```

Each request is one `eval/run_scout.py` process with both designs, about 40-60 s a run and 10 s gaps, so
about 2-3 minutes a request. Sol 6.2 cost about USD 0.07-0.13 a run for A and USD 0.05-0.06 for C in the
smoke tests. Reports go to `var/scout-eval/289/sol62/<A|C>/<id>.json` and one row a run to
`var/scout-eval/289/rows.jsonl`. Each run's stderr goes to `var/scout-eval/289/logs/`. To print the order
without running anything:

```powershell
python eval/run_289.py plan
```

When all 80 reports exist, the runner calls `catalog_store eval-lock end --issue 289` and prints
`{"done": true, "eval_lock": "ended"}`.

### If a run fails mid-way

- **Re-run the same command.** A run whose report exists is never repeated, so the runner resumes with the
  missing ones. The snapshot is not fetched again if the folder still matches the lock. The eval-lock stays
  active until all 80 reports exist.
- **A finished run is a result,** whatever its status (`offers`, `no_offers`, `error`, a fallback). Never
  delete a report to get a second try.
- **A run with no report** (the process crashed, provider or ledger outage, machine restart) may be
  re-run. `rows.jsonl` is append-only, so the crash row stays on record. List every re-run in the results
  (#289, #308).
- **Insufficient credits** stops the runner with exit code 2. Top up and re-run the command.
- **Refused to start** (`refusing to start: ...`): fix the cause, don't work around it. If HEAD moved,
  return to the lock commit (`git switch eval/289-day2`). If a file changed, restore it. If the eval-lock
  is not active, find out why before going on.
- **Abandoning the attempt:** end the lock by hand, so catalogue runs can resume, and record why on #289. A
  later attempt needs a new lock.

```powershell
python -m app.scout.catalog_store eval-lock end --issue 289
```

## 4. Records (about 2 minutes)

Copy the full records, compressed, into `results/2-first-engine-test/runs/`. The layout is the same as
`eval-20/runs/` (#301): `sol62.jsonl.gz`, one `{"model", "arm", "id", "set", "record"}` per line, ordered
by design then request, plus `sol62-summary.json` and `rows.jsonl`. The step refuses if any run has no
report. Before writing, it scans the records for the values of every key, token, password or URL in the
environment and in `.env`, and for `sk-`, `Bearer` and `postgres://` patterns. On a hit it writes nothing
and names only the variable or pattern. The gzip output is byte-reproducible.

```powershell
python eval/run_289.py records
```

```powershell
git add results/2-first-engine-test/runs; git commit -m "Save the #289 run records"; git push
```

Open a PR from `eval/289-day2` that says "Part of #289".

## 5. End of the lock

The runner ends the eval-lock after the 80th run. Confirm that `status` exits 0, with `"active": false`:

```powershell
python -m app.scout.catalog_store eval-lock status
```

If it is still active (for example, `eval-lock end` failed after the last run), end it by hand with the
command above. Unpin the catalogue run only after grading and the report (#308), because the pin keeps the
snapshot past the 7-day retention.

Only after this, read the expectations and grade (#309 blind pool, with the #307 captures).
