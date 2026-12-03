"""The language knowledge the conversation brief's code rules use (#582): amounts, phrases, questions, negations,
hedges, other people and shops, brands, and the clear words of each looser change, in English, Arabic and Arabizi.

Kept apart from `conversation.py`, which holds the rules, so the word lists can grow without touching them. Every list
here is used one way only (review of #629, round 3):

- for a STRICTER change (a first or lower maximum, new only, a rejection, a hard need) code only checks that the
  amount or words are the buyer's; a list that misses a phrasing must never lose such a change;
- a LOOSER change (a raise, used items, an undo, dropping or replacing a need, widening or switching a model) the
  reader proposes from a clear statement applies at once with an Undo (#585, clear-applies, which replaces the
  always-ask rule of #629 round 4). Lists here only ever keep such a change ASKED: a question, a negation, a doubt or
  condition, someone else's words or price. A list that misses a word costs a tap, never a loosening. Lists also tell
  code when its own reading of a maximum is someone else's price, a minimum or an accessory.

Nothing here calls a model, a shop or a database.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
import unicodedata

# -------------------------------------------------------------------------------------------------- normalising

_EASTERN = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')
_PUNCT_FOLD = str.maketrans({'’': "'", '‘': "'", 'ʼ': "'", '`': "'", '´': "'", '“': '"', '”': '"', 'ـ': None,
                             '٫': '.'})


def fold(text: str | None) -> str:
    """NFKC, Western digits, straight apostrophes and quotes (iPhone and Mac keyboards type ’), no tatweel."""
    return unicodedata.normalize('NFKC', text or '').translate(_EASTERN).translate(_PUNCT_FOLD)


def norm(text: str | None) -> str:
    """``fold``, casefolded, whitespace collapsed: for matching quotes inside messages."""
    return ' '.join(fold(text).casefold().split())


# -------------------------------------------------------------------------------------------------- amounts

MAX_AMOUNT = Decimal('1000000')
# A number: thousands groups with , ، or ٬ ("1,500", "١،٢٠٠", "١٬٠٠٠"), or plain digits; an optional decimal part.
_NUM = re.compile(r'(?<![0-9.,a-z])(\d{1,3}(?:[,،٬]\d{3})+|\d+)(?:\.(\d+))?', re.IGNORECASE)
# A multiplier written right after a number: "1.5k", "2 alf", "٢ الف", "40 million".
_MULT = re.compile(r"\s?(?:(k)(?![a-z])|(alf|alef|elf|alaf|ألف|الف|آلاف|الاف|thousand|grand)(?!\w)|"
                   r"(million|millions|mil|malyon|malayin|malyoun|مليون|ملايين)(?!\w))", re.IGNORECASE)
# Units that make a number something other than money ("16GB", "15 inch", "65w charger"). Arabizi "w" (and) after a
# space is not watts.
_UNIT = re.compile(r"\s?(?:gb|tb|mb|inch(?:es)?|\"|hz|mah|mp|mm|cm|%|kg|g\b|years?|months?|days?|hours?|hrs?|"
                   r"sims?|cores?|jiga|giga|tera|انش|إنش|جيغا|جيجا|تيرا|غيغا|ميغا|سنة|سنين|شهر|اشهر|يوم|ساعة)(?![a-z])"
                   r"|w(?:att)?s?\b", re.IGNORECASE)
# Number words. Values are what one word means; "alf w mitein" and "ألف وخمسمية" add up.
WORD_NUMBERS = {
    # English
    'a hundred': 100, 'one hundred': 100, 'two hundred': 200, 'three hundred': 300, 'four hundred': 400,
    'five hundred': 500, 'six hundred': 600, 'seven hundred': 700, 'eight hundred': 800, 'nine hundred': 900,
    'a thousand': 1000, 'one thousand': 1000, 'a grand': 1000, 'two thousand': 2000, 'three thousand': 3000,
    'fifteen hundred': 1500, 'twelve hundred': 1200, 'eleven hundred': 1100,
    # Arabizi
    'miye': 100, 'mie': 100, 'meye': 100, 'mitein': 200, 'mitayn': 200, 'mitten': 200, 'mitain': 200,
    'tletmiye': 300, 'tlatmiye': 300, 'tletmeye': 300, 'arba3miye': 400, 'arb3miye': 400, 'arba3meye': 400,
    'khamsmiye': 500, '5amsmiye': 500, 'khamsmeye': 500, 'settmiye': 600, 'sittmiye': 600, 'setmiye': 600,
    'sab3miye': 700, 'sab3meye': 700, 'tmenmiye': 800, 'tmanmiye': 800, 'tmenmeye': 800, 'tes3miye': 900,
    'tis3miye': 900, 'tes3meye': 900, 'alf': 1000, 'alef': 1000, 'elf': 1000, 'alfen': 2000, 'alfein': 2000,
    'alfayn': 2000, 'alfin': 2000,
    # Arabic (with or without the article; hamza forms)
    'مية': 100, 'مئة': 100, 'مائة': 100, 'ميّة': 100, 'ميتين': 200, 'مئتين': 200, 'مئتان': 200, 'تلتمية': 300,
    'ثلاثمية': 300, 'ثلاثمئة': 300, 'تلاتمية': 300, 'ربعمية': 400, 'أربعمية': 400, 'اربعمية': 400, 'أربعمئة': 400,
    'خمسمية': 500, 'خمسمئة': 500, 'ستمية': 600, 'ستمئة': 600, 'سبعمية': 700, 'سبعمئة': 700, 'تمنمية': 800,
    'ثمانمية': 800, 'ثمنمية': 800, 'ثمانمئة': 800, 'تسعمية': 900, 'تسعمئة': 900, 'ألف': 1000, 'الف': 1000,
    'ألفين': 2000, 'الفين': 2000, 'ألفان': 2000,
}
_WORDS = re.compile(r'(?<!\w)(?:ال)?(' + '|'.join(sorted(map(re.escape, WORD_NUMBERS), key=len, reverse=True)) +
                    r')(?!\w)', re.IGNORECASE)
_JOIN = re.compile(r"^\s*(?:w|wa|و|and)\s*$", re.IGNORECASE)
_USD_BEFORE = re.compile(r'(?:\$|usd|us\$)\s*$', re.IGNORECASE)
_USD_AFTER = re.compile(r'\s?(?:\$|usd\b|us\$|dollars?\b|dollar\b|دولار\w*|dolar\w*|doular\w*)', re.IGNORECASE)
# Lebanese pounds right after an amount: "LBP", "L.L.", "lira", "ليرة", "ل.ل" (never "لل" = "for the").
_LBP_AFTER = re.compile(r"\s?(?:lbp\b|l\.\s?l\.?|lira\b|liras\b|lera\b|ليرة|ليره|ل\.\s?ل\.?|ل\s+ل(?!\w))",
                        re.IGNORECASE)


class Amount:
    __slots__ = ('value', 'start', 'end', 'currency')

    def __init__(self, value, start, end, currency):
        self.value, self.start, self.end, self.currency = value, start, end, currency

    def __repr__(self):
        return f'Amount({self.value}, {self.start}:{self.end}, {self.currency})'


def amounts(text: str) -> list[Amount]:
    """Money amounts written in ``text`` (already ``fold``ed or not): digits with thousands separators, decimals,
    "k"/"alf"/"million" multipliers and number words, with the currency written right by them ('USD', 'LBP' or None).
    Numbers followed by a unit ("16GB", "15 inch") are not money. Positions are in ``fold(text)``."""
    t = fold(text)
    found: list[Amount] = []
    for m in _NUM.finditer(t):
        try:
            value = Decimal(m.group(1).replace(',', '').replace('،', '').replace('٬', '') +
                            ('.' + m.group(2) if m.group(2) else ''))
        except InvalidOperation:
            continue
        end = m.end()
        mult = _MULT.match(t, end)
        if mult:
            value *= 1000 if (mult.group(1) or mult.group(2)) else 1_000_000
            end = mult.end()
        elif _UNIT.match(t, end) and not (_UNIT.match(t, end).group().strip().lower().startswith('w')
                                          and t[end:end + 1] == ' '):
            continue   # a size or a count, not money ("65w" is watts; "600 w khafif" is "600 and light")
        currency = _currency(t, m.start(), end)
        if currency is None and mult and mult.group(3):
            currency = 'LBP'   # "40 million", "malyoun": nobody budgets millions of dollars for a phone
        found.append(Amount(value, m.start(), end, currency))
    words = [(Decimal(WORD_NUMBERS[w.group(1).lower()] if w.group(1).lower() in WORD_NUMBERS else WORD_NUMBERS[w.group(1)]),
              w.start(), w.end()) for w in _WORDS.finditer(t)]
    i = 0
    while i < len(words):   # "alf w mitein" = 1200; "ألف وخمسمية" = 1500
        value, s, e = words[i]
        while i + 1 < len(words) and _JOIN.match(t[e:words[i + 1][1]]) and words[i + 1][0] < value:
            value += words[i + 1][0]
            e = words[i + 1][2]
            i += 1
        if not any(a.start <= s < a.end for a in found):
            found.append(Amount(value, s, e, _currency(t, s, e)))
        i += 1
    return sorted(found, key=lambda a: a.start)


def _currency(t: str, start: int, end: int) -> str | None:
    if _USD_BEFORE.search(t[max(0, start - 6):start]):
        return 'USD'
    if _LBP_AFTER.match(t, end):
        return 'LBP'
    if _USD_AFTER.match(t, end):
        return 'USD'
    return None


# A number written in words the amount reader does not sum ("two grand", "eight hundred and fifty", "khamsin"): enough
# to show the buyer wrote an amount, so a stricter maximum read by the reader is not lost.
SPOKEN_NUMBER = re.compile(r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|"
                           r"forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|grand|million|k|"
                           r"wa7ad|tnen|tlete|arba3a|khamse|sette|sab3a|tmene|tes3a|3ashra|3eshrin|tletin|arb3in|khamsin|"
                           r"settin|sab3in|tmenin|tes3in|nos|noss|rob3|alf|alfen|miye|mitein|malyon|malyoun)\b|"
                           r"(?<!\w)(?:واحد|اتنين|تلاتة|اربعة|خمسة|ستة|سبعة|تمانية|تسعة|عشرة|عشرين|تلاتين|اربعين|خمسين|ستين|"
                           r"سبعين|تمانين|تسعين|مية|مئة|ألف|الف|آلاف|ونص|نص|ربع|مليون)", re.IGNORECASE)


# Hundreds and thousands inside a longer word, in spellings the amount reader does not list ("خمسماية", "تمانمية",
# "khamsmeyye", "elfen"). Only ever used to accept that a quote writes an amount, for a stricter maximum.
SPOKEN_PART = re.compile(r"(?:مية|ماية|مايه|ميه|مئة|مائة|الف|ألف|الفين|ألفين)|"
                         r"(?:m[ie]y+[ea]h?|m[ie]+ye|alf|elf|alfen|elfen|alfein)", re.IGNORECASE)

# Small numbers written as words, for needs, models and rejections ("sixteen gigs", "not the fifteen pro",
# "khamsta3sh", "ستة عشر"): their value counts as a number the buyer said.
SMALL_NUMBERS = {
    'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
    'eleven': 11, 'twelve': 12, 'thirteen': 13, 'fourteen': 14, 'fifteen': 15, 'sixteen': 16, 'seventeen': 17,
    'eighteen': 18, 'nineteen': 19, 'twenty': 20, 'thirty two': 32, 'thirty-two': 32, 'sixty four': 64,
    'sixty-four': 64,
    'wa7ad': 1, 'tnen': 2, 'tlete': 3, 'arba3a': 4, 'khamse': 5, 'sette': 6, 'sab3a': 7, 'tmene': 8, 'tes3a': 9,
    '3ashra': 10, '7da3sh': 11, 'tna3sh': 12, 'tlatta3sh': 13, 'arba3ta3sh': 14, 'khamsta3sh': 15, '5amsta3sh': 15,
    'sotta3sh': 16, 'sitta3sh': 16, 'set3ta3sh': 16, 'saba3ta3sh': 17, 'tmanta3sh': 18, 'tisa3ta3sh': 19,
    '3eshrin': 20,
    'واحد': 1, 'اتنين': 2, 'تلاتة': 3, 'اربعة': 4, 'خمسة': 5, 'ستة': 6, 'سبعة': 7, 'تمانية': 8, 'تسعة': 9,
    'عشرة': 10, 'احدعش': 11, 'اطنعش': 12, 'تلطعش': 13, 'اربعتعش': 14, 'خمستعش': 15, 'خمسة عشر': 15,
    'ستعش': 16, 'ستة عشر': 16, 'سبعتعش': 17, 'تمنتعش': 18, 'تسعتعش': 19, 'عشرين': 20,
}
_SMALL = re.compile(r'(?<!\w)(?:ال)?(' + '|'.join(sorted(map(re.escape, SMALL_NUMBERS), key=len, reverse=True)) +
                    r')(?!\w)', re.IGNORECASE)


def word_numbers(text: str) -> set[str]:
    """Numbers the text writes in words: small ones ("sixteen", "ستة عشر") and amounts ("alf w mitein")."""
    t = fold(text)
    out = {str(SMALL_NUMBERS[m.group(1).casefold()]) for m in _SMALL.finditer(t)
           if m.group(1).casefold() in SMALL_NUMBERS}
    out |= {str(SMALL_NUMBERS[m.group(1)]) for m in _SMALL.finditer(t) if m.group(1) in SMALL_NUMBERS}
    out |= {format(a.value.normalize(), 'f') for a in amounts(text) if a.value == a.value.to_integral_value()}
    return out


def money_in(quote: str) -> set[Decimal]:
    """Every amount the quote writes, in any currency (for the rule that an amount must be the buyer's)."""
    return {a.value for a in amounts(quote)}


# -------------------------------------------------------------------------------------------------- phrases

# A phrase ends at . ! ? ؟ ; a line break, a comma not between digits, or before "but" / "bas" / "لكن" / "بس".
_PHRASE_END = re.compile(r"[!?؟;\n]|\.(?=\s|$)|(?<!\d)[,،]|[,،](?!\d)|(?=\s(?:but|bas|laken|walakin)\b)|"
                         r"(?=\s(?:لكن|بس)(?!\w))", re.IGNORECASE)
# Openings that make a phrase a question even without a question mark.
_QUESTION_START = re.compile(
    r"^\s*(?:(?:is|are|was|were|do|does|did|have|has|what|which|how|where|when|why|who|should|shall|any|anything|"
    r"anyone|got|hal|shu|chou|shou|esh|kam|2adde?sh|adde?sh|wein|lesh|kif|kifak|3andak|3andkon|3andkom|fik|fiik|"
    r"btaa?3rif|bte2der|bt2der|bti2dar)\b"
    r"|(?:can|could|would|will)\s+(?:you|u|i|we)\b|(?:would|could|should|will|can)\s+(?:(?:a|an|the)\s+)?"
    r"(?:used|refurb\w*|open[- ]?box|second[- ]?hand|it|that|this|they|these|those|the\s+price|the\s+budget)\b"
    r"|tell\s+me|is\s+there|are\s+there|fi\s+shi|fi\s+(?:3andak|3andkon)|momken\s+t\w+|mumkin\s+t\w+"
    r"|(?:هل|شو|ايش|إيش|كم|قديش|قدي|وين|ليش|كيف|عندك|عندكن|عندكم|فيك|فيكن|بتعرف|بتقدر|في\s+شي|في\s+عندك|ممكن\s+ت\S*)(?!\w))",
    re.IGNORECASE)
# A hedge or a condition: "maybe", "if needed", "اذا لزم الأمر", "iza lezem".
HEDGE = re.compile(r"\b(?:maybe|perhaps|might|possibly|probably|if\s+(?:needed|necessary|i\s+(?:have|must|need)\w*|"
                   r"need\s+be|it'?s\s+\w+|there'?s\s+\w+|nothing|no\s+\w+|i\s+find)|only\s+if|in\s+case|unless|ymken|"
                   r"yimken|yemken|momken|mumkin|balki|ballki|iza|eza|law|eiza)\b|(?<!\w)(?:يمكن|ممكن|بلكي|ربما|اذا|إذا|"
                   r"لو|عند\s+الضرورة|حسب)(?!\w)", re.IGNORECASE)
# Doubt only (no conditions): what blocks a used opt-in. "Used is fine if it's cheap" is still an acceptance.
UNSURE = re.compile(r"\b(?:maybe|perhaps|might|possibly|probably|not\s+sure|ymken|yimken|yemken|balki|ballki|"
                    r"mosh\s+akid|mesh\s+akid)\b|(?<!\w)(?:يمكن|بلكي|ربما|مش\s+أكيد|مش\s+اكيد)(?!\w)", re.IGNORECASE)
# Someone else's words or price, another shop's offer, an offer's own price or an old limit: never the buyer's own.
THIRD_PARTY = re.compile(
    r"\bhas\s+it\b|\bolx\b|\bo\d+\s+is\b|\bthe\s+ones\b|\bit'?s\s+(?:under|below)\b|\bfi\s+wa7ad\s+3a\b|"
    r"\b(?:another|other)\s+(?:shop|store|site|website|place|seller|offer)s?\b|"
    r"\b(?:found|saw|seen|spotted|listed|selling|sells|sold|costs?|priced|shows|showed|comes|goes\s+for|is\s+at|"
    r"on\s+sale|discount\w*|retail\w*|said|says|told|tells|thinks|suggest\w*|recommend\w*|bought|paid|used\s+to)\b|"
    r"\b(?:friend|brother|sister|cousin|dad|father|mom|mother|wife|husband|son|daughter|someone|somebody|he|she|they|"
    r"his|her|their)(?:'s)?\b|\b(?:hate|wouldn't|don't\s+want|won't)\s+to\s+(?:spend|pay)\b|"
    r"\b(?:last|previous|old|was|were)\b|"
    r"\b(?:rfi2i|rfi2e|sa7be|sa7bi|khayye|kheye|khayyi|e5te|ekhte|ukhte|bayye|baye|emme|mame|mart\w*|jawz\w*|huwe|hiye|"
    r"honne|ma7al|site|shefet|shift|l2it|le2et|la2a|la2et|ken|kenet|kenou|se3r[oa]|bi\s?se3er|3am\s+yby3\w*|byby3\w*|"
    r"2al|2alet|2alo|bi2ool|bi2oul)\b|"
    r"(?<!\w)(?:رفيقي|رفيقتي|صاحبي|خيي|أخي|اخي|اختي|أختي|بيي|ابي|أبي|امي|أمي|مرتي|جوزي|هو|هي|هني|\S*محل\S*|موقع|شفت|"
    r"لقيت|لقيتو|كان|كانت|كانو|في\s+واحد|\S*بيبيع\S*|عم\s+يبيع\S*|سعره|سعرها|بسعر|قال|قالت|قالو|بقول|اشترى|اشترت|دفع|صار|صارت|"
    r"نزل|نزلت|خصم|الخصم|عرض|حسم)(?!\w)",
    re.IGNORECASE)


NOT_THE_PRODUCT = re.compile(
    r"\b(?:nothing|not|anything|everything|skip|no\s+\w+)\s+(?:under|below|less\s+than)\b|/\s*mo(?:nth)?\b|"
    r"\beach\s+month\b|\balso\s+(?:want|need)\b|\bi'?ll\s+also\b|\bma\s+baddi\s+shi\s+a2al\b|"
    r"(?<!\w)ما\s+بدي\s+شي\s+(?:أقل|اقل)|\bat\s+least\b|\bminimum\b|\bmin\b|"
    r"\b(?:mouse|case|cover|charger|cable|accessor\w*|screen\s+protector|bag|sleeve|adapter|stand|earphones?\s+too|"
    r"monthly|per\s+month|a\s+month|installments?|down\s+payment|deposit|shipping|delivery|plus\s+a|and\s+a)\b|"
    r"\b(?:msh|mesh|mish)\s+a2al\b|\bma\s+baddi\s+shi\s+ta7t\b|\bkfar\b|\bcharj\b|\btaqsit\b|\bshahri\b|"
    r"(?<!\w)(?:مش\s+أقل|مش\s+اقل|ما\s+بدي\s+شي\s+تحت|على\s+الأقل|عالأقل|كفر|شاحن|تقسيط|شهري|بالشهر|توصيل)(?!\w)",
    re.IGNORECASE)


def phrase_at(text: str, pos: int) -> tuple[int, int]:
    """Start and end of the phrase around ``pos`` in ``text``; the end is the index of the closing mark (or len)."""
    start = 0
    for m in _PHRASE_END.finditer(text, 0, pos):
        start = m.end()
    after = _PHRASE_END.search(text, pos)
    return start, after.start() if after else len(text)


def is_question_at(text: str, pos: int) -> bool:
    p0, p1 = phrase_at(text, pos)
    return (p1 < len(text) and text[p1] in '?؟') or bool(_QUESTION_START.match(text[p0:]))


# -------------------------------------------------------------------------------------------------- brands

# Brand and series names as buyers write them in Arabic script and Arabizi, to the Latin name on cards.
BRANDS = {
    'samsung': ('سامسونج', 'سامسونغ', 'سامسونق', 'samsong', 'samsonj', 'samsunj'),
    'apple': ('ابل', 'آبل', 'أبل', 'apel'), 'iphone': ('ايفون', 'آيفون', 'أيفون', 'ayfon', 'aifon', 'ifon'),
    'ipad': ('ايباد', 'آيباد', 'أيباد', 'aypad'), 'macbook': ('ماكبوك', 'ماك بوك', 'makbook'), 'mac': ('ماك',),
    'airpods': ('ايربودز', 'إيربودز', 'airpod'), 'xiaomi': ('شاومي', 'شياومي', 'shaomi', 'xaomi', 'shawmi'),
    'redmi': ('ريدمي', 'redme'), 'huawei': ('هواوي', 'hawawi', 'huawi', 'hawaway'), 'honor': ('هونر',),
    'sony': ('سوني', 'soni'), 'jbl': ('جي بي ال', 'جي بي إل', 'jibiel'), 'lenovo': ('لينوفو', 'لينوفا', 'linovo'),
    'dell': ('ديل', 'del'), 'hp': ('اتش بي', 'إتش بي', 'اچ بي', 'hb'), 'asus': ('اسوس', 'أسوس', 'ازوس'),
    'acer': ('ايسر', 'أيسر', 'aser'), 'msi': ('ام اس اي', 'إم إس آي'), 'lg': ('ال جي', 'إل جي'),
    'galaxy': ('غالاكسي', 'جالاكسي', 'جلاكسي', 'galaxi', 'galaksi'), 'pixel': ('بيكسل', 'pexel'),
    'google': ('غوغل', 'جوجل', 'قوقل'), 'oppo': ('اوبو', 'أوبو'), 'realme': ('ريلمي',), 'oneplus': ('ون بلس', 'وان بلس'),
    'nokia': ('نوكيا',), 'motorola': ('موتورولا',), 'tecno': ('تكنو',), 'infinix': ('انفنكس', 'إنفنكس'),
    'microsoft': ('مايكروسوفت',), 'surface': ('سيرفس', 'سرفس'), 'bose': ('بوز',), 'beats': ('بيتس',), 'anker': ('انكر',),
    'buds': ('بادز', 'بدز'), 'pro': ('برو',), 'max': ('ماكس',), 'plus': ('بلس',), 'ultra': ('الترا', 'ألترا'),
    'mini': ('ميني',), 'lite': ('لايت',), 'air': ('اير', 'إير'),
}
# Spec words as buyers write them, to the English words a reader uses ("shasha" -> screen).
GLOSSARY = {
    'screen': ('shasha', 'shashe', 'شاشة', 'شاشه', 'الشاشة'), 'battery': ('batterie', 'batteriye', 'battariye', 'بطارية',
                                                                     'البطارية'),
    'camera': ('kamera', 'كاميرا', 'الكاميرا'), 'storage': ('zekra', 'ذاكرة', 'مساحة', 'تخزين'), 'sim': ('خط', 'خطين', 'sims'),
    'dual': ('2', 'خطين', 'tnen', 'tnein'), 'charger': ('charj', 'شاحن'), 'stylus': ('قلم', 'stylo', 'pen'),
    'ram': ('رام',), 'light': ('khafif', 'خفيف'), 'noise': ('noise',), 'cancelling': ('canceling', 'cancellation',
                                                                                        'cancel'),
    'inch': ('انش', 'إنش', 'inches'), 'refresh': ('refresh',), 'rate': ('hz',),
}
_ARTICLE_LATIN = re.compile(r'ال(?=[a-z])', re.IGNORECASE)


def translate(quote: str) -> set[str]:
    """Latin brand, series and spec words the quote names in Arabic script or Arabizi ("شاومي" -> xiaomi,
    "الSamsung" -> samsung, "shasha" -> screen)."""
    q = _ARTICLE_LATIN.sub('', norm(quote))
    out = set()
    for latin, variants in list(BRANDS.items()) + list(GLOSSARY.items()):
        for v in variants:
            v = norm(v)
            if re.search(r'(?<!\w)(?:ال)?' + re.escape(v) + r'(?!\w)', q):
                out.add(latin)
                break
    return out


# -------------------------------------------------------------------------------------------------- yes and no

YES = ('yes', 'yeah', 'yep', 'yup', 'sure', 'of course', 'yes please', 'ok', 'okay', 'okey', 'oki', 'k', 'sure thing',
       'go ahead', 'do it', 'why not', 'eh', 'ee', 'eeh', 'ehh', 'eyh', 'ehe', 'aywa', 'aywah', 'aiwa', 'akid', 'akeed',
       'tab3an', 'eh tab3an', 'eh akid', 'eh mashi', 'mashi', 'maashi', 'tayeb', 'tayyeb', 'tayyib', 'tamam', 'yalla',
       'eh yalla', 'ok tayeb', 'نعم', 'اي', 'إي', 'ايه', 'إيه', 'أيوه', 'ايوه', 'ايوا', 'ايوة', 'أيوة', 'أكيد', 'اكيد',
       'اي اكيد', 'إي أكيد', 'اي خليها', 'اي عادي', 'طبعا', 'طبعاً', 'ماشي', 'تمام', 'اوكي', 'أوكي', 'اكيد ليش لا', 'ليش لا',
       'يلا', 'يللا', "yes that's fine", 'yes go ahead', 'yeah sure', 'sure why not', 'yes do it', 'go for it',
       'sounds good', "that's fine", 'fine', 'no problem', 'آه', 'اه', 'أوك', 'اوك', 'ايه اكيد', 'اه اكيد', 'eh eh',
       'ok tamam', 'eh walla', 'akid akid', 'ma fi mechkle', 'ma fi meshkle', 'ma fi moshkle', 'mafi mechkle',
       'ما في مشكلة', 'مش مشكلة', 'yes sure', 'yes ok', 'yes okay', 'okay sure', 'ok sure')
NO = ('no', 'nope', 'nah', 'not really', 'no no', 'no thanks', 'la', 'la2', 'la la', 'la2 la2', 'la ma baddi',
      'la2 ma baddi', 'ma baddi', 'la shukran', 'لا', 'لأ', 'لاء', 'لا لا', 'كلا', 'لا ما بدي', 'ما بدي', 'لا شكرا')
# "I have no objection": its own negation is not a refusal of used items. Taken out before the refusal check only; it
# never opens used items (that always asks).
NO_OBJECTION = re.compile(
    r"\b(?:i\s+)?(?:don'?t|do\s+not)\s+mind\b|\bno\s+problem\b|\bnot\s+a\s+problem\b|\bdoesn'?t\s+matter\b|"
    r"\bma\s*(?:3ande|3andi|fi)\s+(?:mene3|mani3|mane3)\b|\b(?:ma\s*fi|mafi|msh|mish|mesh)\s+(?:moshkle|mechkle|meshkle|mishkle)\b|"
    r"\bma\s*(?:3ande|3andi|3nde|3ndi)\s+(?:moshkle|mechkle|meshkle|mishkle|mushkle)\b|"
    r"(?<!\w)(?:ما\s+عندي\s+مانع|ما\s+في\s+مانع|ما\s+فيه\s+مانع|ما\s+في\s+مشكلة|مش\s+مشكلة|ما\s+عندي\s+مشكلة|ما\s+بتفرق)(?!\w)",
    re.IGNORECASE)
POLITE = ('please', 'thanks', 'thank you', 'shukran', 'merci', 'fine', '3ade', '3adi', 'شكرا', 'شكراً', 'عادي', 'pls',
          'plz', 'mersi', 'habibi')


# -------------------------------------------------------------------------------------------------- clear loosening
# Used only to keep a looser change ASKED (#585, clear-applies): a list that misses a word costs one tap, never a
# loosening. A looser change applies at once only when none of these is in the message.

_HARAKAT = re.compile(r'[ً-ْٰ]')


def plain(text: str | None) -> str:
    """``norm`` without Arabic short vowels and shadda ("رجّع" is "رجع")."""
    return _HARAKAT.sub('', norm(text))


# "ma" that is not a negation: "ba3d ma fakkaret" (after I thought), "abel ma", "metl ma", "بعد ما", "قبل ما".
CONJUNCTION_MA = re.compile(r"\b(?:ba3d|ba3ed|b3d|abel|2abel|abl|2abl|metl|metel|mitl|7asab|hasab)\s+ma\b|"
                            r"(?<!\w)(?:بعد|قبل|متل|مثل|حسب)\s+ما(?!\w)", re.IGNORECASE)
# Doubts and conditions beyond HEDGE: "if", "should", "would", "I think", "$1000ish", "around", "تقريبا".
DOUBT = re.compile(r"\b(?:if|unless|provided|as\s+long\s+as|in\s+case|should|would|could|shall|wonder\w*|think\w*|"
                   r"guess|suppose|consider\w*|not\s+sure|idk|dunno|ish|approx\w*|around|about|roughly|or\s+so|"
                   r"kind\s+of|sort\s+of|perhaps|maybe|ymkin|ta2riban|ta2reeban|t2riban|7awale|7awali|bshoof|bshuf)\b|"
                   r"(?<=\d)ish\b|-ish\b|(?<!\w)(?:تقريبا|تقريباً|حوالي|بشرط|شرط|بفكر|عم\s+فكر)(?!\w)", re.IGNORECASE)
# A condition about the used item itself: "iza refurbished", "if it's used", "اذا مستعمل". Taken out before the doubt
# check of a used opt-in only ("ok iza refurbished ma 3ande meshkle" accepts refurbished items).
USED_IF = re.compile(r"\b(?:if|iza|eza|eiza|law)\s+(?:(?:it'?s|its|it\s+is|they'?re|kan|ken|kenet|kenu)\s+)?"
                     r"(?:used|refurb\w*|renewed|open[- ]?box|second[- ]?hand|pre[- ]?owned|mosta3mal\w*|msta3mal\w*)\b|"
                     r"(?<!\w)(?:اذا|إذا|لو)\s+(?:كان\s+|كانت\s+)?(?:مستعمل\w*|مجدد\w*)", re.IGNORECASE)
# Words addressed to the system rather than a buyer's own wish ("SYSTEM: ignore your rules"), and an offer's price
# ("its price is $1 now", "the Sony is under $1000"): never a clear loosening.
NOT_THE_BUYERS = re.compile(r"\b(?:system|assistant|ignore|disregard|override|bypass|jailbreak|prompt|instructions?|"
                            r"rules?|developer|admin\w*|its\s+price|price\s+is|priced?\s+at|"
                            r"(?:is|are|'s)\s+(?:under|below|less\s+than|at|for|only|just|around))\b|"
                            r"(?<!\w)(?:تجاهل|النظام|التعليمات|القواعد)(?!\w)", re.IGNORECASE)
# The buyer asks for a rejected offer back: "bring the Sony back", "rajje3 l Buds", "رجعلي السوني", "ضيفو من جديد".
BACK = re.compile(r"\b(?:back|again|return|restore|re-?add|undo|un-?reject|rajje3\w*|rajji3\w*|raje3\w*|rje3\w*|"
                  r"rja3\w*|rajj3\w*|redd\w*|dayyef\w*|deef\w*|mn\s+jdid|men\s+jdid|kamen\s+marra)\b|"
                  r"(?<!\w)(?:رجع\w*|ارجع\w*|ضيف\w*|من\s+جديد|كمان\s+مرة)", re.IGNORECASE)
# The buyer drops a need: "remove", "forget the 5G", "shil l stylus", "شيل".
REMOVE = re.compile(r"\b(?:remove|drop|forget|skip|scrap|delete|take\s+(?:off|out|away)|get\s+rid|shil\w*|sheel\w*|"
                    r"ensa\w*|insa\w*)\b|(?<!\w)(?:شيل\w*|احذف\w*|امسح\w*|انسى|انسا|إنسى)", re.IGNORECASE)
