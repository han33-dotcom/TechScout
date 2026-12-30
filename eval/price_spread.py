"""Price spread across Lebanese shops for the same product, from a pinned catalogue snapshot (#380).

Reads the per-shop files that ``catalogue.store fetch`` writes (``<shop_id>.json`` plus ``_snapshot.json``),
read-only, and reports per category (phone, laptop, tablet, monitor, audio), for products that two or more
shops list:

* how far apart the shops' prices are: the max/min ratio and the USD gap between the dearest and the
  cheapest shop;
* how often the cheapest shop is not one of the 3 largest shops (largest = most priced, in-stock listings
  in our five categories in the same snapshot).

    python eval/price_spread.py --catalog var/scout-catalog --run-id 20261130T105604Z-20de33 [--json OUT]
    python eval/price_spread.py --catalog var/scout-catalog --run-id 20261130T105604Z-20de33 --show "iPhone 16 128GB"

Money is Decimal throughout. No network, no model, no write outside ``--json``.

How listings are matched (see docs/user-and-workflow.md for the discussion)
------------------------------------------------------------------------------------
Matching is deliberately strict: a missed pair only shrinks the sample, a wrong pair invents a spread.

1. Kept listings: shop enabled in the shop directory, USD price, ``available`` is true, inside our
   five categories (the scout's own ``in_our_categories`` rule plus part and accessory words), new or
   condition not stated (any used, refurbished, open-box or activated wording in the title, the condition
   field or the variant names drops the listing), price at or above the scout's per-category floor.
2. Each kept listing gets an identity key, or none (then it is not matched):
   * a family key for the lines buyers name most: iPhone, Samsung Galaxy S/A/Z/Note, Google Pixel,
     iPad, Galaxy Tab, MacBook Air/Pro, AirPods, Galaxy Buds. The key holds the generation, tier words
     (Pro, Max, Plus, Ultra, FE, ...), every GB/TB figure in the title (storage and RAM), the size for
     iPads and MacBooks, the chip for MacBooks, cellular vs Wi-Fi for tablets, and region or SIM words
     (UK, US, KSA, e-SIM, dual SIM, ...). Phones, tablets and MacBooks without a storage figure in the
     title get no key, because the listed price is then the cheapest of several storage variants.
   * otherwise a manufacturer part number in the title (``83K100E9AX``, ``F1605VA-WS74``,
     ``WH-1000XM5``, ``LS32FG502EMXUE``): a token of 6-16 letters and digits with at least two of each that
     is not a processor, GPU, memory, resolution, Lenovo chassis code (``15IRX9``) or other spec token, with
     at least three digits. A listing's key is its longest part number; listings with the same key in the
     same category are one product, split again when their GB/TB figures disagree.
   Titles that name a device only as what an item fits ("case for iPhone 16"), accessory and look-alike
   brands, "copy" or "replica" wording, and AirPods without a generation get no key.
   A listing whose variant names give a storage figure the title does not have is dropped: its price may
   belong to another variant.
3. Per product, each shop counts once at its lowest kept price.
4. Prices that are probably a different item, a deposit or a bundle are set aside with the scout's own
   outlier rule (``app/scout/verify.py`` at the v1.0-course tag): with three or more shops, under half or over twice the median of the
   others; with two shops, a cheaper price under 30% of the other drops the pair.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.shops.admission import in_our_categories  # noqa: E402
from app.catalogue.refresh import PART_WORDS  # noqa: E402

CATEGORIES = ('phone', 'laptop', 'tablet', 'monitor', 'audio')
USED = re.compile(r'\b(used|pre-?owned|refurb\w*|renewed|open[- ]?box|second[- ]?hand|like[- ]new|grade [abc]|'
                  r'cpo|ex[- ]?demo|demo unit|activated|مستعمل)\b', re.IGNORECASE)
GB = re.compile(r'(\d{1,4})\s?(gb|tb)\b', re.IGNORECASE)
# The left number must not end a model name: "S24+ 256GB" is a Galaxy S24+, not 24 GB of RAM.
PAIR_GB = re.compile(r'(?<![a-z0-9])(\d{1,3})\s?(?:gb)?\s?[/+]\s?(\d{2,4})\s?(gb|tb)\b', re.IGNORECASE)
OUTLIER_SHARE = Decimal('0.5')    # a matching offer under half the typical price of the other matches
PAIR_SHARE = Decimal('0.3')       # with one other match only, under 30% of it
# Lowest believable new price per category (USD), used only when the request names its category.
CATEGORY_FLOOR = {'laptop': Decimal('100'), 'phone': Decimal('25'), 'tablet': Decimal('25'),
                  'monitor': Decimal('25'), 'audio': Decimal('5')}
TOP_N = 3
CENT = Decimal('0.01')


def storage_values(text: str) -> set[int]:
    """Every GB/TB figure, including both halves of "8/256gb" or "12GB+256GB" (RAM / storage)."""
    out = set()
    for n, unit in GB.findall(text or ''):
        out.add(int(n) * (1024 if unit.lower() == 'tb' else 1))
    for a, b, unit in PAIR_GB.findall(text or ''):
        out.add(int(a))
        out.add(int(b) * (1024 if unit.lower() == 'tb' else 1))
    return out


# ---- category ------------------------------------------------------------------------------------------
WORD = re.compile(r'[a-z]+|[0-9]+')
AUDIO = set('''headphone headphones headset headsets earbuds earbud earphone earphones airpods buds freebuds
               soundcore'''.split())
TABLET = set('tablet tablets ipad tab matepad'.split())
MONITOR = set('monitor monitors odyssey ultragear'.split())
LAPTOP = set('''laptop laptops notebook notebooks macbook thinkpad thinkbook ideapad yoga legion vivobook zenbook
                expertbook pavilion envy omen victus elitebook probook latitude inspiron vostro xps alienware
                aspire nitro predator swift chromebook zbook'''.split())
PHONE = set('''phone phones smartphone smartphones mobile iphone galaxy pixel redmi poco xiaomi honor huawei oppo
               realme vivo infinix tecno nokia motorola moto oneplus zte itel blackview'''.split())
# Things that name a device but are not one: parts, cooling pads, mounts, microphones, gift cards, toys.
NOT_DEVICE = set(PART_WORDS) | set('''pad pads arm arms microphone mic webcam cooler sleeve skin decal sticker
    gift card voucher toy kids bracket wall desk riser lamp light controller grip lanyard ring earpads ear tips
    tips replacement charging dock cordless landline dect gimbal stabilizer tripod selfie drawing graphic graphics
    wacom veikk writing copy replica clone compatible aio desktop'''.split())
PAD_BRANDS = set('redmi xiaomi matepad lenovo honor oneplus oppo realme huawei'.split())
# Wording that the listing is not a new unit, beyond USED ("activated", "used", "open box", ...).
NOT_NEW = re.compile(r'\b(active|ob|b-?stock|grade\s?[abc]|as[- ]is|display unit|showroom|ex[- ]?display|'
                     r'without box|no box|box damaged|damaged box|swap)\b', re.IGNORECASE)


def category(title: str, product_type: str = '') -> str | None:
    """The one category a listing's title names, or None when it names none or a part, accessory or copy.

    Only the title counts: shops file accessories under device categories, so the product type would
    turn a phone case into a phone."""
    words = set(WORD.findall((title or '').lower()))
    tablet_pad = 'pad' in words and words & PAD_BRANDS        # "Redmi Pad 2", not "cooling pad"
    if words & (NOT_DEVICE - {'pad'}) or ('pad' in words and not tablet_pad):
        return None
    for name, vocab in (('audio', AUDIO), ('tablet', TABLET), ('monitor', MONITOR), ('laptop', LAPTOP),
                        ('phone', PHONE)):
        if name == 'tablet' and tablet_pad:
            return name
        if words & vocab:
            if name == 'tablet' and words & TABLET == {'tab'} and not words & {'galaxy', 'lenovo'}:
                continue                                     # "tab" alone is too vague
            return name
    return 'tablet' if tablet_pad else None


# ---- identity keys -------------------------------------------------------------------------------------
REGION = re.compile(r'\b(uk|us|usa|ksa|uae|hk|japan|jp|china|chinese|global|international|middle east|eu|'
                    r'e-?sim|dual[- ]?sim|2[- ]?sim|1[- ]?sim|physical sim|single sim)\b', re.IGNORECASE)
TIERS = ('pro max', 'pro+', 'pro plus', 'pro', 'max', 'plus', 'ultra', 'mini', 'fe', 'air', 'edge', 'lite', 'e',
         'slim', 'fold', 'flip')


def _clean(title: str) -> str:
    """Lower-case title without the shop's own suffix (``... | IT Promax``, ``— Martix Stores Lebanon``)."""
    t = re.split(r'\s[|—]\s', title or '')[0]
    t = re.sub(r'(?<=\w)\+', ' plus ', t.replace('″', '"').replace('”', '"').replace('’', "'"))
    return re.sub(r'\s+', ' ', t.lower()).strip()


def _region(t: str) -> str:
    same = {'2sim': 'dualsim', 'usa': 'us', '1sim': 'singlesim', 'physicalsim': 'singlesim'}
    found = sorted({same.get(w, w) for w in (re.sub(r'[\s-]', '', m.lower()) for m in REGION.findall(t))})
    return ','.join(found)


def _gb(text: str) -> tuple[int, ...]:
    return tuple(sorted(storage_values(text)))


def _tier(rest: str) -> str:
    words = rest.split()
    out = []
    i = 0
    while i < len(words):
        two = ' '.join(words[i:i + 2])
        if two in ('pro max', 'pro plus'):
            out.append(two)
            i += 2
            continue
        if words[i] in TIERS:
            out.append(words[i])
        i += 1
    return ' '.join(out)


IPHONE = re.compile(r'\biphone\s?(\d{1,2}|se|xr|xs|x|air)(?:\s?(e)\b)?\b((?:\s(?:pro|max|plus|mini))*)')
GALAXY = re.compile(r'\bgalaxy\s(?:z\s?)?(s|a|m|note|fold|flip)\s?(\d{1,2})\b((?:\s(?:plus|ultra|fe|edge|lite|5g))*)')
PIXEL = re.compile(r'\bpixel\s?(\d{1,2})(a?)\b((?:\s(?:pro|xl|fold))*)')
IPAD = re.compile(r'\bipad(?:\s(pro|air|mini))?\b')
GALAXY_TAB = re.compile(r'\bgalaxy\stab\s?(s|a)\s?(\d{1,2})\b((?:\s(?:plus|ultra|fe|lite))*)')
MACBOOK = re.compile(r'\bmacbook\s(air|pro)\b')
CHIP = re.compile(r'\bm([1-5])(?:\s?(pro|max))?\b')
INCH = re.compile(r'\b(1[0-7](?:\.\d)?|[7-9]\.\d)\s?(?:"|\'\'|-?\s?inch|in\b)')
INCH_BARE = re.compile(r'\b(11|12\.9|13|13\.3|13\.6|13\.9|14|15|15\.3|16)\b')
AIRPODS = re.compile(r'\bairpods\s?(pro|max)?\s?(\d)?(?:(?:st|nd|rd|th)\s?gen\w*)?\b')
AIRPODS_GEN = re.compile(r'\b(\d)(?:st|nd|rd|th)\s?gen')
BUDS = re.compile(r'\bgalaxy\sbuds\s?(\d)?\s?(pro|fe|live|core|plus)?\b')
CELLULAR = re.compile(r'\b(cellular|lte|5g|4g|wi-?fi\s?\+\s?cellular)\b')
# "Case for iPhone 16", "Earbuds for AirPods": the device is named as what the item fits, not what it is.
FOR_DEVICE = re.compile(r'\b(for|fits?|compatible with)\s(?:the\s)?(?:apple\s|samsung\s|google\s)?'
                        r'(iphone|airpods|ipad|macbook|galaxy|pixel)\b')
# Accessory and look-alike brands that sell items named after Apple and Samsung devices.
LOOKALIKE = re.compile(r'\b(porodo|hoco|promate|spigen|green lion|santa barbara|torras|switcheasy|baseus|joyroom)\b')
IPAD_GEN =re.compile(r'\b(\d{1,2})(?:st|nd|rd|th)\s?gen|\b(20[12]\d)\b|\b(a1[4-9]|m[1-5])\b')


def family_key(cat: str, t: str) -> tuple | None:
    """A key for the families buyers name most; None when the title is not one of them or lacks a field
    the key needs (storage for phones and tablets, chip, size and memory for MacBooks)."""
    gb = _gb(t)
    if FOR_DEVICE.search(t) or LOOKALIKE.search(t):
        return None
    if cat == 'phone':
        m = IPHONE.search(t)
        if m:
            gen = m.group(1) + (m.group(2) or '')
            return (('iphone', gen, _tier(m.group(3))), gb, _region(t)) if gb else None
        m = GALAXY.search(t)
        if m:
            return (('galaxy', m.group(1), m.group(2), _tier(m.group(3))), gb, _region(t)) if gb else None
        m = PIXEL.search(t)
        if m:
            return (('pixel', m.group(1) + m.group(2), _tier(m.group(3))), gb, _region(t)) if gb else None
        return None
    if cat == 'tablet':
        cell = 'cellular' if CELLULAR.search(t) else 'wifi' if re.search(r'\bwi-?fi\b', t) else ''
        m = GALAXY_TAB.search(t)
        if m:
            return (('galaxy tab', m.group(1), m.group(2), _tier(m.group(3))), gb, cell) if gb else None
        m = IPAD.search(t)
        if m:
            g = IPAD_GEN.search(t)
            size = INCH.search(t) or INCH_BARE.search(t)
            if not (gb and g and size):
                return None
            gen = next(x for x in g.groups() if x)
            return (('ipad', m.group(1) or '', gen, size.group(1)), gb, cell)
        return None
    if cat == 'laptop':
        m = MACBOOK.search(t)
        chip = CHIP.search(t)
        size = INCH.search(t) or INCH_BARE.search(t[m.end():] if m else '')
        if m and chip and size and len(gb) >= 2:
            inch = size.group(1).split('.')[0]
            return (('macbook', m.group(1), 'm' + chip.group(1) + (chip.group(2) or ''), inch), gb, '')
        return None
    if cat == 'audio':
        m = AIRPODS.search(t)
        if m:
            gen = m.group(2) or (AIRPODS_GEN.search(t).group(1) if AIRPODS_GEN.search(t) else '')
            if not (gen or m.group(1) == 'max'):
                return None          # "AirPods" or "AirPods Pro" alone does not say which generation
            anc = 'anc' if re.search(r'\b(anc|noise cancel\w*)\b', t) else ''
            return (('airpods', m.group(1) or '', gen, anc), (), '')
        m = BUDS.search(t)
        if m and (m.group(1) or m.group(2)):
            return (('galaxy buds', m.group(1) or '', m.group(2) or ''), (), '')
    return None


CODE = re.compile(r'[a-z0-9][a-z0-9\-/#.]{4,24}', re.IGNORECASE)
SPEC = re.compile(
    r'^(\d+(gb|tb|mb|hz|mah|w|mm|nm|mp|k|p|bit|ghz|mhz|nits|ms|inch|in|cm|v|wh|db|ah)'
    r'|i[3579]\d{3,5}[a-z]{0,2}\d?|u[579]\d{3}[a-z]?|\d{2}[a-z]{2,4}\d{1,2}[a-z]?|\d{3,5}[a-z]{1,3}|[a-z]{1,2}\d{1,2}'
    r'|(rtx|gtx|rx|mx|arc|iris|uhd)\d+\w*|(l?p?ddr|gddr)\d\w*|(wifi|wi-fi|bt|usb|hdmi|dp|pcie|gen|nvme|m2|lte|win|windows)\w*'
    r'|\d+x\d+|\d+(st|nd|rd|th)\w*|\d+g\d*|20\d\d\w*|core\w*|ryzen\w*|ultra\d\w*|snapdragon\w*|dimensity\w*|helio\w*'
    r'|\d+gb\d+\w*|\d+(gb|tb)\w*|\d+hz\w*|\d+k|qhd\w*|fhd\w*|uhd\w*|wqhd\w*|oled\w*|ips\w*)$', re.IGNORECASE)


# A processor or GPU name inside a token ("i5-1135g7", "ultra7-155h", "r7-7840hs", "rtx4060").
SPEC_IN = re.compile(r'(^|[^a-z])(i[3579]-?\d{4,5}|i[3579]-?\d{1,2}(st|nd|rd|th)|r[3579]-?\d{4}|ultra[579]-?\d{3}|core[3579]-?\d{3})'
                     r'|rtx-?\d|gtx-?\d|ryzen|snapdragon|^\d{4,5}(hx|hs|h|u|g\d)$')
NOT_PART = {'insta360', 'area51'}


def part_numbers(title: str) -> frozenset[str]:
    """Manufacturer part numbers in a title: 6-16 letters and digits (hyphens, slashes and dots removed),
    at least two letters and two digits, not a spec token (CPU, GPU, memory, resolution, refresh rate...)."""
    out = set()
    for raw in CODE.findall(_clean(title)):
        token = raw.strip('-/#.')
        if SPEC.match(token):
            continue
        flat = re.sub(r'[-/#.]', '', token).lower()
        if not 6 <= len(flat) <= 16 or sum(c.isdigit() for c in flat) < 3 or sum(c.isalpha() for c in flat) < 2:
            continue
        if SPEC.match(flat) or SPEC_IN.search(token) or flat in NOT_PART:
            continue
        out.add(flat)
    return frozenset(out)


# ---- reading ------------------------------------------------------------------------------------------
@dataclass
class Listing:
    shop_id: str
    title: str
    price: Decimal
    category: str
    url: str
    family: tuple | None = None
    parts: frozenset = frozenset()
    gb: tuple = ()


@dataclass
class Tally:
    rows: int = 0
    kept: int = 0
    dropped: Counter = field(default_factory=Counter)


def money(value) -> Decimal | None:
    if value is None or isinstance(value, float):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and amount > 0 else None


def not_new(row: dict) -> bool:
    texts = [row.get('title') or '', str(row.get('condition') or ''), ' '.join(row.get('variant_titles') or [])]
    return any(USED.search(t) or NOT_NEW.search(t) for t in texts) or 'refurb' in texts[1].lower()


def listing(shop_id: str, row: dict, tally: Tally) -> Listing | None:
    """A matchable listing, or None with the reason counted in ``tally``."""
    tally.rows += 1
    price = money(row.get('price'))
    if price is None:
        tally.dropped['no price'] += 1
        return None
    if (row.get('currency') or '').upper() != 'USD':
        tally.dropped['not USD'] += 1
        return None
    if row.get('available') is not True:
        tally.dropped['not shown in stock'] += 1
        return None
    title = row.get('title') or ''
    if not in_our_categories(title, row.get('product_type'), row.get('tags')):
        tally.dropped['outside our categories'] += 1
        return None
    cat = category(title, row.get('product_type') or '')
    if cat is None:
        tally.dropped['part, accessory or no category'] += 1
        return None
    if not_new(row):
        tally.dropped['used, refurbished, open box or activated'] += 1
        return None
    if price < CATEGORY_FLOOR[cat]:
        tally.dropped['below the category price floor'] += 1
        return None
    t = _clean(title)
    gb = _gb(t)
    variant_gb = set(storage_values(' '.join(row.get('variant_titles') or [])))
    if variant_gb - set(gb):
        tally.dropped['variants name another storage size'] += 1
        return None
    item = Listing(shop_id, title, price, cat, row.get('url') or '', family_key(cat, t), part_numbers(title), gb)
    if item.family is None and not item.parts:
        tally.dropped['no identity key'] += 1
        return None
    tally.kept += 1
    return item


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def load_snapshot(folder: Path, run_id: str, enabled: set[str] | None) -> tuple[list[Listing], Tally, list[str]]:
    manifest = json.loads((folder / '_snapshot.json').read_text(encoding='utf-8'))
    if manifest.get('run_id') != run_id:
        raise SystemExit(f'snapshot run is {manifest.get("run_id")}, expected {run_id}')
    tally, items, shops = Tally(), [], []
    for shop_id, entry in sorted(manifest['shops'].items()):
        if enabled is not None and shop_id not in enabled:
            continue
        path = folder / f'{shop_id}.json'
        if entry.get('run_id') != run_id:
            raise SystemExit(f'{shop_id}: file is from run {entry.get("run_id")}, expected {run_id}')
        if entry.get('sha256') and sha256(path) != entry['sha256']:
            raise SystemExit(f'{shop_id}: sha256 does not match the snapshot manifest')
        data = json.loads(path.read_text(encoding='utf-8'))
        shops.append(shop_id)
        for row in data.get('rows', []):
            item = listing(shop_id, row, tally)
            if item:
                items.append(item)
    return items, tally, shops


def enabled_shops(registry: Path) -> set[str]:
    data = json.loads(registry.read_text(encoding='utf-8'))
    return {s['shop_id'] for s in data['shops'] if s.get('enabled', True)}


# ---- matching -----------------------------------------------------------------------------------------
def products(items: list[Listing]) -> dict[tuple, list[Listing]]:
    """Group listings into products: family keys first, then the most specific part number, split by the
    listings' GB/TB figures."""
    groups: dict[tuple, list[Listing]] = defaultdict(list)
    coded: dict[str, list[Listing]] = defaultdict(list)
    for item in items:
        if item.family is not None:
            groups[(item.category, 'family', item.family)].append(item)
        else:
            coded[item.category].append(item)
    for cat, members in coded.items():
        for item in members:
            groups[(cat, 'part', main_part(item.parts), item.gb)].append(item)
    return groups


def main_part(parts: frozenset[str]) -> str:
    """The most specific part number of a listing: the longest (then the first alphabetically). One number
    per listing, never a chain of shared numbers, so a stray token cannot merge two products."""
    return sorted(parts, key=lambda c: (-len(c), c))[0]


@dataclass
class Product:
    key: tuple
    category: str
    name: str
    prices: dict[str, Decimal]          # shop -> lowest kept price
    set_aside: dict[str, Decimal]       # shop -> price treated as a different item

    @property
    def low(self) -> Decimal:
        return min(self.prices.values())

    @property
    def high(self) -> Decimal:
        return max(self.prices.values())

    @property
    def gap(self) -> Decimal:
        return self.high - self.low

    @property
    def ratio(self) -> Decimal:
        return self.high / self.low

    @property
    def cheapest(self) -> set[str]:
        return {s for s, p in self.prices.items() if p == self.low}


def _median(values: list[Decimal]) -> Decimal:
    v = sorted(values)
    return v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2


def outliers(prices: dict[str, Decimal]) -> set[str]:
    """Shops whose price is probably another item, a deposit or a bundle (the scout's own rule)."""
    if len(prices) == 2:
        low, high = sorted(prices.values())
        return set(prices) if low < high * PAIR_SHARE else set()
    out = set()
    for shop, price in prices.items():
        others = _median([p for s, p in prices.items() if s != shop])
        if price < others * OUTLIER_SHARE or price > others / OUTLIER_SHARE:
            out.add(shop)
    return out


def multi_shop(groups: dict[tuple, list[Listing]]) -> tuple[list[Product], Counter]:
    found, aside = [], Counter()
    for key, members in groups.items():
        best: dict[str, Listing] = {}
        for item in members:
            if item.shop_id not in best or item.price < best[item.shop_id].price:
                best[item.shop_id] = item
        if len(best) < 2:
            continue
        prices = {s: i.price for s, i in best.items()}
        odd = outliers(prices)
        kept = {s: p for s, p in prices.items() if s not in odd}
        if odd:
            aside[key[0]] += len(odd)
        if len(kept) < 2:
            continue
        name = min((i.title for i in best.values()), key=len)
        found.append(Product(key, key[0], name, kept, {s: prices[s] for s in odd}))
    return found, aside


# ---- report -------------------------------------------------------------------------------------------
def pct(n: int, d: int) -> str:
    return '-' if not d else f'{(Decimal(n) * 100 / d).quantize(Decimal("1"), ROUND_HALF_UP)}%'


def quantile(values: list[Decimal], q: Decimal) -> Decimal:
    v = sorted(values)
    return v[min(len(v) - 1, int((len(v) - 1) * q))]


def summarize(found: list[Product], items: list[Listing], aside: Counter) -> dict:
    size = Counter(i.shop_id for i in items)
    largest = [s for s, _ in sorted(size.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_N]]
    out = {'largest_shops': [{'shop_id': s, 'matchable_listings': size[s]} for s in largest], 'categories': {}}
    for cat in CATEGORIES + ('all',):
        ps = [p for p in found if cat == 'all' or p.category == cat]
        if not ps:
            out['categories'][cat] = {'products': 0}
            continue
        ratios = [p.ratio for p in ps]
        gaps = [p.gap for p in ps]
        top = set(largest)
        with_top = [p for p in ps if set(p.prices) & top]
        not_top = sum(1 for p in ps if not p.cheapest & top)
        not_top_listed = sum(1 for p in with_top if not p.cheapest & top)
        cat_size = Counter(i.shop_id for i in items if cat == 'all' or i.category == cat)
        cat_top = {s for s, _ in sorted(cat_size.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_N]}
        not_cat_top = sum(1 for p in ps if not p.cheapest & cat_top)
        q = lambda vals, x: quantile(vals, Decimal(x))  # noqa: E731
        out['categories'][cat] = {
            'products': len(ps),
            'shop_prices': sum(len(p.prices) for p in ps),
            'median_shops': str(_median([Decimal(len(p.prices)) for p in ps]).quantize(Decimal('0.1'))),
            'ratio_median': str(_median(ratios).quantize(Decimal('0.001'))),
            'ratio_p75': str(q(ratios, '0.75').quantize(Decimal('0.001'))),
            'ratio_p90': str(q(ratios, '0.9').quantize(Decimal('0.001'))),
            'gap_usd_median': str(_median(gaps).quantize(CENT)),
            'gap_usd_p75': str(q(gaps, '0.75').quantize(CENT)),
            'gap_usd_p90': str(q(gaps, '0.9').quantize(CENT)),
            'gap_usd_max': str(max(gaps).quantize(CENT)),
            'share_gap_ge_5pct': pct(sum(1 for r in ratios if r >= Decimal('1.05')), len(ps)),
            'share_gap_ge_10pct': pct(sum(1 for r in ratios if r >= Decimal('1.10')), len(ps)),
            'share_gap_ge_50usd': pct(sum(1 for g in gaps if g >= 50), len(ps)),
            'cheapest_not_top3': f'{not_top}/{len(ps)} ({pct(not_top, len(ps))})',
            'cheapest_not_top3_when_a_top3_shop_lists_it':
                f'{not_top_listed}/{len(with_top)} ({pct(not_top_listed, len(with_top))})',
            'category_top3': sorted(cat_top),
            'cheapest_not_category_top3': f'{not_cat_top}/{len(ps)} ({pct(not_cat_top, len(ps))})',
            'prices_set_aside_as_outliers': aside[cat] if cat != 'all' else sum(aside.values()),
        }
    return out


def examples(found: list[Product], per_category: int = 3) -> dict[str, list[dict]]:
    """Representative records: the products at the median gap of each category (not the extremes), so a
    reader can check the matching by hand."""
    out = {}
    for cat in CATEGORIES:
        ps = sorted((p for p in found if p.category == cat), key=lambda p: (p.gap, p.name))
        if not ps:
            continue
        mid = len(ps) // 2
        pick = ps[max(0, mid - per_category // 2): mid - per_category // 2 + per_category]
        out[cat] = [{'product': p.name, 'shops': {s: str(v) for s, v in sorted(p.prices.items(), key=lambda kv: kv[1])},
                     'gap_usd': str(p.gap), 'ratio': str(p.ratio.quantize(Decimal('0.001')))} for p in pick]
    return out


def render(run_id: str, shops: list[str], tally: Tally, items: list[Listing], summary: dict,
           samples: dict) -> str:
    lines = [f'# Price spread, catalogue run {run_id}', '',
             f'Shops read: {len(shops)} (enabled in the shop directory). Rows read: {tally.rows}. '
             f'Matchable listings: {tally.kept}.', '', 'Rows not matched, by first reason:', '']
    for reason, n in tally.dropped.most_common():
        lines.append(f'- {reason}: {n}')
    big = ', '.join(f"{s['shop_id']} ({s['matchable_listings']})" for s in summary['largest_shops'])
    lines += ['', f'3 largest shops (matchable listings in our five categories): {big}', '',
              '| category | products in 2+ shops | median shops | max/min median | p75 | p90 | USD gap median | p75 | p90 | max '
              '| gap >= 5% | gap >= 10% | gap >= $50 | cheapest not in top 3 | ... when a top-3 shop lists it '
              '| cheapest not in category top 3 | outliers set aside |',
              '|' + '---|' * 17]
    for cat in CATEGORIES + ('all',):
        c = summary['categories'][cat]
        if not c['products']:
            lines.append(f'| {cat} | 0 |' + ' |' * 15)
            continue
        lines.append(f"| {cat} | {c['products']} | {c['median_shops']} | {c['ratio_median']} | {c['ratio_p75']} | "
                     f"{c['ratio_p90']} | {c['gap_usd_median']} | {c['gap_usd_p75']} | {c['gap_usd_p90']} | "
                     f"{c['gap_usd_max']} | {c['share_gap_ge_5pct']} | {c['share_gap_ge_10pct']} | "
                     f"{c['share_gap_ge_50usd']} | {c['cheapest_not_top3']} | "
                     f"{c['cheapest_not_top3_when_a_top3_shop_lists_it']} | {c['cheapest_not_category_top3']} | "
                     f"{c['prices_set_aside_as_outliers']} |")
    lines += ['', 'Category top 3: ' + '; '.join(f"{cat}: {', '.join(summary['categories'][cat].get('category_top3', []))}"
                                                  for cat in CATEGORIES), '',
              '## Representative records (products at the median gap of each category)', '']
    for cat, rows in samples.items():
        lines.append(f'**{cat}**')
        lines.append('')
        for r in rows:
            shops_txt = ', '.join(f'{s} {p}' for s, p in r['shops'].items())
            lines.append(f"- {r['product']}: {shops_txt} (gap USD {r['gap_usd']}, max/min {r['ratio']})")
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


def show(text: str, items: list[Listing]) -> str:
    """Every kept listing with the same identity key as ``text`` (a product name the way a buyer or a shop
    writes it), cheapest first. Used to see which shops a search by hand missed."""
    cat = category(text)
    if cat is None:
        return f'"{text}": no category, so no key\n'
    t = _clean(text)
    family, parts = family_key(cat, t), part_numbers(text)
    if family is None and not parts:
        return f'"{text}": no identity key (a phone or tablet needs its storage, for example "256GB")\n'
    same = [i for i in items if i.category == cat and (
        i.family == family if family is not None else
        (i.family is None and i.parts and main_part(i.parts) == main_part(parts) and i.gb == _gb(t)))]
    lines = [f'"{text}" -> {cat} {family or main_part(parts)}: {len(same)} listings, '
             f'{len({i.shop_id for i in same})} shops']
    for i in sorted(same, key=lambda i: (i.price, i.shop_id)):
        lines.append(f'  {i.price:>9} {i.shop_id:<20} {i.title[:90]}  {i.url}')
    return '\n'.join(lines) + '\n'


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--catalog', type=Path, default=ROOT / 'var' / 'scout-catalog')
    ap.add_argument('--run-id', required=True, help='the pinned catalogue run; the snapshot must match it')
    ap.add_argument('--registry', type=Path,
                    help='a shop directory file (default: this process\'s directory, #556)')
    ap.add_argument('--json', type=Path, help='also write the summary and examples as JSON')
    ap.add_argument('--show', metavar='PRODUCT', help='only list the snapshot listings that match this product')
    args = ap.parse_args(argv)
    if args.registry is None:
        from app.shops import directory as shop_dir
        args.registry = shop_dir.directory_file()
    items, tally, shops = load_snapshot(args.catalog, args.run_id, enabled_shops(args.registry))
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if args.show:
        print(show(args.show, items), end='')
        return 0
    found, aside = multi_shop(products(items))
    summary = summarize(found, items, aside)
    samples = examples(found)
    print(render(args.run_id, shops, tally, items, summary, samples), end='')
    if args.json:
        args.json.write_text(json.dumps({'run_id': args.run_id, 'shops': shops, 'rows': tally.rows,
                                         'kept': tally.kept, 'dropped': dict(tally.dropped), **summary,
                                         'examples': samples}, indent=1, ensure_ascii=False) + '\n',
                             encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
