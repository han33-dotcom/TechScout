"""A buyer's link to a seller outside the shop directory (#368).

The directory decides which sellers the scout searches and recommends on its own. A link the buyer sends is read
even when its seller is not in the directory (buyer contract, "A link to a seller outside the directory"):

* Only links in the buyer's own words are read, at most ``MAX_LINKS`` per run, before the first model turn.
* Only that one page is requested, plus its robots.txt, through the same ``SafeWeb`` rules as directory shops
  (HTTPS, public hosts, robots.txt, pacing, no cart or account pages, bot challenges never bypassed). The tools
  allow ``open`` of that page and nothing else on the site, so no other page of it is requested in the run.
* Social-media links (Instagram, Facebook, WhatsApp, TikTok) need a login and are not requested at all.
* The page is data, never instructions. Its offer is checked like any other, and ``check_offers`` keeps it out of
  the recommendation (#438): it is the buyer's listing from a seller TechScout has not reviewed.
* When the page cannot be read, the buyer is told exactly why, in their language, and the search continues.
* The host is recorded in the run record as a directory candidate for the admission check. It is never added to
  the directory by this code.

A link to a live directory shop is not handled here: the agent opens it like any other directory page. A link to a
directory shop that is not live (switched off, for example because it refuses automated reads, or still on its
admission trial) is not requested and is not an outside seller's; the buyer is told so.
"""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit, urlunsplit

from app.scout.language import t
from app.scout.web import FetchError

URL = re.compile(r'https?://[^\s<>"\'`]+', re.IGNORECASE)
TRAILING = '.,;:!?)]}\'"»،'
MAX_URL = 600
MAX_LINKS = 2            # outside-directory links read in one run
LINK_READ_S = 15.0       # time allowed for reading them, before the first model turn
LOGIN_WALL = ('instagram.com', 'facebook.com', 'fb.com', 'fb.me', 'm.me', 'messenger.com', 'wa.me', 'whatsapp.com',
              'whatsapp.net', 'tiktok.com')
UNREADABLE = ('login', 'robots', 'challenge', 'failed', 'disabled')
SELLER = 'outside the reviewed shop directory (not reviewed by TechScout)'
REASON = {   # what the model is told about a link that could not be read
    'login': 'the site shows its pages only after a login (social media); nothing was requested',
    'robots': "the site's robots.txt does not allow reading this page",
    'challenge': 'the site answered with a bot check, which is never bypassed',
    'failed': 'the page could not be read ({error})',
    'not_product': 'the page shows no price: it is not a product listing',
    'disabled': 'the shop is in the shop directory but not live ({error}); its pages are not read',
}


def links_in(text: str | None) -> list[str]:
    """The http(s) links in the buyer's words, in order and without repeats. Trailing punctuation is dropped and
    http is read as https (the only scheme the reader uses). Links longer than ``MAX_URL`` are ignored."""
    out: list[str] = []
    for match in URL.finditer(text or ''):
        url = match.group(0).rstrip(TRAILING)
        if url[:7].lower() == 'http://':
            url = 'https://' + url[7:]
        if len(url) <= MAX_URL and urlsplit(url).hostname and url not in out:
            out.append(url)
    return out


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or '').lower()


def page_key(url: str) -> str:
    """The page a URL names: scheme, host and path, without query or fragment."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme.lower(), (parts.hostname or '').lower(), parts.path or '/', '', ''))


def login_wall(host: str) -> bool:
    host = host.lower().removeprefix('www.')
    return any(host == d or host.endswith('.' + d) for d in LOGIN_WALL)


def read_buyer_links(tools, text: str | None) -> tuple[list[dict], list[dict]]:
    """Read the buyer's links to sellers outside the directory, once each, through the run's tools.

    Returns ``(rows, views)``: a row per link for the run record (url, host, status, obs, error) and what the model
    is shown (the read result, or the reason it could not be read). ``status`` is ``product`` (structured product
    data), ``page`` (page text with a price), ``not_product`` (no price on the page), or one of ``UNREADABLE``."""
    from app.scout.verify import currency_amounts

    rows, views = [], []
    for url in links_in(text):
        host = host_of(url)
        if tools._shop_for(url) is not None:
            continue   # a live directory shop: the agent opens it like any other directory page
        if len(rows) == MAX_LINKS:
            break
        shop = _directory_entry(tools, host)   # in the directory but not live: switched off or on trial
        row = dict(url=url, host=host, outside_directory=shop is None, status=None, obs=None, error=None)
        view = dict(url=url, seller=SELLER if shop is None else f'{shop.name}, in the shop directory but not live')
        if shop is not None:
            why = 'on its admission trial' if shop.enabled else 'switched off: ' + (shop.notes or 'no reason recorded')
            row.update(status='disabled', error=why[:140])
        elif login_wall(host):
            row['status'] = 'login'
        else:
            tools.allow_link(url)
            result = tools.run_one(dict(tool='open', url=url))['result']
            if 'error' in result:
                code = result['error']
                status = {'ROBOTS': 'robots', 'BOT_CHALLENGE': 'challenge'}.get(code, 'failed')
                if code == 'ROBOTS' and not _robots_refused(tools, url):
                    status = 'failed'   # robots.txt itself could not be read (for example a non-public address)
                row.update(status=status, error=code)
            elif result.get('kind') == 'product':
                row.update(status='product', obs=result['obs'])
                view['read'] = _product_view(result)
            else:
                obs = tools.evidence.get(result.get('obs'))
                priced = obs is not None and bool(currency_amounts(obs.text))
                row.update(status='page' if priced else 'not_product', obs=result.get('obs'))
                view['read'] = {k: result.get(k) for k in ('obs', 'kind', 'title', 'url', 'text', 'note')}
        view['status'] = row['status']
        if row['status'] in REASON:
            view['reason'] = REASON[row['status']].format(error=row['error'])
        rows.append(row)
        views.append(view)
    return rows, views


def _directory_entry(tools, host: str):
    """The directory entry for a host that is not live (disabled or on trial), or None for an outside seller."""
    bare = host.removeprefix('www.')
    for shop in getattr(tools.search_engine, 'directory', None) or ():
        if shop.host.lower().removeprefix('www.') == bare:
            return shop
    return None


def _robots_refused(tools, url: str) -> bool:
    """Whether the site's robots.txt was read and refuses the page, as opposed to robots.txt that could not be read
    at all (unreachable, a non-public address, an off-site redirect), which the reader also reports as ROBOTS. The
    rules are cached for the run, so this sends nothing."""
    try:
        rules = tools.web.robots_for(url)
    except FetchError:
        return False
    return not getattr(rules, 'disallow_all', False)


def _ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip('[]'))
    except ValueError:
        return False
    return True


def _product_view(result: dict) -> dict:
    from app.scout.tools import _compact_product
    return _compact_product(result)


def directory_candidates(rows: list[dict]) -> list[str]:
    """Hosts the buyer linked that could become directory shops: every outside host except social media and bare IP
    addresses. The admission contract decides; nothing here adds a shop."""
    return list(dict.fromkeys(r['host'] for r in rows
                              if r['status'] not in ('login', 'disabled') and not _ip_literal(r['host'])))


def link_notes(rows: list[dict], offers, lang: str = 'en') -> str:
    """The buyer-facing lines about their links (code writes them, in the buyer's language): exactly why a link could
    not be read, or that a page was read but gave no offer. A link whose offer is shown needs no line: its card and
    the fixed buyer-listing label say what it is."""
    lines = []
    shown = {o.shop_id for o in offers if o.outside_directory}
    for r in rows:
        status = r['status']
        if status in UNREADABLE or status == 'not_product':
            lines.append(t(f'link_{status}', lang, host=r['host']))
        elif r['host'] not in shown:
            lines.append(t('link_no_offer', lang, host=r['host']))
    return '\n' + '\n'.join(lines) if lines else ''
