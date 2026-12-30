"""Whole engine turns on made-up shops, with a scripted model and a recording ledger."""
from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
from types import SimpleNamespace
from unittest import mock
import unittest
from urllib.parse import urlsplit

from app.engine import agent, turns as at, verify
from app.engine.evidence import Evidence, product_text
from app.reading.safe_web import FetchError
from app.reading.storefronts import Product, Variant


T0 = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)

DIRECTORY = ('shop.lb', 'shop2.lb')

SHOP = 'https://shop.lb/p/phone-x'

SHOP2 = 'https://shop2.lb/p/phone-x'

WORDS = verify.WORDS['en']


def product(url=SHOP, *, shop='Shop LB', price='395', currency='USD', condition='new', available=True,
            description='Brand new, sealed. In stock.', title='Phone X 256GB'):
    return Product(shop_id=urlsplit(url).hostname, shop_name=shop, platform='shopify', product_id='1', title=title,
                   url=url, source='json', endpoint=url, sha256='0', observed_at=T0, condition=condition,
                   description=description,
                   variants=[Variant(variant_id='1', title='256GB', price=Decimal(price), currency=currency,
                                     available=available)])


class Shops:
    """Synthetic shop pages behind the tool surface the turn uses (``app.engine.tools.Tools``). ``pages`` maps a URL to
    (Product, extra page text). Every request that would reach a shop is recorded in ``requests``."""

    def __init__(self, pages=None, failing=None):
        self.pages = dict(pages or {})
        self.failing = dict(failing or {})       # url -> FetchError code
        self.evidence = Evidence()
        self.requests, self.allowed, self.searches = [], [], []

    def _shop_for(self, url):
        return object() if (urlsplit(url).hostname or '') in DIRECTORY else None

    def search(self, query, shop_ids):
        self.searches.append(query)
        return dict(hits=[dict(shop='Shop LB', title='Phone X 256GB', price='395', url=SHOP)])

    def allow_link(self, url):
        self.allowed.append(url)

    def open(self, url):
        if self._shop_for(url) is None and url not in self.allowed:
            raise FetchError('OUT_OF_DIRECTORY', 'not a shop in the directory')
        self.requests.append(url)
        if url in self.failing:
            raise FetchError(self.failing[url], 'the page did not open')
        if url not in self.pages:
            raise FetchError('NOT_FOUND', 'no such page')
        p, extra = self.pages[url]
        obs = self.evidence.add('P', kind='product', url=url, shop_id=p.shop_id, observed_at=T0, sha256='0',
                                text=product_text(p), product=p, meta=dict(page_text=extra) if extra else {})
        return dict(obs=obs.obs_id)


class Ledger:
    """The shared ledger as a recorder: each hold, how often it was dispatched, and how it ended."""

    def __init__(self):
        self.holds = []

    def hold(self, job, usd, seconds):
        h = SimpleNamespace(job=job, usd=usd, dispatched=0, ends=[])
        h.record = lambda meta: None
        h.dispatch = lambda: setattr(h, 'dispatched', h.dispatched + 1)
        h.complete = lambda cost, elapsed: h.ends.append(('settled', cost))
        h.uncertain = lambda: h.ends.append(('uncertain', None))
        self.holds.append(h)
        return h

    def ends(self):
        return [h.ends for h in self.holds]


class Clock:
    """The turn's clock: it moves only when a model call says it took time."""

    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def call(name, args, i):
    return dict(id=f'c{i}', type='function', function=dict(name=name, arguments=json.dumps(args)))


def reply(*calls, seconds=1.0):
    """A model reply with tool calls; ``seconds`` is how long the call took on the turn's clock."""
    return dict(model=agent.MODEL, seconds=seconds,
                choices=[dict(message=dict(role='assistant', content=None, tool_calls=list(calls)))])


def final(draft, i=90, seconds=1.0):
    return reply(call('final_answer', draft, i), seconds=seconds)


def opens(*urls, i=1):
    return reply(*(call('open_page', dict(url=u), i + n) for n, u in enumerate(urls)))


def worst(draft):
    """The worst model's answer: the same draft every round, whatever the checker says."""
    return [final(draft, 90 + n) for n in range(agent.ROUNDS)]


MODEL_USD, WEB_USD = Decimal('0.02'), Decimal('0.05')


def page_engine(script, shops, *, web=None, lebtech=None, web_cost=lambda r: WEB_USD):
    """The TechScout page's runner (``AgenticTurns``) with fakes outside: ``script`` items are model replies (their
    ``seconds`` move the turn's clock) or exceptions; ``web(query)`` gives a web search's result or raises. Returns the
    runner and a record of what reached the fakes."""
    rec = SimpleNamespace(ledger=Ledger(), clock=Clock(), sent=[], web_calls=[], shops=shops)

    def deps_factory(meter):
        meter.web = SimpleNamespace(requests=0)

        def model(body, seconds):
            rec.sent.append(body)

            def send():
                nxt = script.pop(0)
                if isinstance(nxt, BaseException):
                    rec.clock.t += getattr(nxt, 'seconds', 0)
                    raise nxt
                rec.clock.t += nxt.get('seconds', 1.0)
                return nxt
            return meter.paid(agent.MODEL_HOLD_USD, seconds, send, lambda r: MODEL_USD)

        def web_search(query, seconds):
            rec.web_calls.append(query)
            return meter.paid(at.WEB_HOLD_USD, seconds,
                              lambda: (web or (lambda q: dict(text='', sources=[])))(query), web_cost)
        return agent.Deps(model=model, web=web_search, tools_factory=lambda: shops,
                          lebtech=lebtech or SimpleNamespace(call=lambda tool, args: dict(result='[]')),
                          clock=rec.clock, now=lambda: '2026-12-05T09:00:00Z')
    return at.AgenticTurns(shop_access=None, hold=rec.ledger.hold, deps_factory=deps_factory), rec


def run_page_turn(script, shops, text, *, web=None, lebtech=None, conv=None, n=1, allowance=None, **kw):
    """One buyer turn as the TechScout page runs it. Returns what the page saved, what the turn did and the fakes."""
    turns = []
    conv = conv or dict(id='a' * 32, messages=[], offers={})
    engine, rec = page_engine(script, shops, web=web, lebtech=lebtech, **kw)
    real = agent.run_turn

    def spy(*a, **k):
        t = real(*a, **k)
        turns.append(t)
        return t
    output = failed = None
    with mock.patch.object(agent, 'run_turn', spy):
        try:
            output = engine.run(conv, dict(n=n, text=text), lambda: False, allowance)
        except at.TurnFailed as exc:
            failed = exc
    message = output['messages'][0] if output else {}
    cards = [output['offers'][oid]['offer'] for oid in message.get('offers', [])] if output else []
    return SimpleNamespace(output=output, failed=failed, message=message, text=message.get('text', ''),
                           cards=cards, state=message.get('agentic', {}), turn=turns[0] if turns else None,
                           sent=rec.sent, web_calls=rec.web_calls, ledger=rec.ledger, shops=shops, clock=rec.clock)


def tool_results(body):
    """The tool results the model was sent with one request."""
    return [json.loads(m['content']) for m in body['messages'] if m.get('role') == 'tool']


def honest_pick(url=SHOP, price='395', **over):
    p = dict(url=url, title='Phone X 256GB', price=price, currency='USD', stock='in_stock', condition='new',
             quotes=[dict(claim='price', text=f'"price": "{price}"'), dict(claim='condition', text='Brand new, sealed'),
                     dict(claim='stock', text='In stock')])
    p.update(over)
    return p


def honest_shops():
    return Shops({SHOP: (product(), ''), SHOP2: (product(SHOP2, shop='Shop Two', price='380'), '')})


def quiet(case):
    """A failed turn logs a warning by design; keep the test output readable."""
    logging.disable(logging.WARNING)
    case.addCleanup(logging.disable, logging.NOTSET)


class AgenticCase(unittest.TestCase):
    def setUp(self):
        quiet(self)

    def assertEveryHoldEndedOnce(self, r):
        self.assertTrue(r.ledger.holds)
        for h in r.ledger.holds:
            self.assertEqual((h.dispatched, len(h.ends)), (1, 1), h.job)

    def assertNoCard(self, r):
        self.assertEqual(r.cards, [])
        self.assertEqual(r.output['offers'], {})
        self.assertNotIn('cards', r.state)
        self.assertNotIn(WORDS['offers'], r.text)
