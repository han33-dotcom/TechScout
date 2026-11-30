# Tools, state and interface (criterion 6)

Issue #386. This page documents the contracts of the scout's components: the four tools the model can call
(`app/scout/tools.py`), the model's reply, the catalogue store interface the scout reads at run time
(`app/scout/catalog.py`, `app/scout/catalog_store.py`) and the demo page's API (`app/scout/server.py`). For each
it gives the input and output schema, the validation, the error codes and what the agent (or the buyer) sees. It
then sets out what state lives for how long, and shows one tool call and the reply the buyer sees on the demo page.

[`tests/test_tool_contracts.py`](../../tests/test_tool_contracts.py) checks this page against the code, so it
cannot drift. The tool names, every error code, every documented field list and the freshness values below are
compared with the code, and each tool is run offline against the synthetic shops to check that its result
fields are the ones listed. A tool, an error code or a result field added in code without a row here fails the
suite, and so does a row here with nothing behind it in code.

Everything on this page is taken from code and offline fixtures. Nothing here needed a live run, a retailer
request or a paid model call, and nothing reads the eval-20 or holdout-20 expectations or the #289 outputs.

## How the agent calls a tool

Each turn the model returns one `Step` (`app/scout/agent.py`). The model can only produce JSON that fits this
schema. The provider asks for it with a strict JSON schema, and the reply is validated with Pydantic
(`extra='forbid'`, so an unknown field is invalid).

<!-- fields:Step -->
| Field | Type and limit | Meaning |
| --- | --- | --- |
| `notes` | string, at most 700 characters | The model's working notes, kept in the trace. |
| `calls` | list of `ToolCall`, at most 6 | Tool calls for this turn. They run in parallel, six threads at most. |
| `final` | `Final` or null | The answer. When it is set, the loop ends and the code checker takes over. |
<!-- /fields -->

<!-- fields:ToolCall -->
| Field | Type and limit | Used by |
| --- | --- | --- |
| `tool` | one of `search`, `open`, `read`, `shop_info` | all |
| `query` | string or null, at most 120 characters | `search` |
| `url` | string or null, at most 600 characters | `open`, `read` |
| `terms` | list of strings or null, at most 8 | `read` |
| `shop_ids` | list of strings or null, at most 40 | `search` (filter), `shop_info` (first id only) |
<!-- /fields -->

A reply that is not JSON, does not fit the schema, or names a tool outside the four, never reaches the tools. The
provider reports it as `invalid_output` and the agent treats it as a failed model call (see
[The model's reply](#the-models-reply)).

`Tools.run_one` dispatches each call and always returns `{"call": ..., "result": ...}`. `call` echoes the call's
non-empty arguments. `result` is the tool's output or `{"error": CODE, "reason": fixed wording}`. The results of
a turn are added to the data the model reads on its next turn, under `turns[n].results`. Errors are never fatal.
A `FetchError` becomes its code and fixed reason, and any other exception becomes `tool_failure` with the
exception's type name. A page's own text is never put into an error, so a page cannot speak to the model through
an error message. Each call is also recorded for the run record as `{tool, ms, ok, error}` (`tool_calls`).

To keep within the model's input allowance (`MAX_DATA_BYTES`, 88,000 bytes, or less for a smaller model), the
oldest results are shortened first, to 400 and then 160 characters per string. If that is not enough, they are
reduced to an index: observation IDs, product titles, variant IDs, prices and stock, so the model can still cite
them. The verifier always keeps the full observations.

## The tools

<!-- tools -->
| Tool | Input | What it does | Returns an observation |
| --- | --- | --- | --- |
| `search` | `query`, optional `shop_ids` | Searches every enabled, non-trial directory shop at once: catalogue first, live when the shop has no fresh snapshot. Pre-opens the three strongest hits. | `P<n>` for each pre-opened product, under `details` |
| `open` | `url` | Reads one product from the shop's own data: the Shopify agent interface or product JSON, the WooCommerce Store API, or schema.org JSON-LD in the page. | `P<n>` (product) or `T<n>` (a page without structured data) |
| `read` | `url`, optional `terms` | Reads one page of a directory shop (policy, FAQ, contact, a product page's text). | `T<n>` |
| `shop_info` | `shop_ids` (first id) | The shop's directory entry and published facts: Shopify `meta.json`, Technodel's `/api/llm-context`, home-page delivery and branch lines, and policy links. | `T<n>` for each fact read |
<!-- /tools -->

Every observation carries the URL actually read, the UTC read time and the SHA-256 of the response. Product
observations hold the parsed product, and page observations hold the text the model was shown. The verifier
(`app/scout/verify.py`) accepts only claims that cite one of these observations from the current run.

### `search`

**Validation.** The query has its whitespace collapsed and is cut to 120 characters. A query shorter than two
characters returns `empty_query` and no request is sent. `shop_ids` restricts the search to those shops. Unknown
ids are ignored, so the search covers only the known ones. Trial shops and disabled shops are never searched.
Each shop is searched in one of four ways (`ShopSearch.source`):

- `catalog`: in a fresh daily-catalogue snapshot, with no request to the shop;
- `live`: asked now;
- `index`: in an older file, for a shop with no live search;
- `local`: in a full local catalogue folder (development only).

Live shops that have not answered after 9 seconds (4 seconds when a local catalogue folder is in use), or by
the run's deadline, are dropped as `SLOW`.
Hits are ranked on one scale, and at most 15 are returned.

<!-- fields:search -->
| Field | Type | Meaning |
| --- | --- | --- |
| `query` | string | The query as searched. |
| `shops_asked` | integer | Shops in scope for this search. |
| `shops_answered` | integer | Shops that returned an answer, from their catalogue snapshot or live. |
| `failed_shops` | list of shop ids | Shops that failed. The codes are kept in the run record's `searches[].failed`. |
| `seconds` | number | Time the search took. |
| `searched_live` | list of shop ids | Optional. Shops asked live because they had no fresh catalogue snapshot. |
| `hits` | list | Leads: `shop`, `title`, `price` (Decimal string or null), `cur`, `in_stock`, `url`. |
| `note` | string | "Leads only..." A hit's price is never evidence. |
| `details` | list | Up to three of the strongest hits, opened in this run within 10 s: compact products with `obs` `P<n>`, `variants` (at most 12) and `description` (at most 400 characters). |
<!-- /fields -->

**What the agent sees.** Leads with the price the shop's search or the catalogue gave, labelled as leads, and
the pre-opened products it may cite. A hit's price may differ from the product's current price. In the fixture
below, the shop's search suggests USD 39.00 for the headphones, while the pre-opened product shows USD 42.00 for
the black variant and USD 39.00 for the white one, which is out of stock. Only the pre-opened product can be
cited. The search is also recorded for the run (`RunResult.searches`): shops asked and answered, failure codes
per shop, how many shops were searched in the catalogue, `searched_live` and `older_catalogue` with the reason
(`missing` or `stale`), and the top hits.

### `open`

**Validation.**
- The URL must belong to a directory shop, with or without `www.`. The only exception is the extra hosts a run
  allows for a buyer's own link. Otherwise the result is `OUT_OF_DIRECTORY`.
- A shop that is disabled in the directory returns `SHOP_DISABLED`.
- Then every `SafeWeb` rule applies: HTTPS only, no cart, checkout, account or admin paths, robots.txt, public
  DNS answers only, pacing, request caps and size limits.
- A product the search already received in this run is used as read, with no second request.
- For Shopify, the agent interface (`/api/ucp/mcp`) is tried first. When the shop does not offer it (`HTTP_4XX`,
  `CATALOG_ERROR`, `BAD_ANSWER`, `ROBOTS`, `REDIRECTS`, `NOT_PRODUCT`), the storefront's product JSON is read
  instead.
- For WooCommerce, the Store API is read. Any failure other than `RATE_LIMITED` or `RESTING` falls back to the
  HTML page. A shop that said "slow down" is not asked again through another page.

<!-- fields:open -->
| Field | Type | Meaning |
| --- | --- | --- |
| `obs` | string | `P<n>` for a product, `T<n>` for a page without structured data. |
| `kind` | `product` or `page` | Which of the two shapes follows. |
| `shop`, `shop_id`, `vendor`, `product_type`, `source`, `observed_at` | strings | Product only. `source` names the read: `shopify_catalog`, `shopify_product_js`, `woo_store_api`, `schema_org_jsonld` or `opengraph`. `observed_at` is UTC. |
| `title`, `url` | strings | The product's or page's title and URL. |
| `condition` | string or null | Product only. The condition the shop publishes for the product, if any. |
| `variants` | list | Product only. At most 40: `variant_id`, `title`, `options`, `price` and `compare_at` (Decimal strings or null), `currency`, `available`, `stock_text`, `sku`, `url`, and `condition` when published. |
| `description` | string | Product only. At most 1,500 characters of the shop's description, as data. |
| `extra` | object | Optional, product only. Platform extras the reader kept. |
| `shop_terms` | object | Optional, product only. The shop's delivery and VAT terms, re-read once per run. Only in the contract v1 scope (`scope='total'`). The default listed-price scope leaves it out. |
| `note`, `text` | strings | Page only. "No structured product data; read the text." and the first 3,500 characters of the page text. |
<!-- /fields -->

**What the agent sees.** The shop's own data with money as strings and an observation id it can cite, or an
error code. A price with no value stays null. It is never shown as zero.

### `read`

**Validation.** The same directory scope as `open` (`OUT_OF_DIRECTORY`, `SHOP_DISABLED`) and every `SafeWeb`
rule. Non-string terms are dropped, and at most 8 are used, each at most 80 characters. A JSON response is kept
as text, up to 60,000 characters.

<!-- fields:read -->
| Field | Type | Meaning |
| --- | --- | --- |
| `obs` | string | `T<n>`. |
| `kind` | `page` | |
| `url`, `title` | strings | The final URL after checked redirects, and the page title. |
| `chars` | integer | Length of the page text kept as evidence. |
| `snippets` | list | Passages around each term: `offset`, `term`, `text`, at most 12. |
| `text` | string | Optional. The first 3,500 characters, when no term matched or none were given. |
| `policy_links` | list | Optional, HTML only. Same-site links to shipping, delivery, FAQ, contact, terms and similar pages, at most 15. |
<!-- /fields -->

### `shop_info`

**Validation.** Only the first id in `shop_ids` is used. An id that is not in the directory returns
`unknown_shop`. A failed fact read is reported inside `facts` with its code (for example
`{"source": "home page", "error": "ROBOTS"}`), and the other facts are still returned.

<!-- fields:shop_info -->
| Field | Type | Meaning |
| --- | --- | --- |
| `shop_id`, `name`, `origin`, `platform`, `provenance`, `notes` | strings | The shop's directory entry. |
| `directory_country`, `directory_city` | strings | Where the directory says the shop is. |
| `facts` | list | One entry per source read: `obs` and `data` (Shopify `meta.json`, Technodel's `llm-context`), or `obs`, `delivery_and_store_lines` and `policy_links` (home page), or `source` and `error`. |
<!-- /fields -->

### Error codes

`FetchError` codes come from `app/scout/web.py` (every retailer request), `app/scout/tools.py`,
`app/scout/storefronts.py` and `app/scout/catalog.py`. Tool-level codes are written in lower case. "Agent" is
what the model reads in the tool result. "Next" is what the code does about it.

<!-- error-codes -->
| Code | Raised by | Meaning | Agent sees / next |
| --- | --- | --- | --- |
| `OUT_OF_DIRECTORY` | `open`, `read` | The host is not in the reviewed shop directory, and is not a buyer link allowed for this run. | The code and reason. Nothing is requested. |
| `SHOP_DISABLED` | `open`, `read` | The shop is disabled in the directory. | The code, with the directory's reason. Nothing is requested. |
| `ROBOTS` | `SafeWeb.get`, `catalog_call` | robots.txt does not allow the page, its redirect target, or the agent endpoint. | The code. The page is not read, and no other way is tried. |
| `RATE_LIMITED` | `SafeWeb` | The shop answered HTTP 429 and refused the one retry, or the retry was not allowed (pause over 8 s, or past the deadline). Also raised when robots.txt answered 429 or 5xx: nothing on the host is read until robots.txt is asked again, after 30 s. | The code. The shop is paced at 1-4 s for the rest of the run. Two refused episodes rest it for 10 minutes. |
| `RESTING` | `SafeWeb` | The shop is in its 10-minute rest after repeated "slow down" answers. | The code. Nothing is sent. |
| `DEADLINE` | `SafeWeb` | No time is left before the research deadline for this read. | The code. The loop moves to its final call. |
| `TIMEOUT` | `SafeWeb` | The shop did not answer in time (12 s read, 6 s connect, or less near the deadline). | The code. |
| `NETWORK` | `SafeWeb` | The connection failed. | The code. |
| `DNS` | `SafeWeb` | The host did not resolve. | The code. |
| `NOT_PUBLIC` | `SafeWeb` | A DNS answer was not a public address (defence against DNS rebinding). | The code. Nothing is sent. |
| `BAD_URL` | `SafeWeb` | Not a plain HTTPS URL on port 443, credentials in the URL, encoded slashes, over 2,048 characters, or a catalog call to any path but `/api/ucp/mcp`. | The code. Nothing is sent. |
| `DENIED_PATH` | `SafeWeb` | Cart, checkout, account, login or admin path, or a store action in the query string. Paths are decoded repeatedly before the check. | The code. Nothing is sent. |
| `DENIED` | `catalog_call` | A catalog call other than `tools/list` or a read-only catalog tool. | Never reached from the model, which cannot make catalog calls. |
| `REDIRECTS` | `SafeWeb` | More than 4 redirects, a redirect without a location, or a redirect from the agent endpoint. | The code. |
| `OFF_SITE` | `SafeWeb` | A redirect, or robots.txt, pointed to a different website. | The code. |
| `RUN_CAP` | `SafeWeb` | The run used its request allowance (220 by default). | The code. Nothing more is requested in this run. |
| `HOST_CAP` | `SafeWeb` | This shop used its per-run allowance (40 by default). | The code. |
| `HTTP_4XX` | `SafeWeb` | The shop answered 4xx (other than 429). | The code and the status. |
| `HTTP_5XX` | `SafeWeb` | The shop answered 5xx. | The code and the status. |
| `BOT_CHALLENGE` | `SafeWeb` | The shop answered with a bot challenge. | The code. It is never bypassed. |
| `TOO_LARGE` | `SafeWeb` | The body is over the read limit (3 MB, or a merchant feed's raised limit). | The code. |
| `BAD_ANSWER` | `catalog_call` | The Shopify agent endpoint did not answer with JSON. | The code is never shown to the model: `open` and `search` fall back to the storefront. |
| `CATALOG_ERROR` | `catalog_call`, `ShopifyCatalog` | The agent endpoint refused the call or returned an unusable result. | Fallback to the storefront, as for `BAD_ANSWER`. |
| `NOT_PRODUCT` | `storefronts` | The URL is not a product of that platform, or the shop's answer has no product. | From the Shopify agent interface: `open` reads the product JSON instead. From WooCommerce: `open` reads the HTML page. From the Shopify product JSON: the code. |
| `BAD_JSON` | `storefronts` | The shop's JSON could not be parsed. | The code. |
| `BAD_FEED` | `storefronts` | A merchant feed could not be parsed. | Catalogue refresh only. The previous file is kept. |
| `NO_INDEX` | `ShopSearch` | A shop searched in a local file that has no rows. | Listed under `failed_shops`. |
| `SLOW` | `ShopSearch.search` | A live shop did not answer within the search's wait. | Listed under `failed_shops`. The search does not wait for it. |
| `LEDGER` | catalogue refresh booking | The shared ledger refused or failed to book a catalogue request. | Catalogue refresh only. Never reached in a buyer run. |
| `LEDGER_BUSY` | catalogue refresh booking | The ledger was busy. | Catalogue refresh only. |
| `BUDGET` | catalogue refresh, repair agent | The refresh's or the repair agent's request budget is used up. | Catalogue and repair only. |
| `EVAL_LOCK` | catalogue refresh booking | An evaluation lock is active, so the catalogue is not refreshed. | Catalogue refresh only. |
| `empty_query` | `search` | The query is shorter than two characters. | The code and an example query. |
| `unknown_shop` | `shop_info` | The id is not in the directory. | The code and up to 60 known ids. |
| `unknown tool` | `Tools.run_one` | A tool name outside the four. | Not reachable from the model, whose `ToolCall` schema allows only the four. Kept as a guard. |
| `tool_failure` | `Tools.run_one` | An unexpected exception inside a tool. | The code and the exception type name, never its message. The run continues. |
| `bad_json` | `shop_info` | Technodel's `llm-context` was not JSON. | Reported inside `facts`. |
<!-- /error-codes -->

## The model's reply

The OpenRouter adapter (`app/openrouter.py`) returns a `ModelResult` with a status and a validated `Step`, and
books every call in the shared ledger. The agent (`ScoutAgent.run`) reacts as follows:

| Provider status | Agent |
| --- | --- |
| `completed` | Runs the calls, or checks `final`. |
| `input_too_large` | Shrinks the data to 70% of the allowance and asks again. |
| `budget_denied`, `cancelled` | Stops asking. The ledger refused, or the job was cancelled. |
| anything else (`invalid_output` for invalid JSON, a schema violation or a tool call outside the schema; `timeout`, `malformed_response`, `refused`, `incomplete`, `model_mismatch`, `unknown_usage`, HTTP failures) | Asks once more with the same data. |

If both attempts of a turn fail, research stops. If the run is still within 92 s, the agent makes one final call,
again with one retry. If there is still no `final`, `fallback_final` answers from what was read in this run:

- **Products were read.** Up to four are listed as `near` with condition `unknown`, marked "Not reviewed by the
  assistant". The checker then decides their tier from the shop data, and none can be "exact".
- **Only leads were found.** The leads are listed in the message, with price, stock and fit unverified.
- **Nothing was read.** The message says so.

A `final` the model did produce is still checked by `check_offers`. Its prices and stock come from observations,
claims without an existing observation or quote are dropped or turned into named gaps, and a summary that
mentions an unverified amount is replaced with a deterministic one.

## The catalogue store interface the scout uses

At run time the scout reads the daily catalogue through `ShopSearch` (`app/scout/catalog.py`). It never reads
the catalogue database directly. `ensure_snapshot` calls `catalog_store fetch` to fill the local folder
`var/scout-catalog/`.

**`ShopSearch.ensure_snapshot(run_id=None)`.** It is called once at the start of a CLI or evaluation run and
returns `{"action": "kept" | "fetched" | "failed", ...}` with `reason`, `run_id`, `pinned`, `error`, and the
`shops`, `rows`, `priced` and `runs` counts. It fetches when the folder is empty, when its newest snapshot is
older than the allowed age, or when the local copy was fetched over 20 h ago. A folder fetched for a pinned run
is never replaced behind an evaluation's back. If a pinned run requested with `--catalog-run` cannot be fetched,
it raises and the run stops. A failed fetch of the latest snapshot is reported, and the run goes on with what it
has. Shops without a fresh snapshot are then asked live.

**`CatalogStore.fetch(folder, run_id=None)`** (`app/scout/catalog_store.py`) writes the newest snapshot of
every shop, or every snapshot of one run. It checks each snapshot's SHA-256 before writing, and a mismatch or an
unknown run id raises `StoreError` with the connection string removed. Each file is written to `.json.part` and
then replaced, so a failed write leaves the previous file whole. It returns `{"shops", "rows", "priced", "runs"}`
and writes the manifest `_snapshot.json`:
`{"fetched_by", "written_at", "run_id", "shops": {shop_id: {"run_id", "sha256", "rows", "priced", "fresh", "fetched_at"}}}`.

**Shop file** (`var/scout-catalog/<shop_id>.json`). It holds `shop_id` (which must match the file name),
`origin`, `fetched_at` (UTC ISO 8601) and `rows`. Search uses each row's `title`, `url`, `price_min` or
`price` (a Decimal string, null when missing or zero), `currency`, `available` and `platform`.

**Freshness.** `ShopSearch.freshness(shop)` returns `None` for a fresh snapshot, or one of the values below. A
snapshot is fresh for 36 hours (`CATALOG_MAX_AGE`; `TECHSCOUT_CATALOG_MAX_AGE_HOURS` overrides it).

<!-- freshness -->
| Value | Meaning |
| --- | --- |
| `missing` | The shop has no file in the folder. |
| `stale` | The file is older than the allowed age, or its read time is unknown (a missing or naive `fetched_at`). |
<!-- /freshness -->

**`ShopSearch.search(query, shop_ids=None, deadline=None)`** returns a `SearchReport`:

<!-- fields:SearchReport -->
| Field | Meaning |
| --- | --- |
| `hits` | Ranked `Hit`s: `shop_id`, `shop_name`, `title`, `url`, `price`, `currency`, `available`, `via` (`catalog`, `index:<platform>` or the live reader), `match`. |
| `shops_asked` | Shops in scope. |
| `shops_answered` | Shops that answered, from their catalogue file or live. |
| `failures` | shop_id to error code (a `FetchError` code, `SLOW`, or an exception type name). |
| `seconds` | Wall time of the search. |
| `local_s` | Time spent in local catalogue lookups. |
| `slowest` | The three slowest live shops, with their seconds. |
| `products` | Full products a live shop returned with its answer. `open` uses them without a second request. |
| `sources` | shop_id to `catalog`, `live`, `index` or `local`. |
| `no_fresh` | shop_id to `missing` or `stale`, for shops that had no fresh snapshot. |
<!-- /fields -->

**What the agent and the buyer see.**
- **Snapshot rows are leads only.** A hit found in the catalogue shows the snapshot's price as a lead. Before
  that price can reach an offer, the product is opened live in this run, either by the search's pre-open or by
  `open`. That live read is the observation the checker uses.
- **Snapshot freshness is reported.** The agent sees `searched_live` in the search result.
- **The buyer is told.** Every answer gets a line naming shops searched without a fresh catalogue, added by code:
  "Searched live: no fresh catalogue for X." It is "Searched in an older catalogue..." for `index` shops, and one
  generic line when no shop had a fresh snapshot.
- **The run record keeps it.** `catalog` holds the catalogue run id, each shop's snapshot age and how the shop
  was searched.

## The demo page's API

`app/scout/server.py` binds to 127.0.0.1:8010 and runs one search at a time. It accepts only requests whose
`Host` is on its fixed list, and only POSTs from its own origin.

<!-- fields:RunRequest -->
| Field | Type and limit | Meaning |
| --- | --- | --- |
| `text` | string, 1-1500 characters | The buyer's request, or an answer to the scout's question. |
| `design` | `A`, `C` or null | A is the tool loop (the default for a new search). C is the team. An answer keeps the design of the search that asked. |
| `follows` | string or null, at most 64 characters of `[A-Za-z0-9-]` | The run this text answers. |
<!-- /fields -->

| Request | Success | Refusals (status, `detail`) |
| --- | --- | --- |
| `POST /api/runs` | 200 `{run_id, design, turns}`. The search runs in the background. | 403: unknown host, or cross-origin. 422: schema violation, a new request under 3 characters, an empty answer, an answer that does not stand alone ("yes", "the first one"), or a conversation over 4,000 characters. 409: `follows` is not a finished search that asked a question. 429: another search is running. |
| `GET /api/runs/{run_id}` | `{status: queued, running, done or error, events (last 60), result, error, design, turns, follows}` | 404: unknown run. |
| `GET /api/saved`, `GET /api/saved/{index}` | Saved run records, looked up by position, so no path ever comes from the browser. | 404: unknown index. |

If the runner raises, the run ends with `status: "error"` and a fixed message: "The search could not run
(<ExceptionType>). Check the worker setup." The buyer never sees the exception's text. A model failure is not an
exception: it ends in the honest fallback answer described above, with `status: "done"`.

## State and memory scope

| Scope | What | Where | Ends |
| --- | --- | --- | --- |
| **Per run** | Observations `P<n>` and `T<n>`: URL, UTC time, SHA-256, text, product | `Evidence` in `ScoutAgent.run` | When the run returns. A snapshot of them is written in the run record. |
| | The model's data: request, directory, turns with tool results | `data` in `ScoutAgent.run` | When the run returns |
| | Tool state: products already read, URLs opened, leads for the fallback, search diagnostics, shop terms read once per shop (contract v1 scope only) | `Tools` | When the run returns |
| | Robots.txt rules, per-shop pacing and the 1-4 s slower pace after a "slow down", request counts against the per-shop (40) and per-run (220) caps | `SafeWeb` | When the run returns. Each run gets a new `SafeWeb`. |
| | Model spend: each call reserved, dispatched and settled as a `buyer` job | Shared ledger (durable), summed in `RunResult.spend` (`settled_usd`, `uncertain_usd`) | The ledger keeps it. The agent never reads it back. |
| **Per conversation** | The clarify turn: the buyer's turns, the scout's question and the run each answer follows | `runs` dict in the demo server | When the server process stops. A new search starts a new conversation. |
| | What the scout reads from a conversation: only the buyer's own turns, joined (`buyer_text`). The question stays out, so its words ("used", "Pro Max") are never taken as the buyer's. | The request of the follow-up run | That run. The follow-up is a new run with new evidence. Nothing observed in the first run is reused. |
| **Per process** | A shop's 10-minute rest after two refused "slow down" episodes | `web._SLOWED` | 10 minutes, or the end of the process |
| | Prepared catalogue indexes and word weights | `catalog._INDEXES`, the demo server's `state['weights']` | When a file changes (reloaded on a new mtime), or the end of the process |
| **Per day** | The catalogue snapshot: one file per shop, fresh for 36 h and fetched again after 20 h | `var/scout-catalog/` and the catalogue database (runs kept 7 days, pinned runs and each shop's newest snapshot kept longer) | Replaced by the next daily run. A pinned run stays in place for an evaluation lock. |
| **Never remembered** | Prices, stock or page text from an earlier run, the model's memory of products, earlier conversations, anything about the buyer beyond the request text. No accounts, cookies, addresses or contact details. | | Saved run records (`var/scout-runs/`) are for audit and the page's "saved runs" list only. No run reads them as evidence. |

## The interface the user sees

One search on the demo page, design A, offline: the synthetic Shopify shop "Alpha Shop" and a scripted model. It
is produced by `DemoPageExample` in [`tests/test_scout_interface.py`](../../tests/test_scout_interface.py), which
checks the values quoted here.

The buyer types "New black Sony WH-CH520 headphones". The page posts `{"text": ...}` to `/api/runs` and polls the
run. The model's first turn is one tool call, shown live on the page:

```json
{"kind": "turn", "turn": 1, "notes": "search", "calls": [{"tool": "search", "query": "sony wh-ch520", "shop_ids": ["alpha"]}], "finishing": false}
{"kind": "results", "turn": 1, "results": [{"tool": "search", "target": "sony wh-ch520", "hits": 1, "shops": 1}]}
```

The page prints this as `search "sony wh-ch520": 1 leads from 1 shops`. The tool result the model read next turn
(shortened) shows the lead next to the product opened in this run:

```json
{"call": {"tool": "search", "query": "sony wh-ch520", "shop_ids": ["alpha"]},
 "result": {"query": "sony wh-ch520", "shops_answered": 1, "shops_asked": 1, "failed_shops": [],
            "searched_live": ["alpha"],
            "hits": [{"shop": "Alpha Shop", "title": "Sony WH-CH520 Wireless Headphones", "price": "39.00",
                      "cur": "USD", "in_stock": true, "url": "https://alpha.example/products/sony-ch520"}],
            "note": "Leads only. The best matches are already opened below (details); open others if needed.",
            "details": [{"obs": "P1", "shop": "Alpha Shop", "title": "Sony WH-CH520 Wireless Headphones",
                         "source": "shopify_product_js",
                         "variants": [{"variant_id": "11", "title": "Black / Brand New", "price": "42.00", "currency": "USD", "available": true, "sku": "CH520-B"},
                                      {"variant_id": "12", "title": "White / Brand New", "price": "39.00", "currency": "USD", "available": false, "sku": "CH520-W"}]}]}}
```

On its second turn, the model proposes the black variant of `P1`. The checker confirms it from `P1`, and the page
shows the summary and one card:

```text
Summary of the checked offers
Alpha Shop has the black pair at USD 42.00.
Prices are the listed prices, before VAT and delivery.
Searched live: no fresh catalogue was available.

Best matches
  Alpha Shop - Sony WH-CH520 Wireless Headphones - Black / Brand New        USD 42.00
                                                       listed price, before VAT and delivery
  [Fully checked] [In stock online] [New (stated by shop)] [Exact match]
  Open at Alpha Shop - Alpha Shop: Lebanese shop in the reviewed directory (shop metadata: Beirut, LB)
  - read 2026-11-28T10:00:00+00:00 (shopify_product_js)
```

The heading reads "Summary of the checked offers" only when the code replaced the model's summary or answered
with the fallback. Otherwise it is "Assistant's summary - the offer cards below are the checked facts". Each card
names the read it rests on (its time and source).

## Tested at the interface

Both tests drive the demo page's own endpoint (`POST /api/runs`, then `GET /api/runs/{id}` until done), with the
real agent loop and checker, synthetic shops over a mock transport, and no network. They are in
[`tests/test_scout_interface.py`](../../tests/test_scout_interface.py) and run in the normal suite. Neither needed
a change to scout code.

**Test 1, malformed model response** (`MalformedModelResponse`). The real OpenRouter adapter runs over a fake
wire, booking in a fixture ledger. The four cases follow the #272 Sonnet C failures (E08, E11, E17, E20):

- **The model answers with text that is not JSON on every call.** Each turn is asked twice. The buyer gets a
  finished run (`done`, not `error`) with a plain message saying no checked listing could be shown, and no offer
  card.
- **A schema-violating tool call (`"tool": "buy"`), then valid replies.** The first answer is rejected
  (`invalid_output`), the retry completes, and the buyer gets the verified offer.
- **Malformed replies after products were read.** The buyer sees those products as unreviewed close alternatives.
  None is "best", "exact" or fully checked.
- **Valid JSON citing an observation that does not exist, with an invented price.** The offer is dropped and the
  invented amount never reaches the buyer.

**Test 2, stale state** (`StaleCatalogueState`). The shop's catalogue snapshot says USD 99.00. The live product
says USD 42.00.

- **The snapshot is 40 h old.** The shop is asked live, the answer says it searched live, and the card shows
  the price read in this run.
- **The snapshot is fresh but its price is out of date.** The card shows USD 42.00 with its live read time.
- **The live product page no longer answers.** The model's offer at the snapshot price is not confirmed. The
  buyer sees no offer card and no USD 99.

**After the #289 lock:**
- Show both tests once by hand on the running demo page, with screenshots. That needs the demo page started with
  a scripted model and synthetic shops. A live run is not used for this, to keep the evaluation untouched.
- Make any code fix the tests point to. No bug was found by these tests while writing them.

One wording issue is noted for later: the fallback message says "could not finish its review in time" even
when the cause was a malformed model reply rather than time.

## Limitations

- The contract test checks names, codes and field lists. It cannot check that every sentence of prose here is
  right. The prose was written from the code at the commit of this page.
- The model-status table describes how `ScoutAgent.run` branches. The provider's full status list belongs to
  `app/openrouter.py` and is not repeated here.
- Design C (the team, `app/scout/pipeline.py`) uses the same readers, evidence and checker but its own roles and
  schemas. This page covers design A's tool contracts, which are the scout's tools.
