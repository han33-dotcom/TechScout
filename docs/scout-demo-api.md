# Scout demo server API

`python -m app.scout.server` serves the scout's demo page and its JSON API at `http://127.0.0.1:8010`
(`app/scout/server.py`). The page in the browser is the only intended client. This is the interface the
demo uses; the scout is not yet wired into the buyer API in [buyer-api.md](buyer-api.md) (#315).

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
| Passcode (hosted only) | With `TECHSCOUT_DEMO_PASSCODE` set, every request needs it as the HTTP Basic password; the browser asks once. Off loopback the server refuses to start without it. | `401 {"detail": "passcode required"}` |
| Same origin for POST | `Origin` must be `http://127.0.0.1:8010` or `http://localhost:8010` (or the hosted `TECHSCOUT_DEMO_ORIGIN`), or absent with `Sec-Fetch-Site: same-origin`. | `403 {"detail": "cross-origin request refused"}` |
| One search at a time | A new run is refused while one is queued or running. | `429 {"detail": "A search is already running; wait for it to finish."}` |
| Strict bodies | Unknown fields are refused (`extra='forbid'`). The page sends no delivery city or pickup mode: prices are listed prices, before VAT and delivery. | `422` with the validation detail |
| Response headers | `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, a `Content-Security-Policy` that allows only this origin. | |

There are no buyer accounts: locally the server is a single-user demo, and the [hosted demo](hosted-demo.md) adds one shared passcode. The team's own [console](admin-console.md) at `/admin` has GitHub sign-in for the three team logins, when configured. OpenAPI and its docs pages are off
(`docs_url=None`, `openapi_url=None`).

## Endpoints

| Method and path | Purpose |
| --- | --- |
| `GET /` | The demo page (HTML). All retailer text is rendered as plain text, never as HTML. |
| `POST /api/runs` | Start a search, or answer the question a finished search asked. |
| `GET /api/runs/{run_id}` | Poll a run: its status, the last 60 live events, and the result when done. The page polls every 1.5 s. |
| `GET /api/saved` | List saved runs (newest first, at most 200) from `var/scout-runs/` and `var/scout-eval/`, for the "Replay a saved run" menu that works without internet. |
| `GET /api/saved/{index}` | One saved run record, by its position in that list. No file path ever comes from the browser. |

### `POST /api/runs`

Body (`RunRequest`):

| Field | Type | Meaning |
| --- | --- | --- |
| `text` | string, 1-1500 characters | The buyer's request, or their answer to the scout's question. |
| `design` | `"A"` or `"C"`, optional | A, the tool loop (default for a new search), or C, the team. An answer keeps the design of the search that asked, unless given. |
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
  "message": "Do you want only a new pair, or would a used one be fine? And which colour?\nPrices are the listed prices, before VAT and delivery.",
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
