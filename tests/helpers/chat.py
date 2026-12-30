"""The page's conversation API with a scripted runner."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest

from fastapi.testclient import TestClient

from app.web import chat as api
from app.web.chat_store import ConversationStore
from app.web.server import create_app


SAME = {'origin': 'http://testserver'}

T0 = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


class Step:
    """What the fake runner does for one turn."""

    def __init__(self, *, spend='0.01', shop_requests=0, gate=None, error=None, output=None, offers=None, text=None):
        self.spend, self.shop_requests, self.gate, self.error = spend, shop_requests, gate, error
        self.output, self.offers, self.text = output, offers or {}, text
        self.saw_cancel = self.allowance = None
        self.ran = threading.Event()
        self.started = threading.Event()

    def run(self, turn, cancelled):
        self.started.set()
        while self.gate is not None and not self.gate.is_set() and not cancelled():
            time.sleep(0.005)
        self.saw_cancel = cancelled()
        self.ran.set()
        if self.error is not None:
            raise self.error
        if self.output is not None:
            return self.output
        return dict(messages=[dict(kind='answer', text=self.text or f"reply to turn {turn['n']}")],
                    offers=self.offers, spend_usd=self.spend, shop_requests=self.shop_requests)


class FakeRunner:
    """Takes the next Step for each turn (a default one when none is left) and records what it was given."""

    def __init__(self, steps=()):
        self.steps, self.seen = list(steps), []
        self.lock = threading.Lock()

    def add(self, *steps):
        with self.lock:
            self.steps.extend(steps)
        return steps[0] if len(steps) == 1 else steps

    def run(self, conversation, turn, cancelled, allowance_usd):
        with self.lock:
            self.seen.append((conversation, turn))
            step = self.steps.pop(0) if self.steps else Step()
        step.allowance = allowance_usd
        return step.run(turn, cancelled)


def idle_service(test: unittest.TestCase, folder: Path) -> api.ConversationService:
    """A conversation service for tests of the rest of the page: nothing is ever asked of it, no real folder is used."""
    service = api.ConversationService(ConversationStore(folder / 'conversations'), FakeRunner())
    test.addCleanup(service.close, 2)
    return service


class ApiCase(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.clock = Clock()
        self.gates = []
        self.runner = FakeRunner()
        self.service = self.make_service()
        self.client = self.make_client(self.service)

    def tearDown(self):
        for g in self.gates:
            g.set()

    def gate(self):
        g = threading.Event()
        self.gates.append(g)
        return g

    def make_service(self, runner=None):
        store = ConversationStore(self.root / 'conversations', clock=self.clock)
        service = api.ConversationService(store, runner or self.runner)
        self.addCleanup(service.close, 2)
        return service

    def make_client(self, service, **kwargs):
        app = create_app(allowed_hosts=('testserver',), conversations=service, **kwargs)
        return TestClient(app)

    # -- helpers ------------------------------------------------------------------------------------------------------
    def start(self, text='I want a laptop under $1000', client_id='c1', client=None):
        r = (client or self.client).post('/api/conversations', json=dict(text=text, client_id=client_id),
                                         headers=SAME)
        self.assertEqual(r.status_code, 202, r.text)
        body = r.json()
        return body['conversation'], body['key']

    def state(self, cid, key=None):
        headers = {api.KEY_HEADER: key} if key else {}
        r = self.client.get(f'/api/conversations/{cid}', headers=headers)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def wait(self, cid, key=None, until=lambda s: s['status'] not in ('queued', 'running'), timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            s = self.state(cid, key)
            if until(s):
                return s
            time.sleep(0.01)
        raise AssertionError(f'conversation {cid} did not reach the state: {self.state(cid, key)}')

    def send(self, cid, key, text=None, *, client_id=None, expects=None, status=202):
        if expects is None:
            expects = self.state(cid, key)['version']
        body = dict(client_id=client_id or f'm{time.time_ns()}', expects=expects)
        if text is not None:
            body['text'] = text
        r = self.client.post(f'/api/conversations/{cid}/messages', json=body,
                             headers={**SAME, **({api.KEY_HEADER: key} if key else {})})
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def stop(self, cid, key, turn, status=200):
        r = self.client.post(f'/api/conversations/{cid}/stop', json=dict(turn=turn),
                             headers={**SAME, api.KEY_HEADER: key})
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def stored(self, cid):
        return self.service.store.get(cid)

    def until(self, condition, timeout=10):
        deadline = time.time() + timeout
        while not condition():
            if time.time() > deadline:
                raise AssertionError('condition not reached')
            time.sleep(0.005)
