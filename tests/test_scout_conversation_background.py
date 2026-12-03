"""Search while asking (#625, design revision row 11), offline.

API level: fake turn runners and a fake background search under the conversation API's real limits and lanes, so the
reservation, the search count, the single settlement, Stop and "a new search cancels it" are pinned exactly.
Turn level: the real turns (``ScoutTurns``) with a scripted reader, a fake search runner and the synthetic shop of the
turn tests: the answer is applied to the list first, then to the offers the background search found, which are re-read
before they are shown; an answer that excludes every offer leads to a normal search. No paid model, no real shop."""
from decimal import Decimal
import threading
import time
import unittest

from app.scout import conversation_api as api
from app.scout import conversation_recheck as rc
from app.scout.conversation import Brief
from app.scout.conversation_turn import QUESTIONS
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real catalogue cache (#326)
from tests.test_scout_conversation_api import ApiCase, FakePrepared, FakeRunner, Step
from tests.test_scout_conversation_reader import answer, ch
from tests.test_scout_conversation_turn import FakeRunner as SearchRunner, Result, conversation, default_shelf, \
    offer, turns

PUBLIC = dict(run_id='scout-bg', status='offers', message='Found some.', offers=[], retailer_requests=5)


class FakeJob:
    """A background search: waits for its gate (or Stop), then returns its result."""

    def __init__(self, gate=None, spend='0.08', requests=5, subject='laptop'):
        self.gate, self.spend, self.requests, self.subject = gate, spend, requests, subject
        self.started, self.ended = threading.Event(), threading.Event()
        self.allowance = self.saw_cancel = None

    def run(self, cancelled, allowance):
        self.allowance = allowance
        self.started.set()
        while self.gate is not None and not self.gate.is_set() and not cancelled():
            time.sleep(0.005)
        self.saw_cancel = cancelled()
        self.ended.set()
        return dict(public=None if cancelled() else dict(PUBLIC), spend_usd=self.spend, shop_requests=self.requests,
                    started=True)


class BgStep(Step):
    def __init__(self, lane='quick', *, job=None, uses=False, **kw):
        super().__init__(lane, **kw)
        self.job, self.uses = job, uses
        self.got = 'not run'


class BgPrepared(FakePrepared):
    def __init__(self, step, conversation, turn):
        super().__init__(step, conversation, turn)
        self.background = getattr(step, 'job', None)
        self.uses_background = getattr(step, 'uses', False)
        self.background_result = None

    def run(self, emit, cancelled):
        self.step.got = self.background_result
        return super().run(emit, cancelled)


class BgRunner(FakeRunner):
    def prepare(self, conversation, turn):
        with self.lock:
            self.seen.append((conversation, turn))
            step = self.steps.pop(0) if self.steps else Step()
        prepared = BgPrepared(step, conversation, turn)
        self.prepared.append(prepared)
        return prepared


def wait_for(check, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if check():
            return
        time.sleep(0.01)
    raise AssertionError('condition not reached')


class ApiTests(ApiCase):
    def setUp(self):
        super().setUp()
        self.runner = BgRunner()
        self.service = self.make_service(self.runner)
        self.client = self.make_client(self.service)

    def asked(self, gate=None, **job):
        """A first turn that asks the budget question and starts a background search."""
        j = FakeJob(gate, **job)
        self.runner.add(BgStep('quick', job=j, spend='0.01', text=QUESTIONS['budget']['en']))
        cid, key = self.start('I want a laptop')
        s = self.wait(cid, key)
        return cid, key, j, s

    def counters(self, cid):
        return self.service.store.get(cid).counters

    def test_the_search_is_reserved_counted_and_settled_once_by_the_next_turn(self):
        g = self.gate()
        cid, key, job, s = self.asked(g)
        # Reserved before it starts: the turn cap, less room for the answer turn and a search of its own.
        self.assertEqual(s['limits']['searches_left'], 7)
        self.assertEqual(s['background']['turn'], 1)
        self.assertIn(s['background']['state'], ('queued', 'running'))
        c = self.counters(cid)
        self.assertEqual((c['searches'], Decimal(c['spend_uncertain_usd'])), (1, Decimal('0.94')))
        self.assertEqual(Decimal(c['spend_settled_usd']), Decimal('0.01'))
        g.set()
        wait_for(job.ended.is_set)
        wait_for(lambda: self.state(cid, key)['background'] == dict(turn=1, state='done'))
        self.assertEqual(self.counters(cid)['spend_uncertain_usd'], '0.94')   # settled with the next turn's end
        answer_step = self.runner.add(BgStep('quick', uses=True, spend='0.02'))
        self.send(cid, key, '$800')
        s = self.wait(cid, key)
        seen = self.runner.seen[-1][0]['background']
        self.assertEqual((seen['state'], seen['subject'], seen['result']['run_id']), ('done', 'laptop', 'scout-bg'))
        c = self.counters(cid)
        self.assertEqual((c['searches'], c['shop_requests']), (1, 5))
        self.assertEqual((Decimal(c['spend_settled_usd']), Decimal(c['spend_uncertain_usd'])),
                         (Decimal('0.11'), Decimal('0')))
        self.assertIsNone(s['background'])   # consumed
        self.assertEqual(job.allowance, Decimal('0.94'))
        self.assertEqual(answer_step.got, None)   # a quick turn took the offers in prepare
        # A later turn settles nothing again.
        self.runner.add(BgStep('quick', spend='0'))
        self.send(cid, key, 'thanks')
        self.wait(cid, key)
        self.assertEqual(Decimal(self.counters(cid)['spend_settled_usd']), Decimal('0.11'))

    def test_an_answer_before_the_search_ends_waits_for_it_and_takes_its_offers(self):
        g = self.gate()
        cid, key, job, _ = self.asked(g)
        wait_for(job.started.is_set)
        answer_step = self.runner.add(BgStep('search', uses=True, spend='0.03', searched=False))
        self.send(cid, key, '$800')
        wait_for(lambda: len(self.runner.seen) == 2)
        self.assertEqual(self.runner.seen[-1][0]['background']['state'], 'running')
        time.sleep(0.1)
        self.assertFalse(answer_step.ran.is_set())   # behind the background search in the one search lane
        g.set()
        s = self.wait(cid, key)
        self.assertEqual(answer_step.got['run_id'], 'scout-bg')
        c = self.counters(cid)
        self.assertEqual((c['searches'], c['shop_requests']), (1, 5))
        self.assertEqual(Decimal(c['spend_settled_usd']), Decimal('0.01') + Decimal('0.08') + Decimal('0.03'))
        self.assertEqual(Decimal(c['spend_uncertain_usd']), Decimal('0'))
        self.assertIsNone(s['background'])

    def test_a_new_search_cancels_it_and_both_searches_count(self):
        g = self.gate()
        cid, key, job, _ = self.asked(g)
        wait_for(job.started.is_set)
        self.runner.add(BgStep('search', uses=False, spend='0.05'))
        self.send(cid, key, 'actually a phone')
        self.wait(cid, key)
        wait_for(job.ended.is_set)
        self.assertTrue(job.saw_cancel)
        wait_for(lambda: self.state(cid, key)['background'] is None)
        c = self.counters(cid)
        self.assertEqual(c['searches'], 2)
        self.assertEqual(Decimal(c['spend_settled_usd']), Decimal('0.01') + Decimal('0.05') + Decimal('0.08'))
        self.assertEqual(Decimal(c['spend_uncertain_usd']), Decimal('0'))

    def test_stop_while_running_ends_it_and_settles_what_it_spent(self):
        g = self.gate()
        cid, key, job, _ = self.asked(g)
        wait_for(job.started.is_set)
        self.assertEqual(self.stop(cid, key, 1), dict(stopping=True, turn=1))
        wait_for(lambda: self.state(cid, key)['background'] is None)
        self.assertTrue(job.saw_cancel)
        c = self.counters(cid)
        self.assertEqual((c['searches'], c['shop_requests']), (1, 5))
        self.assertEqual((Decimal(c['spend_settled_usd']), Decimal(c['spend_uncertain_usd'])),
                         (Decimal('0.09'), Decimal('0')))
        self.assertEqual(self.service.day.inflight, Decimal('0'))

    def test_stop_before_it_starts_gives_the_search_back(self):
        # Another conversation's search holds the one search lane, so the background search waits in the queue.
        busy = self.gate()
        self.runner.add(BgStep('search', gate=busy))
        other, other_key = self.start('Sony WH-CH520')
        wait_for(lambda: self.state(other, other_key)['status'] == 'running')
        cid, key, job, s = self.asked()
        self.assertEqual(s['background'], dict(turn=1, state='queued'))
        self.stop(cid, key, 1)
        s = self.state(cid, key)
        self.assertIsNone(s['background'])
        self.assertFalse(job.started.is_set())
        c = self.counters(cid)
        self.assertEqual((c['searches'], Decimal(c['spend_uncertain_usd'])), (0, Decimal('0')))
        self.assertEqual(s['limits']['searches_left'], 8)
        busy.set()
        self.wait(other, other_key)
        time.sleep(0.05)
        self.assertFalse(job.started.is_set())   # never runs after Stop

    def test_stop_in_the_gap_after_the_lane_took_it_settles_it_at_once(self):
        # Review of #587, finding 7: the search lane has popped the background search (state 'running') but not yet
        # started it when Stop arrives. It must end at once, settled at zero with its search given back, and an answer
        # turn must not wait for it.
        popped, window = threading.Event(), threading.Event()
        real = self.service._run_background

        def held(bg):
            popped.set()
            window.wait(5)   # the worker is descheduled between taking it and starting it
            return real(bg)
        self.service._run_background = held
        g = self.gate()
        cid, key, job, _ = self.asked(g)
        wait_for(popped.is_set)
        bg = self.service._background[cid]
        self.assertEqual((bg.state, bg.started), ('running', False))
        self.assertEqual(self.stop(cid, key, 1), dict(stopping=True, turn=1))
        window.set()
        wait_for(bg.finished.is_set)
        self.assertFalse(job.started.is_set())
        wait_for(lambda: self.state(cid, key)['background'] is None)
        c = self.counters(cid)
        self.assertEqual((c['searches'], Decimal(c['spend_uncertain_usd'])), (0, Decimal('0')))
        self.assertEqual(self.service.day.inflight, Decimal('0'))
        answer_step = self.runner.add(BgStep('search', uses=False, spend='0.03'))
        started = time.time()
        self.send(cid, key, '$800')
        self.wait(cid, key)
        self.assertLess(time.time() - started, 5)   # never waits for a search that will not run
        self.assertTrue(answer_step.ran.is_set())
        c = self.counters(cid)
        self.assertEqual((c['searches'], Decimal(c['spend_uncertain_usd'])), (1, Decimal('0')))
        self.assertNotIn(cid, self.service._background)

    def test_a_background_search_that_raises_ends_once_and_its_spend_stays_uncertain(self):
        class Broken(FakeJob):
            def run(self, cancelled, allowance):
                self.started.set()
                raise RuntimeError('boom')
        j = Broken()
        self.runner.add(BgStep('quick', job=j, spend='0.01'))
        cid, key = self.start('I want a laptop')
        self.wait(cid, key)
        bg = self.service._background[cid]
        wait_for(bg.finished.is_set)
        self.assertEqual(bg.state, 'failed')
        self.assertEqual(self.service.day.inflight, Decimal('0'))
        answer_step = self.runner.add(BgStep('search', uses=True, spend='0.03'))
        self.send(cid, key, '$800')
        self.wait(cid, key)
        self.assertIsNone(answer_step.got)   # nothing to take: the answer turn searches normally
        c = self.counters(cid)
        self.assertEqual(c['searches'], 2)    # the failed one counts, and the answer's own search; its unknown
        #                                       spend stays uncertain, never zero
        self.assertEqual(Decimal(c['spend_uncertain_usd']), Decimal('0.94'))
        self.assertNotIn(cid, self.service._background)

    def test_no_search_while_asking_when_too_little_money_is_left(self):
        j = FakeJob()
        self.runner.add(BgStep('quick', job=j, spend='0.80'))
        cid, key = self.start('I want a laptop')
        s = self.wait(cid, key)
        self.assertIsNone(s['background'])   # 1.50 - 0.80 leaves no room for it and the answer's own search
        self.assertEqual(self.counters(cid)['searches'], 0)
        self.assertFalse(j.started.is_set())


# ------------------------------------------------------------------------------------------------- turn level
LAPTOPS = [offer(1, 'Creator 14', '990.00'), offer(2, 'Studio 15', '970.00'), offer(3, 'TravelBook 14', '640.00')]


def laptop_shelf(*rows):
    return default_shelf().stocking(*(rows or LAPTOPS))


def first_turn(t):
    """The first message asks the budget question and offers a background search of the exact words."""
    p = t.prepare(conversation(), dict(n=1, text='I want a laptop', action=None))
    out = p.run(lambda e: None, lambda: False)
    conv = conversation(Brief.from_dict(out['brief']), messages=[dict(turn=1, role='buyer', text='I want a laptop'),
                                                                 dict(out['messages'][0], turn=1)])
    return p, out, conv


def answering(t, conv, background, text='$800'):
    return t.prepare(dict(conv, background=background), dict(n=2, text=text, action=None))


class TurnTests(unittest.TestCase):
    def reader(self, *answers):
        return [answer('need', [ch('subject', 'set', 'laptop', value_text='laptop')]), *answers]

    def test_the_question_offers_todays_first_search_in_the_background(self):
        runner = SearchRunner(Result(offers=LAPTOPS))
        t, _ = turns(*self.reader(), runner=runner, shelf=laptop_shelf())
        p, out, _ = first_turn(t)
        self.assertEqual((p.lane, out['messages'][0]['text']), ('quick', QUESTIONS['budget']['en']))
        job = p.background
        self.assertEqual((job.subject, job.turn), ('laptop', 1))
        result = job.run(lambda: False, Decimal('0.94'))
        self.assertEqual(runner.requests[0]['text'], 'I want a laptop')   # the buyer's exact words, no list
        self.assertNotIn('brief', runner.requests[0])
        self.assertEqual((result['public']['status'], result['shop_requests'], result['spend_usd']), ('offers', 7, '0.21'))

    def test_no_background_search_without_a_category_or_when_switched_off(self):
        t, _ = turns(answer('need', []))
        p = t.prepare(conversation(), dict(n=1, text='I need something for uni', action=None))
        self.assertEqual(p.plan.kind, 'ask')
        self.assertIsNone(p.background)
        t, _ = turns(*self.reader())
        t.search_while_asking = False
        self.assertIsNone(first_turn(t)[0].background)

    def test_an_answer_after_it_ended_filters_and_rereads_its_offers(self):
        t, runner = turns(*self.reader(answer('reply', [ch('max_usd', 'set', '$800', value_text='800')])),
                          shelf=laptop_shelf(offer(3, 'TravelBook 14', '620.00')))   # cheaper now than when found
        _, _, conv = first_turn(t)
        p = answering(t, conv, dict(turn=1, subject='laptop', state='done', result=dict(PUBLIC, offers=LAPTOPS)))
        self.assertEqual((p.lane, p.plan.kind, p.uses_background), ('quick', 'refine', True))
        out = p.run(lambda e: None, lambda: False)
        msg = out['messages'][0]
        self.assertEqual(msg['offers'], ['o3'])   # the two over $800 are left out by the answer
        self.assertEqual(out['offers']['o3']['offer']['price'][:3], '620')   # the price read in this turn
        self.assertNotIn('640', msg['text'])
        self.assertEqual(out['offers']['o3']['state'], 'current')
        self.assertEqual({out['offers'][k]['state'] for k in ('o1', 'o2')}, {'unchecked'})
        self.assertEqual(out['brief']['max_usd'], '800')
        self.assertEqual((out['searched'], runner.requests), (False, []))
        self.assertEqual(len(t.shelf.reads()), 1)   # only the one that fits is read

    def test_an_answer_before_it_ended_waits_and_rereads_in_the_search_lane(self):
        t, runner = turns(*self.reader(answer('reply', [ch('max_usd', 'set', '$800', value_text='800')])),
                          shelf=laptop_shelf())
        _, _, conv = first_turn(t)
        p = answering(t, conv, dict(turn=1, subject='laptop', state='running', result=None))
        self.assertEqual((p.lane, p.plan.kind, p.uses_background), ('search', 'await_background', True))
        p.background_result = dict(PUBLIC, offers=LAPTOPS)   # the API hands it over once the search ended
        events = []
        out = p.run(events.append, lambda: False)
        self.assertEqual(out['messages'][0]['offers'], ['o3'])
        self.assertIn(dict(type='progress', kind='rechecking'), events)
        self.assertEqual((out['searched'], runner.requests), (False, []))

    def test_an_answer_that_excludes_every_offer_searches_with_the_list(self):
        t, runner = turns(*self.reader(answer('reply', [ch('max_usd', 'set', '$300', value_text='300')])),
                          shelf=laptop_shelf())
        _, _, conv = first_turn(t)
        p = answering(t, conv, dict(turn=1, subject='laptop', state='done', result=dict(PUBLIC, offers=LAPTOPS)),
                      text='$300')
        self.assertEqual((p.lane, p.plan.kind), ('search', 'search'))
        self.assertEqual(t.shelf.reads(), [])   # none fits, so none is read
        out = p.run(lambda e: None, lambda: False)
        sent = runner.requests[0]
        self.assertEqual(sent['brief']['max_usd'], '300')
        self.assertTrue(out['searched'])
        self.assertTrue(all('not evidence' in lead['note'] for lead in sent['conversation']['earlier_offers']))

    def test_a_background_run_that_failed_or_stopped_leads_to_a_normal_search(self):
        t, runner = turns(*self.reader(answer('reply', [ch('max_usd', 'set', '$800', value_text='800')])),
                          shelf=laptop_shelf())
        _, _, conv = first_turn(t)
        p = answering(t, conv, dict(turn=1, subject='laptop', state='running', result=None))
        p.background_result = None
        out = p.run(lambda e: None, lambda: False)
        self.assertTrue(out['searched'])
        self.assertEqual(len(runner.requests), 1)

    def test_offers_that_fail_their_reread_are_not_shown(self):
        shelf = laptop_shelf()
        shelf.failing = {'p3'}
        t, runner = turns(*self.reader(answer('reply', [ch('max_usd', 'set', '$800', value_text='800')])), shelf=shelf)
        _, _, conv = first_turn(t)
        p = answering(t, conv, dict(turn=1, subject='laptop', state='done', result=dict(PUBLIC, offers=LAPTOPS)))
        self.assertEqual((p.lane, p.plan.kind), ('search', 'search'))
        self.assertEqual(p.plan.offers['o3']['recheck']['outcome'], rc.FAILED)

    def test_a_different_product_in_the_answer_ignores_the_background_search(self):
        t, _ = turns(*self.reader(answer('need', [ch('subject', 'set', 'a phone', value_text='phone')])),
                     shelf=laptop_shelf())
        _, _, conv = first_turn(t)
        p = answering(t, conv, dict(turn=1, subject='laptop', state='done', result=dict(PUBLIC, offers=LAPTOPS)),
                      text='actually a phone')
        self.assertEqual((p.plan.kind, p.uses_background), ('search', False))


if __name__ == '__main__':
    unittest.main()
