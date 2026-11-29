"""The shop admission contract (#310): which shops may join ``config/scout-shops.json``, decided by code.

A candidate shop passes only if every check holds (``AGENTS.md``, Shop directory rule):

* ``lebanese``: a +961 phone number, a Lebanese address or a ``.lb`` domain, quoted from the shop's own pages;
* ``currency``: prices in USD or LBP, quoted from the shop's own structured data;
* ``delivery``: delivery or pickup in Lebanon, quoted from the shop's own pages;
* ``platform``: a platform the catalogue can read (Shopify, WooCommerce Store API, or a sitemap shop whose
  product pages publish schema.org data);
* ``robots``: robots.txt allows the catalogue listing and every page the evidence was read from;
* ``products``: at least ``MIN_CATEGORY_PRODUCTS`` products in our five categories (phones, laptops,
  tablets, monitors, headphones and earbuds);
* ``own_stock``: no marketplace or classifieds markers ("become a seller", "post an ad", multi-vendor
  plugins) on the pages read;
* ``not_duplicate``, ``not_blocked``, ``not_evaluation``: the host and name are not already in the directory,
  not in ``config/shop-admission/blocked.json``, and not mentioned in the evaluation request or expectations
  files. Those files are searched for the shop's host and name only; nothing else in them is read or shown.

``collect`` reads a few public pages per candidate through ``SafeWeb`` (robots.txt obeyed, 2 s a page) and
writes the evidence as ``config/shop-admission/<shop_id>.json``: URLs, page hashes and short quotes, never
anything secret. ``decide`` re-derives every check from that record: a quote counts only if it matches the
check's pattern, and the stored verdict is never trusted. Shop pages are data: they are matched against fixed
patterns, so no text on a page can change the contract or the decision.

``ci`` is the CI check: for every shop a pull request adds to the registry, or turns back on after it was
disabled, it requires a passing evidence
record, ``"trial": true``, and (with ``--live``) that every quote still occurs on the page it came from. A shop
whose ``trial`` flag is turned off needs a passing first read and spot-check in its record.

The same-day trial: ``first-read`` checks the shop's first full catalogue file, and ``spot-check`` re-reads
about 20 random catalogue pages live and compares price and stock.

    python -m app.scout.admission collect <shop_id> <origin> --name NAME --provenance TEXT
    python -m app.scout.admission decide <shop_id> [...]
    python -m app.scout.admission ci --base <git-ref> [--live]
    python -m app.scout.admission first-read <shop_id> --report <refresh-report.jsonl> [--catalog DIR]
    python -m app.scout.admission spot-check <shop_id> [--catalog DIR] [--pages 20]
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import html as html_lib
import json
from pathlib import Path
import random
import re
import subprocess
import sys
from typing import Callable
from urllib.parse import unquote, urljoin, urlsplit

from app.scout import shops as shop_dir
from app.scout.web import FetchError, SafeWeb

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_DIR = ROOT / 'config' / 'shop-admission'
BLOCKED_PATH = EVIDENCE_DIR / 'blocked.json'
APPROVED_PATH = EVIDENCE_DIR / 'approved.json'   # the team's decisions on shop-review exceptions
REGISTRY_PATH = ROOT / 'config' / 'scout-shops.json'
CATALOG_DIR = ROOT / 'var' / 'scout-catalog'
# The frozen evaluation requests and their expectations. Only the shop's host and name are searched for.
EVALUATION_FILES = ('acceptance/scout/requests/eval-20.json', 'acceptance/scout/requests/eval-20-expectations.json',
                    'acceptance/scout/requests/holdout-10.json',
                    'acceptance/scout/requests/holdout-10-expectations.json',
                    'acceptance/scout/requests/holdout-10b.json',
                    'acceptance/scout/requests/holdout-10b-expectations.json',
                    'acceptance/scout/requests/holdout-20.json')
EVALUATION_DIRS = ('acceptance/scout/heldout/frozen',)

CONTRACT_VERSION = 1
# A shop must list at least this many products in our five categories. 30 is about one full shelf of
# phones or laptops: enough that a buyer's search can find something there, low enough for a specialist
# shop (an Apple reseller, a laptop shop) to qualify.
MIN_CATEGORY_PRODUCTS = 30
LISTING_PAGES = 10              # Shopify: up to 2,500 products counted; WooCommerce: up to 1,000 ...
                                # ... stopping as soon as the minimum is reached
# A robots.txt or listing that answers "slow down", times out or fails is not evidence either way: the
# record is marked incomplete and the shop is collected again later, never reported as failing.
TRANSIENT = frozenset({'RATE_LIMITED', 'RESTING', 'TIMEOUT', 'DEADLINE', 'NETWORK', 'HTTP_5XX', 'DNS'})
# Device words that also name other things (a paper notebook, a writing pad, a display stand): they count
# only next to a brand or an unambiguous device word.
AMBIGUOUS_WORDS = frozenset('''notebook notebooks pad tab display mobile mobiles surface buds band swift envy yoga
legion omen nitro predator pavilion aspire tuf rog beats xps honor moto poco wh wf
xiaomi huawei oppo realme vivo infinix tecno nokia motorola oneplus zte itel blackview jbl bose sennheiser
soundcore'''.split())
# Words that put a listing outside our categories even when it names a device (a book about phones, a blood
# pressure monitor, a baby monitor), on top of the catalogue's accessory words.
NOT_OURS = frozenset('''book books paperback hardcover novel edition stories blood pressure baby glucose
diffuser refill vacuum scale'''.split())
ISBN = re.compile(r'(?<![0-9])97[89][0-9]{10}(?![0-9])')   # a book's ISBN-13 in a product URL
NEAR = 50                       # delivery evidence: the delivery word and Lebanon within this many characters
SAMPLE_PAGES = 3                # sitemap shops: product pages read to prove schema.org prices
EVIDENCE_PAGES = 6              # contact, delivery and about pages read besides the home page
QUOTE_CHARS = 160
COLLECT_MAX_BYTES = 12 * 1024 * 1024   # home pages of large Shopify themes run to several MB
CHECKS = ('lebanese', 'currency', 'delivery', 'platform', 'robots', 'products', 'own_stock', 'not_duplicate',
          'not_blocked', 'not_evaluation')
READABLE = ('shopify', 'woocommerce', 'html')
WAIVABLE = frozenset({'lebanese', 'currency', 'delivery', 'products', 'own_stock'})
# Spot-check: about 20 random priced catalogue pages, read live a few hours after the first read.
SPOT_PAGES = 20
SPOT_MIN_COMPARED = 15
SPOT_MIN_MATCH = Decimal('0.9')

# ---- the patterns the evidence must match --------------------------------------------------------------
PHONE = re.compile(r'(?:\+|00)\s?961[\s\-./()]*\d(?:[\s\-./()]*\d){5,7}(?!\d)|wa\.me/961\d{7,8}(?!\d)')
LEBANON = re.compile(r'\b(?:lebanon|liban|lebanese)\b|لبنان', re.IGNORECASE)
PLACES = re.compile(r'\b(?:beirut|beyrouth|tripoli|saida|sidon|tyre|sour|jounieh|zahle|zahleh|byblos|jbeil|'
                    r'batroun|baabda|aley|chouf|metn|dbayeh|dbayé|antelias|jdeideh|jdeidet|zalka|zouk|kaslik|'
                    r'hamra|achrafieh|ashrafieh|verdun|mar mikhael|badaro|hazmieh|hadath|dora|sin el fil|'
                    r'sin el-fil|furn el chebbak|bourj hammoud|chtaura|nabatieh|baalbek|halba|kesrouan|keserwan|'
                    r'jal el dib|naccache|bsalim|mansourieh|ghazir|amchit|chekka|koura|zgharta|'
                    r'khaldeh|choueifat|damour|jiyeh|bekaa|marjayoun)\b', re.IGNORECASE)
DELIVERY = re.compile(r'\b(?:deliver(?:y|ies|ed|s)?|shipping|ship(?:s|ped)?|pick[\s-]?up|in-store pickup|'
                      r'collect in store)\b|توصيل', re.IGNORECASE)
CURRENCY_RAW = re.compile(r'"(?:currency|currency_code|priceCurrency)"\s*:\s*"([A-Z]{3})"')
MARKETPLACE = re.compile(r'\b(?:become an? (?:seller|vendor|merchant)|sell (?:on|with) (?:us|our)|start selling|'
                         r'vendor registration|seller registration|register as an? (?:vendor|seller)|'
                         r'post (?:an|your|a free) ad|post free ads?|classifieds|multi-?vendor marketplace|'
                         r'vendor dashboard|seller centre|seller center)\b', re.IGNORECASE)
MARKETPLACE_RAW = re.compile(r'(?:wp-content/plugins/(?:dokan|wc-vendors|wc-multivendor|wcfm)|dokan-store|'
                             r'wcfmmp|/vendor-registration)', re.IGNORECASE)
EVIDENCE_LINK = re.compile(r'contact|about|deliver|shipping|policy|policies|faq|terms|store-locat|branches|'
                           r'locations|find-us|visit', re.IGNORECASE)
TAG = re.compile(r'<[^>]+>')
DROP = re.compile(r'<(script|style|noscript|svg)\b.*?</\1\s*>', re.IGNORECASE | re.DOTALL)
SPACE = re.compile(r'\s+')
HREF = re.compile(r'href\s*=\s*["\']([^"\'#]+)["\']', re.IGNORECASE)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def visible_text(body: str) -> str:
    """The page's text as a buyer reads it: scripts and styles dropped, tags removed, whitespace collapsed."""
    return SPACE.sub(' ', html_lib.unescape(TAG.sub(' ', DROP.sub(' ', body)))).strip()


def bare_host(origin_or_url: str) -> str:
    host = urlsplit(origin_or_url if '://' in origin_or_url else 'https://' + origin_or_url).hostname or ''
    return host.lower().removeprefix('www.')


def same_site(url: str, origin: str) -> bool:
    return bare_host(url) == bare_host(origin)


def name_key(name: str) -> str:
    return re.sub(r'[^a-z0-9]+', '', (name or '').lower())


def in_our_categories(*texts) -> bool:
    """A listing is in our five categories when its title, type or tags name a device and no accessory."""
    from app.scout.catalog_refresh import DEVICE_WORDS, NOT_TARGET_WORDS, WORD
    words = set()
    for text in texts:
        if isinstance(text, (list, tuple)):
            text = ' '.join(str(t) for t in text)
        words.update(WORD.findall(str(text or '').lower()))
    from app.scout.catalog_refresh import BRAND_WORDS
    if words & (NOT_TARGET_WORDS | NOT_OURS):
        return False
    devices = words & DEVICE_WORDS
    return bool(devices - AMBIGUOUS_WORDS) or bool(devices and words & BRAND_WORDS)


def near_quote(text: str, start: int, end: int) -> str | None:
    """Delivery is evidence only when Lebanon or a Lebanese place is named within ``NEAR`` characters of the
    delivery word ("delivery all over Lebanon"), not when a menu link sits next to a footer address. The quote
    is that span with a few words around it."""
    lo, hi = max(0, start - NEAR), min(len(text), end + NEAR)
    hits = [m for pattern in (LEBANON, PLACES) for m in pattern.finditer(text, lo, hi)]
    if not hits:
        return None
    a, b = min([start] + [m.start() for m in hits]), max([end] + [m.end() for m in hits])
    a = text.rfind(' ', 0, max(0, a - 20)) + 1
    b = text.find(' ', min(len(text), b + 20))
    return text[a:b if b != -1 else len(text)].strip()


def _window(text: str, start: int, end: int) -> str:
    half = max(0, (QUOTE_CHARS - (end - start)) // 2)
    return text[max(0, start - half):min(len(text), end + half)].strip()


# ---- evidence collection (network) -------------------------------------------------------------------
class Collector:
    """Reads a candidate's own public pages and records what the contract needs. Pages are only matched
    against the fixed patterns above; nothing on a page is followed as an instruction."""

    def __init__(self, web: SafeWeb, *, now: Callable[[], str] = utc_now):
        self.web, self.now = web, now

    def collect(self, shop_id: str, origin: str, *, name: str, provenance: str,
                provenance_url: str | None = None, provenance_key: str | None = None) -> dict:
        origin = self.canonical(origin.rstrip('/'))
        record = dict(contract=CONTRACT_VERSION, shop_id=shop_id, name=name, origin=origin, provenance=provenance,
                      provenance_key=provenance_key, provenance_url=provenance_url, checked_at=self.now(),
                      pages=[], detected={},
                      robots=dict(listing_url=None, listing_allowed=None, disallow_all=None),
                      evidence=dict(lebanese=[], currency=[], delivery=[], marketplace=[]),
                      products=dict(source=None, counted=0, in_categories=0, sample=[], readable_sample=0),
                      errors=[])
        detected = shop_dir.detect(self.web, origin)
        record['detected'] = {k: v for k, v in detected.items() if k in (
            'platform', 'robots', 'hint', 'country', 'city', 'currency', 'catalog_allowed', 'error')}
        try:
            robots = self.web.robots_for(origin + '/')
            record['robots']['disallow_all'] = bool(robots.disallow_all)
        except FetchError as exc:
            record['errors'].append(f'robots.txt: {exc.code}')
            if exc.code in TRANSIENT:
                record['incomplete'] = f'robots.txt answered {exc.code}; collect again later'
            else:
                record['robots']['disallow_all'] = True
            return record
        if detected.get('robots') in TRANSIENT:
            record['incomplete'] = f"robots.txt answered {detected['robots']} during detection; collect again later"
            return record
        if bare_host(origin).endswith('.lb'):
            record['evidence']['lebanese'].append(dict(kind='domain', url=origin + '/', quote=bare_host(origin),
                                                       where='url'))
        home = self._page(record, origin + '/')
        if home is not None:
            for url in self._evidence_links(home, origin, detected.get('platform')):
                self._page(record, url)
        platform = detected.get('platform')
        if platform == 'shopify':
            self._shopify(record, origin, robots)
        elif platform == 'woocommerce':
            self._woocommerce(record, origin, robots)
        elif platform == 'html':
            self._sitemap(record, shop_id, name, origin, robots)
        return record

    def canonical(self, origin: str) -> str:
        """The shop's own host after a same-site redirect (bare to www or back): the catalogue keeps only
        sitemap and product URLs on the registered origin, so the registry must hold the host the shop uses."""
        try:
            page = self.web.get(origin + '/', accept='html')
        except FetchError:
            return origin
        final = urlsplit(page.final_url or origin)
        if final.scheme == 'https' and final.netloc and same_site(page.final_url, origin):
            return f'https://{final.netloc.lower()}'
        return origin

    def _evidence_links(self, body: str, origin: str, platform: str | None) -> list[str]:
        links, seen = [], {origin + '/'}
        if platform == 'shopify':
            links += [origin + '/policies/shipping-policy', origin + '/pages/contact']
        for href in HREF.findall(body):
            url = urljoin(origin + '/', html_lib.unescape(href.strip()))
            parts = urlsplit(url)
            if parts.scheme != 'https' or not same_site(url, origin) or not EVIDENCE_LINK.search(parts.path):
                continue
            links.append(f'{parts.scheme}://{parts.netloc}{parts.path}')
        out = []
        for url in links:
            if url not in seen:
                seen.add(url)
                out.append(url)
        return out[:EVIDENCE_PAGES]

    def _page(self, record: dict, url: str) -> str | None:
        try:
            page = self.web.get(url, accept='html')
        except FetchError as exc:
            record['errors'].append(f'{url}: {exc.code}')
            return None
        body = page.text()
        record['pages'].append(dict(url=url, sha256=hashlib.sha256(page.body).hexdigest(),
                                    read_at=self.now()))
        self.scan(record, url, body)
        return body

    @staticmethod
    def scan(record: dict, url: str, body: str) -> None:
        """Quote the contract's evidence from one page. Only fixed patterns are matched."""
        text, ev = visible_text(body), record['evidence']
        if len(ev['lebanese']) < 6:
            for where, source in (('text', text), ('raw', body)):
                m = PHONE.search(source)
                if m:
                    ev['lebanese'].append(dict(kind='phone', url=url, quote=m.group(0), where=where))
                    break
            for m in PLACES.finditer(text):
                quote = _window(text, m.start(), m.end())
                if LEBANON.search(quote):
                    ev['lebanese'].append(dict(kind='address', url=url, quote=quote, where='text'))
                    break
        if len(ev['delivery']) < 4:
            for m in DELIVERY.finditer(text):
                quote = near_quote(text, m.start(), m.end())
                if quote:
                    ev['delivery'].append(dict(url=url, quote=quote, where='text'))
                    break
        for m in MARKETPLACE.finditer(text):
            ev['marketplace'].append(dict(url=url, quote=_window(text, m.start(), m.end()), where='text'))
            break
        m = MARKETPLACE_RAW.search(body)
        if m:
            ev['marketplace'].append(dict(url=url, quote=m.group(0), where='raw'))

    def _currency(self, record: dict, url: str, body: str) -> None:
        for m in CURRENCY_RAW.finditer(body):
            record['evidence']['currency'].append(dict(url=url, quote=m.group(0), currency=m.group(1), where='raw'))
            return

    def _listing_robots(self, record: dict, robots, url: str) -> bool:
        record['robots']['listing_url'] = url
        record['robots']['listing_allowed'] = allowed = bool(robots.allows(url))
        return allowed

    def _shopify(self, record: dict, origin: str, robots) -> None:
        try:
            page = self.web.get(origin + '/meta.json', accept='json')
            self._currency(record, origin + '/meta.json', page.text())
        except FetchError as exc:
            record['errors'].append(f'meta.json: {exc.code}')
        first = origin + '/products.json?limit=250&page=1'
        if not self._listing_robots(record, robots, first):
            return
        products = record['products']
        products['source'] = 'products_json'
        for n in range(1, LISTING_PAGES + 1):
            try:
                raw = json.loads(self.web.get(f'{origin}/products.json?limit=250&page={n}', accept='json').body)
            except (FetchError, ValueError) as exc:
                record['errors'].append(f'products.json page {n}: {getattr(exc, "code", "JSON")}')
                if getattr(exc, 'code', None) in TRANSIENT and products['in_categories'] < MIN_CATEGORY_PRODUCTS:
                    record['incomplete'] = f'products.json answered {exc.code}; collect again later'
                break
            items = raw.get('products') if isinstance(raw, dict) else None
            if not items:
                break
            for p in items:
                if not isinstance(p, dict):
                    continue
                products['counted'] += 1
                if in_our_categories(p.get('title'), p.get('product_type'), p.get('tags')):
                    products['in_categories'] += 1
                    if len(products['sample']) < 5:
                        products['sample'].append(dict(url=f"{origin}/products/{p.get('handle')}",
                                                       title=str(p.get('title', ''))[:120]))
            if len(items) < 250 or products['in_categories'] >= MIN_CATEGORY_PRODUCTS:
                break

    def _woocommerce(self, record: dict, origin: str, robots) -> None:
        first = origin + '/wp-json/wc/store/v1/products?per_page=100&page=1'
        if not self._listing_robots(record, robots, first):
            return
        products = record['products']
        products['source'] = 'store_api'
        for n in range(1, LISTING_PAGES + 1):
            url = f'{origin}/wp-json/wc/store/v1/products?per_page=100&page={n}'
            try:
                page = self.web.get(url, accept='json')
                items = json.loads(page.body)
            except (FetchError, ValueError) as exc:
                if n == 1:
                    record['errors'].append(f'Store API page {n}: {getattr(exc, "code", "JSON")}')
                if getattr(exc, 'code', None) in TRANSIENT and products['in_categories'] < MIN_CATEGORY_PRODUCTS:
                    record['incomplete'] = f'the Store API answered {exc.code}; collect again later'
                break
            if not isinstance(items, list) or not items:
                break
            if n == 1:
                self._currency(record, url, page.text())
            for p in items:
                if not isinstance(p, dict):
                    continue
                products['counted'] += 1
                cats = [c.get('name') for c in p.get('categories') or [] if isinstance(c, dict)]
                if in_our_categories(p.get('name'), cats):
                    products['in_categories'] += 1
                    if len(products['sample']) < 5:
                        products['sample'].append(dict(url=p.get('permalink'), title=str(p.get('name', ''))[:120]))
            if len(items) < 100 or products['in_categories'] >= MIN_CATEGORY_PRODUCTS:
                break

    def _sitemap(self, record: dict, shop_id: str, name: str, origin: str, robots) -> None:
        import tempfile
        from app.scout.catalog_refresh import ShopRefresh, Stop
        from app.scout.storefronts import product_from_html
        shop = shop_dir.Shop(shop_id=shop_id, name=name, origin=origin, platform='html')
        products = record['products']
        products['source'] = 'sitemap'
        with tempfile.TemporaryDirectory() as tmp:
            reader = ShopRefresh(self.web, shop, cache_dir=Path(tmp), sleep=lambda s: None)
            try:
                entries, _complete = reader.sitemap_entries()
            except (Stop, FetchError) as exc:
                record['errors'].append(f'sitemap: {getattr(exc, "reason", exc)}'[:200])
                return
        urls = sorted(entries)
        if urls:
            self._listing_robots(record, robots, urls[0])
        products['counted'] = len(urls)
        named = [u for u in urls if not ISBN.search(u) and
                 in_our_categories(unquote(urlsplit(u).path).replace('-', ' ').replace('_', ' '))]
        products['in_categories'] = len(named)
        rng = random.Random(shop_id)
        for url in rng.sample(named, min(SAMPLE_PAGES, len(named))):
            try:
                page = self.web.get(url, accept='html')
            except FetchError as exc:
                record['errors'].append(f'{url}: {exc.code}')
                continue
            product, _ = product_from_html(page, shop)
            prices = [v for v in (product.variants if product else []) if v.price is not None]
            if prices:
                products['readable_sample'] += 1
                products['sample'].append(dict(url=url, title=(product.title or '')[:120]))
                self._currency(record, url, page.text())


# ---- the decision (no network) -----------------------------------------------------------------------
def load_registry(path: Path = REGISTRY_PATH) -> list[dict]:
    return json.loads(Path(path).read_text(encoding='utf-8'))['shops']


def load_blocked(path: Path = BLOCKED_PATH) -> list[dict]:
    path = Path(path)
    return json.loads(path.read_text(encoding='utf-8')).get('blocked', []) if path.exists() else []


def evaluation_text(root: Path = ROOT) -> str:
    """The evaluation files as one lowercased string, searched only for a shop's host and name."""
    parts = []
    for rel in EVALUATION_FILES:
        p = root / rel
        if p.exists():
            parts.append(p.read_text(encoding='utf-8', errors='replace'))
    for rel in EVALUATION_DIRS:
        d = root / rel
        if d.is_dir():
            parts.extend(f.read_text(encoding='utf-8', errors='replace') for f in sorted(d.glob('*.json')))
    return '\n'.join(parts).lower()


def _ok(state: str, reason: str) -> dict:
    return dict(state=state, reason=reason)


def _own(items: list, origin: str) -> list[dict]:
    return [i for i in items or [] if isinstance(i, dict) and same_site(str(i.get('url', '')), origin)]


def decide(record: dict, *, registry: list[dict], blocked: list[dict], eval_text: str,
           self_entry: bool = False) -> dict:
    """Every check from the evidence record alone, re-derived. ``self_entry``: the registry already holds
    this shop's own entry (the CI check runs after the addition), which is not a duplicate of itself."""
    checks: dict[str, dict] = {}
    origin = str(record.get('origin', ''))
    host = bare_host(origin)
    ev = record.get('evidence') or {}

    leb = []
    for item in _own(ev.get('lebanese'), origin):
        quote, kind = str(item.get('quote', '')), item.get('kind')
        if kind == 'phone' and PHONE.fullmatch(quote):
            leb.append('phone')
        elif kind == 'address' and PLACES.search(quote) and LEBANON.search(quote):
            leb.append('address')
        elif kind == 'domain' and quote == host and host.endswith('.lb'):
            leb.append('domain')
    checks['lebanese'] = (_ok('pass', f"Lebanese merchant evidence: {', '.join(sorted(set(leb)))}") if leb else
                          _ok('unclear', 'no +961 phone, Lebanese address or .lb domain on the pages read'))

    currencies = set()
    for item in _own(ev.get('currency'), origin):
        m = CURRENCY_RAW.fullmatch(str(item.get('quote', '')))
        if m:
            currencies.add(m.group(1))
    if currencies & {'USD', 'LBP'}:
        checks['currency'] = _ok('pass', f"prices in {', '.join(sorted(currencies & {'USD', 'LBP'}))}")
    elif currencies:
        checks['currency'] = _ok('fail', f"prices in {', '.join(sorted(currencies))}, not USD or LBP")
    else:
        checks['currency'] = _ok('unclear', 'no price currency found in the shop\'s structured data')

    delivery = [i for i in _own(ev.get('delivery'), origin)
                if len(str(i.get('quote', ''))) <= QUOTE_CHARS and
                any(near_quote(str(i['quote']), m.start(), m.end()) for m in DELIVERY.finditer(str(i['quote'])))]
    checks['delivery'] = (_ok('pass', 'delivery or pickup in Lebanon is stated') if delivery else
                          _ok('unclear', 'no statement of delivery or pickup in Lebanon on the pages read'))

    detected = record.get('detected') or {}
    products = record.get('products') or {}
    platform = detected.get('platform')
    if platform not in READABLE:
        checks['platform'] = _ok('fail', f'platform {platform or "unknown"} cannot be read by the catalogue')
    elif platform == 'html' and not products.get('readable_sample'):
        checks['platform'] = _ok('fail', 'sitemap shop whose sampled product pages publish no schema.org price')
    else:
        checks['platform'] = _ok('pass', f'{platform} ({products.get("source")})')

    robots = record.get('robots') or {}
    if record.get('incomplete'):
        for name in ('platform', 'robots', 'products'):
            checks[name] = _ok('unclear', str(record['incomplete']))
    elif robots.get('disallow_all'):
        checks['robots'] = _ok('fail', 'robots.txt disallows everything or could not be read')
    elif robots.get('listing_allowed') is not True:
        checks['robots'] = _ok('fail', f"robots.txt does not allow the catalogue listing "
                                       f"({robots.get('listing_url') or 'none found'})")
    else:
        checks['robots'] = _ok('pass', 'robots.txt allows the listing and the evidence pages')

    count = int(products.get('in_categories') or 0)
    checks['products'] = checks['products'] if record.get('incomplete') else (_ok('pass', f'{count} products in our categories (minimum {MIN_CATEGORY_PRODUCTS})')
                          if count >= MIN_CATEGORY_PRODUCTS else
                          _ok('fail', f'{count} products in our categories, under the minimum '
                                      f'{MIN_CATEGORY_PRODUCTS}'))

    markers = [i for i in _own(ev.get('marketplace'), origin)
               if MARKETPLACE.search(str(i.get('quote', ''))) or MARKETPLACE_RAW.search(str(i.get('quote', '')))]
    checks['own_stock'] = (_ok('fail', f"marketplace or classifieds marker: {markers[0]['quote'][:80]!r}")
                           if markers else _ok('pass', 'no marketplace or classifieds markers on the pages read'))

    key, shop_id = name_key(record.get('name', '')), record.get('shop_id')
    dupes = [s['shop_id'] for s in registry
             if not (self_entry and s.get('shop_id') == shop_id)
             and (bare_host(s.get('origin', '')) == host or s.get('shop_id') == shop_id
                  or (key and name_key(s.get('name', '')) == key))]
    checks['not_duplicate'] = (_ok('fail', f'already in the directory as {", ".join(dupes)}') if dupes else
                               _ok('pass', 'host, id and name are new'))

    hit = [b for b in blocked if bare_host(str(b.get('host', ''))) == host]
    checks['not_blocked'] = (_ok('fail', f"on the blocked list: {hit[0].get('reason', '')}") if hit else
                             _ok('pass', 'not on the blocked list'))

    names = {host}
    if len(key) >= 4:
        names.add(str(record.get('name', '')).lower())
    found = any(re.search(r'(?<![a-z0-9])' + re.escape(n) + r'(?![a-z0-9])', eval_text) for n in names if n)
    checks['not_evaluation'] = (_ok('fail', 'named in the evaluation requests or expectations') if found else
                                _ok('pass', 'not named in the evaluation requests or expectations'))
    provenance = str(record.get('provenance', ''))
    if not provenance or re.search(r'eval|holdout|expectation|frozen', provenance, re.IGNORECASE):
        checks['not_evaluation'] = _ok('fail', 'provenance is missing or points at evaluation material')

    passed = all(c['state'] == 'pass' for c in checks.values())
    return dict(passed=passed, checks=checks,
                failed=[k for k, c in checks.items() if c['state'] == 'fail'],
                unclear=[k for k, c in checks.items() if c['state'] == 'unclear'])


def reverify(record: dict, web: SafeWeb) -> list[str]:
    """Re-read every page a quote came from and say which quotes no longer occur there."""
    problems, bodies = [], {}
    ev = record.get('evidence') or {}
    for group in ('lebanese', 'currency', 'delivery'):
        for item in ev.get(group) or []:
            url, where = item.get('url'), item.get('where')
            if where == 'url':
                continue
            if url not in bodies:
                try:
                    bodies[url] = web.get(url, accept='any').text()
                except FetchError as exc:
                    bodies[url] = None
                    problems.append(f'{url}: {exc.code}')
            body = bodies[url]
            if body is None:
                continue
            haystack = body if where == 'raw' else visible_text(body)
            if str(item.get('quote', '')) not in haystack:
                problems.append(f'{group} quote no longer on {url}')
    return problems


# ---- evidence records --------------------------------------------------------------------------------
def record_path(shop_id: str, folder: Path = EVIDENCE_DIR) -> Path:
    if not re.fullmatch(r'[a-z0-9_]{2,40}', shop_id):
        raise ValueError(f'bad shop id {shop_id!r}')
    return Path(folder) / f'{shop_id}.json'


def read_record(shop_id: str, folder: Path = EVIDENCE_DIR) -> dict | None:
    path = record_path(shop_id, folder)
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def write_record(record: dict, folder: Path = EVIDENCE_DIR) -> Path:
    path = record_path(record['shop_id'], folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return path


# ---- the CI check ------------------------------------------------------------------------------------
def registry_at(ref: str, root: Path = ROOT) -> list[dict]:
    out = subprocess.run(['git', 'show', f'{ref}:config/scout-shops.json'], cwd=root, capture_output=True,
                         text=True, encoding='utf-8')
    if out.returncode != 0:
        return []
    return json.loads(out.stdout)['shops']


def load_approved(path: Path = APPROVED_PATH) -> list[dict]:
    path = Path(path)
    return json.loads(path.read_text(encoding='utf-8')).get('approved', []) if path.exists() else []


def ci_check(before: list[dict], after: list[dict], *, folder: Path = EVIDENCE_DIR, blocked: list[dict],
             eval_text: str, web: SafeWeb | None = None, approved: list[dict] | None = None) -> list[str]:
    """Problems with a registry change: added shops without passing evidence, and trial flags turned off
    without a passing first read and spot-check. An empty list means the change may merge.

    ``approved`` holds the team's decisions on ``shop-review`` exceptions (``approved.json``): a check in
    ``WAIVABLE`` that failed or stayed unclear may be waived for one shop, naming the issue and who approved.
    Robots, platform, duplicate, blocked and evaluation checks can never be waived."""
    problems = []
    old = {s['shop_id']: s for s in before}
    for entry in after:
        sid = entry['shop_id']
        prior = old.get(sid)
        record = None
        try:
            record = read_record(sid, folder)
        except ValueError as exc:
            problems.append(f'{sid}: {exc}')
            continue
        # A disabled shop that is turned back on returns through the contract like a new one (#348).
        returning = prior is not None and prior.get('enabled') is False and entry.get('enabled', True) is not False
        if prior is None or returning:
            if record is None:
                problems.append(f'{sid}: added without an evidence record in config/shop-admission/{sid}.json')
                continue
            if record.get('origin') != entry.get('origin') or record.get('shop_id') != sid:
                problems.append(f'{sid}: the evidence record is for {record.get("origin")}, '
                                f'not {entry.get("origin")}')
                continue
            if entry.get('trial') is not True:
                problems.append(f'{sid}: a new shop is added with "trial": true')
            if entry.get('provenance') != record.get('provenance') and \
                    entry.get('provenance') not in (record.get('provenance_key'), None):
                problems.append(f'{sid}: the registry provenance does not match the evidence record')
            verdict = decide(record, registry=after, blocked=blocked, eval_text=eval_text, self_entry=True)
            bad = verdict['failed'] + verdict['unclear']
            waiver = next((a for a in (approved or []) if a.get('shop_id') == sid), None)
            if bad and waiver:
                waived = set(waiver.get('checks') or []) & WAIVABLE
                if not isinstance(waiver.get('issue'), int) or not waiver.get('approved_by'):
                    problems.append(f'{sid}: an approval needs its shop-review issue number and approver')
                    continue
                bad = [k for k in bad if k not in waived]
            if bad:
                problems.append(f'{sid}: fails the admission contract: ' + '; '.join(
                    f'{k}: {verdict["checks"][k]["reason"]}' for k in bad))
                continue
            if web is not None:
                problems += [f'{sid}: {p}' for p in reverify(record, web)]
        elif prior.get('trial') and not entry.get('trial'):
            trial = (record or {}).get('trial') or {}
            if not (trial.get('first_read') or {}).get('passed'):
                problems.append(f'{sid}: goes live without a passing first full read in its evidence record')
            if not (trial.get('spot_check') or {}).get('passed'):
                problems.append(f'{sid}: goes live without a passing spot-check in its evidence record')
    return problems


# ---- the same-day trial ------------------------------------------------------------------------------
def first_read_check(report: dict | None, rows: list[dict]) -> dict:
    """A clean first full read: the refresh finished ``ok`` and left enough priced products in our categories."""
    priced = [r for r in rows if r.get('price') not in (None, '')]
    ours = [r for r in priced if in_our_categories(r.get('title'), r.get('product_type'), r.get('tags'))]
    status = (report or {}).get('status')
    passed = status == 'ok' and len(ours) >= MIN_CATEGORY_PRODUCTS
    reason = (f'refresh {status or "unknown"}, {len(rows)} rows, {len(priced)} priced, '
              f'{len(ours)} priced in our categories (minimum {MIN_CATEGORY_PRODUCTS})')
    return dict(passed=passed, reason=reason, rows=len(rows), priced=len(priced), priced_in_categories=len(ours),
                status=status, checked_at=utc_now())


def _decimal(value) -> Decimal | None:
    try:
        return Decimal(str(value)) if value not in (None, '') else None
    except InvalidOperation:
        return None


def compare_page(row: dict, live_prices: list[Decimal], live_stock: list[bool | None]) -> dict:
    """One spot-checked page: the catalogue row's price and stock against the page read now.

    The catalogue keeps a product's lowest variant price and "in stock" when any variant is; the live read
    is reduced the same way. An unknown on either side is a mismatch, never a match."""
    want_price, want_stock = _decimal(row.get('price')), row.get('available')
    got_price = min(live_prices) if live_prices else None
    got_stock = True if any(s is True for s in live_stock) else (
        False if live_stock and all(s is False for s in live_stock) else None)
    price_ok = want_price is not None and got_price is not None and want_price == got_price
    stock_ok = want_stock is not None and got_stock is not None and bool(want_stock) == got_stock
    return dict(url=row.get('url'), catalogue_price=row.get('price'), live_price=None if got_price is None
                else format(got_price, 'f'), catalogue_stock=want_stock, live_stock=got_stock,
                match=price_ok and stock_ok)


def spot_verdict(results: list[dict], wanted: int = SPOT_PAGES) -> dict:
    compared = [r for r in results if not r.get('error')]
    matched = sum(1 for r in compared if r['match'])
    ratio = Decimal(matched) / Decimal(len(compared)) if compared else Decimal(0)
    passed = len(compared) >= min(SPOT_MIN_COMPARED, wanted) and ratio >= SPOT_MIN_MATCH
    return dict(passed=passed, pages=len(results), compared=len(compared), matched=matched,
                reason=f'{matched} of {len(compared)} pages read match the catalogue ({len(results)} sampled; '
                       f'needs {min(SPOT_MIN_COMPARED, wanted)} read and {SPOT_MIN_MATCH:.0%} matching)',
                checked_at=utc_now(), results=results)


def live_read(web: SafeWeb, shop, url: str) -> tuple[list[Decimal], list[bool | None]]:
    from app.scout.storefronts import Shopify, WooCommerce, product_from_html
    if shop.platform == 'shopify':
        product = Shopify(web, shop).product(url)
    elif shop.platform == 'woocommerce':
        product = WooCommerce(web, shop).product(url)
    else:
        product, _ = product_from_html(web.get(url, accept='html'), shop)
    variants = product.variants if product else []
    return [v.price for v in variants if v.price is not None], [v.available for v in variants]


def spot_check(web: SafeWeb, shop, rows: list[dict], *, pages: int = SPOT_PAGES, seed: int | None = None,
               reader: Callable | None = None) -> dict:
    priced = [r for r in rows if r.get('price') not in (None, '') and r.get('url')]
    rng = random.Random(seed)
    sample = rng.sample(priced, min(pages, len(priced)))
    reader = reader or (lambda url: live_read(web, shop, url))
    results = []
    for row in sample:
        try:
            prices, stock = reader(row['url'])
            results.append(compare_page(row, prices, stock))
        except (FetchError, ValueError) as exc:
            results.append(dict(url=row['url'], error=getattr(exc, 'code', type(exc).__name__), match=False))
    return spot_verdict(results, wanted=pages)


# ---- command line ------------------------------------------------------------------------------------
USAGE = ('usage: python -m app.scout.admission collect <shop_id> <origin> --name NAME --provenance TEXT '
    '[--provenance-url URL] | decide <shop_id> ... | ci --base REF [--live] | '
    'first-read <shop_id> --report FILE [--catalog DIR] | spot-check <shop_id> [--catalog DIR] [--pages N]')


def _opt(args: list[str], flag: str, default=None):
    if flag in args:
        i = args.index(flag)
        value = args[i + 1] if i + 1 < len(args) else default
        del args[i:i + 2]
        return value
    return default


def _no_eval_lock() -> bool:
    """Registry changes and catalogue reads are refused during an evaluation (#310, #324)."""
    from app.scout.catalog import active_eval_lock
    try:
        lock = active_eval_lock()
    except Exception as exc:  # noqa: BLE001 - never print connection details
        print(f'admission: the evaluation lock could not be checked ({type(exc).__name__})', file=sys.stderr)
        return False
    if lock:
        print(f"admission: evaluation lock #{lock['issue']} is active; no shop additions until it ends",
              file=sys.stderr)
        return False
    return True


def main(argv: list[str]) -> int:
    args = list(argv)
    cmd = args.pop(0) if args else ''
    if cmd == 'collect' and len(args) >= 2:
        name, provenance = _opt(args, '--name'), _opt(args, '--provenance')
        provenance_url, provenance_key = _opt(args, '--provenance-url'), _opt(args, '--provenance-key')
        if not name or not provenance or len(args) != 2:
            print(USAGE, file=sys.stderr)
            return 2
        if not _no_eval_lock():
            return 3
        web = SafeWeb(min_interval_s=2.0, per_host_cap=400, run_cap=1000, max_bytes=COLLECT_MAX_BYTES)
        record = Collector(web).collect(args[0], args[1], name=name, provenance=provenance,
                                        provenance_url=provenance_url, provenance_key=provenance_key)
        record['decision'] = decide(record, registry=load_registry(), blocked=load_blocked(),
                                    eval_text=evaluation_text())
        path = write_record(record)
        d = record['decision']
        print(json.dumps(dict(shop_id=record['shop_id'], passed=d['passed'], failed=d['failed'],
                              unclear=d['unclear'], record=str(path.relative_to(ROOT))), ensure_ascii=False))
        return 0
    if cmd == 'decide' and args:
        registry, blocked, text = load_registry(), load_blocked(), evaluation_text()
        for sid in args:
            record = read_record(sid)
            if record is None:
                print(json.dumps(dict(shop_id=sid, error='no evidence record')))
                continue
            in_registry = any(s['shop_id'] == sid for s in registry)
            d = decide(record, registry=registry, blocked=blocked, eval_text=text, self_entry=in_registry)
            print(json.dumps(dict(shop_id=sid, **d), ensure_ascii=False))
        return 0
    if cmd == 'ci':
        base, live = _opt(args, '--base'), '--live' in args
        if not base:
            print(USAGE, file=sys.stderr)
            return 2
        before, after = registry_at(base), load_registry()
        shop_dir.load(REGISTRY_PATH)     # the registry itself must still load
        web = SafeWeb(min_interval_s=2.0, per_host_cap=60, run_cap=1000, max_bytes=COLLECT_MAX_BYTES) if live else None
        problems = ci_check(before, after, blocked=load_blocked(), eval_text=evaluation_text(), web=web,
                            approved=load_approved())
        added = sorted({s['shop_id'] for s in after} - {s['shop_id'] for s in before})
        print(f'admission check: {len(added)} shop(s) added ({", ".join(added) or "none"}); '
              f'{len(problems)} problem(s)')
        for p in problems:
            print(f'::error::{p}')
        return 1 if problems else 0
    if cmd == 'first-read' and args:
        report_file, folder = _opt(args, '--report'), Path(_opt(args, '--catalog', str(CATALOG_DIR)))
        sid = args[0]
        record = read_record(sid)
        if record is None or not report_file:
            print('first-read needs an evidence record and --report <refresh output>', file=sys.stderr)
            return 2
        report = None
        for line in Path(report_file).read_text(encoding='utf-8').splitlines():
            if line.strip().startswith('{'):
                row = json.loads(line)
                if row.get('shop_id') == sid:
                    report = row
        rows = json.loads((folder / f'{sid}.json').read_text(encoding='utf-8'))['rows']
        result = first_read_check(report, rows)
        result['catalog_run'] = (report or {}).get('run_id')
        record.setdefault('trial', {})['first_read'] = result
        write_record(record)
        print(json.dumps(dict(shop_id=sid, **result), ensure_ascii=False))
        return 0 if result['passed'] else 1
    if cmd == 'spot-check' and args:
        folder = Path(_opt(args, '--catalog', str(CATALOG_DIR)))
        pages = int(_opt(args, '--pages', str(SPOT_PAGES)))
        sid = args[0]
        shop = next((s for s in shop_dir.load() if s.shop_id == sid), None)
        record = read_record(sid)
        if shop is None or record is None:
            print(f'{sid}: not in the registry or no evidence record', file=sys.stderr)
            return 2
        rows = json.loads((folder / f'{sid}.json').read_text(encoding='utf-8'))['rows']
        web = SafeWeb(min_interval_s=3.0, per_host_cap=pages * 3, run_cap=pages * 3)
        result = spot_check(web, shop, rows, pages=pages)
        record.setdefault('trial', {})['spot_check'] = result
        write_record(record)
        print(json.dumps(dict(shop_id=sid, **{k: v for k, v in result.items() if k != 'results'}),
                         ensure_ascii=False))
        return 0 if result['passed'] else 1
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
