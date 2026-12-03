"""The conversation API connected to the real turns (#587 task 3.4b), end to end through HTTP: a scripted reader, the
real tool loop with a scripted model on synthetic shops, and no paid call, no real shop."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.scout.agent import RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.conversation_api import KEY_HEADER
from app.scout.conversation_store import DIR_ENV
from app.scout.server import LazyReader, create_app
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real catalogue cache (#326)
from tests.test_scout import ALPHA, BETA, GAMMA, ScriptedProvider, claim, step, web
from tests.test_scout_conversation_reader import Scripted, answer, ch

SAME = {'origin': 'http://testserver'}
PRODUCT = 'https://alpha.example/products/sony-ch520'


def found_sony():
    """One scripted search: find the Sony at Alpha, open it, propose it."""
    fin = dict(status='offers', request_kind='exact', message='Alpha Shop has the black pair.', offers=[claim('P1')],
               question=None, budget_max_usd=None)
    return [step('search', [dict(tool='search', query='sony wh-ch520', shop_ids=['alpha'])]),
            step('open', [dict(tool='open', url=PRODUCT)]), step('done', final_=fin)]


class ConnectedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        patcher = mock.patch.dict(os.environ, {DIR_ENV: str(Path(self.tmp.name) / 'conversations')})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.providers = []

        def agent():
            w = web()
            provider = ScriptedProvider(self.providers.pop(0))
            return ScoutAgent(provider, web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=5))
        self.reader = Scripted()
        self.app = create_app(budget_factory=None, team_budget_factory=None, agent_factory=agent,
                              runs_dir=Path(self.tmp.name) / 'runs', allowed_hosts=('testserver',),
                              conversations=True, conversation_reader=self.reader)
        self.client = TestClient(self.app)
        self.addCleanup(lambda: (self.app.state.conversations.close(5), self.tmp.cleanup()))

    def state(self, cid, key):
        return self.client.get(f'/api/conversations/{cid}', headers={KEY_HEADER: key}).json()

    def wait(self, cid, key):
        deadline = time.time() + 20
        while time.time() < deadline:
            s = self.state(cid, key)
            if s['status'] not in ('queued', 'running'):
                return s
            time.sleep(0.05)
        self.fail(f'turn did not end: {s}')

    def test_a_conversation_searches_then_a_rejected_offer_never_comes_back(self):
        self.reader.steps += [answer('need', [ch('exact_model', 'set', 'Sony WH-CH520 black', value_text='Sony WH-CH520')])]
        self.providers += [found_sony(), found_sony()]
        r = self.client.post('/api/conversations', json=dict(text='Sony WH-CH520 black', client_id='c1'), headers=SAME)
        self.assertEqual(r.status_code, 202)
        cid, key = r.json()['conversation'], r.json()['key']
        s = self.wait(cid, key)
        scout = [m for m in s['messages'] if m['role'] == 'scout']
        self.assertEqual(scout[-1]['kind'], 'options')
        self.assertEqual(list(s['offers']), ['o1'])
        self.assertEqual(s['offers']['o1']['state'], 'current')
        self.assertEqual((s['limits']['searches_left'], s['status']), (7, 'idle'))
        # "Not this one": no card is left, so a new search runs; it finds the same listing, and code leaves it out.
        r = self.client.post(f'/api/conversations/{cid}/messages', headers={**SAME, KEY_HEADER: key},
                             json=dict(client_id='c2', expects=s['version'], action=dict(type='reject', offer='o1')))
        self.assertEqual(r.status_code, 202)
        s = self.wait(cid, key)
        self.assertNotEqual(s['offers']['o1']['state'], 'current')
        self.assertFalse(any(e['state'] == 'current' for e in s['offers'].values()))
        self.assertEqual(s['limits']['searches_left'], 6)
        self.assertEqual(self.providers, [])   # both searches ran

    def test_a_raise_is_asked_and_a_yes_tap_applies_it(self):
        # A hedged raise ("maybe") is asked; a clear one applies at once with an Undo (#585, clear-applies).
        self.reader.steps += [answer('need', [ch('subject', 'set', 'headphones', value_text='headphones'),
                                              ch('max_usd', 'set', 'under $30', value_text='30')]),
                              answer('need', [ch('max_usd', 'set', 'I can go to $60', value_text='60')])]
        self.providers += [found_sony(), found_sony()]
        r = self.client.post('/api/conversations', json=dict(text='headphones under $30', client_id='c1'),
                             headers=SAME).json()
        cid, key = r['conversation'], r['key']
        s = self.wait(cid, key)
        self.client.post(f'/api/conversations/{cid}/messages', headers={**SAME, KEY_HEADER: key},
                         json=dict(client_id='c2', expects=s['version'], text='maybe I can go to $60'))
        s = self.wait(cid, key)
        question = s['messages'][-1]
        self.assertEqual((question['kind'], question['text']), ('question', 'Raise your maximum to $60?'))
        self.assertTrue(any(c['text'] == 'Max $30' for c in s['chips']))
        yes = question['quick_replies'][0]['action']
        self.client.post(f'/api/conversations/{cid}/messages', headers={**SAME, KEY_HEADER: key},
                         json=dict(client_id='c3', expects=s['version'], action=yes))
        s = self.wait(cid, key)
        self.assertTrue(any(c['text'] == 'Max $60' for c in s['chips']))

    def test_the_reader_provider_is_made_only_when_first_used(self):
        reader = LazyReader()
        self.assertIsNone(reader._provider)
        with mock.patch('app.scout.server.make_provider') as make:
            make.return_value.generate.return_value = 'x'
            self.assertEqual(reader.generate('i', {}, object, budget=None), 'x')
            reader.generate('i', {}, object, budget=None)
        make.assert_called_once()


if __name__ == '__main__':
    unittest.main()
