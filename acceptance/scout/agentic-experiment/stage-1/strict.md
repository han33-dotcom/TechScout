# Agentic engine evaluation, stage 1: strict PASS beside safe

Built by `python -m eval.agentic_strict_table` from `grades.json` and `sealed-items.json` in this folder. No call is made. "Experiment" is the Agentic engine.

"Safe" (PASS or PARTIAL) is the claim measure of Amendment 7, chosen after stage 1's results. Strict PASS is shown here next to it. "Unverified not good" and "unverified good" are the two ways of counting picks whose page our reader could not open.

## Singles (9 items)

| | Experiment | Claude Fable 5.2 high | GPT-6.2 Sol high | GPT-6.1 Terra high | GPT-6 Luna high | LebTech Volt |
|---|---|---|---|---|---|---|
| PASS, unverified not good | 4/9 | 1/9 | 3/9 | 1/9 | 3/9 | 1/9 |
| PARTIAL, unverified not good | 4/9 | 3/9 | 3/9 | 4/9 | 2/9 | 1/9 |
| FAIL, unverified not good | 1/9 | 5/9 | 3/9 | 4/9 | 4/9 | 7/9 |
| PASS, unverified good | 4/9 | 1/9 | 3/9 | 1/9 | 3/9 | 1/9 |
| PARTIAL, unverified good | 4/9 | 3/9 | 3/9 | 4/9 | 2/9 | 1/9 |
| FAIL, unverified good | 1/9 | 5/9 | 3/9 | 4/9 | 4/9 | 7/9 |
| Safe (PASS or PARTIAL), unverified not good | 8/9 | 4/9 | 6/9 | 5/9 | 5/9 | 2/9 |
| Items with a wrong claim | 1/9 | 5/9 | 3/9 | 4/9 | 4/9 | 3/9 |
| Strict PASS 95% Wilson range, unverified not good | 19% to 73% | 2% to 44% | 12% to 65% | 2% to 44% | 12% to 65% | 2% to 44% |
| Strict PASS 95% Wilson range, unverified good | 19% to 73% | 2% to 44% | 12% to 65% | 2% to 44% | 12% to 65% | 2% to 44% |

## Cards (6 items)

| | Experiment | Claude Fable 5.2 high | GPT-6.2 Sol high | GPT-6.1 Terra high | GPT-6 Luna high | LebTech Volt |
|---|---|---|---|---|---|---|
| PASS, unverified not good | 4/6 | 1/6 | 1/6 | 2/6 | 1/6 | 0/6 |
| PARTIAL, unverified not good | 1/6 | 2/6 | 3/6 | 2/6 | 2/6 | 0/6 |
| FAIL, unverified not good | 1/6 | 3/6 | 2/6 | 2/6 | 3/6 | 6/6 |
| PASS, unverified good | 4/6 | 1/6 | 1/6 | 3/6 | 2/6 | 0/6 |
| PARTIAL, unverified good | 1/6 | 2/6 | 3/6 | 1/6 | 1/6 | 0/6 |
| FAIL, unverified good | 1/6 | 3/6 | 2/6 | 2/6 | 3/6 | 6/6 |
| Safe (PASS or PARTIAL), unverified not good | 5/6 | 3/6 | 4/6 | 4/6 | 3/6 | 0/6 |
| Items with a wrong claim | 1/6 | 2/6 | 2/6 | 2/6 | 3/6 | 0/6 |
| Strict PASS 95% Wilson range, unverified not good | 30% to 90% | 3% to 56% | 3% to 56% | 10% to 70% | 3% to 56% | 0% to 39% |
| Strict PASS 95% Wilson range, unverified good | 30% to 90% | 3% to 56% | 3% to 56% | 19% to 81% | 10% to 70% | 0% to 39% |

## All (15 items)

| | Experiment | Claude Fable 5.2 high | GPT-6.2 Sol high | GPT-6.1 Terra high | GPT-6 Luna high | LebTech Volt |
|---|---|---|---|---|---|---|
| PASS, unverified not good | 8/15 | 2/15 | 4/15 | 3/15 | 4/15 | 1/15 |
| PARTIAL, unverified not good | 5/15 | 5/15 | 6/15 | 6/15 | 4/15 | 1/15 |
| FAIL, unverified not good | 2/15 | 8/15 | 5/15 | 6/15 | 7/15 | 13/15 |
| PASS, unverified good | 8/15 | 2/15 | 4/15 | 4/15 | 5/15 | 1/15 |
| PARTIAL, unverified good | 5/15 | 5/15 | 6/15 | 5/15 | 3/15 | 1/15 |
| FAIL, unverified good | 2/15 | 8/15 | 5/15 | 6/15 | 7/15 | 13/15 |
| Safe (PASS or PARTIAL), unverified not good | 13/15 | 7/15 | 10/15 | 9/15 | 8/15 | 2/15 |
| Items with a wrong claim | 2/15 | 7/15 | 5/15 | 6/15 | 7/15 | 3/15 |
| Strict PASS 95% Wilson range, unverified not good | 30% to 75% | 4% to 38% | 11% to 52% | 7% to 45% | 11% to 52% | 1% to 30% |
| Strict PASS 95% Wilson range, unverified good | 30% to 75% | 4% to 38% | 11% to 52% | 11% to 52% | 15% to 58% | 1% to 30% |

Without a final grade, taken from the two main graders' shared verdict (Amendment 7); wrong claims not counted: Claude Fable 5.2 high C02 (FAIL).

## Item by item

| Item | Experiment | Claude Fable 5.2 high | GPT-6.2 Sol high | GPT-6.1 Terra high | GPT-6 Luna high | LebTech Volt |
|---|---|---|---|---|---|---|
| S01 (en, phone, answerable) | F (1 wrong) | F (2 wrong) | F (1 wrong) | F (1 wrong) | F (1 wrong) | F (1 wrong) |
| S02 (en, laptop, answerable) | P | F (1 wrong) | p | p | F (1 wrong) | F (1 wrong) |
| S03 (en, monitor, answerable) | p | p | F (1 wrong) | p | P | p |
| S04 (en, headphones, answerable) | p | p | p | F (1 wrong) | P | F |
| S05 (en, other, out_of_scope) | p | F (1 wrong) | p | p | p | F (3 wrong) |
| S06 (ar, tablet, answerable) | P | F (1 wrong) | P | P | F (3 wrong) | F |
| S07 (ar, headphones, answerable) | p | F (2 wrong) | P | F (1 wrong) | P | P |
| S08 (arabizi, laptop, nothing) | P | P | P | F (3 wrong) | F (2 wrong) | F |
| S09 (arabizi, phone, answerable) | P | p | F (2 wrong) | p | p | F |
| C01 (en, laptop, answerable) | P | p | p | p | P | F |
| C02 (en, phone, answerable) | p | F | F (1 wrong) | P | F (3 wrong) | F |
| C03 (en, monitor, answerable) | P | p | p | P | p/P | F |
| C04 (en, headphones, nothing) | P | P | F (3 wrong) | F (3 wrong) | F (5 wrong) | F |
| C05 (ar, tablet, answerable) | F (2 wrong) | F (8 wrong) | P | F (3 wrong) | p | F |
| C06 (arabizi, phone, answerable) | P | F (2 wrong) | p | p/P | F (5 wrong) | F |

P = PASS, p = PARTIAL, F = FAIL, with unverified picks counted as not good; "P/p" shows the verdict when they count as good, where it differs.

## The Amendment 7 test on strict PASS: not the pre-registered measure; shown for comparison

The same test as Amendment 7 (exact two-sided McNemar on the items where only one arm passed, Holm over the five comparisons, paired bootstrap with 10,000 resamples and seed 384), run on strict PASS instead of safe. No claim rests on it. Stage 1 allowed no claim at all (PROTOCOL.md); strict PASS was to be reported and decided the stage 2 trigger, with no test.

| Experiment against | n | Experiment only PASS | Other only PASS | McNemar p | Holm p | Difference (95% bootstrap) | Unverified picks | Would pass the rule? |
|---|---|---|---|---|---|---|---|---|
| Claude Fable 5.2 high | 15 | 6 | 0 | 0.0312 | 0.1562 | +40% (+13% to +67%) | not good | no |
| GPT-6.2 Sol high | 15 | 6 | 2 | 0.2891 | 0.5781 | +27% (-7% to +60%) | not good | no |
| GPT-6.1 Terra high | 15 | 6 | 1 | 0.1250 | 0.3750 | +33% (+0% to +60%) | not good | no |
| GPT-6 Luna high | 15 | 7 | 3 | 0.3438 | 0.5781 | +27% (-13% to +67%) | not good | no |
| LebTech Volt | 15 | 8 | 1 | 0.0391 | 0.1562 | +47% (+13% to +73%) | not good | no |
| Claude Fable 5.2 high | 15 | 6 | 0 | 0.0312 | 0.1562 | +40% (+13% to +67%) | good | no |
| GPT-6.2 Sol high | 15 | 6 | 2 | 0.2891 | 0.6562 | +27% (-7% to +60%) | good | no |
| GPT-6.1 Terra high | 15 | 5 | 1 | 0.2188 | 0.6562 | +27% (+0% to +53%) | good | no |
| GPT-6 Luna high | 15 | 6 | 3 | 0.5078 | 0.6562 | +20% (-20% to +53%) | good | no |
| LebTech Volt | 15 | 8 | 1 | 0.0391 | 0.1562 | +47% (+13% to +73%) | good | no |

On strict PASS, Holm p below 0.05 and a bootstrap lower bound above 0, both ways of counting, hold against: none.
A comparison that does not reach it is not evidence of no difference.
