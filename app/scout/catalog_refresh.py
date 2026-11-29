"""Build every enabled shop's catalogue: priced rows read from the shop's own public data.

``python -m app.scout.catalog refresh [--catch-up] [--max-pages N] [shop_id ...]`` refreshes the shops in
parallel and writes ``var/scout-catalog/<shop_id>.json`` for each (the output contract is on #304):

* Shopify: ``/products.json``, 250 products a page, until a page comes back empty (200-page safety cap).
* WooCommerce: the Store API product listing, 100 a page, until a short page (200-page cap).
* A shop with a registered merchant feed: the feed, read in one request. A feed that cannot be read is
  reported as ``failed`` and the previous file is kept; it is never silently replaced by a weaker source.
* Other HTML shops: the product URLs in their sitemaps (electronics only, judged from the URL), then each
  product page, read for title, price, stock and condition by ``storefronts.product_from_html``.

Catch-up mode reads every page once. Daily mode (the default) reads the URLs that are new or whose sitemap
``lastmod`` changed since the previous file, plus a rolling revisit of about a seventh of the other pages,
oldest first, within a per-shop page budget. The JSON listings (Shopify, Store API, feed) are cheap and are
read in full in both modes.

Every request goes through ``SafeWeb``: robots.txt, public addresses only, one request every 2 s per shop,
the shop's crawl delay, and its "slow down" answers. A shop that keeps saying "slow down" is backed off and
finally reported ``rate_limited``; a shop that answers with a bot challenge or keeps refusing (403) is
stopped and reported ``blocked``. Catalogue rows are leads for search: an offer shown to a buyer still comes
from a page read in that buyer's run.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import gzip
import html
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Callable
from urllib.parse import unquote, urlsplit

from app.scout.storefronts import Shopify, WooCommerce, parse_merchant_feed, product_from_html
from app.scout.web import FEED_MAX_BYTES, FetchError, SafeWeb, rest_left

MODES = ('catch-up', 'daily')
PAGE_INTERVAL_S = 2.0            # one request every 2 s per shop (approved for the catch-up pass)
SHOPIFY_MAX_PAGES = 200          # 250 products a page
WOO_MAX_PAGES = 200              # 100 products a page
WOO_PER_PAGE = 100
DAILY_MAX_PAGES = 3000           # page reads per shop in one daily run (about 100 min at 2 s)
REVISIT_SHARE = 1 / 7            # daily: re-read about a seventh of the known pages, oldest first
SITEMAP_MAX_FILES = 300          # 961souq alone lists 82 product sitemaps
SITEMAP_MAX_URLS = 80_000
SITEMAP_MAX_BYTES = 60 * 1024 * 1024
BACKOFF_S = 30.0                 # first pause after a refused "slow down" retry; doubles, up to BACKOFF_MAX_S
BACKOFF_MAX_S = 600.0
MAX_SLOWDOWNS = 6                # refused retries before a shop is reported rate_limited ...
CALM_AFTER = 100                 # ... counted again from zero after this many clean reads in a row
MAX_FORBIDDEN = 3                # 403s in a row before a shop is reported blocked
MAX_ERRORS_IN_A_ROW = 25         # failed page reads in a row before a shop is reported failed


def utc_iso(when: datetime | None = None) -> str:
    return (when or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec='seconds')


# ---- which sitemap URLs are electronics product pages ---------------------------------------
SITEMAP_URL = re.compile(r'<(?:url|sitemap)>(.*?)</(?:url|sitemap)>', re.IGNORECASE | re.DOTALL)
SITEMAP_LOC = re.compile(r'<loc>\s*(?:<!\[CDATA\[)?\s*([^<\s\]]+)\s*(?:\]\]>)?\s*</loc>', re.IGNORECASE)
SITEMAP_LASTMOD = re.compile(r'<lastmod>\s*([^<\s]+)\s*</lastmod>', re.IGNORECASE)
PRODUCT_PATH = re.compile(r'/(product|products|p|item|shop)/[^/?#]+|-\d{3,}\.html$|/[^/]+-[^/]+-[^/]+\.html$',
                          re.IGNORECASE)
NOT_PRODUCT = re.compile(r'/(category|categories|collections|tag|blog|news|page|brand|brands)/', re.IGNORECASE)
WORD = re.compile(r'[a-z]+|[0-9]+')
DEVICE_WORDS = frozenset('''
phone phones smartphone smartphones mobile mobiles iphone galaxy pixel redmi poco xiaomi honor huawei oppo
realme vivo infinix tecno nokia motorola moto oneplus zte itel blackview laptop laptops notebook notebooks
macbook thinkpad thinkbook ideapad yoga legion vivobook zenbook expertbook rog tuf pavilion envy omen victus
elitebook probook latitude inspiron vostro xps alienware aspire nitro predator swift chromebook surface
tablet tablets ipad tab pad matepad monitor monitors display odyssey ultragear headphone headphones headset
headsets earbuds earbud earphone earphones airpods buds beats freebuds wh wf soundcore jbl bose sennheiser
'''.split())
BRAND_WORDS = frozenset('''
apple samsung lenovo hp dell asus acer msi lg sony aoc benq viewsonic gigabyte philips microsoft google
anker edifier marshall
'''.split())
NOT_TARGET_WORDS = frozenset('''
case cases cover covers protector tempered glass film cable cables charger chargers adapter adapters strap
straps holder stand mount skin sleeve pouch bag bags backpack ink toner cartridge cartridges printer printers
mouse mice keyboard keyboards router routers hdd ssd ram memory flash usb hub dock ups battery batteries
powerbank camera cameras lens tv tvs speaker speakers watch watches band bands pen stylus
'''.split())


def is_electronics_url(url: str) -> bool:
    """Whether a sitemap product URL is likely a phone, laptop, tablet, monitor or headphones listing.

    Judged from the URL words only, before any page is read. A URL with too few words to judge (a numeric
    id, an Arabic slug) is kept: an unknown is read, not dropped."""
    words = WORD.findall(unquote(urlsplit(url).path).lower())
    if set(words) & NOT_TARGET_WORDS:
        return False
    if set(words) & (DEVICE_WORDS | BRAND_WORDS):
        return True
    return sum(1 for w in words if len(w) >= 3 and not w.isdigit() and w not in ('product', 'products', 'html',
                                                                                   'item', 'shop')) < 2


def slug_title(url: str) -> str:
    slug = url.rstrip('/').rsplit('/', 1)[-1].split('?')[0]
    slug = re.sub(r'\.html?$', '', slug)
    words = re.split(r'[-_+]+', unquote(slug))
    return ' '.join(w for w in words if w)[:240]


def sitemap_row(shop, url: str, lastmod: str | None) -> dict:
    """A URL-only row: the page has not been read yet (or held no product data). No price, no stock."""
    return dict(shop_id=shop.shop_id, shop_name=shop.name, platform='sitemap', title=slug_title(url), url=url,
                vendor=None, product_type=None, tags=[], variant_titles=[], skus=[], price_min=None,
                available=None, currency=shop.currency, price=None, condition=None, source='sitemap',
                read_at=None, page_sha256=None, lastmod=lastmod)


def page_row(shop, url: str, lastmod: str | None, page, product) -> dict:
    """A row from a product page that was read now: the facts the page itself published."""
    prices = [v.price for v in product.variants if v.price is not None]
    stock = [v.available for v in product.variants]
    price = format(min(prices), 'f') if prices else None
    title = product.title or slug_title(url)
    return dict(shop_id=shop.shop_id, shop_name=shop.name, platform=getattr(shop, 'platform', 'html') or 'html',
                title=title[:240], url=url, vendor=product.vendor, product_type=product.product_type,
                tags=[], variant_titles=[v.title[:80] for v in product.variants if v.title and v.title != title][:30],
                skus=[v.sku[:60] for v in product.variants if v.sku][:30], price_min=price, price=price,
                available=True if any(s is True for s in stock) else (False if stock and all(s is False for s in stock)
                                                                      else None),
                currency=next((v.currency for v in product.variants if v.currency), None) or shop.currency,
                condition=product.condition, source='page', read_at=utc_iso(page.observed_at),
                page_sha256=page.sha256, lastmod=lastmod)


# ---- one shop --------------------------------------------------------------------------------
class Stop(Exception):
    """A shop's refresh ends early with this status (rate_limited, blocked or failed)."""

    def __init__(self, status: str, reason: str):
        super().__init__(reason)
        self.status, self.reason = status, reason


class ShopRefresh:
    def __init__(self, web: SafeWeb, shop, *, cache_dir: Path, mode: str = 'daily',
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 sleep: Callable[[float], None] = time.sleep, max_pages: int | None = None):
        if mode not in MODES:
            raise ValueError(f'mode must be one of {MODES}')
        self.web, self.shop, self.cache_dir, self.mode = web, shop, Path(cache_dir), mode
        self.now, self.sleep = now, sleep
        self.max_pages = max_pages if max_pages is not None else (None if mode == 'catch-up' else DAILY_MAX_PAGES)
        self.path = self.cache_dir / f'{shop.shop_id}.json'
        self.slowdowns = self.forbidden = self.clean = 0
        self.stats: dict = {}

    # The previous file is the state daily mode starts from (H3b puts yesterday's snapshot there).
    def previous(self) -> list[dict]:
        try:
            rows = json.loads(self.path.read_text(encoding='utf-8')).get('rows', [])
        except (OSError, ValueError, AttributeError):
            return []
        return [r for r in rows if isinstance(r, dict) and r.get('url')]

    def run(self) -> dict:
        started = time.monotonic()
        before = self.web.host_requests(self.shop.origin + '/')
        out = dict(shop_id=self.shop.shop_id, status='ok', rows=0, priced=0)
        try:
            rows, note = self._read()
            if rows is None:
                out.update(status='skipped', reason=note)
            else:
                self._write(rows)
                out.update(rows=len(rows), priced=sum(1 for r in rows if r.get('price') is not None))
                if note:
                    out['reason'] = note
        except Stop as stop:
            out.update(status=stop.status, reason=stop.reason)
            partial = getattr(stop, 'rows', None)
            if partial:
                self._write(partial)
                out.update(rows=len(partial), priced=sum(1 for r in partial if r.get('price') is not None))
        except FetchError as exc:
            out.update(status='failed', reason=f'{exc.code}: {exc.reason}')
        out.update(seconds=round(time.monotonic() - started, 1), mode=self.mode,
                   requests=self.web.host_requests(self.shop.origin + '/') - before, **self.stats)
        return out

    def _read(self) -> tuple[list[dict] | None, str | None]:
        shop = self.shop
        if shop.feed_url:
            return self._feed(), None
        if shop.platform == 'shopify':
            return self._listing('products_json')
        if shop.platform == 'woocommerce':
            return self._listing('store_api')
        if shop.platform in ('html', 'merchant_feed'):
            return self._sitemap_shop()
        return None, f'no public catalogue to read for platform {shop.platform}'

    # ---- reads with back-off -------------------------------------------------------------------
    def _get(self, what: str, read: Callable):
        """Run one read, waiting out "slow down" answers; a blocking shop stops the refresh."""
        while True:
            try:
                result = read()
                self.forbidden, self.clean = 0, self.clean + 1
                if self.clean >= CALM_AFTER:
                    self.slowdowns = 0
                return result
            except FetchError as exc:
                if exc.code in ('RATE_LIMITED', 'RESTING'):
                    self.slowdowns, self.clean = self.slowdowns + 1, 0
                    if self.slowdowns > MAX_SLOWDOWNS:
                        raise Stop('rate_limited', f'{what}: the shop kept asking us to slow down '
                                                   f'({exc.code}); stopped after {MAX_SLOWDOWNS} pauses') from None
                    pause = min(BACKOFF_MAX_S, BACKOFF_S * 2 ** (self.slowdowns - 1))
                    pause = max(pause, rest_left(self.shop.origin + '/', self.web._clock()))
                    self.sleep(pause)
                    continue
                if exc.code == 'BOT_CHALLENGE':
                    raise Stop('blocked', f'{what}: the shop answered with a bot challenge; it is not bypassed') from None
                if exc.code == 'HTTP_4XX' and '403' in exc.reason:
                    self.forbidden += 1
                    if self.forbidden >= MAX_FORBIDDEN:
                        raise Stop('blocked', f'{what}: the shop refused {MAX_FORBIDDEN} reads in a row (403)') from None
                if exc.code in ('RUN_CAP', 'HOST_CAP'):
                    raise Stop('failed', f'{what}: {exc.reason}') from None
                raise

    # ---- Shopify /products.json and the WooCommerce Store API ----------------------------------
    def _listing(self, source: str) -> tuple[list[dict] | None, str | None]:
        shop, rows = self.shop, []
        if source == 'products_json':
            client, cap = Shopify(self.web, shop), SHOPIFY_MAX_PAGES
            self._get('meta.json', lambda: client.currency())
        else:
            client, cap = WooCommerce(self.web, shop), WOO_MAX_PAGES
        complete, note = False, None
        for page_no in range(1, cap + 1):
            try:
                if source == 'products_json':
                    raw = self._get(f'products.json page {page_no}', lambda: client.catalog_page(page_no))
                    batch, short = client.catalog_hits(raw, read_at=utc_iso(self.now())), not raw
                else:
                    raw, page = self._get(f'Store API page {page_no}', lambda: client.catalog_page(
                        page_no, per_page=WOO_PER_PAGE))
                    batch, short = client.catalog_rows(raw, read_at=utc_iso(page.observed_at)), len(raw) < WOO_PER_PAGE
            except FetchError as exc:
                if page_no == 1 and exc.code == 'ROBOTS':
                    return None, "robots.txt does not allow the shop's product listing"
                if page_no > 1 and exc.code in ('HTTP_4XX',):   # Store API answers 400 past the last page
                    complete = True
                    break
                raise self._partial(rows, Stop('failed', f'page {page_no}: {exc.code}: {exc.reason}'))
            except Stop as stop:
                raise self._partial(rows, stop)
            rows.extend(batch)
            if short:
                complete = True
                break
        if not complete:
            note = f'stopped at the {cap}-page safety cap; the catalogue may be longer'
        return _dedupe(rows), note

    def _partial(self, rows: list[dict], stop: Stop) -> Stop:
        """A listing that stopped part way keeps what it read plus the previous rows it did not reach."""
        if rows:
            seen = {r['url'] for r in rows}
            stop.rows = _dedupe(rows + [r for r in self.previous() if r['url'] not in seen])
            self.stats['carried'] = len(stop.rows) - len(_dedupe(rows))
        return stop

    # ---- merchant feed -------------------------------------------------------------------------
    def _feed(self) -> list[dict]:
        try:
            page = self._get('merchant feed', lambda: self.web.get(self.shop.feed_url, accept='xml', timeout=120,
                                                                   max_bytes=FEED_MAX_BYTES))
            rows = parse_merchant_feed(page.body, self.shop, read_at=utc_iso(page.observed_at))
        except FetchError as exc:
            raise Stop('failed', f'the registered merchant feed could not be read ({exc.code}: {exc.reason}); '
                                 f'the previous file is kept') from None
        if not rows:
            raise Stop('failed', 'the registered merchant feed has no usable items; the previous file is kept')
        return _dedupe(rows)

    # ---- sitemap shops: product URLs, then product pages ----------------------------------------
    def sitemap_entries(self) -> tuple[dict[str, str | None], bool]:
        """Electronics product URLs from the shop's sitemaps -> lastmod. Also says whether the walk was complete."""
        robots = self._get('robots.txt', lambda: self.web.robots_for(self.shop.origin + '/'))
        bare = self.shop.origin.replace('://www.', '://')
        queue = [u for u in (list(robots.sitemaps) or [self.shop.origin + '/sitemap.xml'])
                 if u.startswith(self.shop.origin) or u.startswith(bare)]
        seen, found, files, complete, dropped = set(), {}, 0, True, 0
        while queue:
            if files >= SITEMAP_MAX_FILES or len(found) >= SITEMAP_MAX_URLS:
                complete = False
                break
            url = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            try:
                page = self._get('sitemap', lambda: self.web.get(url, accept='xml', timeout=60,
                                                                 max_bytes=SITEMAP_MAX_BYTES))
            except FetchError:
                complete = False
                continue
            files += 1
            body = page.body
            if body[:2] == b'\x1f\x8b':
                try:
                    body = gzip.decompress(body)[:SITEMAP_MAX_BYTES]
                except (OSError, EOFError):
                    complete = False
                    continue
            text = body.decode('utf-8', 'replace')
            entries = []
            for block in SITEMAP_URL.findall(text):
                loc = SITEMAP_LOC.search(block)
                if loc:
                    mod = SITEMAP_LASTMOD.search(block)
                    # Entities such as &#38; must be decoded: left as is, '#' would cut the URL short.
                    entries.append((html.unescape(loc.group(1).strip()), mod.group(1) if mod else None))
            if '<sitemapindex' in text[:4000].lower():
                children = [u for u, _ in entries if u.startswith(self.shop.origin) or u.startswith(bare)]
                products = [u for u in children if 'product' in u.lower()]
                queue.extend(products or children)
                continue
            for loc, mod in entries:
                if PRODUCT_PATH.search(loc) and not NOT_PRODUCT.search(loc):
                    if is_electronics_url(loc):
                        found[loc] = mod
                    else:
                        dropped += 1
        self.stats.update(sitemap_files=files, not_electronics=dropped)
        return found, complete

    def plan(self, entries: dict[str, str | None], previous: dict[str, dict]) -> list[str]:
        """Which URLs to read now: all of them in catch-up mode; new, changed and a seventh revisit daily."""
        if self.mode == 'catch-up':
            order = list(entries)
        else:
            fresh, changed, unread, known = [], [], [], []
            for url, mod in entries.items():
                old = previous.get(url)
                if old is None:
                    fresh.append(url)
                elif mod and old.get('lastmod') != mod:
                    changed.append(url)
                elif not old.get('read_at'):
                    unread.append(url)
                else:
                    known.append(url)
            known.sort(key=lambda u: previous[u].get('read_at') or '')
            revisit = known[:math.ceil(len(known) * REVISIT_SHARE)]
            order = fresh + changed + unread + revisit
        return order[:self.max_pages] if self.max_pages is not None else order

    def _sitemap_shop(self) -> tuple[list[dict] | None, str | None]:
        entries, complete = self.sitemap_entries()
        if not entries:
            return None, 'no readable feed or product sitemap'
        previous = {r['url']: r for r in self.previous()}
        todo = self.plan(entries, previous)
        rows = {url: previous.get(url) or sitemap_row(self.shop, url, mod) for url, mod in entries.items()}
        if not complete:   # a partial sitemap walk does not prove a product is gone
            for url, row in previous.items():
                rows.setdefault(url, row)
        read = errors = gone = 0
        try:
            for url in todo:
                try:
                    page = self._get('product page', lambda: self.web.get(url, accept='html', timeout=30))
                except FetchError as exc:
                    if exc.code == 'HTTP_4XX' and ('404' in exc.reason or '410' in exc.reason):
                        rows.pop(url, None)
                        gone += 1
                        continue
                    if exc.code in ('ROBOTS', 'DENIED_PATH', 'OFF_SITE', 'BAD_URL'):
                        continue
                    errors += 1
                    if errors >= MAX_ERRORS_IN_A_ROW:
                        raise Stop('failed', f'{errors} product pages in a row could not be read (last: {exc.code})')
                    continue
                errors = 0
                read += 1
                product, _ = product_from_html(page, self.shop)
                mod = entries.get(url)
                if product is not None:
                    rows[url] = page_row(self.shop, url, mod, page, product)
                else:   # no product data on the page: kept as a lead, marked as read so it is not re-read daily
                    rows[url] = dict(sitemap_row(self.shop, url, mod), read_at=utc_iso(page.observed_at),
                                     page_sha256=page.sha256)
        except Stop as stop:
            stop.rows = list(rows.values())
            self.stats.update(read=read, planned=len(todo), gone=gone)
            raise
        self.stats.update(read=read, planned=len(todo), gone=gone)
        left = len(todo) - read
        note = None
        if self.mode == 'daily' and self.max_pages is not None and len(todo) == self.max_pages:
            note = f'daily page budget of {self.max_pages} reached; the rest is read on later days'
        if not complete:
            note = ((note + '; ') if note else '') + 'the sitemap walk stopped at its cap; earlier rows were kept'
        if left and not note:
            note = f'{left} planned pages could not be read'
        return list(rows.values()), note

    # ---- output ---------------------------------------------------------------------------------
    def _write(self, rows: list[dict]) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        payload = dict(shop_id=self.shop.shop_id, origin=self.shop.origin, fetched_at=utc_iso(self.now()),
                       mode=self.mode, rows=rows)
        fd, tmp = tempfile.mkstemp(dir=self.cache_dir, prefix=f'.{self.shop.shop_id}.', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(payload, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


def _dedupe(rows: list[dict]) -> list[dict]:
    seen, out = set(), []
    for r in rows:
        if r['url'] not in seen:
            seen.add(r['url'])
            out.append(r)
    return out


# ---- all shops -------------------------------------------------------------------------------
def catalogue_web(**overrides) -> SafeWeb:
    """The SafeWeb a catalogue refresh uses: one request every 2 s per shop, caps sized for catalogue work."""
    options = dict(min_interval_s=PAGE_INTERVAL_S, per_host_cap=120_000, run_cap=2_000_000,
                   max_bytes=40 * 1024 * 1024)
    options.update(overrides)
    return SafeWeb(**options)


def refresh_all(web: SafeWeb, shops: list, *, cache_dir: Path, mode: str = 'daily', max_pages: int | None = None,
                now=lambda: datetime.now(timezone.utc), sleep=time.sleep,
                emit: Callable[[dict], None] | None = None) -> list[dict]:
    """Refresh the shops in parallel (one thread per shop; pacing is per host). One report per shop."""
    reports, lock = [], threading.Lock()

    def one(shop):
        try:
            return ShopRefresh(web, shop, cache_dir=cache_dir, mode=mode, now=now, sleep=sleep,
                               max_pages=max_pages).run()
        except Exception as exc:  # noqa: BLE001 - one shop never sinks the refresh
            return dict(shop_id=shop.shop_id, status='failed', rows=0, priced=0, seconds=0.0,
                        reason=f'{type(exc).__name__} in the refresh')

    with ThreadPoolExecutor(max_workers=max(1, len(shops))) as pool:
        for fut in as_completed([pool.submit(one, s) for s in shops]):
            report = fut.result()
            with lock:
                reports.append(report)
                if emit:
                    emit(report)
    return reports
