"""Local demo page for the scout: python -m app.scout.server  (http://127.0.0.1:8010)

One page: the buyer types a request, picks a design (A, the tool loop, or C, the team), watches the
agents work live (what they searched, which products they opened) and gets checked offer cards with
the shop's listed price, before VAT and delivery, and every open question. When the scout asks a
clarifying question, the buyer answers on the page and a new search starts from the buyer's own words
in both turns. The question stays out of that text, so an answer must make sense on its own: a bare
"yes" or "the first one" is refused with a request for a full answer. It binds to 127.0.0.1, runs one
search at a time, accepts only same-origin JSON, and the page renders all retailer text as plain text
(never as HTML).

Hosted (#331, #396): set TECHSCOUT_DEMO_BIND (for example 0.0.0.0), PORT, TECHSCOUT_DEMO_ORIGIN (the public
https origin) and TECHSCOUT_DEMO_PASSCODE. Off loopback the server refuses to start without both, because
every search spends money. With TECHSCOUT_CATALOG_URL set, the latest catalogue snapshot is fetched at
start-up and checked again before each search. TECHSCOUT_INFERENCE_JSON, when set, is written to a runtime
file and used as the inference configuration.
"""
from __future__ import annotations

import base64
import binascii
from concurrent.futures import ThreadPoolExecutor
import ipaddress
import json
import os
from pathlib import Path
import secrets
import re
import threading
import time
import unicodedata
import uuid
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.scout.__main__ import RUNS, data_allowance, ledger_budget, make_provider
from app.scout.agent import RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.pipeline import ScoutPipeline
from app.scout import shops as shop_dir
from app.scout.verify import currency_amounts
from app.scout.web import SafeWeb

HOST, PORT = '127.0.0.1', 8010
BIND_ENV, PORT_ENV = 'TECHSCOUT_DEMO_BIND', 'PORT'
ORIGIN_ENV, PASSCODE_ENV = 'TECHSCOUT_DEMO_ORIGIN', 'TECHSCOUT_DEMO_PASSCODE'
INFERENCE_JSON_ENV = 'TECHSCOUT_INFERENCE_JSON'
CATALOG_URL_ENV = 'TECHSCOUT_CATALOG_URL'
MIN_PASSCODE = 12
# Model allowances per role (input tokens, output tokens, seconds), as eval/run_scout.py sets them: the
# loop's defaults for design A, and small planner and verifier allowances for design C so each call's
# ledger reservation stays small.
LIMITS = {'loop': (96_000, 5_000, 25), 'planner': (20_000, 1_200, 22), 'verifier': (28_000, 1_800, 26)}
MAX_CONVERSATION = 4000   # characters of buyer text across the turns of one conversation (1500 a turn)


class RunRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1, max_length=1500)
    design: Literal['A', 'C'] | None = None          # a new search defaults to A; an answer to its search's design
    follows: str | None = Field(default=None, max_length=64, pattern=r'^[A-Za-z0-9-]+$')   # run this answers


def buyer_text(turns: list[dict]) -> str:
    """The request text the scout and its checker read: the buyer's own turns, one per line.

    The scout's question stays out. The checker reads model-tier words, a stated maximum and a used or
    refurbished opt-in from the whole request text, so words from the question ("Pro Max", "used") would
    be taken as the buyer's."""
    return '\n'.join(t['text'] for t in turns if t['role'] == 'buyer')


# Words that carry no meaning without the question they answer, in English, French, Arabizi and Arabic:
# yes and no, hedges, polite words, pronouns and pointers at the question's options ("the first", "the
# bigger one"). Budget words ("under", "up to", "below") and condition words ("new", "used") are not here.
VAGUE_WORDS = '''
yes yess yeah yea yeh ya yah yep yup ye sure surely ok okk okay okey oki okie kk alright aight fine good
great cool nice perfect right correct true exactly agreed absolutely definitely certainly course indeed
totally obviously no noo nope nah na not never nothing maybe perhaps possibly probably might may could would should
can will guess think suppose so idk dunno unsure depends whatever matter mind care dont doesnt do does
did am is are was be been please pls plz thanks thank thx ty sorry hi hello hey oh ah um uh hmm
i me my mine you your yours we us our it its they them their he she this that thats these those the an
one ones some any anything something all both either neither none each every other another same which
what whichever first second third fourth fifth last former latter previous next top bottom option options
choice number go ahead proceed continue take get pick choose want need like prefer id ill im ive and or
but then just only too also as well very much more less bigger smaller larger cheaper pricier better
best cheapest biggest smallest largest newer older newest latest lighter heavier faster expensive for to
with of on two three four five six seven eight nine ten
oui non daccord merci bien sur peut etre
eh ee ey aa aywa aiwa aywe ayweh akid akeed tab3an tabaan ma3leh ma3lesh maalesh ma3lich mashi meshi
machi tayeb tayyeb tayb tamam tmm mni7 mnih mne7 kwayes mumkin momken yemken ymkn bala khalas yalla la
la2 laa lae la2a mesh mish msh mech mich mechkle mechkleh mishkle moshkle moshkleh mushkila fi ma mafi
hayda haida haydi hayde hayk heik hek awwal awal tene tane tani tenye akher ekher arkhas ar5as akbar
asghar a7san ahsan afdal wa7ad wahad wa7de tnen tnein kellon kello kel kil shi chi baddi bade badde ana
enta inta ba3ref b3rf ba3rif ya3ni yaani 3adi aadi adi inshallah nshalla inshalla shukran mersi law lw
samaht smht bas kamen aw nafs nafso
نعم لا اي إي ايه إيه أيوه ايوه ايوا اه آه أكيد اكيد طبعا طبعاً بالتأكيد ماشي طيب تمام اوكي أوكي اوك
حسنا حسناً منيح مليح جيد كويس صح صحيح ممكن يمكن ربما بلكي معليش معلش عادي مش ما في مشكلة مشكل فارقة
بتفرق يفرق يهم هيدا هيدي هيدول هذا هذه هذي ذلك تلك هو هي هم انا أنا الاول الأول الاولى الأولى أول اول
الثاني التاني الثانية التانية تاني الاخير الأخير الاخيرة الأخيرة الارخص الأرخص الاغلى الأغلى الاكبر
الأكبر الاصغر الأصغر الاحسن الأحسن احسن أحسن الافضل الأفضل افضل أفضل واحد وحدة اثنين اتنين تنين الاثنين
الاتنين التنين كلهم الكل كل أي شي شيء اشي بدي بدنا خلص يلا يللا تفضل شكرا شكراً من فضلك لو سمحت ان إن
شاء الله انشالله إنشالله نفس نفسه او أو بس كمان
'''


def fold(text: str) -> str:
    """Lower case without accents, apostrophes or tatweel; Arabic without diacritics or hamza seats, with
    one alef, yeh and heh ("أكيد" and "اكيد", "sûr" and "sur", "la'a" and "laa" read the same)."""
    text = ''.join(c for c in unicodedata.normalize('NFKD', text) if unicodedata.category(c) != 'Mn').lower()
    text = text.replace('\u0671', '\u0627').replace('\u0649', '\u064a').replace('\u0629', '\u0647')
    return re.sub("['\u2019`\u0640]", '', text)


VAGUE = frozenset(fold(VAGUE_WORDS).split())
NUMBER = re.compile(r'\d+(?:st|nd|rd|th|k)?')


def vague(word: str) -> bool:
    """A folded word that means nothing without the question: one of VAGUE_WORDS (also stretched, as in
    "yesss" or "laaa"), a single letter, or a number ("2", "2nd", "٢")."""
    return (len(word) == 1 or NUMBER.fullmatch(word) is not None
            or word in VAGUE or re.sub(r'(.)\1{2,}', r'\1', word) in VAGUE)


def stands_alone(answer: str) -> bool:
    """Whether an answer to the scout's question makes sense without the question.

    The scout and its checker read only the buyer's turns, so "yes" to "Would used headphones be
    acceptable?" would reach them as "<request>\\nyes" and the used opt-in would be lost. An answer stands
    alone when it states an amount with its currency ("$40", "60 dollars") or has at least one word that
    is not in VAGUE_WORDS and is not a single letter or a bare number."""
    if currency_amounts(answer):
        return True
    return any(not vague(word) for word in re.findall(r'\w+', fold(answer)))


VAGUE_ANSWER = ('Answer in words that make sense on their own: the new search reads your first message and '
                'this answer, not the question. For example "Used is fine, up to $40" or "Only new, in black".')


def team_budget(run_id: str):
    """Design C's ledger budget, as eval/run_scout.py gives it: the buyer job with 30 s reservations, so a
    call that waited for the ledger can still settle."""
    from app.accounting import Ledger
    from app.model_provider import JobBudget
    job = Ledger.configured().open_job(run_id, 'buyer')
    return JobBudget(job, seconds=30), job


def build_runner(design: str, providers: dict, *, budget_factory=ledger_budget, team_budget_factory=team_budget,
                 web: SafeWeb | None = None, search: ShopSearch | None = None):
    """Design A: the tool loop (ScoutAgent). Design C: the team, a ScoutPipeline whose LLM orchestrator
    directs a search agent and verifier agents, built as eval/run_scout.py builds arm C. Both reserve
    and settle every model call in the shared ledger through their budget factory."""
    shared = {k: v for k, v in (('web', web), ('search', search)) if v is not None}
    if design == 'C':
        return ScoutPipeline(providers['planner'], providers['verifier'], orchestrator='llm',
                             budget_factory=team_budget_factory, **shared)
    agent = ScoutAgent(providers['loop'], budget_factory=budget_factory, config=RunConfig(), **shared)
    agent.data_bytes = data_allowance(providers['loop'])
    return agent


def create_app(*, provider=None, providers=None, budget_factory=ledger_budget, team_budget_factory=team_budget,
               agent_factory=None, web_factory=None, runs_dir=RUNS,
               allowed_hosts=(f'{HOST}:{PORT}', f'localhost:{PORT}'), public_origin: str | None = None,
               passcode: str | None = None, refresh_catalog: bool = False, catalog_factory=None,
               admin=None, admin_github=None, admin_sessions=None, admin_sources: dict | None = None) -> FastAPI:
    """provider: the design A model provider; providers: providers by role ('loop' for design A, 'planner'
    and 'verifier' for design C). Missing ones are made on first use. Tests may pass agent_factory (a
    runner for every design) or web_factory (a (web, search) pair for each run).

    public_origin: the https origin a hosted page is served from; its host joins allowed_hosts.
    passcode: when set, every request needs it as the HTTP Basic password (any user name).
    refresh_catalog: fetch the latest catalogue snapshot at start-up and check it before each search
    (catalog_factory makes the ShopSearch that fetches; tests pass a fake).
    admin: an admin.AdminConfig adds the team console at /admin (app/scout/admin.py); None leaves it out.
    Tests pass admin_github (the GitHub calls), admin_sessions and admin_sources (the console's data)."""
    app = FastAPI(title='TechScout scout', docs_url=None, redoc_url=None, openapi_url=None)
    runs: dict[str, dict] = {}
    lock = threading.Lock()
    pool = ThreadPoolExecutor(max_workers=1)
    state = {'providers': dict(providers or {})}
    if provider is not None:
        state['providers'].setdefault('loop', provider)

    def refresh():
        """Bring the local catalogue up to date; reload the shop indexes when a new snapshot arrived."""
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

    def shop_access():
        if web_factory is not None:
            return web_factory()
        if 'weights' not in state:
            # Load the local shop indexes once, as the evaluation does, so no search pays for it.
            warm = ShopSearch(SafeWeb())
            warm.warm()
            state['weights'] = warm.weights
        web = SafeWeb()
        return web, ShopSearch(web, weights=state['weights'])

    def make_runner(design: str):
        if agent_factory is not None:
            return agent_factory()
        for role in (('planner', 'verifier') if design == 'C' else ('loop',)):
            if role not in state['providers']:
                state['providers'][role] = make_provider(*LIMITS[role])
        web, search = shop_access()
        return build_runner(design, state['providers'], budget_factory=budget_factory,
                            team_budget_factory=team_budget_factory, web=web, search=search)

    def work(run_id: str, request: dict):
        record = runs[run_id]
        try:
            if refresh_catalog:
                refresh()   # kept when fresh; a failed fetch is reported and the search asks shops live
            runner = make_runner(record['design'])
            runner.on_event = lambda e: record['events'].append(e)
            record['status'] = 'running'
            result = runner.run(request)
            record['result'] = dict(result.public(), conversation=record['turns'])
            runs_dir.mkdir(parents=True, exist_ok=True)
            (runs_dir / f'{run_id}.json').write_text(json.dumps(record['result'], ensure_ascii=False, indent=1,
                                                            default=str), encoding='utf-8')
            record['status'] = 'done'
        except Exception as exc:  # noqa: BLE001 - the buyer sees a fixed message, the log the type
            record['status'] = 'error'
            record['error'] = f'The search could not run ({type(exc).__name__}). Check the worker setup.'

    origins = {f'http://{h}' for h in allowed_hosts}
    if public_origin:
        hosted = public_origin_parts(public_origin)
        allowed_hosts = (*allowed_hosts, urlsplit(hosted).netloc)
        origins.add(hosted)
    expected = passcode.encode('utf-8') if passcode else None

    def authorized(header: str | None) -> bool:
        if expected is None:
            return True
        scheme, _, value = (header or '').partition(' ')
        if scheme.lower() != 'basic':
            return False
        try:
            _, _, given = base64.b64decode(value.strip(), validate=True).decode('utf-8').partition(':')
        except (binascii.Error, UnicodeDecodeError):
            return False
        return secrets.compare_digest(given.encode('utf-8'), expected)

    @app.middleware('http')
    async def same_origin(request: Request, call_next):
        # A fixed Host list stops DNS rebinding; POSTs must come from this page itself.
        if request.headers.get('host') not in allowed_hosts:
            return JSONResponse({'detail': 'unknown host'}, status_code=403)
        if not authorized(request.headers.get('authorization')):
            return JSONResponse({'detail': 'passcode required'}, status_code=401,
                                headers={'WWW-Authenticate': 'Basic realm="TechScout demo", charset="UTF-8"',
                                         'Cache-Control': 'no-store'})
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
        refresh()
        if web_factory is None and agent_factory is None:
            shop_access()

    if refresh_catalog:
        # The first search queues behind this, so it neither fetches the catalogue nor loads the indexes.
        pool.submit(start_up)

    @app.get('/', response_class=HTMLResponse)
    def page():
        return PAGE

    @app.post('/api/runs')
    def start(body: RunRequest):
        text = body.text.strip()
        with lock:
            if any(r['status'] in ('queued', 'running') for r in runs.values()):
                raise HTTPException(429, 'A search is already running; wait for it to finish.')
            if body.follows is None:
                if len(text) < 3:
                    raise HTTPException(422, 'Describe what you are looking for.')
                turns, design = [dict(role='buyer', text=text)], body.design or 'A'
            else:
                # An answer to the question a finished search asked: a new run, linked to that one.
                earlier = runs.get(body.follows)
                answered = (earlier or {}).get('result') or {}
                if earlier is None or earlier['status'] != 'done' or answered.get('status') != 'clarify':
                    raise HTTPException(409, 'Only a search that finished with a question can take an answer.')
                if not text:
                    raise HTTPException(422, 'Type your answer.')
                if not stands_alone(text):
                    raise HTTPException(422, VAGUE_ANSWER)
                question = answered.get('question') or answered.get('message') or ''
                turns = [*earlier['turns'], dict(role='assistant', text=question), dict(role='buyer', text=text)]
                design = body.design or earlier['design']
            request_text = buyer_text(turns)
            if len(request_text) > MAX_CONVERSATION:
                raise HTTPException(422, 'This conversation is too long for one search; start a new search.')
            run_id = f'scout-{time.strftime("%Y%m%dT%H%M%S", time.gmtime())}-{uuid.uuid4().hex[:6]}'
            runs[run_id] = dict(status='queued', events=[], result=None, error=None, design=design, turns=turns,
                                follows=body.follows, started=time.time())
        request = dict(text=request_text, run_id=run_id, design=design,
                       **({'follows': body.follows} if body.follows else {}))
        pool.submit(work, run_id, request)
        return {'run_id': run_id, 'design': design, 'turns': turns}

    def saved_index() -> list[dict]:
        rows = []
        for folder in (runs_dir, runs_dir.parent / 'scout-eval'):
            for path in sorted(folder.rglob('*.json')) if folder.is_dir() else []:
                if path.name == 'summary.json':
                    continue
                try:
                    data = json.loads(path.read_text(encoding='utf-8'))
                except (OSError, ValueError):
                    continue
                if not isinstance(data, dict) or 'offers' not in data or 'request' not in data:
                    continue
                rows.append(dict(path=path, run_id=data.get('run_id'), text=str(data['request'].get('text', ''))[:120],
                                 status=data.get('status'), when=path.stat().st_mtime, data=data))
        rows.sort(key=lambda r: -r['when'])
        return rows[:200]

    @app.get('/api/saved')
    def saved_list():
        return [dict(index=i, run_id=r['run_id'], text=r['text'], status=r['status']) for i, r in enumerate(saved_index())]

    @app.get('/api/saved/{index}')
    def saved_one(index: int):
        rows = saved_index()  # looked up by position only: no path ever comes from the browser
        if not 0 <= index < len(rows):
            raise HTTPException(404, 'unknown saved run')
        return json.loads(rows[index]['path'].read_text(encoding='utf-8'))

    @app.get('/api/offers')
    def recent_offers():
        """Checked offers from finished searches, newest reading first, for the page's Offers list.

        Each is a past reading, dated by its evidence: the page shows it as found then, never as a current
        price or stock. Only directory shops' best matches and close alternatives with a price are listed (no
        buyer's link, nothing excluded or out of stock), once per listing and variant: its newest reading."""
        from app.scout.admission import classify
        found, seen = [], set()
        for index, row in enumerate(saved_index()):
            data = row['data']
            for offer in data.get('offers') or []:
                if (not isinstance(offer, dict) or offer.get('tier') not in OFFER_TIERS
                        or offer.get('outside_directory') or not offer.get('price')):
                    continue
                read_at = max((str(e.get('observed_at') or '') for e in offer.get('evidence') or []), default='')
                if not read_at:
                    continue   # no dated page evidence, nothing to show as found then
                key = (offer.get('url'), offer.get('variant'))
                found.append(dict({k: offer.get(k) for k in OFFER_FIELDS}, read_at=read_at, key=key,
                                  category=classify(f"{offer.get('title') or ''} {offer.get('variant') or ''}")[0],
                                  run_id=row['run_id'], request=row['text'], saved=index))
        found.sort(key=lambda o: o['read_at'], reverse=True)
        listed = []
        for offer in found:
            if offer['key'] in seen:
                continue
            seen.add(offer['key'])
            del offer['key']
            listed.append(offer)
        return listed[:MAX_OFFERS]

    @app.get('/api/runs/{run_id}')
    def poll(run_id: str):
        record = runs.get(run_id)
        if record is None:
            raise HTTPException(404, 'unknown run')
        return dict(status=record['status'], events=record['events'][-60:], result=record['result'],
                    error=record['error'], design=record['design'], turns=record['turns'], follows=record['follows'])

    if admin is not None:
        from app.scout import admin as console
        started_at = time.time()

        def server_status() -> dict:
            """Settings present (never their values), the catalogue check and whether a search is running."""
            catalog = state.get('catalog') or {}
            with lock:
                busy = any(r['status'] in ('queued', 'running') for r in runs.values())
            return dict(started_at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(started_at)), busy=busy,
                        provider_configured=bool(os.environ.get('OPENROUTER_API_KEY', '').strip()),
                        ledger_configured=bool(os.environ.get('TECHSCOUT_ACCOUNTING_URL', '').strip()),
                        catalog_configured=bool(os.environ.get(CATALOG_URL_ENV, '').strip()),
                        shops_source=shop_dir.source(),
                        catalog={k: catalog[k] for k in ('action', 'run_id', 'pinned', 'reason', 'error',
                                                         'directory_error') if k in catalog})

        def recent_runs() -> list[dict]:
            """This server's searches (running or finished) and saved runs, newest first, once per run id."""
            with lock:
                live = [dict(run_id=k, source='this server', when=time.strftime(
                            '%Y-%m-%dT%H:%M:%SZ', time.gmtime(r.get('started', started_at))),
                             design=r['design'], text=buyer_text(r['turns']), status=r['status'], error=r['error'],
                             result=r['result']) for k, r in runs.items()]
            seen = {r['run_id'] for r in live}
            saved = [dict(run_id=r['run_id'], source='saved', when=time.strftime('%Y-%m-%dT%H:%M:%SZ',
                                                                              time.gmtime(r['when'])),
                          design=None, text=r['text'], status='done', error=None, result=r['data'])
                     for r in saved_index() if r['run_id'] not in seen]
            return sorted(live + saved, key=lambda r: r['when'], reverse=True)

        console.install(app, admin, console.AdminData(server_status=server_status, recent_runs=recent_runs,
                                                       **(admin_sources or {})),
                        github=admin_github, sessions=admin_sessions)

    return app


# Colour tokens and brand mark from the retired React workspace (archive/react-ui: frontend/src/styles.css and App.tsx).
PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover,interactive-widget=resizes-content">
<meta name="color-scheme" content="light dark">
<title>TechScout demo</title>
<style>
:root{color-scheme:light;--bg:#f9f9fb;--side:#f0f1f5;--surface:#ffffff;--text:#161923;--muted:#646b78;--border:#e4e6ec;--accent:#315ef5;--accent-hover:#254bd1;--blue:#315ef5;--active:#e8edff;--avatar:#dce4ff;--warning-bg:#fff1d6;--warning-text:#75500c;--success-bg:#e5f4eb;--success-text:#18633c;--success-border:#b4d9c3;--error-bg:#fff0ef;--error-text:#a12624;--error-border:#edb9b5}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){color-scheme:dark;--bg:#14161b;--side:#1a1d24;--surface:#20242d;--text:#f0f1f5;--muted:#a4adbd;--border:#343a46;--blue:#9aafff;--active:#2b3659;--avatar:#293656;--warning-bg:#392c19;--warning-text:#f5cf88;--success-bg:#19382c;--success-text:#a3e2be;--success-border:#365b48;--error-bg:#3b2024;--error-text:#ffb4b2;--error-border:#74434a}}
:root[data-theme=dark]{color-scheme:dark;--bg:#14161b;--side:#1a1d24;--surface:#20242d;--text:#f0f1f5;--muted:#a4adbd;--border:#343a46;--blue:#9aafff;--active:#2b3659;--avatar:#293656;--warning-bg:#392c19;--warning-text:#f5cf88;--success-bg:#19382c;--success-text:#a3e2be;--success-border:#365b48;--error-bg:#3b2024;--error-text:#ffb4b2;--error-border:#74434a}
*,*::before,*::after{box-sizing:border-box}
html,body{margin:0;overscroll-behavior:none}
body{font:14px/1.5 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:var(--bg);color:var(--text);-webkit-tap-highlight-color:transparent}
button,input,textarea,select{font:inherit;color:inherit}
button{cursor:pointer;touch-action:manipulation}
button:disabled{opacity:.6;cursor:wait}
:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
[hidden]{display:none!important}
svg{display:block}
a{color:var(--blue)}
.icons{position:absolute;width:0;height:0;overflow:hidden}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap;border:0}
.skip-link{position:absolute;z-index:2;top:8px;left:8px;padding:9px 15px;background:var(--surface);color:var(--text);transform:translateY(-200%)}
.skip-link:focus{transform:none}
.frame{container:techscout/inline-size}
.app{display:flex;height:100vh;height:100dvh;overflow:hidden}
.side{flex:0 0 220px;display:flex;flex-direction:column;overflow:auto;padding:24px 13px 14px;background:var(--side);border-right:1px solid var(--border)}
.brand{display:flex;align-items:center;gap:9px;padding:0 8px;font-size:24px;letter-spacing:-1.5px;font-weight:750;white-space:nowrap;color:var(--text);text-decoration:none}
.brand-dot{color:var(--blue)}
.logo{display:grid;place-items:center;flex:none;width:32px;height:32px;border-radius:10px;background:var(--accent)}
.logo svg{width:100%;height:100%}
.tag{color:var(--muted);font-size:11px;margin:8px 8px 26px}
.new{display:flex;align-items:center;gap:9px;min-height:42px;margin-bottom:23px;padding:10px 12px;border:0;border-radius:10px;background:var(--accent);color:#fff;text-align:left;font-weight:600}
.new svg,.nav svg{width:17px;height:17px;flex:none}
.side-nav{display:grid;gap:4px}
.nav{display:flex;align-items:center;gap:11px;padding:10px 12px;min-height:42px;border:0;border-radius:9px;background:transparent;color:var(--muted);text-align:left}
a.nav{text-decoration:none}
.nav[aria-current=page]{background:var(--surface);color:var(--text);font-weight:650;box-shadow:0 1px 3px #0000000c}
.nav-label{color:var(--muted);margin:0 9px 8px;font-size:10px;font-weight:500;letter-spacing:1px;text-transform:uppercase}
.recent-label{margin-top:21px}
#recent{margin-bottom:16px}
.recent{display:block;width:100%;overflow:hidden;padding:7px 10px;border:0;border-radius:8px;background:transparent;text-align:start;color:var(--muted);text-overflow:ellipsis;white-space:nowrap;font-size:12px}
.guest{margin-top:auto;border-top:1px solid var(--border);padding:14px 6px 0;display:flex;align-items:center;gap:10px}
.avatar{display:grid;place-items:center;width:30px;height:30px;color:var(--blue);background:var(--avatar);border-radius:50%;font-weight:700}
.guest small{display:block;color:var(--muted)}
.main{flex:1;min-width:0;display:flex;flex-direction:column}
.top{height:65px;flex:none;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid var(--border);padding:0 24px}
.desktop-label{font-size:14px}
.top-right{display:flex;align-items:center;gap:12px}
.country{display:flex;align-items:center;gap:5px;color:var(--muted);font-size:11px;white-space:nowrap}
.country svg{width:16px;height:11px;border:1px solid var(--border);border-radius:2px}
.icon-btn{display:grid;place-items:center;width:34px;height:34px;padding:0;border:1px solid var(--border);border-radius:8px;background:var(--surface)}
.icon-btn svg{width:17px;height:17px}
.content{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain}
.mobile-brand,.mobile-nav{display:none}
.home{display:flex;flex-direction:column;justify-content:center;min-height:100%;width:min(100%,760px);margin:0 auto;padding:30px 26px 22px}
.hero{text-align:center}
.hero .logo{width:54px;height:54px;margin:0 auto 16px;border-radius:16px;box-shadow:0 8px 24px #315ef52b}
.hero h1{margin:8px 0;font-size:clamp(26px,4vw,36px);font-weight:680;line-height:1.16;letter-spacing:-1.4px}
.hero p{margin:0 0 24px;color:var(--muted);line-height:1.6}
.composer{display:flex;align-items:flex-end;gap:8px;border:1px solid var(--border);border-radius:17px;padding:8px 9px 8px 16px;background:var(--surface);box-shadow:0 4px 16px #00000006}
.composer:focus-within{border-color:var(--blue)}
.composer textarea{flex:1;min-width:0;min-height:44px;max-height:160px;padding:11px 0;border:0;background:transparent;outline:none;resize:none;line-height:1.45}
textarea::placeholder{color:var(--muted);opacity:1}
.send{display:grid;place-items:center;flex:none;width:40px;height:40px;border:0;border-radius:11px;color:#fff;background:var(--accent)}
.send svg{width:19px;height:19px}
.state{min-height:20px;margin:6px 4px 0;font-size:13px;color:var(--muted)}
.designs{display:flex;flex-wrap:wrap;justify-content:center;align-items:center;gap:7px;border:0;padding:0;margin:8px 0 0}
.designs legend{float:left;margin-right:4px;padding:0;font-size:11px;font-weight:700;color:var(--muted)}
.design{display:flex;gap:7px;align-items:center;border:1px solid var(--border);border-radius:30px;padding:5px 12px;background:var(--surface);font-size:12px;cursor:pointer}
.design input{accent-color:var(--accent);margin:0}.design small{color:var(--muted)}
.chips{display:flex;flex-wrap:wrap;justify-content:center;gap:7px;margin:16px 0 22px}
.chip{min-height:32px;padding:6px 13px;border:1px solid var(--border);border-radius:20px;background:var(--surface);font-size:12px}
.suggestions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.suggestion{display:flex;align-items:flex-start;flex-direction:column;gap:5px;padding:14px;border:1px solid var(--border);border-radius:13px;background:var(--surface);text-align:left}
.suggestion svg{width:18px;height:18px;color:var(--blue);margin-bottom:1px}
.suggestion small{color:var(--muted);line-height:1.4}
.disclaimer{margin:22px 0 0;text-align:center;color:var(--muted);font-size:11px;line-height:1.6}
.page{width:min(100%,900px);margin:0 auto;padding:28px}
.page h1{font-size:29px;line-height:1.2;letter-spacing:-1px;margin:0 0 8px}
.sub{margin:0 0 22px;color:var(--muted);line-height:1.6}
.settings-row{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:10px 0;padding:14px 18px;border:1px solid var(--border);border-radius:12px;background:var(--surface)}
.settings-row>span{min-width:0;overflow-wrap:anywhere}
.settings-row small{display:block;margin-top:3px;color:var(--muted)}
select{padding:6px 8px;border:1px solid var(--border);border-radius:8px;background:var(--side)}
.filters{justify-content:flex-start;margin:0 0 20px}
.chip[aria-pressed=true]{background:var(--accent);color:#fff;border-color:var(--accent)}
.found{font-size:11px;color:var(--muted);margin-top:6px}
.card-actions{display:flex;gap:8px}.card-actions>*{flex:1}
button.view{border:0;width:100%}
.empty{padding:45px 15px;text-align:center;color:var(--muted);line-height:1.7}
.chat{width:min(100%,820px);margin:0 auto;padding:24px 26px}
.bubble{width:fit-content;max-width:85%;margin:0 0 10px auto;padding:12px 15px;border-radius:18px 18px 4px 18px;background:var(--accent);color:#fff;overflow-wrap:anywhere;white-space:pre-wrap}
.asked{width:fit-content;max-width:85%;margin:0 0 10px;padding:12px 15px;border-radius:18px 18px 18px 4px;background:var(--side);overflow-wrap:anywhere;white-space:pre-wrap}
.asked .who{display:block;font-size:11px;font-weight:700;letter-spacing:.6px;text-transform:uppercase;color:var(--muted)}
.answer{margin:22px 0 28px;line-height:1.6}
.answer-head{display:flex;align-items:center;gap:9px;margin-bottom:11px}
.answer-head .logo{width:28px;height:28px;border-radius:9px}
.pill{display:inline-block;padding:2px 9px;border:1px solid var(--border);border-radius:20px;color:var(--muted);font-size:11px}
details.progress{border:1px solid var(--border);border-radius:12px;background:var(--surface);padding:10px 14px;margin-bottom:14px}
details.progress summary{cursor:pointer;font-weight:600;font-size:13px}
.ev{font-size:13px;color:var(--muted);margin:4px 0}.ev b{color:var(--text)}
.msg{white-space:pre-wrap;overflow-wrap:anywhere}
.note{margin:14px 0;padding:12px 15px;border:1px solid var(--border);border-radius:12px;background:var(--surface)}
.bad-panel{background:var(--error-bg);color:var(--error-text);border-color:var(--error-border)}
.answer h2{font-size:16px;letter-spacing:-.3px;margin:22px 0 10px}
.cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.card{display:flex;flex-direction:column;min-width:0;padding:14px;border:1px solid var(--border);border-radius:14px;background:var(--surface);overflow-wrap:anywhere}
.art{height:96px;display:grid;place-items:center;background:var(--side);border-radius:10px;margin-bottom:12px}
.art svg{width:min(100px,90%);height:72px}
.card .shop{font-weight:700;font-size:14px}
.card .title{color:var(--muted);font-size:13px;line-height:1.4;margin-top:2px}
.price{margin-top:12px;font-size:24px;letter-spacing:-1px;font-weight:700}
.basis{font-size:11px;color:var(--muted)}
.badges{margin:10px 0 4px;display:flex;gap:6px;flex-wrap:wrap}
.b{font-size:11px;border-radius:99px;padding:2px 9px;border:1px solid var(--border);background:var(--side)}
.b.ok{background:var(--success-bg);color:var(--success-text);border-color:var(--success-border)}
.b.warn{background:var(--warning-bg);color:var(--warning-text);border-color:var(--warning-bg)}
.b.bad{background:var(--error-bg);color:var(--error-text);border-color:var(--error-border)}
ul.gaps{margin:6px 0 0 18px;padding:0;font-size:12px;color:var(--warning-text)}
.meta{font-size:11px;color:var(--muted);margin-top:8px;flex:1}
.view{display:block;margin-top:12px;padding:9px;border-radius:8px;background:var(--side);color:var(--text);text-align:center;text-decoration:none;font-weight:600;font-size:13px}
.foot{font-size:12px;color:var(--muted);margin-top:18px}
.chat-bottom{flex:none;padding:12px 24px;border-top:1px solid var(--border)}
.chat-bottom>*{width:min(100%,770px);margin-left:auto;margin-right:auto}
.hint{margin-bottom:8px;font-size:12px;color:var(--muted)}
@media(hover:hover) and (pointer:fine){.nav:hover,button.recent:hover,.icon-btn:hover,.view:hover{background:var(--active)}.chip:hover,.suggestion:hover,.design:hover{border-color:var(--blue)}.new:hover,.send:hover{background:var(--accent-hover)}}
@container techscout (max-width:640px){
.side,.desktop-label,.country{display:none}
.top{height:calc(56px + env(safe-area-inset-top,0px));padding:env(safe-area-inset-top,0px) 16px 0}
.icon-btn{width:44px;height:44px}
.mobile-brand{display:flex;padding:0;font-size:19px;letter-spacing:-.8px}
.home{padding:22px 16px 20px}
.hero .logo{width:46px;height:46px;margin-bottom:12px;border-radius:14px}
.hero h1{font-size:29px}
.composer textarea{font-size:16px}
.send{width:44px;height:44px}
.chip{min-height:38px}
.suggestion{padding:11px}
.suggestions{gap:8px}
.mobile-nav{display:flex;flex:none;justify-content:space-around;border-top:1px solid var(--border);background:var(--surface);padding:4px 3px calc(7px + env(safe-area-inset-bottom,0px))}
.mobile-nav button{display:flex;align-items:center;justify-content:center;flex-direction:column;gap:3px;width:24%;min-height:46px;padding:4px;background:none;color:var(--muted);border:0;border-radius:9px;font-size:11px}
.mobile-nav button[aria-current=page]{color:var(--blue);font-weight:700}
.mobile-nav svg{width:21px;height:21px}
.page{padding:22px 16px}
.chat{padding:18px 16px}
.cards{grid-template-columns:1fr}
.chat-bottom{padding:8px 12px}
.bubble,.asked{max-width:100%}
}
</style></head><body>
<svg class="icons" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false"><defs>
<symbol id="compass" viewBox="0 0 64 64"><circle cx="32" cy="32" r="20" fill="none" stroke="white" stroke-width="2" opacity=".5"/><path d="M32 8V16 M32 48V56 M8 32H16 M48 32H56" stroke="white" stroke-width="2.5" stroke-linecap="round"/><path d="M20 34L44 19L35 43L29 35Z" fill="white"/></symbol>
<symbol id="i-scout" viewBox="0 0 24 24"><path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5Z"/></symbol>
<symbol id="i-offers" viewBox="0 0 24 24"><path d="m20 13-7 7a2 2 0 0 1-3 0l-7-7V3h10l7 7a2 2 0 0 1 0 3Z"/><circle cx="7.5" cy="7.5" r="1"/></symbol>
<symbol id="i-history" viewBox="0 0 24 24"><path d="M3 12a9 9 0 1 0 3-6.7L3 8m0-5v5h5m4-1v5l3 2"/></symbol>
<symbol id="i-settings" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="8"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2"/></symbol>
<symbol id="i-shield" viewBox="0 0 24 24"><path d="M12 3 5 6v6c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6Z"/></symbol>
<symbol id="i-plus" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></symbol>
<symbol id="i-send" viewBox="0 0 24 24"><path d="M12 19V5m-6 6 6-6 6 6" stroke-width="2"/></symbol>
<symbol id="i-sun" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></symbol>
<symbol id="i-moon" viewBox="0 0 24 24"><path d="M21 13a9 9 0 1 1-10-10 7 7 0 0 0 10 10Z"/></symbol>
<symbol id="i-laptop" viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="12" rx="2"/><path d="m4 16-2 4h20l-2-4"/></symbol>
<symbol id="i-phone" viewBox="0 0 24 24"><rect x="6" y="2" width="12" height="20" rx="2"/><path d="M11 18h2"/></symbol>
<symbol id="i-audio" viewBox="0 0 24 24"><path d="M4 15v-3a8 8 0 0 1 16 0v3"/><rect x="3" y="14" width="4" height="7" rx="2"/><rect x="17" y="14" width="4" height="7" rx="2"/></symbol>
<symbol id="i-monitor" viewBox="0 0 24 24"><rect x="2" y="3" width="20" height="13" rx="2"/><path d="M8 21h8m-4-5v5"/></symbol>
<symbol id="p-laptop" viewBox="0 0 100 75"><rect x="18" y="9" width="64" height="45" rx="3" fill="#a5adbe"/><rect x="21" y="12" width="58" height="39" rx="1" fill="#344361"/><path d="M18 54h64l12 8H6z" fill="#a5adbe"/></symbol>
<symbol id="p-phone" viewBox="0 0 100 75"><rect x="34" y="3" width="32" height="65" rx="6" fill="#596780"/><rect x="37" y="6" width="26" height="59" rx="4" fill="#b8c9ee"/><rect x="44" y="8" width="12" height="4" rx="2" fill="#273247"/></symbol>
<symbol id="p-tablet" viewBox="0 0 100 75"><rect x="24" y="4" width="52" height="67" rx="6" fill="#596780"/><rect x="28" y="8" width="44" height="59" rx="3" fill="#b8c9ee"/></symbol>
<symbol id="p-audio" viewBox="0 0 100 75"><path d="M23 43V31a27 27 0 0 1 54 0v12" stroke="#606c80" stroke-width="7" fill="none"/><rect x="18" y="32" width="16" height="29" rx="7" fill="#929db2"/><rect x="66" y="32" width="16" height="29" rx="7" fill="#929db2"/></symbol>
<symbol id="p-monitor" viewBox="0 0 100 75"><rect x="9" y="5" width="82" height="48" rx="3" fill="#68758b"/><rect x="12" y="8" width="76" height="42" fill="#9aafd8"/><path d="M47 53h6v12h17v4H30v-4h17z" fill="#68758b"/></symbol>
</defs></svg>
<a class="skip-link" href="#content">Skip to content</a>
<div class="frame"><div class="app" id="app">
<aside class="side" aria-label="TechScout sidebar">
<a class="brand" href="/" aria-label="TechScout demo home"><span class="logo"><svg aria-hidden="true"><use href="#compass"/></svg></span><span>techscout<span class="brand-dot">.</span></span></a>
<p class="tag">Better tech. Smarter buys.</p>
<button class="new" type="button" data-new><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><use href="#i-plus"/></svg>New search</button>
<h2 class="nav-label">Workspace</h2>
<nav class="side-nav" aria-label="Pages">
<button class="nav" type="button" data-page="scout"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><use href="#i-scout"/></svg>Ask Scout</button>
<button class="nav" type="button" data-page="offers"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><use href="#i-offers"/></svg>Offers</button>
<button class="nav" type="button" data-page="history"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><use href="#i-history"/></svg>History</button>
<button class="nav" type="button" data-page="settings"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><use href="#i-settings"/></svg>Settings</button>
<a class="nav" id="team-link" href="/admin" hidden><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><use href="#i-shield"/></svg>Team console</a>
</nav>
<h2 class="nav-label recent-label">Recent searches</h2>
<div id="recent"><span class="recent">No searches yet</span></div>
<div class="guest"><span class="avatar" aria-hidden="true">G</span><span><strong>Guest</strong><small>Scout demo · Lebanese shops</small></span></div>
</aside>
<main class="main">
<header class="top">
<strong class="desktop-label" id="page-label">Ask Scout</strong>
<a class="brand mobile-brand" href="/" aria-label="TechScout demo home"><span>techscout<span class="brand-dot">.</span></span></a>
<div class="top-right">
<span class="country"><svg aria-hidden="true" viewBox="0 0 30 20"><path fill="#fff" d="M0 0h30v20H0z"/><path fill="#d92532" d="M0 0h30v5H0zm0 15h30v5H0z"/><path fill="#15834b" d="m15 5 3 3h-1.5l3.5 2.5h-2.5l3 2.5H16v2h-2v-2H9.5l3-2.5H10L13.5 8H12z"/></svg>Lebanon · USD</span>
<button class="icon-btn" id="phone-new" type="button" data-new aria-label="New search" hidden><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><use href="#i-plus"/></svg></button>
<button class="icon-btn" id="theme-toggle" type="button" aria-label="Switch to dark mode"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><use href="#i-moon"/></svg></button>
</div>
</header>
<div class="content" id="content" tabindex="-1">
<section class="home" id="view-home" aria-labelledby="home-title">
<div class="hero"><span class="logo"><svg aria-hidden="true"><use href="#compass"/></svg></span>
<h1 id="home-title" tabindex="-1">Find better tech.</h1>
<p>Meet Scout, your AI shopping assistant.<br>Compare verified prices from Lebanese retailers.</p></div>
<form id="f" class="composer" aria-label="Your search"><label class="sr-only" for="text">What are you looking for?</label>
<textarea id="text" dir="auto" rows="1" placeholder="Tell me what you're looking for..." required maxlength="1500" enterkeyhint="send"></textarea>
<button id="go" class="send" type="submit" aria-label="Search"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><use href="#i-send"/></svg></button></form>
<div id="state" class="state" role="status"></div>
<fieldset class="designs"><legend>Design</legend>
<label class="design"><input type="radio" name="design" value="A" checked> A · tool loop <small>one agent searches and opens listings</small></label>
<label class="design"><input type="radio" name="design" value="C"> C · team <small>an orchestrator directs search and verifier agents</small></label></fieldset>
<div class="chips" aria-label="Start with a category">
<button class="chip" type="button" data-fill="A new phone ">Phones</button>
<button class="chip" type="button" data-fill="A new laptop ">Laptops</button>
<button class="chip" type="button" data-fill="A new tablet ">Tablets</button>
<button class="chip" type="button" data-fill="A monitor ">Monitors</button>
<button class="chip" type="button" data-fill="New headphones ">Headphones &amp; earbuds</button></div>
<div class="suggestions">
<button class="suggestion" type="button" data-fill="Sony WH-CH520 headphones under $50"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><use href="#i-audio"/></svg><strong>Compare one model</strong><small>Sony WH-CH520 headphones under $50</small></button>
<button class="suggestion" type="button" data-fill="A new laptop for university, 16GB RAM, under $700"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><use href="#i-laptop"/></svg><strong>Find my next laptop</strong><small>A new laptop for university, 16GB RAM, under $700</small></button>
<button class="suggestion" type="button" data-fill="A new phone for photos and WhatsApp, under $400"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><use href="#i-phone"/></svg><strong>Upgrade my phone</strong><small>A new phone for photos and WhatsApp, under $400</small></button>
<button class="suggestion" type="button" data-fill="A 27 inch monitor for office work, up to $200"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><use href="#i-monitor"/></svg><strong>Pick a monitor</strong><small>A 27 inch monitor for office work, up to $200</small></button></div>
<p class="disclaimer">Prices are the shops' listed prices, before VAT and delivery. Each offer is checked against the shop's own page in the same search, and you buy on the shop's own site.</p>
</section>
<section class="chat" id="view-chat" aria-labelledby="chat-title" hidden>
<h1 id="chat-title" class="sr-only" tabindex="-1">Scout conversation</h1>
<div id="conv" aria-label="Conversation"></div>
<article class="answer" aria-label="Scout reply">
<div class="answer-head"><span class="logo"><svg aria-hidden="true"><use href="#compass"/></svg></span><strong>Scout</strong><span class="pill" id="which"></span></div>
<details class="progress" id="progress-box" open><summary id="progress-sum">Starting...</summary><div id="progress"></div></details>
<div id="answer"></div>
</article>
</section>
<section class="page" id="view-offers" aria-labelledby="offers-title" hidden>
<span class="pill">Found in earlier searches</span>
<h1 id="offers-title" tabindex="-1">Offers</h1>
<p class="sub">Offers TechScout checked in earlier searches on this server, newest first. Each price and stock status is as read on the date shown and may have changed since: open the shop's page or run a new search before buying. Prices are listed prices, before VAT and delivery.</p>
<div class="chips filters" role="group" aria-label="Filter offers">
<button class="chip" type="button" data-filter="" aria-pressed="true">All</button>
<button class="chip" type="button" data-filter="phones" aria-pressed="false">Phones</button>
<button class="chip" type="button" data-filter="laptops" aria-pressed="false">Laptops</button>
<button class="chip" type="button" data-filter="tablets" aria-pressed="false">Tablets</button>
<button class="chip" type="button" data-filter="monitors" aria-pressed="false">Monitors</button>
<button class="chip" type="button" data-filter="audio" aria-pressed="false">Headphones &amp; earbuds</button></div>
<p class="sr-only" id="offers-count" role="status"></p>
<div id="offer-list"><div class="empty">Loading...</div></div>
</section>
<section class="page" id="view-history" aria-labelledby="history-title" hidden>
<h1 id="history-title" tabindex="-1">Search history</h1>
<p class="sub">Searches finished on this server, newest first. Opening one replays it, so it also works without internet; shop prices and stock may have changed since it ran.</p>
<div id="saved-list"><div class="empty">Loading...</div></div>
</section>
<section class="page" id="view-settings" aria-labelledby="settings-title" hidden>
<h1 id="settings-title" tabindex="-1">Settings</h1>
<p class="sub">How this demo works.</p>
<div class="settings-row"><span><strong>Appearance</strong><small>Choose your preferred theme</small></span><select id="theme" aria-label="Appearance"><option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option></select></div>
<div class="settings-row"><span><strong>Prices</strong><small>The shops' listed prices in USD, before VAT and delivery</small></span><span>USD</span></div>
<div class="settings-row"><span><strong>Shops</strong><small>Lebanese shops in TechScout's directory. You buy on the shop's own site.</small></span><span>Lebanon</span></div>
<div class="settings-row"><span><strong>Products</strong><small>Phones, laptops, tablets, monitors, and headphones and earbuds</small></span><span>5 categories</span></div>
<div class="settings-row"><span><strong>Account</strong><small>The demo keeps no account; finished searches are kept on the server for replay</small></span><span>Guest</span></div>
<div class="settings-row" id="team-row" hidden><span><strong>Team console</strong><small>For the TechScout team: shops to review, health, searches and spend. GitHub sign-in.</small></span><a href="/admin">Open</a></div>
</section>
</div>
<div class="chat-bottom" id="chat-bottom" hidden>
<p class="hint" id="reply-help" hidden>The new search reads your first message and this answer, not the question, so write an answer that makes sense on its own. A bare "yes" or "the first one" is not enough.</p>
<form id="f2" class="composer" aria-label="Message Scout"><label class="sr-only" for="reply" id="reply-label">New search</label>
<textarea id="reply" dir="auto" rows="1" maxlength="1500" required enterkeyhint="send" aria-describedby="reply-help"></textarea>
<button id="go2" class="send" type="submit" aria-label="Send"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><use href="#i-send"/></svg></button></form>
<div id="state2" class="state" role="status"></div>
</div>
<nav class="mobile-nav" aria-label="Pages">
<button type="button" data-page="scout"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><use href="#i-scout"/></svg>Scout</button>
<button type="button" data-page="offers"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><use href="#i-offers"/></svg>Offers</button>
<button type="button" data-page="history"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><use href="#i-history"/></svg>History</button>
<button type="button" data-page="settings"><svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><use href="#i-settings"/></svg>Settings</button>
</nav>
</main></div></div>
<script>
const $=id=>document.getElementById(id);
function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined&&text!==null)e.textContent=String(text);return e}
function link(url,label){if(!/^https:\/\//.test(url||''))return el('span','',label);const a=el('a','',label);a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a}
function badge(text,kind){return el('span','b '+kind,text)}
function sym(id,cls){const ns='http://www.w3.org/2000/svg';const s=document.createElementNS(ns,'svg');s.setAttribute('aria-hidden','true');if(cls)s.setAttribute('class',cls);const u=document.createElementNS(ns,'use');u.setAttribute('href','#'+id);s.appendChild(u);return s}
const DESIGNS={A:'Design A (tool loop)',C:'Design C (team)'};
const STAGES={plan:'Read the request',search:'Searched the shops',choose:'Chose listings to open',open:'Opened listings',verify:'Checked listings',review:'Reviewed the checked offers',second_round:'Searching again'};
const PAGES={home:'Ask Scout',chat:'Ask Scout',offers:'Offers',history:'History',settings:'Settings'};
let offerFilter='',offerList=null;
const NEW_PLACEHOLDER='Start a new search...';
let timer=null,seen=0,planShown=false,follows=null,followDesign=null;
// Appearance: System follows the device; the header button picks light or dark outright.
const dark=matchMedia('(prefers-color-scheme: dark)');
function isDark(t){return t==='dark'||(t!=='light'&&dark.matches)}
function applyTheme(t){if(t==='light'||t==='dark')document.documentElement.dataset.theme=t;else delete document.documentElement.dataset.theme;
 $('theme').value=t;const next=isDark(t)?'light':'dark';const b=$('theme-toggle');b.setAttribute('aria-label','Switch to '+next+' mode');b.title='Switch to '+next+' mode';
 b.querySelector('use').setAttribute('href',isDark(t)?'#i-sun':'#i-moon')}
function setTheme(t){applyTheme(t);try{localStorage.setItem('techscout-theme',t)}catch(e){}}
let theme='system';try{theme=localStorage.getItem('techscout-theme')||'system'}catch(e){}
if(theme!=='light'&&theme!=='dark')theme='system';applyTheme(theme);
// The team console marks a browser after a team member signs in there (app/scout/admin.py). Only those browsers
// show its link; the sign-in, not this marker, decides who gets in.
let team=false;try{team=localStorage.getItem('techscout-team')==='1'}catch(e){}
if(team){$('team-link').hidden=false;$('team-row').hidden=false}
$('theme').addEventListener('change',()=>setTheme($('theme').value));
$('theme-toggle').addEventListener('click',()=>setTheme(isDark($('theme').value)?'light':'dark'));
dark.addEventListener('change',()=>applyTheme($('theme').value));
function show(view,focus){for(const v of ['home','chat','offers','history','settings'])$('view-'+v).hidden=v!==view;
 const page=view==='home'||view==='chat'?'scout':view;
 for(const b of document.querySelectorAll('[data-page]')){if(b.dataset.page===page)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')}
 $('page-label').textContent=PAGES[view];$('chat-bottom').hidden=view!=='chat';$('phone-new').hidden=view!=='chat';
 $('content').scrollTop=0;if(view==='history')loadSaved();if(view==='offers')loadOffers();
 const t=focus===false?null:document.querySelector('#view-'+view+' h1');if(t)t.focus({preventScroll:true})}
function grow(t){t.style.height='auto';t.style.height=Math.min(t.scrollHeight,160)+'px'}
for(const t of [$('text'),$('reply')]){t.addEventListener('input',()=>grow(t));
 t.addEventListener('keydown',ev=>{if(ev.key==='Enter'&&!ev.shiftKey&&!ev.isComposing){ev.preventDefault();t.form.requestSubmit()}})}
try{const q=new URLSearchParams(location.hash.slice(1)).get('q');if(q){$('text').value=q.slice(0,1500);history.replaceState(null,'',location.pathname)}}catch(e){}
function design(){const c=document.querySelector('input[name=design]:checked');return c?c.value:'A'}
function detail(j){const d=j&&j.detail;return typeof d==='string'?d:Array.isArray(d)?'Check your text: 1 to 1500 characters.':''}
function replyMode(runId,d){follows=runId;followDesign=d;const r=$('reply');
 if(runId){r.placeholder="Answer in a full sentence, e.g. 'Used is fine, up to $40'";$('reply-label').textContent='Your answer';$('reply-help').hidden=false;$('go2').setAttribute('aria-label','Answer and search again')}
 else{r.placeholder=NEW_PLACEHOLDER;$('reply-label').textContent='New search';$('reply-help').hidden=true;$('go2').setAttribute('aria-label','Search')}}
function conversation(turns){const box=$('conv');box.textContent='';
 for(const t of turns||[]){if(t.role==='buyer'){const d=el('div','bubble');d.dir='auto';d.appendChild(el('span','sr-only','You: '));d.appendChild(document.createTextNode(t.text));box.appendChild(d)}
  else{const d=el('div','asked');d.dir='auto';d.appendChild(el('span','who','TechScout asked'));d.appendChild(el('div','msg',t.text));box.appendChild(d)}}}
function clearAnswer(){$('answer').textContent='';$('progress').textContent='';seen=0;planShown=false}
async function loadSaved(){let list=[];try{list=await (await fetch('/api/saved')).json()}catch(e){}
 const recent=$('recent');recent.textContent='';
 if(!list.length)recent.appendChild(el('span','recent','No searches yet'));
 for(const x of list.slice(0,5)){const b=el('button','recent',x.text);b.type='button';b.dir='auto';b.title=x.text;b.addEventListener('click',()=>replay(x.index));recent.appendChild(b)}
 const box=$('saved-list');box.textContent='';
 if(!list.length){const e=el('div','empty','Finished searches will appear here.');box.appendChild(e);return}
 for(const x of list){const row=el('div','settings-row');const s=el('span');const t=el('strong','',x.text);t.dir='auto';s.appendChild(t);s.appendChild(el('small','',(x.status||'')+(x.run_id?' · '+x.run_id:'')));
  const b=el('button','chip','Open');b.type='button';b.setAttribute('aria-label','Open '+x.text);b.addEventListener('click',()=>replay(x.index));row.appendChild(s);row.appendChild(b);box.appendChild(row)}}
async function replay(index){let j;try{j=await (await fetch('/api/saved/'+index)).json()}catch(e){return}
 replyMode(null);clearAnswer();$('progress-box').hidden=true;$('which').textContent='Replay';
 conversation(j.conversation||[{role:'buyer',text:(j.request||{}).text||''}]);show('chat');
 $('answer').appendChild(el('div','note','Replay of saved run '+j.run_id+' - shop prices and stock may have changed since it ran.'));render(j,{live:false})}
function busy(on){$('go').disabled=on;$('go2').disabled=on}
async function start(body,refused){
 busy(true);let r,j;
 try{r=await fetch('/api/runs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});j=await r.json()}
 catch(e){busy(false);refused('Could not reach the demo server.');return}
 if(!r.ok){busy(false);refused(detail(j)||'Could not start the search.');return}
 replyMode(null);$('reply').value='';grow($('reply'));$('state').textContent='';$('state2').textContent='';
 conversation(j.turns);clearAnswer();$('which').textContent=DESIGNS[j.design]||'';
 $('progress-box').hidden=false;$('progress-box').open=true;$('progress-sum').textContent='Starting...';show('chat',false);
 timer=setInterval(()=>poll(j.run_id),1500)}
$('f').addEventListener('submit',ev=>{ev.preventDefault();$('state').textContent='Starting...';start({text:$('text').value,design:design()},m=>{$('state').textContent=m})});
$('f2').addEventListener('submit',ev=>{ev.preventDefault();const v=$('reply').value;if(!v.trim())return;$('state2').textContent='Starting...';
 start(follows?{text:v,follows:follows,design:followDesign}:{text:v,design:design()},m=>{$('state2').textContent=m})});
document.addEventListener('click',ev=>{const b=ev.target.closest('button');if(!b)return;
 if(b.hasAttribute('data-new')){replyMode(null);$('text').value='';grow($('text'));$('state').textContent='';show('home',false);$('text').focus()}
 else if(b.dataset.page)show(b.dataset.page==='scout'?($('conv').childElementCount?'chat':'home'):b.dataset.page);
 else if(b.dataset.filter!==undefined){offerFilter=b.dataset.filter;for(const c of document.querySelectorAll('[data-filter]'))c.setAttribute('aria-pressed',String(c===b));showOffers()}
 else if(b.dataset.fill!==undefined){const t=$('text');t.value=b.dataset.fill;grow(t);t.focus();t.setSelectionRange(t.value.length,t.value.length)}});
function stageText(e){
 if(e.stage==='plan')return [e.status,e.brief?'brief: '+e.brief:'',(e.requirements||[]).length?'requirements: '+e.requirements.join(', '):'',(e.queries||[]).length?'queries: '+e.queries.join(', '):''].filter(Boolean).join('; ');
 if(e.stage==='search')return e.queries+' searches, '+e.leads+' leads from '+(e.shops_with_leads||0)+' shops';
 if(e.stage==='choose')return e.chosen+' listings from '+e.shops+' shops, picked by '+(e.by==='search_agent'?'the search agent':'code');
 if(e.stage==='open')return e.opened+' of '+e.asked+' listings read'+(e.slowed?', '+e.slowed+' shops asked us to slow down':'');
 if(e.stage==='verify')return e.judged+' listings judged in '+e.calls+' verifier calls';
 if(e.stage==='review')return e.action||'no decision';
 if(e.stage==='second_round')return (e.queries||[]).join(', ');
 return ''}
function eventLine(e){const d=el('div','ev');
 if(e.kind==='turn'){d.appendChild(el('b','','Step '+e.turn+' ('+e.at_s+' s): '));d.appendChild(document.createTextNode(e.notes||''))}
 else if(e.kind==='results'){d.textContent=e.results.map(x=>x.error?(x.tool+' '+(x.target||'')+': '+x.error):x.tool==='search'?('search "'+x.target+'": '+x.hits+' leads from '+x.shops+' shops'):x.tool==='open'?('opened '+(x.shop||'')+': '+(x.target||'')+(x.price?' ($'+x.price+')':'')):(x.tool+' '+(x.target||''))).join(' | ')}
 else if(e.kind==='stage'){if(e.stage==='plan')planShown=true;d.appendChild(el('b','',(STAGES[e.stage]||e.stage)+' ('+e.at_s+' s)'));const t=stageText(e);if(t)d.appendChild(document.createTextNode(': '+t))}
 return d}
async function poll(id){let j;try{const r=await fetch('/api/runs/'+id);j=await r.json()}catch(e){return}
 for(const e of j.events.slice(seen))$('progress').appendChild(eventLine(e));seen=j.events.length;
 $('progress-sum').textContent=j.status==='running'?'Searching with '+(DESIGNS[j.design]||'the scout')+'... '+seen+' updates':j.status==='queued'?'Starting...':'How Scout searched ('+seen+' updates)';
 // The team's first stage reaches the page only in the finished result, so it is added at the top then.
 const plan=j.result&&(j.result.turns||[]).find(t=>t.stage==='plan');if(plan&&!planShown)$('progress').prepend(eventLine(Object.assign({},plan,{kind:'stage'})));
 if(j.status==='done'||j.status==='error'){clearInterval(timer);timer=null;busy(false);$('progress-box').open=false;loadSaved();
  if(j.error){$('answer').appendChild(el('div','note bad-panel',j.error))}else{render(j.result,{live:true,runId:id,design:j.design})}}}
function art(o){const t=((o.title||'')+' '+(o.variant||'')).toLowerCase();
 if(/ipad|tablet|\btab\b|\bpad\b|matepad/.test(t))return 'p-tablet';if(/monitor|display/.test(t))return 'p-monitor';
 if(/headphone|earbud|buds|airpods|headset|earphone|wh-|wf-/.test(t))return 'p-audio';
 if(/laptop|notebook|macbook|thinkpad|ideapad|vivobook|zenbook|legion|inspiron|pavilion|aspire/.test(t))return 'p-laptop';
 if(/phone|iphone|galaxy|redmi|pixel|xiaomi|honor|oppo|vivo|realme/.test(t))return 'p-phone';return null}
function card(o,found){const c=el('article','card');const a=art(o);if(a){const f=el('div','art');f.appendChild(sym(a));c.appendChild(f)}
   c.appendChild(el('div','shop',o.shop));c.appendChild(el('div','title',o.title+(o.variant&&o.variant!=='Default Title'?' - '+o.variant:'')));
   c.appendChild(el('div','price',o.price?(o.currency||'')+' '+o.price:'No price'));c.appendChild(el('div','basis',o.price?(found?'listed price on '+day(o.read_at)+', before VAT and delivery':'listed price, before VAT and delivery'):'the shop shows no price'));
   const bs=el('div','badges');
   if(o.outside_directory)bs.appendChild(badge('Unreviewed seller','bad'));if(o.complete)bs.appendChild(badge('Fully checked','ok'));bs.appendChild(badge(o.in_stock===true?(found?'In stock when read':'In stock online'):o.in_stock===false?(found?'Out of stock when read':'Out of stock'):'Stock not published',o.in_stock===true?'ok':o.in_stock===false?'bad':'warn'));
   bs.appendChild(badge(o.condition==='new'?'New (stated by shop)':o.condition==='unknown'?'Condition not stated':o.condition,o.condition==='new'?'ok':o.condition==='unknown'?'warn':'bad'));
   bs.appendChild(badge(o.identity==='exact'?'Exact match':o.identity==='near'?'Close alternative':'Different product',o.identity==='exact'?'ok':'warn'));c.appendChild(bs);
   if(o.identity_reason&&o.identity!=='exact')c.appendChild(el('div','title',"Assistant's note (not a checked fact): "+o.identity_reason));
   if((o.gaps||[]).length){const ul=el('ul','gaps');for(const g of o.gaps)ul.appendChild(el('li','',g));c.appendChild(ul)}
   if((o.downgrades||[]).length)c.appendChild(el('div','meta','Checks: '+o.downgrades.join('; ')));
   const mt=el('div','meta',o.seller_basis);for(const ev of o.evidence||[]){mt.appendChild(document.createTextNode(' - read '+ev.observed_at+' ('+ev.source+')'))}c.appendChild(mt);
   const go=link(o.url,'Open at '+o.shop);go.classList.add('view');if(found){c.appendChild(el('div','found','Found '+day(o.read_at)+' in the search “'+o.request+'”. Price and stock may have changed since.'));const row=el('div','card-actions');row.appendChild(go);const r=el('button','view','Replay search');r.type='button';r.addEventListener('click',()=>replay(o.saved));row.appendChild(r);c.appendChild(row)}else c.appendChild(go);return c}
function day(iso){const d=new Date(iso);return isNaN(d)?String(iso||'').slice(0,10):d.toLocaleDateString(undefined,{day:'numeric',month:'short',year:'numeric'})}
async function loadOffers(){try{offerList=await (await fetch('/api/offers')).json()}catch(e){offerList=offerList||[]}showOffers()}
function showOffers(){const box=$('offer-list');box.textContent='';const items=(offerList||[]).filter(o=>!offerFilter||o.category===offerFilter);
 $('offers-count').textContent=items.length+(items.length===1?' offer':' offers');
 if(!items.length){box.appendChild(el('div','empty',offerList&&offerList.length?'No offers in this category yet. Search for one on Ask Scout.':'Offers checked in your searches will appear here.'));return}
 const cards=el('div','cards');for(const o of items)cards.appendChild(card(o,true));box.appendChild(cards)}
function render(r,ctx){const box=$('answer');const p=el('div');
 const checked=(r.warnings||[]).some(w=>w.includes('not verified'))||r.fallback;
 p.appendChild(el('div','ev',r.status==='clarify'?'TechScout needs one more detail':checked?'Summary of the checked offers':"Assistant's summary - the offer cards below are the checked facts"));
 const m=el('div','msg',r.message);m.dir='auto';p.appendChild(m);
 if(r.question&&r.status!=='clarify')p.appendChild(el('p','','Question: '+r.question));
 for(const w of r.warnings||[])p.appendChild(el('p','ev','Note: '+w));box.appendChild(p);
 if(r.status==='clarify'){if(ctx.live){if(r.question&&r.question!==r.message){const q=el('p','',r.question);q.dir='auto';q.style.fontWeight='700';box.appendChild(q)}replyMode(ctx.runId,ctx.design);setTimeout(()=>$('reply').focus(),0)}
  else box.appendChild(el('div','note ev','The scout asked: '+(r.question||r.message)+' (answers are taken in live searches only)'))}
 const groups=[['best','Best matches'],['alternative','Close alternatives'],['unavailable','Checked but out of stock'],['buyer_listing','Your link: a seller TechScout has not reviewed'],['rejected','Checked and excluded']];
 for(const [tier,label] of groups){const items=(r.offers||[]).filter(o=>o.tier===tier);if(!items.length)continue;box.appendChild(el('h2','',label));
  if(tier==='buyer_listing')box.appendChild(el('p','ev','Not a recommendation. This seller is outside the shop directory: its merchant, location and stock have not been checked. Its price and stock are as read from the page in this search.'));const cards=el('div','cards');
  for(const o of items)cards.appendChild(card(o));
  box.appendChild(cards)}
 const which=DESIGNS[ctx.design||(r.request||{}).design];
 box.appendChild(el('div','foot',r.seconds+' s, '+r.model_calls.length+' model calls, '+r.retailer_requests+' shop requests, USD '+r.spend.settled_usd+' model cost. '+(which?which+'. ':'')+'Run '+r.run_id))}
replyMode(null);show('home',false);loadSaved();
</script></body></html>"""


# The Offers list: past readings from saved runs, never shown as current prices.
OFFER_TIERS = ('best', 'alternative')
OFFER_FIELDS = ('tier', 'shop', 'shop_id', 'title', 'variant', 'url', 'price', 'currency', 'in_stock', 'condition',
                'identity', 'complete', 'gaps', 'seller_basis')
MAX_OFFERS = 300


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


def write_inference(environ=os.environ, folder: Path = RUNS.parent) -> Path | None:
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
