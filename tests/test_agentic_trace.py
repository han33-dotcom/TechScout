"""The Agentic engine's trace reader, offline: a made-up transcript, then S06 of stage 2 as committed.

No model, shop or ledger is contacted.
"""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from eval import agentic_trace as tr

ROOT = Path(__file__).resolve().parents[1]
STAGE2 = ROOT / 'acceptance' / 'scout' / 'agentic-experiment' / 'stage-2'


def made_up(tmp: Path) -> Path:
    turn = dict(buyer='Earbuds up to $100?', reply='Checked on the shop pages:\n(1) Buds: USD 90.00', links=[],
                status='ok', sent_at='2026-12-05T10:00:00Z', replied_at='2026-12-05T10:00:40Z', cost_usd='0.05',
                sends=[dict(sent='2026-12-05T10:00:00Z', received=None, status='sending', rounds=None, forced=None),
                       dict(sent='2026-12-05T10:00:10Z', received='2026-12-05T10:00:40Z', status='ok', rounds=2,
                            forced='time')])
    (tmp / 'transcripts' / 'agentic').mkdir(parents=True)
    (tmp / 'transcripts' / 'agentic' / 'S01.json').write_text(json.dumps(dict(
        format=1, arm='agentic', item='S01', run=1, language='en', model='m', effort='medium', turns=[turn]), indent=1),
        encoding='utf-8')
    body = dict(verdict='PARTIAL', goods=[], outcome='not_found', points={}, pick_opened=[],
                wrong=[dict(reply=1, quote='USD 90.00', why='the page says 95')], unsupported=[])
    (tmp / 'grades.json').write_text(json.dumps(dict(rows=[dict(
        arm='agentic', item='S01', run=1, decided_by='agreement', links={'opened': 1},
        final=dict(body, yes=dict(body)), marks={'g1': dict(note='One note.'), 'g2': None})])), encoding='utf-8')
    return tmp


class TraceTests(unittest.TestCase):
    def test_made_up_trace_has_lines_sends_checks_and_grade(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = tr.render(made_up(Path(tmp)), 'agentic', 'S01')
        self.assertIn('TURN 1  buyer at line 11, reply at line 12, status ok', text)
        self.assertIn('-> - (no reply), sending', text)
        self.assertIn('(30.0 s), ok, code checks of the draft: 2, forced: time', text)
        self.assertIn('COST USD 0.05', text)
        self.assertIn('verdict PARTIAL', text)
        self.assertIn('WRONG (reply 1): "USD 90.00" - the page says 95', text)
        self.assertIn('GRADER g1: One note.', text)

    def test_a_missing_transcript_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(tr.main([tmp, 'agentic', 'S99']), 1)

    def test_committed_s06_trace_matches_the_traces_page(self):
        text = tr.render(STAGE2, 'agentic', 'S06')
        self.assertIn('TURN 1  buyer at line 11, reply at line 12, status ok', text)
        self.assertIn('(55.8 s), ok, code checks of the draft: 1, forced: no', text)
        self.assertIn('COST USD 0.0403988', text)
        self.assertIn('verdict FAIL (unverified picks as good: FAIL)', text)
        self.assertIn('condition on page: not stated', text)


if __name__ == '__main__':
    unittest.main()
