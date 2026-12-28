**Graders: start here → [GRADING.md](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/GRADING.md)** (EECE 503P, Application path) · [Course report](docs/report.md) · [Glossary](docs/glossary.md)

# TechScout

TechScout helps buyers in Lebanon find the phone, laptop, tablet, monitor or pair of headphones they want at the
lowest listed price from a Lebanese seller. A buyer names a model, pastes a listing or describes what they need, in
English, Arabic or Arabizi. TechScout answers with the matching offers, each shop's listed price and a link to the exact
listing. The buyer buys on the shop's own site; TechScout does not check VAT or delivery and never handles payment.

**How it works.** A model plans the search, reads the buyer's words and judges which listings match. Code reads each
shop's own published data, checks every price, stock, condition and identity claim against a page read in the same
turn, and handles the money as exact decimals. *The model proposes; code decides what is true.*
[Scout design](docs/scout-agent.md) · [Architecture](docs/architecture.md) · [Buyer product contract](docs/buyer-product-contract.md)

## Try it

- **The TechScout page (hosted):** `https://18-199-4-148.sslip.io`. It asks for a passcode, given at the top of
  [GRADING.md](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/GRADING.md) and in the [demo guide](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/demo.md). Each conversation and day has a spend cap ([hosted demo](docs/deployment.md)).
- **Locally:** `python -m app.scout.server` serves the same page at http://127.0.0.1:8010. It needs model and ledger
  settings (see [Run the scout](#run-the-scout)).
- **Without any keys:** the offline test suite, the trace viewer and the result tables all run from committed files
  ([what runs offline](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/GRADING.md#what-runs-offline-and-what-needs-credentials)).

**Which engine answers on the page.** Since 5 Dec 2026 the page's conversations are answered by the **Agentic engine**
([`app/agentic`](app/agentic/README.md)): the model runs the whole turn and code checks what it writes.
The evaluated system is **Scout** ([`app/scout`](app/scout/)): its last evaluated version is `437c4ba`, and `main` adds the fixes made after the sealed comparison's grades ([#689](https://github.com/han33-dotcom/TechScout/pull/689)), checked on development requests only. One setting, `TECHSCOUT_ENGINE`,
switches between them ([decision](docs/decisions.md), [hosted demo](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/hosted-demo.md#conversation-engine-scout-or-the-agentic-experiment)).
Scout's results below were measured on Scout; the Agentic engine's on the Agentic engine (last row).

## What we found

All numbers below come from committed files; the [evidence index](acceptance/scout/README.md) lists every evaluation
and its status.

| Result | What it shows |
| --- | --- |
| **Holdout evaluation** ([#289](https://github.com/han33-dotcom/TechScout/issues/289)), 20 fresh requests, graded blind | Scout Loop 17 PASS of 20, Scout Orchestrator 15. The best of five baselines got 3 (One Souq search 3 of 20, One Souq Ask AI 3 of 18); ChatGPT search 2, Claude web search 2, Rules only 0. Scout Loop against One Souq search: exact McNemar p = 0.0005, paired difference +0.70 (95% interval +0.45 to +0.90) ([tables](acceptance/scout/eval-289/grades/tables.md#holdout-20-fresh-the-headline), [paired test](acceptance/scout/eval-289/threshold-381-384/results.md)) |
| **Pass bar fixed in advance** ([#381](https://github.com/han33-dotcom/TechScout/issues/381)) | **Not met.** Rule T1 allowed no misleading answer; Scout Loop gave one (H03, an unsupported "Windows 11 Pro" claim) and Scout Orchestrator two. Both met the PASS-rate rules T2 and T3 ([verdict](docs/acceptance-threshold.md#part-2-applied-to-holdout-20-after-308)) |
| **Live check** ([#384](https://github.com/han33-dotcom/TechScout/issues/384)) | 39 sampled offers re-opened about 24 hours later: 38 matched the answer (97%, interval 87-100%); the one error was USD 0.01 ([results](acceptance/scout/eval-289/live-check/results.md)) |
| **Sealed comparison** ([#610](https://github.com/han33-dotcom/TechScout/issues/610)), Scout against ChatGPT (strongest), Claude (strongest) and Same model alone | **No paired test supports "better than" in either direction**, so "Scout adds value beyond its model" is not supported. Scout made the most wrong claims on single requests (6 of 18). This result led to the Agentic engine ([results](acceptance/scout/comparison-610/grades/README.md)) |
| **Agentic engine evaluation** ([#614](https://github.com/han33-dotcom/TechScout/issues/614), stage 2), 30 new sealed requests, six arms, graded blind | Safe answers (PASS or PARTIAL): Agentic engine 28 of 30 (79-98%); GPT-6.2 Sol in Codex at high effort 20, GPT-6.1 Terra 17, GPT-6 Luna 17, Claude Fable 5.2 9, LebTech Volt 5. **Better than each of the five by the test fixed before the run**; the closest is GPT-6.2 Sol (Holm p 0.02, difference +10% to +47%). "Safe" became the claim measure after stage 1's results, before any stage 2 request existed. On strict PASS it had 15 of 30 against 1 to 9, but there the test does not show it better than GPT-6.2 Sol alone: its clear gain is fewer wrong claims (1 item against 8) ([strict](acceptance/scout/agentic-experiment/stage-2/strict.md), [results](acceptance/scout/agentic-experiment/stage-2/RESULTS.md), [protocol](acceptance/scout/agentic-experiment/PROTOCOL.md)) |

How the design got here, from a rules controller to the Agentic engine, and why each step was taken:
[design history](docs/design-history.md).

## Run the scout

Use Python 3.11 (the CI version). Live runs need `OPENROUTER_API_KEY` in `.env`, `var/inference.json` (copy
`config/inference.example.json`) and the shared ledger settings ([OpenRouter](docs/openrouter.md),
[shared ledger](docs/shared-accounting.md)).

```sh
python -m pip install -r requirements.txt
python -m app.scout "How much is a new Samsung Galaxy A56 5G with 256 GB?"
python -m app.scout.server                     # the TechScout page at http://127.0.0.1:8010
python eval/run_scout.py acceptance/scout/requests/development.json --out var/scout-eval/dev
```

The offline tests use synthetic shops and a scripted model, with no network and no keys (about 3,300 tests, about
12 minutes):

```sh
python -m unittest discover -s tests -v
```

## Where things are

| Folder | What it holds |
| --- | --- |
| [`app/scout/`](app/scout/) | Scout, the conversation layer, the TechScout page server, shop reads, the checker, the catalogue and shop directory |
| [`app/agentic/`](app/agentic/README.md) | The Agentic engine |
| [`acceptance/scout/`](acceptance/scout/README.md) | Every evaluation: requests, run records, grades and results, with an index |
| [`eval/`](eval/README.md) | The scripts that run, grade and tabulate the evaluations |
| [`tests/`](tests/) | The offline test suite |
| [`docs/`](docs/README.md) | Design, grading evidence, operations and the [decision log](docs/decisions.md) |
| `app/` (other modules), `migrations/` | What the engines share: the spending ledger, model calls, storage and its database schema |

The retired designs themselves are kept at the [`baseline/pre-scout`](https://github.com/han33-dotcom/TechScout/tree/baseline/pre-scout)
and [`archive/test/two-agent`](https://github.com/han33-dotcom/TechScout/tree/archive/test/two-agent) tags.

## Project guides

[Documentation index](docs/README.md) · [Glossary](docs/glossary.md) · [Contributing](CONTRIBUTING.md) ·
[Team workflow](docs/team-workflow.md) · [Agent rules](AGENTS.md) · [Project board](https://github.com/users/han33-dotcom/projects/3)
