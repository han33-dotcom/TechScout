# Catalogue timer

> **Shut down.** The Worker and its GitHub token were deleted on 28 Dec 2026, and the workflows it started run only by
> hand ([how TechScout was deployed](../../docs/operations/deployment.md)). The rest of this page describes how it worked.

A Cloudflare Worker that started the catalogue's three automatic jobs. GitHub's `schedule` event is delayed or
dropped under load (#325); `workflow_dispatch` is not.

| UTC | Starts | Backup on GitHub's own schedule |
| --- | --- | --- |
| 01:17 daily | the nightly run (`catalog.yml`, #372) | 01:47, skips when today's run succeeded |
| 00:05, 03:05, 20:05-23:05 daily (not Monday 20:05 and 21:05: discovery has the server) | the reading queue on the demo server (`catalog-catchup.yml`, #575) | 20:35-23:35, skips when the queue just ran |
| 05:30, 11:30, 17:30 daily | the reading queue on a GitHub runner | 06:30, 12:30, 18:30, same rule |
| Monday 20:15 | weekly shop discovery, live (`shop-discovery.yml`) | Monday 21:45, skips when the round succeeded |

Each start is confirmed through the runs API and dispatched again with backoff if no run appears. A timer
nightly run is recorded with trigger `schedule`, so the health checks and the 04:15 UTC watchdog treat it as the
automatic run.

**Why not GitHub's schedule (checked on 2 Dec 2026).** Nothing in the setup is wrong: the workflows are active, valid
and on the default branch. GitHub drops and delays the events. `catalog.yml` has the same kind of schedule (two
events a day) and got three events from 30 Nov to 2 Dec, each many hours late; Shop trial, Catalogue catch-up and Shop
discovery got none.

## Deploying (Windows)

Merge the code to `main` first, so every workflow already has its `trigger` input: the Worker's dispatch is refused
(HTTP 422) on a workflow without it.

1. Open PowerShell. In a folder of your choice, get a fresh copy of `main` (this leaves your working copies alone):

   ```powershell
   git clone --depth 1 https://github.com/han33-dotcom/TechScout.git "$HOME\techscout-timer-deploy"
   ```

2. Go to the timer's folder:

   ```powershell
   Set-Location "$HOME\techscout-timer-deploy\ops\catalog-timer"
   ```

3. Check which Cloudflare account is signed in:

   ```powershell
   npx --yes wrangler@4.162.0 whoami
   ```

   If it says you are not logged in, run this and click **Allow** in the browser page it opens:

   ```powershell
   npx --yes wrangler@4.162.0 login
   ```

4. Deploy. The output must list `techscout-catalog-timer` and the four schedules:

   ```powershell
   npx --yes wrangler@4.162.0 deploy
   ```

   The stored `GITHUB_TOKEN` secret is kept; no token is needed. Check it is there (names only):

   ```powershell
   npx --yes wrangler@4.162.0 secret list
   ```

   If it is missing or expired: `powershell -ExecutionPolicy Bypass -File set-token.ps1`.

5. In the [Cloudflare dashboard](https://dash.cloudflare.com): **Workers & Pages** → **techscout-catalog-timer** →
   **Settings** → **Trigger Events**. It must show four cron triggers. The free plan allows five per account.

6. After the next slot (for example 22:05 Beirut), check **Actions → Catalogue catch-up** on GitHub: a run named
   `Catalogue catch-up (timer, server)`. The Worker's own log is in its **Observability** tab
   (`reading queue (server): run confirmed: ...`).

To undo: under **Settings** → **Trigger Events**, delete the three new cron triggers first. A rollback of the code
(**Deployments** → the previous version → **Rollback**) keeps the triggers, and the old code starts the nightly run on
every one of them.

- `wrangler.toml`: name, crons and repository. `src/index.js`: which workflow each cron starts.
- `set-token.ps1`: stores the GitHub token as the Worker secret `GITHUB_TOKEN` (hidden prompt, stdin only).
  The token is fine-grained, limited to this repository with **Actions: read and write**, and expires.
  Renew it before it does and run the script again.
- Tests: `node --test` in this folder (offline).
