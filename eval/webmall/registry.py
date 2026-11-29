"""A temporary shop registry for WebMall's four offline shops.

The scout normally reads the reviewed Lebanese directory (``config/scout-shops.json``). For the WebMall
run it is handed this list instead, through ``ShopSearch(web, shops=...)``, so the team directory, the
catalogue and the checker are never edited. The shops are WooCommerce shops, read through the Store API
like any WooCommerce shop in the directory.
"""
from __future__ import annotations

from app.scout.shops import Shop

# The names WebMall's own task code substitutes for "Shop1".."Shop4" (browsergym/webmall/task.py).
SHOP_NAMES = ('E-Store Athletes', 'TechTalk', 'CamelCases', 'Hardware Cafe')
# Stand-in https hosts under the reserved .test domain (RFC 6761): they never resolve on the internet.
BRIDGE_HOSTS = tuple(f'webmall-{i}.test' for i in range(1, 5))
# Where WebMall's Docker setup serves the shops (WebMall .env.example: SHOP1_URL .. SHOP4_URL).
DEFAULT_LOCAL = tuple(f'http://localhost:{8080 + i}' for i in range(1, 5))
PROVENANCE = 'WebMall benchmark offline shop (arXiv 2508.13024), issue #312; not a Lebanese shop'


def webmall_shops(hosts: tuple[str, ...] = BRIDGE_HOSTS) -> list[Shop]:
    """The four WebMall shops as directory entries, at their stand-in https origins."""
    if len(hosts) != len(SHOP_NAMES):
        raise ValueError('WebMall has exactly four shops')
    return [Shop(shop_id=f'webmall_{i}', name=name, origin=f'https://{host}', platform='woocommerce',
                 provenance=PROVENANCE, notes='local Docker copy, reached through eval/webmall/bridge.py')
            for i, (name, host) in enumerate(zip(SHOP_NAMES, hosts), start=1)]
