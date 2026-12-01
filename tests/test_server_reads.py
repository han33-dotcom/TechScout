"""Server reads on the AWS demo server (#532): night hours, guards, the trial planner, the SSM runner, the
nightly merge and discovery's server collector. Offline: no AWS, no GitHub, no shop, no database."""
import base64
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from unittest import mock

from app.scout import admission as adm
from app.scout import server_reads as sr
from app.scout import shops as shop_dir

UTC = timezone.utc


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def iso(when: datetime) -> str:
    return when.strftime('%Y-%m-%dT%H:%M:%SZ')


GOOD_COUNTS = {'phones': 20, 'laptops': 0, 'tablets': 0, 'monitors': 0, 'audio': 0}
NIGHT = at('2026-12-01T21:00:00')          # 23:00 Beirut, 3h45 before the catalogue window


def first(when, status='ok', counts=GOOD_COUNTS, reason='ok'):
    return dict(status=status, priced_by_category=counts, checked_at=iso(when), reason=reason, rows=40,
                priced=40, catalog_run='run-1')


def spot(when, matched=20, compared=20, errors=0):
    results = [dict(url=f'https://s.example/p{i}', match=i < matched) for i in range(compared)]
    results += [dict(url=f'https://s.example/e{i}', error='RATE_LIMITED', match=False) for i in range(errors)]
    return dict(checked_at=iso(when), results=results, reason='x')


class NightHoursTests(unittest.TestCase):
    def test_lebanon_is_utc_plus_two_in_winter_and_three_in_summer(self):
        self.assertEqual(sr.beirut_offset(at('2026-12-01T12:00:00')), timedelta(hours=2))
        self.assertEqual(sr.beirut_offset(at('2026-07-01T12:00:00')), timedelta(hours=3))
        # 2026: last Sunday of March is 29 March, of October 25 October (00:00 local)
        self.assertEqual(sr.beirut_offset(at('2026-03-28T21:59:00')), timedelta(hours=2))
        self.assertEqual(sr.beirut_offset(at('2026-03-28T22:00:00')), timedelta(hours=3))
        self.assertEqual(sr.beirut_offset(at('2026-10-24T20:59:00')), timedelta(hours=3))
        self.assertEqual(sr.beirut_offset(at('2026-10-24T21:00:00')), timedelta(hours=2))

    def test_night_is_22_to_06_beirut(self):
        self.assertEqual(sr.night_left(at('2026-12-01T19:59:00')), timedelta(0))        # 21:59 Beirut
        self.assertEqual(sr.night_left(at('2026-12-01T20:00:00')), timedelta(hours=8))  # 22:00
        self.assertEqual(sr.night_left(at('2026-12-02T03:30:00')), timedelta(minutes=30))
        self.assertEqual(sr.night_left(at('2026-12-02T04:00:00')), timedelta(0))        # 06:00
        self.assertEqual(sr.night_left(at('2026-07-01T19:30:00')), timedelta(hours=7, minutes=30))  # 22:30 summer

    def test_trial_reads_keep_clear_of_the_catalogue_window(self):
        self.assertEqual(sr.until_catalogue(at('2026-12-01T23:45:00')), timedelta(hours=1))
        self.assertEqual(sr.until_catalogue(at('2026-12-02T01:30:00')), timedelta(0))
        self.assertEqual(sr.trial_window(at('2026-12-02T03:00:00')), timedelta(hours=1))   # night ends 04:00 UTC
        self.assertEqual(sr.trial_window(at('2026-12-02T02:00:00')), timedelta(0))

    def test_guard_reasons(self):
        self.assertIn('switched off', sr.guard(NIGHT, frozen=False, switch='OFF', locked=False))
        self.assertIn('FROZEN', sr.guard(NIGHT, frozen=True, switch='', locked=False))
        self.assertIn('night', sr.guard(at('2026-12-01T10:00:00'), frozen=False, switch=None, locked=False))
        self.assertIn('could not be checked', sr.guard(NIGHT, frozen=False, switch=None, locked=None))
        self.assertIn('evaluation lock', sr.guard(NIGHT, frozen=False, switch='on', locked=True))
        self.assertIsNone(sr.guard(NIGHT, frozen=False, switch='', locked=False))

    def test_guard_command_exits_10_when_not_now(self):
        with mock.patch.object(sr, 'current_guard', return_value='outside Beirut night hours'), \
                mock.patch('sys.stdout', new=io.StringIO()):
            self.assertEqual(sr.main(['guard']), sr.NOT_NOW)


class TrialPlannerTests(unittest.TestCase):
    def step(self, trial, now=NIGHT):
        return sr.shop_step('s', trial, now=now, window=sr.trial_window(now))

    def test_a_new_trial_shop_gets_a_first_read_only_with_enough_window(self):
        self.assertEqual(self.step({}).kind, 'first_read')
        late = at('2026-12-02T00:15:00')        # 30 min before the catalogue window
        self.assertEqual(self.step({}, late).kind, 'wait')

    def test_a_first_read_that_did_not_finish_is_retried_then_sent_to_the_team(self):
        failed = first(NIGHT - timedelta(minutes=20), status='rate_limited', reason='rate limited')
        self.assertEqual(self.step(dict(first_read=failed, tries={'first_read': 1})).kind, 'wait')
        older = dict(failed, checked_at=iso(NIGHT - timedelta(hours=2)))
        self.assertEqual(self.step(dict(first_read=older, tries={'first_read': 2})).kind, 'first_read')
        step = self.step(dict(first_read=older, tries={'first_read': 3}))
        self.assertEqual(step.kind, 'review_issue')
        self.assertIn('3 tries', step.reason)

    def test_a_finished_first_read_below_the_product_rule_goes_to_the_team(self):
        small = first(NIGHT - timedelta(hours=1), counts=dict(GOOD_COUNTS, phones=6))
        self.assertEqual(self.step(dict(first_read=small)).kind, 'review_issue')

    def test_the_spot_check_comes_three_hours_after_the_first_read(self):
        self.assertEqual(self.step(dict(first_read=first(NIGHT - timedelta(hours=2)))).kind, 'wait')
        self.assertEqual(self.step(dict(first_read=first(NIGHT - timedelta(hours=3)))).kind, 'spot_check')

    def test_a_passing_spot_check_opens_the_pr(self):
        f = NIGHT - timedelta(hours=5)
        trial = dict(first_read=first(f), spot_check=spot(f + timedelta(hours=3, minutes=5)))
        self.assertEqual(self.step(trial).kind, 'open_pr')

    def test_a_spot_check_before_the_three_hours_does_not_count(self):
        f = NIGHT - timedelta(hours=5)
        trial = dict(first_read=first(f), spot_check=spot(f + timedelta(hours=1)))
        self.assertEqual(self.step(trial).kind, 'spot_check')

    def test_a_spot_check_that_read_enough_pages_but_mismatched_goes_to_the_team(self):
        f = NIGHT - timedelta(hours=5)
        trial = dict(first_read=first(f), spot_check=spot(f + timedelta(hours=3), matched=15, compared=20))
        step = self.step(trial)
        self.assertEqual(step.kind, 'review_issue')
        self.assertIn('15 of 20', step.reason)

    def test_a_rate_limited_spot_check_is_retried_after_an_hour_then_sent_to_the_team(self):
        f = NIGHT - timedelta(hours=6)
        recent = spot(NIGHT - timedelta(minutes=30), compared=0, errors=20)
        self.assertEqual(self.step(dict(first_read=first(f), spot_check=recent, tries={'spot_check': 1})).kind,
                         'wait')
        older = spot(NIGHT - timedelta(hours=2), compared=3, errors=17)
        self.assertEqual(self.step(dict(first_read=first(f), spot_check=older, tries={'spot_check': 1})).kind,
                         'spot_check')
        self.assertEqual(self.step(dict(first_read=first(f), spot_check=older, tries={'spot_check': 3})).kind,
                         'review_issue')

    def test_one_step_per_run_finishing_shops_first(self):
        entries = [dict(shop_id='a', trial=True), dict(shop_id='b', trial=True), dict(shop_id='c', trial=True),
                   dict(shop_id='d', trial=False), dict(shop_id='e', trial=True, enabled=False)]
        f = NIGHT - timedelta(hours=4)
        trials = {'a': {}, 'b': dict(first_read=first(f)),
                  'c': dict(first_read=first(f - timedelta(hours=1)), spot_check=spot(f + timedelta(hours=3)))}
        step, steps = sr.plan_trial(entries, trials, now=NIGHT, busy={})
        self.assertEqual((step.kind, step.shop_id), ('open_pr', 'c'))
        self.assertEqual({s.shop_id for s in steps}, {'a', 'b', 'c'})
        step, _ = sr.plan_trial(entries, trials, now=NIGHT, busy={'c': 'off-trial PR open'})
        self.assertEqual((step.kind, step.shop_id), ('spot_check', 'b'))
        step, _ = sr.plan_trial(entries, trials, now=NIGHT, busy={}, skip={'c', 'b'})
        self.assertEqual((step.kind, step.shop_id), ('first_read', 'a'))
        step, _ = sr.plan_trial(entries, trials, now=NIGHT, busy={}, only='a')
        self.assertEqual(step.shop_id, 'a')
        step, _ = sr.plan_trial(entries, {}, now=NIGHT, busy={'a': 'x', 'b': 'x', 'c': 'x'})
        self.assertEqual(step.kind, 'wait')

    def test_busy_shops(self):
        entries = [dict(shop_id='lordcell', name='LordCell', origin='https://lordcell.com'),
                   dict(shop_id='phonehub', name='PhoneHub', origin='https://phonehublb.com'),
                   dict(shop_id='spex', name='SPEX', origin='https://spexme.com'),
                   dict(shop_id='mtech', name='Mtech', origin='https://mtechleb.com'),
                   dict(shop_id='gamma', name='Gamma', origin='https://gamma.com.lb')]
        issues = [dict(number=490, title='Shops: LordCell review', body='lordcell.com shares a catalogue')]
        prs = [dict(headRefName='shop-trial/phonehub', state='OPEN', url='u1', headRefOid='1'),
               dict(headRefName='shop-trial/spex', state='CLOSED', url='u2', headRefOid='abc'),
               dict(headRefName='shop-trial/gamma', state='CLOSED', url='u3', headRefOid='old')]
        busy = sr.busy_shops(entries, issues, prs, {'spex': 'abc', 'gamma': 'new'},
                             {'mtech': {'review_issue': 'https://x/issues/9'}})
        self.assertEqual(set(busy), {'lordcell', 'phonehub', 'spex', 'mtech'})
        self.assertIn('#490', busy['lordcell'])

    def test_flip_trial_changes_one_line_only(self):
        text = ('{\n  "provenance_keys": {},\n  "shops": [\n'
                '    {"shop_id": "a", "trial": true},\n    {"shop_id": "ab", "trial": true}\n  ]\n}\n')
        out = sr.flip_trial(text, 'a')
        self.assertIn('{"shop_id": "a", "trial": false}', out)
        self.assertIn('{"shop_id": "ab", "trial": true}', out)
        with self.assertRaises(ValueError):
            sr.flip_trial(out, 'a')

    def test_pr_and_issue_texts_name_the_shop_and_the_evidence(self):
        f = NIGHT - timedelta(hours=5)
        trial = dict(first_read=first(f), spot_check=spot(f + timedelta(hours=3)))
        entry = dict(shop_id='spex', name='SPEX', origin='https://spexme.com')
        title, body = sr.pr_text('spex', entry, trial, 'run')
        self.assertIn('spex', title)
        self.assertIn('20 of 20 matched', body)
        self.assertIn('#310', body)
        title, body = sr.issue_text('spex', entry, trial, 'spot-check: 2 of 20', 'run')
        self.assertTrue(title.startswith('[shop-review] spexme.com'))


class FakeGitHub:
    def __init__(self, branches=None, branch_trials=None):
        self._branches, self._trials = branches or {}, branch_trials or {}
        self.commits, self.prs_opened, self.issues = [], [], []

    def branches(self):
        return dict(self._branches)

    def branch_trial(self, sid):
        return self._trials.get(sid, {})

    def review_issues(self):
        return []

    def prs(self):
        return []

    def commit(self, sid, files, message, *, from_main, exists):
        self.commits.append(dict(sid=sid, files=files, message=message, from_main=from_main, exists=exists))

    def open_pr(self, sid, title, body):
        self.prs_opened.append((sid, title))
        return 'https://github.com/x/pull/1'

    def open_issue(self, title, body):
        self.issues.append(title)
        return 'https://github.com/x/issues/2'


class FakeStore:
    def __init__(self):
        self.calls = []

    def begin(self, **kw):
        self.calls.append(('begin', kw))
        return 'run-9'

    def publish(self, folder, **kw):
        self.calls.append(('publish', sorted(p.name for p in Path(folder).glob('*.json'))))
        return dict(published=1)

    def abandon(self, run_id, reason):
        self.calls.append(('abandon', run_id))


class RunTrialTests(unittest.TestCase):
    """The trial command end to end with a fake server, store and GitHub."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.registry = [dict(shop_id='spex', name='SPEX', origin='https://spexme.com', platform='shopify',
                              trial=True)]
        self.record = dict(shop_id='spex', origin='https://spexme.com', name='SPEX')
        patches = [mock.patch.object(adm, 'load_registry', return_value=self.registry),
                   mock.patch.object(adm, 'read_record', side_effect=lambda sid: json.loads(json.dumps(self.record))),
                   mock.patch.object(sr, '_registry_text', return_value=json.dumps(
                       {'shops': self.registry}, indent=None).replace('}, {', '},\n{'))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def runner(self, files: dict, code=0):
        runner = mock.Mock()

        def run_job(spec, *, seconds, out_dir):
            self.spec, self.seconds = spec, seconds
            for rel, text in files.items():
                path = out_dir / 'out' / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding='utf-8')
            return code
        runner.run_job.side_effect = run_job
        return runner

    def test_first_read_is_published_recorded_and_saved_on_the_branch(self):
        rows = [dict(url=f'https://spexme.com/products/p{i}', title=f'Samsung Galaxy S24 {i}GB', price='500',
                     available=True) for i in range(20)]
        runner = self.runner({'report.jsonl': json.dumps(dict(shop_id='spex', status='ok', rows=20)) + '\n',
                              'catalog/spex.json': json.dumps(dict(shop_id='spex', rows=rows))})
        github, store = FakeGitHub(), FakeStore()
        with mock.patch('sys.stdout', new=io.StringIO()):
            code = sr.run_trial(live=True, only=None, skip=set(), github=github, runner=runner, now=NIGHT,
                                work=self.tmp, store_factory=lambda: store)
        self.assertEqual(code, 0)
        self.assertEqual(self.spec['job'], 'first-read')
        self.assertEqual(self.spec['run_id'], 'run-9')
        self.assertEqual(store.calls[0], ('begin', dict(mode='catch-up', trigger='manual')))
        self.assertEqual(store.calls[1], ('publish', ['spex.json']))
        saved = json.loads(github.commits[0]['files']['config/shop-admission/spex.json'])
        self.assertTrue(saved['trial']['first_read']['passed'], saved['trial']['first_read']['reason'])
        self.assertEqual(saved['trial']['first_read']['catalog_run'], 'run-9')
        self.assertEqual(saved['trial']['tries'], {'first_read': 1})
        self.assertFalse(github.commits[0]['from_main'])

    def test_a_server_job_without_output_abandons_the_run_and_fails(self):
        store = FakeStore()
        with mock.patch('sys.stdout', new=io.StringIO()), mock.patch('sys.stderr', new=io.StringIO()):
            code = sr.run_trial(live=True, only=None, skip=set(), github=FakeGitHub(), runner=self.runner({}, 1),
                                now=NIGHT, work=self.tmp, store_factory=lambda: store)
        self.assertEqual(code, 1)
        self.assertEqual(store.calls[-1], ('abandon', 'run-9'))

    def test_the_spot_check_verdict_is_re_derived_not_trusted(self):
        f = NIGHT - timedelta(hours=4)
        github = FakeGitHub({'spex': 'abc'}, {'spex': dict(first_read=first(f))})
        claimed = dict(spot(NIGHT, matched=10, compared=20), passed=True)
        with mock.patch('sys.stdout', new=io.StringIO()):
            sr.run_trial(live=True, only=None, skip=set(), github=github,
                         runner=self.runner({'spot.json': json.dumps(claimed)}), now=NIGHT, work=self.tmp)
        saved = json.loads(github.commits[0]['files']['config/shop-admission/spex.json'])
        self.assertFalse(saved['trial']['spot_check']['passed'])
        self.assertTrue(github.commits[0]['exists'])

    def test_a_passing_trial_opens_the_off_trial_pr_from_fresh_main(self):
        f = NIGHT - timedelta(hours=5)
        github = FakeGitHub({'spex': 'abc'}, {'spex': dict(first_read=first(f), spot_check=spot(f + timedelta(hours=3)))})
        with mock.patch('sys.stdout', new=io.StringIO()):
            sr.run_trial(live=True, only=None, skip=set(), github=github, runner=None, now=NIGHT, work=self.tmp)
        commit = github.commits[0]
        self.assertTrue(commit['from_main'])
        self.assertFalse(json.loads(commit['files']['config/scout-shops.json'])['shops'][0]['trial'])
        self.assertEqual(github.prs_opened[0][0], 'spex')

    def test_a_failed_trial_opens_a_shop_review_issue_and_marks_the_branch(self):
        f = NIGHT - timedelta(hours=5)
        trial = dict(first_read=first(f), spot_check=spot(f + timedelta(hours=3), matched=10, compared=20))
        github = FakeGitHub({'spex': 'abc'}, {'spex': trial})
        with mock.patch('sys.stdout', new=io.StringIO()):
            sr.run_trial(live=True, only=None, skip=set(), github=github, runner=None, now=NIGHT, work=self.tmp)
        self.assertTrue(github.issues[0].startswith('[shop-review] spexme.com'))
        saved = json.loads(github.commits[0]['files']['config/shop-admission/spex.json'])
        self.assertEqual(saved['trial']['review_issue'], 'https://github.com/x/issues/2')

    def test_plan_mode_reads_nothing_and_writes_nothing(self):
        github = FakeGitHub()
        with mock.patch('sys.stdout', new=io.StringIO()) as out:
            sr.run_trial(live=False, only=None, skip=set(), github=github, runner=None, now=NIGHT, work=self.tmp)
        self.assertIn('step: first_read spex', out.getvalue())
        self.assertEqual(github.commits, [])


class NightlyMergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.catalog = self.tmp / 'catalog'
        self.catalog.mkdir()
        (self.catalog / 'tech_zone.json').write_text(json.dumps(dict(shop_id='tech_zone', rows=[], old=True)))
        self.report = self.tmp / 'report.jsonl'
        self.report.write_text(json.dumps(dict(shop_id='a', status='ok')) + '\n' +
                               json.dumps(dict(shop_id='tech_zone', status='skipped')) + '\n')
        self.out = self.tmp / 'server'
        (self.out / 'out' / 'catalog').mkdir(parents=True)

    def server_file(self, sid, body):
        (self.out / 'out' / 'catalog' / f'{sid}.json').write_text(body, encoding='utf-8')

    def test_the_server_rows_replace_the_skipped_shop(self):
        self.server_file('tech_zone', json.dumps(dict(shop_id='tech_zone', origin='https://techzone.com.lb',
                                                      fetched_at='2026-12-02T01:30:00+00:00',
                                                      rows=[dict(title='x', price='5')])))
        self.server_file('other', json.dumps(dict(shop_id='other', rows=[])))
        (self.out / 'out' / 'report.jsonl').write_text(
            json.dumps(dict(shop_id='tech_zone', status='ok', rows=1)) + '\n' +
            json.dumps(dict(shop_id='other', status='ok')) + '\n')
        merged = sr.merge_nightly(self.out, self.catalog, self.report, {'tech_zone'})
        self.assertEqual(merged, ['tech_zone'])
        self.assertEqual(json.loads((self.catalog / 'tech_zone.json').read_text())['rows'][0]['price'], '5')
        self.assertFalse((self.catalog / 'other.json').exists())
        lines = [json.loads(l) for l in self.report.read_text().splitlines()]
        self.assertEqual([(l['shop_id'], l['status']) for l in lines], [('a', 'ok'), ('tech_zone', 'ok')])
        self.assertEqual(lines[1]['read_from'], 'aws-demo')

    def test_a_bad_server_file_changes_nothing(self):
        self.server_file('tech_zone', 'not json')
        (self.out / 'out' / 'report.jsonl').write_text(json.dumps(dict(shop_id='tech_zone', status='ok')) + '\n')
        before = (self.report.read_text(), (self.catalog / 'tech_zone.json').read_text())
        with self.assertRaises(Exception):
            sr.merge_nightly(self.out, self.catalog, self.report, {'tech_zone'})
        self.assertEqual(before, (self.report.read_text(), (self.catalog / 'tech_zone.json').read_text()))

    def test_no_server_output_merges_nothing(self):
        before = self.report.read_text()
        self.assertEqual(sr.merge_nightly(self.out, self.catalog, self.report, {'tech_zone'}), [])
        self.assertEqual(before, self.report.read_text())

    def test_blocked_shops_are_the_enabled_github_blocked_ones(self):
        entries = [dict(shop_id='a', github_blocked=True), dict(shop_id='b', github_blocked=True, enabled=False),
                   dict(shop_id='c')]
        self.assertEqual([e['shop_id'] for e in sr.blocked_shops(entries)], ['a'])



class FakeAws:
    """Stands in for the AWS CLI: SSM send-command and get-command-invocation against a scripted server."""

    def __init__(self, answers):
        self.answers, self.calls, self.envs = list(answers), [], []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        self.envs.append(kw.get('env') or {})
        sub = cmd[1:3]
        if sub == ['ec2', 'describe-instances']:
            return subprocess.CompletedProcess(cmd, 0, 'i-123\n', '')
        if sub == ['ssm', 'send-command']:
            params = json.loads(Path(cmd[cmd.index('--parameters') + 1][len('file://'):]).read_text())
            self.last_command = params['commands'][-1]
            return subprocess.CompletedProcess(cmd, 0, 'cmd-1\n', '')
        if sub == ['ssm', 'get-command-invocation']:
            status, text = self.answers.pop(0)
            return subprocess.CompletedProcess(cmd, 0, json.dumps(dict(Status=status, StandardOutputContent=text,
                                                                       ResponseCode=0)), '')
        raise AssertionError(cmd)


def archive(files: dict) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as tar:
        for name, text in files.items():
            data = text.encode('utf-8')
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class ServerRunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.clock = [0.0]

    def runner(self, aws, environ=None, opener=None):
        def sleep(s):
            self.clock[0] += s
        return sr.ServerRunner(run=aws, sleep=sleep, clock=lambda: self.clock[0], environ=environ or {},
                               poll_s=30, opener=opener or mock.Mock())

    def test_a_job_runs_and_its_output_comes_back_in_pieces(self):
        data = archive({'out/spot.json': json.dumps(dict(ok=1)), 'job.log': 'read 20 pages\n'})
        pieces = [data[i:i + 100] for i in range(0, len(data), 100)]
        answers = [('Success', 'started x'), ('Success', 'running'), ('Success', f'done 0 {len(data)}')]
        answers += [('Success', base64.b64encode(p).decode()) for p in pieces] + [('Success', 'cleaned')]
        aws = FakeAws(answers)
        with mock.patch('sys.stderr', new=io.StringIO()):
            code = self.runner(aws).run_job(dict(job='spot-check'), seconds=600, out_dir=self.tmp / 'o')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads((self.tmp / 'o' / 'out' / 'spot.json').read_text()), dict(ok=1))
        self.assertIn('/opt/techscout-read.sh clean', aws.last_command)

    def test_the_server_down_is_an_error(self):
        def aws(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 0, 'None\n', '')
        with self.assertRaises(sr.ServerError) as ctx:
            self.runner(aws).start(dict(job='x'), seconds=60)
        self.assertIn('not running', str(ctx.exception))

    def test_a_refused_start_is_an_error(self):
        aws = FakeAws([('Failed', 'refused: outside Beirut night hours')])
        with self.assertRaises(sr.ServerError) as ctx:
            self.runner(aws).start(dict(job='x'), seconds=60)
        self.assertIn('night', str(ctx.exception))

    def test_a_job_past_its_deadline_is_stopped(self):
        aws = FakeAws([('Success', 'running')] * 3 + [('Success', 'stopped')])
        with self.assertRaises(sr.ServerError) as ctx:
            self.runner(aws).wait('job-1', out_dir=self.tmp, wait_s=40)
        self.assertIn('stopped', str(ctx.exception))
        self.assertIn('/opt/techscout-read.sh stop job-1', aws.last_command)

    def test_an_archive_cannot_write_outside_its_folder(self):
        data = archive({'../evil.txt': 'x'})
        aws = FakeAws([('Success', base64.b64encode(data).decode()), ('Success', '')])
        with self.assertRaises(Exception):
            self.runner(aws).fetch('job-1', len(data), self.tmp / 'o')
        self.assertFalse((self.tmp / 'evil.txt').exists())

    def test_github_oidc_token_is_refreshed_and_given_to_the_aws_cli(self):
        answer = mock.MagicMock()
        answer.__enter__.return_value.read.return_value = json.dumps(dict(value='jwt-1')).encode()
        opener = mock.Mock(return_value=answer)
        aws = FakeAws([])
        environ = dict(ACTIONS_ID_TOKEN_REQUEST_URL='https://token.example/?x=1', ACTIONS_ID_TOKEN_REQUEST_TOKEN='b',
                       AWS_ACCESS_KEY_ID='stale', GITHUB_RUN_ID='77')
        runner = self.runner(aws, environ, opener)
        runner.instance()
        env = aws.envs[0]
        self.assertEqual(env['AWS_ROLE_ARN'], sr.DEFAULT_ROLE)
        self.assertNotIn('AWS_ACCESS_KEY_ID', env)
        self.assertEqual(Path(env['AWS_WEB_IDENTITY_TOKEN_FILE']).read_text(), 'jwt-1')
        self.assertIn('audience=sts.amazonaws.com', opener.call_args[0][0].full_url)
        self.clock[0] += 300
        runner._instance = None
        runner.instance()
        self.assertEqual(opener.call_count, 2)
        Path(env['AWS_WEB_IDENTITY_TOKEN_FILE']).unlink()

    def test_the_server_script_parses(self):
        bash = shutil.which('bash')
        if not bash:
            self.skipTest('no bash')
        done = subprocess.run([bash, '-n', str(sr.SCRIPT)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)



FAKE_DOCKER = r'''#!/bin/bash
# A stand-in for docker with one container, kept as files in $FAKE_DOCKER/c.
c="$FAKE_DOCKER/c"
echo "$*" >> "$FAKE_DOCKER/calls"
case "$1" in
run)
  shift; label=
  while [ $# -gt 0 ]; do case "$1" in --label) label="${2#techscout.read=}"; shift 2 ;; *) shift ;; esac; done
  mkdir -p "$c"; echo running > "$c/status"; echo "$label" > "$c/label"; echo 0 > "$c/code" ;;
inspect)
  if [ "$2" = demo ]; then echo techscout-demo:1; exit 0; fi
  [ -d "$c" ] || { echo "No such object" >&2; exit 1; }
  case "$3" in
    *ExitCode*) cat "$c/code" ;;
    *Status*) cat "$c/status" ;;
    *techscout.read*) cat "$c/label" ;;
    *) echo '[{}]' ;;
  esac ;;
stop) [ -d "$c" ] && echo exited > "$c/status" && echo 130 > "$c/code" ;;
rm) [ -d "$c" ] || { echo "No such container" >&2; exit 1; }; rm -rf "$c" ;;
logs) echo "job log line"; echo "postgres://user:password@db" ;;
*) echo "fake docker: $*" >&2; exit 9 ;;
esac
'''

FAKE_DATE = r'''#!/bin/bash
# 23:00 Beirut, seven hours before the 06:00 stop.
case "$*" in
  *-d*) echo 25200 ;;
  *%-H*) echo 23 ;;
  *) echo 0 ;;
esac
'''


def git_bash():
    """bash that runs Unix paths; on Windows, Git's, not WSL's launcher in System32."""
    bash = shutil.which('bash')
    if bash and os.name == 'nt' and 'system32' in bash.lower():
        git = shutil.which('git')
        bash = None
        if git:
            for candidate in (Path(git).parents[1] / 'bin' / 'bash.exe', Path(git).parents[1] / 'usr' / 'bin' / 'bash.exe'):
                if candidate.exists():
                    bash = str(candidate)
                    break
    return bash


class ServerScriptTests(unittest.TestCase):
    """server-read.sh itself, run with bash against a fake docker (#532): a job that was stopped, timed out
    or cancelled on GitHub must not refuse every later start."""

    def setUp(self):
        self.bash = git_bash()
        if not self.bash:
            self.skipTest('no bash')
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        root = self.tmp.as_posix()
        if os.name == 'nt':
            root = subprocess.run([self.bash, '-c', 'cygpath -u "$1"', '_', str(self.tmp)], capture_output=True,
                                  text=True).stdout.strip() or root
        self.root = root
        (self.tmp / 'state').mkdir()
        (self.tmp / 'state' / 'demo.env').write_text('TECHSCOUT_CATALOG_URL=postgres://x\nOPENAI_API_KEY=k\n')
        (self.tmp / 'meminfo').write_text('MemAvailable:     700000 kB\n')
        (self.tmp / 'Beirut').write_text('')
        bin_dir = self.tmp / 'bin'
        bin_dir.mkdir()
        for name, text in (('docker', FAKE_DOCKER), ('date', FAKE_DATE), ('chown', '#!/bin/bash\nexit 0\n')):
            (bin_dir / name).write_text(text, newline='\n')
            (bin_dir / name).chmod(0o755)
        script = sr.SCRIPT.read_text(encoding='utf-8').replace('\r\n', '\n')
        for old, new in (('STATE=/opt/techscout\n', f'STATE={root}/state\n'),
                         ('READS=/srv/techscout-reads\n', f'READS={root}/reads\n'),
                         ('/proc/meminfo', f'{root}/meminfo'),
                         ('/usr/share/zoneinfo/Asia/Beirut', f'{root}/Beirut')):
            self.assertIn(old, script)
            script = script.replace(old, new)
        (self.tmp / 'server-read.sh').write_text(script, newline='\n')
        self.docker = self.tmp / 'docker'
        self.docker.mkdir()

    def run_script(self, *args, spec_of=0):
        # spec_of: a job spec of that many characters, made inside bash (too long for a Windows command line).
        spec = f' "$(head -c {spec_of} /dev/zero | tr \'\\0\' A)"' if spec_of else ''
        command = f'export PATH="{self.root}/bin:$PATH" FAKE_DOCKER="{self.root}/docker"; ' \
                  f'bash "{self.root}/server-read.sh" "$@"{spec}'
        done = subprocess.run([self.bash, '-c', command, '_', *args], capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def start(self, job_id):
        return self.run_script('start', job_id, '3600', 'e30=')

    def container_state(self):
        status = self.docker / 'c' / 'status'
        return status.read_text().strip() if status.exists() else None

    def test_a_spec_up_to_the_ssm_limit_starts_and_a_bad_one_is_refused(self):
        code, out = self.run_script('start', 'job-a', '3600', spec_of=sr.SPEC_MAX)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.run_script('stop')[1].strip(), 'stopped')
        code, out = self.run_script('start', 'job-b', '3600', spec_of=60_001)
        self.assertEqual(code, 2, out)
        self.assertIn('bad job spec', out)
        self.assertEqual(self.run_script('start', 'job-b', '3600', 'e30=;x')[0], 2)

    def test_a_running_job_refuses_the_next_start(self):
        self.assertEqual(self.start('job-a')[0], 0)
        code, out = self.start('job-b')
        self.assertEqual(code, 4, out)
        self.assertIn('another read job is running', out)
        self.assertEqual((self.docker / 'c' / 'label').read_text().strip(), 'job-a')

    def test_a_stopped_job_does_not_block_the_next_start(self):
        self.assertEqual(self.start('job-a')[0], 0)
        code, out = self.run_script('stop', 'job-a')
        self.assertEqual((code, out.strip()), (0, 'stopped'))
        self.assertIsNone(self.container_state())        # stopped and removed, not left behind
        code, out = self.start('job-b')
        self.assertEqual(code, 0, out)
        self.assertIn('started job-b', out)

    def test_stop_with_another_jobs_id_leaves_that_job_running(self):
        self.assertEqual(self.start('job-b')[0], 0)
        code, out = self.run_script('stop', 'job-a')
        self.assertEqual((code, out.strip()), (0, 'no job running'))
        self.assertEqual(self.container_state(), 'running')

    def test_an_abandoned_job_does_not_block_the_next_start_and_keeps_its_result(self):
        # The GitHub run was cancelled: the job's container exited on its own and nobody asked its status.
        self.assertEqual(self.start('job-a')[0], 0)
        (self.docker / 'c' / 'status').write_text('exited\n')
        (self.docker / 'c' / 'code').write_text('3\n')
        code, out = self.start('job-b')
        self.assertEqual(code, 0, out)
        self.assertIn('removed the exited container of job job-a', out)
        self.assertEqual((self.docker / 'c' / 'label').read_text().strip(), 'job-b')
        code, out = self.run_script('status', 'job-a')
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith('done 3 '), out)
        log = (self.tmp / 'reads' / 'job-a' / 'var' / 'job.log').read_text()
        self.assertIn('job log line', log)
        self.assertNotIn('password', log)

    def test_a_leftover_container_without_a_job_folder_is_removed(self):
        (self.docker / 'c').mkdir()
        (self.docker / 'c' / 'status').write_text('exited\n')
        (self.docker / 'c' / 'label').write_text('old-job\n')
        (self.docker / 'c' / 'code').write_text('0\n')
        code, out = self.start('job-b')
        self.assertEqual(code, 0, out)
        self.assertIn('started job-b', out)
        self.assertEqual(self.container_state(), 'running')


class ServerCollectorTests(unittest.TestCase):
    def test_after_a_server_failure_the_rest_wait_for_the_next_round(self):
        from app.scout import discovery
        runner = mock.Mock()
        runner.run_job.side_effect = sr.ServerError('the demo server is not running')
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        collector = sr.ServerCollector(runner, 'discovery-x', work=tmp)
        with mock.patch('sys.stdout', new=io.StringIO()):
            first_rec = collector.collect('a_lb', 'https://a.lb', name='A', provenance='p')
            second = collector.collect('b_lb', 'https://b.lb', name='B', provenance='p')
        self.assertEqual(runner.run_job.call_count, 1)
        for record in (first_rec, second):
            decision = adm.decide(record, registry=[], blocked=[], eval_text='')
            self.assertEqual(discovery.outcome_of(record, decision), 'retry')

    def test_the_collect_job_spec_carries_only_the_candidate(self):
        runner = mock.Mock()
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)

        def run_job(spec, *, seconds, out_dir):
            (out_dir / 'out').mkdir(parents=True)
            (out_dir / 'out' / 'record.json').write_text(json.dumps(dict(shop_id='a_lb', from_server=True)))
            self.spec = spec
            return 0
        runner.run_job.side_effect = run_job
        record = sr.ServerCollector(runner, 'discovery-x', work=tmp).collect(
            'a_lb', 'https://a.lb', name='A' * 500, provenance='p', provenance_key='discovery-2026-12-07')
        self.assertTrue(record['from_server'])
        self.assertEqual(self.spec['job'], 'collect')
        self.assertEqual(len(self.spec['candidate']['name']), 120)


class JobTests(unittest.TestCase):
    def test_the_job_refuses_during_an_evaluation_lock(self):
        spec = base64.b64encode(json.dumps(dict(job='nightly')).encode()).decode()
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with mock.patch('app.scout.catalog.active_eval_lock', return_value=dict(issue=289)), \
                mock.patch('sys.stderr', new=io.StringIO()):
            self.assertEqual(sr.job_main(spec, out=tmp), 3)

    def test_a_job_shop_entry_is_validated(self):
        with self.assertRaises(ValueError):
            sr.shop_from_entry(dict(shop_id='x', name='X', origin='http://x.example', platform='shopify'))
        shop = sr.shop_from_entry(dict(shop_id='x', name='X', origin='https://x.example', platform='shopify',
                                       trial=True, extra='ignored'))
        self.assertEqual(shop.host, 'x.example')



SHOPS = [dict(shop_id='shopy', name='Shopy', origin='https://shopy.example', platform='shopify'),
         dict(shop_id='woo', name='Woo', origin='https://woo.example', platform='woocommerce'),
         dict(shop_id='off', name='Off', origin='https://off.example', platform='shopify', enabled=False),
         dict(shop_id='gone', name='Gone', origin='https://gone.example', platform='blocked')]


class CatalogueJobTests(unittest.TestCase):
    """The generic catalogue job other workflows use (the #538 catch-up): registry shops only."""

    def test_the_spec_takes_enabled_registry_shops_only(self):
        spec = sr.catalogue_spec(SHOPS, ['shopy', 'woo'], run_id='catchup-1', mode='catch-up')
        self.assertEqual((spec['job'], spec['mode'], spec['shopify_listing']), ('catalogue', 'catch-up', True))
        self.assertEqual([e['shop_id'] for e in spec['shops']], ['shopy', 'woo'])
        for ids, kw in ((['off'], {}), (['gone'], {}), (['nope'], {}), ([], {}), (['woo', 'woo'], {}),
                        (['woo'], dict(mode='weekly')), (['woo'], dict(run_id='bad id')),
                        (['woo'], dict(max_pages=0))):
            with self.subTest(ids=ids, kw=kw), self.assertRaises(ValueError):
                sr.catalogue_spec(SHOPS, ids, **{**dict(run_id='r1'), **kw})
        self.assertFalse(sr.catalogue_spec(SHOPS, ['woo'], run_id='r', shopify_listing=False)['shopify_listing'])

    def run_job(self, spec):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        calls = {}

        def refresh_all(web, shops, **kw):
            calls.update(kw, shops=[s.shop_id for s in shops])
            report = dict(shop_id=shops[0].shop_id, status='ok', rows=1, priced=1)
            kw['emit'](report)
            return [report]
        booking = mock.MagicMock()
        booking.finish.return_value = {}
        store = mock.MagicMock()
        store._newest.return_value = {}
        encoded = base64.b64encode(json.dumps(spec).encode()).decode()
        with mock.patch('app.scout.catalog.active_eval_lock', return_value=None), \
                mock.patch('app.scout.catalog.open_ledger'), \
                mock.patch('app.scout.catalog_refresh.LedgerBooking', return_value=booking) as lb, \
                mock.patch('app.scout.catalog_refresh.refresh_all', side_effect=refresh_all), \
                mock.patch('app.scout.catalog_store.CatalogStore.from_env', return_value=store), \
                mock.patch('sys.stderr', new=io.StringIO()):
            self.assertEqual(sr.job_main(encoded, out=tmp), 0)
        self.assertTrue((tmp / 'report.jsonl').is_file())
        return calls, lb.call_args.kwargs

    def test_a_catalogue_job_reads_with_its_mode_and_the_shopify_listing(self):
        calls, booked = self.run_job(sr.catalogue_spec(SHOPS, ['shopy'], run_id='c1', mode='catch-up',
                                                       max_pages=50))
        self.assertEqual((calls['mode'], calls['max_pages'], calls['shopify_listing'], calls['shops']),
                         ('catch-up', 50, True, ['shopy']))
        self.assertTrue(booked['catch_up'])            # booked in catalogue:catch-up

    def test_nightly_and_first_read_jobs_keep_their_modes(self):
        calls, booked = self.run_job(dict(job='nightly', shops=SHOPS[:2], run_id='n1'))
        self.assertEqual((calls['mode'], calls['max_pages'], calls['shopify_listing']), ('daily', None, True))
        self.assertFalse(booked['catch_up'])
        calls, booked = self.run_job(dict(job='first-read', shop=SHOPS[0], run_id='f1'))
        self.assertEqual(calls['mode'], 'catch-up')
        calls, _ = self.run_job(sr.catalogue_spec(SHOPS, ['shopy'], run_id='c2', shopify_listing=False))
        self.assertFalse(calls['shopify_listing'])

    def test_catalogue_start_refuses_unknown_shops_and_waits_for_night(self):
        with mock.patch.object(adm, 'load_registry', return_value=SHOPS), \
                mock.patch('sys.stderr', new=io.StringIO()) as err:
            self.assertEqual(sr.main(['catalogue-start', '--run', 'r1', '--shops', 'nope']), 2)
            self.assertIn('not enabled registry shops', err.getvalue())
            self.assertEqual(sr.main(['catalogue-start', '--run', 'r1', '--shops', 'woo', '--hours', '9']), 2)
            with mock.patch.object(sr, 'current_guard', return_value='outside Beirut night hours'), \
                    mock.patch.object(sr, 'ServerRunner') as runner:
                self.assertEqual(sr.main(['catalogue-start', '--run', 'r1', '--shops', 'woo']), sr.NOT_NOW)
                runner.assert_not_called()
            with mock.patch.object(sr, 'current_guard', return_value=None), \
                    mock.patch.object(sr, 'night_left', return_value=timedelta(hours=1)), \
                    mock.patch.object(sr, 'ServerRunner') as runner, mock.patch('sys.stdout', new=io.StringIO()):
                runner.return_value.start.return_value = 'job-1'
                self.assertEqual(sr.main(['catalogue-start', '--run', 'r1', '--shops', 'shopy,woo',
                                          '--mode', 'catch-up', '--product-reads']), 0)
                spec, = runner.return_value.start.call_args.args
                self.assertEqual((spec['mode'], spec['shopify_listing']), ('catch-up', False))
                self.assertEqual(runner.return_value.start.call_args.kwargs['seconds'], 3600)


class ShopifyProbeTests(unittest.TestCase):
    SHOP = shop_dir.Shop('shopy', 'Shopy', 'https://shopy.example', platform='shopify', provenance='test')

    def probe(self, answer):
        import httpx2
        from app.scout import web as web_mod
        from app.scout.web import SafeWeb
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)
        seen = []

        def handle(request):
            if request.url.path == '/robots.txt':
                return httpx2.Response(200, text='User-agent: *\nDisallow: /cart\n')
            seen.append(request.url.path)
            return answer(request)

        def factory():
            return SafeWeb(transport=httpx2.MockTransport(handle), resolver=lambda h, p: ['93.184.216.34'],
                           min_interval_s=0, clock=lambda: 1000.0, sleep=lambda s: None)
        records = sr.probe_shopify([self.SHOP], booker=None, web_factory=factory, threads=False)
        return records, seen

    def test_a_served_listing_is_not_throttled(self):
        import httpx2
        records, seen = self.probe(lambda r: httpx2.Response(200, json=dict(products=[dict(handle='a')])))
        self.assertEqual(len([r for r in records if r['kind'] == 'outcome']), 5)
        self.assertEqual(seen, ['/products.json'] * 5)
        self.assertIn('not throttled', sr.probe_summary(records))

    def test_a_429_is_reported_with_its_retry_after(self):
        import httpx2
        records, _ = self.probe(lambda r: httpx2.Response(429, headers={'Retry-After': '60'}, text='slow down'))
        text = sr.probe_summary(records)
        self.assertIn('throttled or refused: 5 of 5', text)
        self.assertIn('RATE_LIMITED (Retry-After 60 s)', text)

    def test_the_command_takes_one_to_four_enabled_shopify_shops(self):
        with mock.patch.object(adm, 'load_registry', return_value=SHOPS), \
                mock.patch('sys.stderr', new=io.StringIO()), mock.patch.object(sr, 'ServerRunner') as runner:
            for args in ([], ['woo'], ['off'], ['shopy', 'shopy']):
                with self.subTest(args=args):
                    self.assertEqual(sr.main(['shopify-probe', *args]), 2)
            runner.assert_not_called()


if __name__ == '__main__':
    unittest.main()
