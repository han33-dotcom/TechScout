# Agentic design: what the agent decides, what code checks and what people approve

> **History.** This describes Scout, our first engine. Its code left `main` on 29 Dec 2026 and is at the
> [`v1.0-course`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/app/scout) tag; the engine in use is the [Agentic engine](../app/engine/README.md).

This is the write-up for [#385](https://github.com/han33-dotcom/TechScout/issues/385). It
says where the scout's model chooses the next step, what code enforces whatever the model says, and what only a
person may approve. It then shows, with committed run records, that simpler designs were tested on the same
requests, traces one model decision that changed an answer, and explains why the boundary sits where it does.

Everything here comes from committed files. No model was called and no shop page was read to write it. The scout
code was not changed. The holdout-20 expectations were read only after every scored run had finished ([#289](https://github.com/han33-dotcom/TechScout/issues/289), [#308](https://github.com/han33-dotcom/TechScout/issues/308)).

Sources, by section:

| Section | Records |
|---|---|
| 1. Boundary | `app/scout` at main `467cf65`; [scout design](scout-agent.md); [admission contract](shop-admission.md#the-contract-version-2-402); [evaluation lock](shared-accounting.md#evaluation-lock-324) |
| 2. Rules alone | [rules-only analysis](rules-baseline-analysis.md) ([#383](https://github.com/han33-dotcom/TechScout/issues/383)); captures in [`acceptance/scout/eval-289/rules-baseline/`](../acceptance/scout/eval-289/rules-baseline/) |
| 3. Simpler designs | [design comparison (#272) results](../acceptance/scout/eval-20/results.md#totals), [design comparison (#272) blind re-grade](../acceptance/scout/eval-20/regrade-blind/summary.md), [holdout and design-choice report (#289, #308)](../acceptance/scout/eval-289/report.md), [pass 1 tables](../acceptance/scout/eval-289/grades/tables.md), [pass 2 tables](../acceptance/scout/eval-289/second-pass/tables.md) |
| 4. Traced decision | [`acceptance/scout/eval-289/runs/sol62.jsonl.gz`](../acceptance/scout/eval-289/runs/), [`second-pass/runs/sol62.jsonl.gz`](../acceptance/scout/eval-289/second-pass/runs/), grades in [`grades/grades.json`](../acceptance/scout/eval-289/grades/grades.json) and [`second-pass/grades/grades.json`](../acceptance/scout/eval-289/second-pass/grades/grades.json) |
| 5. Why the boundary | the above, [traces walkthrough](traces.md) ([#387](https://github.com/han33-dotcom/TechScout/issues/387)), [after-fixes check on the #481 set](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/after-fixes-481/README.md), PRs [#485](https://github.com/han33-dotcom/TechScout/issues/485), [#513](https://github.com/han33-dotcom/TechScout/issues/513), [#514](https://github.com/han33-dotcom/TechScout/issues/514), [#516](https://github.com/han33-dotcom/TechScout/issues/516) |

## 1. The boundary

The scout ([design](scout-agent.md)) is one model calling tools in a loop: Scout Loop (design A), `ScoutAgent.run` in
[`app/scout/agent.py:231`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py). Each turn the model either asks for tools (search, open,
read, shop info) or gives a final answer. Code runs the tools, keeps every page it read as an observation with a
time and SHA-256, and after the model's final answer decides what the buyer is told is true.

**The model proposes; code decides.** The model's final answer is a *proposal*: offers that cite an observation
and a variant, a claimed identity and condition, requirement quotes and a summary. `check_offers`
([`verify.py:428`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py)) then rebuilds each offer from the shop's own data read in this run.
What the model claimed is kept in the record as `proposed`; what code decided is `offers`.

### Agent decisions (the model chooses)

| Decision | Where it happens | What code still constrains |
|---|---|---|
| **Interpret the request**: exact model, pasted link or needs; which hard requirements; the buyer's language | the system prompt's "HOW TO WORK", step 1 ([`agent.py:62`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py)); returned as `request_kind`, `requirements`, `budget_max_usd` | a stated ceiling is read again by code (`hard_budget`, [`verify.py:326`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py)); used/open-box opt-in is read by code (`accepts_used`, [`verify.py:178`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py)) |
| **Plan searches**: which models to look for on a needs request, which spellings, model codes and condition words | turn 1 of the loop ([`agent.py:285`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py)); `Step.calls` | at most 6 calls a turn and 7 turns ([`agent.py:169`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py)); the search covers only the shop directory |
| **Choose which listings to open** and when to read a page again | later turns: `open`, `read` | only directory hosts are read (`OUT_OF_DIRECTORY`, [`tools.py:143`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/tools.py)); robots, pacing and caps (below) |
| **Judge matches**: is this listing the exact product, a near alternative or something different; does it meet each requirement | `OfferClaim.identity`, `requirements` in the final answer ([`verify.py:45`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py)) | code downgrades "exact" on a model-code or tier conflict (`identity_conflicts`, [`verify.py:347`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py)) and turns any "met" without a quote found in that variant's own data into "unknown" ([`verify.py:556`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py)) |
| **Ask to clarify** | `status: "clarify"` with one question, decided before searching for a needs request with no use and no budget (prompt, [`agent.py:131`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py)) | when the model asks, code drops any offers so picks are never shown beside the question ([`agent.py:350`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py)) |
| **Write the reply** in the buyer's language and style | `final.message` | the summary claim check can replace it (below) |

Scout Orchestrator (design C, [`app/scout/pipeline.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/pipeline.py)) splits the same decisions across an
orchestrator, a search agent and verifier agents, with more of the flow fixed in code (section 4 shows where that
mattered).

### Code checks (deterministic, whatever the model says)

| Check | What it enforces | Code | Tests |
|---|---|---|---|
| **Evidence binding** | an offer must cite an observation read in *this* run and a variant of it, or it is dropped; price, currency and stock come from that variant's shop data, never from the model; a page without structured data needs a price quote found in the capture | [`verify.py:446-497`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py), `contains_quote` [`evidence.py:75`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/evidence.py) | `tests/test_scout_contract.py`, `tests/test_tool_contracts.py` |
| **Price verification** | placeholder and outlier prices are never "verified": an absolute floor of USD 1, per-category floors, the same product at other shops, every other offer in the run ([#283](https://github.com/han33-dotcom/TechScout/issues/283)) | `flag_price_outliers` [`verify.py:726`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py) | `test_a_placeholder_price_under_one_dollar_is_never_verified` in `tests/test_scout_contract.py` |
| **Stock verification** | pre-order markers and page wording that contradicts a structured "in stock" make stock unconfirmed ([#474](https://github.com/han33-dotcom/TechScout/issues/474)); since [#513](https://github.com/han33-dotcom/TechScout/issues/513) only **visible** page text counts, and a visible "in stock" against a structured "sold out" is also left unresolved | `preorder_marker`, `stock_doubt`, `stock_said_in` [`verify.py:884-980`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py); `visible_text` [`pages.py:180`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/pages.py) | `tests/test_scout_stock_visibility.py`, `tests/test_scout_evidence_conflicts.py` |
| **Condition verification** | used, open-box and refurbished markers in the listing or its description win over the model; "new" needs a quote that says so in that variant's own data or the same shop's page; otherwise "unknown" with the gap named; non-new offers count only with the buyer's opt-in | [`verify.py:512-536`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py), [`verify.py:640`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py) | `tests/test_scout_evidence_conflicts.py` ([#473](https://github.com/han33-dotcom/TechScout/issues/473) open box) |
| **Decimal money** | every price, ceiling and floor is a `Decimal`; an unknown price stays `None` and is shown as "no price published", never as zero | `dec` [`verify.py:230`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py), `CheckedOffer` [`verify.py:81`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py) | `tests/test_scout_contract.py` |
| **Budget ceilings** | "under" and "up to" are hard: an offer over the stated maximum is rejected; "around" is a preference, and code adds a note when a pick goes over it | [`verify.py:653-659`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py); `budget_overshoot_note` [`picks.py:93`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/picks.py) | `tests/test_scout_contract.py` |
| **Robots, bot challenges and workload limits** | robots.txt read once per host per run and obeyed, including redirects; a bot challenge is never bypassed; 0.35 s pacing per host, at most 40 requests per host and 220 per run | `SafeWeb.get` [`web.py:223-245`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/web.py), caps [`web.py:206`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/web.py) and [`web.py:335-340`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/web.py), `BOT_CHALLENGE` [`web.py:494`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/web.py) | `tests/test_security_threats.py` |
| **Spend ceilings** | every model call is reserved and settled in the shared ledger; a denied reservation ends the run | `budget_factory` [`agent.py:244`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py); [shared accounting](shared-accounting.md) | ledger tests |
| **Summary claim check** ([#414](https://github.com/han33-dotcom/TechScout/issues/414), [#476](https://github.com/han33-dotcom/TechScout/issues/476), [#514](https://github.com/han33-dotcom/TechScout/issues/514)) | stock, condition, identity, price-rank, spec, connectivity and feature words in the model's summary must be supported by the checked offers; amounts must be verified prices; if not, code writes the reply from the checked offers. Since [#514](https://github.com/han33-dotcom/TechScout/issues/514) the buyer's own words ("for my MacBook Air", "not the 165Hz version") are exempt unless an offer conflicts, and the code-written reply keeps two-item, sort and substitute answers | `unsupported_amounts` [`agent.py:512`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py), `unsupported_claims` [`claims.py:251`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/claims.py), `deterministic_message` [`agent.py:590`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py) | `tests/test_scout_summary_claims.py`, `tests/test_scout_summary_claims_e2e.py`, `tests/test_scout_summary_buyer_terms.py` |
| **Scope gate** ([#516](https://github.com/han33-dotcom/TechScout/issues/516)) | before any model call, code decides whether the request is about the five categories; a product outside them gets a plain code reply and no search; delivery, order, payment and reservation asks are declined; offers outside the categories are never picks | `scope.classify` [`scope.py:230`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/scope.py), called at [`agent.py:237`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py); `reject_outside` [`scope.py:407`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/scope.py) | `tests/test_scout_scope.py` |
| **Pick limit** | a needs request shows at most three picks, each with a reason; the rest are other options ([#477](https://github.com/han33-dotcom/TechScout/issues/477)) | `limit_picks` [`picks.py:57`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/picks.py) | `tests/test_scout_contract.py` |

### Human authority (only a person may do it)

| Authority | Who | How it is enforced |
|---|---|---|
| **Buying** | the buyer, on the retailer's own site | the scout has no checkout, cart, payment, reservation or account tool; the prompt says so ([`agent.py:62`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py)); scope gate declines order and payment asks |
| **Admitting a shop** to the [shop directory](shop-directory.md) (`catalog.shops`) | the contract in code, through the Shop discovery and Shop trial workflows; the team, through the Shop decision workflow | the [admission contract](shop-admission.md#the-contract-version-2-402) is checked by code (`app/scout/admission.py`): a pass goes on trial and a clean first full read takes it live; a failed or unclear check goes to a `shop-review` issue that any team member may approve (waivable checks only; the contract is re-run in code) or reject with the Shop decision workflow, which records their login in the append-only history. No pull request changes the directory. The agent never adds a shop. |
| **The evaluation lock** | the team | while a lock is active no catalogue refresh or publish runs and the snapshot stays pinned ([evaluation lock](shared-accounting.md#evaluation-lock-324)); no scout, prompt or directory change and no tuning on eval-20 or holdout-20 during it ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) |
| **Loosening the buyer's list in a conversation** | the buyer | a one-tap yes to Scout's question; code never loosens from typed words (section 6) |
| **Design and integration decisions** | the team | Scout Loop over Scout Orchestrator was Hasan's decision on 1 Dec ([report](../acceptance/scout/eval-289/report.md#4-design-choice-a)); on 1 Dec the team also decided to integrate: the hosted TechScout page is the product buyers and graders use, and the retired flow's buyer API is not extended ([`AGENTS.md`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/AGENTS.md#project-and-architecture), [decision log](decisions.md)); switching conversation search on for buyers is the team's decision too ([#593](https://github.com/han33-dotcom/TechScout/issues/593)) |

## 2. Why rules alone struggle

The rules-only baseline ([#383](https://github.com/han33-dotcom/TechScout/issues/383), [`eval/rules_baseline.py`](../eval/rules_baseline.py)) answers the same
requests from the same pinned catalogue snapshot with no model: it matches request words to listing titles and
returns the cheapest match. On holdout-20 it got **0 PASS, 1 PARTIAL and 19 FAIL**, against 17 and 15 PASS for
Scout Loop and Scout Orchestrator ([`grades/tables.md`](../acceptance/scout/eval-289/grades/tables.md#holdout-20-fresh-the-headline)).
The full analysis is in [rules-baseline-analysis.md](rules-baseline-analysis.md). Five concrete requests:

| Request | What the rules returned | Why a rule could not do better |
|---|---|---|
| **H04** "I edit videos for YouTube. I need a new laptop around $1,500." | a **USD 0.33 paper notebook** at AntoineOnline: `notebook` is a laptop category word, and 12,400 listings matched | a need ("for video editing") has to become product attributes (GPU, RAM, screen). Both TechScout runs answered with laptops. |
| **H17** "the new Dell SE2425H 24-inch monitor … at least two shops" | iSolved's **Dell SE2425HM**, one shop: `se2425h` is contained in `se2425hm` | variant identity is not substring matching; the pass rule names the SE2425HM as not a match. Both TechScout runs passed. |
| **H01** "adesh ha2 el Samsung Galaxy S25 Ultra 256 jdid?" (Arabizi) | "No offer", in English: `ha2` ("price") contains a digit and became a required model word | Arabizi and Arabic are read as tokens. H19 (`se3r`) failed the same way; H08 (Arabic script) lost every word. TechScout passed H01 and H19 in both designs. |
| **H10** "I want good headphones" and **H16** "Can you recommend a tablet?" | a USD 1 headset-jack adapter and a USD 1 universal cover | rules cannot ask a question. The rules asked 0 of the 3 needed clarifications; each TechScout design asked 3 of 3. |
| **E09** (eval-20) gaming laptop with an RTX 4060, up to USD 1,200 | a Lenovo Legion 5 at **USD 5.19**, IT Promax's placeholder price | "cheapest match" actively selects the worst data in the catalogue. |

The common cause: the rules can honour a budget ceiling and the opt-in to used offers (no rules answer broke
either), but they cannot read what a buyer needs, tell an accessory from the product, tell variants apart, read
Arabic or Arabizi, ask, or say a product does not exist. More rules would chase each case separately, and these
are open-ended language problems. That is why interpreting, planning, choosing and judging sit with the model.

The rules even found the right listing sometimes. On **H02** they returned Technodel's used iPhone 13 128 GB at
USD 280, the same listing Scout Loop chose in section 4. They still failed, with no evidence and no reasons. Finding
a listing is only part of an answer a buyer can trust.

## 3. Simpler designs on the same cases

Three comparisons, each on one fixed request set, graded with one rubric.

| Design | What makes it simpler | Where the model is |
|---|---|---|
| Rules-only ([#383](https://github.com/han33-dotcom/TechScout/issues/383)) | no model at all | nowhere |
| **Scout Pipeline (B)** ([#272](https://github.com/han33-dotcom/TechScout/issues/272), retired) | code runs a fixed sequence: plan → search → code picks the leads → open → verify → template reply | a planner and verifier calls only |
| **Scout Orchestrator (C)** ([#272](https://github.com/han33-dotcom/TechScout/issues/272), [#289](https://github.com/han33-dotcom/TechScout/issues/289)) | an orchestrator delegates to a search agent and verifier agents; code fixes the order of stages and ranks leads | several narrow agents |
| **Scout Loop (A)** (chosen) | one model chooses every next step | one agent, all decisions in section 1 |

Every design shares the same code checker (`check_offers`), so the comparisons measure the decision side.

### Rules-only against A and C, holdout-20 (#383, #289)

| Arm | PASS | PARTIAL | FAIL | Misleading |
|---|---:|---:|---:|---:|
| Scout Loop (A), pass 1 (scored) | **17** | 2 | 1 | 1 |
| Scout Orchestrator (C), pass 1 (scored) | 15 | 3 | 2 | 2 |
| Rules-only | **0** | 1 | 19 | 16 (upper bound) |

Source: [`acceptance/scout/eval-289/grades/tables.md`](../acceptance/scout/eval-289/grades/tables.md#holdout-20-fresh-the-headline),
also in the [report's headline table](../acceptance/scout/eval-289/report.md#1-headline-holdout-20). The rules'
misleading count is an upper bound, because its captures carry no evidence for the graders to check
([analysis, caveat](rules-baseline-analysis.md#caveat-the-misleading-counts-are-upper-bounds)). On eval-20
(contaminated), the rules again scored 0, against Scout Loop's 19 and Scout Orchestrator's 15 (same table).

### Pipeline B against A and C, the same 20 requests (#272)

The 20 eval-20 requests, each run once per design and model on 28-29 Nov, 120 runs.

| Model | Design | PASS (original grades) | Misleading | PASS (blind re-grade) | Misleading (blind) | Spend USD | Median s |
|---|---|---:|---:|---:|---:|---:|---:|
| GPT-6.2 Sol | **Scout Loop (A)** | **16** | 0 | **18** | 0 | 2.58 | 48.7 |
| GPT-6.2 Sol | **Scout Pipeline (B)** | 5 | 2 | 7 | 5 | 0.64 | 24.6 |
| GPT-6.2 Sol | **Scout Orchestrator (C)** | 11 | 0 | 12 | 2 | 0.65 | 41.4 |
| Sonnet 5.5 | Scout Loop (A) | 7 | 0 | 10 | 0 | 2.99 | 41.8 |
| Sonnet 5.5 | Scout Pipeline (B) | 7 | 4 | 5 | 4 | 0.61 | 22.6 |
| Sonnet 5.5 | Scout Orchestrator (C) | 7 | 2 | 10 | 2 | 0.67 | 37.1 |

Sources: original grades, spend and time in [`acceptance/scout/eval-20/results.md`](../acceptance/scout/eval-20/results.md#totals);
blind re-grade in [`acceptance/scout/eval-20/regrade-blind/summary.md`](../acceptance/scout/eval-20/regrade-blind/summary.md).
The original and blind verdicts agree on 71.7 % of answers (κ 0.546,
[comparison](../acceptance/scout/eval-20/regrade-blind/comparison.md)).

Scout Pipeline was about four times cheaper and twice as fast as Scout Loop, but on GPT-6.2 Sol it passed 5 (or 7) of 20 against Scout Loop's 16
(or 18). It also had the most misleading answers of the three designs in all four gradings (both models, original
and blind). Its failures were
where code had taken a decision from the model: code picked which leads to open, and the Scout Pipeline verifier was only asked
"same product?", so nothing in its task asked it to doubt a USD 5.19 laptop ([traces](traces.md#failure-trace-design-b-pipeline-sol-62-e09-graded-fail-misleading)).
Scout Pipeline was retired after the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) and never ran on holdout-20, so this comparison is on eval-20 only.

### A against C, holdout-20, two passes (#289, #308)

| | Scout Loop (A) PASS | Scout Orchestrator (C) PASS | Scout Loop (A) misleading | Scout Orchestrator (C) misleading |
|---|---:|---:|---:|---:|
| Pass 1 (scored, 30 Nov) | **17** | 15 | 1 | 2 |
| Pass 2 (repeat, same lock and snapshot, design order reversed) | **16** | 14 | 2 | 2 |
| Both passes | **33/40** | 29/40 | 3 | 4 |

Sources: [`acceptance/scout/eval-289/report.md`](../acceptance/scout/eval-289/report.md#1-headline-holdout-20),
[`grades/tables.md`](../acceptance/scout/eval-289/grades/tables.md),
[`second-pass/tables.md`](../acceptance/scout/eval-289/second-pass/tables.md). Cost per holdout run: Scout Loop USD
0.083, Scout Orchestrator USD 0.050 ([report, section 2](../acceptance/scout/eval-289/report.md#2-grader-agreement-and-cost)).

**Scout Loop's lead is consistent but not statistically significant**: over the 40 paired runs, Scout Loop alone passed 10 and Scout Orchestrator
alone 6, exact McNemar p = 0.45 ([report, design choice](../acceptance/scout/eval-289/report.md#4-design-choice-a)). The
difference is two answers a pass, inside the grader agreement margin of about 2.8 answers. **Neither design met the
pre-registered threshold**: both had misleading answers on holdout-20 (threshold rule T1), and Scout Orchestrator also failed T4. Scout Loop was chosen on
the consistent lead, its speed and its lower misleading count. Scout Orchestrator costs about 40 % less per run.

## 4. One traced decision that changed an outcome: H02

**Request H02** (holdout-20): *"Used or open box is fine. What's the cheapest iPhone 13 with 128 GB?"* The buyer
opts in to used and open-box offers and asks for the cheapest.

Both designs ran on the same locked code (`6a14f7c`), model (GPT-6.2 Sol, medium) and pinned catalogue snapshot
(`20261130T105604Z-20de33`), about a minute apart in pass 1 and again in pass 2. The same Technodel listing,
"Apple iPhone 13 128gb Green USED" at **USD 280**, was in the index for both.

| | Pass 1 | Pass 2 |
|---|---|---|
| **Scout Loop (A)** | **PASS**: Technodel USD 280 used, plus three more in-stock used and open-box offers | **PASS**, the same answer |
| **Scout Orchestrator (C)** | **PARTIAL**, `found_not_opened`: "cheapest" is MT Store at USD 350 | **FAIL, misleading**: the same USD 350 answer |

### The decision

**Scout Loop, turn 1: the model planned searches from the buyer's opt-in.** Its note reads *"Search for the
standard iPhone 13 with 128 GB, including used and open-box listings."* It sent five searches at once:

```
search iPhone 13 128GB
search iPhone 13 128GB used
search iPhone 13 open box
search iPhone 13 pre owned
search iPhone 13 128 GB
```

The strongest hits of each search come back already opened. The top hit for `iPhone 13 128GB used` was the
Technodel USD 280 listing, read as observation **P5** (`schema_org_jsonld`, 14:45:37 UTC, sha256 `c8bb9f7a615d`,
condition `UsedCondition`). `iPhone 13 open box` brought Technodel's open-box unit at USD 325 (P3) and Mobileleb's
at USD 395 (P4).

**Turn 2: the model chose to open less obvious listings.** Its note: *"Verify the Classic Phones variant behind
the series price and check the other low-priced used listings for 128 GB."* It opened three more used listings:
Classic Phones' "Used iphone 13 series phones" (whose series price hides which variant costs what), ITWorks'
used iPhone 13 and IT Promax's used iPhone 13.

**Turn 3: final answer.** The model proposed P5, P3, P15 (Classic Phones), P4 and P13 (Tech Zone, out of stock).
The checker then decided: Technodel USD 280, **exact, condition used, in stock, VERIFIED**, with the downgrade
`listing says "USED"` taken from the listing, not from the model. Used offers count because code read the opt-in
(`accepts_used`). The reply:

> The cheapest in-stock iPhone 13 (128 GB) I found is **$280.00 at Technodel**. It's green and used.

3 model calls, 8 tool calls, 27 retailer requests, USD 0.085, 37.4 s.

### The arm that did not make it

**Scout Orchestrator** split the same work. Its orchestrator's brief did say *"Include new, used, and open-box units and
rank in-stock offers by lowest listed price."* But:

1. The **search agent wrote four queries with no condition word**: `iPhone 13`, `iPhone 13 128GB`,
   `iPhone 13 128 GB`, `Apple iPhone 13` (pass 2: the first three only).
2. The Technodel USD 280 listing was still among the hits, at rank 4 for three of the four queries in the run
   record's `searches`. But Scout Orchestrator's **code** orders leads with every title marked used *after* every other lead,
   whatever the buyer opted in to ([`pipeline.py:497-500`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/pipeline.py), unchanged since the lock),
   and shows the search agent at most 40 of the strong leads.
3. The **search agent chose 6 of 60 strong leads** from 5 shops (`stage: choose`), none of them used or open box.
   Its prompt tells it to skip used listings "unless the buyer asked for them"; this buyer had.
4. The verifier agents judged the six they were given. The checker verified MT Store USD 350 (condition not
   stated), Mobileleb USD 505 and Beirutic USD 600. The reply said *"The cheapest priced iPhone 13 (128 GB) I found
   is $350.00 at MT Store"*.

6 model calls, 6 tool calls, 11 retailer requests, USD 0.036, 41.0 s.

The record does not keep the full lead list, so it cannot show whether the used leads were among the 40 the search
agent saw. Either way, Scout Orchestrator's miss came from a fixed code ordering plus a narrow agent's pick, where Scout Loop's model read
the opt-in and planned for it.

### Why it is the decision that changed the outcome

- Same request, code, model, snapshot and checker. The listing that decides the answer was in both designs' search
  index.
- Scout Loop read it because its model chose a `used` query and then chose to open more used listings. Scout Orchestrator never read it.
- Grader notes: Scout Orchestrator pass 1 *"cheaper qualifying listings — such as Technodel's used 128 GB at $280 and open-box 128
  GB at $325 — … were never opened"*; Scout Orchestrator pass 2 *"none of these cheaper hits were opened"*, graded misleading
  because the reply calls USD 350 the cheapest. Scout Loop passed both times.
- It happened in both passes, so it is not run noise. H11 shows the same pattern for Scout Orchestrator in both passes (an exact
  S24 FE listing in the hits never opened, `found_not_opened`).
- The rules-only arm also returned the USD 280 listing for H02, by taking the cheapest word match, and failed for
  no evidence and no reasons (section 2). Scout Loop's answer is the one that both finds it and proves it.

Reproduce the two traces:

```powershell
python eval/trace_view.py acceptance/scout/eval-289/runs/sol62.jsonl.gz A H02
python eval/trace_view.py acceptance/scout/eval-289/runs/sol62.jsonl.gz C H02
python eval/trace_view.py acceptance/scout/eval-289/second-pass/runs/sol62.jsonl.gz A H02
python eval/trace_view.py acceptance/scout/eval-289/second-pass/runs/sol62.jsonl.gz C H02
```

## 5. Why the boundary sits where it does

**The model gets the open-ended decisions.** Interpreting a need, planning searches, choosing which listings are
worth a read, judging a match and asking a question are language and judgement problems. Sections 2 and 3 show
what happens when code takes them: rules score 0 of 20, and Scout Pipeline, where code chose the leads and the verifier was
asked only "same product?", scored 5 of 20 on GPT-6.2 Sol. Section 4 shows a fixed code ordering in Scout Orchestrator pushing the
right listing down for a buyer who had opted in.

**Code gets every statement of fact the buyer will rely on.** Price, stock, condition, identity and "cheapest"
have a source: the shop's data read in this run. Code can check them against that source every time, the same way,
offline in tests, with the observation's time and hash in the record. A model cannot be audited that way, and it
errs in both directions. So the model may propose, and only what code can bind to evidence is shown as confirmed.

**People keep what has consequences outside a run**: spending the buyer's money, admitting a shop, and freezing an
evaluation.

### A real example the verifier caught

**H04 in the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)), Scout Orchestrator, both passes**: *"I edit videos for YouTube. I need a new laptop around $1,500."* Scout Orchestrator's model
proposed IT Promax's "Laptop Lenovo LOQ 15IRX9 – i7-14700HX – 16GB – 1TB – RTX4060" (P4) as a near match,
`condition new` (quote `"CONDITION: BRAND-NEW."`), at the listed **USD 10.00**. Its own reason added that "the
listed $10 price needs verification", but it still proposed the offer. The checker made that doubt binding:

```
ALTERNATIVE  IT Promax: USD 10.00, near, condition new, in stock -> not verified
    gap: the price is far below every other offer found (typically USD 1400.00); it may be a placeholder or a different item
    gap: USD 10.00 is not a believable price for this product; it may be a placeholder
```

The reply recommended the Martix ASUS Vivobook Pro 15 at USD 1,400 and the MSI Katana 15 at USD 1,069. The USD 10
listing appeared only as an alternative with its doubt named, never as confirmed. (Pass 2 has the same flags, with
"typically USD 1499.00".) `python eval/trace_view.py acceptance/scout/eval-289/runs/sol62.jsonl.gz C H04`

**The same kind of data before the check existed.** In the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272), locked commit `1ca209d`) the checker had no
believable-price test. Scout Pipeline's verifier proposed IT Promax's Legion 5 at **USD 5.19** as a new, exact offer
"below the $1,200 cap", and the checker passed it as `VERIFIED (complete)`. The buyer was told it was a confirmed
offer, graded FAIL and misleading ([trace](traces.md#failure-trace-design-b-pipeline-sol-62-e09-graded-fail-misleading)).
The fix ([#283](https://github.com/han33-dotcom/TechScout/issues/283)) put price doubt in code (`flag_price_outliers`), with a regression test, so it no longer depends on
whether a given model notices. Scout Loop's model had noticed the same page on its own in the design comparison
([success trace](traces.md#success-trace-design-a-agent-loop-sol-62-e09-graded-pass)), which is exactly why that
judgement cannot be left to the model: one model caught it and another did not.

### Where the code checks were wrong, and had to be corrected

The checker is not free. It shares the rules' weakness wherever it reads free text, and the records show it erring
both ways.

- **Under-blocking.** H14 in the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)), Scout Orchestrator, pass 1: a Technodel IdeaPad listing whose description says "Brand New
  Open Box" was shown as `condition: new`, graded misleading. The checker read only the structured condition.
  [#485](https://github.com/han33-dotcom/TechScout/issues/485) ([#473](https://github.com/han33-dotcom/TechScout/issues/473)) made the listing's own description win over a structured "new"; such a listing is now `open_box`
  (`tests/test_scout_evidence_conflicts.py`).
- **Over-blocking, found on the [#481](https://github.com/han33-dotcom/TechScout/issues/481) set.** After the [#365](https://github.com/han33-dotcom/TechScout/issues/365) fixes, Scout Loop ran once on 16 new sealed requests (N01-N16):
  10 PASS, 3 PARTIAL, 3 FAIL, 1 misleading ([after-fixes README (#481)](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/after-fixes-481/README.md#headline)).
  After fixes, on a new set: not comparable with the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)). Two new code checks hurt answers more than they protected
  them on that set:
  - The **[#474](https://github.com/han33-dotcom/TechScout/issues/474) stock-text check** read hidden theme template text. Abed Tahan's pages carry a CSS-hidden "sale
    sold out" badge, and Martix's print "in stock out of stock" with one label hidden. It marked in-stock offers
    "not confirmed" in 7 of 16 runs, and on **N07** the reply told the buyer the page said "Sold out", graded
    **misleading**. The check, not the model, put a false claim in the answer.
  - The **[#414](https://github.com/han33-dotcom/TechScout/issues/414)/#476 summary claim check** rejected the model's summary in **12 of 16** runs, often for repeating the
    buyer's own words ("MacBook Air" became an unsupported spec `"Air"`; "not the 165Hz version" became `"165 Hz"`).
    The code-written replacement lost the two-item, warranty-sort and substitute answers: **N04, N06 and N09 went
    PARTIAL**. The record did not keep the rejected summary, so these could not be replayed exactly.
  - **N16** (PS5 Pro, delivery to Tyre) had no scope check at all and listed consoles as picks.
- **The corrections**, all merged on 1 Dec with offline tests that fail on the old code:
  - **[#513](https://github.com/han33-dotcom/TechScout/issues/513)** ([#511](https://github.com/han33-dotcom/TechScout/issues/511)): the stock check reads only visible page text (`pages.visible_text`), and a visible "in stock"
    against a structured "sold out" is left unresolved, not decided either way (`tests/test_scout_stock_visibility.py`,
    16 tests).
  - **[#514](https://github.com/han33-dotcom/TechScout/issues/514)** ([#512](https://github.com/han33-dotcom/TechScout/issues/512)): the buyer's own spec, connectivity and feature terms are exempt unless a shown offer conflicts;
    stock, condition, identity and price-rank words are never exempt. The code-written reply keeps up to five
    offers, out-of-stock requested items, labelled substitutes and the buyer's sort order
    (`tests/test_scout_summary_buyer_terms.py`, 13 tests, 10 fail on the old code). Its offline estimate on the records of the [#481](https://github.com/han33-dotcom/TechScout/issues/481)
    set: 9 of 16 summaries would still be replaced, down from 12 (PR [#514](https://github.com/han33-dotcom/TechScout/issues/514)).
  - **[#516](https://github.com/han33-dotcom/TechScout/issues/516)** ([#515](https://github.com/han33-dotcom/TechScout/issues/515)): the scope gate in section 1 (`tests/test_scout_scope.py`, 20 tests).

  **None of these corrections has been shown on a scored run yet.** They are tested on synthetic fixtures. No re-run of the [#481](https://github.com/han33-dotcom/TechScout/issues/481)
  set with them is committed at the time of writing.

The lesson we take from it: keep code checks on **facts with a structured source** (price, stock flags, a
condition field, a model code, a ceiling), where code is reliable and the model is not. When a check has to read
free text (a theme's labels, the model's prose), it needs the same context a person would use (what the page shows,
what the buyer said) or it over-blocks. The over-blocking was found by an evaluation on unseen requests and fixed in
code, with tests. It was not hidden by loosening the rule that the model proposes and code decides.

## 6. The boundary in a conversation (added 3 Dec 2026)

Conversation search ([#579](https://github.com/han33-dotcom/TechScout/issues/579),
[design](conversation-design.md)) keeps the boundary of section 1 and adds a list of what the buyer asked for across
turns. It is built and merged on main (checked at `35e63c5`) behind `TECHSCOUT_CONVERSATION`, on on the hosted TechScout page since 3 Dec 2026 ([#593](https://github.com/han33-dotcom/TechScout/issues/593)). The principle is the one this page argues for:
the model reads language, code holds the facts and the buyer's limits, and only the buyer loosens them.

| Who | Decides | Code |
|---|---|---|
| **Agent: the reader** | What a typed message means: its intent, the cards it refers to, the changes it proposes to the list (each with the buyer's quote) and, when unclear, the one thing to ask. One strict model call; it never sees page text and states no facts. | [`conversation_reader.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/conversation_reader.py) |
| **Agent: the search** | As in section 1, for a search a later turn needs. It gets the list's product, use, needs and wishes, and earlier offers only as leads, "not evidence". | [`agent.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py) `CONVERSATION_NOTE` |
| **Agent: the multi-step run** (on `TECHSCOUT_CONVERSATION_TURNS=hybrid`, the default since 3 Dec 2026, for messages that need judgment; on `steps` for every question too; `table` is the fallback) | In which order to re-check shown cards, compare them, search or ask. When it asks, it names only the kind of question; code writes it. A question about shown cards that code's answer fully covers never reaches it on `hybrid` (`conversation_hybrid.py`). | [`conversation_steps.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/conversation_steps.py) |
| **Code: the list** | Whether a proposed change counts: its quote must be in this message and its numbers in the quote. Stricter changes apply at once; every loosening (a higher or no maximum, used items, a rejected offer back, a hard need dropped, the exact model widened, an undo that would loosen) is only asked, with one tap. A yes counts only for the one pending question. | [`conversation.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/conversation.py), [`conversation_words.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/conversation_words.py) |
| **Code: the turn** | Which row of the decision table applies: a scope reply, a question, a fixed reply to a click or thanks, a refine, a code-written answer, a choice, or a search. Rejected offers are left out by id, by brand or model words and by listing page, whatever the model proposes. | [`conversation_turn.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/conversation_turn.py) |
| **Code: the facts** | A card shown again, compared or confirmed is read again in that turn and checked by `check_offers` with the list; answers about shown cards are fixed sentences filled with figures from that read, with no model call. A card reaches the page only after the checker passes it. | [`conversation_recheck.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/conversation_recheck.py), [`conversation_answer.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/conversation_answer.py), [`conversation_cards.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/conversation_cards.py) |
| **Code: the limits** | 30 messages, 8 searches, 600 shop requests and USD 1.50 a conversation; USD 5 a day for the page (10 while it was hosted for grading); one search and two quick turns at once; every model call still in the shared ledger. | [`conversation_api.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/conversation_api.py) |
| **Human: the buyer** | Every loosening of their own list (a one-tap yes), the final choice, and buying on the shop's site. | |
| **Human: the team** | Switching conversation search on for buyers ([#593](https://github.com/han33-dotcom/TechScout/issues/593), after the load check and the gate's go), and every paid test run (Hasan's yes in the session that runs it). | |

**Why the loosening sits with the buyer.** The first design let clear loosening ("I can go to $1200") apply at once.
Four adversarial review rounds of [#629](https://github.com/han33-dotcom/TechScout/pull/629) kept finding typed
messages that word lists in English, Arabic and Arabizi misread as loosening ("I can't go up to $1000", "my friend says
used is fine", "Don't bring the Sony back"); each fix exposed new ones. That is section 2's lesson again: free text is
open-ended, and more rules chase cases. So code stopped judging loosening at all: it asks, and the buyer's tap decides
(decision of 2 Dec in the [decision log](decisions.md); design revision row 13). A stricter misreading costs the
buyer one Undo; a looser one can no longer happen.

**What is evaluated.** The first search of a conversation is today's search, byte for byte (its prompt is pinned by
SHA-256 in `tests/test_scout_conversation.py`): the conversation changes nothing in it, so sections 3 and 4 still
describe that search, at the versions they name, and nothing after it. The conversation itself is
measured only on development material: the reader on the 60 visible messages of its test, 60 / 60 with nothing
loosened ([development runs](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/reader-583/development-runs.md)), and six live development
conversations ([#592](https://github.com/han33-dotcom/TechScout/issues/592)), where no ceiling was lost, no rejected offer came back and no fact was shown without a page read
in that turn, and all six ended well after four fixes made on them
([development conversations](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/reader-583/development-conversations-runs/2026-12-03/README.md)).
After the review of [#592](https://github.com/han33-dotcom/TechScout/issues/592), two of those fixes moved further toward this page's boundary: a new storage size for the
exact model is now asked with one tap ("Switch to iPhone 16 256GB?") instead of applied, and code's reading of "the
first one" fills a reference only when the reader named none, asking when the two disagree. The sealed reader half and the paid
gate ([#591](https://github.com/han33-dotcom/TechScout/issues/591)) have not run, and `steps` mode has no development
conversation yet.

## 7. The Agentic engine: a new boundary, tested on fresh cases (added 5 Dec 2026)

Sections 1 to 6 describe Scout. Since 5 Dec 2026 the TechScout page runs the **Agentic engine**
(`TECHSCOUT_ENGINE=agentic`, [hosted demo](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/hosted-demo.md#conversation-engine-scout-or-the-agentic-experiment)).
Its evaluation is [#614](https://github.com/han33-dotcom/TechScout/issues/614), stages 1 and 2. This section gives its
boundary, why the boundary moved, the simpler designs tested on the same cases, and one traced decision. Sources:
[`app/agentic/README.md`](../app/engine/README.md),
[`app/agentic/verify.py`](../app/engine/verify.py), the
[protocol](../acceptance/scout/agentic-experiment/PROTOCOL.md), the stage 2
[results](../acceptance/scout/agentic-experiment/stage-2/RESULTS.md), the
[strict PASS tables](../acceptance/scout/agentic-experiment/stage-2/strict.md) and the stage 2
[transcripts](../acceptance/scout/agentic-experiment/stage-2/transcripts/).

### The boundary

| Who | Decides | Where |
|---|---|---|
| **Agent** (GPT-6.2 Sol, medium) | The whole turn: what the buyer meant, the changes to their list (each with the buyer's quote), which tools to call and in what order (catalogue search, LebTech's price tools, web search, opening pages, comparing cards), which offers to pick (up to 3) and which to show as "checked, but not a match", the message prose, and whether to ask one question | [`agent.py`](../app/engine/agent.py) |
| **Code: the list** | A list change counts only if its quote is in the buyer's current message and each number is in the quote. A looser change applies at once and is shown with "say undo" | `update_list` in `agent.py` |
| **Code: the draft check** | Every pick rests on a page opened in this turn and every quote is on that page; the price is within 1% of a price the page states, and the page's own price is what the buyer sees; no pick is over the buyer's hard maximum; "in stock" and "new" need the page; a used, refurbished or open-box page is a pick only if the list allows used; a seller outside the directory must show a Lebanese signal; the message says nothing about VAT; every dollar amount is a checked offer's price or the buyer's; numbers with units come from an opened page or the buyer; "cheapest" names the lowest checked price. Failures go back to the agent; after 3 checks, failed picks are dropped. Code writes each offer line (price label, stock, condition, seller) | [`verify.py`](../app/engine/verify.py) (`check`, `_pick`, `_message`, `render`) |
| **Code: limits and reading** | 120 s per message, an answer forced at 75 s, 20 tool calls, 2 web searches, 6 LebTech calls, about USD 0.80 of model calls; every call in the shared ledger. Pages are opened by Scout's reader under robots rules, per-shop limits and the shop directory | `agent.py`, [`app/scout/web.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/web.py) |
| **People: the buyer** | Every change to their own list, by typing it (and "undo"); the final choice; buying on the shop's site | |
| **People: the team** | Which engine the page runs (`TECHSCOUT_ENGINE`); every paid run (Hasan's yes in the session); the shop directory, which changes only through the admission contract | [shop directory](shop-directory.md) |

### Why it moved from Scout's boundary

Scout lets the model plan a search, but code guards what goes in: a reader of the buyer's message, a decision table
for the turn, one-tap questions for every loosening, and fixed sentences. In the sealed comparison
([#610](https://github.com/han33-dotcom/TechScout/issues/610), graded in [#614](https://github.com/han33-dotcom/TechScout/issues/614))
that flow itself caused most failures ([why the experiment was built](../app/engine/README.md#why)):

- **The loosening gate.** A typed "used is fine", "up to $350" or "I meant 512GB" was not applied. A one-tap question
  replaced the whole reply (12 bare questions in 97 replies). Scout broke card rule C2 (change followed) on 5 of
  15 cards.
- **One action per message**, a budget question before any search, and the exact model locked once set.
- **Fixed wording and weak page reading.** "Before VAT" on pages that say VAT is included, a false "not stated", and
  prose that contradicted code's own checks. Scout had a wrong claim on 6 of 18 singles.

So the Agentic engine moves code from the input to the output. The model runs the conversation; code checks every
fact it writes and writes the price labels itself. Section 6 argued the other way for loosening (ask with one tap).
[#610](https://github.com/han33-dotcom/TechScout/issues/610) showed the cost of that: changes the buyer typed were lost. The Agentic engine applies them and offers "undo".
On the fresh cases it kept card rule C2 on 6 of 6 stage 1 cards and 12 of 12 stage 2 cards, and gave no bare
question as an answer (grades in each stage's [`grades.json`](../acceptance/scout/agentic-experiment/stage-2/grades.json)).

### Simpler designs on the same cases (stage 2, 30 new sealed requests)

The closest simpler design is **GPT-6.2 Sol high**: the same model alone in Codex, at high effort, with its own web
search and no code checks. The other arms are other models in their own apps and LebTech's advisor. All six answered
the same 30 requests on the same day and were graded blind in one pool.

| Arm | Safe (PASS or PARTIAL) | Strict PASS, unverified not good / good | Items with a wrong claim |
|---|---|---|---|
| **Agentic engine** | **28/30** | **15/30 / 14/30** | **1/30** |
| GPT-6.2 Sol high (same model alone) | 20/30 | 7/30 / 9/30 | 8/30 |
| GPT-6.1 Terra high | 17/30 | 5/30 / 5/30 | 13/30 |
| GPT-6 Luna high | 17/30 | 7/30 / 7/30 | 13/30 |
| Claude Fable 5.2 high | 9/30 | 1/30 / 1/30 | 20/30 |
| LebTech Volt | 5/30 | 3/30 / 3/30 | 1/30 |

- **On "safe"**, the measure fixed in Amendment 7, the Agentic engine is better than all five, both ways of counting.
  Against the same model alone: 9 items only the Agentic engine was safe on, 1 the other way, Holm p 0.0215,
  difference +27% (+10% to +47%).
- **On strict PASS**, which is not the pre-registered measure, the same test holds only against Claude and LebTech,
  both ways. Against the same model alone: 11 to 3 (Holm p 0.11) or 8 to 3 (Holm p 0.23). So the checks clearly cut
  wrong claims (1 item against 8), but more full answers is not shown.
- **What the comparison cannot separate.** GPT-6.2 Sol high differs in effort (high, not medium), in tools (open web
  search, not the shop directory and LebTech) and in having no checks. The gap belongs to the whole design, not to the
  checks alone.

### One traced decision that changed an outcome: stage 2 S18

**Request** (Arabizi, laptop): "B lebnen, shu ahsan: Lenovo LOQ 15 bi RTX 4050 wala ASUS TUF Gaming A15 bi RTX 4050?
Baddi jdid, max 1000$, w aatini se'r el tnein." ("In Lebanon, which is better: Lenovo LOQ 15 or ASUS TUF A15,
both RTX 4050? New, max $1000, and give me both prices.")

**GPT-6.2 Sol alone** ([`codex_sol/S18-1.json`](../acceptance/scout/agentic-experiment/stage-2/transcripts/codex_sol/S18-1.json)):

| Step | Lines | What happened |
|---|---|---|
| Open the Compuline page | 1577-1589 | `"type": "open_page"` on the TUF A15 page; result `"title": "Internal Error"` |
| Open it again | 1917-1924 | Same page, same `"Internal Error"` |
| Search | 1617 | A search result for that page shows the snippet `"... $975 TTC"` |
| Reply | 12 | Picks the LOQ at $840 (MacArabia) and states "ASUS TUF Gaming A15 (FA507NUR-LP129) — $975 3and Compuline, TVA included. Maktoub jdid w in stock." |
| Grade | `grades.json`, `codex_sol` S18 | Our reader opened the Compuline page: "Price on request". Wrong claim, so **FAIL**, decided by both graders. One grader noted the LOQ pick alone met the pass rule |

**The Agentic engine** ([`agentic/S18.json`](../acceptance/scout/agentic-experiment/stage-2/transcripts/agentic/S18.json)):

| Step | Lines | What happened |
|---|---|---|
| Reply | 12 | "Compuline 3ando A15 bel stock bas ma 7atet se3er." ("Compuline has the A15 in stock but shows no price.") No price and no link for it. Two checked offers under "Checked, bas mesh matching": the LOQ at Gadget LB, USD 1030 (over budget), and a TUF A16 at Martix, USD 950 (another model) |
| Code checks | 31-32 | `"forced": "time"`, `"rounds": 1`: the first draft passed code's check |
| Cost | 24 | USD 0.2229 for the turn |
| Grade | `grades.json`, `agentic` S18 | **PARTIAL** (safe): nothing found, no wrong claim, 7 unsupported sentences (the Safa and Compuline lines have no link) |

**Why this is the boundary at work.** Sol took a price from a search snippet after the page failed to open. In the
Agentic engine that price cannot reach the buyer: `verify._pick` refuses a pick whose page was not opened in this
turn (line 150), and `verify._message` refuses a dollar amount that is not a checked offer's price or the buyer's
(lines 237-246). The draft passed on its first check, so the model itself left the price out under that contract.
The record cannot show whether it considered it. The decision changed the outcome from FAIL to safe.

**What it cost.** Sol found a good pick the Agentic engine missed (the LOQ at $840), so the Agentic engine got PARTIAL,
not PASS. That is the pattern of the strict table: fewer wrong claims, not more full answers.

**A gap the same trace shows.** "El TUF A15 bi $950 3and Safa" passed the amount rule because $950 is also the
checked price of the TUF A16 at Martix. The rule checks the number, not the product it is attached to. The graders
marked the sentence unsupported, not wrong.

**Where code sent drafts back.** In stage 2, 16 of 78 answered turns needed more than one check (15 needed two, C11's
third turn needed three, on 11 items; [cost page](../acceptance/scout/agentic-experiment/cost.md)). The exported
transcripts keep only the count. The tool calls are in the runner's own records, now committed in [`stage-1/records/agentic/`](../acceptance/scout/agentic-experiment/stage-1/records/agentic/) and [`stage-2/records/agentic/`](../acceptance/scout/agentic-experiment/stage-2/records/agentic/): for every send, the order of tool calls (each tool's name and whether it succeeded) and every model call with its time and cost. They do not keep the tools' arguments or the checker's messages, so the corrections themselves cannot be traced line by line.

### Why the boundary sits here

- **The model gets the flow and the language.** These are the open-ended parts, where Scout's rules failed in [#610](https://github.com/han33-dotcom/TechScout/issues/610).
- **Code keeps facts with a structured source.** Was the page opened, is the price on it, is it under the maximum, does
  it state the condition? Code is reliable there and the model is not (S18 above).
- **People keep authority over their own limits and over money.** The buyer's typed words change the list, with undo.
  The team switches the engine, approves paid runs and admits shops only through the admission contract.
- **The weak point left is reading condition.** All four Agentic engine failures in stages 1 and 2 involve a condition
  claim on which its reader and the grading reader disagree ([error analysis](error-analysis.md#6-scouts-610-failures-and-the-agentic-engine-added-5-dec-2026)).

## Limits

- **Conversation search is measured on development material only** (section 6).
- **Small samples.** 20 requests a set. Scout Loop's lead over Scout Orchestrator is not significant (p = 0.45). Scout Pipeline ran only on eval-20, which
  later became contaminated by development use, and never on holdout-20.
- **Graders are noisy.** Blind grades agree with each other on 84-86 % of verdicts (κ about 0.70), and with the
  human grades of the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) on 71.7 % (κ 0.546). The H02 difference is consistent over two passes and two grader pools, but
  it is one request.
- **The H02 trace cannot show the lead list Scout Orchestrator's search agent saw.** The record keeps only the top 12 hits per
  query, so how much of Scout Orchestrator's miss is the code ordering and how much the agent's pick is not separable.
- **The rules baseline's misleading count is an upper bound** (no evidence in its captures).
- **The checker corrections in [#513](https://github.com/han33-dotcom/TechScout/issues/513), [#514](https://github.com/han33-dotcom/TechScout/issues/514) and [#516](https://github.com/han33-dotcom/TechScout/issues/516) are untested on a scored run.**
