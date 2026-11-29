"""Offline tests for the WebMall adapter (eval/webmall, issue #312). No network, no Docker, no paid calls.

A synthetic WooCommerce shop stands in for WebMall's local WordPress at http://localhost:8081: it answers
the Store API the way WordPress does (absolute permalinks on the local origin, slashes escaped in JSON)
through httpx2.MockTransport, behind the bridge. The model is a scripted provider.
"""
from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import httpx2

from app.model_provider import ModelResult
from app.scout.agent import RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.storefronts import WooCommerce
from app.scout.web import FetchError
from eval.webmall import run as wm_run
from eval.webmall import score as sc
from eval.webmall.bridge import UNUSED_PUBLIC_ADDRESS, BridgeTransport, Route, make_web, routes
from eval.webmall.registry import webmall_shops
from eval.webmall.tasks import buyer_text, load_gold, load_requests

LOCAL_1 = 'http://localhost:8081'
RYZEN = dict(id=101, name='AMD Ryzen 9 5900X Processor', type='simple', sku='100-100000061WOF',
             permalink=f'{LOCAL_1}/product/amd-ryzen-9-5900x/',
             prices=dict(price='34999', regular_price='34999', currency_code='EUR', currency_minor_unit=2),
             is_in_stock=True, short_description='<p>12 cores, AM4.</p>', description='', attributes=[],
             categories=[dict(name='CPU')])


def wordpress_json(data) -> httpx2.Response:
    # PHP's json_encode escapes slashes: "http:\/\/localhost:8081\/product\/..."
    return httpx2.Response(200, content=json.dumps(data).replace('/', '\\/').encode(),
                           headers={'content-type': 'application/json; charset=UTF-8'})


def local_wordpress(request: httpx2.Request) -> httpx2.Response:
    url, path = str(request.url), request.url.path
    if request.url.host != 'localhost' or request.url.port not in (8081, 8082, 8083, 8084):
        return httpx2.Response(502, text='only the local shops exist here')
    if path == '/robots.txt':
        return httpx2.Response(200, text=f'User-agent: *\nDisallow: /wp-admin/\nAllow: /wp-admin/admin-ajax.php\n'
                                         f'Sitemap: {LOCAL_1}/wp-sitemap.xml\n',
                               headers={'content-type': 'text/plain'})
    if request.url.port != 8081:
        return wordpress_json([])
    if path == '/wp-json/wc/store/v1/products':
        if 'search=' in url and 'ryzen' not in url.lower():
            return wordpress_json([])
        return wordpress_json([RYZEN])
    if path == '/product/ryzen-old':
        return httpx2.Response(301, headers={'location': f'{LOCAL_1}/product/amd-ryzen-9-5900x/'})
    if path == '/product/amd-ryzen-9-5900x/':
        return httpx2.Response(200, text=f'<html><a href="{LOCAL_1}/cart/">Cart</a></html>',
                               headers={'content-type': 'text/html'})
    return httpx2.Response(404, text='not found')


def make_bridge():
    inner = httpx2.MockTransport(local_wordpress)
    return BridgeTransport(routes(), inner=inner)


def web_for(bridge):
    return make_web(bridge, sleep=lambda s: None, min_interval_s=0)


TASK_SETS = [
    dict(id='WEBMALL_FIND_SPECIFIC_PRODUCT_V1', tasks=[
        dict(id='Webmall_Find_Specific_Product_Task1', category='Specific_Product',
             instruction='<instructions>use the solution page {{URL_5}}</instructions>',
             task='Find all offers for the AMD Ryzen 9 5900X.',
             correct_answer=dict(type='string', answers=['{{URL_1}}/product/amd-ryzen-9-5900x/']))]),
    dict(id='WEBMALL_FIND_SUBSTITUTES_V1', tasks=[
        dict(id='Webmall_Find_Substitutes_Task1', category='Substitute',
             task='Find the cheapest alternative for this item on Shop2: {{URL_2}}/product/some-cooler/',
             correct_answer=dict(type='string', answers=['{{URL_3}}/product/other-cooler/'])),
        dict(id='Webmall_Find_Substitutes_Task6', category='Substitute', task='Add a substitute to the cart.',
             correct_answer=dict(type='cart', answers=['{{URL_4}}/product/x/']))]),
    dict(id='WEBMALL_CHECKOUT_V1', tasks=[
        dict(id='Webmall_Checkout_Task1', category='Checkout', task='Buy {{URL_1}}/product/y/ for {{name}}.',
             correct_answer=dict(type='checkout', answers=['{{URL_1}}/product/y/']))]),
]


class BridgeTests(unittest.TestCase):
    def test_only_stand_in_hosts_resolve(self):
        bridge = make_bridge()
        self.assertEqual(bridge.resolve('webmall-1.test', 443), [UNUSED_PUBLIC_ADDRESS])
        for host, port in (('example.com', 443), ('localhost', 443), ('webmall-1.test', 80)):
            with self.subTest(host=host), self.assertRaises(OSError):
                bridge.resolve(host, port)
        with self.assertRaises(FetchError) as caught:
            web_for(bridge).get('https://example.com/')
        self.assertEqual(caught.exception.code, 'DNS')
        self.assertEqual(bridge.forwarded, [])

    def test_routes_accept_only_test_hosts_and_loopback_origins(self):
        for host, local in (('webmall-1.test', 'http://10.0.0.5:8081'), ('webmall-1.test', 'http://shop.example'),
                            ('evil.example', LOCAL_1), ('webmall-1.test', LOCAL_1 + '/wp')):
            with self.subTest(host=host, local=local), self.assertRaises(ValueError):
                Route(host, local)
        self.assertEqual(Route('webmall-1.test', 'http://127.0.0.1:8081').stand_in, 'https://webmall-1.test')

    def test_store_api_search_and_product_read_through_safeweb(self):
        bridge = make_bridge()
        shop = webmall_shops()[0]
        woo = WooCommerce(web_for(bridge), shop)
        hits = woo.search('ryzen 9 5900x')
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].url, 'https://webmall-1.test/product/amd-ryzen-9-5900x/')
        self.assertEqual((hits[0].price, hits[0].currency), (Decimal('349.99'), 'EUR'))
        product = woo.product(hits[0].url)
        self.assertEqual(product.url, 'https://webmall-1.test/product/amd-ryzen-9-5900x/')
        self.assertEqual(product.variants[0].price, Decimal('349.99'))
        # robots.txt, search and the product read all went to the local origin, never anywhere else.
        self.assertTrue(all(u.startswith(LOCAL_1 + '/') for u in bridge.forwarded))
        self.assertIn(f'{LOCAL_1}/robots.txt', bridge.forwarded)

    def test_redirects_and_page_links_are_rewritten(self):
        bridge = make_bridge()
        page = web_for(bridge).get('https://webmall-1.test/product/ryzen-old')
        self.assertEqual(page.final_url, 'https://webmall-1.test/product/amd-ryzen-9-5900x/')
        self.assertIn('https://webmall-1.test/cart/', page.text())
        self.assertNotIn('localhost', page.text())

    def test_safeweb_rules_still_apply_before_the_bridge(self):
        bridge = make_bridge()
        web = web_for(bridge)
        for url, code in (('https://webmall-1.test/cart/', 'DENIED_PATH'),
                          ('https://webmall-1.test/checkout/', 'DENIED_PATH'),
                          ('https://webmall-1.test/?add-to-cart=101', 'DENIED_PATH'),
                          ('http://webmall-1.test/', 'BAD_URL'), (f'{LOCAL_1}/', 'BAD_URL')):
            with self.subTest(url=url), self.assertRaises(FetchError) as caught:
                web.get(url)
            self.assertEqual(caught.exception.code, code)
        self.assertEqual(bridge.forwarded, [])

    def test_bridge_forwards_reads_only_and_refuses_other_hosts(self):
        bridge = make_bridge()
        post = bridge.handle_request(httpx2.Request('POST', 'https://webmall-1.test/wp-json/wc/store/v1/cart/add-item'))
        self.assertEqual(post.status_code, 405)
        with self.assertRaises(httpx2.ConnectError):
            bridge.handle_request(httpx2.Request('GET', 'https://example.com/'))
        self.assertEqual(bridge.forwarded, [])

    def test_probe_reports_a_readable_shop(self):
        rows = wm_run.probe(make_bridge())
        first = rows[0]
        self.assertTrue(first['ok'], first)
        self.assertEqual(first['currency'], 'EUR')
        # The synthetic shops 2-4 list nothing, so the probe says so instead of passing them.
        self.assertFalse(any(r['ok'] for r in rows[1:]))


class TaskTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'task_sets.json'
        self.path.write_text(json.dumps(TASK_SETS), encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def test_requests_carry_no_answers_and_use_stand_in_urls(self):
        tasks = {t.id: t for t in load_requests(self.path)}
        sub = tasks['Webmall_Find_Substitutes_Task1']
        self.assertEqual(sub.text, 'Find the cheapest alternative for this item on TechTalk: '
                                   'https://webmall-2.test/product/some-cooler/')
        self.assertEqual((sub.group, sub.category_name, sub.in_scope),
                         ('Vague Product Search', 'Find Substitutes', True))
        self.assertFalse(tasks['Webmall_Find_Substitutes_Task6'].in_scope)   # needs add-to-cart
        self.assertFalse(tasks['Webmall_Checkout_Task1'].in_scope)
        request = tasks['Webmall_Find_Specific_Product_Task1'].request()
        self.assertEqual(set(request), {'id', 'text', 'mode', 'destination', 'category'})
        self.assertNotIn('URL_', json.dumps([t.request() for t in tasks.values()]))
        self.assertNotIn('solution page', request['text'])

    def test_plan_alternates_designs_and_skips_action_tasks(self):
        steps = wm_run.plan(load_requests(self.path))
        self.assertEqual(steps, [('Webmall_Find_Specific_Product_Task1', 'A'),
                                 ('Webmall_Find_Specific_Product_Task1', 'C'),
                                 ('Webmall_Find_Substitutes_Task1', 'C'), ('Webmall_Find_Substitutes_Task1', 'A')])

    def test_a_byte_order_mark_is_accepted(self):
        self.path.write_text('﻿' + json.dumps(TASK_SETS), encoding='utf-8')   # PowerShell Out-File
        self.assertEqual(len(load_requests(self.path)), 4)

    def test_gold_keeps_placeholders(self):
        self.assertEqual(load_gold(self.path)['Webmall_Find_Specific_Product_Task1'],
                         ['{{URL_1}}/product/amd-ryzen-9-5900x/'])
        self.assertEqual(buyer_text('see {{URL_4}}/x on Shop4'), 'see https://webmall-4.test/x on Hardware Cafe')


class ScoreTests(unittest.TestCase):
    def test_urls_normalize_to_placeholders(self):
        for url in ('https://webmall-1.test/product/a/', 'https://webmall-1.test/product/a?attribute_pa=x',
                    '{{URL_1}}/product/a/', f'{LOCAL_1}/product/a/', 'https://WEBMALL-1.test/product/%61'):
            with self.subTest(url=url):
                self.assertEqual(sc.normalize(url), '{{URL_1}}/product/a')
        self.assertNotEqual(sc.normalize('https://webmall-2.test/product/a'), '{{URL_1}}/product/a')

    def test_webmall_formula(self):
        # Task 1: one of two expected offers; task 2: nothing submitted (precision 0, as in WebMall).
        out = sc.combine([sc.task_scores({'a', 'b'}, {'a'}), sc.task_scores({'c'}, set())])
        self.assertEqual((out['cr'], out['p'], out['r']), (0.0, 0.5, 0.25))
        self.assertAlmostEqual(out['f1'], 2 * 0.5 * 0.25 / 0.75)
        self.assertEqual(sc.task_scores({'a'}, {'a'}), (1, 1.0, 1.0))
        self.assertEqual(sc.task_scores({'a'}, {'a', 'x'})[0], 0)   # an extra offer fails completion

    def test_group_is_the_mean_of_its_categories(self):
        rows = [dict(group='G', category_name='one', gold={'a'}, model={'a'}),
                dict(group='G', category_name='two', gold={'b'}, model={'b'}),
                dict(group='G', category_name='two', gold={'c'}, model=set())]
        group = sc.aggregate(rows)['groups']['G']
        self.assertAlmostEqual(group['cr'], (1.0 + 0.5) / 2)   # not 2/3, the task-weighted mean
        self.assertEqual(group['n'], 3)

    def test_submission_rules(self):
        report = dict(offers=[dict(tier='best', url='https://webmall-1.test/product/a/'),
                              dict(tier='alternative', url='https://webmall-2.test/product/b/'),
                              dict(tier='unavailable', url='https://webmall-3.test/product/c/'),
                              dict(tier='rejected', url='https://webmall-4.test/product/d/')])
        self.assertEqual(sc.submitted(report, 'best'), {'{{URL_1}}/product/a'})
        self.assertEqual(len(sc.submitted(report, 'shown')), 2)
        self.assertEqual(len(sc.submitted(report, 'listed')), 3)


class ScriptedProvider:
    settings = SimpleNamespace(max_input_tokens=96_000)

    def __init__(self, steps):
        self.steps = list(steps)

    def generate(self, instructions, data, output, *, budget, cancelled=None):
        item = self.steps.pop(0) if self.steps else 'timeout'
        if isinstance(item, str):
            return ModelResult(item, None, dict(billing='not_sent'))
        return ModelResult('completed', output.model_validate(item), dict(actual_usd='0.002', billing='known'))


def call(**c):
    return dict(dict(tool=None, query=None, url=None, terms=None, shop_ids=None), **c)


class EndToEndTests(unittest.TestCase):
    def test_design_a_answer_is_scored_against_webmall_gold(self):
        """Search, pre-open, final answer, code checker, scorer: the whole adapter path with a scripted model."""
        bridge = make_bridge()
        web = web_for(bridge)
        with tempfile.TemporaryDirectory() as empty:
            search = ShopSearch(web, webmall_shops(), cache_dir=Path(empty))
            offer = dict(obs='P1', variant_id='101', identity='exact', identity_reason='same model and part number',
                         condition='unknown', condition_quote=None, condition_obs=None, requirements=[],
                         delivery_obs=None, delivery_quote=None, delivery_fee_usd=None,
                         free_delivery_over_usd=None, vat_quote=None, price_quote=None)
            steps = [dict(notes='search', calls=[call(tool='search', query='ryzen 9 5900x')], final=None),
                     dict(notes='done', calls=[], final=dict(status='offers', request_kind='exact',
                                                             message='E-Store Athletes lists it.', offers=[offer],
                                                             question=None, budget_max_usd=None))]
            agent = ScoutAgent(ScriptedProvider(steps), web=web, search=search, config=RunConfig(max_turns=3))
            result = agent.run(dict(text='Find all offers for the AMD Ryzen 9 5900X.'))
        self.assertEqual(result.status, 'offers')
        best = result.offers[0]
        self.assertEqual((best.tier, best.shop_id, best.price, best.currency),
                         ('best', 'webmall_1', Decimal('349.99'), 'EUR'))
        self.assertIn('price is in EUR, not USD', best.gaps)   # the checker's own wording, unchanged
        report = json.loads(json.dumps(result.public(), default=str))
        gold = {sc.normalize(u) for u in TASK_SETS[0]['tasks'][0]['correct_answer']['answers']}
        self.assertEqual(sc.task_scores(gold, sc.submitted(report)), (1, 1.0, 1.0))


SPECIFIC, SUBSTITUTE = 'Webmall_Find_Specific_Product_Task1', 'Webmall_Find_Substitutes_Task1'


def scripted_result(*call_statuses, status='offers'):
    """A finished scout run whose model calls ended with these statuses (the fields run_all reads)."""
    calls = [dict(turn=n + 1, attempt=1, status=s) for n, s in enumerate(call_statuses)]
    return SimpleNamespace(status=status, seconds=1.0, model_calls=calls, spend={}, retailer_requests=0, offers=[],
                           public=lambda: dict(status=status, offers=[], model_calls=calls))


class ScriptedRunner:
    def __init__(self, results):
        self.results, self.ran = list(results), []

    def run(self, request):
        self.ran.append(request['id'])
        return self.results.pop(0)


class ResumeTests(unittest.TestCase):
    """Interrupted attempts are kept apart, run again on resume, and never scored (review on #343)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / 'task_sets.json').write_text(json.dumps(TASK_SETS), encoding='utf-8')
        self.tasks = load_requests(root / 'task_sets.json')
        self.gold = load_gold(root / 'task_sets.json')
        self.out = root / 'out'

    def tearDown(self):
        self.tmp.cleanup()

    def run_once(self, *results):
        runner, logs = ScriptedRunner(results), []
        with mock.patch.object(wm_run, 'build', lambda *a, **k: runner):
            code = wm_run.run_all(self.tasks, self.out, None, {}, {}, arms=('A',), sleep=lambda s: None,
                                  stamp=lambda: 'T', log=logs.append)
        return code, runner.ran, logs

    def files(self):
        return sorted(p.name for p in (self.out / 'A').glob('*.json'))

    def score(self, **kw):
        return wm_run.score_reports(self.tasks, self.gold, self.out, arms=('A',), **kw)

    def test_a_credit_interrupted_attempt_is_run_again_after_a_top_up(self):
        code, ran, logs = self.run_once(scripted_result('completed', 'insufficient_credits'))
        self.assertEqual((code, ran), (2, [SPECIFIC]))   # stops: every later call would be refused
        self.assertEqual(self.files(), [f'{SPECIFIC}.interrupted.json'])
        self.assertIn('insufficient credits', logs[-1])
        row = json.loads((self.out / 'rows.jsonl').read_text(encoding='utf-8').splitlines()[-1])
        self.assertEqual((row['status'], row['reason'], row['scout_status']),
                         ('interrupted', 'insufficient_credits', 'offers'))
        with self.assertRaises(SystemExit) as caught:
            self.score()
        self.assertIn('2 in-scope reports are missing, 1 of them interrupted', str(caught.exception))

        code, ran, _ = self.run_once(scripted_result('completed'), scripted_result('completed'))
        self.assertEqual((code, ran), (0, [SPECIFIC, SUBSTITUTE]))   # the interrupted task is run again
        self.assertEqual(self.files(), [f'{SPECIFIC}.interrupted.json', f'{SPECIFIC}.json', f'{SUBSTITUTE}.json'])
        self.assertEqual(self.run_once()[:2], (0, []))   # finished runs are never repeated
        summary = self.score()
        self.assertEqual((summary['partial'], summary['interrupted_excluded'], summary['rerun_after_interruption']),
                         (False, 0, 1))
        self.assertEqual(summary['designs']['A']['scored'], 2)

    def test_a_refused_key_or_ledger_reservation_also_stops_the_run(self):
        for status in ('access_denied', 'budget_denied'):
            with self.subTest(status=status):
                code, ran, _ = self.run_once(scripted_result(status, status='no_match'))
                self.assertEqual((code, ran), (2, [SPECIFIC]))
                self.assertEqual(self.files(), [f'{SPECIFIC}.interrupted.json'])
                (self.out / 'A' / f'{SPECIFIC}.interrupted.json').unlink()

    def test_failures_the_scout_handles_itself_are_scored_answers(self):
        handled = ('timeout', 'rate_limited', 'provider_unavailable', 'malformed_response', 'input_too_large')
        code, ran, _ = self.run_once(scripted_result(*handled, status='no_match'), scripted_result('completed'))
        self.assertEqual((code, ran), (0, [SPECIFIC, SUBSTITUTE]))
        self.assertEqual(self.files(), [f'{SPECIFIC}.json', f'{SUBSTITUTE}.json'])
        design = self.score()['designs']['A']
        self.assertEqual((design['scored'], design['runs_with_failed_model_calls']), (2, 1))
        self.assertEqual(design['all']['groups']['Specific Product Search']['cr'], 0.0)   # an empty answer fails

    def test_a_call_error_is_interrupted_without_stopping_and_left_out_of_a_partial_score(self):
        code, ran, _ = self.run_once(scripted_result('error:OperationalError'), scripted_result('completed'))
        self.assertEqual((code, ran), (0, [SPECIFIC, SUBSTITUTE]))   # like a crashed design A run
        self.assertEqual(self.files(), [f'{SPECIFIC}.interrupted.json', f'{SUBSTITUTE}.json'])
        summary = self.score(allow_missing=True)
        self.assertEqual((summary['partial'], summary['missing'], summary['interrupted_excluded']), (True, 1, 1))
        self.assertEqual(summary['designs']['A']['scored'], 1)
        self.assertNotIn('Specific Product Search', summary['designs']['A']['all']['groups'])
        logs = []
        wm_run.print_table(summary, log=logs.append)
        self.assertIn('PARTIAL RUN: 1 reports left out, 1 of them interrupted', logs[0])

    def test_reports_saved_by_the_old_adapter_or_cut_off_are_set_aside_and_run_again(self):
        folder = self.out / 'A'
        folder.mkdir(parents=True)
        old = dict(status='no_match', offers=[], model_calls=[dict(status='insufficient_credits')])
        (folder / f'{SPECIFIC}.json').write_text(json.dumps(old), encoding='utf-8')
        (folder / f'{SUBSTITUTE}.json').write_text('{"status": "off', encoding='utf-8')   # cut off mid-write
        summary = self.score(allow_missing=True)
        self.assertEqual((summary['missing'], summary['interrupted_excluded'], summary['designs']['A']['scored']),
                         (2, 1, 0))
        code, ran, _ = self.run_once(scripted_result('completed'), scripted_result('completed'))
        self.assertEqual((code, ran), (0, [SPECIFIC, SUBSTITUTE]))
        self.assertEqual(self.files(), [f'{SPECIFIC}.interrupted.json', f'{SPECIFIC}.json',
                                        f'{SUBSTITUTE}.interrupted.json', f'{SUBSTITUTE}.json'])
        self.assertEqual(self.score()['rerun_after_interruption'], 2)

    def test_the_scout_agent_reports_credit_failures_in_the_shape_run_all_checks(self):
        """Design A with a provider that is out of credit, through the real build() and bridge."""
        logs = []
        code = wm_run.run_all(self.tasks, self.out, make_bridge(), dict(loop=ScriptedProvider(['insufficient_credits'])),
                              {}, arms=('A',), ids=[SPECIFIC], sleep=lambda s: None, log=logs.append)
        self.assertEqual(code, 2)
        self.assertEqual(self.files(), [f'{SPECIFIC}.interrupted.json'])
        report = json.loads((self.out / 'A' / f'{SPECIFIC}.interrupted.json').read_text(encoding='utf-8'))
        self.assertEqual(report['model_calls'][0]['status'], 'insufficient_credits')
        self.assertTrue(report['fallback'])


if __name__ == '__main__':
    unittest.main()
