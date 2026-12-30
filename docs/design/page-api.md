# The page's API

`python -m app.web.server` serves the TechScout page and its JSON API at `http://127.0.0.1:8010`
(`app/web/server.py`). The page in the browser is the only intended client: it is a chat, and every message is one
turn of the [Agentic engine](../../app/engine/README.md).

The first engine's single-search API (`/api/runs`, `/api/saved`) left `main` on 29 Dec 2026. It is described in this
page's version at [`v1.0-course`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/scout-demo-api.md).

## Rules for every request

| Rule | Detail | Refusal |
| --- | --- | --- |
| Bound to loopback | The server listens on `127.0.0.1:8010` only, unless it is [hosted](../operations/deployment.md). | |
| Host check | `Host` must be `127.0.0.1:8010` or `localhost:8010`, which stops DNS rebinding. A hosted server also accepts the host of `TECHSCOUT_DEMO_ORIGIN`. | `403 {"detail": "unknown host"}` |
| Passcode (hosted only) | With `TECHSCOUT_DEMO_PASSCODE` set, every request needs the sign-in cookie that `POST /login` sets (HttpOnly, Secure, SameSite=Strict, 7 days; `POST /logout` removes it), or the passcode as the HTTP Basic password. A browser opening a page without either gets the login page (`401`). Ten wrong passcodes in 10 minutes make that address wait (`429`). Off loopback the server refuses to start without it. | `401 {"detail": "passcode required"}` |
| Same origin for POST | `Origin` must be `http://127.0.0.1:8010` or `http://localhost:8010` (or the hosted `TECHSCOUT_DEMO_ORIGIN`), or absent with `Sec-Fetch-Site: same-origin`. | `403 {"detail": "cross-origin request refused"}` |
| Strict bodies | Unknown fields are refused (`extra='forbid'`). | `422` with the validation detail |
| Response headers | `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, a `Content-Security-Policy` that allows only this origin. | |

There are no buyer accounts: locally the server is a single-user TechScout page, and the [hosted demo](../operations/deployment.md) adds one shared passcode. The team's own [console](../operations/team-console.md) at `/admin` has GitHub sign-in for the three team logins, when configured. OpenAPI and its docs pages are off
(`docs_url=None`, `openapi_url=None`).

## Endpoints

| Method and path | Purpose |
| --- | --- |
| `GET /` | The TechScout page (HTML). All retailer text is rendered as plain text, never as HTML. |
| `/api/conversations...` | The [conversation API](#conversation-api). |

## Conversation API

The API of a conversation, as built in `app/web/chat.py` ([#584](https://github.com/han33-dotcom/TechScout/issues/584)). The rules for every
request above (Host list, passcode, same-origin POST, response headers) apply to these routes too. A body that fails
validation answers `422 {"detail": [{"loc", "msg"}]}`, without echoing the input. Conversations are saved in the folder
`TECHSCOUT_CONVERSATIONS_DIR` names, by default `var/scout-conversations/`.

### Endpoints

| Call | Body and headers | Answer |
| --- | --- | --- |
| `POST /api/conversations` | `{text, client_id}` | `202 {conversation, key, turn: 1}`. `key` is the write key, sent once. |
| `POST /api/conversations/{id}/messages` | `{client_id, expects, text}`; `X-Conversation-Key` | `202 {turn}` |
| `GET /api/conversations/{id}` | `X-Conversation-Key` optional (it sets `can_write`) | `200` the state (below) |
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

Limits reached **inside** a turn (the shop requests, too little money left for a search) do not fail the request:
the turn ends with a notice in those words.

### The state

`GET /api/conversations/{id}` answers with these fields:

| Field | Meaning |
| --- | --- |
| `id`, `version`, `turn` | The conversation, its saved version (send it as `expects`) and the number of the newest turn. |
| `status` | `idle`, `queued`, `running`, `interrupted` (a restart, or a turn whose own save failed) or `limit`. |
| `can_write` | Whether the key sent is this conversation's write key. |
| `messages` | Buyer messages `{turn, role: "buyer", text, at}` and replies `{turn, role: "scout", kind, text, at, ...}`. `kind` is `options` (with cards), `answer` or `notice`. A reply also has `lines` (the message, the unchecked links, the question, the list line), `offers` (card ids), `lang` (the language it was written in), `agentic` (the engine's saved state) and `agentic_reply` (the reply as the model sees it next turn). A notice with `retry: true` is a turn that failed: the page offers Try again. |
| `offers` | Cards by id (`o1`, `o2`, ...): `{number, state, offer, read_at}`. `state` is `current` or `earlier`. `offer` has `tier` (`best` for a pick, `alternative`), `shop`, `title`, `url`, `price` (Decimal text), `currency`, `in_stock` (`true` or `null`), `condition`, `outside_directory`, `price_note` and `gaps` (why an alternative does not fit). |
| `queue` | The turn's place in the queue while it waits, else 0. |
| `limits` | `{messages_left, shop_requests_left, spend_left_usd, reached, start_new}`. Money is Decimal text. `reached` names the limit that stops every turn, or `daily`. |
| `error` | Set when the conversation can take no more turns (a failed save after a paid call). |
| `language` | The conversation's language (`en`, `ar`, `arabizi`), for the page's own labels ([#665](https://github.com/han33-dotcom/TechScout/issues/665)). |

While a turn waits or runs, the page asks for the state about once a second. The cards arrive with the finished turn.

### Limits, queue and money

| Limit | Value | At the limit |
| --- | --- | --- |
| Message | 1,500 characters | 422 |
| Messages per conversation | 30 | 429 `messages` |
| Shop requests per conversation | 600 | 429 `shop_requests` |
| Money per conversation | USD 1.50, settled plus uncertain | 429 `spend` |
| Money for the page per UTC day | USD 5 (`TECHSCOUT_DAY_USD`), settled plus uncertain, kept in `day-spend.json` next to the conversations, so a restart keeps it | 429 `daily`, no "Start new" |
| Running | 1 turn at a time on the server | waits in the queue |
| Queue | 5 turns waiting, over all conversations | 429 `queue` |

**Money.** A turn that waits holds nothing. When it starts, the API holds what the conversation and the day have left, up
to USD 1.00, and the engine stays within that. With less than USD 0.30 left no further turn starts. When the turn ends,
the hold is replaced by what it spent, also when it failed or was stopped: nothing when it ended before its first model
call, otherwise its settled calls at their cost and a call of unknown cost at its worst case. Spend nobody can state (a
turn cut off by a restart) stays uncertain for good and counts as spent, never as zero. A turn that reports more than
USD 100 is not believed: its output is refused and its hold stays uncertain. The shared ledger stays the final guard
([spending](../operations/spending.md)).

**Stop** ends a turn between steps: no model call, search or page starts after it. A turn still waiting in the queue ends
at once and costs nothing. A model call already sent finishes unseen and its cost is booked. The page shows "Stopping..."
until then, and the turn ends with the notice "Stopped.", not as a failure.

**Restart.** At start-up every turn that was queued or running is marked `interrupted`; nothing is rerun or charged by
itself, and the page offers "Try again". Conversations untouched for 30 days are deleted.

### Example

A first message, then a follow-up (the shapes `tests/web/test_chat.py` checks; values shortened):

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
