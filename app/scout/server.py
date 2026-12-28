"""Local demo page for the scout: python -m app.scout.server  (http://127.0.0.1:8010)

One page: the buyer types a request, picks a design (A, the tool loop, or C, the team), watches the
agents work live (what they searched, which products they opened) and gets checked offer cards with
the shop's listed price as shown (VAT and delivery not checked), and every open question. When the scout asks a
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

from concurrent.futures import ThreadPoolExecutor
import ipaddress
import json
import os
from pathlib import Path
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

from app.scout.__main__ import RUNS, data_allowance, ledger_budget, make_provider, open_buyer_job, shared_ledger
from app.scout.agent import RunConfig, ScoutAgent, append_messages
from app.scout.catalog import ShopSearch
from app.scout.conversation_api import switched_on
from app.scout.login import Gate
from app.scout.page import PAGE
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


def team_budget(run_id: str):
    """Design C's ledger budget, as eval/run_scout.py gives it: the buyer job with 30 s reservations, so a
    call that waited for the ledger can still settle."""
    from app.model_provider import JobBudget
    job = open_buyer_job(shared_ledger(), run_id)   # the process's one ledger pool, as ``ledger_budget`` (#665)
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
    # TECHSCOUT_SCOUT_MESSAGES=append sends the run state as appended messages (#412); otherwise one message.
    agent = ScoutAgent(providers['loop'], budget_factory=budget_factory,
                       config=RunConfig(append_messages=append_messages(os.environ)), **shared)
    agent.data_bytes = data_allowance(providers['loop'])
    return agent


def create_app(*, provider=None, providers=None, budget_factory=ledger_budget, team_budget_factory=team_budget,
               agent_factory=None, web_factory=None, runs_dir=RUNS,
               allowed_hosts=(f'{HOST}:{PORT}', f'localhost:{PORT}'), public_origin: str | None = None,
               passcode: str | None = None, refresh_catalog: bool = False, catalog_factory=None,
               admin=None, admin_github=None, admin_sessions=None, admin_sources: dict | None = None,
               conversations=None, conversation_reader=None) -> FastAPI:
    """provider: the design A model provider; providers: providers by role ('loop' for design A, 'planner'
    and 'verifier' for design C). Missing ones are made on first use. Tests may pass agent_factory (a
    runner for every design) or web_factory (a (web, search) pair for each run).

    public_origin: the https origin a hosted page is served from; its host joins allowed_hosts.
    passcode: when set, every request needs the sign-in cookie or the passcode (app/scout/login.py).
    refresh_catalog: fetch the latest catalogue snapshot at start-up and check it before each search
    (catalog_factory makes the ShopSearch that fetches; tests pass a fake).
    admin: an admin.AdminConfig adds the team console at /admin (app/scout/admin.py); None leaves it out.
    Tests pass admin_github (the GitHub calls), admin_sessions and admin_sources (the console's data).
    conversations: None (TECHSCOUT_CONVERSATION=off) leaves the conversation API out; True mounts it with the real
    turns (agentic_turns.AgenticTurns, or conversation_turn.ScoutTurns with TECHSCOUT_ENGINE=scout: the reader, then a
    search with this app's runner, catalogue and ledger); a conversation_api.ConversationService mounts that one (tests). conversation_reader: the reader's
    model provider (tests); by default one is made on first use at the reader's limits (#587 task 3.4b)."""
    app = FastAPI(title='TechScout scout', docs_url=None, redoc_url=None, openapi_url=None)
    runs: dict[str, dict] = {}
    lock = threading.Lock()
    pool = ThreadPoolExecutor(max_workers=1)
    state = {'providers': dict(providers or {})}
    if provider is not None:
        state['providers'].setdefault('loop', provider)
    # The catalogue check and the index warm-up happen once at a time (#658, Hasan's go/no-go: the first conversation
    # message after a restart took 142 s, its search 51 s). Without this lock, the conversation's search lane, which
    # does not queue behind the start-up job like the page's own search worker, fetched the catalogue and loaded every
    # shop index a second time, side by side with the start-up warm-up. Now a search that arrives during the warm-up
    # waits for it and uses its result. ``state['warm_inline']`` counts warm-ups made for a search (tests).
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

    def make_runner(design: str):
        if agent_factory is not None:
            return agent_factory()
        for role in (('planner', 'verifier') if design == 'C' else ('loop',)):
            if role not in state['providers']:
                state['providers'][role] = make_provider(*LIMITS[role])
        web, search = shop_access()
        return build_runner(design, state['providers'], budget_factory=budget_factory,
                            team_budget_factory=team_budget_factory, web=web, search=search)

    def conversation_turns():
        """The turn runner of the conversation API: the reader for each typed message, and the same search runner,
        catalogue refresh and shared ledger as a search from today's page."""
        from app.scout.conversation_turn import ScoutTurns, turn_mode

        def search_runner():
            if refresh_catalog:
                refresh()   # kept when fresh; a failed fetch is reported and the search asks shops live
            return make_runner('A')

        from app.scout.agentic_turns import AgenticTurns, engine
        if engine(os.environ) == 'agentic':
            # The default. It has the same shop access, catalogue refresh, conversation limits and shared ledger as
            # Scout's turns below, which TECHSCOUT_ENGINE=scout picks.
            return AgenticTurns(shop_access=shop_access, refresh=refresh if refresh_catalog else None)

        def reader_budget(run_id: str):
            return budget_factory(run_id)[0] if budget_factory is not None else None
        # A re-check of shown offers (#587 task 4.2) reads shop pages with the same access and shop rules as a search.
        # TECHSCOUT_CONVERSATION_TURNS picks the path for typed messages (#585): the multi-step run ('steps'), code's
        # answer for covered questions and the run for the rest ('hybrid'), the one-step table ('table', the fallback)
        # or the table with spare-first re-checks ('run'). DEFAULT_TURN_MODE in conversation_turn.py is the default.
        return ScoutTurns(reader_provider=conversation_reader or LazyReader(), runner_factory=search_runner,
                          reader_budget=reader_budget, shop_access=shop_access, mode=turn_mode(os.environ))

    # One search at a time on the server, shared with the conversation's search lane when it is on (threat model R20).
    if conversations is not None and not isinstance(conversations, bool) and hasattr(conversations, 'search_slot'):
        search_slot = conversations.search_slot
    else:
        search_slot = threading.Semaphore(1)

    def work(run_id: str, request: dict):
        with search_slot:
            _work(run_id, request)

    def _work(run_id: str, request: dict):
        record = runs[run_id]
        try:
            if refresh_catalog:
                refresh()   # kept when fresh; a failed fetch is reported and the search asks shops live
            runner = make_runner(record['design'])
            # The checked offers' event (#624) is for the conversation; this page shows them with the result.
            runner.on_event = lambda e: None if e.get('kind') == 'checked' else record['events'].append(e)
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
                if web_factory is None and agent_factory is None:
                    load_weights(inline=False)
        except Exception as exc:  # noqa: BLE001 - a failed warm-up leaves it to the first search; never stops the page
            state['warm_error'] = type(exc).__name__
        finally:
            state['warmed'].set()

    state['warmed'] = threading.Event()
    if refresh_catalog:
        # The first search queues behind this, so it neither fetches the catalogue nor loads the indexes.
        pool.submit(start_up)
    elif conversations is True:
        # The conversation's search lane does not use this page's worker: warm up in the background for it too, so its
        # first search does not load the indexes inline. The server starts at once either way.
        threading.Thread(target=start_up, name='scout-warm-up', daemon=True).start()
    else:
        state['warmed'].set()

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

    @app.get('/api/health')
    def health():
        """The page's memory as its container counts it (``memory_status``), behind the page's passcode like every
        other route: the figure of task 6.3 (#593, #609) without AWS access. Nothing else, and no setting's value."""
        return dict(memory=memory_status())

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
                        shops_source=shop_dir.source(), memory=memory_status(),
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

    if conversations:
        from app.scout import conversation_api
        if conversations is True:
            conversations = conversation_api.ConversationService(runner=conversation_turns(), search_slot=search_slot)
        conversation_api.mount(app, conversations)
    app.state.warmed = state['warmed']   # set once the start-up catalogue check and index warm-up have ended
    app.state.server_state = state

    return app


# The Offers list: past readings from saved runs, never shown as current prices.
OFFER_TIERS = ('best', 'alternative')
OFFER_FIELDS = ('tier', 'shop', 'shop_id', 'title', 'variant', 'url', 'price', 'currency', 'in_stock', 'condition',
                'identity', 'complete', 'gaps', 'seller_basis')
MAX_OFFERS = 300


class LazyReader:
    """The reader's model provider, made on the first typed message (at the reader's limits), so a server whose
    conversation switch is off, or that only takes clicks, never loads the model key for it."""

    def __init__(self):
        self._provider = None
        self._lock = threading.Lock()

    def _get(self):
        with self._lock:
            if self._provider is None:
                from app.scout.conversation_reader import READER_INPUT_BYTES, READER_OUTPUT_TOKENS, READER_SECONDS
                self._provider = make_provider(READER_INPUT_BYTES, READER_OUTPUT_TOKENS, READER_SECONDS)
            return self._provider

    def generate(self, instructions, data, output, *, budget, cancelled=None, timeout_seconds=None, effort=None):
        return self._get().generate(instructions, data, output, budget=budget, cancelled=cancelled,
                                    timeout_seconds=timeout_seconds, effort=effort)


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
                conversations=True if switched_on(environ) else None,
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
