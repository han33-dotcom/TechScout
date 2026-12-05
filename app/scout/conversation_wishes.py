"""Wishes decide the order (#587 task 4.3c). Design: `docs/conversation-design.md`, revision row 12 ("Preferences
decide the order among suitable offers. Each such claim cites a page read in that run; otherwise Scout says 'not
stated'") and section 4 (Evidence).

When the buyer's list holds wishes ("lighter", "good battery", "bigger screen"), code orders the suitable cards a turn
shows: a search's options, a refine's re-checked cards and the cards an answer compares. No model is called.

- **Which wishes count.** A wish ranks only when code maps it to one spec, in English, Arabic or Arabizi: "lighter"
  (weight, lower first), "good/long battery" (battery, higher first), "bigger" or "smaller screen", "more storage",
  "more RAM". The wish's own words and the buyer's quote that set it must both state it positively as a wish about
  the device (``_mapped``): no negation, and not "light use", "RGB light", "a lighter colour", "battery health" or
  "removable battery". When unsure, it is not ranked. Several specs in one wish keep the order the buyer said them in.
  Two wishes that pull one spec both ways cancel. A wish with no mapping ("less bulky", "nice colour") keeps today's
  order and is never claimed; the reply says it could not rank by it. An explicit order ("cheapest first") wins: then
  wishes are not applied.
- **What counts as evidence.** A card meets a wish only with a figure read in this turn on its own page, read by
  ``conversation_answer.figure`` with its rules (the variant's own values, the title, or a labelled spec line of the
  description; never a package, gift or case figure, a marketing sentence, or another variant's value). A search uses the
  product data its run read (``search_pages``), bound to the card's listing and variant; a refine or an answer uses the
  page re-read in that turn.
- **Unknown stays unknown.** A card with no figure for a wish ranks after the cards that have one, and its line says
  "not stated". A battery figure of another kind (hours against mAh) is shown but not compared.
- **Order of rules.** Hard rules come first and wishes never change them: only cards that already passed the maximum,
  new-only, the rejections and the hard needs reach this module, and it only reorders them. Scout's picks (tier
  "best", the exact model) stay ahead of the alternatives (a near model, or not a pick): an alternative is often not
  the model the buyer asked for, so a wish does not lift it over one that is. Inside each group the first wish the
  buyer stated decides, then the next; equal or unknown values go to the lower price read in this turn, then to the
  order the checker gave.
- **Reply.** Code-written in the buyer's language: the wishes, then each card in the new order with its figure "as the
  shop page states" or "not stated". Only a number and its unit leave a page, so page text never reaches the reply.
  With fewer than two cards nothing is ordered and nothing is added.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re

from app.scout import conversation_answer as ca
from app.scout.agent import listing_page
from app.scout.evidence import normalize

# A wish maps to a spec only by rule (review of #587 task 4.3c, findings 4-6, 8):
# - it is stated positively: no negation anywhere in its words ("not a big screen", "battery doesn't matter",
#   "ma baddi shashe kbire", "ما بدي شاشة كبيرة", "bala"), and no other direction of the same spec ("light or heavy");
# - the phrase that maps is the spec wish itself: a weight word about the device ("lighter", "lightweight",
#   "khafif", "خفيف"), a battery word with a word of quality ("good battery", "battery tawile", "بطارية قوية"), a
#   bigger or smaller screen, more storage, more RAM. "Light use", "gaming khafif", "RGB light", "a lighter colour",
#   "battery health", "removable battery" are not;
# - when unsure, it is not ranked and not claimed.
_NEGATION = re.compile(
    r"(\b(?:not|no|nor|never|without|neither|regardless|whatever|nothing)\b|n't\b|\bdont\b|\bdoesnt\b|\bisnt\b|"
    r"\b(?:ma|mesh|mish|msh|mush|mosh|bala|bidun|bedun|la2|mano|mafi)\b|"
    r"(?<!\w)(?:ما|مش|مو|مب|لا|بلا|بدون|ليس|مافي|مابدي)(?!\w))", re.IGNORECASE)
# Wish: (spec, higher is better, the phrase, words just before it that make it something else, words just after).
_LIGHT_AFTER = (r'\s*-?\s*(?:use|usage|users?|gaming|games?|work|tasks?|editing|browsing|colou?rs?|shades?|tones?|'
                r'blue|green|grey|gray|pink|purple|gold|silver|white|beige|brown|mode|sensor|bar|bulb|show|up|on|in|'
                r'price|prices|budget|wallet|pocket|3a|3al|3ala|bel|على|عال|عل|بالسعر)\b')
_LIGHT_BEFORE = (r'(?:rgb|keyboard|key|back|led|ring|flash|night|status|screen|display|indicator|torch|lamp|tail|'
                 r'head|sun|day|ambient|desk|use|usage|esti3mal|ista3mal|isti3mal|este3mal|gaming|shoghl|sho8l|'
                 r'l3ab|استعمال|للاستعمال|الاستعمال|ألعاب|العاب|شغل|للشغل|اضاءة|إضاءة|ضو)'
                 r'(?:\s+(?:with|and|w|ma3|مع|و))?\W*$')
_BATTERY = r'(?:batter(?:y|ies)|batter[iy]e|better[iy]e|baterie|betri)'
_BATTERY_AR = r'(?:البطارية|بطارية|بطاريه|بطاريته|بطاريتها)'
_GOOD_EN = (r'(?:good|long|longer|longest|big|bigger|biggest|large|larger|strong|stronger|great|better|best|huge|'
            r'solid|decent|excellent|long[- ]lasting|all[- ]day|more)')
_GOOD_ZI = r'(?:tawile?h?|tawil|mni7a?h?|mnee7a?|2awiy+e?h?|kbire?h?|bteswa|bt3ish|bt3eesh|btdoum|btdum|btetwal|aktar|atwal|akbar|a2wa)'
_GOOD_AR = r'(?:طويلة|طويله|قوية|قويه|منيحة|منيحه|كبيرة|كبيره|بتعيش|بتطول|بتدوم|أكبر|اكبر|أطول|اطول|أقوى|اقوى|ممتازة|ممتازه)'
_WISHES = [
    ('weight', False, re.compile(
        r"(\blight[- ]?weight\b|\bweighs?\s+less\b|\b(?:low|lower|less)\s+weight\b|\blight(?:er|est)?\b(?!" + _LIGHT_AFTER
        + r")|\b(?:akhaf|a5af|khaf[iy]f\w*|5af[iy]f\w*)\b(?!" + _LIGHT_AFTER + r")|(?<!\w)(?:أخف|اخف|خفيف\w*)(?!\w)(?!"
        + _LIGHT_AFTER + r"))", re.IGNORECASE), re.compile(_LIGHT_BEFORE, re.IGNORECASE)),
    ('battery', True, re.compile(
        r"(\b" + _GOOD_EN + r"\s+(?:\w+\s+)?" + _BATTERY + r"\b|\b" + _BATTERY + r"\s+(?:life\s+)?(?:that\s+|which\s+|is\s+)?"
        r"(?:lasts?|" + _GOOD_EN + r"|" + _GOOD_ZI + r")\b|\b(?:atwal|akbar|a2wa)\s+" + _BATTERY + r"\b|"
        + _BATTERY_AR + r"\s*" + _GOOD_AR + r"|(?:أطول|اطول|أكبر|اكبر|أقوى|اقوى)\s+" + _BATTERY_AR + r"|عمر\s+"
        + _BATTERY_AR + r"\s+(?:طويل|منيح))", re.IGNORECASE), None),
    ('screen', True, re.compile(
        r"(\b(?:bigger|larger|big|large|wider|huge)\s+(?:screen|display)s?\b|\b(?:screen|display)\s+(?:is\s+)?"
        r"(?:bigger|larger)\b|\bshash[ae]\s+(?:akbar|kbire?h?|kbir)\b|\b(?:akbar|kbire?h?)\s+shash[ae]\b|"
        r"شاشة\s*(?:أكبر|اكبر|كبيرة|كبيره)|(?:أكبر|اكبر)\s+شاشة)", re.IGNORECASE), None),
    ('screen', False, re.compile(
        r"(\b(?:smaller|small|compact|tiny)\s+(?:screen|display)s?\b|\b(?:screen|display)\s+(?:is\s+)?smaller\b|"
        r"\bshash[ae]\s+(?:asghar|a9ghar|z[8g3]h?[iy]re?h?|zgh[ie]+re?h?)\b|\basghar\s+shash[ae]\b|"
        r"شاشة\s*(?:أصغر|اصغر|صغيرة|صغيره)|(?:أصغر|اصغر)\s+شاشة)", re.IGNORECASE), None),
    ('storage', True, re.compile(
        r"(\b(?:more|bigger|larger|big|large|lots of|plenty of|extra)\s+(?:storage|space|ssd)\b|"
        r"\b(?:storage|ssd)\s+(?:aktar|akbar|akthar)\b|\b(?:mesa7a|masa7a|mse7a)\s+(?:aktar|akbar|kbire?h?)\b|"
        r"تخزين\s*(?:أكتر|اكتر|أكثر|اكثر|أكبر|اكبر)|مساحة\s*(?:أكتر|اكتر|أكثر|اكثر|أكبر|اكبر))", re.IGNORECASE), None),
    ('ram', True, re.compile(
        r"(\b(?:more|bigger|extra|lots of|plenty of)\s+ram\b|\bram\s+(?:aktar|akbar|akthar)\b|"
        r"رام\s*(?:أكتر|اكتر|أكثر|اكثر|أكبر|اكبر))", re.IGNORECASE), None),
]
# Words that make a battery phrase about something else: its health, a removable or spare battery, a case, charging.
_NOT_BATTERY_WISH = re.compile(r'(health|removable|replaceable|swappable|spare|\bcase\b|percent|%|cycle|charg|7ale|صحة|'
                               r'شحن|بتنشال)', re.IGNORECASE)
# The other direction of weight in the same words ("light or heavy"): unsure, not ranked.
_HEAVY = re.compile(r'(heav|t2[ei]+l|ثقيل|تقيل)', re.IGNORECASE)
_TIER = {'best': 0, 'alternative': 1}
_BATTERY_KINDS = ('mah', 'wh', 'hours')   # which battery kind is compared when the cards mix them (most cards first)

LABELS = {
    ('weight', False): {'en': 'lighter', 'ar': 'أخف', 'arabizi': 'akhaf'},
    ('battery', True): {'en': 'longer battery', 'ar': 'بطارية أطول', 'arabizi': 'battery atwal'},
    ('screen', True): {'en': 'bigger screen', 'ar': 'شاشة أكبر', 'arabizi': 'shashe akbar'},
    ('screen', False): {'en': 'smaller screen', 'ar': 'شاشة أصغر', 'arabizi': 'shashe asghar'},
    ('storage', True): {'en': 'more storage', 'ar': 'تخزين أكتر', 'arabizi': 'storage aktar'},
    ('ram', True): {'en': 'more memory (RAM)', 'ar': 'ذاكرة (RAM) أكتر', 'arabizi': 'RAM aktar'},
}
HEAD = {'en': 'Ordered by your wishes ({wishes}), from the shop pages read just now:',
        'ar': 'رتّبتهن حسب رغباتك ({wishes})، من صفحات المحلات اللي قريتها هلق:',
        'arabizi': 'Rattabton 7asab rghbetak ({wishes}), men safhet el ma7alet li 2reeton halla2:'}
LINE = {'en': '{number}. {title} at {shop}: {facts}', 'ar': '{number}. {title} عند {shop}: {facts}',
        'arabizi': '{number}. {title} 3and {shop}: {facts}'}
STATED = {'en': '{name} {figure}, as the shop page states', 'ar': '{name} {figure}، متل ما مكتوب بصفحة المحل',
          'arabizi': '{name} {figure}, metel ma maktub 3a safhet el ma7al'}
OTHER_KIND = {'en': ' (not comparable with the others)', 'ar': ' (ما بينقارن مع الباقي)',
              'arabizi': ' (ma byen2aren ma3 el ba2i)'}
NOT_STATED = {'en': '{name} not confirmed', 'ar': '{name} مش مؤكّد', 'arabizi': '{name} mesh m2akkad'}
GROUPS = {'en': 'My picks stay ahead of the alternatives; your wishes order each group.',
          'ar': 'اختياراتي بتضل قبل البدائل، ورغباتك بترتّب كل مجموعة.',
          'arabizi': 'Ikhtiyarati btdal 2abel el bada2el, w rghbetak bterattib kell majmu3a.'}
UNRANKED = {'en': 'I can\'t rank by "{wish}": I have no figure on the shop pages to check it against.',
            'ar': 'ما فيني رتّب حسب "{wish}": ما في رقم بصفحات المحلات إقدر إفحصه فيه.',
            'arabizi': 'Ma fiye rattib 7asab "{wish}": ma fi ra2m 3a safhet el ma7alet fiye efa7so.'}


@dataclass(frozen=True)
class Wish:
    spec: str     # weight | battery | screen | storage | ram
    high: bool    # a higher figure meets it better


def _mapped(text: str) -> list[tuple[str, bool]]:
    """The (spec, higher is better) pairs ``text`` states as wishes, in the order it states them; [] when unsure."""
    text = text if isinstance(text, str) else ''
    if _NEGATION.search(text):
        return []
    found = []
    for spec, high, rx, before in _WISHES:
        for m in rx.finditer(text):
            if before is not None and before.search(text[max(0, m.start() - 30):m.start()]):
                continue
            if spec == 'battery' and _NOT_BATTERY_WISH.search(text):
                continue
            if spec == 'weight' and _HEAVY.search(text):
                continue
            found.append((m.start(), spec, high))
            break
    return [(spec, high) for _, spec, high in sorted(found)]


def wishes(brief) -> tuple[list[Wish], list[str]]:
    """The wishes code can rank by, in the order the buyer stated them, and the ones it cannot (their own words).

    The wishes are the list's preferences and its soft needs. Each maps only when its words and the buyer's quote that
    set it (when the list keeps one) both state the same spec and direction positively (``_mapped``). Several specs in
    one wish keep the order its words give them."""
    items = [(p, (brief.sources.get(f'preferences/{p}') or {}).get('quote')) for p in brief.preferences]
    items += [(r['text'], (brief.sources.get(f'requirements/{r["text"]}') or {}).get('quote'))
              for r in brief.requirements if not r.get('hard')]
    ranked, unranked = [], []
    for text, quote in items:
        if not isinstance(text, str):
            continue
        found = _mapped(text)
        if isinstance(quote, str) and quote.strip():
            said = set(_mapped(quote))
            found = [f for f in found if f in said]
        if not found:
            unranked.append(text)
        ranked += [Wish(spec, high) for spec, high in found]
    # Two wishes that pull one spec both ways ("bigger screen" and "smaller screen") cancel: neither is claimed.
    torn = {w.spec for w in ranked if Wish(w.spec, not w.high) in ranked}
    out = []
    for w in ranked:
        if w.spec not in torn and all(x.spec != w.spec for x in out):
            out.append(w)
    return out, unranked


def _comparable(spec: str, fig: str | None) -> tuple[str, Decimal] | None:
    return ca._value(spec, fig) if fig else None


def _kind(spec: str, values: list) -> str | None:
    """The unit kind compared for ``spec``: the one most cards have (battery ties: mAh, then Wh, then hours)."""
    kinds = [v[0] for v in values if v is not None]
    if not kinds:
        return None
    order = list(_BATTERY_KINDS) if spec == 'battery' else []
    return max(dict.fromkeys(kinds), key=lambda k: (kinds.count(k), -order.index(k) if k in order else 0))


def _price(o: dict) -> Decimal | None:
    if o.get('price') in (None, '') or (o.get('currency') or 'USD').upper() != 'USD':
        return None
    try:
        d = Decimal(str(o['price']))
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def order(brief, rows: list[dict], lang: str) -> tuple[list[dict], str | None]:
    """``rows`` (each ``{oid, number, title, shop, offer, page}``: a suitable card shown in this turn, its offer as
    checked in this turn and its page as read in this turn, or None) in the order the wishes give, and the reply block
    that explains it. Unchanged, with no block, when there are fewer than two cards or no wish code can rank by.

    An explicit order the buyer set ("cheapest first", ``brief.order``) wins over wishes (review of #587 4.3c,
    finding 7): the wishes are then not applied, so the turn shows the one order the search or refine gave."""
    lang = lang if lang in ('en', 'ar', 'arabizi') else 'en'
    ranked, unranked = wishes(brief)
    if len(rows) < 2 or not ranked or getattr(brief, 'order', None):
        return list(rows), None
    figs = [{w.spec: ca.figure(r.get('page'), w.spec) for w in ranked} for r in rows]
    values = [{s: _comparable(s, f) for s, f in fig.items()} for fig in figs]
    kinds = {w.spec: _kind(w.spec, [v[w.spec] for v in values]) for w in ranked}
    if all(k is None for k in kinds.values()):
        return list(rows), None   # no card states any wished figure: nothing is ordered by wishes, nothing claimed

    def key(i: int):
        k = [_TIER.get((rows[i].get('offer') or {}).get('tier'), 2)]
        for w in ranked:
            v = values[i][w.spec]
            if v is None or v[0] != kinds[w.spec]:
                k += [1, Decimal('0')]   # not stated (or not comparable): after every card that states it
            else:
                k += [0, -v[1] if w.high else v[1]]
        price = _price(rows[i].get('offer') or {})
        return k + [price is None, price if price is not None else Decimal('0'), i]

    positions = sorted(range(len(rows)), key=key)
    sep = '، ' if lang == 'ar' else ', '
    lines = [HEAD[lang].format(wishes=sep.join(LABELS[(w.spec, w.high)][lang] for w in ranked))]
    for i in positions:
        r = rows[i]
        parts = []
        for w in ranked:
            name = ca.NAMES[w.spec][lang]
            fig = figs[i][w.spec]
            if values[i][w.spec] is None:
                parts.append(NOT_STATED[lang].format(name=name))
            else:
                text = STATED[lang].format(name=name, figure=fig)
                if values[i][w.spec][0] != kinds[w.spec]:
                    text += OTHER_KIND[lang]
                parts.append(text)
        lines.append(LINE[lang].format(number=r.get('number'), title=r.get('title'), shop=r.get('shop'),
                                       facts=('؛ ' if lang == 'ar' else '; ').join(parts)))
    if len({_TIER.get((r.get('offer') or {}).get('tier'), 2) for r in rows}) > 1:
        lines.append(GROUPS[lang])
    for text in unranked:
        lines.append(UNRANKED[lang].format(wish=re.sub(r'\s+', ' ', str(text)).replace('"', "'").strip()[:60]))
    return [rows[i] for i in positions], '\n'.join(lines)


def search_pages(public: dict, offers: dict, oids: list[str]) -> dict[str, dict | None]:
    """Each card's page as the search's run read it, for ranking by wishes: the product data of the observation its
    checked offer cites, bound to the same shop, listing title and exactly one variant of the card's variant name on the
    card's listing page. None (so every figure is "not stated") when that binding is not certain, or when the offer
    came from a page without product data."""
    observed = {}
    for row in (public or {}).get('observations') or []:
        if isinstance(row, dict) and isinstance(row.get('product'), dict) and isinstance(row.get('obs'), str):
            observed[row['obs']] = row['product']
    out = {}
    for oid in oids:
        o = (offers.get(oid) or {}).get('offer') or {}
        cited = [e.get('obs') for e in o.get('evidence') or [] if isinstance(e, dict)]
        product = next((observed[c] for c in cited if c in observed), None)
        out[oid] = _bound_page(product, o) if product is not None else None
    return out


def _bound_page(product: dict, o: dict) -> dict | None:
    if product.get('shop_id') != o.get('shop_id') or not isinstance(o.get('title'), str):
        return None
    if normalize(str(product.get('title') or '')) != normalize(o['title']):
        return None
    name = normalize(o.get('variant') or '')
    matches = [v for v in product.get('variants') or [] if isinstance(v, dict)
               and normalize(str(v.get('title') or '')) == name]
    if len(matches) != 1:
        return None
    v = matches[0]
    page = listing_page(o.get('url'))
    if page is None or listing_page(v.get('url') or product.get('url')) != page:
        return None
    options = v.get('options') if isinstance(v.get('options'), dict) else {}
    siblings = [dict(title=str(x.get('title') or '')[:200],
                     options={str(k)[:80]: str(y)[:200] for k, y in list((x.get('options') or {}).items())[:8]}
                     if isinstance(x.get('options'), dict) else {})
                for x in (product.get('variants') or [])[:40] if isinstance(x, dict)]
    return dict(title=str(product.get('title') or '')[:300], variant=str(v.get('title') or '')[:200],
                options=[str(x)[:200] for x in list(options.values())[:8]],
                named_options={str(k)[:80]: str(x)[:200] for k, x in list(options.items())[:8]},
                variants=siblings, description=str(product.get('description') or '')[:4000], condition_quote=None)
