"""The conversation API, its limits and lanes (#584, tasks 2.2a, 2.2b and 2.3). Offline: a temporary folder, fake turn
runners and FastAPI's TestClient. No model, shop or database is called."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.scout import conversation_api as api
from app.scout.conversation_store import ConversationStore, StoreError, key_hash
from app.scout.server import create_app

SAME = {'origin': 'http://testserver'}
T0 = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


class Step:
    """What the fake runner does for one turn."""

    def __init__(self, lane='quick', *, spend='0.01', prepare_spend=None, shop_requests=0, emits=(),
                 gate=None, prepare_gate=None, run_error=None, prepare_error=None, output=None,
                 offers=None, notice=None, text=None):
        self.lane, self.spend, self.prepare_spend = lane, spend, prepare_spend
        self.shop_requests, self.emits, self.gate, self.prepare_gate = shop_requests, emits, gate, prepare_gate
        self.run_error, self.prepare_error, self.output = run_error, prepare_error, output
        self.offers, self.notice, self.text = offers or {}, notice, text
        self.saw_cancel = None
        self.ran = threading.Event()
        self.started = threading.Event()


class FakePrepared:
    def __init__(self, step, conversation, turn):
        self.step, self.conversation, self.turn = step, conversation, turn
        self.lane = step.lane
        if step.prepare_spend is not None:
            self.spend_usd = step.prepare_spend

    def run(self, emit, cancelled):
        s = self.step
        s.started.set()
        for e in s.emits:
            emit(e)
        if s.gate is not None:
            while not s.gate.is_set() and not cancelled():
                time.sleep(0.005)
        s.saw_cancel = cancelled()
        s.ran.set()
        if s.run_error is not None:
            raise s.run_error
        if s.output is not None:
            return s.output
        return dict(messages=[dict(kind='answer', text=s.text or f"reply to turn {self.turn['n']}")],
                    offers=s.offers, spend_usd=s.spend, shop_requests=s.shop_requests,
                    notice=s.notice)


class FakeRunner:
    """Takes the next Step for each turn (a default quick step when none is left) and records what it was given."""

    def __init__(self, steps=()):
        self.steps = list(steps)
        self.seen, self.prepared = [], []
        self.lock = threading.Lock()

    def add(self, *steps):
        with self.lock:
            self.steps.extend(steps)
        return steps[0] if len(steps) == 1 else steps

    def prepare(self, conversation, turn):
        with self.lock:
            self.seen.append((conversation, turn))
            step = self.steps.pop(0) if self.steps else Step()
        if step.prepare_gate is not None:
            step.prepare_gate.wait(10)
        if step.prepare_error is not None:
            raise step.prepare_error
        prepared = FakePrepared(step, conversation, turn)
        self.prepared.append(prepared)
        return prepared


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

    def state(self, cid, key=None, after=0):
        headers = {api.KEY_HEADER: key} if key else {}
        r = self.client.get(f'/api/conversations/{cid}', params=dict(after=after), headers=headers)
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


class CreateAndReadTests(ApiCase):
    def test_create_answers_202_with_the_conversation_key_and_turn(self):
        r = self.client.post('/api/conversations', json=dict(text='  I want a laptop  ', client_id='c1'),
                             headers=SAME)
        self.assertEqual(r.status_code, 202)
        body = r.json()
        self.assertEqual(set(body), {'conversation', 'key', 'turn'})
        self.assertRegex(body['conversation'], r'^[0-9a-f]{32}$')
        self.assertEqual(body['turn'], 1)
        s = self.wait(body['conversation'], body['key'])
        self.assertEqual(s['messages'][0], dict(turn=1, role='buyer', text='I want a laptop', at='2026-12-03T09:00:00Z'))
        self.assertEqual((s['messages'][1]['role'], s['messages'][1]['text']), ('scout', 'reply to turn 1'))
        self.assertEqual(self.runner.seen[0][1], dict(n=1, text='I want a laptop'))

    def test_state_has_exactly_what_the_page_draws(self):
        cid, key = self.start()
        s = self.wait(cid, key)
        self.assertEqual(set(s), {'id', 'version', 'status', 'can_write', 'turn', 'messages', 'offers',
                                  'progress', 'limits', 'error', 'language'})
        self.assertEqual((s['id'], s['status'], s['can_write'], s['turn'], s['error'], s['language']),
                         (cid, 'idle', True, 1, None, 'en'))
        self.assertEqual(set(s['progress']), {'kind', 'queue', 'events', 'last'})
        self.assertEqual(s['limits'], dict(messages_left=29, shop_requests_left=600,
                                           spend_left_usd='1.49', reached=None, start_new=True))

    def test_the_state_names_the_conversations_language(self):
        cid, key = self.start('baddi Samsung Galaxy S25 256GB')
        self.assertEqual(self.wait(cid, key)['language'], 'arabizi')
        self.send(cid, key, 'tayeb')                       # a short reply keeps it
        self.assertEqual(self.wait(cid, key)['language'], 'arabizi')
        self.send(cid, key, 'show me the cheaper one please')
        self.assertEqual(self.wait(cid, key)['language'], 'en')
        self.assertEqual(self.stored(cid).language, 'en')

    def test_only_the_key_hash_is_stored_and_reading_needs_no_key(self):
        cid, key = self.start()
        self.wait(cid, key)
        raw = (self.root / 'conversations' / f'{cid}.json').read_text(encoding='utf-8')
        self.assertNotIn(key, raw)
        self.assertIn(key_hash(key), raw)
        self.assertFalse(self.state(cid)['can_write'])
        self.assertFalse(self.state(cid, 'not-the-key')['can_write'])
        self.assertTrue(self.state(cid, key)['can_write'])

    def test_recent_lists_conversations_newest_first(self):
        a, ka = self.start('a phone under $500', 'c1')
        self.wait(a, ka)
        self.clock.t = T0 + timedelta(minutes=1)
        b, kb = self.start('a monitor for work', 'c2')
        self.wait(b, kb)
        rows = self.client.get('/api/conversations').json()
        self.assertEqual([r['id'] for r in rows], [b, a])
        self.assertEqual(rows[0]['first'], 'a monitor for work')
        self.assertNotIn('key_hash', json.dumps(rows))

    def test_unknown_or_malformed_ids_are_404_never_500(self):
        cid, key = self.start()
        self.wait(cid, key)
        for bad in ('0' * 32, 'nothex' * 6, '..%2F..%2Fsecrets', cid.upper(), cid + 'a', 'a'):
            self.assertEqual(self.client.get(f'/api/conversations/{bad}').status_code, 404, bad)
            r = self.client.post(f'/api/conversations/{bad}/messages', headers={**SAME, api.KEY_HEADER: key},
                                 json=dict(client_id='x', expects=1, text='hi'))
            self.assertEqual(r.status_code, 404, bad)
            r = self.client.post(f'/api/conversations/{bad}/stop', headers={**SAME, api.KEY_HEADER: key},
                                 json=dict(turn=1))
            self.assertEqual(r.status_code, 404, bad)

    def test_a_corrupt_file_is_404_never_500(self):
        cid, key = self.start()
        self.wait(cid, key)
        (self.root / 'conversations' / f'{cid}.json').write_text('{"half": ', encoding='utf-8')
        r = self.client.get(f'/api/conversations/{cid}')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()['detail'], "This conversation couldn't be read.")

    def test_invalid_bodies_are_422_and_create_nothing(self):
        bad = [dict(text='a laptop'), dict(client_id='c1'), dict(text='', client_id='c1'),
               dict(text='   ', client_id='c1'), dict(text='x' * 1501, client_id='c1'),
               dict(text='a laptop', client_id='has space'), dict(text='a laptop', client_id='c' * 129),
               dict(text='a laptop', client_id='c1', extra=1), dict(text=5, client_id='c1'),
               [], 'text']
        for body in bad:
            r = self.client.post('/api/conversations', json=body, headers=SAME)
            self.assertEqual(r.status_code, 422, body)
        # A lone surrogate (no UTF-8 form) and bytes that are not JSON.
        for raw in (b'{not json', b'{"text": "laptop \\ud83d", "client_id": "c1"}', b'\xff\xfe'):
            r = self.client.post('/api/conversations', content=raw,
                                 headers={**SAME, 'content-type': 'application/json'})
            self.assertEqual(r.status_code, 422, raw)
        self.assertEqual(self.client.get('/api/conversations').json(), [])
        self.assertEqual(self.runner.seen, [])

    def test_exactly_1500_characters_is_accepted(self):
        cid, key = self.start('x' * 1500)
        self.assertEqual(len(self.wait(cid, key)['messages'][0]['text']), 1500)

    def test_after_must_be_a_whole_number(self):
        cid, key = self.start()
        self.wait(cid, key)
        for after in ('-1', 'abc', '1.5'):
            self.assertEqual(self.client.get(f'/api/conversations/{cid}?after={after}').status_code, 422)

    def test_a_lost_create_reply_is_answered_again_without_a_new_turn(self):
        cid, key = self.start(client_id='same')
        again = self.client.post('/api/conversations', json=dict(text='I want a laptop under $1000',
                                                                  client_id='same'), headers=SAME)
        self.assertEqual(again.status_code, 202)
        self.assertEqual(again.json(), dict(conversation=cid, key=key, turn=1))
        self.wait(cid, key)
        self.assertEqual(len(self.runner.seen), 1)
        self.assertEqual(len(self.client.get('/api/conversations').json()), 1)


class MessageTests(ApiCase):
    def test_a_message_is_a_new_turn_answered_202(self):
        cid, key = self.start()
        self.wait(cid, key)
        self.assertEqual(self.send(cid, key, 'mostly video editing'), dict(turn=2))
        s = self.wait(cid, key)
        self.assertEqual([(m['turn'], m['role']) for m in s['messages']],
                         [(1, 'buyer'), (1, 'scout'), (2, 'buyer'), (2, 'scout')])
        self.assertEqual(s['limits']['messages_left'], 28)
        conversation, turn = self.runner.seen[1]
        self.assertEqual(turn, dict(n=2, text='mostly video editing'))
        self.assertEqual(conversation['turn'], 2)
        self.assertEqual(conversation['messages'][-1]['text'], 'mostly video editing')

    def test_wrong_or_missing_key_is_403_and_nothing_changes(self):
        cid, key = self.start()
        v = self.wait(cid, key)['version']
        self.send(cid, 'wrong', 'cheaper please', expects=v, status=403)
        self.send(cid, None, 'cheaper please', expects=v, status=403)
        r = self.client.post(f'/api/conversations/{cid}/stop', json=dict(turn=1), headers=SAME)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.state(cid)['version'], v)
        self.assertEqual(len(self.runner.seen), 1)

    def test_an_old_version_is_409_with_the_current_state(self):
        cid, key = self.start()
        s = self.wait(cid, key)
        body = self.send(cid, key, 'cheaper', expects=s['version'] - 1, status=409)
        self.assertEqual(body['state']['version'], s['version'])
        self.assertTrue(body['state']['can_write'])
        self.assertEqual(len(self.runner.seen), 1)

    def test_one_turn_at_a_time_per_conversation(self):
        gate = self.gate()
        self.runner.add(Step(gate=gate))
        cid, key = self.start()
        s = self.wait(cid, key, until=lambda s: s['status'] == 'running')
        body = self.send(cid, key, 'also cheaper', expects=s['version'], status=409)
        self.assertEqual(body['detail'], 'Another turn of this conversation is still running.')
        self.assertEqual(body['state']['status'], 'running')
        gate.set()
        self.wait(cid, key)
        self.assertEqual(len(self.runner.seen), 1)

    def test_a_resend_with_the_same_client_id_is_free(self):
        cid, key = self.start()
        v = self.wait(cid, key)['version']
        self.runner.add(Step(spend='0.05'))
        self.assertEqual(self.send(cid, key, 'cheaper', client_id='m-2', expects=v), dict(turn=2))
        s = self.wait(cid, key)
        # The reply was lost: the browser sends the same request again, with the version it had.
        self.assertEqual(self.send(cid, key, 'cheaper', client_id='m-2', expects=v), dict(turn=2))
        again = self.state(cid, key)
        self.assertEqual(again['version'], s['version'])
        self.assertEqual(len(self.runner.seen), 2)
        self.assertEqual(again['limits'], s['limits'])
        # A resend is still checked for the key.
        self.send(cid, 'wrong', 'cheaper', client_id='m-2', expects=v, status=403)

    def test_a_body_that_is_not_one_message_is_422(self):
        cid, key = self.start()
        v = self.wait(cid, key)['version']
        self.send(cid, key, expects=v, status=422)
        for body in (dict(client_id='a', expects=v, text='x' * 1501), dict(client_id='a', expects=0, text='hi'),
                     dict(client_id='a', expects='x', text='hi'), dict(client_id='a b', expects=v, text='hi'),
                     dict(client_id='a', expects=v, text='hi', more=1), dict(expects=v, text='hi'),
                     dict(client_id='a', expects=v, text='hi', action=dict(type='like', offer='o1'))):
            r = self.client.post(f'/api/conversations/{cid}/messages', json=body,
                                 headers={**SAME, api.KEY_HEADER: key})
            self.assertEqual(r.status_code, 422, body)
        self.assertEqual(len(self.runner.seen), 1)

    def test_the_runners_offers_and_notice_are_saved(self):
        offers = {'o1': dict(number=1, state='current', offer={'title': 'A'}, read_at='2026-12-03T09:00:00Z')}
        self.runner.add(Step('search', offers=offers, notice='Prices are before VAT.', shop_requests=40))
        cid, key = self.start()
        s = self.wait(cid, key)
        self.assertEqual(s['offers'], offers)
        self.assertEqual(s['messages'][-1], dict(turn=1, role='scout', kind='notice', text='Prices are before VAT.',
                                                 at='2026-12-03T09:00:00Z'))
        self.assertEqual(self.stored(cid).counters['shop_requests'], 40)


class LimitTests(ApiCase):
    def test_30_typed_messages_then_limit_and_start_new(self):
        cid, key = self.start()
        self.wait(cid, key)
        for n in range(2, 31):
            self.send(cid, key, f'message {n}')
            s = self.wait(cid, key)
        self.assertEqual((s['status'], s['limits']['messages_left']), ('limit', 0))
        self.assertEqual((s['limits']['reached'], s['limits']['start_new']), ('messages', True))
        body = self.send(cid, key, 'one more', expects=s['version'], status=429)
        self.assertEqual((body['limit'], body['start_new']), ('messages', True))
        self.assertEqual(len(self.state(cid)['messages']), 60)   # still readable

    def test_every_message_may_search_until_the_30_messages_are_used(self):
        """Every message is a search turn. A limit of 8 searches used to end the conversation there, while the page
        still offered to answer questions."""
        self.runner.add(*(Step('search', spend='0.01') for _ in range(12)))
        cid, key = self.start()
        for n in range(2, 13):
            self.wait(cid, key)
            self.send(cid, key, f'message {n}')
        s = self.wait(cid, key)
        self.assertEqual(s['messages'][-1]['text'], 'reply to turn 12')
        self.assertEqual((s['status'], s['limits']['messages_left'], s['limits']['reached']), ('idle', 18, None))

    def test_600_shop_requests_end_the_conversation(self):
        self.runner.add(Step('search', shop_requests=600))
        cid, key = self.start()
        s = self.wait(cid, key)
        self.assertEqual((s['status'], s['limits']['reached'], s['limits']['shop_requests_left']),
                         ('limit', 'shop_requests', 0))
        self.assertEqual(self.send(cid, key, 'more', expects=s['version'], status=429)['limit'], 'shop_requests')

    def test_conversation_money_counts_settled_and_uncertain(self):
        self.runner.add(Step(spend='1.15'))
        cid, key = self.start()
        s = self.wait(cid, key)
        self.assertEqual((s['status'], s['limits']['spend_left_usd']), ('idle', '0.35'))
        # A search needs the turn cap ($1.00) reserved: refused with a plain message.
        search = self.runner.add(Step('search'))
        self.send(cid, key, 'show me options')
        s = self.wait(cid, key)
        self.assertFalse(search.ran.is_set())
        self.assertEqual(s['messages'][-1]['text'], api.MONEY_USED)
        c = self.stored(cid).counters
        self.assertEqual((c['spend_settled_usd'], c['spend_uncertain_usd']), ('1.15', '0.3'))   # prepare's cost unknown
        # Below the quick reservation the conversation is at its limit.
        self.assertEqual((s['status'], s['limits']['reached']), ('limit', 'spend'))
        body = self.send(cid, key, 'and now?', expects=s['version'], status=429)
        self.assertEqual((body['limit'], body['start_new']), ('spend', True))

    def test_unknown_spend_stays_uncertain_and_counts(self):
        self.runner.add(Step(run_error=RuntimeError('model timed out')))
        cid, key = self.start()
        s = self.wait(cid, key)
        self.assertEqual(s['messages'][-1]['text'], api.QUICK_FAILED)
        c = self.stored(cid).counters
        self.assertEqual((c['spend_settled_usd'], c['spend_uncertain_usd']), ('0', '0.3'))
        self.assertEqual(s['limits']['spend_left_usd'], '1.20')
        self.assertEqual(self.service.day.uncertain, Decimal('0.30'))

    def test_a_turn_failed_with_a_stated_spend_is_settled(self):
        self.runner.add(Step('search', run_error=api.TurnFailed('shops down', spend_usd='0.07')))
        cid, key = self.start()
        s = self.wait(cid, key)
        self.assertEqual(s['messages'][-1]['text'], api.SEARCH_FAILED)
        c = self.stored(cid).counters
        self.assertEqual((c['spend_settled_usd'], c['spend_uncertain_usd']), ('0.07', '0'))
        self.assertEqual((self.service.day.settled, self.service.day.uncertain), (Decimal('0.07'), Decimal('0')))

    def test_reservations_are_held_while_turns_run(self):
        quick_gate, search_gate = self.gate(), self.gate()
        self.runner.add(Step(gate=quick_gate))
        cid, key = self.start()
        self.wait(cid, key, until=lambda s: s['status'] == 'running')
        self.assertEqual(self.stored(cid).counters['spend_uncertain_usd'], '0.3')
        self.assertEqual(self.state(cid)['limits']['spend_left_usd'], '1.20')
        quick_gate.set()
        self.wait(cid, key)
        self.runner.add(Step('search', gate=search_gate, spend='0.09'))
        self.send(cid, key, 'show me options')
        self.wait(cid, key, until=lambda s: s['status'] == 'running' and s['progress']['kind'] == 'searching')
        c = self.stored(cid)
        self.assertEqual((c.counters['spend_uncertain_usd'], c.running['kind'], c.running['reserved_usd']),
                         ('1', 'search', '1'))
        self.assertEqual(self.service.day.uncertain, Decimal('1.00'))
        day = json.loads((self.root / 'conversations' / 'day-spend.json').read_text(encoding='utf-8'))
        self.assertEqual(day, dict(day='2026-12-03', settled_usd='0.01', uncertain_usd='1'))
        search_gate.set()
        self.wait(cid, key)
        c = self.stored(cid).counters
        self.assertEqual((c['spend_settled_usd'], c['spend_uncertain_usd']), ('0.1', '0'))
        self.assertEqual((self.service.day.settled, self.service.day.uncertain), (Decimal('0.10'), Decimal('0')))

    def test_daily_cap_across_conversations_and_no_start_new(self):
        self.runner.add(*(Step(spend='1.40') for _ in range(3)))
        for i in range(3):
            cid, key = self.start(f'laptop {i}', f'c{i}')
            self.wait(cid, key)
        self.assertEqual(self.service.day.settled, Decimal('4.20'))
        self.runner.add(Step(spend='0.60'))
        cid, key = self.start('a phone', 'c3')        # 4.20 + 0.30 reserved fits
        self.wait(cid, key)                           # settles at 4.80
        r = self.client.post('/api/conversations', json=dict(text='a tablet', client_id='c4'), headers=SAME)
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.json(), dict(detail=api.DAY_USED, limit='daily', start_new=False))
        s = self.state(cid, key)
        self.assertEqual((s['limits']['reached'], s['limits']['start_new']), ('daily', False))
        body = self.send(cid, key, 'cheaper?', expects=s['version'], status=429)
        self.assertEqual((body['limit'], body['start_new']), ('daily', False))
        # The day file keeps it across a restart; the next UTC day starts again.
        restarted = self.make_service()
        self.assertEqual(restarted.day.left(), Decimal('0.20'))
        self.clock.t = T0 + timedelta(days=1)
        self.assertEqual(restarted.day.left(), Decimal('5'))
        cid2, key2 = self.start('a tablet', 'c5')
        self.wait(cid2, key2)

    def test_a_search_reserves_what_is_left_and_the_runner_is_told(self):
        self.runner.add(Step(spend='0.60'))
        cid, key = self.start()
        s = self.wait(cid, key)
        search = self.runner.add(Step('search', prepare_spend='0.01', spend='0.20'))
        self.send(cid, key, 'show me options', expects=s['version'])
        s = self.wait(cid, key)
        self.assertTrue(search.ran.is_set())
        prepared = self.runner.prepared[-1]
        self.assertEqual(prepared.search_allowance_usd, Decimal('0.89'))   # 1.50 - 0.60 left, less the reader's 0.01
        self.assertEqual(s['limits']['spend_left_usd'], '0.70')

    def test_the_day_cap_blocks_a_search_reservation(self):
        self.service.day.reserve(Decimal('4.50'))   # other turns hold most of today's money
        search = self.runner.add(Step('search'))
        cid, key = self.start()
        s = self.wait(cid, key)
        self.assertFalse(search.ran.is_set())
        self.assertEqual(s['messages'][-1]['text'], api.DAY_USED)

    def test_an_unreadable_day_file_closes_the_page_for_the_day(self):
        path = self.root / 'conversations' / 'day-spend.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('garbage', encoding='utf-8')
        service = self.make_service()
        self.assertEqual(service.day.left(), Decimal('0'))


class LaneTests(ApiCase):
    def test_a_quick_turn_completes_while_a_search_is_running(self):
        search_gate = self.gate()
        self.runner.add(Step('search', gate=search_gate))
        a, ka = self.start('a laptop for video editing', 'a')
        self.wait(a, ka, until=lambda s: s['progress']['kind'] == 'searching')
        b, kb = self.start('thanks', 'b')
        s = self.wait(b, kb, timeout=5)
        self.assertEqual(s['messages'][-1]['text'], 'reply to turn 1')
        self.assertEqual(self.state(a)['status'], 'running')
        search_gate.set()
        self.wait(a, ka)

    def test_one_search_at_a_time_and_the_queue_position(self):
        first_gate = self.gate()
        first = self.runner.add(Step('search', gate=first_gate))
        second = self.runner.add(Step('search'))
        a, ka = self.start('laptop one', 'a')
        self.wait(a, ka, until=lambda s: s['progress']['kind'] == 'searching')
        b, kb = self.start('laptop two', 'b')
        s = self.wait(b, kb, until=lambda s: s['status'] == 'queued' and s['progress']['kind'] == 'reading')
        self.assertEqual(s['progress']['queue'], 1)
        time.sleep(0.1)
        self.assertFalse(second.started.is_set())
        first_gate.set()
        self.wait(b, kb)
        self.assertTrue(first.ran.is_set() and second.ran.is_set())

    def test_two_quick_turns_at_once_and_a_third_waits(self):
        g1, g2 = self.gate(), self.gate()
        s1, s2, s3 = self.runner.add(Step(gate=g1), Step(gate=g2), Step())
        ids = [self.start(f'phone {i}', f'c{i}') for i in range(3)]
        for step in (s1, s2):
            self.assertTrue(step.started.wait(5))
        time.sleep(0.1)
        self.assertEqual(len(self.runner.seen), 2)
        third = self.state(ids[2][0])
        self.assertEqual((third['status'], third['progress']['queue']), ('queued', 1))
        g1.set()
        self.wait(*ids[2])
        g2.set()

    def test_queue_full_is_429(self):
        gates = [self.gate() for _ in range(2)]
        self.runner.add(*(Step(prepare_gate=g) for g in gates))      # both quick lanes busy reading
        started = [self.start(f'phone {i}', f'c{i}') for i in range(2)]
        self.until(lambda: len(self.runner.seen) == 2)
        started += [self.start(f'phone {i}', f'c{i}') for i in range(2, 2 + api.MAX_QUEUED)]
        r = self.client.post('/api/conversations', json=dict(text='one more', client_id='late'), headers=SAME)
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.json()['limit'], 'queue')
        for g in gates:
            g.set()
        for cid, key in started:
            self.wait(cid, key)
        self.start('one more', 'late')


class EventTests(ApiCase):
    def test_progress_and_card_events_arrive_in_order_while_the_turn_runs(self):
        gate = self.gate()
        card = dict(number=1, state='current', offer={'title': 'Laptop A', 'price': '990'},
                    read_at='2026-12-03T09:00:10Z')
        emits = (dict(type='progress', kind='rechecking', text='Reading Shop A'), dict(type='offer', id='o1', entry=card),
                 dict(type='progress', kind='dance'), dict(type='offer', id='bad', entry={}), 'junk',
                 dict(type='offer', id='o2', entry={'x': 'y' * 30_000}), dict(type='progress', kind='writing'))
        self.runner.add(Step('search', emits=emits, gate=gate))
        cid, key = self.start()
        s = self.wait(cid, key, until=lambda s: s['progress']['kind'] == 'writing')
        events = s['progress']['events']
        self.assertEqual([(e['type'], e.get('kind') or e.get('id')) for e in events],
                         [('progress', 'reading'), ('progress', 'searching'), ('progress', 'rechecking'),
                          ('offer', 'o1'), ('progress', 'writing')])
        self.assertEqual([e['seq'] for e in events], [1, 2, 3, 4, 5])
        self.assertEqual(events[3], dict(type='offer', id='o1', entry=card, seq=4, turn=1))
        self.assertEqual(self.state(cid, after=3)['progress']['events'], events[3:])
        self.assertEqual(self.state(cid, after=5)['progress']['events'], [])
        self.assertEqual(self.state(cid, after=99)['progress']['events'], events)   # a restart since the last poll
        gate.set()
        done = self.wait(cid, key)
        self.assertIsNone(done['progress']['kind'])

    def test_events_after_the_turn_ended_are_dropped(self):
        holder = {}

        class Late(FakePrepared):
            def run(self, emit, cancelled):
                holder['emit'] = emit
                return super().run(emit, cancelled)
        runner = FakeRunner()
        runner.prepare = lambda conv, turn: Late(Step(), conv, turn)
        service = self.make_service(runner)
        client = self.make_client(service)
        cid, key = self.start(client=client)
        for _ in range(500):
            if service.store.get(cid).status == 'idle':
                break
            time.sleep(0.01)
        last = service._seq[cid]
        holder['emit'](dict(type='progress', kind='writing'))
        self.assertEqual(service._seq[cid], last)


class StopTests(ApiCase):
    def test_stop_a_running_search_between_steps(self):
        gate = self.gate()
        step = self.runner.add(Step('search', gate=gate, spend='0.03'))
        cid, key = self.start()
        self.wait(cid, key, until=lambda s: s['progress']['kind'] == 'searching')
        self.assertEqual(self.stop(cid, key, 1), dict(stopping=True, turn=1))
        s = self.wait(cid, key)
        self.assertTrue(step.saw_cancel)
        self.assertEqual(s['status'], 'idle')
        self.assertEqual(self.stored(cid).counters['spend_settled_usd'], '0.03')

    def test_a_turn_that_ends_because_of_stop_is_not_a_failure(self):
        class Stopped(FakePrepared):
            def run(self, emit, cancelled):
                super().run(emit, cancelled)
                raise api.TurnFailed('stopped', spend_usd='0.03', shop_requests=4)
        gate = self.gate()
        runner = FakeRunner()
        runner.prepare = lambda conv, turn: Stopped(Step('search', gate=gate), conv, turn)
        self.service = self.make_service(runner)
        self.client = self.make_client(self.service)
        cid, key = self.start()
        self.wait(cid, key, until=lambda s: s['progress']['kind'] == 'searching')
        self.stop(cid, key, 1)
        last = self.wait(cid, key)['messages'][-1]
        self.assertEqual((last['text'], last.get('retry')), (api.STOPPED, None))
        c = self.stored(cid).counters
        self.assertEqual((c['spend_settled_usd'], c['spend_uncertain_usd'], c['shop_requests']), ('0.03', '0', 4))

    def test_stop_a_search_still_queued_runs_nothing_more(self):
        first_gate = self.gate()
        self.runner.add(Step('search', gate=first_gate))
        waiting = self.runner.add(Step('search', prepare_spend='0.004'))
        a, ka = self.start('laptop one', 'a')
        self.wait(a, ka, until=lambda s: s['progress']['kind'] == 'searching')
        b, kb = self.start('laptop two', 'b')
        s = self.wait(b, kb, until=lambda s: s['status'] == 'queued' and s['progress']['kind'] == 'reading')
        self.assertEqual(s['progress']['queue'], 1)
        self.stop(b, kb, 1)
        s = self.state(b, kb)
        self.assertEqual((s['status'], s['messages'][-1]['text']), ('idle', api.STOPPED))
        first_gate.set()
        self.wait(a, ka)
        time.sleep(0.05)
        self.assertFalse(waiting.started.is_set())
        c = self.stored(b).counters
        self.assertEqual((c['spend_settled_usd'], c['spend_uncertain_usd']), ('0.004', '0'))

    def test_stop_a_turn_waiting_for_a_quick_lane_costs_nothing(self):
        gates = [self.gate() for _ in range(2)]
        self.runner.add(*(Step(prepare_gate=g) for g in gates))
        for i in range(2):
            self.start(f'phone {i}', f'c{i}')
        self.until(lambda: len(self.runner.seen) == 2)
        cid, key = self.start('a third phone', 'c2')
        self.assertEqual(self.state(cid)['progress']['queue'], 1)
        self.stop(cid, key, 1)
        c = self.stored(cid).counters
        self.assertEqual((c['spend_settled_usd'], c['spend_uncertain_usd']), ('0', '0'))
        for g in gates:
            g.set()

    def test_stop_needs_the_key_and_the_running_turn(self):
        gate = self.gate()
        self.runner.add(Step(gate=gate))
        cid, key = self.start()
        self.wait(cid, key, until=lambda s: s['status'] == 'running')
        self.stop(cid, 'wrong', 1, status=403)
        body = self.stop(cid, key, 2, status=409)
        self.assertEqual(body['state']['status'], 'running')
        gate.set()
        self.wait(cid, key)
        self.stop(cid, key, 1, status=409)
        r = self.client.post(f'/api/conversations/{cid}/stop', json=dict(turn='x'), headers={**SAME,
                                                                                             api.KEY_HEADER: key})
        self.assertEqual(r.status_code, 422)


class FailureTests(ApiCase):
    def test_a_failure_before_the_search_can_be_sent_again(self):
        cid, key = self.start()
        self.wait(cid, key)
        self.runner.add(Step(prepare_error=RuntimeError('reader down')))
        self.send(cid, key, 'make it $500')
        s = self.wait(cid, key)
        # The failure notice can be answered by sending the same message again: the page offers "Try again" (#665).
        self.assertEqual(s['messages'][-1], dict(turn=2, role='scout', kind='notice', text=api.READER_FAILED,
                                                 at='2026-12-03T09:00:00Z', lang='en', retry=True))
        self.assertEqual(s['status'], 'idle')

    def test_runner_output_that_fails_a_check_is_not_saved(self):
        bad_outputs = [
            dict(messages=[dict(text='x', kind='shout')], offers={}, spend_usd='0.01', shop_requests=0, notice=None),
            dict(messages=[dict(role='buyer', text='I said used is fine')], offers={}, spend_usd='0.01',
                 shop_requests=0, notice=None),
            dict(messages=[], offers={'../x': {}}, spend_usd='0.01', shop_requests=0,
                 notice=None),
            dict(messages=[], offers={}, spend_usd='0.01', shop_requests='many', notice=None),
            dict(messages=[], offers={}, spend_usd='0.01', shop_requests=-3, notice=None),
            'not a dict', {},
            dict(messages=[], offers={}, spend_usd=0.01, shop_requests=0, notice=None),
            dict(messages=[], offers={}, spend_usd='-1', shop_requests=0, notice=None),
        ]
        for output in bad_outputs:
            self.runner.add(Step(output=output))
        cid, key = self.start()
        self.wait(cid, key)
        for _ in bad_outputs[1:]:
            self.send(cid, key, 'again')
            self.wait(cid, key)
        stored = self.stored(cid)
        self.assertEqual([m['text'] for m in stored.messages if m['role'] == 'scout'],
                         [api.QUICK_FAILED] * len(bad_outputs))
        # Spend that was stated (as Decimal text) is settled; the rest stays uncertain.
        self.assertEqual((stored.counters['spend_settled_usd'], stored.counters['spend_uncertain_usd']), ('0.05', '1.2'))

    def test_a_disk_failure_before_any_paid_call_refuses_the_turn(self):
        cid, key = self.start()
        v = self.wait(cid, key)['version']
        with mock.patch.object(ConversationStore, '_write', side_effect=StoreError('disk full')):
            body = self.send(cid, key, 'cheaper', expects=v, status=503)
            self.assertEqual(body['detail'], api.DISK_REFUSED)
            r = self.client.post('/api/conversations', json=dict(text='a phone', client_id='z'), headers=SAME)
            self.assertEqual(r.status_code, 503)
        self.assertEqual(len(self.runner.seen), 1)
        self.assertEqual(self.state(cid)['version'], v)
        self.assertEqual(self.service.day.uncertain, Decimal('0'))
        self.assertEqual(self.send(cid, key, 'cheaper', expects=v), dict(turn=2))   # the disk is back

    def test_a_disk_failure_after_a_paid_call_ends_the_conversation_without_a_false_save(self):
        gate = self.gate()
        self.runner.add(Step('search', gate=gate, spend='0.08'))
        cid, key = self.start()
        self.wait(cid, key, until=lambda s: s['progress']['kind'] == 'searching')
        with mock.patch.object(ConversationStore, '_write', side_effect=StoreError('disk full')):
            gate.set()
            s = self.wait(cid, key, until=lambda s: s['error'] is not None)
        self.assertEqual((s['status'], s['error']), ('interrupted', api.NOT_SAVED))
        self.assertNotIn('reply to turn 1', json.dumps(s['messages']))
        self.assertEqual(self.service.day.settled, Decimal('0.08'))   # the money spent is still counted
        self.assertEqual(self.send(cid, key, 'hello?', expects=s['version'], status=503)['detail'], api.NOT_SAVED)
        # After a restart the turn is interrupted.
        restarted = self.make_service()
        restarted.start()
        self.assertEqual(restarted.store.get(cid).status, 'interrupted')

    def test_a_runner_that_says_neither_lane_is_a_reader_failure(self):
        class Odd:
            lane = 'teleport'
        runner = FakeRunner()
        runner.prepare = lambda conv, turn: Odd()
        client = self.make_client(self.make_service(runner))
        cid, key = self.start(client=client)
        for _ in range(500):
            s = client.get(f'/api/conversations/{cid}').json()
            if s['status'] == 'idle':
                break
            time.sleep(0.01)
        self.assertEqual(s['messages'][-1]['text'], api.READER_FAILED)


class RecoveryTests(ApiCase):
    def test_restart_marks_running_turns_interrupted_and_a_new_turn_works(self):
        gate = self.gate()
        cid, key = self.start()
        self.wait(cid, key)
        self.runner.add(Step('search', gate=gate))
        self.send(cid, key, 'actually under $500')
        self.wait(cid, key, until=lambda s: s['progress']['kind'] == 'searching')
        # The server dies here: a new process starts on the same folder.
        runner = FakeRunner()
        service = self.make_service(runner)
        client = self.make_client(service)
        self.assertEqual(service.recovery.recovered, [cid])
        s = client.get(f'/api/conversations/{cid}', headers={api.KEY_HEADER: key}).json()
        self.assertEqual((s['status'], s['can_write']), ('interrupted', True))
        stored = service.store.get(cid)
        self.assertEqual(stored.counters['spend_uncertain_usd'], '1')   # its cost is unknown: never zero
        self.assertEqual(service.day.uncertain, Decimal('1.00'))
        r = client.post(f'/api/conversations/{cid}/messages', headers={**SAME, api.KEY_HEADER: key},
                        json=dict(client_id='retry', expects=s['version'], text='actually under $500'))
        self.assertEqual(r.status_code, 202)
        self.assertEqual(r.json(), dict(turn=3))
        self.until(lambda: service.store.get(cid).status == 'idle')
        self.assertEqual([t for _, t in runner.seen], [dict(n=3, text='actually under $500')])

    def test_conversations_older_than_30_days_are_purged_at_start(self):
        cid, key = self.start()
        self.wait(cid, key)
        self.clock.t = T0 + timedelta(days=31)
        service = self.make_service()
        service.start()
        self.assertEqual(service.purged, [cid])
        self.assertIsNone(service.store.get(cid))


class MiddlewareTests(ApiCase):
    PASSCODE = 'correct horse battery'

    def test_same_origin_host_and_passcode_still_apply(self):
        cid, key = self.start()
        self.wait(cid, key)
        r = self.client.post('/api/conversations', json=dict(text='a laptop', client_id='x'),
                             headers={'origin': 'https://evil.example'})
        self.assertEqual(r.status_code, 403)
        r = self.client.post('/api/conversations', json=dict(text='a laptop', client_id='x'))
        self.assertEqual(r.status_code, 403)
        r = self.client.post(f'/api/conversations/{cid}/messages', headers={'origin': 'https://evil.example',
                                                                            api.KEY_HEADER: key},
                             json=dict(client_id='x', expects=1, text='hi'))
        self.assertEqual(r.status_code, 403)
        r = self.client.get('/api/conversations', headers={'host': 'evil.example'})
        self.assertEqual(r.status_code, 403)
        guarded = self.make_client(self.make_service(), passcode=self.PASSCODE)
        self.assertEqual(guarded.get('/api/conversations').status_code, 401)
        self.assertEqual(guarded.get(f'/api/conversations/{cid}').status_code, 401)
        self.assertEqual(guarded.post('/api/conversations', json=dict(text='a laptop', client_id='x'),
                                      headers=SAME).status_code, 401)
        ok = guarded.get('/api/conversations', auth=('anyone', self.PASSCODE))
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.headers['cache-control'], 'no-store')


class ReviewFindingsTests(ApiCase):
    """Confirmed findings of the adversarial review of the API, one test each."""

    def test_a_reservation_running_at_midnight_counts_against_the_new_day(self):
        clock = Clock(datetime(2026, 12, 3, 23, 58, tzinfo=timezone.utc))
        day = api.DaySpend(self.root / 'day.json', clock)
        old = day.reserve(Decimal('1.00'))
        clock.t = datetime(2026, 12, 4, 0, 1, tzinfo=timezone.utc)
        self.assertEqual(day.left(), Decimal('4.00'))   # the search still running is counted today
        for _ in range(4):
            day.reserve(Decimal('1.00'))
        self.assertEqual(day.left(), Decimal('0'))
        day.settle(old, Decimal('1.00'), Decimal('1.00'))
        self.assertLessEqual(day.settled + day.uncertain, api.DAY_USD)

    def test_stop_just_after_a_worker_took_the_turn_ends_it(self):
        with TemporaryDirectory() as d:
            svc = api.ConversationService(ConversationStore(Path(d) / 'c', clock=Clock()), FakeRunner())
            r = svc.create('I want a laptop under $1000', 'c1')
            turn = svc._next(svc._quick)
            svc.stop(r['conversation'], r['key'], 1)
            svc._prepare(turn)
            self.assertNotIn(r['conversation'], svc._active)
            self.assertEqual(svc.day.left(), api.DAY_USD)   # nothing was spent: the reservation is released
            conv = svc.store.get(r['conversation'])
            self.assertEqual(conv.status, 'idle')
            svc.message(r['conversation'], r['key'], api.MessageBody(text='hello', client_id='c2', expects=conv.version))

    def test_the_shop_pages_of_a_failed_search_still_count(self):
        self.runner.add(Step('search', run_error=api.TurnFailed('timeout', spend_usd='0.05', shop_requests=40)))
        cid, key = self.start()
        self.wait(cid, key)
        c = self.stored(cid).counters
        self.assertEqual(c['shop_requests'], 40)

    def test_values_that_are_not_json_numbers_are_refused_everywhere(self):
        self.runner.add(Step(offers={'o1': {'number': 1, 'state': 'current', 'offer': {'price': float('nan')}}},
                             emits=[dict(type='offer', id='o1', entry={'price': float('inf')})]))
        cid, key = self.start()
        s = self.wait(cid, key)
        self.assertEqual(self.client.get(f'/api/conversations/{cid}', headers={api.KEY_HEADER: key}).status_code, 200)
        self.assertEqual(s['offers'], {})
        raw = '{"client_id": "n1", "expects": NaN, "text": "hi"}'
        r = self.client.post(f'/api/conversations/{cid}/messages', content=raw,
                             headers={**SAME, api.KEY_HEADER: key, 'content-type': 'application/json'})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.client.get(f'/api/conversations/{cid}', headers={api.KEY_HEADER: key}).status_code, 200)

    def test_a_create_with_someone_elses_client_id_never_returns_their_key(self):
        r1 = self.client.post('/api/conversations', json=dict(text='laptop under $900', client_id='victim-1'),
                              headers=SAME).json()
        same = self.client.post('/api/conversations', json=dict(text='laptop under $900', client_id='victim-1'),
                                headers=SAME).json()
        self.assertEqual(same['key'], r1['key'])   # a resend after a lost reply is still free
        other = self.client.post('/api/conversations', json=dict(text='attacker text', client_id='victim-1'),
                                 headers=SAME).json()
        self.assertNotEqual((other['conversation'], other['key']), (r1['conversation'], r1['key']))


class HostedChatTests(ApiCase):
    """Found on the hosted page on 3 Dec 2026 (#665): what a failure counts, logs and says."""

    def test_a_turn_that_failed_before_any_paid_call_counts_nothing(self):
        self.runner.add(Step(prepare_error=api.TurnFailed('the ledger could not be reached', spend_usd='0')))
        with self.assertLogs('app.scout.conversation_api', level='WARNING') as logs:
            cid, key = self.start()
            s = self.wait(cid, key)
        c = self.stored(cid).counters
        self.assertEqual((c['spend_settled_usd'], c['spend_uncertain_usd']), ('0', '0'))
        self.assertEqual(s['limits']['spend_left_usd'], '1.50')
        self.assertIn('prepare failed: TurnFailed: the ledger could not be reached', ' | '.join(logs.output))
        self.assertIn('Traceback', ' | '.join(logs.output))

    def test_a_failure_of_unknown_cost_still_counts_its_whole_reservation(self):
        self.runner.add(Step(prepare_error=RuntimeError('reader down')))
        with self.assertLogs('app.scout.conversation_api', level='WARNING'):
            cid, key = self.start()
            self.wait(cid, key)
        self.assertEqual(self.stored(cid).counters['spend_uncertain_usd'], '0.3')

    def test_a_failed_search_is_logged_with_its_cause_and_can_be_sent_again(self):
        self.runner.add(Step('search', run_error=RuntimeError('shops down')))
        with self.assertLogs('app.scout.conversation_api', level='WARNING') as logs:
            cid, key = self.start()
            s = self.wait(cid, key)
        self.assertEqual((s['messages'][-1]['text'], s['messages'][-1]['retry']), (api.SEARCH_FAILED, True))
        self.assertIn('run failed: RuntimeError: shops down', ' | '.join(logs.output))

    def test_the_log_line_names_the_error_without_a_login(self):
        exc = OperationalError('SELECT 1', {}, Exception(
            'connection to postgresql://demo:s3cret@db.example/ledger failed: too many connections'))
        line = api.why(exc)
        self.assertTrue(line.startswith('OperationalError: '))
        self.assertIn('too many connections', line)
        self.assertNotIn('s3cret', line)
        self.assertLessEqual(len(line), 330)
        self.assertEqual(api.why(RuntimeError()), 'RuntimeError')

    def test_only_a_failed_turn_can_be_sent_again(self):
        self.assertEqual(api.RETRY_NOTICES, {api.READER_FAILED, api.QUICK_FAILED, api.SEARCH_FAILED})
        for other in (api.STOPPED, api.MONEY_USED, api.DAY_USED, api.BUSY):
            self.assertNotIn(other, api.RETRY_NOTICES)

    def test_recent_says_running_only_while_this_server_runs_the_turn(self):
        gate = self.gate()
        self.runner.add(Step(gate=gate))
        cid, key = self.start()
        self.until(lambda: self.client.get('/api/conversations').json()[0]['status'] in ('queued', 'running'))
        gate.set()
        self.wait(cid, key)
        self.assertEqual(self.client.get('/api/conversations').json()[0]['status'], 'idle')
        # A file left "running" by a restart is not shown as running: no turn of it is running here.
        stale = [dict(id='f' * 32, updated_at='2026-12-03T09:00:00Z', status='running', first='a phone', turn=1)]
        with mock.patch.object(self.service.store, 'recent', return_value=stale):
            self.assertEqual(self.client.get('/api/conversations').json()[0]['status'], 'interrupted')

    def test_the_page_tells_its_memory_and_nothing_else(self):
        r = self.client.get('/api/health')
        self.assertEqual((r.status_code, r.json()), (200, dict(memory=None)))   # a laptop has no container counters


class NoticeLanguageTests(ApiCase):
    """#658 (Hasan's go/no-go): the notices and refusals the API writes itself were English only in Arabic and Arabizi
    conversations. They follow the conversation's language now; English stays word for word as before."""
    AR = 'بدي لابتوب تحت الألف دولار'
    ARABIZI = 'baddi laptop ma baddi edfa3 aktar men alf dollar'

    def test_every_notice_has_an_arabic_and_an_arabizi_text(self):
        for english, (ar, arabizi) in api.NOTICES.items():
            with self.subTest(english):
                self.assertTrue(ar and arabizi and ar != english and arabizi != english)
                self.assertRegex(ar, r'[؀-ۿ]')
                self.assertNotRegex(arabizi, r'[؀-ۿ]')
                for n in re.findall(r'\d+', english):
                    self.assertIn(n, ar)
                    self.assertIn(n, arabizi)
        self.assertEqual(api.say(api.STOPPED, 'en'), api.STOPPED)
        self.assertEqual(api.say('an internal error', 'ar'), 'an internal error')

    def test_a_failed_search_is_said_in_the_buyers_language(self):
        for text, lang in ((self.AR, 0), (self.ARABIZI, 1), ('I want a laptop under $1000', None)):
            with self.subTest(text):
                self.runner.add(Step('search', run_error=RuntimeError('shops down')))
                cid, key = self.start(text, f'c{time.time_ns()}')
                s = self.wait(cid, key)
                want = api.SEARCH_FAILED if lang is None else api.NOTICES[api.SEARCH_FAILED][lang]
                self.assertEqual(s['messages'][-1]['text'], want)

    def test_stop_and_refusals_are_said_in_the_conversations_language(self):
        gate = self.gate()
        self.runner.add(Step('search', prepare_gate=gate))
        cid, key = self.start(self.AR)
        self.wait(cid, key, until=lambda s: s['progress']['kind'] == 'reading')
        busy = self.send(cid, key, 'أرخص؟', status=409)
        self.assertEqual(busy['detail'], api.NOTICES[api.OTHER_TURN][0])
        self.stop(cid, key, 1)
        gate.set()
        s = self.wait(cid, key)
        self.assertEqual(s['messages'][-1]['text'], api.NOTICES[api.STOPPED][0])
        r = self.client.post(f'/api/conversations/{cid}/stop', json=dict(turn=1), headers={**SAME, api.KEY_HEADER: key})
        self.assertEqual(r.json()['detail'], api.NOTICES[api.NOT_RUNNING][0])
        stale = self.send(cid, key, 'أرخص؟', expects=s['version'] - 1, status=409)
        self.assertEqual(stale['detail'], api.NOTICES[api.CHANGED][0])

    def test_a_limit_at_start_is_said_in_the_language_of_the_first_message(self):
        self.service.day.uncertain = api.DAY_USD
        r = self.client.post('/api/conversations', json=dict(text=self.ARABIZI, client_id='z'), headers=SAME)
        self.assertEqual((r.status_code, r.json()['detail']), (429, api.NOTICES[api.DAY_USED][1]))
        r = self.client.post('/api/conversations', json=dict(text='a laptop', client_id='y'), headers=SAME)
        self.assertEqual(r.json()['detail'], api.DAY_USED)


if __name__ == '__main__':
    unittest.main()
