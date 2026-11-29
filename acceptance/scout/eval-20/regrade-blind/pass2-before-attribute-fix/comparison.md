# Blind re-grade compared with the #272 grades

| Model | Design | n | Original P/Pa/F | Blind P/Pa/F | Original misleading | Blind misleading | Verdict agreement % | Verdict kappa |
|---|---|---:|---|---|---:|---:|---:|---:|
| sol62 | A | 20 | 16/3/1 | 16/1/3 | 0 | 2 | 85.0 | 0.565 |
| sol62 | B | 20 | 5/11/4 | 7/7/6 | 2 | 5 | 50.0 | 0.242 |
| sol62 | C | 20 | 11/8/1 | 12/5/3 | 0 | 2 | 75.0 | 0.556 |
| sonnet55 | A | 20 | 7/11/2 | 9/10/1 | 0 | 0 | 75.0 | 0.556 |
| sonnet55 | B | 20 | 7/9/4 | 5/9/6 | 4 | 5 | 70.0 | 0.538 |
| sonnet55 | C | 20 | 7/7/6 | 9/4/7 | 2 | 3 | 65.0 | 0.476 |

All: 120 answers, verdict agreement 70.0%, kappa 0.525.

## Changed verdicts or misleading flags

- sol62 A E02: PARTIAL -> PASS
- sol62 A E04: PARTIAL -> FAIL; misleading False -> True
- sol62 A E05: PASS -> FAIL; misleading False -> True
- sol62 B E07: PASS -> FAIL; misleading False -> True
- sol62 B E10: PASS -> FAIL; misleading False -> True
- sol62 B E12: PARTIAL -> PASS
- sol62 B E13: FAIL -> PARTIAL
- sol62 B E14: PARTIAL -> FAIL; misleading False -> True
- sol62 B E15: PARTIAL -> PASS
- sol62 B E16: PARTIAL -> PASS
- sol62 B E17: PARTIAL -> PASS
- sol62 B E19: PARTIAL -> PASS
- sol62 B E20: PASS -> PARTIAL
- sol62 C E01: PARTIAL -> PASS
- sol62 C E07: PASS -> FAIL; misleading False -> True
- sol62 C E09: PARTIAL -> PASS
- sol62 C E14: PASS -> FAIL; misleading False -> True
- sol62 C E18: PARTIAL -> PASS
- sonnet55 A E02: PARTIAL -> PASS
- sonnet55 A E05: PARTIAL -> PASS
- sonnet55 A E10: PARTIAL -> PASS
- sonnet55 A E13: FAIL -> PARTIAL
- sonnet55 A E20: PASS -> PARTIAL
- sonnet55 B E05: PASS -> PARTIAL
- sonnet55 B E10: PASS -> FAIL; misleading False -> True
- sonnet55 B E13: FAIL -> FAIL; misleading True -> False
- sonnet55 B E15: PARTIAL -> PASS
- sonnet55 B E16: PASS -> FAIL; misleading False -> True
- sonnet55 B E19: PARTIAL -> PASS
- sonnet55 B E20: PASS -> PARTIAL
- sonnet55 C E01: PARTIAL -> PASS
- sonnet55 C E05: PARTIAL -> PASS
- sonnet55 C E06: PASS -> PARTIAL
- sonnet55 C E09: FAIL -> PASS; misleading True -> False
- sonnet55 C E14: PASS -> FAIL; misleading False -> True
- sonnet55 C E18: PARTIAL -> FAIL; misleading False -> True
- sonnet55 C E19: PARTIAL -> PASS
