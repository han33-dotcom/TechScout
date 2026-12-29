"""Criterion 6 for the Agentic engine: a malformed model response and stale state, tested at the interface buyers use.

Every test drives the TechScout page's conversation API (``POST /api/conversations``, ``POST .../messages``, then
``GET /api/conversations/{id}`` until the turn ends) on an app built by ``create_app``. Below the API everything is real except the edges: the real turn runner
(``app/scout/agentic_turns.py``) with its real ``Meter`` and request builder, the real loop and checker
(``app/agentic``), and Scout's real reader and catalogue search over the synthetic Alpha Shop (mock transport,
a local catalogue snapshot). Faked: the model's HTTP reply (``app.provider_http.post_json``, scripted), the ledger
hold and LebTech. No network, model, retailer, ledger or catalogue database is used.

The catalogue snapshot says USD 99.00 for the Sony WH-CH520; the shop's live product data says USD 42.00 (black, in
stock) and USD 39.00 (white, out of stock). What does not go through the API (``tests/test_agentic_turns.py``,
``tests/test_agentic_experiment.py``) is not repeated here.
"""
from __future__ import annotations

from decimal import Decimal
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest import mock

from fastapi.testclient import TestClient
import httpx2

from app.scout import web as web_mod
from app.scout.agentic_turns import AgenticTurns
from app.scout.catalog import ShopSearch
from app.scout.conversation_api import SEARCH_FAILED
from app.scout.server import create_app
from app.agentic import agent, verify

from tests.test_agentic_turns import Hold
from tests.test_failure_matrix import ALPHA_URL, Recorder, make_web
from tests.test_scout import ALPHA, NOW, handler as alpha_handler
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real var/scout-catalog
from tests.test_scout_catalogue_first import Folder
from tests.test_scout_conversation_api import ApiCase

ROW = dict(title='Sony WH-CH520 Wireless Headphones', url=ALPHA_URL, price='99.00', price_min='99.00', currency='USD',
           available=True, platform='shopify')   # the catalogue snapshot's out-of-date price
READ_AT = NOW.isoformat().replace('+00:00', 'Z')        # the time Alpha Shop's product is read in these tests
USAGE = dict(prompt_tokens=100, completion_tokens=20, total_tokens=120, cost=Decimal('0.02'), is_byok=False)
HIDDEN = ('TECHSCOUT_ACCOUNTING_URL', 'TECHSCOUT_ACCOUNTING_PROJECT', 'TECHSCOUT_CATALOG_URL',
          'OPENROUTER_API_KEY', 'TECHSCOUT_CONVERSATIONS_DIR')


def call(name, args, i):
    """A tool call as OpenRouter returns it; ``args`` may be raw text (malformed JSON)."""
    return dict(id=f'c{i}', type='function',
                function=dict(name=name, arguments=args if isinstance(args, str) else json.dumps(args)))


def reply(*calls):
    return dict(model=agent.MODEL, usage=dict(USAGE),
                choices=[dict(message=dict(role='assistant', content=None, tool_calls=list(calls)))])


def offer(price='42.00', **over):
    p = dict(url=ALPHA_URL, title='Sony WH-CH520 Wireless Headphones', price=price, currency='USD', stock='in_stock',
             condition='new', quotes=[dict(claim='price', text=f'"price": "{price}"'),
                                      dict(claim='condition', text='Black / Brand New')])
    p.update(over)
    return p


def final(i, *, message='Alpha Shop has the black pair.', picks=(), **more):
    return reply(call('final_answer', dict(message=message, picks=list(picks), **more), i))


def dead_product(request):
    """Alpha Shop after the product left the site: its product data no longer answers."""
    if request.url.host == 'alpha.example' and request.url.path.startswith(('/products/', '/api/ucp')):
        return httpx2.Response(404, text='not found')
    return alpha_handler(request)


SEARCH = call('search_catalogue', dict(query='sony wh-ch520'), 1)
OPEN = call('open_page', dict(url=ALPHA_URL), 2)


class AgenticPageCase(ApiCase):
    """The TechScout page with a scripted model and Alpha Shop."""

    def setUp(self):
        super().setUp()        # ApiCase's own service (a fake runner) is replaced by the page's below
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)
        Hold.log = []
        tmp = Path(self.enterContext(TemporaryDirectory()))
        env = {k: v for k, v in os.environ.items() if k not in HIDDEN}
        env.update(TECHSCOUT_CONVERSATIONS_DIR=str(tmp / 'conversations'),
                   OPENROUTER_API_KEY='offline-test-key')     # never sent: the HTTP call is faked
        self.enterContext(mock.patch.dict(os.environ, env, clear=True))

    def page(self, script, shop=alpha_handler):
        """Build the page as the server does; ``script`` holds the model's replies in order."""
        folder = Folder(self).add('alpha', [dict(ROW)], age_h=5)        # a fresh snapshot with an out-of-date price
        self.shops = Recorder(shop)
        self.sent = []

        def web_factory():
            w = make_web(self.shops)
            return w, ShopSearch(w, [ALPHA], cache_dir=folder.path, now=lambda: NOW)

        def post_json(url, key, body, **kwargs):
            self.sent.append(body)
            return script.pop(0)
        self.enterContext(mock.patch('app.provider_http.post_json', post_json))
        app = create_app(allowed_hosts=('testserver',), web_factory=web_factory)
        self.service = app.state.conversations
        self.addCleanup(self.service.close, 2)
        runner = self.service.runner
        self.assertIsInstance(runner, AgenticTurns)
        runner.hold = Hold                                # the shared ledger, faked
        runner._lebtech = SimpleNamespace(calls=0, call=lambda tool, args: dict(error='not used in these tests'))
        self.client = TestClient(app)
        self.script = script

    # -- what the buyer sees, and what was saved ----------------------------------------------------------------
    def turn(self, text, cid=None, key=None):
        if cid is None:
            cid, key = self.start(text)
        else:
            n = self.state(cid, key)['turn']
            self.send(cid, key, text)
            self.wait(cid, key, until=lambda s: s['turn'] > n)
        return cid, key, self.wait(cid, key)

    def last(self, s):
        return [m for m in s['messages'] if m['role'] == 'scout'][-1]

    def cards(self, s, m):
        return [s['offers'][oid] for oid in m.get('offers') or []]

    def visible(self, s):
        """Everything the page draws for the buyer: Scout's message text and every card's facts."""
        return json.dumps([[m.get('text'), m.get('lines')] for m in s['messages'] if m['role'] == 'scout']
                          + [e['offer'] for e in s['offers'].values()])

    def tool_results(self, request_no):
        """The results of the model's previous tool calls, as sent in its ``request_no``-th request (0-based)."""
        messages = self.sent[request_no]['messages']
        last = max(i for i, m in enumerate(messages) if m['role'] == 'assistant')
        return [json.loads(m['content']) for m in messages[last + 1:] if m['role'] == 'tool']

    def saved(self, cid):
        return self.service.store.get(cid).to_dict()

    def assert_ledger_settled(self, cid, calls):
        self.assertEqual(len(Hold.log), calls)
        self.assertEqual([h.end for h in Hold.log], [('settled', Decimal('0.02'))] * calls)
        self.assertTrue(all(h.job.startswith(f'agentic:{cid[:12]}:') for h in Hold.log))


class MalformedModelOutput(AgenticPageCase):
    """(a) The model's output is broken: retried when it can be fixed, an honest notice when it cannot."""

    def test_invalid_json_in_final_answer_and_an_unknown_tool_go_back_to_the_model(self):
        broken = reply(call('final_answer', '{"message": "Alpha Shop has it", "picks": [', 3))
        self.page([reply(call('buy', dict(url=ALPHA_URL), 1), OPEN), broken, final(4, picks=[offer()])])
        cid, _, s = self.turn('Sony WH-CH520 headphones')
        self.assertEqual(self.tool_results(1)[0], dict(error='unknown tool'))
        self.assertEqual(self.tool_results(2)[-1]['problems'], ['final_answer arguments are not valid JSON'])
        m = self.last(s)
        self.assertEqual((s['status'], m['kind']), ('idle', 'options'))
        (card,) = self.cards(s, m)
        self.assertEqual((card['offer']['tier'], card['offer']['price'], card['read_at']), ('best', '42.00', READ_AT))
        self.assertTrue(all(e['type'] == 'progress' for e in s['progress']['events']))
        self.assert_ledger_settled(cid, 3)

    def test_a_final_answer_with_the_wrong_types_ends_in_a_retry_notice_and_the_next_message_works(self):
        wrong = dict(message=123, picks=[offer()])          # "message" must be text
        self.page([reply(OPEN)] + [reply(call('final_answer', wrong, i)) for i in (2, 3, 4)]
                  + [reply(OPEN), final(6, picks=[offer()])])
        cid, key, s = self.turn('Sony WH-CH520 headphones')
        problems = self.tool_results(2)[-1]['problems']
        self.assertEqual(problems, ['final_answer needs "message" (text) and "picks" (a list)'])
        m = self.last(s)
        self.assertEqual((m['kind'], m.get('retry'), m['text']), ('notice', True, SEARCH_FAILED))
        self.assertEqual(s['offers'], {})
        self.assertNotIn('42', self.visible(s))
        saved = self.saved(cid)
        self.assertFalse(any('agentic' in x for x in saved['messages']))     # a failed turn saves no state
        self.assertEqual(saved['counters']['spend_settled_usd'], '0.08')    # four calls, never zero
        # The conversation is still usable: the next message is answered with a checked card.
        _, _, s = self.turn('Try again please', cid, key)
        m = self.last(s)
        self.assertEqual((s['status'], m['kind']), ('idle', 'options'))
        self.assertEqual([c['offer']['price'] for c in self.cards(s, m)], ['42.00'])
        self.assert_ledger_settled(cid, 6)

    def test_a_final_answer_without_a_message_never_shows_an_unchecked_price(self):
        # Found by this test and fixed: when "message" is missing in all three checks,
        # verify.check returns before it checks any pick, so the last draft's picks are shown unchecked. Here the
        # catalogue's out-of-date USD 99.00 reaches the buyer as a card. Expected: no card at a price the page does not
        # state. Fixed in verify.check: the picks of such a draft count as failed and are dropped.
        lead = dict(picks=[offer('99.00', quotes=[])])
        self.page([reply(SEARCH), reply(OPEN)] + [reply(call('final_answer', lead, i)) for i in (3, 4, 5)])
        _, _, s = self.turn('Sony WH-CH520 headphones')
        self.assertNotIn('99', self.visible(s))


class StaleState(AgenticPageCase):
    """(b) The catalogue's price is out of date: the card shows the page's price with its read time, or nothing."""

    def test_the_card_shows_the_price_on_the_page_not_the_catalogues(self):
        at_lead = offer('99.00', quotes=[dict(claim='price', text='"price": "99.00"')])
        self.page([reply(SEARCH), reply(OPEN), final(3, picks=[at_lead]), final(4, picks=[offer()])])
        cid, _, s = self.turn('Sony WH-CH520 headphones')
        self.assertEqual(self.tool_results(1)[0]['hits'][0]['price'], '99.00')     # the catalogue's lead
        self.assertEqual([v['price'] for v in self.tool_results(2)[0]['variants']], ['42.00', '39.00'])  # the page
        self.assertGreater(self.shops.count('/products/sony-ch520'), 0)            # read live in this turn
        problems = self.tool_results(3)[-1]['problems']
        self.assertTrue(any('USD 99.00 is not a price this page states' in p for p in problems), problems)
        (card,) = self.cards(s, self.last(s))
        self.assertEqual((card['offer']['price'], card['offer']['in_stock'], card['offer']['condition'],
                          card['read_at']), ('42.00', True, 'new', READ_AT))
        self.assertNotIn('99', self.visible(s))
        state = self.last(self.saved(cid))['agentic']
        self.assertEqual([(c['price'], c['read_at']) for c in state['cards']], [('42.00', READ_AT)])

    def test_a_pick_kept_at_the_catalogue_price_is_dropped(self):
        at_lead = offer('99.00', quotes=[dict(claim='price', text='"price": "99.00"')])
        self.page([reply(SEARCH), reply(OPEN)]
                  + [final(i, message='Alpha Shop has it at $99.', picks=[at_lead]) for i in (3, 4, 5)])
        cid, _, s = self.turn('Sony WH-CH520 headphones')
        m = self.last(s)
        self.assertEqual((s['status'], m['kind'], m.get('offers')), ('idle', 'answer', []))
        self.assertEqual(m['lines'][0], verify.WORDS['en']['none'])      # the model's "$99" sentence is replaced
        self.assertNotIn('99', self.visible(s))
        self.assertEqual(self.last(self.saved(cid))['agentic'].get('cards'), None)

    def test_a_product_gone_since_the_catalogue_is_not_offered(self):
        self.page([reply(SEARCH), reply(OPEN)]
                  + [final(i, picks=[offer('99.00', quotes=[])]) for i in (3, 4, 5)], shop=dead_product)
        _, _, s = self.turn('Sony WH-CH520 headphones')
        self.assertIn('error', self.tool_results(2)[0])                  # the page no longer answers
        problems = self.tool_results(3)[-1]['problems']
        self.assertTrue(any('its page was not opened in this turn' in p for p in problems), problems)
        m = self.last(s)
        self.assertEqual((m['kind'], s['offers']), ('answer', {}))
        self.assertNotIn('99', self.visible(s))

    def test_a_card_from_an_earlier_turn_is_not_offered_again_without_a_new_read(self):
        self.page([reply(OPEN), final(2, picks=[offer()])]
                  + [final(i, message='Still Alpha Shop.', picks=[offer()]) for i in (3, 4, 5)])
        cid, key, _ = self.turn('Sony WH-CH520 headphones')
        _, _, s = self.turn('Is it still the best?', cid, key)
        problems = self.tool_results(3)[-1]['problems']
        self.assertTrue(any('its page was not opened in this turn' in p for p in problems), problems)
        m = self.last(s)
        self.assertEqual((m['kind'], m.get('offers')), ('answer', []))
        self.assertEqual({oid: e['state'] for oid, e in s['offers'].items()}, {'o1': 'earlier'})


class RefusedPicks(AgenticPageCase):
    """(c) A quote on no page opened in this turn and (d) a price over the buyer's hard maximum."""

    def test_a_quote_on_no_page_opened_this_turn_is_refused(self):
        invented = offer(quotes=[dict(claim='price', text='"price": "42.00"'),
                                 dict(claim='spec', text='Up to 50 hours of battery, 2-year warranty')])
        self.page([reply(OPEN)] + [final(i, picks=[invented]) for i in (2, 3, 4)])
        cid, _, s = self.turn('Sony WH-CH520 headphones')
        problems = self.tool_results(2)[-1]['problems']
        self.assertTrue(any("'Up to 50 hours of battery" in p and 'not on the page' in p for p in problems), problems)
        m = self.last(s)
        self.assertEqual((m['kind'], s['offers']), ('answer', {}))
        self.assertNotIn('warranty', self.visible(s))
        self.assert_ledger_settled(cid, 4)

    def test_a_pick_over_the_hard_maximum_is_refused_and_shown_only_as_labelled_alternative(self):
        budget = call('update_list', dict(changes=[dict(field='max_usd', value='40', quote='up to $40')]), 1)
        alt = offer(why='over_budget')
        self.page([reply(budget, OPEN), final(3, picks=[offer()]),
                   final(4, message='Nothing fits up to $40; the nearest is below.', picks=[], alternatives=[alt])])
        cid, _, s = self.turn('Sony WH-CH520 headphones, up to $40')
        problems = self.tool_results(2)[-1]['problems']
        self.assertTrue(any("USD 42.00 is over the buyer's maximum of USD 40" in p for p in problems), problems)
        (card,) = self.cards(s, self.last(s))
        self.assertEqual((card['offer']['tier'], card['offer']['gaps'], card['offer']['price']),
                         ('alternative', ['over your budget'], '42.00'))
        self.assertFalse(any(e['offer']['tier'] == 'best' for e in s['offers'].values()))
        self.assertEqual(self.last(self.saved(cid))['agentic']['list']['max_usd'], '40')

    def test_a_pick_kept_over_the_hard_maximum_is_dropped(self):
        budget = call('update_list', dict(changes=[dict(field='max_usd', value='40', quote='up to $40')]), 1)
        self.page([reply(budget, OPEN)] + [final(i, picks=[offer()]) for i in (3, 4, 5)])
        _, _, s = self.turn('Sony WH-CH520 headphones, up to $40')
        m = self.last(s)
        self.assertEqual((m['kind'], s['offers']), ('answer', {}))
        self.assertTrue(m['lines'][-1].startswith('Your list') and 'max $40' in m['lines'][-1], m['lines'])


if __name__ == '__main__':
    unittest.main()
