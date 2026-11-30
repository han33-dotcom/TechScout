# Catalogue timer

A Cloudflare Worker that starts the nightly catalogue run (#372). GitHub's `schedule` event is delayed or
dropped under load; `workflow_dispatch` is not. At 01:17 UTC the Worker dispatches
`.github/workflows/catalog.yml` with `mode=daily` and `trigger=timer`, then confirms through the runs API
that a run appeared, dispatching again with backoff if not. A timer run is recorded with trigger `schedule`,
so the health checks and the 04:15 UTC watchdog treat it as the automatic run.

Layers: this timer first, GitHub's cron at 01:47 UTC as a backup (it skips when today's automatic run
already exists), and the watchdog as the alarm.

- `wrangler.toml`: name, cron and repository. Deploy from this folder: `npx --yes wrangler@4.162.0 deploy`.
- `set-token.ps1`: stores the GitHub token as the Worker secret `GITHUB_TOKEN` (hidden prompt, stdin only).
  The token is fine-grained, limited to this repository with **Actions: read and write**, and expires.
  Renew it before it does and run the script again.
- Logs: `npx --yes wrangler@4.162.0 tail`, or the Worker's Observability tab in Cloudflare.
