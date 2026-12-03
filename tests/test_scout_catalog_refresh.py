"""The daily seller catalogue (#303): every enabled shop gets priced rows, read politely.

Synthetic shops only (Shopify, WooCommerce Store API, a merchant feed, a sitemap shop with product pages,
shops that rate-limit or block). No retailer is contacted.
"""
from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

import httpx2

from app.scout import catalog_refresh as cr
from app.scout import web as web_mod
from app.scout.catalog import ShopSearch, main as catalog_main
from app.scout.shops import Shop
from app.scout.web import SafeWeb

PUBLIC = '93.184.216.34'
ROW_KEYS = {'shop_id', 'shop_name', 'platform', 'title', 'url', 'vendor', 'product_type', 'tags', 'variant_titles',
            'skus', 'price_min', 'available', 'currency', 'price', 'condition', 'source', 'read_at', 'page_sha256'}


def jsonld_page(name, price, availability='InStock', condition='NewCondition', currency='USD'):
    data = {'@context': 'https://schema.org', '@type': 'Product', 'name': name, 'sku': name[:6].upper(),
            'brand': {'@type': 'Brand', 'name': name.split()[0]},
            'offers': {'@type': 'Offer', 'price': price, 'priceCurrency': currency,
                       'availability': f'https://schema.org/{availability}',
                       'itemCondition': f'https://schema.org/{condition}'}}
    return ('<html><head><title>' + name + '</title><script type="application/ld+json">' + json.dumps(data)
            + '</script></head><body><h1>' + name + '</h1>' + 'x' * 3000 + '</body></html>')


class Clock:
    """A test clock that moves forward when the code sleeps, so pauses and retry-later times are real."""

    def __init__(self):
        self.t, self.slept = 1000.0, []

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.t += max(0.0, seconds)


class Harness(unittest.TestCase):
    def setUp(self):
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.clock = Clock()
        self.seen: list[str] = []

    def web(self, handler, **kw):
        def recorded(request):
            self.seen.append(request.url.path + (('?' + request.url.query.decode()) if request.url.query else ''))
            return handler(request)
        options = dict(transport=httpx2.MockTransport(recorded), resolver=lambda h, p: [PUBLIC],
                       clock=self.clock, sleep=self.clock.sleep, min_interval_s=0, per_host_cap=10_000,
                       run_cap=100_000)
        options.update(kw)
        return SafeWeb(**options)

    def refresh(self, web, shop, mode='daily', **kw):
        return cr.ShopRefresh(web, shop, cache_dir=self.dir, mode=mode, sleep=self.clock.sleep, **kw).run()

    def file(self, shop_id):
        return json.loads((self.dir / f'{shop_id}.json').read_text(encoding='utf-8'))


ALLOW = 'User-agent: *\nDisallow: /cart\n'


def shopify_product(handle, title, variants, options=('Storage', 'Condition')):
    """A product as Shopify's /products/<handle>.js publishes it: prices in cents."""
    return dict(id=sum(map(ord, handle)), title=title, handle=handle, vendor=title.split()[0], type='Phones',
                tags=['phone'], options=[dict(name=o) for o in options],
                variants=[dict(id=i + 1, sku=f'{handle}-{i}', **v) for i, v in enumerate(variants)])


def shopify_store(products, *, lastmod='2026-11-01T00:00:00Z', www=False, robots=(), throttle=None):
    """A synthetic Shopify shop as a GitHub runner sees it (#354): robots.txt, meta.json, the sitemap index, a
    products sitemap and per-product .js answer; /products.json answers 429 with Retry-After: 60.

    ``products`` maps handle -> product. ``lastmod`` is one value or handle -> value. ``throttle`` maps a
    handle to the Retry-After values of the 429s answered before its product."""
    answers, throttle = list(robots), {k: list(v) for k, v in (throttle or {}).items()}
    mods = lastmod if isinstance(lastmod, dict) else {h: lastmod for h in products}

    def handle(request):
        host, path = request.url.host, request.url.path
        base = 'https://' + ('www.' if www else '') + host.removeprefix('www.')
        if path == '/robots.txt':
            status = answers.pop(0) if answers else 200
            text = ALLOW + (f'Sitemap: {base}/sitemap.xml\n' if www else '')
            return httpx2.Response(status, text=text if status == 200 else 'busy')
        if path == '/meta.json':
            return httpx2.Response(200, json=dict(currency='USD'))
        if path == '/products.json':
            return httpx2.Response(429, headers={'Retry-After': '60'}, text='slow down')
        if path == '/sitemap.xml':
            return httpx2.Response(200, text=(
                f'<sitemapindex><sitemap><loc>{base}/sitemap_products_1.xml?from=1&amp;to=9</loc></sitemap>'
                f'<sitemap><loc>{base}/sitemap_pages_1.xml</loc></sitemap></sitemapindex>'))
        if path == '/sitemap_products_1.xml':
            return httpx2.Response(200, text='<urlset>' + ''.join(
                f'<url><loc>{base}/products/{h}</loc><lastmod>{mods[h]}</lastmod></url>' for h in products)
                + '</urlset>')
        if path.startswith('/products/') and path.endswith('.js'):
            h = path[len('/products/'):-3]
            if throttle.get(h):
                return httpx2.Response(429, headers={'Retry-After': throttle[h].pop(0)}, text='slow down')
            if h not in products:
                return httpx2.Response(404)
            return httpx2.Response(200, json=products[h])
        return httpx2.Response(404)
    return handle


def galaxies(pages):
    out = {}
    for n in range(1, pages + 1):
        for i in range(2):
            h = f'galaxy-s24-{n}-{i}'
            out[h] = shopify_product(h, f'Galaxy S24 {n}-{i}', [
                dict(title='256 / Used', option1='256', option2='Used', price=65000, available=True),
                dict(title='256 / New', option1='256', option2='New', price=79900, available=False)])
    out['call-for-price-phone'] = shopify_product('call-for-price-phone', 'Call for price phone', [
        dict(title='Default', price=0, available=True)], options=('Title',))
    out['silicone-case-galaxy-s24'] = shopify_product('silicone-case-galaxy-s24', 'Silicone case', [
        dict(title='Default', price=1500, available=True)], options=('Title',))
    return out


class ShopifyTests(Harness):
    """Shopify shops are read from their products sitemap and each product's .js (#354): from a GitHub runner,
    Shopify refuses /products.json (429, Retry-After: 60) but serves these."""
    SHOP = Shop('shopy', 'Shopy', 'https://shopy.example', platform='shopify', provenance='test')

    def handler(self, pages, **kw):
        return shopify_store(galaxies(pages), **kw)

    def test_products_are_read_from_the_sitemap_and_product_js_never_products_json(self):
        report = self.refresh(self.web(self.handler(3)), self.SHOP, mode='catch-up')
        self.assertEqual((report['status'], report['rows'], report['priced']), ('ok', 6, 6))
        self.assertFalse([p for p in self.seen if p.startswith('/products.json')])
        self.assertIn('/products/galaxy-s24-3-1.js', self.seen)
        self.assertNotIn('/products/silicone-case-galaxy-s24.js', self.seen)   # not electronics: not read
        data = self.file('shopy')
        row = next(r for r in data['rows'] if r['url'] == 'https://shopy.example/products/galaxy-s24-1-0')
        self.assertTrue(ROW_KEYS <= set(row))
        self.assertEqual((row['price'], row['price_min'], row['currency'], row['source'], row['available']),
                         ('650.00', '650.00', 'USD', 'product_js', True))
        self.assertEqual(row['condition'], 'New | Used')   # as published, never collapsed to "new"
        self.assertTrue(row['read_at'].endswith('+00:00'))
        self.assertEqual(row['lastmod'], '2026-11-01T00:00:00Z')
        self.assertTrue(row['page_sha256'])
        self.assertNotIn('https://shopy.example/products/call-for-price-phone', {r['url'] for r in data['rows']})
        self.assertIn('https://shopy.example/products/call-for-price-phone', data['no_price'])   # zero is unknown

    def test_rows_from_the_old_listing_are_not_all_read_again(self):
        # The catch-up read /products.json from a PC: rows without a lastmod, read on 29 Nov.
        old = [dict(url=f'https://shopy.example/products/{h}', title=h, price='10.00', source='products_json',
                    read_at='2026-11-29T19:00:00+00:00', lastmod=None) for h in galaxies(7)]
        (self.dir / 'shopy.json').write_text(json.dumps(dict(rows=old)), encoding='utf-8')
        lastmod = {h: '2026-11-01T00:00:00Z' for h in galaxies(7)}
        lastmod['galaxy-s24-7-1'] = '2026-11-30T00:30:00Z'   # changed since the catch-up read it
        report = self.refresh(self.web(self.handler(7, lastmod=lastmod)), self.SHOP)
        self.assertEqual(report['status'], 'ok')
        reads = [p for p in self.seen if p.endswith('.js')]
        self.assertIn('/products/galaxy-s24-7-1.js', reads)
        self.assertEqual(len(reads), 1 + 2)   # the changed one plus a seventh of the 14 other phones
        urls = {r['url']: r for r in self.file('shopy')['rows']}
        self.assertEqual(urls['https://shopy.example/products/silicone-case-galaxy-s24']['source'], 'products_json')

    def test_www_sitemaps_are_followed_and_rows_keep_the_registry_origin(self):
        report = self.refresh(self.web(self.handler(1, www=True)), self.SHOP, mode='catch-up')
        self.assertEqual((report['status'], report['rows']), ('ok', 2))
        self.assertEqual({r['url'] for r in self.file('shopy')['rows']},
                         {'https://shopy.example/products/galaxy-s24-1-0',
                          'https://shopy.example/products/galaxy-s24-1-1'})

    def test_a_retry_after_is_waited_out_in_full(self):
        web = self.web(self.handler(1, throttle={'galaxy-s24-1-1': ['45', '45']}))
        report = self.refresh(web, self.SHOP, mode='catch-up')
        self.assertEqual((report['status'], report['rows']), ('ok', 2))
        self.assertTrue([s for s in self.clock.slept if s >= 45])   # asked 45 s: not the 30 s back-off

    def test_a_retry_after_beyond_the_back_off_cap_stops_the_shop_without_asking_again(self):
        web = self.web(self.handler(2, throttle={'galaxy-s24-1-1': ['3600', '3600']}))
        report = self.refresh(web, self.SHOP, mode='catch-up')
        self.assertEqual(report['status'], 'rate_limited')
        self.assertIn('3600 s (Retry-After)', report['reason'])
        self.assertEqual(self.seen[-1], '/products/galaxy-s24-1-1.js')   # nothing asked after the refusal
        self.assertEqual(report['priced'], 1)   # what was read is kept

    def test_live_search_reads_the_new_files_unchanged(self):
        web = self.web(self.handler(2))
        self.refresh(web, self.SHOP, mode='catch-up')
        search = ShopSearch(web, [self.SHOP], cache_dir=self.dir)
        search.agent_interface = False
        hits = search._indexed(self.SHOP, 'galaxy s24 2-1', 3)
        self.assertEqual((hits[0].title, hits[0].price, hits[0].available), ('Galaxy S24 2-1', Decimal('650.00'), True))


class ShopifyListingTests(Harness):
    """Read from the AWS demo server (#532), a Shopify shop's /products.json listing is used when Shopify serves
    it (250 products a request); a refused first page falls back to the per-product reads in the same run."""
    SHOP = ShopifyTests.SHOP

    def handler(self, pages, *, served=True):
        inner = shopify_store(galaxies(pages))
        listing = [dict(title=p['title'], handle=h, vendor=p['vendor'], product_type='Phones', tags=['phone'],
                        options=p['options'], variants=[dict(v, price=f"{v['price'] / 100:.2f}") for v in p['variants']])
                   for h, p in galaxies(pages).items()]

        def handle(request):
            if served and request.url.path == '/products.json':
                page = int(request.url.params.get('page', '1'))
                return httpx2.Response(200, json=dict(products=listing if page == 1 else []))
            return inner(request)
        return handle

    def test_the_listing_is_read_when_shopify_serves_it(self):
        report = self.refresh(self.web(self.handler(3)), self.SHOP, mode='catch-up', shopify_listing=True)
        self.assertEqual((report['status'], report['listing']), ('ok', 'read'))
        self.assertFalse([p for p in self.seen if p.endswith('.js')])          # no per-product reads
        self.assertEqual(len([p for p in self.seen if p.startswith('/products.json')]), 2)
        data = self.file('shopy')
        row = next(r for r in data['rows'] if r['url'] == 'https://shopy.example/products/galaxy-s24-1-0')
        self.assertEqual((row['price'], row['source']), ('650.00', 'products_json'))
        self.assertNotIn('https://shopy.example/products/call-for-price-phone', {r['url'] for r in data['rows']})
        self.assertTrue(data['catch_up']['complete'])

    def test_a_refused_listing_falls_back_to_per_product_reads(self):
        report = self.refresh(self.web(self.handler(2, served=False)), self.SHOP, mode='catch-up',
                              shopify_listing=True)
        self.assertEqual(report['status'], 'ok')
        self.assertIn('refused (RATE_LIMITED)', report['listing'])
        self.assertEqual(len([p for p in self.seen if p.startswith('/products.json')]), 1)   # asked once only
        self.assertIn('/products/galaxy-s24-2-1.js', self.seen)
        self.assertEqual(report['priced'], 4)

    def test_without_the_option_the_listing_is_never_asked(self):
        self.refresh(self.web(self.handler(1)), self.SHOP, mode='catch-up')
        self.assertFalse([p for p in self.seen if p.startswith('/products.json')])


class WooTests(Harness):
    SHOP = Shop('woo', 'Woo', 'https://woo.example', platform='woocommerce', provenance='test')
    ITEMS = [
        dict(id=1, name='Lenovo IdeaPad Slim 3 &amp; bag', permalink='https://woo.example/product/ideapad-slim-3/',
             sku='83ER', prices=dict(price='54900', currency_code='USD', currency_minor_unit=2),
             is_in_stock=True, categories=[dict(name='Laptops')], tags=[dict(name='lenovo')],
             attributes=[dict(name='Condition', terms=[dict(name='Brand New')])]),
        dict(id=2, name='iPhone 15', permalink='https://woo.example/product/iphone-15/', type='variable',
             prices=dict(price='70000', currency_code='USD', currency_minor_unit=2,
                         price_range=dict(min_amount='65000', max_amount='90000')),
             is_in_stock=True, variations=[dict(id=3, attributes=[dict(name='Storage', value='128GB')])]),
        dict(id=4, name='Galaxy Tab S9', permalink='https://woo.example/product/tab-s9/',
             prices=dict(price='0', currency_code='USD', currency_minor_unit=2), is_in_stock=True,
             stock_availability=dict(text='Available on backorder', **{'class': 'available-on-backorder'})),
    ]

    def handler(self, request):
        path = request.url.path
        if path == '/robots.txt':
            return httpx2.Response(200, text=ALLOW)
        if path == '/wp-json/wc/store/v1/products':
            n, per = int(request.url.params['page']), int(request.url.params['per_page'])
            return httpx2.Response(200, json=self.ITEMS[(n - 1) * per:n * per])
        return httpx2.Response(404)

    def test_store_api_listing_is_paged_with_minor_units_ranges_and_unknowns(self):
        with mock.patch.object(cr, 'WOO_PER_PAGE', 2):
            report = self.refresh(self.web(self.handler), self.SHOP, mode='catch-up')
        self.assertEqual((report['status'], report['rows'], report['priced'], report['no_price']), ('ok', 2, 2, 1))
        self.assertEqual(sum('/wp-json/wc/store/v1/products' in p for p in self.seen), 2)   # stops at a short page
        rows = {r['url']: r for r in self.file('woo')['rows']}
        slim = rows['https://woo.example/product/ideapad-slim-3/']
        self.assertEqual((slim['title'], slim['price'], slim['condition'], slim['product_type'], slim['source']),
                         ('Lenovo IdeaPad Slim 3 & bag', '549.00', 'Brand New', 'Laptops', 'store_api'))
        self.assertEqual(rows['https://woo.example/product/iphone-15/']['price'], '650.00')   # lowest variation
        self.assertEqual(rows['https://woo.example/product/iphone-15/']['variant_titles'], ['128GB'])
        self.assertNotIn('https://woo.example/product/tab-s9/', rows)   # price 0: left out
        self.assertEqual(self.file('woo')['mode'], 'catch-up')


class FeedTests(Harness):
    SHOP = Shop('feedy', 'Feedy', 'https://feedy.example', platform='html', currency='USD',
                feed_url='https://feedy.example/api/merchant-feed', provenance='test')

    def feed(self, n):
        items = ''.join(f'<item><title>MacBook Air M3 {i}</title><link>https://feedy.example/p/mba-{i}</link>'
                        f'<g:price>{999 + i}.00 USD</g:price><g:availability>in_stock</g:availability>'
                        f'<g:condition>new</g:condition><g:mpn>MBA{i}</g:mpn></item>' for i in range(n))
        return ('<?xml version="1.0"?><rss xmlns:g="http://base.google.com/ns/1.0"><channel>' + items
                + '<item><title>Unpriced</title><link>https://feedy.example/p/x</link><g:price>0 USD</g:price>'
                  '</item></channel></rss>')

    def handler(self, status, body):
        def handle(request):
            if request.url.path == '/robots.txt':
                return httpx2.Response(200, text=ALLOW + 'Sitemap: https://feedy.example/sitemap.xml\n')
            if request.url.path == '/api/merchant-feed':
                return httpx2.Response(status, text=body, headers={'content-type': 'application/xml'})
            if request.url.path == '/sitemap.xml':
                return httpx2.Response(200, text='<urlset><url><loc>https://feedy.example/product/iphone-15-pro</loc>'
                                                 '</url></urlset>')
            return httpx2.Response(404)
        return handle

    def test_a_feed_larger_than_the_page_limit_is_read(self):
        body = self.feed(60)
        web = self.web(self.handler(200, body), max_bytes=len(body) // 4)
        report = self.refresh(web, self.SHOP)
        self.assertEqual((report['status'], report['rows'], report['priced'], report['no_price']), ('ok', 60, 60, 1))
        row = self.file('feedy')['rows'][0]
        self.assertEqual((row['price'], row['currency'], row['available'], row['condition'], row['source']),
                         ('999.00', 'USD', True, 'new', 'feed'))
        self.assertNotIn('/sitemap.xml', self.seen)

    def test_a_failed_feed_is_reported_and_the_previous_file_is_kept(self):
        self.refresh(self.web(self.handler(200, self.feed(2))), self.SHOP)
        before = (self.dir / 'feedy.json').read_text(encoding='utf-8')
        for status, body in ((503, 'down'), (200, '<rss><channel><item>broken')):
            self.seen.clear()
            report = self.refresh(self.web(self.handler(status, body)), self.SHOP)
            self.assertEqual(report['status'], 'failed')
            self.assertIn('merchant feed', report['reason'])
            self.assertNotIn('/sitemap.xml', self.seen)   # not silently replaced by the sitemap
            self.assertEqual((self.dir / 'feedy.json').read_text(encoding='utf-8'), before)


class SitemapShopTests(Harness):
    SHOP = Shop('pagey', 'Pagey', 'https://pagey.example', platform='html', currency='USD', provenance='test')

    def handler(self, products, *, extra_status=None):
        """products: path -> (lastmod, html or HTTP status)."""
        def handle(request):
            path = request.url.path
            if path == '/robots.txt':
                return httpx2.Response(200, text=ALLOW + 'Sitemap: https://pagey.example/sitemap_index.xml\n')
            if path == '/sitemap_index.xml':
                return httpx2.Response(200, text='<sitemapindex>'
                                       '<sitemap><loc>https://pagey.example/product-sitemap.xml</loc></sitemap>'
                                       '<sitemap><loc>https://pagey.example/page-sitemap.xml</loc></sitemap>'
                                       '</sitemapindex>')
            if path == '/product-sitemap.xml':
                urls = ''.join(f'<url><loc>https://pagey.example{p}</loc>'
                               + (f'<lastmod>{mod}</lastmod>' if mod else '') + '</url>'
                               for p, (mod, _) in products.items())
                return httpx2.Response(200, text=f'<urlset>{urls}</urlset>')
            if path in products:
                body = products[path][1]
                if isinstance(body, int):
                    return httpx2.Response(body, text='no')
                return httpx2.Response(200, text=body, headers={'content-type': 'text/html'})
            return httpx2.Response(404)
        return handle

    def catalogue(self):
        return {
            '/product/apple-iphone-15-128gb': ('2026-11-01', jsonld_page('Apple iPhone 15 128GB', '799.00')),
            '/product/dell-s2721ds-monitor': ('2026-11-01', jsonld_page('Dell S2721DS', '229.00', 'OutOfStock')),
            '/product/sony-wh-1000xm5-refurbished': ('2026-11-01', jsonld_page(
                'Sony WH-1000XM5', '199.00', condition='RefurbishedCondition')),
            '/product/iphone-15-silicone-case': ('2026-11-01', jsonld_page('iPhone 15 case', '9.00')),
            '/product/dyson-v15-vacuum-cleaner': ('2026-11-01', jsonld_page('Dyson V15', '600.00')),
            '/product/lenovo-legion-5-gone': ('2026-11-01', 404),
            '/product/asus-vivobook-15': ('2026-11-01', '<html><head><title>Vivobook</title></head><body>'
                                          + 'x' * 3000 + '</body></html>'),
        }

    def test_catch_up_reads_every_electronics_product_page_for_price_stock_and_condition(self):
        report = self.refresh(self.web(self.handler(self.catalogue())), self.SHOP, mode='catch-up')
        self.assertEqual((report['status'], report['rows'], report['priced'], report['no_price']), ('ok', 3, 3, 1))
        self.assertEqual(report['not_electronics'], 2)
        self.assertNotIn('/page-sitemap.xml', self.seen)   # product sitemaps only
        self.assertNotIn('/product/iphone-15-silicone-case', self.seen)
        rows = {r['url'].rsplit('/', 1)[-1]: r for r in self.file('pagey')['rows']}
        self.assertEqual(set(rows), {'apple-iphone-15-128gb', 'dell-s2721ds-monitor', 'sony-wh-1000xm5-refurbished'})
        iphone = rows['apple-iphone-15-128gb']
        self.assertTrue(ROW_KEYS <= set(iphone))
        self.assertEqual((iphone['title'], iphone['price'], iphone['available'], iphone['currency'], iphone['source']),
                         ('Apple iPhone 15 128GB', '799.00', True, 'USD', 'page'))
        self.assertEqual(iphone['lastmod'], '2026-11-01')
        self.assertEqual(len(iphone['page_sha256']), 64)
        self.assertEqual(rows['dell-s2721ds-monitor']['available'], False)
        self.assertIn('Refurbished', rows['sony-wh-1000xm5-refurbished']['condition'])
        # A page with no price is left out of the catalogue and remembered so it is not read again.
        self.assertEqual(list(self.file('pagey')['no_price']), ['https://pagey.example/product/asus-vivobook-15'])

    def test_pages_without_a_price_are_dropped_and_not_read_again(self):
        call = '<html><head><title>MSI monitor</title></head><body>Call for availability' + 'x' * 3000 + '</body></html>'
        products = {'/product/msi-mag-322urdf-monitor': ('2026-11-01', call),
                    '/product/galaxy-a15-128gb': ('2026-11-01', jsonld_page('Galaxy A15', '150.00'))}
        report = self.refresh(self.web(self.handler(products)), self.SHOP, mode='catch-up')
        self.assertEqual((report['rows'], report['priced'], report['no_price']), (1, 1, 1))
        for _ in range(8):   # daily runs: the priced page is revisited, the "call for price" page is not
            self.seen.clear()
            self.refresh(self.web(self.handler(products)), self.SHOP)
            self.assertNotIn('/product/msi-mag-322urdf-monitor', self.seen)
        products['/product/msi-mag-322urdf-monitor'] = ('2026-11-28', jsonld_page('MSI MAG 322URDF', '455.10'))
        self.seen.clear()
        report = self.refresh(self.web(self.handler(products)), self.SHOP)   # its lastmod changed: read again
        self.assertIn('/product/msi-mag-322urdf-monitor', self.seen)
        self.assertEqual((report['rows'], report['priced'], report['no_price']), (2, 2, 0))
        del products['/product/msi-mag-322urdf-monitor']
        self.refresh(self.web(self.handler(products)), self.SHOP)
        self.assertEqual(self.file('pagey')['no_price'], {})

    def test_unpriced_rows_of_an_older_file_move_out_without_a_read(self):
        old = dict(cr.sitemap_row(self.SHOP, 'https://pagey.example/product/jbl-tune-520bt', '2026-11-01'),
                   read_at='2026-11-20T10:00:00+00:00')
        unread = cr.sitemap_row(self.SHOP, 'https://pagey.example/product/galaxy-a15-128gb', '2026-11-01')
        (self.dir / 'pagey.json').write_text(json.dumps(dict(shop_id='pagey', rows=[old, unread])), encoding='utf-8')
        products = {'/product/jbl-tune-520bt': ('2026-11-01', jsonld_page('JBL Tune 520BT', '49.00')),
                    '/product/galaxy-a15-128gb': ('2026-11-01', jsonld_page('Galaxy A15', '150.00'))}
        report = self.refresh(self.web(self.handler(products)), self.SHOP)
        self.assertNotIn('/product/jbl-tune-520bt', self.seen)
        self.assertIn('/product/galaxy-a15-128gb', self.seen)   # never read: still read
        self.assertEqual((report['rows'], report['priced'], report['no_price']), (1, 1, 1))

    def test_daily_reads_new_and_changed_pages_plus_a_seventh_revisit(self):
        products = {f'/product/galaxy-a{i:02d}-128gb': ('2026-11-01', jsonld_page(f'Galaxy A{i:02d}', f'{100 + i}.00'))
                    for i in range(14)}
        self.refresh(self.web(self.handler(products)), self.SHOP, mode='catch-up')
        self.seen.clear()
        products['/product/galaxy-a03-128gb'] = ('2026-11-28', jsonld_page('Galaxy A03', '90.00'))
        products['/product/galaxy-z-fold-6'] = ('2026-11-28', jsonld_page('Galaxy Z Fold 6', '1500.00'))
        del products['/product/galaxy-a13-128gb']
        report = self.refresh(self.web(self.handler(products)), self.SHOP)
        read = [p for p in self.seen if p.startswith('/product/')]
        self.assertIn('/product/galaxy-z-fold-6', read)
        self.assertIn('/product/galaxy-a03-128gb', read)
        self.assertEqual(len(read), 2 + 2)   # new, changed, and ceil(12 / 7) = 2 of the oldest others
        self.assertEqual((report['status'], report['rows'], report['read']), ('ok', 14, 4))
        rows = {r['url'].rsplit('/', 1)[-1]: r for r in self.file('pagey')['rows']}
        self.assertNotIn('galaxy-a13-128gb', rows)   # no longer in the sitemap
        self.assertEqual(rows['galaxy-a03-128gb']['price'], '90.00')
        self.assertEqual(self.file('pagey')['mode'], 'daily')

    def test_daily_page_budget(self):
        products = {f'/product/galaxy-a{i:02d}-128gb': (None, jsonld_page(f'Galaxy A{i:02d}', '100.00'))
                    for i in range(10)}
        # The shop's first read is done (one page); nine new pages appear (#538: a nightly run needs a first read).
        seen = dict(cr.sitemap_row(self.SHOP, 'https://pagey.example/product/galaxy-a00-128gb', None),
                    read_at='2026-11-20T10:00:00+00:00', price='100.00', source='page')
        (self.dir / 'pagey.json').write_text(json.dumps(dict(shop_id='pagey', rows=[seen])), encoding='utf-8')
        report = self.refresh(self.web(self.handler(products)), self.SHOP, max_pages=4)
        self.assertEqual((report['read'], report['rows'], report['priced']), (4, 10, 5))
        self.assertIn('page budget', report['reason'])

    def test_a_bot_challenge_stops_the_shop_and_keeps_what_was_read(self):
        products = self.catalogue()
        products['/product/dell-s2721ds-monitor'] = ('2026-11-01', '<html><script>window.location.href="/x"</script></html>')
        report = self.refresh(self.web(self.handler(products)), self.SHOP, mode='catch-up')
        self.assertEqual(report['status'], 'blocked')
        self.assertIn('bot challenge', report['reason'])
        self.assertEqual(report['priced'], 1)
        self.assertNotIn('/product/sony-wh-1000xm5-refurbished', self.seen)   # nothing more is asked

    def test_repeated_403s_block_the_shop(self):
        products = {f'/product/galaxy-a{i:02d}-128gb': (None, 403) for i in range(6)}
        report = self.refresh(self.web(self.handler(products)), self.SHOP, mode='catch-up')
        self.assertEqual(report['status'], 'blocked')
        self.assertEqual(sum(p.startswith('/product/') for p in self.seen), cr.MAX_FORBIDDEN)

    def test_slow_down_answers_are_waited_out(self):
        products = {f'/product/galaxy-a{i:02d}-128gb': (None, jsonld_page(f'Galaxy A{i:02d}', '100.00'))
                    for i in range(3)}
        base, refused = self.handler(products), {'n': 0}

        def handler(request):
            if request.url.path == '/product/galaxy-a01-128gb' and refused['n'] < 2:
                refused['n'] += 1
                return httpx2.Response(429, text='slow down')
            return base(request)
        report = self.refresh(self.web(handler), self.SHOP, mode='catch-up')
        self.assertEqual((report['status'], report['priced']), ('ok', 3))
        self.assertIn(cr.BACKOFF_S, self.clock.slept)   # SafeWeb's one retry was refused, then the shop rested

    def test_scattered_slow_downs_over_a_long_pass_do_not_stop_the_shop(self):
        products = {f'/product/galaxy-a{i:02d}-128gb': (None, jsonld_page(f'Galaxy A{i:02d}', '100.00'))
                    for i in range(9)}
        base, refused = self.handler(products), {}

        def handler(request):
            path = request.url.path
            if path in ('/product/galaxy-a00-128gb', '/product/galaxy-a04-128gb', '/product/galaxy-a08-128gb') \
                    and refused.get(path, 0) < 2:
                refused[path] = refused.get(path, 0) + 1
                return httpx2.Response(429, text='slow down')
            return base(request)
        with mock.patch.object(cr, 'MAX_SLOWDOWNS', 1), mock.patch.object(cr, 'CALM_AFTER', 3):
            report = self.refresh(self.web(handler), self.SHOP, mode='catch-up')
        self.assertEqual((report['status'], report['priced']), ('ok', 9))

    def test_a_shop_that_keeps_saying_slow_down_is_rate_limited(self):
        products = {f'/product/galaxy-a{i:02d}-128gb': (None, 429) for i in range(3)}
        report = self.refresh(self.web(self.handler(products)), self.SHOP, mode='catch-up')
        self.assertEqual(report['status'], 'rate_limited')

    def test_sitemap_index_entities_are_decoded(self):
        # 961souq lists its children as "?section=products&#38;page=2": undecoded, '#' cut every URL short.
        def handler(request):
            path, query = request.url.path, request.url.query.decode()
            if path == '/robots.txt':
                return httpx2.Response(200, text=ALLOW + 'Sitemap: https://pagey.example/sitemap.xml\n')
            if path == '/sitemap.xml' and not query:
                return httpx2.Response(200, text='<sitemapindex>' + ''.join(
                    f'<sitemap><loc>https://pagey.example/sitemap.xml?section=products&#38;page={n}</loc></sitemap>'
                    for n in (1, 2)) + '</sitemapindex>')
            if path == '/sitemap.xml':
                n = request.url.params.get('page')
                return httpx2.Response(200, text=f'<urlset><url><loc>https://pagey.example/products/pixel-{n}</loc>'
                                                 f'</url></urlset>')
            if path.startswith('/products/pixel-'):
                return httpx2.Response(200, text=jsonld_page('Google Pixel ' + path[-1], '500.00'),
                                       headers={'content-type': 'text/html'})
            return httpx2.Response(404)
        report = self.refresh(self.web(handler), self.SHOP, mode='catch-up')
        self.assertEqual((report['status'], report['rows'], report['priced'], report['sitemap_files']), ('ok', 2, 2, 3))

    def test_shop_1_and_root_product_urls_are_read(self):
        # Lebanon Stores lists /shop-1/<slug> (its categories share the prefix); Safa lists /product-<slug>-<id>.
        products = {
            '/shop-1/msi-mag-276qe27-27-inch-wqhd-gaming-monitor': (None, jsonld_page('MSI MAG 276QE27', '195.00')),
            '/shop-1/havit-h2002d-gaming-headset-red': (None, jsonld_page('Havit H2002D headset', '37.00')),
            '/product-lg-27up850-w-27-inch-uhd-4k-ips-monitor-1620': (None, jsonld_page('LG 27UP850-W', '290.00')),
            '/shop-1/consoles': (None, '<html>category</html>'),
            '/shop-1/laptops-computers': (None, '<html>category</html>'),
            '/shop-1/laptops-computers/laptops': (None, '<html>category</html>'),
            '/shop-1/.b/havit': (None, '<html>brand</html>'),
            '/product-category-laptops': (None, '<html>category</html>'),
        }
        report = self.refresh(self.web(self.handler(products)), self.SHOP, mode='catch-up')
        self.assertEqual((report['status'], report['rows'], report['priced']), ('ok', 3, 3))
        read = {p for p in self.seen if p in products}
        self.assertEqual(read, {'/shop-1/msi-mag-276qe27-27-inch-wqhd-gaming-monitor',
                                '/shop-1/havit-h2002d-gaming-headset-red',
                                '/product-lg-27up850-w-27-inch-uhd-4k-ips-monitor-1620'})

    def test_no_sitemap_is_skipped(self):
        def handler(request):
            return httpx2.Response(200, text=ALLOW) if request.url.path == '/robots.txt' else httpx2.Response(404)
        report = self.refresh(self.web(handler), self.SHOP, mode='catch-up')
        self.assertEqual((report['status'], report['rows']), ('skipped', 0))
        self.assertFalse((self.dir / 'pagey.json').exists())


class RobotsRateLimitTests(Harness):
    SHOP = Shop('rl', 'RL', 'https://rl.example', platform='shopify', provenance='test')

    def handler(self, robots_answers):
        return shopify_store({'pixel-9': shopify_product('pixel-9', 'Pixel 9', [
            dict(title='Default', price=59900, available=True)], options=('Title',))}, robots=robots_answers)

    def test_a_429_or_5xx_robots_is_rate_limited_and_asked_again_later_not_cached_as_forbidden(self):
        for status in (429, 503):
            web = self.web(self.handler([status]))
            with self.assertRaises(web_mod.FetchError) as ctx:
                web.robots_for('https://rl.example/')
            self.assertEqual(ctx.exception.code, 'RATE_LIMITED')
            with self.assertRaises(web_mod.FetchError):   # not asked again straight away
                web.get('https://rl.example/products.json')
            self.assertEqual(self.seen.count('/robots.txt'), 1)
            self.clock.sleep(web_mod.ROBOTS_RETRY_S + 1)
            self.assertTrue(web.robots_for('https://rl.example/').allows('https://rl.example/products.json'))
            self.assertEqual(self.seen.count('/robots.txt'), 2)
            self.seen.clear()

    def test_the_refresh_retries_robots_and_finishes(self):
        report = self.refresh(self.web(self.handler([429, 503])), self.SHOP, mode='catch-up')
        self.assertEqual((report['status'], report['rows'], report['priced']), ('ok', 1, 1))

    def test_robots_that_stays_refused_is_reported_rate_limited_never_no_index(self):
        web = self.web(self.handler([503] * 50))
        report = self.refresh(web, self.SHOP, mode='catch-up')
        self.assertEqual(report['status'], 'rate_limited')
        search = ShopSearch(web, [self.SHOP], cache_dir=self.dir)
        result = search.search('pixel 9')
        self.assertEqual(result.failures, {'rl': 'RATE_LIMITED'})

    def test_a_404_robots_still_allows_everything(self):
        web = self.web(self.handler([404]))
        self.assertTrue(web.robots_for('https://rl.example/').allows('https://rl.example/anything'))


class OutputTests(Harness):
    def test_one_json_line_per_shop_from_the_command(self):
        shops = [ShopifyTests.SHOP, SitemapShopTests.SHOP,
                 Shop('odd', 'Odd', 'https://odd.example', platform='unknown', provenance='test'),
                 Shop('off', 'Off', 'https://off.example', platform='shopify', provenance='test', enabled=False)]
        handlers = {'shopy.example': ShopifyTests.handler(self, 1),
                    'pagey.example': SitemapShopTests.handler(self, SitemapShopTests.catalogue(self))}

        def route(request):
            return handlers.get(request.url.host, lambda r: httpx2.Response(404))(request)
        lines = []
        booker = mock.MagicMock()   # ledger bookings are covered in test_catalogue_ledger
        booker.finish.return_value = {}
        with mock.patch('app.scout.catalog.shop_dir.load', return_value=shops), \
                mock.patch('app.scout.catalog.CACHE_DIR', self.dir), \
                mock.patch('app.scout.catalog.active_eval_lock', lambda: None), \
                mock.patch('app.scout.catalog.open_ledger', lambda: None), \
                mock.patch('app.scout.catalog.LedgerBooking', lambda *a, **k: booker), \
                mock.patch('app.scout.catalog.catalogue_web', lambda booker: self.web(route, booker=booker)), \
                mock.patch('builtins.print', lambda *a, **k: lines.append(a[0])):
            self.assertEqual(catalog_main(['refresh', '--catch-up']), 0)
        reports = {r['shop_id']: r for r in map(json.loads, lines)}
        self.assertEqual(set(reports), {'shopy', 'pagey', 'odd'})
        for r in reports.values():
            self.assertTrue({'shop_id', 'status', 'rows', 'priced', 'seconds'} <= set(r))
            self.assertEqual(r['mode'], 'catch-up')
        self.assertEqual(reports['odd']['status'], 'skipped')
        self.assertIn('reason', reports['odd'])
        # meta.json, the sitemap index, the products sitemap and three product .js reads; robots.txt is free
        self.assertEqual(reports['shopy']['requests'], 6)
        self.assertEqual(self.file('pagey')['mode'], 'catch-up')

    def test_usage_errors(self):
        with mock.patch('builtins.print'), mock.patch('app.scout.catalog.shop_dir.load', return_value=[]):
            self.assertEqual(catalog_main(['refresh', '--bogus']), 2)
            self.assertEqual(catalog_main(['refresh', 'no_such_shop']), 2)

    def test_catalogue_web_paces_one_request_every_two_seconds(self):
        web = cr.catalogue_web()
        self.assertEqual(web.min_interval_s, 2.0)
        self.assertGreaterEqual(web.per_host_cap, 50_000)


class ElectronicsFilterTests(unittest.TestCase):
    def test_urls(self):
        keep = ['https://s.lb/product/apple-iphone-15-pro-256gb', 'https://s.lb/lenovo-ideapad-slim-3-15iah8.html',
                'https://s.lb/product/samsung-27-inch-odyssey-g5', 'https://s.lb/p/12345',
                'https://s.lb/product/jbl-tune-520bt']
        drop = ['https://s.lb/product/iphone-15-pro-silicone-case', 'https://s.lb/product/hp-laserjet-printer-m110',
                'https://s.lb/product/dyson-v15-detect-vacuum', 'https://s.lb/product/anker-usb-c-charger-20w']
        self.assertEqual([u for u in keep if not cr.is_electronics_url(u)], [])
        self.assertEqual([u for u in drop if cr.is_electronics_url(u)], [])

    def test_a_devices_own_spec_line_does_not_drop_it(self):
        # Seen on Martix (#348): laptops list RAM and SSD, monitors and headsets USB-C, earbuds their battery
        # and charging case. The part or accessory with the same words is still dropped.
        keep = ['https://s.lb/products/lenovo-ideapad-slim-3-15irh10-intel-core-i7-13620h-16gb-ddr5-ram-512gb-ssd',
                'https://s.lb/products/hp-14-ep1063cl-core-3-100u-12gb-512gb-ssd-14-fhd',
                'https://s.lb/products/dell-inspiron-7720-i7-1355u-16gb-1tb-hdd-512gb-nvme',
                'https://s.lb/products/asus-rog-strix-xg259cms-gaming-monitor-usb-c-dp-alt-mode',
                'https://s.lb/products/razer-kraken-v3-x-wired-usb-gaming-headset',
                'https://s.lb/products/hoco-w65-wireless-headphones-45-hour-battery',
                'https://s.lb/products/hyperx-cloud-iii-wired-gaming-headset-memory-foam',
                'https://s.lb/products/anc-true-wireless-earbuds-with-charging-case']
        drop = ['https://s.lb/products/crucial-ddr5-laptop-ram-16gb-4800mhz',
                'https://s.lb/products/lexar-ddr5-so-dimm-16gb-laptop-ram-5600mt-s',
                'https://s.lb/products/kingston-16gb-sodimm-laptop-memory',
                'https://s.lb/products/crucial-p510-1tb-nvme-ssd-for-desktop-laptop',
                'https://s.lb/products/original-cell-battery-dg06xl-for-hp-omen-series',
                'https://s.lb/products/iphone-15-pro-max-battery',
                'https://s.lb/products/sandisk-dual-drive-usb-type-c-128gb-for-smartphones-tablets',
                'https://s.lb/products/ugreen-usb-c-docking-station-dual-4k-display',
                'https://s.lb/products/msi-pro-b650m-p-motherboard-amd-ryzen-ddr5-memory',
                'https://s.lb/products/gaming-laptop-cooling-pad-usb',
                'https://s.lb/products/philips-512gb-usb-3-0-flash-drive',
                'https://s.lb/products/iphone-15-case-with-charging-case',
                'https://s.lb/products/case-charging-case-airpods-pro',
                'https://s.lb/products/samsung-galaxy-s24-ultra-case']
        self.assertEqual([u for u in keep if not cr.is_electronics_url(u)], [])
        self.assertEqual([u for u in drop if cr.is_electronics_url(u)], [])

    def test_product_url_patterns(self):
        product = ['https://www.lebanonstores.com/shop-1/msi-mag-276qe27-27-inch-wqhd-gaming-monitor',
                   'https://www.lebanonstores.com/shop-1/jump-force-ps4',
                   'https://safalb.com/product-lg-27up850-w-27-inch-uhd-4k-ips-monitor-1620',
                   'https://safalb.com/product-wiwu-soundmaster-headset-hp-200-1832/']
        other = ['https://www.lebanonstores.com/shop-1/consoles', 'https://www.lebanonstores.com/shop-1/laptops-computers',
                 'https://www.lebanonstores.com/shop-1/consoles/playstation-5', 'https://www.lebanonstores.com/shop-1/.b/havit',
                 'https://www.lebanonstores.com/shop-by-brand', 'https://safalb.com/subcategory-pos-all-in-one-pc-16',
                 'https://safalb.com/brand-hp-1', 'https://safalb.com/product-category-laptops',
                 'https://s.lb/blog/product-review-iphone-15-2024', 'https://s.lb/shop-2', 'https://s.lb/myshop-1/a-b-c']
        self.assertEqual([u for u in product if not cr.PRODUCT_PATH.search(u)], [])
        self.assertEqual([u for u in other if cr.PRODUCT_PATH.search(u)], [])


if __name__ == '__main__':
    unittest.main()
