"""The conversation API, its limits and its two lanes (#584).

What happens to one buyer message:

1. The API checks the write key, the version the browser read (``expects``), the limits and the queue, reserves a small
   uncertain amount (``QUICK_RESERVE_USD``) for the conversation and for the page's UTC day, and saves the buyer's message
   with the turn ``queued``. A disk failure here refuses the turn before any paid call.
2. In the **quick lane** (two at once) the turn runner's ``prepare`` decides the lane.
3. A ``search`` turn is checked against the search, shop-request and money limits, its reservation is raised to the turn
   cap (``SEARCH_RESERVE_USD``) and it waits for the one **search lane**. A ``quick`` turn runs where it is, so quick turns
   never wait behind a search. The Agentic engine's turns are all search turns.
4. The runner's output (scout messages, offers, spend) is saved atomically with the version check, the reservation is
   settled to the actual spend and the counters are updated. If the runner fails, the buyer sees a notice with "Try
   again". Spend the runner cannot state stays uncertain: it is never taken as zero.

Progress lines reach the page as events (``GET ...?after=n``) while the turn runs; they live in memory and the saved
conversation holds the final turn. Nothing here calls a model, a shop or a database: the turn runner does
(``app/scout/agentic_turns.py``). Money is Decimal text and times are UTC.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_DOWN
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import threading
import time
from typing import Any, Callable, Protocol

from fastapi import FastAPI, Header, Query, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from app.scout.conversation_store import (Conflict, Conversation, ConversationCorrupt, ConversationStore, StoreError,
                                          utc_now, _stamp)
from app.scout.language import carry_language

log = logging.getLogger(__name__)

KEY_HEADER = 'X-Conversation-Key'

# Limits. Money is Decimal; "spent" always means settled + uncertain.
MAX_TEXT = 1500
MAX_MESSAGES = 30
MAX_SEARCHES = 8
MAX_SHOP_REQUESTS = 600
CONVERSATION_USD = Decimal('1.50')
DAY_USD = Decimal('5')         # the whole page, per UTC day (DAY_USD_ENV can change it); the ledger stays the final guard
DAY_USD_ENV = 'TECHSCOUT_DAY_USD'   # #609: the hosted page's day cap for a grading session (for example 10)
DAY_USD_MAX = Decimal('50')         # a typo must not open the key: anything above this, or unreadable, keeps DAY_USD
CREATE_RESEND_SECONDS = 600   # a create resent after a lost reply is answered with the same conversation this long
SEARCH_RESERVE_USD = Decimal('1.00')   # the turn cap: a search turn may spend up to this (ledger buyer job)
# A search reserves what the conversation and the day have left, up to the turn cap, and the runner is told that
# allowance (``Prepared.search_allowance_usd``) and stays within it. Below this, a search is refused: too little is left
# for a useful search. Reserving the whole cap would allow only two or three searches in a $1.50 conversation.
MIN_SEARCH_RESERVE_USD = Decimal('0.25')
QUICK_RESERVE_USD = Decimal('0.30')    # a quick turn (reader, re-read, short writing call): measured at most ~$0.04
# Lanes.
SEARCH_LANES = 1
QUICK_LANES = 2
MAX_QUEUED = 5
# Events of the turn in progress, kept in memory.
PROGRESS_KINDS = ('reading', 'rechecking', 'searching', 'writing')
# Why a card already sent as an event was dropped later in the same run (#624): the page removes it.
DROP_REASONS = ('rejected_by_buyer', 'outside_scope', 'over_max', 'out_of_stock', 'failed_check', 'asking',
                'not_in_answer')
MAX_EVENTS = 200
MAX_EVENT_BYTES = 20_000
MAX_SPEND_USD = Decimal('100')         # a runner reporting more than this for one turn is broken, not believed
MESSAGE_KINDS = ('question', 'options', 'answer', 'notice')
MAX_RECENT_CREATES = 1000
MONEY = re.compile(r'\d{1,6}(?:\.\d{1,12})?')
OFFER_ID = re.compile(r'o[1-9]\d{0,3}')

# What the buyer is told.
READER_FAILED = "I couldn't read that just now. Try again."
QUICK_FAILED = "I couldn't finish that just now. Try again."
SEARCH_FAILED = "The search couldn't finish just now. Try again."
STOPPED = 'Stopped. Nothing more will be read for this message.'
NOT_SAVED = ("This conversation couldn't be saved on the server, so nothing more can be added to it. "
             'Start a new conversation.')
DISK_REFUSED = "Your message couldn't be saved on the server, so nothing was run or charged. Try again shortly."
SEARCHES_USED = (f'This conversation has used its {MAX_SEARCHES} searches. You can still ask about the offers shown, '
                 'or start a new conversation to search again.')
SHOPS_USED = 'This conversation has read as many shop pages as it may. Start a new conversation to keep looking.'
MONEY_USED = 'This conversation has reached its spending limit. Start a new conversation to keep looking.'
DAY_USED = "The page has reached today's spending limit. Please come back tomorrow (UTC)."
MESSAGES_USED = f'This conversation has reached its {MAX_MESSAGES} messages. Start a new one.'
BUSY = 'Scout is busy with other buyers. Try again in a minute.'
OTHER_TURN = 'Another turn of this conversation is still running.'
CHANGED = 'This conversation changed since you read it.'
ONLY_STARTER = 'Only the browser that started this conversation can continue it.'
ONLY_STARTER_STOP = 'Only the browser that started this conversation can stop it.'
NOT_RUNNING = 'That turn is not running.'
UNREADABLE = "This conversation couldn't be read."
UNKNOWN = 'unknown conversation'
TYPE_MESSAGE = 'Type a message.'
BAD_CHARACTERS = 'The message has characters that cannot be read.'

# The same notices in the conversation's language (#658, Hasan's go/no-go: they were English only in Arabic
# conversations), keyed by the English text. Each keeps the English meaning exactly; Arabizi is Lebanese Arabic in Latin
# letters, as the rest of the conversation writes it. A text not listed here (an internal error) stays as it is.
RETRY_NOTICES = frozenset({READER_FAILED, QUICK_FAILED, SEARCH_FAILED})
NOTICES = {
    READER_FAILED: ('ما قدرت إقرا رسالتك هلق. جرّب مرة تانية.', 'Ma 2deret e2ra risaltak halla2. Jarreb kamen marra.'),
    QUICK_FAILED: ('ما قدرت كمّل هيدا هلق. جرّب مرة تانية.', 'Ma 2deret kammel hayda halla2. Jarreb kamen marra.'),
    SEARCH_FAILED: ('ما قدر البحث يخلص هلق. جرّب مرة تانية.', 'El ba7es ma 2eder yekhlas halla2. Jarreb kamen marra.'),
    STOPPED: ('وقّفت. ما رح إقرا شي تاني لهالرسالة.', 'Wa22aft. Ma ra7 e2ra shi tene la hal risale.'),
    NOT_SAVED: ('ما قدرت إحفظ هالمحادثة عالسيرفر، فما فيك تزيد عليها شي. ابدأ محادثة جديدة.',
                "Ma 2deret e7faz hal mo7adase 3al server, fa ma fik tzid 3layha shi. Ballesh mo7adase jdide."),
    DISK_REFUSED: ('ما قدرت إحفظ رسالتك عالسيرفر، فما اشتغل شي وما انحسب عليك شي. جرّب بعد شوي.',
                   "Ma 2deret e7faz risaltak 3al server, fa ma eshtaghal shi w ma n7asab 3leik shi. Jarreb ba3d shway."),
    SEARCHES_USED: (f'هالمحادثة استعملت عمليات البحث الـ{MAX_SEARCHES} تبعها. بعدك فيك تسأل عن العروض اللي قدامك، أو ابدأ '
                    'محادثة جديدة لتدوّر من جديد.',
                    f'Hal mo7adase esta3malet el {MAX_SEARCHES} ba7sat taba3a. Ba3dak fik tes2al 3an el 3orod li 2eddemak, '
                    'aw ballesh mo7adase jdide la tdawwer men jdid.'),
    SHOPS_USED: ('هالمحادثة قرأت أكتر عدد مسموح من صفحات المحلات. ابدأ محادثة جديدة لتكمّل تدوير.',
                 'Hal mo7adase 2aret aktar 3adad masmou7 men safahat el ma7alet. Ballesh mo7adase jdide la tkammel '
                 'tdawwer.'),
    MONEY_USED: ('هالمحادثة وصلت لحدّ المصروف تبعها. ابدأ محادثة جديدة لتكمّل تدوير.',
                 'Hal mo7adase wesslet la 7add el masrouf taba3a. Ballesh mo7adase jdide la tkammel tdawwer.'),
    DAY_USED: ('الصفحة وصلت لحدّ مصروف اليوم. ارجع بكرا من فضلك (بتوقيت UTC).',
               'El page wesslet la 7add masrouf el yom. Rja3 bokra please (bi tawi2it UTC).'),
    MESSAGES_USED: (f'هالمحادثة وصلت لـ{MAX_MESSAGES} رسالة، الحد تبعها. ابدأ وحدة جديدة.',
                    f'Hal mo7adase wesslet la {MAX_MESSAGES} risale, el 7add taba3a. Ballesh wa7de jdide.'),
    BUSY: ('Scout مشغول مع زباين تانيين. جرّب بعد دقيقة.', 'Scout machghoul ma3 zabeyen tenyin. Jarreb ba3d d2i2a.'),
    OTHER_TURN: ('في دور تاني من هالمحادثة بعدو شغّال.', 'Fi dor tene men hal mo7adase ba3do chaghghal.'),
    CHANGED: ('هالمحادثة تغيّرت من وقت ما قريتها.', 'Hal mo7adase tghayyaret men wa2t ma 2reta.'),
    ONLY_STARTER: ('بس المتصفح اللي بلّش هالمحادثة فيه يكمّلها.', 'Bas el browser li ballash hal mo7adase fi ykammela.'),
    ONLY_STARTER_STOP: ('بس المتصفح اللي بلّش هالمحادثة فيه يوقّفها.',
                        'Bas el browser li ballash hal mo7adase fi ywa22ifa.'),
    NOT_RUNNING: ('هيدا الدور مش شغّال.', 'Hayda el dor mesh chaghghal.'),
    UNREADABLE: ('ما قدرت إقرا هالمحادثة.', 'Ma 2deret e2ra hal mo7adase.'),
    UNKNOWN: ('محادثة مش معروفة.', 'Mo7adase mesh ma3roufe.'),
    TYPE_MESSAGE: ('اكتب رسالة.', 'Ktob risale.'),
    BAD_CHARACTERS: ('بالرسالة أحرف ما بتنقرا.', 'Fi bel risale a7ruf ma btin2ara.'),
}


def say(text: str | None, lang: str | None) -> str | None:
    """A notice or refusal of this module in the conversation's language ('en', 'ar' or 'arabizi')."""
    words = NOTICES.get(text) if isinstance(text, str) else None
    if words is None or lang not in ('ar', 'arabizi'):
        return text
    return words[0] if lang == 'ar' else words[1]


def conversation_language(conv: 'Conversation | dict | None', text: str | None = None) -> str:
    """The language of a conversation's notices: the one it was in, carried through the buyer's new message when there
    is one (a buyer who switches to Arabic gets the refusal in Arabic)."""
    lang = conv.get('language') if isinstance(conv, dict) else getattr(conv, 'language', None)
    if (text is None or not str(text).strip()) and lang in (None, 'en') and conv is not None:
        # No new words (Stop): the buyer's last message.
        messages = conv.get('messages') if isinstance(conv, dict) else getattr(conv, 'messages', None)
        text = next((m.get('text') for m in reversed(messages or []) if isinstance(m, dict)
                     and m.get('role') == 'buyer' and m.get('text')), None)
    if isinstance(text, str) and text.strip():
        try:
            lang = carry_language(lang if conv is not None else None, text)
        except Exception:  # noqa: BLE001 - a language guess must never fail a turn
            pass
    return lang if lang in ('en', 'ar', 'arabizi') else 'en'


# --------------------------------------------------------------------------------------------------------------------
# The turn runner (app/scout/agentic_turns.py; tests use fakes)


class Prepared(Protocol):
    lane: str               # 'quick' or 'search'

    def run(self, emit: Callable[[dict], None], cancelled: Callable[[], bool]) -> dict: ...
    # Returns a TurnOutput:
    #   {'messages': [scout message dicts],
    #    'offers': {oid: {number, state, offer, read_at}}, 'spend_usd': '<Decimal text>', 'searched': bool,
    #    'shop_requests': int, 'notice': str|None}
    # spend_usd covers the whole turn, prepare included (one ledger job per buyer input).
    # emit({'type': 'progress', 'kind': 'reading'|'rechecking'|'searching'|'writing', 'text'?: str}) and
    # emit({'type': 'offer', 'id': 'o4', 'entry': {number, state, offer, read_at}}) for each verified card, and
    # emit({'type': 'drop', 'id': 'o4', 'reason': <DROP_REASONS>}) when a later step of the same run drops it (#624).
    # cancelled() turns true after Stop: return between steps with what is done.
    # Optional attribute spend_usd ('<Decimal text>'): spent by prepare, used when the turn ends before run.
    # Optional attribute shop_requests (int): shop requests prepare made;
    # run's shop_requests include them, and they are counted on their own when the turn ends without an output.


class TurnRunner(Protocol):
    def prepare(self, conversation: dict, turn: dict) -> 'Prepared': ...
    # conversation: the stored conversation as a dict (Conversation.to_dict()); turn: {'n': int, 'text': str}. Runs in
    # the quick lane. Must not search.
    # The conversation's counters plus the limits above give what is left (see ``allowance``).


class TurnFailed(RuntimeError):
    """A runner may raise this (from prepare or run) to state what the failed turn spent; any other exception leaves
    the turn's reservation uncertain."""

    def __init__(self, message: str = 'turn failed', *, spend_usd: str | None = None, shop_requests: int = 0):
        super().__init__(message)
        self.spend_usd = spend_usd
        self.shop_requests = shop_requests if type(shop_requests) is int and shop_requests >= 0 else 0


# --------------------------------------------------------------------------------------------------------------------
# Money


def _dec(text) -> Decimal | None:
    """Decimal from stored or reported money text; None when it is not plain non-negative Decimal text."""
    if not isinstance(text, str) or not MONEY.fullmatch(text):
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:   # pragma: no cover - the pattern already refuses these
        return None
    return value if value.is_finite() else None


def _mtext(value: Decimal) -> str:
    value = max(value, Decimal('0'))
    text = format(value.normalize(), 'f')
    return text


def _cents(value: Decimal) -> str:
    return format(max(value, Decimal('0')).quantize(Decimal('0.01'), rounding=ROUND_DOWN), 'f')


def _spent(counters: dict) -> Decimal:
    return Decimal(counters['spend_settled_usd']) + Decimal(counters['spend_uncertain_usd'])


def allowance(conversation: dict) -> dict:
    """What a conversation has left, from its counters: for the page and for the turn runner."""
    c = conversation['counters']
    return dict(messages_left=max(0, MAX_MESSAGES - c['messages']), searches_left=max(0, MAX_SEARCHES - c['searches']),
                shop_requests_left=max(0, MAX_SHOP_REQUESTS - c['shop_requests']),
                spend_left_usd=_cents(CONVERSATION_USD - _spent(c)))


def _limit_reached(conv: Conversation) -> str | None:
    """The conversation limit that stops every further turn, if any (the search limit only stops searches)."""
    c = conv.counters
    if c['messages'] >= MAX_MESSAGES:
        return 'messages'
    if c['shop_requests'] >= MAX_SHOP_REQUESTS:
        return 'shop_requests'
    if _spent(c) + QUICK_RESERVE_USD > CONVERSATION_USD:
        return 'spend'
    return None


def day_limit(environ=os.environ) -> Decimal:
    """The page's spending cap per UTC day: TECHSCOUT_DAY_USD when it is a positive amount up to DAY_USD_MAX, else
    DAY_USD. A bad value is logged and falls back to the lower default, never to a higher or unlimited cap."""
    raw = (environ.get(DAY_USD_ENV) or '').strip()
    if not raw:
        return DAY_USD
    try:
        value = Decimal(raw)
    except InvalidOperation:
        value = None
    if value is None or not value.is_finite() or value <= 0 or value > DAY_USD_MAX:
        log.error('%s=%r is not an amount between 0 and %s; using %s', DAY_USD_ENV, raw, DAY_USD_MAX, DAY_USD)
        return DAY_USD
    return value


class DaySpend:
    """The page's spending for the current UTC day (settled + uncertain), kept in one small file next to the
    conversations so a restart keeps it. A reservation from an interrupted turn stays uncertain for its day."""

    @property
    def limit(self) -> Decimal:
        return DAY_USD if self._limit is None else self._limit

    def __init__(self, path: Path, clock: Callable[[], datetime], limit: Decimal | None = None):
        self.path, self.clock = path, clock
        # The setting is read once, when the page starts; without it the default DAY_USD is read at each check.
        if limit is None and (os.environ.get(DAY_USD_ENV) or '').strip():
            limit = day_limit()
        self._limit = limit
        self.day, self.settled, self.uncertain = self._today(), Decimal('0'), Decimal('0')
        self.inflight = Decimal('0')   # reservations of turns still running, whatever day they were made on
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            settled, uncertain = _dec(data.get('settled_usd')), _dec(data.get('uncertain_usd'))
            if data.get('day') == self.day and settled is not None and uncertain is not None:
                self.settled, self.uncertain = settled, uncertain
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as exc:
            # An unreadable file must not reopen the day's money: count the whole day as spent until it is fixed.
            log.error('day spend file unreadable (%s); the page is closed for today', type(exc).__name__)
            self.uncertain = self.limit

    def _today(self) -> str:
        return self.clock().date().isoformat()

    def _roll(self) -> None:
        """A new UTC day starts with the reservations still in flight: their spend is booked when they end, which is
        now the new day, so they count against it from the start (review of #584: a search running at midnight)."""
        today = self._today()
        if today != self.day:
            self.day, self.settled, self.uncertain = today, Decimal('0'), self.inflight

    def left(self) -> Decimal:
        self._roll()
        return self.limit - self.settled - self.uncertain

    def _write(self) -> None:
        data = json.dumps(dict(day=self.day, settled_usd=_mtext(self.settled), uncertain_usd=_mtext(self.uncertain)))
        tmp = self.path.with_name(f'.day-spend.{secrets.token_hex(4)}.tmp')
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(data, encoding='utf-8')
            for attempt in range(6):
                try:
                    os.replace(tmp, self.path)
                    break
                except PermissionError:   # Windows: a scanner or reader holds the old file for a moment
                    if attempt == 5:
                        raise
                    time.sleep(0.05 * (attempt + 1))
        except OSError as exc:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise StoreError(f'could not save the day spend: {type(exc).__name__}') from None

    def reserve(self, amount: Decimal) -> str:
        """Add an uncertain amount; returns the day it belongs to. Raises StoreError (nothing changed) on a disk
        failure."""
        self._roll()
        before = self.uncertain
        self.uncertain += amount
        try:
            self._write()
        except StoreError:
            self.uncertain = before
            raise
        self.inflight += amount
        return self.day

    def settle(self, day: str, reserved: Decimal, spent: Decimal | None) -> None:
        """End a reservation: the actual spend replaces it, or it stays uncertain (today) when the spend is unknown.
        A reservation made on an earlier day was carried into today when the day changed, so it is ended the same
        way."""
        self._roll()
        self.inflight = max(Decimal('0'), self.inflight - reserved)
        if spent is None:
            return
        self.uncertain = max(Decimal('0'), self.uncertain - reserved)
        self.settled += spent
        try:
            self._write()
        except StoreError as exc:   # the memory figure stays right; the next write tries again
            log.error('%s', exc)


# --------------------------------------------------------------------------------------------------------------------
# Request bodies

CLIENT_ID = r'^[A-Za-z0-9_-]{1,128}$'


class CreateBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    client_id: str = Field(pattern=CLIENT_ID)


class MessageBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    client_id: str = Field(pattern=CLIENT_ID)
    expects: int = Field(ge=1, le=10**9)
    text: str = Field(min_length=1, max_length=MAX_TEXT)


class StopBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    turn: int = Field(ge=1, le=10**9)


class _Refused(Exception):
    def __init__(self, status: int, detail: str, **extra):
        super().__init__(detail)
        self.status, self.detail, self.extra = status, detail, extra

    def said(self, lang: str) -> '_Refused':
        """The refusal in the conversation's language (#658)."""
        self.detail = say(self.detail, lang)
        return self


# --------------------------------------------------------------------------------------------------------------------
# The service


@dataclass
class _Turn:
    cid: str
    n: int
    text: str
    version: int                       # the stored version this turn last wrote
    day: str                           # the UTC day its reservation belongs to
    reserved: Decimal
    lane: str = 'quick'
    state: str = 'queued'              # queued | running
    paid: bool = False                 # whether a runner call has started
    prepared: Any = None
    cancelled: threading.Event = field(default_factory=threading.Event)


class ConversationService:
    """The conversations of one server process: store, limits, lanes and the in-memory events of running turns."""

    def __init__(self, store: ConversationStore | None = None, runner: TurnRunner | None = None, *,
                 clock: Callable[[], datetime] | None = None, day_file: Path | None = None):
        self.store = store or ConversationStore()
        self.clock = clock or self.store.clock or utc_now
        self.runner = runner
        self.day = DaySpend(day_file or self.store.root / 'day-spend.json', self.clock)
        self._lock = threading.RLock()
        self._work = threading.Condition(self._lock)
        self._quick: deque[_Turn] = deque()
        self._search: deque[_Turn] = deque()
        self._active: dict[str, _Turn] = {}
        self._broken: dict[str, str] = {}             # conversations that cannot take more turns (disk failure)
        self._events: dict[str, list[dict]] = {}
        self._seq: dict[str, int] = {}
        self._created: dict[str, tuple[str, str]] = {}   # client_id -> (conversation, key): a lost create reply
        self._threads: list[threading.Thread] = []
        self._closed = False
        self.recovery = None
        self.purged: list[str] = []

    # -- lifecycle --------------------------------------------------------------------------------------------------
    def start(self) -> None:
        """Restart recovery (interrupted turns), the 30-day purge, then the lane workers."""
        if self._threads:
            return
        self.recovery = self.store.recover()
        if self.recovery.recovered or self.recovery.failed or self.recovery.corrupt:
            log.warning('conversation recovery: %d interrupted, %d failed, %d corrupt', len(self.recovery.recovered),
                        len(self.recovery.failed), len(self.recovery.corrupt))
        self.purged = self.store.purge()
        for name, count, target in (('search', SEARCH_LANES, self._search_worker),
                                    ('quick', QUICK_LANES, self._quick_worker)):
            for i in range(count):
                t = threading.Thread(target=target, name=f'conversation-{name}-{i}', daemon=True)
                t.start()
                self._threads.append(t)

    def close(self, timeout: float = 5) -> None:
        with self._lock:
            self._closed = True
            for t in self._active.values():
                t.cancelled.set()
            self._work.notify_all()
        for t in self._threads:
            t.join(timeout)

    # -- reading ----------------------------------------------------------------------------------------------------
    def _load(self, cid: str) -> Conversation:
        try:
            conv = self.store.get(cid)
        except ConversationCorrupt:
            raise _Refused(404, "This conversation couldn't be read.") from None
        if conv is None:
            raise _Refused(404, 'unknown conversation')
        return conv

    def busy(self) -> bool:
        with self._lock:
            return bool(self._active)

    def state(self, cid: str, key: str | None, after: int = 0) -> dict:
        """Read and describe under the lock, so a turn that ends meanwhile is never shown as interrupted."""
        with self._lock:
            return self.view(self._load(cid), key, after)

    def view(self, conv: Conversation, key: str | None, after: int = 0) -> dict:
        """What the page draws, with the events after ``after``."""
        with self._lock:
            turn = self._active.get(conv.id)
            status = conv.status
            if turn is not None:
                status = turn.state
            elif status in ('queued', 'running'):
                status = 'interrupted'   # a turn whose own write failed; a restart recovers the file
            events = self._events.get(conv.id, [])
            last = self._seq.get(conv.id, 0)
            if after > last:
                after = 0                # the server restarted since the page last polled
            new = [dict(e) for e in events if e['seq'] > after]
            kind = None
            if turn is not None:
                kind = next((e['kind'] for e in reversed(events) if e['turn'] == turn.n and e['type'] == 'progress'),
                            None)
            queue = self._position(turn) if turn is not None else 0
            error = self._broken.get(conv.id)
            day_left = self.day.left()
        reached = _limit_reached(conv)
        daily = day_left < QUICK_RESERVE_USD
        limits = dict(allowance(conv.to_dict()), reached=reached or ('daily' if daily else None),
                      start_new=not daily)
        return dict(id=conv.id, version=conv.version, status=status, can_write=conv.can_write(key), turn=conv.turn,
                    messages=conv.messages, offers=conv.offers,
                    progress=dict(kind=kind, queue=queue, events=new, last=last), limits=limits,
                    error=say(error, conversation_language(conv)),
                    language=conversation_language(conv))      # for the page's own labels (#665)

    def _position(self, turn: _Turn) -> int:
        for q in (self._search, self._quick):
            for i, t in enumerate(q):
                if t is turn:
                    return i + 1
        return 0

    def recent(self) -> list[dict]:
        """The shared Recent list. A row says queued or running only while this server has that turn (the page marks
        such a row without opening it, #665); a file left that way by a restart is 'interrupted', as its state says."""
        rows = self.store.recent(100)
        with self._lock:
            active = {cid: turn.state for cid, turn in self._active.items()}
        for row in rows:
            if row.get('status') in ('queued', 'running'):
                row['status'] = active.get(row.get('id'), 'interrupted')
        return rows

    # -- accepting a turn -------------------------------------------------------------------------------------------
    def create(self, text: str, client_id: str) -> dict:
        try:
            return self._create(text, client_id)
        except _Refused as r:
            raise r.said(conversation_language(None, text)) from None

    def _create(self, text: str, client_id: str) -> dict:
        text = _clean_text(text)
        with self._lock:
            seen = self._created.get(client_id)
            now = time.monotonic()
            digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
            if seen is not None and seen[2] == digest and now - seen[3] < CREATE_RESEND_SECONDS:
                # A resend after a lost reply: the same browser, the same words, moments later. Anyone else sending
                # this client id gets a new conversation, never this one's key.
                return dict(conversation=seen[0], key=seen[1], turn=1)
            self._check_capacity()
            try:
                conv, key = self.store.create()
            except StoreError:
                raise _Refused(503, DISK_REFUSED) from None
            self._accept(conv, text=text, client_id=client_id)
            self._created[client_id] = (conv.id, key, digest, now)
            while len(self._created) > MAX_RECENT_CREATES:
                self._created.pop(next(iter(self._created)))
            return dict(conversation=conv.id, key=key, turn=1)

    def message(self, cid: str, key: str | None, body: MessageBody) -> dict:
        lang = 'en'
        try:
            try:
                lang = conversation_language(self.store.get(cid), body.text)
            except Exception:  # noqa: BLE001 - _message refuses an unreadable conversation itself
                pass
            return self._message(cid, key, body)
        except _Refused as r:
            raise r.said(lang) from None

    def _message(self, cid: str, key: str | None, body: MessageBody) -> dict:
        conv = self._load(cid)
        if not conv.can_write(key):
            raise _Refused(403, 'Only the browser that started this conversation can continue it.')
        with self._lock:
            conv = self._load(cid)   # re-read under the lock: another request may have written meanwhile
            seen = conv.seen_client_id(body.client_id)
            if seen is not None:
                return dict(turn=seen)   # a resend after a lost reply: nothing is run or charged again
            if cid in self._active:
                raise _Refused(409, 'Another turn of this conversation is still running.', state=self.view(conv, key))
            if conv.version != body.expects:
                raise _Refused(409, 'This conversation changed since you read it.', state=self.view(conv, key))
            text = _clean_text(body.text)
            self._check_capacity(conv)
            turn = self._accept(conv, text=text, client_id=body.client_id)
            return dict(turn=turn)

    def _check_capacity(self, conv: Conversation | None = None) -> None:
        if conv is not None:
            if conv.id in self._broken:
                raise _Refused(503, self._broken[conv.id])
            reached = _limit_reached(conv)
            if reached:
                text = {'messages': f'This conversation has reached its {MAX_MESSAGES} messages. Start a new one.',
                        'shop_requests': SHOPS_USED, 'spend': MONEY_USED}[reached]
                raise _Refused(429, text, limit=reached, start_new=self.day.left() >= QUICK_RESERVE_USD)
        if self.day.left() < QUICK_RESERVE_USD:
            raise _Refused(429, DAY_USED, limit='daily', start_new=False)
        if len(self._quick) + len(self._search) >= MAX_QUEUED:
            raise _Refused(429, 'Scout is busy with other buyers. Try again in a minute.', limit='queue',
                           start_new=False)

    def _accept(self, conv: Conversation, *, text: str, client_id: str) -> int:
        """Reserve, save the buyer's input with the turn queued, and queue it in the quick lane. Under the lock."""
        try:
            day = self.day.reserve(QUICK_RESERVE_USD)
        except StoreError as exc:
            log.error('turn refused: %s', exc)
            raise _Refused(503, DISK_REFUSED) from None
        n = conv.turn + 1
        now = _stamp(self.clock())
        conv.language = conversation_language(conv if conv.messages else None, text)
        conv.messages.append(dict(turn=n, role='buyer', text=text, at=now))
        conv.turn = n
        conv.counters['messages'] += 1
        conv.counters['spend_uncertain_usd'] = _mtext(Decimal(conv.counters['spend_uncertain_usd'])
                                                      + QUICK_RESERVE_USD)
        conv.remember_client_id(client_id, n)
        conv.status = 'queued'
        conv.running = dict(turn=n, kind='quick', started_at=now, reserved_usd=_mtext(QUICK_RESERVE_USD), day=day)
        try:
            saved = self.store.save(conv, expects=conv.version)
        except (StoreError, ConversationCorrupt) as exc:
            log.error('turn refused: %s', exc)
            self.day.settle(day, QUICK_RESERVE_USD, Decimal('0'))
            raise _Refused(503, DISK_REFUSED) from None
        except Conflict as exc:
            self.day.settle(day, QUICK_RESERVE_USD, Decimal('0'))
            raise _Refused(409, 'This conversation changed since you read it.', state=self.view(exc.current, None)
                           ) from None
        turn = _Turn(cid=conv.id, n=n, text=text, version=saved.version, day=day,
                     reserved=QUICK_RESERVE_USD)
        self._active[conv.id] = turn
        self._events.setdefault(conv.id, [])
        self._quick.append(turn)
        self._work.notify_all()
        return n

    # -- stop ---------------------------------------------------------------------------------------------------------
    def stop(self, cid: str, key: str | None, n: int) -> dict:
        try:
            return self._stop(cid, key, n)
        except _Refused as r:
            try:
                lang = conversation_language(self.store.get(cid))
            except Exception:  # noqa: BLE001
                lang = 'en'
            raise r.said(lang) from None

    def _stop(self, cid: str, key: str | None, n: int) -> dict:
        conv = self._load(cid)
        if not conv.can_write(key):
            raise _Refused(403, 'Only the browser that started this conversation can stop it.')
        with self._lock:
            turn = self._active.get(cid)
            if turn is None or turn.n != n:
                raise _Refused(409, 'That turn is not running.', state=self.view(self._load(cid), key))
            turn.cancelled.set()
            waiting = None
            for q in (self._quick, self._search):
                if turn in q:
                    q.remove(turn)
                    waiting = q
            if waiting is not None:
                spend = Decimal('0') if not turn.paid else _dec(getattr(turn.prepared, 'spend_usd', None))
                self._finish(turn, notice=STOPPED, spend=spend)
            return dict(stopping=True, turn=n)

    # -- the lanes ----------------------------------------------------------------------------------------------------
    def _next(self, q: deque) -> _Turn | None:
        with self._lock:
            while not q and not self._closed:
                self._work.wait()
            if self._closed:
                return None
            turn = q.popleft()
            turn.state = 'running'
            return turn

    def _quick_worker(self) -> None:
        while True:
            turn = self._next(self._quick)
            if turn is None:
                return
            try:
                if turn.prepared is None:
                    self._prepare(turn)
                else:   # pragma: no cover - prepared turns only ever go to the search lane
                    self._run(turn)
            except Exception:  # noqa: BLE001 - a bug here must never stop the lane
                log.exception('quick lane')
                self._finish_safely(turn, QUICK_FAILED)

    def _search_worker(self) -> None:
        while True:
            turn = self._next(self._search)
            if turn is None:
                return
            try:
                self._run(turn)
            except Exception:  # noqa: BLE001
                log.exception('search lane')
                self._finish_safely(turn, SEARCH_FAILED)

    def _write_status(self, turn: _Turn, change: Callable[[Conversation], None]) -> bool:
        """Save a status change of a running turn. False (and the turn ended) when it could not be saved."""
        try:
            saved = self.store.update(turn.cid, change, expects=turn.version)
        except (StoreError, Conflict, ConversationCorrupt, KeyError) as exc:
            log.error('conversation %s: %s', turn.cid, type(exc).__name__)
            with self._lock:
                if turn.paid:
                    self._broken[turn.cid] = NOT_SAVED
                self._release(turn, Decimal('0') if not turn.paid else None)
            return False
        turn.version = saved.version
        return True

    def _prepare(self, turn: _Turn) -> None:
        if turn.cancelled.is_set():
            # Stop arrived after a worker took the turn but before it started: end it here, nothing was spent.
            self._finish(turn, notice=STOPPED, spend=Decimal('0'))
            return

        def running(c: Conversation):
            c.status = 'running'
        if not self._write_status(turn, running):
            return
        self.emit(turn, dict(type='progress', kind='reading'))
        conv = self.store.get(turn.cid)
        turn.paid = True
        try:
            prepared = self.runner.prepare(conv.to_dict(), dict(n=turn.n, text=turn.text))
        except Exception as exc:  # noqa: BLE001 - the buyer sees a notice, never the error
            log.warning('conversation %s turn %d: prepare failed: %s', turn.cid, turn.n, why(exc), exc_info=True)
            self._finish(turn, notice=READER_FAILED, spend=_dec(getattr(exc, 'spend_usd', None)))
            return
        turn.prepared = prepared
        lane = getattr(prepared, 'lane', None)
        if lane not in ('quick', 'search'):
            self._finish(turn, notice=READER_FAILED, spend=_dec(getattr(prepared, 'spend_usd', None)))
            return
        if turn.cancelled.is_set():
            self._finish(turn, notice=STOPPED, spend=_dec(getattr(prepared, 'spend_usd', None)))
            return
        if lane == 'quick':
            self._run(turn)
            return
        self._to_search(turn, conv)

    def _to_search(self, turn: _Turn, conv: Conversation) -> None:
        """Check the search limits, raise the reservation to the turn cap and queue the turn in the search lane."""
        spend = _dec(getattr(turn.prepared, 'spend_usd', None))
        with self._lock:
            c = conv.counters
            by_money = CONVERSATION_USD - _spent(c) + turn.reserved   # this turn's quick reservation is already counted
            by_day = self.day.left() + turn.reserved
            reserve = min(SEARCH_RESERVE_USD, by_money, by_day)
            used = spend if spend is not None else QUICK_RESERVE_USD   # unknown prepare cost: its whole reservation
            refusal = None
            if c['searches'] >= MAX_SEARCHES:
                refusal = SEARCHES_USED
            elif c['shop_requests'] >= MAX_SHOP_REQUESTS:
                refusal = SHOPS_USED
            elif reserve - used < MIN_SEARCH_RESERVE_USD:   # what the search itself could spend
                refusal = DAY_USED if by_day < by_money else MONEY_USED
            reserve = max(reserve, turn.reserved)
            extra = reserve - turn.reserved
            if refusal is None:
                try:
                    day = self.day.reserve(extra)
                except StoreError:
                    refusal = DISK_REFUSED
            if refusal is not None:
                self._finish(turn, notice=refusal, spend=spend)
                return

        def queued(c: Conversation):
            c.status = 'queued'
            c.running = dict(c.running or {}, kind='search', reserved_usd=_mtext(reserve), day=day)
            c.counters['spend_uncertain_usd'] = _mtext(Decimal(c.counters['spend_uncertain_usd']) + extra)
        turn.lane, turn.day, turn.reserved = 'search', day, reserve
        try:
            turn.prepared.search_allowance_usd = max(Decimal('0'), reserve - used)   # the runner stays within it
        except AttributeError:   # pragma: no cover - a runner object that takes no attributes
            pass
        if not self._write_status(turn, queued):
            return
        with self._lock:
            if turn.cancelled.is_set():
                self._finish(turn, notice=STOPPED, spend=spend)
                return
            turn.state = 'queued'
            self._search.append(turn)
            self._work.notify_all()

    def _run(self, turn: _Turn) -> None:
        if turn.lane == 'search':
            def running(c: Conversation):
                c.status = 'running'
            if not self._write_status(turn, running):
                return
            self.emit(turn, dict(type='progress', kind='searching'))
        failed = SEARCH_FAILED if turn.lane == 'search' else QUICK_FAILED
        turn.search_started = turn.lane == 'search'   # counts toward the search limit however it ends
        try:
            output = turn.prepared.run(lambda e: self.emit(turn, e), turn.cancelled.is_set)
        except Exception as exc:  # noqa: BLE001
            log.warning('conversation %s turn %d: run failed: %s', turn.cid, turn.n, why(exc), exc_info=True)
            turn.failed_shop_requests = getattr(exc, 'shop_requests', 0) if isinstance(exc, TurnFailed) else 0
            self._finish(turn, notice=failed, spend=_dec(getattr(exc, 'spend_usd', None)))
            return
        checked, spend = _check_output(output)
        if checked is None:
            log.warning('runner output refused')
            self._finish(turn, notice=failed, spend=spend)
            return
        self._finish(turn, output=checked, spend=spend)

    # -- events -------------------------------------------------------------------------------------------------------
    def emit(self, turn: _Turn, event) -> None:
        """Add a progress or card event of a running turn. Anything malformed is dropped, never shown."""
        e = _check_event(event)
        if e is None:
            return
        with self._lock:
            if self._active.get(turn.cid) is not turn:
                return   # the turn has ended (Stop): late events are not shown
            events = self._events.setdefault(turn.cid, [])
            if sum(1 for x in events if x['turn'] == turn.n) >= MAX_EVENTS:
                return
            seq = self._seq.get(turn.cid, 0) + 1
            self._seq[turn.cid] = seq
            events.append(dict(e, seq=seq, turn=turn.n))
            del events[:-MAX_EVENTS]

    # -- ending a turn ------------------------------------------------------------------------------------------------
    def _release(self, turn: _Turn, spend: Decimal | None) -> None:
        """Settle the day's reservation and free the conversation. Under the lock."""
        self.day.settle(turn.day, turn.reserved, spend)
        if self._active.get(turn.cid) is turn:
            del self._active[turn.cid]

    def _finish_safely(self, turn: _Turn, notice: str) -> None:
        try:
            self._finish(turn, notice=notice, spend=None)
        except Exception:  # noqa: BLE001 - pragma: no cover
            log.exception('could not end a turn')
            with self._lock:
                self._broken[turn.cid] = NOT_SAVED
                self._release(turn, None)

    def _finish(self, turn: _Turn, *, output: dict | None = None, notice: str | None = None,
                spend: Decimal | None) -> None:
        """Save the turn's end atomically with the version check and settle its reservation. With no output (a
        failure, a refusal or Stop) the buyer gets a notice instead."""
        with self._lock:
            if self._active.get(turn.cid) is not turn:
                return   # already ended (Stop while waiting)
            now = _stamp(self.clock())

            def change(c: Conversation):
                lang = conversation_language(c, turn.text)   # the API's own notices in the buyer's language (#658)
                if output is not None:
                    for m in output['messages']:
                        c.messages.append(dict(m, turn=turn.n, role='scout', at=now))
                    if output['notice']:
                        c.messages.append(dict(turn=turn.n, role='scout', kind='notice', text=say(output['notice'], lang),
                                           at=now))
                    c.offers.update(output['offers'])
                    c.counters['searches'] += 1 if output['searched'] else 0
                    c.counters['shop_requests'] += output['shop_requests']
                else:
                    c.messages.append(dict(turn=turn.n, role='scout', kind='notice', text=say(notice, lang), at=now,
                                           lang=lang, **({'retry': True} if notice in RETRY_NOTICES else {})))
                    # Shop pages read while preparing count even when the turn ends here
                    # (a refused search, Stop, a failure); with an output they are in its shop_requests.
                    c.counters['shop_requests'] += _prepared_requests(turn.prepared)
                    if getattr(turn, 'search_started', False):   # a failed or refused search still counts
                        c.counters['searches'] += 1
                        c.counters['shop_requests'] += getattr(turn, 'failed_shop_requests', 0)
                uncertain = Decimal(c.counters['spend_uncertain_usd']) - turn.reserved
                if spend is None:
                    uncertain += turn.reserved    # unknown spend stays uncertain: never zero
                else:
                    c.counters['spend_settled_usd'] = _mtext(Decimal(c.counters['spend_settled_usd']) + spend)
                c.counters['spend_uncertain_usd'] = _mtext(uncertain)
                c.running = None
                c.status = 'limit' if _limit_reached(c) else 'idle'

            try:
                saved = self.store.update(turn.cid, change, expects=turn.version)
                turn.version = saved.version
            except (StoreError, Conflict, ConversationCorrupt, KeyError) as exc:
                log.error('conversation %s could not be saved at the end of turn %d: %s', turn.cid, turn.n,
                          type(exc).__name__)
                if turn.paid:
                    self._broken[turn.cid] = NOT_SAVED
            self._release(turn, spend)


# --------------------------------------------------------------------------------------------------------------------
# Checks


SECRET_IN_URL = re.compile(r'://[^/@\s]+@')


def why(exc: BaseException) -> str:
    """An exception for the server log: its type and the start of its message, with any login inside a URL removed."""
    text = SECRET_IN_URL.sub('://***@', ' '.join(str(exc).split()))
    return f'{type(exc).__name__}: {text[:300]}' if text else type(exc).__name__


def _clean_text(text: str) -> str:
    text = text.strip()
    if not text:
        raise _Refused(422, 'Type a message.')
    try:
        text.encode('utf-8')
    except UnicodeEncodeError:
        raise _Refused(422, 'The message has characters that cannot be read.') from None
    return text


def _prepared_requests(prepared) -> int:
    """Shop requests a runner's ``prepare`` made (``Prepared.shop_requests``, optional): a whole number, else 0."""
    n = getattr(prepared, 'shop_requests', 0)
    return n if type(n) is int and 0 <= n <= MAX_SHOP_REQUESTS else 0


def _check_output(output) -> tuple[dict | None, Decimal | None]:
    """A runner's TurnOutput, checked before anything is saved. Returns (output or None, spend or None)."""
    if not isinstance(output, dict):
        return None, None
    spend = _dec(output.get('spend_usd'))
    if spend is not None and spend > MAX_SPEND_USD:
        spend = None
    try:
        messages = output['messages']
        if not isinstance(messages, list) or len(messages) > 20:
            return None, spend
        clean = []
        for m in messages:
            if not isinstance(m, dict) or not isinstance(m.get('text'), str) or m.get('role', 'scout') != 'scout':
                return None, spend
            m = {k: v for k, v in m.items() if k not in ('turn', 'role', 'at')}
            m.setdefault('kind', 'notice')
            if m['kind'] not in MESSAGE_KINDS:
                return None, spend
            clean.append(m)
        offers = output['offers']
        if not isinstance(offers, dict) or not all(
                isinstance(k, str) and OFFER_ID.fullmatch(k) and isinstance(v, dict) for k, v in offers.items()):
            return None, spend
        searched, shops, notice = output['searched'], output['shop_requests'], output.get('notice')
        if type(searched) is not bool or type(shops) is not int or shops < 0 or not (
                notice is None or isinstance(notice, str)):
            return None, spend
        if spend is None:
            return None, None
        json.dumps([clean, offers], ensure_ascii=False, allow_nan=False).encode('utf-8')
    except (KeyError, TypeError, ValueError, UnicodeEncodeError, RecursionError):
        return None, spend
    return dict(messages=clean, offers=offers, spend_usd=_mtext(spend), searched=searched,
                shop_requests=shops, notice=notice or None), spend


def _check_event(event) -> dict | None:
    if not isinstance(event, dict):
        return None
    try:
        if len(json.dumps(event, ensure_ascii=False, allow_nan=False).encode('utf-8')) > MAX_EVENT_BYTES:
            return None
    except (TypeError, ValueError, UnicodeEncodeError, RecursionError):
        return None
    if event.get('type') == 'progress':
        if event.get('kind') not in PROGRESS_KINDS:
            return None
        e = dict(type='progress', kind=event['kind'])
        if isinstance(event.get('text'), str):
            e['text'] = event['text'][:300]
        return e
    if event.get('type') == 'offer':
        if not (isinstance(event.get('id'), str) and OFFER_ID.fullmatch(event['id'])
                and isinstance(event.get('entry'), dict)):
            return None
        return dict(type='offer', id=event['id'], entry=json.loads(json.dumps(event['entry'])))
    if event.get('type') == 'drop':
        if not (isinstance(event.get('id'), str) and OFFER_ID.fullmatch(event['id'])
                and event.get('reason') in DROP_REASONS):
            return None
        return dict(type='drop', id=event['id'], reason=event['reason'])
    return None


# --------------------------------------------------------------------------------------------------------------------
# Routes


def mount(app: FastAPI, service: ConversationService) -> ConversationService:
    """Add the conversation routes to the page's app (behind its same-origin and passcode checks) and start the service."""
    service.start()
    app.state.conversations = service

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        # FastAPI's own handler echoes the input, and a lone surrogate in it ('laptop \ud83d') has no UTF-8 form, so
        # the echo itself fails with a 500. Conversation routes answer 422 with where and what, never the input.
        if not request.url.path.startswith('/api/conversations'):
            return await request_validation_exception_handler(request, exc)
        errors = [dict(loc=[str(x) for x in e.get('loc', ())], msg=str(e.get('msg', 'invalid'))) for e in exc.errors()]
        return Response(json.dumps(dict(detail=errors), ensure_ascii=True), status_code=422,
                        media_type='application/json')

    def answer(fn, *args, status: int = 200):
        try:
            return JSONResponse(fn(*args), status_code=status)
        except _Refused as r:
            return JSONResponse(dict(detail=r.detail, **r.extra), status_code=r.status)

    @app.post('/api/conversations', status_code=202)
    def create(body: CreateBody):
        return answer(service.create, body.text, body.client_id, status=202)

    @app.get('/api/conversations')
    def recent():
        return answer(service.recent)

    @app.post('/api/conversations/{conversation_id}/messages', status_code=202)
    def message(conversation_id: str, body: MessageBody,
                key: str | None = Header(default=None, alias=KEY_HEADER, max_length=200)):
        return answer(service.message, conversation_id, key, body, status=202)

    @app.get('/api/conversations/{conversation_id}')
    def state(conversation_id: str, after: int = Query(default=0, ge=0, le=10**12),
              key: str | None = Header(default=None, alias=KEY_HEADER, max_length=200)):
        return answer(service.state, conversation_id, key, after)

    @app.post('/api/conversations/{conversation_id}/stop')
    def stop(conversation_id: str, body: StopBody,
             key: str | None = Header(default=None, alias=KEY_HEADER, max_length=200)):
        return answer(service.stop, conversation_id, key, body.turn)

    return service
