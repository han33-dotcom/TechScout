"""Turn a retailer HTML page into what the agent can read: text, links and structured data.

Standard library only. Script and style bodies are dropped from the text, except
``application/ld+json`` blocks, which are parsed separately as schema.org data.

``text`` keeps everything else, including content hidden by markup (closed tabs often hold the spec table).
``visible_text`` drops what the page does not show (#511): elements with the ``hidden`` attribute, an inline
``display:none`` or ``visibility:hidden`` style or a hiding utility class; theme stock badges whose state is not
switched on by an ancestor's class; and template pairs that print both stock states for the stylesheet to pick.
Only ``visible_text`` may be read as the page's stock statement.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser
import json
import re
from urllib.parse import urljoin, urlsplit

BLOCK_TAGS = {'p', 'div', 'li', 'tr', 'br', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'section', 'article',
              'table', 'ul', 'ol', 'dd', 'dt', 'option', 'label', 'header', 'footer', 'td', 'th'}
SKIP_TAGS = {'script', 'style', 'noscript', 'svg', 'template', 'iframe'}
VOID_TAGS = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source',
             'track', 'wbr'}
HIDDEN_STYLE = re.compile(r'(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\b', re.IGNORECASE)
HIDDEN_CLASSES = {'hidden', 'hide', 'is-hidden', 'd-none', 'display-none', 'visually-hidden', 'sr-only',
                  'screen-reader-text', 'invisible', 'u-hidden'}
SHOWN_AT = re.compile(r':(?:block|flex|inline|inline-block|inline-flex|grid|table|contents)$')  # "hidden md:block"
# Class names that carry a stock state ("price__badge-sold-out", "out-of-stock", "instock").
SOLD_CLASS = re.compile(r'sold[-_]?out|out[-_]?of[-_]?stock|outofstock|unavailable|not[-_]available')
IN_CLASS = re.compile(r'(?<![a-z])in[-_]?stock|is[-_]available')
BADGE_WORD = re.compile(r'badge|label|tag|flag|sticker|ribbon|pill|chip')
BADGE_TOKENS = {'badge', 'label', 'tag', 'flag', 'sticker', 'ribbon', 'pill', 'chip'}
# A stock label is a few words of stock wording; a product card or container with a stock class is not.
STOCK_LABEL_TEXT = re.compile(r'^[^\n]{0,12}(?:stock|availab|sold|متوفر|نف[ذد])[^\n]{0,12}$', re.IGNORECASE)


@dataclass
class ParsedPage:
    title: str = ''
    text: str = ''
    visible_text: str = ''   # the text without what the page hides (see the module docstring)
    links: list[tuple[str, str]] = field(default_factory=list)  # (absolute url, anchor text)
    jsonld: list[dict] = field(default_factory=list)
    meta: dict[str, str] = field(default_factory=dict)


class _Parser(HTMLParser):
    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base, self.out = base, ParsedPage()
        self._skip = 0
        self._ld: list[str] | None = None
        self._in_title = False
        self._chunks: list[str] = []
        self._link: tuple[str, list[str]] | None = None
        self._open: list[dict] = []     # open elements, to tell what the page shows
        self._vis: list[str] = []       # chunks of visible text
        self._hidden = 0                # open hidden elements
        self._labels: list[dict] = []   # shown stock-state labels and their chunk ranges
        self._ids = 0

    def _push(self, tag: str, a: dict):
        cls = a.get('class', '').lower()
        tokens = cls.split()
        hidden = ('hidden' in a or HIDDEN_STYLE.search(a.get('style', '')) is not None
                  or (any(t in HIDDEN_CLASSES for t in tokens) and not any(SHOWN_AT.search(t) for t in tokens)))
        state = 'sold' if SOLD_CLASS.search(cls) else 'in' if IN_CLASS.search(cls) else None
        pattern = SOLD_CLASS if state == 'sold' else IN_CLASS
        badge = state and (any(t in BADGE_TOKENS for t in tokens)
                           or any(BADGE_WORD.search(t) and pattern.search(t) for t in tokens))
        if badge and not hidden:
            # A theme badge printed on every page, shown only when an ancestor carries the state class
            # ("price--sold-out" around "badge price__badge-sold-out").
            hidden = not any(pattern.search(e['cls']) for e in self._open)
        self._ids += 1
        self._open.append(dict(tag=tag, cls=cls, hidden=hidden, state=state, start=len(self._vis), id=self._ids,
                               parents=frozenset(e['id'] for e in self._open[-2:])))
        self._hidden += hidden

    def _pop(self, tag: str):
        """Close up to the matching open element (implicitly closed children with it); a stray end tag is ignored."""
        if not any(e['tag'] == tag for e in self._open):
            return
        while self._open:
            entry = self._open.pop()
            self._hidden -= entry['hidden']
            if (entry['state'] and not entry['hidden'] and not self._hidden
                    and STOCK_LABEL_TEXT.search(' '.join(''.join(self._vis[entry['start']:]).split()))):
                self._labels.append(dict(state=entry['state'], parents=entry['parents'],
                                         start=entry['start'], end=len(self._vis)))
            if entry['tag'] == tag:
                return

    def visible(self) -> str:
        """Visible chunks, less short stock labels of both states printed side by side under the same parent or
        grandparent ("In stock" and "Out of stock"): the stylesheet decides which one shows."""
        vis = list(self._vis)
        for label in self._labels:
            if any(o['state'] != label['state'] and o['parents'] & label['parents'] for o in self._labels):
                for i in range(label['start'], label['end']):
                    if vis[i] != '\n':
                        vis[i] = ''
        return ''.join(vis)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS and tag not in SKIP_TAGS:
            self._pop(tag)

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or '') for k, v in attrs}
        if tag == 'script' and a.get('type', '').lower() == 'application/ld+json':
            self._ld = []
            return
        if tag in SKIP_TAGS:
            self._skip += 1
            return
        if tag not in VOID_TAGS and not self._skip:
            self._push(tag, a)
        if tag == 'title':
            self._in_title = True
        if tag == 'meta':
            key = (a.get('property') or a.get('name') or a.get('itemprop') or '').lower()
            if key and a.get('content') and len(self.out.meta) < 80:
                self.out.meta.setdefault(key, a['content'][:400])
        if tag == 'a' and a.get('href'):
            href = urljoin(self.base, a['href'])
            if href.startswith('https://'):
                self._link = (href.split('#')[0], [])
        if tag in BLOCK_TAGS:
            self._chunks.append('\n')
            self._vis.append('\n')

    def handle_endtag(self, tag):
        if tag == 'script' and self._ld is not None:
            raw = ''.join(self._ld)
            self._ld = None
            try:
                data = json.loads(raw)
            except ValueError:
                return
            for item in (data if isinstance(data, list) else [data]):
                if isinstance(item, dict):
                    graph = item.get('@graph')
                    items = graph if isinstance(graph, list) else [item]
                    self.out.jsonld.extend(i for i in items if isinstance(i, dict))
            return
        if tag in SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
            return
        if tag == 'title':
            self._in_title = False
        if tag == 'a' and self._link is not None:
            href, words = self._link
            label = ' '.join(''.join(words).split())[:120]
            if len(self.out.links) < 600:
                self.out.links.append((href, label))
            self._link = None
        if tag in BLOCK_TAGS:
            self._chunks.append('\n')
            self._vis.append('\n')
        if not self._skip:
            self._pop(tag)

    def handle_data(self, data):
        if self._ld is not None:
            self._ld.append(data)
            return
        if self._skip:
            return
        if self._in_title:
            self.out.title += data
        self._chunks.append(data)
        self._vis.append('' if self._hidden else data)
        if self._link is not None:
            self._link[1].append(data)


def parse_html(html: str, base_url: str) -> ParsedPage:
    parser = _Parser(base_url)
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # noqa: BLE001 - malformed markup keeps whatever parsed
        pass
    out = parser.out
    out.text = _lines(''.join(parser._chunks))
    out.visible_text = _lines(parser.visible())
    out.title = ' '.join(out.title.split())[:200]
    return out


def visible_meta(parsed: ParsedPage, limit: int | None = None) -> dict:
    """``visible_text`` for an observation's meta, only when the page hides some of its text (#511): a reader
    of the observation takes its text as shown when the key is absent."""
    if parsed.visible_text == parsed.text:
        return {}
    return dict(visible_text=parsed.visible_text[:limit] if limit else parsed.visible_text)


def _lines(raw: str) -> str:
    lines = [' '.join(line.split()) for line in raw.split('\n')]
    return '\n'.join(line for line in lines if line)


def jsonld_products(items: list[dict]) -> list[dict]:
    """schema.org Product / ProductGroup objects, flattened one level."""
    found = []
    for item in items:
        kind = item.get('@type')
        kinds = kind if isinstance(kind, list) else [kind]
        if any(k in ('Product', 'ProductGroup', 'IndividualProduct') for k in kinds if isinstance(k, str)):
            found.append(item)
            for v in item.get('hasVariant') or []:
                if isinstance(v, dict):
                    found.append(v)
    return found


def offers_of(product: dict) -> list[dict]:
    offers = product.get('offers')
    if isinstance(offers, dict):
        inner = offers.get('offers')
        return [o for o in inner if isinstance(o, dict)] if isinstance(inner, list) else [offers]
    if isinstance(offers, list):
        return [o for o in offers if isinstance(o, dict)]
    return []


def schema_value(value) -> str:
    """'https://schema.org/InStock' -> 'InStock'."""
    if isinstance(value, dict):
        value = value.get('@id') or value.get('name') or ''
    return str(value or '').rstrip('/').rsplit('/', 1)[-1]


def snippets(text: str, terms: list[str], *, width: int = 220, limit: int = 12) -> list[dict]:
    """Passages around each search term, with character offsets into ``text``."""
    hits, seen = [], set()
    lowered = text.lower()
    for term in terms:
        term = term.strip().lower()
        if not term or len(term) > 80:
            continue
        start = 0
        while len(hits) < limit:
            i = lowered.find(term, start)
            if i < 0:
                break
            a, b = max(0, i - width // 2), min(len(text), i + len(term) + width // 2)
            key = a // max(1, width // 2)
            if key not in seen:
                seen.add(key)
                hits.append(dict(offset=a, term=term, text=text[a:b].replace('\n', ' | ')))
            start = i + len(term)
    return hits


def same_site_links(page: ParsedPage, url: str, *, pattern: str | None = None, limit: int = 40) -> list[dict]:
    host = urlsplit(url).hostname
    rx = re.compile(pattern, re.IGNORECASE) if pattern else None
    out, seen = [], set()
    for href, label in page.links:
        if urlsplit(href).hostname != host or href in seen:
            continue
        if rx and not (rx.search(href) or rx.search(label)):
            continue
        seen.add(href)
        out.append(dict(url=href, text=label))
        if len(out) >= limit:
            break
    return out
