# `eval/`: evaluation scripts

This folder holds the scripts that ran TechScout's evaluations, graded the answers and built the result tables.
Each result under [`results/`](../results/README.md) (the evidence index) was produced by one or
more scripts here. This page says which.

**Why the names carry issue numbers.** Many scripts are named after the issue they were written for
(`tables_289.py`, `apply_381_384.py`). They keep those names because pre-registered protocols, run locks and issues
cite these exact paths, and some locks hash them. Renaming them would break that record. Look a script up here
instead.

**Names.** This page uses the names in the [glossary](../docs/glossary.md). Older scripts and records say "design A",
"B" and "C": that is Scout Loop (design A, the chosen design), Scout Pipeline (design B) and Scout Orchestrator
(design C). "Same model alone" is the control: GPT-6.2 Sol with web search and nothing of TechScout. Scripts call
the model "Sol 6.2"; it is GPT-6.2 Sol.

**What runs without keys.** Scripts marked "no" in the Keys column read only committed files (run records, grades,
captures) or made-up data. They make no model call and open no network connection. The others need one or more of:

- **OpenRouter**: `OPENROUTER_API_KEY` and an inference file (`var/inference.json` or `TECHSCOUT_INFERENCE_CONFIG`)
  for model calls ([spending](../docs/operations/spending.md#calling-a-model));
- **ledger**: the shared spend ledger settings (`TECHSCOUT_ACCOUNTING_URL`), where every paid call is booked
  ([spending](../docs/operations/spending.md));
- **catalogue database**: `TECHSCOUT_CATALOG_URL`, for the shop directory and the catalogue snapshots;
- **live shops**: the script opens retailer pages on the internet.

Run every command from the repository root with Python 3.11.

**Status words in the tables.** *current*: a general tool still used on `main`. *one-off for #NNN*: written for one
evaluation and kept so its committed result can be traced; not extended. The offline table scripts are
checked to reproduce their committed output. *history*: belongs to a
retired design, an older contract or a dropped run; kept so old results can be traced.

Scripts whose studies left `main` on 28 Dec 2026, and the ones that ran the first engine, Scout (`run_scout.py`,
`run_289.py`, `lock_289.py`, `scout_runs_613.py`, `replay_387.py`, `webmall/` and others), which left with it the next day,
are at the [`v1.0-course`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/eval) tag.

## Start here

The most useful scripts. The first six run offline from committed files.

| Script | Command | Keys |
| --- | --- | --- |
| [`trace_view.py`](trace_view.py): one run record as a readable timeline | `python eval/trace_view.py results/1-choosing-a-design/data/runs/sol62.jsonl.gz B E09` | no |
| [`tables_289.py`](tables_289.py): per-system tables of the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) | `python eval/tables_289.py results/2-first-engine-test/data/grades/grades.json --out <dir>` | no |
| [`apply_381_384.py`](apply_381_384.py): the pre-registered threshold ([#381](https://github.com/han33-dotcom/TechScout/issues/381)) and live-check comparison ([#384](https://github.com/han33-dotcom/TechScout/issues/384)) | `python eval/apply_381_384.py --check results/2-first-engine-test/data/extra-checks/pass-threshold` (or no argument to print the tables) | no |
| [`second_pass_tables_308.py`](second_pass_tables_308.py): holdout pass 1 against the repeat pass ([#308](https://github.com/han33-dotcom/TechScout/issues/308)) | `python eval/second_pass_tables_308.py --out <dir>` | no |
| [`strict_rescore.py`](strict_rescore.py): post hoc strict re-score of the holdout pool ([#308](https://github.com/han33-dotcom/TechScout/issues/308)) | `python eval/strict_rescore.py --out <dir>` | no |
| [`reproduce.py`](reproduce.py): rebuild every headline table and compare it with the committed file, tolerance 0; `--failure` runs Failure Matrix rows A3 and H1 ([#394](https://github.com/han33-dotcom/TechScout/issues/394), [REPRODUCE.md](../docs/evaluation/reproduce.md)) | `python eval/reproduce.py` | no |
| [`constraint_388.py`](constraint_388.py): latency, usage and cost per PASS ([#388](https://github.com/han33-dotcom/TechScout/issues/388)) | `python eval/constraint_388.py --out <dir>` | no |
| [`grade_blind.py`](grade_blind.py): blind grading by two model graders and a tie-break ([#309](https://github.com/han33-dotcom/TechScout/issues/309)) | cost estimate, offline: `python eval/grade_blind.py estimate --runs acceptance/scout/after-fixes-481/runs/sol62.jsonl.gz --requests acceptance/scout/after-fixes-481/new-set.json --expectations acceptance/scout/after-fixes-481/new-set-expectations.json`; grading: the same with `grade ... --out <dir> --max-usd 6` | `estimate`: no; `grade`: OpenRouter, ledger |

`--out <dir>` can be any empty folder; compare its files with the committed ones. On 1 Dec the outputs of
`second_pass_tables_308.py` and `strict_rescore.py` were checked identical to the committed files.

## All scripts, by purpose

Links in the "Result" column go to the committed records. "none committed" means the script's output stayed outside
the repository or the script produced no result.

### Samples and sealed files

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`live_check_sample.py`](live_check_sample.py) | Draws the offer sample for the live re-check from the holdout records, and holds its fixed statistics (Wilson, McNemar, bootstrap). | [eval-289/live-check](../results/2-first-engine-test/data/extra-checks/live-check/results.md) | no | one-off for [#384](https://github.com/han33-dotcom/TechScout/issues/384) |
| [`comparison_610.py`](comparison_610.py) | Checks the sealed request file of the sealed comparison and prints the planned item list and repeat draw (IDs only). | [comparison-610/manifest.json](../results/4-against-chatgpt-and-claude/data/manifest.json) | no (needs the sealed file) | one-off for [#610](https://github.com/han33-dotcom/TechScout/issues/610) |

### Grading

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`grade_blind.py`](grade_blind.py) | Grades Scout answers and competitor captures blind in one shuffled pool, with two graders and a tie-break, against rubric v2. | [eval-289/grades](../results/2-first-engine-test/data/grades/README.md), [eval-289/second-pass](../results/2-first-engine-test/data/extra-checks/second-run/README.md), [eval-20/regrade-blind](../results/1-choosing-a-design/data/second-grading/README.md), [after-fixes-481](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/after-fixes-481/README.md), [after-fix-forward-481](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/after-fix-forward-481/README.md), [constraint/varied](../results/3-cost-and-speed/data/time-limits/README.md) | yes: OpenRouter, ledger (`estimate`: no) | current |
| [`strict_rescore.py`](strict_rescore.py) | Re-scores the holdout pool on top-pick variant, price and stock only, against same-day evidence. Post hoc, a sensitivity check. | [eval-289/strict-rescore](../results/2-first-engine-test/data/extra-checks/strict-grading/strict-rescore.md) | no | one-off for [#308](https://github.com/han33-dotcom/TechScout/issues/308) |
| [`grade_compare.py`](grade_compare.py) | Grades the sealed-comparison transcripts blind with two graders and a tie-break. | [comparison-610/grades](../results/4-against-chatgpt-and-claude/data/grades/README.md), [lebtech-check](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/lebtech-check/README.md), [lebtech-check-40](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/lebtech-check-40/README.md) | yes: OpenRouter, ledger | one-off for [#612](https://github.com/han33-dotcom/TechScout/issues/612) |
| [`grade_links.py`](grade_links.py) | Opens every link a reply showed with the one shared reader (robots rules, per-host limits) and saves each page; also checks the transcript format. | evidence for [comparison-610/grades](../results/4-against-chatgpt-and-claude/data/grades/README.md) and the [LebTech checks](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/lebtech-check/README.md) | `check`: no; `read --live`: live shops | one-off for [#612](https://github.com/han33-dotcom/TechScout/issues/612) |
| [`grade_marks.py`](grade_marks.py) | Library: what a grader marks, the blind dossier, and the code that turns marks into verdicts. No command line. | used by `grade_compare.py` | no | one-off for [#612](https://github.com/han33-dotcom/TechScout/issues/612) |
| [`grade_dry.py`](grade_dry.py) | Runs the whole [#612](https://github.com/han33-dotcom/TechScout/issues/612) grading path on made-up items, pages and graders; the numbers mean nothing. | none committed | no | one-off for [#612](https://github.com/han33-dotcom/TechScout/issues/612) |

### Tables and statistics

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`tables_289.py`](tables_289.py) | Per-system tables of the holdout evaluation blind grades, holdout-20 and eval-20 apart, with Wilson 95%. | [eval-289/grades/tables.md](../results/2-first-engine-test/data/grades/tables.md) | no | one-off for [#308](https://github.com/han33-dotcom/TechScout/issues/308) |
| [`second_pass_tables_308.py`](second_pass_tables_308.py) | Compares holdout pass 1 with pass 2 per design: verdicts, agreement, McNemar of Scout Loop against Scout Orchestrator, cost and latency. | [eval-289/second-pass/tables.md](../results/2-first-engine-test/data/extra-checks/second-run/tables.md) | no | one-off for [#308](https://github.com/han33-dotcom/TechScout/issues/308) |
| [`apply_381_384.py`](apply_381_384.py) | Applies the pre-registered threshold rules T1-T4, the accept-or-review rule and the live-check comparison to the holdout results. | [eval-289/threshold-381-384](../results/2-first-engine-test/data/extra-checks/pass-threshold/results.md) | no | one-off for [#381](https://github.com/han33-dotcom/TechScout/issues/381) and [#384](https://github.com/han33-dotcom/TechScout/issues/384) |
| [`grade_tables.py`](grade_tables.py) | Every number and table of the sealed comparison, from the saved grades. | [comparison-610/grades/tables.md](../results/4-against-chatgpt-and-claude/data/grades/tables.md) | no | one-off for [#612](https://github.com/han33-dotcom/TechScout/issues/612) |

### Baselines and competitors

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`rules_baseline.py`](rules_baseline.py) | Rules only: keyword match on the pinned catalogue snapshot, then the cheapest listing, written as captures for blind grading. | [eval-289/rules-baseline](../results/2-first-engine-test/data/answers-without-ai/) | `run`: catalogue database (for the pinned snapshot); `validate`: no | one-off for [#383](https://github.com/han33-dotcom/TechScout/issues/383) |
| [`rules_baseline_analysis.py`](rules_baseline_analysis.py) | Counts the rules-only verdicts per request type. | [docs/evaluation/rules-only.md](../docs/evaluation/rules-only.md) | no | one-off for [#383](https://github.com/han33-dotcom/TechScout/issues/383) |
| [`control_611.py`](control_611.py) | Same model alone: GPT-6.2 Sol with web search, one fixed line and the buyer's words, nothing of TechScout. | Same model alone arm in [comparison-610/grades](../results/4-against-chatgpt-and-claude/data/grades/README.md) | yes: OpenRouter, ledger (`plan`, `status`: no) | one-off for [#611](https://github.com/han33-dotcom/TechScout/issues/611) |
| [`cli_runs_613.py`](cli_runs_613.py) | Runs the ChatGPT (strongest) and Claude (strongest) arms through the Codex and Claude Code command-line apps. | ChatGPT and Claude arms in [comparison-610/grades](../results/4-against-chatgpt-and-claude/data/grades/README.md) | yes: Codex and Claude Code apps signed in to a team member's plans; no API key (`plan`, `rules-check`: no) | one-off for [#613](https://github.com/han33-dotcom/TechScout/issues/613) |
| [`cli_arms_613.py`](cli_arms_613.py) | Library: sends one message to Codex or Claude Code in isolation and checks the reported setup. No command line. | used by `cli_runs_613.py` | as `cli_runs_613.py` | one-off for [#613](https://github.com/han33-dotcom/TechScout/issues/613) |
| [`buyer_rules_613.py`](buyer_rules_613.py) | Library: fixed rules for what a reply showed and asked, the same for every arm. No command line. | used by `cli_runs_613.py`, `control_611.py` | no | one-off for [#613](https://github.com/han33-dotcom/TechScout/issues/613) |

### Cost and constraint

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`constraint_388.py`](constraint_388.py) | Latency, usage and USD per PASS (counting every run) per evaluation and design, from committed records and grades. | [constraint/records-analysis.md](../results/3-cost-and-speed/data/cost/records-analysis.md) | no | one-off for [#388](https://github.com/han33-dotcom/TechScout/issues/388) |
| [`constraint_388_varied.py`](constraint_388_varied.py) | Tables and plot for the varied time limits, from those reports and their blind grades. | [constraint/varied/varied.md](../results/3-cost-and-speed/data/time-limits/varied.md) | no | one-off for [#388](https://github.com/han33-dotcom/TechScout/issues/388) |

### The Agentic engine's evaluation

| Script | What it does | Result it produced | Keys | Status |
| --- | --- | --- | --- | --- |
| [`agentic_stage1.py`](agentic_stage1.py) | Runs the six arms (Agentic engine, Claude Fable 5.2, three Codex models, LebTech Volt) on a sealed item file, item by item. | transcripts in [stage-1](../results/5-final-evaluation/data/stage-1/README.md) and [stage-2](../results/5-final-evaluation/data/stage-2/README.md) | yes: OpenRouter, ledger, catalogue database, live shops, Codex and Claude Code apps | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`agentic_run.py`](agentic_run.py) | Runs the Agentic engine on an item file with the scripted buyer, books every paid call and exports transcripts for grading. | the Agentic arm of stages 1 and 2 | yes: OpenRouter, ledger, catalogue, live shops | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`lebtech_chat.py`](lebtech_chat.py) | Types the scripted buyer's lines into LebTech's Volt advisor in a headless browser, so no person reads the sealed items. | the LebTech Volt arm of stages 1 and 2 | yes: live site | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`agentic_quick_table.py`](agentic_quick_table.py) | Builds the quick direction check's item-by-item table from saved grades. No call is made. | [quick-check/table.md](../results/5-final-evaluation/data/quick-check/table.md) | no (needs the sealed file) | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`agentic_stage1_table.py`](agentic_stage1_table.py) | Builds the stage tables from saved grades. No call is made. | [stage-1/table.md](../results/5-final-evaluation/data/stage-1/table.md), [stage-2/table.md](../results/5-final-evaluation/data/stage-2/table.md) | no (needs the sealed file) | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`agentic_stage2_test.py`](agentic_stage2_test.py) | The stage 2 test fixed in Amendment 7: exact McNemar with Holm over five comparisons and the paired bootstrap, from saved grades. No call is made. | the test in [stage-2/RESULTS.md](../results/5-final-evaluation/data/stage-2/RESULTS.md) | no (needs the sealed file) | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`answer_pages.py`](answer_pages.py) | Builds a readable page for each question of the final evaluation: what was asked, the six grades and why, and every answer in full. | [the 30 questions](../results/5-final-evaluation/questions/README.md) | no | current |
| [`question_pages.py`](question_pages.py) | Builds the readable question lists of tests 1 to 4, with every grade and why, and the numbers in each `results.md`. | tests [1](../results/1-choosing-a-design/questions.md), [2](../results/2-first-engine-test/questions.md), [3](../results/3-cost-and-speed/questions.md), [4](../results/4-against-chatgpt-and-claude/questions.md), and [5's results](../results/5-final-evaluation/results.md) | no | current |
| [`grade_corrections.py`](grade_corrections.py) | Reads saved grades with their published corrections applied (`corrections.json` beside `grades.json`); the grades file itself is never edited. | the stage 2 tables | no | current |
| [`agentic_strict_table.py`](agentic_strict_table.py) | Strict PASS / PARTIAL / FAIL beside safe, per arm, both ways of counting, with Wilson ranges, and the Amendment 7 test run on strict PASS (not the pre-registered measure). No call is made. | [stage-1/strict.md](../results/5-final-evaluation/data/stage-1/strict.md), [stage-2/strict.md](../results/5-final-evaluation/data/stage-2/strict.md) | no | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`agentic_cost.py`](agentic_cost.py) | Seconds per reply for every arm, and the Agentic engine's USD per item and per safe answer, counting every attempt. No call is made. | [cost.md](../results/5-final-evaluation/data/cost.md) | no | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |
| [`agentic_trace.py`](agentic_trace.py) | Prints one answer of the evaluation as a trace: turns with transcript line numbers, sends, code's check rounds, cost and grade. No call is made. | the Agentic engine traces in [traces.md](../docs/evaluation/traces.md) | no | one-off for [#614](https://github.com/han33-dotcom/TechScout/issues/614) |

### Catalogue and data checks

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`price_spread.py`](price_spread.py) | Price spread across Lebanese shops for the same product, from a pinned catalogue snapshot. | [docs/evaluation/price-study](../docs/evaluation/price-study/20261130T105604Z-20de33.md) | yes: catalogue database (to fetch the pinned snapshot) | one-off for [#380](https://github.com/han33-dotcom/TechScout/issues/380) |

### Other

| Script | What it does | Result it produced | Keys needed | Status |
| --- | --- | --- | --- | --- |
| [`trace_view.py`](trace_view.py) | Shows one run record as a timeline: model calls, tool calls, pages read, claims and the checker's decisions. | walkthroughs of the first engine's runs, [at the `v1.0-course` tag](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/traces.md) | no | current |

## Other files in this folder

- [`cli_runs_613.md`](cli_runs_613.md): guide to the ChatGPT and Claude arms run through Codex and Claude Code
  ([#613](https://github.com/han33-dotcom/TechScout/issues/613)): whether it is allowed, setup and the dry run.
- [`control_611.md`](control_611.md): route, cost and limits of Same model alone
  ([#611](https://github.com/han33-dotcom/TechScout/issues/611)), checked without a paid call.
- [`rules_baseline.md`](rules_baseline.md): method of the rules-only baseline
  ([#383](https://github.com/han33-dotcom/TechScout/issues/383)).
- [`cli_rules_cases_613.json`](cli_rules_cases_613.json): labelled made-up replies for `cli_runs_613.py rules-check`.
- [`competitors/`](competitors/README.md): runbook and capture format (`capture.py`) for the four competitor arms of
  [#307](https://github.com/han33-dotcom/TechScout/issues/307) (One Souq search, One Souq Ask AI, ChatGPT search,
  Claude web search), with the dry-run captures and the run sheet. The captures are in
  [eval-289/competitors](../results/2-first-engine-test/data/answers-of-others/run-log.md).
