"""The buyer's list ("brief") in a Scout conversation, and the code rules that guard it (#582, task 1.2).

Design: `docs/conversation-design.md`, section 2. The brief is what the buyer has asked for so far: product,
uses, a hard maximum, a target price, new or used, needs, preferences, order, and their reactions to offers.
Every field keeps the turn and the buyer's exact words that set it.

The reader (a model call, #585) only *proposes* changes, each with a quote from the buyer's message. Code in
this module decides whether a change counts:

- the quote must be in this buyer message, and every number in the value must be in the quote;
- "under", "up to", "max" (and their Arabic and Arabizi forms) make a hard maximum; "around" is a target and
  never removes a maximum; raising or removing a maximum must be explicit in this turn, otherwise Scout asks;
- a maximum in LBP is never converted: Scout asks for USD;
- used items open only with the buyer's explicit acceptance, or "yes" to a used question asked just before;
  a refusal or "only new" closes them at once, whatever the reader proposes;
- "yes" and "no" count only as answers to the one pending question, matched by code against a fixed list;
- if code reads a maximum the reader missed, or a different one, Scout asks and the stricter one holds meanwhile.

Scout's own words never enter the brief. Nothing here calls a model, a shop or a database. Money is Decimal
text; an unknown amount is None, never zero.
"""
from __future__ import annotations

import copy
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from app.scout.order import ORDERS, requested_order
from app.scout.verify import (BUDGET_LEAD, BUDGET_TRAIL, BUDGET_WORDS, _ARABIC_DOLLAR, _EASTERN_DIGITS,
                              currency_amounts, hard_budget, used_said)

SUBJECTS = ('phone', 'laptop', 'tablet', 'monitor', 'headphones')
CONDITIONS = ('new_only', 'used_ok')
REJECT_SCOPES = ('listing', 'model', 'brand')
LANGUAGES = ('en', 'ar', 'arabizi')
# Questions Scout may have pending. Used and maximum questions are written by code; a soft question may be
# worded by the model but a "yes" to it can change only a preference or a use.
QUESTION_KINDS = ('use', 'budget', 'budget_usd', 'used', 'raise_max', 'remove_max', 'check_max', 'soft', 'clarify')
CHANGE_FIELDS = ('subject', 'exact_model', 'use', 'max_usd', 'target_usd', 'condition', 'requirement',
                 'preference', 'order')
LIST_FIELDS = ('use', 'requirement', 'preference')
MAX_QUOTE = 300
MAX_ITEM = 120
MAX_ITEMS = 12
OFFER_ID = re.compile(r'^o[1-9]\d{0,3}$')
QUESTION_ID = re.compile(r'^q[1-9]\d{0,3}$')

# "Around $800", "7awale 800$", "حوالي 800": a target, not a maximum.
AROUND = re.compile(r'\b(?:around|about|approx\w*|roughly|ish|give or take|more or less|close to|7awale|7awali|'
                    r'ta2riban|taqriban)\b|~|(?:حوالي|حوالى|تقريبا|تقريباً)(?!\w)', re.IGNORECASE)
# A raise or a change of the maximum stated in this turn: "can go to $1200", "make it 600", "khalliha 600$".
RAISE = re.compile(r"\b(?:raise|increase|stretch|extend|bump|higher|more|go(?:ing)?\s+(?:up\s+)?to|up\s+to|"
                   r"make\s+it|change\s+it\s+to|instead|new\s+(?:max|budget|limit)|"
                   r"etla3|tla3|zid|zeed|a3la|khalli(?:ha|h|ya)?|7otta|7ot)\b|(?:ارفع|زيد|زيّد|خليها|خلّيها|أعلى|اعلى|لحد)(?!\w)",
                   re.IGNORECASE)
# The buyer drops the maximum: "no budget", "price doesn't matter", "ma fi budget", "السعر مش مهم".
REMOVE_MAX = re.compile(r"\b(?:no|any|without\s+a?|remove\s+the|drop\s+the|forget\s+the)\s+(?:budget|limit|max(?:imum)?|"
                        r"price\s+limit)\b|\b(?:budget|price)\s+(?:doesn't|does\s+not|don't)\s+matter\b|\bany\s+price\b|"
                        r"\b(?:ma\s+fi|mafi|bala|bidoun)\s+(?:budget|7add|limit)\b|\b(?:budget|el\s?si3r)\s+(?:mesh|mish|msh)\s+"
                        r"(?:mhem|muhim|mhim)\b|(?:بلا|بدون|ما في)\s+(?:ميزانية|حد)(?!\w)|(?:السعر|الميزانية)\s+(?:مش|غير)\s+مهم\w*",
                        re.IGNORECASE)
# Answers to a pending yes/no question (the whole message, give or take a polite word).
YES = ('yes', 'yeah', 'yep', 'yup', 'sure', 'of course', 'yes please', 'eh', 'ee', 'eyh', 'aywa', 'aywah', 'akid',
       'akeed', 'tab3an', 'eh akid', 'نعم', 'اي', 'إي', 'ايه', 'إيه', 'أيوه', 'ايوه', 'ايوا', 'أكيد', 'اكيد', 'طبعا',
       'طبعاً')
NO = ('no', 'nope', 'nah', 'not really', 'la', 'la2', 'la ma baddi', 'la2 ma baddi', 'لا', 'لأ', 'كلا', 'لا ما بدي')
POLITE = ('please', 'thanks', 'thank you', 'shukran', 'merci', 'fine', '3ade', '3adi', 'شكرا', 'شكراً', 'عادي')
_PUNCT = re.compile(r'[^\w\s]', re.UNICODE)
_NUMBER = re.compile(r'\d+(?:[.,]\d+)*')
_TOKEN = re.compile(r'\w+', re.UNICODE)
_UNIT_AFTER = re.compile(r'^\s?(?:gb|tb|mb|inch|in\b|"|hz|kg|g\b|mah|w\b|mm|cm|%|k\b)', re.IGNORECASE)


class BriefError(ValueError):
    """A stored brief, a question or an action that breaks the rules (a bug or a tampered file)."""


@dataclass(frozen=True)
class Change:
    """One change the reader proposes. ``quote`` is the buyer's exact words in this message.

    ``field`` is one of CHANGE_FIELDS. ``op`` is 'set' for single fields and 'add' or 'remove' for use,
    requirement and preference. ``value`` is text (money as Decimal text, None removes); ``hard`` is for
    requirements only."""
    field: str
    value: str | None
    quote: str
    op: str = 'set'
    hard: bool = False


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
    rejected: list[dict] = field(default_factory=list)       # {'offer': 'o2', 'scope': 'listing'|'model'|'brand'}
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
        brief = cls(**data)
        if pending is not None:
            if not isinstance(pending, dict) or set(pending) - {'id', 'kind', 'turn', 'change', 'previous'}:
                raise BriefError('bad pending question')
            brief.pending = Question(**pending)
        validate(brief)
        return brief

    # -- views ------------------------------------------------------------------------------------------
    def checker_text(self) -> str:
        """The request text the offer checker reads, built only from the brief as it stands.

        The exact model and hard requirements are buyer words (their words are checked against the buyer's
        quotes); the maximum and a used opt-in are fixed code wording, so the checker parses them the same
        way every time. A replaced "128GB" or "$1000", a withdrawn opt-in and all of Scout's words stay out."""
        lines = []
        if self.exact_model:
            lines.append(self.exact_model)
        lines += [r['text'] for r in self.requirements if r['hard']]
        if self.max_usd is not None:
            lines.append(f'under ${self.max_usd}')
        if self.condition == 'used_ok':
            lines.append('used is fine')
        return '\n'.join(lines)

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
        out += [dict(key=f'requirement/{r["text"]}', text=r['text'], removable=True) for r in self.requirements]
        out += [dict(key=f'preference/{p}', text=p, removable=True) for p in self.preferences]
        out += [dict(key=f'rejected/{r["offer"]}', text=f'Not {r["offer"]}', removable=True) for r in self.rejected]
        return out


@dataclass
class Outcome:
    """What a buyer turn did to the brief: the new brief, the changes that counted, the ones refused with a
    reason code, and at most one question Scout must ask (also stored as ``brief.pending``)."""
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
    return {n.replace(',', '').rstrip('0').rstrip('.') if '.' in n.replace(',', '') else n.replace(',', '')
            for n in _NUMBER.findall(_norm(text))}


def _tokens(text: str) -> set[str]:
    return {t[:-1] if len(t) > 3 and t.endswith('s') else t for t in _TOKEN.findall(_norm(text))}


def _is_question(text: str) -> bool:
    return _norm(text).rstrip().endswith(('?', '؟'))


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


def _has_lbp(quote: str) -> bool:
    text = unicodedata.normalize('NFKC', quote).translate(_EASTERN_DIGITS)
    return any(cur == 'LBP' for _, cur, _, _ in currency_amounts(text))


def _ceiling_word(quote: str) -> bool:
    text = _ARABIC_DOLLAR.sub('USD', unicodedata.normalize('NFKC', quote).translate(_EASTERN_DIGITS))
    return bool(BUDGET_WORDS.search(text) or BUDGET_LEAD.search(text) or BUDGET_TRAIL.search(text)
                or hard_budget(text) is not None)


def _answer(message: str) -> str | None:
    """'yes' or 'no' when the whole message is one (a polite word may follow), else None."""
    words = _PUNCT.sub(' ', _norm(message)).split()
    for n in range(len(words), 0, -1):
        head, tail = ' '.join(words[:n]), words[n:]
        if all(w in {p for q in POLITE for p in q.split()} for w in tail):
            if head in YES:
                return 'yes'
            if head in NO:
                return 'no'
    return None


# ---------------------------------------------------------------------------------------------------------
# Validation of a stored brief


def validate(brief: Brief) -> None:
    """Raise BriefError if the brief breaks a structural rule."""
    def money_ok(v):
        return v is None or (isinstance(v, str) and _money(v) is not None and ',' not in v)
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
        (brief.order is None or brief.order in ORDERS, 'order'),
        (isinstance(brief.rejected, list) and all(
            isinstance(r, dict) and set(r) == {'offer', 'scope'} and OFFER_ID.match(str(r['offer']))
            and r['scope'] in REJECT_SCOPES for r in brief.rejected), 'rejected'),
        (isinstance(brief.liked, list) and all(isinstance(o, str) and OFFER_ID.match(o) for o in brief.liked), 'liked'),
        (brief.chosen is None or (isinstance(brief.chosen, str) and OFFER_ID.match(brief.chosen)), 'chosen'),
        (brief.language in LANGUAGES, 'language'),
        (isinstance(brief.questions_asked, int) and brief.questions_asked >= 0, 'questions_asked'),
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
    if not (isinstance(q.id, str) and QUESTION_ID.match(q.id)) or q.kind not in QUESTION_KINDS:
        raise BriefError('bad question id or kind')
    if not isinstance(q.turn, int) or q.turn < 0:
        raise BriefError('bad question turn')
    p = q.previous
    if p is not None:
        source = p.get('source') if isinstance(p, dict) else None
        if (q.kind != 'check_max' or set(p) - {'value', 'source'}
                or not (p.get('value') is None or (isinstance(p['value'], str) and _money(p['value']) is not None
                                                  and ',' not in p['value']))
                or not (source is None or (isinstance(source, dict) and set(source) == {'turn', 'quote'}
                                           and isinstance(source['turn'], int) and isinstance(source['quote'], str)
                                           and len(source['quote']) <= MAX_QUOTE))):
            raise BriefError('bad previous value')
    c = q.change
    if q.kind in ('use', 'budget', 'budget_usd', 'clarify'):
        if c is not None:
            raise BriefError(f'a {q.kind} question is open: it proposes no change')
        return
    if not isinstance(c, dict) or set(c) - {'field', 'value', 'op'}:
        raise BriefError('a yes/no question needs one change')
    fieldname, value = c.get('field'), c.get('value')
    if q.kind == 'used' and (fieldname, value) != ('condition', 'used_ok'):
        raise BriefError('a used question can only open used items')
    if q.kind in ('raise_max', 'check_max') and (fieldname != 'max_usd' or _money(value) is None):
        raise BriefError('a maximum question needs an amount')
    if q.kind == 'remove_max' and (fieldname, value) != ('max_usd', None):
        raise BriefError('a remove question removes the maximum')
    if q.kind == 'soft' and (fieldname not in ('preference', 'use') or not isinstance(value, str)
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
            key = 'use' if c['field'] == 'use' else 'preferences'
            items = getattr(brief, key)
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


def apply_turn(brief: Brief, turn: int, message: str, changes: list[Change] = ()) -> Outcome:
    """Apply one typed buyer message and the reader's proposed changes. Returns a new brief; the input brief
    is not modified. Clicks and chip removals go through ``apply_action`` instead."""
    out = Outcome(brief=copy.deepcopy(brief))
    b = out.brief
    pending, b.pending = b.pending, None
    asked_just_before = pending is not None and pending.turn == turn - 1

    # 1. "Yes" or "no" answers only the one pending question.
    if pending is not None and pending.change is not None and asked_just_before:
        out.answered = _answer(message)
        if out.answered:
            _apply_answer(b, pending, turn, message, out.answered)
            for c in changes:
                out.refused.append((c, 'answered_pending_question'))
            return out

    budget_asked = asked_just_before and pending.kind in ('budget', 'budget_usd')
    max_changes = []
    for c in changes:
        reason = _common_refusal(c, message, b)
        if reason:
            out.refused.append((c, reason))
            continue
        if c.field == 'max_usd':
            max_changes.append(c)
            continue
        reason = _apply_simple(b, turn, c)
        if reason:
            out.refused.append((c, reason))
        else:
            out.applied.append(c)

    # 2. The maximum: the reader's proposal against what code reads in the message.
    _apply_maximum(out, turn, message, max_changes, budget_asked)

    # 3. Used items: a refusal or "only new" closes them whatever the reader proposed; an acceptance the
    #    reader missed is asked about, never applied.
    said = used_said(message)
    if said is False and b.condition == 'used_ok':
        b.condition = 'new_only'
        b.sources['condition'] = dict(turn=turn, quote=message.strip()[:MAX_QUOTE])
    elif said is True and b.condition == 'new_only':
        out.want('used', dict(field='condition', value='used_ok'))
    if out._wanted is not None:
        out.ask = ask(b, out._wanted[0], turn, out._wanted[1], out._wanted[2])
    return out


def _common_refusal(c: Change, message: str, b: Brief) -> str | None:
    if not isinstance(c, Change) or c.field not in CHANGE_FIELDS:
        return 'unknown_field'
    if c.op not in (('add', 'remove') if c.field in LIST_FIELDS else ('set',)):
        return 'bad_op'
    if not isinstance(c.quote, str) or not c.quote.strip() or len(c.quote) > MAX_QUOTE:
        return 'no_quote'
    if _norm(c.quote) not in _norm(message):
        return 'quote_not_in_message'
    if c.value is not None and (not isinstance(c.value, str) or len(c.value) > MAX_ITEM or not c.value.strip()):
        return 'bad_value'
    if c.value is not None and c.field != 'exact_model':
        if not _numbers(c.value) <= _numbers(c.quote):
            return 'number_not_in_quote'
    return None


def _apply_simple(b: Brief, turn: int, c: Change) -> str | None:
    """Every field but the maximum. Returns a refusal reason, or None when applied (newest wins)."""
    source = dict(turn=turn, quote=c.quote.strip())
    v = c.value.strip() if isinstance(c.value, str) else None
    if c.field == 'subject':
        if v is not None and v not in SUBJECTS:
            return 'not_a_category'
        b.subject = v
    elif c.field == 'exact_model':
        if v is not None:
            # Every word of the model must be the buyer's: in this quote or in the model it replaces
            # ("iPhone 16 128GB" then "actually 256GB" gives "iPhone 16 256GB", never "Pro Max").
            allowed = _tokens(c.quote) | _tokens(b.exact_model or '')
            if not _tokens(v) <= allowed:
                return 'model_words_not_said'
        b.exact_model = v
    elif c.field == 'target_usd':
        amount = _money(v) if v is not None else None
        if v is not None and (amount is None or amount not in _usd_amounts(c.quote)):
            return 'amount_not_in_quote'
        if v is not None and _has_lbp(c.quote) and not any(cur == 'USD' for _, cur, _, _ in currency_amounts(c.quote)):
            return 'lbp_not_converted'
        b.target_usd = None if amount is None else _mtext(amount)
    elif c.field == 'condition':
        if v not in CONDITIONS:
            return 'bad_value'
        if v == 'used_ok' and not (used_said(c.quote) is True):
            return 'not_an_opt_in'   # questions, refusals, "I own a used one" never open it
        b.condition = v
    elif c.field == 'order':
        # The order must be one code reads in the quote itself ("cheapest", "longest warranty").
        if v is not None and (v not in ORDERS or getattr(requested_order(c.quote), 'key', None) != v):
            return 'order_not_said'
        b.order = v
    else:   # use, requirement, preference
        if v is None:
            return 'bad_value'
        if c.field == 'requirement':
            if c.op == 'add' and c.hard and not _tokens(v) <= _tokens(c.quote):
                return 'requirement_words_not_said'   # a hard need rejects offers: only the buyer's words
            items = b.requirements
            found = [r for r in items if _norm(r['text']) == _norm(v)]
            if c.op == 'remove':
                if not found:
                    return 'not_in_list'
                items.remove(found[0])
                b.sources.pop(f'requirement/{found[0]["text"]}', None)
                return None
            if found:
                found[0]['hard'] = bool(c.hard)
            elif len(items) >= MAX_ITEMS:
                return 'list_full'
            else:
                items.append(dict(text=v, hard=bool(c.hard)))
            b.sources[f'requirement/{v}'] = source
            return None
        items = b.use if c.field == 'use' else b.preferences
        found = [x for x in items if _norm(x) == _norm(v)]
        if c.op == 'remove':
            if not found:
                return 'not_in_list'
            items.remove(found[0])
            b.sources.pop(f'{c.field}/{found[0]}', None)
            return None
        if not found:
            if len(items) >= MAX_ITEMS:
                return 'list_full'
            items.append(v)
        b.sources[f'{c.field}/{found[0] if found else v}'] = source
        return None
    key = c.field
    if getattr(b, key) is None:
        b.sources.pop(key, None)
    else:
        b.sources[key] = source
    return None


def _apply_maximum(out: Outcome, turn: int, message: str, changes: list[Change], budget_asked: bool) -> None:
    b = out.brief
    current = _money(b.max_usd) if b.max_usd is not None else None
    previous = dict(value=b.max_usd, source=b.sources.get('max_usd'))
    code_max = None if _is_question(message) else hard_budget(message)
    proposed = None      # (amount or 'remove', change)

    for c in changes:
        if c.value is None:                                   # remove the maximum
            if REMOVE_MAX.search(c.quote):
                b.max_usd = None
                b.sources.pop('max_usd', None)
                out.applied.append(c)
                proposed = 'remove'
            else:
                out.refused.append((c, 'removal_not_explicit'))
                if current is not None:
                    out.want('remove_max', dict(field='max_usd', value=None))
            continue
        amount = _money(c.value)
        if amount is None:
            out.refused.append((c, 'bad_value'))
            continue
        if _has_lbp(c.quote) and not any(cur == 'USD' for _, cur, _, _ in currency_amounts(c.quote)):
            out.refused.append((c, 'lbp_not_converted'))       # never converted: ask for USD
            out.want('budget_usd')
            continue
        if amount not in _usd_amounts(c.quote):
            out.refused.append((c, 'amount_not_in_quote'))
            continue
        if AROUND.search(c.quote) and not _ceiling_word(c.quote):
            # "Around 800" is a target. It never sets or removes a maximum.
            b.target_usd = _mtext(amount)
            b.sources['target_usd'] = dict(turn=turn, quote=c.quote.strip())
            out.refused.append((c, 'around_is_a_target'))
            continue
        clear = _ceiling_word(c.quote)
        if current is None:
            ok = clear or budget_asked
            reason, kind = 'needs_ceiling_word', 'check_max'
        elif amount <= current:
            ok = True                                          # a stricter or equal maximum always counts
        else:
            ok = clear or bool(RAISE.search(c.quote))           # a raise must be explicit in this turn
            reason, kind = 'raise_not_explicit', 'raise_max'
        if ok:
            b.max_usd = _mtext(amount)
            b.sources['max_usd'] = dict(turn=turn, quote=c.quote.strip())
            out.applied.append(c)
            proposed = amount
        else:
            out.refused.append((c, reason))
            out.want(kind, dict(field='max_usd', value=_mtext(amount)))

    # Code reads a maximum the reader missed, or a different one: the stricter holds meanwhile and Scout
    # asks whether code's reading is the maximum. "Yes" sets it; "no" puts back the maximum from before.
    if code_max is not None and proposed != code_max:
        held = _money(b.max_usd) if b.max_usd is not None else None
        stricter = code_max if held is None else min(code_max, held)
        if held != stricter:
            b.max_usd = _mtext(stricter)
            b.sources['max_usd'] = dict(turn=turn, quote=message.strip()[:MAX_QUOTE])
        out._wanted = None   # this question comes first: it guards a hard limit
        out.want('check_max', dict(field='max_usd', value=_mtext(code_max)), previous)


# ---------------------------------------------------------------------------------------------------------
# Clicks


def apply_action(brief: Brief, turn: int, action: dict, offers: set[str] = frozenset()) -> Outcome:
    """A buyer click: like, reject, undo_reject, choose (an offer id in ``offers``) or remove_chip.

    A click is the buyer's own action, so it needs no quote. Removing the maximum asks "sure?" first
    (``confirmed: true`` removes it). New only is not a chip that can be removed."""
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
            b.rejected = [r for r in b.rejected if r['offer'] != offer]
            if offer not in b.liked:
                b.liked.append(offer)
        elif kind == 'reject':
            scope = action.get('scope', 'listing')
            if scope not in REJECT_SCOPES:
                raise BriefError('bad reject scope')
            b.liked = [o for o in b.liked if o != offer]
            if b.chosen == offer:
                b.chosen = None
            b.rejected = [r for r in b.rejected if r['offer'] != offer] + [dict(offer=offer, scope=scope)]
        elif kind == 'undo_reject':
            b.rejected = [r for r in b.rejected if r['offer'] != offer]
        else:
            if any(r['offer'] == offer for r in b.rejected):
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
            out.ask = ask(b, 'remove_max', turn, dict(field='max_usd', value=None))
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
        elif prefix == 'preference' and value in b.preferences:
            b.preferences.remove(value)
        elif prefix == 'requirement' and any(r['text'] == value for r in b.requirements):
            b.requirements = [r for r in b.requirements if r['text'] != value]
        elif prefix == 'rejected' and any(r['offer'] == value for r in b.rejected):
            b.rejected = [r for r in b.rejected if r['offer'] != value]
        else:
            raise BriefError('unknown chip')
        b.sources.pop(key, None)
    else:
        raise BriefError('unknown chip')
    return out
