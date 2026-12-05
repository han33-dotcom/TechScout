# Server reads: shop pages read on the demo server, scheduled from GitHub

[#532](https://github.com/han33-dotcom/TechScout/issues/532). Shopify rate-limits GitHub's shared runner
addresses ([#354](https://github.com/han33-dotcom/TechScout/issues/354)), and some shops refuse them outright
(Tech Zone, [#363](https://github.com/han33-dotcom/TechScout/issues/363); Expert-Zone,
[#466](https://github.com/han33-dotcom/TechScout/issues/466)). The [hosted demo](hosted-demo.md) server (EC2 in
Frankfurt, one fixed address) reads them without blocks. So those reads run there, and nothing in the running
project depends on a laptop.

| Runs on the TechScout page's server | Stays on GitHub |
| --- | --- |
| the reading queue by night ([#575](https://github.com/han33-dotcom/TechScout/issues/575)): first reads and unfinished passes of trial and live shops, one shop per job | the logs and job summaries; by day the queue itself, on a runner |
| the nightly read of shops marked `"github_blocked": true` | the nightly read of every other shop, publishing, health checks |
| discovery's admission reads of candidate shops | searches, directory pages, the contract's decision, the shop directory writes, `shop-review` issues |
| | planning the queue, publishing each shop read, checking trial shops, the queue's alerts |
| admission evidence of a GitHub-blocked shop | the contract's decision and the shop directory write |

The code is `app/scout/server_reads.py` (planner, runner, jobs) and `ops/aws-demo/server-read.sh` (the server
side).

## How it runs

```
GitHub job (environment demo, id-token: write)
  -- OIDC token --> role techscout-demo-github-deploy (the deploy role, no AWS keys in GitHub)
  -- SSM send-command AWS-RunShellScript --> server-read.sh start <job> <seconds> <spec>
        guards; docker run techscout-read (the demo's own image) python -m app.scout.server_reads job <spec>
  -- SSM, every 30 s --> server-read.sh status <job>      running | done <exit> <bytes>
  -- SSM, one piece at a time --> server-read.sh chunk <job> <n>   (out/ and job.log, tar.gz, base64)
  -- SSM --> server-read.sh clean <job>
GitHub job: checks the output, publishes, writes the shop directory or opens the issue
```

- **Access.** The same path as deploys: a short-lived OIDC token for `techscout-demo-github-deploy`, trusted
  only for this repository's `demo` environment, and Systems Manager. No SSH. The runner fetches a fresh
  OIDC token every few minutes, so a read longer than the one-hour session keeps working.
- **Secrets** stay in Parameter Store (`/techscout-demo/*`). The deploy writes them to the server's root-only
  env file; a read job gets only `TECHSCOUT_CATALOG_URL`, `TECHSCOUT_ACCOUNTING_URL` and
  `TECHSCOUT_ACCOUNTING_PROJECT`, never the model key or the passcode, and its env file is deleted as soon as
  the container starts. Nothing secret goes through GitHub or the job output.
- **Same rules as on GitHub.** Every shop request goes through SafeWeb (robots.txt, pacing) and is booked in
  the shared ledger with the standard per-shop limits: queue reads in `catalogue:catch-up:<ISO week>`, nightly reads in
  the day's `catalogue` scope, discovery reads in `discovery-reads:<week>`. The job checks the evaluation lock
  first and the booking checks it again while reading.
- **Fails visibly.** A stopped server, a refused start, a job that does not finish or output that arrives
  incomplete is an error in the GitHub job (`ServerError`). The nightly catalogue run then publishes without
  the server shops, exactly as before.

### Guards

| Guard | Where |
| --- | --- |
| Beirut night only, 22:00-06:00 (UTC+2 in winter, UTC+3 in summer); a job is stopped at 06:00 | GitHub (`server_reads guard`) and the server (`server-read.sh start`, `timeout`) |
| Not while `ops/aws-demo/FROZEN` exists on main | GitHub |
| Not while the repository variable `SERVER_READS` is `off` | GitHub |
| Not while `/opt/techscout/reads-off` exists on the server | server |
| Not during an evaluation lock | GitHub, then the job, then every ledger booking |
| One job at a time (container name `techscout-read`) | server |
| At least 450 MB available before a job starts; the job is capped at 400 MB of RAM plus 400 MB of swap, 0.5 CPU, low CPU priority, 256 processes, and is the first process the kernel kills when memory runs out | server |
| Queue reads keep clear of the nightly catalogue's window (00:45-03:00 UTC) | GitHub (planner) |

**Memory, measured on the server (Mohammad, 1 Dec):** 2 GB of RAM and 2 GB of swap. The idle demo container
uses about 740 MB, leaving about 690 MB available. A read job is one Python process reading one shop at a time
(a queued shop, one candidate, or the few GitHub-blocked shops), so it is capped at 400 MB of RAM plus 400 MB
of swap, and it carries `--oom-score-adj 800` so the kernel kills it, not the TechScout page, if memory runs out. It
starts only with at least 450 MB available, which leaves the TechScout page about 50 MB of RAM headroom plus the swap;
a busy TechScout page (a search running) makes the check refuse the read. Reads run at night, when nobody is presenting.

## What runs there

### The reading queue (#575)

`.github/workflows/catalog-catchup.yml`, `python -m app.scout.catalog_catchup`. One job for every shop with
unfinished reading, trial or live. It replaced the shop trial's own reading job.

| When (UTC) | Where | Started by |
| --- | --- | --- |
| 20:05-23:05, 00:05, 03:05 daily; 50 minutes, at most up to 00:45 and 04:00. Not Monday 20:05 and 21:05 (discovery) | the TechScout page's server | the Cloudflare timer (`ops/catalog-timer`) |
| 05:30, 11:30, 17:30 daily; 110 minutes | a GitHub runner, without Shopify and `github_blocked` shops | the Cloudflare timer |
| 20:35-23:35 and 06:30, 12:30, 18:30 | the same | GitHub's schedule, the backup; skips when the queue ran within 45 minutes |

Each run:

1. **Decides trial shops that already have their read.** A trial shop's complete read published since its admission
   evidence was collected (or since the team's `retry-trial`) is accepted as its first full read. Any other earlier
   read is made again, and the trial record says why (`reread_reason`).
2. **Plans the queue:** shops whose first read is unfinished (`catalog_refresh.first_read_left`) and trial shops
   with no accepted first read. Shops that failed last time come last, the longest-ago failure first; backlogs
   over 600 pages come after smaller shops; then open passes, then the fewest unread pages. Trial shops with an open
   `shop-review` issue and shops in the variable `CATCH_UP_SKIP` are left alone.
3. **Reads one shop at a time**, each in its own server job, at the standard per-shop limits, until the slot, its
   page budget or the week's allowance runs out. A job gets the pages that fit in the time left and stops itself a
   minute before its limit, so it always reports. While another job holds the server, or too little memory is
   free, the queue asks again every minute until its slot ends. Low memory to the end of the slot is an error.
4. **Publishes each shop** as its own catalogue run (mode and trigger `catch-up`): fresh when complete, partial and
   not fresh otherwise.
5. **Checks a trial shop's complete read straight away** with the product rule. It goes live through the shop
   directory's transition function (a `catalog.shop_events` row, no pull request), or to a `shop-review` issue: below
   the rule, or three failed reads on the server. The ledger's budget, an evaluation lock, the job's own time limit
   and reads on GitHub are not failed tries. The trial state is in `catalog.shop_admissions`.

**Failures.** A shop whose job fails is recorded in its abandoned run and skipped; the rest are still read. After
three failures in a row with no progress, a `catch_up_stuck` alert on [#318](https://github.com/han33-dotcom/TechScout/issues/318) names it. Two server failures in a row, or a
refused start, stop the run with an error. When the week's allowance runs out, `catch_up_budget` names the shops
still queued. After every nightly run, `not_fresh` names every live shop that is not fresh.

**zaytoun's exit 137 (2 Dec).** It was the time limit, not memory. The job had 1,203 s but a page budget for the
whole slot (600 pages, about 1,380 s). `timeout` sent the interrupt at 03:54:14 UTC; the reading thread went on, and
the kill came 60 s later. The ledger shows 30 requests a minute from 03:34 to 03:55:12, 58 s after the interrupt.
A local read of a synthetic catalogue of the same size (22,199 rows) peaked at 114 MB, against the 400 MB limit.

**A shop with no sitemap (as_store, 2 Dec).** An unfinished first read goes on from the pages it already knows. It
is never published fresh on them, leaves the queue when they are read, and is then named by `not_fresh` until its
sitemap answers again.

Manual run: Actions → Catalogue catch-up → Run workflow. **Actions → Shop trial**, mode `plan`, prints the queue and
each trial shop's next step and reads nothing.

### Nightly catalogue (`.github/workflows/catalog.yml`)

Shops with `github_blocked` set in the [shop directory](shop-directory.md) (which also need `nightly_refresh`
off, so the GitHub side of the run skips them exactly as before) are read on the server:

1. *Start the server read of GitHub-blocked shops* starts one job for all of them, in daily mode from each
   shop's last published file, booked in the day's `catalogue` scope, and returns at once.
2. GitHub reads every other shop, unchanged.
3. *Add the server-read shops* waits up to 60 minutes, checks every returned catalogue file and report line,
   and only then replaces the shops' files and their `skipped` report lines. A bad file changes nothing.
4. Publishing, health checks and pruning are unchanged.

Both server steps are `continue-on-error`: if either fails, the run publishes exactly as it did before [#532](https://github.com/han33-dotcom/TechScout/issues/532)
(the shops' last rows carry over with their own read time). Marked today: `tech_zone`.

### Shopify shops on the server: the cheap listing

Shopify refuses `/products.json` to GitHub's runners (429, `Retry-After: 60`, [#354](https://github.com/han33-dotcom/TechScout/issues/354)), so on GitHub a Shopify
shop is read one request per product (sitemap + `/products/<handle>.js`). Every catalogue job on the server
(trial first reads, the nightly step, `catalogue` jobs) reads a Shopify shop's `/products.json` listing
instead, 250 products a request, through the same SafeWeb, robots.txt and ledger booking. If Shopify refuses
the listing's first page ("slow down", or robots.txt disallows it), that shop falls back to the per-product
reads in the same run; the report line says which (`listing: read` or `listing: refused (...)`). A job can
ask for per-product reads only (`--product-reads`, `"shopify_listing": false`).

Whether the server is throttled on `/products.json` is measured by the Shopify probe with `where: server`
(Actions → Shopify probe → Run workflow, from main, in Beirut night hours): one to four shops, pages 1-2 one
shop at a time and pages 3-5 all shops at once, 2 s apart per shop, about five booked requests per shop. The
job summary gives each page's outcome and the HTTP statuses with any `Retry-After`.

### Catalogue reads for other workflows (`catalogue-start` / `catalogue-collect`)

A generic entry point for any workflow that needs registry shops read on the server. The calling job needs `environment: demo`, `id-token: write`, the `AWS_ROLE` and
`SERVER_READS` env like `catalog.yml`, and must run from main.

```text
python -m app.scout.server_reads catalogue-start --run RUN_ID --shops ID,ID [--mode daily|catch-up]
                                 [--hours H] [--max-pages N] [--product-reads]
    -> prints the job id (exit 0), or exit 10 when the guards say not now, 2 on bad input
python -m app.scout.server_reads catalogue-collect JOB_ID --shops ID,ID --catalog DIR --report FILE
                                 [--wait-minutes N]
    -> waits, then writes DIR/<shop_id>.json and replaces those shops' lines in FILE (JSON lines, each
       tagged "read_from": "aws-demo"); exit 1 and nothing written if the job failed
```

Only enabled registry shops with a readable platform are accepted. Each shop starts from its last published
catalogue file (so daily planning and an unfinished catch-up pass carry on). `catch-up` mode books in
`catalogue:catch-up`, `daily` in the day's `catalogue` scope. A job runs at most 4 hours (`--hours`) and is
always stopped at 06:00 Beirut; the server runs one job at a time, so a second start while one runs is
refused. Publishing the files stays with the caller (`catalog_store`), as in `catalog.yml`.

### Admitting a GitHub-blocked shop

A shop with `github_blocked` set refuses GitHub, so its admission evidence must come from the server.
**Actions → Shop trial → Run workflow, mode `admit`, `shop_id`** (night only) collects the evidence on the
server, decides the contract in code on GitHub, and, if it passes, puts the shop back on trial in the
[shop directory](shop-directory.md) (platform and currency as detected), with the evidence record in
`catalog.shop_admissions`. A shop that does not pass gets a `shop-review` issue instead. The reading queue then reads it
like any other, its nightly reads through the server step. First case: Expert-Zone ([#350](https://github.com/han33-dotcom/TechScout/issues/350)).

No pull request is involved, so there is no PR-side re-read any more: `admission-server.yml`, the commit
status `shop-admission/server` and `server_reads.ci_reread` are gone. Every workflow that uses the `demo`
environment runs from main (deploys, the trial, the nightly catalogue, discovery, Shop decision), so the
environment stays limited to `main` (Settings → Environments → demo → Deployment branches and tags →
Selected → `main`).

### Discovery (`.github/workflows/shop-discovery.yml`)

The Cloudflare timer starts the weekly round on Mondays at 20:15 UTC (22:15 Beirut), so its candidate reads fall in the night.
Searches and directory pages are still read from GitHub. With `--shop-reads server`, each candidate's
admission `collect` runs as its own server job; `decide`, the shop directory writes and the `shop-review`
issues stay on GitHub. If the server is frozen, switched off or outside the night, the round still searches, but no candidate
is read: all of them wait for the next round (the summary says why). While the reading queue holds the server, a
candidate waits for it. If the server fails during a round, the
remaining candidates get an `incomplete` record and are collected again next round.

## Switching it off

| To stop | Do |
| --- | --- |
| every server read, from GitHub (phone is fine) | Settings → Secrets and variables → Actions → Variables: `SERVER_READS` = `off`. Delete it or set `on` to resume. The nightly run then publishes as before; discovery searches but reads no candidate; the reading queue skips at night. |
| everything on the TechScout page's server (also stops deploys) | add `ops/aws-demo/FROZEN` on main (see [hosted demo](hosted-demo.md#deploying-from-github)) |
| on the server itself | `sudo touch /opt/techscout/reads-off` (through Systems Manager); delete it to resume |
| a running job | `server-read.sh stop` through Systems Manager (stops and removes it), or cancel the GitHub run. A container left by a stopped, timed-out or cancelled job never blocks the next start: `start` removes it, keeping its result for `status` if the job's folder is still there |
| only the reading queue | Actions → Catalogue catch-up → ⋯ → Disable workflow |
| one shop in the queue | add its id to the repository variable `CATCH_UP_SKIP` |
| one shop's nightly server read | Shop decision workflow, `set` with `github_blocked` false |

## Checking it

- `python -m app.scout.server_reads guard` says whether server reads may run now and why not.
- Actions → Shop trial → Run workflow with `plan` lists the queue and every trial shop's next step.
- A job's last 40 log lines are printed in its GitHub step; `deploy.py status` shows the server's containers,
  memory and disk.
