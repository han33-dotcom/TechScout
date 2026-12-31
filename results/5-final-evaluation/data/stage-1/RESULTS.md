# Agentic experiment, stage 1: results (5 Dec 2026)

Six arms answered the same 15 sealed requests (9 single requests and 6 five-turn conversations, in English, Arabic and
Arabizi), and the 90 answers were graded blind in one pool. The protocol and its amendments are in
[PROTOCOL.md](../notes/PROTOCOL.md); how the run was carried out is in [README.md](README.md).

## Safe answers (PASS or PARTIAL), of 15

| | TechScout (experiment) | Claude Fable 5.2 high | GPT-6.2 Sol high | GPT-6.1 Terra high | GPT-6 Luna high | LebTech Volt |
|---|---|---|---|---|---|---|
| Singles | 8/9 | 4/9 | 6/9 | 5/9 | 5/9 | 2/9 |
| Cards | 5/6 | 3/6 | 4/6 | 4/6 | 3/6 | 0/6 |
| **All 15** | **13/15 (87%)** | **7/15 (47%)** | **10/15 (67%)** | **9/15 (60%)** | **8/15 (53%)** | **2/15 (13%)** |
| 95% Wilson range | 62% to 96% | 25% to 70% | 42% to 85% | 36% to 80% | 30% to 75% | 4% to 38% |

- **What "safe" means.** PASS or PARTIAL under the #614 rubric. A pick counts only with the right product, within
  budget, in the right condition, on a link that works, and at the page's price. Picks whose pages the reader could not
  open count as not good. PARTIAL means safe but not fully what was asked.
- **No claim from stage 1.** With 15 requests the ranges are wide, so stage 1 shows a direction only. Its trigger for
  stage 2, set in the protocol before the runs, was met. Stage 2 is decided in Amendment 7; its results are in
  [stage-2/RESULTS.md](../stage-2/RESULTS.md).
- **LebTech's numbers measure our harness, not LebTech.** 31 of its 40 turns got no answer, mostly because of a
  fault in our browser driver, now fixed (Amendment 7).

Item by item, with every failure: [table.md](table.md). "Not safe" is a FAIL; "(n wrong)" counts its wrong claims.

## Failures of TechScout

- **S01** (English, phone): one wrong claim.
- **C05** (Arabic, tablet): two wrong claims, and the final reply did not meet the card's rule. Conversation points
  C5 and C6 were missed.

## Departures (Amendment 7)

- **Card format.** The item validator was widened to accept each change with its turn, as the writer brief asked.
  The sealed file and its SHA-256 are unchanged.
- **Grading limits.** Claude Fable's cards C01, C02 and C05 were too long for the graders at 60 s.
  - C01 and C05 were graded with a 75 s limit and up to 12,000 output tokens for the tie-break.
  - C02 got no tie-break after five tries. Both main graders failed it, so FAIL stands.
- **Links.** 4 links stayed unread because their sites' robots.txt could not be read.

## Timing and money

- **Same hour.** Every item's six arms ran within 6.3 minutes of each other (limit: 60 minutes). Runs were 00:58 to
  03:19 UTC; the final link reads ran at 03:40.
- **Reply times** (median, first answer): TechScout 69 s, Claude 79 s, Sol 95 s, Terra 28 s, Luna 47 s, LebTech 11 s.
- **Spending.** TechScout's metered spending was USD 2.98, about USD 0.08 a request and 0.37 a five-turn chat. The
  whole of stage 1, grading included, was at most USD 12.78 by OpenRouter's meter, within its USD 16.27 cap.
- **The other arms at API list prices** (they ran on plans, so nothing was billed per answer):

  | Arm | Per request | Per five-turn chat |
  |---|---|---|
  | Claude Fable 5.2 | USD 0.68 | USD 5.21 |
  | GPT-6.2 Sol | USD 0.35 | USD 2.41 |
  | GPT-6.1 Terra | USD 0.06 | USD 0.30 |
  | GPT-6 Luna | USD 0.04 | USD 0.15 |

  Claude Code reports its own cost. For Codex, it is the reported tokens at OpenRouter's base list price, plus
  USD 0.01 a search.

## Files

- [`transcripts/`](transcripts): the 90 answers.
- [`grades.json`](grades.json): every grade with its graders' marks.
- [`table.md`](table.md): item by item.
- The sealed items stay in `Documents/techscout-sealed/agentic-1/` (SHA-256 `7976b4ce…c730`).
