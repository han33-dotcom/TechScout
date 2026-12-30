"""Published corrections of saved grades (eval/grade_corrections.py). Offline: made-up grades, and the committed ones."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from eval import grade_corrections as gc
from eval import grade_marks as gm
from eval.agentic_strict_table import verdicts

STAGE2 = Path(__file__).resolve().parents[2] / 'acceptance/scout/agentic-experiment/stage-2'
CLAIM = 'it costs $99'
FIX = dict(date='2026-12-31', arm='a', item='C1', run=1, remove_wrong_claim=CLAIM, verdict_before='FAIL', verdict='PARTIAL')


def row(item='C1', quotes=(CLAIM,), verdict='FAIL'):
    way = dict(verdict=verdict, wrong=[dict(reply=1, quote=q, why='') for q in quotes], points=dict(C1='yes', C5='no'))
    return dict(arm='a', item=item, run=1, final=dict(copy.deepcopy(way), yes=way))


class ApplyTests(unittest.TestCase):
    def test_a_correction_changes_only_the_grade_it_names_both_ways(self):
        rows = [row(), row('C2')]
        before = copy.deepcopy(rows)
        out = gc.apply(rows, [FIX])
        for way in (out[0]['final'], out[0]['final']['yes']):
            self.assertEqual((way['verdict'], way['wrong'], way['points']['C5']), ('PARTIAL', [], 'yes'))
        self.assertEqual(out[1], before[1])
        self.assertEqual(rows, before, 'the saved rows are not edited in place')

    def test_a_correction_that_does_not_fit_is_refused(self):
        for name, rows in (('no such grade', [row('C2')]), ('another verdict', [row(verdict='PASS')]),
                           ('the claim is not there', [row(quotes=('something else',))]),
                           ('another wrong claim remains', [row(quotes=(CLAIM, 'also wrong'))])):
            with self.subTest(name), self.assertRaises(ValueError):
                gc.apply(rows, [FIX])

    def test_without_a_corrections_file_the_rows_are_as_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'grades.json'
            path.write_text(json.dumps(dict(rows=[row()])), encoding='utf-8')
            self.assertEqual(gc.read_rows(path), [row()])
            self.assertEqual(gc.note(path), '')


class Stage2Tests(unittest.TestCase):
    def test_only_the_named_answer_differs_from_the_graders_file(self):
        items = gm.load_items(STAGE2 / 'sealed-items.json')
        saved = json.loads((STAGE2 / 'grades.json').read_text(encoding='utf-8'))['rows']
        (was, wrong_was, _), (now, wrong_now, _) = verdicts(saved, items), verdicts(gc.read_rows(STAGE2 / 'grades.json'), items)
        for way in was:
            self.assertEqual({k: (was[way][k], now[way][k]) for k in was[way] if was[way][k] != now[way][k]},
                             {('codex_sol', 'C02'): ('FAIL', 'PARTIAL')})
        self.assertEqual({k for k in wrong_was if wrong_was[k] != wrong_now[k]}, {('codex_sol', 'C02')})


if __name__ == '__main__':
    unittest.main()
