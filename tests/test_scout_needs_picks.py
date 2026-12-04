"""#477: a needs answer shows at most three picks, each with a reason tied to the stated use; the other
suitable offers stay visible as other options, and a pick above an approximate budget is explained.

Offline: one synthetic Shopify shop with five suitable monitors, a scripted model for design A (the tool
loop) and a role-answering model for design C (the team). No network, no paid model calls.
"""
from decimal import Decimal
import unittest

import httpx2

from app.scout.agent import RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.pipeline import ScoutPipeline
from app.scout.shops import Shop
from app.scout.web import SafeWeb

from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401  no real catalogue cache
from tests.test_scout import NOW, PUBLIC, ScriptedProvider, step
from tests.test_scout_pipeline import RoleProvider

SHOP = Shop('screenhub', 'Screen Hub', 'https://screenhub.example', platform='shopify', country='LB',
            city='Beirut', currency='USD', provenance='test')
# Five suitable 27-inch monitors, cheapest first. The approximate budget below is USD 200.
MONITORS = [('nova-27', 'Nova 27-inch IPS Monitor N27Q', 16000), ('kite-27', 'Kite 27-inch IPS Monitor K27',
            18500), ('orbit-27', 'Orbit 27-inch IPS Monitor O27F', 21500), ('lumen-27', 'Lumen 27-inch IPS Monitor L27',
            24000), ('vista-27', 'Vista 27-inch IPS Monitor V27H', 26000)]
REQUEST = dict(text='A 27-inch monitor for home office work, around $200', mode='delivery', destination='Beirut')
REQUIREMENT = '27-inch screen for office work'


def product_js(n, handle, title, cents):
    return dict(id=n, title=title, vendor=title.split()[0], type='Monitor', options=[dict(name='Condition')],
                description='<p>27-inch IPS panel for office work.</p>',
                variants=[dict(id=11, title='Brand New', option1='Brand New', price=cents, compare_at_price=None,
                               available=True, sku=handle.upper())])


def handler(request: httpx2.Request) -> httpx2.Response:
    path = request.url.path
    if request.url.host != 'screenhub.example' or path == '/robots.txt':
        return httpx2.Response(404, text='none')
    if path == '/meta.json':
        return httpx2.Response(200, json=dict(name='Screen Hub', country='LB', city='Beirut', currency='USD',
                                              myshopify_domain='screenhub.myshopify.com'))
    if path == '/search/suggest.json':
        return httpx2.Response(200, json=dict(resources=dict(results=dict(products=[
            dict(title=title, url=f'/products/{handle}', price=f'{cents / 100:.2f}', available=True)
            for handle, title, cents in MONITORS]))))
    for n, (handle, title, cents) in enumerate(MONITORS, 1):
        if path == f'/products/{handle}.js':
            return httpx2.Response(200, json=product_js(n, handle, title, cents))
    return httpx2.Response(404, text='not found')


def web() -> SafeWeb:
    return SafeWeb(transport=httpx2.MockTransport(handler), resolver=lambda h, p: [PUBLIC],
                   sleep=lambda s: None, min_interval_s=0, wall_clock=lambda: NOW)


def offer_claim(obs, title):
    return dict(obs=obs, variant_id='11', identity='exact', identity_reason='a 27-inch IPS screen suits office work',
                condition='new', condition_quote='Brand New', condition_obs=None,
                requirements=[dict(requirement=REQUIREMENT, status='met', evidence_obs=obs, quote='27-inch')],
                delivery_obs=None, delivery_quote=None, delivery_fee_usd=None, free_delivery_over_usd=None,
                vat_quote=None, price_quote=None)


# The model recommends all five, as the answers that were graded PARTIAL did.
FIVE_PICKS = ('My picks at Screen Hub: the Nova at USD 160.00, the Kite at USD 185.00, the Orbit at USD 215.00, '
              'the Lumen at USD 240.00 and the Vista at USD 260.00.')


class DesignATests(unittest.TestCase):
    def run_agent(self, message=FIVE_PICKS):
        w = web()
        fin = dict(status='offers', request_kind='needs', message=message, question=None, budget_max_usd=None,
                   offers=[offer_claim(f'P{n}', title) for n, (_, title, _) in enumerate(MONITORS, 1)])
        agent = ScoutAgent(ScriptedProvider([
            step('open', [dict(tool='open', url=f'https://screenhub.example/products/{h}') for h, _, _ in MONITORS]),
            step('done', final_=fin)]), web=w, search=ShopSearch(w, [SHOP]), config=RunConfig(max_turns=4))
        return agent.run(dict(REQUEST))

    def test_a_needs_answer_shows_at_most_three_picks_each_with_a_reason(self):
        result = self.run_agent()
        self.assertEqual(result.status, 'offers')
        best = [o for o in result.offers if o.tier == 'best']
        self.assertEqual([o.price for o in best], [Decimal('160.00'), Decimal('185.00'), Decimal('215.00')])
        others = [o for o in result.offers if o.tier == 'alternative']
        self.assertEqual([o.price for o in others], [Decimal('240.00'), Decimal('260.00')])
        # The model's five-pick summary is replaced by the code-written picks, each with its reason.
        self.assertNotIn('My picks', result.message)
        picks = [line for line in result.message.splitlines() if line.startswith('- ')]
        self.assertEqual(len(picks), 3)
        for line in picks:
            self.assertIn(f'Why: meets {REQUIREMENT} ("27-inch")', line)
        self.assertIn('Other options (not among the top picks):', result.message)
        self.assertTrue(any('more than three picks' in w for w in result.warnings))

    def test_a_pick_above_an_approximate_budget_is_explained(self):
        result = self.run_agent()
        self.assertIn('USD 215.00, USD 15.00 above your budget of around USD 200', result.message)
        self.assertNotIn('USD 240.00, USD 40.00 above', result.message)   # not a pick: no explanation needed

    def test_a_summary_with_three_picks_is_kept(self):
        three = 'Top picks at Screen Hub: Nova USD 160.00, Kite USD 185.00 and Orbit USD 215.00, all 27-inch.'
        result = self.run_agent(three)
        self.assertTrue(result.message.startswith(three))
        self.assertFalse(any('more than three picks' in w for w in result.warnings))


class DesignCTests(unittest.TestCase):
    ORCH = dict(status='search', kind='needs', explanation='', search_brief='27-inch office monitor',
                requirements=[REQUIREMENT], link=None)

    @staticmethod
    def judge(data):
        return dict(items=[dict(obs=row['obs'], match='exact', variant_id=row['variants'][0]['variant_id'],
                                reason='27-inch IPS screen for office work', condition='new',
                                condition_quote='Brand New',
                                requirements=[dict(requirement=REQUIREMENT, status='met', evidence_obs=row['obs'],
                                                   quote='27-inch')])
                           for row in data['listings']])

    def run_team(self, message=FIVE_PICKS):
        w = web()
        provider = RoleProvider(OrchPlan=self.ORCH, Queries=dict(queries=['27 inch monitor']),
                                Picks=dict(indexes=[0, 1, 2, 3, 4]), Judgements=self.judge,
                                Review=dict(action='finish', search_brief='', message=message))
        return ScoutPipeline(provider, web=w, search=ShopSearch(w, [SHOP]), orchestrator='llm',
                             per_shop=5).run(dict(REQUEST))

    def test_the_team_answer_shows_at_most_three_picks_each_with_a_reason(self):
        result = self.run_team()
        best = [o for o in result.offers if o.tier == 'best']
        self.assertEqual(len(best), 3, [(o.title, o.tier) for o in result.offers])
        self.assertEqual(len([o for o in result.offers if o.tier == 'alternative']), 2)
        self.assertNotIn('My picks', result.message)
        lines = result.message.splitlines()
        start = next(i for i, line in enumerate(lines) if line.startswith('Confirmed offers'))
        rows = [line for line in lines[start + 1:start + 4]]
        self.assertTrue(all(line.startswith('- ') and 'Why: meets' in line for line in rows), rows)
        self.assertEqual(lines[start + 4], 'Other options (not among the top picks):')
        self.assertIn('USD 15.00 above your budget of around USD 200', result.message)


class PickRuleTests(unittest.TestCase):
    def test_an_offer_with_no_reason_is_not_a_pick(self):
        from app.scout.picks import NO_REASON, limit_picks
        from tests.test_scout_team_reply import card
        silent = card('best', '90.00', shop='Quiet Shop', complete=True)   # no requirement met, no note
        noted = card('best', '95.00', shop='Note Shop', complete=True)
        noted.identity_reason = 'quiet fan for a home office'
        out = limit_picks([silent, noted], 'needs')
        self.assertEqual([(o.shop, o.tier) for o in out], [('Note Shop', 'best'), ('Quiet Shop', 'alternative')])
        self.assertIn(NO_REASON, silent.downgrades)

    def test_when_no_offer_has_a_reason_the_first_stays_a_labelled_pick(self):
        # #610: an answerable needs request ended with no pick when no checked offer had a reason.
        from app.scout.picks import NO_REASON, UNCONFIRMED_USE, limit_picks, picks_lines
        from tests.test_scout_team_reply import card
        first = card('best', '90.00', shop='Quiet Shop', complete=True)
        second = card('best', '95.00', shop='Other Shop', complete=True)
        out = limit_picks([first, second], 'needs')
        self.assertEqual([(o.shop, o.tier) for o in out], [('Quiet Shop', 'best'), ('Other Shop', 'alternative')])
        self.assertIn(UNCONFIRMED_USE, first.gaps)
        self.assertIn(NO_REASON, second.downgrades)
        self.assertIn('how it suits your use is not confirmed', picks_lines(out)[0])
        # Nothing else is relaxed: no "best" offer, no pick.
        alt = card('alternative', '80.00', shop='Near Shop', complete=False)
        self.assertEqual([o.tier for o in limit_picks([alt], 'needs')], ['alternative'])

    def test_exact_model_requests_keep_every_matching_shop(self):
        from app.scout.picks import limit_picks
        from tests.test_scout_team_reply import card
        cards = [card('best', f'{100 + n}.00', shop=f'Shop {n}', complete=True) for n in range(5)]
        self.assertEqual([o.tier for o in limit_picks(cards, 'exact')], ['best'] * 5)

    def test_approximate_and_hard_budgets(self):
        from app.scout.picks import approximate_budget
        self.assertEqual(approximate_budget('a laptop for coding, around $1,000'), Decimal('1000'))
        self.assertEqual(approximate_budget('earbuds for the gym about 80 USD'), Decimal('80'))
        self.assertIsNone(approximate_budget('a phone under $500 with a good camera'))   # a hard ceiling
        self.assertIsNone(approximate_budget('a 27-inch monitor for office work'))


if __name__ == '__main__':
    unittest.main()
