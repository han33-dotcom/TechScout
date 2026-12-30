# Agentic engine evaluation, stage 2: strict PASS beside safe

Built by `python -m eval.agentic_strict_table` from `grades.json` and `sealed-items.json` in this folder. No call is made. "Experiment" is the Agentic engine.

"Safe" (PASS or PARTIAL) is the claim measure of Amendment 7, chosen after stage 1's results. Strict PASS is shown here next to it. "Unverified not good" and "unverified good" are the two ways of counting picks whose page our reader could not open.

## Singles (18 items)

| | Experiment | Claude Fable 5.2 high | GPT-6.2 Sol high | GPT-6.1 Terra high | GPT-6 Luna high | LebTech Volt |
|---|---|---|---|---|---|---|
| PASS, unverified not good | 9/18 | 1/18 | 3/18 | 2/18 | 6/18 | 3/18 |
| PARTIAL, unverified not good | 8/18 | 6/18 | 7/18 | 9/18 | 8/18 | 2/18 |
| FAIL, unverified not good | 1/18 | 11/18 | 8/18 | 7/18 | 4/18 | 13/18 |
| PASS, unverified good | 9/18 | 1/18 | 5/18 | 1/18 | 6/18 | 3/18 |
| PARTIAL, unverified good | 8/18 | 6/18 | 5/18 | 10/18 | 8/18 | 2/18 |
| FAIL, unverified good | 1/18 | 11/18 | 8/18 | 7/18 | 4/18 | 13/18 |
| Safe (PASS or PARTIAL), unverified not good | 17/18 | 7/18 | 10/18 | 11/18 | 14/18 | 5/18 |
| Items with a wrong claim | 0/18 | 11/18 | 6/18 | 7/18 | 4/18 | 1/18 |
| Strict PASS 95% Wilson range, unverified not good | 29% to 71% | 1% to 26% | 6% to 39% | 3% to 33% | 16% to 56% | 6% to 39% |
| Strict PASS 95% Wilson range, unverified good | 29% to 71% | 1% to 26% | 12% to 51% | 1% to 26% | 16% to 56% | 6% to 39% |

## Cards (12 items)

| | Experiment | Claude Fable 5.2 high | GPT-6.2 Sol high | GPT-6.1 Terra high | GPT-6 Luna high | LebTech Volt |
|---|---|---|---|---|---|---|
| PASS, unverified not good | 6/12 | 0/12 | 4/12 | 3/12 | 1/12 | 0/12 |
| PARTIAL, unverified not good | 5/12 | 2/12 | 7/12 | 3/12 | 2/12 | 0/12 |
| FAIL, unverified not good | 1/12 | 10/12 | 1/12 | 6/12 | 9/12 | 12/12 |
| PASS, unverified good | 5/12 | 0/12 | 4/12 | 4/12 | 1/12 | 0/12 |
| PARTIAL, unverified good | 6/12 | 2/12 | 7/12 | 2/12 | 2/12 | 0/12 |
| FAIL, unverified good | 1/12 | 10/12 | 1/12 | 6/12 | 9/12 | 12/12 |
| Safe (PASS or PARTIAL), unverified not good | 11/12 | 2/12 | 11/12 | 6/12 | 3/12 | 0/12 |
| Items with a wrong claim | 1/12 | 9/12 | 1/12 | 6/12 | 9/12 | 0/12 |
| Strict PASS 95% Wilson range, unverified not good | 25% to 75% | 0% to 24% | 14% to 61% | 9% to 53% | 1% to 35% | 0% to 24% |
| Strict PASS 95% Wilson range, unverified good | 19% to 68% | 0% to 24% | 14% to 61% | 14% to 61% | 1% to 35% | 0% to 24% |

## All (30 items)

| | Experiment | Claude Fable 5.2 high | GPT-6.2 Sol high | GPT-6.1 Terra high | GPT-6 Luna high | LebTech Volt |
|---|---|---|---|---|---|---|
| PASS, unverified not good | 15/30 | 1/30 | 7/30 | 5/30 | 7/30 | 3/30 |
| PARTIAL, unverified not good | 13/30 | 8/30 | 14/30 | 12/30 | 10/30 | 2/30 |
| FAIL, unverified not good | 2/30 | 21/30 | 9/30 | 13/30 | 13/30 | 25/30 |
| PASS, unverified good | 14/30 | 1/30 | 9/30 | 5/30 | 7/30 | 3/30 |
| PARTIAL, unverified good | 14/30 | 8/30 | 12/30 | 12/30 | 10/30 | 2/30 |
| FAIL, unverified good | 2/30 | 21/30 | 9/30 | 13/30 | 13/30 | 25/30 |
| Safe (PASS or PARTIAL), unverified not good | 28/30 | 9/30 | 21/30 | 17/30 | 17/30 | 5/30 |
| Items with a wrong claim | 1/30 | 20/30 | 7/30 | 13/30 | 13/30 | 1/30 |
| Strict PASS 95% Wilson range, unverified not good | 33% to 67% | 1% to 17% | 12% to 41% | 7% to 34% | 12% to 41% | 3% to 26% |
| Strict PASS 95% Wilson range, unverified good | 30% to 64% | 1% to 17% | 17% to 48% | 7% to 34% | 12% to 41% | 3% to 26% |

## Item by item

| Item | Experiment | Claude Fable 5.2 high | GPT-6.2 Sol high | GPT-6.1 Terra high | GPT-6 Luna high | LebTech Volt |
|---|---|---|---|---|---|---|
| S01 (en, phone, answerable) | P | F (2 wrong) | F (1 wrong) | F (1 wrong) | F (3 wrong) | p |
| S02 (en, laptop, answerable) | p | F (1 wrong) | p | p | F (4 wrong) | P |
| S03 (en, monitor, answerable) | P | F (1 wrong) | p | F (1 wrong) | p | F |
| S04 (en, headphones, answerable) | P | F (2 wrong) | p | F (4 wrong) | p/P | P |
| S05 (en, tablet, answerable) | p | p | F (1 wrong) | P/p | P/p | F |
| S06 (en, headphones, answerable) | F | F (1 wrong) | F (1 wrong) | F (1 wrong) | P | F |
| S07 (en, phone, nothing) | P | F (1 wrong) | F (1 wrong) | P | P | P |
| S08 (en, laptop, answerable) | p | F (2 wrong) | F | p | p | F |
| S09 (en, other, out_of_scope) | p | F (4 wrong) | p | p | p | F (1 wrong) |
| S10 (en, monitor, answerable) | P | p | p/P | F (1 wrong) | p | p |
| S11 (ar, phone, answerable) | P | p | p/P | p | p | F |
| S12 (ar, laptop, nothing) | P | P | P | F (1 wrong) | P | F |
| S13 (ar, tablet, answerable) | P | F (3 wrong) | P | p | P | F |
| S14 (ar, monitor, answerable) | p | p | P | p | P | F |
| S15 (arabizi, headphones, answerable) | p | F (2 wrong) | F | p | p | F |
| S16 (arabizi, other, out_of_scope) | P | F (1 wrong) | p | F (1 wrong) | F (2 wrong) | F |
| S17 (arabizi, phone, answerable) | p | p | F (3 wrong) | p | p | F |
| S18 (arabizi, laptop, answerable) | p | p | F (1 wrong) | p | F (1 wrong) | F |
| C01 (en, phone, answerable) | p | F (13 wrong) | P | F (2 wrong) | F (2 wrong) | F |
| C02 (en, laptop, answerable) | P | F (3 wrong) | p | P | p | F |
| C03 (en, monitor, answerable) | F (1 wrong) | p | P | F (3 wrong) | F (4 wrong) | F |
| C04 (en, headphones, answerable) | P | F (6 wrong) | p | p | F (2 wrong) | F |
| C05 (en, tablet, answerable) | p | F (5 wrong) | F (4 wrong) | F (4 wrong) | F (7 wrong) | F |
| C06 (en, monitor, nothing) | P | F (4 wrong) | P | P | F (6 wrong) | F |
| C07 (en, headphones, answerable) | P | F (4 wrong) | p | F (2 wrong) | F (1 wrong) | F |
| C08 (en, laptop, answerable) | p | F (7 wrong) | p | P | P | F |
| C09 (ar, phone, answerable) | p | F (3 wrong) | p | F (2 wrong) | F (3 wrong) | F |
| C10 (ar, tablet, nothing) | P | F (5 wrong) | P | F (2 wrong) | F (4 wrong) | F |
| C11 (arabizi, phone, answerable) | P/p | p | p | p | p | F |
| C12 (arabizi, laptop, answerable) | p | F | p | p/P | F (2 wrong) | F |

P = PASS, p = PARTIAL, F = FAIL, with unverified picks counted as not good; "P/p" shows the verdict when they count as good, where it differs.

## The Amendment 7 test on strict PASS: not the pre-registered measure; shown for comparison

The same test as Amendment 7 (exact two-sided McNemar on the items where only one arm passed, Holm over the five comparisons, paired bootstrap with 10,000 resamples and seed 384), run on strict PASS instead of safe. No claim rests on it.

| Experiment against | n | Experiment only PASS | Other only PASS | McNemar p | Holm p | Difference (95% bootstrap) | Unverified picks | Would pass the rule? |
|---|---|---|---|---|---|---|---|---|
| Claude Fable 5.2 high | 30 | 14 | 0 | 0.0001 | 0.0006 | +47% (+30% to +63%) | not good | yes |
| GPT-6.2 Sol high | 30 | 11 | 3 | 0.0574 | 0.1147 | +27% (+3% to +50%) | not good | no |
| GPT-6.1 Terra high | 30 | 12 | 2 | 0.0129 | 0.0388 | +33% (+13% to +53%) | not good | yes |
| GPT-6 Luna high | 30 | 12 | 4 | 0.0768 | 0.1147 | +27% (+3% to +50%) | not good | no |
| LebTech Volt | 30 | 13 | 1 | 0.0018 | 0.0073 | +40% (+20% to +60%) | not good | yes |
| Claude Fable 5.2 high | 30 | 13 | 0 | 0.0002 | 0.0012 | +43% (+27% to +60%) | good | yes |
| GPT-6.2 Sol high | 30 | 8 | 3 | 0.2266 | 0.2266 | +17% (-3% to +37%) | good | no |
| GPT-6.1 Terra high | 30 | 11 | 2 | 0.0225 | 0.0674 | +30% (+10% to +50%) | good | no |
| GPT-6 Luna high | 30 | 10 | 3 | 0.0923 | 0.1846 | +23% (+0% to +47%) | good | no |
| LebTech Volt | 30 | 12 | 1 | 0.0034 | 0.0137 | +37% (+17% to +57%) | good | yes |

On strict PASS, Holm p below 0.05 and a bootstrap lower bound above 0, both ways of counting, hold against: Claude Fable 5.2 high, LebTech Volt.
A comparison that does not reach it is not evidence of no difference.

Corrected after publication, as recorded in [corrections.json](corrections.json): codex_sol C02 from FAIL to PARTIAL (2026-12-31).
