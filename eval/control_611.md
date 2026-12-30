# The same-model control (#611): route, cost and limits

Checked on 2 Dec 2026 from this repository and public OpenRouter and OpenAI pages, with no paid call.
Harness: [control_611.py](control_611.py). Protocol: #610.

## Confirmed without a paid call

| Point | Source |
|---|---|
| `POST /api/v1/chat/completions` accepts the tool `openrouter:web_search` with `engine: native`, and `stop_server_tools_when` | public `openapi.json`: `ChatFunctionTool`, `WebSearchConfig`, `ChatRequest` |
| `openai/gpt-6.2-sol` on provider `openai` lists `native_tools: openrouter:web_search`. Google and Bedrock list none, so the provider is pinned | public endpoint listing of the model |
| USD 2 in, 0.10 cached, 2.50 cache write, 10 out per million tokens (from 272,000 input tokens: double in, 1.5 times out); `web_search` 0.01 | same |
| Web search is USD 10 per 1,000 calls, plus its content as tokens. The native price is passed through | OpenAI pricing; OpenRouter web-search page |
| "Server tool usage is included in the request's overall `usage.cost`"; the count is `usage.server_tool_use_details.web_search_requests` | OpenRouter server-tools overview, `openapi.json` |
| The plugin (`plugins: web`, `:online`) is deprecated, so it isn't used | OpenRouter server-tools pages |

**Ledger.** No ledger change. Each attempt is one `buyer` job that holds USD 1 and settles at `usage.cost` after the
same check as Scout's adapter (`_accounting`). So the search fee is inside the one model charge. A reported cost below
tokens plus the counted searches is booked at that higher sum. An unknown cost keeps the whole hold.
`app/spending/openrouter.py` always sends a JSON schema and offers no tools, so the harness sends its own plain request.

## Not confirmed until one paid call

1. The route accepts native search together with the pinned provider, `require_parameters` and `data_collection: deny`.
2. The chat reply carries `annotations` (the docs show them; the response schema doesn't list them on the message).
3. `web_search_requests` is reported for native search, and the cost really contains the fee.
4. How long a turn takes, and what it costs.

The smallest call is `smoke`: one made-up request, never resent. Estimated USD 0.03 to 0.20, with USD 1 held. It needs
Hasan's yes.

    python -m eval.control_611 smoke --out var/control-611-smoke --stop-usd 1 --live

## Estimate (not measured)

95 to 115 turns (20 to 40 for singles, 75 for cards). At USD 0.06 to 0.15 a turn: about USD 6 to 17. The smoke call's
numbers replace this before the run. Each timeout or unknown cost books USD 1.

## Limits to state with the results

- **No hard cost cap on native search.** The provider ignores `max_uses` and `max_results`, and `stop_server_tools_when`
  may not reach searches run inside the provider. A call above its USD 1 hold makes the ledger **block all metered
  spending**, Scout's included, until a person reconciles it. That would take roughly 300,000 input tokens or more in
  one turn. A separate key with its own credit limit bounds the money, not this.
- **105 s per send.** The ledger allows an attempt at most 120 s; the protocol (10 minutes a reply) states 105 s. A slower
  reply counts as an error and is resent once.
- Between turns the control keeps the words of both sides, not its earlier search results or reasoning.
- No location is sent; every opening names Lebanon.
- Replies are read by the shared code of #613 (#610, Amendment 1), the same for every arm; no person picks a reply.
  "No preference." is said once per turn even if two questions have no fact, and counts toward the three answers.
