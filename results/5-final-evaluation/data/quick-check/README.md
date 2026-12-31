> **Evidence index:** Agentic engine quick direction check · status: **development** · [all evaluations](../../../README.md) · names: [glossary](../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Quick direction check (Amendment 3), 4 Dec 2026

**What it is:**
- A guide for choosing a design direction, never a claim.
- 8 items of #610 (the "same four", drawn with seed 610), one run each.
- Three new designs run side by side on 4 Dec, graded blind in one pool with the #614 graders and rubric.
- #614's run-1 grades of the old arms on the same items.

**Biases:**
- All three new designs were made after the #610 failures were read, so these items favour each of them.
- The old arms ran one to two days earlier.

Table: [table.md](table.md). Grades: [grades.json](grades.json). Protocol: [PROTOCOL.md](../notes/PROTOCOL.md#amendment-3-4-dec-2026-decided-by-hasan-before-any-run-a-quick-direction-check-first).

| On 8 items | Experiment | Scout `b1801f2` | Scout restructure `1a898c0` | Scout `437c4ba` | Control | ChatGPT | Claude |
|---|---|---|---|---|---|---|---|
| PASS (unverified not good) | 4/8 | 4/8 | 1/8 | 2/8 | 2/8 | 2/7 | 2/7 |
| PASS (unverified good) | 5/8 | 4/8 | 2/8 | 3/8 | 5/8 | 4/7 | 2/7 |
| Safe (PASS or PARTIAL) | 6/8 | 6/8 | 4/8 | 5/8 | 7/8 | 5/7 | 3/7 |
| Items with a wrong claim | 1/8 | 2/8 | 4/8 | 3/8 | 1/8 | 2/7 | 4/7 |

## Failures of the new designs

**Experiment:**
- C06: the message said a shop tags the phone "New" while the offer line says "condition not stated". The code
  checks a pick's condition field but not condition words in the message.
- C09: a product the buyer rejected in turn 4 was offered again in turn 5 (C4).

**Scout `b1801f2`:**
- S07: wrong claim.
- C09: 3 wrong claims.

**Scout restructure:**
- S08 and S15: "not confirmed" or "not stated" for a battery size and a storage size that the pages state.
- C06 and C10: "I don't have a direct link" in a reply that shows the link.
- C10: also misread "the second one".

## Spending

| Part | USD |
|---|---|
| Experiment (booked, incl. USD 0.40 of unknown cost) | 2.02 |
| Scout `b1801f2` | 1.47 |
| Scout restructure | 1.17 |
| Grading (upper bound by OpenRouter's meter; the tool's tally of held timeouts was higher) | ≤ 2.30 |
| **Total** | **≤ 6.96** |

With development (USD 1.28), stage 1's cap is USD 18.75, keeping the experiment within USD 27.

**Departures:**
- The runs stopped and restarted several times on their caps, which were headroom. Every item was run once.
- The experiment runner counts held calls twice in its stop check. It stopped early, never overspent, and is to be fixed
  before stage 1 by amendment.
- The ledger's project cap was raised from USD 500 to USD 700 (#692) after it refused a hold.
