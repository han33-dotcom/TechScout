"""What a shop page shows, as ``app.reading.pages.parse_html`` reads it (#511, #522).

``visible_text`` leaves out hidden content: ``hidden``, ``display:none``, hiding classes, templates, theme badges that
are not switched on, and "In stock" / "Out of stock" labels printed side by side. ``statement_text`` also leaves out
FAQ, accordion and help blocks. Synthetic pages in the style of two real themes; no network.
"""
import json
import unittest

from app.reading.pages import parse_html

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


class StatementTextTests(unittest.TestCase):
    """``statement_text``: shown text less FAQ, accordion and help blocks."""

    def page(self, body):
        return parse_html(f'<html><body><h1>Lumen</h1>{body}<p>Add to cart</p></body></html>', 'https://x.example/')

    def test_faq_accordion_and_help_blocks_are_shown_but_not_a_statement(self):
        for body in ('<div class="faq"><h3>Is it in stock?</h3><p>Yes, in stock.</p></div>',
                     '<div id="product-faqs"><p>In stock</p></div>',
                     '<div class="accordion__content">In stock</div>',
                     '<div class="collapsible-content"><p>In stock</p></div>',
                     '<details><summary>Availability</summary><p>In stock</p></details>',
                     '<div itemscope itemtype="https://schema.org/FAQPage"><p>In stock</p></div>',
                     '<div class="help-center"><p>In stock</p></div>',
                     '<div class="customer-support"><p>In stock</p></div>'):
            with self.subTest(body):
                page = self.page(body)
                self.assertIn('in stock', page.visible_text.lower())
                self.assertEqual(page.statement_text, 'Lumen\nAdd to cart')

    def test_the_product_area_stays_a_statement(self):
        for body in ('<p class="stock in-stock">In stock</p>', '<div class="product-availability">In stock</div>',
                     '<p class="supported-devices">In stock</p>', '<div class="helpful">In stock</div>'):
            with self.subTest(body):
                self.assertIn('In stock', self.page(body).statement_text)


if __name__ == '__main__':
    unittest.main()
