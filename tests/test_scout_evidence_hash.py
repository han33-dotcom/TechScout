"""Regression tests (#424): every checked offer is bound to the hash of the response it was read from.

AGENTS.md requires each price, stock, condition and identity claim to be bound to page evidence read in
the current run. ``check_offers`` writes the observation's ``sha256`` into every evidence row of an offer
card. The broken-contract demonstration for #392 showed that no test failed when that hash was dropped.

These tests run both designs (A, the tool loop; C, the team) and both evidence paths of
``check_offers``: structured product data (``P`` observations) and a page-text price quote (``T``
observations). Each hash is also checked against the bytes the synthetic shop sent.

Offline: the synthetic shops and scripted models of tests.test_scout and tests.test_scout_pipeline.
"""
import hashlib
import re
import unittest

import httpx2

from app.scout.agent import RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.pipeline import ScoutPipeline
from app.scout.web import SafeWeb
from tests.test_scout import ALPHA, BETA, GAMMA, NOW, PRODUCT_JS, PUBLIC, ScriptedProvider, claim, handler, step
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401
from tests.test_scout_pipeline import REQ as TEAM_REQ, RoleProvider, judge

HEX64 = re.compile(r'^[0-9a-f]{64}$')

# The team's orchestrator plan, as in tests.test_scout_pipeline.TeamTests.
ORCH = dict(status='search', kind='exact', explanation='', search_brief='Sony WH-CH520, black',
            requirements=['black'], link=None)

# A Gamma page without structured product data: the price can only be quoted from the page text.
H111_URL = 'https://gamma.example/p/h111'
H111_HTML = ('<html><head><title>Logitech H111 headset</title></head>'
             '<body><h1>Logitech H111 headset</h1><p>Price: $13.00</p><p>In stock</p></body></html>')


def page_handler(request: httpx2.Request) -> httpx2.Response:
    if request.url.host == 'gamma.example' and request.url.path == '/p/h111':
        return httpx2.Response(200, text=H111_HTML, headers={'content-type': 'text/html'})
    return handler(request)


def web() -> SafeWeb:
    return SafeWeb(transport=httpx2.MockTransport(page_handler), resolver=lambda h, p: [PUBLIC],
                   sleep=lambda s: None, min_interval_s=0, wall_clock=lambda: NOW)


def sent_sha256(response: httpx2.Response) -> str:
    """The SHA-256 of the bytes the synthetic shop sends for this response."""
    return hashlib.sha256(response.content).hexdigest()


PRODUCT_SHA = sent_sha256(httpx2.Response(200, json=PRODUCT_JS))
PAGE_SHA = sent_sha256(httpx2.Response(200, text=H111_HTML, headers={'content-type': 'text/html'}))


class ObservationHashTests(unittest.TestCase):
    def assert_offers_cite_their_observation(self, public: dict, kind: str) -> dict:
        """Every evidence row of every checked offer carries the 64-hex hash of the observation it cites."""
        observed = {o['obs']: o for o in public['observations']}
        self.assertTrue(public['offers'], 'the run produced no checked offer to check')
        cited = {}
        for offer in public['offers']:
            self.assertTrue(offer['evidence'], f'offer at {offer.get("url")} has no evidence rows')
            for row in offer['evidence']:
                self.assertRegex(row.get('sha256') or '', HEX64)
                self.assertIn(row['obs'], observed)
                self.assertEqual(row['sha256'], observed[row['obs']]['sha256'])
                cited[row['obs']] = observed[row['obs']]
        self.assertIn(kind, {o['kind'] for o in cited.values()})
        return cited

    def agent(self, steps):
        w = web()
        return ScoutAgent(ScriptedProvider(steps), web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]),
                          config=RunConfig(max_turns=3))

    def test_design_a_product_offer_cites_the_sha256_of_the_product_data(self):
        fin = dict(status='offers', request_kind='exact', message='Alpha Shop has it.', offers=[claim('P1')],
                   question=None, budget_max_usd=None)
        result = self.agent([
            step('open', [dict(tool='open', url='https://alpha.example/products/sony-ch520')]),
            step('done', final_=fin)]).run(dict(text='New black Sony WH-CH520'))
        cited = self.assert_offers_cite_their_observation(result.public(), 'product')
        self.assertEqual(cited['P1']['sha256'], PRODUCT_SHA)

    def test_design_a_page_quote_offer_cites_the_sha256_of_the_page(self):
        offer = claim('T1', variant_id='-', price_quote='Price: $13.00', condition='unknown', condition_quote=None)
        fin = dict(status='offers', request_kind='exact', message='Gamma has it.', offers=[offer],
                   question=None, budget_max_usd=None)
        result = self.agent([
            step('open', [dict(tool='open', url=H111_URL)]),
            step('done', final_=fin)]).run(dict(text='Logitech H111 headset'))
        public = result.public()
        cited = self.assert_offers_cite_their_observation(public, 'page')
        self.assertEqual(cited['T1']['sha256'], PAGE_SHA)
        self.assertEqual([o['evidence'][0]['source'] for o in public['offers']], ['page text quote'])

    def test_design_c_team_offers_cite_the_sha256_of_the_product_data(self):
        review = dict(action='finish', search_brief='', message='Alpha Shop has it new in black for USD 42.00.')
        provider = RoleProvider(OrchPlan=ORCH, Queries=dict(queries=['sony wh-ch520']),
                                Picks=dict(indexes=[0, 1, 7]), Judgements=judge, Review=review)
        w = web()
        team = ScoutPipeline(provider, web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), orchestrator='llm')
        cited = self.assert_offers_cite_their_observation(team.run(dict(TEAM_REQ)).public(), 'product')
        alpha = [o for o in cited.values() if o['shop_id'] == 'alpha']
        self.assertTrue(alpha)
        self.assertTrue(all(o['sha256'] == PRODUCT_SHA for o in alpha))


if __name__ == '__main__':
    unittest.main()
