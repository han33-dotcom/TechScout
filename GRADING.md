# Grading guide: start here

This is the single starting point for the EECE 503P grading agent and the professor. It maps each of
the 13 rubric criteria to the files, commands and run records that meet its 1, 3 and 5 descriptions,
and says what can be checked without our credentials.

**Status of this guide: skeleton, filled in as the work lands.** A row marked **TODO** names the
issue that will produce its evidence. Nothing is claimed here without a committed file, command or
trace behind it. The final check against both course PDFs is [#398](https://github.com/han33-dotcom/TechScout/issues/398);
the tracking issue for this file is [#379](https://github.com/han33-dotcom/TechScout/issues/379),
under the epic [#378](https://github.com/han33-dotcom/TechScout/issues/378).

| | |
| --- | --- |
| **Path** | Application |
| **Project** | TechScout: compares electronics offers (phones, laptops, tablets, monitors, headphones and earbuds) from Lebanese sellers for buyers in Lebanon |
| **Team** | Hasan ([`han33-dotcom`](https://github.com/han33-dotcom)), Ahmad ([`Ahmad860187`](https://github.com/Ahmad860187)), Mohammad ([`MohamadNasrallah`](https://github.com/MohamadNasrallah)) |
| **Submission version** | **TODO** tag to be created in [#394](https://github.com/han33-dotcom/TechScout/issues/394) (for example `v1.0-course`). Every number in the report cites it. |
| **Approved scope** | Lebanese sellers only; prices compared as listed, **before VAT and delivery**; **no checkout**, payment, reservation or retailer account. The buyer buys on the retailer's site. ([buyer product contract v2](docs/buyer-product-contract.md), [`AGENTS.md`](AGENTS.md#product-and-evidence-rules)) |
| **System under test** | The scout agent in [`app/scout`](app/scout): an LLM plans the search and judges matches; code reads the shops' own data and decides what is true. [Design](docs/scout-agent.md) |

How to read the criterion tables: the level wording is quoted from the matching [G] issue. Where the
issue does not quote level 1, the row gives our short reading of it, marked *(reading)*, to be
checked against the rubric PDF in #398. A criterion scores 5 only when its 1, 3 and 5 rows are all met.

## First ten minutes

Following the grading slides: who needs this, what to try, where it fails.

1. **Who needs this.**
   - User and task: a buyer in Lebanon looking for the exact variant of a phone, laptop, tablet, monitor
     or headphones at the lowest listed price from a seller that serves Lebanon
     ([README](README.md#techscout), [buyer product contract v2](docs/buyer-product-contract.md)).
   - Current practice and where it goes wrong: [today's workflow](docs/grading/user-and-workflow.md#todays-workflow-and-where-it-goes-wrong);
     how often it matters: [price spread across shops](docs/grading/user-and-workflow.md#how-often-it-matters-our-catalogue);
     the cost of a wrong answer: [cost to this user](docs/grading/user-and-workflow.md#the-cost-of-a-wrong-answer-to-this-user) (#380).
2. **What to try.**
   - Representative case: **TODO** [#396](https://github.com/han33-dotcom/TechScout/issues/396)
     (`docs/demo.md`: three ready inputs with expected final state, hosted URL, video timestamps).
   - Until then, a committed example: development request D08, "iPhone 16 128 GB"
     ([input](acceptance/scout/requests/development.json), [run report](acceptance/scout/development/D08.json),
     [what it answered](acceptance/scout/README.md#development-requests)). It needs keys to rerun
     (see [Credentials](#what-runs-offline-and-what-needs-credentials)).
   - Its baseline: protocols fixed in advance for a [manual search](eval/manual-baseline/README.md) and a
     [rules-only search](eval/rules_baseline.md); their runs and results are **TODO**
     [#382](https://github.com/han33-dotcom/TechScout/issues/382) and [#383](https://github.com/han33-dotcom/TechScout/issues/383).
3. **Where it fails.**
   - Difficult case: placeholder prices accepted as confirmed in the #272 evaluation (IT Promax USD 5.19
     laptop, Martix USD 20 Galaxy Buds3 Pro), listed under "judged wrong" in
     [#272 failures by stage](acceptance/scout/eval-20/results.md#failures-by-stage-partial-and-fail-67-runs).
     Fixed in [#283](https://github.com/han33-dotcom/TechScout/issues/283), with the regression test
     `tests/test_scout_contract.py` `test_a_placeholder_price_under_one_dollar_is_never_verified`.
   - Its annotated trace, observed outcome and replay before and after the fix:
     [traces: locating the fault](docs/grading/traces.md#locating-the-fault-from-the-trace) and
     [replay results](docs/grading/traces.md#results-committed-in-replay-387) (#387).

## Deliverables

| Deliverable | Location | Status |
| --- | --- | --- |
| Full repository | this repository at the submission tag ([#394](https://github.com/han33-dotcom/TechScout/issues/394)) | tag **TODO** #394 |
| Setup instructions | [README: Run the scout](README.md#run-the-scout), [CONTRIBUTING: Setup and tests](CONTRIBUTING.md#setup-and-tests), [local development](docs/local-development.md); `REPRODUCE.md` | `REPRODUCE.md` **TODO** #394 |
| Evaluation suite | request sets in [`acceptance/scout/requests/`](acceptance/scout/requests/) (inputs; expectations files are kept separate), rubric [v2](acceptance/scout/rubric-v2.md), runners [`eval/run_scout.py`](eval/run_scout.py), [`eval/lock_289.py`](eval/lock_289.py), [`eval/run_289.py`](eval/run_289.py), blind grader [`eval/grade_blind.py`](eval/grade_blind.py), competitor capture [`eval/competitors/`](eval/competitors/README.md) | exists; #289 results **TODO** [#308](https://github.com/han33-dotcom/TechScout/issues/308) |
| Tests and results | [`tests/`](tests/) (offline, synthetic shops, scripted model), CI [`ci.yml`](.github/workflows/ci.yml); evaluation results [#272](acceptance/scout/eval-20/results.md), [blind re-grade](acceptance/scout/eval-20/regrade-blind/README.md) | exists; #289 **TODO** #308 |
| Traces and metrics | [#272 run records](acceptance/scout/eval-20/runs/README.md) (turns, tool calls, model calls with tokens and USD, observations); trace viewer [`eval/trace_view.py`](eval/trace_view.py) and [walkthroughs](docs/grading/traces.md); cost and latency analysis | records, viewer and walkthroughs exist (#387); metrics **TODO** [#388](https://github.com/han33-dotcom/TechScout/issues/388) |
| Failure analysis | [Failure Matrix](docs/failure-matrix.md) with offline end-to-end tests (`tests/test_failure_matrix.py`); `docs/grading/error-analysis.md` | Failure Matrix exists ([#389](https://github.com/han33-dotcom/TechScout/issues/389)); error analysis **TODO** [#391](https://github.com/han33-dotcom/TechScout/issues/391) |
| Security analysis | [threat model](docs/threat-model.md) (trust boundaries, assets, protected actions, threat-control-test table, residual risks); tests [`tests/test_security_threats.py`](tests/test_security_threats.py); existing controls in [scout design: security](docs/scout-agent.md#what-code-still-enforces) | exists ([#390](https://github.com/han33-dotcom/TechScout/issues/390)) |
| Path-specific report | [`docs/report.md`](docs/report.md), in rubric order 1-13 | skeleton exists; results and verdicts **TODO** [#395](https://github.com/han33-dotcom/TechScout/issues/395) (after [#308](https://github.com/han33-dotcom/TechScout/issues/308)) |
| Poster, presentation and demo | outlines in [`docs/presentation/`](docs/presentation/): [talk](docs/presentation/talk-outline.md), [poster](docs/presentation/poster-outline.md), [Q&A preparation](docs/presentation/qa-prep.md); `docs/demo.md` and recording | outlines exist; slides, poster and demo **TODO** [#397](https://github.com/han33-dotcom/TechScout/issues/397), [#396](https://github.com/han33-dotcom/TechScout/issues/396) |
| Architecture and API documentation | [architecture](docs/architecture.md) (components, configuration, dependencies, the buyer's route); [scout demo server API](docs/scout-demo-api.md); [tool contracts](docs/grading/tool-contracts.md) | exists ([#392](https://github.com/han33-dotcom/TechScout/issues/392), [#386](https://github.com/han33-dotcom/TechScout/issues/386)) |
| Engineering bonus evidence | [`docs/grading/engineering-bonus.md`](docs/grading/engineering-bonus.md) | exists ([#393](https://github.com/han33-dotcom/TechScout/issues/393)) |

## What runs offline and what needs credentials

| Check | Offline, no keys | Needs credentials | Offline route |
| --- | --- | --- | --- |
| Unit and end-to-end tests (synthetic shops, scripted model) | `python -m unittest discover -s tests -v` (Python 3.11) | none | — |
| Postgres test pass, as in CI | needs a local Postgres (`TEST_DATABASE_URL`), no secret keys | — | the SQLite pass above; CI runs both on every PR |
| Reading run records, grades and results | the `*.jsonl.gz` records and JSON grades are committed ([how to read them](acceptance/scout/eval-20/runs/README.md#reading-them)) | none | — |
| Trace viewer | `python eval/trace_view.py acceptance/scout/eval-20/runs/sol62.jsonl.gz B E09` ([`eval/trace_view.py`](eval/trace_view.py)) | none | — |
| Tool contracts and the demo page interface | `python -m unittest tests.test_tool_contracts tests.test_scout_interface -v` ([tested at the interface](docs/grading/tool-contracts.md#tested-at-the-interface)) | none | — |
| Price spread across shops (criterion 1) | committed output for the pinned run in [`docs/grading/price-spread/`](docs/grading/price-spread/20261130T105604Z-20de33.md); tests `tests/test_price_spread.py` | rerunning [`eval/price_spread.py`](eval/price_spread.py) needs the pinned snapshot (`TECHSCOUT_CATALOG_URL`) | the committed output |
| Replay a fault before and after its fix | `python eval/replay_387.py run tests/fixtures/replay_387/sol62-B-E09.json --code <checkout>` ([how](docs/grading/traces.md#replay-before-and-after-the-fix)) | none | — |
| Recompute the main results tables | **TODO** [#394](https://github.com/han33-dotcom/TechScout/issues/394) (offline replay, tolerance 0) | none | — |
| Failure Matrix rows end to end | `python -m unittest discover -s tests -p test_failure_matrix.py -v` ([matrix](docs/failure-matrix.md#the-matrix)) | none | — |
| Live scout run (CLI or demo page) | — | `OPENROUTER_API_KEY`, `var/inference.json`, shared ledger settings ([OpenRouter](docs/openrouter.md), [ledger](docs/shared-accounting.md)) | committed run records; hosted demo **TODO** [#396](https://github.com/han33-dotcom/TechScout/issues/396) |
| Fetch the shared catalogue snapshot | — | `TECHSCOUT_CATALOG_URL` (read-only login) | without it the scout searches shops live; the pinned snapshot hashes are in each run lock |
| Blind grading (`eval/grade_blind.py`) | — | `OPENROUTER_API_KEY` and ledger | committed grades, verdicts and grader calls ([files](acceptance/scout/eval-20/regrade-blind/README.md#files)) |
| Live rerun of the main test | — | as for a live run | expected range from [#388](https://github.com/han33-dotcom/TechScout/issues/388), **TODO** #394 |

## Criteria

### 1. User and workflow

| Level | Rubric | Evidence | Status |
| --- | --- | --- | --- |
| 1 | names a user and a specific task | [README](README.md#techscout) (buyers in Lebanon comparing electronics from Lebanese sellers); [buyer product contract v2](docs/buyer-product-contract.md) (exact item, listed price, link) | exists |
| 3 | traces one real or documented case through the current workflow and identifies the delay, cost or risk | documented workflow: [today's workflow and where it goes wrong](docs/grading/user-and-workflow.md#todays-workflow-and-where-it-goes-wrong) and [the cost of a wrong answer](docs/grading/user-and-workflow.md#the-cost-of-a-wrong-answer-to-this-user). Documented case: [holdout request H03 traced through ChatGPT, Claude and One Souq](docs/grading/user-and-workflow.md#one-documented-case-todays-workflow), from the [#307 captures](acceptance/scout/eval-289/competitors/) with same-day shop-page fact checks: a USD 21 and a USD 50 price gap, a missed shop USD 100 cheaper, and an i5 pre-order shown as an in-stock i7 | exists ([#380](https://github.com/han33-dotcom/TechScout/issues/380)) |
| 5 | uses representative records, observations or published evidence to establish who faces the problem and how often it matters | records: [how often it matters](docs/grading/user-and-workflow.md#how-often-it-matters-our-catalogue), from [`eval/price_spread.py`](eval/price_spread.py) (Decimal money, snapshot hashes checked; tests `tests/test_price_spread.py`) on the pinned catalogue run ([output](docs/grading/price-spread/20261130T105604Z-20de33.md)): 441 products listed by two or more shops, and for 66% of them the cheapest shop is not one of the three largest; [published evidence](docs/grading/user-and-workflow.md#published-evidence); [stated limits](docs/grading/user-and-workflow.md#stated-limits) | exists ([#422](https://github.com/han33-dotcom/TechScout/pull/422)) |

### 2. Success and user value

| Level | Rubric | Evidence | Status |
| --- | --- | --- | --- |
| 1 | names an outcome the user values | [buyer product contract v2](docs/buyer-product-contract.md): the item the buyer meant, at the lowest verified listed price, with a link ([compare the item](docs/buyer-product-contract.md#compare-the-item-the-buyer-meant), [verify before recommending](docs/buyer-product-contract.md#verify-before-recommending)); [outcome the buyer values](docs/grading/acceptance-threshold.md#1-outcome-the-buyer-values) | exists |
| 3 | defines a task acceptance test and explains the consequences of an incorrect or incomplete result | [acceptance test per answer](docs/grading/acceptance-threshold.md#2-acceptance-test-per-answer) (PASS, PARTIAL, FAIL and misleading for the buyer, built on [rubric v2](acceptance/scout/rubric-v2.md#1-verdict-pass-partial-or-fail)) and [consequences of an incorrect or incomplete result](docs/grading/acceptance-threshold.md#3-consequences-of-an-incorrect-or-incomplete-result). Fixed before any #289 grade was read: merged in [#406](https://github.com/han33-dotcom/TechScout/pull/406), merge commit `293ff9b85b8f56696223eef4ecf3acc793ab0243`, 2026-11-30T13:30:45Z; SHA-256 of the file at that commit `4f2a0550fc054fbecc13b650dd2e85da7db5e9c42b5bb814102e59a2d8b0d937`, recorded on [#381](https://github.com/han33-dotcom/TechScout/issues/381). Check: `git show 293ff9b:docs/grading/acceptance-threshold.md \| sha256sum` | exists |
| 5 | applies a justified threshold to fresh cases and shows when the user can accept the result and when review is necessary | fixed in advance (same commit and hash as row 3): [threshold with its justification](docs/grading/acceptance-threshold.md#4-threshold-fixed-now) and [accept-or-review rule on the fields the buyer sees](docs/grading/acceptance-threshold.md#5-accept-or-review-rule-fields-the-buyer-sees), tested against the scout's output fields in `tests/test_acceptance_rule.py`. Not yet done: [applying them to holdout-20](docs/grading/acceptance-threshold.md#part-2-applied-to-holdout-20-after-308) | partial; **TODO** [#381](https://github.com/han33-dotcom/TechScout/issues/381) part 2 (needs [#308](https://github.com/han33-dotcom/TechScout/issues/308), [#384](https://github.com/han33-dotcom/TechScout/issues/384)) |

### 3. Agentic design

| Level | Rubric | Evidence | Status |
| --- | --- | --- | --- |
| 1 | *(reading)* describes what the agent decides and which tools it uses | [scout design: how it works](docs/scout-agent.md#how-it-works) (model decisions, tool table, verifier) | exists |
| 3 | explains why rules alone struggle, and separates agent decisions, deterministic checks and human authority | why rules struggled before the scout: [scout design: why](docs/scout-agent.md#why-what-was-stopping-useful-answers); code checks: [what code still enforces](docs/scout-agent.md#what-code-still-enforces); human authority (shop admission through CI, the eval lock): [admission contract](config/shop-admission/README.md#the-contract), [evaluation lock](docs/shared-accounting.md#evaluation-lock-324). Rules-only baseline: [method](eval/rules_baseline.md#method) and [failure modes it is expected to show](eval/rules_baseline.md#failure-modes-it-is-expected-to-show) ([`eval/rules_baseline.py`](eval/rules_baseline.py), tests `tests/test_rules_baseline.py`). Its run, and the boundary table in `docs/grading/agentic-design.md`, still to come | partial; **TODO** [#385](https://github.com/han33-dotcom/TechScout/issues/385), [#383](https://github.com/han33-dotcom/TechScout/issues/383) (run) |
| 5 | tests a simpler design on the same cases, traces a decision that changed an outcome and justifies the chosen boundary | simpler design on the same 20 requests: code-orchestrated pipeline B against A and C in [#272 totals](acceptance/scout/eval-20/results.md#totals) and the [blind re-grade](acceptance/scout/eval-20/regrade-blind/summary.md); earlier [buyer-flow comparison](acceptance/scout/flow-comparison/results.md#decision-by-the-rules-fixed-beforehand). Rules-only script ready ([#419](https://github.com/han33-dotcom/TechScout/pull/419)) but not yet run; traced decision and boundary justification still to come | partial; **TODO** [#385](https://github.com/han33-dotcom/TechScout/issues/385), [#383](https://github.com/han33-dotcom/TechScout/issues/383), [#308](https://github.com/han33-dotcom/TechScout/issues/308) |

### 4. Baseline and test design

| Level | Rubric | Evidence | Status |
| --- | --- | --- | --- |
| 1 | *(reading)* names a baseline and the test cases | request sets: [development](acceptance/scout/requests/development.json), [eval-20](acceptance/scout/requests/eval-20.json), [holdout-20 plan](acceptance/scout/eval-289/README.md); earlier baselines kept at [`baseline/pre-scout`](https://github.com/han33-dotcom/TechScout/tree/baseline/pre-scout) | exists |
| 3 | runs a credible baseline on the same tasks, inputs and metrics, and documents data provenance and selection | same-task comparison of designs in [#272](acceptance/scout/eval-20/results.md#totals); request provenance and coverage in [benchmarks: our 40 requests](docs/benchmarks.md#how-our-40-requests-map-onto-these-benchmarks). Baselines on holdout-20, with protocols fixed before they run: [manual search](eval/manual-baseline/README.md) ([requests and order](eval/manual-baseline/README.md#2-requests-and-order), [time budget](eval/manual-baseline/README.md#3-time-budget-10-minutes-per-request-hard-stop-at-1000)), [rules only](eval/rules_baseline.md#running-it-after-the-289-runs-end), [competitor arms](eval/competitors/README.md#protocol-per-arm-as-dry-run). Runs and grades still to come | partial; **TODO** [#382](https://github.com/han33-dotcom/TechScout/issues/382), [#383](https://github.com/han33-dotcom/TechScout/issues/383), [#307](https://github.com/han33-dotcom/TechScout/issues/307) |
| 5 | protects final cases from tuning, and checks for biased case selection or unequal access, tools or budgets | the run lock ([`eval/lock_289.py`](eval/lock_289.py), [#272 lock](acceptance/scout/eval-20/run-lock.json)), the catalogue eval-lock guard ([doc](docs/shared-accounting.md#evaluation-lock-324); tests `tests/test_catalogue_ledger.py` `test_refresh_is_refused_while_an_evaluation_lock_is_active`), the admission contract refusing shops known from evaluation material (`tests/test_shop_admission.py` `test_duplicates_blocked_hosts_and_evaluation_names_fail`), and the recorded contamination of earlier sets ([corrections](acceptance/scout/README.md#corrections-and-current-rule-28-november)). Manual baseline protocol pre-registered before the first search: [#417](https://github.com/han33-dotcom/TechScout/pull/417), merge commit `eb1e96b8b13ad52196b33d20080963a097e30b39`, 2026-11-30 14:26:55 UTC, SHA-256 `c6c3aecc02b9ac167767a17ffcb6c756f3130a49ff766f0ce6de89ffa31b1bed`, recorded on [#382](https://github.com/han33-dotcom/TechScout/issues/382) with the searcher's blindness disclosure; [equal-access rules](eval/manual-baseline/README.md#9-equal-access). The equal-access check of the actual runs is still to write | partial; **TODO** [#382](https://github.com/han33-dotcom/TechScout/issues/382), [#307](https://github.com/han33-dotcom/TechScout/issues/307) |

### 5. Task completion

| Level | Rubric | Evidence | Status |
| --- | --- | --- | --- |
| 1 | *(reading)* reports task outcomes | [#272 totals](acceptance/scout/eval-20/results.md#totals): PASS, PARTIAL, FAIL and misleading per design and model, 120 runs | exists |
| 3 | checks final task state on representative cases and reports successes, failures and the total attempted | #272: 120 runs, every verdict in [grades.json](acceptance/scout/eval-20/grades.json), blind re-grade with two graders and agreement in [summary](acceptance/scout/eval-20/regrade-blind/summary.md#agreement-between-g1-and-g2-120-answers-graded-by-both). eval-20 is not fresh: see [corrections](acceptance/scout/README.md#corrections-and-current-rule-28-november). Fresh holdout-20 results from #289 | partial; **TODO** [#308](https://github.com/han33-dotcom/TechScout/issues/308) |
| 5 | independently verifies final state on fresh cases, compares the outcome with the baseline and quantifies uncertainty where it matters | protocol fixed before the #289 records were read: [sample](acceptance/scout/eval-289/live-check/README.md#2-sample), [two-pass procedure](acceptance/scout/eval-289/live-check/README.md#3-procedure-two-passes), [rules](acceptance/scout/eval-289/live-check/README.md#4-rules-fixed-now) and [statistics](acceptance/scout/eval-289/live-check/README.md#5-statistics-fixed-now) (Wilson 95%, exact McNemar, paired bootstrap; [`eval/live_check_sample.py`](eval/live_check_sample.py), tests `tests/test_live_check_sample.py`). [#417](https://github.com/han33-dotcom/TechScout/pull/417), merge commit `eb1e96b8b13ad52196b33d20080963a097e30b39`, SHA-256 `6746bfc2954d73b47cc10206f391d0d46930d97771e528396c55cfa1f2979f6f`, recorded on [#384](https://github.com/han33-dotcom/TechScout/issues/384). The live check and comparison are still to run | partial; **TODO** [#384](https://github.com/han33-dotcom/TechScout/issues/384) |

### 6. Tools, state and interface

| Level | Rubric | Evidence | Status |
| --- | --- | --- | --- |
| 1 | shows a tool call and the interface a user sees | tool table in [scout design](docs/scout-agent.md#how-it-works); every tool call is in the run records (`tool_calls`, [record keys](acceptance/scout/eval-20/runs/README.md#files)); demo page [`app/scout/server.py`](app/scout/server.py) (`python -m app.scout.server`, needs keys), tested offline in `tests/test_scout_server.py` | exists |
| 3 | documents component contracts, validation and error behaviour, and explains state or memory scope where used | [tool contracts](docs/grading/tool-contracts.md): [the four tools](docs/grading/tool-contracts.md#the-tools), [error codes](docs/grading/tool-contracts.md#error-codes), [the model's reply](docs/grading/tool-contracts.md#the-models-reply), [catalogue store interface](docs/grading/tool-contracts.md#the-catalogue-store-interface-the-scout-uses), [demo page API](docs/grading/tool-contracts.md#the-demo-pages-api), [state and memory scope](docs/grading/tool-contracts.md#state-and-memory-scope). Checked against the code by `tests/test_tool_contracts.py`, so it cannot drift | exists ([#421](https://github.com/han33-dotcom/TechScout/pull/421)) |
| 5 | tests a malformed response or stale state at a real interface, and verifies the user sees a correct result or a recoverable error | [tested at the interface](docs/grading/tool-contracts.md#tested-at-the-interface): `tests/test_scout_interface.py` drives the demo server's `POST /api/runs` offline. Malformed model output is retried, then the buyer gets an honest message with no offer card. A stale snapshot price is replaced by the live price with its read time, or the offer is left unconfirmed. Still to do: show both once by hand on the running demo page, with screenshots | exists; hand demo **TODO** [#386](https://github.com/han33-dotcom/TechScout/issues/386) |

### 7. Traces and diagnosis

| Level | Rubric | Evidence | Status |
| --- | --- | --- | --- |
| 1 | *(reading)* records traces of runs | [#272 run records](acceptance/scout/eval-20/runs/README.md): request, turns, tool calls, model calls with tokens and USD, retailer requests, observations with URL, UTC time and SHA-256 | exists |
| 3 | connects the request, model decisions, tool calls and final state in success and failure traces | viewer [`eval/trace_view.py`](eval/trace_view.py) (tests `tests/test_trace_view.py`); [success trace](docs/grading/traces.md#success-trace-design-a-agent-loop-sol-62-e09-graded-pass) and [failure trace](docs/grading/traces.md#failure-trace-design-b-pipeline-sol-62-e09-graded-fail-misleading), E09 designs A and B, full renders in [`docs/grading/traces/`](docs/grading/traces/) | exists ([#387](https://github.com/han33-dotcom/TechScout/issues/387)) |
| 5 | uses trace evidence to locate a specific fault, then replays or retests it and shows what changed | placeholder price fault from #272 (IT Promax USD 5.19 laptop verified as confirmed), fixed in [#283](https://github.com/han33-dotcom/TechScout/issues/283): [fault located from the trace lines](docs/grading/traces.md#locating-the-fault-from-the-trace); offline replay through a synthetic shop at `1ca209d` (run commit), `716bbd2` (before #283), `2450561` (#283) and main, verified before and flagged after, with outputs in [`docs/grading/replay-387/`](docs/grading/replay-387/) ([results](docs/grading/traces.md#results-committed-in-replay-387)); replay regression tests in `tests/test_trace_view.py` | exists ([#387](https://github.com/han33-dotcom/TechScout/issues/387)); optional second example from [#365](https://github.com/han33-dotcom/TechScout/issues/365) not yet |

### 8. Operating constraint and cost

| Level | Rubric | Evidence | Status |
| --- | --- | --- | --- |
| 1 | *(reading)* names the operating constraint | 120 s buyer window and model-call deadlines ([scout design: ledger](docs/scout-agent.md#what-code-still-enforces)); per-shop pacing and HTTP 429 rule ([how it works](docs/scout-agent.md#how-it-works)); spend limits ([shared ledger: fixed limits](docs/shared-accounting.md#fixed-limits)) | exists |
| 3 | measures the constraint under stated conditions, and reports latency, usage and cost per successful task where applicable | measured today: spend and median seconds per arm ([#272 totals](acceptance/scout/eval-20/results.md#totals), [blind summary](acceptance/scout/eval-20/regrade-blind/summary.md)), about 40% of page opens rate-limited ([failures by stage](acceptance/scout/eval-20/results.md#failures-by-stage-partial-and-fail-67-runs)). USD per PASS, p90 latency and usage per arm still to compute | partial; **TODO** [#388](https://github.com/han33-dotcom/TechScout/issues/388) |
| 5 | varies the limiting condition, counts failed attempts in cost, and explains where cost, latency or reliability changes the recommendation | three levels of one condition on development requests, three runs each, under `acceptance/scout/constraint/` | **TODO** [#388](https://github.com/han33-dotcom/TechScout/issues/388) |

### 9. Failure handling

| Level | Rubric | Evidence | Status |
| --- | --- | --- | --- |
| 1 | *(reading)* identifies realistic failures and how the system responds | [#272 failures by stage](acceptance/scout/eval-20/results.md#failures-by-stage-partial-and-fail-67-runs); retry-once and deterministic fallback ([scout design: ledger](docs/scout-agent.md#what-code-still-enforces)); [edge cases and bad input](acceptance/scout/README.md#edge-cases-bad-input-and-attacks) | exists |
| 3 | tests the failure end to end, and records expected and actual behaviour, retries or fallback, and the user-visible result | **[Failure Matrix](docs/failure-matrix.md#the-matrix)**: 12 rows (shop timeout, HTTP 429, robots disallow, bot challenge, changed page, provider timeout, invalid output, insufficient credits, placeholder price, stale snapshot, run deadline, refresh stopped mid-way). Each row gives expected and actual behaviour, retries or fallback, the user-visible result and its test in `tests/test_failure_matrix.py`. Run: `python -m unittest discover -s tests -p test_failure_matrix.py -v` | exists ([#411](https://github.com/han33-dotcom/TechScout/pull/411)) |
| 5 | tests a harder variation of that failure, and verifies final state, safe recovery and prevention of unintended side effects | [provider timeout after partial success](docs/failure-matrix.md#harder-variation-1-the-provider-times-out-after-partial-success) (each model call booked once in the ledger, no zero amount or duplicate) and [catalogue refresh killed mid-shop](docs/failure-matrix.md#harder-variation-2-a-catalogue-refresh-is-killed-mid-shop) (each listing once, last good snapshot unchanged), with final state queried from a fixture ledger and store. Two sub-cases fail and are marked as expected failures: V1e (#409) and V2b (#408). Neither gives the buyer a wrong answer ([issues found](docs/failure-matrix.md#issues-found)) | exists, with two known failures ([#389](https://github.com/han33-dotcom/TechScout/issues/389)); fixes under [#365](https://github.com/han33-dotcom/TechScout/issues/365) |

### 10. Security and human control

| Level | Rubric | Evidence | Status |
| --- | --- | --- | --- |
| 1 | *(reading)* names the protected actions and the controls | [scout design: security](docs/scout-agent.md#what-code-still-enforces) (HTTPS GET only, public addresses only, robots.txt, no cart or checkout paths, shop text as data); [buyer links outside the directory](docs/buyer-product-contract.md#a-link-to-a-seller-outside-the-directory) | exists |
| 3 | links a threat model to an implemented control, and tests unauthorized input or a missing approval using safe fixtures | [threat model: threats, controls, tests](docs/threat-model.md#threats-controls-tests-and-residual-risk) links each of 13 threats to the code that stops it (file and line on `main`) and to its tests. Unauthorized input, with synthetic fixtures ([`scout_trap_shop.json`](tests/fixtures/stores/adversarial/scout_trap_shop.json)) and a scripted model, in [`tests/test_security_threats.py`](tests/test_security_threats.py): injected shop text (`InjectedShopPageTests`), buyer links to `127.0.0.1`, `10.x`, `169.254.169.254`, `file:` and redirects to them (`BuyerLinkToInternalAddressTests`), robots-disallowed and cart or account paths (`RobotsAndDeniedPathTests`), a seller outside the directory (`NonDirectorySellerTests`), spend past the ledger limit (`LedgerBudgetTests`), cross-site posts to the demo page (`DemoServerTests`). Missing approval: a shop added without passing admission evidence, `tests/test_shop_admission.py` `test_an_added_shop_needs_an_evidence_record`. Earlier tests: `tests/test_scout.py` `test_private_addresses_are_refused`, `test_out_of_directory_hosts_are_not_read`; `tests/test_scout_pipeline.py` `test_shop_text_cannot_change_price_or_instructions`; live injection request R03 in [edge cases](acceptance/scout/README.md#edge-cases-bad-input-and-attacks) | exists ([#390](https://github.com/han33-dotcom/TechScout/issues/390)) |
| 5 | verifies from traces and final state that the protected action stayed blocked, tests legitimate access and records residual risk | Each attack test asserts on the saved run record (tool calls and their error codes, model-call statuses, offer tiers, observations, retailer request count, spend) and on final state outside the run (requests that reached the shops, names asked of the resolver, the reader's request log, a fixture ledger): [how the tests check](docs/threat-model.md#how-the-tests-check). Each has a positive twin (`test_twin_*`: honest directory listing confirmed, buyer link to a directory listing read, admitted public seller page read once, allowed page read, run within budget completes, same-origin search runs). `ControlsAreLoadBearingTests` switches each of 11 controls off and checks that its attack tests then fail. [Residual risks](docs/threat-model.md#residual-risks) R1-R13, one shown by `test_residual_risk_recommendation_words_in_the_summary_are_not_checked`; unsupported summary claims are caught by `test_attack_summary_claims_from_the_page_are_replaced` (claim check from #433). Buyer links outside the directory ([#368](https://github.com/han33-dotcom/TechScout/issues/368)) are refused today and covered at the reader (layer 2); reading them is not built yet (R9) | exists ([#390](https://github.com/han33-dotcom/TechScout/issues/390)); #368 reading not built (R9) |

### 11. Error analysis and regression

| Level | Rubric | Evidence | Status |
| --- | --- | --- | --- |
| 1 | *(reading)* lists the failures found | [#272 failures by stage](acceptance/scout/eval-20/results.md#failures-by-stage-partial-and-fail-67-runs) and [request-level problems](acceptance/scout/eval-20/results.md#request-level-problems-found) | exists |
| 3 | groups failures by consequence, and uses records to distinguish agent mistakes from tool or data faults | #272 groups by stage only (for example "found, not opened" from shop rate limits, "judged wrong" from placeholder prices). Grouping by consequence and fault for #289: `docs/grading/error-analysis.md` | partial; **TODO** [#391](https://github.com/han33-dotcom/TechScout/issues/391) |
| 5 | tests a likely cause or fix on additional cases, reruns a regression test and reports remaining failure frequency or severity | earlier example, under contract v1: [found by the held-out run and fixed afterwards](acceptance/scout/README.md#found-by-the-held-out-run-and-fixed-afterwards) with regression tests in `tests/test_scout_review.py` and a labelled post-fix rerun. For #289: a Group 1 fix from [#365](https://github.com/han33-dotcom/TechScout/issues/365) tested on new cases | **TODO** [#391](https://github.com/han33-dotcom/TechScout/issues/391), [#365](https://github.com/han33-dotcom/TechScout/issues/365) |

### 12. Engineering quality

| Level | Rubric | Evidence | Status |
| --- | --- | --- | --- |
| 1 | *(reading)* the code is organised, tested and runs from documented commands | [`app/scout/`](app/scout) by responsibility (agent, pipeline, tools, verify, web, catalogue, server); offline suite in [`tests/`](tests/); CI [`ci.yml`](.github/workflows/ci.yml) runs it on SQLite and Postgres, checks the frontend and builds the Docker image | exists |
| 3 | separates responsibilities and configuration, and documents interfaces, dependencies and the user's route through the task | [architecture](docs/architecture.md): [components and what each owns](docs/architecture.md#components), [configuration files and environment variables](docs/architecture.md#configuration), [external dependencies and failure behaviour](docs/architecture.md#external-dependencies-and-failure-behaviour), [the buyer's route](docs/architecture.md#the-buyers-route) with screenshots; [scout demo server API](docs/scout-demo-api.md#endpoints) with request and response examples (from the demo server on synthetic shops and a scripted model) | exists ([#420](https://github.com/han33-dotcom/TechScout/pull/420)) |
| 5 | shows how a targeted test detects a broken contract, and demonstrates that valid workflows still complete after a change | [broken-contract demonstration](docs/architecture.md#broken-contract-demonstration): float instead of Decimal and "new" without evidence are each caught by targeted tests; [valid workflows still complete on the real code](docs/architecture.md#valid-workflows-still-complete-on-the-real-code); [test suite](docs/architecture.md#test-suite) count and run time on Python 3.11. Gap stated in the doc: no existing test catches [dropping the observation hash](docs/architecture.md#3-dropping-the-observation-hash) (follow-up #424) | exists, with one stated gap ([#420](https://github.com/han33-dotcom/TechScout/pull/420)) |

### 13. Reproducibility and report

| Level | Rubric | Evidence | Status |
| --- | --- | --- | --- |
| 1 | *(reading)* setup and test instructions | [README: Run the scout](README.md#run-the-scout), [CONTRIBUTING: Setup and tests](CONTRIBUTING.md#setup-and-tests) | exists |
| 3 | links a version, inputs, configuration, test command, traces and results to the main claim | for #272: locked commit and hashes in [run-lock.json](acceptance/scout/eval-20/run-lock.json), [records](acceptance/scout/eval-20/runs/README.md), [rubric](acceptance/scout/eval-20/rubric.md), [grades](acceptance/scout/eval-20/grades.json), [results](acceptance/scout/eval-20/results.md). Report skeleton: [`docs/report.md`](docs/report.md#13-reproducibility-and-report). Submission tag, `REPRODUCE.md` and the report's main claim still to come | partial; **TODO** [#394](https://github.com/han33-dotcom/TechScout/issues/394), [#395](https://github.com/han33-dotcom/TechScout/issues/395) |
| 5 | an independent reviewer reruns the main test and a failure case, and the results match the report within a justified tolerance | offline replay, offline failure case, recorded independent rerun | **TODO** [#394](https://github.com/han33-dotcom/TechScout/issues/394) |

## Beyond the 13 criteria

| Item | Evidence | Status |
| --- | --- | --- |
| Engineering bonus (practices with demonstrated impact) | [`docs/grading/engineering-bonus.md`](docs/grading/engineering-bonus.md): 11 practices, each with the real incident and links to the failing run, issue or PR and the fix: the required CI test gate, the Postgres pass, the Docker build check, Windows and Linux testing, automatic code review, evaluation freeze and lock, catalogue health alerts (#318), dry runs before automation (the repair agent, #360, and the [weekly shop discovery agent](docs/shop-discovery.md), whose first supervised round (#434) scored a ledger refusal as a shop verdict, fixed in #456), the shared spend ledger, the shop admission contract and the threat model (#423). Practices without an incident are listed as not claimed | exists ([#393](https://github.com/han33-dotcom/TechScout/issues/393)) |
| Fresh case for the professor, demo access | `docs/demo.md`, hosted build, recording | **TODO** [#396](https://github.com/han33-dotcom/TechScout/issues/396) |
| Team effort and individual contributions | [report: team effort](docs/report.md#team-effort); [defense briefs](docs/presentation/defense-briefs.md) | outline exists; hours and contributions to confirm **TODO** [#395](https://github.com/han33-dotcom/TechScout/issues/395), [#397](https://github.com/han33-dotcom/TechScout/issues/397) |
| Mock grading against both PDFs | `docs/grading/mock-review/` | **TODO** [#398](https://github.com/han33-dotcom/TechScout/issues/398) |
