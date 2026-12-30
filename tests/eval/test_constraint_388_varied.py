"""Offline tests for #388 part 2: the per-level tables of the varied time limits.

Synthetic reports and grades only. No shop, model or ledger is contacted.
"""
from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest

from eval import constraint_388_varied as vr


def report(rid: str, level: int, repeat: int, seconds: float, usd: str, uncertain: str = '0') -> dict:
    return dict(run_id=f'c388-{rid.lower()}-t{level}-r{repeat}-x', request=dict(id=rid, text='t'), status='offers',
                fallback=False, seconds=seconds, model_calls=[dict(status='completed', usage=dict(
                    tokens=dict(input_tokens=1000, output_tokens=100)))],
                tool_calls=[dict(tool='open', ok=False, error='RATE_LIMITED')], retailer_requests=5,
                spend=dict(settled_usd=usd, uncertain_usd=uncertain), arm='A',
                limits=dict(level=level, research_until_s=level * 31 / 60, final_by_s=level * 46 / 60),
                repeat=repeat)


class VariedTablesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.runs = tmp / 'reports'
        verdicts = {}
        cells = [('D01', 60, 1, 50.0, '0.04', 'FAIL'), ('D01', 60, 2, 70.0, '0.06', 'PASS'),
                 ('D01', 120, 1, 40.0, '0.08', 'PASS'), ('D01', 120, 2, 45.0, '0.10', 'PASS')]
        for rid, lv, rep, s, usd, v in cells:
            p = self.runs / f'T{lv}' / f'{rid}-r{rep}.json'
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
        self.assertEqual((c['level'], c['pass_diff']), ('60', -1))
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
