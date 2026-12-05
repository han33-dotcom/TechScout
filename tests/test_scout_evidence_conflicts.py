"""Group 1 of #365: claims that go beyond the evidence read in the run.

* #473: a listing's own text that says open box, used or refurbished overrides a structured "new".
* #474: stock is not confirmed when page text read in the run contradicts the structured "in stock".
* #476: the summary's "sealed", connectivity (Wi-Fi, cellular, 5G) and feature (microphone, noise cancelling)
  claims need the offer's own evidence, and an OS edition ("Windows 10 Pro") is not a device tier.

Both designs share this code: design A and design C check offers with ``verify.check_offers`` and summaries
with ``claims.unsupported_claims``. Synthetic shops and made-up "Lumen" products only; offline.
"""
from decimal import Decimal
import unittest

from app.scout.claims import unsupported_claims
from app.scout.evidence import Evidence, product_text
from app.scout.storefronts import Product, Variant, product_from_html
from app.scout.verify import check_offers
from tests.test_scout import GAMMA, NOW, claim, final, page_obs, product_obs
from tests.test_scout_checker_h4 import html_page, ld
from tests.test_scout_summary_claims import SHOPS as SUMMARY_SHOPS, phone

SHOPS = {'gamma': GAMMA}
URL = 'https://gamma.example/p/lumen-book-14'
LAPTOP = dict(text='Lumen Book 14 laptop 16GB 512GB', mode='delivery', destination='Beirut')


def jsonld_page(*, description='', availability='InStock', condition='NewCondition', body='', name='Lumen Book 14',
                sku='LB14-16-512'):
    item = {'@context': 'https://schema.org', '@type': 'Product', 'name': name, 'sku': sku,
            'description': description,
            'offers': {'@type': 'Offer', 'price': '799.00', 'priceCurrency': 'USD', 'sku': sku,
                       'availability': f'https://schema.org/{availability}',
                       'itemCondition': f'https://schema.org/{condition}'}}
    return html_page(ld(item) + body, url=URL, title=f'{name} - Gamma')


def read(evidence, page):
    """What the open tool records for a page with structured product data (app/scout/tools.py)."""
    product, parsed = product_from_html(page, GAMMA)
    return evidence.add('P', kind='product', url=product.url, shop_id=product.shop_id, observed_at=NOW,
                        sha256='h' * 64, text=product_text(product), product=product,
                        meta=dict(page_text=parsed.text[:30000]))


def check(evidence, obs, request=LAPTOP, **overrides):
    variant = obs.product.variants[0].variant_id
    return check_offers(final([claim(obs.obs_id, variant_id=variant, condition_quote=None, **overrides)]),
                        evidence, SHOPS, request)[0]


class OpenBoxOverridesStructuredNewTests(unittest.TestCase):
    """#473: the listing's own description says open box; the JSON-LD says NewCondition."""

    def test_open_box_in_the_description_beats_a_structured_new(self):
        ev = Evidence()
        obs = read(ev, jsonld_page(description='Brand New Open Box with 1-year warranty. 16GB RAM, 512GB SSD.'))
        self.assertEqual(obs.product.condition, 'NewCondition')   # the structured data does say new
        card = check(ev, obs)
        self.assertEqual(card.condition, 'open_box')
        self.assertEqual(card.tier, 'rejected')   # new is the default: no opt-in, no offer
        self.assertFalse(card.complete)
        self.assertTrue(any('open box' in d.lower() for d in card.downgrades), card.downgrades)

    def test_with_the_buyers_opt_in_it_is_shown_labelled_open_box(self):
        ev = Evidence()
        obs = read(ev, jsonld_page(description='Brand New Open Box with 1-year warranty.'))
        card = check(ev, obs, request=dict(LAPTOP, text=LAPTOP['text'] + ', open box is fine'))
        self.assertEqual((card.condition, card.tier), ('open_box', 'best'))

    def test_other_not_new_wording_in_the_description(self):
        for text, condition in [('Excellent pre-owned unit, fully tested.', 'used'),
                                ('Certified refurbished by the manufacturer.', 'refurbished'),
                                ('Renewed device with a 6-month warranty.', 'refurbished'),
                                ('Condition: like new, minor scratches.', 'used'),
                                ('جهاز مستعمل بحالة ممتازة', 'used')]:
            with self.subTest(text):
                ev = Evidence()
                card = check(ev, read(ev, jsonld_page(description=text)))
                self.assertEqual((card.condition, card.tier), (condition, 'rejected'))

    def test_marketing_and_denials_do_not_change_a_structured_new(self):
        for text in ('All-new design. Can be used for gaming and video editing.',
                     'Not refurbished, not open box: brand new and sealed.',
                     'We never sell used or refurbished devices.',
                     'Voice-activated assistant, grade A aluminium body.'):
            with self.subTest(text):
                ev = Evidence()
                card = check(ev, read(ev, jsonld_page(description=text)))
                self.assertEqual(card.condition, 'new')

    def test_a_description_shared_by_variants_of_different_condition_does_not_decide(self):
        ev = Evidence()
        variants = [Variant('1', 'Silver / Brand New', {'Color': 'Silver', 'Condition': 'Brand New'}, Decimal('799'),
                            currency='USD', available=True),
                    Variant('2', 'Silver / Open Box', {'Color': 'Silver', 'Condition': 'Open Box'}, Decimal('699'),
                            currency='USD', available=True)]
        product = Product('gamma', 'Gamma', 'html', '1', 'Lumen Book 14', URL, 'shopify_product_js', URL, 'h' * 64,
                          NOW, description='Available brand new or open box.', variants=variants)
        obs = ev.add('P', kind='product', url=URL, shop_id='gamma', observed_at=NOW, sha256='h' * 64,
                     text=product_text(product), product=product)
        cards = check_offers(final([claim(obs.obs_id, variant_id='1', condition_quote='Brand New'),
                                    claim(obs.obs_id, variant_id='2', condition_quote=None)]), ev, SHOPS, LAPTOP)
        by = {c.variant: c.condition for c in cards}
        self.assertEqual(by, {'Silver / Brand New': 'new', 'Silver / Open Box': 'open_box'})


class ConditionOnThePageAndCategoryTests(unittest.TestCase):
    """#610 C11: the page's spec table said "Condition Used with 0 Scratch" and the shop filed it under "Used
    Laptops", yet the card said the condition was not stated."""

    def test_a_used_condition_row_in_the_page_text(self):
        for row, condition in [('<table><tr><td>Condition</td><td>Used with 0 Scratch</td></tr></table>', 'used'),
                               ('<p>Condition: Refurbished (grade A)</p>', 'refurbished'),
                               ('<p>Condition - Open Box</p>', 'open_box'),
                               ('<p>الحالة: مستعمل</p>', 'used')]:
            with self.subTest(row):
                ev = Evidence()
                card = check(ev, read(ev, jsonld_page(condition='', body=row)))
                self.assertEqual((card.condition, card.tier), (condition, 'rejected'))
                self.assertTrue(any(d.startswith('the page says') for d in card.downgrades), card.downgrades)

    def test_with_the_buyers_opt_in_it_is_shown_labelled_used(self):
        ev = Evidence()
        obs = read(ev, jsonld_page(condition='', body='<p>Condition: Used with 0 Scratch</p>'))
        card = check(ev, obs, request=dict(LAPTOP, text=LAPTOP['text'] + ', used is fine'))
        self.assertEqual((card.condition, card.tier), ('used', 'best'))

    def test_menus_and_denials_on_the_page_do_not_count(self):
        for body in ('<nav><a>Refurbished Phones</a> <a>Used Laptops</a> <a>Open Box deals</a></nav>',
                     '<p>Condition: not used, brand new in box.</p>',
                     '<p>This laptop can be used for gaming.</p>'):
            with self.subTest(body):
                ev = Evidence()
                card = check(ev, read(ev, jsonld_page(body=body)))
                self.assertEqual(card.condition, 'new')

    def test_page_text_of_a_product_with_several_variants_is_not_read(self):
        ev = Evidence()
        variants = [Variant('1', 'Silver', {'Color': 'Silver'}, Decimal('799'), currency='USD', available=True),
                    Variant('2', 'Grey', {'Color': 'Grey'}, Decimal('799'), currency='USD', available=True)]
        product = Product('gamma', 'Gamma', 'html', '1', 'Lumen Book 14', URL, 'shopify_product_js', URL, 'h' * 64,
                          NOW, condition='NewCondition', variants=variants)
        obs = ev.add('P', kind='product', url=URL, shop_id='gamma', observed_at=NOW, sha256='h' * 64,
                     text=product_text(product), product=product,
                     meta=dict(page_text='Other colour: Condition: Used'))
        card = check_offers(final([claim(obs.obs_id, variant_id='1', condition_quote=None)]), ev, SHOPS, LAPTOP)[0]
        self.assertEqual(card.condition, 'new')

    def _category(self, product_type, condition='NewCondition'):
        ev = Evidence()
        v = Variant('1', 'Silver', {'Color': 'Silver'}, Decimal('799'), currency='USD', available=True)
        product = Product('gamma', 'Gamma', 'woocommerce', '1', 'Lumen Book 14', URL, 'store_api', URL, 'h' * 64,
                          NOW, product_type=product_type, condition=condition, variants=[v])
        obs = ev.add('P', kind='product', url=URL, shop_id='gamma', observed_at=NOW, sha256='h' * 64,
                     text=product_text(product), product=product)
        return check_offers(final([claim(obs.obs_id, variant_id='1', condition_quote=None)]), ev, SHOPS, LAPTOP)[0]

    def test_a_not_new_category(self):
        for category, condition in [('Laptops > Used Laptops', 'used'), ('Refurbished Laptops', 'refurbished'),
                                    ('Phones > Open Box', 'open_box'), ('لابتوبات مستعملة', 'used')]:
            with self.subTest(category):
                card = self._category(category)
                self.assertEqual((card.condition, card.tier), (condition, 'rejected'))
                self.assertTrue(any('files it under' in d for d in card.downgrades), card.downgrades)

    def test_ordinary_categories_do_not_count(self):
        for category in ('Laptops > Gaming Laptops', 'Activated Phones', 'Grade A Monitors', 'Non-refurbished'):
            with self.subTest(category):
                self.assertEqual(self._category(category).condition, 'new')


class StockTextContradictsStructuredDataTests(unittest.TestCase):
    """#474: the JSON-LD says InStock; page text read in the same run says otherwise."""

    def test_an_availability_label_on_the_same_page_wins(self):
        ev = Evidence()
        obs = read(ev, jsonld_page(body='<div>Menu | Laptops</div><h1>Lumen Book 14</h1><p>$799</p>'
                                        '<p>Availability: Check for availability</p>'))
        card = check(ev, obs)
        self.assertIsNone(card.in_stock)
        self.assertFalse(card.complete)
        self.assertTrue(any(g.startswith('stock is not confirmed') and 'check for availability' in g.lower()
                            for g in card.gaps), card.gaps)

    def test_a_separate_text_read_of_the_same_page_counts(self):
        ev = Evidence()
        obs = read(ev, jsonld_page())
        page_obs(ev, 'gamma', 'Home | Laptops | Lumen Book 14 | $799 | Out of stock | Notify me', url=URL)
        card = check(ev, obs)
        self.assertIsNone(card.in_stock)

    def test_other_contradicting_wording(self):
        for text in ('Lumen Book 14 $799 Sold out', 'Lumen Book 14 $799 Call for availability',
                     'Lumen Book 14 $799 Currently unavailable', 'Stock status: Out of stock',
                     'Lumen Book 14 $799 غير متوفر'):
            with self.subTest(text):
                ev = Evidence()
                obs = read(ev, jsonld_page())
                page_obs(ev, 'gamma', text, url=URL)
                self.assertIsNone(check(ev, obs).in_stock)

    def test_unrelated_text_leaves_the_structured_stock(self):
        far = ' filler' * 80
        for text in (f'Lumen Book 14 $799 Add to cart{far} Related: Lumen Book 16 Sold out',   # another product
                     'Lumen Book 14 $799 Add to cart. We will email you if it is ever out of stock.',
                     f'Menu | Out of stock deals{far} | Lumen Book 14 $799 Add to cart'):          # a site menu
            with self.subTest(text):
                ev = Evidence()
                obs = read(ev, jsonld_page())
                page_obs(ev, 'gamma', text, url=URL)
                self.assertIs(check(ev, obs).in_stock, True)

    def test_another_products_page_does_not_count(self):
        ev = Evidence()
        obs = read(ev, jsonld_page())
        page_obs(ev, 'gamma', 'Lumen Book 14 $799 Out of stock', url='https://gamma.example/p/lumen-book-14-old')
        self.assertIs(check(ev, obs).in_stock, True)


def summary_offers(**north):
    """North Mobile: one phone, new, in stock, with a listing built from ``north``; South Phones: a plain one."""
    ev = Evidence()
    title = north.pop('title', 'Lumen Tab 11 128GB')
    variant = north.pop('variant', 'Grey')
    a = product_obs(ev, phone('north', title, variant, '399.00', options={'Color': variant}, **north))
    b = product_obs(ev, phone('south', 'Lumen Tab 11 128GB', 'Grey', '419.00'))
    offers = check_offers(final([claim(a.obs_id, variant_id='1', condition_quote='Brand New'
                                       if 'Brand New' in north.get('description', '') else None,
                                       condition='new'),
                                 claim(b.obs_id, variant_id='1', condition='unknown', condition_quote=None)]),
                          ev, SUMMARY_SHOPS, dict(text='Lumen Tab 11 128GB', mode='delivery'))
    return offers, ev


class SummarySealedConnectivityFeatureTests(unittest.TestCase):
    """#476: gaps left by #433's summary check."""

    def bad(self, message, **north):
        offers, ev = summary_offers(**north)
        return unsupported_claims(message, offers, dict(text='Lumen Tab 11 128GB'), ev)

    def test_sealed_needs_sealed_wording_not_just_new(self):
        listing = dict(description='Brand New, 1-year warranty.')
        self.assertTrue(self.bad('North Mobile has it brand new and sealed.', **listing))
        self.assertTrue(self.bad('North Mobile: factory sealed.', **listing))
        self.assertTrue(self.bad('North Mobile لديه الجهاز مختوم.', **listing))
        sealed = dict(description='Brand New, original sealed unit, 1-year warranty.')
        self.assertEqual(self.bad('North Mobile has it brand new and sealed.', **sealed), [])
        self.assertTrue(self.bad('North Mobile has it brand new and sealed.',
                                 description='Brand New. Box not sealed (opened for testing).'))

    def test_connectivity_needs_the_offers_own_evidence(self):
        plain = dict(description='Brand New. 11-inch display, 8000mAh battery.')
        for message in ('North Mobile has the Wi-Fi version.', 'North Mobile has the 5G model.',
                        'North Mobile sells the LTE model.', 'North Mobile has the cellular version.',
                        'North Mobile عندو نسخة الواي فاي.'):
            with self.subTest(message):
                self.assertTrue(any(p.startswith('connectivity') for p in self.bad(message, **plain)), message)

    def test_connectivity_from_the_title_description_or_model_code(self):
        self.assertEqual(self.bad('North Mobile has the Wi-Fi version.', title='Lumen Tab 11 Wi-Fi 128GB'), [])
        self.assertEqual(self.bad('North Mobile has the 5G model.', title='Lumen Tab 11 5G 128GB'), [])
        self.assertEqual(self.bad('North Mobile عندو نسخة الواي فاي.', description='Brand New. Wi-Fi 6.'), [])
        # A model code whose naming rule says Wi-Fi only, or cellular.
        self.assertEqual(self.bad('North Mobile has the Wi-Fi version.', title='Samsung Galaxy Tab (SM-X210) 128GB'), [])
        self.assertTrue(self.bad('North Mobile has the Wi-Fi version.', title='Samsung Galaxy Tab (SM-X216B) 128GB'))
        # "Wi-Fi only" is not supported by a listing that also says cellular.
        self.assertTrue(self.bad('North Mobile has the Wi-Fi version.',
                                 title='Lumen Tab 11 Wi-Fi + Cellular 128GB'))

    def test_features_need_the_offers_own_evidence(self):
        plain = dict(description='Brand New. USB-C connector, 1.2 m cable.')
        for message in ('North Mobile has them with microphone.', 'North Mobile: wired, with a mic.',
                        'North Mobile has the ANC version.', 'North Mobile sells it with active noise cancellation.'):
            with self.subTest(message):
                self.assertTrue(any(p.startswith('feature') for p in self.bad(message, **plain)), message)
        listed = dict(description='Brand New. USB-C, with remote and mic. Active Noise Cancelling.')
        for message in ('North Mobile has them with microphone.', 'North Mobile has the ANC version.'):
            self.assertEqual(self.bad(message, **listed), [], message)

    def test_denials_and_advice_are_not_claims(self):
        plain = dict(description='Brand New.')
        for message in ('North Mobile does not say whether it has a microphone.',
                        'If you need 5G, ask North Mobile.', 'North Mobile sells it without ANC.'):
            self.assertEqual(self.bad(message, **plain), [], message)

    def test_an_os_edition_is_not_a_device_tier(self):
        self.assertEqual(self.bad('North Mobile has it with Windows 10 Pro.', description='Brand New.'), [])
        self.assertEqual(self.bad('North Mobile ships it with Windows 11 Home.', description='Brand New.'), [])
        self.assertTrue(self.bad('North Mobile has the Pro model.', description='Brand New.'))


if __name__ == '__main__':
    unittest.main()
