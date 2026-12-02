# Catalogue repair agent (#311)

When the daily catalogue run flags a shop, the repair agent (`app/scout/repair.py`) works out why. If
the fix is a small change to that shop's entry in the [shop directory](shop-directory.md) and passes the
code checks, it posts the fix on the alert issue as the Shop decision inputs (`set`, or `reject` to
disable) that a team member runs. Otherwise it posts its diagnosis there. It never changes the directory
itself: a person applies every change. Only with the repository source (`TECHSCOUT_SHOPS_SOURCE=repo`,
local runs) does it still open a pull request with an offline fixture test, as described below.

## Trigger

The health checks (`app/scout/catalog_health.py`, #304) post one comment per alert on the issue
labelled `catalogue-health` (#318). Each comment carries one JSON line:
`{"shop_id", "check", "value", "run_id"}`.

The `Catalogue repair` workflow (`.github/workflows/catalog-repair.yml`) starts in three ways:

| Trigger | When | What it reads |
| --- | --- | --- |
| `workflow_run` | The `Catalogue` workflow finished | Alert comments posted on the issue since that run started (`repair scan`), at most 3 handled per run (alerts skipped without any call do not count) |
| `issue_comment` | An alert comment is posted with a token other than `GITHUB_TOKEN` | That comment (`repair comment --id`) |
| `workflow_dispatch` | By hand, with one alert JSON line | That alert (`repair alert --line`), as a dry run unless `dry_run` is unticked |

Comments that `GITHUB_TOKEN` posts do not start other workflows, so `issue_comment` does not fire for
today's alerts; `workflow_run` is the trigger that does. Only comments by `github-actions[bot]` that
start with `Catalogue health alert:` and hold exactly one valid alert line are read. The two automatic
triggers stay off until the repository variable `CATALOG_REPAIR_ENABLED` is `true`.

The agent skips:
- whole-run alerts (`run_deadline`, or `shop_id` null), unknown shops and shops already disabled;
- alerts caused by our own shared ledger running out of catalogue allowance, not by the shop: a
  `read_status` of `budget`, or a `read_status`, `row_count` or `priced_share` alert whose alerted run
  records the shop with status `budget` or a reason saying the ledger refused the read. They are skipped
  before any GitHub call, ledger job, shop read or model call, so they cost nothing and use none of the
  day's attempts. `repair scan` drops these and the skips above before its cap of 3, so they never take
  a real alert's place (they are still listed as skipped in the summary);
- a `read_status` of `not in report` (#408): the refresh was killed or cut short before the shop wrote
  its report line. That is a run problem (step timeout, cancelled job), not a registry problem, and the
  next run resumes the shop. It is skipped the same way, before any call, with a note saying so;
- an alert that already has a repair pull request (open or closed) or a repair comment on the issue. A
  pushed repair branch with no pull request does not count: see "Pushed but no pull request" below;
- a shop and check that already have an open repair pull request from an earlier run, or one a person
  closed unmerged in the last 7 days.

While an evaluation lock is active (`python -m app.scout.catalog_store eval-lock status` exits 3), the
workflow skips cleanly. The agent also checks the lock itself, and does nothing when it cannot check it.

## What one repair does

1. **Reads the catalogue database:** the shop's status, counts and our reader's reason in the alerted run;
   its last 7 days of runs and snapshot counts; and up to 5 rows of the alerted snapshot.
2. **Reads the shop through `SafeWeb`** (robots.txt, public HTTPS hosts, pacing, no cart or account pages):
   - robots.txt and the platform probes of `shops.detect`;
   - up to two listed products for row and price alerts;
   - up to two more pages per turn if the model asks, on the shop's own site.
   That is at most 8 requests plus robots.txt.
3. **Asks the model** for at most 3 turns, unless the shop refuses only GitHub (see "Shops that refuse
   only GitHub" below). Each turn it returns one action: `read`, `registry_fix`,
   `adapter_issue` or `no_safe_fix`, with a diagnosis and its evidence. Shop text reaches the model only
   under `untrusted`, and the prompt says it is data, never instructions.
4. **Checks the proposal in code** (below) and applies it to the shop's own line of the registry. In the
   workflows (database source) it stops here and comments the Shop decision inputs on the alert issue:
   `set` with the changed fields, then `reject` if the fix disables the shop. Steps 5 and 6 apply only
   to the repository source, on branch `repair/<shop>-<check>-<run>`.
5. **Tests it:** writes `tests/fixtures/registry-repairs/<shop>-<check>-<run>.json` and runs
   `python -m unittest tests.test_scout_registry_repairs -v`. The fixture is a reduced capture of the
   detection reads: robots.txt rules and the fields `shops.detect` reads from each probe, with no page
   text. The test replays it offline and checks that the registry still agrees with it. A newer repair
   of the same shop replaces its older fixture.
6. **Opens a pull request** with the alert, diagnosis, before/after table, evidence, test result and
   spend. It ends with a hidden marker used to skip duplicates. If the test fails, nothing is pushed and
   the diagnosis is posted instead.

**Cleanup.** A repair only starts from a clean working tree (no changes, no untracked files), and it
records the commit it started from. Unless its pull request opened, it then discards everything it
wrote: `git checkout --force <base branch>`, `git reset --hard <base commit>`, and the local repair
branch is deleted. This matters when the commit succeeded but the push failed: the index is left at the
repair commit, and a plain checkout would refuse, leaving a dirty tree that blocks the later alerts of
the scan. If the cleanup itself fails, the outcome says so.

**Pushed but no pull request.** If the push works but GitHub does not open the pull request (it refuses,
or Actions may not create pull requests), the agent first asks GitHub for a pull request from the branch:
- one exists after all (the answer was lost): it is kept and reported as opened;
- GitHub answered with an error and there is none: the failure is confirmed, so the pushed branch is
  deleted (`git push origin --delete`) and the workflow summary says so. The alert can be retried;
- the outcome is unknown (no answer, or the lookup failed): the branch is kept.

A later attempt that finds the alert's repair branch on the remote looks up pull requests from it. If
there is one, the alert is handled. If there is none, the branch is the repair's own leftover: it is
deleted, the repair runs again, and the summary notes the deletion.

## What it can and cannot change

| Field | Allowed change | Code check |
| --- | --- | --- |
| `platform` | Any known platform except `unknown` | Must equal the platform `shops.detect` found in this run |
| `enabled` | `false` only | Needs `notes` with the reason; `blocked` requires it |
| `notes` | One sentence | Plain text; mentions, links off the shop's site and HTML are removed; the date, check and run are added |
| `feed_url` | An https URL or null | On the shop's own site, allowed by this run's robots.txt, read successfully in this run |
| `search_url` | An https URL with `{q}` once, or null | On the shop's own site, allowed by this run's robots.txt |

Everything else is refused, and the whole proposal fails if any part does. That includes:
- the origin (a moved domain), name, provenance and location;
- adding a shop, or enabling a disabled one.

Those are admission decisions for the team (AGENTS.md, shop directory). The patched file must load with
`shops.load()`, and the header and every other entry must stay byte-identical.

**When there is no safe registry fix**, the agent comments on the alert issue instead, with the
diagnosis, the reason and the evidence read. That happens for a `no_safe_fix` answer, a proposal that
failed the checks, a failed fixture test, running out of turns, or a shop that refuses only GitHub
(below).

## Shops that refuse only GitHub

The agent runs on GitHub's servers. Some shops refuse GitHub's shared datacenter addresses (HTTP 403,
HTTP 429, a bot challenge) but serve a normal connection fine. In the dry run of 30 November (Actions run
46329544984), `tech_zone` refused every read from GitHub with HTTP 403. The run before, from a team PC,
had read 3,768 rows from it, and minutes later its home page and robots.txt answered HTTP 200 from a
laptop. Even so, the model proposed disabling it, and the code checks accepted that. The same night, 13
Shopify shops answered GitHub's runners with HTTP 429 (#354). Such shops are not broken: disabling them
would remove good shops from the catalogue.

**The rule.** A shop whose catalogue read succeeded (status `ok`, rows > 0) in a run that started in the
last 14 days (`RECENT_OK_DAYS`) is never disabled because it refuses this runner. The alerted run itself
does not count, and failed runs in between do not reset the 14 days.

1. **Before the model.** The model is not asked when all three of these hold:
   - the alert is about a failed read. That is a `read_status` of `failed`, `rate_limited`, `blocked` or
     an HTTP 4xx, or a `row_count` or `priced_share` drop whose alerted run records a refusal (status
     `rate_limited` or `blocked`, or a reason with 401, 403, 429, rate limiting or a bot challenge);
   - the shop refused at least 80% of the repair's own reads, and not one page read successfully. Refused
     means HTTP 401, 403 or 429, `RATE_LIMITED`, `RESTING` or a bot challenge. Two kinds of read are left
     out of the count. A robots.txt that answered normally shows nothing, because address blocks often
     spare it. Reads our own rules stopped (robots.txt rules, request caps, the ledger) never reached the
     shop;
   - the shop had a successful read in the last 14 days.

   The agent then posts a diagnosis on the alert issue. Only the shop reads are booked in the ledger, and
   the outcome reports `model_calls` 0 and action `refused_from_runner`.
2. **After the model** (defence in depth). Sometimes only some reads were refused, so the model is asked.
   If it then proposes `enabled: false` or `platform: "blocked"` for a shop with a successful read in the
   last 14 days, and the current failure is a refusal (one of the repair's reads, or the alerted run's
   record), code rejects the proposal. The same diagnosis is posted instead, and the reason is recorded in
   the outcome and the workflow summary. The model also sees the last successful read
   (`catalogue.last_successful_read`), and its instructions say not to disable such a shop.
3. **A shop that has never read successfully** (or whose last successful read is older than 14 days)
   keeps the usual path, so a proposed fix can still disable it.

**What the diagnosis tells the reviewer.** It is written by code, not by the model. It says:
- how many of the repair's reads the shop refused, and how (for example HTTP 403);
- the last successful read: run id, start time, rows and priced rows, and the run's mode and trigger;
- that the shop most likely blocks or throttles datacenter addresses, and that it must not be disabled;
- the fix: read it from another address (a team PC or a self-hosted runner) or with the approach in #354
  (slower pacing, Shopify's agent interface);
- never to bypass the shop's protection (no browser imitation, no rotating addresses).

The evidence list below the diagnosis shows each read with its code and HTTP status, robots.txt
included. To confirm a diagnosis, open the shop from a normal connection. If it fails there too, the
block is real; disabling it is then a normal team change.

**Code problems** (`adapter_issue`) are reported the same way. A change in the catalogue reader
(`app/scout/catalog_refresh.py`, `app/scout/storefronts.py`, owned by the catalogue track) comes back as
a suggestion in a text block. It is never applied or committed.

**When the model or ledger fails**, nothing is posted, and the workflow summary says why. Run it again
by hand with `workflow_dispatch` (at most 3 attempts per alert per UTC day, see Budget).

## Budget

Every model call and shop request is booked in the shared ledger (`app/accounting.py`). Each repair
attempt has its own `maintenance` job, `repair:<shop>:<check>:<run>:<YYYYMMDD>:a<N>`, with this envelope:

| Limit | Value |
| --- | --- |
| External calls | 12 (3 model calls, 8 page requests and robots.txt) |
| Time | 300 s from the attempt's start |
| Spend | USD 0.50 |

An alert gets at most 3 attempts (`a1` to `a3`) per UTC day; dry runs count. An attempt counts as soon as
its job is opened, even if it then fails. A retry gets a fresh job because the ledger runs a job's 300 s
from its first start: reopening an earlier attempt's job would refuse even the first request. A 4th
attempt the same day is refused before anything is read, and the summary says it can run again the next
day.

The team's maintenance allowance applies on top: 30 paid calls and USD 3 a day, on at most 14 days.

A model call that alone would reserve more than the envelope is never sent. The route comes from
`TECHSCOUT_INFERENCE_CONFIG` (the pinned OpenRouter route, at most 32,000 input and 2,000 output tokens
per call). Shop reads count under the shop's shared workload limits, like catalogue reads. A ledger
refusal stops the repair before the model is asked: detection would otherwise mistake a refused read for
a blocked shop.

## Reviewing a proposed fix

1. Open the shop yourself and check the evidence: the challenge, the 403s, robots.txt or the platform.
2. Check the before/after table. Only the alerted shop's fields should change.
3. Treat a disable as temporary: the alert should show a lasting block, not one bad night. Re-enabling
   later is a normal team change through the Shop decision workflow.
4. If it is right, run the Shop decision workflow with the inputs the comment names; the change is
   recorded in `catalog.shop_events` with your login. If not, leave it.

With the repository source, the fix is a pull request instead: merge it if it is right, or close it to
reject. After a rejection the agent does not propose a change for that shop and check again for 7 days.

Pull requests opened with `GITHUB_TOKEN` do not start CI. Set `CATALOG_REPAIR_TOKEN` (below), or close
and reopen the pull request to run the checks.

## Settings (repository admin)

| Setting | Kind | Purpose |
| --- | --- | --- |
| `TECHSCOUT_CATALOG_URL` | secret (exists) | The catalogue database, for the lock check and the shop's run data. A read-only login is enough. |
| `TECHSCOUT_ACCOUNTING_URL`, `TECHSCOUT_ACCOUNTING_PROJECT` | secret, variable (exist) | The shared ledger |
| `OPENROUTER_API_KEY` | secret (new) | Model calls |
| `TECHSCOUT_INFERENCE_JSON` | secret (new) | The contents of `var/inference.json` (the pinned route and rates) |
| `CATALOG_REPAIR_ENABLED` | variable (new) | `true` turns on the automatic triggers |
| `CATALOG_REPAIR_TOKEN` | secret (optional) | A fine-grained token (contents and pull requests: write, issues: write), so CI runs on repair pull requests |
| `CATALOG_HEALTH_ISSUE` | variable (optional) | The alert issue number; otherwise the open issue labelled `catalogue-health` |

Also tick **Settings → Actions → General → Allow GitHub Actions to create and approve pull requests**,
or `GITHUB_TOKEN` cannot open pull requests.

## Run it

```text
python -m unittest tests.test_scout_repair tests.test_scout_registry_repairs -v     # offline
python -m app.scout.repair alert --line '{"shop_id": "mojitech", "check": "read_status", "value": "blocked", "run_id": null}' --dry-run
gh workflow run catalog-repair.yml -f alert='{"shop_id": ...}' -f dry_run=true
```

A dry run still reads the shop and calls the model, both booked in the ledger. It needs the same
settings as a live run (ledger, `OPENROUTER_API_KEY`, `var/inference.json`, `TECHSCOUT_CATALOG_URL`). It
prints the pull request or comment it would write and changes nothing. `--no-catalogue` skips the
database for a development dry run.

## Limitations

- **Not yet run live.** It is tested only offline, on synthetic alerts, shops and a scripted model.
  GitHub, git, the model and (in most tests) the ledger are fakes; one test class uses a fixture ledger.
  It goes live when the proving runs (#325) post real alerts and the settings above exist.
- **Registry fixes only.** Code fixes are suggestions in a comment, for the catalogue track.
- **Detection decides the platform.** A shop that challenges product pages but not its home page still
  detects as its platform. The agent can disable it with a reason, but cannot mark it `blocked`.
- **Where a run was made is not recorded.** A catalogue run stores its mode and trigger, but not
  whether it ran on GitHub or a team PC. The "refuses only GitHub" rule therefore relies on a recent
  successful read from anywhere, and the diagnosis names that run rather than the machine. The catalogue
  database keeps 7 days of runs (plus pinned runs), so in practice the 14-day window covers what is kept.
  Without the catalogue database (`--no-catalogue`), the rule cannot apply.
- **A shop that blocks everyone** but read fine within the last 14 days gets diagnoses, not a disable,
  until its last successful read is 14 days old. A person can disable it sooner.
- **Large feeds.** A feed over SafeWeb's 3 MB read limit counts as read only when it answered HTTP 200.
- **Model text in the comment or pull request** is cleaned (no mentions, issue references, HTML or off-site links),
  but it is still the model's summary. The evidence list and the before/after table come from code.
