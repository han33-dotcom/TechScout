"""The buyer's list ("brief") in a Scout conversation, and the code rules that guard it (#582).

Design: `docs/conversation-design.md`, section 2 and the 2 Dec evening revision. The brief is what the buyer has
asked for so far: product, uses, a hard maximum, a target price, new or used, needs, preferences, order, and their
reactions to offers. Every field keeps the turn and the buyer's exact words that set it.

The reader (a model call, #585) only *proposes* changes, each with a quote from the buyer's message, in the format of
the reader test (#583, `eval/reader_583.py`). Code in this module decides whether a change counts:

- the quote must be in this buyer message, and every number in the value must be in the quote;
- **a stricter change applies at once**: a first or lower maximum, new only, a rejection, a new hard need. It is shown
  as a removable chip, so a misreading costs the buyer one click;
- a looser change applies only when the buyer says it clearly ("I can go to $1200", "used is fine", "add the Sony
  again"); otherwise Scout asks. "Around" is a target and never sets or removes a maximum;
- a maximum in LBP is never converted: Scout asks for USD;
- used items open only on the buyer's explicit acceptance (`verify.used_said`) or "yes" to a used question asked just
  before; a refusal or "only new" closes them at once, whatever the reader proposes;
- "yes" and "no" count only as answers to the one pending question, matched by code against a fixed list;
- if code reads a maximum the reader missed, or a different one, the stricter one holds and Scout asks.

Scout's own words never enter the brief. Nothing here calls a model, a shop or a database. Money is Decimal text; an
unknown amount is None, never zero.
"""
from __future__ import annotations

import copy
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

from app.scout import scope as scope_gate
from app.scout.language import ARABIZI_DIGIT_WORD, ARABIZI_WORDS, ENGLISH_HINTS, LINK, detect
from app.scout.order import ORDERS, requested_order
from app.scout.verify import (BUDGET_LEAD, BUDGET_TRAIL, BUDGET_WORDS, _ARABIC_DOLLAR, _EASTERN_DIGITS,
                              currency_amounts, hard_budget, used_said)

SUBJECTS = ('phone', 'laptop', 'tablet', 'monitor', 'headphones', 'earbuds')
CONDITIONS = ('new_only', 'used_ok')
REJECT_SCOPES = ('listing', 'model', 'brand')
LANGUAGES = ('en', 'ar', 'arabizi')
# Questions Scout may have pending. Used and maximum questions are written by code; a soft question may be worded by
# the model but a "yes" to it can change only a preference or a use. ``reference`` and ``clarify`` are open.
QUESTION_KINDS = ('use', 'budget', 'budget_usd', 'used', 'raise_max', 'remove_max', 'check_max', 'soft', 'clarify',
                  'reference')
# The pending question's name in the design's list shape (API section 8, the reader test) -> its kind here.
LIST_QUESTIONS = {'condition': 'used', 'used': 'used', 'budget': 'budget', 'max_usd': 'check_max',
                  'raise_max': 'raise_max', 'check_max': 'check_max', 'remove_max': 'remove_max',
                  'currency': 'budget_usd', 'use': 'use', 'reference': 'reference', 'soft': 'soft',
                  'clarify': 'clarify'}
# The reader's fields and operations: the format of the reader test (#583), plus ``order`` and removals.
OPS = {'subject': {'set'}, 'exact_model': {'set'}, 'use': {'add', 'remove'}, 'max_usd': {'set'},
       'target_usd': {'set'}, 'condition': {'set'}, 'requirements': {'add', 'replace', 'remove'},
       'preferences': {'add', 'remove'}, 'rejected': {'add', 'remove'}, 'liked': {'add', 'remove'},
       'chosen': {'set'}, 'order': {'set'}}
MAX_QUOTE = 300
MAX_ITEM = 120
MAX_ITEMS = 12
OFFER_ID = re.compile(r'^o[1-9]\d{0,3}$')
QUESTION_ID = re.compile(r'^q[1-9]\d{0,3}$')

# "Around $800", "7awale 800$", "حوالي 800": a target, not a maximum.
AROUND = re.compile(r'\b(?:around|about|approx\w*|roughly|ish|ideally|give or take|more or less|close to|7awale|'
                    r'7awali|ta2riban|taqriban)\b|~|(?:حوالي|حوالى|تقريبا|تقريباً)(?!\w)', re.IGNORECASE)
# A raise or a change of the maximum stated in this turn: "can go to $1200", "make it 600", "khalliha 600$".
RAISE = re.compile(r"\b(?:raise|increase|stretch|extend|bump|push|higher|more|go(?:ing)?\s+(?:up\s+)?to|up\s+to|"
                   r"as\s+high\s+as|make\s+it|change\s+it\s+to|instead|new\s+(?:max|budget|limit|cap)|"
                   r"(?:limit|cap|ceiling|budget|max(?:imum)?)\s+(?:is\s+now|to|at)|"
                   r"etla3|tla3|zid|zeed|zayy?d\w*|a3la|3all?[ie]\w*|kabbir\w*|khalli(?:ha|h|ya)?|7otta|7ot|"
                   r"l\s?7add?|sa2f|s2af)\b|(?:ارفع|إرفع|زيد|زيّد|زود|كبّر|كبر|علّي|علي|خليها|خلّيها|أعلى|اعلى|لحد|سقف)(?!\w)",
                   re.IGNORECASE)
# The buyer drops the maximum: "no budget", "price doesn't matter", "ma fi budget", "السعر مش مهم".
REMOVE_MAX = re.compile(r"\b(?:no|without\s+a?|remove\s+the|drop\s+the|forget\s+(?:about\s+)?the)\s+(?:budget|limit|"
                        r"max(?:imum)?|cap|ceiling|price(?:\s+limit)?)\b(?!\s+(?:phones?|laptops?|tablets?|monitors?|"
                        r"headphones?|earbuds?|options?|ones?|models?|brands?|devices?|picks?))|\bno\s+(?:more\s+)?(?:limit|cap|ceiling)\b|"
                        r"\b(?:ensa|insa|ensaha)\s+(?:l\s?|el\s?)?(?:si3r|se3er|budget|7add?|sa2f)\b|"
                        r"\b(?:ma\s+3ad|ma3ad)\s+(?:fi\s+)?(?:budget|7add?|sa2f|limit)\b|"
                        r"(?:ما\s+عاد|ما\s+في|بلا|بدون|بلاش)\s+(?:في\s+)?(?:سقف|ميزانية|حد)(?!\w)|"
                        r"(?:انسى|إنسى|انسَ)\s+(?:موضوع\s+)?(?:السعر|الميزانية|السقف)(?!\w)|\b(?:budget|price)\s+(?:doesn't|does\s+not|don't)\s+matter\b|\bany\s+price\b|"
                        r"\b(?:ma\s+fi|mafi|bala|bidoun)\s+(?:budget|7add|limit)\b|\b(?:budget|el\s?si3r)\s+(?:mesh|mish|msh)\s+"
                        r"(?:mhem|muhim|mhim)\b|(?:بلا|بدون|ما في)\s+(?:ميزانية|حد)(?!\w)|(?:السعر|الميزانية)\s+(?:مش|غير)\s+مهم\w*",
                        re.IGNORECASE)
# Answers to a pending yes/no question (the whole message, give or take a polite word).
YES = ('yes', 'yeah', 'yep', 'yup', 'sure', 'of course', 'yes please', 'eh', 'ee', 'eyh', 'aywa', 'aywah', 'akid',
       'akeed', 'tab3an', 'eh akid', 'نعم', 'اي', 'إي', 'ايه', 'إيه', 'أيوه', 'ايوه', 'ايوا', 'أكيد', 'اكيد', 'طبعا',
       'طبعاً')
NO = ('no', 'nope', 'nah', 'not really', 'la', 'la2', 'la ma baddi', 'la2 ma baddi', 'لا', 'لأ', 'كلا', 'لا ما بدي')
POLITE = ('please', 'thanks', 'thank you', 'shukran', 'merci', 'fine', '3ade', '3adi', 'شكرا', 'شكراً', 'عادي')
# Words that make a short Latin-letter message clearly English (a short unclear reply keeps the language).
ENGLISH_CLEAR = ENGLISH_HINTS | {'i', 'you', 'it', 'this', 'that', 'one', 'not', 'please', 'show', 'like', 'take', 'first',
                                 'second', 'third', 'last', 'other', 'others', 'more', 'less', 'cheaper', 'lighter',
                                 'yes', 'no', 'thanks', 'any', 'but', 'my', 'can', 'do', 'does', 'have', 'go'}
# Common Lebanese Arabizi words the shared detector does not list. Used only for the conversation's language, so the
# evaluated first search keeps today's detector.
ARABIZI_MORE = {'lal', 'lel', 'bel', 'bil', 'el', 'l', 'shi', 'shwe', 'shway', 'shwaye', 'ktir', 'kteer', 'tayeb', 'iza',
                'eza', 'wala', 'aw', 'khalli', 'khalliha', 'baddo', 'badda', 'baddna', 'abel', 'hala2', 'hayk',
                'mazbout', 'mnih', 'tene', 'tenye', 'awwal', 'akhir', 'ahsan', 'arkhas', 'akhaf', 'eh', 'la2'}
_PUNCT = re.compile(r'[^\w\s]', re.UNICODE)
_NUMBER = re.compile(r'\d+(?:[.,]\d+)*')
_TOKEN = re.compile(r'\w+', re.UNICODE)
_UNIT_AFTER = re.compile(r'^\s?(?:gb|tb|mb|inch|in\b|"|hz|kg|g\b|mah|w\b|mm|cm|%|k\b)', re.IGNORECASE)
# The order a brief asks for, in words `order.requested_order` reads back (for the checker's text).
ORDER_WORDS = {'price': 'cheapest', 'warranty': 'longest warranty', 'storage': 'most storage',
               'screen': 'largest screen', 'battery': 'biggest battery'}


class BriefError(ValueError):
    """A stored brief, a question or an action that breaks the rules (a bug or a tampered file)."""


@dataclass(frozen=True)
class Change:
    """One change the reader proposes; ``quote`` is the buyer's exact words in this message.

    Values by field: text for subject, exact_model, use, preferences, condition, order; Decimal text (or None to
    remove) for max_usd and target_usd; an offer id for liked and chosen; ``{'text', 'hard'}`` to add a requirement,
    ``{'from', 'to'}`` to replace one and ``{'text'}`` to remove one; ``{'offer', 'scope'}`` or ``{'words', 'scope'}``
    (scope brand or model) for rejected."""
    field: str
    op: str
    value: Any
    quote: str

    @classmethod
    def parse(cls, data: Mapping) -> 'Change':
        """A change from the reader's JSON. Shape errors raise BriefError; rules are applied by ``apply_turn``."""
        if not isinstance(data, Mapping) or set(data) != {'field', 'op', 'value', 'quote'}:
            raise BriefError('a change has exactly field, op, value and quote')
        return cls(str(data['field']), str(data['op']), copy.deepcopy(data['value']), str(data['quote'] or ''))


@dataclass
class Question:
    """The one question Scout has pending. ``change`` is the single change a "yes" applies; ``previous`` is
    what a "no" restores when the change already holds meanwhile (a stricter maximum)."""
    id: str
    kind: str
    turn: int
    change: dict | None = None
    previous: dict | None = None


@dataclass
class Brief:
    subject: str | None = None
    exact_model: str | None = None
    use: list[str] = field(default_factory=list)
    max_usd: str | None = None
    target_usd: str | None = None
    condition: str = 'new_only'
    requirements: list[dict] = field(default_factory=list)   # {'text': ..., 'hard': bool}
    preferences: list[str] = field(default_factory=list)
    order: str | None = None
    rejected: list[dict] = field(default_factory=list)       # {'offer', 'scope'} or {'words', 'scope'}
    liked: list[str] = field(default_factory=list)
    chosen: str | None = None
    language: str = 'en'
    pending: Question | None = None
    questions_asked: int = 0
    sources: dict[str, dict] = field(default_factory=dict)    # key -> {'turn': n, 'quote': '...'}

    # -- storage ---------------------------------------------------------------------------------------
    def to_dict(self) -> dict:
        d = {k: copy.deepcopy(getattr(self, k)) for k in self.__dataclass_fields__ if k != 'pending'}
        d['pending'] = None if self.pending is None else dict(
            id=self.pending.id, kind=self.pending.kind, turn=self.pending.turn,
            change=copy.deepcopy(self.pending.change), previous=copy.deepcopy(self.pending.previous))
        return d

    @classmethod
    def from_dict(cls, data: dict) -> 'Brief':
        """A brief read back from storage. Anything that breaks a rule raises BriefError."""
        if not isinstance(data, dict):
            raise BriefError('brief must be an object')
        unknown = set(data) - set(cls.__dataclass_fields__)
        if unknown:
            raise BriefError(f'unknown fields: {sorted(unknown)}')
        data = copy.deepcopy(data)
        pending = data.pop('pending', None)
        try:
            brief = cls(**data)
            if pending is not None:
                if not isinstance(pending, dict) or set(pending) != {'id', 'kind', 'turn', 'change', 'previous'}:
                    raise BriefError('bad pending question')
                brief.pending = Question(**pending)
            validate(brief)
        except TypeError as exc:
            raise BriefError(f'bad brief: {exc}') from None
        return brief

    @classmethod
    def from_list(cls, data: dict, turn: int) -> 'Brief':
        """A brief from the design's list shape (API section 8 and the reader test, #583), where the pending question
        is ``{'question': ..., 'change': ...}`` asked in the reply to the turn before ``turn``."""
        if not isinstance(data, dict):
            raise BriefError('list must be an object')
        raw = data.get('pending')
        brief = cls.from_dict({k: copy.deepcopy(v) for k, v in data.items() if k != 'pending'})
        if raw is not None:
            if (not isinstance(raw, dict) or set(raw) != {'question', 'change'} or not isinstance(raw['question'], str)
                    or raw['question'] not in LIST_QUESTIONS):
                raise BriefError('bad pending question')
            ask(brief, LIST_QUESTIONS[raw['question']], turn - 1, raw['change'])
        return brief

    # -- views ------------------------------------------------------------------------------------------
    def checker_text(self) -> str:
        """The request text the offer checker reads, built only from the brief as it stands.

        The exact model and hard requirements are buyer words (their words are checked against the buyer's quotes);
        the maximum, a target, a used opt-in and an order are fixed code wording, so the checker parses them the
        same way every time. A replaced "128GB" or "$1000", a withdrawn opt-in and all of Scout's words stay out."""
        lines = []
        if self.exact_model:
            lines.append(self.exact_model)
        lines += [r['text'] for r in self.requirements if r['hard']]
        if self.max_usd is not None:
            lines.append(f'under ${self.max_usd}')
        elif self.target_usd is not None:
            lines.append(f'around ${self.target_usd}')
        if self.condition == 'used_ok':
            lines.append('used is fine')
        if self.order in ORDER_WORDS:
            lines.append(ORDER_WORDS[self.order])
        return '\n'.join(lines)

    def is_rejected(self, offer_id: str | None, title: str = '') -> bool:
        """True when the buyer rejected this offer, or its model or brand by words in its title."""
        words = _tokens(title)
        for r in self.rejected:
            if 'offer' in r and r['offer'] == offer_id:
                return True
            if 'words' in r and _tokens(r['words']) and _tokens(r['words']) <= words:
                return True
        return False

    def chips(self) -> list[dict]:
        """The list as the buyer sees it. New only is not removable: used items open only with words or a yes."""
        out = []
        if self.exact_model:
            out.append(dict(key='exact_model', text=self.exact_model, removable=True))
        elif self.subject:
            out.append(dict(key='subject', text=self.subject.capitalize(), removable=True))
        if self.max_usd is not None:
            out.append(dict(key='max_usd', text=f'Max ${_money_text(self.max_usd)}', removable=True))
        if self.target_usd is not None:
            out.append(dict(key='target_usd', text=f'Around ${_money_text(self.target_usd)}', removable=True))
        out.append(dict(key='condition', text='Used OK' if self.condition == 'used_ok' else 'New only',
                        removable=self.condition == 'used_ok'))
        out += [dict(key=f'use/{u}', text=u, removable=True) for u in self.use]
        out += [dict(key=f'requirements/{r["text"]}', text=r['text'], removable=True) for r in self.requirements]
        out += [dict(key=f'preferences/{p}', text=p, removable=True) for p in self.preferences]
        out += [dict(key=f'rejected/{_reject_key(r)}', text=f'Not {r.get("offer") or r["words"]}', removable=True)
                for r in self.rejected]
        return out


@dataclass
class Outcome:
    """What a buyer turn did to the brief: the new brief, the changes that counted, the ones refused with a reason
    code, and at most one question Scout must ask (also stored as ``brief.pending``)."""
    brief: Brief
    applied: list[Change] = field(default_factory=list)
    refused: list[tuple[Change, str]] = field(default_factory=list)
    ask: Question | None = None
    answered: str | None = None   # 'yes' | 'no' when the message answered the pending question
    _wanted: tuple | None = field(default=None, repr=False)   # the first question a rule wants; asked at the end

    def want(self, kind: str, change: dict | None = None, previous: dict | None = None) -> None:
        if self._wanted is None:
            self._wanted = (kind, change, previous)


# ---------------------------------------------------------------------------------------------------------
# Small helpers


def _norm(text: str | None) -> str:
    """Casefolded, NFKC, Eastern digits as ASCII, whitespace collapsed: for matching quotes and words."""
    text = unicodedata.normalize('NFKC', text or '').translate(_EASTERN_DIGITS)
    return ' '.join(text.casefold().split())


def _money(value) -> Decimal | None:
    if value is None or isinstance(value, (bool, float)):
        return None
    try:
        d = Decimal(str(value).replace(',', ''))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() and d > 0 else None


def _mtext(d: Decimal) -> str:
    """Decimal money as stored text: '1000', '999.99' (never '1E+3' or '500.00')."""
    return format(d.normalize(), 'f')


def _money_text(value: str) -> str:
    d = Decimal(value)
    return f'{d:,.0f}' if d == d.to_integral_value() else f'{d:,.2f}'


def _numbers(text: str) -> set[str]:
    out = set()
    for n in _NUMBER.findall(_norm(text)):
        n = n.replace(',', '')
        out.add(n.rstrip('0').rstrip('.') if '.' in n else n)
    return out


def _tokens(text: str) -> set[str]:
    return {t[:-1] if len(t) > 3 and t.endswith('s') else t for t in _TOKEN.findall(_norm(text))}


_UNIT_NUMBER = re.compile(r'^(\d+(?:\.\d+)?)(?:gb|tb|mb|hz|mah|w|inch|in|mp|k|g)$')
# Words a reader adds to name a need ("stylus support"); they never narrow it.
GENERIC = {'support', 'supported', 'supports', 'compatible', 'with', 'a', 'an', 'the', 'for', 'built', 'in', 'of',
           'and', 'option', 'feature'}
_LATIN = re.compile(r'[a-z]', re.IGNORECASE)
_ARABIC_SCRIPT = re.compile(r'[\u0600-\u06FF]')


def _said(value: str, quote: str, extra: str = '') -> bool:
    """True when every word of ``value`` is the buyer's: in the quote (or ``extra``), a number-with-unit whose number
    is in the quote ("256GB" for "٢٥٦ جيغا"), or a generic word. Numbers are checked separately for every change."""
    said = _tokens(quote) | _tokens(extra)
    numbers = _numbers(quote)
    for t in _tokens(value) - GENERIC:
        if t in said:
            continue
        unit = _UNIT_NUMBER.match(t)
        if unit and _numbers(unit.group(1)) <= numbers:
            continue
        return False
    return True


def _new_tier(value: str, quote: str, b: 'Brief') -> bool:
    """A tier word ("Pro", "Max", "Ultra") the value adds that neither the quote nor the earlier model has."""
    from app.scout.verify import tier_words
    known = tier_words(b.exact_model or '') | tier_words(quote) | {
        w for w, ar in (('pro', 'برو'), ('max', 'ماكس'), ('plus', 'بلس'), ('ultra', 'الترا'), ('mini', 'ميني'),
                        ('lite', 'لايت'), ('air', 'اير')) if ar in quote}
    return bool(tier_words(value) - known)


def _translated(quote: str) -> bool:
    """The quote is in Arabic script, so a reader value in Latin letters ("Xiaomi" for "شاومي") cannot be matched word
    for word. Only its numbers can be checked (they always are)."""
    return bool(_ARABIC_SCRIPT.search(quote)) and len(_ARABIC_SCRIPT.findall(quote)) >= len(_LATIN.findall(quote))


MAX_AMOUNT = Decimal('1000000')   # no buyer means a maximum above this; larger numbers are refused
MONEY_TEXT = re.compile(r'^[1-9]\d{0,6}(?:\.\d{1,2})?$|^0\.(?:[1-9]\d?|0[1-9])$')
# A clause ends at a line break, ! ? ؟ ; or a full stop followed by a space.
_CLAUSE_END = re.compile(r'[!?؟;\n]|\.(?=\s|$)')
_QUESTION_START = re.compile(r'^\s*(?:is|are|was|were|do|does|did|would|could|should|can|will|any|anything|hal|fi|'
                             r'هل|في\s+شي)\b', re.IGNORECASE)
# A negation just before the words that matter: "I can't go to", "never said", "ما بدي".
NEGATION = re.compile(r"(?:\bnot\b|n't\b|\bnever\b|\bnor\b|\bno\s+way\b|\bma\b|\bmesh\b|\bmish\b|\bmsh\b|"
                      r"(?<!\w)(?:ما|مش|مو|لا|ليس|مني)(?!\w))[^.!?؟\n]{0,25}$", re.IGNORECASE)
# Words that state the new maximum right before its amount: a ceiling word or a clear raise.
LIMIT_LEAD = re.compile(
    r"(?:\bgo(?:ing)?\s+(?:up\s+)?to|\bup\s+to|\bstretch(?:\s+(?:it|that|to))*|\b(?:raise|increase|bump|push|extend)"
    r"(?:\s+(?:it|that|this|my|the|budget|max(?:imum)?|limit|cap|ceiling|up))*\s+to|\bmake\s+it|\bchange\s+(?:it|that|"
    r"the\s+\w+)\s+to|\b(?:new|my)\s+(?:max(?:imum)?|budget|limit|cap)\s+(?:is\s+)?(?:now\s+)?|\b(?:max(?:imum)?|budget|"
    r"limit|cap|ceiling)\s+(?:is\s+now|is|now|of|at|to)|\bas\s+high\s+as|\bspend\s+(?:up\s+to\s+)?|\bunder|\bbelow|"
    r"\bat\s+most|\bno\s+more\s+than|\bnot\s+(?:more|over)\s+than|\bless\s+than|\bmax(?:imum)?|\btops|"
    r"\b(?:etla3|tla3)\s+(?:la|l)|\b(?:3all?[ie]\w*|kabbir\w*|zid\w*|zayy?d\w*)(?:\s+\w+){0,3}\s+(?:la|l)|"
    r"\bkhalli(?:ha|h|ya)?|\bta7t|\bta7et|\bla7ad|\bla\s?7ad|\bbel\s+ktir|\baktar\s+shi|"
    r"(?<!\w)(?:لحد|لغاية|تحت|خليها|خلّيها|أقل\s+من|اقل\s+من|بالكتير|(?:ارفع|إرفع|زيد|زيّد|علّي|كبّر)\S*(?:\s+\S+){0,2}\s+(?:ل|لـ)))"
    r"\s*(?:\$|usd|us\$)?\s*$", re.IGNORECASE)
# "$1200 max", "1200 tops", "1200 is my new limit".
LIMIT_TRAIL = re.compile(r"^\s?(?:\$|usd|dollars?|دولار)?\s*(?:max(?:imum)?\b|tops\b|at\s+most\b|is\s+(?:my|the)\s+(?:new\s+)?"
                         r"(?:max(?:imum)?|limit|budget|cap)\b|bel\s+ktir\b|ka7ad\s+a2sa\b|(?:كحد\s+أقصى|بالكتير))",
                         re.IGNORECASE)
_LBP_AFTER = re.compile(r"^\s?(?:lbp|l\.?\s?l\.?|lira|liras|lebanese|thousand\s+l|million\s+l|k\s?lbp|ل\.?\s?ل|ليرة|ليره|"
                        r"الف|ألف|مليون|alf\s+lira|malyon)", re.IGNORECASE)
# Clear words that bring a rejected offer back: "add it again", "bring the Sony back", "rajje3o".
UNDO = re.compile(r"\b(?:back|again|restore|bring|re-?add|add|undo|changed?\s+my\s+mind|reconsider|"
                  r"include\s+(?:it|them)|min\s+jdid|mn\s+jdid|zid\w*|"
                  r"rje3\w*|rajje3\w*|raje3\w*|arje3\w*|rajj3\w*|ballek\w*)\b|(?<!\w)(?:رجّع\S*|رجع\S*|ارجع\S*|إرجع\S*|"
                  r"ضيف\S*|ضيّف\S*|زيد\S*|من\s+جديد|أعد\S*|اعد\S*|غيّرت\s+رأيي|غيرت\s+رأيي)", re.IGNORECASE)
# Clear words that drop a need or an exact model: "I don't need 5G any more", "any model is fine".
DROP_NEED = re.compile(r"(?:\b(?:don'?t|do\s+not|no\s+longer|not)\s+(?:really\s+)?(?:need|want|care|require)\b|"
                       r"\bdoesn'?t\s+matter\b|\bnot\s+(?:needed|necessary|important|a\s+must)\b|\bforget\b|\bwithout\b|"
                       r"\bskip\b|\bdrop\b|\bremove\b|\bno\s+need\b|\bwhatever\b|\bany\b|\bma\s+baddi\b|"
                       r"\bmesh\s+(?:lazem|darure|daroure|mhem)\b|\bma\s+fi\s+da3e\b|\bbala\b|\bay\b|\bayya\b|"
                       r"(?<!\w)(?:ما\s+بدي|مش\s+ضروري|مش\s+لازم|بلا|بدون|انسى|ما\s+في\s+داعي|أي|اي))", re.IGNORECASE)


def _digits(text: str) -> str:
    return _ARABIC_DOLLAR.sub('USD', unicodedata.normalize('NFKC', text or '').translate(_EASTERN_DIGITS))


def _clause(text: str, pos: int) -> tuple[int, int]:
    start = 0
    for m in _CLAUSE_END.finditer(text, 0, pos):
        start = m.end()
    after = _CLAUSE_END.search(text, pos)
    return start, after.start() if after else len(text)


def _in_question(text: str, pos: int) -> bool:
    start, end = _clause(text, pos)
    return (end < len(text) and text[end] in '?؟') or bool(_QUESTION_START.match(text[start:]))


def _sites(message: str, amount: Decimal) -> list[tuple[int, int]]:
    """Where ``amount`` is written in the message (Eastern digits and thousands commas read)."""
    text = _digits(message)
    return [(m.start(), m.end()) for m in _NUMBER.finditer(text) if _money(m.group()) == amount]


def _negated(text: str, start: int, clause_start: int) -> bool:
    return bool(NEGATION.search(text[clause_start:start]))


def _site_lbp(message: str, amount: Decimal) -> bool:
    """The amount is written in Lebanese pounds in the message itself, whatever part of it was quoted."""
    text = _digits(message)
    found = [_LBP_AFTER.match(text[e:]) is not None for _, e in _sites(message, amount)]
    return bool(found) and all(found)


def _site_around(message: str, amount: Decimal) -> bool:
    """An "around" word right before the amount (or "-ish" after it): a target, never a maximum."""
    text = _digits(message)
    for s, e in _sites(message, amount):
        c0, _ = _clause(text, s)
        if AROUND.search(text[max(c0, s - 22):s]) or re.match(r'^\s?(?:\$|usd)?\s*-?ish\b', text[e:], re.IGNORECASE):
            return True
    return False


def _all_questions(message: str, amount: Decimal) -> bool:
    text = _digits(message)
    sites = _sites(message, amount)
    return bool(sites) and all(_in_question(text, s) for s, _ in sites)


# A hedge makes a raise unclear: "maybe go to $1300", "perhaps 1200", "بلكي ١٢٠٠".
HEDGE = re.compile(r"\b(?:maybe|perhaps|might|possibly|probably|if\s+(?:needed|i\s+have\s+to|necessary)|ymken|yimken|"
                   r"yemken|momken|mumkin|balki|ballki)\b|(?<!\w)(?:يمكن|ممكن|بلكي|ربما)(?!\w)", re.IGNORECASE)
# Words that narrow a model on purpose: "just the iPhone 16", "any iPhone 16", "the regular one".
MODEL_OPEN = re.compile(r"\b(?:just|only|plain|regular|normal|base|any|whatever|doesn'?t\s+matter|not\s+necessarily|"
                        r"ay|ayya|bas)\b|(?<!\w)(?:بس|أي|اي|عادي|مش\s+شرط)(?!\w)", re.IGNORECASE)


def _clear_limit(message: str, amount: Decimal) -> bool:
    """The buyer clearly states ``amount`` as the maximum in this message: a ceiling or raise phrase right before it
    ("can go to $1200", "under 1200", "etla3 la 1200$") or right after it ("$1200 max"), not negated, not in a
    question and not "around" (review of #629)."""
    text = _digits(message)
    for s, e in _sites(message, amount):
        c0, _ = _clause(text, s)
        if _in_question(text, s) or AROUND.search(text[max(c0, s - 22):s]) or HEDGE.search(text[max(c0, s - 40):s]):
            continue
        lead = LIMIT_LEAD.search(text[c0:s])
        if lead and not _negated(text, c0 + lead.start(), c0):
            return True
        if LIMIT_TRAIL.match(text[e:]) and not _negated(text, s, c0):
            return True
    return False


def _clear_words(rx, message: str, quote: str) -> bool:
    """``rx`` matches, unnegated and outside a question, in the clause of the message the quote comes from."""
    text = _norm(message)
    q = _norm(quote)
    at = text.find(q)
    if at < 0:
        return False
    c0, c1 = _clause(text, at)
    c1 = max(c1, at + len(q))
    if _in_question(text, at):
        return False
    for m in rx.finditer(text, c0, c1):
        if not _negated(text, m.start(), c0):
            return True
    return False


def _is_question(text: str) -> bool:
    return _norm(text).rstrip().endswith(('?', '؟'))


def _value_text(value) -> str:
    """Every piece of text inside a change's value, for the number rule."""
    if isinstance(value, Mapping):
        return ' '.join(str(v) for k, v in value.items() if k not in ('hard', 'scope', 'offer'))
    return '' if value is None else str(value)


def _reject_key(r: dict) -> str:
    return r['offer'] if 'offer' in r else f'{r["scope"]}:{_norm(r["words"])}'


def _usd_amounts(quote: str) -> list[Decimal]:
    """USD amounts in the quote: with a currency marker, or bare numbers that are not sizes or counts."""
    text = _ARABIC_DOLLAR.sub('USD', unicodedata.normalize('NFKC', quote).translate(_EASTERN_DIGITS))
    marked = [a for a, cur, _, _ in currency_amounts(text) if cur == 'USD']
    if marked:
        return marked
    out = []
    for m in _NUMBER.finditer(text):
        if not _UNIT_AFTER.match(text[m.end():]):
            d = _money(m.group())
            if d is not None:
                out.append(d)
    return out


def _only_lbp(quote: str) -> bool:
    text = unicodedata.normalize('NFKC', quote).translate(_EASTERN_DIGITS)
    found = {cur for _, cur, _, _ in currency_amounts(text)}
    return 'LBP' in found and 'USD' not in found


def _ceiling_word(quote: str) -> bool:
    text = _ARABIC_DOLLAR.sub('USD', unicodedata.normalize('NFKC', quote).translate(_EASTERN_DIGITS))
    return bool(BUDGET_WORDS.search(text) or BUDGET_LEAD.search(text) or BUDGET_TRAIL.search(text)
                or hard_budget(text) is not None)


def answer_word(message: str) -> str | None:
    """'yes' or 'no' when the whole message is one (a polite word may follow), else None."""
    if '?' in message or '؟' in message:
        return None   # "eh?", "yes?" ask back; they do not answer
    words = _PUNCT.sub(' ', _norm(message)).split()
    polite = {p for q in POLITE for p in q.split()}
    for n in range(len(words), 0, -1):
        head, tail = ' '.join(words[:n]), words[n:]
        if all(w in polite for w in tail):
            if head in YES:
                return 'yes'
            if head in NO:
                return 'no'
    return None


def carry_language(previous: str | None, message: str) -> str:
    """The conversation's language after this message (design section 5).

    Arabic letters select Arabic; clear Arabizi or clear English switches; a short unclear reply ("eh", "el tene",
    "khalliha 600$") keeps the language the conversation already had."""
    found = detect(message)
    if found in ('ar', 'arabizi'):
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


def started(brief: 'Brief') -> bool:
    """True once the conversation has said anything: a first message is read for its language from scratch."""
    return bool(brief.language != 'en' or brief.subject or brief.exact_model or brief.use or brief.max_usd
                or brief.target_usd
                or brief.condition != 'new_only' or brief.requirements or brief.preferences or brief.order
                or brief.rejected or brief.liked or brief.chosen or brief.pending or brief.questions_asked
                or brief.sources)


def turn_scope(message: str, *, about_shown_offers: bool) -> scope_gate.Scope:
    """The scope gate for a later buyer message (design section 5).

    A question about offers already shown ("will it run games on my tv?") is not a request for the product it
    mentions: it reads only known offers, and code still rejects any offer outside the five categories. Delivery,
    order and payment requests stay declined, as on a first message."""
    gate = scope_gate.classify(message)
    if about_shown_offers and gate.excluded and not gate.declined:
        return scope_gate.Scope(covered=True, product=True)
    return gate


def first_search_request(message: str, run_id: str, design: str = 'A') -> dict:
    """The request a conversation's first search sends: exactly what the page sends for a search today (the
    buyer's exact words, stripped), with no brief, so the evaluated prompt, input and checks stay identical
    (task 1.1)."""
    return dict(text=message.strip(), run_id=run_id, design=design)


def checker_request(brief: 'Brief', text: str, run_id: str, design: str = 'A') -> dict:
    """The request of a later search: ``text`` is what the model reads; the checker takes the maximum, the used
    opt-in, the order and the identity words from ``brief`` instead of parsing the text (task 1.3)."""
    return dict(text=text, run_id=run_id, design=design, brief=brief.to_dict())


# ---------------------------------------------------------------------------------------------------------
# Validation of a stored brief


def _valid_rejection(r) -> bool:
    if not isinstance(r, dict) or r.get('scope') not in REJECT_SCOPES:
        return False
    if set(r) == {'offer', 'scope'}:
        return isinstance(r['offer'], str) and bool(OFFER_ID.match(r['offer']))
    return (set(r) == {'words', 'scope'} and r['scope'] in ('brand', 'model') and isinstance(r['words'], str)
            and 0 < len(r['words'].strip()) <= MAX_ITEM)


def validate(brief: Brief) -> None:
    """Raise BriefError if the brief breaks a structural rule."""
    def money_ok(v):   # plain Decimal text as code stores it: "960", "999.99"; never "1e3", "0.001" or "1,000"
        return v is None or (isinstance(v, str) and bool(MONEY_TEXT.match(v)) and _money(v) is not None
                             and _money(v) <= MAX_AMOUNT)
    def text_ok(v):
        return isinstance(v, str) and 0 < len(v) <= MAX_ITEM
    checks = [
        (brief.subject is None or brief.subject in SUBJECTS, 'subject'),
        (brief.exact_model is None or text_ok(brief.exact_model), 'exact_model'),
        (isinstance(brief.use, list) and len(brief.use) <= MAX_ITEMS and all(map(text_ok, brief.use)), 'use'),
        (money_ok(brief.max_usd), 'max_usd'),
        (money_ok(brief.target_usd), 'target_usd'),
        (brief.condition in CONDITIONS, 'condition'),
        (isinstance(brief.requirements, list) and len(brief.requirements) <= MAX_ITEMS and all(
            isinstance(r, dict) and set(r) == {'text', 'hard'} and text_ok(r['text']) and isinstance(r['hard'], bool)
            for r in brief.requirements), 'requirements'),
        (isinstance(brief.preferences, list) and len(brief.preferences) <= MAX_ITEMS
         and all(map(text_ok, brief.preferences)), 'preferences'),
        (brief.order is None or (isinstance(brief.order, str) and brief.order in ORDERS), 'order'),
        (brief.pending is None or isinstance(brief.pending, Question), 'pending'),
        (isinstance(brief.rejected, list) and len(brief.rejected) <= 50 and all(map(_valid_rejection, brief.rejected)),
         'rejected'),
        (isinstance(brief.liked, list) and all(isinstance(o, str) and OFFER_ID.match(o) for o in brief.liked), 'liked'),
        (brief.chosen is None or (isinstance(brief.chosen, str) and OFFER_ID.match(brief.chosen)), 'chosen'),
        (brief.language in LANGUAGES, 'language'),
        (type(brief.questions_asked) is int and brief.questions_asked >= 0, 'questions_asked'),
        (isinstance(brief.sources, dict) and all(
            isinstance(s, dict) and set(s) == {'turn', 'quote'} and isinstance(s['turn'], int) and s['turn'] >= 0
            and isinstance(s['quote'], str) and len(s['quote']) <= MAX_QUOTE for s in brief.sources.values()),
         'sources'),
    ]
    for ok, name in checks:
        if not ok:
            raise BriefError(f'bad {name}')
    if brief.pending is not None:
        _validate_question(brief.pending)


def _validate_question(q: Question) -> None:
    if not (isinstance(q.id, str) and QUESTION_ID.match(q.id)) or not isinstance(q.kind, str) or q.kind not in QUESTION_KINDS:
        raise BriefError('bad question id or kind')
    if not isinstance(q.turn, int) or q.turn < 0:
        raise BriefError('bad question turn')
    p = q.previous
    if p is not None and not isinstance(p, dict):
        raise BriefError('bad previous value')
    if p is not None:
        source = p.get('source')
        if (q.kind != 'check_max' or set(p) - {'value', 'source'}
                or not (p.get('value') is None or (isinstance(p['value'], str) and _money(p['value']) is not None
                                                  and ',' not in p['value']))
                or not (source is None or (isinstance(source, dict) and set(source) == {'turn', 'quote'}
                                           and isinstance(source['turn'], int) and isinstance(source['quote'], str)
                                           and len(source['quote']) <= MAX_QUOTE))):
            raise BriefError('bad previous value')
    c = q.change
    if q.kind in ('use', 'budget', 'budget_usd', 'clarify', 'reference'):
        if c is not None:
            raise BriefError(f'a {q.kind} question is open: it proposes no change')
        return
    if not isinstance(c, dict) or set(c) - {'field', 'value', 'op'} or not isinstance(c.get('field'), str):
        raise BriefError('a yes/no question needs one change')
    fieldname, value = c.get('field'), c.get('value')
    if q.kind == 'used' and (fieldname, value) != ('condition', 'used_ok'):
        raise BriefError('a used question can only open used items')
    if q.kind in ('raise_max', 'check_max') and (fieldname != 'max_usd' or _money(value) is None):
        raise BriefError('a maximum question needs an amount')
    if q.kind == 'remove_max' and (fieldname, value) != ('max_usd', None):
        raise BriefError('a remove question removes the maximum')
    if q.kind == 'soft' and (fieldname not in ('preferences', 'use') or not isinstance(value, str)
                             or not 0 < len(value) <= MAX_ITEM):
        raise BriefError('a soft question can change only a preference or a use')


# ---------------------------------------------------------------------------------------------------------
# Questions


def ask(brief: Brief, kind: str, turn: int, change: dict | None = None, previous: dict | None = None) -> Question:
    """Make ``kind`` the one pending question, asked in Scout's reply to ``turn``. Validates it; returns it."""
    q = Question(id=f'q{brief.questions_asked + 1}', kind=kind, turn=turn, change=copy.deepcopy(change),
                 previous=copy.deepcopy(previous))
    _validate_question(q)
    brief.questions_asked += 1
    brief.pending = q
    return q


def _apply_answer(brief: Brief, q: Question, turn: int, message: str, answer: str) -> None:
    quote = message.strip()[:MAX_QUOTE]
    if answer == 'yes':
        c = q.change
        if q.kind == 'used':
            brief.condition = 'used_ok'
            brief.sources['condition'] = dict(turn=turn, quote=quote)
        elif q.kind in ('raise_max', 'check_max'):
            brief.max_usd = _mtext(_money(c['value']))
            brief.sources['max_usd'] = dict(turn=turn, quote=quote)
        elif q.kind == 'remove_max':
            brief.max_usd = None
            brief.sources.pop('max_usd', None)
        elif q.kind == 'soft':
            items = brief.use if c['field'] == 'use' else brief.preferences
            if c['value'] not in items and len(items) < MAX_ITEMS:
                items.append(c['value'])
                brief.sources[f'{c["field"]}/{c["value"]}'] = dict(turn=turn, quote=quote)
    elif q.previous is not None and q.kind == 'check_max':
        # The stricter maximum held meanwhile; "no" puts back what was there before.
        brief.max_usd = q.previous.get('value')
        if q.previous.get('source'):
            brief.sources['max_usd'] = q.previous['source']
        else:
            brief.sources.pop('max_usd', None)


# ---------------------------------------------------------------------------------------------------------
# A buyer turn


def apply_turn(brief: Brief, turn: int, message: str, changes=(), offers: Mapping[str, Mapping] | None = None) -> Outcome:
    """Apply one typed buyer message and the reader's proposed changes. Returns a new brief; the input brief is not
    modified. ``offers`` are the cards on screen by id (``{'o1': {'title': ...}}``): a change can name only those.
    Clicks and chip removals go through ``apply_action`` instead."""
    out = Outcome(brief=copy.deepcopy(brief))
    b = out.brief
    offers = offers if isinstance(offers, Mapping) else {}
    changes = list(changes) if isinstance(changes, (list, tuple)) else []
    message = message if isinstance(message, str) else ''
    pending, b.pending = b.pending, None
    asked_just_before = pending is not None and pending.turn == turn - 1
    b.language = carry_language(b.language if started(brief) else None, message)

    # 1. "Yes" or "no" answers only the one pending question.
    if pending is not None and pending.change is not None and asked_just_before:
        out.answered = answer_word(message)
        if out.answered:
            _apply_answer(b, pending, turn, message, out.answered)
            wanted = dict(field=pending.change.get('field'), op=pending.change.get('op', 'set'),
                          value=pending.change.get('value'))
            for c in changes:
                if out.answered == 'yes' and isinstance(c, Change) and dict(field=c.field, op=c.op, value=c.value) == wanted:
                    out.applied.append(c)
                else:
                    out.refused.append((c, 'answered_pending_question'))
            return out

    max_changes = []
    for c in changes:
        reason = _common_refusal(c, message)
        if reason:
            out.refused.append((c, reason))
        elif c.field == 'max_usd':
            max_changes.append(c)
        else:
            reason = _apply_simple(b, turn, c, offers, message)
            if reason:
                out.refused.append((c, reason))
            else:
                out.applied.append(c)

    # 2. The maximum: the reader's proposal against what code reads in the message.
    _apply_maximum(out, turn, message, max_changes)

    # 3. Used items: a refusal or "only new" closes them whatever the reader proposed; an acceptance the reader
    #    missed is asked about, never applied.
    said = used_said(message)
    if said is False and b.condition == 'used_ok':
        b.condition = 'new_only'
        b.sources['condition'] = dict(turn=turn, quote=message.strip()[:MAX_QUOTE])
        for c in [c for c in out.applied if c.field == 'condition' and c.value == 'used_ok']:
            out.applied.remove(c)
            out.refused.append((c, 'closed_by_the_message'))
    elif said is True and b.condition == 'new_only':
        out.want('used', dict(field='condition', op='set', value='used_ok'))
    if out._wanted is not None:
        out.ask = ask(b, out._wanted[0], turn, out._wanted[1], out._wanted[2])
    return out


def _common_refusal(c, message: str) -> str | None:
    if not isinstance(c, Change) or c.field not in OPS:
        return 'unknown_field'
    if c.op not in OPS[c.field]:
        return 'bad_op'
    if not isinstance(c.quote, str) or not c.quote.strip() or len(c.quote) > MAX_QUOTE:
        return 'no_quote'
    if _norm(c.quote) not in _norm(message):
        return 'quote_not_in_message'
    if (c.field == 'rejected' or (c.field == 'requirements' and c.op != 'remove')) and not isinstance(c.value, Mapping):
        return 'bad_value'
    # Offer ids ("o1") name a card on screen; they are checked against the cards, not as numbers the buyer said.
    text = '' if c.field in ('liked', 'chosen') else _value_text(c.value)
    if len(text) > MAX_ITEM * 2:
        return 'bad_value'
    if c.field != 'exact_model' and not _numbers(text) <= _numbers(c.quote):
        return 'number_not_in_quote'
    return None


def _text_value(v) -> str | None:
    return v.strip() if isinstance(v, str) and 0 < len(v.strip()) <= MAX_ITEM else None


def _apply_simple(b: Brief, turn: int, c: Change, offers: Mapping, message: str = '') -> str | None:
    """Every field but the maximum. Returns a refusal reason, or None when applied (newest wins)."""
    source = dict(turn=turn, quote=c.quote.strip())
    v = c.value
    f = c.field
    if f == 'subject':
        if v is not None and (not isinstance(v, str) or v not in SUBJECTS):
            return 'not_a_category'
        if v is None and not _clear_words(DROP_NEED, message, c.quote):
            return 'removal_not_explicit'
        b.subject = v
    elif f == 'exact_model':
        v = _text_value(v) if v is not None else None
        if c.value is not None and v is None:
            return 'bad_value'
        if v is None and b.exact_model and not _clear_words(DROP_NEED, message, c.quote):
            return 'removal_not_explicit'   # dropping the model loosens the identity check
        if (v is not None and b.exact_model and _tokens(v) < _tokens(b.exact_model)
                and not (_clear_words(MODEL_OPEN, message, c.quote) or _clear_words(DROP_NEED, message, c.quote))):
            return 'removal_not_explicit'   # "iPhone 16" for "iPhone 16 Pro 256GB" drops words: only on clear words
        if v is not None:
            # Every word of the model must be the buyer's: in this quote or in the model it replaces
            # ("iPhone 16 128GB" then "actually 256GB" gives "iPhone 16 256GB", never "Pro Max").
            if not _numbers(v) <= _numbers(c.quote) | _numbers(b.exact_model or ''):
                return 'number_not_in_quote'
            if not (_said(v, c.quote, b.exact_model or '') or (_translated(c.quote) and not _new_tier(v, c.quote, b))):
                return 'model_words_not_said'
        b.exact_model = v
    elif f == 'target_usd':
        if v is not None:
            amount = _money(v)
            if amount is None or amount > MAX_AMOUNT:
                return 'bad_value'
            if _only_lbp(c.quote) or _site_lbp(message, amount):
                return 'lbp_not_converted'
            if amount not in _usd_amounts(c.quote):
                return 'amount_not_in_quote'
            v = _mtext(amount)
        b.target_usd = v
    elif f == 'condition':
        if v not in CONDITIONS:
            return 'bad_value'
        if v == 'used_ok' and (used_said(c.quote) is not True or used_said(message) is not True):
            return 'not_an_opt_in'   # questions, refusals, "I own a used one" never open it
        b.condition = v
    elif f == 'order':
        # The order must be one code reads in the quote itself ("cheapest", "longest warranty").
        if v is not None and (not isinstance(v, str) or v not in ORDERS
                              or getattr(requested_order(c.quote), 'key', None) != v):
            return 'order_not_said'
        b.order = v
    elif f in ('liked', 'chosen'):
        if not isinstance(v, str) or v not in offers:
            return 'unknown_offer'
        if f == 'chosen':
            if b.is_rejected(v, str(offers[v].get('title', ''))):
                return 'chosen_offer_rejected'
            b.chosen = v
        elif c.op == 'remove':
            if v not in b.liked:
                return 'not_in_list'
            b.liked.remove(v)
        elif v not in b.liked:
            b.liked.append(v)
        b.sources[f'{f}/{v}'] = source
        return None
    elif f == 'rejected':
        return _apply_rejection(b, c, offers, source, message)
    elif f == 'requirements':
        return _apply_requirement(b, c, source, message)
    else:   # use, preferences
        v = _text_value(v)
        if v is None:
            return 'bad_value'
        items = b.use if f == 'use' else b.preferences
        found = [x for x in items if _norm(x) == _norm(v)]
        if c.op == 'remove':
            if not found:
                return 'not_in_list'
            items.remove(found[0])
            b.sources.pop(f'{f}/{found[0]}', None)
            return None
        if not found:
            if len(items) >= MAX_ITEMS:
                return 'list_full'
            items.append(v)
        b.sources[f'{f}/{found[0] if found else v}'] = source
        return None
    if getattr(b, f) is None:
        b.sources.pop(f, None)
    else:
        b.sources[f] = source
    return None


def _apply_rejection(b: Brief, c: Change, offers: Mapping, source: dict, message: str = '') -> str | None:
    """A typed rejection is stricter and applies at once; an undo ("add the Sony again") is the buyer's clear words."""
    v = c.value
    if not isinstance(v, Mapping) or not _valid_rejection(dict(v)):
        return 'bad_value'
    v = dict(v)
    if 'offer' in v and v['offer'] not in offers:
        return 'unknown_offer'
    if 'words' in v:
        # Stricter, so it applies at once as a removable chip. Its words must still be the buyer's, a shown card's
        # ("not the Samsung"), or a translation of an Arabic-script quote ("شاومي" -> "Xiaomi").
        v['words'] = v['words'].strip()
        titles = ' '.join(str(o.get('title', '')) for o in offers.values())
        if not (_said(v['words'], c.quote, titles) or _translated(c.quote)):
            return 'rejection_words_not_said'
    key = _reject_key(v)
    existing = [r for r in b.rejected if _reject_key(r) == key]
    if c.op == 'remove':
        if not existing:
            return 'not_in_list'
        if not _clear_words(UNDO, message, c.quote):
            return 'undo_not_explicit'   # bringing an offer back is looser: only on the buyer's clear words
        b.rejected.remove(existing[0])
        b.sources.pop(f'rejected/{key}', None)
        return None
    if existing:
        return None
    b.rejected.append(v)
    if 'offer' in v:
        b.liked = [o for o in b.liked if o != v['offer']]
        if b.chosen == v['offer']:
            b.chosen = None
    b.sources[f'rejected/{key}'] = source
    return None


def _apply_requirement(b: Brief, c: Change, source: dict, message: str = '') -> str | None:
    """Hard needs reject offers, so their words must be the buyer's own."""
    v = c.value
    items = b.requirements
    if c.op == 'add':
        if not isinstance(v, Mapping) or set(v) != {'text', 'hard'} or not isinstance(v['hard'], bool):
            return 'bad_value'
        text = _text_value(v['text'])
        if text is None:
            return 'bad_value'
        # A hard need rejects offers, so its words must be the buyer's; otherwise it is kept as a soft need.
        hard = v['hard'] and (_said(text, c.quote) or _translated(c.quote))
        found = [r for r in items if _norm(r['text']) == _norm(text)]
        if found:
            found[0]['hard'] = found[0]['hard'] or hard   # a hard need is dropped only by clear words, never softened
        elif len(items) >= MAX_ITEMS:
            return 'list_full'
        else:
            items.append(dict(text=text, hard=hard))
        b.sources[f'requirements/{text}'] = source
        return None
    if c.op == 'replace':
        if not isinstance(v, Mapping) or set(v) != {'from', 'to'}:
            return 'bad_value'
        old, new = _text_value(v['from']), _text_value(v['to'])
        if old is None or new is None:
            return 'bad_value'
        found = [r for r in items if _norm(r['text']) == _norm(old)]
        if not found:
            return 'not_in_list'
        if found[0]['hard'] and not (_said(new, c.quote) or _translated(c.quote)):
            return 'requirement_words_not_said'
        b.sources.pop(f'requirements/{found[0]["text"]}', None)
        found[0]['text'] = new
        b.sources[f'requirements/{new}'] = source
        return None
    text = _text_value(v['text'] if isinstance(v, Mapping) and set(v) == {'text'} else v)
    found = [r for r in items if text and _norm(r['text']) == _norm(text)]
    if not found:
        return 'not_in_list'
    if found[0]['hard'] and not _clear_words(DROP_NEED, message, c.quote):
        return 'removal_not_explicit'
    items.remove(found[0])
    b.sources.pop(f'requirements/{found[0]["text"]}', None)
    return None


def _apply_maximum(out: Outcome, turn: int, message: str, changes: list[Change]) -> None:
    """The hard maximum, checked against the buyer's whole message, never only the quote the reader chose.

    A first or lower maximum is stricter and applies at once. A raise applies only when the message states the amount
    as the maximum ("can go to $1200", "under $1200", "$1200 max"), not negated, not in a question and not "around";
    otherwise Scout asks. A removal needs clear words outside a question. "Around" is a target. An amount the message
    writes in Lebanese pounds is never converted. A maximum only asked about ("anything under $500?") sets nothing."""
    b = out.brief
    try:
        code_max = None if _is_question(message) else hard_budget(message)
    except (InvalidOperation, ValueError):
        code_max = None
    if code_max is not None and code_max > MAX_AMOUNT:
        code_max = None
    proposed = None      # the amount the reader's change set, or 'remove'
    set_now: list[tuple[Decimal, Change]] = []

    for c in changes:
        if c.value is None:                                   # remove the maximum
            if b.max_usd is None:
                out.refused.append((c, 'not_in_list'))
            elif _clear_words(REMOVE_MAX, message, c.quote):
                b.max_usd = None
                b.sources.pop('max_usd', None)
                out.applied.append(c)
                proposed = 'remove'
            else:
                out.refused.append((c, 'removal_not_explicit'))
                out.want('remove_max', dict(field='max_usd', op='set', value=None))
            continue
        amount = _money(c.value)
        if amount is not None and (_only_lbp(c.quote) or _site_lbp(message, amount)):
            out.refused.append((c, 'lbp_not_converted'))       # never converted: ask for USD
            out.want('budget_usd')
            continue
        if amount is None or amount > MAX_AMOUNT:
            out.refused.append((c, 'bad_value'))
            continue
        if amount not in _usd_amounts(c.quote):
            out.refused.append((c, 'amount_not_in_quote'))
            continue
        if _site_around(message, amount) and not _clear_limit(message, amount):
            # "Around 800" is a target. It never sets or removes a maximum.
            b.target_usd = _mtext(amount)
            b.sources['target_usd'] = dict(turn=turn, quote=c.quote.strip())
            out.refused.append((c, 'around_is_a_target'))
            continue
        if _all_questions(message, amount):
            out.refused.append((c, 'question_not_a_limit'))
            continue
        held = _money(b.max_usd) if b.max_usd is not None else None
        if held is None or amount <= held or _clear_limit(message, amount):
            b.max_usd = _mtext(amount)
            b.sources['max_usd'] = dict(turn=turn, quote=c.quote.strip())
            out.applied.append(c)
            set_now.append((amount, c))
            proposed = amount
        else:
            out.refused.append((c, 'raise_not_explicit'))
            out.want('raise_max', dict(field='max_usd', op='set', value=_mtext(amount)))

    # Two maximums in one message ("under $900 or go to $1300"): the stricter holds and Scout asks about the other.
    if len({a for a, _ in set_now}) > 1:
        low, low_c = min(set_now, key=lambda x: x[0])
        high = max(a for a, _ in set_now)
        b.max_usd = _mtext(low)
        b.sources['max_usd'] = dict(turn=turn, quote=low_c.quote.strip())
        proposed = low
        out.want('raise_max', dict(field='max_usd', op='set', value=_mtext(high)))

    # Code reads a maximum the reader missed, or a stricter one than the reader's: the stricter holds meanwhile and
    # Scout asks whether code's reading is the maximum ("yes" sets it; "no" puts back the list as the reader left
    # it). When the reader set a maximum at or below code's reading, the reader's stricter amount stands.
    if code_max is not None and not (isinstance(proposed, Decimal) and proposed <= code_max):
        previous = dict(value=b.max_usd, source=b.sources.get('max_usd'))
        held = _money(b.max_usd) if b.max_usd is not None else None
        stricter = code_max if held is None else min(code_max, held)
        if held != stricter:
            b.max_usd = _mtext(stricter)
            b.sources['max_usd'] = dict(turn=turn, quote=message.strip()[:MAX_QUOTE])
        if not (held is not None and code_max == held):
            out._wanted = None   # this question comes first: it guards a hard limit
            out.want('check_max', dict(field='max_usd', op='set', value=_mtext(code_max)), previous)


# ---------------------------------------------------------------------------------------------------------
# Clicks


def apply_action(brief: Brief, turn: int, action: dict, offers=frozenset()) -> Outcome:
    """A buyer click: like, reject, undo_reject, choose (an offer id in ``offers``) or remove_chip.

    A click is the buyer's own action, so it needs no quote. Removing the maximum asks "sure?" first (``confirmed:
    true`` removes it). New only is not a chip that can be removed."""
    out = Outcome(brief=copy.deepcopy(brief))
    b = out.brief
    b.pending = None
    kind = action.get('type') if isinstance(action, dict) else None
    source = dict(turn=turn, quote=f'[{kind}]')
    if kind in ('like', 'reject', 'undo_reject', 'choose'):
        offer = action.get('offer')
        if not isinstance(offer, str) or not OFFER_ID.match(offer) or offer not in offers:
            raise BriefError('unknown offer')
        if kind == 'like':
            b.rejected = [r for r in b.rejected if r.get('offer') != offer]
            if offer not in b.liked:
                b.liked.append(offer)
        elif kind == 'reject':
            scope = action.get('scope', 'listing')
            if scope not in REJECT_SCOPES:
                raise BriefError('bad reject scope')
            b.liked = [o for o in b.liked if o != offer]
            if b.chosen == offer:
                b.chosen = None
            b.rejected = [r for r in b.rejected if r.get('offer') != offer] + [dict(offer=offer, scope=scope)]
        elif kind == 'undo_reject':
            b.rejected = [r for r in b.rejected if r.get('offer') != offer]
        else:
            if any(r.get('offer') == offer for r in b.rejected):
                raise BriefError('a rejected offer cannot be chosen; undo the rejection first')
            b.chosen = offer
        b.sources[f'{kind}/{offer}'] = source
        return out
    if kind != 'remove_chip':
        raise BriefError('unknown action')
    key = action.get('key')
    if key == 'max_usd':
        if b.max_usd is None:
            raise BriefError('no maximum to remove')
        if action.get('confirmed') is not True:
            out.ask = ask(b, 'remove_max', turn, dict(field='max_usd', op='set', value=None))
            return out
        b.max_usd = None
        b.sources.pop('max_usd', None)
    elif key in ('target_usd', 'subject', 'exact_model'):
        setattr(b, key, None)
        b.sources.pop(key, None)
    elif key == 'condition':
        if b.condition != 'used_ok':
            raise BriefError('new only cannot be removed by a click')
        b.condition = 'new_only'
        b.sources['condition'] = source
    elif isinstance(key, str) and '/' in key:
        prefix, value = key.split('/', 1)
        if prefix == 'use' and value in b.use:
            b.use.remove(value)
        elif prefix == 'preferences' and value in b.preferences:
            b.preferences.remove(value)
        elif prefix == 'requirements' and any(r['text'] == value for r in b.requirements):
            b.requirements = [r for r in b.requirements if r['text'] != value]
        elif prefix == 'rejected' and any(_reject_key(r) == value for r in b.rejected):
            b.rejected = [r for r in b.rejected if _reject_key(r) != value]
        else:
            raise BriefError('unknown chip')
        b.sources.pop(key, None)
    else:
        raise BriefError('unknown chip')
    return out
