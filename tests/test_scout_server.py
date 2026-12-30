"""The page's server (app/scout/server.py): what it serves, who may ask, its settings and its start-up. Offline: the
conversation service is a fake or never used, and no shop, model, ledger or catalogue is contacted."""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.scout import server
from app.scout.agentic_turns import AgenticTurns
from app.scout.conversation_store import DIR_ENV
from app.scout.server import create_app

from tests.test_scout_conversation_api import idle_service


def basic(password, user='grader'):
    import base64
    return 'Basic ' + base64.b64encode(f'{user}:{password}'.encode('utf-8')).decode('ascii')


class PageCase(unittest.TestCase):
    """The page with a conversation service whose turns are never run."""
    ORIGIN = 'https://demo.example.org'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def client(self, **kwargs):
        app = create_app(conversations=idle_service(self, self.tmp), allowed_hosts=('127.0.0.1:8010',), public_origin=self.ORIGIN,
                         **kwargs)
        return TestClient(app, base_url=self.ORIGIN)


class PageTests(PageCase):
    def test_new_search_starts_with_an_empty_search_box(self):
        # #396: "New search" used to keep the previous request in the box, so the next search had to clear it.
        page = self.client().get('/').text
        handler = next(line for line in page.splitlines() if "b.hasAttribute('data-new')" in line)
        for token in ("$('text').value=''", "grow($('text'))", "$('state').textContent=''", "$('text').focus()"):
            self.assertIn(token, handler)

    def test_page_uses_the_workspace_brand_and_the_listed_price_scope(self):
        page = self.client().get('/').text
        for token in ('--accent:#315ef5', '--bg:#14161b', 'prefers-color-scheme:dark', 'M20 34L44 19L35 43L29 35Z',
                      'Find better tech.</h1>', 'Compare checked prices from Lebanese retailers.',
                      "Prices are the shops' listed prices as shown. We don't check VAT or delivery.</p>"):
            self.assertIn(token, page)
        for retired in ('delivered', 'Pickup', 'pickup', 'delivery fee', 'Batroun', 'id="mode"', 'id="dest"'):
            self.assertNotIn(retired, page)

    def test_the_retired_single_search_routes_are_gone(self):
        client = self.client()
        for path in ('/api/saved', '/api/offers', '/api/runs/scout-x'):
            self.assertEqual(client.get(path).status_code, 404, path)


class AccessTests(PageCase):
    """The hosted page (#331, #396): public origin, passcode and start-up settings."""
    PASSCODE = 'grader-passcode-2026'
    MESSAGE = dict(text='sony headphones', client_id='c1')

    def test_public_origin_is_accepted_and_others_still_refused(self):
        client = self.client()
        self.assertEqual(client.get('/').status_code, 200)
        self.assertEqual(client.post('/api/conversations', json=self.MESSAGE, headers={'origin': self.ORIGIN}).status_code,
                         202)
        for headers in ({'origin': 'http://demo.example.org'}, {'origin': 'https://evil.example'}, {}):
            self.assertEqual(client.post('/api/conversations', json=self.MESSAGE, headers=headers).status_code, 403)
        # DNS rebinding: a page served under another host name is refused before anything runs.
        self.assertEqual(client.get('/', headers={'host': 'attacker.example'}).status_code, 403)

    def test_passcode_is_required_on_every_route(self):
        client = self.client(passcode=self.PASSCODE)
        for path in ('/', '/api/conversations', '/api/health'):
            refused = client.get(path)
            self.assertEqual(refused.status_code, 401, path)
            self.assertTrue(refused.headers['www-authenticate'].startswith('Basic '))
        for wrong in (basic('wrong-passcode-123'), 'Bearer ' + self.PASSCODE, 'Basic not-base64!'):
            self.assertEqual(client.get('/', headers={'authorization': wrong}).status_code, 401)
        self.assertEqual(client.post('/api/conversations', json=self.MESSAGE, headers={'origin': self.ORIGIN}).status_code,
                         401)
        auth = {'authorization': basic(self.PASSCODE)}
        self.assertEqual(client.get('/api/conversations', headers=auth).json(), [])   # nothing was started
        self.assertEqual(client.get('/', headers=auth).status_code, 200)

    def test_settings_keep_the_local_demo_and_refuse_an_open_public_server(self):
        local = server.settings({})
        self.assertEqual((local['host'], local['port'], local['passcode'], local['public_origin']),
                         ('127.0.0.1', 8010, None, None))
        self.assertFalse(local['refresh_catalog'])
        public = {'TECHSCOUT_DEMO_BIND': '0.0.0.0', 'PORT': '8080'}
        with self.assertRaises(SystemExit):
            server.settings(public)   # no passcode
        with self.assertRaises(SystemExit):
            server.settings(dict(public, TECHSCOUT_DEMO_PASSCODE=self.PASSCODE))   # no public origin
        with self.assertRaises(SystemExit):
            server.settings(dict(public, TECHSCOUT_DEMO_PASSCODE='short', TECHSCOUT_DEMO_ORIGIN=self.ORIGIN))
        hosted = server.settings(dict(public, TECHSCOUT_DEMO_PASSCODE=self.PASSCODE,
                                      TECHSCOUT_DEMO_ORIGIN=self.ORIGIN + '/', TECHSCOUT_CATALOG_URL='postgresql://x'))
        self.assertEqual((hosted['host'], hosted['port'], hosted['public_origin']), ('0.0.0.0', 8080, self.ORIGIN))
        self.assertTrue(hosted['refresh_catalog'])
        for bad in ('demo.example.org', 'https://a.example/path', 'https://user@a.example', 'ftp://a.example'):
            with self.assertRaises(ValueError, msg=bad):
                server.public_origin_parts(bad)

    def test_inference_secret_is_written_to_a_runtime_file(self):
        environ = {}
        self.assertIsNone(server.write_inference(environ, self.tmp))
        environ = {'TECHSCOUT_INFERENCE_JSON': '{"route": "example/model"}'}
        path = server.write_inference(environ, self.tmp)
        self.assertEqual(json.loads(path.read_text(encoding='utf-8')), {'route': 'example/model'})
        self.assertEqual(environ['TECHSCOUT_INFERENCE_CONFIG'], str(path))
        with self.assertRaises(ValueError):
            server.write_inference({'TECHSCOUT_INFERENCE_JSON': 'not json'}, self.tmp)


class MemoryStatusTests(unittest.TestCase):
    """The team console's server status names the container's memory, so memory during a search can be read on the
    server without AWS access (#593 task 6.3)."""

    def folder(self, files):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, text in files.items():
            path = Path(tmp.name) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='ascii')
        return Path(tmp.name)

    def test_the_containers_own_counters_in_megabytes(self):
        from app.scout.server import memory_status
        mb = 2**20
        v2 = self.folder({'memory.current': f'{405 * mb}\n', 'memory.peak': f'{916 * mb}\n',
                          'memory.max': f'{1500 * mb}\n'})
        self.assertEqual(memory_status(v2), dict(now_mb=405, peak_mb=916, limit_mb=1500))
        v1 = self.folder({'memory/memory.usage_in_bytes': str(300 * mb), 'memory/memory.max_usage_in_bytes':
                          str(700 * mb), 'memory/memory.limit_in_bytes': str(2**62)})
        self.assertEqual(memory_status(v1), dict(now_mb=300, peak_mb=700, limit_mb=None))   # no cap
        uncapped = self.folder({'memory.current': str(10 * mb), 'memory.max': 'max\n'})
        self.assertEqual(memory_status(uncapped), dict(now_mb=10, peak_mb=None, limit_mb=None))

    def test_a_laptop_has_no_such_counters(self):
        from app.scout.server import memory_status
        self.assertIsNone(memory_status(self.folder({})))


class WarmShops:
    """Stands in for ShopSearch at start-up: counts warm-ups and catalogue checks; a warm-up can be held open."""
    warms, checks, hold = 0, 0, None

    def __init__(self, web, shops=None, *, weights=None, **kwargs):
        self.web, self.weights = web, weights

    def warm(self):
        type(self).warms += 1
        if type(self).hold is not None:
            type(self).hold.wait(5)
        self.weights = 'weights'
        return 1

    def ensure_snapshot(self):
        type(self).checks += 1
        return dict(action='kept')


class WarmUpTests(unittest.TestCase):
    """#658: the first message after a restart took 142 s while its search took 51 s, because the search loaded every
    shop index beside the start-up doing the same. The start-up warms for it, in the background, and a search that
    arrives meanwhile waits for that one warm-up."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        WarmShops.warms, WarmShops.checks, WarmShops.hold = 0, 0, threading.Event()
        self.addCleanup(WarmShops.hold.set)
        for target, value in (('app.scout.server.ShopSearch', WarmShops), ('app.scout.server.SafeWeb', object)):
            self.enterContext(mock.patch(target, value))
        self.enterContext(mock.patch.dict(os.environ, {DIR_ENV: str(Path(tmp.name) / 'conversations')}))

    def app(self, **kwargs):
        app = create_app(allowed_hosts=('testserver',), **kwargs)
        self.addCleanup(app.state.conversations.close, 2)
        self.assertIsInstance(app.state.conversations.runner, AgenticTurns)
        return app

    def first_search(self, app):
        """What the first turn does before it searches: check the catalogue, then take a reader and a search."""
        runner = app.state.conversations.runner
        if runner.refresh is not None:
            runner.refresh()
        return runner.shop_access()[1]

    def test_the_start_up_warms_up_and_the_first_search_does_not_load_the_indexes(self):
        for kwargs in (dict(), dict(refresh_catalog=True, catalog_factory=lambda: WarmShops(None))):
            with self.subTest(kwargs=sorted(kwargs)):
                WarmShops.warms = 0
                WarmShops.hold.set()
                app = self.app(**kwargs)
                self.assertTrue(app.state.warmed.wait(5))
                self.assertEqual(self.first_search(app).weights, 'weights')
                self.assertEqual((WarmShops.warms, app.state.server_state['warm_inline']), (1, 0))

    def test_a_first_search_during_the_warm_up_waits_for_it(self):
        app = self.app(refresh_catalog=True, catalog_factory=lambda: WarmShops(None))
        for _ in range(200):   # the start-up job is inside its warm-up, which is held open
            if WarmShops.warms:
                break
            time.sleep(0.01)
        self.assertEqual(WarmShops.warms, 1)
        done = []
        t = threading.Thread(target=lambda: done.append(self.first_search(app)))
        t.start()
        time.sleep(0.2)
        self.assertEqual(done, [])   # waiting for the start-up warm-up, not loading its own
        WarmShops.hold.set()
        t.join(5)
        self.assertEqual([s.weights for s in done], ['weights'])
        self.assertEqual((WarmShops.warms, app.state.server_state['warm_inline']), (1, 0))
        self.assertEqual(WarmShops.checks, 2)   # the start-up check, then the one before the search

    def test_no_catalogue_check_without_a_catalogue_store(self):
        WarmShops.hold.set()
        app = self.app(catalog_factory=lambda: WarmShops(None))
        self.assertTrue(app.state.warmed.wait(5))
        self.first_search(app)
        self.assertEqual(WarmShops.checks, 0)


if __name__ == '__main__':
    unittest.main()
