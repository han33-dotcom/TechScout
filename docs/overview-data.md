# Overview data: catalogue, shop review and spend (#367)

`app/scout/overview.py` is one read-only entry point for the team's overview screens. It returns three views
as plain JSON: the catalogue, the shop-review queue and spend. This page is the hand-off for whoever builds the
screens ([#315](https://github.com/han33-dotcom/TechScout/issues/315)): what each call returns, an example of each, and what is deliberately left out.

The module makes no decision and writes nothing. Accepting, rejecting or stalling a shop stays in GitHub: the
`shop-review` issue, its label and the Shop decision workflow, which re-runs the admission contract in code and
records the decision in the catalogue database ([shop directory](shop-directory.md)). It is not wired into the
FastAPI app, the React UI or the scout (AGENTS.md).

## Entry point

| Python function | Command | What it returns |
| --- | --- | --- |
| `catalogue_view(directory, store, github, days=7)` | `python -m app.scout.overview catalogue [--days 7] [--issue N]` | Every shop in the directory with its flags, its catalogue runs and snapshot counts of the last 7 days, its health alerts and its repair pull requests and comments |
| `search_products(files, title=, shop=, min_price=, max_price=, currency=, stock=, limit=50)` | `python -m app.scout.overview products [--title WORDS] [--shop ID] [--min-price N] [--max-price N] [--currency USD] [--stock in\|out\|unknown] [--limit 50] [--folder DIR]` | Products of the latest snapshots that match every filter, cheapest first |
| `review_queue(github)` | `python -m app.scout.overview review` | The open `shop-review` issues: failed and unclear checks with their evidence first, then the recommendation |
| `spend_view(reader, days=7)` | `python -m app.scout.overview spend [--days 7]` | Fetch and model spend per catalogue run and per scout run, every budget scope, the campaign budget, dashboard links |

Each command prints one JSON document. It exits 0, or 1 when a source could not be read (the reason is in
`errors`, and the JSON is still printed). That includes a source that cannot even be opened, such as a
malformed `TECHSCOUT_CATALOG_URL` or `TECHSCOUT_ACCOUNTING_URL`.

The data sources are passed in, so the screens and the tests choose them:

| Source | Real one (what the commands use) | Setting |
| --- | --- | --- |
| Shop directory | `shops.load()`: the catalogue database, written to `var/shop-directory/` on the first read, or a named folder | `TECHSCOUT_SHOPS_SOURCE` (`database` or `folder`), `TECHSCOUT_SHOPS_FILE` |
| Catalogue store | `CatalogStore` (runs, snapshots, evaluation lock) | `TECHSCOUT_CATALOG_URL` (the read-only developer login is enough) |
| Ledger | `LedgerReader.from_url(url, project)` | `TECHSCOUT_ACCOUNTING_URL`, `TECHSCOUT_ACCOUNTING_PROJECT` |
| GitHub | `GitHubReader()`: `gh api --method GET` with your own `gh` login | `GITHUB_REPOSITORY` (default `han33-dotcom/TechScout`); `CATALOG_HEALTH_ISSUE` or `--issue` for the alert issue (default: the open issue labelled `catalogue-health`, [#318](https://github.com/han33-dotcom/TechScout/issues/318)) |
| Admission records | The admission helpers (`admission.read_record`, `load_approved`, `load_blocked`): evidence records, team waivers and blocked hosts from the same source as the directory (`catalog.shop_admissions`, `catalog.blocked_hosts`) | as for the shop directory |

For products, `latest_files(store, directory)` loads the latest snapshot of every enabled shop from the database
(the same choice as `catalog_store fetch`), and `folder_files(folder)` reads a local `var/scout-catalog/`
instead (`--folder`). A missing folder or one with no shop files is an error (exit 1), not an empty catalogue.
A shop file that is not a catalogue file is named in `errors` and the other shops are still searched.

## Read-only, by construction

- **Catalogue store:** only `runs`, `snapshots`, `latest` and `active_lock` are called. No `create`, `publish`,
  `pin`, `prune` or lock change.
- **Ledger:** plain SELECTs on `accounting_state` and `accounting_entries`. The `Ledger` class is not used: its
  read transaction locks the campaign header while it reads, which would hold up the catalogue's bookings.
- **The databases themselves refuse a write:** on PostgreSQL both are opened with `postgresql_readonly`, and a
  SQLite URL is opened with `mode=ro`, so a missing SQLite file is reported, never created. A URL that is
  already a SQLite URI (`sqlite:///file:PATH?uri=true`) keeps its path and is only forced to `mode=ro`.
- **GitHub:** only `gh api --method GET` on issues, issue comments and pull requests.
- **Files:** read only. The commands print to standard output and write no file of their own (with the
  database source, the shared reader writes the directory to `var/shop-directory/` on the first read).

The tests check this. The catalogue and ledger tests record every SQL statement, allow only SELECT, and
compare the SQLite file (and the ledger snapshot) before and after. The fake store and fake GitHub raise on
any write method, and the GitHub reader test checks every `gh` call is a GET.

## Conventions

- **Money** is a Decimal string (`"799.00"`, `"0.0623"`), never a float.
- **Unknown is `null`, never `0`.** A missing price, a call whose cost is not settled, scout shop reads the
  ledger does not count, a source that could not be read: all `null`. A list that could not be read is `null`;
  `[]` means it was read and is empty.
- **Times** are UTC ISO 8601 with an offset: `"2026-11-30T01:17:00+00:00"`.
- **Order matters** in the review queue: the screen should show the keys in the order they come.
- **Untrusted text.** Quotes, product titles, notes, alert values and issue text come from shop pages or
  GitHub. Show them as text, never as HTML or Markdown that runs links or scripts.

## Catalogue: `catalogue_view`

| Field | Meaning |
| --- | --- |
| `window` | The days covered (`days`, `since`). The catalogue database keeps 7 days of runs, plus pinned runs. |
| `evaluation_lock` | `{"active": false}`, the active lock (`issue`, `catalog_run`, `since`), or `null` if unknown |
| `health_issue` | The alert issue read ([#318](https://github.com/han33-dotcom/TechScout/issues/318)) |
| `runs` | Catalogue runs in the window, newest first: mode, trigger, pinned, how many shops it recorded, how many were read fresh, run errors. A run records its shops when it publishes, so `shops`, `fresh` and `errors` are `null` while it has not finished (`finished_at` null). |
| `shops[]` | One per directory shop, in directory order: `shop_id`, `name`, `origin`, `platform`, `enabled`, `trial`, `nightly_refresh`, `provenance`, `notes`, and `state` (`live`, `trial` or `disabled`) |
| `shops[].runs[]` | Per run: `read` (the refresh report: `status`, `reason`, `rows`, `priced`, `partial`, `published` and so on; a missing key was not reported) and `snapshot` (`rows`, `priced`, `fresh`, `fetched_at`; `null` if no file was published) |
| `shops[].alerts[]` | Health alerts posted by the Catalogue workflow in the window (`check`, `value`, `run_id`). Comments by other authors are not alerts. |
| `shops[].repair_pull_requests[]` | Open pull requests on a `repair/` branch for this shop, with the alert they answer |
| `shops[].repair_comments[]` | Repair diagnoses posted on the alert issue instead of a pull request |
| `other_alerts` | Whole-run alerts (`shop_id` null: deadline, budget) and alerts for shops no longer in the directory |
| `not_in_directory` | Shops the runs recorded that the directory no longer lists |

Example (from the offline fixtures in `tests/test_overview.py`; one shop shown):

```json
{
 "generated_at": "2026-12-01T12:00:00+00:00",
 "window": {"days": 7, "since": "2026-11-24T12:00:00+00:00"},
 "evaluation_lock": {"active": false},
 "health_issue": {"number": 318, "url": "https://github.com/o/r/issues/318"},
 "runs": [
  {"run_id": "20261130T011700Z-3361ae", "started_at": "2026-11-30T01:17:00+00:00",
   "finished_at": "2026-11-30T01:57:00+00:00", "mode": "daily", "trigger": "schedule", "pinned": false,
   "shops": 4, "fresh": 1, "errors": 0}
 ],
 "shops": [
  {
   "shop_id": "beta", "name": "Beta", "origin": "https://beta.example", "platform": "woocommerce",
   "enabled": true, "trial": true, "nightly_refresh": true, "provenance": "test", "notes": "", "state": "trial",
   "runs": [
    {"run_id": "20261130T011700Z-3361ae", "started_at": "2026-11-30T01:17:00+00:00",
     "finished_at": "2026-11-30T01:57:00+00:00", "mode": "daily", "trigger": "schedule",
     "read": {"status": "rate_limited", "reason": "429 on robots.txt", "published": true},
     "snapshot": {"rows": 1, "priced": 1, "fresh": false, "fetched_at": "2026-11-30T01:17:00+00:00"}}
   ],
   "alerts": [
    {"check": "read_status", "value": "rate_limited", "run_id": "RUN2", "posted_at": "2026-11-30T02:24:52+00:00",
     "url": "https://github.com/o/r/issues/318#issuecomment-1"}
   ],
   "repair_pull_requests": [
    {"check": "read_status", "run_id": "RUN2", "number": 400, "title": "PR 400",
     "url": "https://github.com/o/r/pull/400", "head": "repair/beta-read_status-RUN2", "draft": false,
     "opened_at": "2026-11-30T03:00:00+00:00"}
   ],
   "repair_comments": [
    {"check": "read_status", "run_id": "RUN2", "posted_at": "2026-11-30T03:10:00+00:00",
     "url": "https://github.com/o/r/issues/318#issuecomment-5"}
   ]
  }
 ],
 "other_alerts": [
  {"shop_id": null, "check": "run_deadline", "value": "unfinished", "run_id": "RUN2",
   "posted_at": "2026-11-30T02:24:52+00:00", "url": "https://github.com/o/r/issues/318#issuecomment-2"}
 ],
 "not_in_directory": [],
 "errors": []
}
```

Without the catalogue database, `runs`, `evaluation_lock`, `not_in_directory` and every shop's `runs` are
`null`, and `errors` says `catalogue: the catalogue database is not configured (TECHSCOUT_CATALOG_URL)`. The
directory and the GitHub parts are still filled in.

### Product search: `search_products`

`title` matches when every word occurs in the title (case ignored). Prices are compared in each row's own
currency, so combine a price filter with `currency`; a row without a price never matches a price filter.
`stock` is `in`, `out` or `unknown` (the shop did not say). `matches` counts every match; `products` holds at
most `limit` of them, sorted by currency, then cheapest first.

```json
{
 "generated_at": "2026-12-01T12:00:00+00:00",
 "query": {"title": "iphone 15", "shop": null, "min_price": null, "max_price": "900", "currency": "USD",
           "stock": null, "limit": 50},
 "snapshots": 3,
 "matches": 1,
 "products": [
  {"shop_id": "alpha", "title": "Apple iPhone 15 128GB Black", "url": "https://alpha.example/p/iphone-15",
   "price": "799.00", "currency": "USD", "in_stock": true, "condition": "new",
   "read_at": "2026-11-30T01:20:00+00:00",
   "snapshot": {"run_id": "20261130T011700Z-3361ae", "fetched_at": "2026-11-30T01:17:00+00:00"}}
 ],
 "errors": []
}
```

A catalogue row is a lead, not an offer: a buyer's offer still needs a page read in that buyer's run.
`price` is `null` for a URL-only row and for a zero price ("call for price"). A `read_at` or `fetched_at` that
is not an ISO time with a zone is `null`.

When the `products` command cannot read the catalogue at all (no database setting, a database that cannot be
opened or read, a missing or empty `--folder`), `snapshots`, `matches` and `products` are `null`, not `0` and
`[]`, and `errors` says why. A single unreadable shop file is only named in `errors`; the other shops are still
searched.

## Review queue: `review_queue`

One item per open issue or pull request labelled `shop-review`, oldest first. The keys come in this order on
purpose, so a reviewer reads the evidence before anyone's recommendation:

1. `number`, `kind` (`issue` or `pull_request`), `title`, `url` (where the team decides), `opened_at`, `updated_at`.
2. `shops[]`: every shop with an evidence record that the issue names, by host, by shop id in backticks or by
   record path. `record` names its place in the database (`catalog.shop_admissions: <shop_id>`). For each:
   - `checks[]`: the failed checks, then the unclear ones, each with `state`, `reason` and `evidence`. The
     checks are re-derived offline with `admission.decide`; the verdict stored in the record is not trusted.
     Evidence is the quoted text and its URL (`lebanese`, `currency`, `delivery`, `own_stock`), what was
     detected (`platform`), the robots result (`robots`) or the recount per category (`products`). The
     duplicate, blocked and evaluation checks carry their reason only.
   - `passed_checks`, `passed`, `pages_read`, `in_directory` (`enabled`, `trial`, or `null` when the shop is not
     listed) and `waivers` (the team's waivers for this shop, from the Shop decision workflow's `approve`).
3. `note`: set when the issue names no stored record (the evidence is then only in the issue).
4. `recommendation`: the issue's own text. Whoever opened it (the discovery agent or a teammate) writes the
   proposal there.
5. `comments`: how many comments the issue has (the discussion stays on GitHub).

```json
{
 "generated_at": "2026-12-01T12:00:00+00:00",
 "items": [
  {
   "number": 350, "kind": "issue",
   "title": "[shop-review] cedarphones.example: unclear on the admission contract (delivery)",
   "url": "https://github.com/o/r/issues/350",
   "opened_at": "2026-11-29T22:07:49+00:00", "updated_at": "2026-11-30T08:00:00+00:00",
   "shops": [
    {
     "shop_id": "cedar_phones", "name": "Cedar Phones", "origin": "https://cedarphones.example",
     "record": "catalog.shop_admissions: cedar_phones", "contract": 2,
     "checked_at": "2026-11-29T12:00:00+00:00",
     "checks": [
      {"check": "delivery", "state": "unclear",
       "reason": "no statement of delivery or pickup in Lebanon on the pages read",
       "evidence": [{"url": "https://cedarphones.example/pages/shipping",
                     "quote": "We ship worldwide within 5 days."}]}
     ],
     "passed_checks": ["lebanese", "currency", "platform", "robots", "products", "own_stock", "not_duplicate",
                       "not_blocked", "not_evaluation"],
     "passed": false,
     "pages_read": [{"url": "https://cedarphones.example/", "read_at": "2026-11-29T12:00:01+00:00"}],
     "in_directory": null,
     "waivers": [{"issue": 350, "checks": ["delivery"], "approved_by": "Ahmad860187"}]
    }
   ],
   "note": null,
   "recommendation": {"source": "issue description", "author": "bot",
                      "text": "The shop discovery agent found Cedar Phones.\n\n**Proposed: approve.**"},
   "comments": 2
  }
 ],
 "errors": []
}
```

If GitHub cannot be read, `items` is `null` (not `[]`) and `errors` says why. Many review issues name a shop
whose record was never stored (older issues, from before discovery recorded every candidate); those carry the `note`, and their evidence is in the
issue text.

## Spend: `spend_view`

| Field | Meaning |
| --- | --- |
| `campaign` | The `project` scope against the USD 500 campaign budget: `charged_usd` (all time), `left_usd`, `paid_calls`, `fetches`, `calls`, and whether the campaign is `blocked`. Non-buyer work may use at most USD 499. |
| `budgets[]` | Every ledger scope except the per-run `buyer:` scopes (those are the scout runs): `used` (`fetches`, `paid_calls`, `active_ms`, `usd`, `calls`) and `limits`, the capped dimensions only. Limits are today's values in the code; the catalogue's daily cap is calculated from today's directory, so an earlier day may have had another. `limits` is `null` for the one-time `catalogue:catch-up` scope used before [#538](https://github.com/han33-dotcom/TechScout/issues/538). |
| `catalogue_runs[]` | Per catalogue run, from its `catalogue:<run>:<shop>` jobs: page reads booked (`fetches`), bookings returned unused, reads per shop. Catalogue reads are never paid, so `usd` is `"0"` and `model_calls` is 0. |
| `scout_runs[]` | Per scout run (a `buyer` job): `model_calls`, `calls`, `settled_usd` (completed calls, known), `unsettled_usd` (the whole bound held for calls whose answer was lost or that are still open), `charged_usd` (their sum, what the budget counts), `actual_usd` (`null` while any call is unsettled), `models`, and `shop_reads` |
| `other_jobs[]` | Repair (`maintenance`), shop discovery and other jobs by kind, and shop discovery's admission reads (`discovery-reads`) |
| `dashboards` | Links for database health (Neon console) and model credits and activity (OpenRouter) |

Runs count the ledger entries created in the window. `shop_reads` is `null` for scout runs: their shop reads
are not booked in the ledger yet (see [Shared ledger](shared-accounting.md), "Not yet counted"), so the number
is unknown, not zero.

```json
{
 "generated_at": "2026-12-01T12:00:00+00:00",
 "window": {"days": 7, "since": "2026-11-24T12:00:00+00:00"},
 "campaign": {"project": "test-campaign", "blocked": false, "budget_usd": "500", "charged_usd": "0.1323",
              "left_usd": "499.8677", "paid_calls": 5, "fetches": 13, "calls": 18},
 "budgets": [
  {"scope": "catalogue:2026-11-29",
   "used": {"fetches": 11, "paid_calls": 0, "active_ms": 330000, "usd": "0", "calls": 11},
   "limits": {"fetches": 167552, "paid_calls": 0, "usd": "0", "calls": 167552}},
  {"scope": "project",
   "used": {"fetches": 13, "paid_calls": 5, "active_ms": 424200, "usd": "0.1323", "calls": 18},
   "limits": {"usd": "500"}}
 ],
 "catalogue_runs": [
  {"run_id": "20261129T011700Z-abc123", "first_read_at": "2026-11-29T01:17:00+00:00",
   "last_read_at": "2026-11-29T01:17:00+00:00", "shops": 2, "fetches": 11, "returned_unused": 3,
   "model_calls": 0, "usd": "0", "by_shop": {"alpha": 7, "beta": 4}}
 ],
 "scout_runs": [
  {"run_id": "scout-a", "started_at": "2026-11-29T11:17:00+00:00", "model_calls": 2, "calls": 2,
   "settled_usd": "0.0123", "unsettled_usd": "0.05", "charged_usd": "0.0623", "actual_usd": null,
   "unsettled_calls": 1, "shop_reads": null, "models": ["vendor/model-x"]}
 ],
 "other_jobs": [
  {"kind": "maintenance", "jobs": 1, "calls": 1, "fetches": 0, "settled_usd": "0.02", "unsettled_usd": "0",
   "charged_usd": "0.02"}
 ],
 "dashboards": {
  "database": {"name": "Neon console: compute, storage and transfer of the ledger and catalogue databases",
               "url": "https://console.neon.tech/app/projects"},
  "model_credits": {"name": "OpenRouter credits", "url": "https://openrouter.ai/settings/credits"},
  "model_activity": {"name": "OpenRouter activity: calls and cost per model", "url": "https://openrouter.ai/activity"}
 },
 "errors": []
}
```

Without the ledger (no setting, no connection, another campaign in the database), every spend field is `null`,
`dashboards` is still there and `errors` says why.

## Deliberately left out

- **The screens and decisions.** This module has none. The [team console](admin-console.md) (`/admin` on the
  TechScout page's server) shows these views and sends approve, reject or block through the Shop decision workflow as the
  signed-in member; this module stays read-only.
- **Database health and model credits.** Not rebuilt: `dashboards` links to the Neon console and OpenRouter.
- **Scheduling.** Every call is one fresh read. There is no cache, no polling and no recurring job.
- **History beyond 7 days.** The catalogue database prunes older runs (pinned runs aside), so `--days` goes up
  to 31 but older runs are mostly gone.
- **Scout shop reads**, until the scout books them in the ledger (`shop_reads` stays `null`).
- **Currency conversion.** Prices are filtered and sorted in each row's own currency.
- **Closed shop-review issues** and issue discussion (only the comment count is given).

## Cost and limits

- `catalogue` and `spend` each open a short connection to Neon, which wakes its compute if it was idle.
- `products` without `--folder` downloads the latest snapshot of every enabled shop (tens of MB). Use
  `--folder var/scout-catalog` after a `catalog_store fetch` to search locally.
- `review` re-derives the admission checks offline. Like `admission decide`, the `not_evaluation` check
  searches the frozen evaluation files for the shop's host and name only; nothing else in them is read or shown.

## Tests

```text
python -m unittest discover -s tests -p "test_overview.py" -v
```

Offline: a synthetic directory, catalogue store (SQLite), ledger (SQLite, or the disposable
`TEST_DATABASE_URL` Postgres in CI), evidence records and a fake GitHub.
