"""Weekly shop discovery (#434): find candidate Lebanese electronics shops; the admission contract decides.

A round has four steps:

1. **Find.** Each source adapter returns ``Found`` rows tagged with the source: shop directories (One Souq's
   store list, LebTech's shop list, brand "where to buy" pages), certificate-transparency logs (crt.sh),
   team suggestions (issues labelled ``shop-suggestion``), Brave web searches and SerpAPI Google Maps and
   Google searches. Directory and log pages are read through ``SafeWeb`` (robots.txt obeyed, paced, bot
   challenges never bypassed). Pages and search results are data: only fixed patterns are matched against
   them and only hosts and names are kept; nothing in them is followed as an instruction.
2. **Deduplicate.** Rows are merged by host. A host already in the shop directory, on the blocked list, with
   an evidence record (every candidate ever checked has one, #556) or named in a ``shop-review`` issue is
   skipped, and so are hosts that are not shops (social networks, marketplaces, search engines).
3. **Admit by code.** Up to ``max_collect`` candidates (most sources first) go through the admission
   contract's own public functions: ``Collector.collect`` reads the evidence and ``decide`` re-derives every
   check. The agent never decides that a shop is admitted. Shop reads are booked in the shared ledger
   like catalogue reads, so the standard per-shop limits apply.
4. **Record.** Every checked candidate's evidence goes into the shop directory database (#556). A shop that
   passes goes on trial there at once, with no pull request; one that clearly fails is recorded as rejected
   (#575); an unclear one becomes a candidate with a ``shop-review`` issue, decided by a team member with the Shop decision
   workflow. A candidate whose reads were rate-limited is retried next round.

Paid searches are reserved in the shared ledger before they are sent (``discovery:<ISO week>`` scope, at
most ``DISCOVERY_WEEKLY_SEARCHES`` a week), and SerpAPI's remaining plan searches are read from its
``account.json`` (which uses no search) first. API keys only go into the request; they are never printed,
logged or written to the report.

``--dry-run`` reads the free directory sources and plans the searches, but makes no paid call, no ledger
entry, no admission read and no GitHub change.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
import html as html_lib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Callable, Iterable
from urllib.parse import quote, urlsplit

from app.shops import admission as adm
from app.shops import directory as shop_dir
from app.reading.safe_web import LEDGER_CODES, FetchError, SafeWeb

ROOT = adm.ROOT
CONFIG_PATH = ROOT / 'config' / 'shop-discovery.json'
ROUND_MAX_SEARCHES = 60        # one round; the ledger's weekly scope caps the week at 100
SERP_MAX_PER_ROUND = 12        # SerpAPI: Maps and a few high-value Google queries (~50 a month)
SERP_SPARE = 5                 # plan searches left untouched on SerpAPI for manual checks
MAX_COLLECT = 40               # candidates read through the admission contract in one round
MAX_ISSUES = 15                # shop-review issues opened in one round; the rest are listed in the report
SEARCH_SECONDS = 20            # ledger bound for one search exchange
BRAVE_INTERVAL_S = 1.1         # Brave's plan allows one query a second
RESULTS_PER_SEARCH = 20
MAX_ROWS_PER_PAGE = 500        # rows kept from one directory page
NAME_CHARS = 80
# Catalogue runs start at 01:17 UTC and usually end by 02:30; live discovery reads keep clear of them.
CATALOGUE_HOURS_UTC = ((0, 50), (2, 45))
HOST = re.compile(r'^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$')
URL_IN_TEXT = re.compile(r'https?://[^\s<>()\[\]"\'`]{4,300}', re.IGNORECASE)
BARE_DOMAIN = re.compile(r'(?<![@\w.-])((?:[a-z0-9-]{1,63}\.)+(?:com|net|org|shop|store|lb|co|me|io|online|tech))'
                         r'(?![\w-])', re.IGNORECASE)


# ---- what the sources find ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Found:
    """One row from a source: a shop's address (and its name when the source gives one)."""
    source: str
    url: str
    name: str | None = None
    ref: str | None = None      # where it was found: a directory page, a query, an issue URL


@dataclass
class Candidate:
    host: str                   # bare host (no www.)
    origin: str                 # https://host as the source gave it
    name: str | None = None
    sources: list[str] = field(default_factory=list)
    refs: list[dict] = field(default_factory=list)

    @property
    def priority(self) -> tuple:
        directory = any(s in DIRECTORY_SOURCES for s in self.sources)
        return (-len(set(self.sources)), not directory, not self.host.endswith('.lb'), self.host)


DIRECTORY_SOURCES = frozenset({'onesouq', 'lebtech', 'brand', 'team'})


def host_of(url: str) -> str | None:
    """The bare host of a public https/http address, or None when it is not a plausible shop host."""
    try:
        parts = urlsplit(url.strip() if '://' in url else 'https://' + url.strip())
    except ValueError:
        return None
    host = (parts.hostname or '').lower().rstrip('.')
    if parts.scheme not in ('http', 'https') or not HOST.match(host) or parts.port not in (None, 443, 80):
        return None
    return host.removeprefix('www.')


def merge(rows: Iterable[Found]) -> list[Candidate]:
    """Rows merged by bare host; each candidate keeps every source that found it."""
    by_host: dict[str, Candidate] = {}
    for row in rows:
        host = host_of(row.url)
        if host is None:
            continue
        raw_host = (urlsplit(row.url if '://' in row.url else 'https://' + row.url).hostname or '').lower()
        cand = by_host.get(host)
        if cand is None:
            cand = by_host[host] = Candidate(host=host, origin=f'https://{raw_host or host}')
        if row.source not in cand.sources:
            cand.sources.append(row.source)
        if row.name and not cand.name:
            cand.name = clean_name(row.name)
        if len(cand.refs) < 5:
            cand.refs.append(dict(source=row.source, ref=row.ref))
    return list(by_host.values())


def clean_name(text: str) -> str | None:
    name = re.sub(r'\s+', ' ', html_lib.unescape(text)).strip()[:NAME_CHARS]
    return name or None


# ---- deduplication -----------------------------------------------------------------------------------
@dataclass
class Known:
    """Hosts and names the round must not propose again, each with the reason."""
    hosts: dict[str, str] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    not_shops: tuple[str, ...] = ()

    @classmethod
    def from_repo(cls, *, registry: list[dict], blocked: list[dict], evidence_dir: Path,
                  reviewed: Iterable[str] = (), not_shops: Iterable[str] = ()) -> 'Known':
        known = cls(not_shops=tuple(h.lower() for h in not_shops))
        for shop in registry:
            known.hosts.setdefault(adm.bare_host(shop.get('origin', '')), f"in the registry as {shop.get('shop_id')}")
            key = adm.name_key(shop.get('name', ''))
            if len(key) >= 4:
                known.names.setdefault(key, f"in the registry as {shop.get('shop_id')}")
        for item in blocked:
            known.hosts[adm.bare_host(str(item.get('host', '')))] = 'on the blocked list'
        for path in sorted(Path(evidence_dir).glob('*.json')):
            try:
                record = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if isinstance(record, dict) and record.get('origin'):
                known.hosts.setdefault(adm.bare_host(record['origin']), f'has an evidence record ({path.name})')
        for host in reviewed:
            known.hosts.setdefault(host, 'already named in a shop-review issue')
        return known

    def reason(self, cand: Candidate) -> str | None:
        if cand.host in self.hosts:
            return self.hosts[cand.host]
        if any(cand.host == h or cand.host.endswith('.' + h) for h in self.not_shops):
            return 'not a shop site (social network, marketplace, search engine or brand site)'
        key = adm.name_key(cand.name or '')
        if len(key) >= 4 and key in self.names:
            return self.names[key]
        return None

    def add(self, cand: Candidate, reason: str) -> None:
        self.hosts[cand.host] = reason
        key = adm.name_key(cand.name or '')
        if len(key) >= 4:
            self.names[key] = reason


# ---- free sources ------------------------------------------------------------------------------------
class DirectoryPages:
    """Shop directory pages (store lists, brand reseller pages, comparison sites), one configured regex
    each, with named groups ``url`` or ``host`` and optionally ``name``. Read through SafeWeb."""

    def __init__(self, web: SafeWeb, entries: list[dict]):
        self.web, self.entries = web, [e for e in entries if e.get('enabled', True) and e.get('url')]

    def find(self, errors: list[dict]) -> list[Found]:
        rows: list[Found] = []
        for entry in self.entries:
            pattern = re.compile(entry['pattern'], re.IGNORECASE | re.DOTALL)
            try:
                page = self.web.get(entry['url'], accept='html')
            except FetchError as exc:
                errors.append(dict(source=entry['source'], ref=entry['url'], error=exc.code))
                continue
            # Next.js pages embed their data as escaped JSON; unescape quotes so one pattern fits both.
            text = page.text().replace('\\"', '"')
            kept = 0
            for m in pattern.finditer(text):
                groups = m.groupdict()
                url = groups.get('url') or (f"https://{groups['host']}" if groups.get('host') else None)
                if not url:
                    continue
                rows.append(Found(entry['source'], html_lib.unescape(url), groups.get('name'), entry['url']))
                kept += 1
                if kept >= MAX_ROWS_PER_PAGE:
                    break
        return rows


class CertificateLogs:
    """New ``.lb`` and shop-like hosts from certificate-transparency logs (crt.sh), through SafeWeb.

    crt.sh's robots.txt disallowed every path on 30 Nov 2026, so SafeWeb refuses these reads (``ROBOTS``) and
    the round reports the source as refused. It starts working by itself if crt.sh allows robots again."""

    def __init__(self, web: SafeWeb, patterns: list[str], *, endpoint: str = 'https://crt.sh/'):
        self.web, self.patterns, self.endpoint = web, patterns, endpoint

    def find(self, errors: list[dict]) -> list[Found]:
        rows: list[Found] = []
        for pattern in self.patterns:
            url = f'{self.endpoint}?q={quote(pattern)}&output=json&exclude=expired'
            try:
                page = self.web.get(url, accept='json')
                data = json.loads(page.body)
            except FetchError as exc:
                errors.append(dict(source='crtsh', ref=pattern, error=exc.code))
                if exc.code == 'ROBOTS':
                    break            # the same robots.txt answers every pattern
                continue
            except ValueError:
                errors.append(dict(source='crtsh', ref=pattern, error='INVALID_JSON'))
                continue
            for item in data[:MAX_ROWS_PER_PAGE] if isinstance(data, list) else []:
                for name in str((item or {}).get('name_value', '')).splitlines():
                    name = name.strip().lower().removeprefix('*.')
                    if host_of(name):
                        rows.append(Found('crtsh', 'https://' + name, None, pattern))
        return rows


class TeamSuggestions:
    """Open issues labelled ``shop-suggestion`` (the issue template). Only web addresses are taken from them."""

    def __init__(self, list_issues: Callable[[], list[dict]]):
        self.list_issues = list_issues

    def find(self, errors: list[dict]) -> list[Found]:
        try:
            issues = self.list_issues()
        except Exception as exc:  # noqa: BLE001 - a missing gh login only loses this source
            errors.append(dict(source='team', ref='shop-suggestion issues', error=type(exc).__name__))
            return []
        rows = []
        for issue in issues:
            text = f"{issue.get('title', '')}\n{issue.get('body', '')}"
            urls = URL_IN_TEXT.findall(text) or [m for m in BARE_DOMAIN.findall(text)]
            for url in urls[:10]:
                rows.append(Found('team', url.rstrip('.,;'), None, issue.get('url')))
        return rows


# ---- paid searches -----------------------------------------------------------------------------------
@dataclass(frozen=True)
class Query:
    engine: str           # brave | serpapi_maps | serpapi_google
    text: str
    lang: str = 'en'      # the engine's language: en | ar (Arabizi queries are sent as en)
    ll: str | None = None  # Google Maps: @lat,lng,zoom
    variety: str = 'en'   # en | ar | arabizi


class QuotaExhausted(Exception):
    """The engine's plan is used up: stop using it this round, do not fail."""


class SearchError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def plan_queries(config: dict, week: str, *, brave: int, serp: int) -> list[Query]:
    """The round's queries, rotated by ISO week so successive weeks cover different ones."""
    q = config['queries']
    offset = int(week.split('-W')[1]) if '-W' in week else 0
    brave_all: list[Query] = []
    for lang in ('en', 'ar', 'arabizi'):
        for template in q['web'][lang]:
            for cat in q['categories'][lang]:
                for city in q['cities'][lang]:
                    brave_all.append(Query('brave', template.format(category=cat, city=city),
                                           'ar' if lang == 'ar' else 'en', variety=lang))
    brave_all = list(dict.fromkeys(brave_all))
    maps_all = [Query('serpapi_maps', text, 'en', ll) for ll in q['maps']['places'] for text in q['maps']['queries']]
    google_all = [Query('serpapi_google', text, 'ar' if lang == 'ar' else 'en', variety=lang)
                  for lang, texts in q['google'].items() for text in texts]
    serp_all = interleave(maps_all, google_all)
    return rotate(serp_all, offset * serp, serp) + rotate(interleave_langs(brave_all), offset * brave, brave)


def interleave(a: list, b: list) -> list:
    out = []
    for i in range(max(len(a), len(b))):
        out += [x[i] for x in (a, b) if i < len(x)]
    return out


def interleave_langs(queries: list[Query]) -> list[Query]:
    """English, Arabic and Arabizi queries in turn, so any window of the plan mixes all three."""
    groups: dict[str, list[Query]] = {}
    for query in queries:
        groups.setdefault(query.variety, []).append(query)
    out, lists = [], list(groups.values())
    for i in range(max((len(x) for x in lists), default=0)):
        out += [x[i] for x in lists if i < len(x)]
    return out



def rotate(items: list, offset: int, n: int) -> list:
    if not items or n <= 0:
        return []
    start = offset % len(items)
    return (items[start:] + items[:start])[:min(n, len(items))]


class BraveEngine:
    endpoint = 'https://api.search.brave.com/res/v1/web/search'

    def __init__(self, key: str, *, transport=None, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        if not key.strip():
            raise ValueError('BRAVE_SEARCH_API_KEY is not set')
        self._key, self.transport, self.sleep, self.clock = key, transport, sleep, clock
        self._last = float('-inf')

    def search(self, query: Query) -> list[Found]:
        from app.spending.provider_http import request_json
        wait = BRAVE_INTERVAL_S - (self.clock() - self._last)
        if wait > 0:
            self.sleep(wait)
        self._last = self.clock()
        text = query.text
        if not any(term in text.casefold() for term in ('lebanon', 'لبنان', 'lebnen', 'liban')):
            text += ' لبنان' if query.lang == 'ar' else ' Lebanon'
        try:
            raw, _ = request_json('GET', self.endpoint, headers={'X-Subscription-Token': self._key,
                                                                 'Accept': 'application/json'},
                                  params=dict(q=text, search_lang=query.lang, count=RESULTS_PER_SEARCH,
                                              result_filter='web'), transport=self.transport)
        except Exception as exc:  # noqa: BLE001 - never echo the request (it carries the key)
            raise _provider_error(exc) from None
        if not isinstance(raw, dict) or raw.get('type') != 'search':
            raise SearchError('provider_error')
        return [Found('brave', r['url'], None, query.text) for r in (raw.get('web') or {}).get('results', [])
                if isinstance(r, dict) and isinstance(r.get('url'), str)][:RESULTS_PER_SEARCH]


class SerpEngine:
    endpoint = 'https://serpapi.com/search.json'
    account = 'https://serpapi.com/account.json'

    def __init__(self, key: str, *, transport=None):
        if not key.strip():
            raise ValueError('SERPAPI_API_KEY is not set')
        self._key, self.transport = key, transport

    def searches_left(self) -> int:
        """Plan searches left this month, from account.json (which uses no search)."""
        from app.spending.provider_http import request_json
        try:
            raw, _ = request_json('GET', self.account, headers={}, params=dict(api_key=self._key),
                                  transport=self.transport)
        except Exception as exc:  # noqa: BLE001
            raise _provider_error(exc) from None
        for name in ('total_searches_left', 'plan_searches_left'):
            value = raw.get(name) if isinstance(raw, dict) else None
            if type(value) is int:
                return value
        raise SearchError('provider_error')

    def search(self, query: Query) -> list[Found]:
        from app.spending.provider_http import request_json
        if query.engine == 'serpapi_maps':
            params = dict(engine='google_maps', type='search', q=query.text, ll=query.ll, hl='en', gl='lb')
        else:
            params = dict(engine='google', q=query.text, gl='lb', hl=query.lang, google_domain='google.com',
                          num=RESULTS_PER_SEARCH)
        try:
            raw, _ = request_json('GET', self.endpoint, headers={}, params={**params, 'api_key': self._key},
                                  transport=self.transport, seconds=SEARCH_SECONDS - 2)
        except Exception as exc:  # noqa: BLE001
            raise _provider_error(exc) from None
        if not isinstance(raw, dict):
            raise SearchError('provider_error')
        error = str(raw.get('error') or '')
        if error:
            if re.search(r'run out of searches|plan|limit', error, re.IGNORECASE):
                raise QuotaExhausted('serpapi')
            if 'hasn\'t returned any results' in error:
                return []
            raise SearchError('provider_error')
        if query.engine == 'serpapi_maps':
            return [Found('serpapi_maps', r['website'], r.get('title'), query.text)
                    for r in raw.get('local_results') or [] if isinstance(r, dict) and isinstance(r.get('website'), str)]
        return [Found('serpapi_google', r['link'], None, query.text)
                for r in raw.get('organic_results') or [] if isinstance(r, dict) and isinstance(r.get('link'), str)]


def _provider_error(exc: Exception) -> Exception:
    """A fixed code for a failed exchange: provider errors can quote the request URL, which holds the key."""
    status = getattr(getattr(exc, 'response', None), 'status_code', None)
    text = type(exc).__name__
    if status == 429 or 'RateLimit' in text:
        return QuotaExhausted('rate limited or quota used up')
    if status in (401, 402, 403):
        return QuotaExhausted(f'HTTP {status}')
    if isinstance(exc, TimeoutError):
        return SearchError('timeout')
    return SearchError(f'http_{status}' if status else 'network')


class SearchBook:
    """Reserves every paid search in the shared ledger before it is sent (``discovery`` job kind, weekly
    scope). ``reserve`` returns a callable that settles the attempt; BudgetDenied means the week's cap or
    the project's budget is used up."""

    def __init__(self, ledger, round_id: str, rates: dict[str, Decimal]):
        from app.spending.ledger import Charge
        self.Charge = Charge
        self.job = ledger.open_job(f'discovery:{round_id}', 'discovery')
        self.rates = rates

    def reserve(self, engine: str):
        rate = self.rates[engine]
        attempt = self.job.reserve('search', self.Charge(rate), SEARCH_SECONDS)
        attempt.dispatch()
        started = time.monotonic()

        def settle(ok: bool) -> None:
            if ok:
                attempt.complete(rate, time.monotonic() - started)
            else:
                attempt.uncertain()   # the provider may have counted it: keep the full bound
        return settle


def rate_from_env(name: str) -> Decimal:
    raw = os.environ.get(name, '').strip()
    if not raw:
        raise ValueError(f'{name} is not set: the ledger needs the cost of one search')
    value = Decimal(raw)
    if not value.is_finite() or value < 0:
        raise ValueError(f'{name} must be a nonnegative decimal')
    return value


def run_searches(queries: list[Query], engines: dict, book, *, max_searches: int,
                 counts: dict, errors: list[dict]) -> list[Found]:
    """Run planned queries in order. Each search is reserved in the ledger first (``book``); an engine whose
    plan is used up is dropped for the rest of the round; the ledger's weekly cap stops all searching."""
    rows: list[Found] = []
    stopped: set[str] = set()
    for query in queries:
        if sum(counts.values()) >= max_searches:
            break
        family = 'serpapi' if query.engine.startswith('serpapi') else query.engine
        engine = engines.get(family)
        if engine is None or family in stopped:
            continue
        try:
            settle = book.reserve(query.engine)
        except Exception as exc:  # noqa: BLE001 - BudgetDenied or the ledger is unreachable: stop searching
            errors.append(dict(source='ledger', ref=query.engine, error=str(exc)[:160] if 'exhausted' in str(exc)
                               else type(exc).__name__))
            break
        counts[query.engine] = counts.get(query.engine, 0) + 1
        try:
            found = engine.search(query)
        except QuotaExhausted as exc:
            ok, found = False, []
            stopped.add(family)
            errors.append(dict(source=query.engine, ref=query.text, error=f'quota: {exc}'))
        except SearchError as exc:
            ok, found = False, []
            errors.append(dict(source=query.engine, ref=query.text, error=exc.code))
        else:
            ok = True
        rows.extend(found)
        try:
            settle(ok)
        except Exception as exc:  # noqa: BLE001 - an unsettled search keeps its full bound; stop searching
            errors.append(dict(source='ledger', ref=query.engine, error=f'settlement: {type(exc).__name__}'))
            break
    return rows


class DryBook:
    """Dry run: nothing is reserved and nothing is sent."""

    def reserve(self, engine: str):
        raise RuntimeError('dry run: no paid searches')


# ---- admission ---------------------------------------------------------------------------------------
def shop_id_for(cand: Candidate, taken: set[str]) -> str:
    base = re.sub(r'[^a-z0-9]+', '_', (cand.name or cand.host.split('.')[0]).lower()).strip('_')[:30] or 'shop'
    if base[0].isdigit():
        base = 'shop_' + base
    shop_id, n = base, 2
    while shop_id in taken:
        shop_id, n = f'{base}_{n}', n + 1
    taken.add(shop_id)
    return shop_id


def ledger_refused(record: dict) -> bool:
    """The shared ledger (not the shop) refused a read: the contract then sees robots.txt as unreadable,
    but the shop was never asked, so that is no verdict on it (#434, 30 Nov round)."""
    codes = {str((record.get('detected') or {}).get('robots', ''))}
    codes |= {str(e).split(': ', 1)[-1].split()[0] for e in record.get('errors') or [] if ': ' in str(e)}
    return bool(codes & LEDGER_CODES)


def outcome_of(record: dict, decision: dict) -> str:
    if decision['passed']:
        return 'passed'
    if record.get('incomplete') or ledger_refused(record):
        return 'retry'          # rate-limited, resting or refused by the ledger: collect again in a later round
    return 'failed' if clear_failure(record, decision) else 'review'


# Read failures that say nothing about the shop. A 404, a 410 or a robots rule is an answer; a 403 is in the
# record's ``refused`` list, because ``errors`` has one code for every 4xx.
UNREAD_CODES = ('TIMEOUT', 'DEADLINE', 'NETWORK', 'DNS', 'HTTP_5XX', 'RATE_LIMITED', 'RESTING', 'BOT_CHALLENGE', 'TOO_LARGE',
                'RUN_CAP', 'HOST_CAP', 'JSON', 'server:')


def clear_failure(record: dict, decision: dict) -> bool:
    """A check failed on what the shop's pages say (#575). When the only failures are ones a page that could not
    be read would also cause, and a page could not be read, it is unclear and goes to the team."""
    failed = set(decision['failed'])
    products = record.get('products') or {}
    unread = (bool(record.get('refused')) or bool((record.get('robots') or {}).get('disallow_all'))   # unreadable
              or (products.get('source') == 'sitemap' and not products.get('complete')   # a sitemap was not read
                  and not any(str(e).endswith('.xml: HTTP_4XX') for e in record.get('errors') or []))   # (a 404 is an answer)
              or any(code in str(e) for e in record.get('errors') or [] for code in UNREAD_CODES))
    return bool(failed - {'platform', 'robots', 'products'}) or bool(failed and not unread)


SOURCE_LABELS = {
    'onesouq': 'One Souq store list', 'lebtech': 'LebTech shop list', 'brand': 'brand reseller page',
    'crtsh': 'certificate-transparency logs', 'team': 'team suggestion', 'brave': 'Brave web search',
    'serpapi_maps': 'Google Maps (SerpAPI)', 'serpapi_google': 'Google search (SerpAPI)',
}


def admit(candidates: list[Candidate], collector, *, today: str, registry: list[dict], blocked: list[dict],
          eval_text: str, known: Known, skipped: list | None = None,
          evidence_dir: Path = adm.EVIDENCE_DIR) -> list[dict]:
    """Every candidate through the admission contract: ``collect`` then ``decide``. Nothing else decides."""
    results = []
    registry = list(registry)
    # Never reuse an id that has an evidence record: write_record would overwrite another shop's evidence.
    taken = {s['shop_id'] for s in registry} | {p.stem for p in Path(evidence_dir).glob('*.json')}
    for cand in candidates:
        reason = known.reason(cand)      # an earlier candidate this round may have had the same name
        if reason:
            (skipped if skipped is not None else []).append((cand.host, reason))
            continue
        shop_id = shop_id_for(cand, taken)
        name = cand.name or cand.host
        provenance = (f"shop discovery {today} (#434): " +
                      ', '.join(SOURCE_LABELS.get(s, s) for s in cand.sources))
        first = next((r['ref'] for r in cand.refs if r.get('ref', '') and str(r['ref']).startswith('https://')), None)
        record = collector.collect(shop_id, cand.origin, name=name, provenance=provenance,
                                   provenance_url=first, provenance_key=f'discovery-{today}')
        record['discovery'] = dict(sources=cand.sources, refs=cand.refs)
        decision = adm.decide(record, registry=registry, blocked=blocked, eval_text=eval_text)
        record['decision'] = decision
        outcome = outcome_of(record, decision)
        if outcome == 'passed':
            registry.append(dict(shop_id=shop_id, name=name, origin=record['origin']))
        if outcome != 'retry':
            known.add(cand, f'checked in this round ({outcome})')
        results.append(dict(candidate=cand, record=record, outcome=outcome, shop_id=shop_id))
        if ledger_refused(record):
            break               # the ledger's budget does not come back within a round: stop reading shops
    return results


def directory_fields(record: dict, today: str, *, passed: bool, rejected=()) -> dict:
    """The shop directory fields of a checked candidate (#556)."""
    detected = record.get('detected') or {}
    platform = detected.get('platform')
    fields = dict(name=record['name'], origin=record['origin'],
                  platform=platform if platform in shop_dir.PLATFORMS else 'unknown',
                  provenance=record.get('provenance_key') or '')
    if detected.get('currency') in ('USD', 'LBP'):
        fields['currency'] = detected['currency']
    fields['notes'] = (f"Found by the shop discovery agent on {today} (#434) and "
                       + ('admitted by the contract; on trial until its first full read passes.' if passed else
                          'not admitted by the contract; waiting for the team on its shop-review issue.'
                          if not rejected else f"rejected: it failed the contract ({', '.join(rejected)})."))
    return fields


# ---- the round ---------------------------------------------------------------------------------------
@dataclass
class Round:
    mode: str                                   # dry-run | live
    today: str
    week: str
    candidates_found: dict = field(default_factory=dict)
    searches: dict = field(default_factory=dict)
    planned: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    deferred: list = field(default_factory=list)
    results: list = field(default_factory=list)
    serp_left: int | None = None
    notes: list = field(default_factory=list)

    def counts(self) -> dict:
        by = {}
        for r in self.results:
            by[r['outcome']] = by.get(r['outcome'], 0) + 1
        return dict(passed=by.get('passed', 0), failed=by.get('failed', 0), review=by.get('review', 0),
                    retry=by.get('retry', 0))

    def report(self) -> dict:
        return dict(
            mode=self.mode, day=self.today, week=self.week,
            searches=dict(self.searches, total=sum(self.searches.values())),
            serpapi_searches_left=self.serp_left,
            candidates_by_source=self.candidates_found,
            skipped=len(self.skipped), deferred=[c.host for c in self.deferred],
            checked=len(self.results), outcomes=self.counts(),
            results=[dict(shop_id=r['shop_id'], host=r['candidate'].host, sources=r['candidate'].sources,
                          outcome=r['outcome'], failed=r['record']['decision']['failed'],
                          unclear=r['record']['decision']['unclear'],
                          incomplete=r['record'].get('incomplete')) for r in self.results],
            planned_queries=[dict(engine=q.engine, q=q.text) for q in self.planned],
            errors=self.errors, notes=self.notes)


def discover(config: dict, *, mode: str, today: str, sources: dict, engines: dict, book, known: Known,
             make_collector: Callable[[list[Candidate]], object] | None = None, registry=None, blocked=None,
             eval_text: str = '', max_searches: int = ROUND_MAX_SEARCHES, serp_max: int = SERP_MAX_PER_ROUND,
             max_collect: int = MAX_COLLECT) -> Round:
    """One round. ``sources`` maps a name to an adapter with ``find(errors)``; ``engines`` maps ``brave`` and
    ``serpapi`` to engines (none in a dry run). ``make_collector`` builds the admission ``Collector`` for the
    chosen candidates (live only)."""
    from app.spending.ledger import iso_week
    rnd = Round(mode=mode, today=today, week=iso_week(today))
    rows: list[Found] = []
    for adapter in sources.values():
        rows.extend(adapter.find(rnd.errors))

    serp = engines.get('serpapi')
    if mode == 'dry-run':
        serp_budget = serp_max
    elif serp is None:
        serp_budget = 0
    else:
        try:
            rnd.serp_left = serp.searches_left()
        except (SearchError, QuotaExhausted) as exc:
            rnd.errors.append(dict(source='serpapi', ref='account.json', error=str(exc)))
            rnd.serp_left = 0
        serp_budget = max(0, min(serp_max, rnd.serp_left - SERP_SPARE))
        if serp_budget < serp_max:
            rnd.notes.append(f'SerpAPI: {rnd.serp_left} plan searches left; {serp_budget} used this round '
                             f'({SERP_SPARE} kept spare), Brave takes the rest')
        if not serp_budget:
            engines = {k: v for k, v in engines.items() if k != 'serpapi'}
    serp_budget = min(serp_budget, max_searches)
    brave_budget = max_searches - serp_budget if engines.get('brave') is not None or mode == 'dry-run' else 0
    rnd.planned = plan_queries(config, rnd.week, brave=brave_budget, serp=serp_budget)
    if mode == 'live':
        rows.extend(run_searches(rnd.planned, engines, book, max_searches=max_searches, counts=rnd.searches,
                                 errors=rnd.errors))

    for row in rows:
        rnd.candidates_found.setdefault(row.source, set()).add(host_of(row.url) or '')
    rnd.candidates_found = {k: len(v - {''}) for k, v in rnd.candidates_found.items()}

    fresh = []
    for cand in merge(rows):
        reason = known.reason(cand)
        (rnd.skipped.append((cand.host, reason)) if reason else fresh.append(cand))
    fresh.sort(key=lambda c: c.priority)
    chosen, rnd.deferred = fresh[:max_collect], fresh[max_collect:]
    if mode == 'live' and make_collector is not None and chosen:
        rnd.results = admit(chosen, make_collector(chosen), today=today, registry=registry or [],
                            blocked=blocked or [], eval_text=eval_text, known=known, skipped=rnd.skipped)
        if rnd.results and ledger_refused(rnd.results[-1]['record']):
            done = {r['candidate'].host for r in rnd.results} | {h for h, _ in rnd.skipped}
            rnd.deferred = [c for c in chosen if c.host not in done] + rnd.deferred
            rnd.notes.append('the shared ledger refused shop reads; the remaining candidates wait for a later round')
    elif mode != 'live':
        rnd.deferred = fresh      # a dry run reads no shop: every new candidate waits for a live round
    return rnd


# ---- recording the round in the shop directory (#556) ------------------------------------------------
def failure_reasons(result: dict) -> str:
    decision = result['record']['decision']
    return '; '.join(f"{name}: {decision['checks'][name]['reason']}" for name in decision['failed'])


def write_directory(rnd: Round, writer) -> dict:
    """Record every checked candidate's evidence; a pass goes on trial, a clear failure is rejected with its
    reason (#575), an unclear result becomes a candidate waiting for the team. A refusal (a duplicate origin, a blocked host) is reported, not raised."""
    out = dict(trial=[], candidates=[], rejected=[], errors=[])
    checked = [r for r in rnd.results if r['outcome'] in ('passed', 'failed', 'review')]
    if not checked:
        return out
    writer.add_provenance(f'discovery-{rnd.today}',
                          f'shop discovery agent round of {rnd.today} (#434): directories, team suggestions and '
                          'searches; decided by the contract in app/shops/admission.py, evidence in '
                          'catalog.shop_admissions')
    for r in checked:
        status, reason = {
            'passed': ('trial', 'passed the admission contract (discovery round)'),
            'failed': ('rejected', f'failed the admission contract: {failure_reasons(r)}'[:900]),
            'review': ('candidate', 'the admission contract is unclear on it; waiting for the team')}[r['outcome']]
        try:
            admission = writer.record(r['shop_id'], r['record'], kind='collect')
            writer.move(r['shop_id'], status, reason,
                        fields=directory_fields(r['record'], rnd.today, passed=status == 'trial',
                                                rejected=r['record']['decision']['failed'] if status == 'rejected' else ()),
                        evidence_ref=f'admission {admission}')
        except Exception as exc:  # noqa: BLE001 - one shop's refusal never loses the rest of the round
            out['errors'].append(f"{r['shop_id']}: {type(exc).__name__}: {str(exc)[:200]}")
            continue
        out[{'candidate': 'candidates'}.get(status, status)].append(r['shop_id'])
    return out


def _safe(text, limit: int = 200) -> str:
    """Text from a page or a search, as inert inline code: no mentions, links, HTML or table breaks."""
    return '`' + re.sub(r'[`@<>\[\]|\r\n]', ' ', str(text))[:limit].strip() + '`'


def review_issue(result: dict, today: str) -> tuple[str, str]:
    record, cand = result['record'], result['candidate']
    d = record['decision']
    title = f"[shop-review] {cand.host}: unclear on the admission contract ({', '.join(d['failed'] + d['unclear'])})"
    lines = [f"The shop discovery agent (#434) found {_safe(record['name'], 80)} ({record['origin']}) on {today} "
             f"and ran it through the admission contract (`app/shops/admission.py`). It did not pass.", '',
             '| Check | State | Reason |', '| --- | --- | --- |']
    for name, check in d['checks'].items():
        lines.append(f"| `{name}` | {check['state']} | {_safe(check['reason'])} |")
    lines += ['', '**Found by:** ' + ', '.join(SOURCE_LABELS.get(s, s) for s in cand.sources)]
    for ref in cand.refs:
        if ref.get('ref'):
            lines.append(f"- {SOURCE_LABELS.get(ref['source'], ref['source'])}: {_safe(ref['ref'])}")
    lines += ['', f"Pages read: {len(record.get('pages') or [])}. The evidence record is in the shop directory "
              f"database (`catalog.shop_admissions`, shop `{result['shop_id']}`, #556).", '',
              'Any team member decides with the **Shop decision** workflow and this issue number: `approve` with the '
              'waivable checks it waives (the contract is re-run in code; the shop goes on trial), `reject`, or '
              '`block`. Robots, platform, duplicate, blocked and evaluation checks cannot be waived.']
    return title, '\n'.join(lines)


class GitHub:
    """The live round's GitHub side, through ``git`` and ``gh`` (the caller's login)."""

    def __init__(self, repo: str | None = None, run: Callable = subprocess.run):
        self.repo, self.run = repo, run

    def _gh(self, *args: str) -> str:
        cmd = ['gh', *args] + (['--repo', self.repo] if self.repo else [])
        return self.run(cmd, check=True, capture_output=True, text=True, encoding='utf-8').stdout

    def reviewed_hosts(self) -> set[str]:
        """Hosts already named in a ``shop-review`` issue title (open or closed)."""
        out = self._gh('issue', 'list', '--label', 'shop-review', '--state', 'all', '--limit', '500',
                       '--json', 'title')
        hosts = set()
        for issue in json.loads(out or '[]'):
            for word in re.findall(r'[a-z0-9.-]+\.[a-z]{2,}', str(issue.get('title', '')).lower()):
                if host_of(word):
                    hosts.add(host_of(word))
        return hosts

    def suggestions(self) -> list[dict]:
        out = self._gh('issue', 'list', '--label', 'shop-suggestion', '--state', 'open', '--limit', '100',
                       '--json', 'title,body,url')
        return json.loads(out or '[]')

    def open_issue(self, title: str, body: str) -> str:
        return self._gh('issue', 'create', '--title', title, '--body', body, '--label', 'shop-review').strip()

def publish(rnd: Round, github: GitHub, *, writer=None, max_issues: int = MAX_ISSUES) -> dict:
    """Record the round in the shop directory database (#556), then open a shop-review issue for each unclear
    candidate (#575); clear failures are recorded as rejected, without an issue."""
    out = dict(directory=None, issues=[], not_opened=[])
    if any(r['outcome'] in ('passed', 'failed', 'review') for r in rnd.results):
        try:
            if writer is None:
                from app.shops.store import Writer
                writer = Writer.from_env()
            out['directory'] = write_directory(rnd, writer)
        except Exception as exc:  # noqa: BLE001 - reported; the issues below still open
            out['directory_error'] = f'{type(exc).__name__}: {str(exc)[:200]}'
    for r in [r for r in rnd.results if r['outcome'] == 'review']:
        if len(out['issues']) >= max_issues or out.get('issue_error'):
            out['not_opened'].append(r['candidate'].host)
            continue
        try:
            out['issues'].append(github.open_issue(*review_issue(r, rnd.today)))
        except Exception as exc:  # noqa: BLE001
            out['issue_error'] = type(exc).__name__
            out['not_opened'].append(r['candidate'].host)
    return out


# ---- command line ------------------------------------------------------------------------------------
USAGE = ('usage: python -m app.shops.discovery (--dry-run | --live) [--max-searches N] [--serp-max N] '
         '[--max-collect N] [--max-issues N] [--no-publish] [--report FILE] [--repo OWNER/NAME] '
         '[--shop-reads server]')


def load_config(path: Path = CONFIG_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding='utf-8'))


def in_catalogue_hours(now: datetime) -> bool:
    (h0, m0), (h1, m1) = CATALOGUE_HOURS_UTC
    minutes = now.hour * 60 + now.minute
    return h0 * 60 + m0 <= minutes < h1 * 60 + m1


def source_web() -> SafeWeb:
    # Directory pages, not shops: paced like admission reads, never through the shop ledger.
    return SafeWeb(min_interval_s=3.0, per_host_cap=20, run_cap=60, max_bytes=adm.COLLECT_MAX_BYTES)


def shop_web(candidates: list[Candidate], round_id: str) -> SafeWeb:
    """Admission reads of candidate shops, each booked in the shared ledger like a catalogue read, in the
    weekly ``discovery-reads`` scope (standard per-shop limits). The nightly catalogue can fill its daily
    scope, which refused every read of the 30 Nov round."""
    from types import SimpleNamespace
    from app.catalogue.search import active_eval_lock, open_ledger
    from app.catalogue.refresh import LedgerBooking
    shops = [SimpleNamespace(shop_id=c.host.replace('.', '_'), origin=c.origin) for c in candidates]
    booking = LedgerBooking(open_ledger(), f'discovery-{round_id}', shops, catch_up=False,
                            lock_check=active_eval_lock, discovery=True)
    return SafeWeb(min_interval_s=2.0, per_host_cap=400, run_cap=400 * max(1, len(candidates)),
                   max_bytes=adm.COLLECT_MAX_BYTES, booker=booking)


def _int(args: list[str], flag: str, default: int) -> int:
    value = adm._opt(args, flag)
    return default if value is None else int(value)


def main(argv: list[str]) -> int:
    args = list(argv)
    live, dry = '--live' in args, '--dry-run' in args
    for flag in ('--live', '--dry-run'):
        while flag in args:
            args.remove(flag)
    no_publish = '--no-publish' in args
    if no_publish:
        args.remove('--no-publish')
    max_searches = _int(args, '--max-searches', ROUND_MAX_SEARCHES)
    serp_max = _int(args, '--serp-max', SERP_MAX_PER_ROUND)
    max_collect = _int(args, '--max-collect', MAX_COLLECT)
    max_issues = _int(args, '--max-issues', MAX_ISSUES)
    report_path, repo = adm._opt(args, '--report'), adm._opt(args, '--repo')
    shop_reads = adm._opt(args, '--shop-reads', 'local')
    if live == dry or args or shop_reads not in ('local', 'server'):
        print(USAGE, file=sys.stderr)
        return 2
    now = datetime.now(timezone.utc)
    today = now.date().isoformat()
    config = load_config()
    mode = 'live' if live else 'dry-run'
    github = GitHub(repo)
    if live:
        if in_catalogue_hours(now):
            print('discovery: catalogue runs read shops between 00:50 and 02:45 UTC; start the round later',
                  file=sys.stderr)
            return 3
        if not adm._no_eval_lock():
            return 3
    web = source_web()
    sources = {'directories': DirectoryPages(web, config['directories']),
               'crtsh': CertificateLogs(web, config['certificate_logs']['patterns'])}
    if live or os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN'):
        sources['team'] = TeamSuggestions(github.suggestions)
    reviewed: set[str] = set()
    if live:
        try:
            reviewed = github.reviewed_hosts()
        except Exception as exc:  # noqa: BLE001 - without it the round could reopen reviewed shops
            print(f'discovery: shop-review issues could not be listed ({type(exc).__name__}); stopping',
                  file=sys.stderr)
            return 1
    known = Known.from_repo(registry=adm.load_registry(), blocked=adm.load_blocked(), evidence_dir=adm.EVIDENCE_DIR,
                            reviewed=reviewed, not_shops=config['not_shops'])
    engines, book = {}, DryBook()
    if live:
        from app.catalogue.search import open_ledger
        rates = {}
        if os.environ.get('BRAVE_SEARCH_API_KEY', '').strip():
            engines['brave'] = BraveEngine(os.environ['BRAVE_SEARCH_API_KEY'])
            rates['brave'] = rate_from_env('BRAVE_USD_PER_SEARCH')
        if os.environ.get('SERPAPI_API_KEY', '').strip():
            engines['serpapi'] = SerpEngine(os.environ['SERPAPI_API_KEY'])
            rates['serpapi_maps'] = rates['serpapi_google'] = rate_from_env('SERPAPI_USD_PER_SEARCH')
        book = SearchBook(open_ledger(), now.strftime('%Y%m%dT%H%M%SZ'), rates)

    stamp = now.strftime('%Y%m%dT%H%M%SZ')
    make_collector = lambda chosen: adm.Collector(shop_web(chosen, stamp))   # noqa: E731
    server_note = None
    if live and shop_reads == 'server':
        # #532: candidate pages are read on the AWS demo server (Shopify rate-limits GitHub's runners),
        # only in Beirut night hours and never while it is frozen or switched off. Otherwise no candidate
        # is read this round: every one waits for the next.
        from app.catalogue import server_reads
        server_note = server_reads.current_guard(now)
        if server_note:
            max_collect = 0
        else:
            runner = server_reads.ServerRunner()
            make_collector = lambda chosen: server_reads.ServerCollector(   # noqa: E731
                runner, f'discovery-{stamp}', work=ROOT / 'var' / 'server-reads' / 'discovery')
    rnd = discover(config, mode=mode, today=today, sources=sources, engines=engines, book=book, known=known,
                   make_collector=make_collector,
                   registry=adm.load_registry(), blocked=adm.load_blocked(), eval_text=adm.evaluation_text(),
                   max_searches=max_searches, serp_max=serp_max, max_collect=max_collect)
    if server_note:
        rnd.notes.append(f'no candidate was read on the demo server: {server_note}')
    report = rnd.report()
    if live and not no_publish:
        report['published'] = publish(rnd, github, max_issues=max_issues)
    text = json.dumps(report, ensure_ascii=False, indent=1)
    if report_path:
        Path(report_path).write_text(text + '\n', encoding='utf-8')
    print(json.dumps(dict(mode=report['mode'], searches=report['searches'],
                          candidates_by_source=report['candidates_by_source'], checked=report['checked'],
                          outcomes=report['outcomes'], deferred=len(report['deferred']),
                          published=report.get('published'), errors=len(report['errors']))))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
