# Design: what the model decides and what code checks

TechScout's [engine](../../app/engine/README.md) gives a language model a free hand to search and choose, then checks what it
wrote before the buyer sees it. This page says where that line sits, why, and where it still falls short. How the engine
runs a turn is in its [README](../../app/engine/README.md); the earlier designs are in the [design history](history.md).

**In short**
- **The model gets the open questions:** what the buyer means, what to search, which listings to open, what suits them.
- **Code gets the facts:** a price, a stock claim or "new" reaches the buyer only if a shop page opened in that turn
  supports it.
- **People keep the decisions with consequences:** the buyer's limits, the purchase, and which shops may be read.

## Who decides what

| Who | Decides | How code limits it |
| --- | --- | --- |
| **The model** | What the message means, and what to change in the buyer's list | A change must quote the buyer's own words, and any amount must be in the quote ([`listing.py`](../../app/engine/listing.py)) |
| | What to search, which pages to open, when to stop | 120 seconds, 20 tool calls and about USD 0.80 a message ([`agent.py`](../../app/engine/agent.py)); shop pages are read only under the [reading rules](security.md) |
| | Which offers to recommend, and which to show as near misses | At most three recommendations, each checked against its page ([`verify.py`](../../app/engine/verify.py)) |
| | The wording, and whether to ask a question | Amounts, specs, links, "new" and "cheapest" in the message are checked too |
| **Code** | Whether each offer may be shown | The page was opened in this turn, its price is within 1%, it is within the buyer's maximum, and stock and condition have support on the page |
| | The offer lines the buyer reads: price, stock, condition, shop | Written by code from the checked offer and its page, not taken from the message |
| **The buyer** | Their own limits | A looser limit they type applies at once, is shown, and can be undone |
| | The purchase | It happens on the shop's site; TechScout has no cart, payment or account |
| **The team** | Which shops may be read | A shop joins only by passing the [admission contract](../operations/shop-admission.md), which is code |

When a draft fails a check, the model gets the exact problems and tries again. After the third check, any offer that
still fails is dropped. In the final evaluation, 16 of 78 answered messages needed more than one check.

## Why fixed rules weren't enough

We built a version with no model: it matches the words of a request to listing titles and returns the cheapest match. On
20 new requests it got **0 right**, against 17 for our first model-based engine, on the same catalogue
([tables](../../results/2-first-engine-test/data/grades/tables.md#holdout-20-fresh-the-headline)).

| The buyer asked for | The rules returned | What was missing |
| --- | --- | --- |
| "I edit videos for YouTube. I need a new laptop around $1,500" | A USD 0.33 paper notebook | Understanding a need |
| The Dell SE2425H monitor, at two shops | One shop, with the SE2425HM | Telling two variants apart |
| "adesh ha2 el Samsung Galaxy S25 Ultra 256 jdid?" ("how much is it, new?") | "No offer": `ha2` was read as a model number | Reading Arabizi |
| "I want good headphones" | A USD 1 headset adapter | Asking a question back |

Each of these could get its own rule, but the next request would need another one
([full analysis](../evaluation/rules-only.md)).

Mixing the two the wrong way failed as well. In one early design, code chose which listings to open and the model only
filled in fixed steps. It passed 5 of 20 requests, against 16 when the same model chose for itself
([results](../../results/1-choosing-a-design/data/notes/report.md#totals)).

## Why the checks moved to the end

Our first engine, Scout, checked facts too, but it also controlled the conversation: one action per message, fixed
questions, and a tap to confirm before relaxing any limit. The confirmation came from a real worry, that code would
misread "I can't go up to $1000" as a higher budget.

In a blind comparison with ChatGPT, Claude and the same model on its own, 23 of Scout's 33 answers were wrong or
incomplete, and we traced 14 of those to its own rules, fixed wording and page reading
([error analysis](../evaluation/error-analysis.md#why-it-lost-to-the-same-model-on-its-own)):

- A buyer who typed "used is fine" got a yes-or-no question instead of an answer.
- In 5 of 15 conversations, Scout didn't follow a change the buyer had made.
- It still made a wrong claim on 6 of 18 single requests, some of them in its own fixed sentences.

So the current engine lets the model run the conversation and puts the code after it. A typed change applies at once, and
the buyer can undo it. On the 18 new conversations that followed, it kept up with every change.

## What it changed: one request, two answers

A buyer asked, in Arabizi, which is better in Lebanon, the Lenovo LOQ 15 or the ASUS TUF A15: new, at most $1,000, with
both prices. This is request S18 of the [final evaluation](../../results/5-final-evaluation/data/stage-2/RESULTS.md).

| | The same model on its own | TechScout |
| --- | --- | --- |
| **What happened** | The ASUS page at Compuline failed to open twice. It took "$975" from a search result | It gave no price for Compuline |
| **What the buyer read** | "$975 at Compuline", as a fact | "Compuline has the A15 in stock but shows no price", without a link |
| **What the page said** | "Price on request" | "Price on request" |
| **Blind grade** | FAIL: a wrong claim | PARTIAL: safe, but no offer that fits |

In TechScout, that $975 could not have reached the buyer: a price needs a page opened in the same turn. The draft passed
the first check, so here the model kept to the rule by itself; code didn't have to stop it.

**It also shows the cost.** The model on its own found a suitable Lenovo at $840 that TechScout missed. That is the
pattern of the whole evaluation: TechScout made a wrong claim on 1 of 30 requests against 7 for the same model alone, but
giving more complete answers was not shown ([strict results](../../results/5-final-evaluation/data/stage-2/strict.md)).
The two also differed in tools and effort, so the gap belongs to the whole design, not to the checks alone.

Transcripts: [the model on its own](../../results/5-final-evaluation/data/stage-2/transcripts/codex_sol/S18-1.json) and
[TechScout](../../results/5-final-evaluation/data/stage-2/transcripts/agentic/S18.json).

## Where the checks fall short

- **They check that a price is on the page, not that it makes sense.** A shop's placeholder, such as USD 5.19 for a gaming
  laptop, would pass. Scout had a test for that; this engine doesn't.
- **They check the amount, not which product it belongs to.** In the same S18 answer, a sentence gave $950 for an ASUS A15
  at another shop. It passed because $950 was the checked price of a different laptop.
- **They don't confirm the exact variant.** Storage size or colour can be wrong while the price is on the page.
- **Condition is the weakest point.** All four unsafe answers in the two rounds of blind tests turned on what a page
  says about condition ([error analysis](../evaluation/error-analysis.md#the-four-answers-that-werent-safe)).
- **Checks on free text can be wrong both ways.** In one test, an earlier stock check read hidden text on a shop's page, and the
  answer said an available item was sold out. Checks work best on facts with a clear source, such as a price or a stock field.

## The full write-ups

These pages described Scout in detail and are kept at the `v1.0-course` tag:
[how Scout worked](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/scout-agent.md),
[its conversation design](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/conversation-design.md), and
[the long version of this page](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/agentic-design.md),
with every comparison and trace.
