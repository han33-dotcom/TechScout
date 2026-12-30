"""Offline tests for the #388 records analysis (eval/constraint_388.py).

Synthetic run records only, plus one check against the committed #289 and #308 records. No shop, model or
ledger is contacted.
"""
from __future__ import annotations

from decimal import Decimal
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from eval import constraint_388 as cs

REPO = Path(__file__).resolve().parents[2]


def call(usd: str, tin: int = 100, tout: int = 10, status: str = 'completed') -> dict:
    return dict(status=status, usage=dict(actual_usd=usd, tokens=dict(input_tokens=tin, output_tokens=tout)))


def line(arm: str, rid: str, seconds: float, settled: str | None, uncertain: str | None = '0',
         calls=None, tools=None, model: str = 'sol62', retailer: int = 10) -> dict:
    spend = {}
    if settled is not None:
        spend['settled_usd'] = settled
    if uncertain is not None:
        spend['uncertain_usd'] = uncertain
    return dict(model=model, arm=arm, id=rid, record=dict(
        run_id=f'{rid}-{arm}', status='offers', fallback=False, seconds=seconds,
        model_calls=calls if calls is not None else [call(settled or '0')],
        tool_calls=tools or [], retailer_requests=retailer, spend=spend))


def runs(lines: list[dict], verdicts: dict[str, str]) -> list[dict]:
    return [dict(cs.run_metrics(x), verdict=verdicts.get(x['id'])) for x in lines]


class RunMetricsTests(unittest.TestCase):
    def test_counts_tokens_failed_calls_and_rate_limited_page_fetches(self):
        tools = [dict(tool='search', ok=True, error=None),
                 dict(tool='open', ok=False, error='RATE_LIMITED'),
                 dict(tool='open', ok=True, error=None),
                 dict(tool='read', ok=False, error='RATE_LIMITED'),
                 dict(tool='read', ok=False, error='DEADLINE')]
        m = cs.run_metrics(line('A', 'H01', 40.0, '0.05', calls=[call('0.03', 1000, 50),
                                                                  call('0.02', 500, 20, status='timeout')], tools=tools))
        self.assertEqual((m['model_calls'], m['failed_model_calls']), (2, 1))
        self.assertEqual((m['input_tokens'], m['output_tokens']), (1500, 70))
        self.assertEqual((m['opens'], m['opens_ok'], m['opens_rate_limited']), (4, 1, 2))
        self.assertEqual(m['open_errors'], {'open:RATE_LIMITED': 1, 'read:DEADLINE': 1, 'read:RATE_LIMITED': 1})
        self.assertEqual(m['set'], 'holdout-20')

    def test_missing_spend_stays_unknown(self):
        m = cs.run_metrics(line('A', 'D01', 30.0, None, None))
        self.assertIsNone(m['settled_usd'])
        self.assertIsNone(m['uncertain_usd'])
        self.assertEqual(m['set'], 'development')


class SummaryTests(unittest.TestCase):
    def test_usd_per_pass_counts_every_run_and_keeps_uncertain_apart(self):
        rs = runs([line('A', 'H01', 10.0, '0.10'), line('A', 'H02', 20.0, '0.10'),
                   line('A', 'H03', 30.0, '0.20', uncertain='0.30'), line('A', 'H04', 200.0, '0.20')],
                  {'H01': 'PASS', 'H02': 'PASS', 'H03': 'FAIL', 'H04': 'PARTIAL'})
        s = cs.summarize(rs)
        self.assertEqual(s['passes'], 2)
        # 0.60 settled over all four runs, not just the two PASSes.
        self.assertEqual(Decimal(s['spend']['settled_usd']), Decimal('0.60'))
        self.assertEqual(s['spend']['usd_per_pass_settled'], '0.3000')
        self.assertEqual(s['spend']['usd_per_pass_upper'], '0.4500')
        self.assertEqual(Decimal(s['spend']['uncertain_usd']), Decimal('0.30'))
        self.assertEqual(s['spend']['runs_with_uncertain'], 1)
        self.assertEqual(Decimal(s['spend']['spend_of_non_pass_runs']), Decimal('0.40'))
        self.assertEqual(s['latency']['over'], {'60': 1, '90': 1, '120': 1})

    def test_no_pass_is_null_not_zero(self):
        s = cs.summarize(runs([line('C', 'H01', 10.0, '0.05')], {'H01': 'FAIL'}))
        self.assertIsNone(s['spend']['usd_per_pass_settled'])
        self.assertIsNone(s['spend']['usd_per_pass_upper'])
        self.assertEqual(cs.usd(None), 'n/a (no PASS)')

    def test_unknown_spend_blocks_usd_per_pass(self):
        s = cs.summarize(runs([line('A', 'H01', 10.0, '0.05'), line('A', 'H02', 10.0, None, None)],
                              {'H01': 'PASS', 'H02': 'PASS'}))
        self.assertEqual(s['spend']['runs_spend_unknown'], 1)
        self.assertIsNone(s['spend']['usd_per_pass_settled'])

    def test_ungraded_runs_are_counted_but_not_passes(self):
        s = cs.summarize(runs([line('A', 'H01', 10.0, '0.05'), line('A', 'H02', 10.0, '0.05')], {'H01': 'PASS'}))
        self.assertEqual(s['verdicts'], {'PASS': 1, 'ungraded': 1})
        self.assertEqual(s['spend']['usd_per_pass_settled'], '0.1000')

    def test_nearest_rank_p90(self):
        self.assertEqual(cs.p_nearest(list(range(1, 11)), 0.9), 9)
        self.assertEqual(cs.p_nearest(list(range(1, 21)), 0.9), 18)
        self.assertEqual(cs.p_nearest([5.0], 0.9), 5.0)
        self.assertIsNone(cs.p_nearest([], 0.9))


class SpreadAndChoiceTests(unittest.TestCase):
    def test_spread_between_passes(self):
        p1 = runs([line('A', 'H01', 40.0, '0.10'), line('A', 'H02', 50.0, '0.10')], {'H01': 'PASS', 'H02': 'PASS'})
        p2 = runs([line('A', 'H01', 44.0, '0.12'), line('A', 'H02', 50.0, '0.10')], {'H01': 'PASS', 'H02': 'FAIL'})
        s = cs.spread(p1, p2, 'A')
        self.assertEqual(s['passes'], [2, 1])
        self.assertEqual((s['pass_diff'], s['verdict_changed'], s['pass_flipped']), (1, 1, 1))
        self.assertEqual(s['changes'], {'H02': 'PASS -> FAIL'})
        self.assertEqual(Decimal(s['settled_diff']), Decimal('0.02'))
        self.assertEqual(s['per_request_abs_seconds'], dict(median=2.0, max=4.0))
        self.assertEqual(s['per_request_abs_usd']['max'], '0.0200')

    def test_marginal_cost_per_extra_pass(self):
        a = dict(passes=17, spend=dict(settled_usd='1.66'))
        c = dict(passes=15, spend=dict(settled_usd='1.00'))
        self.assertEqual(cs.marginal(a, c)['usd_per_extra_pass'], '0.3300')
        self.assertIsNone(cs.marginal(c, a)['usd_per_extra_pass'])

    def test_exposure_counts_runs_and_passes_past_limits(self):
        rs = runs([line('A', 'H01', 50.0, '0.04'), line('A', 'H02', 61.0, '0.12'), line('A', 'H03', 70.0, '0.20')],
                  {'H01': 'PASS', 'H02': 'PASS', 'H03': 'FAIL'})
        e = cs.exposure(rs, seconds=(60,), caps=('0.10',))
        self.assertEqual(e['over_seconds'], {'60': dict(runs=2, passes=1)})
        self.assertEqual(e['over_usd'], {'0.10': dict(runs=2, passes=1)})


class FilesTests(unittest.TestCase):
    def test_load_records_and_verdicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'r.jsonl.gz'
            with gzip.open(p, 'wt', encoding='utf-8') as fh:
                fh.write(json.dumps(line('A', 'H01', 10.0, '0.05')) + '\n')
            self.assertEqual(len(cs.load_records([p])), 1)
            g = Path(tmp) / 'g.json'
            g.write_text(json.dumps(dict(rows=[
                dict(answer=dict(system='techscout', model='sol62', design='A', request_id='H01'),
                     final=dict(verdict='PASS')),
                dict(answer=dict(system='onesouq-search', request_id='H01'), final=dict(verdict='FAIL'))])))
            self.assertEqual(cs.load_verdicts(g, 'blind'), {('sol62', 'A', 'H01'): 'PASS'})
            g.write_text(json.dumps([dict(model='sol62', design='C', id='E01', verdict='FAIL'),
                                     dict(model='summary', id='E01', note='x')]))
            self.assertEqual(cs.load_verdicts(g, '272'), {('sol62', 'C', 'E01'): 'FAIL'})

    def test_committed_records_match_the_308_tables(self):
        data, all_runs = cs.build(REPO)
        self.assertEqual(len(all_runs), 240)
        a1 = data['groups']['289-pass1 | holdout-20 | sol62 | A']
        c2 = data['groups']['308-pass2 | holdout-20 | sol62 | C']
        # Same figures as results/2-first-engine-test/data/extra-checks/second-run/tables.md.
        self.assertEqual((a1['passes'], a1['latency']['median_s'], a1['latency']['max_s']), (17, 41.4, 62.3))
        self.assertEqual(a1['spend']['settled_per_run'], '0.0829')
        self.assertEqual((c2['passes'], c2['latency']['median_s']), (14, 48.0))
        self.assertEqual(data['holdout_both_passes']['A']['passes'], 33)
        self.assertEqual(data['holdout_both_passes']['C']['passes'], 29)
        self.assertTrue(all(s['ungraded_runs'] == 0 for s in data['sources'].values()))


if __name__ == '__main__':
    unittest.main()
