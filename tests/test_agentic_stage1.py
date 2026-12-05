"""The agentic experiment's stage 1 runner pieces, offline: the new arms, LebTech's advisor and the coordinator.

No app, model, LebTech page, shop or ledger is contacted: every outside call is a fake.
"""
from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from eval import agentic_stage1 as stage1
from eval import cli_arms_613 as apps
from eval import cli_runs_613 as runs
from eval import grade_links as gl
from eval.lebtech_chat import LebTechChat, allowed

ITEMS = dict(singles=[dict(id='S01', language='en', text='Earbuds up to $100 in Lebanon?')],
             cards=[dict(id='C01', language='en', facts=dict(budget='Up to $700.'),
                         turns=[[dict(when='always', say='A laptop for university in Lebanon.')]] +
                               [[dict(when='always', say=f'Turn {n}.')] for n in range(2, 6)])])


class FakePage:
    def __init__(self, answers, snapshot=None):
        self.answers, self.snapshot_in, self.asked, self.closed = answers, snapshot, [], False

    def ask(self, text, seconds):
        self.asked.append(text)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    def snapshot(self):
        return dict(chat='{"messages": []}', sid='sid-1')

    def close(self):
        self.closed = True


class ArmTests(unittest.TestCase):
    def test_stage1_arms_are_apart_from_613(self):
        self.assertEqual(set(apps.ARMS), {'chatgpt_strongest', 'claude_strongest', 'chatgpt_default', 'claude_default'})
        self.assertEqual([(apps.ALL[a].app, apps.ALL[a].model, apps.ALL[a].effort) for a in apps.STAGE1_ARMS],
                         [('claude', 'claude-fable-5-2', 'high'), ('codex', 'gpt-6.2-sol', 'high'),
                          ('codex', 'gpt-6.1-terra', 'high'), ('codex', 'gpt-6-luna', 'high'),
                          ('lebtech', 'volt', 'options')])

    def test_another_set_runs_each_item_once_with_its_arms_together(self):
        items = {'S01': {}, 'C01': {}, 'S02': {}}
        self.assertEqual(runs.set_jobs(['lebtech', 'codex_sol'], items, ['C01', 'S01']),
                         [[('codex_sol', 'S01', 1), ('lebtech', 'S01', 1)], [('codex_sol', 'C01', 1), ('lebtech', 'C01', 1)]])

    def test_stage1_transcripts_are_valid_and_others_are_not(self):
        turn = dict(buyer='x', reply='y', links=[], status='ok', sent_at='2026-12-05T10:00:00Z',
                    replied_at='2026-12-05T10:00:09Z')
        t = dict(format=1, arm='lebtech', item='S01', run=1, language='en', turns=[turn], departures=[])
        self.assertEqual(gl.validate(t), [])
        card = [dict(turn, sent_at=f'2026-12-05T10:0{n}:00Z', replied_at=f'2026-12-05T10:0{n}:30Z') for n in range(5)]
        self.assertEqual(gl.validate(dict(t, arm='codex_terra', item='C06', turns=card)), [])
        self.assertIn('arm, item or run is not in the plan', gl.validate(dict(t, run=2)))
        self.assertIn('arm, item or run is not in the plan', gl.validate(dict(t, arm='someone')))
        self.assertIn('arm, item or run is not in the plan', gl.validate(dict(t, item='X1')))

    def test_a_sealed_set_run_is_checked_against_its_hash_and_needs_live(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / 'items.json'
            f.write_text(json.dumps(ITEMS), 'utf-8')
            argv = ['run', '--requests', str(f), '--sha256', '0' * 64, '--out', str(Path(tmp) / 'o'), '--arms', 'lebtech']
            self.assertEqual(runs.main(argv), 1)                       # no --live
            self.assertEqual(runs.main(argv + ['--live', '--work', str(Path(tmp) / 'w')],
                                       builder=lambda *a: self.fail('built')), 1)   # wrong hash: nothing is built


class ChangesFormatTests(unittest.TestCase):
    def test_changes_may_name_their_turn(self):
        from eval import comparison_610 as c610
        self.assertTrue(c610._changes(['Raises the budget.']))
        self.assertTrue(c610._changes([dict(turn=3, change='Raises the budget.')]))
        for bad in ([dict(turn=6, change='x')], [dict(turn=True, change='x')], [dict(turn=2, change=' ')],
                    [dict(turn=2, change='x', why='y')], ['x', 3], 'x'):
            self.assertFalse(c610._changes(bad), bad)


class LebTechTests(unittest.TestCase):
    arm = apps.ALL['lebtech']

    def chat(self, tmp, answers, robots=True):
        pages = []

        def opener(snapshot):
            pages.append(FakePage(answers, snapshot))
            return pages[-1]
        return LebTechChat(Path(tmp), opener=opener, robots=lambda: robots), pages

    def test_a_conversation_keeps_its_page_and_is_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, pages = self.chat(tmp, [(dict(reply='a', error=False), 'Here: Phone $300 Shop https://lebtechlb.com/product/1'),
                                       (dict(reply='b', error=False), 'The first one.')])
            r1 = c.send(self.arm, 'phone?', None, None, 600)
            r2 = c.send(self.arm, 'which?', r1.session, None, 600)
            self.assertEqual((r1.status, r2.status, r1.session, r2.session), ('ok', 'ok', 'sid-1', 'sid-1'))
            self.assertEqual(len(pages), 1)
            self.assertEqual(pages[0].asked, ['phone?', 'which?'])
            self.assertIn('https://lebtechlb.com/product/1', r1.text)
            self.assertEqual(r1.searches, 0)
            self.assertTrue((Path(tmp) / 'sid-1.json').exists())
            c.finished('sid-1')
            self.assertTrue(pages[0].closed)

    def test_a_restarted_conversation_reopens_from_its_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'sid-1.json').write_text(json.dumps(dict(chat='{}', sid='sid-1')), 'utf-8')
            c, pages = self.chat(tmp, [(dict(error=False), 'More options.')])
            r = c.send(self.arm, 'more?', 'sid-1', None, 600)
            self.assertEqual(r.status, 'ok')
            self.assertEqual(pages[0].snapshot_in, dict(chat='{}', sid='sid-1'))
            self.assertIn('reopened', r.notes[0])

    def test_failures_are_reported_by_the_runners_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, _ = self.chat(tmp, [(dict(reply='hiccup', error=True), 'hiccup'), (dict(error=False), ''),
                                   TimeoutError('slow'), PermissionError('bot check')])
            self.assertEqual([c.send(self.arm, 'x', None, None, 600).status for _ in range(4)],
                             ['error', 'empty', 'timeout', 'setup'])
            c2, pages = self.chat(tmp, [], robots=False)
            self.assertEqual(c2.send(self.arm, 'x', None, None, 600).status, 'setup')
            self.assertEqual(pages, [])

    def test_a_failed_first_message_is_resent_in_the_same_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, pages = self.chat(tmp, [(dict(reply='hiccup', error=True), 'hiccup'), RuntimeError('page'),
                                       (dict(error=False), 'Here you go.')])
            self.assertEqual([c.send(self.arm, 'phone?', None, None, 600).status for _ in range(3)],
                             ['error', 'error', 'ok'])
            self.assertEqual(len(pages), 1)                     # one browser for the whole conversation
            self.assertEqual(pages[0].asked, ['phone?'] * 3)
            c2, pages2 = self.chat(tmp, [(dict(reply='hiccup', error=True), 'hiccup')])
            c2.send(self.arm, 'x', None, None, 600)
            c2.finished(None)                                   # never answered: still closed at the end
            self.assertTrue(pages2[0].closed)

    def test_robots_rules_are_read(self):
        self.assertTrue(allowed(lambda: 'User-Agent: *\nAllow: /\nDisallow: /compare\n'))
        self.assertFalse(allowed(lambda: 'User-Agent: *\nDisallow: /api/\n'))

    def test_the_runner_doesnt_stop_lebtech_for_having_no_web_search(self):
        r = runs.Runner(None, {}, {}, None, None)
        for _ in range(6):
            r.no_search(self.arm, apps.Reply('ok'))
        with self.assertRaises(runs.Stop):
            for _ in range(5):
                r.no_search(apps.ALL['codex_sol'], apps.Reply('ok'))


class CoordinatorTests(unittest.TestCase):
    def args(self, tmp, usd='1'):
        return SimpleNamespace(out=Path(tmp), agentic_usd=Decimal(usd))

    def test_items_run_in_order_with_both_runners_together_and_links_read(self):
        calls = []
        steps = SimpleNamespace(agentic=lambda i, usd: calls.append(('agentic', i, usd)) or 0,
                                others=lambda i: calls.append(('others', i)) or 0,
                                read=lambda: calls.append(('read',)))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(stage1.run(self.args(tmp), steps, ['S01', 'C01'], emit=lambda *a: None), 0)
            self.assertEqual(sorted(calls[:2]), [('agentic', 'S01', Decimal('1')), ('others', 'S01')])
            self.assertEqual(calls[2], ('read',))
            self.assertEqual(calls[-1], ('read',))
            rows = [json.loads(x) for x in (Path(tmp) / 'schedule.jsonl').read_text('utf-8').splitlines()]
            self.assertEqual([(r['item'], r['event']) for r in rows],
                             [('S01', 'start'), ('S01', 'end'), ('C01', 'start'), ('C01', 'end')])

    def test_two_items_at_a_time_use_their_own_workers_and_share_the_budget(self):
        calls, lock = [], __import__('threading').Lock()

        def agentic(i, usd):
            with lock:
                calls.append(('agentic', i, usd))
            return 0

        def others(i, w):
            with lock:
                calls.append(('others', i, w))
            return 0
        steps = SimpleNamespace(agentic=agentic, others=others, read=lambda: calls.append(('read',)))
        with tempfile.TemporaryDirectory() as tmp:
            orig, stage1.START_GAP_S = stage1.START_GAP_S, 0
            try:
                self.assertEqual(stage1.run_parallel(self.args(tmp, '2'), steps, ['S01', 'S02', 'S03'], 2, every=600,
                                                     clock=__import__('time').monotonic, emit=lambda *a: None, gap=0), 0)
            finally:
                stage1.START_GAP_S = orig
            self.assertEqual(sorted(c[1] for c in calls if c[0] == 'others'), ['S01', 'S02', 'S03'])
            self.assertEqual({c[2] for c in calls if c[0] == 'agentic'}, {Decimal('1.00')})   # 2 left, 2 at once
            self.assertTrue({c[2] for c in calls if c[0] == 'others'} <= {0, 1})
            self.assertEqual(calls[-1], ('read',))

    def test_a_stopped_runner_stops_after_its_item(self):
        steps = SimpleNamespace(agentic=lambda i, usd: 0, others=lambda i: 1, read=lambda: None)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(stage1.run(self.args(tmp), steps, ['S01', 'C01'], emit=lambda *a: None), 1)
            rows = (Path(tmp) / 'schedule.jsonl').read_text('utf-8')
            self.assertNotIn('C01', rows)

    def test_the_experiment_budget_is_shared_over_items(self):
        from experiments.agentic import run as runmod
        steps = SimpleNamespace(agentic=lambda i, usd: self.fail('started'), others=lambda i: self.fail('started'),
                                read=lambda: None)
        with tempfile.TemporaryDirectory() as tmp:
            orig = runmod.Store.spent
            runmod.Store.spent = lambda self: Decimal('0.6')
            try:
                (Path(tmp) / 'agentic' / 'S01').mkdir(parents=True)
                (Path(tmp) / 'agentic' / 'S02').mkdir(parents=True)
                self.assertEqual(stage1.run(self.args(tmp), steps, ['C01'], emit=lambda *a: None), 1)
            finally:
                runmod.Store.spent = orig

    def test_status_flags_an_item_whose_arms_were_not_within_the_hour(self):
        with tempfile.TemporaryDirectory() as tmp:
            for arm, sent, replied in (('agentic', '10:00', '10:02'), ('lebtech', '10:00', '11:30')):
                p = Path(tmp) / 'transcripts' / arm / 'S01-1.json'
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(dict(arm=arm, item='S01', turns=[dict(
                    status='ok', sent_at=f'2026-12-05T{sent}:00Z', replied_at=f'2026-12-05T{replied}:00Z')])), 'utf-8')
            lines = stage1.status(Path(tmp))
            self.assertIn('span 1:30:00', lines[0])
            self.assertIn('missing', lines[0])

    def test_a_real_run_needs_live_and_an_outside_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / 'items.json'
            f.write_text(json.dumps(ITEMS), 'utf-8')
            base = ['run', '--items', str(f), '--sha256', '0' * 64, '--catalog-run', 'r', '--agentic-usd', '1',
                    '--work', tmp, '--lebtech-home', tmp, '--codex', 'c', '--codex-home', tmp, '--claude', 'c',
                    '--claude-home', tmp]
            self.assertEqual(stage1.main(base + ['--out', str(Path(tmp) / 'o')]), 1)
            self.assertFalse((Path(tmp) / 'o').exists())
            self.assertEqual(stage1.main(base + ['--out', str(stage1.ROOT / 'var' / 'x'), '--live']), 1)


class Stage2TestTests(unittest.TestCase):
    """The stage 2 test (Amendment 7) on made-up safe flags: no grade file, model or ledger."""

    def flags(self, mine, theirs):
        from eval.agentic_stage1_table import ARMS
        ids = [f'S{n:02d}' for n in range(1, len(mine) + 1)]
        out = {('agentic', i): m for i, m in zip(ids, mine)}
        for arm in ARMS[1:]:
            out.update({(arm, i): t for i, t in zip(ids, theirs)})
        return {i: {} for i in ids}, out

    def test_better_than_needs_holm_and_the_bootstrap_both_ways(self):
        from unittest import mock
        from eval import agentic_stage2_test as st2
        items, flags = self.flags([True] * 30, [True] * 10 + [False] * 20)
        with mock.patch.object(st2, 'safe_flags', return_value=flags):
            res = st2.comparisons([], items, {})
        for way in ('no', 'yes'):
            self.assertTrue(all(r['better'] and (r['b'], r['c'], r['n']) == (20, 0, 30) for r in res[way]))
        items, flags = self.flags([True] * 30, [True] * 27 + [False] * 3)
        with mock.patch.object(st2, 'safe_flags', return_value=flags):
            res = st2.comparisons([], items, {})
        self.assertFalse(any(r['better'] for r in res['no']))   # 3 discordant items: p = 0.25, not enough


if __name__ == '__main__':
    unittest.main()
