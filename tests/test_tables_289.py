"""Offline tests for eval/tables_289.py with synthetic grades."""
import unittest

from eval import tables_289 as t


def row(system, rid, verdict, *, design=None, misleading=False, g1=None, g2=None, graded=True):
    final = dict(verdict=verdict, misleading=misleading, useful_answer=verdict == 'PASS', correct_refusal=False)
    g = lambda v: dict(final, verdict=v) if v else None  # noqa: E731
    return dict(answer=dict(system=system, design=design, model='sol62' if design else None, request_id=rid),
                final=final if graded else None,
                graders=dict(g1=g(g1 or verdict), g2=g(g2 or verdict), tie=None))


def data(rows, percent=90.0):
    agree = {m: dict(percent=percent, kappa=0.8) for m in ('verdict', 'misleading', 'useful_answer', 'correct_refusal')}
    agree['n'] = len(rows)
    return dict(meta=dict(graded_at='2026-11-30T00:00:00+00:00'), agreement=agree, rows=rows)


class TablesTest(unittest.TestCase):
    def test_wilson_matches_the_pre_registered_table(self):
        self.assertEqual(t.wilson(13, 20)[0], 0.433)
        self.assertEqual(t.wilson(20, 20)[0], 0.839)
        self.assertEqual(t.wilson(0, 20), (0.0, 0.161))

    def test_sets_are_split_and_missing_answers_are_not_failures(self):
        rows = [row('onesouq-ask-ai', f'H{i:02d}', 'PASS') for i in range(1, 19)]
        rows += [row('onesouq-ask-ai', 'E01', 'FAIL', misleading=True)]
        result, md = t.tables(data(rows))
        h = result['arms']['One Souq Ask AI | holdout-20']
        self.assertEqual((h['graded'], h['PASS'], h['FAIL']), (18, 18, 0))
        self.assertEqual(h['not_captured'], ['H19', 'H20'])
        e = result['arms']['One Souq Ask AI | eval-20']
        self.assertEqual((e['graded'], e['misleading']), (1, 1))
        self.assertIn('CONTAMINATED', md)

    def test_ungraded_answer_is_reported_not_counted(self):
        rows = [row('chatgpt-search', 'H01', 'PASS'), row('chatgpt-search', 'H02', 'PASS', graded=False)]
        result, _ = t.tables(data(rows))
        h = result['arms']['ChatGPT search | holdout-20']
        self.assertEqual((h['graded'], h['ungraded']), (1, ['H02']))

    def test_a_versus_c_margin(self):
        rows = [row('techscout', f'H{i:02d}', 'PASS' if i <= 12 else 'PARTIAL', design='A') for i in range(1, 21)]
        rows += [row('techscout', f'H{i:02d}', 'PASS' if i <= 10 else 'PARTIAL', design='C',
                     g2='FAIL' if i == 20 else None) for i in range(1, 21)]
        result, _ = t.tables(data(rows, percent=85.0))
        m = result['margin']['holdout-20']
        self.assertEqual((m['difference'], m['pool_margin_answers']), (2, 3.0))
        self.assertTrue(m['within_pool_margin'])
        self.assertEqual(m['verdict_disagreements_c'], '1/20')
        self.assertFalse(m['within_design_margin'])

    def test_unknown_arm_is_refused(self):
        with self.assertRaises(ValueError):
            t.tables(data([row('bing-chat', 'H01', 'PASS')]))


if __name__ == '__main__':
    unittest.main()
