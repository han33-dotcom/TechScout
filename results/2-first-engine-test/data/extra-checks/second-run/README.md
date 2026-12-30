> **Evidence index:** Second pass on holdout-20, a repeat for consistency (#471) · status: **supporting** · [all evaluations](../../../../README.md) · names: [glossary](../../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# #308 conditional second pass: A and C once more on holdout-20

**This is a repeat run that measures consistency. It is not a fresh blind test.** The code, prompts,
shop directory, model route and catalogue snapshot are those of the #289 lock. Live shop pages were
read again about 6.5 hours after the scored run, so live prices and stock may have moved. The
holdout requests and their expectations were already known when this pass ran, because they had
been graded in #460. Nothing was tuned between the passes.

Why it was run: in the #460 blind grading on holdout-20, A passed 17/20 and C 15/20. That gap of 2 is
inside the grader-agreement margin of 2.8, so #308's pre-planned second pass applied. Hasan approved
it on 30 Nov. The #308 report itself is not part of this folder.

**Per-pass and combined tables, per-request agreement, the paired test, and cost and latency:
[tables.md](tables.md)** (`tables.json` holds the same data).

## Result

| | A PASS | C PASS | A - C |
|---|---:|---:|---:|
| Pass 1 (#289, scored) | 17/20 | 15/20 | +2 |
| Pass 2 (repeat) | 16/20 | 14/20 | +2 |
| Both passes (40 runs each) | 33/40 (0.68-0.91) | 29/40 (0.57-0.84) | +4 |

**A's lead held in direction and size: A was 2 PASSes ahead in each pass. It is not statistically
significant.** Over the 40 paired request-runs, A alone passed 10 and C alone passed 6 (exact McNemar
p = 0.45). Pass 2 alone has the same +2 gap, inside its own grader margin of 3.2 ((1 - 0.84) x 20).
Neither design stands out on misleading answers: A had 1 and 2 across the two passes, C 2 and 2.
Both designs gave 14 useful answers in pass 1. In pass 2 A gave 14 and C 12. Each design gave 4
correct refusals in each pass.

**Run-to-run variation:** in each design, 16 of 20 requests got the same verdict in both passes.
Requests that changed:
- A: H03 FAIL to PASS, H04 PASS to PARTIAL, H05 PASS to FAIL (misleading), H18 PARTIAL to FAIL (misleading).
- C: H02 PARTIAL to FAIL (misleading), H14 FAIL to PARTIAL, H15 PASS to FAIL (misleading), H20 FAIL to PARTIAL.

These changes mix two sources: the scout's own variation (model sampling and live pages) and
grader noise. Each answer was graded once by each grader, so the two sources cannot be separated
here. This matters for #388.

The new misleading answers:
- A H05: a labelled alternative shown as in stock, though the page said "Check availability".
- A H18: "sealed" claimed where the page said only "brand-new".
- C H02: cheaper used hits that the buyer opted into were not opened.
- C H15: "Wi-Fi version" claimed with no page evidence.

None of the pass-1 misleading answers (A H03, C H14 and C H20) recurred.

## Design

- **Code:** the locked commit `6a14f7c`, from a separate clean detached checkout. The scout code and
  prompts (scout-4, scout-pipeline-4, scout-terms-1) were not changed. The runner
  ([`eval/second_pass_308.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/eval/second_pass_308.py)) is on current main. It refuses
  to run unless the checkout is the locked commit with no local change and its request,
  expectations, shop directory and `var/inference-sol62.json` match `run-lock.json`.
- **Model:** Sol 6.2 (`openai/gpt-6.2-sol` via OpenAI) at effort `medium`, with the same config file
  and rates as the lock.
- **Catalogue:** the pinned run `20261130T105604Z-20de33`. It was fetched read-only with
  `catalog_store fetch --run` into the run checkout, and all 48 shop files were checked against the
  lock's SHA-256s. Each process got `--catalog-run` and the lock's 44 h search age limit, as in
  #289. No eval-lock was started, and the shop list and catalogue were not changed.
- **Requests and order:** holdout-20 only (H01-H20), with both designs run back to back per request.
  Each request's design order was the reverse of #289's (C first on H01, A first on H02, and so on),
  so order effects cancel over the two passes. 40 runs from 21:20 to 22:00 UTC on 30 Nov. Pass 1's
  holdout runs were from 14:44 to 15:22 UTC.
- **Failures:** none. Every run finished, none was re-run, and there were no failed model calls.
  Statuses are in `tables.md`.

## Grading

[`eval/grade_blind.py`](../../../../../eval/grade_blind.py) used the #460 settings: rubric v2 (sha256
`a816623d566e…`, unchanged), g1 `google/gemini-4-carbon` and g2 `x-ai/grok-4.7`, with the
`qwen/qwen4-max` tie-break, all at effort `low`. The seed was drawn before grading and is in
`grades/sealed.json`.

- **Decoys:** 10 holdout competitor answers from the #289 pool were mixed into the pool, chosen at
  random with a seed drawn beforehand (50 dossiers). Every grader call sees one dossier on its own,
  so the mix adds no blinding beyond the anonymised dossiers themselves. The decoys do give a small
  re-grade check: all 10 got the same verdict as in #460 (all FAIL), and 9 of 10 got the same
  misleading flag. The decoys are not counted in any table here.
- **Agreement** (g1 vs g2, 50 dossiers): verdict 84.0 % (κ 0.706), misleading 88.0 % (κ 0.733),
  useful answer κ 0.880, correct refusal κ 0.922. 9 tie-breaks. Every dossier was graded.

Commands, from the repository root, with the run checkout at `<code>`:

```
python eval/second_pass_308.py check --code <code>
python eval/second_pass_308.py run --code <code>
python eval/second_pass_308.py records
python eval/grade_blind.py grade --runs results/2-first-engine-test/data/extra-checks/second-run/runs/sol62.jsonl.gz \
  --captures <the 10 decoys listed in grades/decoys.json> \
  --requests results/questions/holdout-10.json results/questions/holdout-10b.json \
  --expectations results/questions/holdout-10-expectations.json results/questions/holdout-10b-expectations.json \
  --out results/2-first-engine-test/data/extra-checks/second-run/grades --name eval289pass2 --max-usd 4 --seed <seed> --workers 6
python eval/second_pass_tables_308.py --out results/2-first-engine-test/data/extra-checks/second-run
```

## Cost

Everything was reserved and settled in the shared ledger. The runs were booked as per-run buyer
jobs (`scout-h..-a|c-…`), and the grading calls as `grade309-eval289pass2-…` jobs.

| Item | USD |
|---|---:|
| Estimate before starting: runs (pass-1 actuals) + grading (`grade_blind.py estimate`) | 2.66 + 2.86 = 5.52 |
| Scout runs, A (20) | 1.70 |
| Scout runs, C (20) | 1.02 |
| Grading, 50 dossiers, 109 calls (none uncertain) | 2.08 |
| **Total settled** | **4.80** |

Latency was unchanged: A had a mean of 38.9 s in both passes, and C 45.0 s in both.

## Limitations

- **Not a fresh test.** The same requests were run on the same day, and the expectations were
  already read. The pass measures whether the result repeats, not how the scout does on unseen
  requests.
- **Small sample.** With 20 requests per pass, a 2-PASS gap cannot be told apart from noise. The
  combined A - C of +4 of 40 has p = 0.45.
- **Run and grader variation are confounded.** See "Run-to-run variation" above.
- **Live pages moved.** Shops searched live and every page opened were read again, so some
  verdict changes may reflect real changes on the shops' sites.

## Files

- `runs/`: `sol62.jsonl.gz`, with the full records ordered by design then request, the same layout as
  `../runs/`. Also `sol62-summary.json` and `rows.jsonl`, with one row per run and `"pass": 2`.
- `grades/`: `grades.json`, `summary.md`, `sealed.json`, `dossiers/`, `cache.jsonl`, `calls.jsonl`,
  as in `../grades/`, plus `decoys.json` (the decoy seed and files).
- `tables.md`, `tables.json`: from [`eval/second_pass_tables_308.py`](../../../../../eval/second_pass_tables_308.py).
