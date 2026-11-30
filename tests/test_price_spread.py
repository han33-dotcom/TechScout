"""Price spread from a catalogue snapshot (#380): offline, synthetic shops only."""
from decimal import Decimal
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('price_spread', ROOT / 'eval' / 'price_spread.py')
ps = importlib.util.module_from_spec(_spec)
sys.modules['price_spread'] = ps  # dataclasses look their module up
_spec.loader.exec_module(ps)

RUN = '20990101T000000Z-test00'


def row(title, price, available=True, condition=None, variants=(), currency='USD'):
    return {'title': title, 'price': price, 'available': available, 'condition': condition, 'currency': currency,
            'variant_titles': list(variants), 'product_type': '', 'tags': [], 'url': 'https://shop.test/p'}


class CategoryTest(unittest.TestCase):
    def test_devices_and_non_devices(self):
        self.assertEqual(ps.category('Apple iPhone 17 Pro 256GB'), 'phone')
        self.assertEqual(ps.category('Xiaomi Redmi Pad 2 8GB/256GB'), 'tablet')
        self.assertEqual(ps.category('LG UltraGear 27GS60F-B 27" Gaming Monitor'), 'monitor')
        self.assertEqual(ps.category('Sony WH-1000XM6 Headphones'), 'audio')
        self.assertEqual(ps.category('Lenovo IdeaPad Slim 3 83K100E9AX'), 'laptop')
        self.assertIsNone(ps.category('S900 Gaming Laptop Cooling Pad'))
        self.assertIsNone(ps.category('Panasonic KX-TG3712 Cordless Phone'))
        self.assertIsNone(ps.category('Wacom Intuos Pro Drawing Tablet PTH460K0A'))
        self.assertIsNone(ps.category('HOCO AIRPODS COPY'))


class KeyTest(unittest.TestCase):
    def key(self, cat, title):
        return ps.family_key(cat, ps._clean(title))

    def test_iphone_tiers_and_e_model_differ(self):
        base = self.key('phone', 'Apple iPhone 17 256GB')
        self.assertEqual(base, self.key('phone', 'iPhone 17 256 GB | Some Shop'))
        self.assertNotEqual(base, self.key('phone', 'Apple iPhone 17 E 256GB'))
        self.assertEqual(self.key('phone', 'Apple iPhone 17 E 256GB'), self.key('phone', 'iPhone 17e 256GB'))
        self.assertNotEqual(self.key('phone', 'iPhone 17 Pro 256GB'), self.key('phone', 'iPhone 17 Pro Max 256GB'))
        self.assertNotEqual(base, self.key('phone', 'Apple iPhone 17 512GB'))
        self.assertNotEqual(base, self.key('phone', 'Apple iPhone 17 256GB eSIM'))

    def test_no_storage_or_accessory_gives_no_key(self):
        self.assertIsNone(self.key('phone', 'Apple iPhone 17 Pro Max Natural Titanium'))
        self.assertIsNone(self.key('phone', 'Clear case for iPhone 17 Pro Max 256GB'))
        self.assertIsNone(self.key('audio', 'Porodo AirPods 3'))
        self.assertIsNone(self.key('audio', 'Apple AirPods Pro'))           # which generation?
        self.assertIsNotNone(self.key('audio', 'Apple AirPods Pro 3'))

    def test_tablet_connectivity_and_macbook_fields(self):
        wifi = self.key('tablet', 'Apple iPad Air 11" M4 Wi-Fi 128GB')
        cell = self.key('tablet', 'Apple iPad Air 11" M4 Wi-Fi+Cellular 128GB')
        self.assertIsNotNone(wifi)
        self.assertNotEqual(wifi, cell)
        self.assertEqual(cell[2], 'cellular')
        mac = self.key('laptop', 'Apple MacBook Air 13" M4 16GB 512GB')
        self.assertEqual(mac, self.key('laptop', 'MacBook Air 13-inch M4 16/512GB'))
        self.assertIsNone(self.key('laptop', 'Apple MacBook Air M4'))      # no size or memory

    def test_part_numbers_skip_spec_tokens(self):
        parts = ps.part_numbers('Lenovo IdeaPad Slim 3 15IRH10 83K100E9AX i5-1335U RTX4060 16GB 512GB 1920x1080')
        self.assertEqual(parts, frozenset({'83k100e9ax'}))
        self.assertEqual(ps.part_numbers('Sony WH-1000XM5 Wireless'), frozenset({'wh1000xm5'}))
        self.assertEqual(ps.part_numbers('ThinkPad X13 I5-10TH 16GB 256GB'), frozenset())
        self.assertEqual(ps.main_part(frozenset({'phn16s7198rf', 'nhu0kaa001'})), 'phn16s7198rf')


class ListingTest(unittest.TestCase):
    def test_drops_with_reason(self):
        tally = ps.Tally()
        cases = [
            row('Apple iPhone 17 256GB Used', '700.00'),
            row('Apple iPhone 17 256GB', '700.00', available=False),
            row('Apple iPhone 17 256GB', 700.0),                              # float money is refused
            row('Apple iPhone 17 256GB', '0'),
            row('Apple iPhone 17 256GB', '700.00', condition='Open Box'),
            row('Apple iPhone 17 256GB', '700.00', variants=['256GB', '512GB']),
            row('Apple iPhone 17 256GB', '10.00'),                            # under the phone floor
            row('Apple iPhone 17 256GB', '900000', currency='LBP'),
        ]
        for r in cases:
            self.assertIsNone(ps.listing('s', r, tally))
        self.assertEqual(tally.kept, 0)
        self.assertEqual(sum(tally.dropped.values()), len(cases))
        kept = ps.listing('s', row('Apple iPhone 17 256GB', '700.00', condition='Brand New'), tally)
        self.assertEqual(kept.price, Decimal('700.00'))
        self.assertIsInstance(kept.price, Decimal)

    def test_outliers(self):
        D = Decimal
        self.assertEqual(ps.outliers({'a': D('100'), 'b': D('25')}), {'a', 'b'})
        self.assertEqual(ps.outliers({'a': D('100'), 'b': D('80')}), set())
        self.assertEqual(ps.outliers({'a': D('100'), 'b': D('105'), 'c': D('40')}), {'c'})
        self.assertEqual(ps.outliers({'a': D('100'), 'b': D('105'), 'c': D('260')}), {'c'})


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        shops = {
            # big1..big3 are the largest shops by matchable listings; small1 is cheapest on the phone
            'big1': [row('Apple iPhone 17 256GB', '1100.00'), row('Sony WH-1000XM6 Headphones', '320.00'),
                     row('AOC 27G4XE 27" Gaming Monitor', '229.00'), row('Apple iPhone 17 512GB', '1300.00')],
            'big2': [row('iPhone 17 256GB Black', '1150.00'), row('Sony WH-1000XM6 Wireless Headphones', '300.00'),
                     row('AOC 27G4XE Monitor', '210.00')],
            'big3': [row('Apple iPhone 17 256 GB', '1120.00'), row('AOC 27G4XE', '215.00'),
                     row('Apple iPhone 17 512GB', '1310.00')],
            'small1': [row('Apple iPhone 17 256GB | Small One', '1050.00'), row('Case for iPhone 17 256GB', '30.00')],
            'off': [row('Apple iPhone 17 256GB', '500.00')],                  # disabled in the registry
        }
        manifest = {'run_id': RUN, 'shops': {}}
        for shop_id, rows in shops.items():
            path = self.dir / f'{shop_id}.json'
            path.write_text(json.dumps({'shop_id': shop_id, 'rows': rows}), encoding='utf-8')
            manifest['shops'][shop_id] = {'run_id': RUN, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        (self.dir / '_snapshot.json').write_text(json.dumps(manifest), encoding='utf-8')
        self.registry = self.dir / 'registry.json'
        self.registry.write_text(json.dumps({'shops': [{'shop_id': s, 'enabled': s != 'off'} for s in shops]}),
                                 encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *extra):
        out = io.StringIO()
        with redirect_stdout(out):
            ps.main(['--catalog', str(self.dir), '--run-id', RUN, '--registry', str(self.registry), *extra])
        return out.getvalue()

    def test_report(self):
        out_json = self.dir / 'out.json'
        text = self.run_main('--json', str(out_json))
        self.assertIn(f'Price spread, catalogue run {RUN}', text)
        data = json.loads(out_json.read_text(encoding='utf-8'))
        self.assertEqual(data['shops'], ['big1', 'big2', 'big3', 'small1'])
        self.assertEqual([s['shop_id'] for s in data['largest_shops']], ['big1', 'big2', 'big3'])
        phone = data['categories']['phone']
        self.assertEqual(phone['products'], 2)                               # 256GB and 512GB, kept apart
        self.assertEqual(phone['gap_usd_max'], '100.00')                     # 1150 - 1050
        self.assertEqual(phone['cheapest_not_top3'], '1/2 (50%)')           # small1 is cheapest on 256GB
        monitor = data['categories']['monitor']
        self.assertEqual((monitor['products'], monitor['gap_usd_median'], monitor['ratio_median']),
                         (1, '19.00', '1.090'))
        self.assertEqual(data['categories']['all']['products'], 4)
        self.assertNotIn('off', json.dumps(data['examples']))

    def test_show_lists_one_product(self):
        text = self.run_main('--show', 'iPhone 17 256GB')
        self.assertIn('4 listings, 4 shops', text)
        self.assertLess(text.index('small1'), text.index('big2'))           # cheapest first
        self.assertNotIn('1300.00', text)                                     # 512GB is another product
        self.assertIn('no identity key', self.run_main('--show', 'iPhone 17'))

    def test_refuses_another_run_or_changed_file(self):
        with self.assertRaises(SystemExit):
            ps.main(['--catalog', str(self.dir), '--run-id', 'other', '--registry', str(self.registry)])
        (self.dir / 'big1.json').write_text('{"rows": []}', encoding='utf-8')
        with self.assertRaises(SystemExit):
            self.run_main()


if __name__ == '__main__':
    unittest.main()
