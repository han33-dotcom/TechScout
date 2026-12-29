"""One written form for the address of a page outside the shop directory (#368).

``Tools.allow_link`` lets one such page be opened once. These helpers decide when two addresses name the same page, and
whether an address belongs to a directory shop that is not live (switched off, or still on its admission trial), whose
pages are not read. Nothing here sends a request.
"""
from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

import idna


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


def page_key(url: str) -> str:
    """The page a URL names, whatever its query: https, the host as the network sees it and the clean path."""
    parts = urlsplit(url)
    return urlunsplit(('https', ascii_host(parts.hostname) or '', _clean_path(parts.path), '', ''))


def directory_entry(tools, host: str):
    """The directory entry for a host that is not live (disabled or on trial), or None for an outside seller."""
    bare = (ascii_host(host) or '').removeprefix('www.')
    for shop in getattr(tools.search_engine, 'directory', None) or ():
        if getattr(shop, 'enabled', True) and not getattr(shop, 'trial', False):
            continue   # a live shop is in the tools' own list
        if (ascii_host(shop.host) or '').removeprefix('www.') == bare:
            return shop
    return None


