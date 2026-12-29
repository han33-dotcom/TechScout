"""The Failure Matrix (docs/failure-matrix.md, #389): shops that fail while they are read, and a killed catalogue refresh.

Each test runs the real reader against synthetic shops served by httpx2.MockTransport. ``RefreshKilledMidShop`` runs a
whole catalogue refresh with a fixture ledger (SQLite, or the disposable TEST_DATABASE_URL Postgres in CI) and a fixture
catalogue store: killed part way through a shop, a restart stores each listing once, the last good snapshot stays
readable, and the health check reports what happened. No retailer, live ledger, catalogue database or paid model is
contacted. The engine's own rows (A1-A5, H1) are in tests/test_agentic_failures.py.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest import mock

import httpx2

from app.accounting import Ledger, ShopLimits
from app.scout import catalog_health as health
from app.scout import catalog_refresh as cr
from app.scout import catalog_store as cs
from app.scout import web as web_mod
from app.scout.catalog import ShopSearch
from app.scout.evidence import Evidence
from app.scout.shops import Shop
from app.scout.tools import Tools
from app.scout.web import FetchError, SafeWeb
from app.storage import Storage

from tests.test_scout import ALPHA, NOW, PUBLIC, handler as alpha_handler
from tests.test_scout import isolate_catalogue_cache as setUpModule  # no real var/scout-catalog (#326)
from tests.test_scout_catalog_refresh import ALLOW, Clock, jsonld_page
from tests.test_storage import migrate

D = Decimal
ALPHA_URL = 'https://alpha.example/products/sony-ch520'

# ---- synthetic shops ----------------------------------------------------------------------------------
SLOW = Shop('slow', 'Slow Shop', 'https://slow.example', platform='shopify', currency='USD', provenance='test')
BUSY = Shop('busy', 'Busy Shop', 'https://busy.example', platform='html', currency='USD', provenance='test')
WALLED = Shop('walled', 'Walled Shop', 'https://walled.example', platform='html', currency='USD', provenance='test')
GUARD = Shop('guard', 'Guarded Shop', 'https://guard.example', platform='html', currency='USD', provenance='test')
CHANGED = Shop('changed', 'Changed Shop', 'https://changed.example', platform='html', currency='USD',
               provenance='test')
CHEAP = Shop('cheap', 'Cheap Shop', 'https://cheap.example', platform='html', currency='USD', provenance='test')
SHOPS = [ALPHA, SLOW, BUSY, WALLED, GUARD, CHANGED, CHEAP]

CH520_PAGE = jsonld_page('Sony WH-CH520 Wireless Headphones Black', '45.00')
CHANGED_PAGE = ('<html><head><title>Sony WH-CH520</title></head><body><h1>Sony WH-CH520 Wireless Headphones</h1>'
                '<p>Price on request. Call us on +961 1 000000.</p></body></html>')
CHALLENGE = ('<html><head><title>Just a moment...</title></head><body>'
             '<meta http-equiv="refresh" content="0;/.well-known/sgcaptcha/"></body></html>')


def shops_handler(request: httpx2.Request) -> httpx2.Response:
    host, path = request.url.host, request.url.path
    if host == 'slow.example':
        raise httpx2.ReadTimeout('the shop did not answer', request=request)
    if host == 'busy.example':
        if path == '/robots.txt':
            return httpx2.Response(404)
        return httpx2.Response(429, headers={'Retry-After': '1'}, text='slow down')
    if host == 'walled.example':
        if path == '/robots.txt':
            return httpx2.Response(200, text='User-agent: *\nDisallow: /p/\n')
        return httpx2.Response(200, text=CH520_PAGE, headers={'content-type': 'text/html'})
    if host == 'guard.example':
        if path == '/robots.txt':
            return httpx2.Response(404)
        return httpx2.Response(202, text=CHALLENGE, headers={'content-type': 'text/html'})
    if host == 'changed.example':
        if path == '/robots.txt':
            return httpx2.Response(404)
        return httpx2.Response(200, text=CHANGED_PAGE, headers={'content-type': 'text/html'})
    if host == 'cheap.example':
        if path == '/robots.txt':
            return httpx2.Response(404)
        return httpx2.Response(200, text=jsonld_page('Sony WH-CH520 Wireless Headphones Black', '0.10'),
                               headers={'content-type': 'text/html'})
    return alpha_handler(request)


class Recorder:
    """The shops' side of the wire: every request that reached a synthetic shop, in order."""

    def __init__(self, inner=shops_handler):
        self.inner, self.seen, self.lock = inner, [], threading.Lock()

    def __call__(self, request):
        with self.lock:
            self.seen.append((request.method, str(request.url)))
        return self.inner(request)

    def count(self, fragment: str) -> int:
        return sum(1 for _, url in self.seen if fragment in url)


def make_web(recorder: Recorder, **kw) -> SafeWeb:
    options = dict(sleep=lambda s: None, min_interval_s=0, wall_clock=lambda: NOW)
    options.update(kw)
    return SafeWeb(transport=httpx2.MockTransport(recorder), resolver=lambda h, p: [PUBLIC], **options)


class LedgerCase(unittest.TestCase):
    """A fixture ledger: SQLite in a temporary folder, or the disposable TEST_DATABASE_URL Postgres in CI."""

    def setUp(self):
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)
        self.tmp = self.enterContext(TemporaryDirectory())
        self.url = os.environ.get('TEST_DATABASE_URL') or f'sqlite:///{Path(self.tmp) / "ledger.db"}'
        migrate(self.url, 'base')
        migrate(self.url)
        self.storage = Storage(self.url, Path(self.tmp) / 'evidence')
        self.addCleanup(migrate, self.url, 'base')
        self.addCleanup(self.storage.engine.dispose)
        self.ledger = Ledger(self.storage, 'failure-matrix', fixture=True)
        self.ledger.provision()


# =========================================================================================================
# Rows of the matrix
# =========================================================================================================
class ShopFailureRows(unittest.TestCase):
    """What the engine's two shop tools (app/scout/tools.py) return when a shop fails."""

    def setUp(self):
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)
        self.wire = Recorder()

    def tools(self, **options):
        web = make_web(self.wire, **options)
        return Tools(web, ShopSearch(web, SHOPS), Evidence())

    def refused(self, tools, url, code):
        with self.assertRaises(FetchError) as ctx:
            tools.open(url)
        self.assertEqual(ctx.exception.code, code)

    def test_shop_timeout_other_shops_still_answer(self):
        """F1. One shop never answers. The search goes on with the others and names the one that failed."""
        found = self.tools().search('sony wh-ch520', None)
        self.assertEqual([h['shop'] for h in found['hits']], ['Alpha Shop'])
        self.assertIn('slow', found['failed_shops'])
        self.assertGreater(self.wire.count('slow.example'), 0)

    def test_rate_limited_shop_is_asked_once_more_then_left_out(self):
        """F2. A shop answers 429 "slow down" (Retry-After: 1). Each read is asked once more after the pause;
        a second refused episode rests the shop, and a third open sends nothing."""
        url = 'https://busy.example/p/sony-ch520'
        clock = Clock()
        tools = self.tools(clock=clock, sleep=clock.sleep)
        for code in ('RATE_LIMITED', 'RATE_LIMITED', 'RESTING'):
            self.refused(tools, url, code)
            clock.t += 10   # the refusals are separate episodes
        self.assertEqual(self.wire.count('busy.example/p/'), 4)   # two reads, each with its one retry
        self.assertTrue(any(abs(s - 1.0) < 1e-6 for s in clock.slept), clock.slept)   # Retry-After was waited out
        self.assertEqual(tools.open(ALPHA_URL)['kind'], 'product')

    def test_robots_disallow_is_obeyed(self):
        """F3. robots.txt forbids the product page: it is never requested."""
        self.refused(self.tools(), 'https://walled.example/p/sony-ch520', 'ROBOTS')
        self.assertEqual(self.wire.count('walled.example/p/'), 0)
        self.assertEqual(self.wire.count('walled.example/robots.txt'), 1)

    def test_bot_challenge_is_never_bypassed(self):
        """F4. A shop answers with a bot challenge: one request, no second try by another route."""
        self.refused(self.tools(), 'https://guard.example/p/sony-ch520', 'BOT_CHALLENGE')
        self.assertEqual([m for m, u in self.wire.seen if 'guard.example' in u], ['GET'] * 2)   # robots.txt, the page

    def test_changed_page_without_a_price_gives_text_and_no_price(self):
        """F5. A shop's page changed and no longer carries a price: the tool returns its text, never a price. What the
        engine does with a price the model invents for it is row A3 (tests/test_agentic_failures.py)."""
        page = self.tools().open('https://changed.example/p/sony-ch520')
        self.assertEqual(page['kind'], 'page')
        self.assertIn('Price on request', page['text'])
        self.assertNotIn('price', page)


# =========================================================================================================
# A harder one: a catalogue refresh is killed part way through a shop
# =========================================================================================================
START = datetime(2026, 11, 29, 1, 17, tzinfo=timezone.utc)   # the nightly run, 03:17 Beirut
PAGEY = Shop('pagey', 'Pagey', 'https://pagey.example', platform='html', currency='USD', provenance='test')
STEADY = Shop('steady', 'Steady', 'https://steady.example', platform='html', currency='USD', provenance='test')


class Killed(BaseException):
    """SIGKILL: the process ends where it stands. Nothing after it runs (see RefreshKilledMidShop.dead)."""


class SitemapShop:
    """A synthetic sitemap shop. ``kill_after`` product pages into the run, the process is interrupted
    (KeyboardInterrupt: SIGINT reaches the refresh) or, with ``hard``, killed outright."""

    def __init__(self, host, count, price=lambda i: f'{100 + i}.00', kill_after=None, hard=None):
        self.host, self.kill_after, self.read, self.calls, self.hard = host, kill_after, [], 0, hard
        self.products = {f'/product/galaxy-a{i:03d}-128gb': jsonld_page(f'Galaxy A{i:03d} 128GB', price(i))
                         for i in range(count)}

    def __call__(self, request):
        self.calls += 1   # every request that left the refresh, including the one the kill interrupted
        path = request.url.path
        if path == '/robots.txt':
            return httpx2.Response(200, text=ALLOW + f'Sitemap: https://{self.host}/product-sitemap.xml\n')
        if path == '/product-sitemap.xml':
            urls = ''.join(f'<url><loc>https://{self.host}{p}</loc><lastmod>2026-11-01</lastmod></url>'
                           for p in self.products)
            return httpx2.Response(200, text=f'<urlset>{urls}</urlset>')
        if path in self.products:
            if self.kill_after is not None and len(self.read) >= self.kill_after:
                if self.hard is not None:
                    self.hard()
                    raise Killed()
                raise KeyboardInterrupt   # the job is cancelled: SIGINT reaches the refresh mid-shop
            self.read.append(path)
            return httpx2.Response(200, text=self.products[path], headers={'content-type': 'text/html'})
        return httpx2.Response(404)


class RefreshKilledMidShop(LedgerCase):
    def setUp(self):
        super().setUp()
        self.now = START
        self.ledger = Ledger(self.storage, 'failure-matrix', fixture=True, clock=lambda: self.now)
        self.cache = Path(self.tmp) / 'scout-catalog'
        self.store = cs.CatalogStore(f'sqlite:///{Path(self.tmp) / "catalog.db"}')
        self.store.create()
        self.addCleanup(self.store.engine.dispose)
        self.clock = Clock()
        self.wall = START
        patcher = mock.patch.object(cr, 'SAVE_EVERY', 5)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.dead = False
        write = cr.ShopRefresh._write

        def write_unless_dead(refresh, rows, *, partial=False):   # a dead process writes nothing more
            if not self.dead:
                write(refresh, rows, partial=partial)
        patcher = mock.patch.object(cr.ShopRefresh, '_write', write_unless_dead)
        patcher.start()
        self.addCleanup(patcher.stop)

    def die(self):
        self.dead = True

    def tick(self):
        self.wall += timedelta(seconds=30)
        return self.wall

    def nightly(self, run_id, pagey, steady, *, mode='catch-up'):
        """One catalogue workflow run, as catalog.yml does it: begin, refresh every shop with every request
        booked in the ledger (unused bookings returned in a ``finally``), publish whatever is on disk with the
        report lines that were written, then the health check. Returns the report and the alerts."""
        shops = {'pagey.example': pagey, 'steady.example': steady}
        transport = httpx2.MockTransport(lambda r: shops[r.url.host](r))
        booking = cr.LedgerBooking(self.ledger, run_id, [PAGEY, STEADY], catch_up=mode == 'catch-up',
                                   clock=self.clock, sleep=self.clock.sleep,
                                   limits=ShopLimits(requests_per_minute=10_000, concurrency=2))
        w = SafeWeb(transport=transport, resolver=lambda h, p: [PUBLIC], clock=self.clock, wall_clock=lambda: self.wall,
                    sleep=self.clock.sleep, min_interval_s=0, per_host_cap=100_000, run_cap=100_000, booker=booking)
        store_run = self.store.begin(mode='daily', trigger='schedule', now=self.wall)
        report: dict[str, dict] = {}
        killed = False
        try:
            for shop in (STEADY, PAGEY):   # the refresh's threads; the order is fixed here
                line = cr.ShopRefresh(w, shop, cache_dir=self.cache, mode=mode, now=self.tick,
                                      sleep=self.clock.sleep).run()
                report[shop.shop_id] = {**line, **booking.finish(shop.shop_id)}
        except (KeyboardInterrupt, Killed):
            killed = True
        finally:
            if not self.dead:   # a process killed outright runs no clean-up
                booking.close()
        # The report file holds the lines written before the kill; publish reads it as catalog.yml does.
        lines = Path(self.tmp) / f'{run_id}-report.jsonl'
        lines.write_text(''.join(json.dumps(line) + '\n' for line in report.values()), encoding='utf-8')
        raw = dict(report)
        report, errors = cs.read_report(lines)
        published = self.store.publish(self.cache, report=report, report_errors=errors, run_id=store_run,
                                       now=self.wall)
        alerts = health.check_run(self.store, store_run, directory=[PAGEY, STEADY])   # as main() loads it
        return SimpleNamespace(run=store_run, report=report, raw=raw, alerts=alerts, killed=killed, published=published,
                               web=w, booking=booking)

    def booked(self, run_id, shop_id):
        rows = self.ledger.job_attempts(f'catalogue:{run_id}:{shop_id}')
        return Counter(r['status'] for r in rows)

    def snapshot_rows(self, run_id, shop_id):
        [snap] = self.store.snapshots(run_id=run_id, shop_id=shop_id, with_data=True)
        return snap, json.loads(snap.body)['rows']

    def test_killed_refresh_recovers_with_each_listing_once_and_the_last_good_snapshot_readable(self):
        # Night 1: a clean full read of both shops; the last good snapshot.
        good = self.nightly('n1', SitemapShop('pagey.example', 12), SitemapShop('steady.example', 4))
        self.assertFalse(good.killed)
        self.assertEqual(good.alerts, [])
        good_snap, good_rows = self.snapshot_rows(good.run, 'pagey')
        self.assertTrue(good_snap.fresh)
        self.assertEqual(len(good_rows), 12)
        good_body = good_snap.body

        # Night 2: prices moved; the run is killed after 7 of pagey's 12 product pages (one save at 5).
        self.wall = START + timedelta(days=1)
        pagey = SitemapShop('pagey.example', 12, price=lambda i: f'{90 + i}.00', kill_after=7)
        killed = self.nightly('n2', pagey, SitemapShop('steady.example', 4))
        self.assertTrue(killed.killed)
        self.assertEqual(len(pagey.read), 7)
        # Ledger: every request sent was booked exactly once; unused bookings were returned.
        sent_pagey = 2 + 7 + 1   # robots.txt, the sitemap, 7 pages read and the 8th, sent when the kill came
        self.assertEqual(pagey.calls, sent_pagey)
        self.assertEqual(self.booked('n2', 'pagey')['booked'], sent_pagey)   # each booked before it was sent
        self.assertEqual(sum(self.booked('n2', 'pagey').values()) % cr.BOOK_BLOCK, 0)   # the rest returned
        # On disk: a whole file (never torn), each listing once, the 7 new prices and 5 carried rows.
        on_disk = json.loads((self.cache / 'pagey.json').read_text(encoding='utf-8'))
        self.assertTrue(on_disk['partial'])
        urls = [r['url'] for r in on_disk['rows']]
        self.assertEqual(len(urls), len(set(urls)))
        self.assertEqual(len(urls), 12)
        # Store: the partial file is published, not fresh; the last good snapshot is unchanged and readable.
        snap2, rows2 = self.snapshot_rows(killed.run, 'pagey')
        self.assertFalse(snap2.fresh)
        self.assertEqual(len({r['url'] for r in rows2}), len(rows2))
        [still_good] = self.store.snapshots(run_id=good.run, shop_id='pagey', with_data=True)
        self.assertEqual(still_good.body, good_body)
        self.assertEqual(still_good.sha256, good_snap.sha256)

        # Night 3 (restart): the catch-up resumes and reads only the 5 pages the killed run did not.
        self.wall = START + timedelta(days=2)
        again = SitemapShop('pagey.example', 12, price=lambda i: f'{90 + i}.00')
        restart = self.nightly('n3', again, SitemapShop('steady.example', 4))
        self.assertFalse(restart.killed)
        self.assertEqual(len(again.read), 5)
        self.assertEqual(restart.report['pagey']['status'], 'ok')
        self.assertTrue(restart.raw['pagey']['resumed'])
        snap3, rows3 = self.snapshot_rows(restart.run, 'pagey')
        self.assertTrue(snap3.fresh)
        self.assertEqual(len(rows3), 12)
        self.assertEqual(len({r['url'] for r in rows3}), 12)
        self.assertEqual(sorted(D(r['price']) for r in rows3), [D(90 + i) for i in range(12)])
        self.assertEqual(restart.alerts, [])
        # Across the three nights, each request was booked once: no booking left over or repeated.
        for run_id, sent in (('n1', 2 + 12), ('n2', sent_pagey), ('n3', 2 + 5)):
            self.assertEqual(self.booked(run_id, 'pagey')['booked'], sent, run_id)
        # The newest snapshot is what a buyer machine fetches; the good one from night 1 is still in the store.
        out = Path(self.tmp) / 'fetched'
        self.store.fetch(out)
        fetched = json.loads((out / 'pagey.json').read_text(encoding='utf-8'))
        self.assertEqual(len(fetched['rows']), 12)
        self.assertEqual(len(self.store.snapshots(shop_id='pagey')), 3)

    def test_health_check_reports_the_shop_killed_mid_refresh(self):
        """V2b. The killed shop has no report line (the process died before writing it), so publish records
        it as "not in report". The health check raises a read_status alert for it, with value "not in report",
        while the other shop reported ok (#408, under #365)."""
        self.nightly('n1', SitemapShop('pagey.example', 12), SitemapShop('steady.example', 4))
        self.wall = START + timedelta(days=1)
        killed = self.nightly('n2', SitemapShop('pagey.example', 12, kill_after=7), SitemapShop('steady.example', 4))
        self.assertTrue(killed.killed)
        self.assertEqual(self.store.run(killed.run)['shops']['pagey']['status'], 'not in report')
        self.assertEqual([(a.shop_id, a.check, a.value) for a in killed.alerts],
                         [('pagey', 'read_status', 'not in report')])
        self.assertEqual(json.loads(killed.alerts[0].line()),
                         dict(shop_id='pagey', check='read_status', value='not in report', run_id=killed.run))

    def test_a_hard_kill_keeps_the_last_periodic_save_and_over_books_at_most_one_block(self):
        """V2d. The process is killed outright (SIGKILL after a step timeout): no exception handler, no
        final save, no return of unused bookings. The file on disk is the last periodic save, the restart
        reads only what that save did not hold, each listing is stored once, and the ledger holds at most one
        unused block of bookings: never fewer bookings than requests sent."""
        self.nightly('n1', SitemapShop('pagey.example', 12), SitemapShop('steady.example', 4))
        self.wall = START + timedelta(days=1)
        pagey = SitemapShop('pagey.example', 12, price=lambda i: f'{90 + i}.00', kill_after=8, hard=self.die)
        run = self.nightly('n2', pagey, SitemapShop('steady.example', 4))
        self.assertTrue(run.killed)
        saved = json.loads((self.cache / 'pagey.json').read_text(encoding='utf-8'))
        self.assertTrue(saved['partial'])
        new_prices = sorted(D(r['price']) for r in saved['rows'] if D(r['price']) < 100)
        self.assertEqual(new_prices, [D(90 + i) for i in range(5)])   # the save after 5 pages; 6-8 were lost
        self.assertEqual(len({r['url'] for r in saved['rows']}), len(saved['rows']))
        booked = self.booked('n2', 'pagey')
        sent = pagey.calls   # robots, sitemap, 8 pages read and the 9th the kill interrupted
        self.assertEqual(sent, 11)
        self.assertGreaterEqual(booked['booked'], sent)
        self.assertLess(booked['booked'] - sent, cr.BOOK_BLOCK)
        self.dead = False
        self.wall = START + timedelta(days=2)
        again = SitemapShop('pagey.example', 12, price=lambda i: f'{90 + i}.00')
        restart = self.nightly('n3', again, SitemapShop('steady.example', 4))
        self.assertEqual(len(again.read), 7)   # pages 6-12: the lost reads are read again, once
        _, rows = self.snapshot_rows(restart.run, 'pagey')
        self.assertEqual(sorted(D(r['price']) for r in rows), [D(90 + i) for i in range(12)])
        self.assertEqual(restart.alerts, [])

    def test_a_kill_during_the_file_write_leaves_the_previous_file_whole(self):
        """V2c. The kill lands while the shop's file is being replaced. The previous file stays whole and
        readable, and no temporary file is left behind to be published."""
        self.nightly('n1', SitemapShop('pagey.example', 12), SitemapShop('steady.example', 4))
        before = (self.cache / 'pagey.json').read_bytes()

        def killed_replace(tmp, target):
            raise KeyboardInterrupt
        self.wall = START + timedelta(days=1)
        with mock.patch.object(cr, 'replace_with_retry', killed_replace):
            run = self.nightly('n2', SitemapShop('pagey.example', 12, price=lambda i: '1.00'),
                               SitemapShop('steady.example', 4), mode='daily')
        self.assertTrue(run.killed)
        self.assertNotIn('pagey', run.report)
        self.assertEqual((self.cache / 'pagey.json').read_bytes(), before)   # the previous file, byte for byte
        self.assertEqual(list(self.cache.glob('.*.tmp')), [])
        self.assertEqual(sorted(p.name for p in cs.shop_files(self.cache)), ['pagey.json', 'steady.json'])
        [snap] = self.store.snapshots(run_id=run.run, shop_id='pagey', with_data=True)
        self.assertEqual((snap.body, snap.fresh), (before, False))


if __name__ == '__main__':
    unittest.main()
