"""Offline tests for the passcode sign-in (app/scout/login.py, #628 item 1). Made-up passcodes; no network."""
import base64
import html
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from app.scout import login
from app.scout.conversation_api import ConversationService
from app.scout.conversation_store import ConversationStore
from app.scout.login import Attempts, Gate, MAX_FAILED
from app.scout.server import create_app, settings
from tests.test_admin_console import ConsoleCase

PASSCODE = 'made-up-passcode-1'
ORIGIN = 'https://demo.example.org'
BROWSER = {'accept': 'text/html', 'sec-fetch-site': 'none', 'sec-fetch-mode': 'navigate', 'sec-fetch-dest': 'document'}
FETCH = {'accept': '*/*', 'sec-fetch-site': 'same-origin', 'sec-fetch-mode': 'cors'}


def basic(password):
    return {'authorization': 'Basic ' + base64.b64encode(f'x:{password}'.encode()).decode()}


class LoginCase(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def client(self, passcode=PASSCODE, origin=ORIGIN, **kwargs):
        app = create_app(budget_factory=None, team_budget_factory=None, runs_dir=self.root / 'runs',
                         allowed_hosts=('127.0.0.1:8010',), public_origin=origin, passcode=passcode, **kwargs)
        return TestClient(app, base_url=origin or 'http://127.0.0.1:8010', follow_redirects=False)

    def sign_in(self, client, passcode=PASSCODE, **headers):
        return client.post('/login', data={'passcode': passcode}, headers={**BROWSER, 'origin': ORIGIN, **headers})


class PageTests(LoginCase):
    def test_a_browser_gets_the_login_page_and_never_the_browser_box(self):
        for path in ('/', '/admin', '/login', '/anything'):
            r = self.client().get(path, headers=BROWSER)
            self.assertEqual(r.status_code, 401, path)
            self.assertNotIn('www-authenticate', r.headers)
            self.assertIn('name="passcode"', r.text)
            self.assertEqual(r.headers['cache-control'], 'no-store')
        self.assertNotIn('username', r.text.lower())
        self.assertEqual(r.text.count('<input'), 1)

    def test_page_fetches_get_json_without_the_header_and_scripts_get_the_challenge(self):
        client = self.client()
        r = client.get('/api/saved', headers=FETCH)
        self.assertEqual((r.status_code, r.json()), (401, {'detail': 'passcode required'}))
        self.assertNotIn('www-authenticate', r.headers)
        r = client.get('/api/saved', headers={'accept': 'text/html'})   # an API path is never the page
        self.assertEqual(r.json(), {'detail': 'passcode required'})
        for path in ('/', '/api/saved'):
            r = client.get(path)   # curl and the checks
            self.assertEqual(r.status_code, 401)
            self.assertTrue(r.headers['www-authenticate'].startswith('Basic '))

    def test_head_and_the_deploy_checks_still_see_401(self):
        self.assertEqual(self.client().head('/').status_code, 401)
        self.assertEqual(self.client().get('/', headers={'user-agent': 'curl/8', 'accept': '*/*'}).status_code, 401)

    def test_the_page_runs_only_its_own_script(self):
        r = self.client().get('/', headers=BROWSER)
        csp = r.headers['content-security-policy']
        self.assertIn("default-src 'none'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertNotIn('unsafe-inline', csp.split('script-src')[1])
        self.assertEqual(re.findall(r'<script>(.*?)</script>', r.text, re.S), [login.SCRIPT])
        self.assertNotIn('{{', r.text)
        self.assertNotIn('\r', login.SCRIPT)   # the hash in the policy is of these exact bytes

    def test_the_error_is_announced_and_the_field_is_labelled(self):
        r = self.sign_in(self.client(), 'wrong')
        self.assertEqual(r.status_code, 401)
        self.assertIn('role="alert">That passcode isn&#x27;t right. Try again.', r.text)
        self.assertIn('aria-invalid="true"', r.text)
        self.assertIn('<label for="p">Passcode</label>', r.text)
        self.assertNotIn('value=', r.text)   # what was typed never comes back
        self.assertIn('Enter the passcode.', self.sign_in(self.client(), '').text)

    def test_without_a_passcode_there_is_no_login(self):
        client = self.client(passcode=None)
        self.assertEqual(client.get('/', headers=BROWSER).status_code, 200)
        self.assertEqual(client.get('/login', headers=BROWSER).status_code, 404)


class CookieTests(LoginCase):
    def test_signing_in_sets_a_strict_cookie_and_goes_home(self):
        client = self.client()
        r = self.sign_in(client)
        self.assertEqual((r.status_code, r.headers['location']), (303, '/'))
        cookie = r.headers['set-cookie']
        for part in ('__Host-ts_login=', 'HttpOnly', 'Secure', 'SameSite=strict', 'Path=/', 'Max-Age=604800'):
            self.assertIn(part, cookie)
        self.assertNotIn('Domain', cookie)
        self.assertNotIn(PASSCODE, cookie)
        self.assertNotIn(base64.b64encode(PASSCODE.encode()).decode(), cookie)
        self.assertEqual(client.get('/', headers=BROWSER).status_code, 200)
        self.assertEqual(client.get('/api/saved', headers=FETCH).status_code, 200)
        self.assertEqual(client.get('/login', headers=BROWSER).headers['location'], '/')

    def test_the_redirect_is_always_home(self):
        r = self.client().post('/login?next=https://evil.example', headers={**BROWSER, 'origin': ORIGIN},
                               data={'passcode': PASSCODE, 'next': '//evil.example'})
        self.assertEqual(r.headers['location'], '/')

    def test_a_cookie_expires_and_is_bound_to_the_passcode(self):
        now = [1_800_000_000]
        gate = Gate(PASSCODE, origins={ORIGIN}, hosted=True, clock=lambda: now[0])
        token = gate.token()
        self.assertTrue(gate.valid(token))
        self.assertTrue(Gate(PASSCODE, origins=set(), hosted=True, clock=lambda: now[0]).valid(token))   # a restart keeps it
        self.assertFalse(Gate('another-passcode-2', origins=set(), hosted=True, clock=lambda: now[0]).valid(token))
        now[0] += login.DAYS * 86400
        self.assertFalse(gate.valid(token))

    def test_forged_cookies_are_refused(self):
        gate = Gate(PASSCODE, origins=set(), hosted=True)
        expires, nonce, mac = gate.token().split('.')
        for bad in (None, '', 'x', '..', f'{int(expires) + 9}.{nonce}.{mac}', f'{expires}.{"0" * 32}.{mac}',
                    f'{expires}.{nonce}.{"0" * 64}', f'{expires}.{nonce}.{mac}\n', f'{expires}.{nonce}.{mac.upper()}x', '٣.' + nonce + '.' + mac):
            self.assertFalse(gate.valid(bad), bad)

    def test_a_changed_passcode_signs_everyone_out(self):
        cookie = self.sign_in(self.client()).cookies['__Host-ts_login']
        other = self.client(passcode='a-new-made-up-passcode')
        self.assertEqual(other.get('/', headers={**BROWSER, 'cookie': f'__Host-ts_login={cookie}'}).status_code, 401)

    def test_on_loopback_without_an_origin_the_cookie_still_works(self):
        client = self.client(origin=None)
        r = client.post('/login', data={'passcode': PASSCODE}, headers={'origin': 'http://127.0.0.1:8010'})
        self.assertEqual(r.status_code, 303)
        self.assertNotIn('Secure', r.headers['set-cookie'])
        self.assertEqual(client.get('/', headers=BROWSER).status_code, 200)


class LogOutTests(LoginCase):
    def test_logging_out_removes_the_cookie_and_the_login_page_is_back(self):
        client = self.client()
        self.sign_in(client)
        r = client.post('/logout', headers={**BROWSER, 'origin': ORIGIN})
        self.assertEqual((r.status_code, r.headers['location']), (303, '/'))
        for part in ('__Host-ts_login=', 'Max-Age=0', 'HttpOnly', 'Secure', 'SameSite=strict', 'Path=/'):
            self.assertIn(part, r.headers['set-cookie'])
        self.assertIn('name="passcode"', client.get('/', headers=BROWSER).text)
        self.assertEqual(client.get('/api/saved', headers=FETCH).status_code, 401)
        self.assertEqual(self.sign_in(client).status_code, 303)   # and in again

    def test_another_site_cannot_log_a_visitor_out(self):
        client = self.client()
        self.sign_in(client)
        for headers in ({'origin': 'https://evil.example'}, {'origin': 'null'}, {}):
            self.assertEqual(client.post('/logout', headers=headers).status_code, 403)
        self.assertNotEqual(client.get('/logout', headers=BROWSER).status_code, 303)   # a link or an image does nothing
        self.assertEqual(client.get('/', headers=BROWSER).status_code, 200)

    def test_the_page_learns_whether_there_is_something_to_log_out_of(self):
        client = self.client()
        self.assertEqual(client.get('/login', headers=FETCH).status_code, 401)
        self.assertEqual(client.get('/login', headers=basic(PASSCODE)).status_code, 204)   # Basic cannot be given up here
        self.sign_in(client)
        self.assertEqual(client.get('/login', headers=FETCH).status_code, 303)
        self.assertEqual(self.client(passcode=None).get('/login', headers=FETCH).status_code, 404)

    def test_the_button_is_hidden_until_then_and_has_a_name(self):
        from app.scout.page import PAGE
        self.assertIn('<form method="post" action="/logout" id="log-out" hidden><button class="icon-btn" aria-label="Log out"', PAGE)


class RefusalTests(LoginCase):
    def test_the_login_takes_only_this_sites_own_form(self):
        client = self.client()
        for headers in ({'origin': 'https://evil.example'}, {'origin': 'null'}, {}, {'sec-fetch-site': 'cross-site'}):
            r = client.post('/login', data={'passcode': PASSCODE}, headers=headers)
            self.assertEqual(r.status_code, 403, headers)
            self.assertNotIn('set-cookie', r.headers)
        self.assertEqual(client.post('/login', data={'passcode': PASSCODE}, headers={'sec-fetch-site': 'same-origin'}).status_code, 303)
        self.assertEqual(client.post('/login', data={'passcode': PASSCODE}, headers={'origin': ORIGIN, 'host': 'evil.example'}).status_code, 403)

    def test_signed_in_posts_still_need_the_same_origin(self):
        client = self.client()
        self.sign_in(client)
        self.assertEqual(client.post('/api/runs', json={'text': 'phone'}, headers={'origin': 'https://evil.example'}).status_code, 403)

    def test_odd_bodies_never_sign_in_or_break(self):
        for body in (b'x' * 5000, b'\xff\xfe', b'passcode=%FF', b'&'.join([b'a=1'] * 50), b'{}', b''):
            r = self.client().post('/login', content=body, headers={'origin': ORIGIN})
            self.assertIn(r.status_code, (401, 413))
            self.assertNotIn('set-cookie', r.headers)

    def test_basic_still_works_for_scripts(self):
        client = self.client()
        self.assertEqual(client.get('/api/saved', headers=basic(PASSCODE)).status_code, 200)
        for bad in (basic('wrong'), {'authorization': 'Bearer ' + PASSCODE}, {'authorization': 'Basic not-base64!'}, {'authorization': 'Basic'}):
            self.assertEqual(client.get('/api/saved', headers=bad).status_code, 401)

    def test_the_server_still_refuses_to_start_in_the_open(self):
        public = {'TECHSCOUT_DEMO_BIND': '0.0.0.0', 'TECHSCOUT_DEMO_ORIGIN': ORIGIN}
        with self.assertRaises(SystemExit):
            settings(public)
        with self.assertRaises(SystemExit):
            settings({**public, 'TECHSCOUT_DEMO_PASSCODE': 'short'})


class AttemptTests(LoginCase):
    def test_one_address_is_limited_and_others_are_not(self):
        client = self.client()
        for _ in range(MAX_FAILED):
            self.assertEqual(self.sign_in(client, 'wrong', **{'x-forwarded-for': '203.0.113.5'}).status_code, 401)
        r = self.sign_in(client, **{'x-forwarded-for': '203.0.113.5'})
        self.assertEqual((r.status_code, r.headers['retry-after']), (429, '600'))
        self.assertIn('Too many tries', r.text)
        self.assertNotIn('set-cookie', r.headers)
        self.assertEqual(client.get('/api/saved', headers={**basic(PASSCODE), 'x-forwarded-for': '203.0.113.5'}).status_code, 429)
        self.assertEqual(client.get('/', headers={**BROWSER, 'x-forwarded-for': '203.0.113.5'}).status_code, 401)   # the page still loads
        ok = self.sign_in(client, **{'x-forwarded-for': '203.0.113.6'})
        self.assertEqual(ok.status_code, 303)
        # Already signed in: the same address goes on.
        self.assertEqual(client.get('/', headers={**BROWSER, 'x-forwarded-for': '203.0.113.5'}).status_code, 200)

    def test_only_the_address_our_proxy_wrote_counts(self):
        client = self.client()
        for i in range(MAX_FAILED):
            self.sign_in(client, 'wrong', **{'x-forwarded-for': f'198.51.100.{i}, 203.0.113.5'})
        self.assertEqual(self.sign_in(client, **{'x-forwarded-for': '198.51.100.99, 203.0.113.5'}).status_code, 429)

    def test_basic_and_the_form_share_one_count(self):
        client = self.client()
        for _ in range(MAX_FAILED):
            client.get('/api/saved', headers=basic('wrong'))
        self.assertEqual(self.sign_in(client).status_code, 429)

    def test_an_ipv6_network_is_one_visitor(self):
        client = self.client()
        for i in range(MAX_FAILED):
            self.sign_in(client, 'wrong', **{'x-forwarded-for': f'2001:db8::{i + 1}'})
        self.assertEqual(self.sign_in(client, **{'x-forwarded-for': '2001:db8::ffff'}).status_code, 429)
        self.assertEqual(self.sign_in(client, **{'x-forwarded-for': '2001:db8:0:1::1'}).status_code, 303)

    def test_tries_come_back_with_time_and_memory_is_bounded(self):
        now = [0.0]
        attempts = Attempts(lambda: now[0])
        for _ in range(MAX_FAILED):
            attempts.failed('a')
        self.assertTrue(attempts.blocked('a'))
        self.assertFalse(attempts.blocked('b'))
        now[0] = login.FAILED_SECONDS + 1
        self.assertFalse(attempts.blocked('a'))
        for i in range(login.MAX_ADDRESSES + 50):
            attempts.failed(str(i))
        self.assertEqual(len(attempts._failed), login.MAX_ADDRESSES)


class LinkTests(LoginCase):
    CROSS = {**BROWSER, 'sec-fetch-site': 'cross-site'}

    def test_a_link_from_another_site_opens_the_same_address_again(self):
        client = self.client()
        r = client.get('/admin/callback?code=a%26b&state="x', headers=self.CROSS)
        self.assertEqual(r.status_code, 401)
        self.assertIn('content="0;url=/admin/callback?code=a%26b&amp;state=', r.text)
        self.assertNotIn('"x', r.text)
        self.assertNotIn('name="passcode"', r.text)
        # The second request comes from this site, so it ends at the login page: never a loop.
        self.assertIn('name="passcode"', client.get('/', headers={**BROWSER, 'sec-fetch-site': 'same-origin'}).text)

    def test_it_never_leaves_this_site(self):
        for path in ('//evil.example/x', '/%5Cevil.example', '///evil.example'):
            r = self.client().get(ORIGIN + path, headers=self.CROSS)
            target = re.search(r'url=([^"]*)"', r.text)[1]
            self.assertRegex(target, r'^/[^/\\]', path)

    def test_only_page_openings_do_this(self):
        r = self.client().get('/api/saved', headers={**self.CROSS, 'accept': 'application/json'})
        self.assertEqual(r.json(), {'detail': 'passcode required'})


class ChatTests(LoginCase):
    def test_the_chat_works_with_the_cookie_and_not_without(self):
        service = ConversationService(ConversationStore(self.root / 'conversations'))
        self.addCleanup(service.close, 2)
        client = self.client(conversations=service)
        body, same = {'text': 'a laptop', 'client_id': 'c1'}, {**FETCH, 'origin': ORIGIN}
        self.assertEqual(client.post('/api/conversations', json=body, headers=same).status_code, 401)
        self.sign_in(client)
        made = client.post('/api/conversations', json=body, headers=same)
        self.assertEqual(made.status_code, 202)
        path, key = f"/api/conversations/{made.json()['conversation']}", {'x-conversation-key': made.json()['key']}
        for _ in range(3):   # the page polls the state for its events
            state = client.get(path + '?after=0', headers={**FETCH, **key})
            self.assertEqual(state.status_code, 200)
        self.assertTrue(state.json()['can_write'])
        client.cookies.clear()
        self.assertEqual(client.get(path, headers=FETCH).status_code, 401)


class ConsoleTests(ConsoleCase):
    def test_the_console_signs_in_behind_the_cookie(self):
        client = self.app(passcode=PASSCODE)
        self.assertIn('name="passcode"', client.get('/admin', headers=BROWSER).text)
        signed = client.post('/login', data={'passcode': PASSCODE}, headers={'origin': 'http://testserver'}, follow_redirects=False)
        self.assertEqual(signed.status_code, 303, signed.text)
        page = client.get('/admin', headers=BROWSER)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn('name="passcode"', page.text)
        self.assertEqual(client.get('/admin/api/me', headers=FETCH).json()['detail'], 'Sign in again.')   # GitHub is still needed
        self.assertEqual(self.sign_in(client).status_code, 200)   # the whole GitHub sign-in (fake), behind the cookie
        self.assertEqual(client.get('/admin/api/me', headers=FETCH).status_code, 200)

    def test_githubs_return_without_the_strict_cookie_is_opened_again_and_then_works(self):
        client = self.app(passcode=PASSCODE)
        client.post('/login', data={'passcode': PASSCODE}, headers={'origin': 'http://testserver'}, follow_redirects=False)
        held = client.cookies.get('ts_login')
        start = client.post('/admin/login', headers={'Origin': 'http://testserver'}, follow_redirects=False)
        state = parse_qs(urlsplit(start.headers['location']).query)['state'][0]
        client.cookies.delete('ts_login')   # a cross-site navigation does not carry it; the flow cookie (Lax) it does
        back = client.get('/admin/callback', params={'code': 'good', 'state': state},
                          headers={**BROWSER, 'sec-fetch-site': 'cross-site'})
        target = html.unescape(re.search(r'url=([^"]*)"', back.text)[1])
        client.cookies.set('ts_login', held)
        self.assertEqual(client.get(target, headers={**BROWSER, 'sec-fetch-site': 'same-origin'}).status_code, 200)
        self.assertEqual(client.get('/admin/api/me', headers=FETCH).status_code, 200)


if __name__ == '__main__':
    unittest.main()
