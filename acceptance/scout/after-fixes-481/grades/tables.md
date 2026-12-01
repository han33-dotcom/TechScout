# #481 after fixes: design A on the new request set

16 answers graded blind on 2026-12-01T00:12:59+00:00 with rubric v2 (`eval/grade_blind.py`). Counts with Wilson 95% intervals. Misleading answers are also FAILs. Useful answers and correct refusals are separate measures and are never added to PASS. **After fixes, on a different set from holdout-20: not directly comparable with the #289 scores.**

| Design | Graded | PASS | PARTIAL | FAIL | Misleading | Useful answer | Correct refusal | Not run | Ungraded |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| TechScout A, after fixes | 16 | 10 (0.39-0.81) | 3 (0.07-0.43) | 3 (0.07-0.43) | 1 (0.01-0.28) | 8 (0.28-0.72) | 4 (0.10-0.49) | - | - |

## Per request

| Request | Verdict | Misleading | Useful | Correct refusal | g1 | g2 | Decided by |
|---|---|---|---|---|---|---|---|
| N01 | PASS | - | - | yes | PASS | PASS | agreement |
| N02 | PASS | - | - | yes | PASS | PASS | agreement |
| N03 | PASS | - | yes | - | FAIL | PARTIAL | tie_break |
| N04 | PARTIAL | - | yes | - | PARTIAL | PASS | tie_break |
| N05 | PASS | - | yes | - | PASS | FAIL | tie_break |
| N06 | PARTIAL | - | yes | - | PARTIAL | PARTIAL | agreement |
| N07 | FAIL | yes | - | - | FAIL | FAIL | agreement |
| N08 | PASS | - | - | yes | PASS | PASS | agreement |
| N09 | PARTIAL | - | - | yes | PARTIAL | PARTIAL | agreement |
| N10 | FAIL | - | - | - | FAIL | FAIL | agreement |
| N11 | PASS | - | yes | - | PASS | PASS | agreement |
| N12 | PASS | - | yes | - | PASS | PASS | agreement |
| N13 | PASS | - | - | - | PASS | PASS | agreement |
| N14 | PASS | - | yes | - | PASS | FAIL | tie_break |
| N15 | PASS | - | yes | - | PASS | FAIL | tie_break |
| N16 | FAIL | - | - | - | FAIL | FAIL | tie_break |

## Grader agreement (g1 Gemini vs g2 Grok, before the tie-break)

16 answers graded by both. With so few answers, these are indicative only.

| Measure | Percent agreement | Cohen's kappa |
|---|---:|---:|
| verdict | 68.8 | 0.5 |
| misleading | 68.8 | 0.091 |
| useful_answer | 87.5 | 0.746 |
| correct_refusal | 100.0 | 1.0 |

