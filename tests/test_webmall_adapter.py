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


if __name__ == '__main__':
    unittest.main()
