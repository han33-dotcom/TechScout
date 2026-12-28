"""The runner of the mixed development conversations (#585, eval/run_mixed_conversations.py), offline: the process-wide
money cap, the copy of a conversation after its first search, and the marking of a turn's parts. A scripted reader, a
fake search runner and the synthetic shop of the turn tests; no paid model, no real shop."""
from datetime import datetime, timezone
from decimal import Decimal
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from app.scout.conversation_store import DIR_ENV
from eval.run_mixed_conversations import CapBudget, Spend, fork, install_cap, mark_part, run_turns
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real catalogue cache (#326)
from tests.test_scout_conversation_reader import Scripted, answer, ch
from tests.test_scout_conversation_turn import FakeRunner, Result, default_shelf, offer

T0 = datetime(2026, 12, 2, 17, 30, tzinfo=timezone.utc)


class Ledger:
    """A budget that grants every reservation and records what was committed."""

    def __init__(self):
        self.committed = []

    def reserve_spend(self, amount):
        ledger = self

        class R:
            def commit(self, actual):
                ledger.committed.append(actual)

            def release(self):
                ledger.committed.append('released')
        return R()


class CapTests(unittest.TestCase):
    def test_a_call_that_would_pass_the_cap_is_refused_before_it_is_sent(self):
        spend = Spend(Decimal('1.00'))
        inner = Ledger()
        b = CapBudget(inner, spend)
        r = b.reserve_spend('0.60')
        self.assertIsNotNone(r)
        self.assertIsNone(b.reserve_spend('0.50'))          # 0.60 held + 0.50 > 1.00
        self.assertEqual(spend.refused, 1)
        r.commit('0.10')                                    # settled: only what it cost stays counted
        self.assertEqual(spend.total(), Decimal('0.10'))
        r2 = b.reserve_spend('0.50')
        r2.commit(None)                                     # unknown cost: counted at its worst case
        self.assertEqual(spend.total(), Decimal('0.60'))
        b.reserve_spend('0.20').release()                   # never sent: nothing
        self.assertEqual(spend.total(), Decimal('0.60'))
        self.assertEqual(inner.committed, ['0.10', None, 'released'])

    def test_install_wraps_the_reader_and_every_runner(self):
        class Turns:
            reader_budget = staticmethod(lambda run_id: Ledger())

            class Runner:
                budget_factory = staticmethod(lambda run_id: (Ledger(), 'job'))
            runner_factory = Runner
        t, spend = Turns(), Spend(Decimal('1'))
        install_cap(t, spend)
        self.assertIsInstance(t.reader_budget('r'), CapBudget)
        budget, job = t.runner_factory().budget_factory('x')
        self.assertEqual((type(budget), job), (CapBudget, 'job'))


def app_with(reader_steps, tmp):
    from app.scout.server import create_app
    shelf = default_shelf()

    def access():   # the synthetic shop, read at the real time: the runner compares reads with the turn's start
        import httpx2
        from app.scout.catalog import ShopSearch
        from app.scout.web import SafeWeb
        from tests.test_scout_conversation_turn import SHOP
        web = SafeWeb(transport=httpx2.MockTransport(shelf.handler), resolver=lambda h, p: ['93.184.216.34'],
                      sleep=lambda s: None, min_interval_s=0, wall_clock=lambda: datetime.now(timezone.utc))
        return web, ShopSearch(web, [SHOP])
    runner = FakeRunner(Result(offers=[offer(1, 'Sony WH-CH720N', '110.00'), offer(2, 'JBL Tune 770NC', '95.00'),
                                       offer(3, 'Samsung Galaxy Buds3', '120.00')]))
    with mock.patch.dict(os.environ, {'TECHSCOUT_ENGINE': 'scout', DIR_ENV: str(Path(tmp) / 'c')}):
        app = create_app(budget_factory=None, team_budget_factory=None, agent_factory=lambda: runner,
                         web_factory=access, runs_dir=Path(tmp) / 'runs', allowed_hosts=('testserver',),
                         conversations=True, conversation_reader=Scripted(*reader_steps))
    return app, runner


SPEC = dict(id='MX', language='en', category='headphones', turns=[
    dict(text='headphones under $130', kind='first', check=dict(scout='searches', max_usd='130', condition='new_only')),
    dict(text='Which one is cheaper?', kind='simple',
         check=dict(scout='names the cheaper card', max_usd='130', condition='new_only',
                    parts=[dict(kind='about', positions=[], says='cheaper')])),
])


class ForkTests(unittest.TestCase):
    def test_the_first_search_runs_once_and_each_mode_answers_the_same_cards(self):
        from fastapi.testclient import TestClient
        from eval.run_dev_conversations import Recorder
        reader = [answer('need', [ch('subject', 'set', 'headphones', value_text='headphones'),
                                  ch('max_usd', 'set', 'under $130', value_text='130')]),
                  answer('ask_offers'), answer('ask_offers')]
        with TemporaryDirectory() as tmp:
            app, runner = app_with(reader, tmp)
            service = app.state.conversations
            turns = service.runner
            recorder = Recorder(turns)
            service.runner = recorder
            client = TestClient(app)
            try:
                logs = []
                base = run_turns(client, service, recorder, dict(SPEC, turns=SPEC['turns'][:1]), 'base', start=1,
                                 log=logs.append)
                self.assertEqual(len(runner.requests), 1)
                self.assertEqual([s['id'] for s in base['turns'][0]['shown']], ['o1', 'o2', 'o3'])
                out = {}
                for mode in ('table', 'hybrid'):
                    turns.mode = mode
                    cid, key = fork(service, base['conversation'])
                    self.assertNotEqual(cid, base['conversation'])
                    out[mode] = run_turns(client, service, recorder, SPEC, mode, start=2, cid=cid, key=key,
                                          lists=base['lists'], log=logs.append)
                self.assertEqual(len(runner.requests), 1)   # neither copy searched again
                for mode, r in out.items():
                    t = r['turns'][0]
                    self.assertEqual((t['turn'], t['plan'], t['list_before']), (2, 'answer', ['o1', 'o2', 'o3']), mode)
                    self.assertEqual(t['parts_mark'], 'ok', t['parts'])
                    self.assertEqual(t['mark']['rules'], dict(lost_limits='ok', rejected_shown='ok',
                                                              unread_facts='ok'))
                self.assertEqual(out['table']['turns'][0]['scout'][0]['text'].split('\n')[1:],
                                 out['hybrid']['turns'][0]['scout'][0]['text'].split('\n')[1:])
            finally:
                service.close(5)


def state(offers, messages):
    return dict(offers=offers, messages=messages)


def card(n, price, *, read_at='2026-12-02T18:00:00Z', st='current', title=None):
    return dict(number=n, state=st, read_at=read_at, offer=dict(title=title or f'Card {n}', price=price,
                                                                  currency='USD', url=f'https://s.example/p{n}'))


class PartTests(unittest.TestCase):
    LISTS = {2: ['o1', 'o2', 'o3']}

    def test_list_parts(self):
        brief = dict(max_usd='80', condition='new_only', rejected=[dict(offer='o2', scope='listing')],
                     requirements=[dict(text='256GB storage', hard=True)], preferences=['lighter'])
        s = state({}, [])
        m = lambda p: mark_part(p, 2, s, s, brief, self.LISTS, T0, False)['mark']  # noqa: E731
        self.assertEqual(m(dict(kind='list', field='max_usd', equals='80')), 'ok')
        self.assertEqual(m(dict(kind='list', field='max_usd', equals='70')), 'fail')
        self.assertEqual(m(dict(kind='list', field='rejected', position=2)), 'ok')
        self.assertEqual(m(dict(kind='list', field='rejected', position=1)), 'fail')
        self.assertEqual(m(dict(kind='list', field='requirements', has='256')), 'ok')
        self.assertEqual(m(dict(kind='list', field='requirements', has='light')), 'review')   # only a wish
        self.assertEqual(m(dict(kind='list', field='requirements', has='144')), 'fail')

    def test_about_needs_a_read_in_this_turn(self):
        offers = {'o1': card(1, '100'), 'o2': card(2, '90', read_at='2026-12-02T17:00:00Z')}
        s = state(offers, [dict(turn=2, role='scout', kind='answer', text='1. Card 1: USD 100\n2. Card 2. Cheaper: 2.',
                                offers=['o1'])])
        part = dict(kind='about', positions=[1, 2], says='cheaper')
        out = mark_part(part, 2, s, s, {}, self.LISTS, T0, False)
        self.assertEqual(out['mark'], 'fail')   # o2 was not re-read in this turn
        offers['o2']['read_at'] = '2026-12-02T18:00:00Z'
        self.assertEqual(mark_part(part, 2, s, s, {}, self.LISTS, T0, False)['mark'], 'ok')
        self.assertEqual(mark_part(dict(part, judge=True), 2, s, s, {}, self.LISTS, T0, False)['mark'], 'review')

    def test_options(self):
        before = state({'o1': card(1, '100'), 'o2': card(2, '90')}, [])
        after = state({'o1': card(1, '100'), 'o2': card(2, '90'), 'o4': card(4, '70', title='Phone 256GB')},
                      [dict(turn=2, role='scout', kind='options', text='Here.', offers=['o2', 'o4'])])
        m = lambda p, s=after, searched=True: mark_part(p, 2, before, s, {}, self.LISTS, T0, searched)['mark']  # noqa
        self.assertEqual(m(dict(kind='options', not_positions=[2], title_has='256')), 'ok')
        self.assertEqual(m(dict(kind='options', not_positions=[2], cheaper_than=2)), 'ok')
        self.assertEqual(m(dict(kind='options', not_positions=[2], title_has='144hz')), 'review')
        none = state(before['offers'], [dict(turn=2, role='scout', kind='answer', text='Nothing found.', offers=[])])
        self.assertEqual(m(dict(kind='options', not_positions=[2]), none), 'review')
        self.assertEqual(m(dict(kind='options', not_positions=[2]), none, False), 'fail')


if __name__ == '__main__':
    unittest.main()
