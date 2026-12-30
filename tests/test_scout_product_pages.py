"""Reading one product from a shop page (app/scout/storefronts.py), and two search rules found in review.

A page that also lists related products must give its main product or none, never another product's price (#306).
Synthetic pages only (made-up "Scout" and "Lumen" models on gamma.example); offline.
"""
from decimal import Decimal
import json
from pathlib import Path
import time
from types import SimpleNamespace
import unittest
from unittest import mock

import httpx2

from app.scout import catalog
from app.scout.evidence import contains_quote
from app.scout.pages import snippets
from app.scout.storefronts import _woo_variant, product_from_html
from app.scout.web import FetchError, SafeWeb
from tests.test_scout import ALPHA, BETA, GAMMA, NOW, PUBLIC, web
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real var/scout-catalog (#326)

FIXTURES = Path(__file__).resolve().parent / 'fixtures' / 'scout-probes'
URL = 'https://gamma.example/p/scout-x-256gb'


def ld(obj) -> str:
    return '<script type="application/ld+json">' + json.dumps(obj) + '</script>'


def offer(price, url=None, sku=None, **extra):
    o = {'@type': 'Offer', 'price': price, 'priceCurrency': 'USD', 'availability': 'https://schema.org/InStock'}
    if url:
        o['url'] = url
    if sku:
        o['sku'] = sku
    o.update(extra)
    return o


def product(name, price, url=None, sku=None, **extra):
    p = {'@context': 'https://schema.org', '@type': 'Product', 'name': name, 'offers': offer(price, url, sku)}
    if url:
        p['url'] = url
    if sku:
        p['sku'] = sku
    p.update(extra)
    return p


def html_page(body: str, url: str = URL, title: str = 'Scout X 256GB - Gamma', head: str = ''):
    html = f'<!doctype html><html><head><title>{title}</title>{head}</head><body>{body}</body></html>'
    return SimpleNamespace(text=lambda: html, final_url=url, sha256='h' * 64, observed_at=NOW)


def parse(page):
    return product_from_html(page, GAMMA)[0]


class MainProductTests(unittest.TestCase):
    def test_related_product_on_the_same_site_is_not_merged(self):
        body = ld(product('Scout X 256GB', '640.00', URL, 'SX-256')) + \
            ld(product('Scout X Lite 128GB', '389.00', 'https://gamma.example/p/scout-x-lite', 'SXL-128'))
        p = parse(html_page(body))
        self.assertEqual([(v.title, v.price) for v in p.variants], [('Scout X 256GB', Decimal('640.00'))])

    def test_main_product_by_canonical_or_og_url(self):
        body = ld(product('Scout X 256GB', '640.00', 'https://www.gamma.example/p/scout-x-256gb/', 'SX-256')) + \
            ld(product('Scout X Lite 128GB', '389.00', 'https://gamma.example/p/scout-x-lite', 'SXL-128'))
        canonical = '<link rel="canonical" href="https://gamma.example/p/scout-x-256gb">'
        p = parse(html_page(body, url=URL + '?utm_source=x', title='Gamma', head=canonical))
        self.assertEqual([v.sku for v in p.variants], ['SX-256'])
        og = '<meta property="og:url" content="https://gamma.example/p/scout-x-256gb">'
        p = parse(html_page(body, url='https://gamma.example/item?id=7', title='Gamma', head=og))
        self.assertEqual([v.sku for v in p.variants], ['SX-256'])

    def test_main_product_by_page_title_when_blocks_have_no_url(self):
        body = ld(product('Scout X 256GB', '640.00', sku='SX-256')) + \
            ld(product('Scout X Lite 128GB', '389.00', sku='SXL-128'))
        p = parse(html_page(body, url='https://gamma.example/item?id=7', title='Scout X 256GB | Gamma'))
        self.assertEqual([v.sku for v in p.variants], ['SX-256'])

    def test_page_without_a_clear_main_product_yields_none(self):
        body = ld(product('Scout X 256GB', '640.00', 'https://gamma.example/p/a', 'A')) + \
            ld(product('Scout X Pro 256GB', '899.00', 'https://gamma.example/p/b', 'B'))
        product_, parsed = product_from_html(html_page(body, url='https://gamma.example/c/phones', title='Phones'),
                                             GAMMA)
        self.assertIsNone(product_)
        self.assertIsNotNone(parsed)

    def test_offer_on_another_site_is_dropped(self):
        item = product('Scout X 256GB', '640.00', URL, 'SX-256')
        item['offers'] = [offer('640.00', URL, 'SX-256'), offer('599.00', 'https://partner.example/scout-x', 'P')]
        p = parse(html_page(ld(item)))
        self.assertEqual([v.sku for v in p.variants], ['SX-256'])
        lone = product('Scout X 256GB', '599.00', 'https://partner.example/scout-x', 'P')
        self.assertIsNone(parse(html_page(ld(lone))))

    def test_subdomain_and_relative_offer_urls_are_the_same_site(self):
        item = product('Scout X 256GB', '640.00', URL, 'SX-256')
        item['offers'] = [offer('640.00', '/p/scout-x-256gb', 'SX-256'),
                          offer('640.00', 'https://shop.gamma.example/p/scout-x-256gb', 'SX-256B')]
        self.assertEqual([v.sku for v in parse(html_page(ld(item))).variants], ['SX-256', 'SX-256B'])

    def test_product_group_keeps_all_variants(self):
        group = {'@context': 'https://schema.org', '@type': 'ProductGroup', 'name': 'Scout X', 'url': URL,
                 'productGroupID': 'SX',
                 'hasVariant': [product('Scout X 128GB', '540.00', sku='SX-128'),
                                product('Scout X 256GB', '640.00', sku='SX-256'),
                                product('Scout X 512GB', '760.00', sku='SX-512')]}
        related = product('Scout Buds', '59.00', 'https://gamma.example/p/scout-buds', 'SB')
        p = parse(html_page(ld(group) + ld(related), title='Scout X - Gamma'))
        self.assertEqual([v.sku for v in p.variants], ['SX-128', 'SX-256', 'SX-512'])

    def test_variants_published_as_separate_blocks_stay_together(self):
        blocks = [product(f'Scout X {gb}GB', price, sku=f'SX-{gb}', isVariantOf={'@id': URL + '#group'})
                  for gb, price in (('128', '540.00'), ('256', '640.00'))]
        p = parse(html_page(''.join(ld(b) for b in blocks), title='Scout X - Gamma'))
        self.assertEqual([v.sku for v in p.variants], ['SX-128', 'SX-256'])

    def test_duplicate_blocks_for_the_main_product_merge(self):
        body = ld(product('Scout X 256GB', '640.00', URL, 'SX-256')) + ld(product('Scout X 256GB', '640.00', URL))
        p = parse(html_page(body))
        self.assertEqual([v.price for v in p.variants], [Decimal('640.00'), Decimal('640.00')])
        twice = ld(product('Scout X 256GB', '640.00', sku='SX-256')) + ld(product('Scout X 256GB', '640.00'))
        p = parse(html_page(twice, url='https://gamma.example/item?id=7', title='Gamma'))
        self.assertEqual(len(p.variants), 2)

    def test_single_product_page_unchanged(self):
        p = parse(html_page(ld(product('Scout X 256GB', '640.00', sku='SX-256')), title='Gamma'))
        self.assertEqual([(v.sku, v.price) for v in p.variants], [('SX-256', Decimal('640.00'))])
        self.assertEqual(p.source, 'schema_org_jsonld')


def fixture(name: str, url: str):
    html = (FIXTURES / name).read_text(encoding='utf-8')
    return SimpleNamespace(text=lambda: html, final_url=url, sha256='p' * 64, observed_at=NOW)


class PageProbeTests(unittest.TestCase):
    def test_related_product_linking_to_another_site_is_dropped(self):
        product, _ = product_from_html(fixture('related-products.html', 'https://gamma.example/p/lumen-phone-x-256gb'), GAMMA)
        self.assertIsNotNone(product)
        self.assertEqual([(v.title, v.price) for v in product.variants], [('Lumen Phone X 256GB', Decimal('640.00'))])
        self.assertTrue(all(not v.url or v.url.startswith('https://gamma.example/') for v in product.variants))

    def test_item_list_page_is_not_one_product(self):
        # A category page has no main product, so it must not yield a product that could be an
        # exact match. #306 may express this another way (for example an "unclear page" flag that
        # keeps every card out of "exact"), but no variant of a listed item may stand as the page's offer.
        product, _ = product_from_html(fixture('item-list.html', 'https://gamma.example/c/phones'), GAMMA)
        self.assertIsNone(product)


class ReaderRegressionTests(unittest.TestCase):
    def test_woocommerce_backorder_is_not_in_stock(self):
        v = _woo_variant(dict(id=1, name='X', prices=dict(price='100', currency_code='USD', currency_minor_unit=0),
                              is_in_stock=True, stock_availability={'text': 'Available on backorder',
                                                                    'class': 'available-on-backorder'}), {})
        self.assertIsNone(v.available)

    def test_snippet_quotes_match_the_capture(self):
        text = 'Delivery (less than 15kg):\nInside Beirut: 3$\nOutside Beirut: 5$'
        quote = snippets(text, ['Outside'])[0]['text'][-35:]
        self.assertTrue(contains_quote(text, quote))

    def test_off_site_redirects_and_hidden_cart_paths_are_refused(self):
        def handler(request):
            if request.url.path == '/robots.txt':
                return httpx2.Response(404)
            if request.url.path == '/moved':
                return httpx2.Response(302, headers={'location': 'https://other.example/products/x'})
            return httpx2.Response(200, text='ok', headers={'content-type': 'text/html'})
        w = SafeWeb(transport=httpx2.MockTransport(handler), resolver=lambda h, p: [PUBLIC], sleep=lambda s: None,
                    min_interval_s=0)
        with self.assertRaises(FetchError) as ctx:
            w.get('https://alpha.example/moved')
        self.assertEqual(ctx.exception.code, 'OFF_SITE')
        for url in ('https://alpha.example/%2563art', 'https://alpha.example/a/../cart',
                    'https://alpha.example/?add-to-cart=12', 'https://alpha.example/shop?wc-ajax=add_to_cart',
                    'https://alpha.example/x%2fcart'):
            with self.assertRaises(FetchError, msg=url):
                w.get(url)


class PreparedIndexTests(unittest.TestCase):
    """Found by the held-out run: whole-index scoring in Python stalled parallel searches."""

    def test_prepared_index_ranks_like_the_plain_score(self):
        rows = [dict(title='Silicone Case for Samsung Galaxy S24 Ultra', url='u1'),
                dict(title='Samsung Galaxy S24 Ultra 12GB 256GB', url='u2', skus=['SM-S928B']),
                dict(title='Logitech H390 USB Computer Headset', url='u3'),
                dict(title='Apple iPad A16 11 inch 128GB Blue', url='u4')] * 50
        index = catalog.PreparedIndex(rows)
        for query in ('galaxy s24 ultra', 'logitech h390 usb', 'sm s928b', 'ipad a16 128gb'):
            fast = index.best(query, 3)
            plain = sorted(rows, key=lambda r: -catalog.score(query, r['title'], ' '.join(r.get('skus') or [])))
            self.assertEqual(fast[0][1]['url'], plain[0]['url'], query)
        self.assertEqual(index.best('nothing matches this', 3), [])


class SlowShopTests(unittest.TestCase):
    def test_a_slow_shop_is_dropped_not_waited_for(self):
        search = catalog.ShopSearch(web(), [ALPHA, BETA])
        real = search._one

        def slow(shop, *args):
            if shop.shop_id == 'beta':
                time.sleep(2)
            return real(shop, *args)
        search._one = slow
        started = time.monotonic()
        with mock.patch.object(catalog, 'SEARCH_SECONDS', 0.5):
            report = search.search('sony wh-ch520')
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual(report.failures.get('beta'), 'SLOW')
        self.assertTrue(any(h.shop_id == 'alpha' for h in report.hits))


if __name__ == '__main__':
    unittest.main()
