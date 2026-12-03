"""The scope gate (#515): code decides whether a request is about TechScout's five categories and which asks
it declines, before any search runs or any offer is shown.

TechScout compares phones, laptops, tablets, monitors, and headphones and earbuds from Lebanese shops, at the
shop's listed price. A request is read with fixed word lists in English, Arabic and Arabizi:

- **Out of category.** A product outside the five (a game console, a TV, a camera, a smartwatch, a printer...)
  gets a plain "not covered" reply that names the five categories, with no search and no picks. When the same
  request also names a covered product ("an iPhone 16 and a PS5"), the covered part is answered and one line
  says the rest is not covered. A console or TV named only as what a covered device is for ("a monitor for my
  PS5", "PS5 headset") is not a separate product, nor is one a covered device works with or is compatible
  with, alone or in a list of platforms ("a headset that works on both PS5 and PC", "compatible with PS5, Xbox
  and Switch", "PS5-compatible", "متوافقة مع بلايستيشن", "btemshe 3al PS5 w PC") (#522).
- **Accessories.** Cases, covers, screen protectors, chargers, cables, adapters, power banks, sleeves, straps,
  styluses, keyboards and mice are outside the five categories, the same rule shop admission and the nightly
  catalogue use (``admission.classify``). A request for an accessory ("iPhone 16 case", "charger for my
  MacBook", "كفر ايفون") gets the "not covered" reply. A device with an accessory as a separate item ("iPhone 16
  w a case") is answered for the device, with the "not covered" line for accessories. An accessory word that
  describes the device ("with charging case", "a laptop with a good keyboard") is ignored. Accessory listings
  are never shown as picks when the buyer named an accessory: the offer check rejects them.
- **Declined asks.** Delivery fees or quotes, ordering, payment and reservations are declined in one plain
  sentence written by code, and the in-scope part of the request is still answered. Delivery is declined only in
  the listed-price scope (buyer contract v2); the older delivered-total scope still researches delivery fees.

A request that names neither a covered nor an excluded product (a vague "shu a7san shasha?", a model code, a
link) is left to the agent's normal clarify, needs and exact paths. The model is not asked: these lists are the
decision, so a request outside scope costs no model call.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re

from app.scout.catalog_refresh import BRAND_WORDS, DEVICE_WORDS
from app.scout.language import ARABIZI_DIGIT_WORD

WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*|[؀-ۿ]+", re.IGNORECASE)
URL = re.compile(r'https?://\S+', re.IGNORECASE)

# Covered device words, beyond the catalogue's DEVICE_WORDS: how buyers write them in requests.
COVERED_EXTRA = frozenset('''
cellphone cellphones handset earpods pods iem iems airpod laptob labtop labtob telefon telephone tilifon talafon
telifon mobayel mobile mobiles tablet tablets tabelt ipads macbooks
sama3a sama3at samma3a samma3at sme3a sme3at smee3a sma3a sma3at
'''.split())
# Weak covered words: they also name things outside the five ("a TV screen", "Samsung TV"), so they count only
# when the request names nothing outside the five.
WEAK_COVERED = frozenset('''
screen screens shasha shashe shashet shashat display
'''.split()) | BRAND_WORDS
ARABIC_COVERED = re.compile(r'سماعات|سماعة|تابلت|[اآأ]يباد|جهاز لوحي|لابتوب|لاب توب|(?:حاسوب|كمبيوتر) محمول|'
                            r'ماك ?بوك|هاتف|هواتف|جوال|موبايل|[اآأ]يفون|سمارت ?فون|تلفون|تليفون|مونيتور|'
                            r'شاومي|سامسونج|سامسونغ|ايربودز|[اإ]يربودز')
ARABIC_WEAK_COVERED = re.compile(r'شاشة|شاشه|شاشات')

# Products outside the five, by the label the reply names. Strong: they name the product itself.
OUT_OF_CATEGORY = (
    ('consoles', re.compile(
        r'\b(?:ps\s?[345](?:\s?(?:pro|slim))?|playstation(?:\s?[345])?|play\s?station(?:\s?[345])?|xbox(?:\s?(?:series\s?[xs]|one))?|'
        r'nintendo(?:\s?switch)?|switch\s?(?:2|oled|lite)|steam\s?deck|(?:game|gaming|video\s?game)\s?consoles?|'
        r'consoles?|konsol|consolet)\b', re.IGNORECASE),
     re.compile(r'بلاي ?ستيشن|بلايستيشن|[اإ]كس ?بوكس|نينتندو|كونسول|جهاز (?:ألعاب|العاب)|اجهزة (?:ألعاب|العاب)|'
                r'أجهزة (?:ألعاب|العاب)')),
    ('tvs', re.compile(r'\b(?:smart\s?tvs?|tvs?|televisions?|talfzyon|talfizyon|televizyon|tilifizyon|televizion|'
                       r'tilfizyon|telfizyon)\b', re.IGNORECASE),
     re.compile(r'تلفزيون|تلفزيونات|تلفاز|تلفزيونا')),
    ('watches', re.compile(r'\b(?:smart\s?watch(?:es)?|apple\s?watch(?:es)?|galaxy\s?watch(?:es)?|watch\s?(?:ultra|se)|'
                           r'fitness\s?(?:bands?|trackers?)|smart\s?bands?|mi\s?band|fitbit)\b', re.IGNORECASE),
     re.compile(r'ساع[ةه] ذكي[ةه]|ساعات ذكية')),
    ('cameras', re.compile(r'\b(?:dslr|mirrorless|gopro|camcorders?|action\s?cam(?:era)?s?)\b', re.IGNORECASE), None),
    ('printers', re.compile(r'\b(?:printers?|scanners?)\b', re.IGNORECASE), re.compile(r'طابع[ةه]|طابعات')),
    ('drones', re.compile(r'\bdrones?\b', re.IGNORECASE), re.compile(r'درون|طائرة مسيرة')),
    ('routers', re.compile(r'\b(?:routers?|modems?|access\s?points?)\b', re.IGNORECASE), re.compile(r'راوتر|مودم')),
    ('desktops', re.compile(r'\b(?:desktop\s?(?:pcs?|computers?)|gaming\s?pcs?|all[-\s]?in[-\s]?one\s?pcs?|pc\s?builds?)\b',
                            re.IGNORECASE),
     re.compile(r'كمبيوتر مكتبي')),
    ('ereaders', re.compile(r'\b(?:kindle|e-?readers?)\b', re.IGNORECASE), None),
)
# Weak: they also describe a covered device ("a phone with a good camera", "laptop speakers"), so they count only
# when the request names no covered device.
WEAK_OUT_OF_CATEGORY = (
    # Home appliances (#665). Not when the request is about their noise ("block the washing machine noise").
    ('appliances', re.compile(
        r'^(?!.*\b(?:noise|noisy|sound|hum|cancel\w*|block|sawt|sot)\b).*?\b(?:washing\s?machines?|washer[- ]dryers?|clothes\s?dryers?|'
        r'dish\s?washers?|refrigerators?|fridges?|microwave\s?ovens?|microwaves|air[- ]?conditioners?|'
        r'vacuum\s?cleaners?|ghess[ae]l[ei])\b', re.IGNORECASE | re.DOTALL),
     re.compile(r'^(?!.*(?:صوت|ضجيج|ضوضاء)).*?(?<!\w)(?:ال)?(?:غسالة|غسالات|براد|برادات|ثلاجة|ثلاجات|مكيف هواء|ميكروويف|جلاية)(?!\w)',
                re.DOTALL)),
    ('cameras', re.compile(r'\b(?:cameras?|kamera|camera)\b', re.IGNORECASE), re.compile(r'كاميرا|كاميرات')),
    ('watches', re.compile(r'\b(?:(?:a|an|the|new|smart)\s+watch|watches)\b', re.IGNORECASE), None),
    ('speakers', re.compile(r'\b(?:speakers?|soundbars?|sound\s?bars?)\b', re.IGNORECASE), re.compile(r'سبيكر|مكبر صوت')),
    # A graphics card is also a laptop's part ("a laptop with an RTX graphics card"): on 3 Dec 2026 that request got
    # the notice that TechScout doesn't cover desktop computers and PC parts (#665). Alone, it is still a PC part.
    ('desktops', re.compile(r'\b(?:desktops?|pcs?|graphics?\s?cards?|gpus?)\b', re.IGNORECASE),
     re.compile(r'كمبيوتر|كرت شاشة|كرت شاشه')),
)
GRAPHICS_CARD_AR = re.compile(r'كرت شاشة|كرت شاشه')
ACCESSORY = (
    re.compile(r'\b(?:screen\s?protectors?|tempered\s?glass|power\s?banks?|powerbanks?|cases?|covers?|chargers?|'
               r'charging\s?(?:cables?|bricks?|adapters?|pads?|stands?|docks?)|cables?|adapters?|sleeves?|skins?|'
               r'straps?|stylus(?:es)?|apple\s?pencil|pencil|keyboards?|mouse|mice|docks?|hubs?|kfer|kafar|kfar|'
               r'sha7en|shahen|sha7inet|kabel|kable|kabl)\b', re.IGNORECASE),
    re.compile(r'كفر|جراب|غطاء|شاحن|شواحن|كابل|كيبل|لاصق(?: حماية)?|حماية شاشة|باور ?بانك|قلم|ستاند|كيبورد|ماوس'))
# "charging case" is part of earbuds; the accessory word is then not an accessory.
CHARGING_CASE = re.compile(r'\bcharging\s?cases?\b|\bwireless\s?charging\b|\bfast\s?charging\b', re.IGNORECASE)

# Words between a device and an accessory that keep them one phrase ("iPhone 16 Pro Max case").
MODEL_WORD = re.compile(r'^(?:\d+[a-z]*|[a-z]+\d+[a-z0-9]*|pro|max|plus|ultra|mini|air|se|fe|lite|neo|edge|fold|flip|'
                        r'gb|tb|inch|in|new|my|the|a|an|el|l|[0-9]+gb|[0-9]+tb)$', re.IGNORECASE)
# Words before an excluded product or accessory that make it a separate item ("and a PS5", "w case", "و كفر").
SEPARATE = frozenset('and + plus also w wa w2 kamen kaman aw or و او أو وكمان كمان'.split())
# Words before an excluded product that make it what a covered device is for, not a separate item.
FOR_WORDS = frozenset('for la lal lel 3a 3al compatible with ma3 mae ل لل لـ مع على'.split())
# Compatibility wording before or after a console that a covered device works with (#522): "compatible with
# PS5", "supports Xbox", "PS5-compatible", "متوافقة مع", "بتدعم". "with", "مع", "على", "3al" are in FOR_WORDS.
COMPAT_WORDS = frozenset('''
compatible compatibility supports support supporting supported ready certified friendly
mutawafe2 mitwefe2 metwefe2 mitwafe2 btida3em bteda3em btedaam bte2bal
متوافق متوافقة متوافقه يدعم تدعم بيدعم بتدعم يتوافق تتوافق
'''.split())
# "on" before a console counts only after a verb of use: "works on PS5", "plays on Xbox".
ON_WORDS = frozenset('on onto'.split())
COMPAT_VERBS = frozenset('''
work works working worked run runs running play plays playing use used using usable game gaming connects connect
'''.split())
# Words that describe the covered device after a console: "PS5-compatible wireless headset".
DESCRIBING = frozenset('wireless wired gaming bluetooth cheap good best budget new lasilki لاسلكي لاسلكية'.split())
# Words that join a list of platforms ("PS5 and PC", "PS5, Xbox w Switch"). Commas and slashes are not words.
JOINERS = frozenset('and or w wa aw both either plus و او أو'.split())
# Platforms a covered device may work with, listed beside a console: other consoles and computers.
PLATFORM_WORDS = frozenset('''
pc pcs mac macs macos windows ios android linux playstation xbox series x s one nintendo switch oled lite steam
deck console consoles slim pro 2 3 4 5 computer computers kompyuter
بلايستيشن بلاي ستيشن اكس بوكس إكس نينتندو سويتش كمبيوتر الكمبيوتر بيسي ماك ويندوز
'''.split())
PLATFORM_PATTERNS = (re.compile(r'ps\d(?:-?(?:pro|slim))?|playstation\d|xbox\w*|switch\d|pc-?\w*'),)
# Words skipped when looking next to a product: "for my PS5", "case for the iPhone".
FILLER = frozenset('my a an the el l some this that your ta3i taba3i tabaa3i'.split())
# Words before an accessory that make it part of the device ("with a good keyboard", "comes with a charger").
WITH_WORDS = frozenset('with ma3 mae fi includes including incl comes has مع فيه فيها'.split())

# Asks TechScout declines (AGENTS.md: checkout, payment, reservations, delivery quotes are out of scope).
DECLINED = (
    ('delivery', re.compile(
        r"\b(?:deliver(?:y|ies|ed|ing|s)?|shipping|ship(?:ped|s)?\s+(?:it\s+)?to|shipment|tawsil|tawseel|tawsel|"
        r"twsil|twasil|twasel|twassol|wasselle|wassille|wassilli|wasslo|wassilo|waslo|wasloula|btewsal|byewsal|"
        r"btewsol|byewsol|btwassel|bitwassel|btwasslo|bitwasslo|betwasslo|bewasslo|bitwassilo|btwasselo|"
        r"daliveri|delevery|delivary|dilivery)\b", re.IGNORECASE),
     re.compile(r'توصيل|التوصيل|ديليفري|دليفري|بتوصلو|رسوم الشحن|تكلفة الشحن|كلفة الشحن|أجرة الشحن|'
                r'اجرة الشحن|الشحن إلى|الشحن الى|شحن إلى|شحن الى|سعر الشحن')),
    ('ordering', re.compile(
        r"\b(?:(?:order|buy|purchase)\s+(?:it|this|one|them|that)?\s*for\s+me|place\s+(?:an?\s+|the\s+|my\s+)?orders?|"
        r"(?:can|could|will)\s+you\s+(?:order|buy|purchase)|checkout|"
        r"(?:make|submit)\s+(?:an?\s+|the\s+)?order|otlobli|otloblo|otlobla|tlobli|tlebli|tlobleh|ishtirili|ishtereli|"
        r"eshtereli|eshtirili|ishtarili|eshtaraleh|ishtareeli|eshtariyle)\b", re.IGNORECASE),
     re.compile(r'اطلب(?:ه|ها)? لي|اطلبلي|اطلبو لي|اشتري(?:ه|ها)? لي|اشتريلي|اشتريلو|اعمل(?:لي)? طلب|قدم طلب')),
    ('payment', re.compile(
        r"\b(?:pay\s+(?:by|with|via|using|in)\s+(?!(?:usd|dollars?|lbp|lira)\b)\w+|payments?|installments?|instalments?|"
        r"cash\s+on\s+delivery|cod|credit\s+card|debit\s+card|(?:can|how\s+(?:can|do))\s+i\s+pay|ta2sit|taksit|"
        r"ta2seet|(?:edfa3|bedfa3|dfa3|daf3|dafe3|badfa3|nedfa3)\s+(?:cash|card|bel\s?\w+|online|whish|omt|"
        r"3and\s+el\s+\w+|kif|keef))\b", re.IGNORECASE),
     # A bare "pay" word is often a budget ("I don't want to pay more than $80"): only payment methods count.
     re.compile(r'طريقة الدفع|طرق الدفع|الدفع عند الاستلام|تقسيط|بالتقسيط|بطاقة ائتمان|'
                r'(?:الدفع|ادفع|أدفع|بدفع) (?:كاش|نقدا|نقداً|بالبطاقة|اونلاين|أونلاين|بالتقسيط)|كيف (?:ادفع|أدفع)')),
    ('reservation', re.compile(
        r"\b(?:reserv(?:e|ed|ing|ation|ations)|hold\s+(?:it|one|this|them)\s+for\s+me|put\s+(?:it|one)\s+aside|"
        r"ehjezli|i7jezli|7jezli|hjezli|e7jezli|i7jizli|7ajez|7ajz|hajz|7ejz|e7jez)\b", re.IGNORECASE),
     re.compile(r'احجز|إحجز|احجزلي|حجز|احجزها|احجزه')),
)
# "I can pay up to $500": a budget, not a payment ask.
BUDGET_PAY = re.compile(r'\b(?:pay|spend)\s+(?:up\s+to|under|around|about|max|at\s+most|less\s+than|\$|usd|\d)', re.IGNORECASE)
# A model code or part number ("S25", "MLY33", "WH-1000XM5"): the request names a product the lists may not know.
MODEL_CODE = re.compile(r'\b(?=[a-z-]*\d)(?=[0-9-]*[a-z])[a-z0-9-]{3,}\b', re.IGNORECASE)

CATEGORIES_LINE = 'phones, laptops, tablets, monitors, and headphones and earbuds'


@dataclass
class Scope:
    """What code decided about a request: products outside the five it names, asks it declines, and whether it
    names a covered product."""
    excluded: list[str] = field(default_factory=list)   # labels: consoles, tvs, accessories, ...
    declined: list[str] = field(default_factory=list)   # delivery, ordering, payment, reservation
    covered: bool = False
    product: bool = False      # names something product-like (covered, excluded, a model code or a link)

    @property
    def answer_now(self) -> bool:
        """Reply without searching: everything named is outside the five, or the request is only a declined ask."""
        return bool(self.excluded) and not self.covered or bool(self.declined) and not self.product

    @property
    def in_scope(self) -> bool:
        return not self.excluded and not self.declined

    def public(self) -> dict:
        return dict(excluded=list(self.excluded), declined=list(self.declined), covered=self.covered,
                    answer_now=self.answer_now)


def _spans(pattern, text: str) -> list[tuple[int, int]]:
    return [m.span() for m in pattern.finditer(text)] if pattern is not None else []


def _blank(text: str, spans) -> str:
    for a, b in spans:
        text = text[:a] + ' ' * (b - a) + text[b:]
    return text


def _words_before(text: str, start: int, n: int = 3) -> list[str]:
    return [w.lower() for w in WORD.findall(text[:start])][-n:]


def _words_after(text: str, end: int, n: int = 2) -> list[str]:
    return [w.lower() for w in WORD.findall(text[end:])][:n]


def _is_covered_word(word: str, weak: bool) -> bool:
    w = word.lower()
    if w in DEVICE_WORDS or w in COVERED_EXTRA:
        return True
    if ARABIC_COVERED.fullmatch(w) or ARABIC_COVERED.search(w):
        return True
    return weak and (w in WEAK_COVERED or bool(ARABIC_WEAK_COVERED.search(w)))


def _covered(text: str, weak: bool) -> bool:
    if ARABIC_COVERED.search(text) or weak and ARABIC_WEAK_COVERED.search(text):
        return True
    return any(_is_covered_word(w, weak) for w in WORD.findall(text))


def _platform(word: str) -> bool:
    return word in PLATFORM_WORDS or any(p.fullmatch(word) for p in PLATFORM_PATTERNS)


def _qualifier(text: str, start: int, end: int) -> bool:
    """An excluded product named only as what a covered device is for or works with: "monitor for PS5", "PS5
    headset", "a headset that works on both PS5 and PC", "headset compatible with PS5, Xbox and Switch",
    "PS5 and PC headset", "سماعة متوافقة مع بلايستيشن", "sama3a btemshe 3al PS5" (#522)."""
    # Back over the other platforms of a list ("PS5 and PC", "PS5, Xbox w Switch") to the word before the list.
    raw = _words_before(text, start, 2)
    separate = len(raw) == 2 and raw[0] in JOINERS and raw[1] in ('a', 'an', 'some')   # "and an Xbox"
    before = [w for w in _words_before(text, start, 12) if w not in FILLER]
    while not separate and before and (before[-1] in JOINERS or _platform(before[-1])):
        before.pop()
    if before and _covered(_blank(text, [(start, end)]), True):
        last = before[-1]
        if last in FOR_WORDS or last in COMPAT_WORDS:
            return True
        if last in ON_WORDS and len(before) > 1 and before[-2] in COMPAT_VERBS:
            return True     # "works on PS5", "plays on Xbox"
    # Forward over compatibility words and a list of platforms to a covered device: "PS5-compatible headset",
    # "PS5 and PC headset". A joiner continues only into another platform, so "PS5 and iPhone" stays two items.
    after = _words_after(text, end, 8)
    i = 0
    while i < len(after):
        w = after[i]
        if w in COMPAT_WORDS or w in DESCRIBING or _platform(w):
            i += 1
        elif w in JOINERS and i + 1 < len(after) and _platform(after[i + 1]):
            i += 2
        else:
            break
    return i < len(after) and _is_covered_word(after[i], False)


def _accessory_kind(text: str, start: int, end: int) -> str:
    """'spec' (describes the device), 'separate' (a second item) or 'request' (the product asked for)."""
    before = _words_before(text, start, 4)
    if any(w in WITH_WORDS for w in before[-3:]):
        return 'spec'
    if before and (before[-1] in SEPARATE or len(before) > 1 and before[-2] in SEPARATE and
                   before[-1] in ('a', 'an', 'the', 'el', 'l', 'some')):
        return 'separate'
    if before and before[-1] in ('for', 'la', 'lal', 'lel', 'ل', 'لل'):
        return 'request'
    # "case for iPhone 16", "كفر ايفون": the accessory comes first and a device follows.
    tail = [w for w in _words_after(text, end, 4) if w not in FILLER and w not in ('for', 'la', 'lal', 'lel', 'to')]
    if tail and _is_covered_word(tail[0], False):
        return 'request'
    # "iPhone 16 Pro Max case": walk back over model words to a device word.
    for w in reversed(before):
        if _is_covered_word(w, False):
            return 'request'
        if not MODEL_WORD.match(w):
            break
    return 'spec' if _covered(text, False) else 'request'


def classify(text: str | None, *, listed: bool = True) -> Scope:
    """Code's decision on one request. ``listed``: the listed-price scope, where delivery quotes are declined."""
    raw = text or ''
    has_link = bool(URL.search(raw))
    body = URL.sub(' ', raw)
    scope = Scope()
    # Accessories first, so "screen protector" never reads as a screen.
    acc_spans = []
    exempt = _spans(CHARGING_CASE, body)
    acc_text = _blank(body, exempt)
    for pattern in ACCESSORY:
        for a, b in _spans(pattern, acc_text):
            acc_spans.append((a, b))
    strong = []
    for label, latin, arabic in OUT_OF_CATEGORY:
        for a, b in _spans(latin, body) + _spans(arabic, body):
            strong.append((label, a, b))
    rest = _blank(body, [(a, b) for _, a, b in strong] + acc_spans)
    covered_strong = _covered(rest, False)
    real = [(label, a, b) for label, a, b in strong if not _qualifier(body, a, b)]
    excluded: list[str] = []
    for label, _, _ in real:
        if label not in excluded:
            excluded.append(label)
    accessory = None
    for a, b in acc_spans:
        kind = _accessory_kind(body, a, b)
        if kind == 'request':
            accessory = 'request'
            break
        if kind == 'separate':
            accessory = 'separate'
    if accessory:
        excluded.append('accessories')
    # An accessory asked for as the product ("iPhone 16 case") is not a request for the device it fits.
    # The Arabic for a graphics card holds the word for a screen: alone it is not a request for a monitor.
    weak_rest = _blank(rest, _spans(GRAPHICS_CARD_AR, rest))
    covered = accessory != 'request' and (covered_strong or not real and _covered(weak_rest, True))
    if not covered:
        for label, latin, arabic in WEAK_OUT_OF_CATEGORY:
            if (_spans(latin, rest) or _spans(arabic, rest)) and label not in excluded:
                excluded.append(label)
    scope.excluded = excluded
    scope.covered = covered or has_link and not excluded
    model_code = bool(MODEL_CODE.search(ARABIZI_DIGIT_WORD.sub(' ', body)))   # "S25", not Arabizi "3a"
    scope.product = scope.covered or bool(excluded) or has_link or model_code
    pay_text = BUDGET_PAY.sub(' ', body)
    for label, latin, arabic in DECLINED:
        if label == 'delivery' and not listed:
            continue
        src = pay_text if label == 'payment' else body
        if _spans(latin, src) or _spans(arabic, src):
            scope.declined.append(label)
    return scope


# ---- the lines code writes --------------------------------------------------------------------------------
LABELS = {
    'consoles': {'en': 'game consoles', 'ar': 'أجهزة الألعاب', 'arabizi': 'el consoles (PlayStation, Xbox...)'},
    'tvs': {'en': 'TVs', 'ar': 'التلفزيونات', 'arabizi': 'el TVs'},
    'watches': {'en': 'smartwatches', 'ar': 'الساعات الذكية', 'arabizi': 'el smart watches'},
    'cameras': {'en': 'cameras', 'ar': 'الكاميرات', 'arabizi': 'el cameras'},
    'printers': {'en': 'printers', 'ar': 'الطابعات', 'arabizi': 'el printers'},
    'drones': {'en': 'drones', 'ar': 'الدرون', 'arabizi': 'el drones'},
    'routers': {'en': 'routers and modems', 'ar': 'الراوترات', 'arabizi': 'el routers'},
    'desktops': {'en': 'desktop computers and PC parts', 'ar': 'أجهزة الكمبيوتر المكتبية وقطعها',
                 'arabizi': 'el desktop PCs w 2ita3on'},
    'appliances': {'en': 'home appliances', 'ar': 'الأجهزة المنزلية', 'arabizi': 'el appliances taba3 el bet'},
    'ereaders': {'en': 'e-readers', 'ar': 'أجهزة القراءة الإلكترونية', 'arabizi': 'el e-readers'},
    'speakers': {'en': 'speakers', 'ar': 'مكبرات الصوت', 'arabizi': 'el speakers'},
    'accessories': {'en': 'accessories (cases, chargers, cables and the like)',
                    'ar': 'الإكسسوارات (الأغطية والشواحن والكابلات وما شابه)',
                    'arabizi': 'el accessories (cover, charger, cable w hek)'},
}
DECLINE_PARTS = {
    'delivery': {'en': 'quote delivery fees', 'ar': 'أسعار التوصيل', 'arabizi': 'as3ar el delivery'},
    'ordering': {'en': 'place orders', 'ar': 'الطلب نيابةً عنك', 'arabizi': 'orders 3anak'},
    'payment': {'en': 'handle payment', 'ar': 'الدفع', 'arabizi': 'el daf3'},
    'reservation': {'en': 'reserve items', 'ar': 'حجز المنتجات', 'arabizi': '7ajz'},
}
TEXT = {
    'not_covered': {
        'en': "TechScout doesn't cover {items}. It compares " + CATEGORIES_LINE + ' from Lebanese shops.',
        'ar': 'لا يغطي TechScout {items}. يقارن TechScout الهواتف واللابتوبات والأجهزة اللوحية والشاشات والسماعات '
              'من متاجر لبنانية.',
        'arabizi': 'TechScout ma bighatte {items}. Bi2aren bas telefonet, laptops, tablets, monitors, w headphones '
                   'w earbuds men mahallet b Lebnen.',
    },
    'not_covered_part': {
        'en': "TechScout doesn't cover {items}, so only the rest of your request is answered. It covers "
              + CATEGORIES_LINE + '.',
        'ar': 'لا يغطي TechScout {items}، لذلك تمت الإجابة عن باقي طلبك فقط. يغطي TechScout الهواتف واللابتوبات '
              'والأجهزة اللوحية والشاشات والسماعات.',
        'arabizi': 'TechScout ma bighatte {items}, fa jawabt bas 3al ba2i men talabak. Bighatte telefonet, laptops, '
                   'tablets, monitors, w headphones w earbuds.',
    },
    'declined': {
        'en': "TechScout doesn't {actions}: it compares the shops' listed prices, and you buy on the shop's own site.",
        'ar': 'لا يقدّم TechScout {actions}: هو يقارن الأسعار المعلنة في المتاجر، والشراء يتم على موقع المتجر نفسه.',
        'arabizi': "TechScout ma bya3mel {actions}: bi2aren el as3ar l ma3rouda bel mahallet bas, w btechtere 3a "
                   "site el mahal nafso.",
    },
    'ask_product': {
        'en': 'Tell me which phone, laptop, tablet, monitor or headphones you want, and I will compare listed prices.',
        'ar': 'أخبرني أي هاتف أو لابتوب أو جهاز لوحي أو شاشة أو سماعات تريد، وسأقارن الأسعار المعلنة.',
        'arabizi': 'Khabberne aya telefon, laptop, tablet, monitor aw headphones baddak, w ba2arenlak el as3ar.',
    },
}
JOIN = {'en': (', ', ' or '), 'ar': ('، ', ' أو '), 'arabizi': (', ', ' aw ')}


def _join(parts: list[str], lang: str) -> str:
    sep, last = JOIN.get(lang, JOIN['en'])
    return parts[0] if len(parts) == 1 else sep.join(parts[:-1]) + last + parts[-1]


def _lang(lang: str) -> str:
    return lang if lang in ('en', 'ar', 'arabizi') else 'en'


def not_covered_line(scope: Scope, lang: str = 'en', *, partial: bool = False) -> str:
    if not scope.excluded:
        return ''
    lang = _lang(lang)
    items = _join([LABELS[x][lang] for x in scope.excluded], lang)
    return TEXT['not_covered_part' if partial else 'not_covered'][lang].format(items=items)


def declined_line(scope: Scope, lang: str = 'en') -> str:
    """One plain sentence declining every out-of-scope ask in the request."""
    if not scope.declined:
        return ''
    lang = _lang(lang)
    return TEXT['declined'][lang].format(actions=_join([DECLINE_PARTS[x][lang] for x in scope.declined], lang))


def reply(scope: Scope, lang: str = 'en') -> str:
    """The whole answer for a request code answers without searching."""
    lang = _lang(lang)
    lines = [x for x in (not_covered_line(scope, lang), declined_line(scope, lang)) if x]
    if not scope.excluded:
        lines.append(TEXT['ask_product'][lang])
    return '\n'.join(lines)


def notes(scope: Scope, lang: str = 'en') -> str:
    """The lines added to an answered request: what was left out and what is declined."""
    return '\n'.join(x for x in (not_covered_line(scope, lang, partial=True), declined_line(scope, lang)) if x)


def model_note(scope: Scope) -> str:
    """Told to the model with a partly covered request, so it does not search what code will not show."""
    parts = []
    if scope.excluded:
        parts.append('Not covered, do not search or propose: ' + ', '.join(LABELS[x]['en'] for x in scope.excluded) + '.')
    if scope.declined:
        parts.append('Declined by code (do not research or mention): ' + ', '.join(scope.declined) + '.')
    return ' '.join(parts)


def offer_outside(title: str, scope: Scope) -> str | None:
    """Why a checked offer's listing is outside the five categories, or None. A listing that names an excluded
    product (a console, a TV...) and no covered device is outside; an accessory listing is outside when the
    buyer named an accessory (the admission rule: ``admission.classify``)."""
    text = title or ''
    rest = text
    for label, latin, arabic in OUT_OF_CATEGORY:
        spans = _spans(latin, text) + _spans(arabic, text)
        if spans:
            rest = _blank(rest, spans)
            if not _covered(rest, False):
                return f'outside TechScout categories ({LABELS[label]["en"]})'
    if 'accessories' in scope.excluded:
        from app.scout.admission import classify as listing_category
        category, vetoed = listing_category(text)
        if vetoed:
            return 'outside TechScout categories (an accessory)'
    return None


def reject_outside(offers: list, scope: Scope) -> list[str]:
    """Move checked offers whose listing is outside the five categories to the rejected tier, in place, and
    say which. A rejected offer is never a pick, an option or a stock note."""
    from app.scout.verify import TIER_ORDER
    out = []
    for o in offers:
        if o.tier == 'rejected':
            continue
        why = offer_outside(o.title, scope)
        if why:
            o.tier = 'rejected'
            o.complete = False
            o.downgrades.append(why)
            out.append(f'{o.shop}: {o.title[:60]} ({why})')
    if out:
        offers.sort(key=lambda o: TIER_ORDER.get(o.tier, 9))
    return out
