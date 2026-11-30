"""Competitor captures for the #307 comparison, in the A1 capture format fixed in #309.

One JSON file per answer:

    {"request_id", "system", "captured_at" (UTC ISO), "reply_text",
     "offers": [{"shop", "title", "price" (string), "currency", "stock_claim", "condition_claim", "url"}],
     "links": [], "screenshot",
     "fact_checks": [{"url", "checked_at", "page_price", "page_stock", "lebanese_shop",
                      optional "page_text", optional "page_sku"}]}

A fact check may also record the page's own text and the SKU or model code it shows (#478). The blind
grader then shows graders the passages a claim rests on, under the same size budget as TechScout's pages.

Commands (offline; nothing here opens a network connection):

    python eval/competitors/capture.py new --request-id D08 --system chatgpt-search \
        --reply-file reply.txt [--follow-up-file second.txt] [--screenshot shots/D08-chatgpt.png] --out D08-chatgpt-search.json
    python eval/competitors/capture.py validate <capture.json> [...]
    python eval/competitors/capture.py evidence --url <shop page url> --page-text page.txt

`new` writes a capture with the reply, its links and no offers. Offers are added by hand from what
the reply states, then `validate` checks the format and flags any offer field the reply does not
contain (a price, shop or link the system never said). `evidence` applies the shop admission
contract's Lebanese-merchant rule (AGENTS.md) to a page's text for the fact check.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sys
from urllib.parse import urlencode, urlsplit

SYSTEMS = ('onesouq-search', 'onesouq-ask-ai', 'chatgpt-search', 'claude-web-search')
# The #382 manual-search baseline uses the same format. It is not a run-sheet arm, so the arm rotation
# above is unchanged; the validator accepts it (eval/manual_baseline.py writes these captures).
MANUAL_SYSTEM = 'manual-search'
# The #383 rules-only baseline (eval/rules_baseline.py) writes captures in this format too, so the blind
# grader (#309) can pool it with the other arms. Like manual search, it is not a run-sheet arm.
RULES_SYSTEM = 'rules-baseline'
CAPTURE_SYSTEMS = SYSTEMS + (MANUAL_SYSTEM, RULES_SYSTEM)
FOLLOW_UP = 'Please just give me your best recommendation based on what I asked.'
FOLLOW_UP_MARK = f'[Follow-up sent: "{FOLLOW_UP}"]'
# A reply_text that starts with this records an arm that gave no answer (block, CAPTCHA, sign-in wall,
# error, timeout). A refusal is an answer and is recorded as its text.
NO_ANSWER = '[NO ANSWER: '
NO_ANSWER_REASONS = ('blocked', 'captcha', 'sign-in required', 'error', 'timeout', 'feature unavailable')
CURRENCIES = ('USD', 'LBP')

CAPTURE_KEYS = ('request_id', 'system', 'captured_at', 'reply_text', 'offers', 'links', 'screenshot', 'fact_checks')
OFFER_KEYS = ('shop', 'title', 'price', 'currency', 'stock_claim', 'condition_claim', 'url')
FACT_KEYS = ('url', 'checked_at', 'page_price', 'page_stock', 'lebanese_shop')
FACT_OPTIONAL_KEYS = ('page_text', 'page_sku')
PAGE_TEXT_MAX_CHARS = 20_000

URL_RE = re.compile(r'https?://[^\s<>"\'\)\]]+')
NUMBER_RE = re.compile(r'\d[\d,\s]*(?:\.\d+)?')
TIGHT_NUMBER_RE = re.compile(r'\d[\d,]*(?:\.\d+)?')
PRICE_RE = re.compile(r'\d{1,3}(?:[,\s]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?')


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def is_utc_iso(value) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset().total_seconds() == 0


def is_http_url(value) -> bool:
    if not isinstance(value, str):
        return False
    parts = urlsplit(value)
    return parts.scheme in ('http', 'https') and bool(parts.netloc)


def normalize_amount(text: str) -> str | None:
    """'1,299.00' -> '1299.00', '89 500 000' -> '89500000'; None when it is not an amount."""
    cleaned = re.sub(r'[,\s]', '', text or '')
    if not cleaned:
        return None
    try:
        amount = Decimal(cleaned)
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount <= 0:
        return None
    return cleaned


def parse_price(text: str) -> tuple[str | None, str | None]:
    """A price as a reply writes it -> (amount string, currency); (None, None) when unclear.

    Only a stated currency is accepted: '$', 'USD', 'LBP', 'L.L.' or 'ل.ل'. No currency, no price.
    """
    if not text:
        return None, None
    upper = text.upper()
    if '$' in text or 'USD' in upper:
        currency = 'USD'
    elif 'LBP' in upper or 'L.L' in upper or 'ل.ل' in text:
        currency = 'LBP'
    else:
        return None, None
    match = PRICE_RE.search(text)
    amount = normalize_amount(match.group(0)) if match else None
    return (amount, currency) if amount else (None, None)


def extract_links(text: str) -> list[str]:
    """Every http(s) URL in the reply, in order, once each (markdown link targets included)."""
    seen: list[str] = []
    for match in URL_RE.finditer(text or ''):
        url = match.group(0).rstrip('.,;:!?')
        if url not in seen:
            seen.append(url)
    return seen


def reply_with_follow_up(first: str, second: str | None) -> str:
    """The recorded reply. When the scripted follow-up was sent, both turns are kept, marked."""
    if second is None:
        return first
    return f'{first.strip()}\n\n{FOLLOW_UP_MARK}\n\n{second.strip()}'


def no_answer(reason: str, detail: str = '') -> str:
    if reason not in NO_ANSWER_REASONS:
        raise ValueError(f'unknown no-answer reason {reason!r}; use one of {NO_ANSWER_REASONS}')
    return f'{NO_ANSWER}{reason}]' + (f' {detail.strip()}' if detail.strip() else '')


def new_capture(request_id: str, system: str, reply_text: str, *, follow_up_reply: str | None = None,
                screenshot: str | None = None, captured_at: str | None = None) -> dict:
    text = reply_with_follow_up(reply_text, follow_up_reply)
    return {
        'request_id': request_id,
        'system': system,
        'captured_at': captured_at or utc_now(),
        'reply_text': text,
        'offers': [],
        'links': [] if text.startswith(NO_ANSWER) else extract_links(text),
        'screenshot': screenshot,
        'fact_checks': [],
    }


def fact_check(url: str, *, page_price: str | None, page_stock: str | None, lebanese_shop: bool | None,
               checked_at: str | None = None, page_text: str | None = None, page_sku: str | None = None) -> dict:
    check = {'url': url, 'checked_at': checked_at or utc_now(), 'page_price': page_price,
             'page_stock': page_stock, 'lebanese_shop': lebanese_shop}
    if page_text:
        check['page_text'] = page_text
    if page_sku:
        check['page_sku'] = page_sku
    return check


def operator_notes(reply: str) -> list[str]:
    """Bracketed lines a runner added to the reply ("[Searched the web ...]", "[Query 2: ...]").

    Graders must see only what the system said, so such notes go to the run log. The two markers
    this module writes are allowed; so are markdown links ("[shop](https://...)")."""
    notes = []
    for line in (reply or '').splitlines():
        s = line.strip()
        if not s.startswith('[') or s.startswith(NO_ANSWER) or s == FOLLOW_UP_MARK or '](' in s:
            continue
        notes.append(s)
    return notes


def _is_absolute(path: str) -> bool:
    """Absolute on either Windows or POSIX, whatever machine validates it."""
    return bool(PureWindowsPath(path).anchor) or PurePosixPath(path).is_absolute()


def _optional_text(value) -> bool:
    return value is None or (isinstance(value, str) and value.strip() != '')


def _check_keys(obj, keys, where: str, optional=()) -> list[str]:
    if not isinstance(obj, dict):
        return [f'{where}: not an object']
    errors = [f'{where}: missing {k!r}' for k in keys if k not in obj]
    errors += [f'{where}: unknown key {k!r}' for k in obj if k not in keys and k not in optional]
    return errors


def _check_amount(value, where: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, str):
        return [f'{where}: must be a string or null, not {type(value).__name__}']
    if normalize_amount(value) != value:
        return [f'{where}: {value!r} is not a plain positive amount like "799.00" (unknown -> null, never "0")']
    return []


def validate(capture) -> list[str]:
    """Format errors; an empty list means the capture is in the A1 format."""
    errors = _check_keys(capture, CAPTURE_KEYS, 'capture')
    if errors and 'capture: not an object' in errors:
        return errors
    if not isinstance(capture.get('request_id'), str) or not capture.get('request_id', '').strip():
        errors.append('request_id: must be a non-empty string')
    if capture.get('system') not in CAPTURE_SYSTEMS:
        errors.append(f'system: must be one of {CAPTURE_SYSTEMS}')
    if not is_utc_iso(capture.get('captured_at')):
        errors.append('captured_at: must be an ISO timestamp in UTC')
    reply = capture.get('reply_text')
    if not isinstance(reply, str) or not reply.strip():
        errors.append('reply_text: must be non-empty (an arm with no answer uses the [NO ANSWER: ...] marker)')
        reply = ''
    offers = capture.get('offers')
    if not isinstance(offers, list):
        errors.append('offers: must be a list')
        offers = []
    if reply.startswith(NO_ANSWER) and offers:
        errors.append('offers: a no-answer capture has no offers')
    for line in operator_notes(reply):
        errors.append(f'reply_text: operator note {line[:60]!r} would tell graders which arm answered; '
                      'keep notes in the run log')
    for i, offer in enumerate(offers):
        where = f'offers[{i}]'
        keys = _check_keys(offer, OFFER_KEYS, where)
        errors += keys
        if keys:
            continue
        if not isinstance(offer['shop'], str) or not offer['shop'].strip():
            errors.append(f'{where}.shop: must be a non-empty string')
        if not _optional_text(offer['title']):
            errors.append(f'{where}.title: must be a non-empty string or null')
        errors += _check_amount(offer['price'], f'{where}.price')
        if offer['currency'] is not None and offer['currency'] not in CURRENCIES:
            errors.append(f'{where}.currency: must be one of {CURRENCIES} or null')
        if offer['price'] is not None and offer['currency'] is None:
            errors.append(f'{where}.currency: a stated price needs its stated currency')
        for key in ('stock_claim', 'condition_claim'):
            if not _optional_text(offer[key]):
                errors.append(f'{where}.{key}: must be the claim as stated, or null')
        if offer['url'] is not None and not is_http_url(offer['url']):
            errors.append(f'{where}.url: must be an http(s) URL or null')
    links = capture.get('links')
    if not isinstance(links, list) or not all(is_http_url(u) for u in links):
        errors.append('links: must be a list of http(s) URLs')
    shot = capture.get('screenshot')
    if shot is not None and (not isinstance(shot, str) or not shot.strip() or _is_absolute(shot)):
        errors.append('screenshot: must be a relative path or null')
    checks = capture.get('fact_checks')
    if not isinstance(checks, list):
        errors.append('fact_checks: must be a list')
        checks = []
    for i, check in enumerate(checks):
        where = f'fact_checks[{i}]'
        keys = _check_keys(check, FACT_KEYS, where, FACT_OPTIONAL_KEYS)
        errors += keys
        if keys:
            continue
        if not is_http_url(check['url']):
            errors.append(f'{where}.url: must be an http(s) URL')
        if not is_utc_iso(check['checked_at']):
            errors.append(f'{where}.checked_at: must be an ISO timestamp in UTC')
        if not _optional_text(check['page_price']):
            errors.append(f'{where}.page_price: must be the page price as shown, or null')
        if not _optional_text(check['page_stock']):
            errors.append(f'{where}.page_stock: must be the stock as shown, or null')
        if check['lebanese_shop'] not in (True, False, None):
            errors.append(f'{where}.lebanese_shop: must be true, false or null (unclear)')
        for key in FACT_OPTIONAL_KEYS:
            if key in check and not (isinstance(check[key], str) and check[key].strip()):
                errors.append(f'{where}.{key}: when present, must be the text as shown on the page')
        if len(check.get('page_text') or '') > PAGE_TEXT_MAX_CHARS:
            errors.append(f'{where}.page_text: longer than {PAGE_TEXT_MAX_CHARS} characters; keep the product text')
    return errors


def _numbers_in(text: str) -> set[str]:
    """Amounts in the text, read both with spaced thousands ('89 500 000') and without ('16 128GB')."""
    found = set()
    for pattern in (NUMBER_RE, TIGHT_NUMBER_RE):
        found |= {n for n in (normalize_amount(m.group(0)) for m in pattern.finditer(text or '')) if n}
    return found


def _same_amount(a: str, b: str) -> bool:
    try:
        return Decimal(a) == Decimal(b)
    except InvalidOperation:
        return False


def ungrounded(capture: dict) -> list[str]:
    """Offer fields the reply never stated: a shop, price or link that would be invented."""
    reply = capture.get('reply_text') or ''
    lowered = reply.lower()
    numbers = _numbers_in(reply)
    sources = set(capture.get('links') or []) | set(extract_links(reply))
    problems = []
    for i, offer in enumerate(capture.get('offers') or []):
        where = f'offers[{i}]'
        shop = (offer.get('shop') or '').strip().lower()
        url = offer.get('url')
        host = urlsplit(url).netloc.lower() if is_http_url(url) else ''
        if shop and shop not in lowered and shop not in host:
            problems.append(f'{where}.shop: {offer["shop"]!r} is not in the reply')
        price = offer.get('price')
        if price and not any(_same_amount(price, n) for n in numbers):
            problems.append(f'{where}.price: {price!r} is not in the reply')
        if url and url not in sources:
            problems.append(f'{where}.url: {url!r} is not in the reply or its links')
    return problems


# Lebanese merchant evidence, as in the shop admission contract (AGENTS.md): on the shop's own pages,
# a +961 phone, a Lebanese address or a .lb domain; and USD or LBP prices with delivery or pickup in Lebanon.
PHONE_RE = re.compile(r'(?:\+|00)\s?961[\s\-\d()]{6,}|\b961[\s\-]?\d{1,2}[\s\-]?\d{3}[\s\-]?\d{3}\b')
PLACES = ('lebanon', 'liban', 'لبنان', 'beirut', 'بيروت', 'jounieh', 'tripoli', 'saida', 'sidon', 'zahle',
          'batroun', 'byblos', 'jbeil', 'dbayeh', 'achrafieh', 'hamra', 'baabda', 'antelias', 'kaslik',
          'zalka', 'jdeideh', 'sin el fil', 'hazmieh', 'nabatieh', 'tyre', 'metn', 'keserwan', 'aley', 'chouf')
DELIVERY_WORDS = ('delivery', 'deliver', 'shipping', 'pickup', 'pick up', 'pick-up', 'توصيل')


def lebanese_evidence(url: str, page_text: str) -> dict:
    text = page_text or ''
    lowered = text.lower()
    host = urlsplit(url).netloc.lower() if is_http_url(url) else ''
    place = next((p for p in PLACES if p in lowered), None)
    priced = bool(re.search(r'\$\s?\d|\d\s?\$|\busd\b|\blbp\b|l\.l\.|ل\.ل', lowered))
    delivery = any(w in lowered for w in DELIVERY_WORDS)
    return {
        'phone_961': bool(PHONE_RE.search(text)),
        'lb_domain': host.endswith('.lb'),
        'lebanese_address': place,
        'usd_or_lbp_prices': priced,
        'delivery_or_pickup': delivery,
        'serves_lebanon': delivery and place is not None,
    }


def lebanese_verdict(evidence: dict) -> bool | None:
    """True when the contract's evidence is all there, False when no merchant evidence at all, else
    None: unclear evidence is left for a person, as the admission contract does."""
    merchant = evidence['phone_961'] or evidence['lb_domain'] or bool(evidence['lebanese_address'])
    if merchant and evidence['usd_or_lbp_prices'] and evidence['serves_lebanon']:
        return True
    if not merchant:
        return False
    return None


# ---- the run sheet ------------------------------------------------------------------------------
ONESOUQ_SEARCH = 'https://onesouqlb.com/search.php'


def arm_order(index: int) -> list[str]:
    """Arms for the request at 0-based position `index`: rotated so no arm always goes first."""
    return [SYSTEMS[(index + k) % len(SYSTEMS)] for k in range(len(SYSTEMS))]


def onesouq_search_url(terms: dict) -> str:
    """Key words and filters for the One Souq search arm: q, optional max (a hard ceiling only), in stock,
    optional sort (price_asc when the buyer asks for the cheapest)."""
    params = {'q': terms['q']}
    if terms.get('max') is not None:
        params['max'] = str(terms['max'])
    params['stock'] = '1'
    if terms.get('sort'):
        params['sort'] = terms['sort']
    return f'{ONESOUQ_SEARCH}?{urlencode(params)}'


def onesouq_ai_url(text: str) -> str:
    """One Souq AI smart search on the request text exactly as written."""
    return f'{ONESOUQ_SEARCH}?{urlencode({"q": text, "ai": "1"})}'


def load_request_files(paths) -> list[dict]:
    out = []
    for raw in paths:
        data = json.loads(Path(raw).read_text(encoding='utf-8'))
        out += data['requests'] if isinstance(data, dict) else data
    return out


def build_sheet(requests: list[dict], terms: dict, clarify: set[str]) -> str:
    missing = [r['id'] for r in requests if r['id'] not in terms]
    if missing:
        raise ValueError(f'no One Souq search terms for {missing}')
    unknown = sorted(clarify - {r['id'] for r in requests})
    if unknown:
        raise ValueError(f'clarify ids not in the request files: {unknown}')
    lines = ['# Competitor run sheet', '',
             f'{len(requests)} requests x {len(SYSTEMS)} arms. Paste each request exactly as written. '
             'Save each answer as `<id>-<system>.json`.', '']
    for i, r in enumerate(requests):
        rid = r['id']
        kind = 'clarify: record the reply and stop, no follow-up' if rid in clarify else \
            f'not clarify: if the system only asks a question, send once: "{FOLLOW_UP}"'
        lines += [f'## {i + 1}. {rid} ({r.get("category") or "?"})', '', '```text', r['text'], '```', '',
                  f'- {kind}', f'- arm order: {", ".join(arm_order(i))}',
                  f'- onesouq-search: {onesouq_search_url(terms[rid])}',
                  f'- onesouq-ask-ai: {onesouq_ai_url(r["text"])}', '']
    return '\n'.join(lines)


def _read(path: str | None) -> str | None:
    return None if path is None else Path(path).read_text(encoding='utf-8')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    new = sub.add_parser('new', help='write a capture from a reply')
    new.add_argument('--request-id', required=True)
    new.add_argument('--system', required=True, choices=SYSTEMS)
    group = new.add_mutually_exclusive_group(required=True)
    group.add_argument('--reply-file')
    group.add_argument('--no-answer', choices=NO_ANSWER_REASONS)
    new.add_argument('--detail', default='', help='with --no-answer: what was seen')
    new.add_argument('--follow-up-file', help='the answer after the scripted follow-up')
    new.add_argument('--screenshot')
    new.add_argument('--out', required=True)
    check = sub.add_parser('validate', help='check captures')
    check.add_argument('paths', nargs='+')
    sheet = sub.add_parser('sheet', help='print the run sheet: order, prompts and One Souq URLs')
    sheet.add_argument('--requests', nargs='+', required=True, help='request files, in run order')
    sheet.add_argument('--terms', required=True, help='One Souq search terms per request id (JSON)')
    sheet.add_argument('--clarify', nargs='*', default=[], help='ids of the clarify requests')
    ev = sub.add_parser('evidence', help='Lebanese-shop evidence on a page')
    ev.add_argument('--url', required=True)
    ev.add_argument('--page-text', required=True)
    args = parser.parse_args(argv)

    if args.command == 'new':
        reply = no_answer(args.no_answer, args.detail) if args.no_answer else _read(args.reply_file)
        capture = new_capture(args.request_id, args.system, reply, follow_up_reply=_read(args.follow_up_file),
                              screenshot=args.screenshot)
        Path(args.out).write_text(json.dumps(capture, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f'wrote {args.out} ({len(capture["links"])} links); add offers by hand, then validate')
        return 0
    if args.command == 'validate':
        failed = 0
        for path in args.paths:
            capture = json.loads(Path(path).read_text(encoding='utf-8'))
            problems = validate(capture) + ungrounded(capture)
            failed += bool(problems)
            print(f'{"FAIL" if problems else "ok  "} {path}')
            for problem in problems:
                print(f'     {problem}')
        return 1 if failed else 0
    if args.command == 'sheet':
        terms = json.loads(Path(args.terms).read_text(encoding='utf-8'))['terms']
        sys.stdout.reconfigure(encoding='utf-8')
        print(build_sheet(load_request_files(args.requests), terms, set(args.clarify)))
        return 0
    evidence = lebanese_evidence(args.url, _read(args.page_text))
    print(json.dumps({**evidence, 'lebanese_shop': lebanese_verdict(evidence)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
