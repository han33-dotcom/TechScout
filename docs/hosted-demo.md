# Hosted demo

The TechScout page (`app/scout/server.py`, [API](scout-demo-api.md)) runs on an AWS server in Frankfurt,
so the course demo ([#396](https://github.com/han33-dotcom/TechScout/issues/396)) works without anyone's
laptop. This page is the product (team decision, 1 Dec 2026; cloud deploy [#331](https://github.com/han33-dotcom/TechScout/issues/331)).
The buyer API and run worker belong to the retired flow and are not deployed.

Address: **https://18-199-4-148.sslip.io** (passcode protected).

## Host choice

Paid from Mohammad's AWS Free-plan credit (USD 92.48 on 30 November 2026, valid until 23 February 2027).
AWS can't charge past the credit on the Free plan; when it runs out or expires, the account stops
unless it is upgraded.

| Part | What | Cost from the credit |
| --- | --- | --- |
| Server | EC2 `t3.small` (2 vCPU burstable, 2 GB), Amazon Linux 2023, `eu-central-1`; `t3.medium` (4 GB) for the 5 Dec grading session, see [resizing](#resizing-the-server) | about USD 17.50 a month; `t3.medium` about USD 35 (USD 0.58 a day more) |
| Address | Elastic IP `18.199.4.148` | about USD 3.60 a month |
| Disk | 20 GB gp3, encrypted, kept if the server is deleted | about USD 1.60 a month |
| HTTPS | Caddy with an automatic Let's Encrypt certificate for `18-199-4-148.sslip.io` | free |
| Secrets | Systems Manager Parameter Store, `SecureString`, under `/techscout-demo/` | free (standard tier) |
| Image | ECR repository `techscout-demo` | a few cents |

About USD 23 a month, about USD 63 until the credit expires. Other options considered: Fly.io (about
USD 6 a month, no free allowance, card needed), Render (Starter USD 7, the free plan sleeps), Lightsail
containers and App Runner (not available on this AWS account).

Model calls are paid separately by the TechScout page's spend-capped OpenRouter key, and every call is reserved in
the shared ledger, which refuses calls past its budget. Measured in the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)): Scout Loop (design A) about
USD 0.09 a search, Scout Orchestrator (design C) about USD 0.05.

## How it is put together

```
browser --HTTPS--> Caddy (ports 80, 443) --> demo container (python -m app.scout.server, port 8080)
                                                  |-- /srv/techscout/var  <- server disk /srv/techscout-data
                                                  |-- secrets from /opt/techscout/demo.env (root only)
```

- The server's IAM role `techscout-demo-ec2` can only read `/techscout-demo/*` parameters, pull the
  `techscout-demo` image and accept Systems Manager commands. There is no SSH key and port 22 is closed.
  Deploys run through Systems Manager.
- The security group `techscout-demo-web` opens 443 (HTTPS) and 80 (certificate and redirect only).
- The page needs a passcode of at least 12 characters. A browser gets a login page and keeps a signed
  cookie for 7 days (`app/scout/login.py`); scripts send it as the HTTP Basic password. A new passcode
  signs everyone out. Off loopback the server refuses to start without it and without its public origin.
- With `TECHSCOUT_CATALOG_URL` set, the latest catalogue snapshot is fetched at start-up and checked
  before each search. It is cached on the disk, so a restart doesn't fetch it again.
- Run records stay on the disk (`/srv/techscout-data/scout-runs/`), so "Replay a saved run" works and the
  grader's searches are kept. The disk is in one data centre: copy records that matter into the repo or
  take an EBS snapshot.
- The page keeps runs in memory and allows one search at a time, so there is exactly one server. With the
  conversation switched on, conversations are saved on the disk, but running turns, their events and the lanes live
  in memory, which is another reason for one server.

## Deploying

From the repository root, with the AWS CLI signed in (`aws login --profile monaqasa`) and Docker running.
Use the virtual-environment Python.

1. **Secrets** (first time, and whenever one changes). Write a file **outside the repository**, for example
   `C:\Users\<you>\techscout-demo.secrets`, with one `NAME=value` per line:
   `OPENROUTER_API_KEY`, `TECHSCOUT_DEMO_PASSCODE`, `TECHSCOUT_ACCOUNTING_URL`,
   `TECHSCOUT_ACCOUNTING_PROJECT`, `TECHSCOUT_CATALOG_URL` and `TECHSCOUT_INFERENCE_JSON`, and for the
   [team console](admin-console.md) `TECHSCOUT_ADMIN_LOGINS`, `TECHSCOUT_GITHUB_APP_CLIENT_ID` and
   `TECHSCOUT_GITHUB_APP_CLIENT_SECRET` (all three or none). A value written as
   `@inference.json` is read from that file next to it. The demo's `inference.json` uses the graded
   route from `acceptance/scout/eval-289/run-lock.json` (`openai/gpt-6.2-sol`, effort `medium`); because
   effort is set, `route.supported_parameters` must include `reasoning`, or every model call returns
   `unsupported_parameters` without being sent. Then
   `python ops/aws-demo/deploy.py --profile monaqasa secrets C:\Users\<you>\techscout-demo.secrets`.
   Values are never printed.
2. **Image**: `python ops/aws-demo/deploy.py --profile monaqasa push` builds the Dockerfile and pushes it
   tagged with the commit and `latest`.
3. **Release**: `python ops/aws-demo/deploy.py --profile monaqasa release` sends
   `ops/aws-demo/server-deploy.sh` to the server, which reads the secrets, pulls the image and restarts
   Caddy and the demo container.
4. **Check**: `python ops/aws-demo/deploy.py --profile monaqasa status` shows the containers, recent log
   lines, memory and disk.

## Live check, 1 December 2026

Run from outside against https://18-199-4-148.sslip.io on commit `f03f758`:

| Check | Result |
| --- | --- |
| HTTPS | Let's Encrypt certificate, valid until 28 Feb 2027; `http://` redirects to `https://` |
| Passcode | none or wrong: 401; right: 200 |
| Cross-site POST | 403 |
| Without the ledger login | "The search could not run (BudgetDenied)"; nothing sent |
| Scout Loop, "Sony WH-CH520 headphones under $50" | 3 exact, in-stock offers (USD 31, 39, 42), 17 s, 2 model calls, 15 shop requests, USD 0.0375 |
| Scout Orchestrator, "A 27 inch monitor for office work, up to $200" | 12 offers, 29 s, 22 shop requests, USD 0.0519 |
| Catalogue | fetched from the store at start-up (latest run, not pinned) |
| Shops from the AWS address | 37 requests to 12 shops, none blocked, failed or slow |

## Deploying from GitHub

`.github/workflows/demo-deploy.yml` ("Deploy demo") deploys `main` to the server. The rules:

1. **Automatic after CI.** When CI passes on a push to `main` that changes `app/`, `config/`,
   `requirements.txt`, `Dockerfile` or `ops/aws-demo/`, the image is built, pushed and released, and the
   workflow checks that the page is back (HTTPS, asking for the passcode). Docs-only and evaluation-only
   changes don't deploy. A failed CI run never deploys.
2. **Freeze.** A file `ops/aws-demo/FROZEN` on `main` (one line saying why and until when) stops automatic
   deploys. Freeze before the 5 December presentation and grading session, during an evaluation lock,
   and whenever the hosted TechScout page must not change; delete the file to unfreeze.
3. **Manual run.** Actions → Deploy demo → Run workflow deploys `main` now, even when frozen. To roll
   back, enter an earlier `image_tag` (the short commit id of a good deploy); the image is not rebuilt.
4. **Access.** GitHub signs in to AWS with a short-lived OIDC token. The role
   `techscout-demo-github-deploy` trusts only this repository's `demo` environment and can only push the
   demo image and run the deploy script on the TechScout page's server. No AWS keys are stored in GitHub.
5. **Secrets** are not touched by deploys. They stay in Parameter Store and change only through
   `deploy.py secrets` (Mohammad) or Hassan's write-only user (the two database URLs).
6. **One deploy at a time.** Deploys queue; a running deploy is never cancelled. A deploy restarts the
   container, which ends any search in progress, so don't merge TechScout page changes while someone is presenting.

## Conversation search: switch and roll back

Conversation search ([#579](https://github.com/han33-dotcom/TechScout/issues/579)) is **on** on the hosted TechScout page
since 3 Dec 2026 (PR [#648](https://github.com/han33-dotcom/TechScout/pull/648)). `TECHSCOUT_CONVERSATION=on` in the container's environment switches it on: the page becomes the chat and the
conversation API is mounted ([API](scout-demo-api.md#conversation-api-behind-techscout_conversation)). Anything else
keeps the single-search page.

**Switching on** (done 3 Dec; kept as the record) was [#593](https://github.com/han33-dotcom/TechScout/issues/593) task 6.4, draft PR
[#648](https://github.com/han33-dotcom/TechScout/pull/648): one line in `ops/aws-demo/server-deploy.sh` adds
`TECHSCOUT_CONVERSATION=on` to the server's `demo.env`. Merging it deploys it, because it changes `ops/aws-demo/`
(rule 1 above), unless `FROZEN` exists. Its conditions, from [#593](https://github.com/han33-dotcom/TechScout/issues/593):

- [ ] The load check (6.3, [#609](https://github.com/han33-dotcom/TechScout/issues/609)) under the same 1,500 MB
  container limit. Searches run one at a time: `/api/runs` and the conversation share one search slot.
- [ ] The gate's go ([#591](https://github.com/han33-dotcom/TechScout/issues/591)): the paid tests on the conversation.
- [ ] The hosted TechScout page checked right after the deploy (below).

**What changes on the server when it is on.**

| | |
| --- | --- |
| Saved conversations | `/srv/techscout-data/scout-conversations/` on the server disk: one file per conversation, deleted after 30 untouched days, and `day-spend.json` with the page's spend for the UTC day. They survive restarts and deploys. |
| Who can continue | Only the browser that started a conversation (it keeps the write key). Everyone with the passcode can read every conversation in Recent (design decision 5). |
| Money | Per conversation 30 messages, 8 searches, 600 shop requests and USD 1.50; USD 5 a day for the page, or `TECHSCOUT_DAY_USD` (set to USD 10 in `server-deploy.sh` while the project is graded; a value that is not an amount between 0 and 50 falls back to USD 5). Every reader and search call is still reserved in the shared ledger, which stays the final guard, and the OpenRouter key's own limit is behind it. |
| Work at once | One conversation search and two quick turns, five waiting. `/api/runs` stays mounted; the chat page doesn't call it, and a direct call waits for the same search slot as the conversation, so searches never run side by side. |
| A deploy or restart | Ends the turns in progress. They are marked `interrupted` with the list as the last completed turn left it; the page offers "Try again". Nothing is rerun or charged by itself; what the turn had reserved counts as uncertain spend. |

**Rolling back (switching it off).** Revert the switch-on commit on `main` with a pull request. When CI passes, the
automatic deploy releases it (it changes `ops/aws-demo/`); if `FROZEN` exists, run Actions → Deploy demo by hand. The
page is the single search again and the conversation routes answer 404. Saved conversations stay on the disk and
reappear if it is switched on again.

Rolling back only the image does **not** switch it off. Every release, the manual `image_tag` rollback included,
writes `demo.env` again from the checked-out `server-deploy.sh` (`main`'s, in the workflow), so the switch stays on
with any image that has the conversation code (merged from 3 Dec). An image rollback is the way back from a bad build, not from the conversation.

**Check after switching on or off.**

- [ ] The page loads over HTTPS with the passcode; with the switch on it shows the chat, off the single search.
- [ ] On: a first message with a budget ("Sony WH-CH520 under $50") ends with checked cards; a reply ("not the
  second one") refines or searches; the conversation is in Recent.
- [ ] On: a second browser can read that conversation but not continue it.
- [ ] `deploy.py status`: the container's memory stays under its limit during a search.

## Appended messages: switch and roll back

Since 3 Dec the hosted TechScout page runs searches with `TECHSCOUT_SCOUT_MESSAGES=append`
([#412](https://github.com/han33-dotcom/TechScout/issues/412) follow-up,
[#663](https://github.com/han33-dotcom/TechScout/pull/663)): each model call re-sends the earlier messages of its
search unchanged and adds one, so the route reads them from its prompt cache instead of paying for them again. The
words sent to the model, the tools, the checker and the page are the same; a run made this way has
`"messages": "append"` in its record. On the development requests it cut settled model spend by 44.3% with the same
statuses ([figures](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/caching-412/README.md#follow-up-3-dec-appended-messages-measured-on-development-requests)).
It was measured on development requests only: the evaluated configuration is one message, so a run for an
evaluation that must match it needs the switch off.

**The switch** is one line that `ops/aws-demo/server-deploy.sh` writes to the server's `demo.env`. It covers every
search of the page, the conversation's searches included.

**Switching it off.** Delete that line from `server-deploy.sh` with a pull request. When CI passes, the automatic
deploy releases it (it changes `ops/aws-demo/`); if `FROZEN` exists, run Actions → Deploy demo by hand. Searches then
send one message again, exactly as before; nothing else changes and no data is touched. Rolling back only the image
does not switch it off, for the same reason as the conversation switch above.

**Check after switching on or off.**

- [ ] The page loads over HTTPS with the passcode and one development request finishes with offer cards.
- [ ] That run's record (Recent, or `var/scout-runs/`) has `"messages": "append"` when on and no such key when off.

## Conversation engine: Scout or the agentic experiment

`TECHSCOUT_ENGINE` picks who answers the page's conversations. `scout` (the default, and any other value) is Scout,
exactly as before. `agentic` is the Agentic engine (`app/agentic`, design in its
[README](../app/agentic/README.md)): for each typed message the model works freely with tools (our catalogue,
LebTech's public MCP server, the web as a last resort, shop pages through Scout's reader) and code checks every
claim it writes against the pages opened in that turn before the buyer sees it. Scout's code is not changed or
removed; the Agentic engine runs beside it (`app/scout/agentic_turns.py`).

- **Same page and limits.** The Agentic engine answers through the same conversation API: the passcode, the per-conversation
  and per-day spending limits, Stop, saving and Recent stay the API's. Every model call and web search is held in the
  shared ledger before it is sent and settled at its reported cost; an unknown cost keeps its whole hold.
- **What the buyer sees.** The Agentic engine's reply, then its checked picks as numbered cards (shop, title, price, stock,
  condition, link), then any checked offer that doesn't fit under "Checked, but not a match", then the buyer's list. A
  card never says "Exact match", because the Agentic engine does not check identity. Clicks have no meaning here: the
  buyer types.
- **Not the evaluated configuration.** Scout's evaluations ([#289](https://github.com/han33-dotcom/TechScout/issues/289), [#610](https://github.com/han33-dotcom/TechScout/issues/610)) were run with Scout; a run that must match them
  needs `scout`.

**The switch** is one line that `ops/aws-demo/server-deploy.sh` writes to the server's `demo.env`. Since 5 Dec 2026 it is
`TECHSCOUT_ENGINE=agentic` ([#695](https://github.com/han33-dotcom/TechScout/pull/695)). Conversations must be on (`TECHSCOUT_CONVERSATION=on`).

**Switching to the Agentic engine** (done 5 Dec). Change that line to `TECHSCOUT_ENGINE=agentic` with a pull request. When CI passes,
the automatic deploy releases it (it changes `ops/aws-demo/`); if `FROZEN` exists, run Actions → Deploy demo by hand.

**Switching back to Scout.** Change the line back to `TECHSCOUT_ENGINE=scout` (or revert the switch-on commit) with a
pull request; the deploy releases it the same way. Scout then answers new conversations exactly as before. Conversations
started with the Agentic engine stay readable in Recent; to keep searching, start a new conversation (the two engines
keep different lists, so one is not continued by the other). A faster way back,
with no pull request and no rebuild: Actions → Deploy demo → Run workflow with `image_tag` set to the short commit of
the last deploy before this switch existed. That image has no Agentic engine and ignores the setting, so the page is
Scout as it was.

**Check after switching.**

- [ ] The page loads over HTTPS with the passcode, and one development request gets an answer with offer cards.
- [ ] With `agentic`, the cards have no "Exact match" and the server log has no `agentic turn ended` warning for it;
  with `scout`, the answer looks as it did before.

## Shop reads on the server

The same server also reads the shop pages GitHub's runners can't (trial reads, the nightly read of
GitHub-blocked shops, discovery's candidate reads), scheduled from GitHub through the same deploy role and
Systems Manager, only at night and never while `FROZEN` exists. How it runs and how to switch it off:
[server reads](server-reads.md) ([#532](https://github.com/han33-dotcom/TechScout/issues/532)).

## Checks before the demo

- [ ] The page loads over HTTPS and asks for the passcode; a wrong passcode is refused.
- [ ] One development request finishes with offer cards, on desktop and on an iPhone.
- [ ] The run record shows the catalogue was fetched (not "Searched live" for every shop).
- [ ] About 20 product pages read from the server without blocks.
- [ ] The OpenRouter key's credit limit is set (USD 10 suggested).

## Live grader session (#609)

The professor may send the same question to TechScout and to ChatGPT or Claude at the same time, so the
page must be up, warm and left alone during the session.

**Before the session** (anyone, no AWS access needed, spends nothing):

```text
python ops/aws-demo/deploy.py check
```

checks HTTPS, the certificate (at least 7 days left), that the page asks for the passcode and, with
`TECHSCOUT_DEMO_PASSCODE` set in the shell, that it signs in and lists the saved runs used for replays. It
only sends GETs and never starts a search. Run it an hour before and again 10 minutes before. Also put
`ops/aws-demo/FROZEN` on `main` before the session (see below).

**A deploy never interrupts a demo.** The page polls `/api/runs/<id>` every 1.5 s while a search runs or is
on screen, and Caddy now keeps an access log (the passcode header is redacted). Before it restarts the page,
`server-deploy.sh` looks for such a poll in the last 90 s; if there is one it waits, up to 15 minutes
(`release --wait N`), and then gives up with exit code 3, leaving the running page untouched. A broken page
or an urgent rollback can override it: `release --force`, or the `force` box on Actions → Deploy demo.

**Catalogue warm after a restart.** The catalogue snapshot is cached on the server's disk
(`/srv/techscout-data/scout-catalog`) and survives a restart; the page loads it at start-up and the first
search waits for that. A release now waits until the page answers again (up to 2 minutes) and prints the
number of cached shop snapshots, the newest one's time, and the memory of both containers.

**Restarting the page** (Hasan or Mohammad, with the AWS profile): the page restarts as it is, with the
same image and secrets. It ends a search in progress.

```text
python ops/aws-demo/deploy.py --profile monaqasa restart
python ops/aws-demo/deploy.py --profile monaqasa status
```

Without the AWS CLI: Actions → Deploy demo → Run workflow with `image_tag` set to the commit currently
deployed (the last successful run's tag) and `force` ticked. That re-releases the same image without
rebuilding.

**Memory (design task 6.3).** The page container gets the server's memory less 1 GB, and at least 1.5 GB: 1.5 GB on the 2 GB `t3.small`, about 2.8 GB on the 4 GB `t3.medium`. The release prints both numbers. Before switch-on,
measure the image locally under the same cap:

```text
python ops/aws-demo/load_check.py --image <image> --env-file C:\Users\<you>\demo-load.env --set TECHSCOUT_CONVERSATION=on
```

It reports the start-up peak (catalogue load), idle and overall peak, and whether the container was killed
for memory, into `var/load-check/`. It starts no search; searches made on the page while it samples are
paid and need Hasan's yes. Right after switch-on, `deploy.py status` reads the same figures on the server.
Record both on [#609](https://github.com/han33-dotcom/TechScout/issues/609) and [#593](https://github.com/han33-dotcom/TechScout/issues/593).

**Memory without AWS access.** `GET /api/health` on the page (signed in with the passcode) and the team
console's Health data (`/admin/api/health`, `server.memory`) give the page container's memory as the
container itself counts it: `now_mb`, `peak_mb` (the highest since the container started, so it covers every
search made since) and `limit_mb` (the 1.5 GB cap). Read it after a conversation on the page to get the
search-time figure of task 6.3. On a laptop it is `null`.

**The shared ledger while the page is live** ([#665](https://github.com/han33-dotcom/TechScout/issues/665)). Every model call of the page is booked in
the shared ledger, and every ledger write first locks one row. Three rules follow from what happened on
3 Dec 2026:

- **Never read the whole ledger while the page is in use.** `Ledger.snapshot()` holds that row's lock while
  it downloads every entry (175,000 rows, about 150 MB on 3 Dec). From a laptop that took over five minutes,
  and a buyer's search on the page waited that long, then ended with "could not finish its review in time".
  Read single jobs instead (`Ledger.job_attempts(job_id)`, as `eval/cache_share_412.py` did), or query the
  `accounting_entries` table with a plain `SELECT`, which takes no lock.
- **The page holds one pool of ledger connections.** Its ledger login allows 10 connections. Until 3 Dec the
  page opened a new pool for every search and every buyer message and left the old ones to Python's cycle
  collector, so after a burst of searches the next turns failed at once, before any model call ("The search
  could not finish", "I couldn't read that just now"). `app/scout/__main__.py` (`shared_ledger`) now keeps
  one pool for the process and tries a refused connection once more.
- **A ledger wait ends after 30 seconds.** Each ledger connection of the page sets `lock_timeout` to 30 s, so
  a lock held elsewhere ends the buyer's turn with a failure notice and a Try again button instead of a
  silent wait. A lock timeout is not tried a second time.

A failed turn is in the page's log with its cause: `docker logs demo` shows `prepare failed: <type>:
<message>` or `run failed: ...` with the traceback, and the conversation's id and turn.

**Offline fallback.** If the hosted TechScout page is down or the network fails, run the page locally
(`python -m app.scout.server`) and open a saved run from the Saved list. The page shows it under the
"Replay" heading with "Replay of saved run …, shop prices and stock may have changed since it ran", so a
replay is never presented as a live search. Say so out loud as well. Rehearse it once before the session.

## Resizing the server

For the 5 Dec grading session the server moves from `t3.small` (2 GB) to `t3.medium` (4 GB): at 1.17 of 1.5 GB with
no load (3 Dec), several graders at once had no room. It costs about USD 0.024 an hour more (USD 0.58 a day), from the
AWS credit. The address (Elastic IP), the disk, the certificate and the saved runs stay. The page is offline for
2 to 3 minutes, so do it when nobody is searching and no evaluation run is going. With the AWS CLI signed in:

```text
aws ec2 describe-instances --profile monaqasa --region eu-central-1 --filters Name=tag:Name,Values=techscout-demo --query "Reservations[0].Instances[0].[InstanceId,InstanceType,State.Name]" --output text
aws ec2 stop-instances --profile monaqasa --region eu-central-1 --instance-ids <id>
aws ec2 wait instance-stopped --profile monaqasa --region eu-central-1 --instance-ids <id>
aws ec2 modify-instance-attribute --profile monaqasa --region eu-central-1 --instance-id <id> --instance-type Value=t3.medium
aws ec2 start-instances --profile monaqasa --region eu-central-1 --instance-ids <id>
```

The containers restart on their own (`--restart unless-stopped`), still with the old 1.5 GB page limit. Then run
`deploy.py release` (or merge the PR that changes the deploy script), which sets the page limit from the new size,
and `deploy.py check` and `status`. To go back after the session, repeat with `t3.small`: the next release sets the
page limit to 1.5 GB again.

## Routine operations

| Task | How |
| --- | --- |
| Deploy a new version | `push`, then `release` (waits while a search is being watched; `--force` overrides) |
| Restart the page as it is | `restart` |
| Check the page from outside | `check` (no AWS access, no spend) |
| Roll back | `release --image <account>.dkr.ecr.eu-central-1.amazonaws.com/techscout-demo:<earlier commit>` |
| Switch conversation search off | Revert the switch-on commit on `main`, then deploy ([above](#conversation-search-switch-and-roll-back)) |
| Rotate a secret | edit the secrets file, run `secrets`, then `release` |
| Stop spending on the server | `aws ec2 stop-instances --instance-ids <id>` (the IP and disk still cost about USD 5 a month) |
| Remove everything | terminate the instance, release the Elastic IP, delete the disk, ECR repository, parameters, role and security group |

## Next stage

The buyer API and run worker are not deployed: they belong to the retired flow (1 Dec 2026
decision in [AGENTS.md](../AGENTS.md)). Remaining deploy work is tracked on [#331](https://github.com/han33-dotcom/TechScout/issues/331).
