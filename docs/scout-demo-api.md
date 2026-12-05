# Scout demo server API

`python -m app.scout.server` serves the TechScout page and its JSON API at `http://127.0.0.1:8010`
(`app/scout/server.py`). The page in the browser is the only intended client. This is the interface the
TechScout page uses. The buyer API in [buyer-api.md](buyer-api.md) belongs to the retired flow and is not connected.

Two APIs live on this server. The **single-search API** (`/api/runs`, below) is the page without the conversation switch. The
**conversation API** (`/api/conversations`, [its own section](#conversation-api-behind-techscout_conversation)) is
built and merged: `TECHSCOUT_CONVERSATION=on` mounts it and turns the page into the chat. It is on on the hosted
TechScout page since 3 Dec 2026 ([#593](https://github.com/han33-dotcom/TechScout/issues/593), PR
[#648](https://github.com/han33-dotcom/TechScout/pull/648)); the single-search API is what a local run without the switch serves.

The examples below come from one offline run of the real server against the synthetic shops of
`tests/test_scout.py` and a scripted model, on 30 November 2026 ([reproduce](#reproducing-these-examples)).
No shop, paid model or ledger was contacted. The `model_calls[].usage.actual_usd` and `spend` figures are
the scripted provider's fixed values, and the `observed_at` times are the synthetic shops' fixed clock.
The same run is shown as screenshots in [architecture.md](architecture.md#the-buyers-route).

## Rules for every request

| Rule | Detail | Refusal |
| --- | --- | --- |
| Bound to loopback | The server listens on `127.0.0.1:8010` only, unless it is [hosted](hosted-demo.md). | |
| Host check | `Host` must be `127.0.0.1:8010` or `localhost:8010`, which stops DNS rebinding. A hosted server also accepts the host of `TECHSCOUT_DEMO_ORIGIN`. | `403 {"detail": "unknown host"}` |
| Passcode (hosted only) | With `TECHSCOUT_DEMO_PASSCODE` set, every request needs the sign-in cookie that `POST /login` sets (HttpOnly, Secure, SameSite=Strict, 7 days; `POST /logout` removes it), or the passcode as the HTTP Basic password. A browser opening a page without either gets the login page (`401`). Ten wrong passcodes in 10 minutes make that address wait (`429`). Off loopback the server refuses to start without it. | `401 {"detail": "passcode required"}` |
| Same origin for POST | `Origin` must be `http://127.0.0.1:8010` or `http://localhost:8010` (or the hosted `TECHSCOUT_DEMO_ORIGIN`), or absent with `Sec-Fetch-Site: same-origin`. | `403 {"detail": "cross-origin request refused"}` |
| One search at a time | A new run is refused while one is queued or running. The conversation API has its own search lane (one search, [lanes](#lanes-and-limits)); the two do not wait for each other. | `429 {"detail": "A search is already running; wait for it to finish."}` |
| Strict bodies | Unknown fields are refused (`extra='forbid'`). The page sends no delivery city or pickup mode: prices are listed prices, before VAT and delivery. | `422` with the validation detail |
| Response headers | `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, a `Content-Security-Policy` that allows only this origin. | |

There are no buyer accounts: locally the server is a single-user TechScout page, and the [hosted demo](hosted-demo.md) adds one shared passcode. The team's own [console](admin-console.md) at `/admin` has GitHub sign-in for the three team logins, when configured. OpenAPI and its docs pages are off
(`docs_url=None`, `openapi_url=None`).

## Endpoints

| Method and path | Purpose |
| --- | --- |
| `GET /` | The TechScout page (HTML). All retailer text is rendered as plain text, never as HTML. |
| `POST /api/runs` | Start a search, or answer the question a finished search asked. |
| `GET /api/runs/{run_id}` | Poll a run: its status, the last 60 live events, and the result when done. The page polls every 1.5 s. |
| `GET /api/saved` | List saved runs (newest first, at most 200) from `var/scout-runs/` and `var/scout-eval/`, for the "Replay a saved run" menu that works without internet. |
| `GET /api/saved/{index}` | One saved run record, by its position in that list. No file path ever comes from the browser. |
| `GET /api/health` | `{"memory": {"now_mb", "peak_mb", "limit_mb"}}`: the page container's memory as the container counts it, the peak being the highest since it started. `{"memory": null}` where there are no such counters (a laptop). |

### `POST /api/runs`

Body (`RunRequest`):

| Field | Type | Meaning |
| --- | --- | --- |
| `text` | string, 1-1500 characters | The buyer's request, or their answer to the scout's question. |
| `design` | `"A"` or `"C"`, optional | A, Scout Loop (default for a new search), or C, Scout Orchestrator. An answer keeps the design of the search that asked, unless given. |
| `follows` | run id, optional | Present when this text answers the question of that finished run. |

A new search:

```http
POST /api/runs
Origin: http://127.0.0.1:8010
Content-Type: application/json

{"text": "Sony WH-CH520 headphones, under $50", "design": "A"}
```

```json
{"run_id": "scout-20261130T141248-9366d5", "design": "A",
 "turns": [{"role": "buyer", "text": "Sony WH-CH520 headphones, under $50"}]}
```

An answer to the question that run asked. The response carries the whole conversation; the run itself
reads only the two buyer turns, joined by a newline:

```http
POST /api/runs
Origin: http://127.0.0.1:8010
Content-Type: application/json

{"text": "Only new, in black please", "follows": "scout-20261130T141248-9366d5"}
```

```json
{"run_id": "scout-20261130T141301-97fed3", "design": "A",
 "turns": [{"role": "buyer", "text": "Sony WH-CH520 headphones, under $50"},
           {"role": "assistant", "text": "Do you want only a new pair, or would a used one be fine? And which colour?"},
           {"role": "buyer", "text": "Only new, in black please"}]}
```

Refusals, all recorded from the same server:

| Request | Status and body |
| --- | --- |
| `{"text": "yes", "follows": "scout-20261130T141248-9366d5"}` | `422 {"detail": "Answer in words that make sense on their own: the new search reads your first message and this answer, not the question. For example \"Used is fine, up to $40\" or \"Only new, in black\"."}` |
| `{"text": "black", "follows": "scout-20261130T141301-97fed3"}` (that run ended with offers, not a question) | `409 {"detail": "Only a search that finished with a question can take an answer."}` |
| `{"text": "sony", "destination": "Beirut"}` | `422 {"detail": [{"type": "extra_forbidden", "loc": ["body", "destination"], "msg": "Extra inputs are not permitted", "input": "Beirut"}]}` |
| `{"text": "sony"}` with `Origin: https://evil.example` | `403 {"detail": "cross-origin request refused"}` |
| A new search with fewer than 3 characters | `422 {"detail": "Describe what you are looking for."}` |
| Buyer turns over 4,000 characters in one conversation | `422 {"detail": "This conversation is too long for one search; start a new search."}` |
| A second search while one is running | `429 {"detail": "A search is already running; wait for it to finish."}` (covered by `tests/test_scout.py` `DemoServerTests`) |

### `GET /api/runs/{run_id}`

| Field | Meaning |
| --- | --- |
| `status` | `queued`, `running`, `done` or `error`: the state of the job, not of the answer. |
| `events` | The last 60 live events: `turn` (the model's notes and tool calls) and `results` (what each tool returned, in brief). |
| `result` | When `done`: the run record (below). Otherwise `null`. |
| `error` | When `error`: a fixed message naming only the exception type, for example "The search could not run (BudgetDenied). Check the worker setup." A failed run is never shown as a recommendation. |
| `design`, `turns`, `follows` | As returned by the POST. |

The run record (`RunResult.public()` plus `conversation`):

| Field | Meaning |
| --- | --- |
| `status` | The answer's status: `offers`, `no_match`, `clarify` or `impossible`. |
| `message` | The model's summary, after the checker: any money amount that does not match a price read in this run, or the buyer's own figure, replaces the message with a deterministic one. It always states that prices are before VAT and delivery. |
| `question` | The clarifying question when `status` is `clarify`. |
| `offers` | Checked offer cards, best first. `tier` is `best`, `alternative`, `unavailable` or `rejected`. Money is a Decimal string (`"42.00"`) or `null` when unknown, never `0`. Each card has `evidence` rows binding it to an observation (`obs`, `url`, `read`, `source`, `observed_at`, `sha256`), plus `gaps` and `downgrades` in words. |
| `proposed` | What the model proposed, before the checker. |
| `observations` | Every product and page read in this run, with URL, UTC time and SHA-256. |
| `searches`, `catalog` | Which shops were searched in the daily catalogue and which live, and why. |
| `turns`, `tool_calls`, `model_calls`, `retailer_requests`, `seconds`, `spend`, `fallback`, `warnings`, `prompt_version` | The trace: each model call with its status, time and ledger cost, shop requests, whether the fallback answer was used. |
| `conversation` | The page's turns, including the scout's question. |

The search that asked a question:

```json
{
 "status": "done",
 "events": [
  {
   "kind": "turn",
   "turn": 1,
   "notes": "The buyer named the model and a ceiling but not the condition; a used pair is cheaper.",
   "at_s": 1.2,
   "calls": [],
   "finishing": true
  }
 ],
 "result": {
  "run_id": "scout-20261130T141248-9366d5",
  "request": {
   "text": "Sony WH-CH520 headphones, under $50",
   "run_id": "scout-20261130T141248-9366d5",
   "design": "A"
  },
  "status": "clarify",
  "message": "Do you want only a new pair, or would a used one be fine? And which colour?\nPrices are the shops' listed prices as shown. We don't check VAT or delivery.",
  "question": "Do you want only a new pair, or would a used one be fine? And which colour?",
  "offers": [],
  "proposed": [],
  "turns": [
   {
    "turn": 1,
    "notes": "The buyer named the model and a ceiling but not the condition; a used pair is cheaper.",
    "at_s": 1.2,
    "finished": true
   }
  ],
  "tool_calls": [],
  "model_calls": [
   {
    "turn": 1,
    "attempt": 1,
    "status": "completed",
    "ms": 1201,
    "usage": {
     "actual_usd": "0.002",
     "reserved_usd": null,
     "billing": "known",
     "tokens": null,
     "latency_ms": null,
     "actual_model": null,
     "serving_provider": null
    },
    "must_finish": false
   }
  ],
  "retailer_requests": 0,
  "seconds": 1.2,
  "spend": {
   "settled_usd": "0.002",
   "uncertain_usd": "0",
   "model_calls": 1
  },
  "fallback": false,
  "warnings": [],
  "prompt_version": "scout-6",
  "observations": [],
  "searches": [],
  "catalog": {
   "catalog_first": true,
   "folder": "tmpyf3vf4ue",
   "run_id": null,
   "pinned_run": null,
   "runs": [],
   "max_age_hours": 36.0,
   "at": "2026-11-30T14:12:49+00:00",
   "shops": {
    "alpha": {
     "run_id": null,
     "age_hours": null,
     "sha256": null,
     "search": "live"
    },
    "beta": {
     "run_id": null,
     "age_hours": null,
     "sha256": null,
     "search": "live"
    },
    "gamma": {
     "run_id": null,
     "age_hours": null,
     "sha256": null,
     "search": "index"
    }
   },
   "no_fresh": [
    "alpha",
    "beta",
    "gamma"
   ],
   "trial_skipped": [],
   "snapshot": null
  },
  "conversation": [
   {
    "role": "buyer",
    "text": "Sony WH-CH520 headphones, under $50"
   }
  ]
 },
 "error": null,
 "design": "A",
 "turns": [
  {
   "role": "buyer",
   "text": "Sony WH-CH520 headphones, under $50"
  }
 ],
 "follows": null
}
```

The search after the buyer's answer (trimmed where marked with "..."):

```json
{
 "status": "done",
 "events": [
  {
   "kind": "turn",
   "turn": 1,
   "notes": "Search every shop for the model.",
   "at_s": 1.2,
   "calls": [
    {
     "tool": "search",
     "query": "sony wh-ch520"
    }
   ],
   "finishing": false
  },
  {
   "kind": "results",
   "turn": 1,
   "at_s": 1.2,
   "results": [
    {
     "tool": "search",
     "target": "sony wh-ch520",
     "hits": 2,
     "shops": 2
    }
   ]
  },
  {
   "kind": "turn",
   "turn": 2,
   "notes": "Alpha has it new in black; the white variant is out of stock; Beta sells a used pair.",
   "at_s": 2.4,
   "calls": [],
   "finishing": true
  }
 ],
 "result": {
  "run_id": "scout-20261130T141301-97fed3",
  "request": {
   "text": "Sony WH-CH520 headphones, under $50\nOnly new, in black please",
   "run_id": "scout-20261130T141301-97fed3",
   "design": "A",
   "follows": "scout-20261130T141248-9366d5"
  },
  "status": "offers",
  "message": "Alpha Shop has the Sony WH-CH520 in black, brand new and in stock, at USD 42.00 before VAT and delivery. The white one there is out of stock. Beta Store only has a used pair, which you did not want.\nSearched live: no fresh catalogue was available.",
  "question": null,
  "offers": [
   {
    "tier": "best",
    "shop": "Alpha Shop",
    "shop_id": "alpha",
    "title": "Sony WH-CH520 Wireless Headphones",
    "variant": "Black / Brand New",
    "url": "https://alpha.example/products/sony-ch520?variant=11",
    "price": "42.00",
    "currency": "USD",
    "in_stock": true,
    "condition": "new",
    "identity": "exact",
    "identity_reason": "same model",
    "delivery_fee": null,
    "total": null,
    "total_basis": null,
    "complete": true,
    "gaps": [],
    "requirements": [
     {
      "requirement": "black",
      "status": "met",
      "quote": "Black",
      "obs": "P1",
      "covered_elsewhere": false
     }
    ],
    "evidence": [
     {
      "obs": "P1",
      "url": "https://alpha.example/products/sony-ch520",
      "read": "https://alpha.example/products/sony-ch520.js",
      "source": "shopify_product_js",
      "observed_at": "2026-11-28T10:00:00+00:00",
      "sha256": "1ba41745c64691fce8aa2b39fc03d2706ec0e3cd896b281b581fe027d85318fc"
     }
    ],
    "seller_basis": "Alpha Shop: Lebanese shop in the reviewed directory (shop metadata: Beirut, LB)",
    "downgrades": []
   },
   "... 2 more cards: the white variant (tier unavailable) and Beta Store used pair (tier rejected)"
  ],
  "proposed": [
   {
    "obs": "P1",
    "variant_id": "11",
    "identity": "exact",
    "identity_reason": "same model",
    "condition": "new",
    "condition_quote": "Brand New",
    "condition_obs": null,
    "requirements": [
     {
      "requirement": "black",
      "status": "met",
      "evidence_obs": "P1",
      "quote": "Black"
     }
    ],
    "delivery_obs": null,
    "delivery_quote": null,
    "delivery_fee_usd": null,
    "free_delivery_over_usd": null,
    "vat_quote": null,
    "price_quote": null
   },
   {
    "obs": "P1",
    "variant_id": "12",
    "identity": "near",
    "identity_reason": "same model, white not black",
    "condition": "new",
    "condition_quote": "Brand New",
    "condition_obs": null,
    "requirements": [],
    "delivery_obs": null,
    "delivery_quote": null,
    "delivery_fee_usd": null,
    "free_delivery_over_usd": null,
    "vat_quote": null,
    "price_quote": null
   },
   {
    "obs": "P2",
    "variant_id": "7",
    "identity": "exact",
    "identity_reason": "same model",
    "condition": "used",
    "condition_quote": "Used",
    "condition_obs": null,
    "requirements": [],
    "delivery_obs": null,
    "delivery_quote": null,
    "delivery_fee_usd": null,
    "free_delivery_over_usd": null,
    "vat_quote": null,
    "price_quote": null
   }
  ],
  "turns": [
   {
    "turn": 1,
    "notes": "Search every shop for the model.",
    "at_s": 1.2,
    "calls": [
     {
      "tool": "search",
      "query": "sony wh-ch520"
     }
    ]
   },
   {
    "turn": 2,
    "notes": "Alpha has it new in black; the white variant is out of stock; Beta sells a used pair.",
    "at_s": 2.4,
    "finished": true
   }
  ],
  "tool_calls": [
   {
    "tool": "search",
    "ms": 5,
    "ok": true,
    "error": null
   }
  ],
  "model_calls": [
   {
    "turn": 1,
    "attempt": 1,
    "status": "completed",
    "ms": 1200,
    "usage": {
     "actual_usd": "0.002",
     "reserved_usd": null,
     "billing": "known",
     "tokens": null,
     "latency_ms": null,
     "actual_model": null,
     "serving_provider": null
    },
    "must_finish": false
   },
   {
    "turn": 2,
    "attempt": 1,
    "status": "completed",
    "ms": 1200,
    "usage": {
     "actual_usd": "0.002",
     "reserved_usd": null,
     "billing": "known",
     "tokens": null,
     "latency_ms": null,
     "actual_model": null,
     "serving_provider": null
    },
    "must_finish": false
   }
  ],
  "retailer_requests": 6,
  "seconds": 2.4,
  "spend": {
   "settled_usd": "0.004",
   "uncertain_usd": "0",
   "model_calls": 2
  },
  "fallback": false,
  "warnings": [],
  "prompt_version": "scout-6",
  "observations": [
   "... P1 and P2, each with url, shop_id, observed_at, sha256 and the product data read"
  ],
  "searches": [
   {
    "query": "sony wh-ch520",
    "seconds": 0.0,
    "local_s": 0.0,
    "slowest_live": [
     [
      "alpha",
      0.0
     ],
     [
      "beta",
      0.0
     ]
    ],
    "shops_asked": 3,
    "shops_answered": 2,
    "failed": {
     "gamma": "NO_INDEX"
    },
    "catalogue_shops": 0,
    "searched_live": {
     "alpha": "missing",
     "beta": "missing"
    },
    "older_catalogue": {},
    "top": [
     {
      "shop": "alpha",
      "title": "Sony WH-CH520 Wireless Headphones",
      "price": "39.00",
      "url": "https://alpha.example/products/sony-ch520"
     },
     {
      "shop": "beta",
      "title": "Sony WH-CH520 (Used)",
      "price": "30.00",
      "url": "https://beta.example/product/ch520-used/"
     }
    ]
   }
  ],
  "catalog": "... as in the clarify example",
  "conversation": [
   {
    "role": "buyer",
    "text": "Sony WH-CH520 headphones, under $50"
   },
   {
    "role": "assistant",
    "text": "Do you want only a new pair, or would a used one be fine? And which colour?"
   },
   {
    "role": "buyer",
    "text": "Only new, in black please"
   }
  ]
 },
 "error": null,
 "design": "A",
 "turns": [
  {
   "role": "buyer",
   "text": "Sony WH-CH520 headphones, under $50"
  },
  {
   "role": "assistant",
   "text": "Do you want only a new pair, or would a used one be fine? And which colour?"
  },
  {
   "role": "buyer",
   "text": "Only new, in black please"
  }
 ],
 "follows": "scout-20261130T141248-9366d5"
}
```

### `GET /api/saved` and `GET /api/saved/{index}`

```json
[{"index": 0, "run_id": "scout-20261130T141301-97fed3",
  "text": "Sony WH-CH520 headphones, under $50\nOnly new, in black please", "status": "offers"},
 {"index": 1, "run_id": "scout-20261130T141248-9366d5",
  "text": "Sony WH-CH520 headphones, under $50", "status": "clarify"}]
```

`GET /api/saved/0` returns the saved run record, the same object as `result` above. An index outside the
list answers `404 {"detail": "unknown saved run"}`; an unknown run id on `/api/runs/` answers
`404 {"detail": "unknown run"}`.

## Conversation API (behind `TECHSCOUT_CONVERSATION`)

The API of a Scout conversation, as built in `app/scout/conversation_api.py`
([#584](https://github.com/han33-dotcom/TechScout/issues/584), [#587](https://github.com/han33-dotcom/TechScout/issues/587),
[#624](https://github.com/han33-dotcom/TechScout/issues/624), [#625](https://github.com/han33-dotcom/TechScout/issues/625)).
It follows section 8 of the [conversation design](conversation-design.md#8-api-and-data-for-the-page); this section
says where the built API differs or adds to it. What a turn does with a message is in
[scout-agent.md](scout-agent.md#what-code-still-enforces) (the conversation paragraphs).

### Switches

| Variable | Values | Effect |
| --- | --- | --- |
| `TECHSCOUT_CONVERSATION` | `on`, anything else (default) | `on` mounts the routes below and makes `GET /` the chat page (`app/scout/page.py`, [#590](https://github.com/han33-dotcom/TechScout/issues/590)). Otherwise the routes are not there (`404 {"detail": "Not Found"}`) and the page is the single search. `/api/runs` and `/api/saved` stay in both cases. |
| `TECHSCOUT_CONVERSATION_TURNS` | `hybrid` (default), `steps`, `table`, `run` | How a later typed message is handled: code's answer for a question about shown cards it fully covers and the multi-step run for the rest (`app/scout/conversation_hybrid.py`); the multi-step run for every message that needs judgment (`app/scout/conversation_steps.py`); the one-step table (the fallback); or the table plus re-checking spare offers before a search. Unset or any other value is `hybrid`. |
| `TECHSCOUT_CONVERSATIONS_DIR` | a folder | Where conversations are saved. Default `var/scout-conversations/` (on the hosted TechScout page, the server disk). |

The rules for every request above (Host list, passcode, same-origin POST, response headers) apply to these routes
too. Bodies are strict (`extra='forbid'`). A body that fails validation answers `422 {"detail": [{"loc", "msg"}]}`,
without echoing the input.

### Endpoints

| Call | Body and headers | Answer |
| --- | --- | --- |
| `POST /api/conversations` | `{text, client_id}` | `202 {conversation, key, turn: 1}`. `key` is the write key, sent once. |
| `POST /api/conversations/{id}/messages` | `{client_id, expects, text}` or `{client_id, expects, action}`; `X-Conversation-Key` | `202 {turn}` |
| `GET /api/conversations/{id}?after=n` | `X-Conversation-Key` optional (it sets `can_write`) | `200` the state (below), with the events after `n` |
| `POST /api/conversations/{id}/stop` | `{turn}`; `X-Conversation-Key` | `200 {stopping: true, turn}` |
| `GET /api/conversations` | none | `200` the Recent list: up to 100, newest first, each `{id, updated_at, status, first, turn}` (`first` is the first 200 characters of the buyer's first message) |

| Field | Rule |
| --- | --- |
| `text` | 1 to 1,500 characters, not blank after trimming, encodable as UTF-8 (a lone surrogate is refused). |
| `client_id` | `[A-Za-z0-9_-]`, 1 to 128 characters; the page makes a random one per send. A create sent again with the same `client_id` and the same text within 10 minutes returns the same conversation and key, with no new turn. A message whose `client_id` the conversation has seen (the last 20 are kept) returns that turn's number: nothing is run or charged again. |
| `expects` | The `version` the browser last read. Any other version is refused (409), so two tabs never overwrite each other. |
| `action` | A click. Keys from `type`, `offer`, `scope`, `key`, `confirmed`, `question`, `value`, `change`; at most 1,000 bytes as JSON; no `NaN` or infinity. `type` is one of `like`, `reject`, `choose`, `undo_reject`, `remove_chip`, `show_options`, `answer`, `undo`. Each is checked against the saved list before anything is queued: a known card or chip, the question still open (`answer`), a change the list still holds (`undo`). The chat page sends only `answer` (Yes/No), `show_options` ("Just show me options"), `undo_reject` and `undo` (decision of 2 Dec in the [decision log](decisions.md)). |
| `X-Conversation-Key` | Up to 200 characters. Only its SHA-256 is stored, compared in constant time. Reading needs no key: everyone with the passcode can read every conversation, as the design decided (decision 5). |

### Errors

| Status | `detail` | When |
| --- | --- | --- |
| 403 | "Only the browser that started this conversation can continue it." ("... can stop it." on stop) | Wrong or missing write key. Nothing changes. |
| 404 | "unknown conversation"; "This conversation couldn't be read." | No such conversation (or a malformed id); a saved file that fails validation, never half-read. |
| 409 | "Another turn of this conversation is still running."; "This conversation changed since you read it."; "That turn is not running." (stop) | One turn at a time per conversation; an old `expects`. The answer carries `state`, the current state, so the page can show the newest. |
| 422 | "Send either text or an action."; "Type a message."; "The message has characters that cannot be read."; "invalid action"; "That question is no longer open."; "That change can't be undone any more."; or the list's own reason for a refused click (an unknown card) | A body or click that fails a check. Nothing is queued. |
| 429 | "This conversation has reached its 30 messages. Start a new one."; "This conversation has read as many shop pages as it may. Start a new conversation to keep looking."; "This conversation has reached its spending limit. Start a new conversation to keep looking."; "The page has reached today's spending limit. Please come back tomorrow (UTC)."; "Scout is busy with other buyers. Try again in a minute." | A limit before the turn is accepted. The answer adds `limit` (`messages`, `shop_requests`, `spend`, `daily` or `queue`) and `start_new` (false for `daily` and `queue`). |
| 503 | "Your message couldn't be saved on the server, so nothing was run or charged. Try again shortly." | The disk refused the buyer's message, before any paid call. |
| 503 | "This conversation couldn't be saved on the server, so nothing more can be added to it. Start a new conversation." | A save failed after a paid call. The conversation takes no more turns; nothing is shown as saved that was not. |

Limits reached **inside** a turn (the 8 searches, the shop requests, too little money left for a search) do not fail
the request: the turn ends with a Scout notice in those words, for example "This conversation has used its 8
searches. You can still ask about the offers shown, or start a new conversation to search again."

### The state

`GET /api/conversations/{id}` answers the design's section 8 shape, with these fields:

| Field | Meaning |
| --- | --- |
| `id`, `version`, `turn` | The conversation, its saved version (send it as `expects`) and the number of the newest turn. |
| `status` | `idle`, `queued`, `running`, `interrupted` (a restart, or a turn whose own save failed) or `limit`. |
| `can_write` | Whether the key sent is this conversation's write key. |
| `messages` | Buyer messages `{turn, role: "buyer", text, at, action?}` and Scout messages `{turn, role: "scout", kind, text, offers, quick_replies, at, run_id?, card?, changes?, got_it?}`. `kind` is `question`, `options`, `answer` or `notice`. A Scout message may also carry `lang` (the language it was written in), `retry` (`true`: the turn failed and changed nothing; `"list"`: the list was saved before the search failed or ran out of time; the page offers Try again) and `excluded` (`[{offer, why}]`: offers the search read and excluded, on an answer with no option). `quick_replies` are Yes/No taps for a question that proposes one change. `card` is the final card of a confirmed choice (shop, price read now, stock, condition, link, "Buying happens on the shop's site; Scout orders nothing."). `changes` lists each change the turn made to the list, `{id, field, op, text, undo: {type: "undo", change: id}, ...}`. `got_it` is the "Got it" line; the chat page does not show it. |
| `chips` | The list as removable chips (`{key, text, removable}`). The API keeps them; the chat page does not show them. |
| `offers` | Cards by id (`o1`, `o2`, ...): `{number, state, offer, read_at, need, ...}`. `state` is `current`, `earlier`, `unchecked`, `unavailable` or `rejected`; `offer` is the checked offer card as in a run record, money as Decimal text or `null`. |
| `progress` | `{kind, queue, events, last}`: the running turn's latest progress kind (`reading`, `rechecking`, `searching`, `writing`), its place in the queue, the events after `after`, and the number of the last event. |
| `limits` | `{messages_left, searches_left, shop_requests_left, spend_left_usd, reached, start_new}`. Money is Decimal text. `reached` names the limit that stops every turn, or `daily`. |
| `error` | Set when the conversation can take no more turns (a failed save after a paid call). |
| `language`, `named_model` | For the page's own labels ([#665](https://github.com/han33-dotcom/TechScout/issues/665)): the language Scout answers in (`en`, `ar`, `arabizi`), and whether the buyer named an exact model ("Exact match" is shown only then). |
| `background` | `{turn, state}` while a search started with the budget question is queued, running or waiting to be used (`null` otherwise). |

### Events

While a turn runs, the page polls the state about once a second and reads its events. They live in the server's
memory; the saved conversation holds the finished turn. Each event has `seq` (rising per conversation) and `turn`.

| Event | Meaning |
| --- | --- |
| `{type: "progress", kind, text?}` | What the turn is doing: `reading` (the reader), `rechecking` (shown cards being re-read), `searching`, `writing`. `text` is at most 300 characters; the model's notes are never sent. |
| `{type: "offer", id, entry}` | A card the checker has passed, sent at once (design revision row 10). `entry` has the shape of `offers[id]`. A card the buyer rejected is never sent. A card whose entry changed later in the same run is sent again. |
| `{type: "drop", id, reason}` | A card sent earlier in this run that the run no longer shows: the page removes it. `reason` is `rejected_by_buyer`, `outside_scope`, `over_max`, `out_of_stock`, `failed_check`, `asking` (the run asks a question instead) or `not_in_answer`. Any other reason or id is refused. |

Events are checked before they are kept: at most 200 per turn and 20,000 bytes each, valid JSON with no `NaN` or
infinity, of the three types above; anything else is dropped, never shown. An event sent after its turn ended (Stop)
is dropped. If `after` is larger than the last event number (the server restarted), the events start again from the
first.

### Lanes and limits

| Limit | Value | At the limit |
| --- | --- | --- |
| Message | 1,500 characters | 422 |
| Typed messages per conversation | 30 (clicks don't count, but are refused at a limit) | 429 `messages` |
| Searches per conversation | 8; a search that started counts however it ends, and a search started with the budget question counts too | notice in the turn; questions about shown offers still work |
| Shop requests per conversation | 600, re-checks included | 429 `shop_requests` |
| Money per conversation | USD 1.50, settled plus uncertain | 429 `spend` |
| Money for the page per UTC day | USD 5, settled plus uncertain, kept in `day-spend.json` next to the conversations, so a restart keeps it | 429 `daily`, no "Start new" |
| Search lane | 1 search at a time | waits in the queue |
| Quick lane | 2 quick turns at once (reader, re-check, code answers), never behind a search | waits in the queue |
| Queue | 5 turns waiting in all | 429 `queue` |

**Money.** Each accepted input reserves USD 0.30 for the conversation and for the day before anything runs. A turn
that goes to search reserves what the conversation and the day have left, up to the USD 1.00 turn cap, and is refused
when the search itself could spend less than USD 0.25; the search runner is told that allowance and stays within it (a model call holds its worst case while it runs and
what it really cost once it has finished, so cheap calls don't use up the allowance early).
When the turn ends, the reservation is replaced by what it spent. A turn that failed counts what it can have spent
when that is known ([#665](https://github.com/han33-dotcom/TechScout/issues/665)): nothing when it failed before its first model call (the ledger could not be reached), its settled
calls at their cost and a call still open at its worst case. Spend that is unknown (an interrupted, failed or
stopped turn that states no cost) stays uncertain for good and counts as spent, never as zero. A turn that reports
more than USD 100 is not believed: its output is refused and its reservation stays uncertain. The shared ledger stays the final guard
([shared accounting](shared-accounting.md)).

**Stop** ends a turn between steps. A turn still waiting in a queue ends at once and costs nothing. A model call already
sent finishes unseen and its cost is booked. Stop also cancels a search started with the budget question: one not
started gives its search back; one running stops reserving model calls, and what it spent still counts.

**Restart.** At start-up every turn that was queued or running is marked `interrupted` and the list is put back as the
last completed turn left it; nothing is rerun or charged by itself, and the page offers "Try again". Conversations
untouched for 30 days are deleted.

### Example

A first message, then a follow-up (the shapes `tests/test_scout_conversation_api.py` checks; values shortened):

```http
POST /api/conversations
Origin: http://127.0.0.1:8010
Content-Type: application/json

{"text": "I want a laptop under $1000", "client_id": "c1"}
```

```json
{"conversation": "<32 hex characters>", "key": "<write key>", "turn": 1}
```

```http
POST /api/conversations/<id>/messages
Origin: http://127.0.0.1:8010
Content-Type: application/json
X-Conversation-Key: <write key>

{"client_id": "c2", "expects": <version from the last state>, "text": "not the second one"}
```

```json
{"turn": 2}
```

The same message with the wrong key answers `403`; with an older `expects` it answers `409` with the current `state`;
sent again with `"client_id": "c2"` it answers `{"turn": 2}` again and runs nothing.

## Reproducing these examples

The server is built with `create_app`'s test hooks, the same ones `tests/test_scout_server.py` uses:
synthetic shops through `web_factory`, a scripted provider, and no ledger (`budget_factory=None`).
Save this as a file outside the repository and run it from the repository root with
`PYTHONPATH=.` (Python 3.11+, `requirements.txt` installed). It contacts nothing outside the process.

```python
"""Offline demo server for #392 screenshots: synthetic shops (tests.test_scout) and a scripted model.
No network, no paid calls, no ledger. Run from the repository root with PYTHONPATH=.
"""
import sys, tempfile, time
from pathlib import Path
from unittest import mock
from app.scout.catalog import ShopSearch
mock.patch.dict(ShopSearch.__init__.__kwdefaults__, cache_dir=Path(tempfile.mkdtemp())).start()
import uvicorn
from app.scout.server import create_app
from tests.test_scout import ALPHA, BETA, GAMMA, ScriptedProvider, claim, step, web

QUESTION = 'Do you want only a new pair, or would a used one be fine? And which colour?'
black = dict(requirement='black', status='met', evidence_obs='P1', quote='Black')
STEPS = [
    # Run 1: the request leaves the condition open, and the answer would change the pick.
    step('The buyer named the model and a ceiling but not the condition; a used pair is cheaper.',
         final_=dict(status='clarify', request_kind='exact', message=QUESTION, offers=[], question=QUESTION,
                     budget_max_usd='50')),
    # Run 2: the buyer's own two turns.
    step('Search every shop for the model.', [dict(tool='search', query='sony wh-ch520')]),
    step('Alpha has it new in black; the white variant is out of stock; Beta sells a used pair.', final_=dict(
        status='offers', request_kind='exact',
        message=('Alpha Shop has the Sony WH-CH520 in black, brand new and in stock, at USD 42.00 before VAT '
                 'and delivery. The white one there is out of stock. Beta Store only has a used pair, which you '
                 'did not want.'),
        offers=[claim('P1', requirements=[black]),
                claim('P1', variant_id='12', identity='near', identity_reason='same model, white not black'),
                claim('P2', variant_id='7', condition='used', condition_quote='Used', requirements=[])],
        question=None, budget_max_usd='50')),
]


class Slow(ScriptedProvider):
    def generate(self, *a, **k):
        time.sleep(1.2)
        return super().generate(*a, **k)


def shops():
    w = web()
    return w, ShopSearch(w, [ALPHA, BETA, GAMMA])


runs = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp()) / 'scout-runs'
app = create_app(providers=dict(loop=Slow(STEPS)), web_factory=shops, budget_factory=None,
                 team_budget_factory=None, runs_dir=runs)
uvicorn.run(app, host='127.0.0.1', port=8010, log_level='warning')
```

Then open `http://127.0.0.1:8010`, search "Sony WH-CH520 headphones, under $50", and answer "Only new, in
black please". The script's model turns run in order, so restart it for another pass.

For a live search (real shops and model, booked in the ledger) see "Run it" in
[scout-agent.md](scout-agent.md#run-it).
