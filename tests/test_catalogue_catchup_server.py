"""The reading queue (#538, #575) on the demo server (#532): planned on GitHub, one shop per server job, each
shop published as its own run, trial shops decided from that read. Offline: a fake runner, a SQLite catalogue
store and shop directory, no AWS, GitHub or shop."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from app.scout import admission as adm
from app.scout import catalog_catchup as cu
from app.scout import catalog_health as health
from app.scout import catalog_refresh as cr
from app.scout import catalog_store as cs
from app.scout import server_reads as sr
from app.scout import shop_store as ss
from app.scout import shop_trials as st
from app.scout.shops import Shop

NIGHT = datetime(2026, 12, 1, 21, 0, tzinfo=timezone.utc)     # 23:00 Beirut
DAY = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]


def entry(sid, platform='html', **kw):
    return dict(shop_id=sid, name=sid.title(), origin=f'https://{sid}.example', platform=platform,
                currency='USD', provenance='test', **kw)


def shop(sid, platform='html', **kw):
    return Shop(**entry(sid, platform, **kw))


def rows(s, read, unread):
    url = lambda i: f'https://{s.shop_id}.example/product/x-{i}'   # noqa: E731
    out = [dict(cr.sitemap_row(s, url(i), None), read_at='2026-11-30T01:00:00+00:00', source='page', price='1.00')
           for i in range(read)]
    return out + [cr.sitemap_row(s, url(read + i), None) for i in range(unread)]


def phones(s, n, *, start=0):
    """Priced phone rows, enough of them to meet the product rule."""
    return [dict(cr.sitemap_row(s, f'https://{s.shop_id}.example/product/samsung-galaxy-s{i}', None),
                 title=f'Samsung Galaxy S24 {i} 128GB smartphone', read_at='2026-12-01T21:10:00+00:00', source='page',
                 price='500.00') for i in range(start, start + n)]


class FakeRunner:
    """Writes what a server catalogue job would: the shop's file and its report line. ``answers``: per shop,
    (status, partial, exit code) or an exception, or a list of those; ``rows`` overrides the file's rows."""

    def __init__(self, answers, rows=None, extra=None):
        self.answers, self.rows, self.extra, self.specs = answers, rows or {}, extra or {}, []

    def run_job(self, spec, *, seconds, out_dir):
        self.specs.append((spec, seconds))
        sid = spec['shops'][0]['shop_id']
        answer = self.answers[sid]
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, Exception):
            raise answer
        status, partial, code = answer
        catalog = Path(out_dir) / 'out' / 'catalog'
        catalog.mkdir(parents=True, exist_ok=True)
        s = shop(sid)
        payload = dict(shop_id=sid, origin=s.origin, rows=self.rows.get(sid) or rows(s, 5, 0 if not partial else 400),
                       fetched_at=None if partial else '2026-12-01T21:20:00+00:00')
        if status != 'skipped':
            (catalog / f'{sid}.json').write_text(json.dumps(payload), encoding='utf-8')
        report = dict(shop_id=sid, status=status, rows=5, priced=5, read=40, requests=42)
        if partial:
            report['partial'] = True
        report.update(self.extra.get(sid) or {})
        if code == 0:
            (Path(out_dir) / 'out' / 'report.jsonl').write_text(json.dumps(report) + '\n', encoding='utf-8')
        return code

    @property
    def order(self):
        return [spec['shops'][0]['shop_id'] for spec, _ in self.specs]


class FakeGitHub:
    def __init__(self, issues=()):
        self.issues, self.opened = list(issues), []

    def review_issues(self):
        return self.issues

    def open_issue(self, title, body):
        self.opened.append(title)
        return f'https://github.com/x/issues/{len(self.opened)}'


class QueueCase(unittest.TestCase):
    """``big``: 400 pages unread; ``done``: complete; ``newbie``: never read. Trial shops are added per test."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.store = cs.CatalogStore(f'sqlite:///{self.tmp / "c.db"}')
        self.store.create()
        self.addCleanup(self.store.engine.dispose)
        self.shops = ss.ShopDirectory(self.store)
        self.shops.create()
        self.directory = [shop('big'), shop('done'), shop('newbie')]
        self.entries = [entry(s.shop_id) for s in self.directory]
        self.records = {}
        self.seed(big=dict(rows=rows(self.directory[0], 20, 400)), done=dict(rows=rows(self.directory[1], 30, 0)))
        self.said, self.slept = [], []

    def seed(self, *, mode='daily', trigger='schedule', now=None, report=None, **payloads):
        folder = Path(tempfile.mkdtemp(dir=self.tmp))
        for sid, payload in payloads.items():
            (folder / f'{sid}.json').write_text(json.dumps(dict(dict(
                shop_id=sid, origin=f'https://{sid}.example', fetched_at='2026-11-30T01:30:00+00:00'), **payload)),
                encoding='utf-8')
        return self.store.publish(folder, report=report or {sid: dict(status='ok') for sid in payloads}, mode=mode,
                                  trigger=trigger, now=now or NIGHT - timedelta(hours=20))['run_id']

    def add_trial(self, sid, platform='html', *, checked='2026-12-01T05:00:00Z', trial=None):
        e = entry(sid, platform)
        self.shops.apply(sid, to_status='trial', fields={k: v for k, v in e.items() if k != 'shop_id'},
                         reason='passed the contract', actor='workflow:Shop discovery#1')
        self.entries.append(dict(e, trial=True))
        self.directory.append(shop(sid, platform, trial=True))
        self.records[sid] = dict(shop_id=sid, origin=e['origin'], name=e['name'], checked_at=checked, contract=2,
                                 **({'trial': trial} if trial else {}))

    def trials(self, github=None):
        writer = ss.Writer(self.shops, actor='workflow:Catalogue catch-up#7', source_commit='b' * 40)
        return st.Trials(self.entries, store=self.store, github=github or FakeGitHub(), records=self.records,
                         writer_factory=lambda: writer, say=self.said.append)

    def serve(self, runner, now=NIGHT, *, window=None, github=None, trials=None, clock=lambda: 0.0):
        with mock.patch.dict('os.environ', {'CATCH_UP_SKIP': ''}):
            return cu.run_queue(reader=cu.ServerReader(runner, self.entries), store=self.store,
                                directory=self.directory, trials=trials or self.trials(github),
                                work=Path(tempfile.mkdtemp(dir=self.tmp)), now=now, sleep=self.slept.append,
                                window=window or timedelta(minutes=50), clock=clock, say=self.said.append)

    def status(self, sid):
        return self.shops.shop(sid)['status']


class ServerQueue(QueueCase):
    def test_each_queued_shop_is_read_by_its_own_server_job_and_published_as_a_catch_up_run(self):
        runner = FakeRunner({'big': ('ok', False, 0), 'newbie': ('ok', False, 0)})
        code, queue, reports, alerts = self.serve(runner)
        self.assertEqual(code, 0)
        self.assertEqual([q.shop_id for q in queue], ['big', 'newbie'])   # done is complete; newbie has no file
        self.assertEqual(runner.order, ['big', 'newbie'])
        for spec, seconds in runner.specs:
            self.assertEqual((spec['job'], spec['mode'], spec['first_read'], spec['shopify_listing']),
                             ('catalogue', 'catch-up', True, True))
            self.assertEqual(len(spec['shops']), 1)                 # one shop at a time
            self.assertLessEqual(seconds, 50 * 60)
        runs = [r for r in self.store.runs() if r['mode'] == 'catch-up']
        self.assertEqual(len(runs), 2)
        self.assertEqual({r['trigger'] for r in runs}, {'catch-up'})
        self.assertTrue({s.shop_id: s for s in self.store.latest()}['big'].fresh)
        self.assertEqual(alerts, [])
        self.assertNotIn('://', '\n'.join(self.said))   # counts and shop ids only in the log

    def test_the_pages_given_to_a_job_fit_in_the_time_left(self):
        # 2 Dec: zaytoun got the whole slot's 600 pages with 20 minutes left, and was killed at the limit.
        times = iter([0, 0, 30 * 60, 30 * 60, 30 * 60])
        runner = FakeRunner({'big': ('ok', True, 0), 'newbie': ('ok', True, 0)})
        self.serve(runner, clock=lambda: next(times))
        for spec, seconds in runner.specs:
            self.assertLess(spec['max_pages'] * cu.SECONDS_PER_PAGE, seconds - sr.JOB_GRACE_S)
        self.assertEqual([s for _, s in runner.specs], [50 * 60, 20 * 60])

    def test_an_open_pass_is_published_not_fresh_and_the_budget_alert_names_the_queue(self):
        runner = FakeRunner({'big': ('budget', True, 0)})
        code, queue, reports, alerts = self.serve(runner)
        self.assertEqual((code, len(runner.specs)), (0, 1))     # the week's allowance is out: newbie waits
        [alert] = alerts
        self.assertEqual((alert.check, alert.value), ('catch_up_budget', 2))
        self.assertFalse({s.shop_id: s for s in self.store.latest()}['big'].fresh)

    def test_with_too_little_of_the_window_left_nothing_is_started(self):
        runner = FakeRunner({})
        for now in (DAY, datetime(2026, 12, 2, 0, 40, tzinfo=timezone.utc)):   # day; five minutes to the nightly run
            code, queue, _, _ = self.serve(runner, now=now, window=sr.read_window(now) or timedelta(seconds=1))
            self.assertEqual((code, runner.specs, len(queue)), (sr.NOT_NOW, [], 2))

    def test_the_command_waits_for_the_guards_and_a_backup_skips_after_the_timers_run(self):
        self.enterContext(mock.patch('app.scout.shops.load', return_value=[]))
        self.enterContext(mock.patch.object(adm, 'load_registry', return_value=[]))
        with mock.patch.object(cs.CatalogStore, 'from_env', return_value=self.store), \
                mock.patch.object(sr, 'ServerRunner') as runner, mock.patch('sys.stdout', new=io.StringIO()) as out:
            with mock.patch.object(sr, 'current_guard', return_value='outside Beirut night hours'):
                self.assertEqual(cu.main(['server']), sr.NOT_NOW)
            run_id = self.store.begin(mode='catch-up', trigger='catch-up')
            self.store.abandon(run_id, 'x')
            with mock.patch.object(sr, 'current_guard', return_value=None):
                self.assertEqual(cu.main(['server', '--unless-recent']), sr.NOT_NOW)
            runner.assert_not_called()
        self.assertIn(run_id, out.getvalue())

    def test_a_run_counts_as_recent_for_45_minutes_after_it_ends(self):
        self.assertIsNone(cu.recent_run(self.store, NIGHT))             # the nightly runs do not count
        run_id = self.store.begin(mode='catch-up', trigger='catch-up', now=NIGHT - timedelta(minutes=80))
        self.store.abandon(run_id, 'x', now=NIGHT - timedelta(minutes=40))
        self.assertEqual(cu.recent_run(self.store, NIGHT), run_id)
        self.assertIsNone(cu.recent_run(self.store, NIGHT + timedelta(minutes=10)))


class FailuresDoNotBlock(QueueCase):
    def test_a_failed_job_is_recorded_and_skipped_and_the_rest_are_still_read(self):
        runner = FakeRunner({'big': ('ok', False, 137), 'newbie': ('ok', False, 0)})
        code, queue, reports, _ = self.serve(runner)
        self.assertEqual((code, runner.order, [r['shop_id'] for r in reports]), (0, ['big', 'newbie'], ['newbie']))
        bad = next(r for r in self.store.runs() if cs.is_abandoned(r))
        self.assertIn('exit 137', bad['shops']['big']['reason'])
        self.assertTrue({s.shop_id: s for s in self.store.latest()}['newbie'].fresh)

    def test_it_is_not_retried_first_and_after_three_failures_it_is_reported(self):
        for n in range(3):
            now = NIGHT + timedelta(hours=n)
            runner = FakeRunner({'big': ('ok', False, 137), 'newbie': ('ok', True, 0)})
            with mock.patch.object(cs, 'utcnow', return_value=now):
                _, _, _, alerts = self.serve(runner, now=now + timedelta(minutes=1))
            self.assertEqual(runner.order, ['big', 'newbie'] if n == 0 else ['newbie', 'big'])
            self.assertEqual([a.check for a in alerts], ['catch_up_stuck'] if n == 2 else [])
        self.assertIn('`big`: the job ended with exit 137', alerts[0].detail)
        self.assertEqual(alerts[0].value, 1)
        from app.scout.repair import parse_alert
        self.assertEqual(parse_alert(alerts[0].line()).check, 'catch_up_stuck')

    def test_failing_shops_take_turns_and_progress_clears_the_count(self):
        for sid, hours in (('big', 5), ('newbie', 3)):
            run_id = self.store.begin(mode='catch-up', trigger='catch-up', now=NIGHT - timedelta(hours=hours))
            self.store.abandon(run_id, 'x', shops={sid: dict(status='failed', reason='y', read=0)},
                               now=NIGHT - timedelta(hours=hours))
        runner = FakeRunner({'big': ('ok', True, 0), 'newbie': ('ok', True, 0)})
        _, queue, _, _ = self.serve(runner)
        self.assertEqual([q.shop_id for q in queue], ['big', 'newbie'])   # the longest-ago failure first
        self.assertEqual(cu.failing_shops(self.store, NIGHT + timedelta(hours=1)), {})

    def test_a_shop_that_cannot_be_read_counts_as_failing_and_our_own_limits_do_not(self):
        self.assertIs(cu.made_progress(dict(status='skipped')), False)
        self.assertIs(cu.made_progress(dict(status='ok', partial=True, read=0)), False)
        self.assertIs(cu.made_progress(dict(status='rate_limited', read=12)), True)
        for status in ('budget', 'stopped', 'out_of_time'):
            self.assertIsNone(cu.made_progress(dict(status=status, read=0)), status)

    def test_a_backlog_larger_than_a_slot_waits_for_the_smaller_shops(self):
        self.directory.append(shop('zay'))
        self.entries.append(entry('zay'))
        self.seed(zay=dict(rows=rows(shop('zay'), 5, 16800),
                           catch_up=dict(started='2026-11-30T00:00:00+00:00', complete=False)))
        runner = FakeRunner({s: ('ok', False, 0) for s in ('big', 'newbie', 'zay')})
        self.serve(runner)
        self.assertEqual(runner.order, ['big', 'newbie', 'zay'])

    def test_a_busy_server_is_waited_for_and_a_refusal_stops_without_blaming_the_shop(self):
        runner = FakeRunner({'big': [sr.ServerBusy('another read job is running'), ('ok', False, 0)],
                             'newbie': sr.ServerRefused('only 300 MB free')})
        code, _, reports, _ = self.serve(runner)
        self.assertEqual((code, self.slept, [r['shop_id'] for r in reports]), (1, [cu.BUSY_WAIT_S], ['big']))
        self.assertEqual(cu.failing_shops(self.store, NIGHT + timedelta(days=1)), {})

    def test_low_memory_is_waited_out_within_the_slot(self):
        # 2 Dec, run 46959442498: 409 MB free after the first job; the queue stopped with five shops waiting.
        low = sr.ServerLowMemory('refused: only 409 MB free; the demo keeps 450 MB')
        runner = FakeRunner({'big': ('ok', False, 0), 'newbie': [low, low, ('ok', False, 0)]})
        code, _, reports, _ = self.serve(runner)
        self.assertEqual((code, [r['shop_id'] for r in reports]), (0, ['big', 'newbie']))
        self.assertEqual(self.slept, [cu.BUSY_WAIT_S] * 2)
        self.assertEqual(sum('409 MB free' in line for line in self.said), 1)   # said once, not every minute

    def test_low_memory_to_the_end_of_the_slot_is_an_error_and_no_shops_fault(self):
        now = [0.0]
        low = sr.ServerLowMemory('refused: only 409 MB free; the demo keeps 450 MB')
        runner = FakeRunner({'big': [low] * 100})
        self.slept = mock.Mock()
        self.slept.append.side_effect = lambda s: now.__setitem__(0, now[0] + s)
        code, _, reports, alerts = self.serve(runner, clock=lambda: now[0])
        self.assertEqual((code, reports, alerts), (1, [], []))
        self.assertTrue(any('::error::' in line and '409 MB free' in line for line in self.said))
        self.assertEqual(cu.failing_shops(self.store, NIGHT + timedelta(days=1)), {})
        [run] = [r for r in self.store.runs() if r['mode'] == 'catch-up']
        self.assertTrue(cs.is_abandoned(run))
        self.assertTrue(40 < len(runner.specs) <= 50, len(runner.specs))

    def test_two_server_failures_in_a_row_stop_the_queue(self):
        self.directory.append(shop('third'))
        self.entries.append(entry('third'))
        runner = FakeRunner({s: sr.ServerError('did not finish') for s in ('big', 'newbie', 'third')})
        code, _, _, _ = self.serve(runner)
        self.assertEqual((code, len(runner.specs)), (1, 2))

    def test_a_lock_that_starts_during_a_read_publishes_nothing(self):
        runner = FakeRunner({'big': ('ok', False, 0)})
        with mock.patch.object(self.store, 'publish', side_effect=cs.EvalLocked('evaluation lock #613')):
            code, _, reports, _ = self.serve(runner)
        self.assertEqual((code, reports, runner.order), (cs.LOCKED_EXIT, [], ['big']))

    def test_by_day_github_leaves_out_the_shops_that_refuse_it(self):
        directory = [shop('a'), shop('s', 'shopify'), shop('b', github_blocked=True)]
        folder = self.tmp / 'none'
        self.assertEqual([q.shop_id for q in cu.plan_queue(directory, folder, where='github')], ['a'])
        self.assertEqual(len(cu.plan_queue(directory, folder)), 3)

    def test_the_github_reader_reads_from_the_published_file_and_publishes_per_shop(self):
        latest = self.tmp / 'latest'
        latest.mkdir()
        (latest / 'big.json').write_text('{"rows": []}', encoding='utf-8')
        booking = mock.MagicMock()
        booking.finish.return_value = dict(ledger_booked=3)
        seen = {}

        def read_queue(web, shops, *, cache_dir, pages, deadline):
            seen.update(shops=[s.shop_id for s in shops], pages=pages, file=(cache_dir / 'big.json').exists())
            return [dict(shop_id='big', status='ok')]
        with mock.patch('app.scout.catalog_refresh.LedgerBooking', return_value=booking) as booked, \
                mock.patch.object(cu, 'read_queue', read_queue):
            code, report, folder = cu.LocalReader(self.directory, latest, None).read(
                'big', run_id='r1', pages=9, seconds=60, out=self.tmp / 'out')
        self.assertEqual((code, report['ledger_booked'], seen), (0, 3, dict(shops=['big'], pages=9, file=True)))
        self.assertTrue(booked.call_args.kwargs['catch_up'])
        booking.close.assert_called_once()


class TrialShops(QueueCase):
    """A trial shop goes live, or to shop-review, from the queue's own read, through the directory's transition."""

    def only_trials(self):
        self.directory, self.entries = [], []

    def test_a_complete_read_takes_the_shop_live_with_its_event_and_no_second_read_or_pull_request(self):
        self.only_trials()
        self.add_trial('spex')
        github = FakeGitHub()
        runner = FakeRunner({'spex': ('ok', False, 0)}, rows={'spex': phones(shop('spex'), 40)})
        code, queue, _, _ = self.serve(runner, github=github)
        self.assertEqual((code, runner.order, self.status('spex')), (0, ['spex'], 'live'))
        event = self.shops.events('spex')[0]
        self.assertEqual((event['from_status'], event['to_status'], event['actor']),
                         ('trial', 'live', 'workflow:Catalogue catch-up#7'))
        self.assertIn('clean first full read', event['reason'])
        run = next(r for r in self.store.runs() if r['mode'] == 'catch-up')
        self.assertIn(run['run_id'], event['evidence_ref'])
        first = self.shops.latest_record('spex')['trial']['first_read']
        self.assertTrue(first['passed'])
        self.assertEqual((first['catalog_run'], first['read_from']), (run['run_id'], 'aws-demo'))
        self.assertEqual(github.opened, [])

    def test_below_the_product_rule_it_goes_to_shop_review_once(self):
        self.only_trials()
        self.add_trial('tiny')
        github = FakeGitHub()
        runner = FakeRunner({'tiny': ('ok', False, 0)}, rows={'tiny': phones(shop('tiny'), 3)})
        self.serve(runner, github=github)
        self.assertEqual((self.status('tiny'), len(github.opened)), ('trial', 1))
        self.records['tiny'] = self.shops.latest_record('tiny')
        self.assertTrue(self.records['tiny']['trial']['review_issue'])
        self.serve(runner, github=github)                     # the next run leaves it to the team
        self.assertEqual((runner.order, len(github.opened)), (['tiny'], 1))

    def test_a_read_the_catch_up_already_published_is_accepted_without_reading_again(self):
        # bms_samsung_lebanon and mtech, 2 Dec: read by the catch-up, and the trial would have read them again.
        self.only_trials()
        self.add_trial('bms', 'shopify')
        run_id = self.seed(bms=dict(rows=phones(shop('bms'), 40), fetched_at='2026-12-01T20:00:00+00:00'),
                           mode='catch-up', trigger='catch-up', now=NIGHT - timedelta(hours=1))
        later = self.seed(bms=dict(rows=phones(shop('bms'), 2)), report={'bms': dict(status='rate_limited')},
                          now=NIGHT - timedelta(minutes=30))   # a later failed read does not hide the complete one
        runner = FakeRunner({})
        code, queue, _, _ = self.serve(runner)
        self.assertEqual((code, queue, runner.specs, self.status('bms')), (0, [], [], 'live'))
        first = self.shops.latest_record('bms')['trial']['first_read']
        self.assertEqual((first['catalog_run'], first['read_from']), (run_id, 'published catalogue run'))
        self.assertEqual(first['checked_at'], '2026-12-01T20:00:00+00:00')
        self.assertNotEqual(run_id, later)

    def test_a_read_older_than_its_evidence_or_a_retry_is_made_again_and_the_reason_is_recorded(self):
        self.only_trials()
        self.add_trial('old', checked='2026-12-01T20:30:00Z')
        self.add_trial('again', trial=dict(retried_by='Ahmad860187', retried_at='2026-12-01T20:30:00Z'))
        for sid in ('old', 'again'):
            self.seed(**{sid: dict(rows=phones(shop(sid), 40))}, mode='catch-up', trigger='catch-up',
                      now=NIGHT - timedelta(hours=5))
        runner = FakeRunner({s: ('ok', False, 0) for s in ('old', 'again')},
                            rows={s: phones(shop(s), 40) for s in ('old', 'again')})
        self.serve(runner)
        self.assertEqual(sorted(runner.order), ['again', 'old'])
        for sid in ('old', 'again'):
            self.assertEqual(self.status(sid), 'live')
            self.assertIn('older than its evidence', self.shops.latest_record(sid)['trial']['reread_reason'])

    def test_an_unfinished_published_read_is_not_accepted(self):
        self.only_trials()
        self.add_trial('part')
        self.seed(part=dict(rows=phones(shop('part'), 40), catch_up=dict(started='2026-12-01T20:00:00+00:00',
                                                                         complete=False)), now=NIGHT)
        runner = FakeRunner({'part': ('ok', True, 0)}, extra={'part': dict(cut=True, catch_up_left=500)})
        self.serve(runner)
        self.assertEqual((runner.order, self.status('part'), self.shops.latest_record('part')), (['part'], 'trial', None))

    def test_a_woocommerce_trial_shop_is_queued_too(self):
        self.only_trials()
        self.add_trial('woo', 'woocommerce')
        runner = FakeRunner({'woo': ('ok', False, 0)}, rows={'woo': phones(shop('woo'), 40)})
        self.serve(runner)
        self.assertEqual(self.status('woo'), 'live')

    def test_three_failed_reads_send_it_to_the_team_and_our_own_limits_are_not_tries(self):
        self.only_trials()
        self.add_trial('bad')
        github = FakeGitHub()
        answers = [('budget', True, 0), ('out_of_time', True, 0), ('rate_limited', False, 0), ('ok', False, 137),
                   ('blocked', False, 0)]
        for n, answer in enumerate(answers):
            extra = dict(read=0)
            runner = FakeRunner({'bad': answer}, extra={'bad': extra})
            self.serve(runner, github=github, now=NIGHT + timedelta(hours=n))
            self.records['bad'] = self.shops.latest_record('bad') or self.records['bad']
        self.assertEqual(self.records['bad']['trial']['tries'], {'first_read': 3})
        self.assertEqual((len(github.opened), self.status('bad')), (1, 'trial'))

    def test_a_shop_under_review_is_left_alone(self):
        self.only_trials()
        self.add_trial('spex')
        github = FakeGitHub([dict(number=9, title='[shop-review] spex.example', body='')])
        runner = FakeRunner({})
        code, queue, _, _ = self.serve(runner, github=github)
        self.assertEqual((queue, runner.specs, self.status('spex')), ([], [], 'trial'))

    def test_without_the_review_issues_shops_are_read_but_not_decided(self):
        self.only_trials()
        self.add_trial('spex')
        github = FakeGitHub()
        github.review_issues = mock.Mock(side_effect=RuntimeError('gh failed'))
        runner = FakeRunner({'spex': ('ok', False, 0)}, rows={'spex': phones(shop('spex'), 40)})
        self.serve(runner, github=github)
        self.assertEqual((runner.order, self.status('spex')), (['spex'], 'trial'))

    def test_a_refused_transition_does_not_stop_the_queue_and_is_made_next_time(self):
        self.only_trials()
        for sid in ('aa', 'bb'):
            self.add_trial(sid)
        runner = FakeRunner({s: ('ok', False, 0) for s in ('aa', 'bb')}, rows={s: phones(shop(s), 40) for s in ('aa', 'bb')})
        real = self.shops.apply

        def apply(sid, **kw):
            if sid == 'aa':
                raise cs.EvalLocked('evaluation lock #613 is active')
            return real(sid, **kw)
        with mock.patch.object(self.shops, 'apply', side_effect=apply):
            self.serve(runner)
        self.assertEqual((runner.order, self.status('aa'), self.status('bb')), (['aa', 'bb'], 'trial', 'live'))
        self.records['aa'] = self.shops.latest_record('aa')     # its passing read is on record
        self.entries = [e for e in self.entries if e['shop_id'] == 'aa']
        self.directory = [s for s in self.directory if s.shop_id == 'aa']
        self.serve(FakeRunner({}))
        self.assertEqual(self.status('aa'), 'live')

    def test_plan_reads_the_queue_and_writes_nothing(self):
        self.add_trial('spex')
        with mock.patch('app.scout.shops.load', return_value=self.directory), \
                mock.patch.object(adm, 'load_registry', return_value=self.entries), \
                mock.patch.object(adm, 'read_record', side_effect=self.records.get), \
                mock.patch.object(cs.CatalogStore, 'from_env', return_value=self.store), \
                mock.patch.object(ss.Writer, 'from_env', side_effect=AssertionError('no writer')), \
                mock.patch('sys.stdout', new=io.StringIO()) as out:
            runs = len(self.store.runs())
            self.assertEqual(cu.main(['plan']), 0)
        self.assertIn('trial spex: on trial, no first full read yet', out.getvalue())
        self.assertIn('spex: no catalogue file yet', out.getvalue())
        self.assertEqual(len(self.store.runs()), runs)


class NotFresh(QueueCase):
    def test_every_live_shop_that_is_not_fresh_is_reported_with_its_reason(self):
        self.directory = [shop('big'), shop('done'), shop('gone'), shop('off', enabled=False), shop('t', trial=True)]
        run_id = self.seed(big=dict(rows=[]), done=dict(rows=[]), now=NIGHT,
                           report={'big': dict(status='skipped', reason='no readable feed or product sitemap'),
                                   'done': dict(status='ok')})
        alert = health.not_fresh_alert(self.store, self.store.run(run_id), self.directory)
        self.assertEqual((alert.shop_id, alert.check, alert.value), (None, 'not_fresh', 2))
        self.assertIn('`big`: no readable feed or product sitemap', alert.detail)
        self.assertIn('`gone`', alert.detail)
        for sid in ('done', 'off', '`t`'):
            self.assertNotIn(f'`{sid}`' if '`' not in sid else sid, alert.detail)
        self.assertIsNone(health.not_fresh_alert(self.store, self.store.run(run_id), [shop('done')]))
        posted = []
        github = mock.Mock()
        github.find_issue.return_value, github.comments.return_value = 318, []
        github.comment.side_effect = lambda issue, body: posted.append(body)
        with mock.patch('sys.stdout', new=io.StringIO()):
            self.assertEqual(health.main(['check', '--run', run_id], store=self.store, github=github,
                                         directory=self.directory), 0)
        self.assertTrue(any('not_fresh' in b and '`gone`' in b for b in posted))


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
    def text(self, name):
        return (ROOT / '.github' / 'workflows' / name).read_text(encoding='utf-8')

    def test_the_queue_is_the_only_reading_job_with_a_backup_schedule_that_skips(self):
        text = self.text('catalog-catchup.yml')
        self.assertIn("cron: '35 20,21,22,23 * * *'", text)
        self.assertIn("cron: '30 6,12,18 * * *'", text)      # daytime runs read on a GitHub runner (Hasan, 1 Dec)
        self.assertIn('--unless-recent', text)
        self.assertIn('environment: demo', text)
        self.assertIn('id-token: write', text)
        self.assertIn('TECHSCOUT_SHOPS_WRITER_URL', text)     # it moves trial shops (#556)
        self.assertNotIn('contents: write', text)

    def test_the_shop_trial_workflow_reads_nothing_by_itself(self):
        text = self.text('shop-trial.yml')
        self.assertNotIn('schedule:', text)
        self.assertNotIn('server_reads trial', text)
        self.assertIn('server_reads admit', text)


if __name__ == '__main__':
    unittest.main()
