"""Offer cards sent to the page as soon as code has checked them (#624, design revision row 10). Offline: a scripted reader
and model, the synthetic shops of tests/test_scout.py, no paid model and no real shop."""
import json
import unittest
from unittest import mock

from app.scout import agent as agent_module
from app.scout.agent import RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.conversation import Brief
from app.scout.conversation_api import _check_event
from app.scout.conversation_cards import CardStream
from app.scout.conversation_turn import ScoutTurns
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real catalogue cache (#326)
from tests.test_scout import ALPHA, BETA, GAMMA, ScriptedProvider, claim, step, web
from tests.test_scout_conversation_reader import Scripted, answer, ch
from tests.test_scout_conversation_turn import NOW, FakeRunner, conversation, offer

SONY = 'Sony WH-CH520 black'
EXACT = answer('need', [ch('exact_model', 'set', SONY, value_text='Sony WH-CH520')])
SEARCH = step('search', [dict(tool='search', query='sony wh-ch520', shop_ids=['alpha'])])
OPEN = step('open', [dict(tool='open', url='https://alpha.example/products/sony-ch520')])


def final(status='offers', kind='exact', offers=None, message='Alpha Shop has the black pair at USD 42.', question=None):
    return dict(status=status, request_kind=kind, message=message,
                offers=[claim('P1')] if offers is None else offers, question=question, budget_max_usd=None)


def scout(*model_steps):
    w = web()
    return ScoutAgent(ScriptedProvider(list(model_steps)), web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]),
                      config=RunConfig(max_turns=5))


def first_turn(runner, events):
    t = ScoutTurns(reader_provider=Scripted(EXACT), runner_factory=lambda: runner, clock=lambda: NOW)
    p = t.prepare(conversation(), dict(n=1, text=SONY, action=None))
    return p.run(events.append, lambda: False)


def kinds(events):
    return [(e['type'], e.get('id') or e.get('kind') or e.get('reason')) for e in events]


class EventOrderTests(unittest.TestCase):
    def test_a_card_is_sent_after_the_check_and_before_the_message_is_checked(self):
        events = []
        original = agent_module.unsupported_claims

        def claims_check(*args, **kwargs):
            events.append(dict(type='marker', kind='message_checked'))
            return original(*args, **kwargs)
        with mock.patch.object(agent_module, 'unsupported_claims', claims_check):
            out = first_turn(scout(SEARCH, OPEN, step('done', final_=final())), events)
        order = kinds(events)
        self.assertEqual(order[0], ('progress', 'searching'))
        self.assertLess(order.index(('offer', 'o1')), order.index(('marker', 'message_checked')))
        self.assertEqual(order.count(('offer', 'o1')), 1)   # sent once: the saved card is the same
        sent = next(e for e in events if e['type'] == 'offer')
        self.assertEqual(sent['entry'], out['offers']['o1'])
        self.assertEqual((sent['entry']['state'], sent['entry']['read_at']), ('current', '2026-12-02T18:00:00Z'))
        self.assertEqual(sent['entry']['offer']['price'], '42.00')
        self.assertEqual(out['messages'][0]['offers'], ['o1'])
        for e in events:
            if e['type'] != 'marker':
                self.assertIsNotNone(_check_event(e))   # the API keeps every event

    def test_the_first_search_request_and_prompt_are_unchanged_by_the_cards(self):
        provider = ScriptedProvider([SEARCH, OPEN, step('done', final_=final())])
        prompts = []
        original = provider.generate

        def generate(instructions, data, output, *, budget, cancelled=None):
            prompts.append(instructions)
            return original(instructions, data, output, budget=budget, cancelled=cancelled)
        provider.generate = generate
        w = web()
        runner = ScoutAgent(provider, web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=5))
        first_turn(runner, [])
        self.assertTrue(prompts and all(p == runner.prompt for p in prompts))
        self.assertNotIn('conversation', provider.seen[0]['request'])


class DroppedCardTests(unittest.TestCase):
    def test_a_card_outside_the_categories_is_dropped_by_an_event(self):
        def outside(offers, gate):
            for o in offers:
                o.tier, o.downgrades = 'rejected', o.downgrades + ['outside TechScout categories (a console)']
            return [o.title for o in offers]
        events = []
        with mock.patch.object(agent_module.scope_gate, 'reject_outside', outside):
            out = first_turn(scout(SEARCH, OPEN, step('done', final_=final())), events)
        self.assertEqual([k for k in kinds(events) if k[0] != 'progress'], [('offer', 'o1'), ('drop', 'o1')])
        self.assertEqual(events[-1], dict(type='drop', id='o1', reason='outside_scope'))
        self.assertEqual(out['messages'][0]['offers'], [])
        self.assertNotEqual((out['offers'].get('o1') or {}).get('state'), 'current')
        self.assertIsNotNone(_check_event(events[-1]))

    def test_a_card_is_dropped_when_the_run_asks_instead(self):
        events = []
        ask = final(status='clarify', kind='needs', question='Which colour?')
        out = first_turn(scout(SEARCH, OPEN, step('done', final_=ask)), events)
        self.assertEqual(events[-1], dict(type='drop', id='o1', reason='asking'))
        self.assertEqual(out['messages'][0]['kind'], 'question')
        self.assertEqual(out['messages'][0]['offers'], [])

    def test_a_card_the_buyer_rejected_is_never_sent(self):
        b = Brief(subject='headphones', language='en')
        b.rejected = [{'words': 'Sony', 'scope': 'brand'}]
        events = []
        stream = CardStream({}, b, events.append, lambda: NOW)
        stream.checked([offer(1, 'Sony WH-CH520', '42.00'), offer(2, 'JBL Tune 520BT', '39.00')])
        self.assertEqual(kinds(events), [('offer', 'o2')])

    def test_a_pick_moved_to_another_option_is_sent_again_never_left_stale(self):
        events = []
        b = Brief(subject='headphones', language='en')
        stream = CardStream({}, b, events.append, lambda: NOW)
        stream.checked([offer(1, 'Sony WH-CH720N', '110.00')])
        entry = json.loads(json.dumps(events[0]['entry']))
        entry['offer']['tier'] = 'alternative'
        stream.finish({'o1': entry}, ['o1'], dict(offers=[entry['offer']]))
        self.assertEqual(kinds(events), [('offer', 'o1'), ('offer', 'o1')])
        self.assertEqual(events[-1]['entry']['offer']['tier'], 'alternative')

    def test_drop_reasons_come_from_the_runs_own_result(self):
        b = Brief(subject='headphones', language='en')
        for downgrade, tier, want in (('over the stated maximum (USD 100)', 'rejected', 'over_max'),
                                      ('', 'unavailable', 'out_of_stock'), ('identity: different', 'rejected',
                                                                            'failed_check')):
            events = []
            stream = CardStream({}, b, events.append, lambda: NOW)
            stream.checked([offer(1, 'Sony WH-CH720N', '110.00')])
            later = dict(offer(1, 'Sony WH-CH720N', '110.00'), tier=tier, downgrades=[downgrade])
            stream.finish({}, [], dict(status='offers', offers=[later]))
            self.assertEqual(events[-1], dict(type='drop', id='o1', reason=want))

    def test_the_api_refuses_a_drop_with_an_unknown_reason_or_id(self):
        self.assertIsNone(_check_event(dict(type='drop', id='o1', reason='because')))
        self.assertIsNone(_check_event(dict(type='drop', id='x1', reason='asking')))
        self.assertEqual(_check_event(dict(type='drop', id='o3', reason='asking', extra='x')),
                         dict(type='drop', id='o3', reason='asking'))


class TimeoutTests(unittest.TestCase):
    def test_a_run_that_times_out_shows_only_the_cards_its_fallback_checked(self):
        # The model reads the product, then every call times out: the run's honest fallback lists what it read,
        # checked by code; those cards are sent before the turn ends, and match the saved cards.
        events = []
        out = first_turn(scout(SEARCH, OPEN), events)
        sent = {e['id']: e['entry'] for e in events if e['type'] == 'offer'}
        self.assertTrue(sent)
        self.assertEqual(sent, {oid: out['offers'][oid] for oid in out['messages'][0]['offers']})
        self.assertTrue(out['run']['fallback'])
        self.assertNotIn('drop', [e['type'] for e in events])

    def test_a_search_that_fails_after_its_cards_were_sent_drops_them(self):
        class Fails(FakeRunner):
            def run(self, request):
                self.on_event(dict(kind='checked', offers=[offer(1, 'Sony WH-CH520', '42.00')]))
                raise TimeoutError('the search ran out of time')
        events = []
        out = first_turn(Fails(), events)
        self.assertEqual([k for k in kinds(events) if k[0] != 'progress'], [('offer', 'o1'), ('drop', 'o1')])
        self.assertEqual(events[-1]['reason'], 'not_in_answer')
        self.assertEqual((out['offers'], out['messages'][0]['kind']), ({}, 'notice'))


if __name__ == '__main__':
    unittest.main()
