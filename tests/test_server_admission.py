"""GitHub-blocked shops in the admission contract (#532): CI's live re-read runs on the demo server, and the
admission evidence is collected there. Offline: no AWS, no GitHub, no shop."""
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import random
import shutil
import tempfile
import unittest
from unittest import mock

from app.scout import admission as adm
from app.scout import server_reads as sr

NIGHT = datetime(2026, 12, 1, 21, 0, tzinfo=timezone.utc)
DAY = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)


def record(sid='ez', items=12):
    return dict(shop_id=sid, name='EZ', origin='https://ez.example', provenance='directory-seed',
                evidence=dict(lebanese=[dict(url='https://ez.example/contact', where='text', quote='+961 1 234567',
                                             extra='x')],
                              currency=[], delivery=[dict(url='https://ez.example/', where='url', quote='ez')]),
                products=dict(items=[dict(url=f'https://ez.example/p{i}', title=f'Laptop {i}', price='9')
                                     for i in range(items)]))


class CiCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / 'ez.json').write_text(json.dumps(record()), encoding='utf-8')
        passed = dict(passed=True, failed=[], unclear=[], checks={})
        p = mock.patch.object(adm, 'decide', return_value=passed)
        p.start()
        self.addCleanup(p.stop)
        self.before = [dict(shop_id='ez', origin='https://ez.example', enabled=False, github_blocked=True,
                            nightly_refresh=False, provenance='directory-seed')]
        self.after = [dict(self.before[0], trial=True)]
        del self.after[0]['enabled']

    def check(self, **kw):
        return adm.ci_check(self.before, self.after, folder=self.tmp, blocked=[], eval_text='', **kw)

    def test_a_re_enabled_github_blocked_shop_is_re_read_on_the_server_not_from_github(self):
        web = mock.Mock()
        seen = []
        problems = self.check(web=web, server_reverify=lambda rec: seen.append(rec['shop_id']) or ['quote gone'])
        self.assertEqual(seen, ['ez'])
        self.assertEqual(problems, ['ez: quote gone'])
        web.get.assert_not_called()

    def test_without_the_server_route_the_check_fails(self):
        problems = self.check(web=mock.Mock())
        self.assertEqual(len(problems), 1)
        self.assertIn('demo server', problems[0])

    def test_without_live_reads_nothing_is_re_read(self):
        self.assertEqual(self.check(), [])

    def test_blocked_additions(self):
        self.assertEqual(adm.blocked_additions(self.before, self.after), ['ez'])
        self.assertEqual(adm.blocked_additions(self.after, self.after), [])
        plain = [dict(shop_id='new', origin='https://n.example')]
        self.assertEqual(adm.blocked_additions(self.before, self.after + plain), ['ez'])


class CiReverifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        p = mock.patch.object(sr, 'ROOT', self.tmp)
        p.start()
        self.addCleanup(p.stop)

    def runner(self, code=0, problems=None):
        runner = mock.Mock()

        def run_job(spec, *, seconds, out_dir):
            self.spec = spec
            if problems is not None:
                (out_dir / 'out').mkdir(parents=True)
                (out_dir / 'out' / 'reverify.json').write_text(json.dumps(dict(problems=problems)))
            return code
        runner.run_job.side_effect = run_job
        return runner

    def test_outside_the_night_it_fails_and_asks_for_a_night_re_run(self):
        runner = self.runner()
        problems = sr.ci_reverify(record(), runner=runner, now=DAY)
        self.assertIn('re-run this check in Beirut night hours', problems[0])
        runner.run_job.assert_not_called()

    def test_the_server_problems_are_ci_problems(self):
        problems = sr.ci_reverify(record(), runner=self.runner(problems=['listed product no longer on x']), now=NIGHT)
        self.assertEqual(len(problems), 1)
        self.assertIn('listed product no longer on x', problems[0])
        self.assertTrue(problems[0].endswith('(read from the demo server)'))
        self.assertEqual(self.spec['job'], 'reverify')

    def test_a_clean_re_read_passes(self):
        self.assertEqual(sr.ci_reverify(record(), runner=self.runner(problems=[]), now=NIGHT), [])

    def test_every_failure_to_re_read_is_a_problem(self):
        self.assertIn('evaluation lock', sr.ci_reverify(record(), runner=self.runner(code=3), now=NIGHT)[0])
        self.assertIn('exit 1', sr.ci_reverify(record(), runner=self.runner(code=1), now=NIGHT)[0])
        down = mock.Mock()
        down.run_job.side_effect = sr.ServerError('the demo server is not running')
        self.assertIn('not running', sr.ci_reverify(record(), runner=down, now=NIGHT)[0])

    def test_the_server_re_reads_the_products_ci_would_sample(self):
        rec = record(items=12)
        slim = sr.slim_record(rec)
        expected = random.Random('ez').sample(rec['products']['items'], adm.REVERIFY_ITEMS)
        self.assertEqual({i['url'] for i in slim['products']['items']}, {i['url'] for i in expected})
        self.assertEqual(slim['evidence']['lebanese'], [dict(url='https://ez.example/contact', where='text',
                                                             quote='+961 1 234567')])


class MainSideTests(unittest.TestCase):
    """#532 point 4: the server re-read runs from main; the PR check only dispatches it and waits."""
    HEAD, BASE = 'a' * 40, 'b' * 40

    def test_pages_off_the_shop_s_site_are_not_read_and_are_problems(self):
        rec = record(items=3)
        rec['evidence']['delivery'].append(dict(url='https://elsewhere.example/x', where='text', quote='q'))
        rec['products']['items'].append(dict(url='http://169.254.169.254/latest', title='t'))
        slim = sr.slim_record(rec)
        urls = {i['url'] for g in slim['evidence'].values() for i in g} | {i['url'] for i in slim['products']['items']}
        self.assertFalse(any('elsewhere' in u or '169.254' in u for u in urls))
        problems = sr.foreign_pages(rec)
        self.assertTrue(any('elsewhere.example' in p for p in problems))
        self.assertTrue(any('169.254' in p for p in problems))
        self.assertEqual(sr.foreign_pages(record()), [])

    def test_ci_reread_reads_the_commit_s_files_as_data(self):
        files = {
            (self.BASE, 'config/scout-shops.json'): json.dumps(dict(shops=[dict(shop_id='ez', enabled=False,
                                                                                github_blocked=True)])),
            (self.HEAD, 'config/scout-shops.json'): json.dumps(dict(shops=[
                dict(shop_id='ez', github_blocked=True, trial=True), dict(shop_id='plain', trial=True),
                dict(shop_id='gone', github_blocked=True, trial=True)])),
            (self.HEAD, 'config/shop-admission/ez.json'): json.dumps(record()),
        }
        seen = []
        results = sr.ci_reread(self.HEAD, self.BASE, show=lambda ref, path: files.get((ref, path)),
                               reverify=lambda rec: seen.append(rec['shop_id']) or [])
        self.assertEqual(seen, ['ez'])
        self.assertEqual(results, {'ez': [], 'gone': ['no evidence record']})
        self.assertEqual(sr.status_of(results)[0], 'failure')
        self.assertEqual(sr.status_of({'ez': []}), ('success', 're-read on the demo server: ez'))
        self.assertEqual(sr.status_of({})[0], 'success')
        self.assertLessEqual(len(sr.status_of({'ez': ['x' * 500]})[1]), 140)

    def check(self, statuses, runs):
        calls = []
        clock = [datetime(2026, 12, 1, 21, 0, tzinfo=timezone.utc)]

        def gh(*args):
            calls.append(args)
            if args[0] == 'workflow':
                return ''
            if '/statuses' in args[1]:
                return json.dumps(statuses.pop(0) if statuses else [])
            return json.dumps(runs[args[1].rsplit('/', 1)[1]])

        def sleep(s):
            clock[0] += sr.timedelta(seconds=s)
        check = sr.MainSideCheck(self.HEAD, self.BASE, repo='o/r', gh=gh, clock=lambda: clock[0], sleep=sleep,
                                 wait=sr.timedelta(minutes=5))
        return check, calls

    def status(self, state, run='7', minutes=1):
        return dict(context=sr.STATUS_CONTEXT, state=state, description=f'd-{state}',
                    target_url=f'https://github.com/o/r/actions/runs/{run}',
                    created_at=f'2026-12-01T21:{minutes:02d}:00Z')

    GOOD = {'7': dict(path='.github/workflows/admission-server.yml', head_branch='main', event='workflow_dispatch')}

    def test_it_dispatches_on_main_and_waits_for_a_trusted_success(self):
        check, calls = self.check([[self.status('pending')], [self.status('success', minutes=2)]], self.GOOD)
        with mock.patch('sys.stderr', new=io.StringIO()):
            self.assertEqual(check(record()), [])
        self.assertEqual(calls[0][:4], ('workflow', 'run', 'admission-server.yml', '--repo'))
        self.assertIn('--ref', calls[0])
        self.assertEqual(calls[0][calls[0].index('--ref') + 1], 'main')
        self.assertIn(f'head_sha={self.HEAD}', calls[0])
        self.assertEqual(check(record('other')), [])     # one run, reported once

    def test_a_failure_is_a_problem(self):
        check, _ = self.check([[self.status('failure')]], self.GOOD)
        with mock.patch('sys.stderr', new=io.StringIO()):
            problems = check(record())
        self.assertIn('d-failure', problems[0])

    def test_a_status_from_another_workflow_or_branch_is_ignored(self):
        bad = {'8': dict(path='.github/workflows/ci.yml', head_branch='main', event='workflow_dispatch'),
               '9': dict(path='.github/workflows/admission-server.yml', head_branch='pr', event='workflow_dispatch')}
        check, _ = self.check([[self.status('success', run='8')], [self.status('success', run='9')]], bad)
        with mock.patch('sys.stderr', new=io.StringIO()):
            problems = check(record())
        self.assertIn('did not report within 5 min', problems[0])

    def test_an_old_status_does_not_count(self):
        old = dict(self.status('success'), created_at='2026-12-01T20:00:00Z')
        check, _ = self.check([[old]] * 20, self.GOOD)
        with mock.patch('sys.stderr', new=io.StringIO()):
            self.assertIn('did not report', check(record())[0])

    def test_only_full_commit_ids(self):
        with self.assertRaises(ValueError):
            sr.MainSideCheck('main', '', repo='o/r', gh=mock.Mock())


class AdmitTests(unittest.TestCase):
    def test_admit_line_re_enables_on_trial_and_keeps_other_fields(self):
        line = ('    {"shop_id": "ez", "platform": "blocked", "enabled": false, "nightly_refresh": false, '
                '"github_blocked": true, "notes": "n"},')
        out = sr.admit_line(line, dict(detected=dict(platform='html', currency='USD')))
        self.assertTrue(out.startswith('    {') and out.endswith('},'))
        entry = json.loads(out.strip().rstrip(','))
        self.assertNotIn('enabled', entry)
        self.assertEqual((entry['trial'], entry['platform'], entry['currency']), (True, 'html', 'USD'))
        self.assertEqual((entry['github_blocked'], entry['nightly_refresh'], entry['notes']), (True, False, 'n'))

    def run_admit(self, registry, collected, live=True):
        github, runner = mock.Mock(), mock.Mock()
        github.open_issue.return_value = 'https://x/issues/1'
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)

        def run_job(spec, *, seconds, out_dir):
            (out_dir / 'out').mkdir(parents=True)
            (out_dir / 'out' / 'record.json').write_text(json.dumps(collected))
            return 0
        runner.run_job.side_effect = run_job
        with mock.patch.object(adm, 'load_registry', return_value=registry), \
                mock.patch.object(adm, 'load_blocked', return_value=[]), \
                mock.patch.object(adm, 'evaluation_text', return_value=''), \
                mock.patch.object(adm, 'registry_phones', return_value={}), \
                mock.patch('sys.stdout', new=io.StringIO()), mock.patch('sys.stderr', new=io.StringIO()):
            code = sr.run_admit('ez', live=live, github=github, runner=runner, work=tmp)
        return code, github, runner

    def test_only_github_blocked_shops_are_admitted_this_way(self):
        code, github, runner = self.run_admit([dict(shop_id='ez', origin='https://ez.example')], {})
        self.assertEqual(code, 2)
        runner.run_job.assert_not_called()

    def test_a_failing_collection_opens_a_shop_review_issue_not_a_pr(self):
        registry = [dict(shop_id='ez', origin='https://ez.example', github_blocked=True, provenance='directory-seed')]
        collected = dict(contract=adm.CONTRACT_VERSION, shop_id='ez', name='EZ', origin='https://ez.example',
                         checked_at='2026-12-01T21:00:00Z', pages=[], detected=dict(platform='html'),
                         robots=dict(listing_url=None, listing_allowed=None, disallow_all=False),
                         evidence=dict(lebanese=[], currency=[], delivery=[], marketplace=[]),
                         products=dict(source=None, counted=0, in_categories=0,
                                       by_category={c: 0 for c in adm.CATEGORIES}, unpriced_in_categories=0,
                                       complete=True, items=[], sample=[], readable_sample=0, listing_pages=1),
                         errors=[])
        code, github, _ = self.run_admit(registry, collected)
        self.assertEqual(code, 0)
        github.open_issue.assert_called_once()
        self.assertTrue(github.open_issue.call_args[0][0].startswith('[shop-review] ez.example'))
        github.commit_branch.assert_not_called()

    def test_plan_mode_reads_nothing(self):
        registry = [dict(shop_id='ez', origin='https://ez.example', github_blocked=True)]
        code, github, runner = self.run_admit(registry, {}, live=False)
        self.assertEqual(code, 0)
        runner.run_job.assert_not_called()


if __name__ == '__main__':
    unittest.main()
