# TechScout documentation

Names follow the [glossary](glossary.md). Graders start at [GRADING.md](../GRADING.md).

| To find | Start here |
| --- | --- |
| What buyers should experience | [Buyer product contract v2](buyer-product-contract.md) |
| How it works | [Architecture](architecture.md) · [Scout](scout-agent.md) · [Conversation design](conversation-design.md) · [Agentic engine](../app/agentic/README.md) · [TechScout page API](scout-demo-api.md) |
| How the design changed, and why | [Design history](design-history.md) · [Decision log](decisions.md) |
| What we measured | [Evidence index](../acceptance/scout/README.md) · [Evaluation scripts](../eval/README.md) · [Course report](report.md) · [Grading evidence](grading/) · [Benchmarks we borrowed methods from](benchmarks.md) |
| Failures and security | [Failure Matrix](failure-matrix.md) · [Threat model](threat-model.md) |
| How to run or contribute | [Quick start](../README.md) · [Contributing](../CONTRIBUTING.md) · [Team workflow](team-workflow.md) · [Project board](https://github.com/users/han33-dotcom/projects/3) |
| Names and terms | [Glossary](glossary.md) |

## Operating TechScout

| Area | Guides |
| --- | --- |
| The TechScout page | [Hosted demo: deploys, engine switch, limits, live grader session](hosted-demo.md) · [Team console](admin-console.md) · [Overview data](overview-data.md) |
| Shops | [Shop directory](shop-directory.md) · [Shop admission contract](shop-admission.md) · [Shop discovery](shop-discovery.md) · [Server reads](server-reads.md) |
| Catalogue | [Catalogue repair agent](catalog-repair.md) |
| Models and spend | [OpenRouter](openrouter.md) · [Shared ledger](shared-accounting.md) |
| Course presentation | [Talk](presentation/talk-outline.md) · [Poster](presentation/poster-outline.md) · [Q&A preparation](presentation/qa-prep.md) · [Defense briefs](presentation/defense-briefs.md) |

## Earlier designs

The retired buyer flow (its API, accounts, delivery quotes and workers) left `main` on 28 Dec 2026 and is kept at the
[`v1.0-course`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course) tag.

The Rules controller, the Shopping agent and the Two-agent design are retired. Their designs, studies and results are
at the [`baseline/pre-scout`](https://github.com/han33-dotcom/TechScout/tree/baseline/pre-scout/docs) and
[`archive/test/two-agent`](https://github.com/han33-dotcom/TechScout/tree/archive/test/two-agent/docs) tags. The
[design history](design-history.md) gives their order, what each showed and why we moved on; the
[Scout design](scout-agent.md#why-what-was-stopping-useful-answers) summarises why they fell short.
