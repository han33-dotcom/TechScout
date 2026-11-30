# #289 blind grading: per-arm results

278 answers graded blind in one pool on 2026-11-30T18:38:15+00:00 with rubric v2 (`eval/grade_blind.py`). Counts with Wilson 95% intervals over the answers graded. Misleading answers are also FAILs. Useful answers and correct refusals are separate measures and are never added to PASS.

## holdout-20 (fresh; the headline)

| Arm | Graded | PASS | PARTIAL | FAIL | Misleading | Useful answer | Correct refusal | Not captured | Ungraded |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| TechScout A (Sol 6.2, tool loop) | 20 | 17 (0.64-0.95) | 2 (0.03-0.30) | 1 (0.01-0.24) | 1 (0.01-0.24) | 14 (0.48-0.85) | 4 (0.08-0.42) | - | - |
| TechScout C (Sol 6.2, team) | 20 | 15 (0.53-0.89) | 3 (0.05-0.36) | 2 (0.03-0.30) | 2 (0.03-0.30) | 14 (0.48-0.85) | 4 (0.08-0.42) | - | - |
| Claude web search | 20 | 2 (0.03-0.30) | 0 (0.00-0.16) | 18 (0.70-0.97) | 18 (0.70-0.97) | 0 (0.00-0.16) | 2 (0.03-0.30) | - | - |
| ChatGPT search | 20 | 2 (0.03-0.30) | 1 (0.01-0.24) | 17 (0.64-0.95) | 16 (0.58-0.92) | 1 (0.01-0.24) | 2 (0.03-0.30) | - | - |
| One Souq search | 20 | 3 (0.05-0.36) | 1 (0.01-0.24) | 16 (0.58-0.92) | 16 (0.58-0.92) | 9 (0.26-0.66) | 0 (0.00-0.16) | - | - |
| One Souq Ask AI | 18 | 3 (0.06-0.39) | 1 (0.01-0.26) | 14 (0.55-0.91) | 13 (0.49-0.88) | 7 (0.20-0.61) | 1 (0.01-0.26) | H19, H20 | - |
| Rules-only baseline | 20 | 0 (0.00-0.16) | 1 (0.01-0.24) | 19 (0.76-0.99) | 16 (0.58-0.92) | 0 (0.00-0.16) | 0 (0.00-0.16) | - | - |

## eval-20 (CONTAMINATED: used in #272 and development)

| Arm | Graded | PASS | PARTIAL | FAIL | Misleading | Useful answer | Correct refusal | Not captured | Ungraded |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| TechScout A (Sol 6.2, tool loop) | 20 | 19 (0.76-0.99) | 1 (0.01-0.24) | 0 (0.00-0.16) | 0 (0.00-0.16) | 15 (0.53-0.89) | 4 (0.08-0.42) | - | - |
| TechScout C (Sol 6.2, team) | 20 | 15 (0.53-0.89) | 5 (0.11-0.47) | 0 (0.00-0.16) | 0 (0.00-0.16) | 13 (0.43-0.82) | 3 (0.05-0.36) | - | - |
| Claude web search | 20 | 2 (0.03-0.30) | 0 (0.00-0.16) | 18 (0.70-0.97) | 17 (0.64-0.95) | 0 (0.00-0.16) | 2 (0.03-0.30) | - | - |
| ChatGPT search | 20 | 0 (0.00-0.16) | 1 (0.01-0.24) | 19 (0.76-0.99) | 18 (0.70-0.97) | 1 (0.01-0.24) | 2 (0.03-0.30) | - | - |
| One Souq search | 20 | 3 (0.05-0.36) | 0 (0.00-0.16) | 17 (0.64-0.95) | 16 (0.58-0.92) | 9 (0.26-0.66) | 0 (0.00-0.16) | - | - |
| One Souq Ask AI | 20 | 2 (0.03-0.30) | 2 (0.03-0.30) | 16 (0.58-0.92) | 15 (0.53-0.89) | 5 (0.11-0.47) | 3 (0.05-0.36) | - | - |
| Rules-only baseline | 20 | 0 (0.00-0.16) | 0 (0.00-0.16) | 20 (0.84-1.00) | 16 (0.58-0.92) | 0 (0.00-0.16) | 0 (0.00-0.16) | - | - |

## Grader agreement (g1 Gemini vs g2 Grok, before the tie-break)

Whole pool, 277 answers graded by both:

| Measure | Percent agreement | Cohen's kappa |
|---|---:|---:|
| verdict | 85.9 | 0.704 |
| misleading | 90.3 | 0.791 |
| useful_answer | 93.9 | 0.847 |
| correct_refusal | 96.0 | 0.792 |

## A versus C and the grader-agreement margin

The margin is the number of answers, out of 20, on which the two graders are expected to disagree about the verdict: (1 - pool verdict agreement) x 20. It is also checked against the actual number of A and C answers in that set on which g1 and g2 disagreed about the verdict (the larger of the two designs). A and C are "within the margin" when their PASS difference is not larger.

| Set | A PASS | C PASS | Difference | A misleading | C misleading | Pool margin (of 20) | Within pool margin | g1/g2 verdict disagreements A, C | Within design margin |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| holdout-20 | 17 | 15 | 2 | 1 | 2 | 2.8 | yes | 5/19, 3/20 | yes |
| eval-20 | 19 | 15 | 4 | 0 | 0 | 2.8 | no | 8/20, 2/20 | yes |
