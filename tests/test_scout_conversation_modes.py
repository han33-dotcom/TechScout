"""The switchable path for typed messages (#585: "the one-step version is the fallback", design revision rows 1 and 7):
'hybrid' is the default since 3 Dec 2026 (the mixed development conversations; 'steps' stays selectable);
TECHSCOUT_CONVERSATION_TURNS=table keeps the one-step decision table (the
fallback); 'run' first re-checks the spare offers on a reaction the table would answer with a new search. Offline: a
scripted reader, a fake search runner and the synthetic shop of the turn tests."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from app.scout import conversation_recheck as rc
from app.scout.conversation_store import DIR_ENV
from app.scout.conversation_turn import TURNS_ENV, ScoutTurns, turn_mode
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real catalogue cache (#326)
from tests.test_scout_conversation_reader import Scripted, answer, ch
from tests.test_scout_conversation_turn import (EARLIER, NOW, THREE, FakeRunner, conversation, default_shelf,
                                                headphones_under_130, offer)

LIGHTER = answer('feedback', [ch('liked', 'add', 'I like the first', offer='o1'),
                              ch('preferences', 'add', 'but lighter', value_text='lighter')], references=['o1'])


def with_spare():
    """The three shown cards and a fourth one the search opened but did not show (checked for the same need)."""
    offers = {k: dict(v) for k, v in THREE.items()}
    offers['o4'] = dict(number=4, state='earlier', offer=offer(4, 'JBL Live 670NC', '99.00'),
                        read_at='2026-12-02T17:00:00Z', need=rc.need_key(headphones_under_130()))
    return conversation(headphones_under_130(), offers, EARLIER)


def turns(mode):
    runner = FakeRunner()
    shelf = default_shelf()
    return ScoutTurns(reader_provider=Scripted(LIGHTER), runner_factory=lambda: runner, clock=lambda: NOW,
                      shop_access=shelf.access, mode=mode), runner


class SwitchTests(unittest.TestCase):
    def test_the_switch_defaults_to_hybrid_and_the_others_stay_selectable(self):
        # Hybrid is the default since 3 Dec 2026 (the pre-registered mixed development conversations, #585); steps and
        # run stay selectable, and table is the fallback.
        self.assertEqual(turn_mode({}), 'hybrid')
        self.assertEqual(turn_mode({TURNS_ENV: ' RUN '}), 'run')
        self.assertEqual(turn_mode({TURNS_ENV: 'Table'}), 'table')
        self.assertEqual(turn_mode({TURNS_ENV: 'steps'}), 'steps')
        for value in ('', 'off', 'multi', 'tablex'):
            self.assertEqual(turn_mode({TURNS_ENV: value}), 'hybrid')
        with self.assertRaises(ValueError):
            ScoutTurns(reader_provider=None, runner_factory=lambda: None, mode='other')
        self.assertEqual(ScoutTurns(reader_provider=None, runner_factory=lambda: None).mode, 'hybrid')
        self.assertEqual(ScoutTurns(reader_provider=None, runner_factory=lambda: None, mode='table').mode, 'table')

    def test_the_table_searches_on_a_reaction_with_a_new_wish(self):
        t, runner = turns('table')
        p = t.prepare(with_spare(), dict(n=2, text='I like the first but lighter', action=None))
        self.assertEqual((p.lane, p.plan.kind), ('search', 'search'))

    def test_the_run_rechecks_the_spare_offers_first(self):
        t, runner = turns('run')
        p = t.prepare(with_spare(), dict(n=2, text='I like the first but lighter', action=None))
        # #658: one spare card left is not a choice: it searches for more and keeps that card, re-read now.
        self.assertEqual((p.lane, p.plan.kind, p.plan.keep), ('search', 'search', ['o4']))
        self.assertEqual(p.plan.fallback.shown, ['o4'])
        out = p.if_refused.run(lambda e: None, lambda: False)
        self.assertEqual(out['offers']['o4']['state'], 'current')   # re-read in this turn before it is shown
        self.assertEqual((out['searched'], runner.requests), (False, []))
        self.assertEqual(out['brief']['preferences'], ['lighter'])

    def test_the_run_still_searches_when_no_spare_offer_is_left(self):
        t, runner = turns('run')
        p = t.prepare(conversation(headphones_under_130(), THREE, EARLIER),
                      dict(n=2, text='I like the first but lighter', action=None))
        self.assertEqual((p.lane, p.plan.kind), ('search', 'search'))

    def test_the_server_reads_the_switch(self):
        from app.scout.server import create_app
        with TemporaryDirectory() as tmp:
            for value, want in ((None, 'hybrid'), ('steps', 'steps'), ('run', 'run'), ('table', 'table')):
                env = {'TECHSCOUT_ENGINE': 'scout', DIR_ENV: str(Path(tmp) / 'c')}
                if value:
                    env[TURNS_ENV] = value
                with self.subTest(value), mock.patch.dict(os.environ, env):
                    if not value:
                        os.environ.pop(TURNS_ENV, None)
                    app = create_app(budget_factory=None, team_budget_factory=None, agent_factory=lambda: None,
                                     runs_dir=Path(tmp) / 'runs', allowed_hosts=('testserver',), conversations=True,
                                     conversation_reader=Scripted())
                    try:
                        self.assertEqual(app.state.conversations.runner.mode, want)
                    finally:
                        app.state.conversations.close(5)


if __name__ == '__main__':
    unittest.main()
