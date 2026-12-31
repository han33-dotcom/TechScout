# Design history: how TechScout got to its current design, and why

TechScout went through five generations of design in three weeks. This page puts them in order: what each one was,
what we measured, what we learned and why we moved on. Names follow the [glossary](../glossary.md). Every result here
links to its record; nothing on this page is a new measurement. Earlier designs are kept at tags, and their results
folders are kept where they are, with a status banner (see the [evidence index](../../results/README.md)).

## The short version

| # | When (2026) | Design | What we found | What we did next |
| --- | --- | --- | --- | --- |
| 1 | to 25 Nov | **Rules controller** | Fixed rules could not find and match the exact variant: no priced match in 230 trials | Let a model drive the search |
| 2 | 26 Nov | **Shopping agent** | It found the right product page for 7 of 20 requests, but produced no verified payable total | Split the work between two agents |
| 3 | 26-28 Nov | **Two-agent** | Better reading of real pages, but delivered totals were still out of reach | Build a leaner agent around code checks |
| 4 | 27-28 Nov | **Scout**, first version, under buyer contract v1 | Under v1's rule (a verified delivered total), 0 of 10 full answers | Change what counts as an answer |
| 5 | 28 Nov | **Buyer contract v2** (a scope change, not new code) | No design had produced a single verified delivered total, because delivery fees and VAT are rarely published | Compare listed prices; state unknown condition as a caveat |
| 6 | 28 Nov | Four Scout variants compared: **Scout Loop**, **Scout Pipeline**, **Scout Orchestrator**, **Scout Pipeline + Catalogue** | Too close to call on 15 requests; the honesty-first rule ranked Scout Pipeline first | Test three variants properly on 20 requests and two models |
| 7 | 28-29 Nov | Scout Loop, Scout Pipeline, Scout Orchestrator on GPT-6.2 Sol and Sonnet 5.5 ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) | Scout Pipeline 5 PASS of 20 against Scout Loop 16 and Scout Orchestrator 11 | Drop Scout Pipeline; keep GPT-6.2 Sol |
| 8 | 29 Nov-1 Dec | Scout Loop against Scout Orchestrator on fresh requests ([#289](https://github.com/han33-dotcom/TechScout/issues/289), [#308](https://github.com/han33-dotcom/TechScout/issues/308)) | Scout Loop 17 and 16 PASS of 20 over two passes, Scout Orchestrator 15 and 14; both far above every baseline; the lead between them is not significant | Choose Scout Loop; fix what the evaluation found |
| 9 | 1-4 Dec | Fixes, then the **conversation layer** | The fixes did their job on the requests that exposed them; the chat passed its re-test | Freeze Scout at `437c4ba` and compare it with general assistants |
| 10 | 2-4 Dec | **Sealed comparison** against ChatGPT, Claude and Same model alone ([#610](https://github.com/han33-dotcom/TechScout/issues/610)) | No "better than" in either direction; Scout made the most wrong claims on single requests | Find out why, and try a different split between model and code |
| 11 | 4-5 Dec | **Agentic engine** | Safe on 28 of 30 new sealed requests, better than each of five other arms by the fixed test, the same model on its own included (on strict PASS, not shown better than the same model alone) ([#614](https://github.com/han33-dotcom/TechScout/issues/614), stage 2) | On the TechScout page since 5 Dec; results added whatever they show |

**What stayed the same through all five generations:** every price, stock, condition and identity claim must rest
on a page read in the same run; money is exact decimals and an unknown amount is never shown as zero; shops are read
only within the shop directory, robots rules and per-shop limits; the buyer buys on the shop's own site. What changed
is who decides what: at first code decided almost everything, then the model planned and code checked, and the
Agentic engine moves code's checks to the end of the turn.

## 1. Rules controller (to 25 Nov)

- **What it was.** Fixed rules read the buyer's request, searched the supported shops, matched the variant and
  worked out costs. A model (GPT-6.1 Sol at low effort) could widen a search, ask for a recheck and explain results.
  The answer had to be a **delivered total**: listed price, delivery fee and VAT, each with evidence.
- **What we measured.** A 23-request study compared fixed rules, a sequential agent and the full controller: **all
  230 trials ended without a priced match**. On the frozen 20: 0 of 10 full answers, no misleading claims. On five
  fresh requests: 3 correct pages found, 2 prices shown, 1 confirmed match, 0 delivered totals.
- **Why we moved on.** The rules could not read the variety of Lebanese shop pages or match variants reliably, and no
  run got as far as a total. Repairs fixed single cases but not the pattern.
- **Where.** Tag [`baseline/pre-scout`](https://github.com/han33-dotcom/TechScout/tree/baseline/pre-scout):
  [design comparison](https://github.com/han33-dotcom/TechScout/blob/baseline/pre-scout/docs/buyer-architecture-comparison.md),
  [evaluation report](https://github.com/han33-dotcom/TechScout/blob/baseline/pre-scout/docs/evaluation-report.md),
  [frozen-20 results](https://github.com/han33-dotcom/TechScout/tree/baseline/pre-scout/acceptance/buyer-v1/results-2026-11-25).

## 2. Shopping agent (26 Nov)

- **What it was.** One model-driven agent behind the old buyer interface, choosing searches and reading pages itself.
- **What we measured.** On the frozen 20: 0 of 10 complete answers with a verified payable total, 0 of 5 qualifying
  partials, 4 of 5 correct "blocked" explanations, 0 of 5 seller pairs, 0 misleading claims. The trace found a
  correct product page on 7 of 20 requests, but the answer kept almost none of them.
- **Why we moved on.** The agent found more than the rules did, but lost good leads between finding a page and
  showing it (one request had the right USD 1,448 laptop open at 36 s and showed nothing at 45 s), and the
  delivered-total rule still blocked every complete answer.
- **Where.** Tag `baseline/pre-scout`:
  [scorecard](https://github.com/han33-dotcom/TechScout/tree/baseline/pre-scout/acceptance/architecture-v2/agent-primary-2026-11-26).

## 3. Two-agent (26-28 Nov)

- **What it was.** A buyer agent owning the conversation and the shopping decisions, and a catalogue agent building a
  daily catalogue. Both read public shop pages through Firecrawl and a browser (Playwright) to select colours and
  options.
- **What we measured.** On eight blind requests with GPT-6.1 Sol: 2 passes; an independent check found a possible
  purchase on 6, and only 1 of those 6 came back as a qualifying offer. The same eight on Claude Opus 5.5: 4 passes.
  The trace found two kinds of misleading advice (a tablet called suitable without seller evidence, a "$"-only price
  said to fit a ceiling).
- **Why we moved on.** Reading real pages improved, but runs were slow (one blind run took 293 s), external page
  services timed out, and the delivered total stayed out of reach. The daily catalogue idea survived into Scout.
- **Where.** Tag [`archive/test/two-agent`](https://github.com/han33-dotcom/TechScout/tree/archive/test/two-agent):
  [experiment write-up](https://github.com/han33-dotcom/TechScout/blob/archive/test/two-agent/docs/two-agent-experiment.md).

## 4. Scout, first version, under buyer contract v1 (27-28 Nov)

- **What it was.** A lean agent loop: the model plans searches and judges matches; code reads each shop's own
  structured data (no page-rendering service), checks every claim against the page and handles money. This is the
  start of Scout ([PR #269](https://github.com/han33-dotcom/TechScout/pull/269)).
- **What we measured.** On the frozen 20 under v1's protocol: 0 of 10 full answers; 2 of 10 had every stated fact
  evidenced. On the six reserved requests: 3 of 6. A later review found that the frozen 20 had leaked into the prompt
  and the tests, so those are regression numbers, not held-out ones
  ([corrections](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/README.md#corrections-and-current-rule-28-november)).
- **Why we moved on.** Scout found and verified listed prices well, but still could not prove delivery fees and VAT,
  which shops rarely publish.
- **Where.** [`acceptance/scout/heldout/`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/acceptance/scout/heldout) (history).

## 5. Buyer contract v2 (28 Nov): a scope change

- **What changed.** The team decided to compare **listed prices**, without researching VAT or delivery; an offer
  whose condition the shop does not state is shown with that caveat; used, refurbished and open-box offers count
  only when the buyer opts in ([buyer product contract v2](../product/buyer-contract.md), [decision log](../decisions.md)).
- **Why.** Strict verified payable totals were 0 for every implementation so far. The limit was the data shops
  publish, not the agent. A buyer still gets real value from the right variant at the lowest listed price, with a link.
- **Later refinement (4 Dec).** Replies stopped calling prices "before VAT and delivery", which was false where a shop
  lists a VAT-inclusive price; they now say we don't check VAT or delivery.

## 6. Four Scout variants (28 Nov)

- **What they were.** Scout Loop (one agent in a tool loop), Scout Pipeline (a planner agent, code searches and opens
  listings, verifier agents judge, code writes the answer), Scout Orchestrator (an orchestrator agent directs a search
  agent and verifiers, then writes the answer) and Scout Pipeline + Catalogue (Scout Pipeline searching a local copy
  of the catalogues).
- **What we measured.** 16 requests, rules and code hashed before the first run, graded blind. No design showed a
  wrong offer as confirmed. Scout Loop had 2 misleading statements and Scout Orchestrator 1; the two designs whose
  answer code writes had none. By the rule fixed beforehand (honesty first, then useful answers) the ranking was
  Scout Pipeline, Scout Pipeline + Catalogue, Scout Orchestrator, Scout Loop. Scout Orchestrator found the lowest
  price most often; Scout Pipeline + Catalogue sent shops 19 requests per buyer request instead of 70.
- **Why we did not stop there.** Fifteen requests and one run each: a difference of one or two is noise, and the
  checker was changed right after ([#273](https://github.com/han33-dotcom/TechScout/issues/273)). The catalogue idea was kept for Scout's search.
- **Where.** [`acceptance/scout/flow-comparison/`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/flow-comparison/results.md) (history).

## 7. Three variants, two models ([#272](https://github.com/han33-dotcom/TechScout/issues/272), 28-29 Nov)

- **What we measured.** 120 runs: 20 requests × Scout Loop, Scout Pipeline and Scout Orchestrator × GPT-6.2 Sol and
  Sonnet 5.5, graded after all runs finished. On GPT-6.2 Sol: Scout Loop 16 PASS / 3 PARTIAL / 1 FAIL, Scout
  Orchestrator 11 / 8 / 1, Scout Pipeline 5 / 11 / 4 with 2 misleading. Sonnet 5.5 gave 7 PASS on each
  design: weaker than Sol on two of them, not on Scout Pipeline.
- **What we learned.** Scout Pipeline's code ranking opened the wrong listings: its answers were safe-looking but
  mostly incomplete, and on the larger set it was no longer the most honest. The model choosing which listing to open
  was worth more than code choosing.
- **What we did.** Dropped Scout Pipeline and kept GPT-6.2 Sol. The requests of this set were then used in
  development, so `eval-20` is **contaminated** and only context from here on.
- **Where.** [`results/1-choosing-a-design/`](../../results/1-choosing-a-design/data/notes/report.md#totals) (supporting).

## 8. Scout Loop against Scout Orchestrator on fresh requests ([#289](https://github.com/han33-dotcom/TechScout/issues/289), [#308](https://github.com/han33-dotcom/TechScout/issues/308), 29 Nov-1 Dec)

- **What we measured.** `holdout-20` was written before any change after [#272](https://github.com/han33-dotcom/TechScout/issues/272) and run once under a lock, together
  with five baselines, all graded blind in one shuffled pool. Scout Loop 17 PASS of 20, Scout Orchestrator 15; the
  best baseline 3 ([tables](../../results/2-first-engine-test/data/grades/tables.md#holdout-20-fresh-the-headline)). A second
  pass gave 16 and 14. The pass bar fixed in advance was **not met**: rule T1 allowed no misleading answer, and Scout
  Loop gave one, Scout Orchestrator two ([verdict](../evaluation/pass-threshold.md#part-2-applied-to-holdout-20-after-308)).
- **What we chose and why.** Scout Loop, on 30 Nov-1 Dec. It led in both passes, was faster (41 s against 49 s
  median) and had fewer misleading answers, but **the lead is not significant** (McNemar p = 0.45 over 40 paired runs).
  Scout Orchestrator was about 40% cheaper per run; one more wrong answer costs a buyer more than that saving
  ([design choice](../../results/2-first-engine-test/data/notes/report.md#4-design-choice-a)). Scout Orchestrator stays in the code as
  a comparison design.
- **Where.** [`results/2-first-engine-test/`](../../results/2-first-engine-test/) (headline).

## 9. Fixes and the conversation layer (1-4 Dec)

- **Fixes.** The holdout failures were grouped by cause and fixed ([#365](https://github.com/han33-dotcom/TechScout/issues/365)). On a sealed new set of 16 requests ([#481](https://github.com/han33-dotcom/TechScout/issues/481)),
  the first blind run found new problems; the fix-forward rerun showed each fix did its job on the requests that
  exposed it, but it is not blind ([error analysis](../evaluation/error-analysis.md)).
- **Conversation.** On 2 Dec the team decided that a search is a back-and-forth with the buyer, as in ChatGPT, not
  one request and one report ([#579](https://github.com/han33-dotcom/TechScout/issues/579),
  [conversation design](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/conversation-design.md)). The turn mode went from a one-step table, to a multi-step run
  (`steps`), to `hybrid` (code answers simple reactions about shown cards; the model takes everything that needs
  judgment), each chosen on development conversations with pass rules fixed before the runs.
- **Final version.** On 3 Dec Scout was frozen at `437c4ba`. Its conversation re-test passed every rule fixed in
  advance ([#591 re-test](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/reader-583/retest-591-2026-12-04/README.md)), and simulated buyers on
  synthetic shops passed 24 of 25 ([#626 run 2](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/simulated-buyers-626/run-2/README.md)).

## 10. Sealed comparison ([#610](https://github.com/han33-dotcom/TechScout/issues/610), 2-4 Dec)

- **What we measured.** 20 single requests and 15 five-turn buyer cards, sealed before any run, answered by Scout,
  ChatGPT (strongest), Claude (strongest) and Same model alone (GPT-6.2 Sol with web search and a one-line prompt),
  graded blind by three model graders ([results](../../results/4-against-chatgpt-and-claude/data/grades/README.md)).
- **What we found.** **No paired test supports "better than" in either direction**, so "Scout adds value beyond its
  model" is not supported. Scout made the most wrong claims on single requests (6 of 18).
- **Why it happened.** Reading the failures: Scout's flow got in its own way. A typed "used is fine" or "up to $350"
  was turned into a one-tap question instead of being applied; each message allowed one action; and fixed wording
  ("before VAT") and weak page reading produced false statements. A recount that counted only safety (PASS or
  PARTIAL), decided after the results were seen, pointed the same way: Same model alone was safe on 18 of 20 single
  requests against Scout's 11 of 18 (post hoc, Amendment 9; not a result on its own).
- **What we did.** Fixed the wording and condition reading ([#689](https://github.com/han33-dotcom/TechScout/pull/689),
  checked on development requests only; [#610](https://github.com/han33-dotcom/TechScout/issues/610) stays the reported result), and designed the Agentic engine.

## 11. Agentic engine (4-5 Dec)

- **What it is.** The model runs the whole turn: it updates the buyer's list, searches the catalogue, LebTech's public
  data and (at most twice) the web, opens pages through Scout's reader, and drafts the answer. Code then checks the
  draft: every quote must be on a page opened in this turn, every price within 1% of one the page states, no pick over
  a hard maximum, "in stock" and "new" only with the page's support, used items only if the buyer allowed them.
  Failed checks go back to the model; after three, failed picks are dropped
  ([Agentic engine](../../app/engine/README.md)).
- **Why.** It tests the explanation from step 10: that the model does better when it runs the conversation itself and
  code checks only what it writes.
- **What we measured.** Six arms answered the same sealed requests and were graded blind in one pool: the Agentic
  engine, Claude Fable 5.2, three models in Codex (GPT-6.2 Sol, GPT-6.1 Terra, GPT-6 Luna, all at high effort) and
  LebTech Volt ([protocol](../../results/5-final-evaluation/data/notes/PROTOCOL.md)). Stage 1, 15 requests: safe (PASS or
  PARTIAL) 13 of 15 against 2 to 10 for the others, a direction only
  ([stage 1](../../results/5-final-evaluation/data/stage-1/RESULTS.md)). Stage 2, 30 new requests: safe 28 of 30
  (79-98%), **better than each of the five other arms by the test fixed before the run**, including GPT-6.2 Sol on its
  own (21 of 30; Holm p 0.04, difference +7% to +40%); one item with a wrong claim against 1 to 20 for the others
  ([stage 2](../../results/5-final-evaluation/data/stage-2/RESULTS.md)).
- **What to keep in mind.** "Safe" was made the claim measure after stage 1's results were seen, though before any
  stage 2 request existed (Amendment 7). On strict PASS it had 15 of 30 against 1 to 9 for the others, and the same
  test does not show it better than GPT-6.2 Sol alone there; its clear gain is fewer wrong claims
  ([strict](../../results/5-final-evaluation/data/stage-2/strict.md)). The Agentic engine on the page runs the evaluated code plus the fields the page needs.
- **Status.** On the TechScout page since 5 Dec, behind the `TECHSCOUT_ENGINE` switch, with Scout one setting away
  ([hosted demo](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/hosted-demo.md#conversation-engine-scout-or-the-agentic-experiment)).

## What we would do differently

- **Fix the scope before building.** Two generations were spent on delivered totals that the shops' data could not
  support. Checking what shops publish first would have saved a week.
- **Keep one held-out set untouched from day one.** The frozen 20 and `eval-20` were both contaminated by use; only
  `holdout-20` and the sealed sets are clean.
- **Compare with the same model alone early.** The sealed comparison was the first test of whether TechScout adds
  value beyond its model, and it came last.
