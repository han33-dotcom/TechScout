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

    @app.get('/admin/api/server')
    def server(request: Request):
        """Health's fast half: this server's own state, without the catalogue or GitHub."""
        required(request)
        return json_out(data.server_status())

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
LOGO = ('<svg class="logo" viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="20" fill="none" '
        'stroke="white" stroke-width="2" opacity=".5"/><path d="M32 8V16 M32 48V56 M8 32H16 M48 32H56" stroke="white" '
        'stroke-width="2.5" stroke-linecap="round"/><path d="M20 34L44 19L35 43L29 35Z" fill="white"/></svg>')
# The colours, and the saved theme ('techscout-theme'), are the scout page's (app/scout/page.py).
STYLE = r"""
:root{color-scheme:light;--bg:#f9f9fb;--side:#f0f1f5;--surface:#fff;--text:#161923;--muted:#646b78;--border:#e4e6ec;
--field:#d9dce4;--accent:#315ef5;--accent-hover:#254bd1;--blue:#315ef5;--active:#e8edff;--warn-bg:#fff1d6;--warn:#75500c;
--ok-bg:#e5f4eb;--ok:#18633c;--bad-bg:#fff0ef;--bad:#a12624}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){color-scheme:dark;--bg:#14161b;--side:#1a1d24;
--surface:#20242d;--text:#f0f1f5;--muted:#a4adbd;--border:#343a46;--field:#414857;--blue:#9aafff;--active:#2b3659;
--warn-bg:#392c19;--warn:#f5cf88;--ok-bg:#19382c;--ok:#a3e2be;--bad-bg:#3b2024;--bad:#ffb4b2}}
:root[data-theme=dark]{color-scheme:dark;--bg:#14161b;--side:#1a1d24;--surface:#20242d;--text:#f0f1f5;--muted:#a4adbd;
--border:#343a46;--field:#414857;--blue:#9aafff;--active:#2b3659;--warn-bg:#392c19;--warn:#f5cf88;--ok-bg:#19382c;
--ok:#a3e2be;--bad-bg:#3b2024;--bad:#ffb4b2}
*,*::before,*::after{box-sizing:border-box}
html,body{margin:0}
body{font:14px/1.5 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:var(--bg);color:var(--text)}
button,input,textarea,select{font:inherit;color:inherit}
button{cursor:pointer;touch-action:manipulation}
a{color:var(--blue)}
:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
[hidden]{display:none!important}
svg{display:block}
.logo{flex:none;width:28px;height:28px;border-radius:8px;background:var(--accent)}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:40px;padding:8px 16px;border:0;
border-radius:11px;background:var(--accent);color:#fff;font-weight:600;text-decoration:none}
.btn:hover{background:var(--accent-hover)}
.btn.ghost{background:var(--surface);color:var(--text);border:1px solid var(--border)}
.btn.ghost:hover{background:var(--active)}
.btn:disabled{opacity:.6;cursor:wait}
.error{margin:0 0 12px;color:var(--bad);background:var(--bad-bg);padding:10px 12px;border-radius:10px}
"""

THEME_SCRIPT = ("try{const t=localStorage.getItem('techscout-theme');"
                "if(t==='light'||t==='dark')document.documentElement.dataset.theme=t}catch(e){}")

SIGN_IN_PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><meta name="referrer" content="same-origin">
<title>TechScout team console</title>
<script nonce="{{nonce}}">""" + THEME_SCRIPT + r"""</script>
<style nonce="{{nonce}}">""" + STYLE + r"""
body{display:flex;min-height:100vh;min-height:100dvh}
main{width:min(100%,400px);margin:auto;padding:16px 0}
.card{margin:0 16px;padding:34px 32px 28px;border:1px solid var(--field);border-radius:22px;background:var(--surface);
box-shadow:0 14px 44px #1619230f}
.logo{width:54px;height:54px;margin:0 auto 12px;border-radius:16px;box-shadow:0 8px 24px #315ef52b}
h1{margin:0;text-align:center;font-size:24px;font-weight:750;letter-spacing:-1px}h1 span{color:var(--blue)}
.sub{margin:2px 0 22px;text-align:center;color:var(--muted)}
.btn{width:100%;height:48px;border-radius:13px;font-size:15px}
small{display:block;margin:14px 0;color:var(--muted)}
.back{margin:0;text-align:center}
@media(max-width:480px){.card{padding:30px 22px 24px}}
</style></head><body><main><div class="card">
""" + LOGO + r"""
<h1>techscout<span>.</span></h1><p class="sub">Team console, for the TechScout team only</p>
{{message}}
<form method="post" action="/admin/login"><button class="btn" type="submit">Sign in with GitHub</button></form>
<small>GitHub will ask you to authorize the TechScout team console. It can read this repository's issues and
start the Shop decision workflow as you, for 8 hours at most.</small>
<p class="back"><a href="/">Back to the search page</a></p>
</div></main></body></html>"""

BOUNCE_PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="referrer" content="same-origin">
<title>Signed in</title></head><body>
<p>Signed in. <a href="/admin">Open the team console</a>.</p>
<script nonce="{{nonce}}">location.replace('/admin')</script>
</body></html>"""

CONSOLE_STYLE = r"""
.app{display:flex;height:100vh;height:100dvh;overflow:hidden}
.side{flex:0 0 220px;display:flex;flex-direction:column;padding:14px 10px;background:var(--side);
border-right:1px solid var(--border);overflow:auto}
.brand{display:flex;align-items:center;gap:9px;margin-bottom:16px;padding:4px 10px;font-size:20px;letter-spacing:-1px;
font-weight:750;color:var(--text);text-decoration:none;white-space:nowrap}
.brand i{color:var(--blue);font-style:normal}
.tabs{display:flex;flex-direction:column;gap:2px}
.tabs button,.foot a,.foot button{display:flex;align-items:center;gap:11px;min-height:40px;padding:9px 12px;border:0;
border-radius:9px;background:transparent;color:var(--muted);text-align:left;text-decoration:none}
.tabs svg,.foot svg,.icon-btn svg{flex:none;width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.6;
stroke-linecap:round;stroke-linejoin:round}
.tabs button[aria-selected=true]{background:var(--active);color:var(--text);font-weight:600}
.tabs .short{display:none}
.foot{display:grid;margin-top:auto;padding-top:10px;border-top:1px solid var(--border)}
.who{padding:6px 12px;color:var(--muted);font-size:12px;overflow-wrap:anywhere}
.right{flex:1;min-width:0;display:flex;flex-direction:column}
.top{flex:none;display:flex;align-items:center;gap:10px;height:65px;padding:0 24px;border-bottom:1px solid var(--border)}
.top h1{flex:1;margin:0;font-size:18px;letter-spacing:-.4px}
.top .brand{display:none;flex:1;margin:0;padding:0;font-size:19px}
.icon-btn{display:grid;place-items:center;width:36px;height:36px;padding:0;border:1px solid var(--border);border-radius:8px;
background:var(--surface);color:var(--text)}
.icon-btn.phone{display:none}
.content{position:relative;flex:1;min-height:0;overflow:auto;overscroll-behavior:contain}
#main{max-width:1060px;margin:0 auto;padding:22px 24px 60px;outline:none}
.sr{position:absolute;top:0;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.card{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:18px 20px;margin:0 0 14px;
overflow-wrap:anywhere}
.card h2,.card h3,.card h4{margin:0 0 6px;letter-spacing:-.2px}
.card h2{font-size:17px}.card h3{font-size:16px}.card h4{margin-top:14px;font-size:14px}
.card p{margin:0 0 8px}
.muted{color:var(--muted)}
.row{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center}
.head{justify-content:space-between;margin-bottom:14px}
.pill{display:inline-block;padding:1px 9px;border-radius:999px;font-size:12px;font-weight:600;background:var(--side)}
.pill.failed{background:var(--bad-bg);color:var(--bad)}
.pill.unclear{background:var(--warn-bg);color:var(--warn)}
.pill.ok{background:var(--ok-bg);color:var(--ok)}
blockquote{margin:6px 0;padding:6px 12px;border-left:3px solid var(--field);white-space:pre-wrap;overflow-wrap:anywhere}
.check{margin:8px 0;padding:12px 14px;border:1px solid var(--border);border-radius:11px}
.check p{margin:6px 0}
dl.facts{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:4px 16px;margin:6px 0;font-size:13px}
dl.facts dt{color:var(--muted)}dl.facts dd{margin:0}dl.facts dl.facts{margin:0}
details{margin:10px 0}
summary{cursor:pointer;font-weight:600}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;background:var(--bg);padding:12px;border-radius:10px;margin:6px 0}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:8px;border-bottom:1px solid var(--border);vertical-align:top}
tr:last-child td{border-bottom:0}
th{color:var(--muted);font-weight:600;white-space:nowrap}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
time,td.num,td .pill{white-space:nowrap}
table{overflow-wrap:break-word}
.sub{color:var(--muted);font-size:12px}
.empty{padding:26px 12px;text-align:center;color:var(--muted)}
form.decide{display:grid;gap:14px;margin-top:16px;padding-top:16px;border-top:1px solid var(--border)}
form.decide label.f{display:grid;gap:5px;font-weight:600}
form.decide select,form.decide input[type=text],form.decide textarea{width:100%;padding:10px 12px;
border:1px solid var(--field);border-radius:11px;background:var(--bg);font-weight:400}
fieldset{margin:0;padding:0;border:0}legend{padding:0;margin-bottom:4px;font-weight:600}
.tick{display:flex;align-items:center;gap:9px;min-height:32px}
.tick input{width:17px;height:17px;margin:0;accent-color:var(--accent)}
form.decide .btn{justify-self:start}
form.decide p{margin:0}
.note{margin:0 0 12px;padding:10px 12px;border-radius:10px;background:var(--warn-bg);color:var(--warn)}
.done{padding:10px 12px;border-radius:10px;background:var(--ok-bg);color:var(--ok)}
.stats{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin:10px 0}
.stat{background:var(--bg);border-radius:11px;padding:10px 13px}
.stat b{display:block;font-size:16px}
.big{font-size:30px;font-weight:700;letter-spacing:-1px}
progress{display:block;width:100%;height:10px;margin:8px 0;border:0;border-radius:9px;background:var(--side);
overflow:hidden;appearance:none}
progress::-webkit-progress-bar{background:var(--side)}
progress::-webkit-progress-value{background:var(--accent)}
progress::-moz-progress-bar{background:var(--accent)}
.panel{display:grid;justify-items:center;gap:14px;padding:60px 16px;text-align:center}
.panel p{margin:0;font-size:16px}
@media(hover:hover) and (pointer:fine){.tabs button:hover,.foot a:hover,.foot button:hover,.icon-btn:hover{background:var(--active)}}
@media(max-width:720px){
.app{display:block;height:auto;min-height:100dvh;overflow:visible}
.side{position:fixed;z-index:2;left:0;right:0;bottom:0;padding:4px 3px calc(6px + env(safe-area-inset-bottom,0px));
border:0;border-top:1px solid var(--border);background:var(--surface)}
.side .brand,.foot{display:none}
.tabs{flex-direction:row;gap:0}
.tabs button{flex:1;flex-direction:column;justify-content:center;gap:3px;min-height:48px;padding:4px 2px;font-size:11px;
text-align:center}
.tabs button[aria-selected=true]{background:transparent;color:var(--blue)}
.tabs svg{width:20px;height:20px}
.tabs .long{display:none}.tabs .short{display:block}
.top{position:sticky;z-index:1;top:0;height:56px;padding:0 16px;background:var(--bg)}
.top .brand{display:flex}
.top h1{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.icon-btn{width:44px;height:44px}
.icon-btn.phone{display:grid}
.content{overflow:visible}
#main{padding:16px 16px calc(90px + env(safe-area-inset-bottom,0px))}
.card{padding:15px 16px}
form.decide select,form.decide input[type=text],form.decide textarea{font-size:16px}
form.decide .btn{justify-self:stretch;min-height:46px}
.tick{min-height:44px}
.stats{grid-template-columns:1fr 1fr}
dl.facts{grid-template-columns:1fr;gap:0}dl.facts dd{margin-bottom:6px}
thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
table,tbody,tr,td{display:block}
tr{padding:10px 0;border-bottom:1px solid var(--border)}
tr:last-child{border-bottom:0}
td,td.num{display:flex;gap:12px;padding:2px 0;border:0;text-align:left}
td::before{content:attr(data-label);flex:0 0 86px;color:var(--muted)}
td>div{min-width:0;overflow-wrap:anywhere}
td .pill{white-space:normal}
td.none{display:none}
}
"""

CONSOLE_PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="color-scheme" content="light dark"><meta name="referrer" content="same-origin">
<meta name="csrf" content="{{csrf}}">
<title>TechScout team console</title>
<script nonce="{{nonce}}">""" + THEME_SCRIPT + r"""</script>
<style nonce="{{nonce}}">""" + STYLE + CONSOLE_STYLE + r"""</style></head><body>
<div class="app">
<aside class="side" aria-label="Team console">
<a class="brand" href="/admin">""" + LOGO + r"""<span>techscout<i>.</i></span></a>
<div class="tabs" role="tablist" aria-label="Console sections">
<button role="tab" id="tab-review" aria-controls="main" data-tab="review"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 10v10h16V10M3 10l2-6h14l2 6M9 20v-5h6v5"/></svg><span class="long">Shops to review</span><span class="short">Review</span></button>
<button role="tab" id="tab-health" aria-controls="main" data-tab="health"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 12h4l3-8 4 16 3-8h4"/></svg>Health</button>
<button role="tab" id="tab-searches" aria-controls="main" data-tab="searches"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/></svg><span class="long">Recent searches</span><span class="short">Searches</span></button>
<button role="tab" id="tab-spend" aria-controls="main" data-tab="spend"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="6" width="18" height="13" rx="3"/><path d="M3 10h18M16 15h2"/></svg>Spend</button>
<button role="tab" id="tab-history" aria-controls="main" data-tab="history"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 12a9 9 0 1 0 3-6.7L3 8m0-5v5h5m4-1v5l3 2"/></svg><span class="long">Shop history</span><span class="short">History</span></button>
</div>
<div class="foot"><span class="who">Signed in as <b>{{login}}</b></span>
<a href="/"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5Z"/></svg>Search page</a>
<button type="button" data-logout><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 4H5v16h5M15 8l4 4-4 4M19 12H9"/></svg>Sign out</button></div>
</aside>
<div class="right">
<header class="top"><a class="brand" href="/admin"><span>techscout<i>.</i></span></a><h1 id="title">Team console</h1>
<a class="icon-btn phone" href="/" aria-label="Search page"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5Z"/></svg></a>
<button class="icon-btn phone" type="button" data-logout aria-label="Sign out"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 4H5v16h5M15 8l4 4-4 4M19 12H9"/></svg></button>
<button class="icon-btn" id="theme-toggle" type="button"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21 13a9 9 0 1 1-10-10 7 7 0 0 0 10 10Z"/></svg></button></header>
<main class="content"><div id="main" role="tabpanel" tabindex="-1"></div></main>
</div></div>
<div class="sr" id="status" role="status"></div>
<script nonce="{{nonce}}">
'use strict';
const CSRF=document.querySelector('meta[name=csrf]').content;
const ME=document.querySelector('.who b').textContent;
// Mark this browser as a team member's, so the main page shows its Team console link here only.
try{localStorage.setItem('techscout-team','1')}catch(e){}
const main=document.getElementById('main');
// Every value from the server, GitHub or a shop page is set as text, never parsed as HTML.
function el(tag,attrs,...kids){const n=document.createElement(tag);for(const [k,v] of Object.entries(attrs||{})){
 if(v===null||v===undefined||v===false)continue;if(k==='text')n.textContent=String(v);else if(k==='cls')n.className=v;
 else n.setAttribute(k,v===true?'':String(v));}for(const c of kids.flat(4)){if(c===null||c===undefined||c===false)continue;
 n.append(c instanceof Node?c:document.createTextNode(String(c)));}return n;}
function link(href,text){const safe=/^https:\/\//.test(String(href||''));return safe?el('a',{href,target:'_blank',rel:'noopener noreferrer',text:text||href}):el('span',{text:text||href||''});}
const absent=v=>v===null||v===undefined;
const unknown=v=>absent(v)?'unknown':v;
const yesNo=v=>v===true?'yes':v===false?'no':'unknown';
// null: the shop is not in the directory (a known answer, not an unknown one)
function listed(d){if(d===null)return 'no';if(!d||typeof d!=='object')return 'unknown';return d.enabled===false?'disabled':d.trial?'on trial':'live';}

// ---- plain words, amounts and dates ----
const WORDS={lebanese:'Lebanese shop',currency:'USD or LBP prices',delivery:'Delivery or pickup in Lebanon',products:'Enough products',
 own_stock:'Sells its own stock',platform:'Platform',robots:'Robots rules',not_duplicate:'Not a duplicate',not_blocked:'Not blocked',
 not_evaluation:'Not an evaluation shop',offers:'Offers found',no_match:'No match',clarify:'Asked a question',
 checked_unavailable:'Not available',out_of_scope:'Out of scope',impossible:'Not possible',queued:'Waiting',ok:'OK',
 read_status:'Read result',by_category:'Products',priced_by_category:'Priced products',
 incomplete:'Incomplete because',first_read:'First full read',catalog_run:'Catalogue run',checked_at:'Checked'};
function words(v){if(absent(v)||v==='')return 'unknown';const s=String(v);if(Object.hasOwn(WORDS,s))return WORDS[s];
 const t=s.replace(/_/g,' ');return t.charAt(0).toUpperCase()+t.slice(1);}
function grouped(digits){return digits.replace(/\B(?=(\d{3})+(?!\d))/g,',');}
function num(v){return typeof v==='number'&&Number.isInteger(v)?grouped(String(v)):unknown(v);}
// Amounts are decimal strings and are rounded as strings, so none goes through a float.
function usd(v){if(absent(v))return 'unknown';const m=/^(-?)(\d+)(?:\.(\d+))?$/.exec(String(v));if(!m)return String(v);
 const frac=m[3]||'',places=/^0+$/.test(m[2])&&/[1-9]/.test(frac)?4:2,kept=(frac+'0000').slice(0,places);
 let n=BigInt(m[2]+kept);if(Number(frac[places]||0)>=5)n+=1n;
 if(n===0n&&/[1-9]/.test(frac))return 'under $0.0001';
 const s=n.toString().padStart(places+1,'0');return m[1]+'$'+grouped(s.slice(0,-places))+'.'+s.slice(-places);}
function when(t){if(!t)return 'unknown';const d=new Date(t);if(isNaN(d))return String(t);
 const o={day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',hour12:false};
 if(d.getFullYear()!==new Date().getFullYear())o.year='numeric';
 return el('time',{datetime:d.toISOString(),title:d.toLocaleString('en-GB',{dateStyle:'full',timeStyle:'long'}),text:d.toLocaleString('en-GB',o)});}
const dash=()=>[el('span',{'aria-hidden':'true',text:'—'}),el('span',{cls:'sr',text:'not recorded'})];
const orDash=(v,f)=>absent(v)?dash():(f?f(v):v);

// ---- the server: restarts, ended sessions and other errors ----
class Trouble extends Error{constructor(kind,text,status){super(text);this.kind=kind;this.status=status||0;}}
const RESTARTING='The site is restarting. Try again in a minute.';
async function api(path,opts){let r;
 try{r=await fetch(path,Object.assign({credentials:'same-origin',headers:{'Accept':'application/json'}},opts||{}));}
 catch(e){throw new Trouble('restart',RESTARTING);}
 if(r.status===401)throw new Trouble('signin','Your session has ended. Sign in again. A reason you typed is kept in this tab.');
 let body=null;try{body=await r.json();}catch(e){}
 const detail=body&&typeof body.detail==='string'?body.detail:null;   // the console's own 502 says what GitHub refused
 if([502,503,504].includes(r.status)&&!detail)throw new Trouble('restart',RESTARTING);
 if(!r.ok)throw new Trouble('error',detail||(r.status===422?'Some fields are not valid. Check the shop id and the reason (10 to 500 characters).':'Error '+r.status),r.status);
 if(body===null)throw new Trouble('restart',RESTARTING);   // the connection failed in the middle of the answer
 return body;}
// Only a refusal is certain: after a lost connection or a server error, GitHub may have taken the decision.
const maybeSent=e=>e.kind==='restart'||(e.status>=500&&!/^GitHub (refused|could not find)/.test(e.message));
function errors(list){return (list||[]).length?el('div',{cls:'note'},'Some data could not be read: ',(list||[]).join('; ')):null;}
function trouble(e,retry){const again=el('button',{cls:'btn',type:'button',text:'Try again'});again.addEventListener('click',retry);
 return el('div',{cls:'panel',role:'alert'},el('p',{cls:e.kind?'':'error',text:String(e.message||e)}),
  e.kind==='signin'?el('a',{cls:'btn',href:'/admin',text:'Sign in again'}):again);}
function table(heads,rows,none){if(!rows.length)return el('p',{cls:'empty',text:none});
 const tr=cells=>el('tr',{},cells.map((c,i)=>{const num=heads[i].startsWith('#'),body=el('div',{},c);
  return el('td',{cls:(num?'num':'')+(body.textContent===''?' none':''),'data-label':heads[i].replace('#','')},body);}));
 return el('table',{},el('thead',{},el('tr',{},heads.map(h=>el('th',{scope:'col',cls:h.startsWith('#')?'num':'',text:h.replace('#','')})))),el('tbody',{},rows.map(tr)));}

// ---- drafts: kept in this tab until the decision is sent or the member signs out; the confirmation is never kept ----
const DRAFT='techscout-draft:';
const draftKey=(issue,sid)=>DRAFT+ME+':'+issue+':'+sid;
function readDraft(k){try{const d=JSON.parse(sessionStorage.getItem(k)||'null');return d&&typeof d==='object'?d:{};}catch(e){return {};}}
function saveDraft(k,d){try{sessionStorage.setItem(k,JSON.stringify(d));}catch(e){}}
function dropDraft(k){try{sessionStorage.removeItem(k);}catch(e){}}
function dropDrafts(){try{for(const k of Object.keys(sessionStorage))if(k.startsWith(DRAFT))sessionStorage.removeItem(k);}catch(e){}}

// ---- shops to review ----
function checkBlock(c){return el('div',{cls:'check'},
 el('div',{cls:'row'},el('b',{text:words(c.check)}),el('span',{cls:'pill '+(c.state==='failed'?'failed':'unclear'),text:words(c.state)})),
 el('p',{text:c.reason||''}),evidenceOf(c.evidence));}
// Quoted checks carry a list of {url, quote}; platform, robots and products carry one object of what was detected
// or counted; duplicate, blocked and evaluation checks carry none (their reason is the evidence).
function evidenceOf(ev){
 if(ev===null||ev===undefined)return null;
 if(!Array.isArray(ev))return typeof ev==='object'?facts(ev):el('p',{text:ev});
 return ev.map(e=>typeof e==='object'&&e?(e.quote||e.url?el('div',{},e.url?link(e.url,e.url):null,e.quote?el('blockquote',{dir:'auto',text:e.quote}):null):facts(e)):el('p',{text:e}));}
function plain(v,key){if(absent(v))return 'unknown';if(v===true)return 'yes';if(v===false)return 'no';
 if(typeof v==='number')return num(v);
 if(Array.isArray(v))return v.length?v.map(x=>el('div',{},plain(x))):'none';
 if(typeof v==='object'){const e=Object.entries(v);return !e.length?'none':e.every(([,x])=>typeof x==='number')?e.map(([k,x])=>k+' '+num(x)).join(', '):facts(v);}
 if(/_at$/.test(key||''))return when(v);
 return link(v,v);}
function facts(o){return el('dl',{cls:'facts'},Object.entries(o).filter(([k,v])=>!(k==='incomplete'&&absent(v))).map(([k,v])=>[el('dt',{text:words(k)}),el('dd',{},plain(v,k))]));}
// Decisions being sent or sent from this page, by form. Kept outside the form: Refresh and tab changes rebuild it.
const sends=new Map(),painters=new Map();
function approveText(shop){const d=shop&&shop.in_directory;return d&&d.enabled!==false&&d.trial?'Approve: move from trial to live':shop&&d===null?'Approve: add on trial':'Approve';}
function decisionForm(item,shop){
 const sid=shop?shop.shop_id:'';const flagged=shop?(shop.checks||[]).map(c=>c.check):[];
 const waivable=flagged.filter(c=>['lebanese','currency','delivery','products','own_stock'].includes(c));
 const key=draftKey(item.number,sid),old=readDraft(key);
 const f=el('form',{cls:'decide'});
 const decision=el('select',{name:'decision',required:true},el('option',{value:'',text:'Choose a decision'}),
  el('option',{value:'approve',text:approveText(shop)}),
  el('option',{value:'reject',text:'Reject'}),el('option',{value:'block',text:'Block: never add this shop'}));
 const shopInput=shop?null:el('input',{type:'text',name:'shop_id',required:true,maxlength:80,placeholder:'Shop id named in the issue',autocomplete:'off'});
 const boxes=waivable.map(c=>el('input',{type:'checkbox',name:'checks',value:c}));
 const checksRow=boxes.length?el('fieldset',{},el('legend',{text:'Checks to waive'}),boxes.map(b=>el('label',{cls:'tick'},b,words(b.value)))):null;
 const reason=el('textarea',{name:'reason',rows:3,dir:'auto',minlength:10,maxlength:500,required:true,placeholder:'Why: this goes into the shop history and the issue comment'});
 const confirm=el('input',{type:'text',name:'confirm',required:true,maxlength:80,autocomplete:'off',spellcheck:'false',
  'aria-label':'Type the shop id to confirm'});
 const out=el('div',{role:'status'});const submit=el('button',{cls:'btn',type:'submit',text:'Send decision to GitHub'});
 const sync=()=>{const on=decision.value==='approve';if(checksRow)checksRow.hidden=!on;boxes.forEach(b=>{b.disabled=!on;if(!on)b.checked=false;});};
 if(['approve','reject','block'].includes(old.decision))decision.value=old.decision;
 if(typeof old.reason==='string')reason.value=old.reason;
 if(shopInput&&typeof old.shop==='string')shopInput.value=old.shop;
 if(Array.isArray(old.checks))boxes.forEach(b=>{b.checked=old.checks.includes(b.value);});
 sync();
 const keep=()=>saveDraft(key,{decision:decision.value,reason:reason.value,shop:shopInput?shopInput.value:'',checks:boxes.filter(b=>b.checked).map(b=>b.value)});
 decision.addEventListener('change',sync);f.addEventListener('input',keep);f.addEventListener('change',keep);
 f.append(...[el('label',{cls:'f'},'Decision',decision),shopInput?el('label',{cls:'f'},'Shop id',shopInput):null,checksRow,
  el('label',{cls:'f'},'Reason',reason),
  el('label',{cls:'f'},el('span',{},'Type the shop id ',el('code',{text:sid||'(as above)'}),' to confirm'),confirm),
  el('p',{cls:'muted',text:'GitHub runs the Shop decision workflow as you ('+ME+'). It re-checks the shop against the admission contract, records you as the decider and comments on the issue.'}),
  submit,out].filter(Boolean));
 f.addEventListener('submit',async ev=>{ev.preventDefault();if((sends.get(key)||{}).lock)return;
  const body={decision:decision.value,issue:item.number,shop_id:shop?sid:shopInput.value.trim(),reason:reason.value,
   checks:boxes.filter(i=>i.checked).map(i=>i.value),confirm:confirm.value.trim()};
  const tell=(lock,show,sent)=>{sends.set(key,{lock,show,sent});const p=painters.get(key);if(p)p();};
  tell(true,()=>el('p',{cls:'muted',text:'Sending. Keep this page open.'}));
  try{const r=await api('/admin/api/decisions',{method:'POST',body:JSON.stringify(body),
    headers:{'Content-Type':'application/json','Accept':'application/json','X-CSRF-Token':CSRF}});
   dropDraft(key);
   tell(true,()=>el('div',{cls:'done'},'Sent: GitHub is running the decision. ',link(r.runs_url,'Watch the run'),' · ',link(r.issue_url,'Open the issue'),'. To decide again, reload the page.'),true);
  }catch(e){tell(false,()=>el('div',{cls:'error',role:'alert'},e.message,
   maybeSent(e)?[' The decision may already have been sent: check ',link(item.url,'the issue'),' before sending it again.']:null,
   e.kind==='signin'?[' ',el('a',{href:'/admin',text:'Sign in again'})]:null));}});
 const paint=()=>{const s=sends.get(key)||{};f.querySelectorAll('input,select,textarea,button').forEach(x=>x.disabled=Boolean(s.lock));
  if(!s.lock)sync();out.replaceChildren(...(s.show?[s.show()]:[]));};
 painters.set(key,paint);paint();
 return f;}
function reviewItem(item){
 const card=el('article',{cls:'card'},el('h2',{},link(item.url,'#'+item.number+' '+item.title)),
  el('p',{cls:'muted'},'Opened ',when(item.opened_at),' · updated ',when(item.updated_at),' · '+unknown(item.comments)+(item.comments===1?' comment':' comments')));
 if(item.kind!=='issue'){card.append(el('p',{cls:'note',text:'This is a pull request; decide on GitHub.'}));return card;}
 if(item.note)card.append(el('p',{cls:'note',text:'No stored evidence record: '+item.note}));
 for(const s of item.shops||[]){
  const failedChecks=(s.checks||[]);
  card.append(el('section',{},el('h3',{},s.name||s.shop_id,' ',el('code',{cls:'sub',text:s.shop_id})),
   el('p',{},link(s.origin,s.origin)),
   el('p',{cls:'muted'},'Checked ',when(s.checked_at),' · in the directory: '+listed(s.in_directory)),
   el('h4',{text:'Why it was flagged'}),failedChecks.length?failedChecks.map(checkBlock):el('p',{text:'No failed or unclear checks.'}),
   el('details',{},el('summary',{text:'Passed checks ('+(s.passed_checks||[]).length+')'}),el('p',{},(s.passed_checks||[]).map(c=>[el('span',{cls:'pill ok',text:words(c)}),' ']))),
   (s.waivers||[]).length?el('p',{cls:'muted',text:'Earlier waivers: '+s.waivers.map(w=>(w.checks||[]).map(words).join(', ')+' by '+w.approved_by).join('; ')}):null,
   el('details',{},el('summary',{text:'Pages read ('+(s.pages_read||[]).length+')'}),
    el('ul',{},(s.pages_read||[]).map(p=>el('li',{},link(p.url,p.url),' ',when(p.read_at)))))));
  card.append(decisionForm(item,s));}
 const rec=item.recommendation||{};
 card.append(el('details',{},el('summary',{text:'Recommendation by '+(rec.author||'unknown')+' (read the evidence first)'}),el('pre',{dir:'auto',text:rec.text||''})));
 if(!(item.shops||[]).length)card.append(decisionForm(item,null));
 return card;}
async function showReview(put,fresh){const r=await api('/admin/api/review'+(fresh?'?fresh=1':''));
 const again=el('button',{cls:'btn ghost',type:'button',text:'Refresh'});again.addEventListener('click',()=>openTab('review',true));
 const head=el('div',{cls:'row head'},el('span',{cls:'muted'},'Oldest first. Read at ',when(r.generated_at),'.'),again);
 const list=absent(r.items)?[el('p',{cls:'error',text:'The review queue could not be read.'})]:
  (r.items.length?r.items.map(i=>{try{return reviewItem(i);}catch(e){   // one bad item never hides the others
   return el('article',{cls:'card'},el('p',{cls:'error',text:'#'+i.number+' could not be shown ('+e.message+'). Open it on GitHub: '}),link(i.url,i.url));}}):[el('p',{cls:'done',text:'Nothing to review. Every flagged shop has been decided.'})]);
 put(head,errors(r.errors)||'',...list);}

// ---- health ----
function stat(label,value){return el('div',{cls:'stat'},el('span',{cls:'muted',text:label}),el('b',{},unknown(value)));}
function serverCard(s){const cat=s.catalog||{};
 return el('section',{cls:'card'},el('h2',{text:'This server'}),el('div',{cls:'stats'},
  stat('Running since',when(s.started_at)),stat('Search running now',yesNo(s.busy)),
  stat('Model provider key',s.provider_configured?'set':'missing'),stat('Ledger setting',s.ledger_configured?'set':'missing'),
  stat('Catalogue setting',s.catalog_configured?'set':'missing'),stat('Shop list source',words(s.shops_source)),
  stat('Latest catalogue',cat.run_id||'unknown'),stat('Catalogue check',cat.error||(cat.action?words(cat.action):'not yet'))));}
function shopRow(sh){const last=(sh.runs||[])[0]||{},read=last.read||{},snap=last.snapshot||{};
 return [[el('b',{text:sh.name||sh.shop_id}),el('div',{cls:'sub',text:sh.shop_id})],
  el('span',{cls:'pill '+(sh.state==='live'?'ok':sh.state==='trial'?'unclear':''),text:words(sh.state)}),
  absent(sh.runs)?'unknown':(last.run_id?when(last.started_at):'No run this week'),
  last.run_id?[words(read.status),read.reason?el('div',{cls:'sub',text:read.reason}):null]:dash(),
  last.run_id?num(snap.rows):dash(),
  absent(sh.alerts)?'unknown':sh.alerts.map(a=>el('div',{},el('span',{cls:'pill failed',text:words(a.check)+': '+words(a.value)}),' ',a.url?link(a.url,'Open'):null))];}
// Alerts first, then shops whose last read was not OK; the rest keep the directory's order.
function rank(sh){const read=(((sh.runs||[])[0]||{}).read||{}).status;return (sh.alerts||[]).length?0:absent(sh.alerts)||(read&&read!=='ok')?1:2;}
async function showHealth(put){
 const card=serverCard(await api('/admin/api/server'));
 put(card,el('section',{cls:'card'},el('h2',{text:'Shops, last 7 days'}),el('p',{cls:'empty',text:'Reading the catalogue. This can take some seconds.'})));
 let c;try{c=(await api('/admin/api/health')).catalogue||{};}
 catch(e){if(e.kind==='signin')throw e;put(card,el('section',{cls:'card'},el('h2',{text:'Shops, last 7 days'}),trouble(e,()=>openTab('health'))));return;}
 const lock=c.evaluation_lock;
 const shops=absent(c.shops)?null:[...c.shops].sort((a,b)=>rank(a)-rank(b));
 const cards=[card,el('section',{cls:'card'},el('h2',{text:'Shops, last 7 days'}),
  el('p',{cls:'muted',text:'Evaluation lock: '+(absent(lock)?'unknown':lock.active?('active (issue #'+lock.issue+')'):'none')+
   ' · catalogue runs: '+(absent(c.runs)?'unknown':c.runs.length)}),
  errors(c.errors)||'',shops?table(['Shop','State','Last read','Result','#Rows','Alerts'],shops.map(shopRow),'No shops in the directory.'):el('p',{cls:'empty',text:'The shops could not be read.'}))];
 const other=c.other_alerts||[];if(absent(c.other_alerts))cards[1].insertBefore(el('p',{cls:'muted',text:'Whole-run alerts: unknown'}),cards[1].children[2]);
 if(other.length)cards.splice(1,0,el('section',{cls:'card'},el('h2',{text:'Other alerts'}),
  el('ul',{},other.map(a=>el('li',{},(a.shop_id?a.shop_id+' · ':'')+words(a.check)+': '+words(a.value)+' ',link(a.url,'Open'))))));
 put(...cards);}

// ---- recent searches ----
function broke(x){return Boolean(x.error)||x.state==='error'||['error','failed'].includes(x.outcome);}
function tone(x){return broke(x)?'failed':['offers','ok','done'].includes(x.outcome)?'ok':x.outcome==='clarify'?'unclear':'';}
async function showSearches(put){const r=await api('/admin/api/searches');
 if(absent(r.runs)){put(errors(r.errors)||'',el('p',{cls:'empty',text:'The searches could not be read.'}));return;}
 put(el('section',{cls:'card'},errors(r.errors)||'',
  table(['When','Request','Result','#Time','#Model calls','#Offers','Notes'],r.runs.map(x=>[when(x.when),el('div',{dir:'auto',text:x.request}),
   el('span',{cls:'pill '+tone(x),text:broke(x)?'Error':words(x.outcome||x.state)}),
   orDash(x.seconds,s=>Math.round(s)+' s'),orDash(x.model_calls,n=>num(n)+(x.failed_model_calls?' ('+x.failed_model_calls+' failed)':'')),orDash(x.offers,num),
   [x.error?el('div',{cls:'error',text:x.error}):null,x.fallback?el('div',{cls:'sub',text:'Fallback answer used'}):null,
    (x.warnings||[]).map(w=>el('div',{cls:'sub',text:w}))]]),'No searches yet.')));}

// ---- spend ----
function bar(used,limit){const u=Number(used),l=Number(limit);return absent(used)||absent(limit)||!(l>0)||isNaN(u)?null:el('progress',{max:l,value:Math.min(u,l),'aria-label':'Budget used'});}
async function showSpend(put){const r=await api('/admin/api/spend');const c=r.campaign;
 const cards=[el('section',{cls:'card'},el('h2',{text:'Campaign budget'}),errors(r.errors)||'',c?[
  el('div',{},el('span',{cls:'big',text:usd(c.charged_usd)}),el('span',{cls:'muted',text:' spent of '+usd(c.budget_usd)+', '+usd(c.left_usd)+' left'})),
  bar(c.charged_usd,c.budget_usd),
  el('div',{cls:'stats'},stat('Paid model calls',num(c.paid_calls)),stat('Page reads',num(c.fetches)),stat('Blocked',yesNo(c.blocked)))]:
  el('p',{cls:'empty',text:'The ledger could not be read, so the spend is unknown.'}),
  r.dashboards?el('p',{cls:'row'},Object.values(r.dashboards).map(d=>link(d.url,String(d.name).split(':')[0]))):null)];
 if(r.scout_runs)cards.push(el('section',{cls:'card'},el('h2',{text:'Scout runs this week'}),
  table(['Started','Run','#Model calls','#Charged','#Not settled'],r.scout_runs.map(s=>[when(s.started_at),el('span',{cls:'sub',text:s.run_id}),num(s.model_calls),usd(s.charged_usd),usd(s.unsettled_usd)]),'No scout runs this week.')));
 if(r.budgets){const rest=r.budgets.filter(b=>b.scope!=='project');
  const cell=(b,k,f)=>absent(b.limits)?'unknown':b.limits[k]===undefined?'no limit':f(b.limits[k]);
  cards.push(el('section',{cls:'card'},el('details',{},el('summary',{text:'Other budgets ('+rest.length+')'}),
   table(['Budget','#Used','#Limit','#Page reads','#Read limit'],rest.map(b=>[b.scope,usd((b.used||{}).usd),cell(b,'usd',usd),num((b.used||{}).fetches),cell(b,'fetches',num)]),'No other budgets.'))));}
 put(...cards);}

// ---- shop history ----
function who(a){const s=String(a||'unknown');if(s.startsWith('github:'))return s.slice(7);
 if(s.startsWith('workflow:')){const [name,run]=s.slice(9).split('#');return [name,run?el('div',{cls:'sub',text:'run '+run}):null];}return s;}
function change(e){const main=e.to_status&&e.to_status!==e.from_status?words(e.from_status||'new')+' → '+words(e.to_status):words(e.kind);
 return [main,e.changes.length?el('div',{cls:'sub',text:'Changed: '+e.changes.map(c=>c.replace(/_/g,' ')).join(', ')}):null];}
async function showHistory(put){const r=await api('/admin/api/history');const cards=[];
 if((r.console_decisions||[]).length)cards.push(el('section',{cls:'card'},el('h2',{text:'Decisions sent from this console'}),
  el('ul',{},r.console_decisions.map(d=>el('li',{},when(d.at),' · '+d.login+' · '+d.decision+' '+d.shop_id+' (#'+d.issue+')'+(d.checks.length?' waiving '+d.checks.map(words).join(', '):'')+': '+d.reason)))));
 cards.push(el('section',{cls:'card'},el('h2',{text:'Discovery rounds'}),errors(r.errors)||'',
  absent(r.discovery)?el('p',{cls:'empty',text:'The shop history could not be read.'}):
  r.discovery.length?el('ul',{},r.discovery.map(d=>el('li',{},when(d.last_at),' · run '+(d.run_id||'unknown')+': '+Object.entries(d.to_status).map(([k,v])=>v+' '+k).join(', ')))):
  el('p',{cls:'empty',text:'No discovery round in the latest history.'})));
 if(r.events)cards.push(el('section',{cls:'card'},el('h2',{text:'Every shop change, newest first'}),
  table(['When','Shop','Change','Who','Why'],r.events.map(e=>[when(e.at),e.shop_id||'(host)',change(e),who(e.actor),
   [e.reason,e.evidence_ref&&/^https:\/\//.test(e.evidence_ref)?[' ',link(e.evidence_ref,'Evidence')]:null]]),'No shop changes yet.')));
 put(...cards);}

// ---- tabs: each opening has a number, and an answer for an older opening is dropped ----
const VIEWS={review:showReview,health:showHealth,searches:showSearches,spend:showSpend,history:showHistory};
const tabs=[...document.querySelectorAll('[data-tab]')];let opening=0;
async function openTab(name,fresh){const mine=++opening,current=()=>mine===opening;
 for(const b of tabs){const on=b.dataset.tab===name;b.setAttribute('aria-selected',String(on));b.tabIndex=on?0:-1;
  if(on){document.getElementById('title').textContent=(b.querySelector('.long')||b).textContent.trim();main.setAttribute('aria-labelledby',b.id);}}
 try{sessionStorage.setItem('techscout-console-tab',name);}catch(e){}
 document.querySelector('.content').scrollTop=0;scrollTo(0,0);
 const within=main.contains(document.activeElement);
 main.setAttribute('aria-busy','true');document.getElementById('status').textContent='';main.replaceChildren(el('p',{cls:'empty',text:'Loading…'}));if(within)main.focus();
 const put=(...kids)=>{if(current())main.replaceChildren(...kids);};
 let failed=false;
 try{await VIEWS[name](put,fresh);}catch(e){failed=true;put(trouble(e,()=>openTab(name,fresh)));}
 if(current()){main.removeAttribute('aria-busy');document.getElementById('status').textContent=document.getElementById('title').textContent+(failed?' could not be loaded':' loaded');}}
tabs.forEach((b,i)=>{b.addEventListener('click',()=>openTab(b.dataset.tab));
 b.addEventListener('keydown',ev=>{const n={ArrowDown:i+1,ArrowRight:i+1,ArrowUp:i-1,ArrowLeft:i-1,Home:0,End:tabs.length-1}[ev.key];
  if(n===undefined)return;ev.preventDefault();const to=tabs[(n+tabs.length)%tabs.length];to.focus();openTab(to.dataset.tab);});});
document.querySelectorAll('[data-logout]').forEach(b=>b.addEventListener('click',async()=>{
 if([...sends.values()].some(s=>s.lock&&!s.sent)){document.getElementById('status').textContent='A decision is being sent.';return;}
 b.disabled=true;
 try{await api('/admin/logout',{method:'POST',headers:{'X-CSRF-Token':CSRF,'Accept':'application/json'}});}
 catch(e){b.disabled=false;if(e.kind!=='signin'){++opening;main.removeAttribute('aria-busy');
  if(e.status===403)main.replaceChildren(el('div',{cls:'panel',role:'alert'},el('p',{text:'You are still signed in. This page is out of date.'}),el('a',{cls:'btn',href:'/admin',text:'Reload'})));
  else main.replaceChildren(trouble(new Trouble(e.kind,'You may still be signed in. '+e.message),()=>b.click()));return;}}
 dropDrafts();location.replace('/admin');}));

// ---- theme: the scout page's choice, shared ----
const dark=matchMedia('(prefers-color-scheme:dark)'),root=document.documentElement,themeBtn=document.getElementById('theme-toggle');
const isDark=()=>root.dataset.theme?root.dataset.theme==='dark':dark.matches;
function themeName(){const t='Switch to '+(isDark()?'light':'dark')+' mode';themeBtn.setAttribute('aria-label',t);themeBtn.title=t;}
themeBtn.addEventListener('click',()=>{root.dataset.theme=isDark()?'light':'dark';try{localStorage.setItem('techscout-theme',root.dataset.theme);}catch(e){}themeName();});
dark.addEventListener('change',themeName);themeName();

let first='review';try{const t=sessionStorage.getItem('techscout-console-tab');if(Object.hasOwn(VIEWS,t))first=t;}catch(e){}
openTab(first);
</script></body></html>"""
