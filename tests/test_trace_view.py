"""Trace viewer and checker replay for issue #387. Offline: synthetic records and shops, no keys, no model."""
import gzip
import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from eval import replay_387, trace_view

FIXTURES = Path(__file__).parent / 'fixtures'


def usage(usd, tin, tout, billing='known'):
    return dict(actual_usd=usd, reserved_usd='0.05', billing=billing, actual_model='test/model',
                tokens=dict(input_tokens=tin, output_tokens=tout, total_tokens=tin + tout))


OBS = [dict(obs='P1', kind='product', url='https://alpha.example/products/ch520', shop_id='alpha',
            observed_at='2026-11-28T10:00:05+00:00', sha256='a' * 64,
            product=dict(shop='Alpha Shop', shop_id='alpha', title='Sony WH-CH520 Wireless Headphones',
                         url='https://alpha.example/products/ch520', vendor='Sony', condition='NewCondition',
                         source='schema_org_jsonld', description='Brand new, sealed. Bluetooth 5.2.',
                         variants=[dict(variant_id='11', title='Black', options={}, price='42.00', currency='USD',
                                        available=True, stock_text='InStock', sku='11', condition='NewCondition')])),
       dict(obs='T1', kind='page', url='https://beta.example/pages/shipping', shop_id='beta',
            observed_at='2026-11-28T10:00:06+00:00', sha256='b' * 64, excerpt='Delivery in 2 days', quoted=[])]

OFFER = dict(tier='best', shop='Alpha Shop', shop_id='alpha', title='Sony WH-CH520 Wireless Headphones', variant='Black',
             url='https://alpha.example/products/ch520', price='42.00', currency='USD', in_stock=True, condition='new',
             identity='exact', complete=True, gaps=[], downgrades=[],
             requirements=[dict(requirement='Bluetooth', status='met', quote='Bluetooth 5.2.', obs='P1')],
             evidence=[dict(obs='P1', url='https://alpha.example/products/ch520',
                            read='https://alpha.example/products/ch520.js', source='schema_org_jsonld',
                            observed_at='2026-11-28T10:00:05+00:00', sha256='a' * 64)])

RECORD_A = dict(
    run_id='scout-t01-a', request=dict(id='T01', text='New black Sony WH-CH520 under $60', category='audio'),
    status='offers', message='Alpha Shop has the Sony WH-CH520 in black, new, for USD 42.00.', question=None,
    offers=[OFFER], proposed=[dict(obs='P1', variant_id='11', identity='exact', identity_reason='same model',
                                   condition='new', condition_quote='Brand new', requirements=[])],
    turns=[dict(turn=1, at_s=3.0, notes='Search the shops.', calls=[dict(tool='search', query='Sony WH-CH520')]),
           dict(turn=2, at_s=9.5, notes='Open the cheapest listing.',
                calls=[dict(tool='open', url='https://alpha.example/products/ch520'),
                       dict(tool='open', url='https://beta.example/products/ch520')]),
           dict(turn=3, at_s=14.0, finished=True, calls=[])],
    tool_calls=[dict(tool='search', ms=2100, ok=True, error=None), dict(tool='open', ms=0, ok=False, error='ROBOTS'),
                dict(tool='open', ms=640, ok=True, error=None)],
    model_calls=[dict(turn=1, attempt=1, status='completed', ms=2900, usage=usage('0.0040', 1200, 90)),
                 dict(turn=2, attempt=1, status='completed', ms=3100, usage=usage('0.0090', 2400, 120)),
                 dict(turn=3, attempt=1, status='completed', ms=4000, usage=usage(None, 3000, 300, billing='unknown'))],
    retailer_requests=7, seconds=14.0, spend=dict(settled_usd='0.0130', uncertain_usd='0.0100'), fallback=False,
    warnings=[], prompt_version='scout-2', observations=OBS,
    searches=[dict(query='Sony WH-CH520', seconds=2.1, shops_asked=3, shops_answered=2, failed={'gamma': 'NO_INDEX'},
                   top=[dict(shop='alpha', title='Sony WH-CH520', price='42.00', url='https://alpha.example/products/ch520')])],
    arm='A', scope='listed')

RECORD_B = dict(
    RECORD_A, run_id='scout-t01-b', arm='B',
    turns=[dict(stage='plan', at_s=2.0, status='search', kind='exact', queries=['Sony WH-CH520'], requirements=['Bluetooth']),
           dict(stage='search', at_s=4.0, queries=1, leads=5, slowest_s=1.2, late_queries=0, shops_answered=2,
                shops_with_leads=2),
           dict(stage='open', at_s=6.0, asked=2, opened=1, slowed_then_retried=0, unreadable=['beta.example: RATE_LIMITED'],
                late=0),
           dict(stage='verify', at_s=9.0, listings=1, calls=1, judged=1, stray=0)],
    model_calls=[dict(role='planner', status='completed', ms=1500, at_s=0.5, attempt=1, usage=usage('0.0020', 800, 60)),
                 dict(role='verifier', status='completed', ms=2500, at_s=6.1, attempt=1, usage=usage('0.0030', 900, 80))])


def write_runs(directory: Path, *records) -> Path:
    path = directory / 'runs.jsonl.gz'
    with gzip.open(path, 'wt', encoding='utf-8') as fh:
        for rec in records:
            fh.write(json.dumps(dict(model='test', arm=rec['arm'], id='T01', record=rec)) + '\n')
    return path


class TraceViewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.runs = write_runs(Path(self.tmp.name), RECORD_A, RECORD_B)

    def tearDown(self):
        self.tmp.cleanup()

    def render(self, arm):
        return trace_view.render(trace_view.load_record(self.runs, arm, 't01'))

    def test_design_a_timeline_has_request_model_and_tool_calls_and_final_answer(self):
        text = self.render('A')
        order = ['1. REQUEST', '"New black Sony WH-CH520 under $60"', '2. TIMELINE', 'TURN 1',
                 'MODEL  turn 1: completed, 2900 ms, in 1200 / out 90 tokens, USD 0.0040',
                 'TOOL   1. search Sony WH-CH520', 'TURN 2', 'TOOL   1. open https://alpha.example/products/ch520',
                 'open ROBOTS 0 ms; open ok 640 ms', '3. OBSERVATIONS', '[P1] product from alpha at 2026-11-28T10:00:05+00:00',
                 'variant 11: USD 42.00, in stock', '4a. MODEL PROPOSED', '4b. CODE CHECKER DECIDED',
                 'BEST         Alpha Shop: USD 42.00', '-> VERIFIED (complete)', 'rests on P1: schema_org_jsonld',
                 'requirement "Bluetooth" met: quote "Bluetooth 5.2." in P1', '5. FINAL ANSWER',
                 '| Alpha Shop has the Sony WH-CH520 in black, new, for USD 42.00.', '6. TOTALS']
        position = 0
        for needle in order:
            found = text.find(needle, position)
            self.assertGreaterEqual(found, 0, f'{needle!r} missing or out of order')
            position = found

    def test_unknown_billing_is_never_shown_as_zero(self):
        text = self.render('A')
        self.assertIn('USD unknown (unknown)', text)
        self.assertIn('USD 0.0130 from calls with known billing (1 calls with billing not known: not counted as zero)', text)
        self.assertIn('uncertain USD 0.0100', text)

    def test_design_b_stages_and_model_calls_are_ordered_by_time(self):
        text = self.render('B')
        planner, plan = text.index('MODEL  planner'), text.index('PLAN   kind=exact')
        opened, verifier = text.index('OPEN   asked 2, opened 1'), text.index('MODEL  verifier')
        self.assertLess(planner, plan)
        self.assertLess(opened, verifier)
        self.assertIn('not read: beta.example: RATE_LIMITED', text)
        self.assertIn('the record keeps no URL per outcome', text)

    def test_cli_prints_the_trace_and_reports_a_missing_record(self):
        out = StringIO()
        with mock.patch('sys.stdout', out):
            self.assertEqual(trace_view.main([str(self.runs), 'B', 'T01']), 0)
        self.assertIn('RUN scout-t01-b', out.getvalue())
        err = StringIO()
        with mock.patch('sys.stderr', err):
            self.assertEqual(trace_view.main([str(self.runs), 'C', 'T01']), 1)
        self.assertIn('no record for design C', err.getvalue())


class CheckerReplayTests(unittest.TestCase):
    """The #272 placeholder prices, replayed through today's checker from fixtures built from the run records."""

    def replay(self, name):
        fixture = json.loads((FIXTURES / 'replay_387' / name).read_text(encoding='utf-8'))
        return fixture, replay_387.replay(fixture, replay_387.ROOT)

    def test_the_5_19_laptop_is_read_as_recorded_and_no_longer_verified(self):
        fixture, result = self.replay('sol62-B-E09.json')
        self.assertIn('IT Promax USD 5.19', result['recorded_verified'])
        itpromax = next(p for p in result['pages_read'] if p['recorded_obs'] == 'P3')
        self.assertEqual(itpromax['price'], ['5.19'])          # the synthetic shop serves the recorded data
        self.assertTrue(itpromax['url'].startswith('https://itpromax.replay.test/'))
        offer = next(o for o in result['offers'] if o['price'] == '5.19')
        self.assertFalse(offer['complete'])
        self.assertTrue(any('not a believable price' in g for g in offer['gaps']))
        self.assertEqual(result['verified'], ['Martix Stores USD 1200.00'])

    def test_the_20_dollar_buds3_pro_is_no_longer_verified(self):
        _, result = self.replay('sol62-B-E18.json')
        self.assertIn('Martix Stores USD 20.00', result['recorded_verified'])
        offer = next(o for o in result['offers'] if o['price'] == '20.00')
        self.assertFalse(offer['complete'])
        self.assertEqual(sorted(result['verified']), ['ITWorks Lebanon USD 137.20', 'KAYSTORE USD 131.00'])
        self.assertEqual(result['claims_not_checked'], ['P6: judged a different product'])

    def test_fixture_is_rebuilt_identically_from_the_committed_run_record(self):
        runs = replay_387.ROOT / 'acceptance' / 'scout' / 'eval-20' / 'runs' / 'sol62.jsonl.gz'
        built = replay_387.build_fixture(runs, 'B', 'E09')
        committed = json.loads((FIXTURES / 'replay_387' / 'sol62-B-E09.json').read_text(encoding='utf-8'))
        self.assertEqual(built, committed)


if __name__ == '__main__':
    unittest.main()
