"""The shop directory in the catalogue database (#556), offline: SQLite and synthetic shops.

Synthetic shops are written to a temporary SQLite database and read back.
The Postgres class runs the same tests, plus the append-only triggers, on CI's disposable database.
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest

from sqlalchemy import text

from app.scout import catalog_store as cs
from app.scout import shop_store as ss
from app.scout import shops as shop_dir

T0 = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)
BOT = 'workflow:Shop trial#123'
PERSON = 'github:Ahmad860187'


def shop(sid, **kw):
    row = dict(shop_id=sid, name=sid.title(), origin=f'https://{sid}.test', platform='shopify', provenance='seed')
    row.update(kw)
    return row


def write_folder(folder: Path, shops: list[dict]) -> None:
    (folder / 'scout-shops.json').write_text(json.dumps(dict(purpose='test', provenance_keys={'seed': 'test seed'},
                                                             shops=shops)), encoding='utf-8')


def record(sid, passed=True, origin=None):
    return dict(shop_id=sid, name=sid.title(), origin=origin or f'https://{sid}.test', contract=2,
                checked_at='2026-11-29T19:41:58Z', provenance='onesouq', provenance_key='seed',
                detected=dict(platform='woocommerce'),
                decision=dict(passed=passed, checks={}, failed=[] if passed else ['products'], unclear=[]))


class DirectoryCase(unittest.TestCase):
    url = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.store = cs.CatalogStore(self.url or f'sqlite:///{self.dir / "catalog.db"}')
        self.store.create()
        self.shops = ss.ShopDirectory(self.store)
        self.shops.create()
        self.shops.create()   # idempotent

    def tearDown(self):
        if self.store.engine.dialect.name == 'postgresql':
            ss.shop_metadata.drop_all(self.store.engine)
            cs.metadata.drop_all(self.store.engine)
            with self.store.engine.begin() as db:
                db.execute(text('DROP FUNCTION IF EXISTS catalog.shop_history_append_only()'))
        self.store.engine.dispose()
        self.tmp.cleanup()

    def add(self, sid='alpha', status='trial', **kw):
        fields = {k: v for k, v in shop(sid, **kw).items() if k != 'shop_id'}
        return self.shops.apply(sid, to_status=status, fields=fields, reason='admitted by the contract',
                                actor=BOT, evidence_ref='admission 1', source_commit='a' * 40, now=T0)

    def fill(self):
        """A directory with a trial, a live and a disabled shop, evidence, a waiver and a blocked host."""
        self.shops.block_host('onesouqlb.com', 'price-comparison site', actor=BOT)
        with self.store.engine.begin() as db:
            db.execute(ss.PROVENANCE.insert().values(key='seed', description='test seed'))
        phone = dict(record('alpha'), evidence=dict(lebanese=[dict(kind='phone', quote='+961 70686066')]))
        self.add('alpha', notes='n')
        self.add('beta', platform='html', city='Beirut')
        self.shops.apply('beta', to_status='live', reason='clean first read', actor=BOT)
        self.add('gamma')
        self.shops.apply('gamma', to_status='disabled', reason='shop closed', actor=BOT)
        self.shops.record_admission('alpha', phone, kind='collect', actor=BOT)
        self.shops.record_admission('beta', record('beta', passed=False), kind='collect', actor=BOT)
        waiver = dict(shop_id='beta', checks=['products'], issue=337, approved_by='Ahmad860187')
        self.shops.record_admission('beta', waiver, kind='waiver', actor=PERSON, waived=['products'], review_issue=337)
        return dict(alpha=phone, beta=record('beta', passed=False)), waiver


class Transitions(DirectoryCase):
    def test_new_shop_is_listed_and_recorded(self):
        event = self.add()
        self.assertEqual((event['from_status'], event['to_status'], event['kind']), (None, 'trial', 'status'))
        self.assertEqual(event['changes']['origin'], [None, 'https://alpha.test'])
        [entry] = self.shops.shops()
        self.assertEqual((entry['enabled'], entry['trial'], entry['status']), (True, True, 'trial'))
        self.assertEqual(shop_dir.from_row(entry).host, 'alpha.test')
        [history] = self.shops.events('alpha')
        self.assertEqual((history['actor'], history['evidence_ref'], history['source_commit']),
                         (BOT, 'admission 1', 'a' * 40))
        self.assertEqual(history['at'], T0)

    def test_allowed_moves_only(self):
        self.add()
        self.shops.apply('alpha', to_status='live', reason='clean first read', actor=BOT, evidence_ref='run 1')
        with self.assertRaisesRegex(ss.DirectoryError, 'live -> trial is not an allowed move'):
            self.shops.apply('alpha', to_status='trial', reason='again', actor=BOT)
        with self.assertRaisesRegex(ss.DirectoryError, 'new -> live'):
            self.add('beta', status='live')
        self.shops.apply('alpha', to_status='disabled', reason='shop closed', actor=BOT)
        self.assertEqual([e['to_status'] for e in self.shops.events('alpha')], ['disabled', 'live', 'trial'])
        self.assertEqual(self.shops.shop('alpha')['enabled'], False)

    def test_repeating_a_change_records_nothing(self):
        self.add()
        self.assertIsNone(self.add())
        self.assertIsNone(self.shops.apply('alpha', fields=dict(name='Alpha'), reason='same', actor=BOT))
        self.assertEqual(len(self.shops.events('alpha')), 1)

    def test_field_change_keeps_old_and_new(self):
        self.add()
        event = self.shops.apply('alpha', fields=dict(nightly_refresh=False, github_blocked=True),
                                 reason='firewall refuses GitHub runners', actor=BOT)
        self.assertEqual(event['kind'], 'fields')
        self.assertEqual(event['changes'], dict(nightly_refresh=[True, False], github_blocked=[False, True]))

    def test_entry_rules_are_the_files_rules(self):
        with self.assertRaisesRegex(ss.DirectoryError, 'trailing slash'):
            self.add(origin='https://alpha.test/')
        with self.assertRaisesRegex(ss.DirectoryError, 'unknown platform'):
            self.add(platform='magento')
        self.add()
        with self.assertRaisesRegex(ss.DirectoryError, 'github_blocked needs nightly_refresh'):
            self.shops.apply('alpha', fields=dict(github_blocked=True), reason='x', actor=BOT)
        with self.assertRaisesRegex(ss.DirectoryError, 'unknown fields'):
            self.shops.apply('alpha', fields=dict(price='1'), reason='x', actor=BOT)
        with self.assertRaisesRegex(ss.DirectoryError, 'already in the directory'):
            self.add('beta', origin='https://alpha.test')
        self.assertEqual(len(self.shops.events()), 1)   # nothing refused left a trace

    def test_reason_and_actor_are_required(self):
        with self.assertRaisesRegex(ss.DirectoryError, 'reason'):
            self.shops.apply('alpha', to_status='trial', fields=shop('alpha'), reason=' ', actor=BOT)
        for actor in ('', 'Ahmad', 'github:', 'claude'):
            with self.assertRaisesRegex(ss.DirectoryError, 'actor'):
                self.shops.apply('alpha', to_status='trial', reason='x', actor=actor)

    def test_blocked_hosts_and_unblocking(self):
        self.shops.block_host('https://www.olx.com.lb', 'classifieds site', actor=BOT)
        self.assertEqual(self.shops.blocked(), [dict(host='olx.com.lb', reason='classifieds site')])
        with self.assertRaisesRegex(ss.DirectoryError, 'blocked list'):
            self.add('olx', origin='https://shop.olx.com.lb')
        self.add('olx', status='blocked', origin='https://shop.olx.com.lb')   # recording it as blocked is fine
        with self.assertRaisesRegex(ss.DirectoryError, 'only a team member'):
            self.shops.apply('olx', to_status='candidate', reason='looks fine now', actor=BOT)
        with self.assertRaisesRegex(ss.DirectoryError, 'only a team member'):
            self.shops.unblock_host('olx.com.lb', 'x', actor=BOT, evidence_ref='issue 9')
        self.shops.unblock_host('olx.com.lb', 'became a shop', actor=PERSON, evidence_ref='https://x/issues/9')
        self.shops.apply('olx', to_status='candidate', reason='team decision', actor=PERSON,
                         evidence_ref='https://x/issues/9#c1')
        self.assertEqual([e['kind'] for e in self.shops.events()], ['status', 'unblock', 'status', 'block'])

    def test_evaluation_lock_freezes_the_directory(self):
        self.add()
        run = self.store.begin(mode='daily', trigger='schedule', now=T0)
        with self.store.engine.begin() as db:   # a finished run, as the lock requires
            db.execute(cs.RUNS.update().where(cs.RUNS.c.run_id == run).values(finished_at=T0 + timedelta(hours=1)))
        self.store.lock_start(289, run, now=T0 + timedelta(hours=2))
        with self.assertRaises(cs.EvalLocked):
            self.shops.apply('alpha', to_status='live', reason='clean first read', actor=BOT)
        with self.assertRaises(cs.EvalLocked):
            self.shops.block_host('x.test', 'no', actor=BOT)
        self.store.lock_end(289)
        self.shops.apply('alpha', to_status='live', reason='clean first read', actor=BOT)

    def test_admissions_are_stored_once(self):
        r = record('alpha')
        first = self.shops.record_admission('alpha', r, kind='collect', actor=BOT, source_commit='b' * 40)
        self.assertIsNotNone(first)
        self.assertIsNone(self.shops.record_admission('alpha', r, kind='collect', actor=BOT))
        [row] = self.shops.admissions('alpha')
        self.assertEqual((row['passed'], row['contract'], row['record']), (True, 2, r))
        self.assertEqual(row['decided_at'], datetime(2026, 11, 29, 19, 41, 58, tzinfo=timezone.utc))
        self.assertEqual(self.shops.latest_record('alpha'), r)


class Files(DirectoryCase):
    """The directory written in the file layout, which every reader uses."""

    def test_export_loads_as_the_same_directory(self):
        self.fill()
        out = self.dir / 'export.json'
        out.write_text(ss.dumps_directory(self.shops.export()), encoding='utf-8')
        listed = {s.shop_id: s for s in shop_dir.load(out)}
        self.assertEqual(listed, {e['shop_id']: shop_dir.from_row(e) for e in self.shops.shops()})
        self.assertEqual({k: (s.enabled, s.trial) for k, s in listed.items()},
                         dict(alpha=(True, True), beta=(True, False), gamma=(False, False)))
        self.assertIn('    {"shop_id": "alpha", "name": "Alpha", "origin": "https://alpha.test", "platform": '
                      '"shopify", "provenance": "seed", "notes": "n", "trial": true},',
                      out.read_text(encoding='utf-8').splitlines())

    def test_materialized_files_hold_what_the_database_holds(self):
        """Shops, evidence, waivers, blocked hosts and phone numbers; a stale evidence file is removed."""
        from app.scout import admission as adm
        records, waiver = self.fill()
        out = self.dir / 'written'
        (out / 'shop-admission').mkdir(parents=True)
        (out / 'shop-admission' / 'stale_shop.json').write_text('{}', encoding='utf-8')
        summary = ss.materialize(self.shops, out)
        registry, evidence = out / 'scout-shops.json', out / 'shop-admission'
        self.assertEqual(summary, dict(shops=3, records=2, waivers=1, blocked=1))
        self.assertFalse((evidence / 'stale_shop.json').exists())
        self.assertEqual({s.shop_id: s for s in shop_dir.load(registry)},
                         {e['shop_id']: shop_dir.from_row(e) for e in self.shops.shops()})
        self.assertEqual(json.loads(registry.read_text(encoding='utf-8'))['provenance_keys'], {'seed': 'test seed'})
        for sid, kept in records.items():
            self.assertEqual(adm.read_record(sid, evidence), kept)
        self.assertEqual(adm.load_approved(evidence / 'approved.json'), [waiver])
        self.assertEqual({adm.bare_host(b['host']) for b in adm.load_blocked(evidence / 'blocked.json')},
                         {'onesouqlb.com'})
        self.assertEqual(adm.registry_phones(adm.load_registry(registry), evidence), {'alpha': {'70686066'}})


class Commands(DirectoryCase):
    def test_status_counts_the_shops_and_an_error_never_prints_the_url(self):
        import contextlib
        import io
        from unittest import mock
        self.add('alpha')
        out = io.StringIO()
        with mock.patch.dict(os.environ, {ss.READ_ENV: f'sqlite:///{self.dir / "catalog.db"}'}), \
                contextlib.redirect_stdout(out):
            self.assertEqual(ss.main(['status']), 0)
        self.assertIn('"trial": 1', out.getvalue())
        bad = 'postgresql://shop_writer:s3cret@ep-x.neon.tech/neondb'
        err = io.StringIO()
        with mock.patch.dict(os.environ, {ss.READ_ENV: bad}), contextlib.redirect_stderr(err):
            self.assertEqual(ss.main(['status']), 1)
        self.assertNotIn('s3cret', err.getvalue())

    def test_nightly_create_does_not_touch_shop_tables(self):
        """CatalogStore.create() (run by nightly logins) must not try to create the shop tables."""
        fresh = cs.CatalogStore(f'sqlite:///{self.dir / "other.db"}')
        fresh.create()
        from sqlalchemy import inspect
        self.assertNotIn('shops', inspect(fresh.engine).get_table_names())
        fresh.engine.dispose()


class SourceSwitch(DirectoryCase):
    """``shops.load()`` and friends: the database's directory by default, or a named folder."""

    def env(self, **kw):
        from unittest import mock
        values = {shop_dir.SOURCE_ENV: 'database', shop_dir.DIR_ENV: str(self.dir / 'materialized'),
                  ss.READ_ENV: f'sqlite:///{self.dir / "catalog.db"}'}
        values.update(kw)
        return mock.patch.dict(os.environ, {k: v for k, v in values.items() if v is not None}, clear=False)

    def tearDown(self):
        shop_dir._materialized = None
        super().tearDown()

    def test_the_default_is_the_database_and_the_old_repository_source_is_refused(self):
        self.assertEqual(shop_dir.source({}), 'database')
        with self.assertRaisesRegex(ValueError, 'must be one of'):
            shop_dir.source({shop_dir.SOURCE_ENV: 'repo'})

    def test_folder_mode_reads_the_named_folder_and_touches_no_database(self):
        write_folder(self.dir, [shop('alpha')])
        with self.env(**{shop_dir.SOURCE_ENV: 'folder', shop_dir.DIR_ENV: str(self.dir),
                         ss.READ_ENV: 'postgresql://nowhere/x'}):
            self.assertEqual(shop_dir.ensure_current(force=True), self.dir)
            self.assertEqual([s.shop_id for s in shop_dir.load()], ['alpha'])
        with self.assertRaisesRegex(ValueError, 'TECHSCOUT_SHOPS_DIR'):
            shop_dir.directory_dir({shop_dir.SOURCE_ENV: 'folder'})

    def test_database_mode_reads_the_database_directory(self):
        self.add('alpha')
        self.shops.record_admission('alpha', record('alpha'), kind='collect', actor=BOT)
        self.add('beta')
        self.shops.apply('beta', to_status='disabled', reason='shop closed', actor=BOT)
        with self.env():
            listed = shop_dir.load()
            self.assertEqual([(s.shop_id, s.trial, s.enabled) for s in listed],
                             [('alpha', True, True), ('beta', False, False)])
            folder = self.dir / 'materialized'
            self.assertEqual(json.loads((folder / 'shop-admission' / 'alpha.json').read_text(encoding='utf-8')),
                             record('alpha'))
            # Read once per process: a change shows after a forced refresh.
            self.shops.apply('alpha', to_status='live', reason='clean first read', actor=BOT)
            self.assertTrue(shop_dir.load()[0].trial)
            shop_dir.ensure_current(force=True)
            self.assertFalse(shop_dir.load()[0].trial)

    def test_database_mode_without_a_database_is_an_error(self):
        with self.env(**{ss.READ_ENV: None}):
            os.environ.pop(ss.READ_ENV, None)
            with self.assertRaisesRegex(cs.StoreError, 'TECHSCOUT_CATALOG_URL is not set'):
                shop_dir.load()
        with self.env(**{shop_dir.SOURCE_ENV: 'git'}), self.assertRaisesRegex(ValueError, 'must be one of'):
            shop_dir.load()


@unittest.skipUnless(os.environ.get('TEST_DATABASE_URL', '').startswith('postgresql'),
                     'TEST_DATABASE_URL (disposable Postgres, as in CI) not set')
class PostgresDirectory(Transitions, Files):
    url = os.environ.get('TEST_DATABASE_URL')

    def setUp(self):
        from sqlalchemy import create_engine
        engine = create_engine(self.url)
        with engine.begin() as db:
            db.execute(text('CREATE SCHEMA IF NOT EXISTS catalog'))
        engine.dispose()
        super().setUp()

    def test_history_is_append_only(self):
        self.add()
        self.shops.record_admission('alpha', record('alpha'), kind='collect', actor=BOT)
        for stmt in ('UPDATE catalog.shop_events SET reason = \'x\'', 'DELETE FROM catalog.shop_events',
                     'TRUNCATE catalog.shop_events', 'UPDATE catalog.shop_admissions SET kind = \'x\'',
                     'DELETE FROM catalog.shop_admissions'):
            with self.subTest(stmt=stmt), self.assertRaisesRegex(Exception, 'append-only'):
                with self.store.engine.begin() as db:
                    db.execute(text(stmt))
        self.assertEqual(len(self.shops.events()), 1)


if __name__ == '__main__':
    unittest.main()
