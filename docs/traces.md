# Two answers, traced step by step

A trace follows one answer from the buyer's message to the grade: what the model did, what code checked, what the buyer
saw, and what it cost. This page follows one good answer and one bad one from TechScout's
[final evaluation](../acceptance/scout/agentic-experiment/stage-2/RESULTS.md) on 5 December 2026.

Both can be printed from the saved records, offline and without keys:

```text
python -m eval.agentic_trace acceptance/scout/agentic-experiment/stage-2 agentic C02
python -m eval.agentic_trace acceptance/scout/agentic-experiment/stage-2 agentic S06
```

## A good answer: C02, a conversation of five messages

A parent wants a laptop for a child starting computer science. They allow used laptops in the second message and change
their mind in the fourth ([transcript](../acceptance/scout/agentic-experiment/stage-2/transcripts/agentic/C02.json)).

| The buyer says | What the model did | What code did | Time | Cost |
| --- | --- | --- | ---: | ---: |
| 1. My son needs a laptop | Suggested three | Wrote each offer line from a page opened in that turn, with "condition not stated" where the page was silent | 62 s | USD 0.053 |
| 2. Up to $700, Windows, used is fine | Picked a used ThinkPad T14 at $420 | Accepted the looser limits, showed the change and offered "undo"; labelled the ThinkPad "used" | 54 s | USD 0.064 |
| 3. Which has 16GB of RAM? | All three; compared them for virtual machines | Checked the offers against pages opened again | 26 s | USD 0.024 |
| 4. Forget used, new only | Dropped the ThinkPad, and an Acer whose condition wasn't stated; added a new Dell | From here, a page marked "used" could no longer be recommended | 65 s | USD 0.064 |
| 5. Your single best pick? | The Dell Inspiron 15 | One line: USD 680, in stock, new, sold by Gamma | 17 s | USD 0.014 |

**Grade: PASS.** Both graders agreed, and all six conversation rules were met. In all it took 223 seconds and USD 0.22.

**Why it worked.** Each change reached the buyer's list in the same turn, and every offer shown rested on a page opened in
that turn.

## A bad answer: S06, a single question

"I'm on Android (Pixel 8). Here in Lebanon, should I get the Samsung Galaxy Buds3 Pro or the Sony WF-1000XM5? Max $250.
Prices for both please." ([transcript](../acceptance/scout/agentic-experiment/stage-2/transcripts/agentic/S06.json))

| Step | What happened |
| --- | --- |
| The model | Recommended the Sony for a Pixel phone, and called the Samsung better value |
| Code | Passed the draft on the first check, and wrote "USD 185.00 · in stock · **new**" for the Sony and "USD 104.00 · in stock · condition not stated" for the Samsung |
| Time and cost | 56 seconds, USD 0.04 |
| Grade | **FAIL.** Both prices were right, but the graders' copy of the Sony page didn't state a condition, so "new" had no support |

**Finding the cause**

1. **It isn't the price or the stock.** Both match the shops' pages.
2. **It isn't a rule that was skipped.** Code accepts "new" only from the product's own data: a condition field, or a phrase
   in its title or description. So our reader found some sign of "new" on that page.
3. **It's a disagreement between two readers of one page.** The program that prepared pages for the graders didn't show
   that sign.

**Which reader was right can't be known from the records:** the page our engine read wasn't saved. The same thing failed
one answer in the first round of the evaluation
([error analysis](error-analysis.md#6-scouts-610-failures-and-the-agentic-engine-added-5-dec-2026)).

**What would settle it:** saving, next to each offer, the exact words that "new" rests on. This wasn't built.

## What the records can't show

- They keep the order of tool calls, and every model call with its time and cost. They don't keep what was searched, the
  model's earlier drafts or the checker's messages. So a trace shows what code let through, not what it stopped.
- The graders were models, not people.

## The first engine's traces

The longer version of this page also followed two answers of the first engine, and tested one failure before and after its
fix. It is at the `v1.0-course` tag, with its output files:
[traces and diagnosis](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/traces.md).
