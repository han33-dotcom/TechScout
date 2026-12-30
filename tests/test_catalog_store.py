"""The catalogue store and its health alerts, offline: SQLite, synthetic shop files, a fake GitHub."""
from datetime import datetime, timedelta, timezone
import contextlib
import gzip
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from sqlalchemy import text, update

from app.catalogue import health
from app.catalogue import store as cs
from app.shops.directory import Shop

T0 = datetime(2026, 11, 20, 1, 0, tzinfo=timezone.utc)   # 03:00 Beirut


def shop_file(folder: Path, shop_id: str, rows: int, priced: int, fetched: datetime = T0) -> Path:
    data = [dict(shop_id=shop_id, title=f'Item {i}', url=f'https://{shop_id}.test/p/{i}',
                 price_min=f'{100 + i}.50' if i < priced else None) for i in range(rows)]
    path = folder / f'{shop_id}.json'
    path.write_text(json.dumps(dict(shop_id=shop_id, origin=f'https://{shop_id}.test', fetched_at=fetched.isoformat(),
                                    mode='daily', rows=data), ensure_ascii=False), encoding='utf-8')
    return path


class FakeGitHub:
    def __init__(self, issue=7):
        self.issue = issue
        self.posted: list[tuple[int, str]] = []

    def find_issue(self, label):
        assert label == 'catalogue-health'
        return self.issue

    def comments(self, issue, since):
        return [body for n, body in self.posted if n == issue]

    def comment(self, issue, body):
        self.posted.append((issue, body))


class StoreCase(unittest.TestCase):
    url = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.store = cs.CatalogStore(self.url or f'sqlite:///{self.dir / "catalog.db"}')
        self.store.create()
        self.store.create()   # idempotent

    def tearDown(self):
        if self.store.engine.dialect.name == 'postgresql':
            cs.metadata.drop_all(self.store.engine)
        self.store.engine.dispose()
        self.tmp.cleanup()

    def folder(self, name='in') -> Path:
        path = self.dir / name
        path.mkdir(exist_ok=True)
        return path

    def daily(self, when: datetime, shops: dict[str, tuple[int, int]], status=None, trigger='schedule',
              minutes=40) -> str:
        folder = self.folder(f'run-{when:%Y%m%d%H%M}')
        for shop_id, (rows, priced) in shops.items():
            shop_file(folder, shop_id, rows, priced, when)
        status = status or {}
        report = {s: dict(status=status.get(s, 'ok'), rows=r, priced=p) for s, (r, p) in shops.items()}
        run_id = self.store.begin(mode='daily', trigger=trigger, now=when)
        self.store.publish(folder, report=report, run_id=run_id, now=when + timedelta(minutes=minutes))
        return run_id


class PublishFetch(StoreCase):
    def test_round_trip_is_byte_identical_and_recorded(self):
        src = self.folder()
        a = shop_file(src, 'alpha', 5, 3)
        shop_file(src, 'beta', 2, 2)
        (src / '_snapshot.json').write_text('{}', encoding='utf-8')   # not a shop file
        report = self.dir / 'report.jsonl'
        report.write_text('\n'.join([json.dumps(dict(shop_id='alpha', status='ok', rows=5, priced=3, seconds=1.0)),
                                     'progress text', json.dumps(dict(shop_id='beta', status='rate_limited',
                                                                      reason='429 on robots.txt')),
                                     json.dumps(dict(shop_id='gamma', status='failed', error='TIMEOUT'))]),
                          encoding='utf-8')
        entries, errors = cs.read_report(report)
        result = self.store.publish(src, report=entries, report_errors=errors, now=T0)
        self.assertEqual(result['published'], 2)
        self.assertEqual(result['fresh'], 1)
        self.assertEqual((result['rows'], result['priced']), (7, 5))
        run = self.store.run(result['run_id'])
        self.assertIsNotNone(run['finished_at'])
        self.assertEqual(run['shops']['gamma'], dict(status='failed', error='TIMEOUT', published=False))
        self.assertEqual(run['shops']['beta']['status'], 'rate_limited')
        self.assertTrue(run['shops']['beta']['published'])
        self.assertEqual(run['errors'], ['report line 2 is not JSON'])
        self.assertEqual(run['started_at'].tzinfo, timezone.utc)

        out = self.folder('out')
        fetched = self.store.fetch(out)
        self.assertEqual(fetched['shops'], 2)
        self.assertEqual((out / 'alpha.json').read_bytes(), a.read_bytes())
        manifest = json.loads((out / '_snapshot.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['shops']['alpha']['run_id'], result['run_id'])
        self.assertFalse(manifest['shops']['beta']['fresh'])
        self.assertEqual(manifest['shops']['alpha']['sha256'], cs.read_shop_file(a).sha256)

    def test_fetch_takes_each_shops_newest_snapshot_and_skips_test_runs(self):
        first = self.daily(T0, {'alpha': (4, 4), 'beta': (3, 3)})
        second = self.daily(T0 + timedelta(days=1), {'alpha': (6, 6)})
        test_folder = self.folder('test')
        shop_file(test_folder, 'alpha', 1, 1)
        self.store.publish(test_folder, test=True, now=T0 + timedelta(days=2))
        out = self.folder('out')
        self.store.fetch(out)
        manifest = json.loads((out / '_snapshot.json').read_text(encoding='utf-8'))['shops']
        self.assertEqual(manifest['alpha']['run_id'], second)
        self.assertEqual(manifest['alpha']['rows'], 6)
        self.assertEqual(manifest['beta']['run_id'], first)
        pinned = self.folder('pinned')
        self.store.fetch(pinned, run_id=first)
        self.assertEqual(len(json.loads((pinned / 'alpha.json').read_text(encoding='utf-8'))['rows']), 4)

    def test_fetch_retries_a_briefly_locked_file_and_cleans_up_when_it_stays_locked(self):   # #345
        self.daily(T0, {'alpha': (3, 3)})
        real, attempts = os.replace, []

        def locked(n):
            def replace(src, dst):
                attempts.append(dst)
                if n is None or len(attempts) <= n:
                    raise PermissionError(13, 'Access is denied')
                return real(src, dst)
            return mock.patch.object(os, 'replace', side_effect=replace)

        out = self.folder('out')
        with mock.patch('time.sleep'), locked(2):
            self.store.fetch(out)
        self.assertEqual(len(attempts), 3)
        self.assertEqual(sorted(p.name for p in out.iterdir()), ['_snapshot.json', 'alpha.json'])
        attempts.clear()
        stuck = self.folder('stuck')
        with mock.patch('time.sleep'), locked(None), self.assertRaises(PermissionError):
            self.store.fetch(stuck)
        self.assertEqual(list(stuck.iterdir()), [])

    def test_fetch_refuses_a_snapshot_that_does_not_match_its_hash(self):
        run_id = self.daily(T0, {'alpha': (3, 3)})
        with self.store.engine.begin() as db:
            db.execute(update(cs.SNAPS).where(cs.SNAPS.c.run_id == run_id)
                       .values(data=gzip.compress(b'{"shop_id": "alpha", "rows": []}')))
        out = self.folder('out')
        with self.assertRaises(cs.StoreError):
            self.store.fetch(out)
        self.assertFalse((out / 'alpha.json').exists())

    def test_priced_follows_the_price_key_of_the_h3a_contract(self):
        rows = [dict(price='10.00', price_min='10.00'), dict(price=None, price_min='5.00'), dict(price_min='3.00'),
                dict(price_min=None), dict(price=''), 'junk']
        self.assertEqual(cs.count_rows(rows), (6, 2))

    def test_a_finished_run_cannot_be_published_twice(self):
        run_id = self.daily(T0, {'alpha': (1, 1)})
        with self.assertRaises(cs.StoreError):
            self.store.publish(self.folder(), run_id=run_id)

    def test_a_file_named_for_another_shop_is_an_error_not_a_snapshot(self):
        src = self.folder()
        shop_file(src, 'alpha', 2, 2).rename(src / 'beta.json')
        result = self.store.publish(src, report={}, now=T0)
        self.assertEqual(result['published'], 0)
        self.assertEqual(self.store.run(result['run_id'])['errors'], ['beta.json: ValueError'])


class Retention(StoreCase):
    def test_prune_keeps_recent_pinned_and_newest_per_shop(self):
        old = self.daily(T0 - timedelta(days=10), {'alpha': (1, 1), 'beta': (1, 1)})
        pinned = self.daily(T0 - timedelta(days=9), {'alpha': (2, 2)})
        only_beta_older = self.daily(T0 - timedelta(days=8), {'gamma': (1, 1)})
        recent = self.daily(T0, {'alpha': (3, 3)})
        self.store.pin(pinned, 'eval lock 289')
        result = self.store.prune(now=T0 + timedelta(hours=1))
        remaining = {r['run_id'] for r in self.store.runs()}
        # "old" still holds beta's newest snapshot; gamma's only snapshot is in its run.
        self.assertEqual(remaining, {old, pinned, only_beta_older, recent})
        self.assertEqual(result['runs_deleted'], 0)
        later = self.daily(T0 + timedelta(days=1), {'beta': (1, 1), 'gamma': (1, 1)})
        self.store.prune(now=T0 + timedelta(days=1, hours=1))
        self.assertEqual({r['run_id'] for r in self.store.runs()}, {pinned, recent, later})
        self.assertEqual(self.store.run(pinned)['pin_note'], 'eval lock 289')
        self.store.pin(pinned, pinned=False)
        self.store.prune(now=T0 + timedelta(days=1, hours=1))
        self.assertIsNone(self.store.run(pinned))

    def test_only_test_runs_can_be_discarded(self):
        real = self.daily(T0, {'alpha': (1, 1)})
        with self.assertRaises(cs.StoreError):
            self.store.discard(real)
        folder = self.folder('test')
        shop_file(folder, 'alpha', 1, 1)
        test_run = self.store.publish(folder, test=True)['run_id']
        self.store.discard(test_run)
        self.assertIsNone(self.store.run(test_run))
        self.assertEqual(self.store.snapshots(run_id=test_run), [])
        with self.assertRaises(cs.StoreError):
            self.store.pin('nope')

    def test_abandon_closes_an_unfinished_run_that_published_nothing(self):
        dead = self.store.begin(mode='catch-up', trigger='manual', now=T0)
        result = self.store.abandon(dead, '  abandoned: process killed\n when the PC went off ',
                                    now=T0 + timedelta(hours=2))
        self.assertEqual(result['abandoned'], dead)
        run = self.store.run(dead)
        self.assertEqual(run['finished_at'], T0 + timedelta(hours=2))
        self.assertEqual(run['errors'], ['abandoned: process killed when the PC went off'])
        self.assertTrue(cs.is_abandoned(run))
        self.assertEqual(self.store.snapshots(run_id=dead), [])
        self.assertFalse(run['pinned'])
        with self.assertRaises(cs.StoreError):   # once only
            self.store.abandon(dead, 'again')
        with self.assertRaises(cs.StoreError):   # never the run an evaluation locks
            self.store.lock_start(289, dead)
        self.assertIsNone(self.store.active_lock())

    def test_abandon_refuses_published_pinned_test_unknown_and_reasonless_runs(self):
        published = self.daily(T0, {'alpha': (1, 1)})
        with self.assertRaises(cs.StoreError):
            self.store.abandon(published, 'finished already')
        pinned = self.store.begin(mode='daily', trigger='manual', now=T0)
        self.store.pin(pinned, 'kept')
        with self.assertRaises(cs.StoreError):
            self.store.abandon(pinned, 'pinned')
        test_run = self.store.begin(mode='daily', trigger='manual', test=True, now=T0)
        with self.assertRaises(cs.StoreError):
            self.store.abandon(test_run, 'a test')
        with self.assertRaises(cs.StoreError):
            self.store.abandon('nope', 'unknown')
        open_run = self.store.begin(mode='daily', trigger='manual', now=T0)
        with self.assertRaises(cs.StoreError):
            self.store.abandon(open_run, '   ')
        for run_id in (pinned, test_run, open_run):
            self.assertIsNone(self.store.run(run_id)['finished_at'])

    def test_abandon_refuses_a_run_with_snapshots(self):
        run_id = self.store.begin(mode='daily', trigger='manual', now=T0)
        when = T0 + timedelta(minutes=5)
        shop_file(self.folder('partial'), 'alpha', 1, 1, when)
        with self.store.engine.begin() as db:   # a snapshot row without the run's finish: a publish cut short
            db.execute(cs.SNAPS.insert().values(run_id=run_id, shop_id='alpha', origin='https://alpha.test',
                                                fetched_at=when, fresh=True, row_count=1, priced_count=1,
                                                sha256='0' * 64, size=1, data=b'x'))
        with self.assertRaises(cs.StoreError):
            self.store.abandon(run_id, 'published something')
        self.assertIsNone(self.store.run(run_id)['finished_at'])

    def test_abandon_command_line(self):
        dead = self.store.begin(mode='catch-up', trigger='manual', now=T0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cs.main(['abandon', dead, '--reason', 'killed'], store=self.store), 0)
        self.assertEqual(json.loads(out.getvalue())['abandoned'], dead)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(cs.main(['abandon', dead, '--reason', 'killed'], store=self.store), 1)
        self.assertIn('already finished', err.getvalue())


class HealthChecks(StoreCase):
    def history(self, days=7, shops=None):
        shops = shops or {'alpha': (100, 90), 'beta': (50, 50)}
        for d in range(days, 0, -1):
            self.daily(T0 - timedelta(days=d), shops)

    def test_a_healthy_run_has_no_alerts(self):
        self.history()
        run_id = self.daily(T0, {'alpha': (98, 88), 'beta': (50, 49)})
        self.assertEqual(health.check_run(self.store, run_id), [])

    def test_row_count_priced_share_and_read_status(self):
        self.history()
        run_id = self.daily(T0, {'alpha': (62, 62), 'beta': (60, 36), 'gamma': (3, 3)},   # alpha: 62 of 90 priced
                            status={'gamma': 'rate_limited'})
        alerts = {(a.shop_id, a.check): a for a in health.check_run(self.store, run_id)}
        self.assertEqual(set(alerts), {('alpha', 'row_count'), ('beta', 'priced_share'), ('gamma', 'read_status')})
        self.assertEqual(alerts['alpha', 'row_count'].value, 62)
        self.assertEqual(alerts['beta', 'priced_share'].value, 60.0)
        self.assertEqual(alerts['gamma', 'read_status'].value, 'rate_limited')
        line = json.loads(alerts['alpha', 'row_count'].line())
        self.assertEqual(line, dict(shop_id='alpha', check='row_count', value=62, run_id=run_id))

    def test_exactly_seventy_percent_and_twenty_points_do_not_alert(self):
        self.history()
        run_id = self.daily(T0, {'alpha': (90, 63), 'beta': (50, 39)})   # alpha: 70% priced, 20 points; beta: 22 points
        alerts = health.check_run(self.store, run_id)
        self.assertEqual([(a.shop_id, a.check) for a in alerts], [('beta', 'priced_share')])
        run_id = self.daily(T0 + timedelta(hours=1), {'beta': (50, 41)}, trigger='manual')
        self.assertEqual(health.check_run(self.store, run_id), [])

    def test_a_failed_shop_is_not_also_judged_on_its_old_file(self):
        self.history()
        run_id = self.daily(T0, {'alpha': (10, 1)}, status={'alpha': 'failed'})
        alerts = health.check_run(self.store, run_id)
        self.assertEqual([(a.shop_id, a.check, a.value) for a in alerts], [('alpha', 'read_status', 'failed')])

    def test_a_shop_skipped_by_the_nightly_run_carries_over_without_alerts(self):   # #363
        self.history(shops={'alpha': (100, 90), 'walled': (3768, 2513)})
        read_at = T0 - timedelta(days=1)
        folder = self.folder('tonight')
        shop_file(folder, 'alpha', 99, 90, T0)
        carried = shop_file(folder, 'walled', 3768, 2513, read_at)   # the last published file, as fetched
        body = carried.read_bytes()
        report = dict(alpha=dict(status='ok', rows=99, priced=90),
                      walled=dict(status='skipped', reason='nightly refresh is off', rows=None, priced=None))
        run_id = self.store.begin(mode='daily', trigger='schedule', now=T0)
        self.store.publish(folder, report=report, run_id=run_id, now=T0 + timedelta(minutes=40))
        self.assertEqual(health.check_run(self.store, run_id), [])
        [snap] = self.store.snapshots(run_id=run_id, shop_id='walled', with_data=True)
        self.assertFalse(snap.fresh)
        self.assertEqual(snap.fetched_at, read_at)   # never newer than its read time
        self.assertEqual(snap.body, body)
        self.assertEqual(self.store.run(run_id)['shops']['walled']['status'], 'skipped')
        out = self.folder('out')
        self.store.fetch(out)
        manifest = json.loads((out / cs.MANIFEST).read_text(encoding='utf-8'))
        self.assertEqual(manifest['shops']['walled']['fetched_at'], read_at.isoformat())

    def test_unpriced_rows_dropping_with_steady_priced_rows_is_no_alert(self):   # #375, after #356
        self.history(shops={'compuline': (974, 360), 'itworks': (4215, 2700), 'mediatech': (5614, 2143),
                            'sbeity': (2098, 1040)})
        run_id = self.daily(T0, {'compuline': (378, 378), 'itworks': (2905, 2905), 'mediatech': (2143, 2143),
                                 'sbeity': (1040, 1040)})
        self.assertEqual(health.check_run(self.store, run_id), [])

    def test_a_real_drop_in_priced_rows_still_alerts(self):
        self.history(shops={'mediatech': (5614, 2143), 'sbeity': (1040, 1040)})
        run_id = self.daily(T0, {'mediatech': (1400, 1400), 'sbeity': (2098, 700)})   # more rows, fewer priced
        alerts = {(a.shop_id, a.check): a for a in health.check_run(self.store, run_id)}
        self.assertEqual(set(alerts), {('mediatech', 'row_count'), ('sbeity', 'row_count'), ('sbeity', 'priced_share')})
        self.assertEqual(alerts['mediatech', 'row_count'].value, 1400)
        self.assertEqual(alerts['sbeity', 'row_count'].value, 700)
        self.assertIn('1400 priced rows (1400 rows in all) against a 7-day median of 2143 priced rows',
                      alerts['mediatech', 'row_count'].detail)
        self.assertEqual(json.loads(alerts['mediatech', 'row_count'].line()),
                         dict(shop_id='mediatech', check='row_count', value=1400, run_id=run_id))

    def test_budget_stopped_and_skipped_reads_raise_no_size_alert(self):
        self.history(shops={'alpha': (100, 90), 'beta': (50, 50), 'walled': (3768, 2513), 'gamma': (80, 80)})
        run_id = self.daily(T0, {'alpha': (12, 3), 'beta': (5, 0), 'walled': (40, 1), 'gamma': (80, 80)},
                            status={'alpha': 'budget', 'beta': 'stopped', 'walled': 'skipped'})
        with mock.patch('app.catalogue.budget.daily_cap', return_value=1000):
            alerts = health.check_run(self.store, run_id)
        # stopped is a read_status alert; budget cuts are one named budget alert (#538); skipped (nightly_refresh
        # false, #364) is none
        self.assertEqual([(a.shop_id, a.check, a.value) for a in alerts],
                         [('beta', 'read_status', 'stopped'), (None, 'budget', 1)])

    def test_history_older_than_seven_days_is_not_the_baseline(self):
        self.daily(T0 - timedelta(days=8), {'alpha': (1000, 1000)})
        self.daily(T0 - timedelta(days=1), {'alpha': (100, 100)})
        run_id = self.daily(T0, {'alpha': (90, 90)})
        self.assertEqual(health.check_run(self.store, run_id), [])

    def test_no_report_is_one_run_alert(self):
        folder = self.folder()
        shop_file(folder, 'alpha', 1, 1)
        run_id = self.store.publish(folder, report={}, report_errors=['no refresh report'], now=T0)['run_id']
        alerts = health.check_run(self.store, run_id)
        self.assertEqual([(a.shop_id, a.check, a.value) for a in alerts], [(None, 'read_status', 'no report')])

    def directory(self, *ids, **flags):
        """Synthetic shop directory entries: flags = {shop_id: dict(enabled=..., nightly_refresh=..., trial=...)}."""
        return [Shop(i, i.title(), f'https://{i}.test', provenance='test', **flags.get(i, {})) for i in ids]

    def killed_run(self, shops, report, missing_file=()):
        """A run whose refresh was killed: files for ``shops`` (except ``missing_file``), report lines for
        ``report`` only, published as catalog.yml does with ``if: always()``."""
        folder = self.folder('killed')
        for shop_id in shops:
            if shop_id not in missing_file:
                shop_file(folder, shop_id, 10, 10, T0)
        run_id = self.store.begin(mode='daily', trigger='schedule', now=T0)
        self.store.publish(folder, report={s: dict(status=st, rows=10, priced=10) for s, st in report.items()},
                           run_id=run_id, now=T0 + timedelta(minutes=40))
        return run_id

    def test_a_shop_killed_mid_refresh_is_a_read_status_alert(self):   # #408, failure matrix V2b
        run_id = self.killed_run(['alpha', 'beta'], {'alpha': 'ok'})
        self.assertEqual(self.store.run(run_id)['shops']['beta']['status'], 'not in report')
        for directory in (None, self.directory('alpha', 'beta')):
            alerts = health.check_run(self.store, run_id, directory=directory)
            self.assertEqual([(a.shop_id, a.check, a.value) for a in alerts],
                             [('beta', 'read_status', 'not in report')])
            self.assertEqual(json.loads(alerts[0].line()),
                             dict(shop_id='beta', check='read_status', value='not in report', run_id=run_id))
            self.assertIn('killed or cut short', alerts[0].detail)
            self.assertIn('not fresh', alerts[0].detail)

    def test_a_live_shop_with_no_file_and_no_report_line_alerts(self):
        # killed before its first save, with no earlier snapshot to carry: the run has no entry for it at all
        run_id = self.killed_run(['alpha', 'fresh_shop'], {'alpha': 'ok'}, missing_file={'fresh_shop'})
        self.assertNotIn('fresh_shop', self.store.run(run_id)['shops'])
        self.assertEqual(health.check_run(self.store, run_id), [])   # without the directory it cannot be known
        alerts = health.check_run(self.store, run_id, directory=self.directory('alpha', 'fresh_shop'))
        self.assertEqual([(a.shop_id, a.check, a.value) for a in alerts],
                         [('fresh_shop', 'read_status', 'not in report')])
        self.assertIn('published no file', alerts[0].detail)

    def test_shops_the_nightly_run_does_not_read_raise_no_unreported_alert(self):
        # nightly_refresh false and disabled shops carry a file but no report line if the refresh died before
        # writing their "skipped" line; a shop no longer in the directory carries its last file. None alerts.
        # A trial shop is read nightly, so it does alert.
        run_id = self.killed_run(['alpha', 'walled', 'off', 'retired', 'newbie'], {'alpha': 'ok'})
        directory = self.directory('alpha', 'walled', 'off', 'newbie', 'never_read',
                                   walled=dict(nightly_refresh=False), off=dict(enabled=False),
                                   never_read=dict(enabled=False), newbie=dict(trial=True))
        alerts = health.check_run(self.store, run_id, directory=directory)
        self.assertEqual([(a.shop_id, a.check, a.value) for a in alerts],
                         [('newbie', 'read_status', 'not in report')])

    def test_budget_and_lock_stops_keep_their_own_status(self):
        # a budget or evaluation-lock stop writes its own report line: never "not in report"
        run_id = self.killed_run(['alpha', 'beta', 'gamma'], {'alpha': 'ok', 'beta': 'budget', 'gamma': 'stopped'})
        with mock.patch('app.catalogue.budget.daily_cap', return_value=1000):
            alerts = health.check_run(self.store, run_id, directory=self.directory('alpha', 'beta', 'gamma'))
        self.assertEqual([(a.shop_id, a.check, a.value) for a in alerts],
                         [('gamma', 'read_status', 'stopped'), (None, 'budget', 1)])
        self.assertIn('`beta`', alerts[-1].detail)   # the budget alert names the shops cut off

    def test_no_report_at_all_stays_one_run_alert(self):
        run_id = self.killed_run(['alpha', 'beta'], {})
        alerts = health.check_run(self.store, run_id, directory=self.directory('alpha', 'beta', 'gamma'))
        self.assertEqual([(a.shop_id, a.check, a.value) for a in alerts], [(None, 'read_status', 'no report')])

    def test_check_command_loads_the_directory(self):
        run_id = self.killed_run(['alpha', 'beta'], {'alpha': 'ok'})
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                mock.patch.object(health.shop_dir, 'load', return_value=self.directory('alpha')):
            self.assertEqual(health.main(['check', '--run', run_id, '--dry-run'], store=self.store), 0)
        self.assertNotIn('"beta"', out.getvalue())   # beta is not a live shop in this directory
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.object(health.shop_dir, 'load', side_effect=ValueError('broken directory')):
            self.assertEqual(health.main(['check', '--run', run_id, '--dry-run'], store=self.store), 0)
        self.assertIn('"shop_id": "beta", "check": "read_status", "value": "not in report"', out.getvalue())
        self.assertIn('could not be read', err.getvalue())

    def test_scheduled_run_finishing_after_six_beirut(self):
        late = self.daily(T0, {'alpha': (1, 1)}, minutes=181)   # 01:00 UTC + 3 h 01 min = 06:01 Beirut
        alerts = health.check_run(self.store, late)
        self.assertEqual([(a.shop_id, a.check) for a in alerts], [(None, 'run_deadline')])
        manual = self.daily(T0 + timedelta(hours=2), {'alpha': (1, 1)}, trigger='manual', minutes=300)
        self.assertEqual(health.check_run(self.store, manual), [])
        # A scheduled run started after 06:00 Beirut (a late or proving run) is left to the watchdog.
        afternoon = self.daily(T0 + timedelta(hours=13), {'alpha': (1, 1)}, minutes=150)
        self.assertEqual(health.check_run(self.store, afternoon), [])

    def test_automatic_run_today(self):
        now = T0 + timedelta(hours=1)
        self.assertIsNone(health.automatic_run_today(self.store, now))
        self.daily(T0 - timedelta(days=1), {'alpha': (1, 1)})                      # yesterday's
        self.daily(T0 - timedelta(minutes=30), {'alpha': (1, 1)}, trigger='manual')  # today, but manual
        self.assertIsNone(health.automatic_run_today(self.store, now))
        started = self.store.begin(mode='daily', trigger='schedule', now=T0)        # started, never finished
        self.assertIsNone(health.automatic_run_today(self.store, now))   # it failed: the backup goes ahead (#538)
        empty = self.daily(T0 + timedelta(minutes=10), {'alpha': (1, 1)}, status={'alpha': 'failed'})
        self.assertIsNone(health.automatic_run_today(self.store, now))   # finished with nothing fresh: failed too
        later = self.daily(T0 + timedelta(minutes=30), {'alpha': (1, 1)})
        self.assertEqual(health.automatic_run_today(self.store, now + timedelta(hours=2))['run_id'], later)
        again = self.daily(T0 + timedelta(minutes=50), {'alpha': (1, 1)})
        self.assertEqual(health.automatic_run_today(self.store, now + timedelta(hours=2))['run_id'], later)
        self.assertNotIn(started, (later, again, empty))
        self.assertIsNone(health.automatic_run_today(self.store, T0 + timedelta(days=1)))

    def test_summer_deadline_follows_beirut_time(self):
        summer = datetime(2027, 7, 1, 1, 0, tzinfo=timezone.utc)   # 04:00 Beirut (UTC+3)
        self.assertEqual(health.deadline_for(summer), datetime(2027, 7, 1, 3, 0, tzinfo=timezone.utc))
        self.assertEqual(health.deadline_for(T0), datetime(2026, 11, 20, 4, 0, tzinfo=timezone.utc))

    def test_watchdog(self):
        before = T0 + timedelta(hours=2, minutes=59)
        self.assertEqual(health.check_deadline(self.store, before), [])
        after = T0 + timedelta(hours=3, minutes=15)
        [alert] = health.check_deadline(self.store, after)
        self.assertEqual((alert.shop_id, alert.check, alert.value, alert.run_id),
                         (None, 'run_deadline', 'not started', None))
        run_id = self.store.begin(mode='daily', trigger='schedule', now=T0)
        [alert] = health.check_deadline(self.store, after)
        self.assertEqual((alert.value, alert.run_id), ('unfinished', run_id))
        self.store.publish(self.folder(), report={}, run_id=run_id, now=T0 + timedelta(minutes=30))
        self.assertEqual(health.check_deadline(self.store, after), [])
        # the next day has no scheduled run yet
        self.assertEqual(len(health.check_deadline(self.store, after + timedelta(days=1))), 1)


class Alerts(StoreCase):
    def test_comments_carry_the_json_line_and_are_not_repeated(self):
        alerts = [health.Alert('alpha', 'row_count', 12, 'R1', '12 rows.'),
                  health.Alert(None, 'run_deadline', 'unfinished', 'R1', 'Late.')]
        github = FakeGitHub()
        self.assertEqual(health.post(alerts, github, since=T0)['posted'], 2)
        self.assertEqual(health.post(alerts, github, since=T0), dict(alerts=2, posted=0, already=2, issue=7))
        body = github.posted[0][1]
        lines = [json.loads(l) for l in body.splitlines() if l.startswith('{')]
        self.assertEqual(lines, [dict(shop_id='alpha', check='row_count', value=12, run_id='R1')])
        self.assertEqual(health.post([], github, since=T0)['posted'], 0)

    def test_check_command_posts_for_a_run(self):
        for d in range(3, 0, -1):
            self.daily(T0 - timedelta(days=d), {'alpha': (100, 100)})
        run_id = self.daily(T0, {'alpha': (10, 10)})
        github = FakeGitHub()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            alpha = Shop('alpha', 'Alpha', 'https://alpha.test', provenance='test')
            self.assertEqual(health.main(['check', '--run', run_id], store=self.store, github=github,
                                         directory=[alpha]), 0)
        self.assertEqual(len(github.posted), 1)
        self.assertIn('"check": "row_count"', github.posted[0][1])
        self.assertNotIn('https://', out.getvalue())


class CommandLine(StoreCase):
    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cs.main(argv, store=self.store)
        return code, out.getvalue(), err.getvalue()

    def test_publish_fetch_and_summary_show_counts_only(self):
        src = self.folder()
        shop_file(src, 'alpha', 3, 2)
        report = self.dir / 'r.jsonl'
        report.write_text(json.dumps(dict(shop_id='alpha', status='ok', rows=3, priced=2)), encoding='utf-8')
        summary = self.dir / 'summary.md'
        code, out, _ = self.run_cli(['publish', str(src), '--report', str(report), '--summary', str(summary),
                                     '--all-shops'])
        self.assertEqual(code, 0)
        run_id = json.loads(out)['run_id']
        table = summary.read_text(encoding='utf-8')
        self.assertIn('| alpha | ok | 3 | 2 | yes |', table)
        self.assertNotIn('https://', table + out)
        code, out, _ = self.run_cli(['fetch', str(self.dir / 'out'), '--all-shops'])
        self.assertEqual((code, json.loads(out)['shops']), (0, 1))
        self.assertEqual(self.run_cli(['pin', run_id])[0], 0)
        self.assertTrue(self.store.run(run_id)['pinned'])
        self.assertEqual(self.run_cli(['unpin', run_id])[0], 0)
        code, out, _ = self.run_cli(['status'])
        self.assertEqual(json.loads(out.splitlines()[0])['ok'], 1)
        self.assertEqual(self.run_cli(['discard', run_id])[0], 1)

    def test_errors_never_print_the_connection_string(self):
        url = 'postgresql://catalog_writer:s3cret-pass@ep-x.eu-central-1.aws.neon.tech/neondb?sslmode=require'
        message = f'could not connect to {cs.sqlalchemy_url(url)} with password s3cret-pass'
        self.assertNotIn('s3cret-pass', cs.redact(message, url))
        self.assertNotIn('catalog_writer:', cs.redact(message, url))

        class Broken(cs.CatalogStore):
            def create(self):
                raise RuntimeError(f'connection to {url} failed: s3cret-pass')
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(cs.main(['status'], store=Broken(url)), 1)
        self.assertNotIn('s3cret-pass', err.getvalue())
        self.assertIn('RuntimeError', err.getvalue())

    def test_missing_url_is_reported(self):
        old = os.environ.pop(cs.ENV, None)
        try:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(cs.main(['status']), 1)
            self.assertIn('TECHSCOUT_CATALOG_URL is not set', err.getvalue())
        finally:
            if old is not None:
                os.environ[cs.ENV] = old


class AutomaticToday(StoreCase):
    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = health.main(argv, store=self.store)
        return code, out.getvalue(), err.getvalue()

    def test_guard_exit_codes(self):
        now = datetime.now(timezone.utc)
        code, out, _ = self.run_cli(['automatic-today'])
        self.assertEqual((code, json.loads(out)['run_id']), (0, None))
        self.store.begin(mode='daily', trigger='manual', now=now)
        self.assertEqual(self.run_cli(['automatic-today'])[0], 0)
        failed = self.store.begin(mode='daily', trigger='schedule', now=now)
        self.assertEqual(self.run_cli(['automatic-today'])[0], 0)   # started and failed: the backup goes (#538)
        folder = self.dir / 'good'
        folder.mkdir()
        shop_file(folder, 'alpha', 1, 1)
        run_id = self.store.begin(mode='daily', trigger='schedule', now=now)
        self.store.publish(folder, report={'alpha': dict(status='ok')}, run_id=run_id, now=now)
        code, out, _ = self.run_cli(['automatic-today'])
        self.assertEqual((code, json.loads(out)['run_id']), (health.ALREADY_RAN_EXIT, run_id))
        self.assertNotEqual(failed, run_id)
        self.assertNotIn('://', out)


class EvalLocks(StoreCase):
    """The evaluation window (#324): no catalogue runs or publishing while a lock is active."""

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cs.main(argv, store=self.store)
        return code, out.getvalue(), err.getvalue()

    def test_start_status_end_and_exit_codes(self):
        run_id = self.daily(T0, {'alpha': (3, 2)})
        code, out, _ = self.run_cli(['eval-lock', 'status'])
        self.assertEqual((code, json.loads(out)), (0, dict(active=False, issue=None, catalog_run=None, since=None)))
        code, out, _ = self.run_cli(['eval-lock', 'start', '--issue', '289', '--catalog-run', run_id])
        self.assertEqual(code, 0)
        self.assertTrue(self.store.run(run_id)['pinned'])
        self.assertEqual(self.store.run(run_id)['pin_note'], 'evaluation lock #289')
        code, out, _ = self.run_cli(['eval-lock', 'status'])
        self.assertEqual(code, 3)
        self.assertEqual(out.count('\n'), 1)
        status = json.loads(out)
        self.assertEqual((status['active'], status['issue'], status['catalog_run']), (True, 289, run_id))
        self.assertIsNotNone(datetime.fromisoformat(status['since']).tzinfo)
        self.assertEqual(set(status), {'active', 'issue', 'catalog_run', 'since'})
        # The same start again is a no-op; another issue cannot start a second window.
        self.assertEqual(self.run_cli(['eval-lock', 'start', '--issue', '289', '--catalog-run', run_id])[0], 0)
        code, _, err = self.run_cli(['eval-lock', 'start', '--issue', '300', '--catalog-run', run_id])
        self.assertEqual(code, 1)
        self.assertIn('#289 is already active', err)
        self.assertEqual(self.run_cli(['eval-lock', 'end', '--issue', '300'])[0], 1)
        code, out, _ = self.run_cli(['eval-lock', 'end', '--issue', '289'])
        self.assertEqual((code, json.loads(out)['active']), (0, False))
        self.assertEqual(self.run_cli(['eval-lock', 'status'])[0], 0)
        self.assertTrue(self.store.run(run_id)['pinned'])   # the evaluated snapshot stays kept
        # A later window for the same issue works too.
        self.assertEqual(self.run_cli(['eval-lock', 'start', '--issue', '289', '--catalog-run', run_id])[0], 0)
        self.assertEqual(self.run_cli(['eval-lock', 'status'])[0], 3)

    def test_start_needs_a_finished_real_run(self):
        self.assertEqual(self.run_cli(['eval-lock', 'start', '--issue', '1', '--catalog-run', 'nope'])[0], 1)
        open_run = self.store.begin(mode='daily', trigger='manual', now=T0)
        self.assertEqual(self.run_cli(['eval-lock', 'start', '--issue', '1', '--catalog-run', open_run])[0], 1)
        self.assertIsNone(self.store.active_lock())

    def test_fetch_run_downloads_the_pinned_run_not_the_latest(self):
        locked = self.daily(T0, {'alpha': (3, 2), 'beta': (2, 1)})
        self.store.lock_start(289, locked)
        self.store.lock_end(289)
        self.daily(T0 + timedelta(days=1), {'alpha': (9, 9)})   # a newer run after the lock
        out_dir = self.dir / 'locked'
        code, out, _ = self.run_cli(['fetch', str(out_dir), '--run', locked])
        self.assertEqual((code, json.loads(out)['shops'], json.loads(out)['runs']), (0, 2, 1))
        self.assertEqual(len(json.loads((out_dir / 'alpha.json').read_text(encoding='utf-8'))['rows']), 3)
        manifest = json.loads((out_dir / cs.MANIFEST).read_text(encoding='utf-8'))
        self.assertEqual({s['run_id'] for s in manifest['shops'].values()}, {locked})
        self.assertEqual(self.run_cli(['fetch', str(self.dir / 'x'), '--run', 'nope'])[0], 1)

    def test_publish_is_refused_while_locked(self):
        run_id = self.daily(T0, {'alpha': (3, 2)})
        self.store.lock_start(289, run_id, now=T0 + timedelta(hours=1))
        src = self.folder('new')
        shop_file(src, 'alpha', 5, 5)
        self.enterContext(mock.patch.object(cs, 'live_shop_ids', return_value={'alpha'}))
        code, _, err = self.run_cli(['publish', str(src)])
        self.assertEqual(code, 3)
        self.assertIn('evaluation lock #289', err)
        self.assertEqual(len(self.store.runs()), 1)   # nothing new was recorded
        self.store.lock_end(289)
        self.assertEqual(self.run_cli(['publish', str(src)])[0], 0)

    def test_a_database_that_was_never_locked_reads_as_unlocked(self):
        cs.LOCKS.drop(self.store.engine.execution_options(
            schema_translate_map={cs.SCHEMA: None} if self.store.sqlite else {}))
        self.assertIsNone(self.store.active_lock())
        self.assertEqual(self.store.locks_between(T0, T0 + timedelta(days=1)), [])

    def test_the_watchdog_does_not_alert_for_a_run_skipped_by_a_lock(self):
        run_id = self.daily(T0 - timedelta(days=1), {'alpha': (3, 2)})
        after = T0 + timedelta(hours=3, minutes=15)
        self.assertEqual(len(health.check_deadline(self.store, after)), 1)
        self.store.lock_start(289, run_id, now=T0 - timedelta(hours=2))
        self.assertEqual(health.check_deadline(self.store, after), [])
        self.store.lock_end(289, now=T0 + timedelta(minutes=30))   # ended after the 01:00 UTC start: still excused
        self.assertEqual(health.check_deadline(self.store, after), [])
        self.assertEqual(len(health.check_deadline(self.store, after + timedelta(days=1))), 1)


def trigger_for(event_name: str, trigger_input: str | None) -> str:
    """The workflow's TRIGGER expression, evaluated the way Actions does for these operands."""
    return 'schedule' if (event_name == 'schedule' or trigger_input == 'timer') else 'manual'


class Workflow(unittest.TestCase):
    def test_trigger_mapping(self):
        text_ = (Path(__file__).resolve().parents[1] / '.github' / 'workflows' / 'catalog.yml').read_text(encoding='utf-8')
        self.assertIn("TRIGGER: ${{ (github.event_name == 'schedule' || inputs.trigger == 'timer') "
                      "&& 'schedule' || 'manual' }}", text_)
        self.assertEqual(trigger_for('schedule', None), 'schedule')            # GitHub's backup cron
        self.assertEqual(trigger_for('workflow_dispatch', 'timer'), 'schedule')  # the outside timer
        self.assertEqual(trigger_for('workflow_dispatch', 'manual'), 'manual')
        self.assertEqual(trigger_for('workflow_dispatch', None), 'manual')
        # Every reader of the trigger knows only 'schedule' and 'manual': no third value to handle.
        self.assertEqual(cs.TRIGGERS, ('schedule', 'manual', 'catch-up'))


    def test_eval_lock_skips_the_run_cleanly(self):
        text_ = (Path(__file__).resolve().parents[1] / '.github' / 'workflows' / 'catalog.yml').read_text(encoding='utf-8')
        self.assertLess(text_.index('eval-lock status'), text_.index('catalogue.store begin'))
        self.assertIn('"$code" -eq 3', text_)
        self.assertIn('--run "${{ steps.begin.outputs.run_id }}" > var/catalog-report.jsonl', text_)
        self.assertEqual(text_.count('${{ secrets.TECHSCOUT_ACCOUNTING_URL }}'), 1)
        self.assertIn('vars.TECHSCOUT_ACCOUNTING_PROJECT || secrets.TECHSCOUT_ACCOUNTING_PROJECT', text_)
        self.assertIn('ledger secrets missing', text_)
        self.assertLess(text_.index('ledger secrets missing'), text_.index('catalogue.store begin'))
        self.assertIn("if: env.LEDGER_SET == 'true'", text_)
        for step in ('Start the run', 'Download the latest snapshots', 'Refresh the shops'):
            block = text_[text_.index(step):]
            self.assertIn("if: steps.once.outputs.go == 'true'", block.split('- name:')[0] + block[:400])
        guard = text_[text_.index("Has today's automatic run already succeeded?"):]
        guard = guard[:guard.index('- name:')]
        self.assertIn("if: steps.lock.outputs.locked == 'false'", guard)   # a locked run never reaches it
        self.assertIn('catalogue.health automatic-today', guard)
        self.assertIn('"$code" -eq 4', guard)
        self.assertIn('if [ "$TRIGGER" != "schedule" ]; then echo "go=true"', guard)   # manual runs always go
        self.assertLess(text_.index('eval-lock status'), text_.index('catalogue.health automatic-today'))
        self.assertLess(text_.index('catalogue.health automatic-today'), text_.index('catalogue.store begin'))
        self.assertIn('group: catalogue-refresh', text_)
        self.assertIn('cancel-in-progress: false', text_)

    def test_schedule_inputs_and_secret_handling(self):
        text_ = (Path(__file__).resolve().parents[1] / '.github' / 'workflows' / 'catalog.yml').read_text(encoding='utf-8')
        self.assertIn("cron: '47 1 * * *'", text_)       # backup to the outside timer at 01:17 UTC (#372)
        self.assertIn("cron: '15 4 * * *'", text_)
        self.assertNotIn("'17 9 30 11 *'", text_)
        self.assertIn("github.event.schedule == '47 1 * * *'", text_)
        self.assertIn('options: [manual, timer]', text_)
        # The Worker (ops/catalog-timer) finds its run by this run-name: "Catalogue (timer, daily)".
        self.assertIn("format('Catalogue ({0}, {1})', inputs.trigger, inputs.mode)", text_)
        self.assertIn('workflow_dispatch', text_)
        self.assertIn('options: [daily, catch-up]', text_)
        self.assertIn('python-version: "3.11"', text_)
        self.assertEqual(text_.count('${{ secrets.TECHSCOUT_CATALOG_URL }}'), 2)   # only as env values
        for step in ('catalogue.store fetch', 'app.catalogue refresh', 'catalogue.store publish', 'catalogue.health check',
                     'catalogue.store prune'):
            self.assertIn(step, text_)
        self.assertLess(text_.index('catalogue.store fetch'), text_.index('app.catalogue refresh'))
        self.assertNotIn('echo "$TECHSCOUT_CATALOG_URL', text_)


@unittest.skipUnless(os.environ.get('TEST_DATABASE_URL', '').startswith('postgresql'),
                     'TEST_DATABASE_URL (disposable Postgres, as in CI) not set')
class PostgresStore(PublishFetch, Retention, EvalLocks):
    """The same store tests on the disposable CI Postgres, in its own ``catalog`` schema."""
    url = os.environ.get('TEST_DATABASE_URL')

    def setUp(self):
        from sqlalchemy import create_engine
        engine = create_engine(self.url)
        with engine.begin() as db:
            db.execute(text('CREATE SCHEMA IF NOT EXISTS catalog'))
        engine.dispose()
        super().setUp()


if __name__ == '__main__':
    unittest.main()
