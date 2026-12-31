# Glossary: the names used in this repository

The project went through several designs and many evaluations, and older files use the names of their time:
"design C", "the team", "TechScout A", "the [#289](https://github.com/han33-dotcom/TechScout/issues/289) runs". This page gives each thing **one name**, says which old
names mean the same thing, and defines every word used to report results.

**What follows these names.** The living documents (README, `AGENTS.md`, the report and the guides
under `docs/`) use the names on this page. Three kinds of files keep their original wording, on purpose:

- **Pre-registered protocols** (for example [pass threshold](evaluation/pass-threshold.md) and
  [comparison-610](../results/4-against-chatgpt-and-claude/README.md)). Their hashes were posted before any run, and
  rewording them afterwards would weaken that record.
- **Evaluation records** under [`results/`](../results/README.md): run reports, grades, generated
  tables and the README written with each result. Each folder has a banner with its plain name and status.
- **The decision log** ([decisions.md](decisions.md)), which is append-only.

File and folder paths, IDs inside data files, code identifiers and environment variables are not renamed. Paths are
linked from issues and pull requests, IDs are covered by the hashes in run locks, and the evaluated code is frozen.
When this page and an older file disagree on a name, this page is the reference.

Contents: [Systems and designs](#systems-and-designs) · [Products we compared against](#products-we-compared-against) ·
[Request sets](#request-sets) · [IDs that look alike](#ids-that-look-alike) · [Result words](#result-words) ·
[Other terms](#other-terms) · [Environment variables](#environment-variables) · [Writing rules](#writing-rules)

## Systems and designs

| Name | Older names you will meet | What it is | Where | Status |
| --- | --- | --- | --- | --- |
| **TechScout** | — | The whole project and product: the TechScout page, the catalogue, the shop directory and the agents behind them | this repository | current |
| **the TechScout page** | scout page, demo page, hosted page, demo server | The web page buyers use. It ran on AWS until 28 Dec 2026 ([how it was deployed](operations/deployment.md)) and runs locally with `python -m app.web.server` | [`app/web/server.py`](../app/web/server.py), [`app/web/page.py`](../app/web/page.py) | current |
| **Rules controller** | deterministic control flow, the control, the full controller | Generation 1: fixed rules read the request, searched supported shops and matched the variant; a model could widen a search or explain results | tag [`baseline/pre-scout`](https://github.com/han33-dotcom/TechScout/tree/baseline/pre-scout) | retired |
| **Shopping agent** | single shopping agent, agent-primary | Generation 2: one model-driven shopping agent behind the old buyer interface | tag `baseline/pre-scout` | retired |
| **Two-agent** | two-agent experiment | Generation 3: two cooperating agents | tag [`archive/test/two-agent`](https://github.com/han33-dotcom/TechScout/tree/archive/test/two-agent) | retired |
| **Scout** | the scout, scout agent | Generation 4: the model plans the search and judges matches; code reads the shops' own data and decides what is true. "Scout" alone means the chosen variant, Scout Loop, with its conversation layer. Last evaluated version `437c4ba`; fixes of [#689](https://github.com/han33-dotcom/TechScout/pull/689) followed | [`app/scout/`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/app/scout) at the `v1.0-course` tag | evaluated, retired |
| **Scout Loop** | design A, A, TechScout A, the tool loop, arm A | One agent calling tools in a loop. Chosen in [#308](https://github.com/han33-dotcom/TechScout/issues/308) | [`app/scout/agent.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py) | evaluated, chosen |
| **Scout Pipeline** | design B, B, the pipeline, the code-orchestrated pipeline | A planner agent; code searches and opens listings; verifier agents judge them; code writes the answer. Dropped after [#272](https://github.com/han33-dotcom/TechScout/issues/272) | [`app/scout/pipeline.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/pipeline.py) (`orchestrator='code'`) | dropped |
| **Scout Orchestrator** | design C, C, TechScout C, the team, arm C | An orchestrator agent directs a search agent and verifier agents, then writes the answer. Lost to Scout Loop in [#308](https://github.com/han33-dotcom/TechScout/issues/308) | [`app/scout/pipeline.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/pipeline.py) (`orchestrator='llm'`) | kept for comparison |
| **Scout Pipeline + Catalogue** | design D, D | Scout Pipeline with the search step reading a local copy of the shops' catalogues (price and stock still read live). Only in the [flow comparison](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/flow-comparison/results.md); the catalogue idea lives on in Scout's catalogue search | — | dropped |
| **Agentic engine** | the agentic experiment, the experiment, a free agent, `TECHSCOUT_ENGINE=agentic` | Generation 5: the model runs the whole conversation turn; code checks what it writes (quotes, prices, limits, claims) instead of guarding what goes in | [`app/engine/`](../app/engine/README.md), [`app/engine/turns.py`](../app/engine/turns.py) | evaluated ([#614](https://github.com/han33-dotcom/TechScout/issues/614)); on the TechScout page since 5 Dec 2026 |
| **conversation layer** | the chat, conversation turns, `steps`, `hybrid`, `table` | Scout's multi-turn chat on the TechScout page ([conversation design](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/conversation-design.md)) | [`app/scout/conversation_*.py`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/app/scout) at the `v1.0-course` tag | retired with Scout |
| **the team** | — | The three people who built TechScout. Never a design | — | — |

The order of the designs, what each showed and why we moved on: [design history](design/history.md).

## Products we compared against

| Name | Older names | What it is |
| --- | --- | --- |
| **One Souq search** | onesouq-search | One Souq's own product search, used by hand ([#307](https://github.com/han33-dotcom/TechScout/issues/307)) |
| **One Souq Ask AI** | onesouq-ask-ai | One Souq's AI assistant |
| **ChatGPT search** | chatgpt-search | ChatGPT with web search, in [#307](https://github.com/han33-dotcom/TechScout/issues/307) |
| **Claude web search** | claude-web-search | Claude with web search, in [#307](https://github.com/han33-dotcom/TechScout/issues/307) |
| **ChatGPT (strongest)** | `chatgpt_strongest` | ChatGPT's strongest setting, in the sealed comparison ([#610](https://github.com/han33-dotcom/TechScout/issues/610)) |
| **Claude (strongest)** | `claude_strongest` | Claude's strongest setting, in the sealed comparison |
| **Same model alone** | the control, control arm | GPT-6.2 Sol with web search and a one-line prompt, without TechScout: the test of whether TechScout adds anything beyond its model ([#611](https://github.com/han33-dotcom/TechScout/issues/611)) |
| **Rules only** | rules-only baseline | A catalogue search with fixed rules and no model ([#383](https://github.com/han33-dotcom/TechScout/issues/383), [method](../eval/rules_baseline.md)) |
| **LebTech AI mode** | LebTech, lebtech | The AI mode of LebTech, a Lebanese price-comparison site ([#680](https://github.com/han33-dotcom/TechScout/issues/680)) |

**Arms of the Agentic engine's evaluation** ([#614](https://github.com/han33-dotcom/TechScout/issues/614), stages 1 and 2). In its records the Agentic engine is the arm `agentic`, "Experiment" or "TechScout (experiment)". The others: **Claude Fable 5.2 high** (`claude_strongest`, in Claude Code), **GPT-6.2 Sol high** (`codex_sol`, in Codex), **GPT-6.1 Terra high** (`codex_terra`), **GPT-6 Luna high** (`codex_luna`) and **LebTech Volt** (`lebtech`, LebTech's advisor). GPT-6.2 Sol high is the same model as the Agentic engine, used on its own at higher effort.

**The model.** Scout, the Agentic engine and Same model alone all use **GPT-6.2 Sol** at medium effort
(`openai/gpt-6.2-sol` on OpenRouter; older text says "Sol 6.2"). The earlier generations used GPT-6.1 Sol, a
different, older model. Sonnet 5.5 was the second model in [#272](https://github.com/han33-dotcom/TechScout/issues/272).

## Request sets

The canonical name of a set is its file or folder name, so the prose and the paths always match.

| Name | IDs | Size | What it is | Status |
| --- | --- | --- | --- | --- |
| `development` | D01-D08 | 8 | Requests used to build and tune Scout | development: never evidence of quality |
| `eval-20` | E01-E20 | 20 | First evaluation set ([#272](https://github.com/han33-dotcom/TechScout/issues/272)); later used in development | **contaminated**: context only |
| `holdout-20` | H01-H20 | 20 | Fresh set written before any change after [#272](https://github.com/han33-dotcom/TechScout/issues/272) and run once under a lock ([#289](https://github.com/han33-dotcom/TechScout/issues/289)). Made of `holdout-10` (H01-H10) and `holdout-10b` (H11-H20) | the headline set |
| the [#481](https://github.com/han33-dotcom/TechScout/issues/481) set | N01-N16 | 16 | Sealed new requests for checking the fixes after [#308](https://github.com/han33-dotcom/TechScout/issues/308) ([#481](https://github.com/han33-dotcom/TechScout/issues/481)) | first run blind; the rerun after fix-forward is not blind |
| `robustness` | R01-R08 | 8 | Edge cases, bad input and attacks | history: contract v1 |
| `probes` | P01-P07 | 7 | Small probes of single behaviours | development |
| frozen 20 | B05-B43 (20 IDs) | 20 | Contract v1 set in [`heldout/frozen`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/acceptance/scout/heldout) | history: contract v1, contaminated |
| reserved six | C01-C07 (six used) | 6 | Contract v1 confirmation requests in [`heldout/confirmation`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/acceptance/scout/heldout) | history: contract v1 |
| flow comparison | F01-F16 | 16 | The four Scout variants compared on 28 Nov ([results](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/flow-comparison/results.md)) | history: measured before the [#273](https://github.com/han33-dotcom/TechScout/issues/273) checker |
| buyer links | L01-L07 | 7 | Requests with pasted links to sellers outside the directory ([#368](https://github.com/han33-dotcom/TechScout/issues/368)) | supporting |
| live-check sample | L01-L39 | 39 | Offers sampled from the holdout answers and re-opened about 24 h later ([#384](https://github.com/han33-dotcom/TechScout/issues/384)) | headline |
| sealed comparison | singles and cards | 20 + 15 | Single requests and five-turn buyer cards, sealed before any run ([#610](https://github.com/han33-dotcom/TechScout/issues/610)) | headline |
| LebTech check | S01-S10 | 10 | First check against LebTech AI mode | replaced by the 40-question rerun |
| LebTech check 40 | S01-S40 | 40 | The rerun against LebTech AI mode, both run at the same time | supporting (side check) |
| simulated buyers | G01-G25 | 25 | A cheap model plays a buyer with a hidden goal on synthetic shops ([#626](https://github.com/han33-dotcom/TechScout/issues/626)) | supporting (run 2) |
| development conversations | V1-V6, M1-M8 | 6 + 8 | Conversations used to build the conversation layer | development |
| reader messages | — | 60 visible + sealed half | Messages for the conversation reader, with the [#591](https://github.com/han33-dotcom/TechScout/issues/591) re-test | supporting (re-test) |
| fresh rehearsal | F609-01 to F609-10 | 10 | New conversations for rehearsing the live demo ([#609](https://github.com/han33-dotcom/TechScout/issues/609)) | rehearsal, not evaluation |

Which result each folder holds, and whether it is headline, supporting, history or development: the
[evidence index](../results/README.md).

## IDs that look alike

Some prefixes mean different things in different sets. Living documents always write the set with the ID:

| Prefix | Meanings | Write |
| --- | --- | --- |
| A, B, C, D | Scout variants (in run records `design: "A"`) · frozen-20 requests B05... · reserved confirmation requests C01... | "Scout Loop", "frozen-20 B05", "reserved C03" |
| L | buyer-links requests · live-check samples | "buyer-links L01", "live-check L01" |
| T | threshold rules T1-T4 · time-limit folders `T60`, `T90`, `T120` | "threshold rule T1", "the 120 s limit" |
| F | flow-comparison requests · fresh rehearsal F609-... | "flow-comparison F03", "rehearsal F609-03" |
| S | LebTech items · some fixes-689 conversations | "LebTech S07" |
| C1-C6 | rules of the sealed comparison's cards | "card rule C3" |
| T1-T29, F1-F12, C1-C11 | threats in the [threat model](design/security.md) · rows of the [Failure Matrix](design/failures.md) (shop failures F, conversation failures C) | "threat T5", "Failure Matrix row F9" |

## Result words

| Word | Meaning |
| --- | --- |
| **PASS / PARTIAL / FAIL** | The verdict on one answer under [rubric v2](../results/grading-guides/rubric-v2.md): the buyer got what they needed / part of it / not |
| **misleading** | A flag on any verdict: the answer told the buyer something false that they could not see for themselves (a wrong price, "new" without evidence, an unsupported spec). The worst outcome |
| **verified / confirmed offer** | An offer whose price, identity and stock or condition claims code bound to a page read in the same run |
| **unverified pick** | In the sealed comparison and the LebTech checks, a pick whose link our reader could not open. Every result there is shown both ways: counted as good and counted as not good |
| **accept / review** | The rule in [pass threshold](evaluation/pass-threshold.md) on the fields the buyer sees: "accept" answers can be used as they are; "review" answers need the buyer to check |
| **threshold rules T1-T4** | The pass bar fixed before the holdout grades were read: T1 no misleading answer, T2 beat the best baseline with margin, T3 PASS rate lower bound at least 0.40, T4 no wrong "accept" answer |
| **safe** | PASS or PARTIAL: no wrong claim and none of the buyer's limits broken, or an honest "nothing found". It can still be incomplete, or hold a claim no page proves. The main measure of the final evaluation, fixed before its 30 requests existed. In the sealed comparison it was chosen after the results (Amendment 9), so it supports no claim there |
| **blind grading** | Graders scored answers without knowing which system wrote them, in one shuffled pool |
| **Wilson interval** | The 95% range for a rate measured on few cases |
| **McNemar test, paired bootstrap** | Tests on the same requests answered by two systems; a "better than" claim needs both to pass the rule fixed in advance |
| **contaminated** | A set whose requests were seen while building or tuning, so its score overstates performance |
| **after fix-forward, not blind** | A rerun on requests whose failures were read before the fix: regression evidence, not a fresh score |

## Other terms

| Term | Meaning |
| --- | --- |
| **shop directory** | The reviewed Lebanese shops TechScout reads, stored as data in `catalog.shops` ([shop directory](operations/shop-directory.md)) |
| **admission contract** | The checks a shop must pass in code to join the directory ([shop admission](operations/shop-admission.md)) |
| **catalogue / catalogue snapshot** | The nightly copy of the shops' listings that Scout searches first; buyer-facing claims are re-read live |
| **reader** | The code that opens shop pages under robots rules and per-shop limits ([`app/reading/safe_web.py`](../app/reading/safe_web.py)) |
| **checker / verifier** | The code that decides what an answer may claim ([`app/scout/verify.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py), [`app/scout/claims.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/claims.py)) |
| **shared ledger** | The spend ledger every paid model call reserves and settles in ([spending](operations/spending.md)) |
| **run lock / evaluation lock** | The record that pins the code, catalogue and inputs of an evaluation, and blocks catalogue changes while it runs |
| **retired flow** | The buyer API, run worker and React interface of generations 1-3. Removed from `main` on 28 Dec 2026; kept at the `v1.0-course` tag |

## Environment variables

Variable names keep their history. Two are worth knowing:

- `TECHSCOUT_DEMO_PASSCODE`, `TECHSCOUT_DEMO_ORIGIN` and `TECHSCOUT_DEMO_BIND` configure **the TechScout page**;
  "demo" is its old name.
- `TECHSCOUT_INFERENCE_CONFIG` is the **path** to the inference file; `TECHSCOUT_INFERENCE_JSON` holds the file's
  **content**, which the repair workflow writes to a file. They are not duplicates.

## Writing rules

1. Use the names on this page. On the first mention in a document, give the old letter once when the linked
   evidence uses it: "Scout Loop (design A)".
2. Name a result by what it is and link its issue: "the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289))",
   not "the [#289](https://github.com/han33-dotcom/TechScout/issues/289) runs". In files in this repository a bare `#289` is not a link.
3. Write the set with an ID that has a look-alike (see [IDs that look alike](#ids-that-look-alike)).
4. Say "the team" only for people.
