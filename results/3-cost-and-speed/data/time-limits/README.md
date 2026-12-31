> **Evidence index:** Scout Loop at run time limits of 60, 90 and 120 s (#388, development requests) · status: **supporting** · [all evaluations](../../../README.md) · names: [glossary](../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# #388 part 2: design A at run time limits of 60, 90 and 120 s

**Tables, plot and spread: [varied.md](varied.md)** (`varied.json` holds the same data, and
`varied-runs.jsonl` has one line per run).

| File | Contents |
|---|---|
| `reports/T<limit>/<id>-r<repeat>.json` | The 72 full run reports |
| `rows.jsonl` | The runner's row per attempt, in order, including the crashed one |
| `hangs.log` | The hung run, the stop at the spend cap and the budget raise |
| `catalogue.json` | The pinned catalogue run |
| `grades/` | Blind grades (`grades.json`, `summary.md`), dossiers, grader calls and the sealed seed |

## Conditions

- **Code:** main at `931e55e`, which is after #485 and #486, the version that gets deployed. The runner is
  [`eval/constraint_388_runs.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/eval/constraint_388_runs.py). No scout code, prompt or shop was
  changed.
- **Model:** Sol 6.2 (`openai/gpt-6.2-sol` via OpenAI) at effort medium, with fallback disabled. The
  inference config was `var/inference-sol62.json` (SHA-256 `e4cfd871…ba4e37`), the same rates and route as
  #289.
- **Catalogue:** pinned run `20261130T105604Z-20de33`, the same snapshot as #289 and #308, searched
  catalogue-first.
- **Requests:** the 8 development requests D01-D08 only. eval-20 and holdout-20 were not used.
- **Varied condition:** the agent's run time limit T. Research and final-call cut-offs scale from the
  shipped 120 s schedule: 31 and 46 s at 60 s, 46.5 and 69 s at 90 s, and 62 and 92 s at 120 s.
  Everything else was unchanged: 7 turns, 25 s per model call, and one ledger buyer job with a 120 s
  window and a USD 1 cap.
- **Order:** 3 repeats, 8 requests x 3 limits per repeat, with the limit order rotated per request and
  repeat. Repeat 1 and most of repeat 2 ran from 23:47 to 00:46 UTC on 30 Nov to 1 Dec. The rest ran from
  07:58 to 08:26 UTC on 1 Dec, after the budget raise. The time of day therefore differs between repeats,
  but each repeat covers all three limits.
- **Grading:** blind, with [`eval/grade_blind.py`](../../../../eval/grade_blind.py) and the #460
  settings: rubric v2, graders `google/gemini-4-carbon` and `x-ai/grok-4.7`, and the
  `qwen/qwen4-max` tie-break. The case rules are
  [`development-expectations.json`](../../../questions/development-expectations.json), written before the
  first run.

## Results (24 runs per limit)

| Limit | PASS (95% CI) | Median / p90 s | USD per run | **USD per PASS** (upper with uncertain) | PASS per repeat |
|---|---|---|---:|---:|---|
| 60 s | 14 (0.39-0.76) | 45.6 / 54.3 | 0.068 | **0.116** (0.178) | 7 / 4 / 3 |
| 90 s | 16 (0.47-0.82) | 49.0 / 85.5 | 0.101 | **0.151** (0.224) | 5 / 5 / 6 |
| 120 s | 14 (0.39-0.76) | 54.5 / 88.5 | 0.107 | **0.183** (0.328) | 5 / 5 / 4 |

1. **Shortening the limit did not cost PASSes on average.** 60 s had 14 PASSes, the same as 120 s, and 90 s
   had 16. All three intervals overlap widely, so no limit is better than another at this sample size.
2. **Cost falls with the limit.** At 60 s a run costs 37% less than at 120 s (USD 0.068 against 0.107), and
   a PASS costs USD 0.116 against 0.183. The longer limits mostly buy extra turns: 4.2 model calls a run at
   120 s against 3.1 at 60 s, and 48 k tokens against 31 k.
3. **Reliability changes with the limit.** At 60 s the PASS count varied from 7 to 3 across the repeats,
   and 5 of 8 requests changed between PASS and not-PASS. At 120 s the range was 5 to 4, and only 2
   requests changed. Three 60 s runs ended in a fallback answer ("the model did not finish") because the
   final call no longer fitted.
4. **The 25 s model-call limit binds more than the run limit does.** 11 of 72 runs had a model call that
   timed out at 25 s (14 such calls in all). Each one books USD 0.29 as uncertain and adds about 25 s. Those calls produce the
   long tail at 90 and 120 s (p90 of 85-89 s, against a median of 49-55 s) and most of the uncertain spend.
   No run went over its own limit. The longest took 111 s, within the 120 s ledger window.
5. **Where the recommendation changes.** Within design A, a 60 s limit is the cheaper setting with no
   measured loss in PASS rate, but its answers are less consistent from run to run. If cost per success
   matters most, use 60 s. If the same request should get the same verdict each time, keep 90-120 s. Part 1
   (holdout-20) found that a per-run cap near USD 0.08 favours C over A. At 60 s, A's median run cost is
   USD 0.066, and 7 of 24 runs went over USD 0.08 (against 17 of 24 at 120 s). So a 60 s A fits under such
   a cap in most runs, and a 120 s A does not. C was not run on the development requests, so
   A at 60 s is not compared directly with C.

## Spend, including failed attempts

| Item | Settled USD | Uncertain USD |
|---|---:|---:|
| 72 reported runs | 6.614 | 4.060 |
| Crashed attempt (D05, 60 s, repeat 2, ledger connection lost at 00:35; no report, repeated) | 0.058 | 0.290 |
| Hung attempt (D07, 90 s, repeat 1, about 13 min on ledger connections; killed, no report, repeated) | 0 | 0 |
| Blind grading: first attempt, stopped at its USD 3.3 cap after 28 of 72 decisions | 2.344 | 0.512 |
| Blind grading: resumed with the same seed (cached grades reused) | 1.379 | 0.359 |
| **Total** | **10.394** | **5.221** |

The total is USD 15.62 counting every uncertain reservation as spent. Hasan raised the budget from USD 10 to
14 to run the third repeat, and to about 16.5 to finish grading after the USD 14 cap stopped it. In 4 runs
the ledger keeps USD 0.29 uncertain for a call whose cost the run report has as settled. The shared ledger
therefore books about USD 0.9 more uncertain spend than this table shows.

The USD per PASS figures in the results above count the 72 reported runs. The crashed attempt adds USD 0.35
at the 60 s level: 0.120 settled per PASS, and 0.203 counting uncertain spend.

## Limitations

- **Grader agreement was low:** 58% on the verdict (κ 0.33) and 83% on misleading (κ 0.36), against 84-86%
  on holdout-20 in #460 and #308. 30 of 72 verdicts came from the tie-break. The disagreements are spread
  across all 8 requests. The development pass rules were written for this run and have not been calibrated
  the way the holdout rules were. PASS differences of 2 between limits are well inside this noise.
- Each limit has 8 requests x 3 repeats. The spread covers model sampling, live pages, time of day and
  grader noise together.
- Development requests are not the evaluation set, and they mention delivery towns, which are out of scope
  and not required by the rules.
