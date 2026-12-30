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

## Files

- `wrangler.toml`: name, crons and repository. `src/index.js`: which workflow each cron starts.
- The GitHub token was a Worker secret, `GITHUB_TOKEN`: fine-grained, limited to this repository with **Actions: read and
  write**, and expiring.
- Tests: `node --test` in this folder (offline).
