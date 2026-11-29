"""Offline probe tests for the checker fixes in issue #306 (H4), written for issue #302 (H2).

They were written and hashed before any H3 or H4 code change, so the fixes cannot be tuned to them.
They describe the intended behaviour and fail on the code at the time of writing, so they are
skipped until #306 lands; #306 removes the skip and must not change the cases or fixtures.
Offline only: the budgets come from acceptance/scout/requests/probes.json and the pages are
synthetic fixtures in tests/fixtures/scout-probes/.
"""
from decimal import Decimal
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from app.scout.storefronts import product_from_html
from app.scout.verify import hard_budget, identity_conflicts
from tests.test_scout import GAMMA, NOW

ROOT = Path(__file__).resolve().parent.parent
PROBES = json.loads((ROOT / 'acceptance/scout/requests/probes.json').read_text(encoding='utf-8'))['requests']
FIXTURES = ROOT / 'tests/fixtures/scout-probes'

# Offline-only budget cases beside the live probes: (text, expected hard budget in USD or None).
EXTRA_BUDGETS = [
    ('Gaming laptop, 800$ max', '800'),
    ('iPhone 17 Pro Max 512GB', None),
    ('AirPods Max, max $500', '500'),
    ('Galaxy S25 Ultra under $1,000', '1000'),
]

PENDING = 'checker fix pending in #306'


def page(name: str, url: str):
    html = (FIXTURES / name).read_text(encoding='utf-8')
    return SimpleNamespace(text=lambda: html, final_url=url, sha256='p' * 64, observed_at=NOW)


@unittest.skip(PENDING)
class BudgetProbeTests(unittest.TestCase):
    def test_probe_budgets(self):
        for probe in PROBES:
            with self.subTest(probe['id']):
                want = probe['expect']['hard_budget_usd']
                self.assertEqual(hard_budget(probe['text']), Decimal(want) if want else None, probe['text'])

    def test_extra_budgets(self):
        for text, want in EXTRA_BUDGETS:
            with self.subTest(text):
                self.assertEqual(hard_budget(text), Decimal(want) if want else None)


@unittest.skip(PENDING)
class ProMaxProbeTests(unittest.TestCase):
    def test_max_next_to_an_amount_is_not_the_pro_max_tier(self):
        p05 = next(p for p in PROBES if p['id'] == 'P05')
        self.assertTrue(identity_conflicts(p05['text'], 'Apple iPhone 17 Pro Max 256GB', 'exact'))
        self.assertEqual(identity_conflicts(p05['text'], 'Apple iPhone 17 Pro 256GB', 'exact'), [])

    def test_real_pro_max_request_still_matches_pro_max(self):
        p04 = next(p for p in PROBES if p['id'] == 'P04')
        self.assertEqual(identity_conflicts(p04['text'], 'Apple iPhone 17 Pro Max 256GB', 'exact'), [])
        self.assertTrue(identity_conflicts(p04['text'], 'Apple iPhone 17 Pro 256GB', 'exact'))


@unittest.skip(PENDING)
class PageProbeTests(unittest.TestCase):
    def test_related_product_linking_to_another_site_is_dropped(self):
        product, _ = product_from_html(page('related-products.html', 'https://gamma.example/p/lumen-phone-x-256gb'), GAMMA)
        self.assertIsNotNone(product)
        self.assertEqual([(v.title, v.price) for v in product.variants], [('Lumen Phone X 256GB', Decimal('640.00'))])
        self.assertTrue(all(not v.url or v.url.startswith('https://gamma.example/') for v in product.variants))

    def test_item_list_page_is_not_one_product(self):
        # A category page has no main product, so it must not yield a product that could be an
        # exact match. #306 may express this another way (for example an "unclear page" flag that
        # keeps every card out of "exact"), but no variant of a listed item may stand as the page's offer.
        product, _ = product_from_html(page('item-list.html', 'https://gamma.example/c/phones'), GAMMA)
        self.assertIsNone(product)


if __name__ == '__main__':
    unittest.main()
