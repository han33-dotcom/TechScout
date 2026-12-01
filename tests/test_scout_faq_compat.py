"""#522: two regressions from the #513 stock rule and the #516 scope gate, found by the #481 rerun (#520).

N12: a store's product page carries an FAQ accordion whose heading asks "Is the … currently in stock?". The #513
rule read that shown text as an "in stock" statement against a structured "sold out", so a sold-out monitor
became the only pick. Mimicked here with a synthetic shop ("Cedar Demo") and a made-up "Lumen View 27" monitor in
an FAQ-accordion page template, read through the scout's own tools from an offline mock transport.

N14: the scope gate read "a headset that works on both PS5 and PC" as a console request and added "consoles
aren't covered" to a headset answer.

Also: ``eval/run_scout.py`` wrote the price scope over the scope gate's decision in the saved record.

No retailer endpoint or model is called.
"""
import json
import unittest

from app.scout.pages import parse_html
from app.scout.scope import classify, notes
from app.scout.shops import Shop
from tests import test_scout_stock_visibility as sv
from tests.test_scout_scope import agent

CEDAR = Shop('cedar_demo', 'Cedar Demo', 'https://cedar.example', platform='html', country='LB', city='Beirut',
             currency='USD', provenance='test')
NAME = 'Lumen View 27 QHD 180Hz Gaming Monitor'
URL = 'https://cedar.example/store/products/lumen-view-27'
MONITOR = dict(text='Lumen View 27 180Hz monitor', mode='delivery', destination='Beirut')


def faq_html(availability='OutOfStock', faq='', stock=''):
    """A store product page with JSON-LD and a product FAQ accordion under the description (the N12 pattern)."""
    item = {'@context': 'https://schema.org', '@type': 'Product', 'name': NAME, 'sku': 'LV27-180',
            'offers': {'@type': 'Offer', 'price': '288.00', 'priceCurrency': 'USD',
                       'availability': f'https://schema.org/{availability}',
                       'itemCondition': 'https://schema.org/NewCondition'}}
    faq = faq if faq else (
        '<section class="product-faq"><h2>Frequently asked questions</h2>'
        '<div class="accordion"><div class="accordion-item">'
        f'<button class="accordion-button">Is the {NAME} currently in stock?</button>'
        '<div class="accordion-collapse"><div class="accordion-body">Yes, it is in stock and available now at '
        'our Beirut branch.</div></div></div>'
        '<div class="accordion-item"><button class="accordion-button">Does it come with a warranty?</button>'
        '<div class="accordion-collapse"><div class="accordion-body">One year.</div></div></div></div></section>')
    return (f'<!doctype html><html><head><title>{NAME} | Cedar Demo</title>'
            f'<script type="application/ld+json">{json.dumps(item)}</script></head><body>'
            f'<div class="product-main"><h1>{NAME}</h1><div class="price">$288.00</div>{stock}'
            f'<p>27-inch QHD panel, 180 Hz, 1 ms.</p>{faq}</div></body></html>')


class Site(sv.Site):
    def __init__(self, page: str):
        super().__init__()
        self.pages = {URL: page}


def check(page: str, *, read_page: bool = True):
    """Open and read the product as the agent would, then check the offer (the synthetic shop list swapped in)."""
    shops = sv.SHOPS
    sv.SHOPS = [CEDAR]
    try:
        return sv.run(Site(page), URL, read_page=read_page)
    finally:
        sv.SHOPS = shops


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

    def test_the_faq_template_keeps_its_text_for_the_agent(self):
        page = parse_html(faq_html(), 'https://cedar.example/')
        self.assertIn('currently in stock?', page.text)
        self.assertIn('currently in stock?', page.visible_text)
        self.assertNotIn('in stock', page.statement_text.lower())


class FaqStockTests(unittest.TestCase):
    """N12: FAQ and question wording never overrides a structured "sold out"."""

    def assertSoldOut(self, card):
        self.assertIs(card.in_stock, False)
        self.assertEqual(card.tier, 'unavailable')
        self.assertEqual(sv.stock_gap(card), '')

    def test_n12_faq_accordion_heading_leaves_the_structured_sold_out(self):
        self.assertSoldOut(check(faq_html()))
        self.assertSoldOut(check(faq_html(), read_page=False))

    def test_questions_outside_an_faq_block_are_not_a_statement(self):
        for faq in (f'<h3>Is the {NAME} currently in stock?</h3>',
                    '<p>Do you have it in stock</p>',
                    '<p>Is this item in stock. Contact us.</p>',
                    f'<h3>هل {NAME} متوفر؟</h3>',
                    '<p>Questions? Ask us whether it is in stock?</p>'):
            with self.subTest(faq):
                self.assertSoldOut(check(faq_html(faq=faq)))

    def test_other_faq_markup_is_not_a_statement(self):
        for faq in ('<details><summary>Shipping</summary><p>Every item shown is in stock.</p></details>',
                    '<div itemscope itemtype="https://schema.org/FAQPage"><div itemscope '
                    'itemtype="https://schema.org/Question"><p>Stock?</p><div itemscope '
                    'itemtype="https://schema.org/Answer"><p>Availability: In stock</p></div></div></div>',
                    '<div class="product-help"><p>Availability: In stock</p></div>'):
            with self.subTest(faq):
                self.assertSoldOut(check(faq_html(faq=faq)))

    def test_a_shown_in_stock_statement_in_the_product_area_still_makes_it_uncertain(self):
        # #513 as intended: visible text and structured availability disagree, so the offer stays uncertain.
        for stock in ('<p class="product-availability">Availability: In stock</p>', '<p>In stock</p>'):
            with self.subTest(stock):
                card = check(faq_html(stock=stock))
                self.assertIsNone(card.in_stock)
                self.assertFalse(card.complete)
                self.assertIn('the page says "', sv.stock_gap(card))
                self.assertIn('while its structured data says sold out', sv.stock_gap(card))

    def test_a_faq_question_about_sold_out_does_not_doubt_a_structured_in_stock(self):
        faq = ('<div class="faq"><h3>What if the monitor is out of stock?</h3>'
               '<p>Check availability with our team for a restock date.</p></div>'
               '<p>What happens when it is sold out?</p>')
        card = check(faq_html('InStock', faq=faq))
        self.assertIs(card.in_stock, True)
        self.assertEqual(sv.stock_gap(card), '')

    def test_a_shown_out_of_stock_statement_still_doubts_a_structured_in_stock(self):
        card = check(faq_html('InStock', stock='<p class="stock">Availability: Out of stock</p>'))
        self.assertIsNone(card.in_stock)


class CompatibilityScopeTests(unittest.TestCase):
    """N14: a console a covered device works with is not a console request."""

    def test_compatibility_wording_is_not_out_of_scope(self):
        for text in (
                'Wireless gaming headset that works on both PS5 and PC, with a decent mic for Discord. New, under $150.',
                'gaming headset compatible with PS5, Xbox and Switch',
                'headphones that work with Xbox Series X',
                'a headset that supports PS5',
                'PS5-compatible wireless headset under $100',
                'PS5 and PC headset',
                'monitor for my PS5 and PC',
                'earbuds that play on Nintendo Switch',
                'sama3a gaming btemshe 3al PS5 w PC',
                'baddi headset compatible ma3 el Xbox',
                'sama3at lal PS5, ma3 mic mni7',
                'سماعة ألعاب متوافقة مع بلايستيشن 5',
                'سماعة لاسلكية تعمل على بلايستيشن والكمبيوتر',
                'شاشة للبلايستيشن 5'):
            with self.subTest(text):
                gate = classify(text)
                self.assertEqual(gate.excluded, [], text)
                self.assertTrue(gate.covered)
                self.assertEqual(notes(gate), '')

    def test_a_console_as_a_separate_item_stays_out_of_scope(self):
        for text in ('an iPhone 16 and a PS5', 'a PS5 and iPhone 16', 'headset w PS5', 'baddi sama3a w PS5',
                     'gaming headset for PS5 and PC, and an Xbox too', 'بدي سماعة و بلايستيشن'):
            with self.subTest(text):
                gate = classify(text)
                self.assertEqual(gate.excluded, ['consoles'], text)
                self.assertTrue(gate.covered)
        for text in ('I want a PS5', 'a console that works on PC', 'Xbox compatible with PC'):
            with self.subTest(text):
                gate = classify(text)
                self.assertIn('consoles', gate.excluded)
                self.assertFalse(gate.covered)


class RecordTests(unittest.TestCase):
    """``eval/run_scout.py`` keeps the scope gate's decision in the saved record."""

    def test_the_record_keeps_the_gate_decision_beside_the_price_scope(self):
        from eval.run_scout import report_record
        scout, _ = agent([])
        result = scout.run(dict(text='baddi PS5 Pro'))
        record = report_record(result, 'A', 'listed', 'catalogue')
        self.assertEqual(record['scope']['excluded'], ['consoles'])
        self.assertTrue(record['scope']['answer_now'])
        self.assertEqual(record['price_scope'], 'listed')
        self.assertEqual(record['search'], 'catalogue')

    def test_the_trace_view_reads_old_and_new_records(self):
        from eval.trace_view import _price_scope
        self.assertEqual(_price_scope(dict(scope='listed')), 'listed')
        self.assertEqual(_price_scope(dict(scope=dict(excluded=[]), price_scope='listed')), 'listed')
        self.assertIsNone(_price_scope(dict(scope=dict(excluded=[]))))


if __name__ == '__main__':
    unittest.main()
