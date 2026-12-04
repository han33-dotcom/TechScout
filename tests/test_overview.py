"""The read-only overview data (#367), offline.

A synthetic directory, catalogue store (SQLite), ledger (SQLite, or the disposable TEST_DATABASE_URL Postgres as
in CI), evidence records and a fake GitHub. No retailer, live database, paid model or GitHub is contacted.
"""
from __future__ import annotations

import contextlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import io
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest import mock

from sqlalchemy import create_engine, event

from app.accounting import Charge, Ledger
from app.scout import catalog_health as health
from app.scout import catalog_store as cs
from app.scout import overview as ov
from app.scout import repair
from app.scout.shops import Shop
from app.storage import Storage
from test_storage import migrate

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
RUN1_AT = datetime(2026, 11, 29, 1, 17, tzinfo=timezone.utc)
RUN2_AT = datetime(2026, 11, 30, 1, 17, tzinfo=timezone.utc)
OLD_AT = NOW - timedelta(days=10)   # outside the 7-day window
DIRECTORY = [
    Shop('alpha', 'Alpha', 'https://alpha.example', platform='shopify', provenance='test'),
    Shop('beta', 'Beta', 'https://beta.example', platform='woocommerce', provenance='test', trial=True),
    Shop('gamma', 'Gamma', 'https://gamma.example', platform='html', provenance='test', enabled=False,
         notes='turned off after #9'),
    Shop('delta', 'Delta', 'https://delta.example', platform='shopify', provenance='test', nightly_refresh=False),
]
ROWS = {
    'alpha': [dict(title='Apple iPhone 15 128GB Black', url='https://alpha.example/p/iphone-15', price='799.00',
                   currency='USD', available=True, condition='new', read_at='2026-11-30T01:20:00Z'),
              dict(title='Apple iPhone 15 Pro 256GB', url='https://alpha.example/p/iphone-15-pro', price='1099.00',
                   currency='USD', available=False, condition=None, read_at='2026-11-30T01:21:00Z'),
              dict(title='Samsung Galaxy S24', url='https://alpha.example/p/galaxy-s24', price=None, currency='USD',
                   available=None, condition=None, read_at=None),
              dict(title='Sony WH-1000XM5', url='https://alpha.example/p/wh-1000xm5', price='0', currency='USD',
                   available=True, condition=None, read_at='2026-11-30T01:22:00Z')],
    'beta': [dict(title='iPhone 15 128GB', url='https://beta.example/p/iphone-15', price='45000000', currency='LBP',
                  available=True, condition='new', read_at='2026-11-29T01:30:00Z')],
    'gamma': [dict(title='iPhone 15 refurbished', url='https://gamma.example/p/iphone-15', price='10.00',
                   currency='USD', available=True, condition='refurbished', read_at='2026-11-29T01:30:00Z')],
    'delta': [dict(title='Dell U2723QE monitor', url='https://delta.example/p/u2723qe', price='520.00',
                   currency='USD', available=True, condition='new', read_at='2026-11-29T01:40:00Z')],
}
UTC_TIME = re.compile(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?\+00:00$')
READ_SQL = re.compile(r'^\s*(SELECT\b|SHOW\b|PRAGMA main\.table_x?info\()', re.IGNORECASE)


class WriteAttempted(BaseException):
    """Raised by a fake on any write call. A BaseException, so no ``except Exception`` in the code can hide it."""


def shop_file(folder: Path, shop_id: str, fetched: datetime) -> None:
    rows = [dict(r, shop_id=shop_id) for r in ROWS[shop_id]]
    (folder / f'{shop_id}.json').write_text(json.dumps(dict(shop_id=shop_id, origin=f'https://{shop_id}.example',
                                                            fetched_at=fetched.isoformat(), rows=rows)),
                                            encoding='utf-8')


def digest(path: Path) -> str:
    """The bytes of a file, or of every file in a folder."""
    h = hashlib.sha256()
    for p in sorted([path] if path.is_file() else path.rglob('*')):
        if p.is_file():
            h.update(p.name.encode() + p.read_bytes())
    return h.hexdigest()


def fields(value, key=''):
    """Every time and money field of a view, recursively, as (key, value)."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from fields(v, k)
    elif isinstance(value, list):
        for v in value:
            yield from fields(v, key)
    elif key.endswith('_at') or key == 'since' or key.endswith('_usd') or key in ('usd', 'price', 'min_price',
                                                                                    'max_price'):
        yield key, value


def assert_plain(test: unittest.TestCase, view: dict, at_least: int) -> None:
    """Plain JSON; times are UTC ISO 8601; money is a Decimal string (or null when unknown)."""
    json.dumps(view)   # no Decimal, datetime or other objects
    found = 0
    for key, value in fields(view):
        if value is None:
            continue
        found += 1
        if key.endswith('_at') or key == 'since':
            test.assertRegex(value, UTC_TIME, key)
        else:
            test.assertIsInstance(value, str, key)
            Decimal(value)
    test.assertGreaterEqual(found, at_least)


def statements(engine) -> list[str]:
    seen: list[str] = []
    event.listen(engine, 'before_cursor_execute', lambda conn, cur, sql, params, ctx, many: seen.append(sql))
    return seen


# ---- GitHub fixtures -----------------------------------------------------------------------------------
def raw_issue(number, title, body='', label='shop-review', author='han33-dotcom', pull=False):
    raw = dict(number=number, title=title, body=body, html_url=f'https://github.com/o/r/issues/{number}',
               user=dict(login=author), created_at='2026-11-29T22:07:49Z', updated_at='2026-11-30T08:00:00Z',
               labels=[dict(name=label)], comments=2)
    if pull:
        raw['pull_request'] = dict(url='x')
    return raw


def raw_comment(n, body, author='github-actions[bot]', at='2026-11-30T02:24:52Z'):
    return dict(id=n, user=dict(login=author), body=body, created_at=at,
                html_url=f'https://github.com/o/r/issues/318#issuecomment-{n}')


def raw_pull(number, head, body=''):
    return dict(number=number, title=f'PR {number}', body=body, html_url=f'https://github.com/o/r/pull/{number}',
                head=dict(ref=head), draft=False, user=dict(login='github-actions[bot]'),
                created_at='2026-11-30T03:00:00Z')


class FakeGitHub:
    """Stands in for ``GitHubReader``: reads only. Any other call (a comment, a pull request, a label) is a
    write and raises ``WriteAttempted``."""

    def __init__(self, issues=(), comments=None, pulls=(), fail=False):
        self.issues_ = [ov.issue_record(i) for i in issues]
        self.comments_ = {n: [ov.comment_record(c) for c in rows] for n, rows in (comments or {}).items()}
        self.pulls_ = [ov.pull_record(p) for p in pulls]
        self.fail, self.calls = fail, []

    def _read(self, *call):
        self.calls.append(call)
        if self.fail:
            raise ov.GitHubError('the gh command is not installed')

    def issues(self, label, state='open'):
        self._read('issues', label, state)
        return [i for i in self.issues_ if label in i['labels']]

    def comments(self, number, since):
        self._read('comments', number)
        return list(self.comments_.get(number, []))   # only that issue's comments

    def pulls(self, state='open'):
        self._read('pulls', state)
        return list(self.pulls_)

    def __getattr__(self, name):
        raise WriteAttempted(f'GitHub call {name} is not a read')


def health_github(fail=False) -> FakeGitHub:
    """The alert log (#318) in the real comment format, a repair comment and repair pull requests. Issue 999 is
    another alert issue, with one alert of its own."""
    alert = health.Alert('beta', 'read_status', 'rate_limited', 'RUN2', 'The shop ended the run rate limited.')
    whole = health.Alert(None, 'run_deadline', 'unfinished', 'RUN2', 'Late.')
    gone = health.Alert('retired_shop', 'read_status', 'failed', 'RUN2', 'Gone.')
    marker = repair.Alert('beta', 'read_status', 'rate_limited', 'RUN2').marker()
    comments = [raw_comment(1, alert.comment()), raw_comment(2, whole.comment()), raw_comment(3, gone.comment()),
                raw_comment(4, alert.comment().replace('rate_limited', 'blocked'), author='someone'),   # not the bot
                raw_comment(5, f'{repair.REPAIR_PREFIX} no registry change for `beta`.\n\n{marker}\n',
                            author='techscout-repair', at='2026-11-30T03:10:00Z'),
                raw_comment(6, health.Alert('alpha', 'row_count', 3, 'OLD', 'Old.').comment(),
                            at='2026-11-20T02:00:00Z')]   # posted before the window (edited since)
    pulls = [raw_pull(400, 'repair/beta-read_status-RUN2', body=f'## Task\n\n{marker}\n'),
             raw_pull(401, 'repair/alpha-row_count-norun'),           # no marker: read from the branch name
             raw_pull(402, 'ahmad/367-read-only-data')]                # not a repair
    other = [raw_comment(7, health.Alert('gamma', 'read_status', 'failed', 'RUN1', 'Failed.').comment())]
    return FakeGitHub(issues=[raw_issue(318, 'Catalogue: nightly health alert log', label='catalogue-health')],
                      comments={318: comments, 999: other}, pulls=pulls, fail=fail)


# ---- catalogue -----------------------------------------------------------------------------------------
class ReadOnlyStore(cs.CatalogStore):
    """The real store on SQLite, with every method that writes turned into a failure."""

    def _refuse(self, *args, **kwargs):
        raise WriteAttempted('the overview called a catalogue store method that writes')

    create = begin = publish = fetch = pin = prune = discard = abandon = lock_start = lock_end = _refuse


class CatalogueCase(unittest.TestCase):
    """Three published runs: one 10 days old, then two in the window. In the second, beta is rate limited,
    delta is skipped (nightly refresh off) and gamma, disabled, is retired."""

    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.db = self.tmp / 'catalog.db'
        writer = cs.CatalogStore(f'sqlite:///{self.db}')
        writer.create()
        self.addCleanup(writer.engine.dispose)
        self.publish(writer, OLD_AT, ['alpha'], {})
        self.run1 = self.publish(writer, RUN1_AT, ['alpha', 'beta', 'gamma', 'delta'], {})
        self.run2 = self.publish(writer, RUN2_AT, ['alpha', 'beta', 'gamma', 'delta'],
                                 dict(beta=dict(status='rate_limited', reason='429 on robots.txt'),
                                      delta=dict(status='skipped', rows=None, priced=None)),
                                 only={'alpha', 'beta', 'delta'})
        self.store = ReadOnlyStore(ov.read_only_url(f'sqlite:///{self.db}'))   # as open_store opens it
        self.addCleanup(self.store.engine.dispose)

    def publish(self, store, when, shop_ids, status, only=None):
        folder = self.tmp / f'run-{when:%Y%m%d%H%M}'
        folder.mkdir()
        for sid in shop_ids:
            shop_file(folder, sid, when)
        report = {sid: dict(status.get(sid, dict(status='ok', rows=len(ROWS[sid]), priced=1))) for sid in shop_ids}
        run_id = store.begin(mode='daily', trigger='schedule', now=when)
        store.publish(folder, report=report, run_id=run_id, now=when + timedelta(minutes=40), only=only)
        return run_id

    def view(self, store='default', github=None, **kw):
        return ov.catalogue_view(DIRECTORY, self.store if store == 'default' else store, github or health_github(),
                                 now=NOW, **kw)

    def search(self, **kw):
        return ov.search_products(ov.latest_files(self.store, DIRECTORY), now=NOW, **kw)

    def local_folder(self) -> Path:
        """The latest catalogue fetched into a local folder, as ``catalog_store fetch`` does before a run."""
        folder = self.tmp / 'local'
        writer = cs.CatalogStore(f'sqlite:///{self.db}')
        self.addCleanup(writer.engine.dispose)
        writer.fetch(folder, only={'alpha', 'beta', 'delta'})
        return folder


class CatalogueViewTests(CatalogueCase):
    def test_every_directory_shop_with_its_flags_and_the_runs_and_snapshots_of_the_last_7_days(self):
        view = self.view()
        self.assertEqual([], view['errors'])
        shops = {s['shop_id']: s for s in view['shops']}
        self.assertEqual(['alpha', 'beta', 'gamma', 'delta'], list(shops))
        self.assertEqual(['live', 'trial', 'disabled', 'live'], [s['state'] for s in shops.values()])
        self.assertFalse(shops['delta']['nightly_refresh'])
        self.assertEqual('turned off after #9', shops['gamma']['notes'])
        self.assertEqual([self.run2, self.run1], [r['run_id'] for r in view['runs']])   # the old run is out
        self.assertEqual(dict(shops=4, fresh=1), {k: view['runs'][0][k] for k in ('shops', 'fresh')})
        alpha = shops['alpha']['runs']
        self.assertEqual([self.run2, self.run1], [r['run_id'] for r in alpha])
        self.assertEqual('ok', alpha[0]['read']['status'])
        self.assertEqual(dict(rows=4, priced=3, fresh=True, fetched_at=RUN2_AT.isoformat()), alpha[0]['snapshot'])
        beta = shops['beta']['runs'][0]
        self.assertEqual(('rate_limited', '429 on robots.txt'), (beta['read']['status'], beta['read']['reason']))
        self.assertFalse(beta['snapshot']['fresh'])
        gamma = shops['gamma']['runs'][0]   # disabled before run 2: recorded as retired, no snapshot
        self.assertEqual(('retired', False, None),
                         (gamma['read']['status'], gamma['read']['published'], gamma['snapshot']))
        delta = shops['delta']['runs'][0]
        self.assertEqual('skipped', delta['read']['status'])
        self.assertIsNone(delta['read']['rows'])   # the report did not count it: unknown, not 0
        self.assertEqual(dict(active=False), view['evaluation_lock'])
        self.assertEqual([], view['not_in_directory'])

    def test_alerts_repair_pull_requests_and_repair_comments_are_matched_to_their_shop(self):
        view = self.view()
        shops = {s['shop_id']: s for s in view['shops']}
        self.assertEqual(dict(number=318, url='https://github.com/o/r/issues/318'), view['health_issue'])
        beta = shops['beta']
        self.assertEqual([('read_status', 'rate_limited', 'RUN2')],   # the comment by a person is not an alert
                         [(a['check'], a['value'], a['run_id']) for a in beta['alerts']])
        pr = beta['repair_pull_requests']
        self.assertEqual([(400, 'read_status', 'RUN2')], [(p['number'], p['check'], p['run_id']) for p in pr])
        self.assertEqual(['https://github.com/o/r/issues/318#issuecomment-5'],
                         [c['url'] for c in beta['repair_comments']])
        alpha_pr = shops['alpha']['repair_pull_requests']
        self.assertEqual([(401, 'row_count', None)], [(p['number'], p['check'], p['run_id']) for p in alpha_pr])
        self.assertEqual([], shops['gamma']['alerts'])   # read, and there were none
        self.assertEqual([], shops['alpha']['alerts'])   # its only alert was posted before the window
        self.assertEqual({None, 'retired_shop'}, {a['shop_id'] for a in view['other_alerts']})

    def test_a_named_alert_issue_is_the_one_whose_comments_are_read(self):   # CATALOG_HEALTH_ISSUE or --issue
        github = health_github()
        named = self.view(github=github, health_issue=999)
        self.assertEqual([('comments', 999)], [c for c in github.calls if c[0] == 'comments'])
        self.assertEqual(dict(number=999, url=None), named['health_issue'])   # not an open catalogue-health issue
        shops = {s['shop_id']: s for s in named['shops']}
        self.assertEqual([('read_status', 'failed', 'RUN1')],
                         [(a['check'], a['value'], a['run_id']) for a in shops['gamma']['alerts']])
        self.assertEqual([], shops['beta']['alerts'])   # #318's alerts are not mixed in

    def test_a_run_still_in_progress_has_unknown_counts(self):
        started = cs.CatalogStore(f'sqlite:///{self.db}')
        self.addCleanup(started.engine.dispose)
        run_id = started.begin(mode='daily', trigger='schedule', now=NOW - timedelta(minutes=10))   # not published
        run = self.view()['runs'][0]
        self.assertEqual(run_id, run['run_id'])
        self.assertEqual(dict(finished_at=None, shops=None, fresh=None, errors=None),
                         {k: run[k] for k in ('finished_at', 'shops', 'fresh', 'errors')})

    def test_a_source_that_cannot_be_read_is_unknown_and_says_why(self):
        view = self.view(store=None, github=health_github(fail=True))
        self.assertEqual(4, len(view['shops']))   # the directory is still listed
        for key in ('runs', 'evaluation_lock', 'health_issue', 'other_alerts', 'not_in_directory'):
            self.assertIsNone(view[key], key)
        for shop in view['shops']:
            for key in ('runs', 'alerts', 'repair_pull_requests', 'repair_comments'):
                self.assertIsNone(shop[key], key)   # unknown, never an empty list
        self.assertTrue(any('TECHSCOUT_CATALOG_URL' in e for e in view['errors']), view['errors'])
        self.assertIn('github: the gh command is not installed', view['errors'])

    def test_a_database_error_leaves_the_runs_unknown(self):
        missing = self.tmp / 'no-such.db'
        empty = cs.CatalogStore(ov.read_only_url(f'sqlite:///{missing}'))   # every read fails
        self.addCleanup(empty.engine.dispose)
        view = self.view(store=empty)
        self.assertIsNone(view['runs'])
        self.assertIsNone(view['shops'][0]['runs'])
        self.assertTrue(view['errors'][0].startswith('catalogue: OperationalError'), view['errors'])
        self.assertFalse(missing.exists())   # opened read-only: a missing file is not created

    def test_views_are_plain_json_with_utc_times(self):
        assert_plain(self, self.view(), at_least=20)
        assert_plain(self, self.search(), at_least=12)


class ProductSearchTests(CatalogueCase):
    def test_the_latest_snapshot_of_each_enabled_shop_is_searched_by_title_words(self):
        found = self.search(title='iphone 15')
        self.assertEqual([], found['errors'])
        self.assertEqual(3, found['snapshots'])   # gamma is disabled
        self.assertEqual(['iPhone 15 128GB', 'Apple iPhone 15 128GB Black', 'Apple iPhone 15 Pro 256GB'],
                         [p['title'] for p in found['products']])   # by currency, then cheapest first
        top = found['products'][1]
        self.assertEqual(('799.00', 'USD', True, 'new'),
                         (top['price'], top['currency'], top['in_stock'], top['condition']))
        self.assertEqual(dict(run_id=self.run2, fetched_at=RUN2_AT.isoformat()), top['snapshot'])

    def test_price_currency_shop_and_stock_filters(self):
        cheap = self.search(min_price=Decimal('500'), max_price=Decimal('1000'), currency='usd')
        self.assertEqual(['Dell U2723QE monitor', 'Apple iPhone 15 128GB Black'],
                         [p['title'] for p in cheap['products']])
        self.assertEqual(('500', '1000'), (cheap['query']['min_price'], cheap['query']['max_price']))
        self.assertEqual(['Apple iPhone 15 Pro 256GB'], [p['title'] for p in self.search(stock='out')['products']])
        self.assertEqual(['Samsung Galaxy S24'], [p['title'] for p in self.search(stock='unknown')['products']])
        self.assertEqual(['iPhone 15 128GB'], [p['title'] for p in self.search(shop='beta')['products']])
        limited = self.search(limit=2)
        self.assertEqual((6, 2), (limited['matches'], len(limited['products'])))
        with self.assertRaises(ValueError):
            self.search(stock='maybe')

    def test_a_missing_or_zero_price_is_unknown_never_zero(self):
        rows = {p['title']: p for p in self.search(shop='alpha')['products']}
        self.assertIsNone(rows['Samsung Galaxy S24']['price'])
        self.assertIsNone(rows['Sony WH-1000XM5']['price'])   # "0" is a call-for-price placeholder
        priced = [p['title'] for p in self.search(shop='alpha', max_price=Decimal('5000'))['products']]
        self.assertEqual(['Apple iPhone 15 128GB Black', 'Apple iPhone 15 Pro 256GB'], priced)

    def test_a_local_catalogue_folder_gives_the_same_answer(self):
        local = ov.search_products(ov.folder_files(self.local_folder()), title='iphone 15', now=NOW)
        self.assertEqual(self.search(title='iphone 15')['products'], local['products'])


class CatalogueNoWriteTests(CatalogueCase):
    """Nothing in the overview changes the catalogue or GitHub."""

    def test_the_catalogue_is_only_read(self):
        before = digest(self.db)
        seen = statements(self.store.engine)
        github = health_github()
        view = self.view(github=github)
        found = self.search(title='iphone')
        self.assertEqual(([], []), (view['errors'], found['errors']))
        self.assertTrue(seen)
        self.assertEqual([], [s for s in seen if not READ_SQL.match(s)])
        self.assertEqual(before, digest(self.db))   # the database file is byte for byte the same
        self.assertEqual({'issues', 'comments', 'pulls'}, {c[0] for c in github.calls})

    def test_a_sqlite_database_is_opened_read_only(self):
        url = ov.read_only_url(f'sqlite:///{self.db}')
        self.assertIn('mode=ro', url)
        store = cs.CatalogStore(url)   # the real class: only the database can refuse here
        self.addCleanup(store.engine.dispose)
        with self.assertRaisesRegex(Exception, 'readonly database'):
            store.begin(mode='daily', trigger='manual')
        for neon in ('postgresql://u:p@db.example/x', 'postgresql+psycopg://u:p@db.example/x'):   # Neon's form, too
            self.assertEqual('postgresql+psycopg://u:p@db.example/x', ov.read_only_url(neon))
        neon = 'postgresql://u:p@db.example/x'   # PostgreSQL is made read-only on the engine (nothing connects here)
        with mock.patch.dict(os.environ, {cs.ENV: neon, ov.LEDGER_URL_ENV: neon}):
            engines = [ov.open_store().engine, ov.open_ledger().engine]
        for engine in engines:
            self.addCleanup(engine.dispose)
            self.assertEqual('psycopg', engine.dialect.driver)
            self.assertIs(True, engine.get_execution_options().get('postgresql_readonly'))

    def assert_reads_and_refuses_writes(self, url):
        store = cs.CatalogStore(ov.read_only_url(url))
        self.addCleanup(store.engine.dispose)
        self.assertEqual(3, len(store.runs()))   # the fixture's three published runs
        with self.assertRaisesRegex(Exception, 'readonly database'):
            store.begin(mode='daily', trigger='manual')

    def test_a_url_that_is_already_a_sqlite_uri_keeps_its_path_and_is_forced_read_only(self):
        url = f'sqlite:///file:{self.db.as_posix()}?mode=rwc&uri=true'   # SQLAlchemy's documented URI form
        self.assertNotIn('file%3Afile', ov.read_only_url(url))
        self.assertIn('mode=ro', ov.read_only_url(url))
        self.assert_reads_and_refuses_writes(url)

    @unittest.skipUnless(os.name == 'nt', 'Windows share paths')
    def test_a_windows_share_path_keeps_its_server_name(self):
        drive, rest = os.path.splitdrive(str(self.db.resolve()))
        share = f"//localhost/{drive.rstrip(':')}$" + rest.replace('\\', '/')
        if not os.path.exists(share):
            self.skipTest('the administrative share of this drive is not reachable')
        for path in (share, share.replace('/', '\\')):   # sqlite://///localhost/C$/... and the backslash form
            with self.subTest(path=path):
                self.assert_reads_and_refuses_writes(f'sqlite:///{path}')

    def test_the_github_reader_only_sends_get_requests(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            if '/comments?' in argv[-1]:
                answer = [raw_comment(1, health.Alert('beta', 'row_count', 3, 'R', 'x').comment())]
            elif '/pulls?' in argv[-1]:
                answer = [raw_pull(400, 'repair/beta-row_count-R')]
            else:
                answer = [raw_issue(318, 'Alert log', label='catalogue-health')]
            return SimpleNamespace(returncode=0, stdout=json.dumps(answer), stderr='')
        view = self.view(github=ov.GitHubReader('o/r', run=run))
        self.assertEqual([], view['errors'])
        beta = next(s for s in view['shops'] if s['shop_id'] == 'beta')
        self.assertEqual(['row_count'], [a['check'] for a in beta['alerts']])
        self.assertEqual(3, len(calls))
        for argv in calls:
            self.assertEqual(['gh', 'api', '--method', 'GET'], argv[:4])
            self.assertTrue(argv[4].startswith('/repos/o/r/'), argv)
        self.assertEqual([], [n for n in vars(ov.GitHubReader)
                              if re.match(r'(post|put|patch|delete|create|comment$|merge|close|edit|add|label)', n)])

    def test_github_failures_are_reported_not_raised(self):
        def missing(argv, **kw):
            raise FileNotFoundError('gh')

        def refused(argv, **kw):
            return SimpleNamespace(returncode=1, stdout='', stderr='gh: Bad credentials (HTTP 401)\n')
        for run, why in ((missing, 'the gh command is not installed'),
                         (refused, 'gh api failed: gh: Bad credentials')):
            view = self.view(github=ov.GitHubReader('o/r', run=run))
            self.assertTrue(any(e.startswith(f'github: {why}') for e in view['errors']), view['errors'])
            self.assertIsNone(view['shops'][0]['alerts'])


class CommandTests(CatalogueCase):
    def run_main(self, argv, env):
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out):
            code = ov.main(argv)
        return code, json.loads(out.getvalue())

    def test_products_from_a_folder(self):
        code, found = self.run_main(['products', '--folder', str(self.local_folder()), '--title', 'iphone',
                                     '--max-price', '900', '--currency', 'USD'], {})
        self.assertEqual(0, code)
        self.assertEqual(['Apple iPhone 15 128GB Black'], [p['title'] for p in found['products']])

    def test_without_a_database_the_command_says_so_and_exits_1(self):
        unset = {ov.LEDGER_URL_ENV: '', ov.LEDGER_PROJECT_ENV: '', cs.ENV: ''}   # the real ones are never used
        code, spend = self.run_main(['spend'], unset)
        self.assertEqual(1, code)
        self.assertIsNone(spend['campaign'])
        code, found = self.run_main(['products', '--title', 'iphone'], unset)
        self.assert_unread(code, found)
        self.assertIn('TECHSCOUT_CATALOG_URL', found['errors'][0])

    def assert_unread(self, code, found):
        """The catalogue itself could not be read: exit 1, and unknown (null), never an empty catalogue."""
        self.assertEqual(1, code)
        self.assertEqual(dict(snapshots=None, matches=None, products=None),
                         {k: found[k] for k in ('snapshots', 'matches', 'products')})
        self.assertTrue(found['errors'])

    def test_a_corrupt_shop_file_is_reported_and_the_others_are_searched(self):
        folder = self.tmp / 'no-manifest'   # written by a local catalog refresh: no _snapshot.json
        folder.mkdir()
        shop_file(folder, 'alpha', RUN2_AT)
        (folder / 'beta.json').write_text('{not json', encoding='utf-8')
        code, found = self.run_main(['products', '--folder', str(folder), '--title', 'iphone 15'], {})
        self.assertEqual(1, code)
        self.assertEqual(['beta: the snapshot is not a catalogue file'], found['errors'])
        self.assertEqual(['Apple iPhone 15 128GB Black', 'Apple iPhone 15 Pro 256GB'],
                         [p['title'] for p in found['products']])
        self.assertEqual(dict(run_id=None, fetched_at=RUN2_AT.isoformat()),   # the file's own read time
                         found['products'][0]['snapshot'])

    def test_a_shop_files_time_that_is_not_an_iso_time_is_unknown(self):
        for bad in (0, 1764460800, 1e300, '2026-11-30 10:00', None):
            with self.subTest(fetched_at=bad):
                folder = self.tmp / f'bad-time-{abs(hash(str(bad)))}'
                folder.mkdir()
                shop_file(folder, 'alpha', RUN2_AT)
                path = folder / 'alpha.json'
                data = json.loads(path.read_text(encoding='utf-8'))
                data['fetched_at'] = bad
                path.write_text(json.dumps(data), encoding='utf-8')
                code, found = self.run_main(['products', '--folder', str(folder), '--title', 'iphone 15'], {})
                self.assertEqual(0, code)
                self.assertTrue(found['products'])
                self.assertIsNone(found['products'][0]['snapshot']['fetched_at'])

    def test_a_rows_read_time_that_is_not_an_iso_time_is_unknown_not_1970(self):
        for bad in (0, 1e300):
            with self.subTest(read_at=bad):
                folder = self.tmp / f'bad-read-{abs(hash(str(bad)))}'
                folder.mkdir()
                shop_file(folder, 'alpha', RUN2_AT)
                shop_file(folder, 'beta', RUN1_AT)
                path = folder / 'alpha.json'
                data = json.loads(path.read_text(encoding='utf-8'))
                for row in data['rows']:
                    row['read_at'] = bad
                path.write_text(json.dumps(data), encoding='utf-8')
                code, found = self.run_main(['products', '--folder', str(folder), '--title', 'iphone 15'], {})
                self.assertEqual(0, code)   # printed as JSON, no crash on 1e300
                read = {p['shop_id']: p['read_at'] for p in found['products']}
                self.assertIsNone(read['alpha'])
                self.assertEqual('2026-11-29T01:30:00+00:00', read['beta'])

    def test_a_missing_or_empty_folder_is_an_error_not_an_empty_catalogue(self):
        (self.tmp / 'empty').mkdir()
        for folder, why in ((self.tmp / 'no-such-folder', 'no catalogue folder'),
                            (self.tmp / 'empty', 'no shop files')):
            code, found = self.run_main(['products', '--folder', str(folder)], {})
            self.assert_unread(code, found)
            self.assertEqual(1, len(found['errors']))
            self.assertIn(why, found['errors'][0])

    def test_a_missing_sqlite_database_is_reported_and_not_created(self):
        ledger, catalogue = self.tmp / 'no-ledger.db', self.tmp / 'no-catalogue.db'
        env = {ov.LEDGER_URL_ENV: f'sqlite:///{ledger}', ov.LEDGER_PROJECT_ENV: '', cs.ENV: f'sqlite:///{catalogue}'}
        code, spend = self.run_main(['spend'], env)
        self.assertEqual(1, code)
        self.assertTrue(spend['errors'][0].startswith('ledger: OperationalError'), spend['errors'])
        with mock.patch.object(ov.shop_dir, 'load', lambda: DIRECTORY):
            code, found = self.run_main(['products'], env)
        self.assert_unread(code, found)
        self.assertTrue(found['errors'][0].startswith('catalogue: OperationalError'), found['errors'])
        self.assertEqual((False, False), (ledger.exists(), catalogue.exists()))

    def test_a_malformed_database_url_still_prints_json(self):
        env = {ov.LEDGER_URL_ENV: 'not-a-url', ov.LEDGER_PROJECT_ENV: '', cs.ENV: 'not-a-url'}
        code, spend = self.run_main(['spend'], env)
        self.assertEqual(1, code)
        self.assertIsNone(spend['campaign'])
        self.assertEqual(1, len(spend['errors']))
        self.assertTrue(spend['errors'][0].startswith('ledger: ArgumentError'), spend['errors'])
        code, found = self.run_main(['products'], env)
        self.assert_unread(code, found)
        self.assertTrue(found['errors'][0].startswith('catalogue: ArgumentError'), found['errors'])
        with mock.patch.object(ov, 'GitHubReader', health_github), mock.patch.object(ov.shop_dir, 'load',
                                                                                    lambda: DIRECTORY):
            code, view = self.run_main(['catalogue'], env)
        self.assertEqual(1, code)
        self.assertEqual(1, len(view['errors']))
        self.assertTrue(view['errors'][0].startswith('catalogue: ArgumentError'), view['errors'])
        self.assertIsNone(view['runs'])
        self.assertEqual(4, len(view['shops']))


# ---- shop-review queue ---------------------------------------------------------------------------------
def record(shop_id, origin, name, *, delivery=(), marketplace=(), phones=15, decision=None):
    """A contract-2 evidence record: a Lebanese phone, USD, a readable Shopify listing and ``phones`` phones."""
    items = [dict(url=f'{origin}/products/galaxy-a{i}', title=f'Samsung Galaxy A{i} phone 128GB', price='199.00',
                  categories=['Phones']) for i in range(phones)]
    return dict(contract=2, shop_id=shop_id, name=name, origin=origin, provenance='One Souq store list, 29 Nov 2026',
                provenance_key='onesouq-2026-11-29', checked_at='2026-11-29T12:00:00Z',
                pages=[dict(url=origin + '/', sha256='0' * 64, read_at='2026-11-29T12:00:01Z')],
                detected=dict(platform='shopify', robots='allow'),
                robots=dict(listing_url=origin + '/products.json', listing_allowed=True, disallow_all=False),
                evidence=dict(lebanese=[dict(kind='phone', url=origin + '/', quote='+961 1 234 567', where='text')],
                              currency=[dict(url=origin + '/meta.json', quote='"currency": "USD"')],
                              delivery=[dict(url=origin + '/pages/shipping', quote=q) for q in delivery],
                              marketplace=[dict(url=origin + '/', quote=q, where='text') for q in marketplace]),
                products=dict(source='shopify', listing_pages=1, items=items), errors=[], decision=decision or {})


class ReviewQueueTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        records = [record('cedar_phones', 'https://cedarphones.example', 'Cedar Phones',
                          delivery=['We ship worldwide within 5 days.']),
                   record('market_hub', 'https://www.markethub.example', 'Market Hub',
                          delivery=['We deliver all over Lebanon within 2 to 3 working days.'],
                          marketplace=['Become a seller on Market Hub today'], phones=3,
                          decision=dict(passed=True, failed=[], unclear=[]))]   # a stored verdict, not trusted
        for r in records:
            (self.folder / f"{r['shop_id']}.json").write_text(json.dumps(r), encoding='utf-8')
        (self.folder / 'approved.json').write_text(json.dumps(dict(approved=[])), encoding='utf-8')   # not a record
        self.approved = [dict(shop_id='cedar_phones', checks=['delivery'], issue=350, approved_by='Ahmad860187')]
        self.registry = [dict(shop_id='alpha', name='Alpha', origin='https://alpha.example')]
        self.github = FakeGitHub(issues=[
            raw_issue(350, '[shop-review] cedarphones.example: unclear on the admission contract (delivery)',
                      'The shop discovery agent found Cedar Phones.\n\n**Proposed: approve.**', author='bot'),
            raw_issue(351, 'Shops: Market Hub review', 'Record `market_hub`. Recommendation: reject.', pull=True),
            raw_issue(352, '[shop-review] unknownshop.example: failed', 'No record was committed.'),
            raw_issue(353, 'Catalogue alert log', label='catalogue-health')])

    def queue(self, github=None):
        return ov.review_queue(github or self.github, folder=self.folder, registry=self.registry, blocked=[],
                               approved=self.approved, eval_text='', now=NOW)

    def test_failed_and_unclear_checks_and_their_evidence_come_before_the_recommendation(self):
        queue = self.queue()
        self.assertEqual([], queue['errors'])
        self.assertEqual([350, 351, 352], [i['number'] for i in queue['items']])
        item = queue['items'][0]
        self.assertLess(list(item).index('shops'), list(item).index('recommendation'))   # the order screens use
        self.assertEqual('https://github.com/o/r/issues/350', item['url'])
        shop = item['shops'][0]
        self.assertEqual('cedar_phones', shop['shop_id'])
        self.assertEqual('checks', [k for k in shop if k not in ('shop_id', 'name', 'origin', 'record', 'contract',
                                                                  'checked_at')][0])
        self.assertEqual([('delivery', 'unclear')], [(c['check'], c['state']) for c in shop['checks']])
        self.assertEqual([dict(url='https://cedarphones.example/pages/shipping',
                               quote='We ship worldwide within 5 days.')], shop['checks'][0]['evidence'])
        self.assertIn('lebanese', shop['passed_checks'])
        self.assertEqual([dict(issue=350, checks=['delivery'], approved_by='Ahmad860187')], shop['waivers'])
        self.assertIsNone(shop['in_directory'])
        self.assertEqual(dict(source='issue description', author='bot',
                              text='The shop discovery agent found Cedar Phones.\n\n**Proposed: approve.**'),
                         item['recommendation'])

    def test_checks_are_re_derived_and_the_stored_verdict_is_not_trusted(self):
        item = self.queue()['items'][1]
        self.assertEqual('pull_request', item['kind'])
        shop = item['shops'][0]
        self.assertFalse(shop['passed'])
        self.assertEqual(['products', 'own_stock'], [c['check'] for c in shop['checks']])
        self.assertEqual(dict(phones=3, laptops=0, tablets=0, monitors=0, audio=0),
                         shop['checks'][0]['evidence']['by_category'])
        self.assertIn('Become a seller', shop['checks'][1]['evidence'][0]['quote'])

    def test_an_issue_naming_no_committed_record_is_listed_with_a_note(self):
        item = self.queue()['items'][2]
        self.assertEqual([], item['shops'])
        self.assertIn('no committed evidence record', item['note'])

    def test_github_unavailable_means_no_queue_rather_than_an_empty_one(self):
        queue = self.queue(FakeGitHub(fail=True))
        self.assertIsNone(queue['items'])
        self.assertEqual(['github: the gh command is not installed'], queue['errors'])

    def test_the_queue_reads_the_records_and_writes_nothing(self):
        before = digest(self.folder)
        self.assertEqual(3, len(self.queue()['items']))
        self.assertEqual(before, digest(self.folder))
        self.assertEqual([('issues', 'shop-review', 'open')], self.github.calls)   # FakeGitHub refuses writes

    def test_the_queue_is_plain_json_with_utc_times(self):
        assert_plain(self, self.queue(), at_least=8)


# ---- spend ---------------------------------------------------------------------------------------------
class LedgerCase(unittest.TestCase):
    """A fixture ledger: one catalogue run (alpha: 10 booked, 3 returned; beta: 4), shop-discovery reads, two
    scout runs (one with a call whose answer was lost), a repair job, and a scout run outside the window."""
    RUN = '20261129T011700Z-abc123'

    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.url = os.environ.get('TEST_DATABASE_URL') or f'sqlite:///{self.tmp / "ledger.db"}'
        migrate(self.url, 'base')
        migrate(self.url)
        self.storage = Storage(self.url, self.tmp / 'evidence')
        self.addCleanup(migrate, self.url, 'base')
        self.addCleanup(self.storage.engine.dispose)
        self.now = RUN1_AT
        self.ledger = Ledger(self.storage, 'test-campaign', fixture=True, clock=lambda: self.now)
        self.ledger.provision()
        alpha = self.ledger.open_catalogue(f'catalogue:{self.RUN}:alpha')
        alpha.release(alpha.book('alpha', 10, 30)[7:])
        self.ledger.open_catalogue(f'catalogue:{self.RUN}:beta').book('beta', 4, 30)
        reads = self.ledger.open_catalogue('catalogue:discovery-2026-11-29:shop_example', discovery=True)
        reads.book('shop_example', 2)
        self.now = RUN1_AT + timedelta(hours=10)
        job = self.ledger.open_job('scout-a', 'buyer')
        known = job.reserve('model', Charge(Decimal('0.02')), 30)
        known.record(dict(actual_model='vendor/model-x', billing='known'))
        known.dispatch()
        known.complete(Decimal('0.0123'), 1.2)
        lost = job.reserve('model', Charge(Decimal('0.05')), 30)
        lost.dispatch()
        lost.uncertain()   # the answer was lost: the whole bound stays charged and the real cost is unknown
        self.settle(self.ledger.open_job('scout-b', 'buyer'), '0.03', '0.01')
        self.settle(self.ledger.open_job('repair:beta:read_status:x:20261129:a1', 'maintenance',
                                         envelope=dict(calls=12, seconds=300, usd='0.50')), '0.03', '0.02')
        self.now = OLD_AT
        self.settle(self.ledger.open_job('scout-old', 'buyer'), '0.04', '0.04')
        self.reader = ov.LedgerReader.from_url(self.url, 'test-campaign')
        self.addCleanup(self.reader.engine.dispose)

    @staticmethod
    def settle(job, bound: str, actual: str) -> None:
        attempt = job.reserve('model', Charge(Decimal(bound)), 30)
        attempt.dispatch()
        attempt.complete(Decimal(actual), 1.0)

    def spend(self, reader='default'):
        return ov.spend_view(self.reader if reader == 'default' else reader, now=NOW)


class SpendViewTests(LedgerCase):
    def test_fetch_spend_per_catalogue_run(self):
        view = self.spend()
        self.assertEqual([], view['errors'])
        self.assertEqual([self.RUN], [r['run_id'] for r in view['catalogue_runs']])   # discovery reads apart
        run = view['catalogue_runs'][0]
        self.assertEqual(dict(shops=2, fetches=11, returned_unused=3, model_calls=0, usd='0',
                              by_shop=dict(alpha=7, beta=4), first_read_at=RUN1_AT.isoformat()),
                         {k: run[k] for k in ('shops', 'fetches', 'returned_unused', 'model_calls', 'usd', 'by_shop',
                                              'first_read_at')})

    def test_model_spend_per_scout_run_with_unknown_costs_left_unknown(self):
        runs = {r['run_id']: r for r in self.spend()['scout_runs']}
        self.assertEqual({'scout-a', 'scout-b'}, set(runs))   # the 10-day-old run is outside the window
        a = runs['scout-a']
        self.assertEqual(dict(model_calls=2, calls=2, settled_usd='0.0123', unsettled_usd='0.05',
                              charged_usd='0.0623', actual_usd=None, unsettled_calls=1, shop_reads=None,
                              models=['vendor/model-x'], started_at=(RUN1_AT + timedelta(hours=10)).isoformat()),
                         {k: v for k, v in a.items() if k != 'run_id'})
        self.assertEqual(('0.01', '0.01'), (runs['scout-b']['actual_usd'], runs['scout-b']['charged_usd']))

    def test_an_unreadable_shop_directory_leaves_the_daily_limits_unknown(self):
        with mock.patch.object(ov, 'daily_cap', side_effect=OSError('no directory')):
            budgets = {b['scope']: b for b in self.spend()['budgets']}
        self.assertIsNone(budgets['catalogue:2026-11-29']['limits'])
        self.assertEqual(11, budgets['catalogue:2026-11-29']['used']['fetches'])

    def test_other_jobs_budgets_and_the_campaign(self):
        with mock.patch.object(ov, 'daily_cap', return_value=4321):
            view = self.spend()
        other = {o['kind']: o for o in view['other_jobs']}
        self.assertEqual((1, '0.02'), (other['maintenance']['jobs'], other['maintenance']['charged_usd']))
        self.assertEqual(2, other['discovery-reads']['fetches'])
        project = Decimal(self.ledger.snapshot()['scopes']['project'][3])
        self.assertEqual(Decimal('0.1323'), project)   # every call, the old run's included
        self.assertEqual(dict(project='test-campaign', blocked=False, budget_usd='700', charged_usd='0.1323',
                              left_usd='699.8677'),
                         {k: view['campaign'][k] for k in ('project', 'blocked', 'budget_usd', 'charged_usd',
                                                           'left_usd')})
        budgets = {b['scope']: b for b in view['budgets']}
        self.assertEqual([], [s for s in budgets if s.startswith('buyer:')])   # those are the scout runs
        self.assertEqual(11, budgets['catalogue:2026-11-29']['used']['fetches'])
        self.assertEqual(4321, budgets['catalogue:2026-11-29']['limits']['fetches'])
        self.assertEqual('3', budgets['maintenance:2026-11-29']['limits']['usd'])
        self.assertEqual(dict(usd='700'), budgets['project']['limits'])
        self.assertIn('openrouter.ai', view['dashboards']['model_credits']['url'])
        self.assertIn('neon.tech', view['dashboards']['database']['url'])

    def test_without_the_ledger_spend_is_unknown_never_zero(self):
        empty = self.tmp / 'empty.db'
        sqlite = create_engine(f'sqlite:///{empty}')   # a database with no ledger tables
        with sqlite.connect():
            pass
        sqlite.dispose()
        broken = ov.LedgerReader.from_url(f'sqlite:///{empty}')
        self.addCleanup(broken.engine.dispose)
        for view in (self.spend(reader=None), self.spend(reader=broken),
                     self.spend(reader=ov.LedgerReader(self.reader.engine, 'another-campaign'))):
            for key in ('campaign', 'budgets', 'catalogue_runs', 'scout_runs', 'other_jobs'):
                self.assertIsNone(view[key], key)
            self.assertEqual(1, len(view['errors']), view['errors'])
            self.assertTrue(view['dashboards'])   # the links still help

    def test_an_error_never_shows_the_connection_string(self):
        url = 'postgresql://reader:s3cret-pw@db.example/ledger'
        with mock.patch.dict(os.environ, {ov.LEDGER_URL_ENV: url}):
            line = ov.failure('ledger', RuntimeError(f'cannot reach {url}'))
        self.assertNotIn('s3cret-pw', line)
        self.assertTrue(line.startswith('ledger: RuntimeError: cannot reach'))

    def test_the_ledger_is_only_read(self):
        before = self.ledger.snapshot()
        file_before = digest(self.tmp / 'ledger.db') if self.url.startswith('sqlite') else None
        seen = statements(self.reader.engine)
        self.assertEqual([], self.spend()['errors'])
        self.assertTrue(seen)
        self.assertEqual([], [s for s in seen if not READ_SQL.match(s)])
        self.assertEqual(before, self.ledger.snapshot())
        if file_before is not None:
            self.assertEqual(file_before, digest(self.tmp / 'ledger.db'))

    def test_the_spend_view_is_plain_json_with_utc_times_and_decimal_strings(self):
        assert_plain(self, self.spend(), at_least=15)



class TrialCheckTests(unittest.TestCase):
    """A trial shop whose first full read finished below the product rule needs a products waiver to go live
    (shop_decision.approve); the review queue must offer it even when the admission contract passed (#616)."""

    VERDICT = {'failed': [], 'unclear': [], 'passed': True, 'checks': {}}

    def record(self, **first):
        return {'name': 'Gamma', 'origin': 'https://gamma.example', 'trial': {'first_read': first}}

    def test_a_trial_shop_below_the_product_rule_gets_a_failed_products_check(self):
        record = self.record(status='ok', reason='too few phones', priced_by_category={'phones': 2})
        review = ov.shop_review('gamma', record, self.VERDICT, {'shop_id': 'gamma', 'trial': True}, [])
        self.assertEqual([(c['check'], c['state']) for c in review['checks']], [('products', 'failed')])
        self.assertEqual(review['checks'][0]['evidence']['first_read']['priced_by_category'], {'phones': 2})

    def test_no_trial_check_when_the_read_passed_did_not_finish_or_the_shop_is_not_on_trial(self):
        big = {c: 500 for c in ov.adm.CATEGORIES}
        cases = [(self.record(status='ok', priced_by_category=big), {'trial': True}),
                 (self.record(status='failed', reason='timeout'), {'trial': True}),
                 (self.record(status='ok', priced_by_category={}), {'trial': False}),
                 (self.record(status='ok', priced_by_category={}), None)]
        for record, entry in cases:
            with self.subTest(entry=entry, first=record['trial']['first_read']):
                self.assertEqual(ov.shop_review('gamma', record, self.VERDICT, entry, [])['checks'], [])

    def test_a_contract_products_failure_is_not_listed_twice(self):
        verdict = {'failed': ['products'], 'unclear': [], 'passed': False,
                   'checks': {'products': {'state': 'failed', 'reason': 'few', 'by_category': {}}}}
        record = self.record(status='ok', priced_by_category={})
        review = ov.shop_review('gamma', record, verdict, {'trial': True}, [])
        self.assertEqual([c['check'] for c in review['checks']], ['products'])


if __name__ == '__main__':
    unittest.main()
