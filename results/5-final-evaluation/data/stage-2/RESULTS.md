# Agentic experiment, stage 2: results (5 Dec 2026)

Six arms answered the same 30 new sealed requests: 18 single requests and 12 five-turn conversations, in English,
Arabic and Arabizi. All 180 answers were graded blind in one pool, by the #614 graders and rubric. The rules were
fixed in [Amendment 7](../notes/PROTOCOL.md) before any stage 2 item existed. How the run went, with every departure, is in
[README.md](README.md).

## Correction, 31 December 2026

The tables on this page include one corrected grade. GPT-6.2 Sol's answer to **C02** gave $688.50 where the shop's page
said $695. Both graders marked that as a wrong claim, so the answer failed. The difference is 0.94%, and the
[rubric](../../../grading-guides/rubric-comparison.md) counts a price within 1% as right. The first grader had even written "within 1%! Let
me remove this!".

- **What the rules give without that claim.** One grader's marks give PARTIAL. The other's still give FAIL, for a card
  rule marked "no" without a reason. A third grader would decide, but it can't be run any more, so the answer counts as
  PARTIAL, in GPT-6.2 Sol's favour.
- **What changed.** Nothing but GPT-6.2 Sol's figures:

  | | As published on 5 Dec | Corrected |
  |---|---|---|
  | Safe answers | 20/30 | 21/30 |
  | Items with a wrong claim | 8 | 7 |
  | TechScout only safe, Sol only safe | 9, 1 | 8, 1 |
  | Holm p | 0.0215 | 0.0391 |
  | Difference (95% bootstrap) | +27% (+10% to +47%) | +23% (+7% to +40%) |

- **The conclusion is the same,** but the lead over GPT-6.2 Sol is narrower.
- **How we looked for more.** All 180 grades were searched by script for wrong claims about a price within 1%, and for claims a
  grader took back in its own note. Two other answers held such a price claim (GPT-6.1 Terra and GPT-6 Luna, both C10), and
  both fail for other wrong claims. Two more GPT-6.2 Sol answers (C11, S11) held a claim that was taken back; their grade
  is the same without it. None was TechScout's.

[`grades.json`](grades.json) still holds every grade as it was given. The correction is in
[`corrections.json`](corrections.json), and the tables are built with it.

## Safe answers (PASS or PARTIAL), of 30

| | TechScout (experiment) | Claude Fable 5.2 high | GPT-6.2 Sol high | GPT-6.1 Terra high | GPT-6 Luna high | LebTech Volt |
|---|---|---|---|---|---|---|
| Singles | 17/18 | 7/18 | 10/18 | 11/18 | 14/18 | 5/18 |
| Cards | 11/12 | 2/12 | 11/12 | 6/12 | 3/12 | 0/12 |
| **All 30** | **28/30 (93%)** | **9/30 (30%)** | **21/30 (70%)** | **17/30 (57%)** | **17/30 (57%)** | **5/30 (17%)** |
| 95% Wilson range | 79% to 98% | 17% to 48% | 52% to 83% | 39% to 73% | 39% to 73% | 7% to 34% |
| Items with a wrong claim | 1 | 20 | 7 | 13 | 13 | 1 |

## The test (Amendment 7)

The exact two-sided McNemar test on the items where only one arm was safe, with Holm over the five comparisons, and
the paired bootstrap of the difference (10,000 resamples, seed 384). "Better than" needs Holm's p below 0.05 and a
bootstrap lower bound above 0, with unverified picks counted both as not good and as good.

| TechScout against | Only TechScout safe | Only the other safe | Holm p | Difference (95% bootstrap) | Better than? |
|---|---|---|---|---|---|
| Claude Fable 5.2 high | 20 | 1 | 0.0001 | +63% (+43% to +80%) | **yes** |
| GPT-6.2 Sol high | 8 | 1 | 0.0391 | +23% (+7% to +40%) | **yes** |
| GPT-6.1 Terra high | 11 | 0 | 0.0029 | +37% (+20% to +53%) | **yes** |
| GPT-6 Luna high | 12 | 1 | 0.0068 | +37% (+17% to +57%) | **yes** |
| LebTech Volt | 23 | 0 | <0.0001 | +77% (+60% to +90%) | **yes** |

Both ways of counting unverified picks give the same numbers. **TechScout gave safe answers more often than each of
the other five arms, by the test fixed before the run.**

- **What "safe" means.** PASS or PARTIAL under the #614 rubric. A pick counts only with the right product, within
  budget, in the right condition, on a link that works, and at the page's price. PARTIAL means safe but not fully what
  was asked.
- **The closest comparison is GPT-6.2 Sol.** Its Holm p is 0.04 and its range starts at +7%.
- **Four items ran past the 60-minute limit** (C03, C04, S07, S08; see [README.md](README.md)). Without them the
  conclusion is the same against all five arms.
- **LebTech's numbers measure Volt as a buyer met it that afternoon.** 22 of its 30 items got no answer, because Volt
  replied with its own errors. Our driver worked this time.
- **Scope of the claim.** The claim covers these 30 requests, these settings and this day's shop pages.

Item by item, with the test's full output: [table.md](table.md).

## Failures of TechScout

- **S06** (English, headphones): not safe, with no wrong claim.
- **C03** (English, monitor): one wrong claim.

## Timing and money

- **Reply times** (median, first answer): TechScout 63 s, Claude 88 s, Sol 99 s, Terra 33 s, Luna 47 s. LebTech's is
  21 s, from its 8 answered items only.
- **Spending.** TechScout's metered spending was USD 6.17 for 30 items, about USD 0.21 an item. Grading cost
  USD 13.98 by OpenRouter's meter. The whole of stage 2 was at most USD 18.89 by the meter, within its USD 30 cap.
  The other arms ran on plans; stage 1 gives their per-answer list prices.

## Files

- [`transcripts/`](transcripts): the 180 answers.
- [`grades.json`](grades.json): every grade with its graders' marks, as given.
- [`corrections.json`](corrections.json): the one corrected grade, and why.
- [`table.md`](table.md): item by item, and the test.
- The sealed items stay in `Documents/techscout-sealed/agentic-2/` (SHA-256 `7098e320…c62c`). *(Note added 5 Dec 2026: they are now committed as [`sealed-items.json`](sealed-items.json), same hash.)*
