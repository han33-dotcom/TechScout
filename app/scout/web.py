"""Safe public reads for the scout agent.

Every retailer request goes through ``SafeWeb.get``:

* HTTPS GET only, to a host whose every DNS answer is public. The connection is pinned
  to the checked address (the same defence against DNS rebinding as app.sources).
* No cookies, no credentials, no proxy from the environment, an honest TechScout
  user agent, and no cart, checkout, account, login or admin paths.
* robots.txt is fetched once per host per run and obeyed (app.scout.robots).
* Per-host pacing and caps, plus a run-wide request cap, keep the workload small.
* Bodies are capped; redirects are re-checked hop by hop.

Errors are ``FetchError`` with fixed wording, never page text, so the agent can be
told what went wrong without letting a page speak to it through an error message.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import ipaddress
import re
import socket
import threading
import time
from typing import Callable
import posixpath
from urllib.parse import unquote, urljoin, urlsplit

import httpcore2
import httpx2

from app.scout import robots as robots_rules

USER_AGENT = 'TechScout/0.1 (+https://github.com/han33-dotcom/TechScout)'
MAX_BYTES = 3 * 1024 * 1024
FEED_MAX_BYTES = 400 * 1024 * 1024   # the largest single read allowed when a caller raises the limit (a merchant feed)
MAX_REDIRECTS = 4
CONNECT_TIMEOUT_S = 6.0
READ_TIMEOUT_S = 12.0
# Paths a read-only shopping assistant never needs. Matched on the lowercased path.
DENIED_PATH = re.compile(
    r'/(cart|carts|checkout|checkouts|account|accounts|login|logout|signin|sign-in|register|'
    r'admin|wp-admin|my-account|orders|wishlist|customer|password)(/|$|\?|\.)', re.IGNORECASE)
BLOCKED_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    '0.0.0.0/8', '10.0.0.0/8', '100.64.0.0/10', '127.0.0.0/8', '169.254.0.0/16', '172.16.0.0/12',
    '192.0.0.0/24', '192.0.2.0/24', '192.88.99.0/24', '192.168.0.0/16', '198.18.0.0/15',
    '198.51.100.0/24', '203.0.113.0/24', '224.0.0.0/4', '240.0.0.0/4',
    '2001::/23', '2001:db8::/32', '2002::/16', '3fff::/20', 'fc00::/7', 'fe80::/10', '::/128', '::1/128'))
GLOBAL_UNICAST_V6 = ipaddress.ip_network('2000::/3')
ACTION_QUERY = re.compile(r'(^|&)(add-to-cart|add_to_cart|wc-ajax|remove_item|customer-logout|action|'
                          r'removed_item|apply_coupon)=', re.IGNORECASE)


# Refusals from a request booker (the shared ledger), not from the shop.
LEDGER_CODES = frozenset({'BUDGET', 'LEDGER', 'LEDGER_BUSY', 'EVAL_LOCK'})


class FetchError(Exception):
    """A refused or failed read. ``code`` is one of a fixed set; ``reason`` is fixed wording."""

    def __init__(self, code: str, reason: str):
        super().__init__(f'{code}: {reason}')
        self.code, self.reason = code, reason


class _SlowDown(FetchError):
    """HTTP 429 from a shop. ``retry_in`` is the pause before the one retry, or None when there is no retry."""

    def __init__(self, retry_in: float | None, asked: float | None = None):
        super().__init__('RATE_LIMITED', 'the shop asked us to slow down')
        self.retry_in = retry_in
        self.retry_after = asked   # what the shop's Retry-After asked for, if it sent one


@dataclass(frozen=True)
class Page:
    url: str
    final_url: str
    status: int
    content_type: str
    body: bytes
    sha256: str
    observed_at: datetime
    elapsed_ms: int

    def text(self) -> str:
        return self.body.decode('utf-8', 'replace')


def public_address(answer: str) -> str | None:
    try:
        ip = ipaddress.ip_address(answer)
    except ValueError:
        return None
    if ip.version == 6 and ip not in GLOBAL_UNICAST_V6:
        return None
    return None if any(ip in net for net in BLOCKED_NETWORKS) else str(ip)


def system_resolver(host: str, port: int) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


class _Pinned(httpcore2.NetworkBackend):
    """Connects to the checked address; TLS still verifies the URL's hostname."""

    def __init__(self, address: str):
        self._backend, self._address = httpcore2.SyncBackend(), address

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        return self._backend.connect_tcp(self._address, port, timeout, local_address, socket_options)


# Shops that answered "slow down" (HTTP 429), remembered across runs in this process, per host.
# Several 429s within a few seconds are one episode (parallel requests hit the same limiter). A second
# episode within the memory window rests the whole host for SLOWDOWN_REST_S: nothing is sent there. A
# later success does not clear the memory; it expires with time.
CATALOG_PATH = '/api/ucp/mcp'                       # the agent interface Shopify shops publish
CATALOG_TOOLS = frozenset({'search_catalog', 'lookup_catalog', 'get_product'})   # read-only tools
SLOWDOWN_REST_S = 600.0
SLOWDOWN_EPISODE_S = 5.0
# Within a run, a "slow down" is answered by waiting and asking once more: the shop's Retry-After when it sends
# one (a longer wait than RETRY_AFTER_MAX_S is respected by not asking again), otherwise RETRY_PAUSE_S. Only a
# refusal of that retry counts as an episode above. The host is also asked at a slower pace for the rest of the
# run: at least SLOWED_INTERVAL_S between requests, doubling on each further refusal up to SLOWED_INTERVAL_MAX_S.
RETRY_PAUSE_S = 2.0
RETRY_AFTER_MAX_S = 8.0
SLOWED_INTERVAL_S = 1.0
SLOWED_INTERVAL_MAX_S = 4.0
_SLOWED: dict[str, list[float]] = {}   # host -> [episodes, last episode at, rest until]
# robots.txt failures that pass: the host is not read meanwhile, and robots.txt is asked again later.
ROBOTS_TRANSIENT = frozenset({'RATE_LIMITED', 'HTTP_5XX', 'RESTING', 'TIMEOUT', 'NETWORK', 'DEADLINE', 'DNS'})
ROBOTS_RETRY_S = 30.0
ROBOTS_LATER = "the shop's robots.txt could not be read just now (slow down, server error or no answer); it is asked again later"
_SLOWED_LOCK = threading.Lock()


def _slow_key(url: str) -> str:
    return (urlsplit(url).hostname or '').lower()


def resting(url: str, now: float) -> bool:
    with _SLOWED_LOCK:
        state = _SLOWED.get(_slow_key(url))
        return bool(state and state[2] > now)


def rest_left(url: str, now: float) -> float:
    """Seconds until a resting host may be asked again (0 when it is not resting)."""
    with _SLOWED_LOCK:
        state = _SLOWED.get(_slow_key(url))
        return max(0.0, state[2] - now) if state else 0.0


def retry_after_s(value: str | None, now_wall: datetime) -> float | None:
    """Seconds asked for by a Retry-After header (delta-seconds or an HTTP date), or None when absent or unusable."""
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        from email.utils import parsedate_to_datetime
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if when is None or when.tzinfo is None:
        return None
    return max(0.0, (when - now_wall).total_seconds())


def _note_slowdown(url: str, now: float) -> None:
    with _SLOWED_LOCK:
        state = _SLOWED.setdefault(_slow_key(url), [0, float('-inf'), 0.0])
        if now - state[1] > SLOWDOWN_REST_S:
            state[0] = 0
        if state[0] == 0 or now - state[1] > SLOWDOWN_EPISODE_S:
            state[0], state[1] = state[0] + 1, now
        if state[0] >= 2:
            state[2] = now + SLOWDOWN_REST_S


@dataclass
class _HostState:
    lock: threading.Lock = field(default_factory=threading.Lock)
    next_at: float = 0.0
    used: int = 0
    interval: float | None = None   # a slower pace for this host after it said "slow down" in this run
    robots: robots_rules.Robots | None = None
    robots_lock: threading.Lock = field(default_factory=threading.Lock)
    robots_retry_at: float = float('-inf')   # robots.txt failed for a passing reason: not asked again before this
    robots_error: str | None = None
    robots_failure: str | None = None   # why robots.txt could not be read when it disallows the host (#368)


class SafeWeb:
    """Read-only HTTPS client for public retailer pages and endpoints, shared by one run."""

    def __init__(self, *, transport: httpx2.BaseTransport | None = None,
                 resolver: Callable[[str, int], list[str]] = system_resolver,
                 clock: Callable[[], float] = time.monotonic,
                 wall_clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 sleep: Callable[[float], None] = time.sleep,
                 min_interval_s: float = 0.35, per_host_cap: int = 40, run_cap: int = 220,
                 obey_robots: bool = True, max_bytes: int = MAX_BYTES,
                 booker: Callable[[str], None] | None = None):
        self._transport, self._resolver = transport, resolver
        self._clock, self._wall, self._sleep = clock, wall_clock, sleep
        self.min_interval_s, self.per_host_cap, self.run_cap = min_interval_s, per_host_cap, run_cap
        self.obey_robots, self.max_bytes = obey_robots, max_bytes
        # Called with the host's root URL before every request (robots.txt included) once the run's caps
        # allow it; it may wait, and refuses with a FetchError in LEDGER_CODES. The catalogue books each
        # request in the shared ledger this way (#324).
        self.booker = booker
        self._hosts: dict[str, _HostState] = defaultdict(_HostState)
        self.robots_refused: dict[str, str] = {}   # a URL asked for -> the URL robots.txt refused (itself or a hop)
        self._lock = threading.Lock()
        self.requests = 0
        self.log: list[dict] = []

    # ---- public API -------------------------------------------------------------------
    def get(self, url: str, *, accept: str = 'any', deadline: float | None = None,
            timeout: float | None = None, max_bytes: int | None = None) -> Page:
        """GET ``url`` (following checked redirects). Raises FetchError. ``max_bytes`` raises the body limit
        for one read (a merchant feed), never above FEED_MAX_BYTES."""
        self._check_url(url)
        if self.obey_robots and not self.robots_for(url, deadline=deadline).allows(url):
            self.robots_refused[url] = url
            raise FetchError('ROBOTS', "the shop's robots.txt does not allow this page")
        chain = [url]
        started = self._clock()
        while True:
            page_or_next = self._fetch(chain[-1], accept, deadline, started, url, read_timeout=timeout,
                                       max_bytes=min(max_bytes, FEED_MAX_BYTES) if max_bytes else None)
            if isinstance(page_or_next, Page):
                return page_or_next
            target = page_or_next
            if len(chain) > MAX_REDIRECTS:
                raise FetchError('REDIRECTS', 'too many redirects')
            if not same_site(url, target):
                # A redirect to another site would credit that site's page to the shop that was asked. Checked
                # first, so a redirect elsewhere is named as such whatever else is wrong with the target.
                raise FetchError('OFF_SITE', 'the shop redirected to a different website')
            self._check_url(target)
            if self.obey_robots and not self.robots_for(target, deadline=deadline).allows(target):
                self.robots_refused[url] = target
                raise FetchError('ROBOTS', "the shop's robots.txt does not allow the redirect target")
            chain.append(target)

    def robots_for(self, url: str, *, deadline: float | None = None) -> robots_rules.Robots:
        """The host's robots.txt rules, read once per run.

        A missing file (4xx other than 429) allows everything. A robots.txt that answers 429 or 5xx, or that
        cannot be asked because the shop is resting after "slow down", is not remembered as a refusal: this
        raises ``RATE_LIMITED`` (nothing on the host is read meanwhile) and robots.txt is asked again after
        ROBOTS_RETRY_S. A timeout or network failure is handled the same way under its own code. Any other
        failure (an off-site redirect, a bot challenge) disallows the host for the run, as RFC 9309 asks."""
        host = _host(url)
        state = self._hosts[host]
        with state.robots_lock:
            if state.robots is not None:
                return state.robots
            if state.robots_retry_at > self._clock():
                raise FetchError(state.robots_error or 'RATE_LIMITED', ROBOTS_LATER)
            robots_url = f'https://{_netloc(host)}/robots.txt'
            try:
                page = self._once(robots_url, 'any', deadline, self._clock(), robots_url,
                                  allow_status=True, count_robots=False)
                if isinstance(page, str):  # redirected robots.txt: one more checked hop on the same site
                    self._check_url(page)
                    if not same_site(robots_url, page):
                        raise FetchError('OFF_SITE', 'robots.txt redirected to a different website')
                    page = self._once(page, 'any', deadline, self._clock(), robots_url,
                                      allow_status=True, count_robots=False)
                status = page.status if isinstance(page, Page) else None
                text = page.text() if isinstance(page, Page) else None
                state.robots = robots_rules.from_response(status, text)
            except FetchError as exc:
                if exc.code in LEDGER_CODES:   # not an answer from the shop: nothing is remembered
                    raise
                if exc.code == 'HTTP_4XX':
                    state.robots = robots_rules.ALLOW_ALL
                elif exc.code in ROBOTS_TRANSIENT:
                    later = ROBOTS_RETRY_S
                    if isinstance(exc, _SlowDown) and exc.retry_in:
                        later = max(later, exc.retry_in)
                    with _SLOWED_LOCK:
                        rest = (_SLOWED.get(host) or [0, 0, 0.0])[2]
                    state.robots_retry_at = max(self._clock() + later, rest)
                    state.robots_error = 'RATE_LIMITED' if exc.code in ('RATE_LIMITED', 'HTTP_5XX', 'RESTING') \
                        else exc.code
                    raise FetchError(state.robots_error, ROBOTS_LATER) from None
                else:
                    state.robots = robots_rules.DISALLOW_ALL
                    state.robots_failure = exc.code
            return state.robots

    def host_requests(self, url: str) -> int:
        """Requests charged to this host in this run (robots.txt is not charged)."""
        return self._hosts[_host(url)].used

    # ---- internals --------------------------------------------------------------------
    def _check_url(self, url: str) -> None:
        if not isinstance(url, str) or len(url) > 2048:
            raise FetchError('BAD_URL', 'not a usable URL')
        parts = urlsplit(url)
        if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password:
            raise FetchError('BAD_URL', 'only plain https URLs are read')
        if parts.port not in (None, 443):
            raise FetchError('BAD_URL', 'only the standard https port is read')
        if '%2f' in parts.path.lower() or '%5c' in parts.path.lower():
            raise FetchError('BAD_URL', 'encoded slashes in the path are refused')
        path = parts.path
        for _ in range(3):  # decode repeatedly so %2563art cannot hide /cart
            decoded = unquote(path)
            if decoded == path:
                break
            path = decoded
        path = posixpath.normpath(path or '/').lower()
        if DENIED_PATH.search(path + '/'):
            raise FetchError('DENIED_PATH', 'cart, checkout, account and admin pages are never read')
        if ACTION_QUERY.search(unquote(parts.query or '')):
            raise FetchError('DENIED_PATH', 'store actions (add to cart, log out, ajax actions) are never requested')

    def _address(self, host: str) -> str:
        try:
            answers = list(self._resolver(host, 443))
        except OSError:
            raise FetchError('DNS', 'the shop host did not resolve') from None
        checked = [public_address(a) for a in answers]
        if not checked or None in checked:
            raise FetchError('NOT_PUBLIC', 'the host does not resolve only to public addresses')
        return checked[0]

    def _pace(self, host: str, deadline: float | None, count: bool) -> None:
        state = self._hosts[host]
        with self._lock:
            if count and self.requests >= self.run_cap:
                raise FetchError('RUN_CAP', 'the run used its retailer request allowance')
            if count:
                self.requests += 1
        with state.lock:
            if count and state.used >= self.per_host_cap:
                raise FetchError('HOST_CAP', 'this shop already received its request allowance in this run')
            if count:  # robots.txt is paced like any request but not charged to the shop's allowance
                state.used += 1
            now = self._clock()
            delay = max(self.min_interval_s, state.interval or 0.0)
            if state.robots is not None and state.robots.crawl_delay:
                delay = max(delay, min(state.robots.crawl_delay, 5.0))
            wait = max(0.0, state.next_at - now)
            if deadline is not None and now + wait >= deadline:
                raise FetchError('DEADLINE', 'no time left for this read')
            state.next_at = max(now, state.next_at) + delay
        if self.booker is not None:
            self.booker(f'https://{_netloc(host)}/')
        if wait:
            self._sleep(wait)

    def _client(self, address: str) -> httpx2.BaseTransport:
        if self._transport is not None:
            return self._transport
        context = httpx2.create_ssl_context(trust_env=False)
        transport = httpx2.HTTPTransport(verify=context, trust_env=False)
        transport._pool = httpcore2.ConnectionPool(ssl_context=context, max_keepalive_connections=0,
                                                   network_backend=_Pinned(address))
        return transport

    def catalog_call(self, url: str, method: str, params: dict | None = None, *, deadline: float | None = None,
                     timeout: float | None = None) -> dict:
        """One read-only call to a shop's published agent interface (UCP over MCP, JSON-RPC by POST).

        This is the only non-GET request the scout sends. It is limited to the path the shops publish for
        agents (``/api/ucp/mcp``), to listing the tools and to the catalog tools that only read: no cart,
        checkout, order or account tool can be called. Address pinning, pacing, the per-run allowance and
        the "slow down" memory apply as for any read. Redirects are not followed."""
        self._check_url(url)
        if urlsplit(url).path.rstrip('/') != CATALOG_PATH:
            raise FetchError('BAD_URL', 'only the published agent endpoint accepts a catalog call')
        if self.obey_robots and not self.robots_for(url, deadline=deadline).allows(url):
            raise FetchError('ROBOTS', "the shop's robots.txt does not allow its agent endpoint")
        if method == 'tools/call':
            if (params or {}).get('name') not in CATALOG_TOOLS:
                raise FetchError('DENIED', 'only read-only catalog tools are called')
        elif method != 'tools/list':
            raise FetchError('DENIED', 'only tools/list and read-only catalog tools are called')
        body = json.dumps(dict(jsonrpc='2.0', id=1, method=method, **({'params': params} if params else {})),
                          ensure_ascii=False).encode('utf-8')
        page = self._fetch(url, 'json', deadline, self._clock(), url, read_timeout=timeout, post=body)
        if not isinstance(page, Page):
            raise FetchError('REDIRECTS', 'the agent endpoint redirected; redirects are not followed for calls')
        text = page.text()
        if page.content_type == 'text/event-stream':   # one JSON-RPC message sent as a server event
            lines = [line[5:].strip() for line in text.splitlines() if line.startswith('data:')]
            text = lines[-1] if lines else ''
        try:
            answer = json.loads(text)
        except ValueError:
            raise FetchError('BAD_ANSWER', 'the agent endpoint did not answer with JSON') from None
        if not isinstance(answer, dict) or 'error' in answer or page.status >= 400:
            error = answer.get('error') if isinstance(answer, dict) else None
            message = json.dumps(error if error is not None else answer, ensure_ascii=False)[:400]
            raise FetchError('CATALOG_ERROR', f'the agent endpoint refused the call ({page.status}): {message}')
        return dict(result=answer.get('result'), observed_at=page.observed_at, sha256=page.sha256, url=url)

    def _fetch(self, url: str, accept: str, deadline: float | None, started: float, original: str,
               **kw) -> Page | str:
        """One read, asked once more after a pause when the shop says "slow down". A refused retry, or a
        "slow down" with no time or permission to retry, is remembered (see _note_slowdown) and raised."""
        try:
            return self._once(url, accept, deadline, started, original, **kw)
        except _SlowDown as first:
            if first.retry_in is None:
                _note_slowdown(url, self._clock())
                raise _refused(first) from None
        try:
            return self._once(url, accept, deadline, started, original, **kw)   # _pace waits out the pause
        except _SlowDown as again:
            _note_slowdown(url, self._clock())
            raise _refused(again) from None

    def _slowed(self, host: str, response: httpx2.Response, deadline: float | None) -> _SlowDown:
        """Record a 429 for this run's pacing and decide whether one retry is allowed, and after what pause."""
        state, now = self._hosts[host], self._clock()
        asked = retry_after_s(response.headers.get('retry-after'), self._wall())
        pause = RETRY_PAUSE_S if asked is None else asked
        with state.lock:
            state.interval = min(SLOWED_INTERVAL_MAX_S, max(SLOWED_INTERVAL_S, (state.interval or 0.0) * 2))
            state.next_at = max(state.next_at, now + min(pause, SLOWDOWN_REST_S))
        if pause > RETRY_AFTER_MAX_S or (deadline is not None and now + pause + 1.0 >= deadline):
            return _SlowDown(None, asked)
        return _SlowDown(pause, asked)

    def _once(self, url: str, accept: str, deadline: float | None, started: float, original: str, *,
              allow_status: bool = False, count_robots: bool = True, read_timeout: float | None = None,
              post: bytes | None = None, max_bytes: int | None = None) -> Page | str:
        host = _host(url)
        if resting(url, self._clock()):
            raise FetchError('RESTING', 'the shop asked us to slow down; it is not asked again for a while')
        self._pace(host, deadline, count=count_robots)
        if resting(url, self._clock()):   # it may have said "slow down" while this request waited its turn
            raise FetchError('RESTING', 'the shop asked us to slow down; it is not asked again for a while')
        address = self._address(host)  # checked even when a test supplies the transport
        timeout = read_timeout or READ_TIMEOUT_S
        if deadline is not None:
            timeout = max(0.5, min(timeout, deadline - self._clock()))
        headers = {'User-Agent': USER_AGENT, 'Accept-Encoding': 'gzip', 'Accept': _accept(accept)}
        if post is not None:   # only catalog_call sends a body
            headers.update({'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'})
        request = httpx2.Request('POST' if post is not None else 'GET', url, headers=headers, content=post,
                                 extensions={'timeout': httpx2.Timeout(
                                     timeout, connect=min(CONNECT_TIMEOUT_S, timeout)).as_dict()})
        t0 = self._clock()
        entry = dict(host=host, path=urlsplit(url).path[:120], status=None, ms=None, bytes=0)
        self.log.append(entry)
        transport = self._client(address)
        try:
            response = transport.handle_request(request)
            try:
                status = response.status_code
                entry['status'] = status
                if status in (301, 302, 303, 307, 308):
                    location = response.headers.get('location')
                    if not location:
                        raise FetchError('REDIRECTS', 'redirect without a location')
                    return urljoin(url, location)
                # A hard wall-clock limit for the whole body: a shop trickling bytes cannot stall a run.
                body = self._read(response, min(deadline, t0 + timeout + 2) if deadline else t0 + timeout + 2,
                                  max_bytes)
            finally:
                response.close()
        except httpx2.TimeoutException:
            entry['status'] = 'timeout'
            raise FetchError('TIMEOUT', 'the shop did not answer in time') from None
        except httpx2.HTTPError:
            entry['status'] = 'network'
            raise FetchError('NETWORK', 'the connection to the shop failed') from None
        finally:
            entry['ms'] = round((self._clock() - t0) * 1000)
            if self._transport is None:
                transport.close()
        entry['bytes'] = len(body)
        if not allow_status:
            if status == 429:
                raise self._slowed(host, response, deadline)
            if 400 <= status < 500 and post is None:   # a refused catalog call explains itself in its JSON body
                raise FetchError('HTTP_4XX', f'the shop answered {status}')
            if status >= 500:
                raise FetchError('HTTP_5XX', f'the shop answered {status}')
        if allow_status and status == 429:   # robots.txt said "slow down": paced, and asked again later
            raise self._slowed(host, response, deadline)
        if allow_status and 400 <= status < 500:
            raise FetchError('HTTP_4XX', f'the shop answered {status}')
        if allow_status and status >= 500:
            raise FetchError('HTTP_5XX', f'the shop answered {status}')
        content_type = response.headers.get('content-type', '').split(';')[0].strip().lower()
        if _challenge(status, content_type, body):
            entry['challenge'] = True
            raise FetchError('BOT_CHALLENGE', 'the shop answered with a bot challenge; it is not bypassed')
        return Page(original, url, status, content_type, body, hashlib.sha256(body).hexdigest(),
                    self._wall(), round((self._clock() - started) * 1000))

    def _read(self, response: httpx2.Response, deadline: float | None, max_bytes: int | None = None) -> bytes:
        chunks, size, limit = [], 0, max(self.max_bytes, max_bytes or 0)
        for chunk in response.iter_bytes():
            size += len(chunk)
            if size > limit:
                raise FetchError('TOO_LARGE', 'the page is larger than the read limit')
            if deadline is not None and self._clock() > deadline:
                raise FetchError('DEADLINE', 'no time left for this read')
            chunks.append(chunk)
        return b''.join(chunks)


def _refused(slow: _SlowDown) -> FetchError:
    """The "slow down" a caller sees: RATE_LIMITED, with the shop's Retry-After (seconds or None) attached."""
    error = FetchError(slow.code, slow.reason)
    error.retry_after = slow.retry_after
    return error


def same_site(a: str, b: str) -> bool:
    """Same host, allowing only a www. prefix difference."""
    return _host(a).removeprefix('www.') == _host(b).removeprefix('www.')


def _host(url: str) -> str:
    return (urlsplit(url).hostname or '').lower()


def _netloc(host: str) -> str:
    """``host`` as it is written in a URL: an IPv6 literal goes in brackets (RFC 3986), so that
    ``https://[::1]/`` asks ``https://[::1]/robots.txt``, not the malformed ``https://::1/robots.txt`` (#436)."""
    return f'[{host}]' if ':' in host else host


def _accept(kind: str) -> str:
    return {'json': 'application/json', 'html': 'text/html,application/xhtml+xml',
            'xml': 'application/xml,text/xml,application/rss+xml'}.get(kind, '*/*')


def _challenge(status: int, content_type: str, body: bytes) -> bool:
    """SiteGround/Cloudflare-style interstitials: tiny HTML that refreshes or redirects in script."""
    if status == 202 and len(body) < 4096:
        return True
    if content_type.startswith('text/html') and len(body) < 2048:
        head = body[:2048].lower()
        return b'sgcaptcha' in head or b'cf-chl' in head or b'window.location.href' in head
    return False
