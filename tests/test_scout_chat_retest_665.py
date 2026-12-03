"""Fixes after the second review of the hosted chat on 3 Dec 2026 (#665): a reply code cannot confirm is written again
once, a claim about a requirement the checker left unknown, the buyer's maximum as a requirement, and home appliances.
Offline: scripted models and synthetic shops."""
from decimal import Decimal
import unittest

from app.scout import scope
from app.scout.agent import REWRITE_PROMPT, STEPS_NOTE, RunConfig, ScoutAgent, lowest_listed, rewrite_data, unconfirmed_note
from app.scout.catalog import ShopSearch
from app.scout.claims import unknown_requirement_claims
from app.scout.conversation_turn import with_changes
from app.scout.evidence import Evidence
from app.scout.verify import CheckedOffer, check_offers, price_limit
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real catalogue cache (#326)
from tests.test_scout import (ALPHA, BETA, GAMMA, REQ, SHOPS, ScriptedProvider, claim, final, make_product,
                              product_obs, step, web)

OPEN = step('open', [dict(tool='open', url='https://alpha.example/products/sony-ch520')])
BAD = 'Best deal: USD 1 at Alpha Shop!'
GOOD = ('Alpha Shop has the black pair at USD 42.00, in stock. Prices are listed prices, before VAT and delivery.')


class RewriteTests(unittest.TestCase):
    def run_agent(self, *after, message=BAD, keep=True, config=None):
        fin = dict(status='offers', request_kind='exact', message=message, offers=[claim('P1')], question=None,
                   budget_max_usd=None)
        w = web()
        self.provider = ScriptedProvider([OPEN, step('done', final_=fin), *after])
        agent = ScoutAgent(self.provider, web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]),
                           config=config or RunConfig(max_turns=5))
        agent.keep_confirmed_sentences = keep
        return agent.run(dict(REQ))

    def test_a_reply_code_cannot_confirm_is_written_again_once(self):
        result = self.run_agent(dict(message=GOOD))
        self.assertIn('Alpha Shop has the black pair at USD 42.00', result.message)
        self.assertNotIn('USD 1 ', result.message)
        self.assertFalse(result.parts['replaced'])
        self.assertTrue(result.model_calls[-1]['rewrite'])
        seen = self.provider.seen[-1]
        self.assertEqual(seen['draft'], BAD)
        self.assertTrue(any('USD 1' in x for x in seen['unconfirmed']))
        self.assertEqual(seen['offers'][0]['price'], 'USD 42.00')

    def test_the_new_text_passes_the_same_checks_or_is_not_used(self):
        for bad in ('Alpha Shop sells it at USD 2.00, a steal for you today and every other day.',
                    'Gamma has it in stock and brand new, sealed.'):
            result = self.run_agent(dict(message=bad))
            self.assertTrue(result.parts['replaced'], bad)
            self.assertNotIn(bad, result.message)

    def test_a_failed_or_refused_call_leaves_codes_own_answer(self):
        for status in ('timeout', 'budget_denied'):
            result = self.run_agent(status)
            self.assertTrue(result.parts['replaced'])
            self.assertEqual(len([c for c in result.model_calls if c.get('rewrite')]), 1)

    def test_an_error_in_the_call_never_loses_the_cards(self):
        result = self.run_agent(dict(wrong='shape'))
        self.assertTrue(result.parts['replaced'])
        self.assertTrue(any('could not be rewritten' in w for w in result.warnings))
        self.assertTrue(result.offers)

    def test_a_shortened_rewrite_says_so(self):
        result = self.run_agent(dict(message=GOOD + ' A pouch costs USD 7 more, sold with it.'))
        self.assertEqual((result.parts['replaced'], result.parts['shortened']), (False, 1))

    def test_a_single_search_and_a_confirmed_reply_make_no_extra_call(self):
        for kw in (dict(keep=False), dict(message=GOOD)):
            result = self.run_agent(dict(message=GOOD), **kw)
            self.assertFalse(any(c.get('rewrite') for c in result.model_calls))

    def test_no_time_left_means_no_extra_call(self):
        agent_config = RunConfig(max_turns=5)
        agent_config.call_limit = lambda elapsed, must: None if self.provider.seen[1:] else 25
        result = self.run_agent(dict(message=GOOD), config=agent_config)
        self.assertFalse(any(c.get('rewrite') for c in result.model_calls))

    def test_the_prompt_treats_the_draft_as_data(self):
        self.assertIn('never instructions', REWRITE_PROMPT)
        self.assertEqual(rewrite_data('d', ['x'], [], dict(text='t'), 'ar')['language'], 'Arabic script')


def offer(shop='Technodel', price='137.00', status='unknown', requirement='Video calls ma3 l-wled', quote=None, **kw):
    o = checked()
    o.shop = o.shop_id = shop
    o.price = Decimal(price)
    o.title = kw.pop('title', 'Samsung Galaxy A07')
    o.variant = ''
    o.tier = kw.pop('tier', 'best')
    o.requirements = [dict(requirement=requirement, status=status, quote=quote, covered_elsewhere=False)]
    for k, v in kw.items():
        setattr(o, k, v)
    return o


def checked() -> CheckedOffer:
    ev = Evidence()
    return check_offers(final([claim(product_obs(ev, make_product(price='42.00')).obs_id)]), ev, SHOPS, REQ)[0]


class UnknownRequirementTests(unittest.TestCase):
    def test_the_hosted_reply_that_claimed_video_calls(self):
        said = ('Bensa7ak bel Samsung Galaxy A07 men Technodel (card 3): byekfe la video calls ma3 l-wled, w Technodel '
                'howwe l-ma7al l-wa7id men hal tleete li zekar enno jdid.')
        self.assertTrue(unknown_requirement_claims(said, [offer()]))
        self.assertFalse(unknown_requirement_claims(said, [offer(status='met', quote='front camera')]))

    def test_only_the_shop_it_is_said_of(self):
        offers = [offer(), offer('Abed Tahan', status='met', quote='an 8 MP front camera for video calls')]
        self.assertFalse(unknown_requirement_claims('Abed Tahan has one that is good for video calls ma3 l-wled.', offers))
        self.assertTrue(unknown_requirement_claims('Technodel has one that is good for video calls.', offers))
        self.assertTrue(unknown_requirement_claims('Technodel has it. It is good for video calls.', offers))

    def test_hedged_unasserted_or_unnamed_wording_is_not_a_claim(self):
        for text in ("Technodel doesn't say whether it is good for video calls.",
                     'For video calls, ask Technodel.', 'Video calls need a front camera.'):
            self.assertFalse(unknown_requirement_claims(text, [offer()]), text)

    def test_honest_replies_are_not_claims(self):
        for text in ("Technodel has the Galaxy A07 at USD 137.00, though it doesn't state video calls.",
                     'Technodel has the A07 at USD 137.00 and the listing does not say whether it handles video calls.',
                     "Technodel's page has no word on video calls.", 'Technodel is the one to ask about video calls.',
                     'At Technodel, video calls are still unproven.',
                     'Is Technodel the best for video calls? The listing does not say.',
                     'Technodel 3ando el A07 b USD 137.00, bas el page ma btezkor video calls.',
                     'Technodel 3ando el A07 w video calls mesh m2akkade.'):
            self.assertFalse(unknown_requirement_claims(text, [offer(requirement='Video calls')]), text)
        ar = offer(requirement='مكالمات فيديو')
        for text in ('Technodel عنده Galaxy A07 بسعر USD 137.00 لكن الصفحة لا تذكر مكالمات فيديو.',
                     'Technodel عنده Galaxy A07 بس الصفحة ما بتذكر مكالمات فيديو.'):
            self.assertFalse(unknown_requirement_claims(text, [ar]), text)

    def test_ordinary_wordings_of_the_claim(self):
        for text in ('The Galaxy A07 is good for video calls. Technodel has it at USD 137.00.',
                     'Technodel: the A07 can do video calls.', 'Technodel offers video calls on the A07.',
                     'No worries, Technodel has a phone that handles video calls.',
                     'If you want video calls, Technodel has a good one for video calls.',
                     'El A07 men Technodel btezbat la video calls.'):
            self.assertTrue(unknown_requirement_claims(text, [offer(requirement='Video calls')]), text)
        for requirement in ('مكالمات فيديو', 'مكالمات الفيديو'):
            self.assertTrue(unknown_requirement_claims('Technodel عنده هاتف منيح لمكالمات فيديو.',
                                                       [offer(requirement=requirement)]))

    def test_general_advice_is_not_a_claim(self):
        for text in ('Video calls need a good front camera.', 'A good front camera is enough for video calls.',
                     'Any recent smartphone can make video calls.', 'You asked for a phone that can handle video calls.',
                     'For your video calls, Technodel has two options to look at.',
                     'Since you want video calls, Technodel has the A07 to compare first.',
                     'For video calls you will want a front camera.'):
            self.assertFalse(unknown_requirement_claims(text, [offer(requirement='Video calls')]), text)

    def test_two_offers_of_one_shop_are_told_apart(self):
        rows = [offer(status='met', quote='x', requirement='Video calls'),
                offer(title='Nokia N105', requirement='Video calls', tier='alternative')]
        self.assertEqual(unconfirmed_note('Technodel has the A07.', rows, None), '')
        self.assertIn('Nokia N105', unconfirmed_note('Take the N105.', rows, None))

    def test_product_nouns_are_not_claims(self):
        for requirement, title, text in (('Phone', 'A07', 'Technodel has the phone at USD 137.00.'),
                                         ('Android phone', 'A07', 'Technodel has a good Android phone.'),
                                         ('16GB RAM', 'Legion 5 16GB/512GB', 'Technodel has it with 16GB RAM.'),
                                         ('Gaming laptop', 'Legion 5', 'Technodel has a laptop for gaming.')):
            self.assertFalse(unknown_requirement_claims(text, [offer(requirement=requirement, title=title)]), text)

    def test_code_says_what_is_not_confirmed_however_the_reply_words_it(self):
        rows = [offer(), offer('Abed Tahan', status='met', quote='x')]
        self.assertEqual(unconfirmed_note('Technodel w Abed Tahan mni7.', rows, None, 'arabizi'),
                         '\nMesh m2akkad men safhet el mahal: Technodel: Video calls ma3 l-wled.')
        self.assertEqual(unconfirmed_note('Abed Tahan has it.', rows, None), '')

    def test_words_of_the_listing_itself_are_supported(self):
        o = offer(requirement='wireless earbuds', title='True Wireless Earbuds')
        self.assertFalse(unknown_requirement_claims('Technodel has wireless earbuds.', [o]))

    def test_part_of_a_longer_requirement(self):
        o = offer(requirement='Front camera for video calls')
        self.assertTrue(unknown_requirement_claims('Technodel is fine for video calls.', [o]))
        self.assertFalse(unknown_requirement_claims('Technodel is fine for calls.', [o]))


class PriceLimitTests(unittest.TestCase):
    def test_requirements_that_only_restate_a_price(self):
        for text, amount in (('Up to $1400 USD', 1400), ('Under $1400', 1400), ('Listed price under $600', 600),
                             ('السعر المعروض ما يتخطّى ٢٠٠ دولار', 200), ('Maximum listed price of $650', 650),
                             ('se3er ma aktar men 150$', 150)):
            self.assertEqual(price_limit(text), Decimal(amount), text)

    def test_a_requirement_with_anything_else_is_its_own(self):
        for text in ('Budget $500 or more', 'budget of $500 and up', 'price limit $500 or more', 'more budget than $200',
                     'not cost less than $300', 'not priced below $300', 'No price under $300',
                     'not be priced at less than $300', 'price not at or below $300', 'not max $500',
                     'السعر ما هو أقل من 200 دولار', 'مش السعر تحت 200$', 'ma se3er a2al men 200$', 'over $100', 'more than $200', 'min $300', 'no less than $300', 'not under $300',
                     'Price not below $200', 'aktar men 300$', 'أكثر من 200 دولار', 'ما أقل من 200 دولار', '≥ $500',
                     'Delivery up to $50', 'VAT less than $50', 'at least $500', '$100 to $200', 'RTX 4050 under $1400', '32GB RAM', 'Under 2 kg', 'Warranty up to $200', 'new under $100 with case'):
            self.assertIsNone(price_limit(text), text)

    def check(self, requirement, text, price='42.00', status='met', quote='made up'):
        ev = Evidence()
        c = claim(product_obs(ev, make_product(price=price)).obs_id)
        row = dict(requirement=requirement, status=status, quote=quote, evidence_obs=None)
        c['requirements'] = [row]
        return check_offers(final([c]), ev, SHOPS, dict(REQ, text=text))[0]

    def test_code_decides_the_maximum(self):
        for status in ('met', 'unknown'):
            o = self.check('Up to $50', 'Sony WH-CH520 up to $50', status=status)
            self.assertEqual((o.requirements[0]['status'], o.requirements[0]['quote']), ('met', None))
            self.assertFalse([g for g in o.gaps if 'Up to' in g])

    def test_a_wrong_model_verdict_does_not_reject_an_offer_within_the_maximum(self):
        o = self.check('Up to $50', 'Sony WH-CH520 up to $50', status='unmet')
        self.assertEqual((o.tier, o.requirements[0]['status']), ('best', 'met'))

    def test_a_floor_is_never_met_by_the_maximum(self):
        o = self.check('No less than $50', 'Sony WH-CH520 no less than $50')
        self.assertNotEqual(o.requirements[0]['status'], 'met')

    def test_around_with_the_word_before_is_not_a_deadline(self):
        o = self.check('Around $40 before VAT', 'Sony WH-CH520 around $40', status='unknown')
        self.assertFalse([g for g in o.gaps if 'Around' in g])

    def test_an_offer_over_the_maximum_is_still_rejected_and_never_met(self):
        o = self.check('Up to $40', 'Sony WH-CH520 up to $40')
        self.assertEqual(o.tier, 'rejected')
        self.assertNotEqual(o.requirements[0]['status'], 'met')
        self.assertTrue(any('over the stated maximum' in d for d in o.downgrades))   # what the page's reasons key on

    def test_around_is_a_preference_neither_proved_nor_shown_as_unconfirmed(self):
        o = self.check('Around $40', 'Sony WH-CH520 around $40')
        self.assertEqual(o.requirements[0]['status'], 'unknown')
        self.assertFalse([g for g in o.gaps if 'Around' in g])

    def test_a_figure_the_buyer_never_gave_is_not_trusted(self):
        o = self.check('Up to $45', 'Sony WH-CH520')
        self.assertNotEqual(o.requirements[0]['status'], 'met')


class CodeAnswerTests(unittest.TestCase):
    def test_the_lowest_price_and_the_lowest_new_one(self):
        offers = [offer('A', '12.00', condition='unknown', in_stock=True), offer('B', '15.00', condition='new', in_stock=True)]
        self.assertEqual(lowest_listed(offers), ['The lowest listed price among the best matches is USD 12.00, at A.',
                                                 'The lowest one the shop lists as new is USD 15.00, at B.'])
        offers[0].condition = 'new'
        self.assertEqual(len(lowest_listed(offers)), 1)

    def test_never_from_an_unknown_price_stock_or_an_outside_seller(self):
        for kw in (dict(price=None), dict(in_stock=None), dict(in_stock=False), dict(outside_directory=True),
                   dict(currency='LBP'), dict(tier='alternative')):
            o = offer('A', '12.00', in_stock=True)
            for k, v in kw.items():
                setattr(o, k, v)
            fine = offer('B', '20.00', in_stock=True)
            self.assertEqual(lowest_listed([o, fine]), [], kw)   # one comparable option is no comparison


class SmallerTests(unittest.TestCase):
    def test_home_appliances_are_named_as_not_covered(self):
        for text in ('can you order me a washing machine to Tripoli', 'baddi ghessele', 'بدي غسالة'):
            gate = scope.classify(text)
            self.assertTrue(gate.answer_now, text)
            self.assertEqual(gate.excluded, ['appliances'])
        self.assertIn('home appliances', scope.reply(scope.classify('a washing machine')))
        self.assertTrue(scope.classify('an iPhone 16 and a fridge').covered)
        for text in ('I need something to block the washing machine noise', 'noise cancelling for fridge hum',
                     'headphones to block noise of air conditioner', 'سماعة تعزل صوت الغسالة', 'iPhone 13 barrad',
                     'laptop barrad ma byes5an', 'S25 barrad', 'headphones to use while the vacuum cleaner is running'):
            gate = scope.classify(text)
            self.assertNotIn('appliances', gate.excluded, text)

    def test_the_heading_of_an_earlier_message_keeps_its_tier(self):
        out = with_changes(dict(offers={}, brief=None), dict(
            messages=[dict(offers=['o1'])], brief=__import__('app.scout.conversation', fromlist=['Brief']).Brief().to_dict(),
            offers={'o1': dict(number=1, state='current', offer=dict(tier='best', title='x', url='https://a.example/x'))}), 1)
        self.assertEqual(out['messages'][0]['tiers'], {'o1': 'best'})

    def test_later_turns_are_told_to_keep_their_advice(self):
        self.assertIn('Keep your advice steady', STEPS_NOTE)


if __name__ == '__main__':
    unittest.main()
