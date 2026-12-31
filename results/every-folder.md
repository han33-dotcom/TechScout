# Every folder in detail

For checking a specific claim. For what was tested and what came out, start with the [overview](README.md).

These folders hold the requests, run records, grades and results of the evaluations behind TechScout's claims, wins and
failures alike. Names follow the [glossary](../docs/glossary.md); the order of the designs and why we moved on is in
the [design history](../docs/design/history.md). To rebuild the result tables offline, see
[reproduce](../docs/evaluation/reproduce.md).

**Status key.** *headline*: a result the [report](../docs/evaluation/report.md) leads with. *supporting*: evidence for one point.
*development*: requests used while building; never evidence of quality.

In the older files, Scout Loop is design A and Scout Orchestrator is design C.

## The final engine

| Folder | What it is | Result in one line | Status |
| --- | --- | --- | --- |
| [5-final-evaluation/data/stage-2/](5-final-evaluation/data/stage-2/RESULTS.md) | The Agentic engine's evaluation, stage 2 ([#614](https://github.com/han33-dotcom/TechScout/issues/614)): six arms on 30 new sealed requests (18 single, 12 five-turn conversations), graded blind in one pool. Rules in [Amendment 7](5-final-evaluation/data/notes/PROTOCOL.md), fixed after stage 1's results and before any stage 2 item existed; the claim measure is safe (PASS or PARTIAL) | Safe: Agentic engine 28/30 (79-98%), GPT-6.2 Sol (Codex, high) 21/30, GPT-6.1 Terra 17/30, GPT-6 Luna 17/30, Claude Fable 5.2 9/30, LebTech Volt 5/30. Better than each of the five by the fixed test; closest GPT-6.2 Sol (Holm p 0.04, +7% to +40%; one grade corrected on 31 Dec 2026). On strict PASS ([strict.md](5-final-evaluation/data/stage-2/strict.md)): 15/30, not shown better than GPT-6.2 Sol | headline |
| [5-final-evaluation/data/stage-1/](5-final-evaluation/data/stage-1/RESULTS.md) | Stage 1: the same six arms on 15 sealed requests ([#614](https://github.com/han33-dotcom/TechScout/issues/614), Amendment 6). A direction only, no claim | Safe: Agentic engine 13/15, the others 2/15 to 10/15. LebTech's numbers measure a fault in our browser driver, not LebTech | supporting |
| [5-final-evaluation/data/quick-check/](5-final-evaluation/data/quick-check/README.md) | Quick direction check on 8 items of the sealed comparison, three new designs side by side (Amendment 3) | A guide for choosing the design direction, never a claim | development |
| [5-final-evaluation/data/development/](5-final-evaluation/data/development/README.md) | Seven made-up development items for the Agentic engine, graded blind once | Development items: never evidence of quality | development |

## The sealed comparison with ChatGPT and Claude

| Folder | What it is | Result in one line | Status |
| --- | --- | --- | --- |
| [4-against-chatgpt-and-claude/](4-against-chatgpt-and-claude/README.md) | The sealed comparison: Scout, ChatGPT (strongest), Claude (strongest) and Same model alone on 20 single requests and 15 buyer cards ([#610](https://github.com/han33-dotcom/TechScout/issues/610), runs [#613](https://github.com/han33-dotcom/TechScout/issues/613), grades [#614](https://github.com/han33-dotcom/TechScout/issues/614)). Results in [grades/](4-against-chatgpt-and-claude/data/grades/README.md) | Singles PASS: Scout 5/18 or 10/18, Same model alone 4/20 or 13/20 (unverified picks not good / good). No difference passes the claim rule; "TechScout adds value beyond its model" is not supported. The Amendment 9 safety-only recount is post hoc and not a result | headline |
| [4-against-chatgpt-and-claude/data/grades/](4-against-chatgpt-and-claude/data/grades/README.md) | The blind grades and results of the sealed comparison ([#614](https://github.com/han33-dotcom/TechScout/issues/614)). The safety-only recount in it (Amendment 9) was decided after the results were seen and is not a result | No paired test supports "better than" either way; see the folder's README for every count | headline |

## Scout on unseen requests

| Folder | What it is | Result in one line | Status |
| --- | --- | --- | --- |
| [2-first-engine-test/](2-first-engine-test/README.md) | The holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)): run plan, lock and the 80 run records of Scout Loop and Scout Orchestrator on eval-20 and holdout-20. The graded report and the design choice are in [report.md](2-first-engine-test/data/notes/report.md) ([#308](https://github.com/han33-dotcom/TechScout/issues/308)) | On holdout-20, Scout Loop passed 17 and Scout Orchestrator 15; every baseline passed 3 or fewer. Design choice: Scout Loop | headline |
| [2-first-engine-test/data/grades/](2-first-engine-test/data/grades/README.md) | Blind grades of all arms on the same 40 requests, in one shuffled pool ([#460](https://github.com/han33-dotcom/TechScout/issues/460)). Tables: [tables.md](2-first-engine-test/data/grades/tables.md) | holdout-20 PASS: Scout Loop 17 (0.64-0.95), Scout Orchestrator 15 (0.53-0.89), best baseline 3; misleading: 1 and 2 | headline |
| [2-first-engine-test/data/extra-checks/live-check/](2-first-engine-test/data/extra-checks/live-check/README.md) | Live check: 40 sampled offers re-opened on the shops' pages about 24 h later ([#384](https://github.com/han33-dotcom/TechScout/issues/384)). Protocol in the README, results in [results.md](2-first-engine-test/data/extra-checks/live-check/results.md) | 38 of 39 checked offers correct (97%; 87–100%); the one wrong price was off by USD 0.01 (L01) | headline |
| [2-first-engine-test/data/extra-checks/pass-threshold/](2-first-engine-test/data/extra-checks/pass-threshold/README.md) | The pass bar fixed in advance ([#381](https://github.com/han33-dotcom/TechScout/issues/381)) and the paired test against the best baseline ([#384](https://github.com/han33-dotcom/TechScout/issues/384)) | Meets the threshold: no and no (Scout Loop fails T1 on H03; Scout Orchestrator fails T1 and T4). Paired test: supported against every tied best baseline | headline |
| [2-first-engine-test/data/extra-checks/second-run/](2-first-engine-test/data/extra-checks/second-run/README.md) | Scout Loop and Scout Orchestrator once more on holdout-20, a repeat for consistency, not a fresh test ([#471](https://github.com/han33-dotcom/TechScout/issues/471)) | Pass 2: 16/20 and 14/20; both passes 33/40 against 29/40; not significant (exact McNemar p = 0.45) | supporting |
| [2-first-engine-test/data/extra-checks/strict-grading/](2-first-engine-test/data/extra-checks/strict-grading/README.md) | Post hoc re-score of each arm's top pick against same-day evidence ([#308](https://github.com/han33-dotcom/TechScout/issues/308)) | Post hoc. Top picks right 12 of 12 (Scout Loop) and 13 of 13 (Scout Orchestrator); the baselines scored 0.25 to 0.83 | supporting (post hoc) |
| [2-first-engine-test/data/answers-of-others/](2-first-engine-test/data/answers-of-others/README.md) | Captures of One Souq search, One Souq Ask AI, ChatGPT search and Claude web search on the same 40 requests ([#307](https://github.com/han33-dotcom/TechScout/issues/307)) | 158 of 160 captured; One Souq Ask AI hit its daily limit (no H19, H20) | headline (input) |
| [2-first-engine-test/data/answers-without-ai/](2-first-engine-test/data/answers-without-ai/README.md) | Rules only: a catalogue search with fixed rules and no model, on the same 40 requests ([#383](https://github.com/han33-dotcom/TechScout/issues/383)) | holdout-20: 0 PASS of 20 | headline (input) |

## Choosing the design, cost and speed

| Folder | What it is | Result in one line | Status |
| --- | --- | --- | --- |
| [1-choosing-a-design/](1-choosing-a-design/README.md) | The design comparison of Scout Loop, Scout Pipeline and Scout Orchestrator on GPT-6.2 Sol and Sonnet 5.5 ([#272](https://github.com/han33-dotcom/TechScout/issues/272)). The set is contaminated: supporting for the design choice only | GPT-6.2 Sol: Scout Loop 16 PASS of 20, Scout Pipeline 5, Scout Orchestrator 11 | supporting |
| [1-choosing-a-design/data/second-grading/](1-choosing-a-design/data/second-grading/README.md) | Blind re-grade of the 120 design-comparison answers by two graders ([#309](https://github.com/han33-dotcom/TechScout/issues/309)), the grading method used from then on | Agreement between the two graders in its [summary](1-choosing-a-design/data/second-grading/summary.md) | supporting |
| [3-cost-and-speed/](3-cost-and-speed/README.md) | Cost, latency and usage per successful task, from the committed holdout records ([#388](https://github.com/han33-dotcom/TechScout/issues/388)) | Scout Loop USD 0.102 per PASS (33 PASS), Scout Orchestrator USD 0.070 per PASS (29 PASS) | supporting |
| [3-cost-and-speed/data/time-limits/](3-cost-and-speed/data/time-limits/README.md) | Scout Loop at run time limits of 60, 90 and 120 s, 3 repeats each, on the development requests ([#388](https://github.com/han33-dotcom/TechScout/issues/388)) | PASS 14, 16 and 14 of 24; USD per PASS 0.116, 0.151 and 0.183 | supporting |

## Inputs

| Folder | What it is | Result in one line | Status |
| --- | --- | --- | --- |
| [questions/](questions/README.md) | The request files of every set. The expectations are kept in separate `*-expectations.json` files | — | development |

[rubric-v2.md](grading-guides/rubric-v2.md) is the graders' rubric from the holdout evaluation on;
[rubric-comparison.md](grading-guides/rubric-comparison.md) is the rubric of the sealed comparison.

## Older and smaller checks

About 20 more checks left `main` on 28 Dec 2026 and are kept at the
[`v1.0-course`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/acceptance/scout) tag, with the same index: the first version's failed
held-out run, reruns after fixes, side checks against LebTech, development runs, simulated buyers and the edge-case and
attack requests. The [report](../docs/evaluation/report.md) and [design history](../docs/design/history.md) still state what
they showed.
