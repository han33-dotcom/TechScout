"""LebTech's public MCP server (https://lebtechlb.com/mcp): a search source, never evidence.

Read-only, no key. LebTech asks for about 5 requests per 10 seconds per IP address, so calls are spaced 2.1 s apart and
cached for an hour. The market is always Lebanon. Only the agent's own short query goes out, never the buyer's
message. A result names shops and links to their own product pages; the agent must open those pages before claiming
anything about them.
"""
from __future__ import annotations

import json
import threading
import time

ENDPOINT = 'https://lebtechlb.com/api/mcp'
GAP_SECONDS = 2.1
TIMEOUT_SECONDS = 20
MAX_RESULT_CHARS = 7000
KEEP_SECONDS = 3600
TOOLS = ('search_products', 'get_product_prices', 'cheapest_in_category', 'price_history')
CATEGORIES = ('laptop', 'phone', 'tablet', 'monitor', 'audio')
ARGS = {'search_products': ('query', 'category', 'max_price_usd'),
        'get_product_prices': ('product',),
        'cheapest_in_category': ('category', 'max_price_usd', 'brand'),
        'price_history': ('product',)}


class LebTech:
    def __init__(self, post=None, clock=time.monotonic, sleep=time.sleep):
        self._post = post or _post
        self.clock, self.sleep = clock, sleep
        self.lock = threading.Lock()
        self.last = -GAP_SECONDS
        self.cache: dict[str, tuple[float, dict]] = {}      # (read at, result)
        self.calls = 0

    def call(self, tool: str, args: dict) -> dict:
        if tool not in TOOLS:
            return dict(error='unknown LebTech tool')
        clean = {k: args[k] for k in ARGS[tool] if args.get(k) not in (None, '')}
        if 'category' in clean and clean['category'] not in CATEGORIES:
            return dict(error=f'category must be one of {CATEGORIES}')
        if tool == 'search_products' and len(str(clean.get('query', '')).strip()) < 2:
            return dict(error='write a short product query, e.g. "phone model 128gb"')
        clean['market'] = 'LB'
        k = json.dumps([tool, clean], sort_keys=True)
        at, kept = self.cache.get(k, (0, None))
        if kept is not None and self.clock() - at < KEEP_SECONDS:
            return kept
        with self.lock:
            wait = self.last + GAP_SECONDS - self.clock()
            if wait > 0:
                self.sleep(wait)
            self.last = self.clock()
            self.calls += 1
            try:
                body = self._post(dict(jsonrpc='2.0', id=self.calls, method='tools/call',
                                       params=dict(name=tool, arguments=clean)))
            except Exception as exc:  # noqa: BLE001 - reported to the agent as a failed search
                return dict(error='lebtech_unavailable', reason=type(exc).__name__)
        out = read(body)
        if 'error' not in out:
            self.cache = {q: v for q, v in self.cache.items() if self.clock() - v[0] < KEEP_SECONDS}
            self.cache[k] = (self.clock(), out)
        return out


def read(body) -> dict:
    """The tool's result as the agent sees it: its text (JSON where the server sends JSON), cut to a size."""
    if not isinstance(body, dict) or 'result' not in body:
        return dict(error='lebtech_error')
    result = body['result'] or {}
    if result.get('isError'):
        return dict(error='lebtech_tool_error', text=_text(result)[:500])
    structured = result.get('structuredContent')
    text = json.dumps(structured, ensure_ascii=False) if structured is not None else _text(result)
    return dict(source='LebTech, re-checked nightly: leads only, open the shop page before any claim',
                result=text[:MAX_RESULT_CHARS], cut=len(text) > MAX_RESULT_CHARS)


def _text(result: dict) -> str:
    return '\n'.join(c.get('text', '') for c in result.get('content') or [] if isinstance(c, dict))


def _post(message: dict) -> dict:
    import httpx2
    r = httpx2.post(ENDPOINT, json=message, timeout=TIMEOUT_SECONDS,
                    headers={'Accept': 'application/json, text/event-stream', 'Content-Type': 'application/json'})
    r.raise_for_status()
    text = r.text
    if 'text/event-stream' in (r.headers.get('content-type') or ''):
        text = ''.join(line[5:].strip() for line in text.splitlines() if line.startswith('data:'))
    return json.loads(text)
