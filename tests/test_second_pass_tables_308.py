"""Offline tests for the tables of the holdout evaluation's second pass (eval/second_pass_tables_308.py, #308)."""
from __future__ import annotations

import unittest

from eval import second_pass_tables_308 as tb


def grade(verdict, misleading=False):
    return dict(verdict=verdict, misleading=misleading, useful_answer=verdict == 'PASS', correct_refusal=False)


class TablesTests(unittest.TestCase):
    def test_exact_mcnemar(self):
        self.assertEqual(tb.mcnemar_exact(0, 0), 1.0)
        self.assertAlmostEqual(tb.mcnemar_exact(5, 0), 0.0625)
        self.assertAlmostEqual(tb.mcnemar_exact(0, 5), 0.0625)
        self.assertAlmostEqual(tb.mcnemar_exact(3, 1), 0.625)

    def test_agreement_pairs_and_lead(self):
        p1 = {(d, i): grade('PASS') for d in tb.DESIGNS for i in tb.IDS}
        p2 = dict(p1)
        p1[('C', 'H01')] = grade('FAIL', True)          # A leads by 1 in pass 1
        p2[('A', 'H02')] = grade('PARTIAL')              # C leads by 1 in pass 2
        p2[('A', 'H03')] = None                          # ungraded in pass 2
        rows = {('A', i): dict(arm='A', id=i, status='offers', seconds=40, usd='0.1') for i in tb.IDS}
        data, md = tb.build(p1, p2, rows, {})
        self.assertEqual(data['per_pass']['C1']['misleading'], 1)
        self.assertEqual(data['per_pass']['A2']['ungraded'], 1)
        self.assertEqual(data['combined']['A']['graded'], 39)
        self.assertEqual(data['agreement']['A']['both_graded'], 19)
        self.assertEqual(data['agreement']['A']['changed'], {'H02': 'PASS -> PARTIAL'})
        self.assertEqual(data['paired']['both passes']['pairs'], 39)
        self.assertEqual((data['paired']['both passes']['a_only'], data['paired']['both passes']['c_only']), (1, 1))
        self.assertEqual(data['lead']['pass2_direction'], 'reverses')
        self.assertEqual(data['cost_latency']['A1']['usd'], '2.0')
        self.assertIn('In pass 2 the lead **reverses**', md)

    def test_other_pool_answers_are_ignored_and_duplicates_refused(self):
        rows = [dict(answer=dict(system='techscout', design='A', request_id='H01'), final=grade('PASS')),
                dict(answer=dict(system='chatgpt-search', request_id='H01'), final=grade('FAIL')),
                dict(answer=dict(system='techscout', design='A', request_id='E01'), final=grade('FAIL'))]
        self.assertEqual(list(tb.holdout_grades(dict(rows=rows))), [('A', 'H01')])
        with self.assertRaises(ValueError):
            tb.holdout_grades(dict(rows=rows + rows[:1]))


if __name__ == '__main__':
    unittest.main()
