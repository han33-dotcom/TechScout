"""The scout's directory of Lebanese shops and how to read each one.

The directory lists shops with their origin, platform and provenance (where
we first learned of the shop). Provenance matters for honest evaluation: a shop that is
known only from the frozen evaluation references must not be added, or the held-out
score would be contaminated. ``detect`` fills in the platform from public endpoints.

Run ``python -m app.scout.shops detect https://shop.example ...`` to check new shops.

Where the directory comes from (#556, #576; the repository holds no shop list): ``TECHSCOUT_SHOPS_SOURCE``
is ``database`` (the default), the catalogue database's ``catalog.shops``. The first read in a process writes
the database's directory, evidence and blocked list as files under ``TECHSCOUT_SHOPS_DIR`` (default
``var/shop-directory``; ``app.scout.shop_store.materialize``), and every reader reads those files. A missing
or unreachable database is an error, never a quiet fallback. ``folder`` reads ``TECHSCOUT_SHOPS_DIR`` as it
is, without a database: a synthetic directory for tests and local runs; the folder must be named.
``TECHSCOUT_SHOPS_FILE`` pins ``load()`` (and the daily catalogue cap) to one exact directory file: an
evaluation run reads the directory exported with its lock (``eval/lock_289.py``), never the live database.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import sys

from app.scout.web import FetchError, SafeWeb

ROOT = Path(__file__).resolve().parents[2]
SOURCE_ENV = 'TECHSCOUT_SHOPS_SOURCE'
DIR_ENV = 'TECHSCOUT_SHOPS_DIR'
FILE_ENV = 'TECHSCOUT_SHOPS_FILE'   # an exact directory file, e.g. the one exported with an evaluation lock
SOURCES = ('database', 'folder')
DEFAULT_SOURCE = 'database'
PLATFORMS = ('shopify', 'woocommerce', 'merchant_feed', 'html', 'blocked', 'unknown')


def source(environ=os.environ) -> str:
    value = (environ.get(SOURCE_ENV) or DEFAULT_SOURCE).strip().lower()
    if value not in SOURCES:
        raise ValueError(f'{SOURCE_ENV} must be one of {SOURCES}')
    return value


def directory_dir(environ=os.environ) -> Path:
    """The folder that holds ``scout-shops.json`` and ``shop-admission/`` for this process."""
    named = environ.get(DIR_ENV)
    if source(environ) == 'folder' and not named:
        raise ValueError(f'{SOURCE_ENV}=folder needs {DIR_ENV}')
    return Path(named or ROOT / 'var' / 'shop-directory')


_materialized: Path | None = None


def ensure_current(*, force: bool = False, environ=os.environ) -> Path:
    """The directory folder, written from the database first in database mode (once per process, or again
    with ``force``). A ``folder`` source is read as it is."""
    global _materialized
    folder = directory_dir(environ)
    if source(environ) == 'database' and (force or _materialized != folder):
        from app.scout import shop_store
        store = shop_store.ShopDirectory.from_env(environ=environ)
        try:
            shop_store.materialize(store, folder)
        finally:
            store.engine.dispose()
        _materialized = folder
    return folder


def directory_file(environ=os.environ) -> Path:
    """The directory file this process reads: the pinned one, or this source's current one."""
    pinned = environ.get(FILE_ENV)
    return Path(pinned) if pinned else ensure_current(environ=environ) / 'scout-shops.json'


@dataclass
class Shop:
    shop_id: str
    name: str
    origin: str                       # https://host, no trailing slash
    platform: str = 'unknown'
    categories: list[str] = field(default_factory=list)
    provenance: str = ''
    feed_url: str | None = None       # merchant feed, when the shop publishes one
    search_url: str | None = None     # HTML search template with {q}, when robots allow it
    country: str | None = None        # as published by the shop itself (Shopify meta.json)
    city: str | None = None
    currency: str | None = None
    notes: str = ''
    enabled: bool = True
    # A shop admitted by the contract (#310) starts on trial: its catalogue is read, but buyers' searches
    # skip it and the evaluation lock does not count it as live, until its first full read passes and the
    # reading queue takes it live (no spot-check: buyer-facing claims are re-read live at search time).
    trial: bool = False
    # False: the nightly catalogue refresh skips the shop entirely (no request, no ledger booking, no health
    # alert); its last published rows carry over with their own read time, and buyer search still asks it live
    # once they are older than the catalogue's freshness limit (#363: a shop whose firewall refuses GitHub's
    # data-centre addresses). Naming the shop in `catalog refresh <shop_id>` still reads it, e.g. from a PC.
    nightly_refresh: bool = True
    # True: GitHub's runners can't read the shop (its firewall refuses them), so the nightly catalogue run
    # reads it on the AWS demo server instead and adds its rows to the same run (#532). Such a shop also has
    # ``nightly_refresh: false``, so the GitHub side of the run skips it exactly as before; if the server step
    # fails, its last rows carry over as they did.
    github_blocked: bool = False

    @property
    def host(self) -> str:
        return self.origin.split('://', 1)[-1]


def from_row(row: dict) -> Shop:
    """A directory entry (a line of the file, or a row exported from the database) as a ``Shop``."""
    return Shop(**{k: v for k, v in row.items() if k in Shop.__dataclass_fields__})


def check(shop: Shop) -> None:
    """The rules every directory entry must meet, wherever it is stored. Raises ``ValueError``."""
    if not shop.origin.startswith('https://') or shop.origin.endswith('/'):
        raise ValueError(f'{shop.shop_id}: origin must be https://host without a trailing slash')
    if shop.platform not in PLATFORMS:
        raise ValueError(f'{shop.shop_id}: unknown platform {shop.platform}')
    if not all(isinstance(v, bool) for v in (shop.trial, shop.enabled, shop.nightly_refresh,
                                             shop.github_blocked)):
        raise ValueError(f'{shop.shop_id}: trial, enabled, nightly_refresh and github_blocked must be true or false')
    if shop.github_blocked and shop.nightly_refresh:
        raise ValueError(f'{shop.shop_id}: github_blocked needs nightly_refresh: false (the server reads it)')


def load(path: Path | str | None = None) -> list[Shop]:
    """The directory: from ``path``, or this process's source (see the module docstring)."""
    if path is None:
        path = directory_file()
    raw = json.loads(Path(path).read_text(encoding='utf-8'))
    shops = [from_row(row) for row in raw['shops']]
    seen = set()
    for shop in shops:
        check(shop)
        if shop.shop_id in seen:
            raise ValueError(f'duplicate shop id {shop.shop_id}')
        seen.add(shop.shop_id)
    return shops


def detect(web: SafeWeb, origin: str) -> dict:
    """Which public structured endpoint the shop answers. One request per probe."""
    origin = origin.rstrip('/')
    found = dict(origin=origin, platform='unknown', robots='allow')
    try:
        robots = web.robots_for(origin + '/')
        if robots.disallow_all:
            found.update(platform='blocked', robots='unreachable')
            return found
    except FetchError as exc:
        found.update(platform='blocked', robots=exc.code)
        return found
    try:
        page = web.get(origin + '/meta.json', accept='json')
        data = json.loads(page.body)
        if isinstance(data, dict) and data.get('myshopify_domain'):
            found.update(platform='shopify', country=data.get('country'), city=data.get('city'),
                         currency=data.get('currency'), name=data.get('name'),
                         search_allowed=robots.allows(origin + '/search/suggest.json?q=x'),
                         catalog_allowed=robots.allows(origin + '/products.json?limit=250&page=1'))
            return found
    except (FetchError, ValueError):
        pass
    try:
        page = web.get(origin + '/wp-json/wc/store/v1/products?per_page=1', accept='json')
        data = json.loads(page.body)
        if isinstance(data, list):
            found.update(platform='woocommerce',
                         currency=(data[0].get('prices') or {}).get('currency_code') if data else None,
                         search_allowed=robots.allows(origin + '/wp-json/wc/store/v1/products?search=x'))
            return found
    except (FetchError, ValueError):
        pass
    try:
        page = web.get(origin + '/', accept='html')
        text = page.text().lower()
        found.update(platform='html', hint='shopify' if 'cdn.shopify.com' in text else
                     'magento' if 'mage/' in text or 'magento' in text else
                     'woocommerce' if 'woocommerce' in text else 'custom')
    except FetchError as exc:
        found.update(platform='blocked', error=exc.code)
    return found


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == 'detect':
        web = SafeWeb(min_interval_s=0.5)
        for origin in argv[1:]:
            print(json.dumps(detect(web, origin), ensure_ascii=False))
        return 0
    if argv and argv[0] == 'list':
        for shop in load():
            print(json.dumps(asdict(shop), ensure_ascii=False))
        return 0
    print('usage: python -m app.scout.shops detect https://shop.example ... | list')
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
