"""The #382 manual-baseline helper, "known shops" (Amendment 1): seeded order, the habit shop list made
before any request, per-category shops, the 4-minute cap, record checks and A1 captures the blind grader
accepts.

Offline: synthetic requests (gamma.example, made-up "Scout" models) in a temporary folder, scripted
answers, a fake clock and no real timers. The real request files are read only for ids and categories."""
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
FIRST, SECOND = mb.order()[0], mb.order()[1]
REQUESTS = {rid: dict(text=f'Synthetic request {rid}: cheapest new Scout X 128GB?', category='phone')
            for rid in mb.REQUEST_IDS}
REQUESTS[SECOND] = dict(text=f'Synthetic request {SECOND}: Scout Book 14 laptop?', category='laptop')
TEXTS = {rid: r['text'] for rid, r in REQUESTS.items()}

# The shop list: phones, laptops, tablets, monitors, headphones and earbuds; then "save".
SHOP_LIST = ['Gamma Store, Delta Mobile, gamma store', 'Epsilon PC', 'Gamma Store', 'Epsilon PC', 'Zeta Audio', 'y']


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


def run(out, answers, clock):
    feed = iter(answers)
    asked, said = [], []

    def ask(prompt):
        asked.append(prompt)
        return next(feed)
    code = mb.Session(out, REQUESTS, ask=ask, now=clock, say=said.append, timer=FakeTimer).next()
    return code, said, asked


OFFER = [
    '',                                    # show the request
    '',                                    # stop
    'y', 'n',                              # checked Gamma Store, not Delta Mobile
    '3',                                   # pages opened
    'https://gamma.example/search?q=scout', '',
    'o', '1',
    'https://gamma.example/p/scout-x-128',
    'Scout X 128GB Black', '1,299.00', 'usd', 'In stock', 'not stated',
    'Cheapest of my usual shops.', 'y',
    'Instagram page had the same price.',
]


class OrderTest(unittest.TestCase):
    def test_order_is_fixed_and_complete(self):
        self.assertEqual(mb.order(), ['H20', 'H07', 'H18', 'H04', 'H14', 'H17', 'H15', 'H12', 'H03', 'H16',
                                      'H10', 'H06', 'H01', 'H13', 'H19', 'H08', 'H11', 'H05', 'H09', 'H02'])

    def test_request_files_give_text_and_a_listed_category(self):
        requests = mb.load_requests()
        self.assertEqual(list(requests), list(mb.REQUEST_IDS))
        for r in requests.values():
            self.assertEqual(set(r), {'text', 'category'})
            self.assertIn(r['category'], mb.CATEGORIES)

    def test_reads_only_the_request_files(self):
        self.assertTrue(all(f.endswith(('holdout-10.json', 'holdout-10b.json')) for f in mb.REQUEST_FILES))
        source = (ROOT / 'eval' / 'manual_baseline.py').read_text(encoding='utf-8')
        for forbidden in ('expectations.json', 'var/scout-eval', 'eval-289/runs', 'grades.json', 'competitors/'):
            self.assertNotIn(forbidden, source)


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / 'manual'
        FakeTimer.started = []

    def tearDown(self):
        self.tmp.cleanup()

    def test_shop_list_comes_first_and_offer_is_saved(self):
        code, said, asked = run(self.out, SHOP_LIST + OFFER,
                                Clock(T0 - timedelta(minutes=1), T0, T0 + timedelta(minutes=2, seconds=30)))
        self.assertEqual(code, 0, said)
        log = mb.read_log(self.out)
        self.assertEqual([e['event'] for e in log], ['shop_list', 'start', 'record'])
        self.assertEqual(log[0]['shops']['phone'], ['Gamma Store', 'Delta Mobile'])   # repeat dropped
        self.assertEqual(log[0]['listed_at'], '2026-12-01T06:59:00Z')
        # no request text before the list was saved
        list_done = next(i for i, s in enumerate(said) if s.startswith('Shop list version 1 saved'))
        self.assertFalse(any(TEXTS[FIRST] in s for s in said[:list_done]))
        self.assertIn(TEXTS[FIRST], said)
        self.assertNotIn(TEXTS[SECOND], said)
        self.assertIn('Check only: Gamma Store, Delta Mobile (about 1 minute each).', said)
        self.assertEqual([t.delay for t in FakeTimer.started], [60, 120, 180, 240])
        self.assertTrue(all(t.cancelled for t in FakeTimer.started))
        rec = log[2]
        self.assertEqual((rec['category'], rec['shop_list_version'], rec['shops_checked']), ('phone', 1, ['Gamma Store']))
        self.assertEqual(rec['minutes_used'], '2.50')
        self.assertFalse(rec['over_budget'])
        self.assertEqual(rec['offer']['shop'], 'Gamma Store')
        capture = json.loads(mb.capture_path(self.out, FIRST).read_text(encoding='utf-8'))
        self.assertEqual(capture['system'], 'manual-search')
        self.assertEqual(capture['offers'][0]['price'], '1299.00')
        self.assertNotIn('Instagram', capture['reply_text'])
        self.assertEqual(mb.validate_folder(self.out, {rid: r['category'] for rid, r in REQUESTS.items()}), [])
        answers = gb.load_captures([mb.capture_path(self.out, FIRST)], TEXTS)
        text = gb.render(answers[0], 'X1')
        self.assertNotIn('manual-search', text)
        self.assertIn('1299.00', text)

    def test_second_request_uses_its_category_and_the_list_is_not_asked_again(self):
        run(self.out, SHOP_LIST + OFFER, Clock(T0, T0, T0 + timedelta(minutes=2)))
        code, said, asked = run(self.out, ['', '', 'y', '1', '', 'n', 'Epsilon PC does not list it.', ''],
                                Clock(T0 + timedelta(minutes=10), T0 + timedelta(minutes=14, seconds=30)))
        self.assertEqual(code, 0, said)
        self.assertFalse(any(a.startswith('Shops for') for a in asked))
        self.assertIn('Check only: Epsilon PC (about 1 minute each).', said)
        rec = [e for e in mb.read_log(self.out) if e['event'] == 'record'][1]
        self.assertEqual((rec['request_id'], rec['category'], rec['outcome']), (SECOND, 'laptop', 'none'))
        self.assertTrue(rec['over_budget'])
        self.assertEqual(mb.validate_folder(self.out, {rid: r['category'] for rid, r in REQUESTS.items()}), [])

    def test_list_can_be_reentered_before_saving(self):
        answers = ['A', 'B', 'C', 'D', 'E', 'n'] + SHOP_LIST + OFFER
        code, said, _ = run(self.out, answers, Clock(T0, T0, T0 + timedelta(minutes=1)))
        self.assertEqual(code, 0, said)
        lists = [e for e in mb.read_log(self.out) if e['event'] == 'shop_list']
        self.assertEqual(len(lists), 1)
        self.assertEqual(lists[0]['shops']['laptop'], ['Epsilon PC'])

    def test_amendment_applies_only_to_later_requests(self):
        run(self.out, SHOP_LIST + OFFER, Clock(T0, T0, T0 + timedelta(minutes=2)))
        feed = iter(['Gamma Store, Theta Phones', 'Epsilon PC, Iota', 'Gamma Store', 'Epsilon PC', 'Zeta Audio', 'y'])
        said = []
        mb.Session(self.out, REQUESTS, ask=lambda p: next(feed), now=lambda: T0 + timedelta(minutes=5),
                   say=said.append, timer=FakeTimer).make_shop_list(reason='Forgot Iota for laptops.')
        code, said, _ = run(self.out, ['', '', 'n', 'y', '1', '', 'n', 'Not listed at either shop.', ''],
                            Clock(T0 + timedelta(minutes=10), T0 + timedelta(minutes=12)))
        self.assertEqual(code, 0, said)
        log = mb.read_log(self.out)
        self.assertEqual([e['version'] for e in log if e['event'] == 'shop_list'], [1, 2])
        self.assertEqual(log[0]['shops']['phone'], ['Gamma Store', 'Delta Mobile'])     # version 1 unchanged
        rec = [e for e in log if e['event'] == 'record'][1]
        self.assertEqual((rec['shop_list_version'], rec['shops_checked']), (2, ['Iota']))
        self.assertEqual(mb.validate_folder(self.out, {rid: r['category'] for rid, r in REQUESTS.items()}), [])

    def test_amend_shops_needs_a_reason_and_an_existing_list(self):
        self.assertEqual(mb.main(['amend-shops', '--out', str(self.out)]), 2)
        self.assertEqual(mb.main(['amend-shops', '--reason', 'x', '--out', str(self.out)]), 2)
        self.assertFalse((self.out / mb.LOG_NAME).exists())

    def test_interrupted_request_is_not_shown_again_with_a_new_timer(self):
        run(self.out, SHOP_LIST + OFFER, Clock(T0, T0, T0 + timedelta(minutes=2)))
        mb.append_log(self.out, dict(event='start', request_id=SECOND, position=2, shop_list_version=1,
                                     started_at=mb.iso(T0 + timedelta(minutes=5))))
        FakeTimer.started = []
        code, said, asked = run(self.out, ['y', '0', '', 'q', 'Which screen size do you need?', ''],
                                Clock(T0 + timedelta(minutes=8)))
        self.assertEqual(code, 0, said)
        self.assertEqual(FakeTimer.started, [])
        self.assertFalse(any('start the timer' in a for a in asked))
        rec = [e for e in mb.read_log(self.out) if e['event'] == 'record'][1]
        self.assertTrue(rec['interrupted'])
        self.assertEqual(mb.validate_folder(self.out, {rid: r['category'] for rid, r in REQUESTS.items()}), [])

    def test_bad_answers_are_asked_again(self):
        answers = SHOP_LIST + ['', '', 'maybe', 'y', 'n', 'three', '2', 'not a url', '', 'x', 'o', '5', '1',
                               'gamma.example', 'https://gamma.example/p/1', 'Scout X', '0', 'free', '1299',
                               'EUR', 'USD', '', 'In stock', 'not stated', '[note] cheapest', 'cheapest', 'maybe',
                               'u', '']
        code, said, _ = run(self.out, answers, Clock(T0, T0, T0 + timedelta(minutes=3)))
        self.assertEqual(code, 0, said)
        self.assertEqual(len([s for s in said if s.startswith('  not accepted')]), 12)
        rec = [e for e in mb.read_log(self.out) if e['event'] == 'record'][0]
        self.assertEqual((rec['offer']['currency'], rec['offer']['lebanese_shop'], rec['pages_visited']),
                         ('USD', None, 2))


class RecordTest(unittest.TestCase):
    LISTS = {1: dict(event='shop_list', version=1, listed_at='2026-12-01T06:50:00Z', reason=None,
                     shops=dict(phone=['Gamma Store', 'Delta Mobile'], laptop=['Epsilon PC'], tablet=['Gamma Store'],
                                monitor=['Epsilon PC'], audio=['Zeta Audio']))}

    def record(self, **changes):
        base = dict(event='record', request_id=FIRST, position=1, category='phone', shop_list_version=1,
                    started_at='2026-12-01T07:00:00Z', ended_at='2026-12-01T07:03:00Z', minutes_used='3.00',
                    over_budget=False, interrupted=False, hours_after_runs_started='17.1', within_window=True,
                    shops_checked=['Gamma Store', 'Delta Mobile'], pages_visited=4,
                    shop_urls=['https://gamma.example/p/1'], outcome='offer',
                    offer=dict(shop='Gamma Store', title='Scout X', url='https://gamma.example/p/1', price='799',
                               currency='USD', stock='In stock', condition='Brand new', why='Cheapest found',
                               lebanese_shop=True),
                    reason=None, question=None, notes='')
        base.update(changes)
        return base

    def test_complete_record_passes(self):
        self.assertEqual(mb.validate_record(self.record(), self.LISTS, {FIRST: 'phone'}), [])

    def test_incomplete_or_off_list_records_are_rejected(self):
        offer = self.record()['offer']
        cases = {
            'missing key': {k: v for k, v in self.record().items() if k != 'notes'},
            'zero price': self.record(offer=dict(offer, price='0')),
            'float price': self.record(offer=dict(offer, price=799.0)),
            'no currency': self.record(offer=dict(offer, currency=None)),
            'empty condition': self.record(offer=dict(offer, condition='')),
            'none without reason': self.record(outcome='none', offer=None, reason=''),
            'wrong minutes': self.record(minutes_used='5.00'),
            'over the cap not flagged': self.record(ended_at='2026-12-01T07:04:01Z', minutes_used='4.02'),
            'local time': self.record(ended_at='2026-12-01T09:03:00+02:00'),
            'wrong position': self.record(position=2),
            'unlisted shop checked': self.record(shops_checked=['Gamma Store', 'Google']),
            'offer from a shop not checked': self.record(shops_checked=['Delta Mobile']),
            'wrong category': self.record(category='laptop', shops_checked=['Epsilon PC'],
                                          offer=dict(offer, shop='Epsilon PC')),
            'no such list': self.record(shop_list_version=2),
            'started before the list': self.record(started_at='2026-12-01T06:40:00Z', minutes_used='23.00',
                                                   over_budget=True),
        }
        for name, rec in cases.items():
            with self.subTest(name):
                self.assertNotEqual(mb.validate_record(rec, self.LISTS, {FIRST: 'phone'}), [])

    def test_shop_list_checks(self):
        good = self.LISTS[1]
        self.assertEqual(mb.validate_shop_list(good, 1), [])
        self.assertNotEqual(mb.validate_shop_list(dict(good, shops=dict(good['shops'], audio=[])), 1), [])
        self.assertNotEqual(mb.validate_shop_list(dict(good, version=2), 2), [])          # amendment without reason
        self.assertEqual(mb.validate_shop_list(dict(good, version=2, reason='Forgot one.'), 2), [])
        missing = dict(good, shops={k: v for k, v in good['shops'].items() if k != 'audio'})
        self.assertNotEqual(mb.validate_shop_list(missing, 1), [])


if __name__ == '__main__':
    unittest.main()
