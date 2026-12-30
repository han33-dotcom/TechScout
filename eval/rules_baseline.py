"""Rules-only baseline (#383): keyword match on the pinned catalogue snapshot, then the cheapest listing.

No model, no network. It answers each request with the cheapest catalogue listing whose text contains
the request's brand and model words, within the request's budget ceiling, and writes one capture per
request in the A1 capture format (`eval/competitors/capture.py`, #309), so the blind grader can grade it
with the other arms. It exists to show, with numbers, where rules alone fail: vague needs, Arabic and
Arabizi, and variant judgement.

    python eval/rules_baseline.py run --snapshot var/scout-catalog \
        --requests results/questions/eval-20.json results/questions/holdout-20.json \
        --out results/2-first-engine-test/data/answers-without-ai
    python eval/rules_baseline.py validate results/2-first-engine-test/data/answers-without-ai/*-rules-baseline.json

The rules, in order (each one is deliberately plain; see eval/rules_baseline.md):

1. Tokens: lower case, "256 GB" -> "256gb", runs of ASCII letters and digits. Other scripts are dropped.
2. Budget: "under/below/less than X" is a strict ceiling (< X), "up to/max/no more than/within X" an
   inclusive one (<= X). "around/about X" is a preference and filters nothing. An amount needs a
   currency mark or to be at least 50, so "under 2 kg" is not a budget.
3. Brand and model words: a known brand (or a product line that implies one, "iphone" -> apple), every
   product-line word ("galaxy", "iphone") and every request word that holds a digit ("s24", "256gb",
   "15") must appear in the listing's title, variant titles, SKUs or vendor. Extra listing words such as
   "pro" or "fe" are not penalised: that is the variant failure mode the baseline is meant to show.
4. A request with no brand, line or model word is a needs request: a listing matches when it names the
   request's category ("laptop", "earbuds"...). Nothing else about the need is understood.
5. A listing is dropped when it has no price (an unknown amount is never zero), is marked out of
   stock, or is used/refurbished/open-box while the request did not ask for that.
6. The cheapest remaining listing wins, USD first (LBP only when no USD listing matched, since there
   is no exchange rate here), ties broken by shop id and URL. No match gives an honest "no offer".

The price is the row's ``price_min``: for a product with several variants it is the cheapest variant's
price, whichever variant the request named. That is a second variant failure the rules cannot see.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('competitor_capture', ROOT / 'eval' / 'competitors' / 'capture.py')
capture_format = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(capture_format)

SYSTEM = 'rules-baseline'
MANIFEST = '_snapshot.json'   # written by ``catalogue.store fetch`` next to the shop files
CENT = Decimal('0.01')

# ---- tokens ------------------------------------------------------------------------------------
TOKEN = re.compile(r'[a-z0-9]+(?:\.[0-9]+)?')
UNIT_GAP = re.compile(r'(\d)\s+(gb|tb|mb|mah|hz|w)\b')
STOP = {
    'a', 'an', 'the', 'and', 'or', 'for', 'with', 'of', 'in', 'on', 'to', 'by', 'from', 'at', 'is', 'it',
    'i', 'im', 'me', 'my', 'we', 'you', 'your', 'need', 'want', 'looking', 'buy', 'get', 'find', 'show',
    'which', 'what', 'who', 'where', 'please', 'cheapest', 'cheap', 'best', 'good', 'price', 'prices',
    'shop', 'shops', 'store', 'stores', 'seller', 'sellers', 'lebanon', 'lebanese', 'beirut', 'new',
}


def tokens(text: str) -> list[str]:
    return TOKEN.findall(UNIT_GAP.sub(r'\1\2', (text or '').lower()))


def is_code(word: str) -> bool:
    """Letters and digits together, four characters or more ("wh1000xm5", "s24u")."""
    return len(word) >= 4 and any(c.isdigit() for c in word) and any(c.isalpha() for c in word)


# ---- brands, product lines, categories --------------------------------------------------------
BRANDS = {
    'apple', 'samsung', 'xiaomi', 'redmi', 'poco', 'oppo', 'realme', 'vivo', 'huawei', 'honor', 'oneplus',
    'google', 'nokia', 'motorola', 'infinix', 'tecno', 'nothing', 'sony', 'jbl', 'bose', 'beats',
    'soundcore', 'anker', 'sennheiser', 'logitech', 'lenovo', 'hp', 'dell', 'asus', 'acer', 'msi',
    'microsoft', 'razer', 'gigabyte', 'lg', 'philips', 'aoc', 'benq', 'viewsonic', 'marshall', 'jabra',
    'skullcandy', 'edifier', 'hyperx', 'steelseries', 'corsair', 'haylou', 'qcy', 'baseus', 'huion',
}
# A product line names its brand: a request for an "iPhone" is a request for Apple.
LINES = {
    'iphone': 'apple', 'ipad': 'apple', 'macbook': 'apple', 'airpods': 'apple', 'imac': 'apple',
    'galaxy': 'samsung', 'pixel': 'google', 'thinkpad': 'lenovo', 'ideapad': 'lenovo', 'legion': 'lenovo',
    'yoga': 'lenovo', 'zenbook': 'asus', 'vivobook': 'asus', 'rog': 'asus', 'tuf': 'asus',
    'pavilion': 'hp', 'omen': 'hp', 'victus': 'hp', 'elitebook': 'hp', 'xps': 'dell', 'inspiron': 'dell',
    'latitude': 'dell', 'alienware': 'dell', 'surface': 'microsoft', 'aspire': 'acer', 'nitro': 'acer',
    'predator': 'acer', 'swift': 'acer',
}
CATEGORIES = {
    'phone': {'phone', 'phones', 'smartphone', 'smartphones', 'mobile'},
    'laptop': {'laptop', 'laptops', 'notebook', 'notebooks', 'macbook'},
    'tablet': {'tablet', 'tablets', 'ipad'},
    'monitor': {'monitor', 'monitors'},
    'audio': {'headphones', 'headphone', 'headset', 'headsets', 'earbuds', 'earbud', 'earphones',
              'earphone', 'buds', 'airpods'},
}
NOT_NEW = {'used', 'refurbished', 'renewed', 'refurb', 'preowned', 'pre-owned', 'open box', 'open-box',
           'openbox', 'second hand', 'secondhand'}
BOUNDARY = r'(?<![a-z0-9])%s(?![a-z0-9])'

# ---- budget ------------------------------------------------------------------------------------
STRICT = ('under', 'below', 'less than', 'cheaper than')
INCLUSIVE = ('up to', 'upto', 'maximum', 'max', 'no more than', 'not more than', 'within', 'at most')
PREFERENCE = ('around', 'about', 'approximately', 'roughly', 'near')
_WORDS = '|'.join(re.escape(w) for w in sorted(STRICT + INCLUSIVE + PREFERENCE, key=len, reverse=True))
BUDGET = re.compile(
    rf'\b(?P<word>{_WORDS})\s*(?:of\s+)?(?P<pre>\$|usd|lbp|l\.l\.?|ll)?\s*'
    r'(?P<amount>\d[\d,]*(?:\.\d+)?)\s*(?P<k>k\b)?\s*(?P<post>\$|usd|dollars?|lbp|l\.l\.?|ll\b)?',
    re.IGNORECASE)
UNIT_AFTER = re.compile(r'\s*(?:"|(?:gb|tb|mb|mah|hz|w|inch|inches|in|mm|cm|kg|g|hours?|hrs?|h|p|mp|fps)\b)',
                        re.IGNORECASE)


@dataclass
class Budget:
    amount: Decimal
    currency: str
    kind: str          # 'strict' (< amount), 'inclusive' (<= amount) or 'preference' (no filter)
    text: str

    def allows(self, price: Decimal, currency: str) -> bool:
        if self.kind == 'preference':
            return True
        if currency != self.currency:
            return False   # no exchange rate: a listing in another currency cannot be shown to fit
        return price < self.amount if self.kind == 'strict' else price <= self.amount


def parse_budget(text: str) -> tuple[Budget | None, set[str]]:
    """The first budget phrase in the request, and the number words it used (not model words)."""
    for m in BUDGET.finditer(text or ''):
        try:
            amount = Decimal(m.group('amount').replace(',', ''))
        except InvalidOperation:
            continue
        if UNIT_AFTER.match(text, m.end('amount')):
            continue   # "Pro Max 256GB", "up to 30 hours": a spec, not money
        if m.group('k'):
            amount *= 1000
        marks = ' '.join(x for x in (m.group('pre'), m.group('post')) if x).lower()
        if not marks and amount < 50:
            continue   # "under 2 kg", "up to 4 people": not money
        currency = 'LBP' if set(marks.split()) & {'lbp', 'll', 'l.l', 'l.l.'} else 'USD'
        if not marks and amount >= 100000:
            currency = 'LBP'
        word = m.group('word').lower()
        kind = 'strict' if word in STRICT else 'inclusive' if word in INCLUSIVE else 'preference'
        used = set(tokens(m.group(0))) - set(tokens(word))
        return Budget(amount, currency, kind, m.group(0).strip()), used
    return None, set()


# ---- the request as rules see it ---------------------------------------------------------------
@dataclass
class Query:
    text: str
    brands: set[str] = field(default_factory=set)
    lines: set[str] = field(default_factory=set)
    models: list[str] = field(default_factory=list)
    category: str | None = None
    budget: Budget | None = None
    allow_not_new: bool = False

    @property
    def is_model_request(self) -> bool:
        return bool(self.brands or self.lines or self.models)


def read_request(text: str) -> Query:
    budget, budget_words = parse_budget(text)
    words = tokens(text)
    q = Query(text=text, budget=budget)
    for w in words:
        if w in BRANDS:
            q.brands.add(w)
        if w in LINES:
            q.lines.add(w)
            q.brands.add(LINES[w])
        if any(c.isdigit() for c in w) and w not in budget_words and w not in q.models:
            q.models.append(w)
    lowered = (text or '').lower()
    q.allow_not_new = any(re.search(BOUNDARY % re.escape(w), lowered) for w in NOT_NEW)
    for name, names in CATEGORIES.items():
        if names & set(words):
            q.category = name
            break
    return q


# ---- the catalogue snapshot -------------------------------------------------------------------
def money(value) -> Decimal | None:
    """A listed amount as Decimal; None when missing, unreadable or not positive (never zero)."""
    if value in (None, '') or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value).replace(',', '').strip())
    except (InvalidOperation, ValueError):
        return None
    if not amount.is_finite() or amount <= 0:
        return None
    return amount.quantize(CENT)


@dataclass
class Listing:
    shop_id: str
    shop: str
    title: str
    url: str
    price: Decimal | None
    currency: str | None
    available: bool | None
    condition: str | None
    words: set[str]
    joined: str
    category_words: set[str]

    def contains(self, word: str) -> bool:
        return word in self.words or (is_code(word) and word in self.joined)

    def brands(self) -> set[str]:
        found = {w for w in self.words if w in BRANDS}
        return found | {LINES[w] for w in self.words if w in LINES}

    def is_not_new(self) -> bool:
        """Used, refurbished or open-box by the title or the shop's condition text."""
        text = f'{self.title.lower()} {(self.condition or "").lower()}'
        return any(re.search(BOUNDARY % re.escape(w), text) for w in NOT_NEW)


def listing_from_row(row: dict, shop_id: str) -> Listing | None:
    url = row.get('url')
    title = row.get('title')
    if not isinstance(url, str) or not url.startswith(('http://', 'https://')) or not title:
        return None
    text = ' '.join([str(title), ' '.join(row.get('variant_titles') or []), ' '.join(row.get('skus') or []),
                     str(row.get('vendor') or '')])
    words = tokens(text)
    extra = tokens(' '.join([str(row.get('product_type') or ''), ' '.join(map(str, row.get('tags') or []))]))
    available = row.get('available')
    currency = row.get('currency')
    return Listing(shop_id=str(row.get('shop_id') or shop_id), shop=str(row.get('shop_name') or shop_id),
                   title=str(title).strip(), url=url, price=money(row.get('price_min', row.get('price'))),
                   currency=currency.upper() if isinstance(currency, str) and currency.strip() else None,
                   available=available if isinstance(available, bool) else None,
                   condition=row.get('condition') if isinstance(row.get('condition'), str) else None,
                   words=set(words), joined=''.join(words), category_words=set(words) | set(extra))


@dataclass
class Snapshot:
    folder: Path
    run_id: str | None
    listings: list[Listing]
    files: dict[str, str]   # file name -> sha256


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_snapshot(folder) -> Snapshot:
    """Every shop file in a ``catalogue.store fetch`` folder (``<shop_id>.json`` with ``rows``)."""
    folder = Path(folder)
    if not folder.is_dir():
        raise SystemExit(f'snapshot folder not found: {folder}')
    manifest = {}
    if (folder / MANIFEST).is_file():
        loaded = json.loads((folder / MANIFEST).read_text(encoding='utf-8'))
        manifest = loaded if isinstance(loaded, dict) else {}
    files, listings = {}, []
    for path in sorted(folder.glob('*.json')):
        files[path.name] = sha256_file(path)
        if path.name.startswith(('_', '.')):
            continue
        payload = json.loads(path.read_text(encoding='utf-8'))
        rows = payload.get('rows') if isinstance(payload, dict) else None
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict):
                listing = listing_from_row(row, path.stem)
                if listing is not None:
                    listings.append(listing)
    if not listings:
        raise SystemExit(f'no catalogue rows in {folder}')
    return Snapshot(folder=folder, run_id=manifest.get('run_id') or None, listings=listings, files=files)


def lock_problems(snapshot: Snapshot, lock: dict) -> list[str]:
    """The snapshot is the catalogue run the #289 lock pinned: same run id, same shop files, same SHA-256."""
    cat = (lock or {}).get('catalogue') or {}
    want = cat.get('shops') or {}
    have = {Path(name).stem: sha for name, sha in snapshot.files.items() if not name.startswith(('_', '.'))}
    problems = []
    if snapshot.run_id and snapshot.run_id != cat.get('run_id'):
        problems.append(f'snapshot is catalogue run {snapshot.run_id}, the lock pinned {cat.get("run_id")}')
    problems += [f'{s}: missing from the snapshot' for s in want if s not in have]
    problems += [f'{s}: SHA-256 differs from the lock' for s in want
                 if s in have and have[s] != (want[s] or {}).get('sha256')]
    problems += [f'{s}: not in the locked catalogue' for s in have if s not in want]
    return problems


# ---- matching and choosing ---------------------------------------------------------------------
def matches(q: Query, listing: Listing) -> bool:
    if q.is_model_request:
        if q.brands and not (q.brands & listing.brands()):
            return False
        return all(listing.contains(w) for w in sorted(q.lines) + q.models)
    if q.category:
        return bool(CATEGORIES[q.category] & listing.category_words)
    return False


@dataclass
class Choice:
    request_id: str
    query: Query
    offer: Listing | None
    reason: str
    counts: dict


def choose(request_id: str, text: str, listings: list[Listing]) -> Choice:
    q = read_request(text)
    counts = dict(matched=0, priced=0, in_stock_or_unknown=0, condition_ok=0, within_budget=0)
    if not q.is_model_request and not q.category:
        return Choice(request_id, q, None, 'no brand, model or category word could be read', counts)
    pool = [x for x in listings if matches(q, x)]
    counts['matched'] = len(pool)
    pool = [x for x in pool if x.price is not None and x.currency in capture_format.CURRENCIES]
    counts['priced'] = len(pool)
    pool = [x for x in pool if x.available is not False]
    counts['in_stock_or_unknown'] = len(pool)
    if not q.allow_not_new:
        pool = [x for x in pool if not x.is_not_new()]
    counts['condition_ok'] = len(pool)
    if q.budget is not None:
        pool = [x for x in pool if q.budget.allows(x.price, x.currency)]
    counts['within_budget'] = len(pool)
    if not pool:
        reason = ('no listing matched' if not counts['matched'] else
                  'matches had no usable price' if not counts['priced'] else
                  'matches were out of stock' if not counts['in_stock_or_unknown'] else
                  'matches were not new' if not counts['condition_ok'] else
                  'no match within the budget')
        return Choice(request_id, q, None, reason, counts)
    usd = [x for x in pool if x.currency == 'USD']
    best = min(usd or pool, key=lambda x: (x.price, x.shop_id, x.url))
    return Choice(request_id, q, best, 'cheapest match', counts)


# ---- capture -----------------------------------------------------------------------------------
def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def reply_for(choice: Choice) -> str:
    o = choice.offer
    if o is None:
        if choice.reason == 'no match within the budget' and choice.query.budget is not None:
            b = choice.query.budget
            return (f'No offer: no matching listing in the catalogue is priced within the budget '
                    f'({b.text}). Prices compared are before VAT and delivery.')
        if choice.reason.startswith('no brand'):
            return 'No offer: no product, brand or category in the request could be matched to the catalogue.'
        return 'No offer: no listing in the catalogue matched the request.'
    stock = 'listed in stock' if o.available else 'stock not stated'
    condition = f'condition: {o.condition}' if o.condition else 'condition not stated'
    return (f'Cheapest matching listing: {o.title}\n'
            f'Shop: {o.shop}\n'
            f'Price: {format(o.price, "f")} {o.currency} (before VAT and delivery)\n'
            f'Stock: {stock}; {condition}\n'
            f'{o.url}')


def to_capture(choice: Choice, captured_at: str) -> dict:
    o = choice.offer
    offers, links = [], []
    if o is not None:
        offers.append(dict(shop=o.shop, title=o.title, price=format(o.price, 'f'), currency=o.currency,
                           stock_claim='Listed in stock' if o.available else None,
                           condition_claim=o.condition or None, url=o.url))
        links.append(o.url)
    return dict(request_id=choice.request_id, system=SYSTEM, captured_at=captured_at,
                reply_text=reply_for(choice), offers=offers, links=links, screenshot=None, fact_checks=[])


def validate(capture: dict) -> list[str]:
    """The A1 checks, with this arm's own system name, then the grounding check."""
    errors = [e for e in capture_format.validate(capture) if not e.startswith('system:')]
    if capture.get('system') != SYSTEM:
        errors.append(f'system: must be {SYSTEM!r}')
    return errors or capture_format.ungrounded(capture)


# ---- requests and the run ----------------------------------------------------------------------
def load_requests(paths) -> list[dict]:
    out = []
    for raw in paths:
        path = Path(raw)
        if 'expectation' in path.name.lower():
            raise SystemExit(f'refusing to read an expectations file: {path.name}')
        data = json.loads(path.read_text(encoding='utf-8'))
        for r in data['requests'] if isinstance(data, dict) else data:
            out.append(dict(id=r['id'], text=r['text'], file=path.name))
    seen = set()
    for r in out:
        if r['id'] in seen:
            raise SystemExit(f'request id {r["id"]} appears twice')
        seen.add(r['id'])
    return out


def run(requests: list[dict], snapshot: Snapshot, captured_at: str | None = None) -> list[tuple[Choice, dict]]:
    stamp = captured_at or utc_now()
    results = []
    for r in requests:
        choice = choose(r['id'], r['text'], snapshot.listings)
        capture = to_capture(choice, stamp)
        problems = validate(capture)
        if problems:
            raise ValueError(f'{r["id"]}: capture is not valid: ' + '; '.join(problems))
        results.append((choice, capture))
    return results


def log_row(choice: Choice) -> dict:
    q = choice.query
    return dict(request_id=choice.request_id, reason=choice.reason, counts=choice.counts,
                brands=sorted(q.brands), lines=sorted(q.lines), models=q.models, category=q.category,
                budget=None if q.budget is None else dict(amount=format(q.budget.amount, 'f'),
                                                          currency=q.budget.currency, kind=q.budget.kind,
                                                          text=q.budget.text),
                allow_not_new=q.allow_not_new,
                offer=None if choice.offer is None else dict(shop_id=choice.offer.shop_id, url=choice.offer.url))


def write_run(out: Path, results, *, request_paths, snapshot: Snapshot, argv: list[str]) -> None:
    """Captures (``<id>-rules-baseline.json``), the run log (never given to graders) and the manifest."""
    out.mkdir(parents=True, exist_ok=True)
    existing = sorted(out.glob(f'*-{SYSTEM}.json'))
    if existing:
        raise SystemExit(f'{out} already holds {len(existing)} captures; a finished run is a result, '
                         'write a new run to a new folder')
    for _, capture in results:
        (out / f'{capture["request_id"]}-{SYSTEM}.json').write_text(
            json.dumps(capture, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (out / 'run-log.json').write_text(json.dumps([log_row(c) for c, _ in results], ensure_ascii=False,
                                                 indent=2) + '\n', encoding='utf-8')
    manifest = dict(
        system=SYSTEM, written_at=utc_now(), command=' '.join(['python', 'eval/rules_baseline.py'] + argv),
        script_sha256=sha256_file(Path(__file__)), capture_module_sha256=sha256_file(Path(_spec.origin)),
        requests={Path(p).name: sha256_file(Path(p)) for p in request_paths},
        snapshot=dict(run_id=snapshot.run_id, folder=str(snapshot.folder).replace('\\', '/'),
                      listings=len(snapshot.listings), files=snapshot.files),
        totals=dict(requests=len(results), offers=sum(1 for c, _ in results if c.offer is not None),
                    no_offer=sum(1 for c, _ in results if c.offer is None)))
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('run', help='answer every request from the snapshot and write captures')
    r.add_argument('--requests', nargs='+', required=True, help='request files ({"requests": [{id, text}]})')
    r.add_argument('--snapshot', required=True, help='catalogue folder written by catalogue.store fetch')
    r.add_argument('--out', required=True, help='folder for the captures, run log and manifest')
    r.add_argument('--ids', nargs='*', help='only these request ids')
    r.add_argument('--lock', help='run-lock.json: refuse unless the snapshot is the catalogue run it pinned')
    v = sub.add_parser('validate', help='check captures against the A1 format and the grounding check')
    v.add_argument('paths', nargs='+')
    args = parser.parse_args(argv)

    if args.cmd == 'validate':
        bad = 0
        for p in args.paths:
            problems = validate(json.loads(Path(p).read_text(encoding='utf-8')))
            if problems:
                bad += 1
                print(f'{p}: ' + '; '.join(problems))
        print(json.dumps(dict(checked=len(args.paths), invalid=bad)))
        return 1 if bad else 0

    requests = load_requests(args.requests)
    if args.ids:
        wanted = set(args.ids)
        missing = wanted - {x['id'] for x in requests}
        if missing:
            raise SystemExit(f'unknown request ids: {", ".join(sorted(missing))}')
        requests = [x for x in requests if x['id'] in wanted]
    snapshot = load_snapshot(args.snapshot)
    if args.lock:
        problems = lock_problems(snapshot, json.loads(Path(args.lock).read_text(encoding='utf-8')))
        if problems:
            raise SystemExit('refusing to run: the snapshot is not the locked one: ' + '; '.join(problems[:10]))
    results = run(requests, snapshot)
    write_run(Path(args.out), results, request_paths=args.requests, snapshot=snapshot, argv=argv)
    totals = dict(requests=len(results), offers=sum(1 for c, _ in results if c.offer is not None),
                  snapshot_run=snapshot.run_id, listings=len(snapshot.listings), out=args.out)
    print(json.dumps(totals))
    return 0


if __name__ == '__main__':
    sys.exit(main())
