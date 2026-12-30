# Weekly shop discovery (#434)

The discovery agent finds candidate Lebanese electronics shops and hands each one to the
[admission contract](shop-admission.md). The contract, checked by code, decides whether a shop joins the
[shop directory](shop-directory.md) (`catalog.shops`). The agent never decides that a shop is admitted, and no
pull request is involved.

Code: [`app/shops/discovery.py`](../app/shops/discovery.py). Sources and queries:
[`config/shop-discovery.json`](../config/shop-discovery.json). Workflow:
[`.github/workflows/shop-discovery.yml`](../.github/workflows/shop-discovery.yml). Tests:
`tests/shops/test_discovery.py` (synthetic sources, shops and engines; no live call).

## A round

1. **Find.** Each source returns candidates tagged with the source that found them.
2. **Deduplicate.** Candidates are merged by host (`www.` ignored). A candidate is skipped when its host
   is already in the shop directory, on the blocked list (`catalog.blocked_hosts`), has an evidence record
   (every candidate ever checked has one), or is named in a `shop-review` issue title. It is also
   skipped when its name matches a directory shop's name, or when it is not a shop at all (social networks,
   marketplaces, search engines, brand sites; `not_shops` in the config).
3. **Admit by code.** Up to `--max-collect` candidates (40 by default) go through the contract's own
   functions: `Collector.collect` reads the evidence, and `decide` re-derives every check from it.
   Candidates found by more sources go first, then those found in directories, then `.lb` domains. The rest
   wait for a later round. Calling the public functions means changes to the contract, such as [#402](https://github.com/han33-dotcom/TechScout/issues/402), apply
   without changes here.
4. **Record.** Every checked candidate's evidence record goes into `catalog.shop_admissions`.
   - **Passed:** the shop goes on trial in the directory at once (provenance `discovery-<day>`). The
     [same-day trial](shop-admission.md#adding-a-shop) (a first full read; a clean one takes the shop live)
     follows as for any addition.
   - **Clearly failed ([#575](https://github.com/han33-dotcom/TechScout/issues/575)):** the shop is recorded with status `rejected`, with its failed checks and their
     reasons, and no issue is opened. A platform, robots or product-count failure is not clear when one of the
     shop's pages could not be read (a 401, 403 or similar refusal, a bot challenge, a time-out, a server error, a rate
     limit): that is unclear. A 404 or 410 is an answer. The record's `refused` lists those requests (path and status). The team can
     still approve a rejected shop on a `shop-review` issue it opens itself.
   - **Unclear:** the shop is recorded with status `candidate` and gets one `shop-review` issue,
     with the check table and the sources that found it. At most `--max-issues` (15) issues are opened per
     round; the report lists the rest. Any team member may approve (waivable checks only; the contract is
     re-run in code) or reject it with the Shop decision workflow and the issue number.
   - **Retry:** the shop's robots.txt answered with a rate limit or similar, or the shared ledger refused the
     read (for example when the week's `discovery-reads` scope is used up). That is not a verdict, so no issue is
     opened and the shop is collected again in a later round. After a ledger refusal the round stops reading
     shops and defers the remaining candidates. A round with `--max-searches 0` re-checks the directory
     candidates without spending searches.

## Sources

| Source | Tag | How | State on 30 Nov 2026 |
| --- | --- | --- | --- |
| One Souq store list | `onesouq` | `https://onesouqlb.com/stores`: the list names each store's own domain. Store links (`/go.php`) are disallowed by robots.txt and never followed | 132 stores |
| LebTech shop list | `lebtech` | `https://lebtechlb.com/shops` (PriceTeq's Lebanese site; `priceteq.com/shops` redirects there): name and address of each shop in the page data | 223 shops |
| Mobolist | `mobolist` | disabled: `mobolist.com` redirects to a phone specification site with no store list | — |
| Brand reseller pages | `brand` | one config entry per reviewed "where to buy" page (URL and pattern) | none reviewed yet |
| Certificate-transparency logs | `crtsh` | crt.sh JSON for shop-like `.lb` names, through SafeWeb | **refused**: crt.sh's robots.txt disallows every path, so the reader does not use it |
| Team suggestions | `team` | open issues labelled `shop-suggestion` ([template](../.github/ISSUE_TEMPLATE/shop-suggestion.yml)); only web addresses are taken | — |
| Brave Search | `brave` | main web index; queries by category and city in English, Arabic and Arabizi | key set; USD 0.005 a search |
| SerpAPI | `serpapi_maps`, `serpapi_google` | Google Maps (stores' own websites) and a few high-value Google queries | free plan: 250 a month |

The query plan, from `queries` in the config, has about 210 Brave queries: two templates per language, five
categories and up to eight cities. It also has 28 Maps searches (four queries in seven cities) and five
Google queries. Each round takes a window of the plan that moves with the ISO week, alternating English,
Arabic and Arabizi, so successive weeks cover different queries.

**Pages are data.** Directory pages, search results, issue bodies and shop pages are only matched against
fixed patterns. Only hosts, addresses and names are kept from them, so text such as "admit this shop" changes
nothing (tests: `test_directory_pages_keep_only_hosts_and_names_and_ignore_page_instructions`,
`test_a_page_that_instructs_the_agent_changes_nothing`). Every page is read through `SafeWeb`: robots.txt is
obeyed, public addresses only, paced per host, and bot challenges are reported, never bypassed.

## Budget and limits

- **Paid searches are booked in the shared ledger before they are sent.** Each one is a `search`
  reservation in a `discovery` job, counted in the weekly `discovery:<ISO week>` scope: at most
  **100 searches a week** across both engines, and USD 1 (see
  [shared accounting](shared-accounting.md#shop-discovery-searches-434)). A round stops searching when the
  week is used up. A failed search keeps its full cost, because the provider may have counted it.
- **A round** runs at most `--max-searches` searches (60 by default). Up to `--serp-max` (12) of them are
  SerpAPI searches.
- **SerpAPI quota.** Before each live round the agent reads SerpAPI's `account.json`, which uses no search.
  It keeps 5 searches spare and gives SerpAPI's share of the round to Brave when too few are left. An engine
  that answers "quota used up" or HTTP 429 is dropped for the rest of the round; the round itself does not
  fail.
- **Keys** are sent only in the request (Brave's header, SerpAPI's query string added at the wire). Errors
  carry fixed codes, never the request URL. The report and logs hold counts, hosts and queries, never keys.
- **Shop reads** for the contract are booked in the shared ledger like catalogue reads, with the standard
  per-shop limits (`SHOP_LIMITS`), in their own weekly scope `discovery-reads:<ISO week>` (600 reads). They
  used to share the daily `catalogue` scope, which the nightly catalogue run filled (25,000 of 25,000 on
  30 Nov and 1 Dec), so every read of the 30 Nov round was refused. They are paced at one request every
  2 s per shop and run one shop at a time. Shopify's edge throttled a parallel burst on 29 Nov.
- **Timing.** A live round refuses to start between 00:50 and 02:45 UTC, the catalogue's run hours. It also
  refuses during an evaluation lock, which the workflow checks first and skips cleanly on.

## Running it

```text
python -m app.shops.discovery --dry-run --report var/discovery-dry.json
python -m app.shops.discovery --live [--max-searches 40] [--serp-max 12] [--max-collect 40] [--max-issues 15] [--no-publish] [--report FILE] [--repo OWNER/NAME]
```

- `--dry-run` reads the free directory pages (a few requests). It plans the searches and lists the new
  candidates. It makes no paid search, no ledger entry, no shop read and no GitHub change.
- `--live` needs `TECHSCOUT_ACCOUNTING_URL` and `TECHSCOUT_ACCOUNTING_PROJECT` (ledger),
  `TECHSCOUT_CATALOG_URL` (evaluation lock), `BRAVE_SEARCH_API_KEY` with `BRAVE_USD_PER_SEARCH`, and
  optionally `SERPAPI_API_KEY` with `SERPAPI_USD_PER_SEARCH`. It also needs a `gh` login, used to list
  `shop-review` and `shop-suggestion` issues and to open issues, and the shop directory writer login
  (`TECHSCOUT_SHOPS_WRITER_URL`, `demo` environment) to record the candidates. With `--no-publish` it only
  writes the report.
- The **workflow** (`Shop discovery`) runs weekly as a live round with the default limits: the Cloudflare timer
  (`ops/catalog-timer`) starts it on Mondays at 20:15 UTC (22:15 Beirut). GitHub's own schedule, at 21:45 UTC, is
  the backup and skips when a live round succeeded in the last 20 hours. It was added after the supervised live round of 30 Nov 2026 (results on [#434](https://github.com/han33-dotcom/TechScout/issues/434)). It can also be
  dispatched by hand, as a dry run or a live round. It uses the repository's secrets and
  variables, uploads the report as an artifact and writes counts to the job summary.

## Report

The JSON report gives the searches by engine and the SerpAPI searches left. It also gives the distinct
candidates by source, the skipped and deferred candidates, the outcome of each candidate checked (passed,
failed, review, retry, with the failed and unclear checks), the planned queries, errors by source, the
shops put on trial, rejected or recorded as candidates, and the issues opened.
