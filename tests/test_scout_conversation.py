"""The buyer's list ("brief") and its code rules (#582, task 1.2; design section 2). Offline: no model, no shop."""
import json
import unittest

from app.scout.conversation import Brief, BriefError, Change, apply_action, apply_turn, ask


def turn(brief, n, message, *changes):
    return apply_turn(brief, n, message, list(changes))


def laptop_under_1000():
    out = turn(Brief(), 1, 'I want a laptop under $1000',
               Change('subject', 'laptop', 'laptop'), Change('max_usd', '1000', 'under $1000'))
    assert out.ask is None and out.brief.max_usd == '1000', out
    return out.brief


class QuoteRuleTests(unittest.TestCase):
    def test_a_change_counts_only_with_a_quote_from_this_message(self):
        out = turn(Brief(), 1, 'I want a laptop', Change('subject', 'laptop', 'laptop'),
                   Change('use', 'video editing', 'What will you use it for?', op='add'),   # Scout's words
                   Change('preference', 'light', '', op='add'))
        self.assertEqual(out.brief.subject, 'laptop')
        self.assertEqual(out.brief.use, [])
        self.assertEqual([r for _, r in out.refused], ['quote_not_in_message', 'no_quote'])
        self.assertEqual(out.brief.sources['subject'], {'turn': 1, 'quote': 'laptop'})

    def test_every_number_in_the_value_must_be_in_the_quote(self):
        out = turn(Brief(), 1, 'a laptop with lots of RAM', Change('requirement', '32GB RAM', 'lots of RAM',
                                                                     op='add', hard=True))
        self.assertEqual(out.refused[0][1], 'number_not_in_quote')
        self.assertEqual(out.brief.requirements, [])

    def test_a_hard_requirement_uses_only_the_buyers_words(self):
        out = turn(Brief(), 1, 'a laptop with at least 16GB RAM',
                   Change('requirement', '16GB RAM', 'at least 16GB RAM', op='add', hard=True),
                   Change('requirement', '16GB fast RAM', 'at least 16GB RAM', op='add', hard=True))
        self.assertEqual(out.brief.requirements, [{'text': '16GB RAM', 'hard': True}])
        self.assertEqual(out.refused[0][1], 'requirement_words_not_said')

    def test_the_input_brief_is_not_changed(self):
        brief = laptop_under_1000()
        before = brief.to_dict()
        turn(brief, 2, 'make it $500', Change('max_usd', '500', 'make it $500'))
        self.assertEqual(brief.to_dict(), before)

    def test_the_newest_message_wins_for_that_field_only(self):
        brief = laptop_under_1000()
        out = turn(brief, 2, 'actually a tablet', Change('subject', 'tablet', 'a tablet'))
        self.assertEqual((out.brief.subject, out.brief.max_usd), ('tablet', '1000'))
        self.assertEqual(turn(brief, 2, 'a fridge', Change('subject', 'fridge', 'fridge')).refused[0][1],
                         'not_a_category')


class MaximumTests(unittest.TestCase):
    def test_ceiling_words_make_a_hard_maximum_in_three_languages(self):
        for message, quote, amount in (('laptop under $1000', 'under $1000', '1000'),
                                       ('baddi laptop ta7t 700$', 'ta7t 700$', '700'),
                                       ('بدي لابتوب تحت ٧٠٠ دولار', 'تحت ٧٠٠ دولار', '700')):
            out = turn(Brief(), 1, message, Change('max_usd', amount, quote))
            self.assertEqual((out.brief.max_usd, out.ask), (amount, None), message)

    def test_around_is_a_target_and_never_removes_a_maximum(self):
        out = turn(Brief(), 1, 'a laptop around $800', Change('max_usd', '800', 'around $800'))
        self.assertEqual((out.brief.max_usd, out.brief.target_usd), (None, '800'))
        brief = laptop_under_1000()
        out = turn(brief, 2, 'around 800 is ideal', Change('max_usd', None, 'around 800 is ideal'),
                   Change('target_usd', '800', 'around 800'))
        self.assertEqual((out.brief.max_usd, out.brief.target_usd), ('1000', '800'))
        self.assertEqual(out.refused[0][1], 'removal_not_explicit')
        self.assertEqual(out.ask.kind, 'remove_max')

    def test_a_bare_lower_amount_replaces_the_maximum_and_stays_hard(self):
        out = turn(laptop_under_1000(), 2, 'Make it $960 instead', Change('max_usd', '960', 'Make it $960 instead'))
        self.assertEqual((out.brief.max_usd, out.ask), ('960', None))
        self.assertEqual(out.brief.sources['max_usd']['quote'], 'Make it $960 instead')
        self.assertEqual(out.brief.checker_text(), 'under $960')   # "$1000" has left the checker's text

    def test_raising_must_be_explicit_otherwise_scout_asks(self):
        brief = laptop_under_1000()
        out = turn(brief, 2, '$1200 then', Change('max_usd', '1200', '$1200'))
        self.assertEqual(out.brief.max_usd, '1000')
        self.assertEqual((out.refused[0][1], out.ask.kind, out.ask.change['value']),
                         ('raise_not_explicit', 'raise_max', '1200'))
        yes = turn(out.brief, 3, 'yes')
        self.assertEqual((yes.answered, yes.brief.max_usd), ('yes', '1200'))
        for message, quote in (('I can go to $1200', 'go to $1200'), ('fiyyi etla3 la 1200$', 'etla3 la 1200$'),
                               ('make it $1200', 'make it $1200')):
            self.assertEqual(turn(brief, 2, message, Change('max_usd', '1200', quote)).brief.max_usd, '1200', message)

    def test_a_first_bare_amount_needs_a_ceiling_word_or_a_budget_question(self):
        out = turn(Brief(), 1, 'laptop 700$', Change('max_usd', '700', '700$'))
        self.assertEqual((out.brief.max_usd, out.refused[0][1], out.ask.kind), (None, 'needs_ceiling_word', 'check_max'))
        brief = Brief(subject='laptop')
        ask(brief, 'budget', 1)
        out = turn(brief, 2, '700$', Change('max_usd', '700', '700$'))
        self.assertEqual((out.brief.max_usd, out.ask), ('700', None))

    def test_a_maximum_in_lbp_is_never_converted(self):
        out = turn(Brief(), 1, 'phone under 50,000,000 LBP', Change('max_usd', '560', 'under 50,000,000 LBP'),
                   Change('max_usd', '50000000', 'under 50,000,000 LBP'))
        self.assertIsNone(out.brief.max_usd)
        self.assertEqual({r for _, r in out.refused}, {'number_not_in_quote', 'lbp_not_converted'})
        self.assertEqual((out.ask.kind, out.ask.change), ('budget_usd', None))

    def test_only_an_explicit_removal_drops_the_maximum(self):
        for message in ('no budget', 'price doesn\'t matter', 'ma fi budget', 'بدون ميزانية'):
            out = turn(laptop_under_1000(), 2, message, Change('max_usd', None, message))
            self.assertIsNone(out.brief.max_usd, message)
            self.assertNotIn('max_usd', out.brief.sources)
        out = turn(laptop_under_1000(), 2, 'show me better ones', Change('max_usd', None, 'better ones'))
        self.assertEqual((out.brief.max_usd, out.ask.kind), ('1000', 'remove_max'))

    def test_a_ceiling_the_reader_missed_holds_meanwhile_and_is_asked_about(self):
        out = turn(laptop_under_1000(), 2, 'actually under $500')
        self.assertEqual((out.brief.max_usd, out.ask.kind, out.ask.change['value']), ('500', 'check_max', '500'))
        self.assertEqual(turn(out.brief, 3, 'yes').brief.max_usd, '500')
        no = turn(out.brief, 3, 'no')
        self.assertEqual((no.answered, no.brief.max_usd), ('no', '1000'))
        self.assertEqual(no.brief.sources['max_usd']['quote'], 'under $1000')

    def test_a_different_reading_keeps_the_stricter_maximum(self):
        out = turn(Brief(), 1, 'laptop under $800', Change('max_usd', '800', 'under $800'),
                   Change('max_usd', '900', 'under $800'))
        self.assertEqual(out.brief.max_usd, '800')
        # The reader proposes a looser one than the words say: code's reading holds and Scout asks.
        out = turn(laptop_under_1000(), 2, 'under $600 please, make it 900', Change('max_usd', '900', 'make it 900'))
        self.assertEqual((out.brief.max_usd, out.ask.kind), ('600', 'check_max'))

    def test_a_question_is_not_a_constraint(self):
        out = turn(laptop_under_1000(), 2, 'the price is under $500 for the second one?')
        self.assertEqual((out.brief.max_usd, out.ask), ('1000', None))


class UsedTests(unittest.TestCase):
    def test_used_opens_only_with_the_buyers_explicit_acceptance(self):
        for message in ('ma baddi mosta3mal', 'is the second one used?', 'I have a used laptop, want a new one',
                        'ما بدي مستعمل'):
            out = turn(Brief(), 1, message, Change('condition', 'used_ok', message))
            self.assertEqual((out.brief.condition, out.refused[0][1]), ('new_only', 'not_an_opt_in'), message)
        out = turn(Brief(), 1, 'used is fine', Change('condition', 'used_ok', 'used is fine'))
        self.assertEqual(out.brief.condition, 'used_ok')

    def test_a_refusal_closes_used_items_whatever_the_reader_proposes(self):
        brief = turn(Brief(), 1, 'used is fine', Change('condition', 'used_ok', 'used is fine')).brief
        for message in ('no, only new', 'la2, bala mosta3mal', 'جديد فقط'):
            out = turn(brief, 2, message)                      # the reader missed it
            self.assertEqual(out.brief.condition, 'new_only', message)
            out = turn(brief, 2, message, Change('condition', 'used_ok', message))
            self.assertEqual(out.brief.condition, 'new_only', message)

    def test_an_acceptance_the_reader_missed_is_asked_about_not_applied(self):
        out = turn(Brief(), 1, 'second-hand is ok')
        self.assertEqual((out.brief.condition, out.ask.kind), ('new_only', 'used'))
        self.assertEqual(turn(out.brief, 2, 'yes').brief.condition, 'used_ok')

    def test_yes_opens_used_only_right_after_the_used_question(self):
        brief = Brief()
        ask(brief, 'used', 3, dict(field='condition', value='used_ok'))
        self.assertEqual(turn(brief, 4, 'eh').brief.condition, 'used_ok')
        self.assertEqual(turn(brief, 4, 'نعم').brief.condition, 'used_ok')
        self.assertEqual(turn(brief, 5, 'yes').brief.condition, 'new_only')   # asked two turns ago
        self.assertEqual(turn(brief, 4, 'ok').brief.condition, 'new_only')    # an acknowledgement is not a yes
        self.assertEqual(turn(brief, 4, 'no').brief.condition, 'new_only')
        self.assertIsNone(turn(brief, 4, 'whatever, show me').brief.pending)

    def test_a_yes_answers_only_the_pending_question(self):
        brief = laptop_under_1000()
        ask(brief, 'used', 1, dict(field='condition', value='used_ok'))
        out = turn(brief, 2, 'yes', Change('max_usd', '2000', 'yes'))
        self.assertEqual((out.brief.condition, out.brief.max_usd), ('used_ok', '1000'))
        self.assertEqual(out.refused[0][1], 'answered_pending_question')
        self.assertIsNone(out.brief.pending)
        self.assertEqual(turn(laptop_under_1000(), 2, 'yes').brief.to_dict()['condition'], 'new_only')


class QuestionTests(unittest.TestCase):
    def test_a_soft_question_can_change_only_a_preference_or_a_use(self):
        for change in (dict(field='max_usd', value='500'), dict(field='condition', value='used_ok'),
                       dict(field='requirement', value='16GB RAM')):
            with self.assertRaises(BriefError):
                ask(Brief(), 'soft', 1, change)
        brief = Brief()
        ask(brief, 'soft', 1, dict(field='preference', value='about 13 inch'))
        self.assertEqual(turn(brief, 2, 'eh').brief.preferences, ['about 13 inch'])

    def test_code_written_questions_carry_only_their_own_change(self):
        with self.assertRaises(BriefError):
            ask(Brief(), 'used', 1, dict(field='max_usd', value='500'))
        with self.assertRaises(BriefError):
            ask(Brief(), 'budget', 1, dict(field='max_usd', value='500'))
        b = Brief()
        self.assertEqual([ask(b, 'use', 1).id, ask(b, 'budget', 2).id, b.questions_asked], ['q1', 'q2', 2])


class ModelAndCheckerTextTests(unittest.TestCase):
    def test_a_replaced_spec_leaves_the_checker_text(self):
        out = turn(Brief(), 1, 'iPhone 16 128GB', Change('exact_model', 'iPhone 16 128GB', 'iPhone 16 128GB'))
        out = turn(out.brief, 2, 'actually 256GB', Change('exact_model', 'iPhone 16 256GB', 'actually 256GB'))
        self.assertEqual(out.brief.exact_model, 'iPhone 16 256GB')
        self.assertNotIn('128', out.brief.checker_text())
        bad = turn(out.brief, 3, 'actually 512GB', Change('exact_model', 'iPhone 16 Pro Max 512GB', 'actually 512GB'))
        self.assertEqual((bad.brief.exact_model, bad.refused[0][1]), ('iPhone 16 256GB', 'model_words_not_said'))

    def test_checker_text_holds_only_what_is_in_force(self):
        brief = turn(Brief(), 1, 'iPhone 16 128GB under $1000, used is fine, with 5G',
                     Change('exact_model', 'iPhone 16 128GB', 'iPhone 16 128GB'),
                     Change('max_usd', '1000', 'under $1000'), Change('condition', 'used_ok', 'used is fine'),
                     Change('requirement', '5G', 'with 5G', op='add', hard=True)).brief
        self.assertEqual(brief.checker_text(), 'iPhone 16 128GB\n5G\nunder $1000\nused is fine')
        brief = turn(brief, 2, 'no only new').brief
        self.assertEqual(brief.checker_text(), 'iPhone 16 128GB\n5G\nunder $1000')

    def test_an_order_must_be_read_in_the_quote(self):
        out = turn(Brief(), 1, 'show the cheapest first', Change('order', 'price', 'the cheapest'),
                   Change('order', 'warranty', 'the cheapest'))
        self.assertEqual((out.brief.order, out.refused[0][1]), ('price', 'order_not_said'))


class StorageTests(unittest.TestCase):
    def test_a_brief_survives_json_and_back(self):
        brief = laptop_under_1000()
        ask(brief, 'use', 1)
        again = Brief.from_dict(json.loads(json.dumps(brief.to_dict())))
        self.assertEqual(again.to_dict(), brief.to_dict())
        self.assertEqual(again.pending.kind, 'use')

    def test_a_tampered_brief_is_refused(self):
        good = laptop_under_1000().to_dict()
        for patch in (dict(max_usd=1000.0), dict(max_usd='0'), dict(max_usd='1,000'), dict(condition='any'),
                      dict(subject='fridge'), dict(hacked=True), dict(rejected=[{'offer': 'x', 'scope': 'listing'}]),
                      dict(pending=dict(id='q1', kind='soft', turn=1, change=dict(field='max_usd', value='9'),
                                        previous=None)),
                      dict(sources={'max_usd': {'turn': 1, 'quote': 'x' * 400}}),
                      dict(pending=dict(id='q1', kind='check_max', turn=1, change=dict(field='max_usd', value='500'),
                                        previous=dict(value='lots', source=None)))):
            with self.assertRaises(BriefError, msg=str(patch)):
                Brief.from_dict({**good, **patch})


class ActionTests(unittest.TestCase):
    OFFERS = {'o1', 'o2', 'o3'}

    def test_like_reject_undo_and_choose(self):
        b = laptop_under_1000()
        b = apply_action(b, 2, dict(type='like', offer='o1'), self.OFFERS).brief
        b = apply_action(b, 2, dict(type='reject', offer='o2'), self.OFFERS).brief
        self.assertEqual((b.liked, b.rejected), (['o1'], [{'offer': 'o2', 'scope': 'listing'}]))
        with self.assertRaises(BriefError):
            apply_action(b, 3, dict(type='choose', offer='o2'), self.OFFERS)
        with self.assertRaises(BriefError):
            apply_action(b, 3, dict(type='like', offer='o9'), self.OFFERS)
        b = apply_action(b, 3, dict(type='undo_reject', offer='o2'), self.OFFERS).brief
        b = apply_action(b, 3, dict(type='choose', offer='o2'), self.OFFERS).brief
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


class WorkedConversationTests(unittest.TestCase):
    """The two worked conversations of the design, checked after every turn (references are clicks here;
    resolving "the second one" in typed text is #587)."""

    def test_english(self):
        b = laptop_under_1000()
        ask(b, 'use', 1)
        b = turn(b, 2, 'Mostly editing videos, some travel',
                 Change('use', 'video editing', 'editing videos', op='add'), Change('use', 'travel', 'travel', op='add')).brief
        self.assertEqual((b.use, b.pending), (['video editing', 'travel'], None))
        b = turn(b, 3, 'I like the first. Not the second, too bulky',
                 Change('preference', 'less bulky', 'too bulky', op='add')).brief
        b = apply_action(b, 3, dict(type='like', offer='o1'), {'o1', 'o2', 'o3'}).brief
        b = apply_action(b, 3, dict(type='reject', offer='o2'), {'o1', 'o2', 'o3'}).brief
        b = turn(b, 4, 'Make it $960 instead', Change('max_usd', '960', 'Make it $960 instead')).brief
        self.assertEqual((b.max_usd, b.liked, b.rejected[0]['offer']), ('960', ['o1'], 'o2'))
        b = turn(b, 5, 'Others like it but lighter?', Change('preference', 'lighter', 'lighter', op='add')).brief
        b = turn(b, 6, "What about the second one's battery?").brief
        b = apply_action(b, 7, dict(type='choose', offer='o4'), {'o1', 'o3', 'o4'}).brief
        self.assertEqual((b.max_usd, b.condition, b.preferences, b.chosen),
                         ('960', 'new_only', ['less bulky', 'lighter'], 'o4'))

    def test_arabizi(self):
        b = turn(Brief(language='arabizi'), 1, 'baddi laptop lal jem3a ta7t 700$',
                 Change('subject', 'laptop', 'laptop'), Change('use', 'university', 'lal jem3a', op='add'),
                 Change('max_usd', '700', 'ta7t 700$')).brief
        self.assertEqual((b.max_usd, b.pending), ('700', None))
        b = turn(b, 2, 'la2 l tene t2il, baddi shi akhaf', Change('preference', 'lighter', 'baddi shi akhaf', op='add')).brief
        b = apply_action(b, 2, dict(type='reject', offer='o2'), {'o1', 'o2', 'o3'}).brief
        ask(b, 'soft', 2, dict(field='preference', value='about 13 inch'))
        b = turn(b, 3, 'eh').brief
        self.assertEqual(b.preferences, ['lighter', 'about 13 inch'])
        b = turn(b, 4, 'khalliha 600$', Change('max_usd', '600', 'khalliha 600$')).brief
        self.assertEqual((b.max_usd, b.condition), ('600', 'new_only'))
        ask(b, 'used', 4, dict(field='condition', value='used_ok'))
        b = turn(b, 5, 'eh 3ade iza mosta3mal', Change('condition', 'used_ok', '3ade iza mosta3mal')).brief
        self.assertEqual((b.condition, b.max_usd), ('used_ok', '600'))
        b = turn(b, 6, 'la2, bala mosta3mal').brief
        self.assertEqual((b.condition, b.max_usd), ('new_only', '600'))
        ask(b, 'budget', 6)
        b = turn(b, 7, 'fiyyi etla3 la 690$', Change('max_usd', '690', 'etla3 la 690$')).brief
        self.assertEqual((b.max_usd, b.condition, b.rejected[0]['offer']), ('690', 'new_only', 'o2'))


if __name__ == '__main__':
    unittest.main()
