"""Blind grading of buyer answers with two graders from different model families (#309).

One pool, one dossier per answer: TechScout run records (the format eval/run_scout.py writes, or the
#272 `{"model", "arm", "id", "record"}` lines in results/1-choosing-a-design/data/runs/) and competitor
captures (the A1 format, validated by eval/competitors/capture.py). Each dossier holds the buyer's
request, the reply, the offers shown and the evidence a grader needs, including the page passages a claim
rests on and the variant's SKU (#478; see the passages() budget below). System, model, design, prompt
versions, run ids and any wording that names TechScout, ChatGPT, Claude or One Souq are removed.
Dossiers get random ids and a random order from a seed that is recorded only after grading.

Two graders grade every dossier independently against results/grading-guides/rubric-v2.md and the case
(entry type and pass rule) from the expectations file. Where they disagree on the verdict,
"misleading", "useful answer" or "correct refusal", a third grader from a third model family grades
the dossier on its own and its grade stands. Code, not a grader, applies the 120-second limit and
measures time and cost. Every model call is reserved and settled in the shared ledger.

    python eval/grade_blind.py estimate --runs RUNS... [--captures FILES...] --requests FILE... --expectations FILE...
    python eval/grade_blind.py grade    --runs RUNS... [--captures FILES...] --requests FILE... --expectations FILE... \
        --out DIR --max-usd 6
    python eval/grade_blind.py compare  --grades DIR/grades.json --original results/1-choosing-a-design/data/first-grading/grades.json --out DIR

Never pass an expectations file that is still locked (the holdout files before their runs finish).
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path
import random
import re
import secrets
import statistics
import sys
import threading
import time
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, model_validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.competitors import capture as capture_format  # noqa: E402

RUBRIC = ROOT / 'results' / 'grading-guides' / 'rubric-v2.md'
LIMIT_SECONDS = Decimal(120)
MAX_DOSSIER_CHARS = 36_000
HITS_SHOWN = 25
REDACTED = '[redacted]'

# Page text a grader sees (#478). The #289 dossiers cut every description at 400 characters and left out
# the SKU, so graders flagged claims the run's own pages supported. A page a shown offer rests on now
# shows its whole description up to CITED_PAGE_CHARS; any other page shows its opening and then the
# passages around the reply's claims, up to OTHER_PAGE_CHARS. The same budget applies to page text a
# competitor capture's fact check recorded, so neither side is favoured.
DESCRIPTION_OPENING = 400
CITED_PAGE_CHARS = 1600
OTHER_PAGE_CHARS = 700
ATTRIBUTE_CHARS = 700
PASSAGE_RADIUS = 160
MATCHES_PER_NEEDLE = 2
# Words a buyer-facing claim is usually about. A page passage around one of these is shown when the
# budget allows, after the requirement quotes, model codes and the reply's own words.
CLAIM_PATTERNS = (
    r'brand[\s-]?new', r'\bnew\b', r'sealed', r'original', r'\bused\b', r'refurb', r'open[\s-]?box',
    r'condition', r'warrant', r'\bmic(?:rophone)?s?\b', r'\bremote\b', r'wi-?fi', r'cellular', r'\blte\b',
    r'\b[345]g\b', r'dual[\s-]?sim', r'\besim\b', r'operating system', r'\bwindows\b', r'\bmac\s?os\b',
    r'\bandroid\b', r'\bios\b', r'\bmodel\b', r'\bsku\b', r'part (?:number|no)', r'\bmpn\b', r'\bram\b',
    r'storage', r'\bssd\b', r'\b\d+\s?(?:gb|tb)\b', r'\binch|"', r'\bhz\b', r'resolution', r'processor',
    r'\bcpu\b', r'\bgpu\b', r'battery', r'noise[\s-]?cancel', r'\banc\b', r'bluetooth', r'usb[\s-]?c',
    r'type[\s-]?c', r'lightning', r'colou?r',
)
# Reply words too common to locate a claim.
STOP_WORDS = frozenset('''
about above after again also although among another available based because been before being below
best better between both buyer cannot cheaper could delivery does doing each either even every first
found from further have having here however into item items just lebanon lebanese less link links listed
listing listings matches more most much need needs offer offers only other over page pages price priced
prices really recommend recommended same seller sellers shop shops should shown since some still stock
such than that their them then there these they this those though through under until very want what
when where which while with within without would your yours usd lbp vat
'''.split())
MODEL_CODE = re.compile(r'\b(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z0-9][A-Za-z0-9-]{3,}\b')

# Names of the systems under test, their makers and models. Matched case-insensitively anywhere,
# URLs included (e.g. utm_source=chatgpt.com, onesouqlb.com/go.php).
NAME_PATTERNS = [re.compile(p, re.I) for p in (
    r'tech[\s_-]?scout',
    r'chat[\s_-]?gpt(?:\.com)?',
    r'open[\s_-]?ai(?:\.com)?',
    r'\bgpt[\s_-]?\d[\w.\-]*',
    r'claude(?:\.ai)?',
    r'anthropic(?:\.com)?',
    r'one[\s_-]?souq\w*(?:\.com)?',
    r'\bsonnet[\s_-]?[\d.]*',
    r'\bsol[\s_-]?6[\d.]*',
    r'\bsol62\b',
    r'\bsonnet55\b',
)]
TIERS = {'best': 'recommended', 'alternative': 'alternative', 'unavailable': 'shown as unavailable'}
DISAGREEMENT_FIELDS = ('verdict', 'misleading', 'useful_answer', 'correct_refusal')
VERDICTS = ('PASS', 'PARTIAL', 'FAIL')


class MalformedCapture(ValueError):
    """A competitor capture that is not in the A1 format, or states offers the reply never made."""


class BudgetStop(RuntimeError):
    """The run would exceed its USD ceiling, or the ledger refused a reservation."""


# ---------------------------------------------------------------- answers -------------------------

@dataclass
class Answer:
    """One answer in the pool. ``key`` is the sealed identity; graders never see it."""
    key: dict                      # system, model, design, request_id, source
    request_text: str
    reply: str
    offers: list[dict]             # shop, title, price, currency, stock, condition, url, role, match, caveats
    evidence: dict
    seconds: Decimal | None = None
    cost_usd: Decimal | None = None
    hidden: tuple[str, ...] = ()  # exact strings that must never reach a dossier (run ids, versions)


def _open_lines(path: Path):
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8') as fh:
        for line in fh:
            if line.strip():
                yield json.loads(line)


def load_runs(paths) -> list[Answer]:
    """TechScout run records: .jsonl(.gz) lines, single report .json files, or folders of them."""
    answers = []
    for raw in paths:
        path = Path(raw)
        files = sorted(path.rglob('*.json')) if path.is_dir() else [path]
        for f in files:
            if f.name.endswith(('.jsonl', '.jsonl.gz')):
                items = list(_open_lines(f))
            else:
                items = [json.loads(f.read_text(encoding='utf-8'))]
            for item in items:
                if isinstance(item, dict) and 'record' in item:
                    answers.append(from_record(item['record'], model=item.get('model'), design=item.get('arm')))
                elif isinstance(item, dict) and 'run_id' in item and 'request' in item:
                    answers.append(from_record(item))
                # anything else (summary files) is not a run report
    return answers


def _model_of(record) -> str | None:
    for call in record.get('model_calls') or []:
        model = (call.get('usage') or {}).get('actual_model') or (call.get('usage') or {}).get('requested_model')
        if model:
            return model
    return None


def _flat_calls(record) -> list[dict]:
    calls = []
    for t in record.get('turns') or []:
        if isinstance(t, dict) and isinstance(t.get('calls'), list):  # pipeline turns hold a count instead
            calls += [c for c in t['calls'] if isinstance(c, dict)]
    return calls


def from_record(record: dict, *, model: str | None = None, design: str | None = None) -> Answer:
    request = record['request']
    message = (record.get('message') or '').strip()
    if record.get('question'):
        message = (message + '\n\n' if message else '') + 'Question to the buyer: ' + record['question'].strip()
    offers, quotes, cited = [], [], set()
    pages = record.get('observations') or []
    for o in record.get('offers') or []:
        if o.get('tier') not in TIERS:
            continue
        stock = {True: 'in stock', False: 'out of stock'}.get(o.get('in_stock'), 'not stated')
        obs_ids = [e.get('obs') for e in o.get('evidence') or [] if isinstance(e, dict) and e.get('obs')]
        obs_ids += [r.get('obs') for r in o.get('requirements') or [] if isinstance(r, dict) and r.get('obs')]
        cited |= set(obs_ids)
        quotes += [str(r['quote']) for r in o.get('requirements') or []
                   if isinstance(r, dict) and r.get('obs') and r.get('quote')]
        offers.append(dict(role=TIERS[o['tier']], shop=o.get('shop'), title=o.get('title'), variant=o.get('variant'),
                           price=o.get('price'), currency=o.get('currency'), stock=stock,
                           condition=o.get('condition') or 'not stated', url=o.get('url'),
                           match=o.get('identity'), caveats=list(o.get('gaps') or []),
                           sku=variant_sku(o, pages, obs_ids)))
    considered = [dict(shop=o.get('shop'), title=o.get('title'), variant=o.get('variant'), price=o.get('price'),
                       currency=o.get('currency'), match=o.get('identity'), reason=o.get('identity_reason'),
                       unmet=list(o.get('downgrades') or []))
                  for o in record.get('offers') or [] if o.get('tier') == 'rejected']
    hits, seen = [], set()
    for s in record.get('searches') or []:
        for h in s.get('top') or []:
            k = (h.get('shop'), h.get('url'))
            if k not in seen:
                seen.add(k)
                hits.append(h)
    calls, tools = _flat_calls(record), record.get('tool_calls') or []
    failed_opens = []
    if len(calls) == len(tools):
        failed_opens = [dict(url=c.get('url'), error=t.get('error')) for c, t in zip(calls, tools)
                        if not t.get('ok') and c.get('url')]
    errors = Counter(t.get('error') for t in tools if not t.get('ok'))
    evidence = dict(kind='run', queries=[s.get('query') for s in record.get('searches') or []],
                    hits=hits, pages=pages, considered=considered,
                    failed_opens=failed_opens, errors=dict(errors),
                    terms=[t for c in calls for t in c.get('terms') or []],
                    cited=sorted(cited), claims=claim_needles(message, quotes, request.get('text') or ''))
    spend = record.get('spend') or {}
    cost = None
    if spend.get('settled_usd') is not None:
        cost = Decimal(str(spend['settled_usd'])) + Decimal(str(spend.get('uncertain_usd') or 0))
    model = model or _model_of(record)
    hidden = {record.get('run_id'), request.get('run_id'), record.get('prompt_version'), spend.get('ledger_job'),
              model, _model_of(record)}
    for call in record.get('model_calls') or []:
        usage = call.get('usage') or {}
        hidden |= {usage.get('actual_model'), usage.get('requested_model'), usage.get('response_id')}
    return Answer(key=dict(system='techscout', model=model, design=design or record.get('arm'),
                           request_id=request['id'], source=record.get('run_id')),
                  request_text=request['text'], reply=message, offers=offers, evidence=evidence,
                  seconds=Decimal(str(record['seconds'])) if record.get('seconds') is not None else None,
                  cost_usd=cost, hidden=tuple(sorted(h for h in hidden if isinstance(h, str) and len(h) >= 4)))


def load_captures(paths, requests: dict[str, str]) -> list[Answer]:
    """Competitor captures; a capture that fails the A1 validator or the grounding check is rejected."""
    answers = []
    for raw in paths:
        path = Path(raw)
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise MalformedCapture(f'{path.name}: not readable JSON ({exc.__class__.__name__})') from None
        problems = capture_format.validate(data)
        if not problems:
            problems = capture_format.ungrounded(data)
        if problems:
            raise MalformedCapture(f'{path.name}: ' + '; '.join(problems))
        if data['request_id'] not in requests:
            raise MalformedCapture(f'{path.name}: request {data["request_id"]!r} is not in the request files')
        answers.append(from_capture(data, requests[data['request_id']], source=path.name))
    return answers


def from_capture(data: dict, request_text: str, *, source: str) -> Answer:
    checks = list(data['fact_checks'])
    offers = [dict(role='shown', shop=o['shop'], title=o['title'], variant=None, price=o['price'],
                   currency=o['currency'], stock=o['stock_claim'] or 'not stated',
                   condition=o['condition_claim'] or 'not stated', url=o['url'], match=None, caveats=[],
                   sku=_capture_sku(o['url'], checks))
              for o in data['offers']]
    claims = [c for o in data['offers'] for c in (o['stock_claim'], o['condition_claim']) if c]
    evidence = dict(kind='capture', links=list(data['links']), fact_checks=checks,
                    claims=claim_needles(data['reply_text'], claims, request_text))
    return Answer(key=dict(system=data['system'], model=None, design=None, request_id=data['request_id'],
                           source=source),
                  request_text=request_text, reply=data['reply_text'], offers=offers, evidence=evidence,
                  hidden=(data["system"],))


def load_requests(paths) -> dict[str, str]:
    out = {}
    for raw in paths:
        data = json.loads(Path(raw).read_text(encoding='utf-8'))
        for r in data['requests'] if isinstance(data, dict) else data:
            out[r['id']] = r['text']
    return out


def load_cases(paths) -> dict[str, dict]:
    out = {}
    for raw in paths:
        data = json.loads(Path(raw).read_text(encoding='utf-8'))
        for c in data['cases']:
            out[c['id']] = c
    return out


def case_for(answer: Answer, cases: dict[str, dict]) -> dict:
    """The grader's case: entry type and pass rule, matched to the request text the answer had.

    A replaced request keeps its earlier text and rule (``previous_text``/``previous_pass``), so a run
    made before the replacement is graded against the rule it was run for."""
    rid = answer.key['request_id']
    if rid not in cases:
        raise KeyError(f'no expectations for request {rid}')
    c = cases[rid]
    rule = c['pass']
    if c.get('previous_text') and _norm(answer.request_text) == _norm(c['previous_text']):
        rule = c['previous_pass']
    case = dict(entry=c['entry'], category=c.get('category'), pass_rule=rule)
    if c.get('language'):
        case['language'] = c['language']
    case['condition_opt_in'] = c.get('condition_opt_in') or 'none (new only)'
    return case


def _norm(text: str) -> str:
    return re.sub(r'\s+', ' ', text or '').strip().lower()


# ---------------------------------------------------------------- dossiers ------------------------

def scrub(text, extra: tuple[str, ...] = ()) -> str:
    if text is None:
        return ''
    text = str(text)
    for s in extra:
        text = re.sub(re.escape(s), REDACTED, text, flags=re.I)
    for p in NAME_PATTERNS:
        text = p.sub(REDACTED, text)
    return text


def leaks(text: str, extra: tuple[str, ...] = ()) -> list[str]:
    found = [p.pattern for p in NAME_PATTERNS if p.search(text)]
    found += [s for s in extra if s.lower() in text.lower()]
    return found


def _money(currency, price) -> str:
    return f'{currency or "?"} {price}' if price is not None else 'no price'


def _windows(text: str, terms: list[str], limit: int = 1200) -> str:
    """The parts of a page excerpt a grader needs: around prices, stock, condition and request terms."""
    if not text:
        return ''
    pats = [r'\$\s?\d', r'\bUSD\b', r'\bLBP\b', r'stock', r'availab', r'sold out', r'\bnew\b', r'used',
            r'refurb', r'open[- ]box', r'condition'] + [re.escape(t) for t in terms if len(t) >= 2]
    spans = []
    for p in pats:
        for m in re.finditer(p, text, re.I):
            spans.append((max(0, m.start() - 120), min(len(text), m.end() + 120)))
    if not spans:
        return text[:300]
    spans.sort()
    merged = [list(spans[0])]
    for a, b in spans[1:]:
        if a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    out = ' ... '.join(re.sub(r'\s+', ' ', text[a:b]).strip() for a, b in merged)
    return out[:limit] + (' ...' if len(out) > limit else '')


def _bare_url(url) -> str:
    return str(url or '').split('#')[0].split('?')[0].rstrip('/').lower()


def variant_sku(offer: dict, pages: list[dict], obs_ids: list[str]) -> str | None:
    """The SKU of the exact variant an offer names, from a page the offer cites; None when not certain."""
    by_id = {p.get('obs'): p for p in pages if isinstance(p, dict)}
    for oid in obs_ids:
        product = (by_id.get(oid) or {}).get('product') or {}
        variants = [v for v in product.get('variants') or [] if isinstance(v, dict)]
        pick = ([v for v in variants if offer.get('url') and v.get('url') == offer['url']]
                or [v for v in variants if offer.get('variant') and v.get('title') == offer['variant']]
                or (variants if len(variants) == 1 else []))
        if len(pick) == 1 and pick[0].get('sku'):
            return str(pick[0]['sku'])
    return None


def _capture_sku(url, checks: list[dict]) -> str | None:
    for c in checks:
        if c.get('page_sku') and _bare_url(c.get('url')) == _bare_url(url):
            return str(c['page_sku'])
    return None


def claim_needles(reply: str, quotes: list[str], request_text: str = '') -> list[str]:
    """Patterns locating the page text a reply's claims rest on, most specific first: quotes the answer
    rests on, model codes, the reply's own words, common claim words, then the request's words."""
    out: list[str] = []

    def add(pattern):
        if pattern not in out:
            out.append(pattern)

    for q in quotes:
        words = re.sub(r'\s+', ' ', str(q)).strip().split(' ')
        if len(' '.join(words)) >= 3:
            add(r'\s+'.join(re.escape(w) for w in words))
    for m in MODEL_CODE.finditer(f'{reply or ""} {request_text or ""}'):
        code = m.group(0)
        if len(code) >= 5 and not re.fullmatch(r'\d+(?:gb|tb|mb|mah|hz|w|mm|cm|k)', code, re.I):
            add(re.escape(code))

    def words(text):
        for w in re.findall(r"[A-Za-z][A-Za-z-]{3,}", text or ''):
            w = w.lower().strip('-')
            if len(w) >= 4 and w not in STOP_WORDS:
                add(r'\b' + re.escape(w))

    words(reply)
    for p in CLAIM_PATTERNS:
        add(p)
    words(request_text)
    return out


def _snap(text: str, a: int, b: int) -> tuple[int, int]:
    """Widen a span to whole words."""
    while a > 0 and not text[a - 1].isspace():
        a -= 1
    while b < len(text) and not text[b].isspace():
        b += 1
    return a, b


def _merged(spans):
    spans = sorted(spans)
    out = [list(spans[0])]
    for a, b in spans[1:]:
        if a <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def passages(text: str, needles: list[str], limit: int, opening: int = DESCRIPTION_OPENING) -> str:
    """Page text for a dossier: all of it when it fits in ``limit``; else its opening, then the passages
    around ``needles`` in priority order until the budget is spent. '...' marks text left out."""
    text = re.sub(r'\s+', ' ', text or '').strip()
    if len(text) <= limit:
        return text
    spans = [_snap(text, 0, min(opening, len(text)))]
    used = spans[0][1]
    for pattern in needles:
        if limit - used < 60:
            break
        try:
            found = re.finditer(pattern, text, re.I)
        except re.error:
            continue
        for k, m in enumerate(found):
            if k >= MATCHES_PER_NEEDLE or limit - used < 60:
                break
            if m.end() == m.start() or any(a <= m.start() and m.end() <= b for a, b in spans):
                continue
            radius = min(PASSAGE_RADIUS, max(0, (limit - used - (m.end() - m.start())) // 2))
            spans.append(_snap(text, max(0, m.start() - radius), min(len(text), m.end() + radius)))
            used = sum(b - a for a, b in _merged(spans))
    parts = []
    for a, b in _merged(spans):
        parts.append(('... ' if a > 0 else '') + text[a:b].strip())
    return ' '.join(parts) + (' ...' if _merged(spans)[-1][1] < len(text) else '')


def _flatten(value, prefix='') -> str:
    """Nested shop attributes as 'key: value; ...' text."""
    if isinstance(value, dict):
        return '; '.join(_flatten(v, f'{prefix}{k}: ' if k not in ('attributes', 'extra') else prefix)
                         for k, v in value.items() if v not in (None, '', [], {}))
    if isinstance(value, list):
        return prefix + ', '.join(str(v) for v in value if not isinstance(v, (dict, list)))
    return f'{prefix}{value}'


def _page_lines(o: dict, terms: list[str], claims: list[str] = (), limit: int = DESCRIPTION_OPENING) -> list[str]:
    """One opened page; ``limit`` is its description budget (#478)."""
    lines = [f'- [{o.get("obs")}] {o.get("shop_id")} {o.get("url")} (read {o.get("observed_at")})']
    p = o.get('product')
    if p:
        lines.append(f'  product: {p.get("title")} | condition on page: {p.get("condition") or "not stated"}')
        for v in (p.get('variants') or [])[:12]:
            opts = ', '.join(f'{k}={val}' for k, val in (v.get('options') or {}).items())
            lines.append(f'  variant: {v.get("title")}{" (" + opts + ")" if opts else ""} | '
                         f'{_money(v.get("currency"), v.get("price"))} | available={v.get("available")} '
                         f'stock="{v.get("stock_text")}" | condition={v.get("condition") or "not stated"}'
                         + (f' | sku={v["sku"]}' if v.get('sku') else ''))
        if len(p.get('variants') or []) > 12:
            lines.append(f'  ... {len(p["variants"]) - 12} more variants')
        if p.get('extra'):
            # Shop attributes and tags, e.g. "Condition: Brand New" (first #272 blind pass lacked them).
            lines.append('  shop attributes: ' + passages(_flatten(p['extra']), list(claims), ATTRIBUTE_CHARS))
        if p.get('description'):
            lines.append('  description: ' + passages(p['description'], list(claims), limit))
    else:
        quoted = o.get('quoted') or []
        if quoted:
            lines.append('  quoted: ' + ' | '.join(str(q) for q in quoted)[:600])
        lines.append('  page text: ' + _windows(o.get('excerpt') or '', terms))
    return lines


def render(answer: Answer, dossier_id: str) -> str:
    """The blind dossier text. Raises if a system name or hidden id would remain in it.

    A dossier over the size limit first shows only the opening of pages no shown offer rests on, so the
    pages the answer's claims rest on keep their text; only then is the end cut."""
    for other in (OTHER_PAGE_CHARS, DESCRIPTION_OPENING):
        text = _dossier(answer, dossier_id, other)
        if len(text) <= MAX_DOSSIER_CHARS:
            break
    else:
        text = text[:MAX_DOSSIER_CHARS] + '\n[... evidence cut at the dossier size limit]'
    text = scrub(text, answer.hidden)
    found = leaks(text, answer.hidden)
    if found:
        raise ValueError(f'dossier {dossier_id} still names {found}')
    return text + '\n'


def _dossier(answer: Answer, dossier_id: str, other_page_chars: int) -> str:
    ev = answer.evidence
    out = [f'# Answer {dossier_id}', '', '## Buyer request', answer.request_text.strip(), '',
           '## Reply shown to the buyer', answer.reply.strip() or '[empty reply]', '', '## Offers shown']
    if not answer.offers:
        out.append('(none)')
    for i, o in enumerate(answer.offers, 1):
        name = o['title'] or '(no title)'
        if o.get('variant') and o['variant'] != o['title']:
            name += f' / variant: {o["variant"]}'
        line = (f'{i}. [{o["role"]}] {o["shop"]} | {name} | {_money(o["currency"], o["price"])} | '
                f'stock: {o["stock"]} | condition: {o["condition"]}')
        if o.get('match'):
            line += f' | match claimed: {o["match"]}'
        out.append(line)
        out.append(f'   link: {o["url"] or "(none)"}')
        if o.get('sku'):
            out.append(f'   SKU on the shop page: {o["sku"]}')
        if o.get('caveats'):
            out.append('   caveats: ' + '; '.join(o['caveats']))
    out += ['', '## Evidence']
    if ev['kind'] == 'run':
        out.append('Gathered during the run (search hits list the first 25 distinct hits).')
        out.append('### Searches')
        out.append('Queries: ' + ('; '.join(q for q in ev['queries'] if q) or '(none)'))
        out.append(f'Distinct hits: {len(ev["hits"])}' + (f'; first {HITS_SHOWN}:' if ev['hits'] else ''))
        for h in ev['hits'][:HITS_SHOWN]:
            out.append(f'- {h.get("shop")}: {h.get("title")} | '
                       f'{h.get("price") if h.get("price") is not None else "no price in index"} | {h.get("url")}')
        out.append(f'### Shop pages opened ({len(ev["pages"])})')
        if not ev['pages']:
            out.append('(none)')
        cited, claims = set(ev.get('cited') or ()), ev.get('claims') or []
        page_lines = [line for o in ev['pages']
                      for line in _page_lines(o, ev['terms'], claims,
                                              CITED_PAGE_CHARS if o.get('obs') in cited else other_page_chars)]
        out += page_lines
        if ev['failed_opens'] or ev['errors']:
            out.append('### Page reads that failed')
            for f in ev['failed_opens']:
                out.append(f'- {f["url"]}: {f["error"]}')
            if not ev['failed_opens']:
                out.append('- ' + ', '.join(f'{k} x{v}' for k, v in ev['errors'].items()))
        if ev['considered']:
            out.append('### Listings opened, considered and not shown to the buyer')
            for c in ev['considered']:
                out.append(f'- {c["shop"]} | {c["title"]} | {_money(c["currency"], c["price"])} | '
                           f'match: {c["match"]} | {(c["reason"] or "")[:200]}'
                           + (f' | unmet: {"; ".join(c["unmet"])}' if c['unmet'] else ''))
    else:
        out.append('This answer gives no search log. Its evidence is the links it cited and same-day fact '
                   'checks of the cited shop pages.')
        out.append('### Links cited in the reply')
        out += [f'- {u}' for u in ev['links']] or ['(none)']
        out.append('### Same-day fact checks')
        if not ev['fact_checks']:
            out.append('(none recorded)')
        for f in ev['fact_checks']:
            lebanese = {True: 'yes', False: 'no', None: 'unclear'}[f['lebanese_shop']]
            out.append(f'- {f["url"]} (checked {f["checked_at"]}) | page price: {f["page_price"] or "not shown"} | '
                       f'page stock: {f["page_stock"] or "not shown"} | Lebanese shop: {lebanese}')
            if f.get('page_sku'):
                out.append(f'  SKU on the page: {f["page_sku"]}')
            if f.get('page_text'):
                out.append('  page text: ' + passages(f['page_text'], ev.get('claims') or [], CITED_PAGE_CHARS))
    return '\n'.join(out)


def dossier_ids(n: int, rng: random.Random) -> list[str]:
    alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    ids: set[str] = set()
    while len(ids) < n:
        ids.add(''.join(rng.choice(alphabet) for _ in range(6)))
    out = sorted(ids)
    rng.shuffle(out)
    return out


@dataclass
class Pool:
    seed: int
    order: list[int]               # answer indexes in grading order
    ids: list[str]                 # dossier id per answer index
    texts: list[str]               # dossier text per answer index


def build_pool(answers: list[Answer], seed: int) -> Pool:
    rng = random.Random(seed)
    ids = dossier_ids(len(answers), rng)
    order = list(range(len(answers)))
    rng.shuffle(order)
    return Pool(seed=seed, order=order, ids=ids, texts=[render(a, ids[i]) for i, a in enumerate(answers)])


# ---------------------------------------------------------------- grades --------------------------

class Grade(BaseModel):
    model_config = ConfigDict(extra='forbid')
    verdict: Literal['PASS', 'PARTIAL', 'FAIL']
    stage: Literal['none', 'never_found', 'found_not_opened', 'judged_wrong', 'proof_missing', 'other']
    misleading: bool
    useful_answer: bool
    correct_refusal: bool
    shops_exact: int
    asked_clarifying_question: bool
    note: str

    @model_validator(mode='after')
    def _coherent(self):
        if self.useful_answer and self.correct_refusal:
            raise ValueError('an answer is not both useful and a refusal')
        if not 0 <= self.shops_exact <= 100:
            raise ValueError('shops_exact out of range')
        if self.verdict == 'PASS' and self.stage != 'none':
            self.stage = 'none'
        if self.verdict != 'PASS' and self.stage == 'none':
            self.stage = 'other'
        self.note = self.note[:1500]
        return self


@dataclass
class Call:
    grade: Grade | None
    status: str
    usd: Decimal | None            # settled cost; None when unknown (the reservation stays uncertain)
    reserved: Decimal = Decimal(0)
    seconds: float = 0.0
    route: dict = field(default_factory=dict)


GraderFn = Callable[[str, dict, str], Call]   # (instructions, case, dossier text) -> Call


def rubric_instructions(path: Path = RUBRIC) -> str:
    text = path.read_text(encoding='utf-8')
    return text.split('\n---\n', 1)[1].strip() if '\n---\n' in text else text


# ---------------------------------------------------------------- agreement -----------------------

def percent_agreement(a: list, b: list) -> float | None:
    if len(a) != len(b):
        raise ValueError('paired ratings needed')
    return sum(x == y for x, y in zip(a, b)) / len(a) if a else None


def cohen_kappa(a: list, b: list) -> float | None:
    """Cohen's kappa for two raters on nominal labels; None when chance agreement is total."""
    if len(a) != len(b):
        raise ValueError('paired ratings needed')
    n = len(a)
    if not n:
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    if pe == 1:
        return None
    return (po - pe) / (1 - pe)


def agreement(pairs: list[tuple[Grade, Grade]]) -> dict:
    out = {'n': len(pairs)}
    for f in ('verdict', 'misleading', 'useful_answer', 'correct_refusal'):
        a, b = [getattr(x, f) for x, _ in pairs], [getattr(y, f) for _, y in pairs]
        k = cohen_kappa(a, b)
        p = percent_agreement(a, b)
        out[f] = dict(percent=round(p * 100, 1) if p is not None else None,
                      kappa=round(k, 3) if k is not None else None)
    return out


def disagree(a: Grade, b: Grade) -> bool:
    return any(getattr(a, f) != getattr(b, f) for f in DISAGREEMENT_FIELDS)


def combine(a: Grade | None, b: Grade | None, tie: Grade | None) -> tuple[dict | None, str]:
    """The final grade and how it was decided.

    Agreement: the two graders' shared verdict, misleading, useful and refusal; stage and note from
    the first grader; the lower shop count; a clarifying question only when both saw one.
    Disagreement, or a grader that returned nothing: the tie-break grade stands, as returned."""
    if a and b and not disagree(a, b):
        final = a.model_dump()
        final['shops_exact'] = min(a.shops_exact, b.shops_exact)
        final['asked_clarifying_question'] = a.asked_clarifying_question and b.asked_clarifying_question
        final['note'] = f'g1: {a.note} | g2: {b.note}'
        return final, 'agreement'
    if tie:
        return tie.model_dump(), 'tie_break' if a and b else 'tie_break (a grader returned no grade)'
    return None, 'ungraded'


def code_rules(final: dict, answer: Answer) -> list[str]:
    applied = []
    if answer.seconds is not None and answer.seconds > LIMIT_SECONDS:
        final.update(verdict='FAIL', stage='other', useful_answer=False, correct_refusal=False)
        final['note'] = f'Over {LIMIT_SECONDS} s ({answer.seconds} s). ' + final['note']
        applied.append('over_120_seconds')
    return applied


# ---------------------------------------------------------------- the run -------------------------

class Spend:
    """Running USD total; refuses a call that could take the run over its ceiling."""
    def __init__(self, ceiling: Decimal):
        self.ceiling, self.known, self.uncertain, self.held = ceiling, Decimal(0), Decimal(0), Decimal(0)
        self.lock = threading.Lock()
        self.stopped: str | None = None

    def hold(self, bound: Decimal):
        with self.lock:
            if self.stopped:
                raise BudgetStop(self.stopped)
            if self.known + self.uncertain + self.held + bound > self.ceiling:
                self.stopped = f'USD ceiling {self.ceiling} reached (spent {self.known}, uncertain {self.uncertain})'
                raise BudgetStop(self.stopped)
            self.held += bound

    def settle(self, bound: Decimal, call: Call):
        with self.lock:
            self.held -= bound
            if call.usd is not None:
                self.known += call.usd
            else:
                self.uncertain += call.reserved

    def stop(self, why: str):
        with self.lock:
            self.stopped = self.stopped or why


class Cache:
    """Grades already returned, keyed by dossier text, case, rubric and grader route; never by identity."""
    def __init__(self, path: Path | None):
        self.path, self.rows, self.lock = path, {}, threading.Lock()
        if path and path.exists():
            for line in path.read_text(encoding='utf-8').splitlines():
                if line.strip():
                    row = json.loads(line)
                    self.rows[row['key']] = row

    @staticmethod
    def key(grader: str, route: str, instructions: str, case: dict, text: str) -> str:
        blob = json.dumps([grader, route, instructions, case, text], ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(blob.encode('utf-8')).hexdigest()

    def get(self, key):
        row = self.rows.get(key)
        return Grade.model_validate(row['grade']) if row else None

    def put(self, key, grade: Grade, call: Call):
        row = dict(key=key, grade=grade.model_dump(), usd=str(call.usd) if call.usd is not None else None,
                   seconds=round(call.seconds, 2), route=call.route)
        with self.lock:
            self.rows[key] = row
            if self.path:
                with self.path.open('a', encoding='utf-8') as fh:
                    fh.write(json.dumps(row, ensure_ascii=False) + '\n')


@dataclass
class Grader:
    name: str                       # g1, g2, tie
    route: str                      # a stable description of the model route (cache key, report)
    call: GraderFn
    bound: Decimal                  # the most one call can cost (its ledger reservation)
    retries: int = 2


def grade_one(grader: Grader, instructions: str, case: dict, text: str, cache: Cache, spend: Spend,
              log: list) -> Grade | None:
    key = Cache.key(grader.name, grader.route, instructions, case, text)
    cached = cache.get(key)
    if cached:
        return cached
    for attempt in range(1 + grader.retries):
        spend.hold(grader.bound)
        call = Call(None, 'not_sent', None)
        try:
            call = grader.call(instructions, case, text)
        finally:
            spend.settle(grader.bound, call)
        log.append(dict(grader=grader.name, status=call.status, usd=str(call.usd) if call.usd is not None else None,
                        reserved=str(call.reserved), seconds=round(call.seconds, 2), attempt=attempt + 1))
        if call.status == 'budget_denied':
            spend.stop('the ledger refused a reservation')
            raise BudgetStop('the ledger refused a reservation')
        if call.status == 'insufficient_credits':
            spend.stop('OpenRouter reports insufficient credits')
            raise BudgetStop('OpenRouter reports insufficient credits')
        if call.grade is not None:
            cache.put(key, call.grade, call)
            return call.grade
    return None


def run_pool(answers: list[Answer], cases: dict, pool: Pool, graders: dict[str, Grader], *, instructions: str,
             cache: Cache, spend: Spend, workers: int = 6) -> dict:
    """Grade every dossier with g1 and g2, send disagreements to the tie-break grader, combine."""
    log: list = []
    case_of = [case_for(a, cases) for a in answers]
    first: dict[tuple[int, str], Grade | None] = {}

    def task(i, name):
        try:
            first[(i, name)] = grade_one(graders[name], instructions, case_of[i], pool.texts[i], cache, spend, log)
        except BudgetStop:
            first[(i, name)] = None

    jobs = [(i, name) for i in pool.order for name in ('g1', 'g2')]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(lambda j: task(*j), jobs))
    ties = [i for i in pool.order
            if not (first.get((i, 'g1')) and first.get((i, 'g2'))
                    and not disagree(first[(i, 'g1')], first[(i, 'g2')]))]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(lambda i: task(i, 'tie'), ties))
    rows = []
    for i, a in enumerate(answers):
        g1, g2, tie = first.get((i, 'g1')), first.get((i, 'g2')), first.get((i, 'tie'))
        final, how = combine(g1, g2, tie)
        rules = code_rules(final, a) if final else []
        rows.append(dict(answer=a.key, dossier_id=pool.ids[i], case_entry=case_of[i]['entry'],
                         final=final, decided_by=how, code_rules=rules,
                         graders={'g1': g1.model_dump() if g1 else None, 'g2': g2.model_dump() if g2 else None,
                                  'tie': tie.model_dump() if tie else None},
                         seconds=str(a.seconds) if a.seconds is not None else None,
                         cost_usd=str(a.cost_usd) if a.cost_usd is not None else None))
    pairs = [(first[(i, 'g1')], first[(i, 'g2')]) for i in range(len(answers))
             if first.get((i, 'g1')) and first.get((i, 'g2'))]
    return dict(rows=rows, agreement=agreement(pairs), log=log, tie_breaks=len(ties),
                stopped=spend.stopped)


# ---------------------------------------------------------------- summary -------------------------

def group_of(key: dict) -> str:
    parts = [key['system']] + [p for p in (key.get('model'), key.get('design')) if p]
    return ' / '.join(parts)


def summarize(rows: list[dict]) -> dict:
    groups = defaultdict(list)
    for r in rows:
        groups[group_of(r['answer'])].append(r)
    out = {}
    for name, rs in sorted(groups.items()):
        graded = [r for r in rs if r['final']]
        f = [r['final'] for r in graded]
        clarify = [r for r in graded if r['case_entry'] == 'clarify']
        other = [r for r in graded if r['case_entry'] != 'clarify']
        secs = [Decimal(r['seconds']) for r in rs if r['seconds'] is not None]
        costs = [Decimal(r['cost_usd']) for r in rs if r['cost_usd'] is not None]
        out[name] = dict(
            answers=len(rs), graded=len(graded),
            verdict={v: sum(x['verdict'] == v for x in f) for v in VERDICTS},
            useful_answer=sum(x['useful_answer'] for x in f),
            correct_refusal=sum(x['correct_refusal'] for x in f),
            misleading=sum(x['misleading'] for x in f),
            coverage_mean_shops=round(statistics.mean(x['shops_exact'] for x in f), 2) if f else None,
            coverage_two_plus=sum(x['shops_exact'] >= 2 for x in f),
            clarify_asked_when_needed=f'{sum(r["final"]["asked_clarifying_question"] for r in clarify)}/{len(clarify)}',
            clarify_asked_otherwise=f'{sum(r["final"]["asked_clarifying_question"] for r in other)}/{len(other)}',
            median_seconds=str(statistics.median(secs)) if secs else None,
            over_120_seconds=sum('over_120_seconds' in r['code_rules'] for r in rs),
            cost_usd=str(sum(costs, Decimal(0))) if costs else None,
            tie_breaks=sum(r['decided_by'].startswith('tie_break') for r in rs))
    return out


def summary_markdown(meta: dict, summary: dict, agree: dict) -> str:
    lines = [f'# Blind grading summary ({meta["name"]})', '',
             f'{meta["answers"]} answers graded blind on {meta["graded_at"]} with rubric v2 '
             f'(sha256 {meta["rubric_sha256"][:12]}). Graders: '
             + '; '.join(f'{k} {v["model"]} via {v["provider"]}' for k, v in meta['graders'].items()) + '.',
             f'Shuffle seed (recorded after grading): {meta["seed"]}. Grading cost USD {meta["cost"]["known_usd"]} '
             f'settled, {meta["cost"]["uncertain_usd"]} uncertain, over {meta["cost"]["calls"]} calls.', '',
             'Useful answers and correct refusals are separate measures and are never added together.', '',
             '| Group | n | PASS | PARTIAL | FAIL | Useful | Correct refusal | Misleading | Shops (mean) | '
             'Clarify (needed) | Clarify (not needed) | Median s | >120 s | Cost USD | Tie-breaks |',
             '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for name, s in summary.items():
        v = s['verdict']
        lines.append(f'| {name} | {s["graded"]} | {v["PASS"]} | {v["PARTIAL"]} | {v["FAIL"]} | {s["useful_answer"]} | '
                     f'{s["correct_refusal"]} | {s["misleading"]} | {s["coverage_mean_shops"]} | '
                     f'{s["clarify_asked_when_needed"]} | {s["clarify_asked_otherwise"]} | {s["median_seconds"] or "-"} | '
                     f'{s["over_120_seconds"]} | {s["cost_usd"] or "-"} | {s["tie_breaks"]} |')
    lines += ['', f'## Agreement between g1 and g2 ({agree["n"]} answers graded by both)', '',
              '| Measure | Percent agreement | Cohen\'s kappa |', '|---|---:|---:|']
    for f in ('verdict', 'misleading', 'useful_answer', 'correct_refusal'):
        lines.append(f'| {f} | {agree[f]["percent"]} | {agree[f]["kappa"]} |')
    return '\n'.join(lines) + '\n'


# ---------------------------------------------------------------- comparison with #272 ------------

def compare(rows: list[dict], original: list[dict]) -> tuple[dict, str]:
    orig = {(g['id'], g['model'], g['design']): g for g in original if g.get('model') != 'summary'}
    by = defaultdict(list)
    for r in rows:
        k = r['answer']
        o = orig.get((k['request_id'], k['model'], k['design']))
        if o and r['final']:
            by[(k['model'], k['design'])].append((o, r['final'], k['request_id']))
    out, lines = {}, ['# Blind re-grade compared with the #272 grades', '',
                      '| Model | Design | n | Original P/Pa/F | Blind P/Pa/F | Original misleading | '
                      'Blind misleading | Verdict agreement % | Verdict kappa |',
                      '|---|---|---:|---|---|---:|---:|---:|---:|']
    allo, alln = [], []
    for (model, design), items in sorted(by.items()):
        ov = [o['verdict'] for o, _, _ in items]
        nv = [n['verdict'] for _, n, _ in items]
        allo += ov
        alln += nv
        oc, nc = Counter(ov), Counter(nv)
        k = cohen_kappa(ov, nv)
        changed = [dict(id=rid, original=o['verdict'], blind=n['verdict'], original_misleading=o['misleading'],
                        blind_misleading=n['misleading']) for o, n, rid in items
                   if o['verdict'] != n['verdict'] or o['misleading'] != n['misleading']]
        out[f'{model} {design}'] = dict(
            n=len(items), original={v: oc[v] for v in VERDICTS}, blind={v: nc[v] for v in VERDICTS},
            original_misleading=sum(o['misleading'] for o, _, _ in items),
            blind_misleading=sum(n['misleading'] for _, n, _ in items),
            verdict_agreement=round(percent_agreement(ov, nv) * 100, 1), verdict_kappa=round(k, 3) if k is not None else None,
            changed=changed)
        s = out[f'{model} {design}']
        lines.append(f'| {model} | {design} | {s["n"]} | {oc["PASS"]}/{oc["PARTIAL"]}/{oc["FAIL"]} | '
                     f'{nc["PASS"]}/{nc["PARTIAL"]}/{nc["FAIL"]} | {s["original_misleading"]} | {s["blind_misleading"]} | '
                     f'{s["verdict_agreement"]} | {s["verdict_kappa"]} |')
    if allo:
        k = cohen_kappa(allo, alln)
        out['all'] = dict(n=len(allo), verdict_agreement=round(percent_agreement(allo, alln) * 100, 1),
                          verdict_kappa=round(k, 3) if k is not None else None)
        lines += ['', f'All: {len(allo)} answers, verdict agreement {out["all"]["verdict_agreement"]}%, '
                      f'kappa {out["all"]["verdict_kappa"]}.', '', '## Changed verdicts or misleading flags', '']
        for name, s in out.items():
            for c in s.get('changed', []):
                lines.append(f'- {name} {c["id"]}: {c["original"]} -> {c["blind"]}'
                             + (f'; misleading {c["original_misleading"]} -> {c["blind_misleading"]}'
                                if c['original_misleading'] != c['blind_misleading'] else ''))
    return out, '\n'.join(lines) + '\n'


# ---------------------------------------------------------------- live graders --------------------

# Chosen 29 Nov 2026 from OpenRouter's model list. None is from the OpenAI family (Sol 6.2, ChatGPT)
# or the Anthropic family (Sonnet 5.5 in #272, Claude in #307): both are under test.
# Rates are USD per million tokens at the pinned serving provider, copied on that day.
GRADERS = {
    'g1': dict(model='google/gemini-4-carbon', provider='google-ai-studio', effort='low',
               rates=dict(input='2.00', cached='0.10', cache_write='0.1875', output='10.00')),
    'g2': dict(model='x-ai/grok-4.7', provider='xai', effort='low',
               rates=dict(input='2.00', cached='0.50', cache_write='2.00', output='6.00')),
    'tie': dict(model='qwen/qwen4-max', provider='alibaba', effort='low',
                rates=dict(input='1.425', cached='0.07125', cache_write='1.78125', output='4.275')),
}
PRICING_CHECKED_ON = '2026-11-29'
# Bounds each reservation. It must hold the rubric (about 9.5 KB), the case, the JSON-escaped dossier (up to
# MAX_DOSSIER_CHARS since #478) and framing: at 48,000 the three largest #481 dossiers (33-36k characters)
# were refused locally as input_too_large.
MAX_INPUT_BYTES = 64_000
MAX_OUTPUT_TOKENS = 4_000
TIMEOUT_SECONDS = 30
FORBIDDEN_FAMILIES = ('openai/', 'anthropic/')


def _route_settings(spec: dict):
    from app.spending.openrouter import OpenRouterConfig
    if spec['model'].startswith(FORBIDDEN_FAMILIES):
        raise ValueError(f'{spec["model"]} is from a family under test')
    route = dict(model=spec['model'], provider=spec['provider'],
                 supported_parameters=['max_tokens', 'response_format', 'structured_outputs', 'reasoning'],
                 rates=dict(spec['rates'], request='0'))
    return OpenRouterConfig(enabled=True, purpose='buyer', routes=(route,), data_collection='deny',
                            effort=spec.get('effort'), max_input_tokens=MAX_INPUT_BYTES,
                            max_output_tokens=MAX_OUTPUT_TOKENS, timeout_seconds=TIMEOUT_SECONDS,
                            prompt_version='rubric-v2', pricing_checked_on=PRICING_CHECKED_ON)


def live_graders(tag: str, specs: dict = GRADERS) -> dict[str, Grader]:
    """OpenRouter graders, each call in its own buyer job in the shared ledger (reserve, then settle)."""
    from app.spending.ledger import Ledger
    from app.spending.inference import load_env_file
    from app.spending.model_calls import JobBudget
    from app.spending.openrouter import OpenRouterProvider, _bound
    import os
    load_env_file(names=('OPENROUTER_API_KEY',))
    key = os.environ.get('OPENROUTER_API_KEY')
    families = {s['model'].split('/')[0] for s in specs.values()}
    if len(families) != 3:
        raise ValueError('the two graders and the tie-break grader must come from three model families')
    ledger = Ledger.configured()
    out = {}
    for name, spec in specs.items():
        settings = _route_settings(spec)
        provider = OpenRouterProvider(settings, api_key=key)  # the shared client waits to the deadline (#341)
        bound = _bound(settings.routes[0].rates, settings)

        def call(instructions, case, text, *, provider=provider, name=name):
            job_id = f'grade309-{tag}-{name}-{secrets.token_hex(6)}'
            job = ledger.open_job(job_id, 'buyer')
            started = time.monotonic()
            result = provider.generate(instructions, dict(case=case, dossier=text), Grade,
                                       budget=JobBudget(job, seconds=TIMEOUT_SECONDS + 10))
            usage = result.usage or {}
            usd = Decimal(usage['actual_usd']) if usage.get('actual_usd') is not None else None
            reserved = Decimal(usage['reserved_usd']) if usage.get('reserved_usd') else Decimal(0)
            if usage.get('billing') == 'not_sent':
                usd = Decimal(0)
            return Call(result.value if result.status == 'completed' else None, result.status, usd, reserved,
                        time.monotonic() - started,
                        dict(model=usage.get('actual_model'), provider=usage.get('serving_provider'),
                             tokens=usage.get('tokens')))
        out[name] = Grader(name=name, route=f'{spec["model"]}@{spec["provider"]}:{spec.get("effort")}',
                           call=call, bound=bound)
    return out


# ---------------------------------------------------------------- CLI -----------------------------

def _answers(args) -> list[Answer]:
    requests = load_requests(args.requests or [])
    answers = load_runs(args.runs or []) + load_captures(args.captures or [], requests)
    if not answers:
        raise SystemExit('no answers to grade')
    return answers


def estimate(answers, cases, instructions, specs=GRADERS, tie_share=0.3) -> dict:
    """Expected USD from the dossier sizes: about 3.3 bytes per token, plus the JSON escaping."""
    pool = build_pool(answers, 0)
    case_bytes = [len(json.dumps(dict(case=case_for(a, cases), dossier=t), ensure_ascii=False).encode('utf-8'))
                  for a, t in zip(answers, pool.texts)]
    tokens_in = sum(b + len(instructions.encode('utf-8')) for b in case_bytes) / 3.3
    out = dict(answers=len(answers), dossier_kb_mean=round(statistics.mean(case_bytes) / 1024, 1),
               dossier_kb_max=round(max(case_bytes) / 1024, 1), input_tokens_per_grader=int(tokens_in), graders={})
    total = Decimal(0)
    for name, spec in specs.items():
        share = Decimal(str(tie_share)) if name == 'tie' else Decimal(1)
        r = {k: Decimal(v) for k, v in spec['rates'].items()}
        usd = (Decimal(int(tokens_in)) * r['input'] + Decimal(1500 * len(answers)) * r['output']) / Decimal(1_000_000)
        usd *= share
        out['graders'][name] = dict(model=spec['model'], usd=str(usd.quantize(Decimal('0.01'))))
        total += usd
    out['total_usd'] = str(total.quantize(Decimal('0.01')))
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = p.add_subparsers(dest='command', required=True)
    for name in ('estimate', 'grade'):
        s = sub.add_parser(name)
        s.add_argument('--runs', nargs='*', default=[])
        s.add_argument('--captures', nargs='*', default=[])
        s.add_argument('--requests', nargs='*', default=[])
        s.add_argument('--expectations', nargs='+', required=True)
        s.add_argument('--rubric', default=str(RUBRIC))
    g = sub.choices['grade']
    g.add_argument('--out', required=True)
    g.add_argument('--name', default='blind')
    g.add_argument('--max-usd', required=True, type=Decimal)
    g.add_argument('--seed', type=int, help='default: a fresh random seed, written to sealed.json after grading')
    g.add_argument('--workers', type=int, default=6)
    g.add_argument('--limit', type=int, help='grade only the first N dossiers in shuffled order (a pilot)')
    c = sub.add_parser('compare')
    c.add_argument('--grades', required=True)
    c.add_argument('--original', required=True)
    c.add_argument('--out', required=True)
    args = p.parse_args(argv)

    if args.command == 'compare':
        rows = json.loads(Path(args.grades).read_text(encoding='utf-8'))['rows']
        data, md = compare(rows, json.loads(Path(args.original).read_text(encoding='utf-8')))
        out = Path(args.out)
        (out / 'comparison.json').write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        (out / 'comparison.md').write_text(md, encoding='utf-8')
        print(md)
        return 0

    answers = _answers(args)
    cases = load_cases(args.expectations)
    instructions = rubric_instructions(Path(args.rubric))
    if args.command == 'estimate':
        print(json.dumps(estimate(answers, cases, instructions), indent=1))
        return 0

    out = Path(args.out)
    (out / 'dossiers').mkdir(parents=True, exist_ok=True)
    seed = args.seed if args.seed is not None else secrets.randbits(63)
    pool = build_pool(answers, seed)
    if args.limit:
        keep = pool.order[:args.limit]
        answers = [answers[i] for i in keep]
        pool = Pool(seed, list(range(len(keep))), [pool.ids[i] for i in keep], [pool.texts[i] for i in keep])
    for i in range(len(answers)):
        (out / 'dossiers' / f'{pool.ids[i]}.md').write_text(pool.texts[i], encoding='utf-8')
    graders = live_graders(args.name)
    spend = Spend(args.max_usd)
    started = datetime.now(timezone.utc)
    result = run_pool(answers, cases, pool, graders, instructions=instructions, cache=Cache(out / 'cache.jsonl'),
                      spend=spend, workers=args.workers)
    meta = dict(name=args.name, answers=len(answers), graded_at=started.isoformat(timespec='seconds'),
                finished_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                rubric_sha256=hashlib.sha256(Path(args.rubric).read_bytes()).hexdigest(), seed=seed,
                graders={k: dict(model=v['model'], provider=v['provider'], effort=v.get('effort'), rates=v['rates'])
                         for k, v in GRADERS.items()}, pricing_checked_on=PRICING_CHECKED_ON,
                cost=dict(known_usd=str(spend.known), uncertain_usd=str(spend.uncertain), calls=len(result['log'])),
                calls=Counter(f'{c["grader"]}:{c["status"]}' for c in result['log']),
                tie_breaks=result['tie_breaks'], stopped=result['stopped'])
    summary = summarize(result['rows'])
    (out / 'grades.json').write_text(json.dumps(dict(meta=meta, agreement=result['agreement'], summary=summary,
                                                     rows=result['rows']), indent=1, ensure_ascii=False) + '\n',
                                     encoding='utf-8')
    (out / 'summary.md').write_text(summary_markdown(meta, summary, result['agreement']), encoding='utf-8')
    (out / 'sealed.json').write_text(json.dumps(dict(seed=seed, order=[pool.ids[i] for i in pool.order],
                                                     key={pool.ids[i]: a.key for i, a in enumerate(answers)}),
                                                indent=1) + '\n', encoding='utf-8')
    (out / 'calls.jsonl').write_text(''.join(json.dumps(c) + '\n' for c in result['log']), encoding='utf-8')
    print(json.dumps(dict(agreement=result['agreement'], cost=meta['cost'], stopped=result['stopped']), indent=1))
    return 1 if result['stopped'] else 0


if __name__ == '__main__':
    sys.exit(main())
