# #388 (criterion 8): cost, latency and usage per successful task

Part 1 is the analysis of the committed records. It is in this folder. Part 2 is the varied-condition runs on
the development requests. It is planned below and is waiting for approval. No new runs have been made.

| File | Contents |
|---|---|
| [`records-analysis.md`](records-analysis.md) | All tables: the headline, marginal cost, limit exposure, run-to-run spread, all groups, sources and inference config |
| [`records-analysis.json`](records-analysis.json) | The same data, plus the input SHA-256s and lock metadata |
| [`records-runs.jsonl`](records-runs.jsonl) | One line per run (240 runs): latency, calls, tokens, retailer requests, page opens and errors, settled and uncertain USD, verdict |

The script is [`eval/constraint_388.py`](../../../eval/constraint_388.py) and its tests are
`tests/test_constraint_388.py`. It reads only committed files and makes no network or model call:

```powershell
python eval/constraint_388.py --out acceptance/scout/constraint
```

## Stated conditions

- **#289 pass 1** (30 Nov, 14:00-15:22 UTC) and **#308 pass 2** (30 Nov, 21:20-22:00 UTC). Both used locked
  commit `6a14f7c` and prompts scout-4, scout-pipeline-4 and scout-terms-1. The model was Sol 6.2
  (`openai/gpt-6.2-sol` via OpenAI) at effort medium, with fallback disabled. Rates were USD 2 per M input
  tokens, 0.10 cached and 10 output. Search was catalogue-first on pinned catalogue
  `20261130T105604Z-20de33`, with live search only for shops without a fresh snapshot. The run limits were 7
  turns, research until 62 s, final call by 92 s and 25 s per call. Each run had one shared-ledger buyer job
  with a 120 s window and a USD 1 cap. Grading was blind, with rubric v2 (#460).
- **#272** (28-29 Nov). It used commit `1ca209d` and an earlier rubric, with a grader agent. Search was live
  at every shop. It ran on eval-20 only, with designs A, B and C on Sol 6.2 and Sonnet 5.5. It is context
  for the rate-limit constraint before catalogue-first search. It is not comparable PASS-for-PASS.
- eval-20 was contaminated by the time of #289, so the headline uses **holdout-20** only.
- **USD per PASS** is the settled spend of every run in the group divided by its PASS count. FAIL, PARTIAL,
  timed-out and fallback runs are all included. Uncertain spend is shown on its own and added only in the
  "upper" figure. A group with no PASS shows n/a, never 0.

## Findings

1. **Cost per success.** Holdout-20 has 40 runs per design over both passes. **A cost USD 0.102 per PASS
   (33 PASS, USD 3.36 settled). C cost USD 0.070 per PASS (29 PASS, USD 2.02).** Uncertain spend was 0 in
   every #289 and #308 run, and no model call failed. Spend on runs that did not pass was USD 0.62 for A
   and USD 0.59 for C, and it is included in these figures.
2. **The price of A's extra quality.** Choosing A over C bought 4 more PASSes for USD 1.34, which is
   **USD 0.33 per extra PASS**: 0.330 in pass 1 and 0.340 in pass 2. A buyer request is worth more than
   that, so A stays the recommendation. If a correct answer is worth less than about USD 0.33, or the
   operator pays per request, C is cheaper per success.
3. **Per-run spend cap.** C never spent more than USD 0.072 on a run. A had a median of USD 0.079, a p90 of
   0.159 and a maximum of 0.217. **With a hard cap of USD 0.08 per request, A would have gone over it in
   20 of 40 runs, 16 of them PASSes. C would not have gone over it once.** So under a cap near C's maximum
   the recommendation flips to C, unless A can still pass when it is stopped at the cap. Part 2 could
   measure that.
4. **Latency.** No run came near the 120 s ledger window (maximum 64.9 s). A was faster in the median
   (40.8 s against 48.2 s), but it has a longer tail: 3 A runs and 1 C run took more than 55 s, and all of
   them passed. The binding time limit is the agent's internal research and final-call schedule (62 s and
   92 s), not the 120 s window. Whether a 60 s limit would cost A passes is the question for part 2.
5. **Rate limits.** In #272, with live search at every shop, the shops refused 18-41% of page opens with
   `RATE_LIMITED`. With catalogue-first search in #289, 18% of A's opens were refused in the afternoon pass
   (13 of 74, 12 of them on the `read` tool) and 4% of C's (9 of 203). In the night pass (#308) none were.
   The PASS counts of the two passes are within one of each other, so at the current workload, rate limits
   did not change the recommendation. They did in #272, where 18 PARTIAL and FAIL results were "found, not
   opened".
6. **Usage.** A makes about 3 model calls a run, with about 36 k tokens (large context), and about 25
   retailer requests. C makes about 7 smaller calls, with about 14 k tokens, and about 17 retailer requests,
   but it opens about 5 times as many pages (405 against 150 over 40 runs).

## Run-to-run spread for #394

The two holdout passes used the same code, model route and snapshot. Live pages were read about 6.5 h apart.
Each answer was graded once per grader, so the scout's own variation and grader noise are mixed together.

| | A | C |
|---|---|---|
| PASS, pass 1 / pass 2 | 17 / 16 | 15 / 14 |
| Verdicts changed (of 20) | 4 | 4 |
| PASS flipped | 3 | 1 |
| Settled spend, difference | USD 0.041 (2.5%) | USD 0.021 (2.1%) |
| Median s | 41.4 / 39.9 | 48.5 / 48.0 |
| p90 s | 53.1 / 51.3 | 54.2 / 54.6 |
| Per-request abs. difference, s (median / max) | 2.6 / 17.5 | 3.5 / 10.9 |
| Per-request abs. difference, USD (median / max) | 0.0073 / 0.0846 | 0.0013 / 0.0257 |

The spread is based on one pair of passes. Proposed tolerance for #394, for a reproduction on the same 20
requests: PASS within ±2 of 20, total spend within ±10%, and median latency within ±5 s. These are about twice
the observed differences. #394 decides the final tolerance. Part 2's three repeats per level give a second
estimate on the development requests.

## Part 2 plan: varied condition (awaiting approval, no runs made)

- **Condition varied:** the agent's run time limit, at **60, 90 and 120 s**. 120 s is the current setting.
  The research and final-call cut-offs scale with it in the current proportions: research until 0.52 x T and
  final call by 0.77 x T, which gives 31 and 46 s at 60 s, 46.5 and 69 s at 90 s, and 62 and 92 s at
  120 s. A 240 s level would need a wider buyer ledger window, which is a change to shared infrastructure.
  Without that change, A almost never runs past 65 s, so the window would not bind. It is therefore left
  out, and the varied range covers where the limit actually binds.
- **Design:** A, which was chosen in #308. C at the same levels is optional if the budget allows (see cost).
- **Requests:** the 8 development requests (D01-D08) only. Never eval-20 or holdout-20.
- **Repeats:** 3 runs per level: 8 requests x 3 levels x 3 repeats = **72 runs for A**. The level order is
  rotated per request.
- **Setup:** the current main commit, Sol 6.2 at medium, catalogue-first search on the newest published
  catalogue, which is pinned for all runs. A small runner, `eval/constraint_388_runs.py`, passes `RunConfig`
  per level. It changes no scout code, prompts or shop directory. Grading uses `eval/grade_blind.py` with
  the #460 settings. Development requests have no locked expectations, so the PASS rule is written down and
  committed before the runs.
- **Cost estimate:** A costs about USD 0.084 a run at 120 s, and less at shorter limits. 72 runs come to
  **about USD 5-6**. Blind grading costs about USD 0.04 per answer (from #460), so about USD 3. **The A-only
  total is about USD 8-9.** Adding C (72 runs at about USD 0.05, plus grading) adds about USD 6-7.
- **Ledger budget stated beforehand:** **USD 10 for the A runs and their grading.** The runner stops when
  the shared ledger has used USD 9 for #388. Adding C would need a further USD 7, approved separately.
- **Time:** about 75 minutes of runs (about 45 s a run plus a 10 s gap), plus about 30 minutes of grading.
- **Outputs:** `acceptance/scout/constraint/varied/`, with the run reports, grades, per-level tables (PASS,
  USD per PASS, median and p90 latency, rate-limited opens, spread over the 3 repeats) and a
  "where the recommendation changes" table.
