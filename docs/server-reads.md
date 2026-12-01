# Server reads: shop pages read on the demo server, scheduled from GitHub

[#532](https://github.com/han33-dotcom/TechScout/issues/532). Shopify rate-limits GitHub's shared runner
addresses ([#354](https://github.com/han33-dotcom/TechScout/issues/354)), and some shops refuse them outright
(Tech Zone, [#363](https://github.com/han33-dotcom/TechScout/issues/363); Expert-Zone,
[#466](https://github.com/han33-dotcom/TechScout/issues/466)). The [hosted demo](hosted-demo.md) server (EC2 in
Frankfurt, one fixed address) reads them without blocks. So those reads run there, and nothing in the running
project depends on a laptop.

| Runs on the demo server | Stays on GitHub |
| --- | --- |
| trial first reads and spot-checks | the schedules, logs and job summaries |
| the nightly read of shops marked `"github_blocked": true` | the nightly read of every other shop, publishing, health checks |
| discovery's admission reads of candidate shops | searches, directory pages, PRs, `shop-review` issues, CI and the admission check |
| the catalogue catch-up (#538): first reads and unfinished passes, one shop per job | planning the queue, publishing each shop read, the `catch_up_budget` alert |
| admission evidence and CI's live re-read of a GitHub-blocked shop | the contract's decision, the PR and the check itself |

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
GitHub job: checks the output, publishes, commits, opens the PR or issue
```

- **Access.** The same path as deploys: a short-lived OIDC token for `techscout-demo-github-deploy`, trusted
  only for this repository's `demo` environment, and Systems Manager. No SSH. The runner fetches a fresh
  OIDC token every few minutes, so a read longer than the one-hour session keeps working.
- **Secrets** stay in Parameter Store (`/techscout-demo/*`). The deploy writes them to the server's root-only
  env file; a read job gets only `TECHSCOUT_CATALOG_URL`, `TECHSCOUT_ACCOUNTING_URL` and
  `TECHSCOUT_ACCOUNTING_PROJECT`, never the model key or the passcode, and its env file is deleted as soon as
  the container starts. Nothing secret goes through GitHub or the job output.
- **Same rules as on GitHub.** Every shop request goes through SafeWeb (robots.txt, pacing) and is booked in
  the shared ledger with the standard per-shop limits: trial reads in `catalogue:catch-up`, nightly reads in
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
| Trial reads keep clear of the nightly catalogue's window (00:45-03:00 UTC) | GitHub (planner) |

**Memory, measured on the server (Mohammad, 1 Dec):** 2 GB of RAM and 2 GB of swap. The idle demo container
uses about 740 MB, leaving about 690 MB available. A read job is one Python process reading one shop at a time
(a trial step, one candidate, or the few GitHub-blocked shops), so it is capped at 400 MB of RAM plus 400 MB
of swap, and it carries `--oom-score-adj 800` so the kernel kills it, not the demo, if memory runs out. It
starts only with at least 450 MB available, which leaves the demo about 50 MB of RAM headroom plus the swap;
a busy demo (a search running) makes the check refuse the read. Reads run at night, when nobody is presenting.

## What runs there

### Shop trial (`.github/workflows/shop-trial.yml`)

Hourly in the Beirut night (20:20-23:20 and 03:20 UTC). Each run takes **one step for one shop**, chosen
from the shop's evidence record the way CI re-derives it, finishing shops before starting new ones:

1. **Off-trial PR** when the first read passes and a spot-check at least 3 hours later passes (15+ pages
   read, 90% matching). The PR sets `"trial": false` and carries `trial.first_read` and
   `trial.spot_check` in the record, which the required `shop-admission` check re-derives. A PR opened by the
   workflow token does not start CI by itself, so the workflow starts CI on the branch
   (`workflow_dispatch`; `ci.yml` accepts it and compares the branch with `origin/main`). The author merges.
2. **`shop-review` issue** when the trial genuinely failed (a finished first read below the product rule, or
   a spot-check that read 15+ pages and matched less than 90%), or after 3 tries that could not finish
   (rate limits, time-outs). Reads stopped by the ledger budget or an evaluation lock are not counted as tries.
3. **Spot-check**: 20 random catalogue pages read live, at least 3 hours after the first read; retried an
   hour after a try that could not read enough pages.
4. **First full read** in the catch-up scope, published as its own catalogue run (a failed read is not
   published), then recorded with `first-read`; retried an hour after a read that did not finish.

The state between runs is the branch `shop-trial/<shop_id>`, which holds the shop's record with its `trial`
section (`first_read`, `spot_check`, `tries`, `review_issue`). A shop is left alone while an open `shop-review`
issue names it, while its off-trial PR is open (or was closed for the branch's current commit), or once the
workflow has sent it to the team. Shops in the repository variable `SHOP_TRIAL_SKIP` (comma-separated ids)
are left alone too, e.g. while someone trials them by hand.

Manual run: Actions → Shop trial → Run workflow. `plan` prints every trial shop's state and the step a live
run would take (no read, no write, any time of day); `live` takes that step (night hours only). `shop_id`
limits it to one shop.

### Nightly catalogue (`.github/workflows/catalog.yml`)

Shops with `"github_blocked": true` in `config/scout-shops.json` (which also need `"nightly_refresh": false`,
so the GitHub side of the run skips them exactly as before) are read on the server:

1. *Start the server read of GitHub-blocked shops* starts one job for all of them, in daily mode from each
   shop's last published file, booked in the day's `catalogue` scope, and returns at once.
2. GitHub reads every other shop, unchanged.
3. *Add the server-read shops* waits up to 60 minutes, checks every returned catalogue file and report line,
   and only then replaces the shops' files and their `skipped` report lines. A bad file changes nothing.
4. Publishing, health checks and pruning are unchanged.

Both server steps are `continue-on-error`: if either fails, the run publishes exactly as it did before #532
(the shops' last rows carry over with their own read time). Marked today: `tech_zone`.

### Shopify shops on the server: the cheap listing

Shopify refuses `/products.json` to GitHub's runners (429, `Retry-After: 60`, #354), so on GitHub a Shopify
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

A generic entry point for any workflow that needs registry shops read on the server, such as the automatic
catch-up (#538). The calling job needs `environment: demo`, `id-token: write`, the `AWS_ROLE` and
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

### Admitting a GitHub-blocked shop (CI's live re-read)

The required `shop-admission` check re-reads every quoted page and five sampled products of an added shop,
live. A shop marked `"github_blocked": true` refuses GitHub, so for an added or re-enabled shop with that
mark the **same re-read** (`admission.reverify`, the same pages, the same seeded product sample) runs on the
demo server instead. The AWS token never reaches PR code:

1. The PR's `shop-admission` job (no environment, no token) dispatches `admission-server.yml` **on main**
   with the PR's head commit, then waits up to 40 minutes for the commit status `shop-admission/server`.
2. `admission-server.yml` runs main's code in the `demo` environment. It reads the PR's registry and evidence
   record as data (`git show`), runs the re-read on the server (`server_reads.ci_reread`), and posts the
   status: pending, then success or failure with the first problem.
3. The PR check accepts only a status whose run is `admission-server.yml`, on `main`, started by dispatch,
   and newer than its own dispatch.

So the `demo` environment can be limited to `main` (Settings → Environments → demo → Deployment branches and
tags → Selected → `main`). Every workflow that uses it runs from main: deploys, the trial, the nightly
catalogue, discovery and this re-read.

The contract is not weakened:

- the check still fails on any quote or product that is gone, and on every way the re-read cannot run
  (server down, frozen or switched off, an evaluation lock, outside the night, no status in time);
- the server reads only pages on the shop's own site; any other quoted page or product is a problem, not read;
- outside Beirut night hours the status fails with "re-run this check in Beirut night hours": re-run the
  PR's CI then (Actions → the PR's CI run → Re-run jobs);
- every PR without such a shop runs the check exactly as before, on GitHub.

The evidence itself must also come from the server. **Actions → Shop trial → Run workflow, mode `admit`,
`shop_id`** (night only) collects the shop's admission evidence on the server, decides it on GitHub, and opens
a PR from `shop-admit/<shop_id>` that re-enables the shop on trial (platform and currency as detected), with CI
started on it; a shop that does not pass gets a `shop-review` issue instead. After merge the trial runs
like any other, its nightly reads through the server step. First case: Expert-Zone (#350), marked
`github_blocked` and still disabled until its `admit` PR merges.

### Discovery (`.github/workflows/shop-discovery.yml`)

The weekly round now starts on Mondays at 20:15 UTC (22:15 Beirut), so its candidate reads fall in the night.
Searches and directory pages are still read from GitHub. With `--shop-reads server`, each candidate's
admission `collect` runs as its own server job; `decide`, the on-trial PR and the `shop-review` issues stay on
GitHub. If the server is frozen, switched off or outside the night, the round still searches, but no candidate
is read: all of them wait for the next round (the summary says why). If the server fails during a round, the
remaining candidates get an `incomplete` record and are collected again next round.

## Switching it off

| To stop | Do |
| --- | --- |
| every server read, from GitHub (phone is fine) | Settings → Secrets and variables → Actions → Variables: `SERVER_READS` = `off`. Delete it or set `on` to resume. The nightly run then publishes as before; discovery searches but reads no candidate; the trial workflow skips. |
| everything on the demo server (also stops deploys) | add `ops/aws-demo/FROZEN` on main (see [hosted demo](hosted-demo.md#deploying-from-github)) |
| on the server itself | `sudo touch /opt/techscout/reads-off` (through Systems Manager); delete it to resume |
| a running job | `server-read.sh stop` through Systems Manager (stops and removes it), or cancel the GitHub run. A container left by a stopped, timed-out or cancelled job never blocks the next start: `start` removes it, keeping its result for `status` if the job's folder is still there |
| only the trial workflow | Actions → Shop trial → ⋯ → Disable workflow |
| one shop's trial | add its id to `SHOP_TRIAL_SKIP` |
| one shop's nightly server read | remove `"github_blocked": true` from its directory entry |

## Checking it

- `python -m app.scout.server_reads guard` says whether server reads may run now and why not.
- Actions → Shop trial → Run workflow with `plan` lists every trial shop's next step.
- A job's last 40 log lines are printed in its GitHub step; `deploy.py status` shows the server's containers,
  memory and disk.

### Catalogue catch-up (`.github/workflows/catalog-catchup.yml`, #538)

Night slots at :45 (20:45-23:45 and 03:45 UTC), 25 minutes each, so the shop trial's :20 step finds the server
free; the planner also keeps clear of the nightly catalogue's window (00:45-03:00 UTC). GitHub plans the queue
from the latest published files (`python -m app.scout.catalog_catchup plan`): every enabled shop whose first
read is unfinished, open passes first. Each shop is then read by its own `catalogue` job
(`catalogue_spec(..., mode='catch-up', first_read=True)`): only pages never read, Shopify's `/products.json`
listing when Shopify serves it, booked in the weekly `catalogue:catch-up:<ISO week>` allowance. GitHub publishes
each shop read as its own catalogue run (mode and trigger `catch-up`): fresh when the pass is complete, partial
and not fresh otherwise. A run whose server job fails is abandoned. When the week's allowance runs out with
shops still queued, a `catch_up_budget` alert goes to the catalogue-health issue. A manual run with
`where: github` reads on the runner instead (`catalog_catchup run`).
