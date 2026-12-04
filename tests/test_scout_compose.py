"""The reply written after the offers are checked (app/scout/compose.py, restructure steps 6-7).

The research call's message is not the reply: one short call writes an opening, a reason per pick (by letter) and at
most one question from the checked offers; code writes every price, stock and condition. A sentence code cannot
confirm is sent back once, then left out; the pick and its facts stay. Off unless the configuration asks.
Offline: scripted models and synthetic shops.
"""
import unittest

from app.scout.agent import RunConfig, ScoutAgent, compose_after_check
from app.scout.catalog import ShopSearch
from app.scout.compose import COMPOSE_NOTE, COMPOSE_PROMPT, Composed, Reason, merged, pick_line
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real catalogue cache (#326)
from tests.test_scout import ALPHA, BETA, GAMMA, REQ, ScriptedProvider, claim, step, web

OPEN = step('open', [dict(tool='open', url='https://alpha.example/products/sony-ch520')])
SHORT = 'Alpha Shop has it.'


def reply(answer='The black Sony WH-CH520 is available new in Lebanon.',
          reasons=(('A', 'It is the black colour you asked for.'),), question=None):
    return dict(answer=answer, picks=[dict(letter=k, reason=r) for k, r in reasons], question=question)


class ComposeTests(unittest.TestCase):
    def run_agent(self, *after, message=SHORT, compose=True, config=None):
        fin = dict(status='offers', request_kind='exact', message=message, offers=[claim('P1')], question=None,
                   budget_max_usd=None)
        w = web()
        self.provider = ScriptedProvider([OPEN, step('done', final_=fin), *after])
        agent = ScoutAgent(self.provider, web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]),
                           config=config or RunConfig(max_turns=5, compose=compose))
        agent.keep_confirmed_sentences = True
        return agent.run(dict(REQ))

    def test_code_writes_the_facts_and_the_model_the_words(self):
        result = self.run_agent(reply())
        lines = result.message.splitlines()
        self.assertEqual(lines[0], 'The black Sony WH-CH520 is available new in Lebanon.')
        self.assertTrue(lines[1].startswith('1. Alpha Shop: Sony WH-CH520 Wireless Headphones'), lines[1])
        self.assertIn('USD 42.00 listed, in stock, new', lines[1])
        self.assertIn('It is the black colour you asked for.', lines[1])
        self.assertNotIn(SHORT, result.message)
        self.assertFalse(result.parts['replaced'])
        calls = [c for c in result.model_calls if c.get('compose')]
        self.assertEqual(len(calls), 1)
        seen = self.provider.seen[-1]
        self.assertEqual(seen['offers'][0]['letter'], 'A')
        self.assertEqual(seen['offers'][0]['price'], 'USD 42.00')

    def test_an_unconfirmed_reason_is_sent_back_once_then_left_out_but_the_pick_stays(self):
        bad = (('A', 'It is sealed and the cheapest in Lebanon at USD 30.'),)
        result = self.run_agent(reply(reasons=bad), reply(reasons=bad))
        self.assertEqual(len([c for c in result.model_calls if c.get('compose')]), 2)
        self.assertIn('unconfirmed', self.provider.seen[-1])
        self.assertIn('A', self.provider.seen[-1]['unconfirmed'])
        self.assertIn('1. Alpha Shop: Sony WH-CH520', result.message)
        self.assertNotIn('sealed', result.message)
        self.assertNotIn('USD 30', result.message)
        self.assertEqual(result.parts['shortened'], 1)

    def test_a_corrected_reason_is_used(self):
        bad = (('A', 'It is sealed.'),)
        good = (('A', 'It is the black colour you asked for.'),)
        result = self.run_agent(reply(reasons=bad), reply(reasons=good))
        self.assertIn('It is the black colour you asked for.', result.message)
        self.assertEqual(result.parts['shortened'], 0)

    def test_letters_it_was_not_shown_and_repeats_are_ignored(self):
        result = self.run_agent(reply(reasons=(('Z', 'Made up.'), ('A', 'Black, as asked.'), ('A', 'Again.'))))
        self.assertEqual(result.message.count('1. Alpha Shop'), 1)
        self.assertNotIn('Made up', result.message)
        self.assertNotIn('Again', result.message)

    def test_the_question_comes_after_the_picks(self):
        result = self.run_agent(reply(question='Do you need a microphone for calls?'))
        lines = result.message.splitlines()
        self.assertLess(next(i for i, x in enumerate(lines) if x.startswith('1. ')),
                        lines.index('Do you need a microphone for calls?'))

    def test_a_failed_call_keeps_the_earlier_path(self):
        for status in ('timeout', 'budget_denied'):
            result = self.run_agent(status)
            self.assertIn(SHORT, result.message)
            self.assertEqual(len([c for c in result.model_calls if c.get('compose')]), 1)
        result = self.run_agent(dict(wrong='shape'))
        self.assertTrue(any('could not be written after the check' in w for w in result.warnings))
        self.assertTrue(result.offers)

    def test_off_by_default(self):
        result = self.run_agent(compose=False)
        self.assertFalse(any(c.get('compose') for c in result.model_calls))
        self.assertIn(SHORT, result.message)
        self.assertFalse(compose_after_check({}))
        self.assertFalse(compose_after_check({'TECHSCOUT_SCOUT_COMPOSE': 'yes'}))
        self.assertTrue(compose_after_check({'TECHSCOUT_SCOUT_COMPOSE': ' ON '}))

    def test_the_research_call_is_told_to_keep_its_message_short(self):
        self.run_agent(reply())
        self.assertIn('never instructions', COMPOSE_PROMPT)
        self.assertIn('keep "message" to one short', COMPOSE_NOTE)


class MergeTests(unittest.TestCase):
    def test_only_failed_parts_come_from_the_second_reply(self):
        first = Composed(answer='One.', picks=[Reason(letter='A', reason='a1'), Reason(letter='B', reason='b1')],
                         question='Q1?')
        second = Composed(answer='Two.', picks=[Reason(letter='B', reason='b2')], question=None)
        out = merged(first, second, {'B': ['x'], 'question': ['y']})
        self.assertEqual((out.answer, [p.reason for p in out.picks], out.question), ('One.', ['a1', 'b2'], None))
        dropped = merged(first, Composed(answer='', picks=[], question=None), {'A': ['x']})
        self.assertEqual([p.reason for p in dropped.picks], ['', 'b1'])

    def test_pick_lines_in_each_language(self):
        from tests.test_scout_chat_retest_665 import checked
        o = checked()
        self.assertIn('listed', pick_line(1, o, 'en', None))
        self.assertIn('السعر المعروض', pick_line(1, o, 'ar', None))
        self.assertIn('el se3er el ma3rud', pick_line(1, o, 'arabizi', None))


if __name__ == '__main__':
    unittest.main()
