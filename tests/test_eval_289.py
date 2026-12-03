"""Offline tests for the #289 lock writer (eval/lock_289.py) and runner (eval/run_289.py).

No catalogue store, model provider or shop is contacted: the store, git and the catalog_store CLI are
replaced by fakes, and runs by a fake process that writes a report. The request and expectations files are
copied byte for byte into a temporary root so their published hashes still hold; their contents are never
parsed beyond request ids.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from eval import lock_289 as lk
from eval import run_289 as rn

REPO = Path(__file__).resolve().parents[1]
CANDIDATE = 'a' * 40


@dataclass
class Snap:
    run_id: str
    shop_id: str
    origin: str | None
    fetched_at: datetime | None
    fresh: bool
    row_count: int
    priced_count: int
    sha256: str


def shop_body(shop_id: str) -> bytes:
    return json.dumps(dict(shop_id=shop_id, origin=f'https://{shop_id}.example',
                           fetched_at='2026-11-29T03:00:00+00:00', rows=[dict(title='x', price='10')])).encode()


class FakeStore:
    def __init__(self, shops=('abed_tahan', 'technodel'), *, finished=True, test=False, read_at=None):
        self.bodies = {s: shop_body(s) for s in shops}
        self.finished, self.test = finished, test
        self.read_at = read_at or {}
        self.extra_runs, self.extra_snaps = [], {}

    def runs(self, limit=None):
        # run-3 was abandoned two days ago (unfinished); run-2 is a test run.
        abandoned = dict(run_id='run-3', test=False, finished_at=None,
                         started_at=datetime(2026, 11, 28, 1, tzinfo=timezone.utc))
        tested = dict(run_id='run-2', test=True, finished_at=datetime(2026, 11, 29, 6, tzinfo=timezone.utc))
        return [abandoned, *self.extra_runs, tested, self.run('run-1')][:limit]

    def run(self, run_id):
        if run_id != 'run-1':
            return None
        return dict(run_id=run_id, mode='daily', trigger='schedule', test=self.test, pinned=False,
                    started_at=datetime(2026, 11, 29, 3, tzinfo=timezone.utc),
                    finished_at=datetime(2026, 11, 29, 5, tzinfo=timezone.utc) if self.finished else None)

    def snapshots(self, *, run_id):
        if run_id in self.extra_snaps:
            return [Snap(run_id, s, None, datetime(2026, 11, 30, 5, tzinfo=timezone.utc), True, 1, 1, '0' * 64)
                    for s in self.extra_snaps[run_id]]
        return [Snap(run_id, s, None, self.read_at.get(s, datetime(2026, 11, 29, 3, tzinfo=timezone.utc)), True, 1,
                     1, hashlib.sha256(b).hexdigest()) for s, b in self.bodies.items()]


LIVE = ('abed_tahan', 'karizma', 'tech_zone', 'technodel')   # the live shops in make_root's directory


def full_store(**kw):
    return FakeStore(LIVE, **kw)


class FakeGit:
    """git answers for a clean checkout at HEAD, optionally one commit after the candidate."""

    def __init__(self, head=CANDIDATE, *, changed=(), dirty='', descends=True, lock_tracked=True, lock_dirty=''):
        self.head, self.changed, self.dirty = head, list(changed), dirty
        self.descends, self.lock_tracked, self.lock_dirty = descends, lock_tracked, lock_dirty

    def __call__(self, *args):
        if args[:2] == ('rev-parse', 'HEAD'):
            return 0, self.head
        if args[0] == 'merge-base':
            return (0 if self.descends else 1), ''
        if args[0] == 'diff':
            return 0, '\n'.join(self.changed)
        if args[0] == 'ls-files':
            return (0 if self.lock_tracked else 1), ''
        if args[0] == 'status':
            return 0, self.lock_dirty if args[-1] == lk.LOCK_PATH else self.dirty
        raise AssertionError(args)


class FakeCli:
    """The catalog_store CLI: records calls, answers eval-lock status, and fetch writes the store's files."""

    def __init__(self, *, status=0, info=None, store=None, fail=()):
        self.calls, self.status, self.store, self.fail = [], status, store, set(fail)
        self.info = info if info is not None else dict(active=status == 3, issue=289 if status == 3 else None,
                                                       catalog_run='run-1' if status == 3 else None, since=None)

    def __call__(self, *args):
        self.calls.append(args)
        name = args[0] if args[0] != 'eval-lock' else f'eval-lock {args[1]}'
        if name in self.fail:
            return subprocess.CompletedProcess(args, 1, '', f'{name} failed')
        if name == 'eval-lock status':
            return subprocess.CompletedProcess(args, self.status, json.dumps(self.info) + '\n', '')
        if name == 'fetch':
            folder = Path(args[1])
            folder.mkdir(parents=True, exist_ok=True)
            for shop, body in self.store.bodies.items():
                (folder / f'{shop}.json').write_bytes(body)
            (folder / '_snapshot.json').write_text('{}', encoding='utf-8')
        return subprocess.CompletedProcess(args, 0, '{}\n', '')

    def names(self):
        return [a[0] if a[0] != 'eval-lock' else f'eval-lock {a[1]}' for a in self.calls]


def make_root(tmp: Path) -> Path:
    """A repository-shaped folder with the real request and registry bytes and a synthetic model config."""
    for _, req, exp in lk.SETS:
        for rel in (req, exp):
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO / rel, tmp / rel)
    shutil.copyfile(REPO / lk.MANIFEST, tmp / lk.MANIFEST)
    (tmp / 'config').mkdir(exist_ok=True)
    registry = dict(shops=[dict(shop_id='abed_tahan', name='A', origin='https://abedtahan.com', platform='shopify'),
                           dict(shop_id='technodel', name='T', origin='https://technodel.net', platform='html'),
                           dict(shop_id='karizma', name='K', origin='https://karizma.example', platform='shopify'),
                           dict(shop_id='gamma', name='G', origin='https://gamma.example', platform='shopify',
                                trial=True),
                           dict(shop_id='tech_zone', name='Z', origin='https://techzone.example',
                                platform='woocommerce', nightly_refresh=False),
                           dict(shop_id='amhaz', name='X', origin='https://amhaz.example', platform='blocked',
                                enabled=False)])
    (tmp / lk.REGISTRY).write_text(json.dumps(registry), encoding='utf-8')
    (tmp / 'var').mkdir(exist_ok=True)
    inference = dict(effort='medium', pricing_checked_on='2026-11-28', data_collection='deny',
                     route=dict(model='openai/gpt-6.2-sol', provider='openai', rates=dict(input='2', output='10')))
    (tmp / 'var' / 'inference-sol62.json').write_text(json.dumps(dict(inference=inference)), encoding='utf-8')
    return tmp


def use_directory(case, root: Path) -> None:
    """The database directory as written for this process: the synthetic one under ``root`` (no database)."""
    from app.scout import shops
    case.enterContext(mock.patch.object(shops, 'ensure_current', return_value=root / 'config'))


class TempRoot(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = make_root(Path(self._tmp.name))
        use_directory(self, self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def lock(self, store=None, git=None):
        return lk.build_lock('run-1', store or FakeStore(), root=self.root, git=git or FakeGit(),
                             now=datetime(2026, 11, 30, 6, tzinfo=timezone.utc))


class HashTests(unittest.TestCase):
    def test_line_ends_do_not_change_the_hash_and_blob_matches_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            lf, crlf = Path(tmp, 'lf'), Path(tmp, 'crlf')
            lf.write_bytes(b'hello\n')
            crlf.write_bytes(b'hello\r\n')
            a, b = lk.file_hashes(lf), lk.file_hashes(crlf)
        self.assertEqual(a, b)
        self.assertEqual(a['git_blob'], 'ce013625030ba8dba906f756967f9e9ca394464a')   # git hash-object of "hello\n"
        self.assertEqual(a['sha256'], hashlib.sha256(b'hello\n').hexdigest())
        self.assertEqual(a['sha256_crlf'], hashlib.sha256(b'hello\r\n').hexdigest())

    def test_committed_files_match_the_hashes_published_on_281_and_302(self):
        self.assertEqual(lk.published_problems(lk.input_hashes(REPO)), [])

    def test_a_changed_file_is_reported(self):
        hashes = lk.input_hashes(REPO)
        path = f'{lk.REQUESTS_DIR}/holdout-10b.json'
        hashes[path] = dict(hashes[path], sha256='0' * 64, sha256_crlf='1' * 64)
        self.assertEqual(lk.published_problems(hashes), [f'{path}: does not match the hash published on #302'])


class OrderTests(unittest.TestCase):
    def test_designs_alternate_back_to_back_across_sets(self):
        order = lk.run_order([('eval-20', ['E01', 'E02', 'E03']), ('holdout-10', ['H01', 'H02'])])
        self.assertEqual([(o['n'], o['set'], o['id'], o['designs']) for o in order], [
            (1, 'eval-20', 'E01', ['A', 'C']), (2, 'eval-20', 'E02', ['C', 'A']), (3, 'eval-20', 'E03', ['A', 'C']),
            (4, 'holdout-10', 'H01', ['C', 'A']), (5, 'holdout-10', 'H02', ['A', 'C'])])

    def test_locked_order_is_eval_20_then_holdout_20(self):
        order = lk.locked_order(REPO)
        self.assertEqual(len(order), 40)
        self.assertEqual([o['id'] for o in order][:1] + [o['id'] for o in order][19:21] + [order[-1]['id']],
                         ['E01', 'E20', 'H01', 'H20'])
        self.assertEqual(sum(len(o['designs']) for o in order), 80)
        self.assertEqual(sum(o['designs'][0] == 'A' for o in order), 20)

    def test_plan_alternates_models_when_there_are_several(self):
        steps = rn.plan(lk.run_order([('s', ['D1', 'D2'])]), ['sol62', 'sonnet55'])
        self.assertEqual([(s['id'], s['model']) for s in steps],
                         [('D1', 'sol62'), ('D1', 'sonnet55'), ('D2', 'sonnet55'), ('D2', 'sol62')])


class LockWriterTests(TempRoot):
    def test_lock_pins_everything_the_issue_lists(self):
        lock = self.lock()
        self.assertEqual(lock['issue'], 289)
        self.assertEqual(lock['candidate_commit'], CANDIDATE)
        self.assertEqual(list(lock['models']), ['sol62'])
        self.assertEqual(lock['models']['sol62']['effort'], 'medium')
        self.assertEqual(list(lock['designs']), ['A', 'C'])
        self.assertEqual(set(lock['prompts']), {'agent', 'pipeline', 'terms'})
        self.assertEqual(len(lock['inputs']), 4)          # three request files and the holdout-20 manifest
        self.assertEqual(len(lock['expectations']), 3)
        self.assertEqual(lock['inputs'][f'{lk.REQUESTS_DIR}/holdout-10b.json']['sha256'],
                         'dbe30dbd16ec3b90461cc45c79cea66bc4e7c4ac285cc9ac0245f4e2466eebe6')
        self.assertEqual(lock['shop_directory']['sha256'], lk.file_hashes(self.root / lk.REGISTRY)['sha256'])
        self.assertEqual(lock['shops_live'], ['abed_tahan', 'karizma', 'tech_zone', 'technodel'])
        self.assertEqual(lock['shop_flags'],
                         dict(trial=['gamma'], nightly_refresh_off=['tech_zone'], disabled=['amhaz']))
        cat = lock['catalogue']
        self.assertEqual(cat['run_id'], 'run-1')
        self.assertEqual(cat['shops']['technodel']['sha256'], hashlib.sha256(shop_body('technodel')).hexdigest())
        self.assertEqual(cat['live_without_snapshot'], ['karizma', 'tech_zone'])
        self.assertEqual(cat['shops']['technodel']['age_hours_at_lock'], 27.0)
        self.assertEqual((cat['max_age_hours'], cat['search_max_age_hours']), (36.0, 44.0))
        self.assertEqual((lock['runs'], len(lock['order'])), (80, 40))
        self.assertEqual(lock['locked_at'], '2026-11-30T06:00:00+00:00')

    def test_unfinished_test_or_unknown_catalogue_runs_are_refused(self):
        for store in (FakeStore(finished=False), FakeStore(test=True)):
            with self.assertRaises(lk.LockError):
                self.lock(store)
        with self.assertRaises(lk.LockError):
            lk.build_lock('run-unknown', FakeStore(), root=self.root, git=FakeGit())

    def lock_for(self, run, store=None):
        return lk.build_lock(run, store or FakeStore(), root=self.root, git=FakeGit(),
                             now=datetime(2026, 11, 30, 6, tzinfo=timezone.utc))

    def test_latest_is_the_newest_finished_non_test_run_covering_the_live_shops(self):
        store = full_store()
        store.extra_runs = [dict(run_id='run-9', test=False, mode='catch-up',
                                 finished_at=datetime(2026, 11, 30, 5, tzinfo=timezone.utc))]
        store.extra_snaps = {'run-9': ['karizma']}             # a partial catch-up: 1 of 4 live shops
        self.assertEqual(lk.resolve_run(store, 'latest', list(LIVE)),
                         ('run-1', [dict(run_id='run-9', mode='catch-up', coverage=0.25)]))
        self.assertEqual(lk.resolve_run(store, 'run-7', list(LIVE)), ('run-7', []))
        cat = self.lock_for('latest', store)['catalogue']
        self.assertEqual((cat['run_id'], cat['coverage'], cat['selected_by']), ('run-1', 1.0, 'latest'))
        self.assertEqual(cat['skipped_partial_runs'][0]['run_id'], 'run-9')
        with self.assertRaises(lk.LockError):
            lk.resolve_run(FakeStore(), 'latest', list(LIVE))  # run-1 covers only 2 of 4

    def test_commit_lock_refuses_a_partial_run_or_a_catalogue_run_in_progress(self):
        busy = full_store()
        busy.extra_runs = [dict(run_id='run-8', test=False, finished_at=None,
                                started_at=datetime(2026, 11, 30, 5, tzinfo=timezone.utc))]
        for store in (FakeStore(), busy):
            cli = FakeCli()
            lock = self.lock(store)
            with self.subTest(runs=[r['run_id'] for r in store.extra_runs]), self.assertRaises(lk.LockError):
                lk.commit_lock(lock, root=self.root, git=FakeGit(), cli=cli)
            self.assertEqual(cli.calls, [])
            self.assertFalse((self.root / lk.LOCK_PATH).exists())
        self.assertEqual(self.lock(busy)['catalogue_runs_in_progress'], ['run-8'])
        self.assertEqual(self.lock(full_store())['catalogue_runs_in_progress'], [])

    def test_shops_near_the_age_limit_are_listed(self):
        def at(hours):
            return datetime(2026, 11, 30, 6, tzinfo=timezone.utc) - timedelta(hours=hours)
        store = FakeStore(('abed_tahan', 'technodel', 'tech_zone', 'gamma'),
                          read_at=dict(abed_tahan=at(10), technodel=at(40), tech_zone=at(50), gamma=at(60)))
        cat = self.lock_for('run-1', store)['catalogue']
        self.assertEqual(cat['fresh_only_by_window'], ['technodel'])
        self.assertEqual(cat['stale_at_lock'], ['tech_zone'])      # gamma is on trial, so not searched at all
        self.assertEqual(cat['snapshot_not_live'], ['gamma'])

    def test_effort_other_than_medium_is_refused(self):
        path = self.root / 'var' / 'inference-sol62.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        data['inference']['effort'] = 'high'
        path.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaises(lk.LockError):
            self.lock()

    def test_dry_run_prints_the_lock_and_has_no_side_effects(self):
        cli, out = FakeCli(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = lk.main(['--catalog-run', 'run-1'], store=FakeStore(), git=FakeGit(), cli=cli, root=self.root)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())['catalogue']['run_id'], 'run-1')
        self.assertEqual(cli.calls, [])
        self.assertFalse((self.root / lk.LOCK_PATH).exists())

    def test_commit_lock_pins_then_starts_the_eval_lock_then_writes(self):
        cli = FakeCli()
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = lk.main(['--catalog-run', 'run-1', '--commit-lock'], store=full_store(), git=FakeGit(), cli=cli,
                           root=self.root)
        self.assertEqual(code, 0)
        self.assertEqual(cli.names(), ['eval-lock status', 'pin', 'eval-lock start'])
        self.assertEqual(cli.calls[2], ('eval-lock', 'start', '--issue', '289', '--catalog-run', 'run-1'))
        self.assertEqual(json.loads((self.root / lk.LOCK_PATH).read_text(encoding='utf-8'))['issue'], 289)

    def test_commit_lock_refuses_an_active_lock_a_dirty_tree_or_a_failed_step(self):
        cases = [(FakeCli(status=3), FakeGit(), ['eval-lock status']),
                 (FakeCli(status=1), FakeGit(), ['eval-lock status']),
                 (FakeCli(), FakeGit(dirty=' M app/scout/agent.py'), []),
                 (FakeCli(fail={'pin'}), FakeGit(), ['eval-lock status', 'pin']),
                 (FakeCli(fail={'eval-lock start'}), FakeGit(), ['eval-lock status', 'pin', 'eval-lock start'])]
        for cli, git, calls in cases:
            with self.subTest(calls=calls, dirty=git.dirty), redirect_stdout(io.StringIO()), \
                    redirect_stderr(io.StringIO()):
                code = lk.main(['--catalog-run', 'run-1', '--commit-lock'], store=full_store(), git=git, cli=cli,
                               root=self.root)
                self.assertEqual(code, 1)
                self.assertEqual(cli.names(), calls)
                self.assertFalse((self.root / lk.LOCK_PATH).exists())


class CommitCheckTests(unittest.TestCase):
    lock = dict(candidate_commit=CANDIDATE)

    def test_the_locked_commit_or_a_lock_folder_only_descendant_passes(self):
        self.assertEqual(lk.commit_problems(self.lock, FakeGit()), [])
        self.assertEqual(lk.commit_problems(self.lock, FakeGit('b' * 40, changed=[lk.LOCK_PATH])), [])

    def test_other_changes_or_an_uncommitted_lock_are_refused(self):
        cases = [FakeGit('b' * 40, changed=[lk.LOCK_PATH, 'app/scout/agent.py']), FakeGit('b' * 40, descends=False),
                 FakeGit(lock_tracked=False), FakeGit(lock_dirty=' M ' + lk.LOCK_PATH),
                 FakeGit(dirty=' M config/scout-shops.json')]
        for git in cases:
            with self.subTest(head=git.head, changed=git.changed, dirty=git.dirty):
                self.assertNotEqual(lk.commit_problems(self.lock, git), [])


def fake_spawn(log):
    """Stands in for eval/run_scout.py: writes one report per design and prints its summary row."""
    def spawn(cmd, **kw):
        spawn.calls.append((cmd, (kw.get('env') or {}).get('TECHSCOUT_CATALOG_MAX_AGE_HOURS')))
        out = Path(cmd[cmd.index('--out') + 1])
        rid = cmd[cmd.index('--ids') + 1]
        designs = cmd[cmd.index('--arm') + 1:cmd.index('--gap')]
        log.append((rid, designs))
        lines = []
        for d in designs:
            folder = out / d if len(designs) > 1 else out
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f'{rid}.json').write_text(json.dumps(dict(status='offers', seconds=1.0,
                                                                spend=dict(settled_usd='0.01'))), encoding='utf-8')
            lines.append(json.dumps(dict(arm=d, id=rid, status='offers')))
        return subprocess.CompletedProcess(cmd, 0, '\n'.join(lines) + '\n', '')
    spawn.calls = []
    return spawn


class RunnerTests(TempRoot):
    def commit(self, lock):
        path = self.root / lk.LOCK_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(lock), encoding='utf-8')
        shutil.copyfile(self.root / lk.REGISTRY, self.root / lk.SHOPS_SNAPSHOT)   # exported with the lock

    def args(self, **kw):
        base = dict(models=['sol62'], designs=['A', 'C'], smoke=False, requests=None, ids=None, out=None, gap=0)
        return argparse.Namespace(**dict(base, **kw))

    def run_cmd(self, cli, git=None, spawn=None, **kw):
        log = []
        with redirect_stdout(io.StringIO()):
            code = rn.cmd_run(self.args(**kw), git=git or FakeGit(), cli=cli, spawn=spawn or fake_spawn(log),
                              sleep=lambda s: None, root=self.root)
        return code, log

    def test_refuses_without_a_lock_file(self):
        with self.assertRaises(rn.RunError):
            self.run_cmd(FakeCli(status=3))

    def test_refuses_when_the_eval_lock_is_not_active_or_pins_another_run(self):
        self.commit(self.lock())
        for cli in (FakeCli(status=0), FakeCli(status=3, info=dict(active=True, issue=289, catalog_run='run-2')),
                    FakeCli(status=3, info=dict(active=True, issue=300, catalog_run='run-1'))):
            with self.subTest(info=cli.info), self.assertRaises(rn.RunError):
                self.run_cmd(cli)
            self.assertNotIn('fetch', cli.names())

    def test_refuses_a_commit_or_file_that_does_not_match_the_lock(self):
        self.commit(self.lock())
        with self.assertRaises(rn.RunError):
            self.run_cmd(FakeCli(status=3), git=FakeGit('b' * 40, changed=['app/scout/agent.py']))
        (self.root / lk.SHOPS_SNAPSHOT).write_text('{"shops": []}', encoding='utf-8')
        with self.assertRaises(rn.RunError):
            self.run_cmd(FakeCli(status=3))

    def test_refuses_models_or_designs_other_than_the_locked_ones(self):
        self.commit(self.lock())
        with self.assertRaises(rn.RunError):
            self.run_cmd(FakeCli(status=3), designs=['A', 'B', 'C'])

    def test_full_run_fetches_the_pinned_snapshot_runs_80_in_order_and_ends_the_lock(self):
        store = FakeStore()
        self.commit(self.lock(store))
        old = self.root / lk.CATALOG_DIR
        old.mkdir(parents=True)
        (old / 'stale_shop.json').write_bytes(shop_body('stale_shop'))
        cli = FakeCli(status=3, store=store)
        code, log = self.run_cmd(cli)
        self.assertEqual(code, 0)
        self.assertEqual(cli.names(), ['eval-lock status', 'fetch', 'eval-lock end'])
        self.assertEqual(cli.calls[1][2:], ('--run', 'run-1'))
        self.assertEqual(sorted(p.name for p in old.glob('*.json')), ['_snapshot.json', 'abed_tahan.json', 'technodel.json'])
        self.assertEqual(len(list(self.root.glob('var/scout-catalog.before-289-*/stale_shop.json'))), 1)
        self.assertEqual(len(log), 40)
        self.assertEqual(log[:3], [('E01', ['A', 'C']), ('E02', ['C', 'A']), ('E03', ['A', 'C'])])
        self.assertEqual(log[20][0], 'H01')
        out = self.root / rn.OUT
        self.assertEqual(len(list(out.glob('sol62/*/*.json'))), 80)
        rows = [json.loads(line) for line in (out / 'rows.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertEqual((len(rows), rows[0]['request_order'], rows[0]['set']), (80, 1, 'eval-20'))

    def test_scored_runs_pass_the_pinned_run_and_the_window_age_limit_smoke_does_not(self):
        store = FakeStore()
        self.commit(self.lock(store))
        spawn = fake_spawn([])
        self.run_cmd(FakeCli(status=3, store=store), spawn=spawn)
        cmd, age = spawn.calls[0]
        self.assertEqual(cmd[cmd.index('--catalog-run') + 1], 'run-1')
        self.assertEqual(age, '44.0')
        dev = self.root / 'acceptance/scout/requests/development.json'
        dev.write_text(json.dumps(dict(requests=[dict(id='D08', text='y')])), encoding='utf-8')
        spawn = fake_spawn([])
        self.run_cmd(FakeCli(), spawn=spawn, smoke=True, requests='acceptance/scout/requests/development.json')
        cmd, age = spawn.calls[0]
        self.assertNotIn('--catalog-run', cmd)
        self.assertIsNone(age)

    def test_fetch_alone_checks_the_lock_and_places_the_snapshot_so_run_does_not_fetch_again(self):
        store = FakeStore()
        self.commit(self.lock(store))
        cli = FakeCli(status=3, store=store)
        with redirect_stdout(io.StringIO()):
            rn.cmd_fetch(self.args(), git=FakeGit(), cli=cli, root=self.root)
        self.assertEqual(cli.names(), ['eval-lock status', 'fetch'])
        cli = FakeCli(status=3, store=store)
        self.assertEqual(self.run_cmd(cli)[0], 0)
        self.assertEqual(cli.names(), ['eval-lock status', 'eval-lock end'])
        with self.assertRaises(rn.RunError):
            rn.cmd_fetch(self.args(), git=FakeGit(), cli=FakeCli(status=0), root=self.root)

    def test_a_failed_run_leaves_the_lock_active_and_a_rerun_resumes_only_what_is_missing(self):
        store = FakeStore()
        self.commit(self.lock(store))
        log, good = [], fake_spawn([])

        def flaky(cmd, **kw):
            rid = cmd[cmd.index('--ids') + 1]
            if rid == 'E05':
                log.append(rid)
                return subprocess.CompletedProcess(cmd, 1, '', 'boom')
            return good(cmd, **kw)

        cli = FakeCli(status=3, store=store)
        code, _ = self.run_cmd(cli, spawn=flaky)
        self.assertEqual(code, 1)
        self.assertNotIn('eval-lock end', cli.names())
        self.assertEqual(log, ['E05'])
        self.assertTrue((self.root / rn.OUT / 'logs' / '05-E05-sol62.stderr.txt').exists())
        # Second attempt: the snapshot is already in place, and only E05's two designs run.
        cli = FakeCli(status=3, store=store)
        code, log = self.run_cmd(cli)
        self.assertEqual(code, 0)
        self.assertEqual(cli.names(), ['eval-lock status', 'eval-lock end'])
        self.assertEqual(log, [('E05', ['A', 'C'])])

    def test_a_resumed_single_design_lands_in_its_design_folder(self):
        store = FakeStore()
        self.commit(self.lock(store))
        out = self.root / rn.OUT
        for o in lk.locked_order(self.root):
            for d in o['designs']:
                if (o['id'], d) != ('H07', 'C'):
                    rn.report_path(out, 'sol62', d, o['id']).parent.mkdir(parents=True, exist_ok=True)
                    rn.report_path(out, 'sol62', d, o['id']).write_text('{}', encoding='utf-8')
        code, log = self.run_cmd(FakeCli(status=3, store=store))
        self.assertEqual((code, log), (0, [('H07', ['C'])]))
        self.assertTrue(rn.report_path(out, 'sol62', 'C', 'H07').exists())

    def test_smoke_skips_the_lock_and_never_runs_scored_requests(self):
        dev = self.root / 'acceptance/scout/requests/development.json'
        dev.write_text(json.dumps(dict(requests=[dict(id='D07', text='x'), dict(id='D08', text='y')])),
                       encoding='utf-8')
        cli = FakeCli()
        code, log = self.run_cmd(cli, smoke=True, requests='acceptance/scout/requests/development.json', ids=['D08'])
        self.assertEqual((code, log, cli.calls), (0, [('D08', ['A', 'C'])], []))
        self.assertEqual(len(list((self.root / rn.SMOKE_OUT).glob('sol62/*/D08.json'))), 2)
        for name in ('eval-20.json', 'holdout-10.json', 'holdout-10b-expectations.json', 'holdout-20.json'):
            with self.subTest(name=name), self.assertRaises(rn.RunError):
                self.run_cmd(cli, smoke=True, requests=f'acceptance/scout/requests/{name}')
        with self.assertRaises(rn.RunError):
            self.run_cmd(cli, smoke=True, requests='acceptance/scout/requests/development.json', out=rn.OUT)


class RecordsTests(TempRoot):
    def setUp(self):
        super().setUp()
        dev = self.root / 'acceptance/scout/requests/development.json'
        dev.write_text(json.dumps(dict(requests=[dict(id='D08', text='y')])), encoding='utf-8')
        src = self.root / rn.SMOKE_OUT
        for d in ('A', 'C'):
            rn.report_path(src, 'sol62', d, 'D08').parent.mkdir(parents=True, exist_ok=True)
            rn.report_path(src, 'sol62', d, 'D08').write_text(json.dumps(dict(status='offers', message='ok')),
                                                              encoding='utf-8')

    def args(self, **kw):
        base = dict(models=['sol62'], designs=['A', 'C'], smoke=True, requests=None, ids=['D08'],
                    src=rn.SMOKE_OUT, dest='out-records', allow_partial=False)
        return argparse.Namespace(**dict(base, **kw))

    def test_records_are_compressed_reproducibly_by_design_then_request(self):
        with redirect_stdout(io.StringIO()):
            rn.cmd_records(self.args(), root=self.root, environ={})
        first = (self.root / 'out-records' / 'sol62.jsonl.gz').read_bytes()
        with redirect_stdout(io.StringIO()):
            rn.cmd_records(self.args(), root=self.root, environ={})
        self.assertEqual(first, (self.root / 'out-records' / 'sol62.jsonl.gz').read_bytes())
        lines = [json.loads(x) for x in gzip.decompress(first).decode().splitlines()]
        self.assertEqual([(x['model'], x['arm'], x['id'], x['set']) for x in lines],
                         [('sol62', 'A', 'D08', 'smoke'), ('sol62', 'C', 'D08', 'smoke')])
        self.assertEqual(lines[0]['record']['message'], 'ok')

    def test_a_secret_in_a_record_stops_the_copy(self):
        path = rn.report_path(self.root / rn.SMOKE_OUT, 'sol62', 'C', 'D08')
        path.write_text(json.dumps(dict(message='key s3cr3t-value-123456')), encoding='utf-8')
        with self.assertRaises(rn.RunError) as caught:
            rn.cmd_records(self.args(), root=self.root, environ={'OPENROUTER_API_KEY': 's3cr3t-value-123456'})
        self.assertNotIn('s3cr3t', str(caught.exception))
        self.assertFalse((self.root / 'out-records' / 'sol62.jsonl.gz').exists())

    def test_sk_inside_a_url_slug_is_not_a_secret(self):
        tail = 'samsung-t7-portable-ssd-1tb-usb'   # 20+ slug characters after "sk-"
        for text in (f'https://shop.example/products/hard-disk-{tail}', f'desk-{tail}', f'Disk-{tail}',
                     f'x9sk-{tail}'):
            self.assertEqual(rn.scan(text, {}), [], text)

    def test_a_key_shaped_sk_value_is_still_flagged(self):
        key = 'sk-' + 'or-v1-' + 'a1B2c3D4' * 4
        for text in (key, f'"{key}"', f"'{key}'", f'token {key}', f'OPENROUTER_API_KEY={key}', f'/{key}',
                     f'-{key}'):
            self.assertTrue(rn.scan(text, {}), text)

    def test_an_environment_secret_is_flagged_even_inside_a_slug(self):
        secret = 'disk-' + 'z9Y8x7W6' * 3
        hits = rn.scan(f'https://shop.example/products/hard-{secret}', {'OPENROUTER_API_KEY': secret})
        self.assertEqual(hits, ['OPENROUTER_API_KEY'])

    def test_a_url_slug_with_sk_does_not_stop_the_copy(self):
        path = rn.report_path(self.root / rn.SMOKE_OUT, 'sol62', 'A', 'D08')
        path.write_text(json.dumps(dict(url='https://shop.example/p/hard-disk-samsung-t7-portable-ssd-1tb')),
                        encoding='utf-8')
        with redirect_stdout(io.StringIO()):
            rn.cmd_records(self.args(), root=self.root, environ={})
        self.assertTrue((self.root / 'out-records' / 'sol62.jsonl.gz').exists())

    def test_smoke_records_never_go_to_the_scored_folder_and_missing_runs_need_allow_partial(self):
        with self.assertRaises(rn.RunError):
            rn.cmd_records(self.args(dest=rn.RECORDS), root=self.root, environ={})
        rn.report_path(self.root / rn.SMOKE_OUT, 'sol62', 'C', 'D08').unlink()
        with self.assertRaises(rn.RunError):
            rn.cmd_records(self.args(), root=self.root, environ={})
        with redirect_stdout(io.StringIO()):
            rn.cmd_records(self.args(allow_partial=True), root=self.root, environ={})


if __name__ == '__main__':
    unittest.main()
