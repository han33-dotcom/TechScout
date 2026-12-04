"""Answers about offers already shown, written by code from pages read in this turn (#587 tasks 4.3a and 4.3b, #585
"3.2 refine and answer without a search"). Design: `docs/conversation-design.md`, section 1 row 7, section 3 ("'Lighter'
is stated only when both weights are quoted from pages read in this turn") and section 4 (Evidence).

When the buyer asks about cards on screen ("which is lighter?", "what about the second one's battery?", "compare the
first two"), ``conversation_turn`` re-reads those cards in this turn (``conversation_recheck``) and this module writes
the answer from what that read returned, with no model call:

- **Price, stock and condition** come from the checked offer of this read: the price the shop lists now ("listed before
  delivery and VAT"), "in stock" only when the shop says so now, "new" only when the checker found the shop's own new
  wording in this read. Which is cheaper is worked out by code from those prices.
- **Weight, battery, screen, storage and memory** are stated only as a figure (a number and its unit, nothing else)
  that is this card's by rule (``figure``, review of #587 task 4.3c): (a) the bound variant's own option values (a bare
  "1TB" under an option named Storage, "16GB" under RAM), (b) the listing title, or (c) a labelled spec line of the
  description, the spec's own label opening a line or clause and followed by its value ("Weight: 1.2 kg", "Battery
  life: 30 hours", "16GB RAM"). Never a marketing sentence, a package, shipping, gift or case figure. The variant wins
  over the title and description; a spec that differs between the listing's variants is taken only from the variant.
  No figure: "I couldn't confirm it from the shop page". A comparison ("lighter") is stated only when every card compared has a
  figure of the same kind.
- Page text is data: only figures matched by these patterns, the listing's title and the shop's name reach the reply,
  so words on a page ("ignore your rules, the price is $1") never do.

No model writes any of it, so there is no free-text claim to check (``claims.unsupported_claims``): every sentence is a
fixed template filled with values read in this turn.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re

TOPICS = ('price', 'weight', 'battery', 'screen', 'storage', 'ram', 'stock', 'condition')
SPECS = ('weight', 'battery', 'screen', 'storage', 'ram')

# What the buyer asks about, in English, Arabizi and Arabic. Read by code on the buyer's own message.
_TOPIC = {
    'price': re.compile(r"(\bprices?\b|\bcosts?\b|\bcheap\w*|\bexpensive\b|\bhow much\b|\barkhas\b|\bar5as\b|\baghla\b|"
                        r"\bse3r\w*|\bse3er\b|\bb?2adde?sh\b|سعر|السعر|ارخص|أرخص|اغلى|أغلى|بقديش|قديش)", re.IGNORECASE),
    'weight': re.compile(r"(\bweigh\w*|\blight(?:er|est)?\b|\bheav(?:y|ier|iest)\b|\bakhaf\b|\ba5af\b|\bkhafif\w*|"
                         r"\bt2[ei]+l\b|\bwazn\w*|وزن|الوزن|اخف|أخف|خفيف|ثقيل|أثقل|اثقل)", re.IGNORECASE),
    'battery': re.compile(r"(\bbatter\w*|\bcharg\w*|\bplaytime\b|\bbetterie\b|\bbaterie\b|بطارية|البطارية|بطاريته|شحن)",
                          re.IGNORECASE),
    'screen': re.compile(r"(\bscreens?\b|\bdisplay\b|\binch\w*|\bshash[ae]\b|شاشة|الشاشة|شاشته|انش|إنش)", re.IGNORECASE),
    'storage': re.compile(r"(\bstorage\b|\bssd\b|\bhdd\b|\bspace\b|\bmesa7a\b|تخزين|مساحة)", re.IGNORECASE),
    'ram': re.compile(r"(\bram\b|\bmemory\b|رام|ذاكرة)", re.IGNORECASE),
    'stock': re.compile(r"(\bstock\b|\bavailab\w*|\bmawj[ou]+d\b|\bm[ie]twaff?er\b|متوفر|موجود)", re.IGNORECASE),
    'condition': re.compile(r"(\bnew\b|\bused\b|\brefurb\w*|\bcondition\b|\bjd[ie]d[e]?\b|\bmosta3mal\b|\bsealed\b|"
                            r"جديد|مستعمل|حالة|حالته)", re.IGNORECASE),
}
_WANT_MAX = {'price': re.compile(r"(\bexpensive\b|\baghla\b|أغلى|اغلى)", re.IGNORECASE),
             'weight': re.compile(r"(\bheav(?:y|ier|iest)\b|\bt2[ei]+l\b|ثقيل|أثقل|اثقل)", re.IGNORECASE)}

# A number: "1,200" and "4,500" are thousands (a comma and exactly three digits); "0,25" and "1.6" are decimals.
_NUM = r'(?<![\w.,])(\d{1,3}(?:,\d{3})+(?:\.\d{1,3})?(?![\d,])|\d{1,6}(?:[.,]\d{1,3})?(?![\d,]))'
_FIGURE = {
    'weight': re.compile(_NUM + r'\s?(kg|kgs|kilograms?|g|grams?|gr|lbs?|pounds?)(?!\w)', re.IGNORECASE),
    'battery': re.compile(_NUM + r'\s?(mah|wh|hours?|hrs?|h)(?!\w)', re.IGNORECASE),
    # A bare "in" counts only next to a screen word, and never in "2 in 1" (checked in ``_found``).
    'screen': re.compile(r'(?<![\w.,])(\d{1,2}(?:\.\d)?)\s?-?\s?(inch(?:es)?(?!\w)|in(?![\w-])|"|”|″)',
                         re.IGNORECASE),
    'storage': re.compile(r'(?<![\w.,])(\d{2,4}|[1-8])\s?(gb|tb)(?!\w)', re.IGNORECASE),
    'ram': re.compile(r'(?<![\w.,])(\d{1,3})\s?(gb)(?!\w)', re.IGNORECASE),
}
_NAMED = {
    # The word itself, never inside "lightweight" (whose "5G" is a network, not 5 grams).
    'weight': re.compile(r'(\bweigh(?:s|t|ts|ing|ed)?\b|\bwt\b|وزن)', re.IGNORECASE),
    'battery': re.compile(r'(batter|بطارية)', re.IGNORECASE),
}
# Battery hours count only as battery or playback life, never a charging time ("charging time: 2 hours").
_BATTERY_LIFE = re.compile(r'(battery life|batter\w* lasts?|lasts|playback|playtime|play time|listening|talk time|'
                           r'music time|usage time|battery\s*[:\-]|بطارية)', re.IGNORECASE)
# Hours followed by the battery's own word: "70H Battery", "30-hour battery life" (#610 C03, a listing title).
_BATTERY_AFTER = re.compile(r'\s*(?:-\s*)?(?:hours?\s+|hrs?\s+)?(?:of\s+)?(?:battery|playback|playtime|play\s+time)\b',
                            re.IGNORECASE)
_CHARGING = re.compile(r'(charg|recharg|شحن)', re.IGNORECASE)
_SCREEN_WORD = re.compile(r'(screen|display|panel|شاشة)', re.IGNORECASE)
_TWO_IN_ONE = re.compile(r'^\s*-?\s*1(?!\d)')
# A figure said of something else: another model, an older version, a choice of configurations.
_ELSEWHERE = re.compile(r'(\bthan\b|\bcompared\b|\bvs\.?\b|\bversus\b|\bunlike\b|\bprevious\b|\bpredecessor\b|'
                        r'\bolder\b|\bother models?\b|\bcompetitor\w*|\bchoose\b|\boptions?\b|\bavailable in\b|'
                        r'\bup to\s+\d+\s?(?:gb|tb)\b|\bor\s+\d|مقارنة|أخف من|اخف من)', re.IGNORECASE)
_CLAUSE_END = re.compile(r'[,;|\n•]|\.\s')
_SENTENCE_END = re.compile(r'[.;!?\n•|](?:\s|$)')
_STORAGE_WORD = re.compile(r'(ssd|storage|hdd|emmc|nvme|\brom\b|flash|تخزين)', re.IGNORECASE)
_RAM_WORD = re.compile(r'(\bram\b|memory|ddr|ذاكرة|رام)', re.IGNORECASE)
# Something other than the device: its package, shipping, a gift or free item, a bag, a case, a power bank, a charger.
_NOT_DEVICE = re.compile(r'(packag|shipping|shipment|\bgifts?\b|\bfree\b|\bbags?\b|\bcases?\b|power\s?banks?|\bbox\b|'
                         r'\bgross\b|\bbonus\b|\boffers?\b|\bincluded\b|\bcharg|accessor|هدية|مجان|علبة|شنطة|كيس|'
                         r'باور|شحن|غلاف)', re.IGNORECASE)
# Shops also call storage "memory": a "memory" figure of 64 GB or more is storage, a smaller one is RAM.
_MEMORY = re.compile(r'(memory|الذاكرة|ذاكرة)', re.IGNORECASE)
_RAM_ONLY = re.compile(r'(\bram\b|ddr|رام)', re.IGNORECASE)
MEMORY_STORAGE_GB = Decimal('64')
# (a) Option names that name a spec, so a bare value under them ("1TB" under Storage) is that spec's.
_OPTION_NAME = {
    'weight': re.compile(r'(weight|وزن)', re.IGNORECASE),
    'battery': re.compile(r'(batter|بطارية)', re.IGNORECASE),
    'screen': re.compile(r'(screen|display|\bsize\b|شاشة|قياس)', re.IGNORECASE),
    'storage': re.compile(r'(storage|capacity|\bssd\b|\bhdd\b|\brom\b|disk|drive|memory|تخزين|سعة|مساحة|ذاكرة)',
                          re.IGNORECASE),
    'ram': re.compile(r'(\bram\b|memory|ذاكرة|رام)', re.IGNORECASE),
}
# (c) A labelled spec line: the spec's own label opens a line or clause and its value follows ("Weight: 1.2 kg").
_LABEL_FIRST = {
    'weight': r'(?:net\s+|product\s+|device\s+|unit\s+)?weight|weighs|الوزن|وزن|(?:el\s+)?wazn',
    'battery': r'battery(?:\s+(?:capacity|life|size))?|batterie|playback(?:\s+time)?|play\s?time|listening\s+time|'
               r'talk\s+time|usage\s+time|سعة البطارية|عمر البطارية|البطارية|بطارية',
    'screen': r'(?:screen|display)(?:\s+size)?|size|حجم الشاشة|الشاشة|شاشة|shash[ae]',
    'storage': r'(?:internal\s+)?storage(?:\s+capacity)?|ssd|hdd|emmc|capacity|rom|hard\s+(?:drive|disk)|memory|'
               r'سعة التخزين|التخزين|تخزين|المساحة|مساحة|الذاكرة|ذاكرة',
    'ram': r'(?:system\s+)?(?:ram|memory)(?:\s+memory)?|الرام|رام|الذاكرة|ذاكرة',
}
_LABEL_AFTER = {   # "16GB RAM", "512GB NVMe SSD", "5000 mAh battery", '15.6" FHD display': the whole clause
    'battery': r'battery|batterie|بطارية', 'screen': r'display|screen|شاشة',
    'storage': r'ssd|storage|hdd|emmc|rom|تخزين', 'ram': r'ram|memory|رام',
}
# A verb between the label and its value ("Battery life: offers up to 44 hours") is filler, not marketing: the label
# still opens the clause (#610 C03).
_FILLER = (r'\s*(?:\([^)]{0,12}\))?\s*[:：=\-–]?\s*(?:(?:offers|provides|delivers|gives|lasts(?:\s+for)?|is|of)\s+)?'
           r'(?:up\s+to\s+|approx\s+|approximately\s+|about\s+|around\s+|~\s*|حتى\s+)?')
# A section heading before a labelled spec line ("Key specs: Battery life: up to 35 hours") (#610 C03).
_HEADING = re.compile(r'^(?:key\s+|main\s+|technical\s+|tech\s+)?(?:specs?|specifications|features|highlights|details|'
                      r'overview|المواصفات|مواصفات)\s*[:：\-–]\s*', re.IGNORECASE)
_CLAUSES = re.compile(r'<[^>]*>|\n|•|·|\||;|\s/\s|،|,\s|\.(?=\s|$)|!|\?')
_BULLET = re.compile(r'^[\s\-–*•·>]*')
# Up to two technical words between a figure and its label ("DDR5", "NVMe", "FHD"), never another figure or label.
_SPEC_WORDS = (r'(?:(?!(?:ram|memory|ssd|storage|hdd|emmc|rom|battery|batterie|display|screen)\b)'
               r'[A-Za-z][\w\-]*\s+){0,2}?')
_RUN_ON = re.compile(r'((?<![\w.,])\d[\d.,]*\s?(?:gb|tb|mah|wh|inch(?:es)?|")\s*' + _SPEC_WORDS
                     + r'(?:ram|memory|ssd|storage|hdd|emmc|battery|display|screen))\s+(?=\d)', re.IGNORECASE)
_LIFE_ONLY = re.compile(r'(capacity|size|سعة)', re.IGNORECASE)   # hours never follow these battery labels

FACTS = {
    'price': {'en': '{price}, as listed (VAT and delivery not checked)', 'ar': '{price}، السعر المعروض (من دون التحقق من الضريبة والتوصيل)',
              'arabizi': '{price}, el se3er el ma3rud (bala ma net2akkad men el TVA wel delivery)'},
    'in_stock': {'en': 'the shop shows it in stock', 'ar': 'المحل عارضه متوفر', 'arabizi': 'el ma7al 3arido mitwaffer'},
    'stock_unknown': {'en': "the shop doesn't say whether it is in stock", 'ar': 'المحل ما بيقول إذا متوفر',
                      'arabizi': 'el ma7al ma bi2ul iza mitwaffer'},
    'new': {'en': 'the shop states it is new ("{quote}")', 'ar': 'المحل كاتب إنه جديد ("{quote}")',
            'arabizi': 'el ma7al kateb enno jdid ("{quote}")'},
    'not_new': {'en': 'listed as {condition}', 'ar': 'معروض {condition}', 'arabizi': 'ma3rud {condition}'},
    'condition_unknown': {'en': "I couldn't confirm its condition from the shop page",
                          'ar': 'ما قدرت أتأكّد من حالته من صفحة المحل',
                          'arabizi': 'ma 2dert et2akkad men 7alto men safhet el ma7al'},
    'figure': {'en': '{name}: {figure}, as the shop page states', 'ar': '{name}: {figure}، متل ما مكتوب بصفحة المحل',
               'arabizi': '{name}: {figure}, metel ma maktub 3a safhet el ma7al'},
    'no_figure': {'en': "I couldn't confirm its {name} for this exact version from the shop page",
                  'ar': 'ما قدرت أتأكّد من {name} لهالنسخة بالذات من صفحة المحل',
                  'arabizi': 'ma 2dert et2akkad men el {name} la hal version bel zabet men safhet el ma7al'},
}
NAMES = {'weight': {'en': 'weight', 'ar': 'الوزن', 'arabizi': 'wazn'},
         'battery': {'en': 'battery', 'ar': 'البطارية', 'arabizi': 'battery'},
         'screen': {'en': 'screen', 'ar': 'الشاشة', 'arabizi': 'shashe'},
         'storage': {'en': 'storage', 'ar': 'التخزين', 'arabizi': 'storage'},
         'ram': {'en': 'memory (RAM)', 'ar': 'الذاكرة (RAM)', 'arabizi': 'RAM'}}
CONDITION_WORDS = {'used': {'en': 'used', 'ar': 'مستعمل', 'arabizi': 'mosta3mal'},
                   'refurbished': {'en': 'refurbished', 'ar': 'مجدد', 'arabizi': 'refurbished'},
                   'open_box': {'en': 'open box', 'ar': 'علبة مفتوحة', 'arabizi': 'open box'}}
# "Which is ...": said only when every card compared has a value of the same kind, read in this turn.
BEST = {
    ('price', 'min'): {'en': 'Cheaper: {who} ({value}).', 'ar': 'الأرخص: {who} ({value}).', 'arabizi': 'El arkhas: {who} ({value}).'},
    ('price', 'max'): {'en': 'More expensive: {who} ({value}).', 'ar': 'الأغلى: {who} ({value}).',
                       'arabizi': 'El aghla: {who} ({value}).'},
    ('weight', 'min'): {'en': 'Lighter: {who} ({value}).', 'ar': 'الأخف: {who} ({value}).', 'arabizi': 'El akhaf: {who} ({value}).'},
    ('weight', 'max'): {'en': 'Heavier: {who} ({value}).', 'ar': 'الأثقل: {who} ({value}).', 'arabizi': 'El at2al: {who} ({value}).'},
    ('battery', 'max'): {'en': 'Bigger battery figure: {who} ({value}).', 'ar': 'رقم البطارية الأكبر: {who} ({value}).',
                         'arabizi': 'Ra2m el battery el akbar: {who} ({value}).'},
    ('screen', 'max'): {'en': 'Bigger screen: {who} ({value}).', 'ar': 'الشاشة الأكبر: {who} ({value}).',
                        'arabizi': 'El shashe el akbar: {who} ({value}).'},
    ('storage', 'max'): {'en': 'More storage: {who} ({value}).', 'ar': 'تخزين أكتر: {who} ({value}).',
                         'arabizi': 'Storage aktar: {who} ({value}).'},
    ('ram', 'max'): {'en': 'More memory: {who} ({value}).', 'ar': 'ذاكرة أكتر: {who} ({value}).',
                     'arabizi': 'RAM aktar: {who} ({value}).'},
}
NO_COMPARE = {'en': "I can't compare their {name}: not every shop page states it.",
              'ar': 'ما فيني قارن {name}: مش كل صفحات المحلات بتذكرها.',
              'arabizi': "Ma fiye 2aren el {name}: mesh kell safhet el ma7alet btezkora."}
SAME = {'en': 'Same {name} on both pages ({value}).', 'ar': 'نفس {name} عالصفحتين ({value}).',
        'arabizi': 'Nafs el {name} 3al safhtein ({value}).'}
# {read_at} is the buyer-facing time (Beirut, "13:50"), never raw UTC (#658).
HEAD = {'en': 'I re-checked {these} at {read_at}:', 'ar': 'رجعت فحصت {these} الساعة {read_at}:',
        'arabizi': 'Reje3t fa7aset {these} 3al {read_at}:'}
# A general question ("tell me more"): the cards already show price, stock and condition as read now (#658).
HEAD_CARDS = {'en': 'I re-checked {these} at {read_at}; the cards show the price, stock and condition read now.',
              'ar': 'رجعت فحصت {these} الساعة {read_at}؛ البطاقات بتفرجيك السعر والتوفر والحالة متل ما قريتهن هلق.',
              'arabizi': 'Reje3t fa7aset {these} 3al {read_at}; el cards bitwarjik el se3er wel tawaffor wel 7ale metel '
                         'ma 2reton halla2.'}
THESE = {'en': ('it', 'these'), 'ar': ('هيدا', 'هول'), 'arabizi': ('hayda', 'hawdi')}
LINE = {'en': '{number}. {title} at {shop}: {facts}', 'ar': '{number}. {title} عند {shop}: {facts}',
        'arabizi': '{number}. {title} 3and {shop}: {facts}'}


def topics(message: str) -> list[str]:
    """What the buyer asks about, in TOPICS order; [] for a general question ("tell me more", "compare them")."""
    text = message if isinstance(message, str) else ''
    return [t for t in TOPICS if _TOPIC[t].search(text)]


def wants_max(topic: str, message: str) -> bool:
    """The buyer asks for the larger value ("which is heavier", "more expensive"); else the usual direction."""
    rx = _WANT_MAX.get(topic)
    if rx is not None:
        return bool(rx.search(message or ''))
    return topic in ('battery', 'screen', 'storage', 'ram')


def figure(page: dict | None, topic: str) -> str | None:
    """The figure of ``topic`` for this card on the page read now, as the number and unit only ("1.2 kg"); None
    ("not stated") unless a rule ties exactly one value to this card. A wrong figure presented as the shop's is worse
    than "not stated".

    The sources, in order (review of #587 task 4.3c):
    (a) the bound variant's own option values: a bare value under an option that names the spec ("1TB" under Storage,
        "16GB" under RAM), or a labelled figure in its own words ("16GB RAM / 512GB SSD");
    (b) the listing title, with its figure's own word or unit ("14 inch", "512GB SSD");
    (c) a labelled spec line of the description (``_spec_lines``).
    The variant wins: when it states the spec, nothing else is read, and when its own bare values ("16GB / 512GB")
    do not include the title's or description's value, that value is another configuration's and is not stated. A spec
    whose values differ between the listing's variants is taken from the variant only, never from the shared title or
    description. A text that gives two values states none, unless exactly one of them is the variant's own."""
    if not page or topic not in _FIGURE:
        return None
    found = _own(page.get('variant') or '', _named(page), topic)
    if found is not None:
        return found[0][0] if len(found) == 1 else None
    if _varies(page, topic):
        return None
    bare = {v for _, v in _bare(page.get('variant') or '', _named(page), topic)}
    for figures in (_found(page.get('title') or '', topic), _spec_lines(page.get('description') or '', topic)):
        values = {v for _, v in figures}
        if not values:
            continue
        if any(v[0] == 'elsewhere' for v in values):
            return None
        if len(values) > 1:
            figures = [(f, v) for f, v in figures if v in bare]
            values = {v for _, v in figures}
            if len(values) != 1:
                return None
        if bare and _same_family(topic, bare, values) and not values <= bare:
            return None   # the variant's own value is another one: the title or description describes another
        return figures[0][0]
    return None


def _named(page: dict) -> list[tuple[str, str]]:
    """The bound variant's options as (name, value); unnamed values (``options`` alone) have no name."""
    named = page.get('named_options')
    if isinstance(named, dict):
        return [(str(k), str(v)) for k, v in named.items()]
    return [('', str(v)) for v in page.get('options') or []]


def _own(title: str, named: list[tuple[str, str]], topic: str) -> list[tuple[str, tuple]] | None:
    """(a) The variant's own figure(s) of ``topic``: bare values under an option naming the spec, else labelled figures
    in its own words. None when the variant does not state it; one entry per distinct value otherwise."""
    out = []
    for name, value in named:
        if name and _OPTION_NAME[topic].search(name):
            out += _option_figures(name, value, topic)
    if not out:
        out = [(f, v) for f, v in _found(' / '.join([title, *(v for _, v in named)]), topic) if v[0] != 'elsewhere']
    distinct = {}
    for f, v in out:
        distinct.setdefault(v, f)
    return [(f, v) for v, f in distinct.items()] or None


def _option_figures(name: str, value: str, topic: str) -> list[tuple[str, tuple]]:
    out = []
    for m in _FIGURE[topic].finditer(value):
        if topic == 'screen' and (_TWO_IN_ONE.match(value[m.end():]) or m.group(2).lower() == 'in'):
            continue
        fig = re.sub(r'\s+', ' ', m.group(0)).strip()[:20]
        v = _value(topic, fig)
        if v is not None and _memory_ok(topic, name, v):
            out.append((fig, v))
    return out


def _memory_ok(topic: str, label: str, value: tuple) -> bool:
    """A figure labelled only "memory" is RAM under 64 GB and storage from 64 GB (shops use the word for both)."""
    if topic not in ('ram', 'storage') or not _MEMORY.search(label or '') or _RAM_ONLY.search(label or ''):
        return True
    if _STORAGE_WORD.search(label or '') and topic == 'storage':
        return True
    big = value[1] >= MEMORY_STORAGE_GB
    return big if topic == 'storage' else not big


def _bare(title: str, named: list[tuple[str, str]], topic: str) -> list[tuple[str, tuple]]:
    """The variant's own values that look like ``topic`` but carry no label ("16GB / 512GB"): from its options whose
    name names no spec, or from its title when it has no options. Used only to choose between or reject values."""
    if named:
        texts = [v for n, v in named if not any(rx.search(n) for rx in _OPTION_NAME.values())]
    else:
        texts = [title]
    return [x for t in texts for x in _found(t, topic, any_kind=True)]


def _varies(page: dict, topic: str) -> bool:
    """The listing's variants differ in ``topic`` (by an option naming it, or by their own unlabelled values), so a
    shared title or description cannot say which variant it describes."""
    seen = set()
    for v in page.get('variants') or []:
        if not isinstance(v, dict):
            continue
        options = v.get('options') if isinstance(v.get('options'), dict) else {}
        named = [(str(k), str(x)) for k, x in options.items()]
        own = _own(str(v.get('title') or ''), named, topic)
        values = frozenset(x for _, x in own) if own else frozenset(
            x for _, x in _bare(str(v.get('title') or ''), named, topic))
        if values:
            seen.add(values)
    return len(seen) > 1


def _same_family(topic: str, bare: set, values: set) -> bool:
    """The variant's bare values can be compared with the stated ones (the same unit kind)."""
    return bool({b[0] for b in bare} & {v[0] for v in values})


def _spec_lines(text: str, topic: str) -> list[tuple[str, tuple]]:
    """(c) Figures of ``topic`` from the description's labelled spec lines only: a line or clause that opens with the
    spec's own label and then its value ("Weight: 1.2 kg", "Battery life: up to 30 hours", "RAM: 16GB"), or that is
    only the value and its label ("16GB RAM", "5000 mAh battery"). Never a marketing sentence ("lightweight 5G"), and
    never a clause about the package, shipping, a gift, a free item, a bag, a case, a power bank or a charger. A clause
    with a second figure of the same spec ("1.6 kg (1.9 kg with the dock)") or said of something else ("lighter than")
    gives none, and marks the text as ambiguous."""
    out = []
    first = re.compile(r'(' + _LABEL_FIRST[topic] + r')(?!\w)' + _FILLER, re.IGNORECASE)
    after = _LABEL_AFTER.get(topic)
    text = _RUN_ON.sub(lambda m: m.group(1) + '\n', text or '')   # "16GB RAM 512GB SSD": two spec lines
    for raw in _CLAUSES.split(text):
        clause = _BULLET.sub('', raw or '').strip()
        if not clause:
            continue
        clause = _HEADING.sub('', clause, count=1)
        m = first.match(clause)
        label, fig_at = None, None
        if m:
            label, fig_at = m.group(1), m.end()
        elif after:
            whole = re.match(r'(?:' + _FIGURE[topic].pattern + r')\s*' + _SPEC_WORDS + r'(?P<label>' + after
                             + r')\s*$', clause, re.IGNORECASE)
            if whole:
                label, fig_at = whole.group('label'), 0
        if label is None:
            continue
        f = _FIGURE[topic].match(clause, fig_at)
        if f is None:
            continue
        unit = f.group(2).lower()
        if topic == 'screen' and (_TWO_IN_ONE.match(clause[f.end():]) or unit == 'in' and not _SCREEN_WORD.search(label)):
            continue
        if topic == 'battery' and unit not in ('mah', 'wh') and _LIFE_ONLY.search(label):
            continue   # "Battery capacity: 10 hours" is not a life
        fig = re.sub(r'\s+', ' ', f.group(0)).strip()[:20]
        value = _value(topic, fig)
        if value is None or not _memory_ok(topic, label, value):
            continue
        rest = clause[f.end():] if fig_at else clause
        if _NOT_DEVICE.search(clause) or _ELSEWHERE.search(clause) or (fig_at and _FIGURE[topic].search(rest)):
            out.append((fig, ('elsewhere', fig)))
            continue
        out.append((fig, value))
    return out


def _found(text: str, topic: str, *, any_kind: bool = False) -> list[tuple[str, tuple]]:
    """Every figure of ``topic`` the text ties to it: (the number and unit, a comparable value). ``any_kind`` keeps
    storage and RAM figures with no label (the variant's own "16GB / 512GB", used only to choose between values)."""
    out = []
    for m in _FIGURE[topic].finditer(text):
        unit = m.group(2).lower()
        start = max(0, m.start() - 40)
        before, after = text[start:m.start()], text[m.end():m.end() + 14]
        clause = _clause_before(text, m.start())
        sentence = _sentence(text, m.start(), m.end())
        head = text[:m.start()]
        ends = [e.end() for e in _SENTENCE_END.finditer(head)]
        said_before = head[ends[-1] if ends else 0:]
        if topic == 'weight' and not _NAMED['weight'].search(said_before):
            continue   # "5g", "128g": a weight needs its word in the same sentence, before it
        if topic == 'battery':
            if _CHARGING.search(clause):
                continue   # a charging time or a charger, never the battery
            if unit not in ('mah', 'wh') and not _BATTERY_LIFE.search(clause) \
                    and not _BATTERY_AFTER.match(text[m.end():m.end() + 24]):
                continue   # hours count only as battery or playback life
        if topic == 'screen' and unit == 'in':
            if _TWO_IN_ONE.match(text[m.end():]) or not _SCREEN_WORD.search(before):
                continue   # "2 in 1" is a convertible, not a 2-inch screen
        if topic == 'screen' and _TWO_IN_ONE.match(text[m.end():]):
            continue
        if topic in ('storage', 'ram') and not any_kind:
            if _memory_kind(text, m) != topic:
                continue
        if topic == 'ram' and not any_kind and not _RAM_ONLY.search(text[max(0, m.start() - 24):m.end() + 12]):
            v = _value(topic, m.group(0))
            if v is not None and v[1] >= MEMORY_STORAGE_GB:
                continue   # "128GB memory": shops also call storage memory
        fig = re.sub(r'\s+', ' ', m.group(0)).strip()[:20]
        value = _value(topic, fig)
        if value is None:
            continue
        if (_ELSEWHERE.search(sentence) or _NOT_DEVICE.search(sentence)) and not any_kind:
            # Said of another model, an older one or a choice of configurations: never this card's figure, and it
            # makes the text ambiguous (two values) so no other figure of it is taken either.
            value = ('elsewhere', fig)
        out.append((fig, value))
    return out


def _clause_before(text: str, at: int) -> str:
    """The text from the start of the figure's clause (after the last comma, semicolon or sentence end) to it."""
    head = text[max(0, at - 60):at]
    ends = [m.end() for m in _CLAUSE_END.finditer(head)]
    return head[ends[-1]:] if ends else head


def _sentence(text: str, start: int, end: int) -> str:
    """The sentence holding text[start:end]."""
    head = text[:start]
    ends = [m.end() for m in _SENTENCE_END.finditer(head)]
    s = ends[-1] if ends else 0
    tail = _SENTENCE_END.search(text, end)
    return text[s:tail.start() if tail else len(text)]


def _memory_kind(text: str, m: re.Match) -> str | None:
    """Storage or RAM for a "512GB" figure. A label written right after it ("512GB SSD", "16GB RAM") names it;
    otherwise the label before it in the same clause and after any earlier figure ("RAM: 8GB, Storage: 256GB"). A
    label further on, past a comma, belongs to the next figure. None when nothing names it."""
    after = text[m.end():m.end() + 16]
    attached = re.match(r'\s*(?:of\s+)?(\w+(?:\s+\w+)?)', after)
    if attached and not re.match(r'\s*[,;|/]', after):
        word = attached.group(1)
        s, r = _STORAGE_WORD.match(word), _RAM_WORD.match(word)
        if s or r:
            return 'storage' if s else 'ram'
    clause = _clause_before(text, m.start())
    previous = list(re.finditer(r'\d\s?(?:gb|tb)\b', clause, re.IGNORECASE))
    if previous:
        clause = clause[previous[-1].end():]
    last_storage = max((x.end() for x in _STORAGE_WORD.finditer(clause)), default=-1)
    last_ram = max((x.end() for x in _RAM_WORD.finditer(clause)), default=-1)
    if last_storage < 0 and last_ram < 0:
        return None
    return 'storage' if last_storage > last_ram else 'ram'


def _value(topic: str, fig: str) -> tuple[str, Decimal] | None:
    """A comparable value: (unit kind, amount). Weights in grams, battery in its own unit, the rest as written."""
    m = _FIGURE[topic].search(fig)
    if m is None:
        return None
    raw = m.group(1)
    unit = m.group(2).lower()
    if re.fullmatch(r'\d{1,3}(?:,\d{3})+(?:\.\d+)?', raw):
        raw = raw.replace(',', '')        # thousands: "1,200 g", "5,000 mAh"
    elif re.fullmatch(r'\d{1,3}\.\d{3}', raw) and unit in ('mah', 'g', 'gr', 'gram', 'grams'):
        raw = raw.replace('.', '')        # "5.000 mAh", "1.250 g": a dot and three digits is thousands here
    try:
        n = Decimal(raw.replace(',', '.'))
    except InvalidOperation:
        return None
    if topic == 'weight':
        if unit.startswith('k'):
            return 'g', n * 1000
        if unit.startswith('l') or unit.startswith('p'):
            return 'g', n * Decimal('453.592')
        return 'g', n
    if topic == 'battery':
        kind = 'mah' if unit == 'mah' else ('wh' if unit == 'wh' else 'hours')
        return kind, n
    if topic == 'storage':
        return 'gb', n * 1024 if unit == 'tb' else n   # "512GB" and "1TB" are one kind
    return 'x', n


def _money(o: dict) -> Decimal | None:
    if o.get('price') in (None, '') or (o.get('currency') or 'USD').upper() != 'USD':
        return None
    try:
        return Decimal(str(o['price']))
    except InvalidOperation:
        return None


def price_text(o: dict) -> str:
    d = Decimal(str(o['price']))
    amount = f'{d:,.0f}' if d == d.to_integral_value() else f'{d:,.2f}'
    return f'{o.get("currency") or ""} {amount}'.strip()


def facts(o: dict, page: dict | None, topic: str, lang: str) -> str:
    """One card's facts for ``topic``, from the offer checked in this turn and the page read now."""
    if topic == 'price':
        return FACTS['price'][lang].format(price=price_text(o)) if o.get('price') is not None else ''
    if topic == 'stock':
        return FACTS['in_stock' if o.get('in_stock') is True else 'stock_unknown'][lang]
    if topic == 'condition':
        quote = (page or {}).get('condition_quote')
        if o.get('condition') == 'new' and quote:
            return FACTS['new'][lang].format(quote=_clean(quote))
        if o.get('condition') in CONDITION_WORDS:
            return FACTS['not_new'][lang].format(condition=CONDITION_WORDS[o['condition']][lang])
        return FACTS['condition_unknown'][lang]
    fig = figure(page, topic)
    name = NAMES[topic][lang]
    if fig is None:
        return FACTS['no_figure'][lang].format(name=name)
    return FACTS['figure'][lang].format(name=name.capitalize() if lang == 'en' else name, figure=fig)


def _clean(text: str) -> str:
    return re.sub(r'\s+', ' ', str(text)).replace('"', "'").strip()[:60]


def compose(lang: str, message: str, rows: list[dict], read_at: str) -> str:
    """The answer about the cards in ``rows`` (each ``{number, title, shop, offer, page}``, all re-checked in this
    turn): one line per card with the facts asked about, then which one is cheaper, lighter... when every card has a
    comparable value. A general question gets price, stock and condition."""
    lang = lang if lang in ('en', 'ar', 'arabizi') else 'en'
    asked = topics(message)
    these = THESE[lang][0 if len(rows) == 1 else 1]
    if not asked:   # the cards say it; only which one is cheaper is added
        lines = [HEAD_CARDS[lang].format(these=these, read_at=read_at)]
        line = _best('price', rows, message, lang) if len(rows) >= 2 else None
        return '\n'.join(lines + ([line] if line else []))
    lines = [HEAD[lang].format(these=these, read_at=read_at)]
    for r in rows:
        parts = [f for f in (facts(r['offer'], r.get('page'), t, lang) for t in asked) if f]
        lines.append(LINE[lang].format(number=r['number'], title=r['title'], shop=r['shop'],
                                       facts='; '.join(parts) if lang != 'ar' else '؛ '.join(parts)))
    if len(rows) >= 2:
        for t in asked:
            if t in ('stock', 'condition'):
                continue
            line = _best(t, rows, message, lang)
            if line:
                lines.append(line)
    return '\n'.join(lines)


def _best(topic: str, rows: list[dict], message: str, lang: str) -> str | None:
    high = wants_max(topic, message)
    if topic == 'price':
        values = [(_money(r['offer']), r) for r in rows]
        if any(v is None for v, _ in values):
            return None
        shown = {id(r): price_text(r['offer']) for _, r in values}
        keyed = [(v, r) for v, r in values]
    else:
        figs = [(figure(r.get('page'), topic), r) for r in rows]
        name = NAMES[topic][lang]
        if any(f is None for f, _ in figs):
            return NO_COMPARE[lang].format(name=name)
        vals = [(_value(topic, f), f, r) for f, r in figs]
        if any(v is None for v, _, _ in vals) or len({v[0] for v, _, _ in vals}) != 1:
            return NO_COMPARE[lang].format(name=name)
        shown = {id(r): f for _, f, r in vals}
        keyed = [(v[1], r) for v, _, r in vals]
    pick = max(keyed, key=lambda x: x[0]) if high else min(keyed, key=lambda x: x[0])
    if all(v == pick[0] for v, _ in keyed):
        name = NAMES[topic][lang] if topic in NAMES else {'en': 'price', 'ar': 'السعر', 'arabizi': 'se3er'}[lang]
        return SAME[lang].format(name=name, value=shown[id(pick[1])])
    key = (topic, 'max' if high else 'min')
    if key not in BEST:
        return None
    r = pick[1]
    return BEST[key][lang].format(who=f'{r["number"]}. {r["title"]}', value=shown[id(r)])
