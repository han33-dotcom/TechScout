"""The #613 automatic runner: offline, with fake command-line apps and made-up items."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest import mock

from eval import cli_arms_613 as apps
from eval import cli_runs_613 as runs
from eval import comparison_610 as c610
from eval import control_611 as c611
from eval import grade_links as gl

# One program plays both apps. It pops the next scripted behaviour from <home>/script.json and logs what it was given.
FAKE = r'''
import json, os, sys, time
from pathlib import Path
home = Path(os.environ.get('CODEX_HOME') or os.environ['CLAUDE_CONFIG_DIR'])
args = sys.argv[1:]
if '--version' in args:
    print('fake 1.0'); sys.exit(0)
text = sys.stdin.buffer.read().decode('utf-8')
steps = json.loads((home / 'script.json').read_text('utf-8'))
step = steps.pop(0)
(home / 'script.json').write_text(json.dumps(steps), 'utf-8')
with (home / 'log.jsonl').open('a', encoding='utf-8') as fh:
    fh.write(json.dumps(dict(args=args, text=text, env=dict(os.environ), cwd=os.getcwd(), files=os.listdir('.'))) + '\n')
time.sleep(step.get('sleep', 0))
sys.stdout.reconfigure(encoding='utf-8')
for e in step.get('events', []):
    print(json.dumps(e, ensure_ascii=False), flush=True)
if step.get('session'):
    d = home / 'sessions' / '2026'; d.mkdir(parents=True, exist_ok=True)
    with (d / ('rollout-x-' + step['session'] + '.jsonl')).open('a') as fh:
        fh.write(json.dumps(dict(type='turn_context', payload=dict(model=step['model'], effort=step['effort']))) + '\n')
sys.stderr.write(step.get('stderr', ''))
sys.exit(step.get('code', 0))
'''
CARD = dict(id='C01', kind='card', language='en', facts=dict(budget='Up to $9.', color='Blue.'), turns=[
    [dict(when='always', say='A lamp in Lebanon.')],
    [dict(when='options>=2', say='The second one.'), dict(when='options>=1', say='That one.'),
     dict(when='always', say='Show me some.')],
    [dict(when='always', say='Line 3.')], [dict(when='always', say='Line 4.')], [dict(when='always', say='Line 5.')]])
SINGLE = dict(id='S01', kind='single', language='ar', text='غلاية في لبنان')
ITEMS = dict(C01=CARD, S01=SINGLE)
ASTRA, FABLE = apps.ARMS['chatgpt_strongest'], apps.ARMS['claude_strongest']


def codex(text='Buy https://shop.example/a', *, thread='t-1', model=ASTRA.model, effort='high', searches=1, extra=(),
          **kw):
    events = [dict(type='thread.started', thread_id=thread), dict(type='turn.started')]
    events += [dict(type='item.completed', item=dict(id='1', type='web_search', query='lamp', action={}))] * searches
    events += list(extra)
    events.append(dict(type='item.completed', item=dict(id='2', type='agent_message', text=text)))
    events.append(dict(type='turn.completed', usage=dict(input_tokens=1)))
    return dict(dict(events=events, session=thread, model=model, effort=effort), **kw)


def codex_fail(message, **kw):
    return dict(dict(events=[dict(type='thread.started', thread_id='t-1'),
                             dict(type='turn.failed', error=dict(message=message))], code=1), **kw)


def claude(text='Buy https://shop.example/a', *, session='s-1', model=FABLE.model, served=None, searches=1, init=None,
           result=None, before=(), **kw):
    start = dict(dict(type='system', subtype='init', session_id=session, tools=['WebSearch', 'WebFetch'], mcp_servers=[],
                      plugins=[], skills=[], model=model, apiKeySource='none', claude_code_version='9.9'), **(init or {}))
    content = [dict(type='tool_use', name='WebSearch', input=dict(query='x'))] * searches + [dict(type='text', text=text)]
    events = [start, *before, dict(type='assistant', message=dict(model=served or model, content=content)),
              dict(dict(type='result', subtype='success', is_error=False, result=text, session_id=session,
                        modelUsage={model: {}}), **(result or {}))]
    return dict(dict(events=events), **kw)


def read(options=0, asked=(), words='Buy'):
    return json.dumps(dict(products=[dict(name=f'P{i}', quote=words) for i in range(options)],
                           questions=[dict(quote=words, fact=f) for f in asked]))


class FakeReader:
    """The reader's app: answers by what is asked, with quotes that exist."""

    def __init__(self, reads=(), stated=()):
        self.reads, self.given, self.calls, self.lock = list(reads), list(stated), [], threading.Lock()

    def send(self, arm, text, session, cwd, seconds):
        with self.lock:
            self.calls.append((arm, text, session))
            if text.startswith(runs.STATED_PROMPT):
                out = json.dumps(dict(stated=self.given))
            else:
                out = self.reads.pop(0) if self.reads else read()
        return out if isinstance(out, apps.Reply) else apps.Reply('ok', out, received='now', model='m')


class Base(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / 'fake.py').write_text(FAKE, 'utf-8')
        self.homes = {a: self.dir / f'home-{a}' for a in ('codex', 'claude')}
        for h in self.homes.values():
            h.mkdir()
        # The machine running the tests may have instruction files above its temporary folder.
        p = mock.patch.object(apps, 'leaks', lambda f: [])
        p.start()
        self.addCleanup(p.stop)

    def app(self, name, *steps, **kw):
        (self.homes[name] / 'script.json').write_text(json.dumps(steps), 'utf-8')
        cls = apps.Codex if name == 'codex' else apps.Claude
        return cls(self.dir / 'fake.py', self.homes[name], prefix=[sys.executable], **kw)

    def log(self, name):
        return [json.loads(x) for x in (self.homes[name] / 'log.jsonl').read_text('utf-8').splitlines()]

    def send(self, name, *steps, session=None, seconds=30, **kw):
        arm = ASTRA if name == 'codex' else FABLE
        cwd = self.dir / 'empty'
        cwd.mkdir(exist_ok=True)
        return self.app(name, *steps, **kw).send(arm, 'مرحبا / hello', session, cwd, seconds)

    def runner(self, *steps, name='codex', reads=(), stated=(), now=None, sleep=None, clock=None):
        self.store = store = runs.Store(self.dir / 'out')
        folders = runs.Folders(self.dir / 'work')
        waiter = runs.Waiter(store.out / 'pauses.jsonl', **({'now': now, 'sleep': sleep} if now else {}))
        self.reader_app = FakeReader(reads, stated)
        reader = runs.Reader(self.reader_app, folders, store.out / 'stated.json', waiter)
        return runs.Runner(store, ITEMS, {name: self.app(name, *steps)}, reader, folders, waiter, emit=lambda *_: None,
                           **({'clock': clock} if clock else {}))

    def rec(self, key):
        return json.loads(self.store.path(key).read_text('utf-8'))


S, C = ('chatgpt_strongest', 'S01', 1), ('chatgpt_strongest', 'C01', 1)
CC = ('claude_strongest', 'C01', 1)


class Apps(Base):
    def test_codex_reply(self):
        note = dict(type='item.completed', item=dict(type='agent_message', text='Looking'))
        r = self.send('codex', codex('Text', extra=[note]))
        self.assertEqual((r.status, r.text, r.session, r.model, r.effort, r.searches),
                         ('ok', 'Text', 't-1', ASTRA.model, 'high', 1))
        self.assertIn(dict(type='progress_message', text='Looking'), r.events)
        sent = self.log('codex')[0]
        self.assertEqual(sent['text'], 'مرحبا / hello')
        self.assertNotIn('hello', ' '.join(sent['args']))
        for part in ('--ignore-user-config', '--strict-config', 'web_search="live"', 'features.shell_tool=false',
                     'project_doc_max_bytes=0', 'model_reasoning_effort="high"', 'forced_login_method="chatgpt"'):
            self.assertIn(part, sent['args'])
        self.assertEqual(sent['files'], [])

    def test_resume_puts_options_before_the_subcommand(self):
        self.send('codex', codex(), session='t-1')
        self.assertEqual(self.log('codex')[0]['args'][-3:], ['resume', 't-1', '-'])
        self.send('claude', claude(), session='s-1')
        self.assertEqual(self.log('claude')[0]['args'][-2:], ['--resume', 's-1'])

    def test_another_conversation_is_a_setup_fault(self):
        self.assertEqual(self.send('codex', codex(thread='other'), session='t-1').status, 'setup')
        self.assertEqual(self.send('claude', claude(session='other'), session='s-1').status, 'setup')

    def test_environment_has_no_keys_or_project(self):
        secrets = ('OPENAI_API_KEY', 'ANTHROPIC_API_KEY', 'OPENROUTER_API_KEY', 'DATABASE_URL', 'CLAUDECODE',
                   'PYTHONPATH')
        with mock.patch.dict(os.environ, {k: 'TechScout' for k in secrets}):
            self.send('codex', codex())
            self.send('claude', claude())
        for name in ('codex', 'claude'):
            env = self.log(name)[0]['env']
            for k in secrets:
                self.assertNotIn(k, env)
            self.assertTrue(env['USERPROFILE'].startswith(str(self.homes[name].resolve())))

    def test_claude_reply_and_flags(self):
        r = self.send('claude', claude())
        self.assertEqual((r.status, r.session, r.model, r.searches, r.version), ('ok', 's-1', FABLE.model, 1, '9.9'))
        args = self.log('claude')[0]['args']
        self.assertEqual(args[args.index('--tools') + 1], 'WebSearch,WebFetch')
        self.assertEqual(args[args.index('--effort') + 1], 'high')
        self.assertIn('--strict-mcp-config', args)
        for no in ('--system-prompt', '--fallback-model', '--bare'):       # bare mode can't use a plan
            self.assertNotIn(no, args)

    def test_fixed_line_is_the_controls(self):
        self.assertEqual(apps.LINE, c611.LINE)
        self.send('claude', claude(), instructions='line')
        self.assertIn(apps.LINE, self.log('claude')[0]['args'])
        self.send('codex', codex(), instructions='line')
        self.assertIn('developer_instructions=' + json.dumps(apps.LINE), self.log('codex')[0]['args'])

    def test_wrong_model(self):
        self.assertEqual(self.send('codex', codex(model='gpt-6.2-sol')).status, 'wrong_model')
        self.assertEqual(self.send('codex', codex(effort='low', thread='t-2')).status, 'wrong_model')
        self.assertEqual(self.send('claude', claude(served='claude-opus-5')).status, 'wrong_model')
        self.assertEqual(self.send('claude', claude(init=dict(model='claude-opus-5-5'))).status, 'setup')
        fell = dict(type='system', subtype='model_refusal_fallback', fallback_model='claude-opus-4-8')
        self.assertEqual(self.send('claude', claude(before=[fell])).status, 'wrong_model')

    def test_rerouted_codex(self):
        e = dict(type='item.completed', item=dict(type='error', message='Your request was rerouted to another model'))
        self.assertEqual(self.send('codex', codex(extra=[e])).status, 'wrong_model')

    def test_helper_model_is_not_the_answering_model(self):
        helper = dict(type='assistant', parent_tool_use_id='x', message=dict(model='claude-haiku-5-5', content=[]))
        self.assertEqual(self.send('claude', claude(before=[helper])).status, 'ok')

    def test_isolation_faults(self):
        for init in (dict(tools=['Bash', 'WebSearch', 'WebFetch']), dict(tools=['WebFetch']),
                     dict(mcp_servers=[dict(name='x')]), dict(skills=['x']), dict(plugins=[dict(name='x')]),
                     dict(apiKeySource='ANTHROPIC_API_KEY'), dict(effort='low')):
            self.assertEqual(self.send('claude', claude(init=init)).status, 'setup', init)
        for what in ('command_execution', 'file_change', 'mcp_tool_call'):
            e = dict(type='item.completed', item=dict(type=what))
            self.assertEqual(self.send('codex', codex(extra=[e])).status, 'setup', what)

    def test_no_init_event_is_a_setup_fault(self):
        step = claude()
        step['events'] = step['events'][1:]
        self.assertEqual(self.send('claude', step).status, 'setup')

    def test_timeout(self):
        for name, step in (('codex', codex(sleep=20)), ('claude', claude(sleep=20))):
            r = self.send(name, step, seconds=2)
            self.assertEqual((r.status, r.text), ('timeout', ''))

    def test_empty_and_errors(self):
        def status(name, step):
            return self.send(name, step).status
        self.assertEqual(status('codex', codex('  ')), 'empty')
        self.assertEqual(status('codex', codex_fail('stream disconnected')), 'error')
        self.assertEqual(status('codex', dict(events=[], code=1, stderr='Not logged in')), 'setup')
        self.assertEqual(status('codex', codex_fail("The model 'x' is not supported")), 'setup')
        failed = dict(subtype='error_during_execution', errors=['boom'])
        self.assertEqual(status('claude', claude(result=failed)), 'error')
        self.assertEqual(status('claude', dict(events=[], code=1, stderr='died')), 'error')
        self.assertEqual(status('claude', claude(code=1)), 'error')

    def test_a_reconnect_that_recovers_is_an_answer(self):
        r = self.send('codex', codex(extra=[dict(type='error', message='Reconnecting 1/5')]))
        self.assertEqual(r.status, 'ok')
        self.assertTrue(r.notes)

    def test_a_refusal_in_words_is_an_answer(self):
        refusal = dict(stop_reason='refusal')
        self.assertEqual(self.send('claude', claude("I can't help with that.", result=refusal)).status, 'ok')
        self.assertEqual(self.send('claude', claude('', result=refusal)).status, 'empty')

    def test_limits(self):
        r = self.send('codex', codex_fail('You’ve hit your usage limit. Visit https://chatgpt.com/settings/usage to '
                                          'purchase more credits or try again at Dec 3rd, 2026 9:00 PM.'))
        self.assertEqual(r.status, 'limit')
        self.assertTrue(r.resets_at)
        hit = dict(is_error=True, result="You've hit your session limit · resets 3:45pm")
        r = self.send('claude', claude(result=hit))
        self.assertEqual((r.status, r.text), ('limit', ''))
        self.assertTrue(r.resets_at)
        e = dict(type='rate_limit_event', rate_limit_info=dict(status='rejected', resetsAt=1796300000))
        r = self.send('claude', claude(before=[e], result=dict(is_error=True, result="You've hit your Fable limit")))
        self.assertEqual(r.resets_at, datetime.fromtimestamp(1796300000, timezone.utc).isoformat())

    def test_the_word_limit_in_an_answer_is_not_a_plan_limit(self):
        self.assertEqual(self.send('codex', codex("That's over your usage limit of $30.")).status, 'ok')
        self.assertEqual(self.send('claude', claude('You hit your limit of $30, 401 units.')).status, 'ok')

    def test_reset_times(self):
        now = datetime(2026, 12, 3, 16, 0, tzinfo=timezone(timedelta(hours=2)))
        for text, want in (('or try again at 3:04 PM.', '2026-12-04T13:04:00+00:00'),
                           ('resets 5pm', '2026-12-03T15:00:00+00:00'),
                           ('resets Mon 12:00am', '2026-12-06T22:00:00+00:00'),
                           ('try again at Dec 5th, 2026 9:00 AM.', '2026-12-05T07:00:00+00:00'),
                           ('Try again later.', None)):
            self.assertEqual(apps.reset_time(text, now), want)

    def test_wrappers_are_refused(self):
        for n in ('codex.cmd', 'claude.bat', 'x.ps1', 'missing.exe'):
            if n != 'missing.exe':
                (self.dir / n).write_text('')
            with self.assertRaises(ValueError):
                apps.executable(self.dir / n)

    def test_scout_hook_refuses(self):
        with self.assertRaises(NotImplementedError):
            apps.ScoutHook().send(None, '', None, None, 1)


class Isolation(unittest.TestCase):
    def test_instruction_files_above_the_folder(self):
        with TemporaryDirectory() as t:
            (Path(t) / 'CLAUDE.md').write_text('x')
            sub = Path(t) / 'a' / 'b'
            sub.mkdir(parents=True)
            self.assertTrue(apps.leaks(sub))
            with self.assertRaises(c611.Stop):
                runs.Folders(sub)

    def test_project_and_daily_homes_are_refused(self):
        with self.assertRaises(c611.Stop):
            runs.Folders(runs.ROOT / 'var' / 'x')
        with TemporaryDirectory() as t:
            for n in ('.codex', '.claude'):
                (Path(t) / n).mkdir()
                with self.assertRaises(c611.Stop):
                    runs.check_home(Path(t) / n)
            (Path(t) / 'h').mkdir()
            runs.check_home(Path(t) / 'h')
            (Path(t) / 'h' / 'AGENTS.md').write_text('x')
            with self.assertRaises(c611.Stop):
                runs.check_home(Path(t) / 'h')


class Plan(unittest.TestCase):
    def test_counts(self):
        keys = [k for g in runs.jobs(list(apps.ARMS)) for k in g]
        self.assertEqual(len(keys), 142)
        self.assertEqual(set(keys), {k for k in c610.plan() if k[0] in apps.ARMS})
        self.assertEqual(runs.messages(keys), (326, 422))

    def test_order_and_pairs(self):
        groups = runs.jobs(list(apps.ARMS))
        self.assertEqual(groups[0], [('chatgpt_strongest', 'S01', 1), ('claude_strongest', 'S01', 1)])
        kinds = ['default' if g[0][0].endswith('default') else 'repeat' if g[0][2] > 1 else 'first' for g in groups]
        self.assertEqual(kinds, sorted(kinds, key=['first', 'repeat', 'default'].index))

    def test_no_go(self):
        self.assertTrue(all(k[1][0] == 'S' for g in runs.jobs(list(apps.ARMS), conversation=False) for k in g))


class Running(Base):
    def test_single(self):
        r = self.runner(codex('Buy it'), reads=[read(1), read(1)])
        self.assertEqual(r.run([[S]]), 1)
        rec = self.rec(S)
        self.assertEqual((rec['done'], len(rec['turns']), rec['turns'][0]['reads']['agreement']), (True, 1, 'agree'))
        self.assertEqual(gl.validate(runs.transcript(rec)), [])

    def test_single_question_gets_the_fixed_line_once(self):
        r = self.runner(codex('Buy? which'), codex('Buy?'), reads=[read(0, ['none'])] * 2)
        r.run([[S]])
        rec = self.rec(S)
        self.assertEqual([t['say'] for t in rec['turns']], [SINGLE['text'], c611.SHOW_ONE['ar']])
        self.assertEqual(self.log('codex')[1]['args'][-3:], ['resume', 't-1', '-'])
        self.assertEqual(len(self.reader_app.calls), 2)      # the second reply is graded as it stands

    def test_card_lines_and_one_conversation(self):
        r = self.runner(*[codex('Buy')] * 5, reads=[read(2, ['budget'])] * 2 + [read()] * 6)
        r.run([[C]])
        rec = self.rec(C)
        self.assertEqual([t['say'] for t in rec['turns']],
                         ['A lamp in Lebanon.', 'Up to $9. The second one.', 'Line 3.', 'Line 4.', 'Line 5.'])
        log = self.log('codex')
        self.assertNotIn('resume', log[0]['args'])
        self.assertTrue(all(x['args'][-2] == 't-1' for x in log[1:]))
        self.assertEqual(len({x['cwd'] for x in log}), 1)
        self.assertEqual(rec['departures'], [])
        self.assertEqual(gl.validate(runs.transcript(rec)), [])

    def test_a_fact_the_line_states_is_left_out(self):
        reads = [read(1, ['budget', 'none', 'color'])] * 2 + [read()] * 6
        r = self.runner(*[codex('Buy')] * 5, reads=reads, stated=['color'])
        r.run([[C]])
        self.assertEqual(self.rec(C)['turns'][1]['say'], 'Up to $9. No preference. That one.')

    def test_error_is_resent_once_then_answered(self):
        r = self.runner(codex_fail('stream disconnected'), codex('Buy'), reads=[read(1)] * 2)
        r.run([[S]])
        t = runs.transcript(self.rec(S))
        self.assertEqual(t['turns'][0]['status'], 'ok')
        self.assertEqual([s['status'] for s in t['turns'][0]['sends']], ['error', 'ok'])
        self.assertNotIn('resume', self.log('codex')[1]['args'])     # nothing was answered yet: a new conversation

    def test_second_failure_is_no_answer(self):
        r = self.runner(codex_fail('x'), codex(''), codex('late'))
        r.run([[S]])
        t = runs.transcript(self.rec(S))
        self.assertEqual((t['turns'][0]['status'], t['turns'][0]['reply']), ('no_answer', ''))
        self.assertEqual(gl.validate(t), [])
        self.assertEqual(len(self.log('codex')), 2)

    def test_timeout_is_not_resent(self):
        r = self.runner(codex(sleep=20), codex('late'))
        with mock.patch.object(apps, 'TURN_SECONDS', 2):
            r.run([[S]])
        self.assertEqual(self.rec(S)['turns'][0]['status'], 'no_answer')
        self.assertEqual(len(self.log('codex')), 1)

    def test_a_resend_gets_only_the_time_left(self):
        ticks = iter([0, 580, 1000, 1010])
        r = self.runner(codex_fail('x'), codex('Buy'), clock=lambda: next(ticks))
        r.run([[S]])
        self.assertEqual(self.rec(S)['turns'][0]['status'], 'no_answer')

    def test_wrong_model_is_a_failed_send_never_an_answer(self):
        r = self.runner(codex('wrong', model='other'), codex('wrong', model='other'))
        r.run([[S]])
        self.assertEqual(runs.transcript(self.rec(S))['turns'][0]['reply'], '')

    def test_missing_turn_in_a_card(self):
        steps = [codex('Buy'), codex_fail('x'), codex_fail('x'), codex('Buy'), codex('Buy'), codex('Buy')]
        r = self.runner(*steps, reads=[read(1)] * 2 + [read()] * 4)
        r.run([[C]])
        rec = self.rec(C)
        self.assertEqual([t['status'] for t in rec['turns']], ['ok', 'no_answer', 'ok', 'ok', 'ok'])
        self.assertTrue(any('sent again in the same conversation' in d for d in rec['departures']))
        self.assertEqual(gl.validate(runs.transcript(rec)), [])

    def test_unanswered_opening_starts_a_new_conversation(self):
        r = self.runner(codex_fail('x'), codex_fail('x'), *[codex('Buy')] * 4, reads=[read()] * 6)
        r.run([[C]])
        self.assertTrue(any('opens a new conversation' in d for d in self.rec(C)['departures']))

    def test_limit_waits_and_is_not_a_failure(self):
        t = [datetime(2026, 12, 3, 12, tzinfo=timezone.utc)]

        def sleep(s):
            t[0] += timedelta(seconds=s)
        r = self.runner(codex_fail('You’ve hit your usage limit. Try again later.'), codex('Buy'), reads=[read(1)] * 2,
                        now=lambda: t[0], sleep=sleep)
        with redirect_stdout(io.StringIO()):
            r.run([[S]])
        tr = runs.transcript(self.rec(S))
        self.assertEqual(tr['turns'][0]['status'], 'ok')
        self.assertIn('turn 1: a plan limit paused the run', tr['departures'])
        pause = json.loads((self.store.out / 'pauses.jsonl').read_text('utf-8'))
        self.assertEqual((pause['stated'], pause['stopped']), (False, False))

    def test_a_long_limit_stops_and_resumes(self):
        r = self.runner(codex_fail('You’ve hit your usage limit. Try again at Dec 9th, 2036 9:00 AM.'))
        with redirect_stdout(io.StringIO()), self.assertRaises(c611.Stop):
            r.run([[S]])
        r = self.runner(codex('Buy'), reads=[read(1)] * 2)
        self.assertEqual(r.run([[S]]), 1)
        self.assertEqual([a['status'] for a in self.rec(S)['turns'][0]['attempts']], ['limit', 'ok'])

    def test_interrupted_message(self):
        r = self.runner(codex('Buy'), reads=[read(1)] * 2)
        rec = r.store.load(S, SINGLE, ASTRA)
        out = dict(sent='2026-12-03T10:00:00Z', received=None, status='sending', session=None, seconds=0)
        rec['turns'] = [dict(c611.new_turn(SINGLE['text']), attempts=[out])]
        r.store.put(rec)
        r.run([[S]])
        t = runs.transcript(self.rec(S))
        self.assertEqual(t['turns'][0]['status'], 'ok')
        self.assertTrue(any('interrupted' in d for d in t['departures']))

    def test_resume_sends_nothing_twice(self):
        r = self.runner(codex('Buy'), codex('Buy'), codex_fail('401 Unauthorized'), reads=[read()] * 4)
        with self.assertRaises(c611.Stop):
            r.run([[C]])                  # the sign-in ends after two messages
        r = self.runner(*[codex('Buy')] * 3, reads=[read()] * 4)
        self.assertEqual(r.run([[C]]), 1)
        rec = self.rec(C)
        self.assertEqual(len(rec['turns']), 5)
        n = len(self.log('codex'))
        self.assertEqual(n, 6)
        self.assertEqual(self.runner(codex('Buy')).run([[C]]), 1)
        self.assertEqual(len(self.log('codex')), n)
        self.assertTrue(any('setup' in d for d in rec['departures']))

    def test_setup_fault_stops_the_run(self):
        r = self.runner(codex_fail('401 Unauthorized'), codex('Buy'))
        with self.assertRaises(c611.Stop):
            r.run([[S], [C]])
        self.assertIsNone(self.rec(S)['turns'][0]['status'])
        self.assertFalse(self.store.path(C).exists())

    def test_paid_credits_stop_the_run_and_keep_the_answer(self):
        e = dict(type='rate_limit_event', rate_limit_info=dict(status='allowed', isUsingOverage=True))
        r = self.runner(claude(before=[e]), claude(), name='claude')
        with self.assertRaises(c611.Stop):
            r.run([[CC]])
        self.assertEqual(self.rec(CC)['turns'][0]['status'], 'ok')
        self.assertEqual(len(self.log('claude')), 1)

    def test_no_search_is_recorded_and_five_at_the_start_stop(self):
        r = self.runner(codex('Buy', searches=0), reads=[read(1)] * 2)
        r.run([[S]])
        self.assertIn('no web search seen', runs.transcript(self.rec(S))['turns'][0]['notes'])
        for _ in range(3):
            r.no_search(ASTRA, apps.Reply('ok'))
        with self.assertRaises(c611.Stop):
            r.no_search(ASTRA, apps.Reply('ok'))
        r.silent.clear()
        r.no_search(ASTRA, apps.Reply('ok', searches=1))
        for _ in range(9):
            r.no_search(ASTRA, apps.Reply('ok'))

    def test_two_arms_side_by_side(self):
        r = self.runner(codex('Buy'), reads=[read(1)] * 4)
        r.senders['claude'] = self.app('claude', claude('Buy'))
        self.assertEqual(r.run([[S, ('claude_strongest', 'S01', 1)]]), 2)

    def test_a_used_working_folder_is_refused(self):
        r = self.runner(codex('Buy'))
        rec = r.store.load(S, SINGLE, ASTRA)
        r.store.put(rec)
        (r.folders.work / rec['folder']).mkdir(parents=True)
        (r.folders.work / rec['folder'] / 'x.txt').write_text('x')
        with self.assertRaises(c611.Stop):
            r.run([[S]])

    def test_frozen_setup(self):
        store = runs.Store(self.dir / 'o')
        runs.frozen(store, dict(a=1))
        runs.frozen(store, dict(a=1))
        with self.assertRaises(c611.Stop):
            runs.frozen(store, dict(a=2))

    def test_out_inside_the_repository_is_refused(self):
        with self.assertRaises(c611.Stop):
            runs.Store(runs.ROOT / 'acceptance' / 'x')


class Reading(Base):
    def reader(self, reads=(), stated=()):
        app = FakeReader(reads, stated)
        return runs.Reader(app, runs.Folders(self.dir / 'work'), self.dir / 'stated.json', runs.Waiter(None)), app

    def test_quotes_must_be_in_the_reply(self):
        runs.checked_read(read(1), 'You can **Buy** it', {})
        for bad in (read(1, words='Sell'), '{"products": []}', 'no json', read(0, ['size'])):
            with self.assertRaises(ValueError):
                runs.checked_read(bad, 'Buy it', dict(budget='x'))

    def test_names_count_once(self):
        doc = json.dumps(dict(products=[dict(name='Kova M5 (128)', quote='Buy'),
                                        dict(name='kova  M5 (128)', quote='Buy')], questions=[]))
        self.assertEqual(runs.checked_read(doc, 'Buy', {})['options'], 1)

    def test_third_read_breaks_a_tie(self):
        r, app = self.reader([read(1), read(0, ['none']), read(1)])
        got = r.read(SINGLE, 'Buy')
        self.assertEqual((got['options'], got['agreement'], len(app.calls)), (1, 'two of three', 3))

    def test_three_different_reads(self):
        r, _ = self.reader([read(0, ['budget']), read(1, ['color']), read(2)])
        got = r.read(CARD, 'Buy')
        self.assertEqual((got['options'], got['agreement']), (1, 'three differ'))

    def test_two_and_three_options_are_the_same_decision(self):
        r, _ = self.reader([read(2), read(3)])
        self.assertEqual(r.read(CARD, 'Buy')['agreement'], 'agree')

    def test_no_usable_read_stops(self):
        r, _ = self.reader(['nonsense'] * 12)
        with self.assertRaises(c611.Stop):
            r.read(SINGLE, 'Buy')

    def test_stated_is_read_once_per_line(self):
        r, app = self.reader(stated=['color'])
        self.assertEqual(r.stated(CARD, 'Line 3.'), ['color'])
        r.stated(CARD, 'Line 3.')
        self.assertEqual(len(app.calls), 2)

    def test_reader_never_sees_the_product_or_the_script(self):
        r, app = self.reader()
        r.read(CARD, 'Buy')
        for word in ('chatgpt', 'claude', 'codex', 'pass_rule', 'The second one.'):
            self.assertNotIn(word, app.calls[0][1].lower() if word.islower() else app.calls[0][1])
        self.assertIs(app.calls[0][0], runs.READER)

    def test_reader_limit_waits(self):
        r, _ = self.reader([apps.Reply('limit', detail='x'), read(1), read(1)])
        r.waiter.wait = mock.Mock()
        self.assertEqual(r.read(SINGLE, 'Buy')['options'], 1)
        r.waiter.wait.assert_called_once()

    def test_labelled_cases_are_consistent(self):
        cases = json.loads(runs.CASES.read_text('utf-8'))
        self.assertEqual(len({c['id'] for c in cases}), len(cases))
        for c in cases:
            self.assertTrue(set(c['asked']) <= set(c['facts']) | {'none'}, c['id'])

    def test_error_rate(self):
        cases = [dict(id='a', kind='single', language='en', facts={}, reply='Buy', options=1, asked=[]),
                 dict(id='b', kind='single', language='en', facts={}, reply='Buy', options=0, asked=['none'])]
        r, _ = self.reader([read(1)] * 4)
        got = runs.reader_errors(r, cases)
        self.assertEqual((got['n'], got['wrong'], got['wrong_ids']), (2, 1, ['b']))

    def test_control_records_use_the_same_reader(self):
        r, _ = self.reader([read(2, ['budget'])] * 2)
        turn = dict(c611.new_turn('A lamp in Lebanon.'), status='ok', reply=dict(text='Buy'))
        rec = dict(id='C01', kind='card', language='en', turns=[turn])
        r.judge(CARD, rec)
        self.assertEqual(c611.next_line(CARD, rec), 'Up to $9. The second one.')


class Outputs(Base):
    def make(self):
        r = self.runner(codex('Buy https://shop.example/a?utm_source=openai, now'), reads=[read(1)] * 2)
        r.run([[S]])

    def test_export_and_blind(self):
        self.make()
        out = str(self.store.out)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(runs.main(['export', '--out', out, '--to', str(self.dir / 'tr')]), 0)
            self.assertEqual(runs.main(['blind', '--out', out, '--to', str(self.dir / 'bl'), '--key',
                                        str(self.dir / 'keys' / 'key.json')]), 0)
        self.assertEqual(len(gl.load(self.dir / 'tr')), 1)
        text = next((self.dir / 'bl').glob('*.json')).read_text('utf-8')
        for word in ('chatgpt', 'codex', 'astra', 'utm_source', 'sent_at', 'S01', 'events', 'search'):
            self.assertNotIn(word, text)
        self.assertIn('https://shop.example/a, now', text)
        key = json.loads((self.dir / 'keys' / 'key.json').read_text('utf-8'))
        self.assertEqual(list(key.values()), ['chatgpt_strongest/S01/1'])

    def test_status_prints_no_text(self):
        self.make()
        buf = io.StringIO()
        with redirect_stdout(buf):
            runs.main(['status', '--out', str(self.store.out)])
        self.assertIn('1 done', buf.getvalue())
        self.assertNotIn('Buy', buf.getvalue())


class CommandLine(Base):
    def call(self, *argv, **kw):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = runs.main(list(argv), **kw)
        return code, out.getvalue(), err.getvalue()

    def test_nothing_is_sent_without_live(self):
        never, o = mock.Mock(side_effect=AssertionError), str(self.dir / 'o')
        with mock.patch.object(apps, 'run', never):
            for argv in (('dry', '--arm', 'claude_strongest', '--instructions', 'app', '--out', o),
                         ('reader-check', '--out', o),
                         ('run', '--requests', 'x', '--out', o, '--instructions', 'app'),
                         ('read-control', '--requests', 'x', '--out', o, '--control-out', 'y')):
                code, _, err = self.call(*argv, builder=never)
                self.assertEqual(code, 1)
                self.assertIn('nothing sent', err)

    def test_dry_run(self):
        def builder(args, need, store, instructions='app'):
            app = self.app('codex', codex('SECRET https://shop.example/a'), codex('SECRET'))
            return {'codex': app}, None, runs.Folders(self.dir / 'work'), None
        code, out, _ = self.call('dry', '--arm', 'chatgpt_strongest', '--instructions', 'app', '--live', '--out',
                                 str(self.dir / 'dry'), builder=builder)
        self.assertEqual(code, 0)
        self.assertNotIn('SECRET', out)
        self.assertIn('turn 2: ok', out)

    def test_wrong_request_file(self):
        (self.dir / 'req.json').write_text('{}')
        code, _, err = self.call('run', '--requests', str(self.dir / 'req.json'), '--out', str(self.dir / 'o'),
                                 '--instructions', 'app', '--live', builder=mock.Mock(side_effect=AssertionError))
        self.assertEqual(code, 1)
        self.assertIn('SHA-256', err)

    def test_whole_run_on_made_up_items(self):
        def builder(args, need, store, instructions='app'):
            self.assertEqual(need, {'codex', 'claude'})
            r = self.runner(codex('Buy'), reads=[read(1)] * 2)
            return r.senders, r.reader, r.folders, r.waiter
        with mock.patch.object(c611, 'load', lambda p, s: ITEMS):
            code, out, err = self.call('run', '--requests', 'x', '--out', str(self.dir / 'o'), '--instructions', 'app',
                                       '--live', '--arms', 'chatgpt_strongest', '--ids', 'S01', builder=builder)
        self.assertEqual((code, err), (0, ''))
        self.assertIn('1 of 1 items done', out)


if __name__ == '__main__':
    unittest.main()
