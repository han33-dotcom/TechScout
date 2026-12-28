"""The Failure Matrix (docs/failure-matrix.md, #389): one offline end-to-end test per realistic failure.

Each test drives a whole buyer run (the scout agent, design A, or the team, design C) or a whole catalogue
refresh against synthetic shops served by httpx2.MockTransport, with a scripted model. It asserts what the
buyer (or the catalogue's health check) sees, and, where the failure has side effects, the final state in a
fixture ledger (SQLite, or the disposable TEST_DATABASE_URL Postgres in CI) and a fixture catalogue store.
No retailer, live ledger, catalogue database or paid model is contacted.

The two harder variations are failures after partial success:
- ``ProviderTimeoutAfterPartialSuccess``: the model provider times out after pages were read and spend was
  booked. Every model call is booked exactly once, no page is read twice, and the buyer gets either the
  complete verified answer or a clearly labelled partial one, never a duplicate or a zero amount.
- ``RefreshKilledMidShop``: a catalogue refresh is killed part way through a shop. On restart each listing is
  stored once, the last good snapshot stays readable, and the health check reports what happened.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import itertools
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

import httpx2

from app.accounting import LIMITS, Ledger, ShopLimits
from app.model_provider import JobBudget, ModelResult
from app.openrouter import OpenRouterConfig, OpenRouterProvider
from app.scout import catalog_health as health
from app.scout import catalog_refresh as cr
from app.scout import catalog_store as cs
from app.scout import web as web_mod
from app.scout.agent import RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.pipeline import ScoutPipeline
from app.scout.shops import Shop
from app.scout.web import SafeWeb
from app.storage import Storage

from tests.test_scout import ALPHA, NOW, PUBLIC, handler as alpha_handler
from tests.test_scout import isolate_catalogue_cache as setUpModule  # no real var/scout-catalog (#326)
from tests.test_scout_catalog_refresh import ALLOW, Clock, jsonld_page
from tests.test_scout_catalogue_first import Folder
from tests.test_storage import migrate

D = Decimal
REQ = dict(text='New black Sony WH-CH520 headphones', mode='delivery', destination='Batroun')
ALPHA_URL = 'https://alpha.example/products/sony-ch520'

# ---- synthetic shops ----------------------------------------------------------------------------------
SLOW = Shop('slow', 'Slow Shop', 'https://slow.example', platform='shopify', currency='USD', provenance='test')
BUSY = Shop('busy', 'Busy Shop', 'https://busy.example', platform='html', currency='USD', provenance='test')
WALLED = Shop('walled', 'Walled Shop', 'https://walled.example', platform='html', currency='USD', provenance='test')
GUARD = Shop('guard', 'Guarded Shop', 'https://guard.example', platform='html', currency='USD', provenance='test')
CHANGED = Shop('changed', 'Changed Shop', 'https://changed.example', platform='html', currency='USD',
               provenance='test')
CHEAP = Shop('cheap', 'Cheap Shop', 'https://cheap.example', platform='html', currency='USD', provenance='test')
SHOPS = [ALPHA, SLOW, BUSY, WALLED, GUARD, CHANGED, CHEAP]

CH520_PAGE = jsonld_page('Sony WH-CH520 Wireless Headphones Black', '45.00')
CHANGED_PAGE = ('<html><head><title>Sony WH-CH520</title></head><body><h1>Sony WH-CH520 Wireless Headphones</h1>'
                '<p>Price on request. Call us on +961 1 000000.</p></body></html>')
CHALLENGE = ('<html><head><title>Just a moment...</title></head><body>'
             '<meta http-equiv="refresh" content="0;/.well-known/sgcaptcha/"></body></html>')


def shops_handler(request: httpx2.Request) -> httpx2.Response:
    host, path = request.url.host, request.url.path
    if host == 'slow.example':
        raise httpx2.ReadTimeout('the shop did not answer', request=request)
    if host == 'busy.example':
        if path == '/robots.txt':
            return httpx2.Response(404)
        return httpx2.Response(429, headers={'Retry-After': '1'}, text='slow down')
    if host == 'walled.example':
        if path == '/robots.txt':
            return httpx2.Response(200, text='User-agent: *\nDisallow: /p/\n')
        return httpx2.Response(200, text=CH520_PAGE, headers={'content-type': 'text/html'})
    if host == 'guard.example':
        if path == '/robots.txt':
            return httpx2.Response(404)
        return httpx2.Response(202, text=CHALLENGE, headers={'content-type': 'text/html'})
    if host == 'changed.example':
        if path == '/robots.txt':
            return httpx2.Response(404)
        return httpx2.Response(200, text=CHANGED_PAGE, headers={'content-type': 'text/html'})
    if host == 'cheap.example':
        if path == '/robots.txt':
            return httpx2.Response(404)
        return httpx2.Response(200, text=jsonld_page('Sony WH-CH520 Wireless Headphones Black', '0.10'),
                               headers={'content-type': 'text/html'})
    return alpha_handler(request)


class Recorder:
    """The shops' side of the wire: every request that reached a synthetic shop, in order."""

    def __init__(self, inner=shops_handler):
        self.inner, self.seen, self.lock = inner, [], threading.Lock()

    def __call__(self, request):
        with self.lock:
            self.seen.append((request.method, str(request.url)))
        return self.inner(request)

    def count(self, fragment: str) -> int:
        return sum(1 for _, url in self.seen if fragment in url)


def make_web(recorder: Recorder, **kw) -> SafeWeb:
    options = dict(sleep=lambda s: None, min_interval_s=0, wall_clock=lambda: NOW)
    options.update(kw)
    return SafeWeb(transport=httpx2.MockTransport(recorder), resolver=lambda h, p: [PUBLIC], **options)


# ---- a scripted model -----------------------------------------------------------------------------------
def call(tool, **kw):
    return dict(dict(tool=tool, query=None, url=None, terms=None, shop_ids=None), **kw)


def step(notes, calls=(), final=None):
    return dict(notes=notes, calls=list(calls), final=final)


def product_results(data):
    """Every product the model has been shown so far: (obs, url, variants), from opens and search details."""
    out = []

    def walk(node):
        if isinstance(node, dict):
            if str(node.get('obs', '')).startswith('P') and node.get('variants') is not None:
                out.append(node)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(data.get('turns', []))
    return out


def offer_for(data, host, **overrides):
    """The claim a model would write for the first product it saw on ``host`` (first variant in stock)."""
    product = next(p for p in product_results(data) if host in (p.get('url') or ''))
    variant = next((v for v in product['variants'] if 'Black' in (v.get('title') or '')), product['variants'][0])
    return claim_for(overrides.pop('obs', product['obs']), variant['variant_id'], **overrides)


def claim_for(obs, variant_id, **overrides):
    base = dict(obs=obs, variant_id=variant_id, identity='exact', identity_reason='same model',
                condition='new', condition_quote='Brand New', condition_obs=None, requirements=[],
                delivery_obs=None, delivery_quote=None, delivery_fee_usd=None, free_delivery_over_usd=None,
                vat_quote=None, price_quote=None)
    base.update(overrides)
    return base


def finish(message, offers, status='offers'):
    return dict(status=status, request_kind='exact', message=message, offers=offers, question=None,
                budget_max_usd=None)


class Scripted:
    """A model that answers from a script: a dict, a function of the data it is shown, or a status string
    (the provider failed). It records the data of every call."""
    settings = SimpleNamespace(max_input_tokens=96_000)

    def __init__(self, steps, on_call=None):
        self.steps, self.seen, self.on_call = list(steps), [], on_call

    def generate(self, instructions, data, output, *, budget, cancelled=None):
        data = json.loads(json.dumps(data, default=str))
        self.seen.append(data)
        if self.on_call:
            self.on_call()
        item = self.steps.pop(0) if self.steps else 'timeout'
        if callable(item):
            item = item(data)
        if isinstance(item, str):
            return ModelResult(item, None, dict(billing='not_sent'))
        return ModelResult('completed', output.model_validate(item), dict(actual_usd='0.002', billing='known'))


def agent(provider, shops=SHOPS, recorder=None, *, budget_factory=None, clock=time.monotonic, search=None,
          web_options=None, **config):
    w = make_web(recorder or Recorder(), **(web_options or {}))
    return ScoutAgent(provider, web=w, search=search or ShopSearch(w, shops), budget_factory=budget_factory,
                      clock=clock, config=RunConfig(**dict(dict(max_turns=5), **config)))


def tiers(result):
    return [(o.shop_id, o.tier, o.price, o.complete) for o in result.offers]


# ---- the OpenRouter adapter over a fake wire, booking in a fixture ledger --------------------------------
ROUTE = dict(model='openai/gpt-6.1-sol', provider='openai',
             supported_parameters=['max_tokens', 'response_format', 'structured_outputs', 'reasoning', 'tools'],
             rates=dict(input='0.5', cached='0.05', cache_write='0.6', output='2'))
BOUND = D('0.0676')  # (96,000 * 0.6 + 5,000 * 2) / 1e6: one call's reservation (input at the highest input rate)
COST = D('0.0004')   # what one completed call is billed


def router_config(**changes):
    data = dict(enabled=True, routes=[ROUTE], max_input_tokens=96_000, max_output_tokens=5_000, timeout_seconds=10,
                pricing_checked_on='2026-11-17')
    data.update(changes)
    return OpenRouterConfig.model_validate(data)


class Wire:
    """OpenRouter's side: answers queued replies, in order. An item is a model step (dict or function of the
    request data), an exception to raise (a timeout, a lost connection), ('hang', seconds) to stay silent,
    ('http', status) for an HTTP error such as 402, or ('raw', text) for a reply whose content is not the
    requested JSON."""

    def __init__(self, items, watch: Recorder | None = None):
        self.items, self.sent, self.ids, self.payloads = list(items), [], itertools.count(1), []
        self.watch, self.failed_at = watch, []   # shop requests made when each failure happened

    def __call__(self, payload):
        data = json.loads(payload['messages'][1]['content'])
        self.sent.append(data)
        self.payloads.append(payload)
        item = self.items.pop(0) if self.items else httpx2.ReadTimeout('no more replies')
        if callable(item):
            item = item(data)
        if isinstance(item, BaseException):
            if self.watch is not None:
                self.failed_at.append(len(self.watch.seen))
            raise item
        if isinstance(item, tuple) and item[0] == 'hang':
            time.sleep(item[1])
            item = step('late', final=finish('late', []))
        if isinstance(item, tuple) and item[0] == 'http':
            request = httpx2.Request('POST', 'https://openrouter.ai/api/v1/chat/completions')
            raise httpx2.HTTPStatusError('provider refusal', request=request,
                                         response=httpx2.Response(item[1], request=request, content=b'{}'))
        content = item[1] if isinstance(item, tuple) and item[0] == 'raw' else json.dumps(item)
        return dict(id=f'gen-{next(self.ids)}', object='chat.completion', created=1, model=ROUTE['model'],
                    choices=[dict(index=0, finish_reason='stop', message=dict(role='assistant', content=content))],
                    usage=dict(prompt_tokens=400, completion_tokens=100, total_tokens=500, cost=COST, is_byok=False),
                    openrouter_metadata=dict(endpoints=dict(available=[dict(model=ROUTE['model'], provider='openai',
                                                                            selected=True)]),
                                             attempts=[dict(provider='openai', model=ROUTE['model'], status=200)]))


class LedgerCase(unittest.TestCase):
    """A fixture ledger: SQLite in a temporary folder, or the disposable TEST_DATABASE_URL Postgres in CI."""

    def setUp(self):
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)
        self.tmp = self.enterContext(TemporaryDirectory())
        self.url = os.environ.get('TEST_DATABASE_URL') or f'sqlite:///{Path(self.tmp) / "ledger.db"}'
        migrate(self.url, 'base')
        migrate(self.url)
        self.storage = Storage(self.url, Path(self.tmp) / 'evidence')
        self.addCleanup(migrate, self.url, 'base')
        self.addCleanup(self.storage.engine.dispose)
        self.ledger = Ledger(self.storage, 'failure-matrix', fixture=True)
        self.ledger.provision()

    def budget_factory(self, run_id):
        job = self.ledger.open_job(run_id, 'buyer')
        return JobBudget(job, seconds=25), job

    def router(self, items, watch=None, **config):
        self.wire = Wire(items, watch)
        return OpenRouterProvider(router_config(**config), client=self.wire)

    def attempts(self, run_id):
        return self.ledger.job_attempts(run_id)

    def statuses(self, run_id):
        return Counter(a['status'] for a in self.attempts(run_id))


def search_alpha(data):
    return step('search', [call('search', query='sony wh-ch520', shop_ids=['alpha'])])


def open_alpha(data):
    return step('open', [call('open', url=ALPHA_URL)])


def final_alpha(data):
    return step('done', final=finish('Alpha Shop has the black pair at USD 42.00.', [offer_for(data, 'alpha.example')]))


# =========================================================================================================
# Rows of the matrix
# =========================================================================================================
class ShopFailureRows(unittest.TestCase):
    def setUp(self):
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)
        self.wire = Recorder()

    def run_agent(self, steps, shops=SHOPS, **kw):
        a = agent(Scripted(steps), shops, self.wire, **kw)
        return a, a.run(dict(REQ))

    def test_shop_timeout_other_shops_still_answer(self):
        """F1. One shop never answers. The search goes on with the others and the buyer gets their offer."""
        _, result = self.run_agent([
            step('search', [call('search', query='sony wh-ch520')]),
            final_alpha])
        self.assertEqual(result.status, 'offers')
        self.assertEqual(tiers(result), [('alpha', 'best', D('42.00'), True)])
        self.assertEqual(result.searches[0]['failed'].get('slow'), 'TIMEOUT')
        self.assertFalse(result.fallback)
        self.assertGreater(self.wire.count('slow.example'), 0)
        self.assertNotIn('Slow Shop', result.message)

    def test_rate_limited_shop_is_asked_once_more_then_left_out(self):
        """F2. A shop answers 429 "slow down" (Retry-After: 1). Each read is asked once more after the pause;
        a second refused episode rests the shop, and a third open sends nothing. The buyer gets the other
        shop's verified offer and nothing from the shop that refused."""
        url = 'https://busy.example/p/sony-ch520'
        clock = Clock()
        clock.t = time.monotonic()   # the tools' read deadline is on the real monotonic clock

        def model_turn():   # each model call takes 10 s, so the refusals are separate episodes
            clock.t += 10
        a = agent(Scripted([
            step('open both', [call('open', url=ALPHA_URL), call('open', url=url)]),
            step('open again', [call('open', url=url)]),
            step('and again', [call('open', url=url)]),
            final_alpha], on_call=model_turn), SHOPS, self.wire,
            web_options=dict(clock=clock, sleep=clock.sleep))
        result = a.run(dict(REQ))
        errors = [r['result'].get('error') for t in a.provider.seen[-1]['turns'] for r in t['results']
                  if 'busy.example' in json.dumps(r['call'])]
        self.assertEqual(errors, ['RATE_LIMITED', 'RATE_LIMITED', 'RESTING'])
        self.assertEqual(self.wire.count('busy.example/p/'), 4)   # two reads, each with its one retry
        # the shop's Retry-After was waited out (the fake clock starts at the real uptime: compare with a tolerance)
        self.assertTrue(any(abs(s - 1.0) < 1e-6 for s in clock.slept), clock.slept)
        self.assertEqual(tiers(result), [('alpha', 'best', D('42.00'), True)])

    def test_robots_disallow_is_obeyed(self):
        """F3. robots.txt forbids the product page. It is never requested, and a claim citing it is dropped."""
        url = 'https://walled.example/p/sony-ch520'
        a, result = self.run_agent([
            step('open', [call('open', url=url)]),
            # The model claims an offer anyway, citing an observation that was never made.
            step('done', final=finish('Walled Shop sells it for USD 45.', [claim_for('P1', '-')]))])
        self.assertEqual(self.wire.count('walled.example/p/'), 0)
        self.assertEqual(self.wire.count('walled.example/robots.txt'), 1)
        [res] = a.provider.seen[-1]['turns'][0]['results']
        self.assertEqual(res['result']['error'], 'ROBOTS')
        self.assertEqual(result.offers, [])
        self.assertEqual(result.status, 'no_match')
        self.assertNotIn('USD 45', result.message)   # the model's unsupported amount was replaced

    def test_bot_challenge_is_never_bypassed(self):
        """F4. A shop answers with a bot challenge. One request, no second try by another route, no offer."""
        url = 'https://guard.example/p/sony-ch520'
        a, result = self.run_agent([
            step('open', [call('open', url=url), call('open', url=ALPHA_URL)]),
            step('open again', [call('read', url=url, terms=['price'])]),
            final_alpha])
        self.assertEqual(self.wire.count('guard.example/p/'), 2)   # once per tool call the model made; no retries
        results = [r['result'] for t in a.provider.seen[-1]['turns'] for r in t['results']
                   if 'guard.example' in json.dumps(r['call'])]
        self.assertEqual([r.get('error') for r in results], ['BOT_CHALLENGE', 'BOT_CHALLENGE'])
        self.assertEqual([m for m, u in self.wire.seen if 'guard.example' in u], ['GET'] * 3)   # robots + 2
        self.assertEqual(tiers(result), [('alpha', 'best', D('42.00'), True)])

    def test_changed_page_without_a_price_never_gets_an_invented_price(self):
        """F5. A shop's page changed and no longer carries a price. The model's quoted price is not on the
        page, so the offer is dropped; no price is invented and the buyer is told nothing was confirmed."""
        url = 'https://changed.example/p/sony-ch520'
        a, result = self.run_agent([
            step('open', [call('open', url=url)]),
            lambda data: step('done', final=finish('Changed Shop has it at USD 45.00.', [claim_for(
                data['turns'][0]['results'][0]['result']['obs'], '-', condition='unknown', condition_quote=None,
                price_quote='USD 45.00')]))])
        [res] = a.provider.seen[-1]['turns'][0]['results']
        self.assertEqual(res['result']['kind'], 'page')   # no structured product data on the page
        self.assertEqual(result.offers, [])
        self.assertEqual(result.status, 'no_match')
        self.assertNotIn('45', result.message)
        self.assertTrue(any('not verified' in w for w in result.warnings))

    def test_placeholder_price_is_shown_with_the_doubt_and_never_confirmed(self):
        """F9. A shop lists the product at USD 0.10. It stays visible with the doubt named but is never
        complete; the real offer is the verified one."""
        cheap = 'https://cheap.example/p/sony-ch520'
        _, result = self.run_agent([
            step('open', [call('open', url=ALPHA_URL), call('open', url=cheap)]),
            lambda data: step('done', final=finish('Two shops have it.', [
                offer_for(data, 'alpha.example'),
                offer_for(data, 'cheap.example', condition_quote='NewCondition')]))])
        by_shop = {o.shop_id: o for o in result.offers}
        self.assertTrue(by_shop['alpha'].complete)
        self.assertEqual(by_shop['cheap'].price, D('0.10'))
        self.assertFalse(by_shop['cheap'].complete)
        self.assertTrue(any('placeholder' in g for g in by_shop['cheap'].gaps))
        self.assertEqual(result.status, 'offers')


class StaleCatalogueRow(unittest.TestCase):
    def setUp(self):
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)

    def run_with(self, age_h):
        folder = Folder(self).add('alpha', [dict(title='Sony WH-CH520 Wireless Headphones', url=ALPHA_URL,
                                                 price='99.00', price_min='99.00', currency='USD', available=True,
                                                 platform='shopify')], age_h=age_h)
        wire = Recorder()
        w = make_web(wire)
        search = ShopSearch(w, [ALPHA], cache_dir=folder.path, now=lambda: NOW)
        a = ScoutAgent(Scripted([step('search', [call('search', query='sony wh-ch520')]), final_alpha]),
                       web=w, search=search, config=RunConfig(max_turns=3))
        return a.run(dict(REQ)), wire

    def test_stale_snapshot_is_searched_live_and_said_so(self):
        """F10a. The shop's catalogue snapshot is 40 h old (over 36 h). The shop is asked live, the answer
        says so, and the price shown is the one read in this run, not the snapshot's."""
        result, wire = self.run_with(40)
        self.assertGreater(wire.count('alpha.example'), 0)
        self.assertEqual(result.searches[0]['searched_live'], dict(alpha='stale'))
        self.assertIn('Searched live', result.message)
        self.assertEqual(tiers(result), [('alpha', 'best', D('42.00'), True)])
        self.assertNotIn('99', result.message)

    def test_a_fresh_snapshot_with_an_old_price_never_reaches_the_buyer(self):
        """F10b. The snapshot is fresh by age but its price (USD 99) is out of date. Catalogue rows are leads
        only: the offer is read from the shop's page in this run (USD 42)."""
        result, wire = self.run_with(5)
        self.assertEqual(result.searches[0].get('searched_live', {}), {})
        self.assertGreater(wire.count('/products/sony-ch520'), 0)   # the live product read
        self.assertEqual(tiers(result), [('alpha', 'best', D('42.00'), True)])
        self.assertNotIn('99', result.message)


class ModelFailureRows(LedgerCase):
    def run_agent(self, items, **kw):
        a = agent(self.router(items, **kw.pop('router', {})), [ALPHA], budget_factory=self.budget_factory, **kw)
        result = a.run(dict(REQ, run_id='run-1'))
        return a, result

    def test_provider_timeout_is_retried_once_then_answered_honestly(self):
        """F6 (#341). The provider stays silent past the call's deadline on the first turn, twice. Each call
        is booked once and kept as uncertain spend; the buyer is told no offer could be checked."""
        # The run's call limits (#519) are what the adapter waits: at most 0.2 s here.
        a, result = self.run_agent([('hang', 1.0)] * 4, router=dict(timeout_seconds=0.2), call_seconds=0.2,
                                   max_call_seconds=0.2)
        self.assertTrue(result.fallback)
        self.assertEqual(result.status, 'no_match')
        self.assertEqual(result.offers, [])
        self.assertTrue(result.warnings)
        # On a slow machine the run may start one more attempt that the job's budget refuses before anything is sent
        # (budget_denied), or a call's 0.2 s may run out before it is sent: its booking is then released, or stays held
        # when it had expired. Every call that was sent is booked once, as uncertain spend.
        statuses = [c['status'] for c in result.model_calls]
        self.assertLessEqual(set(statuses), {'timeout', 'budget_denied'})
        self.assertGreaterEqual(statuses.count('timeout'), 2)              # the silent call was retried once
        sent = len(self.wire.sent)
        self.assertGreaterEqual(sent, 1)
        booked = self.statuses('run-1')
        self.assertEqual(booked['uncertain'], sent)                         # one booking per dispatch
        self.assertLessEqual(set(booked), {'uncertain', 'released', 'held'})
        self.assertEqual(D(result.spend['uncertain_usd']), BOUND * (sent + booked['held']))   # held money still counts

    def test_invalid_model_output_is_billed_retried_and_never_shown(self):
        """F7a. The model answers with JSON that does not fit the schema. The call is billed, retried once,
        and the buyer gets the honest fallback, never the malformed content."""
        _, result = self.run_agent([('raw', '{"notes": 5}')] * 4)
        self.assertTrue(result.fallback)
        self.assertEqual({c['status'] for c in result.model_calls}, {'invalid_output'})
        self.assertEqual(self.statuses('run-1'), Counter(completed=len(result.model_calls)))
        self.assertEqual(D(result.spend['settled_usd']), COST * len(result.model_calls))

    def test_invented_evidence_in_valid_output_is_dropped_by_the_verifier(self):
        """F7b. Well-formed output with invented evidence: an offer citing an observation that does not
        exist, a requirement "met" by a quote that is not on the page, and a price the shop never showed.
        The verifier drops the first, turns the requirement into a named gap, and replaces the summary."""
        fake = dict(requirement='noise cancelling', status='met', evidence_obs=None, quote='Active Noise Cancelling')
        _, result = self.run_agent([
            open_alpha,
            lambda data: step('done', final=finish('Alpha has it at USD 19, with noise cancelling.', [
                offer_for(data, 'alpha.example', obs='P9'),
                offer_for(data, 'alpha.example', requirements=[dict(fake, evidence_obs=offer_for(
                    data, 'alpha.example')['obs'])])]))])
        self.assertFalse(result.fallback)
        self.assertNotIn('USD 19', result.message)
        self.assertTrue(any('not verified' in w for w in result.warnings))
        [offer] = result.offers   # the P9 claim is gone
        self.assertEqual(offer.price, D('42.00'))   # from the shop's data, not the model
        self.assertFalse(offer.complete)
        self.assertEqual([r['status'] for r in offer.requirements], ['unknown'])
        self.assertTrue(any('noise cancelling' in g for g in offer.gaps))

    def test_ledger_refusal_sends_nothing(self):
        """F8a. The buyer budget in the shared ledger cannot cover one call. Nothing is sent to the provider,
        nothing is billed, and the buyer gets the honest fallback."""
        with mock.patch.dict(LIMITS, {'project': (None, None, None, '0.01', None)}):   # the campaign's credit
            _, result = self.run_agent([open_alpha, final_alpha])
        self.assertEqual(self.wire.sent, [])
        self.assertTrue(result.fallback)
        self.assertEqual(result.status, 'no_match')
        self.assertEqual({c['status'] for c in result.model_calls}, {'budget_denied'})
        self.assertEqual([a for a in self.attempts('run-1') if a['status'] != 'released'], [])

    def test_provider_out_of_credits_is_retried_once_then_answered_honestly(self):
        """F8b. The provider answers 402 (insufficient credits). The call is retried once, its reservation is
        kept as uncertain spend, and the buyer gets the honest fallback."""
        _, result = self.run_agent([('http', 402)] * 4)
        self.assertTrue(result.fallback)
        self.assertEqual({c['status'] for c in result.model_calls}, {'insufficient_credits'})
        self.assertEqual(self.statuses('run-1'), Counter(uncertain=len(result.model_calls)))
        self.assertEqual(result.offers, [])

    def test_run_deadline_ends_research_and_answers_from_what_was_read(self):
        """F11. The run reaches its research deadline after pages were read and the final call can no longer
        start. No call starts after the deadline; the buyer gets the products read, labelled unreviewed."""
        now = [0.0]

        def clock():
            return now[0]

        def tick():
            now[0] += 50.0   # each model call takes 50 s
        provider = Scripted([search_alpha, open_alpha, final_alpha], on_call=tick)
        a = agent(provider, [ALPHA], clock=clock)
        result = a.run(dict(REQ))
        self.assertEqual(len(provider.seen), 2)       # calls at 0 s and 50 s; none at 100 s (> 92 s)
        self.assertTrue(result.fallback)
        self.assertTrue(result.offers)
        self.assertTrue(all(o.tier != 'best' and o.identity == 'near' for o in result.offers))
        self.assertTrue(all(o.price is None or o.price > 0 for o in result.offers))
        self.assertIn('did not finish', ' '.join(result.warnings))


# =========================================================================================================
# Harder variation 1: the provider times out after pages were read and spend was booked
# =========================================================================================================
class ProviderTimeoutAfterPartialSuccess(LedgerCase):
    def run_once(self, items, run_id='run-1'):
        self.shop_wire = Recorder()
        a = agent(self.router(items, self.shop_wire), [ALPHA], self.shop_wire, budget_factory=self.budget_factory)
        return a.run(dict(REQ, run_id=run_id))

    def check_ledger_matches_report(self, result, run_id):
        """Each model call in the run report is exactly one ledger entry and one dispatch, and the report's
        spend is the ledger's."""
        rows = self.attempts(run_id)
        self.assertEqual(len(rows), len(result.model_calls))
        self.assertEqual(len({r['provider_usage']['response_id'] for r in rows if r['status'] == 'completed'}),
                         sum(1 for r in rows if r['status'] == 'completed'))
        self.assertEqual(len(self.wire.sent), len(rows))
        settled = sum((D(r['values'][3]) for r in rows if r['status'] == 'completed'), D(0))
        uncertain = sum((D(r['values'][3]) for r in rows if r['status'] == 'uncertain'), D(0))
        self.assertEqual(D(result.spend['settled_usd']), settled)
        self.assertEqual(D(result.spend['uncertain_usd']), uncertain)
        # The retry reads nothing again: every shop request was made before the first timeout.
        self.assertTrue(self.wire.failed_at)
        self.assertEqual(self.wire.failed_at[0], len(self.shop_wire.seen))

    def test_timeout_on_the_final_call_then_the_retry_completes(self):
        """        V1a. The search turn succeeds (pages read, one call settled), the final call times out after it was
        sent, and the retry answers. Three ledger entries (two completed, one uncertain), no page read again,
        and the complete verified answer."""
        result = self.run_once([search_alpha, httpx2.ReadTimeout('silent'), final_alpha])
        self.assertFalse(result.fallback)
        self.assertEqual(result.status, 'offers')
        self.assertEqual(tiers(result), [('alpha', 'best', D('42.00'), True)])
        self.assertEqual(self.statuses('run-1'), Counter(completed=2, uncertain=1))
        self.assertEqual([c['status'] for c in result.model_calls], ['completed', 'timeout', 'completed'])
        self.assertGreater(len(self.shop_wire.seen), 0)   # pages were read before the failure
        self.check_ledger_matches_report(result, 'run-1')
        self.assertEqual(D(result.spend['uncertain_usd']), BOUND)
        self.assertEqual(result.message.count('42.00'), 1)

    def test_timeouts_until_the_end_give_a_clear_partial_answer(self):
        """V1b. After two settled calls the provider never answers again. Every attempt is booked once; the
        buyer gets the products read in this run, labelled as not reviewed, never as a match or with a zero
        price. Products were opened, so the timed-out turn is followed by one recovery call, not an identical
        retry, and nothing more after that also times out (#519)."""
        result = self.run_once([search_alpha, open_alpha] + [httpx2.ReadTimeout('silent')] * 6)
        self.assertTrue(result.fallback)
        timeouts = sum(1 for c in result.model_calls if c['status'] == 'timeout')
        self.assertEqual(timeouts, 2)   # the turn's call, then the one recovery call
        self.assertTrue(result.model_calls[-1].get('recovery'))
        self.assertEqual(self.statuses('run-1'), Counter(completed=2, uncertain=timeouts))
        self.check_ledger_matches_report(result, 'run-1')
        self.assertTrue(result.offers)
        self.assertTrue(all(o.tier != 'best' and o.identity == 'near' and not o.complete for o in result.offers))
        self.assertTrue(all(o.price is None or o.price > 0 for o in result.offers))
        self.assertNotRegex(result.message, r'USD\s*0(\.0+)?\b')
        self.assertIn('did not finish', ' '.join(result.warnings))
        self.assertEqual(len({o.url for o in result.offers}), len(result.offers))   # no duplicate offer

    def test_a_rerun_books_its_own_calls_and_leaves_the_first_run_untouched(self):
        """V1c. The buyer asks again after the partial answer. The rerun is a new ledger job; the first run's
        entries are unchanged and nothing is booked twice."""
        first = self.run_once([search_alpha, open_alpha] + [httpx2.ReadTimeout('silent')] * 6)
        snapshot = json.dumps(self.attempts('run-1'), sort_keys=True, default=str)
        second = self.run_once([search_alpha, final_alpha], run_id='run-2')
        self.assertEqual(json.dumps(self.attempts('run-1'), sort_keys=True, default=str), snapshot)
        self.assertEqual(self.statuses('run-2'), Counter(completed=2))
        self.assertEqual(tiers(second), [('alpha', 'best', D('42.00'), True)])
        self.assertTrue(first.fallback and not second.fallback)
        self.assertEqual(len(self.attempts('run-1')), len(first.model_calls))
        jobs = self.ledger.snapshot()['jobs']
        self.assertEqual(sorted(j for j in jobs if j.startswith('run-')), ['run-1', 'run-2'])

    def test_opening_a_product_the_search_already_read_sends_no_second_request(self):
        """V1e. The search pre-opens the strongest hit (P1). When the model then opens the same URL, as it
        might while recovering from a failed turn, the open returns the same observation and the shop is not
        asked for the product again: each product is read once per run (#409, under #365)."""
        result = self.run_once([search_alpha, open_alpha, final_alpha])
        self.assertEqual(tiers(result), [('alpha', 'best', D('42.00'), True)])   # the answer itself is right
        gets = Counter(url for _, url in self.shop_wire.seen)
        self.assertEqual(gets[ALPHA_URL + '.js'], 1)
        self.assertEqual(sum(1 for o in result.observations if o['kind'] == 'product'), 1)

    def test_design_c_timeout_after_partial_success(self):
        """V1d. The same failure in the team design (C): the orchestrator planned and the verifier judged,
        then the closing review call (one attempt, no retry in the pipeline) times out after it was sent. The
        checked cards stand; every call is booked once."""
        def answer(data):
            if 'cards' in data:
                return httpx2.ReadTimeout('silent')
            if 'listings' in data:
                items = [dict(obs=row['obs'], match='exact',
                              variant_id=next(v['variant_id'] for v in row['variants'] if 'Black' in v.get('title', '')),
                              reason='same model', condition='new', condition_quote='Brand New', requirements=[])
                         for row in data['listings']]
                return dict(items=items)
            if 'leads' in data:
                return dict(indexes=[lead['n'] for lead in data['leads']])
            if 'brief' in data:
                return dict(queries=['sony wh-ch520'])
            return dict(status='search', kind='exact', explanation='', requirements=[], link=None,
                        budget_max_usd=None, search_brief='Sony WH-CH520 headphones, black')

        shop_wire = self.shop_wire = Recorder()
        self.wire = Wire([answer] * 12, shop_wire)
        provider = OpenRouterProvider(router_config(), client=self.wire)
        w = make_web(shop_wire)
        pipe = ScoutPipeline(provider, orchestrator='llm', web=w, search=ShopSearch(w, [ALPHA]),
                             budget_factory=self.budget_factory)
        result = pipe.run(dict(REQ, run_id='run-c'))
        rows = self.attempts('run-c')
        self.assertEqual(len(rows), len(result.model_calls))
        self.assertEqual(len(self.wire.sent), len(rows))
        self.assertEqual([(c['role'], c['status']) for c in result.model_calls],
                         [('orchestrator', 'completed'), ('search_agent', 'completed'), ('search_agent', 'completed'),
                          ('verifier', 'completed'), ('orchestrator', 'timeout')])
        self.assertEqual(Counter(r['status'] for r in rows), Counter(completed=4, uncertain=1))
        self.assertEqual([(o.shop_id, o.tier, o.price, o.complete) for o in result.offers if o.tier == 'best'],
                         [('alpha', 'best', D('42.00'), True)])
        self.assertEqual(result.status, 'offers')
        self.assertEqual(self.wire.failed_at[0], len(shop_wire.seen))   # nothing read after the timeout


# =========================================================================================================
# Harder variation 2: a catalogue refresh is killed part way through a shop
# =========================================================================================================
START = datetime(2026, 11, 29, 1, 17, tzinfo=timezone.utc)   # the nightly run, 03:17 Beirut
PAGEY = Shop('pagey', 'Pagey', 'https://pagey.example', platform='html', currency='USD', provenance='test')
STEADY = Shop('steady', 'Steady', 'https://steady.example', platform='html', currency='USD', provenance='test')


class Killed(BaseException):
    """SIGKILL: the process ends where it stands. Nothing after it runs (see RefreshKilledMidShop.dead)."""


class SitemapShop:
    """A synthetic sitemap shop. ``kill_after`` product pages into the run, the process is interrupted
    (KeyboardInterrupt: SIGINT reaches the refresh) or, with ``hard``, killed outright."""

    def __init__(self, host, count, price=lambda i: f'{100 + i}.00', kill_after=None, hard=None):
        self.host, self.kill_after, self.read, self.calls, self.hard = host, kill_after, [], 0, hard
        self.products = {f'/product/galaxy-a{i:03d}-128gb': jsonld_page(f'Galaxy A{i:03d} 128GB', price(i))
                         for i in range(count)}

    def __call__(self, request):
        self.calls += 1   # every request that left the refresh, including the one the kill interrupted
        path = request.url.path
        if path == '/robots.txt':
            return httpx2.Response(200, text=ALLOW + f'Sitemap: https://{self.host}/product-sitemap.xml\n')
        if path == '/product-sitemap.xml':
            urls = ''.join(f'<url><loc>https://{self.host}{p}</loc><lastmod>2026-11-01</lastmod></url>'
                           for p in self.products)
            return httpx2.Response(200, text=f'<urlset>{urls}</urlset>')
        if path in self.products:
            if self.kill_after is not None and len(self.read) >= self.kill_after:
                if self.hard is not None:
                    self.hard()
                    raise Killed()
                raise KeyboardInterrupt   # the job is cancelled: SIGINT reaches the refresh mid-shop
            self.read.append(path)
            return httpx2.Response(200, text=self.products[path], headers={'content-type': 'text/html'})
        return httpx2.Response(404)


class RefreshKilledMidShop(LedgerCase):
    def setUp(self):
        super().setUp()
        self.now = START
        self.ledger = Ledger(self.storage, 'failure-matrix', fixture=True, clock=lambda: self.now)
        self.cache = Path(self.tmp) / 'scout-catalog'
        self.store = cs.CatalogStore(f'sqlite:///{Path(self.tmp) / "catalog.db"}')
        self.store.create()
        self.addCleanup(self.store.engine.dispose)
        self.clock = Clock()
        self.wall = START
        patcher = mock.patch.object(cr, 'SAVE_EVERY', 5)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.dead = False
        write = cr.ShopRefresh._write

        def write_unless_dead(refresh, rows, *, partial=False):   # a dead process writes nothing more
            if not self.dead:
                write(refresh, rows, partial=partial)
        patcher = mock.patch.object(cr.ShopRefresh, '_write', write_unless_dead)
        patcher.start()
        self.addCleanup(patcher.stop)

    def die(self):
        self.dead = True

    def tick(self):
        self.wall += timedelta(seconds=30)
        return self.wall

    def nightly(self, run_id, pagey, steady, *, mode='catch-up'):
        """One catalogue workflow run, as catalog.yml does it: begin, refresh every shop with every request
        booked in the ledger (unused bookings returned in a ``finally``), publish whatever is on disk with the
        report lines that were written, then the health check. Returns the report and the alerts."""
        shops = {'pagey.example': pagey, 'steady.example': steady}
        transport = httpx2.MockTransport(lambda r: shops[r.url.host](r))
        booking = cr.LedgerBooking(self.ledger, run_id, [PAGEY, STEADY], catch_up=mode == 'catch-up',
                                   clock=self.clock, sleep=self.clock.sleep,
                                   limits=ShopLimits(requests_per_minute=10_000, concurrency=2))
        w = SafeWeb(transport=transport, resolver=lambda h, p: [PUBLIC], clock=self.clock, wall_clock=lambda: self.wall,
                    sleep=self.clock.sleep, min_interval_s=0, per_host_cap=100_000, run_cap=100_000, booker=booking)
        store_run = self.store.begin(mode='daily', trigger='schedule', now=self.wall)
        report: dict[str, dict] = {}
        killed = False
        try:
            for shop in (STEADY, PAGEY):   # the refresh's threads; the order is fixed here
                line = cr.ShopRefresh(w, shop, cache_dir=self.cache, mode=mode, now=self.tick,
                                      sleep=self.clock.sleep).run()
                report[shop.shop_id] = {**line, **booking.finish(shop.shop_id)}
        except (KeyboardInterrupt, Killed):
            killed = True
        finally:
            if not self.dead:   # a process killed outright runs no clean-up
                booking.close()
        # The report file holds the lines written before the kill; publish reads it as catalog.yml does.
        lines = Path(self.tmp) / f'{run_id}-report.jsonl'
        lines.write_text(''.join(json.dumps(line) + '\n' for line in report.values()), encoding='utf-8')
        raw = dict(report)
        report, errors = cs.read_report(lines)
        published = self.store.publish(self.cache, report=report, report_errors=errors, run_id=store_run,
                                       now=self.wall)
        alerts = health.check_run(self.store, store_run, directory=[PAGEY, STEADY])   # as main() loads it
        return SimpleNamespace(run=store_run, report=report, raw=raw, alerts=alerts, killed=killed, published=published,
                               web=w, booking=booking)

    def booked(self, run_id, shop_id):
        rows = self.ledger.job_attempts(f'catalogue:{run_id}:{shop_id}')
        return Counter(r['status'] for r in rows)

    def snapshot_rows(self, run_id, shop_id):
        [snap] = self.store.snapshots(run_id=run_id, shop_id=shop_id, with_data=True)
        return snap, json.loads(snap.body)['rows']

    def test_killed_refresh_recovers_with_each_listing_once_and_the_last_good_snapshot_readable(self):
        # Night 1: a clean full read of both shops; the last good snapshot.
        good = self.nightly('n1', SitemapShop('pagey.example', 12), SitemapShop('steady.example', 4))
        self.assertFalse(good.killed)
        self.assertEqual(good.alerts, [])
        good_snap, good_rows = self.snapshot_rows(good.run, 'pagey')
        self.assertTrue(good_snap.fresh)
        self.assertEqual(len(good_rows), 12)
        good_body = good_snap.body

        # Night 2: prices moved; the run is killed after 7 of pagey's 12 product pages (one save at 5).
        self.wall = START + timedelta(days=1)
        pagey = SitemapShop('pagey.example', 12, price=lambda i: f'{90 + i}.00', kill_after=7)
        killed = self.nightly('n2', pagey, SitemapShop('steady.example', 4))
        self.assertTrue(killed.killed)
        self.assertEqual(len(pagey.read), 7)
        # Ledger: every request sent was booked exactly once; unused bookings were returned.
        sent_pagey = 2 + 7 + 1   # robots.txt, the sitemap, 7 pages read and the 8th, sent when the kill came
        self.assertEqual(pagey.calls, sent_pagey)
        self.assertEqual(self.booked('n2', 'pagey')['booked'], sent_pagey)   # each booked before it was sent
        self.assertEqual(sum(self.booked('n2', 'pagey').values()) % cr.BOOK_BLOCK, 0)   # the rest returned
        # On disk: a whole file (never torn), each listing once, the 7 new prices and 5 carried rows.
        on_disk = json.loads((self.cache / 'pagey.json').read_text(encoding='utf-8'))
        self.assertTrue(on_disk['partial'])
        urls = [r['url'] for r in on_disk['rows']]
        self.assertEqual(len(urls), len(set(urls)))
        self.assertEqual(len(urls), 12)
        # Store: the partial file is published, not fresh; the last good snapshot is unchanged and readable.
        snap2, rows2 = self.snapshot_rows(killed.run, 'pagey')
        self.assertFalse(snap2.fresh)
        self.assertEqual(len({r['url'] for r in rows2}), len(rows2))
        [still_good] = self.store.snapshots(run_id=good.run, shop_id='pagey', with_data=True)
        self.assertEqual(still_good.body, good_body)
        self.assertEqual(still_good.sha256, good_snap.sha256)

        # Night 3 (restart): the catch-up resumes and reads only the 5 pages the killed run did not.
        self.wall = START + timedelta(days=2)
        again = SitemapShop('pagey.example', 12, price=lambda i: f'{90 + i}.00')
        restart = self.nightly('n3', again, SitemapShop('steady.example', 4))
        self.assertFalse(restart.killed)
        self.assertEqual(len(again.read), 5)
        self.assertEqual(restart.report['pagey']['status'], 'ok')
        self.assertTrue(restart.raw['pagey']['resumed'])
        snap3, rows3 = self.snapshot_rows(restart.run, 'pagey')
        self.assertTrue(snap3.fresh)
        self.assertEqual(len(rows3), 12)
        self.assertEqual(len({r['url'] for r in rows3}), 12)
        self.assertEqual(sorted(D(r['price']) for r in rows3), [D(90 + i) for i in range(12)])
        self.assertEqual(restart.alerts, [])
        # Across the three nights, each request was booked once: no booking left over or repeated.
        for run_id, sent in (('n1', 2 + 12), ('n2', sent_pagey), ('n3', 2 + 5)):
            self.assertEqual(self.booked(run_id, 'pagey')['booked'], sent, run_id)
        # The newest snapshot is what a buyer machine fetches; the good one from night 1 is still in the store.
        out = Path(self.tmp) / 'fetched'
        self.store.fetch(out)
        fetched = json.loads((out / 'pagey.json').read_text(encoding='utf-8'))
        self.assertEqual(len(fetched['rows']), 12)
        self.assertEqual(len(self.store.snapshots(shop_id='pagey')), 3)

    def test_health_check_reports_the_shop_killed_mid_refresh(self):
        """V2b. The killed shop has no report line (the process died before writing it), so publish records
        it as "not in report". The health check raises a read_status alert for it, with value "not in report",
        while the other shop reported ok (#408, under #365)."""
        self.nightly('n1', SitemapShop('pagey.example', 12), SitemapShop('steady.example', 4))
        self.wall = START + timedelta(days=1)
        killed = self.nightly('n2', SitemapShop('pagey.example', 12, kill_after=7), SitemapShop('steady.example', 4))
        self.assertTrue(killed.killed)
        self.assertEqual(self.store.run(killed.run)['shops']['pagey']['status'], 'not in report')
        self.assertEqual([(a.shop_id, a.check, a.value) for a in killed.alerts],
                         [('pagey', 'read_status', 'not in report')])
        self.assertEqual(json.loads(killed.alerts[0].line()),
                         dict(shop_id='pagey', check='read_status', value='not in report', run_id=killed.run))

    def test_a_hard_kill_keeps_the_last_periodic_save_and_over_books_at_most_one_block(self):
        """V2d. The process is killed outright (SIGKILL after a step timeout): no exception handler, no
        final save, no return of unused bookings. The file on disk is the last periodic save, the restart
        reads only what that save did not hold, each listing is stored once, and the ledger holds at most one
        unused block of bookings: never fewer bookings than requests sent."""
        self.nightly('n1', SitemapShop('pagey.example', 12), SitemapShop('steady.example', 4))
        self.wall = START + timedelta(days=1)
        pagey = SitemapShop('pagey.example', 12, price=lambda i: f'{90 + i}.00', kill_after=8, hard=self.die)
        run = self.nightly('n2', pagey, SitemapShop('steady.example', 4))
        self.assertTrue(run.killed)
        saved = json.loads((self.cache / 'pagey.json').read_text(encoding='utf-8'))
        self.assertTrue(saved['partial'])
        new_prices = sorted(D(r['price']) for r in saved['rows'] if D(r['price']) < 100)
        self.assertEqual(new_prices, [D(90 + i) for i in range(5)])   # the save after 5 pages; 6-8 were lost
        self.assertEqual(len({r['url'] for r in saved['rows']}), len(saved['rows']))
        booked = self.booked('n2', 'pagey')
        sent = pagey.calls   # robots, sitemap, 8 pages read and the 9th the kill interrupted
        self.assertEqual(sent, 11)
        self.assertGreaterEqual(booked['booked'], sent)
        self.assertLess(booked['booked'] - sent, cr.BOOK_BLOCK)
        self.dead = False
        self.wall = START + timedelta(days=2)
        again = SitemapShop('pagey.example', 12, price=lambda i: f'{90 + i}.00')
        restart = self.nightly('n3', again, SitemapShop('steady.example', 4))
        self.assertEqual(len(again.read), 7)   # pages 6-12: the lost reads are read again, once
        _, rows = self.snapshot_rows(restart.run, 'pagey')
        self.assertEqual(sorted(D(r['price']) for r in rows), [D(90 + i) for i in range(12)])
        self.assertEqual(restart.alerts, [])

    def test_a_kill_during_the_file_write_leaves_the_previous_file_whole(self):
        """V2c. The kill lands while the shop's file is being replaced. The previous file stays whole and
        readable, and no temporary file is left behind to be published."""
        self.nightly('n1', SitemapShop('pagey.example', 12), SitemapShop('steady.example', 4))
        before = (self.cache / 'pagey.json').read_bytes()

        def killed_replace(tmp, target):
            raise KeyboardInterrupt
        self.wall = START + timedelta(days=1)
        with mock.patch.object(cr, 'replace_with_retry', killed_replace):
            run = self.nightly('n2', SitemapShop('pagey.example', 12, price=lambda i: '1.00'),
                               SitemapShop('steady.example', 4), mode='daily')
        self.assertTrue(run.killed)
        self.assertNotIn('pagey', run.report)
        self.assertEqual((self.cache / 'pagey.json').read_bytes(), before)   # the previous file, byte for byte
        self.assertEqual(list(self.cache.glob('.*.tmp')), [])
        self.assertEqual(sorted(p.name for p in cs.shop_files(self.cache)), ['pagey.json', 'steady.json'])
        [snap] = self.store.snapshots(run_id=run.run, shop_id='pagey', with_data=True)
        self.assertEqual((snap.body, snap.fresh), (before, False))


if __name__ == '__main__':
    unittest.main()
