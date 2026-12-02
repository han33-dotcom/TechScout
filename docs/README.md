# TechScout documentation

| To find | Start here |
| --- | --- |
| What buyers should experience | [Buyer product contract v2](buyer-product-contract.md) |
| How the scout works | [Architecture](architecture.md) · [Scout agent](scout-agent.md) · [Conversation design](conversation-design.md) (not built) · [Demo server API](scout-demo-api.md) · [Scout evaluation](../acceptance/scout/README.md) · [Catalogue repair agent](catalog-repair.md) · [Shop discovery](shop-discovery.md) |
| What to work on | [Project board](https://github.com/users/han33-dotcom/projects/3) · [Team workflow](team-workflow.md) · [Decision log](decisions.md) |
| How to run or contribute | [Quick start](../README.md) · [Contributing](../CONTRIBUTING.md) · [Local development and recovery](local-development.md) · [Hosted demo](hosted-demo.md) |

## Infrastructure reference

This infrastructure belongs to the retired flow. It is not extended or deployed; the hosted scout page is the product (see [AGENTS.md](../AGENTS.md)).

| Area | Guides |
| --- | --- |
| Buyer application | [Browser API and worker](buyer-api.md) · [Comparison UI (retired)](buyer-ui.md) · [History and export](buyer-history.md) · [Accounts](buyer-accounts.md) |
| Inference and spend | [OpenRouter](openrouter.md) · [Shared ledger](shared-accounting.md) · [Local accounting](local-accounting.md) |

## Earlier implementations

The deterministic control flow, the single shopping agent and the two-agent experiment are retired. Their designs, studies and results are at the [`baseline/pre-scout`](https://github.com/han33-dotcom/TechScout/tree/baseline/pre-scout/docs) and [`archive/test/two-agent`](https://github.com/han33-dotcom/TechScout/tree/archive/test/two-agent/docs) tags. The [scout agent design](scout-agent.md#why-what-was-stopping-useful-answers) summarises why they fell short.
