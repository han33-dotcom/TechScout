# Mock review 1: independent grading of TechScout (EECE 503P, Application path)

Reviewer: an independent grading agent with no prior knowledge of the project. Graded only from the checkout at
commit `118ba39ccf169b65c0fd6f0c5387d17079edb461` (5 Dec 2026). No credentials were used: `TECHSCOUT_ACCOUNTING_URL`,
`TECHSCOUT_ACCOUNTING_PROJECT`, `TECHSCOUT_CATALOG_URL`, `OPENROUTER_API_KEY` and `TEST_DATABASE_URL` were unset with
`env -u` for every Python command. No model calls were made, no retailer site was opened, and the hosted page was not
signed in to (it exists at the address in `GRADING.md`). Python 3.13.7 on Windows 11 (the docs say CI uses 3.11).
I started at `README.md` and `GRADING.md` and followed `REPRODUCE.md`.

## Summary

| # | Criterion | Score | One-line reason |
| --- | --- | --- | --- |
| 1 | User and workflow | 4 | Strong documented case (H03) and catalogue-based frequency, but the headline "441 products / 293 of 441" does not match the committed output it cites (438 / 290); no direct buyer observation |
| 2 | Success and user value | 4 | Pre-registered threshold applied and reported as not met, with an accept/review rule, but only for Scout; the system now under test (Agentic engine) had its claim measure switched to "safe" after stage 1 and has no validated accept/review rule |
| 3 | Agentic design | 5 | Clear boundary, why rules fail (Rules only 0/20), simpler designs tested on the same cases, two traced decisions (H02, S18) with transcripts present |
| 4 | Baseline and test design | 5 | Several credible baselines on the same sealed cases; sealed-file hashes verified; unequal access stated and re-scored |
| 5 | Task completion | 4 | Totals, failures and paired tests reported and reproducible; independent final-state check (live check) exists only for Scout, not for the Agentic engine now on the page |
| 6 | Tools, state, and interface | 5 | Contracts documented and test-guarded; interface tests for malformed output and stale state pass (one documented command fails to import, counted under 13) |
| 7 | Traces and diagnosis | 4 | Full trace + fault location + replay works for Scout; the Agentic engine's committed transcripts omit tool calls (runner records not committed) |
| 8 | Operating constraint and cost | 4 | Measured and varied for Scout, failed attempts counted; but the report's "Agentic engine was the cheapest per safe answer" contradicts the cost file it cites |
| 9 | Failure handling | 5 | Matrix rows with expected/actual, final state and tests; harder variations with ledger final state. One row's test (F6) is timing-flaky |
| 10 | Security and human control | 5 | Threats linked to controls, attack tests with honest twins and load-bearing checks; all pass offline |
| 11 | Error analysis and regression | 5 | Every non-PASS answer classified by consequence and fault with record lines; cause tested on 72 + 16 further cases; remaining failures reported |
| 12 | Engineering quality | 5 | Clear component split, configuration, API docs, broken-contract demonstrations, CI on SQLite/Postgres/Docker |
| 13 | Reproducibility and report | 4 | `eval/reproduce.py` 10/10 at tolerance 0 and the failure case pass exactly as documented; but the documented fast subset failed 2 of 3 runs (flaky F6), a documented GRADING command errors on import, and GRADING/report claimed this mock review existed before it did |

**Raw total: 59 / 65. Agent points: 59 × 55 / 65 = 49.9 / 55.**

---

## Per criterion

### 1. User and workflow — 4

Evidence: `docs/grading/user-and-workflow.md`, `docs/grading/price-spread/20261130T105604Z-20de33.md` and `.json`,
`eval/price_spread.py`, `tests/test_price_spread.py`.

- Level 1: met. A buyer in Lebanon looking for an exact electronics variant at the lowest listed price.
- Level 3: met. Today's workflow (Google, known shops, Instagram/WhatsApp "DM for price") and H03 traced through
  ChatGPT, Claude and One Souq with same-day page checks and named money gaps.
- Level 5: partly met. A pinned catalogue snapshot (47 shops, 222,662 rows, figures match the committed `.md`) and
  five published sources. But the headline number is inconsistent with its own source: `user-and-workflow.md:82`
  says "All 441 … 66% (293/441)", median gap 23.99, gap ≥ USD 50 36%; the committed output it cites says
  `all | 438 | … 23.30 | … 35% | 290/438 (66%)` (`price-spread/20261130T105604Z-20de33.md:25`, `.json:200,213`), and the
  five category rows in `user-and-workflow.md` itself sum to 438 and 290. The 66% survives, the counts do not.
  The evidence is about listings, not buyers: no buyer interviews or observations establish who faces the problem.
- Missing for 5: regenerate or correct the "All" row (and the "441" in `GRADING.md:20,72`, `docs/report.md:20,93`);
  some direct buyer evidence.

### 2. Success and user value — 4

Evidence: `docs/grading/acceptance-threshold.md`, `acceptance/scout/eval-289/threshold-381-384/results.md`,
`tests/test_acceptance_rule.py`, `acceptance/scout/agentic-experiment/PROTOCOL.md`.

- Level 1 and 3: met. PASS / PARTIAL / FAIL / misleading per answer, consequences explained.
- Level 5: met for Scout. Thresholds T1-T4 fixed before grades were read and applied unmoved; T1 failed and is
  reported as failed. Accept/review: 6 accept, 14 review, none of the accepted wrong (verified in `results.md:23`).
- Gap: the product on the page is now the Agentic engine. Its claim measure ("safe" = PASS or PARTIAL) was chosen
  after stage 1's results (stated honestly), there is no absolute pass bar applied to it, and its accept/check
  guidance (`docs/report.md`, "When to accept and when to check") is prose, not a rule tested against grades.
  Note also that the error analysis (`docs/grading/error-analysis.md:78`) finds the one misleading H03 claim was
  actually supported by the page (a grading-dossier cut), which is worth stating next to the T1 verdict.

### 3. Agentic design — 5

Evidence: `docs/grading/agentic-design.md` (sections 1-7), `docs/grading/rules-baseline-analysis.md`,
`acceptance/scout/eval-20/results.md`, stage 2 transcripts `transcripts/codex_sol/S18-1.json` and `transcripts/agentic/S18.json` (both exist).

- Level 1/3: decisions, why rules struggle (Arabizi, variants, needs without model names), and a three-way split
  (model / code checks / people for shop admission and spend limits).
- Level 5: simpler designs on the same cases (Rules only 0/20, Pipeline 5/20 vs Loop 16/20; GPT-6.2 Sol alone 20/30
  vs 28/30), traced decisions H02 and S18, and a justified boundary move after #610.
- Minor: some GRADING links for the Agentic engine point at the whole document rather than the section.

### 4. Baseline and test design — 5

Evidence: `acceptance/scout/eval-289/competitors/run-log.md`, `acceptance/scout/agentic-experiment/stage-2/README.md`,
`run-lock.json`, sealed files, `acceptance/scout/eval-289/strict-rescore/strict-rescore.md`.

- Level 3: five baselines on the same 20 holdout requests and five arms on the same 30 sealed requests, graded blind
  in one pool; provenance per set.
- Level 5: sealed-file SHA-256 values recomputed and matching (see commands); evaluation lock and admission refusal
  of evaluation names; unequal access stated (Scout dossiers vs competitor top-pick checks, ChatGPT/Claude arms ~35 h
  earlier in #610, competitor arms on consumer plans) with a strict top-pick re-score.

### 5. Task completion — 4

Evidence: `acceptance/scout/eval-289/grades/tables.md`, `threshold-381-384/results.md`, `live-check/results.md`,
`acceptance/scout/agentic-experiment/stage-2/{RESULTS,table,strict}.md`.

- Level 3: met; totals attempted, successes and failures for both evaluations (20/arm, 30/arm), all reproducible.
- Level 5: met for Scout (live check 38/39 on fresh cases a day later; McNemar p = 5.19e-04; bootstrap +0.70,
  +0.45 to +0.90). For the Agentic engine, comparison and uncertainty are there (Holm p 0.0215 vs Sol, +10% to +47%),
  but there is no independent final-state check beyond the model graders, and no repeated runs.
- Also worth noting: the live check found 17 of 39 offers claimed "new" on pages that do not state a condition
  (`live-check/results.md:23`), counted as "not wrong" by the rule. This sits uneasily with the project's own rule
  "never claim new without evidence" and with the "38 of 39 right" headline.

### 6. Tools, state, and interface — 5

Evidence: `docs/grading/tool-contracts.md`, `tests/test_tool_contracts.py`, `tests/test_agentic_contracts.py`,
`tests/test_scout_interface.py`, `tests/test_agentic_interface.py`.

- All levels met. Contract tables are checked against the code; interface tests drive the page API with malformed
  output, stale price, quote not on a page, pick over maximum, checking buyer-visible text and saved state. A real
  bug was found this way (`c3ab449`).
- All these tests pass when run with `discover`. The exact command in `GRADING.md:57` fails with
  `ModuleNotFoundError: No module named 'test_agentic_experiment'` (see issue I2); counted under criterion 13.

### 7. Traces and diagnosis — 4

Evidence: `docs/grading/traces.md`, `eval/trace_view.py`, `eval/replay_387.py`, `tests/fixtures/replay_387/`,
`docs/grading/replay-387/`, `eval/agentic_trace.py`.

- Level 1/3: met; `trace_view.py` prints request, model notes, every tool call with outcome and timing, ledger totals
  (ran for H03 and E09). Success and failure traces for Scout (E09) and the Agentic engine (C02, S06).
- Level 5: met for Scout: USD 5.19 placeholder located from trace lines, replayed offline; my replay shows
  `recorded_verified` containing "IT Promax USD 5.19" and `verified` without it.
- Gap: the Agentic engine's committed transcripts keep the conversation and check rounds but not tool calls; the
  runner's own per-call records "were not committed" (`acceptance/scout/agentic-experiment/cost.md`, stage 1 note).
  So for the system now under test, request → tool calls → final state cannot be fully connected from records.

### 8. Operating constraint and cost — 4

Evidence: `acceptance/scout/constraint/README.md`, `records-analysis.md`, `constraint/varied/README.md`,
`acceptance/scout/agentic-experiment/cost.md`.

- Level 3/5 met for Scout: USD 0.102 vs 0.070 per PASS (verified), 60/90/120 s limits × 3 repeats with crashed and
  hung attempts counted (PASS 14/16/14; USD per PASS 0.116/0.151/0.183, verified), and a break-even explanation.
- Agentic engine: USD 0.220 per safe answer, median 48 s, p90 87 s (verified; `cost.md` rebuilds byte for byte).
- Overclaim: `docs/report.md:251` says "the Agentic engine was both the safest and the cheapest per safe answer".
  The cited `cost.md` shows stage 1 GPT-6 Luna at USD 0.16 per safe answer (list price), below the Agentic engine's
  USD 0.229 in the same stage, and stage 2 costs of the other arms are "unknown" (`cost.md:83`). The claim is
  not supported. The limiting condition was not varied for the Agentic engine.

### 9. Failure handling — 5

Evidence: `docs/failure-matrix.md` (rows F1-F12, A1-A5, harder variations), `tests/test_failure_matrix.py`,
`tests/test_agentic_failures.py`.

- All levels met: expected and actual behaviour, retries/fallback, buyer-visible text, final state (ledger, store)
  and a named test per row; two harder variations with fixture ledger/store queried; the Agentic engine's harder
  variation. `reproduce.py --failure` runs F5 end to end and passes.
- Caveat: F6's test (`tests/test_failure_matrix.py:451-465`, `test_provider_timeout_is_retried_once_then_answered_honestly`)
  failed in 2 of my 3 runs of the fast subset (third call recorded `budget_denied` instead of `timeout`), and passed
  alone. It uses 0.2 s deadlines, so it is timing-sensitive under load.

### 10. Security and human control — 5

Evidence: `docs/threat-model.md` (T1-T39, "How the tests check", residual risks), `tests/test_security_threats.py`,
`tests/test_agentic_threats.py`, `tests/test_shop_admission.py`.

- All levels met; tests pass offline (see commands). Attack tests assert on the saved record and outside state, each
  has an honest twin, and load-bearing checks show the control matters. Three gaps found and fixed on 5 Dec.
- Note: those fixes changed `experiments/agentic/verify.py` after stage 2 (see issue I5).

### 11. Error analysis and regression — 5

Evidence: `docs/grading/error-analysis.md`.

- All levels met: every non-PASS holdout answer with consequence group, fault class (agent / tool / shop data /
  request / dossier) and record lines; stock-claim cause tested on 72 development runs and a sealed set of 16;
  regression tests that fail before each fix; Agentic engine's four unsafe answers analysed.
- Several fixes are "merged, not rerun" (e.g. #524, #525), honestly labelled.

### 12. Engineering quality — 5

Evidence: `docs/architecture.md` (components, configuration, dependencies, buyer's route, broken-contract
demonstration), `docs/scout-demo-api.md`, `.github/workflows/ci.yml`, `docs/grading/engineering-bonus.md`.

- All levels met. Minor smell: some tests import sibling test modules by bare name (`tests/test_agentic_turns.py:18`,
  `tests/test_agentic_failures.py:19`), so they only load under `discover -s tests`, not `python -m unittest tests.X`.

### 13. Reproducibility and report — 4

Evidence: `REPRODUCE.md`, `eval/reproduce.py`, `tests/test_reproduce.py`, `docs/report.md`.

- Level 1/3: met; repository, setup, report, and a claims table linking version, inputs, configuration, command,
  traces and results.
- Level 5: the main test and a failure case reran and matched exactly (10/10 at tolerance 0; F5 output identical to
  `REPRODUCE.md`). I also rebuilt two tables `reproduce.py` does not check (`stage-2/strict.md`, `cost.md`): both
  match byte for byte. Sealed hashes match.
- Why not 5: following the docs as written did not go cleanly. The fast subset that `REPRODUCE.md:68` says should give
  `OK` failed in 2 of 3 runs (I1); the GRADING command for the contract and interface tests errors on import (I2);
  GRADING and the report claimed this independent rerun was already recorded when the folder did not exist (I3);
  the failure case exercises Scout, not the Agentic engine named as the system under test; and a headline number
  disagrees with its cited output (I4). The full suite itself passed: 3410 tests, OK (33 skipped).

---

## Commands run and outputs

All from the repository root, prefixed with
`env -u TECHSCOUT_ACCOUNTING_URL -u TECHSCOUT_ACCOUNTING_PROJECT -u TECHSCOUT_CATALOG_URL -u OPENROUTER_API_KEY -u TEST_DATABASE_URL`
and using `C:/Users/hasan/Projects/TechScout/.venv/Scripts/python.exe` (shown as `python`).

1. `git rev-parse HEAD` → `118ba39ccf169b65c0fd6f0c5387d17079edb461`; working tree clean; `git rev-parse v1.0-course` → "unknown revision"
   (the docs name `v1.0-course`, which I could not tie to this checkout).

2. `python eval/reproduce.py` (23.2 s, exit 0):
   ```text
   PASS 289-tables (...tables.md, ...tables.json)
   PASS 381-384-threshold (...results.md, ...results.json)
   PASS 384-live-check (...live-check/results.md)
   PASS 308-second-pass (...)
   PASS 308-strict-rescore (...)
   PASS 388-constraint (...)
   PASS 610-comparison (...)
   PASS stage-1-table (...)
   PASS stage-2-table (...)
   PASS stage-2-results (...)
   10 of 10 checks match the committed files (tolerance 0).
   ```
   Identical to `REPRODUCE.md` section 3.

3. `python eval/reproduce.py --failure` (exit 0): output identical line for line to `REPRODUCE.md` section 4, ending
   `PASS F5: no price invented, the offer dropped, the buyer told nothing was confirmed`.

4. Fast subset from `REPRODUCE.md` section 2 (`python -m unittest tests.test_reproduce tests.test_failure_matrix … tests.test_trace_view`), three runs:
   - Run 1: `Ran 212 tests in 54.153s` — `FAILED (failures=1)`
   - Run 2: `Ran 212 tests in 57.193s` — `FAILED (failures=1)`
   - Run 3: `Ran 212 tests in 56.235s` — `OK`
   Failure in runs 1 and 2:
   ```text
   FAIL: test_provider_timeout_is_retried_once_then_answered_honestly (tests.test_failure_matrix.ModelFailureRows...)
     File "tests\test_failure_matrix.py", line 462
       self.assertEqual([c['status'] for c in result.model_calls], ['timeout'] * len(result.model_calls))
   AssertionError: Lists differ: ['timeout', 'timeout', 'budget_denied'] != ['timeout', 'timeout', 'timeout']
   ```
   The same test alone: `Ran 1 test … OK` twice; `python -m unittest tests.test_failure_matrix`: `Ran 23 tests … OK`.
   Time is 54-57 s, not the "about 45 s" (`REPRODUCE.md:61`) or "47-second" (`GRADING.md:52`) stated.

5. GRADING command for tool contracts and interface (`GRADING.md:57`):
   `python -m unittest tests.test_tool_contracts tests.test_scout_interface tests.test_agentic_contracts tests.test_agentic_interface -v`
   ```text
   ERROR: test_agentic_interface (unittest.loader._FailedTest.test_agentic_interface)
   ModuleNotFoundError: No module named 'test_agentic_experiment'   (tests/test_agentic_turns.py:18)
   Ran 27 tests … FAILED (errors=1)
   ```
   With discover they pass: `python -m unittest discover -s tests -p test_agentic_interface.py` → `Ran 10 tests OK`;
   `-p test_agentic_failures.py` → `Ran 13 tests OK`; `-p test_agentic_turns.py` → `Ran 8 tests OK`.

6. Other evidence tests: `python -m unittest tests.test_tool_contracts tests.test_scout_interface tests.test_agentic_contracts
   tests.test_agentic_threats tests.test_security_threats tests.test_shop_admission tests.test_price_spread
   tests.test_acceptance_rule tests.test_agentic_strict_table tests.test_agentic_cost tests.test_agentic_trace`
   (plus the three bare-import modules, which errored) → 200 tests run, the only problems the 3 import errors above.

7. `python eval/trace_view.py acceptance/scout/eval-289/runs/sol62.jsonl.gz A H03` → exit 0; prints the request,
   per-turn model calls with tokens and USD, every tool call and outcome. `… eval-20/runs/sol62.jsonl.gz B E09` →
   totals `3 model calls … ledger: settled USD 0.0156270 … 16 tool calls, 112 retailer requests`.

8. `python eval/replay_387.py run tests/fixtures/replay_387/sol62-B-E09.json --code .` → exit 0;
   `"verified": ["Martix Stores USD 1200.00"]`, `"recorded_verified": ["IT Promax USD 5.19", "Martix Stores USD 1200.00"]`.

9. Tables not covered by `reproduce.py`, rebuilt into the scratchpad and compared with LF line endings:
   `python -m eval.agentic_strict_table acceptance/scout/agentic-experiment/stage-2 --out <dir>/strict.md` → identical;
   `python -m eval.agentic_cost --out <dir>/cost.md` → identical.

10. Sealed-file hashes (`git show HEAD:<file> | sha256sum`):
    `comparison-610.json` → `bbec3d8b…2642`; `stage-1/sealed-items.json` → `7976b4ce…c730`;
    `stage-2/sealed-items.json` → `7098e320…c62c`. All three match `REPRODUCE.md` section 5.

11. Relative-link check over README, GRADING, REPRODUCE, report and the main grading docs: the only missing target is
    `docs/grading/mock-review/` (`GRADING.md:170`, `docs/report.md:332`), which did not exist before this review.

12. Full suite, `python -m unittest discover -s tests` (run once, alone): `Ran 3410 tests in 861.878s` — `OK (skipped=33)`, exit 0. This matches "about 3,300 tests" and is a little over the "about 12 minutes" (14.4 min). F6 passed in this run.

---

## Claim spot-checks

| # | Claim (where) | Checked against | Verdict |
| --- | --- | --- | --- |
| 1 | "10 of 10 headline tables match at tolerance 0" (`GRADING.md:170`, `REPRODUCE.md`) | `eval/reproduce.py` run | **True** |
| 2 | Holdout: Scout Loop 17/20, Orchestrator 15, best baseline 3, McNemar p = 0.0005, +0.70 (+0.45 to +0.90) (`README.md`, report §5) | `eval-289/grades/tables.md`, `threshold-381-384/results.md:84` | **True** (p = 5.19e-04) |
| 3 | Stage 2 safe 28/20/17/17/9/5; Holm p 0.0215 vs Sol, +10% to +47%; strict PASS 15/7/5/7/1/3; strict test holds only vs Fable and Volt (report summary, §5) | `stage-2/table.md`, `RESULTS.md`, `strict.md` (rebuilt) | **True** |
| 4 | "1 item carried a wrong claim, against 1 to 20 for the other arms" (report §2) | `RESULTS.md` "Items with a wrong claim" 1/20/8/13/13/1 | **True** |
| 5 | Live check 38 of 39, 97% (87-100%), one USD 0.01 error (README, report) | `live-check/results.md:14,20` | **True**, but 17 of 39 had an unconfirmable "new" (line 23), not mentioned in the headline |
| 6 | "441 products in two or more shops … 66%", "293/441" (`GRADING.md:20,72`, report:20,93, `user-and-workflow.md:82`) | `price-spread/…md:25`, `.json:200,213` | **False as stated**: file says 438 and 290/438; the doc's own category rows sum to 438. 66% holds |
| 7 | Accept/review: 6 accept, 14 review, none wrong (`GRADING.md` criterion 2) | `threshold-381-384/results.md:23` | **True** |
| 8 | Scout Loop USD 0.102 per PASS (33 PASS); varied limits PASS 14/16/14, USD 0.116/0.151/0.183 (report §8) | `constraint/README.md:41-42`, `constraint/varied/README.md:45-47` | **True** |
| 9 | Agentic engine USD 0.220 per safe answer, median 48 s, p90 87 s (report §8) | `cost.md` (rebuilt) | **True** |
| 10 | "the Agentic engine was both the safest and the cheapest per safe answer" (`docs/report.md:251`) | `cost.md` stage 1 list prices (Luna USD 0.16, Terra 0.26 vs engine 0.229); stage 2 other arms unknown | **Not supported / contradicted** |
| 11 | Fast subset: "Expect `Ran 212 tests` and `OK`", "about 45 s" (`REPRODUCE.md:61,68`) | three runs | **Partly**: 212 tests, but FAILED in 2 of 3 runs; 54-57 s |
| 12 | Sealed SHA-256 values (`REPRODUCE.md` §5) | recomputed | **True** |
| 13 | "A reviewer with no project context and no keys reran both: docs/grading/mock-review/" (`GRADING.md:170`, `docs/report.md:331-332`) | folder absent at checkout | **False at time of checkout** (this file is the first content) |
| 14 | Stage 2 "experiment's code is unchanged since `c900517`" (`stage-2/README.md:6`) vs the page running the engine at HEAD | `git diff --stat c900517 HEAD -- experiments/agentic` (≈94 lines, incl. `verify.py`, commits `c3ab449`, `8c5e4bd`) | **True for the run, stale for HEAD**: the engine on the page is not the evaluated code |
| 15 | Stage 2 sealed items "stay in `Documents/techscout-sealed/agentic-2/`" (`stage-2/RESULTS.md:65`) | `stage-2/sealed-items.json` is committed | **Stale** |
| 16 | Transcripts cited for S18 exist (report §3) | `transcripts/codex_sol/S18-1.json`, `transcripts/agentic/S18.json` | **True** |

---

## Issues

| ID | Severity | File and line | Issue |
| --- | --- | --- | --- |
| I1 | High (reproducibility) | `tests/test_failure_matrix.py:451-465`; `REPRODUCE.md:68` | F6 test is timing-flaky (0.2 s deadlines). The documented fast subset failed 2 of 3 runs, contrary to "Expect … OK". A grader's first test run may show a red Failure Matrix row |
| I2 | Medium | `GRADING.md:57`; `tests/test_agentic_turns.py:18`, `tests/test_agentic_failures.py:19-21` | Documented command errors on import because tests import siblings by bare name; only `discover -s tests` works |
| I3 | Medium (trust) | `GRADING.md:170`; `docs/report.md:331-332` | Claimed an independent rerun was recorded in `docs/grading/mock-review/` when the folder did not exist |
| I4 | Medium | `docs/grading/user-and-workflow.md:82`; `GRADING.md:20,72`; `docs/report.md:20,93` | "441 / 293 of 441 / 23.99 / 36%" disagree with the cited output (438 / 290 / 23.30 / 35%) and with the doc's own category rows |
| I5 | Medium (trust) | `GRADING.md:13` ("System under test"); `acceptance/scout/agentic-experiment/stage-2/README.md:6` | The page runs the Agentic engine at HEAD, whose checker (`experiments/agentic/verify.py`, `agent.py`) changed after stage 2 (`c3ab449`, `8c5e4bd`). Disclosed piecemeal in report §6 and §10, but the headline presents stage 2 as the result of the system under test without a re-run or a clear "evaluated at c900517" note (README does this for Scout, not for the engine) |
| I6 | Medium | `docs/report.md:251` | "both the safest and the cheapest per safe answer" contradicted by `cost.md` (stage 1 Luna USD 0.16 < 0.229; stage 2 other arms unknown) |
| I7 | Low-Medium | `acceptance/scout/eval-289/live-check/results.md:23`; README/report live-check line | 17 of 39 sampled offers claimed "new" without page support; the "38 of 39 right" headline omits this, and it conflicts with the project's own evidence rule |
| I8 | Low | `REPRODUCE.md` section 4 (line 116); `eval/reproduce.py --failure` | The rerunnable failure case covers Scout (F5), not the Agentic engine named as the system under test; no Agentic-engine row is in the `--failure` path |
| I9 | Low | `acceptance/scout/agentic-experiment/stage-2/RESULTS.md:65` | Stale: says sealed items stay in a private folder; they are committed |
| I10 | Low | `REPRODUCE.md:61`; `GRADING.md:52` | "about 45 s" / "47-second" vs 54-57 s measured; harmless but inconsistent between the two docs |
| I11 | Low-Medium | `GRADING.md:11,36`; `REPRODUCE.md` "Version" | The submission tag `v1.0-course` does not exist in this checkout (`git rev-parse v1.0-course` → unknown revision), so a grader cannot confirm the graded commit equals the tag the docs name |
| I12 | Low | `GRADING.md:12` ("Try it" row) | Hosted-page passcode committed in the repository; mitigated by spend caps, but worth noting for a public repo |
| I13 | Low | `docs/grading/acceptance-threshold.md` vs `docs/grading/error-analysis.md:78` | T1's only misleading answer (H03) is later shown to be a grading-dossier artifact (claim supported by the page); the verdict pages do not cross-reference this |

---

## Professor-review risks (35 points: usefulness, technical depth, decisions, trust in evidence)

- **Evaluated system ≠ deployed system.** The professor will likely test the hosted page with a fresh case. The page
  runs the Agentic engine at HEAD, with checker changes made on 5 Dec after stage 2 and an engine switch decided the
  same day. Expect "what exactly did you evaluate, and is that what I'm using?" Have the commit pair and the diff
  ready.
- **Measure switch.** "Safe" (PASS or PARTIAL) replaced strict PASS after stage 1. The docs are honest that on strict
  PASS the engine is not shown better than the same model alone (Holm p 0.11). A professor challenging the assumption
  will press on whether "PARTIAL" answers are really useful to a buyer.
- **No identity check in code for the Agentic engine.** The earlier design's core claim ("code decides what is true")
  is weakened: the variant match is the model's judgement. A fresh case with a near-variant (e.g. 128 vs 256 GB, FE vs
  non-FE) is an obvious test.
- **"New" claims.** 17 of 39 live-checked offers said "new" without page evidence; the Agentic engine's unsafe answers
  were all about condition. A fresh case on an open-box listing is a likely probe.
- **Model graders.** All verdicts rest on model graders; the one human check was by a team member (Hasan).
- **Small samples, one day.** 20 and 30 items, no repeat runs for the Agentic engine; Wilson ranges are wide.
- **Small inconsistencies** (441 vs 438, "cheapest per safe answer", a self-referential mock-review link) cost trust
  out of proportion to their size when a professor spot-checks a number.
- Strengths a professor will credit: failures reported prominently (T1 missed, #610 not better), pre-registration
  with dated amendments, sealed hashes that verify, deterministic table rebuilds, and a design history that explains
  each pivot.

---

## Totals

| Criterion | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Score | 4 | 4 | 5 | 5 | 4 | 5 | 4 | 4 | 5 | 5 | 5 | 5 | 4 |

**Raw total 59 / 65 → 59 × 55 / 65 = 49.9 / 55 agent points.**
