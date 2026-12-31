"""eval/reproduce.py (#394): it recognises the committed tables as reproduced and catches a changed one.

Offline: the checks read committed run records, grades and sealed items only. A table is altered on a temporary
copy, never in the checkout.
"""
from __future__ import annotations

import io
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import reproduce as rp  # noqa: E402

FAST = ['289-tables', '384-live-check', 'stage-1-table', 'stage-2-table', 'stage-2-results', 'answer-pages',
        'test-1-pages', 'test-2-pages', 'test-3-pages', 'test-4-pages', 'test-5-pages']


def copy_committed(check: rp.Check, root: Path) -> None:
    for _, committed in check.files:
        target = root / committed
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / committed, target)


def alter(path: Path, old: str, new: str) -> None:
    text = path.read_bytes().decode('utf-8')
    if old not in text:
        raise AssertionError(f'{old!r} not in {path}')
    path.write_bytes(text.replace(old, new, 1).encode('utf-8'))


class Reproduce(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def run_checks(self, names, committed_root=ROOT):
        log = io.StringIO()
        code = rp.run(names, self.tmp / 'out', committed_root, stream=log)
        return code, log.getvalue()

    def test_every_check_names_committed_files_that_exist(self):
        for check in rp.CHECKS:
            for _, committed in check.files:
                self.assertTrue((ROOT / committed).is_file(), committed)

    def test_committed_tables_are_reproduced(self):
        code, log = self.run_checks(FAST)
        self.assertEqual(code, 0, log)
        for name in FAST:
            self.assertIn(f'PASS {name} ', log)
        self.assertNotIn('DIFF', log)

    def test_a_changed_count_in_a_table_is_a_diff(self):
        check = rp.BY_NAME['289-tables']
        copy_committed(check, self.tmp)
        table = self.tmp / 'results/2-first-engine-test/data/grades/tables.md'
        alter(table, '17 (0.64-0.95)', '18 (0.64-0.95)')     # Scout Loop's holdout PASS count
        code, log = self.run_checks(['289-tables'], committed_root=self.tmp)
        self.assertEqual(code, 1, log)
        self.assertIn('DIFF 289-tables', log)
        self.assertIn('18 (0.64-0.95)', log)                 # the committed line is shown
        self.assertIn('17 (0.64-0.95)', log)                 # next to the rebuilt one

    def test_a_changed_number_in_a_results_page_is_a_diff(self):
        check = rp.BY_NAME['stage-2-results']
        copy_committed(check, self.tmp)
        alter(self.tmp / 'results/5-final-evaluation/data/stage-2/RESULTS.md', '| 8 | 1 | 0.0391 |',
              '| 8 | 1 | 0.0931 |')
        code, log = self.run_checks(['stage-2-results'], committed_root=self.tmp)
        self.assertEqual(code, 1, log)
        self.assertIn('DIFF stage-2-results', log)
        self.assertIn('not in the committed page: | GPT-6.2 Sol high | 8 | 1 | 0.0391 |', log)

    def test_line_endings_alone_are_not_a_diff(self):
        check = rp.BY_NAME['stage-2-table']
        copy_committed(check, self.tmp)
        path = self.tmp / check.files[0][1]
        path.write_bytes(path.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
        code, log = self.run_checks(['stage-2-table'], committed_root=self.tmp)
        self.assertEqual(code, 0, log)

    def test_a_missing_committed_file_is_a_diff(self):
        code, log = self.run_checks(['stage-1-table'], committed_root=self.tmp)
        self.assertEqual(code, 1, log)
        self.assertIn('committed file missing', log)

    def test_the_failure_rows_run_and_pass(self):
        log = io.StringIO()
        self.assertEqual(rp.failure_cases(stream=log), 0, log.getvalue())
        self.assertIn('PASS row A3 (2 tests)', log.getvalue())
        self.assertIn('PASS row H1 (5 tests)', log.getvalue())


if __name__ == '__main__':
    unittest.main()
