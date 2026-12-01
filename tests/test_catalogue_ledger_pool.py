"""Catalogue bookings survive a crowded ledger connection pool (#400).

On 30 Nov, 49 shop threads shared one SQLAlchemy QueuePool (5 + 10 connections, 30 s checkout wait)
while every booking waited its turn on the ledger's single row lock. The last shops in the queue got
``sqlalchemy.exc.TimeoutError`` from the pool and failed without booking. These tests rebuild that at
small scale, offline: a pool of 2 connections, a 0.3 s checkout wait and a slow transaction.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest import mock

from sqlalchemy import create_engine, event
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.accounting import Ledger, ShopLimits, iso_week
from app.scout import catalog_refresh as cr
from app.scout.shops import Shop
from app.storage import Storage
from test_scout_catalog_refresh import Clock
from test_storage import migrate

START = datetime(2026, 11, 30, 10, 56, tzinfo=timezone.utc)
THREADS = 12
POOL = dict(pool_size=2, max_overflow=0, pool_timeout=0.3)
HOLD_S = 0.08   # each transaction holds its connection this long: 12 × 0.08 s queue > the 0.3 s wait
LIMITS = ShopLimits(requests_per_minute=10_000, concurrency=2)
SHOPS = [Shop(f'shop{i:02d}', f'Shop {i}', f'https://shop{i:02d}.example', platform='html', currency='USD',
              provenance='test') for i in range(THREADS)]


class CrowdedPoolCase(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(TemporaryDirectory())
        self.url = os.environ.get('TEST_DATABASE_URL') or f'sqlite:///{Path(self.tmp) / "ledger.db"}'
        migrate(self.url, 'base')
        migrate(self.url)
        self.addCleanup(migrate, self.url, 'base')
        storage = Storage(self.url, Path(self.tmp) / 'evidence')
        storage.engine.dispose()
        storage.engine = create_engine(self.url, future=True, **POOL)   # the small, crowded pool
        self.addCleanup(storage.engine.dispose)
        self.engine = storage.engine
        self.ledger = Ledger(storage, 'test-campaign', fixture=True, clock=lambda: START)
        self.ledger.provision()

        @event.listens_for(self.engine, 'commit')
        def _slow(conn):   # a slow round trip, while the connection (and the row lock) is held
            time.sleep(HOLD_S)

    def burst(self, task):
        """Run ``task(shop)`` for every shop at once, as the refresh's start does; outcome per shop."""
        start = threading.Barrier(THREADS)

        def one(shop):
            start.wait()
            try:
                task(shop)
                return 'ok'
            except Exception as exc:  # noqa: BLE001 - the outcome is what the test checks
                return exc
        with ThreadPoolExecutor(max_workers=THREADS) as pool:
            return dict(zip((s.shop_id for s in SHOPS), pool.map(one, SHOPS)))

    def entries(self, shop):
        return self.ledger.job_attempts(f'catalogue:run1:{shop.shop_id}')


class CrowdedPoolTests(CrowdedPoolCase):
    def test_the_crowded_pool_times_out_bookings_without_retry(self):
        """The 30 Nov failure: open + book straight from every thread, as before the fix."""
        def book(shop):
            job = self.ledger.open_catalogue(f'catalogue:run1:{shop.shop_id}', catch_up=True)
            job.book(shop.shop_id, 10, 60, limits=LIMITS)
        outcomes = self.burst(book)
        timed_out = [s for s, o in outcomes.items() if isinstance(o, PoolTimeout)]
        self.assertTrue(timed_out, outcomes)   # the end of the queue never got a connection
        self.assertTrue(all(o == 'ok' or isinstance(o, PoolTimeout) for o in outcomes.values()), outcomes)
        for shop in SHOPS:   # a timed-out shop booked nothing
            if shop.shop_id in timed_out:
                self.assertFalse([e for e in self.entries(shop) if e['status'] == 'booked'])

    def test_every_shop_books_once_when_checkout_timeouts_are_retried(self):
        booking = cr.LedgerBooking(self.ledger, 'run1', SHOPS, catch_up=True, limits=LIMITS, wait_s=30)
        outcomes = self.burst(lambda shop: booking(f'{shop.origin}/product/1'))
        self.assertEqual(set(outcomes.values()), {'ok'}, outcomes)
        jobs = self.ledger.snapshot()['jobs']
        for shop in SHOPS:
            booked = [e for e in self.entries(shop) if e['status'] == 'booked']
            self.assertEqual(len(booked), cr.BOOK_BLOCK)   # one block each: never booked twice
            self.assertEqual(jobs[f'catalogue:run1:{shop.shop_id}']['booked'], cr.BOOK_BLOCK)
        self.assertEqual(self.ledger.snapshot()['scopes']['catalogue:catch-up:' + iso_week(datetime.now(timezone.utc).date().isoformat())][0], THREADS * cr.BOOK_BLOCK)
        for shop in SHOPS:
            self.assertEqual(booking.finish(shop.shop_id)['ledger_booked'], 1)   # the 9 unused were returned


class Flaky:
    """A ledger whose pool has no free connection for the first ``busy`` checkouts."""

    def __init__(self, busy, fail=None):
        self.busy, self.fail, self.opened, self.booked = busy, fail, 0, []

    def _checkout(self):
        if self.busy:
            self.busy -= 1
            raise PoolTimeout('QueuePool limit of size 5 overflow 10 reached, connection timed out, timeout 30.00')
        if self.fail:
            raise self.fail

    def open_catalogue(self, job_id, *, catch_up):
        self._checkout()
        self.opened += 1
        return self

    def book(self, source, count, seconds, *, limits):
        self._checkout()
        tokens = [f'{source}-{len(self.booked) + i}' for i in range(count)]
        self.booked.extend(tokens)
        return tokens


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()

    def booking(self, ledger, **kw):
        return cr.LedgerBooking(ledger, 'run1', SHOPS[:1], catch_up=True, clock=self.clock, sleep=self.clock.sleep,
                                **kw)

    def test_a_pool_timeout_is_asked_again_and_books_once(self):
        ledger = Flaky(busy=3)
        booking = self.booking(ledger)
        booking(f'{SHOPS[0].origin}/a')
        self.assertEqual(len(ledger.booked), cr.BOOK_BLOCK)
        self.assertEqual(ledger.opened, 1)
        self.assertEqual(self.clock.slept, [cr.LEDGER_POOL_RETRY_S] * 3)

    def test_a_pool_that_stays_full_fails_the_shop_after_the_wait(self):
        ledger = Flaky(busy=10_000)
        booking = self.booking(ledger, wait_s=10)   # the test clock moves forward as it sleeps
        with self.assertRaises(cr.FetchError) as caught:
            booking(f'{SHOPS[0].origin}/a')
        self.assertEqual(caught.exception.code, 'LEDGER')   # reported failed, as before, with the cause
        self.assertIn('TimeoutError', str(caught.exception))
        self.assertEqual(ledger.booked, [])
        self.assertLessEqual(len(self.clock.slept), 10 / cr.LEDGER_POOL_RETRY_S + 1)

    def test_other_ledger_errors_still_fail_at_once(self):
        ledger = Flaky(busy=0, fail=ConnectionError('down'))
        with self.assertRaises(cr.FetchError) as caught:
            self.booking(ledger)(f'{SHOPS[0].origin}/a')
        self.assertEqual(caught.exception.code, 'LEDGER')
        self.assertEqual(self.clock.slept, [])


if __name__ == '__main__':
    unittest.main()
