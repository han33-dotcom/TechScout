"""Hybrid routing of later typed messages (#585, design revision row 1: "AI for judgment, code for simple reactions"),
selected by TECHSCOUT_CONVERSATION_TURNS=hybrid (``app/scout/conversation_hybrid.py``).

Code answers a question about shown cards that its answer fully covers; the multi-step run takes a message that mixes
requests or needs judgment; every code row of the other modes is unchanged. In English, Arabic and Arabizi. Offline: a
scripted reader, a fake search runner and the synthetic shop of the turn tests; no paid model, no real shop."""
import unittest

from app.scout import conversation_recheck as rc
from app.scout.conversation import Brief
from app.scout.conversation_hybrid import HYBRID, code_answers, covered
from app.scout.conversation_reader import Reading
from app.scout.conversation_turn import TURN_MODES, TURNS_ENV, ScoutTurns, turn_mode
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real catalogue cache (#326)
from tests.test_scout_conversation_reader import answer, ch
from tests.test_scout_conversation_turn import (EARLIER, THREE, conversation, headphones_under_130, offer, shown,
                                                turns)

TITLES = [e['offer']['title'] for e in THREE.values()]   # Sony WH-CH720N, JBL Tune 770NC, Samsung Galaxy Buds3

# Questions code's answer fully covers: one topic it states from a re-read (or a comparison), the cards, nothing else.
COVERED = {
    'en': ['Which is cheaper?', 'Is the second one still in stock?', 'Compare the first two',
           "What's the battery life of the Sony?", 'how much is the JBL?', 'which has more storage, the first or the third?',
           'is it new?', 'which one is lighter, the Sony or the JBL?', 'Is number 2 cheaper than 3?'],
    'ar': ['أي وحدة أخف؟', 'قديش سعر التانية؟', 'قارن الأولى والتانية', 'شو وزن الأولى؟', 'والمستعمل بيطلع أرخص؟'],
    'arabizi': ['aya wa7de arkhas?', '2adde se3r l tene?', '2aren l awwal w l tene', 'l awwal mawjoud?'],
}
# Messages with a part code cannot answer: a judgment, a colour, a new request, several intents.
NOT_COVERED = {
    'en': ['is the second one good for gaming?', 'does the first come in black?', 'which is better for school?',
           'compare the first two and find me something lighter',
           'which is lighter? also show me something with more RAM', 'tell me more about the Samsung',
           'is the second one lighter and good for gaming?',
           'is the second one good for gaming, and does it come in black?'],
    'ar': ['في شي أخف؟', 'التانية أخف ومنيحة للألعاب؟', 'الأولى منيحة للألعاب؟', 'قارن الأولى والتانية ولاقيلي وحدة أخف'],
    'arabizi': ['fi shi akhaf?', 'l tene akhaf w mni7a lal gaming?', 'l awwal mni7 lal gaming?',
                '2aren l awwal w l tene w dawwerle 3a wa7de akhaf'],
}


def conv():
    return conversation(headphones_under_130(), {k: dict(v) for k, v in THREE.items()}, EARLIER)


def with_spare():
    """The three shown cards and a fourth one the search opened but did not show (checked for the same need)."""
    offers = {k: dict(v) for k, v in THREE.items()}
    offers['o4'] = dict(number=4, state='earlier', offer=offer(4, 'JBL Live 670NC', '99.00'),
                        read_at='2026-12-02T17:00:00Z', need=rc.need_key(headphones_under_130()))
    return conversation(headphones_under_130(), offers, EARLIER)


def prepare(reader_step, text, mode=HYBRID, conversation_=None):
    t, runner = turns(reader_step, mode=mode)
    p = t.prepare(conversation_ or conv(), dict(n=2, text=text, action=None))
    return p, t, runner


class SwitchTests(unittest.TestCase):
    def test_hybrid_is_selectable(self):
        self.assertIn('hybrid', TURN_MODES)
        self.assertEqual(turn_mode({TURNS_ENV: ' Hybrid '}), 'hybrid')
        self.assertEqual(ScoutTurns(reader_provider=None, runner_factory=lambda: None, mode='hybrid').mode, 'hybrid')


class CoveredTests(unittest.TestCase):
    def test_questions_code_fully_answers(self):
        for lang, texts in COVERED.items():
            for text in texts:
                with self.subTest(lang=lang, text=text):
                    self.assertTrue(covered(text, TITLES, [1, 2, 3]))

    def test_messages_with_a_part_code_cannot_answer(self):
        for lang, texts in NOT_COVERED.items():
            for text in texts:
                with self.subTest(lang=lang, text=text):
                    self.assertFalse(covered(text, TITLES, [1, 2, 3]))

    def test_price_words_and_card_numbers_are_parts_code_understands(self):
        # Weakness 1 after #610: code resolves these to cards of the newest list, so code can answer the question.
        for text in ('which is lighter, the cheapest one or number 2?', 'what is the battery of the most expensive one?',
                     'is the cheaper one in stock?', 'compare option 1 and #3',
                     'shu batteriyet el arkhas?', 'كم سعر الأرخص؟', 'قديش وزن رقم ٢؟'):
            with self.subTest(text=text):
                self.assertTrue(covered(text, TITLES, [1, 2, 3]))
        # A content word still sends the message to the run.
        for text in ('is the cheapest one good for gaming?', 'find something like number 2 but lighter'):
            with self.subTest(text=text):
                self.assertFalse(covered(text, TITLES, [1, 2, 3]))

    def test_a_card_is_named_by_its_title_only_when_it_is_one_of_the_conversations_cards(self):
        self.assertTrue(covered('is the Xiaomi cheaper?', TITLES + ['Xiaomi Buds 5'], [1, 2, 3, 4]))
        self.assertFalse(covered('is the Xiaomi cheaper?', TITLES, [1, 2, 3]))

    def test_the_readers_output_decides_first(self):
        reading = Reading('ask_offers', ['o1'], None, 'en', [], False, 'completed')
        self.assertTrue(code_answers(reading, 'ask_offers', ['o1'], 'is the first one in stock?', conv()))
        # Any change the reader reports makes it a mixed message: the run takes it.
        changed = Reading('ask_offers', ['o1'], None, 'en', [object()], False, 'completed')
        self.assertFalse(code_answers(changed, 'ask_offers', ['o1'], 'is the first one in stock?', conv()))
        # A card the reader named that is not one of this conversation's: not resolved.
        dropped = Reading('ask_offers', [], None, 'en', [], False, 'completed', dropped_references=['o9'])
        self.assertFalse(code_answers(dropped, 'ask_offers', [], 'is the first one in stock?', conv()))
        for intent in ('need', 'feedback', 'unclear', None):
            self.assertFalse(code_answers(reading, intent, ['o1'], 'is the first one in stock?', conv()))
        failed = Reading(None, [], None, None, [], True, 'timeout')
        self.assertFalse(code_answers(failed, 'ask_offers', [], 'is the first one in stock?', conv()))


class CodeAnswerTests(unittest.TestCase):
    """A question code fully covers: answered by code from a re-read in this turn, with no search and no model call,
    exactly as the table answers it."""

    CASES = [('en', 'Which is cheaper, the Sony or the JBL?', ['o1', 'o2']),
             ('ar', 'قديش سعر التانية؟', ['o2']),
             ('arabizi', 'aya wa7de arkhas, l awwal aw l tene?', ['o1', 'o2'])]

    def test_code_answers_in_each_language(self):
        for lang, text, refs in self.CASES:
            with self.subTest(lang=lang):
                step = answer('ask_offers', [], references=refs, language=lang)
                p, t, runner = prepare(step, text)
                self.assertEqual((p.lane, p.plan.kind), ('quick', 'answer'))
                out = p.run(lambda e: None, lambda: False)
                self.assertEqual((out['searched'], runner.requests), (False, []))
                self.assertEqual(out['messages'][0]['offers'], refs)
                self.assertEqual(len(t.shelf.reads()), len(refs))   # each card re-read in this turn
                # The same answer the table gives.
                q, _, _ = prepare(step, text, mode='table')
                self.assertEqual(q.run(lambda e: None, lambda: False)['messages'][0]['text'],
                                 out['messages'][0]['text'])

    def test_steps_sends_the_same_question_to_the_run(self):
        p, *_ = prepare(answer('ask_offers', [], references=['o1', 'o2']), 'Which is cheaper, the Sony or the JBL?',
                        mode='steps')
        self.assertEqual((p.lane, p.plan.kind), ('search', 'run'))

    def test_nothing_readable_goes_to_the_run(self):
        t, runner = turns(answer('ask_offers', [], references=['o1']), mode=HYBRID)
        t.shelf.failing.update({'p1', 'p2', 'p3'})
        p = t.prepare(conv(), dict(n=2, text='is the first one in stock?', action=None))
        self.assertEqual((p.lane, p.plan.kind), ('search', 'run'))


class RunTests(unittest.TestCase):
    """A message that mixes requests or needs judgment: the multi-step run, as in steps, in each language."""

    def assert_run(self, step, text, conversation_=None, refs=None):
        p, t, runner = prepare(step, text, conversation_=conversation_)
        self.assertEqual((p.lane, p.plan.kind), ('search', 'run'), text)
        if refs is not None:
            self.assertEqual(p.plan.references, refs)
        out = p.run(lambda e: None, lambda: False)
        sent = runner.requests[0]['conversation']
        self.assertTrue(sent['steps'])                      # the run's request, with the cards as leads
        self.assertEqual(sent['latest_message'], text)
        self.assertTrue(out['searched'])
        return p, out

    def test_a_question_code_cannot_answer(self):
        for lang, text in (('en', 'is the second one good for gaming?'), ('ar', 'التانية منيحة للرياضة؟'),
                           ('arabizi', 'l tene mni7a lal gym?')):
            with self.subTest(lang=lang):
                self.assert_run(answer('ask_offers', [], references=['o2'], language=lang), text, refs=['o2'])

    def test_several_intents_in_one_message(self):
        for lang, text in (('en', 'is the second one good for gaming, and does it come in black?'),
                           ('ar', 'قارن الأولى والتانية ولاقيلي وحدة أخف'),
                           ('arabizi', '2aren l awwal w l tene w dawwerle 3a wa7de akhaf')):
            with self.subTest(lang=lang):
                self.assert_run(answer('ask_offers', [], references=['o1', 'o2'], language=lang), text)

    def test_a_question_with_a_list_change(self):
        for lang, text, quote in (('en', 'which is cheaper? and only ones with noise cancelling', 'only ones with noise '
                                   'cancelling'),
                                  ('ar', 'أي وحدة أرخص؟ وبدي وحدة فيها عزل صوت', 'بدي وحدة فيها عزل صوت'),
                                  ('arabizi', 'aya wa7de arkhas? w baddi wa7de fiya noise cancelling',
                                   'baddi wa7de fiya noise cancelling')):
            with self.subTest(lang=lang):
                step = answer('ask_offers', [ch('requirements', 'add', quote, value_text='noise cancelling',
                                                hard=True)], references=['o1', 'o2', 'o3'], language=lang)
                p, out = self.assert_run(step, text)
                self.assertEqual(out['brief']['requirements'][0]['text'], 'noise cancelling')

    def test_a_reaction_with_a_new_request_skips_the_spare_first_refine(self):
        """steps tries the spare offers in code first; hybrid gives the reaction to the run, which sees the spare
        offers as leads and can compare them with the card the buyer reacted to."""
        for lang, text, quote in (('en', 'not that one, something lighter', 'something lighter'),
                                  ('ar', 'مش هيدي، بدي شي أخف', 'شي أخف'),
                                  ('arabizi', 'msh hayde, baddi shi akhaf', 'shi akhaf')):
            with self.subTest(lang=lang):
                step = answer('feedback', [ch('rejected', 'add', text, offer='o1', scope='listing'),
                                           ch('preferences', 'add', quote, value_text='lighter')],
                              references=['o1'], language=lang)
                p, out = self.assert_run(step, text, conversation_=with_spare())
                leads = [o['number'] for o in p._turns.runner_factory().requests[0]['conversation']['earlier_offers']]
                self.assertIn(4, leads)          # the spare card is a lead of the run
                self.assertNotIn(1, leads)       # the rejected one is not
                q, *_ = prepare(step, text, mode='steps', conversation_=with_spare())
                # steps re-checks the spare offer in code first; one card left searches for more (#658)
                self.assertEqual((q.lane, q.plan.kind, q.plan.keep), ('search', 'run', ['o4']))

    def test_a_new_need_that_is_not_a_plain_search(self):
        for lang, text, use in (('en', 'actually they are for my son, for his online classes', 'online classes'),
                                ('ar', 'بالحقيقة لابني، للدروس أونلاين', 'online classes'),
                                ('arabizi', 'aslan hene la ibne, lal online classes', 'online classes')):
            with self.subTest(lang=lang):
                step = answer('need', [ch('use', 'add', text, value_text=use)], language=lang)
                self.assert_run(step, text)


class UnchangedCodeRowTests(unittest.TestCase):
    """What code handles in both other modes stays code in hybrid."""

    def same_in_all_modes(self, step, text, want):
        for mode in ('table', 'steps', HYBRID):
            with self.subTest(mode=mode):
                p, *_ = prepare(step, text, mode=mode)
                self.assertEqual((p.lane, p.plan.kind), want)

    def test_thanks(self):
        self.same_in_all_modes(answer('acknowledge'), 'thanks', ('quick', 'reply'))
        self.same_in_all_modes(answer('acknowledge', language='ar'), 'يعطيك العافية', ('quick', 'reply'))
        self.same_in_all_modes(answer('acknowledge', language='arabizi'), 'merci ktir', ('quick', 'reply'))

    def test_a_rejection_alone_refines(self):
        step = answer('feedback', [ch('rejected', 'add', 'not the JBL', offer='o2', scope='listing')], references=['o2'])
        self.same_in_all_modes(step, 'not the JBL', ('quick', 'refine'))

    def test_a_stricter_maximum_refines(self):
        step = answer('need', [ch('max_usd', 'set', 'ma baddi edfa3 aktar men 115', value_text='115')],
                      language='arabizi')
        self.same_in_all_modes(step, 'ma baddi edfa3 aktar men 115', ('quick', 'refine'))

    def test_a_doubtful_raise_is_codes_one_tap_question(self):
        step = answer('need', [ch('max_usd', 'set', 'بقدر وصل لـ 200', value_text='200')], language='ar')
        self.same_in_all_modes(step, 'يمكن بقدر وصل لـ 200', ('quick', 'ask'))

    def test_a_choice_is_rechecked_by_code(self):
        step = answer('choose', [ch('chosen', 'set', "I'll take the Sony", offer='o1')], references=['o1'])
        self.same_in_all_modes(step, "I'll take the Sony", ('quick', 'reply'))

    def test_out_of_scope(self):
        self.same_in_all_modes(answer('out_of_scope'), 'can you deliver it to Tripoli tomorrow?', ('quick', 'reply'))


if __name__ == '__main__':
    unittest.main()
