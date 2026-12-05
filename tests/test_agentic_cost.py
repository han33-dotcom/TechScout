"""Time and money per safe answer in the Agentic engine's evaluation, offline: made-up transcripts, then the committed file.

No model, shop or ledger is contacted.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import unittest

from eval import agentic_cost as ac

ROOT = Path(__file__).resolve().parents[1]


def send(sent, received, status='ok', **extra):
    return dict(sent=sent, received=received, status=status, **extra)


class ArmNumberTests(unittest.TestCase):
    def test_failed_sends_are_counted_and_their_cost_kept(self):
        turns = [dict(sends=[send('2026-12-05T10:00:00Z', None, 'sending', rounds=None, forced=None),
                             send('2026-12-05T11:00:00Z', '2026-12-05T11:00:30Z', rounds=2, forced='time')],
                      cost_usd='0.50', status='ok'),
                 dict(sends=[send('2026-12-05T11:01:00Z', '2026-12-05T11:01:10Z', rounds=1, forced=None)],
                      cost_usd='0.10', status='ok')]
        m = ac.arm_numbers([dict(turns=turns)])
        self.assertEqual((m['sends'], m['failed'], m['answered']), (3, 1, 2))
        self.assertEqual((m['median'], m['first'], m['item_median']), (20.0, 30.0, 40.0))   # the resend's own wait
        self.assertEqual((m['rounds'], m['forced'], m['usd']), ([2, 1], 1, Decimal('0.60')))

    def test_an_arm_without_prices_has_unknown_cost_not_zero(self):
        m = ac.arm_numbers([dict(turns=[dict(sends=[send('2026-12-05T10:00:00Z', '2026-12-05T10:00:05Z')],
                                             searches=3, status='ok')])])
        self.assertIsNone(m['usd'])
        self.assertEqual(ac._usd(m['usd']), 'unknown')
        self.assertEqual(m['searches'], 3)

    def test_p90_is_the_nearest_rank(self):
        self.assertEqual(ac.p90(list(range(1, 11))), 9)
        self.assertEqual(ac.p90([5.0]), 5.0)


class CommittedTests(unittest.TestCase):
    def test_committed_cost_page_is_reproduced_exactly(self):
        want = (ac.BASE / 'cost.md').read_text(encoding='utf-8')
        self.assertEqual(ac.report(), want)


if __name__ == '__main__':
    unittest.main()
