"""#509: supplements sold as "30 Tablets" and a sportswear line called "GALAXY 8" are not our devices.

Offline fixtures only (tests/fixtures/admission/category-vetoes-509.json); no shop is read."""
from __future__ import annotations

import json
from pathlib import Path
import unittest

from app.scout import admission as adm
from app.scout import catalog_refresh as cr

FIXTURE = json.loads((Path(__file__).parent / 'fixtures' / 'admission' / 'category-vetoes-509.json')
                     .read_text(encoding='utf-8'))


class CategoryVetoTests(unittest.TestCase):
    def test_the_issue_titles_are_not_ours(self):
        for title in FIXTURE['not_ours']:
            self.assertIsNone(adm.category_of(title), title)
            self.assertFalse(adm.in_our_categories(title), title)

    def test_dosages_veto_the_listing_so_the_url_cannot_rescue_it(self):
        for title in ('Novadiet Biotin 500 mcg 120 Tablets', 'Juvamine Vitamin C 1000mg - 30 Chewable Tablets'):
            self.assertEqual((None, True), adm.classify(title), title)
        self.assertIsNone(adm.category_of('Biotin 500 mcg', url='https://s.example/products/apple-ipad-64gb'))

    def test_real_tablets_galaxy_phones_and_buds_still_count(self):
        for title, cat in FIXTURE['devices']:
            self.assertEqual(cat, adm.category_of(title), title)

    def test_the_shop_category_still_decides_a_bare_title(self):
        self.assertEqual('tablets', adm.category_of('Model 7', ['Tablets & iPads']))
        self.assertIsNone(adm.category_of('K2 CaMaZin - 30 Tablets', ['Vitamins']))
        self.assertIsNone(adm.category_of('K2 CaMaZin - 30 Tablets', ['Tablets']))

    def test_the_catalogue_filter_applies_the_same_vetoes(self):
        self.assertEqual([u for u in FIXTURE['urls_not_ours'] if cr.is_electronics_url(u)], [])
        self.assertEqual([u for u in FIXTURE['urls_devices'] if not cr.is_electronics_url(u)], [])

    def test_a_pharmacy_no_longer_passes_the_product_rule(self):
        # familialist (1 Dec) passed on 24 "tablets", all supplements.
        origin = 'https://pharmacy.example'
        titles = [t for t in FIXTURE['not_ours'] if 'ablet' in t]
        items = [dict(url=f'{origin}/products/item-{i}', title=titles[i % len(titles)], price='12.50')
                 for i in range(24)]
        counts = adm.recount(items, origin)
        self.assertEqual(0, sum(counts.values()), counts)
        self.assertFalse(adm.product_rule(counts)['passed'])

    def test_a_sportswear_galaxy_line_is_not_phones(self):
        origin = 'https://sports.example'
        items = [dict(url=f'{origin}/products/galaxy-8-{i}', title=f'GALAXY 8 {size}', price='79')
                 for i, size in enumerate(['EL C', 'M', 'L', 'XL', 'S', 'EL M'] * 4)]
        self.assertEqual(0, adm.recount(items, origin)['phones'])

    def test_galaxy_phones_still_count_by_model_token(self):
        origin = 'https://phones.example'
        items = [dict(url=f'{origin}/products/galaxy-a{i}', title=f'Galaxy A{i} 128GB', price='199')
                 for i in range(10, 30)]
        self.assertEqual(20, adm.recount(items, origin)['phones'])


if __name__ == '__main__':
    unittest.main()
