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
MAX_LINKS = 2            # outside-directory links read (requested) in one run
MAX_ROWS = 10            # links reported one by one; any further ones are counted in one 'ignored' row
LINK_READ_S = 15.0       # time allowed for reading them, before the first model turn
LOGIN_WALL = ('instagram.com', 'instagr.am', 'threads.net', 'facebook.com', 'fb.com', 'fb.me', 'fb.watch', 'm.me',
              'messenger.com', 'wa.me', 'whatsapp.com', 'whatsapp.net', 'tiktok.com')
# A price-like amount in page text (USD, LBP or another currency, in Latin or Arabic writing). Only used to tell a
# page with some price on it from one without any; whether an offer's price can be checked is verify's decision.
CURRENCY = r'(?:US\$|\$|\bUSD\b|\bLBP\b|\bL\.L\.?|\bLL\b|ل\.ل|ليرة|دولار|€|\bEUR\b)'
PRICE_HINT = re.compile(rf'{CURRENCY}\s*[\d٠-٩]|[\d٠-٩][\d٠-٩,.\s]*{CURRENCY}', re.IGNORECASE)
UNREADABLE = ('login', 'robots', 'challenge', 'failed', 'disabled', 'skipped')
SELLER = 'outside the reviewed shop directory (not reviewed by TechScout)'
REASON = {   # what the model is told about a link that could not be read
    'login': 'the site shows its pages only after a login (social media); nothing was requested',
    'robots': "the site's robots.txt does not allow reading this page",
    'challenge': 'the site answered with a bot check, which is never bypassed',
    'failed': 'the page could not be read ({error})',
    'not_product': 'no price was found in the page text, so it is not a product listing that can be checked',
    'disabled': 'the shop is in the shop directory but not live ({error}); its pages are not read',
    'skipped': f'not read: at most {MAX_LINKS} links to other sellers are read in one search',
}


def links_in(text: str | None) -> list[str]:
    """The http(s) links in the buyer's words, in order and without repeats, each in its normal form (``link_key``).
    Trailing punctuation is dropped. Links longer than ``MAX_URL`` or with an unusable address are ignored."""
    out: list[str] = []
    for match in URL.finditer(text or ''):
        url = link_key(match.group(0).rstrip(TRAILING))
        if url and len(url) <= MAX_URL and url not in out:
            out.append(url)
    return out


def ascii_host(host: str | None) -> str | None:
    """A host as the network sees it: IDNA (ASCII) form, lower case, no trailing dot. 'Shop。Example.' and
    'shop.example' are one host, as they are for the HTTP client and the resolver. None when it cannot be encoded."""
    host = (host or '').strip()
    if not host:
        return None
    if ':' in host:
        return host.lower()   # an IPv6 literal
    try:
        host = host.encode('idna').decode('ascii')
    except UnicodeError:
        return None
    return host.lower().rstrip('.') or None


def link_key(url: str) -> str | None:
    """One written form for an outside page, used to read it at most once (#368): https (the only scheme the reader
    uses), the host in ASCII form, no default port, the path and query as written, no fragment (never sent to a site).
    The query is kept: an outside site may route its pages by query string. A URL with user details is kept as
    written (the reader refuses it). None for an unusable address."""
    if url[:7].lower() == 'http://':
        url = 'https://' + url[7:]
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    host = ascii_host(parts.hostname)
    if not host:
        return None
    if parts.username is not None or parts.password is not None:
        return url.split('#')[0]
    netloc = (f'[{host}]' if ':' in host else host) + (f':{port}' if port not in (None, 443) else '')
    return urlunsplit(('https', netloc, parts.path or '/', parts.query, ''))


def host_of(url: str) -> str:
    return ascii_host(urlsplit(url).hostname) or ''


def page_key(url: str) -> str:
    """The page a URL names, whatever its query: https, the ASCII host and the path."""
    parts = urlsplit(url)
    return urlunsplit(('https', ascii_host(parts.hostname) or '', parts.path or '/', '', ''))


def login_wall(host: str) -> bool:
    host = host.lower().removeprefix('www.')
    return any(host == d or host.endswith('.' + d) for d in LOGIN_WALL)


def read_buyer_links(tools, text: str | None) -> tuple[list[dict], list[dict]]:
    """Read the buyer's links to sellers outside the directory, once each, through the run's tools.

    Returns ``(rows, views)``: a row per link for the run record (url, host, status, obs, error) and what the model
    is shown (the read result, or the reason it could not be read). ``status`` is ``product`` (structured product
    data), ``page`` (page text with a USD or LBP amount), ``not_product`` (no such amount on the page), or one of
    ``UNREADABLE``. At most ``MAX_LINKS`` links are requested; a further link is ``skipped`` and the buyer is told.
    Links that send no request (social media, a shop that is not live) do not count towards that limit. Links beyond
    ``MAX_ROWS`` are counted in one last row with status ``ignored``."""
    from app.scout.verify import currency_amounts

    rows, views, requested, ignored = [], [], 0, 0
    for url in links_in(text):
        host = host_of(url)
        if tools._shop_for(url) is not None:
            continue   # a live directory shop: the agent opens it like any other directory page
        if len(rows) == MAX_ROWS:
            ignored += 1
            continue
        shop = _directory_entry(tools, host)   # in the directory but not live: switched off or on trial
        row = dict(url=url, host=host, outside_directory=shop is None, status=None, obs=None, error=None)
        view = dict(url=url, seller=SELLER if shop is None else f'{shop.name}, in the shop directory but not live')
        if shop is not None:
            why = 'on its admission trial' if shop.enabled else 'switched off: ' + (shop.notes or 'no reason recorded')
            row.update(status='disabled', error=why[:140])
        elif login_wall(host):
            row['status'] = 'login'
        elif requested == MAX_LINKS:
            row['status'] = 'skipped'
        else:
            requested += 1
            tools.allow_link(url)
            result = tools.run_one(dict(tool='open', url=url))['result']
            tools.close_link(url)   # used up, whatever happened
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
                priced = obs is not None and bool(currency_amounts(obs.text) or PRICE_HINT.search(obs.text))
                row.update(status='page' if priced else 'not_product', obs=result.get('obs'))
                view['read'] = {k: result.get(k) for k in ('obs', 'kind', 'title', 'url', 'text', 'note')}
        view['status'] = row['status']
        if row['status'] in UNREADABLE:
            view['note'] = 'This link is not opened in this run; search the directory from what it shows.'
        if row['status'] in REASON:
            view['reason'] = REASON[row['status']].format(error=row['error'])
        rows.append(row)
        views.append(view)
    if ignored:
        rows.append(dict(url=None, host=None, outside_directory=None, status='ignored', obs=None, error=None,
                         count=ignored))
    return rows, views


def _directory_entry(tools, host: str):
    """The directory entry for a host that is not live (disabled or on trial), or None for an outside seller."""
    bare = (ascii_host(host) or '').removeprefix('www.')
    for shop in getattr(tools.search_engine, 'directory', None) or ():
        if (ascii_host(shop.host) or '').removeprefix('www.') == bare:
            return shop
    return None


def _robots_refused(tools, url: str) -> bool:
    """Whether the linked site's own robots.txt was read and refuses this page. The reader also says ROBOTS when a
    robots.txt could not be read at all (unreachable, a non-public address) or when a redirect target is refused; the
    buyer is then told the page could not be read, not that the site refuses it. The rules are cached for the run,
    so this sends nothing."""
    try:
        rules = tools.web.robots_for(url)
    except FetchError:
        return False
    return not getattr(rules, 'disallow_all', False) and not rules.allows(url)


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
    return list(dict.fromkeys(r['host'] for r in rows if r['host']
                              and r['status'] not in ('login', 'disabled') and not _ip_literal(r['host'])))


def link_notes(rows: list[dict], offers, lang: str = 'en', *, unreadable_only: bool = False) -> str:
    """The buyer-facing lines about their links (code writes them, in the buyer's language): exactly why a link could
    not be read, or that a page was read but gave no offer. A link whose offer is shown needs no line: its card and
    the fixed buyer-listing label say what it is. Offers are matched to links by the observation they were built
    from. ``unreadable_only`` keeps only the lines about links that could not be read (the clarify answer)."""
    lines = []
    shown = {e.get('obs') for o in offers for e in (o.evidence or [])[:1]}
    for r in rows:
        status = r['status']
        if status == 'ignored':
            lines.append(t('links_ignored', lang, count=r['count'], max=MAX_LINKS))
        elif status in UNREADABLE or status == 'not_product':
            if r['obs'] is None or r['obs'] not in shown:
                lines.append(t(f'link_{status}', lang, host=r['host']))
        elif not unreadable_only and r['obs'] not in shown:
            lines.append(t('link_no_offer', lang, host=r['host']))
    lines = list(dict.fromkeys(lines))   # two links to one site that fail the same way: one line
    return '\n' + '\n'.join(lines) if lines else ''
