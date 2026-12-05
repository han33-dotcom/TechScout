"""Failures of the Agentic engine on the TechScout page, end to end and offline (docs/failure-matrix.md, A1-A5, H1).

Each test runs whole buyer turns the way the page runs them: the real loop, checker, list and money meter, and for the
buyer-visible rows the real conversation API. Outside is fake: a scripted model, synthetic shop pages, the real
``LebTech`` client on a fake wire, a web search that fails, and a recording ledger. No network, no paid call, no
database. Each test checks the reply the buyer sees and the final state: pages requested, searches made, ledger holds.
"""
from __future__ import annotations

from decimal import Decimal
import unittest

from app.scout import conversation_api as api
from experiments.agentic import agent
from experiments.agentic.lebtech import LebTech

from test_agentic_threats import (SHOP, SHOP2, WORDS, AgenticCase, Shops, call, final, honest_pick, honest_shops,
                                  opens, page_engine, product, quiet, reply, run_page_turn, tool_results, worst)
from test_scout_conversation_api import ApiCase

GOOD = dict(message='My pick is the Shop LB one at $395.', picks=[honest_pick()])


class ModelTimedOut(TimeoutError):
    """A model call that ran out of time after it was sent (``seconds`` on the turn's clock)."""

    def __init__(self, seconds):
        super().__init__('read timed out')
        self.seconds = seconds


class LebTechDownTests(AgenticCase):
    """A1. LebTech's server is down or slow."""

    def test_lebtech_down_or_slow_the_turn_answers_from_the_catalogue_and_shop_pages(self):
        for failure in (ConnectionError('refused'), TimeoutError('read timed out after 20 s')):
            with self.subTest(failure=type(failure).__name__):
                posts, slept = [], []

                def post(message):
                    posts.append(message)
                    raise failure
                lebtech = LebTech(post=post, clock=lambda: 0.0, sleep=slept.append)
                script = [reply(call('search_lebtech', dict(query='phone x 256gb'), 1),
                                call('search_catalogue', dict(query='phone x 256gb'), 2)),
                          reply(call('search_lebtech', dict(query='phone x 256gb'), 3), call('open_page', dict(url=SHOP), 4)),
                          final(GOOD)]
                r = run_page_turn(script, honest_shops(), 'Phone X 256GB in Lebanon?', lebtech=lebtech)
                self.assertEqual(tool_results(r.sent[1])[0], dict(error='lebtech_unavailable',
                                                                  reason=type(failure).__name__))
                self.assertEqual(tool_results(r.sent[2])[0]['error'], 'lebtech_unavailable')
                # User-visible: the checked card from the shop page, as if LebTech had not been asked.
                self.assertEqual([(c['shop'], c['price']) for c in r.cards], [('Shop LB', '395.00')])
                # Final state: each LebTech call reached the wire once, a failure is never cached, the gap between
                # calls was kept, and every model call was booked once.
                self.assertEqual((len(posts), lebtech.calls, lebtech.cache), (2, 2, {}))
                self.assertEqual(slept, [2.1])
                self.assertEqual(r.shops.searches, ['phone x 256gb'])
                self.assertEqual(r.shops.requests, [SHOP])
                self.assertEveryHoldEndedOnce(r)


class WebSearchFailsTests(AgenticCase):
    """A2. The web search fails (OpenRouter error or timeout)."""

    def test_a_failed_web_search_is_booked_as_unknown_and_the_turn_goes_on(self):
        def web(query):
            raise TimeoutError('web search timed out')
        script = [reply(call('web_search', dict(query='phone x 256gb lebanon'), 1)), opens(SHOP, i=2), final(GOOD)]
        r = run_page_turn(script, honest_shops(), 'Phone X 256GB in Lebanon?', web=web)
        self.assertEqual(tool_results(r.sent[1])[0], dict(error='tool_failure', reason='TimeoutError'))
        self.assertEqual([(c['shop'], c['price']) for c in r.cards], [('Shop LB', '395.00')])
        # Final state: the one search was held, sent once and kept at its whole hold (its cost is unknown).
        self.assertEqual(r.web_calls, ['phone x 256gb lebanon'])
        web_holds = [h for h in r.ledger.holds if h.usd == agent.SEARCH_HOLD_USD]
        self.assertEqual([h.ends for h in web_holds], [[('uncertain', None)]])
        self.assertEqual(r.output['spend_usd'], str(3 * Decimal('0.02') + agent.SEARCH_HOLD_USD))
        self.assertEveryHoldEndedOnce(r)


class CheckerRefusesTests(AgenticCase):
    """A3. The checker refuses the draft three times."""

    def test_after_three_refusals_the_failed_picks_are_dropped_and_the_checked_one_stays(self):
        bad = dict(message='Shop LB at $395, or Shop Two at $999.',
                   picks=[honest_pick(), honest_pick(SHOP2, '999', quotes=[dict(claim='price', text='$999')])])
        r = run_page_turn([opens(SHOP, SHOP2)] + worst(bad), honest_shops(), 'Phone X 256GB in Lebanon?')
        self.assertEqual((r.turn.rounds, r.turn.steps[-1]['dropped'], r.turn.message_ok), (agent.ROUNDS, 1, False))
        for body in r.sent[2:]:
            self.assertFalse(tool_results(body)[-1]['accepted'])
        # User-visible: code's own opening line, then only the checked card; no $999 anywhere.
        self.assertTrue(r.text.startswith(WORDS['fallback']), r.text)
        self.assertEqual([(c['shop'], c['price']) for c in r.cards], [('Shop LB', '395.00')])
        self.assertNotIn('999', r.text)
        # Final state: no fourth check, one hold per model call; both pages read once.
        self.assertEqual(len(r.sent), 1 + agent.ROUNDS)
        self.assertEqual(r.shops.requests, [SHOP, SHOP2])
        self.assertEveryHoldEndedOnce(r)

    def test_when_every_pick_fails_the_buyer_reads_that_nothing_was_confirmed(self):
        bad = dict(message='Shop Two at $999.', picks=[honest_pick(SHOP2, '999', quotes=[dict(claim='price',
                                                                                              text='$999')])])
        r = run_page_turn([opens(SHOP2)] + worst(bad), honest_shops(), 'Phone X 256GB in Lebanon?')
        self.assertTrue(r.text.startswith(WORDS['none']), r.text)
        self.assertNoCard(r)


class ModelTimeoutTests(AgenticCase):
    """A4. The model is slow or times out."""

    def test_at_75_seconds_the_model_must_answer_with_what_it_verified(self):
        script = [reply(call('open_page', dict(url=SHOP), 1), call('web_search', dict(query='phone x'), 2),
                        seconds=80), final(GOOD)]
        r = run_page_turn(script, honest_shops(), 'Phone X 256GB in Lebanon?')
        self.assertEqual(r.turn.forced, 'time')
        self.assertEqual(r.sent[1]['tool_choice'], dict(type='function', function=dict(name='final_answer')))
        self.assertIn('time is up', r.sent[1]['messages'][-1]['content'])
        self.assertEqual([(c['shop'], c['price']) for c in r.cards], [('Shop LB', '395.00')])
        self.assertEqual(agent.SOFT_SECONDS, 75.0)

    def test_past_115_seconds_the_turn_ends_without_an_answer_and_states_its_spend(self):
        script = [reply(call('open_page', dict(url=SHOP), 1), seconds=116), final(GOOD)]
        r = run_page_turn(script, honest_shops(), 'Phone X 256GB in Lebanon?')
        self.assertIsNone(r.output)
        self.assertEqual((str(r.failed), r.failed.spend_usd), ('agentic turn timeout', '0.02'))
        self.assertEqual(len(r.sent), 1)                     # no model call starts with under 5 s left
        self.assertEqual(r.shops.requests, [SHOP])
        self.assertEveryHoldEndedOnce(r)

    def test_a_model_call_that_times_out_is_kept_at_its_whole_hold(self):
        r = run_page_turn([ModelTimedOut(105)], honest_shops(), 'Phone X 256GB in Lebanon?')
        self.assertEqual((str(r.failed), r.failed.spend_usd), ('agentic turn model_error', '0.4'))
        self.assertEqual(r.ledger.ends(), [[('uncertain', None)]])


class PageWontOpenTests(AgenticCase):
    """A5. A shop page won't open."""

    def test_a_page_that_wont_open_is_never_a_pick_and_is_shown_only_as_not_checked(self):
        shops = Shops({SHOP: (product(), ''), SHOP2: (product(SHOP2, shop='Shop Two', price='380'), '')},
                      failing={SHOP: 'TIMEOUT'})
        unchecked = dict(message='Shop LB at $395.', picks=[honest_pick()])
        good = dict(message='Shop Two at $380.', picks=[honest_pick(SHOP2, '380')],
                    unverified=[dict(url=SHOP, title='Phone X 256GB', shop='Shop LB')])
        r = run_page_turn([opens(SHOP), final(unchecked, 2), opens(SHOP2, i=3), final(good, 4)], shops,
                          'Phone X 256GB in Lebanon?')
        self.assertEqual(tool_results(r.sent[1])[-1], dict(error='TIMEOUT', reason='the page did not open'))
        self.assertTrue(any('not opened in this turn' in p for p in tool_results(r.sent[2])[-1]['problems']))
        # User-visible: the card that opened, and the one that didn't under "not checked", with no price.
        self.assertEqual([(c['shop'], c['price']) for c in r.cards], [('Shop Two', '380.00')])
        self.assertIn("Also found, not checked (the page didn't open):\n- Phone X 256GB (Shop LB) " + SHOP, r.text)
        self.assertNotIn('395', r.text)
        # Final state: the failed page was requested once (not retried by the engine), the other once.
        self.assertEqual(shops.requests, [SHOP, SHOP2])


# ---- through the conversation API: what the buyer sees, and the harder variation -----------------------------------

class PageFailureTests(ApiCase):
    def setUp(self):
        super().setUp()
        quiet(self)

    def use(self, engine):
        self.service = self.make_service(engine)
        self.client = self.make_client(self.service)

    def scout_messages(self, s):
        return [m for m in s['messages'] if m['role'] == 'scout']

    def test_a_model_timeout_shows_try_again_and_counts_the_hold(self):
        engine, rec = page_engine([ModelTimedOut(105)], honest_shops())
        self.use(engine)
        cid, key = self.start('Phone X 256GB in Lebanon?')
        s = self.wait(cid, key)
        last = s['messages'][-1]
        self.assertEqual((last['kind'], last['text'], last.get('retry')), ('notice', api.SEARCH_FAILED, True))
        self.assertEqual(s['offers'], {})
        self.assertEqual(s['limits']['spend_left_usd'], str(api.CONVERSATION_USD - agent.MODEL_HOLD_USD))
        self.assertEqual(rec.ledger.ends(), [[('uncertain', None)]])

    def web_turn(self, web=None, web_cost=None):
        script = [reply(call('web_search', dict(query='phone x 256gb lebanon'), 1)), opens(SHOP, i=2), final(GOOD)]
        kw = {} if web_cost is None else dict(web_cost=web_cost)
        engine, rec = page_engine(script, honest_shops(), web=web, **kw)
        self.use(engine)
        cid, key = self.start('Phone X 256GB in Lebanon?')
        return self.wait(cid, key), rec

    def assertWebFailureLeavesTheTurnItsAnswer(self, s, rec):
        self.assertEqual(rec.web_calls, ['phone x 256gb lebanon'])
        cards = [e['offer'] for e in s['offers'].values()]
        self.assertEqual([(c['shop'], c['price']) for c in cards], [('Shop LB', '395.00')])

    @unittest.expectedFailure
    def test_a_failed_web_search_on_the_page_leaves_the_turn_its_answer(self):
        """FOUND AND OPEN (docs/failure-matrix.md, A2). On the page the turn runs within the allowance the conversation
        API gives it (``search_allowance_usd``, at most USD 1.00). A web search holds USD 1.00 or what is left
        (``Meter.paid``); when it fails, its cost is unknown and the whole hold is kept. The next model call then has
        under USD 0.05 left, so ``Meter.paid`` raises StopRun: the buyer reads "The search couldn't finish just now.
        Try again." and the conversation has used USD 1.00 of its USD 1.50. Expected: the turn goes on without the
        search and answers from the shop page, as it does in the engine without an allowance (A2 above)."""
        def web(query):
            raise TimeoutError('web search timed out')
        self.assertWebFailureLeavesTheTurnItsAnswer(*self.web_turn(web=web))

    @unittest.expectedFailure
    def test_a_web_search_of_unknown_cost_on_the_page_leaves_the_turn_its_answer(self):
        """FOUND AND OPEN (A2). The same happens after a web search that worked, when OpenRouter's reply does not
        state how many searches it made (``agentic_turns.web_cost`` gives None): its whole hold is kept and the turn
        stops at the next model call."""
        self.assertWebFailureLeavesTheTurnItsAnswer(*self.web_turn(web_cost=lambda r: None))

    def test_what_a_failed_web_search_does_on_the_page_today(self):
        """The actual behaviour behind the two expected failures above, pinned so a change is noticed."""
        def web(query):
            raise TimeoutError('web search timed out')
        s, rec = self.web_turn(web=web)
        last = s['messages'][-1]
        self.assertEqual((last['kind'], last['text'], last.get('retry')), ('notice', api.SEARCH_FAILED, True))
        self.assertEqual(s['offers'], {})
        self.assertEqual([(h.usd, h.ends) for h in rec.ledger.holds],
                         [(agent.MODEL_HOLD_USD, [('settled', Decimal('0.02'))]),
                          (Decimal('0.98'), [('uncertain', None)])])
        self.assertEqual(len(rec.sent), 2)        # the second model call was refused before its hold: two holds only
        self.assertEqual(rec.shops.requests, [])
        self.assertEqual(s['limits']['spend_left_usd'], '0.50')

    def test_harder_variation_a_timeout_after_tools_spent_money_books_each_call_once_and_the_buyer_can_go_on(self):
        """H1. The model answered once, a web search (USD 0.05) and a page read ran, then the next model call timed
        out. Then the buyer sends "try again"."""
        script = [reply(call('web_search', dict(query='phone x 256gb lebanon'), 1), call('open_page', dict(url=SHOP), 2)),
                  ModelTimedOut(105),
                  opens(SHOP, i=3), final(GOOD)]
        shops = honest_shops()
        engine, rec = page_engine(script, shops)
        self.use(engine)
        cid, key = self.start('Phone X 256GB in Lebanon?')
        s = self.wait(cid, key)
        # Turn 1: no card, no answer text from the model, a notice with Try again.
        last = s['messages'][-1]
        self.assertEqual((last['kind'], last.get('retry')), ('notice', True))
        self.assertEqual(s['offers'], {})
        self.assertFalse([m for m in self.scout_messages(s) if m.get('agentic')])
        # Every paid call booked once: the model call settled, the web search settled, the timed-out call held whole.
        first = [list(h.ends) for h in rec.ledger.holds]
        self.assertEqual(first, [[('settled', Decimal('0.02'))], [('settled', Decimal('0.05'))], [('uncertain', None)]])
        self.assertTrue(all(h.dispatched == 1 for h in rec.ledger.holds))
        spent = Decimal('0.02') + Decimal('0.05') + agent.MODEL_HOLD_USD
        self.assertEqual(s['limits']['spend_left_usd'], str(api.CONVERSATION_USD - spent))
        self.assertEqual((rec.web_calls, shops.requests), (['phone x 256gb lebanon'], [SHOP]))
        # Turn 2: the buyer goes on. A fresh turn, its own holds; turn 1's are unchanged; the list starts fresh.
        self.send(cid, key, 'try again')
        s = self.wait(cid, key, until=lambda s: s['status'] == 'idle' and s['turn'] == 2)
        cards = [e['offer'] for e in s['offers'].values()]
        self.assertEqual([(c['shop'], c['price'], c['tier']) for c in cards], [('Shop LB', '395.00', 'best')])
        self.assertEqual([list(h.ends) for h in rec.ledger.holds[:3]], first)
        self.assertEqual([h.ends for h in rec.ledger.holds[3:]], [[('settled', Decimal('0.02'))]] * 2)
        self.assertTrue(all(h.job.split(':')[2] == 't2' for h in rec.ledger.holds[3:]))
        self.assertEqual(s['limits']['spend_left_usd'], str(api.CONVERSATION_USD - spent - Decimal('0.04')))
        later = rec.sent[-2]['messages']
        self.assertFalse([m for m in later if m['role'] == 'assistant'])     # the failed turn left no reply behind
        self.assertEqual(self.scout_messages(s)[-1]['agentic']['turn'], 1)   # turn 1 saved no state: a fresh list
        self.assertEqual(shops.requests, [SHOP, SHOP])
        self.assertEqual(len(rec.web_calls), 1)


if __name__ == '__main__':
    unittest.main()
