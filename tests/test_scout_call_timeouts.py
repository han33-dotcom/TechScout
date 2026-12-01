"""Model-call timeouts in the scout loop (#519): the answer-writing call gets the time left, and a timed-out call
after products were opened is followed by one short answer call, not an identical retry.

``SlowModel`` is a synthetic slow provider on a fake clock. A call takes 4.75 s + 13.2 ms per output token,
the fit to 439 completed calls in the committed #289, #481 and #388 run records; a call whose latency passes
its limit times out at the limit. ``RecoveryOverTheWire`` uses the real OpenRouter adapter over a fake wire,
booking in a fixture ledger. No network, retailer, live ledger or paid model is used.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
import json
from types import SimpleNamespace
import unittest

import httpx2

from app.model_provider import ModelResult
from app.openrouter import CALL_SECONDS_CAP, OpenRouterProvider
from app.scout.agent import RECOVERY_NOTE, RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch

from tests.test_failure_matrix import (BOUND, LedgerCase, Recorder, Wire, final_alpha, make_web, open_alpha,
                                       router_config, search_alpha)
from tests.test_scout import ALPHA
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real var/scout-catalog

D = Decimal
REQ = dict(text='New black Sony WH-CH520 headphones', mode='delivery', destination='Batroun')
RESERVED = '0.2900000'


def seconds_for(output_tokens: int) -> float:
    return 4.75 + 0.0132 * output_tokens


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


class SlowModel:
    """A scripted model with realistic latency: one item per call, ``(output_tokens, step)``, where ``step`` is
    a dict or a function of the data shown. It records each call's limit, effort, data and ledger hold."""
    settings = SimpleNamespace(max_input_tokens=96_000)

    def __init__(self, clock: FakeClock, items):
        self.clock, self.items, self.calls = clock, list(items), []

    def generate(self, instructions, data, output, *, budget, cancelled=None, timeout_seconds=None, effort=None):
        data = json.loads(json.dumps(data, default=str))
        tokens, value = self.items.pop(0)
        took = seconds_for(tokens)
        self.calls.append(dict(limit=timeout_seconds, effort=effort, data=data, took=took,
                               hold=getattr(budget, 'seconds', None), at=self.clock.t))
        if took > timeout_seconds:
            self.clock.t += timeout_seconds
            return ModelResult('timeout', None, dict(billing='unknown', reserved_usd=RESERVED))
        self.clock.t += took
        value = value(data) if callable(value) else value
        return ModelResult('completed', output.model_validate(value), dict(actual_usd='0.05', billing='known'))


def fast(step):
    return (250, step)


def answer(tokens):
    return (tokens, final_alpha)


class SlowProviderRuns(unittest.TestCase):
    def run_agent(self, items, **config):
        clock = FakeClock()
        model = SlowModel(clock, items)
        w = make_web(Recorder())
        hold = SimpleNamespace(seconds=25)
        a = ScoutAgent(model, web=w, search=ShopSearch(w, [ALPHA]), clock=clock,
                       budget_factory=lambda run_id: (hold, None), config=RunConfig(**config))
        result = a.run(dict(REQ))
        return model, result

    def test_a_long_answer_call_finishes_within_its_time_left(self):
        """N10's shape: two quick research turns, then the answer takes 1,900 output tokens (about 30 s). The
        old fixed 25 s limit timed it out; now the call may take the time left in its window."""
        model, result = self.run_agent([fast(search_alpha), fast(open_alpha), answer(1900)])
        self.assertFalse(result.fallback)
        self.assertEqual(result.status, 'offers')
        self.assertEqual([c['status'] for c in result.model_calls], ['completed'] * 3)
        last = model.calls[-1]
        self.assertGreater(last['took'], 25)
        self.assertEqual(last['limit'], 45)
        self.assertEqual(last['hold'], last['limit'])   # the ledger hold lasts as long as the call may
        self.assertTrue(result.offers and result.offers[0].tier == 'best')

    def test_a_timed_out_answer_is_followed_by_one_short_answer_call(self):
        """The answer call runs past even 45 s. Products were opened, so the next call writes the answer from
        trimmed observations at low effort and with a short answer, and the buyer gets a reasoned, verified
        answer instead of the fallback."""
        model, result = self.run_agent([fast(search_alpha), fast(open_alpha), answer(3600), answer(900)])
        self.assertFalse(result.fallback)
        self.assertEqual(result.status, 'offers')
        self.assertEqual([c['status'] for c in result.model_calls], ['completed', 'completed', 'timeout', 'completed'])
        recovery = model.calls[-1]
        self.assertEqual(recovery['effort'], 'low')
        self.assertEqual(recovery['data']['limits']['recovery'], RECOVERY_NOTE)
        self.assertTrue(recovery['data']['now']['must_finish_now'])
        self.assertTrue(result.model_calls[-1]['recovery'])
        self.assertLessEqual(recovery['at'] - 1000 + recovery['limit'], 120 - 3)   # inside the buyer window
        self.assertTrue(result.offers and result.offers[0].tier == 'best')

    def test_when_the_short_call_also_times_out_the_run_stops_with_the_fallback(self):
        """Both answer calls time out. No third call is made, the run stays inside 120 s, and the buyer gets the
        labelled fallback. Two attempts are booked as uncertain, not four as before."""
        model, result = self.run_agent([fast(search_alpha), fast(open_alpha), answer(3600), answer(3600),
                                        answer(900)])
        self.assertTrue(result.fallback)
        self.assertEqual([c['status'] for c in result.model_calls], ['completed', 'completed', 'timeout', 'timeout'])
        self.assertEqual(len(model.items), 1)   # the queued answer was never asked for
        self.assertEqual(D(result.spend['uncertain_usd']), 2 * D(RESERVED))
        self.assertLessEqual(result.seconds, 120)
        self.assertIn('did not finish', ' '.join(result.warnings))

    def test_a_timeout_before_any_product_was_opened_is_retried_as_it_was(self):
        """Nothing was opened yet, so there is nothing to write an answer from: the same call is tried once
        more (and here it answers)."""
        slow_search = (3600, search_alpha)
        model, result = self.run_agent([slow_search, fast(search_alpha), fast(open_alpha), answer(900)])
        self.assertFalse(result.fallback)
        self.assertEqual(result.model_calls[0]['status'], 'timeout')
        self.assertEqual(result.model_calls[1]['attempt'], 2)
        self.assertNotIn('recovery', result.model_calls[1])
        self.assertIsNone(model.calls[1]['effort'])

    def test_a_late_timeout_leaves_the_short_call_only_the_time_left(self):
        """Research runs long: the answer call starts at about 57 s, times out at its research-window limit,
        and the short call gets what is left of the 120 s window, never more."""
        slow = (3000, search_alpha)   # 44.35 s: under the 45 s cap, so it completes
        model, result = self.run_agent([slow, fast(open_alpha), answer(3600), answer(900)])
        limits = [c['limit'] for c in model.calls]
        self.assertEqual(limits[0], 45)
        start = model.calls[2]['at'] - 1000
        self.assertEqual(limits[2], round(90 - start - 3, 1))       # research window, less the margin
        start = model.calls[3]['at'] - 1000
        self.assertEqual(limits[3], round(min(45, 120 - start - 3), 1))
        self.assertFalse(result.fallback)


class CallLimitPolicy(unittest.TestCase):
    def test_defaults_match_the_ledger_windows(self):
        cfg = RunConfig()
        self.assertEqual((cfg.research_window_s, cfg.run_window_s), (90, 120))

    def test_limit_is_the_time_left_capped_and_never_below_the_minimum(self):
        cfg = RunConfig()
        self.assertEqual(cfg.call_limit(10, False), 45)
        self.assertEqual(cfg.call_limit(50, False), 37)
        self.assertEqual(cfg.call_limit(62, False), 25)
        self.assertIsNone(cfg.call_limit(62.1, False))
        self.assertEqual(cfg.call_limit(80, True), 37)
        self.assertEqual(cfg.call_limit(92, True), 25)
        self.assertIsNone(cfg.call_limit(92.1, True))
        for e in range(0, 93):
            for must in (False, True):
                limit = cfg.call_limit(e, must)
                if limit is not None:
                    self.assertLessEqual(e + limit, (120 if must else 90) - 3)
                    self.assertGreaterEqual(limit, 25)


class RecoveryOverTheWire(LedgerCase):
    """The real adapter: each call's limit is what it waits, the short call is sent at low effort, and every
    attempt is one ledger entry."""

    def test_answer_call_waits_past_the_default_limit_and_settles(self):
        def slow_final(data):
            import time
            time.sleep(0.5)
            return final_alpha(data)
        provider = self.router([search_alpha, slow_final], timeout_seconds=0.3)
        w = make_web(Recorder())
        a = ScoutAgent(provider, web=w, search=ShopSearch(w, [ALPHA]), budget_factory=self.budget_factory,
                       config=RunConfig(max_turns=5, call_seconds=0.3, max_call_seconds=2))
        result = a.run(dict(REQ, run_id='run-1'))
        self.assertFalse(result.fallback)
        self.assertEqual(self.statuses('run-1'), Counter(completed=2))
        self.assertEqual(result.model_calls[-1]['limit_s'], 2)

    def test_timeout_then_short_call_at_low_effort_books_each_attempt(self):
        provider = self.router([search_alpha, httpx2.ReadTimeout('silent'), final_alpha], effort='medium')
        w = make_web(Recorder())
        a = ScoutAgent(provider, web=w, search=ShopSearch(w, [ALPHA]), budget_factory=self.budget_factory,
                       config=RunConfig(max_turns=5))
        result = a.run(dict(REQ, run_id='run-1'))
        self.assertFalse(result.fallback)
        self.assertEqual([c['status'] for c in result.model_calls], ['completed', 'timeout', 'completed'])
        self.assertEqual([p['reasoning'] for p in self.wire.payloads],
                         [dict(effort='medium'), dict(effort='medium'), dict(effort='low')])
        self.assertEqual(json.loads(self.wire.payloads[-1]['messages'][1]['content'])['limits']['recovery'],
                         RECOVERY_NOTE)
        self.assertEqual(self.statuses('run-1'), Counter(completed=2, uncertain=1))
        self.assertEqual(len(self.wire.sent), 3)   # one dispatch per booking
        self.assertEqual(D(result.spend['uncertain_usd']), BOUND)

    def test_call_limit_above_the_cap_is_refused(self):
        provider = OpenRouterProvider(router_config(), client=Wire([]))
        with self.assertRaises(ValueError):
            provider.generate('x', {}, SimpleNamespace, budget=None, timeout_seconds=CALL_SECONDS_CAP + 1)
        with self.assertRaises(ValueError):
            provider.generate('x', {}, SimpleNamespace, budget=None, effort='turbo')


if __name__ == '__main__':
    unittest.main()
