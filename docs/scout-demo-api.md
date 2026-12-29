# The page's API

`python -m app.scout.server` serves the TechScout page and its JSON API at `http://127.0.0.1:8010`
(`app/scout/server.py`). The page in the browser is the only intended client: it is a chat, and every message is one
turn of the [Agentic engine](../app/agentic/README.md).

The first engine's single-search API (`/api/runs`, `/api/saved`) left `main` on 29 Dec 2026. It is described in this
page's version at [`v1.0-course`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/scout-demo-api.md).

## Rules for every request

| Rule | Detail | Refusal |
| --- | --- | --- |
| Bound to loopback | The server listens on `127.0.0.1:8010` only, unless it is [hosted](deployment.md). | |
| Host check | `Host` must be `127.0.0.1:8010` or `localhost:8010`, which stops DNS rebinding. A hosted server also accepts the host of `TECHSCOUT_DEMO_ORIGIN`. | `403 {"detail": "unknown host"}` |
| Passcode (hosted only) | With `TECHSCOUT_DEMO_PASSCODE` set, every request needs the sign-in cookie that `POST /login` sets (HttpOnly, Secure, SameSite=Strict, 7 days; `POST /logout` removes it), or the passcode as the HTTP Basic password. A browser opening a page without either gets the login page (`401`). Ten wrong passcodes in 10 minutes make that address wait (`429`). Off loopback the server refuses to start without it. | `401 {"detail": "passcode required"}` |
| Same origin for POST | `Origin` must be `http://127.0.0.1:8010` or `http://localhost:8010` (or the hosted `TECHSCOUT_DEMO_ORIGIN`), or absent with `Sec-Fetch-Site: same-origin`. | `403 {"detail": "cross-origin request refused"}` |
| Strict bodies | Unknown fields are refused (`extra='forbid'`). | `422` with the validation detail |
| Response headers | `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, a `Content-Security-Policy` that allows only this origin. | |

There are no buyer accounts: locally the server is a single-user TechScout page, and the [hosted demo](deployment.md) adds one shared passcode. The team's own [console](admin-console.md) at `/admin` has GitHub sign-in for the three team logins, when configured. OpenAPI and its docs pages are off
(`docs_url=None`, `openapi_url=None`).

## Endpoints

| Method and path | Purpose |
| --- | --- |
| `GET /` | The TechScout page (HTML). All retailer text is rendered as plain text, never as HTML. |
| `/api/conversations...` | The [conversation API](#conversation-api). |
| `GET /api/health` | `{"memory": {"now_mb", "peak_mb", "limit_mb"}}`: the page container's memory as the container counts it, the peak being the highest since it started. `{"memory": null}` where there are no such counters (a laptop). |

## Conversation API

The API of a conversation, as built in `app/scout/conversation_api.py` ([#584](https://github.com/han33-dotcom/TechScout/issues/584)). The rules for every
request above (Host list, passcode, same-origin POST, response headers) apply to these routes too. A body that fails
validation answers `422 {"detail": [{"loc", "msg"}]}`, without echoing the input. Conversations are saved in the folder
`TECHSCOUT_CONVERSATIONS_DIR` names, by default `var/scout-conversations/`.

### Endpoints

| Call | Body and headers | Answer |
| --- | --- | --- |
| `POST /api/conversations` | `{text, client_id}` | `202 {conversation, key, turn: 1}`. `key` is the write key, sent once. |
| `POST /api/conversations/{id}/messages` | `{client_id, expects, text}`; `X-Conversation-Key` | `202 {turn}` |
| `GET /api/conversations/{id}?after=n` | `X-Conversation-Key` optional (it sets `can_write`) | `200` the state (below), with the events after `n` |
| `POST /api/conversations/{id}/stop` | `{turn}`; `X-Conversation-Key` | `200 {stopping: true, turn}` |
| `GET /api/conversations` | none | `200` the Recent list: up to 100, newest first, each `{id, updated_at, status, first, turn}` (`first` is the first 200 characters of the buyer's first message) |

| Field | Rule |
| --- | --- |
| `text` | 1 to 1,500 characters, not blank after trimming, encodable as UTF-8 (a lone surrogate is refused). |
| `client_id` | `[A-Za-z0-9_-]`, 1 to 128 characters; the page makes a random one per send. A create sent again with the same `client_id` and the same text within 10 minutes returns the same conversation and key, with no new turn. A message whose `client_id` the conversation has seen (the last 20 are kept) returns that turn's number: nothing is run or charged again. |
| `expects` | The `version` the browser last read. Any other version is refused (409), so two tabs never overwrite each other. |
| `X-Conversation-Key` | Up to 200 characters. Only its SHA-256 is stored, compared in constant time. Reading needs no key: everyone with the passcode can read every conversation, as the design decided (decision 5). |

### Errors

| Status | `detail` | When |
| --- | --- | --- |
| 403 | "Only the browser that started this conversation can continue it." ("... can stop it." on stop) | Wrong or missing write key. Nothing changes. |
| 404 | "unknown conversation"; "This conversation couldn't be read." | No such conversation (or a malformed id); a saved file that fails validation, never half-read. |
| 409 | "Another turn of this conversation is still running."; "This conversation changed since you read it."; "That turn is not running." (stop) | One turn at a time per conversation; an old `expects`. The answer carries `state`, the current state, so the page can show the newest. |
| 422 | "Type a message."; "The message has characters that cannot be read." | A body that fails a check. Nothing is queued. |
| 429 | "This conversation has reached its 30 messages. Start a new one."; "This conversation has read as many shop pages as it may. Start a new conversation to keep looking."; "This conversation has reached its spending limit. Start a new conversation to keep looking."; "The page has reached today's spending limit. Please come back tomorrow (UTC)."; "Scout is busy with other buyers. Try again in a minute." | A limit before the turn is accepted. The answer adds `limit` (`messages`, `shop_requests`, `spend`, `daily` or `queue`) and `start_new` (false for `daily` and `queue`). |
| 503 | "Your message couldn't be saved on the server, so nothing was run or charged. Try again shortly." | The disk refused the buyer's message, before any paid call. |
| 503 | "This conversation couldn't be saved on the server, so nothing more can be added to it. Start a new conversation." | A save failed after a paid call. The conversation takes no more turns; nothing is shown as saved that was not. |

Limits reached **inside** a turn (the 8 searches, the shop requests, too little money left for a search) do not fail
the request: the turn ends with a Scout notice in those words, for example "This conversation has used its 8
searches. You can still ask about the offers shown, or start a new conversation to search again."

### The state

`GET /api/conversations/{id}` answers with these fields:

| Field | Meaning |
| --- | --- |
| `id`, `version`, `turn` | The conversation, its saved version (send it as `expects`) and the number of the newest turn. |
| `status` | `idle`, `queued`, `running`, `interrupted` (a restart, or a turn whose own save failed) or `limit`. |
| `can_write` | Whether the key sent is this conversation's write key. |
| `messages` | Buyer messages `{turn, role: "buyer", text, at}` and replies `{turn, role: "scout", kind, text, at, ...}`. `kind` is `options` (with cards), `answer` or `notice`. A reply also has `lines` (the message, the unchecked links, the question, the list line), `offers` (card ids), `lang` (the language it was written in), `agentic` (the engine's saved state) and `agentic_reply` (the reply as the model sees it next turn). A notice with `retry: true` is a turn that failed: the page offers Try again. |
| `offers` | Cards by id (`o1`, `o2`, ...): `{number, state, offer, read_at}`. `state` is `current` or `earlier`. `offer` has `tier` (`best` for a pick, `alternative`), `shop`, `title`, `url`, `price` (Decimal text), `currency`, `in_stock` (`true` or `null`), `condition`, `outside_directory`, `price_note` and `gaps` (why an alternative does not fit). |
| `progress` | `{kind, queue, events, last}`: the running turn's latest progress kind (`reading`, `rechecking`, `searching`, `writing`), its place in the queue, the events after `after`, and the number of the last event. |
| `limits` | `{messages_left, searches_left, shop_requests_left, spend_left_usd, reached, start_new}`. Money is Decimal text. `reached` names the limit that stops every turn, or `daily`. |
| `error` | Set when the conversation can take no more turns (a failed save after a paid call). |
| `language` | The conversation's language (`en`, `ar`, `arabizi`), for the page's own labels ([#665](https://github.com/han33-dotcom/TechScout/issues/665)). |

### Events

While a turn runs, the page polls the state about once a second and reads its events. They live in the server's
memory; the saved conversation holds the finished turn. Each event has `seq` (rising per conversation) and `turn`.

| Event | Meaning |
| --- | --- |
| `{type: "progress", kind, text?}` | What the turn is doing: `reading`, `searching`, `writing`. The engine sends `searching`, then `writing`. The cards arrive with the finished turn. |
| `{type: "offer", id, entry}`, `{type: "drop", id, reason}` | A card shown, or taken back, while the turn still runs. The API accepts them; the engine does not send them. |

Events are checked before they are kept: at most 200 per turn and 20,000 bytes each, valid JSON with no `NaN` or
infinity, of the three types above; anything else is dropped, never shown. An event sent after its turn ended (Stop)
is dropped. If `after` is larger than the last event number (the server restarted), the events start again from the
first.

### Lanes and limits

| Limit | Value | At the limit |
| --- | --- | --- |
| Message | 1,500 characters | 422 |
| Messages per conversation | 30 | 429 `messages` |
| Searches per conversation | 8; every message is a search turn, and one that started counts however it ends | notice in the turn |
| Shop requests per conversation | 600 | 429 `shop_requests` |
| Money per conversation | USD 1.50, settled plus uncertain | 429 `spend` |
| Money for the page per UTC day | USD 5 (`TECHSCOUT_DAY_USD`), settled plus uncertain, kept in `day-spend.json` next to the conversations, so a restart keeps it | 429 `daily`, no "Start new" |
| Search lane | 1 search at a time | waits in the queue |
| Quick lane | 2 turns at once, before a turn goes to the search lane | waits in the queue |
| Queue | 5 turns waiting in all | 429 `queue` |

**Money.** Each accepted input reserves USD 0.30 for the conversation and for the day before anything runs. A turn
that goes to search reserves what the conversation and the day have left, up to the USD 1.00 turn cap, and is refused
when the search itself could spend less than USD 0.25; the engine is told that allowance and stays within it (a model call holds its worst case while it runs and
what it really cost once it has finished, so cheap calls don't use up the allowance early).
When the turn ends, the reservation is replaced by what it spent. A turn that failed counts what it can have spent
when that is known ([#665](https://github.com/han33-dotcom/TechScout/issues/665)): nothing when it failed before its first model call (the ledger could not be reached), its settled
calls at their cost and a call still open at its worst case. Spend that is unknown (an interrupted, failed or
stopped turn that states no cost) stays uncertain for good and counts as spent, never as zero. A turn that reports
more than USD 100 is not believed: its output is refused and its reservation stays uncertain. The shared ledger stays the final guard
([shared accounting](shared-accounting.md)).

**Stop** ends a turn between steps. A turn still waiting in a queue ends at once and costs nothing. A model call already
sent finishes unseen and its cost is booked.

**Restart.** At start-up every turn that was queued or running is marked `interrupted`; nothing is rerun or charged by itself, and the page offers "Try again". Conversations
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

{"client_id": "c2", "expects": <version from the last state>, "text": "anything cheaper?"}
```

```json
{"turn": 2}
```

The same message with the wrong key answers `403`; with an older `expects` it answers `409` with the current `state`;
sent again with `"client_id": "c2"` it answers `{"turn": 2}` again and runs nothing.
