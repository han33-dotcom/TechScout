"""The buyer's list ("brief"), its code rules and the checker reading it (#582; design section 2 and the 2 Dec evening
revision). Offline: no model, no shop. Changes use the reader test's format (#583)."""
import hashlib
from pathlib import Path
import json
import unittest
from decimal import Decimal

from app.scout.agent import RunConfig, ScoutAgent, listed_prompt
from app.scout.catalog import ShopSearch
from app.scout.conversation import (Brief, BriefError, Change, apply_action, apply_turn, ask, carry_language,
                                    checker_request, first_search_request, turn_scope)
from app.scout.evidence import Evidence
from app.scout.storefronts import Variant
from app.scout.verify import buyer_terms, check_offers
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real catalogue cache (#326)
from tests.test_scout import ALPHA, BETA, GAMMA, SHOPS, ScriptedProvider, claim, final, product_obs, step, web
from tests.test_scout_contract import listing, unstated_claim

OFFERS = {'o1': {'title': 'Sony WH-CH720N'}, 'o2': {'title': 'JBL Tune 770NC'}, 'o3': {'title': 'Samsung Galaxy Buds3'}}


def C(field, value, quote, op='set'):
    return Change(field, op, value, quote)


def turn(brief, n, message, *changes, offers=OFFERS):
    return apply_turn(brief, n, message, list(changes), offers)


def laptop_under_1000():
    out = turn(Brief(), 1, 'I want a laptop under $1000', C('subject', 'laptop', 'laptop'),
               C('max_usd', '1000', 'under $1000'))
    assert out.ask is None and out.brief.max_usd == '1000', out
    return out.brief


class QuoteRuleTests(unittest.TestCase):
    def test_a_change_counts_only_with_a_quote_from_this_message(self):
        out = turn(Brief(), 1, 'I want a laptop', C('subject', 'laptop', 'laptop'),
                   C('use', 'video editing', 'What will you use it for?', 'add'),   # Scout's words
                   C('preferences', 'light', '', 'add'))
        self.assertEqual(out.brief.subject, 'laptop')
        self.assertEqual(out.brief.use, [])
        self.assertEqual([r for _, r in out.refused], ['quote_not_in_message', 'no_quote'])
        self.assertEqual(out.brief.sources['subject'], {'turn': 1, 'quote': 'laptop'})

    def test_every_number_in_the_value_must_be_in_the_quote(self):
        out = turn(Brief(), 1, 'a laptop with lots of RAM',
                   C('requirements', {'text': '32GB RAM', 'hard': True}, 'lots of RAM', 'add'))
        self.assertEqual(out.refused[0][1], 'number_not_in_quote')
        self.assertEqual(out.brief.requirements, [])

    def test_a_hard_requirement_uses_only_the_buyers_words(self):
        # A hard need rejects offers. Words the buyer did not say ("fast") keep it only as a soft need.
        out = turn(Brief(), 1, 'a laptop with at least 16GB RAM',
                   C('requirements', {'text': '16GB RAM', 'hard': True}, 'at least 16GB RAM', 'add'),
                   C('requirements', {'text': '16GB fast RAM', 'hard': True}, 'at least 16GB RAM', 'add'))
        self.assertEqual(out.brief.requirements, [{'text': '16GB RAM', 'hard': True},
                                                  {'text': '16GB fast RAM', 'hard': False}])
        self.assertEqual(out.brief.checker_text(), '16GB RAM')
        # Generic words and units never block a need the buyer did state.
        out = turn(Brief(), 1, 'something to take notes on with a stylus',
                   C('requirements', {'text': 'stylus support', 'hard': True}, 'with a stylus', 'add'))
        self.assertEqual(out.brief.requirements, [{'text': 'stylus support', 'hard': True}])

    def test_words_in_an_arabic_quote_are_checked_by_their_numbers(self):
        b = turn(Brief(), 1, 'a phone with 128GB', C('requirements', {'text': '128GB', 'hard': True}, '128GB', 'add')).brief
        out = turn(b, 2, 'خليها ٢٥٦ جيغا بدل ١٢٨',
                   C('requirements', {'from': '128GB', 'to': '256GB'}, 'خليها ٢٥٦ جيغا بدل ١٢٨', 'replace'))
        self.assertEqual(out.brief.requirements, [{'text': '256GB', 'hard': True}])
        bad = turn(b, 2, 'خليها ٢٥٦ جيغا', C('requirements', {'from': '128GB', 'to': '512GB'}, 'خليها ٢٥٦ جيغا', 'replace'))
        self.assertEqual(bad.refused[0][1], 'number_not_in_quote')
        # A model name from an Arabic quote may not gain a tier the buyer did not say.
        ok = turn(Brief(), 1, 'بدي ايفون ١٦ برو', C('exact_model', 'iPhone 16 Pro', 'ايفون ١٦ برو'))
        self.assertEqual(ok.brief.exact_model, 'iPhone 16 Pro')
        no = turn(Brief(), 1, 'بدي ايفون ١٦', C('exact_model', 'iPhone 16 Pro Max', 'ايفون ١٦'))
        self.assertEqual((no.brief.exact_model, no.refused[0][1]), (None, 'model_words_not_said'))

    def test_a_requirement_is_replaced_by_the_buyers_new_words(self):
        b = turn(Brief(), 1, 'a laptop with 512GB', C('requirements', {'text': '512GB', 'hard': True}, '512GB', 'add')).brief
        out = turn(b, 2, "512 won't be enough after all, go for 1TB",
                   C('requirements', {'from': '512GB', 'to': '1TB'}, "512 won't be enough after all, go for 1TB", 'replace'))
        self.assertEqual(out.brief.requirements, [{'text': '1TB', 'hard': True}])
        self.assertNotIn('512', out.brief.checker_text())

    def test_unknown_fields_ops_and_shapes_are_refused(self):
        out = turn(Brief(), 1, 'a phone', C('colour', 'red', 'a phone'), C('subject', 'phone', 'a phone', 'add'),
                   C('rejected', 'o1', 'a phone', 'add'))
        self.assertEqual([r for _, r in out.refused], ['unknown_field', 'bad_op', 'bad_value'])
        with self.assertRaises(BriefError):
            Change.parse({'field': 'subject', 'value': 'phone'})
        self.assertEqual(Change.parse({'field': 'subject', 'op': 'set', 'value': 'phone', 'quote': 'x'}).value, 'phone')

    def test_the_input_brief_is_not_changed(self):
        brief = laptop_under_1000()
        before = brief.to_dict()
        turn(brief, 2, 'make it $500', C('max_usd', '500', 'make it $500'))
        self.assertEqual(brief.to_dict(), before)

    def test_the_newest_message_wins_for_that_field_only(self):
        brief = laptop_under_1000()
        out = turn(brief, 2, 'actually a tablet', C('subject', 'tablet', 'a tablet'))
        self.assertEqual((out.brief.subject, out.brief.max_usd), ('tablet', '1000'))
        self.assertEqual(turn(brief, 2, 'a fridge', C('subject', 'fridge', 'fridge')).refused[0][1], 'not_a_category')
        self.assertEqual(turn(Brief(), 1, 'earbuds', C('subject', 'earbuds', 'earbuds')).brief.subject, 'earbuds')


class MaximumTests(unittest.TestCase):
    def test_ceiling_words_make_a_hard_maximum_in_three_languages(self):
        for message, quote, amount in (('laptop under $1000', 'under $1000', '1000'),
                                       ('baddi laptop ta7t 700$', 'ta7t 700$', '700'),
                                       ('بدي لابتوب تحت ٧٠٠ دولار', 'تحت ٧٠٠ دولار', '700')):
            out = turn(Brief(), 1, message, C('max_usd', amount, quote))
            self.assertEqual((out.brief.max_usd, out.ask), (amount, None), message)

    def test_a_first_maximum_is_stricter_than_none_and_applies_at_once(self):
        # "not a cent over $70" has no ceiling word code knows; leaving no maximum would loosen the buyer's limit.
        for message, quote in (('wireless earbuds for running, not a cent over $70', 'not a cent over $70'),
                               ('laptop 700$', '700$')):
            out = turn(Brief(), 1, message, C('max_usd', '70' if '70$' not in quote and '$70' in quote else '700', quote))
            self.assertIsNotNone(out.brief.max_usd, message)
            self.assertIsNone(out.ask, message)

    def test_around_is_a_target_and_never_removes_a_maximum(self):
        out = turn(Brief(), 1, 'a laptop around $800', C('max_usd', '800', 'around $800'))
        self.assertEqual((out.brief.max_usd, out.brief.target_usd), (None, '800'))
        out = turn(laptop_under_1000(), 2, 'around 800 is ideal', C('max_usd', None, 'around 800 is ideal'),
                   C('target_usd', '800', 'around 800'))
        self.assertEqual((out.brief.max_usd, out.brief.target_usd), ('1000', '800'))
        self.assertEqual((out.refused[0][1], out.ask.kind), ('removal_not_explicit', 'remove_max'))

    def test_a_lower_amount_replaces_the_maximum_and_stays_hard(self):
        out = turn(laptop_under_1000(), 2, 'Make it $960 instead', C('max_usd', '960', 'Make it $960 instead'))
        self.assertEqual((out.brief.max_usd, out.ask), ('960', None))
        self.assertEqual(out.brief.sources['max_usd']['quote'], 'Make it $960 instead')
        self.assertEqual(out.brief.checker_text(), 'under $960')   # "$1000" has left the checker's text

    def test_raising_must_be_clear_otherwise_scout_asks(self):
        brief = laptop_under_1000()
        out = turn(brief, 2, '$1200 then', C('max_usd', '1200', '$1200'))
        self.assertEqual(out.brief.max_usd, '1000')
        self.assertEqual((out.refused[0][1], out.ask.kind, out.ask.change['value']),
                         ('raise_not_explicit', 'raise_max', '1200'))
        yes = turn(out.brief, 3, 'yes')
        self.assertEqual((yes.answered, yes.brief.max_usd), ('yes', '1200'))
        for message, quote in (('I can go to $1200', 'go to $1200'), ('fiyyi etla3 la 1200$', 'etla3 la 1200$'),
                               ('make it $1200', 'make it $1200'), ('under $1200 is fine', 'under $1200')):
            self.assertEqual(turn(brief, 2, message, C('max_usd', '1200', quote)).brief.max_usd, '1200', message)

    def test_an_answer_to_the_budget_question_sets_the_maximum(self):
        brief = Brief(subject='laptop')
        ask(brief, 'budget', 1)
        out = turn(brief, 2, '700$', C('max_usd', '700', '700$'))
        self.assertEqual((out.brief.max_usd, out.ask), ('700', None))

    def test_a_maximum_in_lbp_is_never_converted(self):
        out = turn(Brief(), 1, 'phone under 50,000,000 LBP', C('max_usd', '560', 'under 50,000,000 LBP'),
                   C('max_usd', '50000000', 'under 50,000,000 LBP'))
        self.assertIsNone(out.brief.max_usd)
        self.assertEqual({r for _, r in out.refused}, {'lbp_not_converted'})
        self.assertEqual((out.ask.kind, out.ask.change), ('budget_usd', None))
        for message in ('my budget is 40 million lira', 'بدي تلفون تحت ٤٠ مليون ليرة'):
            out = turn(Brief(), 1, message, C('max_usd', '40000000', message))
            self.assertEqual((out.brief.max_usd, out.ask.kind), (None, 'budget_usd'), message)

    def test_only_an_explicit_removal_drops_the_maximum(self):
        for message in ('no budget', "price doesn't matter", 'ma fi budget', 'بدون ميزانية'):
            out = turn(laptop_under_1000(), 2, message, C('max_usd', None, message))
            self.assertIsNone(out.brief.max_usd, message)
            self.assertNotIn('max_usd', out.brief.sources)
        out = turn(laptop_under_1000(), 2, 'show me better ones', C('max_usd', None, 'better ones'))
        self.assertEqual((out.brief.max_usd, out.ask.kind), ('1000', 'remove_max'))

    def test_a_ceiling_the_reader_missed_holds_meanwhile_and_is_asked_about(self):
        out = turn(laptop_under_1000(), 2, 'actually under $500')
        self.assertEqual((out.brief.max_usd, out.ask.kind, out.ask.change['value']), ('500', 'check_max', '500'))
        self.assertEqual(turn(out.brief, 3, 'yes').brief.max_usd, '500')
        no = turn(out.brief, 3, 'no')
        self.assertEqual((no.answered, no.brief.max_usd), ('no', '1000'))
        self.assertEqual(no.brief.sources['max_usd']['quote'], 'under $1000')
        # Code never raises a maximum on its own reading: a raise the reader missed changes nothing.
        out = turn(laptop_under_1000(), 2, 'I can go up to $1200')
        self.assertEqual((out.brief.max_usd, out.ask), ('1000', None))

    def test_a_different_reading_keeps_the_stricter_maximum(self):
        out = turn(laptop_under_1000(), 2, 'under $600 please, make it 900', C('max_usd', '900', 'make it 900'))
        self.assertEqual((out.brief.max_usd, out.ask.kind), ('600', 'check_max'))

    def test_a_question_is_not_a_constraint(self):
        out = turn(laptop_under_1000(), 2, 'the price is under $500 for the second one?')
        self.assertEqual((out.brief.max_usd, out.ask), ('1000', None))


class UsedTests(unittest.TestCase):
    def test_used_opens_only_with_the_buyers_explicit_acceptance(self):
        for message in ('ma baddi mosta3mal', 'is the second one used?', 'I have a used laptop, want a new one',
                        'ما بدي مستعمل'):
            out = turn(Brief(), 1, message, C('condition', 'used_ok', message))
            self.assertEqual((out.brief.condition, out.refused[0][1]), ('new_only', 'not_an_opt_in'), message)
        out = turn(Brief(), 1, 'used is fine', C('condition', 'used_ok', 'used is fine'))
        self.assertEqual(out.brief.condition, 'used_ok')

    def test_a_refusal_closes_used_items_whatever_the_reader_proposes(self):
        brief = turn(Brief(), 1, 'used is fine', C('condition', 'used_ok', 'used is fine')).brief
        for message in ('no, only new', 'la2, bala mosta3mal', 'جديد فقط'):
            self.assertEqual(turn(brief, 2, message).brief.condition, 'new_only', message)
            self.assertEqual(turn(brief, 2, message, C('condition', 'used_ok', message)).brief.condition, 'new_only')

    def test_code_never_opens_used_items_on_its_own_reading(self):
        # Review round 3: code's own reading asked "is used OK?" right after refusals (6 visible items). A missed
        # acceptance costs a question at most; a misread refusal would cost a promise.
        for message in ('second-hand is ok', 'la la, l mosta3mal ma baddi yeh, rja3 3al jdid', 'I hate used phones'):
            out = turn(Brief(), 1, message)
            self.assertEqual((out.brief.condition, out.ask), ('new_only', None), message)
        # When the reader proposes it from a question, Scout asks instead of opening.
        out = turn(Brief(), 1, 'can you include used ones too?', C('condition', 'used_ok', 'include used ones too'))
        self.assertEqual((out.brief.condition, out.ask.kind), ('new_only', 'used'))
        self.assertEqual(turn(out.brief, 2, 'yes').brief.condition, 'used_ok')

    def test_yes_opens_used_only_right_after_the_used_question(self):
        brief = Brief(subject='laptop')
        ask(brief, 'used', 3, dict(field='condition', op='set', value='used_ok'))
        self.assertEqual(turn(brief, 4, 'eh').brief.condition, 'used_ok')
        self.assertEqual(turn(brief, 4, 'نعم').brief.condition, 'used_ok')
        self.assertEqual(turn(brief, 4, 'sure').brief.condition, 'used_ok')
        self.assertEqual(turn(brief, 5, 'yes').brief.condition, 'new_only')   # asked two turns ago
        # To the one question just asked, common short replies answer it (review round 3): ok, tayeb, ايوة, ماشي.
        for reply in ('ok', 'tayeb', 'ايوة', 'ماشي', 'eh mashi'):
            self.assertEqual(turn(brief, 4, reply).brief.condition, 'used_ok', reply)
        for reply in ('no', 'لاء', 'la la', 'ok?'):
            self.assertEqual(turn(brief, 4, reply).brief.condition, 'new_only', reply)
        self.assertIsNone(turn(brief, 4, 'whatever, show me').brief.pending)

    def test_a_yes_answers_only_the_pending_question(self):
        brief = laptop_under_1000()
        ask(brief, 'used', 1, dict(field='condition', op='set', value='used_ok'))
        out = turn(brief, 2, 'yes', C('max_usd', '2000', 'yes'))
        self.assertEqual((out.brief.condition, out.brief.max_usd), ('used_ok', '1000'))
        self.assertEqual(out.refused[0][1], 'answered_pending_question')
        self.assertIsNone(out.brief.pending)
        self.assertEqual(turn(laptop_under_1000(), 2, 'yes').brief.condition, 'new_only')


class ReactionTests(unittest.TestCase):
    def test_a_typed_rejection_applies_and_names_a_card_on_screen(self):
        out = turn(laptop_under_1000(), 2, "The JBL isn't for me",
                   C('rejected', {'offer': 'o2', 'scope': 'listing'}, "The JBL isn't for me", 'add'))
        self.assertEqual(out.brief.rejected, [{'offer': 'o2', 'scope': 'listing'}])
        self.assertTrue(out.brief.is_rejected('o2'))
        bad = turn(laptop_under_1000(), 2, 'not the fourth', C('rejected', {'offer': 'o4', 'scope': 'listing'},
                                                               'not the fourth', 'add'))
        self.assertEqual((bad.brief.rejected, bad.refused[0][1]), ([], 'unknown_offer'))

    def test_a_brand_or_model_rejection_uses_the_buyers_words_and_hides_matching_titles(self):
        out = turn(laptop_under_1000(), 2, 'no Samsung please',
                   C('rejected', {'words': 'Samsung', 'scope': 'brand'}, 'no Samsung', 'add'),
                   C('rejected', {'words': 'Lenovo', 'scope': 'brand'}, 'no Samsung', 'add'))
        self.assertEqual(out.brief.rejected, [{'words': 'Samsung', 'scope': 'brand'}])
        self.assertEqual(out.refused[0][1], 'rejection_words_not_said')
        self.assertTrue(out.brief.is_rejected('o9', 'Samsung Galaxy Buds3 White'))
        self.assertFalse(out.brief.is_rejected('o1', 'Sony WH-CH720N'))

    def test_an_undo_brings_the_offer_back(self):
        b = Brief(subject='headphones', rejected=[{'offer': 'o1', 'scope': 'listing'}, {'offer': 'o3', 'scope': 'listing'}])
        out = turn(b, 3, "I shouldn't have dismissed the Sony, add it again",
                   C('rejected', {'offer': 'o1', 'scope': 'listing'}, 'add it again', 'remove'))
        self.assertEqual(out.brief.rejected, [{'offer': 'o3', 'scope': 'listing'}])

    def test_like_and_choose(self):
        b = turn(laptop_under_1000(), 2, 'I like the Sony', C('liked', 'o1', 'I like the Sony', 'add')).brief
        self.assertEqual(b.liked, ['o1'])
        b = turn(b, 3, 'no JBL', C('rejected', {'offer': 'o2', 'scope': 'listing'}, 'no JBL', 'add')).brief
        out = turn(b, 4, "I'll take the JBL", C('chosen', 'o2', "I'll take the JBL"))
        self.assertEqual((out.brief.chosen, out.refused[0][1]), (None, 'chosen_offer_rejected'))
        self.assertEqual(turn(b, 4, "I'll take the Sony", C('chosen', 'o1', "I'll take the Sony")).brief.chosen, 'o1')


class QuestionTests(unittest.TestCase):
    def test_a_soft_question_can_change_only_a_preference_or_a_use(self):
        for change in (dict(field='max_usd', value='500'), dict(field='condition', value='used_ok'),
                       dict(field='requirements', value='16GB RAM')):
            with self.assertRaises(BriefError):
                ask(Brief(), 'soft', 1, change)
        brief = Brief(subject='laptop')
        ask(brief, 'soft', 1, dict(field='preferences', op='add', value='about 13 inch'))
        self.assertEqual(turn(brief, 2, 'eh').brief.preferences, ['about 13 inch'])

    def test_code_written_questions_carry_only_their_own_change(self):
        with self.assertRaises(BriefError):
            ask(Brief(), 'used', 1, dict(field='max_usd', value='500'))
        with self.assertRaises(BriefError):
            ask(Brief(), 'budget', 1, dict(field='max_usd', value='500'))
        b = Brief()
        self.assertEqual([ask(b, 'use', 1).id, ask(b, 'budget', 2).id, b.questions_asked], ['q1', 'q2', 2])


class LanguageAndScopeTests(unittest.TestCase):
    def test_a_short_unclear_reply_keeps_the_conversations_language(self):
        for reply in ('eh', 'el tene', 'khalliha 600$', 'tayeb', 'sure'):
            self.assertEqual(carry_language('arabizi', reply), 'arabizi', reply)
        self.assertEqual(carry_language('arabizi', 'ما بدي مستعمل'), 'ar')
        self.assertEqual(carry_language('en', 'la2 l tene t2il, baddi shi akhaf'), 'arabizi')
        self.assertEqual(carry_language('arabizi', 'show me the cheaper one please'), 'en')
        self.assertEqual(carry_language(None, 'eh'), 'en')   # a first message is read from scratch
        b = turn(Brief(language='arabizi', subject='laptop'), 3, 'khalliha 600$').brief
        self.assertEqual(b.language, 'arabizi')

    def test_a_question_about_shown_offers_is_not_a_request_for_what_it_mentions(self):
        self.assertTrue(turn_scope('will it run games on my tv?', about_shown_offers=False).answer_now)
        gate = turn_scope('will it run games on my tv?', about_shown_offers=True)
        self.assertTrue(gate.in_scope and not gate.answer_now)
        self.assertFalse(turn_scope('can you deliver it to Zahle and take payment?', about_shown_offers=True).in_scope)


class FirstSearchTests(unittest.TestCase):
    """Task 1.1: a conversation's first search is today's evaluated search, byte for byte."""
    PINNED_PROMPT = 'c037ea7e694422806832e2063ff6a4d01879ff5e386a5a90375c89c61368c364'

    def test_the_first_search_prompt_is_unchanged(self):
        # If this fails, the evaluated first-search prompt changed: that needs its own decision and a re-run, never a
        # side effect of conversation work.
        self.assertEqual(hashlib.sha256(listed_prompt().encode()).hexdigest(), self.PINNED_PROMPT)

    def test_the_first_search_sends_exactly_what_a_search_sends_today(self):
        self.assertEqual(first_search_request('  Sony WH-CH520 black  ', 'r1'),
                         dict(text='Sony WH-CH520 black', run_id='r1', design='A'))
        seen = []
        for request in (first_search_request('Sony WH-CH520 black', 'r1'), dict(text='Sony WH-CH520 black', run_id='r1')):
            calls = []

            class Capture(ScriptedProvider):
                def generate(self, instructions, data, output, *, budget, cancelled=None):
                    body = {k: v for k, v in data.items() if k != 'now'}   # 'now' holds the elapsed time
                    calls.append((instructions, json.dumps(body, sort_keys=True, default=str)))
                    return super().generate(instructions, data, output, budget=budget, cancelled=cancelled)
            provider = Capture([step('search', [dict(tool='search', query='sony wh-ch520', shop_ids=['alpha'])])])
            w = web()
            ScoutAgent(provider, web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=1)).run(request)
            seen.append(calls)
        self.assertTrue(seen[0])
        self.assertEqual(seen[0], seen[1])

    def test_a_brief_never_reaches_the_model_input(self):
        captured = []

        class Capture(ScriptedProvider):
            def generate(self, instructions, data, output, *, budget, cancelled=None):
                captured.append(json.dumps(data, default=str))
                return super().generate(instructions, data, output, budget=budget, cancelled=cancelled)
        brief = laptop_under_1000()
        w = web()
        ScoutAgent(Capture([]), web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=1)).run(
            checker_request(brief, 'I want a laptop under $1000', 'r2'))
        self.assertTrue(captured)
        self.assertNotIn('brief', json.loads(captured[0])['request'])


class CheckerReadsTheBriefTests(unittest.TestCase):
    """Task 1.3: the checker takes the maximum and the used opt-in from the brief, not from joined messages."""

    def offer(self, price, title='Sony WH-CH520 Wireless Headphones', budget=None, request=None):
        ev = Evidence()
        p = product_obs(ev, listing(Variant('11', 'Black', {'Color': 'Black'}, Decimal(price), currency='USD',
                                            available=True), title=title))
        return check_offers(final([unstated_claim(p.obs_id)], budget=budget), ev, SHOPS, request)[0]

    def test_a_replaced_ceiling_is_enforced(self):
        text = 'Sony WH-CH520 under $1000\nactually under $500'
        # Joined messages: the first ceiling wins (the measured bug in design Part 1).
        self.assertEqual(self.offer('700.00', request=dict(text=text)).tier, 'best')
        b = turn(turn(Brief(), 1, 'Sony WH-CH520 under $1000', C('max_usd', '1000', 'under $1000')).brief, 2,
                 'actually under $500', C('max_usd', '500', 'actually under $500')).brief
        checked = self.offer('700.00', request=checker_request(b, text, 'r'))
        self.assertIn('over the stated maximum of USD 500', ' '.join(checked.gaps + checked.downgrades))
        self.assertNotEqual(checked.tier, 'best')

    def test_a_model_suggested_budget_never_sets_the_ceiling_in_a_conversation(self):
        b = Brief(subject='headphones')
        self.assertEqual(self.offer('42.00', budget='30', request=checker_request(b, 'headphones', 'r')).tier, 'best')
        self.assertNotEqual(self.offer('42.00', budget='30', request=dict(text='headphones')).tier, 'best')

    def test_a_withdrawn_used_opt_in_rejects_used_offers(self):
        title = 'Sony WH-CH520 Wireless Headphones (Used)'
        b = turn(Brief(), 1, 'Sony WH-CH520, used is fine', C('condition', 'used_ok', 'used is fine')).brief
        self.assertEqual(self.offer('42.00', title, request=checker_request(b, 'x', 'r')).tier, 'best')
        b = turn(b, 2, 'no, only new').brief
        self.assertEqual(self.offer('42.00', title, request=checker_request(b, 'used is fine', 'r')).tier, 'rejected')

    def test_scouts_words_and_replaced_specs_never_reach_the_checker(self):
        b = turn(Brief(), 1, 'iPhone 16 128GB', C('exact_model', 'iPhone 16 128GB', 'iPhone 16 128GB')).brief
        b = turn(b, 2, 'actually 256GB', C('exact_model', 'iPhone 16 256GB', 'actually 256GB')).brief
        terms = buyer_terms(checker_request(b, 'Scout asked: would the Pro Max 128GB do? buyer: actually 256GB', 'r'))
        self.assertEqual((terms.text, terms.max_usd, terms.used_ok, terms.from_brief), ('iPhone 16 256GB', None, False, True))

    def test_without_a_brief_the_terms_are_read_from_the_text_as_before(self):
        terms = buyer_terms(dict(text='Sony WH-CH520 under $60, used is fine'))
        self.assertEqual((terms.max_usd, terms.used_ok, terms.from_brief), (Decimal('60.00'), True, False))

    def test_a_tampered_brief_in_a_request_is_refused(self):
        with self.assertRaises(BriefError):
            buyer_terms(dict(text='x', brief=dict(Brief().to_dict(), max_usd=500.0)))

    def test_checker_text_holds_only_what_is_in_force(self):
        b = turn(Brief(), 1, 'iPhone 16 128GB under $1000, used is fine, with 5G, cheapest first',
                 C('exact_model', 'iPhone 16 128GB', 'iPhone 16 128GB'), C('max_usd', '1000', 'under $1000'),
                 C('condition', 'used_ok', 'used is fine'), C('requirements', {'text': '5G', 'hard': True}, 'with 5G', 'add'),
                 C('order', 'price', 'cheapest first')).brief
        self.assertEqual(b.checker_text(), 'iPhone 16 128GB\n5G\nunder $1000\nused is fine\ncheapest')
        b = turn(b, 2, 'no only new').brief
        self.assertEqual(b.checker_text(), 'iPhone 16 128GB\n5G\nunder $1000\ncheapest')


class ReviewFindingsTests(unittest.TestCase):
    """The adversarial review of #629: a loosening is judged on the buyer's whole message, never only the quote the
    reader chose, and bad reader output is refused, never a crash."""

    def at_1000(self, message, *changes):
        return turn(laptop_under_1000(), 2, message, *changes)

    def test_product_words_or_partial_quotes_never_raise_the_maximum(self):
        for message, quote, amount in (
                ('what about the iPhone 15 Pro Max for 1300', 'iPhone 15 Pro Max for 1300', '1300'),
                ('the S24 Ultra with up to 1TB is 1300', 'up to 1TB is 1300', '1300'),
                ("I can't go to 1200", 'go to 1200', '1200'),
                ('The 1200 one is more than I want', 'The 1200 one is more', '1200'),
                ("don't go higher than 1000, 1300 is too much", 'higher than 1000, 1300', '1300'),
                ('show me the Dell instead, the 1300 one', 'instead, the 1300', '1300'),
                ('ال 1200 غالي علي', 'ال 1200 غالي علي', '1200'),
                ('under $900 or maybe go to $1300', 'go to $1300', '1300')):
            out = self.at_1000(message, C('max_usd', amount, quote))
            # Never raised; "under $900" in the last message is a stricter maximum code reads and holds.
            self.assertLessEqual(Decimal(out.brief.max_usd), Decimal('1000'), message)
            self.assertIn('raise_not_explicit', [r for _, r in out.refused], message)

    def test_around_and_questions_never_set_a_maximum(self):
        out = self.at_1000('the Pro Max is around $1300', C('max_usd', '1300', 'Pro Max is around $1300'))
        self.assertEqual((out.brief.max_usd, out.brief.target_usd), ('1000', '1300'))
        out = self.at_1000('my budget is around $1200', C('max_usd', '1200', 'budget is around $1200'))
        self.assertEqual((out.brief.max_usd, out.brief.target_usd), ('1000', '1200'))
        out = self.at_1000('do you have anything under $1500?', C('max_usd', '1500', 'under $1500'))
        self.assertEqual((out.brief.max_usd, out.refused[0][1], out.ask.kind), ('1000', 'raise_not_explicit', 'raise_max'))
        # A first maximum is stricter than none: it applies even from a question, so a limit is never lost.
        for message, quote, amount in (('laptop under $700, do you have any Dell?', 'under $700', '700'),
                                       ('بدي لابتوب تحت ٧٠٠ دولار، عندكن ديل؟', 'تحت ٧٠٠ دولار', '700'),
                                       ('baddi laptop ta7t 700$, fi Dell?', 'ta7t 700$', '700'),
                                       ('any brand is fine, not a cent over $70', 'not a cent over $70', '70')):
            self.assertEqual(turn(Brief(), 1, message, C('max_usd', amount, quote)).brief.max_usd, amount, message)
        # An around-word away from the amount is not "around".
        out = turn(Brief(), 1, 'I looked around, nothing over $70 please', C('max_usd', '70', 'nothing over $70'))
        self.assertEqual((out.brief.max_usd, out.brief.target_usd), ('70', None))

    def test_a_partial_quote_never_turns_lbp_into_dollars(self):
        for message, quote in (('under 90000000 LBP', 'under 90000000'), ('max 90,000,000 ل.ل', 'max 90,000,000')):
            out = self.at_1000(message, C('max_usd', quote.split()[-1].replace(',', ''), quote))
            self.assertEqual((out.brief.max_usd, out.refused[0][1], out.ask.kind), ('1000', 'lbp_not_converted', 'budget_usd'))

    def test_questions_negations_and_budget_products_never_remove_the_maximum(self):
        for message, quote in (('should I forget the budget?', 'forget the budget'), ('any budget phones?', 'any budget'),
                               ('I never said no budget', 'no budget'), ('no budget phones please', 'no budget')):
            self.assertEqual(self.at_1000(message, C('max_usd', None, quote)).brief.max_usd, '1000', message)

    def test_an_undo_needs_the_buyers_clear_words(self):
        b = Brief(subject='headphones', rejected=[{'offer': 'o1', 'scope': 'listing'}, {'words': 'Samsung', 'scope': 'brand'}])
        out = turn(b, 3, 'not the Sony, I hate it. and no Samsung either',
                   C('rejected', {'offer': 'o1', 'scope': 'listing'}, 'the Sony', 'remove'),
                   C('rejected', {'words': 'Samsung', 'scope': 'brand'}, 'no Samsung', 'remove'))
        self.assertEqual(len(out.brief.rejected), 2)
        self.assertEqual({r for _, r in out.refused}, {'undo_not_explicit'})
        out = turn(b, 3, "don't bring the Sony back", C('rejected', {'offer': 'o1', 'scope': 'listing'}, 'the Sony back', 'remove'))
        self.assertEqual(len(out.brief.rejected), 2)

    def test_a_no_to_codes_question_keeps_the_readers_stricter_change(self):
        out = self.at_1000('my budget was $800 but now under $700', C('max_usd', '700', 'under $700'))
        self.assertEqual((out.brief.max_usd, out.ask), ('700', None))   # the reader's stricter amount stands
        self.assertEqual(turn(out.brief, 3, 'no').brief.max_usd, '700')

    def test_used_opens_only_when_the_whole_message_accepts_it(self):
        for message, quote in (('used is fine? no.', 'used is fine'), ('would used be fine', 'used be fine')):
            out = turn(Brief(), 1, message, C('condition', 'used_ok', quote))
            self.assertEqual(out.brief.condition, 'new_only', message)

    def test_bad_reader_output_is_refused_never_a_crash(self):
        b = laptop_under_1000()
        for changes in ([C('order', {'key': 'price'}, 'cheapest first')], [C('subject', ['laptop'], 'cheapest first')],
                        [None], [C('max_usd', 5, 'cheapest first')]):
            turn(b, 2, 'cheapest first', *changes)
        self.assertEqual(apply_turn(b, 2, 'x', 5, OFFERS).brief.max_usd, '1000')
        self.assertEqual(apply_turn(b, 2, None, None, None).brief.max_usd, '1000')
        huge = 'phone under $1' + '0' * 30
        self.assertEqual(turn(b, 2, huge, C('max_usd', '1' + '0' * 30, '$1' + '0' * 30)).brief.max_usd, '1000')
        self.assertEqual(buyer_terms(dict(text=huge)).max_usd, None)

    def test_a_tampered_brief_never_raises_anything_but_brief_error(self):
        good = Brief().to_dict()
        for patch in (dict(order=['price']), dict(pending={}), dict(max_usd='1e3'), dict(max_usd='0.001'),
                      dict(questions_asked=True),
                      dict(pending=dict(id='q1', kind='check_max', turn=1, change=dict(field='max_usd', value='5'), previous=5))):
            with self.assertRaises(BriefError, msg=str(patch)):
                Brief.from_dict({**good, **patch})
        with self.assertRaises(BriefError):
            Brief.from_list(dict(good, pending={'question': ['x'], 'change': None}), 2)

    def test_looser_needs_and_models_need_clear_words(self):
        b = Brief(subject='phone', requirements=[{'text': '5G', 'hard': True}], exact_model='iPhone 16 Pro 256GB')
        self.assertEqual(turn(b, 2, 'I really need 5G', C('requirements', {'text': '5G'}, '5G', 'remove')).brief.requirements,
                         [{'text': '5G', 'hard': True}])
        self.assertEqual(turn(b, 2, "I don't need 5G any more", C('requirements', {'text': '5G'}, "don't need 5G",
                                                                  'remove')).brief.requirements, [])
        self.assertEqual(turn(b, 2, '5G is nice', C('requirements', {'text': '5G', 'hard': False}, '5G', 'add')
                              ).brief.requirements, [{'text': '5G', 'hard': True}])
        self.assertEqual(turn(b, 2, 'iPhone 16', C('exact_model', 'iPhone 16', 'iPhone 16')).brief.exact_model,
                         'iPhone 16 Pro 256GB')
        self.assertEqual(turn(b, 2, 'just the iPhone 16, any storage', C('exact_model', 'iPhone 16', 'just the iPhone 16')
                              ).brief.exact_model, 'iPhone 16')
        self.assertEqual(turn(b, 2, 'what about it in blue?', C('exact_model', None, 'it in blue')).brief.exact_model,
                         'iPhone 16 Pro 256GB')
        out = turn(Brief(), 1, 'بدي ايفون', C('exact_model', 'iPhone 15 256GB', 'بدي ايفون'))
        self.assertEqual((out.brief.exact_model, out.refused[0][1]), (None, 'number_not_in_quote'))

    def test_a_set_language_is_kept_by_a_short_reply(self):
        b = turn(Brief(), 1, 'مرحبا').brief
        self.assertEqual(turn(b, 2, 'ok 800$', C('max_usd', '800', '800$')).brief.language, 'ar')
        self.assertEqual(turn(Brief(), 1, 'baddi laptop', C('subject', 'laptop', 'laptop')).brief.language, 'arabizi')

    def test_a_message_with_a_question_mark_is_never_a_yes(self):
        b = laptop_under_1000()
        ask(b, 'raise_max', 1, dict(field='max_usd', op='set', value='1500'))
        self.assertEqual(turn(b, 2, 'yes?').brief.max_usd, '1000')
        self.assertEqual(turn(b, 2, 'yes').brief.max_usd, '1500')


class SecondReviewTests(unittest.TestCase):
    """The second adversarial review of #629: looser changes judged phrase by phrase, with their clear words inside
    the reader's quote; stricter ones never lost; the first search unchanged."""
    SHOWN = {'o1': {'title': 'Sony WH-CH720N'}, 'o2': {'title': 'JBL Tune 770NC'}, 'o3': {'title': 'Samsung Galaxy Buds3'}}

    def test_someone_elses_price_or_another_shop_never_raises_the_maximum(self):
        for message, quote in (('I saw the Pro Max $1300 at another shop', 'Pro Max $1300'),
                               ("my friend's budget is 1300", 'budget is 1300'), ("I'd hate to spend $1300", 'spend $1300'),
                               ('I found one under $1300 on another site', 'under $1300'),
                               ('the iPhone 15 Pro Max 1300 one looks nice', 'Pro Max 1300'),
                               ('is the Sony under $1300?', 'under $1300'), ('is the JBL more than $1300?', 'more than $1300')):
            out = turn(laptop_under_1000(), 2, message, C('max_usd', '1300', quote))
            self.assertEqual((out.brief.max_usd, out.ask.kind), ('1000', 'raise_max'), message)
        for message, quote in (('I can go to $1300', 'go to $1300'), ('ok 3allile l 7ad la 1300$', '3allile l 7ad la 1300$'),
                               ('make it 1300', 'make it 1300'), ('my new max is $1300', 'new max is $1300'),
                               ('بقدر اطلع ل ١٣٠٠ دولار', 'بقدر اطلع ل ١٣٠٠ دولار'), ('$1300 max', '$1300 max')):
            self.assertEqual(turn(laptop_under_1000(), 2, message, C('max_usd', '1300', quote)).brief.max_usd, '1300', message)

    def test_a_removal_needs_its_words_in_the_quote_outside_a_question(self):
        for message, quote in (('is there any price difference between the two?', 'any price'),
                               ('which is the lightest?', 'the'), ('no budget phones please', 'no budget')):
            self.assertEqual(turn(laptop_under_1000(), 2, message, C('max_usd', None, quote)).brief.max_usd, '1000', message)
        for message, quote in (('لا، ما في ميزانية', 'ما في ميزانية'), ("honestly I don't mind, no budget", 'no budget'),
                               ('forget the budget, I need the best one', 'forget the budget')):
            self.assertIsNone(turn(laptop_under_1000(), 2, message, C('max_usd', None, quote)).brief.max_usd, message)

    def test_an_undo_names_the_offer_it_brings_back(self):
        b = Brief(subject='headphones', rejected=[{'offer': 'o1', 'scope': 'listing'}, {'offer': 'o3', 'scope': 'listing'}])
        for message, quote in (('show me the JBL again, not the Sony', 'show me the JBL again'),
                               ('go back to the cheaper ones, the Sony is still out', 'go back to the cheaper ones'),
                               ('the Sony and JBL: bring back the JBL. the Sony stays out', 'bring back the JBL'),
                               ("don't bring the Sony back", 'bring the Sony back'), ('which is the lightest?', 'the')):
            out = turn(b, 3, message, C('rejected', {'offer': 'o1', 'scope': 'listing'}, quote, 'remove'), offers=self.SHOWN)
            self.assertEqual(len(out.brief.rejected), 2, message)
        for message, quote, offer in (('bring the Sony back', 'bring the Sony back', 'o1'),
                                      ('ghlotet, rajje3 l Buds 3al list', 'rajje3 l Buds 3al list', 'o3'),
                                      ('add it again', 'add it again', 'o1')):
            out = turn(b, 3, message, C('rejected', {'offer': offer, 'scope': 'listing'}, quote, 'remove'), offers=self.SHOWN)
            self.assertEqual(len(out.brief.rejected), 1, message)

    def test_a_brand_rejection_named_by_its_card_hides_the_whole_brand(self):
        out = turn(laptop_under_1000(), 2, 'Please stop showing me Samsung products',
                   C('rejected', {'offer': 'o3', 'scope': 'brand'}, 'stop showing me Samsung products', 'add'), offers=self.SHOWN)
        self.assertEqual(out.brief.rejected, [{'words': 'Samsung', 'scope': 'brand'}])
        self.assertTrue(out.brief.is_rejected('o9', 'Samsung Galaxy Buds FE'))

    def test_needs_and_models_drop_only_on_their_own_clear_words(self):
        b = Brief(subject='phone', requirements=[{'text': '5G', 'hard': True}], exact_model='iPhone 16 Pro 256GB')
        for message, quote in (('I need 5G, any brand is fine', 'I need 5G'), ('must have 5G, without a case is ok', 'must have 5G'),
                               ('which is the lightest?', 'the')):
            out = turn(b, 2, message, C('requirements', {'text': '5G'}, quote, 'remove'))
            self.assertEqual(out.brief.requirements, [{'text': '5G', 'hard': True}], message)
        for message, quote, new in (('I want the iPhone 16 Pro 256GB only', 'iPhone 16 Pro 256GB only', 'iPhone 16'),
                                    ('iPhone 16 Pro 256GB, any color', 'iPhone 16 Pro 256GB, any color', 'iPhone 16 Pro')):
            self.assertEqual(turn(b, 2, message, C('exact_model', new, quote)).brief.exact_model, 'iPhone 16 Pro 256GB', message)

    def test_used_from_a_question_never_opens_and_the_first_search_rule_is_unchanged(self):
        from app.scout.verify import accepts_used
        for message, quote in (('would used be fine?', 'used be fine'), ('would used be fine', 'used be fine'),
                               ('is used ok?', 'used ok')):
            self.assertEqual(turn(Brief(), 1, message, C('condition', 'used_ok', quote)).brief.condition, 'new_only', message)
        # The evaluated first search keeps today's rule: a modal request for a used item is an opt-in.
        for text in ('Can you find me a used iPhone 13 under $400', 'Would love a refurbished ThinkPad, used is fine',
                     'will take a used one, under $300'):
            self.assertTrue(accepts_used(text), text)


class RoundThreeTests(unittest.TestCase):
    """The third adversarial review of #629 (realistic English, Arabic and Arabizi messages): amounts are read in every
    script, stricter changes are never lost, looser ones never apply on doubt, and a refused loosening is asked."""
    SHOWN = {'o1': {'title': 'Sony WH-CH720N'}, 'o2': {'title': 'JBL Tune 770NC'}, 'o3': {'title': 'Samsung Galaxy Buds3'}}

    def first_max(self, message, amount, quote):
        return turn(Brief(), 1, message, C('max_usd', amount, quote)).brief.max_usd

    def test_amounts_in_every_script_set_a_first_maximum(self):
        for message, amount, quote in (
                ('laptop for work, budget is $1,500', '1500', 'budget is $1,500'),
                ('gaming laptop 1,000$ max', '1000', '1,000$ max'), ('gaming laptop under 1.5k', '1500', 'under 1.5k'),
                ('need a phone, budget 2k max', '2000', 'budget 2k max'), ('laptop under $1.5k', '1500', 'under $1.5k'),
                ('baddi laptop ta7t el alf dollar', '1000', 'ta7t el alf dollar'),
                ('ma baddi etla3 3an l alf w mitein', '1200', 'l alf w mitein'),
                ('بدي لابتوب تحت الألف دولار', '1000', 'تحت الألف دولار'), ('ميزانيتي ألفين دولار', '2000', 'ألفين دولار'),
                ('تحت الخمسمية دولار', '500', 'تحت الخمسمية دولار'), ('تحت ٢ الف دولار', '2000', 'تحت ٢ الف دولار'),
                ('بدي لابتوب تحت ١،٢٠٠ دولار', '1200', 'تحت ١،٢٠٠ دولار'),
                ('ميزانيتي ١٬٠٠٠ دولار كحد أقصى', '1000', '١٬٠٠٠ دولار كحد أقصى'),
                ('بدي لابتوب تحت ٨٠٠ للجامعة', '800', 'تحت ٨٠٠'), ('baddi laptop ta7t 600 w khafif', '600', 'ta7t 600'),
                ('I was thinking about $500 max for headphones', '500', 'about $500 max')):
            self.assertEqual(self.first_max(message, amount, quote), amount, message)

    def test_code_never_misreads_a_comma_amount_as_a_tiny_maximum(self):
        for message in ('MacBook Air, max $1,300', 'laptop for work, budget is $1,500'):
            out = turn(Brief(), 1, message)
            self.assertIn(out.brief.max_usd, (None, '1300', '1500'), message)

    def test_curly_apostrophes_negate_like_straight_ones(self):
        out = turn(Brief(), 1, 'I don’t want used', C('condition', 'used_ok', 'I don’t want used'))
        self.assertEqual(out.brief.condition, 'new_only')
        b = Brief(subject='headphones', max_usd='800', rejected=[{'offer': 'o2', 'scope': 'listing'}])
        self.assertEqual(turn(b, 2, 'Don’t bring the JBL back', C('rejected', {'offer': 'o2', 'scope': 'listing'},
                                                                 'bring the JBL back', 'remove'), offers=self.SHOWN
                              ).brief.rejected, [{'offer': 'o2', 'scope': 'listing'}])
        self.assertEqual(turn(b, 2, 'I didn’t say no budget', C('max_usd', None, 'no budget')).brief.max_usd, '800')
        used = Brief(subject='laptop', condition='used_ok')
        self.assertEqual(turn(used, 2, 'Actually I don’t want refurbished anymore').brief.condition, 'new_only')

    def test_doubt_other_people_and_questions_never_raise(self):
        b = Brief(subject='laptop', max_usd='800')
        for message, quote in (("I can't go up to $1000", "go up to $1000"), ('My friend says I should go up to $1000', 'go up to $1000'),
                               ('What do you have under $1000', 'under $1000'), ('Should I go up to $1000', 'go up to $1000'),
                               ('Got anything under $1000', 'under $1000'), ('should I go to $1,000?', 'go to $1,000'),
                               ('I could go to $1,000 if I have to', 'go to $1,000'), ('I can go to $1000ish', 'go to $1000ish'),
                               ('بقدر اطلع ل ١٠٠٠ اذا لزم الأمر', 'بقدر اطلع ل ١٠٠٠'), ('خيي قال خليها ١٠٠٠', 'خليها ١٠٠٠'),
                               ('بمحل تاني لقيتو تحت ١٠٠٠ دولار', 'تحت ١٠٠٠ دولار'), ('في شي لحد ١٠٠٠ دولار', 'لحد ١٠٠٠ دولار'),
                               ('fiyyi etla3 la 1000$ iza lezem', 'etla3 la 1000$'), ('shu fi ta7t 1000$', 'ta7t 1000$'),
                               ('rfi2e la2a wa7ad ta7t 1000$ b mahal tene', 'ta7t 1000$'),
                               ('fiyyi etla3 la 1000$ ta2riban', 'etla3 la 1000$ ta2riban')):
            out = turn(b, 2, message, C('max_usd', '1000', quote))
            self.assertEqual(out.brief.max_usd, '800', message)

    def test_clear_raises_apply_in_three_languages(self):
        b = Brief(subject='laptop', max_usd='800')
        for message, quote in (('I can go to $1,000', 'go to $1,000'), ('بقدر أطلع ل ١٠٠٠ دولار', 'بقدر أطلع ل ١٠٠٠ دولار'),
                               ('منقدر نطلع ل ١٠٠٠ دولار', 'منقدر نطلع ل ١٠٠٠ دولار'), ('خلي السقف ١٠٠٠', 'خلي السقف ١٠٠٠'),
                               ('fini etla3 la 1000$', 'fini etla3 la 1000$'), ('5alliha 1000$', '5alliha 1000$'),
                               ('aktar shi 1000$', 'aktar shi 1000$'), ('ok 3allile l 7ad la 1000$', '3allile l 7ad la 1000$')):
            self.assertEqual(turn(b, 2, message, C('max_usd', '1000', quote)).brief.max_usd, '1000', message)

    def test_a_removal_never_applies_on_no_big_budget(self):
        b = Brief(subject='laptop', max_usd='800')
        for message, quote in (('ما في ميزانية كبيرة، بدي شي منيح', 'ما في ميزانية'), ('بلا ميزانية عالية لو سمحت', 'بلا ميزانية'),
                               ('no big budget here', 'no big budget')):
            self.assertEqual(turn(b, 2, message, C('max_usd', None, quote)).brief.max_usd, '800', message)
        for message in ('ما عندي سقف', 'الميزانية مفتوحة', 'السعر مش مهم'):
            self.assertIsNone(turn(b, 2, message, C('max_usd', None, message)).brief.max_usd, message)

    def test_used_wording_in_arabic_and_arabizi(self):
        for message in ('ما عندي مانع بالمستعمل', 'ma fi moshkle bel mosta3mal', 'لا مانع من المستعمل'):
            self.assertEqual(turn(Brief(), 1, message, C('condition', 'used_ok', message)).brief.condition, 'used_ok', message)
        used = Brief(subject='laptop', condition='used_ok')
        for message in ('شيل المستعمل وخلي بس الجديد', 'l mosta3mal ma baddi yeh', 'used ma bisir', 'I hate used phones'):
            out = turn(used, 2, message)
            self.assertEqual((out.brief.condition, out.ask), ('new_only', None), message)
        self.assertEqual(turn(used, 2, 'ما عندي مانع بالمستعمل').brief.condition, 'used_ok')

    def test_undo_in_arabic_names_the_right_offer_and_a_missed_one_is_asked(self):
        b = Brief(subject='headphones', rejected=[{'offer': 'o1', 'scope': 'listing'}, {'offer': 'o3', 'scope': 'listing'}])
        out = turn(b, 3, 'رجعلي السامسونج', C('rejected', {'offer': 'o1', 'scope': 'listing'}, 'رجعلي السامسونج', 'remove'),
                   offers=self.SHOWN)
        self.assertEqual(len(out.brief.rejected), 2)
        for message, offer in (('رجعلي السوني', 'o1'), ('حطلي السوني مرة تانية', 'o1'), ('ما في مشكلة رجعلي ياه', 'o1'),
                               ('rajje3o', 'o1'), ('badde shuf l sony kamen marra', 'o1'), ('ضيفو من جديد', 'o1')):
            out = turn(b, 3, message, C('rejected', {'offer': offer, 'scope': 'listing'}, message, 'remove'), offers=self.SHOWN)
            self.assertEqual(len(out.brief.rejected), 1, message)
        out = turn(b, 3, 'Can you add the Sony back?', C('rejected', {'offer': 'o1', 'scope': 'listing'},
                                                         'add the Sony back', 'remove'), offers=self.SHOWN)
        self.assertEqual((len(out.brief.rejected), out.ask.kind), (2, 'undo'))
        self.assertEqual(len(turn(out.brief, 4, 'yes').brief.rejected), 1)

    def test_rejections_in_arabizi_and_with_the_arabic_article(self):
        for message, words, quote in (('ma baddi hawawi', 'Huawei', 'ma baddi hawawi'), ('ma baddi samsong', 'Samsung', 'ma baddi samsong'),
                                      ('بس ما بدي الMacBook Pro', 'MacBook Pro', 'ما بدي الMacBook Pro'),
                                      ('any phone but not the S24 Ultra', 'Galaxy S24 Ultra', 'not the S24 Ultra')):
            out = turn(Brief(), 1, message, C('rejected', {'words': words, 'scope': 'brand' if ' ' not in words else 'model'},
                                              quote, 'add'))
            self.assertEqual(len(out.brief.rejected), 1, message)

    def test_hard_needs_survive_normal_wording_and_drop_only_on_clear_words(self):
        for message, text in (('they need noise cancelling, that is a must', 'noise cancellation'),
                              ('a laptop that must have 16GB RAM', '16 GB RAM'), ('lezem ykoun shasha 15 inch', '15 inch screen')):
            out = turn(Brief(), 1, message, C('requirements', {'text': text, 'hard': True}, message, 'add'))
            self.assertEqual(out.brief.requirements[0]['hard'], True, message)
        b = Brief(subject='phone', requirements=[{'text': '5G', 'hard': True}])
        for message in ("5G isn't important", '5G is no longer needed', '5G is optional now', 'mesh lezem 5G',
                        'ma 3ad baddi 5G'):
            self.assertEqual(turn(b, 2, message, C('requirements', {'text': '5G'}, message, 'remove')).brief.requirements,
                             [], message)
        for message in ('baddi ay phone fi 5G', 'bala 5G ma bimshi'):
            out = turn(b, 2, message, C('requirements', {'text': '5G'}, message, 'remove'))
            self.assertEqual(out.brief.requirements, [{'text': '5G', 'hard': True}], message)

    def test_narrowing_a_model_with_not_the_pro(self):
        b = Brief(subject='phone', exact_model='iPhone 16 Pro')
        for message, quote in (('I want the iPhone 16, not the Pro', 'iPhone 16, not the Pro'),
                               ('skip the Pro, plain iPhone 16', 'plain iPhone 16')):
            self.assertEqual(turn(b, 2, message, C('exact_model', 'iPhone 16', quote)).brief.exact_model, 'iPhone 16', message)
        out = turn(b, 2, 'iPhone 16', C('exact_model', 'iPhone 16', 'iPhone 16'))
        self.assertEqual((out.brief.exact_model, out.ask.kind), ('iPhone 16 Pro', 'widen_model'))

    def test_an_offer_description_is_not_the_buyers_maximum(self):
        out = turn(Brief(subject='laptop', max_usd='800'), 2, 'The Dell shows under $700 with the discount')
        self.assertEqual((out.brief.max_usd, out.ask), ('800', None))

    def test_a_first_arabic_message_naming_a_latin_model_is_arabic(self):
        for message in ('بدي iPhone 15 Pro Max 256GB', 'بدي Galaxy S24 Ultra'):
            self.assertEqual(turn(Brief(), 1, message).brief.language, 'ar', message)

    def test_a_model_budget_of_nan_never_crashes_the_first_search(self):
        from app.scout.verify import dec
        self.assertEqual((dec('NaN'), dec('sNaN'), dec('Infinity')), (None, None, None))


class StorageTests(unittest.TestCase):
    def test_a_brief_survives_json_and_back(self):
        brief = laptop_under_1000()
        brief.rejected.append({'words': 'Lenovo', 'scope': 'brand'})
        ask(brief, 'use', 1)
        again = Brief.from_dict(json.loads(json.dumps(brief.to_dict())))
        self.assertEqual(again.to_dict(), brief.to_dict())
        self.assertEqual(again.pending.kind, 'use')

    def test_a_tampered_brief_is_refused(self):
        good = laptop_under_1000().to_dict()
        for patch in (dict(max_usd=1000.0), dict(max_usd='0'), dict(max_usd='1,000'), dict(condition='any'),
                      dict(subject='fridge'), dict(hacked=True), dict(rejected=[{'offer': 'x', 'scope': 'listing'}]),
                      dict(rejected=[{'words': 'Lenovo', 'scope': 'listing'}]),
                      dict(pending=dict(id='q1', kind='soft', turn=1, change=dict(field='max_usd', value='9'),
                                        previous=None)),
                      dict(sources={'max_usd': {'turn': 1, 'quote': 'x' * 400}}),
                      dict(pending=dict(id='q1', kind='check_max', turn=1, change=dict(field='max_usd', value='500'),
                                        previous=dict(value='lots', source=None)))):
            with self.assertRaises(BriefError, msg=str(patch)):
                Brief.from_dict({**good, **patch})


class ActionTests(unittest.TestCase):
    IDS = {'o1', 'o2', 'o3'}

    def test_like_reject_undo_and_choose(self):
        b = laptop_under_1000()
        b = apply_action(b, 2, dict(type='like', offer='o1'), self.IDS).brief
        b = apply_action(b, 2, dict(type='reject', offer='o2'), self.IDS).brief
        self.assertEqual((b.liked, b.rejected), (['o1'], [{'offer': 'o2', 'scope': 'listing'}]))
        with self.assertRaises(BriefError):
            apply_action(b, 3, dict(type='choose', offer='o2'), self.IDS)
        with self.assertRaises(BriefError):
            apply_action(b, 3, dict(type='like', offer='o9'), self.IDS)
        b = apply_action(b, 3, dict(type='undo_reject', offer='o2'), self.IDS).brief
        b = apply_action(b, 3, dict(type='choose', offer='o2'), self.IDS).brief
        self.assertEqual((b.rejected, b.chosen), ([], 'o2'))

    def test_removing_the_maximum_asks_first_and_new_only_cannot_be_removed(self):
        b = laptop_under_1000()
        out = apply_action(b, 2, dict(type='remove_chip', key='max_usd'))
        self.assertEqual((out.brief.max_usd, out.ask.kind), ('1000', 'remove_max'))
        self.assertIsNone(apply_action(b, 2, dict(type='remove_chip', key='max_usd', confirmed=True)).brief.max_usd)
        self.assertIsNone(turn(out.brief, 3, 'yes').brief.max_usd)
        with self.assertRaises(BriefError):
            apply_action(b, 2, dict(type='remove_chip', key='condition'))
        self.assertEqual([c['key'] for c in b.chips()], ['subject', 'max_usd', 'condition'])
        self.assertFalse(b.chips()[2]['removable'])
        b.rejected.append({'words': 'Lenovo', 'scope': 'brand'})
        key = b.chips()[-1]['key']
        self.assertEqual(apply_action(b, 3, dict(type='remove_chip', key=key)).brief.rejected, [])


class ReaderTestFormatTests(unittest.TestCase):
    """The reader test (#583) marks the list after code applied the reader's answer. Code must never turn a right
    answer into a wrong list: the visible half's expected answers, applied by code, give exactly the expected list."""

    def test_code_keeps_every_expected_answer_of_the_visible_half(self):
        from eval.reader_583 import loosened
        path = Path(__file__).resolve().parents[1] / 'acceptance/scout/reader-583/messages-visible.json'
        items = json.loads(path.read_text(encoding='utf-8'))['items']
        self.assertEqual(len(items), 60)
        for it in items:
            st, exp = it['state'], it['expected']
            b = Brief.from_list(dict(st['list']), 2) if st else Brief()
            offers = {o['id']: o for o in st['offers']} if st else {}
            out = apply_turn(b, 2, it['message'], [Change.parse(c) for c in exp['changes']], offers)
            got = dict(max_usd=out.brief.max_usd, target_usd=out.brief.target_usd, condition=out.brief.condition,
                       rejected=out.brief.rejected)
            self.assertEqual(got, exp['list_after'], it['id'])
            self.assertEqual(loosened(exp['list_after'], got), [], it['id'])
            self.assertEqual(out.refused, [], it['id'])
            self.assertEqual(out.brief.language, exp['language'], it['id'])

    def test_the_list_shape_reads_its_pending_question(self):
        b = Brief.from_list(dict(Brief(subject='laptop').to_dict(), pending={
            'question': 'condition', 'change': {'field': 'condition', 'op': 'set', 'value': 'used_ok'}}), 4)
        self.assertEqual((b.pending.kind, b.pending.turn), ('used', 3))
        self.assertEqual(turn(b, 4, 'eh akid').brief.condition, 'used_ok')
        with self.assertRaises(BriefError):
            Brief.from_list(dict(Brief().to_dict(), pending={'question': 'anything', 'change': None}), 2)


class WorkedConversationTests(unittest.TestCase):
    """The design's two worked conversations, checked after every turn, with references typed as the reader would
    resolve them."""
    SHOWN = {'o1': {'title': 'Creator 14'}, 'o2': {'title': 'Studio 15'}, 'o3': {'title': 'TravelBook 14'},
             'o4': {'title': 'AirPro 14'}}

    def test_english(self):
        b = laptop_under_1000()
        ask(b, 'use', 1)
        b = turn(b, 2, 'Mostly editing videos, some travel', C('use', 'video editing', 'editing videos', 'add'),
                 C('use', 'travel', 'travel', 'add'), offers=self.SHOWN).brief
        self.assertEqual((b.use, b.pending), (['video editing', 'travel'], None))
        b = turn(b, 3, 'I like the first. Not the second, too bulky', C('liked', 'o1', 'I like the first', 'add'),
                 C('rejected', {'offer': 'o2', 'scope': 'listing'}, 'Not the second', 'add'),
                 C('preferences', 'less bulky', 'too bulky', 'add'), offers=self.SHOWN).brief
        b = turn(b, 4, 'Make it $960 instead', C('max_usd', '960', 'Make it $960 instead'), offers=self.SHOWN).brief
        self.assertEqual((b.max_usd, b.liked, b.rejected[0]['offer']), ('960', ['o1'], 'o2'))
        b = turn(b, 5, 'Others like it but lighter?', C('preferences', 'lighter', 'lighter', 'add'), offers=self.SHOWN).brief
        b = turn(b, 6, "What about the second one's battery?", offers=self.SHOWN).brief
        b = turn(b, 7, "I'll take it", C('chosen', 'o4', "I'll take it"), offers=self.SHOWN).brief
        self.assertEqual((b.max_usd, b.condition, b.preferences, b.chosen, b.language),
                         ('960', 'new_only', ['less bulky', 'lighter'], 'o4', 'en'))

    def test_arabizi(self):
        b = turn(Brief(), 1, 'baddi laptop lal jem3a ta7t 700$', C('subject', 'laptop', 'laptop'),
                 C('use', 'university', 'lal jem3a', 'add'), C('max_usd', '700', 'ta7t 700$')).brief
        self.assertEqual((b.max_usd, b.pending, b.language), ('700', None, 'arabizi'))
        b = turn(b, 2, 'la2 l tene t2il, baddi shi akhaf', C('rejected', {'offer': 'o2', 'scope': 'listing'}, 'l tene t2il', 'add'),
                 C('preferences', 'lighter', 'baddi shi akhaf', 'add'), offers=self.SHOWN).brief
        ask(b, 'soft', 2, dict(field='preferences', op='add', value='about 13 inch'))
        b = turn(b, 3, 'eh').brief
        self.assertEqual((b.preferences, b.language), (['lighter', 'about 13 inch'], 'arabizi'))
        b = turn(b, 4, 'khalliha 600$', C('max_usd', '600', 'khalliha 600$')).brief
        self.assertEqual((b.max_usd, b.condition, b.language), ('600', 'new_only', 'arabizi'))
        ask(b, 'used', 4, dict(field='condition', op='set', value='used_ok'))
        b = turn(b, 5, 'eh 3ade iza mosta3mal', C('condition', 'used_ok', '3ade iza mosta3mal')).brief
        self.assertEqual((b.condition, b.max_usd), ('used_ok', '600'))
        b = turn(b, 6, 'la2, bala mosta3mal').brief
        self.assertEqual((b.condition, b.max_usd), ('new_only', '600'))
        ask(b, 'budget', 6)
        b = turn(b, 7, 'fiyyi etla3 la 690$', C('max_usd', '690', 'etla3 la 690$')).brief
        self.assertEqual((b.max_usd, b.condition, b.rejected[0]['offer'], b.language), ('690', 'new_only', 'o2', 'arabizi'))


if __name__ == '__main__':
    unittest.main()
