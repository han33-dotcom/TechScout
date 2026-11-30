"""docs/grading/tool-contracts.md (#386) checked against the code, so the contract page cannot drift.

The page marks its contract tables with HTML comments (``<!-- tools -->``, ``<!-- error-codes -->``,
``<!-- fields:NAME -->`` ... ``<!-- /... -->``). Each check reads the backticked names in a table's first column
and compares them with what the code defines: the tool names the model may call and the tools dispatch, every
error code the scout's tools and readers can return, the fields of each schema, and the result fields each tool
returns when run offline against the synthetic shops of test_scout. No network, model or retailer is used.
"""
from __future__ import annotations

import dataclasses
import inspect
from pathlib import Path
import re
from typing import get_args
import unittest

from app.scout import catalog, web as web_mod
from app.scout.agent import MAX_DATA_BYTES, Step, ToolCall
from app.scout.catalog import CATALOG_MAX_AGE, LIVE_REASONS, SearchReport, ShopSearch
from app.scout.evidence import Evidence
from app.scout.server import MAX_CONVERSATION, RunRequest
from app.scout.tools import PAGE_CHARS, Tools
from app.scout.web import SafeWeb

from tests.test_scout import ALPHA, BETA, GAMMA, web
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real var/scout-catalog

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / 'docs' / 'grading' / 'tool-contracts.md'
SCOUT = ROOT / 'app' / 'scout'


def section(name: str) -> str:
    text = DOC.read_text(encoding='utf-8')
    start = text.index(f'<!-- {name} -->') + len(f'<!-- {name} -->')
    return text[start:text.index('<!-- /', start)]


def rows(name: str) -> list[tuple[set[str], str]]:
    """Each table row of a marked section: the backticked names in its first cell, and the row's text."""
    out = []
    for line in section(name).splitlines():
        if not line.startswith('|') or set(line) <= set('|- '):
            continue
        first = line.split('|')[1]
        names = set(re.findall(r'`([^`]+)`', first))
        if names:
            out.append((names, line))
    return out


def names(name: str) -> set[str]:
    return set().union(*(n for n, _ in rows(name)))


def documented(name: str) -> tuple[set[str], set[str]]:
    """All fields of a result table, and those marked optional ("Optional." in the meaning column)."""
    every, optional = set(), set()
    for n, line in rows(name):
        every |= n
        if '| Optional' in line:
            optional |= n
    return every, optional


def codes_in_code() -> set[str]:
    """Every error code the scout's tools and readers can produce, read from the source."""
    found = set()
    for path in SCOUT.glob('*.py'):
        src = path.read_text(encoding='utf-8')
        found |= set(re.findall(r"FetchError\(\s*'([A-Z0-9_]+)'", src))
        found |= set(re.findall(r"failures\[.+?\] = '([A-Z_]+)'", src))   # ShopSearch: SLOW
    web_src = (SCOUT / 'web.py').read_text(encoding='utf-8')
    found |= set(re.findall(r"super\(\).__init__\('([A-Z_]+)'", web_src))      # _SlowDown: RATE_LIMITED
    tools_src = (SCOUT / 'tools.py').read_text(encoding='utf-8')
    found |= set(re.findall(r"error='([^']+)'", tools_src))                     # tool-level codes
    found |= set(re.findall(r"getattr\(exc, 'code', '([^']+)'\)", tools_src))   # shop_info: bad_json
    return found


class ContractNamesTests(unittest.TestCase):
    def test_tools_match_the_schema_and_the_dispatch(self):
        schema = set(get_args(ToolCall.model_fields['tool'].annotation))
        dispatch = set(re.findall(r"tool == '(\w+)'", inspect.getsource(Tools.run_one)))
        self.assertEqual(names('tools'), schema)
        self.assertEqual(schema, dispatch)

    def test_error_codes_match_the_code(self):
        in_code, in_doc = codes_in_code(), names('error-codes')
        self.assertEqual(in_doc - in_code, set(), 'documented codes that the code no longer produces')
        self.assertEqual(in_code - in_doc, set(), 'codes in the code with no row on the contract page')
        # The codes after which open and search fall back to the Shopify storefront are all documented.
        from app.scout.storefronts import NOT_OFFERED
        self.assertLessEqual(set(NOT_OFFERED), in_doc)

    def test_schema_fields_match(self):
        self.assertEqual(names('fields:Step'), set(Step.model_fields))
        self.assertEqual(names('fields:ToolCall'), set(ToolCall.model_fields))
        self.assertEqual(names('fields:RunRequest'), set(RunRequest.model_fields))
        self.assertEqual(names('fields:SearchReport'), {f.name for f in dataclasses.fields(SearchReport)})

    def test_freshness_values_match(self):
        self.assertEqual(names('freshness'), set(LIVE_REASONS))

    def test_limits_quoted_on_the_page_match_the_code(self):
        text = DOC.read_text(encoding='utf-8')
        caps = inspect.signature(SafeWeb.__init__).parameters
        for value, words in ((CATALOG_MAX_AGE.total_seconds() / 3600, 'fresh for 36 hours'),
                             (MAX_DATA_BYTES, '88,000 bytes'), (PAGE_CHARS, '3,500 characters'),
                             (caps['run_cap'].default, 'per-run (220)'), (caps['per_host_cap'].default, 'per-shop (40)'),
                             (MAX_CONVERSATION, '4,000 characters'),
                             (catalog.REFETCH_AFTER.total_seconds() / 3600, 'over 20 h ago'),
                             (web_mod.SLOWDOWN_REST_S / 60, '10-minute rest')):
            number = re.search(r'\d[\d,]*', words).group().replace(',', '')
            self.assertEqual(float(number), float(value), words)
            self.assertIn(words, text)
        self.assertEqual(RunRequest.model_fields['text'].metadata[-1].max_length, 1500)
        self.assertEqual(Step.model_fields['calls'].metadata[-1].max_length, 6)
        self.assertEqual(ToolCall.model_fields['query'].metadata[-1].max_length, 120)


class ToolResultFieldTests(unittest.TestCase):
    """Each tool run offline against the synthetic shops returns exactly the documented fields."""

    def setUp(self):
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)
        w = web()
        self.tools = Tools(w, ShopSearch(w, [ALPHA, BETA, GAMMA]), Evidence())

    def result(self, **call):
        out = self.tools.run_one(call)
        self.assertEqual(set(out), {'call', 'result'})
        return out['result']

    def check(self, table: str, results: list[dict]):
        every, optional = documented(table)
        seen = set()
        for r in results:
            self.assertNotIn('error', r, r)
            self.assertLessEqual(set(r), every, f'{table}: fields not on the contract page')
            seen |= set(r)
        self.assertEqual(every - optional - seen, set(), f'{table}: documented fields the tool did not return')

    def test_search(self):
        found = self.result(tool='search', query='sony wh-ch520')
        self.assertTrue(found['details'])
        self.check('fields:search', [found])

    def test_open_product_and_page(self):
        product = self.result(tool='open', url='https://alpha.example/products/sony-ch520')
        jsonld = self.result(tool='open', url='https://gamma.example/p/ipad')
        page = self.result(tool='open', url='https://alpha.example/')   # no structured product data
        self.assertEqual((product['kind'], jsonld['kind'], page['kind']), ('product', 'product', 'page'))
        self.assertEqual((product['source'], jsonld['source']), ('shopify_product_js', 'schema_org_jsonld'))
        self.assertTrue(page['obs'].startswith('T'))
        self.check('fields:open', [product, jsonld, page])

    def test_read(self):
        with_terms = self.result(tool='read', url='https://alpha.example/pages/shipping', terms=['Beirut'])
        without = self.result(tool='read', url='https://alpha.example/pages/shipping')
        self.assertTrue(with_terms['snippets'])
        self.assertIn('text', without)
        self.check('fields:read', [with_terms, without])

    def test_shop_info(self):
        info = self.result(tool='shop_info', shop_ids=['alpha'])
        self.assertEqual([f['source'] for f in info['facts']], ['shop meta.json', 'home page'])
        self.check('fields:shop_info', [info])

    def test_errors_have_a_code_and_fixed_wording_only(self):
        cases = [(dict(tool='search', query='x'), 'empty_query'),
                 (dict(tool='open', url='https://elsewhere.example/p'), 'OUT_OF_DIRECTORY'),
                 (dict(tool='read', url='https://alpha.example/private/page'), 'ROBOTS'),
                 (dict(tool='open', url='https://alpha.example/cart'), 'DENIED_PATH'),
                 (dict(tool='read', url='http://alpha.example/pages/shipping'), 'BAD_URL'),
                 (dict(tool='shop_info', shop_ids=['nowhere']), 'unknown_shop'),
                 (dict(tool='buy'), 'unknown tool')]
        documented_codes = names('error-codes')
        for call, code in cases:
            r = self.result(**call)
            self.assertEqual(r['error'], code, call)
            self.assertIn(code, documented_codes)
            self.assertLessEqual(set(r), {'error', 'reason', 'known'}, call)
        self.assertEqual([c['ok'] for c in self.tools.calls], [False] * len(cases))
        self.assertEqual([c['error'] for c in self.tools.calls], [code for _, code in cases])


if __name__ == '__main__':
    unittest.main()
