# Team console (`/admin`)

The team console is a second view of the TechScout page, for the three of us only. It shows:

- the shops the discovery agent flagged as unclear, with why they were flagged and the evidence;
- whether the catalogue and the server are working;
- recent buyer searches with their traces;
- spend against the budget;
- every change to the shop list.

From it, a team member can approve, reject or block a flagged shop. The decision runs as the existing
[Shop decision workflow](shop-directory.md) under that member's own GitHub login.

Buyers never sign in. The search page (`/`) shows a **Team console** link in the sidebar (wider than a phone) only
in a browser where a team member has signed in to the console at least once: the console sets
`techscout-team` in that browser's local storage. The first time on a new browser, open `/admin` by its
address. The marker only decides what is shown; the GitHub sign-in decides who gets in, so a copied marker
leads a stranger to a sign-in that refuses them.

Code: [`app/scout/admin.py`](../app/scout/admin.py), mounted by `create_app` in
[`app/scout/server.py`](../app/scout/server.py). Data: [`app/scout/overview.py`](../app/scout/overview.py)
([shapes](overview-data.md)) and the shop history table (`catalog.shop_events`).
Tests: [`tests/test_admin_console.py`](../tests/test_admin_console.py). Threats T14–T18 and residual risk R14
are in the [threat model](threat-model.md).

## What it shows

| Tab | Contents | Source |
| --- | --- | --- |
| Shops to review | Each open `shop-review` issue: per shop, the failed and unclear admission checks with the quoted page text and its URL, the checks that passed, earlier waivers and the pages read. The issue's own recommendation comes after the evidence, folded, so a reviewer reads the evidence first. A decision form follows (below). | `overview.review_queue`, read with the member's GitHub token |
| Health | This server: when it started, whether a search is running, whether the model key, ledger and catalogue settings are present (never their values), the last catalogue check. Per shop: state, last read and its result, rows, open alerts from [#318](https://github.com/han33-dotcom/TechScout/issues/318). Whole-run alerts and the evaluation lock. The server part shows at once (`/admin/api/server`); shops with alerts come first. | `server.py` state, `overview.catalogue_view` |
| Recent searches | Newest first, the searches on this server and the saved runs. Each row shows the request, result, time, model calls (and how many failed), offers, the fallback answer when it was used, and the errors and warnings. A dash means not recorded. | the server's runs and `var/scout-runs` |
| Spend | The USD 500 campaign first: spent, left, paid calls, page reads; scout runs this week; the other budget scopes against their limits, folded. Links to the OpenRouter and Neon dashboards. | `overview.spend_view` |
| Shop history | Decisions sent from this console since the server started; the weekly discovery rounds (what each one put on trial or recorded as a candidate); every shop change with who made it and why. | `catalog.shop_events` |

Unknown values show as "unknown" (or a dash for a search), never as zero. Amounts are rounded from decimal strings,
not floats: two decimals, four under USD 1, and "under $0.0001" below that. When one source can't be read, its panel names the error and
the other tabs still load. GitHub-backed data is cached for a minute; **Refresh** on the review tab reads it
again.

While the server restarts (502, 503, 504 or a failed connection) the console says so and offers **Try again**. When
the session has ended it offers **Sign in again**. An answer for a tab that is no longer open is dropped.

## Deciding on a flagged shop

The form under each shop has five fields:

1. **Decision:** approve (a new shop goes on trial, a shop on trial goes live), reject, or block (never add this shop). None is preselected.
2. **Checks to waive:** only for approve, and only checks that failed or were unclear for this shop.
3. **Reason:** recorded in the shop history and posted on the issue.
4. **Confirmation:** the shop id, typed again.
5. **Send decision to GitHub.**

An unsent decision, shop id, waivers and reason are kept in that browser tab (`sessionStorage`) through Refresh, other
tabs and signing in again, until sent, signed out there, or the browser tab closes. The confirmation is never kept. If the connection or the server
fails while a decision is sent, the form says it may already have gone through and links the issue. A form stays locked
while its decision is sent and after it, until the page is reloaded.

Before asking GitHub, the server re-reads the review queue and refuses the decision when:

- the issue is not open;
- the issue does not name that shop;
- the confirmation does not match the shop id;
- the approve waives a check that passed;
- the reason is too short or contains control characters;
- the member's login has already sent 10 decisions in the last hour (a decision GitHub refused does not count).

That re-read first rewrites the server's copy of the shop directory and evidence records from the database, so a
shop flagged after the server started is judged on the same record the workflow re-checks.

When the checks pass, the server starts `shop-decision.yml` on `main` with the member's own token. GitHub
records the member as the actor, and the workflow:

- refuses anyone who is not a team login;
- re-runs the admission contract in code;
- writes the change and the member's login to `catalog.shop_events`;
- comments the result on the issue.

The console shows **Sent**, with links to the run and the issue. It does not wait for the outcome; the
workflow's comment on the issue is the result. Unblock, field changes and retries stay on GitHub (run the
workflow there).

## Security

| Control | How |
| --- | --- |
| Who | `TECHSCOUT_ADMIN_LOGINS` (case does not matter), checked at sign-in and on every request. Someone else's sign-in is refused, and their token is revoked at once. |
| Sign-in | A GitHub App. OAuth `state` plus PKCE (S256), tied to a flow cookie that lasts 10 minutes and works once. At most 50 sign-ins wait at a time; the oldest is dropped, so a flood cannot lock the team out. |
| Token power | A GitHub App user token can only do what the app may do, on the repositories where it is installed: here, start workflows and read issues and pull requests on `han33-dotcom/TechScout`. It expires after 8 hours. A classic OAuth app would need the `repo` scope, which is full control of every repository the member can write to. |
| Token storage | Kept in this process's memory only: never on disk, in a page, a response or the log. Sign-out revokes it at GitHub. A restart signs everyone out. |
| Session | A random 256-bit id in an `HttpOnly`, `SameSite=Strict` cookie (`__Host-ts_admin` with `Secure` when hosted). Only its SHA-256 is kept. It ends after 30 minutes idle, after 8 hours, or when GitHub's token expires, whichever comes first. |
| Forged requests | Every POST needs this page's own origin (the server's middleware) and the session's CSRF token in the `X-CSRF-Token` header. |
| Script injection | Data from shops and issues is set as text, never as HTML. Links are shown only for `https://` addresses. A Content-Security-Policy with a fresh nonce per page and no `unsafe-inline` blocks injected script; the page cannot be framed. The referrer policy is `same-origin`: nothing goes to GitHub or shop links, and the page's own POSTs keep their `Origin` (under `no-referrer` browsers send `Origin: null`, which the server refuses). |
| Hosted | The shared demo passcode still applies in front of the console. A hosted console refuses to start without an `https` origin. |
| Audit | A JSON line on the server log for each sign-in, refusal, sign-out and decision, with the login and never a token. The lasting record is `catalog.shop_events` and the issue comment. |

## Setup

### 1. Create the GitHub App (once)

**Done on 2 Dec 2026:** Ahmad created [`techscout-team-console`](https://github.com/apps/techscout-team-console)
(Client ID `Iv23liZF15oOMB5o0AXe`). To create another one (for example a local test app), go to GitHub → **Settings** → **Developer settings** → **GitHub Apps**
→ **New GitHub App**, and set:

- **Name:** `TechScout team console` (it must be unique on GitHub, so add a suffix if needed).
- **Homepage URL:** the hosted TechScout page's address.
- **Redirect URIs** (the callback URLs; leave wildcard matching off): `https://18-199-4-148.sslip.io/admin/callback`, plus
  `http://127.0.0.1:8010/admin/callback` for local use.
- **Expire user authorization tokens:** on. Leave **Request user authorization (OAuth) during installation**
  off.
- **Webhook:** turn **Active** off.
- **Repository permissions:**
  - Actions: **Read and write**;
  - Issues: **Read-only**;
  - Pull requests: **Read-only**;
  - Metadata: Read-only (required by GitHub).

  No organization or account permissions.
- **Where can this app be installed:** Any account, when the creator is not the repository owner (otherwise
  Only on this account).

Then, under **Credentials**:

- **Client secrets:** generate one, copy it at once (GitHub never shows it again) and send it privately to whoever
  deploys. Keep exactly one; delete extras.
- **Key pairs:** generate one private key. GitHub refuses to install an app without one, although the console
  never uses it. Keep the `.pem` file outside the repository and share it with no one.

Note the **Client ID** (it starts with `Iv`); it is not secret.

### 2. Install it on the repository

The repository owner (Hasan) installs the app on `han33-dotcom/TechScout` only. If someone else created the
app, it must allow installation on any account first; the owner then installs it from the app's public page
(**Install** → their account → **Only select repositories** → TechScout).

### 3. Settings

| Setting | Value |
| --- | --- |
| `TECHSCOUT_ADMIN_LOGINS` | `Ahmad860187,han33-dotcom,MohamadNasrallah` |
| `TECHSCOUT_GITHUB_APP_CLIENT_ID` | the app's Client ID |
| `TECHSCOUT_GITHUB_APP_CLIENT_SECRET` | the client secret |

The console needs all three. With none set there is no `/admin` (it answers 404). With only some set, the
server refuses to start.

**Hosted:** add the three settings to the secrets file and run `deploy.py secrets`, then `release`
([hosted demo](hosted-demo.md)). For the hosted TechScout page's other data:

- the catalogue and shop history need `TECHSCOUT_CATALOG_URL`, which the hosted TechScout page already has;
- spend needs the ledger settings, which it also has;
- GitHub data is read with the signed-in member's token, so the server needs no GitHub secret of its own.

**Local:** set the three in your environment and run `python -m app.scout.server`, then open
`http://127.0.0.1:8010/admin`.

## Tests

```text
python -m unittest discover -s tests -p test_admin_console.py -v
```

These are offline tests: GitHub is a fake HTTP function and the data sources are fixtures. They cover:

- settings and start-up refusals;
- sign-in with state and PKCE, replayed, forged and expired flows, and logins outside the team;
- case-insensitive logins;
- idle and absolute session limits;
- sign-out and token revocation;
- CSRF and origin checks;
- the content policy;
- every refused decision, with its positive twin;
- the rate limit;
- GitHub refusing a dispatch;
- tokens never appearing in a response or the log;
- the panels' unknown values and isolated failures;
- the page script's amounts and restart messages (skipped where Node is not installed).

## Limits

- **Not yet seen against real GitHub.** The real sign-in and dispatch have not run, because they need the app
  from step 1. The first hosted run should check that the workflow run shows the member as its actor.
- **Sessions live in one process.** That matches the single TechScout page server; a second server would need shared
  sessions.
- **Logins, not account ids.** The allowlist names logins, so a renamed account could match (R14).
- **Decisions sent here are listed only until a restart.** The lasting record is the shop history.
