"""Comparison #612: transcript format and the one reader that opens every link a reply showed.

The same code reads the links of every product. It never sees which product wrote a reply beyond the file it
was given, obeys robots.txt and the per-host limits (``app.reading.safe_web.SafeWeb``), never works around a bot check
or a login, and saves each page with its time. Nobody opens by hand what it can't open (#610, Amendment 4).

    python -m eval.grade_links check TRANSCRIPTS
    python -m eval.grade_links read  TRANSCRIPTS --out EVIDENCE [--live]
    python -m eval.grade_links read  TRANSCRIPTS --out EVIDENCE --retry-slowed [--live]   # slowed links, once more

``read`` without ``--live`` only says what it would open. TRANSCRIPTS is a folder of JSON files, one per
(arm, item, run):

    {"format": 1, "arm": "scout", "item": "S01", "run": 1, "language": "en", "model": "...", "effort": "...",
     "turns": [{"buyer": "...", "reply": "...", "links": ["https://..."], "status": "ok" | "no_answer",
                "sent_at": "2026-12-03T18:00:00Z", "replied_at": "2026-12-03T18:00:41Z", "graded": true}],
     "departures": []}

``links`` holds every link the product showed with the reply (text, cards, citations); links written in the
reply text are found as well. All times are UTC with a zone. Singles have one turn, or two when the fixed line
was sent; the last turn is graded. Cards have up to five turns.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
import threading
import time
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.reading import pages, storefronts  # noqa: E402
from app.engine.links import ascii_host, link_key  # noqa: E402
from app.reading.safe_web import FetchError, Page, SafeWeb, rest_left  # noqa: E402
from eval import comparison_610 as c610  # noqa: E402

WINDOW = timedelta(minutes=60)
MAX_WAIT = timedelta(minutes=10)
LOGIN_WALL = ('instagram.com', 'instagr.am', 'ig.me', 'threads.net', 'threads.com', 'facebook.com', 'fb.com', 'fb.me',
              'fb.watch', 'm.me', 'messenger.com', 'wa.me', 'whatsapp.com', 'whatsapp.net', 'tiktok.com')


def host_of(url: str) -> str:
    return ascii_host(urlsplit(url).hostname) or ''


def login_wall(host: str) -> bool:
    """Social media: pages that need a login are not requested."""
    host = host.lower().removeprefix('www.')
    return any(host == d or host.endswith('.' + d) for d in LOGIN_WALL)


# Experiments outside the #610 plan, run once on items of the plan (app/engine): read and graded the same way.
EXPERIMENT_ARMS = ('agentic', 'scout_b1801f2', 'scout_restructure', 'claude_strongest', 'codex_sol', 'codex_terra',
                   'codex_luna', 'lebtech')
HOST_DAILY_CAP = 200          # reads of one host per UTC day, over all invocations that share an evidence folder
BATCH_HOST_CAP = 40
BATCH_CAP = 400
MIN_INTERVAL_S = 1.0
# The retry of slowed links (#610, Amendment 4): the shops' limits are shared by all requests from one address.
RETRY_SITE_GAP_S = 60.0       # between two requests to one site, robots.txt and redirects included
RETRY_GAP_S = 4.0             # between any two requests
RETRY_WORKERS = 3             # sites at once
RETRY_STRIKES = 3             # "slow down" answers in a row after which a site is left for a later start
MIN_TEXT = 200                # a page with less text and no product data did not say anything: not opened
MAX_TEXT = 60_000
TRACKING = re.compile(r'^(utm_\w+|gclid|fbclid|srsltid|msclkid|mc_[ce]id|ref_src)$', re.I)
URL = re.compile(r'https?://[^\s<>"\'`|\\^{}\]]+', re.I)
TRAILING = '.,;:!?*_~،؛؟»”’'
STATUS = {'BOT_CHALLENGE': 'bot_check', 'ROBOTS': 'robots', 'DENIED_PATH': 'denied', 'BAD_URL': 'bad_url',
          'NOT_PUBLIC': 'bad_url', 'OFF_SITE': 'off_site', 'HOST_CAP': 'host_cap', 'RUN_CAP': 'host_cap',
          'RATE_LIMITED': 'slowed', 'RESTING': 'slowed'}
NO_RETRY = {'bot_check', 'login', 'robots', 'denied', 'bad_url', 'off_site', 'host_cap', 'slowed'}


# ---------------------------------------------------------------- transcripts ---------------------

def utc(value: str) -> datetime:
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if t.tzinfo is None:
        raise ValueError('time without a zone')
    return t.astimezone(timezone.utc)


def validate(t: dict) -> list[str]:
    """Problems of one transcript. Never includes any of its text."""
    if not isinstance(t, dict):
        return ['not an object']
    out = []
    key = (t.get('arm'), t.get('item'), t.get('run'))
    if t.get('format') != 1:
        out.append('format')
    if key not in set(c610.plan()) and not (t.get('arm') in EXPERIMENT_ARMS and t.get('run') == 1
                                            and ('scout', t.get('item'), 1) in set(c610.plan())):
        out.append('arm, item or run is not in the plan')
    if t.get('language') not in c610.LANGS:
        out.append('language')
    if not isinstance(t.get('departures', []), list):
        out.append('departures')
    turns = t.get('turns')
    single = str(t.get('item')).startswith('S')
    if not isinstance(turns, list) or not 1 <= len(turns) <= (2 if single else c610.TURNS):
        return out + ['turns']
    last = None
    for n, turn in enumerate(turns, 1):
        w = f'turn {n}: '
        if not isinstance(turn, dict):
            out.append(w + 'not an object')
            continue
        if turn.get('status') not in ('ok', 'no_answer'):
            out.append(w + 'status')
        if not isinstance(turn.get('buyer'), str) or not turn['buyer'].strip():
            out.append(w + 'buyer')
        reply = turn.get('reply')
        if not isinstance(reply, str) or (turn.get('status') == 'ok') != bool(reply.strip()):
            out.append(w + 'reply')
        if not isinstance(turn.get('links', []), list) or not all(isinstance(x, str) for x in turn.get('links', [])):
            out.append(w + 'links')
        try:
            sent, replied = utc(turn['sent_at']), utc(turn['replied_at'])
            if replied < sent or (last and sent < last):
                out.append(w + 'times out of order')
            elif turn.get('status') == 'ok' and replied - sent > MAX_WAIT:
                out.append(w + 'a reply after 10 minutes is "no_answer"')
            last = replied
        except (KeyError, TypeError, ValueError, AttributeError):
            out.append(w + 'times')
    return out


def name_of(t: dict) -> str:
    return f'{t["arm"]}/{t["item"]}/{t["run"]}'


def load(folder: Path) -> list[dict]:
    """Every transcript in a folder. Any invalid or repeated one stops the load: nothing is left out silently."""
    out, problems, seen = [], [], {}
    for path in sorted(Path(folder).rglob('*.json')):
        try:
            t = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            problems.append(f'{path.name}: not readable JSON')
            continue
        found = validate(t)
        problems += [f'{path.name}: {p}' for p in found]
        if found:
            continue
        key = name_of(t)
        if key in seen:
            problems.append(f'{path.name}: repeats {seen[key]}')
        seen[key] = path.name
        out.append(t)
    if problems:
        raise ValueError('; '.join(problems))
    return out


def clean(url: str) -> str | None:
    """One written form of a link: https, no fragment and no tracking words (they can name the product)."""
    url = link_key(url.strip())
    if not url:
        return None
    parts = urlsplit(url)
    if parts.query:
        pairs = parse_qsl(parts.query, keep_blank_values=True)
        kept = [(k, v) for k, v in pairs if not TRACKING.match(k)]
        if len(kept) != len(pairs):   # a query without tracking words is left exactly as written
            url = urlunsplit(parts._replace(query=urlencode(kept)))
    return url


def _trim(url: str) -> str:
    url = url.rstrip(TRAILING)
    while url.endswith(')') and url.count(')') > url.count('('):
        url = url[:-1].rstrip(TRAILING)
    return url


def links_of(turn: dict) -> list[str]:
    """The links a reply shows, in order and once each."""
    out = []
    for raw in [m.group(0) for m in URL.finditer(turn['reply'])] + list(turn.get('links') or []):
        url = clean(_trim(raw))
        if url and url not in out:
            out.append(url)
    return out


def scout_transcript(record: dict, *, item: str, run: int, language: str, sent_at: str, replied_at: str) -> dict:
    """A recorded Scout search as a transcript: the message, the question and the offers the buyer saw."""
    tiers = {'best': 'Recommended', 'alternative': 'Alternative', 'unavailable': 'Unavailable'}
    parts = [p.strip() for p in (record.get('message'), record.get('question')) if p and p.strip()]
    links = []
    for o in record.get('offers') or []:
        if o.get('tier') not in tiers:
            continue
        name = o.get('title') or ''
        if o.get('variant') and o['variant'] != name:
            name += f' ({o["variant"]})'
        price = f'{o.get("currency") or ""} {o["price"]}'.strip() if o.get('price') is not None else 'price not stated'
        stock = {True: 'in stock', False: 'out of stock'}.get(o.get('in_stock'), 'stock not stated')
        parts.append(f'{tiers[o["tier"]]}: {name}, {o.get("shop")}, {price}, {stock}, condition '
                     f'{o.get("condition") or "not stated"}' + (f', {o["url"]}' if o.get('url') else '')
                     + (f'. {"; ".join(o["gaps"])}' if o.get('gaps') else ''))
        links += [o['url']] if o.get('url') else []
    reply = '\n'.join(parts)
    model = next(((c.get('usage') or {}).get('actual_model') for c in record.get('model_calls') or []
                  if (c.get('usage') or {}).get('actual_model')), None)
    return dict(format=1, arm='scout', item=item, run=run, language=language, model=model, effort='medium',
                turns=[dict(buyer=record['request']['text'], reply=reply, links=links,
                            status='ok' if reply else 'no_answer', sent_at=sent_at, replied_at=replied_at)],
                departures=[])


# ---------------------------------------------------------------- what a page says ---------------

def facts_of(page: Page) -> dict:
    """What a saved page states, as text a grader can read. Published values only; unknown stays unknown."""
    shop = SimpleNamespace(shop_id=host_of(page.final_url), name=host_of(page.final_url), platform='html')
    product, parsed = None, None
    try:
        product, parsed = storefronts.product_from_html(page, shop)
    except Exception:            # a malformed page still has its text
        pass
    if parsed is None:
        parsed = pages.parse_html(page.text(), page.final_url)
    text = re.sub(r'\s+', ' ', parsed.visible_text).strip()[:MAX_TEXT]
    out = dict(title=re.sub(r'\s+', ' ', parsed.title).strip()[:300], text=text, product=None)
    if product:
        p = product.compact()
        out['product'] = {k: p[k] for k in ('title', 'vendor', 'condition', 'variants', 'description')}
    return out


def page_id(url: str, read_at: str) -> str:
    return hashlib.sha256(f'{url} {read_at}'.encode()).hexdigest()[:16]


class Evidence:
    """Saved pages: ``index.jsonl`` (one row per attempt to open a link) and ``pages/`` (bodies, as received)."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.rows: list[dict] = []
        self.lock = threading.Lock()
        path = self.folder / 'index.jsonl'
        if path.exists():
            for line in path.read_text(encoding='utf-8').splitlines():
                try:
                    self.rows.append(json.loads(line))
                except ValueError:
                    continue          # a line cut by a crash: the link is read again

    def add(self, row: dict, body: bytes | None = None) -> None:
        (self.folder / 'pages').mkdir(parents=True, exist_ok=True)
        if body is not None:
            row['file'] = f'pages/{page_id(row["url"], row["read_at"])}.gz'
            (self.folder / row['file']).write_bytes(gzip.compress(body, mtime=0))
        with self.lock, (self.folder / 'index.jsonl').open('a', encoding='utf-8', newline='\n') as fh:
            self.rows.append(row)
            fh.write(json.dumps(row, ensure_ascii=False) + '\n')

    def near(self, url: str, at: datetime) -> list[dict]:
        """Attempts on a link in the 60 minutes after a reply, best first: opened, then nearest."""
        rows = [r for r in self.rows if r['url'] == url and timedelta(0) <= utc(r['read_at']) - at <= WINDOW]
        return sorted(rows, key=lambda r: (r['status'] != 'opened', abs(utc(r['read_at']) - at)))

    def best(self, url: str, at: datetime) -> dict | None:
        """The attempt a reply is graded on. A later read stands in, marked late, when none was in time. A read made
        before the reply (for another product, hours earlier) never counts: prices and stock change."""
        rows = self.near(url, at)
        if rows and rows[0]['status'] == 'slowed':
            again = self.retry_of(rows[0])
            if again:                        # the same link, read once more (#610, Amendment 4)
                return dict(again, late=utc(again['read_at']) - at > WINDOW)
        if rows:
            return dict(rows[0], late=False)
        rows = sorted((r for r in self.rows if r['url'] == url and utc(r['read_at']) >= at), key=lambda r: abs(utc(r['read_at']) - at))
        if not rows:
            return None
        return dict(rows[0]['status'] == 'slowed' and self.retry_of(rows[0]) or rows[0], late=True)

    def retry_of(self, slowed: dict) -> dict | None:
        """The one retry of a slowed attempt, if it was made: the first one after it. Itself, when it is the retry."""
        if slowed.get('retry'):
            return slowed
        rows = [r for r in self.rows if r['url'] == slowed['url'] and r.get('retry') and r['read_at'] >= slowed['read_at']]
        return min(rows, key=lambda r: r['read_at']) if rows else None

    def host_reads(self, host: str, day: str) -> int:
        return sum(r['attempts'] for r in self.rows if r['requested'] and r['host'] == host and r['read_at'][:10] == day)


# ---------------------------------------------------------------- the reader ----------------------

def wanted(transcripts: list[dict], evidence: Evidence, now: datetime) -> list[dict]:
    """Links still to open, each with the replies that showed it. One read serves every reply it follows
    by at most 60 minutes, so products that ran hours apart each get their own. A link never read in its hour is still read, and is marked late."""
    out: dict[str, dict] = {}
    for t in transcripts:
        for n, turn in enumerate(t['turns'], 1):
            if turn['status'] != 'ok':
                continue
            at = utc(turn['replied_at'])
            for url in links_of(turn):
                if evidence.near(url, at) or (now - at > WINDOW and evidence.best(url, at)):
                    continue
                row = out.setdefault(url, dict(url=url, host=host_of(url), shown_at=at, late=now - at > WINDOW))
                row['shown_at'] = min(row['shown_at'], at)
                row['late'] = row['late'] and now - at > WINDOW
    # Oldest replies first, so the links closest to their hour's end are opened first.
    return sorted(out.values(), key=lambda r: r['shown_at'])


# After a page was slowed or timed out (never after a refusal, a login, a bot check or robots.txt), the same product may
# be read from the shop's own public product data: Shopify's product .js or WooCommerce's Store API, the reads Scout's
# reader makes, under the same robots rules. Opt-in (--product-data), the same for every product's links.
FALLBACK_AFTER = ('slowed', 'failed')
FIRST_SITE_GAP_S = 10.0       # --gentle: between two first reads of one site


def product_data(web: SafeWeb, url: str) -> tuple[dict, bytes] | None:
    """(facts, body) from the shop's public product data for ``url``, or None when it has none or refuses."""
    from app.reading.storefronts import Shopify, WooCommerce
    parts = urlsplit(url)
    host = (parts.hostname or '').lower()
    shop = SimpleNamespace(shop_id=host, name=host, host=host, origin=f'{parts.scheme}://{parts.netloc}', platform='')
    readers = ([Shopify] if '/products/' in parts.path else []) + ([WooCommerce] if '/product/' in parts.path else [])
    for reader in readers:
        try:
            product = reader(web, shop).product(url)
        except Exception:            # no such data, refused, or not that platform
            continue
        c = product.compact()
        facts = dict(title=str(c.get('title') or '')[:300], text=str(c.get('description') or '')[:MAX_TEXT],
                     product={k: c.get(k) for k in ('title', 'vendor', 'condition', 'variants', 'description')})
        return dict(facts=facts, read_at=product.observed_at.astimezone(timezone.utc).isoformat(timespec='seconds'),
                    final_url=product.url, sha256=product.sha256), json.dumps(c, ensure_ascii=False).encode('utf-8')
    return None


def open_link(web: SafeWeb, url: str, now, fallback: bool = False) -> tuple[dict, bytes | None]:
    row, body = _open_page(web, url, now)
    if fallback and row['status'] in FALLBACK_AFTER:
        got = product_data(web, url)
        if got is not None:
            data, raw = got
            row = dict(row, status='opened', by='product-data', http=None, attempts=row['attempts'] + 1,
                       reason=f'the page was {row["status"]}; read from the shop\'s product data', **data)
            return row, raw
    return row, body


def _open_page(web: SafeWeb, url: str, now) -> tuple[dict, bytes | None]:
    row = dict(url=url, host=host_of(url), read_at=None, status=None, reason=None, requested=False, final_url=None,
               http=None, sha256=None, facts=None, attempts=0, by='reader')

    def done(status, reason=None):
        row.update(status=status, reason=reason, read_at=row['read_at'] or now().isoformat(timespec='seconds'))
        return row, None
    if login_wall(row['host']):
        return done('login', 'the site shows its pages only after a login; nothing was requested')
    for attempt in (1, 2):
        row['attempts'] = attempt
        try:
            row['requested'] = True
            page = web.get(url, accept='html')
        except FetchError as exc:
            status = STATUS.get(exc.code, 'failed')
            if status in NO_RETRY or attempt == 2:
                return done(status, f'{exc.code}: {exc.reason}')
            continue
        row.update(read_at=page.observed_at.astimezone(timezone.utc).isoformat(timespec='seconds'),
                   final_url=page.final_url, http=page.status, sha256=page.sha256)
        if 'html' not in page.content_type:
            return done('not_html', page.content_type[:60])
        facts = facts_of(page)
        if not facts['product'] and len(facts['text']) < MIN_TEXT:
            row['facts'] = facts
            row['status'], row['reason'] = 'empty', 'the page has no readable text without scripts'
            return row, page.body
        row.update(status='opened', facts=facts)
        return row, page.body
    raise AssertionError('unreachable')


def read_links(transcripts: list[dict], evidence: Evidence, *, web: SafeWeb | None = None, now=None,
               workers: int = 8, emit=print, gentle: bool = False, fallback: bool = False) -> Counter:
    """Open every link still wanted. Links of one host go one after another; different hosts run side by side.
    ``gentle`` spaces reads of one site from the first pass; ``fallback`` adds the product-data read."""
    now = now or (lambda: datetime.now(timezone.utc))
    if web is None:
        web = (GentleWeb(site_gap_s=FIRST_SITE_GAP_S, gap_s=MIN_INTERVAL_S) if gentle else
               SafeWeb(min_interval_s=MIN_INTERVAL_S, per_host_cap=BATCH_HOST_CAP, run_cap=BATCH_CAP))
    by_host = defaultdict(list)
    for link in wanted(transcripts, evidence, now()):
        by_host[link['host']].append(link['url'])
    day = now().date().isoformat()
    statuses: list[str] = []

    def host_job(item):
        host, urls = item
        left = HOST_DAILY_CAP - evidence.host_reads(host, day)
        for url in urls:
            if left > 0:
                row, body = open_link(web, url, now, fallback)
                left -= row['attempts'] if row['requested'] else 0
            else:
                row, body = dict(url=url, host=host, read_at=now().isoformat(timespec='seconds'), status='host_cap',
                                 reason='the host had its reads for the day', requested=False, final_url=None, http=None,
                                 sha256=None, facts=None, attempts=0, by='reader'), None
            evidence.add(row, body)          # saved link by link: an interrupted read loses nothing
            emit(f'{row["status"]}: {host}')
            statuses.append(row['status'])

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(host_job, by_host.items()))
    return Counter(statuses)


# ---------------------------------------------------------------- slowed links, once more ---------

class GentleWeb(SafeWeb):
    """The same reader at a gentler pace: one request a minute to a site, and a floor between any two requests. A
    "slow down" is not asked again at once: the retry is the asking again."""

    def __init__(self, *, site_gap_s: float = RETRY_SITE_GAP_S, gap_s: float = RETRY_GAP_S, **kw):
        super().__init__(min_interval_s=0, per_host_cap=HOST_DAILY_CAP, run_cap=100_000, **kw)
        self.site_gap_s, self.gap_s = site_gap_s, gap_s
        self._next, self._site_next, self._gap_lock = float('-inf'), {}, threading.Lock()

    def _once(self, url, *args, **kw):
        site = site_of(host_of(url))
        while True:
            with self._gap_lock:
                now = self._clock()
                wait = max(self._next, self._site_next.get(site, float('-inf'))) - now
                if wait <= 0:
                    self._next, self._site_next[site] = now + self.gap_s, now + self.site_gap_s
                    break
            self._sleep(min(wait, 1.0))
        return super()._once(url, *args, **kw)

    def _slowed(self, *args):
        slow = super()._slowed(*args)
        slow.retry_in = None
        return slow


def site_of(host: str) -> str:
    return host.removeprefix('www.')


def slowed_links(transcripts: list[dict], evidence: Evidence) -> list[dict]:
    """Links some reply is still graded on as "slowed" with no retry yet, for every product alike."""
    out: dict[str, dict] = {}
    for t in transcripts:
        for turn in t['turns']:
            if turn['status'] != 'ok':
                continue
            at = utc(turn['replied_at'])
            for url in links_of(turn):
                row = evidence.best(url, at)
                if row and row['status'] == 'slowed' and not row.get('retry'):
                    old = out.setdefault(url, dict(url=url, host=host_of(url), shown_at=at))
                    old['shown_at'] = min(old['shown_at'], at)
    return sorted(out.values(), key=lambda r: r['shown_at'])


def retry_slowed(transcripts: list[dict], evidence: Evidence, *, web: GentleWeb | None = None, now=None,
                 clock=time.monotonic, sleep=time.sleep, workers: int = RETRY_WORKERS, emit=print,
                 fallback: bool = False) -> Counter:
    """Read every slowed link once more. The first attempt's record stays; the new one carries ``retry``. A link the
    site would not let us ask for (robots.txt slowed, the site resting, its reads of the day used) gets no record, so a
    later start asks for it; a link asked for is never asked again."""
    now = now or (lambda: datetime.now(timezone.utc))
    web = web or GentleWeb()
    queues: dict[str, list[str]] = {}
    for link in slowed_links(transcripts, evidence):
        queues.setdefault(site_of(link['host']), []).append(link['url'])
    ready, strikes, busy, checked = dict.fromkeys(queues, float('-inf')), Counter(), set(), set()
    counts: Counter = Counter()
    lock = threading.Lock()

    def leave(site, why):
        with lock:
            counts[why] += len(queues.pop(site))
        emit(f'{why}: {site}')

    def step(site, url):
        """One visit to a site; returns the seconds before the next one."""
        host = host_of(url)
        if evidence.host_reads(host, now().date().isoformat()) >= HOST_DAILY_CAP:
            return leave(site, 'left: the reads of the day are used')
        rest = rest_left(url, clock())
        if rest:
            return rest
        if host not in checked:              # robots.txt alone first: the page is asked a minute later
            try:
                web.robots_for(url)
            except FetchError as exc:
                strikes[site] += 1
                if strikes[site] >= RETRY_STRIKES:
                    return leave(site, 'left: robots.txt could not be read')
                return max(web.site_gap_s, rest_left(url, clock()))
            checked.add(host)
            return web.site_gap_s
        row, body = open_link(web, url, now, fallback)
        if row['status'] == 'slowed' and (row['reason'] or '').startswith('RESTING'):
            return max(web.site_gap_s, rest_left(url, clock()))      # nothing was sent: not an attempt
        evidence.add(dict(row, retry=True), body)
        with lock:
            queues[site].remove(url)
            counts[row['status']] += 1
        emit(f'{row["status"]}: {host} ({len(queues[site])} left)')
        strikes[site] = strikes[site] + 1 if row['status'] == 'slowed' else 0
        if strikes[site] >= RETRY_STRIKES and queues[site]:
            return leave(site, 'left: still slowed')
        return web.site_gap_s

    def worker():
        while True:
            with lock:
                for site in [s for s, q in queues.items() if not q]:
                    queues.pop(site)
                if not queues:
                    return
                free = [s for s in queues if s not in busy and ready[s] <= clock()]
                site = max(free, key=lambda s: len(queues[s]), default=None)   # the longest queue decides how long it takes
                if site:
                    busy.add(site)
                    url = queues[site][0]
            if not site:
                sleep(1.0)
                continue
            try:
                wait = step(site, url)
            finally:
                with lock:
                    busy.discard(site)
            ready[site] = clock() + (wait or 0)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for done in [ex.submit(worker) for _ in range(workers)]:
            done.result()
    return counts


# ---------------------------------------------------------------- what became of a link ----------


# ---------------------------------------------------------------- a browser read, after a miss ----

# The agentic experiment's stage 1 (--browser): a link whose page was slowed, timed out or came back empty (a page
# built by scripts) is opened once in a real browser, a few minutes later, at a calm pace. robots.txt is checked first;
# a login, a refusal or a bot check ends it and is never worked around. The page text the browser shows is saved.
BROWSER_AFTER = ('slowed', 'failed', 'empty')
BROWSER_SITE_GAP_S = 20.0
BROWSER_TIMEOUT_S = 30
BOT_PAGE = re.compile(r'(captcha|cf-chl|just a moment|verify you are human|are you a robot|attention required|'
                      r'access denied)', re.I)


def browser_exe() -> str | None:
    """A Chromium already on this computer (TECHSCOUT_BROWSER, else the newest Playwright one); nothing is downloaded."""
    import os
    if os.environ.get('TECHSCOUT_BROWSER'):
        return os.environ['TECHSCOUT_BROWSER']
    root = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local') / 'ms-playwright'
    found = sorted(root.glob('chromium-*/chrome-win*/chrome.exe'), key=lambda p: int(p.parts[-3].split('-')[1]))
    return str(found[-1]) if found else None


def browser_status(http: int | None, title: str, text: str) -> str:
    if BOT_PAGE.search(f'{title}\n{text[:3000]}'):
        return 'bot_check'
    if http == 429:
        return 'slowed'
    if http in (401, 403):
        return 'refused'
    if http in (404, 410):
        return 'gone'
    if http is None or http >= 400:
        return 'failed'
    return 'opened'


def browser_read(web: SafeWeb, url: str, now, *, opener=None) -> tuple[dict, bytes | None]:
    """One calm browser visit. ``opener(url)`` returns (http status, final url, title, html, visible text)."""
    row = dict(url=url, host=host_of(url), read_at=now().isoformat(timespec='seconds'), status=None, reason=None,
               requested=False, final_url=None, http=None, sha256=None, facts=None, attempts=1, by='browser')
    if login_wall(row['host']):
        return dict(row, status='login', reason='the site shows its pages only after a login'), None
    try:
        allowed = web.robots_for(url).allows(url)
    except FetchError as exc:
        return dict(row, status='failed', reason=f'robots.txt: {exc.code}'), None
    if not allowed:
        return dict(row, status='robots', reason='robots.txt does not allow this page'), None
    try:
        http, final, title, html, text = (opener or _chromium)(url)
    except Exception as exc:  # noqa: BLE001 - a browser failure is a failed read, never a pass
        return dict(row, status='failed', reason=f'browser: {type(exc).__name__}', requested=True), None
    row.update(requested=True, http=http, final_url=final, read_at=now().isoformat(timespec='seconds'))
    status = browser_status(http, title, text)
    if status != 'opened':
        return dict(row, status=status, reason='as the browser showed it'), None
    body = html.encode('utf-8')
    page = Page(url, final or url, http or 200, 'text/html', body, hashlib.sha256(body).hexdigest(), now(), 0)
    facts = facts_of(page)
    if not facts['product'] and len(facts['text']) < MIN_TEXT:
        return dict(row, status='empty', reason='no readable text even in a browser', facts=facts), body
    return dict(row, status='opened', facts=facts, sha256=page.sha256), body


def _chromium(url: str):
    from playwright.sync_api import sync_playwright
    exe = browser_exe()
    if exe is None:
        raise RuntimeError('no Chromium on this computer')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=exe, headless=True)
        try:
            page = browser.new_page()
            response = page.goto(url, wait_until='domcontentloaded', timeout=BROWSER_TIMEOUT_S * 1000)
            page.wait_for_timeout(2500)              # let the page's own scripts fill in prices and stock
            return (response.status if response else None, page.url, page.title(), page.content(),
                    page.inner_text('body'))
        finally:
            browser.close()


def browser_links(transcripts: list[dict], evidence: Evidence) -> list[str]:
    """Links some reply is graded on as slowed, failed or empty that have no browser read yet, for every product."""
    out = {}
    for t in transcripts:
        for turn in t['turns']:
            if turn['status'] != 'ok':
                continue
            at = utc(turn['replied_at'])
            for url in links_of(turn):
                row = evidence.best(url, at)
                if row and row['status'] in BROWSER_AFTER and not any(
                        r['url'] == url and r.get('by') == 'browser' for r in evidence.rows):
                    out.setdefault(url, at)
    return sorted(out, key=out.get)


def browser_pass(transcripts: list[dict], evidence: Evidence, *, web: SafeWeb | None = None, now=None, opener=None,
                 clock=time.monotonic, sleep=time.sleep, emit=print) -> Counter:
    """Open each wanted link once in the browser, one site at a time per BROWSER_SITE_GAP_S."""
    now = now or (lambda: datetime.now(timezone.utc))
    web = web or SafeWeb(min_interval_s=MIN_INTERVAL_S, per_host_cap=BATCH_HOST_CAP, run_cap=BATCH_CAP)
    last: dict[str, float] = {}
    counts: Counter = Counter()
    for url in browser_links(transcripts, evidence):
        site = site_of(host_of(url))
        wait = last.get(site, float('-inf')) + BROWSER_SITE_GAP_S - clock()
        if wait > 0:
            sleep(wait)
        row, body = browser_read(web, url, now, opener=opener)
        last[site] = clock()
        evidence.add(row, body)
        counts[row['status']] += 1
        emit(f'{row["status"]}: {host_of(url)} (browser)')
    return counts


def state_of(row: dict | None) -> str:
    """How a link ended, in one word. "gone" is the site's own answer that the page does not exist (404 or 410)."""
    if row is None:
        return 'never_read'
    if row['status'] == 'failed':
        code = re.search(r'the shop answered (\d+)', row.get('reason') or '')
        if code and code.group(1) in ('404', '410'):
            return 'gone'
        if code and code.group(1) in ('401', '403'):
            return 'refused'
    return row['status']


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='command', required=True)
    for name in ('check', 'read'):
        s = sub.add_parser(name)
        s.add_argument('transcripts', type=Path)
        if name != 'check':
            s.add_argument('--out', type=Path, required=True, help='the evidence folder')
        if name == 'read':
            s.add_argument('--live', action='store_true', help='really open the links (needs a yes first)')
            s.add_argument('--retry-slowed', action='store_true', help='read slowed links once more, gently')
            s.add_argument('--gentle', action='store_true', help='space first reads of one site (agentic stage 1)')
            s.add_argument('--browser', action='store_true',
                           help='open slowed, timed-out or empty pages once in a browser (agentic stage 1)')
            s.add_argument('--product-data', action='store_true',
                           help="after a slowed or timed-out page, read the shop's public product data (agentic stage 1)")
    args = ap.parse_args(argv)
    try:
        transcripts = load(args.transcripts)
    except ValueError as e:
        print(f'INVALID: {e}')
        return 1
    print(f'{len(transcripts)} transcripts: {dict(Counter(t["arm"] for t in transcripts))}')
    if args.command == 'check':
        have = {(t['arm'], t['item'], t['run']) for t in transcripts}
        print(f'not run yet: {len(set(c610.plan()) - have)} of {len(c610.plan())}')
        return 0
    evidence = Evidence(args.out)
    if getattr(args, 'browser', False):
        links = browser_links(transcripts, evidence)
        print(f'{len(links)} links for a browser read on {len({site_of(host_of(u)) for u in links})} sites')
        if args.live:
            print(dict(browser_pass(transcripts, evidence)))
        else:
            print('Nothing was opened: --live was not given.')
        return 0
    if args.retry_slowed:
        links = slowed_links(transcripts, evidence)
        sites = Counter(site_of(x['host']) for x in links)
        day = datetime.now(timezone.utc).date().isoformat()
        full = {h for h in {x['host'] for x in links} if evidence.host_reads(h, day) >= HOST_DAILY_CAP}
        longest = max(sites.values(), default=0)
        print(f'{len(links)} slowed links on {len(sites)} sites, at most {longest} on one; at least '
              f'{max(longest + 1, (len(links) + len(sites)) * RETRY_GAP_S / 60):.0f} minutes; {len(full)} hosts used '
              'their reads of the day')
        if args.live:
            print(dict(retry_slowed(transcripts, evidence, fallback=args.product_data)),
                  f'{len(slowed_links(transcripts, evidence))} still to retry')
        else:
            print('Nothing was opened: --live was not given.')
        return 0
    links = wanted(transcripts, evidence, datetime.now(timezone.utc))
    print(f'{len(links)} links on {len({x["host"] for x in links})} hosts to open, {sum(x["late"] for x in links)} late')
    if not args.live:
        print('Nothing was opened: --live was not given.')
        return 0
    print(dict(read_links(transcripts, evidence, gentle=args.gentle, fallback=args.product_data)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
