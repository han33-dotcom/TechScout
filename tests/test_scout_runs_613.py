"""Scout's arm and the control of comparison #610 (#613): offline, with made-up items, shops, models and times."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import timedelta
from decimal import Decimal as D
import io
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest import mock

from fastapi.testclient import TestClient
import httpx2

from app.accounting import BudgetDenied
from app.model_provider import JobBudget, ModelResult
from app.scout import conversation_api as api
from app.scout.agent import RunConfig, ScoutAgent, _accepts
from app.scout.catalog import ShopSearch
from app.scout.conversation_store import DIR_ENV, ConversationStore
from app.scout.server import create_app
from app.scout.web import SafeWeb
from eval import buyer_rules_613 as rules
from eval import cli_runs_613 as cli
from eval import comparison_610 as c610
from eval import control_611 as c611
from eval import grade_compare as gc
from eval import grade_dry as dry
from eval import grade_links as gl
from eval import grade_marks as gm
from eval import scout_runs_613 as s
from eval import scout_view_613 as view
from tests.test_control_611 import Hold, reply as control_reply
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real catalogue cache (#326)
from tests.test_scout import ALPHA, BETA, GAMMA, ScriptedProvider, web
from tests.test_scout_chat_page import NODE, draw, record, scout as said, state as page_state
from tests.test_scout_conversation_api import FakeRunner, Step
from tests.test_scout_conversation_connected import found_sony
from tests.test_scout_conversation_reader import Scripted, answer, ch

CARD = dict(id='C01', kind='card', language='en', facts=dict(budget='Up to $900.', color='Blue.'), turns=[
    [dict(when='always', say='A laptop in Lebanon.')],
    [dict(when='options>=2', say='The second one.'), dict(when='options>=1', say='That one.'),
     dict(when='always', say='Show me some.')],
    [dict(when='always', say='Line 3.')], [dict(when='always', say='Line 4.')], [dict(when='always', say='Line 5.')]])
SINGLES = dict(S01=dict(id='S01', kind='single', language='en', text='A laptop in Lebanon.'),
               S13=dict(id='S13', kind='single', language='ar', text='لابتوب بلبنان'),
               S17=dict(id='S17', kind='single', language='arabizi', text='laptop b lebnen'))
ITEMS = dict(SINGLES, C01=CARD)
K1, KC = ('scout', 'S01', 1), ('scout', 'C01', 1)


def shop_offer(title, n, **kw):
    return dict(dict(tier='best', shop='Alpha Shop', title=title, variant='Default Title', price='500.00', currency='USD',
                     url=f'https://alpha.example/products/p{n}', in_stock=True, condition='new', identity='exact',
                     identity_reason='', gaps=[], downgrades=[]), **kw)


def options(*titles, text='Here are some.'):
    """A turn that shows cards."""
    ids = [f'o{i}' for i in range(1, len(titles) + 1)]
    return Step(text=text, output=None), {i: dict(number=n, state='current', offer=shop_offer(t, n),
                                                  read_at='2026-12-03T09:00:00Z')
                                          for n, (i, t) in enumerate(zip(ids, titles), 1)}


class Cards(FakeRunner):
    """The API's fake runner, with steps given as (kind, text, offers)."""

    def say(self, text='An answer.', kind='answer', offers=None, spend='0.01', **kw):
        offers = offers or {}
        step = Step(spend=spend, **kw)
        step.make = lambda brief: dict(brief=brief, messages=[dict(kind=kind, text=text, offers=list(offers), lang='en')],
                                       offers=offers, spend_usd=spend, searched=False, shop_requests=0, notice=None)
        return self.add(step)

    def prepare(self, conversation, turn):
        p = super().prepare(conversation, turn)
        if hasattr(p.step, 'make'):
            p.step.output = p.step.make(conversation['brief'])
        return p


class Base(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.turns = Cards()
        self.store = s.Store(self.dir / 'out')
        self.control = s.ControlStore(self.dir / 'out/control')
        self.watch = s.Watch()
        self.meter = s.Meter(self.dir / 'out/spend.jsonl', D(50), others=self.control.spent)
        self.start()

    def start(self, **kw):
        """A server process on the same folder; called again it stands for a restart."""
        if hasattr(self, 'service'):
            self.service.close(2)
        self.service = api.ConversationService(ConversationStore(self.dir / 'out/conversations'), self.turns)
        self.addCleanup(self.service.close, 2)
        app = create_app(budget_factory=None, team_budget_factory=None, runs_dir=self.dir / 'runs',
                         allowed_hosts=('testserver',), conversations=self.service)
        self.client = TestClient(app)
        self.scout = s.Scout(self.client, self.service, self.watch, poll=0.005, **kw)
        self.runner = s.Runner(self.store, ITEMS, self.scout, self.meter, emit=lambda *_: None)

    def rec(self, key):
        return json.loads(self.store.path(key).read_text('utf-8'))

    def sent(self):
        return [t['text'] for _, t in self.turns.seen]

    def cards(self, *titles):
        return options(*titles)[1]


class Buyer(Base):
    def test_a_question_without_a_pick_gets_the_one_fixed_line_in_the_items_language(self):
        for item, line in c611.SHOW_ONE.items():
            key = ('scout', {'en': 'S01', 'ar': 'S13', 'arabizi': 'S17'}[item], 1)
            self.turns.say('What is your budget?', kind='question')
            self.turns.say('And which size?', kind='question')     # a second question is graded as it stands
            self.runner.job(key)
            self.assertEqual(self.sent()[-2:], [SINGLES[key[1]]['text'], line])
            self.assertEqual([t['status'] for t in self.rec(key)['turns']], ['ok', 'ok'])
        self.assertEqual(len(self.sent()), 6)

    def test_a_question_next_to_a_pick_ends_a_single(self):
        self.turns.say('Is black fine?', kind='question', offers=self.cards('Lenovo IdeaPad Slim 3'))
        self.runner.job(K1)
        self.assertEqual(self.sent(), [SINGLES['S01']['text']])

    def test_the_reference_line_follows_the_cards_shown(self):
        for titles, line in (((), 'Show me some.'), (('Lenovo IdeaPad Slim 3',), 'That one.'),
                             (('Lenovo IdeaPad Slim 3', 'Asus Vivobook 15'), 'The second one.')):
            (self.dir / 'out/records/scout/C01-1.json').unlink(missing_ok=True)
            self.turns.seen.clear()
            self.turns.say('Here.', offers=self.cards(*titles))
            for _ in range(4):
                self.turns.say()
            self.runner.job(KC)
            self.assertEqual(self.sent()[1], line)
            self.assertEqual(self.sent()[2:], ['Line 3.', 'Line 4.', 'Line 5.'])

    def test_facts_come_first_and_nothing_is_clicked(self):
        self.turns.say('What is your budget? Any colour?', kind='question')
        for _ in range(4):
            self.turns.say()
        self.runner.job(KC)
        self.assertEqual(self.sent()[1], 'Up to $900. Blue. Show me some.')
        self.assertTrue(all(t['action'] is None for _, t in self.turns.seen))

    def test_the_lines_are_those_of_the_shared_code(self):
        """The same words for the same replies as the runner of the ChatGPT and Claude arms."""
        self.turns.say('What is your budget?', kind='question', offers=self.cards('Dell XPS 13', 'HP Victus 15'))
        for _ in range(4):
            self.turns.say('Which colour?', kind='question')
        self.runner.job(KC)
        other = dict(id='C01', kind='card', turns=[])
        for t in self.rec(KC)['turns']:
            other['turns'].append(c611.new_turn(c611.next_line(CARD, other)))
            other['turns'][-1].update(status='ok', reply=dict(text=t['reply']['text']))
            if c611.waiting(other):
                cli.judge(CARD, other)
        self.assertEqual([t['say'] for t in other['turns']], self.sent())

    def test_an_error_or_an_empty_reply_is_sent_again_once(self):
        for bad in (dict(run_error=RuntimeError('x')), dict(prepare_error=RuntimeError('x')), dict(text=' ')):
            self.store.path(K1).unlink(missing_ok=True)
            self.turns.seen.clear()
            self.turns.add(Step(**bad))
            self.turns.say('Fine.')
            self.runner.job(K1)
            rec = self.rec(K1)
            self.assertEqual(len(self.sent()), 2)
            self.assertEqual(rec['turns'][0]['status'], 'ok')
            self.assertIn('sent again after', rec['departures'][0])

    def test_a_second_failure_is_no_answer_and_the_card_goes_on(self):
        for _ in range(2):
            self.turns.add(Step(run_error=RuntimeError('x')))
        self.runner.job(KC)
        rec = self.rec(KC)
        self.assertEqual([t['status'] for t in rec['turns']], ['no_answer', 'ok', 'ok', 'ok', 'ok'])
        self.assertEqual(len(self.sent()), 6)
        self.assertEqual(self.sent()[2], 'Show me some.')
        self.assertEqual(gl.validate(s.transcript(rec)), [])

    def test_an_answer_that_is_bad_is_never_run_again(self):
        self.turns.say('Nothing found.')
        self.runner.job(K1)
        self.runner.job(K1)
        self.assertEqual(len(self.sent()), 1)

    def test_scouts_own_money_limit_is_an_error_and_stays_in_the_record(self):
        self.turns.say('One.', spend='1.45')
        self.runner.job(KC)
        rec = self.rec(KC)
        self.assertEqual([t['status'] for t in rec['turns']], ['ok'] + ['no_answer'] * 4)
        self.assertIn('refused 429: spend', rec['turns'][1]['attempts'][0]['detail'])
        self.assertIn('reached its limit', rec['turns'][0]['reply']['text'])

    def test_a_version_saved_in_between_is_read_again_and_nothing_is_sent_twice(self):
        real, n = self.scout.state, []

        def stale(rec):
            state = real(rec)
            n.append(1)
            return dict(state, version=state['version'] - 1) if len(n) == 4 else state
        self.scout.state = stale
        self.runner.job(KC)
        self.assertEqual(len(self.sent()), 5)
        self.assertEqual([t['status'] for t in self.rec(KC)['turns']], ['ok'] * 5)

    def test_the_pages_daily_limit_is_our_setup_and_stops_the_run(self):
        with mock.patch.object(api, 'DAY_USD', D('0.10')), self.assertRaises(s.Stop):
            self.runner.job(K1)
        self.assertEqual(self.rec(K1)['turns'][0]['status'], None)
        self.turns.say('Fine.')
        self.runner.job(K1)
        self.assertEqual(self.rec(K1)['turns'][0]['status'], 'ok')


class Timeouts(Base):
    def slow(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        return self.turns.add(Step(gate=gate))

    def test_a_timeout_is_sent_again_once_after_the_first_turn_has_ended(self):
        self.start(seconds=0.2)
        slow = self.slow()
        quiet, calls = self.scout.quiet, []

        def watched(rec, *, stop_background):
            calls.append(stop_background)
            quiet(rec, stop_background=stop_background)
            self.assertFalse(self.scout.running(self.scout.state(rec)))   # nothing of the first send runs any more
        self.scout.quiet = watched
        for _ in range(5):
            self.turns.say()
        self.runner.job(KC)
        rec = self.rec(KC)
        self.assertEqual([t['status'] for t in rec['turns']], ['ok'] * 5)
        self.assertTrue(slow.saw_cancel)                       # the turn was stopped, so it can't run into the next
        self.assertEqual(len(self.sent()), 6)
        self.assertEqual([a['status'] for a in rec['turns'][0]['attempts']], ['timeout', 'ok'])
        self.assertEqual(calls[0], True)                       # before the resend: the background is stopped too
        self.assertIn('turn 1: sent again after timeout', rec['departures'])
        self.assertEqual(gl.validate(s.transcript(rec)), [])

    def test_a_second_timeout_is_no_answer_and_the_card_goes_on(self):
        self.start(seconds=0.2)
        self.slow(), self.slow()
        for _ in range(4):
            self.turns.say()
        self.runner.job(KC)
        rec = self.rec(KC)
        self.assertEqual([t['status'] for t in rec['turns']], ['no_answer', 'ok', 'ok', 'ok', 'ok'])
        self.assertEqual([a['status'] for a in rec['turns'][0]['attempts']], ['timeout', 'timeout'])
        self.assertEqual(len(self.sent()), 6)
        self.assertEqual(gl.validate(s.transcript(rec)), [])
        s.write_json(self.store.out / 'settings.json', dict(selection=[list(KC)]))
        line = s.status(self.store, self.control)[0]
        self.assertIn('1 resends, 1 unanswered turns', line)

    def test_a_turn_that_ended_is_kept_even_when_seen_after_the_limit(self):
        now = [0]
        self.scout.clock = lambda: now[0]
        self.scout.quiet = lambda *a, **k: None
        read, send = self.scout.state, self.scout.send

        def sends(*a):
            now[0] = 5                                         # the post is 5 s after the attempt began
            return send(*a)

        def state(rec):                                        # first seen ended at 130 s, however fast the thread is
            r = read(rec)
            if not self.scout.running(r):
                now[0] = 130
            return r
        self.scout.state, self.scout.send = state, sends
        self.runner.job(K1)
        a = self.rec(K1)['turns'][0]['attempts'][0]
        self.assertEqual(a['status'], 'ok')
        self.assertEqual(a['seconds'], 125)                     # measured from the send, not from before it

    def test_the_time_is_measured_from_the_post(self):
        clock, sending = [0.0], [False]
        self.scout.clock = lambda: clock[0]                    # only reads inside send() move this clock
        read, send = self.scout.state, self.scout.send

        def slow_read(rec):                                    # the version read before the post takes 100 s
            if sending[0]:
                clock[0] += 100
            return read(rec)

        def sends(*a):
            sending[0] = True
            try:
                return send(*a)
            finally:
                sending[0] = False
        self.scout.state, self.scout.send = slow_read, sends
        self.runner.job(KC)
        rec = self.rec(KC)
        self.assertEqual([t['status'] for t in rec['turns']], ['ok'] * 5)
        self.assertEqual(clock[0], 400)                        # turns 2 to 5 each read the version once
        self.assertEqual([a['seconds'] for t in rec['turns'] for a in t['attempts']], [0] * 5)

    def test_a_turn_still_running_after_the_limit_is_stopped(self):
        self.start(seconds=0.2)
        slow = self.slow()
        self.turns.say()
        self.runner.job(K1)
        self.assertTrue(slow.saw_cancel)
        self.assertEqual([a['status'] for a in self.rec(K1)['turns'][0]['attempts']], ['timeout', 'ok'])

    def test_the_limit_is_scouts_120_seconds(self):
        self.assertEqual(s.Scout(None, None, None).seconds, 120)


class Resume(Base):
    def interrupted(self, *, saved_turn: bool, finish: bool):
        """A crash while a message was out."""
        self.turns.say('The answer.')
        real = self.scout.wait

        def crash(rec, a, started):
            if finish:
                real(rec, a, started)
            if not saved_turn:
                a['turn'] = None
                self.store.put(rec)
            raise KeyboardInterrupt
        self.scout.wait = crash
        with self.assertRaises(KeyboardInterrupt):
            self.runner.job(K1)
        self.start()

    def test_a_saved_answer_is_used_and_not_asked_again(self):
        for saved in (True, False):              # False: the crash came before the turn's number was written
            with self.subTest(saved=saved):
                self.store.path(K1).unlink(missing_ok=True)
                self.turns.seen.clear()
                self.interrupted(saved_turn=saved, finish=True)
                self.runner.job(K1)
                rec = self.rec(K1)
                self.assertEqual(len(self.sent()), 1)
                self.assertEqual(rec['turns'][0]['reply']['text'], 'The answer.')
                self.assertIn('its saved answer is used', rec['departures'][0])
                self.assertEqual(gl.validate(s.transcript(rec)), [])

    def test_an_unfinished_message_is_sent_again_and_is_not_counted(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        self.turns.add(Step(gate=gate))
        self.scout.wait = mock.Mock(side_effect=KeyboardInterrupt)
        with self.assertRaises(KeyboardInterrupt):
            self.runner.job(K1)
        self.service._finish = lambda *a, **k: None            # the process died: nothing more was saved
        self.start()
        for _ in range(2):
            self.turns.add(Step(run_error=RuntimeError('x')))
        self.runner.job(K1)
        rec = self.rec(K1)
        self.assertEqual([a['status'] for a in rec['turns'][0]['attempts']], ['interrupted', 'error', 'error'])
        self.assertEqual(rec['departures'][:2], ['turn 1: the run was interrupted while a message was out',
                                                 'turn 1: sent again after the run stopped (interrupted)'])

    def test_the_conversation_goes_on_after_a_restart(self):
        self.turns.say('What is your budget?', kind='question')
        self.scout.worst = mock.Mock(side_effect=[D(0), D(1000)])
        with self.assertRaises(s.Stop):
            self.runner.job(KC)
        self.start()
        for _ in range(4):
            self.turns.say()
        self.runner.job(KC)
        self.assertEqual(self.sent(), ['A laptop in Lebanon.', 'Up to $900. Show me some.', 'Line 3.', 'Line 4.', 'Line 5.'])
        self.assertEqual(len({c['id'] for c, _ in self.turns.seen}), 1)

    def test_a_record_of_another_item_is_refused(self):
        self.runner.job(K1)
        rec = self.rec(K1)
        s.write_json(self.store.path(('scout', 'S13', 1)), rec)
        with self.assertRaises(s.Stop):
            self.runner.job(('scout', 'S13', 1))

    def test_a_write_is_whole_or_not_at_all(self):
        path = self.dir / 'x.json'
        s.write_json(path, dict(a=1))
        with mock.patch.object(s.os, 'replace', side_effect=PermissionError), mock.patch.object(s.time, 'sleep'), \
                self.assertRaises(PermissionError):
            s.write_json(path, dict(a=2))
        self.assertEqual(json.loads(path.read_text('utf-8')), dict(a=1))


class ControlResume(Base):
    """The control after a crash: an interrupted send is not a used try, and its booked hold stays counted."""

    def control_runner(self, send, log):
        return s.ControlRunner(self.control, send=send, hold=lambda job: Hold(log, job), stop_usd=D(20),
                               reader=cli.judge)

    def test_an_interrupted_send_is_sent_again_and_its_money_kept(self):
        log, n = [], []

        def interrupted(body):
            n.append(1)
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.control_runner(interrupted, log).item(SINGLES['S01'])
        rec = json.loads(self.control.path('S01').read_text('utf-8'))
        self.assertEqual(rec['turns'][0]['attempts'][0]['status'], 'sending')
        self.assertEqual(self.control.spent(), D(1))

        def failing(body):
            n.append(2)
            raise RuntimeError('x')
        self.control_runner(failing, log).item(SINGLES['S01'])        # two real tries after the interruption
        rec = json.loads(self.control.path('S01').read_text('utf-8'))
        self.assertEqual([a['status'] for a in rec['turns'][0]['attempts']], ['interrupted', 'transport_error',
                                                                               'transport_error'])
        self.assertEqual((rec['turns'][0]['status'], n), ('no_answer', [1, 2, 2]))
        self.assertEqual(rec['turns'][0]['attempts'][0]['booked_usd'], '1')
        self.assertEqual(self.control.spent(), D(3))
        self.assertEqual(rec['departures'], ['turn 1: the run was interrupted while a message was out',
                                             'turn 1: sent again after the run stopped (interrupted)'])
        t = s.control_transcript(rec)
        self.assertEqual(gl.validate(t), [])
        self.assertIn('turn 1: sent again after the run stopped (interrupted)', t['departures'])
        s.write_json(self.store.out / 'settings.json', dict(selection=[['control', 'S01', 1]]))
        self.assertIn('control: 1 done, 0 not finished, 1 resends, 1 unanswered turns', s.status(self.store, self.control)[1])

    def test_an_ordinary_failure_still_uses_a_try(self):
        replies = iter([RuntimeError('x'), control_reply('Take the **Dell XPS 13**: https://shop.example/p/a')])

        def send(body):
            r = next(replies)
            if isinstance(r, Exception):
                raise r
            return r
        self.control_runner(send, []).item(SINGLES['S01'])
        rec = json.loads(self.control.path('S01').read_text('utf-8'))
        self.assertEqual([a['status'] for a in rec['turns'][0]['attempts']], ['transport_error', 'ok'])
        self.assertEqual(rec.get('departures', []), [])


class Catalogue(unittest.TestCase):
    def search(self, ages, run='r1'):
        return SimpleNamespace(shops=[SimpleNamespace(shop_id=k) for k in ages], allowed_age=lambda: timedelta(hours=36),
                               catalog=lambda: SimpleNamespace(pinned_run=run, age=lambda i, at: ages[i]))

    def test_shops_that_fall_to_live_reads_are_written_once(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            ages = dict(a=timedelta(hours=1), b=None, c=timedelta(hours=35))
            said = []
            path = Path(tmp) / 'stale-shops.jsonl'
            check = s.Freshness(self.search(ages), 'r1', path, now=lambda: dry.START, emit=said.append)
            check(K1)
            ages['c'] = timedelta(hours=37)
            check(KC)
            check(KC)
            rows = [json.loads(x) for x in path.read_text('utf-8').splitlines()]
            self.assertEqual([r['stale'] for r in rows], [['b'], ['c']])
            self.assertEqual(rows[1]['before'], 'scout/C01/1')
            self.assertEqual(len(said), 2)
            again = s.Freshness(self.search(ages), 'r1', path, now=lambda: dry.START, emit=said.append)
            again(K1)                                          # a restart does not write them again
            self.assertEqual(len(path.read_text('utf-8').splitlines()), 2)
            with self.assertRaisesRegex(s.Stop, 'catalogue changed'):
                s.Freshness(self.search(ages, run='r2'), 'r1', path)(K1)


class Ledger:
    def __init__(self, denied=None, broken=False):
        self.denied, self.broken, self.calls = denied, broken, []

    def reserve(self, kind, charge, seconds):
        if self.broken:
            raise OSError('down')
        if self.denied:
            raise BudgetDenied(self.denied)
        log = self.calls

        class Attempt:
            ledger = SimpleNamespace(recover=lambda: None)

            def record(self, usage): pass
            def dispatch(self): pass
            def complete(self, usd, seconds): log.append(usd)
            def release(self): log.append('released')
        return Attempt()


class Money(Base):
    def budget(self, meter=None, **kw):
        return s.MeteredBudget(JobBudget(Ledger(**kw), seconds=25), meter or self.meter, self.watch)

    def test_a_hold_is_on_disk_before_the_call_and_a_crash_keeps_it(self):
        self.meter.who = 'x'
        self.budget().reserve_spend(D('0.40'))
        again = s.Meter(self.meter.path, D(50))
        self.assertEqual((again.total(), again.total('x'), again.left()), (D('0.40'), D('0.40'), D('49.60')))

    def test_known_unknown_and_too_high_costs(self):
        b = self.budget()
        b.reserve_spend(D('0.40')).commit(D('0.05'))
        self.assertEqual(self.meter.total(), D('0.05'))
        b.reserve_spend(D('0.40')).commit(None)               # unknown is never zero
        self.assertEqual(self.meter.total(), D('0.45'))
        b.reserve_spend(D('0.40')).commit(D('0.60'))          # above its hold: what it really cost
        self.assertEqual(self.meter.total(), D('1.05'))
        b.reserve_spend(D('0.40')).release()
        self.assertEqual(self.meter.total(), D('1.05'))

    def test_a_call_that_does_not_fit_is_refused_with_holds_and_the_control_counted(self):
        meter = s.Meter(self.dir / 'm.jsonl', D(3), others=lambda: D(1))
        self.budget(meter).reserve_spend(D('1.50'))
        self.assertIsNone(self.budget(meter).reserve_spend(D('0.51')))
        self.assertIn('stop limit', self.watch.faults[0])
        self.assertIsNotNone(self.budget(meter).reserve_spend(D('0.50')))
        self.assertEqual(meter.left(), D(0))

    def test_parallel_calls_can_not_pass_the_limit_together(self):
        meter = s.Meter(self.dir / 'm.jsonl', D(1))
        got, threads = [], []
        for _ in range(8):
            threads.append(threading.Thread(target=lambda: got.append(meter.hold(D('0.30')))))
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sum(g is not None for g in got), 3)

    def test_an_unreadable_spending_file_stops(self):
        self.meter.path.parent.mkdir()
        self.meter.path.write_text('{"event": "ho', 'utf-8')
        with self.assertRaises(s.Stop):
            s.Meter(self.meter.path, D(50))

    def test_the_ledgers_refusals(self):
        for reason, fault in (('buyer:x exhausted: spend', 0), ('Run deadline includes final verification and writer', 0),
                              ('project exhausted: spend', 1), ('Project or job is stopped', 1)):
            self.watch.faults.clear()
            self.assertIsNone(self.budget(denied=reason).reserve_spend(D('0.10')))
            self.assertEqual(len(self.watch.faults), fault, reason)
        self.assertEqual(self.meter.total(), D(0))
        with self.assertRaises(OSError):
            self.budget(broken=True).reserve_spend(D('0.10'))
        self.assertEqual(self.meter.total(), D('0.10'))       # it may have been reserved

    def test_a_message_whose_worst_case_does_not_fit_is_not_sent(self):
        self.meter.ceiling = D('2.49')                        # the conversation's 1.50 and one buyer job
        with self.assertRaisesRegex(s.Stop, 'stop limit'):
            self.runner.job(K1)
        self.assertEqual(self.sent(), [])
        self.meter.ceiling = D('2.50')
        self.runner.job(K1)

    def test_a_fault_on_our_side_is_not_scouts_answer(self):
        def step(text):
            self.turns.say(text)
            inner = self.turns.prepare

            def prepare(c, t):
                self.watch.fault('the model route answered insufficient_credits')
                return inner(c, t)
            return prepare
        with mock.patch.object(self.turns, 'prepare', step('Cut short.')), self.assertRaises(s.Stop):
            self.runner.job(K1)
        rec = self.rec(K1)
        self.assertEqual((rec['turns'][0]['status'], rec['turns'][0]['reply']['text']), ('ok', 'Cut short.'))
        self.assertIn('insufficient_credits', rec['departures'][0])
        self.assertIn('the answer is kept', rec['departures'][0])
        self.assertNotIn('sent again', ' '.join(rec['departures']))
        self.start()
        self.runner.job(K1)                                    # the restart goes on; nothing is asked twice
        self.assertEqual(len(self.sent()), 1)
        self.assertEqual(self.rec(K1)['turns'][0]['reply']['text'], 'Cut short.')

    def test_a_fault_on_our_side_with_no_answer_is_not_counted_and_is_sent_again(self):
        self.turns.add(Step(run_error=RuntimeError('x')))
        inner = self.turns.prepare

        def prepare(c, t):
            self.watch.fault('the ledger refused a call: project')
            return inner(c, t)
        with mock.patch.object(self.turns, 'prepare', prepare), self.assertRaises(s.Stop):
            self.runner.job(K1)
        rec = self.rec(K1)
        self.assertEqual([a['status'] for a in rec['turns'][0]['attempts']], ['setup'])
        self.assertEqual(rec['departures'], ['turn 1: a send stopped the run (the ledger refused a call: project)'])
        self.start()
        self.turns.say('The answer.')
        self.runner.job(K1)
        rec = self.rec(K1)
        self.assertEqual([a['status'] for a in rec['turns'][0]['attempts']], ['setup', 'ok'])
        self.assertEqual(rec['departures'][1], 'turn 1: sent again after the run stopped (setup)')

    def test_a_fault_between_messages_is_written_down(self):
        self.turns.say('What is your budget?', kind='question')
        quiet = self.scout.quiet

        def faulty(rec, **kw):
            quiet(rec, **kw)
            self.watch.fault('the ledger refused a call: background')
        self.scout.quiet = faulty
        self.turns.say()
        self.runner.job(K1)
        rec = self.rec(K1)
        self.assertEqual([t['status'] for t in rec['turns']], ['ok', 'ok'])
        self.assertIn('turn 2: before this message: a fault on our side (the ledger refused a call: background)',
                      rec['departures'])
        self.assertTrue(rec['departures'][-1].startswith('after the last message: a fault on our side'))

    def test_amounts(self):
        def left(stop='60', already='10', graders='15'):
            return s.money_of(SimpleNamespace(stop_usd=D(stop), already_usd=D(already), graders_usd=D(graders)))
        self.assertEqual(left(), D(35))
        for bad in (dict(stop='81'), dict(stop='0'), dict(already='-1'), dict(graders='0'), dict(already='45'),
                    dict(stop='NaN'), dict(already='Infinity')):
            with self.assertRaises(s.Stop, msg=str(bad)):
                left(**bad)


class Real(unittest.TestCase):
    """The real turns (reader, tool loop, checker) with scripted models on synthetic shops, through the meter."""

    def test_every_model_call_goes_through_the_meter_and_the_card_is_rendered(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmp, \
                mock.patch.dict(os.environ, {'TECHSCOUT_ENGINE': 'scout', DIR_ENV: str(Path(tmp) / 'c'),
                                             'TECHSCOUT_SCOUT_MESSAGES': 'append'}):
            calls = []

            class Paying(ScriptedProvider):
                def generate(self, instructions, data, output, *, budget, cancelled=None, timeout_seconds=None):
                    hold = budget.reserve_spend(D('0.20'))
                    calls.append(hold is not None)
                    if hold is None:
                        return ModelResult('budget_denied', None, dict(billing='not_sent'))
                    out = super().generate(instructions, data, output, budget=budget)
                    hold.dispatch()
                    hold.commit(D('0.002'))
                    return out

            class Reader(Scripted):
                def generate(self, instructions, data, output, *, budget, **kw):
                    budget.reserve_spend(D('0.10')).commit(D('0.004'))
                    return super().generate(instructions, data, output, budget=budget, **kw)

            def ledger(run_id):
                return JobBudget(Ledger(), seconds=25), SimpleNamespace(enter_final_phase=lambda: None)

            def agent():
                w = web()
                return ScoutAgent(Paying(found_sony()), web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]),
                                  budget_factory=ledger, config=RunConfig(max_turns=5))
            app = create_app(budget_factory=ledger, team_budget_factory=None, agent_factory=agent,
                             runs_dir=Path(tmp) / 'runs', allowed_hosts=('testserver',), conversations=True,
                             conversation_reader=Reader(answer('need', [ch('exact_model', 'set', 'Sony WH-CH520 black',
                                                                           value_text='Sony WH-CH520')])))
            service = app.state.conversations
            self.addCleanup(service.close, 5)
            meter, watch = s.Meter(Path(tmp) / 'spend.jsonl', D(50)), s.Watch()
            s.install(service.runner, meter, watch)
            store = s.Store(Path(tmp) / 'out')
            items = dict(S01=dict(id='S01', kind='single', language='en', text='Sony WH-CH520 black'))
            runner = s.Runner(store, items, s.Scout(TestClient(app), service, watch), meter, emit=lambda *_: None)
            runner.job(K1)
            rec = json.loads(store.path(K1).read_text('utf-8'))
            self.assertEqual(watch.faults, [])
            self.assertTrue(calls and all(calls))
            self.assertEqual(meter.total(), D('0.004') + D('0.002') * len(calls))
            self.assertEqual(D(rec['spend_usd']), meter.total())
            shown = rec['turns'][0]['reply']['cards'][0]
            self.assertEqual((shown['number'], shown['currency'], shown['condition'] in ('new', 'unknown')), (1, 'USD', True))
            self.assertEqual(rec['turns'][0]['read']['options'], 1)
            t = s.transcript(rec)
            self.assertEqual(gl.validate(t), [])
            self.assertIn(shown['url'], gl.links_of(t['turns'][0]))
            service.close(5)

    def test_install_keeps_the_providers_signature_and_sees_faults(self):
        class Provider:
            def generate(self, instructions, data, output, *, budget, parts=None, timeout_seconds=None):
                return ModelResult('insufficient_credits', None, dict(actual_model='openai/gpt-6.2-sol'))
        p = Provider()
        turns = SimpleNamespace(reader_provider=p, reader_budget=lambda r: None,
                                runner_factory=lambda: SimpleNamespace(provider=p, budget_factory=None))
        watch = s.Watch()
        s.install(turns, None, watch)
        self.assertTrue(_accepts(p.generate, 'parts') and _accepts(p.generate, 'timeout_seconds'))
        made = turns.runner_factory()
        made.provider.generate('', {}, None, budget=None)
        self.assertEqual(watch.faults, ['the model route answered insufficient_credits'])   # seen once, not twice
        for call in (lambda: turns.reader_budget('r'), lambda: made.budget_factory('r')):
            with self.assertRaises(s.Stop):                # never a call without a ledger budget
                call()
        turns.reader_budget = None
        with self.assertRaises(s.Stop):
            s.install(turns, None, watch)


class Build(unittest.TestCase):
    def test_the_server_is_made_as_deployed_and_only_the_daily_limit_is_raised(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp = Path(tmp)
            shops = tmp / 'db/scout-shops.json'
            shops.parent.mkdir()
            shops.write_text('[]')
            (tmp / 'inference.json').write_text('{}')
            cfg = SimpleNamespace(route=SimpleNamespace(model=c611.MODEL, provider='openai'), effort='medium')
            asked, made = [], []
            search = SimpleNamespace(shops=[SimpleNamespace(shop_id='a')], allowed_age=lambda: timedelta(hours=36),
                                     ensure_snapshot=asked.append, catalog=lambda: SimpleNamespace(
                                         pinned_run='r1', age=lambda i, at: timedelta(hours=1)))

            def app(**kw):
                made.append(kw)
                return create_app(**dict(kw, refresh_catalog=False), agent_factory=lambda: None, conversation_reader=Scripted())
            env = dict({n: 'x' for n in s.NEEDED}, OPENROUTER_API_KEY='test', TECHSCOUT_SHOPS_FILE='elsewhere.json')
            before = {k: v for k, v in s.api_limits().items()}
            args = SimpleNamespace(inference=tmp / 'inference.json', catalog_run='r1')
            store = s.Store(tmp / 'out')
            with mock.patch.dict(os.environ, env), mock.patch('app.inference.load_inference_config', lambda p: cfg),                     mock.patch('app.scout.catalog.ShopSearch', lambda w: search),                     mock.patch('app.scout.shops.ensure_current', lambda: shops.parent),                     mock.patch('app.scout.server.create_app', app):
                built = s.build(args, store, s.Meter(store.out / 'spend.jsonl', D(5)), s.Watch())
                self.assertEqual(made, [dict(allowed_hosts=('testserver',), refresh_catalog=True, conversations=True,
                                             runs_dir=store.out / 'runs')])
                self.assertEqual({k: os.environ[k] for k in s.SET}, s.SET)
                self.assertEqual(os.environ['TECHSCOUT_SHOPS_FILE'], str(store.out / 'shops/scout-shops.json'))
                self.assertEqual((asked, built.facts['catalogue']['fresh_shops']), (['r1'], 1))
                self.assertGreater(api.DAY_USD, 1000)
                self.assertEqual(s.api_limits(), before)
                self.assertEqual(built.scout.service.runner.mode, 'hybrid')
                built.before(K1)
                built.close()
                self.assertEqual(api.DAY_USD, D(5))
                cfg.effort = 'low'
                with self.assertRaises(s.Stop):
                    s.build(args, store, None, s.Watch())


class Code(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git('init', '-q')
        for p in ('app/a.py', 'config/c.json', 'eval/e.py', 'eval/buyer_rules_613.py', '.gitignore'):
            (self.root / p).parent.mkdir(exist_ok=True)
            (self.root / p).write_text('x\n' if p != '.gitignore' else '*.hid\n')
        self.commit()
        self.base = self.git('rev-parse', 'HEAD').strip()

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.root), '-c', 'user.name=t', '-c', 'user.email=t@t.example',
                               '-c', 'core.autocrlf=false', *args], check=True, capture_output=True, text=True).stdout

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-qm', 'x')

    def check(self):
        return s.check_code(self.root, base=self.base, rules_base=self.base)

    def test_same_app_and_config_and_a_clean_tree(self):
        self.assertEqual(self.check(), self.base)
        (self.root / 'eval/e.py').write_text('y\n')
        with self.assertRaisesRegex(s.Stop, 'clean'):
            self.check()
        self.commit()
        self.assertNotEqual(self.check(), self.base)          # other folders may differ, once committed

    def test_refusals(self):
        for path, why in (('app/a.py', 'app/ or config/'), ('config/c.json', 'app/ or config/'), ('app/new.py', 'app/ or config/'),
                          ('eval/buyer_rules_613.py', 'buyer rules')):
            self.git('reset', '-q', '--hard', self.base)
            (self.root / path).write_text('changed\n')
            with self.assertRaisesRegex(s.Stop, 'clean'):
                self.check()
            self.commit()
            with self.assertRaisesRegex(s.Stop, why):
                self.check()

    def test_files_git_does_not_show(self):
        (self.root / 'app/z.hid').write_text('x')
        with self.assertRaisesRegex(s.Stop, 'ignored'):
            self.check()
        (self.root / 'app/z.hid').unlink()
        self.git('update-index', '--assume-unchanged', 'app/a.py')
        with self.assertRaisesRegex(s.Stop, 'hidden'):
            self.check()

    def test_the_constants(self):
        self.assertEqual((s.SCOUT_COMMIT, s.RULES_COMMIT), ('437c4ba', '8d3d3bc'))

    def test_route_environment_and_catalogue(self):
        def cfg(model=c611.MODEL, provider='openai', effort='medium'):
            return SimpleNamespace(route=SimpleNamespace(model=model, provider=provider), effort=effort)
        s.check_route(cfg())
        for bad in (cfg(model='x'), cfg(provider='x'), cfg(effort='high')):
            with self.assertRaises(s.Stop):
                s.check_route(bad)
        env = {n: 'x' for n in s.NEEDED}
        s.check_env(env)
        for bad in (dict(env, TECHSCOUT_CATALOG_MAX_AGE_HOURS='99'), dict(env, TECHSCOUT_CATALOG_URL=' ')):
            with self.assertRaises(s.Stop):
                s.check_env(bad)
        now = dry.START

        def search(run='r1', hours=(1,) * 10):
            return SimpleNamespace(shops=[SimpleNamespace(shop_id=str(n)) for n in range(len(hours))],
                                   allowed_age=lambda: timedelta(hours=36), catalog=lambda: SimpleNamespace(
                                       pinned_run=run, age=lambda i, at: None if hours[int(i)] is None else timedelta(hours=hours[int(i)])))
        self.assertEqual(s.check_catalogue(search(), 'r1', now)['fresh_shops'], 10)
        for bad in (search('r2'), search(hours=(1,) * 8 + (None, 1) * 1 + (30,)), search(hours=()), search(hours=(29,) * 10)):
            with self.assertRaises(s.Stop):
                s.check_catalogue(bad, 'r1', now)


class Plan(unittest.TestCase):
    def test_everything_planned_runs_once_in_pairs_whose_order_alternates(self):
        keys = s.selection()
        self.assertEqual(sorted(keys), sorted(k for k in c610.plan() if k[0] in ('scout', 'control')))
        self.assertEqual((len(keys), len(set(keys))), (118, 118))
        first, rest = keys[:70], keys[70:]
        for n in range(0, 70, 2):
            a, b = first[n:n + 2]
            self.assertEqual(a[1:], b[1:])
            self.assertEqual([a[0], b[0]], ['scout', 'control'] if n % 4 == 0 else ['control', 'scout'])
        self.assertEqual({(k[0], k[2] > 1) for k in rest}, {('scout', True)})
        self.assertEqual({k[1][0] for k in first[:40]}, {'S'})

    def test_what_the_protocol_drops(self):
        self.assertEqual(len(s.selection(conversation=False)), 80)
        self.assertEqual(len(s.selection(repeats=False)), 70)
        self.assertEqual({k[0] for k in s.selection(control=False)}, {'scout'})

    def test_plan_calls_nothing(self):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(s.subprocess, 'run', side_effect=AssertionError):
            self.assertEqual(s.main(['plan']), 0)
        self.assertIn('118 items', out.getvalue())


class Live(Base):
    """The whole command with a made-up server, control and reader."""

    def setUp(self):
        super().setUp()
        self.sealed = self.dir / 'items.json'
        doc = dry.made_up_items()
        doc['singles'], doc['cards'] = doc['singles'][:2], doc['cards'][:1]
        self.sealed.write_text(json.dumps(doc), 'utf-8')
        self.sha = c610.sha256(self.sealed.read_bytes())
        (self.dir / 'inference.json').write_text('{}')
        self.log, self.reads, self.code = [], [], 'abc'
        self.read_result = 0
        self.ledger = []

    def env(self, args, store, meter, watch):
        self.meter, self.watch, self.scout.watch = meter, watch, watch
        scout = self.scout
        real = scout.send

        def send(rec, *a):
            self.log.append(f'scout/{rec["item"]}/{rec["run"]}')
            return real(rec, *a)
        scout.send = send

        def control(body):
            self.log.append('control')
            self.assertEqual(body['messages'][0], dict(role='system', content=c611.LINE))
            return control_reply('Take the **Dell XPS 13**, $500: https://shop.example/p/a')

        def reader(folder, evidence):
            self.reads.append(len(gl.load(folder)))
            if self.read_result == 0:
                ev = gl.Evidence(evidence)
                for link in gl.wanted(gl.load(folder), ev, s.now_utc()):
                    ev.add(dict(url=link['url'], host=link['host'], read_at=s.iso(s.now_utc()), status='failed', reason='x',
                                requested=False, attempts=0, facts=None, final_url=None))
            return self.read_result
        return SimpleNamespace(scout=scout, before=lambda k: None, close=lambda: setattr(scout, 'send', real),
                               control_send=control, control_hold=lambda job: Hold(self.ledger, job), reader=reader, facts={})

    def command(self, *extra, sha=None, live=True, trial=True, stop='60'):
        return ['run', '--requests', str(self.sealed), '--sha256', sha or self.sha, '--inference',
                str(self.dir / 'inference.json'), '--catalog-run', 'r1', '--out', str(self.store.out), '--stop-usd', stop,
                '--already-usd', '5', '--graders-usd', '15', *(['--live'] if live else []),
                *(['--trial'] if trial else []), *extra]

    def go(self, *a, builder=None, **kw):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = s.main(self.command(*a, **kw), builder=builder or self.env, code=lambda: self.code)
        self.out = out.getvalue() + err.getvalue()
        return code

    def test_refusals_before_anything_is_built(self):
        never = mock.Mock(side_effect=AssertionError)
        for kw, why in ((dict(live=False), '--live'), (dict(sha='0' * 64), 'SHA-256'), (dict(trial=False), 'sealed file'),
                        (dict(stop='20'), 'nothing is left')):
            self.assertEqual(self.go(builder=never, **kw), 1)
            self.assertIn(why, self.out)

        def dirty():
            raise s.Stop('the working tree is not clean')
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(s.main(self.command(), builder=never, code=dirty), 1)
        self.assertIn('clean', err.getvalue())
        with c611.Lock(SimpleNamespace(out=self.store.out)):
            self.assertEqual(self.go(builder=never), 1)
        self.assertIn('another run holds', self.out)

    def test_a_request_file_inside_the_output_and_an_output_inside_the_repository(self):
        inside = self.store.out / 'items.json'
        inside.parent.mkdir()
        inside.write_bytes(self.sealed.read_bytes())
        self.sealed = inside
        self.assertEqual(self.go(builder=mock.Mock(side_effect=AssertionError)), 1)
        with redirect_stderr(io.StringIO()):
            self.assertEqual(s.main(['status', '--out', str(s.ROOT / 'eval/x')]), 1)

    def test_a_whole_run_then_the_same_command_repeats_nothing(self):
        self.assertEqual(self.go(), 0, self.out)
        self.assertIn('10 of 10 items done', self.out)         # three pairs, and Scout's two singles twice more
        order = list(dict.fromkeys(x.rsplit('/', 1)[0] + '/' + x[-1] if '/' in x else f'{x}{n}' for n, x in enumerate(self.log)))
        self.assertEqual([x[:9] for x in order[:4]], ['scout/S01', 'control1', 'control2', 'scout/S02'])
        sent = len(self.log)
        self.start()
        self.assertEqual(self.go(), 0, self.out)
        self.assertEqual(len(self.log), sent)
        settings = json.loads((self.store.out / 'settings.json').read_text('utf-8'))
        self.assertEqual((settings['commit'], settings['catalogue_run'], settings['requests'], len(settings['selection'])),
                         ('abc', 'r1', self.sha, 10))
        self.assertEqual(settings['limits']['CONVERSATION_USD'], '1.50')
        self.assertEqual(len(list(self.store.out.glob('start-*.json'))), 2)
        for path in list((self.store.out / 'reading').rglob('*.json')):
            self.assertNotIn('"key"', path.read_text('utf-8'))

    def test_another_setup_in_the_same_folder_is_refused(self):
        self.assertEqual(self.go(), 0, self.out)
        self.assertEqual(self.go('--no-repeats'), 1)           # nothing is dropped after results are seen
        self.assertIn('selection', self.out)
        self.code = 'def'
        self.assertEqual(self.go(), 1)
        self.assertIn('commit', self.out)

    def test_the_stop_limit_never_leaves_an_item_with_one_arm(self):
        self.assertEqual(self.go(stop='24.40'), 1)             # 4.40 for both arms: 4.50 is needed to start a pair
        self.assertIn('stop limit', self.out)
        self.assertEqual(self.log, [])
        (self.store.out / 'money.json').unlink()               # nothing was sent: as if this were a new folder
        self.assertEqual(self.go(stop='24.52'), 1)             # one pair fits, then it stops cleanly
        self.assertEqual({x.split('/')[0] for x in self.log}, {'scout', 'control'})
        done, left = s.coverage(self.store, self.control)
        self.assertEqual({k[1] for k in done} , {'S01'})
        self.assertEqual(len(done) + len(left), 10)
        self.assertFalse((self.store.out / 'run.lock').exists())
        self.assertTrue(self.reads)                            # what was answered was still read
        self.start()
        self.assertEqual(self.go(), 1)                         # the first start's amounts can't be raised
        self.assertIn('may not raise the limit', self.out)
        self.assertIn('--stop-usd 24.52', self.out)

    def test_the_amounts_of_the_first_start_are_frozen(self):
        self.assertEqual(self.go(stop='24.52'), 1)
        sent = len(self.log)
        for extra, kw in ((('--already-usd', '4'), {}), ((), dict(stop='25'))):
            with self.subTest(extra=extra, kw=kw):
                cmd = self.command(**kw)
                if extra:
                    cmd[cmd.index('--already-usd') + 1] = extra[1]
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(s.main(cmd, builder=self.env, code=lambda: self.code), 1)
                self.assertIn('may not raise the limit', err.getvalue())
        self.assertEqual(len(self.log), sent)
        self.assertEqual(self.go(stop='24'), 1)                # lower is allowed; it then stops for money
        self.assertIn('stop limit', self.out)
        money = json.loads((self.store.out / 'money.json').read_text('utf-8'))
        self.assertEqual((money['stop_usd'], money['already_usd'], money['graders_usd']), ('24.52', '5', '15'))

    def test_the_control_gets_only_what_scout_leaves(self):
        seen = []
        real = s.ControlRunner

        def runner(store, **kw):
            seen.append(kw['stop_usd'])
            return real(store, **kw)
        with mock.patch.object(s, 'ControlRunner', runner):
            self.meter.path.parent.mkdir(parents=True, exist_ok=True)
            i = self.meter.hold(D('7'))
            self.assertIsNotNone(i)
            self.assertEqual(self.go(), 0, self.out)
        self.assertEqual(set(seen), {D(40) - D(7)})

    def test_the_control_card_has_five_turns_and_one_history(self):
        self.go()
        rec = json.loads(self.control.path('C01').read_text('utf-8'))
        self.assertEqual((len(rec['turns']), rec['done']), (5, True))
        t = s.control_transcript(rec)
        self.assertEqual(gl.validate(t), [])
        self.assertEqual((t['arm'], t['run']), ('control', 1))
        self.assertNotIn('scout', json.dumps(rec).lower().replace('techscout', ''))

    def test_the_reader_runs_before_replies_wait_too_long_and_a_broken_one_stops(self):
        now = [s.now_utc()]
        with mock.patch.object(s, 'now_utc', lambda: now[0]):
            self.assertEqual(self.go(), 0, self.out)
            self.assertEqual(self.reads[-1], 10)
        (self.store.out / 'evidence/index.jsonl').unlink()
        self.reads.clear()
        self.read_result = 1
        self.start()
        self.assertEqual(self.go(), 1)
        self.assertEqual(len(self.reads), 2)
        self.assertIn('run it by hand', self.out)

    def test_interrupted_by_hand(self):
        builder = self.env

        def stopping(*a):
            env = builder(*a)
            n = []

            def before(key):
                n.append(key)
                if len(n) == 2:
                    raise KeyboardInterrupt
            env.before = before
            return env
        self.assertEqual(self.go(builder=stopping), 1)
        self.assertIn('STOPPED by hand', self.out)
        self.assertFalse((self.store.out / 'run.lock').exists())
        self.start()
        self.assertEqual(self.go(), 0, self.out)

    def test_export_status_and_departures(self):
        self.assertEqual(self.go(), 0, self.out)
        for arm in ('scout', 'control'):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(s.main(['wrong', '--out', str(self.store.out), '--arm', arm, '--id', 'C01', '--run-no', '1',
                                         '--turn', '2', '--text', 'made up']), 0)
        out, to = io.StringIO(), self.dir / 'to'
        with redirect_stdout(out), redirect_stderr(out):
            self.assertEqual(s.main(['status', '--out', str(self.store.out)]), 0)
            self.assertEqual(s.main(['export', '--out', str(self.store.out), '--to', str(to)]), 1)
        self.assertIn('not finished: none', out.getvalue())
        self.assertIn('trial', out.getvalue())
        p = self.store.out / 'settings.json'
        p.write_text(p.read_text('utf-8').replace('"trial": true', '"trial": false'), 'utf-8')
        with redirect_stdout(out):
            self.assertEqual(s.main(['export', '--out', str(self.store.out), '--to', str(to)]), 0)
        found = gl.load(to)
        self.assertEqual(len(found), 10)
        for arm in ('scout', 'control'):
            t = next(t for t in found if (t['arm'], t['item']) == (arm, 'C01'))
            self.assertIn('the buyer rules chose wrongly: made up', t['departures'][-1])
        rec = self.store.all()[0]                              # a lost or foreign record is seen, never left out
        self.store.path((rec['arm'], rec['item'], rec['run'])).unlink()
        with redirect_stderr(out), redirect_stdout(out):
            self.assertEqual(s.main(['export', '--out', str(self.store.out), '--to', str(self.dir / 'to2')]), 0)
        self.assertIn('not finished, left out: ' + '/'.join(map(str, (rec['arm'], rec['item'], rec['run']))), out.getvalue())


class Reader(Base):
    def test_due_counts_the_longest_next_item_and_leaves_replies_under_an_hour(self):
        now = [s.now_utc()]
        self.turns.say('Take one.', offers=self.cards('Dell XPS 13'))
        self.runner.job(K1)
        reading = s.Reading(self.store.out, self.store, self.control, reader=lambda *_: 0, now=lambda: now[0])
        self.assertFalse(reading.due(timedelta(minutes=20)))
        now[0] += timedelta(minutes=11)
        self.assertTrue(reading.due(timedelta(minutes=20)))
        self.assertLessEqual(max(s.LONGEST.values()), 20 * 60)

    def test_the_command_is_the_reader_of_every_arm(self):
        self.assertEqual(s.reader_command(Path('a'), Path('b'))[1:],
                         ['-m', 'eval.grade_links', 'read', 'a', '--out', 'b', '--live'])

    def test_a_pair_that_ran_far_apart_is_stated_and_kept(self):
        self.turns.say('Take one.')
        self.runner.job(K1)
        c611.Runner(self.control, send=lambda b: control_reply('Take one.'), hold=lambda j: Hold([], j), stop_usd=D(5),
                    reader=cli.judge).item(SINGLES['S01'])
        self.assertFalse(any(t['departures'] for t in s.transcripts(self.store, self.control, partial=False)))
        rec = self.rec(K1)
        for a in rec['turns'][0]['attempts']:
            a['sent'] = '2026-12-01T00:00:00.000Z'
            a['received'] = '2026-12-01T00:00:10.000Z'
        self.store.put(rec)
        found = s.transcripts(self.store, self.control, partial=False)
        self.assertTrue(all('minutes apart' in t['departures'][-1] for t in found))
        self.assertEqual(len(found), 2)


class Graders(Base):
    def test_the_graders_path_runs_on_both_arms(self):
        items = {r['id']: r for k in ('singles', 'cards') for r in dry.made_up_items()[k]}
        self.runner.items = c611.items_of(dry.made_up_items())
        self.turns.say('Here it is.', offers=self.cards('Dell XPS 13'))
        self.runner.job(K1)
        for _ in range(5):
            self.turns.say('Here it is.', offers=self.cards('Dell XPS 13', 'HP Victus 15'))
        self.runner.job(KC)
        for item in ('S01', 'C01'):
            c611.Runner(self.control, send=lambda b: control_reply('Take the **Dell XPS 13**, $500: https://shop.example/p/a'),
                        hold=lambda j: Hold([], j), stop_usd=D(20), reader=cli.judge).item(self.runner.items[item])
        found = s.transcripts(self.store, self.control, partial=False)
        for t in found:
            self.assertEqual(gl.validate(t), [])
        self.assertEqual(gm.check_items(found, items), [])
        at = max(gl.utc(x['replied_at']) for t in found for x in t['turns']) + timedelta(minutes=5)
        page = ('<title>Dell XPS 13</title><meta property="product:price:amount" content="500">'
                '<meta property="product:price:currency" content="USD"><p>' + 'Dell XPS 13 USD 500 in stock ' * 20 + '</p>')
        reader = SafeWeb(transport=httpx2.MockTransport(lambda r: httpx2.Response(200, headers={'content-type': 'text/html'}, text=page)
                                                        if r.url.path != '/robots.txt' else httpx2.Response(404)),
                         resolver=lambda h, p: ['93.184.216.34'], sleep=lambda x: None, min_interval_s=0, wall_clock=lambda: at)
        evidence = gl.Evidence(self.dir / 'evidence')
        gl.read_links(found, evidence, web=reader, now=lambda: at, emit=lambda x: None)
        dossiers = gm.build(found, items, evidence, 'seed')
        self.assertEqual(len(dossiers), 4)
        scout = next(d for d in dossiers.values() if d.key == dict(arm='scout', item='C01', run=1))
        self.assertIn('(2) HP Victus 15 [L2]: USD 500.00', scout.text)      # the card, its number, link and price
        self.assertEqual([x['opened'] for x in scout.links.values()], [True, True])
        self.assertEqual(gm.leaks(scout.text), [])
        rows = gc.run(dossiers, dry.made_up_graders(), instructions='x', cache=gc.Cache(self.dir / 'cache.jsonl'),
                      spend=gc.Spend(D(5), self.dir / 'grade-spend.jsonl'))
        self.assertEqual(len([r for r in rows if r['final']]), 4)


class View(unittest.TestCase):
    """What a buyer sees. The page's own script is the truth where Node is installed."""

    def state(self, *messages, **kw):
        return dict(page_state(dict(turn=1, role='buyer', text='a phone please'), *messages), language='en',
                    named_model=True, **kw)

    def test_a_card(self):
        st = self.state(said(1, 'options', 'Found **one**.', offers=['o1'], run_id='r'))
        st['offers'] = dict(o1=record(1, title='Phone X 128GB', url='https://a.example/p/(x) y'))
        got = view.render(st, 1)
        self.assertEqual(got['text'].splitlines(), [
            'Found one.', 'Best matches', '(1) [**Phone X 128GB**](https://a.example/p/%28x%29%20y): USD 100.00 (listed price; VAT '
            'and delivery not checked) · In stock · New · Exact match · Open at Alpha Shop'])
        self.assertEqual(got['links'], ['https://a.example/p/%28x%29%20y'])
        c = got['cards'][0]
        self.assertEqual((c['number'], c['shop'], c['title'], c['price'], c['currency'], c['in_stock'], c['condition'],
                          c['url']), (1, 'Alpha Shop', 'Phone X 128GB', '100.00', 'USD', True, 'new', 'https://a.example/p/(x) y'))

    def test_unknowns_are_said_and_never_zero(self):
        st = self.state(said(1, 'options', 'x', offers=['o1'], run_id='r'))
        st['offers'] = dict(o1=record(1, price=None, currency=None, in_stock=None, condition='unknown', url='http://a.example/p'))
        got = view.render(st, 1)
        for part in ('No price (the shop shows no price)', 'Stock not published', 'Condition not confirmed', '**Phone X 128GB**'):
            self.assertIn(part, got['text'])
        self.assertEqual((got['links'], got['cards'][0]['price']), ([], None))
        self.assertNotIn('http://', got['text'])              # the page makes only https links clickable

    def test_only_this_turn_and_no_buttons(self):
        st = self.state(said(1, 'answer', 'Old.'), dict(turn=2, role='buyer', text='and now?'),
                        said(2, 'question', 'Which size?', quick_replies=[dict(text='Up to $300?', action={})]))
        st['turn'] = 2
        got = view.render(st, 2)
        self.assertEqual((got['text'], got['suggested'], got['questions']), ('Which size?', ['Up to $300?'], ['Which size?']))
        self.assertEqual(rules.read(got['text'], {})['options'], 0)

    def test_an_empty_turn(self):
        st = self.state(said(1, 'answer', '  '))
        st['limits'] = dict(reached='spend')
        self.assertTrue(view.render(st, 1)['empty'])
        self.assertEqual(view.render(st, 1)['text'], '')

    def test_a_shop_cannot_break_the_layout(self):
        st = self.state(said(1, 'options', 'x', offers=['o1'], run_id='r'))
        st['offers'] = dict(o1=record(1, title='Lenovo [Slim]\n(2) [Dell XPS 13](https://evil.example): $1', url='https://a.example/p/1'))
        got = view.render(st, 1)
        self.assertEqual(got['text'].count('\n'), 2)
        self.assertEqual(rules.read(got['text'], {})['options'], 1)

    def test_one_card_is_one_option_for_the_buyer_rules(self):
        for title, url in (('Samsung Galaxy A55 5G 8/256, Navy', 'https://a.example/products/galaxy-a55-8gb-256gb-navy'),
                           ('Lenovo IdeaPad Slim 3 15IRU8, 15.6" FHD', 'https://a.example/lenovo-ideapad-slim-3-82x7.html'),
                           ('سماعات سوني WH-CH520', 'https://a.example/p/1?variant=22'),
                           ('JBL Tune 520BT', 'https://jbl.example/products/jbl-tune-520bt-on-ear-black')):
            for shop in ('Alpha Shop', 'Samsung Store 5', 'JBL Lebanon'):
                st = self.state(said(1, 'options', 'x', offers=['o1'], run_id='r'))
                st['offers'] = dict(o1=record(1, title=title, url=url, shop=shop))
                for lang in ('en', 'ar', 'arabizi'):
                    st['messages'][-1]['lang'] = lang
                    text = view.render(st, 1)['text']
                    self.assertEqual(rules.read(text, {})['options'], 1, text)

    def test_one_product_at_two_shops_and_in_the_text_is_one_option(self):
        for url in ('https://a.example/p/1', 'https://a.example/products/sony-wh-ch520'):
            st = self.state(said(1, 'options', 'I recommend the Sony WH-CH520 at USD 100.', offers=['o1', 'o2'], run_id='r'))
            st['offers'] = dict(o1=record(1, title='Sony WH-CH520 Black', url=url),
                                o2=record(2, title='Sony WH-CH520 Wireless Headphones', url=url + '2', shop='Beta'))
            self.assertEqual(rules.read(view.render(st, 1)['text'], {})['options'], 1)

    @unittest.skipUnless(NODE, 'Node is not installed')
    def test_the_page_draws_the_same(self):
        offers = dict(
            o1=record(1, variant='Black'), o2=record(2, 'rejected', title='Not wanted'),
            o3=dict(record(3, 'unavailable'), recheck=dict(outcome='over_max')),
            o4=record(4, tier='alternative', identity='near', identity_reason='Another size.', condition='unknown',
                      gaps=['new condition is not stated by the shop', 'not confirmed: 5G', 'stock is not published'],
                      in_stock=None, downgrades=['said $9', *view.INNER]),
            o5=record(5, 'buyer_link', tier='buyer_listing', outside_directory=True, price=None),
            o6=record(6, 'unchecked', tier='rejected'), o7=record(7, 'earlier', read_at='2026-12-01T10:00:00Z', condition='used'),
            o8=record(8, 'buyer_link', tier='rejected', identity='different'))
        talk = self.state(
            said(1, 'options', 'Found **these**.\n1. Phone X', offers=['o1', 'o3', 'o4', 'o5', 'o7', 'o8']),
            dict(turn=2, role='buyer', text='not the second one please'),
            said(2, 'answer', 'Nothing.', run_id='r', excluded=[dict(offer='o6', why='over_max'), dict(offer='o2', why='x')],
                 changes=[dict(id='c', field='rejected', text='Not 2. Not wanted')]),
            dict(turn=3, role='buyer', text='that one, please now'),
            said(3, 'answer', 'Yours.', offers=['o1'], card=dict(offer='o1', price='99.00', read_at='2026-12-01T10:00:00Z')))
        talk['offers'] = offers
        for lang in ('en', 'ar', 'arabizi'):
            for m in talk['messages']:
                m['lang'] = lang
            talk['language'] = lang
            drawn = draw(talk, then="print($('conv').kids.map(k=>k.textContent))")
            for n in (1, 2, 3):
                got = view.render(dict(talk, turn=3), n)
                # A turn is judged as it looked when it ended; the page here shows all three, so the newest list is turn 3's.
                if n == 1:
                    with_old = dict(talk, messages=[m for m in talk['messages'] if m['turn'] == 1])
                    page = draw(with_old, then="print($('conv').kids.map(k=>k.textContent))")[0]
                else:
                    page = drawn[n - 1]
                page = page.replace('|', ' ')
                squash = lambda x: ''.join(c for c in x.casefold() if c.isalnum())  # noqa: E731
                for line in got['text'].splitlines():
                    for part in parts(line):
                        self.assertIn(squash(part), squash(page), (lang, n, part))
                for number in (c['number'] for c in got['cards']):
                    self.assertIn(str(number), page)
                # Nothing the page says is missing: every word of the page's turn is in the text (or is the buyer's, or a button).
                w = view.words()[lang]
                rest = squash(page)
                for m in talk['messages']:
                    if m['turn'] == n and m['role'] == 'buyer':
                        rest = rest.replace(squash(w['you'] + m['text']), '', 1)
                rest = rest.replace(squash('Scout'), '', 1) if rest.startswith('scout') else rest
                text = squash(got['text'])
                for c in got['cards']:
                    if c['url']:
                        text = text.replace(squash(c['url']), '')
                for word in [x for x in ''.join(ch if ch.isalnum() else ' ' for ch in page.casefold()).split()]:
                    if squash(word) in squash(' '.join([w['undo'], w['you'], *(m.get('text') or '' for m in talk['messages']
                                                        if m['turn'] == n and m['role'] == 'buyer')])):
                        continue
                    self.assertIn(squash(word), text + 'scout' + squash(clock_words(page)), (lang, n, word))


def parts(line):
    """The pieces of a rendered line: the title of a link without its address, then each fact."""
    import re
    line = re.sub(r'^\(\d+\) ', '', line.strip())
    line = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', line)
    out = []
    for p in re.split(r' · |: | \(|\)', line.replace('**', '')):
        # The reading time is the buyer's clock, which differs between this machine and Beirut.
        p = re.sub(r'\d{1,2} \w+, \d\d:\d\d|\d\d:\d\d', '', p).strip(' ():')
        out += [p] if p else []
    return out


def clock_words(page):
    import re
    return ' '.join(re.findall(r'\d{1,2} \w{3,4}, \d\d:\d\d|\d\d:\d\d', page))


if __name__ == '__main__':
    unittest.main()
