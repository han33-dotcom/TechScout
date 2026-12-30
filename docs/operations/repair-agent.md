# Catalogue repair agent

Every night TechScout read its shops' catalogues. When a shop's data broke, this agent was built to work out why and
propose a fix. **It never changes anything itself:** a person applies every fix. The code is
[`repair.py`](../../app/catalogue/repair.py).

**It never handled a real alert.** It ran once on GitHub, as a trial by hand on 30 November 2026, and its automatic start
was never switched on. Everything else was tested offline.

## What one repair does

1. **Starts from an alert.** The [health checks](../../app/catalogue/health.py) flag a shop whose read failed, or whose
   products or prices suddenly dropped.
2. **Looks at the history:** the last seven days of runs for that shop.
3. **Reads the shop:** robots.txt and up to 8 pages, under the same polite rules as every other read.
4. **Asks a model** what went wrong, for at most 3 turns. It can ask for another page, propose a change to the shop's
   entry, report a problem in our reader's code, or say there is no safe fix.
5. **Checks the proposal in code,** then posts it on the alert's GitHub issue with the evidence and the cost.

## What it may propose

| Field | Allowed | Checked in code |
| --- | --- | --- |
| Shop platform | A platform we know | It must match what code detected on the shop in this repair |
| Switched on or off | Off only | It needs a written reason |
| Feed or search address | An address on the shop's own site | robots.txt must allow it, and a feed must have been read successfully |
| Notes | One sentence | Links to other sites, mentions and HTML are removed |

Anything else is refused, and one bad field refuses the whole proposal. Adding a shop or switching one back on stays with
the [admission contract](shop-admission.md). Text from a shop's page is given to the model as data, never as instructions.

## What the trial run taught us

In that trial, a shop refused every request from GitHub's servers. The model proposed switching it off, and the code
checks agreed. But the shop was fine: it blocked GitHub's shared addresses and answered a normal laptop minutes later.

So code now has a rule: **a shop we read successfully in the last 14 days is never switched off because it refuses us.**
When nearly every request is refused, the model isn't even asked. Code writes the diagnosis itself: read the shop from
another address, and never try to get around its protection.

## Limits on one repair

| | |
| --- | --- |
| Model calls | 3 |
| Shop pages | 8, plus robots.txt |
| Time | 5 minutes |
| Cost | USD 0.50, held in the [ledger](spending.md) before anything is sent |
| Attempts for one alert | 3 a day |

## What it can't do

- **It doesn't fix code.** A problem in our reader is only described.
- **It can't tell a real block from a GitHub-only one** until 14 days have passed without a successful read. A person can
  decide sooner.
- **The diagnosis is the model's own summary,** except when code writes it. The evidence list and the before-and-after table
  always come from code.

## More detail

The full manual, with settings and commands, is at the
[`v1.0-course`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/catalog-repair.md) tag. The tests run with
`python -m unittest tests.catalogue.test_repair`.
