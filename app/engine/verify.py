"""What code checks before a draft reaches the buyer, and how the reply is written.

The agent's draft is the ``final_answer`` call: a message, picks, pages it could not open, and an optional question.
Every pick must rest on a page opened in this turn, and every quote must be on that page. Code checks, with no model:

- the price is within 1% of a price the page states: a variant price from its structured data, or, on a page without
  structured prices, an amount written with its currency just after the product's title (``page_prices``); never a
  number from elsewhere in the page's text, such as a review. The page's own amount then replaces the draft's
  (``settle``), so it is what the budget is compared with and what the buyer sees;
- no pick is over the buyer's hard maximum, and a price in Lebanese pounds is never compared with a dollar maximum;
- "in stock" needs the page; a page that says out of stock is not a pick;
- "new" needs a quote that says new; a page or variant marked used, refurbished or open box is a pick only when
  the buyer's list allows used items;
- a seller outside the shop directory is never a recommendation: after the checks its offer is moved from the picks
  to the alternatives, labelled (``demote_outside``);
- the message itself says nothing about VAT (code writes each price's label from the page), and every dollar amount
  in it is a verified pick's price or one the buyer used.

Failures go back to the agent as a list. Prices are Decimal; an unknown amount is never zero.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
from urllib.parse import urlsplit

from app.agentic.listing import norm, quoted

TOLERANCE = Decimal('0.01')
MAX_PICKS = 3
NOT_SHOPS = ('lebtechlb.com', 'priceteq.com', 'onesouqlb.com')     # comparison sites: leads, never a shop's page
CONDITIONS = ('new', 'used', 'refurbished', 'open_box', 'not_stated')
STOCKS = ('in_stock', 'not_stated')
NEW = re.compile(r'(brand[- ]?new|\bnew\b|sealed|جديد|jdid|jdide|\bneuf\b)', re.I)
MARKED_USED = re.compile(r'(condition\W{0,4}(?:used|pre-?owned|refurb\w*|renewed|open[- ]?box|like[- ]new|grade [abc])'
                         r'|\bused (?:laptops?|phones?|tablets?|monitors?|devices?|items?)\b'
                         r'|\b(?:pre-?owned|refurbished|renewed|open[- ]?box)\b|مستعمل|مجدد)', re.I)
OUT_OF_STOCK = re.compile(r"(out of stock|sold out|unavailable|(?:\bnot|n't|\bno longer)(?: \w+)? (?:available|in stock)|"
                          r'(?:غير|مش|ليس)\s*(?:متوفر|متاح)|نفذ|نفدت|'
                          r'\b(?:mesh|mish|mich|mush)\s+(?:mawjoud|mawjud|available))', re.I)
IN_STOCK = re.compile(r'(in stock|available|متوفر|mawjoud|mawjud)', re.I)
VAT_INCLUDED = re.compile(r'(vat\s*(?:incl\w*|included)|incl\w*\.?\s*(?:of\s*)?(?:11\s*%\s*)?vat|ttc\b|'
                          r'شامل\w*\s*(?:ال)?ضريبة|السعر\s*يشمل\s*(?:ال)?ضريبة)', re.I)
VAT_WORDS = re.compile(r'\b(vat|tva|t\.v\.a)\b|ضريب|value[- ]added', re.I)
# An amount in dollars. The sign belongs to the number it touches ("$800", "450$ 2 years"). With a space on both sides it
# belongs to the number after it, unless that one counts something else or has its own sign ("450 USD 2 years"). So
# "iPhone 15 $800" is 800, never 15.
_AMOUNT = r'(\d[\d,]*(?:\.\d{1,2})?)'
_COUNTS = (r'(?:gb|tb|mb|mah|wh|w|hz|mp|kg|g|cm|mm|in|inch(?:es)?|"|years?|yrs?|months?|days?|hours?|hrs?|pcs|pieces?|'
           r'سن\w*|شهر\w*)(?!\w)')
_ITS_NUMBER = r'\s\d[\d,]*(?:\.\d{1,2})?(?!\d|\s?(?:\$|usd)|[\s\-]?' + _COUNTS + ')'
MONEY = re.compile(r'(?:\$|usd)\s?' + _AMOUNT + '|' + _AMOUNT + r'(?:(?:\$|usd)(?!\d)|\s(?:\$|usd)(?!\d|' + _ITS_NUMBER
                   + r')|\s?(?:dollars?|دولار|dolar))', re.I)
# A condition stated as a property of the product: a labelled row ("Condition: New", "الحالة: جديد") in its own data.
CONDITION_ROW = re.compile(r'(?:condition|item condition|الحالة|حالة المنتج|el 7ale|7alet)\s*[:：\-–]?\s*'
                           r'(brand[- ]?new|new|used|pre-?owned|refurbished|renewed|open[- ]?box|like[- ]new|'
                           r'جديد|مستعمل|مجدد|jdid|msta3mal|mjadad)', re.I)
# A sentence that asserts nothing: hedges and negations in the three languages.
HEDGE = re.compile(r"(\bnot\b|n't\b|\bno\b|\bnever\b|\bunconfirmed\b|\bunknown\b|\bconfirm\b|\bcheck\b|\bverify\b|"
                   r"\bwhether\b|\bif\b|غير|ما |مش |مو |تأكد|تأكّد|بتأكد|\bmesh\b|\bmish\b|\bma\b|t2akkad|et2akkad)", re.I)
WHOLE = r'(?<![\d.,])(\d+(?:,\d{3})*(?:[.,]\d+)?)(?![\d]|[.,]\d)'
UNITS = {'kg': 'kg|kilograms?', 'g': 'g\\b|grams?', 'mah': 'mah', 'wh': 'wh', 'hz': 'hz', 'gb': 'gb', 'tb': 'tb', 'mp': 'mp',
         'inch': 'inch(?:es)?|in\\b(?! stock)|"|″|′′|إنش|انش', 'w': 'w\\b|watts?', 'hour': 'hours?|hrs?|ساعة|ساعات'}
UNIT_NUMBER = re.compile(WHOLE + r'[\s\-]?(?:' + '|'.join(f'(?P<{k}>{v})' for k, v in UNITS.items()) + ')', re.I)
BARE_NUMBER = re.compile(WHOLE + r'(?![\s\-]?(?:' + '|'.join(UNITS.values()) + '))', re.I)
LINK = re.compile(r'\]\((https?://[^)\s]+)\)|(?<![(\[])(https?://[^\s)\]>]+)')
SENTENCE = re.compile(r'[^.!?؟\n]+')
SUPERLATIVE = re.compile(r'(cheapest|lowest[- ]priced|lowest price|least expensive|best price|أرخص|ارخص|arkhas|ar5as|'
                         r'arkha9)', re.I)
WHY = ('over_budget', 'other_model', 'condition_unknown', 'other')
OUTSIDE = 'outside_directory'      # set by code only (demote_outside): never offered to the model as a reason
PRICE_WINDOW = 1000                # characters after the product's title where a page without structured prices states its price
LBP_MONEY = re.compile(r'(\d[\d,]*)\s?(?:l\.?\s?b\.?\s?p\b|l\.l\.?|ل\.?ل|ليرة)|(?:lbp|l\.l\.)\s?(\d[\d,]*)', re.I)
# A seller outside the reviewed directory must show on its own page that it sells in Lebanon: the signals of the shop
# admission contract (a +961 number, a Lebanese place, or a .lb site).
LEBANESE = re.compile(r'(\+\s?961|\b00961|\b961[\s\-]?\d{1,2}[\s\-]?\d{3}|\blebanon\b|\bliban\b|لبنان|\bbeirut\b|بيروت|'
                      r'\btripoli\b|\bsaida\b|\bjounieh\b|\bzahle\b)', re.I)


def lebanese(page: 'Page') -> bool:
    host = (urlsplit(page.url).hostname or '').lower()
    return page.directory or host.endswith('.lb') or bool(LEBANESE.search(page.text))


@dataclass
class Page:
    """A page opened in this turn, as code reads it."""
    url: str
    shop: str
    directory: bool
    read_at: str
    text: str
    prices: list[tuple[Decimal, str]] = field(default_factory=list)     # (amount, currency) of each variant
    available: list[bool | None] = field(default_factory=list)
    conditions: list[str] = field(default_factory=list)
    title: str = ''
    core: str = ''      # the product's own fields (title, description, variants), without menus or footers
    shown: str | None = None      # what a visitor reads as a statement: no hidden text, questions or help blocks

    @property
    def said(self) -> str:
        return self.text if self.shown is None else self.shown


def key(url: str) -> str:
    s = urlsplit(url or '')
    return f'{(s.hostname or "").lower().removeprefix("www.")}{s.path.rstrip("/")}'


def money(value) -> Decimal | None:
    try:
        d = Decimal(str(value).replace(',', '').strip())
    except (InvalidOperation, ValueError, TypeError):
        return None
    return d if d.is_finite() and d > 0 else None


def close(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= TOLERANCE * b


def page_prices(page: Page) -> list[tuple[Decimal, str]]:
    """The prices a page states for its product. Its structured prices (the variants Scout's reader read from the
    product data) when it has any; otherwise the amounts written with a currency in the text just after the product's
    title (``PRICE_WINDOW`` characters, or the page's start when the title is not in its text). A number in a review or
    elsewhere on the page is never the product's price."""
    if page.prices:
        return list(page.prices)
    text, title = norm(page.text), norm(page.title)
    at = max(text.find(title), 0) if title else 0
    window = text[at:at + len(title) + PRICE_WINDOW]
    out = [(x, 'USD') for m in MONEY.finditer(window) if (x := money(m.group(1) or m.group(2)))]
    return out + [(x, 'LBP') for m in LBP_MONEY.finditer(window) if (x := money(m.group(1) or m.group(2)))]


def settle(draft: dict, pages: dict[str, Page]) -> dict:
    """The draft with each offer's price replaced by the page's own: the nearest amount the page states, when the draft's
    is within ``TOLERANCE`` of it. Any other price is left as it is, for ``_pick`` to refuse."""
    def own(p):
        page = pages.get(key(p['url'])) if isinstance(p, dict) and isinstance(p.get('url'), str) else None
        price, cur = (money(p.get('price')), str(p.get('currency') or '').upper()) if page else (None, '')
        near = [a for a, c in page_prices(page) if c == cur and close(price, a)] if price else []
        best = min(near, key=lambda a: abs(a - price), default=price)
        return p if best == price else dict(p, price=format(best, 'f'))
    return dict(draft, **{k: [own(p) for p in draft[k]] for k in ('picks', 'alternatives') if isinstance(draft.get(k), list)})


def demote_outside(draft: dict, pages: dict[str, Page]) -> dict:
    """A seller outside the shop directory is never the recommendation (AGENTS.md, buyer links): its checked pick
    becomes an alternative, labelled, numbered after the picks."""
    picks = draft.get('picks') or []
    outside = [p for p in picks if not pages[key(p['url'])].directory]
    if not outside:
        return draft
    return dict(draft, picks=[p for p in picks if p not in outside],
                alternatives=list(draft.get('alternatives') or []) + [dict(p, why=OUTSIDE) for p in outside])


def denied(quote: str, text: str) -> bool:
    """Whether a stock quote says the item is unavailable, or was cut out of words that do ("available" from "not
    available"): then no place where the page has the quote is free of them."""
    q, t = norm(quote), norm(text)
    if OUT_OF_STOCK.search(q):
        return True
    places = [m.start() for m in re.finditer(re.escape(q), t)]
    cut = [any(m.end() > min(at, 30) for m in OUT_OF_STOCK.finditer(t[max(0, at - 30):at + len(q)])) for at in places]
    return bool(cut) and all(cut)


def vat_included(page: Page) -> bool:
    return bool(VAT_INCLUDED.search(page.text))


def check(draft: dict, pages: dict[str, Page], lst: dict, buyer_text: str) -> tuple[list[str], list]:
    """(problems, what failed: a pick's number, or ('alt', n) for an alternative). An empty problem list means the draft may go to the buyer."""
    draft = settle(draft, pages)
    problems, failed = [], []
    picks = draft.get('picks') or []
    if not isinstance(picks, list) or not isinstance(draft.get('message'), str):
        # Nothing in such a draft was checked, so every pick and alternative counts as failed: if the third check
        # still finds it, they are dropped rather than shown unchecked.
        alts = draft.get('alternatives') if isinstance(draft.get('alternatives'), list) else []
        unchecked = list(range(1, len(picks) + 1)) if isinstance(picks, list) else []
        unchecked += [('alt', i) for i in range(1, len(alts) + 1)]
        return ['final_answer needs "message" (text) and "picks" (a list)'], unchecked
    verified_prices = []
    if len(picks) > MAX_PICKS:
        problems.append(f'at most {MAX_PICKS} picks: keep the best ones')
        failed += range(MAX_PICKS + 1, len(picks) + 1)
    for i, p in enumerate(picks[:MAX_PICKS], 1):
        mine = _pick(i, p, pages, lst)
        if mine:
            problems += mine
            failed.append(i)
        else:
            verified_prices.append(money(p.get('price')))
    alternatives = draft.get('alternatives') or []
    if not isinstance(alternatives, list):
        alternatives = []
    for i, p in enumerate(alternatives, 1):
        mine = _pick(i, p, pages, lst, alt=True)
        if mine:
            problems += mine
            failed.append(('alt', i))
        else:
            verified_prices.append(money(p.get('price')))
    ok = [p for i, p in enumerate(picks, 1) if i not in failed and isinstance(p, dict)]
    ok += [p for i, p in enumerate(alternatives, 1) if ('alt', i) not in failed and isinstance(p, dict)]
    problems += _message(draft, [v for v in verified_prices if v], ok, pages, lst, buyer_text)
    q = draft.get('question')
    if q is not None and not isinstance(q, str):
        problems.append('"question" must be text or null')
    return problems, failed


def _pick(i: int, p: dict, pages: dict[str, Page], lst: dict, alt: bool = False) -> list[str]:
    """A pick must meet the buyer's limits; an alternative is checked the same way but may sit outside them, and is
    shown labelled with ``why``, never recommended."""
    w = f'{"alternative" if alt else "pick"} {i}: '
    if alt and (not isinstance(p, dict) or p.get('why') not in WHY):
        return [w + f'an alternative needs "why", one of {WHY}']
    if not isinstance(p, dict):
        return [w + 'not an object']
    url = p.get('url') or ''
    host = (urlsplit(url).hostname or '').lower()
    if any(host.endswith(h) for h in NOT_SHOPS):
        return [w + "a comparison site's page is not a shop's page: open the shop's own product page"]
    page = pages.get(key(url))
    if page is None:
        return [w + 'its page was not opened in this turn: call open_page on it first, or list it under "unverified"']
    out = []
    if not alt and not lebanese(page):
        out.append(w + "this seller is outside our reviewed list and its page doesn't show that it sells in Lebanon "
                       '(a +961 number, a Lebanese address or a .lb site): it is not a pick; show it as an alternative '
                       '(why: other) or leave it out')
    named = set(re.findall(r'\w+', norm(f"{p.get('title') or ''} {page.title} {url}")))
    for r in lst.get('rejected') or []:
        words = re.findall(r'\w+', norm(r))
        if words and all(w in named for w in words):
            out.append(w + f'the buyer set aside {r!r}: it is not a pick unless they ask for it again')
    quotes = p.get('quotes') or []
    if not isinstance(quotes, list):
        quotes = []
    for q in quotes:
        text = q.get('text') if isinstance(q, dict) else None
        if not isinstance(text, str) or not quoted(text, page.text):
            out.append(w + f'the quote {str(text)[:80]!r} is not on the page; copy the page\'s words exactly')
    by_claim = {}
    for q in quotes:
        if isinstance(q, dict) and isinstance(q.get('text'), str) and quoted(q['text'], page.text):
            by_claim.setdefault(q.get('claim'), []).append(q['text'])
    price, cur = money(p.get('price')), str(p.get('currency') or '').upper()
    if price is None or cur not in ('USD', 'LBP'):
        out.append(w + 'give the price as a number and the currency as USD or LBP, as the page shows it')
    else:
        states = page_prices(page)
        if not any(close(price, a) for a, c in states if c == cur):
            out.append(w + f'{cur} {price} is not a price this page states for the product (within 1%). The page '
                           'states: ' + (', '.join(f'{c} {a}' for a, c in states[:6])
                                         or 'no price for the product: list it under "unverified"'))
        top = money(lst.get('max_usd'))
        if top is not None and not alt:
            if cur != 'USD':
                out.append(w + "the price is in Lebanese pounds and the buyer's maximum is in dollars: don't present "
                               'it as a match')
            elif price > top:
                out.append(w + f'USD {price} is over the buyer\'s maximum of USD {top}: it is not a pick')
    stock = p.get('stock')
    if stock not in STOCKS:
        out.append(w + f'stock must be one of {STOCKS}; an out-of-stock listing is not a pick')
    elif stock == 'in_stock' and True not in page.available and not any(
            IN_STOCK.search(t) and quoted(t, page.said) and not denied(t, page.said) for t in by_claim.get('stock', [])):
        out.append(w + '"in stock" needs the page: quote where it says so to a visitor (not hidden text, a question or a help '
                       'section), or use not_stated. The page\'s own stock: '
                   + (', '.join('in stock' if a else 'out of stock' for a in page.available if a is not None)
                      or 'not stated'))
    if page.available and all(a is False for a in page.available):
        out.append(w + 'the page says it is out of stock: it is not a pick')
    elif any(denied(t, page.text) for t in by_claim.get('stock', [])):
        out.append(w + 'your own stock quote says it is unavailable: it is not a pick')
    cond = p.get('condition')
    used_ok = lst.get('condition') == 'used_ok'
    marked = [c for c in page.conditions if c and c != 'new'] or MARKED_USED.findall(f'{page.title}\n{page.core}')
    if cond not in CONDITIONS:
        out.append(w + f'condition must be one of {CONDITIONS}')
    elif cond == 'new':
        own = [t for t in by_claim.get('condition', []) if quoted(t, page.core) and NEW.search(t)
               and len(norm(t).split()) >= 2]
        if 'new' not in page.conditions and not own:
            out.append(w + '"new" needs the product\'s own data to say so: its condition field or row, or a phrase '
                           'in its title or description such as "brand new". A badge or a word elsewhere on the page '
                           'is not its condition; otherwise use not_stated. The product\'s own data gives: '
                           + (', '.join(page.conditions) or 'no condition'))
        if marked:
            out.append(w + 'the page marks this item used, refurbished or open box: it is not new')
    elif cond in ('used', 'refurbished', 'open_box') and not used_ok and not alt:
        out.append(w + "the buyer's list is new only: a used, refurbished or open-box item is not a pick")
    elif cond == 'not_stated' and marked and not used_ok and not alt:
        out.append(w + 'the page marks this item used, refurbished or open box, and the list is new only')
    return out


def _plain(number: str) -> Decimal:
    """5,000 and 5000 are one number, and so are 1,5 and 1.50."""
    s = number.replace(',', '') if re.fullmatch(r'\d{1,3}(?:,\d{3})+(?:\.\d+)?', number) else number.replace(',', '.')
    return Decimal(s) if s.count('.') <= 1 else Decimal(-1)


def spec(m: re.Match) -> tuple[Decimal, str]:
    """(number, unit) of a ``UNIT_NUMBER`` match, whatever way the unit is written."""
    return _plain(m.group(1)), m.lastgroup


def _named(sentence: str, p: dict, pages: dict[str, Page]) -> bool:
    """Whether a sentence speaks of an offer: by its shop's name or the first words of its title."""
    page = pages.get(key(p.get('url') or ''))
    names = [norm(page.shop)] if page and page.shop else []
    names += [' '.join(norm(p.get('title') or '').split()[:3])]
    return any(n and n in norm(sentence) for n in names)


def _message(draft: dict, prices: list[Decimal], picks: list[dict], pages: dict[str, Page], lst: dict,
             buyer_text: str) -> list[str]:
    """Rules for the message text: it may only state what a checked pick or the buyer's own words support."""
    text, out = draft['message'], []
    if VAT_WORDS.search(text):
        out.append('message: say nothing about VAT; code labels each price from its page')
    # Amounts: exactly a checked pick's price, or an amount the buyer used or their list holds.
    allowed = {x.quantize(Decimal('0.01')) for x in prices}
    allowed |= {x.quantize(Decimal('0.01')) for x in (money(lst.get('max_usd')), money(lst.get('target_usd'))) if x}
    allowed |= {x.quantize(Decimal('0.01')) for m in MONEY.finditer(norm(buyer_text))
                if (x := money(m.group(1) or m.group(2)))}
    for m in MONEY.finditer(norm(text)):
        x = money(m.group(1) or m.group(2))
        if x is not None and x.quantize(Decimal('0.01')) not in allowed:
            out.append(f'message: {m.group(0)!r} is not the price of a pick you checked (or an amount the buyer '
                       'used); make that product a pick or leave the amount out')
    # Links: every product link in the message is a pick or listed as unverified.
    shown = {key(p['url']) for p in picks if isinstance(p.get('url'), str)} | {key(u['url']) for u in draft.get('unverified') or []
                                              if isinstance(u, dict) and isinstance(u.get('url'), str)}
    for m in LINK.finditer(text):
        u = (m.group(1) or m.group(2)).rstrip('.,;:*')
        if key(u) not in shown:
            out.append(f'message: the link {u[:80]} is neither a pick nor listed under "unverified"')
    # Numbers with units (weight, battery, screen, storage): only from a page opened in this turn or the buyer.
    seen = norm(' '.join(pg.text for pg in pages.values()) + ' ' + buyer_text)
    known = {spec(m) for m in UNIT_NUMBER.finditer(seen)}
    bare = {_plain(m.group(1)) for m in BARE_NUMBER.finditer(seen)}      # "8/256GB", or a table with the unit in its label
    said = norm(text)
    for m in UNIT_NUMBER.finditer(said):
        n, unit = spec(m)
        if (unit == 'g' and n in (2, 3, 4, 5)) or (m.group(0).endswith(' in') and n < 5) or (
                m.start() and said[m.start() - 1].isalpha()):
            continue                       # a "5G" phone; "the 2 in black"; a digit inside an Arabizi word ("wad7in")
        if (n, unit) not in known and n not in bare:
            out.append(f'message: {m.group(0)!r} is on no page opened in this turn; quote it from a page or leave '
                       'it out')
    # Superlatives: "cheapest" only of the lowest price among the offers checked in this answer.
    priced = [(money(p.get('price')), str(p.get('currency') or '').upper(), p) for p in picks if money(p.get('price'))]
    for sent in SENTENCE.findall(text):
        if not SUPERLATIVE.search(sent):
            continue
        for x, cur, p in priced:
            low = min((y for y, c, _ in priced if c == cur), default=x)
            if x > low and _named(sent, p, pages):
                best = next(q for y, c, q in priced if c == cur and y == low)
                out.append(f'message: {sent.strip()[:80]!r} calls {p.get("title") or p["url"]} the cheapest, but '
                           f'{best.get("title") or best["url"]} at {cur} {low} is cheaper among the offers you checked')
    # Condition words: a sentence that says new about an offer must match that offer's checked condition.
    for sent in SENTENCE.findall(text):
        if not NEW.search(sent) or HEDGE.search(sent):
            continue
        for p in picks:
            if p.get('condition') == 'new':
                continue
            if _named(sent, p, pages):
                out.append(f'message: {sent.strip()[:80]!r} says new, but that pick\'s condition is '
                           f'{p.get("condition")}; make them agree')
    return out


# ---- the reply -------------------------------------------------------------------------------------------------

WORDS = {
    'en': dict(offers='Checked on the shop pages', listed='listed price', vat='VAT included, as the page says',
               in_stock='in stock', stock_ns='stock not stated', new='new', used='used', refurbished='refurbished',
               open_box='open box', cond_ns='condition not stated', unreviewed='seller not in our reviewed list',
               unverified='Also found, not checked (the page did not open)', fallback='Here is what I could check on '
               'the shop pages.', none='I could not confirm a suitable offer on the shop pages I checked.',
               alternatives='Checked, but not a match', over_budget='over your budget', other_model='another model',
               condition_unknown='condition not confirmed', other='not an exact match',
               outside_directory='seller not in our reviewed list'),
    'ar': dict(offers='تمّ التحقق على صفحات المتاجر', listed='السعر المعروض', vat='شامل الضريبة كما تقول الصفحة',
               in_stock='متوفر', stock_ns='التوفر غير مذكور', new='جديد', used='مستعمل', refurbished='مجدّد',
               open_box='علبة مفتوحة', cond_ns='الحالة غير مذكورة', unreviewed='بائع خارج قائمتنا',
               unverified='لقيت كمان، بس ما قدرت إفتح الصفحة لأتأكد', fallback='هيدا اللي قدرت أتأكد منه على صفحات '
               'المحلات.', none='ما قدرت أتأكد من عرض مناسب بالمحلات اللي شفتها.',
               alternatives='تمّ التحقق منها بس مش مطابقة', over_budget='فوق ميزانيتك', other_model='موديل تاني',
               condition_unknown='الحالة غير مؤكدة', other='مش مطابق تماماً', outside_directory='بائع خارج قائمتنا'),
    'arabizi': dict(offers='Checked 3al safa7at el ma7allet', listed='el se3er el ma3roud', vat='ma3 el TVA metel ma '
                    'btaa2ol el safha', in_stock='mawjoud', stock_ns='el stock mesh mazkour', new='jdid', used='msta3mal',
                    refurbished='mjadad', open_box='open box', cond_ns='el 7ale mesh mazkoura',
                    unreviewed='ma7al mesh bel list taba3na', unverified='La2et kamen, bas ma 2dert efta7 el safha',
                    fallback='Hayda li 2dert et2akkad meno 3al safa7at el ma7allet.',
                    none='Ma 2dert akked 3ard mnese bel ma7allet li checkayton.',
                    alternatives='Checked, bas mesh matching', over_budget='fo2 el budget taba3ak',
                    other_model='model tene', condition_unknown='el 7ale mesh m2akkade', other='mesh nafs el talab',
                    outside_directory='ma7al mesh bel list taba3na'),
}


def render(draft: dict, pages: dict[str, Page], lang: str, list_line: str, *, message_ok: bool = True) -> tuple[str, list[str]]:
    """(reply text, links shown). Only checked picks carry facts; the rest are named with their link only."""
    t = WORDS.get(lang, WORDS['en'])
    picks = draft.get('picks') or []
    lines = [draft['message'].strip() if message_ok and draft.get('message') else (t['fallback'] if picks else t['none'])]
    links = []
    if picks:
        at = max((pages[key(p['url'])].read_at for p in picks), default='')
        lines += ['', f"{t['offers']} ({at[11:16]} UTC):"]
        for n, p in enumerate(picks, 1):
            page = pages[key(p['url'])]
            price = money(p['price'])
            label = t['vat'] if vat_included(page) else t['listed']
            facts = [f"{p['currency'].upper()} {price:.2f} ({label})",
                     t['in_stock'] if p['stock'] == 'in_stock' else t['stock_ns'],
                     t['cond_ns'] if p['condition'] == 'not_stated' else t[p['condition']], page.shop]
            if not page.directory:
                facts.append(t['unreviewed'])
            title = ' '.join(str(p.get('title') or page.title or 'product').split())[:140]
            lines.append(f"({n}) [{title}]({p['url']}): " + ' · '.join(facts))
            links.append(p['url'])
    alts = [a for a in (draft.get('alternatives') or []) if isinstance(a, dict)]
    if alts:
        lines += ['', t['alternatives'] + ':']
        for n, p in enumerate(alts, len(picks) + 1):
            page = pages[key(p['url'])]
            price = money(p['price'])
            label = t['vat'] if vat_included(page) else t['listed']
            facts = [t[p['why']], f"{p['currency'].upper()} {price:.2f} ({label})",
                     t['in_stock'] if p['stock'] == 'in_stock' else t['stock_ns'],
                     t['cond_ns'] if p['condition'] == 'not_stated' else t[p['condition']], page.shop]
            if not page.directory and p['why'] != OUTSIDE:
                facts.append(t['unreviewed'])
            title = ' '.join(str(p.get('title') or page.title or 'product').split())[:140]
            lines.append(f"({n}) [{title}]({p['url']}): " + ' · '.join(facts))
            links.append(p['url'])
    unverified = [u for u in (draft.get('unverified') or []) if isinstance(u, dict) and isinstance(u.get('url'), str)]
    if unverified:
        lines += ['', t['unverified'] + ':']
        for u in unverified[:5]:
            name = ' '.join(str(u.get('title') or u['url']).split())[:120]
            lines.append(f"- [{name}]({u['url']})" + (f" ({u['shop']})" if u.get('shop') else ''))
            links.append(u['url'])
    lines += ['', list_line]
    if isinstance(draft.get('question'), str) and draft['question'].strip():
        lines += ['', draft['question'].strip()]
    return '\n'.join(lines).strip(), list(dict.fromkeys(links))


def strip_failed(draft: dict, failed: list) -> dict:
    """The draft after the last check, without the picks and alternatives that failed it."""
    out = dict(draft)
    out['picks'] = [p for i, p in enumerate(draft.get('picks') or [], 1) if i not in failed]
    out['alternatives'] = [p for i, p in enumerate(draft.get('alternatives') or [], 1) if ('alt', i) not in failed]
    return out


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
