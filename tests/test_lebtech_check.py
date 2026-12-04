"""The LebTech side check's wrapper (#680): items, plan and tables. Offline; nothing is graded or sent."""
import unittest

from eval import lebtech_check as lc


def row(arm, item, verdict, goods, yes_goods=None, yes_verdict=None):
    final = dict(verdict=verdict, goods=goods, wrong=[], unsupported=[], pick_opened=[True] * len(goods))
    final['yes'] = dict(final, verdict=yes_verdict or verdict, goods=yes_goods if yes_goods is not None else goods)
    return dict(arm=arm, item=item, final=final, links={'opened': len(goods)}, decided_by='agreement')


class LebtechCheckTest(unittest.TestCase):
    def test_items_and_plan(self):
        items = lc.load_items()
        self.assertEqual(list(items), lc.IDS)
        self.assertTrue(all('price-comparison site' in x['pass_rule'] for x in items.values()))
        self.assertEqual([x['expect'] for x in items.values()].count('nothing'), 1)
        self.assertEqual({x['language'] for x in items.values()}, {'en', 'ar', 'arabizi'})
        self.assertEqual(len(lc.plan()), 20)

    def test_forty_question_rerun(self):
        try:
            lc.use('40')
            items = lc.load_items()
            self.assertEqual(len(items), 40)
            self.assertEqual(len(lc.plan()), 80)
            langs = [x['language'] for x in items.values()]
            self.assertEqual((langs.count('en'), langs.count('ar'), langs.count('arabizi')), (26, 7, 7))
            self.assertEqual([x['expect'] for x in items.values()].count('nothing'), 5)
            self.assertEqual(lc.gc.TIMEOUT_SECONDS, 180)
            self.assertEqual((lc.SCOUT_USD, lc.GRADERS_USD, lc.WORKING_STOP_USD), (8, 15, 85))
        finally:
            lc.use('10')
        self.assertEqual(len(lc.IDS), 10)
        self.assertEqual(lc.gc.TIMEOUT_SECONDS, 50)

    def test_not_found_resolves_against_the_other_arm(self):
        rows = [row('scout', 'S01', 'PASS', [True]), row('lebtech', 'S01', 'NOT_FOUND', []),
                row('scout', 'S02', 'NOT_FOUND', []), row('lebtech', 'S02', 'NOT_FOUND', [])]
        v = lc.resolve(rows, 'no')
        self.assertEqual(v[('lebtech', 'S01')], 'PARTIAL')
        self.assertEqual(v[('scout', 'S02')], 'PASS')

    def test_tables_count_both_ways(self):
        rows = []
        for i in lc.IDS:
            rows.append(row('scout', i, 'PARTIAL', [False], yes_goods=[True], yes_verdict='PASS'))
            rows.append(row('lebtech', i, 'FAIL', [False]))
        text = lc.tables(rows, lc.load_items())
        self.assertIn('| scout | 0 of 10', text)
        self.assertIn('| scout | 10 of 10', text)
        self.assertIn('Scout only 10, LebTech only 0, p = 0.00195', text)


if __name__ == '__main__':
    unittest.main()
