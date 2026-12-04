"""One turn of the TechScout chat as the buyer sees it (#613): text, cards, links and notices, from the API's state.

The page draws the reply in the browser (``TALK_SCRIPT`` in `app/scout/page.py`). This is the same drawing as text: the
same parts, in the same order, with the page's own labels, which are read from the page and never copied here. Tests
compare it with the page's script run in Node. Contacts nothing.

A card's title carries its link (the page has a button "Open at <shop>"), so the buyer rules and the graders find each
card once, with its price on the same line. Buttons are not words: suggested replies are kept apart in ``suggested``.
"""
from __future__ import annotations

from datetime import datetime
from functools import lru_cache
import json
import re

# The page's INNER: a card's group already says that it is another option.
INNER = ('not among the three picks for your needs: listed as another option',
         'no reason tied to your stated use: listed as another option')
UNKNOWN_GAP = 'new condition is not stated by the shop'
ARABIC = re.compile('[؀-ۿ]')
TOKEN = re.compile(r"""//[^\n]*|'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"|([A-Za-z_]\w*)(?=\s*:)""")


@lru_cache(maxsize=1)
def words() -> dict:
    """The page's labels by language, read from its own script."""
    from app.scout.page import TALK_SCRIPT
    start = TALK_SCRIPT.index('const WORDS=') + len('const WORDS=')
    literal = TALK_SCRIPT[start:TALK_SCRIPT.index('}};', start) + 2]

    def plain(m):
        single, double, name = m.groups()
        if name is not None:
            return json.dumps(name)
        text = single if single is not None else double
        return '' if text is None else json.dumps(re.sub(r'\\(.)', r'\1', text), ensure_ascii=False)
    out = json.loads(TOKEN.sub(plain, literal))
    if set(out) != {'en', 'ar', 'arabizi'}:
        raise ValueError("the page's labels changed")
    return out


def plain_text(text):
    """The page's plainText: a bold phrase's marks are not drawn."""
    return re.sub(r'\*\*([^\s*](?:[^*\n]*[^\s*])?)\*\*', r'\1', text) if isinstance(text, str) else text


def language(text: str, before: str) -> str:
    if ARABIC.search(text):
        return 'ar'
    return 'en' if len(re.findall(r'[A-Za-z]{2,}', text)) > 2 else before


def turn_language(messages: list[dict], n: int) -> str:
    lang = 'en'
    for m in messages:
        if m.get('turn', 0) > n:
            break
        if m.get('role') == 'buyer':
            lang = language(m.get('text') or '', lang)
    said = next((m['lang'] for m in messages if m.get('turn') == n and m.get('role') == 'scout'
                 and m.get('lang') in words()), None)
    return said or lang


def _time(iso) -> datetime | None:
    try:
        return datetime.fromisoformat(iso.replace('Z', '+00:00'))
    except (AttributeError, ValueError):
        return None


def _stamp(m: dict):
    return m.get('read_at') or m.get('at')


def older(rec: dict, m: dict) -> bool:
    a, b = _time(rec.get('read_at')), _time(_stamp(m))
    return not (a is not None and b is not None and (b - a).total_seconds() < 120)


def clock(iso, now=None) -> str:
    """The page's clock for a buyer in Beirut (24 hours; the day too when it is another day)."""
    from app.scout.conversation_words import clock_text
    return clock_text(iso, 'en', now)


def link(url) -> str | None:
    """A link the page makes clickable: https only. Brackets and spaces are written so that it stays one link."""
    if not isinstance(url, str) or not url.startswith('https://'):
        return None
    for a, b in ((' ', '%20'), ('(', '%28'), (')', '%29'), ('<', '%3C'), ('>', '%3E')):
        url = url.replace(a, b)
    return url


def one_line(text) -> str:
    """A shop's words on one line, without the marks that would read as a link or a second line."""
    return ' '.join(str(text or '').replace('[', '(').replace(']', ')').replace('*', '').split())


def picked(oid: str, m: dict) -> dict | None:
    c = m.get('card')
    if not isinstance(c, dict) or c.get('offer') != oid:
        return None
    return {k: c[k] for k in ('title', 'shop', 'price', 'currency', 'condition', 'url', 'in_stock') if k in c}


def _title(o: dict) -> str:
    v = str(o.get('variant') or '').strip()
    title = str(o.get('title') or '')
    return title + (f' - {v}' if v and v != 'Default Title' and v.lower() not in title.lower() else '')


def _linked(title: str, url) -> str:
    to = link(url)
    # In bold, as other products write a name: the card's number then stays out of it for the buyer rules.
    return f'[**{one_line(title)}**]({to})' if to else f'**{one_line(title)}**'


def _fields(oid: str, rec: dict, o: dict, group: str, status: str | None) -> dict:
    """The facts the card shows, for the record. ``status`` is the short line of a card that is no longer an option."""
    keys = ('shop', 'title', 'variant', 'price', 'currency', 'in_stock', 'condition', 'url', 'identity')
    return dict(id=oid, number=rec.get('number'), group=group, state=rec.get('state'), status=status,
                read_at=rec.get('read_at'), **{k: o.get(k) for k in keys})


def _gap(text: str, w: dict) -> str:
    p = 'not confirmed: '
    return w['unconfirmed'] + text[len(p):] if text.startswith(p) else w['gaps'].get(text, text)


def card(oid: str, rec: dict, m: dict, w: dict, newest: bool, group: str, named_model, now=None) -> tuple[list[str], dict]:
    """The page's offerCard as lines, and the facts it shows."""
    pick = picked(oid, m)
    current = newest and rec.get('state') in ('current', 'buyer_link')
    own = rec.get('offer') or {}
    o = {**own, **pick} if pick else (m.get('cards') or {}).get(oid) or own
    n = f'({rec["number"]}) ' if rec.get('number') else ''

    def slim(status):
        name = one_line(f'{o.get("shop") or ""}, {o.get("title") or ""}')
        return [f'{n}{name} · {status}'], _fields(oid, rec, o, group, status)
    if rec.get('state') == 'rejected':
        return slim(w['rejected'])
    if not pick and rec.get('state') in ('unchecked', 'unavailable'):
        why = (rec.get('recheck') or {}).get('outcome')
        if why in w['recheck']:
            return slim(w['recheck'][why])
        if rec['state'] == 'unchecked':
            return slim(w['recheck']['not_suitable'] if own.get('tier') == 'rejected' else w['unchecked'])
        return slim(w['gone'])
    price = f'{o.get("currency") or ""} {o["price"]}'.strip() if o.get('price') else w['noPrice']
    basis = w['basis'] if o.get('price') else w['noPriceBasis']
    stock = {True: w['inStock'], False: w['out']}.get(o.get('in_stock'), w['noStock'])
    facts = [f'{price} ({basis})', stock, str(w['cond'].get(o.get('condition'), o.get('condition') or ''))]
    near = o.get('tier') == 'alternative' and o.get('identity') == 'near'
    unnamed = o.get('identity') == 'exact' and named_model is False
    if not near and not unnamed:
        facts.append({'exact': w['exact'], 'near': w['near']}.get(o.get('identity'), w['different']))
    # The price follows the title at once: a shop's name between them could read as a product's.
    lines = [f'{n}{_linked(_title(o), o.get("url"))}: ' + ' · '.join(one_line(f) for f in facts if f)
             + f' · {one_line(w["open"] + str(o.get("shop") or ""))}']
    more = []
    if not current or older(rec, m) or pick:
        at = ((m.get('card') or {}).get('read_at') or _stamp(m)) if pick else \
            _stamp(m) if (m.get('cards') or {}).get(oid) else rec.get('read_at') or _stamp(m)
        more.append(w['asOf'] + clock(at, now))
    if o.get('outside_directory'):
        more.append(w['unreviewed'])
    if o.get('identity_reason') and o.get('identity') != 'exact':
        more.append(w['note'] + str(o['identity_reason']))
    more += [_gap(str(g), w) for g in o.get('gaps') or [] if not (o.get('condition') == 'unknown' and g == UNKNOWN_GAP)]
    downs = [str(x) for x in o.get('downgrades') or [] if x not in INNER]
    if downs:
        more.append(w['checks'] + '; '.join(downs))
    return lines + [f'   {one_line(x)}' for x in more], _fields(oid, rec, o, group, None)


def groups(ids: list[str], offers: dict, m: dict, w: dict, newest: bool, named_model, now=None) -> tuple[list[str], list[dict]]:
    """The page's cardGroups: a heading for each group, then its cards."""
    rows = [(i, offers[i]) for i in ids if i in offers and (offers[i].get('offer') or (m.get('cards') or {}).get(i))]

    def tier(oid, rec):
        if picked(oid, m):
            return 'chosen'
        t = ((m.get('cards') or {}).get(oid) or {}).get('tier') or (m.get('tiers') or {}).get(oid) \
            or (rec.get('offer') or {}).get('tier')
        return 'best' if t == 'rejected' and rec.get('state') != 'buyer_link' else t
    lines, cards = [], []
    for t in ('chosen', 'best', 'alternative', 'buyer_listing', 'rejected'):
        mine = [(i, r) for i, r in rows if tier(i, r) == t]
        if not mine:
            continue
        lines.append(w['rejected_link'] if t == 'rejected' else w[t])
        if t == 'buyer_listing':
            lines.append(w['listing'])
        for i, r in mine:
            text, fields = card(i, r, m, w, newest, t, named_model, now)
            lines += text
            cards.append(fields)
    return lines, cards


def excluded(rows: list, offers: dict, w: dict) -> tuple[list[str], list[dict]]:
    """The page's excludedBox: what was checked and is not an option, and why."""
    lines, cards = [], []
    for x in rows:
        rec = offers.get((x or {}).get('offer')) or {}
        o = rec.get('offer')
        if not o or rec.get('state') == 'rejected':
            continue
        n = f'({rec["number"]}) ' if rec.get('number') else ''
        why = w['why'].get(x.get('why'), w['why']['other'])
        price = f'{o.get("currency") or ""} {o["price"]} · '.lstrip() if o.get('price') else ''
        lines.append(f'{n}{_linked(str(o.get("title") or ""), o.get("url"))}: {price}{why} · '
                     + one_line(w['open'] + str(o.get('shop') or '')))
        cards.append(_fields(x['offer'], rec, o, 'excluded', why))
    return ([w['excluded']] if lines else []) + lines, cards


def message_lines(m: dict, offers: dict, w: dict) -> list[str]:
    if isinstance(m.get('lines'), list):
        return [str(x) for x in m['lines']]
    ids, text = m.get('offers') or [], (m.get('text') or '').split('\n')
    if ids and m.get('kind') == 'options' and not m.get('run_id'):
        on = {str(offers[i].get('number')) for i in ids if i in offers and offers[i].get('state') == 'current'}
        text = [x for x in text if (re.match(r'(\d+)\. ', x) or [None, None])[1] not in on]
    t = '\n'.join(text).strip()
    if not t:
        return []
    return [w['unverified'], t] if m.get('run_id') and not ids and m.get('kind') == 'answer' else [t]


def suggested(state: dict, m: dict, w: dict) -> list[str]:
    """The answers the page offers as buttons under a question. The comparison's buyer never clicks them."""
    quick = m.get('quick_replies') or []
    if quick or any(x.get('offers') for x in state['messages']) or \
            not any(c.get('key') != 'condition' for c in state.get('chips') or []):
        return [str(q.get('text') or '') for q in quick]
    return [w['show']]


def bottom(state: dict, n: int) -> list[str]:
    """The line the page puts in place of the message box when the conversation can take no more messages."""
    if state.get('turn', n) != n:
        return []
    limit = (state.get('limits') or {}).get('reached')
    if not (state.get('error') or state.get('status') == 'limit' or limit):
        return []
    lang = state.get('language') if state.get('language') in words() else turn_language(state['messages'], n)
    w = words()[lang]
    return [state['error'] if state.get('error') else w['daily'] if limit == 'daily' else w['limit']]


def render(state: dict, n: int, now=None) -> dict:
    """What turn ``n`` shows when it has just ended: ``text``, ``links``, ``cards``, ``questions``, ``changes``,
    ``notices``, ``suggested`` and whether the reply itself is empty or the server's own failure."""
    offers, messages = state.get('offers') or {}, state['messages']
    lang = turn_language(messages, n)
    w = words()[lang]
    mine = [m for m in messages if m.get('turn') == n]
    said = [m for m in mine if m.get('role') == 'scout']
    listing = [m for m in messages if m.get('role') == 'scout' and m.get('offers') and m.get('turn', 0) <= n]
    latest = listing[-1] if listing else None
    changes = [str(x['text']) for m in mine for x in m.get('changes') or [] if x.get('text')] if n != 1 else []
    lines, cards, questions, notices, buttons = [], [], [], [], []
    for m in said:
        text = [plain_text(x) for x in message_lines(m, offers, w)]
        lines += text
        if m.get('kind') == 'question':
            questions.append('\n'.join(text))
            buttons += suggested(state, m, w) if m is said[-1] else []
        if m.get('kind') == 'notice':
            notices.append('\n'.join(text))
        if m.get('offers'):
            a, b = groups(m['offers'], offers, m, w, m is latest, state.get('named_model'), now)
            lines, cards = lines + a, cards + b
        if m.get('excluded'):
            a, b = excluded(m['excluded'], offers, w)
            lines, cards = lines + a, cards + b
    empty = not any(x.strip() for x in lines)
    end = bottom(state, n)
    links = list(dict.fromkeys(u for c in cards if c['status'] is None or c['group'] == 'excluded'
                               for u in [link(c['url'])] if u))
    return dict(text='' if empty else '\n'.join(changes + lines + end).strip(), links=links, cards=cards,
                questions=questions, changes=changes, notices=notices + end, suggested=buttons, language=lang,
                empty=empty, kinds=[m.get('kind') for m in said])
