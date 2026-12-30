# Architecture

This page covers the TechScout page and the Agentic engine behind it: the components and what each one owns, the
configuration and who sets it, the external services and what happens when each is down, and the buyer's route through
a message.

The engine's design is in [its README](../app/agentic/README.md), its tools, limits and checks in
[tool-contracts.md](tool-contracts.md), the page's HTTP interface in [scout-demo-api.md](scout-demo-api.md), and the
intended behaviour in the [buyer product contract](buyer-product-contract.md).

Two earlier versions of the product are no longer on `main`: the first buyer flow (its API, accounts, workers and React
interface) and the first engine, called Scout. Both are at the [`v1.0-course`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course) tag, where
[this page](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/architecture.md) describes them too. The folder `app/scout` kept its name: it holds the page
and everything the engine reads shops with.

## Components

```mermaid
flowchart LR
    buyer([Buyer in a browser])
    retailer([Shop's own site])

    subgraph local["The page's server (python -m app.scout.server)"]
        server["Page and conversation API<br/>server.py, page.py, conversation_api.py"]
        runner["Turn runner, ledger holds<br/>agentic_turns.py"]
        loop["Agentic engine<br/>app/agentic/agent.py"]
        check["Checker<br/>app/agentic/verify.py"]
        tools["Shop tools<br/>tools.py: search, open"]
        search["Catalogue-first search<br/>catalog.py"]
        readers["Shop readers<br/>storefronts.py, web.py, robots.py"]
        localcat[("var/scout-catalog/<br/>shop snapshots")]
        store[("var/scout-conversations/")]
    end

    subgraph gh["GitHub Actions"]
        catwf["Catalogue workflow<br/>refresh, publish, health, prune"]
        repair["Repair agent<br/>app/scout/repair.py"]
        issue[["catalogue-health issue"]]
    end

    openrouter[(OpenRouter<br/>model, web search)]
    lebtech[(LebTech<br/>MCP server)]
    ledger[("Shared ledger<br/>app/accounting.py<br/>Neon Postgres")]
    catdb[("Catalogue database<br/>snapshots, shop directory<br/>Neon Postgres")]
    shops[(Lebanese shops)]

    buyer -- "message" --> server --> runner --> loop
    server --> store
    loop -- "search, open pages" --> tools --> search --> localcat
    search & tools --> readers --> shops
    loop -- "leads" --> lebtech
    loop -- "draft" --> check -- "problems, up to 3 checks" --> loop
    check -- "checked cards" --> server
    runner -- "hold, settle" --> ledger
    runner --> openrouter
    localcat -. "fetched, hash-checked" .- catdb
    buyer -. "Open at shop link" .-> retailer

    catwf -- "page reads booked" --> ledger
    catwf --> shops
    catwf -- "publish, prune" --> catdb
    catwf -- "alerts" --> issue --> repair --> openrouter
```

### What each component owns

| Component | Code | Owns | Does not own |
| --- | --- | --- | --- |
| Page and its API | `app/scout/server.py`, `page.py`, `conversation_api.py`, `conversation_store.py`, `login.py` | The chat page and its JSON API: Host and same-origin checks, the passcode sign-in, one turn at a time per conversation, one search at a time on the server, the limits and money reservations, Stop, and saving each conversation atomically with a version check and a hashed write key. | Any judgement about offers. It shows what the turn runner returns. |
| Agentic engine | `app/agentic/agent.py` (`run_turn`, `Box`, `FUNCTIONS`), `verify.py`, `listing.py`, `lebtech.py`; `app/scout/agentic_turns.py` (`AgenticTurns`, `Meter`) for the page | Every message: one model works freely with eleven tools (the buyer's list, the catalogue search, LebTech, web search, opening shop pages, compare, `final_answer`), within 120 s, 20 tool calls, 2 web searches, 6 LebTech calls and the turn's money. Code checks the draft (`verify.check`): quotes on pages opened in this turn, prices within 1%, the hard maximum, stock, condition, the message's amounts and links. Failures go back to the model; after three checks failed picks are dropped. The page's cards from the checked picks; the list and the offers shown, saved with each reply. Every model call and web search held and settled in the shared ledger ([tool contracts](tool-contracts.md#the-agentic-engines-tools)). | Reading shops (`Tools` and `SafeWeb`), the conversation API's limits, lanes and saving, identity: it never claims an exact match. |
| Shop tools | `app/scout/tools.py` | `search` and `open`. Each read becomes an observation. A host outside the directory is refused (`OUT_OF_DIRECTORY`), except the one page `allow_link` admits. | Ranking decisions about which offer is best. |
| Evidence store | `app/scout/evidence.py` | Observations `P1..` (products) and `T1..` (pages), each with the URL read, UTC time, SHA-256 of the response and the text the model saw. | Anything from an earlier turn: it lives for one turn. |
| Catalogue-first search | `app/scout/catalog.py` (`ShopSearch`) | Searching each shop's daily snapshot when it is at most 36 h old, asking the others live, one ranking across both, `ensure_snapshot` at start-up and before each turn. Shops on trial are skipped. | Offers: a catalogue hit is a lead, and an offer comes from a page opened in the turn. |
| Shop readers | `app/scout/storefronts.py`, `app/scout/web.py` (`SafeWeb`), `app/scout/robots.py` | Reading Shopify (UCP catalog interface, storefront JSON), WooCommerce Store API, merchant feeds and schema.org pages. HTTPS GET only (plus the read-only UCP catalog call), public addresses only, robots.txt, per-shop pacing and caps, 429 back-off, bot challenges stop the read, cart, checkout and account paths refused. | Bypassing a challenge or a block. |
| Shop directory and admission | `app/scout/shop_store.py` (tables `catalog.shops`, `shop_events`, `shop_admissions`, `blocked_hosts`), `app/scout/shops.py`, `app/scout/admission.py` ([shop directory](shop-directory.md)) | Which shops are read, their status (candidate, trial, live, disabled, rejected, blocked), platform and `nightly_refresh` flag, with append-only history. A new shop joins only by passing the [admission contract](shop-admission.md) in code (Shop discovery, Shop trial mode `admit`); a trial shop goes live from the reading queue's first full read (`app/scout/shop_trials.py`); team decisions go through the Shop decision workflow. No pull request changes the directory. | |
| Model provider | `app/openrouter.py`, `app/model_provider.py`, `app/inference.py` | The pinned OpenRouter route from `var/inference.json` for the repair agent and the shop-terms refresh: structured output, input-size limits, and the ledger reservation around each call (`JobBudget`). | The engine's calls: `app/scout/agentic_turns.py` sends those. |
| Shared ledger | `app/accounting.py` (`Ledger`) | Every model call and every catalogue page read is reserved before it is sent and settled after. Per-job limits: a `buyer` job is 40 model calls and USD 1; the `catalogue` scope's daily cap is calculated from the shop directory ([shared accounting](shared-accounting.md)); `maintenance` is 30 paid calls and USD 3 a day. Fail-closed: without the ledger nothing is sent. | |
| Catalogue store | `app/scout/catalog_store.py` | The `catalog` schema on Neon: runs, gzip snapshots with SHA-256, evaluation locks, pinning and 7-day pruning. `fetch` checks each snapshot's hash before writing it. | The ledger (a separate database login and schema). |
| Catalogue refresh | `app/scout/catalog_refresh.py` | One priced file per shop in `var/scout-catalog/<shop_id>.json`, Decimal-string prices, null for unknown, daily or catch-up mode, per-shop status (`ok`, `failed`, `rate_limited`, `blocked`, `budget`, `skipped`). | |
| Catalogue workflow | `.github/workflows/catalog.yml` | The nightly run: lock check, once-a-day guard, ledger check, refresh, publish, health checks, prune; the 04:15 UTC watchdog. | |
| Reading queue | `app/scout/catalog_catchup.py`, `app/scout/shop_trials.py`, `.github/workflows/catalog-catchup.yml` ([server reads](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/server-reads.md#the-reading-queue-575)) | One job for every shop with unfinished reading, trial or live, one shop at a time: on the hosted TechScout page's server at night, on a GitHub runner by day. A failed shop is recorded and skipped. A trial shop's complete read is checked straight away: live, or a `shop-review` issue. | Refreshing finished shops (the nightly run). |
| Cloudflare timer | `ops/catalog-timer` | Starting the three automatic jobs (nightly run, reading queue, weekly discovery) and confirming each run appeared, because GitHub's own cron is delayed or dropped under load. GitHub's crons are the backup and skip when the timer's run did the work. | |
| Health alerts | `app/scout/catalog_health.py` | `read_status`, `row_count`, `priced_share`, `run_deadline`, `budget`, `catch_up_budget`, `catch_up_stuck` and `not_fresh` alerts as one JSON line each on the `catalogue-health` issue, without duplicates. | |
| Repair agent | `app/scout/repair.py`, `.github/workflows/catalog-repair.yml` | Diagnosing a flagged shop and commenting either a registry fix that passes the code checks (as Shop decision inputs) or its diagnosis. Off until `CATALOG_REPAIR_ENABLED` is `true`. | Applying a fix: a person runs the Shop decision workflow. |
| Overview data | `app/scout/overview.py` ([data shapes](overview-data.md)) | Read-only JSON for the team's screens: the catalogue with alerts and repairs, the shop-review queue with re-derived admission checks, and spend from the ledger. | Any decision or write: those stay in GitHub. |
| Team console | `app/scout/admin.py` ([console](admin-console.md)) | `/admin` on the TechScout page's server for the three team logins: GitHub App sign-in, the overview data and shop history as tabs, and approve, reject or block on an open `shop-review` issue by starting the Shop decision workflow as the signed-in member. | Writing the directory itself, holding a write login of its own, or any decision GitHub does not re-check. |
| Evaluation | [`eval/`](../eval/README.md) | Running and grading the evaluations, and rebuilding every committed result table. | |

## Configuration

### Files

| File | What it holds | Who sets it | In git |
| --- | --- | --- | --- |
| `var/shop-directory/` | The directory written from the database on the first read (database source) | `shops.load()`; the TechScout page again when a new catalogue snapshot arrives | No |
| `config/ucp-agent-profile.json` | The public agent profile named in every Shopify catalog call (catalog search and lookup only) | The team; served through the jsDelivr mirror of this repository | Yes |
| `config/inference.example.json` | The shape of the inference settings | The team | Yes |
| `var/inference.json` | The pinned OpenRouter model, serving provider, rates, data-collection setting | Each developer copies it from the team; CI writes it from the `TECHSCOUT_INFERENCE_JSON` secret for the repair agent | No |
| `.env` | `OPENROUTER_API_KEY` | Each developer | No |
| `var/scout-catalog/` | Shop snapshots and `_snapshot.json` (which run each came from) | `catalog refresh` or `catalog_store fetch` | No |
| `var/scout-conversations/` | One JSON file per conversation (deleted after 30 untouched days) and `day-spend.json`, the page's spend for the UTC day | The conversation API | No |
| `ops/catalog-timer/wrangler.toml` | The timer's name, crons and repository | The team; deployed with `wrangler deploy` | Yes |

### Environment variables

| Variable | Read by | Who sets it | When it is missing |
| --- | --- | --- | --- |
| `OPENROUTER_API_KEY` | `app/scout/agentic_turns.py` (`AgenticTurns.deps`), the repair agent, the shop-terms refresh | Each developer in `.env`; repository secret for the repair workflow; Parameter Store secret for the hosted page | No model call can be made: a turn fails before any paid call and the buyer gets the retry notice. |
| `TECHSCOUT_INFERENCE_CONFIG` | `app/inference.py` | Optional path override for `var/inference.json`; the repair workflow points it at a runner temp file | The default `var/inference.json` is used. |
| `TECHSCOUT_INFERENCE_JSON` | `catalog-repair.yml` | Repository secret | The repair job stops before any call. |
| `TECHSCOUT_ACCOUNTING_URL`, `TECHSCOUT_ACCOUNTING_PROJECT` | `app/accounting.py` (`Ledger.configured`) | Each developer's own restricted login, exported in the shell; a repository secret and variable in the workflows | `BudgetDenied`: nothing is sent (fail-closed). The Catalogue workflow stops at "Are the ledger settings present?". |
| `TECHSCOUT_CATALOG_URL` | `app/scout/catalog_store.py`, `ShopSearch.ensure_snapshot` | Read-only login for developers; writer login as a repository secret for the Catalogue workflow | Runs use the local `var/scout-catalog/` as it is, and shops without a fresh file are asked live. |
| `TECHSCOUT_SHOPS_SOURCE`, `TECHSCOUT_SHOPS_FILE` | `shops.load()`, the admission helpers | `database` (the default); `folder` with `TECHSCOUT_SHOPS_DIR` for local runs without a database; a lock's exported `shops.json` for evaluation runs | `database`: a missing database login is an error, never a fallback. |
| `TECHSCOUT_CATALOG_MAX_AGE_HOURS` | `app/scout/catalog.py` | Optional, for an evaluation window | 36 hours. |
| `TECHSCOUT_UCP_PROFILE_URL` | `app/scout/storefronts.py` | Optional | The jsDelivr address of `config/ucp-agent-profile.json`. |
| `TECHSCOUT_DEMO_BIND`, `PORT`, `TECHSCOUT_DEMO_ORIGIN`, `TECHSCOUT_DEMO_PASSCODE` | `app/scout/server.py` (`settings`) | `ops/aws-demo/server-deploy.sh` and Parameter Store for the [hosted demo](deployment.md) | `127.0.0.1:8010`, no passcode. Off loopback the server refuses to start without an origin and a passcode of 12+ characters. |
| `TECHSCOUT_INFERENCE_JSON` (demo) | `app/scout/server.py` (`write_inference`) | Parameter Store secret for the hosted TechScout page | `var/inference.json` or `TECHSCOUT_INFERENCE_CONFIG` is used. |
| `TECHSCOUT_CONVERSATIONS_DIR` | `app/scout/conversation_store.py` | Optional | `var/scout-conversations/`. |
| `TECHSCOUT_DAY_USD` | `app/scout/conversation_api.py` | Optional: the page's spending cap per UTC day | USD 5. |
| `TECHSCOUT_ADMIN_LOGINS`, `TECHSCOUT_GITHUB_APP_CLIENT_ID`, `TECHSCOUT_GITHUB_APP_CLIENT_SECRET` | `app/scout/admin.py` (`admin_settings`) | Parameter Store secrets for the hosted TechScout page; your environment locally | No `/admin` (404). Only some of them: the server refuses to start. |
| `GITHUB_TOKEN`, `GITHUB_REPOSITORY`, `CATALOG_HEALTH_ISSUE` | `app/scout/catalog_health.py`, repair agent | GitHub Actions; `CATALOG_HEALTH_ISSUE` is a repository variable | Alerts are printed, not posted. |
| `CATALOG_REPAIR_ENABLED` | `catalog-repair.yml` | Repository variable | The repair agent runs only when dispatched by hand. |
| `GITHUB_TOKEN` (Worker secret) | `ops/catalog-timer` | Set with `ops/catalog-timer/set-token.ps1`: fine-grained, this repository, Actions read and write, expiring | The timer cannot dispatch; GitHub's own crons are the backup. |

The ordinary test suite needs none of these. It uses synthetic shops on `httpx2.MockTransport`, scripted
models and SQLite fixtures; CI adds a disposable Postgres (`TEST_DATABASE_URL`).

## External dependencies and failure behaviour

| Dependency | Used for | When it is down or refuses |
| --- | --- | --- |
| **OpenRouter (the repair agent)** | Diagnosing a flagged shop | The repair stops and says so on the issue; the catalogue run is not affected. |
| **Neon: shared ledger** | Reserving and settling model calls and catalogue page reads | Fail-closed. The Catalogue workflow stops before reading any shop. Outstanding reservations are kept and settled after recovery. A conversation turn that cannot reach the ledger fails with a plain notice; its reservation counts against the conversation's money as uncertain, never as zero. |
| **Neon: catalogue store** | Fetching the latest snapshots at start-up and before each turn; publishing the nightly run | A turn goes on with the local `var/scout-catalog/` files. A shop whose file is over 36 h old, or missing, is asked live, and the search result names it (`searched_live`). A failed publish leaves the previous snapshots in place. |
| **Lebanese shops** | Search, product reads, policy pages, the nightly catalogue | A shop that times out or answers 5xx is reported in that search's `failed_shops`; the others still answer. A 429 is retried once after the shop's `Retry-After` (at most 8 s), then the shop is slowed for the run. A robots.txt answered with 429 or 5xx blocks the host as `RATE_LIMITED`, not as a refusal. A bot challenge or three 403s stop the shop as `blocked`; challenges are never bypassed. In the nightly run a failed shop keeps its last snapshot, marked not fresh, and raises a `read_status` alert. |
| **Cloudflare (timer)** | Starting the nightly run, the reading queue and weekly discovery on time | GitHub's own crons are the backup; each skips when the timer's run did the work. The nightly backup is at 01:47 UTC. The 04:15 UTC watchdog raises `run_deadline` if no automatic run finished by 06:00 Beirut. |
| **GitHub** | Actions for the nightly run, health alerts and the repair agent; the jsDelivr mirror of the UCP profile | No refresh runs, so snapshots age. After 36 h buyer searches ask shops live, which is slower and more often rate-limited, but still answers. No alerts or repair PRs are posted. The UCP agent profile is served from jsDelivr's mirror of this repository, not from GitHub directly. Buyer searches on a laptop do not need GitHub. |
| **OpenRouter (the Agentic engine)** | Each model call of an agentic turn: `openai/gpt-6.2-sol`, provider `openai` only, no fallback | No retry inside the turn. A call that fails ends the turn as `model_error`; a reply with no message ends it as `malformed`. The buyer gets "The search couldn't finish just now. Try again." with a retry, no card, and the list stays as the last good turn left it. What the turn spent is kept: a cost OpenRouter does not report keeps its whole hold. |
| **OpenRouter web search** | The `web_search` tool: one separate call with OpenRouter's search tool (native engine, at most 4 steps or USD 0.50), at most 2 per turn | The model gets `tool_failure` and goes on with its other sources. An unknown search count keeps the whole USD 1 hold. |
| **LebTech's public MCP server** (`lebtechlb.com/api/mcp`) | `search_lebtech`, `get_product_prices`, `cheapest_in_category`, `price_history`: leads from Lebanese shops, never evidence | No key. Calls are spaced 2.1 s apart, time out after 20 s and are kept for an hour; 6 per turn. When it is down the model gets `lebtech_unavailable` and goes on with the catalogue, the web and the pages. Only the model's short query is sent, never the buyer's message. |
| **Shop pages the engine opens** | `open_page`, `open_pages`, `search_catalogue` | Robots rules, per-shop pacing and caps, bot challenges never bypassed. A page that does not open gives the model its error code; a pick on it is refused ("not opened in this turn") and dropped after three checks. A seller outside the directory is read once, for that page only, and labelled. |

## The Agentic engine

`AgenticTurns` is the conversation API's turn runner, so the limits, lanes, Stop, saving and the day's spend stay the
API's. Its evaluation is stage 2 of [#614](https://github.com/han33-dotcom/TechScout/issues/614)
([results](../acceptance/scout/agentic-experiment/stage-2/RESULTS.md)). Every tool, its errors, the limits, the checks
and the state are in [tool-contracts.md](tool-contracts.md#the-agentic-engines-tools).

```mermaid
flowchart LR
    page([Chat page])
    api["Conversation API<br/>conversation_api.py"]
    runner["AgenticTurns, Meter<br/>app/scout/agentic_turns.py"]
    loop["run_turn, Box<br/>app/agentic/agent.py"]
    check["verify.check, strip_failed<br/>app/agentic/verify.py"]
    tools["Tools, SafeWeb<br/>directory, robots, caps"]
    lebtech[(LebTech MCP)]
    openrouter[(OpenRouter<br/>model, web search)]
    ledger[("Shared ledger")]
    store[("var/scout-conversations/")]

    page -- "POST, GET" --> api --> runner --> loop
    loop -- "tool calls" --> tools & lebtech
    loop -- "model, web_search" --> runner -- "hold, settle" --> ledger
    runner --> openrouter
    loop -- "final_answer" --> check -- "problems (up to 3 checks)" --> loop
    check -- "checked picks" --> runner -- "cards, list, state" --> api --> store
```

## The buyer's route

The buyer types on the chat page. Each message is one turn in the search lane. The page shows "searching", then "writing". The model updates the buyer's list from their words, searches, opens shop pages and drafts its answer; code checks the draft and sends back what fails. The buyer then sees the reply, numbered cards (picks first, then alternatives labelled with why they do not fit), links it could not check, an optional question and the list line, which says what changed and "say undo". Each card links to the shop's own page, where the buyer buys. Stop ends the turn before its next step. If the turn fails, the buyer sees "The search couldn't finish just now. Try again." and can type again; nothing from the failed turn is kept. The next message can refer to earlier cards ("the second one"); any claim about them needs the page opened again. The tests of this route are in [tool-contracts.md](tool-contracts.md#tested-at-the-interface).
