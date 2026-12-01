"""A buyer's link to a seller outside the shop directory (#368).

The directory decides which sellers the scout searches and recommends on its own. A link the buyer sends is read
even when its seller is not in the directory (buyer contract, "A link to a seller outside the directory"):

* Only links in the buyer's own words are read, at most ``MAX_LINKS`` per run, before the first model turn.
* That page is requested once, with its robots.txt, through the same ``SafeWeb`` rules as directory shops
  (HTTPS, public hosts, robots.txt, pacing, no cart or account pages, bot challenges never bypassed). As for every
  shop, a same-site redirect (the same host or its www. twin, at most four hops) is followed, each hop checked
  against its own host's robots.txt, and a page that answers "slow down" (HTTP 429) is asked once more after the
  pause it gives. A redirect to another website is reported, not followed. The tools allow one ``open`` of the
  linked page and refuse every other open or read on that site.
* Social-media links (Instagram, Threads, Facebook, WhatsApp, TikTok) need a login and are not requested at all.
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

import idna

from app.scout.language import t
from app.scout.web import FetchError

# A link ends at white space, quotes (straight or curly) or angle brackets; punctuation that ends a sentence is then
# dropped from its end, in Latin and Arabic writing.
URL = re.compile(r'https?://[^\s<>"\'`“”‘’«»]+', re.IGNORECASE)
TRAILING = '.,;:!?)]}\'"»،؟؛…。'
MAX_URL = 600
MAX_LINKS = 2            # outside-directory links read (requested) in one run
MAX_ROWS = 10            # links reported one by one; any further ones are counted in one 'ignored' row
LINK_READ_S = 15.0       # time allowed for reading them, before the first model turn
LOGIN_WALL = ('instagram.com', 'instagr.am', 'ig.me', 'threads.net', 'threads.com', 'facebook.com', 'fb.com', 'fb.me',
              'fb.watch', 'm.me', 'messenger.com', 'wa.me', 'whatsapp.com', 'whatsapp.net', 'tiktok.com')
# A price-like amount in page text, in Latin or Arabic writing. Only used to tell a page with some price on it from
# one without any; whether an offer's price can be checked is verify's decision.
CURRENCY = (r'(?:US\$|\$|\bUSD\b|\bLBP\b|\bL\.B\.P\.?|\bL\.L\.?|\bLL\b|lebanese\s+pounds?|\blira\b|ل\.ل|ليرة|دولار|€|'
            r'\bEUR\b|£|\bGBP\b|\bAED\b|\bSAR\b(?!\s*[\d.,]+\s*W\s*/\s*kg)|\bQAR\b|\bKWD\b|\bEGP\b|\bJOD\b|د\.إ|ر\.س|'
            r'درهم|ريال)')   # 'SAR 1.08 W/kg' on a phone's spec sheet is a radiation value, not a price
PRICE_HINT = re.compile(rf'{CURRENCY}\s*[\d٠-٩]|[\d٠-٩][\d٠-٩,.\s]*{CURRENCY}', re.IGNORECASE)
UNREADABLE = ('login', 'robots', 'challenge', 'failed', 'disabled', 'skipped', 'too_long', 'denied', 'off_site',
              'slowed')
# Read, but not one product with a price: the buyer gets a line saying so unless an offer from it is shown.
NO_SINGLE_PRICE = ('not_product', 'list_page')
PAGE_TEXT_CHARS = 4000   # page text of the buyer's own link given to the model (#565)
PRICE_RANGE = re.compile(r'(?:US\$|\$|\bUSD)\s*[\d٠-٩][\d٠-٩,.]*\s*[–—-]\s*(?:US\$|\$|USD)?\s*[\d٠-٩]'
                         r'|[\d٠-٩][\d٠-٩,.]*\s*(?:\$|USD)\s*[–—-]\s*[\d٠-٩]', re.IGNORECASE)
NOT_CANDIDATES = ('login', 'disabled', 'off_site')
SELLER = 'outside the reviewed shop directory (not reviewed by TechScout)'
REASON = {   # what the model is told about a link that could not be read
    'login': 'the site shows its pages only after a login (social media); nothing was requested',
    'robots': "the site's robots.txt does not allow reading this page",
    'challenge': 'the site answered with a bot check, which is never bypassed',
    'failed': 'the page could not be read ({error})',
    'not_product': 'no price TechScout can read was found in the page text, so no offer from it can be checked',
    'disabled': 'the shop is in the shop directory but not live ({error}); its pages are not read',
    'skipped': f'not read: at most {MAX_LINKS} links to other sellers are read in one search',
    'too_long': f'not read: the link is longer than {MAX_URL} characters',
    'denied': 'the link is a cart, checkout, account or store-action page, which is never opened; nothing was requested',
    # A redirect from the linked page to such a page is a read that failed (DENIED_PATH on a hop): 'failed'.
    'off_site': 'the link sends you on to a different website, which is not followed',
    'slowed': 'the site asked TechScout to slow down (HTTP 429), so the page was not read in this search',
    'list_page': 'the page lists several products or a price range, not one product with one price',
}
ERROR_STATUS = {'BOT_CHALLENGE': 'challenge', 'OFF_SITE': 'off_site', 'RATE_LIMITED': 'slowed',
                'RESTING': 'slowed'}   # ROBOTS: _robots_status decides


def links_in(text: str | None) -> list[str]:
    """The http(s) links in the buyer's words, in order and without repeats, each in its normal form (``link_key``).
    Trailing punctuation is dropped, and links with an unusable address are ignored. Links longer than ``MAX_URL``
    are kept here; ``read_buyer_links`` reports them without reading them."""
    out: list[str] = []
    for match in URL.finditer(text or ''):
        url = link_key(match.group(0).rstrip(TRAILING))
        if url and url not in out:
            out.append(url)
    return out


def ascii_host(host: str | None) -> str | None:
    """A host as the network sees it: lower case, without a trailing dot, and a non-ASCII host in its IDNA form, as the
    HTTP client encodes it (UTS 46: 'Shop。Example' is shop.example). None when it cannot be encoded."""
    host = (host or '').strip().rstrip('.。．｡')
    if not host:
        return None
    if ':' in host:
        return host.lower()   # an IPv6 literal
    if not host.isascii():
        try:
            host = idna.encode(host, uts46=True).decode('ascii')
        except (idna.IDNAError, UnicodeError):
            return None
    return host.lower().rstrip('.') or None


def _clean_path(path: str) -> str:
    """The path without '.' and '..' segments (RFC 3986, 5.2.4), as the HTTP client sends it."""
    if not path:
        return '/'
    segments = path.split('/')
    out: list[str] = []
    for segment in segments[1:] if path.startswith('/') else segments:
        if segment == '..':
            if out:
                out.pop()
        elif segment != '.':
            out.append(segment)
    clean = '/' + '/'.join(out)
    if segments[-1] in ('.', '..') and not clean.endswith('/'):
        clean += '/'
    return clean


def link_key(url: str) -> str | None:
    """One written form for an outside page, used to read it at most once (#368): https (the only scheme the reader
    uses), the host as the network sees it, no default port, the path without dot segments, the query as written, no
    fragment (never sent to a site). The query is kept: an outside site may route its pages by query string. A URL
    with user details is kept as written (the reader refuses it). None for an unusable address."""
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
    return urlunsplit(('https', netloc, _clean_path(parts.path), parts.query, ''))


def host_of(url: str) -> str:
    return ascii_host(urlsplit(url).hostname) or ''


def page_key(url: str) -> str:
    """The page a URL names, whatever its query: https, the host as the network sees it and the clean path."""
    parts = urlsplit(url)
    return urlunsplit(('https', ascii_host(parts.hostname) or '', _clean_path(parts.path), '', ''))


def login_wall(host: str) -> bool:
    host = host.lower().removeprefix('www.')
    return any(host == d or host.endswith('.' + d) for d in LOGIN_WALL)


def read_buyer_links(tools, text: str | None) -> tuple[list[dict], list[dict]]:
    """Read the buyer's links to sellers outside the directory, once each, through the run's tools.

    Returns ``(rows, views)``: a row per link for the run record (url, host, status, obs, error) and what the model
    is shown (the read result, or the reason it could not be read). ``status`` is ``product`` (structured product
    data), ``page`` (page text with a price on it), ``not_product`` (no price TechScout can read), or one of
    ``UNREADABLE``. At most ``MAX_LINKS`` links are requested; a further one is ``skipped`` and the buyer is told.
    Links that send no request (social media, a shop that is not live, a link too long to read) do not count
    towards that limit. Past ``MAX_ROWS`` rows, links that would not be read anyway are counted in one last row
    with status ``ignored``; a link that can still be read is never left out."""
    from app.scout.verify import currency_amounts

    rows, views, requested, ignored = [], [], 0, 0
    for url in links_in(text):
        host = host_of(url)
        if tools._shop_for(url) is not None:
            continue   # a live directory shop: the agent opens it like any other directory page
        shop = directory_entry(tools, host)   # in the directory but not live: switched off or on trial
        too_long = len(url) > MAX_URL
        readable = (shop is None and not login_wall(host) and not too_long and requested < MAX_LINKS
                    and not _own_path_denied(tools, url))
        if len(rows) >= MAX_ROWS and not readable:
            ignored += 1
            continue
        row = dict(url=url[:MAX_URL], host=host, outside_directory=shop is None, status=None, obs=None, error=None)
        view = dict(url=url[:MAX_URL],
                    seller=SELLER if shop is None else f'{shop.name}, in the shop directory but not live')
        if shop is not None:
            why = 'on its admission trial' if shop.enabled else 'switched off: ' + (shop.notes or 'no reason recorded')
            row.update(status='disabled', error=why[:140])
        elif login_wall(host):
            row['status'] = 'login'
        elif too_long:
            row['status'] = 'too_long'
        elif _own_path_denied(tools, url):
            row.update(status='denied', error='DENIED_PATH')   # the buyer's own link is a cart or account page
        elif requested == MAX_LINKS:
            row['status'] = 'skipped'
        else:
            requested += 1
            tools.allow_link(url)
            result = tools.run_one(dict(tool='open', url=url))['result']
            tools.close_link(url)   # used up, whatever happened
            if 'error' in result:
                code = result['error']
                status = _robots_status(tools, url) if code == 'ROBOTS' else ERROR_STATUS.get(code, 'failed')
                row.update(status=status, error=code)
            elif result.get('kind') == 'product':
                row.update(status='product', obs=result['obs'])
                view['read'] = _product_view(result)
                # What the buyer sees on that page ("1 left", "tax included", what is in the box) (#565).
                obs = tools.evidence.get(result['obs'])
                page_text = ((obs.meta or {}).get('page_text') or '') if obs is not None else ''
                if page_text:
                    view['read']['page_text'] = page_text[:PAGE_TEXT_CHARS]
            else:
                obs = tools.evidence.get(result.get('obs'))
                text = obs.text if obs is not None else ''
                priced = bool(currency_amounts(text) or PRICE_HINT.search(text))
                status = 'page' if priced else 'not_product'
                if priced and _several_prices(text, currency_amounts):
                    status = 'list_page'   # a category page or a price range: not one product with one price
                row.update(status=status, obs=result.get('obs'))
                view['read'] = {k: result.get(k) for k in ('obs', 'kind', 'title', 'url', 'text', 'note')}
        view['status'] = row['status']
        if row['status'] in UNREADABLE:
            view['note'] = 'This link is not opened in this run; search the directory from what it shows.'
        if row['status'] == 'list_page':
            view['note'] = ('Read, but it is a list of products or a price range: find the variant the buyer means in '
                            'the directory; an offer from this page needs its own quoted price.')
        if row['status'] in REASON:
            view['reason'] = REASON[row['status']].format(error=row['error'])
        rows.append(row)
        views.append(view)
    if ignored:
        rows.append(dict(url=None, host=None, outside_directory=None, status='ignored', obs=None, error=None,
                         count=ignored))
    return rows, views


def directory_entry(tools, host: str):
    """The directory entry for a host that is not live (disabled or on trial), or None for an outside seller."""
    bare = (ascii_host(host) or '').removeprefix('www.')
    for shop in getattr(tools.search_engine, 'directory', None) or ():
        if getattr(shop, 'enabled', True) and not getattr(shop, 'trial', False):
            continue   # a live shop is in the tools' own list
        if (ascii_host(shop.host) or '').removeprefix('www.') == bare:
            return shop
    return None


def _several_prices(text: str, currency_amounts) -> bool:
    """Whether page text shows a price range or at least four different amounts: a list of products, not one."""
    if PRICE_RANGE.search(text):
        return True
    return len({a[0] for a in currency_amounts(text)}) >= 4


def _robots_status(tools, url: str) -> str:
    """What a ROBOTS answer for the buyer's link means, judged on the URL robots.txt actually refused (the link itself
    or a same-site redirect hop, as the reader records it): 'robots' when that host's robots.txt was read and refuses
    it; 'challenge' when that robots.txt answered with a bot check; 'failed' when it could not be read at all (for
    example a non-public address). Only what the reader cached in this run is looked at, so this sends nothing."""
    refused = getattr(tools.web, 'robots_refused', {}).get(url, url)
    state = getattr(tools.web, '_hosts', {}).get((urlsplit(refused).hostname or '').lower())
    rules = getattr(state, 'robots', None)
    if rules is None:
        return 'failed'
    if getattr(rules, 'disallow_all', False):
        return 'challenge' if getattr(state, 'robots_failure', None) == 'BOT_CHALLENGE' else 'failed'
    return 'failed' if rules.allows(refused) else 'robots'


def _own_path_denied(tools, url: str) -> bool:
    """Whether the reader refuses the buyer's own URL as a cart, checkout, account or store-action page. The check
    sends nothing (no request, no DNS lookup)."""
    try:
        tools.web._check_url(url)
    except FetchError as exc:
        return exc.code == 'DENIED_PATH'
    return False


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
    """Hosts the buyer linked that could become directory shops: every outside host except social media, a link that
    only sends the buyer to another website, and bare IP addresses. The admission contract decides; nothing here adds
    a shop."""
    return list(dict.fromkeys(r['host'] for r in rows if r['host']
                              and r['status'] not in NOT_CANDIDATES and not _ip_literal(r['host'])))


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
            lines.append(t('links_ignored', lang, count=r['count'], max=MAX_LINKS, rows=MAX_ROWS))
        elif status in UNREADABLE or status in NO_SINGLE_PRICE:
            if r['obs'] is None or r['obs'] not in shown:
                lines.append(t(f'link_{status}', lang, host=r['host']))
        elif not unreadable_only and r['obs'] not in shown:
            lines.append(t('link_no_offer', lang, host=r['host']))
    lines = list(dict.fromkeys(lines))   # two links to one site that fail the same way: one line
    return '\n' + '\n'.join(lines) if lines else ''
