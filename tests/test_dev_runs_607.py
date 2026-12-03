"""eval/dev_runs_607.py: the run order and the facts read from a saved report (offline; no shop, model or ledger)."""
from __future__ import annotations

from datetime import datetime, timezone
import unittest

from eval import dev_runs_607 as d


class PlanTests(unittest.TestCase):
    def test_every_request_once_then_again(self):
        self.assertEqual(d.plan(['D01', 'D02'], 3),
                         [(1, 'D01'), (1, 'D02'), (2, 'D01'), (2, 'D02'), (3, 'D01'), (3, 'D02')])

    def test_only_development_requests(self):
        self.assertEqual([r['id'] for r in d.development_requests()],
                         ['D01', 'D02', 'D03', 'D04', 'D05', 'D06', 'D07', 'D08'])

    def test_quiet_window(self):
        self.assertTrue(d.in_quiet_window(datetime(2026, 12, 3, 1, 0, tzinfo=timezone.utc)))
        self.assertFalse(d.in_quiet_window(datetime(2026, 12, 3, 3, 0, tzinfo=timezone.utc)))


class FactsTests(unittest.TestCase):
    def test_timeouts_fallback_reads_and_replaced_summary(self):
        report = dict(
            status='offers', seconds=97.4, fallback=False,
            spend=dict(settled_usd='0.12', uncertain_usd='0.29'),
            model_calls=[dict(status='completed', must_finish=False),
                         dict(status='timeout', must_finish=True),
                         dict(status='completed', must_finish=True, recovery=True)],
            tool_calls=[dict(tool='search', ok=True, error=None, ms=900),
                        dict(tool='open', ok=False, error='timeout', ms=9000)],
            searches=[dict(query='x', failed={'shop-a': 'timeout'}), dict(query='y', failed={'shop-a': 'HTTP 503'})],
            warnings=['The model summary mentioned amounts that were not verified: USD 9'])
        f = d.facts(report)
        self.assertEqual((f['timeouts'], f['final_timeouts'], f['recovery'], f['recovery_ok']), (1, 1, True, True))
        self.assertEqual(f['failed_reads'], 1)
        self.assertEqual(f['failed_search_shops'], {'shop-a': ['timeout', 'HTTP 503']})
        self.assertTrue(f['replaced_summary'])
        self.assertFalse(f['fallback'])
        self.assertFalse(f['over_120s'])
        self.assertEqual((f['settled_usd'], f['uncertain_usd']), ('0.12', '0.29'))

    def test_markdown_row(self):
        row = dict(id='D02', run=3, **d.facts(dict(status='no_match', seconds=88.0, fallback=True,
                                                     model_calls=[dict(status='timeout', must_finish=True)])))
        table = d.markdown([row], {'D02-r3': 'FAIL'})
        self.assertIn('| D02-r3 | no_match | FAIL | 88.0 | 1 | 1 (1) | - | yes | 0 | 0 | no | 0 | 0 |', table)

    def test_clean_run(self):
        f = d.facts(dict(status='offers', seconds=50, model_calls=[dict(status='completed')], warnings=[]))
        self.assertEqual((f['timeouts'], f['failed_reads'], f['replaced_summary'], f['fallback']), (0, 0, False, False))
        self.assertEqual(f['failed_search_shops'], {})


if __name__ == '__main__':
    unittest.main()
