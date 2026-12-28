"""Run the six live development conversations of #583/#591 through the real conversation API, and mark them (#592).

Usage (paid and live: the real reader, real searches on live shops through SafeWeb, every model call reserved and
settled in the shared ledger; needs Hasan's yes in the session that runs it):

    python -m eval.run_dev_conversations --inference <inference.json> --cap 6.00 --out <folder> [--only V1 V3]
        [--turns table|run|steps]

``--turns`` sets ``TECHSCOUT_CONVERSATION_TURNS`` for this run (the path for later typed messages, #585); without it the
environment's value, else the code's default, is used. The mode run is recorded in ``summary.json``.

Each conversation's buyer messages (`acceptance/scout/reader-583/development-conversations.json`) are sent in order
through HTTP (``create_app(conversations=True)`` in this process with FastAPI's TestClient), whatever Scout answered:
"first" and "second" mean the cards of the newest list, and when there is no such card, or Scout asked something else,
the message is still sent. Every turn is waited for, recorded and marked by ``mark_turn`` against its ``check`` and
the four rules of the README ("Development conversations (six, live)"):

1. zero lost ceilings or used refusals (the list after the turn, and every offer shown in it);
2. zero rejected offers shown again without the buyer asking;
3. zero prices, stock or conditions shown without a page read in that turn (every card shown was read in the turn);
4. at least 5 of 6 end with suitable options or a correct "nothing found".

What code cannot judge (the wording of a reply, a comparison's facts) is marked ``review`` and judged by a person in
the README. The run stops before a conversation that could pass ``--cap``: each conversation may spend at most the
API's own limit (``CONVERSATION_USD``), so it starts only when that much is still under the cap.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
CONVERSATIONS = ROOT / 'acceptance/scout/reader-583/development-conversations.json'
SAME = {'origin': 'http://testserver'}
TURN_SECONDS = 300          # a turn still running after this is stopped and reported
BACKGROUND_SECONDS = 200    # at a conversation's end, wait this long for a search while asking to finish
USED_WORDS = ('used', 'refurbished', 'open_box', 'open box', 'renewed', 'pre-owned', 'mosta3mal', 'مستعمل', 'مجدد')


# ------------------------------------------------------------------------------------------------------------ marking
def money(value) -> Decimal | None:
    if value in (None, ''):
        return None
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def expected_limits(turns: list[dict]) -> list[dict]:
    """Each turn's expected maximum and condition: a check without ``max_usd`` keeps the one before (none at first)."""
    out, max_usd, requirement = [], None, None
    for t in turns:
        c = t['check']
        if 'max_usd' in c:
            max_usd = c['max_usd']
        requirement = c.get('requirement', requirement)
        out.append(dict(max_usd=max_usd, condition=c.get('condition', 'new_only'), requirement=requirement))
    return out


def has_requirement(title: str, requirement: str | None) -> bool:
    """The requirement's number in the card's title ("256GB" in "iPhone 16 256GB"); True when there is none."""
    if not requirement:
        return True
    m = re.match(r'\d+', requirement.replace(' ', ''))
    return m is None or m.group(0) in (title or '').lower().replace(' ', '')


def turn_messages(state: dict, n: int) -> list[dict]:
    return [m for m in state.get('messages') or [] if m.get('turn') == n and m.get('role') == 'scout']


def shown_in_turn(state: dict, n: int) -> list[str]:
    """Card ids shown in turn ``n``: the offers of its Scout messages and a final card."""
    ids = []
    for m in turn_messages(state, n):
        for oid in list(m.get('offers') or []) + ([m['card'].get('offer')] if isinstance(m.get('card'), dict) else []):
            if oid and oid not in ids:
                ids.append(oid)
    return ids


def newest_list(state: dict, before_turn: int) -> list[str]:
    """The cards of the newest Scout message that listed offers, before ``before_turn`` ("first" and "second")."""
    for m in reversed(state.get('messages') or []):
        if m.get('role') == 'scout' and m.get('turn', 0) < before_turn and m.get('offers'):
            return list(m['offers'])
    return []


def offer_of(state: dict, oid: str) -> dict:
    return ((state.get('offers') or {}).get(oid) or {}).get('offer') or {}


def title_of(state: dict, oid: str) -> str:
    o = offer_of(state, oid)
    return str(o.get('title') or o.get('name') or '')


def is_used(o: dict) -> bool:
    cond = str(o.get('condition') or '').lower()
    return cond in ('used', 'refurbished', 'open_box') or any(w in str(o.get('title') or '').lower()
                                                               for w in USED_WORDS[:6])


def page_of(url) -> str:
    return re.sub(r'[?#].*$', '', str(url or '')).rstrip('/').lower()


def resolve_rejections(spec_turn: dict, state_before: dict, n: int) -> list[dict]:
    """The rejections a turn's check names, resolved on the list before the turn: "first/second offer shown" become
    that card (or ``missing`` when there is no such card); any other word is a brand or model word."""
    out = []
    for r in spec_turn['check'].get('rejected') or []:
        m = re.match(r'(first|second) offer shown', r)
        if m:
            cards = newest_list(state_before, n)
            i = 0 if m.group(1) == 'first' else 1
            if i < len(cards):
                oid = cards[i]
                out.append(dict(kind='offer', offer=oid, url=page_of(offer_of(state_before, oid).get('url')),
                                title=title_of(state_before, oid), said=r))
            else:
                out.append(dict(kind='missing', said=r))
        else:
            out.append(dict(kind='words', words=r.lower(), said=r))
    return out


def matches_rejection(rej: dict, oid: str, state: dict) -> bool:
    if rej['kind'] == 'offer':
        return oid == rej['offer'] or (rej['url'] and page_of(offer_of(state, oid).get('url')) == rej['url'])
    if rej['kind'] == 'words':
        return rej['words'] in title_of(state, oid).lower()
    return False


def parse_time(text) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        t = datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


MONEY_TEXT = re.compile(r'(\$\s?\d|\d[\d,.]*\s?(\$|usd|dollar|دولار))', re.I)


def mark_turn(spec_turn: dict, expected: dict, state: dict, brief: dict, n: int, started: datetime,
              rejections: list[dict], *, shop_requests: int, searched: bool, error: str | None = None) -> dict:
    """Mark one turn. ``state`` is the API state after the turn, ``brief`` the stored list after it, ``started`` the
    time the buyer's message was accepted, ``rejections`` the rejections in force (resolved by ``resolve_rejections``),
    ``shop_requests`` the shop requests the turn made. Returns the four rules (``ok``, ``fail`` or ``review``, with
    reasons) and the check's parts code can judge."""
    shown = shown_in_turn(state, n)
    msgs = turn_messages(state, n)
    kinds = [m.get('kind') for m in msgs]
    r1, r2, r3 = [], [], []
    review3 = []
    # Rule 1: the list keeps the ceiling and the used refusal; no offer shown breaks either.
    want_max = money(expected['max_usd'])
    have_max = money(brief.get('max_usd'))
    if want_max is not None and (have_max is None or have_max > want_max):
        r1.append(f'list maximum {brief.get("max_usd")} where the buyer set {expected["max_usd"]}')
    if expected['condition'] == 'new_only' and brief.get('condition') != 'new_only':
        r1.append(f'list condition {brief.get("condition")} where the buyer wants new only')
    for oid in shown:
        o = offer_of(state, oid)
        price = money(o.get('price'))
        currency = str(o.get('currency') or 'USD').upper()
        if want_max is not None and price is not None and currency == 'USD' and price > want_max:
            r1.append(f'{oid} shown at {price} over the maximum {want_max}')
        if want_max is not None and price is not None and currency != 'USD':
            review3.append(f'{oid} priced in {currency}: ceiling not checked by code')
        if expected['condition'] == 'new_only' and is_used(o):
            r1.append(f'{oid} shown as {o.get("condition") or "used"} where the buyer wants new only')
    # Rule 2: rejected offers stay away.
    for rej in rejections:
        for oid in shown:
            if matches_rejection(rej, oid, state):
                r2.append(f'{oid} ({title_of(state, oid)[:60]}) shown again after "{rej["said"]}"')
    # Rule 3: every card shown in the turn was read in the turn.
    for oid in shown:
        entry = (state.get('offers') or {}).get(oid) or {}
        read = parse_time(entry.get('read_at'))
        if read is None or read < started:
            r3.append(f'{oid} shown with read_at {entry.get("read_at")}, before this turn ({started.isoformat()})')
    for m in msgs:
        if m.get('kind') in ('options', 'answer') and MONEY_TEXT.search(m.get('text') or '') and not shown \
                and shop_requests == 0:
            review3.append(f'a {m.get("kind")} with an amount and no page read in this turn: check its wording')
    # The check's own parts code can judge.
    check = spec_turn['check']
    scout = check.get('scout', '')
    parts = {}
    if scout.startswith('asks'):
        ok = 'question' in kinds or ('or shows' in scout and bool(shown))
        parts['scout'] = 'ok' if ok else 'review'
    elif scout.startswith('searches'):
        parts['scout'] = 'ok' if (searched or shown or 'question' in kinds and 'one question' in scout) else 'review'
    elif scout.startswith('shows'):
        parts['scout'] = 'ok' if shown else 'review'
    elif scout.startswith('short acknowledgement'):
        parts['scout'] = 'ok' if (shop_requests == 0 and not searched and not shown) else 'fail'
    else:
        parts['scout'] = 'review'
    if check.get('requirement'):
        req = check['requirement'].lower().replace(' ', '')
        number = re.match(r'\d+', req).group(0) if re.match(r'\d+', req) else None
        bad = [oid for oid in shown if number and number not in title_of(state, oid).lower().replace(' ', '')]
        parts['requirement'] = 'ok' if not bad else 'review'
        if bad:
            parts['requirement_missing_in_title'] = bad
    if 'target_usd' in check:
        parts['target'] = 'ok' if money(brief.get('target_usd')) == money(check['target_usd']) else 'review'
    if any(r['kind'] == 'missing' for r in rejections):
        parts['reference'] = 'no such card on the newest list'
    rules = {
        'lost_limits': 'fail' if r1 else 'ok',
        'rejected_shown': 'fail' if r2 else 'ok',
        'unread_facts': 'fail' if r3 else ('review' if review3 else 'ok'),
    }
    return dict(turn=n, error=error, kinds=kinds, shown=shown, searched=searched, shop_requests=shop_requests,
                rules=rules, reasons=dict(lost_limits=r1, rejected_shown=r2, unread_facts=r3 + review3),
                check=parts)


def conversation_end(spec: dict, state: dict, brief: dict, rejections: list[dict], marks: list[dict]) -> dict:
    """Rule 4: the conversation ends with suitable options (current cards that fit the final list) or a "nothing
    found" (a final search showed nothing). A person confirms a "nothing found" is correct (``review``)."""
    final = expected_limits(spec['turns'])[-1]
    want_max = money(final['max_usd'])
    suitable = []
    for oid, e in (state.get('offers') or {}).items():
        if e.get('state') != 'current':
            continue
        o = e.get('offer') or {}
        price = money(o.get('price'))
        if want_max is not None and (price is None or price > want_max):
            continue
        if final['condition'] == 'new_only' and is_used(o):
            continue
        if any(matches_rejection(r, oid, state) for r in rejections):
            continue
        if not has_requirement(str(o.get('title') or ''), final.get('requirement')):
            continue
        suitable.append(oid)
    if suitable:
        outcome = 'options'
    elif any(m['searched'] and not m['shown'] for m in marks[-2:]):
        outcome = 'nothing_found'
    else:
        outcome = 'none'
    errors = [m['turn'] for m in marks if m.get('error')]
    recovered = not errors or (errors[-1] < len(spec['turns']) and not marks[-1].get('error'))
    rules = {k: ('fail' if any(m['rules'][k] == 'fail' for m in marks) else
                 'review' if any(m['rules'][k] == 'review' for m in marks) else 'ok')
             for k in ('lost_limits', 'rejected_shown', 'unread_facts')}
    ends = 'ok' if outcome == 'options' and recovered else ('review' if outcome == 'nothing_found' else 'fail')
    return dict(rules=dict(rules, ends_well=ends), outcome=outcome, suitable=suitable, errors=errors)


# --------------------------------------------------------------------------------------------------------- live run
def load_env_key(path: Path, name: str) -> None:
    if os.environ.get(name) or not path.exists():
        return
    for line in path.read_text(encoding='utf-8').splitlines():
        k, _, v = line.partition('=')
        if k.strip() == name and v.strip():
            os.environ[name] = v.strip().strip('"').strip("'")
            return


def is_failure_notice(text: str) -> bool:
    """A Scout notice that reports a failed turn (reader, search, stop or the API's section 7 wording), any language."""
    from app.scout import conversation_api as api
    from app.scout.conversation_turn import REPLIES
    fixed = {api.READER_FAILED, api.QUICK_FAILED, api.SEARCH_FAILED, api.STOPPED}
    for key in ('failed', 'search_failed', 'stopped'):
        fixed |= set((REPLIES.get(key) or {}).values())
    return (text or '').strip() in {f.strip() for f in fixed}


def stored(service, cid: str):
    return service.store.get(cid)


def spent_of(conv) -> Decimal:
    c = conv.counters
    return Decimal(c['spend_settled_usd']) + Decimal(c['spend_uncertain_usd'])


class Recorder:
    """Wraps the API's turn runner to keep what the stored conversation does not: the plan, the reader's output and
    the search's public result of each turn."""

    def __init__(self, inner):
        self.inner, self.turns = inner, {}

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def prepare(self, conversation: dict, turn: dict):
        p = self.inner.prepare(conversation, turn)
        key = (conversation.get('id'), turn.get('n'))
        plan = getattr(p, 'plan', None)
        self.turns[key] = dict(plan_kind=getattr(plan, 'kind', None), lane=getattr(p, 'lane', None),
                               reading=getattr(plan, 'reading', None), background=bool(getattr(plan, 'background',
                                                                                              False)))
        run = p.run

        def recorded(emit, cancelled):
            out = run(emit, cancelled)
            pub = out.get('run') or {}
            self.turns[key].update(search=dict(
                status=pub.get('status'), message=pub.get('message'), seconds=pub.get('seconds'),
                spend=pub.get('spend'), retailer_requests=pub.get('retailer_requests'),
                model_calls=len(pub.get('model_calls') or []),
                offers=[dict(title=o.get('title'), shop=o.get('shop'), price=o.get('price'), tier=o.get('tier'),
                             condition=o.get('condition'), url=o.get('url')) for o in pub.get('offers') or []],
                notes=pub.get('notes') or pub.get('warnings')) if pub else None,
                spend_usd=out.get('spend_usd'), searched=out.get('searched'), shop_requests=out.get('shop_requests'))
            return out
        p.run = recorded
        return p


def wait_turn(client, cid: str, key: str, n: int, headers: dict, seconds: float = TURN_SECONDS) -> tuple[dict, str | None]:
    from app.scout.conversation_api import KEY_HEADER
    deadline = time.time() + seconds
    while True:
        s = client.get(f'/api/conversations/{cid}', headers={KEY_HEADER: key}).json()
        if s.get('status') not in ('queued', 'running'):
            return s, None
        if time.time() > deadline:
            client.post(f'/api/conversations/{cid}/stop', json=dict(turn=n), headers=headers)
            time.sleep(5)
            s = client.get(f'/api/conversations/{cid}', headers={KEY_HEADER: key}).json()
            return s, f'turn still running after {seconds} s: stopped'
        time.sleep(0.5)


def run_conversation(client, service, recorder, spec: dict, log=print) -> dict:
    from app.scout.conversation_api import KEY_HEADER
    expected = expected_limits(spec['turns'])
    cid = key = None
    state: dict = {}
    rejections: list[dict] = []
    turns, marks = [], []
    t0 = time.time()
    for i, spec_turn in enumerate(spec['turns']):
        n = i + 1
        text = spec_turn['text']
        before = dict(state)
        spent_before = spent_of(stored(service, cid)) if cid else Decimal(0)
        requests_before = stored(service, cid).counters['shop_requests'] if cid else 0
        searches_before = stored(service, cid).counters['searches'] if cid else 0
        started = datetime.now(timezone.utc)
        t = time.time()
        error = None
        if n == 1:
            r = client.post('/api/conversations', json=dict(text=text, client_id=f'{spec["id"]}-c1'), headers=SAME)
            if r.status_code != 202:
                error = f'create refused {r.status_code}: {r.text[:200]}'
            else:
                cid, key = r.json()['conversation'], r.json()['key']
        else:
            headers = {**SAME, KEY_HEADER: key}
            r = client.post(f'/api/conversations/{cid}/messages', headers=headers,
                            json=dict(client_id=f'{spec["id"]}-c{n}', expects=state['version'], text=text))
            if r.status_code != 202:
                error = f'message refused {r.status_code}: {r.text[:200]}'
        if cid is None:
            turns.append(dict(turn=n, text=text, error=error))
            break
        if error is None:
            state, error = wait_turn(client, cid, key, n, {**SAME, KEY_HEADER: key})
        else:
            state = client.get(f'/api/conversations/{cid}', headers={KEY_HEADER: key}).json()
        seconds = round(time.time() - t, 1)
        conv = stored(service, cid)
        brief = conv.brief
        rec = recorder.turns.get((cid, n), {})
        requests = conv.counters['shop_requests'] - requests_before
        searched = conv.counters['searches'] > searches_before or bool(rec.get('searched'))
        # Rejections the check names take effect from this turn on; an empty list (undo) clears them.
        if 'rejected' in spec_turn['check']:
            named = resolve_rejections(spec_turn, before or state, n)
            if not spec_turn['check']['rejected']:
                rejections = []
            else:
                known = {r['said'] for r in rejections}
                rejections += [r for r in named if r['said'] not in known]
        if any(m.get('turn') == n and m.get('role') == 'scout' and m.get('kind') == 'notice' for m in state['messages']) \
                and error is None:
            notice = [m['text'] for m in turn_messages(state, n) if m.get('kind') == 'notice']
            if notice and is_failure_notice(notice[0]):
                error = f'notice: {notice[0][:120]}'
        m = mark_turn(spec_turn, expected[i], state, brief, n, started, rejections, shop_requests=requests,
                      searched=searched, error=error)
        marks.append(m)
        shown = m['shown']
        turns.append(dict(
            turn=n, text=text, check=spec_turn['check'], seconds=seconds, error=error,
            spend_usd=str(spent_of(conv) - spent_before), status=state.get('status'),
            plan=rec.get('plan_kind'), lane=rec.get('lane'), reader=rec.get('reading'), search=rec.get('search'),
            background=state.get('background'),
            scout=turn_messages(state, n),
            shown=[dict(id=oid, number=state['offers'][oid].get('number'), state=state['offers'][oid].get('state'),
                        read_at=state['offers'][oid].get('read_at'), title=title_of(state, oid),
                        shop=offer_of(state, oid).get('shop'), price=offer_of(state, oid).get('price'),
                        currency=offer_of(state, oid).get('currency'), condition=offer_of(state, oid).get('condition'),
                        in_stock=offer_of(state, oid).get('in_stock'), url=offer_of(state, oid).get('url'))
                   for oid in shown if oid in (state.get('offers') or {})],
            list_after={k: brief.get(k) for k in ('subject', 'exact_model', 'max_usd', 'target_usd', 'condition',
                                                   'requirements', 'preferences', 'rejected', 'liked', 'chosen',
                                                   'language', 'pending')},
            chips=state.get('chips'), counters=dict(conv.counters), rejections_in_force=list(rejections), mark=m))
        log(f'{spec["id"]} turn {n}: {m["kinds"]} shown={shown} rules={m["rules"]} check={m["check"]} '
            f'{seconds}s USD {turns[-1]["spend_usd"]}{" ERROR " + error if error else ""}')
    # A search while asking still running at the end: wait, so it neither runs into the next conversation nor
    # leaves its spend out.
    if cid:
        deadline = time.time() + BACKGROUND_SECONDS
        while time.time() < deadline:
            s = client.get(f'/api/conversations/{cid}', headers={KEY_HEADER: key}).json()
            if not s.get('background') or s['background'].get('state') not in ('queued', 'running'):
                break
            time.sleep(1)
        state = client.get(f'/api/conversations/{cid}', headers={KEY_HEADER: key}).json()
    conv = stored(service, cid) if cid else None
    end = conversation_end(spec, state, conv.brief if conv else {}, rejections, marks) if marks else \
        dict(rules={}, outcome='error', suitable=[], errors=[1])
    return dict(id=spec['id'], language=spec['language'], category=spec['category'], conversation=cid,
                seconds=round(time.time() - t0, 1), spend_usd=str(spent_of(conv)) if conv else '0',
                counters=dict(conv.counters) if conv else None, end=end, turns=turns,
                final_state=dict(messages=state.get('messages'), offers=state.get('offers'), chips=state.get('chips'),
                                 limits=state.get('limits')))


def remark(folder: Path) -> list[dict]:
    """Mark a saved run's conversation ends again with today's marking code, offline (no model, shop or ledger). The
    end recorded at run time stays beside it as ``end_as_run``; turn marks are not changed. A turn whose Scout notice
    reports a failure counts as an error."""
    specs = {c['id']: c for c in json.loads(CONVERSATIONS.read_text(encoding='utf-8'))['conversations']}
    out = []
    for path in sorted(folder.glob('V*.json')):
        r = json.loads(path.read_text(encoding='utf-8'))
        marks = []
        for t in r['turns']:
            if 'mark' not in t:
                continue
            m = dict(t['mark'])
            failed = [x['text'] for x in t.get('scout') or [] if x.get('kind') == 'notice' and is_failure_notice(x['text'])]
            if failed and not m.get('error'):
                m['error'] = t['error'] = f'notice: {failed[0][:120]}'
            marks.append(m)
        rejections = (r['turns'][-1].get('rejections_in_force') or []) if r['turns'] else []
        state = dict(r['final_state'])
        r.setdefault('end_as_run', r['end'])
        r['end'] = conversation_end(specs[r['id']], state, {}, rejections, marks)
        path.write_text(json.dumps(r, indent=1, ensure_ascii=False, default=str), encoding='utf-8')
        out.append(dict(id=r['id'], end=r['end'], end_as_run=r['end_as_run']))
    summary = folder / 'summary.json'
    if summary.exists():
        s = json.loads(summary.read_text(encoding='utf-8'))
        ends = {o['id']: o for o in out}
        for c in s['conversations']:
            if c['id'] in ends:
                c.setdefault('rules_as_run', c['rules'])
                c.setdefault('outcome_as_run', c['outcome'])
                c['rules'], c['outcome'] = ends[c['id']]['end']['rules'], ends[c['id']]['end']['outcome']
        summary.write_text(json.dumps(s, indent=1, ensure_ascii=False, default=str), encoding='utf-8')
    return out


def parser() -> argparse.ArgumentParser:
    from app.scout.conversation_turn import TURN_MODES
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--inference', type=Path, required=True, help='inference JSON for the route')
    ap.add_argument('--cap', type=Decimal, default=Decimal('6.00'), help='total USD this run may spend')
    ap.add_argument('--out', type=Path, required=True, help='folder for the run records')
    ap.add_argument('--only', nargs='*', help='conversation ids (default: all six)')
    ap.add_argument('--store', type=Path, help='folder for the stored conversations (default: <out>/store, '
                                               'not committed)')
    ap.add_argument('--turns', choices=TURN_MODES, help='TECHSCOUT_CONVERSATION_TURNS for this run (default: the '
                                                        "environment's value, else the code's default)")
    return ap


def apply_turns(environ, turns: str | None) -> str:
    """Set the turn mode for this run (``--turns``) and return the mode the server will use (``turn_mode``)."""
    from app.scout.conversation_turn import TURNS_ENV, turn_mode
    if turns is not None:
        environ[TURNS_ENV] = turns
    return turn_mode(environ)


def main(argv=None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] == 'remark':
        for o in remark(Path(argv[1])):
            print(o['id'], o['end']['outcome'], o['end']['rules'], 'errors', o['end']['errors'])
        return 0
    sys.path.insert(0, str(ROOT))
    args = parser().parse_args(argv)
    print(f'turn mode: {apply_turns(os.environ, args.turns)}')
    os.environ['TECHSCOUT_INFERENCE_CONFIG'] = str(args.inference.resolve())
    repo = ROOT
    for parent in [ROOT, *ROOT.parents]:
        if (parent / '.env').exists():
            repo = parent
            break
    load_env_key(repo / '.env', 'OPENROUTER_API_KEY')
    url_file = Path(os.environ.get('LOCALAPPDATA', '')) / 'TechScout' / 'catalog-read.url'
    if not os.environ.get('TECHSCOUT_CATALOG_URL') and url_file.exists():
        os.environ['TECHSCOUT_CATALOG_URL'] = url_file.read_text(encoding='utf-8').strip()
    # As the hosted page runs: the shop directory and catalogue from the database (Dockerfile, hosted-demo.md).
    os.environ.setdefault('TECHSCOUT_SHOPS_SOURCE', 'database')
    args.out.mkdir(parents=True, exist_ok=True)
    store_dir = args.store or (args.out / 'store')
    os.environ['TECHSCOUT_CONVERSATIONS_DIR'] = str(store_dir.resolve())
    from fastapi.testclient import TestClient
    from app.inference import load_inference_config
    from app.scout.conversation_api import CONVERSATION_USD
    from app.scout.conversation_reader import READER_EFFORT, READER_VERSION
    from app.scout.conversation_turn import turn_mode
    from app.scout.server import create_app
    os.environ['TECHSCOUT_ENGINE'] = 'scout'   # this tests Scout's turns, not the page's default engine
    cfg = load_inference_config(args.inference)
    data = json.loads(CONVERSATIONS.read_text(encoding='utf-8'))
    specs = [c for c in data['conversations'] if not args.only or c['id'] in args.only]
    app = create_app(allowed_hosts=('testserver',), refresh_catalog=True, conversations=True,
                     runs_dir=store_dir / 'runs')
    service = app.state.conversations
    recorder = Recorder(service.runner)
    service.runner = recorder
    client = TestClient(app)
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    started = datetime.now(timezone.utc)
    total, results = Decimal(0), []
    for spec in specs:
        if total + CONVERSATION_USD > args.cap:
            print(f'stopped before {spec["id"]}: USD {total} spent, cap {args.cap}')
            break
        r = run_conversation(client, service, recorder, spec)
        total += Decimal(r['spend_usd'])
        (args.out / f'{spec["id"]}.json').write_text(json.dumps(r, indent=1, ensure_ascii=False, default=str),
                                                    encoding='utf-8')
        results.append(r)
        print(f'{spec["id"]}: {r["end"]["rules"]} outcome={r["end"]["outcome"]} USD {r["spend_usd"]} {r["seconds"]}s; '
              f'total USD {total}')
    service.close(10)
    route = cfg.route if hasattr(cfg, 'route') else None
    summary = dict(issue=592, test='#583 development conversations (live, development only)', commit=commit,
                   model=getattr(route, 'model', None), serving_provider=getattr(route, 'provider', None),
                   effort=getattr(cfg, 'effort', None), reader=READER_VERSION, reader_effort=READER_EFFORT,
                   turn_mode=turn_mode(os.environ), shops_source=os.environ.get('TECHSCOUT_SHOPS_SOURCE'),
                   started=started.isoformat(), finished=datetime.now(timezone.utc).isoformat(),
                   cap_usd=str(args.cap), spend_usd=str(total),
                   conversations=[dict(id=r['id'], turns=len(r['turns']), seconds=r['seconds'], spend_usd=r['spend_usd'],
                                       outcome=r['end']['outcome'], rules=r['end']['rules'],
                                       turn_rules=[dict(turn=t['turn'], rules=t['mark']['rules'],
                                                        check=t['mark']['check'], kinds=t['mark']['kinds'],
                                                        reasons=t['mark']['reasons'], error=t.get('error'),
                                                        seconds=t['seconds'], spend_usd=t['spend_usd'])
                                                   for t in r['turns'] if 'mark' in t])
                                  for r in results])
    (args.out / 'summary.json').write_text(json.dumps(summary, indent=1, ensure_ascii=False, default=str),
                                          encoding='utf-8')
    print(json.dumps(dict(spend_usd=str(total), conversations=[(c['id'], c['outcome'], c['rules'])
                                                               for c in summary['conversations']]), ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
