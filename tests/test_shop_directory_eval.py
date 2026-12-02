"""Evaluation locks and the shop directory in the database (#556), offline: no database, no git calls."""
import hashlib
import json
import os
from pathlib import Path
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
            section = lk.directory_section(self.root)
            self.assertEqual(section['path'], lk.SHOPS_SNAPSHOT)
            self.assertEqual(section['sha256'], self.sha)
            self.assertEqual(lk.live_shops(self.root), ['alpha'])
            self.assertEqual(lk.registry_flags(self.root)['trial'], ['beta'])

    def test_repo_mode_is_unchanged(self):
        (self.root / 'config').mkdir()
        (self.root / lk.REGISTRY).write_bytes(self.text)
        with mock.patch.dict(os.environ, {shop_dir.SOURCE_ENV: 'repo'}):
            self.assertEqual(lk.directory_section(self.root), dict(path=lk.REGISTRY, sha256=self.sha))


class PinnedFile(unittest.TestCase):
    def test_an_evaluation_run_reads_the_pinned_file_never_the_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'shops.json'
            path.write_text(json.dumps(DIRECTORY), encoding='utf-8')
            env = {shop_dir.FILE_ENV: str(path), shop_dir.SOURCE_ENV: 'database'}
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(shop_dir, 'ensure_current', side_effect=AssertionError('no database')):
                self.assertEqual([s.shop_id for s in shop_dir.load()], ['alpha', 'beta'])


if __name__ == '__main__':
    unittest.main()
