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
from unittest import mock

from fastapi.testclient import TestClient

from app.scout.__main__ import data_allowance
from app.scout.agent import ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.pipeline import ScoutPipeline
from app.scout import server
from app.scout.server import buyer_text, build_runner, create_app

from tests.test_scout import ALPHA, BETA, GAMMA, ScriptedProvider, step, web
from tests.test_scout_pipeline import RoleProvider, judge

# The suite is offline (AGENTS.md: no catalogue database or ledger just to run the tests). A machine with the team's
# ledger or catalogue settings would otherwise send these tests to the pooled ledger and the real catalogue.
_OFFLINE_ENV = mock.patch.dict('os.environ', {'TECHSCOUT_ACCOUNTING_URL': '', 'TECHSCOUT_ACCOUNTING_PROJECT': '',
                                               'TECHSCOUT_CATALOG_URL': ''})


def setUpModule():
    _OFFLINE_ENV.start()


def tearDownModule():
    _OFFLINE_ENV.stop()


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
        self.enterContext(mock.patch('app.scout.catalog.shop_dir.load', return_value=[]))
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
        the page draws that tier under its own heading with "Seller not reviewed by TechScout", never under "Best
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
        start = page.index('const groups=[')
        groups = page[start:page.index(']];', start) + 1]
        self.assertIn("['buyer_listing','Your link: a seller TechScout has not reviewed']", groups)
        self.assertLess(groups.index("'buyer_listing'"), groups.index("'rejected'"))
        self.assertGreater(groups.index("'buyer_listing'"), groups.index("'best'"))
        self.assertIn('Seller not reviewed by TechScout', page)
        self.assertIn('Not a recommendation. This seller is outside the shop directory', page)

    def test_offers_list_shows_past_readings_from_saved_runs_once_each(self):
        def offer(shop, title, price, read, tier='best', **extra):
            return dict(dict(tier=tier, shop=shop, shop_id=shop.lower(), title=title, variant='128GB',
                             url=f'https://{shop.lower()}.example/p', price=price, currency='USD', in_stock=True,
                             condition='new', identity='exact', complete=True, gaps=[], seller_basis=shop,
                             outside_directory=False,
                             evidence=[dict(observed_at=read, source='shopify_catalog')]), **extra)

        def save(name, text, offers):
            self.runs_dir.mkdir(parents=True, exist_ok=True)
            (self.runs_dir / f'{name}.json').write_text(json.dumps(dict(
                run_id=name, request=dict(text=text), status='offers', offers=offers)), encoding='utf-8')

        save('scout-old', 'Galaxy A26 128GB', [
            offer('Alpha', 'Samsung Galaxy A26 phone', '247.00', '2026-12-01T09:00:00+00:00'),
            offer('Beta', 'Samsung Galaxy A26 phone', '255.00', '2026-12-01T09:01:00+00:00', tier='alternative')])
        save('scout-new', 'Galaxy A26 again', [
            offer('Alpha', 'Samsung Galaxy A26 phone', '239.00', '2026-12-02T10:00:00+00:00'),
            offer('Gamma', 'Sony WH-CH520 headphones', '31.00', '2026-12-02T10:01:00+00:00'),
            offer('Delta', 'Samsung Galaxy A26 phone', '230.00', '2026-12-02T10:02:00+00:00', tier='rejected'),
            offer('Seller', 'Samsung Galaxy A26 phone', '199.00', '2026-12-02T10:03:00+00:00',
                  tier='buyer_listing', outside_directory=True),
            offer('Omega', 'Samsung Galaxy A26 phone', None, '2026-12-02T10:04:00+00:00'),
            offer('Undated', 'Samsung Galaxy A26 phone', '240.00', '', evidence=[])])
        listed = self.client().get('/api/offers').json()
        self.assertEqual([(o['shop'], o['price'], o['read_at'][:10]) for o in listed],
                         [('Gamma', '31.00', '2026-12-02'), ('Alpha', '239.00', '2026-12-02'),
                          ('Beta', '255.00', '2026-12-01')])
        self.assertEqual([o['category'] for o in listed], ['audio', 'phones', 'phones'])
        self.assertEqual({o['request'] for o in listed}, {'Galaxy A26 again', 'Galaxy A26 128GB'})
        self.assertTrue(all(isinstance(o['price'], str) for o in listed))   # money stays a decimal string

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


def basic(password, user='grader'):
    import base64
    return 'Basic ' + base64.b64encode(f'{user}:{password}'.encode('utf-8')).decode('ascii')


class FakeCatalog:
    """Stands in for ShopSearch.ensure_snapshot: records each check and returns the next status."""

    def __init__(self, statuses, calls):
        self.statuses, self.calls = statuses, calls

    def ensure_snapshot(self):
        self.calls.append('check')
        return self.statuses.pop(0) if self.statuses else dict(action='kept')


class HostedDemoTests(unittest.TestCase):
    """The hosted demo (#331, #396): public origin, passcode, catalogue refresh and start-up settings."""
    PASSCODE = 'grader-passcode-2026'
    ORIGIN = 'https://demo.example.org'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def client(self, statuses=('clarify',), seen=None, **kwargs):
        queue = list(statuses)
        seen = [] if seen is None else seen
        app = create_app(budget_factory=None, team_budget_factory=None, runs_dir=self.tmp / 'runs',
                         allowed_hosts=('127.0.0.1:8010',), public_origin=self.ORIGIN,
                         agent_factory=lambda: Scripted(queue, seen), **kwargs)
        return TestClient(app, base_url=self.ORIGIN)

    def test_public_origin_is_accepted_and_others_still_refused(self):
        client = self.client()
        self.assertEqual(client.get('/').status_code, 200)
        ok = client.post('/api/runs', json=dict(text='sony headphones'), headers={'origin': self.ORIGIN})
        self.assertEqual(ok.status_code, 200)
        wait(client, ok.json()['run_id'])
        self.assertEqual(client.post('/api/runs', json=dict(text='sony headphones'),
                                     headers={'origin': 'http://demo.example.org'}).status_code, 403)
        self.assertEqual(client.get('/', headers={'host': 'attacker.example'}).status_code, 403)

    def test_passcode_is_required_on_every_route(self):
        seen = []
        client = self.client(seen=seen, passcode=self.PASSCODE)
        for path in ('/', '/api/saved', '/api/offers', '/api/runs/scout-x'):
            refused = client.get(path)
            self.assertEqual(refused.status_code, 401, path)
            self.assertTrue(refused.headers['www-authenticate'].startswith('Basic '))
        for wrong in (basic('wrong-passcode-123'), 'Bearer ' + self.PASSCODE, 'Basic not-base64!'):
            self.assertEqual(client.get('/', headers={'authorization': wrong}).status_code, 401)
        self.assertEqual(client.post('/api/runs', json=dict(text='sony headphones'),
                                     headers={'origin': self.ORIGIN}).status_code, 401)
        self.assertEqual(seen, [])
        auth = {'authorization': basic(self.PASSCODE)}
        self.assertEqual(client.get('/', headers=auth).status_code, 200)
        run = client.post('/api/runs', json=dict(text='sony headphones'), headers=dict(auth, origin=self.ORIGIN))
        self.assertEqual(run.status_code, 200)
        client.headers.update(auth)
        wait(client, run.json()['run_id'])
        self.assertEqual(len(seen), 1)

    def test_catalogue_is_checked_at_start_up_and_before_each_search(self):
        calls = []
        client = self.client(statuses=['done', 'done'], refresh_catalog=True,
                             catalog_factory=lambda: FakeCatalog([dict(action='fetched')], calls))
        for text in ('sony headphones', 'dell monitor'):
            run = client.post('/api/runs', json=dict(text=text), headers={'origin': self.ORIGIN}).json()['run_id']
            wait(client, run)
        self.assertEqual(calls, ['check', 'check', 'check'])   # start-up, then one per search

    def test_no_catalogue_check_without_a_catalogue_store(self):
        calls = []
        client = self.client(statuses=['done'], catalog_factory=lambda: FakeCatalog([], calls))
        wait(client, client.post('/api/runs', json=dict(text='sony headphones'),
                                 headers={'origin': self.ORIGIN}).json()['run_id'])
        self.assertEqual(calls, [])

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


class FirstMessageWarmUpTests(unittest.TestCase):
    """#658 (Hasan's go/no-go): the first conversation message after a restart took 142 s while its search took 51 s.
    The conversation's search lane does not queue behind the start-up job, so it fetched the catalogue and loaded every
    shop index again, inline and side by side with the start-up warm-up. Now the start-up warms for it too, in the
    background, and a search that arrives meanwhile waits for that one warm-up."""

    def setUp(self):
        import os
        import threading
        from app.scout.conversation_store import DIR_ENV
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        WarmShops.warms, WarmShops.checks, WarmShops.hold = 0, 0, threading.Event()
        self.built = []
        for target, value in (('app.scout.server.ShopSearch', WarmShops), ('app.scout.server.SafeWeb', object),
                              ('app.scout.server.build_runner',
                               lambda design, providers, **kw: self.built.append(kw) or SimpleNamespace(**kw))):
            p = mock.patch(target, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {'TECHSCOUT_ENGINE': 'scout', DIR_ENV: str(self.root / 'conversations')})
        p.start()
        self.addCleanup(p.stop)

    def app(self, **kwargs):
        from tests.test_scout_conversation_reader import Scripted as Reader
        app = create_app(budget_factory=None, team_budget_factory=None, runs_dir=self.root / 'runs',
                         allowed_hosts=('testserver',), conversations=True, conversation_reader=Reader(),
                         provider=SimpleNamespace(settings=SimpleNamespace(max_input_tokens=96_000)), **kwargs)
        self.addCleanup(app.state.conversations.close, 2)
        return app

    def first_search(self, app):
        return app.state.conversations.runner.runner_factory()   # what the search lane calls for the first search

    def test_the_start_up_warms_up_for_the_conversation_and_its_first_search_does_not_load_indexes(self):
        for kwargs in (dict(), dict(refresh_catalog=True, catalog_factory=lambda: WarmShops(None))):
            with self.subTest(kwargs=sorted(kwargs)):
                WarmShops.warms = 0
                WarmShops.hold.set()
                app = self.app(**kwargs)
                self.assertTrue(app.state.warmed.wait(5))
                self.assertEqual(WarmShops.warms, 1)   # at start-up, in the background
                runner = self.first_search(app)
                self.assertEqual(runner.search.weights, 'weights')
                self.assertEqual(WarmShops.warms, 1)
                self.assertEqual(app.state.server_state['warm_inline'], 0)

    def test_a_first_search_during_the_warm_up_waits_for_it_instead_of_loading_the_indexes_again(self):
        import threading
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
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0].search.weights, 'weights')
        self.assertEqual(WarmShops.warms, 1)
        self.assertEqual(app.state.server_state['warm_inline'], 0)
        self.assertEqual(WarmShops.checks, 2)   # the start-up check, then the one before the search: kept, no fetch


if __name__ == '__main__':
    unittest.main()
