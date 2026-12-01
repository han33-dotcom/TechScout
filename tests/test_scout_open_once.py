"""Each URL is opened once per run (#409, failure matrix V1e).

A second ``open`` of a URL already read in the run (by the search's pre-open or an earlier open) returns the
same observation and sends the shop nothing. Two opens of one URL at the same time read it once. ``read`` still
reads a page again. Synthetic shops from test_scout; no network, model or retailer.
"""
from __future__ import annotations

from collections import Counter
import threading
import time
import unittest

import httpx2

from app.scout import web as web_mod
from app.scout.catalog import ShopSearch
from app.scout.evidence import Evidence
from app.scout.tools import Tools
from app.scout.web import SafeWeb

from tests.test_scout import ALPHA, BETA, GAMMA, NOW, PUBLIC, handler
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real var/scout-catalog

PRODUCT = 'https://alpha.example/products/sony-ch520'
PRODUCT_JS = '/products/sony-ch520.js'


class OpenOnceTests(unittest.TestCase):
    def setUp(self):
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)
        self.seen: Counter = Counter()
        lock = threading.Lock()

        def counting(request):
            with lock:
                self.seen[(request.url.host, request.url.path)] += 1
            if request.url.path == PRODUCT_JS:
                time.sleep(0.2)   # long enough for a second open of the same URL to arrive mid-read
            return handler(request)

        w = SafeWeb(transport=httpx2.MockTransport(counting), resolver=lambda h, p: [PUBLIC],
                    sleep=lambda s: None, min_interval_s=0, wall_clock=lambda: NOW)
        self.evidence = Evidence()
        self.tools = Tools(w, ShopSearch(w, [ALPHA, BETA, GAMMA]), self.evidence)

    def requests(self) -> Counter:
        """Requests other than robots.txt, by (host, path)."""
        return Counter({k: v for k, v in self.seen.items() if k[1] != '/robots.txt'})

    def open(self, url: str) -> dict:
        out = self.tools.run_one(dict(tool='open', url=url))['result']
        self.assertNotIn('error', out, out)
        return out

    def test_a_second_open_of_a_product_sends_nothing_and_returns_the_same_observation(self):
        first = self.open(PRODUCT)
        before = self.requests()
        self.assertEqual(before[('alpha.example', PRODUCT_JS)], 1)
        second = self.open(PRODUCT)
        self.assertEqual(self.requests(), before)   # nothing was requested again
        self.assertEqual((second['obs'], second['kind']), (first['obs'], 'product'))
        self.assertEqual(second['variants'], first['variants'])
        self.assertIn('nothing was requested again', second['note'])
        self.assertNotIn('note', first)
        self.assertEqual(len(self.evidence.products()), 1)   # no second observation of the same product

    def test_a_product_the_search_pre_opened_is_not_read_again(self):
        found = self.tools.run_one(dict(tool='search', query='sony wh-ch520'))['result']
        pre = next(d for d in found['details'] if d['url'].split('?')[0] == PRODUCT)
        before = self.requests()
        self.assertEqual(before[('alpha.example', PRODUCT_JS)], 1)
        again = self.open(PRODUCT)
        self.assertEqual(self.requests(), before)
        self.assertEqual(again['obs'], pre['obs'])

    def test_a_query_string_does_not_make_a_new_read(self):
        first = self.open(PRODUCT)
        before = self.requests()
        second = self.open(PRODUCT + '?variant=11')
        self.assertEqual(self.requests(), before)
        self.assertEqual(second['obs'], first['obs'])

    def test_two_opens_of_one_url_at_the_same_time_read_it_once(self):
        results = self.tools.run_many([dict(tool='open', url=PRODUCT), dict(tool='open', url=PRODUCT)])
        obs = [r['result'].get('obs') for r in results]
        self.assertEqual(obs[0], obs[1])
        self.assertTrue(obs[0].startswith('P'))
        self.assertEqual(self.requests()[('alpha.example', PRODUCT_JS)], 1)
        self.assertEqual(len(self.evidence.products()), 1)

    def test_a_page_without_product_data_is_read_once_and_keeps_its_text(self):
        first = self.open('https://alpha.example/')
        before = self.requests()
        second = self.open('https://alpha.example/')
        self.assertEqual(self.requests(), before)
        self.assertEqual((second['obs'], second['kind']), (first['obs'], 'page'))
        self.assertTrue(second['obs'].startswith('T'))
        self.assertEqual((second['title'], second['url'], second['text']), (first['title'], first['url'], first['text']))
        self.assertIn('read the text', second['note'])

    def test_other_urls_are_still_read(self):
        self.open(PRODUCT)
        ipad = self.open('https://gamma.example/p/ipad')
        self.assertEqual(self.requests()[('gamma.example', '/p/ipad')], 1)
        self.assertEqual(len(self.evidence.products()), 2)
        self.assertNotEqual(ipad['obs'], 'P1')

    def test_read_still_reads_a_page_again(self):
        self.open('https://alpha.example/')
        out = self.tools.run_one(dict(tool='read', url='https://alpha.example/'))['result']
        self.assertNotIn('error', out, out)
        self.assertEqual(self.requests()[('alpha.example', '/')], 2)


if __name__ == '__main__':
    unittest.main()
