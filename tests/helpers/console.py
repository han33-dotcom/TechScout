"""The team console, signed in with a fake GitHub."""
import base64
import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from app.web import admin
from app.web.server import create_app

from tests.helpers.chat import idle_service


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
