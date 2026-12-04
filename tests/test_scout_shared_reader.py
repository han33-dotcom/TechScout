"""Steps 4-5 of the scout restructure: code reads the facts of a page the same way for every reader, and offers the
page shows as not new are removed before anything is written.

* The shop's own category ("Used Laptops") is kept by every reader that has one: WooCommerce's Store API product,
  and a JSON-LD page's ``category`` or breadcrumb, not only Shopify's ``.js`` (#610 C11).
* A "Condition: Used" row on a page with several variants counts when neither the structured data nor any variant
  names a condition; it is the shop's statement for the whole listing.
* Spec lines a shop writes under a heading ("Key specs: Battery life: Up to 35 hours") and hours written before the
  battery's own word in a title ("70H Battery", #610 C03) are read as the figure.

Synthetic shops and made-up "Lumen" products only; offline.
"""
from decimal import Decimal
import json
import unittest

import httpx2

from app.scout import conversation_answer, order
from app.scout.evidence import Evidence, product_text
from app.scout.storefronts import Product, Variant, WooCommerce, product_from_html
from app.scout.verify import CheckedOffer, check_offers
from app.scout.web import SafeWeb
from tests.test_scout import BETA, GAMMA, NOW, PUBLIC, claim, final
from tests.test_scout_checker_h4 import html_page, ld

SHOPS = {'gamma': GAMMA, 'beta': BETA}
URL = 'https://gamma.example/p/lumen-book-14'
LAPTOP = dict(text='Lumen Book 14 laptop 16GB 512GB', mode='delivery', destination='Beirut')


def woo_product(categories):
    return [dict(id=9, name='Lumen Book 14', type='simple', permalink='https://beta.example/product/lumen-book-14/',
                 prices=dict(price='79900', regular_price='79900', currency_code='USD', currency_minor_unit=2),
                 is_in_stock=True, sku='LB14', short_description='', description='', attributes=[],
                 categories=categories)]


def woo_web(body) -> SafeWeb:
    def handler(request):
        if request.url.path == '/robots.txt':
            return httpx2.Response(404, text='none')
        if request.url.host == 'beta.example' and request.url.path == '/wp-json/wc/store/v1/products':
            return httpx2.Response(200, json=body)
        return httpx2.Response(404, text='not found')
    return SafeWeb(transport=httpx2.MockTransport(handler), resolver=lambda h, p: [PUBLIC],
                   sleep=lambda s: None, min_interval_s=0, wall_clock=lambda: NOW)


def checked(product, page_text=''):
    ev = Evidence()
    obs = ev.add('P', kind='product', url=product.url, shop_id=product.shop_id, observed_at=NOW, sha256='h' * 64,
                 text=product_text(product), product=product, meta=dict(page_text=page_text))
    variant = product.variants[0].variant_id
    return check_offers(final([claim(obs.obs_id, variant_id=variant, condition_quote=None)]), ev, SHOPS, LAPTOP)[0]


class CategoryFromEveryReaderTests(unittest.TestCase):
    def test_a_woocommerce_product_keeps_its_categories(self):
        body = woo_product([dict(id=1, name='Laptops'), dict(id=2, name='Used Laptops')])
        product = WooCommerce(woo_web(body), BETA).product('https://beta.example/product/lumen-book-14/')
        self.assertEqual(product.product_type, 'Laptops > Used Laptops')
        card = checked(product)
        self.assertEqual((card.condition, card.tier), ('used', 'rejected'))

    def test_a_woocommerce_product_in_an_ordinary_category_stays_new(self):
        body = woo_product([dict(id=1, name='Gaming &amp; Laptops')])
        product = WooCommerce(woo_web(body), BETA).product('https://beta.example/product/lumen-book-14/')
        self.assertEqual(product.product_type, 'Gaming & Laptops')
        self.assertIsNone(WooCommerce(woo_web(woo_product([])), BETA)
                          .product('https://beta.example/product/lumen-book-14/').product_type)

    def _jsonld(self, extra=None, breadcrumb=None):
        item = {'@context': 'https://schema.org', '@type': 'Product', 'name': 'Lumen Book 14', 'sku': 'LB14',
                'offers': {'@type': 'Offer', 'price': '799.00', 'priceCurrency': 'USD',
                           'availability': 'https://schema.org/InStock'}, **(extra or {})}
        body = ld(item) + (ld(breadcrumb) if breadcrumb else '')
        return product_from_html(html_page(body, url=URL, title='Lumen Book 14 - Gamma'), GAMMA)[0]

    def test_a_jsonld_category_or_breadcrumb_is_kept(self):
        self.assertEqual(self._jsonld({'category': 'Refurbished Laptops'}).product_type, 'Refurbished Laptops')
        crumbs = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home'},
            {'@type': 'ListItem', 'position': 2, 'name': 'Used Laptops'},
            {'@type': 'ListItem', 'position': 3, 'name': 'Lumen Book 14'}]}
        product = self._jsonld(breadcrumb=crumbs)
        self.assertIn('Used Laptops', product.product_type)
        self.assertNotIn('Lumen Book 14', product.product_type)   # the last step is the product itself
        self.assertEqual(checked(product).condition, 'used')

    def test_no_category_is_none(self):
        self.assertIsNone(self._jsonld().product_type)


class ConditionRowOnASharedPageTests(unittest.TestCase):
    def _product(self, variants, condition=None):
        return Product('gamma', 'Gamma', 'html', '1', 'Lumen Book 14', URL, 'shopify_product_js', URL, 'h' * 64,
                       NOW, condition=condition, variants=variants)

    def _colours(self):
        return [Variant('1', 'Silver', {'Color': 'Silver'}, Decimal('799'), currency='USD', available=True),
                Variant('2', 'Grey', {'Color': 'Grey'}, Decimal('799'), currency='USD', available=True)]

    def test_a_used_row_counts_for_every_variant_when_nothing_else_names_a_condition(self):
        card = checked(self._product(self._colours()), page_text='Specifications Condition: Used with 0 Scratch')
        self.assertEqual((card.condition, card.tier), ('used', 'rejected'))

    def test_a_structured_condition_or_a_condition_option_wins(self):
        self.assertEqual(checked(self._product(self._colours(), condition='NewCondition'),
                                 page_text='Condition: Used').condition, 'new')
        variants = [Variant('1', 'Brand New', {'Condition': 'Brand New'}, Decimal('799'), currency='USD',
                            available=True),
                    Variant('2', 'Used', {'Condition': 'Used'}, Decimal('599'), currency='USD', available=True)]
        self.assertNotEqual(checked(self._product(variants), page_text='Condition: Used').condition, 'used')

    def test_menus_on_a_shared_page_do_not_count(self):
        card = checked(self._product(self._colours()), page_text='Shop: Used Laptops | Refurbished Phones')
        self.assertNotIn(card.condition, ('used', 'refurbished'))


class SpecLinesTests(unittest.TestCase):
    def test_a_spec_line_under_a_heading(self):
        for description, topic, value in [('Key specs: Battery life: Up to 35 hours of playback', 'battery', '35 hours'),
                                          ('Specifications: Weight: 1.2 kg', 'weight', '1.2 kg'),
                                          ('Battery life: lasts for 30 hours', 'battery', '30 hours')]:
            with self.subTest(description):
                page = {'title': 'Lumen Buds', 'description': description}
                self.assertEqual(conversation_answer.figure(page, topic), value)

    def test_hours_before_the_battery_word_in_a_title(self):
        title = 'Lumen Buds Max Wireless Over-Ear Headphones - Adaptive Noise Cancelling, 70H Battery, Smart Ambient'
        self.assertEqual(conversation_answer._found(title, 'battery'), [('70H', ('hours', Decimal('70')))])

    def test_charging_hours_are_still_not_the_battery(self):
        for text in ('Fast charging: 2 hours', 'Charging case adds 2 hours battery', 'Charges in 3 hours'):
            with self.subTest(text):
                self.assertEqual(conversation_answer._found(text, 'battery'), [])

    def test_two_battery_figures_in_one_sentence_are_not_taken(self):
        text = 'Battery Life: Offers up to 44 hours with ANC on, and up to 70 hours with ANC off'
        self.assertNotIn(('70 hours', ('hours', Decimal('70'))), conversation_answer._found(text, 'battery'))


def offer(title, variant='', quotes=()):
    return CheckedOffer('best', 'Gamma', 'gamma', title, variant, URL, Decimal('100'), 'USD', True, 'new', 'exact', '',
                        requirements=[dict(requirement=r, status='met', quote=q) for r, q in quotes])


class OrderUsesTheSharedReaderTests(unittest.TestCase):
    def test_battery_is_ranked_in_the_unit_most_offers_state(self):
        a = offer('Lumen Buds 2 Wireless Headphones, 40H Battery')
        b = offer('Lumen Buds Max Wireless Headphones, 70H Battery')
        c = offer('Lumen Buds Mini', quotes=[('long battery', 'Battery: 500 mAh')])
        d = offer('Lumen Buds Lite')
        battery = order.ORDERS['battery']
        self.assertEqual(order.ordered([a, c, d, b], battery), [b, a, c, d])
        self.assertEqual(order.order_note(b, battery, [a, b, c, d]), 'battery 70 hours (as listed)')
        self.assertEqual(order.order_note(c, battery, [a, b, c, d]), 'battery not confirmed on the listing')

    def test_storage_is_not_ram_and_screen_reads_a_bare_quote_under_its_requirement(self):
        storage, screen = order.ORDERS['storage'], order.ORDERS['screen']
        self.assertEqual(storage.value(offer('Lumen Book 14 16GB RAM 512GB SSD')), Decimal('512'))
        self.assertEqual(storage.value(offer('Lumen Book 14 1TB SSD 8GB RAM')), Decimal('1024'))
        self.assertIsNone(storage.value(offer('Lumen Book 14 16GB RAM')))
        self.assertEqual(screen.value(offer('Lumen Book', quotes=[('15.6-inch display', '15.6"')])), Decimal('15.6'))
        self.assertIsNone(screen.value(offer('Lumen Book', quotes=[('backlit keyboard', '15.6"')])))


if __name__ == '__main__':
    unittest.main()
