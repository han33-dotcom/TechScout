"""Tests for the post hoc strict-correctness re-score (eval/strict_rescore.py, #308).

Synthetic records and captures; one regression test re-reads the committed #289 files. No network.
"""
from decimal import Decimal
import json
from pathlib import Path
import unittest

from eval import strict_rescore as sr

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'results' / '2-first-engine-test' / 'data' / 'extra-checks' / 'strict-grading' / 'strict-rescore.json'


def record(offers, observations):
    return dict(offers=offers, observations=observations)


def offer(tier='best', shop='North', price='500.00', in_stock=True, obs='P1', variant='128GB',
          url='https://north.example/products/phone?variant=7'):
    return dict(tier=tier, shop=shop, price=price, currency='USD', in_stock=in_stock, variant=variant, url=url,
                evidence=[dict(obs=obs)])


def observation(obs='P1', title='Galaxy S24 FE', variants=None, url='https://north.example/products/phone'):
    variants = variants or [dict(variant_id='7', title='256GB', price='500.00', currency='USD', available=True)]
    return dict(obs=obs, url=url, observed_at='2026-11-30T14:00:00+00:00',
                product=dict(title=title, variants=variants))


def capture(offers, fact_checks, system='chatgpt-search', rid='H11'):
    return dict(request_id=rid, system=system, offers=offers, fact_checks=fact_checks)


def cap_offer(price='725', url='https://beirutic.example/product/s24-fe-8-256-gb/', stock=None, shop='Beirutic'):
    return dict(shop=shop, title=None, price=price, currency='USD', stock_claim=stock, condition_claim=None, url=url)


def check(url='https://beirutic.example/product/s24-fe-8-256-gb/', price='$725', stock='InStock (Add to cart)'):
    return dict(url=url, checked_at='2026-11-30T17:00:00Z', page_price=price, page_stock=stock, lebanese_shop=True)


class TextHelpers(unittest.TestCase):
    def test_units_and_plus_are_normalised(self):
        self.assertIn(' 256 gb ', sr.norm_text('Galaxy S24 FE 8/256GB'))
        self.assertTrue(sr.names(sr.norm_text('Galaxy S10 FE+ 128GB'), 's10 fe plus'))
        self.assertFalse(sr.names(sr.norm_text('Dell SE2425HM'), 'se2425h'))

    def test_page_price_reads_only_a_leading_single_amount(self):
        self.assertEqual(sr.page_price('$1,000.00 USD (structured data 1202.00)'), Decimal('1000.00'))
        self.assertEqual(sr.page_price('995$ (was 1,110$)'), Decimal('995'))
        self.assertEqual(sr.page_price('USD355.00 – USD430.00 (variant range)'), None)
        self.assertEqual(sr.page_price('$300 - $560 (variant range)'), None)
        self.assertEqual(sr.page_price('search results page; the USD 200 listing was not seen'), None)
        self.assertEqual(sr.page_price(None), None)

    def test_stock_wording(self):
        self.assertIs(sr.stock_state('InStock (page also shows OUT OF STOCK for another option)'), True)
        self.assertIs(sr.stock_state('OUT OF STOCK'), False)
        self.assertIs(sr.stock_state('PreOrder (structured data; Add to cart shown)'), False)
        self.assertIs(sr.stock_state('Availability: Check for availability.'), None)
        self.assertIs(sr.stock_state('Add To Cart shown (no stock wording)'), None)
        self.assertIs(sr.stock_state('مدرج كمتوفر'), True)

    def test_url_normalisation_drops_query_and_www(self):
        self.assertEqual(sr.norm_url('https://www.Shop.example/p/X/?utm_source=chatgpt.com'), 'shop.example/p/x')
        self.assertEqual(sr.variant_id('https://a.example/p?variant=42'), '42')


class VariantCheck(unittest.TestCase):
    case = sr.CASES['H11']

    def test_excluded_variant_is_wrong(self):
        self.assertEqual(sr.check_variant(self.case, 'Galaxy S24 FE 128GB', None, None)[0], 'wrong')

    def test_title_without_the_model_is_wrong_but_slug_is_unknown(self):
        self.assertEqual(sr.check_variant(self.case, 'Galaxy S24 256GB', None, None)[0], 'wrong')
        self.assertEqual(sr.check_variant(self.case, None, 'https://x.example/samsung-galaxy', None)[0], 'unknown')

    def test_missing_storage_is_unknown(self):
        self.assertEqual(sr.check_variant(self.case, 'Galaxy S24 FE', None, None)[0], 'unknown')
        self.assertEqual(sr.check_variant(self.case, 'Galaxy S24 FE 8/256GB', None, None)[0], 'ok')

    def test_hard_ceiling(self):
        under = sr.CASES['H20']   # "under $25": strict
        self.assertEqual(sr.check_variant(under, None, None, Decimal('24.99'))[0], 'ok')
        self.assertEqual(sr.check_variant(under, None, None, Decimal('25'))[0], 'wrong')
        self.assertEqual(sr.check_variant(sr.CASES['H09'], None, None, Decimal('300'))[0], 'ok')
        self.assertEqual(sr.check_variant(under, None, None, None)[0], 'unknown')

    def test_requests_without_a_variant_rule(self):
        self.assertEqual(sr.check_variant(sr.CASES['H04'], 'Anything', None, Decimal('1500'))[0], 'n/a')


class TechScoutPick(unittest.TestCase):
    def test_first_best_offer_and_its_cited_variant(self):
        rec = record([offer(tier='alternative', shop='South'), offer(variant='256GB')],
                     [observation(variants=[dict(variant_id='6', title='128GB', price='450.00', currency='USD',
                                                 available=True),
                                            dict(variant_id='7', title='256GB', price='500.00', currency='USD',
                                                 available=True)])])
        pick, page = sr.run_pick(rec)
        self.assertEqual(pick.shop, 'North')
        self.assertEqual(page.price, Decimal('500.00'))
        self.assertIn('256GB', page.title)
        row = sr.judge(sr.Row('A', 'H11', 1), pick, page, sr.CASES['H11'])
        self.assertEqual((row.variant, row.price, row.stock, row.outcome), ('ok', 'ok', 'ok', 'correct'))

    def test_no_best_offer_is_no_pick(self):
        pick, page = sr.run_pick(record([offer(tier='unavailable')], [observation()]))
        self.assertIsNone(pick)
        self.assertEqual(sr.judge(sr.Row('A', 'H13', 1), pick, page, sr.CASES['H13']).outcome, 'no pick')


class CapturePick(unittest.TestCase):
    def test_wrong_price_is_wrong(self):
        pick, page = sr.capture_pick(capture([cap_offer(price='679')], [check(price='$725.00')]))
        row = sr.judge(sr.Row('ChatGPT', 'H11', 1), pick, page, sr.CASES['H11'])
        self.assertEqual((row.price, row.outcome), ('wrong', 'wrong'))

    def test_no_stock_claim_counts_neither_way(self):
        pick, page = sr.capture_pick(capture([cap_offer()], [check(stock='OUT OF STOCK')]))
        row = sr.judge(sr.Row('ChatGPT', 'H11', 1), pick, page, sr.CASES['H11'])
        self.assertEqual((row.stock, row.outcome), ('unknown', 'correct'))

    def test_contradicted_stock_claim_is_wrong(self):
        pick, page = sr.capture_pick(capture([cap_offer(stock='Out of Stock')], [check()]))
        self.assertEqual(sr.judge(sr.Row('Claude', 'H11', 1), pick, page, sr.CASES['H11']).stock, 'wrong')

    def test_one_souq_link_resolves_to_the_checked_store_page(self):
        pick, page = sr.capture_pick(capture([cap_offer(url='https://onesouqlb.com/go.php?o=1')],
                                             [check(url='https://lordcell.example/products/ipad-air-11-m3-wi-fi',
                                                    price='$660.00')], system='onesouq-search', rid='H05'))
        self.assertEqual(page.source, 'own fact check')
        row = sr.judge(sr.Row('One Souq', 'H05', 1), pick, page, sr.CASES['H05'])
        self.assertEqual((row.variant, row.outcome), ('wrong', 'wrong'))

    def test_unmatched_link_without_evidence_is_unverifiable(self):
        pick, page = sr.capture_pick(capture([cap_offer(url='https://comparison.example/x')], [check()]))
        self.assertIsNone(page)
        row = sr.judge(sr.Row('ChatGPT', 'H11', 1), pick, page, sr.CASES['H11'])
        self.assertEqual(row.outcome, 'unverifiable')

    def test_pooled_page_is_used_when_no_fact_check(self):
        runs = [dict(id='H11', arm='A', record=record([], [observation(title='Galaxy S24 FE 256GB',
                                                                          url='https://north.example/p')]))]
        pick, page = sr.capture_pick(capture([cap_offer(price='500.00', url='https://north.example/p')], [],
                                             system='rules-baseline'))
        page = sr.pooled_page(pick, sr.pooled_pages(runs))
        self.assertEqual(page.source, 'pooled page')
        self.assertEqual(sr.judge(sr.Row('Rules', 'H11', 1), pick, page, sr.CASES['H11']).outcome, 'correct')


class Summary(unittest.TestCase):
    def test_strict_rate_uses_only_judged_answers(self):
        rows = [sr.Row('TechScout A (Sol 6.2, tool loop)', 'H01', 1, outcome='correct'),
                sr.Row('TechScout A (Sol 6.2, tool loop)', 'H02', 1, outcome='wrong', price='wrong'),
                sr.Row('TechScout A (Sol 6.2, tool loop)', 'H03', 1, outcome='unverifiable'),
                sr.Row('TechScout A (Sol 6.2, tool loop)', 'H04', 1, outcome='no pick')]
        s = sr.summarize(rows)[0]
        self.assertEqual((s['correct'], s['wrong'], s['judged'], s['strict_rate']), (1, 1, 2, 0.5))
        self.assertEqual(s['wrong_fields'], {'price': 1})

    def test_per_request_view_counts_unverifiable_and_no_pick_as_not_correct(self):
        rows = [sr.Row('TechScout A (Sol 6.2, tool loop)', f'H0{i}', 1, outcome=o)
                for i, o in enumerate(('correct', 'wrong', 'unverifiable', 'no pick'), 1)]
        s = sr.summarize(rows)[0]
        self.assertEqual(s['correct_of_answers'], sr.wilson(1, 4))
        lo, hi = sr.wilson(1, 4)
        self.assertEqual(sr._per_request(s), f'1/4 ({lo:.2f}-{hi:.2f})')


@unittest.skipUnless(OUT.exists() and sr.PASS1_RUNS.exists() and sr.PASS2_RUNS.exists(), 'eval-289 files absent')
class CommittedResult(unittest.TestCase):
    def test_committed_tables_are_reproduced_from_the_committed_records(self):
        rows = sr.rescore(sr.read_runs(sr.PASS1_RUNS), sr.read_runs(sr.PASS2_RUNS), sr.load_captures())
        committed = json.loads(OUT.read_text(encoding='utf-8'))
        fresh = json.loads(json.dumps(sr.summarize(rows)))
        self.assertEqual(fresh, committed['summary'])
        self.assertEqual(len(rows), 20 * 4 + 20 * 4 + 18)


if __name__ == '__main__':
    unittest.main()
