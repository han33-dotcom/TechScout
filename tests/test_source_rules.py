"""The reviewed source rules: which URLs a capability allows, and the one fixed delivery-quote request. Offline."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pydantic import ValidationError

from app.contracts import SourcePolicy
from app.quote_capabilities import (
    QuoteCapability, active_quote_routes, quote_url, storefront_body, storefront_request_allowed,
)
from app.source_registry import DEFAULT_REGISTRY, get_active_source

ROOT = Path(__file__).resolve().parents[1]
HOST = 'https://alpha.example'
SEARCH = HOST + '/api/products/search?q=ThinkPad%20T14&type=product'
VARIANT = HOST + '/api/products/x1-carbon?variant=834'
PAGE = HOST + '/catalog/laptops?page=1&limit=10'
QUOTE = HOST + '/api/2025-01/graphql.json'


def route(**changes):
    rule = {'capability_id': 'alpha-quote', 'version': '1', 'host': 'alpha.example',
            'protocol': 'shopify_storefront_cart', 'api_version': '2025-01', 'status': 'active',
            'destination_detail': 'city', 'currency': 'USD', 'max_quantity': 2,
            'review': {'basis': 'Synthetic store for offline tests', 'evidence': ['https://alpha.example/'],
                       'reviewed_at': '2026-11-26'}}
    rule.update(changes)
    return rule


def rule_of(**changes):
    return QuoteCapability.model_validate(route(**changes))


class SourceRuleTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / 'sources.json'
        self.source = json.loads((ROOT / 'tests/fixtures/source-capabilities.json').read_text('utf-8'))['sources'][0]

    def use(self, source):
        self.path.write_text(json.dumps({'schema_version': 1, 'live_release': {'admitted_source_ids': [source['id']]},
                                         'sources': [source]}), encoding='utf-8')

    def rules(self, source=None):
        policy = SourcePolicy.model_validate(source or self.source)
        return {r.capability_id: r for r in policy.endpoint_capabilities}

    def test_only_the_reviewed_urls_match(self):
        rules = self.rules()
        for rule, url in (('product-search', SEARCH), ('product-search', SEARCH.replace('%20', '+')),
                          ('variant-details', VARIANT), ('catalog-page', PAGE)):
            self.assertTrue(rules[rule].matches(url), url)
        bad = [SEARCH + '&q=second', SEARCH + '&action=checkout', SEARCH + '&_method=POST', SEARCH + '&extra=1',
               SEARCH + ';add-to-cart=1', SEARCH + '#ignored', SEARCH.replace('T14', '%2520junk'),
               SEARCH.replace('ThinkPad%20T14', 'x' * 49), SEARCH.replace('ThinkPad%20T14', 'Checkout'),
               SEARCH.replace('&type=product', ''), SEARCH.replace('/products/', '/products/../products/'),
               SEARCH.replace('alpha.example', 'evil.example'), SEARCH.replace('alpha.example', '127.0.0.1'),
               SEARCH.replace('alpha.example', 'user@alpha.example'), SEARCH.replace('https://', 'http://')]
        for url in bad:
            with self.subTest(url):
                self.assertFalse(rules['product-search'].matches(url))
        for value in ('0', '-2', '001', '1.0', '1e3', '1000000000000'):
            self.assertFalse(rules['variant-details'].matches(VARIANT.replace('834', value)), value)
        for a, b in (('page=1', 'page=6'), ('page=1', 'page=0'), ('limit=10', 'limit=21'), ('laptops', 'cameras')):
            self.assertFalse(rules['catalog-page'].matches(PAGE.replace(a, b)), b)

    def test_malformed_capabilities_fail_closed(self):
        cases = (
            lambda r: r.update(host='evil.example'),
            lambda r: r.update(host='*.example'),
            lambda r: r.update(path=['api', '*']),
            lambda r: r.update(path=['api', '{arbitrary_url}']),
            lambda r: r.update(path=['api', 'checkout']),
            lambda r: r.update(operation='post'),
            lambda r: r.update(url_template='https://alpha.example/{anything}'),
            lambda r: r['query'][0].update(name='_method'),
            lambda r: r['query'][0].update(name='addToCart'),
            lambda r: r['query'][0].update(name='Type'),  # differs from 'type' only in case
            lambda r: r['query'][0].update(parameter={'kind': 'integer', 'minimum': 6, 'maximum': 5}),
            lambda r: r['query'][1].update(parameter={'kind': 'choice', 'values': ['cart']}),
            lambda r: r['query'].append(deepcopy(r['query'][0])),
        )
        for index, mutate in enumerate(cases):
            with self.subTest(case=index):
                candidate = deepcopy(self.source)
                mutate(candidate['endpoint_capabilities'][0])
                self.use(candidate)
                with self.assertRaises(PermissionError):
                    get_active_source('alpha', self.path)
                with self.assertRaises(ValidationError):
                    SourcePolicy.model_validate(candidate)

    def test_camel_case_query_names_match_exactly(self):
        candidate = deepcopy(self.source)
        candidate['endpoint_capabilities'][1]['query'][0]['name'] = 'variantId'
        rule = self.rules(candidate)['variant-details']
        self.assertTrue(rule.matches(VARIANT.replace('variant=', 'variantId=')))
        for name in ('variant=', 'variantid=', 'VariantId='):
            self.assertFalse(rule.matches(VARIANT.replace('variant=', name)))

    def test_an_unsafe_quote_route_is_refused(self):
        for change in (dict(host='beta.example'), dict(protocol='checkout'), dict(status='live'),
                       dict(api_version='latest'), dict(max_quantity=6), dict(path='/cart/{id}'),
                       dict(token_env='PATH')):
            with self.subTest(change), self.assertRaises(ValidationError):
                SourcePolicy.model_validate(self.source | {'quote_capabilities': [route(**change)]})

    def test_the_quote_request_is_fixed_by_the_route(self):
        body = storefront_body(rule_of(), '4101', 1, city='Beirut')
        self.assertEqual(quote_url(rule_of()), QUOTE)
        self.assertTrue(storefront_request_allowed(rule_of(), QUOTE, body))
        self.assertFalse(storefront_request_allowed(rule_of(), QUOTE.replace('2025-01', '2024-10'), body))
        self.assertFalse(storefront_request_allowed(rule_of(), QUOTE, body.replace(b'cartCreate', b'checkoutCreate')))
        for call in (lambda: storefront_body(rule_of(), 'sku-1', 1, city='Beirut'),
                     lambda: storefront_body(rule_of(), '4101', 3, city='Beirut'),
                     lambda: storefront_body(rule_of(), '4101', 1, city='')):
            with self.assertRaises(ValueError):
                call()

    def test_no_real_quote_route_is_active(self):
        [rule] = SourcePolicy.model_validate(get_active_source('itworks')).quote_capabilities
        self.assertEqual(rule.status, 'pending_live_check')
        self.assertEqual(active_quote_routes(DEFAULT_REGISTRY), {})


if __name__ == '__main__':
    unittest.main()
