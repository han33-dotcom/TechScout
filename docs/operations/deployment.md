# How TechScout was deployed

TechScout ran as a public, passcode-protected page from 30 November to 28 December 2026. **It is shut down**, and
nothing in this repository runs on a schedule or deploys by itself any more. The code and workflows below are kept to
show how it worked. The full runbooks are at the
[`v1.0-course`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/hosted-demo.md) tag.

```mermaid
flowchart LR
    buyer["Buyer's browser"] -->|HTTPS| caddy["Caddy"]
    subgraph aws["AWS server (EC2)"]
        caddy --> page["TechScout page<br/>app/web/server.py"]
        reads["Night-time shop reads<br/>server-read.sh"]
    end
    page --> model["Model<br/>(OpenRouter)"]
    page --> shops["Shops' websites"]
    page --> db[("Postgres (Neon)<br/>catalogue, shop directory,<br/>spending ledger")]
    timer["Cloudflare timer"] --> actions["GitHub Actions"]
    actions -->|"deploy after CI"| aws
    actions -->|"read shops, publish catalogue"| db
    actions -->|"start reads"| reads
    reads --> shops
```

## The page

- **Server.** One small EC2 instance in Frankfurt runs two containers: the page, and Caddy for HTTPS. One is enough,
  because the page allows one search at a time and keeps running turns in memory. It cost about USD 23 a month.
- **Secrets.** They stayed in AWS Parameter Store. The server's role could read only those, pull the image and accept
  deploy commands. There was no SSH, and no AWS key in GitHub: workflows signed in with short-lived OIDC tokens.
- **Limits.** A passcode, a spending cap per conversation and per day, and a shared ledger that refuses a paid call when
  it can't record it ([spending](spending.md)).

## Releases

`.github/workflows/demo-deploy.yml` built the image, released it and checked that the page came back:

- It ran only after CI passed on `main`, and only when the product's own files changed.
- A `FROZEN` file on `main` stopped automatic deploys, for example during grading.
- A release waited while someone was watching a search, then gave up rather than interrupt it.
- A manual run could roll back to an earlier image without rebuilding.

It can now be started only by hand. The scripts are in [`ops/aws-demo`](../../ops/aws-demo).

## The daily catalogue

- **Nightly run** ([`catalog.yml`](../../.github/workflows/catalog.yml)): read each shop's products politely, checked the
  result against the previous day and published a snapshot. A watchdog raised an alert if it was late.
- **Reading queue** ([`catalog-catchup.yml`](../../.github/workflows/catalog-catchup.yml)): finished long first reads, one
  shop at a time, and put new shops live after a clean read.
- **Shop discovery** ([`shop-discovery.yml`](../../.github/workflows/shop-discovery.yml)): looked for new shops every week
  and ran them through the [admission contract](shop-admission.md).
- **Timer** ([`ops/catalog-timer`](../../ops/catalog-timer/README.md)): a small Cloudflare Worker started these jobs on
  time, because GitHub delayed or dropped its own schedule. GitHub's schedule was the backup.
- **Server reads** ([`server_reads.py`](../../app/catalogue/server_reads.py)): some shops refuse GitHub's shared addresses, so
  those were read from the AWS server at night, under the same robots, pacing and ledger rules, with tight memory and
  CPU limits so that a read could never slow the page down.

## Running it again

The workflows read these repository variables, which are not set: `AWS_ACCOUNT_ID` and `DEMO_URL`. They also need the
secrets named in each file, the AWS resources and both databases. The commented `schedule` blocks show the original times.
