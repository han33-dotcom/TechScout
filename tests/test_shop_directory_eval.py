"""Evaluation locks and the shop directory in the database (#556, #576), offline: no database. The last class
reads the committed locks' directory files from this repository's git history."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'eval'))

import lock_289 as lk  # noqa: E402

from app.scout import shops as shop_dir  # noqa: E402

DIRECTORY = {'shops': [dict(shop_id='alpha', name='Alpha', origin='https://alpha.test', platform='shopify'),
                       dict(shop_id='beta', name='Beta', origin='https://beta.test', platform='html', trial=True)]}


class LockedDirectory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.text = json.dumps(DIRECTORY).encode('utf-8')
        self.sha = hashlib.sha256(self.text).hexdigest()

    def test_a_lock_reads_its_exported_snapshot(self):
        (self.root / lk.LOCK_DIR).mkdir(parents=True)
        (self.root / lk.SHOPS_SNAPSHOT).write_bytes(self.text)
        lock = dict(candidate_commit='c' * 40, shop_directory=dict(path=lk.SHOPS_SNAPSHOT, sha256=self.sha))
        self.assertEqual(lk.locked_directory_sha(lock, self.root), self.sha)

    def test_an_old_lock_reads_the_repository_file_from_git_history_once_it_is_deleted(self):
        lock = dict(candidate_commit='c' * 40, shop_directory=dict(path=lk.REGISTRY, sha256=self.sha))
        done = mock.Mock(returncode=0, stdout=self.text.replace(b'}', b'}\r\n', 1))
        with mock.patch.object(lk.subprocess, 'run', return_value=done) as run:
            self.assertEqual(lk.locked_directory_sha(lock, self.root),
                             hashlib.sha256(self.text.replace(b'}', b'}\n', 1)).hexdigest())
        self.assertEqual(run.call_args[0][0], ['git', 'show', f"{'c' * 40}:{lk.REGISTRY}"])
        with mock.patch.object(lk.subprocess, 'run', return_value=mock.Mock(returncode=128, stdout=b'')):
            self.assertIsNone(lk.locked_directory_sha(lock, self.root))

    def test_a_lock_taken_from_the_database_pins_and_exports_the_directory(self):
        folder = self.root / 'materialized'
        folder.mkdir()
        (folder / 'scout-shops.json').write_bytes(self.text)
        with mock.patch.object(shop_dir, 'source', return_value='database'), \
                mock.patch.object(shop_dir, 'ensure_current', return_value=folder):
            section = lk.directory_section()
            self.assertEqual(section['path'], lk.SHOPS_SNAPSHOT)
            self.assertEqual(section['sha256'], self.sha)
            self.assertEqual(lk.live_shops(), ['alpha'])
            self.assertEqual(lk.registry_flags()['trial'], ['beta'])

    def test_a_lock_is_not_taken_from_a_folder(self):
        (self.root / 'scout-shops.json').write_bytes(self.text)
        env = {shop_dir.SOURCE_ENV: 'folder', shop_dir.DIR_ENV: str(self.root)}
        with mock.patch.dict(os.environ, env):
            section = lk.directory_section()
            self.assertEqual(section['source'], 'folder')
            with self.assertRaisesRegex(lk.LockError, 'catalogue database'):
                lk.commit_lock(dict(shop_directory=section), root=self.root)


class PinnedFile(unittest.TestCase):
    def test_an_evaluation_run_reads_the_pinned_file_never_the_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'shops.json'
            path.write_text(json.dumps(DIRECTORY), encoding='utf-8')
            env = {shop_dir.FILE_ENV: str(path), shop_dir.SOURCE_ENV: 'database'}
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(shop_dir, 'ensure_current', side_effect=AssertionError('no database')):
                self.assertEqual([s.shop_id for s in shop_dir.load()], ['alpha', 'beta'])


LOCKS = ('acceptance/scout/run-lock.json', 'acceptance/scout/eval-20/run-lock.json',
         'acceptance/scout/eval-289/run-lock.json')


def in_history(commit: str) -> bool:
    try:
        return subprocess.run(['git', 'cat-file', '-e', f'{commit}^{{commit}}'], cwd=ROOT,
                              capture_output=True).returncode == 0
    except OSError:
        return False


class CommittedLocks(unittest.TestCase):
    """The locks of November 2026 pin ``config/scout-shops.json``, deleted in #576: it verifies from history."""

    def test_every_committed_lock_verifies_from_git_history(self):
        self.assertFalse((ROOT / lk.REGISTRY).exists())
        self.assertFalse((ROOT / 'config' / 'shop-admission').exists())
        for path in LOCKS:
            with self.subTest(lock=path):
                lock = json.loads((ROOT / path).read_text(encoding='utf-8'))
                if not in_history(lock['candidate_commit']):
                    self.skipTest('the locked commit is not in this checkout (a shallow clone, or no git)')
                self.assertEqual(lock['shop_directory']['path'], lk.REGISTRY)
                self.assertEqual(lk.locked_directory_sha(lock), lock['shop_directory']['sha256'])
                wrong = dict(lock, shop_directory=dict(lock['shop_directory'], path='config/no-such-file.json'))
                self.assertIsNone(lk.locked_directory_sha(wrong))


if __name__ == '__main__':
    unittest.main()
