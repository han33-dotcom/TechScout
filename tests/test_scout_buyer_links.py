"""One page of a seller outside the shop directory can be opened, once (#368).

``Tools.allow_link`` admits exactly that page: its robots.txt and the page are requested once under the same rules as
every shop, and nothing else on that site is. Synthetic sellers; no network, model or retailer.
"""
from __future__ import annotations

import threading
import unittest

import httpx2

from app.reading import safe_web as web_mod
from app.catalogue.search import ShopSearch
from app.engine.evidence import Evidence
from app.engine.links import ascii_host, link_key, page_key
from app.shops.directory import Shop
from app.engine.tools import Tools
from app.reading.safe_web import FetchError, SafeWeb

from tests.test_scout import ALPHA, NOW, PUBLIC, handler as directory_handler
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real var/scout-catalog
from tests.test_scout_catalog_refresh import jsonld_page

SELLER = 'https://seller.example/p/ch520'
SWITCHED_OFF = Shop('off_shop', 'Off Shop', 'https://off.example', platform='blocked', provenance='test', enabled=False,
                    notes='HTTP 403 to automated reads (test).')
ON_TRIAL = Shop('new_shop', 'New Shop', 'https://trial.example', platform='html', provenance='test', trial=True)


def outside_handler(request: httpx2.Request) -> httpx2.Response:
    host, path = request.url.host, request.url.path
    html = {'content-type': 'text/html'}
    if host == 'seller.example':
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        if path == '/p/ch520':
            return httpx2.Response(200, text=jsonld_page('Sony WH-CH520 Wireless Headphones Black', '30.00'),
                                   headers=html)
        if path == '/p/plain':
            return httpx2.Response(200, text='<html><head><title>Sony WH-CH520</title></head><body><h1>Sony WH-CH520'
                                             '</h1><p>Price: $35</p></body></html>', headers=html)
        if path == '/blog/best-headphones':
            return httpx2.Response(200, text='<html><head><title>Our blog</title></head><body><p>We love music and '
                                             'headphones of every kind.</p></body></html>', headers=html)
        return httpx2.Response(200, text='<html><body>another page</body></html>', headers=html)
    if host == 'oc.example':   # an OpenCart-style shop: pages are routed by query string
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        query = request.url.query.decode() if isinstance(request.url.query, bytes) else str(request.url.query)
        if 'product_id=42' in query:
            return httpx2.Response(200, text=jsonld_page('Sony WH-CH520 Wireless Headphones', '30.00'), headers=html)
        if 'product_id=43' in query:
            return httpx2.Response(200, text=jsonld_page('Sony WH-1000XM5 Wireless Headphones', '350.00'), headers=html)
        return httpx2.Response(200, text='<html><body>About us</body></html>', headers=html)
    if host == 'moved.example':   # a same-host redirect into a path robots.txt disallows
        if path == '/robots.txt':
            return httpx2.Response(200, text='User-agent: *\nDisallow: /search\n')
        return httpx2.Response(301, headers={'location': 'https://moved.example/search?q=ch520'})
    if host == 'login.example':   # a product link that sends the visitor to a sign-in page
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(302, headers={'location': 'https://login.example/account/login'})
    if host == 'sho.rt':   # a shortener that sends the visitor to a plain-http page elsewhere
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(301, headers={'location': 'http://seller.example/p/ch520'})
    if host == 'flaky.example':
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(503, text='down')
    if host == 'redir.example':
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(302, headers={'location': 'https://www.redir.example' + path})
    if host == 'guarded.example':
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(202, text='<meta http-equiv="refresh" content="0;/.well-known/sgcaptcha/">', headers=html)
    return directory_handler(request)


class OutsideLinkTests(unittest.TestCase):
    def setUp(self):
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)
        self.seen: list[tuple[str, str]] = []
        lock = threading.Lock()

        def wire(request):
            with lock:
                self.seen.append((request.url.host, request.url.path))
            return outside_handler(request)

        def resolver(host, port):
            if host[0].isdigit() or ':' in host:
                return [host]   # an IP literal resolves to itself
            return ['10.0.0.5'] if host in ('www.redir.example', 'inside.example') else [PUBLIC]
        web = SafeWeb(transport=httpx2.MockTransport(wire), resolver=resolver, sleep=lambda s: None,
                      min_interval_s=0, wall_clock=lambda: NOW)
        self.tools = Tools(web, ShopSearch(web, [ALPHA, SWITCHED_OFF, ON_TRIAL]), Evidence())

    def paths(self, host):
        return [p for h, p in self.seen if h == host]

    def open_link(self, url):
        self.tools.allow_link(url)
        return self.tools.open(url)

    def refused(self, url, code, *, allow=False):
        with self.assertRaises(FetchError) as ctx:
            (self.open_link if allow else self.tools.open)(url)
        self.assertEqual(ctx.exception.code, code, url)

    def test_only_the_admitted_page_is_read_and_only_once(self):
        first = self.open_link(SELLER)
        self.assertEqual((first['kind'], first['shop_id']), ('product', 'seller.example'))
        # The same page in another spelling is this turn's read; another query string or page is another page.
        for same in (SELLER, 'https://SELLER.example/p/ch520', 'http://seller.example/p/ch520', SELLER + '#reviews'):
            self.assertEqual(self.tools.open(same)['obs'], first['obs'], same)
        for other in (SELLER + '?variant=2', 'https://seller.example/p/other', 'https://elsewhere.example/p'):
            self.refused(other, 'OUT_OF_DIRECTORY')
        self.assertEqual(self.paths('seller.example'), ['/robots.txt', '/p/ch520'])

    def test_a_page_that_could_not_be_read_is_not_asked_again(self):
        for url, code, host in (('https://flaky.example/p/ch520', 'HTTP_5XX', 'flaky.example'),
                                ('https://guarded.example/p/ch520', 'BOT_CHALLENGE', 'guarded.example')):
            self.refused(url, code, allow=True)
            self.refused(url, 'OUT_OF_DIRECTORY')
            self.assertEqual(self.paths(host), ['/robots.txt', '/p/ch520'])

    def test_two_pages_told_apart_by_their_query_are_each_read_once(self):
        link = 'https://oc.example/index.php?route=product/product&product_id='
        self.assertNotEqual(self.open_link(link + '42')['obs'], self.open_link(link + '43')['obs'])
        self.assertEqual(self.paths('oc.example'), ['/robots.txt', '/index.php', '/index.php'])

    def test_a_redirect_is_followed_only_where_reading_is_allowed(self):
        self.refused('https://moved.example/p/old-ch520', 'ROBOTS', allow=True)       # into a disallowed path
        self.refused('https://login.example/p/ch520', 'DENIED_PATH', allow=True)      # to a sign-in page
        self.refused('https://sho.rt/3abc', 'OFF_SITE', allow=True)                   # to another website
        self.assertEqual(self.paths('login.example'), ['/robots.txt', '/p/ch520'])    # never /account/login
        self.assertEqual(self.paths('seller.example'), [])

    def test_attack_an_admitted_link_cannot_reach_an_internal_address(self):
        for url in ('https://127.0.0.1/status', 'https://169.254.169.254/latest/meta-data/', 'https://[::1]/',
                    'https://inside.example/p', 'https://redir.example/p'):   # the last one redirects to 10.0.0.5
            with self.assertRaises(FetchError, msg=url) as ctx:
                self.open_link(url)
            self.assertIn(ctx.exception.code, ('ROBOTS', 'NOT_PUBLIC'), url)
        self.assertEqual({h for h, _ in self.seen}, {'redir.example'})   # nothing reached an internal host

    def test_a_directory_shop_that_is_not_live_is_never_read_as_an_outside_seller(self):
        for url in ('https://off.example/products/ch520', 'https://off.example./products/ch520',
                    'https://trial.example/p/ch520'):
            self.refused(url, 'SHOP_DISABLED', allow=True)
        self.assertEqual(self.seen, [])


class AddressTests(unittest.TestCase):
    def test_one_form_for_one_page(self):
        self.assertEqual(ascii_host('straße.example'), 'xn--strae-oqa.example')   # as the HTTP client encodes it
        self.assertEqual(ascii_host('Shop。Example.'), 'shop.example')
        self.assertEqual(link_key('http://Shop.Example:443/a/../p/x?v=1#top'), 'https://shop.example/p/x?v=1')
        self.assertIsNone(link_key('https:///nothing'))
        self.assertEqual(page_key('https://Seller.Example/p/ch520?variant=2#top'), 'https://seller.example/p/ch520')


if __name__ == '__main__':
    unittest.main()
