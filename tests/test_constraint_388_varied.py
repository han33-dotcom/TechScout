"""Offline tests for #388 part 2: the varied-limit runner's plan and guards, and the per-level tables.

Synthetic reports and grades only. No shop, model or ledger is contacted.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest

from eval import constraint_388_runs as rn
from eval import constraint_388_varied as vr


def report(rid: str, level: int, repeat: int, seconds: float, usd: str, uncertain: str = '0') -> dict:
    return dict(run_id=f'c388-{rid.lower()}-t{level}-r{repeat}-x', request=dict(id=rid, text='t'), status='offers',
                fallback=False, seconds=seconds, model_calls=[dict(status='completed', usage=dict(
                    tokens=dict(input_tokens=1000, output_tokens=100)))],
                tool_calls=[dict(tool='open', ok=False, error='RATE_LIMITED')], retailer_requests=5,
                spend=dict(settled_usd=usd, uncertain_usd=uncertain), arm='A',
                limits=rn.limits(level), repeat=repeat)


class RunnerTests(unittest.TestCase):
    def test_limits_scale_the_shipped_schedule(self):
        self.assertEqual(rn.limits(120), dict(level=120, research_until_s=62.0, final_by_s=92.0))
        self.assertEqual(rn.limits(60), dict(level=60, research_until_s=31.0, final_by_s=46.0))
        self.assertEqual(rn.limits(90), dict(level=90, research_until_s=46.5, final_by_s=69.0))

    def test_plan_covers_every_cell_once_and_rotates_levels(self):
        ids = [f'D{i:02d}' for i in range(1, 9)]
        p = rn.plan(ids)
        self.assertEqual(len(p), 72)
        self.assertEqual(len(set(p)), 72)
        firsts = [p[i][2] for i in range(0, 72, 3)]
        self.assertEqual({lv: firsts.count(lv) for lv in rn.LEVELS}, {60: 8, 90: 8, 120: 8})
        self.assertEqual([x[0] for x in p[:24]], [1] * 24)

    def test_only_development_requests(self):
        self.assertTrue(all(r['id'].startswith('D') for r in rn.development_requests()))
        with self.assertRaises(SystemExit):
            rn.development_requests(['H01'])

    def test_quiet_window_around_the_nightly_catalogue_run(self):
        at = lambda h, m: datetime(2026, 12, 1, h, m, tzinfo=timezone.utc)  # noqa: E731
        self.assertFalse(rn.in_quiet_window(at(0, 49)))
        self.assertTrue(rn.in_quiet_window(at(0, 50)))
        self.assertTrue(rn.in_quiet_window(at(2, 29)))
        self.assertFalse(rn.in_quiet_window(at(2, 30)))

    def test_spent_adds_settled_and_uncertain(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self.assertEqual(rn.spent(out), Decimal(0))
            for rid, usd, unc in (('D01', '0.10', '0'), ('D02', '0.05', '0.30')):
                p = rn.report_path(out, rid, 60, 1)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(report(rid, 60, 1, 30.0, usd, unc)))
            self.assertEqual(rn.spent(out), Decimal('0.45'))


class VariedTablesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.runs = tmp / 'reports'
        verdicts = {}
        cells = [('D01', 60, 1, 50.0, '0.04', 'FAIL'), ('D01', 60, 2, 70.0, '0.06', 'PASS'),
                 ('D01', 120, 1, 40.0, '0.08', 'PASS'), ('D01', 120, 2, 45.0, '0.10', 'PASS')]
        for rid, lv, rep, s, usd, v in cells:
            p = rn.report_path(tmp, rid, lv, rep)
            p.parent.mkdir(parents=True, exist_ok=True)
            r = report(rid, lv, rep, s, usd)
            p.write_text(json.dumps(r))
            verdicts[r['run_id']] = v
        self.grades = tmp / 'grades.json'
        self.grades.write_text(json.dumps(dict(rows=[
            dict(answer=dict(system='techscout', source=k, request_id='D01'),
                 final=dict(verdict=v, misleading=v == 'FAIL')) for k, v in verdicts.items()])))

    def tearDown(self):
        self._tmp.cleanup()

    def test_levels_spread_and_changes(self):
        data = vr.build(self.runs, self.grades)
        L = data['levels']
        self.assertEqual(list(L), ['60', '120'])
        self.assertEqual((L['60']['passes'], L['60']['over_limit'], L['60']['misleading']), (1, 1, 1))
        self.assertEqual(L['60']['spend']['usd_per_pass_settled'], '0.1000')   # 0.10 over all runs / 1 PASS
        self.assertEqual(L['120']['spend']['usd_per_pass_settled'], '0.0900')
        self.assertEqual(L['60']['spread']['passes'], dict(min=0, max=1, range=1))
        self.assertEqual(L['60']['unstable_requests'], ['D01'])
        self.assertEqual(L['120']['unstable_requests'], [])
        self.assertEqual((L['60']['research_until_s'], L['60']['final_by_s']), (31.0, 46.0))
        c = data['changes'][0]
        self.assertEqual((c['level'], c['passes_lost']), ('60', 1))
        self.assertEqual(Decimal(c['settled_saved']), Decimal('0.08'))
        self.assertEqual(data['ungraded'], 0)

    def test_outputs_are_written(self):
        out = Path(self._tmp.name) / 'out'
        vr.main(['--runs', str(self.runs), '--grades', str(self.grades), '--out', str(out)])
        self.assertIn('USD per PASS', (out / 'varied.md').read_text(encoding='utf-8'))
        self.assertTrue((out / 'varied.svg').read_text(encoding='utf-8').startswith('<svg'))
        self.assertEqual(len((out / 'varied-runs.jsonl').read_text(encoding='utf-8').splitlines()), 4)

    def test_ungraded_run_is_counted_not_passed(self):
        self.grades.write_text(json.dumps(dict(rows=[])))
        data = vr.build(self.runs, self.grades)
        self.assertEqual(data['ungraded'], 4)
        self.assertIsNone(data['levels']['60']['spend']['usd_per_pass_settled'])


if __name__ == '__main__':
    unittest.main()
