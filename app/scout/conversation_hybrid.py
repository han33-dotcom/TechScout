"""Hybrid routing of a later typed message (#585, design revision row 1: "AI for judgment, code for simple reactions"):
the default since 3 Dec 2026 (``TECHSCOUT_CONVERSATION_TURNS`` unset or ``hybrid``), chosen by the pre-registered mixed
development conversations (`acceptance/scout/reader-583/development-mixed`).

``steps`` sends every question about shown cards to the multi-step run (``conversation_steps``), which makes a simple
question ("which is cheaper?") take 35-83 s where code answers it in about 10 s from a re-read with no model call
(``conversation_answer``). ``table`` answers every question in code, so a question code cannot answer ("is it good for
gaming?") or a message that also asks for something new ("compare the first two and find me something lighter") gets
only part of what was asked. Hybrid takes each from where it is handled fully:

- **Code answers** a message whose only job is a question about shown cards that ``conversation_answer`` fully covers
  (``code_answers``): the reader read a question about the offers (intent ``ask_offers``) and reported no change to the
  list, every card it referred to is a card of this conversation, and code's check (``covered``) finds that the message
  asks about price, stock, condition, weight, battery, screen, storage or RAM, or asks to compare, and nothing else.
- **The multi-step run** takes everything else that needs judgment, as in ``steps``: a question with a change, a
  question code cannot answer, a reaction with a new request (no spare-first refine: the run sees the spare offers as
  leads and can compare them with what the buyer reacted to), several intents in one message, a new need.
- **Code rows are unchanged**: clicks, yes and no, thanks, scope replies, code's own questions, every loosening's
  one-tap confirmation, choices, and the refines both other modes make in code (a rejection, a stricter limit, a like).

The intent, the references and the changes are the reader's (``conversation_reader``); no word list decides them here.
Only what the reader does not report, which parts of a question code can answer, is code's check on the buyer's words:
the topic patterns ``conversation_answer`` already answers by, the ordinals ``conversation_turn`` already resolves, the
titles of the cards, and a closed list of question and function words in English, Arabic and Arabizi. Any other word
left over ("gaming", "black", "better", "find", "something") means a part code cannot answer, and the run takes the
message. A miss of this check costs time (the run answers), never a claim: both paths check every claim on pages read
in the turn.
"""
from __future__ import annotations

import re

from app.scout import conversation_answer as ca
from app.scout.conversation_words import fold

HYBRID = 'hybrid'

# Asking to compare, with no topic named ("compare the first two"): code answers with price, stock and condition.
COMPARE = re.compile(r"(\bcompar\w*|\b2aren\w*|\bqaren\w*|\b2arn\w*|\bqarn\w*|قارن\w*|مقارن\w*|منقارن\w*)", re.IGNORECASE)

# The words a question about shown cards is made of besides its topic, its cards and its ordinals. Closed-class words
# only: a content word ("good", "gaming", "black", "school", "something", "find", "else", "similar") is never here.
QUESTION_WORDS = frozenset('''
which what whats s is isnt are arent was were be does doesnt do did has have had got the a an one ones it its they them
their this that these those there of on in at for by from to with and or vs versus between both each all any either two
three how much many me please pls plz can could would will you tell show still now right currently today same than
other compared more less most least bigger larger longer smaller shorter higher lower biggest largest longest smallest
shortest highest lowest big large long size life capacity gb tb inch inches hours about option options card cards number
no so then also again just ok okay too
aya ayya ayy ay ayyon ayhon ayhom shu sho shou chou chu ade adde 2ade 2adde 2adeh 2addeh adeh adesh 2adesh kam wa7ad
wa7de wa7ade wahad wahde hayda haydi hayde hay hawde hawdi hole hol heda hedi l el al w wa aw ow wala fi fiya fiha fih fiyo
b bi ma3 3al 3a men min mn la lal kif keef kifo kifa huwwe huwe hiyye hiye honne hene aktar a2al akbar as8ar asghar az8ar
atwal tnen tnein tleteh kamen kaman halla2 hala2 ba3do ba3da ya3ne iza eza 3endo 3anda 3ando bayn bein ben byetla3
btetla3 bitla3 yetla3 tetla3 meen ra2m
أي اي ايا أيا أيهن ايهن ايهم أيهم شو كم واحد وحدة الواحد هيدا هيدي هيدول هول هاد هادا هاي في فيه فيها فيهن فيو ب و أو او
ولا على عل عال من مع ل ال هو هي هني أكتر اكتر أكثر اكثر أقل اقل أكبر اكبر أصغر اصغر أطول اطول بين التنين الاتنين تنين
اتنين لسا لسه هلق بعدو بعده عندو عنده عندها بيكون بتكون منن منهن منهم بيطلع بتطلع يطلع تطلع حجم عمر سعة قياس كيف رقم
خيار وال بال فال لل
'''.split())
_PROCLITICS = ('وال', 'بال', 'فال', 'لل', 'ال', 'و', 'ب', 'ف', 'ل')
# Arabic letters only (U+0621-U+064A and U+0671-U+06D3), never its punctuation ("؟" U+061F, "،" U+060C); harakat
# (U+064B-U+0652, U+0670) are dropped before matching.
_ARABIC = f'{chr(0x621)}-{chr(0x64a)}{chr(0x671)}-{chr(0x6d3)}'
_TOKEN = re.compile(f'[a-z0-9]+|[{_ARABIC}]+')
_ARABIC_WORD = re.compile(f'[{_ARABIC}]+')
_HARAKAT = re.compile(f'[{chr(0x64b)}-{chr(0x652)}{chr(0x670)}]')


def _normal(text: str | None) -> str:
    return _HARAKAT.sub('', fold(text).casefold())


def _erase(text: str) -> str:
    """The text without the parts code understands: its topics, its ordinals ("the second", "التانية", "l tene"), its
    price words and card numbers ("the cheapest one", "الأرخص", "number 2", "رقم ٢": resolved by code to cards of the
    newest list, weakness 1 after #610) and a request to compare."""
    from app.scout.conversation_turn import (_CHEAPER, _CHEAPEST, _DEARER, _DEAREST, _FIRST_SEVERAL, _NUMBER_REF,
                                             _ORDINALS)
    for rx in [*ca._TOPIC.values(), *(p for p, _ in _ORDINALS), _FIRST_SEVERAL, _CHEAPEST, _DEAREST, _CHEAPER,
               _DEARER, _NUMBER_REF, COMPARE]:
        text = rx.sub(' ', text)
    return text


def _known(word: str, titles: set[str], numbers: set[str]) -> bool:
    if word in QUESTION_WORDS or word in titles or word in numbers:
        return True
    if _ARABIC_WORD.fullmatch(word):
        for p in _PROCLITICS:   # "والتانية", "بالسعر": an Arabic proclitic on a known word, topic or ordinal
            rest = word[len(p):]
            if word.startswith(p) and len(rest) > 1 and (_known(rest, titles, numbers) or not _erase(rest).strip()):
                return True
    return False


def covered(text: str | None, titles=(), numbers=()) -> bool:
    """True when the message asks something ``conversation_answer`` answers (a topic it states from a re-read: price,
    stock, condition, weight, battery, screen, storage, RAM; or a comparison) and nothing else. ``titles``: the titles of
    the conversation's cards (the buyer may name a card by its brand or model); ``numbers``: their card numbers."""
    t = _normal(text)
    if not (ca.topics(t) or COMPARE.search(t)):
        return False
    title_words = {w for title in titles for w in _TOKEN.findall(_normal(title))}
    nums = {str(n) for n in numbers}
    return all(_known(w, title_words, nums) for w in _TOKEN.findall(_erase(t)))


def code_answers(reading, intent: str | None, references, text: str, conversation: dict) -> bool:
    """Hybrid's choice for a question about shown cards: True when code's answer (``conversation_answer``) handles the
    whole message, False when the multi-step run should. ``reading``: the reader's ``Reading``; ``intent`` and
    ``references`` after code's own matching (a yes or no, ordinals)."""
    if reading is None or getattr(reading, 'failed', True) or intent != 'ask_offers':
        return False
    if reading.changes or reading.dropped_references:
        return False   # the message also changes the list, or names a card that is not one of this conversation's
    offers = conversation.get('offers') or {}
    if not offers or any(r not in offers for r in references or ()):
        return False
    titles = [str((e.get('offer') or {}).get('title') or '') for e in offers.values() if isinstance(e, dict)]
    numbers = [e.get('number') for e in offers.values() if isinstance(e, dict) and e.get('number') is not None]
    return covered(text, titles, numbers)
