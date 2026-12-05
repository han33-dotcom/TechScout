# `eval/`: evaluation scripts

This folder holds the scripts that ran TechScout's evaluations, graded the answers and built the result tables.
Each result under [`acceptance/scout/`](../acceptance/scout/README.md) (the evidence index) was produced by one or
more scripts here. This page says which.

**Why the names carry issue numbers.** Many scripts are named after the issue they were written for
(`run_289.py`, `apply_381_384.py`). They keep those names because pre-registered protocols, run locks and issues
cite these exact paths, and some locks hash them. Renaming them would break that record. Look a script up here
instead.

**Names.** This page uses the names in the [glossary](../docs/glossary.md). Older scripts and records say "design A",
"B" and "C": that is Scout Loop (design A, the chosen design), Scout Pipeline (design B) and Scout Orchestrator
(design C). "Same model alone" is the control: GPT-6.2 Sol with web search and nothing of TechScout. Scripts call
the model "Sol 6.2"; it is GPT-6.2 Sol.

**What runs without keys.** Scripts marked "no" in the Keys column read only committed files (run records, grades,
captures) or made-up data. They make no model call and open no network connection. The others need one or more of:

- **OpenRouter**: `OPENROUTER_API_KEY` and an inference file (`var/inference.json` or `TECHSCOUT_INFERENCE_CONFIG`)
  for model calls ([OpenRouter](../docs/openrouter.md));
- **ledger**: the shared spend ledger settings (`TECHSCOUT_ACCOUNTING_URL`), where every paid call is booked
  ([shared accounting](../docs/shared-accounting.md));
- **catalogue database**: `TECHSCOUT_CATALOG_URL`, for the shop directory and the catalogue snapshots;
- **live shops**: the script opens retailer pages on the internet.

Run every command from the repository root with Python 3.11. [`GRADING.md`](../GRADING.md#what-runs-offline-and-what-needs-credentials)
has the same split for the whole repository.

**Status words in the tables.** *current*: a general tool still used on `main`. *one-off for #NNN*: written for one
evaluation and kept so its committed result can be traced; not extended. The offline ones that GRADING.md cites are
checked to reproduce their committed output. *history*: belongs to a
retired design, an older contract or a dropped run; kept so old results can be traced.

## Start here

The scripts a grader is most likely to need. The first six run offline from committed files.

| Script | Command | Keys |
| --- | --- | --- |
| [`trace_view.py`](trace_view.py): one run record as a readable timeline | `python eval/trace_view.py acceptance/scout/eval-20/runs/sol62.jsonl.gz B E09` | no |
| [`tables_289.py`](tables_289.py): per-system tables of the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) | `python eval/tables_289.py acceptance/scout/eval-289/grades/grades.json --out <dir>` | no |
| [`apply_381_384.py`](apply_381_384.py): the pre-registered threshold ([#381](https://github.com/han33-dotcom/TechScout/issues/381)) and live-check comparison ([#384](https://github.com/han33-dotcom/TechScout/issues/384)) | `python eval/apply_381_384.py --check acceptance/scout/eval-289/threshold-381-384` (or no argument to print the tables) | no |
| [`second_pass_tables_308.py`](second_pass_tables_308.py): holdout pass 1 against the repeat pass ([#308](https://github.com/han33-dotcom/TechScout/issues/308)) | `python eval/second_pass_tables_308.py --out <dir>` | no |
| [`strict_rescore.py`](strict_rescore.py): post hoc strict re-score of the holdout pool ([#308](https://github.com/han33-dotcom/TechScout/issues/308)) | `python eval/strict_rescore.py --out <dir>` | no |
| [`replay_387.py`](replay_387.py): replay a recorded checker decision against any commit ([#387](https://github.com/han33-dotcom/TechScout/issues/387)) | `python eval/replay_387.py run tests/fixtures/replay_387/sol62-B-E09.json --code <checkout>` | no |
| [`reproduce.py`](reproduce.py): rebuild every headline table and compare it with the committed file, tolerance 0; `--failure` runs Failure Matrix row F5 ([#394](https://github.com/han33-dotcom/TechScout/issues/394), [REPRODUCE.md](../REPRODUCE.md)) | `python eval/reproduce.py` | no |
| [`constraint_388.py`](constraint_388.py): latency, usage and cost per PASS ([#388](https://github.com/han33-dotcom/TechScout/issues/388)) | `python eval/constraint_388.py --out <dir>` | no |
| [`grade_blind.py`](grade_blind.py): blind grading by two model graders and a tie-break ([#309](https://github.com/han33-dotcom/TechScout/issues/309)) | cost estimate, offline: `python eval/grade_blind.py estimate --runs acceptance/scout/after-fixes-481/runs/sol62.jsonl.gz --requests acceptance/scout/after-fixes-481/new-set.json --expectations acceptance/scout/after-fixes-481/new-set-expectations.json`; grading: the same with `grade ... --out <dir> --max-usd 6` | `estimate`: no; `grade`: OpenRouter, ledger |
| [`run_scout.py`](run_scout.py): run Scout over a request file and save every report | `python eval/run_scout.py acceptance/scout/requests/development.json --out var/scout-eval/dev --ids D08` | OpenRouter, ledger, live shops; catalogue database for catalogue-first search (without it, shops are searched live) |

`--out <dir>` can be any empty folder; compare its files with the committed ones. On 1 Dec the outputs of
`second_pass_tables_308.py` and `strict_rescore.py` were checked identical to the committed files
([GRADING.md](../GRADING.md#what-runs-offline-and-what-needs-credentials)).

## All scripts, by purpose

Links in the "Result" column go to the committed records. "none committed" means the script's output stayed outside
the repository or the script produced no result.

### Running the scout

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`run_scout.py`](run_scout.py) | Runs Scout over a request file, one report per request; `--arm A B C D` picks the design. | runner behind most runs, e.g. [after-fixes-481/runs](../acceptance/scout/after-fixes-481/), [flow comparison](../acceptance/scout/flow-comparison/results.md) | yes: OpenRouter, ledger, live shops (catalogue database for catalogue-first) | current |
| [`dev_runs_607.py`](dev_runs_607.py) | Runs Scout Loop on development requests D01-D08, three times each, as the TechScout page builds it. | [development-607](../acceptance/scout/development-607/README.md) | yes: OpenRouter, ledger, live shops (`facts` subcommand: no) | one-off for [#607](https://github.com/han33-dotcom/TechScout/issues/607) |

### Locks and evaluation runs

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`lock_289.py`](lock_289.py) | Writes the run lock for the holdout evaluation before any run: code, prompts, model route, input hashes, pinned catalogue. | [eval-289/run-lock.json](../acceptance/scout/eval-289/run-lock.json) | yes: catalogue database | one-off for [#289](https://github.com/han33-dotcom/TechScout/issues/289) |
| [`run_289.py`](run_289.py) | Runs Scout Loop and Scout Orchestrator on eval-20 and holdout-20 (80 runs) in the locked order. | [eval-289/runs](../acceptance/scout/eval-289/README.md) | yes: OpenRouter, ledger, catalogue database, live shops (`plan`: no) | one-off for [#289](https://github.com/han33-dotcom/TechScout/issues/289) |
| [`second_pass_308.py`](second_pass_308.py) | Runs both designs once more on holdout-20 with the locked code and catalogue, to measure consistency. | [eval-289/second-pass](../acceptance/scout/eval-289/second-pass/README.md) | yes: OpenRouter, ledger, live shops | one-off for [#308](https://github.com/han33-dotcom/TechScout/issues/308) |
| [`live_check_sample.py`](live_check_sample.py) | Draws the offer sample for the live re-check from the holdout records, and holds its fixed statistics (Wilson, McNemar, bootstrap). | [eval-289/live-check](../acceptance/scout/eval-289/live-check/results.md) | no | one-off for [#384](https://github.com/han33-dotcom/TechScout/issues/384) |
| [`comparison_610.py`](comparison_610.py) | Checks the sealed request file of the sealed comparison and prints the planned item list and repeat draw (IDs only). | [comparison-610/manifest.json](../acceptance/scout/comparison-610/manifest.json) | no (needs the sealed file) | one-off for [#610](https://github.com/han33-dotcom/TechScout/issues/610) |
| [`lock_272.py`](lock_272.py) | Writes the run lock for the first evaluation (eval-20, three designs, two models). | [eval-20/run-lock.json](../acceptance/scout/eval-20/run-lock.json) | yes: catalogue database | history ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) |
| [`run_272.py`](run_272.py) | Runs every request on Scout Loop, Scout Pipeline and Scout Orchestrator with each of two models, interleaved. | [eval-20](../acceptance/scout/eval-20/results.md) | yes: OpenRouter, ledger, live shops | history ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) |
| [`scout_lock.py`](scout_lock.py) | Writes the run lock of the contract-v1 held-out run (frozen 20 and reserved six). | [run-lock.json](../acceptance/scout/run-lock.json) | yes: catalogue database (shop directory) | history (contract v1) |

### Grading

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`grade_blind.py`](grade_blind.py) | Grades Scout answers and competitor captures blind in one shuffled pool, with two graders and a tie-break, against rubric v2. | [eval-289/grades](../acceptance/scout/eval-289/grades/README.md), [eval-289/second-pass](../acceptance/scout/eval-289/second-pass/README.md), [eval-20/regrade-blind](../acceptance/scout/eval-20/regrade-blind/README.md), [after-fixes-481](../acceptance/scout/after-fixes-481/README.md), [after-fix-forward-481](../acceptance/scout/after-fix-forward-481/README.md), [constraint/varied](../acceptance/scout/constraint/varied/README.md) | yes: OpenRouter, ledger (`estimate`: no) | current |
| [`strict_rescore.py`](strict_rescore.py) | Re-scores the holdout pool on top-pick variant, price and stock only, against same-day evidence. Post hoc, a sensitivity check. | [eval-289/strict-rescore](../acceptance/scout/eval-289/strict-rescore/strict-rescore.md) | no | one-off for [#308](https://github.com/han33-dotcom/TechScout/issues/308) |
| [`grade_compare.py`](grade_compare.py) | Grades the sealed-comparison transcripts blind with two graders and a tie-break. | [comparison-610/grades](../acceptance/scout/comparison-610/grades/README.md), [lebtech-check](../acceptance/scout/lebtech-check/README.md), [lebtech-check-40](../acceptance/scout/lebtech-check-40/README.md) | yes: OpenRouter, ledger | one-off for [#612](https://github.com/han33-dotcom/TechScout/issues/612) |
| [`grade_links.py`](grade_links.py) | Opens every link a reply showed with the one shared reader (robots rules, per-host limits) and saves each page; also checks the transcript format. | evidence for [comparison-610/grades](../acceptance/scout/comparison-610/grades/README.md) and the [LebTech checks](../acceptance/scout/lebtech-check/README.md) | `check`: no; `read --live`: live shops | one-off for [#612](https://github.com/han33-dotcom/TechScout/issues/612) |
| [`grade_marks.py`](grade_marks.py) | Library: what a grader marks, the blind dossier, and the code that turns marks into verdicts. No command line. | used by `grade_compare.py` | no | one-off for [#612](https://github.com/han33-dotcom/TechScout/issues/612) |
| [`grade_dry.py`](grade_dry.py) | Runs the whole [#612](https://github.com/han33-dotcom/TechScout/issues/612) grading path on made-up items, pages and graders; the numbers mean nothing. | none committed | no | one-off for [#612](https://github.com/han33-dotcom/TechScout/issues/612) |
| [`grade_scout.py`](grade_scout.py) | Prints each contract-v1 held-out run beside its reference answer so a person can score it. | [heldout/scorecard.json](../acceptance/scout/heldout/scorecard.json) | no (reads run folders under `var/`) | history (contract v1) |
| [`grading_args.py`](grading_args.py) | Builds the grader inputs for one contract-v1 held-out folder. | inputs to [heldout/scorecard.json](../acceptance/scout/heldout/scorecard.json); none committed | no (reads run folders under `var/`) | history (contract v1) |

### Tables and statistics

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`tables_289.py`](tables_289.py) | Per-system tables of the holdout evaluation blind grades, holdout-20 and eval-20 apart, with Wilson 95%. | [eval-289/grades/tables.md](../acceptance/scout/eval-289/grades/tables.md) | no | one-off for [#308](https://github.com/han33-dotcom/TechScout/issues/308) |
| [`second_pass_tables_308.py`](second_pass_tables_308.py) | Compares holdout pass 1 with pass 2 per design: verdicts, agreement, McNemar of Scout Loop against Scout Orchestrator, cost and latency. | [eval-289/second-pass/tables.md](../acceptance/scout/eval-289/second-pass/tables.md) | no | one-off for [#308](https://github.com/han33-dotcom/TechScout/issues/308) |
| [`apply_381_384.py`](apply_381_384.py) | Applies the pre-registered threshold rules T1-T4, the accept-or-review rule and the live-check comparison to the holdout results. | [eval-289/threshold-381-384](../acceptance/scout/eval-289/threshold-381-384/results.md) | no | one-off for [#381](https://github.com/han33-dotcom/TechScout/issues/381) and [#384](https://github.com/han33-dotcom/TechScout/issues/384) |
| [`tables_481.py`](tables_481.py) | Table of Scout Loop on the sealed [#481](https://github.com/han33-dotcom/TechScout/issues/481) set (N01-N16), after the fixes and after fix-forward. | [after-fixes-481](../acceptance/scout/after-fixes-481/grades/tables.md), [after-fix-forward-481](../acceptance/scout/after-fix-forward-481/grades/tables.md) | no | one-off for [#481](https://github.com/han33-dotcom/TechScout/issues/481) |
| [`grade_tables.py`](grade_tables.py) | Every number and table of the sealed comparison, from the saved grades. | [comparison-610/grades/tables.md](../acceptance/scout/comparison-610/grades/tables.md) | no | one-off for [#612](https://github.com/han33-dotcom/TechScout/issues/612) |

### Baselines and competitors

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`rules_baseline.py`](rules_baseline.py) | Rules only: keyword match on the pinned catalogue snapshot, then the cheapest listing, written as captures for blind grading. | [eval-289/rules-baseline](../acceptance/scout/eval-289/rules-baseline/) | `run`: catalogue database (for the pinned snapshot); `validate`: no | one-off for [#383](https://github.com/han33-dotcom/TechScout/issues/383) |
| [`rules_baseline_analysis.py`](rules_baseline_analysis.py) | Counts the rules-only verdicts per request type. | [docs/grading/rules-baseline-analysis.md](../docs/grading/rules-baseline-analysis.md) | no | one-off for [#383](https://github.com/han33-dotcom/TechScout/issues/383) |
| [`control_611.py`](control_611.py) | Same model alone: GPT-6.2 Sol with web search, one fixed line and the buyer's words, nothing of TechScout. | Same model alone arm in [comparison-610/grades](../acceptance/scout/comparison-610/grades/README.md) | yes: OpenRouter, ledger (`plan`, `status`: no) | one-off for [#611](https://github.com/han33-dotcom/TechScout/issues/611) |
| [`scout_runs_613.py`](scout_runs_613.py) | Runs Scout through the real conversation API, and Same model alone, for the sealed comparison. | Scout arm in [comparison-610/grades](../acceptance/scout/comparison-610/grades/README.md) | yes: OpenRouter, ledger, catalogue database, live shops (`plan`, `status`: no) | one-off for [#613](https://github.com/han33-dotcom/TechScout/issues/613) |
| [`cli_runs_613.py`](cli_runs_613.py) | Runs the ChatGPT (strongest) and Claude (strongest) arms through the Codex and Claude Code command-line apps. | ChatGPT and Claude arms in [comparison-610/grades](../acceptance/scout/comparison-610/grades/README.md) | yes: Codex and Claude Code apps signed in to a team member's plans; no API key (`plan`, `rules-check`: no) | one-off for [#613](https://github.com/han33-dotcom/TechScout/issues/613) |
| [`cli_arms_613.py`](cli_arms_613.py) | Library: sends one message to Codex or Claude Code in isolation and checks the reported setup. No command line. | used by `cli_runs_613.py` | as `cli_runs_613.py` | one-off for [#613](https://github.com/han33-dotcom/TechScout/issues/613) |
| [`buyer_rules_613.py`](buyer_rules_613.py) | Library: fixed rules for what a reply showed and asked, the same for every arm. No command line. | used by `cli_runs_613.py`, `scout_runs_613.py`, `control_611.py` | no | one-off for [#613](https://github.com/han33-dotcom/TechScout/issues/613) |
| [`scout_view_613.py`](scout_view_613.py) | Library: one TechScout chat turn as text, as the buyer sees it on the page. No command line. | used by `scout_runs_613.py` | no | one-off for [#613](https://github.com/han33-dotcom/TechScout/issues/613) |
| [`lebtech_check.py`](lebtech_check.py) | Side check of Scout against LebTech AI mode, with the [#610](https://github.com/han33-dotcom/TechScout/issues/610)/#612 tools; `--check 10` or `--check 40`. | [lebtech-check](../acceptance/scout/lebtech-check/README.md), [lebtech-check-40](../acceptance/scout/lebtech-check-40/README.md) | `check`, `tables`: no; `read --live`: live shops; `grade`: OpenRouter, ledger; `scout`: OpenRouter, ledger, catalogue database | one-off for [#680](https://github.com/han33-dotcom/TechScout/issues/680) |
| [`manual_baseline.py`](manual_baseline.py) | Helper for the timed "known shops" manual search. The arm was dropped before any search was made. | none | no | history ([#382](https://github.com/han33-dotcom/TechScout/issues/382), dropped) |

### Cost and constraint

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`constraint_388.py`](constraint_388.py) | Latency, usage and USD per PASS (counting every run) per evaluation and design, from committed records and grades. | [constraint/records-analysis.md](../acceptance/scout/constraint/records-analysis.md) | no | one-off for [#388](https://github.com/han33-dotcom/TechScout/issues/388) |
| [`constraint_388_runs.py`](constraint_388_runs.py) | Runs Scout Loop on the development requests at run time limits of 60, 90 and 120 s, three repeats each. | [constraint/varied](../acceptance/scout/constraint/varied/README.md) (reports) | yes: OpenRouter, ledger, live shops (`plan`: no) | one-off for [#388](https://github.com/han33-dotcom/TechScout/issues/388) |
| [`constraint_388_varied.py`](constraint_388_varied.py) | Tables and plot for the varied time limits, from those reports and their blind grades. | [constraint/varied/varied.md](../acceptance/scout/constraint/varied/varied.md) | no | one-off for [#388](https://github.com/han33-dotcom/TechScout/issues/388) |
| [`cache_share_412.py`](cache_share_412.py) | Share of input tokens read from the prompt cache, and the saving, per role, call and run. | [caching-412](../acceptance/scout/caching-412/README.md) | `fetch`: ledger; `report`, `prefix`: no | one-off for [#412](https://github.com/han33-dotcom/TechScout/issues/412) |

### Conversation and chat checks

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`reader_583.py`](reader_583.py) | Library: message format, seeded split, sealed-file check and marking rules of the conversation reader test. | rules in [reader-583](../acceptance/scout/reader-583/README.md) | no | one-off for [#583](https://github.com/han33-dotcom/TechScout/issues/583) |
| [`run_reader_583.py`](run_reader_583.py) | Runs the conversation reader on the visible half of the reader messages and marks it (development only). | [reader-583/development-runs.md](../acceptance/scout/reader-583/development-runs.md) | yes: OpenRouter, ledger | one-off for [#583](https://github.com/han33-dotcom/TechScout/issues/583) |
| [`run_sealed_591.py`](run_sealed_591.py) | Test A: runs the conversation reader on the sealed half of the reader messages. | [gate-591](../acceptance/scout/reader-583/gate-591/README.md), [retest-591](../acceptance/scout/reader-583/retest-591-2026-12-04/README.md) | yes: OpenRouter, ledger (`--check-only`: no) | one-off for [#591](https://github.com/han33-dotcom/TechScout/issues/591) |
| [`run_dev_conversations.py`](run_dev_conversations.py) | Runs the six development conversations through the real conversation API and marks every turn. | [reader-583/development-conversations-runs](../acceptance/scout/reader-583/development-conversations-runs/) | yes: OpenRouter, ledger, catalogue database, live shops | one-off for [#592](https://github.com/han33-dotcom/TechScout/issues/592) |
| [`run_mixed_conversations.py`](run_mixed_conversations.py) | Compares the turn modes (`table`, `hybrid`, `steps`) on the mixed development conversations. | [reader-583/development-mixed](../acceptance/scout/reader-583/development-mixed/README.md) | yes: OpenRouter, ledger, catalogue database, live shops | one-off for [#585](https://github.com/han33-dotcom/TechScout/issues/585) |
| [`chat_replay_665.py`](chat_replay_665.py) | Replays made-up conversations through the real conversation API and keeps what each turn did; it marks nothing. | [chat-review-665](../acceptance/scout/chat-review-665/README.md), [fixes-689](../acceptance/scout/fixes-689/README.md) | yes: OpenRouter, ledger, catalogue database, live shops | one-off for [#665](https://github.com/han33-dotcom/TechScout/issues/665) |
| [`simulated_buyers_626.py`](simulated_buyers_626.py) | A cheap model plays a buyer with a hidden goal and chats with Scout on synthetic shops; code checks each turn. | [simulated-buyers-626](../acceptance/scout/simulated-buyers-626/README.md), also used in [fixes-689](../acceptance/scout/fixes-689/README.md) | `run`: OpenRouter, ledger (no shops, no catalogue); `check`, `dry`, `report`: no | one-off for [#626](https://github.com/han33-dotcom/TechScout/issues/626) |

### The Agentic engine's evaluation

| Script | What it does | Result it produced | Keys | Status |
| --- | --- | --- | --- | --- |
| [`agentic_stage1.py`](agentic_stage1.py) | Runs the six arms (Agentic engine, Claude Fable 5.2, three Codex models, LebTech Volt) on a sealed item file, item by item. | transcripts in [stage-1](../acceptance/scout/agentic-experiment/stage-1/README.md) and [stage-2](../acceptance/scout/agentic-experiment/stage-2/README.md) | yes: OpenRouter, ledger, catalogue database, live shops, Codex and Claude Code apps | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`lebtech_chat.py`](lebtech_chat.py) | Types the scripted buyer's lines into LebTech's Volt advisor in a headless browser, so no person reads the sealed items. | the LebTech Volt arm of stages 1 and 2 | yes: live site | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`agentic_quick_table.py`](agentic_quick_table.py) | Builds the quick direction check's item-by-item table from saved grades. No call is made. | [quick-check/table.md](../acceptance/scout/agentic-experiment/quick-check/table.md) | no (needs the sealed file) | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`agentic_stage1_table.py`](agentic_stage1_table.py) | Builds the stage tables from saved grades. No call is made. | [stage-1/table.md](../acceptance/scout/agentic-experiment/stage-1/table.md), [stage-2/table.md](../acceptance/scout/agentic-experiment/stage-2/table.md) | no (needs the sealed file) | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`agentic_stage2_test.py`](agentic_stage2_test.py) | The stage 2 test fixed in Amendment 7: exact McNemar with Holm over five comparisons and the paired bootstrap, from saved grades. No call is made. | the test in [stage-2/RESULTS.md](../acceptance/scout/agentic-experiment/stage-2/RESULTS.md) | no (needs the sealed file) | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`agentic_strict_table.py`](agentic_strict_table.py) | Strict PASS / PARTIAL / FAIL beside safe, per arm, both ways of counting, with Wilson ranges, and the Amendment 7 test run on strict PASS (not the pre-registered measure). No call is made. | [stage-1/strict.md](../acceptance/scout/agentic-experiment/stage-1/strict.md), [stage-2/strict.md](../acceptance/scout/agentic-experiment/stage-2/strict.md) | no | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`agentic_cost.py`](agentic_cost.py) | Seconds per reply for every arm, and the Agentic engine's USD per item and per safe answer, counting every attempt. No call is made. | [cost.md](../acceptance/scout/agentic-experiment/cost.md) | no | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`agentic_trace.py`](agentic_trace.py) | Prints one answer of the evaluation as a trace: turns with transcript line numbers, sends, code's check rounds, cost and grade. No call is made. | the Agentic engine traces in [traces.md](../docs/grading/traces.md) | no | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |

### Catalogue and data checks

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`price_spread.py`](price_spread.py) | Price spread across Lebanese shops for the same product, from a pinned catalogue snapshot. | [docs/grading/price-spread](../docs/grading/price-spread/20261130T105604Z-20de33.md) | yes: catalogue database (to fetch the pinned snapshot) | one-off for [#380](https://github.com/han33-dotcom/TechScout/issues/380) |
| [`compare_305.py`](compare_305.py) | Compares live-first and catalogue-first Scout runs request by request: shops, products, what was lost. | none committed (see [scout design](../docs/scout-agent.md)) | no (reads report folders under `var/`) | one-off for [#305](https://github.com/han33-dotcom/TechScout/issues/305) |

### Other

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`trace_view.py`](trace_view.py) | Shows one run record as a timeline: model calls, tool calls, pages read, claims and the checker's decisions. | walkthroughs in [docs/grading/traces.md](../docs/grading/traces.md) | no | current |
| [`replay_387.py`](replay_387.py) | Builds a fixture from a run record, then replays the checker step offline against any commit on a synthetic shop. | [docs/grading/replay-387](../docs/grading/replay-387/), [traces](../docs/grading/traces.md#results-committed-in-replay-387) | no | current |

## Other files in this folder

- [`cli_runs_613.md`](cli_runs_613.md): guide to the ChatGPT and Claude arms run through Codex and Claude Code
  ([#613](https://github.com/han33-dotcom/TechScout/issues/613)): whether it is allowed, setup and the dry run.
- [`control_611.md`](control_611.md): route, cost and limits of Same model alone
  ([#611](https://github.com/han33-dotcom/TechScout/issues/611)), checked without a paid call.
- [`rules_baseline.md`](rules_baseline.md): method of the rules-only baseline
  ([#383](https://github.com/han33-dotcom/TechScout/issues/383)).
- [`scout_runs_613.md`](scout_runs_613.md): how to run Scout and Same model alone for the sealed comparison
  ([#613](https://github.com/han33-dotcom/TechScout/issues/613)).
- [`cli_rules_cases_613.json`](cli_rules_cases_613.json): labelled made-up replies for `cli_runs_613.py rules-check`.
- [`competitors/`](competitors/README.md): runbook and capture format (`capture.py`) for the four competitor arms of
  [#307](https://github.com/han33-dotcom/TechScout/issues/307) (One Souq search, One Souq Ask AI, ChatGPT search,
  Claude web search), with the dry-run captures and the run sheet. The captures are in
  [eval-289/competitors](../acceptance/scout/eval-289/competitors/run-log.md).
- [`manual-baseline/`](manual-baseline/README.md): the pre-registered protocol of the manual-search arm
  ([#382](https://github.com/han33-dotcom/TechScout/issues/382)). The arm was dropped before any search was made.
- [`webmall/`](webmall/__init__.py): code to run Scout on the WebMall benchmark shops
  ([#312](https://github.com/han33-dotcom/TechScout/issues/312)). The team dropped this run on 1 Dec 2026
  ([decision log](../docs/decisions.md)); no public benchmark is run. History only.
