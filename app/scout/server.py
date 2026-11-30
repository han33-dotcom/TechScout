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
               passcode: str | None = None, refresh_catalog: bool = False, catalog_factory=None) -> FastAPI:
    """provider: the design A model provider; providers: providers by role ('loop' for design A, 'planner'
    and 'verifier' for design C). Missing ones are made on first use. Tests may pass agent_factory (a
    runner for every design) or web_factory (a (web, search) pair for each run).

    public_origin: the https origin a hosted page is served from; its host joins allowed_hosts.
    passcode: when set, every request needs it as the HTTP Basic password (any user name).
    refresh_catalog: fetch the latest catalogue snapshot at start-up and check it before each search
    (catalog_factory makes the ShopSearch that fetches; tests pass a fake)."""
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
                                follows=body.follows)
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
                                 status=data.get('status'), when=path.stat().st_mtime))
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

    @app.get('/api/runs/{run_id}')
    def poll(run_id: str):
        record = runs.get(run_id)
        if record is None:
            raise HTTPException(404, 'unknown run')
        return dict(status=record['status'], events=record['events'][-60:], result=record['result'],
                    error=record['error'], design=record['design'], turns=record['turns'], follows=record['follows'])

    return app


# Colour tokens and brand mark from the React workspace (frontend/src/styles.css and App.tsx).
PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>TechScout demo</title>
<style>
:root{color-scheme:light;--bg:#f5f5f7;--text:#101319;--surface:#ffffff;--subtle:#f0f1f5;--border:#dfe1e7;--muted:#626976;--accent:#315ef5;--accent-hover:#254bd1;--warning-bg:#fff1d6;--warning-text:#75500c;--success-bg:#e5f4eb;--success-text:#18633c;--success-border:#b4d9c3;--error-bg:#fff0ef;--error-text:#a12624;--error-border:#edb9b5}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){color-scheme:dark;--bg:#14161b;--text:#f0f2f7;--surface:#1e2128;--subtle:#292d36;--border:#3c414d;--muted:#b1b7c4;--accent:#315ef5;--accent-hover:#254bd1;--warning-bg:#392c19;--warning-text:#f5cf88;--success-bg:#19382c;--success-text:#a3e2be;--success-border:#365b48;--error-bg:#3b2024;--error-text:#ffb4b2;--error-border:#74434a}}
:root[data-theme=dark]{color-scheme:dark;--bg:#14161b;--text:#f0f2f7;--surface:#1e2128;--subtle:#292d36;--border:#3c414d;--muted:#b1b7c4;--accent:#315ef5;--accent-hover:#254bd1;--warning-bg:#392c19;--warning-text:#f5cf88;--success-bg:#19382c;--success-text:#a3e2be;--success-border:#365b48;--error-bg:#3b2024;--error-text:#ffb4b2;--error-border:#74434a}
*{box-sizing:border-box}body{margin:0;font:15px/1.55 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:var(--bg);color:var(--text)}
button,input,textarea,select{font:inherit;color:inherit}:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
.topbar{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px;padding:14px 4vw;background:var(--surface);border-bottom:1px solid var(--border)}
.brand{display:flex;align-items:center;font-size:26px;font-weight:800;letter-spacing:-1.2px;color:var(--text);text-decoration:none}
.brand-mark{display:inline-flex;align-items:center;justify-content:center;width:38px;height:38px;border-radius:11px;background:var(--accent);margin-right:10px}
.brand-mark svg{width:38px;height:38px}.brand-dot{color:var(--accent)}
.tools{display:flex;gap:14px;align-items:center;flex-wrap:wrap;font-size:12px;color:var(--muted)}
main{max-width:980px;margin:0 auto;padding:28px 16px 60px}
.eyebrow{font-size:11px;letter-spacing:1.8px;font-weight:700;color:var(--muted)}
h1{font-size:clamp(28px,4vw,40px);letter-spacing:-1.3px;line-height:1.2;margin:10px 0 8px}h1 span{display:block;color:var(--muted);font-size:.55em;letter-spacing:-.4px;margin-top:4px}.sub{color:var(--muted);margin:0 0 6px;max-width:700px}
.panel{background:var(--surface);border:1px solid var(--border);border-radius:20px;padding:18px 20px;margin-top:16px}
.input-label{font-size:14px;font-weight:700;display:block;margin-bottom:8px}
textarea{width:100%;min-height:80px;padding:12px;border:1px solid var(--border);border-radius:12px;background:var(--surface);resize:vertical}
input[type=text]{width:100%;padding:10px 12px;border:1px solid var(--border);border-radius:10px;background:var(--surface)}
textarea::placeholder,input::placeholder{color:var(--muted);opacity:1}
select{padding:6px 8px;border:1px solid var(--border);border-radius:8px;background:var(--subtle)}
.row{display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin-top:12px}
button{background:var(--accent);color:#fff;border:1px solid var(--accent);border-radius:8px;padding:10px 18px;font-weight:600;cursor:pointer}
button:hover{background:var(--accent-hover)}button:disabled{opacity:.6;cursor:wait}
fieldset{border:0;padding:0;margin:0;display:flex;gap:8px;flex-wrap:wrap;align-items:center}legend{font-size:12px;font-weight:700;padding:0;margin-right:8px;float:left}
.design{display:flex;gap:7px;align-items:center;border:1px solid var(--border);border-radius:30px;padding:6px 14px;background:var(--subtle);font-size:13px;cursor:pointer}
.design input{accent-color:var(--accent);margin:0}.design small{color:var(--muted)}
.ev{font-size:13px;color:var(--muted);margin:4px 0}.ev b{color:var(--text)}.msg{white-space:pre-wrap}
.turn{padding:10px 14px;border-radius:14px;margin:8px 0;max-width:88%;width:fit-content}.turn .who{display:block;font-size:11px;font-weight:700;letter-spacing:.6px;text-transform:uppercase;opacity:.85}
.turn.buyer{margin-left:auto;background:var(--accent);color:#fff}.turn.assistant{background:var(--subtle)}
.reply{border-color:var(--accent)}.reply .q{font-weight:700;margin-bottom:10px}
h2{font-size:18px;letter-spacing:-.4px;margin:22px 0 8px}.cards{display:grid;gap:10px}
.card{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:14px 16px;min-width:0;overflow-wrap:anywhere}
.card .top{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}.shop{font-weight:700}.title{color:var(--muted);font-size:14px}
.price{font-size:22px;font-weight:700;letter-spacing:-.5px;text-align:right}.basis{font-size:12px;color:var(--muted);text-align:right}
.badges{margin:8px 0 4px;display:flex;gap:6px;flex-wrap:wrap}.b{font-size:12px;border-radius:99px;padding:2px 9px;border:1px solid var(--border);background:var(--subtle)}
.b.ok{background:var(--success-bg);color:var(--success-text);border-color:var(--success-border)}
.b.warn{background:var(--warning-bg);color:var(--warning-text);border-color:var(--warning-bg)}
.b.bad{background:var(--error-bg);color:var(--error-text);border-color:var(--error-border)}
.bad-panel{background:var(--error-bg);color:var(--error-text);border-color:var(--error-border)}
ul.gaps{margin:6px 0 0 18px;padding:0;font-size:13px;color:var(--warning-text)}.meta{font-size:12px;color:var(--muted);margin-top:6px}
a{color:var(--accent)}.foot{font-size:12px;color:var(--muted);margin-top:16px}
@media(max-width:600px){.topbar{padding:12px 16px}.brand{font-size:22px}.panel{padding:16px}.price,.basis{text-align:left}.turn{max-width:100%}}
</style></head><body>
<header class="topbar"><a class="brand" href="/" aria-label="TechScout demo home"><span class="brand-mark"><svg viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="20" fill="none" stroke="white" stroke-width="2" opacity=".5"/><path d="M32 8V16 M32 48V56 M8 32H16 M48 32H56" stroke="white" stroke-width="2.5" stroke-linecap="round"/><path d="M20 34L44 19L35 43L29 35Z" fill="white"/></svg></span>techscout<span class="brand-dot">.</span></a>
<div class="tools"><span>Scout demo · Lebanese shops</span><label>Appearance <select id="theme"><option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option></select></label></div></header>
<main>
<span class="eyebrow">LIVE SEARCH · LISTED PRICES</span>
<h1>Find the right tech.<span>Compare verified prices from Lebanese retailers.</span></h1>
<p class="sub">Prices are the shops' listed prices, before VAT and delivery. Each offer is checked against the shop's own page in the same search, and you buy on the shop's own site.</p>
<form id="f" class="panel" aria-label="Your search"><label class="input-label" for="text">What are you looking for?</label>
<textarea id="text" dir="auto" placeholder="e.g. New black Sony WH-CH520 headphones under $60" required maxlength="1500"></textarea>
<div class="row"><fieldset><legend>Design</legend>
<label class="design"><input type="radio" name="design" value="A" checked> A · tool loop <small>one agent searches and opens listings</small></label>
<label class="design"><input type="radio" name="design" value="C"> C · team <small>an orchestrator directs search and verifier agents</small></label></fieldset>
<button id="go">Search</button><span id="state" class="ev" role="status"></span></div></form>
<div class="row ev">Demo without internet: <select id="saved"><option value="">Replay a saved run...</option></select></div>
<section id="conv" class="panel" aria-label="Conversation" hidden></section>
<div id="progress" class="panel" hidden></div><div id="answer"></div>
<script>
const $=id=>document.getElementById(id);
function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined&&text!==null)e.textContent=String(text);return e}
function link(url,label){if(!/^https:\/\//.test(url||''))return el('span','',label);const a=el('a','',label);a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a}
function badge(text,kind){return el('span','b '+kind,text)}
const DESIGNS={A:'Design A (tool loop)',C:'Design C (team)'};
const STAGES={plan:'Read the request',search:'Searched the shops',choose:'Chose listings to open',open:'Opened listings',verify:'Checked listings',review:'Reviewed the checked offers',second_round:'Searching again'};
let timer=null,seen=0,planShown=false;
function applyTheme(t){if(t==='light'||t==='dark')document.documentElement.dataset.theme=t;else delete document.documentElement.dataset.theme}
let theme='system';try{theme=localStorage.getItem('techscout-theme')||'system'}catch(e){}
if(theme!=='light'&&theme!=='dark')theme='system';applyTheme(theme);$('theme').value=theme;
$('theme').addEventListener('change',()=>{applyTheme($('theme').value);try{localStorage.setItem('techscout-theme',$('theme').value)}catch(e){}});
try{const q=new URLSearchParams(location.hash.slice(1)).get('q');if(q){$('text').value=q.slice(0,1500);history.replaceState(null,'',location.pathname)}}catch(e){}
function design(){const c=document.querySelector('input[name=design]:checked');return c?c.value:'A'}
function detail(j){const d=j&&j.detail;return typeof d==='string'?d:Array.isArray(d)?'Check your text: 1 to 1500 characters.':''}
function conversation(turns){const box=$('conv');box.textContent='';box.hidden=!turns||!turns.length;
 for(const t of turns||[]){const d=el('div','turn '+(t.role==='buyer'?'buyer':'assistant'));d.appendChild(el('span','who',t.role==='buyer'?'You':'TechScout asked'));d.appendChild(el('div','msg',t.text));box.appendChild(d)}}
fetch('/api/saved').then(r=>r.json()).then(list=>{for(const x of list){const o=el('option','',(x.status||'')+' - '+x.text);o.value=x.index;$('saved').appendChild(o)}});
$('saved').addEventListener('change',async()=>{const v=$('saved').value;if(v==='')return;const r=await fetch('/api/saved/'+v);const j=await r.json();
 $('answer').textContent='';$('progress').hidden=true;conversation(j.conversation||[{role:'buyer',text:(j.request||{}).text||''}]);
 $('answer').appendChild(el('div','panel','Replay of saved run '+j.run_id+' - shop prices and stock may have changed since it ran.'));render(j,{live:false})});
async function start(body,refused){
 $('go').disabled=true;let r,j;
 try{r=await fetch('/api/runs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});j=await r.json()}
 catch(e){$('go').disabled=false;refused('Could not reach the demo server.');return}
 if(!r.ok){$('go').disabled=false;refused(detail(j)||'Could not start the search.');return}
 conversation(j.turns);$('answer').textContent='';$('progress').textContent='';$('progress').hidden=false;seen=0;planShown=false;$('state').textContent='Starting...';
 timer=setInterval(()=>poll(j.run_id),1500)}
$('f').addEventListener('submit',ev=>{ev.preventDefault();$('state').textContent='Starting...';start({text:$('text').value,design:design()},m=>{$('state').textContent=m})});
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
 $('state').textContent=j.status==='running'?'Searching with '+(DESIGNS[j.design]||'the scout')+'...':j.status==='queued'?'Starting...':'';
 // The team's first stage reaches the page only in the finished result, so it is added at the top then.
 const plan=j.result&&(j.result.turns||[]).find(t=>t.stage==='plan');if(plan&&!planShown)$('progress').prepend(eventLine(Object.assign({},plan,{kind:'stage'})));
 if(j.status==='done'||j.status==='error'){clearInterval(timer);timer=null;$('go').disabled=false;
  if(j.error){$('answer').appendChild(el('div','panel bad-panel',j.error))}else{render(j.result,{live:true,runId:id,design:j.design})}}}
function replyForm(r,ctx){const f=el('form','panel reply');f.setAttribute('aria-label','Answer the question');
 if(r.question&&r.question!==r.message)f.appendChild(el('div','q',r.question));const lab=el('label','input-label','Your answer');lab.htmlFor='reply';f.appendChild(lab);
 const inp=el('input');inp.type='text';inp.id='reply';inp.maxLength=1500;inp.required=true;inp.autocomplete='off';inp.dir='auto';inp.placeholder="Answer in a full sentence, e.g. 'Used is fine, up to $40'";inp.setAttribute('aria-describedby','reply-help');f.appendChild(inp);
 const row=el('div','row');const b=el('button','','Answer and search again');b.type='submit';const s=el('span','ev');s.setAttribute('role','status');row.appendChild(b);row.appendChild(s);f.appendChild(row);
 const help=el('p','ev','The new search reads your first message and this answer, not the question, so write an answer that makes sense on its own. A bare "yes" or "the first one" is not enough.');help.id='reply-help';f.appendChild(help);
 f.addEventListener('submit',ev=>{ev.preventDefault();if(!inp.value.trim())return;b.disabled=true;s.textContent='Starting...';start({text:inp.value,follows:ctx.runId,design:ctx.design},m=>{s.textContent=m;b.disabled=false})});
 setTimeout(()=>inp.focus(),0);return f}
function render(r,ctx){const box=$('answer');const p=el('div','panel');
 const checked=(r.warnings||[]).some(w=>w.includes('not verified'))||r.fallback;
 p.appendChild(el('div','ev',r.status==='clarify'?'TechScout needs one more detail':checked?'Summary of the checked offers':"Assistant's summary - the offer cards below are the checked facts"));
 p.appendChild(el('div','msg',r.message));
 if(r.question&&r.status!=='clarify')p.appendChild(el('p','','Question: '+r.question));
 for(const w of r.warnings||[])p.appendChild(el('p','ev','Note: '+w));box.appendChild(p);
 if(r.status==='clarify'){if(ctx.live)box.appendChild(replyForm(r,ctx));else box.appendChild(el('div','panel ev','The scout asked: '+(r.question||r.message)+' (answers are taken in live searches only)'))}
 const groups=[['best','Best matches'],['alternative','Close alternatives'],['unavailable','Checked but out of stock'],['buyer_listing','Your link: a seller TechScout has not reviewed'],['rejected','Checked and excluded']];
 for(const [tier,label] of groups){const items=(r.offers||[]).filter(o=>o.tier===tier);if(!items.length)continue;box.appendChild(el('h2','',label));
  if(tier==='buyer_listing')box.appendChild(el('p','ev','Not a recommendation. This seller is outside the shop directory: its merchant, location and stock have not been checked. Its price and stock are as read from the page in this search.'));const cards=el('div','cards');
  for(const o of items){const c=el('div','card');const top=el('div','top');const left=el('div');left.appendChild(el('div','shop',o.shop));left.appendChild(el('div','title',o.title+(o.variant&&o.variant!=='Default Title'?' - '+o.variant:'')));
   const right=el('div');right.appendChild(el('div','price',o.price?(o.currency||'')+' '+o.price:'No price'));right.appendChild(el('div','basis',o.price?'listed price, before VAT and delivery':'the shop shows no price'));
   top.appendChild(left);top.appendChild(right);c.appendChild(top);const bs=el('div','badges');
   if(o.outside_directory)bs.appendChild(badge('Unreviewed seller','bad'));if(o.complete)bs.appendChild(badge('Fully checked','ok'));bs.appendChild(badge(o.in_stock===true?'In stock online':o.in_stock===false?'Out of stock':'Stock not published',o.in_stock===true?'ok':o.in_stock===false?'bad':'warn'));
   bs.appendChild(badge(o.condition==='new'?'New (stated by shop)':o.condition==='unknown'?'Condition not stated':o.condition,o.condition==='new'?'ok':o.condition==='unknown'?'warn':'bad'));
   bs.appendChild(badge(o.identity==='exact'?'Exact match':o.identity==='near'?'Close alternative':'Different product',o.identity==='exact'?'ok':'warn'));c.appendChild(bs);
   if(o.identity_reason&&o.identity!=='exact')c.appendChild(el('div','title',"Assistant's note (not a checked fact): "+o.identity_reason));
   if((o.gaps||[]).length){const ul=el('ul','gaps');for(const g of o.gaps)ul.appendChild(el('li','',g));c.appendChild(ul)}
   if((o.downgrades||[]).length)c.appendChild(el('div','meta','Checks: '+o.downgrades.join('; ')));
   const m=el('div','meta');m.appendChild(link(o.url,'Open at '+o.shop));m.appendChild(document.createTextNode(' - '+o.seller_basis));
   for(const ev of o.evidence||[]){m.appendChild(document.createTextNode(' - read '+ev.observed_at+' ('+ev.source+')'))}c.appendChild(m);cards.appendChild(c)}
  box.appendChild(cards)}
 const which=DESIGNS[ctx.design||(r.request||{}).design];
 box.appendChild(el('div','foot',r.seconds+' s, '+r.model_calls.length+' model calls, '+r.retailer_requests+' shop requests, USD '+r.spend.settled_usd+' model cost. '+(which?which+'. ':'')+'Run '+r.run_id))}
</script></main></body></html>"""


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
    return dict(host=host, port=port, passcode=passcode,
                public_origin=public_origin_parts(origin) if origin else None,
                allowed_hosts=(f'{HOST}:{port}', f'localhost:{port}'),
                refresh_catalog=bool(environ.get(CATALOG_URL_ENV, '').strip()))


def main():
    import uvicorn
    config = settings()
    write_inference()
    host, port = config.pop('host'), config.pop('port')
    uvicorn.run(create_app(**config), host=host, port=port, log_level='warning')


if __name__ == '__main__':
    main()
