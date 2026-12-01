# #481 after fix-forward, not blind: design A on the new request set

16 answers graded blind on 2026-12-01T09:15:36+00:00 with rubric v2 (`eval/grade_blind.py`). Counts with Wilson 95% intervals. Misleading answers are also FAILs. Useful answers and correct refusals are separate measures and are never added to PASS. **After fix-forward, not blind: the expectations of the set were read when the #488 failures were analysed, and #513, #514 and #516 were written in response. This is not an unseen-set score.**

| Design | Graded | PASS | PARTIAL | FAIL | Misleading | Useful answer | Correct refusal | Not run | Ungraded |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| TechScout A, after fix-forward (not blind) | 16 | 7 (0.23-0.67) | 5 (0.14-0.56) | 4 (0.10-0.49) | 0 (0.00-0.19) | 5 (0.14-0.56) | 2 (0.04-0.36) | - | - |

## Per request

| Request | Verdict | Misleading | Useful | Correct refusal | g1 | g2 | Decided by |
|---|---|---|---|---|---|---|---|
| N01 | PARTIAL | - | - | - | PARTIAL | PASS | tie_break |
| N02 | PASS | - | - | yes | PASS | PASS | agreement |
| N03 | FAIL | - | - | - | FAIL | PARTIAL | tie_break |
| N04 | PARTIAL | - | yes | - | PARTIAL | PARTIAL | tie_break |
| N05 | FAIL | - | - | - | FAIL | FAIL | agreement |
| N06 | PASS | - | yes | - | PASS | PASS | agreement |
| N07 | PARTIAL | - | - | - | PARTIAL | PARTIAL | tie_break |
| N08 | PARTIAL | - | - | - | PARTIAL | PARTIAL | agreement |
| N09 | FAIL | - | - | - | FAIL | FAIL | agreement |
| N10 | PASS | - | yes | - | PASS | PASS | agreement |
| N11 | PASS | - | yes | - | PASS | PASS | agreement |
| N12 | PARTIAL | - | - | - | FAIL | PARTIAL | tie_break |
| N13 | PASS | - | - | - | PASS | PASS | agreement |
| N14 | FAIL | - | - | - | PARTIAL | FAIL | tie_break |
| N15 | PASS | - | yes | - | FAIL | PASS | tie_break |
| N16 | PASS | - | - | yes | PASS | PASS | tie_break |

## Grader agreement (g1 Gemini vs g2 Grok, before the tie-break)

16 answers graded by both. With so few answers, these are indicative only.

| Measure | Percent agreement | Cohen's kappa |
|---|---:|---:|
| verdict | 68.8 | 0.524 |
| misleading | 87.5 | 0.0 |
| useful_answer | 87.5 | 0.714 |
| correct_refusal | 87.5 | 0.6 |

