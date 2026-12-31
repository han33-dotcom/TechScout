# TechScout documentation

New here? Start with the [final report](evaluation/report.md) or [how the engine is designed](design/model-and-code.md). Names are
explained in the [glossary](glossary.md), and every important choice is in the [decision log](decisions.md).

## [`product/`](product): who it is for

| Page | What it answers |
| --- | --- |
| [Buyers](product/buyers.md) | Who has this problem, and how much prices differ between Lebanese shops |
| [Buyer contract](product/buyer-contract.md) | What TechScout promises a buyer |

## [`design/`](design): how it works

| Page | What it answers |
| --- | --- |
| [Model and code](design/model-and-code.md) | What the model decides, what code checks, and why |
| [Architecture](design/architecture.md) | The parts, the settings, and what happens when something is down |
| [Tools](design/tools.md) | What the model can call, with every limit and error |
| [Page API](design/page-api.md) | How the chat page talks to the server |
| [Security](design/security.md) | What could go wrong on purpose, and what stops it |
| [Failures](design/failures.md) | What the buyer sees when a shop, the model or the page fails |
| [History](design/history.md) | The five designs, what each showed and why we moved on |

The engine's own page is in [`app/engine`](../app/engine/README.md).

## [`evaluation/`](evaluation): how well it works

| Page | What it answers |
| --- | --- |
| [Report](evaluation/report.md) | The final report: every claim with its evidence |
| [Error analysis](evaluation/error-analysis.md) | What went wrong, and why |
| [Traces](evaluation/traces.md) | One good answer and one bad one, step by step |
| [Rules only](evaluation/rules-only.md) | What happens without a model |
| [Pass threshold](evaluation/pass-threshold.md) | The bar the first engine had to meet, fixed before its grades were read |
| [Benchmarks](evaluation/benchmarks.md) | How published tests compare, and why we ran none |
| [Reproduce](evaluation/reproduce.md) | How to rebuild the result tables, offline |
| [Price study](evaluation/price-study/20261130T105604Z-20de33.md) | The full table behind the price differences |

The questions, answers and grades are in [`results`](../results/README.md), with a readable page for each of the
[30 final questions](../results/5-final-evaluation/questions/README.md).

## [`operations/`](operations): how it was run

TechScout is shut down. These pages describe how the running product was operated.

| Page | What it answers |
| --- | --- |
| [Deployment](operations/deployment.md) | Where it ran and what ran every day |
| [Spending](operations/spending.md) | How the budget was kept, and how models were called |
| [Shop directory](operations/shop-directory.md) | Where the list of shops lives and who can change it |
| [Shop admission](operations/shop-admission.md) | What a shop must pass to join |
| [Shop discovery](operations/shop-discovery.md) | How new shops were found |
| [Team console](operations/team-console.md) | The team's private page |
| [Repair agent](operations/repair-agent.md) | The agent that worked out why a shop's data broke |

To run the tests or contribute: [run the tests](../README.md#run-the-tests), [contributing](../CONTRIBUTING.md) and the
[project rules](../AGENTS.md).

## Earlier versions

Scout, the first engine, is at the `v1.0-course` tag with its design:
[how it worked](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/scout-agent.md),
[its conversation](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/conversation-design.md) and
[what its agent decided](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/agentic-design.md). So is the first buyer flow, with its accounts,
delivery quotes and workers ([tag](https://github.com/han33-dotcom/TechScout/tree/v1.0-course)).

The three designs before Scout are at the [`baseline/pre-scout`](https://github.com/han33-dotcom/TechScout/tree/baseline/pre-scout/docs) and
[`archive/test/two-agent`](https://github.com/han33-dotcom/TechScout/tree/archive/test/two-agent/docs) tags. The [history](design/history.md) gives their order.
