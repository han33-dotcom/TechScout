"""Offline tests for the code check on the model's summary (#414): stock, condition, identity, price rank and
spec claims must be supported by the offers checked in this run, or the buyer gets the deterministic summary.

Synthetic shops and a scripted model only: no network, no paid model calls, no evaluation requests.
"""
from decimal import Decimal
import unittest

from app.scout.agent import CLAIMS_WARNING, RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.claims import unsupported_claims
from app.scout.evidence import Evidence
from app.scout.shops import Shop
from app.scout.storefronts import Product, Variant
from app.scout.verify import check_offers

from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401  (no real catalogue cache)
from tests.test_scout import (ALPHA, BETA, GAMMA, NOW, REQ as SONY_REQ, ScriptedProvider, claim, final,
                              product_obs, step, web)
from tests.test_scout_pipeline import RoleProvider, TeamTests, judge, pipeline

SHOPS = {sid: Shop(sid, name, f'https://{sid}.example', platform='shopify', country='LB', city='Beirut',
                   currency='USD', provenance='test')
         for sid, name in (('north', 'North Mobile'), ('south', 'South Phones'), ('east', 'East Tech'))}
REQ = dict(text='iPhone 15 Pro 256GB', mode='delivery', destination='Beirut')


def phone(shop, title, variant, price, *, available=True, options=None, description=''):
    v = Variant('1', variant, options or {'Color': variant}, Decimal(price), currency='USD', available=available)
    return Product(shop, SHOPS[shop].name, 'shopify', '1', title, f'https://{shop}.example/products/iphone',
                   'shopify_product_js', f'https://{shop}.example/products/iphone.js', 'h' * 64, NOW,
                   description=description, variants=[v])


def offers():
    """North: exact, new, in stock, USD 999. South: exact, condition and stock not published, USD 1049.
    East: the 128GB model (a near alternative), USD 899."""
    ev = Evidence()
    north = product_obs(ev, phone('north', 'Apple iPhone 15 Pro 256GB', 'Natural Titanium / Brand New', '999.00',
                                  options={'Color': 'Natural Titanium', 'Condition': 'Brand New'},
                                  description='6.1-inch Super Retina XDR display with ProMotion up to 120Hz.'))
    south = product_obs(ev, phone('south', 'Apple iPhone 15 Pro 256GB', 'Black Titanium', '1049.00', available=None))
    east = product_obs(ev, phone('east', 'Apple iPhone 15 Pro 128GB', 'Blue Titanium', '899.00'))
    out = check_offers(final([claim(north.obs_id, variant_id='1', condition_quote='Brand New'),
                              claim(south.obs_id, variant_id='1', condition='unknown', condition_quote=None),
                              claim(east.obs_id, variant_id='1', identity='near', identity_reason='128GB, not 256GB',
                                    condition='unknown', condition_quote=None)]),
                       ev, SHOPS, REQ)
    return out, ev


class SummaryClaimTests(unittest.TestCase):
    def setUp(self):
        self.offers, self.evidence = offers()
        by = {o.shop_id: o for o in self.offers}
        # The fixture is what the tests assume: code decided these facts from the synthetic listings.
        self.assertEqual((by['north'].tier, by['north'].in_stock, by['north'].condition, by['north'].identity),
                         ('best', True, 'new', 'exact'))
        self.assertEqual((by['south'].tier, by['south'].in_stock, by['south'].condition, by['south'].identity),
                         ('best', None, 'unknown', 'exact'))
        self.assertEqual((by['east'].tier, by['east'].identity), ('alternative', 'near'))

    def bad(self, message):
        return unsupported_claims(message, self.offers, REQ, self.evidence)

    def test_unsupported_claims_are_caught(self):
        cases = {
            'stock': ['South Phones has it in stock.',
                      'South Phones lists it at USD 1049. It is in stock and ready to ship.',
                      'All three are in stock.',
                      'متوفر عند South Phones.'],
            'condition': ["South Phones' iPhone is brand new.", 'Both 256GB listings are sealed.',
                          'East Tech sells it new.'],
            'identity': ['East Tech is an exact match.', 'All three are exactly the model you asked for.'],
            'price rank': ['South Phones is the cheapest at USD 1049.', 'South Phones is cheaper than North Mobile.',
                           'South Phones has the lowest price.'],
            'spec': ['Both are the 512GB model.', 'East Tech has the 256GB version.', 'North Mobile has the Pro Max.',
                     'South Phones has a 120Hz display.', 'North Mobile sells the 6.7-inch model.'],
        }
        for label, messages in cases.items():
            for message in messages:
                problems = self.bad(message)
                self.assertTrue(problems, message)
                self.assertTrue(any(p.startswith(label) for p in problems), (message, problems))

    def test_supported_claims_pass(self):
        for message in [
            'North Mobile has the iPhone 15 Pro 256GB in stock, brand new, for USD 999 - the cheapest exact match.',
            'North Mobile is cheaper than South Phones.',
            'North Mobile has a 120Hz display.',                       # from the listing's own description
            'East Tech has the 128GB model for USD 899; it is in stock.',
            'Both North Mobile and South Phones list the 256GB model.',
            'The cheapest option overall is East Tech, but it is the 128GB model.',
        ]:
            self.assertEqual(self.bad(message), [], message)

    def test_advice_hedges_and_denials_pass(self):
        for message in [
            "Prices are the shops' listed prices as shown. We don't check VAT or delivery.",
            'I recommend North Mobile; buy on the shop\'s own site.',
            'If you need more storage, consider waiting for a 512GB model to come back.',
            'You asked for 256GB; East Tech only has a smaller one.',
            "I couldn't verify that South Phones' listing is new, and its stock is not published.",
            'Check with South Phones whether it is in stock before you go.',
            'South Phones is not the cheapest.',
            'غير متوفر عند South Phones.',
            'Apple calls it the new iPhone 15 Pro.',
        ]:
            self.assertEqual(self.bad(message), [], message)

    def test_a_tag_repeated_as_new_is_a_condition_claim(self):
        """#610 S07: the reply said 'It's tagged "New"' while the card said condition not stated."""
        for message in ['South Phones\' iPhone is tagged "New".', 'South Phones has it tagged as new.',
                        'At South Phones it’s tagged “New,” at USD 1049.', 'South Phones lists it as “New”.',
                        "South Phones' listing is labelled new."]:
            with self.subTest(message):
                problems = self.bad(message)
                self.assertTrue(any(p.startswith('condition') for p in problems), (message, problems))

    def test_a_quoted_new_on_a_new_card_and_new_arrivals_pass(self):
        for message in ['North Mobile tags it "New" and has it in stock.', 'South Phones has new arrivals weekly.',
                        'East Tech has a newer model too.']:
            with self.subTest(message):
                self.assertFalse(any(p.startswith('condition') for p in self.bad(message)), message)


class AgentSummaryTests(unittest.TestCase):
    """Design A: the model's final.message is replaced by the deterministic summary when a claim fails."""

    def run_with(self, message):
        fin = dict(status='offers', request_kind='exact', message=message, offers=[claim('P1')],
                   question=None, budget_max_usd=None)
        w = web()
        agent = ScoutAgent(ScriptedProvider([step('open', [dict(tool='open', url='https://alpha.example/products/sony-ch520')]),
                                             step('done', final_=fin)]),
                           web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=5))
        return agent.run(dict(SONY_REQ))

    def test_a_supported_summary_is_kept(self):
        result = self.run_with('Alpha Shop has the black pair in stock, brand new, at USD 42.00.')
        self.assertTrue(result.message.startswith('Alpha Shop has the black pair in stock'), result.message)
        self.assertFalse(any(w.startswith(CLAIMS_WARNING) for w in result.warnings))

    def test_an_unsupported_summary_never_reaches_the_buyer(self):
        for message in ['Alpha Shop has the 256GB edition in stock at USD 42.00.',
                        'Alpha Shop has it at USD 42.00, the cheapest of 5 shops; Beta Store has it in stock too.',
                        'Alpha Shop has the Pro version at USD 42.00.']:
            result = self.run_with(message)
            self.assertNotIn(message, result.message)
            self.assertTrue(any(w.startswith(CLAIMS_WARNING) for w in result.warnings), result.warnings)
            # The fallback says what was checked: the checked card with its price.
            self.assertIn('42.00', result.message)


class TeamSummaryTests(unittest.TestCase):
    """Design C: the orchestrator's words are dropped and only the checked cards are shown."""

    def team(self, review):
        provider = RoleProvider(OrchPlan=TeamTests.ORCH, Queries=dict(queries=['sony wh-ch520']),
                                Picks=dict(indexes=[0, 1, 7]), Judgements=judge, Review=review)
        return provider, pipeline(provider, orchestrator='llm')

    def test_the_orchestrators_unsupported_claim_is_dropped(self):
        message = 'Alpha Shop has the 512GB version, brand new and in stock.'
        provider, team = self.team(dict(action='finish', search_brief='', message=message))
        result = team.run(dict(SONY_REQ))
        self.assertNotIn(message, result.message)
        self.assertTrue(any(w.startswith(CLAIMS_WARNING) for w in result.warnings), result.warnings)
        self.assertIn('42.00', result.message)

    def test_the_orchestrators_supported_claim_is_kept(self):
        message = 'Alpha Shop has it brand new and in stock: the cheapest exact match at USD 42.00.'
        provider, team = self.team(dict(action='finish', search_brief='', message=message))
        result = team.run(dict(SONY_REQ))
        self.assertTrue(result.message.startswith(message), result.message)


if __name__ == '__main__':
    unittest.main()
