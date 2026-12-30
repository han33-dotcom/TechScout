# TechScout documentation

Names follow the [glossary](glossary.md).

| To find | Start here |
| --- | --- |
| Who it is for | [Users and today's workflow](user-and-workflow.md) · [Buyer product contract v2](buyer-product-contract.md) |
| How it works | [Design: what the model decides and what code checks](agentic-design.md) · [Architecture](architecture.md) · [Agentic engine](../app/engine/README.md) · [TechScout page API](scout-demo-api.md) · [Tools and state](tool-contracts.md) · [Traces](traces.md) |
| How the design changed, and why | [Design history](design-history.md) · [Decision log](decisions.md) |
| What we measured | [Final report](report.md) · [Evidence index](../acceptance/scout/README.md) · [Rebuild the tables](reproduce.md) · [Error analysis](error-analysis.md) · [Pass threshold](acceptance-threshold.md) · [Rules-only baseline](rules-baseline-analysis.md) · [Benchmarks we borrowed methods from](benchmarks.md) |
| Failures and security | [Failure Matrix](failure-matrix.md) · [Threat model](threat-model.md) |
| How to run or contribute | [Run the tests](../README.md#run-the-tests) · [Contributing](../CONTRIBUTING.md) · [Project rules](../AGENTS.md) |
| Names and terms | [Glossary](glossary.md) |

## How it was operated

TechScout is shut down. These guides describe how the running product was operated.

| Area | Guides |
| --- | --- |
| The TechScout page | [How it was deployed](deployment.md) · [Team console](admin-console.md) · [Overview data](overview-data.md) |
| Shops | [Shop directory](shop-directory.md) · [Shop admission contract](shop-admission.md) · [Shop discovery](shop-discovery.md) |
| Catalogue | [Catalogue repair agent](catalog-repair.md) |
| Models and spend | [OpenRouter](openrouter.md) · [Shared ledger](shared-accounting.md) |

## Earlier designs

Scout, the first engine, left `main` on 29 Dec 2026. Its code and design are at the `v1.0-course` tag:
[how it worked](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/scout-agent.md), [its conversation](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/conversation-design.md) and
[what its agent decided and code checked](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/agentic-design.md).

The retired buyer flow (its API, accounts, delivery quotes and workers) left `main` on 28 Dec 2026 and is kept at the
[`v1.0-course`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course) tag.

The Rules controller, the Shopping agent and the Two-agent design are retired. Their designs, studies and results are
at the [`baseline/pre-scout`](https://github.com/han33-dotcom/TechScout/tree/baseline/pre-scout/docs) and
[`archive/test/two-agent`](https://github.com/han33-dotcom/TechScout/tree/archive/test/two-agent/docs) tags. The
[design history](design-history.md) gives their order, what each showed and why we moved on; the
[Scout design](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/scout-agent.md#why-what-was-stopping-useful-answers) summarises why they fell short.
