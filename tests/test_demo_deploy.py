"""The hosted demo's deploy tool (#609): uptime check, deploy guard and restart. Offline: no AWS, no network."""
import importlib.util
import re
from pathlib import Path
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('demo_deploy', ROOT / 'ops' / 'aws-demo' / 'deploy.py')
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)
lspec = importlib.util.spec_from_file_location('demo_load_check', ROOT / 'ops' / 'aws-demo' / 'load_check.py')
load_check = importlib.util.module_from_spec(lspec)
lspec.loader.exec_module(load_check)
SCRIPT = (ROOT / 'ops' / 'aws-demo' / 'server-deploy.sh').read_text(encoding='utf-8')


def fake_get(codes):
    calls = []

    def get(url, passcode=None):
        calls.append((url, passcode))
        return codes[(url.rsplit('/', 1)[-1] or '/', bool(passcode))]
    return get, calls


class CheckTest(unittest.TestCase):
    def run_check(self, codes, passcode=None, days=80.0):
        get, calls = fake_get(codes)
        with mock.patch('builtins.print'):
            problems = deploy.check('https://demo.example/', passcode, get=get, days=lambda url: days)
        return problems, calls

    def test_up_without_passcode_only_checks_that_it_is_asked_for(self):
        problems, calls = self.run_check({('/', False): 401})
        self.assertEqual(problems, [])
        self.assertEqual(calls, [('https://demo.example/', None)])

    def test_with_passcode_it_signs_in_and_lists_the_saved_runs(self):
        problems, calls = self.run_check({('/', False): 401, ('/', True): 200, ('saved', True): 200}, 'x' * 12)
        self.assertEqual(problems, [])
        self.assertEqual([u for u, _ in calls], ['https://demo.example/', 'https://demo.example/',
                                                'https://demo.example/api/saved'])

    def test_an_open_page_is_a_problem(self):
        problems, _ = self.run_check({('/', False): 200})
        self.assertIn('expected 401', problems[0])

    def test_a_wrong_passcode_or_missing_replays_are_problems(self):
        problems, _ = self.run_check({('/', False): 401, ('/', True): 401, ('saved', True): 500}, 'x' * 12)
        self.assertEqual(len(problems), 2)

    def test_a_certificate_about_to_expire_is_a_problem(self):
        problems, _ = self.run_check({('/', False): 401}, days=3)
        self.assertIn('certificate', problems[0])

    def test_unreachable_is_a_problem_not_a_crash(self):
        def down(url, passcode=None):
            raise OSError('refused')
        with mock.patch('builtins.print'):
            problems = deploy.check('https://demo.example', None, get=down, days=lambda url: 80)
        self.assertEqual(problems, ['page unreachable: OSError'])

    def test_the_check_never_posts(self):
        source = Path(deploy.__file__).read_text(encoding='utf-8')
        self.assertNotIn("method='POST'", source)
        self.assertNotIn('data=', source.split('def fetch', 1)[1].split('def certificate_days', 1)[0])


class ReleaseTest(unittest.TestCase):
    def release(self, **kwargs):
        with mock.patch.object(deploy, 'server', return_value=('i-1', '1.2.3.4')), \
                mock.patch.object(deploy, 'run_remote') as remote, mock.patch('builtins.print'):
            deploy.release(None, 'repo/img:abc', **kwargs)
        return remote.call_args.args[2][-1]

    def test_release_waits_by_default(self):
        self.assertTrue(self.release().startswith('DEMO_WAIT_MINUTES=15 DEMO_FORCE=0 bash '))

    def test_force_and_wait_are_passed_to_the_server(self):
        self.assertIn('DEMO_WAIT_MINUTES=2 DEMO_FORCE=1 bash /opt/techscout-deploy.sh repo/img:abc 1-2-3-4.sslip.io',
                      self.release(wait=2, force=True))

    def test_cli_parses_wait_and_force(self):
        with mock.patch.object(deploy, 'release') as release:
            deploy.main(['release', '--wait', '5', '--force'])
        release.assert_called_once_with(None, None, wait=5, force=True)


class ServerScriptTest(unittest.TestCase):
    def test_the_guard_runs_before_the_page_is_removed(self):
        self.assertLess(SCRIPT.index('while watched'), SCRIPT.index('docker rm -f demo'))
        self.assertLess(SCRIPT.index('docker pull -q "$IMAGE"'), SCRIPT.index('while watched'))

    def test_the_guard_looks_for_page_polls_in_the_access_log(self):
        self.assertIn('log {', SCRIPT)
        pattern = re.search(r"grep -q -E '([^']+)'", SCRIPT.split('watched() {', 1)[1]).group(1)
        seen = lambda uri: re.search(pattern, '{"request":{"uri":"%s","method":"GET"}}' % uri) is not None
        self.assertTrue(seen('/api/runs/scout-20261203T1-abc'))            # the old page's search poll
        self.assertTrue(seen('/api/conversations/c-123'))                  # a chat turn being followed
        self.assertTrue(seen('/api/conversations/c-123/messages'))         # a chat message sent
        self.assertFalse(seen('/api/conversations'))                       # the list on page load is not a search
        self.assertFalse(seen('/'))

    def test_the_page_memory_limit_follows_the_server_size(self):
        self.assertIn('--memory "${demo_mb}m"', SCRIPT)
        self.assertNotIn('--memory 1500m', SCRIPT)
        rule = SCRIPT.split('total_mb=', 1)[1].split('docker rm -f demo', 1)[0]
        self.assertIn('total_mb - 1024', rule)
        self.assertIn('-lt 1500 ] && demo_mb=1500', rule)

    def test_the_hosted_day_cap_is_ten_dollars_for_the_session(self):
        env = SCRIPT.split('cat >> "$STATE/demo.env.new" <<EOF', 1)[1].split('EOF', 1)[0]
        self.assertIn('TECHSCOUT_DAY_USD=10', env.splitlines())

    def test_a_busy_page_is_left_running(self):
        guard = SCRIPT.split('while watched', 1)[1].split('docker rm -f demo', 1)[0]
        self.assertIn('exit 3', guard)

    def test_it_waits_for_the_page_instead_of_sleeping(self):
        self.assertNotIn('sleep 5\n', SCRIPT)
        self.assertIn('= 401', SCRIPT)


class LoadCheckTest(unittest.TestCase):
    def test_docker_memory_figures(self):
        self.assertEqual(load_check.megabytes('812.5MiB'), 812.5)
        self.assertEqual(load_check.megabytes('1.5GiB'), 1536)
        self.assertAlmostEqual(load_check.megabytes('512KiB'), 0.5)
        with self.assertRaises(ValueError):
            load_check.megabytes('lots')

    def test_summary_splits_start_up_from_idle(self):
        report = load_check.summary([(2, 900), (60, 1100), (130, 760), (200, 980)], 120, False, [])
        self.assertIn('| Peak during start-up (first 120 s, catalogue load) | 1100 |', report)
        self.assertIn('| Idle after start-up (lowest) | 760 |', report)
        self.assertIn('| Headroom at peak | 400 |', report)
        self.assertIn('within the limit', report)

    def test_too_close_and_killed_are_called_out(self):
        self.assertIn('too close', load_check.summary([(1, 1400)], 120, False, []))
        self.assertIn('FAIL', load_check.summary([(1, 700)], 120, True, ['TECHSCOUT_CONVERSATION=on']))

    def test_the_env_file_must_live_outside_the_repository(self):
        with self.assertRaises(SystemExit):
            load_check.main(['--image', 'x', '--env-file', str(ROOT / 'demo.env')])


if __name__ == '__main__':
    unittest.main()
