"""Search many Lebanese shops at once: the daily catalogue first, a live request only when it must.

``ShopSearch.search(query)`` searches every enabled shop (catalogue-first, #305):

* A shop with a fresh snapshot in the local catalogue (``var/scout-catalog/<shop_id>.json``, written
  by ``catalog_store fetch``; at most ``CATALOG_MAX_AGE`` old) is searched in that file, with no request.
* A shop whose snapshot is missing or older than that is asked live, as before: the Shopify catalog
  interface or ``/search/suggest.json``, or the WooCommerce Store API. Shops without live search (a
  merchant feed, HTML shops, Shopify shops whose robots.txt forbids search) keep their older catalogue
  file. Every search report says which shops had no fresh catalogue, and the buyer's answer says so.
* Shops still on their same-day admission trial (``trial: true`` in the directory) are not searched.

``ensure_snapshot`` brings the local catalogue up to date at the start of a run (or puts a pinned
catalogue run in place for an evaluation lock). ``catalog_record`` is what every run record keeps:
the catalogue run id and each shop's snapshot age.

Search results are leads. The agent must open a product (current-run read) before it can
claim a price or stock state.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import math
import os
from pathlib import Path
import re
import sys
import threading
import time

from app.scout import shops as shop_dir
from app.scout.catalog_refresh import (MODES, LedgerBooking, ShopRefresh, catalogue_web, refresh_all,  # noqa: F401
                                       slug_title)
from app.scout.storefronts import NOT_OFFERED, Hit, Shopify, ShopifyCatalog, WooCommerce, money
from app.scout.web import FetchError, SafeWeb

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / 'var' / 'scout-catalog'
INDEX_MAX_AGE = timedelta(days=2)
CATALOG_MAX_AGE = timedelta(hours=36)   # an older shop snapshot is not trusted for search: the shop is asked live
MAX_AGE_ENV = 'TECHSCOUT_CATALOG_MAX_AGE_HOURS'   # overrides CATALOG_MAX_AGE (hours), e.g. for an evaluation window
REFETCH_AFTER = timedelta(hours=20)     # a local copy of the latest catalogue older than this is fetched again
MANIFEST = '_snapshot.json'             # catalog_store.MANIFEST, written by ``catalog_store fetch``
LIVE_REASONS = ('missing', 'stale')


def catalog_max_age() -> timedelta:
    raw = os.environ.get(MAX_AGE_ENV, '').strip()
    try:
        hours = float(raw) if raw else None
    except ValueError:
        hours = None
    return timedelta(hours=hours) if hours and hours > 0 else CATALOG_MAX_AGE


def _parse_time(value) -> datetime | None:
    if not value:
        return None
    try:
        when = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


class CatalogFolder:
    """What a local catalogue folder holds: the manifest ``catalog_store fetch`` wrote (when there is one)
    and, for every shop file, the catalogue run it came from and when the shop was read (``fetched_at``,
    UTC). A folder written by a local ``catalog refresh`` has no manifest; each file's own ``fetched_at``
    is read then."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.manifest: dict | None = None
        path = self.folder / MANIFEST
        if path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding='utf-8'))
                self.manifest = loaded if isinstance(loaded, dict) else None
            except (OSError, ValueError):
                self.manifest = None
        listed = (self.manifest or {}).get('shops') or {}
        self.shops: dict[str, dict] = {}
        files = sorted(p for p in self.folder.glob('*.json') if not p.name.startswith(('_', '.'))) \
            if self.folder.is_dir() else []
        for p in files:
            entry = listed.get(p.stem) if isinstance(listed.get(p.stem), dict) else None
            if entry is not None:
                self.shops[p.stem] = dict(run_id=entry.get('run_id'), sha256=entry.get('sha256'),
                                          fetched_at=_parse_time(entry.get('fetched_at')))
            else:
                self.shops[p.stem] = dict(run_id=None, sha256=None, fetched_at=load_index(p).fetched_at)

    @property
    def pinned_run(self) -> str | None:
        """The catalogue run this folder was fetched as (``fetch --run``), or None for "the latest"."""
        return (self.manifest or {}).get('run_id') or None

    @property
    def written_at(self) -> datetime | None:
        return _parse_time((self.manifest or {}).get('written_at'))

    def run_ids(self) -> list[str]:
        return sorted({s['run_id'] for s in self.shops.values() if s['run_id']})

    def run_id(self) -> str | None:
        """The catalogue run id to record: the pinned run, else the run most shop files came from."""
        if self.pinned_run:
            return self.pinned_run
        counts: dict[str, int] = defaultdict(int)
        for s in self.shops.values():
            if s['run_id']:
                counts[s['run_id']] += 1
        return max(counts, key=lambda r: (counts[r], r)) if counts else None

    def age(self, shop_id: str, now: datetime) -> timedelta | None:
        entry = self.shops.get(shop_id)
        if not entry or entry['fetched_at'] is None:
            return None
        return now - entry['fetched_at']

    def newest(self) -> datetime | None:
        times = [s['fetched_at'] for s in self.shops.values() if s['fetched_at'] is not None]
        return max(times) if times else None


def store_fetch(folder: Path, run_id: str | None) -> dict:
    """``catalog_store fetch``: the latest verified snapshot of every shop, or one run's, into ``folder``."""
    from app.scout.catalog_store import ENV, CatalogStore, live_shop_ids
    if not os.environ.get(ENV, '').strip():
        raise LookupError(f'{ENV} is not set')
    store = CatalogStore.from_env()
    try:   # the latest of enabled shops only (#538); a pinned run is fetched whole
        return store.fetch(folder, run_id=run_id, only=None if run_id else live_shop_ids())
    finally:
        store.engine.dispose()
SEARCH_SECONDS = 9.0  # shops that have not answered by then are reported as SLOW and skipped
LOCAL_SEARCH_SECONDS = 4.0  # the same limit when most shops are searched in a local catalog
TOKEN = re.compile(r'[a-z0-9]+(?:\.[0-9]+)?')
STOP = {'the', 'a', 'an', 'and', 'or', 'for', 'with', 'new', 'of', 'in', 'to', 'by', 'gb', 'inch'}


# "256 GB" and "256GB" are one word ("256gb"), however a shop or buyer spaces the unit.
UNIT_GAP = re.compile(r'(\d)\s+(gb|tb|mb)\b')
# "S25+" and "Pro+" are "S25 Plus" and "Pro Plus", but the plus in "8GB+256GB" or "8+ 256GB" only joins memory and storage.
MEMORY_PLUS = re.compile(r'\b(\d+(?:gb|tb|mb)|(?:4|6|8|12|16|24|32)(?=\+\s*\d))\+')
MODEL_PLUS = re.compile(r'(?<=[a-z0-9])\+(?![a-z0-9])')


def tokens(text: str) -> list[str]:
    text = UNIT_GAP.sub(r'\1\2', (text or '').lower())
    return TOKEN.findall(MODEL_PLUS.sub(' plus ', MEMORY_PLUS.sub(r'\1 ', text)))


def is_code(part: str) -> bool:
    """A model-code shaped string: letters and digits, at least four characters ("whch520", "wh1000xm5")."""
    return len(part) >= 4 and any(c.isdigit() for c in part) and any(c.isalpha() for c in part)


def glued_pairs(q: list[str]) -> list[tuple[int, str]]:
    """Neighbouring query words that form a model code when written together ("wh" + "1000xm5")."""
    return [(i, q[i] + q[i + 1]) for i in range(len(q) - 1) if is_code(q[i] + q[i + 1])]


def word_runs(title_tokens: list[str], longest: int = 3) -> set[str]:
    """Neighbouring title words written together ("wh", "1000xm5" -> "wh1000xm5"), whole words only."""
    return {''.join(title_tokens[i:i + n]) for n in range(1, longest + 1)
            for i in range(len(title_tokens) - n + 1)}


def matched_words(q: list[str], words: set[str], joined: str, title_tokens: list[str]) -> list[bool]:
    """Which query words a title has: as a word, inside the title written without spaces or hyphens
    (four characters or more), or as part of a model code split differently ("WH-1000XM5" / "WH1000XM5").
    A split code matches whole title words only, so "iPhone 16" does not match "iPhone 16e"."""
    hit = [t in words or (len(t) >= 4 and t in joined) for t in q]
    pairs = glued_pairs(q)
    if pairs:
        runs = word_runs(title_tokens)
        for i, glued in pairs:
            if glued in runs:
                hit[i] = hit[i + 1] = True
    return hit


# Words that make a listing a different model or condition from the one asked for ("iPhone 16 Pro Max",
# "used"). Among equally good matches, a listing with fewer of them the buyer did not ask for comes first.
VARIANT = {'pro', 'max', 'plus', 'ultra', 'mini', 'lite', 'fe', 'air', 'used', 'refurbished', 'open', 'box'}


def tie_break(q: list[str], words: set[str]) -> tuple[int, int]:
    return (len((words & VARIANT) - set(q)), len(words))


ACCESSORY = {'case', 'cover', 'protector', 'glass', 'tempered', 'film', 'charger', 'cable', 'adapter', 'strap',
             'band', 'holder', 'stand', 'mount', 'skin', 'sleeve', 'pouch', 'tips', 'lens', 'replacement',
             'battery', 'pen', 'stylus', 'keyboard', 'folio', 'wallet', 'magsafe', 'dock', 'hub', 'compatible',
             # plurals and the grips and armour sold "for iPhone 17 Pro Max" (#305 final check)
             'cases', 'covers', 'protectors', 'chargers', 'cables', 'adapters', 'straps', 'bands', 'skins',
             'armor', 'armour', 'grip', 'kickstand', 'bumper'}
BATTERY_SPEC = {'hour', 'hours', 'hr', 'hrs', 'life'}   # "30-hour battery", "battery life": a device spec


def accessory_factor(wanted: set[str], title_tokens: list[str], asked: list[str]) -> float:
    """1.0 for a device listing; less for cases, chargers and the like the buyer did not ask for.

    A listing is also treated as an accessory when "for" comes before the first asked word in its title
    ("TELESIN Grip for iPhone 17 Pro Max"), unless the buyer wrote "for" too."""
    words = set(title_tokens)
    extra = (words & ACCESSORY) - wanted
    if words & BATTERY_SPEC:   # "30-Hour Battery" describes the headphones, it is not a battery for sale
        extra.discard('battery')
    if extra:
        return 0.35 if 'for' in words or 'compatible' in words or len(extra) >= 2 else 0.6
    if 'for' in words and 'for' not in wanted:
        first = min((title_tokens.index(t) for t in asked if t in words), default=None)
        if first is not None and title_tokens.index('for') < first:
            return 0.6
    return 1.0


def accessory_penalty(query: str, title: str) -> float:
    """Listings for cases, chargers and the like rank below the device unless the buyer asked for one."""
    asked = [t for t in tokens(query) if t not in STOP] or tokens(query)
    return accessory_factor(set(tokens(query)), tokens(title), asked)


class WordWeights:
    """How distinctive each word is across all indexed product titles (inverse document frequency).

    "airpods" appears in few titles and decides a match; "pro" and "2" appear everywhere and decide
    little. A word no shop lists is treated as rare, not as infinitely rare, so one unknown part
    number does not hide every listing of the product."""

    def __init__(self, indexes: list['PreparedIndex']):
        self.n = sum(len(i.rows) for i in indexes)
        self.df: dict[str, int] = defaultdict(int)
        for index in indexes:
            for word, rows in index.lookup.items():
                self.df[word] += len(rows)
        self.floor = max(1.0, self.n * 0.002)

    def __call__(self, word: str) -> float:
        return math.log(1 + self.n / (1 + max(self.df.get(word, 0), self.floor))) if self.n else 1.0


def score(query: str, title: str, extra: str = '', weight=None) -> float:
    """Share of the query's distinctive words that appear in the title (extra text counts half),
    scaled down for accessory listings the buyer did not ask for. With ``weight`` (word -> weight),
    rare words count more than common ones."""
    q = [t for t in tokens(query) if t not in STOP] or tokens(query)
    if not q:
        return 0.0
    title_tokens = tokens(title)
    words, more = set(title_tokens), set(tokens(extra))
    joined = ''.join(title_tokens)
    got = total = 0.0
    for t, hit in zip(q, matched_words(q, words, joined, title_tokens)):
        w = weight(t) if weight else 1.0
        total += w
        if hit:
            got += w
        elif t in more:
            got += 0.5 * w
    return got / total * accessory_penalty(query, title) if total else 0.0


class PreparedIndex:
    """A shop's index rows with their words worked out once, and a word -> rows lookup.

    Scoring every title of a 27,000-product index in pure Python for each query took most of a
    search's time (and starved parallel searches of CPU). A search now scores only the rows that
    share a word with the query, using words computed when the index was loaded."""

    def __init__(self, rows: list[dict]):
        self.rows = rows
        self.fetched_at: datetime | None = None   # when the shop was read (the file's ``fetched_at``)
        self.title_words: list[set[str]] = []
        self.title_tokens: list[list[str]] = []
        self.joined: list[str] = []
        self.more_words: list[set[str]] = []
        self.lookup: dict[str, list[int]] = defaultdict(list)
        for i, r in enumerate(rows):
            title = tokens(r.get('title', ''))
            more = tokens(' '.join(r.get('variant_titles') or []) + ' ' + ' '.join(r.get('skus') or [])
                          + ' ' + str(r.get('vendor') or ''))
            words = set(title)
            self.title_words.append(words)
            self.title_tokens.append(title)
            self.joined.append(''.join(title))
            self.more_words.append(set(more))
            for w in words | set(more):
                self.lookup[w].append(i)
        self.vocabulary = list(self.lookup)
        # All words in one string, so "which words contain this code" is one fast scan, not a Python loop.
        self._blob = '\n'.join(self.vocabulary)
        self._starts, at = [], 0
        for word in self.vocabulary:
            self._starts.append(at)
            at += len(word) + 1
        # Every title written without spaces or hyphens, in one string: "whch520" finds "Sony WH-CH520".
        self._titles = '\n'.join(self.joined)
        self._title_starts, at = [], 0
        for j in self.joined:
            self._title_starts.append(at)
            at += len(j) + 1

    def titles_containing(self, part: str) -> list[int]:
        """Rows whose joined title contains ``part`` (a model code the query writes without separators)."""
        out, pos = [], self._titles.find(part)
        while pos >= 0:
            i = bisect_right(self._title_starts, pos) - 1
            out.append(i)
            pos = self._titles.find(part, self._title_starts[i] + len(self.joined[i]) + 1)
        return out

    def containing(self, part: str) -> list[str]:
        """Index words that contain ``part`` (a partial model code such as "ls27cg55")."""
        out, pos = [], self._blob.find(part)
        while pos >= 0:
            i = bisect_right(self._starts, pos) - 1
            out.append(self.vocabulary[i])
            pos = self._blob.find(part, self._starts[i] + len(self.vocabulary[i]) + 1)
        return out

    def best(self, query: str, k: int, weight=None) -> list[tuple[float, dict]]:
        q = [t for t in tokens(query) if t not in STOP] or tokens(query)
        if not q:
            return []
        wanted = set(tokens(query))
        weights = [weight(t) if weight else 1.0 for t in q]
        total = sum(weights) or 1.0
        candidates = set()
        for t in q:
            candidates.update(self.lookup.get(t, ()))
            if len(t) >= 4:  # partial model codes: "ls27cg55" finds "ls27cg552emxue", "mly33" finds "mly33pa"
                for word in self.containing(t):
                    if word != t:
                        candidates.update(self.lookup[word])
            if is_code(t):   # "whch520" is in no title word, only in "Sony WH-CH520" written together
                candidates.update(self.titles_containing(t))
        for _, glued in glued_pairs(q):   # "wh 1000xm5" -> titles with "wh1000xm5"
            candidates.update(self.titles_containing(glued))
        scored = []
        for i in candidates:
            words, joined, more = self.title_words[i], self.joined[i], self.more_words[i]
            got = 0.0
            for t, w, hit in zip(q, weights, matched_words(q, words, joined, self.title_tokens[i])):
                if hit:
                    got += w
                elif t in more or (len(t) >= 4 and any(t in m for m in more)):
                    got += 0.5 * w
            penalty = accessory_factor(wanted, self.title_tokens[i], q)
            scored.append((got / total * penalty, tie_break(q, words), i))
        # Equal matches: the listing closest to what was asked ("iPhone 16" before "iPhone 16 Pro Max").
        scored.sort(key=lambda x: (-x[0], x[1], x[2]))
        return [(s, self.rows[i]) for s, _, i in scored[:k]]


_INDEXES: dict[str, tuple[float, PreparedIndex]] = {}   # index file path -> (mtime, prepared index)
_INDEXES_LOCK = threading.Lock()


def load_index(path: Path) -> PreparedIndex:
    """One prepared index per file and process, reloaded only when the file changes."""
    key = str(path)
    mtime = path.stat().st_mtime if path.is_file() else 0.0
    with _INDEXES_LOCK:
        cached = _INDEXES.get(key)
        if cached and cached[0] == mtime:
            return cached[1]
        payload = json.loads(path.read_text(encoding='utf-8')) if mtime else {}
        payload = payload if isinstance(payload, dict) else {}
        rows = payload.get('rows') if isinstance(payload.get('rows'), list) else []
        prepared = PreparedIndex(rows)
        prepared.fetched_at = _parse_time(payload.get('fetched_at'))
        _INDEXES[key] = (mtime, prepared)
        return prepared


@dataclass
class SearchReport:
    hits: list[Hit]
    shops_asked: int
    shops_answered: int
    failures: dict[str, str]
    seconds: float
    local_s: float = 0.0                     # time spent in local index and catalog lookups
    slowest: tuple = ()                      # the slowest live shops: (shop_id, seconds)
    products: tuple = ()                     # full products a shop returned with its search answer (read now)
    sources: dict = field(default_factory=dict)    # shop_id -> 'catalog' | 'live' | 'index' | 'local'
    no_fresh: dict = field(default_factory=dict)   # shop_id -> 'missing' | 'stale': no fresh catalogue snapshot


class ShopSearch:
    def __init__(self, web: SafeWeb, shops: list | None = None, *, cache_dir: Path = CACHE_DIR,
                 now=lambda: datetime.now(timezone.utc), workers: int = 12, local_dir: Path | None = None,
                 weights: 'WordWeights | None' = None, catalog_first: bool = True,
                 max_age: timedelta | None = None):
        # local_dir: a folder of full shop catalogs (title, price, stock per product). A shop that has a
        # file there is searched locally instead of through its live search endpoint, whatever its age.
        # catalog_first: a shop with a fresh snapshot in cache_dir (the daily catalogue) is searched there;
        # False is the earlier live-first search, kept for the live-first vs catalogue-first comparison.
        self.local_dir = Path(local_dir) if local_dir else None
        self.weights = weights   # how distinctive each word is; built by warm() or passed in
        self.agent_interface = True   # read Shopify shops through their published agent interface
        self.web = web
        # Every directory entry, including disabled and trial shops: a buyer's link to one is not an outside
        # seller's (#368).
        self.directory = list(shops if shops is not None else shop_dir.load())
        listed = [s for s in self.directory if s.enabled]
        # Shops still on their same-day admission trial (#310) are not searched for buyers yet.
        self.trial_skipped = sorted(s.shop_id for s in listed if getattr(s, 'trial', False))
        self.shops = [s for s in listed if not getattr(s, 'trial', False)]
        self.cache_dir, self.now, self.workers = Path(cache_dir), now, workers
        self.catalog_first = catalog_first
        self.max_age = max_age   # None: CATALOG_MAX_AGE, or TECHSCOUT_CATALOG_MAX_AGE_HOURS when set
        self.snapshot_status: dict | None = None   # what ensure_snapshot did at the start of the run
        self._folder: tuple | None = None          # (folder signature, CatalogFolder)
        self._folder_lock = threading.Lock()
        self._index: dict[str, list[dict]] = {}

    # ---- the local catalogue snapshot ------------------------------------------------------
    def _signature(self) -> tuple:
        if not self.cache_dir.is_dir():
            return ()
        out = []
        for p in self.cache_dir.glob('*.json'):
            try:
                out.append((p.name, p.stat().st_mtime))
            except OSError:   # replaced while listed
                continue
        return tuple(sorted(out))

    def catalog(self) -> CatalogFolder:
        """The local catalogue folder as it is now (re-read only when a file in it changes)."""
        sig = self._signature()
        with self._folder_lock:
            if self._folder is None or self._folder[0] != sig:
                self._folder = (sig, CatalogFolder(self.cache_dir))
            return self._folder[1]

    def allowed_age(self) -> timedelta:
        return self.max_age or catalog_max_age()

    def freshness(self, shop, folder: CatalogFolder | None = None) -> str | None:
        """None when the shop has a fresh catalogue snapshot; else 'missing' or 'stale'."""
        folder = folder or self.catalog()
        if shop.shop_id not in folder.shops:
            return 'missing'
        age = folder.age(shop.shop_id, self.now())
        if age is None or age > self.allowed_age():
            return 'stale'   # an unknown read time is not trusted either
        return None

    def source(self, shop, folder: CatalogFolder | None = None) -> str:
        """How this shop is searched: 'local' (local_dir), 'catalog' (fresh daily catalogue), 'live' (a
        request to the shop now) or 'index' (its catalogue file however old: it has no live search)."""
        if self.local_dir is not None and (self.local_dir / f'{shop.shop_id}.json').is_file():
            return 'local'
        if self.catalog_first and self.freshness(shop, folder) is None:
            return 'catalog'
        if shop.platform not in ('shopify', 'woocommerce') and (shop.platform in ('merchant_feed', 'html')
                                                                or bool(shop.feed_url)):
            return 'index'
        return 'live'

    def ensure_snapshot(self, run_id: str | None = None, *, fetch=store_fetch) -> dict:
        """Bring the local catalogue up to date at the start of a run, with ``catalog_store fetch``.

        With ``run_id`` (an evaluation lock's pinned run), that run is put in place unless it already is;
        a failure raises, because the run must not go ahead on another catalogue. Without it, the latest
        snapshot is fetched when the folder is empty, its newest shop snapshot is older than the allowed
        age, or the local copy of the latest catalogue was fetched over ``REFETCH_AFTER`` ago. A folder
        holding a pinned run is kept as it is (an evaluation fetched it). A failed fetch of the latest is
        reported and the run goes on: shops without a fresh snapshot are asked live."""
        folder, now = self.catalog(), self.now()
        need = None
        if run_id:
            if folder.pinned_run != run_id or not folder.shops:
                need = f'catalogue run {run_id} requested'
        elif folder.pinned_run:
            pass   # fetched for an evaluation lock: never replaced by the latest behind its back
        elif not folder.shops:
            need = 'no local catalogue'
        else:
            newest = folder.newest()
            if newest is None or now - newest > self.allowed_age():
                need = 'the local catalogue is older than the allowed age'
            elif folder.manifest is not None and (folder.written_at is None
                                                  or now - folder.written_at > REFETCH_AFTER):
                need = 'the local copy of the latest catalogue is over a day old'
        if need is None:
            status = dict(action='kept', run_id=folder.run_id(), pinned=bool(folder.pinned_run))
        else:
            try:
                result = fetch(self.cache_dir, run_id)
                status = dict(action='fetched', reason=need, run_id=run_id or self.catalog().run_id(),
                              **{k: v for k, v in (result or {}).items() if k in ('shops', 'rows', 'priced', 'runs')})
            except Exception as exc:  # noqa: BLE001 - a database error can quote connection details
                from app.scout.catalog_store import StoreError
                said = str(exc)[:200] if isinstance(exc, (LookupError, StoreError)) else type(exc).__name__
                if run_id:
                    raise RuntimeError(f'catalogue run {run_id} could not be fetched: {said}') from None
                status = dict(action='failed', reason=need, error=said, run_id=folder.run_id())
        self.snapshot_status = status
        return status

    def catalog_record(self) -> dict:
        """For every run record: the catalogue run, and each shop's snapshot age and how it is searched."""
        folder, now = self.catalog(), self.now()
        shops = {}
        for s in self.shops:
            entry = folder.shops.get(s.shop_id)
            age = folder.age(s.shop_id, now)
            shops[s.shop_id] = dict(run_id=entry['run_id'] if entry else None,
                                    age_hours=None if age is None else round(age.total_seconds() / 3600, 1),
                                    sha256=entry['sha256'] if entry else None, search=self.source(s, folder))
        try:
            where = self.cache_dir.resolve().relative_to(ROOT).as_posix()
        except ValueError:
            where = self.cache_dir.name   # no local user paths in records
        return dict(catalog_first=self.catalog_first, folder=where, run_id=folder.run_id(),
                    pinned_run=folder.pinned_run, runs=folder.run_ids(),
                    max_age_hours=round(self.allowed_age().total_seconds() / 3600, 1),
                    at=now.astimezone(timezone.utc).isoformat(timespec='seconds'), shops=shops,
                    no_fresh=sorted(s.shop_id for s in self.shops if self.catalog_first and self.freshness(s, folder)),
                    trial_skipped=list(self.trial_skipped), snapshot=self.snapshot_status)

    # ---- catalogue-first + live search -----------------------------------------------------
    def search(self, query: str, *, category: str | None = None, shop_ids: list[str] | None = None,
               per_shop: int = 6, limit: int = 40, deadline: float | None = None) -> SearchReport:
        started = time.monotonic()
        chosen = [s for s in self.shops
                  if (not shop_ids or s.shop_id in shop_ids)
                  and (not category or not s.categories or category in s.categories)]
        failures: dict[str, str] = {}
        results: list[Hit] = []
        answered = 0
        # With local catalogs only a few shops are still asked live: they get a shorter wait.
        limit_s = SEARCH_SECONDS if self.local_dir is None else LOCAL_SEARCH_SECONDS
        wait_s = limit_s if deadline is None else max(1.0, min(limit_s, deadline - time.monotonic()))
        folder = self.catalog()   # read once: every shop in this search is judged on the same snapshot
        sources = {s.shop_id: self.source(s, folder) for s in chosen}
        no_fresh = {}
        if self.catalog_first:
            for s in chosen:
                if sources[s.shop_id] in ('live', 'index'):
                    no_fresh[s.shop_id] = self.freshness(s, folder) or 'stale'
        # Shops searched in local data are looked up in this thread, so a slow live shop can never
        # delay or drop them; only shops that need a live request go to the pool.
        local = [s for s in chosen if sources[s.shop_id] != 'live']
        live = [s for s in chosen if sources[s.shop_id] == 'live']
        took: dict[str, float] = {}
        read: list = []   # products that came back with a shop's search answer

        def timed(shop):
            t0 = time.monotonic()
            try:
                return self._one(shop, query, per_shop, deadline, read, 'live')
            finally:
                took[shop.shop_id] = round(time.monotonic() - t0, 2)
        pool = ThreadPoolExecutor(max_workers=max(1, min(len(live), 2 * self.workers)))
        futures = {pool.submit(timed, s): s for s in live}
        t_local = time.monotonic()
        for shop in local:
            try:
                results.extend(self._one(shop, query, per_shop, deadline, None, sources[shop.shop_id]))
                answered += 1
            except FetchError as exc:
                failures[shop.shop_id] = exc.code
            except Exception as exc:  # noqa: BLE001 - one shop never sinks the search
                failures[shop.shop_id] = type(exc).__name__
        local_s = round(time.monotonic() - t_local, 2)
        done, late = wait(futures, timeout=max(0.1, wait_s - (time.monotonic() - started))) if futures else (set(), set())
        pool.shutdown(wait=False, cancel_futures=True)  # a slow shop is dropped, never waited for
        for fut in late:
            failures[futures[fut].shop_id] = 'SLOW'
        for fut in done:
            shop = futures[fut]
            try:
                hits = fut.result()
                answered += 1
                results.extend(hits)
            except FetchError as exc:
                failures[shop.shop_id] = exc.code
            except Exception as exc:  # noqa: BLE001 - one shop never sinks the search
                failures[shop.shop_id] = type(exc).__name__
        def strength(h):   # an index row matched through its SKU or variant title keeps that match
            return max(self.rank(query, h.title), h.match)
        asked = [t for t in tokens(query) if t not in STOP] or tokens(query)

        def unasked_variant(h):   # equal matches: "iPhone 16" before "iPhone 16 Pro Max" or "used"
            return tie_break(asked, set(tokens(h.title)))[0]
        ranked = sorted((h for h in results if strength(h) > 0),
                        key=lambda h: (-strength(h), h.available is False, unasked_variant(h),
                                       h.price if h.price is not None else Decimal('1e9')))
        # Every shop keeps its best hit before the list is cut, so shops whose index has no price survive.
        firsts, rest, seen_shops = [], [], set()
        for h in ranked:
            (rest if h.shop_id in seen_shops else firsts).append(h)
            seen_shops.add(h.shop_id)
        kept = sorted((firsts + rest)[:limit], key=lambda h: -strength(h))
        slowest = tuple(sorted(took.items(), key=lambda x: -x[1])[:3])
        return SearchReport(kept, len(chosen), answered, failures, round(time.monotonic() - started, 2),
                            local_s, slowest, tuple(read), sources, no_fresh)

    def is_local(self, shop) -> bool:
        """True when this shop is searched in local data (a catalogue or index file), with no request."""
        return self.source(shop) != 'live'

    def warm(self) -> int:
        """Load every local index now, so the first buyer search neither pays for it nor drops shops as slow."""
        loaded = []
        for shop in self.shops:
            for folder in (self.local_dir, self.cache_dir):
                if folder is not None and (folder / f'{shop.shop_id}.json').is_file():
                    loaded.append(load_index(folder / f'{shop.shop_id}.json'))
        self.weights = WordWeights(loaded) if loaded else None
        return len(loaded)

    def rank(self, query: str, title: str) -> float:
        """How well a listing title matches a query, on one scale for live and local results."""
        return score(query, title, weight=self.weights)

    def _one(self, shop, query: str, per_shop: int, deadline, read: list | None = None,
             source: str | None = None) -> list[Hit]:
        source = source or self.source(shop)
        if source == 'local':
            return self._indexed(shop, query, per_shop, self.local_dir)
        if source == 'catalog':
            return self._indexed(shop, query, per_shop, self.cache_dir)
        if shop.platform == 'shopify' and self.agent_interface:
            # The interface Shopify shops publish for agents: one call, products with price and stock.
            try:
                hits, products = ShopifyCatalog(self.web, shop).search(query, limit=per_shop, deadline=deadline)
                if read is not None:
                    read.extend(products)
                return hits
            except FetchError as exc:
                if exc.code not in NOT_OFFERED:
                    raise   # refused, resting or too slow: the storefront is not asked instead
        if shop.platform == 'shopify':
            client = Shopify(self.web, shop)
            if self.web.robots_for(shop.origin + '/').allows(shop.origin + '/search/suggest.json?q=x'):
                return client.search(query, limit=per_shop, deadline=deadline)
            return self._indexed(shop, query, per_shop)
        if shop.platform == 'woocommerce':
            return WooCommerce(self.web, shop).search(query, limit=per_shop, deadline=deadline)
        if shop.platform in ('merchant_feed', 'html') or shop.feed_url:
            return self._indexed(shop, query, per_shop)
        return []

    def _indexed(self, shop, query: str, per_shop: int, folder: Path | None = None) -> list[Hit]:
        index = load_index((folder or self.cache_dir) / f'{shop.shop_id}.json')
        if not index.rows:
            raise FetchError('NO_INDEX', 'this shop has no local index yet, so it was not searched')
        scored = index.best(query, per_shop, self.weights)
        hits = []
        for s, r in scored:
            if s <= 0:
                break
            hits.append(Hit(shop.shop_id, shop.name, r['title'], r['url'], money(r.get('price_min')),
                            r.get('currency') or shop.currency, r.get('available'),
                            'catalog' if folder is not None else f'index:{r.get("platform")}', match=round(s, 3)))
        return hits

    # ---- local index for shops without live search -------------------------------------------
    def index(self, shop) -> list[dict]:
        return load_index(self.cache_dir / f'{shop.shop_id}.json').rows

    def refresh(self, shop, *, mode: str = 'daily', max_pages: int | None = None) -> dict:
        """Refresh one shop's catalogue file (see app.scout.catalog_refresh). Returns its report line."""
        return ShopRefresh(self.web, shop, cache_dir=self.cache_dir, mode=mode, now=self.now,
                           sleep=self.web._sleep, max_pages=max_pages).run()

    def stale(self, shop) -> bool:
        path = self.cache_dir / f'{shop.shop_id}.json'
        if not path.is_file():
            return True
        try:
            fetched = datetime.fromisoformat(json.loads(path.read_text(encoding='utf-8'))['fetched_at'])
        except (ValueError, KeyError):
            return True
        return self.now() - fetched > INDEX_MAX_AGE

    def needs_index(self, shop) -> bool:
        if shop.platform == 'shopify':
            return not self.web.robots_for(shop.origin + '/').allows(shop.origin + '/search/suggest.json?q=x')
        return shop.platform == 'html' or bool(shop.feed_url)


USAGE = ('usage: python -m app.scout.catalog refresh [--catch-up] [--max-pages N] [--run ID] [shop_id ...]'
         ' | search <words>')
LOCKED_EXIT = 3   # an evaluation lock is active (the same code as catalog_store eval-lock status)
RETRY_WINDOW_S = 140 * 60   # the nightly refresh step stops at 150 min: retries end before (#538)


def active_eval_lock() -> dict | None:
    """The active evaluation lock in the catalogue database, or None. Raises when it cannot be checked."""
    from app.scout.catalog_store import CatalogStore
    store = CatalogStore.from_env()
    try:
        return store.active_lock()
    finally:
        store.engine.dispose()


def open_ledger():
    from app.accounting import Ledger
    return Ledger.configured()


def refresh_run_id() -> str:
    return 'local-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')


NIGHTLY_OFF_REASON = 'nightly refresh is off for this shop in the directory (nightly_refresh: false, #363)'


def refresh_selection(listed: list, wanted: set[str]) -> tuple[list, list]:
    """The shops a ``catalog refresh`` reads, and the ones it skips without a request.

    Disabled shops are never read. With no shop named, shops with ``nightly_refresh: false`` are skipped:
    nothing is requested or booked for them, and their last catalogue file is published again unchanged.
    A shop named on the command line is read even then (a catch-up from a PC)."""
    enabled = [s for s in listed if s.enabled and (not wanted or s.shop_id in wanted)]
    if wanted:
        return enabled, []
    return ([s for s in enabled if getattr(s, 'nightly_refresh', True)],
            [s for s in enabled if not getattr(s, 'nightly_refresh', True)])


def skipped_report(shop) -> dict:
    """The report line of a shop the refresh skipped on purpose: status ``skipped`` is not a health alert."""
    return dict(shop_id=shop.shop_id, status='skipped', reason=NIGHTLY_OFF_REASON, rows=None, priced=None,
                requests=0)


def main(argv: list[str]) -> int:
    if argv and argv[0] == 'refresh':
        args, mode, max_pages, wanted, run_id = list(argv[1:]), 'daily', None, set(), None
        while args:
            arg = args.pop(0)
            if arg == '--catch-up':
                mode = 'catch-up'
            elif arg == '--max-pages' and args and args[0].isdigit():
                max_pages = int(args.pop(0))
            elif arg == '--run' and args and re.fullmatch(r'[A-Za-z0-9_.-]{1,60}', args[0]):
                run_id = args.pop(0)
            elif arg.startswith('-'):
                print(USAGE, file=sys.stderr)
                return 2
            else:
                wanted.add(arg)
        shops, skipped = refresh_selection(shop_dir.load(), wanted)
        if wanted - {s.shop_id for s in shops}:
            print(f'unknown or disabled shops: {sorted(wanted - {s.shop_id for s in shops})}', file=sys.stderr)
            return 2

        # No catalogue reads during an evaluation (#324): the lock is checked first and again while reading.
        try:
            lock = active_eval_lock()
        except Exception as exc:  # noqa: BLE001 - never print connection details
            print(f'catalog refresh: the evaluation lock could not be checked ({type(exc).__name__}); '
                  'nothing was read', file=sys.stderr)
            return 2
        if lock:
            print(f"catalog refresh: evaluation lock #{lock['issue']} is active since {lock['since']} "
                  f"(catalogue run {lock['catalog_run']}); refused until `catalog_store eval-lock end`",
                  file=sys.stderr)
            return LOCKED_EXIT
        from app.accounting import BudgetDenied
        try:
            ledger = open_ledger()
        except BudgetDenied as exc:
            print(f'catalog refresh: every request is booked in the shared ledger: {exc}', file=sys.stderr)
            return 2
        booking = LedgerBooking(ledger, run_id or refresh_run_id(), shops, catch_up=mode == 'catch-up',
                                lock_check=active_eval_lock)

        def emit(report):
            report = {**report, **booking.finish(report['shop_id'])}
            print(json.dumps(report, ensure_ascii=False), flush=True)
        for shop in skipped:   # no request and no ledger booking: only the report line
            print(json.dumps(skipped_report(shop), ensure_ascii=False), flush=True)
        try:
            # A shop dropped by the ledger is retried at the end, within the nightly step's time (#538).
            retry_until = time.monotonic() + RETRY_WINDOW_S if mode == 'daily' else None
            refresh_all(catalogue_web(booker=booking), shops, cache_dir=CACHE_DIR, mode=mode, max_pages=max_pages,
                        emit=emit, retry_until=retry_until)
        finally:
            booking.close()
        return 0
    web = SafeWeb(min_interval_s=0.6, per_host_cap=60, run_cap=2000, max_bytes=40 * 1024 * 1024)
    search = ShopSearch(web)
    if argv and argv[0] == 'search':
        report = search.search(' '.join(argv[1:]))
        print(f'{len(report.hits)} hits from {report.shops_answered}/{report.shops_asked} shops in '
              f'{report.seconds}s; failures {report.failures}')
        for h in report.hits[:25]:
            print(f'  {h.shop_name:22} {str(h.price):>9} {h.currency or "":3} {str(h.available):5} {h.title[:70]}')
        return 0
    print(USAGE)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
