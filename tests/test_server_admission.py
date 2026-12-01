"""GitHub-blocked shops in the admission contract (#532): the admission evidence is collected on the demo
server and recorded in the shop directory database (#556). Offline: no AWS, no GitHub, no shop."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from app.scout import admission as adm
from app.scout import server_reads as sr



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


class AdmitTests(unittest.TestCase):
    """A GitHub-blocked shop's admission is collected on the demo server and recorded in the shop directory
    database (#556): a pass puts it back on trial, a failure opens a shop-review issue. No pull request."""

    def test_admit_fields_take_the_detected_platform_and_currency_only(self):
        entry = dict(shop_id='ez', platform='blocked', github_blocked=True, nightly_refresh=False, notes='n')
        self.assertEqual(sr.admit_fields(entry, dict(detected=dict(platform='html', currency='USD'))),
                         dict(platform='html', currency='USD'))
        self.assertEqual(sr.admit_fields(entry, dict(detected=dict(platform='blocked', currency='AED'))), {})

    def run_admit(self, registry, collected, live=True, verdict=None):
        github, runner, writer = mock.Mock(), mock.Mock(), mock.Mock()
        github.open_issue.return_value = 'https://x/issues/1'
        writer.record.return_value = 7
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)

        def run_job(spec, *, seconds, out_dir):
            (out_dir / 'out').mkdir(parents=True)
            (out_dir / 'out' / 'record.json').write_text(json.dumps(collected))
            return 0
        runner.run_job.side_effect = run_job
        patches = [mock.patch.object(adm, 'load_registry', return_value=registry),
                   mock.patch.object(adm, 'load_blocked', return_value=[]),
                   mock.patch.object(adm, 'evaluation_text', return_value=''),
                   mock.patch.object(adm, 'registry_phones', return_value={})]
        if verdict is not None:
            patches.append(mock.patch.object(adm, 'decide', return_value=verdict))
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            stack.enter_context(mock.patch('sys.stdout', new=io.StringIO()))
            stack.enter_context(mock.patch('sys.stderr', new=io.StringIO()))
            code = sr.run_admit('ez', live=live, github=github, runner=runner, work=tmp, writer=writer)
        return code, github, runner, writer

    def collected(self):
        return dict(contract=adm.CONTRACT_VERSION, shop_id='ez', name='EZ', origin='https://ez.example',
                    checked_at='2026-12-01T21:00:00Z', pages=[], detected=dict(platform='html', currency='USD'),
                    robots=dict(listing_url=None, listing_allowed=None, disallow_all=False),
                    evidence=dict(lebanese=[], currency=[], delivery=[], marketplace=[]),
                    products=dict(source=None, counted=0, in_categories=0,
                                  by_category={c: 0 for c in adm.CATEGORIES}, unpriced_in_categories=0,
                                  complete=True, items=[], sample=[], readable_sample=0, listing_pages=1),
                    errors=[])

    def test_only_github_blocked_shops_are_admitted_this_way(self):
        code, github, runner, writer = self.run_admit([dict(shop_id='ez', origin='https://ez.example')], {})
        self.assertEqual(code, 2)
        runner.run_job.assert_not_called()
        writer.record.assert_not_called()

    def test_a_failing_collection_is_recorded_and_opens_a_shop_review_issue(self):
        registry = [dict(shop_id='ez', origin='https://ez.example', github_blocked=True, provenance='directory-seed')]
        code, github, _, writer = self.run_admit(registry, self.collected())
        self.assertEqual(code, 0)
        github.open_issue.assert_called_once()
        self.assertTrue(github.open_issue.call_args[0][0].startswith('[shop-review] ez.example'))
        self.assertEqual(writer.record.call_args.kwargs['kind'], 'collect')
        writer.move.assert_not_called()

    def test_a_pass_puts_the_shop_back_on_trial_in_the_directory(self):
        registry = [dict(shop_id='ez', origin='https://ez.example', github_blocked=True, provenance='directory-seed',
                         platform='blocked', enabled=False, nightly_refresh=False)]
        verdict = dict(passed=True, failed=[], unclear=[], checks={})
        code, github, _, writer = self.run_admit(registry, self.collected(), verdict=verdict)
        self.assertEqual(code, 0)
        github.open_issue.assert_not_called()
        args, kwargs = writer.move.call_args
        self.assertEqual(args[:2], ('ez', 'trial'))
        self.assertEqual(kwargs['fields'], dict(platform='html', currency='USD'))
        self.assertIn('admission 7', kwargs['evidence_ref'])

    def test_plan_mode_reads_nothing(self):
        registry = [dict(shop_id='ez', origin='https://ez.example', github_blocked=True)]
        code, github, runner, writer = self.run_admit(registry, {}, live=False)
        self.assertEqual(code, 0)
        runner.run_job.assert_not_called()
        writer.record.assert_not_called()


if __name__ == '__main__':
    unittest.main()
