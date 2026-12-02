"""Team console for the scout demo: /admin on the same server (python -m app.scout.server).

Who: only the team's GitHub logins (TECHSCOUT_ADMIN_LOGINS), signed in with a GitHub App
(TECHSCOUT_GITHUB_APP_CLIENT_ID, TECHSCOUT_GITHUB_APP_CLIENT_SECRET). Without those settings /admin does not
exist (404). Buyers never sign in: the search page stays as it is.

What it shows, read-only: the shop-review queue (failed and unclear admission checks with their evidence first,
then the recommendation), catalogue and server health, recent buyer searches with their traces, spend against
the budget, and the shop history with the weekly discovery rounds. The data comes from app/scout/overview.py
(#367) and the shop directory's history table (#556).

What it can do: start the existing Shop decision workflow (.github/workflows/shop-decision.yml) for one open
shop-review issue, as the signed-in admin, with the admin's own short-lived GitHub token. Only approve, reject
and block. GitHub then re-runs the admission contract in code, refuses anyone who is not a team login, records
the decider in catalog.shop_events and comments on the issue. This server holds no write login of its own.

Security, in short (the threat model has the full list):
- GitHub App user tokens: one repository, the app's permissions only (Actions write, Issues and Pull requests
  read), expiring after 8 hours. Kept in this process's memory only, never written to disk or logs, revoked at
  sign-out.
- Sign-in: OAuth state plus PKCE (S256), bound to a short-lived cookie for this flow; the login is checked
  against the allowlist at sign-in and on every request.
- Session: a random 256-bit id in an HttpOnly, SameSite=Strict cookie (Secure and __Host- when hosted); only its
  SHA-256 is kept. 30 minutes idle, 8 hours at most.
- Every POST needs the page's own origin (the server's middleware) and the session's CSRF token in a header.
- Strict Content-Security-Policy with a per-response nonce, no framing, no referrer to other sites. The policy is
  same-origin, not no-referrer: under no-referrer browsers send "Origin: null" on the page's own POSTs, which the
  server's same-origin rule refuses.
- A decision must name an open shop-review issue, a shop that issue names, a reason, and the shop id typed again.
  Ten decisions per admin login per hour.
"""
from __future__ import annotations

import base64
import hashlib
import html
import http.client
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from app.scout import admission as adm
from app.scout import overview as ov

LOGINS_ENV = 'TECHSCOUT_ADMIN_LOGINS'
CLIENT_ID_ENV = 'TECHSCOUT_GITHUB_APP_CLIENT_ID'
CLIENT_SECRET_ENV = 'TECHSCOUT_GITHUB_APP_CLIENT_SECRET'
GITHUB_WEB, GITHUB_API = 'https://github.com', 'https://api.github.com'
WORKFLOW = 'shop-decision.yml'
DECISIONS = ('approve', 'reject', 'block')
WAIVABLE = ('lebanese', 'currency', 'delivery', 'products', 'own_stock')   # what the workflow's approve may waive
LOGIN = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$')
SHOP_ID = re.compile(r'^[a-z0-9][a-z0-9_-]{0,79}$')
CONTROL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f​-‏‪-‮⁦-⁩]')

IDLE_SECONDS = 30 * 60
SESSION_SECONDS = 8 * 3600
FLOW_SECONDS = 10 * 60
MAX_FLOWS, MAX_SESSIONS = 50, 20
DECISIONS_PER_HOUR = 10
CACHE_SECONDS = 60
MAX_RESPONSE = 8 * 1024 * 1024


class AuthError(RuntimeError):
    """A sign-in or GitHub call that failed. The message is fixed text, never a token or a response body."""


# ---- settings ---------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class AdminConfig:
    client_id: str
    client_secret: str = field(repr=False)
    logins: frozenset[str] = frozenset()   # case-folded GitHub logins
    origin: str = 'http://127.0.0.1:8010'  # where the browser reaches this server; the callback is under it
    repo: str = adm.REPO
    workflow: str = WORKFLOW
    ref: str = 'main'

    @property
    def secure(self) -> bool:
        return self.origin.startswith('https://')

    @property
    def callback(self) -> str:
        return f'{self.origin}/admin/callback'

    @property
    def cookie(self) -> str:
        # __Host- pins the cookie to this exact host, HTTPS and path /; plain HTTP on loopback cannot use it.
        return '__Host-ts_admin' if self.secure else 'ts_admin'

    @property
    def flow_cookie(self) -> str:
        return '__Host-ts_admin_flow' if self.secure else 'ts_admin_flow'

    def allowed(self, login: str | None) -> bool:
        return bool(login) and login.casefold() in self.logins


def admin_settings(environ=os.environ, *, origin: str, loopback: bool) -> AdminConfig | None:
    """The console's settings, or None when none are set (no /admin). Half a setup refuses to start, and so does
    a hosted server whose origin is not HTTPS: the session cookie must never travel in clear text."""
    raw = {name: (environ.get(name) or '').strip() for name in (LOGINS_ENV, CLIENT_ID_ENV, CLIENT_SECRET_ENV)}
    if not any(raw.values()):
        return None
    missing = [name for name, value in raw.items() if not value]
    if missing:
        raise SystemExit(f'The admin console needs {", ".join(missing)} as well (or none of its settings)')
    logins = [x.strip() for x in raw[LOGINS_ENV].split(',') if x.strip()]
    bad = [x for x in logins if not LOGIN.fullmatch(x)]
    if bad or not logins:
        raise SystemExit(f'{LOGINS_ENV} must be comma-separated GitHub logins')
    if not loopback and not origin.startswith('https://'):
        raise SystemExit('The admin console needs an https origin when the server is not on loopback')
    return AdminConfig(client_id=raw[CLIENT_ID_ENV], client_secret=raw[CLIENT_SECRET_ENV],
                       logins=frozenset(x.casefold() for x in logins), origin=origin,
                       repo=environ.get('GITHUB_REPOSITORY') or adm.REPO)


# ---- GitHub -----------------------------------------------------------------------------------------------------
def urllib_http(method: str, url: str, *, headers: dict, body: bytes | None = None) -> tuple[int, object]:
    """One HTTPS request to GitHub: (status, parsed JSON or None). Only github.com and api.github.com."""
    host = urllib.parse.urlsplit(url).hostname
    if not url.startswith('https://') or host not in ('github.com', 'api.github.com'):
        raise AuthError('refused a request outside GitHub')
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:   # noqa: S310 - fixed GitHub hosts only
            status, raw = response.status, response.read(MAX_RESPONSE + 1)
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read(MAX_RESPONSE + 1)
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError):
        raise AuthError('GitHub could not be reached') from None
    if len(raw) > MAX_RESPONSE:
        raise AuthError('GitHub answered too much')
    try:
        return status, (json.loads(raw) if raw else None)
    except ValueError:
        return status, None


class GitHubApp:
    """The GitHub calls the console makes. ``http`` is injectable so the tests never reach GitHub."""

    def __init__(self, config: AdminConfig, *, http: Callable = urllib_http):
        self.config = config
        self.http = http

    @staticmethod
    def _user_headers(token: str) -> dict:
        return {'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
                'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'techscout-admin'}

    def authorize_url(self, state: str, challenge: str) -> str:
        query = urllib.parse.urlencode(dict(client_id=self.config.client_id, redirect_uri=self.config.callback,
                                            state=state, code_challenge=challenge, code_challenge_method='S256',
                                            allow_signup='false'))
        return f'{GITHUB_WEB}/login/oauth/authorize?{query}'

    def exchange(self, code: str, verifier: str) -> tuple[str, int | None]:
        """The user token and its lifetime in seconds (None if GitHub gave none) for this sign-in's code."""
        body = urllib.parse.urlencode(dict(client_id=self.config.client_id, client_secret=self.config.client_secret,
                                           code=code, redirect_uri=self.config.callback,
                                           code_verifier=verifier)).encode()
        status, data = self.http('POST', f'{GITHUB_WEB}/login/oauth/access_token', body=body,
                                 headers={'Accept': 'application/json', 'User-Agent': 'techscout-admin',
                                          'Content-Type': 'application/x-www-form-urlencoded'})
        token = data.get('access_token') if isinstance(data, dict) else None
        if status != 200 or not isinstance(token, str) or not token:
            raise AuthError('GitHub did not accept the sign-in')
        expires = data.get('expires_in')
        return token, expires if isinstance(expires, int) and not isinstance(expires, bool) and expires > 0 else None

    def user(self, token: str) -> str:
        status, data = self.http('GET', f'{GITHUB_API}/user', headers=self._user_headers(token))
        login = data.get('login') if isinstance(data, dict) else None
        if status != 200 or not isinstance(login, str) or not LOGIN.fullmatch(login):
            raise AuthError('GitHub did not say who signed in')
        return login

    def revoke(self, token: str) -> bool:
        """Revoke a user token at GitHub (sign-out, refused login). Best effort: the token expires anyway."""
        basic = base64.b64encode(f'{self.config.client_id}:{self.config.client_secret}'.encode()).decode()
        try:
            status, _ = self.http('DELETE', f'{GITHUB_API}/applications/{self.config.client_id}/token',
                                  body=json.dumps({'access_token': token}).encode(),
                                  headers={'Authorization': f'Basic {basic}', 'Accept': 'application/vnd.github+json',
                                           'User-Agent': 'techscout-admin', 'Content-Type': 'application/json'})
        except AuthError:
            return False
        return status == 204

    def get(self, token: str, path: str, query: dict) -> object:
        url = f'{GITHUB_API}/repos/{self.config.repo}/{path}?{urllib.parse.urlencode(query)}'
        status, data = self.http('GET', url, headers=self._user_headers(token))
        if status != 200:
            raise ov.GitHubError(f'GitHub answered {status}')
        return data

    def dispatch(self, token: str, inputs: dict[str, str]) -> None:
        """Start the Shop decision workflow on main as the token's user (GitHub records them as the actor)."""
        url = f'{GITHUB_API}/repos/{self.config.repo}/actions/workflows/{self.config.workflow}/dispatches'
        status, _ = self.http('POST', url, body=json.dumps({'ref': self.config.ref, 'inputs': inputs}).encode(),
                              headers=dict(self._user_headers(token), **{'Content-Type': 'application/json'}))
        if status not in (200, 204):
            raise AuthError({401: 'GitHub refused the sign-in token; sign in again',
                             403: 'GitHub refused: this login may not run the Shop decision workflow',
                             404: 'GitHub could not find the Shop decision workflow for this login',
                             422: 'GitHub refused the decision inputs'}.get(status, f'GitHub answered {status}'))


class TokenGitHubReader(ov.GitHubReader):
    """overview's GitHubReader, reading with the signed-in admin's token instead of the gh command. GET only."""

    def __init__(self, app: GitHubApp, token: str):
        super().__init__(app.config.repo)
        self.app, self._token = app, token

    def _get(self, path: str, **query):
        try:
            return self.app.get(self._token, path, query)
        except AuthError as exc:
            raise ov.GitHubError(str(exc)) from None


# ---- sessions ---------------------------------------------------------------------------------------------------
@dataclass
class Session:
    login: str
    token: str = field(repr=False)
    csrf: str = field(repr=False)
    created: float
    last_seen: float
    expires: float


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class Sessions:
    """Sign-in flows and sessions, in this process's memory only. A restart signs everyone out."""

    def __init__(self, *, clock: Callable[[], float] = time.time):
        self.clock = clock
        self.flows: dict[str, dict] = {}
        self.live: dict[str, Session] = {}
        self.decisions: dict[str, list[float]] = {}   # case-folded login -> booking times in the last hour
        self.lock = threading.Lock()

    def begin(self) -> tuple[str, str, str]:
        """(flow id for the cookie, OAuth state, PKCE verifier)."""
        now = self.clock()
        with self.lock:
            self.flows = {k: v for k, v in self.flows.items() if now - v['created'] < FLOW_SECONDS}
            while len(self.flows) >= MAX_FLOWS:   # drop the oldest: a flood of sign-ins cannot lock the team out
                self.flows.pop(min(self.flows, key=lambda k: self.flows[k]['created']))
            flow, state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(32), secrets.token_urlsafe(48)
            self.flows[digest(flow)] = dict(state=state, verifier=verifier, created=now)
        return flow, state, verifier

    def finish(self, flow: str | None, state: str | None) -> str | None:
        """The PKCE verifier when this browser started this sign-in; each flow is used at most once."""
        if not flow or not state:
            return None
        with self.lock:
            entry = self.flows.pop(digest(flow), None)
        if entry is None or self.clock() - entry['created'] >= FLOW_SECONDS:
            return None
        return entry['verifier'] if secrets.compare_digest(entry['state'], state) else None

    def create(self, login: str, token: str, token_seconds: int | None) -> tuple[str, Session]:
        """A session that ends with the token (GitHub's lifetime for it) or after 8 hours, whichever is first."""
        now = self.clock()
        expires = now + min(SESSION_SECONDS, token_seconds or SESSION_SECONDS)
        sid = secrets.token_urlsafe(32)
        session = Session(login=login, token=token, csrf=secrets.token_urlsafe(32), created=now, last_seen=now,
                          expires=expires)
        with self.lock:
            self._sweep(now)
            if len(self.live) >= MAX_SESSIONS:   # drop the oldest rather than refuse a team member
                oldest = min(self.live, key=lambda k: self.live[k].last_seen)
                self.live.pop(oldest)
            self.live[digest(sid)] = session
        return sid, session

    def _sweep(self, now: float) -> None:
        self.live = {k: s for k, s in self.live.items()
                     if now < s.expires and now - s.last_seen < IDLE_SECONDS}

    def get(self, sid: str | None) -> Session | None:
        if not sid or len(sid) > 128:
            return None
        now = self.clock()
        with self.lock:
            session = self.live.get(digest(sid))
            if session is None:
                return None
            if now >= session.expires or now - session.last_seen >= IDLE_SECONDS:
                self.live.pop(digest(sid), None)
                return None
            session.last_seen = now
            return session

    def end(self, sid: str | None) -> Session | None:
        if not sid:
            return None
        with self.lock:
            return self.live.pop(digest(sid), None)

    def take_decision_slot(self, login: str) -> float | None:
        """Book one of the login's decisions for this hour (kept per login, so signing in again does not reset
        it); the booking's time, or None when the hour's decisions are used up."""
        now = self.clock()
        with self.lock:
            booked = [t for t in self.decisions.get(login.casefold(), []) if now - t < 3600]
            if len(booked) >= DECISIONS_PER_HOUR:
                self.decisions[login.casefold()] = booked
                return None
            self.decisions[login.casefold()] = booked + [now]
            return now

    def return_decision_slot(self, login: str, booked: float) -> None:
        """Give a booking back when GitHub refused the decision, so a GitHub failure does not use up the hour."""
        with self.lock:
            mine = self.decisions.get(login.casefold(), [])
            if booked in mine:
                mine.remove(booked)


# ---- data ----------------------------------------------------------------------------------------------------
class AdminData:
    """The console's read-only data. Each source fails on its own: its panel shows the error, the rest still load.
    GitHub-backed views are cached for a minute so several open consoles do not spend the API allowance."""

    def __init__(self, *, server_status: Callable[[], dict], recent_runs: Callable[[], list[dict]],
                 review: Callable | None = None, catalogue: Callable | None = None, spend: Callable | None = None,
                 history: Callable | None = None, refresh_directory: Callable[[], object] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.server_status, self.recent_runs = server_status, recent_runs
        self._refresh_directory = refresh_directory or default_refresh_directory
        self._review = review or default_review
        self._catalogue = catalogue or default_catalogue
        self._spend = spend or default_spend
        self._history = history or default_history
        self.clock = clock
        self.cache: dict[str, tuple[float, dict]] = {}
        self.lock = threading.Lock()

    def _cached(self, key: str, make: Callable[[], dict], *, fresh: bool = False) -> dict:
        now = self.clock()
        with self.lock:
            hit = self.cache.get(key)
        if hit and not fresh and now - hit[0] < CACHE_SECONDS:
            return hit[1]
        value = make()
        with self.lock:
            self.cache[key] = (now, value)
        return value

    def review(self, reader, *, fresh: bool = False) -> dict:
        """The review queue. A fresh read (Refresh, and every decision) first rewrites the local copy of the shop
        directory and its evidence records from the database, so a shop discovery flagged after this server started
        is judged on its stored record, the one the Shop decision workflow re-checks."""
        def read():
            if fresh:
                try:
                    self._refresh_directory()
                except Exception as exc:  # noqa: BLE001 - the queue is still read; its errors say why
                    queue = self._review(reader)
                    return dict(queue, errors=[*(queue.get('errors') or []), ov.failure('shop directory', exc)])
            return self._review(reader)
        return self._cached('review', read, fresh=fresh)

    def health(self, reader) -> dict:
        catalogue = self._cached('catalogue', lambda: self._catalogue(reader))
        return dict(server=self.server_status(), catalogue=catalogue)

    def spend(self) -> dict:
        return self._cached('spend', self._spend)

    def history(self) -> dict:
        return self._cached('history', self._history)

    def searches(self) -> dict:
        try:
            return dict(runs=[search_summary(r) for r in self.recent_runs()][:50], errors=[])
        except Exception as exc:  # noqa: BLE001 - one panel's failure, named, never a crash
            return dict(runs=None, errors=[ov.failure('searches', exc)])


def default_refresh_directory() -> None:
    from app.scout import shops as shop_dir
    if shop_dir.source() == 'database':
        shop_dir.ensure_current(force=True)


def default_review(reader) -> dict:
    try:
        return ov.review_queue(reader)
    except Exception as exc:  # noqa: BLE001
        return dict(generated_at=ov.iso(ov.utcnow()), items=None, errors=[ov.failure('review', exc)])


def default_catalogue(reader) -> dict:
    from app.scout import shops as shop_dir
    store, why = ov.opened('catalogue', ov.open_store)
    try:
        issue = os.environ.get('CATALOG_HEALTH_ISSUE', '')
        return ov.catalogue_view(shop_dir.load(), store, reader, store_error=why,
                                 health_issue=int(issue) if issue.isdigit() else None)
    except Exception as exc:  # noqa: BLE001
        return dict(generated_at=ov.iso(ov.utcnow()), shops=None, errors=[ov.failure('catalogue', exc)])
    finally:
        if store is not None:
            store.engine.dispose()


def default_spend() -> dict:
    reader, why = ov.opened('ledger', ov.open_ledger)
    try:
        return ov.spend_view(reader, reader_error=why)
    except Exception as exc:  # noqa: BLE001
        return dict(generated_at=ov.iso(ov.utcnow()), campaign=None, errors=[ov.failure('ledger', exc)])
    finally:
        if reader is not None:
            reader.engine.dispose()


def default_history(limit: int = 200) -> dict:
    from app.scout.shop_store import ShopDirectory
    try:
        directory = ShopDirectory.from_env()
    except Exception as exc:  # noqa: BLE001
        return dict(events=None, discovery=None, errors=[ov.failure('shop history', exc)])
    try:
        return history_view(directory.events(limit=limit))
    except Exception as exc:  # noqa: BLE001
        return dict(events=None, discovery=None, errors=[ov.failure('shop history', exc)])
    finally:
        directory.engine.dispose()


def history_view(rows: list[dict]) -> dict:
    """Shop history rows, newest first, and the discovery rounds among them (actor ``workflow:Shop discovery#N``)."""
    events, rounds = [], {}
    for row in rows:
        event = dict(at=ov.iso(row.get('at')), shop_id=row.get('shop_id'), kind=row.get('kind'),
                     from_status=row.get('from_status'), to_status=row.get('to_status'),
                     changes=sorted((row.get('changes') or {}).keys()), reason=str(row.get('reason') or '')[:500],
                     actor=row.get('actor'), evidence_ref=row.get('evidence_ref'))
        events.append(event)
        actor = str(row.get('actor') or '')
        if actor.startswith('workflow:') and 'discovery' in actor.casefold():
            run = actor.partition('#')[2] or None
            entry = rounds.setdefault(actor, dict(run_id=run, workflow=actor.partition(':')[2].partition('#')[0],
                                                  first_at=event['at'], last_at=event['at'], to_status={}))
            entry['first_at'] = min(filter(None, (entry['first_at'], event['at'])), default=None)
            entry['last_at'] = max(filter(None, (entry['last_at'], event['at'])), default=None)
            key = event['to_status'] or event['kind'] or 'other'
            entry['to_status'][key] = entry['to_status'].get(key, 0) + 1
    discovery = sorted(rounds.values(), key=lambda r: r['last_at'] or '', reverse=True)
    return dict(events=events, discovery=discovery, errors=[])


def count(value) -> int | None:
    if isinstance(value, (list, tuple, dict)):
        return len(value)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def search_summary(record: dict) -> dict:
    """One buyer search for the console: what was asked, how it ended, and its trace in numbers. Unknown is None."""
    result = record.get('result') or {}
    calls = result.get('model_calls') if isinstance(result.get('model_calls'), list) else []
    failed = [c for c in calls if isinstance(c, dict) and str(c.get('status') or 'ok') not in ('ok', 'completed')]
    spend = result.get('spend')
    return dict(run_id=record.get('run_id') or result.get('run_id'), source=record.get('source'),
                when=record.get('when'), design=record.get('design'),
                request=str(record.get('text') or (result.get('request') or {}).get('text') or '')[:300],
                state=record.get('status'), outcome=result.get('status'), error=record.get('error'),
                seconds=result.get('seconds'), spend=spend if isinstance(spend, (str, int, float, dict)) else None,
                model_calls=count(result.get('model_calls')), failed_model_calls=len(failed) if calls else None,
                tool_calls=count(result.get('tool_calls')), retailer_requests=count(result.get('retailer_requests')),
                offers=count(result.get('offers')), fallback=result.get('fallback'),
                warnings=[str(w)[:300] for w in (result.get('warnings') or [])][:10])


# ---- decisions --------------------------------------------------------------------------------------------------
class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: Literal['approve', 'reject', 'block']
    issue: int = Field(ge=1, le=10_000_000)
    shop_id: str = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=10, max_length=500)
    checks: list[Literal['lebanese', 'currency', 'delivery', 'products', 'own_stock']] = Field(default_factory=list,
                                                                                                max_length=5)
    confirm: str = Field(max_length=80)


def check_decision(body: DecisionRequest, review: dict) -> dict[str, str]:
    """The workflow inputs for a decision the console allows, or HTTPException(422/409) with a fixed reason.

    The issue must be an open shop-review issue in the queue just read; the shop must be one it names; the shop id
    must be typed again; an approve may waive only checks that failed or were unclear for that shop."""
    if not SHOP_ID.fullmatch(body.shop_id):
        raise HTTPException(422, 'That is not a shop id.')
    if body.confirm != body.shop_id:
        raise HTTPException(422, 'Type the shop id exactly to confirm.')
    reason = ' '.join(body.reason.split())
    if CONTROL.search(body.reason) or len(reason) < 10 or reason.startswith('-'):
        # A leading "-" would be read as an option by the workflow's command line, after "sent" was shown.
        raise HTTPException(422, 'Give a reason of at least 10 characters, as plain text, not starting with "-".')
    items = review.get('items')
    if items is None:
        raise HTTPException(409, 'The review queue could not be read, so the decision cannot be checked.')
    item = next((i for i in items if i.get('number') == body.issue and i.get('kind') == 'issue'), None)
    if item is None:
        raise HTTPException(409, 'That issue is not an open shop-review issue.')
    shop = next((s for s in item.get('shops') or [] if s.get('shop_id') == body.shop_id), None)
    if shop is None:
        text = f"{item.get('title') or ''}\n{(item.get('recommendation') or {}).get('text') or ''}"
        # The id as a whole word: "abc" must not match inside "abc.com.lb" or "x-abc".
        if item.get('shops') or not re.search(rf'(?<![\w.-]){re.escape(body.shop_id)}(?![\w-]|\.\w)', text):
            raise HTTPException(409, 'That issue does not name this shop.')
    checks = sorted(set(body.checks))
    if body.decision != 'approve' and checks:
        raise HTTPException(422, 'Only an approve waives checks.')
    if checks and shop is not None:
        open_checks = {c.get('check') for c in shop.get('checks') or []}
        if not set(checks) <= open_checks:
            raise HTTPException(422, 'An approve may only waive checks that failed or were unclear for this shop.')
    if body.decision == 'approve' and shop is None and checks:
        raise HTTPException(409, 'This issue has no stored evidence record; waive checks on GitHub instead.')
    return dict(decision=body.decision, shop_id=body.shop_id, issue=str(body.issue), reason=reason,
                checks=','.join(checks))


# ---- routes ------------------------------------------------------------------------------------------------------
def audit(event: str, **fields) -> None:
    """One line on the server log per sign-in and decision. Never a token, a code or a cookie."""
    line = dict(at=datetime.now(timezone.utc).isoformat(timespec='seconds'), event=f'admin.{event}', **fields)
    print(json.dumps(line, ensure_ascii=True), file=sys.stderr, flush=True)


def install(app: FastAPI, config: AdminConfig, data: AdminData, *, github: GitHubApp | None = None,
            sessions: Sessions | None = None) -> None:
    """Add /admin and /admin/api/* to the scout demo app."""
    github = github or GitHubApp(config)
    sessions = sessions or Sessions()
    app.state.admin_sessions = sessions
    recent: list[dict] = []   # this server's decisions since it started, for the console's own list
    recent_lock = threading.Lock()

    def harden(response: Response, nonce: str | None = None) -> Response:
        if nonce:
            policy = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                      "connect-src 'self'; img-src 'self' data:; form-action 'self' https://github.com; "
                      "base-uri 'none'; frame-ancestors 'none'")
        else:
            policy = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        response.headers['Content-Security-Policy'] = policy
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['Cross-Origin-Opener-Policy'] = 'same-origin'
        response.headers['Cache-Control'] = 'no-store'
        return response

    def page(body: str, status: int = 200) -> HTMLResponse:
        nonce = secrets.token_urlsafe(16)
        return harden(HTMLResponse(body.replace('{{nonce}}', nonce), status_code=status), nonce)

    def session_of(request: Request) -> tuple[str | None, Session | None]:
        sid = request.cookies.get(config.cookie)
        session = sessions.get(sid)
        if session is not None and not config.allowed(session.login):   # the allowlist changed: out at once
            sessions.end(sid)
            return sid, None
        return sid, session

    def required(request: Request, *, csrf: bool = False) -> Session:
        _, session = session_of(request)
        if session is None:
            raise HTTPException(401, 'Sign in again.')
        if csrf:
            given = request.headers.get('x-csrf-token') or ''
            if not secrets.compare_digest(given.encode(), session.csrf.encode()):
                raise HTTPException(403, 'The page is out of date; reload it.')
        return session

    def set_cookie(response: Response, name: str, value: str, *, max_age: int, same_site: str) -> None:
        response.set_cookie(name, value, max_age=max_age, path='/', secure=config.secure, httponly=True,
                            samesite=same_site)

    def clear_cookie(response: Response, name: str, same_site: str) -> None:
        response.set_cookie(name, '', max_age=0, path='/', secure=config.secure, httponly=True, samesite=same_site)

    def json_out(value, status: int = 200) -> JSONResponse:
        return harden(JSONResponse(value, status_code=status))

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        response = JSONResponse({'detail': exc.detail}, status_code=exc.status_code, headers=exc.headers)
        return harden(response) if request.url.path.startswith('/admin') else response

    @app.get('/admin', response_class=HTMLResponse)
    def console(request: Request):
        _, session = session_of(request)
        if session is None:
            return page(SIGN_IN_PAGE.replace('{{message}}', ''))
        return page(CONSOLE_PAGE.replace('{{login}}', html.escape(session.login))
                    .replace('{{csrf}}', html.escape(session.csrf)))

    @app.post('/admin/login')
    def login():
        flow, state, verifier = sessions.begin()
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        response = RedirectResponse(github.authorize_url(state, challenge), status_code=303)
        # Lax, not Strict: GitHub's redirect back is a cross-site navigation and must carry this cookie.
        set_cookie(response, config.flow_cookie, flow, max_age=FLOW_SECONDS, same_site='lax')
        return harden(response)

    @app.get('/admin/callback', response_class=HTMLResponse)
    def callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None):
        verifier = sessions.finish(request.cookies.get(config.flow_cookie), state)

        def refuse(message: str, status: int) -> HTMLResponse:
            response = page(SIGN_IN_PAGE.replace('{{message}}', f'<p class="error" role="alert">{message}</p>'),
                            status)
            clear_cookie(response, config.flow_cookie, 'lax')
            return response

        if error or not code or len(code) > 200:
            return refuse('Sign-in was cancelled or did not finish. Try again.', 400)
        if verifier is None:
            return refuse('This sign-in link is not from this browser or has expired. Try again.', 400)
        try:
            token, expires = github.exchange(code, verifier)
        except AuthError:
            return refuse('GitHub did not accept the sign-in. Try again.', 502)
        try:
            login_name = github.user(token)
        except AuthError:
            github.revoke(token)
            return refuse('GitHub did not say who signed in. Try again.', 502)
        if not config.allowed(login_name):
            github.revoke(token)
            audit('refused', login=login_name)
            return refuse('This console is only for the TechScout team. Your GitHub account is not on its list.', 403)
        sid, session = sessions.create(login_name, token, expires)
        audit('signed_in', login=login_name)
        # A small page that moves on to /admin itself: after a cross-site redirect the browser would not send the
        # SameSite=Strict session cookie, so the console would look signed out.
        response = page(BOUNCE_PAGE)
        set_cookie(response, config.cookie, sid, max_age=int(session.expires - session.created), same_site='strict')
        clear_cookie(response, config.flow_cookie, 'lax')
        return response

    @app.post('/admin/logout')
    def logout(request: Request):
        session = required(request, csrf=True)
        sid = request.cookies.get(config.cookie)
        sessions.end(sid)
        revoked = github.revoke(session.token)
        audit('signed_out', login=session.login, revoked=revoked)
        response = json_out({'signed_out': True, 'token_revoked': revoked})
        clear_cookie(response, config.cookie, 'strict')
        return response

    @app.get('/admin/api/me')
    def me(request: Request):
        session = required(request)
        return json_out(dict(login=session.login, expires_at=ov.epoch(session.expires), repo=config.repo,
                             idle_minutes=IDLE_SECONDS // 60))

    @app.get('/admin/api/review')
    def review(request: Request, fresh: bool = False):
        session = required(request)
        return json_out(data.review(TokenGitHubReader(github, session.token), fresh=fresh))

    @app.get('/admin/api/health')
    def health(request: Request):
        session = required(request)
        return json_out(data.health(TokenGitHubReader(github, session.token)))

    @app.get('/admin/api/searches')
    def searches(request: Request):
        required(request)
        return json_out(data.searches())

    @app.get('/admin/api/spend')
    def spend(request: Request):
        required(request)
        return json_out(data.spend())

    @app.get('/admin/api/history')
    def history(request: Request):
        required(request)
        with recent_lock:
            mine = list(recent)
        return json_out(dict(data.history(), console_decisions=mine))

    @app.post('/admin/api/decisions')
    def decide(request: Request, body: DecisionRequest):
        session = required(request, csrf=True)
        # Always against a fresh read of the queue: an issue closed a minute ago must not take a decision.
        inputs = check_decision(body, data.review(TokenGitHubReader(github, session.token), fresh=True))
        booked = sessions.take_decision_slot(session.login)
        if booked is None:
            raise HTTPException(429, f'At most {DECISIONS_PER_HOUR} decisions an hour from one admin.')
        try:
            github.dispatch(session.token, inputs)
        except AuthError as exc:
            sessions.return_decision_slot(session.login, booked)
            audit('decision_refused', login=session.login, decision=inputs['decision'], shop_id=inputs['shop_id'],
                  issue=inputs['issue'], why=str(exc))
            raise HTTPException(502, str(exc)) from None
        entry = dict(at=datetime.now(timezone.utc).isoformat(timespec='seconds'), login=session.login,
                     decision=inputs['decision'], shop_id=inputs['shop_id'], issue=int(inputs['issue']),
                     checks=inputs['checks'].split(',') if inputs['checks'] else [], reason=inputs['reason'])
        with recent_lock:
            recent.insert(0, entry)
            del recent[50:]
        audit('decision_sent', **{k: v for k, v in entry.items() if k not in ('at', 'reason')})
        return json_out(dict(status='sent', decision=entry,
                             runs_url=f'{GITHUB_WEB}/{config.repo}/actions/workflows/{config.workflow}',
                             issue_url=f'{GITHUB_WEB}/{config.repo}/issues/{inputs["issue"]}'), 202)


# ---- pages -----------------------------------------------------------------------------------------------------------
STYLE = r"""
:root{color-scheme:light;--bg:#f9f9fb;--side:#f0f1f5;--surface:#fff;--text:#161923;--muted:#646b78;--border:#e4e6ec;
--accent:#315ef5;--accent-hover:#254bd1;--warn-bg:#fff1d6;--warn:#75500c;--ok-bg:#dff5ea;--ok:#126341;--bad-bg:#fde5e5;
--bad:#9b1c1c}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#14161b;--side:#1a1d24;--surface:#20242d;--text:#f0f1f5;
--muted:#a4adbd;--border:#343a46;--accent:#5b7cff;--accent-hover:#7a95ff;--warn-bg:#392c19;--warn:#f5cf88;--ok-bg:#19382c;
--ok:#8fe0b6;--bad-bg:#3d1d1d;--bad:#f5a5a5}}
*,*::before,*::after{box-sizing:border-box}
body{margin:0;font:14px/1.5 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:var(--bg);color:var(--text)}
button,input,textarea,select{font:inherit;color:inherit}
a{color:var(--accent)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
[hidden]{display:none!important}
.btn{display:inline-flex;align-items:center;gap:8px;min-height:40px;padding:8px 16px;border:0;border-radius:10px;
background:var(--accent);color:#fff;font-weight:600;cursor:pointer}
.btn:hover{background:var(--accent-hover)}
.btn.ghost{background:transparent;color:var(--text);border:1px solid var(--border)}
.btn:disabled{opacity:.6;cursor:wait}
.error{color:var(--bad);background:var(--bad-bg);padding:10px 12px;border-radius:8px}
"""

SIGN_IN_PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><meta name="referrer" content="same-origin">
<title>TechScout team console</title>
<style nonce="{{nonce}}">""" + STYLE + r"""
main{max-width:420px;margin:12vh auto;padding:32px 24px;background:var(--surface);border:1px solid var(--border);
border-radius:16px}
h1{margin:0 0 4px;font-size:22px}
p{color:var(--muted)}
</style></head><body><main>
<h1>TechScout team console</h1>
<p>For the TechScout team only. Sign in with your GitHub account. Buyers don't need an account to search.</p>
{{message}}
<form method="post" action="/admin/login"><button class="btn" type="submit">Sign in with GitHub</button></form>
<p><small>GitHub will ask you to authorize the TechScout team console. It can read this repository's issues and
start the Shop decision workflow as you, for 8 hours at most.</small></p>
<p><a href="/">Back to the search page</a></p>
</main></body></html>"""

BOUNCE_PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="referrer" content="same-origin">
<title>Signed in</title></head><body>
<p>Signed in. <a href="/admin">Open the team console</a>.</p>
<script nonce="{{nonce}}">location.replace('/admin')</script>
</body></html>"""

CONSOLE_PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><meta name="referrer" content="same-origin">
<meta name="csrf" content="{{csrf}}">
<title>TechScout team console</title>
<style nonce="{{nonce}}">""" + STYLE + r"""
header{display:flex;flex-wrap:wrap;align-items:center;gap:12px;padding:14px 20px;background:var(--side);
border-bottom:1px solid var(--border)}
header h1{margin:0;font-size:18px;flex:1}
.who{color:var(--muted)}
nav{display:flex;flex-wrap:wrap;gap:6px;padding:12px 20px;border-bottom:1px solid var(--border)}
nav button{border:0;background:transparent;padding:8px 14px;border-radius:9px;color:var(--muted);cursor:pointer}
nav button[aria-selected=true]{background:var(--surface);color:var(--text);font-weight:650;box-shadow:0 1px 3px #0001}
main{max-width:1100px;margin:0 auto;padding:20px 16px 60px}
.card{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:16px 18px;margin:0 0 14px}
.card h2,.card h3{margin:0 0 6px}
.card h2{font-size:17px}.card h3{font-size:15px}
.muted{color:var(--muted)}
.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.pill{display:inline-block;padding:1px 9px;border-radius:999px;font-size:12px;font-weight:600;background:var(--side)}
.pill.failed{background:var(--bad-bg);color:var(--bad)}
.pill.unclear{background:var(--warn-bg);color:var(--warn)}
.pill.ok{background:var(--ok-bg);color:var(--ok)}
blockquote{margin:6px 0;padding:6px 12px;border-left:3px solid var(--border);color:var(--text);white-space:pre-wrap;
overflow-wrap:anywhere}
.check{margin:10px 0;padding:10px 12px;border:1px solid var(--border);border-radius:10px}
details{margin:8px 0}
summary{cursor:pointer;font-weight:600}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--bg);padding:10px;border-radius:8px;margin:6px 0}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--border);vertical-align:top}
th{color:var(--muted);font-weight:600}
.scroll{overflow-x:auto}
form.decide{display:grid;gap:10px;margin-top:12px;padding-top:12px;border-top:1px solid var(--border)}
form.decide label{display:grid;gap:4px;font-weight:600}
form.decide select,form.decide input[type=text],form.decide textarea{padding:8px 10px;border:1px solid var(--border);
border-radius:8px;background:var(--bg);font-weight:400}
.checks{display:flex;flex-wrap:wrap;gap:12px;font-weight:400}
.note{padding:10px 12px;border-radius:8px;background:var(--warn-bg);color:var(--warn)}
.done{padding:10px 12px;border-radius:8px;background:var(--ok-bg);color:var(--ok)}
.stats{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px}
.stat{background:var(--bg);border-radius:10px;padding:10px 12px}
.stat b{display:block;font-size:18px}
</style></head><body>
<header><h1>TechScout team console</h1><span class="who">Signed in as <b>{{login}}</b></span>
<a class="btn ghost" href="/">Search page</a><button class="btn ghost" id="logout" type="button">Sign out</button></header>
<nav role="tablist" aria-label="Console sections">
<button role="tab" data-tab="review" aria-selected="true">Shops to review</button>
<button role="tab" data-tab="health" aria-selected="false">Health</button>
<button role="tab" data-tab="searches" aria-selected="false">Recent searches</button>
<button role="tab" data-tab="spend" aria-selected="false">Spend</button>
<button role="tab" data-tab="history" aria-selected="false">Shop history</button>
</nav>
<main id="main" aria-live="polite"></main>
<script nonce="{{nonce}}">
'use strict';
const CSRF=document.querySelector('meta[name=csrf]').content;
// Mark this browser as a team member's, so the main page shows its Team console link here only.
try{localStorage.setItem('techscout-team','1')}catch(e){}
const main=document.getElementById('main');
// Every value from the server, GitHub or a shop page is set as text, never parsed as HTML.
function el(tag,attrs,...kids){const n=document.createElement(tag);for(const [k,v] of Object.entries(attrs||{})){
 if(v===null||v===undefined||v===false)continue;if(k==='text')n.textContent=String(v);else if(k==='cls')n.className=v;
 else n.setAttribute(k,v===true?'':String(v));}for(const c of kids.flat()){if(c===null||c===undefined||c===false)continue;
 n.append(c instanceof Node?c:document.createTextNode(String(c)));}return n;}
function link(href,text){const safe=/^https:\/\//.test(String(href||''));return safe?el('a',{href,target:'_blank',rel:'noopener noreferrer',text:text||href}):el('span',{text:text||href||''});}
const unknown=v=>v===null||v===undefined?'unknown':v;
const yesNo=v=>v===true?'yes':v===false?'no':'unknown';
// null: the shop is not in the directory (a known answer, not an unknown one)
function listed(d){if(d===null)return 'no';if(!d||typeof d!=='object')return 'unknown';return d.trial?'on trial':d.enabled===false?'disabled':'live';}
function when(t){if(!t)return 'unknown';const d=new Date(t);return isNaN(d)?String(t):d.toLocaleString();}
async function api(path,opts){const r=await fetch(path,Object.assign({credentials:'same-origin',headers:{'Accept':'application/json'}},opts||{}));
 if(r.status===401){location.reload();throw new Error('signed out');}
 let body=null;try{body=await r.json();}catch(e){}
 if(!r.ok)throw new Error(body&&typeof body.detail==='string'?body.detail:('Error '+r.status));return body;}
function errors(list){return (list||[]).length?el('div',{cls:'note',role:'status'},'Some data could not be read: ',(list||[]).join('; ')):null;}
function loading(){main.replaceChildren(el('p',{cls:'muted',text:'Loading…'}));}
function failed(e){main.replaceChildren(el('p',{cls:'error',role:'alert',text:String(e.message||e)}));}

// ---- shops to review ----
function checkBlock(c){return el('div',{cls:'check'},
 el('div',{cls:'row'},el('span',{cls:'pill '+(c.state==='failed'?'failed':'unclear'),text:c.state}),el('b',{text:c.check})),
 el('p',{text:c.reason||''}),
 evidenceOf(c.evidence));}
// Quoted checks carry a list of {url, quote}; platform, robots and products carry one object of what was detected
// or counted; duplicate, blocked and evaluation checks carry none (their reason is the evidence).
function evidenceOf(ev){
 if(ev===null||ev===undefined)return null;
 if(!Array.isArray(ev))return el('pre',{text:typeof ev==='object'?JSON.stringify(ev,null,1):String(ev)});
 return ev.map(e=>typeof e==='object'&&e?el('div',{},e.url?link(e.url,e.url):null,e.quote?el('blockquote',{text:e.quote}):null,
   e.quote||e.url?null:el('pre',{text:JSON.stringify(e,null,1)})):el('pre',{text:String(e)}));}
function decisionForm(item,shop){
 const sid=shop?shop.shop_id:'';const open=shop?(shop.checks||[]).map(c=>c.check):[];
 const waivable=open.filter(c=>['lebanese','currency','delivery','products','own_stock'].includes(c));
 const f=el('form',{cls:'decide'});
 const decision=el('select',{name:'decision'},el('option',{value:'approve',text:'Approve: add on trial'}),
  el('option',{value:'reject',text:'Reject'}),el('option',{value:'block',text:'Block: never add this shop'}));
 const shopInput=shop?null:el('input',{type:'text',name:'shop_id',required:true,placeholder:'shop id named in the issue',autocomplete:'off'});
 const boxes=waivable.map(c=>el('label',{},el('input',{type:'checkbox',name:'checks',value:c}),' '+c));
 const checksRow=boxes.length?el('div',{},el('div',{text:'Checks to waive (only for approve)'}),el('div',{cls:'checks'},boxes)):null;
 const reason=el('textarea',{name:'reason',rows:3,minlength:10,maxlength:500,required:true,placeholder:'Why: this goes into the shop history and the issue comment'});
 const confirm=el('input',{type:'text',name:'confirm',required:true,autocomplete:'off',spellcheck:'false',
  'aria-label':'Type the shop id to confirm'});
 const out=el('div',{role:'status'});const submit=el('button',{cls:'btn',type:'submit',text:'Send decision to GitHub'});
 decision.addEventListener('change',()=>{boxes.forEach(b=>{const i=b.querySelector('input');i.disabled=decision.value!=='approve';if(i.disabled)i.checked=false;});});
 f.append(...[el('label',{},'Decision',decision),shopInput?el('label',{},'Shop id',shopInput):null,checksRow,
  el('label',{},'Reason',reason),
  el('label',{},el('span',{},'Type the shop id ',el('code',{text:sid||'(as above)'}),' to confirm'),confirm),
  el('p',{cls:'muted',text:'GitHub runs the Shop decision workflow as you. It re-checks the shop against the admission contract, records you as the decider and comments on the issue.'}),
  submit,out].filter(Boolean));
 f.addEventListener('submit',async ev=>{ev.preventDefault();submit.disabled=true;out.replaceChildren();
  const body={decision:decision.value,issue:item.number,shop_id:shop?sid:shopInput.value.trim(),reason:reason.value,
   checks:boxes.map(b=>b.querySelector('input')).filter(i=>i.checked).map(i=>i.value),confirm:confirm.value.trim()};
  try{const r=await api('/admin/api/decisions',{method:'POST',body:JSON.stringify(body),
    headers:{'Content-Type':'application/json','Accept':'application/json','X-CSRF-Token':CSRF}});
   out.replaceChildren(el('div',{cls:'done'},'Sent: GitHub is running the decision. ',link(r.runs_url,'Watch the run'),' · ',link(r.issue_url,'Open the issue')));
   f.querySelectorAll('input,select,textarea,button').forEach(x=>x.disabled=true);
  }catch(e){out.replaceChildren(el('p',{cls:'error',role:'alert',text:e.message}));submit.disabled=false;}});
 return f;}
function reviewItem(item){
 const card=el('article',{cls:'card'},el('h2',{},link(item.url,'#'+item.number+' '+item.title)),
  el('p',{cls:'muted',text:'Opened '+when(item.opened_at)+' · updated '+when(item.updated_at)+' · '+unknown(item.comments)+' comments'}));
 if(item.kind!=='issue'){card.append(el('p',{cls:'note',text:'This is a pull request; decide on GitHub.'}));return card;}
 if(item.note)card.append(el('p',{cls:'note',text:'No stored evidence record: '+item.note}));
 for(const s of item.shops||[]){
  const failedChecks=(s.checks||[]);
  card.append(el('section',{},el('h3',{},s.name||s.shop_id,' ',el('code',{text:s.shop_id}),' ',link(s.origin,s.origin)),
   el('p',{cls:'muted',text:'Checked '+when(s.checked_at)+' · in the directory: '+listed(s.in_directory)+' · pages read: '+(s.pages_read||[]).length}),
   el('h3',{text:'Why it was flagged'}),failedChecks.length?failedChecks.map(checkBlock):el('p',{text:'No failed or unclear checks.'}),
   el('p',{},'Passed: ',(s.passed_checks||[]).map(c=>el('span',{cls:'pill ok',text:c})).reduce((a,b)=>a.concat([b,' ']),[])),
   (s.waivers||[]).length?el('p',{cls:'muted',text:'Earlier waivers: '+s.waivers.map(w=>(w.checks||[]).join(', ')+' by '+w.approved_by).join('; ')}):null,
   el('details',{},el('summary',{text:'Pages read ('+(s.pages_read||[]).length+')'}),
    el('ul',{},(s.pages_read||[]).map(p=>el('li',{},link(p.url,p.url),' '+when(p.read_at)))))));
  card.append(decisionForm(item,s));}
 const rec=item.recommendation||{};
 card.append(el('details',{},el('summary',{text:'Recommendation by '+(rec.author||'unknown')+' (read the evidence first)'}),el('pre',{text:rec.text||''})));
 if(!(item.shops||[]).length)card.append(decisionForm(item,null));
 return card;}
async function showReview(fresh){loading();try{const r=await api('/admin/api/review'+(fresh?'?fresh=1':''));
 const head=el('div',{cls:'row'},el('p',{cls:'muted',text:'Open shop-review issues, oldest first. Read at '+when(r.generated_at)+'.'}),
  el('button',{cls:'btn ghost',type:'button',text:'Refresh'}));head.querySelector('button').addEventListener('click',()=>showReview(true));
 const list=r.items===null?[el('p',{cls:'error',text:'The review queue could not be read.'})]:
  (r.items.length?r.items.map(i=>{try{return reviewItem(i);}catch(e){   // one bad item never hides the others
   return el('article',{cls:'card'},el('p',{cls:'error',text:'#'+i.number+' could not be shown ('+e.message+'). Open it on GitHub: '}),link(i.url,i.url));}}):[el('p',{cls:'done',text:'Nothing to review. Every flagged shop has been decided.'})]);
 main.replaceChildren(head,errors(r.errors)||'',...list);}catch(e){failed(e);}}

// ---- health ----
function stat(label,value,tone){return el('div',{cls:'stat'},el('span',{cls:'muted',text:label}),el('b',{cls:tone||'',text:unknown(value)}));}
async function showHealth(){loading();try{const r=await api('/admin/api/health');const s=r.server||{},c=r.catalogue||{};
 const cat=s.catalog||{};
 const server=el('section',{cls:'card'},el('h2',{text:'This server'}),el('div',{cls:'stats'},
  stat('Running since',when(s.started_at)),stat('Search running now',s.busy?'yes':'no'),
  stat('Model provider key',s.provider_configured?'set':'missing'),stat('Ledger (budget) setting',s.ledger_configured?'set':'missing'),
  stat('Catalogue database setting',s.catalog_configured?'set':'missing'),stat('Shop list source',s.shops_source),
  stat('Latest catalogue',cat.run_id||cat.action||'unknown'),stat('Catalogue check',cat.action||cat.error||'not yet')));
 const shops=c.shops||[];const rows=shops.map(sh=>{const last=(sh.runs||[])[0]||{};const read=last.read||{};const snap=last.snapshot||{};
  const bad=(sh.alerts||[]).length;return el('tr',{},el('td',{},sh.name||sh.shop_id,el('div',{cls:'muted',text:sh.shop_id})),
   el('td',{},el('span',{cls:'pill '+(sh.state==='live'?'ok':sh.state==='trial'?'unclear':''),text:sh.state})),
   el('td',{text:sh.runs===null?'unknown':(last.run_id?when(last.started_at):'no run this week')}),
   el('td',{text:unknown(read.status)}),el('td',{text:snap.rows===undefined?'unknown':unknown(snap.rows)}),
   el('td',{},bad?el('span',{cls:'pill failed',text:bad+' alert'+(bad>1?'s':'')}):el('span',{cls:'muted',text:'none'})));});
 const lock=c.evaluation_lock;
 const cards=[server,el('section',{cls:'card'},el('h2',{text:'Catalogue: shops in the last 7 days'}),
  el('p',{cls:'muted',text:'Evaluation lock: '+(lock===null||lock===undefined?'unknown':lock.active?('active (issue #'+lock.issue+')'):'none')+
   ' · catalogue runs this week: '+(c.runs===null||c.runs===undefined?'unknown':c.runs.length)}),
  errors(c.errors)||'',el('div',{cls:'scroll'},el('table',{},el('thead',{},el('tr',{},['Shop','State','Last read','Read result','Rows','Alerts'].map(h=>el('th',{text:h})))),el('tbody',{},rows))))];
 const other=c.other_alerts||[];if(other.length)cards.push(el('section',{cls:'card'},el('h2',{text:'Whole-run alerts'}),
  el('ul',{},other.map(a=>el('li',{},a.check+': '+unknown(a.value)+' ',link(a.url,'(alert)'))))));
 main.replaceChildren(...cards);}catch(e){failed(e);}}

// ---- recent searches ----
function tone(x){if(x.error||x.state==='error'||['error','no_match','failed'].includes(x.outcome))return 'failed';
 if(['offers','ok','done'].includes(x.outcome))return 'ok';return x.outcome==='clarify'?'unclear':'';}
async function showSearches(){loading();try{const r=await api('/admin/api/searches');
 if(r.runs===null){main.replaceChildren(errors(r.errors));return;}
 const rows=r.runs.map(x=>el('tr',{},el('td',{text:when(x.when)}),el('td',{text:x.request}),el('td',{text:x.design||''}),
  el('td',{},el('span',{cls:'pill '+tone(x),text:x.error?'error':(x.outcome||x.state||'unknown')})),
  el('td',{text:x.seconds===null||x.seconds===undefined?'unknown':Math.round(x.seconds)+' s'}),
  el('td',{text:unknown(x.model_calls)+(x.failed_model_calls?' ('+x.failed_model_calls+' failed)':'')}),
  el('td',{text:unknown(x.offers)}),el('td',{text:yesNo(x.fallback)}),
  el('td',{},x.error?el('div',{cls:'error',text:x.error}):null,(x.warnings||[]).map(w=>el('div',{cls:'muted',text:w})))));
 main.replaceChildren(el('section',{cls:'card'},el('h2',{text:'Recent buyer searches'}),
  el('p',{cls:'muted',text:'Newest first: searches running on this server and saved runs. Use it to see where the agent fails.'}),
  errors(r.errors)||'',el('div',{cls:'scroll'},el('table',{},el('thead',{},el('tr',{},['When','Request','Design','Result','Time','Model calls','Offers','Fallback','Errors and warnings'].map(h=>el('th',{text:h})))),el('tbody',{},rows)))));
}catch(e){failed(e);}}

// ---- spend ----
async function showSpend(){loading();try{const r=await api('/admin/api/spend');const c=r.campaign;
 const cards=[el('section',{cls:'card'},el('h2',{text:'Campaign budget'}),errors(r.errors)||'',c?el('div',{cls:'stats'},
  stat('Budget (USD)',c.budget_usd),stat('Spent (USD)',c.charged_usd),stat('Left (USD)',c.left_usd),stat('Paid model calls',c.paid_calls),
  stat('Page reads',c.fetches),stat('Blocked',yesNo(c.blocked))):el('p',{cls:'muted',text:'Unknown: the ledger could not be read.'}),
  r.dashboards?el('p',{},Object.values(r.dashboards).map(d=>[link(d.url,d.name),' ']).flat()):null)];
 if(r.budgets)cards.push(el('section',{cls:'card'},el('h2',{text:'Budget scopes'}),el('div',{cls:'scroll'},el('table',{},
  el('thead',{},el('tr',{},['Scope','USD used','USD limit','Page reads','Read limit'].map(h=>el('th',{text:h})))),
  el('tbody',{},r.budgets.map(b=>el('tr',{},el('td',{text:b.scope}),el('td',{text:unknown((b.used||{}).usd)}),
   el('td',{text:(b.limits||{}).usd===undefined?'—':unknown(b.limits.usd)}),el('td',{text:unknown((b.used||{}).fetches)}),
   el('td',{text:(b.limits||{}).fetches===undefined?'—':unknown(b.limits.fetches)}))))))));
 if(r.scout_runs)cards.push(el('section',{cls:'card'},el('h2',{text:'Scout runs this week'}),el('div',{cls:'scroll'},el('table',{},
  el('thead',{},el('tr',{},['Run','Started','Model calls','Charged USD','Unsettled USD'].map(h=>el('th',{text:h})))),
  el('tbody',{},r.scout_runs.map(s=>el('tr',{},el('td',{text:s.run_id}),el('td',{text:when(s.started_at)}),el('td',{text:unknown(s.model_calls)}),
   el('td',{text:unknown(s.charged_usd)}),el('td',{text:unknown(s.unsettled_usd)}))))))));
 main.replaceChildren(...cards);}catch(e){failed(e);}}

// ---- shop history ----
async function showHistory(){loading();try{const r=await api('/admin/api/history');const cards=[];
 if((r.console_decisions||[]).length)cards.push(el('section',{cls:'card'},el('h2',{text:'Decisions sent from this console'}),
  el('ul',{},r.console_decisions.map(d=>el('li',{},when(d.at)+' · '+d.login+' · '+d.decision+' '+d.shop_id+' (#'+d.issue+')'+(d.checks.length?' waiving '+d.checks.join(', '):'')+': '+d.reason)))));
 cards.push(el('section',{cls:'card'},el('h2',{text:'Discovery rounds'}),errors(r.errors)||'',
  r.discovery===null?el('p',{cls:'muted',text:'Unknown: the shop history could not be read.'}):
  r.discovery.length?el('ul',{},r.discovery.map(d=>el('li',{},when(d.last_at)+' · run '+(d.run_id||'?')+': '+Object.entries(d.to_status).map(([k,v])=>v+' '+k).join(', ')))):
  el('p',{cls:'muted',text:'No discovery round in the latest history.'})));
 if(r.events)cards.push(el('section',{cls:'card'},el('h2',{text:'Every shop change, newest first'}),el('div',{cls:'scroll'},el('table',{},
  el('thead',{},el('tr',{},['When','Shop','Change','Who','Why'].map(h=>el('th',{text:h})))),
  el('tbody',{},r.events.map(e=>el('tr',{},el('td',{text:when(e.at)}),el('td',{text:e.shop_id||'(host)'}),
   el('td',{text:e.kind+(e.to_status?': '+(e.from_status||'new')+' → '+e.to_status:'')+(e.changes.length?' ('+e.changes.join(', ')+')':'')}),
   el('td',{text:e.actor}),el('td',{},e.reason,e.evidence_ref&&/^https:\/\//.test(e.evidence_ref)?[' ',link(e.evidence_ref,'(evidence)')]:''))))))));
 main.replaceChildren(...cards);}catch(e){failed(e);}}

const VIEWS={review:()=>showReview(false),health:showHealth,searches:showSearches,spend:showSpend,history:showHistory};
document.querySelectorAll('nav [data-tab]').forEach(b=>b.addEventListener('click',()=>{
 document.querySelectorAll('nav [data-tab]').forEach(x=>x.setAttribute('aria-selected',String(x===b)));VIEWS[b.dataset.tab]();}));
document.getElementById('logout').addEventListener('click',async()=>{try{await api('/admin/logout',{method:'POST',
 headers:{'X-CSRF-Token':CSRF,'Accept':'application/json'}});}catch(e){}location.replace('/admin');});
showReview(false);
</script></body></html>"""
