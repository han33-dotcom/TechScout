# TechScout: final report

The final report of a three-person university course project, written on 5 December 2026. It describes the version at the
[`v1.0-course`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course) tag; since then the hosted page was shut
down and the repository trimmed. Names follow the [glossary](../glossary.md). Every number links to the file it comes from,
and [reproduce](reproduce.md) rebuilds the main tables offline.

Contents: [Summary](#summary) · [What we built](#what-we-built) · [How we tested](#how-we-tested) ·
[1](#1-user-and-workflow) · [2](#2-success-and-user-value) · [3](#3-agentic-design) · [4](#4-baseline-and-test-design) ·
[5](#5-task-completion) · [6](#6-tools-state-and-interface) · [7](#7-traces-and-diagnosis) ·
[8](#8-operating-constraint-and-cost) · [9](#9-failure-handling) · [10](#10-security-and-human-control) ·
[11](#11-error-analysis-and-regression) · [12](#12-engineering-quality) · [13](#13-reproducibility) ·
[Key decisions](#key-decisions) · [Limitations](#limitations) · [What would change our conclusion](#what-would-change-our-conclusion)

## Summary

**The problem.** A buyer in Lebanon who wants a specific phone, laptop, tablet, monitor or pair of headphones can compare
shops one by one or on LebTech, a price comparison site with its own AI assistant. Either way they have to check the
result themselves: the cheapest-looking listing is often a different variant, a used unit or a stale price. In our catalogue, 438 products are listed by two or more
shops, and for 66% of them the cheapest shop is not one of the three largest ([section 1](#1-user-and-workflow)).

**What we built.** TechScout, a chat on a web page. The buyer names a model, pastes a link or describes a need, in
English, Arabic or Arabizi. A model searches TechScout's catalogue of reviewed Lebanese shops (plus LebTech's public
data and, as a last resort, the web), opens the shops' pages and drafts an answer. Code then checks every price, quote
and claim against a page opened in that turn, and drops what it cannot support. The buyer gets up to three offers with
the shop's listed price and a link to the exact listing, and buys on the shop's site.

**The main result.** On 30 new sealed requests, graded blind against five other assistants (Claude Fable 5.2, GPT-6.2 Sol,
GPT-6.1 Terra and GPT-6 Luna at high effort, and LebTech's Volt advisor), the Agentic engine gave a safe answer (PASS or
PARTIAL: no wrong claim and no limit broken, or an honest "nothing found"; it can still be incomplete or hold a claim no
page proves) on **28 of 30** (95% range
79-98%). The others: 21, 17, 17, 9 and 5 of 30. By the test fixed before the run (exact McNemar with Holm, and a
paired bootstrap), **it was better than each of the five**; the closest is the same model used on its own, GPT-6.2 Sol
(difference +7% to +40%) ([stage 2 results](../../results/5-final-evaluation/data/stage-2/RESULTS.md); one of that
model's grades was [corrected on 31 December 2026](../../results/5-final-evaluation/data/stage-2/RESULTS.md#correction-31-december-2026)).
"Safe" became the claim measure after the first stage's results; on strict PASS the Agentic engine had
15 of 30 (14 counting unverified picks as good) against 1 to 9 for the others. **On strict PASS the same test supports "better than" only against Claude Fable 5.2 and LebTech Volt, not against GPT-6.2 Sol alone** (11 items only the Agentic engine passed, 3 only Sol; Holm p 0.11). So what the checks clearly buy is fewer wrong claims (1 item against 7 for Sol alone) and more safe answers; more complete answers than the same model alone is not shown ([strict table](../../results/5-final-evaluation/data/stage-2/strict.md)).

**How we got there, including what failed.**
- Our earlier design, Scout, beat every baseline on 20 fresh requests (17 PASS of 20 against at most 3, p = 0.0005),
  and 38 of 39 sampled offers matched the shop pages a day later. But it **missed the pass bar we fixed in advance**:
  rule T1 allowed no misleading answer, and it gave one (H03) ([section 2](#2-success-and-user-value)).
- In a sealed comparison with ChatGPT, Claude and the same model on its own, **Scout could not be shown to be better**,
  and it made the most wrong claims on single requests ([section 5](#5-task-completion)). Reading those failures
  led to the Agentic engine ([section 11](#11-error-analysis-and-regression)).

**When a buyer can rely on it.** The price on a card is checked against the shop's page in the same turn, and limits
the buyer states are enforced in code. The buyer should still open the link to confirm the exact variant, because the
Agentic engine does not check identity in code, and should expect prices to change after the turn.

**What the page runs.** On 5 Dec, after the evaluation, three checker fixes found by the new tests were added ([#701](https://github.com/han33-dotcom/TechScout/pull/701), [#704](https://github.com/han33-dotcom/TechScout/pull/704)); stages 1 and 2 ran the code at `c900517` without them.

## What we built

| Part | What it does | Where |
| --- | --- | --- |
| The TechScout page | The chat buyers use; passcode sign-in, spend limits per conversation and per day, saved conversations | [`app/web/server.py`](../../app/web/server.py), [`web/chat.py`](../../app/web/chat.py), [hosted demo](../operations/deployment.md) |
| Agentic engine | Runs each turn: the model calls tools, code checks the draft | [`app/engine/`](../../app/engine/README.md), [`app/engine/turns.py`](../../app/engine/turns.py) |
| Scout | The earlier, evaluated engine, one setting away | [`app/scout/agent.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py), [Scout design](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/scout-agent.md) |
| Reader | Opens shop pages: HTTPS GET only, public addresses, robots rules, per-shop limits | [`app/reading/safe_web.py`](../../app/reading/safe_web.py) |
| Catalogue and shop directory | Nightly copy of the reviewed shops' listings; shops join only by passing an admission contract in code | [shop directory](../operations/shop-directory.md), [admission](../operations/shop-admission.md) |
| Shared ledger | Every paid model call is reserved before it is sent; it fails closed | [spending](../operations/spending.md) |

Full component, configuration and dependency map: [architecture](../design/architecture.md). How the design reached this point,
in five generations: [design history](../design/history.md).

## How we tested

- **Request sets.** Development requests for building; evaluation sets written by people who did not see the code and
  **sealed** (only a SHA-256 posted) before any run. All sealed files are now published with their hashes
  ([glossary: request sets](../glossary.md#request-sets), [evidence index](../../results/README.md)).
- **Blind grading.** Answers from every system were shuffled into one pool with names removed and graded by two model
  graders from different providers, with a third as tie-break, against a written rubric ([rubric v2](../../results/grading-guides/rubric-v2.md),
  [#614 rules](../../results/4-against-chatgpt-and-claude/data/notes/PROTOCOL.md)). Agreement between graders is reported with each result.
- **Rules fixed before results.** Pass bars, statistical tests and claim rules were committed before the runs; every
  later change is a dated amendment, and post-hoc analyses are labelled as such.
- **Locks.** Each evaluation pins the code commit and the catalogue snapshot, and blocks shop changes while it runs.

The evaluations, in order: [design comparison #272](../../results/1-choosing-a-design/data/notes/report.md),
[holdout #289](../../results/2-first-engine-test/data/grades/tables.md), [live check #384](../../results/2-first-engine-test/data/extra-checks/live-check/results.md),
[sealed comparison #610](../../results/4-against-chatgpt-and-claude/data/grades/README.md),
[Agentic engine stages 1 and 2 #614](../../results/5-final-evaluation/data/stage-2/RESULTS.md).

## 1. User and workflow

**Claim.** Buyers in Lebanon lose money and time, and take wrong items, when they compare electronics shop by shop.

**Evidence.**
- The user and today's workflow (Google, a few known shops, Instagram and WhatsApp "DM for price"), with where it
  costs time, money and risk ([user and workflow](../product/buyers.md)).
- One documented case, holdout request H03, traced through ChatGPT, Claude and One Souq with same-day page checks:
  a USD 21 and a USD 50 price gap, a missed shop USD 100 cheaper, and an i5 pre-order shown as an in-stock i7
  ([case](../product/buyers.md#one-documented-case-todays-workflow)).
- How often it matters, from the pinned catalogue snapshot (47 shops, 222,662 rows): 438 products are listed by two or
  more shops; for 66% the cheapest shop is not one of the three largest; for phones the median gap between the dearest
  and cheapest shop is USD 85 ([price spread](price-study/20261130T105604Z-20de33.md), script
  [`eval/price_spread.py`](../../eval/price_spread.py)).

**Limits.** The catalogue covers shops with a website; sellers who sell only on social media are not in it.

## 2. Success and user value

**Claim.** We defined what a good answer is, and what a wrong one costs, before seeing results, and we report when a
buyer can accept an answer and when they should check it.

**Evidence.**
- **Acceptance test per answer:** PASS, PARTIAL, FAIL, and "misleading" for an answer that tells the buyer something
  false they cannot see (a wrong price, "new" without evidence). A misleading answer is the worst outcome: the buyer
  acts on it ([acceptance threshold](pass-threshold.md)).
- **Pass bar fixed in advance for Scout** (merged before any holdout grade was read; its hash is on
  [#381](https://github.com/han33-dotcom/TechScout/issues/381)): T1 no misleading answer on the 20 holdout requests, T2 and T3 a PASS
  rate clearly above the best baseline and at least 0.40, T4 no wrong "accept" answer. **Result: not met.** Scout Loop
  failed T1 (one misleading answer, H03: an unsupported "Windows 11 Pro" claim) and passed T2, T3 and T4
  ([verdict](pass-threshold.md#part-2-applied-to-holdout-20-after-308),
  [tables](../../results/2-first-engine-test/data/extra-checks/pass-threshold/results.md)).
- **Accept or review.** A rule on the fields the buyer sees sorted the 20 answers into 6 "accept" and 14 "review"; none
  of the 6 accepted answers was wrong ([same file](../../results/2-first-engine-test/data/extra-checks/pass-threshold/results.md)).
- **For the Agentic engine**, the claim measure (safe = PASS or PARTIAL) and the test were fixed in Amendment 7 before
  any stage 2 request existed ([protocol](../../results/5-final-evaluation/data/notes/PROTOCOL.md)). On 30 fresh requests it
  was safe on 28; 1 item carried a wrong claim, against 1 to 20 for the other arms.

**When to accept and when to check.** Accept the price on a card: code matched it to the page in the same turn.
Check the variant by opening the link, because the Agentic engine does not check identity in code; and treat the price
as the shop's listed price, without VAT or delivery unless the card says "VAT included".

**Limits.** 20 and 30 requests give wide ranges; the misleading count rests on model graders, checked against a
person's blind hand grading on the sealed comparison (Hasan agreed with the graders). The error analysis later found that H03's claim is on the page, after the grading dossier's 400-character cut; the T1 verdict stands as graded under the rule fixed in advance ([error analysis](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/error-analysis.md#1-every-non-pass-techscout-answer-in-289)).

## 3. Agentic design

**Claim.** The task needs a model's judgment, but only code can be trusted with what is true; and we tested the simpler
designs on the same cases.

**Evidence.**
- **Why rules alone struggle.** Matching a buyer's words to Lebanese shop listings needs judgment: "jdid" means new,
  "S24 FE" is not "S24", one page sells three storage sizes at three prices, and a need ("for photos and WhatsApp")
  has no model name. A rules-only catalogue search scored **0 PASS of 20** on the holdout set, and our first-generation
  Rules controller found no priced match in 230 trials ([rules-only analysis](rules-only.md),
  [design history](../design/history.md)).
- **The boundary.** The model decides what to search, which pages to open, which offers fit and what to say. Code
  decides what is true: a quote must be on a page opened this turn, a price within 1% of one the page states, no pick
  over a hard maximum, "new" and "in stock" only with page support, used items only with the buyer's opt-in, no VAT
  claim. People decide which shops may be read (the admission contract and the Shop decision workflow) and the spend
  limits ([agentic design](../design/model-and-code.md), [Agentic engine](../../app/engine/README.md)).
- **Simpler designs on the same cases.** Rules only: 0 of 20 against Scout Loop 17. Scout Pipeline (code chooses which
  listings to open): 5 of 20 against Scout Loop 16 ([#272](../../results/1-choosing-a-design/data/notes/report.md#totals)). The same
  model on its own: in the sealed comparison it could not be told apart from Scout; in stage 2, GPT-6.2 Sol alone was
  safe on 21 of 30 against the Agentic engine's 28, a difference the fixed test supports.
- **A decision that changed an outcome.** On stage 2 request S18, GPT-6.2 Sol alone could not open the Compuline page twice, took "$975 TTC" from a search snippet and stated it; the page said "Price on request", so the answer was graded FAIL. The Agentic engine said Compuline shows no price, and code's check passed that draft (PARTIAL), because a price must be on a page opened in the turn ([design](../design/model-and-code.md#what-it-changed-one-request-two-answers), transcripts `stage-2/transcripts/codex_sol/S18-1.json` and `agentic/S18.json`). An earlier one: on holdout H02, Scout Loop's model planned
  "used" and "open box" searches from the buyer's opt-in and found the USD 280 listing (PASS); Scout Orchestrator never
  opened it and called USD 350 the cheapest ([agentic design](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/agentic-design.md#4-one-traced-decision-that-changed-an-outcome-h02)).
- **Why the boundary moved.** Scout guarded the model's input (one action per message, a one-tap question for every
  loosening) and that made it fail buyers; the Agentic engine lets the model run the turn and checks the output.

**Limits.** The Agentic engine and Scout differ in more than the boundary (tools, prompts), so stage 2 compares
designs, not a single switch.

## 4. Baseline and test design

**Claim.** We compared against what a buyer would really use, on the same requests and rules, and kept the final cases
away from tuning.

**Evidence.**
- **Baselines.** Holdout: One Souq search, One Souq Ask AI, ChatGPT search, Claude web search and Rules only
  ([captures](../../results/2-first-engine-test/data/answers-of-others/run-log.md), [rules only](../../eval/rules_baseline.md)). Sealed
  comparison: ChatGPT and Claude at their strongest settings and Same model alone ([protocol](../../results/4-against-chatgpt-and-claude/data/notes/PROTOCOL.md)).
  Stage 2: Claude Fable 5.2, GPT-6.2 Sol, GPT-6.1 Terra, GPT-6 Luna and LebTech Volt
  ([arms](../../results/5-final-evaluation/data/stage-1/README.md)).
- **Provenance and selection.** Each set says who wrote it, from what, and how it was checked; the holdout set was
  written before any change after #272; the sealed sets by a writer who saw only the buyer contract and the shop list
  ([evidence index](../../results/README.md), [benchmarks](benchmarks.md)).
- **Protected from tuning.** Run locks pin code and catalogue; the evaluation lock blocks shop changes; the admission
  contract refuses shops named in evaluation material; expectations were read only after all scored runs; sealed files
  carry hashes posted before any run ([shared accounting: evaluation lock](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/shared-accounting.md#evaluation-lock-324)).
- **Unequal access, stated.** Scout's grading dossiers held every page it opened while competitor dossiers held only a
  same-day check of the top pick, so a post-hoc strict re-score judged every arm on its top pick only (Scout Loop right
  12 of 12, baselines 0.25 to 0.83) ([strict re-score](../../results/2-first-engine-test/data/extra-checks/strict-grading/strict-rescore.md)).
  In the sealed comparison the ChatGPT and Claude arms ran about 35 hours before Scout. In stage 1 LebTech's numbers
  reflect a fault in our browser driver, fixed before stage 2.

**Limits.** The earlier sets (`eval-20`, the frozen 20) were contaminated by use and are reported as context only.

## 5. Task completion

**Claim.** We report successes, failures and the total attempted on fresh cases, check the final state independently,
and compare with the baselines with their uncertainty.

**Evidence.**
- **Holdout (#289), 20 requests per arm, 278 answers graded blind, none ungraded.** PASS / PARTIAL / FAIL (misleading):
  Scout Loop 17 / 2 / 1 (1), Scout Orchestrator 15 / 3 / 2 (2). Best baseline 3 of 20. Grader agreement before the
  tie-break: 85.9% (κ 0.70) ([tables](../../results/2-first-engine-test/data/grades/tables.md#holdout-20-fresh-the-headline)).
  Scout Loop against One Souq search: 15 requests only Scout passed, 1 only One Souq; exact McNemar p = 0.0005, paired
  bootstrap +0.70 (+0.45 to +0.90) ([paired test](../../results/2-first-engine-test/data/extra-checks/pass-threshold/results.md)).
- **Independent final-state check (#384).** 39 sampled offers re-opened about 24 hours later by a separate procedure:
  38 matched (97%, 87-100%); the one error was USD 0.01. 17 of the 39 said "new" on pages that state no condition: reported and not counted as wrong under the rule fixed before the check, and one reason condition claims were later tightened ([live check](../../results/2-first-engine-test/data/extra-checks/live-check/results.md)).
- **Sealed comparison (#610).** No paired difference supports "better than" either way
  ([results](../../results/4-against-chatgpt-and-claude/data/grades/README.md)).
- **Agentic engine, stage 2 (#614).** 30 attempted per arm, 180 answers graded blind: safe 28 / 21 / 17 / 17 / 9 / 5;
  the Agentic engine better than each of the five by the fixed test. Strict PASS: Agentic engine 15, GPT-6.2 Sol 7, GPT-6.1 Terra 5, GPT-6 Luna 7, Claude Fable 5.2 1, LebTech Volt 3 (unverified picks counted as not good); on strict PASS the fixed test holds only against Claude Fable 5.2 and LebTech Volt
  ([results](../../results/5-final-evaluation/data/stage-2/RESULTS.md), [strict](../../results/5-final-evaluation/data/stage-2/strict.md)).
  Stage 1 (15 requests, a direction only): safe 13 of 15 against 2 to 10 ([stage 1](../../results/5-final-evaluation/data/stage-1/RESULTS.md)).

**Limits.** Four stage 2 items ran past the 60-minute limit; the conclusion holds without them. No repeated runs were
made for stage 2, so run-to-run variation is not measured for the Agentic engine.

## 6. Tools, state and interface

**Claim.** Every tool has a written contract that a test keeps in step with the code, and a malformed reply or stale
state at the real interface ends in a correct result or a recoverable error.

**Evidence.**
- **Contracts.** Scout's four tools and the Agentic engine's tools, with parameters, returns, errors, limits and what
  code checks; the conversation API; and state and memory scope (what a conversation keeps between turns)
  ([tool contracts](../design/tools.md)). [`tests/engine/test_tool_contracts.py`](../../tests/engine/test_tool_contracts.py) and [`tests/engine/test_engine_contracts.py`](../../tests/engine/test_engine_contracts.py) check the tables against the tool definitions in the code; each fails when the doc and
  the code disagree.
- **At the interface.** Offline tests drive the TechScout page's API: a malformed model reply is retried and then
  answered honestly with no offer card; a stale catalogue price is replaced by the page's price with its read time, or
  the offer is left unconfirmed ([tested at the interface](../design/tools.md#tested-at-the-interface),
  [`tests/test_scout_interface.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/tests/test_scout_interface.py), [`tests/engine/test_interface.py`](../../tests/engine/test_interface.py) for the Agentic engine: a malformed final answer, a stale catalogue price, a quote not on any page and a pick over the maximum, each checked on what the buyer sees, the saved conversation and the ledger. These tests found a real bug: a final answer with no message let its picks through unchecked (a stale USD 99.00 shown although the page said USD 42.00); it is fixed and the test now guards it). The Scout cases were also shown by hand on the running page.

## 7. Traces and diagnosis

**Claim.** Every run is recorded from request to answer, and the records were used to find and fix a real fault.

**Evidence.**
- **Records.** Each run keeps the request, every model call with tokens and USD, every tool call, every page read with
  its URL, UTC time and SHA-256, and the final answer ([how to read them](../../results/1-choosing-a-design/data/runs/README.md));
  the Agentic engine's transcripts are in each stage folder.
- **Success and failure traces** connecting request, model decisions, tool calls, code checks and final answer, for
  Scout ([E09, designs A and B](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/traces.md)) and the Agentic engine (a success (stage 2 C02) and a failure (S06) in [traces](traces.md), read with [`eval/agentic_trace.py`](../../eval/agentic_trace.py); the transcripts keep the conversation and how many times code checked each draft, and the run records next to them keep the order of tool calls and every model call with its time and cost).
- **A fault located and retested.** In #272 a USD 5.19 placeholder price for a laptop was accepted as confirmed. The
  trace showed the line where the check let it through; the fix (#283) keeps such a listing visible with the doubt
  named and never confirmed. A replay of the same recorded run through the code before and after the fix shows the
  change ([locating the fault](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/traces.md#locating-the-fault-from-the-trace),
  [replay results](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/traces.md#results-committed-in-replay-387), `python eval/replay_387.py`).

## 8. Operating constraint and cost

**Claim.** The buyer waits at most about two minutes and each conversation has a money cap; we measured latency and
cost per successful answer, counting failed attempts, and checked where they change the recommendation.

**Evidence.**
- **Constraints.** 120 seconds per buyer message (the Agentic engine must answer with what it verified at 75 s);
  USD 1.50 per conversation and USD 10 a day on the hosted page; per-shop request pacing and robots rules.
- **Scout, measured.** On the holdout runs Scout Loop cost USD 0.102 per PASS (33 PASS over two passes), Scout
  Orchestrator USD 0.070; median 41 s against 48 s ([constraint and cost](../../results/3-cost-and-speed/README.md)).
- **Varied condition.** Scout Loop at run time limits of 60, 90 and 120 s, three repeats each (72 runs, graded blind):
  PASS 14, 16 and 14 of 24; USD per PASS 0.116, 0.151 and 0.183, counting crashed and hung attempts
  ([varied](../../results/3-cost-and-speed/data/time-limits/README.md)). The cheaper Scout Orchestrator would win only if a correct
  answer were worth less than about USD 0.33 to the buyer, so Scout Loop stayed the choice
  ([where cost changes the recommendation](../../results/3-cost-and-speed/data/cost/records-analysis.md#where-cost-changes-the-recommendation)).
- **Agentic engine, measured.** Stage 2, counting every attempt: USD 0.220 per safe answer (USD 6.17 over 28 safe answers), USD 0.411 per strict PASS; median 48 s per answered turn, p90 87 s, within the 120 s limit. The other arms' stage 2 costs were not recorded; in stage 1, at list prices, GPT-6.2 Sol alone cost about USD 1.76 per safe answer and Claude Fable 5.2 about USD 5.34. Cost does not change the recommendation: at about USD 0.22 per safe answer it is affordable for a buyer, and the arms that were cheaper per safe answer in stage 1 (GPT-6 Luna, about USD 0.16) gave far fewer safe answers and more wrong claims ([cost](../../results/5-final-evaluation/data/cost.md)).

**Limits.** The varied-limit runs used development requests, and grader agreement on them was low (κ 0.33).

## 9. Failure handling

**Claim.** Realistic failures are tested end to end, and the buyer sees an honest result while money and records stay
correct.

**Evidence.**
- **Failure Matrix** with expected and actual behaviour, retries or fallback, the buyer-visible result and final state
  for each row: shop timeout, HTTP 429, robots refusal, bot challenge, a changed page with no price, provider timeout,
  invalid model output, insufficient credits, placeholder price, stale snapshot, run deadline, a refresh stopped
  mid-way, the conversation's failures, and the Agentic engine's (rows A1-A5: LebTech down or slow, web search failing, three checker refusals, the 75 s and 120 s limits, a page that will not open; `tests/engine/test_failures.py`) ([Failure Matrix](../design/failures.md),
  `tests/reading/test_failure_matrix.py`).
- **Harder variations, final state verified.** For the Agentic engine: a timeout after tools have spent money, then "try again" (each call booked once, no card, the next turn works). For Scout: a provider that times out after part of the work (each model call booked
  once in the ledger, no zero and no duplicate) and a catalogue refresh killed mid-shop (each listing once, the last good
  snapshot unchanged). Two sub-cases failed when first written and were fixed (#408, #409)
  ([harder variations](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/failure-matrix.md#harder-variation-1-the-provider-times-out-after-partial-success)).

## 10. Security and human control

**Claim.** The threats that matter are linked to controls in code, attacks are tested with safe fixtures, and the
records show the protected action stayed blocked while honest use still works.

**Evidence.**
- **Threat model.** Trust boundaries, assets and protected actions (no purchase, no account, no address; reading only
  reviewed shops; spending only within the ledger), each threat linked to the code that stops it and its tests
  ([threat model](../design/security.md)), including the Agentic engine's new surfaces: web search results, LebTech data and
  pages outside the directory (threats T30-T39 with an attack test, an honest twin and a load-bearing check each in [`tests/engine/test_threats.py`](../../tests/engine/test_threats.py). These tests found three real gaps, all fixed on 5 Dec after the evaluation: a number quoted from a review could pass as the checked price; a seller outside the directory could become the recommendation; and a failed web search could use up the turn's money).
- **Tests on safe fixtures.** Injected shop text, buyer links to internal addresses (`127.0.0.1`, `169.254.169.254`,
  `file:`), robots-refused and cart paths, sellers outside the directory, spend past the ledger limit, cross-site
  posts. Each attack test checks the saved record and the state outside the run (requests that reached the shops,
  the ledger); each has an honest twin that must still work; and switching each control off makes its attack test
  fail ([`tests/test_security_threats.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/tests/test_security_threats.py), [how the tests check](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/threat-model.md#how-the-tests-check)).
- **Residual risks** are listed with what would reduce them ([residual risks](../design/security.md#residual-risks)).

## 11. Error analysis and regression

**Claim.** We grouped failures by what they cost the buyer, told agent mistakes from tool and data faults, tested a
cause and its fix on new cases, and report what still fails.

**Evidence.**
- **Every non-PASS holdout answer** grouped by consequence and by fault (agent, tool or reader, shop data, request
  ambiguity, grading dossier), with the record lines ([error analysis](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/error-analysis.md)).
- **A cause tested on more cases.** Stock claims that the page contradicted: fixed, re-run on 72 development runs and a
  sealed set of 16, where the first fix's false positive appeared and was corrected
  ([error analysis](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/error-analysis.md#3-top-group-1-cause-a-stock-claim-that-the-page-text-contradicts)); each fix
  has a regression test that fails on the commit before it.
- **From Scout's failures to the Agentic engine.** In the sealed comparison Scout's failures came from its own flow (a
  typed loosening never applied, one action per message, fixed wording such as "before VAT"). The Agentic engine was
  built to remove those causes and tested on 45 new sealed requests over two stages. Over both stages the Agentic engine had four answers that were not safe, all about condition: twice it said a page did not state the condition when it said "new" (agent mistakes), and twice it said "new" where the grading reader saw no condition (the two page readers disagree: a tool or data fault); one of those also missed a buyer's stylus requirement (an agent mistake)
  ([error analysis](error-analysis.md)).

## 12. Engineering quality

**Claim.** The code is split by responsibility, configured outside the code, documented, and guarded by tests that
catch a broken contract.

**Evidence.**
- **Structure and route.** Components, configuration, dependencies and the buyer's route through the task
  ([architecture](../design/architecture.md)); the page's API with examples ([TechScout page API](../design/page-api.md)).
- **Tests.** About 3,300 offline tests on synthetic shops and scripted models; CI runs them on SQLite and on Postgres,
  builds the Docker image and checks the shop admission contract on every pull request, and merging needs all of them
  green ([`ci.yml`](../../.github/workflows/ci.yml)).
- **A broken contract caught.** Changing money to a float, or claiming "new" without evidence, each fails a targeted
  test, while the valid workflows still complete ([broken-contract demonstration](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/architecture.md#broken-contract-demonstration)).
- **Practices with real incidents behind them** (a CI gate that caught a Windows-only regression, the evaluation lock,
  the shared ledger, health alerts): [engineering practices](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/engineering-bonus.md).

## 13. Reproducibility

**Claim.** Anyone can rebuild the main tables and run a failure case from the repository, without keys.

**Evidence.**
- [Reproduce](reproduce.md): setup on a clean machine, the test command, and
  `python eval/reproduce.py`, which rebuilds the headline tables from the committed records, grades and sealed files and
  compares them byte for byte with the committed ones (tolerance 0, the computation is deterministic):
  every check matches (the holdout tables, the threshold and paired test, the live check, the second pass and strict re-score, the cost tables, the sealed comparison, and the stage 1 and stage 2 tables and test). `python eval/reproduce.py --failure` runs a Failure Matrix row and prints what the buyer sees.
- The version is the tag `v1.0-course`; each evaluation's run lock names its code commit and catalogue snapshot.

## Key decisions

| Decision | Why | Record |
| --- | --- | --- |
| Compare listed prices, without VAT or delivery (28 Nov) | Shops rarely publish delivery fees or VAT; every earlier design produced zero verified delivered totals | [design history](../design/history.md#5-buyer-contract-v2-28-nov-a-scope-change) |
| "The model proposes; code decides what is true" | In the four-variant comparison every misleading statement was in text a model wrote, none in facts code wrote; later misleading answers were also model claims (an unsupported spec, "new" for an open-box unit) | [agentic design](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/agentic-design.md) |
| Choose Scout Loop over Scout Orchestrator (1 Dec) | Ahead in both passes, faster, fewer misleading answers; the lead was not significant and we said so | [design choice](../../results/2-first-engine-test/data/notes/report.md#4-design-choice-a) |
| Only reviewed shops, admitted by a contract in code | The answer can only be as good as the shops behind it; no person's judgment admits a shop | [shop admission](../operations/shop-admission.md) |
| A conversation, not one search (2 Dec) | Buyers refine; the comparison products are all conversational | [conversation design](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/conversation-design.md) |
| Compare with the same model alone (2 Dec) | The fair test of whether TechScout adds anything beyond its model | [#610 protocol](../../results/4-against-chatgpt-and-claude/data/notes/PROTOCOL.md) |
| Let the model run the turn, check the output (4 Dec) | Scout's input guards caused its failures in #610 | [Agentic engine](../../app/engine/README.md) |
| Keep the Agentic engine on the page (5 Dec) | Stage 2, decided after the results; the claim test itself was fixed before the run | [decision log](../decisions.md) |

All decisions, with who made them and what they affected: [decision log](../decisions.md).

## Limitations

- **Small samples.** 20 holdout and 30 stage 2 requests: ranges are wide, and a two-request difference is noise.
- **Model graders.** Verdicts come from model graders; a person's blind check agreed on the sealed comparison, but the
  grader error rate is not zero.
- **Safe versus PASS.** Stage 2's claim measure was chosen after stage 1; strict PASS is shown next to it.
- **No identity check in the Agentic engine.** Code checks prices, quotes, limits and claims, not that the variant is
  the exact one; cards never say "Exact match".
- **Prices drift.** Answers reflect the pages at the time of the turn.
- **Coverage.** Shops with a website only; no voice or photo input; five product categories.
- **Unequal conditions** between arms are listed in [section 4](#4-baseline-and-test-design).

## What would change our conclusion

| If we saw | We would conclude |
| --- | --- |
| A rerun of stage 2's tables that does not match ([`eval/reproduce.py`](../../eval/reproduce.py)) | The result is not reproducible as stated |
| On new sealed requests, GPT-6.2 Sol alone as safe as the Agentic engine | The design adds little beyond its model; the stage 2 lead was luck or set-specific |
| Wrong claims from the Agentic engine on live pages that its checks missed | The output checks are not enough; buyers must review every answer |
| Strict PASS far below safe for the Agentic engine | **Partly observed:** 15 strict PASS against 28 safe, and on strict PASS it is not shown better than GPT-6.2 Sol alone. Its advantage is in not saying wrong things and in staying safe when it cannot answer fully, not in answering fully more often |
