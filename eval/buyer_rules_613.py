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
                   r'دولار|LBP\b|L\.L\.|ل\.ل)|\b(?:USD|LBP) ?\d[\d,]*(?:\.\d+)?|(?<![\w.])\d[\d,]* ?dolar\b', re.I)
LINK = re.compile(r'\[([^\]\n]*)\]\(<?(https?://[^\s)>]+)>?[^)\n]*\)|<?(https?://[^\s<>"\'`|\\^{}\])]+)')
# A price after one of these is the buyer's limit or a difference, not an offer.
LIMIT = re.compile(r"(?:under|up to|within|below|over|above|max(?:imum)?|less than|more than|budget(?: of| is)?|limit(?: of| is)?|"
                   r"ceiling(?: of)?|your|save|saves|increase of|up by|higher by|zeyed|ziyede|زيادة|زايد|cheaper by|extra|shipping|delivery|"
                   r"تحت|لحد|حدود|ميزاني\w*|أقل من|أكتر من|فوق|ta7t|la7ad|la 7ad|7dud|aktar men|a2al men)"
                   r"(?: the| a| your| about| around| el| l| ال)?[\s:~≈]*$", re.I)
FIELD = re.compile(r'^\W*(?:price|cost|link|url|shop|store|seller|retailer|where(?: to buy)?|buy|listing|source|sources|available|'
                   r'availability|stock|specs?|why|note|condition|warranty|السعر|الرابط|المحل|المتجر|الحالة|se3er|el se3er|'
                   r'se3ro|link el|l link|ma7al)\b[^\w:]*(?::|\s[-–]\s|$)', re.I)
# Segments of an address that make it a list, search, shop or reading page; "products" or "p" after one makes it a product.
NOT_PRODUCT = set('search s c category categories product-category collections collection tag tags product-tag brand brands '
                  'vendors blog blogs news review reviews article articles features feature guide guides best best-picks '
                  'about contact help cart stores store-locator deals offers pages page'.split())
PRODUCT_PATH = {'product', 'products', 'p', 'item', 'items', 'dp'}
ITEM = re.compile(r'^\s*(?:#{1,6}\s+|\d{1,2}[.)]\s+|[-*•]\s+(?=\*\*))')
CUT = re.compile(r'(?:[.!?؟;:،]\s|\s[–—]\s|\n|(?<!\w)(?:and|or|while|versus|vs|w|aw|أو|او)\s|\sو(?=\w))', re.I)
SELLER = re.compile(r'^\W*(?:from|at|in|men|min|bel|3end|من|عند|في|also at|or from)\b', re.I)
FOLLOWS = re.compile(r'\W*(?:(?:you (?:can|could) (?:get|buy)|gets you|buys|there is|is|,? ?[A-Z][\w’ -]{0,30}? (?:has|sells|lists|offers))\s+(?:an?\s|the\s)?|the\s)\s*(.+?)'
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
    path = [x for x in unquote(parts.path).casefold().split('/') if x]
    if not path or len(''.join(path)) <= 2 or re.search(r'(?:^|&)(?:q|s|search|query|page)=', parts.query):
        return False
    for n, x in enumerate(path):
        if x in PRODUCT_PATH and n + 1 < len(path):
            return True
    return not any(x in NOT_PRODUCT or x.startswith(('q-', 'best-')) for x in path)


# What makes a name a product's: a model code ("M185", "27UP850"), a name with a number ("Slim 3"), or a known brand or line.
BRANDS = re.compile(
    r"(?<!\w)(?:iPhone|iPad|MacBook|AirPods|iMac|Galaxy|Pixel|Redmi|Xiaomi|Poco|OnePlus|Oppo|Vivo|Realme|Honor|Huawei|"
    r"Nokia|Motorola|Tecno|Infinix|Nothing Phone|Lenovo|ThinkPad|IdeaPad|ThinkBook|Legion|Yoga|Dell|Latitude|Inspiron|XPS|"
    r"Vostro|Alienware|HP|EliteBook|ProBook|Pavilion|Omen|Victus|Envy|Asus|Vivobook|Zenbook|TUF|ROG|Acer|Aspire|Nitro|Swift|"
    r"Predator|MSI|Gigabyte|Surface|LG|UltraGear|Odyssey|ViewSonic|BenQ|AOC|Philips|Sony|Bose|JBL|Sennheiser|Beats|"
    r"Soundcore|Anker|Jabra|Samsung|Logitech|Keychron|آيفون|ايفون|آيباد|ايباد|ماك ?بوك|إيربودز|ايربودز|سامسونج|سامسونغ|"
    r"جالكسي|غالاكسي|شاومي|لينوفو|ديل|هواوي|سوني)(?!\w)", re.I)
CODE = re.compile(r'(?<![\w$])(?:[A-Z]{1,5}-?\d{1,5}(?:[A-Z]{0,4}|[a-z])|\d{2}[A-Z]{1,3}\d{2,4}[A-Z]{0,3})(?![\w%])')
NUMBERED = re.compile(r"(?<!\w)([A-Z][A-Za-z'’]+) \d{1,3}[a-z]{0,2}(?![\w.,]*\d)(?! ?(?:GB|TB|GHz|Hz|inch|in\b|months?|days?|hours?|"
                      r"years?|%|\"|″|”|reviews?|stars?|shops?|stores?|options?|models?|laptops?|phones?))(?!\w)")
NOT_NAMES = set("""under over from about top best step core gen day days option options budget windows android ios usb wi bluetooth hdmi page
page january february march april may june july august september october november december vat the for around only
these those find found check part pick picks within another first last next all any with and but iza men ma fi el bi
wifi ryzen ultra i3 i5 i7 i9 reviews best""".split())
SPEC = re.compile(r'^(?:USB|HDMI|DDR|RAM|SSD|WIFI|WI|IP|DP|RTX|GTX|MX\d|BT|A\d{1,2}X|LPDDR|PD|UHD|QHD|FHD|VAT|LBP|USD|GEN)-?\d', re.I)


def numbered(label: str) -> bool:
    """A model code, or a name with a number."""
    text = MONEY.sub(' ', label)
    return any(not SPEC.match(m.group(0)) for m in CODE.finditer(text)) \
        or any(m.group(1).casefold() not in NOT_NAMES for m in NUMBERED.finditer(text))


def looks_like_product(label: str) -> bool:
    return numbered(label) or bool(BRANDS.search(MONEY.sub(' ', label)))


def last_mention(text: str) -> str:
    """The last clause of a text that names a product, or ''."""
    cuts = [0] + [m.end() for m in CUT.finditer(text)] + [len(text)]
    for a, b in reversed(list(zip(cuts, cuts[1:]))):
        if looks_like_product(text[a:b]):
            return _clean(text[a:b])
    return ''


def name_tokens(label: str) -> tuple[frozenset, frozenset]:
    """(tokens with a digit, other words) of a product name."""
    label = re.sub(r'(\d)[ -]?(?:gb|tb|inch(?:es)?|in|"|”|″|hz|mm)\b', r'\1', label.casefold())
    tokens = [t for t in re.findall(r'\w+', label) if t not in FILLER]
    return (frozenset(t for t in tokens if any(c.isdigit() for c in t)),
            frozenset(t for t in tokens if not any(c.isdigit() for c in t) and len(t) > 1))


def same_product(a, b) -> bool:
    if (a[1] ^ b[1]) & {'pro', 'max', 'ultra', 'fe', 'xl', 'mini', 'lite'}:
        return False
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
    """The cell of a row that names the product: one linked to a product, then the first that looks like one."""
    for c in cells:
        for m in LINK.finditer(c):
            if m.group(2) and product_link(m.group(2)) and m.group(1) and looks_like_product(m.group(1)) \
                    and not _seller(m.group(1), m.group(2)):
                return _clean(m.group(1))
    return next((x for c in cells if looks_like_product(x := _clean(without_links(c)))), '')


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


def _marks(line: str) -> tuple[str, list[tuple]]:
    """(the line with links as their words, its prices and product links in order)."""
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
    return text, sorted(marks)


def _line(line: str, current: str) -> tuple[list[str], str]:
    """(names of the products a line shows with a price or product link, the product later lines speak of).
    A name must look like a product's: shops, sources and advice are left out."""
    text, marks = _marks(line)
    clean = _clean(text)
    if not marks:
        title = ITEM.match(line) or re.fullmatch(r'\s*\*\*[^*]+\*\*:?\s*', line)
        if title and not FIELD.match(clean + ' '):
            bold = [x for m in BOLD.finditer(line) for x in m.groups() if x]
            name = _clean(bold[0]) if bold else clean
            return [], name if looks_like_product(name) and len(name.split()) <= 14 else ''
        if re.match(r'\W*(?:sources?|references?|المصادر|مصادر)\b', clean, re.I):
            return [], ''
        return [], current
    out, before, named, ahead = [], 0, '', False
    for n, (start, end, kind, url, words) in enumerate(marks):
        if start < before:
            continue
        piece, label = text[before:start], ''
        if kind == 'link':
            if numbered(words) and not _seller(words, url):
                label = _clean(words)
            elif _slug(url):
                label = _slug(url)
            elif named:
                label = named                     # "View the ThinkPad", "specifications": already named
            elif looks_like_product(words) and not _seller(words, url):
                label = _clean(words)
            elif looks_like_product(piece) and not named:
                label = _own_label(piece)
                label = label if looks_like_product(label) else last_mention(piece)
            elif set(urlsplit(url).path.casefold().split('/')) & PRODUCT_PATH:
                label = named or current           # a product page without a name of its own
        else:
            following = text[end:marks[n + 1][0] if n + 1 < len(marks) else len(text)]
            after = FOLLOWS.match(following)       # "for $260 you can get the ..."
            if looks_like_product(piece) and not ahead:
                label = _own_label(piece)
                label = label if looks_like_product(label) else last_mention(piece)
            elif after and looks_like_product(after.group(1)) and (ahead or not named):
                label, ahead = _clean(after.group(1)), True
            else:
                label = named or current
        if label:
            out.append(label)
            named = label
        before = end
    if ITEM.match(line) and not FIELD.match(clean + ' '):
        current = named
    return out, current


def options(reply: str) -> list[str]:
    """Names of the distinct products shown with a price or a product link, in order."""
    found: list[tuple] = []
    names: list[str] = []
    current, header = '', []

    def add(label: str) -> None:
        key = name_tokens(MONEY.sub(' ', label))
        if (key[0] or key[1]) and not any(same_product(key, k) for k in found):
            found.append(key)
            names.append(label)

    for line in reply.splitlines():
        if not line.strip():
            continue
        if not line.strip().startswith('|'):
            header = []
            shown, current = _line(line, current)
            for x in shown:
                add(x)
            continue
        cells = line.strip().strip('|').split('|')
        priced = [c for c in cells if _marks(c)[1]]
        if not header:
            header = cells
        elif any(looks_like_product(without_links(h)) for h in header[1:]):   # side by side: the header names them
            for name, cell in zip(header[1:], cells[1:]):
                if _marks(cell)[1] and _clean(without_links(name)):
                    add(_clean(without_links(name)))
        elif priced:
            inside = [x for c in priced for x in _line(c, '')[0]]
            for x in inside or [_cell(cells)]:
                if x:
                    add(x)
    return names


def read(reply: str, facts: dict) -> dict:
    """Everything the choice of the buyer's next line rests on."""
    shown = options(reply)
    return dict(options=len(shown), names=shown, asked=asked(reply, facts), questions=questions(reply))
