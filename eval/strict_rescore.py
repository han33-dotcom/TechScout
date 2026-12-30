"""Post hoc strict-correctness re-score of the #289 holdout-20 pool (#308).

Added on 30 Nov 2026, AFTER the #460 blind grades were read, so it is post hoc. It is a sensitivity check
reported next to the primary rubric-v2 result, never in place of it. It answers one challenge: that rubric
v2's evidence requirement favours TechScout, because TechScout's dossiers hold every page its run opened
while a competitor's dossier holds only the same-day fact check of its top pick.

Each arm is judged only on what was actually checked: its **top pick's** variant, price and stock against
the same-day evidence for that exact page. A claim nobody checked counts neither for nor against.

- **Top pick.** TechScout: the first offer in the "best" tier of the run record (the code ranks that tier by
  price). Competitor and rules-only captures: ``offers[0]``, the top pick #307 fact-checked.
- **Evidence.** TechScout: the page observation the offer cites, read in that run. Captures: the #307 fact
  check of the top pick (matched by URL; a One Souq link resolves to the store page #307 checked, its first
  fact check). When a capture has no matching fact check, a TechScout page read of the same URL on the same
  day (pass 1) is used instead, labelled "pooled". A capture's page title is not in its fact check, so its
  variant is read from the TechScout page title when one exists, otherwise from the page's URL slug.
- **Price.** The claimed USD price equals the page price within USD 1.00. A price range on the page, an LBP
  price or no page price is unverifiable.
- **Stock.** Only an explicit claim is checked: "in stock" against an in-stock page, "out of stock" against
  an out-of-stock page. No claim, or a page without stock wording, is unverifiable.
- **Variant / fit.** For exact and seller-pair requests, the page title must name the model terms of the
  request (``CASES`` below, written from the holdout expectations' pass rules) and no term of a variant the
  rule excludes. For needs requests with a hard ceiling, the page price must respect it. Other requests have
  no variant check.

Outcome per answer: **correct** (price checked and right, variant right or not applicable, nothing wrong),
**wrong** (any checked field contradicted), **unverifiable** (a pick, but its key facts were not checked),
or **no pick**. The strict rate is correct / (correct + wrong), with a Wilson 95% interval.

    python eval/strict_rescore.py --out results/2-first-engine-test/data/extra-checks/strict-grading

No model calls and no network: it reads committed records and captures only.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
import gzip
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.tables_289 import wilson  # noqa: E402

EVAL = ROOT / 'results' / '2-first-engine-test' / 'data'
PASS1_RUNS = EVAL / 'runs' / 'sol62.jsonl.gz'
PASS2_RUNS = EVAL / 'extra-checks' / 'second-run' / 'runs' / 'sol62.jsonl.gz'
CAPTURE_DIRS = (EVAL / 'answers-of-others', EVAL / 'answers-without-ai')
PRICE_TOLERANCE = Decimal('1.00')
ONE_SOUQ = 'onesouqlb.com'

ARMS = [  # (label, system, design)
    ('TechScout A (Sol 6.2, tool loop)', 'techscout', 'A'),
    ('TechScout C (Sol 6.2, team)', 'techscout', 'C'),
    ('Claude web search', 'claude-web-search', None),
    ('ChatGPT search', 'chatgpt-search', None),
    ('One Souq search', 'onesouq-search', None),
    ('One Souq Ask AI', 'onesouq-ask-ai', None),
    ('Rules-only baseline', 'rules-baseline', None),
]

# Variant terms per holdout request, written from the pass rule in holdout-10/-10b-expectations.json.
# model: every group must be named in the page title (a full page title that lacks one is a wrong variant;
#        a URL slug that lacks one is unverifiable). spec: every group must be named, else unverifiable.
# exclude: a term of a variant the pass rule rules out; any one in the title is a wrong variant.
# ceiling: a hard "under"/"up to" budget from a needs request: (amount, inclusive).
CASES: dict[str, dict] = {
    'H01': dict(model=[['s25 ultra']], spec=[['256']], exclude=['s24 ultra', 's25 plus', '512', '1 tb']),
    'H02': dict(model=[['iphone 13']], spec=[['128']],
                exclude=['13 mini', '13 pro', 'iphone 12', 'iphone 14', '256', '512']),
    'H03': dict(model=[['15irh10'], ['13620h']], spec=[], exclude=['15iwc11', '13420h']),
    'H04': dict(),
    'H05': dict(model=[['ipad air'], ['m4']], spec=[['11'], ['128'], ['wi fi', 'wifi']],
                exclude=['m3', 'm2', '13 inch', 'cellular', '5g', '256', '512']),
    'H06': dict(),
    'H07': dict(model=[['vg249qm1a']], spec=[], exclude=['vg249q3a', 'vg249q1a']),
    'H08': dict(ceiling=(Decimal('150'), False)),
    'H09': dict(ceiling=(Decimal('300'), True)),
    'H10': dict(),
    'H11': dict(model=[['s24 fe']], spec=[['256']], exclude=['s25 fe', '128', '512']),
    'H12': dict(),
    'H13': dict(model=[['x1504va'], ['1335u']], spec=[['16 gb', '16 g'], ['512']],
                exclude=['x1504za', '1315u', '1355u', '8 gb', '256 gb', '1 tb']),
    'H14': dict(ceiling=(Decimal('900'), True)),
    'H15': dict(model=[['s10 fe']], spec=[['128'], ['wi fi', 'wifi']],
                exclude=['s10 fe plus', 's9 fe', '5g', '256']),
    'H16': dict(),
    'H17': dict(model=[['se2425h']], spec=[], exclude=['se2425hm', 'se2422h', 's2425h']),
    'H18': dict(),
    'H19': dict(model=[['airpods 4'], ['anc', 'active noise', 'noise cancellation', 'noise cancelling', 'noise canceling']], spec=[],
                exclude=['airpods pro', 'airpods 3', 'airpods 2']),
    'H20': dict(ceiling=(Decimal('25'), False)),
}
HOLDOUT = sorted(CASES)


# ---------------------------------------------------------------- text helpers -----------------------

def norm_text(text: str | None) -> str:
    """Lower case, '+' as 'plus', a space between a number and the unit after it, other symbols as spaces."""
    t = (text or '').lower().replace('+', ' plus ')
    t = re.sub(r'(\d)([a-z])', r'\1 \2', t)
    t = re.sub(r'[^a-z0-9]+', ' ', t)
    return ' ' + ' '.join(t.split()) + ' '


def names(text_norm: str, phrase: str) -> bool:
    return norm_text(phrase) in text_norm


def norm_url(url: str | None) -> str | None:
    """Host and path, lower case, without 'www.', the query or a trailing slash."""
    if not url:
        return None
    parts = urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix('www.')
    if not host:
        return None
    return host + parts.path.rstrip('/').lower()


def variant_id(url: str | None) -> str | None:
    if not url:
        return None
    return (parse_qs(urlsplit(url).query).get('variant') or [None])[0]


def slug_text(url: str | None) -> str:
    return norm_text(urlsplit(url).path.replace('-', ' ').replace('_', ' ')) if url else ' '


AMOUNT = re.compile(r'^\s*(?:USD\s*|\$\s*)?(\d[\d,]*(?:\.\d+)?)', re.I)
RANGE = re.compile(r'range|\d\s*(?:-|–|to)\s*(?:usd|\$)?\s*\d', re.I)


def page_price(text: str | None) -> Decimal | None:
    """The USD amount a fact check's price line starts with; None for a range, LBP, or a line that starts
    with words (e.g. "search results page; ... USD 200 ..." is not a price read from the listing)."""
    if not text:
        return None
    if RANGE.search(text) or re.search(r'\bLBP\b|L\.L', text, re.I):
        return None
    m = AMOUNT.search(text)
    if not m:
        return None
    try:
        return Decimal(m.group(1).replace(',', ''))
    except InvalidOperation:
        return None


OUT_WORDS = re.compile(r'out\s*of\s*stock|sold\s*out|unavailable|pre\s*-?order|غير متوفر', re.I)
IN_WORDS = re.compile(r'in\s*stock|ready to ship|متوفر|available', re.I)


def stock_state(text: str | None) -> bool | None:
    """In stock (True), out of stock (False) or not stated (None). Only the text before any '(' or ';'
    counts, so a note about another option does not decide it."""
    if not text:
        return None
    head = re.split(r'[(;]', text, maxsplit=1)[0]
    if re.search(r'check (?:for )?availability|not checked|not found|404|redirect', head, re.I):
        return None
    if OUT_WORDS.search(head):
        return False
    if IN_WORDS.search(head):
        return True
    return None


def money(value) -> Decimal | None:
    if value is None or value == '':
        return None
    try:
        return Decimal(str(value).replace(',', ''))
    except InvalidOperation:
        return None


def parse_time(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        return None


# ---------------------------------------------------------------- picks and evidence -----------------

@dataclass
class Pick:
    shop: str | None
    url: str | None
    price: Decimal | None
    currency: str | None
    stock_claim: bool | None


@dataclass
class Page:
    source: str                 # own page | own fact check | pooled page
    url: str | None
    title: str | None           # page title and variant title, when the source holds one
    price: Decimal | None
    in_stock: bool | None
    checked_at: str | None = None


@dataclass
class Row:
    arm: str
    request_id: str
    pass_no: int
    pick: dict | None = None
    evidence: dict | None = None
    variant: str = 'n/a'        # ok | wrong | unknown | n/a
    price: str = 'unknown'      # ok | wrong | unknown
    stock: str = 'unknown'      # ok | wrong | unknown (no claim or no page wording)
    outcome: str = 'no pick'    # correct | wrong | unverifiable | no pick
    notes: list[str] = field(default_factory=list)


def _variant_of(product: dict, offer: dict) -> dict | None:
    variants = product.get('variants') or []
    if len(variants) == 1:
        return variants[0]
    vid = variant_id(offer.get('url'))
    for v in variants:
        if vid and (str(v.get('variant_id')) == vid or variant_id(v.get('url')) == vid):
            return v
    for v in variants:
        if offer.get('variant') and v.get('title') == offer.get('variant'):
            return v
    price = money(offer.get('price'))
    same = [v for v in variants if price is not None and money(v.get('price')) == price]
    return same[0] if len(same) == 1 else None


def page_from_observation(obs: dict, offer: dict, source: str) -> Page | None:
    product = obs.get('product')
    if not product:
        return None
    v = _variant_of(product, offer)
    if v is None:
        return None
    title = ' '.join(x for x in (product.get('title'), v.get('title'), v.get('sku')) if x)
    usd = (v.get('currency') or '').upper() == 'USD'
    return Page(source=source, url=obs.get('url'), title=title, price=money(v.get('price')) if usd else None,
                in_stock=v.get('available'), checked_at=obs.get('observed_at'))


def run_pick(record: dict) -> tuple[Pick | None, Page | None]:
    """The first 'best' offer of a TechScout record and the observation it cites."""
    best = [o for o in record.get('offers') or [] if o.get('tier') == 'best']
    if not best:
        return None, None
    o = best[0]
    pick = Pick(shop=o.get('shop'), url=o.get('url'), price=money(o.get('price')), currency=o.get('currency'),
                stock_claim=o.get('in_stock'))
    cited = [e.get('obs') for e in o.get('evidence') or []]
    by_id = {ob.get('obs'): ob for ob in record.get('observations') or []}
    for obs_id in cited:
        ob = by_id.get(obs_id)
        page = page_from_observation(ob, o, 'own page') if ob else None
        if page:
            return pick, page
    return pick, None


def capture_claim(text: str | None) -> bool | None:
    return stock_state(text) if text else None


def capture_pick(data: dict) -> tuple[Pick | None, Page | None]:
    """offers[0] of a capture and its #307 fact check."""
    if not data.get('offers'):
        return None, None
    o = data['offers'][0]
    pick = Pick(shop=o.get('shop'), url=o.get('url'), price=money(o.get('price')), currency=o.get('currency'),
                stock_claim=capture_claim(o.get('stock_claim')))
    checks = data.get('fact_checks') or []
    want = norm_url(o.get('url'))
    match = next((f for f in checks if want and norm_url(f.get('url')) == want), None)
    if match is None and checks and want and want.startswith(ONE_SOUQ):
        match = checks[0]   # #307: a One Souq pick's BEST store page was the one checked
    if match is None:
        return pick, None
    return pick, Page(source='own fact check', url=match.get('url'), title=None,
                      price=page_price(match.get('page_price')), in_stock=stock_state(match.get('page_stock')),
                      checked_at=match.get('checked_at'))


# ---------------------------------------------------------------- the checks -------------------------

def check_variant(case: dict, title: str | None, slug_url: str | None, price: Decimal | None) -> tuple[str, str]:
    """('ok'|'wrong'|'unknown'|'n/a', what was read)."""
    if case.get('ceiling'):
        if price is None:
            return 'unknown', 'no page price for the ceiling'
        amount, inclusive = case['ceiling']
        fits = price <= amount if inclusive else price < amount
        return ('ok' if fits else 'wrong'), f'page price {price} against the {amount} ceiling'
    if not case.get('model'):
        return 'n/a', ''
    if title:
        text, full, read = norm_text(title), True, 'page title'
    elif slug_url:
        text, full, read = slug_text(slug_url), False, 'URL slug'
    else:
        return 'unknown', 'no page title or link'
    if any(names(text, x) for x in case.get('exclude', [])):
        return 'wrong', f'{read} names an excluded variant'
    if not all(any(names(text, a) for a in group) for group in case['model']):
        return ('wrong' if full else 'unknown'), f'{read} lacks a model term'
    if not all(any(names(text, a) for a in group) for group in case.get('spec', [])):
        return 'unknown', f'{read} does not state every variant term'
    return 'ok', read


def judge(row: Row, pick: Pick | None, page: Page | None, case: dict) -> Row:
    if pick is None or (pick.price is None and not pick.url):
        row.outcome = 'no pick'
        return row
    row.pick = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in asdict(pick).items()}
    if page is None:
        row.notes.append('no same-day evidence for the top pick')
        row.variant = 'unknown' if case.get('model') or case.get('ceiling') else 'n/a'
        row.outcome = 'unverifiable'
        return row
    row.evidence = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in asdict(page).items()}
    usd = (pick.currency or '').upper() == 'USD'
    if pick.price is None or not usd or page.price is None:
        row.price = 'unknown'
    else:
        row.price = 'ok' if abs(pick.price - page.price) <= PRICE_TOLERANCE else 'wrong'
    if pick.stock_claim is None or page.in_stock is None:
        row.stock = 'unknown'
    else:
        row.stock = 'ok' if pick.stock_claim == page.in_stock else 'wrong'
    row.variant, read = check_variant(case, page.title, page.url, page.price)
    if read:
        row.notes.append(read)
    states = (row.variant, row.price, row.stock)
    if 'wrong' in states:
        row.outcome = 'wrong'
    elif row.price == 'ok' and row.variant in ('ok', 'n/a'):
        row.outcome = 'correct'
    else:
        row.outcome = 'unverifiable'
    return row


# ---------------------------------------------------------------- loading ----------------------------

def read_runs(path: Path) -> list[dict]:
    with gzip.open(path, 'rt', encoding='utf-8') as fh:
        return [json.loads(line) for line in fh if line.strip()]


def pooled_pages(runs: list[dict]) -> dict[str, list[dict]]:
    """Every product page a TechScout run read, by normalised URL (for captures without a fact check)."""
    out: dict[str, list[dict]] = defaultdict(list)
    for item in runs:
        for ob in item['record'].get('observations') or []:
            key = norm_url(ob.get('url'))
            if key and ob.get('product'):
                out[key].append(ob)
    return out


def pooled_page(pick: Pick, pool: dict[str, list[dict]]) -> Page | None:
    for ob in pool.get(norm_url(pick.url) or '', []):
        offer = dict(url=pick.url, price=str(pick.price) if pick.price is not None else None, variant=None)
        page = page_from_observation(ob, offer, 'pooled page')
        if page:
            return page
    return None


def label_of(system: str, design: str | None) -> str:
    for label, s, d in ARMS:
        if s == system and (d is None or d == design):
            return label
    raise KeyError(system)


def rescore(pass1: list[dict], pass2: list[dict], captures: list[dict]) -> list[Row]:
    rows: list[Row] = []
    for pass_no, runs in ((1, pass1), (2, pass2)):
        for item in runs:
            rid = item['id']
            if rid not in CASES:
                continue
            pick, page = run_pick(item['record'])
            rows.append(judge(Row(label_of('techscout', item['arm']), rid, pass_no), pick, page, CASES[rid]))
    pool = pooled_pages(pass1)
    for data in captures:
        rid = data['request_id']
        if rid not in CASES:
            continue
        pick, page = capture_pick(data)
        if pick is not None and page is None and pick.url:
            page = pooled_page(pick, pool)
        rows.append(judge(Row(label_of(data['system'], None), rid, 1), pick, page, CASES[rid]))
    return sorted(rows, key=lambda r: ([a[0] for a in ARMS].index(r.arm), r.pass_no, r.request_id))


def cross_checks(pass1: list[dict], captures: list[dict]) -> list[dict]:
    """TechScout top picks whose page #307 also fact-checked the same day: an independent price check."""
    checks = defaultdict(list)
    for data in captures:
        for f in data.get('fact_checks') or []:
            if norm_url(f.get('url')):
                checks[norm_url(f['url'])].append(f)
    out, seen = [], set()
    for item in pass1:
        if item['id'] not in CASES:
            continue
        pick, page = run_pick(item['record'])
        if pick is None or page is None:
            continue
        for f in checks.get(norm_url(pick.url) or '', []):
            if (item['arm'], item['id'], f.get('checked_at')) in seen:
                continue   # one fact check shared by two One Souq arms
            seen.add((item['arm'], item['id'], f.get('checked_at')))
            other = page_price(f.get('page_price'))
            out.append(dict(design=item['arm'], request_id=item['id'], shop=pick.shop, url=pick.url,
                            run_price=str(page.price) if page.price is not None else None,
                            run_read=page.checked_at, fact_check_price=str(other) if other is not None else None,
                            fact_check_at=f.get('checked_at'),
                            agree=(None if other is None or page.price is None
                                   else abs(other - page.price) <= PRICE_TOLERANCE)))
    return out


# ---------------------------------------------------------------- tables -----------------------------

def summarize(rows: list[Row]) -> list[dict]:
    groups: dict[tuple[str, int], list[Row]] = defaultdict(list)
    for r in rows:
        groups[(r.arm, r.pass_no)].append(r)
    out = []
    for (arm, pass_no), rs in sorted(groups.items(), key=lambda kv: ([a[0] for a in ARMS].index(kv[0][0]),
                                                                       kv[0][1])):
        c = Counter(r.outcome for r in rs)
        judged = c['correct'] + c['wrong']
        w = wilson(c['correct'], judged)
        wrong_fields = Counter(f for r in rs if r.outcome == 'wrong'
                               for f, v in (('variant', r.variant), ('price', r.price), ('stock', r.stock))
                               if v == 'wrong')
        out.append(dict(arm=arm, pass_no=pass_no, answers=len(rs), correct=c['correct'], wrong=c['wrong'],
                        unverifiable=c['unverifiable'], no_pick=c['no pick'], judged=judged,
                        strict_rate=None if not judged else round(c['correct'] / judged, 3),
                        wilson=w, wrong_fields=dict(wrong_fields),
                        # Per request: a correct, checkable top pick, over every answer (unverifiable and
                        # no pick count as not correct). Uncaptured answers are not in `answers`.
                        correct_of_answers=wilson(c['correct'], len(rs))))
    return out


def _per_request(s: dict) -> str:
    lo, hi = s['correct_of_answers']
    return f'{s["correct"]}/{s["answers"]} ({lo:.2f}-{hi:.2f})'


def _rate(s: dict) -> str:
    if not s['judged']:
        return '-'
    lo, hi = s['wilson']
    return f'{s["strict_rate"]:.2f} ({lo:.2f}-{hi:.2f})'


def markdown(summary: list[dict], rows: list[Row], crosses: list[dict]) -> str:
    out = ['# Strict-correctness re-score of holdout-20 (post hoc, #308)', '',
           '**Post hoc.** Added on 30 Nov 2026 after the #460 grades were read. A sensitivity check next to the '
           'primary rubric-v2 result, never in its place. Built by `eval/strict_rescore.py` from committed '
           'records and captures; no model calls.', '',
           'Each arm is judged only on its top pick, against the same-day evidence for that page: variant '
           '(or hard ceiling), price and stock. A claim nobody checked counts neither way. Strict rate = '
           'correct / (correct + wrong), Wilson 95%. "Correct top pick per request" counts the same correct '
           'answers over every answer graded, so an unverifiable pick or no pick counts as not correct.', '',
           '| Arm | Pass | Answers | Correct | Wrong | Unverifiable | No pick | Strict rate (95% CI) | '
           'Correct top pick per request (95% CI) | Wrong fields |',
           '|---|---:|---:|---:|---:|---:|---:|---|---|---|']
    for s in summary:
        wf = ', '.join(f'{k} {v}' for k, v in sorted(s['wrong_fields'].items())) or '-'
        out.append(f'| {s["arm"]} | {s["pass_no"]} | {s["answers"]} | {s["correct"]} | {s["wrong"]} | '
                   f'{s["unverifiable"]} | {s["no_pick"]} | {_rate(s)} | {_per_request(s)} | {wf} |')
    out += ['', 'Pass 2 is the #471 repeat of A and C (a consistency check, not a fresh test). Competitor and '
            'rules-only arms ran once. One Souq Ask AI has no capture for H19 and H20.', '',
            '## Per answer', '',
            '| Arm | Pass | Request | Top pick | Variant | Price | Stock | Outcome | Evidence | Notes |',
            '|---|---:|---|---|---|---|---|---|---|---|']
    for r in rows:
        pick = '-' if not r.pick else f'{r.pick["shop"]} {r.pick["currency"] or ""} {r.pick["price"] or "?"}'
        ev = '-' if not r.evidence else (f'{r.evidence["source"]}: {r.evidence["price"] or "?"}, '
                                          f'in stock {r.evidence["in_stock"]}')
        out.append(f'| {r.arm} | {r.pass_no} | {r.request_id} | {pick} | {r.variant} | {r.price} | {r.stock} | '
                   f'{r.outcome} | {ev} | {"; ".join(r.notes)} |')
    out += ['', '## Independent cross-check of TechScout top picks', '',
            'Pass-1 TechScout top picks whose page #307 also fact-checked on 30 Nov (a check TechScout did not '
            'make). Times differ by up to a few hours, so a difference may be price drift.', '']
    if not crosses:
        out.append('(none)')
    else:
        out += ['| Design | Request | Shop | Run price | Fact-check price | Agree |', '|---|---|---|---:|---:|---|']
        for c in crosses:
            out.append(f'| {c["design"]} | {c["request_id"]} | {c["shop"]} | {c["run_price"]} | '
                       f'{c["fact_check_price"]} | {c["agree"]} |')
    return '\n'.join(out) + '\n'


def load_captures(dirs=CAPTURE_DIRS) -> list[dict]:
    files = [f for d in dirs for f in sorted(Path(d).glob('H[0-9][0-9]-*.json'))]
    return [json.loads(f.read_text(encoding='utf-8')) for f in files]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', type=Path, help='folder for strict-rescore.json and strict-rescore.md')
    args = ap.parse_args(argv)
    pass1, pass2, captures = read_runs(PASS1_RUNS), read_runs(PASS2_RUNS), load_captures()
    rows = rescore(pass1, pass2, captures)
    summary, crosses = summarize(rows), cross_checks(pass1, captures)
    md = markdown(summary, rows, crosses)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / 'strict-rescore.md').write_text(md, encoding='utf-8')
        data = dict(post_hoc=True, cases=HOLDOUT, summary=summary, rows=[asdict(r) for r in rows],
                    cross_checks=crosses)
        (args.out / 'strict-rescore.json').write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n',
                                                      encoding='utf-8')
    else:
        sys.stdout.reconfigure(encoding='utf-8')
        print(md)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
