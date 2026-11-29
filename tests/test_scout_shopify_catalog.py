"""Reading Shopify shops through the agent interface they publish (UCP catalog over MCP). Offline.

Shopify shops ask agents to use /api/ucp/mcp and throttle them on the storefront's own JSON endpoints.
The scout sends one read-only ``search_catalog`` call per shop and query; the answer carries each
variant's price, stock, SKU and options, so opening a product needs no second request. Synthetic shop
and answers; no network, no model calls.
"""
from decimal import Decimal
import json
import unittest

import httpx2

from app.scout.catalog import ShopSearch
from app.scout.evidence import Evidence
from app.scout.storefronts import ShopifyCatalog
from app.scout.tools import Tools
from app.scout.verify import check_offers
from app.scout.web import FetchError, SafeWeb
from tests.test_scout import isolate_catalogue_cache as setUpModule  # no real var/scout-catalog (#326)
from tests.test_scout import ALPHA, NOW, PUBLIC, claim, final, handler

PRODUCT = dict(
    id='gid://shopify/Product/1', title='Sony WH-CH520 Wireless Headphones', handle='sony-ch520',
    url='https://alpha.example/products/sony-ch520', description=dict(html='<p>Wireless on-ear headphones.</p>'),
    price_range=dict(min=dict(amount=3900, currency='USD'), max=dict(amount=4200, currency='USD')), tags=['Headphones'],
    variants=[
        dict(id='gid://shopify/ProductVariant/11', sku='CH520-B', title='Black / Brand New',
             price=dict(amount=4200, currency='USD'), availability=dict(available=True),
             options=[dict(name='Color', label='Black'), dict(name='Product Condition', label='Brand New')],
             checkout_url='https://alpha.example/cart/11:1'),
        dict(id='gid://shopify/ProductVariant/12', sku='CH520-W', title='White / Brand New',
             price=dict(amount=3900, currency='USD'), list_price=dict(amount=4500, currency='USD'),
             availability=dict(available=False),
             options=[dict(name='Color', label='White'), dict(name='Product Condition', label='Brand New')])])
ELSEWHERE = dict(PRODUCT, id='gid://shopify/Product/2', url='https://other.example/products/sony-ch520')


class CatalogShop:
    """A synthetic Shopify shop: answers the agent interface, and counts every request it receives."""

    def __init__(self, products=(PRODUCT,), status=200, offered=True):
        self.products, self.status, self.offered = list(products), status, offered
        self.calls, self.paths = [], []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.paths.append((request.method, request.url.path))
        if request.url.path == '/api/ucp/mcp':
            if not self.offered:
                return httpx2.Response(404, text='not found')
            if self.status != 200:
                return httpx2.Response(self.status, json=dict(jsonrpc='2.0', id=1, error=dict(code=-32000, message='no')))
            body = json.loads(request.content)
            self.calls.append(body)
            answer = dict(ucp=dict(version='2026-08-25', status='success'), products=self.products,
                          pagination=dict(has_next_page=False), messages=[])
            return httpx2.Response(200, json=dict(jsonrpc='2.0', id=body['id'], result=dict(
                content=[dict(type='text', text=json.dumps(answer))], isError=False)))
        return handler(request)

    def web(self) -> SafeWeb:
        return SafeWeb(transport=httpx2.MockTransport(self), resolver=lambda h, p: [PUBLIC], sleep=lambda s: None,
                       min_interval_s=0, wall_clock=lambda: NOW)

    def sent(self, path):
        return [p for p in self.paths if p[1] == path]


class CatalogReaderTests(unittest.TestCase):
    def test_one_search_returns_products_with_variant_price_stock_and_condition(self):
        shop = CatalogShop()
        hits, products = ShopifyCatalog(shop.web(), ALPHA, profile_url='https://profile.example/p.json').search('sony wh-ch520')
        self.assertEqual([(h.url, h.price, h.available, h.via) for h in hits],
                         [('https://alpha.example/products/sony-ch520', Decimal('39.00'), True, 'shopify_catalog')])
        black, white = products[0].variants
        self.assertEqual((black.variant_id, black.price, black.currency, black.available, black.sku, black.condition),
                         ('11', Decimal('42.00'), 'USD', True, 'CH520-B', 'Brand New'))   # 4200 minor units
        self.assertEqual((white.price, white.compare_at, white.available), (Decimal('39.00'), Decimal('45.00'), False))
        self.assertEqual(black.url, 'https://alpha.example/products/sony-ch520?variant=11')
        self.assertEqual(products[0].description, 'Wireless on-ear headphones.')
        # The call names our profile and asks only for the catalog search.
        call = shop.calls[0]
        self.assertEqual((call['method'], call['params']['name']), ('tools/call', 'search_catalog'))
        self.assertEqual(call['params']['arguments']['meta']['ucp-agent']['profile'], 'https://profile.example/p.json')

    def test_a_listing_on_another_site_is_not_this_shops_offer(self):
        shop = CatalogShop(products=[ELSEWHERE, PRODUCT])
        hits, products = ShopifyCatalog(shop.web(), ALPHA).search('sony wh-ch520')
        self.assertEqual([p.url for p in products], ['https://alpha.example/products/sony-ch520'])
        self.assertEqual(len(hits), 1)

    def test_the_shops_own_www_address_is_accepted(self):
        shop = CatalogShop(products=[dict(PRODUCT, url='https://www.alpha.example/products/sony-ch520')])
        hits, _ = ShopifyCatalog(shop.web(), ALPHA).search('sony wh-ch520')
        self.assertEqual([h.url for h in hits], ['https://www.alpha.example/products/sony-ch520'])

    def test_search_then_open_costs_one_request_and_gives_a_verified_offer(self):
        shop = CatalogShop()
        w = shop.web()
        search = ShopSearch(w, [ALPHA])
        evidence = Evidence()
        tools = Tools(w, search, evidence)
        tools.attach_terms = False
        found = tools.run_one(dict(tool='search', query='sony wh-ch520'))['result']
        self.assertTrue(found['hits'])
        before = w.requests
        opened = tools.run_one(dict(tool='open', url='https://alpha.example/products/sony-ch520'))['result']
        self.assertEqual(w.requests, before)                    # nothing more was asked of the shop
        self.assertEqual(shop.sent('/search/suggest.json'), [])  # the storefront's own endpoints were not used
        self.assertEqual(shop.sent('/products/sony-ch520.js'), [])
        offer = check_offers(final([claim(opened['obs'])]), evidence, {'alpha': ALPHA},
                             dict(text='New black Sony WH-CH520'))[0]
        self.assertEqual((offer.price, offer.in_stock, offer.condition, offer.complete),
                         (Decimal('42.00'), True, 'new', True))
        self.assertIn('search_catalog', offer.evidence[0]['read'])

    def test_a_pasted_product_link_is_read_through_the_catalog(self):
        shop = CatalogShop()
        w = shop.web()
        tools = Tools(w, ShopSearch(w, [ALPHA]), Evidence())
        tools.attach_terms = False
        opened = tools.run_one(dict(tool='open', url='https://alpha.example/products/sony-ch520?variant=11'))['result']
        self.assertEqual(opened['kind'], 'product')
        self.assertEqual(shop.calls[0]['params']['arguments']['catalog']['query'], 'sony ch520')
        self.assertEqual(shop.sent('/products/sony-ch520.js'), [])

    def test_a_shop_without_the_interface_is_read_the_old_way(self):
        shop = CatalogShop(offered=False)
        report = ShopSearch(shop.web(), [ALPHA]).search('sony wh-ch520')
        self.assertEqual([h.via for h in report.hits], ['shopify_suggest'])
        self.assertEqual(report.products, ())

    def test_a_shop_that_says_slow_down_is_not_asked_another_way(self):
        from app.scout import web as web_module
        self.addCleanup(web_module._SLOWED.clear)
        shop = CatalogShop(status=429)
        report = ShopSearch(shop.web(), [ALPHA]).search('sony wh-ch520')
        self.assertEqual((report.hits, report.failures), ([], {'alpha': 'RATE_LIMITED'}))
        self.assertEqual(shop.sent('/search/suggest.json'), [])


class ReadOnlyCallTests(unittest.TestCase):
    def setUp(self):
        self.shop = CatalogShop()
        self.web = self.shop.web()

    def test_only_read_only_catalog_tools_can_be_called(self):
        for tool in ('create_cart', 'update_cart', 'create_checkout', 'complete_checkout', 'get_order', 'ask_business'):
            with self.assertRaises(FetchError) as caught:
                self.web.catalog_call('https://alpha.example/api/ucp/mcp', 'tools/call', dict(name=tool, arguments={}))
            self.assertEqual(caught.exception.code, 'DENIED', tool)
        with self.assertRaises(FetchError) as caught:
            self.web.catalog_call('https://alpha.example/api/ucp/mcp', 'resources/read', {})
        self.assertEqual(caught.exception.code, 'DENIED')
        self.assertEqual(self.shop.sent('/api/ucp/mcp'), [])   # nothing was sent

    def test_no_other_address_accepts_a_call(self):
        for url in ('https://alpha.example/cart', 'https://alpha.example/api/ucp/mcp/extra', 'http://alpha.example/api/ucp/mcp'):
            with self.assertRaises(FetchError) as caught:
                self.web.catalog_call(url, 'tools/list')
            self.assertIn(caught.exception.code, ('BAD_URL', 'DENIED', 'DENIED_PATH'), url)
        self.assertEqual([p for p in self.shop.paths if p[0] == 'POST'], [])


if __name__ == '__main__':
    unittest.main()
