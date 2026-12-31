> **Evidence index:** The design comparison on eval-20 (#272); contaminated set, supporting for the design choice only · status: **supporting** · [all evaluations](../../../README.md) · names: [glossary](../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Issue #272: designs A, B and C on the 20 evaluation requests

Locked run: see `run-lock.json` (commit `1ca209d`). 120 runs = 20 requests x 3 designs x 2 models
(Sol 6.2 medium, Sonnet 5.5 medium), run on 28-29 November 2026. Per-run summaries are in `rows.jsonl`
and the graded verdicts in `grades.json` (rubric in `rubric.md`). Graded after all runs finished.

Full records: the 120 run reports are in [runs/](../runs/) (how to read them: [runs/README.md](../runs/README.md)),
and the per-request grading dossiers the graders read are in [dossiers/](../first-grading/dossiers/).

## Totals

| Model | Design | PASS | PARTIAL | FAIL | Misleading | Spend USD | Median s |
|---|---|---:|---:|---:|---:|---:|---:|
| Sol 6.2 | A loop | 16 | 3 | 1 | 0 | 2.58 | 48.7 |
| Sol 6.2 | B pipeline | 5 | 11 | 4 | 2 | 0.64 | 24.6 |
| Sol 6.2 | C team | 11 | 8 | 1 | 0 | 0.65 | 41.4 |
| Sonnet 5.5 | A loop | 7 | 11 | 2 | 0 | 2.99 | 41.8 |
| Sonnet 5.5 | B pipeline | 7 | 9 | 4 | 4 | 0.61 | 22.6 |
| Sonnet 5.5 | C team | 7 | 7 | 6 | 2 | 0.67 | 37.1 |

Total spend USD 8.14 settled, 0.29 uncertain (one Sonnet A timeout). No run exceeded 120 s.
No crashes; Sonnet C produced invalid orchestrator output twice in a row on E08, E11, E17 and E20 and
fell back to "could not read the request in time".

## Failures by stage (PARTIAL and FAIL, 67 runs)

| Stage | Runs | Main cause |
|---|---:|---|
| found, not opened | 18 | shops rate-limit page opens (about 40% of opens failed, RATE_LIMITED); cheaper listings never read (E02 Karizma, E07 JAK/Macrotronics, E19 Classic Phones) |
| judged wrong | 12 | placeholder prices accepted as confirmed (IT Promax $5.19 laptop, Martix $20 Buds3 Pro); A56 downgraded as "5G not confirmed"; checker ignores shop "Condition: Brand New" attributes (Najem Star) |
| never found | 10 | B's planner queries miss the right models (E03, E16, E19); exact models not stocked (E12, E15) |
| proof missing | 2 | exact listing with no published price (Tech Zone) |
| other | 25 | E11 never asks the clarifying question (6/6, prompt only allows clarify when the product is unknown); B template message has no reasons and no "exact model not found" line; template fallback drops Arabic/Arabizi; Sonnet wrongly calls E13 impossible; Sonnet C invalid output (4) |

## Request-level problems found
- E11: no design asks before recommending; the prompts restrict "clarify" to an unidentifiable product.
- E12, E15, E19: the exact model is barely stocked in Lebanon (0, 0 and 2 shops); the seller-pair rule
  cannot be met for E15/E19 with current shops. Consider replacing them.
- Shop data hazards: IT Promax and JAK publish placeholder prices ($0.10-$10); Martix has a second
  Buds3 Pro listing at $20. A price-outlier check is needed before "confirmed".
