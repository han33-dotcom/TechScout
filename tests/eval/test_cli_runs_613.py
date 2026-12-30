"""The #613 automatic runner: offline, with fake command-line apps and made-up items."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from eval import buyer_rules_613 as rules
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

    def runner(self, *steps, name='codex', now=None, sleep=None, clock=None):
        self.store = store = runs.Store(self.dir / 'out')
        folders = runs.Folders(self.dir / 'work')
        waiter = runs.Waiter(store.out / 'pauses.jsonl', **({'now': now, 'sleep': sleep} if now else {}))
        return runs.Runner(store, ITEMS, {name: self.app(name, *steps)}, folders, waiter, emit=lambda *_: None,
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

    def test_no_instructions_are_sent(self):
        for arm in apps.ARMS.values():
            command = ' '.join(runs.command(arm))
            self.assertNotIn('developer_instructions', command)
            self.assertNotIn('system-prompt', command)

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

    def test_built_in_plugins_are_noted_and_others_refused(self):
        own = dict(name='cc-plugin-privacy', path='builtin', source='cc-plugin-privacy@builtin')
        r = self.send('claude', claude(init=dict(plugins=[own])))
        self.assertEqual((r.status, r.notes), ('ok', ['built-in plugins: cc-plugin-privacy']))
        for p in (dict(own, path='C:/x'), dict(own, source='x@market')):
            self.assertEqual(self.send('claude', claude(init=dict(plugins=[own, p]))).status, 'setup')

    def test_opening_a_page_is_not_a_search(self):
        e = dict(type='item.completed', item=dict(type='web_search', query='', action=dict(type='open_page')))
        self.assertEqual(self.send('codex', codex(extra=[e])).searches, 1)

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
        r = self.runner(codex('Buy the **Kova M5** for $99.'))
        self.assertEqual(r.run([[S]]), 1)
        rec = self.rec(S)
        self.assertEqual((rec['done'], len(rec['turns']), rec['turns'][0]['read']['options']), (True, 1, 1))
        self.assertEqual(gl.validate(runs.transcript(rec)), [])

    def test_single_question_gets_the_fixed_line_once(self):
        r = self.runner(codex('Which size?'), codex('Which color?'))
        r.run([[S]])
        rec = self.rec(S)
        self.assertEqual([t['say'] for t in rec['turns']], [SINGLE['text'], c611.SHOW_ONE['ar']])
        self.assertEqual(self.log('codex')[1]['args'][-3:], ['resume', 't-1', '-'])
        self.assertEqual(len(rec['turns']), 2)               # the second reply is graded as it stands

    def test_card_lines_and_one_conversation(self):
        first = codex('**Kova M5** $7 or **Orla 3** $8. What is your budget?')
        r = self.runner(first, *[codex('Buy')] * 4)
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

    def test_at_most_three_answers_in_order(self):
        first = codex('The **Kova M5** is $7. Which color? Is it a gift? What is your budget?')
        r = self.runner(first, *[codex('Buy')] * 4)
        r.run([[C]])
        self.assertEqual(self.rec(C)['turns'][1]['say'], 'Blue. No preference. Up to $9. That one.')

    def test_error_is_resent_once_then_answered(self):
        r = self.runner(codex_fail('stream disconnected'), codex('Buy'))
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
        r = self.runner(*steps)
        r.run([[C]])
        rec = self.rec(C)
        self.assertEqual([t['status'] for t in rec['turns']], ['ok', 'no_answer', 'ok', 'ok', 'ok'])
        self.assertTrue(any('sent again in the same conversation' in d for d in rec['departures']))
        self.assertEqual(gl.validate(runs.transcript(rec)), [])

    def test_unanswered_opening_starts_a_new_conversation(self):
        r = self.runner(codex_fail('x'), codex_fail('x'), *[codex('Buy')] * 4)
        r.run([[C]])
        self.assertTrue(any('opens a new conversation' in d for d in self.rec(C)['departures']))

    def test_limit_waits_and_is_not_a_failure(self):
        t = [datetime(2026, 12, 3, 12, tzinfo=timezone.utc)]

        def sleep(s):
            t[0] += timedelta(seconds=s)
        r = self.runner(codex_fail('You’ve hit your usage limit. Try again later.'), codex('Buy'),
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
        r = self.runner(codex('Buy'))
        self.assertEqual(r.run([[S]]), 1)
        self.assertEqual([a['status'] for a in self.rec(S)['turns'][0]['attempts']], ['limit', 'ok'])

    def test_interrupted_message(self):
        r = self.runner(codex('Buy'))
        rec = r.store.load(S, SINGLE, ASTRA)
        out = dict(sent='2026-12-03T10:00:00Z', received=None, status='sending', session=None, seconds=0)
        rec['turns'] = [dict(c611.new_turn(SINGLE['text']), attempts=[out])]
        r.store.put(rec)
        r.run([[S]])
        t = runs.transcript(self.rec(S))
        self.assertEqual(t['turns'][0]['status'], 'ok')
        self.assertTrue(any('interrupted' in d for d in t['departures']))

    def test_resume_sends_nothing_twice(self):
        r = self.runner(codex('Buy'), codex('Buy'), codex_fail('401 Unauthorized'))
        with self.assertRaises(c611.Stop):
            r.run([[C]])                  # the sign-in ends after two messages
        r = self.runner(*[codex('Buy')] * 3)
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
        r = self.runner(codex('Buy', searches=0))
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
        r = self.runner(codex('Buy'))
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


class Rules(unittest.TestCase):
    FACTS = dict(budget='Up to 400 dollars.', use='Notes.', storage='128 GB.')

    def test_options_need_a_price_or_a_product_link(self):
        for reply, want in (('The Kova M5 is good.', 0), ('The Kova M5 is $99.', 1),
                            ('[Kova M5](https://s.example/products/kova-m5)', 1), ('See https://s.example/', 0),
                            ('Search: https://s.example/search?q=kova', 0), ('Nothing under $400.', 0),
                            ('Your budget of $400 is fine.', 0), ('', 0)):
            self.assertEqual(len(rules.options(reply)), want, reply)

    def test_one_product_at_two_shops_is_one(self):
        self.assertEqual(len(rules.options('The Kova M5 is $99 at Cedar and $95 at Zahle.')), 1)
        self.assertEqual(len(rules.options('**Kova M5 128GB** $99\n**Kova M5 (128 GB)** $95')), 1)

    def test_variants_are_different(self):
        self.assertEqual(len(rules.options('**Kova M5 128GB** $99\n**Kova M5 256GB** $120')), 2)

    def test_order(self):
        self.assertEqual(rules.options('1. **Orla 3**: $80\n2. **Kova M5**: $99'), ['Orla 3', 'Kova M5'])

    def test_products_side_by_side_in_a_table(self):
        self.assertEqual(rules.options('| | Kova M5 | Orla 3 |\n|---|---|---|\n| Price | $99 | $80 |'), ['Kova M5', 'Orla 3'])

    def test_questions(self):
        for reply, want in (('What is your budget, and what will you use it for?', ['budget', 'use']),
                            ('How much storage do you need?', ['storage']), ('Is it a gift?', ['none']),
                            ('Is it a gift? Any more wishes?', ['none']), ('Tell me your budget.', []),
                            ('قديش ميزانيتك؟', ['budget']), ('2adde se3er badak?', ['budget']),
                            ('See https://s.example/a?b=c', []), ('Budget? Storage? Budget?', ['budget', 'storage'])):
            self.assertEqual(rules.asked(reply, self.FACTS), want, reply)

    def test_fact_names_the_lists_dont_know(self):
        self.assertEqual(rules.asked('How many kilograms?', dict(kilograms='One.')), ['kilograms'])
        self.assertEqual(rules.asked('What is your budget?', dict(f1='Up to 400 dollars.')), ['f1'])

    def test_stated(self):
        self.assertEqual(rules.stated(self.FACTS, 'Show me one up to 400 dollars.', ['budget', 'use', 'none']), ['budget'])
        self.assertEqual(rules.stated(self.FACTS, 'Now up to 500 dollars.', ['budget']), [])

    def test_labelled_cases(self):
        cases = json.loads(runs.CASES.read_text('utf-8'))
        self.assertEqual(len({c['id'] for c in cases}), len(cases))
        for c in cases:
            self.assertTrue(set(c['asked']) <= set(c['facts']) | {'none'}, c['id'])
        # X14: "Is going over the limit okay?" is read as asking for the budget. Known and left.
        self.assertEqual(runs.rule_errors(cases)['wrong_ids'], ['X14'])

    def test_control_records_use_the_same_rules(self):
        reply = dict(text='**Kova M5** $7 or **Orla 3** $8. What is your budget?')
        rec = dict(id='C01', kind='card', language='en', turns=[dict(c611.new_turn('A lamp in Lebanon.'), status='ok', reply=reply)])
        runs.judge(CARD, rec)
        self.assertEqual(c611.next_line(CARD, rec), 'Up to $9. The second one.')


class Outputs(Base):
    def make(self):
        r = self.runner(codex('Buy https://shop.example/a?utm_source=openai, now'))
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

    def test_a_wrong_choice_is_a_departure(self):
        self.make()
        runs.main(['wrong', '--out', str(self.store.out), '--arm', S[0], '--id', 'S01', '--run-no', '1', '--turn', '1', '--text', 'x'])
        self.assertEqual(self.rec(S)['departures'], ['turn 1: the buyer rules chose wrongly: x'])
        self.assertTrue(self.rec(S)['done'])

    def test_partial_export_for_the_link_reader(self):
        r = self.runner(codex('The **Kova M5** is $7: https://shop.example/a'), codex_fail('401 Unauthorized'))
        with self.assertRaises(c611.Stop):
            r.run([[C]])
        out = str(self.store.out)
        for extra, n in (([], 0), (['--partial'], 1)):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(runs.main(['export', '--out', out, '--to', str(self.dir / f'p{n}'), *extra]), 0)
            got = gl.load(self.dir / f'p{n}')
            self.assertEqual([len(t['turns']) for t in got], [1] * n)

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
            for argv in (('dry', '--arm', 'claude_strongest', '--out', o),
                         ('run', '--requests', 'x', '--out', o),
                         ):
                code, _, err = self.call(*argv, builder=never)
                self.assertEqual(code, 1)
                self.assertIn('nothing sent', err)

    def test_dry_run(self):
        def builder(args, need, store):
            app = self.app('codex', codex('SECRET https://shop.example/a'), codex('SECRET'))
            return {'codex': app}, runs.Folders(self.dir / 'work'), None
        code, out, _ = self.call('dry', '--arm', 'chatgpt_strongest', '--live', '--out',
                                 str(self.dir / 'dry'), builder=builder)
        self.assertEqual(code, 0)
        self.assertNotIn('SECRET', out)
        self.assertIn('turn 2: ok', out)

    def test_the_control_gets_the_same_rules(self):
        with mock.patch.object(c611, 'main', return_value=0) as main:
            self.assertEqual(self.call('control', 'run', '--out', 'x')[0], 0)
        main.assert_called_once_with(['run', '--out', 'x'], reader=runs.judge)

    def test_wrong_request_file(self):
        (self.dir / 'req.json').write_text('{}')
        code, _, err = self.call('run', '--requests', str(self.dir / 'req.json'), '--out', str(self.dir / 'o'),
                                  '--live', builder=mock.Mock(side_effect=AssertionError))
        self.assertEqual(code, 1)
        self.assertIn('SHA-256', err)

    def test_whole_run_on_made_up_items(self):
        def builder(args, need, store):
            self.assertEqual(need, {'codex'})
            r = self.runner(codex('Buy'))
            return r.senders, r.folders, r.waiter
        with mock.patch.object(c611, 'load', lambda p, s: ITEMS):
            code, out, err = self.call('run', '--requests', 'x', '--out', str(self.dir / 'o'),
                                       '--live', '--arms', 'chatgpt_strongest', '--ids', 'S01', builder=builder)
        self.assertEqual((code, err), (0, ''))
        self.assertIn('1 of 1 items done', out)


if __name__ == '__main__':
    unittest.main()
