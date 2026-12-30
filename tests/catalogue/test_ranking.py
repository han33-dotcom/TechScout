"""Search ranking, local catalog search and the "slow down" memory of the scout. Offline: no network.

- Rare words decide a match (word weights), so a product no shop lists does not return unrelated items.
- A shop with a local catalog is searched without any request; a shop with no index is reported, not
  counted as searched.
- A shop that answers HTTP 429 twice is left alone for a while.
"""
from datetime import timedelta
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import httpx2

from app.reading import safe_web as web_module
from app.catalogue.search import PreparedIndex, ShopSearch, WordWeights, score, tokens
from app.shops.directory import Shop
from app.reading.safe_web import FetchError, SafeWeb
from tests.helpers.shops import isolate_catalogue_cache as setUpModule  # no real var/scout-catalog (#326)
from tests.helpers.shops import ALPHA, NOW, PUBLIC, web

ROWS = [dict(title=t, url=f'https://alpha.example/products/{n}', price_min=p, currency='USD', available=True,
             variant_titles=[], skus=s)
        for n, (t, p, s) in enumerate([
            ('Apple AirPods Pro 2 (USB-C)', '195.00', ['MTJV3ZM/A']),
            ('Segway GoKart Pro 2', '900.00', []),
            ('Samsung Odyssey G5 27 inch Gaming Monitor', '250.00', ['LS27CG552EMXUE']),
            ('Dell Latitude 5440 Laptop', '700.00', []),
            ('Dell Inspiron 15 Laptop', '650.00', []),
            ('Dell 65W USB-C Charger for Latitude', '30.00', []),
            ('Modelling Dough Accessory Kit Pro', '12.00', []),
            ('Anker USB-C Cable 2 m', '9.00', []),
            ('Samsung Galaxy Buds 2 Pro', '120.00', []),
            ('HP Pavilion Pro 15 Laptop', '800.00', [])])]


class RankingTests(unittest.TestCase):
    def setUp(self):
        self.index = PreparedIndex(ROWS)
        self.weights = WordWeights([self.index])

    def test_words_containing_a_partial_code(self):
        self.assertEqual(self.index.containing('ls27cg55'), ['ls27cg552emxue'])
        self.assertEqual(self.index.containing('zzzz'), [])
        whole = self.index.containing('airpods')
        self.assertEqual(whole, ['airpods'])   # first hit, exact word, no neighbour picked up

    def test_a_partial_model_code_finds_the_product_through_its_sku(self):
        top = self.index.best('LS27CG55', 3, self.weights)
        self.assertEqual(top[0][1]['title'], 'Samsung Odyssey G5 27 inch Gaming Monitor')

    def test_rare_words_decide_the_match(self):
        plain = {r['title']: s for s, r in self.index.best('AirPods Pro 2', 5)}
        weighted = {r['title']: s for s, r in self.index.best('AirPods Pro 2', 5, self.weights)}
        self.assertAlmostEqual(weighted['Apple AirPods Pro 2 (USB-C)'], 1.0)
        # "Pro" and "2" are everywhere in a catalog; on their own they count for less than before.
        self.assertGreater(plain['Segway GoKart Pro 2'], 0.6)
        self.assertLess(weighted['Segway GoKart Pro 2'], plain['Segway GoKart Pro 2'] - 0.1)

    def test_a_product_no_shop_lists_has_no_strong_match(self):
        strong = [r['title'] for s, r in self.index.best('Dell P2422H', 5, self.weights) if s >= 0.5]
        self.assertEqual(strong, [])

    def test_a_plus_model_is_found_however_the_shop_writes_it(self):
        titles = ['Samsung Galaxy S25 Edge', 'Samsung Galaxy S25+', 'Samsung Galaxy S25', 'Samsung Galaxy S25 Plus 256GB']
        index = PreparedIndex([dict(title=t, url=f'https://alpha.example/{n}') for n, t in enumerate(titles)])
        for query in ('Galaxy S25+', 'galaxy s25 plus', 'S25Plus'):
            with self.subTest(query):
                self.assertEqual({r['title'] for _, r in index.best(query, 2)}, {titles[1], titles[3]})
        self.assertEqual(index.best('Galaxy S25', 1)[0][1]['title'], titles[2])

    def test_a_plus_between_memory_and_storage_is_not_a_model(self):
        for text, words in (('Pro+ 5G', ['pro', 'plus', '5g']), ('S25+ 256GB', ['s25', 'plus', '256gb']),
                            ('Note 14+ 256GB', ['note', '14', 'plus', '256gb']), ('iPhone 8+', ['iphone', '8', 'plus']),
                            ('8GB+256GB', ['8gb', '256gb']), ('12 GB + 256 GB', ['12gb', '256gb']),
                            ('8GB+ 256GB', ['8gb', '256gb']), ('8+128GB', ['8', '128gb']), ('8+ 256GB', ['8', '256gb'])):
            with self.subTest(text):
                self.assertEqual(tokens(text), words)

    def test_scores_stay_between_zero_and_one(self):
        empty = WordWeights([])
        for weight in (None, self.weights, empty):
            for query in ('AirPods Pro 2', 'zzzz qqqq', 'for', ''):
                for row in ROWS:
                    self.assertTrue(0.0 <= score(query, row['title'], weight=weight) <= 1.0)


class LocalSearchTests(unittest.TestCase):
    def test_a_local_catalog_is_searched_without_asking_the_shop(self):
        with TemporaryDirectory() as folder:
            (Path(folder) / 'alpha.json').write_text(json.dumps(dict(
                shop_id='alpha', fetched_at=NOW.isoformat(), rows=ROWS)), encoding='utf-8')
            w = web()
            search = ShopSearch(w, [ALPHA], cache_dir=Path(folder), now=lambda: NOW)
            self.assertEqual(search.warm(), 1)
            report = search.search('LS27CG55')
            self.assertEqual([(h.title, h.price, h.via) for h in report.hits],
                             [('Samsung Odyssey G5 27 inch Gaming Monitor', Decimal('250.00'), 'catalog')])
            self.assertEqual((w.requests, report.shops_answered, report.failures), (0, 1, {}))

    def test_a_shop_without_an_index_is_reported_not_counted_as_searched(self):
        with TemporaryDirectory() as folder:
            shop = Shop('nofile', 'No File', 'https://nofile.example', platform='html', provenance='test')
            report = ShopSearch(web(), [shop], cache_dir=Path(folder)).search('sony wh-ch520')
            self.assertEqual((report.shops_asked, report.shops_answered, report.failures), (1, 0, {'nofile': 'NO_INDEX'}))


class SlowDownTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(web_module._SLOWED.clear)
        self.sent, self.now, self.status = [], dict(t=1000.0), dict(code=429)

        def handler(request):
            self.sent.append(request.url.path)
            return httpx2.Response(self.status['code'], text='{}', headers={'content-type': 'application/json'})
        self.web = SafeWeb(transport=httpx2.MockTransport(handler), resolver=lambda h, p: [PUBLIC],
                           sleep=lambda s: None, min_interval_s=0, obey_robots=False, wall_clock=lambda: NOW,
                           clock=lambda: self.now['t'])

    def ask(self, path='/products/a.js'):
        try:
            self.web.get('https://slow.example' + path, accept='json')
            return 'OK'
        except FetchError as exc:
            return exc.code

    def test_two_refusals_rest_the_shop_and_nothing_more_is_sent(self):
        self.assertEqual(self.ask(), 'RATE_LIMITED')
        self.assertEqual(self.ask(), 'RATE_LIMITED')    # same moment: one episode, a retry is still allowed
        self.now['t'] += 30
        self.assertEqual(self.ask(), 'RATE_LIMITED')    # a second episode: the shop now rests
        sent = len(self.sent)
        self.assertEqual(self.ask(), 'RESTING')
        self.assertEqual(self.ask('/search/suggest.json'), 'RESTING')   # the whole host, not one path
        self.assertEqual(len(self.sent), sent)
        self.now['t'] += web_module.SLOWDOWN_REST_S + 1
        self.status['code'] = 200
        self.assertEqual(self.ask(), 'OK')

    def test_a_refusal_is_retried_once_after_the_pause_the_shop_asks_for(self):
        pauses = []
        codes = iter([429, 200])

        def handler(request):
            self.sent.append(request.url.path)
            return httpx2.Response(next(codes), text='{}', headers={'content-type': 'application/json',
                                                                      'retry-after': '3'})
        web = SafeWeb(transport=httpx2.MockTransport(handler), resolver=lambda h, p: [PUBLIC], sleep=pauses.append,
                      min_interval_s=0, obey_robots=False, wall_clock=lambda: NOW, clock=lambda: self.now['t'])
        web.get('https://slow.example/products/a.js', accept='json')
        self.assertEqual(len(self.sent), 2)
        self.assertIn(3.0, pauses)                       # the shop's Retry-After, not a guess
        self.assertNotIn('slow.example', web_module._SLOWED)   # an answered retry is not remembered

    def test_without_retry_after_the_default_pause_is_used_and_the_host_is_paced_slower(self):
        pauses = []
        codes = iter([429])

        def handler(request):
            self.sent.append(request.url.path)
            return httpx2.Response(next(codes, 200), text='{}', headers={'content-type': 'application/json'})
        web = SafeWeb(transport=httpx2.MockTransport(handler), resolver=lambda h, p: [PUBLIC], sleep=pauses.append,
                      min_interval_s=0, obey_robots=False, wall_clock=lambda: NOW, clock=lambda: self.now['t'])
        web.get('https://slow.example/products/a.js', accept='json')
        self.assertEqual(pauses, [web_module.RETRY_PAUSE_S])
        web.get('https://slow.example/products/b.js', accept='json')
        self.assertEqual(pauses[-1], web_module.RETRY_PAUSE_S + web_module.SLOWED_INTERVAL_S)   # slower from now on
        pauses.clear()
        web.get('https://other.example/products/c.js', accept='json')
        self.assertEqual(pauses, [])                     # other shops keep their pace

    def test_a_long_retry_after_is_respected_by_not_asking_again(self):
        def handler(request):
            self.sent.append(request.url.path)
            return httpx2.Response(429, text='{}', headers={'content-type': 'application/json', 'retry-after': '120'})
        web = SafeWeb(transport=httpx2.MockTransport(handler), resolver=lambda h, p: [PUBLIC], sleep=lambda s: None,
                      min_interval_s=0, obey_robots=False, wall_clock=lambda: NOW, clock=lambda: self.now['t'])
        with self.assertRaises(FetchError) as caught:
            web.get('https://slow.example/products/a.js', accept='json')
        self.assertEqual((caught.exception.code, len(self.sent)), ('RATE_LIMITED', 1))

    def test_no_retry_when_the_pause_would_pass_the_deadline(self):
        with self.assertRaises(FetchError) as caught:
            self.web.get('https://slow.example/products/a.js', accept='json', deadline=self.now['t'] + 2.5)
        self.assertEqual((caught.exception.code, len(self.sent)), ('RATE_LIMITED', 1))

    def test_a_retry_counts_against_the_shop_allowance(self):
        web = SafeWeb(transport=httpx2.MockTransport(lambda r: (self.sent.append(1), httpx2.Response(
                          429, text='{}', headers={'content-type': 'application/json'}))[1]),
                      resolver=lambda h, p: [PUBLIC], sleep=lambda s: None, min_interval_s=0, obey_robots=False,
                      per_host_cap=1, wall_clock=lambda: NOW, clock=lambda: self.now['t'])
        with self.assertRaises(FetchError) as caught:
            web.get('https://slow.example/products/a.js', accept='json')
        self.assertEqual((caught.exception.code, len(self.sent)), ('HOST_CAP', 1))

    def test_retry_after_parsing(self):
        self.assertEqual(web_module.retry_after_s('5', NOW), 5.0)
        self.assertIsNone(web_module.retry_after_s('soon', NOW))
        self.assertIsNone(web_module.retry_after_s(None, NOW))
        later = (NOW + timedelta(seconds=4)).strftime('%a, %d %b %Y %H:%M:%S GMT')
        self.assertAlmostEqual(web_module.retry_after_s(later, NOW), 4.0, delta=1.0)

    def test_one_refusal_then_success_does_not_rest_the_shop(self):
        self.assertEqual(self.ask(), 'RATE_LIMITED')
        self.status['code'] = 200
        self.now['t'] += 30
        self.assertEqual(self.ask(), 'OK')
        self.assertEqual(self.ask(), 'OK')


if __name__ == '__main__':
    unittest.main()
