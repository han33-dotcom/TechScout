"""The conversation API: one queue, its limits and its money.

What happens to one buyer message:

1. The API checks the write key, the version the browser read (``expects``), the limits and the queue, and saves the
   message with the turn ``queued``. A disk failure here refuses the message before any paid call.
2. One worker takes the turns in order, so one turn runs at a time on the server. When a turn starts, the API holds what
   it may spend: what the conversation and the day have left, up to ``TURN_USD``. The engine stays within that.
3. The engine's reply (messages, offers, spend) is checked and saved with the version check, and the hold is replaced by
   the actual spend. If the engine fails, the buyer sees a notice with "Try again"; after Stop, "Stopped". Spend that
   cannot be stated stays uncertain and counts as spent: it is never taken as zero.

Nothing here calls a model, a shop or a database: the turn runner does (``app/scout/agentic_turns.py``). Money is Decimal
text and times are UTC.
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
from typing import Callable, Protocol

from fastapi import FastAPI, Header, Request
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
MAX_MESSAGES = 30              # buyer messages per conversation
MAX_SHOP_REQUESTS = 600
CONVERSATION_USD = Decimal('1.50')
DAY_USD = Decimal('5')         # the whole page, per UTC day (DAY_USD_ENV can change it); the ledger stays the final guard
DAY_USD_ENV = 'TECHSCOUT_DAY_USD'   # #609: the hosted page's day cap for a grading session (for example 10)
DAY_USD_MAX = Decimal('50')         # a typo must not open the key: anything above this, or unreadable, keeps DAY_USD
CREATE_RESEND_SECONDS = 600   # a create resent after a lost reply is answered with the same conversation this long
TURN_USD = Decimal('1.00')          # the most one turn may hold
MIN_TURN_USD = Decimal('0.30')      # with less than this left, no further turn starts: too little for a useful answer
MAX_QUEUED = 5                      # turns waiting, over all conversations
MAX_SPEND_USD = Decimal('100')         # a runner reporting more than this for one turn is broken, not believed
MESSAGE_KINDS = ('options', 'answer', 'notice')
MAX_RECENT_CREATES = 1000
MONEY = re.compile(r'\d{1,6}(?:\.\d{1,12})?')
OFFER_ID = re.compile(r'o[1-9]\d{0,3}')

# What the buyer is told.
SEARCH_FAILED = "The search couldn't finish just now. Try again."
STOPPED = 'Stopped. Nothing more will be read for this message.'
NOT_SAVED = ("This conversation couldn't be saved on the server, so nothing more can be added to it. "
             'Start a new conversation.')
DISK_REFUSED = "Your message couldn't be saved on the server, so nothing was run or charged. Try again shortly."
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
NOTICES = {
    SEARCH_FAILED: ('ما قدر البحث يخلص هلق. جرّب مرة تانية.', 'El ba7es ma 2eder yekhlas halla2. Jarreb kamen marra.'),
    STOPPED: ('وقّفت. ما رح إقرا شي تاني لهالرسالة.', 'Wa22aft. Ma ra7 e2ra shi tene la hal risale.'),
    NOT_SAVED: ('ما قدرت إحفظ هالمحادثة عالسيرفر، فما فيك تزيد عليها شي. ابدأ محادثة جديدة.',
                "Ma 2deret e7faz hal mo7adase 3al server, fa ma fik tzid 3layha shi. Ballesh mo7adase jdide."),
    DISK_REFUSED: ('ما قدرت إحفظ رسالتك عالسيرفر، فما اشتغل شي وما انحسب عليك شي. جرّب بعد شوي.',
                   "Ma 2deret e7faz risaltak 3al server, fa ma eshtaghal shi w ma n7asab 3leik shi. Jarreb ba3d shway."),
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


class TurnRunner(Protocol):
    """Answers one buyer message. ``conversation`` is the stored conversation as a dict, ``turn`` is ``{'n', 'text'}``.
    ``cancelled()`` turns true after Stop: start nothing more and raise ``TurnFailed`` with what was spent. The turn
    spends at most ``allowance_usd``.

    Returns ``{'messages': [reply dicts], 'offers': {id: {number, state, offer, read_at}}, 'spend_usd': '<Decimal
    text>', 'shop_requests': int}``."""

    def run(self, conversation: dict, turn: dict, cancelled: Callable[[], bool], allowance_usd: Decimal) -> dict: ...


class TurnFailed(RuntimeError):
    """A runner raises this to state what the failed turn spent; any other exception leaves the turn's hold uncertain."""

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
    """What a conversation has left, from its counters: for the page."""
    c = conversation['counters']
    return dict(messages_left=max(0, MAX_MESSAGES - c['messages']),
                shop_requests_left=max(0, MAX_SHOP_REQUESTS - c['shop_requests']),
                spend_left_usd=_cents(CONVERSATION_USD - _spent(c)))


def _limit_reached(conv: Conversation) -> str | None:
    """The conversation limit that stops every further turn, if any."""
    c = conv.counters
    if c['messages'] >= MAX_MESSAGES:
        return 'messages'
    if c['shop_requests'] >= MAX_SHOP_REQUESTS:
        return 'shop_requests'
    if _spent(c) + MIN_TURN_USD > CONVERSATION_USD:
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

    def reserve(self, amount: Decimal) -> None:
        """Add an uncertain amount. Raises StoreError (nothing changed) on a disk failure."""
        self._roll()
        before = self.uncertain
        self.uncertain += amount
        try:
            self._write()
        except StoreError:
            self.uncertain = before
            raise
        self.inflight += amount

    def settle(self, reserved: Decimal, spent: Decimal | None) -> None:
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
    held: Decimal = Decimal('0')       # what it may spend, held for the conversation and the day once it starts
    state: str = 'queued'              # queued | running
    started: bool = False              # whether the engine was called
    failed_shop_requests: int = 0      # what a turn that failed had already read
    cancelled: threading.Event = field(default_factory=threading.Event)


class ConversationService:
    """The conversations of one server process: the store, the limits, and the queue with its one worker."""

    def __init__(self, store: ConversationStore | None = None, runner: TurnRunner | None = None, *,
                 clock: Callable[[], datetime] | None = None, day_file: Path | None = None):
        self.store = store or ConversationStore()
        self.clock = clock or self.store.clock or utc_now
        self.runner = runner
        self.day = DaySpend(day_file or self.store.root / 'day-spend.json', self.clock)
        self._lock = threading.RLock()
        self._work = threading.Condition(self._lock)
        self._queue: deque[_Turn] = deque()
        self._active: dict[str, _Turn] = {}
        self._broken: dict[str, str] = {}             # conversations that cannot take more turns (disk failure)
        self._created: dict[str, tuple[str, str]] = {}   # client_id -> (conversation, key): a lost create reply
        self._worker: threading.Thread | None = None
        self._closed = False
        self.recovery = None
        self.purged: list[str] = []

    # -- lifecycle --------------------------------------------------------------------------------------------------
    def start(self) -> None:
        """Restart recovery (interrupted turns), the 30-day purge, then the worker."""
        if self._worker is not None:
            return
        self.recovery = self.store.recover()
        if self.recovery.recovered or self.recovery.failed or self.recovery.corrupt:
            log.warning('conversation recovery: %d interrupted, %d failed, %d corrupt', len(self.recovery.recovered),
                        len(self.recovery.failed), len(self.recovery.corrupt))
        self.purged = self.store.purge()
        self._worker = threading.Thread(target=self._work_loop, name='conversation-worker', daemon=True)
        self._worker.start()

    def close(self, timeout: float = 5) -> None:
        with self._lock:
            self._closed = True
            for t in self._active.values():
                t.cancelled.set()
            self._work.notify_all()
        if self._worker is not None:
            self._worker.join(timeout)

    # -- reading ----------------------------------------------------------------------------------------------------
    def _load(self, cid: str) -> Conversation:
        try:
            conv = self.store.get(cid)
        except ConversationCorrupt:
            raise _Refused(404, UNREADABLE) from None
        if conv is None:
            raise _Refused(404, UNKNOWN)
        return conv

    def busy(self) -> bool:
        with self._lock:
            return bool(self._active)

    def state(self, cid: str, key: str | None) -> dict:
        """Read and describe under the lock, so a turn that ends meanwhile is never shown as interrupted."""
        with self._lock:
            return self.view(self._load(cid), key)

    def view(self, conv: Conversation, key: str | None) -> dict:
        """What the page draws."""
        with self._lock:
            turn = self._active.get(conv.id)
            status = conv.status
            if turn is not None:
                status = turn.state
            elif status in ('queued', 'running'):
                status = 'interrupted'   # a turn whose own write failed; a restart recovers the file
            queue = self._position(turn) if turn is not None else 0
            error = self._broken.get(conv.id)
            day_left = self.day.left()
        reached = _limit_reached(conv)
        daily = day_left < MIN_TURN_USD
        limits = dict(allowance(conv.to_dict()), reached=reached or ('daily' if daily else None),
                      start_new=not daily)
        return dict(id=conv.id, version=conv.version, status=status, can_write=conv.can_write(key), turn=conv.turn,
                    messages=conv.messages, offers=conv.offers, queue=queue, limits=limits,
                    error=say(error, conversation_language(conv)),
                    language=conversation_language(conv))      # for the page's own labels (#665)

    def _position(self, turn: _Turn) -> int:
        for i, t in enumerate(self._queue):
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
            raise _Refused(403, ONLY_STARTER)
        with self._lock:
            conv = self._load(cid)   # re-read under the lock: another request may have written meanwhile
            seen = conv.seen_client_id(body.client_id)
            if seen is not None:
                return dict(turn=seen)   # a resend after a lost reply: nothing is run or charged again
            if cid in self._active:
                raise _Refused(409, OTHER_TURN, state=self.view(conv, key))
            if conv.version != body.expects:
                raise _Refused(409, CHANGED, state=self.view(conv, key))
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
                text = {'messages': MESSAGES_USED, 'shop_requests': SHOPS_USED, 'spend': MONEY_USED}[reached]
                raise _Refused(429, text, limit=reached, start_new=self.day.left() >= MIN_TURN_USD)
        if self.day.left() < MIN_TURN_USD:
            raise _Refused(429, DAY_USED, limit='daily', start_new=False)
        if len(self._queue) >= MAX_QUEUED:
            raise _Refused(429, BUSY, limit='queue', start_new=False)

    def _accept(self, conv: Conversation, *, text: str, client_id: str) -> int:
        """Save the buyer's message with its turn queued. Nothing is held until the turn starts. Under the lock."""
        n = conv.turn + 1
        now = _stamp(self.clock())
        conv.language = conversation_language(conv if conv.messages else None, text)
        conv.messages.append(dict(turn=n, role='buyer', text=text, at=now))
        conv.turn = n
        conv.counters['messages'] += 1
        conv.remember_client_id(client_id, n)
        conv.status = 'queued'
        conv.running = dict(turn=n, started_at=now)
        try:
            saved = self.store.save(conv, expects=conv.version)
        except (StoreError, ConversationCorrupt) as exc:
            log.error('turn refused: %s', exc)
            raise _Refused(503, DISK_REFUSED) from None
        except Conflict as exc:
            raise _Refused(409, CHANGED, state=self.view(exc.current, None)) from None
        turn = _Turn(cid=conv.id, n=n, text=text, version=saved.version)
        self._active[conv.id] = turn
        self._queue.append(turn)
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
            raise _Refused(403, ONLY_STARTER_STOP)
        with self._lock:
            turn = self._active.get(cid)
            if turn is None or turn.n != n:
                raise _Refused(409, NOT_RUNNING, state=self.view(self._load(cid), key))
            turn.cancelled.set()
            if turn in self._queue:      # still waiting: it ends here and costs nothing
                self._queue.remove(turn)
                self._finish(turn, notice=STOPPED, spend=Decimal('0'))
            return dict(stopping=True, turn=n)

    # -- the worker ---------------------------------------------------------------------------------------------------
    def _work_loop(self) -> None:
        while True:
            with self._lock:
                while not self._queue and not self._closed:
                    self._work.wait()
                if self._closed:
                    return
                turn = self._queue.popleft()
                turn.state = 'running'
            try:
                self._run(turn)
            except Exception:  # noqa: BLE001 - a bug here must never stop the worker
                log.exception('conversation worker')
                self._finish_safely(turn)

    def _start(self, turn: _Turn) -> Conversation | None:
        """Hold what the turn may spend and save it as running. None when the turn ended here instead."""
        with self._lock:
            if turn.cancelled.is_set():      # Stop arrived just after the worker took the turn
                self._finish(turn, notice=STOPPED, spend=Decimal('0'))
                return None
            left = CONVERSATION_USD - _spent(self.store.get(turn.cid).counters)
            hold = min(TURN_USD, left, self.day.left())
            refusal = None
            if hold < MIN_TURN_USD:          # another conversation used the day's money while this turn waited
                refusal = DAY_USED
            else:
                try:
                    self.day.reserve(hold)
                    turn.held = hold
                except StoreError:
                    refusal = DISK_REFUSED
            if refusal is not None:
                self._finish(turn, notice=refusal, spend=Decimal('0'))
                return None

        def running(c: Conversation):
            c.status = 'running'
            c.running = dict(c.running or {}, held_usd=_mtext(hold))
            c.counters['spend_uncertain_usd'] = _mtext(Decimal(c.counters['spend_uncertain_usd']) + hold)
        try:
            saved = self.store.update(turn.cid, running, expects=turn.version)
        except (StoreError, Conflict, ConversationCorrupt, KeyError) as exc:
            log.error('conversation %s: %s', turn.cid, type(exc).__name__)
            with self._lock:
                self._release(turn, Decimal('0'))    # nothing was sent; the page shows the turn as interrupted
            return None
        turn.version = saved.version
        return saved

    def _run(self, turn: _Turn) -> None:
        conv = self._start(turn)
        if conv is None:
            return
        turn.started = True
        try:
            output = self.runner.run(conv.to_dict(), dict(n=turn.n, text=turn.text), turn.cancelled.is_set, turn.held)
        except Exception as exc:  # noqa: BLE001 - the buyer sees a notice, never the error
            stopped = turn.cancelled.is_set()        # a turn that ended because of Stop is not a failure
            if not stopped:
                log.warning('conversation %s turn %d failed: %s', turn.cid, turn.n, why(exc), exc_info=True)
            turn.failed_shop_requests = exc.shop_requests if isinstance(exc, TurnFailed) else 0
            self._finish(turn, notice=STOPPED if stopped else SEARCH_FAILED,
                         spend=_dec(getattr(exc, 'spend_usd', None)))
            return
        checked, spend = _check_output(output)
        if checked is None:
            log.warning('runner output refused')
        self._finish(turn, output=checked, notice=SEARCH_FAILED, spend=spend)

    # -- ending a turn ------------------------------------------------------------------------------------------------
    def _release(self, turn: _Turn, spend: Decimal | None) -> None:
        """Settle the day's hold and free the conversation. Under the lock."""
        self.day.settle(turn.held, spend)
        if self._active.get(turn.cid) is turn:
            del self._active[turn.cid]

    def _finish_safely(self, turn: _Turn) -> None:
        try:
            self._finish(turn, notice=SEARCH_FAILED, spend=None)
        except Exception:  # noqa: BLE001 - pragma: no cover
            log.exception('could not end a turn')
            with self._lock:
                self._broken[turn.cid] = NOT_SAVED
                self._release(turn, None)

    def _finish(self, turn: _Turn, *, output: dict | None = None, notice: str | None = None,
                spend: Decimal | None) -> None:
        """Save the turn's end atomically with the version check and replace its hold by what it spent. With no
        output (a failure, a refusal or Stop) the buyer gets ``notice`` instead."""
        with self._lock:
            if self._active.get(turn.cid) is not turn:
                return   # already ended (Stop while waiting)
            now = _stamp(self.clock())

            def change(c: Conversation):
                lang = conversation_language(c, turn.text)   # the API's own notices in the buyer's language (#658)
                if output is not None:
                    for m in output['messages']:
                        c.messages.append(dict(m, turn=turn.n, role='scout', at=now))
                    c.offers.update(output['offers'])
                    c.counters['shop_requests'] += output['shop_requests']
                else:
                    c.messages.append(dict(turn=turn.n, role='scout', kind='notice', text=say(notice, lang), at=now,
                                           lang=lang, **({'retry': True} if notice == SEARCH_FAILED else {})))
                    c.counters['shop_requests'] += turn.failed_shop_requests
                uncertain = Decimal(c.counters['spend_uncertain_usd']) - turn.held
                if spend is None:
                    uncertain += turn.held    # unknown spend stays uncertain: never zero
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
                if turn.started:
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
        raise _Refused(422, TYPE_MESSAGE)
    try:
        text.encode('utf-8')
    except UnicodeEncodeError:
        raise _Refused(422, BAD_CHARACTERS) from None
    return text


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
        shops = output['shop_requests']
        if type(shops) is not int or shops < 0:
            return None, spend
        if spend is None:
            return None, None
        json.dumps([clean, offers], ensure_ascii=False, allow_nan=False).encode('utf-8')
    except (KeyError, TypeError, ValueError, UnicodeEncodeError, RecursionError):
        return None, spend
    return dict(messages=clean, offers=offers, spend_usd=_mtext(spend), shop_requests=shops), spend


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
    def state(conversation_id: str,
              key: str | None = Header(default=None, alias=KEY_HEADER, max_length=200)):
        return answer(service.state, conversation_id, key)

    @app.post('/api/conversations/{conversation_id}/stop')
    def stop(conversation_id: str, body: StopBody,
             key: str | None = Header(default=None, alias=KEY_HEADER, max_length=200)):
        return answer(service.stop, conversation_id, key, body.turn)

    return service
