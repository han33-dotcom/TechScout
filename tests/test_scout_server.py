"""Offline tests for the scout demo page (app/scout/server.py). No network, no paid model calls.

The shops are the synthetic storefronts of test_scout and the models are scripted fakes. The checks
cover the design switch (A, the tool loop, or C, the team), the follow-up turn that answers a
clarifying question, and the same-origin rules.
"""
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest

from fastapi.testclient import TestClient

from app.scout.__main__ import data_allowance
from app.scout.agent import ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.pipeline import ScoutPipeline
from app.scout import server
from app.scout.server import buyer_text, build_runner, create_app

from tests.test_scout import ALPHA, BETA, GAMMA, ScriptedProvider, step, web
from tests.test_scout_pipeline import RoleProvider, judge

SAME = {'origin': 'http://testserver'}
QUESTION = 'Would a used or refurbished pair be fine, or only new? The Pro Max bundle is cheaper.'


def shops():
    w = web()
    return w, ShopSearch(w, [ALPHA, BETA, GAMMA])


def wait(client, run_id):
    for _ in range(300):
        body = client.get(f'/api/runs/{run_id}').json()
        if body['status'] in ('done', 'error'):
            return body
        time.sleep(0.02)
    raise AssertionError(f'{run_id} did not finish')


class Scripted:
    """Stands in for a runner: returns the next status and records each request it was given."""

    def __init__(self, statuses, seen):
        self.statuses, self.seen, self.on_event = statuses, seen, None

    def run(self, request):
        self.seen.append(request)
        status = self.statuses.pop(0)
        public = dict(run_id=request['run_id'], request=request, status=status, offers=[], warnings=[],
                      message='Which colour?' if status == 'clarify' else 'Nothing suitable.',
                      question=QUESTION if status == 'clarify' else None, model_calls=[], retailer_requests=0,
                      seconds=0.1, spend=dict(settled_usd='0'), fallback=False)
        return SimpleNamespace(public=lambda: public)


class DemoPageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runs_dir = Path(tmp.name) / 'runs'

    def client(self, **kwargs):
        return TestClient(create_app(budget_factory=None, team_budget_factory=None, runs_dir=self.runs_dir,
                                     allowed_hosts=('testserver',), **kwargs))

    def scripted(self, statuses):
        seen, queue = [], list(statuses)
        return self.client(agent_factory=lambda: Scripted(queue, seen)), seen

    def test_design_c_builds_the_team_pipeline_and_design_a_the_loop(self):
        loop, planner, verifier = (SimpleNamespace(settings=SimpleNamespace(max_input_tokens=n))
                                   for n in (96_000, 20_000, 28_000))
        providers = dict(loop=loop, planner=planner, verifier=verifier)
        a_budget, c_budget = object(), object()
        team = build_runner('C', providers, budget_factory=a_budget, team_budget_factory=c_budget)
        self.assertIsInstance(team, ScoutPipeline)
        self.assertEqual(team.orchestrator, 'llm')
        self.assertIs(team.planner, planner)
        self.assertIs(team.verifier, verifier)
        self.assertIs(team.budget_factory, c_budget)
        loop_agent = build_runner('A', providers, budget_factory=a_budget, team_budget_factory=c_budget)
        self.assertIsInstance(loop_agent, ScoutAgent)
        self.assertIs(loop_agent.provider, loop)
        self.assertIs(loop_agent.budget_factory, a_budget)
        self.assertEqual(loop_agent.scope, 'listed')
        self.assertEqual(loop_agent.data_bytes, data_allowance(loop))
        # By default both designs go through the shared ledger; design C keeps its 30 s reservations.
        self.assertIs(create_app.__kwdefaults__['budget_factory'], server.ledger_budget)
        self.assertIs(create_app.__kwdefaults__['team_budget_factory'], server.team_budget)

    def test_team_budget_opens_a_buyer_ledger_job(self):
        from app import accounting
        opened = []

        class FakeLedger:
            @classmethod
            def configured(cls):
                return cls()

            def open_job(self, job_id, kind='buyer'):
                opened.append((job_id, kind))
                return SimpleNamespace(cancelled=False)

        real = accounting.Ledger
        accounting.Ledger = FakeLedger
        self.addCleanup(setattr, accounting, 'Ledger', real)
        budget, job = server.team_budget('scout-run-1')
        self.assertEqual(opened, [('scout-run-1', 'buyer')])
        self.assertEqual(budget.seconds, 30)
        self.assertIs(budget.job, job)

    def test_design_c_asks_then_answers_from_the_buyer_turns_only(self):
        plans = [dict(status='clarify', kind='exact', explanation=QUESTION, search_brief='', requirements=[], link=None),
                 dict(status='search', kind='exact', explanation='', search_brief='Sony WH-CH520, black',
                      requirements=['black'], link=None)]
        team = RoleProvider(OrchPlan=lambda d: plans.pop(0), Queries=dict(queries=['sony wh-ch520']),
                            Picks=dict(indexes=[0, 1, 7]), Judgements=judge,
                            Review=dict(action='finish', search_brief='', message='Alpha Shop has it new in black.'))
        client = self.client(providers=dict(planner=team, verifier=team), web_factory=shops)
        first = client.post('/api/runs', json=dict(text='sony headphones', design='C'), headers=SAME)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()['design'], 'C')
        asked = wait(client, first.json()['run_id'])
        self.assertEqual((asked['status'], asked['design']), ('done', 'C'))
        self.assertEqual(asked['result']['status'], 'clarify')
        self.assertEqual(asked['result']['question'], QUESTION)
        self.assertEqual([c['role'] for c in asked['result']['model_calls']], ['orchestrator'])
        # The team's plan stage is in the finished result (the page shows it from there).
        self.assertEqual([(t['stage'], t['status']) for t in asked['result']['turns']], [('plan', 'clarify')])

        reply = client.post('/api/runs', json=dict(text='The black WH-CH520 please', follows=first.json()['run_id']),
                            headers=SAME)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()['design'], 'C')   # an answer keeps the design that asked
        self.assertEqual([t['role'] for t in reply.json()['turns']], ['buyer', 'assistant', 'buyer'])
        self.assertEqual(reply.json()['turns'][1]['text'], QUESTION)
        done = wait(client, reply.json()['run_id'])
        result = done['result']
        self.assertEqual(done['follows'], first.json()['run_id'])
        self.assertTrue({'search', 'open', 'verify'} <= {e.get('stage') for e in done['events'] if e.get('kind') == 'stage'})
        self.assertEqual(result['request']['text'], 'sony headphones\nThe black WH-CH520 please')
        self.assertEqual(result['request']['follows'], first.json()['run_id'])
        # The orchestrator and the checker read the buyer's words, never the question ("used", "Pro Max").
        orch_requests = [data['request']['text'] for name, data in team.seen if name == 'OrchPlan']
        self.assertEqual(orch_requests, ['sony headphones', 'sony headphones\nThe black WH-CH520 please'])
        self.assertNotIn('used', result['request']['text'])
        self.assertEqual([(o['shop_id'], o['complete']) for o in result['offers'] if o['tier'] == 'best'],
                         [('alpha', True)])
        self.assertEqual([o['tier'] for o in result['offers'] if o['shop_id'] == 'beta'], ['rejected'])
        self.assertEqual([t['role'] for t in result['conversation']], ['buyer', 'assistant', 'buyer'])
        saved = json.loads((self.runs_dir / f"{reply.json()['run_id']}.json").read_text(encoding='utf-8'))
        self.assertEqual(saved['conversation'], result['conversation'])

    def test_design_a_is_the_default_and_takes_an_answer(self):
        loop = ScriptedProvider([
            step('ask', final_=dict(status='clarify', request_kind='exact', message='Which colour do you want?',
                                    offers=[], question=QUESTION, budget_max_usd=None)),
            step('done', final_=dict(status='no_match', request_kind='exact', message='Nothing suitable at the shops checked.',
                                     offers=[], question=None, budget_max_usd=None))])
        client = self.client(provider=loop, web_factory=shops)
        first = client.post('/api/runs', json=dict(text='sony headphones'), headers=SAME)
        self.assertEqual(first.json()['design'], 'A')
        asked = wait(client, first.json()['run_id'])
        self.assertEqual(asked['result']['status'], 'clarify')
        reply = client.post('/api/runs', json=dict(text='black', follows=first.json()['run_id']), headers=SAME)
        done = wait(client, reply.json()['run_id'])
        self.assertEqual(done['result']['status'], 'no_match')
        self.assertEqual([data['request']['text'] for data in loop.seen], ['sony headphones', 'sony headphones\nblack'])

    def test_an_answer_needs_a_finished_question_from_this_page(self):
        client, seen = self.scripted(['no_match', 'clarify', 'clarify', 'clarify'])
        ended = client.post('/api/runs', json=dict(text='sony headphones'), headers=SAME).json()['run_id']
        wait(client, ended)
        self.assertEqual(client.post('/api/runs', json=dict(text='black', follows=ended), headers=SAME).status_code, 409)
        self.assertEqual(client.post('/api/runs', json=dict(text='black', follows='scout-unknown'),
                                     headers=SAME).status_code, 409)
        self.assertEqual(client.post('/api/runs', json=dict(text='black', follows='../runs/x'),
                                     headers=SAME).status_code, 422)
        self.assertEqual(client.post('/api/runs', json=dict(text='sony', design='B'), headers=SAME).status_code, 422)
        self.assertEqual(client.post('/api/runs', json=dict(text='  ab  '), headers=SAME).status_code, 422)
        # A long conversation is refused rather than cut: each turn may be 1500 characters, the whole 4000.
        asked = client.post('/api/runs', json=dict(text='a' * 1500), headers=SAME).json()['run_id']
        wait(client, asked)
        self.assertEqual(client.post('/api/runs', json=dict(text='   ', follows=asked), headers=SAME).status_code, 422)
        second = client.post('/api/runs', json=dict(text='b' * 1500, follows=asked), headers=SAME)
        self.assertEqual(second.status_code, 200)
        wait(client, second.json()['run_id'])
        third = client.post('/api/runs', json=dict(text='c' * 1500, follows=second.json()['run_id']), headers=SAME)
        self.assertEqual(third.status_code, 422)
        self.assertEqual(len(seen), 3)
        self.assertEqual(buyer_text([dict(role='buyer', text='x'), dict(role='assistant', text='used?'),
                                     dict(role='buyer', text='y')]), 'x\ny')

    def test_an_answer_that_needs_the_question_is_refused(self):
        # The question stays out of the request text, so "yes" would reach the scout as "sony headphones\nyes".
        client, seen = self.scripted(['clarify', 'no_match'])
        asked = client.post('/api/runs', json=dict(text='sony headphones'), headers=SAME).json()['run_id']
        wait(client, asked)
        for text in ('yes', 'No.', 'ok', 'sure', 'maybe', 'yesss', 'that one', 'the first', 'the bigger one', '2',
                     'eh', 'la2', 'akid', 'ma3leh', 'mesh mechkle', 'نعم', 'لا', 'اي', 'أكيد', 'ماشي', 'الأول', '👍'):
            refused = client.post('/api/runs', json=dict(text=text, follows=asked), headers=SAME)
            self.assertEqual(refused.status_code, 422, text)
            self.assertIn('make sense on their own', refused.json()['detail'], text)
        self.assertEqual(len(seen), 1)            # nothing reached the scout
        accepted = client.post('/api/runs', json=dict(text='Only new, in black', follows=asked), headers=SAME)
        self.assertEqual(accepted.status_code, 200)
        wait(client, accepted.json()['run_id'])
        self.assertEqual(seen[-1]['text'], 'sony headphones\nOnly new, in black')
        self.assertNotIn(QUESTION, seen[-1]['text'])

    def test_answers_that_stand_alone(self):
        for text in ('black', 'CAD', 'Used is fine', 'Used is fine, up to $40', '$60', '60 dollars', 'under 500',
                     'for work', 'bass', '16GB RAM', 'not used', 'mosta3mal mesh mechkle', 'مستعمل عادي', 'جديد بس'):
            self.assertTrue(server.stands_alone(text), text)
        for text in ('yes please', 'yes I think the first one would be fine', 'doesn\'t matter', 'option b', 'bien sûr',
                     'إن شاء الله', 'شكراً', 'هيدا', '١', '?'):
            self.assertFalse(server.stands_alone(text), text)

    def test_a_full_sentence_used_opt_in_reaches_the_checker(self):
        plans = [dict(status='clarify', kind='exact', explanation=QUESTION, search_brief='', requirements=[], link=None),
                 dict(status='search', kind='exact', explanation='', search_brief='Sony WH-CH520',
                      requirements=[], link=None)]
        team = RoleProvider(OrchPlan=lambda d: plans.pop(0), Queries=dict(queries=['sony wh-ch520']),
                            Picks=dict(indexes=[0, 1, 7]), Judgements=judge,
                            Review=dict(action='finish', search_brief='', message='Beta Store has a used pair.'))
        client = self.client(providers=dict(planner=team, verifier=team), web_factory=shops)
        first = client.post('/api/runs', json=dict(text='sony headphones', design='C'), headers=SAME).json()['run_id']
        self.assertEqual(wait(client, first)['result']['status'], 'clarify')
        self.assertEqual(client.post('/api/runs', json=dict(text='yes', follows=first), headers=SAME).status_code, 422)
        reply = client.post('/api/runs', json=dict(text='Used is fine, up to $40', follows=first), headers=SAME)
        self.assertEqual(reply.status_code, 200)
        result = wait(client, reply.json()['run_id'])['result']
        self.assertEqual(result['request']['text'], 'sony headphones\nUsed is fine, up to $40')
        # The used listing qualifies with its own label (without the opt-in it is rejected, see above), and the
        # answer's ceiling holds: the new USD 42 pair is over "up to $40".
        self.assertEqual([(o['shop_id'], o['tier'], o['condition'], o['price']) for o in result['offers']],
                         [('beta', 'best', 'used', '30.00'), ('alpha', 'rejected', 'new', '42.00')])

    def test_foreign_host_and_origin_are_refused_for_answers_too(self):
        client, seen = self.scripted(['clarify'])
        asked = client.post('/api/runs', json=dict(text='sony headphones'), headers=SAME).json()['run_id']
        wait(client, asked)
        answer = dict(text='black', follows=asked)
        self.assertEqual(client.post('/api/runs', json=answer, headers={'origin': 'https://evil.example'}).status_code, 403)
        self.assertEqual(client.post('/api/runs', json=answer).status_code, 403)   # no Origin, no same-origin fetch
        self.assertEqual(client.post('/api/runs', json=answer, headers=dict(SAME, host='attacker.example')).status_code,
                         403)
        self.assertEqual(client.get(f'/api/runs/{asked}', headers={'host': 'attacker.example'}).status_code, 403)
        self.assertEqual(len(seen), 1)

    def test_a_buyer_link_from_an_outside_seller_is_its_own_group_on_the_page(self):
        """#438: design C with the seller of the buyer's link admitted (as #368 will admit it). The run the page
        receives keeps the directory seller as the best match and the link as a flagged buyer_listing card, and
        the page draws that tier under its own heading with an "Unreviewed seller" badge, never under "Best
        matches"."""
        from unittest import mock
        from tests.test_security_threats import ALPHA as SEC_ALPHA, BETA as SEC_BETA, SELLER_PAGE, Harness, team_provider
        # No real var/scout-catalog (#326): the synthetic shops are searched live on the mock transport.
        self.enterContext(mock.patch.dict(ShopSearch.__init__.__kwdefaults__, cache_dir=self.runs_dir.parent / 'cat'))
        client =self.client(agent_factory=lambda: Harness().team(team_provider(link=SELLER_PAGE), [SEC_ALPHA, SEC_BETA],
                                                                   extra_hosts={'seller.example'}))
        started = client.post('/api/runs', json=dict(text=f'Is this a good deal? {SELLER_PAGE}', design='C'),
                              headers=SAME)
        body = wait(client, started.json()['run_id'])
        self.assertEqual(body['status'], 'done')
        offers = body['result']['offers']
        self.assertEqual([(o['shop_id'], o['tier'], o['outside_directory'], o['complete']) for o in offers][-1],
                         ('seller.example', 'buyer_listing', True, False))
        self.assertIn(('alpha', 'best', False, True),
                      [(o['shop_id'], o['tier'], o['outside_directory'], o['complete']) for o in offers])
        saved = json.loads((self.runs_dir / f"{started.json()['run_id']}.json").read_text(encoding='utf-8'))
        self.assertEqual(saved['offers'][-1]['tier'], 'buyer_listing')
        page = client.get('/').text
        groups = page[page.index('const groups=['):page.index('];', page.index('const groups=['))]
        self.assertIn("['buyer_listing','Your link: a seller TechScout has not reviewed']", groups)
        self.assertLess(groups.index("'buyer_listing'"), groups.index("'rejected'"))
        self.assertGreater(groups.index("'buyer_listing'"), groups.index("'best'"))
        self.assertIn("if(o.outside_directory)bs.appendChild(badge('Unreviewed seller','bad'))", page)
        self.assertIn('Not a recommendation. This seller is outside the shop directory', page)

    def test_page_uses_the_workspace_brand_and_the_listed_price_scope(self):
        page = self.client().get('/').text
        for token in ('--accent:#315ef5', '--bg:#14161b', 'prefers-color-scheme:dark', 'M20 34L44 19L35 43L29 35Z',
                      'name="design" value="A" checked', 'name="design" value="C"',
                      '<h1>Find the right tech.<span>Compare verified prices from Lebanese retailers.</span></h1>',
                      "Prices are the shops' listed prices, before VAT and delivery.",
                      "Answer in a full sentence, e.g. 'Used is fine, up to $40'"):
            self.assertIn(token, page)
        for retired in ('delivered', 'Pickup', 'pickup', 'delivery fee', 'Batroun', 'id="mode"', 'id="dest"'):
            self.assertNotIn(retired, page)


if __name__ == '__main__':
    unittest.main()
