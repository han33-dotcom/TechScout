"""The language knowledge the conversation brief's code rules use (#582): amounts, phrases, questions, negations,
hedges, other people and shops, brands, and the clear words of each looser change, in English, Arabic and Arabizi.

Kept apart from `conversation.py`, which holds the rules, so the word lists can grow without touching them. Every list
here is used one way only (review of #629, round 3):

- for a STRICTER change (a first or lower maximum, new only, a rejection, a hard need) code only checks that the
  amount or words are the buyer's; a list that misses a phrasing must never lose such a change;
- for a LOOSER change (a raise, a removal, used items, an undo, dropping a need, widening a model) a list decides
  whether the buyer said it clearly. A miss there only means Scout asks with one tap, so these lists prefer precision:
  any question, hedge, negation or other person's words make the change unclear.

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
_NUM = re.compile(r'(?<![\w.])(\d{1,3}(?:[,،٬]\d{3})+|\d+)(?:\.(\d+))?')
# A multiplier written right after a number: "1.5k", "2 alf", "٢ الف", "40 million".
_MULT = re.compile(r"\s?(?:(k)(?![a-z])|(alf|alef|elf|alaf|ألف|الف|آلاف|الاف|thousand|grand)(?!\w)|"
                   r"(million|millions|mil|malyon|malayin|malyoun|مليون|ملايين)(?!\w))", re.IGNORECASE)
# Units that make a number something other than money ("16GB", "15 inch", "65w charger"). Arabizi "w" (and) after a
# space is not watts.
_UNIT = re.compile(r"\s?(?:gb|tb|mb|inch(?:es)?|in\b|\"|hz|mah|mp|mm|cm|%|kg|g\b|years?|months?|days?|hours?|hrs?|"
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
_LBP_AFTER = re.compile(r"\s?(?:lbp\b|l\.\s?l\.?|lira\b|liras\b|lebanese\b|lera\b|ليرة|ليره|لبناني|ل\.\s?ل\.?|ل\s+ل(?!\w))",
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
        found.append(Amount(value, m.start(), end, _currency(t, m.start(), end)))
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
    if _LBP_AFTER.match(t, end):
        return 'LBP'
    if _USD_BEFORE.search(t[max(0, start - 6):start]) or _USD_AFTER.match(t, end):
        return 'USD'
    return None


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
# A negation (straight apostrophes after ``fold``).
NEG_WORD = re.compile(r"(?:\bnot\b|n't\b|\bnever\b|\bnor\b|\bno\s+way\b|\bma\b|\bmesh\b|\bmish\b|\bmsh\b|\bmush\b|"
                      r"(?<!\w)(?:ما|مش|مو|ليس|مب)(?!\w))", re.IGNORECASE)
# Negative words that do not negate what follows: "no problem, bring it back", "ما في مشكلة رجعلي ياه".
NOT_A_NEGATION = re.compile(
    r"\bno\s+(?:problem|issue|worries)\b|\b(?:do|does)n't\s+matter\b|\bdon't\s+mind\b|\bnot\s+a\s+problem\b|"
    r"\bwhy\s+not\b|\b(?:ma|mesh|mish)\s+(?:fi\s+|3ande\s+|3andi\s+)?m[aeiou]?(?:sh|ch)k[aeiou]?l[aeiou]?h?\b|"
    r"\bmafi\s+m[aeiou]?(?:sh|ch)k\w*\b|\b(?:ma|mesh)\s+(?:3ande|3andi)\s+mane3\b|"
    r"(?:ما\s+(?:في|فيه|عندي)\s+|مش\s+|لا\s+)(?:مشكل\w*|مانع)|ما\s+بيفرق\w*|ما\s+بتفرق\w*|ليش\s+لا", re.IGNORECASE)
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
    r"\b(?:another|other)\s+(?:shop|store|site|website|place|seller|offer)s?\b|"
    r"\b(?:found|saw|seen|spotted|listed|selling|sells|sold|costs?|priced|shows|showed|comes|goes\s+for|is\s+at|"
    r"on\s+sale|discount\w*|retail\w*|said|says|told|tells|thinks|suggest\w*|recommend\w*|bought|paid|used\s+to)\b|"
    r"\b(?:friend|brother|sister|cousin|dad|father|mom|mother|wife|husband|son|daughter|someone|somebody|he|she|they|"
    r"his|her|their)(?:'s)?\b|\b(?:hate|wouldn't|don't\s+want|won't)\s+to\s+(?:spend|pay)\b|"
    r"\b(?:last|previous|old|was|were)\b|"
    r"\b(?:rfi2i|rfi2e|sa7be|sa7bi|khayye|kheye|khayyi|e5te|ekhte|ukhte|bayye|baye|emme|mame|mart\w*|jawz\w*|huwe|hiye|"
    r"honne|ma7al|site|shefet|shift|l2it|le2et|la2a|la2et|ken|kenet|kenou|se3r[oa]|bi\s?se3er|3am\s+yby3\w*|byby3\w*|"
    r"2al|2alet|2alo|bi2ool|bi2oul)\b|"
    r"(?<!\w)(?:رفيقي|رفيقتي|صاحبي|خيي|أخي|اخي|اختي|أختي|بيي|ابي|أبي|امي|أمي|مرتي|جوزي|هو|هي|هني|محل|موقع|شفت|لقيت|"
    r"لقيتو|كان|كانت|كانو|بيبيع|عم\s+يبيع\S*|سعره|سعرها|بسعر|قال|قالت|قالو|بقول|اشترى|اشترت|دفع)(?!\w)",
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


def negated_before(text: str, pos: int, p0: int, words: int = 6) -> bool:
    """A negation among the last ``words`` words before ``pos`` in its phrase, after blanking negative words that do
    not negate ("no problem", "ما في مشكلة")."""
    window = ' '.join(text[p0:pos].split()[-words:])
    window = NOT_A_NEGATION.sub(' ', window)
    return bool(NEG_WORD.search(window))


# -------------------------------------------------------------------------------------------------- looser changes

# The buyer's own words raising their own maximum, right before the amount (the amount may follow a currency sign).
RAISE_OWN = re.compile(
    r"(?:\b(?:i|we)(?:'m|'d|'ll|\s+am|\s+can|\s+could|\s+would|\s+will)?\s+(?:can\s+|could\s+|now\s+|also\s+|even\s+)?"
    r"(?:be\s+)?(?:willing\s+to\s+|able\s+to\s+|ok(?:ay)?\s+to\s+|happy\s+to\s+|fine\s+to\s+)?(?:go|stretch|spend|pay|do)"
    r"(?:\s+up)?\s+(?:to|till|until)"
    r"|\b(?:raise|increase|bump|push|extend)\s+(?:it|that|my\s+budget|the\s+budget|my\s+max(?:imum)?|the\s+max(?:imum)?|"
    r"the\s+limit|my\s+limit|the\s+cap)?\s*(?:up\s+)?to"
    r"|\bmake\s+it|\bchange\s+(?:it|that|the\s+(?:budget|max(?:imum)?|limit))\s+to"
    r"|\b(?:my\s+)?new\s+(?:max(?:imum)?|budget|limit|cap)\s+(?:is\s+)?|\bmy\s+(?:max(?:imum)?|budget|limit|cap)\s+is\s+now"
    r"|\b(?:fiyy?[ie]|fini|fine|fina|fiyna|ba2der|ba2dar|bi2der|men2der|n2der|bi2dar)\s+(?:2?e?tla3|n?tla3|2?e?dfa3|"
    r"n?edfa3|ed3a|2?e?wsal)\s*(?:la|l|ta|7atta|lal)?"
    r"|\b(?:3all?[ie]\w*|zid\w*|zayy?d\w*|kabbir\w*)(?:\s+\w+){0,3}\s+(?:la|l)|\b(?:5|kh)alli(?:ha|h|ya|ye)?|\b7ott?(?:ha|o)?"
    r"|\baktar\s+shi|\bbel\s+ktir"
    r"|(?<!\w)(?:بقدر|منقدر|بنقدر|فيي|فيني|فينا|بفيني|يمكنني|أستطيع|استطيع|بستطيع)\s+(?:[أا]ن\s+)?(?:[أاإ]طلع|نطلع|"
    r"[أاإ]دفع|ندفع|[أاإ]وصل|نوصل)\s*(?:ل|لـ|لل|حتى|لحد|لغاية)?"
    r"|(?<!\w)(?:خلي|خلّي|حط|حطّ)\s+(?:ال)?(?:سقف|ميزانية|حد|ماكس)\S*\s*(?:على\s+|ل\s*)?"
    r"|(?<!\w)(?:ارفع|إرفع|زيد|زيّد|زود|علّي|علي|كبّر)\S*(?:\s+\S+){0,2}\s+(?:ل|لـ|حتى)|(?<!\w)(?:خليها|خلّيها|خليه|خلّيه|"
    r"حطها|حطّها)|(?<!\w)(?:بالكتير|أقصى\s+شي|اقصى\s+شي|اكتر\s+شي))"
    r"\s*(?:\$|usd|us\$)?\s*$", re.IGNORECASE)
# "$1200 max", "1200 tops", "1200 is my new limit", "٩٠٠ كحد أقصى".
LIMIT_TRAIL = re.compile(r"\s?(?:\$|usd|dollars?|دولار)?\s*(?:max(?:imum)?\b|tops\b|at\s+most\b|is\s+(?:my|the)\s+(?:new\s+)?"
                         r"(?:max(?:imum)?|limit|budget|cap)\b|bel\s+ktir\b|ka7ad\s+a2sa\b|(?:كحد\s+أقصى|كحد\s+اقصى|بالكتير))",
                         re.IGNORECASE)
# "Around 800", "800ish", "٨٠٠ تقريبا": an around-word directly by the amount ("thinking about $500" is not one).
AROUND_BEFORE = re.compile(r"(?<!thinking )(?<!talking )(?<!asking )(?<!know )(?<!think )(?<!worried )(?<!heard )"
                           r"(?:\baround|\babout|\bapprox\w*|\broughly|\bideally|\bclose\s+to|\bmore\s+or\s+less|"
                           r"\bgive\s+or\s+take|~|\b7awale|\b7awali|\bta2riban|\btaqriban|(?<!\w)حوالي|(?<!\w)حوالى|"
                           r"(?<!\w)تقريبا|(?<!\w)تقريباً|(?<!\w)بحدود)\s*(?:\$|usd|us\$)?\s*$", re.IGNORECASE)
AROUND_AFTER = re.compile(r"\s?(?:\$|usd|dollars?|دولار)?\s*(?:-?ish\b|or\s+so\b|ta2riban\b|taqriban\b|تقريبا|تقريباً)",
                          re.IGNORECASE)
# The buyer drops the maximum ("no budget", "price doesn't matter", "ما عاد في سقف"); never "no BIG budget".
_BIG = r"(?!\s+(?:big|large|high|huge|much|great|massive|كبيرة|كبير|عالية|عالي|كتير|كثير|ضخمة|kbire|kbir|3alye|ktir))"
REMOVE_MAX = re.compile(
    r"\b(?:no|without\s+a?|remove\s+the|drop\s+the|forget\s+(?:about\s+)?(?:the|my))\s+(?:budget|limit|max(?:imum)?|cap|"
    r"ceiling|price(?:\s+limit)?)\b" + _BIG + r"(?!\s+(?:phones?|laptops?|tablets?|monitors?|headphones?|earbuds?|options?|"
    r"ones?|models?|brands?|devices?|picks?|difference))"
    r"|\bno\s+(?:more\s+)?(?:limit|cap|ceiling)\b" + _BIG +
    r"|\b(?:budget|price)\s+(?:doesn't|does\s+not|don't)\s+matter\b|\bany\s+price\s+(?:is\s+)?(?:fine|ok|okay|works)\b|"
    r"\bprice\s+is\s+no\s+(?:object|issue|problem)\b|\bbudget\s+is\s+open\b"
    r"|\b(?:ensa|insa|ensaha)\s+(?:l\s?|el\s?)?(?:si3r|se3er|budget|7add?|sa2f)\b"
    r"|\b(?:ma\s+3ad|ma3ad|ma\s+fi|mafi|bala|bidoun|ma\s+3ande|ma\s+3andi)\s+(?:fi\s+)?(?:budget|7add?|sa2f|limit)\b" + _BIG +
    r"|\b(?:budget|el\s?si3r|el\s?se3er)\s+(?:mesh|mish|msh)\s+(?:mhem|muhim|mhim|moshkle|mushkle|mechkle)\b|"
    r"\bbudget\s+maftou7\b"
    r"|(?<!\w)(?:ما\s+عاد|ما\s+في|ما\s+عندي|بلا|بدون|بلاش)\s+(?:في\s+)?(?:سقف|ميزانية|حد)(?:\s+محدد\S*)?(?!\w)" + _BIG +
    r"|(?<!\w)(?:انسى|إنسى|انسَ)\s+(?:موضوع\s+)?(?:السعر|الميزانية|السقف)(?!\w)|(?<!\w)الميزانية\s+مفتوحة|"
    r"(?<!\w)(?:السعر|الميزانية)\s+(?:مش|غير)\s+(?:مهم\S*|مشكلة)|(?<!\w)مش\s+مهم\s+السعر", re.IGNORECASE)
# Clear words that bring a rejected offer back ("add it again", "bring the Sony back", "rajje3o", "ضيفو من جديد").
UNDO = re.compile(
    r"\b(?:back|again|restore|bring|re-?add|add|undo|include|put|changed?\s+my\s+mind|reconsider|after\s+all|"
    r"on\s+second\s+thoughts?|min\s+jdid|mn\s+jdid|kamen\s+marra|marra\s+tenye|marra\s+tenya|zid\w*|rja3\w*|rje3\w*|"
    r"rajje3\w*|raje3\w*|arje3\w*|rajj3\w*|farji\w*|7ott\w*|ghayyaret\s+ra2y\w*|ghayart\s+ra2y\w*|ballek\w*)\b|"
    r"(?<!\w)(?:رجّع\S*|رجع\S*|ارجع\S*|إرجع\S*|ضيف\S*|ضيّف\S*|زيد\S*|حط\S*|حطّ\S*|من\s+جديد|مرة\s+(?:تانية|ثانية|تنية)|"
    r"كمان\s+مرة|أعد\S*|اعد\S*|غيّرت\s+رأيي|غيرت\s+رأيي|فرجيني\S*)", re.IGNORECASE)
# Clear words that drop a hard need ("5G isn't important any more", "mesh lezem 5G", "ما عاد بدي 5G").
DROP_NEED = re.compile(
    r"\b(?:don't|do\s+not|no\s+longer|doesn't|does\s+not|not)\s+(?:really\s+)?(?:need|want|care|require|matter)\w*\b|"
    r"\b(?:isn't|is\s+not|not)\s+(?:that\s+)?(?:important|needed|necessary|required|essential|a\s+must)\b|"
    r"\b(?:is\s+)?optional\b|\bno\s+longer\s+(?:needed|necessary|required)\b|\bforget\s+(?:about\s+)?(?:the\s+)?|"
    r"\bskip\s+(?:the\s+)?|\bdrop\s+(?:the\s+)?|\bremove\s+(?:the\s+)?|\bno\s+need\s+for\b|\bwhatever\b|"
    r"\bma\s+(?:3ad\s+)?(?:baddi|badde|bade)\b|\bmesh\s+(?:lezem|lazem|darure|daroure|daroori|mhem|muhim|mhim)\b|"
    r"\bma\s+(?:3ad\s+)?(?:fi\s+da3e|lezem|lazem)\b|"
    r"(?<!\w)(?:ما\s+(?:عاد\s+)?بدي|مش\s+ضروري|مش\s+لازم|مش\s+مهم|ما\s+في\s+داعي|انسى|شيل|ما\s+عاد\s+لازم)(?!\w)", re.IGNORECASE)
# Words that widen an exact model on purpose: "just the iPhone 16", "the regular one", "l 3adi".
MODEL_OPEN = re.compile(r"\b(?:just|only|plain|regular|normal|base|standard|any|whatever|doesn't\s+matter|"
                        r"not\s+necessarily|3adi|3ade|3eade|bas)\b|(?<!\w)(?:بس|أي|اي|عادي|العادي|مش\s+شرط)(?!\w)",
                        re.IGNORECASE)
# Words that point at an offer without naming it; an undo word with an object suffix points too ("rajje3o", "رجعها").
POINTER = re.compile(r"\b(?:it|that|this|them|those|these|one|first|second|third|fourth|last|1st|2nd|3rd|4th|awwal|tene|"
                     r"tenye|talet|tlet|akhir|hayda|hayde|yeh|yeha|yehon)\b|#\d|\b\w+3(?:o|ha|on|hon)\b|"
                     r"(?<!\w)(?:هيدا|هيدي|ياه|ياها|ياهن|الأول|الاول|التاني|الثاني|التالت|الثالث|الأخير|الاخير)(?!\w)|"
                     r"(?<!\w)\S+(?:عو|عها|عهن|عوا)(?!\w)|"
                     r"(?<!\w)(?:ضيف|ضيّف|رجّع|رجع|حط|حطّ|رفضت|شلت|شيلت|زيد)(?:و|ه|ها|هن|ون|ولي|هالي|يلي)(?!\w)|"
                     r"(?<!\w)(?:اللي|يلي|الي)\s+\S+(?:تو|تها|تن|ته)(?!\w)|"
                     r"\b(?:zido|zidha|7otto|7otha|7ottha|daifo|deyfo|rje3o|rja3o|ma3o)\b", re.IGNORECASE)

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
       'يلا', 'يللا')
NO = ('no', 'nope', 'nah', 'not really', 'no no', 'no thanks', 'la', 'la2', 'la la', 'la2 la2', 'la ma baddi',
      'la2 ma baddi', 'ma baddi', 'la shukran', 'لا', 'لأ', 'لاء', 'لا لا', 'كلا', 'لا ما بدي', 'ما بدي', 'لا شكرا')
POLITE = ('please', 'thanks', 'thank you', 'shukran', 'merci', 'fine', '3ade', '3adi', 'شكرا', 'شكراً', 'عادي', 'pls',
          'plz', 'mersi', 'habibi')
