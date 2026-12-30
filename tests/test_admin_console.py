"""The team console at /admin (app/scout/admin.py): GitHub App sign-in, sessions, the read-only panels and the
guarded Shop decision dispatch. Offline: GitHub is a fake HTTP function, the data sources are fixtures."""
import base64
import contextlib
import copy
import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from app.scout import admin
from app.scout.server import create_app, settings
from tests.test_scout_conversation_api import idle_service

ORIGIN = 'http://testserver'
TOKEN = 'ghu_SECRET_user_token_1'
CLIENT_SECRET = 'client-SECRET-value'
REVIEW = {
    'generated_at': '2026-12-02T10:00:00+00:00',
    'items': [
        {'number': 350, 'kind': 'issue', 'title': '[shop-review] cedarphones.example: unclear (delivery)',
         'url': 'https://github.com/o/r/issues/350', 'opened_at': '2026-11-29T22:07:49+00:00',
         'updated_at': '2026-11-30T08:00:00+00:00',
         'shops': [{'shop_id': 'cedar_phones', 'name': 'Cedar Phones', 'origin': 'https://cedarphones.example',
                    'checked_at': '2026-11-29T12:00:00+00:00',
                    'checks': [{'check': 'delivery', 'state': 'unclear', 'reason': 'no delivery statement',
                                'evidence': [{'url': 'https://cedarphones.example/pages/shipping',
                                              'quote': 'We ship worldwide within 5 days.'}]},
                               # platform, robots and products evidence is one object, not a list of quotes
                               {'check': 'products', 'state': 'unclear', 'reason': 'counted from a partial sitemap',
                                'evidence': {'by_category': {'phones': 31}, 'source': 'sitemap', 'incomplete': True}}],
                    'passed_checks': ['lebanese', 'currency'], 'passed': False, 'pages_read': [],
                    'in_directory': None, 'waivers': []}],
         'note': None, 'recommendation': {'source': 'issue description', 'author': 'bot', 'text': 'Proposed: approve.'},
         'comments': 2},
        {'number': 351, 'kind': 'issue', 'title': 'Shops: Old Shop review', 'url': 'https://github.com/o/r/issues/351',
         'opened_at': None, 'updated_at': None, 'shops': [],
         'note': 'no committed evidence record is named in this issue; read the issue',
         'recommendation': {'source': 'issue description', 'author': 'Ahmad860187',
                            'text': 'The shop `old_shop` has no delivery page.'}, 'comments': 0},
        {'number': 400, 'kind': 'pull_request', 'title': 'Add shop', 'url': 'https://github.com/o/r/pull/400',
         'opened_at': None, 'updated_at': None, 'shops': [], 'note': None,
         'recommendation': {'source': 'issue description', 'author': 'x', 'text': 'pr_shop'}, 'comments': 0},
    ],
    'errors': [],
}


class FakeGitHub:
    """github.com and api.github.com, as the console calls them."""

    def __init__(self, logins=None):
        self.logins = logins or {TOKEN: 'Ahmad860187'}
        self.calls, self.dispatched, self.revoked = [], [], []
        self.challenges = {}
        self.dispatch_status = 204
        self.next_token = TOKEN
        self.expires_in = 28800

    def __call__(self, method, url, *, headers, body=None):
        self.calls.append((method, url))
        parts = urlsplit(url)
        auth = headers.get('Authorization', '')
        if parts.path == '/login/oauth/access_token':
            form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
            challenge = base64.urlsafe_b64encode(hashlib.sha256(form['code_verifier'].encode()).digest()
                                                 ).rstrip(b'=').decode()
            ok = (form['code'] == 'good' and form['client_secret'] == CLIENT_SECRET
                  and challenge in self.challenges.values())
            if not ok:
                return 200, {'error': 'bad_verification_code'}
            return 200, {'access_token': self.next_token, 'expires_in': self.expires_in, 'token_type': 'bearer'}
        if parts.path == '/user':
            login = self.logins.get(auth.removeprefix('Bearer '))
            return (200, {'login': login, 'id': 1}) if login else (401, {'message': 'Bad credentials'})
        if method == 'DELETE' and parts.path.endswith('/token'):
            self.revoked.append(json.loads(body)['access_token'])
            return 204, None
        if parts.path.endswith('/dispatches'):
            self.dispatched.append(dict(token=auth.removeprefix('Bearer '), path=parts.path, **json.loads(body)))
            return self.dispatch_status, None
        if method == 'GET' and parts.path.startswith('/repos/'):
            return 200, []
        return 404, None


class ConsoleCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.now = [1_000_000.0]
        self.http = FakeGitHub()
        self.review = copy.deepcopy(REVIEW)
        self.review_reads = 0
        self.config = admin.AdminConfig(client_id='Iv1.abc', client_secret=CLIENT_SECRET,
                                        logins=frozenset({'ahmad860187', 'han33-dotcom', 'mohamadnasrallah'}),
                                        origin=ORIGIN, repo='o/r')
        self.sessions = admin.Sessions(clock=lambda: self.now[0])
        self.log = io.StringIO()
        stderr = contextlib.redirect_stderr(self.log)
        stderr.__enter__()
        self.addCleanup(stderr.__exit__, None, None, None)

    def read_review(self, reader):
        self.review_reads += 1
        self.assertIsInstance(reader, admin.TokenGitHubReader)
        return copy.deepcopy(self.review)

    def app(self, **kwargs):
        github = admin.GitHubApp(self.config, http=self.http)
        original = github.authorize_url

        def authorize(state, challenge):   # let the fake token endpoint check the PKCE verifier
            self.http.challenges[state] = challenge
            return original(state, challenge)

        github.authorize_url = authorize
        sources = dict(review=self.read_review, catalogue=lambda reader: {'shops': [], 'errors': []},
                       spend=lambda: {'campaign': None, 'errors': ['ledger: not configured']},
                       history=lambda: admin.history_view([]), refresh_directory=lambda: None)
        sources.update(kwargs.pop('sources', {}))
        options = dict(conversations=idle_service(self, self.tmp),
                       allowed_hosts=('testserver',), admin=self.config, admin_github=github,
                       admin_sessions=self.sessions, admin_sources=sources)
        options.update(kwargs)
        return TestClient(create_app(**options), base_url=ORIGIN)

    def sign_in(self, client, *, token=TOKEN):
        self.http.next_token = token
        start = client.post('/admin/login', headers={'Origin': ORIGIN}, follow_redirects=False)
        self.assertEqual(start.status_code, 303)
        state = parse_qs(urlsplit(start.headers['location']).query)['state'][0]
        return client.get('/admin/callback', params={'code': 'good', 'state': state})

    def csrf(self, client) -> str:
        page = client.get('/admin').text
        return re.search(r'<meta name="csrf" content="([^"]+)">', page).group(1)

    def decide(self, client, csrf, **body):
        payload = dict(decision='approve', issue=350, shop_id='cedar_phones', reason='Delivery page found by hand',
                       checks=['delivery'], confirm='cedar_phones')
        payload.update(body)
        return client.post('/admin/api/decisions', json=payload, headers={'Origin': ORIGIN, 'X-CSRF-Token': csrf})


class SettingsTests(unittest.TestCase):
    def test_no_settings_means_no_console(self):
        self.assertIsNone(admin.admin_settings({}, origin='http://127.0.0.1:8010', loopback=True))
        with tempfile.TemporaryDirectory() as tmp:
            client = TestClient(create_app(conversations=idle_service(self, Path(tmp)), allowed_hosts=('testserver',)))
        self.assertEqual(client.get('/admin').status_code, 404)
        self.assertEqual(client.get('/admin/api/review').status_code, 404)

    def test_half_a_setup_or_bad_logins_refuse_to_start(self):
        with self.assertRaises(SystemExit):
            admin.admin_settings({admin.LOGINS_ENV: 'a'}, origin='http://127.0.0.1:8010', loopback=True)
        env = {admin.LOGINS_ENV: 'good,bad login', admin.CLIENT_ID_ENV: 'x', admin.CLIENT_SECRET_ENV: 'y'}
        with self.assertRaises(SystemExit):
            admin.admin_settings(env, origin='http://127.0.0.1:8010', loopback=True)

    def test_hosted_console_needs_https(self):
        env = {admin.LOGINS_ENV: 'Ahmad860187', admin.CLIENT_ID_ENV: 'x', admin.CLIENT_SECRET_ENV: 'y'}
        with self.assertRaises(SystemExit):
            admin.admin_settings(env, origin='http://demo.example', loopback=False)
        config = admin.admin_settings(env, origin='https://demo.example', loopback=False)
        self.assertTrue(config.secure)
        self.assertEqual(config.cookie, '__Host-ts_admin')
        self.assertEqual(config.callback, 'https://demo.example/admin/callback')
        self.assertNotIn('client_secret', repr(config))

    def test_server_settings_pass_the_console_config(self):
        env = {admin.LOGINS_ENV: 'Ahmad860187,han33-dotcom', admin.CLIENT_ID_ENV: 'x', admin.CLIENT_SECRET_ENV: 'y'}
        config = settings(env)['admin']
        self.assertEqual(config.origin, 'http://127.0.0.1:8010')
        self.assertEqual(config.logins, frozenset({'ahmad860187', 'han33-dotcom'}))
        self.assertIsNone(settings({})['admin'])


class SignInTests(ConsoleCase):
    def test_signed_out_sees_the_sign_in_page_and_no_data(self):
        client = self.app()
        page = client.get('/admin')
        self.assertEqual(page.status_code, 200)
        self.assertIn('Sign in with GitHub', page.text)
        for path in ('/admin/api/me', '/admin/api/review', '/admin/api/health',
                     '/admin/api/spend', '/admin/api/history'):
            self.assertEqual(client.get(path).status_code, 401, path)

    def test_sign_in_uses_state_and_pkce_and_sets_a_strict_http_only_cookie(self):
        client = self.app()
        start = client.post('/admin/login', headers={'Origin': ORIGIN}, follow_redirects=False)
        target = urlsplit(start.headers['location'])
        query = {k: v[0] for k, v in parse_qs(target.query).items()}
        self.assertEqual(f'{target.scheme}://{target.netloc}{target.path}', 'https://github.com/login/oauth/authorize')
        self.assertEqual(query['code_challenge_method'], 'S256')
        self.assertEqual(query['redirect_uri'], f'{ORIGIN}/admin/callback')
        self.assertGreaterEqual(len(query['state']), 40)
        self.assertIn('samesite=lax', start.headers['set-cookie'].lower())
        done = client.get('/admin/callback', params={'code': 'good', 'state': query['state']})
        self.assertEqual(done.status_code, 200)
        cookie = [c for c in done.headers.get_list('set-cookie') if c.startswith('ts_admin=')][0].lower()
        self.assertIn('httponly', cookie)
        self.assertIn('samesite=strict', cookie)
        self.assertIn("location.replace('/admin')", done.text)
        self.assertIn('Signed in as <b>Ahmad860187</b>', client.get('/admin').text)
        self.assertEqual(client.get('/admin/api/me').json()['login'], 'Ahmad860187')

    def test_a_wrong_state_a_replayed_flow_or_a_missing_flow_cookie_is_refused(self):
        client = self.app()
        start = client.post('/admin/login', headers={'Origin': ORIGIN}, follow_redirects=False)
        state = parse_qs(urlsplit(start.headers['location']).query)['state'][0]
        self.assertEqual(client.get('/admin/callback', params={'code': 'good', 'state': 'forged'}).status_code, 400)
        # the forged attempt used up the flow: the real state no longer works either
        self.assertEqual(client.get('/admin/callback', params={'code': 'good', 'state': state}).status_code, 400)
        other = self.app()
        start = client.post('/admin/login', headers={'Origin': ORIGIN}, follow_redirects=False)
        state = parse_qs(urlsplit(start.headers['location']).query)['state'][0]
        self.assertEqual(other.get('/admin/callback', params={'code': 'good', 'state': state}).status_code, 400)
        self.assertEqual(client.get('/admin/callback', params={'error': 'access_denied'}).status_code, 400)
        self.assertEqual(self.http.dispatched, [])
        self.assertEqual(client.get('/admin/api/me').status_code, 401)

    def test_an_expired_flow_is_refused(self):
        client = self.app()
        start = client.post('/admin/login', headers={'Origin': ORIGIN}, follow_redirects=False)
        state = parse_qs(urlsplit(start.headers['location']).query)['state'][0]
        self.now[0] += admin.FLOW_SECONDS + 1
        self.assertEqual(client.get('/admin/callback', params={'code': 'good', 'state': state}).status_code, 400)

    def test_someone_outside_the_team_is_refused_and_their_token_revoked(self):
        self.http.logins['ghu_stranger'] = 'stranger'
        client = self.app()
        refused = self.sign_in(client, token='ghu_stranger')
        self.assertEqual(refused.status_code, 403)
        self.assertIn('only for the TechScout team', refused.text)
        self.assertEqual(self.http.revoked, ['ghu_stranger'])
        self.assertEqual(client.get('/admin/api/me').status_code, 401)
        self.assertEqual(self.sessions.live, {})

    def test_a_flood_of_sign_ins_cannot_lock_the_team_out(self):
        client = self.app()
        for _ in range(admin.MAX_FLOWS + 20):
            client.post('/admin/login', headers={'Origin': ORIGIN}, follow_redirects=False)
        self.assertEqual(len(self.sessions.flows), admin.MAX_FLOWS)
        self.assertEqual(self.sign_in(client).status_code, 200)

    def test_logins_match_regardless_of_case(self):
        self.http.logins[TOKEN] = 'AHMAD860187'
        client = self.app()
        self.assertEqual(self.sign_in(client).status_code, 200)

    def test_login_from_another_site_is_refused(self):
        client = self.app()
        self.assertEqual(client.post('/admin/login', headers={'Origin': 'https://evil.example'},
                                     follow_redirects=False).status_code, 403)

    def test_a_session_for_a_login_off_the_list_is_ended_on_its_next_request(self):
        client = self.app()
        sid, _ = self.sessions.create('former-member', 'ghu_x', None)
        client.cookies.set('ts_admin', sid)
        self.assertEqual(client.get('/admin/api/me').status_code, 401)
        self.assertEqual(self.sessions.live, {})

    def test_sessions_end_after_30_idle_minutes_and_8_hours(self):
        client = self.app()
        self.sign_in(client)
        self.now[0] += admin.IDLE_SECONDS - 5
        self.assertEqual(client.get('/admin/api/me').status_code, 200)
        self.now[0] += admin.IDLE_SECONDS + 1
        self.assertEqual(client.get('/admin/api/me').status_code, 401)
        self.sign_in(client)
        for _ in range(17):   # active all day: still ends at 8 hours
            self.now[0] += 29 * 60
            client.get('/admin/api/me')
        self.assertEqual(client.get('/admin/api/me').status_code, 401)

    def test_a_shorter_token_lifetime_ends_the_session_sooner(self):
        self.http.expires_in = 600
        client = self.app()
        self.sign_in(client)
        self.now[0] += 601
        self.assertEqual(client.get('/admin/api/me').status_code, 401)

    def test_sign_out_needs_the_csrf_token_revokes_the_token_and_clears_the_cookie(self):
        client = self.app()
        self.sign_in(client)
        csrf = self.csrf(client)
        self.assertEqual(client.post('/admin/logout', headers={'Origin': ORIGIN}).status_code, 403)
        out = client.post('/admin/logout', headers={'Origin': ORIGIN, 'X-CSRF-Token': csrf})
        self.assertEqual(out.json(), {'signed_out': True, 'token_revoked': True})
        self.assertEqual(self.http.revoked, [TOKEN])
        self.assertEqual(client.get('/admin/api/me').status_code, 401)

    def test_a_restart_or_a_stolen_cookie_value_only_matches_its_hash(self):
        client = self.app()
        self.sign_in(client)
        sid = client.cookies.get('ts_admin')
        self.assertNotIn(sid, self.sessions.live)                       # only the SHA-256 is a key
        self.assertIn(hashlib.sha256(sid.encode()).hexdigest(), self.sessions.live)
        self.assertNotIn(TOKEN, repr(next(iter(self.sessions.live.values()))))

    def test_the_hosted_passcode_still_guards_the_console(self):
        client = self.app(passcode='a-long-demo-passcode')
        self.assertEqual(client.get('/admin').status_code, 401)
        basic = base64.b64encode(b'x:a-long-demo-passcode').decode()
        self.assertEqual(client.get('/admin', headers={'Authorization': f'Basic {basic}'}).status_code, 200)


class HeaderTests(ConsoleCase):
    def test_console_pages_have_a_strict_nonce_policy_and_no_framing(self):
        client = self.app()
        self.sign_in(client)
        for page in (client.get('/admin'), client.get('/admin/api/me')):
            policy = page.headers['content-security-policy']
            self.assertNotIn('unsafe-inline', policy)
            self.assertIn("frame-ancestors 'none'", policy)
            self.assertEqual(page.headers['x-frame-options'], 'DENY')
            # same-origin, not no-referrer: under no-referrer browsers send "Origin: null" on the page's own
            # POSTs, and the server's same-origin rule would refuse sign-in, sign-out and every decision.
            self.assertEqual(page.headers['referrer-policy'], 'same-origin')
            self.assertEqual(page.headers['cache-control'], 'no-store')
        html = client.get('/admin')
        nonce = re.search(r"script-src 'nonce-([^']+)'", html.headers['content-security-policy']).group(1)
        self.assertIn(f'<script nonce="{nonce}">', html.text)
        self.assertNotEqual(nonce, re.search(r"'nonce-([^']+)'", client.get('/admin').headers[
            'content-security-policy']).group(1))
        self.assertNotIn('innerHTML', html.text)
        # object evidence (platform, robots, products) is rendered on its own, not mapped as a list (#616)
        self.assertIn('if(!Array.isArray(ev))', html.text)
        self.assertIn('could not be shown', html.text)   # one bad item never hides the queue
        self.assertIn('<meta name="referrer" content="same-origin">', html.text)
        self.assertNotIn('no-referrer"', html.text)

    def test_an_origin_null_post_is_still_refused(self):
        client = self.app()
        self.assertEqual(client.post('/admin/login', headers={'Origin': 'null'},
                                     follow_redirects=False).status_code, 403)

    def test_the_team_link_shows_only_in_browsers_the_console_marked(self):
        client = self.app()
        buyer = client.get('/').text
        # hidden by default: every buyer and grader sees the page without it
        self.assertIn('<a class="nav" id="team-link" href="/admin" hidden>', buyer)
        self.assertIn('<nav class="side-nav" id="team-nav" aria-label="Team" hidden>', buyer)
        self.assertNotIn('team-row', buyer)   # the Settings page went with #589
        self.assertIn("stored('techscout-team')==='1'", buyer)
        # the console marks the browser only once a team member is signed in
        self.assertNotIn("setItem('techscout-team'", client.get('/admin').text)
        self.sign_in(client)
        self.assertIn("localStorage.setItem('techscout-team','1')", client.get('/admin').text)

    def test_the_buyer_page_keeps_its_own_policy(self):
        page = self.app().get('/')
        self.assertIn("script-src 'unsafe-inline'", page.headers['content-security-policy'])


class DecisionTests(ConsoleCase):
    def setUp(self):
        super().setUp()
        self.client = self.app()
        self.sign_in(self.client)
        self.token = self.csrf(self.client)

    def test_an_approve_starts_the_shop_decision_workflow_as_the_signed_in_admin(self):
        sent = self.decide(self.client, self.token, reason='  Delivery page\nfound by hand  ')
        self.assertEqual(sent.status_code, 202, sent.text)
        self.assertEqual(self.http.dispatched, [dict(
            token=TOKEN, path='/repos/o/r/actions/workflows/shop-decision.yml/dispatches', ref='main',
            inputs=dict(decision='approve', shop_id='cedar_phones', issue='350', reason='Delivery page found by hand',
                        checks='delivery'))])
        self.assertEqual(sent.json()['runs_url'], 'https://github.com/o/r/actions/workflows/shop-decision.yml')
        history = self.client.get('/admin/api/history').json()
        self.assertEqual(history['console_decisions'][0]['login'], 'Ahmad860187')
        logged = self.log.getvalue()
        self.assertIn('admin.decision_sent', logged)
        self.assertNotIn(TOKEN, logged)

    def test_reject_and_block_send_no_checks(self):
        self.assertEqual(self.decide(self.client, self.token, decision='reject', checks=[]).status_code, 202)
        self.assertEqual(self.decide(self.client, self.token, decision='block', checks=[]).status_code, 202)
        self.assertEqual([d['inputs']['checks'] for d in self.http.dispatched], ['', ''])
        self.assertEqual(self.decide(self.client, self.token, decision='reject').status_code, 422)

    def test_the_decision_is_checked_against_a_fresh_read_of_the_queue(self):
        self.client.get('/admin/api/review')       # cached copy still lists #350
        self.review['items'] = self.review['items'][1:]   # closed on GitHub since
        refused = self.decide(self.client, self.token)
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(self.http.dispatched, [])

    def test_bad_decisions_are_refused_before_github_is_asked(self):
        cases = [
            (dict(confirm='cedar'), 422),                       # the shop id was not typed again exactly
            (dict(issue=999), 409),                             # not an open shop-review issue
            (dict(issue=400, shop_id='pr_shop', confirm='pr_shop', checks=[]), 409),   # a pull request
            (dict(shop_id='other_shop', confirm='other_shop'), 409),   # the issue does not name it
            (dict(checks=['lebanese']), 422),                   # waives a check that passed
            (dict(reason='short'), 422),
            (dict(reason='Looks fine ‮ reversed text'), 422),
            (dict(decision='unblock'), 422),                    # only approve, reject and block
            (dict(decision='set'), 422),
            (dict(shop_id='../etc', confirm='../etc'), 422),
            (dict(extra='field'), 422),
            (dict(issue=351, shop_id='old_shop', confirm='old_shop'), 409),   # waivers need a stored record
        ]
        for body, status in cases:
            with self.subTest(body=body):
                self.assertEqual(self.decide(self.client, self.token, **body).status_code, status)
        self.assertEqual(self.http.dispatched, [])

    def test_an_issue_without_a_record_takes_a_reject_for_a_shop_it_names(self):
        sent = self.decide(self.client, self.token, issue=351, shop_id='old_shop', confirm='old_shop',
                           decision='reject', checks=[])
        self.assertEqual(sent.status_code, 202, sent.text)

    def test_an_unreadable_queue_refuses_every_decision(self):
        self.review = dict(items=None, errors=['github: down'])
        self.assertEqual(self.decide(self.client, self.token).status_code, 409)

    def test_csrf_and_origin_are_required(self):
        payload = dict(decision='reject', issue=350, shop_id='cedar_phones', reason='Not a Lebanese seller',
                       checks=[], confirm='cedar_phones')
        self.assertEqual(self.client.post('/admin/api/decisions', json=payload,
                                          headers={'Origin': ORIGIN}).status_code, 403)
        self.assertEqual(self.client.post('/admin/api/decisions', json=payload,
                                          headers={'Origin': ORIGIN, 'X-CSRF-Token': 'guess'}).status_code, 403)
        self.assertEqual(self.client.post('/admin/api/decisions', json=payload,
                                          headers={'Origin': 'https://evil.example',
                                                   'X-CSRF-Token': self.token}).status_code, 403)
        self.assertEqual(self.http.dispatched, [])

    def test_ten_decisions_an_hour_per_admin(self):
        for _ in range(admin.DECISIONS_PER_HOUR):
            self.assertEqual(self.decide(self.client, self.token, decision='reject', checks=[]).status_code, 202)
        self.assertEqual(self.decide(self.client, self.token, decision='reject', checks=[]).status_code, 429)
        self.assertEqual(len(self.http.dispatched), admin.DECISIONS_PER_HOUR)
        for _ in range(4):   # an hour later, with the session kept alive, the limit has passed
            self.now[0] += 20 * 60
            self.assertEqual(self.client.get('/admin/api/me').status_code, 200)
        self.assertEqual(self.decide(self.client, self.token, decision='reject', checks=[]).status_code, 202)

    def test_the_hourly_limit_survives_signing_in_again(self):
        for _ in range(admin.DECISIONS_PER_HOUR):
            self.decide(self.client, self.token, decision='reject', checks=[])
        self.sign_in(self.client)
        self.assertEqual(self.decide(self.client, self.csrf(self.client), decision='reject', checks=[]).status_code,
                         429)

    def test_a_refused_dispatch_gives_its_hourly_slot_back(self):
        self.http.dispatch_status = 500
        for _ in range(admin.DECISIONS_PER_HOUR + 2):
            self.assertEqual(self.decide(self.client, self.token).status_code, 502)
        self.http.dispatch_status = 204
        self.assertEqual(self.decide(self.client, self.token).status_code, 202)

    def test_a_shop_id_must_be_a_whole_word_in_an_issue_without_a_record(self):
        self.review['items'][1]['recommendation']['text'] = 'See abc.com.lb and x-abc for details.'
        self.assertEqual(self.decide(self.client, self.token, issue=351, shop_id='abc', confirm='abc',
                                     decision='reject', checks=[]).status_code, 409)

    def test_a_reason_starting_with_a_dash_is_refused(self):
        self.assertEqual(self.decide(self.client, self.token, reason='--help-me-please').status_code, 422)

    def test_a_decision_reads_the_shop_directory_again_first(self):
        refreshed = []
        client = self.app(sources=dict(refresh_directory=lambda: refreshed.append(1)))
        self.sign_in(client)
        client.get('/admin/api/review')
        self.assertEqual(refreshed, [])          # a cached read does not touch the database
        self.assertEqual(self.decide(client, self.csrf(client)).status_code, 202)
        self.assertEqual(refreshed, [1])

    def test_a_failed_directory_refresh_is_named_in_the_queue_errors(self):
        def broken():
            raise RuntimeError('database asleep')
        client = self.app(sources=dict(refresh_directory=broken))
        self.sign_in(client)
        review = client.get('/admin/api/review', params={'fresh': 1}).json()
        self.assertTrue(any('shop directory' in e for e in review['errors']))

    def test_github_refusing_the_dispatch_is_reported_not_hidden(self):
        self.http.dispatch_status = 403
        refused = self.decide(self.client, self.token)
        self.assertEqual(refused.status_code, 502)
        self.assertIn('may not run the Shop decision workflow', refused.json()['detail'])
        self.assertEqual(self.client.get('/admin/api/history').json()['console_decisions'], [])

    def test_the_token_never_reaches_a_response_or_the_log(self):
        seen = []
        for path in ('/admin', '/admin/api/me', '/admin/api/review', '/admin/api/health',
                     '/admin/api/spend', '/admin/api/history'):
            response = self.client.get(path)
            seen.append(response.text + json.dumps(dict(response.headers)))
        seen.append(self.decide(self.client, self.token).text)
        for text in seen + [self.log.getvalue()]:
            self.assertNotIn(TOKEN, text)
            self.assertNotIn(CLIENT_SECRET, text)


class PanelTests(ConsoleCase):
    def test_the_server_half_of_health_needs_a_session_and_reads_no_catalogue(self):
        def catalogue(reader):
            raise AssertionError('the fast half must not read the catalogue')
        client = self.app(sources=dict(catalogue=catalogue))
        self.assertEqual(client.get('/admin/api/server').status_code, 401)
        self.sign_in(client)
        with mock.patch.dict('os.environ', {'OPENROUTER_API_KEY': 'sk-or-SECRET'}):
            server = client.get('/admin/api/server')
        self.assertEqual(server.status_code, 200)
        self.assertTrue(server.json()['provider_configured'])
        self.assertNotIn('sk-or-SECRET', server.text)
        self.assertIn("default-src 'none'", server.headers['content-security-policy'])
        self.assertEqual(server.headers['cache-control'], 'no-store')

    def test_health_names_settings_without_their_values(self):
        client = self.app()
        self.sign_in(client)
        with mock.patch.dict('os.environ', {'OPENROUTER_API_KEY': 'sk-or-SECRET', 'TECHSCOUT_ACCOUNTING_URL': ''}):
            health = client.get('/admin/api/health')
        self.assertEqual(health.status_code, 200)
        server = health.json()['server']
        self.assertTrue(server['provider_configured'])
        self.assertFalse(server['ledger_configured'])
        self.assertNotIn('sk-or-SECRET', health.text)

    def test_one_broken_source_does_not_break_the_others(self):
        client = self.app(sources=dict(review=lambda reader: admin.default_review(None)))
        self.sign_in(client)
        review = client.get('/admin/api/review').json()
        self.assertIsNone(review['items'])
        self.assertTrue(review['errors'])
        self.assertEqual(client.get('/admin/api/spend').json()['errors'], ['ledger: not configured'])

    def test_history_groups_the_discovery_rounds(self):
        rows = [dict(at='2026-12-01T22:00:00+00:00', shop_id='maliks', kind='status', from_status=None,
                     to_status='trial', changes=None, reason='passed', actor='workflow:Shop discovery#42',
                     evidence_ref=None),
                dict(at='2026-12-01T22:01:00+00:00', shop_id='kelchi', kind='status', from_status=None,
                     to_status='candidate', changes=None, reason='products', actor='workflow:Shop discovery#42',
                     evidence_ref=None),
                dict(at='2026-12-02T09:00:00+00:00', shop_id='maliks', kind='status', from_status='trial',
                     to_status='rejected', changes={'notes': ['', 'x']}, reason='gone', actor='github:Ahmad860187',
                     evidence_ref='https://github.com/o/r/issues/507')]
        view = admin.history_view(rows)
        self.assertEqual(len(view['events']), 3)
        self.assertEqual(view['discovery'], [dict(run_id='42', workflow='Shop discovery',
                                                  first_at='2026-12-01T22:00:00+00:00',
                                                  last_at='2026-12-01T22:01:00+00:00',
                                                  to_status={'trial': 1, 'candidate': 1})])
        self.assertEqual(view['events'][2]['changes'], ['notes'])


class PageTests(unittest.TestCase):
    """The console page (#660). Its script's own logic runs in Node where Node is installed."""

    SCRIPT = re.search(r"<script nonce=\"\{\{nonce\}\}\">\s*'use strict';(.*)</script>", admin.CONSOLE_PAGE, re.S).group(1)

    def test_nothing_is_preselected_and_waive_boxes_start_hidden(self):
        self.assertIn("el('option',{value:'',text:'Choose a decision'})", self.SCRIPT)
        self.assertIn("el('select',{name:'decision',required:true}", self.SCRIPT)
        self.assertIn('checksRow.hidden=!on', self.SCRIPT)

    def test_drafts_never_hold_the_confirmation_and_go_at_sign_out(self):
        keep = re.search(r'const keep=.*', self.SCRIPT).group(0)
        self.assertIn('reason:reason.value', keep)
        self.assertNotIn('confirm', keep)
        self.assertIn("dropDrafts();location.replace('/admin')", self.SCRIPT)

    def test_a_late_answer_is_dropped(self):
        self.assertIn('if(current())main.replaceChildren(', self.SCRIPT)

    def test_no_inline_style_or_handler_that_the_policy_would_block(self):
        for page in (admin.CONSOLE_PAGE, admin.SIGN_IN_PAGE):
            self.assertIsNone(re.search(r'\s(style|on[a-z]+)="', page))
            self.assertEqual(page.count('<script'), page.count('<script nonce="{{nonce}}">'))
            self.assertEqual(page.count('<style'), page.count('<style nonce="{{nonce}}">'))

    def test_the_sign_in_page_keeps_its_error_and_its_form(self):
        self.assertIn('{{message}}', admin.SIGN_IN_PAGE)
        self.assertIn('<form method="post" action="/admin/login">', admin.SIGN_IN_PAGE)

    def node(self, start: str, end: str, code: str):
        part = self.SCRIPT[self.SCRIPT.index(start):self.SCRIPT.index(end)]
        script = ("'use strict';const absent=v=>v===null||v===undefined;const unknown=v=>absent(v)?'unknown':v;"
                  + part + code)
        done = subprocess.run([shutil.which('node'), '-'], input=script.encode(), capture_output=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        return json.loads(done.stdout)

    @unittest.skipUnless(shutil.which('node'), 'Node is not installed')
    def test_only_a_definite_refusal_says_the_decision_was_not_sent(self):
        got = self.node('const maybeSent', 'function errors(', '''
const T=(kind,status,message)=>({kind,status,message});
console.log(JSON.stringify([T('restart',0,'x'),T('error',502,'GitHub could not be reached'),T('error',500,'Error 500'),
 T('error',502,'GitHub answered 503'),T('error',502,'GitHub refused the decision inputs'),
 T('error',502,'GitHub could not find the Shop decision workflow for this login'),T('error',409,'no'),T('signin',0,'x')].map(maybeSent)));''')
        self.assertEqual(got, [True, True, True, True, False, False, False, False])

    def test_a_form_stays_locked_while_its_decision_is_sent(self):
        # kept outside the form, because Refresh and tab changes rebuild it
        self.assertIn('if((sends.get(key)||{}).lock)return;', self.SCRIPT)
        self.assertIn('painters.set(key,paint);paint();', self.SCRIPT)

    def test_unread_alerts_are_unknown_not_none(self):
        self.assertIn("if(absent(sh.alerts))return 'unknown'", self.SCRIPT)
        self.assertIn('Whole-run alerts: unknown', self.SCRIPT)

    @unittest.skipUnless(shutil.which('node'), 'Node is not installed')
    def test_an_alert_links_the_repair_agents_diagnosis_of_it(self):
        got = self.node('function alertCell', '// Alerts first', '''
function words(v){return String(v)}function link(href,text){return text+'='+href}
function el(tag,attrs,...kids){return (attrs.text||'')+kids.flat(4).filter(k=>k!==null&&k!==undefined).join('')}
const A=(check,run_id)=>({check,value:'blocked',run_id,url:'a'}),N=(check,run_id,url)=>({check,run_id,url});
console.log(JSON.stringify([alertCell({alerts:null}),alertCell({alerts:[],repair_comments:null}),
 alertCell({alerts:[A('read_status','R1'),A('read_status','R2')],repair_comments:[N('read_status','R2','n2')]}),
 alertCell({alerts:[],repair_comments:[N('row_count','R0','n0')]})]));''')
        self.assertEqual(got, ['unknown', [], ['read_status: blocked Open=a',
                                               'read_status: blocked Open=a · Diagnosis=n2'],
                               ['row_count Diagnosis=n0']])

    @unittest.skipUnless(shutil.which('node'), 'Node is not installed')
    def test_amounts_are_exact_and_unknown_is_never_zero(self):
        got = self.node('const WORDS', 'function when(', "console.log(JSON.stringify([usd('375.327463595'),usd('500'),"
                        "usd('1234567.995'),usd('0.0375'),usd('0'),usd('0.00001'),usd('9007199254740993.10'),usd(null),"
                        "usd('n/a'),num(1845021),num(null),num(0),words('checked_unavailable'),words('a_new_state'),words(null)]))")
        self.assertEqual(got, ['$375.33', '$500.00', '$1,234,568.00', '$0.0375', '$0.00', 'under $0.0001',
                               '$9,007,199,254,740,993.10', 'unknown', 'n/a', '1,845,021', 'unknown', '0',
                               'Not available', 'A new state', 'unknown'])

    @unittest.skipUnless(shutil.which('node'), 'Node is not installed')
    def test_a_restart_an_ended_session_and_githubs_own_refusal_are_told_apart(self):
        got = self.node('class Trouble', 'function errors(', '''
const out=[];const R=(status,json)=>async()=>({status,ok:status<400,json});
const html=async()=>{throw new Error('not json')};
(async()=>{for(const f of [R(502,html),R(503,html),R(504,html),async()=>{throw new TypeError('failed')},R(200,html),
 R(401,html),R(502,async()=>({detail:'GitHub refused'})),R(500,html),R(200,async()=>({a:1}))]){
 globalThis.fetch=f;try{out.push(await api('/x'))}catch(e){out.push([e.kind,e.message])}}
 console.log(JSON.stringify(out));})();''')
        restart = ['restart', 'The site is restarting. Try again in a minute.']
        self.assertEqual(got[:5], [restart] * 5)
        self.assertEqual(got[5][0], 'signin')
        self.assertIn('Sign in again', got[5][1])
        self.assertEqual(got[6:], [['error', 'GitHub refused'], ['error', 'Error 500'], {'a': 1}])


class GitHubCallTests(unittest.TestCase):
    def test_the_token_reader_only_gets_with_the_admins_token(self):
        http = FakeGitHub()
        config = admin.AdminConfig(client_id='Iv1.abc', client_secret=CLIENT_SECRET, logins=frozenset({'a'}),
                                   repo='o/r')
        reader = admin.TokenGitHubReader(admin.GitHubApp(config, http=http), TOKEN)
        self.assertEqual(reader.issues('shop-review'), [])
        self.assertEqual(http.calls, [('GET', 'https://api.github.com/repos/o/r/issues?per_page=100&page=1&'
                                              'labels=shop-review&state=open&sort=created&direction=asc')])

    def test_a_broken_github_answer_is_an_auth_error_not_a_crash(self):
        import http.client
        with mock.patch('urllib.request.urlopen', side_effect=http.client.IncompleteRead(b'')):
            with self.assertRaises(admin.AuthError):
                admin.urllib_http('GET', 'https://api.github.com/user', headers={})

    def test_requests_outside_github_are_refused(self):
        with self.assertRaises(admin.AuthError):
            admin.urllib_http('GET', 'https://evil.example/user', headers={})
        with self.assertRaises(admin.AuthError):
            admin.urllib_http('GET', 'http://api.github.com/user', headers={})


if __name__ == '__main__':
    unittest.main()
