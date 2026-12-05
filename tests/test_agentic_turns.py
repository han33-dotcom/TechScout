"""The agentic experiment as the page's conversation engine (app/scout/agentic_turns.py), offline.

No model, shop, LebTech server, catalogue or ledger is contacted: the model, the shop pages and the ledger holds are
fakes, and the conversation goes through the real conversation API.
"""
from __future__ import annotations

from decimal import Decimal
import os
import unittest
from unittest import mock

from app.scout import agentic_turns as at
from app.scout import conversation_api as api
from app.scout.server import create_app
from experiments.agentic import agent

from test_agentic_experiment import GOOD, Clock as Steps, FakeTools, call, reply
from test_scout_conversation_api import ApiCase


class Hold:
    """A fake ledger hold that remembers how it ended."""
    log: list = []

    def __init__(self, job, usd, seconds):
        self.job, self.usd, self.end = job, usd, None
        Hold.log.append(self)

    def record(self, metadata):
        self.metadata = metadata

    def dispatch(self):
        pass

    def complete(self, cost, elapsed):
        self.end = ('settled', cost)

    def uncertain(self):
        self.end = ('uncertain', None)


class Web:
    requests = 0


def engine_with(script, cost=Decimal('0.02'), tools=None):
    """AgenticTurns whose model answers from ``script`` through the real Meter and a fake ledger."""
    sent = []

    def deps_factory(meter):
        meter.web = Web()
        meter.web.requests = 3

        def model(body, seconds):
            sent.append(body)
            return meter.paid(agent.MODEL_HOLD_USD, seconds, lambda: script.pop(0), lambda r: cost)
        return agent.Deps(model=model, web=lambda q, s: (dict(text='', sources=[]), Decimal(0)),
                          tools_factory=lambda: tools or FakeTools(), lebtech=None, clock=Steps(),
                          now=lambda: '2026-12-05T09:00:00Z')
    return at.AgenticTurns(shop_access=None, hold=Hold, deps_factory=deps_factory), sent


OPEN = call('open_page', dict(url='https://shop.lb/p/phone-x'), 1)


class EngineSwitchTests(unittest.TestCase):
    def test_scout_unless_agentic_is_named(self):
        self.assertEqual(at.engine({}), 'scout')
        for value in ('scout', '', 'on', 'Agentic-ish'):
            self.assertEqual(at.engine({at.ENGINE_ENV: value}), 'scout', value)
        for value in ('agentic', ' AGENTIC '):
            self.assertEqual(at.engine({at.ENGINE_ENV: value}), 'agentic', value)

    def test_the_page_builds_scouts_turns_by_default_and_the_experiments_when_switched(self):
        from app.scout.conversation_turn import ScoutTurns
        for value, kind in ((None, ScoutTurns), ('scout', ScoutTurns), ('agentic', at.AgenticTurns)):
            env = {k: v for k, v in os.environ.items() if k != at.ENGINE_ENV}
            if value is not None:
                env[at.ENGINE_ENV] = value
            with mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(api.ConversationService, 'start', lambda self: None):
                app = create_app(budget_factory=None, team_budget_factory=None, conversations=True,
                                 allowed_hosts=('testserver',))
            self.assertIsInstance(app.state.conversations.runner, kind, value)


class AgenticConversationTests(ApiCase):
    def setUp(self):
        super().setUp()
        Hold.log = []

    def use(self, engine):
        self.service = self.make_service(engine)
        self.client = self.make_client(self.service)

    def test_a_checked_answer_becomes_numbered_cards_with_its_facts(self):
        alt = dict(GOOD['picks'][0], why='over_budget')
        engine, _ = engine_with([reply(OPEN), reply(call('final_answer', dict(GOOD, alternatives=[alt],
                                                                              question='Any colour?'), 2))])
        self.use(engine)
        cid, key = self.start('Phone X 256GB in Lebanon')
        s = self.wait(cid, key)
        self.assertEqual(s['status'], 'idle')
        m = [x for x in s['messages'] if x['role'] == 'scout'][-1]
        self.assertEqual(m['kind'], 'options')
        self.assertEqual(m['lines'][0], GOOD['message'])
        self.assertIn('Any colour?', m['lines'])
        self.assertTrue(m['lines'][-1].startswith('Your list'), m['lines'])
        cards = [s['offers'][oid] for oid in m['offers']]
        self.assertEqual([c['number'] for c in cards], [1, 2])
        best, other = (c['offer'] for c in cards)
        self.assertEqual((best['tier'], best['engine'], best['shop'], best['price'], best['currency']),
                         ('best', 'agentic', 'Shop LB', '395.00', 'USD'))
        self.assertEqual((best['in_stock'], best['condition'], best['outside_directory']), (True, 'new', False))
        self.assertNotIn('identity', best)              # "Exact match" is never claimed
        self.assertEqual((other['tier'], other['gaps']), ('alternative', ['over your budget']))
        self.assertTrue(all(c['state'] == 'current' and c['read_at'] for c in cards))
        # Spend: the settled cost of both model calls, each held in the ledger first.
        self.assertEqual(s['limits']['spend_left_usd'], '1.46')
        self.assertEqual([h.end for h in Hold.log], [('settled', Decimal('0.02'))] * 2)
        self.assertTrue(all(h.job.startswith(f'agentic:{cid[:12]}:t1:') for h in Hold.log))

    def test_the_next_turn_gets_the_history_and_state_and_earlier_cards_are_marked(self):
        script = [reply(OPEN), reply(call('final_answer', GOOD, 2)),
                  reply(call('open_page', dict(url='https://shop.lb/p/phone-x'), 3)),
                  reply(call('final_answer', dict(GOOD, message='Still the best I checked.'), 4))]
        engine, sent = engine_with(script)
        self.use(engine)
        cid, key = self.start('Phone X 256GB, up to $400')
        self.wait(cid, key)
        self.send(cid, key, 'what about the first one?')
        s = self.wait(cid, key, until=lambda s: s['status'] == 'idle' and s['turn'] == 2)
        later = sent[2]['messages']
        self.assertIn(dict(role='user', content='Phone X 256GB, up to $400'), later)
        self.assertTrue(any(x['role'] == 'assistant' and 'USD 395.00' in (x.get('content') or '') for x in later))
        self.assertIn('"offers_shown"', later[-1]['content'])
        self.assertIn('https://shop.lb/p/phone-x', later[-1]['content'].split('offers_shown', 1)[1])
        states = {oid: e['state'] for oid, e in s['offers'].items()}
        self.assertEqual(states, {'o1': 'earlier', 'o2': 'current'})

    def test_a_turn_that_ends_without_an_answer_fails_with_its_spend(self):
        engine, _ = engine_with([dict(choices=[])])      # a malformed reply
        self.use(engine)
        cid, key = self.start('Phone X')
        s = self.wait(cid, key)
        last = s['messages'][-1]
        self.assertEqual((last['kind'], last.get('retry')), ('notice', True))
        self.assertEqual(s['limits']['spend_left_usd'], '1.48')    # the one call's settled cost, never zero
        self.assertEqual(s['offers'], {})

    def test_the_turn_stays_within_its_allowance(self):
        meter = at.Meter(Hold, 'agentic:x:t1', Decimal('0.50'))
        meter.paid(Decimal('0.40'), 10, lambda: 'r', lambda r: None)       # unknown cost: its whole hold counts
        self.assertEqual((meter.spent(), meter.uncertain, Hold.log[-1].end), (Decimal('0.40'), True,
                                                                              ('uncertain', None)))
        meter.paid(Decimal('0.40'), 10, lambda: 'r', lambda r: Decimal('0.01'))    # holds only what is left
        self.assertEqual((Hold.log[-1].usd, meter.spent()), (Decimal('0.10'), Decimal('0.41')))
        meter.paid(Decimal('0.40'), 10, lambda: 'r', lambda r: Decimal('0.05'))
        with self.assertRaises(agent.StopRun):                              # under 0.05 left: no more calls
            meter.paid(Decimal('0.40'), 10, lambda: 'r', lambda r: Decimal('0.01'))
        self.assertEqual(len(Hold.log), 3)                                  # refused before any hold

    def test_a_click_asks_the_buyer_to_type(self):
        prepared = at.AgenticTurns(shop_access=None).prepare(
            dict(id='0' * 32, brief={}, messages=[], offers={}), dict(n=2, text=None, action=dict(type='like')))
        self.assertEqual(prepared.lane, 'quick')
        out = prepared.run(lambda e: None, lambda: False)
        self.assertEqual((out['spend_usd'], out['searched'], out['messages'][0]['kind']), ('0', False, 'notice'))


class CostTests(unittest.TestCase):
    def test_costs_are_read_only_when_reported(self):
        usage = dict(prompt_tokens=10, completion_tokens=5, total_tokens=15, cost=Decimal('0.003'), is_byok=False)
        good = dict(model=agent.MODEL, usage=usage)
        self.assertEqual(at.model_cost(good), Decimal('0.003'))
        self.assertIsNone(at.model_cost(dict(good, usage=dict(usage, is_byok=None))))
        with self.assertRaises(ValueError):
            at.model_cost(dict(good, model='another/model'))
        self.assertIsNone(at.web_cost(good))                                 # search count not stated: kept held
        counted = dict(good, usage=dict(usage, server_tool_use_details=dict(web_search_requests=1)))
        self.assertEqual(at.web_cost(counted), Decimal('0.003'))


if __name__ == '__main__':
    unittest.main()
