"""How many shop requests the catalogue may book: per shop per night, per day, and per week of catch-up (#538).

The nightly refresh no longer shares one first-come pool. Each shop gets its own **nightly allowance**: the
pages its own plan needs (new and changed pages plus its revisit share, see ``ShopRefresh.plan``) and the
requests to find them (robots.txt, the sitemaps, Shopify's ``meta.json``), up to a fixed per-shop
**ceiling** that depends only on how the shop is read:

=====================  =========================================================================
how the shop is read   ceiling (requests a night)
=====================  =========================================================================
merchant feed          ``FEED_CEILING``: robots.txt and the feed
WooCommerce Store API  ``LISTING_CEILING``: robots.txt and up to ``WOO_MAX_PAGES`` listing pages
sitemap + pages        ``PAGE_CEILING`` page reads plus ``SITEMAP_OVERHEAD`` (robots.txt, sitemap
(HTML and Shopify)     files, ``meta.json``)
=====================  =========================================================================

The **daily cap** of the ledger's ``catalogue:<UTC day>`` scope is calculated from ``config/scout-shops.json``:
the sum of the ceilings of every enabled shop, plus ``DAILY_MARGIN`` for manual runs and the end-of-run
retry. So one shop can never starve another, a new shop adds a known, bounded cost, and reaching the cap
means something is wrong: the health check posts a ``budget`` alert naming the shops it cut off.

First reads and unfinished catch-up passes are not the nightly run's work: the catch-up job reads them one
shop at a time (``app.scout.catalog_catchup``), booked in the weekly ``catalogue:catch-up:<ISO week>`` scope
of ``CATCH_UP_WEEKLY`` requests, sized for a few new shops a week.

Only the standard library is imported here: ``app.accounting`` reads the daily cap from this module.
"""
from __future__ import annotations

from functools import lru_cache
import json
import math
from pathlib import Path

from app.scout import shops as shop_dir

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = shop_dir.directory_dir() / 'scout-shops.json'   # config/ in repo mode (#556)

PAGE_CEILING = 3000        # product page reads a night for one sitemap shop (about 100 min at 2 s)
SITEMAP_MAX_FILES = 300    # sitemap files read in one walk (961souq alone lists 82 product sitemaps)
SITEMAP_OVERHEAD = SITEMAP_MAX_FILES + 10    # sitemap files, robots.txt, meta.json and a few retried reads
WOO_MAX_PAGES = 200        # Store API listing pages (100 products a page)
LISTING_CEILING = WOO_MAX_PAGES + 10
FEED_CEILING = 10
DAILY_MARGIN = 0.10        # the daily cap is the sum of the ceilings plus 10%
CATCH_UP_WEEKLY = 40_000   # catch-up reads a week: about four new 5,000-product shops plus one backlog
# A sitemap shop with more unread pages than this has an unfinished first read: the nightly run skips it and
# the catch-up job reads it. Fewer unread pages are ordinary nightly work (new pages, a page that failed).
UNREAD_FIRST_READ = 300


def reads_pages(platform: str | None, feed_url: str | None = None) -> bool:
    """Whether the shop is read page by page from its sitemaps (HTML and Shopify shops without a feed)."""
    return not feed_url and platform in ('shopify', 'html', 'merchant_feed')


def ceiling(platform: str | None, feed_url: str | None = None) -> int:
    """The most requests one shop may book in one nightly run."""
    if feed_url:
        return FEED_CEILING
    if platform == 'woocommerce':
        return LISTING_CEILING
    if reads_pages(platform):
        return PAGE_CEILING + SITEMAP_OVERHEAD
    return FEED_CEILING   # nothing to read for this platform; a few requests at most


def shop_ceiling(shop) -> int:
    """``ceiling`` for a directory entry: a ``Shop`` or a registry dict."""
    get = shop.get if isinstance(shop, dict) else (lambda k, d=None: getattr(shop, k, d))
    return ceiling(get('platform'), get('feed_url'))


def daily_cap_for(entries) -> int:
    """The calculated daily cap: the ceilings of every enabled shop, plus the margin."""
    total = sum(shop_ceiling(e) for e in entries
                if (e.get('enabled', True) if isinstance(e, dict) else getattr(e, 'enabled', True)) is not False)
    return math.ceil(total * (1 + DAILY_MARGIN))


@lru_cache(maxsize=1)
def daily_cap(path: str | None = None) -> int:
    """The daily cap worked out from ``config/scout-shops.json`` (read once per process)."""
    if path is None:
        shop_dir.ensure_current()
    raw = json.loads(Path(path or REGISTRY).read_text(encoding='utf-8'))
    return daily_cap_for(raw['shops'])
