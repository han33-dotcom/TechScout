"""Offline checks for eval/fresh_396.py (#396): no network, no passcode, synthetic run records."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('fresh_396', ROOT / 'eval' / 'fresh_396.py')
fresh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fresh)


def offer(shop, price, tier='best', currency='USD', complete=True):
    return dict(shop=shop, price=price, currency=currency, tier=tier, complete=complete)


def run(status, offers=(), page_status='done'):
    return dict(run_id='scout-1', page_status=page_status, error=None,
                result=dict(status=status, message='m', question=None, offers=list(offers), seconds=10,
                            model_calls=[{}], retailer_requests=3, spend={'settled_usd': '0.04'}))


class CheckTests(unittest.TestCase):
    def test_a_match_over_the_hard_ceiling_is_reported(self):
        problems = fresh.check(run('offers', [offer('Alpha', '49.00'), offer('Beta', '55.00', 'alternative')]),
                               {'status': ['offers'], 'max_usd': '50'})
        self.assertEqual(problems, ['Beta USD 55.00 shown as alternative, over USD 50'])

    def test_rejected_offers_and_other_currencies_are_not_compared(self):
        problems = fresh.check(run('offers', [offer('Alpha', '99.00', 'rejected'),
                                              offer('Beta', '9000000', currency='LBP')]),
                               {'status': ['offers'], 'max_usd': '50'})
        self.assertEqual(problems, [])

    def test_wrong_status_and_page_errors_are_reported(self):
        self.assertEqual(fresh.check(run('offers'), {'status': ['clarify']}), ['status offers, expected clarify'])
        self.assertTrue(fresh.check(run(None, page_status='error'), {'status': ['offers']}))

    def test_unknown_price_is_never_shown_as_zero(self):
        self.assertIn('price unknown', fresh.offer_line(run('offers', [offer('Alpha', None)])['result']))


class SummaryTests(unittest.TestCase):
    def test_summary_lists_run_and_unrun_requests(self):
        requests = [dict(id='R1', kind='exact', text='Sony | WH', expect={'status': ['offers'], 'max_usd': '50'}),
                    dict(id='R2', kind='needs', text='later', expect={'status': ['offers']})]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'runs').mkdir()
            (folder / 'runs' / 'R1.json').write_text(json.dumps(run('offers', [offer('Alpha', '31.00')])),
                                                     encoding='utf-8')
            text = fresh.summary(requests, folder)
        self.assertIn('| R1 | exact | Sony \\| WH | `scout-1` | offers | Alpha USD 31.00 (best, complete)', text)
        self.assertIn('| yes |', text)
        self.assertIn('| R2 | needs | later | not run |', text)


if __name__ == '__main__':
    unittest.main()
