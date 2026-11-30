"""The #382 manual baseline, "known shops" (Amendment 1): timed checks of the buyer's habitual shops.

The protocol is eval/manual-baseline/README.md. This helper:

- before the first request, asks the searcher to list from habit, before seeing any request, the shops
  he would check for each category, and records the list with its UTC time. The list is never edited;
  ``amend-shops`` adds a new dated version with its reason, which applies only to later requests;
- shows the 20 holdout-20 requests one at a time, in the order fixed by SEED: the request text and the
  listed shops for its category, nothing else. It reads only the two request files (never an
  expectations file, a run output or a grade);
- times each request: about 1 minute a shop, a warning at every minute, a hard cap at 4:00;
- asks for the record (shops checked, the best matching offer or "not found" with its reason), refuses an
  incomplete one or an offer from an unlisted shop, and writes the answer as an A1 capture (system
  ``manual-search``) that eval/grade_blind.py can grade blind, plus one line in a run log that is never
  passed to the graders.

    python eval/manual_baseline.py next          # the shop list first, then the next request; repeat
    python eval/manual_baseline.py status        # progress (ids only, no text)
    python eval/manual_baseline.py validate      # check the shop list, every record and capture
    python eval/manual_baseline.py amend-shops --reason "..."   # a new dated shop-list version

Nothing here opens a network connection.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import random
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.competitors import capture as cap  # noqa: E402

SEED = 382
REQUEST_IDS = tuple(f'H{i:02d}' for i in range(1, 21))
REQUEST_FILES = ('acceptance/scout/requests/holdout-10.json', 'acceptance/scout/requests/holdout-10b.json')
OUT_DIR = 'acceptance/scout/eval-289/manual'
LOG_NAME = 'run-log.jsonl'
# The request files' category -> what the searcher is asked about.
CATEGORIES = {'phone': 'phones', 'laptop': 'laptops', 'tablet': 'tablets', 'monitor': 'monitors',
              'audio': 'headphones and earbuds'}
SECONDS_PER_SHOP = 60
BUDGET_SECONDS = 240                      # hard cap per request
RUNS_STARTED = datetime(2026, 11, 30, 14, 0, tzinfo=timezone.utc)   # #289 runs started
WINDOW_END = RUNS_STARTED + timedelta(hours=48)
OUTCOMES = ('offer', 'none', 'question')
NOT_STATED = 'not stated'
LIST_KEYS = ('event', 'version', 'listed_at', 'shops', 'reason')
RECORD_KEYS = ('event', 'request_id', 'position', 'category', 'shop_list_version', 'started_at', 'ended_at',
               'minutes_used', 'over_budget', 'interrupted', 'hours_after_runs_started', 'within_window',
               'shops_checked', 'pages_visited', 'shop_urls', 'outcome', 'offer', 'reason', 'question', 'notes')
OFFER_KEYS = ('shop', 'title', 'url', 'price', 'currency', 'stock', 'condition', 'why', 'lebanese_shop')


def order(seed: int = SEED, ids=REQUEST_IDS) -> list[str]:
    """The fixed request order: the ids shuffled once with ``random.Random(seed)``."""
    out = list(ids)
    random.Random(seed).shuffle(out)
    return out


def load_requests(root: Path = ROOT) -> dict[str, dict]:
    """Request id -> {text, category}, from the request files only. Any other field is dropped."""
    found = {}
    for name in REQUEST_FILES:
        data = json.loads((root / name).read_text(encoding='utf-8'))
        for r in data['requests']:
            found[r['id']] = dict(text=r['text'], category=r['category'])
    missing = [i for i in REQUEST_IDS if i not in found]
    if missing:
        raise ValueError(f'request files lack {missing}')
    unknown = sorted({found[i]['category'] for i in REQUEST_IDS} - set(CATEGORIES))
    if unknown:
        raise ValueError(f'categories without a shop list: {unknown}')
    return {i: found[i] for i in REQUEST_IDS}


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def capture_path(out: Path, request_id: str) -> Path:
    return out / f'{request_id}-{cap.MANUAL_SYSTEM}.json'


def same_shop(a: str, b: str) -> bool:
    return a.strip().casefold() == b.strip().casefold()


def listed(shops: list[str], name: str) -> bool:
    return any(same_shop(s, name) for s in shops)


def _text(value) -> bool:
    return isinstance(value, str) and value.strip() != '' and not value.strip().startswith('[')


# ---------------------------------------------------------------- shop list ----------------------

def parse_shop_names(text: str) -> list[str]:
    """'Class, iStyle , class' -> ['Class', 'iStyle']: comma-separated, trimmed, once each."""
    names = []
    for part in (text or '').split(','):
        name = part.strip()
        if name and not listed(names, name):
            names.append(name)
    return names


def validate_shop_list(entry, version: int) -> list[str]:
    if not isinstance(entry, dict):
        return ['shop list: not an object']
    errors = [f'shop list: missing {k!r}' for k in LIST_KEYS if k not in entry]
    errors += [f'shop list: unknown key {k!r}' for k in entry if k not in LIST_KEYS]
    if errors:
        return errors
    if entry['event'] != 'shop_list':
        errors.append('shop list: event must be "shop_list"')
    if entry['version'] != version:
        errors.append(f'shop list: version must be {version} (versions are numbered in order)')
    if not cap.is_utc_iso(entry['listed_at']):
        errors.append('shop list: listed_at must be an ISO timestamp in UTC')
    shops = entry['shops']
    if not isinstance(shops, dict) or set(shops) != set(CATEGORIES):
        errors.append(f'shop list: needs exactly the categories {sorted(CATEGORIES)}')
    else:
        for category, names in shops.items():
            if not isinstance(names, list) or not names or not all(_text(n) for n in names):
                errors.append(f'shop list: {category} needs at least one shop name')
            elif any(',' in n for n in names) or len(parse_shop_names(','.join(names))) != len(names):
                errors.append(f'shop list: {category} has a repeated or comma-joined name')
    if version == 1 and entry['reason'] is not None:
        errors.append('shop list: version 1 has no amendment reason')
    if version > 1 and not _text(entry['reason']):
        errors.append('shop list: an amendment needs its reason')
    return errors


def shop_lists(log: list[dict]) -> dict[int, dict]:
    return {e['version']: e for e in log if e.get('event') == 'shop_list' and isinstance(e.get('version'), int)}


def list_in_force(lists: dict[int, dict], at: datetime) -> int | None:
    """The newest shop-list version made at or before ``at``."""
    versions = [v for v, e in lists.items() if cap.is_utc_iso(e.get('listed_at')) and parse_iso(e['listed_at']) <= at]
    return max(versions) if versions else None


# ---------------------------------------------------------------- records ------------------------

def validate_record(rec, lists: dict[int, dict] | None = None, categories: dict[str, str] | None = None) -> list[str]:
    """Errors in one run-log record; an empty list means it is complete.

    ``lists`` (shop-list versions) and ``categories`` (request id -> category) enable the shop checks."""
    if not isinstance(rec, dict):
        return ['record: not an object']
    errors = [f'record: missing {k!r}' for k in RECORD_KEYS if k not in rec]
    errors += [f'record: unknown key {k!r}' for k in rec if k not in RECORD_KEYS]
    if errors:
        return errors
    if rec['event'] != 'record':
        errors.append('event: must be "record"')
    if rec['request_id'] not in REQUEST_IDS:
        errors.append('request_id: not a holdout-20 id')
    elif rec['position'] != order().index(rec['request_id']) + 1:
        errors.append('position: does not match the seeded order')
    if rec['category'] not in CATEGORIES:
        errors.append(f'category: must be one of {sorted(CATEGORIES)}')
    elif categories and categories.get(rec['request_id']) != rec['category']:
        errors.append("category: not the request's category")
    times_ok = True
    for key in ('started_at', 'ended_at'):
        if not cap.is_utc_iso(rec[key]):
            errors.append(f'{key}: must be an ISO timestamp in UTC')
            times_ok = False
    if times_ok:
        start, end = parse_iso(rec['started_at']), parse_iso(rec['ended_at'])
        if end < start:
            errors.append('ended_at: before started_at')
        else:
            minutes = minutes_between(start, end)
            if rec['minutes_used'] != minutes:
                errors.append(f'minutes_used: {rec["minutes_used"]!r} is not {minutes!r}')
            if rec['over_budget'] != ((end - start).total_seconds() > BUDGET_SECONDS):
                errors.append('over_budget: does not match the times')
            if rec['hours_after_runs_started'] != hours_after(end):
                errors.append('hours_after_runs_started: does not match ended_at')
            if rec['within_window'] != (end <= WINDOW_END):
                errors.append('within_window: does not match ended_at')
    if not isinstance(rec['interrupted'], bool):
        errors.append('interrupted: must be true or false')
    checked = rec['shops_checked']
    if not isinstance(checked, list) or not all(_text(s) for s in checked):
        errors.append('shops_checked: must be a list of shop names')
        checked = []
    if lists is not None:
        entry = lists.get(rec['shop_list_version'])
        if entry is None:
            errors.append('shop_list_version: no such shop list in the run log')
        elif times_ok and list_in_force(lists, parse_iso(rec['started_at'])) != rec['shop_list_version']:
            errors.append('shop_list_version: not the list in force when the request started')
        elif rec['category'] in CATEGORIES:
            allowed = entry['shops'][rec['category']]
            errors += [f'shops_checked: {s!r} is not on the {rec["category"]} list' for s in checked
                       if not listed(allowed, s)]
    pages = rec['pages_visited']
    if not isinstance(pages, int) or isinstance(pages, bool) or pages < 0:
        errors.append('pages_visited: must be a whole number, 0 or more')
    urls = rec['shop_urls']
    if not isinstance(urls, list) or not all(cap.is_http_url(u) for u in urls):
        errors.append('shop_urls: must be a list of http(s) URLs')
        urls = []
    if isinstance(pages, int) and pages < len(urls):
        errors.append('pages_visited: fewer than the shop URLs listed')
    outcome = rec['outcome']
    if outcome not in OUTCOMES:
        errors.append(f'outcome: must be one of {OUTCOMES}')
    if not isinstance(rec['notes'], str):
        errors.append('notes: must be text (may be empty)')
    if outcome == 'offer':
        errors += validate_offer(rec['offer'])
        offer = rec['offer'] if isinstance(rec['offer'], dict) else {}
        if rec['reason'] is not None or rec['question'] is not None:
            errors.append('an offer record has no reason or question')
        if not urls:
            errors.append('shop_urls: an offer needs at least the chosen page')
        if offer.get('url') and urls and offer['url'] not in urls:
            errors.append('shop_urls: must include the chosen offer URL')
        if _text(offer.get('shop')) and not listed(checked, offer['shop']):
            errors.append('offer.shop: must be one of the shops checked')
    elif outcome == 'none':
        if rec['offer'] is not None or rec['question'] is not None:
            errors.append('a "not found" record has no offer or question')
        if not _text(rec['reason']):
            errors.append('reason: "not found" needs its reason')
    elif outcome == 'question':
        if rec['offer'] is not None or rec['reason'] is not None:
            errors.append('a question record has no offer or reason')
        if not _text(rec['question']):
            errors.append('question: must be the question to the buyer')
    return errors


def validate_offer(offer) -> list[str]:
    if not isinstance(offer, dict):
        return ['offer: missing']
    errors = [f'offer: missing {k!r}' for k in OFFER_KEYS if k not in offer]
    errors += [f'offer: unknown key {k!r}' for k in offer if k not in OFFER_KEYS]
    if errors:
        return errors
    for key in ('shop', 'title', 'stock', 'condition', 'why'):
        if not _text(offer[key]):
            errors.append(f'offer.{key}: required (write "{NOT_STATED}" when the page says nothing)'
                          if key in ('stock', 'condition') else f'offer.{key}: required')
    if not cap.is_http_url(offer['url']):
        errors.append('offer.url: must be an http(s) URL')
    if not isinstance(offer['price'], str) or cap.normalize_amount(offer['price']) != offer['price']:
        errors.append('offer.price: must be the listed amount as a plain positive number like "799.00"')
    if offer['currency'] not in cap.CURRENCIES:
        errors.append(f'offer.currency: must be one of {cap.CURRENCIES}')
    if offer['lebanese_shop'] not in (True, False, None):
        errors.append('offer.lebanese_shop: must be true, false or null (unclear)')
    return errors


def minutes_between(start: datetime, end: datetime) -> str:
    seconds = Decimal(str((end - start).total_seconds()))
    return str((seconds / 60).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def hours_after(end: datetime) -> str:
    seconds = Decimal(str((end - RUNS_STARTED).total_seconds()))
    return str((seconds / 3600).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP))


def reply_text(rec: dict) -> str:
    """What the buyer is told, in one fixed wording for every answer, so graders see no process notes."""
    if rec['outcome'] == 'question':
        return rec['question'].strip()
    if rec['outcome'] == 'none':
        return f'No suitable offer found. {rec["reason"].strip()}'
    o = rec['offer']
    return '\n'.join([
        f'Best offer found: {o["title"].strip()} at {o["shop"].strip()}, {o["currency"]} {o["price"]} '
        '(listed price, before VAT and delivery).',
        f'Stock on the shop page: {o["stock"].strip()}.',
        f'Condition on the shop page: {o["condition"].strip()}.',
        f'Why this one: {o["why"].strip()}',
        f'Link: {o["url"]}',
    ])


def to_capture(rec: dict) -> dict:
    """The A1 capture for one record. The fact check is the searcher's own reading of the chosen page."""
    text = reply_text(rec)
    offers, checks = [], []
    if rec['outcome'] == 'offer':
        o = rec['offer']
        offers.append(dict(shop=o['shop'].strip(), title=o['title'].strip(), price=o['price'],
                           currency=o['currency'], stock_claim=o['stock'].strip(),
                           condition_claim=o['condition'].strip(), url=o['url']))
        checks.append(dict(url=o['url'], checked_at=rec['ended_at'], page_price=f'{o["currency"]} {o["price"]}',
                           page_stock=o['stock'].strip(), lebanese_shop=o['lebanese_shop']))
    return dict(request_id=rec['request_id'], system=cap.MANUAL_SYSTEM, captured_at=rec['ended_at'],
                reply_text=text, offers=offers, links=cap.extract_links(text), screenshot=None,
                fact_checks=checks)


def capture_problems(capture: dict) -> list[str]:
    problems = cap.validate(capture) + cap.ungrounded(capture)
    if capture.get('system') != cap.MANUAL_SYSTEM:
        problems.append(f'system: must be {cap.MANUAL_SYSTEM}')
    return problems


# ---------------------------------------------------------------- run log ------------------------

def read_log(out: Path) -> list[dict]:
    path = out / LOG_NAME
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def append_log(out: Path, entry: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with (out / LOG_NAME).open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + '\n')


def done_ids(out: Path) -> set[str]:
    return {e['request_id'] for e in read_log(out) if e.get('event') == 'record'}


def started(out: Path) -> dict[str, dict]:
    return {e['request_id']: e for e in read_log(out) if e.get('event') == 'start'}


# ---------------------------------------------------------------- interactive --------------------

class Session:
    """The shop list, then one request, start to saved capture. ``ask``, ``now``, ``say`` and ``timer`` are
    injectable for tests."""

    def __init__(self, out: Path, requests: dict[str, dict], *, ask=input, now=None, say=print,
                 timer=threading.Timer):
        self.out, self.requests, self.ask, self.say, self.timer = out, requests, ask, say, timer
        self.now = now or (lambda: datetime.now(timezone.utc))

    def _prompt(self, label: str, check, *, allow_empty=False) -> str:
        while True:
            value = self.ask(f'{label}: ').strip()
            if not value and allow_empty:
                return value
            problem = check(value) if value else 'required'
            if not problem:
                return value
            self.say(f'  not accepted: {problem}')

    def _text(self, label: str, *, allow_empty=False) -> str:
        return self._prompt(label, lambda v: None if not v.startswith('[') else 'do not start with "["',
                            allow_empty=allow_empty)

    def _yes(self, label: str) -> bool:
        return self._prompt(f'{label} [y/n]', lambda v: None if v.lower()[:1] in ('y', 'n') else 'y or n'
                            ).lower().startswith('y')

    def _urls(self) -> list[str]:
        self.say('Pages you opened on those shops: one URL per line, an empty line to finish.')
        urls = []
        while True:
            value = self.ask('  URL: ').strip()
            if not value:
                return urls
            if not cap.is_http_url(value):
                self.say('  not accepted: must start with http:// or https://')
                continue
            if value not in urls:
                urls.append(value)

    # ---- the shop list
    def make_shop_list(self, *, reason: str | None = None) -> dict:
        lists = shop_lists(read_log(self.out))
        version = max(lists, default=0) + 1
        if version == 1:
            self.say('Before any request: list the shops you would check, from habit, without looking anything')
            self.say('up. Comma-separated shop names for each category. Once saved, this list cannot be changed.')
        else:
            self.say(f'Amendment: shop list version {version}. It applies only to requests started after it.')
        while True:
            shops = {}
            for category, label in CATEGORIES.items():
                shops[category] = parse_shop_names(self._prompt(
                    f'Shops for {label}',
                    lambda v: None if parse_shop_names(v) and not any(n.startswith('[') for n in parse_shop_names(v))
                    else 'at least one shop name'))
            for category, label in CATEGORIES.items():
                self.say(f'  {label}: {", ".join(shops[category])}')
            if self._yes('Save this list? It is final'):
                break
        entry = dict(event='shop_list', version=version, listed_at=iso(self.now()), shops=shops, reason=reason)
        problems = validate_shop_list(entry, version)
        if problems:
            raise ValueError('; '.join(problems))
        append_log(self.out, entry)
        self.say(f'Shop list version {version} saved at {entry["listed_at"]}.')
        return entry

    def _countdown(self):
        """A warning at every minute, counted from now (the moment the request is shown); stop at the cap."""
        timers = []
        for used in range(SECONDS_PER_SHOP, BUDGET_SECONDS + 1, SECONDS_PER_SHOP):
            msg = (f'\a\n*** {BUDGET_SECONDS // 60}:00 cap reached. STOP now and press Enter. ***'
                   if used == BUDGET_SECONDS else f'\n--- {used // 60}:00 used: move on to the next shop ---')
            t = self.timer(used, self.say, args=(msg,))
            t.daemon = True
            t.start()
            timers.append(t)
        return timers

    def next(self) -> int:
        if not shop_lists(read_log(self.out)):
            self.make_shop_list()
        lists = shop_lists(read_log(self.out))
        sequence = order()
        done = done_ids(self.out)
        todo = [rid for rid in sequence if rid not in done]
        if not todo:
            self.say('All 20 requests are done. Run: python eval/manual_baseline.py validate')
            return 0
        rid = todo[0]
        position = sequence.index(rid) + 1
        category = self.requests[rid]['category']
        begun = started(self.out).get(rid)
        if begun:
            version = begun['shop_list_version']
            shops = lists[version]['shops'][category]
            self.say(f'Request {position} of 20 ({rid}) was shown at {begun["started_at"]} and has no record yet.')
            self.say('Do not search again. Enter the record from what you found; it is marked "interrupted".')
            self.say('Request: ' + self.requests[rid]['text'])
            self.say(f'Listed shops: {", ".join(shops)}')
            started_at, interrupted = parse_iso(begun['started_at']), True
            ended_at = self.now()
        else:
            self.say(f'Request {position} of 20 ({rid}). Only your listed shops: their own sites and public social '
                     'pages. No Google, no other shop, no AI tools, no messages, no sign-in.')
            self.ask('Press Enter to show the request and start the timer.')
            started_at, interrupted = self.now(), False
            version = list_in_force(lists, started_at)
            shops = lists[version]['shops'][category]
            append_log(self.out, dict(event='start', request_id=rid, position=position, shop_list_version=version,
                                      started_at=iso(started_at)))
            cap_at = started_at + timedelta(seconds=BUDGET_SECONDS)
            self.say('')
            self.say('=' * 72)
            self.say(self.requests[rid]['text'])
            self.say('=' * 72)
            self.say(f'Check only: {", ".join(shops)} (about 1 minute each).')
            self.say(f'Started {iso(started_at)}. Hard cap at {iso(cap_at)} '
                     f'({cap_at.astimezone().strftime("%H:%M:%S")} local).')
            timers = self._countdown()
            self.ask('Press Enter when you stop (cap reached, or you are done). ')
            for t in timers:
                t.cancel()
            ended_at = self.now()
        elapsed = (ended_at - started_at).total_seconds()
        self.say(f'Time used: {minutes_between(started_at, ended_at)} min'
                 + (f' (OVER the {BUDGET_SECONDS // 60}:00 cap: record only what you had found by then)'
                    if elapsed > BUDGET_SECONDS else ''))
        rec = self._record(rid, position, category, version, shops, started_at, ended_at, interrupted)
        problems = validate_record(rec, lists, {rid: category})
        capture = to_capture(rec) if not problems else None
        if capture is not None:
            problems = capture_problems(capture)
        if problems:   # the prompts should prevent this; never save a record that fails
            self.say('Not saved: ' + '; '.join(problems))
            return 1
        path = capture_path(self.out, rid)
        path.write_text(json.dumps(capture, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        append_log(self.out, rec)
        self.say(f'Saved {path.name}. {len(done) + 1} of 20 done.')
        return 0

    def _record(self, rid, position, category, version, shops, started_at, ended_at, interrupted) -> dict:
        checked = [s for s in shops if self._yes(f'Did you check {s}?')]
        pages = int(self._prompt('Pages opened in all (a count)', lambda v: None if v.isdigit() else 'a whole number'))
        urls = self._urls()
        outcome = 'none'
        if checked:
            outcome = {'o': 'offer', 'n': 'none', 'q': 'question'}[self._prompt(
                'Outcome: [o]ffer found, [n]ot found, [q]uestion to the buyer',
                lambda v: None if v.lower()[:1] in ('o', 'n', 'q') else 'o, n or q').lower()[:1]]
        offer = reason = question = None
        if outcome == 'offer':
            for i, s in enumerate(checked, 1):
                self.say(f'  {i}. {s}')
            pick = int(self._prompt('Which shop (number)',
                                    lambda v: None if v.isdigit() and 1 <= int(v) <= len(checked)
                                    else f'1 to {len(checked)}'))
            url = self._prompt('Offer URL (the product page)', lambda v: None if cap.is_http_url(v) else 'an http(s) URL')
            if url not in urls:
                urls.append(url)
            offer = dict(
                shop=checked[pick - 1],
                title=self._text('Product title as listed on the page'),
                url=url,
                price=cap.normalize_amount(self._prompt(
                    'Listed price, number only (e.g. 1199 or 89,500,000)',
                    lambda v: None if cap.normalize_amount(v) else 'a positive amount; never 0')),
                currency=self._prompt('Currency [USD/LBP]', lambda v: None if v.upper() in cap.CURRENCIES
                                      else 'USD or LBP').upper(),
                stock=self._text(f'Stock wording on the page, as written (or "{NOT_STATED}")'),
                condition=self._text(f'Condition wording on the page, as written (or "{NOT_STATED}")'),
                why=self._text('Why this offer, in one line to the buyer'),
                lebanese_shop={'y': True, 'n': False, 'u': None}[self._prompt(
                    'Lebanese shop? [y]es / [n]o / [u]nclear',
                    lambda v: None if v.lower()[:1] in ('y', 'n', 'u') else 'y, n or u').lower()[:1]],
            )
            if pages < len(urls):
                pages = len(urls)
                self.say(f'  pages opened raised to {pages}, the number of URLs listed')
        elif outcome == 'none':
            reason = self._text('Reason, in one line to the buyer (e.g. "None of the shops lists it new in stock.")')
        else:
            question = self._text('The question you would ask the buyer')
        notes = self._text('Notes (free text, never shown to graders; Enter for none)', allow_empty=True)
        return dict(event='record', request_id=rid, position=position, category=category,
                    shop_list_version=version, started_at=iso(started_at), ended_at=iso(ended_at),
                    minutes_used=minutes_between(started_at, ended_at),
                    over_budget=(ended_at - started_at).total_seconds() > BUDGET_SECONDS,
                    interrupted=interrupted, hours_after_runs_started=hours_after(ended_at),
                    within_window=ended_at <= WINDOW_END, shops_checked=checked, pages_visited=pages,
                    shop_urls=urls, outcome=outcome, offer=offer, reason=reason, question=question, notes=notes)


# ---------------------------------------------------------------- checks -------------------------

def validate_folder(out: Path, categories: dict[str, str] | None = None) -> list[str]:
    problems = []
    log = read_log(out)
    lists = shop_lists(log)
    versions = [e.get('version') for e in log if e.get('event') == 'shop_list']
    if versions != list(range(1, len(versions) + 1)):
        problems.append(f'{LOG_NAME}: shop-list versions must be 1, 2, ... in order, each once')
    for v, entry in lists.items():
        problems += [f'{LOG_NAME} shop list v{v}: {p}' for p in validate_shop_list(entry, v)]
    first_list = next((i for i, e in enumerate(log) if e.get('event') == 'shop_list'), None)
    first_start = next((i for i, e in enumerate(log) if e.get('event') == 'start'), None)
    if first_start is not None and (first_list is None or first_list > first_start):
        problems.append(f'{LOG_NAME}: a request was shown before the shop list was recorded')
    records = {}
    for e in log:
        if e.get('event') == 'record':
            if e.get('request_id') in records:
                problems.append(f'{LOG_NAME}: {e.get("request_id")} recorded twice')
            records[e.get('request_id')] = e
            problems += [f'{LOG_NAME} {e.get("request_id")}: {p}' for p in validate_record(e, lists, categories)]
    for path in sorted(out.glob(f'*-{cap.MANUAL_SYSTEM}.json')):
        data = json.loads(path.read_text(encoding='utf-8'))
        problems += [f'{path.name}: {p}' for p in capture_problems(data)]
        rid = data.get('request_id')
        if path.name != capture_path(out, rid).name:
            problems.append(f'{path.name}: file name does not match request {rid}')
        if rid not in records:
            problems.append(f'{path.name}: no record in {LOG_NAME}')
        elif data != to_capture(records[rid]):
            problems.append(f'{path.name}: differs from its record in {LOG_NAME}')
    for rid in records:
        if not capture_path(out, rid).exists():
            problems.append(f'{rid}: recorded but no capture file')
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('command', choices=('next', 'status', 'validate', 'amend-shops'), nargs='?', default='next')
    parser.add_argument('--reason', help='with amend-shops: why the list changes (required)')
    parser.add_argument('--out', default=str(ROOT / OUT_DIR))
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stdin):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    out = Path(args.out)
    if args.command == 'status':
        done = done_ids(out)
        lists = shop_lists(read_log(out))
        print(f'shop list: {"version " + str(max(lists)) if lists else "not made yet"}; '
              f'{len(done)} of 20 done; next: {next((r for r in order() if r not in done), "none")}')
        return 0
    if args.command == 'validate':
        requests = load_requests()
        problems = validate_folder(out, {rid: r['category'] for rid, r in requests.items()})
        for p in problems:
            print(p)
        print(f'{"FAIL" if problems else "ok"}: {len(done_ids(out))} of 20 recorded')
        return 1 if problems else 0
    if args.command == 'amend-shops':
        if not _text(args.reason):
            print('refusing: an amendment needs --reason "<why>"', file=sys.stderr)
            return 2
        if not shop_lists(read_log(out)):
            print('refusing: there is no shop list to amend yet; run next', file=sys.stderr)
            return 2
        Session(out, load_requests()).make_shop_list(reason=args.reason.strip())
        return 0
    return Session(out, load_requests()).next()


if __name__ == '__main__':
    sys.exit(main())
