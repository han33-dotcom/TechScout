"""A buyer's link to a seller outside the shop directory is read (#368).

Synthetic shops only (the directory's Alpha from test_scout, plus outside sellers served here); a scripted model; no
network, model or retailer. The checks follow the issue's acceptance criteria: the one linked page (and robots.txt)
is read and its offer shown under the unreviewed-seller label; it is compared with directory offers and never the
recommendation; an unreadable link gives the exact reason in the buyer's language and the search goes on; no other
page of the outside site is requested; the host is recorded as a directory candidate.
"""
from __future__ import annotations

from collections import Counter
import json
import threading
import unittest

import httpx2

from app.model_provider import ModelResult
from app.scout import web as web_mod
from app.scout.agent import RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.language import detect, t
from app.scout.links import (MAX_LINKS, PRICE_HINT, ascii_host, directory_candidates, links_in, login_wall,
                             page_key)
from app.scout.shops import Shop
from app.scout.web import SafeWeb

from tests.test_scout import ALPHA, NOW, PUBLIC, claim, handler as directory_handler, step
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real var/scout-catalog
from tests.test_scout_catalog_refresh import jsonld_page

SELLER = 'https://seller.example/p/ch520'
ALPHA_URL = 'https://alpha.example/products/sony-ch520'
SEARCH = step('search the directory', [dict(tool='search', query='sony wh-ch520', shop_ids=['alpha'])])
SWITCHED_OFF = Shop('off_shop', 'Off Shop', 'https://off.example', platform='blocked', provenance='test', enabled=False,
                    notes='HTTP 403 to automated reads (test).')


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
    if host == 'lbp.example':
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(200, text='<html><head><title>Sony WH-CH520</title></head><body><p>Sony WH-CH520 '
                                         'Black</p><p>LL 3,150,000</p></body></html>', headers=html)
    if host in ('twin.example', 'www.twin.example'):
        if path == '/robots.txt':
            if host == 'www.twin.example':   # an interstitial instead of robots.txt: the host is disallowed
                return httpx2.Response(202, text='<meta http-equiv="refresh" content="0;/.well-known/sgcaptcha/">',
                                       headers=html)
            return httpx2.Response(200, text='User-agent: *\nDisallow: /b\n')
        return httpx2.Response(200, text=jsonld_page('Sony WH-CH520', '31.00'), headers=html)
    if host == 'bare.example':
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(301, headers={'location': 'https://www.bare.example' + path})
    if host == 'www.bare.example':
        if path == '/robots.txt':
            return httpx2.Response(200, text='User-agent: *\nDisallow: /p/\n')
        return httpx2.Response(200, text=jsonld_page('Sony WH-CH520', '29.00'), headers=html)
    if host == 'moved.example':   # a same-host redirect into a path robots.txt disallows
        if path == '/robots.txt':
            return httpx2.Response(200, text='User-agent: *\nDisallow: /search\n')
        return httpx2.Response(301, headers={'location': 'https://moved.example/search?q=ch520'})
    if host == 'bare2.example':   # a redirect to the www. twin on another path, which that twin refuses
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(301, headers={'location': 'https://www.bare2.example/products/ch520'})
    if host == 'www.bare2.example':
        if path == '/robots.txt':
            return httpx2.Response(200, text='User-agent: *\nDisallow: /products/\n')
        return httpx2.Response(200, text=jsonld_page('Sony WH-CH520', '29.00'), headers=html)
    if host == 'login.example':   # a product link that sends the visitor to a sign-in page
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(302, headers={'location': 'https://login.example/account/login'})
    if host == 'sho.rt':   # a shortener that sends the visitor to a plain-http page elsewhere
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(301, headers={'location': 'http://seller.example/p/ch520'})
    if host == 'short.example':   # a link shortener: everything goes to another website
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(302, headers={'location': 'https://seller.example/p/ch520'})
    if host == 'busy.example':   # answers "slow down" for a long while
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(429, headers={'retry-after': '600'}, text='slow down')
    if host == 'cat.example':   # a category page: several products and a price range, no product data
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(200, text='<html><head><title>Samsung phones</title></head><body><h1>Galaxy A17</h1>'
                                         '<p>Galaxy A17 4GB/128GB and 8GB/256GB: $271 \u2013 $313</p></body></html>',
                               headers=html)
    if host == 'few.example':   # a product page whose text says how many are left and what is in the box
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(200, text=jsonld_page('JBL Tune Buds', '40.00').replace(
            'x' * 3000, 'Only 1 left in stock. In the box: JBL Tune Buds, charging case, USB-C cable.'), headers=html)
    if host == 'flaky.example':
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(503, text='down')
    if host == 'redir.example':
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(302, headers={'location': 'https://www.redir.example' + path})
    if host == 'closed.example':
        if path == '/robots.txt':
            return httpx2.Response(200, text='User-agent: *\nDisallow: /\n')
        return httpx2.Response(200, text=jsonld_page('Sony WH-CH520', '25.00'), headers=html)
    if host == 'guarded.example':
        if path == '/robots.txt':
            return httpx2.Response(404, text='none')
        return httpx2.Response(202, text='<meta http-equiv="refresh" content="0;/.well-known/sgcaptcha/">', headers=html)
    return directory_handler(request)


class Provider:
    """Scripted model: each item is a step dict, a status string, or a function of the data the model was sent."""
    settings = None

    def __init__(self, steps):
        self.steps, self.seen = list(steps), []

    def generate(self, instructions, data, output, *, budget, cancelled=None):
        self.seen.append(json.loads(json.dumps(data, default=str)))
        item = self.steps.pop(0) if self.steps else 'timeout'
        if callable(item):
            item = item(self.seen[-1])
        if isinstance(item, str):
            return ModelResult(item, None, dict(billing='not_sent'))
        return ModelResult('completed', output.model_validate(item), dict(actual_usd='0.002', billing='known'))


def finish(message, offers, status='offers'):
    return step('done', final_=dict(status=status, request_kind='link', message=message, offers=offers,
                                    question=None, budget_max_usd=None))


def detail(data, url_part):
    """The observation id and first variant id the model was shown for a product URL (link read or search detail)."""
    rows = [link['read'] for link in data.get('buyer_links', []) if link.get('read')]
    rows += [d for turn in data['turns'] for r in turn['results'] for d in r['result'].get('details', [])]
    row = next(r for r in rows if url_part in (r.get('url') or ''))
    return row['obs'], row['variants'][0]['variant_id']


class BuyerLinkCase(unittest.TestCase):
    def setUp(self):
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)
        self.seen: list[tuple[str, str]] = []
        self.resolved: list[str] = []
        lock = threading.Lock()

        def wire(request):
            with lock:
                self.seen.append((request.url.host, request.url.path))
            return outside_handler(request)

        def resolver(host, port):
            self.resolved.append(host)
            return ['10.0.0.5'] if host == 'www.redir.example' else [PUBLIC]
        self.web = SafeWeb(transport=httpx2.MockTransport(wire), resolver=resolver, sleep=lambda s: None,
                           min_interval_s=0, wall_clock=lambda: NOW)

    def run_agent(self, text, steps, shops=(ALPHA,)):
        self.provider = Provider(steps)
        agent = ScoutAgent(self.provider, web=self.web, search=ShopSearch(self.web, list(shops)),
                           config=RunConfig(max_turns=5))
        return agent.run(dict(text=text)).public()

    def paths(self, host):
        return [p for h, p in self.seen if h == host]


class ReadableLinkTests(BuyerLinkCase):
    def test_the_linked_page_is_read_once_labelled_and_compared_never_recommended(self):
        def propose(data):
            seller, seller_variant = detail(data, 'seller.example')
            alpha, alpha_variant = detail(data, 'alpha.example')
            return finish('The page you sent lists it at USD 30.00; Alpha Shop has it at USD 42.00.', [
                claim(alpha, variant_id=alpha_variant),
                claim(seller, variant_id=seller_variant, condition_quote='NewCondition')])
        record = self.run_agent(f'Is this a good deal on black Sony WH-CH520 headphones? {SELLER}', [SEARCH, propose])

        # The model was shown the page code read before its first turn, labelled as outside the directory.
        [shown] = self.provider.seen[0]['buyer_links']
        self.assertEqual((shown['url'], shown['status'], shown['read']['obs']), (SELLER, 'product', 'P1'))
        self.assertIn('outside the reviewed shop directory', shown['seller'])
        # One page and robots.txt, nothing else on the outside site.
        self.assertEqual(self.paths('seller.example'), ['/robots.txt', '/p/ch520'])
        self.assertEqual([(r['host'], r['status'], r['obs']) for r in record['buyer_links']],
                         [('seller.example', 'product', 'P1')])
        # Compared with the directory and never the recommendation (#438): its own tier, last, labelled by code.
        cards = [(o['shop_id'], o['tier'], o['outside_directory'], o['price']) for o in record['offers']]
        self.assertEqual(cards, [('alpha', 'best', False, '42.00'), ('seller.example', 'buyer_listing', True, '30.00')])
        self.assertIn(t('buyer_listing'), record['message'])
        self.assertEqual(record['directory_candidates'], ['seller.example'])
        self.assertEqual(record['status'], 'offers')

    def test_no_other_page_of_the_outside_site_is_requested(self):
        def try_more(data):
            return step('more from the seller', [dict(tool='open', url='https://seller.example/p/other'),
                                                 dict(tool='read', url=SELLER, terms=['delivery']),
                                                 dict(tool='read', url='https://seller.example/pages/shipping'),
                                                 dict(tool='open', url=SELLER + '?variant=2')])
        record = self.run_agent(f'Is this a good deal? {SELLER}',
                                [try_more, finish('Only the page you sent was read.', [], status='no_match')])
        results = [(r['call']['tool'], r['result'].get('error'), r['result'].get('obs'))
                   for r in self.provider.seen[-1]['turns'][0]['results']]
        self.assertEqual(results, [('open', 'OUT_OF_DIRECTORY', None), ('read', 'OUT_OF_DIRECTORY', None),
                                   ('read', 'OUT_OF_DIRECTORY', None), ('open', 'OUT_OF_DIRECTORY', None)])
        self.assertEqual(self.paths('seller.example'), ['/robots.txt', '/p/ch520'])
        self.assertEqual(record['retailer_requests'], 1)

    def test_only_the_link_is_admitted_not_a_link_the_model_invents(self):
        record = self.run_agent('Is this a good deal on black Sony WH-CH520 headphones?', [
            step('open a page nobody sent', [dict(tool='open', url=SELLER)]),
            finish('Nothing could be read.', [], status='no_match')])
        self.assertEqual([c['error'] for c in record['tool_calls']], ['OUT_OF_DIRECTORY'])
        self.assertEqual((self.paths('seller.example'), record['buyer_links']), ([], []))
        self.assertNotIn('seller.example', self.resolved)

    def test_a_page_with_a_price_but_no_product_data_gives_text_and_an_honest_note(self):
        record = self.run_agent('Is this a good deal? https://seller.example/p/plain',
                                [SEARCH, finish('Alpha Shop has the Sony WH-CH520.', [claim('P1')])])
        [link] = record['buyer_links']
        self.assertEqual((link['status'], link['obs']), ('page', 'T1'))
        self.assertIn('Price: $35', self.provider.seen[0]['buyer_links'][0]['read']['text'])
        # The model proposed no offer from it, so code says the page was read but nothing from it is confirmed.
        self.assertIn(t('link_no_offer', host='seller.example'), record['message'])
        self.assertEqual(record['offers'][0]['shop_id'], 'alpha')

    def test_a_directory_shop_link_is_left_to_the_agent(self):
        record = self.run_agent(f'Is this a good deal? {ALPHA_URL}', [
            step('open', [dict(tool='open', url=ALPHA_URL)]), finish('Alpha Shop has it.', [claim('P1')])])
        self.assertEqual((record['buyer_links'], record['directory_candidates']), ([], []))
        self.assertNotIn('buyer_links', self.provider.seen[0])
        self.assertEqual(record['offers'][0]['tier'], 'best')


class LinkReadOnceTests(BuyerLinkCase):
    """The link allowance is used up by the agent's own read, whether it worked or not (review of #368)."""

    def model_opens(self, urls):
        return step('open the link again', [dict(tool='open', url=u) for u in urls])

    def results(self):
        return [(r['call']['url'], r['result'].get('error'), r['result'].get('obs'))
                for r in self.provider.seen[-1]['turns'][0]['results']]

    def test_a_failed_read_is_not_retried_and_opens_no_other_page(self):
        link = 'https://flaky.example/index.php?route=product/product&product_id=42'
        other = 'https://flaky.example/index.php?route=information/information&information_id=4'
        record = self.run_agent(f'Is this a good deal? {link}',
                                [self.model_opens([link, other]), finish('Nothing could be read.', [], 'no_match')])
        self.assertEqual([(r['status'], r['error']) for r in record['buyer_links']], [('failed', 'HTTP_5XX')])
        self.assertEqual([e for _, e, _ in self.results()], ['OUT_OF_DIRECTORY', 'OUT_OF_DIRECTORY'])
        self.assertEqual(self.paths('flaky.example'), ['/robots.txt', '/index.php'])   # one page request
        self.assertEqual(record['observations'], [])
        self.assertIn(t('link_failed', host='flaky.example'), record['message'])

    def test_a_bot_check_is_not_asked_again(self):
        link = 'https://guarded.example/p/ch520'
        record = self.run_agent(f'Is this a good deal? {link}', [
            self.model_opens([link, link + '?nocache=1']), finish('Nothing could be read.', [], 'no_match')])
        self.assertEqual([r['status'] for r in record['buyer_links']], ['challenge'])
        self.assertEqual([e for _, e, _ in self.results()], ['OUT_OF_DIRECTORY', 'OUT_OF_DIRECTORY'])
        self.assertEqual(self.paths('guarded.example'), ['/robots.txt', '/p/ch520'])

    def test_after_a_read_only_the_same_page_is_served_and_nothing_is_requested(self):
        record = self.run_agent(f'Is this a good deal? {SELLER}', [
            self.model_opens([SELLER, SELLER + '?variant=2', 'https://SELLER.example/p/ch520', 'http://seller.example/p/ch520']),
            finish('Only the page you sent was read.', [], 'no_match')])
        # The same page in another spelling (host case, http) is served from this run's read; another query string
        # names another page on an outside site, so it is refused.
        self.assertEqual(self.results(), [(SELLER, None, 'P1'), (SELLER + '?variant=2', 'OUT_OF_DIRECTORY', None),
                                          ('https://SELLER.example/p/ch520', None, 'P1'),
                                          ('http://seller.example/p/ch520', None, 'P1')])
        self.assertEqual(self.paths('seller.example'), ['/robots.txt', '/p/ch520'])
        self.assertEqual(record['retailer_requests'], 1)

    def test_a_link_with_a_fragment_or_a_capital_host_is_read_once(self):
        record = self.run_agent('Is this a good deal? HTTPS://Seller.Example/p/ch520#reviews', [
            self.model_opens([SELLER]), finish('Only the page you sent was read.', [], 'no_match')])
        self.assertEqual([r['url'] for r in record['buyer_links']], [SELLER])
        self.assertEqual(self.results(), [(SELLER, None, 'P1')])
        self.assertEqual(self.paths('seller.example'), ['/robots.txt', '/p/ch520'])

    def test_a_trailing_dot_does_not_hide_a_switched_off_shop(self):
        record = self.run_agent('Is this a good price? https://off.example./products/ch520',
                                [SEARCH, finish('Alpha Shop has the black pair.', [claim('P1')])],
                                shops=(ALPHA, SWITCHED_OFF))
        self.assertEqual([(r['host'], r['status']) for r in record['buyer_links']], [('off.example', 'disabled')])
        self.assertFalse([h for h, _ in self.seen if h.startswith('off.example')])
        self.assertEqual(record['directory_candidates'], [])


class LinkRoundTwoTests(BuyerLinkCase):
    """Regressions from the second review of #368."""
    model_opens = LinkReadOnceTests.model_opens
    results = LinkReadOnceTests.results

    def test_two_links_to_one_query_routed_page_are_two_pages_each_read_once(self):
        first = 'https://oc.example/index.php?route=product/product&product_id=42'
        second = 'https://oc.example/index.php?route=product/product&product_id=43'
        sneaky = 'https://OC.example/index.php?route=information/information&information_id=4'
        record = self.run_agent(f'Compare {first} and {second}',
                                [self.model_opens([first, second, sneaky]), finish('Two pages read.', [], 'no_match')])
        rows = record['buyer_links']
        self.assertEqual([(r['status'], r['obs']) for r in rows], [('product', 'P1'), ('product', 'P2')])
        views = self.provider.seen[0]['buyer_links']
        self.assertIn('WH-CH520', views[0]['read']['title'])
        self.assertIn('WH-1000XM5', views[1]['read']['title'])
        self.assertEqual(self.results(), [(first, None, 'P1'), (second, None, 'P2'), (sneaky, 'OUT_OF_DIRECTORY', None)])
        self.assertEqual(Counter(p for p in self.paths('oc.example')), Counter({'/robots.txt': 1, '/index.php': 2}))

    def test_one_page_written_two_ways_is_read_once(self):
        record = self.run_agent(f'Compare {SELLER} and https://Seller.Example.:443/p/ch520#specs',
                                [finish('Nothing to add.', [], 'no_match')])
        self.assertEqual([r['url'] for r in record['buyer_links']], [SELLER])
        self.assertEqual(self.paths('seller.example'), ['/robots.txt', '/p/ch520'])

    def test_a_unicode_full_stop_does_not_hide_a_switched_off_shop(self):
        record = self.run_agent('Is this a good price? https://off\u3002example/products/ch520',
                                [SEARCH, finish('Alpha Shop has the black pair.', [claim('P1')])],
                                shops=(ALPHA, SWITCHED_OFF))
        self.assertEqual([(r['host'], r['status']) for r in record['buyer_links']], [('off.example', 'disabled')])
        self.assertFalse([h for h, _ in self.seen if 'off' in h])
        self.assertEqual(record['directory_candidates'], [])

    def test_social_links_do_not_use_up_the_reads(self):
        social = ' '.join(['https://www.instagram.com/p/a', 'https://wa.me/96170000000', 'https://fb.watch/x1',
                           'https://instagr.am/p/b', 'https://www.tiktok.com/@shop/video/1'])
        record = self.run_agent(f'Compare {social} {SELLER}', [finish('Nothing to add.', [], 'no_match')])
        self.assertEqual([r['status'] for r in record['buyer_links']], ['login'] * 5 + ['product'])
        self.assertEqual(self.paths('seller.example'), ['/robots.txt', '/p/ch520'])
        self.assertFalse([h for h, _ in self.seen if 'instagr' in h or 'fb.' in h or 'tiktok' in h or 'wa.me' in h])

    def test_links_beyond_the_reported_ten_are_counted_not_dropped_silently(self):
        links = ' '.join(f'https://seller.example/p/{n}' for n in range(13))
        record = self.run_agent(f'Which of these? {links}', [finish('Nothing to add.', [], 'no_match')])
        rows = record['buyer_links']
        self.assertEqual(len(rows), 11)
        self.assertEqual((rows[-1]['status'], rows[-1]['count']), ('ignored', 3))
        self.assertIn(t('links_ignored', count=3, max=2, rows=10), record['message'])
        self.assertEqual(len([p for p in self.paths('seller.example') if p != '/robots.txt']), 2)

    def test_a_page_priced_in_lebanese_pounds_is_not_called_a_page_without_a_price(self):
        record = self.run_agent('Is this a good price? https://lbp.example/p/ch520', [finish('Nothing.', [], 'no_match')])
        self.assertEqual([r['status'] for r in record['buyer_links']], ['page'])
        self.assertNotIn(t('link_not_product', host='lbp.example'), record['message'])
        self.assertIn(t('link_no_offer', host='lbp.example'), record['message'])

    def test_a_refusal_by_the_sites_own_robots_txt_is_named_whatever_came_before(self):
        record = self.run_agent('Compare https://www.twin.example/a and https://twin.example/b',
                                [finish('Nothing could be read.', [], 'no_match')])
        # www.twin's robots.txt is a bot check (named as such); twin's own robots.txt refuses /b.
        self.assertEqual([(r['host'], r['status']) for r in record['buyer_links']],
                         [('www.twin.example', 'challenge'), ('twin.example', 'robots')])
        self.assertIn(t('link_robots', host='twin.example'), record['message'])


class LinkRoundThreeTests(BuyerLinkCase):
    """Regressions from the third review of #368."""
    model_opens = LinkReadOnceTests.model_opens
    results = LinkReadOnceTests.results

    def test_a_refusal_by_the_www_twin_after_a_redirect_is_named(self):
        record = self.run_agent('Is this a good deal? https://bare.example/p/ch520', [finish('Nothing.', [], 'no_match')])
        self.assertEqual([(r['status'], r['error']) for r in record['buyer_links']], [('robots', 'ROBOTS')])
        self.assertIn(t('link_robots', host='bare.example'), record['message'])
        self.assertNotIn(('www.bare.example', '/p/ch520'), self.seen)

    def test_ten_social_links_do_not_hide_a_readable_seller_link(self):
        social = ' '.join(f'https://www.instagram.com/p/a{n}' for n in range(10))
        record = self.run_agent(f'Compare {social} {SELLER}', [finish('Nothing to add.', [], 'no_match')])
        self.assertEqual([r['status'] for r in record['buyer_links']], ['login'] * 10 + ['product'])
        self.assertEqual(self.paths('seller.example'), ['/robots.txt', '/p/ch520'])
        self.assertNotIn(t('links_ignored', count=1, max=2, rows=10), record['message'])

    def test_a_link_too_long_to_be_a_product_link_is_reported_not_read(self):
        link = 'https://seller.example/p/' + 'x' * 700
        record = self.run_agent(f'Is this a good deal? {link}', [finish('Nothing.', [], 'no_match')])
        self.assertEqual([(r['status'], len(r['url'])) for r in record['buyer_links']], [('too_long', 600)])
        self.assertEqual(self.seen, [])
        self.assertIn(t('link_too_long', host='seller.example'), record['message'])

    def test_a_cart_link_is_never_requested(self):
        record = self.run_agent('Is this a good deal? https://seller.example/cart?add=7', [finish('Nothing.', [], 'no_match')])
        self.assertEqual([(r['status'], r['error']) for r in record['buyer_links']], [('denied', 'DENIED_PATH')])
        self.assertEqual(self.paths('seller.example'), [])
        self.assertIn(t('link_denied', host='seller.example'), record['message'])

    def test_a_shortener_that_sends_the_buyer_elsewhere_is_not_followed_or_a_candidate(self):
        record = self.run_agent('Is this a good deal? https://short.example/abc', [finish('Nothing.', [], 'no_match')])
        self.assertEqual([(r['status'], r['error']) for r in record['buyer_links']], [('off_site', 'OFF_SITE')])
        self.assertEqual(self.paths('seller.example'), [])
        self.assertEqual(record['directory_candidates'], [])
        self.assertIn(t('link_off_site', host='short.example'), record['message'])

    def test_the_models_open_of_a_shop_that_is_not_live_says_so(self):
        record = self.run_agent('New black Sony WH-CH520 headphones', [
            self.model_opens(['https://off.example/products/ch520']), finish('Nothing.', [], 'no_match')],
            shops=(ALPHA, SWITCHED_OFF))
        self.assertEqual([e for _, e, _ in self.results()], ['SHOP_DISABLED'])
        self.assertFalse([h for h, _ in self.seen if 'off.example' in h])


class LinkRoundFourTests(BuyerLinkCase):
    """Regressions from the fourth review of #368: the reason is judged on what was actually refused."""

    def test_a_redirect_into_a_path_robots_txt_disallows_is_a_robots_refusal(self):
        for link, host in (('https://moved.example/p/old-ch520', 'moved.example'),
                           ('https://bare2.example/p/ch520', 'bare2.example')):
            with self.subTest(link=link):
                record = self.run_agent(f'Is this a good deal? {link}', [finish('Nothing.', [], 'no_match')])
                self.assertEqual([(r['status'], r['error']) for r in record['buyer_links']], [('robots', 'ROBOTS')])
                self.assertIn(t('link_robots', host=host), record['message'])

    def test_a_link_that_redirects_to_a_sign_in_page_was_requested_and_failed(self):
        record = self.run_agent('Is this a good deal? https://login.example/p/ch520', [finish('Nothing.', [], 'no_match')])
        self.assertEqual([(r['status'], r['error']) for r in record['buyer_links']], [('failed', 'DENIED_PATH')])
        self.assertNotIn('nothing was requested', self.provider.seen[0]['buyer_links'][0]['reason'])
        self.assertIn(t('link_failed', host='login.example'), record['message'])
        self.assertEqual(self.paths('login.example'), ['/robots.txt', '/p/ch520'])   # never /account/login

    def test_a_shortener_to_a_plain_http_page_is_named_and_not_a_candidate(self):
        record = self.run_agent('Is this a good deal? https://sho.rt/3abc', [finish('Nothing.', [], 'no_match')])
        self.assertEqual([(r['status'], r['error']) for r in record['buyer_links']], [('off_site', 'OFF_SITE')])
        self.assertEqual(record['directory_candidates'], [])
        self.assertEqual(self.paths('seller.example'), [])

    def test_ignored_links_are_not_blamed_on_the_two_link_limit(self):
        social = ' '.join(f'https://www.instagram.com/p/a{n}' for n in range(11))
        record = self.run_agent(f'Compare {social}', [finish('Nothing.', [], 'no_match')])
        self.assertEqual(record['buyer_links'][-1]['status'], 'ignored')
        self.assertIn(t('links_ignored', count=1, max=2, rows=10), record['message'])
        self.assertIn('no more than 10 links', record['message'])

    def test_a_phone_spec_sheet_radiation_value_is_not_a_price(self):
        self.assertFalse(PRICE_HINT.search('SAR 1.08 W/kg (head), SAR 0.59 W/kg (body)'))
        self.assertTrue(PRICE_HINT.search('Price: SAR 1,299'))


class LinkFollowUpTests(BuyerLinkCase):
    """The follow-ups from the blind check (#565)."""

    def test_a_shop_that_asks_to_slow_down_is_named(self):
        record = self.run_agent('Is this a good price? https://busy.example/p/lg-24', [finish('Nothing.', [], 'no_match')])
        self.assertEqual([(r['status'], r['error']) for r in record['buyer_links']], [('slowed', 'RATE_LIMITED')])
        self.assertIn(t('link_slowed', host='busy.example'), record['message'])
        self.assertNotIn(t('link_failed', host='busy.example'), record['message'])

    def test_a_category_page_is_named_as_a_list_not_one_product(self):
        record = self.run_agent('How much is the Galaxy A17 here? https://cat.example/samsung',
                                [finish('Nothing.', [], 'no_match')])
        self.assertEqual([r['status'] for r in record['buyer_links']], ['list_page'])
        self.assertIn(t('link_list_page', host='cat.example'), record['message'])
        self.assertIn('list of products', self.provider.seen[0]['buyer_links'][0]['note'])

    def test_the_label_does_not_contradict_the_stock_read_on_the_page(self):
        def propose(data):
            obs, variant = detail(data, 'seller.example')
            return finish('The page you sent lists it at USD 30.00.', [claim(obs, variant_id=variant,
                                                                              condition_quote='NewCondition')])
        record = self.run_agent(f'Is this a good deal? {SELLER}', [propose])
        self.assertIn('price and stock are as shown on its page', record['message'])
        self.assertNotIn('stock have not been checked', record['message'])

    def test_the_model_sees_the_text_of_the_linked_product_page(self):
        record = self.run_agent('Is this a good deal? https://few.example/p/tune-buds', [finish('Nothing.', [], 'no_match')])
        self.assertEqual([r['status'] for r in record['buyer_links']], ['product'])
        page_text = self.provider.seen[0]['buyer_links'][0]['read']['page_text']
        self.assertIn('Only 1 left in stock', page_text)
        self.assertIn('charging case', page_text)
        self.assertLessEqual(len(page_text), 4000)


class LinkNoteTests(BuyerLinkCase):
    def test_an_offer_from_page_text_is_shown_with_its_seller_and_no_extra_line(self):
        link = 'https://seller.example/p/plain'
        offer = claim('T1', variant_id='', condition='unknown', condition_quote=None, price_quote='Price: $35')
        record = self.run_agent(f'Is this a good deal on a Sony WH-CH520? {link}',
                                [finish('The page you sent shows USD 35.', [offer])])
        [card] = record['offers']
        self.assertEqual((card['shop_id'], card['tier'], card['outside_directory'], card['price']),
                         ('seller.example', 'buyer_listing', True, '35.00'))
        self.assertNotIn(t('link_no_offer', host='seller.example'), record['message'])

    def test_two_links_to_one_site_each_get_their_own_answer(self):
        def propose(data):
            obs, variant = detail(data, 'seller.example/p/ch520')
            return finish('The first page you sent lists it at USD 30.00.',
                          [claim(obs, variant_id=variant, condition_quote='NewCondition')])
        record = self.run_agent(f'Which is better? {SELLER} https://seller.example/p/plain', [propose])
        self.assertEqual([r['status'] for r in record['buyer_links']], ['product', 'page'])
        self.assertEqual(record['message'].count(t('link_no_offer', host='seller.example')), 1)
        self.assertIn(t('buyer_listing'), record['message'])

    def test_the_clarify_question_keeps_why_a_link_was_not_read(self):
        ask = step('ask', final_=dict(status='clarify', request_kind='needs', message='', offers=[],
                                      question='What will you use it for, and what is your budget?',
                                      budget_max_usd=None))
        record = self.run_agent('I want good headphones, like https://closed.example/p/ch520', [ask])
        self.assertTrue(record['message'].startswith('What will you use it for'))
        self.assertIn(t('link_robots', host='closed.example'), record['message'])

    def test_a_robots_txt_that_cannot_be_read_after_a_redirect_is_not_called_a_refusal(self):
        record = self.run_agent('Is this a good deal? https://redir.example/p/ch520',
                                [finish('Nothing could be read.', [], 'no_match')])
        self.assertEqual([(r['status'], r['error']) for r in record['buyer_links']], [('failed', 'ROBOTS')])
        self.assertIn(t('link_failed', host='redir.example'), record['message'])
        self.assertNotIn('robots.txt', record['message'])


class UnreadableLinkTests(BuyerLinkCase):
    def assert_search_goes_on(self, record):
        self.assertIn(('alpha', 'best'), [(o['shop_id'], o['tier']) for o in record['offers']])

    def run_unreadable(self, text):
        return self.run_agent(text, [SEARCH, finish('Alpha Shop has the black pair.', [claim('P1')])])

    def test_robots_refusal(self):
        record = self.run_unreadable('Is this a good deal on black Sony WH-CH520? https://closed.example/p/ch520')
        self.assertEqual([(r['status'], r['error']) for r in record['buyer_links']], [('robots', 'ROBOTS')])
        self.assertEqual(self.paths('closed.example'), ['/robots.txt'])   # the page itself is never asked for
        self.assertIn(t('link_robots', host='closed.example'), record['message'])
        self.assertIn('robots.txt', self.provider.seen[0]['buyer_links'][0]['reason'])
        self.assertEqual(record['directory_candidates'], ['closed.example'])
        self.assert_search_goes_on(record)

    def test_login_wall(self):
        record = self.run_unreadable('Is this a good deal on black Sony WH-CH520? '
                                     'https://www.instagram.com/p/C1x2y3/?igsh=abc')
        self.assertEqual([(r['host'], r['status']) for r in record['buyer_links']], [('www.instagram.com', 'login')])
        self.assertNotIn('www.instagram.com', [h for h, _ in self.seen])   # nothing requested,
        self.assertNotIn('www.instagram.com', self.resolved)               # not even resolved
        self.assertIn(t('link_login', host='www.instagram.com'), record['message'])
        self.assertEqual(record['directory_candidates'], [])   # social media is not a shop candidate
        self.assert_search_goes_on(record)

    def test_bot_challenge(self):
        record = self.run_unreadable('Is this a good deal on black Sony WH-CH520? https://guarded.example/p/ch520')
        self.assertEqual([(r['status'], r['error']) for r in record['buyer_links']], [('challenge', 'BOT_CHALLENGE')])
        self.assertIn(t('link_challenge', host='guarded.example'), record['message'])
        self.assert_search_goes_on(record)

    def test_a_page_that_is_not_a_product(self):
        record = self.run_unreadable('Black Sony WH-CH520, like here: https://seller.example/blog/best-headphones')
        self.assertEqual([(r['status'], r['obs']) for r in record['buyer_links']], [('not_product', 'T1')])
        self.assertIn(t('link_not_product', host='seller.example'), record['message'])
        self.assert_search_goes_on(record)

    def test_a_shop_the_directory_switched_off_is_not_requested(self):
        record = self.run_agent('Is this a good price or can I find it cheaper? https://www.off.example/products/ch520',
                                [SEARCH, finish('Alpha Shop has the black pair.', [claim('P1')])],
                                shops=(ALPHA, SWITCHED_OFF))
        self.assertEqual([(r['host'], r['status'], r['outside_directory']) for r in record['buyer_links']],
                         [('www.off.example', 'disabled', False)])
        self.assertNotIn('off.example', {h.removeprefix('www.') for h, _ in self.seen})
        self.assertNotIn('www.off.example', self.resolved)
        self.assertIn('switched off: HTTP 403', self.provider.seen[0]['buyer_links'][0]['reason'])
        self.assertIn(t('link_disabled', host='www.off.example'), record['message'])
        self.assertEqual(record['directory_candidates'], [])   # already known to the directory
        self.assert_search_goes_on(record)

    def test_a_shop_on_trial_is_not_read_as_an_outside_seller(self):
        trial = Shop('trial_shop', 'Trial Shop', 'https://trial.example', platform='html', provenance='test', trial=True)
        record = self.run_agent('Is this a good deal? https://trial.example/p/ch520',
                                [SEARCH, finish('Alpha Shop has the black pair.', [claim('P1')])], shops=(ALPHA, trial))
        self.assertEqual([(r['status'], r['outside_directory'], r['error']) for r in record['buyer_links']],
                         [('disabled', False, 'on its admission trial')])
        self.assertNotIn('trial.example', [h for h, _ in self.seen])
        self.assertIn(t('link_disabled', host='trial.example'), record['message'])
        self.assert_search_goes_on(record)

    def test_the_reason_is_in_the_buyers_language(self):
        record = self.run_unreadable('بدي سماعة سوني WH-CH520 سوداء، هل هذا السعر جيد؟ https://closed.example/p/ch520')
        self.assertIn(t('link_robots', 'ar', host='closed.example'), record['message'])
        self.assertNotIn(t('link_robots', 'en', host='closed.example'), record['message'])
        record = self.run_unreadable('baddi Sony WH-CH520 jdide, shu ra2yak bhal se3er? https://closed.example/p/ch520')
        self.assertIn(t('link_robots', 'arabizi', host='closed.example'), record['message'])


class LinkParsingTests(unittest.TestCase):
    def test_links_are_taken_from_the_buyers_words(self):
        text = ('Compare (https://seller.example/p/ch520), http://shop.example/item?id=7. and '
                'https://seller.example/p/ch520 again, plus www.nolink.example')
        self.assertEqual(links_in(text), ['https://seller.example/p/ch520', 'https://shop.example/item?id=7'])
        self.assertEqual(links_in(None), [])
        # Sentence punctuation in Arabic and curly quotes are not part of a link; dot segments and a default port
        # do not make another link.
        self.assertEqual(links_in('هل هذا سعر جيد؟ https://seller.example/p/ch520؟'), [SELLER])
        self.assertEqual(links_in('“https://seller.example/p/ch520”هل'), [SELLER])
        self.assertEqual(links_in('https://seller.example/p/./ch520 https://seller.example:443/x/../p/ch520…'),
                         [SELLER])

    def test_at_most_two_outside_links_are_read(self):
        case = BuyerLinkCase()
        case.setUp()
        links = ' '.join(f'https://seller.example/p/{n}' for n in ('ch520', 'plain', 'a', 'b'))
        record = case.run_agent(f'Which is cheapest? {links}', [finish('Nothing to add.', [], status='no_match')])
        self.assertEqual([r['status'] for r in record['buyer_links']], ['product', 'page', 'skipped', 'skipped'])
        self.assertEqual(MAX_LINKS, 2)
        self.assertEqual(Counter(p for p in case.paths('seller.example') if p != '/robots.txt'),
                         Counter({'/p/ch520': 1, '/p/plain': 1}))
        # The buyer is told about the links that were not read (one line: same site, same reason).
        self.assertEqual(record['message'].count(t('link_skipped', host='seller.example')), 1)

    def test_links_that_send_no_request_do_not_use_up_the_limit(self):
        case = BuyerLinkCase()
        case.setUp()
        text = ('Compare https://www.instagram.com/p/abc https://wa.me/96170000000 '
                'https://seller.example/p/ch520 https://seller.example/p/plain')
        record = case.run_agent(text, [finish('Nothing to add.', [], status='no_match')])
        self.assertEqual([r['status'] for r in record['buyer_links']], ['login', 'login', 'product', 'page'])

    def test_helpers(self):
        self.assertTrue(login_wall('m.facebook.com') and login_wall('wa.me') and login_wall('www.tiktok.com'))
        self.assertTrue(login_wall('ig.me') and login_wall('www.threads.com') and login_wall('instagr.am'))
        self.assertEqual(ascii_host('straße.example'), 'xn--strae-oqa.example')   # as the HTTP client encodes it
        self.assertEqual(ascii_host('Shop。Example.'), 'shop.example')
        for text in ('AED 1,200', '1.200 Lebanese pounds', '£45', '450 ريال'):
            self.assertTrue(PRICE_HINT.search(text), text)
        for text in ('USB 3.0', 'RAM 8GB', 'Call 03 123456'):
            self.assertFalse(PRICE_HINT.search(text), text)
        self.assertFalse(login_wall('notfacebook.com') or login_wall('seller.example'))
        self.assertEqual(page_key('https://Seller.Example/p/ch520?variant=2#top'), 'https://seller.example/p/ch520')
        rows = [dict(host='seller.example', status='product'), dict(host='www.instagram.com', status='login'),
                dict(host='10.0.0.5', status='failed'), dict(host='seller.example', status='page')]
        self.assertEqual(directory_candidates(rows), ['seller.example'])

    def test_a_link_never_decides_the_language(self):
        self.assertEqual(detect('Is this a good deal? https://shop.example/galaxy-a55-5g-8gb-256gb-a7la-3ard'), 'en')
        self.assertEqual(detect('شو رأيك بهالسعر؟ https://shop.example/iphone-17-pro-max-256gb'), 'ar')


if __name__ == '__main__':
    unittest.main()
