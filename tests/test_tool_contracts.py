"""docs/tool-contracts.md checked against the code, so the contract page cannot drift.

The page marks its contract tables with HTML comments (``<!-- error-codes -->``, ``<!-- fields:NAME -->`` ...
``<!-- /... -->``). Each check reads the backticked names in a table's first column and compares them with what the code
defines: every error code the shop tools and readers can return, and the result fields each tool returns when run
offline against the synthetic shops of test_scout. The Agentic engine's own tables are checked in
test_agentic_contracts. No network, model or retailer is used.
"""
from __future__ import annotations

import dataclasses
import inspect
from pathlib import Path
import re
import unittest

from app.catalogue import search as catalog
from app.reading import safe_web as web_mod
from app.catalogue.search import CATALOG_MAX_AGE, SearchReport, ShopSearch
from app.engine.evidence import Evidence
from app.engine.tools import PAGE_CHARS, Tools
from app.reading.safe_web import FetchError, SafeWeb

from tests.test_scout import ALPHA, BETA, GAMMA, web
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real var/scout-catalog

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / 'docs' / 'tool-contracts.md'
APP = ROOT / 'app'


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
    for path in APP.rglob('*.py'):
        src = path.read_text(encoding='utf-8')
        found |= set(re.findall(r"FetchError\(\s*'([A-Z0-9_]+)'", src))
        found |= set(re.findall(r"failures\[.+?\] = '([A-Z_]+)'", src))   # ShopSearch: SLOW
    web_src = (APP / 'reading' / 'safe_web.py').read_text(encoding='utf-8')
    found |= set(re.findall(r"super\(\).__init__\('([A-Z_]+)'", web_src))      # _SlowDown: RATE_LIMITED
    tools_src = (APP / 'engine' / 'tools.py').read_text(encoding='utf-8')
    found |= set(re.findall(r"error='([^']+)'", tools_src))                     # tool-level codes
    return found


class ContractNamesTests(unittest.TestCase):
    def test_error_codes_match_the_code(self):
        in_code, in_doc = codes_in_code(), names('error-codes')
        self.assertEqual(in_doc - in_code, set(), 'documented codes that the code no longer produces')
        self.assertEqual(in_code - in_doc, set(), 'codes in the code with no row on the contract page')
        # The codes after which open and search fall back to the Shopify storefront are all documented.
        from app.reading.storefronts import NOT_OFFERED
        self.assertLessEqual(set(NOT_OFFERED), in_doc)

    def test_search_report_fields_match(self):
        self.assertEqual(names('fields:SearchReport'), {f.name for f in dataclasses.fields(SearchReport)})

    def test_freshness_values_match(self):
        said = set(re.findall(r"return '([a-z]+)'", inspect.getsource(ShopSearch.freshness)))
        self.assertEqual(names('freshness'), said)

    def test_limits_quoted_on_the_page_match_the_code(self):
        text = DOC.read_text(encoding='utf-8')
        caps = inspect.signature(SafeWeb.__init__).parameters
        for value, words in ((CATALOG_MAX_AGE.total_seconds() / 3600, 'fresh for 36 hours'),
                             (PAGE_CHARS, '3,500 characters'),
                             (caps['run_cap'].default, 'per-run (220)'), (caps['per_host_cap'].default, 'per-shop (40)'),
                             (catalog.REFETCH_AFTER.total_seconds() / 3600, 'over 20 h ago'),
                             (web_mod.SLOWDOWN_REST_S / 60, '10-minute rest')):
            number = re.search(r'\d[\d,]*', words).group().replace(',', '')
            self.assertEqual(float(number), float(value), words)
            self.assertIn(words, text)


class ToolResultFieldTests(unittest.TestCase):
    """Each tool run offline against the synthetic shops returns exactly the documented fields."""

    def setUp(self):
        web_mod._SLOWED.clear()
        self.addCleanup(web_mod._SLOWED.clear)
        w = web()
        self.tools = Tools(w, ShopSearch(w, [ALPHA, BETA, GAMMA]), Evidence())

    def check(self, table: str, results: list[dict]):
        every, optional = documented(table)
        seen = set()
        for r in results:
            self.assertNotIn('error', r, r)
            self.assertLessEqual(set(r), every, f'{table}: fields not on the contract page')
            seen |= set(r)
        self.assertEqual(every - optional - seen, set(), f'{table}: documented fields the tool did not return')

    def test_search(self):
        found = self.tools.search('sony wh-ch520', None)
        self.check('fields:search', [found])

    def test_open_product_and_page(self):
        product = self.tools.open('https://alpha.example/products/sony-ch520')
        jsonld = self.tools.open('https://gamma.example/p/ipad')
        page = self.tools.open('https://alpha.example/')   # no structured product data
        self.assertEqual((product['kind'], jsonld['kind'], page['kind']), ('product', 'product', 'page'))
        self.assertEqual((product['source'], jsonld['source']), ('shopify_product_js', 'schema_org_jsonld'))
        self.assertTrue(page['obs'].startswith('T'))
        self.check('fields:open', [product, jsonld, page])

    def test_errors_have_a_code_and_fixed_wording_only(self):
        documented_codes = names('error-codes')
        empty = self.tools.search('x', None)
        self.assertEqual((empty['error'], set(empty)), ('empty_query', {'error', 'reason'}))
        self.assertIn('empty_query', documented_codes)
        # The shops list devices in English: an Arabic search says so, instead of finding nothing or, from the "16", junk.
        before = self.tools.web.requests
        for query in ('آيفون ١٦', 'ايفون 16', 'سماعات sony'):
            arabic = self.tools.search(query, None)
            self.assertEqual((arabic['error'], set(arabic)), ('not_in_english', {'error', 'reason'}))
        self.assertEqual(self.tools.web.requests, before)
        self.assertIn('not_in_english', documented_codes)
        for url, code in (('https://elsewhere.example/p', 'OUT_OF_DIRECTORY'),
                          ('https://alpha.example/private/page', 'ROBOTS'),
                          ('https://alpha.example/cart', 'DENIED_PATH'),
                          ('http://alpha.example/pages/shipping', 'BAD_URL')):
            with self.assertRaises(FetchError) as ctx:
                self.tools.open(url)
            self.assertEqual(ctx.exception.code, code, url)
            self.assertIn(code, documented_codes)


if __name__ == '__main__':
    unittest.main()
