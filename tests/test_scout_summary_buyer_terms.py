"""#512: the summary check keeps the buyer's own words, and the code-written summary keeps the full answer.

Patterns from the #481 check (written here with made-up products; no evaluation request or expectation is used):

* the buyer's own device or excluded variant repeated in the summary ("for your Zephyr Book Air", "not the older
  144Hz version") and a requested term on a substitute ("Wi-Fi") are not claims the model added;
* a two-product request keeps both products when the summary is replaced;
* a requested order ("which has the longest warranty?") is kept;
* near substitutes the assistant proposed are kept, labelled with how they differ.

Claims the model adds beyond the evidence are still caught. Synthetic shops, offline, no model calls.
"""
from decimal import Decimal
import unittest

from app.scout.agent import CLAIMS_WARNING, RunConfig, ScoutAgent, deterministic_message, substitutes
from app.scout.catalog import ShopSearch
from app.scout.claims import unsupported_claims
from app.scout.evidence import Evidence
from app.scout.language import t
from app.scout.order import requested_order, warranty_months
from app.scout.verify import CheckedOffer, Final, check_offers
from tests.test_scout import ALPHA, BETA, GAMMA, REQ as SONY_REQ, ScriptedProvider, claim, final, product_obs, step, web
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401  (no real catalogue cache)
from tests.test_scout_summary_claims import SHOPS, phone


def checked(request, *listings):
    """Check synthetic listings: each is (shop, title, variant, price, claim overrides)."""
    ev = Evidence()
    claims = []
    for shop, title, variant, price, overrides in listings:
        obs = product_obs(ev, phone(shop, title, variant, price))
        claims.append(claim(obs.obs_id, variant_id='1', **overrides))
    return check_offers(final(claims), ev, SHOPS, request), ev


class BuyerTermsTests(unittest.TestCase):
    def test_the_buyers_own_device_is_not_a_claim(self):
        req = dict(text='I have a Zephyr Book Air. I want a new 24 inch USB-C monitor that charges it, under $300.')
        offers, ev = checked(req, ('north', 'Brightline B24 24" USB-C Monitor 65W', 'Black', '249.00', {}))
        for message in ['For your Zephyr Book Air, North Mobile has a 24-inch USB-C monitor at USD 249.',
                        'North Mobile has the Brightline B24, a 24 inch monitor that works with your Book Air.']:
            self.assertEqual(unsupported_claims(message, offers, req, ev, SHOPS), [], message)
        # A spec the buyer did not state is still checked against the listing.
        self.assertTrue(unsupported_claims('North Mobile has a 27-inch monitor.', offers, req, ev, SHOPS))
        self.assertTrue(unsupported_claims('North Mobile has the Pro model.', offers, req, ev, SHOPS))

    def test_the_buyers_excluded_variant_is_not_a_claim(self):
        req = dict(text='Price of a new Kestrel K27 monitor? The 200Hz one, not the older 144Hz version.')
        offers, ev = checked(req, ('north', 'Kestrel K27 27-inch QHD 200Hz Gaming Monitor', 'Black', '329.00', {}))
        for message in ['North Mobile has the Kestrel K27 200Hz, not the older 144 Hz version.',
                        'North Mobile lists it at USD 329; this is not the 144Hz model.']:
            self.assertEqual(unsupported_claims(message, offers, req, ev, SHOPS), [], message)
        # Said of the offer, the buyer's own figure is still checked: the listing says 200Hz.
        self.assertTrue(unsupported_claims('North Mobile has the 144 Hz version.', offers, req, ev, SHOPS))

    def test_a_requested_term_on_a_substitute(self):
        req = dict(text='Looking for a new Lumen Tab 9 (11 inch, Wi-Fi, 128GB). If nobody has it, what is closest?')
        offers, ev = checked(req, ('east', 'Lumen Tab 10 11" 128GB', 'Grey', '420.00',
                                   dict(identity='near', identity_reason='newer model, same size and storage')))
        for message in ["East Tech's Lumen Tab 10 is the closest: 11-inch, Wi-Fi, 128GB.",
                        'No shop has the Lumen Tab 9 Wi-Fi 128GB any more.']:
            self.assertEqual(unsupported_claims(message, offers, req, ev, SHOPS), [], message)
        # Connectivity and storage the buyer did not ask for are still claims.
        for message in ["East Tech's Lumen Tab 10 has 5G.", "East Tech's Lumen Tab 10 has 256GB."]:
            self.assertTrue(unsupported_claims(message, offers, req, ev, SHOPS), message)

    def test_a_buyer_term_that_the_offer_contradicts_is_still_caught(self):
        req = dict(text='Nova 15 Pro 256GB, or the Lumen Tab 9 Wi-Fi only')
        offers, ev = checked(req,
                             ('north', 'Nova 15 Pro 256GB', 'Black', '999.00', {}),
                             ('east', 'Nova 15 128GB', 'Blue', '799.00',
                              dict(identity='near', identity_reason='the base model with 128GB')),
                             ('south', 'Lumen Tab 9 LTE 128GB', 'Grey', '450.00',
                              dict(identity='near', identity_reason='the LTE model')))
        for message in ['East Tech has the 256GB version.', 'East Tech has the Nova 15 Pro.',
                        "South Phones' Lumen Tab 9 is the Wi-Fi only version."]:
            self.assertTrue(unsupported_claims(message, offers, req, ev, SHOPS), message)
        self.assertEqual(unsupported_claims('North Mobile has the Nova 15 Pro 256GB.', offers, req, ev, SHOPS), [])

    def test_stock_condition_and_identity_words_are_never_exempt(self):
        # The buyer asking for a "new", "in stock" or "exact" item never makes the model's claim true.
        req = dict(text='baddi Nova 15 Pro 256GB jdid, in stock, exact match')
        offers, ev = checked(req, ('south', 'Nova 15 Pro 256GB', 'Black', '1049.00',
                                   dict(condition='unknown', condition_quote=None)))
        for message, label in [('South Phones 3ando Nova 15 Pro jdid.', 'condition'),
                               ('South Phones has it brand new.', 'condition')]:
            problems = unsupported_claims(message, offers, req, ev, SHOPS)
            self.assertTrue(any(p.startswith(label) for p in problems), (message, problems))


def offer(tier, shop, title, price, *, identity='exact', in_stock=True, condition='new', requirements=(),
          downgrades=(), gaps=(), currency='USD'):
    return CheckedOffer(tier=tier, shop=shop, shop_id=shop.lower().replace(' ', ''), title=title, variant='',
                        url=f'https://{shop.lower().replace(" ", "")}.example/p', currency=currency,
                        price=None if price is None else Decimal(price), in_stock=in_stock, condition=condition,
                        identity=identity, identity_reason='', requirements=list(requirements),
                        downgrades=list(downgrades), gaps=list(gaps))


def met(requirement, quote):
    return dict(requirement=requirement, status='met', quote=quote)


def unmet(requirement):
    return dict(requirement=requirement, status='unmet', quote=None)


def fin(kind='exact'):
    return Final(status='offers', request_kind=kind, message='replaced', offers=[], question=None,
                 budget_max_usd=None)


class FallbackKeepsTheAnswerTests(unittest.TestCase):
    def test_a_two_product_request_keeps_both_products(self):
        text = 'I need a new Nova S5 256GB and a pair of Nova Buds Lite. $900 max for both. Best combo?'
        offers = [offer('best', 'North Mobile', 'Nova Buds Lite', '70.00'),
                  offer('unavailable', 'South Phones', 'Nova S5 256GB', '780.00', in_stock=False),
                  offer('rejected', 'East Tech', 'Nova S5 Lite 256GB', '560.00', identity='near',
                        requirements=[unmet('Standard Nova S5'), met('256GB', '256GB')],
                        downgrades=['does not meet: Standard Nova S5'])]
        message = deterministic_message(fin(), offers, 'en', text)
        self.assertIn('Nova Buds Lite', message)
        self.assertIn(t('unavailable', 'en', items='South Phones: Nova S5 256GB (USD 780.00)'), message)
        self.assertIn(t('substitutes', 'en'), message)
        self.assertIn('- East Tech: Nova S5 Lite 256GB - USD 560.00 listed. Differs: Standard Nova S5', message)

    def test_up_to_five_checked_offers_are_kept(self):
        offers = [offer('best', f'Shop {i}', f'Item {i}', f'{100 + i}.00') for i in range(6)]
        message = deterministic_message(fin(), offers, 'en', 'Nova Buds Lite and Nova Pen')
        self.assertIn('Item 4', message)
        self.assertNotIn('Item 5', message)

    def test_the_requested_order_is_kept(self):
        text = 'New 15.6 inch laptop for office work, up to $700. Which one comes with the longest warranty?'
        a = offer('best', 'North Mobile', 'Lumen Book 15 1 Year Warranty', '500.00',
                  requirements=[met('15.6-inch display', '15.6"')])
        b = offer('best', 'East Tech', 'Lumen Book 15 Plus', '650.00',
                  requirements=[met('15.6-inch display', '15.6"'), met('Warranty', '3 Years Warranty')])
        c = offer('best', 'South Phones', 'Lumen Book 15 Slim', '600.00',
                  requirements=[met('15.6-inch display', '15.6"')])
        message = deterministic_message(fin('needs'), [a, b, c], 'en', text)
        self.assertIn(t('order_warranty', 'en'), message)
        lines = [line for line in message.splitlines() if line.startswith('- ')]
        self.assertEqual([line.split(':')[0] for line in lines], ['- East Tech', '- North Mobile', '- South Phones'])
        self.assertIn('warranty 3 years (as listed)', lines[0])
        self.assertIn('warranty 1 year (as listed)', lines[1])
        self.assertIn('warranty not confirmed on the listing', lines[2])

    def test_cheapest_first_for_an_exact_request(self):
        offers = [offer('best', 'North Mobile', 'Nova S5 256GB', '820.00'),
                  offer('best', 'South Phones', 'Nova S5 256GB', '790.00'),
                  offer('alternative', 'East Tech', 'Nova S5 256GB', '805.00', identity='near')]
        message = deterministic_message(fin(), offers, 'en', 'New Nova S5 256GB. Who has the cheapest?')
        shops = [line.split(':')[0] for line in message.splitlines() if line.startswith('- ')]
        self.assertEqual(shops, ['- South Phones', '- East Tech', '- North Mobile'])

    def test_labelled_substitutes_when_nothing_matches(self):
        text = 'Looking for a new Lumen Tab 9 (11 inch, Wi-Fi, 128GB), under $500. If nobody has it, the closest?'
        near = dict(identity='near', downgrades=['does not meet: Lumen Tab 9'],
                    requirements=[unmet('Lumen Tab 9'), met('Wi-Fi model', 'Wi-Fi')])
        offers = [offer('rejected', 'East Tech', 'Lumen Tab 10 11" Wi-Fi 128GB', '420.00', **near),
                  offer('rejected', 'West Store', 'Lumen Tab 9 FE 128GB', '310.00', in_stock=None,
                        condition='unknown', gaps=['new condition is not stated by the shop'], **near),
                  # Not substitutes: over the maximum, used, out of stock, or a different product.
                  offer('rejected', 'North Mobile', 'Lumen Tab 10 Ultra', '900.00', **near),
                  offer('rejected', 'South Phones', 'Lumen Tab 9 128GB', '300.00', condition='used',
                        **dict(near, downgrades=['listing says "used"', 'does not meet: Lumen Tab 9'])),
                  offer('rejected', 'Gamma', 'Lumen Tab 10', '400.00', in_stock=False, **near),
                  offer('rejected', 'Beta Store', 'Lumen Phone 9', '300.00',
                        **dict(near, identity='different'))]
        message = deterministic_message(fin(), offers, 'en', text)
        self.assertTrue(message.startswith(t('none_confirmed', 'en')), message)
        self.assertIn(t('substitutes', 'en'), message)
        self.assertIn('- East Tech: Lumen Tab 10 11" Wi-Fi 128GB - USD 420.00 listed. Differs: Lumen Tab 9', message)
        self.assertIn('- West Store: Lumen Tab 9 FE 128GB - USD 310.00 listed. Differs: Lumen Tab 9. Open questions: '
                      'new condition is not stated by the shop', message)
        for left_out in ('Lumen Tab 10 Ultra', 'South Phones', 'Gamma', 'Lumen Phone 9'):
            self.assertNotIn(left_out, message)
        self.assertEqual([o.shop for o in substitutes(offers)], ['East Tech', 'West Store', 'North Mobile'])

    def test_the_labels_follow_the_buyers_language(self):
        offers = [offer('rejected', 'East Tech', 'Lumen Tab 10', '420.00', identity='near',
                        downgrades=['does not meet: Lumen Tab 9'], requirements=[unmet('Lumen Tab 9')])]
        message = deterministic_message(fin(), offers, 'ar', 'بدي Lumen Tab 9 جديد')
        self.assertIn(t('substitutes', 'ar'), message)
        self.assertIn(t('differs', 'ar'), message)

    def test_requested_orders(self):
        self.assertEqual(requested_order('which one comes with the longest warranty?').key, 'warranty')
        self.assertEqual(requested_order('Who has the cheapest?').key, 'price')
        self.assertEqual(requested_order('shu ar5as wa7ad?').key, 'price')
        self.assertEqual(requested_order('the one with the most storage').key, 'storage')
        self.assertIsNone(requested_order('New Nova S5 256GB, compare shops'))
        self.assertEqual(warranty_months(offer('best', 'A', 'Laptop, 18 Months Warranty', '1.00')), Decimal(18))
        self.assertEqual(warranty_months(offer('best', 'A', 'Laptop (Warranty: 2 years)', '1.00')), Decimal(24))
        self.assertIsNone(warranty_months(offer('best', 'A', 'Laptop 16GB 512GB', '1.00')))


class AgentKeepsTheBuyersWordsTests(unittest.TestCase):
    """Design A end to end: a summary that repeats the buyer's own words is kept (scripted model, offline)."""

    def run_with(self, text, message):
        fin_ = dict(status='offers', request_kind='exact', message=message, offers=[claim('P1')],
                    question=None, budget_max_usd=None)
        w = web()
        agent = ScoutAgent(ScriptedProvider([step('open', [dict(tool='open',
                                                                url='https://alpha.example/products/sony-ch520')]),
                                             step('done', final_=fin_)]),
                           web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=5))
        return agent.run(dict(SONY_REQ, text=text))

    def test_the_buyers_device_is_kept_and_an_added_tier_is_not(self):
        text = SONY_REQ['text'] + ', to use with my 6.1-inch Nova phone'
        kept = 'For your 6.1 inch Nova phone, Alpha Shop has the black pair in stock at USD 42.00.'
        result = self.run_with(text, kept)
        self.assertTrue(result.message.startswith(kept), result.message)
        self.assertFalse(any(w.startswith(CLAIMS_WARNING) for w in result.warnings), result.warnings)
        added = 'Alpha Shop has the Pro version at USD 42.00.'
        result = self.run_with(text, added)
        self.assertNotIn(added, result.message)
        self.assertTrue(any(w.startswith(CLAIMS_WARNING) for w in result.warnings), result.warnings)


if __name__ == '__main__':
    unittest.main()
