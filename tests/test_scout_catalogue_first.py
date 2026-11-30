"""Offline tests for catalogue-first search (#305). Synthetic shops and snapshots; no network, no paid model.

A shop with a fresh snapshot in the local catalogue folder is searched there with no request; a shop whose
snapshot is missing or older than 36 h is asked live and named in the search report and the buyer's answer.
Offers still come from pages read in the run, and every run record carries the catalogue run id.
"""
from datetime import timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from app.scout import catalog
from app.scout.catalog import MANIFEST, ShopSearch
from app.scout.evidence import Evidence
from app.scout.pipeline import ScoutPipeline
from app.scout.shops import Shop
from app.scout.tools import Tools, catalogue_note

from tests.test_scout import ALPHA, BETA, GAMMA, NOW, web
from tests.test_scout_pipeline import PLAN, REQ, RoleProvider, judge

RUN = '20261129T010000Z-ab12'
CH520 = dict(title='Sony WH-CH520 Wireless Headphones', url='https://alpha.example/products/sony-ch520',
             price_min='99.00', price='99.00', currency='USD', available=True, platform='shopify')
CASE = dict(title='Case for Sony WH-CH520 Headphones', url='https://gamma.example/p/case', price_min='5.00',
            price='5.00', currency='USD', available=True, platform='html')
GAMMA_CH520 = dict(title='Sony WH-CH520 Wireless Headphones', url='https://gamma.example/p/ch520',
                   price_min='45.00', price='45.00', currency='USD', available=True, platform='html')


class Folder:
    """A local catalogue folder as ``catalog_store fetch`` writes it: shop files plus ``_snapshot.json``."""

    def __init__(self, test: unittest.TestCase, *, pinned: str | None = None, written_ago_h: float = 1.0):
        tmp = TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.pinned, self.written = pinned, NOW - timedelta(hours=written_ago_h)
        self.shops: dict[str, dict] = {}

    def add(self, shop_id: str, rows: list[dict], *, age_h: float, run_id: str = RUN, manifest: bool = True):
        fetched = (NOW - timedelta(hours=age_h)).isoformat()
        (self.path / f'{shop_id}.json').write_text(json.dumps(dict(shop_id=shop_id, fetched_at=fetched, rows=rows)),
                                                   encoding='utf-8')
        if manifest:
            self.shops[shop_id] = dict(run_id=run_id, sha256='0' * 64, rows=len(rows), priced=len(rows), fresh=True,
                                       fetched_at=fetched)
        self.write()
        return self

    def write(self):
        (self.path / MANIFEST).write_text(json.dumps(dict(fetched_by='catalog_store', written_at=self.written.isoformat(),
                                                          run_id=self.pinned, shops=self.shops)), encoding='utf-8')


def search_in(folder: Folder, shops, w=None, **kwargs) -> ShopSearch:
    return ShopSearch(w or web(), shops, cache_dir=folder.path, now=lambda: NOW, **kwargs)


class CatalogueFirstSearchTests(unittest.TestCase):
    def test_a_fresh_snapshot_is_searched_with_no_request(self):
        folder = Folder(self).add('alpha', [CH520], age_h=5).add('gamma', [GAMMA_CH520], age_h=30)
        w = web()
        report = search_in(folder, [ALPHA, GAMMA], w).search('sony wh-ch520')
        self.assertEqual(w.requests, 0)
        self.assertEqual(report.sources, dict(alpha='catalog', gamma='catalog'))
        self.assertEqual(report.no_fresh, {})
        self.assertEqual({(h.shop_id, h.via, h.price) for h in report.hits},
                         {('alpha', 'catalog', Decimal('99.00')), ('gamma', 'catalog', Decimal('45.00'))})

    def test_a_stale_or_missing_snapshot_is_asked_live_and_said_so(self):
        # alpha: 40 h old, beta: no file, gamma: fresh. Alpha and Beta are asked live.
        folder = Folder(self).add('alpha', [CH520], age_h=40).add('gamma', [GAMMA_CH520], age_h=2)
        w = web()
        search = search_in(folder, [ALPHA, BETA, GAMMA], w)
        tools = Tools(w, search, Evidence())
        out = tools.search('sony wh-ch520', None)
        report = tools.searches[-1]
        self.assertGreater(w.requests, 0)
        self.assertEqual(report['searched_live'], dict(alpha='stale', beta='missing'))
        self.assertEqual(report['catalogue_shops'], 1)
        self.assertEqual(out['searched_live'], ['alpha', 'beta'])
        # Alpha's hit is the live answer (USD 39 from its search), not the stale catalogue row (USD 99).
        live_alpha = [h for h in report['top'] if h['shop'] == 'alpha']
        self.assertEqual([h['price'] for h in live_alpha], ['39.00'])
        note = catalogue_note(tools.searches, tools.shops)
        self.assertEqual(note, 'Searched live: no fresh catalogue for Alpha Shop, Beta Store.')

    def test_a_shop_without_live_search_keeps_its_older_file_and_is_named(self):
        folder = Folder(self).add('alpha', [CH520], age_h=1).add('gamma', [GAMMA_CH520], age_h=50)
        search = search_in(folder, [ALPHA, GAMMA])
        tools = Tools(search.web, search, Evidence())
        tools.search('sony wh-ch520', None)
        self.assertEqual(tools.searches[-1]['older_catalogue'], dict(gamma='stale'))
        self.assertIn('older catalogue', catalogue_note(tools.searches, tools.shops))
        self.assertIn('gamma', {h['shop'] for h in tools.searches[-1]['top']})

    def test_no_catalogue_at_all_is_one_line_not_the_whole_directory(self):
        folder = Folder(self)
        search = search_in(folder, [ALPHA, BETA])
        tools = Tools(search.web, search, Evidence())
        tools.search('sony wh-ch520', None)
        self.assertEqual(catalogue_note(tools.searches, tools.shops), 'Searched live: no fresh catalogue was available.')

    def test_live_first_ignores_the_catalogue(self):
        folder = Folder(self).add('alpha', [CH520], age_h=1)
        w = web()
        report = search_in(folder, [ALPHA], w, catalog_first=False).search('sony wh-ch520')
        self.assertGreater(w.requests, 0)
        self.assertEqual((report.sources, report.no_fresh), (dict(alpha='live'), {}))
        self.assertEqual([h.price for h in report.hits], [Decimal('39.00')])

    def test_the_allowed_age_is_36_hours_unless_overridden(self):
        folder = Folder(self).add('alpha', [CH520], age_h=35.5)
        self.assertEqual(search_in(folder, [ALPHA]).source(ALPHA), 'catalog')
        folder.add('alpha', [CH520], age_h=36.5)
        self.assertEqual(search_in(folder, [ALPHA]).source(ALPHA), 'live')
        with mock.patch.dict(os.environ, {catalog.MAX_AGE_ENV: '72'}):
            self.assertEqual(search_in(folder, [ALPHA]).source(ALPHA), 'catalog')

    def test_a_folder_without_manifest_uses_each_files_read_time(self):
        folder = Folder(self)
        folder.add('alpha', [CH520], age_h=3, manifest=False)
        (folder.path / MANIFEST).unlink()
        search = search_in(folder, [ALPHA])
        self.assertEqual(search.source(ALPHA), 'catalog')
        self.assertEqual(search.catalog_record()['shops']['alpha']['age_hours'], 3.0)


class TrialShopTests(unittest.TestCase):
    def test_shops_on_trial_are_not_searched(self):
        trial = Shop('newshop', 'New Shop', 'https://new.example', platform='woocommerce', provenance='test')
        trial.trial = True   # the registry field A2 (#310) adds; read with getattr until then
        folder = Folder(self).add('alpha', [CH520], age_h=1).add('newshop', [CH520], age_h=1)
        w = web()
        search = search_in(folder, [ALPHA, trial], w)
        report = search.search('sony wh-ch520')
        self.assertEqual([s.shop_id for s in search.shops], ['alpha'])
        self.assertEqual((report.shops_asked, set(report.sources)), (1, {'alpha'}))
        self.assertEqual(search.catalog_record()['trial_skipped'], ['newshop'])
        self.assertNotIn('newshop', Tools(w, search, Evidence()).shops)


class NightlySkipSearchTests(unittest.TestCase):
    def test_a_shop_the_nightly_run_skips_is_still_searched_live(self):   # #363
        import dataclasses
        walled = dataclasses.replace(ALPHA, nightly_refresh=False)
        folder = Folder(self).add('alpha', [CH520], age_h=40)   # catch-up rows carried over, now stale
        w = web()
        search = search_in(folder, [walled], w)
        self.assertEqual([s.shop_id for s in search.shops], ['alpha'])
        report = search.search('sony wh-ch520')
        self.assertGreater(w.requests, 0)
        self.assertEqual((report.sources, report.no_fresh), (dict(alpha='live'), dict(alpha='stale')))
        self.assertEqual([h.price for h in report.hits], [Decimal('39.00')])   # the live answer, not the old row


class RankingTests(unittest.TestCase):
    def test_catalogue_and_live_hits_are_ranked_on_one_scale(self):
        # The same title from a fresh catalogue (gamma, USD 45) and from a live search (alpha, USD 39): the
        # same strength, so the cheaper one leads; an accessory listing ranks below both devices.
        folder = Folder(self).add('gamma', [GAMMA_CH520, CASE], age_h=1)
        search = search_in(folder, [ALPHA, GAMMA])
        report = search.search('sony wh-ch520')
        self.assertEqual(report.sources, dict(alpha='live', gamma='catalog'))
        top = [(h.shop_id, h.price) for h in report.hits]
        self.assertEqual(top[:2], [('alpha', Decimal('39.00')), ('gamma', Decimal('45.00'))])
        live, cat = report.hits[0], report.hits[1]
        self.assertNotEqual(live.via, 'catalog')
        self.assertEqual(cat.via, 'catalog')
        self.assertEqual(max(search.rank('sony wh-ch520', live.title), live.match),
                         max(search.rank('sony wh-ch520', cat.title), cat.match))
        self.assertEqual(report.hits[-1].title, CASE['title'])
        self.assertLess(search.rank('sony wh-ch520', CASE['title']), search.rank('sony wh-ch520', cat.title))


class SnapshotTests(unittest.TestCase):
    def fetcher(self, folder: Folder, *, fail: Exception | None = None):
        calls = []

        def fetch(path, run_id):
            calls.append((Path(path), run_id))
            if fail is not None:
                raise fail
            folder.pinned = run_id
            folder.written = NOW
            folder.add('alpha', [CH520], age_h=4, run_id=run_id or RUN)
            return dict(shops=1, rows=1, priced=1, runs=1)
        return fetch, calls

    def test_a_missing_snapshot_is_fetched(self):
        folder = Folder(self)
        fetch, calls = self.fetcher(folder)
        status = search_in(folder, [ALPHA]).ensure_snapshot(fetch=fetch)
        self.assertEqual(calls, [(folder.path, None)])
        self.assertEqual((status['action'], status['run_id'], status['shops']), ('fetched', RUN, 1))

    def test_a_fresh_snapshot_is_kept(self):
        folder = Folder(self).add('alpha', [CH520], age_h=5)
        fetch, calls = self.fetcher(folder)
        self.assertEqual(search_in(folder, [ALPHA]).ensure_snapshot(fetch=fetch)['action'], 'kept')
        self.assertEqual(calls, [])

    def test_a_stale_or_day_old_copy_is_fetched_again(self):
        for age_h, written_ago_h in ((40, 1), (5, 22)):
            folder = Folder(self, written_ago_h=written_ago_h).add('alpha', [CH520], age_h=age_h)
            fetch, calls = self.fetcher(folder)
            self.assertEqual(search_in(folder, [ALPHA]).ensure_snapshot(fetch=fetch)['action'], 'fetched')
            self.assertEqual(calls, [(folder.path, None)])

    def test_a_pinned_run_is_kept_and_a_requested_run_is_put_in_place(self):
        folder = Folder(self, pinned='pinned-run', written_ago_h=60).add('alpha', [CH520], age_h=60,
                                                                         run_id='pinned-run')
        fetch, calls = self.fetcher(folder)
        status = search_in(folder, [ALPHA]).ensure_snapshot(fetch=fetch)
        self.assertEqual((status['action'], status['run_id'], calls), ('kept', 'pinned-run', []))
        status = search_in(folder, [ALPHA]).ensure_snapshot('pinned-run', fetch=fetch)
        self.assertEqual((status['action'], calls), ('kept', []))
        status = search_in(folder, [ALPHA]).ensure_snapshot('other-run', fetch=fetch)
        self.assertEqual((status['action'], status['run_id'], calls), ('fetched', 'other-run', [(folder.path, 'other-run')]))

    def test_a_failed_fetch_goes_live_but_a_failed_pinned_fetch_stops(self):
        folder = Folder(self)
        fetch, _ = self.fetcher(folder, fail=LookupError('TECHSCOUT_CATALOG_URL is not set'))
        status = search_in(folder, [ALPHA]).ensure_snapshot(fetch=fetch)
        self.assertEqual((status['action'], status['error']), ('failed', 'TECHSCOUT_CATALOG_URL is not set'))
        fetch, _ = self.fetcher(folder, fail=RuntimeError('postgresql://user:secret@host/db refused'))
        status = search_in(folder, [ALPHA]).ensure_snapshot(fetch=fetch)
        self.assertEqual(status['error'], 'RuntimeError')   # never the connection details
        with self.assertRaises(RuntimeError):
            search_in(folder, [ALPHA]).ensure_snapshot('pinned-run', fetch=fetch)

    def test_without_a_catalogue_login_nothing_is_contacted(self):
        folder = Folder(self)
        with mock.patch.dict(os.environ, {'TECHSCOUT_CATALOG_URL': ''}):
            status = search_in(folder, [ALPHA]).ensure_snapshot()
        self.assertEqual(status['action'], 'failed')
        self.assertIn('TECHSCOUT_CATALOG_URL is not set', status['error'])


class RunRecordTests(unittest.TestCase):
    def test_every_run_record_carries_the_catalogue_run_and_snapshot_ages(self):
        folder = Folder(self).add('alpha', [CH520], age_h=5).add('gamma', [GAMMA_CH520], age_h=40)
        w = web()
        search = search_in(folder, [ALPHA, BETA, GAMMA], w)
        search.snapshot_status = dict(action='kept', run_id=RUN, pinned=False)
        result = ScoutPipeline(RoleProvider(Plan=PLAN, Judgements=judge), web=w, search=search).run(dict(REQ))
        record = result.public()['catalog']
        self.assertEqual(record['run_id'], RUN)
        self.assertEqual(record['runs'], [RUN])
        self.assertEqual(record['max_age_hours'], 36.0)
        self.assertEqual(record['shops']['alpha'], dict(run_id=RUN, age_hours=5.0, sha256='0' * 64, search='catalog'))
        self.assertEqual(record['shops']['beta']['search'], 'live')
        self.assertEqual(record['shops']['gamma']['age_hours'], 40.0)
        self.assertEqual(record['no_fresh'], ['beta', 'gamma'])
        self.assertEqual(record['snapshot']['action'], 'kept')
        json.dumps(result.public(), default=str)   # the record is JSON-safe
        # The offer comes from the product page read in this run (USD 42), not the catalogue row (USD 99).
        best = [o for o in result.offers if o.tier == 'best']
        self.assertEqual([(o.shop_id, o.price) for o in best], [('alpha', Decimal('42.00'))])
        self.assertIn('Searched live: no fresh catalogue for Beta Store.', result.message)
        self.assertIn('older catalogue', result.message)

    def test_the_record_of_a_pinned_run(self):
        folder = Folder(self, pinned='eval-run').add('alpha', [CH520], age_h=5, run_id='eval-run')
        record = search_in(folder, [ALPHA]).catalog_record()
        self.assertEqual((record['run_id'], record['pinned_run']), ('eval-run', 'eval-run'))


class CompareTests(unittest.TestCase):
    def test_the_comparison_names_what_catalogue_first_lost(self):
        from eval import compare_305

        def rec(offers, leads, live=None):
            return dict(request=dict(id='D01'), status='offers', seconds=10, retailer_requests=5,
                        offers=[dict(tier='best', shop_id=s, url=u) for s, u in offers],
                        searches=[dict(top=[dict(shop=s, url=u) for s, u in leads], searched_live=live or {})],
                        catalog=dict(run_id=RUN))
        live = rec([('alpha', 'https://a/1'), ('beta', 'https://b/1')], [('alpha', 'https://a/1'), ('beta', 'https://b/1')])
        cat = rec([('alpha', 'https://a/1?x=1')], [('alpha', 'https://a/1'), ('beta', 'https://b/1')], dict(gamma='stale'))
        row = compare_305.compare(live, cat)
        self.assertEqual((row['lost_offer_shops'], row['lost_offer_products']), (['beta'], ['b/1']))
        self.assertEqual((row['lost_lead_shops'], row['search_lost_products']), ([], []))
        self.assertEqual((row['catalog_run'], row['searched_live']), (RUN, ['gamma']))

    def test_www_and_scheme_do_not_make_a_product_lost(self):
        from eval import compare_305
        self.assertEqual(compare_305.url_key('https://www.Shop.example/products/x/?v=1'),
                         compare_305.url_key('http://shop.example/products/x'))


if __name__ == '__main__':
    unittest.main()
