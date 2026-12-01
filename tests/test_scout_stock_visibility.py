"""#511: the #474 stock check reads only what the page shows.

Two theme templates fooled it in the #481 check: a Shopify theme that prints "Sale" and "Sold out" price badges on
every product page and shows one by a state class on the price block, and a shop template that prints "In stock"
and "Out of stock" side by side and hides one with CSS. Both are mimicked here with synthetic shops ("Tahan
Demo", "Matrix Demo") and made-up "Lumen" products, read through the scout's own tools from an offline mock
transport. No retailer endpoint or model is called.

Rules checked:
* hidden content (``hidden``, ``display:none``, hiding classes, templates, theme badges not switched on, both-state
  template pairs) is never a stock statement;
* visible stock text and structured availability still count;
* visible text that contradicts the structured availability, either way, makes stock uncertain with both named.
"""
import json
import unittest

import httpx2

from app.scout.catalog import ShopSearch
from app.scout.evidence import Evidence
from app.scout.pages import parse_html
from app.scout.shops import Shop
from app.scout.tools import Tools
from app.scout.verify import check_offers
from app.scout.web import SafeWeb
from tests.test_scout import NOW, PUBLIC, claim, final

TAHAN = Shop('tahan_demo', 'Tahan Demo', 'https://tahan.example', platform='shopify', country='LB', city='Beirut',
             currency='USD', provenance='test')
MATRIX = Shop('matrix_demo', 'Matrix Demo', 'https://matrix.example', platform='html', provenance='test')
SHOPS = [TAHAN, MATRIX]
LAPTOP = dict(text='Lumen Book 15 laptop 16GB 512GB', mode='delivery', destination='Beirut')
TITLE = 'Lumen Book 15 16GB 512GB'


def tahan_html(price_class='price price--on-sale', extra=''):
    """A Shopify product page in the Dawn style: both badges in the markup, the price block's class picks one."""
    return f'''<!doctype html><html><head><title>{TITLE} - Tahan Demo</title>
<style>.price .price__badge-sale,.price .price__badge-sold-out{{display:none}}
.price--on-sale .price__badge-sale,.price--sold-out .price__badge-sold-out{{display:inline-block}}</style></head>
<body><nav><a href="/collections/laptops">Laptops</a></nav>
<div class="product__info-container"><h1 class="product__title">{TITLE}</h1>
<div class="{price_class}"><div class="price__container"><div class="price__sale">
<span class="price-item price-item--sale">$970 USD</span> <s class="price-item price-item--regular">$1,155 USD</s>
</div></div>
<span class="badge price__badge-sale color-accent-2">Sale</span>
<span class="badge price__badge-sold-out color-inverse">Sold out</span></div>
<p>Manufacturer's warranty</p>{extra}
<script type="text/template" id="sold-out-template"><span>Sold out</span></script>
<template id="unavailable"><p>Sold out</p></template>
<button type="submit" name="add">Add to cart</button></div></body></html>'''


TAHAN_JS = dict(id=5, title=TITLE, vendor='Lumen', type='Laptops', options=[dict(name='Title')],
                description='<p>15.6-inch laptop, 16GB RAM, 512GB SSD.</p>',
                variants=[dict(id=51, title='Default Title', option1='Default Title', price=97000,
                               compare_at_price=115500, available=True, sku='LB15-16-512')])


def matrix_html(availability='InStock', stock='', name=TITLE):
    """A shop template with JSON-LD and both stock labels printed under the price; the stylesheet hides one."""
    item = {'@context': 'https://schema.org', '@type': 'Product', 'name': name, 'sku': 'LB15-M',
            'offers': {'@type': 'Offer', 'price': '800.00', 'priceCurrency': 'USD',
                       'availability': f'https://schema.org/{availability}',
                       'itemCondition': 'https://schema.org/NewCondition'}}
    stock = stock or ('<div class="product-stock"><span class="stock-label in-stock">In stock</span>'
                      '<span class="stock-label out-of-stock">Out of stock</span></div>')
    return (f'<!doctype html><html><head><title>{name} | Matrix Demo</title>'
            f'<script type="application/ld+json">{json.dumps(item)}</script></head><body>'
            f'<div class="product-main"><h1>{name}</h1><div class="price-box"><span class="new">$800.00</span>'
            f'<span class="old">$0.00</span><span class="save">Save 0%</span></div>{stock}'
            f'<button>Add to cart</button></div></body></html>')


class Site:
    """Offline pages for the two synthetic shops; tests replace entries per case."""
    def __init__(self):
        self.pages = {
            'https://tahan.example/products/lumen-book-15': tahan_html(),
            'https://matrix.example/lumen-book-15': matrix_html(),
        }
        self.js = {'https://tahan.example/products/lumen-book-15.js': TAHAN_JS}

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        url = str(request.url).split('?')[0]
        if request.url.path == '/robots.txt':
            return httpx2.Response(200, text='User-agent: *\nDisallow: /cart\n')
        if url in self.js:
            return httpx2.Response(200, json=self.js[url])
        if url in self.pages:
            return httpx2.Response(200, text=self.pages[url], headers={'content-type': 'text/html'})
        return httpx2.Response(404, text='not found')


def tools(site: Site) -> Tools:
    def web():
        return SafeWeb(transport=httpx2.MockTransport(site), resolver=lambda h, p: [PUBLIC],
                       sleep=lambda s: None, min_interval_s=0, wall_clock=lambda: NOW)
    return Tools(web(), ShopSearch(web(), SHOPS), Evidence(), shops=SHOPS)


def run(site: Site, url: str, *, read_page: bool = False):
    """Open the product as the agent would (and optionally read its page as text), then check the offer."""
    t = tools(site)
    opened = t.run_one(dict(tool='open', url=url))['result']
    if read_page:
        t.run_one(dict(tool='read', url=url, terms=['stock']))
    obs = t.evidence.get(opened['obs'])
    variant = obs.product.variants[0].variant_id
    return check_offers(final([claim(obs.obs_id, variant_id=variant, condition_quote=None, condition='unknown')]),
                        t.evidence, {s.shop_id: s for s in SHOPS}, LAPTOP)[0]


def stock_gap(card) -> str:
    return next((g for g in card.gaps if g.startswith('stock is not confirmed')), '')


class VisibleTextTests(unittest.TestCase):
    """What ``parse_html`` counts as shown."""

    def visible(self, body):
        return parse_html(f'<html><body>{body}</body></html>', 'https://x.example/').visible_text

    def test_hidden_markup_is_not_visible_but_stays_in_the_full_text(self):
        for body in ('<div hidden>Sold out</div>', '<span style="display: none">Sold out</span>',
                     '<span style="color:red;visibility:hidden">Sold out</span>', '<p class="hidden">Sold out</p>',
                     '<p class="stock d-none">Sold out</p>', '<span class="visually-hidden">Sold out</span>',
                     '<template><p>Sold out</p></template>',
                     '<script type="text/template"><span>Sold out</span></script>',
                     '<div hidden><p>Out <b>of</b> stock</p><br>more</div>'):
            with self.subTest(body):
                html = f'<h1>Lumen</h1>{body}<p>Add to cart</p>'
                self.assertEqual(self.visible(html), 'Lumen\nAdd to cart')
                if 'template' not in body:
                    self.assertIn('Sold out' if 'Sold' in body else 'Out of stock',
                                  parse_html(html, 'https://x.example/').text)

    def test_shown_content_stays(self):
        for body in ('<p class="hidden md:block">Sold out</p>', '<p style="display:block">Sold out</p>',
                     '<p class="stock out-of-stock">Sold out</p>', '<p data-hidden="no">Sold out</p>'):
            with self.subTest(body):
                self.assertIn('Sold out', self.visible(body))

    def test_a_theme_badge_shows_only_when_its_state_is_switched_on(self):
        page = parse_html(tahan_html(), 'https://tahan.example/')
        self.assertIn('Sold out', page.text)
        self.assertNotIn('Sold out', page.visible_text)
        self.assertIn('Sale', page.visible_text)
        sold = parse_html(tahan_html('price price--sold-out'), 'https://tahan.example/').visible_text
        self.assertIn('Sold out', sold)

    def test_a_pair_of_both_stock_labels_is_dropped(self):
        page = parse_html(matrix_html(), 'https://matrix.example/')
        self.assertIn('In stock', page.text)
        self.assertNotIn('stock', page.visible_text.lower())
        # One half hidden inline: the shown half stays.
        shown = parse_html(matrix_html(stock='<div><span class="in-stock">In stock</span>'
                                             '<span class="out-of-stock" style="display:none">Out of stock</span>'
                                             '</div>'), 'https://matrix.example/').visible_text
        self.assertIn('In stock', shown)
        self.assertNotIn('Out of stock', shown)

    def test_containers_with_stock_or_tag_classes_are_not_badges_or_pairs(self):
        # WooCommerce product classes: the whole product and the cards of a product list carry a stock class.
        body = ('<div class="product type-product product_tag-gaming product_cat-laptops outofstock">'
                '<h1>Lumen Book 15 16GB 512GB</h1><p class="stock out-of-stock">Out of stock</p>'
                '<ul class="products"><li class="product instock"><h2>Lumen Book 14 related</h2><p>$700</p></li>'
                '<li class="product outofstock"><h2>Lumen Book 13 related</h2><p>$600</p></li></ul></div>')
        visible = self.visible(body)
        for text in ('Lumen Book 15 16GB 512GB', 'Out of stock', 'Lumen Book 14 related', 'Lumen Book 13 related'):
            self.assertIn(text, visible)

    def test_unclosed_and_stray_tags_do_not_hide_the_rest(self):
        self.assertEqual(self.visible('<div hidden><p>a<p>b</div></span><p>Sold out'), 'Sold out')
        self.assertEqual(self.visible('<p hidden/>Sold out'), 'Sold out')


class TahanThemeTests(unittest.TestCase):
    """Shopify theme with "Sale" / "Sold out" badges switched by the price block's class (N03, N07 in #481)."""
    URL = 'https://tahan.example/products/lumen-book-15'

    def test_hidden_sold_out_badge_leaves_the_structured_in_stock(self):
        card = run(Site(), self.URL, read_page=True)
        self.assertIs(card.in_stock, True)
        self.assertEqual(stock_gap(card), '')

    def test_a_badge_that_is_switched_on_still_contradicts_it(self):
        site = Site()
        site.pages[self.URL] = tahan_html('price price--sold-out')
        card = run(site, self.URL, read_page=True)
        self.assertIsNone(card.in_stock)
        self.assertIn('sold out', stock_gap(card))
        self.assertIn('structured data says in stock', stock_gap(card))

    def test_a_visible_availability_label_still_contradicts_it(self):
        site = Site()
        site.pages[self.URL] = tahan_html(extra='<p>Availability: Out of stock</p>')
        card = run(site, self.URL, read_page=True)
        self.assertIsNone(card.in_stock)
        self.assertIn('availability: out of stock', stock_gap(card))

    def test_a_hidden_availability_label_does_not(self):
        site = Site()
        site.pages[self.URL] = tahan_html(extra='<p style="display:none">Availability: Out of stock</p>'
                                                '<p hidden>Pre-order</p>')
        self.assertIs(run(site, self.URL, read_page=True).in_stock, True)


class MatrixTemplateTests(unittest.TestCase):
    """A template that prints "In stock" and "Out of stock" together, with JSON-LD (N05, N06, N14 in #481)."""
    URL = 'https://matrix.example/lumen-book-15'

    def test_both_labels_leave_the_structured_in_stock(self):
        card = run(Site(), self.URL)
        self.assertIs(card.in_stock, True)
        self.assertEqual(stock_gap(card), '')

    def test_both_labels_leave_the_structured_sold_out(self):
        site = Site()
        site.pages[self.URL] = matrix_html('OutOfStock')
        card = run(site, self.URL)
        self.assertIs(card.in_stock, False)
        self.assertEqual(card.tier, 'unavailable')

    def test_both_labels_as_plain_text_are_not_a_statement(self):
        site = Site()
        site.pages[self.URL] = matrix_html(stock='<div><span>In stock</span> <span>Out of stock</span></div>')
        self.assertIs(run(site, self.URL, read_page=True).in_stock, True)

    def test_a_visible_out_of_stock_label_contradicts_the_structured_in_stock(self):
        site = Site()
        site.pages[self.URL] = matrix_html(stock='<div><span class="in-stock" hidden>In stock</span>'
                                                 '<span class="out-of-stock">Out of stock</span></div>')
        card = run(site, self.URL)
        self.assertIsNone(card.in_stock)
        self.assertFalse(card.complete)
        self.assertIn('the page says "out of stock" while its structured data says in stock', stock_gap(card))

    def test_a_visible_in_stock_label_contradicting_a_structured_sold_out_is_uncertain(self):
        site = Site()
        site.pages[self.URL] = matrix_html('OutOfStock', stock='<div><span class="in-stock">In stock</span>'
                                                               '<span class="out-of-stock" style="display:none">'
                                                               'Out of stock</span></div>')
        card = run(site, self.URL)
        self.assertIsNone(card.in_stock)
        self.assertNotEqual(card.tier, 'unavailable')
        self.assertFalse(card.complete)
        self.assertIn('the page says "in stock" while its structured data says sold out', stock_gap(card))

    def test_a_hidden_in_stock_label_leaves_the_structured_sold_out(self):
        site = Site()
        site.pages[self.URL] = matrix_html('OutOfStock', stock='<p hidden>Availability: In stock</p>'
                                                               '<p>Notify me when it is back in stock</p>')
        card = run(site, self.URL, read_page=True)
        self.assertIs(card.in_stock, False)


if __name__ == '__main__':
    unittest.main()
