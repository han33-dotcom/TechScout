"""Read Lebanese storefronts through the public, structured endpoints they already publish.

Most shops in the directory run Shopify or WooCommerce. Both platforms publish product
data for any visitor: Shopify at ``/products/<handle>.js``, ``/products.json`` and
``/meta.json``; WooCommerce through its Store API under ``/wp-json/wc/store/v1``. Some
shops also publish a Google Shopping feed. These answers carry the exact variant, price,
currency and stock that a scraper has to guess from rendered HTML, and they arrive in
well under a second instead of the 50 to 170 seconds measured for managed scraping.

Every read goes through ``SafeWeb`` (robots.txt, pacing, public addresses only). Nothing
here interprets the buyer's request: it only reports what the shop published.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
import os
import re
from urllib.parse import quote_plus, urljoin, urlsplit
import xml.etree.ElementTree as ET

from app.scout import pages
from app.scout.web import FetchError, Page, SafeWeb

MAX_DESCRIPTION = 1500


@dataclass
class Variant:
    variant_id: str
    title: str
    options: dict[str, str] = field(default_factory=dict)
    price: Decimal | None = None
    compare_at: Decimal | None = None
    currency: str | None = None
    available: bool | None = None
    stock_text: str | None = None
    sku: str | None = None
    url: str | None = None
    condition: str | None = None   # as the shop published it for this variant (option, itemCondition)


@dataclass
class Product:
    shop_id: str
    shop_name: str
    platform: str
    product_id: str
    title: str
    url: str
    source: str                    # which endpoint supplied the facts
    endpoint: str                  # the URL actually read
    sha256: str
    observed_at: datetime
    vendor: str | None = None
    product_type: str | None = None
    condition: str | None = None   # as published (feed g:condition, schema itemCondition, option)
    description: str = ''
    variants: list[Variant] = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    def compact(self) -> dict:
        """What the agent sees: published facts only, money as strings."""
        return dict(
            shop=self.shop_name, shop_id=self.shop_id, title=self.title, url=self.url,
            vendor=self.vendor, product_type=self.product_type, condition=self.condition,
            source=self.source, observed_at=self.observed_at.isoformat(timespec='seconds'),
            variants=[dict(variant_id=v.variant_id, title=v.title, options=v.options,
                           price=_s(v.price), compare_at=_s(v.compare_at), currency=v.currency,
                           available=v.available, stock_text=v.stock_text, sku=v.sku, url=v.url,
                           **({'condition': v.condition} if v.condition else {}))
                      for v in self.variants[:40]],
            description=self.description[:MAX_DESCRIPTION], **({'extra': self.extra} if self.extra else {}))


@dataclass
class Hit:
    shop_id: str
    shop_name: str
    title: str
    url: str
    price: Decimal | None
    currency: str | None
    available: bool | None
    via: str
    match: float = 0.0   # how well a local index row matched (title, variant titles and SKUs)

    def compact(self) -> dict:
        return dict(shop=self.shop_name, shop_id=self.shop_id, title=self.title, url=self.url,
                    price=_s(self.price), currency=self.currency, available=self.available, via=self.via)


def _s(value: Decimal | None) -> str | None:
    return None if value is None else format(value, 'f')


def money(value, minor_unit: int | None = None) -> Decimal | None:
    if value in (None, ''):
        return None
    try:
        amount = Decimal(str(value).replace(',', '').strip())
    except (InvalidOperation, ValueError):
        return None
    if minor_unit:
        amount = amount.scaleb(-int(minor_unit))
    # Zero is a "call for price" placeholder, never a real price.
    return amount.quantize(Decimal('0.01')) if amount > 0 else None


def strip_html(html: str | None, limit: int = MAX_DESCRIPTION) -> str:
    if not html:
        return ''
    return pages.parse_html(html, 'https://example.invalid/').text[:limit]


def _json(page: Page):
    try:
        return json.loads(page.body)
    except ValueError:
        raise FetchError('BAD_JSON', 'the endpoint did not return valid JSON') from None


# ------------------------------------------------------------------------------------------
# Shopify
# ------------------------------------------------------------------------------------------
class Shopify:
    platform = 'shopify'

    def __init__(self, web: SafeWeb, shop):
        self.web, self.shop = web, shop
        self._currency: str | None = getattr(shop, 'currency', None)

    def meta(self, deadline=None) -> dict:
        page = self.web.get(self.shop.origin + '/meta.json', accept='json', deadline=deadline)
        data = _json(page)
        if isinstance(data, dict):
            self._currency = data.get('currency') or self._currency
            return {k: data.get(k) for k in ('name', 'city', 'province', 'country', 'currency', 'domain')}
        return {}

    def currency(self, deadline=None) -> str | None:
        if self._currency is None:
            try:
                self.meta(deadline)
            except FetchError:
                pass
        return self._currency

    def search(self, query: str, *, limit: int = 10, deadline=None) -> list[Hit]:
        url = (f'{self.shop.origin}/search/suggest.json?q={quote_plus(query)}&resources[type]=product'
               f'&resources[limit]={min(limit, 10)}&resources[options][unavailable_products]=last'
               f'&resources[options][fields]=title,product_type,variants.title,variants.sku,vendor')
        data = _json(self.web.get(url, accept='json', deadline=deadline))
        products = (((data or {}).get('resources') or {}).get('results') or {}).get('products') or []
        cur = self.currency(deadline)
        hits = []
        for p in products:
            if not isinstance(p, dict) or not p.get('url'):
                continue
            link = self.shop.origin + str(p['url']).split('?')[0]
            hits.append(Hit(self.shop.shop_id, self.shop.name, str(p.get('title', ''))[:200], link,
                            money(p.get('price_min') or p.get('price')), cur, p.get('available'), 'shopify_suggest'))
        return hits

    def catalog_page(self, page_no: int, deadline=None) -> list[dict]:
        url = f'{self.shop.origin}/products.json?limit=250&page={int(page_no)}'
        data = _json(self.web.get(url, accept='json', deadline=deadline))
        return [p for p in (data or {}).get('products') or [] if isinstance(p, dict)]

    def catalog_hits(self, raw: list[dict], read_at: str | None = None) -> list[dict]:
        """Catalogue rows built from /products.json (title, tags, variants, prices in the shop's currency)."""
        rows = []
        for p in raw:
            variants = [v for v in p.get('variants') or [] if isinstance(v, dict)]
            prices = [money(v.get('price')) for v in variants if money(v.get('price')) is not None]
            price = _s(min(prices)) if prices else None
            names = [str(o.get('name') if isinstance(o, dict) else o) for o in p.get('options') or []]
            rows.append(dict(
                shop_id=self.shop.shop_id, shop_name=self.shop.name, platform='shopify',
                title=str(p.get('title', ''))[:240], url=f"{self.shop.origin}/products/{p.get('handle')}",
                vendor=p.get('vendor') or None, product_type=p.get('product_type') or None,
                tags=[str(t) for t in (p.get('tags') or [])][:30] if isinstance(p.get('tags'), list)
                else str(p.get('tags') or '')[:300],
                variant_titles=[str(v.get('title', ''))[:80] for v in variants][:30],
                skus=[str(v.get('sku') or '')[:60] for v in variants if v.get('sku')][:30],
                price_min=price, price=price,
                available=any(v.get('available') for v in variants) if variants and
                any('available' in v for v in variants) else None,
                currency=self._currency, condition=_option_condition(names, variants),
                source='products_json', read_at=read_at, page_sha256=None))
        return rows

    def product(self, url: str, deadline=None) -> Product:
        handle = _shopify_handle(url)
        if not handle:
            raise FetchError('NOT_PRODUCT', 'not a Shopify product URL')
        endpoint = f'{self.shop.origin}/products/{handle}.js'
        page = self.web.get(endpoint, accept='json', deadline=deadline)
        p = _json(page)
        if not isinstance(p, dict) or 'variants' not in p:
            raise FetchError('NOT_PRODUCT', 'the shop did not return a product')
        cur = self.currency(deadline)
        names = [o.get('name') if isinstance(o, dict) else str(o) for o in p.get('options') or []]
        variants = []
        for v in p.get('variants') or []:
            opts = {}
            for i, name in enumerate(names[:3], start=1):
                value = v.get(f'option{i}')
                if value is not None:
                    opts[str(name)] = str(value)
            cond = next((val for key, val in opts.items() if 'condition' in key.lower()), None)
            variants.append(Variant(
                condition=cond,
                variant_id=str(v.get('id')), title=str(v.get('title', ''))[:160], options=opts,
                price=money(v.get('price'), 2), compare_at=money(v.get('compare_at_price'), 2), currency=cur,
                available=v.get('available') if isinstance(v.get('available'), bool) else None,
                sku=(str(v['sku'])[:80] if v.get('sku') else None),
                url=f"{self.shop.origin}/products/{handle}?variant={v.get('id')}"))
        tags = [str(t)[:40] for t in (p.get('tags') or [])][:20] if isinstance(p.get('tags'), list) else []
        return Product(self.shop.shop_id, self.shop.name, 'shopify', str(p.get('id')), str(p.get('title', ''))[:240],
                       f'{self.shop.origin}/products/{handle}', 'shopify_product_js', endpoint, page.sha256,
                       page.observed_at, vendor=p.get('vendor'), product_type=p.get('type'),
                       description=strip_html(p.get('description')), variants=variants,
                       extra={'tags': tags} if tags else {})


# ------------------------------------------------------------------------------------------
# Shopify's published agent interface (UCP catalog over MCP)
# ------------------------------------------------------------------------------------------
# Shopify shops publish /agents.md and a catalog interface for agents at /api/ucp/mcp, and throttle
# agents on the storefront's own JSON endpoints. One search_catalog call returns the matching products
# with every variant's price, stock, SKU and options, so no second read is needed. Each call names a
# public profile that declares what this agent does (catalog search and lookup only).
AGENT_PROFILE_URL = os.environ.get('TECHSCOUT_UCP_PROFILE_URL') or (
    'https://cdn.jsdelivr.net/gh/han33-dotcom/TechScout@5ddf35f/config/ucp-agent-profile.json')
NOT_OFFERED = ('HTTP_4XX', 'CATALOG_ERROR', 'BAD_ANSWER', 'ROBOTS', 'REDIRECTS')   # fall back to the storefront


class ShopifyCatalog:
    platform = 'shopify'

    def __init__(self, web: SafeWeb, shop, profile_url: str | None = None):
        self.web, self.shop = web, shop
        self.endpoint = shop.origin + '/api/ucp/mcp'
        self.profile_url = profile_url or AGENT_PROFILE_URL

    def search(self, query: str, *, limit: int = 6, deadline=None) -> tuple[list[Hit], list[Product]]:
        """Products matching the query, read from the shop in this call: (search hits, full products)."""
        arguments = dict(meta={'ucp-agent': {'profile': self.profile_url}},
                         catalog=dict(query=query[:200], context=dict(address_country='LB'),
                                      pagination=dict(limit=max(1, min(limit, 10)))))
        answer = self.web.catalog_call(self.endpoint, 'tools/call', dict(name='search_catalog', arguments=arguments),
                                       deadline=deadline)
        result = answer.get('result') or {}
        data = result.get('structuredContent')
        if not isinstance(data, dict) or 'products' not in data:
            texts = [c.get('text') for c in result.get('content') or [] if isinstance(c, dict) and c.get('type') == 'text']
            try:
                data = json.loads(texts[0]) if texts else {}
            except ValueError:
                data = {}
        if result.get('isError') or not isinstance(data, dict) or not isinstance(data.get('products'), list):
            raise FetchError('CATALOG_ERROR', 'the shop\'s catalog interface did not return products')
        read_as = f'{self.endpoint} (search_catalog: {query[:80]})'
        hits, products = [], []
        for raw in data['products']:
            product = self._product(raw, read_as, answer)
            if product is None:
                continue
            prices = [v.price for v in product.variants if v.price is not None]
            stock = [v.available for v in product.variants]
            hits.append(Hit(self.shop.shop_id, self.shop.name, product.title[:200], product.url,
                            min(prices) if prices else None, product.variants[0].currency if product.variants else None,
                            True if any(stock) else (False if stock and all(s is False for s in stock) else None),
                            'shopify_catalog'))
            products.append(product)
        return hits, products

    def product(self, url: str, deadline=None) -> Product:
        """One product by its page address: found through the catalog search, matched on its handle."""
        handle = _shopify_handle(url)
        if not handle:
            raise FetchError('NOT_PRODUCT', 'not a Shopify product URL')
        _, products = self.search(handle.replace('-', ' ')[:120], limit=6, deadline=deadline)
        for product in products:
            if _shopify_handle(product.url) == handle:
                return product
        raise FetchError('NOT_PRODUCT', 'the catalog search did not return this product')

    def _product(self, raw, read_as: str, answer: dict) -> Product | None:
        if not isinstance(raw, dict) or not raw.get('url') or not isinstance(raw.get('variants'), list):
            return None
        url = str(raw['url']).split('?')[0]
        def bare(host):
            return (host or '').lower().removeprefix('www.')
        if bare(urlsplit(url).hostname) not in (bare(urlsplit(self.shop.origin).hostname), bare(self.shop.host)):
            return None   # a listing on another site is not this shop's offer
        variants = []
        for v in raw['variants']:
            if not isinstance(v, dict):
                continue
            vid = str(v.get('id', '')).rsplit('/', 1)[-1]
            options = {str(o.get('name')): str(o.get('label')) for o in v.get('options') or []
                       if isinstance(o, dict) and o.get('name') and o.get('label') is not None}
            price, listed = v.get('price') or {}, v.get('list_price') or {}
            available = (v.get('availability') or {}).get('available')
            variants.append(Variant(
                variant_id=vid, title=str(v.get('title', ''))[:160], options=options,
                price=money(price.get('amount'), 2), compare_at=money(listed.get('amount'), 2),
                currency=price.get('currency') or getattr(self.shop, 'currency', None),
                available=available if isinstance(available, bool) else None,
                sku=(str(v['sku'])[:80] if v.get('sku') else None), url=f'{url}?variant={vid}' if vid else url,
                condition=next((val for key, val in options.items() if 'condition' in key.lower()), None)))
        if not variants:
            return None
        description = raw.get('description') or {}
        text = description.get('plain') or description.get('html') if isinstance(description, dict) else str(description)
        tags = [str(t)[:40] for t in (raw.get('tags') or [])][:20] if isinstance(raw.get('tags'), list) else []
        return Product(self.shop.shop_id, self.shop.name, 'shopify', str(raw.get('id', '')).rsplit('/', 1)[-1],
                       str(raw.get('title', ''))[:240], url, 'shopify_catalog', read_as, answer['sha256'],
                       answer['observed_at'], description=strip_html(text), variants=variants,
                       extra={'tags': tags} if tags else {})


def _option_condition(names: list[str], variants: list[dict]) -> str | None:
    """The condition a product's "Condition" option states, as published; several values are joined with " | "."""
    for i, name in enumerate(names[:3], start=1):
        if 'condition' in name.lower():
            values = sorted({str(v.get(f'option{i}')).strip() for v in variants if v.get(f'option{i}')})
            return ' | '.join(values)[:80] or None
    return None


def _shopify_handle(url: str) -> str | None:
    m = re.search(r'/products/([A-Za-z0-9%._~-]+)', urlsplit(url).path)
    if not m:
        return None
    handle = m.group(1)
    for suffix in ('.js', '.json', '.oembed'):
        if handle.endswith(suffix):
            handle = handle[: -len(suffix)]
    return handle[:255] or None


# ------------------------------------------------------------------------------------------
# WooCommerce Store API
# ------------------------------------------------------------------------------------------
class WooCommerce:
    platform = 'woocommerce'
    BASE = '/wp-json/wc/store/v1/products'

    def __init__(self, web: SafeWeb, shop):
        self.web, self.shop = web, shop

    def search(self, query: str, *, limit: int = 12, deadline=None) -> list[Hit]:
        url = f'{self.shop.origin}{self.BASE}?search={quote_plus(query)}&per_page={min(limit, 20)}'
        data = _json(self.web.get(url, accept='json', deadline=deadline))
        hits = []
        for p in data if isinstance(data, list) else []:
            if not isinstance(p, dict) or not p.get('permalink'):
                continue
            prices = p.get('prices') or {}
            hits.append(Hit(self.shop.shop_id, self.shop.name, _unescape(p.get('name', ''))[:200], p['permalink'],
                            money(prices.get('price'), prices.get('currency_minor_unit')),
                            prices.get('currency_code'), p.get('is_in_stock'), 'woo_store_api'))
        return hits

    def product(self, url: str, deadline=None) -> Product:
        slug = urlsplit(url).path.rstrip('/').rsplit('/', 1)[-1]
        if not slug:
            raise FetchError('NOT_PRODUCT', 'not a product URL')
        endpoint = f'{self.shop.origin}{self.BASE}?slug={quote_plus(slug)}'
        page = self.web.get(endpoint, accept='json', deadline=deadline)
        data = _json(page)
        if not isinstance(data, list) or not data or not isinstance(data[0], dict):
            raise FetchError('NOT_PRODUCT', 'the shop did not return a product for this URL')
        p = data[0]
        variants = []
        if p.get('type') == 'variable' and p.get('variations'):
            for ref in p['variations'][:24]:
                vid = ref.get('id')
                opts = {a.get('name', ''): a.get('value', '') for a in ref.get('attributes') or [] if isinstance(a, dict)}
                try:
                    vp = _json(self.web.get(f'{self.shop.origin}{self.BASE}/{int(vid)}', accept='json',
                                            deadline=deadline))
                except (FetchError, TypeError, ValueError):
                    variants.append(Variant(str(vid), ' / '.join(opts.values()), opts))
                    continue
                variants.append(_woo_variant(vp, opts))
        else:
            variants.append(_woo_variant(p, {}))
        attrs = {a.get('name'): [t.get('name') for t in a.get('terms') or []][:12]
                 for a in p.get('attributes') or [] if isinstance(a, dict)}
        description = strip_html((p.get('short_description') or '') + '\n' + (p.get('description') or ''))
        # The shop's own categories ("Laptops > Used Laptops"), as the search row keeps them: a not-new category
        # makes the offer not new (verify.category_not_new, #610 C11).
        categories = [_unescape(c.get('name', '')) for c in p.get('categories') or [] if isinstance(c, dict)]
        return Product(self.shop.shop_id, self.shop.name, 'woocommerce', str(p.get('id')),
                       _unescape(p.get('name', ''))[:240], p.get('permalink') or url, 'woo_store_api', endpoint,
                       page.sha256, page.observed_at, product_type=' > '.join(c for c in categories if c)[:200] or None,
                       description=description, variants=variants, extra={'attributes': attrs} if attrs else {})


    def catalog_page(self, page_no: int, *, per_page: int = 100, deadline=None) -> tuple[list[dict], Page]:
        """One page of the Store API product listing (all published products, newest first)."""
        url = f'{self.shop.origin}{self.BASE}?per_page={int(per_page)}&page={int(page_no)}&orderby=date&order=desc'
        page = self.web.get(url, accept='json', deadline=deadline)
        data = _json(page)
        return ([p for p in data if isinstance(p, dict)] if isinstance(data, list) else []), page

    def catalog_rows(self, raw: list[dict], read_at: str | None = None) -> list[dict]:
        """Catalogue rows from Store API listing entries. A variable product's price is its lowest variation's."""
        rows = []
        for p in raw:
            if not p.get('permalink'):
                continue
            prices = p.get('prices') or {}
            unit = prices.get('currency_minor_unit')
            span = prices.get('price_range') if isinstance(prices.get('price_range'), dict) else {}
            low = span.get('min_amount')
            price = _s(money(low, unit) if low not in (None, '') else money(prices.get('price'), unit))
            stock = _woo_variant(p, {})
            condition = None
            for a in p.get('attributes') or []:
                if isinstance(a, dict) and 'condition' in str(a.get('name', '')).lower():
                    terms = sorted({_unescape(t.get('name', '')) for t in a.get('terms') or [] if isinstance(t, dict)})
                    condition = ' | '.join(t for t in terms if t)[:80] or None
            categories = [_unescape(c.get('name', '')) for c in p.get('categories') or [] if isinstance(c, dict)]
            brands = [_unescape(b.get('name', '')) for b in p.get('brands') or [] if isinstance(b, dict)]
            variant_titles = [' / '.join(str(x.get('value', '')) for x in v.get('attributes') or []
                                         if isinstance(x, dict))[:80]
                              for v in p.get('variations') or [] if isinstance(v, dict)][:30]
            rows.append(dict(
                shop_id=self.shop.shop_id, shop_name=self.shop.name, platform='woocommerce',
                title=_unescape(p.get('name', ''))[:240], url=p['permalink'],
                vendor=brands[0] if brands else None, product_type=' > '.join(categories)[:200] or None,
                tags=[_unescape(t.get('name', ''))[:40] for t in p.get('tags') or [] if isinstance(t, dict)][:30],
                variant_titles=[v for v in variant_titles if v], skus=[str(p['sku'])[:60]] if p.get('sku') else [],
                price_min=price, price=price, available=stock.available,
                currency=prices.get('currency_code') or getattr(self.shop, 'currency', None),
                condition=condition, source='store_api', read_at=read_at, page_sha256=None))
        return rows


def _woo_variant(p: dict, opts: dict) -> Variant:
    prices = p.get('prices') or {}
    stock = p.get('stock_availability') or {}
    if not opts and p.get('variation'):
        opts = {'variation': str(p['variation'])[:120]}
    stock_words = f"{stock.get('class', '')} {stock.get('text', '')}".lower()
    backorder = any(w in stock_words for w in ('backorder', 'pre-order', 'preorder', 'on order'))
    available = None if backorder else (p.get('is_in_stock') if isinstance(p.get('is_in_stock'), bool) else None)
    cond = next((str(v) for k, v in opts.items() if 'condition' in str(k).lower()), None)
    return Variant(variant_id=str(p.get('id')), title=_unescape(p.get('variation') or p.get('name') or '')[:160],
                   options=opts, price=money(prices.get('price'), prices.get('currency_minor_unit')),
                   compare_at=money(prices.get('regular_price'), prices.get('currency_minor_unit'))
                   if prices.get('regular_price') != prices.get('price') else None,
                   currency=prices.get('currency_code'), available=available, condition=cond,
                   stock_text=str(stock.get('text'))[:80] if stock.get('text') else None,
                   sku=(str(p['sku'])[:80] if p.get('sku') else None), url=p.get('permalink'))


def _unescape(text: str) -> str:
    import html
    return html.unescape(str(text or ''))


# ------------------------------------------------------------------------------------------
# Google Shopping merchant feed (for example Technodel's /api/merchant-feed)
# ------------------------------------------------------------------------------------------
G = '{http://base.google.com/ns/1.0}'


def parse_merchant_feed(body: bytes, shop, read_at: str | None = None) -> list[dict]:
    """Rows from a Google Shopping (RSS 2.0) merchant feed, parsed item by item: feeds run to hundreds of MB.

    Raises FetchError('BAD_FEED') when the body is not readable XML, so a broken feed is reported, never
    mistaken for an empty catalogue."""
    import io
    rows = []
    try:
        for _, item in ET.iterparse(io.BytesIO(body), events=('end',)):
            if item.tag != 'item':
                continue
            row = _feed_row(item, shop, read_at)
            if row:
                rows.append(row)
            item.clear()
    except ET.ParseError:
        raise FetchError('BAD_FEED', 'the merchant feed is not readable XML') from None
    return rows


FEED_PRICE = re.compile(r'\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([A-Z]{3})?')


def _feed_row(item, shop, read_at):
    def g(name):
        node = item.find(G + name)
        return (node.text or '').strip() if node is not None and node.text else None
    title = (item.findtext('title') or g('title') or '').strip()
    link = (item.findtext('link') or g('link') or '').strip()
    if not title or not link.startswith('https://'):
        return None
    m = FEED_PRICE.match(g('sale_price') or g('price') or '')
    price = _s(money(m.group(1))) if m else None
    availability = (g('availability') or '').lower().replace('_', ' ')
    return dict(shop_id=shop.shop_id, shop_name=shop.name, platform='merchant_feed', title=title[:240],
                url=link, vendor=g('brand'), product_type=g('product_type') or g('google_product_category'),
                tags=[], variant_titles=[], skus=[s for s in (g('mpn'), g('gtin'), g('id')) if s],
                price_min=price, price=price, currency=(m.group(2) if m and m.group(2) else None),
                available=(None if not availability or availability in ('preorder', 'backorder')
                           else availability == 'in stock'),
                condition=g('condition'),
                description=strip_html(item.findtext('description') or g('description'), 400),
                source='feed', read_at=read_at, page_sha256=None)


# ------------------------------------------------------------------------------------------
# Any product page: schema.org JSON-LD, OpenGraph and visible text
# ------------------------------------------------------------------------------------------
PRODUCT_TYPES = ('Product', 'ProductGroup', 'IndividualProduct')
CANONICAL = re.compile(r'<link\b[^>]*\brel=["\']?canonical\b[^>]*>', re.IGNORECASE)
HREF = re.compile(r'\bhref=["\']?([^"\'\s>]+)', re.IGNORECASE)
TITLE_SUFFIX = re.compile(r'\s+[-|–—:]\s+[^-|–—:]*$')   # "Phone X 256GB - Gamma" -> "Phone X 256GB"


def _site(url: str) -> str:
    host = (urlsplit(url or '').hostname or '').lower()
    return host[4:] if host.startswith('www.') else host


def _same_site(url: str, page_url: str) -> bool:
    a, b = _site(url), _site(page_url)
    return bool(a) and (a == b or a.endswith('.' + b) or b.endswith('.' + a))


def _url_key(url: str, base: str) -> str:
    parts = urlsplit(urljoin(base, url.strip()))
    return _site(parts.geturl()) + (parts.path.rstrip('/') or '/')


def _name_key(text: str) -> str:
    return ' '.join(re.findall(r'[a-z0-9]+', str(text or '').lower()))


def _product_groups(jsonld: list[dict]) -> list[list[dict]]:
    """Each top-level schema.org product with its ``hasVariant`` children. Products that declare the same
    ``productGroupID`` or ``isVariantOf`` are one group (variants published as separate blocks)."""
    groups, by_parent = [], {}
    for item in jsonld:
        kinds = item.get('@type') if isinstance(item.get('@type'), list) else [item.get('@type')]
        if not any(k in PRODUCT_TYPES for k in kinds if isinstance(k, str)):
            continue
        members = [item] + [v for v in item.get('hasVariant') or [] if isinstance(v, dict)]
        parent = item.get('isVariantOf')
        parent = parent.get('@id') or parent.get('name') if isinstance(parent, dict) else parent
        parent = str(item.get('productGroupID') or item.get('inProductGroupWithID') or parent or '').strip()
        if parent and parent in by_parent:
            by_parent[parent].extend(members)
            continue
        groups.append(members)
        if parent:
            by_parent[parent] = members
    return groups


def _main_group(groups: list[list[dict]], parsed: pages.ParsedPage, html: str, page_url: str) -> list[dict] | None:
    """The page's own product: the group whose URL is the page's (final URL, canonical or ``og:url``), else
    the group whose name is the page's title. None when several products remain and none is clearly the
    page's own, as on a category or search page."""
    if len(groups) <= 1:
        return groups[0] if groups else None
    if len({_name_key(g[0].get('name')) for g in groups}) == 1:
        return [member for g in groups for member in g]   # the same product published twice (two plugins)
    page_urls = {_url_key(page_url, page_url)}
    for tag in CANONICAL.findall(html or ''):
        href = HREF.search(tag)
        if href:
            page_urls.add(_url_key(href.group(1), page_url))
    if parsed.meta.get('og:url'):
        page_urls.add(_url_key(parsed.meta['og:url'], page_url))

    def urls(group):
        for member in group:
            for u in [member.get('url'), member.get('@id')] + [o.get('url') for o in pages.offers_of(member)]:
                if isinstance(u, str) and u.strip() and not u.startswith('#'):
                    yield _url_key(u.split('#')[0], page_url)

    chosen = [g for g in groups if any(u in page_urls for u in urls(g))]
    if not chosen:
        titles = {_name_key(t) for t in (parsed.title, TITLE_SUFFIX.sub('', parsed.title or ''),
                                         parsed.meta.get('og:title', '')) if _name_key(t)}
        chosen = [g for g in groups if _name_key(g[0].get('name')) in titles]
    if not chosen:
        return None
    return [member for g in chosen for member in g]


def product_from_html(page: Page, shop) -> tuple[Product | None, pages.ParsedPage]:
    """The page's own product from schema.org JSON-LD (else OpenGraph price tags).

    Only the main product counts: related or listed products on the page are not merged into it, offers
    whose URL is on another site are dropped, and a page with several products and no clear main one
    (a category or search page) returns no product, so none of its cards can stand as an exact match.
    A ProductGroup keeps all its ``hasVariant`` variants."""
    html = page.text()
    parsed = pages.parse_html(html, page.final_url)
    groups = _product_groups(parsed.jsonld)
    found = _main_group(groups, parsed, html, page.final_url) or []
    if groups and not found:
        return None, parsed
    variants, title, condition, vendor = [], parsed.title, None, None
    long_text = ''
    for item in found:
        name = str(item.get('name') or '')[:200]
        title = title or name
        if isinstance(item.get('description'), str) and len(item['description']) > len(long_text):
            long_text = item['description']
        brand = item.get('brand')
        vendor = vendor or (brand.get('name') if isinstance(brand, dict) else (str(brand) if brand else None))
        for i, offer in enumerate(pages.offers_of(item)):
            link = offer.get('url') if isinstance(offer.get('url'), str) and offer['url'].strip() else item.get('url')
            if isinstance(link, str) and link.strip() and not _same_site(urljoin(page.final_url, link), page.final_url):
                continue   # an offer on another site is not this shop's offer
            availability = pages.schema_value(offer.get('availability'))
            cond = pages.schema_value(offer.get('itemCondition') or item.get('itemCondition')) or None
            variants.append(Variant(
                condition=cond,
                variant_id=str(offer.get('sku') or item.get('sku') or f'offer-{len(variants)}')[:80],
                title=name or title, options={k: str(item[k])[:60] for k in ('color', 'size', 'material') if item.get(k)},
                price=money(offer.get('price') or (offer.get('priceSpecification') or {}).get('price')
                            if isinstance(offer.get('priceSpecification') or {}, dict) else offer.get('price')),
                currency=offer.get('priceCurrency'),
                available=(None if availability in ('InStoreOnly', 'PreOrder', 'PreSale', 'BackOrder')
                           else availability in ('InStock', 'LimitedAvailability', 'OnlineOnly')
                           if availability else None),
                stock_text=availability or None, sku=str(offer.get('sku') or item.get('sku') or '')[:80] or None,
                url=offer.get('url') if isinstance(offer.get('url'), str) else None))
    if not variants:
        amount = parsed.meta.get('product:price:amount') or parsed.meta.get('og:price:amount')
        if amount:
            variants.append(Variant('og', parsed.meta.get('og:title', title)[:160], {}, money(amount),
                                    currency=parsed.meta.get('product:price:currency') or parsed.meta.get('og:price:currency'),
                                    available=None, stock_text=parsed.meta.get('product:availability')))
    if not variants:
        return None, parsed
    conditions = {v.condition for v in variants}
    condition = conditions.pop() if len(conditions) == 1 else None
    return Product(shop.shop_id, shop.name, getattr(shop, 'platform', 'html'), variants[0].variant_id, title,
                   page.final_url, 'schema_org_jsonld' if found else 'opengraph', page.final_url, page.sha256,
                   page.observed_at, vendor=vendor, condition=condition,
                   product_type=_jsonld_category(found, parsed.jsonld),
                   description=(long_text or parsed.meta.get('description', ''))[:MAX_DESCRIPTION],
                   variants=variants), parsed


def _jsonld_category(found: list[dict], jsonld: list[dict]) -> str | None:
    """The shop's own filing of the product: its schema.org ``category`` and the page's breadcrumb trail
    ("Home > Laptops > Used Laptops"), without the trail's last step, which is the product itself. Read so that a
    not-new category makes the offer not new (verify.category_not_new, #610 C11)."""
    parts: list[str] = []
    for item in found:
        cat = item.get('category')
        for c in (cat if isinstance(cat, list) else [cat]):
            name = c.get('name') if isinstance(c, dict) else c
            if isinstance(name, str) and name.strip():
                parts.append(name.strip()[:80])
    for item in jsonld:
        kinds = item.get('@type') if isinstance(item.get('@type'), list) else [item.get('@type')]
        if 'BreadcrumbList' not in kinds or not isinstance(item.get('itemListElement'), list):
            continue
        steps = []
        for el in item['itemListElement'][:12]:
            if not isinstance(el, dict):
                continue
            name = el.get('name') or (el.get('item') or {}).get('name') if isinstance(el.get('item'), dict) \
                else el.get('name')
            if isinstance(name, str) and name.strip():
                steps.append(name.strip()[:80])
        parts.extend(steps[:-1])
        break
    parts = list(dict.fromkeys(parts))
    return ' > '.join(parts)[:200] or None


def as_dict(obj) -> dict:
    return asdict(obj)
