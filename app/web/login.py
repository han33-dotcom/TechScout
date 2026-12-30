"""The passcode sign-in in front of the hosted page (#628 item 1): the login page, its cookie and the attempt limit.

``app/scout/server.py`` asks ``Gate.check`` about every request once the Host is known. A request passes with the
sign-in cookie, or with the passcode as the HTTP Basic password (scripts and checks). Otherwise a browser opening a page
gets the login page and everything else gets ``401`` JSON.

- **Cookie:** an expiry time, random text and an HMAC over both. The HMAC key is derived from the passcode with scrypt,
  so the cookie holds no passcode and a new passcode ends every sign-in. HttpOnly, SameSite=Strict, and Secure with the
  ``__Host-`` prefix whenever the page has a public origin.
- **No browser box:** ``WWW-Authenticate`` is sent only to callers that are not browsers (no ``Sec-Fetch-*`` headers).
- **Log out:** ``POST /logout`` from the page itself removes the cookie from that browser.
- **Attempts:** wrong passcodes are counted per address, for the login form and Basic together. Past the limit that
  address waits; other addresses, and anyone already signed in, are not affected.
- **Links from other sites:** the browser holds a Strict cookie back on a navigation that another site started (GitHub's
  return to the console, a link in a message). The first answer is then a page that opens the same address again from
  this site, with the cookie. The second request is same-origin, so this cannot repeat.

The look is all in ``PAGE``; Hasan chose it on 3 Dec 2026.
"""
from __future__ import annotations

import base64
import binascii
from collections import OrderedDict
import hashlib
import hmac
import html
import ipaddress
import re
import secrets
import threading
import time
from typing import Callable
from urllib.parse import parse_qs

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

PATH, OUT = '/login', '/logout'
DAYS = 7
MAX_BODY = 4096
MAX_FAILED, FAILED_SECONDS = 10, 600     # wrong passcodes per address, and how long each one counts
MAX_ADDRESSES = 2000                     # the oldest are forgotten: memory stays bounded
TOKEN = re.compile(r'([0-9]{1,12})\.([0-9a-f]{32})\.([0-9a-f]{64})')
WRONG = "That passcode isn't right. Try again."
EMPTY = 'Enter the passcode.'
TOO_MANY = 'Too many tries. Wait a few minutes and try again.'

SCRIPT = """try{const t=localStorage.getItem('techscout-theme');if(t==='light'||t==='dark')document.documentElement.dataset.theme=t}catch(e){}
addEventListener('DOMContentLoaded',()=>{const p=document.getElementById('p'),b=document.getElementById('eye');b.hidden=false;
b.addEventListener('click',()=>{const on=p.type==='password';p.type=on?'text':'password';b.textContent=on?'Hide':'Show';b.setAttribute('aria-label',on?'Hide passcode':'Show passcode');p.focus()})})"""

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex"><title>TechScout</title>
<style>
:root{color-scheme:light;--bg:#f9f9fb;--surface:#fff;--text:#161923;--muted:#646b78;--border:#d9dce4;--blue:#315ef5;--error:#a12624;--error-border:#d9827c}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){color-scheme:dark;--bg:#14161b;--surface:#20242d;--text:#f0f1f5;--muted:#a4adbd;--border:#414857;--blue:#9aafff;--error:#ffb4b2;--error-border:#a35d60}}
:root[data-theme=dark]{color-scheme:dark;--bg:#14161b;--surface:#20242d;--text:#f0f1f5;--muted:#a4adbd;--border:#414857;--blue:#9aafff;--error:#ffb4b2;--error-border:#a35d60}
*,*::before,*::after{box-sizing:border-box}[hidden]{display:none!important}
html,body{margin:0;min-height:100%}body{display:flex;min-height:100vh;min-height:100dvh;font:14px/1.5 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:var(--bg);color:var(--text)}
button,input{font:inherit;color:inherit}button{cursor:pointer;touch-action:manipulation}:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
main{width:min(100%,400px);margin:auto;padding:16px 0}
.card{margin:0 16px;padding:34px 32px 28px;border:1px solid var(--border);border-radius:22px;background:var(--surface);box-shadow:0 14px 44px #1619230f}
.logo{display:block;width:54px;height:54px;margin:0 auto 12px;border-radius:16px;background:#315ef5;box-shadow:0 8px 24px #315ef52b}
h1{margin:0 0 26px;text-align:center;font-size:24px;font-weight:750;letter-spacing:-1px;line-height:1.5}h1 span{color:var(--blue)}
label{display:block;margin-bottom:7px;font-weight:600}
.field{position:relative}
input{width:100%;height:48px;padding:0 70px 0 15px;border:1px solid var(--border);border-radius:13px;background:var(--bg);font-size:16px;outline:none}
input:focus{border-color:var(--blue);box-shadow:0 0 0 3px #315ef526}input[aria-invalid=true]{border-color:var(--error-border)}
#eye{position:absolute;right:4px;top:4px;height:40px;padding:0 11px;border:0;border-radius:9px;background:transparent;color:var(--muted);font-size:13px;font-weight:600}
.err{min-height:22px;margin:7px 0 0;color:var(--error);font-size:13.5px}
.go{width:100%;height:48px;margin-top:8px;border:0;border-radius:13px;background:#315ef5;color:#fff;font-weight:650;font-size:15px}.go:hover{background:#254bd1}
@media(max-width:480px){.card{padding:30px 22px 24px}}
</style><script>""" + SCRIPT + """</script></head><body><main><div class="card">
<svg class="logo" viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="20" fill="none" stroke="white" stroke-width="2" opacity=".5"/><path d="M32 8V16 M32 48V56 M8 32H16 M48 32H56" stroke="white" stroke-width="2.5" stroke-linecap="round"/><path d="M20 34L44 19L35 43L29 35Z" fill="white"/></svg>
<h1>techscout<span>.</span></h1>
<form method="post" action="/login"><label for="p">Passcode</label><div class="field">
<input id="p" name="passcode" type="password" autocomplete="current-password" maxlength="500" required autofocus aria-describedby="e"{{invalid}}>
<button id="eye" type="button" aria-label="Show passcode" hidden>Show</button></div>
<p class="err" id="e" role="alert">{{error}}</p><button class="go">Continue</button></form></div></main></body></html>"""

CSP = ("default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; "
       "script-src 'sha256-" + base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode() + "'")


def _harden(response: Response) -> Response:
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Content-Security-Policy'] = CSP
    return response


def login_page(error: str = '', status: int = 401) -> HTMLResponse:
    text = PAGE.replace('{{invalid}}', ' aria-invalid="true"' if error else '').replace('{{error}}', html.escape(error))
    return _harden(HTMLResponse(text, status_code=status))


class Attempts:
    """Wrong passcodes per address in the last ``FAILED_SECONDS``. Each address has its own count."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self._lock = threading.Lock()
        self._failed: OrderedDict[str, list[float]] = OrderedDict()

    def blocked(self, address: str) -> bool:
        with self._lock:
            return len(self._recent(address)) >= MAX_FAILED

    def failed(self, address: str) -> None:
        with self._lock:
            self._failed[address] = self._recent(address)[-MAX_FAILED:] + [self.clock()]
            self._failed.move_to_end(address)
            while len(self._failed) > MAX_ADDRESSES:
                self._failed.popitem(last=False)

    def _recent(self, address: str) -> list[float]:
        since = self.clock() - FAILED_SECONDS
        return [t for t in self._failed.get(address, ()) if t > since]


class Gate:
    """The sign-in check of one server. ``origins``: where the login form may be posted from."""

    def __init__(self, passcode: str, *, origins: set[str], hosted: bool, clock: Callable[[], float] = time.time,
                 attempts: Attempts | None = None):
        self._passcode = hashlib.sha256(passcode.encode('utf-8')).digest()
        self._key = hashlib.scrypt(passcode.encode('utf-8'), salt=b'techscout-login-1', n=2 ** 14, r=8, p=1, dklen=32)
        self.origins, self.hosted, self.clock = origins, hosted, clock
        self.cookie = '__Host-ts_login' if hosted else 'ts_login'
        self.attempts = attempts or Attempts()

    # -- the cookie ----------------------------------------------------------------------------------------------
    def _sign(self, expires: str, nonce: str) -> str:
        return hmac.new(self._key, f'{expires}.{nonce}'.encode('ascii'), hashlib.sha256).hexdigest()

    def token(self) -> str:
        expires, nonce = str(int(self.clock()) + DAYS * 86400), secrets.token_hex(16)
        return f'{expires}.{nonce}.{self._sign(expires, nonce)}'

    def valid(self, token: str | None) -> bool:
        m = TOKEN.fullmatch(token or '')
        return bool(m) and hmac.compare_digest(m[3], self._sign(m[1], m[2])) and int(m[1]) > self.clock()

    # -- the passcode --------------------------------------------------------------------------------------------
    def _right(self, given: str) -> bool:
        return hmac.compare_digest(hashlib.sha256(given.encode('utf-8', 'surrogatepass')).digest(), self._passcode)

    def _address(self, request: Request) -> str:
        """The visitor's address: hosted, the last one in X-Forwarded-For, which our own proxy (Caddy) writes.
        An IPv6 network counts as one visitor."""
        last = (request.headers.get('x-forwarded-for') or '').rpartition(',')[2].strip() if self.hosted else ''
        address = last or (request.client.host if request.client else '')
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return address[:64]
        return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)

    def _basic(self, request: Request) -> str | None:
        """The password of a Basic header; '' when there is a header that cannot be read; None without one."""
        header = request.headers.get('authorization')
        if not header:
            return None
        scheme, _, value = header.partition(' ')
        if scheme.lower() != 'basic':
            return ''
        try:
            return base64.b64decode(value.strip(), validate=True).decode('utf-8').partition(':')[2]
        except (binascii.Error, UnicodeDecodeError):
            return ''

    # -- every request -------------------------------------------------------------------------------------------
    async def check(self, request: Request) -> Response | None:
        """None lets the request through; otherwise the answer to send."""
        if request.url.path == PATH and request.method == 'POST':
            return await self._login(request)
        if request.url.path == OUT and request.method == 'POST':
            return self._logout(request)
        signed_in = by_cookie = self.valid(request.cookies.get(self.cookie))
        if not signed_in:
            given = self._basic(request)
            if given:
                address = self._address(request)
                if self.attempts.blocked(address):
                    return self._refuse(request, TOO_MANY, 429)
                if self._right(given):
                    signed_in = True
                else:
                    self.attempts.failed(address)
        if not signed_in:
            return self._refuse(request)
        if request.url.path == PATH and request.method in ('GET', 'HEAD'):
            # The page shows Log out where this sends it home: only a cookie can be given up here.
            return _harden(RedirectResponse('/', 303) if by_cookie else Response(status_code=204))
        return None

    def _refuse(self, request: Request, error: str = '', status: int = 401) -> Response:
        page = (request.method in ('GET', 'HEAD') and '/api/' not in request.url.path
                and 'text/html' in request.headers.get('accept', ''))
        if page and not error and request.headers.get('sec-fetch-site') == 'cross-site' \
                and request.headers.get('sec-fetch-mode') == 'navigate':
            return self._again(request)
        if page:
            return login_page(error, status)
        headers = {'Cache-Control': 'no-store'}
        if status == 429:
            headers['Retry-After'] = str(FAILED_SECONDS)
        elif not any(h in request.headers for h in ('sec-fetch-site', 'sec-fetch-mode', 'sec-fetch-dest')):
            headers['WWW-Authenticate'] = 'Basic realm="TechScout demo", charset="UTF-8"'
        return JSONResponse({'detail': error or 'passcode required'}, status_code=status, headers=headers)

    @staticmethod
    def _again(request: Request) -> Response:
        # Only ever this site's own address: one leading slash, so '//other.example' cannot become another host.
        raw = request.scope.get('raw_path') or request.url.path.encode('utf-8')
        target = '/' + raw.decode('latin-1').lstrip('/\\') + (f'?{request.url.query}' if request.url.query else '')
        return _harden(HTMLResponse('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>TechScout</title>'
                                    f'<meta http-equiv="refresh" content="0;url={html.escape(target, quote=True)}">'
                                    '</head><body></body></html>', status_code=401))

    def _same_origin(self, request: Request) -> bool:
        origin = request.headers.get('origin')
        return origin in self.origins or (origin is None and request.headers.get('sec-fetch-site') == 'same-origin')

    def _logout(self, request: Request) -> Response:
        """This browser gives up its cookie and is sent home, which is now the login page."""
        if not self._same_origin(request):
            return _harden(JSONResponse({'detail': 'cross-origin request refused'}, status_code=403))
        response = _harden(RedirectResponse('/', 303))
        response.set_cookie(self.cookie, '', max_age=0, path='/', secure=self.hosted, httponly=True, samesite='strict')
        return response

    async def _login(self, request: Request) -> Response:
        if not self._same_origin(request):
            return _harden(JSONResponse({'detail': 'cross-origin request refused'}, status_code=403))
        address = self._address(request)
        if self.attempts.blocked(address):
            response = login_page(TOO_MANY, 429)
            response.headers['Retry-After'] = str(FAILED_SECONDS)
            return response
        body = b''
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BODY:
                return login_page(WRONG, 413)
        try:
            given = parse_qs(body.decode('utf-8'), keep_blank_values=True, max_num_fields=5).get('passcode', [''])[0]
        except ValueError:
            given = ''
        if not given:
            return login_page(EMPTY)
        if not self._right(given):
            self.attempts.failed(address)
            return login_page(WRONG)
        response = _harden(RedirectResponse('/', 303))
        response.set_cookie(self.cookie, self.token(), max_age=DAYS * 86400, path='/', secure=self.hosted, httponly=True,
                            samesite='strict')
        return response
