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


    def test_found_the_requested_product_at_a_near_match_is_an_identity_claim(self):
        """#610 S13: the reply said it found the requested model at a shop whose card was another variant."""
        for message in ['I found the iPhone 15 Pro 256GB at East Tech for USD 899.',
                        'East Tech has the iPhone 15 Pro 256GB.',
                        'لقيت iPhone 15 Pro 256GB عند East Tech.',
                        'La2it el iPhone 15 Pro 256GB 3and East Tech.']:
            with self.subTest(message):
                problems = self.bad(message)
                self.assertTrue(any(p.startswith('identity') for p in problems), (message, problems))

    def test_found_wording_that_is_true_hedged_or_about_a_similar_listing_passes(self):
        for message in ['I found the iPhone 15 Pro 256GB at North Mobile.',
                        'North Mobile has the iPhone 15 Pro 256GB in stock.',
                        "I couldn't find the iPhone 15 Pro 256GB at East Tech.",
                        'East Tech has a similar iPhone 15 Pro, with 128GB.',
                        'East Tech has the iPhone 15 Pro 128GB.',          # the listing's own storage, said plainly
                        'I found two good options for your iPhone 15 Pro.',
                        'East Tech has the 128GB model for USD 899.']:
            with self.subTest(message):
                self.assertFalse(any(p.startswith('identity') for p in self.bad(message)), (message, self.bad(message)))

    def test_calling_an_exact_pick_a_different_model_is_an_identity_claim(self):
        """#610 C09: the reply listed its own exact picks as "a different model"."""
        problems = self.bad("North Mobile's iPhone is a different model.")
        self.assertTrue(any(p.startswith('identity') for p in problems), problems)
        for message in ["East Tech's listing is a different model.", "North Mobile's iPhone isn't a different model.",
                        'East Tech is not an option for 256GB.']:
            with self.subTest(message):
                self.assertFalse(any(p.startswith('identity') for p in self.bad(message)), (message, self.bad(message)))


LAPTOP_REQ = dict(text='ZenBook 14 laptop with 16GB RAM and 512GB SSD', mode='delivery', destination='Beirut')


def laptop_offers(ram_status='unknown'):
    """North: a ZenBook 14 512GB whose 16GB RAM requirement the checker left unknown (or unmet)."""
    ev = Evidence()
    v = Variant('1', 'Grey', {'Color': 'Grey'}, Decimal('799.00'), currency='USD', available=True)
    p = product_obs(ev, Product('north', SHOPS['north'].name, 'shopify', '1', 'Asus ZenBook 14 OLED 512GB SSD',
                                'https://north.example/products/zenbook', 'shopify_product_js',
                                'https://north.example/products/zenbook.js', 'h' * 64, NOW, variants=[v]))
    req = dict(requirement='16GB RAM', status=ram_status, evidence_obs=None, quote=None)
    out = check_offers(final([claim(p.obs_id, variant_id='1', identity='near', identity_reason='RAM not shown',
                                    condition='unknown', condition_quote=None, requirements=[req])]),
                       ev, SHOPS, LAPTOP_REQ)
    return out, ev


class SpecAgainstChecksTests(unittest.TestCase):
    """#610 S07: the reply said the listing has the requested RAM while the card's check said it was not confirmed."""

    def test_a_requested_figure_the_checks_left_unconfirmed_is_a_spec_claim(self):
        for status in ('unknown', 'unmet'):
            out, ev = laptop_offers(status)
            for message in ['North Mobile lists it with 16GB RAM and 512GB.', 'It comes with 16GB of RAM at North Mobile.']:
                with self.subTest((status, message)):
                    problems = unsupported_claims(message, out, LAPTOP_REQ, ev)
                    self.assertTrue(any(p.startswith('spec') and '16' in p for p in problems), (message, problems))

    def test_the_listings_own_figure_and_the_request_repeated_pass(self):
        out, ev = laptop_offers('unknown')
        for message in ['North Mobile has the ZenBook 14 with a 512GB SSD.', 'You asked for 16GB RAM.',
                        "North Mobile's page doesn't confirm 16GB RAM."]:
            with self.subTest(message):
                self.assertFalse(any(p.startswith('spec') for p in unsupported_claims(message, out, LAPTOP_REQ, ev)),
                                 message)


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
