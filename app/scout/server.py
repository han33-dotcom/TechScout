"""The TechScout page and its API: python -m app.scout.server  (http://127.0.0.1:8010)

One page with a chat (``app/scout/page.py``). The conversation API (``app/scout/conversation_api.py``) takes the buyer's
messages and the Agentic engine (``app/agentic``, through ``app/scout/agentic_turns.py``) answers them. The server binds
to 127.0.0.1, runs one search at a time, accepts only same-origin JSON, and the page renders all retailer text as plain
text (never as HTML).

Hosted (#331, #396): set TECHSCOUT_DEMO_BIND (for example 0.0.0.0), PORT, TECHSCOUT_DEMO_ORIGIN (the public
https origin) and TECHSCOUT_DEMO_PASSCODE. Off loopback the server refuses to start without both, because
every search spends money. With TECHSCOUT_CATALOG_URL set, the latest catalogue snapshot is fetched at
start-up and checked again before each search. TECHSCOUT_INFERENCE_JSON, when set, is written to a runtime
file and used as the inference configuration.
"""
from __future__ import annotations

import ipaddress
import json
import os
from pathlib import Path
import threading
import time
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.scout.agentic_turns import AgenticTurns
from app.scout.catalog import ShopSearch
from app.scout import conversation_api
from app.scout.login import Gate
from app.scout.page import PAGE
from app.scout import shops as shop_dir
from app.scout.web import SafeWeb

HOST, PORT = '127.0.0.1', 8010
BIND_ENV, PORT_ENV = 'TECHSCOUT_DEMO_BIND', 'PORT'
ORIGIN_ENV, PASSCODE_ENV = 'TECHSCOUT_DEMO_ORIGIN', 'TECHSCOUT_DEMO_PASSCODE'
INFERENCE_JSON_ENV = 'TECHSCOUT_INFERENCE_JSON'
CATALOG_URL_ENV = 'TECHSCOUT_CATALOG_URL'
MIN_PASSCODE = 12
VAR = Path(__file__).resolve().parents[2] / 'var'


CGROUP = Path('/sys/fs/cgroup')
# The container's own memory counters: (now, peak since it started, cap), cgroup v2 then v1.
MEMORY_FILES = (('memory.current', 'memory.peak', 'memory.max'),
                ('memory/memory.usage_in_bytes', 'memory/memory.max_usage_in_bytes', 'memory/memory.limit_in_bytes'))


def memory_status(root: Path = CGROUP) -> dict | None:
    """The page's memory in MB as its container counts it: now, the highest since the container started, and the
    cap (#593 task 6.3: the hosted page runs under a 1.5 GB cap, and its memory during a search could only be read
    on the server with AWS access). None where there are no such counters (a laptop); a value that cannot be read,
    or a cap of "max", is None."""
    def read(name: str) -> int | None:
        try:
            value = int((root / name).read_text(encoding='ascii').strip())
        except (OSError, ValueError):
            return None
        return round(value / 2**20) if 0 <= value < 2**50 else None   # no cap is a huge number on cgroup v1
    for now, peak, cap in MEMORY_FILES:
        if (root / now).is_file():
            return dict(now_mb=read(now), peak_mb=read(peak), limit_mb=read(cap))
    return None


def create_app(*, web_factory=None, allowed_hosts=(f'{HOST}:{PORT}', f'localhost:{PORT}'),
               public_origin: str | None = None, passcode: str | None = None, refresh_catalog: bool = False,
               catalog_factory=None, admin=None, admin_github=None, admin_sessions=None,
               admin_sources: dict | None = None, conversations=None) -> FastAPI:
    """web_factory: a (web, search) pair for each turn (tests); by default the real reader and catalogue.
    public_origin: the https origin a hosted page is served from; its host joins allowed_hosts.
    passcode: when set, every request needs the sign-in cookie or the passcode (app/scout/login.py).
    refresh_catalog: fetch the latest catalogue snapshot at start-up and check it before each search
    (catalog_factory makes the ShopSearch that fetches; tests pass a fake).
    admin: an admin.AdminConfig adds the team console at /admin (app/scout/admin.py); None leaves it out.
    Tests pass admin_github (the GitHub calls), admin_sessions and admin_sources (the console's data).
    conversations: a conversation_api.ConversationService (tests); by default one answered by the Agentic engine."""
    app = FastAPI(title='TechScout', docs_url=None, redoc_url=None, openapi_url=None)
    state: dict = {}
    # The catalogue check and the index warm-up happen once at a time (#658, Hasan's go/no-go: the first conversation
    # message after a restart took 142 s, its search 51 s). A search that arrives during the start-up warm-up waits for
    # it and uses its result, instead of loading every shop index a second time beside it. ``state['warm_inline']`` counts warm-ups made for a search (tests).
    warming = threading.RLock()
    state['warm_inline'] = 0

    def refresh():
        """Bring the local catalogue up to date; reload the shop indexes when a new snapshot arrived."""
        with warming:
            search = catalog_factory() if catalog_factory is not None else ShopSearch(SafeWeb())
            status = search.ensure_snapshot()
            state['catalog'] = status
            if status.get('action') == 'fetched':
                state.pop('weights', None)
                if shop_dir.source() == 'database':
                    # #556: a new catalogue run may come with shops that went live or were disabled since.
                    try:
                        shop_dir.ensure_current(force=True)
                    except Exception as exc:  # noqa: BLE001 - the last directory stays; the error is reported
                        status = dict(status, directory_error=type(exc).__name__)
                        state['catalog'] = status
            return status

    def load_weights(*, inline: bool = True):
        """Load the local shop indexes once, as the evaluation does, so no search pays for it."""
        with warming:
            if 'weights' not in state:
                warm = ShopSearch(SafeWeb())
                warm.warm()
                state['weights'] = warm.weights
                if inline:
                    state['warm_inline'] += 1
            return state['weights']

    def shop_access():
        if web_factory is not None:
            return web_factory()
        weights = load_weights()
        web = SafeWeb()
        return web, ShopSearch(web, weights=weights)

    origins = {f'http://{h}' for h in allowed_hosts}
    if public_origin:
        hosted = public_origin_parts(public_origin)
        allowed_hosts = (*allowed_hosts, urlsplit(hosted).netloc)
        origins.add(hosted)
    gate = Gate(passcode, origins=origins, hosted=public_origin is not None) if passcode else None   # the sign-in (#628)

    @app.middleware('http')
    async def same_origin(request: Request, call_next):
        # A fixed Host list stops DNS rebinding; POSTs must come from this page itself.
        if request.headers.get('host') not in allowed_hosts:
            return JSONResponse({'detail': 'unknown host'}, status_code=403)
        refusal = await gate.check(request) if gate is not None else None
        if refusal is not None:
            return refusal
        if request.method == 'POST':
            origin = request.headers.get('origin')
            fetch_site = request.headers.get('sec-fetch-site')
            if not (origin in origins or (origin is None and fetch_site == 'same-origin')):
                return JSONResponse({'detail': 'cross-origin request refused'}, status_code=403)
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        if 'content-security-policy' not in response.headers:   # the console sets its own, stricter one
            response.headers['Content-Security-Policy'] = ("default-src 'self'; script-src 'unsafe-inline'; "
                                                           "style-src 'unsafe-inline'; img-src 'self' data:")
        return response

    def start_up():
        """The catalogue check and the index warm-up, in one hold of the lock: a conversation search that arrives
        meanwhile waits for both instead of doing either again (#658)."""
        try:
            with warming:
                if refresh_catalog:
                    refresh()
                if web_factory is None:
                    load_weights(inline=False)
        except Exception as exc:  # noqa: BLE001 - a failed warm-up leaves it to the first search; never stops the page
            state['warm_error'] = type(exc).__name__
        finally:
            state['warmed'].set()

    state['warmed'] = threading.Event()
    if conversations is None or refresh_catalog:
        # In the background: the server starts at once, and a search that arrives meanwhile waits for it.
        threading.Thread(target=start_up, name='warm-up', daemon=True).start()
    else:
        state['warmed'].set()

    @app.get('/', response_class=HTMLResponse)
    def page():
        return PAGE

    @app.get('/api/health')
    def health():
        """The page's memory as its container counts it (``memory_status``), behind the page's passcode like every
        other route: the figure of task 6.3 (#593, #609) without AWS access. Nothing else, and no setting's value."""
        return dict(memory=memory_status())

    if admin is not None:
        from app.scout import admin as console
        started_at = time.time()

        def server_status() -> dict:
            """Settings present (never their values), the catalogue check and whether a search is running."""
            catalog = state.get('catalog') or {}
            busy = bool(app.state.conversations.busy())
            return dict(started_at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(started_at)), busy=busy,
                        provider_configured=bool(os.environ.get('OPENROUTER_API_KEY', '').strip()),
                        ledger_configured=bool(os.environ.get('TECHSCOUT_ACCOUNTING_URL', '').strip()),
                        catalog_configured=bool(os.environ.get(CATALOG_URL_ENV, '').strip()),
                        shops_source=shop_dir.source(), memory=memory_status(),
                        catalog={k: catalog[k] for k in ('action', 'run_id', 'pinned', 'reason', 'error',
                                                         'directory_error') if k in catalog})

        console.install(app, admin, console.AdminData(server_status=server_status, **(admin_sources or {})),
                        github=admin_github, sessions=admin_sessions)

    if conversations is None:
        conversations = conversation_api.ConversationService(
            runner=AgenticTurns(shop_access=shop_access, refresh=refresh if refresh_catalog else None))
    conversation_api.mount(app, conversations)
    app.state.warmed = state['warmed']   # set once the start-up catalogue check and index warm-up have ended
    app.state.server_state = state

    return app


def public_origin_parts(origin: str) -> str:
    """The normalised origin (scheme://host[:port]) of a hosted page, refusing anything else."""
    parts = urlsplit(origin.strip())
    if (parts.scheme not in ('http', 'https') or not parts.netloc or parts.path not in ('', '/')
            or parts.query or parts.fragment or '@' in parts.netloc):
        raise ValueError(f'{ORIGIN_ENV} must be an origin such as https://demo.example.org')
    return f'{parts.scheme}://{parts.netloc.lower()}'


def is_loopback(host: str) -> bool:
    if host == 'localhost':
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def write_inference(environ=os.environ, folder: Path = VAR) -> Path | None:
    """Write TECHSCOUT_INFERENCE_JSON to a runtime file and point TECHSCOUT_INFERENCE_CONFIG at it."""
    from app.inference import PATH_VARIABLE
    raw = environ.get(INFERENCE_JSON_ENV, '').strip()
    if not raw:
        return None
    json.loads(raw)   # refuse a malformed secret at start-up, not at the first search
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'inference.runtime.json'
    path.write_text(raw, encoding='utf-8')
    environ[PATH_VARIABLE] = str(path)
    return path


def settings(environ=os.environ) -> dict:
    """Server settings from the environment; loopback defaults keep the local demo unchanged."""
    host = environ.get(BIND_ENV, '').strip() or HOST
    port = int(environ.get(PORT_ENV, '').strip() or PORT)
    passcode = environ.get(PASSCODE_ENV) or None
    origin = environ.get(ORIGIN_ENV, '').strip() or None
    if passcode is not None and len(passcode) < MIN_PASSCODE:
        raise SystemExit(f'{PASSCODE_ENV} must be at least {MIN_PASSCODE} characters')
    if not is_loopback(host) and passcode is None:
        raise SystemExit(f'Refusing to listen on {host} without {PASSCODE_ENV}: every search spends money')
    if not is_loopback(host) and origin is None:
        raise SystemExit(f'Set {ORIGIN_ENV} to the public https origin when listening on {host}')
    from app.scout.admin import admin_settings
    public_origin = public_origin_parts(origin) if origin else None
    return dict(host=host, port=port, passcode=passcode, public_origin=public_origin,
                allowed_hosts=(f'{HOST}:{port}', f'localhost:{port}'),
                refresh_catalog=bool(environ.get(CATALOG_URL_ENV, '').strip()),
                admin=admin_settings(environ, origin=public_origin or f'http://{HOST}:{port}',
                                     loopback=is_loopback(host)))


def main():
    import uvicorn
    config = settings()
    write_inference()
    host, port = config.pop('host'), config.pop('port')
    uvicorn.run(create_app(**config), host=host, port=port, log_level='warning')


if __name__ == '__main__':
    main()
