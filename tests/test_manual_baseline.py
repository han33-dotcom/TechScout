"""The #382 manual-search helper: seeded order, record checks, A1 captures the blind grader accepts.

Offline: a synthetic request file in a temporary folder (gamma.example, made-up "Scout" models), scripted
answers, a fake clock and no real timers. The real request files are read only for their ids."""
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('manual_baseline', ROOT / 'eval' / 'manual_baseline.py')
mb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mb)
_gspec = importlib.util.spec_from_file_location('grade_blind', ROOT / 'eval' / 'grade_blind.py')
gb = importlib.util.module_from_spec(_gspec)
sys.modules.setdefault('grade_blind', gb)
_gspec.loader.exec_module(gb)

T0 = datetime(2026, 12, 1, 7, 0, tzinfo=timezone.utc)
TEXTS = {rid: f'Synthetic request {rid}: cheapest new Scout X 128GB?' for rid in mb.REQUEST_IDS}


class FakeTimer:
    started = []

    def __init__(self, delay, fn, args=()):
        self.delay, self.fn, self.args, self.daemon, self.cancelled = delay, fn, args, False, False

    def start(self):
        FakeTimer.started.append(self)

    def cancel(self):
        self.cancelled = True


class Clock:
    def __init__(self, *times):
        self.times = list(times)

    def __call__(self):
        return self.times.pop(0) if len(self.times) > 1 else self.times[0]


def scripted(answers):
    feed = iter(answers)
    asked = []

    def ask(prompt):
        asked.append(prompt)
        return next(feed)
    return ask, asked


OFFER_ANSWERS = [
    '',                                   # show the request
    '',                                   # stop
    '7',                                  # pages visited
    'https://delta.example/scout-x', '',  # shops checked
    'o',
    'https://gamma.example/p/scout-x-128',
    'Gamma Store', 'Scout X 128GB Black', '1,299.00', 'usd', 'In stock', 'not stated',
    'Cheapest of three Lebanese shops listing it new or unstated.', 'y',
    'Instagram page had the same price.',
]


def run_one(out, answers, clock):
    ask, asked = scripted(answers)
    said = []
    code = mb.Session(out, TEXTS, ask=ask, now=clock, say=said.append, timer=FakeTimer).next()
    return code, said, asked


class OrderTest(unittest.TestCase):
    def test_order_is_fixed_and_complete(self):
        self.assertEqual(mb.order(), ['H20', 'H07', 'H18', 'H04', 'H14', 'H17', 'H15', 'H12', 'H03', 'H16',
                                      'H10', 'H06', 'H01', 'H13', 'H19', 'H08', 'H11', 'H05', 'H09', 'H02'])
        self.assertEqual(sorted(mb.order()), list(mb.REQUEST_IDS))

    def test_request_files_give_text_only(self):
        texts = mb.load_requests()
        self.assertEqual(list(texts), list(mb.REQUEST_IDS))
        self.assertTrue(all(isinstance(t, str) and t for t in texts.values()))

    def test_reads_only_the_request_files(self):
        self.assertTrue(all(f.endswith(('holdout-10.json', 'holdout-10b.json')) for f in mb.REQUEST_FILES))
        source = (ROOT / 'eval' / 'manual_baseline.py').read_text(encoding='utf-8')
        for forbidden in ('expectations.json', 'var/scout-eval', 'eval-289/runs', 'grades.json'):
            self.assertNotIn(forbidden, source)


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / 'manual'
        FakeTimer.started = []

    def tearDown(self):
        self.tmp.cleanup()

    def test_offer_is_saved_as_a_valid_capture(self):
        code, said, _ = run_one(self.out, OFFER_ANSWERS, Clock(T0, T0 + timedelta(minutes=8, seconds=30)))
        self.assertEqual(code, 0, said)
        first = mb.order()[0]
        self.assertIn(TEXTS[first], said)
        self.assertNotIn(TEXTS[mb.order()[1]], said)       # only the current request is shown
        self.assertEqual([t.delay for t in FakeTimer.started], [300, 540, 600])
        self.assertTrue(all(t.cancelled for t in FakeTimer.started))
        capture = json.loads(mb.capture_path(self.out, first).read_text(encoding='utf-8'))
        self.assertEqual(capture['system'], 'manual-search')
        self.assertEqual(capture['offers'][0]['price'], '1299.00')
        self.assertEqual(capture['offers'][0]['condition_claim'], 'not stated')
        self.assertEqual(capture['links'], ['https://gamma.example/p/scout-x-128'])
        self.assertNotIn('Instagram', capture['reply_text'])  # notes stay in the run log
        rec = [e for e in mb.read_log(self.out) if e['event'] == 'record'][0]
        self.assertEqual(rec['minutes_used'], '8.50')
        self.assertFalse(rec['over_budget'])
        self.assertEqual(rec['pages_visited'], 7)
        self.assertEqual(rec['shop_urls'], ['https://delta.example/scout-x', 'https://gamma.example/p/scout-x-128'])
        self.assertEqual(rec['hours_after_runs_started'], '17.1')
        self.assertTrue(rec['within_window'])
        self.assertEqual(mb.validate_folder(self.out), [])
        # the blind grader loads it like a competitor capture, and the dossier does not name the arm
        answers = gb.load_captures([mb.capture_path(self.out, first)], TEXTS)
        text = gb.render(answers[0], 'X1')
        self.assertNotIn('manual-search', text)
        self.assertIn('1299.00', text)

    def test_next_moves_to_the_second_request(self):
        run_one(self.out, OFFER_ANSWERS, Clock(T0, T0 + timedelta(minutes=5)))
        code, said, _ = run_one(self.out, ['', '', '3', '', 'n', 'No Lebanese shop lists it new.', ''],
                                Clock(T0 + timedelta(minutes=20), T0 + timedelta(minutes=31)))
        self.assertEqual(code, 0, said)
        second = mb.order()[1]
        self.assertIn(TEXTS[second], said)
        rec = [e for e in mb.read_log(self.out) if e['event'] == 'record'][1]
        self.assertEqual((rec['request_id'], rec['position'], rec['outcome']), (second, 2, 'none'))
        self.assertTrue(rec['over_budget'])
        capture = json.loads(mb.capture_path(self.out, second).read_text(encoding='utf-8'))
        self.assertEqual(capture['offers'], [])
        self.assertTrue(capture['reply_text'].startswith('No suitable offer found.'))
        self.assertEqual(mb.validate_folder(self.out), [])

    def test_bad_answers_are_asked_again(self):
        answers = ['', '', 'seven', '7', 'not a url', '', 'x', 'o', 'gamma.example', 'https://gamma.example/p/1',
                   'Gamma Store', 'Scout X', '0', 'free', '1299', 'EUR', 'USD', '', 'In stock', 'not stated',
                   '[note] cheapest', 'cheapest', 'maybe', 'u', '']
        code, said, _ = run_one(self.out, answers, Clock(T0, T0 + timedelta(minutes=4)))
        self.assertEqual(code, 0, said)
        rejected = [s for s in said if s.startswith('  not accepted')]
        self.assertEqual(len(rejected), 10)
        rec = [e for e in mb.read_log(self.out) if e['event'] == 'record'][0]
        self.assertEqual(rec['offer']['currency'], 'USD')
        self.assertIsNone(rec['offer']['lebanese_shop'])
        self.assertEqual(rec['pages_visited'], 7)

    def test_interrupted_request_is_not_shown_twice_with_a_new_timer(self):
        first = mb.order()[0]
        mb.append_log(self.out, dict(event='start', request_id=first, position=1, started_at=mb.iso(T0)))
        code, said, asked = run_one(self.out, ['2', '', 'q', 'Which storage size do you need?', ''],
                                    Clock(T0 + timedelta(minutes=6)))
        self.assertEqual(code, 0, said)
        self.assertEqual(FakeTimer.started, [])
        self.assertFalse(any('start the 10:00 timer' in a for a in asked))
        rec = [e for e in mb.read_log(self.out) if e['event'] == 'record'][0]
        self.assertTrue(rec['interrupted'])
        self.assertEqual(rec['started_at'], mb.iso(T0))
        self.assertEqual(mb.validate_folder(self.out), [])


class RecordTest(unittest.TestCase):
    def record(self, **changes):
        rid = mb.order()[0]
        base = dict(event='record', request_id=rid, position=1, started_at='2026-12-01T07:00:00Z',
                    ended_at='2026-12-01T07:09:00Z', minutes_used='9.00', over_budget=False, interrupted=False,
                    hours_after_runs_started='17.2', within_window=True, pages_visited=4,
                    shop_urls=['https://gamma.example/p/1'], outcome='offer',
                    offer=dict(shop='Gamma Store', title='Scout X', url='https://gamma.example/p/1', price='799',
                               currency='USD', stock='In stock', condition='Brand new', why='Cheapest found',
                               lebanese_shop=True),
                    reason=None, question=None, notes='')
        base.update(changes)
        return base

    def test_complete_record_passes(self):
        self.assertEqual(mb.validate_record(self.record()), [])

    def test_incomplete_records_are_rejected(self):
        offer = self.record()['offer']
        cases = {
            'missing key': {k: v for k, v in self.record().items() if k != 'notes'},
            'zero price': self.record(offer=dict(offer, price='0')),
            'float price': self.record(offer=dict(offer, price=799.0)),
            'no currency': self.record(offer=dict(offer, currency=None)),
            'empty condition': self.record(offer=dict(offer, condition='')),
            'empty stock': self.record(offer=dict(offer, stock=' ')),
            'none without reason': self.record(outcome='none', offer=None, reason=''),
            'wrong minutes': self.record(minutes_used='5.00'),
            'local time': self.record(ended_at='2026-12-01T09:09:00+02:00'),
            'wrong position': self.record(position=2),
            'offer not among urls': self.record(shop_urls=['https://delta.example/x']),
        }
        for name, rec in cases.items():
            with self.subTest(name):
                self.assertNotEqual(mb.validate_record(rec), [])

    def test_window_flag_follows_the_48_hours(self):
        late = self.record(ended_at='2026-12-02T14:00:01Z', started_at='2026-12-02T13:55:00Z',
                           minutes_used='5.02', hours_after_runs_started='48.0', within_window=False)
        self.assertEqual(mb.validate_record(late), [])


if __name__ == '__main__':
    unittest.main()
