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
from app.scout.links import MAX_LINKS, directory_candidates, links_in, login_wall, page_key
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
            return [PUBLIC]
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
                                   ('read', 'OUT_OF_DIRECTORY', None), ('open', None, 'P1')])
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
        self.assertEqual(links_in('https://a.example/' + 'x' * 700), [])   # too long to be a product link
        self.assertEqual(links_in(None), [])

    def test_at_most_two_outside_links_are_read(self):
        case = BuyerLinkCase()
        case.setUp()
        links = ' '.join(f'https://seller.example/p/{n}' for n in ('ch520', 'plain', 'a', 'b'))
        record = case.run_agent(f'Which is cheapest? {links}', [finish('Nothing to add.', [], status='no_match')])
        self.assertEqual(len(record['buyer_links']), MAX_LINKS)
        self.assertEqual(Counter(p for p in case.paths('seller.example') if p != '/robots.txt'),
                         Counter({'/p/ch520': 1, '/p/plain': 1}))

    def test_helpers(self):
        self.assertTrue(login_wall('m.facebook.com') and login_wall('wa.me') and login_wall('www.tiktok.com'))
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
