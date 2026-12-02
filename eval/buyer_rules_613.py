"""What a reply showed and asked, by fixed rules (#610, Amendment 1). The same code for every arm. No model, no network.

- Options: distinct products shown with a price or a product link, in order. Whether one suits is not judged.
- Questions: sentences ending in "?" or "؟". Fixed word lists match them to a card's facts; no match is "none".

Written without reading the sealed items. The lists are fixed before the first run; a wrong choice is recorded as a
departure, never corrected in a run.
"""
from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

# Latin entries are whole words (a final s is allowed); Arabic entries are stems. Arabizi spellings sit with English.
TOPICS = {
    'budget': 'budget price spend spending cost afford pay amount maximum limit ceiling dollar usd '
              'mizeniye mizaniye mizeniyye mizanye mizaniyye budgetak 2adde-badak-tedfa3 tedfa3 se3er se3r '
              'ميزاني سعر تدفع تصرف مبلغ بحدود',
    'use': 'use usage purpose task activity activities work study school university gaming game games need-it-for '
           'using used-for primarily mainly tesat3mlo testa3mlo tesat3amlo teste3mlo este3mel esti3mel sheghel shoghol '
           'dirase jem3a la-shu lashu la-shou استعمال استخدام تستعمل تستخدم شغل دراس جامع لشو لأي',
    'size': 'size inch inches screen display large small bigger compact diagonal 2yes 2ad-shu 2iyes 7ajem 7ajm '
            'قياس حجم انش إنش بوص شاش',
    'storage': 'storage capacity gb tb ssd memory-size disk space mase7a ta5zin takhzin gigabyte مساح تخزين سع جيغا',
    'ram': 'ram memory رام ذاكر',
    'brand': 'brand make manufacturer marka براند marque shirke company ماركة ماركات شرك',
    'condition': 'condition new used refurbished open-box second-hand jdid jdide mosta3mal mesta3mal msta3mal '
                 'حال جديد مستعمل مجدد',
    'color': 'color colour colors lawn lon لون ألوان',
    'system': 'system os windows macos android ios ipados iphone nizam نظام ويندوز اندرويد',
    'noise': 'noise anc cancelling canceling cancellation dajje ضجيج ضج عزل',
    'battery': 'battery charge charging battariye battariyye بطاري شحن',
    'fit': 'over-ear in-ear on-ear earbuds headphones style type wear wireless wired bluetooth naw3 nou3 نوع سلك لاسلك',
    'ports': 'port ports usb usb-c hdmi displayport connection connect connector wasle منفذ وصل',
    'resolution': 'resolution 4k qhd full-hd 1080p 1440p hz refresh refresh-rate دق تردد هرتز',
    'weight': 'weight light lightweight portable portability carry travel khafif 5afif wazen وزن خفيف',
    'camera': 'camera photo photos photography kamera كامير تصوير صور',
    'seller': 'seller shop store retailer warranty ma7al ma7all kafele كفال ضمان محل متجر',
    'place': 'city area region location where-in deliver delivery pickup mante2a وين منطق توصيل',
    'time': 'when soon urgent date deadline emta امتى إيمتى متى',
    'person': 'who-is for-whom yourself gift age child kid la-min lamin لمين هدي عمر',
    'pen': 'pen stylus drawing draw keyboard 2alam قلم رسم كيبورد',
    'sim': 'sim esim cellular 5g lte شريح',
    'performance': 'performance processor cpu gpu graphics chip معالج كرت أداء',
}
FILLER = set('a an the and or for of with your my its it is are this that i you new price at from in on to as by also '
             'best top pick option recommended recommendation buy get here about around only one main overall budget '
             'value cheapest cheaper alternative second first third model product laptop phone tablet monitor'.split())
MONEY = re.compile(r'(?:US)?\$ ?\d[\d,]*(?:\.\d+)?|(?<![\w.])\d[\d,]*(?:\.\d+)? ?(?:\$|USD\b|US dollars?\b|dollars?\b|'
                   r'دولار|LBP\b|L\.L\.|ل\.ل)|\bUSD ?\d[\d,]*(?:\.\d+)?|(?<![\w.])\d[\d,]* ?dolar\b', re.I)
LINK = re.compile(r'\[([^\]\n]*)\]\(<?(https?://[^\s)>]+)>?[^)\n]*\)|<?(https?://[^\s<>"\'`|\\^{}\])]+)')
# A price after one of these is the buyer's limit or a difference, not an offer.
LIMIT = re.compile(r"(?:under|up to|within|below|over|above|max(?:imum)?|less than|more than|budget(?: of| is)?|limit(?: of| is)?|"
                   r"ceiling(?: of)?|your|save|saves|cheaper by|extra|shipping|delivery|"
                   r"تحت|لحد|حدود|ميزاني\w*|أقل من|أكتر من|فوق|ta7t|la7ad|la 7ad|7dud|aktar men|a2al men)"
                   r"(?: the| a| your| about| around)?[\s:~≈]*$", re.I)
FIELD = re.compile(r'^\W*(?:price|cost|link|url|shop|store|seller|retailer|where(?: to buy)?|buy|listing|source|sources|available|'
                   r'availability|stock|specs?|why|note|condition|warranty|السعر|الرابط|المحل|المتجر|الحالة|se3er|el se3er|'
                   r'se3ro|link el|l link|ma7al)\b[^\w:]*(?::|\s[-–]\s|$)', re.I)
NOT_PRODUCT = re.compile(r'/(?:search|s|category|categories|product-category|collections?|tags?|brands?|blogs?|news|reviews?|'
                         r'articles?|about|contact|help|cart)(?:/[^/]*)?/?$', re.I)
ITEM = re.compile(r'^\s*(?:#{1,6}\s+|\d{1,2}[.)]\s+|[-*•]\s+(?=\*\*))')
CUT = re.compile(r'(?:[.!?؟;:،]\s|\s[–—]\s|\n|(?<!\w)(?:and|or|while|versus|vs|w|aw|أو|او)\s|\sو(?=\w))', re.I)
SELLER = re.compile(r'^\W*(?:from|at|in|men|min|bel|3end|من|عند|في|also at|or from)\b', re.I)
FOLLOWS = re.compile(r'\W*(?:(?:you (?:can|could) (?:get|buy)|gets you|buys|there is|is)\s+(?:an?\s|the\s)?|the\s)\s*(.+?)'
                     r'(?=\s(?:from|at|or|and|sold)\s|[,;.]\s|[,;.]?$)', re.I)
BOLD = re.compile(r'\*\*(.+?)\*\*|__(.+?)__')


# ---- questions ----------------------------------------------------------------------------------------------------

def _pattern(word: str) -> re.Pattern:
    if re.search('[؀-ۿ]', word):
        return re.compile(r'(?<!\w)(?:[وفبلك]|ال|بال|وال|لل|ع)*' + re.escape(word), re.I)
    return re.compile(r'(?<!\w)' + re.escape(word).replace(r'\-', '[- ]') + r's?(?!\w)', re.I)


WORDS = {t: [_pattern(w) for w in words.split()] for t, words in TOPICS.items()}


def topics(text: str) -> list[str]:
    """Topics a text names, by where each is first named."""
    first = {}
    for t, patterns in WORDS.items():
        at = [m.start() for p in patterns if (m := p.search(text))]
        if at:
            first[t] = min(at)
    return sorted(first, key=first.get)


def fact_topics(facts: dict) -> dict[str, list[str]]:
    """Topics of each fact: from its name, or from its words when the name says nothing."""
    out = {}
    for key, value in facts.items():
        name = re.sub(r'[_\W]+', ' ', key)
        out[key] = [t for t in TOPICS if t in name.lower().split()] or topics(name) or topics(value)
    return out


def without_links(text: str) -> str:
    return LINK.sub(lambda m: f'{m.group(1) or ""} ', text)


def questions(reply: str) -> list[str]:
    plain = re.sub(r'[*_`#>]+', ' ', without_links(reply))
    parts = re.findall(r'[^.!?؟\n]*(?:\.(?=\S)[^.!?؟\n]*)*[.!?؟\n]?', plain)
    return [p.strip() for p in parts if p.strip().endswith(('?', '؟')) and re.search(r'\w', p)]


def asked(reply: str, facts: dict) -> list[str]:
    """Fact names the reply asks for, in order and once each; "none" for a question that matches no fact."""
    known, out = fact_topics(facts), []
    for q in questions(reply):
        named = topics(q)
        hits = []
        for key, ts in known.items():
            places = [named.index(t) for t in ts if t in named]
            direct = _pattern(re.sub(r'[_\W]+', '-', key)).search(q)
            if places or direct:
                hits.append((min(places, default=99), key))
        out += [k for _, k in sorted(hits, key=lambda h: h[0])] or ['none']
    return list(dict.fromkeys(out))


def stated(facts: dict, line: str, keys) -> list[str]:
    """Facts the scripted line already states: every number of the fact and at least half of its other words."""
    def words(text):
        return {w for w in re.findall(r'\w+', text.casefold()) if len(w) > 2 or w.isdigit()}
    said, out = words(line), []
    for k in keys:
        if k not in facts:
            continue
        mine = words(facts[k])
        numbers = {w for w in mine if any(c.isdigit() for c in w)}
        rest = mine - numbers
        if mine and numbers <= said and 2 * len(rest & said) >= len(rest):
            out.append(k)
    return out


# ---- options ------------------------------------------------------------------------------------------------------

def product_link(url: str) -> bool:
    parts = urlsplit(url)
    return len(parts.path.strip('/')) > 2 and not NOT_PRODUCT.search(parts.path)


def name_tokens(label: str) -> tuple[frozenset, frozenset]:
    """(tokens with a digit, other words) of a product name."""
    label = re.sub(r'(\d)[ -]?(?:gb|tb|inch(?:es)?|in|"|”|″|hz|mm)\b', r'\1', label.casefold())
    tokens = [t for t in re.findall(r'\w+', label) if t not in FILLER]
    return (frozenset(t for t in tokens if any(c.isdigit() for c in t)),
            frozenset(t for t in tokens if not any(c.isdigit() for c in t) and len(t) > 1))


def same_product(a, b) -> bool:
    if a[0] and b[0]:
        shared = a[1] & b[1]
        if not (a[0] <= b[0] or b[0] <= a[0]):
            return False
        if any(re.search(r'[^\W\d]', t) and len(t) > 2 for t in a[0] & b[0]):
            return True            # a shared model code such as "m330"
        return 2 * len(shared) >= min(len(a[1]), len(b[1])) + (len(a[1]) > 1 < len(b[1]))
    small, large = sorted((a[1], b[1]), key=len)
    return bool(small) and 2 * len(small & large) >= len(small) + (len(small) > 1)


def _seller(words: str, url: str) -> bool:
    """A link whose words are the shop's own name."""
    short = re.sub(r'\W', '', words.casefold())
    return bool(short) and short in re.sub(r'\W', '', urlsplit(url).netloc)


def _slug(url: str) -> str:
    """The product named by a link's address when it holds a model code such as "m240"; plain numbers are left out."""
    words = re.split(r'[-_/+. ]+', unquote(urlsplit(url).path.rstrip('/').rsplit('/', 1)[-1]).casefold())
    kept = [w for w in words if w and not w.isdigit()]
    coded = [w for w in kept if re.fullmatch(r'[a-z]{1,3}\d{1,4}[a-z]{0,2}', w)]
    return ' '.join(kept[:6]) if coded and set(coded) & set(kept[:6]) else ''


def _cell(cells: list[str]) -> str:
    """The cell of a row that names the product: one linked to a product, then one with a model number, then the first."""
    for c in cells:
        for m in LINK.finditer(c):
            if m.group(2) and product_link(m.group(2)) and m.group(1) and not _seller(m.group(1), m.group(2)):
                return _clean(m.group(1))
    plain = [_clean(without_links(c)) for c in cells]
    coded = [c for c in plain if not MONEY.search(c) and any(re.search(r'[^\W\d]', t) for t in name_tokens(c)[0])]
    return (coded or [c for c in plain if c])[0] if any(plain) else ''


def _clean(label: str) -> str:
    label = re.sub(r'^\s*(?:#{1,6}\s+|\d{1,2}[.)]\s+|[-*•]\s+)', '', label)
    return re.sub(r'[*_`#|]+', ' ', label).strip(' \t:–—-,(')


def _own_label(text: str) -> str:
    """The name written before a price or link: the bold part, or the last clause."""
    bold = [x for m in BOLD.finditer(text) for x in m.groups() if x and not MONEY.search(x)
            and not (x.rstrip().endswith(':') and not name_tokens(x)[0])]
    if bold:
        return _clean(([x for x in bold if name_tokens(x)[0]] or bold)[-1])
    text = _clean(text)
    cuts = [m.end() for m in CUT.finditer(text)]
    for c in reversed(cuts):
        if re.search(r'[^\W\d]{2}', text[c:]) and not SELLER.match(text[c:]):
            return _clean(text[c:])
    return text


def options(reply: str) -> list[str]:
    """Names of the distinct products shown with a price or a product link, in order."""
    found: list[tuple] = []
    names: list[str] = []
    current, header = '', []

    def add(label: str) -> None:
        key = name_tokens(MONEY.sub(' ', label))
        if not key[1] and not key[0]:
            return
        if found and not key[0] and re.search(r'\b(?:it|same|them|one)\b', label, re.I):
            return                             # "a listing showed it at $7": a product already named
        if not any(same_product(key, k) for k in found):
            found.append(key)
            names.append(label)

    for line in reply.splitlines():
        if not line.strip():
            continue
        if line.strip().startswith('|'):                       # a table: the first cell names the product
            cells = [c for c in line.strip().strip('|').split('|')]
            links = [u for m in LINK.finditer(line) if (u := m.group(2) or m.group(3)) and product_link(u)]
            rule = re.fullmatch(r'[\s|:-]+', line)
            if not header and not rule:
                header = cells
            elif FIELD.match(_clean(cells[0]) + ' ') or re.match(r'\W*(?:price|cost|السعر|سعر|se3e?r)', _clean(cells[0]), re.I):           # products side by side: the header names them
                for name, cell in zip(header[1:], cells[1:]):
                    if MONEY.search(cell) or any(product_link(m.group(2) or m.group(3)) for m in LINK.finditer(cell)):
                        add(_clean(without_links(name)))
            elif MONEY.search(line) or links:
                add(_cell(cells))
            continue
        header = []
        # Links become their words, so that a name inside a link is read as a name.
        marks, text, last = [], '', 0
        for m in LINK.finditer(line):
            text += line[last:m.start()]
            url = m.group(2) or m.group(3)
            start = len(text)
            text += m.group(1) or ''
            if product_link(url):
                marks.append((start, len(text), 'link', url, m.group(1) or ''))
            last = m.end()
        text += line[last:]
        for m in MONEY.finditer(text):
            if not LIMIT.search(text[:m.start()]):
                marks.append((m.start(), m.end(), 'price', '', ''))
        marks.sort()
        field, head = bool(FIELD.match(_clean(text) + ' ')), bool(ITEM.match(line)) and not FIELD.match(_clean(text) + ' ')
        if head and not marks:
            if not (re.search(r':\*\*|\*\*:', line) and not name_tokens(text)[0]):
                current = _clean(text)
            continue
        if not marks:
            if re.fullmatch(r'\s*\*\*[^*]+\*\*:?\s*', line) and not field:
                current = '' if ':' in line and not name_tokens(text)[0] else _clean(text)
            continue
        before, named, ahead = 0, '', False
        for n, (start, end, kind, url, words) in enumerate(marks):
            if start < before:
                continue
            piece = text[before:start]
            label = ''
            if kind == 'link' and name_tokens(words)[0] and not _seller(words, url):
                label = _clean(words)
            elif kind == 'link' and _slug(url):
                label = _slug(url)
            elif not field and re.search(r'[^\W\d]{2}', piece) and not (named and SELLER.match(_own_label(piece))):
                label = _own_label(piece)
                if kind == 'link' and piece.rstrip(' *_').endswith(':') and not name_tokens(label)[0]:
                    label = ''                             # "Backup seller: [shop](...)"
                if named and not name_tokens(label)[0]:        # "and $20 more": still the same product
                    label = ''
                elif not named and current and not name_tokens(label)[0]:
                    label = current
            if kind == 'price' and not field and (ahead or not name_tokens(label)[0] and not named and not current):
                following = text[end:marks[n + 1][0] if n + 1 < len(marks) else len(text)]
                name = FOLLOWS.match(following)            # "for $260 you can get the ..."
                if name and name_tokens(name.group(1))[0]:
                    label, ahead = _clean(name.group(1)), True
            if not label:
                label = named or current
            if not label and kind == 'link':
                label = re.sub(r'[-_/]+', ' ', unquote(urlsplit(url).path.rstrip('/').rsplit('/', 1)[-1]))
            if label:
                add(label)
                named = label
            before = end
        if head and named:
            current = named
    return names


def read(reply: str, facts: dict) -> dict:
    """Everything the choice of the buyer's next line rests on."""
    shown = options(reply)
    return dict(options=len(shown), names=shown, asked=asked(reply, facts), questions=questions(reply))
