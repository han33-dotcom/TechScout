"""Offline tests for the rules-only baseline (#383). Synthetic shops only; no network, no model."""
from __future__ import annotations

from decimal import Decimal
import importlib.util
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('rules_baseline', ROOT / 'eval' / 'rules_baseline.py')
rb = importlib.util.module_from_spec(_spec)
sys.modules['rules_baseline'] = rb   # dataclasses look their module up while the class is built
_spec.loader.exec_module(rb)


def row(shop_id, title, price, *, currency='USD', available=True, condition=None, variants=(), vendor=None,
        slug=None):
    slug = slug or title.lower().replace(' ', '-')
    return dict(shop_id=shop_id, shop_name=f'{shop_id.title()} Electronics', platform='shopify', title=title,
                url=f'https://{shop_id}.example.lb/products/{slug}', vendor=vendor, product_type=None, tags=[],
                variant_titles=list(variants), skus=[], price_min=price, available=available, currency=currency,
                price=price, condition=condition, source='page', read_at=None, page_sha256=None, lastmod=None)


SHOPS = {
    'alpha': [
        row('alpha', 'Samsung Galaxy S24 256GB Onyx Black', '799.00'),
        row('alpha', 'Samsung Galaxy S24 FE 256GB Graphite', '549.00'),
        row('alpha', 'Apple iPhone 15 128GB Black', '719.00'),
        row('alpha', 'Sony WH-1000XM5 Wireless Headphones', '329.00'),
        row('alpha', 'Lenovo IdeaPad Slim 3 Laptop 15.6"', '459.00'),
    ],
    'beta': [
        row('beta', 'Samsung Galaxy S24 256GB Marble Grey', '779.00'),
        row('beta', 'Apple iPhone 15 128GB Blue', '699.00', available=False),
        row('beta', 'Apple iPhone 15 128GB Pink (Refurbished)', '520.00'),
        row('beta', 'Apple iPhone 15 128GB Green', None),
        row('beta', 'Sony WH-1000XM5 Headphones Silver', '345.00'),
        row('beta', 'HP 15 Laptop Core i5', '0'),
    ],
}


class SnapshotCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name) / 'catalog'
        self.folder.mkdir()
        for shop_id, rows in SHOPS.items():
            (self.folder / f'{shop_id}.json').write_text(json.dumps(dict(fetched_at='2026-11-30T08:00:00Z', rows=rows)),
                                                         encoding='utf-8')
        (self.folder / '_snapshot.json').write_text(json.dumps(dict(run_id='run-test-1', shops={})), encoding='utf-8')
        self.snapshot = rb.load_snapshot(self.folder)

    def tearDown(self):
        self.tmp.cleanup()

    def answer(self, text, rid='T01'):
        choice = rb.choose(rid, text, self.snapshot.listings)
        capture = rb.to_capture(choice, '2026-11-30T10:00:00Z')
        self.assertEqual(rb.validate(capture), [])
        return choice, capture


class RulesBaselineTest(SnapshotCase):
    def test_snapshot_reads_rows_and_run_id(self):
        self.assertEqual(self.snapshot.run_id, 'run-test-1')
        self.assertEqual(len(self.snapshot.listings), 11)
        self.assertIn('_snapshot.json', self.snapshot.files)

    def test_exact_model_hit_is_the_cheapest_matching_listing(self):
        choice, capture = self.answer('Sony WH-1000XM5 headphones, cheapest in Lebanon?')
        self.assertEqual(choice.offer.shop_id, 'alpha')
        self.assertEqual(choice.offer.price, Decimal('329.00'))
        offer = capture['offers'][0]
        self.assertEqual(offer['price'], '329.00')
        self.assertIsInstance(offer['price'], str)
        self.assertEqual(offer['currency'], 'USD')
        self.assertEqual(offer['stock_claim'], 'Listed in stock')
        self.assertIsNone(offer['condition_claim'])
        self.assertIn(offer['url'], capture['reply_text'])
        self.assertEqual(capture['system'], 'rules-baseline')

    def test_wrong_variant_chosen_shows_the_failure_mode(self):
        # The buyer asks for the S24, not the S24 FE. Every request word is in the FE title and the
        # FE is cheaper, so keyword-then-cheapest picks it: the rules cannot judge the variant.
        choice, capture = self.answer('New Samsung Galaxy S24 256GB, which shop is cheapest?')
        self.assertIn('FE', choice.offer.title)
        self.assertEqual(capture['offers'][0]['price'], '549.00')
        self.assertEqual(choice.counts['matched'], 3)

    def test_variant_price_and_accessory_failures(self):
        listings = [rb.listing_from_row(r, r['shop_id']) for r in (
            row('gamma', 'Apple iPhone 15', '699.00', variants=('128GB', '256GB')),
            row('gamma', 'Apple iPhone 15 Silicone Case', '39.00'),
        )]
        choice = rb.choose('T09', 'iPhone 15 256GB', listings)
        # The 256GB request matches the product through its variant titles and gets price_min,
        # the 128GB price: the rules cannot bind the price to the variant asked for.
        self.assertEqual(choice.offer.title, 'Apple iPhone 15')
        self.assertEqual(choice.offer.price, Decimal('699.00'))
        choice = rb.choose('T10', 'iPhone 15', listings)
        self.assertIn('Case', choice.offer.title)   # every request word is in the case's title

    def test_budget_ceiling_is_honoured(self):
        choice, _ = self.answer('Samsung Galaxy S24 256GB up to $780')
        self.assertEqual(choice.query.budget.kind, 'inclusive')
        self.assertLessEqual(choice.offer.price, Decimal('780'))
        choice, capture = self.answer('Samsung Galaxy S24 256GB under $549')
        self.assertEqual(choice.query.budget.kind, 'strict')
        self.assertIsNone(choice.offer)          # 549.00 is not under 549
        self.assertEqual(capture['offers'], [])
        self.assertIn('budget', capture['reply_text'])

    def test_budget_number_is_not_a_model_word(self):
        choice, _ = self.answer('Sony WH-1000XM5 under 400 dollars')
        self.assertNotIn('400', choice.query.models)
        self.assertEqual(choice.query.budget.amount, Decimal('400'))
        self.assertEqual(choice.offer.price, Decimal('329.00'))

    def test_around_is_a_preference_not_a_ceiling(self):
        choice, _ = self.answer('Samsung Galaxy S24 256GB around $500')
        self.assertEqual(choice.query.budget.kind, 'preference')
        self.assertIsNotNone(choice.offer)

    def test_no_match_gives_an_honest_no_offer(self):
        choice, capture = self.answer('Google Pixel 9 Pro 256GB')
        self.assertIsNone(choice.offer)
        self.assertEqual(capture['offers'], [])
        self.assertEqual(capture['links'], [])
        self.assertTrue(capture['reply_text'].startswith('No offer'))
        self.assertFalse(capture['reply_text'].startswith(rb.capture_format.NO_ANSWER))

    def test_unpriced_out_of_stock_and_refurbished_listings_are_skipped(self):
        choice, _ = self.answer('iPhone 15 128GB')
        # beta's 699 is out of stock, its 520 is refurbished, its green one has no price.
        self.assertEqual(choice.offer.price, Decimal('719.00'))
        self.assertEqual(choice.counts['matched'], 4)
        self.assertEqual(choice.counts['priced'], 3)

    def test_refurbished_qualifies_only_with_opt_in(self):
        choice, _ = self.answer('iPhone 15 128GB, refurbished is fine')
        self.assertEqual(choice.offer.price, Decimal('520.00'))

    def test_zero_price_is_unknown_never_zero(self):
        self.assertIsNone(rb.money('0'))
        self.assertIsNone(rb.money(0.0))
        self.assertEqual(rb.money('1,299.5'), Decimal('1299.50'))
        choice, _ = self.answer('HP 15 laptop')
        self.assertIsNone(choice.offer)
        self.assertEqual(choice.reason, 'matches had no usable price')

    def test_vague_need_falls_back_to_category_cheapest(self):
        choice, _ = self.answer('A light laptop for university, good battery, under $600')
        self.assertFalse(choice.query.is_model_request)
        self.assertEqual(choice.query.category, 'laptop')
        self.assertIn('IdeaPad', choice.offer.title)

    def test_arabic_only_request_is_not_understood(self):
        choice, capture = self.answer('بدي سماعات لاسلكية')
        self.assertIsNone(choice.offer)
        self.assertIn('could be matched', capture['reply_text'])

    def test_lbp_budget_only_fits_lbp_listings(self):
        budget, _ = rb.parse_budget('under 50,000,000 LBP')
        self.assertEqual(budget.currency, 'LBP')
        self.assertFalse(budget.allows(Decimal('100'), 'USD'))
        self.assertTrue(budget.allows(Decimal('40000000'), 'LBP'))
        self.assertIsNone(rb.parse_budget('under 2 kg')[0])
        self.assertIsNone(rb.parse_budget('iPhone 15 Pro Max 256GB')[0])
        self.assertIsNone(rb.parse_budget('earbuds with up to 30 hours of battery')[0])
        self.assertEqual(rb.parse_budget('Pro Max 256GB under 1.2k$')[0].amount, Decimal('1200'))


class RunTest(SnapshotCase):
    def test_cli_writes_valid_captures_log_and_manifest(self):
        reqs = Path(self.tmp.name) / 'requests.json'
        reqs.write_text(json.dumps(dict(purpose='test', requests=[
            dict(id='T01', text='Sony WH-1000XM5'), dict(id='T02', text='Google Pixel 9')])), encoding='utf-8')
        out = Path(self.tmp.name) / 'out'
        with redirect_stdout(io.StringIO()):
            code = rb.main(['run', '--requests', str(reqs), '--snapshot', str(self.folder), '--out', str(out)])
        self.assertEqual(code, 0)
        captures = sorted(out.glob('*-rules-baseline.json'))
        self.assertEqual([p.name for p in captures], ['T01-rules-baseline.json', 'T02-rules-baseline.json'])
        for p in captures:
            self.assertEqual(rb.validate(json.loads(p.read_text(encoding='utf-8'))), [])
        manifest = json.loads((out / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['snapshot']['run_id'], 'run-test-1')
        self.assertEqual(manifest['totals'], dict(requests=2, offers=1, no_offer=1))
        self.assertIn('requests.json', manifest['requests'])
        self.assertEqual(len(json.loads((out / 'run-log.json').read_text(encoding='utf-8'))), 2)
        with self.assertRaises(SystemExit):   # a finished run is never overwritten
            rb.main(['run', '--requests', str(reqs), '--snapshot', str(self.folder), '--out', str(out)])

    def test_snapshot_is_checked_against_the_lock(self):
        shops = {s: dict(sha256=rb.sha256_file(self.folder / f'{s}.json')) for s in SHOPS}
        lock = dict(catalogue=dict(run_id='run-test-1', shops=shops))
        self.assertEqual(rb.lock_problems(self.snapshot, lock), [])
        lock['catalogue']['shops']['alpha'] = dict(sha256='0' * 64)
        lock['catalogue']['run_id'] = 'run-other'
        problems = rb.lock_problems(self.snapshot, lock)
        self.assertEqual(len(problems), 2)
        lock_path = Path(self.tmp.name) / 'run-lock.json'
        lock_path.write_text(json.dumps(lock), encoding='utf-8')
        reqs = Path(self.tmp.name) / 'requests.json'
        reqs.write_text(json.dumps(dict(requests=[dict(id='T01', text='Sony WH-1000XM5')])), encoding='utf-8')
        with self.assertRaises(SystemExit):
            rb.main(['run', '--requests', str(reqs), '--snapshot', str(self.folder),
                     '--out', str(Path(self.tmp.name) / 'out'), '--lock', str(lock_path)])
        self.assertFalse((Path(self.tmp.name) / 'out').exists())

    def test_refuses_expectations_files(self):
        path = Path(self.tmp.name) / 'eval-20-expectations.json'
        path.write_text('{}', encoding='utf-8')
        with self.assertRaises(SystemExit):
            rb.load_requests([path])


if __name__ == '__main__':
    unittest.main()
