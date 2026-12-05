# Grading guide: start here

This is the starting point for the EECE 503P grading agent and the professor (Application path). It maps each of the
13 rubric criteria to the files, commands and records that meet its 1, 3 and 5 descriptions. Names follow the
[glossary](docs/glossary.md); the argument is in the [report](docs/report.md).

| | |
| --- | --- |
| **Project** | TechScout: a chat that finds the phone, laptop, tablet, monitor or headphones a buyer in Lebanon wants at the lowest listed price from a reviewed Lebanese shop, with a link to the exact listing |
| **Team** | Hasan ([`han33-dotcom`](https://github.com/han33-dotcom)), Ahmad ([`Ahmad860187`](https://github.com/Ahmad860187)), Mohammad ([`MohamadNasrallah`](https://github.com/MohamadNasrallah)) |
| **Version** | tag `v1.0-course` |
| **Try it** | https://18-199-4-148.sslip.io, passcode `ZbN6hG4wStNtZPPvPGqS` ([what to try](docs/demo.md)) |
| **System under test** | The TechScout page with the **Agentic engine** ([`experiments/agentic`](experiments/agentic/README.md), [`app/scout/agentic_turns.py`](app/scout/agentic_turns.py)); the earlier engine, **Scout** ([`app/scout`](app/scout/)), is one setting away and is the subject of the earlier evaluations. On 5 Dec, after the evaluation, three checker fixes found by the new tests were added ([#701](https://github.com/han33-dotcom/TechScout/pull/701), [#704](https://github.com/han33-dotcom/TechScout/pull/704)); stages 1 and 2 ran the code at `c900517` without them |
| **Scope** | Lebanese shops in the shop directory; the shop's listed price (VAT and delivery are not checked); no checkout, payment or account. The buyer buys on the shop's site ([buyer product contract](docs/buyer-product-contract.md)) |
| **Rerun without keys** | [REPRODUCE.md](REPRODUCE.md): `python eval/reproduce.py` rebuilds the headline tables (10 of 10 match); `python eval/reproduce.py --failure` runs a failure case |

## The first fifteen minutes

1. **Who needs it** (2 min): [user and workflow](docs/grading/user-and-workflow.md) — today's search shop by shop, a
   documented case (H03), and how often it matters (438 products in two or more shops; for 66% the cheapest shop is not
   one of the three largest).
2. **What it does** (3 min): sign in at the address above and type `Sony WH-CH520 headphones under $50`
   ([more requests and what should happen](docs/demo.md)).
3. **The headline** (3 min): [stage 2 results](acceptance/scout/agentic-experiment/stage-2/RESULTS.md) — safe on 28 of
   30 new sealed requests, better than five other assistants by the test fixed before the run. On strict PASS (15 of 30)
   it is not shown better than the same model alone ([strict.md](acceptance/scout/agentic-experiment/stage-2/strict.md)).
4. **Where it failed** (4 min): the pass bar missed on rule T1 ([verdict](docs/grading/acceptance-threshold.md#part-2-applied-to-holdout-20-after-308)),
   the sealed comparison where Scout could not be shown better ([results](acceptance/scout/comparison-610/grades/README.md)),
   and how those failures led to the current design ([design history](docs/design-history.md)).
5. **Check a number** (3 min): `python eval/reproduce.py` ([REPRODUCE.md](REPRODUCE.md)).

## Deliverables

| Deliverable | Where |
| --- | --- |
| Full repository | this repository at tag `v1.0-course` |
| Setup instructions | [README](README.md#run-the-scout), [REPRODUCE.md](REPRODUCE.md), [CONTRIBUTING](CONTRIBUTING.md) |
| Evaluation suite | request sets in [`acceptance/scout/requests/`](acceptance/scout/requests/) and the sealed files in each evaluation folder; rubrics ([v2](acceptance/scout/rubric-v2.md), [#614](acceptance/scout/comparison-610/README.md)); runners and graders in [`eval/`](eval/README.md); every evaluation with its status in the [evidence index](acceptance/scout/README.md) |
| Tests and results | [`tests/`](tests/) (about 3,300 offline tests; [CI](.github/workflows/ci.yml) on SQLite and Postgres plus the Docker build); results in the [evidence index](acceptance/scout/README.md) |
| Traces and metrics | run records with every model call, tool call and page read ([how to read them](acceptance/scout/eval-20/runs/README.md)); the Agentic engine's transcripts in each stage folder; [traces](docs/grading/traces.md); [cost and latency](acceptance/scout/constraint/README.md), [Agentic engine cost](acceptance/scout/agentic-experiment/cost.md) |
| Failure analysis | [Failure Matrix](docs/failure-matrix.md), [error analysis](docs/grading/error-analysis.md) |
| Security analysis | [threat model](docs/threat-model.md), [`tests/test_security_threats.py`](tests/test_security_threats.py), [`tests/test_agentic_threats.py`](tests/test_agentic_threats.py) |
| Path-specific report | [docs/report.md](docs/report.md) |
| Live demo | [docs/demo.md](docs/demo.md) |
| Architecture and API | [architecture](docs/architecture.md), [TechScout page API](docs/scout-demo-api.md), [tool contracts](docs/grading/tool-contracts.md) |
| Design history and decisions | [design history](docs/design-history.md), [decision log](docs/decisions.md) |

## What runs offline and what needs credentials

| Check | Command (no keys unless stated) |
| --- | --- |
| All tests | `python -m unittest discover -s tests -v` (about 12 min); a one-minute subset is in [REPRODUCE.md](REPRODUCE.md#2-run-the-tests) |
| Rebuild the headline tables | `python eval/reproduce.py` |
| A failure case end to end | `python eval/reproduce.py --failure`, or all Failure Matrix rows: `python -m unittest discover -s tests -p test_failure_matrix.py -v` |
| Read a run step by step | `python eval/trace_view.py acceptance/scout/eval-20/runs/sol62.jsonl.gz B E09` |
| Replay a fault before and after its fix | `python eval/replay_387.py run tests/fixtures/replay_387/sol62-B-E09.json --code <checkout>` ([how](docs/grading/traces.md#replay-before-and-after-the-fix)) |
| Tool contracts and the page's interface | `python -m unittest discover -s tests -p "test_*contracts.py" -v` and `python -m unittest discover -s tests -p "test_*interface.py" -v` |
| Verify a sealed file's hash | `git show HEAD:acceptance/scout/agentic-experiment/stage-2/sealed-items.json \| sha256sum` ([hashes](REPRODUCE.md#5-check-the-sealed-files)) |
| Use the product | the hosted page above (passcode given above) |
| A live run or a new grading | needs an OpenRouter key and the shared ledger settings ([REPRODUCE.md: what needs keys](REPRODUCE.md#7-what-needs-keys)) |

## Criteria

Each table quotes the rubric's 1, 3 and 5 descriptions (cumulative) and gives the evidence.

### 1. User and workflow

| Level | Rubric | Evidence |
| --- | --- | --- |
| 1 | Names a user and a specific task | A buyer in Lebanon looking for the exact variant at the lowest listed price ([the user and the task](docs/grading/user-and-workflow.md#the-user-and-the-task)) |
| 3 | Traces one real or documented case through the current workflow. Identifies the delay, cost, or risk | [Today's workflow](docs/grading/user-and-workflow.md#todays-workflow-and-where-it-goes-wrong); holdout request H03 traced through ChatGPT, Claude and One Souq with same-day page checks: USD 21 and USD 50 gaps, a shop USD 100 cheaper missed, an i5 pre-order shown as an in-stock i7 ([case](docs/grading/user-and-workflow.md#one-documented-case-todays-workflow)) |
| 5 | Uses representative records, observations, or published evidence to establish who faces the problem and how often it matters | The pinned catalogue snapshot (47 shops, 222,662 rows): 438 products in two or more shops, cheapest shop not one of the three largest for 66%, phones' median gap USD 85 ([price spread](docs/grading/price-spread/20261130T105604Z-20de33.md), [`eval/price_spread.py`](eval/price_spread.py), `tests/test_price_spread.py`); [published evidence](docs/grading/user-and-workflow.md#published-evidence) |

### 2. Success and user value

| Level | Rubric | Evidence |
| --- | --- | --- |
| 1 | Names an outcome the user values | The item the buyer meant, at the lowest verified listed price, with a link ([outcome](docs/grading/acceptance-threshold.md#1-outcome-the-buyer-values)) |
| 3 | Defines a task acceptance test and explains the consequences of an incorrect or incomplete result | PASS, PARTIAL, FAIL and misleading per answer ([acceptance test](docs/grading/acceptance-threshold.md#2-acceptance-test-per-answer)); [consequences](docs/grading/acceptance-threshold.md#3-consequences-of-an-incorrect-or-incomplete-result) |
| 5 | Applies a justified threshold to fresh cases. Shows when the user can accept the result and when review is necessary | Threshold fixed before any holdout grade was read (merge `293ff9b`, hash on [#381](https://github.com/han33-dotcom/TechScout/issues/381)) and applied unmoved: **not met** (rule T1: one misleading answer, H03) ([verdict](docs/grading/acceptance-threshold.md#part-2-applied-to-holdout-20-after-308), [tables](acceptance/scout/eval-289/threshold-381-384/results.md)); accept or review on the fields the buyer sees: 6 accept, 14 review, none of the accepted wrong (`tests/test_acceptance_rule.py`). The error analysis later found that H03's claim is on the page, after the grading dossier's 400-character cut; the verdict stands as graded under the pre-registered rule ([error analysis](docs/grading/error-analysis.md#1-every-non-pass-techscout-answer-in-289)). For the Agentic engine, Amendment 7 fixed the claim measure and test before stage 2 ([protocol](acceptance/scout/agentic-experiment/PROTOCOL.md)); when a buyer can rely on a card and when to check: [report](docs/report.md#2-success-and-user-value) |

### 3. Agentic design

How the design got here, generation by generation: [design history](docs/design-history.md).

| Level | Rubric | Evidence |
| --- | --- | --- |
| 1 | Identifies a decision the agent makes | Which searches to run, which pages to open, which offers fit, what to ask and say ([Agentic engine](experiments/agentic/README.md), [agentic design](docs/grading/agentic-design.md)) |
| 3 | Explains why rules alone struggle. Separates agent decisions, deterministic checks, and human authority | [Why rules alone struggle](docs/grading/agentic-design.md#2-why-rules-alone-struggle) (Rules only 0 of 20 on the holdout set); [the boundary](docs/grading/agentic-design.md#1-the-boundary) for Scout and [for the Agentic engine](docs/grading/agentic-design.md) (model, code checks in `experiments/agentic/verify.py`, people: shop admission and spend limits) |
| 5 | Tests a simpler design on the same cases. Traces a decision that changed an outcome and justifies the chosen boundary | Simpler designs on the same cases: Rules only 0/20, Scout Pipeline 5/20 against Scout Loop 16/20 ([#272](acceptance/scout/eval-20/results.md#totals)); GPT-6.2 Sol alone 20/30 safe against the Agentic engine's 28/30 ([stage 2](acceptance/scout/agentic-experiment/stage-2/RESULTS.md)). Traced decisions: H02 ([agentic design](docs/grading/agentic-design.md#4-one-traced-decision-that-changed-an-outcome-h02)) and one from stage 2 ([agentic design](docs/grading/agentic-design.md)). Why the boundary moved: [design history, step 10-11](docs/design-history.md#10-sealed-comparison-610-2-4-dec) |

### 4. Baseline and test design

| Level | Rubric | Evidence |
| --- | --- | --- |
| 1 | Names the current practice or a simple alternative | Shop-by-shop search, One Souq, general assistants, Rules only ([report](docs/report.md#4-baseline-and-test-design)) |
| 3 | Runs a credible baseline on the same tasks, inputs, and metrics. Documents data provenance and selection | Holdout: five baselines on the same 20 requests, graded blind in one pool ([tables](acceptance/scout/eval-289/grades/tables.md#holdout-20-fresh-the-headline), [captures](acceptance/scout/eval-289/competitors/run-log.md)); stage 2: five arms on the same 30 sealed requests ([arms and settings](acceptance/scout/agentic-experiment/stage-1/README.md), [stage 2](acceptance/scout/agentic-experiment/stage-2/README.md)); provenance per set in the [evidence index](acceptance/scout/README.md) and [glossary](docs/glossary.md#request-sets) |
| 5 | Protects final cases from tuning. Checks for biased case selection or unequal access, tools, or budgets | Sealed files with hashes posted before any run, now published ([stage 2 items](acceptance/scout/agentic-experiment/stage-2/sealed-items.json), [#610 items](acceptance/scout/comparison-610/comparison-610.json)); run locks ([#289](acceptance/scout/eval-289/run-lock.json)); the evaluation lock and the admission contract refusing evaluation names (`tests/test_catalogue_ledger.py`, `tests/test_shop_admission.py`); unequal access checked by a strict re-score on top picks only ([strict re-score](acceptance/scout/eval-289/strict-rescore/strict-rescore.md)) and stated per arm ([limitations](acceptance/scout/eval-289/grades/README.md#limitations), [report](docs/report.md#4-baseline-and-test-design)) |

### 5. Task completion

| Level | Rubric | Evidence |
| --- | --- | --- |
| 1 | Shows one completed task | A recorded run with its answer and trace ([traces](docs/grading/traces.md)) |
| 3 | Checks final task state on representative cases. Reports successes, failures, and the total attempted | Holdout: 20 attempted per arm, 278 answers graded, none ungraded; Scout Loop 17 / 2 / 1, one misleading ([tables](acceptance/scout/eval-289/grades/tables.md)); stage 2: 30 attempted per arm, 180 graded; safe 28 / 20 / 17 / 17 / 9 / 5; strict PASS 15 / 7 / 5 / 7 / 1 / 3 ([strict.md](acceptance/scout/agentic-experiment/stage-2/strict.md)): on strict PASS the fixed test does not show the Agentic engine better than GPT-6.2 Sol alone |
| 5 | Independently verifies final state on fresh cases. Compares the outcome with the baseline and quantifies uncertainty where it matters | Live check: 39 offers re-opened about 24 h later, 38 right (97%, 87-100%); 17 of the 39 said "new" on pages that state no condition, reported and not counted as wrong under the rule fixed before the check ([results](acceptance/scout/eval-289/live-check/results.md)); paired tests with Wilson ranges: holdout McNemar p = 0.0005, bootstrap +0.70 (+0.45 to +0.90) ([paired test](acceptance/scout/eval-289/threshold-381-384/results.md)); stage 2 Holm p ≤ 0.02 against each arm, bootstrap lower bounds above 0 ([test](acceptance/scout/agentic-experiment/stage-2/RESULTS.md#the-test-amendment-7)) |

### 6. Tools, state, and interface

| Level | Rubric | Evidence |
| --- | --- | --- |
| 1 | Shows a tool call and the interface a user sees | Tool calls in every run record and transcript; the TechScout page ([demo](docs/demo.md), [architecture: the buyer's route](docs/architecture.md#the-buyers-route)) |
| 3 | Documents component contracts, validation, and error behavior. Explains state or memory scope where used | [Tool contracts](docs/grading/tool-contracts.md) for Scout and the Agentic engine, the conversation API, error codes, and state and memory scope; kept in step with the code by `tests/test_tool_contracts.py` and `tests/test_agentic_contracts.py` |
| 5 | Tests a malformed response or stale state at a real interface. Verifies that the user sees a correct result or a recoverable error | `tests/test_scout_interface.py` and `tests/test_agentic_interface.py` drive the page's API: malformed model output, stale catalogue price, quote not on a page, pick over the maximum, each checked on what the buyer sees and the saved state ([tested at the interface](docs/grading/tool-contracts.md#tested-at-the-interface)); a real bug found this way and fixed (a final answer without a message let unchecked prices through) |

### 7. Traces and diagnosis

| Level | Rubric | Evidence |
| --- | --- | --- |
| 1 | Shows a trace from one run | [Run records](acceptance/scout/eval-20/runs/README.md), [`eval/trace_view.py`](eval/trace_view.py) |
| 3 | Connects the request, model decisions, tool calls, and final state in success and failure traces | [Success and failure traces](docs/grading/traces.md) for Scout (E09) and the Agentic engine (stage 2 C02 and S06), with the Agentic engine's run records (tool-call order, model calls with time and cost) in [`stage-2/records/agentic/`](acceptance/scout/agentic-experiment/stage-2/records/agentic/) |
| 5 | Uses trace evidence to locate a specific fault. Replays or retests it and shows what changed | The USD 5.19 placeholder price located from the trace lines and replayed before and after the fix ([locating the fault](docs/grading/traces.md#locating-the-fault-from-the-trace), [replay results](docs/grading/traces.md#results-committed-in-replay-387), `tests/test_trace_view.py`) |

### 8. Operating constraint and cost

| Level | Rubric | Evidence |
| --- | --- | --- |
| 1 | Names a real operating constraint | 120 s per buyer message, USD 1.50 per conversation and USD 10 a day on the page, per-shop request pacing ([report](docs/report.md#8-operating-constraint-and-cost)) |
| 3 | Measures it under stated conditions. Reports relevant latency, usage, and cost per successful task where applicable | Scout: median latency, model calls, tokens and USD per PASS counting every run ([constraint and cost](acceptance/scout/constraint/README.md), [tables](acceptance/scout/constraint/records-analysis.md)); the Agentic engine: [cost.md](acceptance/scout/agentic-experiment/cost.md) |
| 5 | Varies the limiting condition. Counts failed attempts in cost and explains where cost, latency, or reliability changes the recommendation | Run time limits of 60, 90 and 120 s, three repeats each, crashed and hung attempts counted ([varied](acceptance/scout/constraint/varied/README.md)); [where cost changes the recommendation](acceptance/scout/constraint/records-analysis.md#where-cost-changes-the-recommendation) |

### 9. Failure handling

| Level | Rubric | Evidence |
| --- | --- | --- |
| 1 | Records one realistic failure in the Failure Matrix | [Failure Matrix](docs/failure-matrix.md#the-matrix) |
| 3 | Tests the failure end to end. Records expected and actual behavior, retries or fallback, and the user-visible result | Every row has expected and actual behaviour, retries or fallback, the buyer-visible result, final state and its test (`tests/test_failure_matrix.py`, `tests/test_agentic_failures.py`), including the Agentic engine's rows |
| 5 | Tests a harder variation of that failure. Verifies final state, safe recovery, and prevention of unintended side effects | [Provider timeout after partial success](docs/failure-matrix.md#harder-variation-1-the-provider-times-out-after-partial-success) and [refresh killed mid-shop](docs/failure-matrix.md#harder-variation-2-a-catalogue-refresh-is-killed-mid-shop), final state queried from a fixture ledger and store; the Agentic engine's harder variation in the same document |

### 10. Security and human control

| Level | Rubric | Evidence |
| --- | --- | --- |
| 1 | Identifies a credible threat and a protected action or data item | [Threat model](docs/threat-model.md): trust boundaries, assets, protected actions |
| 3 | Links a threat model to an implemented control. Tests unauthorized input or a missing approval using safe fixtures | Each threat linked to its control in code and its tests ([threats, controls, tests](docs/threat-model.md#threats-controls-tests-and-residual-risk)), including the Agentic engine's (web search results, LebTech data, pages outside the directory); synthetic fixtures and scripted models in `tests/test_security_threats.py` and `tests/test_agentic_threats.py`; a shop added without admission evidence refused (`tests/test_shop_admission.py`) |
| 5 | Verifies from traces and final state that the protected action stayed blocked. Tests legitimate access and records residual risk | Attack tests assert on the saved record and state outside the run; each has an honest twin; switching each control off makes its attack test fail ([how the tests check](docs/threat-model.md#how-the-tests-check)); [residual risks](docs/threat-model.md#residual-risks) |

### 11. Error analysis and regression

| Level | Rubric | Evidence |
| --- | --- | --- |
| 1 | Documents one incorrect or incomplete result | [Every non-PASS holdout answer](docs/grading/error-analysis.md#1-every-non-pass-techscout-answer-in-289) |
| 3 | Groups failures by consequence. Uses records to distinguish agent mistakes from tool or data faults | Consequence groups and fault (agent, tool or reader, shop data, request, grading dossier) with record lines ([error analysis](docs/grading/error-analysis.md#2-counts-per-group-and-fault-against-272)) |
| 5 | Tests a likely cause or fix on additional cases. Reruns a regression test and reports remaining failure frequency or severity | A stock-claim cause tested on 72 development runs and a sealed set of 16 ([cause](docs/grading/error-analysis.md#3-top-group-1-cause-a-stock-claim-that-the-page-text-contradicts)); regression tests that fail on the commit before each fix ([list](docs/grading/error-analysis.md#4-regression-tests-that-fail-before-the-fix)); Scout's #610 failures, their cause, the Agentic engine as the fix and its remaining failures on 45 new sealed requests ([error analysis](docs/grading/error-analysis.md)) |

### 12. Engineering quality

| Level | Rubric | Evidence |
| --- | --- | --- |
| 1 | Identifies the implementation of the main workflow | [`experiments/agentic/`](experiments/agentic/README.md), [`app/scout/`](app/scout/), [architecture](docs/architecture.md#components) |
| 3 | Separates responsibilities and configuration. Documents interfaces, dependencies, and the user's route through the task | [Components](docs/architecture.md#components), [configuration](docs/architecture.md#configuration), [dependencies and failure behaviour](docs/architecture.md#external-dependencies-and-failure-behaviour), [the buyer's route](docs/architecture.md#the-buyers-route), [TechScout page API](docs/scout-demo-api.md) |
| 5 | Shows how a targeted test detects a broken contract. Demonstrates that valid workflows still complete after a change | [Broken-contract demonstration](docs/architecture.md#broken-contract-demonstration) (float money, "new" without evidence) and [valid workflows still complete](docs/architecture.md#valid-workflows-still-complete-on-the-real-code); the contract tests detect four broken copies of the Agentic engine's contract (`tests/test_agentic_contracts.py`) |

### 13. Reproducibility and report

| Level | Rubric | Evidence |
| --- | --- | --- |
| 1 | Provides a repository, setup instructions, and a technical report | This repository, [REPRODUCE.md](REPRODUCE.md), [report](docs/report.md) |
| 3 | Links a version, inputs, configuration, test command, traces, and results to the main claim | [REPRODUCE.md: the claims and where they come from](REPRODUCE.md#the-claims-and-where-they-come-from): tag, sealed inputs with hashes, run settings, commands, transcripts and tables for each claim |
| 5 | An independent reviewer reruns the main test and a failure case. Results match the report within a justified tolerance | `python eval/reproduce.py`: 10 of 10 headline tables match at tolerance 0 (the computation is deterministic); `--failure` runs a failure case; `tests/test_reproduce.py` shows it detects an altered table. A reviewer with no project context and no keys reran both: [docs/grading/mock-review/](docs/grading/mock-review/) |

## Beyond the 13 criteria

| Item | Evidence |
| --- | --- |
| Engineering bonus | [Engineering practices with real incidents](docs/grading/engineering-bonus.md): the required CI gate, the Postgres pass, the Docker build, Windows and Linux testing, the evaluation lock, catalogue health alerts, the shared spend ledger, the shop admission contract, the threat model's load-bearing tests |
| Names and terms | [Glossary](docs/glossary.md) |
| Every evaluation and its status | [Evidence index](acceptance/scout/README.md) |
