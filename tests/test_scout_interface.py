"""Criterion 6 (#386): a malformed model response and stale catalogue state, tested at the interface a buyer uses.

Every test drives the demo page's own endpoint (``POST /api/runs``, then ``GET /api/runs/{id}`` until the run
ends) with the real scout agent loop and code checker, synthetic shops over a mock transport and a scripted
model. ``MalformedModelResponse`` uses the real OpenRouter adapter over a fake wire, booking in a fixture
ledger. No network, retailer, live ledger, catalogue database or paid model is used, and no scout code is
changed. ``DemoPageExample`` is the tool call and reply quoted in docs/grading/tool-contracts.md.
"""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import httpx2
from fastapi.testclient import TestClient

from app.scout import web as web_mod
from app.scout.agent import RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.language import t
from app.scout.server import create_app

from tests.test_failure_matrix import (ALPHA_URL, LedgerCase, Recorder, Scripted, call, claim_for, final_alpha,
                                       finish, make_web, search_alpha, step)
from tests.test_scout import ALPHA, NOW, handler as alpha_handler
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real var/scout-catalog
from tests.test_scout_catalogue_first import Folder
from tests.test_scout_server import SAME, wait

DOC = Path(__file__).resolve().parents[1] / 'docs' / 'grading' / 'tool-contracts.md'
REQUEST = 'New black Sony WH-CH520 headphones'
ROW = dict(title='Sony WH-CH520 Wireless Headphones', url=ALPHA_URL, price='99.00', price_min='99.00', currency='USD',
           available=True, platform='shopify')   # the catalogue snapshot's out-of-date price


def page_client(test: unittest.TestCase, factory) -> TestClient:
    runs = test.enterContext(TemporaryDirectory())
    return TestClient(create_app(agent_factory=factory, runs_dir=Path(runs), allowed_hosts=('testserver',)))


def search_on_page(client: TestClient, text: str = REQUEST) -> dict:
    """What the page does: post the buyer's text, then poll until the run is done or failed."""
    started = client.post('/api/runs', json=dict(text=text), headers=SAME)
    assert started.status_code == 200, started.text
    return wait(client, started.json()['run_id'])


def cards(result: dict) -> list[tuple]:
    return [(o['shop_id'], o['tier'], o['price'], o['identity'], o['complete']) for o in result['offers']]


class DemoPageExample(unittest.TestCase):
    """The one tool call and reply shown under "The interface the user sees" on the contract page."""

    def setUp(self):
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)

    def test_the_documented_tool_call_and_reply(self):
        model = Scripted([search_alpha, final_alpha])

        def factory():
            w = make_web(Recorder())
            return ScoutAgent(model, web=w, search=ShopSearch(w, [ALPHA]), config=RunConfig(max_turns=4))
        done = search_on_page(page_client(self, factory))
        self.assertEqual(done['status'], 'done')
        events = [{k: v for k, v in e.items() if k != 'at_s'} for e in done['events']]
        self.assertEqual(events[:2], [
            dict(kind='turn', turn=1, notes='search', finishing=False,
                 calls=[dict(tool='search', query='sony wh-ch520', shop_ids=['alpha'])]),
            dict(kind='results', turn=1, results=[dict(tool='search', target='sony wh-ch520', hits=1, shops=1)])])

        # What the model read on its second turn: the lead's price next to the product opened in this run.
        seen = model.seen[1]['turns'][0]['results'][0]
        self.assertEqual(seen['call'], dict(tool='search', query='sony wh-ch520', shop_ids=['alpha']))
        result = seen['result']
        self.assertEqual((result['searched_live'], result['failed_shops']), (['alpha'], []))
        self.assertEqual([(h['title'], h['price'], h['in_stock']) for h in result['hits']],
                         [('Sony WH-CH520 Wireless Headphones', '39.00', True)])
        self.assertEqual([(v['variant_id'], v['title'], v['price'], v['available'])
                          for v in result['details'][0]['variants']],
                         [('11', 'Black / Brand New', '42.00', True), ('12', 'White / Brand New', '39.00', False)])

        reply = done['result']
        self.assertEqual(reply['status'], 'offers')
        self.assertEqual(reply['message'].splitlines(), [
            'Alpha Shop has the black pair at USD 42.00.', t('scope', 'en'), t('no_catalogue', 'en')])
        self.assertEqual(cards(reply), [('alpha', 'best', '42.00', 'exact', True)])
        offer = reply['offers'][0]
        self.assertEqual((offer['variant'], offer['condition'], offer['in_stock']), ('Black / Brand New', 'new', True))
        read = offer['evidence'][0]
        self.assertEqual((read['obs'], read['source'], read['observed_at']),
                         ('P1', 'shopify_product_js', NOW.isoformat()))

        # The page quotes these values; a change here must be made there too.
        doc = DOC.read_text(encoding='utf-8')
        for quoted in [*reply['message'].splitlines(), offer['seller_basis'],
                       f"read {read['observed_at']} ({read['source']})",
                       '"calls": [{"tool": "search", "query": "sony wh-ch520", "shop_ids": ["alpha"]}]',
                       '"results": [{"tool": "search", "target": "sony wh-ch520", "hits": 1, "shops": 1}]',
                       '{"variant_id": "11", "title": "Black / Brand New", "price": "42.00"',
                       '"price": "39.00"']:
            self.assertIn(quoted, doc)


class MalformedModelResponse(LedgerCase):
    """Test 1. The model's reply is not valid JSON, or breaks the Step schema, at the real provider adapter."""

    def run_page(self, items, *, max_turns=4):
        shops = Recorder()

        def factory():
            w = make_web(shops)
            return ScoutAgent(self.router(items), web=w, search=ShopSearch(w, [ALPHA]),
                              budget_factory=self.budget_factory, config=RunConfig(max_turns=max_turns))
        done = search_on_page(page_client(self, factory))
        self.assertEqual(done['status'], 'done', done.get('error'))   # never the page's error state
        self.assertIsNone(done['error'])
        return done['result']

    def test_text_that_is_not_json_is_retried_then_answered_honestly(self):
        result = self.run_page([('raw', 'Sure! Here are the best headphones: Alpha Shop, $19')] * 6)
        # Each attempt was the provider's invalid_output; every turn was asked a second time.
        self.assertEqual({c['status'] for c in result['model_calls']}, {'invalid_output'})
        self.assertEqual([c['attempt'] for c in result['model_calls']], [1, 2, 1, 2])
        self.assertEqual(len(self.wire.sent), 4)
        # A recoverable answer: a plain message, no offer card, nothing from the malformed text.
        self.assertTrue(result['fallback'])
        self.assertEqual(result['status'], 'no_match')
        self.assertEqual(result['offers'], [])
        # The message and the warning name the real cause, unusable replies, not time (#429).
        self.assertTrue(result['message'].startswith(t('fallback_replies', 'en') + ' ' + t('fallback_rest_none', 'en')))
        self.assertNotIn('in time', result['message'])
        self.assertEqual(result['warnings'], ['The model did not finish: its replies could not be used; '
                                              'the answer has no listing to show.'])
        self.assertNotIn('19', result['message'])

    def test_a_schema_violating_tool_call_is_rejected_and_the_retry_recovers(self):
        buy = dict(notes='buy it', calls=[call('buy', url=ALPHA_URL)], final=None)   # not one of the four tools
        result = self.run_page([buy, search_alpha, final_alpha])
        self.assertEqual([(c['turn'], c['attempt'], c['status']) for c in result['model_calls']],
                         [(1, 1, 'invalid_output'), (1, 2, 'completed'), (2, 1, 'completed')])
        self.assertNotIn('buy', [c['tool'] for c in result['tool_calls']])   # the bad call never ran
        self.assertFalse(result['fallback'])
        self.assertEqual(cards(result), [('alpha', 'best', '42.00', 'exact', True)])

    def test_malformed_replies_after_products_were_read_show_them_unreviewed(self):
        result = self.run_page([search_alpha] + [('raw', '{"notes": 5, "calls": "open everything"}')] * 6)
        self.assertEqual([c['status'] for c in result['model_calls']], ['completed'] + ['invalid_output'] * 4)
        self.assertTrue(result['fallback'])
        self.assertTrue(result['message'].startswith(t('fallback_replies', 'en') + ' ' + t('fallback_rest_related', 'en')))
        self.assertIn('related listings read in this run', result['warnings'][0])
        # Only products read in this run, each labelled a close alternative: none is a checked best match.
        self.assertTrue(result['offers'])
        for offer in result['offers']:
            self.assertNotEqual(offer['tier'], 'best')
            self.assertEqual(offer['identity'], 'near')
            self.assertFalse(offer['complete'])
            self.assertEqual([e['obs'] for e in offer['evidence']], ['P1'])
            self.assertIn('Not reviewed', offer['identity_reason'])

    def test_valid_json_with_invented_evidence_never_shows_an_offer(self):
        invented = step('done', final=finish('Alpha Shop has it new at USD 19.00, in stock.',
                                             [claim_for('P7', '11')]))   # P7 was never observed
        result = self.run_page([search_alpha, invented])
        self.assertFalse(result['fallback'])
        self.assertEqual([o for o in result['offers'] if o['tier'] in ('best', 'alternative')], [])
        self.assertNotIn('19', result['message'])
        self.assertNotEqual(result['status'], 'offers')


def dead_product(request: httpx2.Request) -> httpx2.Response:
    """Alpha Shop after the product left the site: its product data no longer answers."""
    if request.url.host == 'alpha.example' and request.url.path.startswith(('/products/', '/api/ucp')):
        return httpx2.Response(404, text='not found')
    return alpha_handler(request)


class StaleCatalogueState(unittest.TestCase):
    """Test 2. The daily catalogue snapshot says USD 99.00; the shop's live product says USD 42.00."""

    def setUp(self):
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)

    def run_page(self, age_h, steps, shop=alpha_handler):
        folder = Folder(self).add('alpha', [dict(ROW)], age_h=age_h)
        shops = Recorder(shop)

        def factory():
            w = make_web(shops)
            search = ShopSearch(w, [ALPHA], cache_dir=folder.path, now=lambda: NOW)
            return ScoutAgent(Scripted(steps), web=w, search=search, config=RunConfig(max_turns=3))
        done = search_on_page(page_client(self, factory))
        self.assertEqual(done['status'], 'done', done.get('error'))
        return done['result'], shops

    def test_a_stale_snapshot_is_searched_live_and_the_buyer_is_told(self):
        result, shops = self.run_page(40, [search_alpha, final_alpha])
        self.assertGreater(shops.count('/search/suggest.json'), 0)   # asked live, not read from the old file
        self.assertEqual(result['searches'][0]['searched_live'], dict(alpha='stale'))
        # With no shop on a fresh snapshot, the buyer gets the one generic line rather than a list of shops.
        self.assertEqual(result['message'].splitlines()[-1], t('no_catalogue', 'en'))
        self.assertEqual(cards(result), [('alpha', 'best', '42.00', 'exact', True)])
        self.assertNotIn('99', result['message'])

    def test_a_fresh_snapshot_with_an_old_price_shows_the_live_price_and_its_read(self):
        result, shops = self.run_page(5, [search_alpha, final_alpha])
        self.assertEqual(shops.count('/search/suggest.json'), 0)     # searched in the catalogue file
        self.assertEqual(result['searches'][0]['searched_live'], {})
        self.assertEqual(result['searches'][0]['top'][0]['price'], '99.00')   # the snapshot's lead price
        self.assertGreater(shops.count('/products/sony-ch520'), 0)   # the product read live in this run
        self.assertEqual(cards(result), [('alpha', 'best', '42.00', 'exact', True)])
        read = result['offers'][0]['evidence'][0]
        self.assertEqual((read['source'], read['observed_at']), ('shopify_product_js', NOW.isoformat()))
        self.assertNotIn('99', result['message'])

    def test_a_snapshot_offer_whose_live_page_is_gone_is_not_confirmed(self):
        # The model saw only the snapshot's lead (USD 99.00) and proposes it, citing a product it never read.
        lead_only = step('done', final=finish('Alpha Shop has the black pair at USD 99.00.', [claim_for('P1', '11')]))
        result, shops = self.run_page(5, [search_alpha, lead_only], shop=dead_product)
        self.assertGreater(shops.count('/products/sony-ch520'), 0)   # the live read was tried and failed
        self.assertEqual(result['observations'], [])
        self.assertEqual(result['offers'], [])
        self.assertNotIn('99', result['message'])
        self.assertTrue(result['message'].startswith(t('none_confirmed', 'en')))
        self.assertEqual(result['status'], 'no_match')


if __name__ == '__main__':
    unittest.main()
