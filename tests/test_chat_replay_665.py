"""The conversation replay tool (#665), offline: a fake turn runner behind the real conversation API, a fake ledger
connection; no paid model, no real shop, no database."""
from decimal import Decimal
import json
import unittest

from app.scout.conversation import Brief
from eval import chat_replay_665 as replay
from tests.test_scout_conversation_api import ApiCase, Step


class Connection:
    def __init__(self, counts):
        self.counts = list(counts)

    def execute(self, sql):
        assert 'pg_stat_activity' in sql and 'FOR ' not in sql   # a plain read, no lock
        value = self.counts.pop(0)
        if isinstance(value, Exception):
            raise value
        return type('Rows', (), dict(fetchone=lambda self: (value,)))()


class PartsTests(unittest.TestCase):
    def test_a_spec_turn_is_text_a_click_or_the_quick_reply_with_that_text(self):
        yes = dict(type='answer', question='q1', value='yes')
        state = dict(messages=[dict(role='scout', quick_replies=[dict(text='No', action=dict(value='no'))]),
                               dict(role='buyer', text='used is fine'),
                               dict(role='scout', quick_replies=[dict(text='Yes', action=yes)])])
        self.assertEqual(replay.turn_body(dict(text='a phone'), {}), dict(text='a phone'))
        self.assertEqual(replay.turn_body(dict(click='show_options'), {}), dict(action=dict(type='show_options')))
        self.assertEqual(replay.turn_body(dict(quick='yes'), state), dict(action=yes))
        self.assertEqual(replay.turn_body(dict(quick='No'), state), dict(text='No'))   # only the newest question
        self.assertEqual(replay.turn_body(dict(quick='Yes'), {}), dict(text='Yes'))

    def test_the_spec_in_the_repository_is_readable(self):
        spec = json.loads(replay.SPEC.read_text(encoding='utf-8'))
        self.assertEqual([c['id'] for c in spec['conversations']], ['rima', 'abukarim', 'jad', 'maya', 'nour'])
        for c in spec['conversations']:
            self.assertTrue(all(set(t) & {'text', 'click', 'quick'} for t in c['turns']))

    def test_ledger_connections_are_counted_and_a_dropped_connection_is_reopened_once(self):
        made = [Connection([3, RuntimeError('closed')]), Connection([5])]
        counter = replay.LedgerConnections(connect=lambda: made.pop(0))
        self.assertEqual((counter.count(), counter.count()), (3, 5))
        self.assertIsNone(replay.LedgerConnections(connect=lambda: Connection([RuntimeError('down')])).count())

        def refuse():
            raise RuntimeError('no ledger')
        self.assertIsNone(replay.LedgerConnections(connect=refuse).count())

    def test_what_a_conversation_counted(self):
        self.assertEqual(replay.spent(dict(counters=dict(spend_settled_usd='0.09', spend_uncertain_usd='0.3'))),
                         Decimal('0.39'))
        self.assertEqual(replay.spent(dict(counters=None)), Decimal('0'))

    def test_peak_memory_is_a_number_or_nothing(self):
        peak = replay.peak_memory_mb()
        self.assertTrue(peak is None or peak > 0)

    def test_the_options_are_readable(self):
        args = replay.parser().parse_args(['--inference', 'x.json', '--out', 'out'])
        self.assertEqual((args.messages, args.cap, args.spec), ('append', Decimal('4.00'), replay.SPEC))


class ReplayTests(ApiCase):
    def test_a_conversation_is_driven_and_each_turn_is_recorded(self):
        brief = Brief(subject='earbuds').to_dict()
        self.runner.add(Step(brief=brief, text='What is the most you want to spend?'))
        self.runner.add(Step('search', brief=brief, text='Here is what I found.'))
        self.runner.add(Step(brief=brief, text='The first one.'))
        recorder = replay.Recorder(self.service.runner)
        self.service.runner = recorder
        spec = dict(id='rima', turns=[dict(text='cheap earbuds for the gym'), dict(click='show_options'),
                                      dict(text='which one is lighter?')])
        lines = []
        counter = replay.LedgerConnections(connect=lambda: Connection([1, 1, 1]))
        result = replay.run_conversation(self.client, self.service, recorder, spec, counter, log=lines.append)
        self.assertEqual([t['turn'] for t in result['turns']], [1, 2, 3])
        self.assertEqual([t['sent'] for t in result['turns']],
                         [dict(text='cheap earbuds for the gym'), dict(action=dict(type='show_options')),
                          dict(text='which one is lighter?')])
        self.assertEqual([t['scout'][0]['text'] for t in result['turns']],
                         ['What is the most you want to spend?', 'Here is what I found.', 'The first one.'])
        self.assertEqual([t['ledger_connections'] for t in result['turns']], [1, 1, 1])
        self.assertEqual(result['counters']['searches'], 1)
        self.assertEqual(replay.spent(result), Decimal('0.03'))   # three fake turns of USD 0.01
        self.assertEqual(len(lines), 3)
        json.dumps(result)   # the record can be written as it is


if __name__ == '__main__':
    unittest.main()
