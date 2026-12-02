"""What Scout does with one buyer message or click (#585, tasks 3.2 and 3.3). Design: `docs/conversation-design.md`,
section 1 and the 2 Dec revision.

The API (#584) calls ``ScoutTurns.prepare`` in its quick lane, then runs the returned plan in the lane it names:

- ``prepare`` reads a typed message with the reader (one small model call, #585 task 3.1) and applies it to the list
  with code's rules (``conversation.apply_turn``), or applies a click (``apply_action``). It never searches.
- It then picks the first row that applies: a scope reply; a question (code's, or the reader's when the message is
  unclear); a fixed reply to a click, a choice or a thanks; a refine of the cards already checked (a rejection or a
  stricter limit with a suitable card left); otherwise a **search** with the list.
- The first message's search is today's evaluated search on the buyer's exact words (``first_search_request``), unless
  the request is broad with no budget: then code asks the budget first (revision row 2). Every later search sends the
  list (``checker_request``): the checker reads the maximum, used opt-in and identity words from it, the model sees
  earlier offers only as leads, and code leaves out every offer the buyer rejected (``agent.excluded_offers``).

Every reply here is written by code in the buyer's language (English, Arabic, Arabizi); only a search's summary is
model-written, and it passes the same claim checks as today. Nothing here buys, reserves or messages a shop.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
import uuid
from typing import Callable

from app.scout import scope as scope_gate
from app.scout.agent import listing_page
from app.scout.conversation import (Brief, BriefError, Change, Outcome, apply_action, apply_turn, ask, carry_language,
                                    checker_request, first_search_request, turn_scope)
from app.scout.conversation_reader import read_turn

TIERS_SHOWN = ('best', 'alternative')
# A search that fails, or reports no cost, may still have spent up to the turn's cap: counted, never zero.
SEARCH_CAP_USD = Decimal('1.00')
MAX_EARLIER_LEADS = 12
QUICK, SEARCH = 'quick', 'search'

# Fixed questions in the buyer's language. {amount}, {model}, {need}, {new}, {offer} come from the change asked.
QUESTIONS = {
    'budget': {'en': "What's the most you want to spend, in dollars?",
               'ar': 'شو أقصى مبلغ بدك تدفعه، بالدولار؟',
               'arabizi': 'Ade aktar shi baddak tedfa3, bel dollar?'},
    'budget_usd': {'en': 'I compare prices in US dollars. What is your maximum in dollars?',
                   'ar': 'بقارن الأسعار بالدولار. قديش أقصى مبلغ بالدولار؟',
                   'arabizi': 'Bqaren el as3ar bel dollar. Ade el max taba3ak bel dollar?'},
    'use': {'en': 'What will you mostly use it for?', 'ar': 'لشو رح تستعمله بالأكثر؟',
            'arabizi': 'La shu bado yeste3mlo aktar shi?'},
    'used': {'en': 'Should I include used or refurbished offers too?',
             'ar': 'بتحب ضيف عروض مستعملة أو مجددة كمان؟',
             'arabizi': 'Baddak zid 3orod mosta3mal aw refurbished kamen?'},
    'raise_max': {'en': 'Raise your maximum to ${amount}?', 'ar': 'رفّع الحد الأقصى لـ {amount}$؟',
                  'arabizi': 'Ballesh el max la {amount}$?'},
    'check_max': {'en': 'Set your maximum to ${amount}?', 'ar': 'خلّي الحد الأقصى {amount}$؟',
                  'arabizi': 'Khalli el max {amount}$?'},
    'remove_max': {'en': 'Remove your maximum price?', 'ar': 'شيل الحد الأقصى للسعر؟',
                   'arabizi': 'Shil el max lal se3er?'},
    'undo': {'en': 'Bring back {offer}?', 'ar': 'رجّع {offer}؟', 'arabizi': 'Rajje3 {offer}?'},
    'drop_need': {'en': 'Drop "{need}" from what you need?', 'ar': 'شيل "{need}" من الشروط؟',
                  'arabizi': 'Shil "{need}" men el shurut?'},
    'replace_need': {'en': 'Replace "{need}" with "{new}"?', 'ar': 'بدّل "{need}" بـ "{new}"؟',
                     'arabizi': 'Baddel "{need}" b "{new}"?'},
    'widen_model': {'en': 'Look for {model} instead of only the exact model?', 'ar': 'دوّر على {model} بدل الموديل بالضبط؟',
                    'arabizi': 'Dawwer 3a {model} badal el model bel zabet?'},
    'any_model': {'en': 'Look beyond the exact model you named?', 'ar': 'دوّر أبعد من الموديل اللي سمّيته؟',
                  'arabizi': 'Dawwer ab3ad men el model li sammeyto?'},
    'soft': {'en': 'Add "{need}" as a wish?', 'ar': 'ضيف "{need}" كأمنية؟', 'arabizi': 'Zid "{need}" ka amniye?'},
    'reference': {'en': 'Which option do you mean? Tap it or tell me its number.',
                  'ar': 'أي خيار بتقصد؟ كبسة عليه أو قلّي رقمه.',
                  'arabizi': 'Aya option ba2sod? Dos 3leh aw 2elle ra2mo.'},
    'clarify': {'en': 'Sorry, I did not get that. What would you like to change?',
                'ar': 'عذراً، ما فهمت. شو بدك تغيّر؟', 'arabizi': 'Sorry, ma fhemt. Shu baddak tghayyer?'},
}
YES_NO = {'en': ('Yes', 'No'), 'ar': ('نعم', 'لا'), 'arabizi': ('Eh', 'La2')}
REPLIES = {
    'failed': {'en': "I couldn't read that just now. Try again.", 'ar': 'ما قدرت إقرا رسالتك هلق. جرّب مرة تانية.',
               'arabizi': "Ma 2deret e2ra risaltak halla2. Jarreb kamen marra."},
    'thanks': {'en': "You're welcome. Tell me if you want to change anything.",
               'ar': 'أهلا وسهلا. قلّي إذا بدك تغيّر شي.', 'arabizi': 'Ahla w sahla. 2elle iza baddak tghayyer shi.'},
    'choose': {'en': "Good choice: {title} at {shop}. I checked it at {read_at}; the shop's page has the current price "
                     "(listed before delivery and VAT) and stock. Buy it on the shop's site: {url}",
               'ar': 'اختيار منيح: {title} عند {shop}. فحصته الساعة {read_at}؛ السعر الحالي (قبل التوصيل والضريبة) '
                     'والتوفر على صفحة المحل. اشتريه من موقع المحل: {url}',
               'arabizi': 'Ikhtiyar mni7: {title} 3and {shop}. Fa7asto el se3a {read_at}; el se3er el 7ali (2abel el '
                          'delivery wel TVA) wel stock 3a sahfet el ma7al. Eshtri men site el ma7al: {url}'},
    'refine': {'en': 'Updated your list. These cards still fit it, as checked earlier (not re-checked yet):',
               'ar': 'حدّثت لائحتك. هول بعدن مناسبين، متل ما فحصتهن قبل (ما رجعت فحصتهن بعد):',
               'arabizi': 'Hadasset el list. Hawdi ba3don mnes, metl ma fa7asthon 2abel (ma reje3t fa7asthon ba3d):'},
    'noted': {'en': 'Noted.', 'ar': 'تمام.', 'arabizi': 'Tamem.'},
    'rejected_choice': {'en': 'That one is on your "not this" list. Undo it first if you want it.',
                        'ar': 'هيدا من اللي رفضتهن. رجّعه أول إذا بدك ياه.',
                        'arabizi': 'Hayda men li rafadton. Rajj3o awwal iza baddak yeh.'},
    'out_of_scope': {'en': "I compare phones, laptops, tablets, monitors and headphones from shops in Lebanon. I can't "
                           "deliver, take orders or payment: buying happens on the shop's site.",
                     'ar': 'بقارن تلفونات ولابتوبات وتابلتات وشاشات وسماعات من محلات بلبنان. ما فيني وصّل أو آخد طلبات أو '
                           'دفع: الشرا بيصير على موقع المحل.',
                     'arabizi': "Bqaren telefonet, laptops, tablets, screens w headphones men ma7alet b Lebnen. Ma fiye "
                                "wassel aw e5od orders aw daf3: el shira bisir 3a site el ma7al."},
    'stopped': {'en': 'Stopped. Your list is kept.', 'ar': 'وقّفت. لائحتك محفوظة.', 'arabizi': 'Wa22aft. El list mahfouza.'},
    'search_failed': {'en': 'The search could not finish. Your list is kept; try again.',
                      'ar': 'ما قدر البحث يخلص. لائحتك محفوظة، جرّب مرة تانية.',
                      'arabizi': 'El ba7es ma 2eder yekhlas. El list mahfouza, jarreb kamen marra.'},
}
# Prices are on the cards, with the time each was read; a code reply never restates an earlier price as current
# (AGENTS.md evidence rule). Re-reading the cards before a refine is #587 task 4.2.
REFINE_LINE = {'en': '{number}. {title} at {shop} (checked {read_at})',
               'ar': '{number}. {title} عند {shop} (تم الفحص {read_at})',
               'arabizi': '{number}. {title} 3and {shop} (checked {read_at})'}


def _lang(brief: Brief) -> str:
    return brief.language if brief.language in ('en', 'ar', 'arabizi') else 'en'


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _money_text(value) -> str:
    d = Decimal(str(value))
    return f'{d:,.0f}' if d == d.to_integral_value() else f'{d:,.2f}'


def _offer_title(entry: dict) -> str:
    o = entry.get('offer') or {}
    return str(o.get('title') or '').strip()[:120]


def question_text(brief: Brief, conversation: dict) -> str:
    """The pending question in the buyer's language, filled from the change it proposes."""
    q = brief.pending
    lang = _lang(brief)
    kind = q.kind
    c = q.change or {}
    value = c.get('value')
    fill = {}
    if kind in ('raise_max', 'check_max'):
        fill['amount'] = _money_text(value)
    elif kind == 'undo':
        if isinstance(value, dict) and 'offer' in value:
            entry = (conversation.get('offers') or {}).get(value['offer'], {})
            fill['offer'] = f'{entry.get("number", "")}. {_offer_title(entry)}'.strip('. ') or value['offer']
        else:
            fill['offer'] = (value or {}).get('words', '')
    elif kind == 'drop_need':
        fill['need'] = (value or {}).get('text', '')
    elif kind == 'replace_need':
        fill['need'], fill['new'] = (value or {}).get('from', ''), (value or {}).get('to', '')
    elif kind == 'widen_model':
        if value is None:
            kind = 'any_model'
        fill['model'] = value or ''
    elif kind == 'soft':
        fill['need'] = value or ''
    return QUESTIONS.get(kind, QUESTIONS['clarify'])[lang].format(**fill)


def quick_replies(brief: Brief) -> list[dict]:
    """One-tap answers: Yes and No for a question that proposes one change."""
    q = brief.pending
    if q is None or q.change is None:
        return []
    yes, no = YES_NO[_lang(brief)]
    return [dict(text=yes, action=dict(type='answer', question=q.id, value='yes')),
            dict(text=no, action=dict(type='answer', question=q.id, value='no'))]


def card_rejected(brief: Brief, oid: str, entry: dict, conversation: dict | None = None) -> bool:
    """A card the buyer rejected: by its id, by brand or model words, by its stored state, or because it is the page of
    a rejected listing found again under another variant or query."""
    o = entry.get('offer') or {}
    if entry.get('state') == 'rejected' or brief.is_rejected(oid, str(o.get('title') or '')):
        return True
    page = listing_page(o.get('url'))
    if page is None or conversation is None:
        return False
    return any(listing_page((e.get('offer') or {}).get('url')) == page and brief.is_rejected(k, '')
               for k, e in (conversation.get('offers') or {}).items() if k != oid)


def suitable(brief: Brief, oid: str, entry: dict, conversation: dict | None = None) -> bool:
    """A card already checked that still fits the list: shown as a current option, not rejected, within the maximum,
    and new unless the buyer opted into used items. Its price and condition are those read when it was checked."""
    o = entry.get('offer') or {}
    if entry.get('state') != 'current' or o.get('tier') not in TIERS_SHOWN:
        return False
    if card_rejected(brief, oid, entry, conversation):
        return False
    if brief.max_usd is not None:
        price = o.get('price')
        if price is None or o.get('currency') not in (None, 'USD') or Decimal(str(price)) > Decimal(brief.max_usd):
            return False
    if brief.condition == 'new_only' and o.get('condition') in ('used', 'refurbished', 'open_box'):
        return False
    return True


def reader_offers(conversation: dict) -> list[dict]:
    """The cards the reader may refer to: current ones first, then earlier ones, by number."""
    rows = []
    for oid, entry in (conversation.get('offers') or {}).items():
        o = entry.get('offer') or {}
        rows.append(dict(id=oid, number=entry.get('number'), title=_offer_title(entry), price_usd=o.get('price'),
                         condition=o.get('condition'), _current=entry.get('state') == 'current'))
    rows.sort(key=lambda r: (not r['_current'], r['number'] or 0))
    return [{k: v for k, v in r.items() if k != '_current'} for r in rows]


def is_first(conversation: dict, n: int) -> bool:
    return not any(m.get('role') == 'scout' for m in conversation.get('messages') or [] if m.get('turn', 0) < n)


@dataclass
class Plan:
    """What ``prepare`` decided. ``run`` carries it out in its lane."""
    lane: str
    kind: str                     # ask | reply | refine | search | first_search | failed
    brief: Brief
    turn: int
    text: str | None = None
    reply: str | None = None
    shown: list[str] = field(default_factory=list)
    reading: dict | None = None
    spend: Decimal = Decimal('0')


class Prepared:
    """A prepared turn: ``lane`` is 'quick' or 'search'; ``run`` returns the turn's output for the API (#584)."""

    def __init__(self, turns: 'ScoutTurns', conversation: dict, plan: Plan):
        self._turns, self._conversation, self.plan = turns, conversation, plan
        self.lane = plan.lane
        self.search_allowance_usd: Decimal | None = None   # set by the API: what this search may spend

    @property
    def spend_usd(self) -> str:
        """What preparing cost (the reader's call), for the API's limits."""
        return format(self.plan.spend, 'f')

    def run(self, emit: Callable[[dict], None], cancelled: Callable[[], bool]) -> dict:
        return self._turns._run(self._conversation, self.plan, emit, cancelled, self.search_allowance_usd)


class ScoutTurns:
    """The turn runner the conversation API calls (``TurnRunner`` in `app/scout/conversation_api.py`).

    reader_provider: the model provider for the reader (one strict call per typed message).
    runner_factory: makes a search runner (a ``ScoutAgent``) for one search.
    reader_budget: optional callable(run_id) -> budget for the reader's ledger reservation."""

    def __init__(self, *, reader_provider, runner_factory: Callable[[], object], reader_budget=None, clock=utc_now,
                 design: str = 'A'):
        self.reader_provider = reader_provider
        self.runner_factory = runner_factory
        self.reader_budget = reader_budget
        self.clock = clock
        self.design = design

    # ------------------------------------------------------------------------------------------------ prepare
    def prepare(self, conversation: dict, turn: dict) -> Prepared:
        n = turn.get('n')
        brief = Brief.from_dict(conversation.get('brief') or Brief().to_dict())
        action, text = turn.get('action'), turn.get('text')
        if action is not None:
            plan = self._click(conversation, brief, n, action)
        else:
            plan = self._typed(conversation, brief, n, (text or '').strip())
        return Prepared(self, conversation, plan)

    def _click(self, conversation: dict, brief: Brief, n: int, action: dict) -> Plan:
        offers = conversation.get('offers') or {}
        kind = action.get('type') if isinstance(action, dict) else None
        if kind == 'show_options':
            return Plan(SEARCH, 'search', brief, n, text=None)
        if kind == 'answer':
            # A one-tap answer to the pending question: "yes"/"no", or an open question's value ("Studying").
            q = brief.pending
            if q is None or action.get('question') != q.id:
                raise BriefError('that question is no longer open')
            value = action.get('value')
            if not isinstance(value, str) or not value.strip():
                raise BriefError('an answer needs a value')
            changes = []
            if q.kind == 'use':
                changes = [Change('use', 'add', value.strip(), value.strip())]
            out = apply_turn(brief, n, value.strip(), changes, offers)
            return self._after(conversation, brief, out, n, value.strip(), reading=None, intent='reply')
        if kind == 'choose' and isinstance(action.get('offer'), str) and action['offer'] in offers:
            return self._choose(conversation, copy.deepcopy(brief), n, action['offer'])
        out = apply_action(brief, n, action, {k: dict(title=_offer_title(e)) for k, e in offers.items()})
        b = out.brief
        if out.ask is not None:
            return self._question(b, n, conversation)
        if kind == 'choose':
            return self._choose(conversation, b, n, action['offer'])
        if kind == 'reject' or kind == 'remove_chip':
            return self._refine_or_search(conversation, b, n, None)
        return Plan(QUICK, 'reply', b, n, reply=REPLIES['noted'][_lang(b)])

    def _typed(self, conversation: dict, brief: Brief, n: int, text: str) -> Plan:
        offers = reader_offers(conversation)
        recent = [m for m in conversation.get('messages') or [] if m.get('turn', 0) < n]
        budget = self.reader_budget(f'reader-{conversation.get("id", "x")}-{n}') if self.reader_budget else None
        tr = read_turn(self.reader_provider, brief, n, text, offers, recent, budget=budget)
        reading = dict(status=tr.reading.status, intent=tr.intent, references=tr.references,
                       calls=tr.reading.calls, applied=[_change_view(c) for c in tr.outcome.applied],
                       refused=[[_change_view(c), r] for c, r in tr.outcome.refused],
                       asked=tr.outcome.ask.kind if tr.outcome.ask else None)
        spend = _reader_spend(tr.reading.calls)
        first = is_first(conversation, n)
        if tr.reading.language in ('en', 'ar', 'arabizi') and tr.outcome.brief.language != tr.reading.language \
                and not first:
            tr.outcome.brief.language = tr.reading.language   # replies only: the reader sees Arabizi code may miss
        if tr.reading.failed:
            b = copy.deepcopy(brief)
            b.language = carry_language(brief.language if not first else None, text)
            if first:
                # The first search never needs the list: it is today's evaluated search on the buyer's words.
                return Plan(SEARCH, 'first_search', b, n, text=text, reading=reading, spend=spend)
            return Plan(QUICK, 'failed', b, n, reply=REPLIES['failed'][_lang(b)], reading=reading, spend=spend)
        plan = self._after(conversation, brief, tr.outcome, n, text, reading=reading, intent=tr.intent,
                           references=tr.references, question=tr.question, first=first)
        plan.spend += spend
        return plan

    def _after(self, conversation: dict, before: Brief, out: Outcome, n: int, text: str, *, reading, intent=None,
               references=(), question=None, first=False) -> Plan:
        b = out.brief
        lang = _lang(b)
        about_shown = bool(conversation.get('offers'))
        if first:
            gate = scope_gate.classify(text)
            if gate.answer_now:
                return Plan(SEARCH, 'first_search', b, n, text=text, reading=reading)   # today's code reply, no model
        else:
            gate = turn_scope(text, about_shown_offers=about_shown)
            if gate.answer_now:
                return Plan(QUICK, 'reply', b, n, reply=scope_gate.reply(gate, lang), reading=reading)
            if intent == 'out_of_scope' and not out.applied and out.ask is None:
                # Delivery, payment, chit-chat or another product kind the regex gate misses: code's reply, no search.
                return Plan(QUICK, 'reply', b, n, reply=REPLIES['out_of_scope'][lang], reading=reading)
        if out.ask is not None:
            return self._question(b, n, conversation, reading)
        if intent == 'unclear':
            kind = {'max_usd': 'budget', 'currency': 'budget_usd', 'reference': 'reference'}.get(question, 'clarify')
            ask(b, kind, n)
            return self._question(b, n, conversation, reading)
        if first:
            # Budget first (revision row 2): a broad request with no budget gets code's budget question, once. An
            # exact model, a link, "just show me" or a stated budget goes straight to today's search.
            broad = (b.exact_model is None and b.max_usd is None and b.target_usd is None
                     and intent == 'need' and 'http' not in text.lower())
            if broad and b.questions_asked == 0:
                ask(b, 'budget', n)
                return self._question(b, n, conversation, reading)
            return Plan(SEARCH, 'first_search', b, n, text=text, reading=reading)
        if intent == 'choose' and (b.chosen or references):
            oid = b.chosen or references[0]
            if oid in (conversation.get('offers') or {}):
                return self._choose(conversation, b, n, oid, reading)
        if intent == 'acknowledge' and not out.applied:
            return Plan(QUICK, 'reply', b, n, reply=REPLIES['thanks'][lang], reading=reading)
        if intent in ('feedback', 'reply') and out.applied and not any(
                c.field in ('subject', 'exact_model', 'use', 'requirements', 'preferences') for c in out.applied):
            return self._refine_or_search(conversation, b, n, text, reading)
        if out.answered == 'no':
            return Plan(QUICK, 'reply', b, n, reply=REPLIES['noted'][lang], reading=reading)
        if out.answered == 'yes':
            asked = before.pending.kind if before.pending is not None else None
            if asked in ('check_max', 'soft'):
                return self._refine_or_search(conversation, b, n, text, reading)   # stricter, or a wish
            return Plan(SEARCH, 'search', b, n, text=text, reading=reading)          # a looser list: search again
        return Plan(SEARCH, 'search', b, n, text=text, reading=reading)

    def _question(self, b: Brief, n: int, conversation: dict, reading=None) -> Plan:
        return Plan(QUICK, 'ask', b, n, reply=question_text(b, conversation), reading=reading)

    def _choose(self, conversation: dict, b: Brief, n: int, oid: str, reading=None) -> Plan:
        entry = (conversation.get('offers') or {}).get(oid) or {}
        o = entry.get('offer') or {}
        if card_rejected(b, oid, entry, conversation):
            if b.chosen == oid:
                b.chosen = None
            return Plan(QUICK, 'reply', b, n, reply=REPLIES['rejected_choice'][_lang(b)], reading=reading)
        if b.chosen != oid:
            try:
                b = apply_action(b, n, dict(type='choose', offer=oid), set(conversation.get('offers') or {})).brief
            except BriefError:
                return Plan(QUICK, 'reply', b, n, reply=QUESTIONS['reference'][_lang(b)], reading=reading)
        reply = REPLIES['choose'][_lang(b)].format(title=_offer_title(entry), shop=o.get('shop', ''),
                                                   read_at=entry.get('read_at', ''), url=o.get('url', ''))
        return Plan(QUICK, 'reply', b, n, reply=reply, shown=[oid], reading=reading)

    def _refine_or_search(self, conversation: dict, b: Brief, n: int, text: str | None, reading=None) -> Plan:
        """A rejection or a stricter limit: the checked cards that still fit, if any; otherwise a new search."""
        offers = conversation.get('offers') or {}
        left = sorted((oid for oid, e in offers.items() if suitable(b, oid, e, conversation)),
                      key=lambda k: offers[k].get('number', 0))
        if not left:
            return Plan(SEARCH, 'search', b, n, text=text, reading=reading)
        lang = _lang(b)
        lines = [REPLIES['refine'][lang]]
        for oid in left[:3]:
            e = offers[oid]
            o = e.get('offer') or {}
            lines.append(REFINE_LINE[lang].format(number=e.get('number'), title=_offer_title(e), shop=o.get('shop', ''),
                                                  read_at=e.get('read_at', '')))
        return Plan(QUICK, 'refine', b, n, reply='\n'.join(lines), shown=left[:3], reading=reading)

    # ---------------------------------------------------------------------------------------------------- run
    def _run(self, conversation: dict, plan: Plan, emit, cancelled, allowance: Decimal | None = None) -> dict:
        b = plan.brief
        lang = _lang(b)
        if plan.lane == QUICK:
            kind = 'question' if plan.kind == 'ask' else ('options' if plan.kind == 'refine' else 'answer')
            if plan.kind == 'failed':
                kind = 'notice'
            message = self._message(plan, kind, plan.reply, plan.shown, b)
            return self._output(b, [message], copy.deepcopy(conversation.get('offers') or {}), plan.spend, False, 0,
                                plan.reading)
        if cancelled():
            return self._output(b, [self._message(plan, 'notice', REPLIES['stopped'][lang], [], b)],
                                copy.deepcopy(conversation.get('offers') or {}), plan.spend, False, 0, plan.reading)
        run_id = f'scout-conv-{self.clock().strftime("%Y%m%dT%H%M%S")}-{uuid.uuid4().hex[:6]}'
        if plan.kind == 'first_search':
            request = first_search_request(plan.text or '', run_id, self.design)
        else:
            request = self.search_request(conversation, b, plan.text, run_id)
        emit(dict(kind='progress', step='searching'))
        runner = self.runner_factory()
        cap = SEARCH_CAP_USD if allowance is None else min(SEARCH_CAP_USD, Decimal(str(allowance)))
        inner_factory = getattr(runner, 'budget_factory', None)
        if inner_factory is not None:
            # Every model call reserves its worst case first; once the allowance is used up, further calls are refused
            # and the run ends with its honest fallback answer (#584 limits).
            runner.budget_factory = lambda run_id: _capped(inner_factory(run_id), cap)
        try:
            runner.on_event = lambda e: emit(dict(kind='progress', step='searching', detail=_progress(e)))
        except AttributeError:
            pass
        try:
            result = runner.run(request)
        except Exception:  # noqa: BLE001 - the buyer sees a fixed message; the list is kept
            # What the failed search spent is unknown: it counts at its whole allowance, never as zero.
            return self._output(b, [self._message(plan, 'notice', REPLIES['search_failed'][lang], [], b)],
                                copy.deepcopy(conversation.get('offers') or {}), plan.spend + cap, True, 0,
                                plan.reading)
        public = result.public() if hasattr(result, 'public') else dict(result)
        offers, shown = merge_offers(conversation.get('offers') or {}, public, b, self.clock())
        for oid in shown:
            emit(dict(kind='card', offer=oid))
        spent = public.get('spend') if isinstance(public.get('spend'), dict) else None
        if spent is None or spent.get('settled_usd') in (None, ''):
            spend = plan.spend + cap   # no cost reported: counted at its whole allowance, never zero
        else:
            spend = plan.spend + Decimal(str(spent['settled_usd'])) + Decimal(str(spent.get('uncertain_usd') or '0'))
        status = public.get('status')
        kind = 'question' if status == 'clarify' else ('options' if shown else 'answer')
        if plan.kind == 'first_search' and b.language is None:
            b.language = carry_language(None, plan.text or '')
        message = self._message(plan, kind, public.get('message') or '', shown, b, run_id=public.get('run_id'))
        return self._output(b, [message], offers, spend, True, int(public.get('retailer_requests') or 0), plan.reading,
                            run=public)

    def search_request(self, conversation: dict, b: Brief, latest: str | None, run_id: str) -> dict:
        """A later search: the list for the checker, the buyer's words still in force for the model, earlier offers
        as leads (never evidence) and what the buyer rejected (task 3.3)."""
        offers = conversation.get('offers') or {}
        earlier, excluded = [], []
        for oid, e in sorted(offers.items(), key=lambda kv: kv[1].get('number', 0)):
            o = e.get('offer') or {}
            row = dict(title=_offer_title(e), shop=o.get('shop'), url=o.get('url'))
            if card_rejected(b, oid, e, conversation):
                excluded.append(row)
            elif len(earlier) < MAX_EARLIER_LEADS:
                earlier.append(dict(row, price_usd=o.get('price'), read_at=e.get('read_at'),
                                    note='lead, not evidence: open it again before proposing it'))
        text = model_text(b) or (latest or '')
        request = checker_request(b, text, run_id, self.design)
        request['conversation'] = dict(latest_message=(latest or '')[:1500], earlier_offers=earlier, excluded=excluded,
                                       rejected_words=[r['words'] for r in b.rejected if 'words' in r])
        return request

    def _message(self, plan: Plan, kind: str, text: str, shown: list[str], b: Brief, run_id: str | None = None) -> dict:
        m = dict(turn=plan.turn, role='scout', kind=kind, text=text, offers=list(shown),
                 quick_replies=quick_replies(b) if kind == 'question' else [], at=_stamp(self.clock()))
        if run_id:
            m['run_id'] = run_id
        return m

    def _output(self, b: Brief, messages: list[dict], offers: dict, spend: Decimal, searched: bool, requests: int,
                reading, run: dict | None = None) -> dict:
        out = dict(brief=b.to_dict(), messages=messages, offers=offers, spend_usd=format(spend, 'f'), searched=searched,
                   shop_requests=requests, notice=None, reading=reading)
        if run is not None:
            out['run'] = run
        return out


def merge_offers(existing: dict, public: dict, b: Brief, now: datetime) -> tuple[dict, list[str]]:
    """Give each checked offer of a search its card id: the same listing keeps its id across turns; new ones get the
    next number. Offers of this search that fit become 'current'; earlier current ones become 'earlier'; ones the
    buyer rejected never come back as current."""
    offers = copy.deepcopy(existing)
    for e in offers.values():
        if e.get('state') == 'current':
            e['state'] = 'earlier'
    by_url = {_card_key(e.get('offer') or {}): oid for oid, e in offers.items()}
    # A rejected listing stays rejected when a search finds its page again with another variant or query.
    rejected_pages = {listing_page((e.get('offer') or {}).get('url')) for oid, e in offers.items()
                      if b.is_rejected(oid, '')} - {None}
    numbers = [e.get('number', 0) for e in offers.values()]
    shown = []
    read_at = _stamp(now)
    for o in public.get('offers') or []:
        if not isinstance(o, dict):
            continue
        url = o.get('url')
        key = _card_key(o)
        oid = by_url.get(key)
        if oid in shown:
            continue   # the same card twice in one search: the first (better tier) stays
        if oid is None:
            nxt = max(numbers, default=0) + 1
            numbers.append(nxt)
            oid = f'o{nxt}'
            offers[oid] = dict(number=nxt)
            by_url[key] = oid
        rejected = b.is_rejected(oid, str(o.get('title') or '')) or listing_page(url) in rejected_pages
        if o.get('tier') in TIERS_SHOWN and not rejected:
            state = 'current'
            shown.append(oid)
        elif rejected:
            state = 'rejected'
        else:
            state = 'unavailable' if o.get('tier') == 'unavailable' else 'unchecked'
        offers[oid].update(state=state, offer=o, read_at=read_at)
    return offers, shown


class CappedBudget:
    """A run's ledger budget that refuses a reservation once the reservations so far would pass ``cap``. Reservations
    are worst cases, so the run's real spend stays within the cap. Everything else is the ledger budget's."""

    def __init__(self, inner, cap: Decimal):
        object.__setattr__(self, '_inner', inner)
        object.__setattr__(self, '_cap', cap)
        object.__setattr__(self, '_held', Decimal('0'))

    def reserve_spend(self, amount):
        if amount is None:   # an unknown cost: the ledger refuses and records it
            return self._inner.reserve_spend(None) if self._inner is not None else None
        want = Decimal(str(amount))
        if self._held + want > self._cap:
            return None
        reservation = self._inner.reserve_spend(amount) if self._inner is not None else _Free()
        if reservation is not None:
            object.__setattr__(self, '_held', self._held + want)
        return reservation

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __setattr__(self, name, value):
        setattr(self._inner, name, value)


class _Free:
    """A reservation when the run has no ledger budget (tests): records nothing."""

    def record(self, usage):
        pass

    def dispatch(self):
        pass


def _capped(made, cap: Decimal):
    budget, job = made
    return CappedBudget(budget, cap), job


def _card_key(o: dict) -> tuple:
    """One card per listing variant: a product page sells several variants (colours, storage)."""
    return (o.get('url'), o.get('variant'), None if o.get('url') else o.get('title'))


def model_text(b: Brief) -> str:
    """What a later search asks the model for, from the list only (buyer words and fixed code wording): the product,
    its use, hard needs, wishes and limits. The checker still reads its own terms from the brief."""
    lines = []
    if b.exact_model:
        lines.append(b.exact_model)
    elif b.subject:
        lines.append(b.subject)
    if b.use:
        lines.append('for ' + ', '.join(b.use))
    lines += [r['text'] for r in b.requirements if r['hard']]
    soft = [r['text'] for r in b.requirements if not r['hard']] + list(b.preferences)
    if soft:
        lines.append('preferably ' + ', '.join(soft))
    rest = b.checker_text().split('\n')
    lines += [x for x in rest if x and x not in lines]
    return '\n'.join(lines)


def _change_view(c) -> dict | None:
    if not isinstance(c, Change):
        return None
    return dict(field=c.field, op=c.op, value=c.value, quote=c.quote)


def _reader_spend(calls: list[dict]) -> Decimal:
    total = Decimal('0')
    for c in calls or []:
        u = c.get('usage') or {}
        if u.get('actual_usd') not in (None, ''):
            total += Decimal(str(u['actual_usd']))
        elif u.get('reserved_usd') not in (None, ''):
            total += Decimal(str(u['reserved_usd']))   # unknown cost counts as its whole reservation, never zero
    return total


def _progress(event: dict) -> dict:
    """A small view of the search runner's progress event for the page."""
    if not isinstance(event, dict):
        return {}
    keep = ('kind', 'turn', 'at_s', 'finishing')
    return {k: event[k] for k in keep if k in event}
