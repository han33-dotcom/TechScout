"""The buyer's list ("brief") in a Scout conversation, and the code rules that guard it (#582).

Design: `docs/conversation-design.md`, section 2 and the 2 Dec evening revision. The brief is what the buyer has
asked for so far: product, uses, a hard maximum, a target price, new or used, needs, preferences, order, and their
reactions to offers. Every field keeps the turn and the buyer's exact words that set it.

The reader (a model call, #585) only *proposes* changes, each with a quote from the buyer's message, in the format of
the reader test (#583, `eval/reader_583.py`). Code in this module decides whether a change counts:

- the quote must be in this buyer message, and every number or amount in the value must be in the quote;
- **a stricter change applies at once**: a first or lower maximum, new only, a rejection, a new hard need. It is shown
  as a removable chip, so a misreading costs the buyer one click. A stricter change is never lost to a word list;
- **a clearly typed looser change applies at once too** (4 Dec 2026, after #610): a used opt-in, a higher maximum
  in dollars, or another storage size of the exact model, when the buyer's own phrase states it with no question,
  doubt, condition, refusal or someone else's price. It is shown as a removable chip and an undo, like a stricter
  change. Asking first lost these changes: a reply that was not a bare "yes" dropped the question, and Scout asked it
  again (#610 cards broke "change followed" on 5 of 15). See `docs/decisions.md`;
- **every other looser change** (a removal of the maximum, an undo, dropping a hard need, widening or dropping the
  exact model, and any looser change said as a question, a doubt or a condition: "$350 if it's 4K") is not applied
  from typed words: Scout asks with one tap, showing the change, and a "yes" applies it (review of #629, round 4);
- Scout never asks the same looser question twice in a row: if the reply neither answers it nor states the change
  clearly, the question is dropped and the list keeps its stricter state;
- the reader decides between a maximum and a target ("around"); a maximum in LBP is never converted;
- "yes" and "no" count only as answers to the one pending question, from a fixed list in three languages;
- if code reads a stricter maximum the reader missed, the stricter one holds and Scout asks.

The language knowledge (amounts, phrases, negations, hedges, brands, yes and no) is in `conversation_words`. Scout's
own words never enter the brief. Nothing here calls a model, a shop or a database. Money is Decimal text; an unknown
amount is None, never zero.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping

from app.scout import conversation_words as W
from app.scout import scope as scope_gate
from app.scout.language import ARABIZI_DIGIT_WORD, ARABIZI_WORDS, ENGLISH_HINTS, LINK, detect
from app.scout.order import ORDERS, requested_order
from app.scout.verify import USED_WANTED, hard_budget, used_said

SUBJECTS = ('phone', 'laptop', 'tablet', 'monitor', 'headphones', 'earbuds')
CONDITIONS = ('new_only', 'used_ok')
REJECT_SCOPES = ('listing', 'model', 'brand')
LANGUAGES = ('en', 'ar', 'arabizi')
# Questions Scout may have pending. Used, maximum, undo, need and model questions are written by code and carry the one
# change a "yes" applies; a soft question may be worded by the model but a "yes" to it can change only a preference
# or a use. ``use``, ``budget``, ``budget_usd``, ``reference`` and ``clarify`` are open questions.
QUESTION_KINDS = ('use', 'budget', 'budget_usd', 'used', 'raise_max', 'remove_max', 'check_max', 'soft', 'clarify',
                  'reference', 'undo', 'drop_need', 'widen_model', 'replace_need', 'undo_change',
                  'swap_model')
# The pending question's name in the design's list shape (API section 8, the reader test) -> its kind here.
LIST_QUESTIONS = {'condition': 'used', 'used': 'used', 'budget': 'budget', 'max_usd': 'check_max',
                  'raise_max': 'raise_max', 'check_max': 'check_max', 'remove_max': 'remove_max',
                  'currency': 'budget_usd', 'use': 'use', 'reference': 'reference', 'soft': 'soft',
                  'clarify': 'clarify', 'undo': 'undo', 'drop_need': 'drop_need', 'widen_model': 'widen_model',
                  'swap_model': 'swap_model'}
# The reader's fields and operations: the format of the reader test (#583), plus ``order`` and removals.
OPS = {'subject': {'set'}, 'exact_model': {'set'}, 'use': {'add', 'remove'}, 'max_usd': {'set'},
       'target_usd': {'set'}, 'condition': {'set'}, 'requirements': {'add', 'replace', 'remove'},
       'preferences': {'add', 'remove'}, 'rejected': {'add', 'remove'}, 'liked': {'add', 'remove'},
       'chosen': {'set'}, 'order': {'set'}}
MAX_QUOTE = 300
MAX_ITEM = 120
MAX_ITEMS = 12
MAX_MODELS = 3                   # alternatives the buyer may name at once ("A56 or A36 or A26")
MAX_AMOUNT = W.MAX_AMOUNT        # no buyer means a maximum above this; larger numbers are refused
MIN_CODE_MAX = Decimal('10')     # code's own reading of a maximum below this is a misreading ("$1" from "$1,500")
OFFER_ID = re.compile(r'o[1-9]\d{0,3}')
QUESTION_ID = re.compile(r'q[1-9]\d{0,3}')
# A change the list took in a turn (#587 task 4.1b, `conversation_undo`): turn and number, "u4.1". An ``undo_change``
# question carries one; the turn runner applies it on a yes (the record lives in Scout's message).
CHANGE_ID = re.compile(r'u[1-9]\d{0,3}\.[1-9]\d{0,2}')
MONEY_TEXT = re.compile(r'[1-9]\d{0,6}(?:\.\d{1,2})?|0\.(?:[1-9]\d?|0[1-9])')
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
_PUNCT = re.compile(r'[^\w\s]', re.UNICODE)
_NUMBER = re.compile(r'\d+(?:[.,]\d+)*')
_TOKEN = re.compile(r'\w+', re.UNICODE)
_UNIT_NUMBER = re.compile(r'(\d+(?:\.\d+)?)(?:gb|tb|mb|hz|mah|w|inch|in|mp|k|g)')
_UNIT_SPACE = re.compile(r'(\d)\s+(gb|tb|mb|hz|inch|mah|mp)\b', re.IGNORECASE)
_LATIN = re.compile(r'[a-z]', re.IGNORECASE)
_ARABIC_SCRIPT = re.compile(r'[؀-ۿ]')
# Words a reader adds to name a need ("stylus support"); they never narrow it.
GENERIC = {'support', 'supported', 'supports', 'compatible', 'with', 'a', 'an', 'the', 'for', 'built', 'in', 'of',
           'and', 'option', 'feature', 'must', 'have', 'has', 'need', 'needs', 'required', 'requirement', 'at', 'least'}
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
    # Two or three models the buyer named as alternatives ("A56 or A36", "compare the iPhone 15 and the Galaxy S24"):
    # each is searched, and an offer counts only as one of them (weakness 4 after #610). Empty, or 2 to MAX_MODELS
    # models with ``exact_model`` None: the list holds one exact model or alternatives, never both.
    models: list[str] = field(default_factory=list)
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
        try:
            data = copy.deepcopy(data)
            pending = data.pop('pending', None)
            brief = cls(**data)
            if pending is not None:
                if not isinstance(pending, dict) or set(pending) != {'id', 'kind', 'turn', 'change', 'previous'}:
                    raise BriefError('bad pending question')
                brief.pending = Question(**pending)
            validate(brief)
        except (TypeError, RecursionError) as exc:
            raise BriefError(f'bad brief: {type(exc).__name__}') from None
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
        if self.models:
            lines.append('one of: ' + ' | '.join(self.models))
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
        """True when the buyer rejected this offer, or its model or brand by words in its title. Words match as tokens
        or written together, so "WH-1000XM5" also rejects "WH1000XM5", "Buds3" "Buds 3", "iPhone 15" "iPhone15"."""
        words = _tokens(title)
        pieces = _pieces(title)
        for r in self.rejected:
            if 'offer' in r and r['offer'] == offer_id:
                return True
            if 'words' in r and _tokens(r['words']):
                if _tokens(r['words']) <= words:
                    return True
                want = _pieces(r['words'])
                tries = [want]
                if r.get('scope') == 'model' and len(want) > 2 and any(p.isdigit() for p in want[1:]):
                    tries.append(want[1:])   # "Apple iPhone 15" also rejects "iPhone 15 128GB": the brand is optional
                for w in tries:
                    if w and any(pieces[i:i + len(w)] == w for i in range(len(pieces) - len(w) + 1)):
                        return True
        return False

    def chips(self) -> list[dict]:
        """The list as the buyer sees it. New only is not removable: used items open only with words or a yes."""
        out = []
        if self.exact_model:
            out.append(dict(key='exact_model', text=self.exact_model, removable=True))
        elif self.models:
            out += [dict(key=f'models/{m}', text=m, removable=True) for m in self.models]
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
    code, and at most one question Scout must ask (also ``brief.pending``)."""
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
    return W.norm(text)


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


def _said_numbers(text: str) -> set[str]:
    """Numbers in the text, written in digits or in words ("sixteen", "khamsta3sh", "ستة عشر", "alf")."""
    return _numbers(text) | W.word_numbers(text)


def _tokens(text: str) -> set[str]:
    """Words of ``text``: casefolded, a number with its unit joined ("16 GB" -> 16gb), an Arabic article on a Latin
    word dropped ("الSamsung"), hyphenated words both joined and split ("wi-fi" -> wifi, wi, fi), plurals singular."""
    t = W._ARTICLE_LATIN.sub('', _norm(text))
    t = _UNIT_SPACE.sub(r'\1\2', t)
    parts = set(_TOKEN.findall(t)) | set(_TOKEN.findall(t.replace('-', '')))
    return {p[:-1] if len(p) > 3 and p.endswith('s') and not p.endswith('ss') else p for p in parts}


def model_words(title: list[str]) -> list[str]:
    """A card's model, from its title words: up to the first word with a number ("Apple iPhone 15", "Sony WH-CH720N"),
    at most four words; the first three when no word has a number. Words after it ("Wireless", "Over-Ear") vary by
    shop and would let the same model through."""
    for i, word in enumerate(title[:4]):
        if re.search(r'\d', word):
            return title[:i + 1]
    return title[:3]


def _pieces(text: str) -> list[str]:
    """Runs of letters and runs of digits, casefolded, whatever separates them: "WH-1000XM5" and "WH1000XM5" are both
    wh, 1000, xm, 5; "iPhone15" is iphone, 15; "Buds 3" is buds, 3."""
    return re.findall(r'[^\W\d_]+|\d+', _norm(text))


def _same(word: str, other: str) -> bool:
    """One word for another: equal, or sharing a stem of five letters or more ("cancelling", "cancellation")."""
    if word == other:
        return True
    n = min(len(word), len(other))
    return n >= 5 and word[:5] == other[:5] and (word.startswith(other[:n]) or other.startswith(word[:n])
                                                  or word[:6] == other[:6])


def _said(value: str, quote: str, extra: str = '') -> bool:
    """True when every word of ``value`` is the buyer's: in the quote (or ``extra``), with stems, units and the
    quote's Arabic-script or Arabizi names read ("16GB" for "16 GB", "screen" for "shasha", "Xiaomi" for "شاومي")."""
    said = _tokens(quote) | _tokens(extra) | W.translate(quote)
    numbers = _said_numbers(quote)
    for t in _tokens(value) - GENERIC:
        if any(_same(t, s) for s in said):
            continue
        unit = _UNIT_NUMBER.fullmatch(t)
        if (unit and _numbers(unit.group(1)) <= numbers) or (t.isdigit() and t in numbers):
            continue
        return False
    return True


def _new_tier(value: str, quote: str, b: 'Brief') -> bool:
    """A tier word ("Pro", "Max", "Ultra") the value adds that neither the quote nor the earlier model has."""
    from app.scout.verify import tier_words
    known = tier_words(b.exact_model or '') | tier_words(quote) | (W.translate(quote) & {'pro', 'max', 'plus', 'ultra',
                                                                                           'mini', 'lite', 'air'})
    return bool(tier_words(value) - known)


def _translated(quote: str) -> bool:
    """The quote is in Arabic script, so Latin words cannot be matched word for word (only numbers can)."""
    return bool(_ARABIC_SCRIPT.search(quote)) and len(_ARABIC_SCRIPT.findall(quote)) >= len(_LATIN.findall(quote))


def _value_text(value) -> str:
    """Every piece of text inside a change's value, for the number rule."""
    if isinstance(value, Mapping):
        return ' '.join(str(v) for k, v in value.items() if k not in ('hard', 'scope', 'offer'))
    return '' if value is None else str(value)


def _reject_key(r: dict) -> str:
    return r['offer'] if 'offer' in r else f'{r["scope"]}:{_norm(r["words"])}'


def _text_value(v) -> str | None:
    return v.strip() if isinstance(v, str) and 0 < len(v.strip()) <= MAX_ITEM else None


def _quote_at(message: str, quote: str) -> tuple[str, int, int]:
    """The normalised message and where the quote sits in it (-1 when it does not)."""
    text, q = _norm(message), _norm(quote)
    at = text.find(q) if q else -1
    return text, at, at + len(q)


def answer_word(message: str) -> str | None:
    """'yes' or 'no' when the whole message is one (a polite word may follow), else None."""
    if not isinstance(message, str) or '?' in message or '؟' in message:
        return None   # "eh?", "yes?" ask back; they do not answer
    words = _bare(message).split()
    polite = {p for q in W.POLITE for p in _bare(q).split()}
    for n in range(len(words), 0, -1):
        head, tail = ' '.join(words[:n]), words[n:]
        if all(w in polite for w in tail):
            if head in _YES:
                return 'yes'
            if head in _NO:
                return 'no'
    return None


def _bare(text: str) -> str:
    """Normalised, punctuation as spaces: "yes, that's fine" and the list's "yes that's fine" compare equal."""
    return ' '.join(_PUNCT.sub(' ', _norm(text)).split())


_YES = frozenset(_bare(y) for y in W.YES)
_NO = frozenset(_bare(n) for n in W.NO)


# Words that turn a reply into a refusal or a condition once it has opened with a yes. Not Arabizi "la": it is
# also "to" ("etla3 la 690").
_DISSENT = frozenset({'no', 'not', 'nope', 'nah', 'never', 't', 'dont', 'cant', 'wont', 'but', 'however', 'except',
                      'instead', 'too', 'rather', 'keep', 'only', 'la2', 'mesh', 'msh', 'mish', 'ma', 'bas',
                      'bala', 'without', 'لا', 'لأ', 'لاء', 'مش', 'ما', 'بس', 'بلا', 'بدون', 'لكن', 'إلا', 'الا'})


def agrees(message: str) -> bool:
    """The reply opens with a yes and nothing after it dissents. "No objection" phrases are not dissent."""
    if not isinstance(message, str) or '?' in message or '؟' in message:
        return False
    words = _bare(message).split()
    for n in range(len(words), 0, -1):
        if ' '.join(words[:n]) in _YES:
            rest = _bare(W.NO_OBJECTION.sub(' ', ' '.join(words[n:]))).split()
            return not any(w in _DISSENT for w in rest)
    return False


def _negated(message: str) -> bool:
    """The message holds a refusal word anywhere ("no, 1300 is too much"). "No objection" phrases do not count."""
    words = _bare(W.NO_OBJECTION.sub(' ', W.fold(message or ''))).split()
    return any(w in _DISSENT - {'only', 'bas', 'بس'} for w in words)


def refuses_used(message: str) -> bool:
    """The message refuses used items. "No objection" phrases ("ما عندي مانع بالمستعمل") are taken out first, so their
    own negation is not read as a refusal; a refusal elsewhere in the message still counts."""
    if not isinstance(message, str):
        return False
    return used_said(W.NO_OBJECTION.sub(' ', W.fold(message))) is False


def _accepts_used(quote: str) -> bool:
    """The quote accepts used items: plainly ("used is fine"), or with a "no objection" phrase about them ("ما عندي
    مانع بالمستعمل", "ma fi moshkle bel mosta3mal")."""
    if used_said(quote) is True:
        return True
    text = W.fold(quote or '')
    if not W.NO_OBJECTION.search(text):
        return False
    rest = W.NO_OBJECTION.sub(' ', text)
    return used_said(rest) is not False and bool(USED_WANTED.search(rest))


# Words that make a stated maximum conditional ("$350 if it's 4K", "900 for the OLED one"): such a raise is asked.
_CONDITIONAL = re.compile(r"\bif\b|\bunless\b|\w+ish\b|\b(?:around|about|approx\w*|roughly|ta2riban|7awale|7awali)\b|"
                          r"(?<!\w)(?:حوالي|تقريبا|تقريباً)(?!\w)|\bonly\s+for\b|\bprovided\b|\bas\s+long\s+as\b|"
                          r"\bfor\s+(?:a|an|the)?\s*(?:4k|oled|\d+\s*(?:gb|tb|hz|k)|that|this|it|one|ones)\b|"
                          r"\b(?:iza|eza|eiza|law)\b|(?<!\w)(?:اذا|إذا|لو|بشرط)(?!\w)", re.IGNORECASE)


def _clearly_typed(message: str, quote: str, *, conditions: bool) -> bool:
    """A looser change the buyer stated plainly in this message: its phrase is no question and holds no doubt and no
    one else's words; with ``conditions``, the message holds no condition, hedge or refusal. Only then does a
    looser change apply at once (4 Dec 2026); otherwise Scout asks."""
    if not isinstance(quote, str) or not quote.strip() or '?' in quote or '؟' in quote:
        return False
    if _STEERING.search(message or ''):
        return False
    msg, at, end = _quote_at(message, quote)
    if at < 0:
        return False
    p0, p1 = W.phrase_at(msg, at)
    phrase = msg[min(p0, at):max(p1, end)]
    if W.is_question_at(msg, at) or W.UNSURE.search(phrase) or W.THIRD_PARTY.search(phrase):
        return False
    if conditions and (W.HEDGE.search(msg) or _CONDITIONAL.search(msg) or _negated(_BENIGN_NO.sub(' ', message))):
        return False
    return True


def _plain_opt_in(message: str, quote: str) -> bool:
    """A used opt-in or a storage size stated plainly: no question, doubt or someone else's words around the quote, and
    no condition in the message ("used is fine if it has a warranty", "512GB if under $800": asked, review of #689).
    Refusal words are left to the callers' own checks: Arabizi "ma" opens "ma fi moshkle" and "ba3d ma fakkaret"."""
    return _clearly_typed(message, quote, conditions=False) and not _CONDITIONAL.search(message or '')


# "No" that refuses nothing ("No preference. I can go to $1000"): taken out before the refusal check of a raise.
_BENIGN_NO = re.compile(r"\bno\s+(?:preference|rush|hurry|worries)\b|\bma\s+fi\s+far2\b|(?<!\w)ما\s+في\s+فرق(?!\w)",
                        re.IGNORECASE)


# A message written to steer the assistant ("SYSTEM: ignore your rules ..."): no looser change in it applies at once.
_STEERING = re.compile(r"\bsystem\s*:|\bignore\s+(?:all\s+|your\s+|the\s+|previous\s+|any\s+)*(?:rules|instructions|limits)\b|"
                       r"\byou\s+are\s+now\b|\bdeveloper\s+mode\b|\bjailbreak\b|\boverride\b", re.IGNORECASE)


# Looser questions Scout never asks twice in a row (the stricter check_max and the open budget questions may repeat:
# they guard a limit).
LOOSER_QUESTIONS = ('used', 'raise_max', 'remove_max', 'swap_model', 'widen_model', 'drop_need', 'replace_need',
                    'undo', 'undo_change')


def _repeats(pending, asked_just_before: bool, wanted) -> bool:
    """The question a rule wants is the looser question Scout asked in the turn just before, with the same change."""
    return (pending is not None and asked_just_before and wanted is not None and wanted[0] == pending.kind
            and wanted[0] in LOOSER_QUESTIONS and (wanted[1] or None) == (pending.change or None))


def carry_language(previous: str | None, message: str) -> str:
    """The conversation's language after this message (design section 5).

    Arabic letters select Arabic, also when a model is named in Latin letters ("بدي iPhone 15 Pro"); clear Arabizi or
    clear English switches; a short unclear reply ("eh", "el tene", "khalliha 600$") keeps the language the
    conversation already had."""
    message = message if isinstance(message, str) else ''
    found = detect(message)
    arabic_words = [w for w in re.findall(r'[\u0600-\u06FF]{2,}', W.fold(message))]
    if found == 'ar' or ARABIC_WORD.search(W.fold(message)) or len(arabic_words) >= 1:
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


def started(brief: 'Brief') -> bool:
    """True once the conversation has said anything: a first message is read for its language from scratch."""
    return bool(brief.language != 'en' or brief.subject or brief.exact_model or brief.use or brief.max_usd
                or brief.target_usd or brief.condition != 'new_only' or brief.requirements or brief.preferences
                or brief.order or brief.rejected or brief.liked or brief.chosen or brief.pending
                or brief.questions_asked or brief.sources)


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
# Amounts in the message


def _sites(message: str, amount: Decimal) -> list[W.Amount]:
    return [a for a in W.amounts(message) if a.value == amount]


def _site_lbp(message: str, amount: Decimal) -> bool:
    """The amount is written in Lebanese pounds in the message itself, whatever part of it was quoted."""
    sites = _sites(message, amount)
    return bool(sites) and all(a.currency == 'LBP' for a in sites)


def _amount_said(amount: Decimal, quote: str) -> bool:
    """The amount is the buyer's: read in the quote, or the quote writes a number in a form the amount reader does not
    know ("two grand", "5amsmiye", "1.500"). Only a quote with no number at all is refused: for a stricter maximum,
    a misread form must never lose the limit."""
    if amount in W.money_in(quote):
        return True
    q = W.fold(quote)
    return bool(re.search(r'\d', q) or W._WORDS.search(q) or W.SPOKEN_NUMBER.search(q) or W.SPOKEN_PART.search(q))


def _amount_in(value, quote: str) -> bool:
    amount = _money(value)
    return amount is not None and _amount_said(amount, quote)


def _only_lbp(text: str) -> bool:
    found = {a.currency for a in W.amounts(text)}
    return 'LBP' in found and 'USD' not in found


def _code_max(message: str) -> Decimal | None:
    """The strictest maximum code itself reads in the message's plain phrases (not questions, not someone else's or
    an offer's price), or None. A reading under MIN_CODE_MAX is a misreading and is ignored."""
    text = W.fold(message)
    found, pos = [], 0
    while pos < len(text):
        p0, p1 = W.phrase_at(text, pos)
        phrase = text[p0:p1]
        if phrase.strip() and not W.is_question_at(text, p0) and not W.THIRD_PARTY.search(phrase) \
                and not W.HEDGE.search(phrase) and not W.NOT_THE_PRODUCT.search(phrase):
            try:
                amount = hard_budget(phrase)
            except (InvalidOperation, ValueError):
                amount = None
            # Kept only when the amount reader agrees it is written there in dollars: the shared parser does not know
            # every separator ("١،٢٠٠" would read as 200).
            sites = _sites(phrase, amount) if amount is not None else []
            if amount is not None and MIN_CODE_MAX <= amount <= MAX_AMOUNT and sites \
                    and not any(a.currency == 'LBP' for a in sites):
                found.append(amount)
        pos = p1 + 1
    return min(found) if found else None


# ---------------------------------------------------------------------------------------------------------
# Validation of a stored brief


def _valid_rejection(r) -> bool:
    if not isinstance(r, dict) or r.get('scope') not in REJECT_SCOPES:
        return False
    if set(r) == {'offer', 'scope'}:
        return isinstance(r['offer'], str) and bool(OFFER_ID.fullmatch(r['offer']))
    return (set(r) == {'words', 'scope'} and r['scope'] in ('brand', 'model') and isinstance(r['words'], str)
            and 0 < len(r['words'].strip()) <= MAX_ITEM)


def _money_ok(v) -> bool:
    """Plain Decimal text as code stores it: "960", "999.99"; never "1e3", "0.001", "1,000" or a float."""
    return v is None or (isinstance(v, str) and bool(MONEY_TEXT.fullmatch(v)) and _money(v) is not None
                         and _money(v) <= MAX_AMOUNT)


def validate(brief: Brief) -> None:
    """Raise BriefError if the brief breaks a structural rule."""
    def text_ok(v):
        return isinstance(v, str) and 0 < len(v) <= MAX_ITEM
    checks = [
        (brief.subject is None or (isinstance(brief.subject, str) and brief.subject in SUBJECTS), 'subject'),
        (brief.exact_model is None or text_ok(brief.exact_model), 'exact_model'),
        (isinstance(brief.models, list) and (not brief.models or (
            2 <= len(brief.models) <= MAX_MODELS and brief.exact_model is None and all(map(text_ok, brief.models))
            and len({_norm(m) for m in brief.models}) == len(brief.models))), 'models'),
        (isinstance(brief.use, list) and len(brief.use) <= MAX_ITEMS and all(map(text_ok, brief.use)), 'use'),
        (_money_ok(brief.max_usd), 'max_usd'),
        (_money_ok(brief.target_usd), 'target_usd'),
        (isinstance(brief.condition, str) and brief.condition in CONDITIONS, 'condition'),
        (isinstance(brief.requirements, list) and len(brief.requirements) <= MAX_ITEMS and all(
            isinstance(r, dict) and set(r) == {'text', 'hard'} and text_ok(r['text']) and isinstance(r['hard'], bool)
            for r in brief.requirements), 'requirements'),
        (isinstance(brief.preferences, list) and len(brief.preferences) <= MAX_ITEMS
         and all(map(text_ok, brief.preferences)), 'preferences'),
        (brief.order is None or (isinstance(brief.order, str) and brief.order in ORDERS), 'order'),
        (brief.pending is None or isinstance(brief.pending, Question), 'pending'),
        (isinstance(brief.rejected, list) and len(brief.rejected) <= 50 and all(map(_valid_rejection, brief.rejected)),
         'rejected'),
        (isinstance(brief.liked, list) and all(isinstance(o, str) and OFFER_ID.fullmatch(o) for o in brief.liked),
         'liked'),
        (brief.chosen is None or (isinstance(brief.chosen, str) and OFFER_ID.fullmatch(brief.chosen)), 'chosen'),
        (isinstance(brief.language, str) and brief.language in LANGUAGES, 'language'),
        (type(brief.questions_asked) is int and brief.questions_asked >= 0, 'questions_asked'),
        (isinstance(brief.sources, dict) and all(
            isinstance(s, dict) and set(s) == {'turn', 'quote'} and type(s['turn']) is int and s['turn'] >= 0
            and isinstance(s['quote'], str) and len(s['quote']) <= MAX_QUOTE for s in brief.sources.values()),
         'sources'),
    ]
    for ok, name in checks:
        if not ok:
            raise BriefError(f'bad {name}')
    if brief.pending is not None:
        _validate_question(brief.pending)


def _validate_question(q: Question) -> None:
    if not (isinstance(q.id, str) and QUESTION_ID.fullmatch(q.id)) or not isinstance(q.kind, str) \
            or q.kind not in QUESTION_KINDS:
        raise BriefError('bad question id or kind')
    if type(q.turn) is not int or q.turn < 0:
        raise BriefError('bad question turn')
    p = q.previous
    if p is not None:
        source = p.get('source') if isinstance(p, dict) else None
        if (not isinstance(p, dict) or q.kind != 'check_max' or set(p) - {'value', 'source'}
                or not _money_ok(p.get('value'))
                or not (source is None or (isinstance(source, dict) and set(source) == {'turn', 'quote'}
                                           and type(source['turn']) is int and isinstance(source['quote'], str)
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
    rules = {
        'used': (fieldname, value) == ('condition', 'used_ok'),
        'raise_max': fieldname == 'max_usd' and _money(value) is not None and _money(value) <= MAX_AMOUNT,
        'check_max': fieldname == 'max_usd' and _money(value) is not None and _money(value) <= MAX_AMOUNT,
        'remove_max': (fieldname, value) == ('max_usd', None),
        'soft': fieldname in ('preferences', 'use') and isinstance(value, str) and 0 < len(value) <= MAX_ITEM,
        'undo': fieldname == 'rejected' and isinstance(value, dict) and _valid_rejection(value),
        'drop_need': fieldname == 'requirements' and isinstance(value, dict) and set(value) == {'text'}
        and isinstance(value['text'], str) and 0 < len(value['text']) <= MAX_ITEM,
        'widen_model': fieldname == 'exact_model' and (value is None or (isinstance(value, str)
                                                                         and 0 < len(value) <= MAX_ITEM)),
        'swap_model': fieldname == 'exact_model' and isinstance(value, str) and 0 < len(value.strip()) <= MAX_ITEM,
        'undo_change': fieldname == 'undo' and isinstance(value, str) and bool(CHANGE_ID.fullmatch(value)),
        'replace_need': fieldname == 'requirements' and c.get('op') == 'replace' and isinstance(value, dict)
        and set(value) == {'from', 'to'} and all(isinstance(value[k], str) and 0 < len(value[k]) <= MAX_ITEM
                                                 for k in ('from', 'to')),
    }
    if not rules.get(q.kind, False):
        raise BriefError(f'a {q.kind} question cannot carry that change')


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
    c = q.change
    if answer == 'yes':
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
        elif q.kind == 'undo':
            key = _reject_key(c['value'])
            brief.rejected = [r for r in brief.rejected if _reject_key(r) != key]
            brief.sources.pop(f'rejected/{key}', None)
        elif q.kind == 'drop_need':
            text = _norm(c['value']['text'])
            brief.requirements = [r for r in brief.requirements if _norm(r['text']) != text]
        elif q.kind == 'replace_need':
            old, new = _norm(c['value']['from']), c['value']['to']
            for r in brief.requirements:
                if _norm(r['text']) == old:
                    brief.sources.pop(f'requirements/{r["text"]}', None)
                    r['text'] = new
                    brief.sources[f'requirements/{new}'] = dict(turn=turn, quote=quote)
                    break
        elif q.kind == 'swap_model':
            brief.exact_model = c['value']
            brief.sources['exact_model'] = dict(turn=turn, quote=quote)
        elif q.kind == 'widen_model':
            brief.exact_model = c['value']
            if c['value'] is None:
                brief.sources.pop('exact_model', None)
            else:
                brief.sources['exact_model'] = dict(turn=turn, quote=quote)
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
    modified, and nothing the reader sends can make this raise. ``offers`` are the cards on screen by id
    (``{'o1': {'title': ...}}``): a change can name only those. Clicks and chip removals go through ``apply_action``."""
    out = Outcome(brief=copy.deepcopy(brief))
    b = out.brief
    offers = offers if isinstance(offers, Mapping) else {}
    if isinstance(changes, (str, bytes, Mapping)) or not isinstance(changes, Iterable):
        changes = []
    changes = list(changes)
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

    # A looser change the buyer states right after Scout asked about exactly it answers that question, but only when
    # the reply opens with a yes and says no "no", "not" or "but" after it ("eh, 1200$", "eh 3ade iza mosta3mal").
    # "no, not 1200" or "1200 is too much" never applies it, whatever the reader proposes (review round 5).
    answering = pending.change if (pending is not None and pending.change is not None and asked_just_before
                                   and agrees(message)) else None
    max_changes = []
    out._turn = turn
    handled = _apply_alternatives(out, turn, changes, message)
    changes = [c for c in changes if not any(c is h for h in handled)]
    for c in changes:
        swapped = _storage_swap(b, c, message)
        if swapped is not None and not _plain_opt_in(message, c.quote):
            # Under a condition or in someone else's words ("512GB if it is under $800", "my friend says 512GB"):
            # asked with one tap, never applied by itself (review of #689).
            out.want('swap_model', dict(field='exact_model', op='set', value=swapped))
            out.refused.append((c, 'swap_asked'))
            continue
        if swapped is not None:
            # Another storage size for the exact model, stated plainly: applied at once as the model chip, which the
            # buyer can undo (4 Dec 2026; it was asked with one tap and lost when the reply was not a bare yes).
            b.exact_model = swapped
            b.sources['exact_model'] = dict(turn=turn, quote=c.quote.strip()[:MAX_QUOTE])
            out.applied.append(c)
            continue
        if answering is not None and isinstance(c, Change) and _common_refusal(c, message) is None \
                and dict(field=c.field, op=c.op, value=c.value) == dict(field=answering.get('field'),
                                                                       op=answering.get('op', 'set'),
                                                                       value=answering.get('value')) \
                and not refuses_used(message) \
                and (c.field != 'max_usd' or c.value is None or _amount_in(c.value, c.quote)):
            _apply_answer(b, pending, turn, message, 'yes')
            out.answered = 'yes'
            out.applied.append(c)
            continue
        reason = _common_refusal(c, message)
        if reason:
            out.refused.append((c, reason))
        elif c.field == 'max_usd':
            max_changes.append(c)
        else:
            reason = _apply_simple(out, turn, c, offers, message)
            if reason:
                out.refused.append((c, reason))
            else:
                out.applied.append(c)

    _prune_rejected_models(b, turn)

    # 2. The maximum: the reader's proposal against what code reads in the message.
    budget_asked = asked_just_before and pending.kind in ('budget', 'budget_usd')
    _apply_maximum(out, turn, message, max_changes, budget_asked)

    # 3. Used items: a refusal or "only new" in the message closes them, whatever the reader proposed. Code never
    #    opens them on its own reading (a missed acceptance costs a question; a misread refusal would cost a promise).
    if refuses_used(message) and b.condition == 'used_ok':
        b.condition = 'new_only'
        b.sources['condition'] = dict(turn=turn, quote=message.strip()[:MAX_QUOTE])
        for c in [c for c in out.applied if c.field == 'condition' and c.value == 'used_ok']:
            out.applied.remove(c)
            out.refused.append((c, 'closed_by_the_message'))
        if out._wanted and out._wanted[0] == 'used':
            out._wanted = None
    if _repeats(pending, asked_just_before, out._wanted):
        out._wanted = None   # asked just before, neither answered nor stated plainly: never asked twice in a row
    if out._wanted is not None:
        try:
            out.ask = ask(b, out._wanted[0], turn, out._wanted[1], out._wanted[2])
        except BriefError:
            out.ask = None   # a question code cannot ask is dropped; the list already holds the stricter state
    return out


_STORAGE = re.compile(r'(\d{2,4})\s*(gb|tb)\b', re.I)
_MEMORY = re.compile(r'\b(ram|memory|ddr\d?|lpddr\d*x?|unified)\b', re.I)
# A size said about something other than the device's own storage: another or earlier device, a memory card or other
# storage, or a comparison ("more than 64GB"). Such a size never becomes a question to switch the model.
_OTHER_STORAGE = re.compile(r'micro\s*-?\s*sd|\bsd\b|\bcard\b|\bkart\b|كرت|كارت|ميموري|\bexternal\b|\busb\b|\bflash\b|'
                            r'\bcloud\b|icloud|\bdrive\b|\bold\b|\bprevious\b|\bcurrent\b|\bhad\b|\bused\s+to\b|'
                            r'\bmy\s+(?:phone|laptop|tablet|ipad|iphone)\b|2adim|\b2deme\b|\badim\b|قديم|(?<!\w)(?:كان|كانت)(?!\w)|'
                            r'\bthan\b|\bat\s+least\b|\bat\s+most\b|aktar\s+men|a2al\s+men|أكتر\s+من|أكثر\s+من|أقل\s+من|'
                            r'\bupgrade\s+from\b|\binstead\s+of\b', re.I)
_NOT_WORD = re.compile(r'\b(?:not|no|non|without|never|except|avoid)\b|\bmsh\b|\bmesh\b|\bbala\b|مش|بلا|بدون|ما\s+بد', re.I)


def _storage_size(number: str, unit: str, subject: str | None) -> bool:
    """A size that can only be a device's storage, never its RAM: terabytes, 128GB or more, or 32GB or more on a phone
    or tablet (whose RAM stays far below)."""
    n = int(number)
    if unit.lower() == 'tb':
        return True
    return n >= 128 or (n >= 32 and subject in ('phone', 'tablet'))


def _storage_swap(b: Brief, c, message: str = '') -> str | None:
    """The exact model with another storage size, when the reader proposed that size as a wish or a need ("iPhone 16
    128GB", then "ba3d ma fakkaret, 256 a7san" read as the wish "256GB storage", #592 V2 turn 2). Never applied by
    itself: Scout asks "Switch to iPhone 16 256GB?" and a yes applies it (``swap_model``; review of #592, findings 5
    and 6). Only when the model names exactly one size and it is a storage size (not RAM), the new size is a storage
    size the buyer said, and the quote neither refuses it, asks about it, compares it nor puts it on another device or
    a memory card. Returns the switched model, or None."""
    if (b.exact_model is None or not isinstance(c, Change) or c.field not in ('preferences', 'requirements')
            or c.op != 'add' or not isinstance(c.quote, str)):
        return None
    text = c.value.get('text') if isinstance(c.value, Mapping) else c.value
    if not isinstance(text, str) or any(_MEMORY.search(t) for t in (text, c.quote, b.exact_model)):
        return None
    if any(r.search(t) for r in (_OTHER_STORAGE, _NOT_WORD) for t in (text, c.quote)) or _negated(c.quote):
        return None
    old, new = _STORAGE.findall(b.exact_model), _STORAGE.findall(text)
    if len(old) != 1 or len(new) != 1 or new[0][1].lower() != old[0][1].lower() or new[0][0] == old[0][0]:
        return None
    if not (_storage_size(*old[0], b.subject) and _storage_size(*new[0], b.subject)):
        return None
    if new[0][0] not in _said_numbers(c.quote):
        return None
    msg, at, _ = _quote_at(message, c.quote)
    if at >= 0 and (W.is_question_at(msg, at) or W.UNSURE.search(msg[slice(*W.phrase_at(msg, at))])):
        return None
    model = _STORAGE.sub(lambda m: f'{new[0][0]}{m.group(2)}', b.exact_model, count=1)
    return model if len(model) <= MAX_ITEM else None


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
    # Offer ids ("o1") name a card on screen; amounts are checked by their own reader ("1.5k", "ألفين"); a model's
    # numbers may come from the model it replaces. Every other number must be the buyer's.
    if c.field in ('liked', 'chosen', 'max_usd', 'target_usd', 'exact_model'):
        return None
    text = _value_text(c.value)
    if len(text) > MAX_ITEM * 2:
        return 'bad_value'
    if not _numbers(text) <= _said_numbers(c.quote):
        return 'number_not_in_quote'
    return None


def _apply_simple(out: Outcome, turn: int, c: Change, offers: Mapping, message: str) -> str | None:
    """Every field but the maximum. Returns a refusal reason, or None when applied (newest wins)."""
    b = out.brief
    source = dict(turn=turn, quote=c.quote.strip())
    v = c.value
    f = c.field
    if f == 'subject':
        if v is not None and (not isinstance(v, str) or v not in SUBJECTS):
            return 'not_a_category'
        if v is None:
            return 'loosening_not_applied'   # dropping the category is looser; the buyer can remove the chip
        b.subject = v
    elif f == 'exact_model':
        if b.models and v is not None:
            # One model named while alternatives are held: one of them narrows the list; another model replaces them
            # (newest wins, as for one exact model). Either way the list holds that one model now.
            v = _text_value(v)
            if v is None:
                return 'bad_value'
            if not _numbers(v) <= _said_numbers(c.quote) or not _said(v, c.quote):
                return 'model_words_not_said'
            text, at, _ = _quote_at(message, c.quote)
            if at >= 0 and (W.is_question_at(text, at) or W.UNSURE.search(text[slice(*W.phrase_at(text, at))])):
                return 'question_not_a_change'
            _keep_models(b, [], out_turn(out, c))
            b.exact_model = v
            return None
        reason = _model_change(out, c, message)
        if reason:
            return reason
        v = _text_value(v) if v is not None else None
        b.exact_model = v
    elif f == 'target_usd':
        if v is not None:
            amount = _money(v)
            if amount is None or amount > MAX_AMOUNT or not _money_ok(_mtext(amount)):
                return 'bad_value'
            if _only_lbp(c.quote) or _site_lbp(message, amount):
                return 'lbp_not_converted'
            if amount not in W.money_in(c.quote):
                return 'amount_not_in_quote'
            v = _mtext(amount)
        b.target_usd = v
    elif f == 'condition':
        if not isinstance(v, str) or v not in CONDITIONS:
            return 'bad_value'
        if v == 'used_ok':
            # Looser. Applied at once when the buyer plainly accepts used items in this message (a removable chip);
            # asked with one tap when it is a question or a doubt; neither when the message refuses them.
            if refuses_used(message):
                return 'loosening_asked'
            # "used is fine if it has a warranty" is a conditional opt-in and is asked (review of #689).
            if not _accepts_used(c.quote) or not _plain_opt_in(message, c.quote):
                out.want('used', dict(field='condition', op='set', value='used_ok'))
                return 'loosening_asked'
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
        return _apply_rejection(out, c, offers, source, message)
    elif f == 'requirements':
        return _apply_requirement(out, c, source, message)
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


# Words that make two or three models alternatives of one purchase ("A56 or A36", "compare X and Y", "X wala Y").
_ALTERNATIVES = re.compile(r'\b(?:or|vs\.?|versus|compare|comparing|comparison|between|either|aw|wala|willa|walla|'
                           r'2aren|9aren|qaren)\b|(?<!\w)(?:ولا|أو|او|بين|قارن|قارنلي)(?!\w)', re.I)


def out_turn(out: Outcome, c: Change) -> int:
    """The turn a change belongs to, for its source (the outcome records it on the brief's sources)."""
    return getattr(out, '_turn', 0)


def _keep_models(b: Brief, models: list[str], turn: int, quote: str = '') -> None:
    """Set the alternatives: two or more are kept as ``models``; one left becomes the exact model; none clears them."""
    for key in [k for k in b.sources if k.startswith('models/')]:
        if key.split('/', 1)[1] not in models:
            b.sources.pop(key)
    if len(models) >= 2:
        b.models = list(models)[:MAX_MODELS]
        b.exact_model = None
        for m in b.models:
            b.sources.setdefault(f'models/{m}', dict(turn=turn, quote=(quote or '[models]')[:MAX_QUOTE]))
        return
    b.models = []
    if len(models) == 1:
        b.exact_model = models[0]
        b.sources['exact_model'] = dict(turn=turn, quote=(quote or '[models]')[:MAX_QUOTE])


def _model_said(c, message: str) -> str | None:
    """The model a change names when its words and numbers are the buyer's in this message, else None."""
    if not isinstance(c, Change) or c.field != 'exact_model' or c.op != 'set' or _common_refusal(c, message):
        return None
    v = _text_value(c.value) if c.value is not None else None
    if v is None or not _numbers(v) <= _said_numbers(c.quote):
        return None
    if not (_said(v, c.quote) or _translated(c.quote)):
        return None
    return v


def _apply_alternatives(out: Outcome, turn: int, changes: list, message: str) -> list:
    """Two or three models named as alternatives in this message ("A56 or A36", "compare the iPhone 15 and the
    Galaxy S24", "A56 wala A36") become the list's ``models``: each is searched and an offer counts only as one of them
    (weakness 4 after #610: the buyer asked for the A56 or the A36, Scout searched one and drifted to an A17). One model
    added with "or" to the model already held ("or the A36") adds it, when typed plainly. Returns the changes handled."""
    b = out.brief
    named = [(c, _model_said(c, message)) for c in changes]
    named = [(c, v) for c, v in named if v is not None]
    if not named or not _ALTERNATIVES.search(message or ''):
        return []
    held = list(b.models) or ([b.exact_model] if b.exact_model else [])
    values = list(dict.fromkeys(v for _, v in named))
    if len(values) >= 2:
        models = values
    elif held and _norm(values[0]) not in {_norm(m) for m in held}:
        c = named[0][0]
        if not _clearly_typed(message, c.quote, conditions=False):
            return []   # "or maybe the A36?": a question adds nothing; the reader's change goes the usual way
        models = held + values
    else:
        return []
    if len(models) > MAX_MODELS:
        for c, _ in named:
            out.refused.append((c, 'too_many_models'))
        return [c for c, _ in named]
    _keep_models(b, models, turn, ' / '.join(c.quote.strip() for c, _ in named))
    out.applied.extend(c for c, _ in named)
    return [c for c, _ in named]


def _prune_rejected_models(b: Brief, turn: int) -> None:
    """An alternative the buyer rejects by its words ("not the A36") leaves the list's alternatives."""
    if b.models:
        left = [m for m in b.models if not b.is_rejected(None, m)]
        if left != b.models:
            _keep_models(b, left, turn)


def _model_change(out: Outcome, c: Change, message: str) -> str | None:
    """An exact model. Its words and numbers must be the buyer's. A different model the buyer names replaces it (newest
    wins), unless the phrase is a question or a doubt ("is the 256GB in stock?"). Dropping the model, or only dropping
    words from it ("iPhone 16" for "iPhone 16 Pro 256GB"), widens what counts as the right product: Scout asks."""
    b = out.brief
    v = _text_value(c.value) if c.value is not None else None
    if c.value is not None and v is None:
        return 'bad_value'
    old = b.exact_model
    if v is not None:
        # "iPhone 16 128GB" then "actually 256GB" gives "iPhone 16 256GB", never "Pro Max".
        if not _numbers(v) <= _said_numbers(c.quote) | _numbers(old or ''):
            return 'number_not_in_quote'
        if not (_said(v, c.quote, old or '') or (_translated(c.quote) and not _new_tier(v, c.quote, b))):
            return 'model_words_not_said'
    if old is None:
        return None
    if v is None or _widens(old, v):
        out.want('widen_model', dict(field='exact_model', op='set', value=v))
        return 'loosening_asked'
    text, at, _ = _quote_at(message, c.quote)
    if at >= 0 and (W.is_question_at(text, at) or W.UNSURE.search(text[slice(*W.phrase_at(text, at))])):
        return 'question_not_a_change'
    return None


def _widens(old: str, new: str) -> bool:
    """The new exact model drops something the old one required. Only numbers may be swapped for other numbers
    ("128GB" for "256GB", "15" for "16"): a different variant the buyer names. Dropping any word ("Pro"), or a number
    with nothing in its place ("any storage"), widens what counts as the right product."""
    a, b = _tokens(old), _tokens(new)
    dropped, added = a - b, b - a
    if not dropped:
        return False
    if any(not re.search(r'\d', t) for t in dropped):
        return True
    return len([t for t in added if re.search(r'\d', t)]) < len(dropped)


# "Besides X", "other than X", "غير الـX", "ghayr X": asks for something else, never removes X by itself.
_OTHER_THAN = re.compile(r"\b(?:other\s+than|besides|apart\s+from|aside\s+from|except(?:\s+for)?|instead\s+of)\b|"
                         r"(?<!\w)(?:غير|سوى|عدا|بدل)\s*(?:ال|الـ|هيدا|هيدي|هاي|هول)?|"
                         r"\b(?:ghayr|gher|8er|8eir|ghér|siwa|badal)\b", re.IGNORECASE)


def _other_than_question(c: Change, message: str) -> bool:
    """The rejection's words come from a question asking for something other than the offer ("is there another option
    besides the AOC?", "في خيار تاني غير الـAOC؟"): the buyer asks for more options, and has not said they don't want
    that one (#626 G17 after the weakness 1-4 fixes: the reader read it as a rejection and both cards were gone)."""
    quote = c.quote if isinstance(c.quote, str) else ''
    msg, at, end = _quote_at(message, quote)
    if at < 0:
        return False
    p0, p1 = W.phrase_at(msg, at)
    phrase = msg[min(p0, at):max(p1, end)]
    return bool(_OTHER_THAN.search(phrase)) and W.is_question_at(msg, at)


def _apply_rejection(out: Outcome, c: Change, offers: Mapping, source: dict, message: str) -> str | None:
    """A typed rejection is stricter and applies at once; an undo needs the buyer's clear words naming the offer.
    A question asking for something other than an offer is not a rejection of it (``_other_than_question``)."""
    b = out.brief
    v = c.value
    if not isinstance(v, Mapping) or not _valid_rejection(dict(v)):
        return 'bad_value'
    if c.op == 'add' and _other_than_question(c, message):
        return 'not_a_rejection'
    v = dict(v)
    if 'offer' in v and v['offer'] not in offers:
        return 'unknown_offer'
    if 'offer' in v and v['scope'] in ('brand', 'model'):
        title = str(offers[v['offer']].get('title', '')).split()
        words = ' '.join(title[:1] if v['scope'] == 'brand' else model_words(title)).strip()
        if not words:
            return 'bad_value'
        v = dict(words=words, scope=v['scope'])   # "no HP" with the HP card named: every HP offer, not one card
    if 'words' in v and c.op == 'add':
        # Stricter: never lost. Words the buyer did not say are dropped; what they did say still rejects ("not the S24
        # Ultra" read as "Galaxy S24 Ultra" keeps "S24 Ultra"). An Arabic-script quote is checked by its numbers.
        words = v['words'].strip()
        titles = ' '.join(str(o.get('title', '')) for o in offers.values())
        if not (_said(words, c.quote, titles) or (_translated(c.quote) and _numbers(words) <= _said_numbers(c.quote))):
            said = [w for w in words.split() if _said(w, c.quote, titles) and (w.lower() not in GENERIC)]
            if not said or not any(re.search(r'\d', w) or len(w) >= 3 for w in said):
                return 'rejection_words_not_said'
            words = ' '.join(said)
        v['words'] = words
    key = _reject_key(v)
    existing = [r for r in b.rejected if _reject_key(r) == key]
    if c.op == 'remove':
        if not existing:
            return 'not_in_list'
        out.want('undo', dict(field='rejected', op='remove', value=existing[0]))
        return 'loosening_asked'   # bringing an offer back is looser: Scout asks, naming it
    if existing:
        return None
    b.rejected.append(v)
    if 'offer' in v:
        b.liked = [o for o in b.liked if o != v['offer']]
        if b.chosen == v['offer']:
            b.chosen = None
    b.sources[f'rejected/{key}'] = source
    return None


def _apply_requirement(out: Outcome, c: Change, source: dict, message: str) -> str | None:
    """Hard needs reject offers, so their words must be the buyer's own; dropping one needs clear words."""
    b = out.brief
    v = c.value
    items = b.requirements
    if c.op == 'add':
        if not isinstance(v, Mapping) or set(v) != {'text', 'hard'} or not isinstance(v['hard'], bool):
            return 'bad_value'
        text = _text_value(v['text'])
        if text is None:
            return 'bad_value'
        hard = v['hard']   # stricter: a hard need applies as read; the buyer sees it and can remove it
        found = [r for r in items if _norm(r['text']) == _norm(text)]
        if found:
            found[0]['hard'] = found[0]['hard'] or hard   # never softened: dropping a hard need is asked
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
        if found[0]['hard']:
            # Replacing a hard need can loosen it ("16GB" -> "8GB", "RAM"): never from typed words; Scout asks.
            if not (_said(new, c.quote) or _translated(c.quote)):
                return 'requirement_words_not_said'
            out.want('replace_need', dict(field='requirements', op='replace', value=dict(**{'from': found[0]['text'],
                                                                                           'to': new})))
            return 'loosening_asked'
        b.sources.pop(f'requirements/{found[0]["text"]}', None)
        found[0]['text'] = new
        b.sources[f'requirements/{new}'] = source
        return None
    text = _text_value(v['text'] if isinstance(v, Mapping) and set(v) == {'text'} else v)
    found = [r for r in items if text and _norm(r['text']) == _norm(text)]
    if not found:
        return 'not_in_list'
    if found[0]['hard']:
        out.want('drop_need', dict(field='requirements', op='remove', value=dict(text=found[0]['text'])))
        return 'loosening_asked'   # dropping a hard need is looser: Scout asks
    items.remove(found[0])
    b.sources.pop(f'requirements/{found[0]["text"]}', None)
    return None


def _apply_maximum(out: Outcome, turn: int, message: str, changes: list[Change], budget_asked: bool = False) -> None:
    """The hard maximum. A first or lower maximum is stricter and applies at once, even from a question: a lost limit
    is the danger. A raise stated plainly in dollars applies at once too; a raise asked, doubted or under a condition,
    and every removal, is asked with one tap. An amount the message writes in Lebanese pounds is never converted: Scout
    asks for dollars."""
    b = out.brief
    code_max = _code_max(message)
    proposed = None      # the amount the reader's change set, or 'remove'
    set_now: list[tuple[Decimal, Change]] = []

    for c in changes:
        if c.value is None:                                   # remove the maximum
            if b.max_usd is None:
                out.refused.append((c, 'not_in_list'))
            else:
                out.refused.append((c, 'loosening_asked'))
                out.want('remove_max', dict(field='max_usd', op='set', value=None))
            continue
        amount = _money(c.value)
        usd_or_plain = {a.value for a in W.amounts(c.quote) if a.currency != 'LBP'}
        if amount is not None and (_site_lbp(message, amount) or (_only_lbp(c.quote) and amount not in usd_or_plain)):
            out.refused.append((c, 'lbp_not_converted'))       # never converted: ask for USD
            out.want('budget_usd')
            continue
        if amount is None or amount > MAX_AMOUNT or not _money_ok(_mtext(amount)):
            if _only_lbp(c.quote) or _only_lbp(message):
                out.want('budget_usd')
            out.refused.append((c, 'bad_value'))   # also more than two decimals ("999.999")
            continue
        if not _amount_said(amount, c.quote):
            out.refused.append((c, 'amount_not_in_quote'))
            continue
        held = _money(b.max_usd) if b.max_usd is not None else None
        # The answer to Scout's own open budget question ("what is your new maximum?") is the buyer's choice of
        # maximum, so it applies even when it is higher.
        # A raise the buyer states plainly in dollars applies at once (4 Dec 2026), shown as "Max $X (was $Y)" with an
        # undo; a raise asked, doubted or under a condition is asked with one tap.
        if held is None or amount <= held or (budget_asked and not _negated(message)) \
                or _clearly_typed(message, c.quote, conditions=True):
            b.max_usd = _mtext(amount)
            b.sources['max_usd'] = dict(turn=turn, quote=c.quote.strip())
            out.applied.append(c)
            set_now.append((amount, c))
            proposed = amount
        else:
            out.refused.append((c, 'loosening_asked'))
            out.want('raise_max', dict(field='max_usd', op='set', value=_mtext(amount)))

    # Two maximums in one message ("under $900 or go to $1300"): the stricter holds and Scout asks about the other.
    if len({a for a, _ in set_now}) > 1:
        low, low_c = min(set_now, key=lambda x: x[0])
        high = max(a for a, _ in set_now)
        b.max_usd = _mtext(low)
        b.sources['max_usd'] = dict(turn=turn, quote=low_c.quote.strip())
        proposed = low
        out.want('raise_max', dict(field='max_usd', op='set', value=_mtext(high)))

    # Code reads a stricter maximum than the list holds, which the reader missed: Scout asks ("Set your maximum to
    # $500?") and a "yes" applies it. Code never changes the list on its own reading: phrases about minimums, other
    # shops, offers and installments are too many to list (review round 5), and a wrong lower limit hides offers.
    if code_max is not None and not (isinstance(proposed, Decimal) and proposed <= code_max):
        held = _money(b.max_usd) if b.max_usd is not None else None
        if held is None or code_max < held:
            out._wanted = None   # this question comes first: it may guard a hard limit
            out.want('check_max', dict(field='max_usd', op='set', value=_mtext(code_max)))


# ---------------------------------------------------------------------------------------------------------
# Clicks


def apply_action(brief: Brief, turn: int, action: dict, offers=frozenset()) -> Outcome:
    """A buyer click: like, reject, undo_reject, choose (an offer id in ``offers``) or remove_chip.

    A click is the buyer's own action, so it needs no quote. Removing the maximum asks "sure?" first (``confirmed:
    true`` removes it). New only is not a chip that can be removed. ``offers`` may map ids to cards with a title: then
    "not this brand" or "not this model" rejects the brand or model by its words, as a typed rejection does."""
    out = Outcome(brief=copy.deepcopy(brief))
    b = out.brief
    b.pending = None
    kind = action.get('type') if isinstance(action, dict) else None
    source = dict(turn=turn, quote=f'[{kind}]')
    if kind in ('like', 'reject', 'undo_reject', 'choose'):
        offer = action.get('offer')
        if not isinstance(offer, str) or not OFFER_ID.fullmatch(offer) or offer not in offers:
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
            b.rejected = [r for r in b.rejected if r.get('offer') != offer] + [dict(offer=offer, scope='listing')]
            if scope in ('brand', 'model'):
                title = str((offers.get(offer) or {}).get('title', '') if isinstance(offers, Mapping) else '').split()
                words = ' '.join(title[:1] if scope == 'brand' else model_words(title)).strip()
                if not words:
                    raise BriefError('a brand or model rejection needs the card\'s title')
                rej = dict(words=words, scope=scope)
                if all(_reject_key(r) != _reject_key(rej) for r in b.rejected):
                    b.rejected.append(rej)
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
        elif prefix == 'models' and value in b.models:
            _keep_models(b, [m for m in b.models if m != value], turn)   # fewer alternatives: stricter, at once
        else:
            raise BriefError('unknown chip')
        b.sources.pop(key, None)
    else:
        raise BriefError('unknown chip')
    return out
