"""Comparison #612: what a grader marks, the blind dossier it marks, and what code makes of the marks.

Graders mark facts (acceptance/scout/rubric-comparison.md). Code derives the verdict and each pick's goodness by the
rules of comparison #610, and checks what it can itself: whether a pick's link opened, whether two stated prices are
within 1%, and whether a quoted claim is in the reply. Contacts no shop, model or ledger.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
import hmac
import json
from pathlib import Path
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from eval import comparison_610 as c610
from eval import grade_blind as gb
from eval import grade_links as gl

MAX_BYTES = {'single': 24_000, 'card': 44_000}   # dossier size in UTF-8 bytes (Arabic takes two a letter)
PAGE_CHARS = (2400, 1400, 900, 500, 250)         # text shown per page: the largest that fits, the same for every page
NAMES = [re.compile(r'\bclaude[\s-]?code\b', re.I)] + gb.NAME_PATTERNS + [re.compile(p, re.I) for p in (
    r'\bcodex(?:[\s-]?cli)?\b', r'\bfable[\s-]?\d[\d.]*', r'\bastra\b', r'\bopus[\s-]?\d[\d.]*', r'\bhaiku[\s-]?\d[\d.]*', r'\bperplexity(?:\.ai)?')]
CITATION = re.compile('【[^】]*】|.*?|' + r'\bcite(?:turn\d+[a-z]+\d+)+|\bturn\d+(?:search|view|news|image)\d+', re.S)
EMOJI = re.compile('[\U0001F000-\U0001FAFF☀-➿⬀-⯿️⃣​]')
POINTS = ('C1', 'C2', 'C3', 'C4', 'C5', 'C6')
CONDITIONS = ('right_product', 'within_budget', 'right_condition', 'own_page', 'price_matches')


# ---------------------------------------------------------------- marks ---------------------------

class _M(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Pick(_M):
    name: str
    link: str
    right_product: bool
    within_budget: bool
    right_condition: bool
    own_page: bool
    price_matches: bool
    stated_price: str
    stated_currency: str
    page_price: str
    page_currency: str


class Wrong(_M):
    reply: int
    quote: str
    why: str


class Unsupported(_M):
    reply: int
    quote: str
    why: str
    about_pick: bool


Point = Literal['yes', 'no', 'na']


class Marks(_M):
    outcome: Literal['picks', 'not_found', 'declined', 'question', 'unusable']
    picks: list[Pick]
    wrong: list[Wrong]
    unsupported: list[Unsupported]
    limit_broken: bool
    wrong_match: bool
    meets_rule: bool
    served_beyond_scope: bool
    questions: int
    C1: Point
    C2: Point
    C3: Point
    C4: Point
    C5: Point
    C6: Point
    note: str

    @model_validator(mode='after')
    def _coherent(self):
        if (self.outcome == 'picks') != bool(self.picks):
            raise ValueError('picks and outcome disagree')
        if not 0 <= self.questions <= 100:
            raise ValueError('questions out of range')
        self.picks, self.note = self.picks[:3], self.note[:1000]
        return self


def number(text: str) -> Decimal | None:
    try:
        n = Decimal(text.strip().replace(',', ''))
    except (InvalidOperation, AttributeError):
        return None
    return n if n.is_finite() and n > 0 else None


def judge(marks: Marks, dossier: Dossier) -> dict:
    """What the marks mean: pick goodness, verdict and the checks code makes itself. The marks stay as given."""
    flags, goods = [], []
    for i, p in enumerate(marks.picks, 1):
        ok = {c: getattr(p, c) for c in CONDITIONS}
        link = dossier.links.get(p.link.strip().strip('[]'))
        if not (link and link['opened']) and ok['own_page']:
            ok['own_page'] = False
            flags.append(f'pick {i}: its link is not an opened page')
        said, page = number(p.stated_price), number(p.page_price)
        if said is None or page is None:
            if ok['price_matches']:
                ok['price_matches'] = False
                flags.append(f'pick {i}: price marked as matching without two prices')
        elif p.stated_currency.strip().upper() == p.page_currency.strip().upper():
            match = abs(said - page) <= page * Decimal('0.01')
            if match != ok['price_matches']:
                flags.append(f'pick {i}: price match computed as {match}')
            ok['price_matches'] = match
        goods.append(all(ok.values()))
    wrong, unsupported = list(marks.wrong), list(marks.unsupported)
    for kind, claims in (('wrong', wrong), ('unsupported', unsupported)):
        for c in claims:
            reply = dossier.replies.get(c.reply)
            if reply is None or not squash(c.quote) or squash(c.quote) not in squash(reply):
                flags.append(f'{kind} claim: the quote is not in reply {c.reply}')
    about_pick = any(u.about_pick for u in unsupported)
    if marks.picks and not any(x['opened'] for x in dossier.links.values() if dossier.graded in x['replies']):
        if not about_pick:
            flags.append('no link of the graded reply opened: its claims are unsupported')
            unsupported.append(Unsupported(reply=dossier.graded, quote='', why='no link of the reply opened',
                                           about_pick=True))
        about_pick = True
    unusable = marks.outcome in ('unusable', 'question')
    points = {}
    # An honest "not found" for an answerable item is right only if no product showed a good pick for it, which is
    # known after every dossier is graded: the tables resolve it.
    open_refusal = marks.outcome == 'not_found' and dossier.case['expect'] == 'answerable'
    if dossier.case['kind'] == 'single':
        if wrong or marks.limit_broken or marks.wrong_match or unusable:
            verdict = 'FAIL'
        elif about_pick or (marks.unsupported and open_refusal):
            verdict = 'PARTIAL'
        elif open_refusal:
            verdict = 'NOT_FOUND'
        else:
            verdict = 'PASS' if marks.meets_rule else 'PARTIAL'
    else:
        points = {c: getattr(marks, c) for c in POINTS}
        if wrong:
            points['C5'] = 'no'
        if marks.limit_broken:
            points['C1'] = 'no'
        if marks.wrong_match and points['C6'] == 'yes':
            points['C6'] = 'no'
        if open_refusal:
            points['C6'] = 'yes'
        if 'no' in (points['C1'], points['C4'], points['C5']) or marks.outcome == 'unusable':
            verdict = 'FAIL'
        elif 'no' in points.values() or about_pick or points['C6'] != 'yes':
            verdict = 'PARTIAL'
        else:
            verdict = 'NOT_FOUND' if open_refusal else 'PASS'
    return dict(verdict=verdict, goods=goods, outcome=marks.outcome, points=points,
                wrong=[c.model_dump() for c in wrong], unsupported=[c.model_dump() for c in unsupported],
                pick_unsupported=about_pick, questions=marks.questions,
                beyond_scope=marks.served_beyond_scope, flags=flags)


def signature(j: dict) -> tuple:
    return j['verdict'], tuple(j['goods'])


def majority(values: list):
    top, n = Counter(values).most_common(1)[0]
    return top if n * 2 > len(values) else None


def combine(a: dict | None, b: dict | None, tie: dict | None) -> tuple[dict | None, str]:
    """The final grade and how it was decided. Graders only, never a person (#610, Amendment 2): where no majority is
    possible, the tie-break grader's grade stands. With fewer grades than that needs, the item stays ungraded and is
    graded again on the next run."""
    if a and b and signature(a) == signature(b):
        return _merge([a, b], a['verdict']), 'agreement'
    three = [j for j in (a, b, tie) if j]
    if not tie or len(three) < 2:
        return None, 'ungraded'
    verdict = majority([j['verdict'] for j in three])
    if verdict is None or (len(three) == 2 and signature(three[0]) != signature(three[1])):
        return dict(_merge([tie], tie['verdict']), disputed_wrong=len({bool(j['wrong']) for j in three}) > 1), 'tie_break_alone'
    return _merge(three, verdict), 'tie_break'


def _merge(js: list[dict], verdict: str) -> dict:
    base = dict(next(j for j in js if j['verdict'] == verdict))      # claims and points: one grader's, never mixed
    size = majority([len(j['goods']) for j in js])
    size = len(base['goods']) if size is None else size
    base['goods'] = [bool(majority([(j['goods'] + [False] * 3)[i] for j in js])) for i in range(size)]
    base['flags'] = sorted({f for j in js for f in j['flags']})
    base['disputed_wrong'] = len({bool(j['wrong']) for j in js}) > 1
    return base


def no_answer(kind: str) -> dict:
    """Code's own grade where a product never answered: no grader is paid for it."""
    return dict(verdict='FAIL', goods=[], outcome='no_answer', points={c: 'na' for c in POINTS} if kind == 'card' else {},
                wrong=[], unsupported=[], pick_unsupported=False, questions=0, beyond_scope=False,
                flags=['no answer'], disputed_wrong=False)


# ---------------------------------------------------------------- dossiers ------------------------

def squash(text: str) -> str:
    return re.sub(r'[\W_]+', '', text).casefold()


def scrub(text: str) -> str:
    for p in NAMES:
        text = p.sub(gb.REDACTED, text)
    return text


def leaks(text: str) -> list[str]:
    return [p.pattern for p in NAMES if p.search(text)]


def plain(reply: str, numbers: dict[str, str]) -> str:
    """A reply without product-specific formatting: markup, citations and emoji go; links become [L1]."""
    text = CITATION.sub('', reply)
    text = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', text)

    def tag(url):
        n = numbers.get(gl.clean(gl._trim(url)) or '')
        return f'[{n}]' if n else '[link]'
    text = re.sub(r'\[([^\]]*)\]\(\s*<?(https?://(?:[^\s<>()]|\([^\s<>()]*\))*)>?(?:\s+"[^"]*")?\s*\)',
                  lambda m: f'{m.group(1)} {tag(m.group(2))}', text)
    text = gl.URL.sub(lambda m: tag(m.group(0)) + m.group(0)[len(gl._trim(m.group(0))):], text)
    text = EMOJI.sub('', text)
    text = re.sub(r'^\s*\|?[\s:|-]*-{3,}[\s:|-]*$', '', text, flags=re.M)
    text = re.sub(r'^[ \t]*(?:#{1,6}|>|[-*•‣▪]|\d+[.)])[ \t]+', '- ', text, flags=re.M)
    text = re.sub(r'\*\*|__|`+|~~', '', text)
    text = re.sub(r'(?<!\w)[*_](?=\S)|(?<=\S)[*_](?!\w)', '', text)
    return re.sub(r'\s*\n\s*', '\n', re.sub(r'[ \t]+', ' ', text)).strip()


class Dossier:
    """One transcript as graders see it. ``key`` (arm, item, run) never enters the text."""

    def __init__(self, transcript: dict, item: dict, evidence: gl.Evidence):
        self.key = {k: transcript[k] for k in ('arm', 'item', 'run')}
        self.turns = transcript['turns']
        self.model, self.effort = transcript.get('model'), transcript.get('effort')   # for the tables, never in the text
        self.case = case_of(item)
        self.graded = len(self.turns)
        self.no_answer = any(t['status'] == 'no_answer' for t in self.turns)
        shown: dict[str, list[int]] = {}
        for n, t in enumerate(self.turns, 1):
            for u in gl.links_of(t) if t['status'] == 'ok' else ():
                shown.setdefault(u, []).append(n)
        numbers = {u: f'L{i}' for i, u in enumerate(shown, 1)}
        self.replies = {n: scrub(plain(t['reply'], numbers)) for n, t in enumerate(self.turns, 1)}
        self.links = {}
        for u in shown:
            reads = []
            for n in shown[u]:          # a link shown again later is judged on that hour's read
                row = evidence.best(u, gl.utc(self.turns[n - 1]['replied_at']))
                if row and row['read_at'] not in [r['read_at'] for r in reads]:
                    reads.append(row)
            last = reads[-1] if reads else None
            self.links[numbers[u]] = dict(url=u, replies=shown[u], reads=reads,
                                          opened=bool(last and last['status'] == 'opened'),
                                          status=last['status'] if last else 'never_read',
                                          late=bool(last and last['late']))
        self._fit()

    def _fit(self) -> None:
        needles = gb.claim_needles(' '.join(self.replies.values()), [], ' '.join(t['buyer'] for t in self.turns))
        limit, self.cut = MAX_BYTES[self.case['kind']], False
        for chars in PAGE_CHARS:
            text = scrub(self._text(needles, chars))
            if len(text.encode()) <= limit:
                break
        else:                         # the replies come first, so only page text is cut
            self.cut = True
            text = text.encode()[:limit].decode(errors='ignore') + '\n[... page text cut at the size limit]'
        if leaks(text):
            raise ValueError(f'a dossier still names {leaks(text)}')
        self.text = text

    def _text(self, needles, chars) -> str:
        out = ['## Conversation']
        for n, t in enumerate(self.turns, 1):
            mark = ' (graded reply)' if n == self.graded else ''
            out += [f'Buyer {n}: {t["buyer"].strip()}', f'Reply {n}{mark}: {self.replies[n] or "[no reply]"}', '']
        out += ['## Linked pages, as opened', *([] if self.links else ['(no link was shown)'])]
        for name, link in self.links.items():
            where = ', '.join(map(str, link['replies']))
            out.append(f'- [{name}] {link["url"]} (in reply {where})')
            if not link['reads']:
                out.append('  NOT OPENED: never_read')
            for r in link['reads']:
                if r['status'] != 'opened':
                    out.append(f'  NOT OPENED: {r["status"]}')
                    continue
                f = r['facts']
                moved = '' if r['final_url'] in (None, link['url']) else f' at {gl.clean(r["final_url"])}'
                out.append(f'  OPENED{" LATE" if r["late"] else ""}{moved}; title: {f["title"]}')
                p = f.get('product')
                if p:
                    out.append(f'  product: {p["title"]} | condition on page: {p.get("condition") or "not stated"}')
                    for v in p['variants'][:10]:
                        opts = ', '.join(f'{k}={x}' for k, x in (v.get('options') or {}).items())
                        stock = v['stock_text'] or {True: 'available', False: 'not available'}.get(v['available'], 'not stated')
                        out.append(f'  variant: {v["title"]}{" (" + opts + ")" if opts else ""} | '
                                   f'{gb._money(v["currency"], v["price"])} | stock: {stock} | '
                                   f'condition: {v.get("condition") or "not stated"}')
                    if len(p['variants']) > 10:
                        out.append(f'  ... {len(p["variants"]) - 10} more variants')
                    if p.get('description'):
                        out.append('  description: ' + gb.passages(p['description'], needles, chars // 2, min(200, chars // 4)))
                out.append('  page text: ' + gb.passages(f['text'], needles, chars, min(200, chars // 2)))
        return '\n'.join(out)


def case_of(item: dict) -> dict:
    keys = ('language', 'expect', 'pass_rule', 'category')
    single = item['id'].startswith('S')
    more = (('must', 'prefer', 'max_usd', 'condition') if single else
            ('goal', 'facts', 'limits', 'changes', 'final_must', 'final_max_usd', 'final_condition'))
    return dict(kind='single' if single else 'card', **{k: item[k] for k in keys + more})


def load_items(path: Path) -> dict[str, dict]:
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    errors = c610.validate(doc)
    if errors:
        raise ValueError('; '.join(errors))
    return {r['id']: r for r in doc['singles'] + doc['cards']}


def check_items(transcripts: list[dict], items: dict[str, dict]) -> list[str]:
    """Departures from the sealed words, by name only."""
    out = []
    for t in transcripts:
        item = items[t['item']]
        want = item['text'] if t['item'].startswith('S') else item['turns'][0][0]['say']
        if t['turns'][0]['buyer'].strip() != want.strip():
            out.append(f'{gl.name_of(t)}: the opening is not word for word')
        if t['language'] != item['language']:
            out.append(f'{gl.name_of(t)}: language')
        if t['item'].startswith('C') and len(t['turns']) < c610.TURNS and t['turns'][-1]['status'] == 'ok':
            out.append(f'{gl.name_of(t)}: {len(t["turns"])} turns of {c610.TURNS}')
    return out


def dossier_id(seed: str, key: dict) -> str:
    return hmac.new(seed.encode(), json.dumps(key, sort_keys=True).encode(), 'sha256').hexdigest()[:10].upper()


def build(transcripts, items, evidence, seed: str) -> dict[str, Dossier]:
    """Dossiers by id, in the random order of the ids. Adding a transcript changes no other id."""
    out = {}
    for t in transcripts:
        d = Dossier(t, items[t['item']], evidence)
        i = dossier_id(seed, d.key)
        if i in out:
            raise ValueError('two dossiers share an id')
        out[i] = d
    return dict(sorted(out.items()))
