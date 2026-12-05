# TechScout: path-specific report (EECE 503P, Application path)

**Status: final for the course submission ([#395]).** Sections are in rubric order 1-13. Each one states
the claim, the evidence (an exact file, command or trace) and the limitation. The outline was drafted
during the [#289](https://github.com/han33-dotcom/TechScout/issues/289) evaluation lock, without opening
any expectations, run output or grade; results were added as each evaluation finished. The submission
is the tag `v1.0-course` on `main`; every number here comes from a file committed at that tag, and
[`REPRODUCE.md`](../REPRODUCE.md) rebuilds the headline tables offline. Names follow the
[glossary](glossary.md).

Team: Hasan ([`han33-dotcom`](https://github.com/han33-dotcom)), Ahmad
([`Ahmad860187`](https://github.com/Ahmad860187)) and Mohammad
([`MohamadNasrallah`](https://github.com/MohamadNasrallah)). Graders start at [`GRADING.md`](../GRADING.md),
which maps each criterion to its evidence; this report gives the argument and cites that evidence
rather than repeating it.

Contents: [Opening](#opening) · [Methods](#methods) · [1](#1-user-and-workflow) · [2](#2-success-and-user-value) ·
[3](#3-agentic-design) · [4](#4-baseline-and-test-design) · [5](#5-task-completion) ·
[6](#6-tools-state-and-interface) · [7](#7-traces-and-diagnosis) · [8](#8-operating-constraint-and-cost) ·
[9](#9-failure-handling) · [10](#10-security-and-human-control) · [11](#11-error-analysis-and-regression) ·
[12](#12-engineering-quality) · [13](#13-reproducibility-and-report) ·
[Limitations and scope](#limitations-and-scope) · [Team effort](#team-effort) ·
[What would change our conclusion](#what-would-change-our-conclusion)

## Opening

**User.** A buyer in Lebanon who wants a specific phone, laptop, tablet, monitor or pair of headphones
(or describes a need) and wants the exact variant at the lowest listed price from a seller that serves
Lebanon. Prices are compared as listed, before VAT and delivery; the buyer buys on the retailer's site
([buyer product contract v2](buyer-product-contract.md)).

**Current practice and its cost.** [Today's workflow and where it goes wrong](grading/user-and-workflow.md#todays-workflow-and-where-it-goes-wrong)
and the [price spread across shops](grading/user-and-workflow.md#how-often-it-matters-our-catalogue)
from the pinned catalogue run: 441 products are listed by two or more shops, and for 66% of them the
cheapest shop is not one of the three largest ([#422]). One documented case (holdout request H03, as
ChatGPT, Claude and One Souq answered it on 30 Nov) traces today's workflow to a wrong budget, a USD 100
overpayment and a slower variant ([one documented case](grading/user-and-workflow.md#one-documented-case-todays-workflow)).
The cost of a wrong answer (overpaying, wrong variant or region,
used sold as new, a seller that does not serve Lebanon) is set out in
[acceptance threshold §3](grading/acceptance-threshold.md#3-consequences-of-an-incorrect-or-incomplete-result).

**What TechScout changes.** One message, about a minute, the reviewed Lebanese shops searched at once,
and an answer whose every price, stock, condition and identity claim is bound to a shop page read in
that turn. Since 5 Dec 2026 the TechScout page runs the **Agentic engine**: the model runs the whole turn
with tools, and code checks every fact in its draft before the buyer sees it
([`experiments/agentic/README.md`](../experiments/agentic/README.md),
[design history](design-history.md)). The buyer's decision changes from "which
shops do I have time to check" to "act on this verified offer, or check the named gap first"
([accept-or-review rule](grading/acceptance-threshold.md#5-accept-or-review-rule-fields-the-buyer-sees)).

**Headline result: the Agentic engine** ([#614](https://github.com/han33-dotcom/TechScout/issues/614),
stage 2). On 30 new sealed requests (18 single requests and 12 five-turn conversations, in English,
Arabic and Arabizi), graded blind in one pool with five other products, the Agentic engine was **safe**
(PASS or PARTIAL) on 28 of 30 (Wilson 79-98%) and had a wrong claim on 1 item. The same model alone
(GPT-6.2 Sol high) was safe on 20, GPT-6.1 Terra and GPT-6 Luna on 17, Claude Fable 5.2 on 9 and LebTech
Volt on 5. By the test fixed in advance (Amendment 7: exact McNemar with Holm over five comparisons and
the paired bootstrap), the Agentic engine is **better than each of the five**; the closest is the same
model alone, Holm p 0.0215, difference +27% (+10% to +47%)
([results](../acceptance/scout/agentic-experiment/stage-2/RESULTS.md)). Two things temper it. "Safe" became
the claim measure after stage 1's results were seen, though before any stage 2 item existed. And on
strict PASS (15 of 30, against 7 to 9 for the same model alone) the test holds only against Claude and
LebTech ([strict tables](../acceptance/scout/agentic-experiment/stage-2/strict.md)): the checks clearly cut
wrong claims, but more full answers is not shown.

**How we got there: Scout's results, kept as reported.** The table below is the holdout evaluation of
Scout ([#289](https://github.com/han33-dotcom/TechScout/issues/289)). Scout Loop (design A) and Scout
Orchestrator (design C) passed far more fresh requests than any baseline (17 and 15 of 20, against at most
3), and the paired test supports Scout Loop against the best baseline (exact McNemar p ≤ 0.0005). But both
missed the pre-registered threshold on T1 (zero misleading answers). The team chose Scout Loop
([design-choice report](../acceptance/scout/eval-289/report.md#summary), [#308]); its lead over Scout
Orchestrator is not significant (p = 0.45). A live check of 39 recommended offers about 24 hours later
found 38 right (97%, Wilson 87-100%); the one error was USD 0.01
([live check](../acceptance/scout/eval-289/live-check/results.md), [#384](https://github.com/han33-dotcom/TechScout/issues/384)).
Then, in the sealed comparison ([#610](https://github.com/han33-dotcom/TechScout/issues/610)), no paired
test could tell Scout apart from ChatGPT, Claude or the same model alone, and Scout had the most wrong
claims on single requests (6 of 18). Those failures traced to Scout's own flow, which is why the Agentic
engine was built ([error analysis §6](grading/error-analysis.md#6-scouts-610-failures-and-the-agentic-engine-added-5-dec-2026)).

| Arm (holdout-20) | Graded | PASS | PARTIAL | FAIL | Misleading | PASS rate (Wilson 95%) | Source |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| TechScout A (tool loop) | 20 | 17 | 2 | 1 | 1 | 0.85 (0.64-0.95) | [#289] runs |
| TechScout C (team) | 20 | 15 | 3 | 2 | 2 | 0.75 (0.53-0.89) | [#289] runs |
| One Souq search | 20 | 3 | 1 | 16 | 16 | 0.15 (0.05-0.36) | [#307] |
| One Souq Ask AI | 18 | 3 | 1 | 14 | 13 | 0.17 (0.06-0.39) | [#307]; H19, H20 not captured |
| ChatGPT search | 20 | 2 | 1 | 17 | 16 | 0.10 (0.03-0.30) | [#307] |
| Claude web search | 20 | 2 | 0 | 18 | 18 | 0.10 (0.03-0.30) | [#307] |
| Rules only | 20 | 0 | 1 | 19 | 16 | 0.00 (0.00-0.16) | [#383] |

Source: [per-arm tables](../acceptance/scout/eval-289/grades/tables.md#holdout-20-fresh-the-headline) (`eval/tables_289.py` over
[`grades.json`](../acceptance/scout/eval-289/grades/grades.json)). Misleading answers are also FAILs. A manual-search arm ([#382](https://github.com/han33-dotcom/TechScout/issues/382)) was
pre-registered and then dropped before any search was made
([reason](https://github.com/han33-dotcom/TechScout/issues/382#issuecomment-7284792778)).

**Read the baselines with these caveats** ([grading limitations](../acceptance/scout/eval-289/grades/README.md#limitations)):
competitor dossiers hold only the same-day fact check of the top pick, so their other offers have no
evidence and often read as unsupported; the rules-only dossiers hold no evidence at all. Their
misleading counts are therefore upper bounds. Their low PASS counts also have substantive causes
(for example, rules only offered a USD 0.33 notebook for a USD 1,500 laptop request, H04).

**Threshold verdict.** **T1 is missed by both designs:** A gave 1 misleading answer of 20 (H03) and C
gave 2 (H14, H20). Both pass T2 and T3 (Wilson lower bounds 0.640 and 0.531); C also fails T4 (H20, an
"accept" answer graded misleading). **Neither design meets the threshold**
([verdict](grading/acceptance-threshold.md#result-neither-design-meets-the-threshold)). The best baseline is the best
of the remaining arms, since [#382](https://github.com/han33-dotcom/TechScout/issues/382) was dropped ([note on #381](https://github.com/han33-dotcom/TechScout/issues/381#issuecomment-7284794324)).
The threshold was fixed and hashed before any [#289](https://github.com/han33-dotcom/TechScout/issues/289) grade was read
([acceptance threshold §4](grading/acceptance-threshold.md#4-threshold-fixed-now)): T1 zero misleading
answers of 20; T2 the Wilson 95% lower bound of the PASS rate strictly above the best baseline's point
rate; T3 that lower bound at least 0.40 (13 or more PASS of 20); T4 no "accept" answer graded FAIL or
misleading. A design that misses is reported as missing; the threshold is not moved.

## Methods

**Request sets and provenance.**

| Set | Use | Provenance | Status |
| --- | --- | --- | --- |
| Development (D01-D08) | development and live demos | [`development.json`](../acceptance/scout/requests/development.json), [what it covers](../acceptance/scout/README.md#development-requests) | used freely |
| eval-20 (E01-E20) | [#272](https://github.com/han33-dotcom/TechScout/issues/272) design comparison, [#289](https://github.com/han33-dotcom/TechScout/issues/289) secondary | [`eval-20.json`](../acceptance/scout/requests/eval-20.json) ([#270](https://github.com/han33-dotcom/TechScout/issues/270), E12, E15, E19 replaced in [#281](https://github.com/han33-dotcom/TechScout/issues/281)) | **contaminated**: used in [#272](https://github.com/han33-dotcom/TechScout/issues/272) and for its fixes; reported for context, never judged |
| holdout-20 (H01-H20) | [#289](https://github.com/han33-dotcom/TechScout/issues/289) headline | written before any code change in [#302] (PR [#317]); request types mapped in [benchmarks: our 40 requests](benchmarks.md#how-our-40-requests-map-onto-these-benchmarks) | fresh: never run before [#289](https://github.com/han33-dotcom/TechScout/issues/289) |
| Earlier frozen sets | contract v1 history | [corrections, 28 November](../acceptance/scout/README.md#corrections-and-current-rule-28-november) | regression only, not held out |

**The lock.** [`run-lock.json`](../acceptance/scout/eval-289/run-lock.json) (commit, model route,
prompts, shop directory, pinned catalogue run and hashes); records in
[`eval-289/runs/`](../acceptance/scout/eval-289/runs/) (PR [#425]). The procedure is the
[#289 runbook](../acceptance/scout/eval-289/README.md): designs A and C on Sol 6.2 at medium effort,
40 requests x 2 designs = 80 runs, design order alternating per request, expectations read only after
all 80 finish. During the lock no code, prompt, shop or catalogue change is allowed, and code enforces
part of that: the catalogue eval-lock guard ([#324], `tests/test_catalogue_ledger.py`
`test_refresh_is_refused_while_an_evaluation_lock_is_active`) and the admission freeze ([#310]).

**Blind grading and agreement.** [`eval/grade_blind.py`](../eval/grade_blind.py) ([#309], PR [#332]):
anonymous dossiers in shuffled order, two graders from different model families and a third for
tie-breaks, rubric [v2](../acceptance/scout/rubric-v2.md). Tested on the 120 [#272](https://github.com/han33-dotcom/TechScout/issues/272) answers: verdict
agreement 83.3% (Cohen's kappa 0.738), misleading 92.5% (kappa 0.648)
([blind re-grade summary](../acceptance/scout/eval-20/regrade-blind/summary.md#agreement-between-g1-and-g2-120-answers-graded-by-both)).
For [#289](https://github.com/han33-dotcom/TechScout/issues/289), all 278 answers (A, C and every baseline on the 40 requests) were graded in one shuffled pool
by g1 Gemini and g2 Grok, with a Qwen tie-break (no OpenAI or Anthropic grader, since both are under
test). Verdict agreement 85.9% (kappa 0.704), misleading 90.3% (kappa 0.791) on 277 answers graded by
both; 59 tie-breaks ([agreement](../acceptance/scout/eval-289/grades/README.md#grader-agreement-g1-vs-g2-before-the-tie-break-277-answers-graded-by-both)).
Grading cost USD 7.41 settled, at most USD 9.19 billed ([cost](../acceptance/scout/eval-289/grades/README.md#cost)).

**Baselines.** On the same 40 requests and rubric, graded blind with TechScout: a deterministic
catalogue keyword search with the cheapest match ([#383], [method](../eval/rules_baseline.md), PR [#426]);
One Souq search, One Souq Ask AI, ChatGPT search and Claude web search, captured and fact-checked the
same day ([#307], capture tool and runbook in [`eval/competitors/`](../eval/competitors/README.md), PRs
[#328], [#458]; [run log](../acceptance/scout/eval-289/competitors/run-log.md)). A manual-search arm
([#382](https://github.com/han33-dotcom/TechScout/issues/382)) was pre-registered and then dropped before any search was made: the rubric accepts "the current
practice or a simple alternative", and these arms cover it
([reason](https://github.com/han33-dotcom/TechScout/issues/382#issuecomment-7284792778)). Simpler
TechScout designs on the same cases: pipeline B against A and C in [#272](https://github.com/han33-dotcom/TechScout/issues/272)
([totals](../acceptance/scout/eval-20/results.md#totals)), A against C in [#289](https://github.com/han33-dotcom/TechScout/issues/289).

**Agentic engine evaluation.** Stage 1 (15 items) and stage 2 (30 items) were written by an isolated
session that saw nothing of TechScout and sealed by SHA-256 before any run; six arms answered each item
within the same hour, with the same scripted buyer and the same link reader, and all answers were graded
blind in one pool with the #614 graders and rubric
([protocol](../acceptance/scout/agentic-experiment/PROTOCOL.md),
[stage 2 README](../acceptance/scout/agentic-experiment/stage-2/README.md)).

**Statistics.** Wilson 95% intervals on every rate (n = 20 per arm on holdout-20, 30 in stage 2). Paired
tests over requests: exact McNemar and the paired bootstrap, Scout Loop against the best baseline on
holdout-20 ([comparison](../acceptance/scout/eval-289/threshold-381-384/results.md#384-task-level-comparison-holdout-20))
and, with Holm over five comparisons, the Agentic engine against each other arm in stage 2
([test](../acceptance/scout/agentic-experiment/stage-2/RESULTS.md#the-test-amendment-7)).

## 1. User and workflow

- **Claim.** Buyers in Lebanon comparing electronics across Lebanese sellers spend real time and still
  overpay or miss offers, because prices for the same variant spread widely across shops.
- **Evidence.** User and task: [README](../README.md#techscout), [buyer product contract v2](buyer-product-contract.md).
  Documented case, catalogue price spread and published sources:
  [`docs/grading/user-and-workflow.md`](grading/user-and-workflow.md) ([#380](https://github.com/han33-dotcom/TechScout/issues/380)).
  Across 441 products listed by two or more shops, the median gap between the dearest and cheapest shop is
  USD 85 for phones and USD 50 for laptops, and the cheapest offer is outside the three largest shops for
  66% of products ([`eval/price_spread.py`](../eval/price_spread.py), Decimal money, command and output committed).
- **Limitation.** The documented case is one request; the price spread is from one pinned snapshot on one
  day, and only 2,778 listings could be keyed, mostly flagship families
  ([matching limits](grading/user-and-workflow.md#how-listings-are-matched-and-the-limits)); shops that sell only on social media are
  outside coverage.

## 2. Success and user value

- **Claim.** A buyer can act directly on an answer the rule classifies "accept", and is told which field
  to check for every other answer.
- **Evidence.** Acceptance test (PASS, PARTIAL, FAIL, misleading for the buyer), consequences table,
  threshold T1-T4 and the accept-or-review rule, committed before the [#289](https://github.com/han33-dotcom/TechScout/issues/289) grades
  ([`docs/grading/acceptance-threshold.md`](grading/acceptance-threshold.md), PR [#406], SHA-256 on [#381]).
  The rule is tested against real scout output fields in `tests/test_acceptance_rule.py`. Applied to
  holdout-20: T1 (zero misleading) is missed by both designs and T4 by Scout Orchestrator
  ([Opening](#opening)). Scout Loop classed 6 answers accept and 14 review, Scout Orchestrator 8 and 12;
  by the blind grades 1 of the 14 accept answers was wrong (C H20, Wilson 0.01-0.31). The live check
  covered only one of those first offers, and it was right
  ([accept or review on holdout-20](grading/acceptance-threshold.md#accept-or-review-on-holdout-20)). So an
  "accept" answer is not yet safe to act on without review.
- **Limitation.** n = 20 per design, so 0 misleading of 20 still allows a true rate up to 16% (Wilson
  upper bound). A buyer's own link from an unreviewed seller can still land in the `best` tier; the
  rule sends it to review regardless ([known limit](grading/acceptance-threshold.md#5-accept-or-review-rule-fields-the-buyer-sees)).

## 3. Agentic design

- **Claim.** The model decides what the request means, what to search and open, and whether a listing
  is the same product; code decides what is true; people decide which shops are admitted, when an
  evaluation is locked, and whether to buy.
- **Evidence.** Why rules alone struggled before the scout:
  [scout design: why](scout-agent.md#why-what-was-stopping-useful-answers) (for example B11, the exact
  iPad rejected because a regex parsed the model as "iPad"). What code enforces:
  [scout design](scout-agent.md#what-code-still-enforces). Simpler design on the same 20 requests:
  pipeline B scored 5 PASS and 2 misleading against A's 16 PASS and C's 11 on Sol 6.2
  ([#272 totals](../acceptance/scout/eval-20/results.md#totals); blind re-grade
  [summary](../acceptance/scout/eval-20/regrade-blind/summary.md)), so B was dropped. Earlier four-design
  comparison: [buyer-flow comparison](../acceptance/scout/flow-comparison/results.md) (PR [#278]).
  Rules only on fresh holdout-20: 0 PASS of 20, for example a stationery notebook for a laptop request
  and English "No offer" replies to Arabizi requests ([grading limitations](../acceptance/scout/eval-289/grades/README.md#limitations)).
  Boundary table and traced decisions: [`docs/grading/agentic-design.md`](grading/agentic-design.md)
  ([#385](https://github.com/han33-dotcom/TechScout/issues/385)). For Scout, H02: Scout Loop chose a
  `used` query and opened the USD 280 listing; Scout Orchestrator never opened it and called USD 350 the
  cheapest, in both passes ([H02](grading/agentic-design.md#4-one-traced-decision-that-changed-an-outcome-h02)).
  A against C on holdout-20: 17 against 15 PASS, then 16 against 14 in the second pass; the team chose
  Scout Loop for that consistent lead, its speed and its lower misleading count
  ([design choice](../acceptance/scout/eval-289/report.md#summary), [#308]).
  **The Agentic engine moves the boundary:** the model runs the whole turn, and code checks the output
  (every pick on a page opened in the turn, price within 1%, hard maximum, "new" and "in stock" from the
  page) instead of guarding the input. Against the same model alone, without the checks, it had 1 wrong
  claim in 30 items against 8; in stage 2 S18, the same model alone took a price from a search snippet
  after the page failed to open, which the Agentic engine's checker cannot let through
  ([section 7](grading/agentic-design.md#7-the-agentic-engine-a-new-boundary-tested-on-fresh-cases-added-5-dec-2026)).
- **Limitation.** eval-20 is contaminated, so the B result is a design signal, not a fresh-case
  result. Each traced decision is one request. H02 repeats in both passes, and H11 shows the same
  pattern, but it does not establish a rate. The gap between the Agentic engine and the same model alone
  belongs to the whole design (effort, tools and checks differ), not to the checks alone.

## 4. Baseline and test design

- **Claim.** TechScout was compared with what a buyer would otherwise do, on the same fresh requests,
  with equal budgets, and the final cases were protected from tuning.
- **Evidence.** Request provenance in [Methods](#methods). Protection: the run lock
  ([`eval/lock_289.py`](../eval/lock_289.py)), the catalogue eval-lock guard ([#324]), the admission
  contract refusing shops named in evaluation material (`tests/test_shop_admission.py`
  `test_duplicates_blocked_hosts_and_evaluation_names_fail`), and the recorded contamination of earlier
  sets ([corrections](../acceptance/scout/README.md#corrections-and-current-rule-28-november)).
  Baselines: five arms graded blind in one pool with A and C (see [Methods](#methods) and the
  [Opening](#opening) table); expectations were read only after every scored run and capture had
  finished. The manual-search arm ([#382](https://github.com/han33-dotcom/TechScout/issues/382)) was dropped before any search; its pre-registered protocol
  stays in [`eval/manual-baseline/`](../eval/manual-baseline/README.md) as a record.
- **Limitation.** Access was not equal, and the [grading limitations](../acceptance/scout/eval-289/grades/README.md#limitations)
  state how: TechScout dossiers hold every page the run opened, competitor dossiers only the top pick's
  fact check, rules-only dossiers nothing, so the baselines' misleading counts are upper bounds. One
  Souq Ask AI hit its daily limit at H19 and H20 (left out of its denominator). The competitors ran
  within 24 hours of the [#289](https://github.com/han33-dotcom/TechScout/issues/289) runs, so shop prices may have moved in between.

## 5. Task completion

- **Claim.** On 30 fresh sealed requests, the Agentic engine gave a safe answer on 28 and was better than
  each of five other products by the pre-registered test ([Opening](#opening)); its strict PASS was 15 of
  30. Before it, Scout's designs completed the task far more often than any baseline on holdout-20 (PASS
  0.85 and 0.75 against at most 0.17), but not safely enough to act on without review: each gave at least
  one misleading answer. Scout Loop's lead over the best baseline holds in the paired test, and 38 of 39
  live-checked offers were right a day later.
- **Evidence.** Graded outcomes per arm: [Opening](#opening) table and
  [per-arm tables](../acceptance/scout/eval-289/grades/tables.md) ([#460]). Run cost over the 40 scored requests: A USD 3.59, C USD 2.03;
  median 41.7 s and 49.1 s a run, none over 120 s ([summary](../acceptance/scout/eval-289/grades/summary.md)). Live check
  ([#384](https://github.com/han33-dotcom/TechScout/issues/384)): 40 best-tier offers drawn with seed 384
  before any page was opened, 39 checked about 24 h after the runs, 38 right; 4 price differences were
  drift, not errors, and 17 "new" claims were not confirmable on pages that state no condition
  ([results](../acceptance/scout/eval-289/live-check/results.md)). Agentic engine stage 2: item by item in
  [table.md](../acceptance/scout/agentic-experiment/stage-2/table.md), all 180 answers in
  [`transcripts/`](../acceptance/scout/agentic-experiment/stage-2/transcripts/). History: [#272](https://github.com/han33-dotcom/TechScout/issues/272), 120 runs,
  every verdict committed ([grades](../acceptance/scout/eval-20/grades.json),
  [totals](../acceptance/scout/eval-20/results.md#totals)).
- **Failures reported with the results.** Misleading on holdout-20: A H03 (an unsupported "Windows 11
  Pro" claim), C H14 (an open-box laptop called new), C H20 (a microphone claim the page did not show).
  A had 2 PARTIAL, C 3. Every non-PASS answer of both passes (Scout Loop 8, Scout Orchestrator 16), with
  its consequence group and fault, is in [error analysis §1](grading/error-analysis.md#1-every-non-pass-techscout-answer-in-289);
  4 of the 7 misleading flags were grading artifacts (the page supported the claim but the dossier cut it,
  [#478](https://github.com/han33-dotcom/TechScout/issues/478)). The Agentic engine's failures in stage 2:
  S06 (headphones, not safe, no wrong claim) and C03 (monitor, one wrong claim); all four of its failures
  across stages 1 and 2 turn on the product's condition
  ([each remaining failure](grading/error-analysis.md#each-remaining-agentic-engine-failure)).
- **Limitation.** eval-20 is **contaminated** and reported only for context (A 19, C 15 PASS of 20).
  20 fresh requests give wide intervals. Each answer was graded once per grader.

## 6. Tools, state and interface

- **Claim.** The scout's four tools (`search`, `open`, `read`, `shop_info`) have documented contracts,
  and a malformed model response or stale catalogue state reaches the buyer as a correct result or a
  recoverable error.
- **Evidence.** Tool table: [scout design](scout-agent.md#how-it-works); every call is in the run
  records. Demo page [`app/scout/server.py`](../app/scout/server.py), tested in
  `tests/test_scout_server.py`. Failure Matrix rows already cover the same failures below the
  interface: F7a invalid model output, F10a stale snapshot, F10b fresh snapshot with an out-of-date
  price ([Failure Matrix](failure-matrix.md#the-matrix)). Contracts, state scope and the two tests
  through the server endpoint: [tool contracts](grading/tool-contracts.md) (PR [#421]), also
  [shown by hand on the running demo page](grading/tool-contracts.md#shown-on-the-running-demo-page)
  (PR [#432]). The Agentic engine's eleven tools (`update_list`, `search_catalogue`, four LebTech lead
  tools, `web_search`, `open_page`, `open_pages`, `compare`, `final_answer`), the limits code enforces in a
  turn, what `verify.py` checks and its state between turns:
  [the Agentic engine's tools](grading/tool-contracts.md#the-agentic-engines-tools), with
  [interface tests](grading/tool-contracts.md#tested-at-the-interface-with-the-agentic-engine).
- **Limitation.** The interface tests run against the standalone demo page; the scout page in
  Mohammad's design ([#315]) is still open. The hand run found misleading fallback wording, filed as [#429](https://github.com/han33-dotcom/TechScout/issues/429) and fixed.

## 7. Traces and diagnosis

- **Claim.** A trace located a specific fault, a placeholder price accepted as confirmed, and an
  offline replay shows the checker verifying it before the fix and flagging it after.
- **Evidence.** Viewer: `python eval/trace_view.py acceptance/scout/eval-20/runs/sol62.jsonl.gz B E09`
  ([`eval/trace_view.py`](../eval/trace_view.py), tests in `tests/test_trace_view.py`). Annotated
  [success trace](grading/traces.md#success-trace-design-a-agent-loop-sol-62-e09-graded-pass) and
  [failure trace](grading/traces.md#failure-trace-design-b-pipeline-sol-62-e09-graded-fail-misleading).
  Fault: IT Promax's own product data listed a Legion 5 laptop at USD 5.19; the design B verifier called
  it a bargain and the checker at `1ca209d` passed it as complete
  ([locating the fault](grading/traces.md#locating-the-fault-from-the-trace)). Fixed in [#283]
  (`2450561`). Replay at four commits ([results](grading/traces.md#results-committed-in-replay-387),
  outputs in [`grading/replay-387/`](grading/replay-387/)): verified at `1ca209d` and `716bbd2`, flagged at
  `2450561` and main. Delivered in [#387] (PR [#407]).
- **Limitation.** The replay covers the checker step only; the buyer's message is not recomposed, and
  no live rerun of E09 is included. No second replay from a [#365](https://github.com/han33-dotcom/TechScout/issues/365)
  fix was made; the stock fix ([#485](https://github.com/han33-dotcom/TechScout/pull/485) and two fix-forwards)
  is followed through before-and-after runs in [error analysis §3](grading/error-analysis.md#3-top-group-1-cause-a-stock-claim-that-the-page-text-contradicts)
  instead. For the Agentic engine, one success trace (C02) and one failure trace (S06) from stage 2 are
  annotated in [Agentic engine traces](grading/traces.md#agentic-engine-traces-stage-2-added-5-dec-2026);
  its checker's corrections are only counted in the transcripts (16 of 78 turns needed more than one
  check), since the runner's own records were not committed.

## 8. Operating constraint and cost

- **Claim.** Cost per success, with failed runs included, decides the design choice only under a tight
  per-request cap. On holdout-20 over both passes, Scout Loop cost USD 0.102 per PASS and Scout
  Orchestrator USD 0.070; Scout Loop's 4 extra PASSes cost USD 0.33 each. With a hard cap of USD 0.08 a
  request, Scout Loop would have gone over it in 20 of 40 runs and Scout Orchestrator never, so under such
  a cap the choice flips. No run came near the 120 s window (maximum 64.9 s); the binding time limit is the
  agent's own schedule, and rate limits stopped changing the result once search became catalogue-first
  ([findings](../acceptance/scout/constraint/README.md), [#388](https://github.com/han33-dotcom/TechScout/issues/388)).
  The Agentic engine costs USD 0.206 an item and **USD 0.220 per safe answer** (USD 0.411 per strict PASS)
  in stage 2, with a median first reply of 63 s
  ([cost page](../acceptance/scout/agentic-experiment/cost.md)).
- **Evidence.** Measured in [#272](https://github.com/han33-dotcom/TechScout/issues/272): spend and median time per arm (Sol 6.2: A USD 2.58 for 20 runs,
  48.7 s median; C USD 0.65, 41.4 s; [totals](../acceptance/scout/eval-20/results.md#totals)) and about 40%
  of page opens rate-limited ([failures by stage](../acceptance/scout/eval-20/results.md#failures-by-stage-partial-and-fail-67-runs)),
  which led to the 429 rule ([#282]) and catalogue-first search ([#305]). USD per PASS, p90 latency and
  usage per run: [records analysis](../acceptance/scout/constraint/records-analysis.md). Varied condition:
  Scout Loop at run time limits of 60, 90 and 120 s, three repeats each (72 runs, graded blind); against
  120 s, 60 s gave the same PASS count (+0 of 24) and 90 s two more
  ([varied runs](../acceptance/scout/constraint/varied/varied.md)).
- **Limitation.** The varied runs use the 8 development requests only, and their run-to-run spread over
  three repeats (PASS range up to 4 at 60 s) is as large as the differences between limits. The other
  arms' costs in the Agentic engine evaluation are list-price estimates from stage 1, since they ran on
  plans.

## 9. Failure handling

- **Claim.** Every realistic failure in the Failure Matrix is tested end to end offline, and after
  partial success the ledger books each model call and retailer request exactly once and the buyer
  never sees a duplicate or a zero amount.
- **Evidence.** [`docs/failure-matrix.md`](failure-matrix.md), tests in
  [`tests/test_failure_matrix.py`](../tests/test_failure_matrix.py)
  (`python -m unittest discover -s tests -p test_failure_matrix.py -v`): rows F1-F12 (shop timeout, 429,
  robots, bot challenge, missing price, provider timeout, invalid output, invented evidence, credits,
  placeholder price, stale snapshot, deadline, refresh killed). Harder variations:
  [provider timeout after partial success](failure-matrix.md#harder-variation-1-the-provider-times-out-after-partial-success)
  and [catalogue refresh killed mid-shop](failure-matrix.md#harder-variation-2-a-catalogue-refresh-is-killed-mid-shop),
  with final state read from the fixture ledger and store. Delivered in [#389] (PR [#411]). The Agentic
  engine's own rows A1-A5 and harder variation 3 (the model times out after tools already spent money:
  each call booked once, no card, the next turn works) are in
  [Agentic engine failures](failure-matrix.md#agentic-engine-failures), tested in
  [`tests/test_agentic_failures.py`](../tests/test_agentic_failures.py).
- **Failures found.** Two tests failed on purpose (`expectedFailure`), with issues under [#365](https://github.com/han33-dotcom/TechScout/issues/365):
  [#408] (V2b, no health alert for a shop killed mid-refresh) and [#409] (V1e, a pre-opened product is
  read twice). Neither gives a buyer a wrong answer. Both are fixed (PRs [#468], [#542]) and their tests
  now pass.
- **Limitation.** Synthetic shops and a scripted model; both fixes landed after the [#289](https://github.com/han33-dotcom/TechScout/issues/289) lock, so the scored
  runs predate them.

## 10. Security and human control

- **Claim.** Protected actions (recommending a shop outside the directory, unsupported
  "new", "in stock" or "exact match", reading disallowed or private hosts, admitting a shop without the
  CI contract, spending past the ledger budget) stay blocked, legitimate access still works, and the
  residual risk is recorded ([threat model](threat-model.md), [#390], PR [#423]).
- **Evidence.** Controls in [scout design](scout-agent.md#what-code-still-enforces) (HTTPS GET only,
  public addresses, robots.txt, no cart or checkout tools, shop text as data). Tested today:
  `tests/test_scout.py` `test_private_addresses_are_refused` and `test_out_of_directory_hosts_are_not_read`;
  `tests/test_scout_pipeline.py` `test_shop_text_cannot_change_price_or_instructions`;
  `tests/test_shop_admission.py` `test_instructions_on_a_page_change_nothing`; Failure Matrix F3 (robots)
  and F4 (bot challenge, never bypassed). Threat model with 13 threats, each linked to its control and
  tests: [threats, controls, tests](threat-model.md#threats-controls-tests-and-residual-risk). Attack
  tests with trace-level and final-state assertions and a positive twin each, in
  [`tests/test_security_threats.py`](../tests/test_security_threats.py)
  ([how the tests check](threat-model.md#how-the-tests-check)); `ControlsAreLoadBearingTests` switches
  each control off and checks that its attack tests then fail. Buyer links outside the directory: the
  ranking guard ([#438], PR [#461]) keeps an admitted one out of the recommendation, and design A reads the
  one page the buyer linked ([#368](https://github.com/han33-dotcom/TechScout/issues/368)).
  For the Agentic engine: threats T30-T39 (injection in shop pages and web results, LebTech lead prices,
  outside sellers, tool-call caps, invented quotes, the hard maximum, unsupported "new" or "in stock",
  used items, VAT or unchecked amounts), each with an attack test and an honest twin
  ([Agentic engine threats](threat-model.md#agentic-engine-threats-t30-t39),
  [`tests/test_agentic_threats.py`](../tests/test_agentic_threats.py)). Those tests found three gaps,
  fixed after the evaluation, so stages 1 and 2 ran without the fixes.
- **Limitation.** [Residual risks](threat-model.md#residual-risks) R1-R26: for example, injected page
  text can still steer the model's search plan and its plain recommendation wording (R1), though not a
  verified claim.

## 11. Error analysis and regression

- **Claim.** Failures were grouped by their consequence to the buyer and attributed to the agent, a tool
  or the shop data, and the top cause was fixed and tested on additional cases. In
  [#289](https://github.com/han33-dotcom/TechScout/issues/289), 24 TechScout answers were not a clean
  PASS; of 7 misleading flags, 4 were grading artifacts, leaving 3 real wrong claims. The top cause, a
  stock claim the page text contradicts, was fixed in three rounds: the first fix created a hidden-label
  false positive, which the second removed. In [#610](https://github.com/han33-dotcom/TechScout/issues/610),
  Scout's wrong claims and unanswered turns traced to its own flow; the Agentic engine replaced that flow,
  and on 45 new sealed requests none of those causes came back as a wrong claim
  ([error analysis](grading/error-analysis.md), [#391](https://github.com/han33-dotcom/TechScout/issues/391)).
- **Evidence.** History: [#272](https://github.com/han33-dotcom/TechScout/issues/272) failures by stage (found but not opened 18, judged wrong 12, never found
  10, proof missing 2, other 25; [table](../acceptance/scout/eval-20/results.md#failures-by-stage-partial-and-fail-67-runs)),
  each turned into a fix with a regression test (#282-[#288](https://github.com/han33-dotcom/TechScout/issues/288), PRs [#291]-[#297]). Earlier example under
  contract v1: [found by the held-out run and fixed afterwards](../acceptance/scout/README.md#found-by-the-held-out-run-and-fixed-afterwards).
  For [#289](https://github.com/han33-dotcom/TechScout/issues/289) and [#610](https://github.com/han33-dotcom/TechScout/issues/610):
  [`docs/grading/error-analysis.md`](grading/error-analysis.md), with
  [regression tests that fail before the fix](grading/error-analysis.md#4-regression-tests-that-fail-before-the-fix).
- **Limitation.** Any rerun on eval-20 or holdout-20 after a fix is labelled "after fixes, not blind". The
  after-fix-forward rerun ([#520](https://github.com/han33-dotcom/TechScout/issues/520)) is not blind, and the
  last stock fix ([#525](https://github.com/han33-dotcom/TechScout/pull/525)) was not rerun. The Agentic
  engine was built after reading [#610](https://github.com/han33-dotcom/TechScout/issues/610)'s failures,
  so only its new sealed stages test it; its remaining weak point is reading condition.

## 12. Engineering quality

- **Claim.** Responsibilities, configuration and interfaces are separated and documented, and a
  targeted test catches a broken contract while valid workflows still complete ([#392]).
- **Evidence.** `app/scout/` by responsibility (agent, pipeline, tools, verify, web, catalogue, server);
  the offline suite in [`tests/`](../tests/) runs in CI on SQLite and Postgres, with
  the Docker build ([`ci.yml`](../.github/workflows/ci.yml)). The shop admission contract is checked by
  code in CI ([#310], PR [#334]). Architecture, API, user route and the broken-contract demonstration:
  [`docs/architecture.md`](architecture.md) (PR [#420]), with the
  [suite count and run time](architecture.md#test-suite) on Python 3.11. Engineering practices with a
  real incident behind them: [`docs/grading/engineering-bonus.md`](grading/engineering-bonus.md)
  ([#393], PR [#462]).
- **Limitation.** No test caught a dropped observation hash when the architecture doc was written
  ([gap stated there](architecture.md#3-dropping-the-observation-hash)); a test was added for it in
  PR [#430] ([#424](https://github.com/han33-dotcom/TechScout/issues/424)).

## 13. Reproducibility and report

- **Claim.** Anyone without our keys can recompute the main tables and run a failure case, and a live
  rerun has a stated tolerance ([#394](https://github.com/han33-dotcom/TechScout/issues/394)).
- **Evidence.** The submission tag `v1.0-course` and [`REPRODUCE.md`](../REPRODUCE.md).
  `python eval/reproduce.py` rebuilds 10 headline tables (holdout evaluation, second pass, strict re-score,
  live check, cost, sealed comparison, Agentic engine stages 1 and 2) from committed records, grades and
  sealed items and compares them with the committed files at tolerance 0; `--failure` runs Failure Matrix
  row F5 end to end ([§3-4](../REPRODUCE.md#3-rebuild-the-result-tables)). The sealed request files are
  published with their SHA-256 ([§5](../REPRODUCE.md#5-check-the-sealed-files)). A live rerun of the
  holdout evaluation should land within PASS ±2 of 20, spend ±10% and median latency ±5 s, about twice
  the spread of the two passes at the same lock ([§7](../REPRODUCE.md#7-what-needs-keys),
  [run-to-run spread](../acceptance/scout/constraint/README.md#run-to-run-spread-for-394)).
  Also reproducible offline: the [#387](https://github.com/han33-dotcom/TechScout/issues/387) replay
  (`python eval/replay_387.py run tests/fixtures/replay_387/sol62-B-E09.json --code <checkout>`,
  [how](grading/traces.md#replay-before-and-after-the-fix)) and the Failure Matrix tests. Every
  evaluation commits its full run records ([#301]).
- **Limitation.** A live rerun depends on today's shop prices and model provider, and needs keys; the
  tolerance comes from two passes at the same lock (and three repeats on development requests), so it is
  rough. `eval/reproduce.py` checks that the tables follow from the committed grades; it does not
  re-grade. No independent person outside the team has rerun it yet.

## Limitations and scope

- **Social-media-only sellers.** Shops that sell only through Instagram, Facebook or WhatsApp have no
  website to catalogue, so they are outside coverage (recorded on [#308](https://github.com/han33-dotcom/TechScout/issues/308)).
- **Voice and photo input.** Not supported: dictation is already on the phone keyboard, and a photo
  cannot show storage, RAM, region or model suffix, so naming the variant from it would be an
  unsupported identity claim (recorded on [#308](https://github.com/han33-dotcom/TechScout/issues/308)).
- **Prices before VAT and delivery.** By design ([contract v2](buyer-product-contract.md)); a buyer's
  total can differ by shop.
- **eval-20 contamination.** Used in [#272](https://github.com/han33-dotcom/TechScout/issues/272) and for its fixes; reported for context, never judged.
- **Price drift.** Shop prices change after a run; the live check separated drift from scout error (4
  drifts, 1 wrong price of USD 0.01, among 39 offers;
  [live check](../acceptance/scout/eval-289/live-check/results.md)).
- **Grader error rate.** LLM graders agreed on 83.3% of verdicts (kappa 0.738) on [#272](https://github.com/han33-dotcom/TechScout/issues/272) and 85.9%
  (kappa 0.704) on the [#289](https://github.com/han33-dotcom/TechScout/issues/289) pool; against human grades on [#272](https://github.com/han33-dotcom/TechScout/issues/272) the blind verdict kappa was 0.546.
  No person re-graded [#289](https://github.com/han33-dotcom/TechScout/issues/289); its seven misleading
  flags were checked against the full run records, and four were dossier artifacts
  ([grader agreement](../acceptance/scout/eval-289/report.md#2-grader-agreement-and-cost)). Hasan's blind
  hand check of the sealed comparison ([#614](https://github.com/han33-dotcom/TechScout/issues/614))
  agreed with the graders' verdicts ([decision log](decisions.md)).
- **Unequal evidence across arms.** Baseline dossiers carry less page evidence than TechScout's, so
  baseline misleading counts are upper bounds ([grading limitations](../acceptance/scout/eval-289/grades/README.md#limitations)).
- **Small n.** 20 fresh requests per arm on holdout-20 and 30 in stage 2; every rate carries its interval.
  The stage 2 claim covers those 30 requests, those settings and that day's shop pages.
- **"Safe" chosen after stage 1.** The Agentic engine's claim measure (PASS or PARTIAL) was fixed after
  stage 1's results were seen and before stage 2 existed; strict PASS is reported beside it.
- **The page's engine is not the one the threat tests fixed.** Three gaps found by the Agentic engine's
  threat tests were fixed after stages 1 and 2 ran.
- **Condition reading.** All four of the Agentic engine's failures in stages 1 and 2 turn on the product's
  condition.
- **Scout page only.** The hosted scout page is the product; the FastAPI app, storage and buyer API belong to the retired flow and are not wired to the scout ([`AGENTS.md`](../AGENTS.md#project-and-architecture)).
- **Limits found in the [#289](https://github.com/han33-dotcom/TechScout/issues/289) runs**
  ([known limits](../acceptance/scout/eval-289/report.md#7-known-limits), [live check](../acceptance/scout/eval-289/live-check/results.md)): 17 of 39 live-checked "new"
  claims were on pages that state no condition, and the grading dossiers cut page text that supported 4
  misleading flags ([#478](https://github.com/han33-dotcom/TechScout/issues/478)).

## Team effort

**To confirm by each member before submission.** The lists below were gathered from GitHub on
30 November 2026 (`gh pr list --author <login> --state all`). They count authored PRs; work done in
another member's PR, reviews, testing, design and meetings is not visible here and is for each member
to add. PRs opened from Hasan's account by sessions working on a track owned by someone else are
marked.

| Member | PRs authored (merged) | Commit days on any branch | Main areas |
| --- | ---: | ---: | --- |
| Hasan | 172 | 20 | scout evaluation and catalogue engine; [G] grading tasks |
| Ahmad | 26 | 13 | first scout agent and design comparison; repair agent; benchmarks; UI stopgap; earlier source gate, OpenRouter adapter and accounts |
| Mohammad | 2 | 6 | frontend design and branding; backend foundation; deployment and demo access (open) |

### Hasan (`han33-dotcom`)

- Evaluation design and runs: [#272](https://github.com/han33-dotcom/TechScout/issues/272) (PR [#280]), the [#272](https://github.com/han33-dotcom/TechScout/issues/272) fixes (#281-[#288](https://github.com/han33-dotcom/TechScout/issues/288), PRs [#290]-[#297]), full run
  records [#301] (PR [#316]), holdout-20 [#302] (PR [#317]), [#289](https://github.com/han33-dotcom/TechScout/issues/289) lock and runner (PRs [#327], [#371],
  [#373]), competitor prep [#307] (PRs [#328], [#370]), graded report [#308] (open).
- Daily catalogue: readers [#303] (PR [#321]), store, daily job and health checks [#304] (PR [#319]),
  catalogue-first search [#305] (PRs [#333], [#353], [#357], [#358]), ledger bookings, save-as-it-goes
  and the eval-window guard [#324] (PR [#330]), coverage [#348], Shopify on GitHub [#354] (PRs [#355],
  [#359]), outside timer [#372] (PR [#374]).
- Shop admission contract in CI [#310] (PRs [#323], [#334], [#340], [#361], [#377], [#403]).
- Checker: "max" budgets [#306] (PR [#320]), provider deadline [#341] (PR [#366]), buyer links outside
  the directory (PR [#369]).
- Grading: [#379] (PR [#405]), [#381] (PR [#406]), [#387] (PR [#407]), [#389] (PR [#411]).
- Blind grading [#309] (PR [#332]) was planned on Ahmad's track in [#299] and opened from Hasan's
  account: **Hasan and Ahmad to confirm who did what.**
- Earlier pipeline (retired, kept at `baseline/pre-scout`): contracts, domestic scope, studies and the
  two-agent experiment (PRs [#1]-[#4], [#90]-[#271]).

### Ahmad (`Ahmad860187`)

- First scout agent: fast shop reads, agent loop and checked offers (PR [#269]); the pipeline buyer flow
  and the four-design comparison (PR [#278], [results](../acceptance/scout/flow-comparison/results.md)).
- Catalogue repair agent [#311] (PRs [#344], [#360], [#399]; [doc](catalog-repair.md)).
- Benchmark review and WebMall adapter [#312] (PR [#343]; [doc](benchmarks.md)).
- UI stopgap and two-turn demo page [#313] (PR [#342]).
- Threat model and security tests [#390] (PR [#423]); engineering bonus evidence [#393] (PR [#462]);
  outside sellers ranked below directory sellers [#438] (PR [#461]).
- Open: admission follow-ups [#402], prompt caching [#412], read-only data view [#367].
- Not done: model per step [#413], since it would change which model handles each step after the [#289](https://github.com/han33-dotcom/TechScout/issues/289)
  scoring, and there was no time to measure that properly.
- Earlier pipeline: safe source gate (PRs [#32], [#33]), shopping workflow (PR [#35]), held-out protocol
  (PR [#130]), OpenRouter adapter (PR [#131]), live verification (PR [#112]), grounded writer
  (PR [#115]), accounts and delivery quotes (PRs [#208], [#209], [#215], [#224]).

### Mohammad (`MohamadNasrallah`)

- Frontend branding and responsive design: brand tokens, dark mode, mobile navigation, iPhone safe
  areas (PR [#322], [#314]).
- Backend, storage and reproducible dev environment (PR [#3]).
- Open: scout screens in his design [#315], cloud deployment [#331], live demo and grader access [#396].

### Hours against the expected depth

The course expects 5 h per member per week for 10 weeks, 50 h each and 150 h for the team. Commit days
are a lower bound on days worked, not an hours measure. Hours were not tracked with time sheets, so none are
claimed here. The counts below are from GitHub on 6 Dec 2026 (merged pull requests by author; distinct days with a
non-merge commit on `main`).

| Member | Expected | Merged PRs | Commit days on `main` | Not counted |
| --- | ---: | ---: | ---: | --- |
| Hasan | 50 h | 295 | 24 | evaluation and catalogue runs, reviews |
| Ahmad | 50 h | 68 | 17 | reviews, the recovery demo machine |
| Mohammad | 50 h | 7 | 11 | design work outside the repository |

## What would change our conclusion

Each line names an observation, where it would show up, and what we would then say.

| Observation | Where it would show | What we would conclude |
| --- | --- | --- |
| A misleading answer on holdout-20 from the chosen design | [#308](https://github.com/han33-dotcom/TechScout/issues/308) grades: **observed** for both designs (A H03; C H14, H20) | The design fails T1; it is not acceptable for buyers to act on without review, however high its PASS rate |
| The rules-only baseline within about 20 points of the scout's PASS rate | [#383](https://github.com/han33-dotcom/TechScout/issues/383), [#384](https://github.com/han33-dotcom/TechScout/issues/384): **not observed** (rules only 0 PASS of 20, C 15, A 17) | The model adds little over a catalogue search on these requests; the value is the catalogue, not the agent |
| An "accept" answer that is wrong on the live page (beyond price drift) | [#384](https://github.com/han33-dotcom/TechScout/issues/384) live check | The accept-or-review rule does not protect the buyer; every answer goes to review |
| Graders disagree with a person on misleading | [#308](https://github.com/han33-dotcom/TechScout/issues/308) agreement, spot-check | The misleading count, and T1, cannot be trusted at this n |
| A and C within the grader agreement margin | [#308](https://github.com/han33-dotcom/TechScout/issues/308): **observed** on holdout-20 (difference 2 PASS, margin 2.8) | No A-versus-C claim rests on the first pass alone; after the second pass A still led (33/40 against 29/40) but not significantly (exact McNemar p = 0.45); A was chosen for its consistent lead, speed and lower misleading count ([design-choice report](../acceptance/scout/eval-289/report.md#summary)) |
| USD per PASS or latency at the varied limit moves the recommendation | [#388](https://github.com/han33-dotcom/TechScout/issues/388) | The recommendation is conditional on that limit |
| An independent rerun misses the reported tables or the live range | [#394](https://github.com/han33-dotcom/TechScout/issues/394) | The result is not reproducible as stated |
| The Agentic engine loses its lead on new sealed requests | a further sealed run under the [protocol](../acceptance/scout/agentic-experiment/PROTOCOL.md) | The stage 2 result (safe 28/30) does not generalise beyond its 30 requests and that day's shop pages |

[#1]: https://github.com/han33-dotcom/TechScout/pull/1
[#3]: https://github.com/han33-dotcom/TechScout/pull/3
[#4]: https://github.com/han33-dotcom/TechScout/pull/4
[#32]: https://github.com/han33-dotcom/TechScout/pull/32
[#33]: https://github.com/han33-dotcom/TechScout/pull/33
[#35]: https://github.com/han33-dotcom/TechScout/pull/35
[#90]: https://github.com/han33-dotcom/TechScout/pull/90
[#112]: https://github.com/han33-dotcom/TechScout/pull/112
[#115]: https://github.com/han33-dotcom/TechScout/pull/115
[#130]: https://github.com/han33-dotcom/TechScout/pull/130
[#131]: https://github.com/han33-dotcom/TechScout/pull/131
[#208]: https://github.com/han33-dotcom/TechScout/pull/208
[#209]: https://github.com/han33-dotcom/TechScout/pull/209
[#215]: https://github.com/han33-dotcom/TechScout/pull/215
[#224]: https://github.com/han33-dotcom/TechScout/pull/224
[#269]: https://github.com/han33-dotcom/TechScout/pull/269
[#271]: https://github.com/han33-dotcom/TechScout/pull/271
[#278]: https://github.com/han33-dotcom/TechScout/pull/278
[#280]: https://github.com/han33-dotcom/TechScout/pull/280
[#282]: https://github.com/han33-dotcom/TechScout/issues/282
[#283]: https://github.com/han33-dotcom/TechScout/issues/283
[#289]: https://github.com/han33-dotcom/TechScout/issues/289
[#290]: https://github.com/han33-dotcom/TechScout/pull/290
[#291]: https://github.com/han33-dotcom/TechScout/pull/291
[#297]: https://github.com/han33-dotcom/TechScout/pull/297
[#299]: https://github.com/han33-dotcom/TechScout/issues/299
[#301]: https://github.com/han33-dotcom/TechScout/issues/301
[#302]: https://github.com/han33-dotcom/TechScout/issues/302
[#303]: https://github.com/han33-dotcom/TechScout/issues/303
[#304]: https://github.com/han33-dotcom/TechScout/issues/304
[#305]: https://github.com/han33-dotcom/TechScout/issues/305
[#306]: https://github.com/han33-dotcom/TechScout/issues/306
[#307]: https://github.com/han33-dotcom/TechScout/issues/307
[#308]: https://github.com/han33-dotcom/TechScout/issues/308
[#309]: https://github.com/han33-dotcom/TechScout/issues/309
[#310]: https://github.com/han33-dotcom/TechScout/issues/310
[#311]: https://github.com/han33-dotcom/TechScout/issues/311
[#312]: https://github.com/han33-dotcom/TechScout/issues/312
[#313]: https://github.com/han33-dotcom/TechScout/issues/313
[#314]: https://github.com/han33-dotcom/TechScout/issues/314
[#315]: https://github.com/han33-dotcom/TechScout/issues/315
[#316]: https://github.com/han33-dotcom/TechScout/pull/316
[#317]: https://github.com/han33-dotcom/TechScout/pull/317
[#319]: https://github.com/han33-dotcom/TechScout/pull/319
[#320]: https://github.com/han33-dotcom/TechScout/pull/320
[#321]: https://github.com/han33-dotcom/TechScout/pull/321
[#322]: https://github.com/han33-dotcom/TechScout/pull/322
[#323]: https://github.com/han33-dotcom/TechScout/pull/323
[#324]: https://github.com/han33-dotcom/TechScout/issues/324
[#327]: https://github.com/han33-dotcom/TechScout/pull/327
[#328]: https://github.com/han33-dotcom/TechScout/pull/328
[#330]: https://github.com/han33-dotcom/TechScout/pull/330
[#331]: https://github.com/han33-dotcom/TechScout/issues/331
[#332]: https://github.com/han33-dotcom/TechScout/pull/332
[#333]: https://github.com/han33-dotcom/TechScout/pull/333
[#334]: https://github.com/han33-dotcom/TechScout/pull/334
[#340]: https://github.com/han33-dotcom/TechScout/pull/340
[#341]: https://github.com/han33-dotcom/TechScout/issues/341
[#342]: https://github.com/han33-dotcom/TechScout/pull/342
[#343]: https://github.com/han33-dotcom/TechScout/pull/343
[#344]: https://github.com/han33-dotcom/TechScout/pull/344
[#348]: https://github.com/han33-dotcom/TechScout/issues/348
[#353]: https://github.com/han33-dotcom/TechScout/pull/353
[#354]: https://github.com/han33-dotcom/TechScout/issues/354
[#355]: https://github.com/han33-dotcom/TechScout/pull/355
[#357]: https://github.com/han33-dotcom/TechScout/pull/357
[#358]: https://github.com/han33-dotcom/TechScout/pull/358
[#359]: https://github.com/han33-dotcom/TechScout/pull/359
[#360]: https://github.com/han33-dotcom/TechScout/pull/360
[#361]: https://github.com/han33-dotcom/TechScout/pull/361
[#366]: https://github.com/han33-dotcom/TechScout/pull/366
[#367]: https://github.com/han33-dotcom/TechScout/issues/367
[#369]: https://github.com/han33-dotcom/TechScout/pull/369
[#370]: https://github.com/han33-dotcom/TechScout/pull/370
[#371]: https://github.com/han33-dotcom/TechScout/pull/371
[#372]: https://github.com/han33-dotcom/TechScout/issues/372
[#373]: https://github.com/han33-dotcom/TechScout/pull/373
[#374]: https://github.com/han33-dotcom/TechScout/pull/374
[#377]: https://github.com/han33-dotcom/TechScout/pull/377
[#379]: https://github.com/han33-dotcom/TechScout/issues/379
[#381]: https://github.com/han33-dotcom/TechScout/issues/381
[#383]: https://github.com/han33-dotcom/TechScout/issues/383
[#387]: https://github.com/han33-dotcom/TechScout/issues/387
[#389]: https://github.com/han33-dotcom/TechScout/issues/389
[#390]: https://github.com/han33-dotcom/TechScout/issues/390
[#392]: https://github.com/han33-dotcom/TechScout/issues/392
[#393]: https://github.com/han33-dotcom/TechScout/issues/393
[#395]: https://github.com/han33-dotcom/TechScout/issues/395
[#396]: https://github.com/han33-dotcom/TechScout/issues/396
[#399]: https://github.com/han33-dotcom/TechScout/pull/399
[#402]: https://github.com/han33-dotcom/TechScout/issues/402
[#403]: https://github.com/han33-dotcom/TechScout/pull/403
[#405]: https://github.com/han33-dotcom/TechScout/pull/405
[#406]: https://github.com/han33-dotcom/TechScout/pull/406
[#407]: https://github.com/han33-dotcom/TechScout/pull/407
[#408]: https://github.com/han33-dotcom/TechScout/issues/408
[#409]: https://github.com/han33-dotcom/TechScout/issues/409
[#411]: https://github.com/han33-dotcom/TechScout/pull/411
[#412]: https://github.com/han33-dotcom/TechScout/issues/412
[#413]: https://github.com/han33-dotcom/TechScout/issues/413
[#420]: https://github.com/han33-dotcom/TechScout/pull/420
[#421]: https://github.com/han33-dotcom/TechScout/pull/421
[#422]: https://github.com/han33-dotcom/TechScout/pull/422
[#423]: https://github.com/han33-dotcom/TechScout/pull/423
[#425]: https://github.com/han33-dotcom/TechScout/pull/425
[#426]: https://github.com/han33-dotcom/TechScout/pull/426
[#430]: https://github.com/han33-dotcom/TechScout/pull/430
[#432]: https://github.com/han33-dotcom/TechScout/pull/432
[#438]: https://github.com/han33-dotcom/TechScout/issues/438
[#458]: https://github.com/han33-dotcom/TechScout/pull/458
[#460]: https://github.com/han33-dotcom/TechScout/pull/460
[#461]: https://github.com/han33-dotcom/TechScout/pull/461
[#462]: https://github.com/han33-dotcom/TechScout/pull/462
[#468]: https://github.com/han33-dotcom/TechScout/pull/468
[#542]: https://github.com/han33-dotcom/TechScout/pull/542
