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
