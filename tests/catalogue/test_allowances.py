"""#538: nightly collection scales with what changed, first reads happen in the catch-up job, failures are honest.

Offline only: synthetic shops on a mock transport, a SQLite ledger and a SQLite catalogue store.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import unittest
from unittest import mock

import httpx2

from app.spending.ledger import ShopLimits
from app.catalogue import budget as cb
from app.catalogue import catchup as cu
from app.catalogue import health
from app.catalogue import refresh as cr
from app.catalogue import store as cs
from app.catalogue.search import CatalogFolder
from app.shops.directory import Shop
from app.reading.safe_web import SafeWeb
from tests.helpers.ledger import START, LedgerCase
from tests.helpers.catalogue import ALLOW, Clock
from tests.helpers.shops import jsonld_page
from tests.helpers.shops import PUBLIC


def shop(sid, platform='html', **kw):
    return Shop(sid, sid.title(), f'https://{sid}.example', platform=platform, currency='USD', provenance='test', **kw)


class Site:
    """Synthetic sitemap shops, one per host: ``count`` product pages each, every page read is recorded."""

    def __init__(self, counts: dict[str, int], fail_ledger_once: set[str] = frozenset()):
        self.counts, self.read = dict(counts), []
        self.products = {sid: {f'/product/galaxy-a{i:03d}-128gb': jsonld_page(f'Galaxy A{i:03d}', f'{100 + i}.00')
                               for i in range(n)} for sid, n in counts.items()}

    def __call__(self, request):
        sid, path = request.url.host.split('.')[0], request.url.path
        if path == '/robots.txt':
            return httpx2.Response(200, text=ALLOW + f'Sitemap: https://{sid}.example/product-sitemap.xml\n')
        if path == '/product-sitemap.xml':
            urls = ''.join(f'<url><loc>https://{sid}.example{p}</loc><lastmod>2026-11-01</lastmod></url>'
                           for p in self.products[sid])
            return httpx2.Response(200, text=f'<urlset>{urls}</urlset>', headers={'content-type': 'application/xml'})
        if path in self.products.get(sid, {}):
            self.read.append((sid, path))
            return httpx2.Response(200, text=self.products[sid][path], headers={'content-type': 'text/html'})
        return httpx2.Response(404)

    def reads(self, sid):
        return sum(1 for s, _ in self.read if s == sid)


class Case(LedgerCase):
    def setUp(self):
        super().setUp()
        self.dir = Path(self.tmp) / 'catalog'
        self.clock = Clock()
        self.wall = START

    def web(self, handler, booker=None):
        return SafeWeb(transport=httpx2.MockTransport(handler), resolver=lambda h, p: [PUBLIC], clock=self.clock,
                       wall_clock=lambda: self.wall, sleep=self.clock.sleep, min_interval_s=0, per_host_cap=100_000,
                       run_cap=100_000, booker=booker)

    def advance(self):
        self.wall += timedelta(minutes=1)
        return self.wall

    def booking(self, shops, catch_up=False, **kw):
        return cr.LedgerBooking(self.ledger, 'run1', shops, catch_up=catch_up, clock=self.clock,
                                sleep=self.clock.sleep, limits=ShopLimits(requests_per_minute=10_000, concurrency=2),
                                **kw)

    def refresh(self, web, s, mode='daily', **kw):
        return cr.ShopRefresh(web, s, cache_dir=self.dir, mode=mode, now=self.advance, sleep=self.clock.sleep,
                              **kw).run()

    def file(self, sid):
        return json.loads((self.dir / f'{sid}.json').read_text(encoding='utf-8'))

    def first_read(self, site, *shops):
        for s in shops:
            self.assertEqual(self.refresh(self.web(site), s, mode='catch-up')['status'], 'ok')


# ---- 1. per-shop nightly allowance ------------------------------------------------------------------------
class AllowanceTests(Case):
    def test_each_platform_has_a_fixed_ceiling_and_the_daily_cap_is_their_sum_plus_a_margin(self):
        self.assertEqual(cb.ceiling('woocommerce'), cb.WOO_MAX_PAGES + 10)
        self.assertEqual(cb.ceiling('shopify'), cb.PAGE_CEILING + cb.SITEMAP_OVERHEAD)
        self.assertEqual(cb.ceiling('html', feed_url='https://x.example/feed.xml'), cb.FEED_CEILING)
        entries = [dict(shop_id='a', platform='shopify'), dict(shop_id='b', platform='woocommerce'),
                   dict(shop_id='c', platform='html', enabled=False)]
        base = cb.daily_cap_for(entries)
        self.assertEqual(base, math.ceil((cb.ceiling('shopify') + cb.ceiling('woocommerce')) * 1.1))
        # a new shop adds a known, bounded cost: its own ceiling plus the margin on it
        bigger = cb.daily_cap_for(entries + [dict(shop_id='d', platform='html')])
        self.assertLessEqual(bigger - base, cb.ceiling('html') * 1.1 + 1)
        # from a directory file: the cap covers every enabled shop's ceiling, and a pinned file is honoured
        from app.shops import directory as shop_dir
        path = Path(self.tmp) / 'directory.json'
        path.write_text(json.dumps(dict(shops=entries)), encoding='utf-8')
        cb.daily_cap.cache_clear()
        self.addCleanup(cb.daily_cap.cache_clear)
        with mock.patch.dict(os.environ, {shop_dir.FILE_ENV: str(path)}), \
                mock.patch.object(shop_dir, 'ensure_current', side_effect=AssertionError('no database')):
            self.assertEqual(cb.daily_cap(), base)

    def test_a_shop_books_its_plan_not_more_and_never_another_shops_share(self):
        big, small = shop('big'), shop('small')
        site = Site({'big': 70, 'small': 7})
        self.first_read(site, big, small)
        site.products['big'].update({f'/product/pixel-{i}-pro': jsonld_page(f'Pixel {i}', '500.00') for i in range(30)})
        booking = self.booking([big, small], block=5)
        web = self.web(site, booking)
        reports = {r['shop_id']: r for r in cr.refresh_all(web, [big, small], cache_dir=self.dir, mode='daily',
                                                           now=self.advance, sleep=self.clock.sleep)}
        for sid in ('big', 'small'):
            reports[sid].update(booking.finish(sid))
        # big: 30 new pages and ceil(70 / 7) = 10 revisits; small: ceil(7 / 7) = 1 revisit
        self.assertEqual((reports['big']['planned_reads'], reports['small']['planned_reads']), (40, 1))
        for sid in ('big', 'small'):
            r = reports[sid]
            self.assertEqual(r['status'], 'ok')
            self.assertLessEqual(r['requests'], r['allowance'])
            self.assertEqual(r['allowance'], 2 + r['planned_reads'] + cr.ALLOWANCE_SLACK)   # robots + sitemap
            self.assertEqual(r['ceiling'], cb.ceiling('html'))
            self.assertLessEqual(r['ledger_booked'], r['allowance'])   # unused bookings were returned

    def redirecting(self, site, *, pages_only=False):
        """The shop answers on www: its bare host redirects every page (and, unless pages_only, its sitemap)."""
        def handle(request):
            path = request.url.path
            if request.url.host.startswith('www.'):
                inner = httpx2.Request('GET', f"https://{request.url.host[4:]}{path}")
                return site(inner)
            if path.startswith('/product/') or (path != '/robots.txt' and not pages_only):
                return httpx2.Response(301, headers={'location': f'https://www.{request.url.host}{path}'})
            return site(request)
        return handle

    def test_a_shop_that_redirects_to_its_www_host_gets_two_requests_a_planned_page(self):
        # karizma and classic_phones, 2-3 Dec: cut off half way every night, 351 bookings for 175 pages.
        for pages_only in (False, True):
            with self.subTest(pages_only=pages_only):
                s = shop('karizma' if not pages_only else 'classic')
                site = Site({s.shop_id: 70})
                web = self.web(self.redirecting(site, pages_only=pages_only))
                self.assertEqual(self.refresh(web, s, mode='catch-up')['status'], 'ok')
                site.products[s.shop_id].update({f'/product/pixel-{i}-pro': jsonld_page(f'Pixel {i}', '500.00')
                                                 for i in range(60)})
                booking = self.booking([s], block=1)
                report = self.refresh(self.web(self.redirecting(site, pages_only=pages_only), booking), s,
                                      allow=booking.allow)
                report.update(booking.finish(s.shop_id))
                self.assertEqual((report['status'], report['planned_reads']), ('ok', 70))   # 60 new, 10 revisits
                self.assertTrue(cs.is_fresh(report))
                self.assertGreater(report['ledger_booked'], 2 * 70)          # every hop is booked
                self.assertLessEqual(report['ledger_booked'], report['allowance'])

    def test_two_hosts_never_lift_a_shop_over_its_ceiling_and_one_host_is_sized_as_before(self):
        s, one = shop('two'), shop('one')
        booking = self.booking([s, one], block=1)
        booking.shops['two.example'].ceiling = 50
        for url in ('https://two.example/', 'https://www.two.example/', 'https://one.example/', 'https://one.example/'):
            booking(url)
        for x in (s, one):
            booking.allow(x.shop_id, 100)
        self.assertEqual((booking.limit('two'), booking.limit('one')), (50, 2 + 100 + cr.ALLOWANCE_SLACK))

    def test_a_shop_past_its_allowance_stops_with_budget_and_others_finish(self):
        hungry, other = shop('hungry'), shop('other')
        site = Site({'hungry': 20, 'other': 5})
        self.first_read(site, hungry, other)
        booking = self.booking([hungry, other], block=1)
        booking.shops['hungry.example'].ceiling = 6   # robots, sitemap and four pages
        site.products['hungry'].update({f'/product/new-{i}-phone': jsonld_page(f'New {i}', '10.00') for i in range(10)})
        reports = {r['shop_id']: r for r in cr.refresh_all(self.web(site, booking), [hungry, other],
                                                           cache_dir=self.dir, now=self.advance, sleep=self.clock.sleep)}
        self.assertEqual(reports['hungry']['status'], 'budget')
        self.assertIn('nightly allowance of 6 requests is used up', reports['hungry']['reason'])
        self.assertEqual(reports['other']['status'], 'ok')
        self.assertTrue(self.file('hungry')['partial'])

    def test_catch_up_and_discovery_runs_have_no_nightly_allowance(self):
        s = shop('pagey')
        self.assertIsNone(self.booking([s], catch_up=True).limit('pagey'))
        self.assertIsNone(self.booking([s], discovery=True).limit('pagey'))
        self.assertEqual(self.booking([s]).limit('pagey'), cb.ceiling('html'))


# ---- 2. the nightly run only refreshes -----------------------------------------------------------------
class NightlyOnlyRefreshes(Case):
    def test_what_counts_as_an_unfinished_first_read(self):
        page, woo, feed = shop('p'), shop('w', 'woocommerce'), shop('f', feed_url='https://f.example/feed.xml')
        self.assertEqual(cr.first_read_left(page, None), 'no catalogue file yet')
        self.assertIsNone(cr.first_read_left(woo, None))    # a listing is read in full every night
        self.assertIsNone(cr.first_read_left(feed, None))
        url = lambda i: f'https://p.example/product/x-{i}'   # noqa: E731
        read = [dict(cr.sitemap_row(page, url(i), None), read_at='2026-11-30T01:00:00+00:00', source='page')
                for i in range(5)]
        unread = [cr.sitemap_row(page, url(100 + i), None) for i in range(cb.UNREAD_FIRST_READ + 1)]
        self.assertIsNone(cr.first_read_left(page, dict(rows=read + unread[:cb.UNREAD_FIRST_READ])))
        self.assertEqual(cr.first_read_left(page, dict(rows=read + unread)), f'{cb.UNREAD_FIRST_READ + 1} pages never read')
        self.assertEqual(cr.first_read_left(page, dict(rows=read, catch_up=dict(started='2026-11-30T00:00:00+00:00',
                                                                                 complete=False))),
                         'a catch-up pass is not complete')
        self.assertIsNone(cr.first_read_left(page, dict(rows=read, catch_up=dict(started='2026-11-30T00:00:00+00:00',
                                                                                  complete=True))))

    def test_a_new_shop_is_skipped_at_night_with_no_request_and_no_booking(self):
        s = shop('newbie', 'shopify')
        hits = []
        booking = self.booking([s])
        report = self.refresh(self.web(lambda r: hits.append(r) or httpx2.Response(500), booking), s)
        self.assertEqual((report['status'], report['requests'], hits), ('skipped', 0, []))
        self.assertTrue(report['catch_up_pending'])
        self.assertEqual(booking.finish('newbie')['ledger_booked'], 0)


# ---- 3. the catch-up job ---------------------------------------------------------------------------------
class CatchUpJob(Case):
    def test_the_queue_finishes_open_passes_first_then_the_closest_to_complete(self):
        a, b, c, d, w = shop('a'), shop('b'), shop('c'), shop('d'), shop('w', 'woocommerce')
        self.dir.mkdir(parents=True)
        url = lambda s, i: f'https://{s}.example/product/x-{i}'   # noqa: E731
        rows = lambda s, n: [cr.sitemap_row(s, url(s.shop_id, i), None) for i in range(n)]   # noqa: E731
        (self.dir / 'a.json').write_text(json.dumps(dict(rows=rows(a, 900))), encoding='utf-8')
        (self.dir / 'b.json').write_text(json.dumps(dict(rows=rows(b, 400))), encoding='utf-8')
        (self.dir / 'c.json').write_text(json.dumps(dict(rows=rows(c, 10), catch_up=dict(
            started='2026-11-30T00:00:00+00:00', complete=False))), encoding='utf-8')
        queue = cu.plan_queue([a, b, c, d, w, shop('off', enabled=False)], self.dir)
        self.assertEqual([q.shop_id for q in queue], ['c', 'b', 'd', 'a'])   # a's backlog is larger than a slot
        self.assertEqual([q.shop_id for q in cu.plan_queue([a, b, c, d], self.dir, skip={'b', 'c'})], ['d', 'a'])
        self.assertEqual(cu.skipped_ids({'CATCH_UP_SKIP': ' x, y ,'}), {'x', 'y'})

    def test_one_shop_at_a_time_each_stopped_when_complete_within_the_job_budget(self):
        one, two, three = shop('one'), shop('two'), shop('three')
        site = Site({'one': 12, 'two': 30, 'three': 40})
        booking = self.booking([one, two, three], catch_up=True)
        order = []
        reports = cu.read_queue(self.web(site, booking), [one, two, three], cache_dir=self.dir, pages=75,
                                now=self.advance, sleep=self.clock.sleep, emit=lambda r: order.append(r['shop_id']))
        self.assertEqual(order, ['one', 'two', 'three'])
        self.assertEqual([site.reads(s) for s in ('one', 'two', 'three')], [12, 30, 33])
        self.assertEqual([r.get('partial', False) for r in reports], [False, False, True])
        self.assertTrue(self.file('one')['catch_up']['complete'])
        self.assertFalse(self.file('three')['catch_up']['complete'])
        self.assertEqual(reports[2]['catch_up_left'], 7)
        self.assertEqual(cu.queue_left([cu.Queued(s, 'x', 0, False) for s in ('one', 'two', 'three')], reports),
                         ['three'])
        # the next job continues the open pass and reads only what is left
        more = cu.read_queue(self.web(site, booking), [three], cache_dir=self.dir, pages=100, now=self.advance,
                             sleep=self.clock.sleep)
        self.assertEqual((site.reads('three'), more[0]['status'], more[0].get('partial')), (40, 'ok', None))
        # with the first read done, the nightly run refreshes the shop again
        self.assertIsNone(cr.first_read_left(three, self.file('three')))

    def test_a_backlog_pass_reads_only_the_pages_never_read(self):
        # zaytoun on 1 Dec: about 16,800 pages never read, no catch_up key, some pages read by nightly runs
        s = shop('zay')
        site = Site({'zay': 340})
        self.dir.mkdir(parents=True)
        paths = list(site.products['zay'])
        url = lambda p: f'https://zay.example{p}'   # noqa: E731
        rows = [dict(cr.sitemap_row(s, url(p), '2026-11-01'), read_at='2026-11-30T01:00:00+00:00', source='page',
                     price='100.00') for p in paths[:20]]
        rows += [cr.sitemap_row(s, url(p), '2026-11-01') for p in paths[20:]]
        (self.dir / 'zay.json').write_text(json.dumps(dict(shop_id='zay', rows=rows,
                                                           fetched_at='2026-11-30T01:30:00+00:00')), encoding='utf-8')
        self.assertEqual(cr.first_read_left(s, self.file('zay')), '320 pages never read')
        [report] = cu.read_queue(self.web(site), [s], cache_dir=self.dir, pages=1000, now=self.advance,
                                 sleep=self.clock.sleep)
        self.assertEqual((site.reads('zay'), report['status'], report.get('partial')), (320, 'ok', None))
        self.assertTrue(self.file('zay')['catch_up']['complete'])
        self.assertIsNone(cr.first_read_left(s, self.file('zay')))

    def test_the_weekly_allowance_running_out_stops_the_job_and_alerts_with_the_shops_queued(self):
        one, two = shop('one'), shop('two')
        site = Site({'one': 30, 'two': 5})
        with mock.patch.dict('app.spending.ledger.LIMITS', {'catalogue:catch-up': (12, 0, None, '0', 12)}):
            booking = self.booking([one, two], catch_up=True, block=1)
            reports = cu.read_queue(self.web(site, booking), [one, two], cache_dir=self.dir, pages=500,
                                    now=self.advance, sleep=self.clock.sleep)
        self.assertEqual([r['shop_id'] for r in reports], ['one'])   # two is never started
        self.assertEqual(reports[0]['status'], 'budget')
        self.assertIn('catalogue:catch-up:2026-W48 exhausted', reports[0]['reason'])
        queue = [cu.Queued('one', 'x', 30, False), cu.Queued('two', 'x', 5, False)]
        [alert] = cu.budget_alerts(queue, reports, run_id='r1', now=START)
        self.assertEqual((alert.shop_id, alert.check, alert.value), (None, 'catch_up_budget', 2))
        self.assertIn('2026-W48', alert.detail)
        self.assertIn('`two`', alert.detail)
        self.assertEqual(cu.budget_alerts(queue, [dict(shop_id='one', status='ok')], run_id='r1', now=START), [])
        from app.catalogue.repair import parse_alert
        self.assertEqual(parse_alert(alert.line()).check, 'catch_up_budget')   # the repair agent accepts it

    def test_a_catch_up_run_publishes_complete_shops_fresh_and_open_passes_not_fresh(self):
        one, two = shop('one'), shop('two')
        site = Site({'one': 5, 'two': 50})
        booking = self.booking([one, two], catch_up=True)
        reports = cu.read_queue(self.web(site, booking), [one, two], cache_dir=self.dir, pages=35,
                                now=self.advance, sleep=self.clock.sleep)
        (self.dir / 'untouched.json').write_text(json.dumps(dict(shop_id='untouched', rows=[])), encoding='utf-8')
        store = cs.CatalogStore(f'sqlite:///{Path(self.tmp) / "catalog.db"}')
        store.create()
        self.addCleanup(store.engine.dispose)
        run_id = store.begin(mode='catch-up', trigger='catch-up')
        result = cu.publish(store, run_id, self.dir, reports)
        self.assertEqual((result['published'], result['fresh']), (2, 1))   # the untouched file is left out
        snaps = {s.shop_id: s for s in store.snapshots(run_id=run_id)}
        self.assertTrue(snaps['one'].fresh)
        self.assertFalse(snaps['two'].fresh)
        self.assertIsNone(snaps['two'].fetched_at)   # never read completely: no read time
        self.assertIsNone(health.automatic_run_today(store))   # a catch-up run is not the nightly run


# ---- a job's own time limit, and shops whose sitemap is gone (#575) -----------------------------------------
class TimeLimit(Case):
    def test_a_job_stops_before_its_time_limit_and_reports_what_it_read(self):
        # zaytoun, 2 Dec: 600 pages in a 20-minute job. It was killed at the limit, with no report (exit 137).
        s = shop('zay')
        site = Site({'zay': 40})

        def slow(request):
            if request.url.path.startswith('/product/'):
                self.clock.t += 2
            return site(request)
        report = self.refresh(self.web(slow), s, mode='catch-up', first_read=True, deadline=self.clock() + 21,
                              clock=self.clock)
        self.assertEqual((report['status'], report['partial'], report['cut']), ('ok', True, True))
        self.assertEqual(report['read'], 11)
        self.assertEqual(report['catch_up_left'], 29)
        self.assertFalse(self.file('zay')['catch_up']['complete'])
        self.assertIsNone(self.file('zay')['fetched_at'])
        again = self.refresh(self.web(site), s, mode='catch-up', first_read=True)   # the next job reads the rest
        self.assertEqual((again['read'], again.get('partial'), site.reads('zay')), (29, None, 40))

    def test_a_listing_out_of_time_is_not_the_shops_failure(self):
        report = self.refresh(self.web(lambda r: httpx2.Response(200, text='[]')), shop('w', 'woocommerce'),
                              mode='catch-up', deadline=self.clock() - 1, clock=self.clock)
        self.assertEqual(report['status'], cr.OUT_OF_TIME)
        self.assertIsNone(cu.made_progress(report))

    def test_a_shop_that_keeps_asking_to_slow_down_does_not_outlast_the_job(self):
        report = self.refresh(self.web(lambda r: httpx2.Response(429, headers={'retry-after': '300'})), shop('p'),
                              mode='catch-up', first_read=True, deadline=self.clock() + 120, clock=self.clock)
        self.assertEqual(report['status'], cr.OUT_OF_TIME)


class KnownPages(Case):
    def test_a_first_read_resumes_from_its_known_pages_when_the_sitemap_is_gone_and_is_never_fresh(self):
        # as_store, 2 Dec: "no readable feed or product sitemap" with 433 pages known and never read.
        s = shop('as')
        site = Site({'as': 340})
        paths = list(site.products['as'])
        url = lambda q: f'https://as.example{q}'   # noqa: E731
        rows = [dict(cr.sitemap_row(s, url(q), None), read_at='2026-11-28T01:00:00+00:00', source='page', price='1.00')
                for q in paths[:10]] + [cr.sitemap_row(s, url(q), None) for q in paths[10:]]
        self.dir.mkdir(parents=True)
        (self.dir / 'as.json').write_text(json.dumps(dict(shop_id='as', rows=rows, fetched_at='2026-11-28T01:00:00+00:00')),
                                          encoding='utf-8')
        gone = lambda r: httpx2.Response(404) if r.url.path.endswith('.xml') else site(r)   # noqa: E731
        report = self.refresh(self.web(gone), s, mode='catch-up', first_read=True, max_pages=200)
        self.assertEqual((report['read'], report['catch_up_left'], report['partial']), (200, 130, True))
        self.assertFalse(self.file('as')['catch_up']['complete'])
        report = self.refresh(self.web(gone), s, mode='catch-up', first_read=True)
        self.assertEqual((report['status'], report['read'], report['partial']), ('ok', 130, True))
        self.assertIn('no readable sitemap', report['reason'])
        self.assertIsNone(cr.first_read_left(s, self.file('as')))          # it leaves the queue ...
        self.assertFalse(cs.is_fresh(report))                              # ... and is not called fresh
        self.assertEqual(self.file('as')['fetched_at'], '2026-11-28T01:00:00+00:00')
        self.assertEqual(len(self.file('as')['rows']), 340)
        # the nightly run reads nothing for it and says so
        self.assertEqual(self.refresh(self.web(gone), s)['status'], 'skipped')

    def test_with_no_known_page_it_is_reported_as_before(self):
        report = self.refresh(self.web(lambda r: httpx2.Response(404)), shop('p'), mode='catch-up', first_read=True)
        self.assertEqual((report['status'], report['reason']), ('skipped', 'no readable feed or product sitemap'))
        self.assertIs(cu.made_progress(report), False)

    def test_a_few_pages_that_always_fail_do_not_keep_a_first_read_open_for_ever(self):
        s = shop('p')
        site = Site({'p': 12})
        bad = list(site.products['p'])[0]
        flaky = lambda r: httpx2.Response(500) if r.url.path == bad else site(r)   # noqa: E731
        report = self.refresh(self.web(flaky), s, mode='catch-up', first_read=True)
        self.assertEqual((report['read'], report['catch_up_left'], report['partial']), (11, 1, True))
        self.assertIsNone(cr.first_read_left(s, self.file('p')))   # the nightly run takes the last page
        self.assertIn('first read done; 1 pages left to the nightly run', report['reason'])
        self.assertEqual(cu.queue_left([cu.Queued('p', 'x', 0, True)], [report]), [])   # not "still queued"
        nightly = self.refresh(self.web(flaky), s)
        self.assertEqual((nightly['status'], cs.is_fresh(nightly)), ('ok', True))   # as_store, 2 Dec
        self.assertFalse(cs.is_fresh(report))


# ---- 6. honest status ------------------------------------------------------------------------------------
class HonestStatus(Case):
    def test_a_budget_cut_keeps_the_last_complete_read_time_and_is_not_fresh(self):
        s = shop('pagey')
        site = Site({'pagey': 20})
        self.first_read(site, s)
        complete = self.file('pagey')['fetched_at']
        site.products['pagey'].update({f'/product/new-{i}-phone': jsonld_page(f'New {i}', '10.00') for i in range(10)})
        booking = self.booking([s], block=1)
        booking.shops['pagey.example'].ceiling = 5
        report = self.refresh(self.web(site, booking), s)
        report.update(booking.finish('pagey'))
        self.assertEqual((report['status'], report['partial']), ('budget', True))
        saved = self.file('pagey')
        self.assertEqual(saved['fetched_at'], complete)      # the real read time, not now
        self.assertTrue(saved['partial'])
        self.assertGreater(saved['read_until'], complete)
        self.assertFalse(cs.is_fresh(report))
        # buyer search judges the file by its fetched_at: the cut-off read is not taken for a fresh one
        folder = CatalogFolder(self.dir)
        self.assertEqual(folder.shops['pagey']['fetched_at'], datetime.fromisoformat(complete))

    def test_saves_mid_run_keep_the_last_complete_read_time_and_a_finished_run_sets_it(self):
        s = shop('pagey')
        site = Site({'pagey': 8})
        with mock.patch.object(cr, 'SAVE_EVERY', 3):
            self.first_read(site, s)
        self.assertNotIn('partial', self.file('pagey'))
        complete = self.file('pagey')['fetched_at']
        writes = []
        orig = cr.ShopRefresh._write

        def spy(self_, rows, *, partial=False):
            orig(self_, rows, partial=partial)
            writes.append(json.loads((self.dir / 'pagey.json').read_text(encoding='utf-8')))
        site.products['pagey'].update({f'/product/new-{i}-phone': jsonld_page(f'New {i}', '10.00') for i in range(6)})
        with mock.patch.object(cr, 'SAVE_EVERY', 3), mock.patch.object(cr.ShopRefresh, '_write', spy):
            self.refresh(self.web(site), s)
        self.assertEqual([w.get('partial', False) for w in writes], [True, True, False])
        self.assertEqual({w['fetched_at'] for w in writes[:2]}, {complete})
        self.assertGreater(writes[-1]['fetched_at'], complete)

    def test_partial_and_skipped_shops_are_never_fresh_and_skipped_ones_raise_no_alert(self):
        self.assertTrue(cs.is_fresh(dict(status='ok')))
        self.assertFalse(cs.is_fresh(dict(status='ok', partial=True)))
        self.assertFalse(cs.is_fresh(dict(status='budget')))
        self.assertFalse(cs.is_fresh(dict(status='failed')))
        report, errors = None, None
        path = Path(self.tmp) / 'r.jsonl'
        path.write_text(json.dumps(dict(shop_id='a', status='ok', partial=True, retried=True, first_try='x'))
                        + '\n', encoding='utf-8')
        report, errors = cs.read_report(path)
        self.assertEqual(report['a'], dict(status='ok', partial=True, retried=True, first_try='x'))
        run = dict(run_id='r', shops={'a': dict(status='skipped', catch_up_pending=True)})
        self.assertIsNone(health.budget_alert(run))


# ---- 5. a named budget alert ------------------------------------------------------------------------------
class BudgetAlert(unittest.TestCase):
    def test_one_alert_names_every_shop_cut_off(self):
        run = dict(run_id='20261202T011700Z-abc123', shops={
            'a': dict(status='budget', reason='product page: catalogue:2026-12-02 exhausted: fetches'),
            'b': dict(status='ok'), 'c': dict(status='budget', reason="the shop's nightly allowance of 40 requests")})
        with mock.patch.object(cb, 'daily_cap', return_value=123456):
            alert = health.budget_alert(run)
        self.assertEqual((alert.shop_id, alert.check, alert.value, alert.run_id), (None, 'budget', 2, run['run_id']))
        self.assertIn('`a`', alert.detail)
        self.assertIn('`c`', alert.detail)
        self.assertNotIn('`b`', alert.detail)
        self.assertIn('123,456', alert.detail)
        from app.catalogue.repair import parse_alert
        self.assertEqual(parse_alert(alert.line()).check, 'budget')


# ---- 7. retries ---------------------------------------------------------------------------------------------
class Retries(Case):
    def test_a_shop_dropped_by_the_ledger_is_tried_once_more_at_the_end(self):
        flaky, steady = shop('flaky'), shop('steady')
        site = Site({'flaky': 7, 'steady': 7})
        self.first_read(site, flaky, steady)
        booking = self.booking([flaky, steady])
        real = booking._refill
        drops = {'flaky': 1}

        def refill(entry):
            if drops.get(entry.shop.shop_id):
                drops[entry.shop.shop_id] -= 1
                raise cr.FetchError('LEDGER', 'the shared ledger could not be reached (OperationalError)')
            return real(entry)
        booking._refill = refill
        order = []
        reports = cr.refresh_all(self.web(site, booking), [flaky, steady], cache_dir=self.dir, now=self.advance,
                                 sleep=self.clock.sleep, emit=lambda r: order.append(r['shop_id']))
        by = {r['shop_id']: r for r in reports}
        self.assertEqual(order, ['steady', 'flaky'])   # the retry comes after every other shop
        self.assertEqual((by['flaky']['status'], by['flaky']['retried']), ('ok', True))
        self.assertIn('could not be reached', by['flaky']['first_try'])
        self.assertNotIn('retried', by['steady'])
        self.assertEqual(len(reports), 2)

    def test_a_second_drop_is_reported_failed_once(self):
        flaky = shop('flaky')
        site = Site({'flaky': 7})
        self.first_read(site, flaky)
        booking = self.booking([flaky])
        booking._refill = lambda entry: (_ for _ in ()).throw(cr.FetchError('LEDGER', 'connection is lost'))
        reports = cr.refresh_all(self.web(site, booking), [flaky], cache_dir=self.dir, now=self.advance,
                                 sleep=self.clock.sleep)
        self.assertEqual([(r['status'], r['retried']) for r in reports], [('failed', True)])

    def test_no_retry_without_time_left_in_the_run(self):
        flaky = shop('flaky')
        site = Site({'flaky': 7})
        self.first_read(site, flaky)
        booking = self.booking([flaky])
        booking._refill = lambda entry: (_ for _ in ()).throw(cr.FetchError('LEDGER', 'connection is lost'))
        [report] = cr.refresh_all(self.web(site, booking), [flaky], cache_dir=self.dir, now=self.advance,
                                  sleep=self.clock.sleep, retry_until=self.clock() + 60, clock=self.clock)
        self.assertEqual(report['status'], 'failed')
        self.assertNotIn('retried', report)
        self.assertIn('no time left', report['retry_skipped'])

    def test_a_refusal_is_not_retried(self):
        s = shop('pagey')
        site = Site({'pagey': 7})
        self.first_read(site, s)
        booking = self.booking([s])
        booking._refill = lambda entry: (_ for _ in ()).throw(cr.FetchError('BUDGET', 'catalogue exhausted'))
        [report] = cr.refresh_all(self.web(site, booking), [s], cache_dir=self.dir, now=self.advance,
                                  sleep=self.clock.sleep)
        self.assertEqual(report['status'], 'budget')
        self.assertNotIn('retried', report)


class BackupRun(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(__import__('tempfile').TemporaryDirectory()))
        self.store = cs.CatalogStore(f'sqlite:///{self.tmp / "c.db"}')
        self.store.create()
        self.addCleanup(self.store.engine.dispose)

    def test_a_timer_run_that_started_and_failed_lets_the_backup_go_ahead(self):
        now = datetime(2026, 12, 2, 1, 47, tzinfo=timezone.utc)
        timer = self.store.begin(mode='daily', trigger='schedule', now=now - timedelta(minutes=30))
        self.assertIsNone(health.automatic_run_today(self.store, now))
        self.store.abandon(timer, 'the job died before publishing')
        self.assertIsNone(health.automatic_run_today(self.store, now))
        folder = self.tmp / 'f'
        folder.mkdir()
        (folder / 'a.json').write_text(json.dumps(dict(shop_id='a', rows=[], fetched_at=now.isoformat())),
                                       encoding='utf-8')
        backup = self.store.begin(mode='daily', trigger='schedule', now=now)
        self.store.publish(folder, report={'a': dict(status='ok')}, run_id=backup, now=now + timedelta(hours=1))
        self.assertEqual(health.automatic_run_today(self.store, now + timedelta(hours=1))['run_id'], backup)


# ---- 8. disabled shops ----------------------------------------------------------------------------------------
class DisabledShops(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(__import__('tempfile').TemporaryDirectory()))
        self.store = cs.CatalogStore(f'sqlite:///{self.tmp / "c.db"}')
        self.store.create()
        self.addCleanup(self.store.engine.dispose)

    def files(self, *sids):
        folder = self.tmp / 'f'
        folder.mkdir(exist_ok=True)
        for sid in sids:
            (folder / f'{sid}.json').write_text(json.dumps(dict(shop_id=sid, rows=[{'url': 'u', 'price': '1'}],
                                                                fetched_at='2026-12-01T01:00:00+00:00')),
                                                encoding='utf-8')
        return folder

    def test_a_disabled_shop_is_not_published_and_drops_out_of_latest(self):
        old = self.store.publish(self.files('live', 'lebtech'), report={'live': dict(status='ok'),
                                                                        'lebtech': dict(status='ok')})
        self.assertEqual(old['published'], 2)
        directory = [shop('live'), shop('lebtech', enabled=False)]
        only = cs.live_shop_ids(directory)
        self.assertEqual(only, {'live'})
        run = self.store.publish(self.files('live', 'lebtech'), report={'live': dict(status='ok')}, only=only)
        self.assertEqual(run['published'], 1)
        self.assertEqual(self.store.run(run['run_id'])['shops']['lebtech']['status'], cs.RETIRED)
        self.assertEqual({s.shop_id for s in self.store.latest(only=only)}, {'live'})
        self.assertEqual({s.shop_id for s in self.store.latest()}, {'live', 'lebtech'})   # leftovers still stored
        out = self.tmp / 'out'
        self.assertEqual(self.store.fetch(out, only=only)['shops'], 1)
        self.assertFalse((out / 'lebtech.json').exists())
        # a pinned run is fetched whole: an evaluation reads exactly what it locked
        self.assertEqual(len(self.store.latest(run_id=old['run_id'])), 2)
        # a retired shop raises no health alert
        self.assertEqual(health.check_run(self.store, run['run_id'], directory=directory), [])

    def test_the_command_line_publishes_and_fetches_enabled_shops_only(self):
        directory = [shop('live'), shop('lebtech', enabled=False)]
        report = self.tmp / 'r.jsonl'
        report.write_text(json.dumps(dict(shop_id='live', status='ok')) + '\n', encoding='utf-8')
        import contextlib
        import io
        with mock.patch('app.shops.directory.load', return_value=directory), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cs.main(['publish', str(self.files('live', 'lebtech')), '--report', str(report)],
                                     store=self.store), 0)
            self.assertEqual(cs.main(['fetch', str(self.tmp / 'out')], store=self.store), 0)
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual((lines[0]['published'], lines[1]['shops']), (1, 1))


if __name__ == '__main__':
    unittest.main()
