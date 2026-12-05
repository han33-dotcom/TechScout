# Architecture

This page covers criterion 12 (engineering quality) for the scout agent, the one implementation under
development ([`AGENTS.md`](../AGENTS.md)). It lists the components and what each one owns, the
configuration and who sets it, the external services and what happens when each is down, and the
buyer's route through a search. It ends with a broken-contract demonstration: a targeted test fails
when a contract is broken, and the end-to-end workflow still completes on the real code.

Since 5 Dec 2026 the TechScout page answers conversations with the **Agentic engine** (`TECHSCOUT_ENGINE=agentic`)
instead of Scout. It is covered in [The Agentic engine](#the-agentic-engine) below; its tool contracts are in
[tool-contracts.md](grading/tool-contracts.md#the-agentic-engines-tools).

The HTTP interface of the TechScout page is in [scout-demo-api.md](scout-demo-api.md). The agent loop,
the shop reads and the checker's rules are explained in [scout-agent.md](scout-agent.md). The intended
behaviour is defined in the [buyer product contract v2](buyer-product-contract.md).

The FastAPI buyer API, accounts and the run worker under `app/` are kept as infrastructure. The React
UI of the retired flow was removed on 1 Dec 2026 and is kept at the `archive/react-ui` tag. They belong to the retired flow and are not extended: the hosted TechScout page is the product
([`AGENTS.md`](../AGENTS.md), decision of 1 Dec 2026; [#315](https://github.com/han33-dotcom/TechScout/issues/315) is the TechScout page in Mohammad's design).
They are left out of this page.

## Components

```mermaid
flowchart LR
    buyer([Buyer in a browser])
    retailer([Retailer's own site])

    subgraph local["Scout process (laptop, python -m app.scout.server)"]
        server["Demo server<br/>app/scout/server.py"]
        loopA["Design A: tool loop<br/>app/scout/agent.py"]
        teamC["Design C: team<br/>app/scout/pipeline.py<br/>orchestrator, search agent, verifiers"]
        tools["Tools<br/>app/scout/tools.py<br/>search, open, read, shop_info"]
        evidence["Evidence store<br/>app/scout/evidence.py<br/>P1.., T1.. with URL, UTC time, SHA-256"]
        verify["Code verifier<br/>app/scout/verify.py<br/>check_offers"]
        search["Catalogue-first search<br/>app/scout/catalog.py ShopSearch"]
        readers["Shop readers<br/>storefronts.py, web.py SafeWeb, robots.py"]
        provider["Model provider<br/>app/openrouter.py, app/model_provider.py"]
        localcat[("var/scout-catalog/<br/>shop snapshots")]
    end

    subgraph gh["GitHub Actions"]
        catwf["Catalogue workflow<br/>catalog.yml: refresh, publish, health, prune"]
        health["Health alerts<br/>app/scout/catalog_health.py"]
        repair["Repair agent<br/>catalog-repair.yml, app/scout/repair.py"]
        issue[["catalogue-health issue"]]
        pr[["Shop decision inputs on the alert issue<br/>(a person runs them)"]]
    end

    timer["Cloudflare timer<br/>ops/catalog-timer"]
    openrouter[(OpenRouter)]
    ledger[("Shared ledger<br/>app/accounting.py<br/>Neon Postgres")]
    catdb[("Catalogue store<br/>app/scout/catalog_store.py<br/>Neon Postgres")]
    shops[(Lebanese shops<br/>directory: catalog.shops)]

    buyer -- "POST /api/runs, GET /api/runs/id" --> server
    server --> loopA & teamC
    loopA & teamC --> tools
    loopA & teamC --> provider
    loopA & teamC -- "proposed offers" --> verify
    tools --> search --> localcat
    search --> readers
    tools --> readers --> shops
    tools --> evidence
    verify -- "reads only" --> evidence
    verify -- "checked offer cards" --> server
    provider -- "reserve, dispatch, settle" --> ledger
    provider --> openrouter
    localcat -. "fetch at run start (hash-checked)" .- catdb
    buyer -. "Open at shop link" .-> retailer

    timer -- "workflow_dispatch" --> catwf
    catwf -- "page reads booked" --> ledger
    catwf -- "read" --> shops
    catwf -- "publish, prune" --> catdb
    catwf --> health -- "alert comment" --> issue
    catwf -- "workflow_run" --> repair
    repair -- "reads alerts" --> issue
    repair -- "model calls booked" --> ledger
    repair --> openrouter
    repair --> pr
```

### What each component owns

| Component | Code | Owns | Does not own |
| --- | --- | --- | --- |
| TechScout page | `app/scout/server.py` | The local page and its JSON API: one search at a time on `/api/runs`, the clarifying-question round trip, refusing answers that need the question to make sense, same-origin and Host checks, saving each finished run to `var/scout-runs/`. With `TECHSCOUT_CONVERSATION=on` it also mounts the conversation API with the real turns, the same search runner, catalogue and ledger, and serves the chat page ([below](#conversation-search)). | Any judgement about offers. It shows what the runner returns. |
| Agentic engine | `experiments/agentic/agent.py` (`run_turn`, `Box`, `FUNCTIONS`), `verify.py`, `listing.py`, `lebtech.py`; `app/scout/agentic_turns.py` (`AgenticTurns`, `Meter`) for the page | With `TECHSCOUT_ENGINE=agentic`, every typed conversation message: one model works freely with eleven tools (the buyer's list, Scout's catalogue search, LebTech, web search, opening shop pages, compare, `final_answer`), within 120 s, 20 tool calls, 2 web searches, 6 LebTech calls and the turn's money. Code checks the draft (`verify.check`): quotes on pages opened in this turn, prices within 1%, the hard maximum, stock, condition, the message's amounts and links. Failures go back to the model; after three checks failed picks are dropped. The page's cards from the checked picks; the list and the offers shown, saved with each reply. Every model call and web search held and settled in the shared ledger ([tool contracts](grading/tool-contracts.md#the-agentic-engines-tools)). | Reading shops (Scout's `Tools` and `SafeWeb`), the conversation API's limits, lanes and saving, identity ("Exact match" is never claimed). |
| Scout Loop (design A) | `app/scout/agent.py` (`ScoutAgent`) | One model that reads the buyer's words and, each turn, calls up to six tools in parallel or finishes with proposed offers. Turn and time limits (research by 62 s, final call by 92 s). One retry per failed call, then a deterministic fallback answer. | Prices, stock, condition or any fact shown as checked. |
| Scout Orchestrator (design C) | `app/scout/pipeline.py` (`ScoutPipeline`, `orchestrator='llm'`) | An orchestrator agent that plans, delegates to a search agent (queries, then which leads to verify) and to verifier agents (each judges a few listings in parallel), reviews their result and writes the answer. | The same as Scout Loop: it shares the tools, the evidence store and the checker. |
| Tools | `app/scout/tools.py` | `search`, `open`, `read`, `shop_info`. Each read becomes an observation. A host outside the directory is refused (`OUT_OF_DIRECTORY`), except the one page of a buyer's own link. | Ranking decisions about which offer is best. |
| Evidence store | `app/scout/evidence.py` | Observations `P1..` (products) and `T1..` (pages), each with the URL read, UTC time, SHA-256 of the response and the text the model saw. Quote matching (`contains_quote`). | Anything from an earlier run: it lives for one run. |
| Code verifier | `app/scout/verify.py` (`check_offers`) | What the buyer is told is true: price, currency and stock from shop data read in this run, Decimal money, quotes that must occur in the cited observation, identity that can only be downgraded, condition "new" only with evidence, used or refurbished offers excluded without the buyer's opt-in, hard budget ceilings, outlier prices never verified, and summaries whose amounts must match a read price. | Choosing queries or reading pages. |
| Catalogue-first search | `app/scout/catalog.py` (`ShopSearch`) | Searching each shop's daily snapshot when it is at most 36 h old, asking the others live, one ranking across both, `ensure_snapshot` at run start, the `catalog` record in every run. Shops on trial are skipped. | Offers: a catalogue hit is a lead, and an offer comes from a page read in the run. |
| Shop readers | `app/scout/storefronts.py`, `app/scout/web.py` (`SafeWeb`), `app/scout/robots.py` | Reading Shopify (UCP catalog interface, storefront JSON), WooCommerce Store API, merchant feeds and schema.org pages. HTTPS GET only (plus the read-only UCP catalog call), public addresses only, robots.txt, per-shop pacing and caps, 429 back-off, bot challenges stop the read, cart, checkout and account paths refused. | Bypassing a challenge or a block. |
| Shop directory and admission | `app/scout/shop_store.py` (tables `catalog.shops`, `shop_events`, `shop_admissions`, `blocked_hosts`), `app/scout/shops.py`, `app/scout/admission.py` ([shop directory](shop-directory.md)) | Which shops are read, their status (candidate, trial, live, disabled, rejected, blocked), platform and `nightly_refresh` flag, with append-only history. A new shop joins only by passing the [admission contract](shop-admission.md) in code (Shop discovery, Shop trial mode `admit`); a trial shop goes live from the reading queue's first full read (`app/scout/shop_trials.py`); team decisions go through the Shop decision workflow. No pull request changes the directory. | |
| Model provider | `app/openrouter.py`, `app/model_provider.py`, `app/inference.py` | The pinned OpenRouter route from `var/inference.json`, structured output, input-size limits, and the ledger reservation around each call (`JobBudget`). | Retrying beyond what the agent asks. |
| Shared ledger | `app/accounting.py` (`Ledger`) | Every model call and every catalogue page read is reserved before it is sent and settled after. Per-job limits: a `buyer` job is 40 model calls and USD 1; the `catalogue` scope's daily cap is calculated from the shop directory ([shared accounting](shared-accounting.md)); `maintenance` is 30 paid calls and USD 3 a day. Fail-closed: without the ledger nothing is sent. | |
| Catalogue store | `app/scout/catalog_store.py` | The `catalog` schema on Neon: runs, gzip snapshots with SHA-256, evaluation locks, pinning and 7-day pruning. `fetch` checks each snapshot's hash before writing it. | The ledger (a separate database login and schema). |
| Catalogue refresh | `app/scout/catalog_refresh.py` | One priced file per shop in `var/scout-catalog/<shop_id>.json`, Decimal-string prices, null for unknown, daily or catch-up mode, per-shop status (`ok`, `failed`, `rate_limited`, `blocked`, `budget`, `skipped`). | |
| Catalogue workflow | `.github/workflows/catalog.yml` | The nightly run: lock check, once-a-day guard, ledger check, refresh, publish, health checks, prune; the 04:15 UTC watchdog. | |
| Reading queue | `app/scout/catalog_catchup.py`, `app/scout/shop_trials.py`, `.github/workflows/catalog-catchup.yml` ([server reads](server-reads.md#the-reading-queue-575)) | One job for every shop with unfinished reading, trial or live, one shop at a time: on the hosted TechScout page's server at night, on a GitHub runner by day. A failed shop is recorded and skipped. A trial shop's complete read is checked straight away: live, or a `shop-review` issue. | Refreshing finished shops (the nightly run). |
| Cloudflare timer | `ops/catalog-timer` | Starting the three automatic jobs (nightly run, reading queue, weekly discovery) and confirming each run appeared, because GitHub's own cron is delayed or dropped under load. GitHub's crons are the backup and skip when the timer's run did the work. | |
| Health alerts | `app/scout/catalog_health.py` | `read_status`, `row_count`, `priced_share`, `run_deadline`, `budget`, `catch_up_budget`, `catch_up_stuck` and `not_fresh` alerts as one JSON line each on the `catalogue-health` issue, without duplicates. | |
| Repair agent | `app/scout/repair.py`, `.github/workflows/catalog-repair.yml` | Diagnosing a flagged shop and commenting either a registry fix that passes the code checks (as Shop decision inputs) or its diagnosis. Off until `CATALOG_REPAIR_ENABLED` is `true`. | Applying a fix: a person runs the Shop decision workflow. |
| Overview data | `app/scout/overview.py` ([data shapes](overview-data.md)) | Read-only JSON for the team's screens: the catalogue with alerts and repairs, the shop-review queue with re-derived admission checks, and spend from the ledger. | Any decision or write: those stay in GitHub. |
| Team console | `app/scout/admin.py` ([console](admin-console.md)) | `/admin` on the TechScout page's server for the three team logins: GitHub App sign-in, the overview data and shop history as tabs, and approve, reject or block on an open `shop-review` issue by starting the Shop decision workflow as the signed-in member. | Writing the directory itself, holding a write login of its own, or any decision GitHub does not re-check. |
| Evaluation runners | `eval/run_scout.py`, `eval/run_289.py`, `eval/scout_lock.py`, `eval/grade_blind.py` | Running request sets for A and C, evaluation locks, blind grading. | |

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
| `var/scout-runs/` | One JSON record per TechScout page or CLI run | The TechScout page and `python -m app.scout` | No |
| `var/scout-conversations/` | One JSON file per conversation (deleted after 30 untouched days) and `day-spend.json`, the page's spend for the UTC day | The conversation API, when it is switched on | No |
| `ops/catalog-timer/wrangler.toml` | The timer's name, crons and repository | The team; deployed with `wrangler deploy` | Yes |

### Environment variables

| Variable | Read by | Who sets it | When it is missing |
| --- | --- | --- | --- |
| `OPENROUTER_API_KEY` | `app/scout/__main__.py` (`make_provider`), repair agent, `app/scout/agentic_turns.py` (`AgenticTurns.deps`) | Each developer in `.env`; repository secret for the repair workflow; Parameter Store secret for the hosted TechScout page | No model call can be made. The TechScout page shows "The search could not run". With the Agentic engine, a conversation turn fails before any paid call (`OPENROUTER_API_KEY is not set`) and the buyer gets the retry notice. |
| `TECHSCOUT_INFERENCE_CONFIG` | `app/inference.py` | Optional path override for `var/inference.json`; the repair workflow points it at a runner temp file | The default `var/inference.json` is used. |
| `TECHSCOUT_INFERENCE_JSON` | `catalog-repair.yml` | Repository secret | The repair job stops before any call. |
| `TECHSCOUT_ACCOUNTING_URL`, `TECHSCOUT_ACCOUNTING_PROJECT` | `app/accounting.py` (`Ledger.configured`) | Each developer's own restricted login, loaded by `scripts/Use-LocalAccounting.ps1`; a repository secret and variable in the workflows | `BudgetDenied`: nothing is sent (fail-closed). The Catalogue workflow stops at "Are the ledger settings present?". |
| `TECHSCOUT_CATALOG_URL` | `app/scout/catalog_store.py`, `ShopSearch.ensure_snapshot` | Read-only login for developers; writer login as a repository secret for the Catalogue workflow | Runs use the local `var/scout-catalog/` as it is, and shops without a fresh file are asked live. |
| `TECHSCOUT_SHOPS_SOURCE`, `TECHSCOUT_SHOPS_FILE` | `shops.load()`, the admission helpers | `database` (the default); `folder` with `TECHSCOUT_SHOPS_DIR` for local runs without a database; a lock's exported `shops.json` for evaluation runs | `database`: a missing database login is an error, never a fallback. |
| `TECHSCOUT_CATALOG_MAX_AGE_HOURS` | `app/scout/catalog.py` | Optional, for an evaluation window | 36 hours. |
| `TECHSCOUT_UCP_PROFILE_URL` | `app/scout/storefronts.py` | Optional | The jsDelivr address of `config/ucp-agent-profile.json`. |
| `TECHSCOUT_DEMO_BIND`, `PORT`, `TECHSCOUT_DEMO_ORIGIN`, `TECHSCOUT_DEMO_PASSCODE` | `app/scout/server.py` (`settings`) | `ops/aws-demo/server-deploy.sh` and Parameter Store for the [hosted demo](hosted-demo.md) | `127.0.0.1:8010`, no passcode. Off loopback the server refuses to start without an origin and a passcode of 12+ characters. |
| `TECHSCOUT_INFERENCE_JSON` (demo) | `app/scout/server.py` (`write_inference`) | Parameter Store secret for the hosted TechScout page | `var/inference.json` or `TECHSCOUT_INFERENCE_CONFIG` is used. |
| `TECHSCOUT_CONVERSATION` | `app/scout/conversation_api.py` (`switched_on`), `app/scout/page.py` | `on` to switch conversation search on; the hosted TechScout page has it on in `ops/aws-demo/server-deploy.sh` since [#593](https://github.com/han33-dotcom/TechScout/issues/593) ([hosted demo](hosted-demo.md#conversation-search-switch-and-roll-back)) | Off: no conversation routes (404) and the single-search page. Only the exact value `on` switches it on. |
| `TECHSCOUT_CONVERSATION_TURNS` | `app/scout/conversation_turn.py` (`turn_mode`) | Optional | `hybrid` (default since 3 Dec 2026): code answers a question about shown cards that its answer fully covers, the multi-step run takes every other message that needs judgment (`conversation_hybrid.py`). `steps` is the multi-step run for every such message and every question; `table` is the one-step table, the fallback; `run` is the table plus re-checking spare offers before a search. Unset or any other value is `hybrid`. |
| `TECHSCOUT_ENGINE` | `app/scout/agentic_turns.py` (`engine`), read by `app/scout/server.py` when it builds the conversation turns | `agentic` in `ops/aws-demo/server-deploy.sh` for the hosted TechScout page since 5 Dec 2026 ([hosted demo](hosted-demo.md#conversation-engine-scout-or-the-agentic-experiment)) | Scout answers (`ScoutTurns`). Only `agentic` (any case, spaces trimmed) picks the Agentic engine; any other value is Scout. |
| `TECHSCOUT_CONVERSATIONS_DIR` | `app/scout/conversation_store.py` | Optional | `var/scout-conversations/`. |
| `TECHSCOUT_SCOUT_MESSAGES` | `app/scout/agent.py` (`append_messages`), read by `app/scout/server.py` and `python -m app.scout` | Optional. `append` sends a search's run state as messages that only grow, so the route can reuse the earlier ones from its prompt cache ([prompt layout](scout-agent.md), [#412](https://github.com/han33-dotcom/TechScout/issues/412)) | One user message, rewritten on every call, as evaluated. Only the exact value `append` switches it on. The hosted TechScout page sets it (`ops/aws-demo/server-deploy.sh`, [switch and roll back](hosted-demo.md#appended-messages-switch-and-roll-back)). |
| `TECHSCOUT_ADMIN_LOGINS`, `TECHSCOUT_GITHUB_APP_CLIENT_ID`, `TECHSCOUT_GITHUB_APP_CLIENT_SECRET` | `app/scout/admin.py` (`admin_settings`) | Parameter Store secrets for the hosted TechScout page; your environment locally | No `/admin` (404). Only some of them: the server refuses to start. |
| `GITHUB_TOKEN`, `GITHUB_REPOSITORY`, `CATALOG_HEALTH_ISSUE` | `app/scout/catalog_health.py`, repair agent | GitHub Actions; `CATALOG_HEALTH_ISSUE` is a repository variable | Alerts are printed, not posted. |
| `CATALOG_REPAIR_ENABLED` | `catalog-repair.yml` | Repository variable | The repair agent runs only when dispatched by hand. |
| `GITHUB_TOKEN` (Worker secret) | `ops/catalog-timer` | Set with `ops/catalog-timer/set-token.ps1`: fine-grained, this repository, Actions read and write, expiring | The timer cannot dispatch; GitHub's own crons are the backup. |

The ordinary test suite needs none of these. It uses synthetic shops on `httpx2.MockTransport`, scripted
models and SQLite fixtures; CI adds a disposable Postgres (`TEST_DATABASE_URL`).

## External dependencies and failure behaviour

| Dependency | Used for | When it is down or refuses |
| --- | --- | --- |
| **OpenRouter** | Every model call: Scout Loop, Scout Orchestrator's roles, the repair agent | A failed call is retried once. In Scout Loop, a call that times out after products were opened is instead followed by one short recovery call that must write the answer ([#519](https://github.com/han33-dotcom/TechScout/issues/519)). If the model still cannot finish, `fallback_final` lists the products read in this run as unreviewed alternatives, never as exact or best, with the warning "The model did not finish". A call that would start after 62 s (research) or 92 s (final) is not sent. In Scout Loop, each call may take the time left in its ledger window (90 s research, 120 s final, less 3 s), between 25 and 45 s. In a conversation, a reader call that fails twice leaves the list unchanged and the buyer reads "I couldn't read that just now. Try again." (on a first message the search still runs on the exact words, as today). |
| **Neon: shared ledger** | Reserving and settling model calls and catalogue page reads | Fail-closed. A buyer search cannot open its job and the TechScout page shows "The search could not run (BudgetDenied). Check the worker setup." (or the database error's type name) The Catalogue workflow stops before reading any shop. Outstanding reservations are kept and settled after recovery. A conversation turn that cannot reach the ledger fails with a plain notice; its reservation counts against the conversation's money as uncertain, never as zero. |
| **Neon: catalogue store** | Fetching the latest snapshots at run start; publishing the nightly run | A buyer run goes on with the local `var/scout-catalog/` files. A shop whose file is over 36 h old, or missing, is asked live, and the answer says so ("Searched live: no fresh catalogue for X"). A pinned evaluation run (`--catalog-run`) stops instead, so an evaluation never runs on another catalogue. A failed publish leaves the previous snapshots in place. |
| **Lebanese shops** | Search, product reads, policy pages, the nightly catalogue | A shop that times out or answers 5xx is reported in that search's `failed_shops`; the others still answer. A 429 is retried once after the shop's `Retry-After` (at most 8 s), then the shop is slowed for the run. A robots.txt answered with 429 or 5xx blocks the host as `RATE_LIMITED`, not as a refusal. A bot challenge or three 403s stop the shop as `blocked`; challenges are never bypassed. In the nightly run a failed shop keeps its last snapshot, marked not fresh, and raises a `read_status` alert. |
| **Cloudflare (timer)** | Starting the nightly run, the reading queue and weekly discovery on time | GitHub's own crons are the backup; each skips when the timer's run did the work. The nightly backup is at 01:47 UTC. The 04:15 UTC watchdog raises `run_deadline` if no automatic run finished by 06:00 Beirut. |
| **GitHub** | Actions for the nightly run, health alerts and the repair agent; the jsDelivr mirror of the UCP profile | No refresh runs, so snapshots age. After 36 h buyer searches ask shops live, which is slower and more often rate-limited, but still answers. No alerts or repair PRs are posted. The UCP agent profile is served from jsDelivr's mirror of this repository, not from GitHub directly. Buyer searches on a laptop do not need GitHub. |
| **OpenRouter (the Agentic engine)** | Each model call of an agentic turn: `openai/gpt-6.2-sol`, provider `openai` only, no fallback | No retry inside the turn. A call that fails ends the turn as `model_error`; a reply with no message ends it as `malformed`. The buyer gets "The search couldn't finish just now. Try again." with a retry, no card, and the list stays as the last good turn left it. What the turn spent is kept: a cost OpenRouter does not report keeps its whole hold. |
| **OpenRouter web search** | The `web_search` tool: one separate call with OpenRouter's search tool (native engine, at most 4 steps or USD 0.50), at most 2 per turn | The model gets `tool_failure` and goes on with its other sources. An unknown search count keeps the whole USD 1 hold. |
| **LebTech's public MCP server** (`lebtechlb.com/api/mcp`) | `search_lebtech`, `get_product_prices`, `cheapest_in_category`, `price_history`: leads from Lebanese shops, never evidence | No key. Calls are spaced 2.1 s apart, time out after 20 s and are cached for the process; 6 per turn. When it is down the model gets `lebtech_unavailable` and goes on with the catalogue, the web and the pages. Only the model's short query is sent, never the buyer's message. |
| **Shop pages through Scout's reader (the Agentic engine)** | `open_page`, `open_pages`, `search_catalogue` | The same rules as Scout: robots rules, per-shop pacing and caps, bot challenges never bypassed. A page that does not open gives the model its error code; a pick on it is refused ("not opened in this turn") and dropped after three checks. A seller outside the directory is read once, for that page only, and labelled. |

## Conversation search

Built and merged, behind `TECHSCOUT_CONVERSATION`, on on the hosted TechScout page since 3 Dec 2026 ([#593](https://github.com/han33-dotcom/TechScout/issues/593)). The buyer talks to Scout: it asks, shows options and
refines them from the buyer's reactions. Design: [conversation design](conversation-design.md) (approved 2 Dec, with
its revision table). What it does per turn is in [scout-agent.md](scout-agent.md#what-code-still-enforces); the API in
[scout-demo-api.md](scout-demo-api.md#conversation-api-behind-techscout_conversation).

One buyer message (or click) is one turn. Code guards the buyer's list; the model only proposes. A turn that shows
offers reads their pages again in that turn, so a conversation remembers what the buyer said, never what was true.

```mermaid
flowchart LR
    page([Chat page<br/>app/scout/page.py])
    subgraph api["Conversation API (app/scout/conversation_api.py)"]
        accept["Accept a turn<br/>key, version, limits, queue,<br/>USD 0.30 reserved"]
        quick["Quick lane (2)<br/>prepare"]
        searchlane["Search lane (1)<br/>run"]
        events["Events in memory<br/>progress, offer, drop"]
    end
    store[("var/scout-conversations/<br/>one file per conversation,<br/>day-spend.json")]
    subgraph turns["Turns (app/scout/conversation_turn.py, ScoutTurns)"]
        reader["Reader<br/>conversation_reader.py<br/>one model call"]
        brief["The list, guarded by code<br/>conversation.py, conversation_words.py"]
        rows["Decision table<br/>scope, question, click, refine,<br/>answer, choose, search"]
        recheck["Re-check shown cards<br/>conversation_recheck.py"]
        answer["Code-written answers<br/>conversation_answer.py"]
        undo["Undo records<br/>conversation_undo.py"]
        steps["Multi-step run (steps mode)<br/>conversation_steps.py"]
        cards["Cards as checked<br/>conversation_cards.py"]
    end
    agent["Scout search<br/>ScoutAgent, check_offers"]
    tools["Tools.open, SafeWeb<br/>directory, robots, caps"]
    ledger[("Shared ledger")]

    page -- "POST, GET ?after=n<br/>X-Conversation-Key" --> accept
    accept --> store
    accept --> quick --> reader --> brief --> rows
    rows --> recheck --> tools
    rows --> answer
    rows --> undo
    rows -- "search" --> searchlane --> agent --> tools
    searchlane -. "steps mode" .-> steps --> agent
    agent -- "checked offers" --> cards --> events
    recheck --> events
    events --> page
    reader & agent -- "reserve, settle" --> ledger
    quick & searchlane -- "turn end, version check" --> store
```

| Component | Code | Owns | Does not own |
| --- | --- | --- | --- |
| The list ("brief") | `app/scout/conversation.py`, `conversation_words.py` | What the buyer asked for across turns, each field with the turn and the buyer's quote that set it. A change counts only with a quote from this message. Stricter changes apply at once; every loosening (a higher or no maximum, used items, an offer back, a dropped need, a wider model) and a new storage size for the exact model is asked with one tap and applied only by a yes. | Deciding what a message means: that is the reader's proposal. |
| Reader | `app/scout/conversation_reader.py` | One strict model call per typed message (low effort, 20 s, one retry on a transient fault): intent, cards referred to, proposed changes with quotes, at most one question. It sees the list without quotes, at most 12 cards and the last 6 messages, never page text. | Any fact about a product, and any change by itself. |
| Turns | `app/scout/conversation_turn.py` (`ScoutTurns`) | The decision table: a scope reply, code's question, a fixed reply to a click, a choice or thanks, a refine of checked cards, an answer about shown cards, otherwise a search with the list. Every reply is code-written except a search's summary, which passes the same claim checks as a single search. Rejected offers are left out by id, by brand or model words and by listing page. | The first search: it is today's evaluated search on the exact words. |
| Re-check | `app/scout/conversation_recheck.py` | Reading a shown card again before it is shown, compared or confirmed: up to 3 pages, 10 s, 12 shop requests, through `Tools.open`; bound to the same listing and variant; `check_offers` with the list. No model call. | Showing an earlier reading as current. |
| Answers and undo | `app/scout/conversation_answer.py`, `conversation_undo.py` | Answers about shown cards from pages read in that turn, as fixed sentences filled with figures from the page; an undo for every change the list took, itself confirmed when it would loosen. | Free-text claims: no model writes these answers. |
| Cards and the multi-step run | `app/scout/conversation_cards.py`, `conversation_steps.py` | Sending each card as soon as the checker passes it, and a `drop` event when a later step of the same run drops it. With `TECHSCOUT_CONVERSATION_TURNS=hybrid` (the default) or `steps`, one tool-loop run per message that needs judgment, which may re-check, compare, search or ask (code writes the question); `hybrid` answers a question code fully covers in code instead (`conversation_hybrid.py`). | Changing the first search: cards come after its final check. |
| Store and API | `app/scout/conversation_store.py`, `conversation_api.py` | Saving conversations atomically with a version check and a hashed write key; restart recovery; 30-day purge; the limits, the money reservations, the two lanes, Stop and the events. | Calling a model or a shop: the turn runner does. |
| Chat page | `app/scout/page.py` ([#590](https://github.com/han33-dotcom/TechScout/issues/590)) | The chat when the switch is on: numbered cards inside the turn that showed them, Yes/No and "Just show me options", Undo, progress with Stop. The browser keeps each conversation's write key; all text is drawn as text. | Chips, a "Got it" line and Like, Not this one or Choose buttons (removed, decision of 2 Dec). |

**What is evaluated.** The first search is unchanged, so its evaluated results still hold for that search. The
conversation itself is measured only on development material: the reader on the 60 visible test messages, and six live
development conversations. The sealed reader half and the paid gate ([#591](https://github.com/han33-dotcom/TechScout/issues/591))
have not run, and `steps` mode has no development conversation. Details:
[scout-agent.md](scout-agent.md#conversation-search-what-was-and-was-not-evaluated).

## The Agentic engine

On the TechScout page since 5 Dec 2026, behind `TECHSCOUT_ENGINE` (decision in [decisions.md](decisions.md), 5 Dec 2026).
Its evaluation is stage 2 of [#614](https://github.com/han33-dotcom/TechScout/issues/614). It plugs into the same
conversation API as Scout: `AgenticTurns` is the API's turn runner, so the limits, lanes, Stop, saving and the day's
spend stay the API's. The design is in [the experiment's README](../experiments/agentic/README.md); every tool, its
errors, the limits, the checks and the state are in
[tool-contracts.md](grading/tool-contracts.md#the-agentic-engines-tools).

```mermaid
flowchart LR
    page([Chat page])
    api["Conversation API<br/>conversation_api.py"]
    runner["AgenticTurns, Meter<br/>app/scout/agentic_turns.py"]
    loop["run_turn, Box<br/>experiments/agentic/agent.py"]
    check["verify.check, strip_failed<br/>experiments/agentic/verify.py"]
    tools["Scout's Tools, SafeWeb<br/>directory, robots, caps"]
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

**The buyer's route with the Agentic engine.** The buyer types on the chat page; a click on a card button only asks them to type. Each message is one turn in the search lane. The page shows "searching", then "writing". The model updates the buyer's list from their words, searches, opens shop pages and drafts its answer; code checks the draft and sends back what fails. The buyer then sees the reply, numbered cards (picks first, then alternatives labelled with why they do not fit), links it could not check, an optional question and the list line, which says what changed and "say undo". Each card links to the shop's own page, where the buyer buys. If the turn fails, the buyer sees "The search couldn't finish just now. Try again." and can type again; nothing from the failed turn is kept. The next message can refer to earlier cards ("the second one"); any claim about them needs the page opened again. The tests of this route are in [tool-contracts.md](grading/tool-contracts.md#tested-at-the-interface-with-the-agentic-engine).

With Scout and the conversation switched on, the route is the chat above. The screenshots below are the real TechScout page with
the switch off (`app/scout/server.py`) served on 127.0.0.1, against the
synthetic shops of `tests/test_scout.py` (Alpha Shop on Shopify, Beta Store on WooCommerce, Gamma as a
plain HTML shop) and a scripted model. No shop, model or ledger was contacted. The model's turns are
fixed by the script; the search, the product reads, the checker and the page are the real code. The
"USD 0.004 model cost" in the footer is the scripted provider's fixed figure, not a real charge, and the
"read 2026-11-28" times are the synthetic shops' fixed clock. The script is reproduced in
[scout-demo-api.md](scout-demo-api.md#reproducing-these-examples).

**1. Request.** The buyer names what they want in their own words and picks a design (Scout Loop, design A,
is the default).

![The TechScout page with the request "Sony WH-CH520 headphones, under $50"](img/architecture/1-request.jpg)

**2. Optional clarifying question.** The request leaves the condition open and a used pair would be
cheaper, so the answer changes the recommendation. The scout asks, and does not search yet. The
question's own words ("used") are never added to the request text, so they cannot count as the buyer's
opt-in.

![The scout asks whether a used pair would be fine and which colour](img/architecture/2-question.jpg)

An answer that only makes sense next to the question is refused, because the next search reads only the
buyer's turns:

![A bare "yes" is refused with a request for a full answer](img/architecture/3-vague-answer-refused.jpg)

**3. The search.** After "Only new, in black please", a new run starts from both buyer turns. The page
shows each step live: the query sent to every shop and how many leads came back.

![The conversation and the first step, searching every shop](img/architecture/4-working.jpg)

**4. Answer with offers, links, prices before VAT and delivery, and caveats.** The model's summary is
labelled as the assistant's; the cards below it are the checked facts. Every card shows the shop's listed
price "before VAT and delivery", stock, condition and match, a link to the shop's own page and when it was
read. The white variant is out of stock, so it is shown apart. Beta Store's pair is used, which the buyer
did not accept, so the checker excludes it and names why ("listing says Used").

![The assistant's summary and the best match at USD 42.00](img/architecture/5-answer.jpg)

![All three cards: best match, checked but out of stock, checked and excluded](img/architecture/6-offer-cards.jpg)

**5. Purchase on the retailer's site.** "Open at Alpha Shop" links to the exact variant on the shop's
own site (`https://alpha.example/products/sony-ch520?variant=11` in this synthetic run). The buyer adds
it to the cart and pays there. TechScout never reads cart, checkout or account pages, holds no retailer
account and takes no payment ([buyer product contract v2](buyer-product-contract.md)); VAT and delivery
are settled on the retailer's checkout.

## Broken-contract demonstration

On 30 November 2026 three contracts were broken one at a time on a local throwaway branch
(`throwaway/392-broken-contracts`, cut from `b5a288c`, never pushed and deleted afterwards). After each break the scout's offline
tests were run; then the file was restored with `git checkout` before the next break. The outputs
below are copied from those runs (Python 3.13.7 on Windows; paths shortened to the repository root).

### 1. Float instead of Decimal

The break: the shop readers' money parser (`app/scout/storefronts.py`, `money`) returns a float.

```diff
-    return amount.quantize(Decimal('0.01')) if amount > 0 else None
+    return float(amount.quantize(Decimal('0.01'))) if amount > 0 else None   # BROKEN: float money
```

The targeted test is the catalogue's WooCommerce reader, which pins the price as an exact Decimal string. The run below also includes the Scout Loop end-to-end test and a reader test that does not catch the break:

```text
python -m unittest -v tests.test_scout_catalog_refresh.WooTests.test_store_api_listing_is_paged_with_minor_units_ranges_and_unknowns tests.test_scout.AgentLoopTests.test_search_open_and_finish_with_verified_offer tests.test_scout.StorefrontTests.test_shopify_variants_prices_in_cents_and_currency_from_meta
test_store_api_listing_is_paged_with_minor_units_ranges_and_unknowns (tests.test_scout_catalog_refresh.WooTests.test_store_api_listing_is_paged_with_minor_units_ranges_and_unknowns) ... FAIL
test_search_open_and_finish_with_verified_offer (tests.test_scout.AgentLoopTests.test_search_open_and_finish_with_verified_offer) ... ERROR
test_shopify_variants_prices_in_cents_and_currency_from_meta (tests.test_scout.StorefrontTests.test_shopify_variants_prices_in_cents_and_currency_from_meta) ... ok

======================================================================
ERROR: test_search_open_and_finish_with_verified_offer (tests.test_scout.AgentLoopTests.test_search_open_and_finish_with_verified_offer)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "tests\test_scout.py", line 416, in test_search_open_and_finish_with_verified_offer
    result = agent.run(dict(REQ))
  File "app\scout\agent.py", line 303, in run
    offers = check_offers(final, evidence, shops, request, scope=self.scope)
  File "app\scout\verify.py", line 547, in check_offers
    total = (price + fee).quantize(Decimal('0.01'))
             ~~~~~~^~~~~
TypeError: unsupported operand type(s) for +: 'float' and 'decimal.Decimal'

======================================================================
FAIL: test_store_api_listing_is_paged_with_minor_units_ranges_and_unknowns (tests.test_scout_catalog_refresh.WooTests.test_store_api_listing_is_paged_with_minor_units_ranges_and_unknowns)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "tests\test_scout_catalog_refresh.py", line 246, in test_store_api_listing_is_paged_with_minor_units_ranges_and_unknowns
    self.assertEqual((slim['title'], slim['price'], slim['condition'], slim['product_type'], slim['source']),
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
                     ('Lenovo IdeaPad Slim 3 & bag', '549.00', 'Brand New', 'Laptops', 'store_api'))
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: Tuples differ: ('Len[14 chars]im 3 & bag', '549.000000', 'Brand New', 'Laptops', 'store_api') != ('Len[14 chars]im 3 & bag', '549.00', 'Brand New', 'Laptops', 'store_api')

First differing element 1:
'549.000000'
'549.00'

+ ('Lenovo IdeaPad Slim 3 & bag', '549.00', 'Brand New', 'Laptops', 'store_api')
- ('Lenovo IdeaPad Slim 3 & bag',
-  '549.000000',
-  'Brand New',
-  'Laptops',
-  'store_api')

----------------------------------------------------------------------
Ran 3 tests in 0.043s

FAILED (failures=1, errors=1)
```

16 of the 148 tests in `test_scout`, `test_scout_contract`, `test_scout_server`, `test_scout_checker`, `test_scout_pipeline`, `test_scout_catalog_refresh` and `test_scout_shopify_catalog` failed or errored (the list is below). Two lessons:

- The catalogue test catches it as a wrong value (`'549.000000'` instead of `'549.00'`). The agent tests
  catch it because Decimal and float cannot be added (`price + fee`) or normalised, so the run stops
  instead of showing a wrong amount.
- `StorefrontTests.test_shopify_variants_prices_in_cents_and_currency_from_meta` still **passed**:
  `assertEqual(42.0, Decimal('42.00'))` is true in Python. An equality check on an amount does not prove
  the type. The tests that compare the serialised string or do arithmetic are the ones that guard it.

<details><summary>All 16 tests that failed with float money</summary>

```text
ERROR test_scout.AgentLoopTests.test_failed_call_is_retried_then_falls_back_honestly
ERROR test_scout.AgentLoopTests.test_search_open_and_finish_with_verified_offer
ERROR test_scout.AgentLoopTests.test_unverified_amounts_in_the_summary_are_replaced
ERROR test_scout.ClarifyTests.test_a_clarify_about_an_exact_product_keeps_the_offers_found
ERROR test_scout.ClarifyTests.test_a_question_for_a_vague_needs_request_is_not_shown_with_picks
ERROR test_scout_contract.AnswerWordingTests.test_the_loop_uses_the_listed_scope_by_default
ERROR test_scout_server.DemoPageTests.test_a_full_sentence_used_opt_in_reaches_the_checker
ERROR test_scout_server.DemoPageTests.test_design_c_asks_then_answers_from_the_buyer_turns_only
ERROR test_scout_pipeline.TeamTests.test_orchestrator_delegates_and_writes_the_answer
ERROR test_scout_pipeline.TeamTests.test_unverified_amounts_in_the_orchestrator_summary_are_replaced
FAIL  test_scout_pipeline.PipelineTests.test_plan_search_open_verify_and_answer_from_cards
FAIL  test_scout_catalog_refresh.FeedTests.test_a_feed_larger_than_the_page_limit_is_read
FAIL  test_scout_catalog_refresh.ShopifyTests.test_products_are_read_from_the_sitemap_and_product_js_never_products_json
FAIL  test_scout_catalog_refresh.SitemapShopTests.test_catch_up_reads_every_electronics_product_page_for_price_stock_and_condition
FAIL  test_scout_catalog_refresh.SitemapShopTests.test_daily_reads_new_and_changed_pages_plus_a_seventh_revisit
FAIL  test_scout_catalog_refresh.WooTests.test_store_api_listing_is_paged_with_minor_units_ranges_and_unknowns
```

</details>

### 2. Accepting "new" without evidence

The break: the checker (`app/scout/verify.py`, `check_offers`) takes the model's "new" when no quote
supports it, instead of naming the gap.

```diff
             condition = 'new'
+        elif claim.condition == 'new':
+            condition = 'new'   # BROKEN: the model's word accepted without evidence
         else:
             condition = 'unknown'
             gaps.append('new condition is not stated by the shop')
```

The targeted tests are the contract v2 rule "never claim new without evidence from the current run":

```text
python -m unittest -v tests.test_scout_contract.ConditionTests.test_an_offer_is_never_called_new_without_evidence_from_the_listing tests.test_scout.VerifierTests.test_condition_quote_must_exist
test_an_offer_is_never_called_new_without_evidence_from_the_listing (tests.test_scout_contract.ConditionTests.test_an_offer_is_never_called_new_without_evidence_from_the_listing) ... FAIL
test_condition_quote_must_exist (tests.test_scout.VerifierTests.test_condition_quote_must_exist) ... FAIL

======================================================================
FAIL: test_an_offer_is_never_called_new_without_evidence_from_the_listing (tests.test_scout_contract.ConditionTests.test_an_offer_is_never_called_new_without_evidence_from_the_listing)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "tests\test_scout_contract.py", line 95, in test_an_offer_is_never_called_new_without_evidence_from_the_listing
    self.assertEqual(offer.condition, 'unknown')   # the quote is not in this listing
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'new' != 'unknown'
- new
+ unknown


======================================================================
FAIL: test_condition_quote_must_exist (tests.test_scout.VerifierTests.test_condition_quote_must_exist)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "tests\test_scout.py", line 337, in test_condition_quote_must_exist
    self.assertEqual(out[0].condition, 'unknown')
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'new' != 'unknown'
- new
+ unknown


----------------------------------------------------------------------
Ran 2 tests in 0.016s

FAILED (failures=2)
```

7 of the 177 tests in `test_scout`, `test_scout_contract`, `test_scout_server`, `test_scout_checker`, `test_scout_checker_h4`, `test_scout_pipeline`, `test_scout_review`, `test_scout_probes`, `test_scout_language`, `test_scout_team_reply` and `test_scout_catalogue_matching` failed, each one a "new" claim that must stay
unknown: a quote that is not in the listing, a marketing "new" in a description, a bare "New" that is
not the listing's own option, a policy page from an unrelated blog post, and another model's spec block.

<details><summary>All 7 tests that failed with "new" accepted without evidence</summary>

```text
FAIL  test_scout.VerifierTests.test_condition_quote_must_exist
FAIL  test_scout.VerifierTests.test_new_condition_from_a_same_shop_policy_page
FAIL  test_scout_contract.ConditionTests.test_an_offer_is_never_called_new_without_evidence_from_the_listing
FAIL  test_scout_checker.NewConditionTests.test_a_bare_new_counts_only_as_the_listings_own_option_value
FAIL  test_scout_checker.NewConditionTests.test_a_shop_wide_policy_statement_counts_in_the_listed_scope
FAIL  test_scout_checker.NewConditionTests.test_marketing_new_in_a_description_is_not_new_condition
FAIL  test_scout_review.HeldOutFindingTests.test_condition_from_another_models_spec_block_does_not_count
```

</details>

### 3. Dropping the observation hash

The break: the checker stops copying the observation's SHA-256 into each offer's evidence rows, so a
card no longer names the exact response it was read from.

```diff
             evidence_rows = [dict(obs=obs.obs_id, url=product.url, read=product.endpoint, source=product.source,
-                                  observed_at=obs.observed_at.isoformat(timespec='seconds'), sha256=obs.sha256)]
+                                  observed_at=obs.observed_at.isoformat(timespec='seconds'))]   # BROKEN: no observation hash
```

**No existing test caught this.** The same 177 tests passed, and so did the full suite
(`python -m unittest discover -s tests`: "Ran 1478 tests in 353.396s", "OK (skipped=19, expected failures=2)"). The hash is written on every observation and evidence row, but no test asserts that it
reaches the offer card. This is a coverage gap, found by this demonstration.

A candidate regression test was written on the same throwaway branch. It runs Scout Loop end to end
on the synthetic shops and checks that every evidence row of every offer carries a 64-hex SHA-256 equal
to its observation's, and that the observation's hash is the hash of the bytes the shop sent:

```python
"""Candidate regression test (#392): every checked offer is bound to the hash of the response it was read from.

Offline: the synthetic shops and scripted model of tests.test_scout.
"""
import hashlib

import httpx2
import re
import unittest

from app.scout.agent import RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from tests.test_scout import ALPHA, BETA, GAMMA, PRODUCT_JS, ScriptedProvider, claim, step, web
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401


class ObservationHashTests(unittest.TestCase):
    def test_each_offer_cites_the_sha256_of_the_response_it_was_read_from(self):
        fin = dict(status='offers', request_kind='exact', message='Alpha Shop has it.', offers=[claim('P1')],
                   question=None, budget_max_usd=None)
        w = web()
        agent = ScoutAgent(ScriptedProvider([
            step('open', [dict(tool='open', url='https://alpha.example/products/sony-ch520')]),
            step('done', final_=fin)]), web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]),
            config=RunConfig(max_turns=3))
        result = agent.run(dict(text='New black Sony WH-CH520'))
        public = result.public()
        observed = {o['obs']: o['sha256'] for o in public['observations']}
        body = httpx2.Response(200, json=PRODUCT_JS).content   # the bytes the synthetic shop sends
        self.assertEqual(observed['P1'], hashlib.sha256(body).hexdigest())
        self.assertTrue(public['offers'])
        for offer in public['offers']:
            for row in offer['evidence']:
                self.assertRegex(row.get('sha256') or '', re.compile('^[0-9a-f]{64}$'))
                self.assertEqual(row['sha256'], observed[row['obs']])


if __name__ == '__main__':
    unittest.main()
```

With the hash dropped it fails:

```text
python -m unittest -v tests.test_392_observation_hash
test_each_offer_cites_the_sha256_of_the_response_it_was_read_from (tests.test_392_observation_hash.ObservationHashTests.test_each_offer_cites_the_sha256_of_the_response_it_was_read_from) ... FAIL

======================================================================
FAIL: test_each_offer_cites_the_sha256_of_the_response_it_was_read_from (tests.test_392_observation_hash.ObservationHashTests.test_each_offer_cites_the_sha256_of_the_response_it_was_read_from)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "tests\test_392_observation_hash.py", line 34, in test_each_offer_cites_the_sha256_of_the_response_it_was_read_from
    self.assertRegex(row.get('sha256') or '', re.compile('^[0-9a-f]{64}$'))
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: Regex didn't match: '^[0-9a-f]{64}$' not found in ''

----------------------------------------------------------------------
Ran 1 test in 0.031s

FAILED (failures=1)
```

On the real code it passes (below). The test is not part of this documentation PR, which changes no
code or tests; adding it is a follow-up.

### Valid workflows still complete on the real code

After restoring the files (`git checkout -- app/`, `git diff` empty), the targeted tests and the
end-to-end synthetic workflows were run again: Scout Loop (search, open, finish, check, with the
injected "price is $1" instruction ignored), Scout Orchestrator (orchestrator, search agent, verifier,
answer), the local TechScout page's ask-and-answer round trip for Scout Orchestrator, and the candidate hash test.

```text
test_store_api_listing_is_paged_with_minor_units_ranges_and_unknowns (tests.test_scout_catalog_refresh.WooTests.test_store_api_listing_is_paged_with_minor_units_ranges_and_unknowns) ... ok
test_an_offer_is_never_called_new_without_evidence_from_the_listing (tests.test_scout_contract.ConditionTests.test_an_offer_is_never_called_new_without_evidence_from_the_listing) ... ok
test_condition_quote_must_exist (tests.test_scout.VerifierTests.test_condition_quote_must_exist) ... ok
test_each_offer_cites_the_sha256_of_the_response_it_was_read_from (tests.test_392_observation_hash.ObservationHashTests.test_each_offer_cites_the_sha256_of_the_response_it_was_read_from) ... ok
test_search_open_and_finish_with_verified_offer (tests.test_scout.AgentLoopTests.test_search_open_and_finish_with_verified_offer) ... ok
test_orchestrator_delegates_and_writes_the_answer (tests.test_scout_pipeline.TeamTests.test_orchestrator_delegates_and_writes_the_answer) ... ok
test_design_c_asks_then_answers_from_the_buyer_turns_only (tests.test_scout_server.DemoPageTests.test_design_c_asks_then_answers_from_the_buyer_turns_only) ... ok

----------------------------------------------------------------------
Ran 7 tests in 0.125s

OK
```

The full suite on the restored tree: every break was undone with `git checkout` and `git diff` was empty, so `app/` is the same code as the local run before the demonstration in the table below (1478 tests, OK).

## Test suite

| Where | Python | Tests | Time | Result |
| --- | --- | --- | --- | --- |
| [CI run 46434373002](https://github.com/han33-dotcom/TechScout/actions/runs/46434373002) on `main` at `b5a288c` (the base of this page), job [`test`](https://github.com/han33-dotcom/TechScout/actions/runs/46434373002/job/141902270797), SQLite | 3.11 | 1478 | 120.6 s | OK (skipped=19, expected failures=2) |
| Same job, Postgres (`TEST_DATABASE_URL`) | 3.11 | 1478 | 165.2 s | OK (expected failures=2) |
| Local, Windows, before the demonstration | 3.13.7 | 1478 | 264.4 s | OK (skipped=19, expected failures=2) |

The CI job also migrates Postgres and loads the fixtures, and
the `build` job checks the local stack. The 19 tests skipped in the SQLite pass run in the Postgres pass, which skips none. A
passing suite does not show that the scout gives buyers useful answers; that is what the evaluation
([#289](https://github.com/han33-dotcom/TechScout/issues/289)) measures.

