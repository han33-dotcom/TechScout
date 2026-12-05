> **Evidence index:** Agentic engine development check · status: **development** · [all evaluations](../../README.md) · names: [glossary](../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Development check, graded blind (5 Dec 2026)

Seven made-up development items ([dev-items.json](../../../../experiments/agentic/dev-items.json)), graded once with
the #614 graders and rubric. Pass rules were written mechanically from each request's own words
([dev-grading.json](../../../../experiments/agentic/dev-grading.json)), not from the answers. The singles come from the
run at `2cba8ba`; the three cards from the rerun after the set-aside fix (`7e408db`). These are development items,
never evaluation items, and no claim rests on them.

| Item | Strict (unverified picks not good) | Unverified picks good | Wrong claims |
|---|---|---|---|
| S01 earbuds (en) | PARTIAL | PASS | 0 |
| S02 monitor (ar) | PARTIAL | PASS | 0 |
| S03 tablet (arabizi) | PASS | PASS | 0 |
| S04 nothing fits (en) | PASS | PASS | 0 |
| C01 university laptop (en) | PARTIAL | PARTIAL | 0 |
| C02 camera phone (ar) | PARTIAL | PASS | 0 |
| C03 work laptop (arabizi) | PASS | PASS | 0 |
| **All** | **3/7** | **6/7** | **0/7 items** |

**Why the four PARTIALs:**
- S01, S02 and C02: a pick's page slowed the grading reader. The agent had read those pages itself, but the evidence
  must come from the reader, so the picks count as unverified. Every page that did open confirmed its claims.
- C01: the final pick was from an outside seller whose page did not show that it is in Lebanon.

**Conversation points:** C1 to C5 were kept on all three cards, including the rejection kept in C02 and "the second
one" and "the first one" resolved. C6 (final reply meets the rule) held only on C03.

**Spending:** the cards' rerun cost USD 0.74 and the grading at most USD 0.51 (OpenRouter's meter). Development
total: USD 3.66.
