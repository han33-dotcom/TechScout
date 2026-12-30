"""The buyer's language: English, Arabic, or Arabizi (Lebanese Arabic in Latin letters), from their own words."""
from __future__ import annotations

import re
import unicodedata

ARABIC_LETTER = re.compile(r'[؀-ۿ]')
# A digit inside a Latin word stands for an Arabic letter in Arabizi (3 = ع, 2 = ء, 7 = ح, 5 = خ): "ha2o", "3a".
# Product codes are not Arabizi: "5G", "M3", "S24", "2TB", "5GHz", "3rd", "PS5" never count.
ARABIZI_DIGIT_WORD = re.compile(
    r'\b[a-z]+[2357][a-z]+\b'                       # se3er, a7san, ha2o
    r'|\b[a-z]{2,}[2357]\b(?<!ps5)'                 # la2, wa2 (not one-letter chip names such as M3)
    r'|\b[2357](?!(?:gb|tb|mb|ghz|hz|mp|mm|th|nd|rd|st|pin|way|ds)\b)[a-z]{2,}\b',   # 3al, 7ada, 2adesh
    re.IGNORECASE)
ARABIZI_WORDS = {
    'baddi', 'badde', 'bade', 'bedde', 'adesh', 'adde', 'addeh', 'addesh', 'shu', 'chou', 'shou', 'jdid', 'jdide',
    'jdide', 'kif', 'keef', 'hek', 'hayda', 'hayde', 'fi', 'fe', 'ma', 'mish', 'mesh', 'kteer', 'ktir', 'mni7',
    'w', 'aw', 'la', 'ya', 'yalla', 'se3er', 'sa3er', 'si3er',
    'mosta3mal', 'mesta3mal', 'ma3', 'men', 'mn', 'ana', 'enta', 'inta', 'hiye', 'huwe', 'bas', 'kamen',
}
LINK = re.compile(r'https?://\S+', re.IGNORECASE)
ENGLISH_HINTS = {'the', 'and', 'with', 'for', 'what', 'how', 'much', 'price', 'need', 'want', 'is', 'are', 'new',
                 'find', 'me', 'compare', 'cheapest', 'which', 'under', 'around', 'up', 'to'}


def detect(text: str | None) -> str:
    """'ar' for Arabic script, 'arabizi' for Lebanese Arabic in Latin letters, else 'en'. Links are not words: a
    pasted product address ("…/galaxy-a55-5g-8gb") never decides the language (#368)."""
    text = LINK.sub(' ', text or '')
    letters = [c for c in text if c.isalpha()]
    if letters and sum(1 for c in letters if ARABIC_LETTER.match(c)) * 2 >= len(letters):
        return 'ar'
    words = re.findall(r'[a-z0-9]+', text.lower())
    if not words:
        return 'en'
    arabizi = sum(1 for w in words if w in ARABIZI_WORDS) + 2 * len(ARABIZI_DIGIT_WORD.findall(text))
    english = sum(1 for w in words if w in ENGLISH_HINTS)
    return 'arabizi' if arabizi >= 2 and arabizi > english else 'en'


LANGUAGES = ('en', 'ar', 'arabizi')
# Words that make a short Latin-letter message clearly English (a short unclear reply keeps the language).
ENGLISH_CLEAR = ENGLISH_HINTS | {'i', 'you', 'it', 'this', 'that', 'one', 'not', 'please', 'show', 'like', 'take', 'first',
                                 'second', 'third', 'last', 'other', 'others', 'more', 'less', 'cheaper', 'lighter',
                                 'yes', 'no', 'thanks', 'any', 'but', 'my', 'can', 'do', 'does', 'have', 'go'}
# Common Lebanese Arabizi words the shared detector does not list. Used only for the conversation's language, so the
# evaluated first search keeps today's detector.
ARABIZI_MORE = {'lal', 'lel', 'bel', 'bil', 'el', 'l', 'shi', 'shwe', 'shway', 'shwaye', 'ktir', 'kteer', 'tayeb', 'iza',
                'eza', 'wala', 'aw', 'khalli', 'khalliha', 'baddo', 'badda', 'baddna', 'abel', 'hala2', 'hayk',
                'mazbout', 'mnih', 'tene', 'tenye', 'awwal', 'akhir', 'ahsan', 'arkhas', 'akhaf', 'eh', 'la2'}
# Arabic words that make a message Arabic even when it names a model in Latin letters ("بدي iPhone 15 Pro").
ARABIC_WORD = re.compile(r'(?<!\w)(?:بدي|بدّي|ما|شو|في|عندي|بس|مش|لا|هل|اذا|إذا|تحت|لحد|دور|جيب|اعطيني|عطيني|بدنا|'
                         r'ميزانيتي|ابحث|أبحث|عن|شي|واحد|وحدة|منيح|احسن|أحسن)(?!\w)')
_EASTERN = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')
_PUNCT_FOLD = str.maketrans({'’': "'", '‘': "'", 'ʼ': "'", '`': "'", '´': "'", '“': '"', '”': '"', 'ـ': None,
                             '٫': '.'})


def fold(text: str | None) -> str:
    """NFKC, Western digits, straight apostrophes and quotes (iPhone and Mac keyboards type ’), no tatweel."""
    return unicodedata.normalize('NFKC', text or '').translate(_EASTERN).translate(_PUNCT_FOLD)


def carry_language(previous: str | None, message: str) -> str:
    """The conversation's language after this message.

    Arabic letters select Arabic, also when a model is named in Latin letters ("بدي iPhone 15 Pro"); clear Arabizi or
    clear English switches; a short unclear reply ("eh", "el tene", "khalliha 600$") keeps the language the
    conversation already had."""
    message = message if isinstance(message, str) else ''
    found = detect(message)
    arabic_words = [w for w in re.findall(r'[\u0600-\u06FF]{2,}', fold(message))]
    if found == 'ar' or ARABIC_WORD.search(fold(message)) or len(arabic_words) >= 1:
        return 'ar'
    if found == 'arabizi':
        return found
    words = re.findall(r'[a-z0-9]+', LINK.sub(' ', message.lower()))
    arabizi = (sum(w in ARABIZI_WORDS or w in ARABIZI_MORE for w in words)
               + len(ARABIZI_DIGIT_WORD.findall(LINK.sub(' ', message))))
    english = sum(w in ENGLISH_CLEAR for w in words)
    if (arabizi >= 2 and arabizi > english) or (arabizi >= 1 and english == 0 and len(words) >= 2):
        return 'arabizi'   # "baddi laptop": one clear Arabizi word and no English one
    if previous not in LANGUAGES or (english >= 2 and english > arabizi):
        return 'en'
    return previous
