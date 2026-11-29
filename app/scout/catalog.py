"""Search many Lebanese shops at once, and keep a local index for shops that forbid live search.

``ShopSearch.search(query)`` asks every enabled shop in parallel:

* Shopify shops whose robots.txt allows ``/search/suggest.json`` and WooCommerce shops
  (Store API search) are asked live, so prices and stock are current.
* Shopify shops that disallow search (Abed Tahan, JAK Computer), shops that publish a merchant
  feed (Technodel) and other HTML shops are searched in a local index built from their public
  catalog. ``refresh`` (``app.scout.catalog_refresh``) builds a priced catalogue for every enabled
  shop; the daily job runs it.

Search results are leads. The agent must open a product (current-run read) before it can
claim a price or stock state.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import math
from pathlib import Path
import re
import sys
import threading
import time

from app.scout import shops as shop_dir
from app.scout.catalog_refresh import (MODES, LedgerBooking, ShopRefresh, catalogue_web, refresh_all,  # noqa: F401
                                       slug_title)
from app.scout.storefronts import NOT_OFFERED, Hit, Shopify, ShopifyCatalog, WooCommerce, money
from app.scout.web import FetchError, SafeWeb

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / 'var' / 'scout-catalog'
INDEX_MAX_AGE = timedelta(days=2)
SEARCH_SECONDS = 9.0  # shops that have not answered by then are reported as SLOW and skipped
LOCAL_SEARCH_SECONDS = 4.0  # the same limit when most shops are searched in a local catalog
TOKEN = re.compile(r'[a-z0-9]+(?:\.[0-9]+)?')
STOP = {'the', 'a', 'an', 'and', 'or', 'for', 'with', 'new', 'of', 'in', 'to', 'by', 'gb', 'inch'}


def tokens(text: str) -> list[str]:
    return TOKEN.findall((text or '').lower())


ACCESSORY = {'case', 'cover', 'protector', 'glass', 'tempered', 'film', 'charger', 'cable', 'adapter', 'strap',
             'band', 'holder', 'stand', 'mount', 'skin', 'sleeve', 'pouch', 'tips', 'lens', 'replacement',
             'battery', 'pen', 'stylus', 'keyboard', 'folio', 'wallet', 'magsafe', 'dock', 'hub', 'compatible'}


def accessory_penalty(query: str, title: str) -> float:
    """Listings for cases, chargers and the like rank below the device unless the buyer asked for one."""
    words = set(tokens(title))
    wanted = set(tokens(query))
    extra = (words & ACCESSORY) - wanted
    if not extra:
        return 1.0
    if 'for' in words or 'compatible' in words or len(extra) >= 2:
        return 0.35
    return 0.6


class WordWeights:
    """How distinctive each word is across all indexed product titles (inverse document frequency).

    "airpods" appears in few titles and decides a match; "pro" and "2" appear everywhere and decide
    little. A word no shop lists is treated as rare, not as infinitely rare, so one unknown part
    number does not hide every listing of the product."""

    def __init__(self, indexes: list['PreparedIndex']):
        self.n = sum(len(i.rows) for i in indexes)
        self.df: dict[str, int] = defaultdict(int)
        for index in indexes:
            for word, rows in index.lookup.items():
                self.df[word] += len(rows)
        self.floor = max(1.0, self.n * 0.002)

    def __call__(self, word: str) -> float:
        return math.log(1 + self.n / (1 + max(self.df.get(word, 0), self.floor))) if self.n else 1.0


def score(query: str, title: str, extra: str = '', weight=None) -> float:
    """Share of the query's distinctive words that appear in the title (extra text counts half),
    scaled down for accessory listings the buyer did not ask for. With ``weight`` (word -> weight),
    rare words count more than common ones."""
    q = [t for t in tokens(query) if t not in STOP] or tokens(query)
    if not q:
        return 0.0
    words, more = set(tokens(title)), set(tokens(extra))
    joined = ''.join(tokens(title))
    got = total = 0.0
    for t in q:
        w = weight(t) if weight else 1.0
        total += w
        if t in words or (len(t) >= 4 and t in joined):
            got += w
        elif t in more:
            got += 0.5 * w
    return got / total * accessory_penalty(query, title) if total else 0.0


class PreparedIndex:
    """A shop's index rows with their words worked out once, and a word -> rows lookup.

    Scoring every title of a 27,000-product index in pure Python for each query took most of a
    search's time (and starved parallel searches of CPU). A search now scores only the rows that
    share a word with the query, using words computed when the index was loaded."""

    def __init__(self, rows: list[dict]):
        self.rows = rows
        self.title_words: list[set[str]] = []
        self.joined: list[str] = []
        self.more_words: list[set[str]] = []
        self.lookup: dict[str, list[int]] = defaultdict(list)
        for i, r in enumerate(rows):
            title = tokens(r.get('title', ''))
            more = tokens(' '.join(r.get('variant_titles') or []) + ' ' + ' '.join(r.get('skus') or [])
                          + ' ' + str(r.get('vendor') or ''))
            words = set(title)
            self.title_words.append(words)
            self.joined.append(''.join(title))
            self.more_words.append(set(more))
            for w in words | set(more):
                self.lookup[w].append(i)
        self.vocabulary = list(self.lookup)
        # All words in one string, so "which words contain this code" is one fast scan, not a Python loop.
        self._blob = '\n'.join(self.vocabulary)
        self._starts, at = [], 0
        for word in self.vocabulary:
            self._starts.append(at)
            at += len(word) + 1

    def containing(self, part: str) -> list[str]:
        """Index words that contain ``part`` (a partial model code such as "ls27cg55")."""
        out, pos = [], self._blob.find(part)
        while pos >= 0:
            i = bisect_right(self._starts, pos) - 1
            out.append(self.vocabulary[i])
            pos = self._blob.find(part, self._starts[i] + len(self.vocabulary[i]) + 1)
        return out

    def best(self, query: str, k: int, weight=None) -> list[tuple[float, dict]]:
        q = [t for t in tokens(query) if t not in STOP] or tokens(query)
        if not q:
            return []
        wanted = set(tokens(query))
        weights = [weight(t) if weight else 1.0 for t in q]
        total = sum(weights) or 1.0
        candidates = set()
        for t in q:
            candidates.update(self.lookup.get(t, ()))
            if len(t) >= 4:  # partial model codes: "ls27cg55" finds "ls27cg552emxue", "mly33" finds "mly33pa"
                for word in self.containing(t):
                    if word != t:
                        candidates.update(self.lookup[word])
        scored = []
        for i in candidates:
            words, joined, more = self.title_words[i], self.joined[i], self.more_words[i]
            got = 0.0
            for t, w in zip(q, weights):
                if t in words or (len(t) >= 4 and t in joined):
                    got += w
                elif t in more or (len(t) >= 4 and any(t in m for m in more)):
                    got += 0.5 * w
            extra = (words & ACCESSORY) - wanted
            penalty = 1.0 if not extra else (0.35 if 'for' in words or 'compatible' in words or len(extra) >= 2
                                             else 0.6)
            scored.append((got / total * penalty, self.rows[i]))
        scored.sort(key=lambda x: -x[0])
        return scored[:k]


_INDEXES: dict[str, tuple[float, PreparedIndex]] = {}   # index file path -> (mtime, prepared index)
_INDEXES_LOCK = threading.Lock()


def load_index(path: Path) -> PreparedIndex:
    """One prepared index per file and process, reloaded only when the file changes."""
    key = str(path)
    mtime = path.stat().st_mtime if path.is_file() else 0.0
    with _INDEXES_LOCK:
        cached = _INDEXES.get(key)
        if cached and cached[0] == mtime:
            return cached[1]
        rows = json.loads(path.read_text(encoding='utf-8')).get('rows', []) if mtime else []
        prepared = PreparedIndex(rows)
        _INDEXES[key] = (mtime, prepared)
        return prepared


@dataclass
class SearchReport:
    hits: list[Hit]
    shops_asked: int
    shops_answered: int
    failures: dict[str, str]
    seconds: float
    local_s: float = 0.0                     # time spent in local index and catalog lookups
    slowest: tuple = ()                      # the slowest live shops: (shop_id, seconds)
    products: tuple = ()                     # full products a shop returned with its search answer (read now)


class ShopSearch:
    def __init__(self, web: SafeWeb, shops: list | None = None, *, cache_dir: Path = CACHE_DIR,
                 now=lambda: datetime.now(timezone.utc), workers: int = 12, local_dir: Path | None = None,
                 weights: 'WordWeights | None' = None):
        # local_dir: a folder of full shop catalogs (title, price, stock per product). A shop that has a
        # file there is searched locally instead of through its live search endpoint.
        self.local_dir = Path(local_dir) if local_dir else None
        self.weights = weights   # how distinctive each word is; built by warm() or passed in
        self.agent_interface = True   # read Shopify shops through their published agent interface
        self.web = web
        self.shops = [s for s in (shops if shops is not None else shop_dir.load()) if s.enabled]
        self.cache_dir, self.now, self.workers = Path(cache_dir), now, workers
        self._index: dict[str, list[dict]] = {}

    # ---- live + indexed search -------------------------------------------------------------
    def search(self, query: str, *, category: str | None = None, shop_ids: list[str] | None = None,
               per_shop: int = 6, limit: int = 40, deadline: float | None = None) -> SearchReport:
        started = time.monotonic()
        chosen = [s for s in self.shops
                  if (not shop_ids or s.shop_id in shop_ids)
                  and (not category or not s.categories or category in s.categories)]
        failures: dict[str, str] = {}
        results: list[Hit] = []
        answered = 0
        # With local catalogs only a few shops are still asked live: they get a shorter wait.
        limit_s = SEARCH_SECONDS if self.local_dir is None else LOCAL_SEARCH_SECONDS
        wait_s = limit_s if deadline is None else max(1.0, min(limit_s, deadline - time.monotonic()))
        # Shops searched in local data are looked up in this thread, so a slow live shop can never
        # delay or drop them; only shops that need a live request go to the pool.
        local = [s for s in chosen if self.is_local(s)]
        live = [s for s in chosen if not self.is_local(s)]
        took: dict[str, float] = {}
        read: list = []   # products that came back with a shop's search answer

        def timed(shop):
            t0 = time.monotonic()
            try:
                return self._one(shop, query, per_shop, deadline, read)
            finally:
                took[shop.shop_id] = round(time.monotonic() - t0, 2)
        pool = ThreadPoolExecutor(max_workers=max(1, min(len(live), 2 * self.workers)))
        futures = {pool.submit(timed, s): s for s in live}
        t_local = time.monotonic()
        for shop in local:
            try:
                results.extend(self._one(shop, query, per_shop, deadline))
                answered += 1
            except FetchError as exc:
                failures[shop.shop_id] = exc.code
            except Exception as exc:  # noqa: BLE001 - one shop never sinks the search
                failures[shop.shop_id] = type(exc).__name__
        local_s = round(time.monotonic() - t_local, 2)
        done, late = wait(futures, timeout=max(0.1, wait_s - (time.monotonic() - started)))
        pool.shutdown(wait=False, cancel_futures=True)  # a slow shop is dropped, never waited for
        for fut in late:
            failures[futures[fut].shop_id] = 'SLOW'
        for fut in done:
            shop = futures[fut]
            try:
                hits = fut.result()
                answered += 1
                results.extend(hits)
            except FetchError as exc:
                failures[shop.shop_id] = exc.code
            except Exception as exc:  # noqa: BLE001 - one shop never sinks the search
                failures[shop.shop_id] = type(exc).__name__
        def strength(h):   # an index row matched through its SKU or variant title keeps that match
            return max(self.rank(query, h.title), h.match)
        ranked = sorted((h for h in results if strength(h) > 0),
                        key=lambda h: (-strength(h), h.available is False, h.price if h.price is not None else Decimal('1e9')))
        # Every shop keeps its best hit before the list is cut, so shops whose index has no price survive.
        firsts, rest, seen_shops = [], [], set()
        for h in ranked:
            (rest if h.shop_id in seen_shops else firsts).append(h)
            seen_shops.add(h.shop_id)
        kept = sorted((firsts + rest)[:limit], key=lambda h: -strength(h))
        slowest = tuple(sorted(took.items(), key=lambda x: -x[1])[:3])
        return SearchReport(kept, len(chosen), answered, failures, round(time.monotonic() - started, 2),
                            local_s, slowest, tuple(read))

    def is_local(self, shop) -> bool:
        """True when this shop is searched in local data (a full catalog or a sitemap index), with no request."""
        if self.local_dir is not None and (self.local_dir / f'{shop.shop_id}.json').is_file():
            return True
        return shop.platform not in ('shopify', 'woocommerce') and (shop.platform in ('merchant_feed', 'html')
                                                                    or bool(shop.feed_url))

    def warm(self) -> int:
        """Load every local index now, so the first buyer search neither pays for it nor drops shops as slow."""
        loaded = []
        for shop in self.shops:
            for folder in (self.local_dir, self.cache_dir):
                if folder is not None and (folder / f'{shop.shop_id}.json').is_file():
                    loaded.append(load_index(folder / f'{shop.shop_id}.json'))
        self.weights = WordWeights(loaded) if loaded else None
        return len(loaded)

    def rank(self, query: str, title: str) -> float:
        """How well a listing title matches a query, on one scale for live and local results."""
        return score(query, title, weight=self.weights)

    def _one(self, shop, query: str, per_shop: int, deadline, read: list | None = None) -> list[Hit]:
        if self.local_dir is not None and (self.local_dir / f'{shop.shop_id}.json').is_file():
            return self._indexed(shop, query, per_shop, self.local_dir)
        if shop.platform == 'shopify' and self.agent_interface:
            # The interface Shopify shops publish for agents: one call, products with price and stock.
            try:
                hits, products = ShopifyCatalog(self.web, shop).search(query, limit=per_shop, deadline=deadline)
                if read is not None:
                    read.extend(products)
                return hits
            except FetchError as exc:
                if exc.code not in NOT_OFFERED:
                    raise   # refused, resting or too slow: the storefront is not asked instead
        if shop.platform == 'shopify':
            client = Shopify(self.web, shop)
            if self.web.robots_for(shop.origin + '/').allows(shop.origin + '/search/suggest.json?q=x'):
                return client.search(query, limit=per_shop, deadline=deadline)
            return self._indexed(shop, query, per_shop)
        if shop.platform == 'woocommerce':
            return WooCommerce(self.web, shop).search(query, limit=per_shop, deadline=deadline)
        if shop.platform in ('merchant_feed', 'html') or shop.feed_url:
            return self._indexed(shop, query, per_shop)
        return []

    def _indexed(self, shop, query: str, per_shop: int, folder: Path | None = None) -> list[Hit]:
        index = load_index((folder or self.cache_dir) / f'{shop.shop_id}.json')
        if not index.rows:
            raise FetchError('NO_INDEX', 'this shop has no local index yet, so it was not searched')
        scored = index.best(query, per_shop, self.weights)
        hits = []
        for s, r in scored:
            if s <= 0:
                break
            hits.append(Hit(shop.shop_id, shop.name, r['title'], r['url'], money(r.get('price_min')),
                            r.get('currency') or shop.currency, r.get('available'),
                            'catalog' if folder is not None else f'index:{r.get("platform")}', match=round(s, 3)))
        return hits

    # ---- local index for shops without live search -------------------------------------------
    def index(self, shop) -> list[dict]:
        return load_index(self.cache_dir / f'{shop.shop_id}.json').rows

    def refresh(self, shop, *, mode: str = 'daily', max_pages: int | None = None) -> dict:
        """Refresh one shop's catalogue file (see app.scout.catalog_refresh). Returns its report line."""
        return ShopRefresh(self.web, shop, cache_dir=self.cache_dir, mode=mode, now=self.now,
                           sleep=self.web._sleep, max_pages=max_pages).run()

    def stale(self, shop) -> bool:
        path = self.cache_dir / f'{shop.shop_id}.json'
        if not path.is_file():
            return True
        try:
            fetched = datetime.fromisoformat(json.loads(path.read_text(encoding='utf-8'))['fetched_at'])
        except (ValueError, KeyError):
            return True
        return self.now() - fetched > INDEX_MAX_AGE

    def needs_index(self, shop) -> bool:
        if shop.platform == 'shopify':
            return not self.web.robots_for(shop.origin + '/').allows(shop.origin + '/search/suggest.json?q=x')
        return shop.platform == 'html' or bool(shop.feed_url)


USAGE = ('usage: python -m app.scout.catalog refresh [--catch-up] [--max-pages N] [--run ID] [shop_id ...]'
         ' | search <words>')
LOCKED_EXIT = 3   # an evaluation lock is active (the same code as catalog_store eval-lock status)


def active_eval_lock() -> dict | None:
    """The active evaluation lock in the catalogue database, or None. Raises when it cannot be checked."""
    from app.scout.catalog_store import CatalogStore
    store = CatalogStore.from_env()
    try:
        return store.active_lock()
    finally:
        store.engine.dispose()


def open_ledger():
    from app.accounting import Ledger
    return Ledger.configured()


def refresh_run_id() -> str:
    return 'local-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def main(argv: list[str]) -> int:
    if argv and argv[0] == 'refresh':
        args, mode, max_pages, wanted, run_id = list(argv[1:]), 'daily', None, set(), None
        while args:
            arg = args.pop(0)
            if arg == '--catch-up':
                mode = 'catch-up'
            elif arg == '--max-pages' and args and args[0].isdigit():
                max_pages = int(args.pop(0))
            elif arg == '--run' and args and re.fullmatch(r'[A-Za-z0-9_.-]{1,60}', args[0]):
                run_id = args.pop(0)
            elif arg.startswith('-'):
                print(USAGE, file=sys.stderr)
                return 2
            else:
                wanted.add(arg)
        shops = [s for s in shop_dir.load() if s.enabled and (not wanted or s.shop_id in wanted)]
        if wanted - {s.shop_id for s in shops}:
            print(f'unknown or disabled shops: {sorted(wanted - {s.shop_id for s in shops})}', file=sys.stderr)
            return 2

        # No catalogue reads during an evaluation (#324): the lock is checked first and again while reading.
        try:
            lock = active_eval_lock()
        except Exception as exc:  # noqa: BLE001 - never print connection details
            print(f'catalog refresh: the evaluation lock could not be checked ({type(exc).__name__}); '
                  'nothing was read', file=sys.stderr)
            return 2
        if lock:
            print(f"catalog refresh: evaluation lock #{lock['issue']} is active since {lock['since']} "
                  f"(catalogue run {lock['catalog_run']}); refused until `catalog_store eval-lock end`",
                  file=sys.stderr)
            return LOCKED_EXIT
        from app.accounting import BudgetDenied
        try:
            ledger = open_ledger()
        except BudgetDenied as exc:
            print(f'catalog refresh: every request is booked in the shared ledger: {exc}', file=sys.stderr)
            return 2
        booking = LedgerBooking(ledger, run_id or refresh_run_id(), shops, catch_up=mode == 'catch-up',
                                lock_check=active_eval_lock)

        def emit(report):
            report = {**report, **booking.finish(report['shop_id'])}
            print(json.dumps(report, ensure_ascii=False), flush=True)
        try:
            refresh_all(catalogue_web(booker=booking), shops, cache_dir=CACHE_DIR, mode=mode, max_pages=max_pages,
                        emit=emit)
        finally:
            booking.close()
        return 0
    web = SafeWeb(min_interval_s=0.6, per_host_cap=60, run_cap=2000, max_bytes=40 * 1024 * 1024)
    search = ShopSearch(web)
    if argv and argv[0] == 'search':
        report = search.search(' '.join(argv[1:]))
        print(f'{len(report.hits)} hits from {report.shops_answered}/{report.shops_asked} shops in '
              f'{report.seconds}s; failures {report.failures}')
        for h in report.hits[:25]:
            print(f'  {h.shop_name:22} {str(h.price):>9} {h.currency or "":3} {str(h.available):5} {h.title[:70]}')
        return 0
    print(USAGE)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
