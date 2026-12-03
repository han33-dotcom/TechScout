"""Offline tests for #308's second-pass runner (eval/second_pass_308.py).

No catalogue store, model provider or shop is contacted: git is a fake, the code checkout is a temporary
folder with the real request bytes, and each run is a fake process that writes a report.
"""
from __future__ import annotations

from datetime import datetime, timezone
import gzip
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout

from eval import lock_289 as lk
from eval import run_289 as rn
from eval import second_pass_308 as sp
from eval import second_pass_tables_308 as tb
from tests.test_eval_289 import FakeGit, FakeStore, fake_spawn, make_root, shop_body, use_directory

REPO = Path(__file__).resolve().parents[1]


def git_at(code_git: FakeGit):
    return lambda *args, root=None: code_git(*args)


class SecondPassTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.code = make_root(tmp / 'code')
        use_directory(self, self.code)
        self.out = tmp / 'out'
        self.lock = lk.build_lock('run-1', FakeStore(), root=self.code, git=FakeGit(),
                                  now=datetime(2026, 11, 30, 6, tzinfo=timezone.utc))
        # as in the #289 lock: the repository file of the locked commit, still present in that checkout
        self.lock['shop_directory'] = dict(path=lk.REGISTRY, sha256=self.lock['shop_directory']['sha256'])
        folder = self.code / lk.CATALOG_DIR
        folder.mkdir(parents=True)
        for shop in ('abed_tahan', 'technodel'):
            (folder / f'{shop}.json').write_bytes(shop_body(shop))

    def tearDown(self):
        self._tmp.cleanup()

    def test_order_is_289s_holdout_order_with_each_design_order_reversed(self):
        lock = json.loads((REPO / lk.LOCK_PATH).read_text(encoding='utf-8'))
        steps = sp.second_pass_order(lock)
        pass1 = [s for s in lock['order'] if s['set'] in sp.HOLDOUT_SETS]
        self.assertEqual([s['id'] for s in steps], [f'H{i:02d}' for i in range(1, 21)])
        self.assertEqual([s['n'] for s in steps], list(range(1, 21)))
        for one, two in zip(pass1, steps):
            self.assertEqual(two['designs'], list(reversed(one['designs'])))
        self.assertEqual(steps[0]['designs'], ['C', 'A'])   # #289 ran A first on H01

    def test_a_clean_checkout_of_the_locked_commit_with_the_locked_catalogue_passes(self):
        self.assertEqual(sp.code_problems(self.lock, self.code, git=git_at(FakeGit())), [])

    def test_another_commit_local_changes_changed_inputs_or_catalogue_are_refused(self):
        self.assertIn('not the locked commit',
                      ' '.join(sp.code_problems(self.lock, self.code, git=git_at(FakeGit(head='b' * 40)))))
        self.assertIn('local changes',
                      ' '.join(sp.code_problems(self.lock, self.code, git=git_at(FakeGit(dirty=' M app/x.py')))))
        (self.code / lk.CATALOG_DIR / 'technodel.json').write_bytes(shop_body('other'))
        (self.code / lk.REGISTRY).write_text('{"shops": []}', encoding='utf-8')
        problems = ' '.join(sp.code_problems(self.lock, self.code, git=git_at(FakeGit())))
        self.assertIn('technodel: SHA-256 differs', problems)
        self.assertIn('config/scout-shops.json', problems)
        shutil.rmtree(self.code / lk.CATALOG_DIR)
        self.assertIn('does not exist', ' '.join(sp.code_problems(self.lock, self.code, git=git_at(FakeGit()))))

    def test_run_uses_the_code_checkout_pinned_run_and_window_age_and_resumes(self):
        log = []
        spawn = fake_spawn(log)
        with redirect_stdout(io.StringIO()):
            code = sp.run(self.lock, self.code, self.out, gap=0, spawn=spawn, sleep=lambda s: None)
        self.assertEqual(code, 0)
        self.assertEqual(len(log), 20)
        self.assertEqual(log[:2], [('H01', ['C', 'A']), ('H02', ['A', 'C'])])
        cmd, age = spawn.calls[0]
        self.assertEqual(Path(cmd[1]), self.code / 'eval' / 'run_scout.py')
        self.assertEqual(cmd[cmd.index('--catalog-run') + 1], 'run-1')
        self.assertEqual(age, str(self.lock['catalogue']['search_max_age_hours']))
        rows = [json.loads(x) for x in (self.out / 'rows.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertEqual(len(rows), 40)
        self.assertTrue(all(r['pass'] == 2 for r in rows))
        rn.report_path(self.out, 'sol62', 'A', 'H05').unlink()
        log.clear()
        with redirect_stdout(io.StringIO()):
            sp.run(self.lock, self.code, self.out, gap=0, spawn=spawn, sleep=lambda s: None)
        self.assertEqual(log, [('H05', ['A'])])

    def test_records_are_complete_ordered_by_design_and_scanned_for_secrets(self):
        with redirect_stdout(io.StringIO()):
            sp.run(self.lock, self.code, self.out, gap=0, spawn=fake_spawn([]), sleep=lambda s: None)
        dest = self.out.parent / 'records'
        sp.records(self.lock, self.out, dest, environ={}, env_file=self.out / 'none')
        lines = [json.loads(x) for x in gzip.decompress((dest / 'sol62.jsonl.gz').read_bytes()).decode().splitlines()]
        self.assertEqual(len(lines), 40)
        self.assertEqual([x['arm'] for x in lines], ['A'] * 20 + ['C'] * 20)
        self.assertEqual(lines[0]['id'], 'H01')
        rn.report_path(self.out, 'sol62', 'C', 'H07').write_text(json.dumps(dict(m='s3cr3t-value-123456')),
                                                                 encoding='utf-8')
        with self.assertRaises(rn.RunError):
            sp.records(self.lock, self.out, self.out.parent / 'records2',
                       environ={'OPENROUTER_API_KEY': 's3cr3t-value-123456'}, env_file=self.out / 'none')
        self.assertFalse((self.out.parent / 'records2').exists())
        rn.report_path(self.out, 'sol62', 'C', 'H07').unlink()
        with self.assertRaises(rn.RunError):
            sp.records(self.lock, self.out, self.out.parent / 'records3', environ={}, env_file=self.out / 'none')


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
