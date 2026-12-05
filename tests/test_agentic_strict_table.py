"""Strict PASS tables of the Agentic engine's evaluation, offline: a made-up grade file, then the committed grades.

No model, grader, shop or ledger is contacted.
"""
from __future__ import annotations

from pathlib import Path
import unittest

from eval import agentic_strict_table as st
from eval.agentic_stage1_table import ARMS

ROOT = Path(__file__).resolve().parents[1]
STAGES = ROOT / 'acceptance' / 'scout' / 'agentic-experiment'


def final(verdict, goods=(True,), wrong=0, yes_verdict=None):
    body = dict(verdict=verdict, goods=list(goods), outcome='picks', points={}, wrong=[dict(reply=1, quote='q', why='w')] * wrong,
                unsupported=[], pick_unsupported=False, questions=0, beyond_scope=False, pick_opened=[True] * len(goods))
    return dict(body, yes=dict(body, verdict=yes_verdict or verdict))


def row(arm, item, f, graders=None):
    return dict(id=f'{arm}-{item}', arm=arm, item=item, run=1, language='en', final=f, seconds=[1.0],
                graders=graders or {'g1': None, 'g2': None, 'tie': None})


ITEMS = {i: dict(expect='answerable', kind='needs', language='en', category='phone') for i in ('S01', 'S02', 'C01')}


def rows():
    out = [row('agentic', 'S01', final('PASS')), row('agentic', 'S02', final('PARTIAL', yes_verdict='PASS')),
           row('agentic', 'C01', final('FAIL', wrong=2))]
    for a in ARMS[1:]:
        out += [row(a, 'S01', final('FAIL', wrong=1)), row(a, 'S02', final('PASS')), row(a, 'C01', final('PARTIAL'))]
    out[-1] = row('lebtech', 'C01', None, graders={'g1': {'verdict': 'FAIL'}, 'g2': {'verdict': 'FAIL'}, 'tie': None})
    return out


class SyntheticTests(unittest.TestCase):
    def test_counts_both_ways_with_wrong_claims_and_agreed_verdicts(self):
        ways, wrong, agreed = st.verdicts(rows(), ITEMS)
        self.assertEqual(agreed, {('lebtech', 'C01'): 'FAIL'})
        self.assertEqual(ways['no'][('lebtech', 'C01')], 'FAIL')
        t = st.counts(ways, wrong, ['S01', 'S02', 'C01'])
        me = t['agentic']
        self.assertEqual((me['n'], me['PASS_no'], me['PARTIAL_no'], me['FAIL_no'], me['PASS_yes'], me['wrong']),
                         (3, 1, 1, 1, 2, 1))
        self.assertEqual((t['lebtech']['n'], t['lebtech']['FAIL_no'], t['lebtech']['wrong']), (3, 2, 1))  # C01's not counted

    def test_report_labels_the_test_as_not_pre_registered(self):
        text = st.report(rows(), ITEMS, 'Test')
        self.assertIn('not the pre-registered measure; shown for comparison', text)
        self.assertIn('| PASS, unverified not good | 1/3 |', text)
        self.assertIn('| PASS, unverified good | 2/3 |', text)
        self.assertIn('| S02 (en, phone, answerable) | p/P |', text)
        self.assertIn('LebTech Volt C01 (FAIL)', text)

    def test_the_test_runs_on_strict_pass(self):
        ways = {w: {} for w in ('no', 'yes')}
        items = {f'S{n:02d}': {} for n in range(1, 31)}
        for w in ways:
            for n, i in enumerate(items):
                ways[w][('agentic', i)] = 'PASS'
                for a in ARMS[1:]:
                    ways[w][(a, i)] = 'PASS' if n < 10 else 'PARTIAL'     # safe everywhere, strict PASS on 10
        res = st.strict_test(ways, items)
        for w in ways:
            self.assertTrue(all(r['better'] and (r['b'], r['c']) == (20, 0) for r in res[w]))


class CommittedTests(unittest.TestCase):
    def test_committed_strict_tables_are_reproduced_exactly(self):
        for stage in ('stage-1', 'stage-2'):
            with self.subTest(stage=stage):
                want = (STAGES / stage / 'strict.md').read_text(encoding='utf-8')
                self.assertEqual(st.build(STAGES / stage), want)


if __name__ == '__main__':
    unittest.main()
