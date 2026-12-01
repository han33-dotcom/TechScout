"""Offline tests for the scope gate (#515, app/scout/scope.py). No network, no paid model calls.

Every request here was written for these tests: none comes from an evaluation set. The gate is code: it decides
whether a request is about TechScout's five categories and which asks it declines, before any search.
"""
import unittest

from app.scout.agent import RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.evidence import Evidence
from app.scout.scope import classify, declined_line, not_covered_line, notes, reject_outside, reply
from app.scout.verify import check_offers
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real var/scout-catalog
from tests.test_scout import ALPHA, BETA, GAMMA, SHOPS, ScriptedProvider, claim, final, make_product, product_obs, \
    step, web
from tests.test_scout_pipeline import RoleProvider, pipeline

FIVE = 'phones, laptops, tablets, monitors, and headphones and earbuds'


class ClassifyTests(unittest.TestCase):
    def assertScope(self, text, excluded=(), declined=(), answer_now=None, covered=None):
        s = classify(text)
        self.assertEqual(s.excluded, list(excluded), text)
        self.assertEqual(s.declined, list(declined), text)
        if answer_now is not None:
            self.assertEqual(s.answer_now, answer_now, text)
        if covered is not None:
            self.assertEqual(s.covered, covered, text)

    def test_out_of_category_products_in_three_languages(self):
        self.assertScope('Xbox Series X price at Lebanese shops?', ['consoles'], answer_now=True)
        self.assertScope('3andkon PS5 slim? adesh se3ra', ['consoles'], answer_now=True)
        self.assertScope('بدي نينتندو سويتش', ['consoles'], answer_now=True)
        self.assertScope('Samsung 65 inch smart TV', ['tvs'], answer_now=True)
        self.assertScope('a good Apple Watch for running', ['watches'], answer_now=True)
        self.assertScope('best camera for vlogging under $600', ['cameras'], answer_now=True)
        self.assertScope('HP laser printer for the office', ['printers'], answer_now=True)
        self.assertScope('طابعة للمكتب', ['printers'], answer_now=True)

    def test_console_and_delivery_quote_together(self):
        # The #481 N16 failure, in requests written here: a console plus a delivery fee to a town.
        for text in ('baddi PlayStation 5 Pro, w adesh el delivery 3a Sour?',
                     'PS5 Pro price and how much is delivery to Tyre',
                     'كم سعر بلايستيشن 5 برو وكم التوصيل الى صور'):
            self.assertScope(text, ['consoles'], ['delivery'], answer_now=True)

    def test_a_covered_product_is_answered_and_its_out_of_scope_asks_declined(self):
        self.assertScope('iPhone 16 price and delivery to Tyre', [], ['delivery'], answer_now=False, covered=True)
        self.assertScope('Galaxy S25 Ultra, can you order it for me?', [], ['ordering'], answer_now=False)
        self.assertScope('otlobli MacBook Air M3 w ba3atle yeh 3al bet', [], ['ordering'], answer_now=False)
        self.assertScope('اطلبلي ايفون 16 برو', [], ['ordering'], answer_now=False)
        self.assertScope('iPad Air, can I pay in installments?', [], ['payment'], answer_now=False)
        self.assertScope('Galaxy Tab S9, fi ta2sit? aw edfa3 cash?', [], ['payment'], answer_now=False)
        self.assertScope('لابتوب لينوفو، في دفع بالتقسيط؟', [], ['payment'], answer_now=False)
        self.assertScope('reserve the Sony WH-1000XM5 for me', [], ['reservation'], answer_now=False)
        self.assertScope('ehjezli AirPods Pro 2', [], ['reservation'], answer_now=False)
        self.assertScope('بدي سماعات سوني، فيكن تحجزولي ياها؟ احجز', [], ['reservation'], answer_now=False)

    def test_a_declined_ask_with_no_product_is_answered_without_searching(self):
        self.assertScope('Do you deliver to Tyre?', [], ['delivery'], answer_now=True)
        self.assertScope('btwasslo 3a Saida?', [], ['delivery'], answer_now=True)

    def test_a_product_named_by_code_alone_is_not_answered_by_the_gate(self):
        # A model code the word lists do not know still goes to the search; only the ask is declined.
        self.assertScope('MLY33 with delivery please', [], ['delivery'], answer_now=False)

    def test_vague_and_needs_requests_in_the_five_categories_pass_untouched(self):
        for text in ('shu ahsan shasha?', 'a nice phone', 'شو احسن شاشة للالعاب', 'laptop for coding around $900',
                     'baddi sama3at la ryade', 'tablet for my kid', 'I can pay up to $500 for a laptop',
                     'baddi laptop, ma baddi edfa3 aktar men 700$', 'بدي ايباد وما بدي ادفع اكتر من ٤٠٠ دولار',
                     'phone with a good camera under $400', 'a laptop with a good keyboard for writing',
                     'something to watch Netflix on'):
            s = classify(text)
            self.assertTrue(s.in_scope, (text, s.public()))
            self.assertFalse(s.answer_now, text)

    def test_a_console_or_tv_named_as_what_a_device_is_for_is_not_excluded(self):
        for text in ('a 27 inch monitor for my PS5', 'PS5 headset under $100', 'headphones for xbox',
                     'shasha lal PS5'):
            self.assertTrue(classify(text).in_scope, text)

    def test_mixed_covered_and_out_of_category_answers_the_covered_part(self):
        self.assertScope('iPhone 16 and a PS5', ['consoles'], answer_now=False, covered=True)
        self.assertScope('a gaming laptop and a Galaxy Watch', ['watches'], answer_now=False, covered=True)

    def test_accessories_policy(self):
        # Asked for as the product: not covered, whatever device it fits.
        for text in ('iPhone 16 Pro Max case', 'case for iPhone 16', 'charger for my MacBook',
                     'screen protector for Galaxy S24', 'كفر ايفون 16', 'shahen la iPhone 15', 'power bank 20000mAh'):
            self.assertScope(text, ['accessories'], answer_now=True)
        # Asked for beside a device: the device is answered and the accessory is said not to be covered.
        self.assertScope('iPhone 16 w case', ['accessories'], answer_now=False, covered=True)
        self.assertScope('Galaxy S25 and a charger', ['accessories'], answer_now=False, covered=True)
        # Describing the device: ignored.
        for text in ('AirPods Pro 2 with charging case', 'iPhone 16 with fast charging',
                     'laptop with a backlit keyboard'):
            self.assertTrue(classify(text).in_scope, text)

    def test_delivery_is_declined_only_in_the_listed_price_scope(self):
        self.assertEqual(classify('Sony WH-CH520 delivered to Batroun', listed=False).declined, [])
        self.assertEqual(classify('Sony WH-CH520 delivered to Batroun').declined, ['delivery'])


class ReplyTests(unittest.TestCase):
    def test_not_covered_reply_names_the_five_categories_in_the_buyer_language(self):
        s = classify('PS5 Pro and delivery to Tyre')
        text = reply(s, 'en')
        self.assertIn("doesn't cover game consoles", text)
        self.assertIn(FIVE, text)
        self.assertIn("doesn't quote delivery fees", text)
        self.assertIn('telefonet, laptops, tablets, monitors', reply(s, 'arabizi'))
        self.assertIn('الهواتف واللابتوبات والأجهزة اللوحية والشاشات والسماعات', reply(s, 'ar'))

    def test_declines_are_one_sentence(self):
        s = classify('iPhone 16, deliver it to Tyre, order it for me and can I pay with card? reserve it')
        self.assertEqual(s.declined, ['delivery', 'ordering', 'payment', 'reservation'])
        line = declined_line(s, 'en')
        self.assertEqual(line.count('.'), 1, line)
        self.assertNotIn('\n', line)
        self.assertEqual(not_covered_line(s, 'en'), '')

    def test_a_declined_ask_alone_asks_for_a_product(self):
        self.assertIn('Tell me which phone', reply(classify('do you deliver to Tyre?'), 'en'))


class OfferTests(unittest.TestCase):
    def offers(self, title, text):
        ev = Evidence()
        p = product_obs(ev, make_product(title=title))
        return check_offers(final([claim(p.obs_id)]), ev, SHOPS, dict(text=text))

    def test_an_out_of_category_listing_is_never_a_pick(self):
        offers = self.offers('Sony PlayStation 5 Pro Console 2TB', 'iPhone 16 and a PS5')
        self.assertIn(offers[0].tier, ('best', 'alternative'))   # the checker would show it; the gate decides
        why = reject_outside(offers, classify('iPhone 16 and a PS5'))
        self.assertEqual(offers[0].tier, 'rejected')
        self.assertFalse(offers[0].complete)
        self.assertTrue(why and 'game consoles' in why[0])

    def test_a_covered_listing_that_names_a_console_stays(self):
        offers = self.offers('SteelSeries Arctis Nova 7 Wireless Headset for PS5', 'PS5 headset')
        self.assertEqual(reject_outside(offers, classify('PS5 headset')), [])
        self.assertEqual(offers[0].tier, 'best')

    def test_accessory_listings_are_rejected_when_the_buyer_named_an_accessory(self):
        text = 'Galaxy S25 and a case'
        offers = self.offers('Samsung Galaxy S25 Silicone Case', text)
        reject_outside(offers, classify(text))
        self.assertEqual(offers[0].tier, 'rejected')
        device = self.offers('Samsung Galaxy S25 256GB', text)
        self.assertEqual(reject_outside(device, classify(text)), [])


def agent(steps):
    w = web()
    provider = ScriptedProvider(steps)
    return ScoutAgent(provider, web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=5)), \
        provider


class AgentGateTests(unittest.TestCase):
    def test_out_of_category_request_gets_a_plain_reply_with_no_search_and_no_picks(self):
        scout, provider = agent([])
        result = scout.run(dict(text='baddi PS5 Pro w adesh el delivery 3a Sour?'))
        self.assertEqual(result.status, 'out_of_scope')
        self.assertEqual(result.offers, [])
        self.assertEqual(provider.seen, [])            # no model call
        self.assertEqual(result.tool_calls, [])        # no search
        self.assertIn('consoles', result.message)
        self.assertIn('telefonet, laptops, tablets, monitors', result.message)   # Arabizi, as the buyer wrote
        self.assertIn('delivery', result.message)
        self.assertEqual(result.public()['scope']['excluded'], ['consoles'])

    def test_in_scope_part_is_answered_and_the_delivery_quote_declined(self):
        fin = dict(status='offers', request_kind='exact', message='Alpha Shop has the Sony WH-CH520 at USD 42.',
                   offers=[claim('P1')], question=None, budget_max_usd=None)
        scout, provider = agent([step('open', [dict(tool='open', url='https://alpha.example/products/sony-ch520')]),
                                 step('done', final_=fin)])
        result = scout.run(dict(text='Sony WH-CH520 headphones price, and the delivery fee to Tyre'))
        self.assertEqual(result.status, 'offers')
        self.assertTrue(any(o.tier == 'best' for o in result.offers))
        self.assertIn("doesn't quote delivery fees", result.message)
        self.assertIn('Declined by code', provider.seen[0]['request']['scope'])

    def test_a_vague_in_scope_request_still_reaches_the_clarify_path(self):
        fin = dict(status='clarify', request_kind='needs', message='What is it for, and what is your budget?',
                   offers=[], question='What will you use the screen for, and what is your budget?',
                   budget_max_usd=None)
        scout, provider = agent([step('clarify', final_=fin)])
        result = scout.run(dict(text='shu ahsan shasha?'))
        self.assertEqual(result.status, 'clarify')
        self.assertEqual(len(provider.seen), 1)
        self.assertNotIn('scope', provider.seen[0]['request'])
        self.assertEqual(result.message, fin['question'])

    def test_pipeline_answers_out_of_scope_requests_from_code_too(self):
        provider = RoleProvider()
        result = pipeline(provider).run(dict(text='Samsung 55 inch TV'))
        self.assertEqual(result.status, 'out_of_scope')
        self.assertEqual(provider.seen, [])
        self.assertIn(FIVE, result.message)


if __name__ == '__main__':
    unittest.main()
