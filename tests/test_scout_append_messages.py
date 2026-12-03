"""Appended messages in the scout loop (#412), behind ``RunConfig.append_messages`` (``TECHSCOUT_SCOUT_MESSAGES``).

Off by default: the request is the one user message it always was. On: the first call's message stays exactly as
sent and every later call adds one message, so a call's whole request is the start of the next one, which is what
the route's prompt cache needs. Read in order, the messages hold what the single message holds.

The model is scripted and the shops are synthetic. The last class uses the real OpenRouter adapter over a fake wire,
booking in a fixture ledger. No network, retailer, live ledger or paid model is used, so these tests show what is
sent, not what the provider caches or what a real model answers.
"""
from __future__ import annotations

from collections import Counter
import json
import os
from types import SimpleNamespace
import unittest
from unittest import mock

from app.openrouter import OpenRouterProvider
from app.scout.agent import (MESSAGES_ENV, PART_BYTES, RECOVERY_NOTE, RunConfig, ScoutAgent, _shrink,
                             append_messages, message_parts)
from app.scout.catalog import ShopSearch

from tests.test_failure_matrix import (LedgerCase, Recorder, Scripted, Wire, agent, final_alpha, make_web,
                                       open_alpha, router_config, search_alpha, step, tiers)
from tests.test_scout import ALPHA
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real var/scout-catalog
from tests.test_scout_call_timeouts import FakeClock, SlowModel, answer, fast

REQ = dict(text='New black Sony WH-CH520 headphones', mode='delivery', destination='Batroun')
SINGLE_KEYS = ['directory', 'limits', 'request', 'turns', 'now']


def merged(parts: list[dict]) -> dict:
    """The messages read in order, as the one-message form: the first message's keys, every turn, the newest now."""
    return dict(parts[0], turns=[t for p in parts for t in p['turns']], now=parts[-1]['now'])


def text(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def untimed(value):
    """The same content without measured durations: a search result's "seconds" is real time, so it differs
    between two runs of the same script. Key order is kept."""
    if isinstance(value, dict):
        return {k: untimed(v) for k, v in value.items() if k != 'seconds'}
    if isinstance(value, list):
        return [untimed(v) for v in value]
    return value


class PartsModel(Scripted):
    """A scripted model whose generate() takes ``parts``, as the OpenRouter adapter does, and records them."""

    def __init__(self, steps):
        super().__init__(steps)
        self.parts = []

    def generate(self, instructions, data, output, *, budget, cancelled=None, parts=None):
        self.parts.append(None if parts is None else json.loads(json.dumps(parts)))
        return super().generate(instructions, data, output, budget=budget, cancelled=cancelled)


def run(steps, model=PartsModel, **config):
    m = model(steps)
    result = agent(m, [ALPHA], **config).run(dict(REQ))
    return m, result


class SwitchTests(unittest.TestCase):
    def test_one_message_is_the_default(self):
        self.assertFalse(RunConfig().append_messages)
        m, result = run([search_alpha, open_alpha, final_alpha])
        self.assertEqual(m.parts, [None, None, None])
        self.assertEqual([list(d) for d in m.seen], [SINGLE_KEYS] * 3)
        self.assertTrue(all('messages' not in c for c in result.model_calls))   # the run record is unchanged too

    def test_only_the_exact_word_switches_it_on(self):
        for value in ('append', ' Append ', 'APPEND'):
            self.assertTrue(append_messages({MESSAGES_ENV: value}), value)
        for environ in ({}, {MESSAGES_ENV: ''}, {MESSAGES_ENV: 'on'}, {MESSAGES_ENV: 'single'},
                        {MESSAGES_ENV: '1'}, {MESSAGES_ENV: 'appended'}, {MESSAGES_ENV: None}):
            self.assertFalse(append_messages(environ), environ)

    def test_the_demo_server_and_the_run_script_read_the_switch(self):
        from app.scout.server import build_runner
        from eval.run_scout import build, run_order
        self.enterContext(mock.patch('app.scout.catalog.shop_dir.load', return_value=[]))
        providers = dict(loop=SimpleNamespace(settings=SimpleNamespace(max_input_tokens=96_000)))
        with mock.patch.dict(os.environ, {MESSAGES_ENV: 'append'}):
            self.assertTrue(build_runner('A', providers, budget_factory=None).config.append_messages)
        with mock.patch.dict(os.environ):
            os.environ.pop(MESSAGES_ENV, None)
            self.assertFalse(build_runner('A', providers, budget_factory=None).config.append_messages)
        self.assertFalse(build('A', providers, 'listed').config.append_messages)
        self.assertTrue(build('A', providers, 'listed', messages='append').config.append_messages)
        # Both ways per request, the first one alternating; other arms always send one message.
        self.assertEqual(run_order(['A'], ['single'], 3), [('A', 'single')])
        self.assertEqual(run_order(['A'], ['single', 'append'], 0), [('A', 'single'), ('A', 'append')])
        self.assertEqual(run_order(['A'], ['single', 'append'], 1), [('A', 'append'), ('A', 'single')])
        self.assertEqual(run_order(['A', 'C'], ['append'], 1), [('C', 'single'), ('A', 'append')])

    def test_a_run_record_names_appended_messages_and_is_unchanged_without_them(self):
        """Both layouts share the prompt version (the words are the same), so the record itself says which one a
        run used: a run made with a leftover shell variable can be told apart."""
        from eval.run_scout import report_record
        _, single = run([search_alpha, open_alpha, final_alpha])
        _, appended = run([search_alpha, open_alpha, final_alpha], append_messages=True)
        self.assertNotIn('messages', single.public())
        self.assertNotIn('messages', report_record(single, 'A', 'listed', 'catalogue'))
        self.assertEqual(appended.public()['messages'], 'append')
        self.assertEqual(report_record(appended, 'A', 'listed', 'catalogue')['messages'], 'append')
        self.assertEqual(list(appended.public())[:-1], list(single.public()))   # nothing else is added or moved

    def test_a_provider_that_cannot_send_parts_keeps_one_message(self):
        m, result = run([search_alpha, open_alpha, final_alpha], model=Scripted, append_messages=True)
        self.assertFalse(result.fallback)
        self.assertEqual([list(d) for d in m.seen], [SINGLE_KEYS] * 3)
        self.assertTrue(all('messages' not in c for c in result.model_calls))
        self.assertNotIn('messages', result.public())                           # it was not sent that way


class AppendedMessages(unittest.TestCase):
    def test_each_call_adds_one_message_and_changes_none(self):
        m, result = run([search_alpha, open_alpha, final_alpha], append_messages=True)
        self.assertFalse(result.fallback)
        self.assertEqual([len(p) for p in m.parts], [1, 2, 3])
        self.assertEqual([c['messages'] for c in result.model_calls], [1, 2, 3])
        # The first call is the one message it always was, to the byte.
        self.assertEqual(text(m.parts[0]), text([m.seen[0]]))
        for before, after in zip(m.parts, m.parts[1:]):
            self.assertEqual(text(after[:-1]), text(before))          # everything already sent is sent again unchanged
            self.assertEqual(list(after[-1]), ['turns', 'now'])       # the new message: one turn and this call's now
            self.assertEqual(len(after[-1]['turns']), 1)
        # Read in order, the messages hold exactly what the single message holds, in the same key order.
        for parts, single in zip(m.parts, m.seen):
            self.assertEqual(text(merged(parts)), text(single))
        # Earlier "now" blocks stay as sent; the newest is last.
        self.assertEqual([p['now']['turn'] for p in m.parts[-1]], [1, 2, 3])

    def test_the_result_is_the_same_either_way(self):
        """The scripted model answers the same in both runs, so this shows only that nothing after the model call
        depends on how the messages were sent. Whether a real model answers as well is for live runs to show."""
        _, single = run([search_alpha, open_alpha, final_alpha])
        _, appended = run([search_alpha, open_alpha, final_alpha], append_messages=True)
        self.assertEqual((appended.status, appended.message, tiers(appended), len(appended.model_calls)),
                         (single.status, single.message, tiers(single), len(single.model_calls)))
        self.assertTrue(tiers(appended))

    def test_a_failed_call_leaves_no_message_behind(self):
        """The retry sends the same messages as the failed call, with a fresh "now" in the last one. The messages
        before it are untouched, and the failed call's message is not kept."""
        m, result = run([search_alpha, 'transport_error', open_alpha, final_alpha], append_messages=True)
        self.assertFalse(result.fallback)
        self.assertEqual([c['status'] for c in result.model_calls],
                         ['completed', 'transport_error', 'completed', 'completed'])
        self.assertEqual([len(p) for p in m.parts], [1, 2, 2, 3])
        failed, retry, last = m.parts[1], m.parts[2], m.parts[3]
        self.assertEqual(text(retry[:-1]), text(m.parts[0]))
        self.assertEqual(text(retry[-1]['turns']), text(failed[-1]['turns']))
        self.assertEqual(text(last[:-1]), text(retry))

    def test_a_call_that_added_no_turn_is_followed_by_a_message_with_only_a_new_now(self):
        """The last research call had to finish and did not. The answer call that follows adds a message with no
        turn, so the earlier messages are still sent unchanged."""
        m, result = run([search_alpha, step('still thinking'), final_alpha], append_messages=True, max_turns=2)
        self.assertEqual([c['must_finish'] for c in result.model_calls], [False, True, True])
        self.assertEqual([len(p) for p in m.parts], [1, 2, 3])
        self.assertEqual(text(m.parts[2][:-1]), text(m.parts[1]))
        self.assertEqual(m.parts[2][-1]['turns'], [])
        self.assertTrue(m.parts[2][-1]['now']['must_finish_now'])
        self.assertEqual(text(merged(m.parts[2])), text(m.seen[2]))

    def test_a_shortened_turn_is_sent_shortened_and_can_change_up_to_three_times(self):
        """``_shrink`` rewrites old turns when the payload is too large, oldest first, in three steps (long text and
        lists cut twice, then only the IDs kept). The messages are rebuilt from the same data, so each step changes
        that turn's message, and a call after it can reuse the cache only up to the message before. The first
        message holds no turn and never changes; the same limit again changes nothing."""
        long = [f'{n} ' + 'x' * 1000 for n in range(20)]
        data = dict(directory=[dict(id='alpha')], limits=dict(max_turns=7), request=dict(text='t'), turns=[
            dict(turn=n, notes='n', results=[dict(call=dict(tool='read', url=f'https://alpha.example/{n}'),
                                                  result=dict(obs=f'T{n}', snippets=list(long)))]) for n in (1, 2)])
        nows = [dict(turn=n) for n in (1, 2, 3)]

        def sent():
            return [text(p) for p in message_parts(data, nows[:-1], nows[-1])]   # as text: parts share data's turns
        versions = [sent()]
        for limit in (30_000, 8_000, 1):
            _shrink(data, limit)
            versions.append(sent())
            _shrink(data, limit)
            self.assertEqual(sent(), versions[-1], limit)
        self.assertEqual(len({v[0] for v in versions}), 1)        # the first message: the same every time
        self.assertEqual(len({v[1] for v in versions}), 4)        # the oldest turn's message: changed at every step
        self.assertEqual(versions[1][2], versions[0][2])          # the newer turn was not touched by the first step
        self.assertTrue(json.loads(versions[-1][1])['turns'][0]['trimmed'])

    def test_room_is_kept_for_the_extra_messages(self):
        """Each extra message repeats the "turns" and "now" keys, carries its own "now" block and has its own
        framing in the request. PART_BYTES per extra message covers that, measured on the request the real adapter
        builds, and the loop takes it off the size it lets the turns grow to."""
        from app.scout import agent as agent_module
        from app.scout.agent import Step
        m, _ = run([search_alpha, open_alpha, final_alpha], append_messages=True)
        provider = OpenRouterProvider(router_config(), client=Wire([]))
        route = provider.settings.routes[0]

        def wire_bytes(single, parts=None):
            return len(json.dumps(provider._payload(route, 'prompt', single, Step, None, parts),
                                  ensure_ascii=False).encode('utf-8'))
        for parts, single in zip(m.parts, m.seen):
            self.assertLessEqual(wire_bytes(single, parts) - wire_bytes(single), PART_BYTES * (len(parts) - 1))
        for config, expected in ((dict(append_messages=True), [50_000 - PART_BYTES, 50_000 - 2 * PART_BYTES]),
                                 (dict(), [50_000, 50_000])):
            with mock.patch.object(agent_module, '_shrink', wraps=agent_module._shrink) as shrink:
                a = agent(PartsModel([search_alpha, open_alpha, final_alpha]), [ALPHA], **config)
                a.data_bytes = 50_000
                a.run(dict(REQ))
            self.assertEqual([c.args[1] for c in shrink.call_args_list], expected, config)

    def test_an_oversized_request_is_shortened_and_sent_again_as_messages(self):
        """The adapter refuses a request that is too large before sending it. The loop shortens the turns and tries
        once more: still as messages, with the refused call's message rebuilt, and the smaller size it shortens to
        also leaves room for the extra messages."""
        from app.scout import agent as agent_module
        with mock.patch.object(agent_module, '_shrink', wraps=agent_module._shrink) as shrink:
            m = PartsModel([search_alpha, 'input_too_large', open_alpha, final_alpha])
            a = agent(m, [ALPHA], append_messages=True)
            a.data_bytes = 50_000
            result = a.run(dict(REQ))
        self.assertFalse(result.fallback)
        self.assertEqual([c['status'] for c in result.model_calls],
                         ['completed', 'input_too_large', 'completed', 'completed'])
        self.assertEqual([len(p) for p in m.parts], [1, 2, 2, 3])
        self.assertEqual([c.args[1] for c in shrink.call_args_list],
                         [50_000 - PART_BYTES, 35_000 - PART_BYTES, 50_000 - 2 * PART_BYTES])
        for parts, single in zip(m.parts, m.seen):
            self.assertEqual(text(merged(parts)), text(single))


class SlowPartsModel(SlowModel):
    def generate(self, instructions, data, output, *, budget, cancelled=None, timeout_seconds=None, effort=None,
                 parts=None):
        result = super().generate(instructions, data, output, budget=budget, cancelled=cancelled,
                                  timeout_seconds=timeout_seconds, effort=effort)
        self.calls[-1]['parts'] = None if parts is None else json.loads(json.dumps(parts))
        return result


class TimeoutTests(unittest.TestCase):
    def test_the_short_answer_call_after_a_timeout_is_one_message(self):
        """The recovery call (#519) sends a trimmed copy at lower effort: it matches nothing in the cache and no
        call follows it, so it stays the one message it was."""
        clock = FakeClock()
        model = SlowPartsModel(clock, [fast(search_alpha), fast(open_alpha), answer(3600), answer(900)])
        w = make_web(Recorder())
        a = ScoutAgent(model, web=w, search=ShopSearch(w, [ALPHA]), clock=clock,
                       budget_factory=lambda run_id: (SimpleNamespace(seconds=25), None),
                       config=RunConfig(append_messages=True))
        result = a.run(dict(REQ))
        self.assertFalse(result.fallback)
        self.assertEqual([c['status'] for c in result.model_calls], ['completed', 'completed', 'timeout', 'completed'])
        self.assertEqual([c['parts'] and len(c['parts']) for c in model.calls], [1, 2, 3, None])
        self.assertEqual(model.calls[-1]['data']['limits']['recovery'], RECOVERY_NOTE)
        self.assertEqual(list(model.calls[-1]['data']), SINGLE_KEYS)
        self.assertNotIn('messages', result.model_calls[-1])


class MergingWire(Wire):
    """A wire whose scripted steps are shown the user messages merged into the one-message form. ``payloads``
    keeps what was really sent."""

    def __call__(self, payload):
        users = [json.loads(m['content']) for m in payload['messages'][1:]]
        flat = dict(payload, messages=[payload['messages'][0], dict(role='user', content=text(merged(users)))])
        try:
            return super().__call__(flat)
        finally:
            self.payloads[-1] = payload


class OverTheWire(LedgerCase):
    """The real adapter: one user message per part, in order, after the same system prompt."""

    def run_wire(self, run_id, **config):
        wire = MergingWire([search_alpha, open_alpha, final_alpha])
        provider = OpenRouterProvider(router_config(), client=wire)
        w = make_web(Recorder())
        a = ScoutAgent(provider, web=w, search=ShopSearch(w, [ALPHA]), budget_factory=self.budget_factory,
                       clock=lambda: 1000.0, config=RunConfig(max_turns=5, **config))   # a still clock: equal "now"
        return wire, a.run(dict(REQ, run_id=run_id))

    def test_a_call_starts_with_the_previous_calls_whole_request(self):
        wire, result = self.run_wire('run-append', append_messages=True)
        self.assertFalse(result.fallback)
        self.assertEqual(self.statuses('run-append'), Counter(completed=3))
        sent = [p['messages'] for p in wire.payloads]
        self.assertEqual([[m['role'] for m in messages] for messages in sent],
                         [['system', 'user'], ['system'] + ['user'] * 2, ['system'] + ['user'] * 3])
        for before, after in zip(sent, sent[1:]):
            self.assertEqual(after[:-1], before)
        # Everything but the messages is the same request as before: model, schema, limits and routing.
        single_wire, single = self.run_wire('run-single')
        self.assertEqual(wire.payloads[0], single_wire.payloads[0])            # the first call, to the byte
        for appended, one in zip(wire.payloads, single_wire.payloads):
            self.assertEqual({k: v for k, v in appended.items() if k != 'messages'},
                             {k: v for k, v in one.items() if k != 'messages'})
            self.assertEqual(appended['messages'][0], one['messages'][0])
            # The same content in the same order. These are two runs, so measured durations are left out.
            users = merged([json.loads(m['content']) for m in appended['messages'][1:]])
            self.assertEqual(text(untimed(users)), text(untimed(json.loads(one['messages'][1]['content']))))
        self.assertEqual((result.status, tiers(result)), (single.status, tiers(single)))

    def test_parts_must_be_a_list_of_objects(self):
        provider = OpenRouterProvider(router_config(), client=Wire([]))
        for parts in ([], 'text', [1], [{}, 'x'], ({},)):
            with self.assertRaises(ValueError, msg=repr(parts)):
                provider.generate('x', {}, SimpleNamespace, budget=None, parts=parts)


if __name__ == '__main__':
    unittest.main()
