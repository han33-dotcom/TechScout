# Scout agent

> **History.** This describes Scout, our first engine. Its code left `main` on 29 Dec 2026 and is at the
> [`v1.0-course`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/app/scout) tag; the engine in use is the [Agentic engine](../app/engine/README.md).

Scout is TechScout's buyer search engine. It replaced the Rules controller and the Shopping agent, which are retired ([design history](design-history.md)). An LLM plans and judges. Code retrieves shop data, checks every claim and does the money. It reaches about 35 Lebanese shops through the public endpoints they already publish and answers in about one minute.

This document explains why it exists, how it works, what code still enforces, and how to run and evaluate it.

## Why: what was stopping useful answers

A fresh analysis of main, the frozen-20 receipts and Hasan's `test/two-agent` and `scratch` branches found five causes. They are ranked by how many answers they cost.

| Cause | Mechanism on main | Evidence |
| --- | --- | --- |
| 1. Reach and retrieval | Only 5 shops had product-read capability. Leads at other Lebanese shops went to background onboarding and were never read during the run. The WooCommerce Store API already returned price, stock and attributes, but the code kept only the links. It then re-read HTML that real pages could not satisfy. | 46 inspect actions in the 26 Nov frozen-20 run: 34 out of scope or unconfigured, 7 reader rejections, 3 ok. "No matching SKU on the current listing" appeared 210 times in the 230-trial study. |
| 2. Rigid perception | A regex parser turned the buyer's words into a model string. The model check was exact string equality. All-or-nothing per-shop readers returned nothing for out-of-stock or multi-variant pages. | 7 of 20 prompts produced broken model strings and 15 of 20 got permanent "unresolved constraints". Frozen-20 B11: the exact iPad at Technodel, USD 475 and in stock, was rejected because the parsed model was "iPad". |
| 3. A blind agent | The LLM picked an index from a menu built by code. It could only reorder code-generated search words and never saw page text. | `app/shopping_agent.py`: `Decision.action_index`, `public_search_terms`. In the 230-trial study, fixed rules, the single agent and the full controller scored the same (0 priced matches). Changing who decides changed nothing, because every arm shared the same readers and gates. |
| 4. An answer bar no code path could meet | "Recommendable" needed item-bound tax, shipping and purchasability facts that Lebanese pages publish as shop-wide prose, if at all. | One verified delivered total ever (ITWorks audio). On `test/two-agent`, `Selection.partial` hard-codes `delivery-unchecked`, so none of its 18 receipt files reached `complete`. |
| 5. Slow, fragile mechanics | Firecrawl raw-HTML transfers took 45-171 s per page. A failed re-read erased a partial already shown, and one failed model call ended the run. | Frozen-20 B31: a matching USD 1,448 laptop was on screen at 36 s and gone at 45 s. On the Two-agent branch, blind H111 comparisons took 180-293 s. |

So the hypothesis that the project relied too much on fixed deterministic rules is half right:

- **Right:** reading the request, matching identity, judging features and writing queries were rigid code. That work belongs to the model.
- **Wrong:** the money, evidence and honesty rules are not what killed answers. They produced zero misleading claims and should stay in code. The biggest single loss was retrieval reach and speed, and more agency alone does not fix that. Hasan's most agentic branch still had zero complete answers.

## How it works

```text
buyer text ─▶ LLM turn ─▶ tools (parallel) ─▶ observations P1.., T1.. ─▶ LLM turn ─▶ ... ─▶ final offers
                                                                                            │
                                         code verifier (app/scout/verify.py) ◀──────────────┘
                                                      │
                                 checked offer cards: best / alternative / unavailable / excluded
```

**The model** (`app/scout/agent.py`, the pinned OpenRouter route from `var/inference.json`) reads the buyer's own words. Each turn it either issues up to six tool calls, which run in parallel, or finishes with proposed offers. It decides:
- what the request means;
- which real models fit a "help me choose" request;
- when a configuration does not exist;
- which queries to send and which products to open;
- whether a listing is the same product;
- which delivery rule applies;
- what to tell the buyer.

**Prompt layout** ([#412](https://github.com/han33-dotcom/TechScout/issues/412)): each call sends the fixed system prompt, then one user message whose keys go from fixed to
per-run: `directory` and `limits` (the same in every run), then `request`, then the growing `turns`, and `now` last.
Keep that order when adding content. The route caches prompt prefixes only at message ends, so inside this one user
message nothing past the system prompt is reused between calls today; see
[acceptance/scout/caching-412](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/caching-412/README.md).

**Appended messages** ([#412](https://github.com/han33-dotcom/TechScout/issues/412), off by default): with `TECHSCOUT_SCOUT_MESSAGES=append` (`RunConfig.append_messages`) the
first call's user message stays exactly as it was sent and each later call adds one user message holding the new turn
and that call's `now`, so a call's whole request is the start of the next one and the route can read it from its
cache. Rules that keep it so:
- Earlier messages are never edited. Each keeps the `now` block it was sent with; the newest `now` is the last one.
- Only a completed call's message is kept. A retry rebuilds the last message.
- The short answer call after a timeout is always one message.

One thing still edits earlier messages: `_shrink`. When a run reaches its size allowance it shortens old turns, oldest
first, in up to three steps each. A shortened turn's message changes, so the calls after it reuse the cache only up to
the message before it. Long runs therefore save less than short ones. `_shrink` was left as it is: changing what it
shortens would change what the model is shown.

The words sent are the same either way, and the first call of a run is identical to the byte. A run sent this way
says so in its record (`messages: "append"`, and `model_calls[].messages` with each call's number of user messages);
a run with one message has neither key. It covers every run of the loop, including the searches and multi-step runs
of a conversation. Unset the variable to go back: nothing else changes.

Measured on the development requests on 3 Dec (each request both ways, twice, 32 runs): 44.3% less settled spend
with the same number of model calls, 65.0% of later calls' input read from the cache against 18.8%, the same status in
15 of 16 pairs and no fallback or timeout either way. It is switched on for the hosted TechScout page
([hosted demo](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/hosted-demo.md#appended-messages-switch-and-roll-back)) and off everywhere else. Figures, method and
what was not measured: the follow-up section of the same write-up.

**The tools** (`app/scout/tools.py`) are free direct reads:

| Tool | What it does |
| --- | --- |
| `search` | Searches every directory shop at once, catalogue-first ([#305](https://github.com/han33-dotcom/TechScout/issues/305), below): a shop with a fresh daily-catalogue snapshot is searched in that file with no request; the others are asked live through the Shopify catalog interface (below) or the WooCommerce Store API, or searched in their older catalogue file when robots.txt forbids live search or the shop has no live search. It pre-opens the three strongest hits. Typical time is 3-6 s for about 35 shops when they are asked live. |
| `open` | Reads one product from the shop's own data. A Shopify product that came back with a search answer is used as read, with no second request; otherwise it is looked up through the same interface. The WooCommerce Store API gives variations with prices in minor units. Other shops are read through schema.org JSON-LD. Each read becomes an observation `P<n>` with URL, UTC time and SHA-256. |
| `read` | Reads a policy, FAQ, contact or product page, with search terms. Returns `T<n>`. |
| `shop_info` | The shop's published location (Shopify `meta.json` gives country and city), home-page delivery lines and policy links. |

**Price scope (buyer contract v2, 28 November).** The scout reports the shop's listed price, before
VAT and delivery, and says so in every answer. The checker (`check_offers`, listed scope by default)
no longer reads or requires a delivery fee or a VAT statement. An exact, in-stock offer with a price
read in the current run counts as verified when its condition is evidenced new, or not stated (the
answer then says the shop does not state it), or other than new for a buyer who accepted that. The
contract v1 rule (a delivered total) remains only as `scope='total'`, which no entry point uses; the
shop-terms job below belongs to it.

**Shopify shops** are read through the agent interface they publish. Their `robots.txt` and
`/agents.md` point agents to a catalog interface at `/api/ucp/mcp` (UCP over MCP) and throttle agents
on the storefront's own JSON endpoints: on 29 November every Shopify shop answered HTTP 429 to
`/products/<handle>.js`, even one request at a time. One `search_catalog` call returns the matching
products with every variant's price, stock, SKU and options. `SafeWeb.catalog_call` is the only
request the scout sends that is not a GET. It accepts only that path, `tools/list` and the read-only
catalog tools; cart, checkout and order tools cannot be called. Each call names the public profile
`config/ucp-agent-profile.json`, which declares catalog search and lookup only. It must be served as
JSON, so it is read through the jsDelivr mirror of this repository (`TECHSCOUT_UCP_PROFILE_URL`
overrides the address). A shop that does not offer the interface is read through the storefront as
before; a shop that answers "slow down" is not asked another way.

**"Slow down" (HTTP 429).** `SafeWeb` answers a 429 by waiting and asking once more, for every read and
catalog call in both designs: the pause is the shop's `Retry-After` when it sends one, otherwise 2 s, and
there is no retry when the shop asks for more than 8 s or the pause would pass the run's deadline. The shop
is then asked at a slower pace for the rest of the run (at least 1 s between requests, doubling on each
further refusal up to 4 s); other shops keep their pace. Only a refused retry is remembered: two such
episodes rest the shop for ten minutes. Retries count against the per-shop and per-run allowances. In the
first evaluation ([#272](https://github.com/han33-dotcom/TechScout/issues/272); before this rule and before the agent interface was used), about 40% of page opens failed
with a 429, mostly on Shopify shops right after the search had queried them.

**The seller catalogue** (`app/scout/catalog_refresh.py`, [#303](https://github.com/han33-dotcom/TechScout/issues/303)) gives every enabled shop priced rows in
`var/scout-catalog/<shop_id>.json`. The file format and the one-JSON-line-per-shop report are the contract
the daily job ([#304](https://github.com/han33-dotcom/TechScout/issues/304)) builds on; it is posted on [#304](https://github.com/han33-dotcom/TechScout/issues/304). Each shop is read from its own public data:

| Shop | Read | Rows |
| --- | --- | --- |
| Shopify | `/products.json`, 250 a page, until an empty page (200-page safety cap) | `source: products_json` |
| WooCommerce | Store API listing, 100 a page, until a short page (200-page cap) | `source: store_api` |
| Registered merchant feed (Technodel) | the feed, up to 400 MB, parsed item by item | `source: feed` |
| Other HTML shops | product URLs from the sitemaps (electronics only, judged from URL words), then each product page through `product_from_html` | `source: page`, with `page_sha256` |

- Prices are Decimal strings; zero, missing and unparsable prices stay null. Condition is recorded as the
  shop states it and is null when the shop does not state it.
- A feed that cannot be read is reported as `failed` and the previous file is kept. Before [#303](https://github.com/han33-dotcom/TechScout/issues/303) the
  Technodel feed was larger than the 40 MB read limit and the refresh fell back to the sitemap without
  saying so.
- `refresh --catch-up` reads every page once. Daily mode (the default) reads URLs that are new or whose
  sitemap `lastmod` changed since the previous file, then pages never read, then the oldest seventh of the
  rest, within 3,000 page reads per shop. The JSON listings are read in full in both modes. Rows that were
  not read again keep their old `read_at`; URLs that left a fully read sitemap, or answer 404, are dropped.
- **The nightly run only refreshes** ([#538](https://github.com/han33-dotcom/TechScout/issues/538)). A sitemap shop whose first read is unfinished (no file yet, a
  catch-up pass still open, or more than 300 pages never read) is skipped at night with no request: status
  `skipped` with `catch_up_pending`, its last file carried over, not fresh. The **reading queue**
  (`app/scout/catalog_catchup.py`, the `Catalogue catch-up` workflow, started by the Cloudflare timer; see
  [server reads](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/server-reads.md#the-reading-queue-575)) reads those shops, and trial shops with no accepted
  first read, one at a time at the normal per-shop limits. It publishes each as its own catalogue run (mode and
  trigger `catch-up`), booked in the ledger's weekly catch-up allowance, and checks a trial shop's complete read
  straight away. A shop that fails is recorded and skipped. `CATCH_UP_SKIP` (comma-separated ids) leaves shops alone.
- **Per-shop allowances** ([#538](https://github.com/han33-dotcom/TechScout/issues/538), `app/scout/catalog_budget.py`). Each shop books at most what its own plan
  needs, up to a fixed per-shop ceiling, so one shop cannot starve another; the ledger's daily cap is the
  sum of the ceilings plus 10%, worked out from the [shop directory](shop-directory.md). See
  [shared accounting](shared-accounting.md).
- **Honest status** ([#538](https://github.com/han33-dotcom/TechScout/issues/538)). A file written by a run that did not finish the shop (a save mid-run, a budget,
  error or lock stop, an unfinished catch-up pass) is marked `partial`, keeps the `fetched_at` of the last
  complete read (none if there never was one) and records `read_until`. Buyer search judges freshness by
  `fetched_at`, so such a file is never taken for a fresh one, and the store marks it not fresh. A shop that
  failed because the ledger could not be reached is retried once at the end of the run.
- Every request goes through `SafeWeb`, one request every 2 s per shop with all shops in parallel. A
  refused "slow down" retry is followed by a pause of 30 s that doubles up to 10 minutes (or the shop's rest
  time). After six pauses the shop is reported `rate_limited`. A bot challenge, or three 403s in a row, stops
  the shop as `blocked`. Rows read before the stop are kept.
- A robots.txt answered with 429 or 5xx is not remembered as a refusal. `SafeWeb.robots_for` raises
  `RATE_LIMITED`, reads nothing on that host meanwhile, and asks again after 30 s. Timeouts and network
  failures are handled the same way under their own codes. In [#272](https://github.com/han33-dotcom/TechScout/issues/272), rate-limited Shopify shops had their
  robots.txt cached as "disallow all" for the run and were reported as `NO_INDEX`.
- Request counts per shop are reported in the `requests` field. Every request is booked in the shared
  ledger first ([#324](https://github.com/han33-dotcom/TechScout/issues/324)); each report line also gives `ledger_booked`, `allowance` and `ceiling`.
- Search results from the catalogue are leads only. An offer shown to a buyer still comes from a page read
  in that run.

**Catalogue-first search** ([#305](https://github.com/han33-dotcom/TechScout/issues/305), `ShopSearch` in `app/scout/catalog.py`). Buyer searches use the daily
catalogue first, which removes the query-time request bursts behind the rate limits of the first evaluation ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) and makes
sitemap-only shops searchable by their real titles:

- A shop whose snapshot in `var/scout-catalog/` is at most 36 hours old (its `fetched_at`, from
  `_snapshot.json` or the file itself) is searched in that file, with no request to the shop.
  `TECHSCOUT_CATALOG_MAX_AGE_HOURS` overrides the 36 hours, for example for an evaluation window.
- A shop whose snapshot is missing or older is asked live, as before. A shop with no live search keeps its
  older file. Each search's diagnostics list them (`searched_live`, `older_catalogue`, with `missing` or
  `stale`) and the buyer's answer says so: "Searched live: no fresh catalogue for X." (one generic line
  when no shop had a fresh catalogue).
- Catalogue and live hits are ranked by the same `rank` (word weights and accessory penalty), so one
  ordering covers both.
- Matching treats a model code the same with or without hyphens or spaces ("WHCH520" and "WH-CH520",
  "WH-1000XM5" and "WH1000XM5"), but only across whole title words, so "iPhone 16" does not match "iPhone 16e".
  Storage is one word however it is spaced ("256 GB" and "256GB"). Among equally good matches, a listing
  with fewer Pro, Max, Plus, used or open-box words the buyer did not ask for comes first, so a shop's
  plain "iPhone 16" is not pushed out by its variants ([#305](https://github.com/han33-dotcom/TechScout/issues/305)).
- Shops still on their same-day admission trial (`trial: true` in the directory, [#310](https://github.com/han33-dotcom/TechScout/issues/310)) are not searched
  and are not offered to the agent.
- At the start of a run, `python -m app.scout` and `eval/run_scout.py` call `ShopSearch.ensure_snapshot`:
  with `TECHSCOUT_CATALOG_URL` set, the latest snapshot is fetched (`catalog_store fetch`, hash-checked)
  when the local folder is empty, its newest shop snapshot is over 36 h old, or the local copy was
  fetched over 20 h ago. `--catalog-run <id>` puts that run in place instead and stops the run if it
  cannot. A folder fetched as a pinned run (`fetch --run`, as `eval/run_289.py` does) is never replaced
  by the latest behind an evaluation's back; fetch the latest by hand to leave it. Without a login, or
  when the fetch fails, the run goes on with what is there and the rest is asked live.
- Every run record has `catalog`: the catalogue run id (the pinned run, or the run most shop files came
  from), each shop's snapshot run, age in hours, SHA-256 and how it was searched, the shops without a
  fresh snapshot, the shops skipped on trial and what `ensure_snapshot` did.
- `--search live` (`eval/run_scout.py`) or `--live-first` (`python -m app.scout`) is the earlier
  live-first search. `eval/compare_305.py <live> <catalogue>` compares two report folders request by
  request: shops and products found as leads and shown as offers, and what catalogue-first lost.

**Shop terms** (`app/scout/terms.py`) are each shop's published delivery fees, VAT statement and addresses. A daily job extracts them with exact quotes. Code keeps a rule only when its quote occurs on the page and contains the amount. During a buyer run the pages are re-read once per shop and only quotes still present are offered to the model. Delivery evidence is therefore current-run, not cached.

**The shop directory** (table `catalog.shops` in the catalogue database, read through `app/scout/shops.py`; see [shop directory](shop-directory.md)) lists the enabled shops with their platform and provenance, detected on 27 Nov and re-checked on 29 Nov ([#310](https://github.com/han33-dotcom/TechScout/issues/310): GCS, Syscom, Lebanon Stores and Safa disabled with the reason, Zaytoun moved to its www host). Shops known only from frozen evaluation references are deliberately left out. New shops join only through the [admission contract](shop-admission.md), checked by code (`app/scout/admission.py`) in the Shop discovery and Shop trial workflows, never through a pull request, and start on trial: read by the catalogue, skipped by buyer search and not live for an evaluation lock until a clean first full read takes them live (no spot-check since 1 Dec 2026: every price, stock and condition claim is re-read live during the buyer's search). Shops that answer with a bot challenge, block automated reads or report a non-Lebanese country are listed as disabled with the reason. Challenges are never bypassed.

Directory fields that steer reads, besides the platform and URLs (as the readers see them; `enabled` and `trial` follow from the shop's status):

| Field | Default | Effect |
| --- | --- | --- |
| `enabled` | `true` | `false`: the shop is never read, by the catalogue or by buyer search. Turning it back on goes through the admission contract. |
| `trial` | `false` | `true` (every new shop): the catalogue reads it, buyer search skips it, an evaluation lock does not count it as live. |
| `nightly_refresh` | `true` | `false`: the nightly catalogue refresh skips the shop entirely: no request, no ledger booking, report status `skipped` (no `read_status` alert; row-count and priced-share checks only look at shops read in the run). Its last published file is uploaded again unchanged with its own `fetched_at`, marked not fresh, so it is never presented as newer than its read time; once it is older than the 36 h freshness limit, buyer search asks the shop live. `catalog refresh <shop_id>` still reads it when named, for a catch-up from a PC. Used for `tech_zone`, whose firewall refuses GitHub's data-centre addresses ([#363](https://github.com/han33-dotcom/TechScout/issues/363)); we do not route around such a block. |

## What code still enforces

`app/scout/verify.py` decides what the buyer is told is true. The model only proposes.

- **The scope gate runs first** ([#515](https://github.com/han33-dotcom/TechScout/issues/515), `app/scout/scope.py`). Before any search or model call, code reads the request with fixed English, Arabic and Arabizi word lists and decides what is in scope. The model is not asked.
  - **A product outside the five categories** (a game console, TV, camera, smartwatch, printer, drone, router, desktop PC or e-reader) gets a plain reply, status `out_of_scope`. The reply says the product isn't covered and names the five categories that are. No search runs and no offers are shown. If the request also names a covered product ("an iPhone 16 and a PS5"), the covered part is answered, and one line says the rest isn't covered. A product named only as what a covered device is for or works with ("a monitor for my PS5", "PS5 headset", "a headset that works on both PS5 and PC", "compatible with PS5, Xbox and Switch", "متوافقة مع بلايستيشن", "btemshe 3al PS5 w PC") is not a separate product ([#522](https://github.com/han33-dotcom/TechScout/issues/522)).
  - **Accessories** (cases, covers, screen protectors, chargers, cables, adapters, power banks, sleeves, straps, styluses, keyboards and mice) are outside the five categories. This is the same rule that shop admission and the nightly catalogue use (`admission.classify`).
    - A request for an accessory ("iPhone 16 Pro Max case", "charger for my MacBook", "كفر ايفون") gets the not-covered reply.
    - A device with an accessory as a second item ("iPhone 16 w case") is answered for the device, with the not-covered line for accessories.
    - An accessory word that describes the device is ignored ("with charging case", "a laptop with a backlit keyboard").
  - **Declined asks.** Delivery fees or quotes, ordering, payment and reservations are declined in one code-written sentence in the buyer's language. The in-scope part of the request is still answered. A request that is only a declined ask ("do you deliver to Tyre?") gets that sentence and a request to name the product. In the older delivered-total scope (`scope='total'`), delivery is still researched and not declined. A budget phrased as paying ("I can pay up to $500", "ma baddi edfa3 aktar men 80$") is not a payment ask.
  - **Offers.** Whatever the model proposed, a checked offer whose listing names an excluded product and no covered device is moved to `rejected` (a PlayStation listing for "iPhone 16 and a PS5"). The summary is then written by code. Accessory listings are rejected the same way when the buyer named an accessory.
  - **Vague requests are left alone.** A request that names neither a covered nor an excluded product (a vague "shu a7san shasha?", a bare model code or a link) goes to the normal clarify, needs and exact paths. The run record keeps the gate's decision under `scope`.

- **Price, currency and stock** come from the shop's structured data in a product observation made in this run, never from the model. A page without structured data needs a price quote that occurs in the capture.
- **Only visible page text can contradict structured stock** ([#474](https://github.com/han33-dotcom/TechScout/issues/474), [#511](https://github.com/han33-dotcom/TechScout/issues/511)). Page wording read in this run that contradicts the structured availability makes stock "not confirmed", with both sides named. This applies in both directions: "Sold out" or "Availability: Check for availability" against a structured in stock, and "In stock" against a structured sold out on a single-variant listing. `pages.parse_html` keeps a `visible_text` without what the page hides, and the stock check reads only that. Hidden content is anything with the `hidden` attribute, an inline `display:none` or `visibility:hidden`, a hiding class (`hidden`, `d-none`, `visually-hidden`, …), templates and scripts, a theme badge (such as `price__badge-sold-out`) unless an ancestor's class switches that state on (`price--sold-out`), and an "In stock" / "Out of stock" pair printed together for the stylesheet to pick. Styles in a stylesheet are not evaluated, so a label hidden only by a site-specific CSS rule outside these patterns still counts. Shown text is a stock statement only when it states ([#522](https://github.com/han33-dotcom/TechScout/issues/522)): the check reads `statement_text`, which also drops FAQ, accordion, collapsible and help blocks, `<details>` disclosures and schema.org FAQPage / Question / Answer items, and it skips questions anywhere on the page (a sentence ending in "?" or "؟", or led by "is", "do you", "هل" and the like). A heading such as "Is the monitor currently in stock?" never turns a structured sold out into an uncertain pick.
- **Unbelievable prices are never verified.** Shops publish placeholder prices (USD 0.10, 5.19 or 10 for a laptop) and cheap listings under a product's name. `flag_price_outliers` keeps such an offer visible with the doubt named but never `complete`, so no reply calls it confirmed. It is questioned when it is under half the typical price of the same product at three or more shops, under 30% of the other shop's price when there are two, under a fifth of the typical price of every other offer shown (at least three; this is the only comparison for needs requests, whose matches are different models), under USD 1, or under a category floor when the request names its category (laptop 100, phone, tablet and monitor 25, audio 5).
- **Quotes must exist.** Each claim cites an observation, and its quote must occur in that observation's text. A missing quote turns "met" into an "unknown" gap; it never passes.
- **Facts that need no quote, and where a quote may come from.** A "5G" requirement is met without a quote when the listing is a model sold only with 5G (`FIVE_G_ONLY` in `app/scout/verify.py`: Galaxy S21-S26, Z Fold/Flip 3-7, A34-A36, A54-A56, iPhone 12-17); a model sold in 4G and 5G versions still needs evidence. For a listing with a single variant, a requirement quote may also come from the rest of the same captured page (spec tables such as "size: 256GB"), and the verifiers of Scout Orchestrator (design C) are shown those lines; a page with several variants lists specs for all of them, so it never counts.
- **Identity can only be downgraded.** Numeric storage conflicts, tier words (Pro, Max, Ultra, mini, Plus, FE...) and screen-size conflicts on an exact-model request turn "exact" into "near". Used, open-box, refurbished or "activated" markers in the listing exclude it, whatever the model says.
- **Condition:** "new" needs a "new" quote from the product data, a read of the same product page, or the same shop's policy page. Otherwise it is a named gap. A condition the shop publishes for the listing counts directly: the variant's or product's condition field, or a single-valued "Condition" attribute (WooCommerce shops such as Najem Star publish "Condition: Brand New"). A used, refurbished or open-box value excludes the offer unless the buyer opted in; an attribute with several values is a choice between variants and proves nothing.
- **The used opt-in** (`accepts_used`, changed in [#581](https://github.com/han33-dotcom/TechScout/issues/581) after the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289))). The buyer's mentions are read in order and the latest one that says something wins, so "used is fine" followed by "no, only new" withdraws the opt-in. Refusals in English, Arabic and Arabizi ("ma baddi mosta3mal", "bala mosta3mal", "ما بدي مستعمل"), questions ("is the second one used?"), something the buyer owns ("I have a used laptop") and "used" as a verb ("used for university") never open it; "no problem with used" and "I don't mind refurbished" do. **Difference from the version in the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)):** that version accepted used items after any mention not preceded by an English refusal word (or "مش", "بدون", "غير", matched even inside other words) and could not be withdrawn, so all the cases above except the last two were read as an opt-in, and those two as a refusal. The holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) results were not re-run with this rule.
- **The conversation brief** (`app/scout/conversation.py`, [#582](https://github.com/han33-dotcom/TechScout/issues/582); [design](conversation-design.md) section 2 and its 2 Dec revision). The turns ([#585](https://github.com/han33-dotcom/TechScout/issues/585)) apply every reader answer and click through it, behind the conversation switch (below). It holds what the buyer asked for across turns, each field with the turn and the buyer's quote that set it, and takes changes in the reader test's format ([#583](https://github.com/han33-dotcom/TechScout/issues/583)). The reader only proposes changes; code accepts one only if its quote is in this buyer message and every number of its value is in the quote. **A stricter change applies at once** as a removable chip: a first or lower maximum, new only, a rejection, a new hard need. **A looser change is never applied from typed words** (a raise or removal of the maximum, used items, bringing back a rejected offer, dropping a hard need, widening or dropping the exact model): Scout asks with one tap, showing the exact change, and a "yes", or the same change typed right after that question, applies it. A typed reply counts only when it opens with a yes and nothing after it dissents ("eh, 1200$", never "no, not 1200"); the answer to an open budget question may set a higher maximum unless the message refuses. Replacing a hard need is asked, and an exact model may swap numbers but dropping a word is asked. A new storage size the reader takes as a wish or need for an exact model with one storage size ("iPhone 16 128GB", then "256 a7san") is asked too: "Switch to iPhone 16 256GB?" (question `swap_model`), and a yes switches the model; never for RAM, and never when the quote refuses, compares or asks about the size or puts it on another device or a memory card ([#592](https://github.com/han33-dotcom/TechScout/issues/592), `_storage_swap`) ([design](conversation-design.md) revision row 13: five review rounds showed word lists cannot tell clear loosening from questions, conditions and other people's words). The reader decides between a maximum and a target ("around"). Amounts are read in every script ("$1,500", "1.5k", "١،٢٠٠", "ألفين", "alf w mitein"); a maximum whose quote writes no number is refused, and an LBP maximum is never converted (Scout asks for USD). Code's own reading of a maximum (`app/scout/conversation_words.py`) never changes the list: when it reads a lower maximum than the list holds, Scout asks and a "yes" applies it. It skips questions, hedges, other people's or shops' prices, minimums, accessories and installments. Used items close at once on a refusal in the message, whatever the reader says. "Yes" and "no" answer only the one pending question, from a fixed list. Model and rejection words must be the buyer's or on a shown card (a number with a unit counts by its number, a number word by its value: "sixteen", "khamsta3sh", "ستة عشر"; Arabic-script quotes by their numbers). A short unclear reply ("eh", "el tene") keeps the conversation's language. Scout's own words never enter the brief. With the 60 visible reader-test items answered as expected, code never loosens the list, and the 7 looser expected lists are reached by asking and a "yes" (`tests/test_scout_conversation.py`).
- **The checker reads the brief** ([#582](https://github.com/han33-dotcom/TechScout/issues/582) task 1.3, `verify.buyer_terms`). When a request carries a `brief`, the maximum, the used opt-in, the language and the identity words come from it (`Brief.checker_text`), and a model-suggested `budget_max_usd` is ignored. The request text is then only what the model reads; the brief itself never reaches the model input. Without a brief (a first search, the command line, the evaluation runs) the terms are read from the request text exactly as before. Task 1.1: a conversation's first search sends exactly today's request (`first_search_request`) and the first-search prompt is pinned by its SHA-256 in the tests, so the evaluated search stays byte-identical. A question about shown offers ("will it run games on my tv?") is not refused as a TV request (`turn_scope`); delivery, order and payment requests still are.
- **The reader** (`app/scout/conversation_reader.py`, [#585](https://github.com/han33-dotcom/TechScout/issues/585) task 3.1). One small model call per typed buyer message (GPT-6.2 Sol, low effort, 20 s, one retry on a transient fault) returns the intent, the shown cards referred to, proposed list changes each with the buyer's quote, at most one question and the language. It sees the list without quotes, at most 12 cards and the last 6 messages, never page text. A failed read leaves the list unchanged. On the 60 visible reader-test messages it scored 60/60 with nothing loosened ([development runs](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/reader-583/development-runs.md)).
- **Turns** (`app/scout/conversation_turn.py`, [#585](https://github.com/han33-dotcom/TechScout/issues/585) tasks 3.2–3.3). `ScoutTurns.prepare` reads a typed message or applies a click, then takes the first row that applies: a scope reply (code's gate, or the reader's "out of scope" with nothing changed); code's one question in the buyer's language with Yes/No taps; a fixed reply (choose, thanks, a failed read); a refine of the checked cards that still fit after a rejection or a stricter limit; otherwise a search. The first message searches today's way on the exact words, except a broad request with no budget, which gets code's budget question first. A later search sends the list to the checker and asks the model for the product, use, needs, wishes and limits (`model_text`); earlier offers go to the model only as leads, never evidence (`CONVERSATION_NOTE`), and code drops every offer the buyer rejected, by id, by brand or model words (however the shop spells them) or by listing page, so another variant cannot bring it back (`agent.excluded_offers`, `card_rejected`). Code replies never restate an earlier price as current; a search that fails or reports no cost counts at the turn cap. A search's allowance (`CappedBudget`) holds each model call at its worst case only while it runs: a finished call holds what it really cost, an unsent one nothing, one of unknown cost its whole worst case, so a later search is no longer cut after three or four cheap calls ([#592](https://github.com/han33-dotcom/TechScout/issues/592) F1). "First", "second", "third" and "the last" mean cards of the newest list in the order shown, as code reads them (`resolve_ordinals`, in English, Arabic and Arabizi; card numbers keep counting across searches). Code never overrides the reader: it fills the reference only when the reader named no card, and when the two disagree Scout asks "Which option do you mean?" ([#592](https://github.com/han33-dotcom/TechScout/issues/592) F3, after review). **Re-check** (`app/scout/conversation_recheck.py`, [#587](https://github.com/han33-dotcom/TechScout/issues/587) tasks 4.2 and 4.2b): before a refine shows cards or a choice is confirmed, code re-reads each card's page in that turn (up to 3 pages, 10 s, at most 12 shop requests and never more than the conversation has left) through `Tools.open`, so the directory, robots.txt and per-host limits apply; binds it to the same shop, listing title and exactly one variant of the same name; and runs `check_offers` with the list. Price and stock come from that read; "new" needs the shop's own condition wording in that read, otherwise the condition is unknown. No model is called. A card that passes is shown with the price read now; one that cannot be re-read or bound says "couldn't re-check", and one now out of stock, over the maximum or otherwise unsuitable is not a current option (state `unavailable`). A refine may fill its three places with spare cards the searches checked for the same need but did not show; if none passes, the turn searches. The re-check runs in the quick lane and its shop requests count toward the conversation's 600. Off until the switch goes live ([#593](https://github.com/han33-dotcom/TechScout/issues/593)).
- **Answers, the final card, undo and search while asking** ([#587](https://github.com/han33-dotcom/TechScout/issues/587) tasks 4.1b, 4.3a, 4.3b; [#585](https://github.com/han33-dotcom/TechScout/issues/585); [#625](https://github.com/han33-dotcom/TechScout/issues/625)). A question about shown cards ("which is lighter?", "the second one's battery?", "compare the first two") re-reads the cards named (else the current options, at most three) and is answered without a search by code on the table path (`app/scout/conversation_answer.py`; on the default `steps` path the run re-opens the cards instead, below), from that read only: price and which is cheaper from the prices read now ("listed before delivery and VAT"), stock only when the shop says so now, "new" only with the shop's own wording. Weight, battery, screen, storage and memory are stated only as a figure (number and unit) on the page read now that is the card's by rule: the bound variant's own option values, the listing title, or a labelled spec line of the description ("Weight: 1.2 kg", "16GB RAM"), never a marketing sentence or a package, gift or case figure, and never a shared figure for a spec the variants differ in; otherwise "the shop page doesn't state it", and "lighter" or "bigger" only when every card compared has a figure. With the list new only, a question that mentions used, refurbished or open-box items ("would used be cheaper?") gets, in the buyer's language, that only new offers were read so Scout can't tell, and how to include used ones; no used price is stated and used stays closed ([#592](https://github.com/han33-dotcom/TechScout/issues/592) F4). No model writes these answers, so no unchecked claim can reach the buyer and page text never does. Only when nothing could be read does the turn search. A confirmed choice carries a final card: shop, price read now, stock, condition as evidenced, link, and that buying happens on the shop's site. A stricter limit typed as a need ("make it $960 instead") refines like a rejection (section 1 row 6). Every change the list takes is listed on the turn's first Scout message with an undo action (`app/scout/conversation_undo.py`) and a "Got it" line from the chips (the API sends both; the chat page shows the changes with Undo, but no chips and no "Got it" line, decision of 2 Dec); an undo restores exactly what that change replaced, only while the list still holds it, and an undo that would loosen the list is confirmed with one tap, like any loosening. Rejected cards show as `rejected`. `TECHSCOUT_CONVERSATION_TURNS` picks the path for typed messages: `hybrid` (the default since 3 Dec 2026), code's answer for a question it fully covers and the multi-step run described below for the rest; `steps`, the multi-step run for every message that needs judgment; `table`, the one-step table, the fallback; or `run`, which adds the run's spare-first step to the table (a reaction re-checks spare offers before searching). When code asks the budget question and the message names a category, today's first search on the exact words runs in the background (search lane, one of the 8 searches, reserved before it starts and leaving room for the answer turn, settled once); the answer is applied to the list, then its offers are filtered by the list and re-read before they are shown; if none fits, a normal search runs. A new search or Stop cancels it. Worked conversations and hostile text are tested end to end through the API (`tests/test_scout_conversation_worked.py`). **Wishes decide the order** (`app/scout/conversation_wishes.py`, [#587](https://github.com/han33-dotcom/TechScout/issues/587) task 4.3c, revision row 12): when the list holds wishes that code maps to a spec in English, Arabic or Arabizi ("lighter", "good battery", "bigger" or "smaller screen", "more storage", "more RAM"; the buyer's quote must state it positively as a device wish), the suitable cards of a search, a refine or an answer are reordered by the figures on their own pages read in that turn, with the same figure rules. A card with no figure comes after those with one and says "not stated"; ties go to the lower price; picks stay ahead of alternatives; an explicit order ("cheapest first") wins and wishes are then not applied. Wishes only reorder cards that already passed the maximum, new-only, rejections and hard needs.
- **Saved conversations and their API** (`app/scout/conversation_store.py`, `app/scout/conversation_api.py`, [#584](https://github.com/han33-dotcom/TechScout/issues/584)). On by default since 28 Dec 2026 (`TECHSCOUT_CONVERSATION=off` leaves it out and serves the single-search page). One JSON file per conversation, replaced atomically, with a version check and a write key of which only the hash is stored; a restart marks running turns interrupted and keeps the last completed list. The API follows design section 8; endpoints, errors and events as built are in [scout-demo-api.md](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/scout-demo-api.md#conversation-api-behind-techscout_conversation). Limits (section 6): 1,500-character messages; per conversation 30 messages, 8 searches, 600 shop requests and $1.50; per UTC day $5 for the page (settled + uncertain, kept across restarts and across midnight). Lanes: one search, two quick turns beside it, five queued; quick turns never wait behind a search. A search reserves what is left up to $1.00 and its runner stays within that allowance; unknown spend is never counted as zero. The turn runner is injected (`TurnRunner`); `ScoutTurns` ([#585](https://github.com/han33-dotcom/TechScout/issues/585)) is the real one.
- **Cards as soon as they are checked** (`app/scout/conversation_cards.py`, [#624](https://github.com/han33-dotcom/TechScout/issues/624), design revision row 10). Right after `check_offers` passes the offers the model proposed, and before the message is assembled and its claims checked, the agent sends a `checked` event; the turn gives each offer its card id (the same listing keeps its id, a new one keeps the id it was first sent with) and sends `{'type': 'offer', 'id', 'entry'}`. A card the buyer rejected is never sent. If a later step of the same run drops a card (outside the categories, the buyer's rejection, the run asks instead, the answer leaves it out, a failed search), the turn sends `{'type': 'drop', 'id', 'reason'}` and the page removes it; a card whose entry changed (a pick moved to "another option") is sent again, so a card shown early never turns into an unchecked one. Why not earlier in a first search: the checker needs the model's proposal (variant, identity, condition and requirement quotes), which comes only in its final step, so checking earlier would change the evaluated search. The model's words still appear only with the turn's checked message. The page part is [#590](https://github.com/han33-dotcom/TechScout/issues/590).
- **The multi-step run** (`app/scout/conversation_steps.py`, [#585](https://github.com/han33-dotcom/TechScout/issues/585), design revision row 1), on `TECHSCOUT_CONVERSATION_TURNS=steps` and, for messages that need judgment, on the `hybrid` default (below; `table` is the fallback). On `steps`, a later typed message that the table would answer with a search, or a question about shown cards, gets one run of the same Scout Loop. Code rows still answer first (scope, code's questions and every loosening's one-tap confirmation, clicks, thanks, choices, refines). The run's request is the later search's (list for the checker, exclusions, `agent.excluded_offers`) with the cards as numbered leads, on-screen ones first, and the numbers the buyer referred to; the prompt gets `STEPS_NOTE` only when `request.conversation.steps` is true, so the first search is unchanged. The model may re-open shown cards and compare them without a search, search, or ask: it only names the question's kind ("budget", "use", else "clarify") and code writes the question, at most two per conversation and never a loosening. A card the run re-opens is bound to the same listing and variant and checked by code as soon as it is read (`LeadChecks`, the re-check rules) and sent at once; when the run ends without an answer, those re-checked cards stay shown. Every claim is checked on pages read in that run with today's checks; limits are today's (7 model calls, 120 s, 220 shop requests, the API's allowance through `CappedBudget`). With the list new only, a question about used items also gets the table's "can't tell" line. Tested offline (`tests/test_scout_conversation_steps.py`) and live on the six development conversations ([steps runs](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/reader-583/development-conversations-runs/2026-12-03-steps/README.md)). Rules 1-3 held in all 30 turns and rule 4 in 5 of 6, the same as `table` at the same code, so it became the default that day. Questions about shown cards are slower on it than on the table: 35-83 s against about 10 s.
- **Hybrid routing, the default since 3 Dec 2026** (`app/scout/conversation_hybrid.py`, [#585](https://github.com/han33-dotcom/TechScout/issues/585), design revision row 1: "AI for judgment, code for simple reactions"). Code answers a message whose only job is a question about shown cards that its answer fully covers (`code_answers`): the reader read `ask_offers`, reported no change to the list and named only this conversation's cards, and code's check (`covered`) finds nothing in the buyer's words beyond price, stock, condition, weight, battery, screen, storage, RAM or a comparison, the cards (ordinals, titles, numbers) and a closed list of question and function words in English, Arabic and Arabizi. Any other word ("gaming", "black", "better", "find", "something") sends the message to the multi-step run, as does a question with a change, a reaction with a new request (no spare-first refine: the run sees the spare offers as leads), several intents and a new need. Code rows shared by `table` and `steps` are unchanged. A miss of the check costs time, never a claim: both paths check every claim on pages read in the turn. Chosen by the pre-registered comparison on eight mixed development conversations ([rules](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/reader-583/development-mixed/README.md), [runs](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/reader-583/development-mixed/runs/2026-12-03/README.md)): no safety break in the 18 later turns on `hybrid` or `table`; mixed turns fully handled 5 of 11 on `hybrid`, 5 of 11 on `steps` (which showed the same listing again after a rejection it had asked about, a rule 2 break as marked), 4 of 11 on `table`; simple questions took a median of 8.9 s on `hybrid`, 10.0 s on `table` and 37.1 s on `steps`. Tested offline in `tests/test_scout_conversation_hybrid.py`.
- **Money is Decimal.** A delivered total needs a fee quoted from the same shop's own page. The quote must contain the amount and fit the destination: a fee quoted "inside Beirut" never prices Batroun. Unknown fees stay unknown, never zero. VAT is a named gap unless the shop states it.
- **A stated maximum is a hard ceiling.** When only the listed price is known, the offer says it may exceed the budget once delivery is added.
- **The summary cannot invent amounts.** Every money amount in the model's message must match a price, fee or total read in this run, or the buyer's own figure. A difference between two offers' amounts is allowed in a sentence that compares them ("USD 12 cheaper"), and how far an offer's price lies from the buyer's own figure is allowed with a whole word that says which way, in English, Arabizi or Arabic ("USD 5.82 over your budget" only for an offer that is over it). Otherwise the message is replaced by a deterministic summary of the checked offers.
- **In the chat, a summary is shortened before it is replaced** ([#665](https://github.com/han33-dotcom/TechScout/issues/665)). A search started by the conversation (`ScoutAgent.keep_confirmed_sentences`) leaves out the sentences that fail the amount or claim checks, the sentences after each of them until one names a shop itself, and any later sentence with an amount that does not name its own shop (so "It costs USD 39" never moves to another shop). At least a third of the summary must be left and it must pass the checks again as a whole; then code adds "I left out a part I couldn't confirm on the shop pages." Otherwise the whole summary is replaced. The single search, the command line and the evaluation runner are unchanged: they replace it whole. The run record's `parts` says which happened (`replaced`, `shortened`), and holds the summary, the short replacement the chat shows above its cards (`brief`) and the catalogue lines apart (`catalogue`).
- **Picks marked new first, when the buyer asked for new.** The checker orders offers by price within a tier, as before. When the buyer's own words ask for new and used is not accepted, `verify.stated_new_first` then puts the picks whose page says "new" ahead of the picks whose page does not say; which offers are picks does not change ([#665](https://github.com/han33-dotcom/TechScout/issues/665)).
- **The summary cannot claim facts the checked offers do not support** ([#414](https://github.com/han33-dotcom/TechScout/issues/414), `app/scout/claims.py`). Stock ("in stock", "متوفر"), condition ("brand new", "جديد"; "sealed" or "مختوم" also needs sealed wording on that offer's listing, [#476](https://github.com/han33-dotcom/TechScout/issues/476)), connectivity ("Wi-Fi", "Wi-Fi version", "LTE", "5G") and named features (microphone, ANC) ([#476](https://github.com/han33-dotcom/TechScout/issues/476)), identity ("exact match", "the same model"), price rank ("the cheapest", "cheaper than") and spec statements (a GB/TB, screen-size, Hz, mAh, MP, W, nits or GHz figure, or a tier word such as Pro, Max or Plus) are bound to the shops named in the clause or sentence, or in the sentence before. Each must hold for those shops' checked offers: `in_stock` true, condition `new`, identity `exact`, the lowest USD price among the offers shown, and a spec that is in the offer's own title, variant, met requirement quotes or description. A claim naming no shop must hold for every offer shown when it says "all" or "both", and for at least one checked offer otherwise. A claim about a directory shop with no checked offer is unsupported. Denials and hedges ("I couldn't verify it is new", "check that it is in stock") state nothing, and a figure in advice or about the request ("if you need 512GB", "you asked for 256GB") is not said of an offer. A spec, connectivity or feature term the buyer's request itself states ("for your MacBook Air", "not the older 165Hz version", "Wi-Fi") is the buyer's words, not an added claim ([#512](https://github.com/han33-dotcom/TechScout/issues/512)). It fails only when an offer it is said of states a conflicting value: another storage, RAM, screen or unit figure, a near or different model without that tier, or Wi-Fi only against cellular. Stock, condition, identity and price-rank words are always checked, whatever the buyer wrote. When any claim fails, Scout Loop (design A) replaces the message with the deterministic summary and Scout Orchestrator drops the orchestrator's words and shows only the checked listings; a run warning names each failed claim. Code never rewrites the model's words.
- **The deterministic summary keeps the answer** ([#512](https://github.com/han33-dotcom/TechScout/issues/512)). It lists up to five recommendable offers (or the needs picks), so a two-product request keeps both products. It also lists the requested products that were found out of stock, and the near substitutes the assistant proposed that were set aside only for an unmet requirement. Each substitute is labelled with how it differs, and none comes from outside the directory, is out of stock, is over a stated maximum or is in a condition other than new. A requested order (longest warranty, cheapest, most storage, largest screen or battery) is applied with the value read from each offer's own title, variant or met requirement quotes (`app/scout/order.py`), and an offer without one is listed last as "not stated".
- A shop outside the directory is never searched, and the model cannot open or read its pages. A seller outside it is
  never presented as Lebanese. The one exception is a link in the buyer's own words (next point).
- **A buyer's link to an outside seller is read** ([#368](https://github.com/han33-dotcom/TechScout/issues/368), Scout Loop, [`app/scout/links.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/links.py)).
  Before the first model turn, code reads that one page (plus robots.txt, and any same-site redirect hops, each
  checked against its host's robots.txt) through `SafeWeb` and passes the result to
  the model as `buyer_links`. The link is first written in one normal form (https, the host in ASCII form without a
  trailing dot, no default port, no fragment; the query is kept, because an outside site may route its pages by query
  string). That read uses up the link's allowance, whether it works or not: afterwards `open` of the same page in that
  normal form returns its observation without a request ([#409](https://github.com/han33-dotcom/TechScout/issues/409)), and anything else on that site (another page, another
  query string, the failed page again) and every `read` are `OUT_OF_DIRECTORY`. At most two links are requested per
  run (as for every shop, a page that answers "slow down" is asked once more after its pause); a further link is
  reported to the buyer as not read, and past ten links the ones that would not be read anyway are counted in one
  line. Social-media links (Instagram, Facebook, WhatsApp, TikTok) need a
  login and are not requested, and neither is a link to a directory shop that is not live (switched off, such as Ayoub
  Computers, or still on trial; the model's own open of such a shop gets `SHOP_DISABLED`); neither counts towards
  the two. When a link cannot be read, code tells the buyer exactly why, in their language (login, robots.txt, bot
  check, the site asked to slow down, no price TechScout can read, a list of products rather than one, did not load,
  shop not live, over the limit, too long, a cart or account page, a redirect to another website). For a linked
  product page the model also gets up to 4,000 characters of its page text (stock wording, what is in the box, tax
  notes) ([#565](https://github.com/han33-dotcom/TechScout/issues/565)), also under a clarifying question, and the search goes on. The host goes into the run record as a `directory_candidates` entry for
  the admission check; it is never added to the directory. Scout Orchestrator still refuses outside links.
- **An outside seller is never the recommendation** ([#438](https://github.com/han33-dotcom/TechScout/issues/438)). When a buyer's link from a seller outside the directory is read ([#368](https://github.com/han33-dotcom/TechScout/issues/368)), its offer is flagged `outside_directory`. It goes into tier `buyer_listing` (or `rejected`), is never complete and is sorted after every directory offer. Both designs list it under a fixed label in the buyer's language, and the TechScout page shows it under its own heading. The summary check refuses price-rank and recommendation wording about it ("the best price", "I recommend").

**Security:**
- `app/scout/web.py` sends HTTPS GET only, to hosts whose every DNS answer is public, over a connection pinned to the checked address.
- No cookies, no proxy, and an honest `TechScout/0.1` user agent.
- robots.txt is obeyed (RFC 9309 with wildcards), with per-shop pacing and caps and size limits.
- Cart, checkout, account, login and admin paths are never read, and redirects are rechecked.
- Retailer text reaches the model only as data, and the prompt forbids following instructions inside it. The offline tests feed a product description that tells the buyer the price is USD 1 and check that the shop's real price is what the buyer sees.

**Ledger:**
- Every model call is reserved, dispatched and settled in the shared ledger as a `buyer` job.
- **Time policy ([#519](https://github.com/han33-dotcom/TechScout/issues/519)), set in `RunConfig` together with the ledger's buyer windows.**
  - The ledger allows a buyer call to run until 90 s while researching and until 120 s in the final phase.
  - A research call starts only by 62 s, and the call that must write the answer only by 92 s. Each then
    still has at least 25 s (62 + 25 + 3 = 90, 92 + 25 + 3 = 120).
  - A call's limit is the time left in its window, less a 3 s margin, capped at 45 s. Its ledger hold
    lasts exactly as long, so the hold and the adapter's wait always end together, inside the window.
  - Why: research calls take under 15 s. The call that writes the answer takes about 4.75 s plus 13 ms per
    output token, about 19 s for a typical answer of 1,100 tokens. A fixed 25 s, of which about 23.6 s was
    real wait after the ledger writes, timed out 21 of these calls in 128 runs.
- **Retry policy.**
  - A failed call is retried once.
  - Exception: when a call times out after products were opened, the retry is a recovery call, not the
    identical request, which would need the same time again. The recovery call must finish now. It gets the
    observations trimmed to 48 KB (newest in full), `low` reasoning effort and a note asking for a short
    answer (at most 4 offers, a 6-line message). It gets the time left in the 120 s window.
  - There is at most one recovery call a run. If it also times out, the run stops.
  - If the model cannot finish, a deterministic fallback lists the products read in this run as unreviewed
    alternatives.
- **Cost bound.**
  - The recovery call takes the place of the retry, so attempts per call stay at two.
  - A run now books at most two timed-out calls, against up to four before.
  - Every attempt is reserved, dispatched and settled in the ledger.
  - A timed-out call keeps its whole reservation (USD 0.29 on the live route) as uncertain spend. The
    non-streaming adapter never receives the response or its generation ID, so OpenRouter's real cost
    cannot be looked up to settle it. Settling would need a streamed request, whose first chunk carries
    the ID, and a ledger action to settle an `uncertain` entry; both are open on [#519](https://github.com/han33-dotcom/TechScout/issues/519).
- The shop-terms job is a `maintenance` job, batched six shops per call to respect the team's 30 maintenance calls a day.

## Run it

From the repository root, with `OPENROUTER_API_KEY` in `.env`, `var/inference.json` present, and the ledger and catalogue settings exported ([settings](../.env.example)):

```text
python -m app.scout.catalog refresh          # daily: priced catalogue for every enabled shop (free; 2 s a page)
python -m app.scout.catalog refresh --catch-up   # read every product page once (hours); normally the catch-up job
python -m app.scout.catalog_catchup plan         # which shops wait for their first read, in order
python -m app.scout.terms refresh            # daily: shop delivery/VAT/address terms (about 6 model calls)
python -m app.scout "New black Sony WH-CH520 headphones, cheapest delivered to Batroun" --destination Batroun
python -m app.scout.server                   # local demo page at http://127.0.0.1:8010
$env:TECHSCOUT_CONVERSATION = 'on'; python -m app.scout.server   # the same page as the chat (conversation API on)
python eval/run_scout.py acceptance/scout/requests/development.json --out var/scout-eval/dev
python -m unittest tests.test_scout -v       # offline: synthetic shops, scripted model, no network
```

### Daily catalogue store (#304)

The shop indexes in `var/scout-catalog/` are refreshed every day by the `Catalogue` workflow
(`.github/workflows/catalog.yml`, 01:17 UTC, 03:17 Beirut in winter, started by the outside timer in
`ops/catalog-timer` with GitHub's cron at 01:47 UTC as a backup, [#372](https://github.com/han33-dotcom/TechScout/issues/372)) and kept in the team's private
catalogue database on Neon, separate from the ledger. Each run downloads the latest snapshots, runs
`python -m app.scout.catalog refresh`, uploads every shop file as a snapshot of the run
(`app/scout/catalog_store.py`: gzip-compressed, SHA-256 of the exact file, row and priced counts), runs
the health checks and deletes runs older than 7 days. A shop that fails keeps its last snapshot,
marked not fresh, with its own `fetched_at`. Pinned runs (eval locks) and each shop's newest snapshot
are never pruned. Only enabled shops of the [shop directory](shop-directory.md) are published and fetched as the latest
catalogue: a disabled shop (lebtech) is recorded `retired` in the run and its leftover snapshots drop out
of `fetch` ([#538](https://github.com/han33-dotcom/TechScout/issues/538)). The 01:47 UTC backup runs when the timer's run started and failed (never finished, or
nothing fresh); it skips only when today's automatic run succeeded.

To work from the shared catalogue instead of reading the shops yourself, set `TECHSCOUT_CATALOG_URL`
to your read-only login and run:

```text
python -m app.scout.catalog_store fetch var/scout-catalog            # newest snapshot of every shop
python -m app.scout.catalog_store fetch var/scout-catalog --run <id> # one run's snapshots, e.g. an eval lock
python -m app.scout.catalog_store status                             # the latest runs, counts only
```

`fetch` checks each snapshot's SHA-256 before it writes the file, and records which run each shop
came from in `var/scout-catalog/_snapshot.json`. The writer login alone can `publish`, `pin <run_id>`,
`unpin <run_id>` and `prune`.

**Health alerts** (`app/scout/catalog_health.py`) are comments on the pinned issue labelled
`catalogue-health`: a shop that ended failed or rate-limited (`read_status`), priced rows under 70% of
the shop's 7-day median of priced rows (`row_count`; unpriced rows are not counted, [#375](https://github.com/han33-dotcom/TechScout/issues/375)), a priced share more than 20 points under its median
(`priced_share`), a scheduled run not finished by 06:00 Beirut (`run_deadline`, checked by the
workflow's 04:15 UTC watchdog), shops the ledger cut off (`budget`, one alert naming them all, [#538](https://github.com/han33-dotcom/TechScout/issues/538)) and a
week's catch-up allowance run out with shops still queued (`catch_up_budget`), both from [#538](https://github.com/han33-dotcom/TechScout/issues/538), queued shops that keep failing (`catch_up_stuck`) and every live shop
that is not fresh after the nightly run (`not_fresh`, one alert naming them all, [#575](https://github.com/han33-dotcom/TechScout/issues/575)). Each comment carries one JSON line, the contract the repair agent
([#311](https://github.com/han33-dotcom/TechScout/issues/311)) reads: `{"shop_id", "check", "value", "run_id"}`, where `shop_id` is null for the whole run.
An alert already on the issue for the same shop, check and run is not posted again. Only shops read this
run (status `ok`, not partial) are judged on size and share: a shop skipped by `nightly_refresh: false`
or left to the reading queue raises no alert of its own (`not_fresh` names it), one stopped by the evaluation lock or failed raises at most
`read_status`, and budget cuts are named in the `budget` alert. A live shop the refresh was
killed in before it wrote its report line (a step timeout or cancelled job) raises `read_status` with
value `not in report` ([#408](https://github.com/han33-dotcom/TechScout/issues/408)); shops the nightly run does not read (disabled or `nightly_refresh: false`)
do not.

A manual run: Actions → Catalogue → Run workflow, mode `daily` or `catch-up`, or
`gh workflow run catalog.yml -f mode=daily`.

## Evaluation

[The scout evaluation](../acceptance/scout/README.md) has the development iterations, the edge-case runs, and the held-out results. The held-out results were scored by independent graders with the frozen protocol, and set next to the earlier baselines.

**Locked candidate, frozen 20, compared with the Shopping agent on 26 Nov:**
- **Useful offers:** a correct, current, linked, in-stock offer with the open facts named in 8 of 10 full cases (baseline: 2 of 20 showed a price and link).
- **Delivered totals:** evidenced on 4 cases (baseline: 0).
- **Partials and blockers:** 4/5 strict partials (0/5) and 5/5 explained blockers (4/5).
- **Speed and cost:** median 76 s, all within 120 s, USD 1.27 for the 20 runs.

**What still fails:**
- **The full acceptance gate.**
  - No verified payable total in any case, because new condition, the delivery fee or VAT was rarely published.
  - No verified seller pair.
- **Overclaims in three cases** (frozen-20 B05, B07, B11). They were fixed afterwards, each with a regression test, and the fixes are recorded separately from the score.

### Conversation search: what was and was not evaluated

| Part | Status | Evidence |
| --- | --- | --- |
| The first search of a conversation | **Unchanged.** A first message that searches sends today's request on the buyer's exact words (`first_search_request`), and the first-search prompt is pinned by its SHA-256 (`FirstSearchTests` in `tests/test_scout_conversation.py`; the cards stream checks the same in `test_the_first_search_request_and_prompt_are_unchanged_by_the_cards`). So the evaluated search results still describe that search. They describe main as it stands, which already differs from the locked version of the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) through later fixes such as [#608](https://github.com/han33-dotcom/TechScout/issues/608); today's search on the development requests is in [development-607](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/development-607/README.md). They do not describe the decision to ask the budget first, or any later turn. | [#289](https://github.com/han33-dotcom/TechScout/issues/289) and the evaluation above |
| The reader | **Development only:** the 60 visible messages of the reader test, 60 / 60 right and nothing loosened (run 3). | [reader development runs](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/reader-583/development-runs.md) |
| Whole conversations | **Development only:** six development conversations, live ([#592](https://github.com/han33-dotcom/TechScout/issues/592)). Rules 1-3 (no lost ceiling or used refusal, no rejected offer shown again, no fact without a page read in that turn) held in every turn; rule 4 (ends with suitable options or a correct "nothing found") in 5 of 6 on the first run and 6 of 6 after four fixes made on those very conversations. The builder wrote and saw their checks, so they show the code works live, not that unseen conversations would pass. Two of the fixes (the storage-size switch and "first"/"second") were changed again after the review of [#592](https://github.com/han33-dotcom/TechScout/issues/592), after the re-runs: the re-runs ran the earlier versions. | [development conversations](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/reader-583/development-conversations-runs/2026-12-03/README.md) |
| Offline | Synthetic shops and scripted models: the worked conversations of the design, hostile buyer and shop text, limits, Stop, restarts and disk failures. | `tests/test_scout_conversation*.py`, `tests/test_scout_chat_page.py` |
| **Not run** | The sealed half of the reader test (test A), and the paid gate on whole conversations ([#591](https://github.com/han33-dotcom/TechScout/issues/591), tests B and C). Until they run, the honest claim is "works in offline tests and on development conversations; live follow-up quality on unseen conversations not measured". | |
| The multi-step run (`steps`, the default) | **Development only:** the same six conversations, live on `steps` (3 Dec). Rules 1-3 held in all 30 turns; rule 4 in 5 of 6. V2 never applied 256GB because the scripted buyer never answered the swap question, and `table` fails it the same way at the same code. One gap was fixed and re-run: the can't-tell line for "would used be cheaper?". Questions about shown cards take 35-83 s on `steps`, against about 10 s on the table. | [steps runs](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/acceptance/scout/reader-583/development-conversations-runs/2026-12-03-steps/README.md), `tests/test_scout_conversation_steps.py` |

## Limitations

- **Delivered totals need a published fee.** Shops that compute the fee at checkout (Mobileleb, iSolved, OutGeeked, Classic Phones) stay "fee to confirm", because cart and checkout are never read.
- **Condition and VAT.** New condition and VAT are often not stated, so they show as open facts.
- **Blocked shops.** Shops behind bot challenges or blocks (Class Cellulars, Mojitech, PC and Parts, Ayoub, Expert-Zone, DSLR Zone, Carrefour) are not read.
- **Shop list.** The directory is a fixed, reviewed list, and new shops need a detection run. It lives in the catalogue database ([shop directory](shop-directory.md)), separate from `config/sources.json`; merging the two is a team decision.
- **The TechScout page is the product.** The scout runs from its CLI and its page (hosted per [hosted demo](deployment.md)), not the older buyer API and worker, which belong to the retired flow and are not extended (team decision, 1 Dec 2026). The older React UI was removed from main and is kept at the `archive/react-ui` tag.
- **Summary claims are matched by wording.** The summary check ([#414](https://github.com/han33-dotcom/TechScout/issues/414)) reads English in full and Arabic and Arabizi stock, "new" and "cheapest" wording; other claim wording in Arabic or Arabizi, and claims phrased in ways the patterns do not list, pass unchecked and stay labelled as the assistant's summary. "It" in a sentence that names no shop is read as the shops of the sentence before, or as "at least one offer". A colour or a feature without a figure (Wi-Fi, 5G) is not checked. How often the summaries of the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) made such claims is counted after [#308](https://github.com/han33-dotcom/TechScout/issues/308) and [#382](https://github.com/han33-dotcom/TechScout/issues/382).
