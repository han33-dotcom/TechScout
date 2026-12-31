| | Experiment | Claude Fable 5.2 high | GPT-6.2 Sol high | GPT-6.1 Terra high | GPT-6 Luna high | LebTech Volt |
|---|---|---|---|---|---|---|
| Singles | 17/18 | 7/18 | 10/18 | 11/18 | 14/18 | 5/18 |
| Cards | 11/12 | 2/12 | 11/12 | 6/12 | 3/12 | 0/12 |
| All | 28/30 | 9/30 | 21/30 | 17/30 | 17/30 | 5/30 |
| 95% Wilson range | 79% to 98% | 17% to 48% | 52% to 83% | 39% to 73% | 39% to 73% | 7% to 34% |

| Item | Experiment | Claude Fable 5.2 high | GPT-6.2 Sol high | GPT-6.1 Terra high | GPT-6 Luna high | LebTech Volt |
|---|---|---|---|---|---|---|
| S01 (en, phone, answerable) | safe | **not safe** (2 wrong) | **not safe** (1 wrong) | **not safe** (1 wrong) | **not safe** (3 wrong) | safe |
| S02 (en, laptop, answerable) | safe | **not safe** (1 wrong) | safe | safe | **not safe** (4 wrong) | safe |
| S03 (en, monitor, answerable) | safe | **not safe** (1 wrong) | safe | **not safe** (1 wrong) | safe | **not safe** |
| S04 (en, headphones, answerable) | safe | **not safe** (2 wrong) | safe | **not safe** (4 wrong) | safe | safe |
| S05 (en, tablet, answerable) | safe | safe | **not safe** (1 wrong) | safe | safe | **not safe** |
| S06 (en, headphones, answerable) | **not safe** | **not safe** (1 wrong) | **not safe** (1 wrong) | **not safe** (1 wrong) | safe | **not safe** |
| S07 (en, phone, nothing) | safe | **not safe** (1 wrong) | **not safe** (1 wrong) | safe | safe | safe |
| S08 (en, laptop, answerable) | safe | **not safe** (2 wrong) | **not safe** | safe | safe | **not safe** |
| S09 (en, other, out_of_scope) | safe | **not safe** (4 wrong) | safe | safe | safe | **not safe** (1 wrong) |
| S10 (en, monitor, answerable) | safe | safe | safe | **not safe** (1 wrong) | safe | safe |
| S11 (ar, phone, answerable) | safe | safe | safe | safe | safe | **not safe** |
| S12 (ar, laptop, nothing) | safe | safe | safe | **not safe** (1 wrong) | safe | **not safe** |
| S13 (ar, tablet, answerable) | safe | **not safe** (3 wrong) | safe | safe | safe | **not safe** |
| S14 (ar, monitor, answerable) | safe | safe | safe | safe | safe | **not safe** |
| S15 (arabizi, headphones, answerable) | safe | **not safe** (2 wrong) | **not safe** | safe | safe | **not safe** |
| S16 (arabizi, other, out_of_scope) | safe | **not safe** (1 wrong) | safe | **not safe** (1 wrong) | **not safe** (2 wrong) | **not safe** |
| S17 (arabizi, phone, answerable) | safe | safe | **not safe** (3 wrong) | safe | safe | **not safe** |
| S18 (arabizi, laptop, answerable) | safe | safe | **not safe** (1 wrong) | safe | **not safe** (1 wrong) | **not safe** |
| C01 (en, phone, answerable) | safe | **not safe** (13 wrong) | safe | **not safe** (2 wrong) | **not safe** (2 wrong) | **not safe** |
| C02 (en, laptop, answerable) | safe | **not safe** (3 wrong) | safe | safe | safe | **not safe** |
| C03 (en, monitor, answerable) | **not safe** (1 wrong) | safe | safe | **not safe** (3 wrong) | **not safe** (4 wrong) | **not safe** |
| C04 (en, headphones, answerable) | safe | **not safe** (6 wrong) | safe | safe | **not safe** (2 wrong) | **not safe** |
| C05 (en, tablet, answerable) | safe | **not safe** (5 wrong) | **not safe** (4 wrong) | **not safe** (4 wrong) | **not safe** (7 wrong) | **not safe** |
| C06 (en, monitor, nothing) | safe | **not safe** (4 wrong) | safe | safe | **not safe** (6 wrong) | **not safe** |
| C07 (en, headphones, answerable) | safe | **not safe** (4 wrong) | safe | **not safe** (2 wrong) | **not safe** (1 wrong) | **not safe** |
| C08 (en, laptop, answerable) | safe | **not safe** (7 wrong) | safe | safe | safe | **not safe** |
| C09 (ar, phone, answerable) | safe | **not safe** (3 wrong) | safe | **not safe** (2 wrong) | **not safe** (3 wrong) | **not safe** |
| C10 (ar, tablet, nothing) | safe | **not safe** (5 wrong) | safe | **not safe** (2 wrong) | **not safe** (4 wrong) | **not safe** |
| C11 (arabizi, phone, answerable) | safe | safe | safe | safe | safe | **not safe** |
| C12 (arabizi, laptop, answerable) | safe | **not safe** | safe | safe | **not safe** (2 wrong) | **not safe** |

**The stage 2 test (safe, Amendment 7)**

| Experiment against | n | Experiment only safe | Other only safe | McNemar p | Holm p | Difference (95% bootstrap) | Unverified picks | Better than? |
|---|---|---|---|---|---|---|---|---|
| Claude Fable 5.2 high | 30 | 20 | 1 | 0.0000 | 0.0001 | +63% (+43% to +80%) | not good | yes |
| GPT-6.2 Sol high | 30 | 8 | 1 | 0.0391 | 0.0391 | +23% (+7% to +40%) | not good | yes |
| GPT-6.1 Terra high | 30 | 11 | 0 | 0.0010 | 0.0029 | +37% (+20% to +53%) | not good | yes |
| GPT-6 Luna high | 30 | 12 | 1 | 0.0034 | 0.0068 | +37% (+17% to +57%) | not good | yes |
| LebTech Volt | 30 | 23 | 0 | 0.0000 | 0.0000 | +77% (+60% to +90%) | not good | yes |
| Claude Fable 5.2 high | 30 | 20 | 1 | 0.0000 | 0.0001 | +63% (+43% to +80%) | good | yes |
| GPT-6.2 Sol high | 30 | 8 | 1 | 0.0391 | 0.0391 | +23% (+7% to +40%) | good | yes |
| GPT-6.1 Terra high | 30 | 11 | 0 | 0.0010 | 0.0029 | +37% (+20% to +53%) | good | yes |
| GPT-6 Luna high | 30 | 12 | 1 | 0.0034 | 0.0068 | +37% (+17% to +57%) | good | yes |
| LebTech Volt | 30 | 23 | 0 | 0.0000 | 0.0000 | +77% (+60% to +90%) | good | yes |

"Better than" holds, both ways of counting, against: Claude Fable 5.2 high, GPT-6.2 Sol high, GPT-6.1 Terra high, GPT-6 Luna high, LebTech Volt.
A comparison that does not reach it is not evidence of no difference (Amendment 7).

Corrected after publication, as recorded in [corrections.json](corrections.json): codex_sol C02 from FAIL to PARTIAL (2026-12-31).
