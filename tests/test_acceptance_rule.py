"""The accept-or-review rule of docs/grading/acceptance-threshold.md (#381), checked against the scout's
real output structures. Offline: synthetic shops and listings only, no model, no retailer.

``classify`` is the reference implementation of the rule. It reads the published run result
(``RunResult.public()``, offers from ``CheckedOffer.public()``), the record the run files store and the
buyer page renders, so it can be applied unchanged to recorded holdout-20 runs in #381's second part.
"""
from dataclasses import fields
from decimal import Decimal
import unittest

from app.scout.agent import RunResult
from app.scout.evidence import Evidence
from app.scout.server import PAGE
from app.scout.shops import Shop
from app.scout.storefronts import Product, Variant
from app.scout.verify import CheckedOffer, check_offers
from tests.test_scout import NOW, SHOPS as BASE_SHOPS, claim, final, product_obs

# A third reviewed Lebanese shop; 'gamma' stays outside the directory (a buyer's own link).
DELTA = Shop('delta', 'Delta Shop', 'https://delta.example', platform='shopify', country='LB', city='Jounieh',
             currency='USD', provenance='test')
SHOPS = dict(BASE_SHOPS, delta=DELTA)

ACCEPT, REVIEW = 'accept', 'review'
REVIEWED_SELLER = 'Lebanese shop in the reviewed directory'

# Every field the rule reads, as named in section 5 of the doc.
RUN_FIELDS = ('status', 'fallback', 'warnings', 'offers')
OFFER_FIELDS = ('tier', 'complete', 'identity', 'in_stock', 'price', 'currency', 'condition', 'gaps',
                'seller_basis', 'shop_id')


def classify(result: dict) -> tuple[str, list[str]]:
    """``('accept', [])`` when the buyer can act on the first offer directly, else ``('review', reasons)``."""
    reasons = []
    if result['status'] != 'offers':
        reasons.append(f"status is {result['status']}")
    if result['fallback']:
        reasons.append('fallback answer')
    if any('not verified' in w for w in result['warnings']):
        reasons.append('summary amounts not verified')
    offers = result['offers']
    if not offers:
        return REVIEW, reasons or ['no offer']
    o = offers[0]
    if o['tier'] != 'best':
        reasons.append(f"first offer tier is {o['tier']}")
    if not o['complete']:
        reasons.append('not fully checked')
    if o['identity'] != 'exact':
        reasons.append(f"identity is {o['identity']}")
    if o['in_stock'] is not True:
        reasons.append('stock not confirmed' if o['in_stock'] is None else 'out of stock')
    if o['price'] is None or (o['currency'] or '').upper() != 'USD':
        reasons.append('no USD price')
    if o['condition'] != 'new':
        reasons.append('condition not stated' if o['condition'] == 'unknown' else f"condition is {o['condition']}")
    if o['gaps']:
        reasons.append('gaps: ' + '; '.join(o['gaps']))
    if REVIEWED_SELLER not in o['seller_basis']:
        reasons.append('seller not in the reviewed directory')
    shops = {x['shop_id'] for x in offers if x['tier'] == 'best' and x['price'] is not None}
    if len(shops) < 2:
        reasons.append('only one shop matched')
    return (REVIEW, reasons) if reasons else (ACCEPT, [])


def listing(shop: str, price: str, *, condition: str | None = 'Brand New', available=True, title=None):
    options = {'Color': 'Black'}
    if condition:
        options['Condition'] = condition
    v = Variant('11', 'Black' + (f' / {condition}' if condition else ''), options, Decimal(price),
                currency='USD', available=available)
    return Product(shop, f'{shop.title()} Shop', 'shopify', '1', title or 'Apple iPhone 16 128GB Black',
                   f'https://{shop}.example/products/iphone-16', 'shopify_product_js',
                   f'https://{shop}.example/products/iphone-16.js', 'h' * 64, NOW, variants=[v])


REQ = dict(text='Cheapest new iPhone 16 128GB black', category='phone')


def run(products, *, quotes=None, warnings=(), status='offers', fallback=False, kind='exact') -> dict:
    """A published run result whose offers come from the real checker over synthetic listings."""
    ev = Evidence()
    claims = []
    for i, p in enumerate(products):
        obs = product_obs(ev, p)
        quote = (quotes or {}).get(i, 'Brand New')
        claims.append(claim(obs.obs_id, condition_quote=quote))
    offers = check_offers(final(claims, kind=kind), ev, SHOPS, REQ)
    result = RunResult('r1', REQ, status, 'summary', None, offers, [], [], [], [], 0, 1.0,
                       {'settled_usd': '0', 'uncertain_usd': '0'}, fallback=fallback, warnings=list(warnings))
    return result.public()


class FieldsExistTests(unittest.TestCase):
    def test_every_field_the_rule_names_is_in_the_scouts_output(self):
        offer_fields = {f.name for f in fields(CheckedOffer)}
        run_fields = {f.name for f in fields(RunResult)}
        for name in OFFER_FIELDS:
            self.assertIn(name, offer_fields, name)
        for name in RUN_FIELDS:
            self.assertIn(name, run_fields, name)
        published = run([listing('alpha', '829.00'), listing('beta', '849.00')])
        for name in RUN_FIELDS:
            self.assertIn(name, published, name)
        for offer in published['offers']:
            for name in OFFER_FIELDS:
                self.assertIn(name, offer, name)

    def test_the_buyer_page_renders_the_fields_the_rule_reads(self):
        # #589: `complete` and `seller_basis` stay in the saved run; the card no longer shows them.
        for name in ('tier', 'identity', 'in_stock', 'price', 'currency', 'condition', 'gaps'):
            self.assertIn(f'o.{name}', PAGE, name)
        for name in ('status', 'warnings', 'fallback'):
            self.assertIn(f'r.{name}', PAGE, name)
        for label in ('Exact match', 'In stock online', 'New (stated by shop)',
                      'Condition not stated', 'Best matches'):
            self.assertIn(label, PAGE, label)

    def test_the_wordings_the_rule_matches_come_from_the_checker(self):
        seller = run([listing('alpha', '829.00')])['offers'][0]['seller_basis']
        self.assertIn(REVIEWED_SELLER, seller)


class RuleTests(unittest.TestCase):
    def test_accept_two_reviewed_shops_exact_new_in_stock(self):
        result = run([listing('alpha', '829.00'), listing('beta', '849.00')])
        self.assertEqual(result['offers'][0]['price'], '829.00')
        self.assertEqual(classify(result), (ACCEPT, []))

    def test_review_when_condition_is_not_stated(self):
        result = run([listing('alpha', '829.00', condition=None), listing('beta', '849.00', condition=None)],
                     quotes={0: None, 1: None})
        verdict, reasons = classify(result)
        self.assertEqual(verdict, REVIEW)
        self.assertTrue(result['offers'][0]['complete'])   # verified under contract v2, still review for the buyer
        self.assertIn('condition not stated', reasons)

    def test_review_when_only_one_shop_matched(self):
        verdict, reasons = classify(run([listing('alpha', '829.00')]))
        self.assertEqual((verdict, reasons), (REVIEW, ['only one shop matched']))

    def test_review_when_the_price_is_an_outlier(self):
        result = run([listing('alpha', '9.00'), listing('beta', '829.00'), listing('delta', '849.00')])
        cheap = next(o for o in result['offers'] if o['price'] == '9.00')
        self.assertFalse(cheap['complete'])
        self.assertTrue(any('far below' in g or 'not a believable price' in g for g in cheap['gaps']))
        # The checker already ranks it after the fully checked offers; shown first, it still goes to review.
        self.assertNotEqual(result['offers'][0]['price'], '9.00')
        verdict, reasons = classify(dict(result, offers=[cheap] + [o for o in result['offers'] if o is not cheap]))
        self.assertEqual(verdict, REVIEW)
        self.assertIn('not fully checked', reasons)

    def test_review_for_a_buyer_link_from_an_unreviewed_seller(self):
        result = run([listing('gamma', '799.00'), listing('alpha', '829.00'), listing('beta', '849.00')])
        offer = next(o for o in result['offers'] if o['shop_id'] == 'gamma')
        self.assertIn('outside the directory', offer['seller_basis'])
        self.assertIn('seller location not established', offer['gaps'])
        verdict, reasons = classify(dict(result, offers=[offer] + [o for o in result['offers'] if o is not offer]))
        self.assertEqual(verdict, REVIEW)
        self.assertIn('seller not in the reviewed directory', reasons)

    def test_review_when_out_of_stock_or_stock_unknown(self):
        for available, reason in ((False, 'out of stock'), (None, 'stock not confirmed')):
            result = run([listing('alpha', '829.00', available=available), listing('beta', '849.00', available=available)])
            verdict, reasons = classify(result)
            self.assertEqual(verdict, REVIEW, available)
            self.assertIn(reason, reasons)

    def test_review_for_a_used_listing(self):
        result = run([listing('alpha', '600.00', condition='Used'), listing('beta', '620.00', condition='Used')])
        verdict, _ = classify(result)
        self.assertEqual(verdict, REVIEW)

    def test_review_for_a_close_alternative(self):
        result = run([listing('alpha', '829.00', title='Apple iPhone 16 Plus 128GB Black'),
                      listing('beta', '849.00', title='Apple iPhone 16 Plus 128GB Black')])
        self.assertNotEqual(result['offers'][0]['identity'], 'exact')
        self.assertEqual(classify(result)[0], REVIEW)

    def test_review_for_unverified_summary_amounts_clarify_refusal_and_fallback(self):
        two = [listing('alpha', '829.00'), listing('beta', '849.00')]
        cases = (dict(warnings=['The model summary mentioned amounts that were not verified: USD 700']),
                 dict(status='clarify'), dict(status='no_match'), dict(status='impossible'), dict(fallback=True))
        for case in cases:
            self.assertEqual(classify(run(two, **case))[0], REVIEW, case)
        self.assertEqual(classify(run([], status='no_match'))[0], REVIEW)


if __name__ == '__main__':
    unittest.main()
