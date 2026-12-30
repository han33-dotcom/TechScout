# Tools, state and interface

The contracts of the [Agentic engine](../app/agentic/README.md): the tools the model can call, the limits and checks
code puts around them, the two shop tools behind them (`app/scout/tools.py`), the daily catalogue the search reads
(`app/scout/catalog.py`, `app/scout/catalog_store.py`), what state lives for how long, and how it was tested at the
interface. The page's own API is in [scout-demo-api.md](scout-demo-api.md).

[`tests/test_tool_contracts.py`](../tests/test_tool_contracts.py) and
[`tests/test_agentic_contracts.py`](../tests/test_agentic_contracts.py) check this page against the code, so it cannot
drift: tool names and parameters, the fields of a pick, every error code, the result fields, the freshness values and
the limits quoted here. A tool, an error code or a result field added in code without a row here fails the suite, and
so does a row here with nothing behind it in code. Everything here comes from code and offline fixtures.

The first engine's tools and its hand-run interface tests (issue [#386](https://github.com/han33-dotcom/TechScout/issues/386)) are in this page's version at
[`v1.0-course`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/tool-contracts.md).

## The Agentic engine's tools

The model runs the whole turn with the tools below and answers with `final_answer`; code then checks what it wrote.
Code: `app/agentic/agent.py` (`FUNCTIONS`, `Box`, `run_turn`), `verify.py`, `listing.py`, `lebtech.py`, and
`app/scout/agentic_turns.py` for the page.

### How a tool call works

The model gets the tool list as OpenRouter function tools (`agent.TOOLS`) and may call several at once. Code runs
the calls of one reply together, six threads at most, and sends each result back as a `tool` message.

- A result is JSON, cut to 8,000 characters (`MAX_TOOL_CHARS`).
- Arguments that are not valid JSON give `{"error": "arguments are not valid JSON"}`.
- A tool that raises gives `{"error": "tool_failure", "reason": <exception type>}`. The page's text never goes into
  an error.
- A name the code does not know gives `{"error": "unknown tool"}`.
- None of these end the turn. The model reads the error and goes on.
- A reply with no tool call gets "[From code] Answer only by calling final_answer." and the loop goes on.
- To stay under 150,000 characters of prompt (`MAX_PROMPT_CHARS`), the oldest tool results are cut to 600
  characters first.

### The tools

<!-- agentic-tools -->
| Tool | Required | Optional | Returns | Errors |
| --- | --- | --- | --- | --- |
| `update_list` | `changes` | | `results` (per change: `field`, `applied`, `reason`) and the new `list`. Each change has `field` (one of `listing.FIELDS`), `op` (`set`, `add`, `remove`, or `undo`, which restores the field's value from before its last change), `value` and `quote`. At most 10 changes a call. | A change is refused, with its reason, when its quote is not in the buyer's current message word for word, a number in the value is not in the quote, the amount is in Lebanese pounds (never converted), the field or condition is unknown, or the text is too long. The list is unchanged for that change. |
| `search_catalogue` | `query` | | The catalogue search of the reviewed shops ([`Tools.search`](#toolssearch)): `hits` with shop, title, price, stock and URL, as leads. The pre-opened `details` are removed, so every page is opened with `open_page`. | `empty_query` for a query under 2 characters. Shops that fail are listed in `failed_shops`. |
| `search_lebtech` | `query` | `category`, `max_price_usd` | LebTech's `search_products`, market `LB`: `source`, `result` (text, at most 7,000 characters), `cut`. Leads only. | `write a short product query`, `category must be one of ...`, `lebtech_unavailable` (with the exception type), `lebtech_error`, `lebtech_tool_error`. Over the turn's LebTech limit: `LebTech limit reached for this turn`. |
| `get_product_prices` | `product` | | LebTech: every shop with this exact product in stock, cheapest first, with each shop's own link. Same shape as `search_lebtech`. | As `search_lebtech`. |
| `cheapest_in_category` | `category` | `max_price_usd`, `brand` | LebTech: the cheapest products in stock in a category. Same shape. | As `search_lebtech`. |
| `price_history` | `product` | | LebTech: about 90 days of a product's lowest price. Same shape. | As `search_lebtech`. |
| `web_search` | `query` | | One separate call to the same model with OpenRouter's web search tool: `text` (at most 4,000 characters), up to 10 `sources` (URL and title) and a note that these are leads. | `empty query` under 3 characters. Over the limit: `web search limit reached for this turn`. |
| `open_page` | `url` | | Reads the page now ([`Tools.open`](#toolsopen)): `url`, `shop`, `reviewed_shop`, `read_at` (UTC), `title`, up to 12 `variants` (price and currency), `available`, `conditions`, `vat_included_on_page`, `text` (the first 5,000 characters) and a `note` when the text was cut. | `give a full https:// product URL`; a comparison site (LebTech and others in `verify.NOT_SHOPS`) is refused; the reader's error codes (see [Error codes](#error-codes)) with their fixed reason; `not_read`. A seller outside the directory is opened once, for that page only, and marked `reviewed_shop: false`. |
| `open_pages` | `urls` | | `pages`: the `open_page` result of each URL, at most 6, read together. | Per page, as `open_page`. |
| `compare` | `urls` | | `rows`, at most 6. A page opened in this turn gives its facts (`opened_this_turn: true`). A card shown earlier gives the card with `opened_this_turn: false` and "open_page it again before claiming anything new". | Per row: `not opened in this turn and not on screen`. |
| `final_answer` | `message`, `picks` | `alternatives`, `unverified`, `question` | Not a tool result: the draft for the buyer. Code checks it (below). If it fails, the model gets `accepted: false`, the `problems` and how many checks are left. | `final_answer arguments are not valid JSON`; `final_answer needs "message" (text) and "picks" (a list)`; one problem per failed rule. |
<!-- /agentic-tools -->

A pick, and an alternative, is an object with these fields (`final_answer` in `FUNCTIONS`). An alternative also needs
`why`. An entry in `unverified` needs only `url` (and may give `title` and `shop`); it is shown with its link, never
with facts.

<!-- agentic-fields:pick -->
| Field | Required | Meaning |
| --- | --- | --- |
| `url` | yes | The shop's own product page, opened in this turn. |
| `title` | yes | The product's name. |
| `price` | yes | The price as the page states it, as text. |
| `currency` | yes | `USD` or `LBP`. |
| `stock` | yes | `in_stock` or `not_stated`. |
| `condition` | yes | `new`, `used`, `refurbished`, `open_box` or `not_stated`. |
| `quotes` | yes | Each with `claim` (`price`, `stock`, `condition`, `spec`) and `text` copied exactly from the page. |
<!-- /agentic-fields -->

### Limits code enforces in one turn

<!-- agentic-limits -->
| Limit | Value | What happens |
| --- | --- | --- |
| Time | 120 s a turn (`TURN_SECONDS`); answer at 75 s (`SOFT_SECONDS`) | After 75 s code tells the model to stop using tools and forces `final_answer`. With under 5 s left the turn ends as `timeout`. |
| Tool calls | 20 a turn (`MAX_TOOL_CALLS`) | Later calls get `no more tool calls in this turn: call final_answer`, and `final_answer` is forced. `final_answer` is not counted. |
| Web searches | 2 a turn (`MAX_WEB_SEARCHES`) | A third gets `web search limit reached for this turn`. |
| LebTech calls | 6 a turn (`MAX_LEBTECH`) | A seventh gets `LebTech limit reached for this turn`. LebTech calls are also spaced 2.1 s apart, and an answer is kept for an hour. |
| Checks of the draft | 3 a turn (`ROUNDS`) | After the third check, the picks and alternatives that still fail are dropped. |
| Model money | USD 0.80 a turn (`TURN_USD`), soft | Once the turn has spent that, `final_answer` is forced. |
| Ledger holds | USD 0.40 per model call (`MODEL_HOLD_USD`), USD 0.70 per web search (`WEB_HOLD_USD`) | Each paid call is held in the shared ledger before it is sent and settled at OpenRouter's reported cost. An unknown cost keeps its whole hold. A ledger refusal ends the turn (`StopRun`). |
| The turn's allowance | What the conversation API reserved (at most USD 1.00 a search turn, within USD 1.50 a conversation) | A call never holds more than what is left. With under USD 0.05 left (`MIN_HOLD_USD`), no more paid calls: the turn ends (`StopRun`). |
| Model output | 8,000 tokens a call (`MAX_OUTPUT`) | |
<!-- /agentic-limits -->

The model is `openai/gpt-6.2-sol` at medium effort, only from the provider `openai`, with no fallback and
`data_collection: deny`.

### What `verify.py` checks in the draft

Code checks every `final_answer`, with no model. A pick fails when:

- its page was not opened in this turn (an earlier turn's read does not count), or it is a comparison site's page;
- a quote is not on that page, word for word (case, spacing, quotes and dashes aside);
- its price is not within 1% of a price the page states (`verify.page_prices`). A price that passes is replaced by the
  page's own (`verify.settle`), which is what the budget is compared with and what the card shows;
- its price is over the buyer's hard maximum (`max_usd`), or it is in Lebanese pounds against a dollar maximum;
- it says `in_stock` without the page saying so to a visitor (hidden text, a question or a help section is no proof), or
  the page says out of stock;
- it says `new` without the product's own data saying so, or the page marks it used, refurbished or open box;
- it is used, refurbished or open box and the list is new only;
- the buyer set it aside (`rejected`);
- the seller is outside the directory and its page shows no sign it sells in Lebanon (+961, a Lebanese place or a
  `.lb` site).

An alternative is checked the same way, except it may be over the maximum, used, or another model. It must give `why`.
The message fails when it mentions VAT, states a dollar amount that is not a checked price or one the buyer used, links
a product that is neither a pick nor unverified, states a number with a unit that no page opened in this turn gives for that unit,
calls an offer the cheapest when a checked one is cheaper, or calls a pick new when its checked condition is not.

**On failure.** The problems go back to the model as the result of its `final_answer` call, with "Fix these and call
final_answer again (N checks left)." After the third check (`ROUNDS`), what still fails is dropped
(`verify.strip_failed`). If the message itself failed, code replaces it with a fixed sentence: "Here is what I could
check on the shop pages." when picks are left, else "I could not confirm a suitable offer on the shop pages I
checked." Code writes each offer line itself, with "VAT included, as the page says" only when the page says so.

A draft whose `message` is missing counts every pick and alternative as failed, so none reaches the buyer unchecked. When
`message` is a number, or `picks` is not a list, the turn fails and the buyer gets the retry notice.

### How a turn ends

| Turn status | When | What the buyer sees |
| --- | --- | --- |
| `ok` | `final_answer` passed, or the third check ended | The reply, the cards, an optional question and the list line. |
| `timeout` | Under 5 s of the 120 s left | The notice "The search couldn't finish just now. Try again." with a retry. |
| `model_error` | A model call raised (network, HTTP status, timeout) | The same notice. |
| `malformed` | The model's reply has no single choice with a message, or `final_answer` was never valid JSON | The same notice. |
| `stopped` | The buyer pressed Stop: checked before and after every model call and before each tool | The notice "Stopped. Nothing more will be read for this message." |
| `StopRun` | The ledger refused a hold, or the turn's allowance ran out | The retry notice. |

Every turn that ends without an answer keeps its spend: the turn reports what it spent (holds of unknown cost at their whole amount), never zero.
Such a turn saves no state, so the next message starts from the last good turn.

### State and memory scope

| Scope | What | Where | Ends |
| --- | --- | --- | --- |
| **Per turn** | Pages opened in this turn (`Box.pages`: URL, shop, `read_at`, text, prices, stock, conditions) | Memory, in `Box` | When the turn ends. Only these pages can back a pick. |
| | Tool call, web search and LebTech counters; the money spent; the number of checks | `run_turn`, `Meter` | When the turn ends. |
| | The reader's state: `Tools`, `Evidence`, the `SafeWeb` with robots rules, per-shop pacing, and the per-shop (40) and per-run (220) request caps | A new `Tools` per turn; `shop_access()` per turn | When the turn ends. |
| **Per conversation** | The buyer's list (`subject`, `exact_model`, `use`, `max_usd`, `target_usd`, `condition`, `needs`, `rejected`), each change with its turn and the buyer's quote | `agentic` on each reply (role `scout`), in the conversation file | 30 days after the last change, like any conversation. The newest reply that holds `agentic` is read back (`saved_state`). |
| | The cards on screen (the last reply's) and every offer shown (the newest 40), with turn, number, price, shop and `read_at` | `agentic.cards`, `agentic.shown` | The same. They are references for "the second one" and `compare`, never evidence: a pick needs its page opened again. |
| | Earlier buyer messages and replies, the newest 8 turns (`MAX_HISTORY_TURNS`) | `agentic_reply` on each reply; sent as chat history | The same. |
| | The page's cards (`offers`): the current ones and the earlier ones, marked `earlier` | The conversation file | The same. |
| **Per process** | LebTech's spacing and result cache (one client per process) | `AgenticTurns.lebtech()` | A cached answer after an hour; the rest at the end of the process. |
| **Sent to the model each turn** | The list without quotes, the newest 20 offers shown, the cards on screen, the UTC time, marked "From code, not the buyer" | The last user message | That turn. |
| **Never remembered** | A page read in an earlier turn as evidence, LebTech or web results as facts, one conversation in another, anything about the buyer beyond what they typed | | |

## The shop tools behind them

`app/scout/tools.py`. One `Tools` serves one turn. Everything it reads becomes an observation (`app/scout/evidence.py`)
with the URL actually read, the UTC read time and the SHA-256 of the response: `P<n>` for a product, `T<n>` for a page
without structured data.

### `Tools.search`

`search_catalogue` calls it, and removes `details` from what the model gets.

**Validation.** The query has its whitespace collapsed and is cut to 120 characters. A query shorter than two
characters returns `empty_query` and no request is sent. Trial shops and disabled shops are never searched.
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
| `failed_shops` | list of shop ids | Shops that failed. |
| `seconds` | number | Time the search took. |
| `searched_live` | list of shop ids | Optional. Shops asked live because they had no fresh catalogue snapshot. |
| `hits` | list | Leads: `shop`, `title`, `price` (Decimal string or null), `cur`, `in_stock`, `url`. |
| `note` | string | "Leads only..." A hit's price is never evidence. |
| `details` | list | Up to three of the strongest hits, opened in this run within 10 s: compact products with `obs` `P<n>`, `variants` (at most 12) and `description` (at most 400 characters). |
<!-- /fields -->

A hit's price is a lead: the shop's page may state another one, and only an opened page can back a pick.

### `Tools.open`

`open_page` and `open_pages` call it.

**Validation.**
- The URL must belong to a live directory shop, with or without `www.`. For a seller outside the directory the engine
  first calls `Tools.allow_link`, which allows one open of that page
  ([#368](https://github.com/han33-dotcom/TechScout/issues/368)). The open uses up the allowance whether it works or not. Afterwards the same page, in its
  normal form (https, the host as the network sees it, no default port or fragment, the query as written), returns the
  same observation with no request. Anything else on that site (another page, another query string, the page again after
  a failed read) is `OUT_OF_DIRECTORY`.
- A shop that is in the directory but not live (disabled, or still on its admission trial) returns `SHOP_DISABLED`,
  with nothing requested.
- Then every `SafeWeb` rule applies: HTTPS only, no cart, checkout, account or admin paths, robots.txt, public
  DNS answers only, pacing, request caps and size limits.
- A product the search already received in this run is used as read, with no second request.
- A URL already opened in this run (by the search's pre-open or an earlier `open`) returns the same
  observation and a `note` saying so, with no new request. Two opens of one URL at once read it once ([#409](https://github.com/han33-dotcom/TechScout/issues/409)).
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
| `shop_terms` | object | Optional, product only. The shop's delivery and VAT terms, re-read once per run. The engine switches it off (`attach_terms = False`). |
| `note`, `text` | strings | Page only. "No structured product data; read the text." and the first 3,500 characters of the page text. A repeat open of a URL already read in this run (product or page) returns the same observation, and its `note` says nothing was requested again ([#409](https://github.com/han33-dotcom/TechScout/issues/409)). |
<!-- /fields -->

A price with no value stays null. It is never shown as zero.

### Error codes

`FetchError` codes come from `app/scout/web.py` (every retailer request), `app/scout/tools.py`,
`app/scout/storefronts.py` and `app/scout/catalog.py`. Tool-level codes are written in lower case. The last column says what the
model reads in the tool result, or what the code does about it.

<!-- error-codes -->
| Code | Raised by | Meaning | Agent sees / next |
| --- | --- | --- | --- |
| `OUT_OF_DIRECTORY` | `Tools.open` | The host is not in the reviewed shop directory, and the URL is not the one page `allow_link` admitted ([#368](https://github.com/han33-dotcom/TechScout/issues/368)). | The code and reason. Nothing is requested. |
| `SHOP_DISABLED` | `Tools.open` | The shop is in the directory but not live: disabled, or still on its admission trial. | The code, with the directory's reason. Nothing is requested. |
| `ROBOTS` | `SafeWeb.get`, `catalog_call` | robots.txt does not allow the page, its redirect target, or the agent endpoint. | The code. The page is not read, and no other way is tried. |
| `RATE_LIMITED` | `SafeWeb` | The shop answered HTTP 429 and refused the one retry, or the retry was not allowed (pause over 8 s, or past the deadline). Also raised when robots.txt answered 429 or 5xx: nothing on the host is read until robots.txt is asked again, after 30 s. | The code. The shop is paced at 1-4 s for the rest of the run. Two refused episodes rest it for 10 minutes. |
| `RESTING` | `SafeWeb` | The shop is in its 10-minute rest after repeated "slow down" answers. | The code. Nothing is sent. |
| `DEADLINE` | `SafeWeb` | No time is left before the research deadline for this read. | The code. |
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
| `BAD_ANSWER` | `catalog_call` | The Shopify agent endpoint did not answer with JSON. | The code is never shown to the model: `Tools.open` and `Tools.search` fall back to the storefront. |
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
| `empty_query` | `Tools.search` | The query is shorter than two characters. | The code and an example query. |
<!-- /error-codes -->

## The catalogue the search reads

At run time the engine reads the daily catalogue through `ShopSearch` (`app/scout/catalog.py`). It never reads
the catalogue database directly. `ensure_snapshot` calls `catalog_store fetch` to fill the local folder
`var/scout-catalog/`.

**`ShopSearch.ensure_snapshot(run_id=None)`.** The page calls it at start-up and before each turn. It
returns `{"action": "kept" | "fetched" | "failed", ...}` with `reason`, `run_id`, `pinned`, `error`, and the
`shops`, `rows`, `priced` and `runs` counts. It fetches when the folder is empty, when its newest snapshot is
older than the allowed age, or when the local copy was fetched over 20 h ago. A folder fetched for a pinned run
is never replaced behind an evaluation's back. If a requested pinned run cannot be fetched,
it raises. A failed fetch of the latest snapshot is reported, and the run goes on with what it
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

Snapshot rows are leads only: a hit found in the catalogue shows the snapshot's price, and the product's page is read
in this turn before the price can reach a card.

## Tested at the interface

[`tests/test_agentic_interface.py`](../tests/test_agentic_interface.py) drives the page's conversation API on an app
that `create_app` builds. The turn runner, its `Meter`, the loop, the checker, the reader and the catalogue search are
real. Alpha Shop is synthetic (mock transport, a local catalogue snapshot).
Only the model's HTTP reply, the ledger hold and LebTech are faked. The snapshot says USD 99.00; the live product says
USD 42.00.

- **Malformed model output.** A call to an unknown tool and a `final_answer` that is not valid JSON both go back to the
  model; its next answer is checked and shown at USD 42.00 with its read time. A `final_answer` whose `message` is a
  number in all three checks ends in the retry notice, no card and no saved state, with its four calls counted. The
  next message in the same conversation gets a checked card.
- **Stale state.** A pick at the catalogue's USD 99.00 is refused ("not a price this page states"); the corrected card
  shows USD 42.00 and the page's read time. A pick kept at USD 99.00 is dropped and its "$99" sentence replaced. A
  product gone from the shop since the snapshot is not offered. A card from an earlier turn is not offered again
  without a new read in this turn.
- **A quote on no page opened this turn** is refused, and the pick is dropped after three checks.
- **A pick over the buyer's hard maximum** ("up to $40", USD 42.00) is refused. Moved to `alternatives` it is shown
  only as an alternative, labelled "over your budget". Kept as a pick it is dropped.
- Each test also checks the saved conversation and that every model call was held and settled in the fake ledger.

## Limitations

- The contract tests check names, codes, field lists and limits. They cannot check that every sentence of prose here is
  right. The rules of `verify.py` are covered by `tests/test_agentic_checks.py`, `tests/test_agentic_experiment.py` and
  the interface tests.
