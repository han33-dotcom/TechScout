# TechScout: path-specific report (EECE 503P, Application path)

**Status: outline with the [#289](https://github.com/han33-dotcom/TechScout/issues/289) blind-grading results ([#395]).** Sections are in rubric order 1-13.
Each one states the claim, the evidence (an exact file, command or trace) and the limitation. Evidence
that does not exist yet is a `TODO(#issue)` placeholder that names the task that will produce it. The
outline was drafted during the [#289](https://github.com/han33-dotcom/TechScout/issues/289) evaluation lock, without opening any expectations, run output or
grade. The blind grades of the [#289](https://github.com/han33-dotcom/TechScout/issues/289) pool ([#460]) were added afterwards. The threshold verdict
([#381](https://github.com/han33-dotcom/TechScout/issues/381) part 2), the live check ([#384](https://github.com/han33-dotcom/TechScout/issues/384)) and the choice between designs A and C ([#308](https://github.com/han33-dotcom/TechScout/issues/308)) are not in yet.
Every number will cite the submission tag `TODO(#394)`.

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
cheapest shop is not one of the three largest ([#422]). One traced hand search on a development request
is still `TODO(#380)`. The cost of a wrong answer (overpaying, wrong variant or region,
used sold as new, a seller that does not serve Lebanon) is set out in
[acceptance threshold §3](grading/acceptance-threshold.md#3-consequences-of-an-incorrect-or-incomplete-result).

**What TechScout changes.** One request, about a minute, about 35 reviewed Lebanese shops searched at
once ([scout design](scout-agent.md#how-it-works)), and an answer whose every price, stock, condition
and identity claim is bound to a shop page read in that run. The buyer's decision changes from "which
shops do I have time to check" to "act on this verified offer, or check the named gap first"
([accept-or-review rule](grading/acceptance-threshold.md#5-accept-or-review-rule-fields-the-buyer-sees)).

**Headline result.** On fresh holdout-20, graded blind in one pool with every baseline ([#460]), both
TechScout designs pass far more requests than any baseline: A 17 of 20 and C 15 of 20, against at most
3 for every baseline. Both designs also gave misleading answers (A 1, C 2), so neither meets the zero
misleading threshold (T1). A and C within the grader margin on holdout-20; second pass pending ([#308]).
`TODO(#308)`: the design choice. `TODO(#384)`: the live check and the paired comparison against the best
baseline.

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
gave 2 (H14, H20). T2-T4 and the written verdict are `TODO(#381 part 2)`. The best baseline is the best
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

**Statistics.** Wilson 95% intervals on every rate (n = 20 per arm on holdout-20); a paired test over
requests between the chosen design and the best baseline, `TODO(#384)`.

## 1. User and workflow

- **Claim.** Buyers in Lebanon comparing electronics across Lebanese sellers spend real time and still
  overpay or miss offers, because prices for the same variant spread widely across shops.
- **Evidence.** User and task: [README](../README.md#techscout), [buyer product contract v2](buyer-product-contract.md).
  Traced case, catalogue price spread and published sources: `TODO(#380)` `docs/grading/user-and-workflow.md`
  (script in `eval/`, Decimal money, command and output committed).
- **Limitation.** `TODO(#380)`: one traced case is anecdotal; the price spread is from one pinned
  snapshot; shops that sell only on social media are outside coverage.

## 2. Success and user value

- **Claim.** A buyer can act directly on an answer the rule classifies "accept", and is told which field
  to check for every other answer.
- **Evidence.** Acceptance test (PASS, PARTIAL, FAIL, misleading for the buyer), consequences table,
  threshold T1-T4 and the accept-or-review rule, committed before the [#289](https://github.com/han33-dotcom/TechScout/issues/289) grades
  ([`docs/grading/acceptance-threshold.md`](grading/acceptance-threshold.md), PR [#406], SHA-256 on [#381]).
  The rule is tested against real scout output fields in `tests/test_acceptance_rule.py`. Applied to
  holdout-20: T1 (zero misleading) is missed by both designs ([Opening](#opening)); the rest is
  `TODO(#381 part 2, #384)` (accept and review counts, T4, live wrong-accept rate).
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
  Boundary table and one traced decision that changed an outcome: `TODO(#385)`
  `docs/grading/agentic-design.md`. A against C on holdout-20: A 17 PASS, C 15. A and C within the
  grader margin on holdout-20; second pass pending ([#308]). `TODO(#308)`: which design, and why.
- **Limitation.** eval-20 is contaminated, so the B result is a design signal, not a fresh-case
  result. `TODO(#385)`: whether the traced decision generalises.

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

- **Claim.** On fresh requests, both TechScout designs complete the buyer's task far more often than
  any baseline (PASS 0.85 and 0.75 against at most 0.17, with non-overlapping Wilson intervals), but
  not safely enough to act on without review: each gave at least one misleading answer.
  `TODO(#308, #384)`: final wording after the second pass and the live check.
- **Evidence.** Graded outcomes per arm: [Opening](#opening) table and
  [per-arm tables](../acceptance/scout/eval-289/grades/tables.md) ([#460]). Run cost over the 40 scored requests: A USD 3.59, C USD 2.03;
  median 41.7 s and 49.1 s a run, none over 120 s ([summary](../acceptance/scout/eval-289/grades/summary.md)). Independent live check of a random sample of at
  least 20 recommended offers (seed recorded), price drift separated from scout error, Wilson intervals,
  paired comparison: `TODO(#384)` under `acceptance/scout/eval-289/live-check/`. History: [#272](https://github.com/han33-dotcom/TechScout/issues/272), 120 runs,
  every verdict committed ([grades](../acceptance/scout/eval-20/grades.json),
  [totals](../acceptance/scout/eval-20/results.md#totals)).
- **Failures reported with the results.** Misleading on holdout-20: A H03 (an unsupported "Windows 11
  Pro" claim), C H14 (an open-box laptop called new), C H20 (a microphone claim the page did not show).
  A had 2 PARTIAL, C 3. `TODO(#308, #391)`: every PARTIAL, FAIL and misleading answer, with its
  consequence group.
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
  (PR [#432]).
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
  no live rerun of E09 is included. A second example from a [#365](https://github.com/han33-dotcom/TechScout/issues/365) fix: `TODO(#387, #365)`.

## 8. Operating constraint and cost

- **Claim.** `TODO(#388)`: which constraint limits the scout (shop rate limits, the 120 s buyer window,
  model spend), the cost per successful task with failed attempts included, and where it changes the
  choice between A and C.
- **Evidence.** Measured in [#272](https://github.com/han33-dotcom/TechScout/issues/272): spend and median time per arm (Sol 6.2: A USD 2.58 for 20 runs,
  48.7 s median; C USD 0.65, 41.4 s; [totals](../acceptance/scout/eval-20/results.md#totals)) and about 40%
  of page opens rate-limited ([failures by stage](../acceptance/scout/eval-20/results.md#failures-by-stage-partial-and-fail-67-runs)),
  which led to the 429 rule ([#282]) and catalogue-first search ([#305]). USD per PASS, p90 latency,
  three levels of one condition, three runs each: `TODO(#388)` under `acceptance/scout/constraint/`.
- **Limitation.** `TODO(#388)`: development requests only for the varied runs; run-to-run spread from
  three repeats.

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
  with final state read from the fixture ledger and store. Delivered in [#389] (PR [#411]).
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
- **Limitation.** [Residual risks](threat-model.md#residual-risks) R1-R13: for example, injected page
  text can still steer the model's search plan and its plain recommendation wording (R1), though not a
  verified claim.

## 11. Error analysis and regression

- **Claim.** `TODO(#391)`: the [#289](https://github.com/han33-dotcom/TechScout/issues/289) failures grouped by consequence to the buyer and attributed to the
  agent, a tool or the shop data, with a fix tested on additional cases.
- **Evidence.** History: [#272](https://github.com/han33-dotcom/TechScout/issues/272) failures by stage (found but not opened 18, judged wrong 12, never found
  10, proof missing 2, other 25; [table](../acceptance/scout/eval-20/results.md#failures-by-stage-partial-and-fail-67-runs)),
  each turned into a fix with a regression test (#282-[#288](https://github.com/han33-dotcom/TechScout/issues/288), PRs [#291]-[#297]). Earlier example under
  contract v1: [found by the held-out run and fixed afterwards](../acceptance/scout/README.md#found-by-the-held-out-run-and-fixed-afterwards).
  For [#289](https://github.com/han33-dotcom/TechScout/issues/289): `TODO(#391, #365)` `docs/grading/error-analysis.md`.
- **Limitation.** Any rerun on eval-20 or holdout-20 after a fix is labelled "after fixes, not blind".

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

- **Claim.** `TODO(#394)`: anyone without our keys can recompute the main tables and run a failure case,
  and a live rerun lands within a justified tolerance.
- **Evidence.** Version tag, `REPRODUCE.md`, offline replay of the main tables (tolerance 0), offline
  Failure Matrix row, live rerun range from [#388](https://github.com/han33-dotcom/TechScout/issues/388)'s spread, and an independent rerun: `TODO(#394)`.
  Already reproducible offline: the [#387](https://github.com/han33-dotcom/TechScout/issues/387) replay
  (`python eval/replay_387.py run tests/fixtures/replay_387/sol62-B-E09.json --code <checkout>`,
  [how](grading/traces.md#replay-before-and-after-the-fix)) and the Failure Matrix tests. Every
  evaluation commits its full run records ([#301]).
- **Limitation.** A live rerun depends on today's shop prices and model provider; the tolerance comes
  from three repeats `TODO(#388)`.

## Limitations and scope

- **Social-media-only sellers.** Shops that sell only through Instagram, Facebook or WhatsApp have no
  website to catalogue, so they are outside coverage (recorded on [#308](https://github.com/han33-dotcom/TechScout/issues/308)).
- **Voice and photo input.** Not supported: dictation is already on the phone keyboard, and a photo
  cannot show storage, RAM, region or model suffix, so naming the variant from it would be an
  unsupported identity claim (recorded on [#308](https://github.com/han33-dotcom/TechScout/issues/308)).
- **Prices before VAT and delivery.** By design ([contract v2](buyer-product-contract.md)); a buyer's
  total can differ by shop.
- **eval-20 contamination.** Used in [#272](https://github.com/han33-dotcom/TechScout/issues/272) and for its fixes; reported for context, never judged.
- **Price drift.** Shop prices change after a run; the live check separates drift from scout error
  `TODO(#384)`.
- **Grader error rate.** LLM graders agreed on 83.3% of verdicts (kappa 0.738) on [#272](https://github.com/han33-dotcom/TechScout/issues/272) and 85.9%
  (kappa 0.704) on the [#289](https://github.com/han33-dotcom/TechScout/issues/289) pool; against human grades on [#272](https://github.com/han33-dotcom/TechScout/issues/272) the blind verdict kappa was 0.546.
  Agreement with a person on [#289](https://github.com/han33-dotcom/TechScout/issues/289) `TODO(#308)`.
- **Unequal evidence across arms.** Baseline dossiers carry less page evidence than TechScout's, so
  baseline misleading counts are upper bounds ([grading limitations](../acceptance/scout/eval-289/grades/README.md#limitations)).
- **Small n.** 20 fresh requests per arm; every rate carries its interval.
- **Scout page only.** The hosted scout page is the product; the FastAPI app, storage and buyer API belong to the retired flow and are not wired to the scout ([`AGENTS.md`](../AGENTS.md#project-and-architecture)).
- `TODO(#308)`: limits found in the [#289](https://github.com/han33-dotcom/TechScout/issues/289) runs.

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
are a lower bound on days worked, not an hours measure.

| Member | Expected | Estimated hours | Basis | Confirmed |
| --- | ---: | ---: | --- | --- |
| Hasan | 50 h | `TODO(Hasan)` | commit days, PR count, evaluation and catalogue runs | ☐ |
| Ahmad | 50 h | `TODO(Ahmad)` | commit days, PR count | ☐ |
| Mohammad | 50 h | `TODO(Mohammad)` | commit days, design work outside the repository | ☐ |

## What would change our conclusion

Each line names an observation, where it would show up, and what we would then say.

| Observation | Where it would show | What we would conclude |
| --- | --- | --- |
| A misleading answer on holdout-20 from the chosen design | [#308](https://github.com/han33-dotcom/TechScout/issues/308) grades: **observed** for both designs (A H03; C H14, H20) | The design fails T1; it is not acceptable for buyers to act on without review, however high its PASS rate |
| The rules-only baseline within about 20 points of the scout's PASS rate | [#383](https://github.com/han33-dotcom/TechScout/issues/383), [#384](https://github.com/han33-dotcom/TechScout/issues/384): **not observed** (rules only 0 PASS of 20, C 15, A 17) | The model adds little over a catalogue search on these requests; the value is the catalogue, not the agent |
| An "accept" answer that is wrong on the live page (beyond price drift) | [#384](https://github.com/han33-dotcom/TechScout/issues/384) live check | The accept-or-review rule does not protect the buyer; every answer goes to review |
| Graders disagree with a person on misleading | [#308](https://github.com/han33-dotcom/TechScout/issues/308) agreement, spot-check | The misleading count, and T1, cannot be trusted at this n |
| A and C within the grader agreement margin | [#308](https://github.com/han33-dotcom/TechScout/issues/308): **observed** on holdout-20 (difference 2 PASS, margin 2.8) | No A-versus-C claim rests on the first pass alone; second pass pending ([#308](https://github.com/han33-dotcom/TechScout/issues/308)). `TODO(#308)`: the outcome and the design choice |
| USD per PASS or latency at the varied limit moves the recommendation | [#388](https://github.com/han33-dotcom/TechScout/issues/388) | The recommendation is conditional on that limit |
| An independent rerun misses the reported tables or the live range | [#394](https://github.com/han33-dotcom/TechScout/issues/394) | The result is not reproducible as stated |
| `TODO(#308)` | | |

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
