"""The #613 website driver and the buyer rules: offline, with made-up items and a fake clock."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from eval import buyer_rules_613 as rules
from eval import comparison_610 as c610
from eval import control_611 as c611
from eval import grade_links as gl
from eval import web_runs_613 as runs

CARD = dict(id='C01', kind='card', language='en', facts=dict(budget='Up to $9.', color='Blue.'), turns=[
    [dict(when='always', say='A lamp in Lebanon.')],
    [dict(when='options>=2', say='The second one.'), dict(when='options>=1', say='That one.'),
     dict(when='always', say='Show me some.')],
    [dict(when='always', say='Line 3.')], [dict(when='always', say='Line 4.')], [dict(when='always', say='Line 5.')]])
SINGLE = dict(id='S13', kind='single', language='ar', text='غلاية في لبنان')
ITEMS = dict(C01=CARD, S13=SINGLE)
S, C = ('chatgpt_strongest', 'S13', 1), ('chatgpt_strongest', 'C01', 1)
LABELS = ('GPT-6.2 Astra', 'High')
TWO = '**Kova M5** $7 or **Orla 3** $8. What is your budget?'


class Base(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir, self.t = Path(tmp.name), datetime(2026, 12, 3, 8, tzinfo=timezone.utc)
        self.store = runs.Store(self.dir / 'out')

    def driver(self, *keys):
        path = self.store.out / 'settings.json'
        if not path.exists():
            runs.write_json(path, dict(product='chatgpt', dry=True, requests=None, sha256=None, queue=list(keys),
                                       rules=runs.rules_hash()))
        d = runs.Driver(self.store, now=lambda: self.t)
        d.items = ITEMS
        return d

    def wait(self, seconds):
        self.t += timedelta(seconds=seconds)

    def chat(self, d, labels=LABELS, **kw):
        return d.chat(*labels, **dict(runs.CHAT, **kw))

    def send(self, d):
        out = d.next()
        if any('NEW CHAT' in x for x in out):
            self.assertNotIn('SEND EXACTLY THIS:', out)
            self.chat(d)
            out = d.next()
        d.sent(runs.fingerprint(out[-1]))
        return out[-1]

    def answer(self, d, text='Buy', links=(), seconds=30):
        line = self.send(d)
        self.wait(seconds)
        d.finish(*LABELS, 'yes')
        d.reply(text, list(links), runs.fingerprint(text))
        self.wait(5)
        return line

    def rec(self, key):
        return json.loads(self.store.path(key).read_text('utf-8'))

    def stops(self, words=''):
        return self.assertRaisesRegex(c611.Stop, words)


class Steps(Base):
    def test_single(self):
        d = self.driver(S)
        self.assertEqual(self.answer(d, 'The Kova M5 is $9: https://s.example/p/kova', ['https://s.example/p/kova']), SINGLE['text'])
        rec = self.rec(S)
        self.assertTrue(rec['done'])
        t = runs.transcript(rec)
        self.assertEqual(gl.validate(t), [])
        self.assertEqual((t['turns'][0]['links'], t['departures']), (['https://s.example/p/kova'], []))
        self.assertEqual(d.next(), ['ALL DONE'])

    def test_single_question_gets_the_fixed_line_once(self):
        d = self.driver(S)
        self.answer(d, 'Which size?')
        self.assertEqual(self.answer(d, 'Which color?'), c611.SHOW_ONE['ar'])
        self.assertEqual(d.next(), ['ALL DONE'])

    def test_card_keeps_one_chat_and_the_rules_choose_the_lines(self):
        d = self.driver(C)
        said = [self.answer(d, TWO)] + [self.answer(d) for _ in range(4)]
        self.assertEqual(said, ['A lamp in Lebanon.', 'Up to $9. The second one.', 'Line 3.', 'Line 4.', 'Line 5.'])
        rec = self.rec(C)
        self.assertEqual((len(rec['chats']), rec['departures'], rec['done']), (1, [], True))
        self.assertEqual(gl.validate(runs.transcript(rec)), [])

    def test_at_most_three_answers_in_order(self):
        d = self.driver(C)
        self.answer(d, 'The **Kova M5** is $7. Which color? Is it a gift? What is your budget?')
        self.assertEqual(self.answer(d), 'Blue. No preference. Up to $9. That one.')

    def test_every_step_is_resumable(self):
        for _ in range(2):
            self.assertIn('NEW CHAT', self.driver(S).next()[1])
        self.chat(self.driver(S))
        line = self.driver(S).next()[-1]
        again = self.driver(S).next()
        self.assertIn('SHOWN BEFORE', again[1])
        self.driver(S).sent(runs.fingerprint(line))
        self.assertIn('is out', self.driver(S).next()[1])
        self.driver(S).finish(*LABELS, 'yes')
        self.assertIn('complete', self.driver(S).next()[1])
        self.driver(S).reply('Buy', [], runs.fingerprint('Buy'))
        self.assertEqual(self.driver(S).next(), ['ALL DONE'])
        self.assertEqual(len(self.rec(S)['turns'][0]['attempts']), 1)

    def test_steps_out_of_order_are_refused(self):
        d = self.driver(S)
        for call in (lambda: d.sent('x'), lambda: d.finish(*LABELS, 'yes'), lambda: d.reply('x', [], 'x'),
                     lambda: d.fail('error'), lambda: self.chat(d), d.lost):
            with self.stops():
                call()
        self.send(d)
        with self.stops():
            d.reply('Buy', [], runs.fingerprint('Buy'))
        with self.stops():
            d.sent('x')

    def test_new_chat_for_every_item(self):
        d = self.driver(S, C)
        self.answer(d, 'The Kova M5 is $9.')
        self.assertIn('NEW CHAT', d.next()[1])

    def test_only_the_one_message_is_shown(self):
        d = self.driver(C)
        d.next()
        self.chat(d)
        shown = '\n'.join(d.next())
        self.assertIn('A lamp in Lebanon.', shown)
        for other in ('Line 3.', 'The second one.', 'Up to $9.', 'budget'):
            self.assertNotIn(other, shown)


class Labels(Base):
    def test_wrong_labels_or_chat_settings_send_nothing(self):
        d = self.driver(S)
        d.next()
        for labels in (('GPT-6.2 Sol', 'High'), ('GPT-6.2 Astra', 'Medium'), ('GPT-6.2 Astra', 'Extra high'),
                       ('GPT-6.2 Astra mini', 'High'), ('GPT-6 Astra', 'High'), ('', '')):
            with self.stops('nothing is sent'):
                self.chat(d, labels)
        for k, v in dict(temporary='no', memory='on', personalization='on', connectors='on', search='off').items():
            with self.stops(k):
                self.chat(d, **{k: v})
        self.assertIn('NEW CHAT', d.next()[1])
        log = (self.store.out / 'chats.jsonl').read_text('utf-8').splitlines()
        self.assertTrue(all(json.loads(x)['problem'] for x in log))

    def test_labels_of_every_arm(self):
        for arm, model, effort in (('chatgpt_strongest', 'ChatGPT 6.2 Astra', 'High'), ('claude_strongest', 'Fable 5.2', 'High'),
                                   ('chatgpt_default', '6.2 Sol High', 'high'), ('claude_default', 'Opus 5.5', 'Medium')):
            self.assertIsNone(runs.label_problem(arm, model, effort), arm)
        self.assertTrue(runs.label_problem('claude_default', 'Opus 5.5', 'High'))
        self.assertTrue(runs.label_problem('claude_strongest', 'Fable 5.1', 'High'))
        self.assertTrue(runs.label_problem('chatgpt_default', '6.2 Sol Extra High', 'high'))

    def test_a_model_that_changed_during_a_reply_is_never_an_answer(self):
        d = self.driver(S)
        for _ in range(2):
            self.send(d)
            d.finish('GPT-6.2 Sol', 'High', 'yes')
        t = runs.transcript(self.rec(S))
        self.assertEqual((t['turns'][0]['status'], [s['status'] for s in t['turns'][0]['sends']]), ('no_answer', ['wrong_model'] * 2))


class Replies(Base):
    def test_a_changed_or_cut_reply_is_refused(self):
        d = self.driver(S)
        self.send(d)
        d.finish(*LABELS, 'yes')
        for text in ('Buy the Kova', 'Buy the Kova M5 for $8', ''):
            with self.stops():
                d.reply(text, [], runs.fingerprint('Buy the Kova M5 for $9'))
        with self.stops('http'):
            d.reply('Buy', ['javascript:x'], runs.fingerprint('Buy'))
        self.assertIn('ITEM DONE', d.reply('Buy  **the** Kova M5,\nfor $9', [], runs.fingerprint('Buy the Kova M5 for $9')))

    def test_other_words_sent_are_a_departure(self):
        d = self.driver(S)
        d.next()
        self.chat(d)
        d.next()
        d.sent(runs.fingerprint('something else'))
        self.assertIn('other words', self.rec(S)['departures'][0])

    def test_fingerprint(self):
        self.assertEqual(runs.fingerprint('a b-c'), runs.fingerprint('**abc**'))
        self.assertNotEqual(runs.fingerprint('a1'), runs.fingerprint('a2'))
        self.assertEqual(runs.fingerprint(''), '0:811c9dc5')

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_the_page_computes_the_same_fingerprint(self):
        body = re.search(r'const print = (t => .*?); };', runs.PAGE_SCRIPT, re.S).group(1)
        texts = ['Buy M5 for $9', 'غلاية في لبنان ٣٠', 'ma 3ende tafdil 😀 é é', '²½Ⅷ']
        js = f'const print = {body}; }}; console.log(JSON.stringify({json.dumps(texts)}.map(print)))'
        out = subprocess.run(['node', '-e', js], capture_output=True, text=True, encoding='utf-8', check=True).stdout
        self.assertEqual(json.loads(out), [runs.fingerprint(t) for t in texts])


class Failures(Base):
    def test_error_is_resent_once_in_a_new_chat(self):
        d = self.driver(S)
        self.send(d)
        self.wait(10)
        d.fail('error')
        self.assertIn('NEW CHAT', d.next()[1])
        self.answer(d, 'The Kova M5 is $9.')
        t = runs.transcript(self.rec(S))
        self.assertEqual([s['status'] for s in t['turns'][0]['sends']], ['error', 'ok'])
        self.assertEqual(len(t['chats']), 2)

    def test_second_failure_is_no_answer(self):
        d = self.driver(S)
        for kind in ('error', 'empty'):
            self.send(d)
            self.wait(10)
            d.fail(kind)
        t = runs.transcript(self.rec(S))
        self.assertEqual((t['turns'][0]['status'], t['turns'][0]['reply'], gl.validate(t)), ('no_answer', '', []))

    def test_timeout_needs_ten_minutes_and_is_not_resent(self):
        d = self.driver(S)
        self.send(d)
        self.wait(500)
        with self.stops('seconds are left'):
            d.fail('timeout')
        self.wait(101)
        d.fail('timeout')
        self.assertEqual(self.rec(S)['turns'][0]['status'], 'no_answer')

    def test_a_late_reply_is_no_answer(self):
        d = self.driver(S)
        self.send(d)
        self.wait(601)
        d.finish(*LABELS, 'yes')
        self.assertEqual(self.rec(S)['turns'][0]['status'], 'no_answer')
        self.assertEqual(d.next(), ['ALL DONE'])

    def test_a_resend_gets_only_the_time_left(self):
        d = self.driver(S)
        self.send(d)
        self.wait(400)
        d.fail('error')
        self.send(d)
        self.wait(250)
        d.finish(*LABELS, 'yes')
        self.assertEqual(self.rec(S)['turns'][0]['status'], 'no_answer')

    def test_missing_turn_in_a_card(self):
        d = self.driver(C)
        self.answer(d)
        for _ in range(2):
            self.send(d)
            self.wait(5)
            d.fail('error')
        for _ in range(3):
            self.answer(d)
        rec = self.rec(C)
        self.assertEqual([t['status'] for t in rec['turns']], ['ok', 'no_answer', 'ok', 'ok', 'ok'])
        self.assertIn('same chat', rec['departures'][0])
        self.assertEqual(gl.validate(runs.transcript(rec)), [])

    def test_unanswered_opening(self):
        d = self.driver(C)
        self.send(d)
        self.wait(600)
        d.fail('timeout')
        self.assertIn('NEW CHAT', d.next()[1])
        self.assertIn('opens a new chat', self.rec(C)['departures'][0])

    def test_plan_limit_is_not_a_failure(self):
        d = self.driver(C)
        self.answer(d)
        self.send(d)
        d.limit('2026-12-03T12:00:00+02:00')
        for step in (d.next, lambda: self.chat(d)):
            with self.stops('plan limit'):
                step()
        self.wait(3 * 3600)
        self.assertEqual(self.answer(d), 'Show me some.')
        rec = self.rec(C)
        self.assertEqual([a['status'] for a in rec['turns'][1]['attempts']], ['plan_limit', 'ok'])
        self.assertEqual(gl.validate(runs.transcript(rec)), [])
        self.assertTrue(json.loads((self.store.out / 'pauses.jsonl').read_text('utf-8'))['stated'])

    def test_limit_without_a_stated_time(self):
        d = self.driver(S)
        d.next()
        d.limit(None)
        self.wait(1201)
        self.assertIn('NEW CHAT', d.next()[1])

    def test_stop_blocks_everything_until_hasan(self):
        for reason in ('sign-in', 'robot-check', 'account-warning'):
            d = self.driver(S)
            d.next()
            d.stop(reason, '')
            for step in (d.next, lambda: self.chat(d)):
                with self.stops(reason):
                    step()
            with self.stops():
                d.clear(' ')
            d.clear('go on')
            self.assertIn('NEW CHAT', d.next()[1])
        self.assertEqual(len((self.store.out / 'stops.jsonl').read_text('utf-8').splitlines()), 6)

    def test_stop_with_a_message_out(self):
        d = self.driver(S)
        self.send(d)
        d.stop('robot-check', '')
        d.clear('ok')
        self.answer(d, 'The Kova M5 is $9.')
        t = runs.transcript(self.rec(S))
        self.assertEqual([s['status'] for s in t['turns'][0]['sends']], ['interrupted', 'ok'])
        self.assertTrue(t['departures'])
        self.assertEqual(gl.validate(t), [])

    def test_a_lost_card_starts_again_once(self):
        d = self.driver(C)
        self.answer(d)
        self.send(d)
        d.lost()
        self.assertEqual(self.answer(d), 'A lamp in Lebanon.')
        self.answer(d)
        d.next()
        d.lost()
        rec = self.rec(C)
        self.assertEqual([t['status'] for t in rec['turns']], ['ok', 'ok', 'no_answer', 'no_answer', 'no_answer'])
        self.assertEqual((len(rec['abandoned']), rec['done']), (1, True))
        t = runs.transcript(rec)
        self.assertEqual((gl.validate(t), t['abandoned_turns']), ([], 2))


class Setup(Base):
    def test_plan(self):
        both = [k for p in ('chatgpt', 'claude') for k in runs.queue(runs.arms_of(p))]
        self.assertEqual(len(both), 142)
        self.assertEqual(set(both), {k for k in c610.plan() if k[0] in runs.ARMS})
        self.assertEqual(runs.messages(both), (326, 422))
        a, b = (runs.queue(runs.arms_of(p)) for p in ('chatgpt', 'claude'))
        self.assertEqual([k[1:] for k in a], [k[1:] for k in b])          # side by side
        kinds = ['default' if 'default' in k[0] else 'repeat' if k[2] > 1 else 'first' for k in a]
        self.assertEqual(kinds, sorted(kinds, key=['first', 'repeat', 'default'].index))
        self.assertTrue(all(k[1][0] == 'S' for k in runs.queue(list(runs.ARMS), conversation=False)))

    def test_init(self):
        with self.stops('--requests'):
            runs.init(self.store, 'claude', requests=None, dry=False, conversation=True, run_no=None)
        (self.dir / 'r.json').write_text('{}')
        with self.stops('SHA-256'):
            runs.init(self.store, 'claude', requests=self.dir / 'r.json', dry=False, conversation=True, run_no=None)
        runs.init(self.store, 'claude', requests=None, dry=True, conversation=True, run_no=None)
        with self.stops('already'):
            runs.init(self.store, 'claude', requests=None, dry=True, conversation=True, run_no=None)

    def test_rules_changed_after_init(self):
        self.driver(S)
        with mock.patch.object(runs, 'rules_hash', lambda: 'x'), self.stops('rules changed'):
            self.driver(S)

    def test_nothing_is_written_inside_the_repository(self):
        with self.stops():
            runs.Store(runs.ROOT / 'acceptance' / 'x')

    def test_dry_items_run_through(self):
        runs.init(self.store, 'claude', requests=None, dry=True, conversation=True, run_no=None)
        d = runs.Driver(self.store, now=lambda: self.t)
        for _ in range(40):
            out = d.next()
            if out == ['ALL DONE']:
                break
            if 'NEW CHAT' in out[1]:
                self.chat(d, ('Fable 5.2', 'High'))
                continue
            d.sent(runs.fingerprint(out[-1]))
            self.wait(5)
            d.finish('Fable 5.2', 'High', 'yes')
            d.reply('The Kova M5 is $9.', [], runs.fingerprint('The Kova M5 is $9.'))
        self.assertEqual(d.next(), ['ALL DONE'])

    def test_no_network_or_browser(self):
        source = Path(runs.__file__).read_text('utf-8')
        for word in ('requests.get', 'urlopen', 'playwright', 'selenium', 'subprocess', 'httpx'):
            self.assertNotIn(word, source)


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
        self.assertEqual(runs.rule_errors(cases)['wrong_ids'], [])

    def test_control_records_use_the_same_rules(self):
        reply = dict(text='**Kova M5** $7 or **Orla 3** $8. What is your budget?')
        rec = dict(id='C01', kind='card', language='en', turns=[dict(c611.new_turn('A lamp in Lebanon.'), status='ok', reply=reply)])
        runs.judge(CARD, rec)
        self.assertEqual(c611.next_line(CARD, rec), 'Up to $9. The second one.')


class Outputs(Base):
    def call(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = runs.main(list(argv), now=lambda: self.t)
        return code, out.getvalue(), err.getvalue()

    def make(self):
        d = self.driver(S, C)
        self.answer(d, 'The Kova M5 is $9: https://s.example/p/kova?utm_source=chatgpt.com, now', ['https://s.example/p/kova'])
        self.answer(d)

    def test_export_blind_and_partial(self):
        self.make()
        out = str(self.store.out)
        self.assertIn('dry run', self.call('export', '--out', out, '--to', str(self.dir / 'tr'))[2])
        self.assertIn('1 written, 1 unfinished', self.call('export', '--out', out, '--to', str(self.dir / 'tr'), '--dry-ok')[1])
        self.assertEqual(len(gl.load(self.dir / 'tr')), 1)
        self.call('export', '--out', out, '--to', str(self.dir / 'all'), '--dry-ok', '--partial')
        self.assertEqual(len(gl.load(self.dir / 'all')), 2)
        self.assertEqual(self.call('blind', '--out', out, '--to', str(self.dir / 'bl'), '--key',
                                   str(self.dir / 'k' / 'key.json'), '--dry-ok')[0], 0)
        text = next((self.dir / 'bl').glob('*.json')).read_text('utf-8')
        for word in ('chatgpt', 'astra', 'utm_source', 'sent_at', 'S13', 'label', 'chats'):
            self.assertNotIn(word, text.lower() if word.islower() else text)
        self.assertIn('https://s.example/p/kova, now', text)
        self.assertEqual(list(json.loads((self.dir / 'k' / 'key.json').read_text('utf-8')).values()), ['chatgpt_strongest/S13/1'])

    def test_status_and_errors_show_no_text(self):
        self.make()
        code, out, err = self.call('status', '--out', str(self.store.out))
        self.assertIn('1 of 2 done', out)
        for word in ('Kova', 'lamp', 'غلاية'):
            self.assertNotIn(word, out + err)

    def test_a_wrong_choice_is_a_departure(self):
        self.make()
        self.call('wrong', '--out', str(self.store.out), '--arm', S[0], '--id', 'S13', '--run-no', '1', '--turn', '1', '--text', 'x')
        self.assertEqual(self.rec(S)['departures'], ['turn 1: the buyer rules chose wrongly: x'])

    def test_reply_files(self):
        self.store.out.mkdir(parents=True)
        (self.dir / 'a.txt').write_text('["https://a.example/x"]', 'utf-8-sig')
        (self.dir / 'b.txt').write_text('https://a.example/x\n\nhttps://b.example/y\n')
        self.assertEqual(runs.links_in(self.dir / 'a.txt'), ['https://a.example/x'])
        self.assertEqual(len(runs.links_in(self.dir / 'b.txt')), 2)

    def test_command_line_steps(self):
        out = str(self.store.out)
        self.assertEqual(self.call('init', '--product', 'chatgpt', '--dry', '--out', out)[0], 0)
        self.assertIn('NEW CHAT', self.call('next', '--out', out)[1])
        chat = ['chat', '--out', out, '--model-label', 'GPT-6.2 Astra', '--effort-label', 'High']
        for k, v in runs.CHAT.items():
            chat += [f'--{k}', v]
        self.assertEqual(self.call(*chat)[0], 0)
        line = self.call('next', '--out', out)[1].rstrip('\n').splitlines()[-1]
        self.assertEqual(self.call('sent', '--out', out, '--check', runs.fingerprint(line))[0], 0)
        self.assertEqual(self.call('finish', '--out', out, '--model-label', 'GPT-6.2 Astra', '--effort-label', 'High',
                                   '--searched', 'no')[0], 0)
        (self.dir / 'r.txt').write_text('The Kova M5 is $9.', 'utf-8')
        (self.dir / 'l.txt').write_text('', 'utf-8')
        code, text, err = self.call('reply', '--out', out, '--text-file', str(self.dir / 'r.txt'), '--links-file',
                                    str(self.dir / 'l.txt'), '--check', runs.fingerprint('The Kova M5 is $9.'))
        self.assertEqual((code, err), (0, ''))
        self.assertNotIn('Kova', text)

    def test_the_control_gets_the_same_rules(self):
        with mock.patch.object(c611, 'main', return_value=0) as main:
            self.assertEqual(self.call('control', 'run', '--out', 'x')[0], 0)
        main.assert_called_once_with(['run', '--out', 'x'], reader=runs.judge)


if __name__ == '__main__':
    unittest.main()
