"""Conversations saved on the server's disk (#584, task 2.1). Design: `docs/conversation-design.md`, section 6.

One JSON file per conversation in ``var/scout-conversations/``, replaced atomically (written to a temporary file in the
same folder, then swapped in), so a crash or a full disk never leaves half a file. Each conversation has a random
128-bit id and a version number: a save names the version it read (``expects``), so two tabs never overwrite each
other. The browser keeps a separate write key; only its SHA-256 is stored.

After a restart, ``recover`` marks every turn that was queued or running as ``interrupted`` and puts back the buyer's
list as it was when the last turn completed. Nothing is rerun or charged by itself: the page offers "Try again".
Each conversation is recovered on its own: one that cannot be saved is reported and the others still are.
Conversations untouched for 30 days are deleted by ``purge``. Times are UTC. A file that fails validation (including
one nested too deeply to read) is reported as corrupt and never half-read. Nothing here calls a model, a shop or a
database.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
from typing import Callable

from app.scout.conversation import Brief, BriefError

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIR = ROOT / 'var' / 'scout-conversations'
DIR_ENV = 'TECHSCOUT_CONVERSATIONS_DIR'
ID = re.compile(r'[0-9a-f]{32}')       # always used with fullmatch: '$' would accept a trailing newline
STATUSES = ('idle', 'queued', 'running', 'interrupted', 'limit')
ROLES = ('buyer', 'scout')
KEEP_DAYS = 30
MAX_BYTES = 1_000_000          # a run record is about 65 KB; a 30-message conversation stays well under this
# Recovery only flips the status and puts back the last completed list, which can be a little longer than the list in
# progress. It may go this far over MAX_BYTES so a conversation at the cap is still marked interrupted; reads accept it.
RECOVERY_MAX_BYTES = MAX_BYTES + MAX_BYTES // 10
MAX_CLIENT_IDS = 20
MAX_CLIENT_ID = 128
READ_ATTEMPTS = 4              # Windows: a file being replaced can refuse a read for a moment
_COUNTERS = {'messages': 0, 'searches': 0, 'shop_requests': 0, 'spend_settled_usd': '0', 'spend_uncertain_usd': '0'}


class StoreError(RuntimeError):
    """The conversation could not be written (disk full, permission, too large). Nothing was saved."""


class ConversationCorrupt(ValueError):
    """A saved file is not a valid conversation. It is never half-read."""


class Conflict(RuntimeError):
    """The conversation changed since the caller read it (another tab, or a turn that ended)."""

    def __init__(self, current: 'Conversation'):
        super().__init__(f'conversation is at version {current.version}')
        self.current = current


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(t: datetime) -> str:
    if t.tzinfo is None:
        raise ValueError('times must be timezone-aware')
    return t.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _parse(s) -> datetime:
    if not isinstance(s, str) or not s.endswith('Z'):
        raise ValueError('a time must be UTC ISO text ending in Z')
    return datetime.fromisoformat(s[:-1] + '+00:00')


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode('utf-8')).hexdigest()


@dataclass
class Conversation:
    id: str
    version: int
    created_at: str
    updated_at: str
    status: str = 'idle'
    key_hash: str | None = None
    turn: int = 0                                          # the last buyer turn accepted
    brief: dict = field(default_factory=lambda: Brief().to_dict())
    brief_done: dict = field(default_factory=lambda: Brief().to_dict())   # the list when the last turn completed
    messages: list[dict] = field(default_factory=list)    # {turn, role, text, at, ...}
    offers: dict[str, dict] = field(default_factory=dict) # 'o1' -> {number, state, offer, read_at}
    counters: dict = field(default_factory=lambda: dict(_COUNTERS))
    client_ids: list[dict] = field(default_factory=list)  # {client_id, turn}: a resend after a lost reply is free
    running: dict | None = None                            # {turn, kind, started_at} while a turn is queued or running

    def to_dict(self) -> dict:
        return {k: copy.deepcopy(getattr(self, k)) for k in self.__dataclass_fields__}

    @classmethod
    def from_dict(cls, data: dict) -> 'Conversation':
        if not isinstance(data, dict) or set(data) != set(cls.__dataclass_fields__):
            raise ConversationCorrupt('unexpected or missing fields')
        try:
            conv = cls(**copy.deepcopy(data))
            _validate(conv)
        except (RecursionError, MemoryError):   # nested too deeply to copy: a hostile or broken file, not a crash
            raise ConversationCorrupt('nested too deeply') from None
        except (TypeError, ValueError, BriefError) as exc:
            if isinstance(exc, ConversationCorrupt):
                raise
            raise ConversationCorrupt(str(exc)) from None
        return conv

    def can_write(self, key: str | None) -> bool:
        """Only the browser holding the write key may continue this conversation (design decision 5)."""
        if not self.key_hash or not isinstance(key, str) or not key:
            return False
        return hmac.compare_digest(self.key_hash, key_hash(key))

    def brief_obj(self) -> Brief:
        return Brief.from_dict(self.brief)

    def seen_client_id(self, client_id: str) -> int | None:
        """The turn an earlier request with this client id created, so a resend is answered, not repeated.
        Only ever a turn number or None, even if the list was changed in memory after it was read."""
        for c in self.client_ids:
            if isinstance(c, dict) and c.get('client_id') == client_id:
                return c['turn'] if type(c.get('turn')) is int else None
        return None

    def remember_client_id(self, client_id: str, turn: int) -> None:
        if not _client_id_ok(dict(client_id=client_id, turn=turn)):
            raise ValueError('a client id is 1 to 128 characters and its turn a whole number')
        self.client_ids = [c for c in self.client_ids if c['client_id'] != client_id] + [
            dict(client_id=client_id, turn=turn)]
        self.client_ids = self.client_ids[-MAX_CLIENT_IDS:]


def _client_id_ok(x) -> bool:
    """One remembered request: a short non-empty text id and the turn it created (a bool is not a turn here)."""
    return (isinstance(x, dict) and set(x) == {'client_id', 'turn'}
            and isinstance(x['client_id'], str) and 0 < len(x['client_id']) <= MAX_CLIENT_ID
            and type(x['turn']) is int and x['turn'] >= 0)


def _validate(c: Conversation) -> None:
    if not isinstance(c.id, str) or not ID.fullmatch(c.id):
        raise ConversationCorrupt('bad id')
    if type(c.version) is not int or c.version < 1:
        raise ConversationCorrupt('bad version')
    created, updated = _parse(c.created_at), _parse(c.updated_at)
    if updated < created:
        raise ConversationCorrupt('updated before created')
    if c.status not in STATUSES:
        raise ConversationCorrupt('bad status')
    if c.key_hash is not None and not (isinstance(c.key_hash, str) and re.fullmatch(r'[0-9a-f]{64}', c.key_hash)):
        raise ConversationCorrupt('bad key hash')
    if type(c.turn) is not int or c.turn < 0:
        raise ConversationCorrupt('bad turn')
    Brief.from_dict(c.brief)
    Brief.from_dict(c.brief_done)
    if not isinstance(c.messages, list) or not all(
            isinstance(m, dict) and m.get('role') in ROLES and type(m.get('turn')) is int and isinstance(m.get('text'), str)
            for m in c.messages):
        raise ConversationCorrupt('bad messages')
    if not isinstance(c.offers, dict) or not all(
            isinstance(k, str) and re.fullmatch(r'o[1-9]\d{0,3}', k) and isinstance(v, dict) for k, v in c.offers.items()):
        raise ConversationCorrupt('bad offers')
    if not isinstance(c.counters, dict) or set(c.counters) != set(_COUNTERS):
        raise ConversationCorrupt('bad counters')
    for name in ('messages', 'searches', 'shop_requests'):
        if type(c.counters[name]) is not int or c.counters[name] < 0:
            raise ConversationCorrupt('bad counters')
    for name in ('spend_settled_usd', 'spend_uncertain_usd'):
        if not (isinstance(c.counters[name], str) and re.fullmatch(r'\d+(?:\.\d+)?', c.counters[name])):
            raise ConversationCorrupt('bad spend')   # Decimal text, never a float
    if not isinstance(c.client_ids, list) or len(c.client_ids) > MAX_CLIENT_IDS or not all(
            map(_client_id_ok, c.client_ids)):
        raise ConversationCorrupt('bad client ids')
    if (c.running is None) != (c.status not in ('queued', 'running')):
        raise ConversationCorrupt('running does not match status')


@dataclass
class Recovery:
    """What ``recover`` did. Each conversation is handled on its own: one that could not be saved keeps its stored file
    and is listed in ``failed`` with the reason, and the others are still recovered. Corrupt files are only listed."""
    recovered: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    corrupt: list[str] = field(default_factory=list)


class ConversationStore:
    """The conversations of one server process. Safe across threads; one process writes the folder."""

    def __init__(self, root: Path | str | None = None, *, clock: Callable[[], datetime] = utc_now):
        root = root or os.environ.get(DIR_ENV) or DEFAULT_DIR
        self.root = Path(root)
        self.clock = clock
        self._lock = threading.RLock()

    def _path(self, conversation_id: str) -> Path:
        if not isinstance(conversation_id, str) or not ID.fullmatch(conversation_id):
            raise KeyError('unknown conversation')   # never a path outside the folder
        return self.root / f'{conversation_id}.json'

    # -- reading -----------------------------------------------------------------------------------------
    def get(self, conversation_id: str) -> Conversation | None:
        """The conversation, or None when there is none. A corrupt file raises ConversationCorrupt.
        Reads take the store's lock, so a read in this process never meets a save half-way through replacing the file
        (on Windows that refuses the read, or the save). A read refused by another program is tried a few times."""
        try:
            path = self._path(conversation_id)
        except KeyError:
            return None
        with self._lock:
            for attempt in range(READ_ATTEMPTS):
                try:
                    raw = path.read_bytes()
                    break
                except FileNotFoundError:
                    return None
                except PermissionError:
                    if attempt == READ_ATTEMPTS - 1:
                        raise ConversationCorrupt('unreadable: PermissionError') from None
                    time.sleep(0.05 * (attempt + 1))
                except OSError as exc:
                    raise ConversationCorrupt(f'unreadable: {type(exc).__name__}') from None
        if len(raw) > RECOVERY_MAX_BYTES:
            raise ConversationCorrupt('too large')
        try:
            data = json.loads(raw.decode('utf-8'))
        except (UnicodeDecodeError, ValueError):
            raise ConversationCorrupt('not JSON') from None
        except (RecursionError, MemoryError):   # e.g. '[' * 100000: never let one file break every listing
            raise ConversationCorrupt('nested too deeply') from None
        conv = Conversation.from_dict(data)
        if conv.id != conversation_id:
            raise ConversationCorrupt('id does not match the file name')
        return conv

    def all_ids(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(p.stem for p in self.root.glob('*.json') if ID.fullmatch(p.stem))

    def recent(self, limit: int = 100) -> list[dict]:
        """The shared Recent list: newest first, with the buyer's first message. Corrupt files are skipped."""
        rows = []
        for cid in self.all_ids():
            try:
                c = self.get(cid)
            except ConversationCorrupt:
                continue
            if c is None:
                continue
            first = next((m['text'] for m in c.messages if m['role'] == 'buyer'), '')
            rows.append(dict(id=c.id, updated_at=c.updated_at, status=c.status, first=first[:200], turn=c.turn))
        rows.sort(key=lambda r: r['updated_at'], reverse=True)
        return rows[:limit]

    # -- writing -----------------------------------------------------------------------------------------
    def create(self) -> tuple[Conversation, str]:
        """A new, empty conversation and its write key (returned once; only its hash is kept)."""
        with self._lock:
            for _ in range(5):
                cid = secrets.token_hex(16)
                if not self._path(cid).exists():
                    break
            else:   # pragma: no cover - 128 random bits do not collide
                raise StoreError('could not pick a new id')
            key = secrets.token_urlsafe(24)
            now = _stamp(self.clock())
            conv = Conversation(id=cid, version=1, created_at=now, updated_at=now, key_hash=key_hash(key))
            self._write(conv)
            return conv, key

    def save(self, conv: Conversation, *, expects: int) -> Conversation:
        """Write ``conv`` if the stored version is still ``expects``; returns it with the next version.
        Raises Conflict with the stored conversation when it changed since, and StoreError when nothing could be
        written (the stored file is then unchanged)."""
        return self._save(conv, expects=expects, limit=MAX_BYTES)

    def _save(self, conv: Conversation, *, expects: int, limit: int) -> Conversation:
        with self._lock:
            current = self.get(conv.id)
            if current is None:
                raise KeyError('unknown conversation')
            if current.version != expects:
                raise Conflict(current)
            try:
                new = Conversation.from_dict(conv.to_dict())   # validates before anything is written
            except (RecursionError, MemoryError):
                raise ConversationCorrupt('nested too deeply') from None
            new.version = expects + 1
            new.updated_at = _stamp(max(self.clock(), _parse(current.updated_at)))
            new.created_at = current.created_at
            new.key_hash = current.key_hash               # the write key never changes after creation
            self._write(new, limit=limit)
            return new

    def update(self, conversation_id: str, change: Callable[[Conversation], None], *, expects: int | None = None
               ) -> Conversation:
        """Read, change and save under the store's lock. ``expects`` None means the current version."""
        with self._lock:
            conv = self.get(conversation_id)
            if conv is None:
                raise KeyError('unknown conversation')
            version = conv.version if expects is None else expects
            change(conv)
            return self.save(conv, expects=version)

    def _write(self, conv: Conversation, *, limit: int = MAX_BYTES) -> None:
        try:
            data = json.dumps(conv.to_dict(), ensure_ascii=False, indent=1, sort_keys=True).encode('utf-8')
        except (ValueError, TypeError, RecursionError, MemoryError) as exc:
            # e.g. a lone surrogate ('laptop \ud83d') has no UTF-8 form: refuse before any file is touched
            raise StoreError(f'conversation could not be encoded: {type(exc).__name__}') from None
        if len(data) > limit:
            raise StoreError('conversation too large to save')
        path = self._path(conv.id)
        tmp = path.with_name(f'.{conv.id}.{secrets.token_hex(4)}.tmp')
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            with open(tmp, 'wb') as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            for attempt in range(6):
                try:
                    os.replace(tmp, path)
                    break
                except PermissionError:   # Windows: a reader holds the old file for a moment
                    if attempt == 5:
                        raise
                    time.sleep(0.05 * (attempt + 1))
        except OSError as exc:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise StoreError(f'could not save the conversation: {type(exc).__name__}') from None

    # -- lifecycle ---------------------------------------------------------------------------------------
    def recover(self) -> Recovery:
        """After a restart: every queued or running turn becomes ``interrupted`` and the list goes back to the last
        completed turn. Nothing is rerun or charged. Each conversation is handled on its own, so one that cannot be
        saved (read-only file, full disk) never stops the others; it is listed in ``failed``. A conversation at the
        size cap still recovers (see RECOVERY_MAX_BYTES). Corrupt files are left as they are and listed in
        ``corrupt``. Stray temporary files are always removed."""
        result = Recovery()
        with self._lock:
            for cid in self.all_ids():
                try:
                    conv = self.get(cid)
                except ConversationCorrupt:
                    result.corrupt.append(cid)
                    continue
                if conv is None or conv.status not in ('queued', 'running'):
                    continue
                conv.status, conv.running = 'interrupted', None
                conv.brief = copy.deepcopy(conv.brief_done)
                try:
                    self._save(conv, expects=conv.version, limit=RECOVERY_MAX_BYTES)
                except (StoreError, ConversationCorrupt, KeyError) as exc:
                    result.failed[cid] = str(exc) or type(exc).__name__
                    continue
                result.recovered.append(cid)
            for tmp in self.root.glob('.*.tmp') if self.root.is_dir() else []:
                try:
                    tmp.unlink()   # a write a crash cut short; its conversation file is the last complete one
                except OSError:
                    pass
        return result

    def purge(self, days: int = KEEP_DAYS) -> list[str]:
        """Delete conversations untouched for ``days`` days. Returns their ids."""
        cutoff = self.clock() - timedelta(days=days)
        gone = []
        with self._lock:
            for cid in self.all_ids():
                try:
                    conv = self.get(cid)
                except ConversationCorrupt:
                    continue
                if conv is not None and _parse(conv.updated_at) < cutoff and conv.status not in ('queued', 'running'):
                    try:
                        self._path(cid).unlink()
                        gone.append(cid)
                    except OSError:
                        pass
        return gone
