"""Build every enabled shop's catalogue: priced rows read from the shop's own public data.

``python -m app.catalogue refresh [--catch-up] [--max-pages N] [shop_id ...]`` refreshes the shops in
parallel and writes ``var/scout-catalog/<shop_id>.json`` for each (the output contract is on #304):

* Shopify: the product URLs in its products sitemaps (electronics only), then each product's
  ``/products/<handle>.js`` for variants, prices, stock and condition options. Shopify refuses ``/products.json``
  to GitHub's runners (429, Retry-After: 60, across shops) but serves these (#354). Rows of other products read
  earlier from the full listing are kept as they are. With ``shopify_listing`` (reads on the AWS demo server,
  #532), the shop's ``/products.json`` listing is read instead, 250 products a request; if Shopify refuses its
  first page ("slow down"), the shop falls back to the per-product reads above in the same run.
* WooCommerce: the Store API product listing, 100 a page, until a short page (200-page cap).
* A shop with a registered merchant feed: the feed, read in one request. A feed that cannot be read is
  reported as ``failed`` and the previous file is kept; it is never silently replaced by a weaker source.
* Other HTML shops: the product URLs in their sitemaps (electronics only, judged from the URL), then each
  product page, read for title, price, stock and condition by ``storefronts.product_from_html``.

Catch-up mode reads every page once. Daily mode (the default) reads the URLs that are new or whose sitemap
``lastmod`` changed since the previous file, plus a rolling revisit of about a seventh of the other pages,
oldest first. The JSON listings (Store API, feed) are cheap and are read in full in both modes.

The nightly run only refreshes (#538). A sitemap shop whose first read is unfinished (no file yet, a catch-up
pass still open, or more than ``UNREAD_FIRST_READ`` pages never read) is skipped there with no request and left
to the catch-up job (``app.catalogue.catchup``). Every other shop gets its own nightly allowance, sized from
its own plan and bounded by its per-shop ceiling (``app.catalogue.budget``), so no shop can starve another.

Only priced listings are kept (#348). A listing with no price or a zero price ("call for price", "call for
availability") is left out and counted in the report as ``no_price``. A sitemap shop's file also lists those
pages under ``no_price``, so they are not read again unless their sitemap ``lastmod`` changes. Sitemap URLs that
have not been read yet stay as URL-only rows until their page is read.

Save-as-it-goes: a sitemap shop's file is written every ``SAVE_EVERY`` page reads, so a stopped or killed
run keeps what it read. A file written by a run that did not finish the shop (a save mid-run, a budget, error
or lock stop, an unfinished catch-up pass) is marked ``partial``: its ``fetched_at`` stays the time the shop was
last read completely (none if it never was) and ``read_until`` says when it was written, so buyer search never
takes a partial file for a fresh one (#538). A catch-up pass is recorded in the file (``catch_up: {started, complete}``); until
it is complete, the next run (catch-up or daily) reads only the pages not read since the pass started.

Every request is booked in the shared ledger before it is sent (``LedgerBooking``, #324) and goes through ``SafeWeb``: robots.txt, public addresses only, one request every 2 s per shop,
the shop's crawl delay, and its "slow down" answers (a ``Retry-After`` is waited out in full, or, above
BACKOFF_MAX_S, honoured by not asking again in the run). A shop that keeps saying "slow down" is backed off and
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
from types import SimpleNamespace
from typing import Callable
from urllib.parse import unquote, urlsplit

from app.catalogue.budget import (PAGE_CEILING, SITEMAP_MAX_FILES, UNREAD_FIRST_READ, WOO_MAX_PAGES,
                                      reads_pages, shop_ceiling)
from app.reading.storefronts import Shopify, WooCommerce, parse_merchant_feed, product_from_html
from app.reading.safe_web import FEED_MAX_BYTES, LEDGER_CODES, FetchError, SafeWeb, rest_left

MODES = ('catch-up', 'daily')
PAGE_INTERVAL_S = 2.0            # one request every 2 s per shop (approved for the catch-up pass)
SHOPIFY_MAX_PAGES = 200          # 250 products a page
WOO_PER_PAGE = 100               # WOO_MAX_PAGES (200) pages of 100 products: see catalogue.budget
DAILY_MAX_PAGES = PAGE_CEILING   # page reads per shop in one daily run (about 100 min at 2 s)
REVISIT_SHARE = 1 / 7            # daily: re-read about a seventh of the known pages, oldest first
RETRY_MIN_S = 300.0              # a shop dropped by the ledger is retried only with this much of the run left
ALLOWANCE_SLACK = 20             # requests over a shop's planned reads: robots.txt, meta.json, "slow down" retries
SITEMAP_MAX_URLS = 80_000
SITEMAP_MAX_BYTES = 60 * 1024 * 1024
BACKOFF_S = 30.0                 # first pause after a refused "slow down" retry; doubles, up to BACKOFF_MAX_S
BACKOFF_MAX_S = 600.0
MAX_SLOWDOWNS = 6                # refused retries before a shop is reported rate_limited ...
CALM_AFTER = 100                 # ... counted again from zero after this many clean reads in a row
MAX_FORBIDDEN = 3                # 403s in a row before a shop is reported blocked
MAX_ERRORS_IN_A_ROW = 25         # failed page reads in a row before a shop is reported failed
SAVE_EVERY = 200                 # sitemap shops: write the shop's file after this many page reads
BOOK_BLOCK = 10                  # requests booked in the ledger per transaction (about 20 s of reading)
BOOK_SECONDS = 60                # time bound booked per request (the longest read timeout)
LEDGER_WAIT_S = 120.0            # wait this long for a busy shop limit in the ledger before giving up
LEDGER_RETRY_S = 5.0
LEDGER_POOL_RETRY_S = 0.5        # pause before asking again after no ledger connection was free (#400)
LOCK_CHECK_S = 60.0              # how often a running refresh asks whether an evaluation lock started
LEDGER_STATUS = {'BUDGET': 'budget', 'LEDGER': 'failed', 'LEDGER_BUSY': 'rate_limited', 'EVAL_LOCK': 'stopped'}
OUT_OF_TIME = 'out_of_time'       # a status: the job's own deadline, not the shop (#575)
CATCH_UP_PENDING = 'first read unfinished, left to the catch-up job (#538)'


def utc_iso(when: datetime | None = None) -> str:
    return (when or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec='seconds')


# Pauses between os.replace attempts, about 2 s in total (#345).
REPLACE_BACKOFF = (0.05, 0.1, 0.2, 0.4, 0.5, 0.75)


def replace_with_retry(tmp, target) -> None:
    """``os.replace(tmp, target)``, retried while Windows refuses it because the target is open.

    On Windows, replacing a file another process has open (antivirus, a concurrent reader) raises
    PermissionError (WinError 5). Only that error is retried, with short pauses; anything else, or
    the last PermissionError, is raised. The caller removes ``tmp`` on failure.
    """
    for pause in REPLACE_BACKOFF:
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            time.sleep(pause)
    os.replace(tmp, target)


def _when(text) -> datetime | None:
    try:
        value = datetime.fromisoformat(str(text).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    return value if value.tzinfo else None


def unread_pages(payload: dict) -> int:
    """Sitemap URLs in a catalogue file whose page has never been read (URL-only rows)."""
    rows = payload.get('rows') if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return 0
    return sum(1 for r in rows if isinstance(r, dict) and r.get('source') == 'sitemap' and not r.get('read_at'))


def first_read_left(shop, payload: dict | None) -> str | None:
    """Why this shop's first read is unfinished, or None (#538). Only sitemap shops have first reads: a feed or a
    Store API listing is read in full every night. Unfinished means: no catalogue file, a catch-up pass that is
    not complete, or more than ``UNREAD_FIRST_READ`` pages never read."""
    if not reads_pages(getattr(shop, 'platform', None), getattr(shop, 'feed_url', None)):
        return None
    payload = payload if isinstance(payload, dict) else {}
    if not payload.get('rows') and not payload.get('no_price'):
        return 'no catalogue file yet'
    catch_up = payload.get('catch_up')
    if isinstance(catch_up, dict) and _when(catch_up.get('started')) and not catch_up.get('complete'):
        return 'a catch-up pass is not complete'
    unread = unread_pages(payload)
    if unread > UNREAD_FIRST_READ:
        return f'{unread} pages never read'
    return None


def read_since(row: dict | None, started: datetime | None) -> bool:
    """Whether this row's page was read at or after ``started`` (the start of a catch-up pass)."""
    if not row or started is None:
        return False
    when = _when(row.get('read_at'))
    return when is not None and when >= started


# ---- which sitemap URLs are electronics product pages ---------------------------------------
SITEMAP_URL = re.compile(r'<(?:url|sitemap)>(.*?)</(?:url|sitemap)>', re.IGNORECASE | re.DOTALL)
SITEMAP_LOC = re.compile(r'<loc>\s*(?:<!\[CDATA\[)?\s*([^<\s\]]+)\s*(?:\]\]>)?\s*</loc>', re.IGNORECASE)
SITEMAP_LASTMOD = re.compile(r'<lastmod>\s*([^<\s]+)\s*</lastmod>', re.IGNORECASE)
SHOPIFY_PRODUCT = re.compile(r'^/products/[^/]+/?$')
PRODUCT_PATH = re.compile(
    r'/(product|products|p|item|shop)/[^/?#]+|-\d{3,}\.html$|/[^/]+-[^/]+-[^/]+\.html$'
    # Lebanon Stores: /shop-1/<slug>. Its categories share the prefix with one- or two-word slugs
    # (/shop-1/consoles, /shop-1/laptops-computers) or a deeper path, so a product slug has three words or more.
    r'|/shop-\d+/[^/?#.]+-[^/?#]+-[^/?#]+/?(?:[?#]|$)'
    # Safa: /product-<slug>-<id> at the site root.
    r'|^https?://[^/]+/product-[^/?#]+-\d+/?(?:[?#]|$)',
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
# Accessory words that are also a device's own spec line: "16gb ddr5 ram 512gb ssd" on a laptop, "usb-c" on a
# monitor or headset, "30h battery" on earbuds. They do not drop a URL that names the device before them (#348).
SPEC_WORDS = frozenset('ram ssd hdd memory usb battery'.split())
AUDIO_WORDS = frozenset('''
headphone headphones headset headsets earbuds earbud earphone earphones airpods buds freebuds
'''.split())
COMPUTE_WORDS = frozenset('intel amd ryzen core celeron pentium snapdragon rtx gtx radeon'.split())
# ... unless the URL is a part or an accessory after all: a RAM stick, a drive, a dock, a power bank, a cooler.
PART_WORDS = frozenset('''
motherboard motherboards dimm sodimm docking station cpu processor drive drives connector lamp lightbar
cooler cooling thermal kit bank replacement splitter mixer
'''.split())


# Words that name our devices and also other things (#509). A supplement is sold as "30 Tablets" or "500 mcg";
# a sportswear line is called "GALAXY 8". Dosages and supplement words put a listing outside our categories;
# "tablet" names a device only next to a brand, a device word, a size or storage, or a model; "galaxy" names
# a phone only with Samsung or a Samsung model token (A27, S24, Z Flip, Note, Tab, Buds).
SUPPLEMENT = re.compile(r'(?<![a-z0-9])\d+(?:[.,]\d+)?[\s-]?(?:mg|mcg|µg|ug|iu)\b|\b(?:chewables?|effervescent|'
                        r'vitamins?|multivitamins?|supplements?|capsules?|softgels?|lozenges?|biotin|collagen|'
                        r'probiotics?|melatonin|dietary)\b', re.IGNORECASE)
TABLET_WORDS = frozenset({'tablet', 'tablets'})
# "30 Tablets", "120-tablets": a count of pills, not a size ("10.1 tablet") or "2-in-1 tablet".
TABLET_COUNT = re.compile(r'(?<![\w.,])(?<!in )(?<!in-)\d+[\s-]?(?:x[\s-]?)?tablets?\b', re.IGNORECASE)
# Device words too generic to vouch for "tablet" on their own.
TABLET_WEAK = TABLET_WORDS | frozenset({'pad', 'display', 'mobile', 'mobiles', 'galaxy'})
TABLET_SUPPORT = frozenset({'android', 'wifi', 'lte', 'cellular'})
DEVICE_SPEC = re.compile(r'\d+(?:[.,]\d+)?[\s-]?(?:gb|tb|inch(?:es)?|in\b|["”″])', re.IGNORECASE)
MODEL_TOKEN = re.compile(r'\b[a-z]{1,4}\d{1,4}[a-z]{0,3}\b', re.IGNORECASE)
VITAMIN_CODE = re.compile(r'^(?:[abcdek]\d{1,2}|q10|coq10|omega\d)$', re.IGNORECASE)
GALAXY_MODEL = re.compile(r'\b(?:[a-z]\d{1,3}[a-z]{0,3}|flip\d*|fold\d*|note\d*|tab|buds\d*)\b', re.IGNORECASE)


def is_supplement(text: str) -> bool:
    """Whether a title or URL names a dosage or a supplement ("500 mcg", "Chewable", "Vitamin C") (#509)."""
    return bool(SUPPLEMENT.search(str(text or '')))


def not_device_words(text: str) -> frozenset[str]:
    """The device words in a title or URL that name something else here (#509): "tablets" after a count or
    with no brand, device word, size, storage or model beside it; "galaxy" with neither Samsung nor a model
    token. Callers treat these words as ordinary words."""
    low = str(text or '').lower()
    words = set(WORD.findall(low))
    drop = set()
    if 'galaxy' in words and 'samsung' not in words and not GALAXY_MODEL.search(low):
        drop.add('galaxy')
    tablets = words & TABLET_WORDS
    if tablets:
        support = ((words & (DEVICE_WORDS | BRAND_WORDS)) - TABLET_WEAK) | (words & TABLET_SUPPORT)
        if 'galaxy' in words and 'galaxy' not in drop:
            support.add('galaxy')
        model = any(not VITAMIN_CODE.match(m) for m in MODEL_TOKEN.findall(low))
        if TABLET_COUNT.search(low) or not (support or model or DEVICE_SPEC.search(low)):
            drop |= tablets
    return frozenset(drop)


def _spec_line(words: list[str], vetoes: set[str]) -> bool:
    """Whether the accessory words that would drop this URL are only the spec line of the device it names.

    Every veto must be a spec word, the URL must name no part, a device word (or a brand with a processor
    word) must come before the first spec word, and no spec word may follow a computer or phone word directly
    ("laptop ram", "laptop memory" are parts; "headset memory foam" is not). "usb" may stand anywhere ("usb
    gaming headset"); "battery" is a spec only for headphones and earbuds."""
    if not vetoes or not vetoes <= SPEC_WORDS or set(words) & PART_WORDS:
        return False
    if 'battery' in vetoes and not set(words) & AUDIO_WORDS:
        return False
    first_device = next((i for i, w in enumerate(words) if w in DEVICE_WORDS), None)
    if first_device is None and set(words) & BRAND_WORDS:
        first_device = next((i for i, w in enumerate(words) if w in COMPUTE_WORDS), None)
    if first_device is None:
        return False
    for i, w in enumerate(words):
        if w in vetoes and w != 'usb' and (i < first_device or words[i - 1] in DEVICE_WORDS - AUDIO_WORDS):
            return False
    return True


def is_electronics_url(url: str) -> bool:
    """Whether a sitemap product URL is likely a phone, laptop, tablet, monitor or headphones listing.

    Judged from the URL words only, before any page is read. A URL with too few words to judge (a numeric
    id, an Arabic slug) is kept: an unknown is read, not dropped."""
    path = unquote(urlsplit(url).path).lower()
    words = WORD.findall(path)
    if is_supplement(path.replace('-', ' ').replace('_', ' ')):
        return False
    vetoes = set(words) & NOT_TARGET_WORDS
    if 'case' in vetoes and all(i and words[i - 1] == 'charging' for i, w in enumerate(words) if w == 'case'):
        vetoes.discard('case')   # earbuds "with charging case"
    if vetoes and not _spec_line(words, vetoes):
        return False
    drop = not_device_words(path.replace('-', ' ').replace('_', ' ').replace('/', ' '))
    if set(words) & (DEVICE_WORDS | BRAND_WORDS) - drop:
        return True
    if drop:
        return False   # it named "tablets" or "galaxy", and they name something else here (#509)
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

    def __init__(self, status: str, reason: str, code: str | None = None):
        super().__init__(reason)
        self.status, self.reason, self.code = status, reason, code


class ShopRefresh:
    def __init__(self, web: SafeWeb, shop, *, cache_dir: Path, mode: str = 'daily',
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 sleep: Callable[[float], None] = time.sleep, max_pages: int | None = None,
                 allow: Callable[[str, int], None] | None = None, first_read: bool = False,
                 shopify_listing: bool = False, deadline: float | None = None,
                 clock: Callable[[], float] = time.monotonic):
        if mode not in MODES:
            raise ValueError(f'mode must be one of {MODES}')
        self.web, self.shop, self.cache_dir, self.mode = web, shop, Path(cache_dir), mode
        self.shopify_listing = shopify_listing
        self.deadline, self.clock = deadline, clock   # stop reading here and report, before the job is killed (#575)
        self.cut = False                              # the plan was cut by a page budget or the deadline
        self.known_pages_only = False                 # no sitemap: an open first read resumed from its known pages
        self.now, self.sleep = now, sleep
        self.max_pages = max_pages if max_pages is not None else (None if mode == 'catch-up' else DAILY_MAX_PAGES)
        self.path = self.cache_dir / f'{shop.shop_id}.json'
        self.slowdowns = self.forbidden = self.clean = 0
        self.stats: dict = {}
        self.catch_up: dict | None = None   # the catch-up pass this run belongs to, written to the file
        self.no_price: dict | None = None   # sitemap shops: url -> {lastmod, read_at} of pages with no price
        self.allow = allow                  # tells the ledger booking this shop's planned reads (its allowance)
        # The catch-up job's passes (#538): a new pass reads only the pages never read, not the whole shop again.
        self.first_read = first_read
        self._last_complete: tuple | None = None   # (fetched_at,) of the previous file, for partial writes

    # The previous file is the state daily mode starts from (H3b puts yesterday's snapshot there).
    def previous(self) -> list[dict]:
        rows = self._previous_file().get('rows', [])
        return [r for r in rows if isinstance(r, dict) and r.get('url')] if isinstance(rows, list) else []

    def _previous_file(self) -> dict:
        try:
            payload = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _pass(self) -> datetime | None:
        """Pick up the catch-up pass: a catch-up run continues an unfinished one or starts a new one; a daily
        run continues an unfinished one. Returns the pass start while it is unfinished."""
        old = self._previous_file().get('catch_up')
        old = old if isinstance(old, dict) and _when(old.get('started')) else None
        unfinished = old is not None and not old.get('complete')
        if self.mode == 'catch-up':
            self.catch_up = dict(old) if unfinished else dict(started=utc_iso(self.now()), complete=False)
            if self.first_read and not unfinished:
                self.catch_up['first_read'] = True   # this pass reads only pages never read (#538)
        else:
            self.catch_up = dict(old) if old else None
        if self.catch_up and not self.catch_up.get('complete'):
            self.stats['resumed'] = unfinished
            return _when(self.catch_up['started'])
        return None

    def run(self) -> dict:
        started = time.monotonic()
        before = self.web.host_requests(self.shop.origin + '/')
        out = dict(shop_id=self.shop.shop_id, status='ok', rows=0, priced=0)
        if self.mode == 'daily':
            pending = first_read_left(self.shop, self._previous_file())
            if pending:   # the nightly run only refreshes: no request, the last file carries over (#538)
                out.update(status='skipped', reason=f'{CATCH_UP_PENDING}: {pending}', catch_up_pending=True,
                           rows=None, priced=None, requests=0, seconds=0.0, mode=self.mode)
                return out
        try:
            rows, note = self._read()
            if rows is None:
                out.update(status='skipped', reason=note)
            else:
                # Read to the end of its plan. A catch-up pass with pages left is still partial (#538).
                complete = not self.stats.get('catch_up_left') and not self.known_pages_only
                self._write(rows, partial=not complete)
                out.update(rows=len(rows), priced=sum(1 for r in rows if r.get('price') is not None))
                if not complete:
                    out['partial'] = True
                if note:
                    out['reason'] = note
        except Stop as stop:
            out.update(status=stop.status, reason=stop.reason)
            if stop.code == 'LEDGER':
                out['ledger_drop'] = True   # retried once at the end of the run (#538)
            partial = getattr(stop, 'rows', None)
            if partial:
                self._write(partial, partial=True)
                out.update(rows=len(partial), priced=sum(1 for r in partial if r.get('price') is not None),
                           partial=True)
        except FetchError as exc:
            out.update(status='failed', reason=f'{exc.code}: {exc.reason}')
            if exc.code == 'LEDGER':
                out['ledger_drop'] = True
        out.update(seconds=round(time.monotonic() - started, 1), mode=self.mode,
                   requests=self.web.host_requests(self.shop.origin + '/') - before, **self.stats)
        return out

    def _read(self) -> tuple[list[dict] | None, str | None]:
        shop = self.shop
        if shop.feed_url:
            return self._feed(), None
        if shop.platform == 'shopify':
            if self.shopify_listing:
                return self._shopify_listing()
            return self._sitemap_shop(shopify=True)
        if shop.platform == 'woocommerce':
            return self._listing('store_api')
        if shop.platform in ('html', 'merchant_feed'):
            return self._sitemap_shop()
        return None, f'no public catalogue to read for platform {shop.platform}'

    def _no_price(self, previous: dict[str, dict]) -> dict[str, dict]:
        """Pages read before that published no price: the previous file's ``no_price`` list, plus rows of older
        files that were read and still had no price (moved out of the catalogue on this run)."""
        saved = self._previous_file().get('no_price')
        out = {u: dict(v) for u, v in saved.items() if isinstance(v, dict)} if isinstance(saved, dict) else {}
        out.update({url: dict(lastmod=r.get('lastmod'), read_at=r.get('read_at')) for url, r in previous.items()
                    if r.get('read_at') and r.get('price') is None})
        return out

    # ---- reads with back-off -------------------------------------------------------------------
    def _time_left(self) -> float:
        return math.inf if self.deadline is None else self.deadline - self.clock()

    def _out_of_time(self, what: str) -> Stop:
        self.cut = True
        return Stop(OUT_OF_TIME, f"{what}: the job's time ran out; the rest waits for the next job")

    def _get(self, what: str, read: Callable):
        """Run one read, waiting out "slow down" answers; a blocking shop stops the refresh."""
        while True:
            if self._time_left() <= 0:
                raise self._out_of_time(what)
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
                    asked = getattr(exc, 'retry_after', None) or 0.0
                    if asked > BACKOFF_MAX_S:   # honoured by not asking again in this run
                        raise Stop('rate_limited', f'{what}: the shop asked us to wait {round(asked)} s '
                                                   '(Retry-After); it is not asked again in this run') from None
                    pause = min(BACKOFF_MAX_S, BACKOFF_S * 2 ** (self.slowdowns - 1))
                    pause = max(pause, asked, rest_left(self.shop.origin + '/', self.web._clock()))
                    if pause >= self._time_left():
                        raise self._out_of_time(f'{what}: asked to slow down for {round(pause)} s') from None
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
                if exc.code in LEDGER_CODES:
                    raise Stop(LEDGER_STATUS[exc.code], f'{what}: {exc.reason}', exc.code) from None
                raise

    # ---- Shopify /products.json and the WooCommerce Store API ----------------------------------
    def _listing(self, source: str, *, first: list[dict] | None = None) -> tuple[list[dict] | None, str | None]:
        shop, rows = self.shop, []
        if source == 'products_json':
            client, cap = Shopify(self.web, shop), SHOPIFY_MAX_PAGES
            if first is None:
                self._get('meta.json', lambda: client.currency())
        else:
            client, cap = WooCommerce(self.web, shop), WOO_MAX_PAGES
        complete, note = False, None
        for page_no in range(1, cap + 1):
            try:
                if source == 'products_json':
                    raw = first if page_no == 1 and first is not None else self._get(
                        f'products.json page {page_no}', lambda: client.catalog_page(page_no))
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
        return self._priced(_dedupe(rows)), note

    def _shopify_listing(self) -> tuple[list[dict] | None, str | None]:
        """The full ``/products.json`` listing (from an address Shopify does not throttle, #532). A refused
        first page ("slow down") falls back to the sitemap and per-product reads in the same run."""
        client = Shopify(self.web, self.shop)
        self._get('meta.json', lambda: client.currency())
        try:
            first = client.catalog_page(1)
        except FetchError as exc:
            if exc.code not in ('RATE_LIMITED', 'RESTING', 'ROBOTS'):
                raise
            self.stats['listing'] = f'refused ({exc.code}); read product by product'
            return self._sitemap_shop(shopify=True)
        self.stats['listing'] = 'read'
        started = self._pass()
        rows, note = self._listing('products_json', first=first)
        if started is not None and note is None:   # the whole listing was read: the catch-up pass is done
            self.catch_up.update(complete=True, finished=utc_iso(self.now()))
        return rows, note

    def _priced(self, rows: list[dict]) -> list[dict]:
        """Only listings with a price stay in the catalogue; "call for price" items (price 0 or none) are
        counted in the report and left out."""
        kept = [r for r in rows if r.get('price') is not None]
        self.stats['no_price'] = len(rows) - len(kept)
        return kept

    def _partial(self, rows: list[dict], stop: Stop) -> Stop:
        """A listing that stopped part way keeps what it read plus the previous rows it did not reach."""
        if rows:
            seen = {r['url'] for r in rows}
            stop.rows = self._priced(_dedupe(rows + [r for r in self.previous() if r['url'] not in seen]))
            self.stats['carried'] = len(stop.rows) - len(self._priced(_dedupe(rows)))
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
        rows = self._priced(_dedupe(rows))
        if not rows:
            raise Stop('failed', 'the registered merchant feed has no usable items; the previous file is kept')
        return rows

    # ---- sitemap shops: product URLs, then product pages ----------------------------------------
    def sitemap_entries(self) -> tuple[dict[str, str | None], bool]:
        """Electronics product URLs from the shop's sitemaps -> lastmod. Also says whether the walk was complete."""
        robots = self._get('robots.txt', lambda: self.web.robots_for(self.shop.origin + '/'))
        site = _site(self.shop.origin)
        shopify = self.shop.platform == 'shopify'
        self.other_urls: set[str] = set()   # product URLs that are not electronics (kept, never read)
        queue = [u for u in (list(robots.sitemaps) or [self.shop.origin + '/sitemap.xml']) if _site(u) == site]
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
                children = [u for u, _ in entries if _site(u) == site]
                products = [u for u in children if 'product' in u.lower()]
                queue.extend(products or children)
                continue
            for loc, mod in entries:
                if shopify:   # the listing's own URL form (www or not), so rows match /products.json rows
                    if _site(loc) != site or not SHOPIFY_PRODUCT.search(urlsplit(loc).path):
                        continue
                    loc = self.shop.origin + urlsplit(loc).path.rstrip('/')
                if PRODUCT_PATH.search(loc) and not NOT_PRODUCT.search(loc):
                    if is_electronics_url(loc):
                        found[loc] = mod
                    else:
                        dropped += 1
                        self.other_urls.add(loc)
        self.stats.update(sitemap_files=files, not_electronics=dropped)
        return found, complete

    def plan(self, entries: dict[str, str | None], previous: dict[str, dict],
             started: datetime | None = None) -> list[str]:
        """Which URLs to read now: all of them in catch-up mode; new, changed and a seventh revisit daily.

        While a catch-up pass that started at ``started`` is unfinished, pages read since then are not read
        again: catch-up reads the rest, and daily reads new and changed pages, then the rest of the pass."""
        if self.mode == 'catch-up' and (self.catch_up or {}).get('first_read'):
            order = [u for u in entries if not (previous.get(u) or {}).get('read_at')]   # never read (#538)
        elif self.mode == 'catch-up':
            order = [u for u in entries if not read_since(previous.get(u), started)]
        elif started is not None:
            fresh = [u for u in entries if u not in previous]
            changed = [u for u in entries if u in previous and _changed(previous[u], entries[u])]
            first = set(fresh) | set(changed)
            rest = [u for u in entries if u not in first and not read_since(previous.get(u), started)]
            rest.sort(key=lambda u: previous[u].get('read_at') or '')
            order = fresh + changed + rest
        else:
            fresh, changed, unread, known = [], [], [], []
            for url, mod in entries.items():
                old = previous.get(url)
                if old is None:
                    fresh.append(url)
                elif _changed(old, mod):
                    changed.append(url)
                elif not old.get('read_at'):
                    unread.append(url)
                else:
                    known.append(url)
            known.sort(key=lambda u: previous[u].get('read_at') or '')
            revisit = known[:math.ceil(len(known) * REVISIT_SHARE)]
            order = fresh + changed + unread + revisit
        if self.max_pages is not None and len(order) > self.max_pages:
            self.cut = True
            return order[:self.max_pages]
        return order

    def _sitemap_shop(self, *, shopify: bool = False) -> tuple[list[dict] | None, str | None]:
        """Product URLs from the sitemaps, then each planned product read: its HTML page, or for a Shopify
        shop its ``/products/<handle>.js`` (the reader live search uses), which Shopify serves to an address
        that it refuses ``/products.json`` (#354)."""
        if shopify:
            client = Shopify(self.web, self.shop)
            self._get('meta.json', lambda: client.currency())

            def read_product(url):
                product = client.product(url)
                return SimpleNamespace(observed_at=product.observed_at, sha256=product.sha256), product
        else:
            def read_product(url):
                page = self.web.get(url, accept='html', timeout=30)
                return page, product_from_html(page, self.shop)[0]
        entries, complete = self.sitemap_entries()
        previous = {r['url']: r for r in self.previous()}
        if not entries and self.mode == 'catch-up' and self.first_read:
            # The sitemap is gone or unreadable: an unfinished first read goes on from the pages it already
            # knows (#575). That does not prove today's product list, so the read is never published fresh.
            entries = {u: r.get('lastmod') for u, r in previous.items()
                       if r.get('source') == 'sitemap' and not r.get('read_at') and _site(u) == _site(self.shop.origin)}
            complete, self.known_pages_only = False, bool(entries)
            self.stats['known_pages_only'] = self.known_pages_only
        if not entries:
            return None, 'no readable feed or product sitemap'
        no_price = self._no_price(previous)
        for url in no_price:
            previous.pop(url, None)
        # A page read before with no price is not read again unless its sitemap lastmod changes.
        live = {u: m for u, m in entries.items()
                if u not in no_price or (m and no_price[u].get('lastmod') != m)}
        if complete:   # a product gone from a complete sitemap is forgotten
            no_price = {u: v for u, v in no_price.items() if u in entries}
        self.no_price = no_price
        started = self._pass()
        todo = self.plan(live, previous, started)
        self.stats['planned_reads'] = len(todo)
        if self.allow is not None:   # the shop's own allowance: its planned reads, up to its ceiling (#538)
            self.allow(self.shop.shop_id, len(todo))
        rows = {url: previous.get(url) or sitemap_row(self.shop, url, mod) for url, mod in live.items()}
        if not complete:   # a partial sitemap walk does not prove a product is gone
            for url, row in previous.items():
                rows.setdefault(url, row)
        for url in getattr(self, 'other_urls', ()):   # Shopify: rows read from the full listing are kept as they are
            if shopify and url in previous:
                rows.setdefault(url, previous[url])
        read = errors = gone = 0
        unreadable: set[str] = set()   # robots or the URL rules forbid it: done for this pass
        try:
            for url in todo:
                if self._time_left() <= 0:   # stop and report before the job is killed
                    self.cut = True
                    break
                try:
                    page, product = self._get('product page', lambda: read_product(url))
                except FetchError as exc:
                    if exc.code == 'HTTP_4XX' and ('404' in exc.reason or '410' in exc.reason):
                        rows.pop(url, None)
                        no_price.pop(url, None)
                        gone += 1
                        continue
                    if exc.code in ('ROBOTS', 'DENIED_PATH', 'OFF_SITE', 'BAD_URL', 'NOT_PRODUCT'):
                        unreadable.add(url)
                        continue
                    errors += 1
                    if errors >= MAX_ERRORS_IN_A_ROW:
                        raise Stop('failed', f'{errors} product pages in a row could not be read (last: {exc.code})')
                    continue
                errors = 0
                read += 1
                mod = entries.get(url)
                row = page_row(self.shop, url, mod, page, product) if product is not None else None
                if row is not None and shopify:
                    row.update(source='product_js', condition=row['condition'] or _variant_condition(product))
                if row is not None and row['price'] is not None:
                    rows[url] = row
                    no_price.pop(url, None)
                else:   # no price on the page ("call for price", no product data): out of the catalogue
                    rows.pop(url, None)
                    no_price[url] = dict(lastmod=mod, read_at=utc_iso(page.observed_at))
                if read % SAVE_EVERY == 0:   # save as it goes: a stopped run keeps what it read
                    self._write(list(rows.values()), partial=True)
                    self.stats['saves'] = self.stats.get('saves', 0) + 1
        except Stop as stop:
            stop.rows = list(rows.values())
            self.stats.update(read=read, planned=len(todo), gone=gone)
            raise
        except BaseException:   # interrupted (Ctrl+C, the job being stopped): keep what was read, then stop
            self.stats.update(read=read, planned=len(todo), gone=gone)
            self._write(list(rows.values()), partial=True)
            raise
        self.stats.update(read=read, planned=len(todo), gone=gone, no_price=len(no_price))
        if started is not None:
            if self.catch_up.get('first_read'):   # done once every page has been read at least once
                left_in_pass = sum(1 for u in entries if u in rows and u not in unreadable
                                   and not rows[u].get('read_at'))
            else:
                left_in_pass = sum(1 for u in entries if u in rows and u not in unreadable
                                   and not read_since(rows[u], started))
            self.stats['catch_up_left'] = left_in_pass
            # A first read is done once every known page was tried; a few pages that failed are ordinary nightly
            # work (UNREAD_FIRST_READ), and a pass that could never complete would be queued for ever (#575).
            tried = self.catch_up.get('first_read') and not self.cut and left_in_pass <= UNREAD_FIRST_READ
            if (not left_in_pass and complete) or tried:
                self.catch_up.update(complete=True, finished=utc_iso(self.now()))
                self.stats['pass_complete'] = True
        left = len(todo) - read
        if self.cut:
            self.stats['cut'] = True
        note = None
        if self.mode == 'daily' and self.max_pages is not None and len(todo) == self.max_pages:
            note = f'daily page budget of {self.max_pages} reached; the rest is read on later days'
        if not complete:
            note = ((note + '; ') if note else '') + 'the sitemap walk stopped at its cap; earlier rows were kept'
        if self.known_pages_only:
            note += '; no readable sitemap: only pages already known were read'
        if left and not note:
            note = f'{left} planned pages could not be read'
        if self.stats.get('catch_up_left'):
            note = ((note + '; ') if note else '') + (
                f"first read done; {self.stats['catch_up_left']} pages left to the nightly run"
                if self.stats.get('pass_complete') else
                f"catch-up pass unfinished: {self.stats['catch_up_left']} pages left for the next run")
        return list(rows.values()), note

    # ---- output ---------------------------------------------------------------------------------
    def _write(self, rows: list[dict], *, partial: bool = False) -> None:
        """Write the shop's file. ``fetched_at`` is when the shop was last read completely: now for a finished
        read, else the previous file's (none if it never was), with ``partial`` and ``read_until`` (#538)."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        if partial:
            if self._last_complete is None:   # the file on disk before this run's first write
                self._last_complete = (_when(self._previous_file().get('fetched_at')),)
            fetched = utc_iso(self._last_complete[0]) if self._last_complete[0] else None
        else:
            fetched = utc_iso(self.now())
        payload = dict(shop_id=self.shop.shop_id, origin=self.shop.origin, fetched_at=fetched,
                       mode=self.mode, rows=rows)
        if self.catch_up is not None:
            payload['catch_up'] = dict(self.catch_up)
        if self.no_price is not None:
            payload['no_price'] = self.no_price   # sitemap shops: pages read with no price, not read again
        if partial:
            payload['partial'] = True   # not a complete read; the run's report says how it ended
            payload['read_until'] = utc_iso(self.now())
        fd, tmp = tempfile.mkstemp(dir=self.cache_dir, prefix=f'.{self.shop.shop_id}.', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(payload, f, ensure_ascii=False)
            replace_with_retry(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


def _changed(old: dict, lastmod: str | None) -> bool:
    """Whether the sitemap says a known product changed. A row read from a listing has no lastmod of its
    own: it changed only if the sitemap's lastmod is newer than the row's read."""
    if not lastmod or old.get('lastmod') == lastmod:
        return False
    if old.get('lastmod') is None and old.get('read_at'):
        mod, read = _when(lastmod), _when(old['read_at'])
        return mod is None or read is None or mod > read
    return True


def _variant_condition(product) -> str | None:
    """The condition values the shop's variants publish (a "Condition" option), as listed, or None."""
    values = sorted({v.condition.strip() for v in product.variants if v.condition and v.condition.strip()})
    return ' | '.join(values)[:80] or None


def _dedupe(rows: list[dict]) -> list[dict]:
    seen, out = set(), []
    for r in rows:
        if r['url'] not in seen:
            seen.add(r['url'])
            out.append(r)
    return out


# ---- the shared ledger -----------------------------------------------------------------------
def _site(url: str) -> str:
    host = (urlsplit(url).hostname or '').lower()
    return host[4:] if host.startswith('www.') else host


class _ShopBooking:
    def __init__(self, shop):
        self.shop, self.lock, self.job = shop, threading.Lock(), None
        self.tokens: list[str] = []
        self.booked = self.used = self.bookings = self.released = 0
        self.ms = 0.0
        self.ceiling: int | None = None     # nightly: the shop's fixed per-run ceiling (catalogue.budget)
        self.allowance: int | None = None   # nightly: its planned reads plus slack, up to the ceiling
        self.plan: tuple[int, int] | None = None   # (requests made before the plan, planned pages)
        self.hosts: set[str] = set()        # bare and www: a shop that redirects uses both for every page


class LedgerBooking:
    """Books every catalogue request in the shared ledger before SafeWeb sends it (#324, option B).

    One ledger job per shop per run (``catalogue:<run>:<shop_id>``), in the ``catalogue`` scope of the UTC
    day (daily) or the weekly ``catalogue:catch-up:<ISO week>`` scope (#538). A nightly shop books at most its
    own allowance: the requests its plan needs (``allow``), never more than its fixed ceiling
    (``catalogue.budget.ceiling``); past it the shop stops with status ``budget``, so no shop can use another
    shop's share of the day. Requests are booked ``block`` at a time, one
    ledger entry each, so a shop reading one page every 2 s takes the ledger lock about every 20 s. A shop
    limit that is busy (other clients' reads of the same shop) is waited out for up to LEDGER_WAIT_S; an
    exhausted budget stops the shop (status ``budget``) and keeps what it read. Every LOCK_CHECK_S the
    evaluation lock is asked again; a lock that started stops the refresh (status ``stopped``).

    Every shop thread shares one connection pool, and bookings run one at a time on the ledger's row
    lock, so at the start of a run most threads wait for a connection. A pool checkout that times out
    (``sqlalchemy.exc.TimeoutError``) has sent no SQL, so it is asked again, like a busy shop limit,
    for up to ``wait_s`` (#400); it never books twice."""

    def __init__(self, ledger, run_id: str, shops: list, *, catch_up: bool, block: int = BOOK_BLOCK,
                 seconds: float = BOOK_SECONDS, lock_check: Callable[[], dict | None] | None = None,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                 wait_s: float = LEDGER_WAIT_S, limits=None, discovery: bool = False):
        from app.spending.ledger import SHOP_LIMITS
        self.ledger, self.run_id, self.catch_up, self.block, self.seconds = ledger, run_id, catch_up, block, seconds
        self.lock_check, self.clock, self.sleep, self.wait_s = lock_check, clock, sleep, wait_s
        self.limits = limits or SHOP_LIMITS
        self.discovery = discovery   # #434: admission reads go to the weekly discovery-reads scope
        self.shops = {_site(s.origin): _ShopBooking(s) for s in shops}
        if not catch_up and not discovery:   # nightly: every shop's fixed ceiling (#538)
            for entry in self.shops.values():
                entry.ceiling = shop_ceiling(entry.shop)
        self._lock_lock, self._lock_checked, self._locked = threading.Lock(), float('-inf'), None

    def _entry(self, shop_id: str) -> _ShopBooking | None:
        return next((e for e in self.shops.values() if e.shop.shop_id == shop_id), None)

    def allow(self, shop_id: str, pages: int) -> None:
        """The shop's plan is known: its allowance is the requests made so far, its planned page reads and
        ``ALLOWANCE_SLACK``, never more than its ceiling. Only nightly runs have allowances."""
        entry = self._entry(shop_id)
        if entry is None or entry.ceiling is None:
            return
        with entry.lock:
            entry.plan = (entry.used, max(0, int(pages)))
            self._size(entry)

    @staticmethod
    def _size(entry: _ShopBooking) -> None:
        """Two requests a planned page once the shop was seen on both its hosts: each redirect between its bare
        and www address is a booked request of its own (#538: karizma and classic_phones were cut off half way)."""
        before, pages = entry.plan
        per_page = 2 if len(entry.hosts) > 1 else 1
        entry.allowance = min(entry.ceiling, before + pages * per_page + ALLOWANCE_SLACK)

    def limit(self, shop_id: str) -> int | None:
        """The most requests this shop may still book in this run: its allowance, or else its ceiling."""
        entry = self._entry(shop_id)
        if entry is None:
            return None
        return entry.allowance if entry.allowance is not None else entry.ceiling

    def __call__(self, url: str) -> None:
        entry = self.shops.get(_site(url))
        if entry is None:
            raise FetchError('LEDGER', 'this host is not a shop of this catalogue run; nothing was booked')
        with entry.lock:
            host = (urlsplit(url).hostname or '').lower()
            if host not in entry.hosts:
                entry.hosts.add(host)
                if entry.plan is not None:   # the first redirect came after the plan
                    self._size(entry)
            cap = entry.allowance if entry.allowance is not None else entry.ceiling
            if cap is not None and entry.used >= cap:
                what = 'nightly allowance' if entry.allowance is not None else 'nightly ceiling'
                raise FetchError('BUDGET', f"the shop's {what} of {cap} requests is used up (#538)")
            if not entry.tokens:
                self._refill(entry)
            entry.tokens.pop()
            entry.used += 1

    def _check_lock(self) -> None:
        if self.lock_check is None:
            return
        with self._lock_lock:
            if self._locked is None and self.clock() - self._lock_checked >= LOCK_CHECK_S:
                self._lock_checked = self.clock()
                try:
                    self._locked = self.lock_check() or None
                except Exception as exc:  # noqa: BLE001 - an unknown lock state stops reading
                    raise FetchError('LEDGER', f'the evaluation lock could not be checked ({type(exc).__name__})') from None
            if self._locked:
                raise FetchError('EVAL_LOCK', f"evaluation lock #{self._locked.get('issue')} started; "
                                              'the catalogue stops until it ends')

    def _refill(self, entry: _ShopBooking) -> None:
        from sqlalchemy.exc import TimeoutError as PoolTimeout
        from app.spending.ledger import BudgetDenied
        self._check_lock()
        give_up = self.clock() + self.wait_s
        while True:
            started = time.perf_counter()
            try:
                if entry.job is None:
                    extra = {'discovery': True} if self.discovery else {}
                    entry.job = self.ledger.open_catalogue(f'catalogue:{self.run_id}:{entry.shop.shop_id}',
                                                           catch_up=self.catch_up, **extra)
                block = self.block
                cap = entry.allowance if entry.allowance is not None else entry.ceiling
                if cap is not None:   # never book past the shop's own share (unused bookings are returned anyway)
                    block = max(1, min(block, cap - entry.used))
                tokens = entry.job.book(entry.shop.shop_id, block, self.seconds, limits=self.limits)
            except BudgetDenied as exc:
                if 'workload' not in str(exc):
                    raise FetchError('BUDGET', f'the shared ledger refused the read: {exc}') from None
                if self.clock() >= give_up:
                    raise FetchError('LEDGER_BUSY', "the shop's shared request limit stayed busy") from None
                self.sleep(LEDGER_RETRY_S)
                continue
            except PoolTimeout:
                # No connection was free (the checkout gives up before any SQL is sent), so nothing was
                # opened or booked: ask again. Other threads are booking meanwhile (#400).
                if self.clock() >= give_up:
                    raise FetchError('LEDGER', 'the shared ledger could not be reached (TimeoutError): '
                                               f'no ledger connection was free for {self.wait_s:.0f} s') from None
                self.sleep(LEDGER_POOL_RETRY_S)
                continue
            except Exception as exc:  # noqa: BLE001 - no booking, no request
                raise FetchError('LEDGER', f'the shared ledger could not be reached ({type(exc).__name__})') from None
            finally:
                entry.ms += (time.perf_counter() - started) * 1000
            entry.tokens.extend(tokens)
            entry.booked += len(tokens)
            entry.bookings += 1
            return

    def finish(self, shop_id: str) -> dict:
        """Return the shop's unused bookings; the counts for its report line."""
        entry = self._entry(shop_id)
        if entry is None:
            return {}
        with entry.lock:
            if entry.tokens and entry.job is not None:
                try:
                    entry.released += entry.job.release(entry.tokens)
                except Exception:  # noqa: BLE001 - unreleased bookings stay counted, which is conservative
                    pass
                entry.tokens = []
            out = dict(ledger_booked=entry.booked - entry.released, ledger_bookings=entry.bookings,
                       ledger_ms_per_request=round(entry.ms / entry.used, 1) if entry.used else None)
            if entry.ceiling is not None:
                out.update(allowance=entry.allowance, ceiling=entry.ceiling)
            return out

    def close(self) -> None:
        for entry in self.shops.values():
            self.finish(entry.shop.shop_id)


# ---- all shops -------------------------------------------------------------------------------
def catalogue_web(**overrides) -> SafeWeb:
    """The SafeWeb a catalogue refresh uses: one request every 2 s per shop, caps sized for catalogue work."""
    options = dict(min_interval_s=PAGE_INTERVAL_S, per_host_cap=120_000, run_cap=2_000_000,
                   max_bytes=40 * 1024 * 1024)
    options.update(overrides)
    return SafeWeb(**options)


def refresh_all(web: SafeWeb, shops: list, *, cache_dir: Path, mode: str = 'daily', max_pages: int | None = None,
                now=lambda: datetime.now(timezone.utc), sleep=time.sleep,
                emit: Callable[[dict], None] | None = None, retry_until: float | None = None,
                clock: Callable[[], float] = time.monotonic, shopify_listing: bool = False,
                first_read: bool = False, deadline: float | None = None) -> list[dict]:
    """Refresh the shops in parallel (one thread per shop; pacing is per host). One report per shop.

    A shop that failed because the shared ledger could not be reached (a dropped connection, not a refusal) is
    tried once more after every other shop has finished, when the ledger is quiet (#538); its report says
    ``retried`` and keeps the first reason in ``first_try``. Its requests still count in its own allowance.
    With ``retry_until`` (on ``clock``), the retry reads only as many pages as fit before then, and a shop is
    not retried with less than ``RETRY_MIN_S`` left (``retry_skipped`` in its report)."""
    reports, lock = [], threading.Lock()
    allow = getattr(getattr(web, 'booker', None), 'allow', None)

    def one(shop, pages=max_pages):
        try:
            return ShopRefresh(web, shop, cache_dir=cache_dir, mode=mode, now=now, sleep=sleep,
                               max_pages=pages, allow=allow, shopify_listing=shopify_listing,
                               first_read=first_read, deadline=deadline, clock=clock).run()
        except Exception as exc:  # noqa: BLE001 - one shop never sinks the refresh
            return dict(shop_id=shop.shop_id, status='failed', rows=0, priced=0, seconds=0.0,
                        reason=f'{type(exc).__name__} in the refresh')

    def done(report):
        with lock:
            reports.append(report)
            if emit:
                emit(report)

    def run(batch, first: dict | None = None, pages=max_pages) -> list[dict]:
        held = []
        with ThreadPoolExecutor(max_workers=max(1, len(batch))) as pool:
            for fut in as_completed([pool.submit(one, s, pages) for s in batch]):
                report = fut.result()
                if first is None and report.get('ledger_drop'):
                    held.append(report)   # reported after its one retry
                    continue
                if first is not None:
                    report.update(retried=True, first_try=str(first[report['shop_id']].get('reason') or '')[:200])
                done(report)
        return held

    held = run(shops)
    if held:
        first = {r['shop_id']: r for r in held}
        pages = max_pages
        if retry_until is not None:
            left = retry_until - clock()
            if left < RETRY_MIN_S:   # no time left: reported as they ended
                for report in held:
                    done(dict(report, retry_skipped='no time left in the run to retry'))
                return reports
            fit = max(1, int(left / (PAGE_INTERVAL_S * 1.15)))
            pages = min(pages, fit) if pages is not None else (fit if mode == 'catch-up' else min(DAILY_MAX_PAGES, fit))
        run([s for s in shops if s.shop_id in first], first, pages)
    return reports
