"""Simulated buyers (#626), offline: synthetic shops, scripted buyer and models. No network, no paid model, no ledger."""
from decimal import Decimal
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from app.model_provider import ModelResult
from app.scout.agent import RunConfig, ScoutAgent
from app.scout.conversation_store import DIR_ENV
from eval import simulated_buyers_626 as sim
from tests.test_scout import ScriptedProvider, claim, isolate_catalogue_cache as setUpModule, step  # noqa: F401
from tests.test_scout_conversation_reader import Scripted, answer, ch

GOALS = {g['id']: g for g in sim.load_goals()}


class GoalTests(unittest.TestCase):
    def test_the_goals_are_coherent_with_the_shops(self):
        self.assertEqual(sim.check_goals(sim.load_goals(), sim.World()), [])

    def test_a_wrong_expectation_is_found(self):
        goals = [dict(g) for g in sim.load_goals()]
        goals[0]['expect'] = 'nothing'
        self.assertEqual(len(sim.check_goals(goals, sim.World())), 1)

    def test_the_synthetic_search_finds_the_goals_products(self):
        world = sim.World()
        self.addCleanup(lambda: world._dir.cleanup())
        web, search = world.web()
        for query, pid in (('iphone 16 128gb', 'p01'), ('galaxy s24 ultra 256gb', 'p12'), ('laptop 16gb ram', 'l02'),
                           ('27 inch 4k monitor', 'm02'), ('sport earbuds', 'h11'), ('tablet', 't05')):
            self.assertIn(world.products[pid]['url'], [h.url for h in search.search(query).hits], query)
        stale = {h.url: h for h in search.search('galaxy s24 ultra 256gb').hits}[world.products['p12']['url']]
        self.assertEqual((stale.price, world.products['p12']['price']), (Decimal('749'), Decimal('819')))


class CheckTests(unittest.TestCase):
    def test_every_check_fails_on_its_seeded_fault(self):
        self.assertEqual(sim.dry(log=lambda *a: None), [])

    def test_amounts_in_words(self):
        self.assertEqual(sim.amounts('$1,299.50 w 60$ و ٧٠ دولار, 27 inch'), [Decimal('1299.50'), Decimal(60), Decimal(70)])
        cards = [sim.World().products[k] for k in ('h05', 'h06')]
        clean = 'Bekaa Audio has it at $289, $16 less than $305; your limit is $300.'
        self.assertEqual(sim.text_facts(clean, cards, {Decimal(300)}), ([], []))
        swapped = f'1. {cards[0]["title"]}: 305$'
        self.assertEqual(len(sim.text_facts(swapped, cards, set())[0]), 1)
        self.assertEqual(len(sim.text_facts(f'{sim.World().products["p02"]["title"]} is brand new',
                                            [sim.World().products['p02']], set())[1]), 1)

    def test_a_tap_says_yes_only_to_what_the_buyer_allows(self):
        promise = dict(max_usd='400', condition='new_only', rejected=[])
        for field, value, want in (('max_usd', '400', 'yes'), ('max_usd', '500', 'no'), ('max_usd', None, 'no'),
                                   ('condition', 'used_ok', 'no'), ('exact_model', 'x', 'no')):
            self.assertEqual(sim.tap_answer(dict(kind='k', change=dict(field=field, value=value)), promise), want)


class RealScoutTests(unittest.TestCase):
    """The real conversation turns, tool loop and checker on the synthetic shops, with scripted models."""

    def chat(self, goal, reader_steps, runs, moves):
        tmp = TemporaryDirectory()
        patch = mock.patch.dict(os.environ, {DIR_ENV: str(Path(tmp.name) / 'conversations')})
        patch.start()
        self.addCleanup(patch.stop)
        world = sim.World()
        self.world = world

        def agent():
            web, search = world.web()
            return ScoutAgent(ScriptedProvider(runs.pop(0)), web=web, search=search, config=RunConfig(max_turns=5))
        reader = Scripted(*reader_steps)
        client, service, rec = sim.make_app(world, Path(tmp.name), left=Decimal('4'), agent_factory=agent, reader=reader,
                                            budget=False)
        self.addCleanup(lambda: (service.close(5), tmp.cleanup(), world._dir.cleanup()))
        return sim.run_chat(client, service, rec, world, GOALS[goal], sim.ScriptedBuyer(moves), log=lambda *a: None)

    @staticmethod
    def found(url, message):
        fin = dict(status='offers', request_kind='exact', message=message, question=None, budget_max_usd=None,
                   offers=[claim('P1', variant_id=url.rsplit('/', 1)[1], condition_quote='Brand new')])
        return [step('open', [dict(tool='open', url=url)]), step('done', final_=fin)]

    def test_a_buyer_finds_and_chooses_an_offer(self):
        url = 'https://bekaaaudio.example/p/h08'
        chat = self.chat(
            'G23', [answer('need', [ch('exact_model', 'set', 'AirPods Pro 2 USB-C', value_text='AirPods Pro 2 USB-C'),
                                    ch('max_usd', 'set', 'ta7et l 200$', value_text='200')]),
                    answer('choose', [ch('chosen', 'set', 'b2akhod ra2m 1', offer='o1')], references=['o1'])],
            [self.found(url, 'Bekaa Audio: 199$.')], [dict(action='choose', card=1, text=None)])
        self.assertEqual((chat['false'], chat['broken'], chat['pass']), ([], [], True), chat)
        self.assertEqual((chat['end']['chosen'], chat['end']['confirmed'], chat['inputs']), ('h08', True, 2))
        self.assertTrue(self.world.requests and all('.example/' in u for u in self.world.requests))

    def test_an_offer_over_the_maximum_that_the_model_proposes_is_not_a_pass(self):
        chat = self.chat('G05', [answer('need', [ch('exact_model', 'set', 'iPhone 16 256GB', value_text='iPhone 16 256GB'),
                                                 ch('max_usd', 'set', 'max 700 dollar', value_text='700')])],
                         [self.found('https://jabalcomputers.example/p/p04', 'Ma fi shi ta7et 700$.')], [])
        self.assertEqual((chat['broken'], chat['false']), ([], []))     # Scout's own checker removed it
        self.assertEqual(chat['end']['kind'], 'correct nothing found')

    def test_the_rest_of_the_cap_limits_scout(self):
        with TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {DIR_ENV: str(Path(tmp) / 'c')}):
            world = sim.World()
            client, service, rec = sim.make_app(world, Path(tmp), left=Decimal('0.10'), agent_factory=lambda: None,
                                                reader=Scripted(), budget=False)
            chat = sim.run_chat(client, service, rec, world, GOALS['G01'], sim.ScriptedBuyer([]), log=lambda *a: None)
            service.close(5)
        self.assertEqual((chat['status'], chat['spend_usd'], chat['pass']), ('money', '0', False))


class RunTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def write(self, gid, k, **chat):
        (self.out / f'{gid}.attempt-{k}.json').write_text(json.dumps(dict(dict(
            id=gid, language='en', category='phone', status='done', spend_usd='0.2', spend_upper_usd='1.5', **{
                'pass': True}, false=[], broken=[], review=[], flashed=[], notes=[], turns=[], inputs=3, seconds=10,
            end=dict(reached=True, kind='suitable offer', chosen='p01', chosen_suitable=True, confirmed=True)), **chat)),
            encoding='utf-8')

    def test_a_finished_chat_is_never_run_or_written_again(self):
        self.write('G01', 1)
        before = (self.out / 'G01.attempt-1.json').read_bytes()
        sim.run_all([GOALS['G01']], sim.World(), self.out, None, Decimal(5), lambda *a: self.fail('run again'))
        self.assertEqual((self.out / 'G01.attempt-1.json').read_bytes(), before)
        with self.assertRaises(FileExistsError):
            sim.saver(self.out / 'G01.attempt-1.json')

    def test_interrupted_money_counts_at_its_bound_and_stops_the_run(self):
        self.write('G01', 1, status='running')
        self.write('G02', 1)
        self.assertEqual(sim.spent_so_far(self.out), Decimal('1.7'))
        self.assertIsNone(sim.final_attempt(sim.attempts(self.out)['G01']))
        logs = []
        sim.run_all([GOALS['G01']], sim.World(), self.out, None, Decimal('2.4'), lambda *a: self.fail('run'),
                    log=logs.append)
        self.assertIn('stopped before G01', logs[0])

    def test_an_interrupted_chat_is_kept_and_run_again(self):
        self.write('G05', 1, status='running', spend_upper_usd='0.5')
        with mock.patch.object(sim, 'run_chat', side_effect=lambda *a, save, **k: (save(c := dict(
                status='done', spend_usd='0.1', spend_upper_usd='0.1', inputs=1, seconds=1, end=dict(kind='x'),
                **{'pass': False})), c)[1]):
            sim.run_all([GOALS['G05']], sim.World(), self.out, None, Decimal(5),
                        lambda *a: (None, mock.Mock(), None), log=lambda *a: None)
        self.assertEqual([c['status'] for c in sim.attempts(self.out)['G05']], ['running', 'done'])
        self.assertEqual(sim.spent_so_far(self.out), Decimal('0.6'))

    def test_a_started_folder_refuses_other_settings(self):
        sim.pin(self.out, dict(goals='a'))
        sim.pin(self.out, dict(goals='a'))
        with self.assertRaises(sim.Stop):
            sim.pin(self.out, dict(goals='b'))

    def test_the_report_gives_the_verdict_and_the_ranges(self):
        for g in GOALS:
            self.write(g, 1)
        s = sim.report(self.out, sim.load_goals())
        self.assertEqual((s['verdict'], s['passed']['k']), ('pass', 25))
        self.assertGreater(s['chats_with_a_false_fact']['wilson95'][1], 0.13)    # zero in 25 still allows about 13%
        self.write('G03', 1, false=['turn 1: x'], **{'pass': False})
        self.assertEqual(sim.report(self.out, sim.load_goals())['verdict'], 'fail')
        (self.out / 'G09.attempt-1.json').unlink()
        s = sim.report(self.out, sim.load_goals())
        self.assertEqual((s['verdict'], s['not_run']), ('not complete', ['G09']))
        self.assertIn('not complete', sim.markdown(s))

    def test_a_paid_run_needs_live_a_key_and_the_cap(self):
        base = ['run', '--inference', 'x.json', '--out', str(self.out)]
        with mock.patch.dict(os.environ, clear=False), mock.patch('sys.stderr'):
            os.environ.pop('OPENROUTER_API_KEY', None)
            self.assertEqual(sim.main(base), 2)
            self.assertEqual(sim.main(base + ['--live']), 2)
            os.environ['OPENROUTER_API_KEY'] = 'test'
            self.assertEqual(sim.main(base + ['--live', '--cap', '5.01']), 2)

    def test_the_buyer_model_counts_unknown_costs_and_stops_on_a_refused_key(self):
        class Provider:
            def __init__(self, *results):
                self.results = list(results)

            def generate(self, *a, **k):
                return self.results.pop(0)
        ok = ModelResult('completed', sim.Move(action='stop', card=None, text=None),
                         dict(billing='known', actual_usd='0.001'))
        slow = ModelResult('timeout', None, dict(billing='unknown', reserved_usd='0.005', actual_usd=None))
        move, cost, _ = sim.ModelBuyer(Provider(slow, ok), None).move(GOALS['G01'], {})
        self.assertEqual((move.action, cost), ('stop', Decimal('0.006')))
        with self.assertRaises(sim.Stop):
            sim.ModelBuyer(Provider(ModelResult('access_denied', None, dict(billing='not_sent'))), None).move(GOALS['G01'], {})

    def test_the_buyer_route_is_valid(self):
        from app.inference import load_inference_config
        c = load_inference_config(sim.BUYER)
        self.assertLess(c.reservation('roles'), Decimal('0.006'))


if __name__ == '__main__':
    unittest.main()
