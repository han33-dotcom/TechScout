"""Catalogue reads in the shared ledger, save-as-it-goes and the evaluation guard (#324).

Synthetic shops and a fixture ledger (SQLite, or the disposable TEST_DATABASE_URL Postgres as in CI).
No retailer, live ledger or catalogue database is contacted.
"""
from __future__ import annotations

import contextlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest import mock

import httpx2

from app.accounting import FIXTURE_CATALOGUE_CAP, LIMITS, SHOP_LIMITS, BudgetDenied, Charge, Ledger, ShopLimits
from app.scout.catalog_budget import CATCH_UP_WEEKLY
from app.contracts import SourceLimits
from app.scout import catalog_refresh as cr
from app.scout import web as web_mod
from app.scout.catalog import main as catalog_main
from app.scout.shops import Shop
from app.scout.web import SafeWeb
from app.storage import Storage
from test_scout_catalog_refresh import ALLOW, PUBLIC, Clock, jsonld_page
from test_storage import migrate

START = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
SHOP = Shop('pagey', 'Pagey', 'https://pagey.example', platform='html', currency='USD', provenance='test')


class LedgerCase(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(TemporaryDirectory())
        self.url = os.environ.get('TEST_DATABASE_URL') or f'sqlite:///{Path(self.tmp) / "ledger.db"}'
        migrate(self.url, 'base')
        migrate(self.url)
        self.storage = Storage(self.url, Path(self.tmp) / 'evidence')
        self.addCleanup(migrate, self.url, 'base')
        self.addCleanup(self.storage.engine.dispose)
        self.now = START
        self.ledger = Ledger(self.storage, 'test-campaign', fixture=True, clock=lambda: self.now)
        self.ledger.provision()

    def scope(self, key):
        return self.ledger.snapshot()['scopes'].get(key)


class CatalogueLedgerTests(LedgerCase):
    def test_every_read_is_one_entry_in_its_own_daily_scope(self):
        job = self.ledger.open_catalogue('catalogue:run1:pagey')
        tokens = job.book('pagey', 5, 30)
        self.assertEqual(len(set(tokens)), 5)
        snap = self.ledger.snapshot()
        entries = [snap['attempts'][t] for t in tokens]
        self.assertEqual({(e['status'], e['source'], e['kind'], e['owner']) for e in entries},
                         {('booked', 'pagey', 'retrieval', None)})
        self.assertEqual(snap['scopes']['catalogue:2026-11-29'], [5, 0, 150_000, '0', 5])
        self.assertEqual(snap['scopes']['project'][0], 5)
        self.assertIsNone(snap['scopes'].get('maintenance:2026-11-29'))   # separate from the maintenance budget
        self.assertEqual(snap['jobs']['catalogue:run1:pagey']['booked'], 5)
        self.assertEqual(snap['jobs']['catalogue:run1:pagey']['policy'], 3)
        self.assertEqual(job.release(tokens[2:]), 3)
        self.assertEqual(self.scope('catalogue:2026-11-29'), [2, 0, 60_000, '0', 2])
        self.assertEqual(job.release(tokens[2:]), 0)   # releasing twice refunds once

    def test_budgets_are_sized_for_the_catch_up_and_daily_runs(self):
        # #538: a weekly catch-up allowance for a few new shops, and a daily cap calculated from the directory.
        self.assertEqual(LIMITS['catalogue:catch-up'][0], CATCH_UP_WEEKLY)
        self.assertGreaterEqual(CATCH_UP_WEEKLY, 20_000)
        self.assertIsNone(LIMITS['catalogue'][0])          # replaced by the calculated cap when booking
        with mock.patch('app.accounting.catalogue_daily_cap', return_value=1234) as cap:
            ledger = Ledger(self.ledger.storage, 'cap-check', fixture=True, clock=self.ledger.clock)
            self.assertEqual(ledger.catalogue_cap, FIXTURE_CATALOGUE_CAP)   # no directory read
            ledger._catalogue_cap = None                                     # as a configured ledger opens
            cap.assert_not_called()
            self.assertEqual((ledger.catalogue_cap, ledger.catalogue_cap), (1234, 1234))
            cap.assert_called_once()                                         # read at the first booking, once
        self.assertEqual(LIMITS['maintenance'][:3], (300, 30, 1_800_000))   # unchanged
        self.assertEqual(LIMITS['catalogue'][1], 0)   # never paid

    def test_the_daily_cap_is_the_calculated_one(self):
        wide = ShopLimits(requests_per_minute=10_000, concurrency=2, max_requests_per_run=100_000)
        self.ledger.catalogue_cap = 12
        day = self.ledger.open_catalogue('catalogue:d1:pagey')
        day.book('pagey', 12, 1, limits=wide)
        with self.assertRaisesRegex(BudgetDenied, 'catalogue:2026-11-29 exhausted: fetches'):
            day.book('pagey', 1, 1, limits=wide)

    def test_daily_budget_is_per_utc_day_and_the_catch_up_budget_is_separate(self):
        wide = ShopLimits(requests_per_minute=10_000, concurrency=2, max_requests_per_run=100_000)
        with mock.patch.dict(LIMITS, {'catalogue': (10, 0, None, '0', 10), 'catalogue:catch-up': (12, 0, None, '0', 12)}):
            day = self.ledger.open_catalogue('catalogue:d1:pagey')
            day.book('pagey', 10, 1, limits=wide)
            with self.assertRaisesRegex(BudgetDenied, 'catalogue:2026-11-29 exhausted: fetches'):
                day.book('pagey', 1, 1, limits=wide)
            other = self.ledger.open_catalogue('catalogue:d1:other')   # every shop shares the day's budget
            with self.assertRaisesRegex(BudgetDenied, 'exhausted'):
                other.book('other', 1, 1, limits=wide)
            catch = self.ledger.open_catalogue('catalogue:c1:pagey', catch_up=True)
            catch.book('pagey', 12, 1, limits=wide)
            with self.assertRaisesRegex(BudgetDenied, 'catalogue:catch-up:2026-W48 exhausted'):
                catch.book('pagey', 1, 1, limits=wide)
            self.now = START + timedelta(days=1)   # Monday 30 Nov: a new ISO week
            with self.assertRaisesRegex(BudgetDenied, 'catalogue:catch-up:2026-W48 exhausted'):
                catch.book('pagey', 1, 1, limits=wide)    # a job counts against the week it started in
            with self.assertRaisesRegex(BudgetDenied, 'catalogue:2026-11-29 exhausted'):
                day.book('pagey', 1, 1, limits=wide)      # a run counts against the day it started on
            self.ledger.open_catalogue('catalogue:d2:pagey').book('pagey', 10, 1, limits=wide)   # a new day
            fresh = self.ledger.open_catalogue('catalogue:c2:pagey', catch_up=True)
            fresh.book('pagey', 12, 1, limits=wide)       # the week's catch-up allowance starts again (#538)
        self.assertEqual(self.scope('catalogue:2026-11-30')[0], 10)
        self.assertEqual(self.scope('catalogue:catch-up:2026-W49')[0], 12)

    def test_discovery_reads_have_their_own_weekly_scope_that_a_full_catalogue_day_cannot_starve(self):
        wide = ShopLimits(requests_per_minute=10_000, concurrency=2, max_requests_per_run=100_000)
        self.assertLessEqual(LIMITS['discovery:reads'][0], 1000)   # a few hundred admission reads a week (#434)
        self.assertEqual(LIMITS['discovery:reads'][1], 0)          # never paid
        with mock.patch.dict(LIMITS, {'catalogue': (10, 0, None, '0', 10), 'discovery:reads': (12, 0, None, '0', 12)}):
            self.ledger.open_catalogue('catalogue:night:pagey').book('pagey', 10, 1, limits=wide)   # the day is full
            disc = self.ledger.open_catalogue('catalogue:discovery-r1:pagey', discovery=True)
            disc.book('pagey', 12, 1, limits=wide)
            self.assertEqual(self.scope('discovery-reads:2026-W48')[0], 12)   # 29 Nov 2026 is in ISO week 48
            self.assertEqual(self.scope('catalogue:2026-11-29')[0], 10)       # the catalogue day is untouched
            self.assertEqual(self.scope('project')[0], 22)
            with self.assertRaisesRegex(BudgetDenied, 'discovery-reads:2026-W48 exhausted: fetches'):
                disc.book('pagey', 1, 1, limits=wide)
            self.now = START + timedelta(days=1)                               # Monday 30 Nov: ISO week 49
            with self.assertRaisesRegex(BudgetDenied, 'discovery-reads:2026-W48 exhausted'):
                disc.book('pagey', 1, 1, limits=wide)                         # a round counts against its own week
            self.ledger.open_catalogue('catalogue:discovery-r2:pagey', discovery=True).book('pagey', 3, 1, limits=wide)
        self.assertEqual(self.scope('discovery-reads:2026-W49')[0], 3)
        with self.assertRaisesRegex(BudgetDenied, 'reset its scope'):
            self.ledger.open_catalogue('catalogue:discovery-r1:pagey')          # a job cannot leave its scope
        with self.assertRaisesRegex(BudgetDenied, 'reset its scope'):
            self.ledger.open_catalogue('catalogue:night:pagey', discovery=True)
        with self.assertRaises(ValueError):
            self.ledger.open_catalogue('catalogue:x:pagey', catch_up=True, discovery=True)

    def test_per_shop_limits_hold_across_catalogue_and_other_traffic(self):
        tight = ShopLimits(requests_per_minute=6, concurrency=1, max_requests_per_run=100)
        cat = self.ledger.open_catalogue('catalogue:r:pagey')
        cat.book('pagey', 5, 1, limits=tight)
        # Another client's read of the same shop (any category) sees the catalogue's last-minute reads.
        other = self.ledger.open_job('scout-like', 'bootstrap')
        regular = SourceLimits(requests_per_minute=6, concurrency=1, max_requests_per_run=100)
        attempt = other.reserve('retrieval', Charge(Decimal(0)), 30, source='pagey', limits=regular)
        with self.assertRaisesRegex(BudgetDenied, 'Shared source workload'):
            other.reserve('retrieval', Charge(Decimal(0)), 30, source='pagey', limits=regular)
        # ... and the catalogue sees theirs: in flight, and within the last minute.
        attempt.dispatch()
        with self.assertRaisesRegex(BudgetDenied, 'Shared source workload'):
            cat.book('pagey', 1, 1, limits=ShopLimits(requests_per_minute=100, concurrency=1))
        attempt.complete(Decimal(0), 1)
        with self.assertRaisesRegex(BudgetDenied, 'Shared source workload'):
            cat.book('pagey', 1, 1, limits=tight)   # 5 + 1 others in the last minute
        self.now = START + timedelta(seconds=61)
        cat.book('pagey', 5, 1, limits=tight)
        self.ledger.open_catalogue('catalogue:r:other').book('other', 5, 1, limits=tight)   # other shops are free
        self.now = START + timedelta(seconds=200)
        with self.assertRaisesRegex(BudgetDenied, 'Shared source workload'):   # the per-run cap
            cat.book('pagey', 1, 1, limits=ShopLimits(requests_per_minute=100, concurrency=2, max_requests_per_run=10))

    def test_older_clients_and_recovery_leave_bookings_alone(self):
        job = self.ledger.open_catalogue('catalogue:r:pagey')
        [token] = job.book('pagey', 1, 1)
        self.now = START + timedelta(seconds=5)
        self.ledger.recover()
        self.assertEqual(self.ledger.snapshot()['attempts'][token]['status'], 'booked')
        with self.assertRaisesRegex(BudgetDenied, 'book'):
            self.ledger.reserve('catalogue:r:pagey', 'retrieval', Charge(Decimal(0)), 1, source='pagey',
                                limits=SourceLimits(requests_per_minute=9, concurrency=9, max_requests_per_run=9))
        with self.assertRaises(BudgetDenied):
            self.ledger.open_catalogue('catalogue:r:pagey', catch_up=True)   # a job cannot change its scope
        with self.assertRaises(ValueError):
            self.ledger.open_job('j', 'catalogue')
        with self.assertRaises(ValueError):
            job.book('pagey', 0)
        self.ledger.open_job('cancel-me', 'bootstrap')
        with self.ledger._transaction() as (state, _):
            state['jobs']['catalogue:r:pagey']['cancelled'] = True
        with self.assertRaisesRegex(BudgetDenied, 'stopped'):
            job.book('pagey', 1, 1)

    def test_initialize_adds_the_new_index_to_an_existing_dedicated_ledger(self):
        from sqlalchemy import inspect, text
        from app.accounting_admin import initialize
        job = self.ledger.open_catalogue('catalogue:r:pagey')
        job.book('pagey', 2, 1)
        with self.storage.engine.begin() as db:
            db.execute(text('DROP INDEX ix_accounting_entries_created'))
        initialize(self.ledger)
        names = {i['name'] for i in inspect(self.storage.engine).get_indexes('accounting_entries')}
        self.assertIn('ix_accounting_entries_created', names)
        self.assertEqual(self.scope('catalogue:2026-11-29')[0], 2)   # nothing was reset

    def test_entry_size_and_booking_cost(self):
        """About 1.4 KB an entry was measured on the hosted ledger; one transaction books a block."""
        job = self.ledger.open_catalogue('catalogue:r:pagey')
        tokens = job.book('pagey', 5, 60)
        entry = self.ledger.snapshot()['attempts'][tokens[0]]
        self.assertLess(len(json.dumps(entry)), 700)   # the payload; row overhead and indexes come on top
        statements = []
        from sqlalchemy import event
        listen = lambda *a: statements.append(a[2])   # noqa: E731
        event.listen(self.storage.engine, 'before_cursor_execute', listen)
        try:
            job.book('pagey', 5, 60)
        finally:
            event.remove(self.storage.engine, 'before_cursor_execute', listen)
        self.assertLessEqual(len(statements), 16)   # one transaction for five reads, not five


class Shops:
    """A synthetic sitemap shop that can stop (raise) after a number of product pages."""

    def __init__(self, count, stop_after=None):
        self.products = {f'/product/galaxy-a{i:03d}-128gb': ('2026-11-01', jsonld_page(f'Galaxy A{i:03d}', f'{100 + i}.00'))
                         for i in range(count)}
        self.read, self.stop_after = [], stop_after

    def __call__(self, request):
        path = request.url.path
        if path == '/robots.txt':
            return httpx2.Response(200, text=ALLOW + 'Sitemap: https://pagey.example/product-sitemap.xml\n')
        if path == '/product-sitemap.xml':
            urls = ''.join(f'<url><loc>https://pagey.example{p}</loc><lastmod>{m}</lastmod></url>'
                           for p, (m, _) in self.products.items())
            return httpx2.Response(200, text=f'<urlset>{urls}</urlset>')
        if path in self.products:
            if self.stop_after is not None and len(self.read) >= self.stop_after:
                raise KeyboardInterrupt   # the PC is switched off mid-pass
            self.read.append(path)
            return httpx2.Response(200, text=self.products[path][1], headers={'content-type': 'text/html'})
        return httpx2.Response(404)


class RefreshCase(LedgerCase):
    def setUp(self):
        super().setUp()
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)
        self.dir = Path(self.tmp) / 'catalog'
        self.clock = Clock()
        self.wall = START

    def web(self, handler, booker=None):
        return SafeWeb(transport=httpx2.MockTransport(handler), resolver=lambda h, p: [PUBLIC], clock=self.clock,
                       wall_clock=lambda: self.wall, sleep=self.clock.sleep, min_interval_s=0, per_host_cap=100_000,
                       run_cap=100_000, booker=booker)

    def advance(self):   # the refresh's clock: a minute passes each time it asks (the ledger's stays put)
        self.wall += timedelta(minutes=1)
        return self.wall

    def refresh(self, web, mode='catch-up', **kw):
        return cr.ShopRefresh(web, SHOP, cache_dir=self.dir, mode=mode, now=self.advance, sleep=self.clock.sleep,
                              **kw).run()

    def file(self):
        return json.loads((self.dir / 'pagey.json').read_text(encoding='utf-8'))

    def booking(self, **kw):
        options = dict(catch_up=True, clock=self.clock, sleep=self.clock.sleep,
                       limits=ShopLimits(requests_per_minute=10_000, concurrency=2))
        options.update(kw)
        return cr.LedgerBooking(self.ledger, 'run1', [SHOP], **options)


class BookingTests(RefreshCase):
    def test_every_request_is_booked_before_it_is_sent(self):
        shop = Shops(12)
        booking = self.booking()
        web = self.web(shop, booking)
        report = self.refresh(web)
        stats = booking.finish('pagey')
        self.assertEqual(report['status'], 'ok')
        sent = 1 + 1 + 12   # robots.txt, the sitemap and every product page
        self.assertEqual(stats['ledger_booked'], sent)
        self.assertEqual(stats['ledger_bookings'], 2)   # blocks of ten
        self.assertEqual(self.scope('catalogue:catch-up:2026-W48')[0], sent)   # unused bookings were refunded
        attempts = self.ledger.job_attempts('catalogue:run1:pagey')
        self.assertEqual(sum(a['status'] == 'booked' for a in attempts), sent)
        self.assertEqual(sum(a['status'] == 'released' for a in attempts), 20 - sent)
        self.assertIsNotNone(stats['ledger_ms_per_request'])

    def test_a_discovery_booking_counts_in_the_weekly_discovery_reads_scope(self):
        booking = self.booking(catch_up=False, discovery=True)
        report = self.refresh(self.web(Shops(3), booking))
        booking.finish('pagey')
        self.assertEqual(report['status'], 'ok')
        self.assertGreater(self.scope('discovery-reads:2026-W48')[0], 0)
        self.assertIsNone(self.scope('catalogue:2026-11-29'))
        self.assertIsNone(self.scope('catalogue:catch-up:2026-W48'))

    def test_an_exhausted_budget_stops_the_shop_and_keeps_what_it_read(self):
        with mock.patch.dict(LIMITS, {'catalogue:catch-up': (10, 0, None, '0', 10)}):
            booking = self.booking(block=1)
            report = self.refresh(self.web(Shops(20), booking))
        self.assertEqual(report['status'], 'budget')
        self.assertIn('catalogue:catch-up:2026-W48 exhausted', report['reason'])
        rows = self.file()['rows']
        self.assertEqual(sum(1 for r in rows if r.get('price')), 8)   # robots and the sitemap used two
        self.assertEqual(len(rows), 20)

    def test_a_busy_shop_limit_is_waited_out_then_reported(self):
        tight = ShopLimits(requests_per_minute=3, concurrency=2)
        busy = self.ledger.open_catalogue('catalogue:someone-else:pagey')
        busy.book('pagey', 3, 1, limits=tight)
        booking = self.booking(limits=tight, block=1, wait_s=20)
        report = self.refresh(self.web(Shops(3), booking))
        self.assertEqual(report['status'], 'rate_limited')   # the shared limit never cleared (time is frozen)
        self.assertIn(cr.LEDGER_RETRY_S, self.clock.slept)
        self.assertFalse(self.dir.joinpath('pagey.json').exists() and self.file()['rows'])

    def test_an_evaluation_lock_that_starts_mid_run_stops_reading(self):
        locks = iter([None, dict(issue=289, catalog_run='r', since='x', active=True)])
        booking = self.booking(block=1, lock_check=lambda: next(locks))
        shop = Shops(400)
        web = self.web(shop, booking)
        orig = web._pace

        def pace(host, deadline, count):   # a minute of reading passes per request
            self.clock.t += 1
            return orig(host, deadline, count)
        web._pace = pace
        report = self.refresh(web)
        self.assertEqual(report['status'], 'stopped')
        self.assertIn('evaluation lock #289', report['reason'])
        self.assertLess(len(shop.read), 400)
        self.assertGreater(len(shop.read), 0)

    def test_an_unreachable_ledger_means_no_request(self):
        class Down:
            def open_catalogue(self, *a, **k):
                raise ConnectionError('down')
        seen = []
        booking = cr.LedgerBooking(Down(), 'run1', [SHOP], catch_up=True, clock=self.clock, sleep=self.clock.sleep)
        report = self.refresh(self.web(lambda r: seen.append(r) or httpx2.Response(404), booking))
        self.assertEqual(report['status'], 'failed')
        self.assertIn('ledger', report['reason'])
        self.assertEqual(seen, [])


class SaveAsItGoesTests(RefreshCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(cr, 'SAVE_EVERY', 4)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_stopped_catch_up_keeps_what_it_read_and_the_next_run_carries_on(self):
        first = Shops(15, stop_after=10)
        with self.assertRaises(KeyboardInterrupt):
            self.refresh(self.web(first))
        saved = self.file()
        self.assertTrue(saved['partial'])
        self.assertEqual(saved['catch_up']['complete'], False)
        self.assertEqual(sum(1 for r in saved['rows'] if r.get('price')), 10)
        second = Shops(15)
        report = self.refresh(self.web(second))
        self.assertEqual(len(second.read), 5)   # only the pages not read in this pass
        self.assertTrue(report['resumed'])
        done = self.file()
        self.assertTrue(done['catch_up']['complete'])
        self.assertNotIn('partial', done)
        self.assertEqual(done['catch_up']['started'], saved['catch_up']['started'])
        self.assertEqual(sum(1 for r in done['rows'] if r.get('price')), 15)
        third = Shops(15)
        self.refresh(self.web(third))
        self.assertEqual(len(third.read), 15)   # a finished pass: the next catch-up starts a new one

    def test_the_file_is_written_every_few_hundred_pages(self):
        writes = []
        orig = cr.ShopRefresh._write

        def spy(self_, rows, *, partial=False):
            writes.append((partial, sum(1 for r in rows if r.get('price'))))
            return orig(self_, rows, partial=partial)
        with mock.patch.object(cr.ShopRefresh, '_write', spy):
            report = self.refresh(self.web(Shops(10)))
        self.assertEqual(writes, [(True, 4), (True, 8), (False, 10)])
        self.assertEqual(report['saves'], 2)

    def test_a_daily_run_leaves_an_unfinished_catch_up_to_the_catch_up_job(self):
        # #538: the nightly run only refreshes. An unfinished pass is skipped there, with no request.
        with self.assertRaises(KeyboardInterrupt):
            self.refresh(self.web(Shops(15, stop_after=6)))
        before = (self.dir / 'pagey.json').read_bytes()
        daily = Shops(15)
        report = self.refresh(self.web(daily), mode='daily')
        self.assertEqual(daily.read, [])
        self.assertEqual((report['status'], report['requests'], report['catch_up_pending']), ('skipped', 0, True))
        self.assertIn('catch-up pass is not complete', report['reason'])
        self.assertEqual((self.dir / 'pagey.json').read_bytes(), before)   # the last file carries over
        again = Shops(15)
        report = self.refresh(self.web(again))   # the catch-up job resumes the pass
        self.assertEqual(len(again.read), 9)
        self.assertTrue(report['resumed'])
        self.assertTrue(self.file()['catch_up']['complete'])
        normal = Shops(15)
        normal.products['/product/galaxy-z-fold-6'] = ('2026-11-28', jsonld_page('Galaxy Z Fold 6', '1500.00'))
        self.refresh(self.web(normal), mode='daily')
        self.assertEqual(normal.read[0], '/product/galaxy-z-fold-6')   # new pages first
        self.assertEqual(len(normal.read), 4)   # the new page and the seventh revisit: ceil(15 / 7)

    def test_an_interrupted_daily_run_does_not_reread_its_pages(self):
        self.refresh(self.web(Shops(14)))
        with self.assertRaises(KeyboardInterrupt):
            self.refresh(self.web(Shops(14, stop_after=1)), mode='daily')
        after = Shops(14)
        self.refresh(self.web(after), mode='daily')
        self.assertEqual(len(after.read), 2)
        self.assertNotIn('/product/galaxy-a000-128gb', after.read)   # read by the interrupted run


class CommandGuardTests(RefreshCase):
    def run_main(self, argv, lock=None, ledger=None):
        err, lines = [], []
        with mock.patch('app.scout.catalog.shop_dir.load', return_value=[SHOP]), \
                mock.patch('app.scout.catalog.CACHE_DIR', self.dir), \
                mock.patch('app.scout.catalog.active_eval_lock', lock or (lambda: None)), \
                mock.patch('app.scout.catalog.open_ledger', lambda: ledger or self.ledger), \
                mock.patch('app.scout.catalog.catalogue_web', lambda booker: self.web(Shops(3), booker)), \
                mock.patch('builtins.print', lambda *a, **k: (err if k.get('file') else lines).append(str(a[0]))):
            code = catalog_main(argv)
        return code, lines, err

    def test_refresh_is_refused_while_an_evaluation_lock_is_active(self):
        lock = dict(active=True, issue=289, catalog_run='20261130T010000Z-abc123', since='2026-11-30T08:00:00+00:00')
        code, lines, err = self.run_main(['refresh'], lock=lambda: lock)
        self.assertEqual(code, 3)
        self.assertEqual(lines, [])
        self.assertIn('evaluation lock #289', err[0])
        self.assertFalse(self.dir.exists())

    def test_an_unknown_lock_state_or_ledger_refuses_too(self):
        def broken():
            raise RuntimeError('postgresql://user:secret@host/db')
        code, _, err = self.run_main(['refresh'], lock=broken)
        self.assertEqual(code, 2)
        self.assertNotIn('secret', ' '.join(err))
        with mock.patch('app.scout.catalog.open_ledger', side_effect=BudgetDenied('An explicit accounting URL')):
            with mock.patch('app.scout.catalog.shop_dir.load', return_value=[SHOP]), \
                    mock.patch('app.scout.catalog.active_eval_lock', lambda: None), \
                    mock.patch('builtins.print'):
                self.assertEqual(catalog_main(['refresh']), 2)

    def test_refresh_books_under_the_run_id_and_reports_the_overhead(self):
        code, lines, _ = self.run_main(['refresh', '--catch-up', '--run', '20261129T010000Z-abc123'])
        self.assertEqual(code, 0)
        [report] = map(json.loads, lines)
        self.assertEqual((report['status'], report['ledger_booked']), ('ok', 5))
        self.assertIn('ledger_ms_per_request', report)
        attempts = self.ledger.job_attempts('catalogue:20261129T010000Z-abc123:pagey')
        self.assertEqual(sum(a['status'] == 'booked' for a in attempts), 5)


class NightlySkipTests(RefreshCase):
    """#363: a shop with ``nightly_refresh: false`` is skipped by the nightly run: no request, no booking."""
    WALLED = Shop('walled', 'Walled', 'https://walled.example', platform='woocommerce', currency='USD',
                  provenance='test', nightly_refresh=False)

    def run_main(self, argv):
        lines, hosts = [], []
        shops = Shops(3)

        def handler(request):
            hosts.append(request.url.host)
            return shops(request) if request.url.host == 'pagey.example' else httpx2.Response(403)
        with mock.patch('app.scout.catalog.shop_dir.load', return_value=[SHOP, self.WALLED]),                 mock.patch('app.scout.catalog.CACHE_DIR', self.dir),                 mock.patch('app.scout.catalog.active_eval_lock', lambda: None),                 mock.patch('app.scout.catalog.open_ledger', lambda: self.ledger),                 mock.patch('app.scout.catalog.catalogue_web', lambda booker: self.web(handler, booker)),                 mock.patch('builtins.print', lambda *a, **k: None if k.get('file') else lines.append(str(a[0]))):
            code = catalog_main(argv)
        return code, {r['shop_id']: r for r in map(json.loads, lines)}, hosts

    def test_the_nightly_run_sends_and_books_nothing_for_the_shop(self):
        self.refresh(self.web(Shops(3)))   # pagey's first read is done: the nightly run refreshes it (#538)
        code, reports, hosts = self.run_main(['refresh', '--run', '20261130T010000Z-abc123'])
        self.assertEqual(code, 0)
        self.assertNotIn('walled.example', hosts)
        self.assertIn('pagey.example', hosts)
        self.assertEqual(reports['pagey']['status'], 'ok')
        self.assertEqual(reports['walled']['status'], 'skipped')
        self.assertEqual(reports['walled']['requests'], 0)
        self.assertIn('nightly_refresh', reports['walled']['reason'])
        self.assertEqual(self.ledger.job_attempts('catalogue:20261130T010000Z-abc123:walled'), [])
        self.assertFalse((self.dir / 'walled.json').exists())

    def test_a_named_shop_is_still_read_for_a_catch_up_from_a_pc(self):
        code, reports, hosts = self.run_main(['refresh', '--catch-up', '--run', '20261130T020000Z-abc123', 'walled'])
        self.assertEqual(code, 0)
        self.assertEqual(set(reports), {'walled'})
        self.assertIn('walled.example', hosts)
        self.assertNotIn('pagey.example', hosts)


class LockedTargetTests(RefreshCase):
    """#345: on Windows os.replace raises PermissionError while another process has the target open."""

    def setUp(self):
        super().setUp()
        self.real_replace = os.replace
        self.attempts = 0
        self.pauses = []
        patcher = mock.patch.object(cr.time, 'sleep', side_effect=self.pauses.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def locked_for(self, n, error=PermissionError):
        def replace(src, dst):
            self.attempts += 1
            if n is None or self.attempts <= n:
                raise error(13, 'Access is denied')
            return self.real_replace(src, dst)
        return mock.patch.object(cr.os, 'replace', side_effect=replace)

    def save(self):
        shop = cr.ShopRefresh(self.web(Shops(1)), SHOP, cache_dir=self.dir, mode='daily', now=self.advance,
                              sleep=self.clock.sleep)
        shop._write([dict(url='https://pagey.test/p/1')])

    def leftovers(self):
        return sorted(p.name for p in self.dir.iterdir() if p.name != 'pagey.json')

    def test_a_target_locked_for_the_first_two_attempts_is_saved(self):
        with self.locked_for(2):
            self.save()
        self.assertEqual(self.attempts, 3)
        self.assertEqual(len(self.pauses), 2)
        self.assertEqual(self.file()['rows'], [dict(url='https://pagey.test/p/1')])
        self.assertEqual(self.leftovers(), [])

    def test_a_target_that_stays_locked_raises_after_about_two_seconds_and_leaves_no_temp_file(self):
        with self.locked_for(None), self.assertRaises(PermissionError):
            self.save()
        self.assertEqual(self.attempts, len(cr.REPLACE_BACKOFF) + 1)
        self.assertAlmostEqual(sum(self.pauses), 2.0, delta=0.5)
        self.assertFalse((self.dir / 'pagey.json').exists())
        self.assertEqual(self.leftovers(), [])

    def test_other_errors_are_not_retried(self):
        with self.locked_for(None, error=FileNotFoundError), self.assertRaises(FileNotFoundError):
            self.save()
        self.assertEqual(self.attempts, 1)
        self.assertEqual(self.pauses, [])
        self.assertEqual(self.leftovers(), [])


if __name__ == '__main__':
    unittest.main()
