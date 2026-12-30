> **Evidence index:** Blind grades of the holdout evaluation (#460) · status: **headline** · [all evaluations](../../../README.md) · names: [glossary](../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Blind grading of the #289 evaluation pool (#308, first step)

All arms on the same 40 requests (eval-20 E01-E20, holdout-20 H01-H20), graded blind in **one
shuffled pool** by [eval/grade_blind.py](../../../../eval/grade_blind.py) (#309) against
[rubric v2](../../../grading-guides/rubric-v2.md). Graded on 30 Nov 2026, 18:38-19:05 UTC. The #308 report and the
design recommendation are not part of this folder.

**Per-arm results with Wilson 95% intervals: [tables.md](tables.md).** holdout-20 is the headline. eval-20
is **contaminated**: it was used in #272 and during development.

## Pool (278 answers)

| Arm | Source | Answers |
|---|---|---:|
| TechScout A (Sol 6.2, tool loop) | [../runs/sol62.jsonl.gz](../runs/) | 40 |
| TechScout C (Sol 6.2, team) | same | 40 |
| Claude web search, ChatGPT search, One Souq search | [../competitors/](../answers-of-others/) (#307, PR #458) | 3 x 40 |
| One Souq Ask AI | same | 38 |
| Rules-only baseline | [../rules-baseline/](../answers-without-ai/) (#383, PR #426) | 40 |

One Souq Ask AI has **no capture for H19 and H20**: the site showed its daily AI usage limit, which
was not worked around ([run log](../answers-of-others/run-log.md)). They are reported as not captured and are
left out of that arm's denominator. They are never counted as failures. The #382 manual-search
baseline was dropped and is not in the pool.

## Settings (pre-registered in #309 and #381)

- g1 `google/gemini-4-carbon` (Google AI Studio) and g2 `x-ai/grok-4.7` (xAI) grade every dossier.
  The tie-break grader `qwen/qwen4-max` (Alibaba) grades any dossier on which g1 and g2 disagree about
  the verdict, misleading, useful answer or correct refusal, or where one of them returned no grade.
  Its grade stands. All three run at effort `low`, with a 30 s timeout. No OpenAI or Anthropic model
  is used, because both families are under test.
- Rubric v2 at sha256 `a816623d566e…` (see `grades.json` `meta.rubric_sha256`), unchanged since #309.
- Cases (entry type, pass rule, opt-in) come from `eval-20-expectations.json`, `holdout-10-expectations.json`
  and `holdout-10b-expectations.json`. They were read only for this run, after all scored runs and
  captures had finished.
- The seed was drawn at random before the run and passed with `--seed`, so that an interrupted run
  could resume from the cache. No grader sees it. It is in `sealed.json` and `summary.md`.

Command, from the repository root:

```
python eval/grade_blind.py grade --runs results/2-first-engine-test/data/runs/sol62.jsonl.gz \
  --captures results/2-first-engine-test/data/answers-of-others/[EH][0-9][0-9]-*.json \
             results/2-first-engine-test/data/answers-without-ai/[EH][0-9][0-9]-rules-baseline.json \
  --requests results/questions/eval-20.json results/questions/holdout-10.json results/questions/holdout-10b.json \
  --expectations results/questions/eval-20-expectations.json results/questions/holdout-10-expectations.json results/questions/holdout-10b-expectations.json \
  --out results/2-first-engine-test/data/grades --name eval289 --max-usd 15 --seed <seed> --workers 6
python eval/tables_289.py results/2-first-engine-test/data/grades/grades.json --out results/2-first-engine-test/data/grades
```

The only code change was to add `rules-baseline` to the capture systems the #309 validator accepts
(`eval/competitors/capture.py`). Before that, `grade_blind.py` refused the #383 captures. The run-sheet
arm rotation is unchanged.

## Grader agreement (g1 vs g2 before the tie-break, 277 answers graded by both)

| Measure | Agreement | Cohen's kappa |
|---|---:|---:|
| Verdict | 85.9 % | 0.704 |
| Misleading | 90.3 % | 0.791 |
| Useful answer | 93.9 % | 0.847 |
| Correct refusal | 96.0 % | 0.792 |

Each kappa is above the 0.6 bar from #309, so the rubric was not changed. 59 of 278 answers went to the
tie-break grader. One of them (TechScout H01) went there because g2 timed out on every attempt.
Every answer has a final grade, and none exceeded the 120 s limit.

## A versus C and the grader-agreement margin

| Set | A PASS | C PASS | Difference | Pool margin (verdict disagreement x 20) | g1/g2 verdict disagreements on A, C | Within margin |
|---|---:|---:|---:|---:|---|---|
| holdout-20 | 17 | 15 | 2 | 2.8 | 5 of 19, 3 of 20 | **yes**, on both readings |
| eval-20 (contaminated) | 19 | 15 | 4 | 2.8 | 8 of 20, 2 of 20 | no on the pool margin, yes on A's own disagreements |

"Margin" had no written definition in #289 or #308. Two readings are used here, and both are stated:
(1 - pool verdict agreement) x 20 answers, and the number of answers in that design and set on
which the two graders disagreed about the verdict. On holdout-20, A and C are within the margin on
both readings, so **#308's conditional second pass applies**. It has not been run.

## Cost

| Item | USD |
|---|---:|
| Pre-run estimate (`grade_blind.py estimate`) | 13.02 |
| Pre-run estimate from #309's measured rate (USD 4.34 for 120 answers) | about 10.1 |
| Settled in the shared ledger (614 completed calls) | **7.41** |
| Uncertain: reservations kept for 29 timed-out calls | 3.57 |
| Upper bound from OpenRouter: the key's usage for 30 Nov (UTC) minus the #289 runs (14.80 - 5.61) | 9.19 |

The real cost is between USD 7.41 and USD 9.19. The upper bound also includes anything else billed
to the key that day. Every call was reserved and settled in the shared ledger as its own buyer job
(`grade309-eval289-<grader>-…`).

## Limitations

- **Evidence differs by arm.** TechScout dossiers hold the shop pages the run opened. Competitor
  dossiers hold only the same-day fact checks, which #307 made for the top pick. A competitor's other
  offers therefore have no evidence, and the graders often call their prices or stock unsupported,
  which counts as misleading.
- **The rules-only dossiers have no evidence at all.** The #383 captures have empty `fact_checks`,
  and the catalogue rows behind them are not in the dossier. So every price or stock claim from that
  arm reads as unsupported, and its misleading count (16 of 20 on each set) is inflated by the dossier
  format. Its verdicts are mostly FAIL for substantive reasons too: for example, a USD 0.33 stationery
  notebook for a USD 1,500 laptop request (H04), a used iPhone without opt-in (H02), and English
  "No offer" replies to Arabizi requests. Treat its misleading count as an upper bound.
- **Page text was cut at 400 characters.** These dossiers showed only the opening of each page
  description and no SKU. Across this grading and the [second pass](../extra-checks/second-run/), four holdout
  answers were flagged misleading for claims that the run's own page supported further down. This worked against TechScout. The grades stand as scored. Later grading shows
  the passages a claim rests on and the SKU ([#478](https://github.com/han33-dotcom/TechScout/issues/478)).
- **Single pass.** Each answer was graded once by each grader. The #272 re-grade (#309) measured how
  much the blind grade moves against human grades (verdict kappa 0.546).
- **Ask AI denominators** are 18 on holdout-20 and 20 on eval-20.

## Files

- `grades.json`: metadata, agreement, the per-arm summary, and per answer the final grade, how it was
  decided, and the g1, g2 and tie-break grades with their notes.
- `summary.md`: the `grade_blind.py` summary over both sets together (all v2 measures, tie-breaks).
- `tables.md`, `tables.json`: per arm, holdout-20 and eval-20 separately, with Wilson 95% intervals and
  the A-versus-C margin check (`eval/tables_289.py`).
- `sealed.json`: the seed, the grading order and the key from dossier id to arm and request.
- `dossiers/`: exactly what the graders read.
- `cache.jsonl`, `calls.jsonl`: every grade returned, and the status, cost and time of every call.
