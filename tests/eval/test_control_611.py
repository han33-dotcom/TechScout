"""The #611 control harness: offline, with a fake provider and made-up items."""
import ast
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from decimal import Decimal as D
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.spending.ledger import BudgetDenied, Charge, Ledger
from app.spending.tables import Storage
from eval import control_611 as c
from tests.helpers.ledger import empty_ledger

CARD = dict(id='C01', language='en', facts={'budget': 'About $9.', 'color': 'Blue.', 'size': 'Small.', 'use': 'Work.'},
            pass_rule='HIDDEN', goal='HIDDEN',
            turns=[[dict(when='always', say='A lamp in Lebanon.')],
                   [dict(when='options>=2', say='The second one.'), dict(when='options>=1', say='That one.'),
                    dict(when='always', say='Show me some.')],
                   [dict(when='always', say='Line 3.')],
                   [dict(when='options>=2', say='Two.'), dict(when='always', say='Line 4.')],
                   [dict(when='always', say='Line 5.')]])
DOC = dict(format=1, issue=610, cards=[CARD], singles=[
    dict(id='S01', language='en', text='A kettle in Lebanon.', pass_rule='HIDDEN', must=['HIDDEN']),
    dict(id='S02', language='ar', text='غلاية في لبنان', pass_rule='HIDDEN', must=['HIDDEN'])])


def usage(cost='0.05', searches=2, **kw):
    out = dict(prompt_tokens=10_000, completion_tokens=500, total_tokens=10_500, is_byok=False, cost=D(cost),
               prompt_tokens_details=dict(cached_tokens=0, cache_write_tokens=0),
               completion_tokens_details=dict(reasoning_tokens=100))
    if searches is not None:
        out['server_tool_use_details'] = dict(web_search_requests=searches)
    return {**out, **kw}


def reply(text='Buy it: https://shop.example/a.', *, sources=1, finish='stop', model=c.MODEL, **kw):
    notes = [dict(type='url_citation', url_citation=dict(url='https://shop.example/a', title='A', start_index=0,
                                                         end_index=3))] * sources
    message = dict(role='assistant', content=text, annotations=notes)
    return dict(dict(id='gen-1', model=model, provider='OpenAI', usage=usage(),
                     choices=[dict(finish_reason=finish, message=message)]), **kw)


class Status(Exception):
    def __init__(self, code):
        self.response = type('R', (), dict(status_code=code))()


class Hold:
    def __init__(self, log, job):
        self.log, self.job = log, job

    def record(self, data):
        json.dumps(data)
        self.log.append(('record', self.job))

    def dispatch(self):
        self.log.append(('dispatch', self.job))

    def release(self):
        self.log.append(('release', self.job))

    def uncertain(self):
        self.log.append(('uncertain', self.job))

    def complete(self, cost, elapsed):
        self.log.append(('complete', cost))
        if cost > c.HOLD_USD:
            raise BudgetDenied('over')


class Case(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(TemporaryDirectory())) / 'out'
        self.store = c.Store(self.out)
        self.items = c.items_of(DOC)
        self.log, self.sent, self.replies = [], [], []

    def send(self, body):
        self.sent.append(json.loads(json.dumps(body)))
        r = self.replies.pop(0) if self.replies else reply()
        if isinstance(r, BaseException):
            raise r
        return r

    def rec(self, item):
        return self.store.get(self.items[item])

    def run_item(self, item, stop='50', hold=None):
        runner = c.Runner(self.store, send=self.send, hold=hold or (lambda job: Hold(self.log, job)),
                          stop_usd=D(stop))
        return runner.item(self.items[item])

    def judge(self, item, **kw):
        rec = self.rec(item)
        c.judge(self.items[item], rec, **kw)
        self.store.put(rec)


class Isolation(Case):
    def test_request_holds_only_the_fixed_line_and_the_buyers_words(self):
        self.run_item('S01')
        body = self.sent[0]
        self.assertEqual(body['messages'], [dict(role='system', content=c.LINE),
                                            dict(role='user', content='A kettle in Lebanon.')])
        self.assertEqual(body['tools'], [dict(type='openrouter:web_search', parameters=dict(engine='native'))])
        self.assertEqual((body['model'], body['reasoning']), ('openai/gpt-6.2-sol', dict(effort='medium')))
        self.assertEqual((body['provider']['only'], body['provider']['allow_fallbacks']), (['openai'], False))
        self.assertNotIn('response_format', body)
        self.assertNotIn('HIDDEN', json.dumps(body))
        self.assertNotIn('HIDDEN', self.store.path('S01').read_text('utf-8'))

    def test_no_scout_import(self):
        tree = ast.parse(Path(c.__file__).read_text('utf-8'))
        used = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {
            a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        self.assertEqual({m for m in used if m.split('.')[0] in ('app', 'eval')},
                         {'app.spending.ledger', 'app.spending.provider_http', 'app.spending.openrouter'})

    def test_output_never_goes_into_tracked_folders(self):
        for bad in (c.ROOT / 'acceptance' / 'x', c.ROOT):
            with self.assertRaises(c.Stop):
                c.Store(bad)
        c.Store(c.ROOT / 'var' / 'x')


class Singles(Case):
    def test_answer_waits_for_a_reader_then_ends_or_gets_the_one_follow_up(self):
        self.assertEqual(self.run_item('S01'), 'waiting')
        self.assertEqual(self.run_item('S01'), 'waiting')
        self.assertEqual(len(self.sent), 1)
        self.judge('S01', ask_again=False)
        self.assertTrue(self.rec('S01')['done'])
        self.assertEqual(self.run_item('S01'), 'done')
        self.assertEqual(len(self.sent), 1)

        self.run_item('S02')
        self.judge('S02', ask_again=True)
        self.assertEqual(self.run_item('S02'), 'done')
        self.assertEqual([m['role'] for m in self.sent[-1]['messages']], ['system', 'user', 'assistant', 'user'])
        self.assertEqual(self.sent[-1]['messages'][-1]['content'], 'ما عندي تفضيل. فرجيني شو بتنصحني.')
        with self.assertRaises(c.Stop):
            self.judge('S02', ask_again=True)

    def test_sources_times_and_cost_are_saved(self):
        self.run_item('S01')
        t = self.rec('S01')['turns'][0]
        a = t['attempts'][0]
        self.assertEqual(t['reply']['sources'][0]['url'], 'https://shop.example/a')
        self.assertEqual(t['reply']['links'], ['https://shop.example/a'])
        for k in ('sent', 'received'):
            self.assertEqual(datetime.fromisoformat(a[k].replace('Z', '+00:00')).tzinfo, timezone.utc)
        self.assertEqual((a['booked_usd'], a['billing'], a['usage']['searches']), ('0.05', 'settled', 2))
        self.assertEqual([x[0] for x in self.log], ['record', 'dispatch', 'record', 'complete'])
        self.assertEqual(a['notes'], [])

    def test_a_failure_is_resent_once(self):
        for bad in (TimeoutError(), Status(503), reply(text=' '), dict(error=dict(code=502)), 'x',
                    reply(finish='error')):
            with self.subTest(bad=bad):
                self.setUp()
                self.replies = [bad, reply()]
                self.run_item('S01')
                self.assertEqual(self.rec('S01')['turns'][0]['status'], 'ok')
                self.assertEqual(len(self.sent), 2)

    def test_second_failure_is_no_answer(self):
        self.replies = [TimeoutError(), Status(429)]
        self.assertEqual(self.run_item('S01'), 'done')
        t = self.rec('S01')['turns'][0]
        self.assertEqual((t['status'], [a['status'] for a in t['attempts']]), ('no_answer', ['timeout', 'http_429']))
        self.assertEqual(self.store.spent(), D(2))   # unknown cost keeps both whole holds
        self.assertEqual(self.run_item('S01'), 'done')
        self.assertEqual(len(self.sent), 2)

    def test_setup_fault_stops_without_using_a_try(self):
        self.replies = [Status(404)]
        with self.assertRaises(c.Stop):
            self.run_item('S01')
        self.assertIn('http_404', self.rec('S01')['stopped'])
        self.run_item('S01')
        self.assertEqual(self.rec('S01')['turns'][0]['status'], 'ok')
        self.replies = [reply(model='openai/other')]
        with self.assertRaises(c.Stop):
            self.run_item('S02')
        self.assertIsNone(self.rec('S02')['turns'][0]['reply'])
        self.assertEqual(self.rec('S02')['turns'][0]['attempts'][0]['billing'], 'settled')

    def test_refusal_is_an_answer_and_no_search_is_noted(self):
        r = reply(text=None, sources=0, usage=usage('0.05', 0))
        r['choices'][0]['message']['refusal'] = 'No.'
        self.replies = [r]
        self.run_item('S01')
        t = self.rec('S01')['turns'][0]
        self.assertEqual((t['reply']['text'], t['attempts'][0]['notes']), ('No.', ['no_search_seen']))


class Cards(Case):
    def test_five_turns_by_rule(self):
        for options, asked in ((2, ['budget', 'none']), (0, []), (0, []), (0, ['color'])):
            self.assertEqual(self.run_item('C01'), 'waiting')
            self.judge('C01', options=options, asked=asked)
        self.assertEqual(self.run_item('C01'), 'done')
        said = [m['content'] for m in self.sent[-1]['messages'] if m['role'] == 'user']
        # Turn 4 still uses the two options of reply 1, the latest reply that recommended any.
        self.assertEqual(said, ['A lamp in Lebanon.', 'About $9. No preference. The second one.', 'Line 3.', 'Two.',
                                'Blue. Line 5.'])
        self.assertEqual(len(self.rec('C01')['turns']), 5)

    def test_shared_reader_runs_items_to_their_end(self):
        def reader(item, rec):
            if item['kind'] == 'single':
                c.judge(item, rec, ask_again='S02' == item['id'])
            else:
                c.judge(item, rec, options=2, asked=['none'])

        def run(item, reader):
            return c.Runner(self.store, send=self.send, hold=lambda job: Hold(self.log, job), stop_usd=D(50),
                            reader=reader).item(self.items[item])
        self.assertEqual([run(i, reader) for i in ('S01', 'S02', 'C01')], ['done'] * 3)
        self.assertEqual([len(self.rec(i)['turns']) for i in ('S01', 'S02', 'C01')], [1, 2, 5])
        self.store.path('S01').unlink()
        with self.assertRaises(c.Stop):
            run('S01', lambda item, rec: None)
        self.assertEqual(self.rec('S01')['turns'][0]['status'], 'ok')

    def test_unanswered_turn_still_gets_the_next_line(self):
        self.replies = [TimeoutError(), TimeoutError()]
        self.run_item('C01')
        self.assertEqual([m['content'] for m in self.sent[-1]['messages'][1:]], ['A lamp in Lebanon.', 'Show me some.'])
        self.assertEqual([t['status'] for t in self.rec('C01')['turns']], ['no_answer', 'ok'])

    def test_line_rules(self):
        self.assertEqual(c.card_line(CARD, 2, 1, ['size', 'color', 'use', 'budget'], ['color']),
                         'Small. Work. About $9. That one.')
        self.assertEqual(c.card_line(CARD, 3, 0, ['size', 'color', 'use', 'budget']), 'Small. Blue. Work. Line 3.')
        self.assertEqual(c.card_line(dict(CARD, language='arabizi'), 3, 0, ['none', 'none']),
                         'ma 3ende tafdil. Line 3.')
        for bad in ((2, 0, ['price']), (1, 0, ['color']), (6, 0), (2, -1)):
            with self.assertRaises(ValueError):
                c.card_line(CARD, *bad)

    def test_judgment_must_fit_the_item(self):
        self.run_item('C01')
        for kw in (dict(ask_again=True), dict(), dict(options=1, asked=['price'])):
            with self.assertRaises((c.Stop, ValueError)):
                self.judge('C01', **kw)


class Money(Case):
    def test_stop_limit_counts_holds_before_sending(self):
        with self.assertRaises(c.Stop):
            self.run_item('S01', stop='0.99')
        self.assertEqual((self.sent, self.log), ([], []))
        self.replies = [TimeoutError()]
        with self.assertRaises(c.Stop):       # the resend would pass the limit
            self.run_item('S01', stop='1.5')
        self.assertEqual(len(self.sent), 1)
        self.assertIsNone(self.rec('S01')['turns'][0]['status'])
        self.assertIn('stop limit', self.rec('S01')['stopped'])
        self.run_item('S01')                  # resumes with the one try left
        self.assertEqual(self.rec('S01')['turns'][0]['status'], 'ok')
        for bad in ('0', '-1', 'NaN'):
            with self.assertRaises(c.Stop):
                self.run_item('S02', stop=bad)

    def test_ledger_refusal_sends_nothing(self):
        def deny(job):
            raise BudgetDenied('no')

        class Late(Hold):
            def dispatch(self):
                raise BudgetDenied('stopped')
        with self.assertRaises(c.Stop):
            self.run_item('S01', hold=deny)
        self.assertEqual(self.rec('S01')['turns'][0]['attempts'], [])
        with self.assertRaises(c.Stop):
            self.run_item('S02', hold=lambda job: Late(self.log, job))
        self.assertEqual((self.sent, self.store.spent()), ([], D(0)))

    def test_crash_mid_call_keeps_the_hold_and_the_try(self):
        self.replies = [KeyboardInterrupt()]
        with self.assertRaises(KeyboardInterrupt):
            self.run_item('S01')
        self.assertEqual((self.rec('S01')['turns'][0]['attempts'][0]['status'], self.store.spent()), ('sending', D(1)))
        self.replies = [TimeoutError()]
        self.assertEqual(self.run_item('S01'), 'done')
        self.assertEqual(self.rec('S01')['turns'][0]['status'], 'no_answer')

    def test_overrun_is_booked_in_full_and_stops(self):
        self.replies = [reply(usage=usage('1.20'))]
        with self.assertRaises(c.Stop):
            self.run_item('S01')
        self.assertEqual(self.store.spent(), D('1.20'))
        self.assertEqual(self.rec('S01')['turns'][0]['status'], 'ok')

    def test_ledger_outage_after_the_reply_keeps_both(self):
        class Down(Hold):
            def complete(self, cost, elapsed):
                raise OSError('db')
        with self.assertRaises(c.Stop):
            self.run_item('S01', hold=lambda job: Down(self.log, job))
        self.assertEqual((self.rec('S01')['turns'][0]['status'], self.store.spent()), ('ok', D(1)))

    def test_booked_cost(self):
        floor = D('0.025')   # 10,000 in at 2 and 500 out at 10 per million
        cases = [(usage('0.05', 2), D('0.05'), []),
                 (usage('0.025', 2), floor + D('0.02'), ['cost_below_tokens_plus_search_fee']),
                 (usage('0', 0), floor, ['cost_below_tokens_plus_search_fee']),
                 (usage('0.05', None), D('0.05'), ['search_count_missing']),
                 (usage('0.026', None), None, ['search_count_missing', 'search_fee_unconfirmed']),
                 (usage('0.05', 2, is_byok=True), None, ['cost_unknown']),
                 (dict(usage(), cost=None), None, ['cost_unknown']),
                 (usage('0.05', 2, total_tokens=1), None, ['cost_unknown'])]
        for u, cost, notes in cases:
            with self.subTest(u=u):
                got = c.booked_cost(dict(usage=u), True)
                self.assertEqual((got[0], got[2]), (cost, notes))
        self.assertIsNone(c.booked_cost({}, False)[0])
        # Unreported cache counts are assumed cached: the floor is never above a true bill.
        self.assertEqual(c.booked_cost(dict(usage=usage('0.006', 0, prompt_tokens_details=None)), False)[0],
                         D('0.006'))

    def test_real_ledger_books_the_reported_cost_or_the_hold(self):
        tmp = Path(self.enterContext(TemporaryDirectory()))
        url = f'sqlite:///{tmp / "ledger.db"}'
        empty_ledger(url)
        storage = Storage(url)
        self.enterContext(Disposing(storage))
        ledger = Ledger(storage, 'test', fixture=True)
        ledger.provision()

        def hold(job_id):
            job = ledger.open_job(job_id, 'buyer')
            job.enter_final_phase()
            return job.reserve('model', Charge(c.HOLD_USD), c.HOLD_SECONDS)
        self.replies = [TimeoutError(), reply()]
        self.run_item('S01', hold=hold)
        state = ledger.snapshot()
        self.assertEqual(D(state['scopes']['project'][3]), D('1.05'))
        self.assertEqual(sorted(a['status'] for a in state['attempts'].values()), ['completed', 'uncertain'])
        self.assertEqual(self.store.spent(), D('1.05'))
        self.assertFalse(state['blocked'])


class Disposing:
    """Closes the ledger file before its temporary folder is removed (Windows)."""

    def __init__(self, storage):
        self.storage = storage

    def __enter__(self):
        return self.storage

    def __exit__(self, *_):
        self.storage.engine.dispose()


class Commands(Case):
    def setUp(self):
        super().setUp()
        self.file = self.out.parent / 'items.json'
        self.file.write_text(json.dumps(DOC), 'utf-8')
        self.sha = hashlib.sha256(self.file.read_bytes()).hexdigest()

    def call(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = c.main([str(a) for a in argv], client=self.send, hold=lambda job: Hold(self.log, job))
        return code, out.getvalue() + err.getvalue()

    def test_run_needs_live_and_the_right_file(self):
        base = ['run', '--requests', self.file, '--out', self.out, '--stop-usd', 5]
        self.assertEqual(self.call(*base, '--sha256', self.sha)[0], 1)
        self.assertEqual(self.call(*base, '--sha256', '0' * 64, '--live')[0], 1)
        self.assertEqual(self.sent, [])
        code, text = self.call(*base, '--sha256', self.sha, '--live', '--ids', 'S01', 'C01')
        self.assertEqual((code, len(self.sent)), (0, 2))
        self.assertNotIn('kettle', text)
        self.judge('S01', ask_again=False)
        self.call(*base, '--sha256', self.sha, '--live', '--ids', 'S01')
        self.assertIn('S01 done', self.call('status', '--out', self.out)[1])
        self.assertFalse((self.out / 'run.lock').exists())
        (self.out / 'run.lock').touch()
        self.assertEqual(self.call(*base, '--sha256', self.sha, '--live')[0], 1)

    def test_plan(self):
        self.assertIn('2 singles, 1 cards: 7 to 9 turns', self.call('plan', '--requests', self.file)[1])

    def test_no_command_lets_a_person_pick_a_reply(self):
        for cmd in ('judge', 'say'):
            with self.assertRaises(SystemExit):
                self.call(cmd, '--requests', self.file, '--out', self.out, '--id', 'S01')

    def test_export_for_the_graders(self):
        r = reply()
        cites = r['choices'][0]['message']['annotations']
        cites.append(dict(type='url_citation', url_citation=dict(url='https://seen.example/', uncited=True, title='',
                                                                 start_index=0, end_index=0)))
        self.replies = [TimeoutError(), r]
        self.run_item('S01')
        self.judge('S01', ask_again=False)
        self.replies = [TimeoutError(), KeyboardInterrupt()]
        with self.assertRaises(KeyboardInterrupt):
            self.run_item('S02')
        self.run_item('S02')
        self.run_item('C01')
        to = self.out.parent / 'transcripts'
        self.assertIn('2 exported, 1 unfinished', self.call('export', '--out', self.out, '--to', to)[1])
        a, b = (json.loads((to / f'{i}.json').read_text('utf-8')) for i in ('S01', 'S02'))
        self.assertEqual((a['format'], a['arm'], a['item'], a['run'], a['language'], a['departures']),
                         (1, 'control', 'S01', 1, 'en', []))
        t = a['turns'][0]
        self.assertEqual((t['buyer'], t['reply'], t['links'], t['status']),
                         ('A kettle in Lebanon.', 'Buy it: https://shop.example/a.', ['https://shop.example/a'], 'ok'))
        self.assertEqual(([s['status'] for s in t['sends']], t['cost_usd']), (['timeout', 'ok'], '1.05'))
        self.assertLessEqual(t['sent_at'], t['replied_at'])
        self.assertEqual((b['turns'][0]['status'], b['turns'][0]['reply'], b['turns'][0]['links']),
                         ('no_answer', '', []))
        self.assertEqual(b['departures'], ['turn 1: a send stopped the run (sending)'])
        self.assertEqual(self.call('export', '--out', self.out, '--to', self.out)[0], 1)

    def test_smoke_is_one_call_and_never_resends(self):
        self.assertEqual(self.call('smoke', '--out', self.out, '--stop-usd', 1)[0], 1)
        self.replies = [TimeoutError()]
        code, text = self.call('smoke', '--out', self.out, '--stop-usd', 1, '--live')
        self.assertEqual((code, len(self.sent)), (1, 1))
        self.assertIn('booked USD: 1 (uncertain)', text)
        self.assertEqual(self.call('smoke', '--out', self.out, '--stop-usd', 9, '--live')[0], 1)
        self.assertEqual(len(self.sent), 1)


if __name__ == '__main__':
    unittest.main()
