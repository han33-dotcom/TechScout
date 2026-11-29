"""Checker fixes for issue #306 (H4): "max" budgets versus the Max tier, and one product per page.

Synthetic text and pages only (made-up "Scout" and "Lumen" models on gamma.example); offline.
"""
from decimal import Decimal
import json
from types import SimpleNamespace
import unittest

from app.scout.storefronts import product_from_html
from app.scout.verify import hard_budget, identity_conflicts, tier_words
from tests.test_scout import GAMMA, NOW

URL = 'https://gamma.example/p/scout-x-256gb'


def ld(obj) -> str:
    return '<script type="application/ld+json">' + json.dumps(obj) + '</script>'


def offer(price, url=None, sku=None, **extra):
    o = {'@type': 'Offer', 'price': price, 'priceCurrency': 'USD', 'availability': 'https://schema.org/InStock'}
    if url:
        o['url'] = url
    if sku:
        o['sku'] = sku
    o.update(extra)
    return o


def product(name, price, url=None, sku=None, **extra):
    p = {'@context': 'https://schema.org', '@type': 'Product', 'name': name, 'offers': offer(price, url, sku)}
    if url:
        p['url'] = url
    if sku:
        p['sku'] = sku
    p.update(extra)
    return p


def html_page(body: str, url: str = URL, title: str = 'Scout X 256GB - Gamma', head: str = ''):
    html = f'<!doctype html><html><head><title>{title}</title>{head}</head><body>{body}</body></html>'
    return SimpleNamespace(text=lambda: html, final_url=url, sha256='h' * 64, observed_at=NOW)


def parse(page):
    return product_from_html(page, GAMMA)[0]


class MaxTierTests(unittest.TestCase):
    def test_max_after_a_model_word_is_a_tier(self):
        for text in ('Scout X Pro Max 256GB', 'scout x pro max 256gb', 'Scout Buds Max', 'Scout 16 Max',
                     'Scout X Pro-Max', 'Scout Note 13 Pro Max 8/256GB'):
            with self.subTest(text):
                self.assertIn('max', tier_words(text))

    def test_max_next_to_an_amount_or_budget_word_is_not_a_tier(self):
        for text in ('Scout X 128GB, max $800', 'Scout X 128GB $750 max', 'Scout X 128GB 800$ max',
                     'Scout X, 750 dollars max', 'my max is $800', 'Scout X, max budget 900$',
                     'Scout X 256GB max', 'scout x pro max $1300', 'Scout X budget max $700'):
            with self.subTest(text):
                self.assertNotIn('max', tier_words(text))

    def test_capitalised_max_in_a_title_with_a_price_keeps_the_tier(self):
        self.assertIn('max', tier_words('Scout X Pro Max $1,199 | Gamma'))

    def test_budget_max_is_no_identity_conflict(self):
        self.assertEqual(identity_conflicts('Scout X 128GB, max $800', 'Scout X 128GB Black', 'exact'), [])
        self.assertEqual(identity_conflicts('Scout X 128GB $750 max', 'Scout X 128GB Black', 'exact'), [])
        self.assertTrue(identity_conflicts('Scout X 128GB, max $800', 'Scout X Pro Max 128GB', 'exact'))
        self.assertTrue(identity_conflicts('Scout X Pro Max 128GB', 'Scout X Pro 128GB', 'exact'))
        self.assertEqual(identity_conflicts('Scout X Pro Max 128GB', 'Scout X Pro Max 128GB', 'exact'), [])


class HardBudgetTests(unittest.TestCase):
    def test_trailing_markers(self):
        for text, want in (('Scout X 128GB, $750 max', '750'), ('Scout X, 800$ max', '800'),
                           ('laptop, 750 dollars maximum', '750'), ('tablet $600 at most', '600'),
                           ('earbuds 90$ or less', '90'), ('max $800', '800'), ('USD 1,250 max', '1250')):
            with self.subTest(text):
                self.assertEqual(hard_budget(text), Decimal(want))

    def test_arabic_and_arabizi(self):
        for text, want in (('بدي تلفون تحت 100 دولار', '100'), ('لابتوب تحت ٥٠٠$', '500'),
                           ('ما بدي إدفع أكتر من ٧٠٠ دولار', '700'), ('ميزانيتي 400 دولار', '400'),
                           ('لابتوب ٨٠٠ دولار كحد أقصى', '800'), ('ma ykoun aktar men 700$', '700'),
                           ('baddi tablet ta7t 300$', '300'), ('a2al men 250$', '250'),
                           ("I don't want to pay more than $650", '650')):
            with self.subTest(text):
                self.assertEqual(hard_budget(text), Decimal(want))

    def test_no_budget_without_a_currency_or_with_a_tier(self):
        for text in ('Scout X Pro Max 256GB', 'up to 1TB', 'Scout X Pro Max $1,300', 'more than $700',
                     'Scout Buds Max under 2 years warranty', 'بدي شي ما بيحتاج تحتاج 500$', 'max 16GB RAM',
                     'around $900', 'ta7t 2 years warranty'):
            with self.subTest(text):
                self.assertIsNone(hard_budget(text))

    def test_earliest_ceiling_wins(self):
        self.assertEqual(hard_budget('under $900, ideally $800 max'), Decimal('900'))


class MainProductTests(unittest.TestCase):
    def test_related_product_on_the_same_site_is_not_merged(self):
        body = ld(product('Scout X 256GB', '640.00', URL, 'SX-256')) + \
            ld(product('Scout X Lite 128GB', '389.00', 'https://gamma.example/p/scout-x-lite', 'SXL-128'))
        p = parse(html_page(body))
        self.assertEqual([(v.title, v.price) for v in p.variants], [('Scout X 256GB', Decimal('640.00'))])

    def test_main_product_by_canonical_or_og_url(self):
        body = ld(product('Scout X 256GB', '640.00', 'https://www.gamma.example/p/scout-x-256gb/', 'SX-256')) + \
            ld(product('Scout X Lite 128GB', '389.00', 'https://gamma.example/p/scout-x-lite', 'SXL-128'))
        canonical = '<link rel="canonical" href="https://gamma.example/p/scout-x-256gb">'
        p = parse(html_page(body, url=URL + '?utm_source=x', title='Gamma', head=canonical))
        self.assertEqual([v.sku for v in p.variants], ['SX-256'])
        og = '<meta property="og:url" content="https://gamma.example/p/scout-x-256gb">'
        p = parse(html_page(body, url='https://gamma.example/item?id=7', title='Gamma', head=og))
        self.assertEqual([v.sku for v in p.variants], ['SX-256'])

    def test_main_product_by_page_title_when_blocks_have_no_url(self):
        body = ld(product('Scout X 256GB', '640.00', sku='SX-256')) + \
            ld(product('Scout X Lite 128GB', '389.00', sku='SXL-128'))
        p = parse(html_page(body, url='https://gamma.example/item?id=7', title='Scout X 256GB | Gamma'))
        self.assertEqual([v.sku for v in p.variants], ['SX-256'])

    def test_page_without_a_clear_main_product_yields_none(self):
        body = ld(product('Scout X 256GB', '640.00', 'https://gamma.example/p/a', 'A')) + \
            ld(product('Scout X Pro 256GB', '899.00', 'https://gamma.example/p/b', 'B'))
        product_, parsed = product_from_html(html_page(body, url='https://gamma.example/c/phones', title='Phones'),
                                             GAMMA)
        self.assertIsNone(product_)
        self.assertIsNotNone(parsed)

    def test_offer_on_another_site_is_dropped(self):
        item = product('Scout X 256GB', '640.00', URL, 'SX-256')
        item['offers'] = [offer('640.00', URL, 'SX-256'), offer('599.00', 'https://partner.example/scout-x', 'P')]
        p = parse(html_page(ld(item)))
        self.assertEqual([v.sku for v in p.variants], ['SX-256'])
        lone = product('Scout X 256GB', '599.00', 'https://partner.example/scout-x', 'P')
        self.assertIsNone(parse(html_page(ld(lone))))

    def test_subdomain_and_relative_offer_urls_are_the_same_site(self):
        item = product('Scout X 256GB', '640.00', URL, 'SX-256')
        item['offers'] = [offer('640.00', '/p/scout-x-256gb', 'SX-256'),
                          offer('640.00', 'https://shop.gamma.example/p/scout-x-256gb', 'SX-256B')]
        self.assertEqual([v.sku for v in parse(html_page(ld(item))).variants], ['SX-256', 'SX-256B'])

    def test_product_group_keeps_all_variants(self):
        group = {'@context': 'https://schema.org', '@type': 'ProductGroup', 'name': 'Scout X', 'url': URL,
                 'productGroupID': 'SX',
                 'hasVariant': [product('Scout X 128GB', '540.00', sku='SX-128'),
                                product('Scout X 256GB', '640.00', sku='SX-256'),
                                product('Scout X 512GB', '760.00', sku='SX-512')]}
        related = product('Scout Buds', '59.00', 'https://gamma.example/p/scout-buds', 'SB')
        p = parse(html_page(ld(group) + ld(related), title='Scout X - Gamma'))
        self.assertEqual([v.sku for v in p.variants], ['SX-128', 'SX-256', 'SX-512'])

    def test_variants_published_as_separate_blocks_stay_together(self):
        blocks = [product(f'Scout X {gb}GB', price, sku=f'SX-{gb}', isVariantOf={'@id': URL + '#group'})
                  for gb, price in (('128', '540.00'), ('256', '640.00'))]
        p = parse(html_page(''.join(ld(b) for b in blocks), title='Scout X - Gamma'))
        self.assertEqual([v.sku for v in p.variants], ['SX-128', 'SX-256'])

    def test_duplicate_blocks_for_the_main_product_merge(self):
        body = ld(product('Scout X 256GB', '640.00', URL, 'SX-256')) + ld(product('Scout X 256GB', '640.00', URL))
        p = parse(html_page(body))
        self.assertEqual([v.price for v in p.variants], [Decimal('640.00'), Decimal('640.00')])
        twice = ld(product('Scout X 256GB', '640.00', sku='SX-256')) + ld(product('Scout X 256GB', '640.00'))
        p = parse(html_page(twice, url='https://gamma.example/item?id=7', title='Gamma'))
        self.assertEqual(len(p.variants), 2)

    def test_single_product_page_unchanged(self):
        p = parse(html_page(ld(product('Scout X 256GB', '640.00', sku='SX-256')), title='Gamma'))
        self.assertEqual([(v.sku, v.price) for v in p.variants], [('SX-256', Decimal('640.00'))])
        self.assertEqual(p.source, 'schema_org_jsonld')


if __name__ == '__main__':
    unittest.main()
