"""Reach WebMall's local shops through SafeWeb without changing SafeWeb.

``SafeWeb`` (app/scout/web.py) reads only https URLs on port 443 at public addresses, so it refuses
``http://localhost:8081`` by design (it is the scout's guard against server-side request forgery).
WebMall's Docker shops answer at ``http://localhost:8081`` to ``8084``. The bridge gives each shop a
stand-in https origin under the reserved ``.test`` domain (``https://webmall-1.test`` ...) and plugs into
the two injection points SafeWeb already has:

* ``resolver``: answers only for the stand-in hosts, with a fixed public-looking address that is never
  contacted. SafeWeb uses the address only when it builds its own pinned connection, and the bridge
  replaces that connection. Any other host fails as a DNS error, so nothing else can be read.
* ``transport``: forwards a read of a stand-in host to the matching local origin, then writes the
  stand-in origin back over the local one in the answer (body and ``Location``), so the permalinks the
  shop publishes point at hosts in the temporary registry.

Every SafeWeb rule still runs before the bridge: the https and port checks on the stand-in URL,
robots.txt, the refusal of cart, checkout and account paths, pacing and request caps. The bridge itself
forwards only GET and HEAD, only to the configured stand-in hosts, and only to loopback origins.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote, urlsplit

import httpx2

from app.scout.web import SafeWeb
from eval.webmall.registry import BRIDGE_HOSTS, DEFAULT_LOCAL

# A public address SafeWeb accepts but the bridge never connects to (the same stand-in the scout's own
# offline tests use). The bridge transport sends every request to the local origin instead.
UNUSED_PUBLIC_ADDRESS = '93.184.216.34'
LOOPBACK = frozenset({'localhost', '127.0.0.1', '::1'})
TEXT_TYPES = ('json', 'html', 'xml', 'text/', 'javascript')
# Hop and encoding headers that no longer describe the rewritten body; cookies are never kept anyway.
DROPPED_HEADERS = frozenset({'content-encoding', 'content-length', 'transfer-encoding', 'connection', 'set-cookie'})


@dataclass(frozen=True)
class Route:
    """One shop: its stand-in host (``webmall-1.test``) and its local origin (``http://localhost:8081``)."""
    host: str
    local: str

    def __post_init__(self):
        if not self.host.endswith('.test') or '/' in self.host or ':' in self.host:
            raise ValueError(f'stand-in host must be a bare name under .test: {self.host!r}')
        parts = urlsplit(self.local)
        if parts.scheme not in ('http', 'https') or (parts.hostname or '') not in LOOPBACK:
            raise ValueError(f'local origin must be http(s) on a loopback address: {self.local!r}')
        if parts.username or parts.password or parts.path not in ('', '/') or parts.query or parts.fragment:
            raise ValueError(f'local origin must be scheme://host:port only: {self.local!r}')

    @property
    def stand_in(self) -> str:
        return f'https://{self.host}'

    @property
    def origin(self) -> str:
        return self.local.rstrip('/')


def routes(local: tuple[str, ...] = DEFAULT_LOCAL, hosts: tuple[str, ...] = BRIDGE_HOSTS) -> tuple[Route, ...]:
    if len(local) != len(hosts):
        raise ValueError('one local origin per stand-in host')
    return tuple(Route(h, origin) for h, origin in zip(hosts, local))


class BridgeTransport(httpx2.BaseTransport):
    """An httpx2 transport that serves the stand-in hosts from the local WebMall shops."""

    def __init__(self, shop_routes: tuple[Route, ...], inner: httpx2.BaseTransport | None = None):
        self.routes = {r.host.lower(): r for r in shop_routes}
        if len(self.routes) != len(shop_routes):
            raise ValueError('duplicate stand-in host')
        self.inner = inner if inner is not None else httpx2.HTTPTransport(trust_env=False)
        plain = [(r.origin, r.stand_in) for r in shop_routes]
        pairs = list(plain)
        for origin, stand_in in plain:
            # The JSON form WordPress writes (escaped slashes) and the URL-encoded form (share links).
            pairs += [(origin.replace('/', '\\/'), stand_in.replace('/', '\\/')),
                      (quote(origin, safe=''), quote(stand_in, safe=''))]
        # Longest first, so one origin that is a prefix of another can never be half-replaced.
        self._bytes = [(a.encode(), b.encode()) for a, b in sorted(pairs, key=lambda p: -len(p[0]))]
        self._text = sorted(plain, key=lambda p: -len(p[0]))
        self.forwarded: list[str] = []   # local URLs actually requested, for tests and the probe report

    # ---- SafeWeb's resolver ------------------------------------------------------------------
    def resolve(self, host: str, port: int) -> list[str]:
        if (host or '').lower() in self.routes and port == 443:
            return [UNUSED_PUBLIC_ADDRESS]
        raise OSError('not a WebMall stand-in host')

    # ---- rewriting ---------------------------------------------------------------------------
    def rewrite(self, body: bytes) -> bytes:
        for local, stand_in in self._bytes:
            body = body.replace(local, stand_in)
        return body

    def rewrite_url(self, url: str) -> str:
        for local, stand_in in self._text:
            if url.startswith(local):
                return stand_in + url[len(local):]
        return url

    # ---- transport ---------------------------------------------------------------------------
    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        url = request.url
        route = self.routes.get((url.host or '').lower())
        if route is None or url.scheme != 'https' or url.port not in (None, 443):
            raise httpx2.ConnectError('the bridge serves only the WebMall stand-in hosts', request=request)
        if request.method not in ('GET', 'HEAD'):
            return httpx2.Response(405, text='the WebMall bridge forwards reads only', request=request)
        target = route.origin + url.raw_path.decode('ascii')
        headers = [(k, v) for k, v in request.headers.multi_items() if k.lower() not in ('host', 'content-length')]
        local = httpx2.Request(request.method, target, headers=headers, extensions=request.extensions)
        self.forwarded.append(target)
        answer = self.inner.handle_request(local)
        try:
            body = answer.read()   # decoded: the rewritten body is sent on without content-encoding
        finally:
            answer.close()
        kept = []
        for k, v in answer.headers.multi_items():
            if k.lower() in DROPPED_HEADERS:
                continue
            kept.append((k, self.rewrite_url(v) if k.lower() == 'location' else v))
        content_type = answer.headers.get('content-type', '').lower()
        if any(t in content_type for t in TEXT_TYPES):
            body = self.rewrite(body)
        return httpx2.Response(answer.status_code, headers=kept, content=body, request=request)

    def close(self) -> None:
        self.inner.close()


def make_web(bridge: BridgeTransport, **kwargs) -> SafeWeb:
    """A SafeWeb for one run that can read only the WebMall stand-in hosts."""
    return SafeWeb(transport=bridge, resolver=bridge.resolve, **kwargs)
