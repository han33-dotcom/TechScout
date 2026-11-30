"""A tiny diagnostic read of a few Shopify shops, to see how they answer from where it runs (#354).

    python scripts/shopify_probe.py [--wait-cap S] shop_id [shop_id ...]

Run by the manual-only "Shopify probe" workflow on a GitHub runner. It compares reading paths and paces:

1. ``mcp``: one ``search_catalog`` call per shop on the agent interface (``/api/ucp/mcp``).
2. ``sitemap``: ``/sitemap.xml``, the first products sitemap, one product ``.json`` and one ``.js``, 8 s apart.
3. ``product-js``: ``/meta.json``.
   ``serial-slow``: one shop at a time, ``/products.json`` pages 1-2, 8 s apart. The paths come before
   ``/products.json`` so that a "slow down" there (and the rest it starts) does not hide them.
4. ``parallel-js``: all shops at once, ten per-product ``.js`` reads each, 2 s apart per shop.

About ten requests per shop. Every request goes through ``SafeWeb`` (robots.txt, public addresses, the
TechScout user agent, its "slow down" handling) and is booked in the shared ledger first, like any
catalogue read (job ``catalogue:probe-354-<time>:<shop>``). Nothing is read while an evaluation lock is
active (exit 3). Output: one JSON line per response on stdout (status, timing, rate-limit headers; never
page bodies), then a summary per shop and path.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import re
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx2  # noqa: E402

from app.scout import shops as shop_dir  # noqa: E402
from app.scout.catalog_refresh import LedgerBooking  # noqa: E402
from app.scout.storefronts import Shopify, ShopifyCatalog  # noqa: E402
from app.scout.web import FetchError, SafeWeb, rest_left  # noqa: E402

HEADERS = re.compile(r'^(retry-after|x-ratelimit.*|ratelimit.*|x-shopify-.*|x-sorting-hat-.*|server|cf-ray|'
                     r'cf-cache-status|cf-mitigated|x-shopid|x-request-id|powered-by|x-cache|via|content-type)$',
                     re.IGNORECASE)
LOCKED_EXIT = 3
RECORDS: list[dict] = []
_LOCK = threading.Lock()
_PHASE = threading.local()


class _Recording(httpx2.BaseTransport):
    def __init__(self, inner):
        self.inner = inner

    def handle_request(self, request):
        started = time.monotonic()
        entry = dict(at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                     phase=getattr(_PHASE, 'name', None), host=request.url.host, method=request.method,
                     path=request.url.raw_path.decode('ascii', 'replace')[:120])
        try:
            response = self.inner.handle_request(request)
        except Exception as exc:  # noqa: BLE001 - recorded, then raised as before
            entry.update(status=type(exc).__name__, ms=round((time.monotonic() - started) * 1000))
            _emit(entry)
            raise
        entry.update(status=response.status_code, ms=round((time.monotonic() - started) * 1000),
                     headers={k.lower(): v[:200] for k, v in response.headers.items() if HEADERS.match(k)})
        _emit(entry)
        return response

    def close(self):
        self.inner.close()


def _emit(entry: dict) -> None:
    with _LOCK:
        RECORDS.append(entry)
        print(json.dumps(entry, ensure_ascii=False), flush=True)


class RecordingWeb(SafeWeb):
    """SafeWeb with every response's status and rate-limit headers recorded."""

    def _client(self, address):
        return _Recording(super()._client(address))


def note(shop, phase: str, what: str, outcome: str) -> None:
    _emit(dict(kind='outcome', shop=shop.shop_id, phase=phase, what=what, outcome=outcome))


def attempt(shop, phase: str, what: str, read) -> bool:
    try:
        read()
    except FetchError as exc:
        note(shop, phase, what, exc.code)
        return False
    note(shop, phase, what, 'ok')
    return True


def run(shops, *, booker, wait_cap: float) -> None:
    def web(interval: float) -> SafeWeb:
        return RecordingWeb(min_interval_s=interval, per_host_cap=40, run_cap=200, max_bytes=40 * 1024 * 1024,
                            booker=booker)

    slow = web(8.0)
    for shop in shops:   # robots.txt first: which paths may be read at all
        _PHASE.name = 'robots'
        try:
            robots = slow.robots_for(shop.origin + '/')
        except FetchError as exc:
            note(shop, 'robots', 'robots.txt', exc.code)
            continue
        for path in ('/products.json?limit=250&page=1', '/api/ucp/mcp', '/sitemap.xml',
                     '/sitemap_products_1.xml', '/products/x.json', '/meta.json'):
            note(shop, 'robots', path, 'allowed' if robots.allows(shop.origin + path) else 'disallowed')

    _PHASE.name = 'mcp'
    for shop in shops:
        attempt(shop, 'mcp', 'search_catalog laptop', lambda: ShopifyCatalog(slow, shop).search('laptop', limit=3))

    _PHASE.name = 'sitemap'
    for shop in shops:
        handles: list[str] = []

        def products_sitemap():
            index = slow.get(shop.origin + '/sitemap.xml', accept='xml').text()
            child = next(iter(re.findall(r'<loc>\s*([^<\s]*sitemap_products_[^<\s]*)\s*</loc>', index)), None)
            if child:
                body = slow.get(child.replace('&amp;', '&'), accept='xml').text()
                handles.extend(re.findall(r'/products/([^<\s/?#]+)\s*</loc>', body)[:2])

        if attempt(shop, 'sitemap', 'sitemap.xml + products sitemap', products_sitemap):
            for handle, ext in zip(handles, ('json', 'js')):
                attempt(shop, 'sitemap', f'product .{ext}', lambda: slow.get(
                    f'{shop.origin}/products/{handle}.{ext}', accept='json'))

    _PHASE.name = 'product-js'
    for shop in shops:
        attempt(shop, 'product-js', 'meta.json', lambda: Shopify(slow, shop).meta())

    # Per-product reads for all shops at once, 2 s apart per shop: the pace of the refresh's page reads.
    fast = web(2.0)

    def parallel(shop):
        _PHASE.name = 'parallel-js'
        try:
            index = fast.get(shop.origin + '/sitemap.xml', accept='xml').text()
            child = next(iter(re.findall(r'<loc>\s*([^<\s]*sitemap_products_[^<\s]*)\s*</loc>', index)), None)
            body = fast.get(child.replace('&amp;', '&'), accept='xml').text() if child else ''
        except FetchError as exc:
            note(shop, 'parallel-js', 'products sitemap', exc.code)
            return
        for handle in re.findall(r'/products/([^<\s/?#]+)\s*</loc>', body)[2:12]:
            attempt(shop, 'parallel-js', 'product .js', lambda: fast.get(f'{shop.origin}/products/{handle}.js',
                                                                          accept='json'))

    with ThreadPoolExecutor(max_workers=len(shops)) as pool:
        list(pool.map(parallel, shops))

    _PHASE.name = 'serial-slow'
    for shop in shops:
        client = Shopify(slow, shop)
        for page_no in (1, 2):
            attempt(shop, 'serial-slow', f'products.json page {page_no}', lambda: client.catalog_page(page_no))


def summary(shops) -> str:
    lines = ['| Shop | Phase | What | Outcome |', '|---|---|---|---|']
    for e in RECORDS:
        if e.get('kind') == 'outcome':
            lines.append(f"| {e['shop']} | {e['phase']} | {e['what']} | {e['outcome']} |")
    lines += ['', '| Phase | Host | Status | Count | Retry-After seen |', '|---|---|---|---:|---|']
    counts: dict[tuple, list] = {}
    for e in RECORDS:
        if 'status' in e:
            key = (e['phase'], e['host'], e['status'])
            counts.setdefault(key, []).append(e.get('headers', {}).get('retry-after'))
    for (phase, host, status), seen in counts.items():
        retry = sorted({s for s in seen if s})
        lines.append(f"| {phase} | {host} | {status} | {len(seen)} | {', '.join(retry) or '-'} |")
    return '\n'.join(lines)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('shop_ids', nargs='+')
    parser.add_argument('--wait-cap', type=float, default=660.0)
    parser.add_argument('--summary', type=Path)
    args = parser.parse_args(argv)
    known = {s.shop_id: s for s in shop_dir.load() if s.enabled and s.platform == 'shopify'}
    shops = [known[i] for i in args.shop_ids if i in known]
    if len(shops) != len(args.shop_ids) or not 1 <= len(shops) <= 4:
        print('give 1-4 enabled Shopify shop ids', file=sys.stderr)
        return 2
    from app.scout.catalog import active_eval_lock
    try:
        if active_eval_lock():
            print('an evaluation lock is active; nothing was read', file=sys.stderr)
            return LOCKED_EXIT
    except Exception as exc:  # noqa: BLE001 - never print connection details
        print(f'the evaluation lock could not be checked ({type(exc).__name__}); nothing was read', file=sys.stderr)
        return 2
    from app.accounting import BudgetDenied, Ledger
    try:
        ledger = Ledger.configured()
    except BudgetDenied as exc:
        print(f'every request is booked in the shared ledger: {exc}', file=sys.stderr)
        return 2
    run_id = 'probe-354-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    booking = LedgerBooking(ledger, run_id, shops, catch_up=False, lock_check=active_eval_lock)
    try:
        run(shops, booker=booking, wait_cap=args.wait_cap)
    finally:
        booking.close()
    text = summary(shops)
    print(text, file=sys.stderr)
    if args.summary:
        with args.summary.open('a', encoding='utf-8') as f:
            f.write(f'## Shopify probe {run_id}\n\n{text}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
