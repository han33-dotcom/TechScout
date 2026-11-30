# Hosted demo

The scout demo page (`app/scout/server.py`, [API](scout-demo-api.md)) runs on Fly.io, so the course demo
([#396](https://github.com/han33-dotcom/TechScout/issues/396)) works without anyone's laptop. This is the
first stage of the cloud deploy ([#331](https://github.com/han33-dotcom/TechScout/issues/331)). The API,
run worker and React UI follow once the scout screens ([#315](https://github.com/han33-dotcom/TechScout/issues/315))
and the design choice ([#308](https://github.com/han33-dotcom/TechScout/issues/308)) are merged.

## Host choice

| Host | Cheapest plan that fits | Limits that matter here |
| --- | --- | --- |
| **Fly.io (chosen)** | One always-on shared-cpu-1x machine, 1 GB, Frankfurt: billed per second, roughly USD 6 a month (512 MB is listed at USD 3.69) | No free allowance for new organisations and no spending cap by default, so set a billing alert. |
| Render | Starter, USD 7 a month, 512 MB, 0.5 CPU | The free plan sleeps after 15 minutes idle and takes about a minute to wake, which a grader would see. The next size up with more memory costs much more. |
| Railway | Hobby, USD 5 a month minimum plus usage | The free plan has USD 1 of usage a month and sleeps when idle. |

Fly.io was chosen because it has an always-on machine with 1 GB for about the price of Render's 512 MB
plan, a Frankfurt region close to Lebanon, and a secret store. Prices were checked on 30 November 2026;
confirm them in the Fly dashboard before relying on them.

The page keeps runs in memory and allows one search at a time, so it must run on **exactly one machine**.
`fly.toml` keeps that machine always on (no cold start), and every deploy uses `--ha=false`.

## What the hosted server does differently

The same code runs locally and hosted. Hosted settings come from the environment (`settings()` in
`app/scout/server.py`):

- It listens on `0.0.0.0:8080` and accepts the public host in `TECHSCOUT_DEMO_ORIGIN` as well as loopback.
- Every request needs the shared passcode as the HTTP Basic password; the browser asks once. Off loopback
  the server refuses to start without a passcode of at least 12 characters and a public origin.
- With `TECHSCOUT_CATALOG_URL` set, it fetches the latest catalogue snapshot at start-up and checks it
  again before each search (kept when fresh, fetched when over a day old or past the 36-hour limit). A
  failed fetch is reported and the search asks shops live, as it does on a laptop.
- `TECHSCOUT_INFERENCE_JSON` is written to `var/inference.runtime.json` and used as the inference settings.
- Saved runs are kept on the machine's disk, which is replaced on every deploy.

## Secrets

Set with `fly secrets set` (they are encrypted by Fly and never stored in the repository). Each one is
separate from the team's own logins, so the demo can be shut off without touching anyone else's work.

| Secret | What it is | Who provides it |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | A separate OpenRouter key for the hosted demo, with a credit limit set on the key | Hasan |
| `TECHSCOUT_INFERENCE_JSON` | The contents of `var/inference.json` (the pinned model route and rates) | Hasan |
| `TECHSCOUT_ACCOUNTING_URL`, `TECHSCOUT_ACCOUNTING_PROJECT` | A dedicated, restricted ledger login for the demo, so each search is reserved and settled like any other | Hasan |
| `TECHSCOUT_CATALOG_URL` | The read-only catalogue login | Hasan |
| `TECHSCOUT_DEMO_PASSCODE` | The passcode graders type; at least 12 characters | Mohammad; shared with graders in `docs/demo.md` only when the team agrees |

Spending is capped twice: by the OpenRouter key's credit limit, and by the ledger, which refuses any model
call past its budget (fail-closed: the page shows "The search could not run").

## First deploy

From the repository root on `main` (PowerShell):

1. Install the Fly CLI and sign in: `iwr https://fly.io/install.ps1 -useb | iex`, then `fly auth login`.
2. Create the app without deploying: `fly apps create techscout-demo` (if the name is taken, pick another
   and change `app` and `TECHSCOUT_DEMO_ORIGIN` in `fly.toml`).
3. Set the secrets. Paste values at the prompt rather than typing them into a command that is saved in
   the shell history; for example `fly secrets import` reads `NAME=value` lines from standard input.
4. Deploy one machine: `fly deploy --ha=false`. The image is built by Fly's remote builder, so Docker is
   not needed on the laptop.
5. Check it: `fly status` shows one `demo` machine started; open `https://techscout-demo.fly.dev`, enter
   the passcode, and run one development request. `fly logs` shows start-up errors.

## Checks before the demo

- [ ] The page loads over HTTPS and asks for the passcode; a wrong passcode is refused.
- [ ] One development request finishes with offer cards, on desktop and on an iPhone.
- [ ] The run record shows the catalogue was fetched (not "Searched live" for every shop).
- [ ] About 20 product pages read from the hosted machine without blocks (shops might refuse data-centre
      addresses; the nightly catalogue already reads about 98% of shops from GitHub's servers).
- [ ] A billing alert is set in the Fly dashboard and a credit limit on the OpenRouter key.

## Routine operations

| Task | Command |
| --- | --- |
| Deploy a new version of `main` | `fly deploy --ha=false` |
| See what is running | `fly status`, `fly logs` |
| Rotate a secret | `fly secrets set NAME=...` (restarts the machine with the new value) |
| Roll back | `fly releases` to find the last good version, then `fly deploy --ha=false --image <its image>` |
| Stop spending at once | `fly scale count 0` (the page goes offline); `fly scale count 1` brings it back |
| Remove the demo | `fly apps destroy techscout-demo` |

## Next stage

When #315 and #308 are merged, the same Fly app (or a second one) runs the API, the run worker and the
React UI from the same image, with its own Postgres database, and the demo page is retired. That stage
is tracked on #331.
