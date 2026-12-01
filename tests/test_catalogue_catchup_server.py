"""#538 on the demo server (#532): the scheduled catch-up plans on GitHub, reads one shop per server job and
publishes each shop as its own catch-up run. Offline: a fake runner, a SQLite catalogue store, no AWS or shop."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from app.scout import catalog_catchup as cu
from app.scout import catalog_refresh as cr
from app.scout import catalog_store as cs
from app.scout import server_reads as sr
from app.scout.shops import Shop

NIGHT = datetime(2026, 12, 1, 21, 0, tzinfo=timezone.utc)     # 23:00 Beirut
DAY = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]


def entry(sid, platform='html'):
    return dict(shop_id=sid, name=sid.title(), origin=f'https://{sid}.example', platform=platform,
                currency='USD', provenance='test')


def shop(sid, platform='html'):
    return Shop(**entry(sid, platform))


def rows(s, read, unread):
    url = lambda i: f'https://{s.shop_id}.example/product/x-{i}'   # noqa: E731
    out = [dict(cr.sitemap_row(s, url(i), None), read_at='2026-11-30T01:00:00+00:00', source='page', price='1.00')
           for i in range(read)]
    return out + [cr.sitemap_row(s, url(read + i), None) for i in range(unread)]


class FakeRunner:
    """Writes what a server catalogue job would: the shop's file and its report line."""

    def __init__(self, answers):
        self.answers, self.specs = answers, []

    def run_job(self, spec, *, seconds, out_dir):
        self.specs.append((spec, seconds))
        sid = spec['shops'][0]['shop_id']
        status, partial, code = self.answers[sid]
        catalog = Path(out_dir) / 'out' / 'catalog'
        catalog.mkdir(parents=True, exist_ok=True)
        s = shop(sid)
        payload = dict(shop_id=sid, origin=s.origin, rows=rows(s, 5, 0 if not partial else 400),
                       fetched_at=None if partial else '2026-12-01T21:20:00+00:00')
        (catalog / f'{sid}.json').write_text(json.dumps(payload), encoding='utf-8')
        report = dict(shop_id=sid, status=status, rows=5, priced=5, read=40, requests=42)
        if partial:
            report['partial'] = True
        if code == 0:
            (Path(out_dir) / 'out' / 'report.jsonl').write_text(json.dumps(report) + '\n', encoding='utf-8')
        return code


class ServerCatchUp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.store = cs.CatalogStore(f'sqlite:///{self.tmp / "c.db"}')
        self.store.create()
        self.addCleanup(self.store.engine.dispose)
        self.directory = [shop('big'), shop('done'), shop('newbie')]
        self.entries = [entry(s.shop_id) for s in self.directory]
        folder = self.tmp / 'seed'
        folder.mkdir()
        for s, payload in ((self.directory[0], dict(rows=rows(self.directory[0], 20, 400))),
                           (self.directory[1], dict(rows=rows(self.directory[1], 30, 0)))):
            (folder / f'{s.shop_id}.json').write_text(json.dumps(dict(payload, shop_id=s.shop_id, origin=s.origin,
                                                                      fetched_at='2026-11-30T01:30:00+00:00')),
                                                      encoding='utf-8')
        self.store.publish(folder, report={'big': dict(status='ok'), 'done': dict(status='ok')})
        self.said = []

    def serve(self, runner, now=NIGHT, **kw):
        with mock.patch.dict('os.environ', {'CATCH_UP_SKIP': ''}):
            return cu.run_server(runner=runner, store=self.store, directory=self.directory, entries=self.entries,
                                 work=self.tmp / 'work', now=now, say=self.said.append, **kw)

    def test_each_queued_shop_is_read_by_its_own_server_job_and_published_as_a_catch_up_run(self):
        runner = FakeRunner({'big': ('ok', False, 0), 'newbie': ('ok', False, 0)})
        code, queue, reports, alerts = self.serve(runner)
        self.assertEqual(code, 0)
        self.assertEqual([q.shop_id for q in queue], ['big', 'newbie'])   # done is complete; newbie has no file
        self.assertEqual([s['shops'][0]['shop_id'] for s, _ in runner.specs], ['big', 'newbie'])
        for spec, seconds in runner.specs:
            self.assertEqual((spec['job'], spec['mode'], spec['first_read'], spec['shopify_listing']),
                             ('catalogue', 'catch-up', True, True))
            self.assertEqual(len(spec['shops']), 1)                 # one shop at a time
            self.assertLessEqual(seconds, cu.SERVER_SLOT_MIN * 60)
        runs = [r for r in self.store.runs() if r['mode'] == 'catch-up']
        self.assertEqual(len(runs), 2)
        self.assertEqual({r['trigger'] for r in runs}, {'catch-up'})
        latest = {s.shop_id: s for s in self.store.latest()}
        self.assertTrue(latest['big'].fresh)
        self.assertEqual(alerts, [])
        self.assertNotIn('://', '\n'.join(self.said))   # counts and shop ids only in the log

    def test_an_open_pass_is_published_not_fresh_and_the_budget_alert_names_the_queue(self):
        runner = FakeRunner({'big': ('budget', True, 0)})
        code, queue, reports, alerts = self.serve(runner)
        self.assertEqual((code, len(runner.specs)), (0, 1))     # the week's allowance is out: newbie waits
        [alert] = alerts
        self.assertEqual((alert.check, alert.value), ('catch_up_budget', 2))
        self.assertFalse({s.shop_id: s for s in self.store.latest()}['big'].fresh)

    def test_outside_the_night_or_the_window_nothing_is_started(self):
        runner = FakeRunner({})
        code, queue, _, _ = self.serve(runner, now=DAY)
        self.assertEqual((code, runner.specs), (sr.NOT_NOW, []))
        self.assertEqual(len(queue), 2)
        late = datetime(2026, 12, 2, 0, 40, tzinfo=timezone.utc)   # five minutes before the nightly window
        self.assertEqual(self.serve(runner, now=late)[0], sr.NOT_NOW)

    def test_a_failed_server_job_abandons_its_run_and_stops(self):
        runner = FakeRunner({'big': ('ok', False, 1)})
        code, _, reports, _ = self.serve(runner)
        self.assertEqual((code, reports, len(runner.specs)), (1, [], 1))
        [run] = [r for r in self.store.runs() if r['mode'] == 'catch-up']
        self.assertTrue(cs.is_abandoned(run))

    def test_the_command_waits_for_the_guards(self):
        with mock.patch.object(sr, 'current_guard', return_value='outside Beirut night hours'), \
                mock.patch.object(cs.CatalogStore, 'from_env', return_value=self.store), \
                mock.patch.object(sr, 'ServerRunner') as runner, mock.patch('sys.stdout', new=io.StringIO()):
            self.assertEqual(cu.main(['server']), sr.NOT_NOW)
            runner.assert_not_called()


class CatalogueJobFirstRead(unittest.TestCase):
    def test_first_read_is_a_catch_up_pass_and_reaches_the_refresh(self):
        with self.assertRaises(ValueError):
            sr.catalogue_spec([entry('a')], ['a'], run_id='r1', mode='daily', first_read=True)
        spec = sr.catalogue_spec([entry('a')], ['a'], run_id='r1', mode='catch-up', first_read=True)
        self.assertTrue(spec['first_read'])
        self.assertNotIn('first_read', sr.catalogue_spec([entry('a')], ['a'], run_id='r1', mode='catch-up'))
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        seen = {}

        def refresh_all(web, shops, **kw):
            seen.update(kw)
            return []
        store = mock.MagicMock()
        store._newest.return_value = {}
        with mock.patch('app.scout.catalog.active_eval_lock', return_value=None), \
                mock.patch('app.scout.catalog.open_ledger'), \
                mock.patch('app.scout.catalog_refresh.LedgerBooking'), \
                mock.patch('app.scout.catalog_refresh.refresh_all', side_effect=refresh_all), \
                mock.patch('app.scout.catalog_store.CatalogStore.from_env', return_value=store), \
                mock.patch('sys.stderr', new=io.StringIO()):
            sr.job_main(base64.b64encode(json.dumps(spec).encode()).decode(), out=tmp)
        self.assertTrue(seen['first_read'])
        self.assertEqual(seen['mode'], 'catch-up')


class Workflow(unittest.TestCase):
    def test_the_catch_up_runs_on_the_server_in_night_slots(self):
        text = (ROOT / '.github' / 'workflows' / 'catalog-catchup.yml').read_text(encoding='utf-8')
        self.assertIn("cron: '45 20,21,22,23 * * *'", text)
        self.assertIn("cron: '45 3 * * *'", text)
        self.assertIn('python -m app.scout.catalog_catchup server', text)
        self.assertIn('environment: demo', text)
        self.assertIn('id-token: write', text)
        # daytime runs read on a GitHub runner (Hasan, 1 Dec), night slots on the server
        self.assertIn("cron: '30 5,11,17 * * *'", text)
        self.assertIn("WHERE: ${{ inputs.where || (github.event.schedule == '30 5,11,17 * * *' && 'github' || 'server') }}",
                      text)


if __name__ == '__main__':
    unittest.main()
