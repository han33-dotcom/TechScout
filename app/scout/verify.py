"""Deterministic checks on the agent's proposed offers (the buyer contract lives here).

The agent proposes; this module decides what the buyer is told is true.

* Price, currency and stock always come from the shop's own structured data in a product
  observation made in this run, never from the model. A page without structured data needs
  a price quote that occurs in the captured page. Stock is not confirmed when page text read in
  the run contradicts a structured "in stock" ("Check for availability", "Sold out", #474).
* An open-box, used or refurbished statement in the listing's own title, variant or description
  overrides a structured "new" (#473).
* Every quote the agent cites must occur in the observation it names. A missing quote turns
  the claim into an "unknown" gap; it never passes.
* Code can only downgrade identity (numeric storage/RAM/size conflicts, Pro vs Pro Max and
  similar tier words, used or refurbished markers). It never upgrades a model judgement.
* Money is Decimal. A delivery total needs a published fee quoted from the same shop.
  Unknown charges stay unknown, never zero. VAT is reported as a gap unless the shop states it.
* A seller outside the shop directory (a buyer's link admitted through ``extra_hosts``, #368) is never the
  recommendation (#438): its offer is flagged ``outside_directory``, goes to its own tier ``buyer_listing``
  (or ``rejected``), is never complete and is ranked after every directory offer.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.scout.evidence import Evidence, Observation, contains_quote, normalize
from app.scout.language import detect


# ---- what the agent submits -----------------------------------------------------------------
class _M(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Requirement(_M):
    requirement: str = Field(max_length=200)
    status: Literal['met', 'unmet', 'unknown']
    evidence_obs: str | None = Field(max_length=8)
    quote: str | None = Field(max_length=300)


class OfferClaim(_M):
    obs: str = Field(max_length=8)
    variant_id: str = Field(max_length=80)
    identity: Literal['exact', 'near', 'different']
    identity_reason: str = Field(max_length=300)
    condition: Literal['new', 'used', 'refurbished', 'open_box', 'unknown']
    condition_quote: str | None = Field(max_length=200)
    condition_obs: str | None = Field(max_length=8)
    requirements: list[Requirement] = Field(max_length=8)
    delivery_obs: str | None = Field(max_length=8)
    delivery_quote: str | None = Field(max_length=300)
    delivery_fee_usd: str | None = Field(max_length=12)
    free_delivery_over_usd: str | None = Field(max_length=12)
    vat_quote: str | None = Field(max_length=200)
    price_quote: str | None = Field(max_length=200)


class Final(_M):
    status: Literal['offers', 'no_match', 'clarify', 'impossible']
    request_kind: Literal['exact', 'needs', 'link']
    message: str = Field(max_length=2000)
    offers: list[OfferClaim] = Field(max_length=8)
    question: str | None = Field(max_length=300)
    budget_max_usd: str | None = Field(max_length=12)


# ---- what the buyer sees -------------------------------------------------------------------
# The tier of an offer from a seller outside the shop directory that would otherwise be shown (#438).
BUYER_LISTING = 'buyer_listing'
OUTSIDE_SELLER_BASIS = ("the buyer's listing from a seller TechScout has not reviewed: outside the directory, "
                        'Lebanese location not established')
OUTSIDE_SELLER_DOWNGRADE = "seller outside the shop directory: shown as the buyer's listing, never as the recommendation"
TIER_ORDER = {'best': 0, 'alternative': 1, 'unavailable': 2, BUYER_LISTING: 3, 'rejected': 4}


@dataclass
class CheckedOffer:
    tier: str                       # best | alternative | unavailable | buyer_listing | rejected
    shop: str
    shop_id: str
    title: str
    variant: str
    url: str
    price: Decimal | None
    currency: str | None
    in_stock: bool | None
    condition: str                  # new (evidenced) | used | refurbished | open_box | unknown
    identity: str
    identity_reason: str
    delivery_fee: Decimal | None = None
    total: Decimal | None = None
    total_basis: str | None = None
    complete: bool = False          # verified output under buyer contract v2: exact product, in stock, price read
                                    # in this run, every requirement proven; condition new, or not stated (then a
                                    # gap says so), or used/refurbished/open box when the buyer opted in
    gaps: list[str] = field(default_factory=list)
    requirements: list[dict] = field(default_factory=list)
    evidence: list[dict] = field(default_factory=list)
    seller_basis: str = ''
    downgrades: list[str] = field(default_factory=list)
    outside_directory: bool = False  # the buyer's listing from a seller outside the reviewed shop directory (#438):
                                     # tier buyer_listing or rejected, never complete, never the recommendation

    def public(self) -> dict:
        d = asdict(self)
        for k in ('price', 'delivery_fee', 'total'):
            d[k] = None if d[k] is None else format(d[k], 'f')
        return d


USED = re.compile(r'\b(used|pre-?owned|refurb\w*|renewed|open[- ]?box|second[- ]?hand|like[- ]new|grade [abc]|'
                  r'cpo|ex[- ]?demo|demo unit|activated|مستعمل)\b', re.IGNORECASE)
NEW = re.compile(r'(brand[- ]new|\bnew\b|sealed|newcondition|جديد)', re.IGNORECASE)
NOT_NEW = ('used', 'refurbished', 'open_box')
# Condition wording in a listing's description (#473). Narrower than USED: a description says "can be used
# for gaming" or "voice-activated", so a bare "used", "activated" or "grade A" there is not a condition.
DESCRIBED_NOT_NEW = re.compile(r'(\bopen[- ]?box\b|\bpre-?owned\b|\brefurb\w*|\brenewed\b|\bsecond[- ]?hand\b|'
                               r'\blike[- ]new\b|\bex[- ]?demo\b|\bdemo unit\b|مستعمل|\bopened box\b|'
                               r'\b(?:slightly|lightly|barely|gently)\s+used\b|\bused\s+(?:condition|item|unit|device)\b|'
                               r'\bcondition\s*[:=-]?\s*used\b)', re.IGNORECASE)
# "Not refurbished", "no open box", "non-refurbished": a denial in the same sentence, a few words before.
CONDITION_DENIAL = re.compile(r"(\bnot\b|\bno\b|\bnever\b|\bnon\b|\bwithout\b|n't\b|\bnor\b|غير|ليس)[^.!?\n]{0,20}$",
                              re.IGNORECASE)


ASKS_NEW = re.compile(NEW.pattern + r'|\bjdide?\b', re.IGNORECASE)


def stated_new_first(offers: list, request: dict) -> list:
    """The same offers, with the picks whose page says "new" ahead of the picks whose page does not say, for a buyer
    whose own words ask for new (#665: "new laptop ..." showed a cheaper laptop of unstated condition as card 1, above
    the one marked new that the reply recommended). Only the order among the directory shops' "best" offers changes,
    and only by that one fact: which offers are picks, and every other offer's place, stay as the checker and
    ``picks.limit_picks`` left them, and within each group the price order stays. Nothing changes when the buyer
    accepts used items, or did not say "new" (the list of a later conversation turn holds no such word)."""
    terms = buyer_terms(request)
    if terms.used_ok or not ASKS_NEW.search(terms.text or ''):
        return offers

    def pick(o) -> bool:
        return o.tier == 'best' and not o.outside_directory
    ordered = iter(sorted((o for o in offers if pick(o)), key=lambda o: o.condition != 'new'))   # stable
    return [next(ordered) if pick(o) else o for o in offers]


def condition_word(marker: str) -> str:
    """The card condition a not-new marker states: open box, refurbished (also "renewed"), else used."""
    m = marker.lower()
    if re.search(r'open(?:ed)?[- ]?box', m):
        return 'open_box'
    return 'refurbished' if ('refurb' in m or 'renewed' in m) else 'used'


def described_not_new(product) -> re.Match | None:
    """A not-new condition stated in the product's own description ("Brand New Open Box"), which overrides a
    structured NewCondition (#473). Denied mentions ("not refurbished") do not count, and neither does a
    description shared by variants that differ in condition (it may describe a sibling)."""
    if product is None or not product.description:
        return None
    if len(product.variants) > 1 and any(USED.search(' '.join([v.title, *v.options.values(), v.condition or '']))
                                         for v in product.variants):
        return None
    return not_new_in(product.description)


def not_new_in(text: str, pattern: re.Pattern = DESCRIBED_NOT_NEW) -> re.Match | None:
    """The first not-new condition ``pattern`` finds in ``text`` that is not denied a few words before it."""
    for m in pattern.finditer(text or ''):
        if not CONDITION_DENIAL.search(text[max(0, m.start() - 40):m.start()]):
            return m
    return None


# A condition row in the page's own text ("Condition Used with 0 Scratch", "Condition: Refurbished"). Narrower
# than DESCRIBED_NOT_NEW: a whole page also holds menus and other products ("Refurbished Phones" in the header),
# so only the word "condition" (الحالة) followed by the not-new word counts (#610 C11).
PAGE_NOT_NEW = re.compile(r'(?:\bcondition|الحالة|حالة\s+المنتج)\s*[:=-]?\s*'
                          r'(\bused\b|\bpre-?owned\b|\brefurb\w*|\brenewed\b|\bopen(?:ed)?[- ]?box\b|'
                          r'\bsecond[- ]?hand\b|\blike[- ]new\b|مستعمل\w*)', re.IGNORECASE)
# The shop's own category for the product ("Laptops > Used Laptops"). A category is the shop's filing, not
# marketing, but not "activated", "grade" or "cpo", which name other things there.
CATEGORY_NOT_NEW = re.compile(r'(\bused\b|\bpre-?owned\b|\brefurb\w*|\brenewed\b|\bopen(?:ed)?[- ]?box\b|'
                              r'\bsecond[- ]?hand\b|مستعمل\w*)', re.IGNORECASE)


def page_not_new(page_specs: str) -> re.Match | None:
    """A not-new condition row in the product page's own text read in this run (single-variant pages only, as
    ``page_specs`` already is). The match's group 1 is the condition word."""
    return not_new_in(page_specs, PAGE_NOT_NEW)


def category_not_new(product) -> re.Match | None:
    """A not-new word in the shop's own category for the product ("Used Laptops"), when every variant shares it:
    a product whose variants differ in condition is decided by each variant's own options."""
    if product is None or not getattr(product, 'product_type', None):
        return None
    if len(product.variants) > 1 and any(USED.search(' '.join([v.title, *v.options.values(), v.condition or '']))
                                         for v in product.variants):
        return None
    return not_new_in(product.product_type, CATEGORY_NOT_NEW)


# Wording that states the item's condition. A bare "new" is too often marketing ("the new MacBook Air").
NEW_CONDITION = re.compile(r'(brand[- ]new|factory[- ]sealed|\bsealed\b|\bunopened\b|never (?:been )?used|'
                           r'new in (?:the )?box|\bb?nib\b|100\s?% new|condition\s*[:=-]?\s*(?:brand[- ])?new|'
                           r'new condition|newcondition|جديد\s*(?:بالكرتونة|مختوم|بالعلبة)|حالة جديدة)', re.IGNORECASE)
# Phrases where "new" describes the model or the shop's range, not this item's condition.
NEW_MARKETING = re.compile(r"(all[- ]new|\bthe new\b|\bnewest\b|what'?s new|\bnew\s+(?:arrivals?|collections?|designs?|"
                           r"models?|generations?|looks?|releases?|launch(?:es)?|features?|chips?|versions?|colou?rs?|"
                           r"era|standards?|products?|items?|stock)\b)", re.IGNORECASE)


# A bracketed condition tag, "(New)" or "[Brand New]", the way shops write "(Used)" or "(Open Box)" (#608).
NEW_TAG = re.compile(r'^\s*[(\[]\s*(?:brand[- ])?new\s*[)\]]\s*$', re.IGNORECASE)
TITLE_NEW_TAG = re.compile(r'[(\[]\s*(?:brand[- ])?new\s*[)\]]\s*$', re.IGNORECASE)
# A part named just before the tag: "Battery (New)" says the battery is new, not the item.
PART_BEFORE = re.compile(r'\b(?:battery|batteries|charger|cable|adapter|screen|display|case|cover|housing|keyboard|'
                         r'ssd|hdd|ram|memory|parts?|strap|band|tips?)\s*$', re.IGNORECASE)


def title_new_tag(title: str | None) -> bool:
    """The listing title ends with a "(New)" tag that is neither denied ("not (New)") nor said of a part
    ("Battery (New)"). Only the title's end counts: never a tag inside a description (#608 review)."""
    m = TITLE_NEW_TAG.search(title or '')
    if not m:
        return False
    before = (title or '')[:m.start()]
    return not CONDITION_DENIAL.search(before) and not PART_BEFORE.search(before)


def says_new(quote: str | None, own_values=(), title: str | None = None) -> bool:
    """True when a quote states that the item is new: condition wording such as "Brand New", "sealed" or
    "Condition: New", never marketing ("all-new", "the new MacBook Air", "new arrivals"). A bare "New"
    counts only as one of the listing's own option or condition values. A bracketed "(New)" tag counts only as
    such a value or at the end of the listing's own ``title`` (``title_new_tag``), never from a description."""
    if not quote or USED.search(quote) or NEW_MARKETING.search(quote):
        return False
    if NEW_TAG.match(quote):
        inner = normalize(re.sub(r'[()\[\]]', ' ', quote))
        values = {normalize(re.sub(r'[()\[\]]', ' ', v)) for v in own_values if v}
        return inner in values or title_new_tag(title)
    if NEW_CONDITION.search(quote):
        return True
    q = normalize(quote)
    return q in ('new', 'جديد') and q in {normalize(v) for v in own_values if v}
# The buyer's own words that mention a condition other than new, in English, Arabic and Arabizi.
USED_WANTED = re.compile(r'(\bused\b|pre-?owned|refurb\w*|renewed|open[- ]?box|second[- ]?hand|مستعمل\w*|'
                         r'm[ou]sta3mal\w*|mesta3mal\w*|\boccasion\b)', re.IGNORECASE)
# A refusal a few words before the mention, in the same sentence: English, Arabizi ("ma baddi", "bala",
# "mesh") and Arabic ("ما بدي", "بلا"). Whole words only, so "صغير" (small) is not "غير" (#581).
USED_REFUSED = re.compile(r"(\bno\b|\bnot\b|\bnon\b|\bnever\b|n't|\bwithout\b|\bavoid\b|\bexcept\b|\bexclude\w*|"
                          r"\bma\b|\bmish\b|\bmesh\b|\bmsh\b|\bbala\b|\bbi?doun\b|\bbi?dun\b|\bla2\b|"
                          r"\b(?:ما|لا|بلا|مش|مو|بدون|غير|ليس)\b).{0,24}$", re.IGNORECASE)
_PROBLEM = r'm[aeiu]?(?:sh|ch)k[aeiu]?l[aeiu]?h?'   # Arabizi "meshkle", "mechkle", "mushkle"
# Negative words that accept: "no problem with used", "I don't mind refurbished", "ma fi mechkle".
USED_FINE = re.compile(r"\bno\s+(?:problem|issue|worries)\b|\bnot\s+an?\s+(?:problem|issue)\b|"
                       r"n't\s+(?:be\s+)?an?\s+(?:problem|issue)\b|n't\s+mind\b|\bnot\s+mind\b|n't\s+matter\b|"
                       r"\bnot\s+matter\b|n't\s+care\b|\bnot\s+against\b|"
                       rf"\b(?:ma|mesh|mish|msh)\s+(?:(?:fi|fih|3ande|3andi|3indi)\s+)?{_PROBLEM}\b|"
                       rf"\bmafi\s+{_PROBLEM}\b|\b(?:ma|mesh|mish|msh)\s+(?:bt?e?fre2|far2a|fer2a)\b|"
                       r"(?:\bما\s+(?:في|فيه|فيها|عندي)\s+|\bمش\s+|\bلا\s+)مشكل\w*|\bما\s+بتفرق\w*|\bمش\s+فارق\w*",
                       re.IGNORECASE)
# Acceptance right after the mention: "used is fine", "refurbished works", "mosta3mal 3ade".
FINE_AFTER = re.compile(r"^[\s,:-]{0,3}(?:(?:is|are|'s|would|will|be|also|too|totally|perfectly)\s+){0,3}"
                        r"(?:fine|ok|okay|good|acceptable|accepted|allowed|alright|works?|welcome|3ade|3adi|"
                        r"maashi|mashi|عادي|ماشي|مقبول\w*)(?!\w)", re.IGNORECASE)
# Refusal right after the mention: "used is not ok", "used isn't fine", "mosta3mal la2", "مستعمل لا".
REFUSED_AFTER = re.compile(r"^\s*(?:(?:is|are|would\s+be|'s)\s+(?:not|never)\b|(?:is|are|would|wo)n't\b|"
                           r"(?:not|never)\s+(?:ok|okay|fine|acceptable)\b|la2\b|(?:mesh|mish|msh)\b|"
                           r"(?:لا|مش|مو)(?!\w))", re.IGNORECASE)
# "I have a used laptop", "my used phone", "3ande laptop mosta3mal": what the buyer owns, not what they accept.
OWNED_BEFORE = re.compile(r"(?:\b(?:i|we)\s+(?:already\s+)?(?:have|own|had|got|bought)|\bi've\s+got|\bmy|\bour|"
                          r"\b(?:3ande|3andi|3indi|ma3e|ma3i)|\b(?:عندي|معي))\s+"
                          r"(?:(?:an?|the|this|that|one|some|another|old|current)\s+){0,2}(?:\w+\s+)?$",
                          re.IGNORECASE)
# "used" as a verb: "used for editing", "I used to have", "I've always used Macs", "will be used daily".
VERB_BEFORE = re.compile(r"\b(?:i|we|they|you|he|she|i've|we've|you've|i'd|be|been|being|get|got|gets|getting)\s+"
                         r"(?:(?:always|mostly|mainly|only|never|already|just|usually|previously)\s+)?$", re.IGNORECASE)
VERB_AFTER = re.compile(r"^\s+(?:to|for|as|daily|mostly|mainly|primarily|heavily|every\s+day)\b", re.IGNORECASE)
# The buyer closes the opt-in: "only new", "new only", "must be new", "bas jdid", "جديد فقط".
NEW_ONLY = re.compile(r"\b(?:only|just|strictly)\s+(?:brand[- ]?)?new\b|"
                      r"\b(?:brand[- ]?)?new\s+(?:(?:ones?|items?|condition)\s+)?only\b|"
                      r"\b(?:must|has\s+to|have\s+to|needs?\s+to|should)\s+be\s+(?:brand[- ]?)?new\b|"
                      r"\bnothing\s+but\s+new\b|\bbass?\s+(?:shi\s+)?jd(?:i|ee)de?\b|\bjd(?:i|ee)de?\s+(?:bass?|fa2at|faqat)\b|"
                      r"\bبس\s+جديد\w*|\bجديد\w*\s+(?:بس|فقط)(?!\w)|\bفقط\s+جديد\w*", re.IGNORECASE)
# A clause ends at a line break, ! ? ؟ ; or a full stop followed by a space ("$999.99" does not end one).
CLAUSE_END = re.compile(r'[!?؟;\n]|\.(?=\s|$)')
QUESTION_START = re.compile(r'^\s*(?:is|are|was|were|does|did|hal|هل)\b', re.IGNORECASE)
CLAUSE_BREAK = re.compile(r'[,،]|\bbut\b|\blaken\b|\bbass?\b|(?:لكن|بس)(?!\w)', re.IGNORECASE)


def _clause(text: str, pos: int) -> tuple[int, int]:
    """Start and end of the clause around ``pos``; the end is the index of the closing mark (or len)."""
    start = 0
    for m in CLAUSE_END.finditer(text, 0, pos):
        start = m.end()
    after = CLAUSE_END.search(text, pos)
    return start, after.start() if after else len(text)


def _used_mention(before: str, after: str, word: str) -> bool | None:
    """True if this mention accepts a not-new item, False if it refuses one, None if it says neither."""
    if word.lower() == 'used' and (VERB_AFTER.match(after) or VERB_BEFORE.search(before)):
        return None
    # "no problem" is not a refusal: blank it out (same length, so positions still line up).
    blanked = USED_FINE.sub(lambda f: '§' * len(f.group()), before)
    if OWNED_BEFORE.search(blanked):
        return None
    fine_after = bool(FINE_AFTER.match(after) or USED_FINE.match(after.lstrip(' ,:-')))
    refusal = USED_REFUSED.search(blanked)
    if refusal:
        # The nearer word decides: "not new, no problem with used" accepts.
        if any(f.start() > refusal.start() for f in USED_FINE.finditer(before)):
            return True
        # "not used, refurbished is fine": the refusal belongs to an earlier item.
        if fine_after and CLAUSE_BREAK.search(blanked, refusal.end(1)):
            return True
        return False
    return False if REFUSED_AFTER.match(after) and not fine_after else True


def accepts_used(request_text: str) -> bool:
    """True when the buyer says a used, refurbished or open-box item is acceptable.

    New is the default. Mentions are read in order and the latest one that says something wins, so a
    later "no, only new" withdraws an earlier "used is fine" (the request is the buyer's turns, one per
    line). A refusal ("not used", "ma baddi mosta3mal", "بلا مستعمل"), a question ("is the second one
    used?"), something the buyer owns ("I have a used laptop") and "used" as a verb ("used for editing")
    never open it (#581)."""
    return used_said(request_text) is True


def used_said(text: str | None) -> bool | None:
    """The latest thing the text says about a not-new condition: True accepts, False refuses or asks for new
    only, None says nothing (no mention, or only questions, ownership and the verb). See ``accepts_used``."""
    text = text or ''
    marks = sorted([(m.start(), 'used', m) for m in USED_WANTED.finditer(text)] +
                   [(m.start(), 'new', m) for m in NEW_ONLY.finditer(text)], key=lambda x: x[0])
    said = None
    for _, kind, m in marks:
        start, end = _clause(text, m.start())
        if (end < len(text) and text[end] in '?؟') or QUESTION_START.match(text[start:]):
            continue   # a question about condition is not an answer to it
        if kind == 'new':
            said = False
            continue
        verdict = _used_mention(text[start:m.start()], text[m.end():end], m.group())
        if verdict is not None:
            said = verdict
    return said
DEADLINE = re.compile(r'\b(by|before|within|tomorrow|today|tonight|deadline|same[- ]day|next[- ]day|'
                      r'monday|tuesday|wednesday|thursday|friday|saturday|sunday|\d+\s?(?:days?|hours?))\b',
                      re.IGNORECASE)
VAT_WORD = re.compile(r'(\bvat\b|\btax(?:es)?\b|\btva\b|ضريبة)', re.IGNORECASE)
VAT_INCLUDED = re.compile(r"(includ\w*|inclusive|\bttc\b|no vat|not charg\w*|don.?t charge|do not charge|exempt|"
                          r"free of (?:vat|tax))", re.IGNORECASE)
VAT_EXCLUDED = re.compile(r'(exclud\w*|not included|\+\s?vat|plus vat|added at checkout|calculated at checkout|'
                          r'will be added)', re.IGNORECASE)
THRESHOLD_WORD = r'(?:over|above|exceed\w*|more than|at least|from|starting(?: at| from)?|orders? of|minimum(?: order)?(?: of)?)'
# A minimum-order condition: a threshold word right before an amount, or "orders of", "minimum", "or more".
# ("all over Lebanon" is not a condition.)
CONDITIONAL_FREE = re.compile(r'\b(?:' + THRESHOLD_WORD + r'\s*(?:usd|us\$|\$)?\s?\d|orders? of|minimum|or more)',
                              re.IGNORECASE)
# Free delivery that depends on something the verifier cannot check for this buyer and order.
FREE_QUALIFIER = re.compile(r'\b(may|might|first order|promo\w*|campaigns?|selected|specific|eligible|spend|reach|'
                            r'coupons?|codes?|members?|students?|if|when|some|certain)\b', re.IGNORECASE)
NATIONWIDE = re.compile(r'(all (?:of )?lebanon|anywhere|nationwide|all (?:areas|regions)|all over lebanon|'
                        r'across lebanon|flat|all lebanese|any region|everywhere)', re.IGNORECASE)
TIER_WORDS = ('max', 'plus', 'ultra', 'mini', 'lite', 'pro', 'fe', 'air', 'slim', 'edge')
GB = re.compile(r'(\d{1,4})\s?(gb|tb)\b', re.IGNORECASE)
INCH = re.compile(r'(\d{2}(?:\.\d)?)\s?(?:-?\s?inch|in\b|"|”|\'\')', re.IGNORECASE)
MONEY_IN = re.compile(r'(\d[\d,]*(?:\.\d+)?)')
_NUM = r'(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)'
_USD_BEFORE = re.compile(r'(?:US\$|\$|\bUSD)\s?' + _NUM, re.IGNORECASE)
_USD_AFTER = re.compile(_NUM + r'\s?(?:\$|USD\b|US\s?dollars?\b|dollars?\b)', re.IGNORECASE)
_LBP_BEFORE = re.compile(r'(?:\bLBP|\bL\.L\.?|ل\.ل\.?)\s?' + _NUM, re.IGNORECASE)
_LBP_AFTER = re.compile(_NUM + r'\s?(?:LBP\b|L\.L\.?|ل\.ل\.?|lira\b|ليرة)', re.IGNORECASE)
BUDGET_WORDS = re.compile(r'\b(?:at most|no more than|max(?:imum)?|under|below|up to|budget(?: of| is)?|less than|'
                          r'not (?:more|over) than|cap(?:ped)? at)\b', re.IGNORECASE)
UNIT_AFTER = re.compile(r'^\s?(?:gb|tb|mb|inch|in\b|"|hz|kg|g\b|days?|hours?|hrs?|years?|months?|weeks?|mah|w\b|'
                        r'mm|cm|ms|nits|%)', re.IGNORECASE)


def currency_amounts(text: str) -> list[tuple[Decimal, str, int, int]]:
    """Amounts written next to a currency marker: (amount, 'USD'|'LBP', start, end). Bare numbers never count."""
    found = []
    for rx, cur in ((_USD_BEFORE, 'USD'), (_USD_AFTER, 'USD'), (_LBP_BEFORE, 'LBP'), (_LBP_AFTER, 'LBP')):
        for m in rx.finditer(text or ''):
            amount = dec(m.group(1))
            if amount is not None and not any(a == amount and abs(st - m.start()) < 3 for a, _, st, _ in found):
                found.append((amount, cur, m.start(), m.end()))
    return sorted(found, key=lambda x: x[2])


def dec(value) -> Decimal | None:
    if value in (None, ''):
        return None
    try:
        d = Decimal(str(value).replace(',', '').replace('$', '').strip())
    except (InvalidOperation, ValueError):
        return None
    if not d.is_finite() or d < 0 or d >= Decimal('1e15'):
        return None   # NaN, infinity or not a believable price (NaN is checked first: comparing it raises)
    return d.quantize(Decimal('0.01'))


# The left number must not end a model name: "S24+ 256GB" is a Galaxy S24+, not 24 GB of RAM.
PAIR_GB = re.compile(r'(?<![a-z0-9])(\d{1,3})\s?(?:gb)?\s?[/+]\s?(\d{2,4})\s?(gb|tb)\b', re.IGNORECASE)


def storage_values(text: str) -> set[int]:
    """Every GB/TB figure, including both halves of "8/256gb" or "12GB+256GB" (RAM / storage)."""
    out = set()
    for n, unit in GB.findall(text or ''):
        out.add(int(n) * (1024 if unit.lower() == 'tb' else 1))
    for a, b, unit in PAIR_GB.findall(text or ''):
        out.add(int(a))
        out.add(int(b) * (1024 if unit.lower() == 'tb' else 1))
    return out


def tier_words(text: str) -> set[str]:
    text = PAIR_GB.sub(' ', text or '')                     # "8+256GB" is memory and storage
    text = re.sub(r'(?<=[A-Za-z0-9])\+', ' plus ', text)    # "Pro+", "S24+", "FE+" name the plus model
    words = set()
    for m in re.finditer(r'[A-Za-z]+', text):
        word = m.group().lower()
        if word in TIER_WORDS and (word != 'max' or max_is_tier(text, m.start(), m.end())):
            words.add(word)
    return words


# Words after which "max" is a budget or a plain adjective, not a model name ("my max", "budget max").
NOT_A_MODEL_WORD = {
    'a', 'an', 'the', 'my', 'our', 'your', 'his', 'her', 'their', 'at', 'is', 'are', 'be', 'was', 'and', 'or',
    'but', 'with', 'without', 'to', 'for', 'of', 'up', 'on', 'in', 'as', 'by', 'than', 'that', 'this', 'it',
    'its', 'me', 'i', 'we', 'you', 'so', 'just', 'only', 'not', 'no', 'also', 'absolute', 'around', 'about',
    'approx', 'approximately', 'budget', 'price', 'prices', 'priced', 'cost', 'costs', 'spend', 'pay', 'paying',
    'total', 'usd', 'dollar', 'dollars', 'lbp', 'lira', 'should', 'would', 'will', 'can', 'could', 'must',
    'go', 'going', 'per', 'each', 'ma', 'w', 'aw', 'ya3ne', 'yaane', 'tops', 'limit',
}


def max_is_tier(text: str, start: int, end: int) -> bool:
    """Whether the "max" at text[start:end] names a model tier ("Pro Max", "AirPods Max", "iPhone 16 Max").

    It must follow a model word in the same phrase: never after punctuation (", max $800"), an amount
    or currency ("$750 max", "800$ max"), a storage figure or a function word ("my max", "budget max").
    A lower-case "max" right before an amount or "budget" is a ceiling ("pro max $1300" is ambiguous and
    read as a ceiling); "Max" written with a capital after a model word stays the model name, so a page
    title such as "iPhone 17 Pro Max $1,199" keeps its tier."""
    before = text[:start].rstrip(' \t-')
    prev = re.search(r'([A-Za-z0-9$]+)$', before)
    if not prev or prev.end() != len(before):
        return False   # start of text, or right after punctuation
    token = prev.group(1).lower()
    if token in NOT_A_MODEL_WORD or '$' in token or re.fullmatch(r'\d+(?:\.\d+)?\s?(?:gb|tb|mb)|\d{3,}', token):
        return False
    if any(a[3] == len(before[-30:]) for a in currency_amounts(before[-30:])):
        return False   # "750 dollars max", "USD 800 max"
    if text[start] == 'M':
        return True
    after = text[end:end + 40]
    if re.match(r'\s*(?:budget|price|limit|spend|pay)', after, re.IGNORECASE):
        return False
    rest = re.sub(r'^\s*(?:(?:of|is|at)\s+|[:=]\s*)?', '', after)
    amounts = currency_amounts(rest)
    if amounts and amounts[0][2] == 0:
        return False
    bare = re.match(r'\d{1,3}(?:,\d{3})+|\d{3,}', rest)
    return not (bare and not UNIT_AFTER.match(rest[bare.end():]))


_EASTERN_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٬٫', '01234567890123456789,.')
_ARABIC_DOLLAR = re.compile(r'(?:دولارات|دولاراً|دولارا|دولار)(?!\w)')
# Leading ceilings beyond BUDGET_WORDS: Arabic, Arabizi and "don't want to pay more than".
BUDGET_LEAD = re.compile(
    r'(?:\b(?:ta7t|ta7et|ta7at|tahet|taht)\b'
    r'|\b(?:a2al|a2all|a2el|aqal)\s+(?:men|min|mn|mel)\b'
    r'|\b(?:la7ad|la7ed|lahad|la\s7ad|la\s?ghayet)\b'
    r'|تحت(?!\w)|(?:أقل|اقل|أقلّ)\s+(?:من|مِن)(?!\w)|(?:لحد|لغاية)(?!\w)'
    r'|(?:ك?حد|الحد)\s+(?:أقصى|اقصى|الأقصى|الاقصى)(?!\w)|(?:ب?ميزانيتي|ب?ميزانية)(?!\w)'
    r'|(?:\b(?:ma|mish|mesh|msh|mush|mosh|bala)\b|(?<!\w)(?:ما|مش|لا|مو|بلا)(?!\w))(?:\s+\S+){0,3}?\s+'
    r'(?:aktar|akthar|aktr|akter|ekter|أكتر|أكثر|اكتر|اكثر)\s+(?:men|min|mn|من)(?!\w)'
    r"|\b(?:don'?t|do not|won'?t|will not|not|never|cannot|can'?t)\b(?:\s+\S+){0,3}?\s+(?:more|over)\s+than\b)",
    re.IGNORECASE)
# Ceilings written after the amount: "$750 max", "800$ max", "750 dollars maximum", "٧٠٠ دولار كحد أقصى".
BUDGET_TRAIL = re.compile(
    r'\s?(?:max(?:imum)?|at (?:the )?most|or (?:less|under|below)|tops|aw a2al+|ك?حد\s+(?:أقصى|اقصى)|'
    r'(?:أو|او)\s+(?:أقل|اقل))(?!\w)', re.IGNORECASE)


def hard_budget(text: str) -> Decimal | None:
    """A stated maximum ("at most $60", "under 800 USD", "budget is $1,000", "$750 max", "800$ max",
    "تحت 100 دولار", "ma baddi edfa3 aktar men 700$"). The number must carry a currency marker, so
    "Pro Max 256GB", "within 3 days" or "up to 1TB" never become a budget, and a "max" that names a
    model tier is not a budget word."""
    text = _ARABIC_DOLLAR.sub('USD', (text or '').translate(_EASTERN_DIGITS))
    found = []
    for rx in (BUDGET_WORDS, BUDGET_LEAD):
        for m in rx.finditer(text):
            if m.group().lower() == 'max' and max_is_tier(text, m.start(), m.end()):
                continue
            tail = text[m.end():m.end() + 30]
            amounts = [a for a in currency_amounts(tail) if a[1] == 'USD' and a[2] <= 6]
            if amounts and not UNIT_AFTER.match(tail[amounts[0][3]:]):
                found.append((m.start(), amounts[0][0]))
    for amount, cur, start, end in currency_amounts(text):
        if cur == 'USD' and BUDGET_TRAIL.match(text, end):
            found.append((start, amount))
    return min(found)[1] if found else None


# The whole phrases that restate a price ceiling or an approximate budget, "#" being the amount ("Listed price up to
# $1400 USD", "Under $100", "السعر المعروض ما يتخطّى ٢٠٠ دولار"). An allow-list: any other wording (a floor, a negated
# ceiling, a VAT or delivery amount, a second condition) is not a price limit and is checked as before.
_PRICE_CEILING = re.compile(
    r"(?:(?:the|listed|current|hard|stated|maximum|max|buyer's|price|cost|budget|is|of|must|should|be|:)\s+)*"
    r"(?:(?:under|below|up to|at most|no more than|not more than|less than|within|not over|not exceeding|"
    r"does not exceed|max(?:imum)?(?: of)?|around|about|approximately|roughly)\s*#(?:\s+max(?:imum)?)?"
    r"|#\s*(?:max(?:imum)?|or less|at most))"
    r"|(?:hard |stated )?(?:maximum|max|budget|price limit)(?: (?:listed )?price)?(?: of| is|:)?\s*#"
    r"|(?:(?:el|l|se3er|se3ro|budget)\s+)*(?:ta7t|a2al men|7awal[ei]|(?:ma|mesh|mish) aktar men)\s*#"
    r"|(?:(?:السعر|سعر|سعره|المعروض|المعلن|ميزانية|الميزانية)\s+)*"
    r"(?:(?:ما|لا|أن لا)\s+(?:يتخطى|بيتخطى|يتجاوز|بيتجاوز)|(?:ما|لا|أن لا)\s+يزيد\s+عن|تحت|(?:أقل|اقل)\s+من|لحد|لغاية|"
    r"ضمن|حوالي|حوالى|(?:ما|لا|مش)\s+(?:أكثر|اكثر|أكتر|اكتر)\s+من)\s*#", re.IGNORECASE)
_BEFORE_TAX = re.compile(r'[,\s]*\b(?:before|excluding)\s+(?:vat|delivery)(?:\s*(?:and|&|,)\s*(?:vat|delivery))*\s*$|'
                         r'[،,\s]*قبل\s+(?:الضريبة|التوصيل)(?:\s+و(?:الضريبة|التوصيل))*\s*$', re.IGNORECASE)
_ARABIC_MARKS = re.compile('[\u064b-\u0652\u0640]')


def price_limit(requirement: str) -> Decimal | None:
    """The USD amount of a requirement that is nothing but a price ceiling or an approximate budget, else None. Code
    compares prices with the buyer's maximum itself, so such a requirement needs no quote from the page (#665)."""
    text = _ARABIC_DOLLAR.sub('USD', _ARABIC_MARKS.sub('', requirement or '').translate(_EASTERN_DIGITS))
    text = _BEFORE_TAX.sub('', text).strip().rstrip('.')
    amounts = [a for a in currency_amounts(text) if a[1] == 'USD']
    if len(amounts) != 1:
        return None
    amount, _, start, end = amounts[0]
    tail = re.sub(r'^\s*(?:USD|\$)', '', text[end:], flags=re.IGNORECASE)   # "$1400 USD"
    shape = ' '.join((text[:start] + '#' + tail).split())
    return amount if _PRICE_CEILING.fullmatch(shape) else None


_MODEL_PIECE = re.compile(r'[a-z]+|\d+')
_NOT_MODEL_WORD = re.compile(r'^(?:\d+(?:gb|tb|mb|hz|mah|w|inch|in|mp)|[2345]g|lte|wifi|wi-?fi)$')


def is_named_model(model: str, offer_text: str) -> bool:
    """Whether a listing is this model by its own words: every word of the model that holds a digit ("A56", "15",
    "WH-1000XM5"), with the word before a bare number ("iPhone 15"), appears in the listing in that order, letters and
    digits read apart ("Galaxy A56 5G" is the A56; "Galaxy A17" and "Galaxy S15" are not "A56" or "iPhone 15"). Sizes,
    "5G" and "Wi-Fi" are left to the other checks. A model without a digit needs all its words."""
    offer = _MODEL_PIECE.findall((offer_text or '').lower())
    words = re.findall(r'[\w-]+', (model or '').lower())

    def has(seq):
        return bool(seq) and any(offer[i:i + len(seq)] == seq for i in range(len(offer) - len(seq) + 1))
    keys = [i for i, w in enumerate(words) if re.search(r'\d', w) and not _NOT_MODEL_WORD.match(w)]
    if not keys:
        return all(has(_MODEL_PIECE.findall(w)) for w in words if not _NOT_MODEL_WORD.match(w))
    for i in keys:
        seq = _MODEL_PIECE.findall(words[i])
        if words[i].isdigit() and i > 0:
            seq = _MODEL_PIECE.findall(words[i - 1]) + seq
        if not has(seq):
            return False
    return True


def identity_conflicts(request_text: str, offer_text: str, kind: str, description: str = '') -> list[str]:
    """Reasons an 'exact' claim cannot stand. Only applied to exact-model requests.

    ``description`` is the listing's own description: a requested memory or storage figure stated there
    (a title often omits the RAM) counts, unless the description also names other configurations."""
    if kind != 'exact':
        return []
    problems = []
    req_gb, off_gb = storage_values(request_text), storage_values(offer_text)
    described = storage_values(description)
    if described and not described <= (req_gb | off_gb):
        described = set()   # a spec block for several configurations proves none of them
    missing = {g for g in req_gb if off_gb and g not in off_gb and g not in described}
    if missing:
        problems.append(f'requested {", ".join(f"{g} GB" for g in sorted(missing))} not in the listed variant')
    req_tiers, off_tiers = tier_words(request_text), tier_words(offer_text)
    extra = off_tiers - req_tiers - {'pro'} if 'pro' in req_tiers else off_tiers - req_tiers
    # "pro" alone is a common family word ("MacBook Pro", "AirPods Pro"); only flag it when the request lacks it
    if 'pro' in off_tiers and 'pro' not in req_tiers:
        extra = extra | {'pro'}
    lacking = req_tiers - off_tiers
    if extra & {'max', 'plus', 'ultra', 'mini', 'lite', 'fe', 'pro', 'edge'}:
        problems.append('listing is a different tier (' + ', '.join(sorted(extra)) + ')')
    if lacking & {'max', 'plus', 'ultra', 'mini', 'lite', 'fe', 'pro', 'edge'}:
        problems.append('listing lacks the requested tier (' + ', '.join(sorted(lacking)) + ')')
    req_in = {float(x) for x in INCH.findall(request_text or '')}
    off_in = {float(x) for x in INCH.findall(offer_text or '')}
    # Nominal sizes: a "13-inch" MacBook Air is listed as 13.6", a "24-inch" monitor as 23.8".
    if req_in and off_in and not any(abs(a - b) < 0.95 for a in req_in for b in off_in):
        problems.append('screen size differs from the request')
    return problems


CONDITION_ATTRIBUTE = re.compile(r'^\s*(?:item\s+|product\s+)?(?:condition|الحالة|حالة\s+المنتج)\s*$', re.IGNORECASE)


def attribute_condition(product) -> str | None:
    """The condition a shop states in the product's own structured attributes (WooCommerce "Condition:
    Brand New"), when it names exactly one. Several values ("New", "Used") are a choice between variants and
    prove nothing about the one offered; the variant's own options decide those."""
    attrs = (getattr(product, 'extra', None) or {}).get('attributes') or {}
    for name, values in attrs.items():
        if not isinstance(name, str) or not CONDITION_ATTRIBUTE.match(name):
            continue
        values = [v for v in (values if isinstance(values, list) else [values]) if isinstance(v, str) and v.strip()]
        if len(values) == 1:
            return values[0].strip()
    return None


# Models sold only with 5G, so a "5G" requirement needs no quote once the listing is that model. Kept short
# and certain; a model sold in 4G and 5G versions (Redmi Note 14 Pro, Galaxy A16) still needs evidence.
FIVE_G_ONLY = re.compile(r'\b(galaxy\s+(s2[1-6]|z\s?(fold|flip)\s?[3-7]|a3[4-6]|a5[4-6])|iphone\s?1[2-7])(?!\d)',
                         re.IGNORECASE)
CONNECTIVITY_FILLER = {'5g', 'connectivity', 'support', 'supported', 'network', 'model', 'version', 'with'}


def implied_5g(requirement: str, offer_text: str) -> bool:
    """A requirement that only asks for 5G (or names the model plus 5G) is met by a listing of a 5G-only model."""
    words = set(re.findall(r'[a-z0-9]+', (requirement or '').lower()))
    if '5g' not in words or not FIVE_G_ONLY.search(offer_text or ''):
        return False
    rest = words - CONNECTIVITY_FILLER
    listed = set(re.findall(r'[a-z0-9]+', (offer_text or '').lower()))
    return rest <= listed


def _variant(obs: Observation, variant_id: str):
    product = obs.product
    if product is None:
        return None
    want = normalize(variant_id)
    for v in product.variants:
        if normalize(v.variant_id) == want or (v.sku and normalize(v.sku) == want):
            return v
    for v in product.variants:
        if normalize(v.title) == want:
            return v
    return product.variants[0] if len(product.variants) == 1 else None


@dataclass(frozen=True)
class BuyerTerms:
    """What the checker holds the offers to: the text it reads identity words from, the hard maximum, the used
    opt-in and the buyer's language."""
    text: str
    max_usd: Decimal | None
    used_ok: bool
    language: str
    from_brief: bool
    models: tuple = ()   # the alternatives the buyer named ("A56 or A36"): an offer must be one of them


def buyer_terms(request: dict) -> BuyerTerms:
    """The buyer's terms for one run (#582, task 1.3).

    With a conversation ``brief`` in the request, they come from the brief that code guards: its maximum, its used
    opt-in and its language, and identity words from ``Brief.checker_text`` (buyer words only). The request text is
    then only what the model reads. Without a brief (a first search, the command line, the evaluation runs) they are
    read from the request text exactly as before."""
    brief = request.get('brief')
    if brief is not None:
        from app.scout.conversation import Brief   # conversation imports this module
        b = Brief.from_dict(brief)
        return BuyerTerms(b.checker_text(), dec(b.max_usd) if b.max_usd else None, b.condition == 'used_ok',
                          b.language, True, tuple(b.models))
    text = request.get('text', '') or ''
    return BuyerTerms(text, hard_budget(text), accepts_used(text), detect(text), False)


def check_offers(final, evidence: Evidence, shops: dict, request: dict, *,
                 scope: str = 'listed') -> list[CheckedOffer]:
    """Check proposed offers against what was read in this run.

    ``scope='listed'`` (the default, buyer contract v2): the answer is the shop's listed price before
    VAT and delivery, so no fee or tax claim is read, checked or required; a requirement counts only
    when its quote comes from the offered product's own data; an offer whose condition the shop does
    not state still counts as verified, with that gap named; used, refurbished and open-box offers
    count only when the buyer opted in.

    ``scope='total'`` is the contract v1 rule (delivered total with evidenced fee and VAT). No entry
    point uses it any more; it is kept so the recorded v1 results can be reproduced."""
    listed = scope == 'listed'
    terms = buyer_terms(request)
    request_text = terms.text
    used_ok = listed and terms.used_ok
    mode = request.get('mode') or 'delivery'
    # In a conversation the brief's maximum is the only one: a model-suggested budget never sets it (#582).
    budget = terms.max_usd if terms.from_brief else (terms.max_usd or dec(final.budget_max_usd))
    figures = _ARABIC_DOLLAR.sub('USD', (request_text or '').translate(_EASTERN_DIGITS))
    buyer_figures = {a[0] for a in currency_amounts(figures) if a[1] == 'USD'}   # "around $150" is not a maximum
    out: list[CheckedOffer] = []
    seen = set()
    for claim in final.offers:
        obs = evidence.get(claim.obs)
        if obs is None:
            continue  # cites nothing observed in this run: dropped silently from the answer, kept in trace
        shop = shops.get(obs.shop_id or '')
        if obs.kind == 'product':
            variant = _variant(obs, claim.variant_id)
            if variant is None:
                continue
            product = obs.product
            price, currency, available = variant.price, variant.currency, variant.available
            published_condition = variant.condition or product.condition or attribute_condition(product) or ''
            stock_text = variant.stock_text
            preorder = preorder_marker(product, variant, evidence, obs)
            if preorder and available:
                available, stock_text = None, f'the shop marks it "{preorder}"'
            doubt = stock_doubt(product, evidence, obs) if available else None
            if doubt:
                # Page text read in this run contradicts the structured stock (#474): not confirmed.
                available, stock_text = None, f'the page says "{doubt}" while its structured data says in stock'
            elif available is False:
                said = stock_said_in(product, evidence, obs)
                if said:
                    # Visible page text says in stock against a structured "sold out" (#511): uncertain, not
                    # resolved either way.
                    available, stock_text = None, f'the page says "{said}" while its structured data says sold out'
            title, vtitle = product.title, variant.title
            url = variant.url or product.url
            offer_text = ' '.join([product.title, variant.title, ' '.join(variant.options.values())])
            own_text = ' | '.join(str(x) for x in (product.title, variant.title, *variant.options.values(), variant.sku,
                                                   published_condition, product.description) if x)
            own_values = [*variant.options.values(), *variant.title.split('/'), published_condition]
            page_specs = (obs.meta or {}).get('page_text') or '' if len(product.variants) <= 1 else ''
            description = product.description or ''
            evidence_rows = [dict(obs=obs.obs_id, url=product.url, read=product.endpoint, source=product.source,
                                  observed_at=obs.observed_at.isoformat(timespec='seconds'), sha256=obs.sha256)]
        else:
            # A page without structured product data: the price must be quoted from the capture.
            if not (claim.price_quote and contains_quote(obs.text, claim.price_quote)):
                continue
            amounts = {(a[0], a[1]) for a in currency_amounts(claim.price_quote)}
            if len(amounts) != 1:
                continue  # no currency amount, or several: the price cannot be read safely from this quote
            price, currency = next(iter(amounts))
            published_condition, stock_text = '', None
            available, title, vtitle, url = None, obs.meta.get('title', ''), '', obs.url
            offer_text = title
            own_text = obs.text
            own_values, description, page_specs = [], '', ''
            evidence_rows = [dict(obs=obs.obs_id, url=obs.url, read=obs.url, source='page text quote',
                                  observed_at=obs.observed_at.isoformat(timespec='seconds'), sha256=obs.sha256)]
        key = (url, vtitle)
        if key in seen:
            continue
        seen.add(key)
        gaps, downgrades = [], []
        identity = claim.identity
        conflicts = (identity_conflicts(request_text, offer_text, final.request_kind, description)
                     if identity == 'exact' else [])
        if terms.models:
            # Alternatives the buyer named (weakness 4 after #610): the offer must be one of them by its own model
            # words, and is checked against that one model only, never against all of them together.
            ones = [m for m in terms.models if is_named_model(m, offer_text)]
            if not ones:
                identity = 'different'
                downgrades.append('not one of the models you named (' + ', '.join(terms.models) + ')')
                conflicts = []
            elif identity == 'exact':
                conflicts = min((identity_conflicts(m, offer_text, 'exact', description) for m in ones), key=len)
        if conflicts:
            identity = 'near'
            downgrades.extend(conflicts)
        condition_conflict = False   # the shop publishes a condition that is neither new nor a known used word
        # Condition: used markers in the listing win over anything the model says.
        published = re.sub(r'condition$', '', published_condition.strip().lower())  # schema 'UsedCondition'
        marker = USED.search(offer_text) or USED.search(published) or (
            re.search(r'damaged|refurbished', published) if published else None)
        described = described_not_new(obs.product) if obs.kind == 'product' and not marker else None
        spec_row = page_not_new(page_specs) if obs.kind == 'product' and not (marker or described) else None
        filed = (category_not_new(obs.product) if obs.kind == 'product' and not (marker or described or spec_row)
                 else None)
        if marker:
            condition = condition_word(marker.group(0))
            downgrades.append(f'listing says "{marker.group(0)}"')
        elif described:
            # The listing's own description wins over a structured "new" (#473): "Brand New Open Box".
            condition = condition_word(described.group(0))
            downgrades.append(f'the description says "{described.group(0)}"')
        elif spec_row:
            # The page's own condition row read in this run (#610 C11: "Condition Used with 0 Scratch").
            condition = condition_word(spec_row.group(1))
            downgrades.append(f'the page says "{spec_row.group(0).strip()}"')
        elif filed:
            # The shop files the product under a not-new category (#610 C11: "Laptops > Used Laptops").
            condition = condition_word(filed.group(0))
            downgrades.append(f'the shop files it under "{obs.product.product_type.strip()[:80]}"')
        elif published.startswith(('new', 'جديد')) or published in ('brand new', 'sealed'):
            condition = 'new'
        elif listed and published:
            condition, condition_conflict = 'unknown', True
            gaps.append(f'the shop lists the condition as "{published_condition.strip()}", not as new')
        elif claim.condition == 'new' and says_new(claim.condition_quote, own_values, title) \
                and any(contains_quote(own_text if (listed and o.obs_id == obs.obs_id) else o.text,
                                       claim.condition_quote)
                        for o in condition_sources(evidence, obs, claim.condition_obs, url)) \
                and not description_for_other_model(obs, claim.condition_quote, offer_text):
            # The listing's own text (in the listed scope only the chosen variant, not its siblings), a read of
            # the same product page, or the same shop's policy page ("all our products are brand new").
            condition = 'new'
        else:
            condition = 'unknown'
            gaps.append('new condition is not stated by the shop')
        # Requirements: a "met" without a findable quote becomes unknown.
        reqs, unmet = [], []
        for r in claim.requirements:
            status = r.status
            src = evidence.get(r.evidence_obs) or obs
            same_product = src.obs_id == obs.obs_id or (
                src.shop_id == obs.shop_id and _path(src.url) in (_path(url), _path(obs.url)))
            bound = same_product if listed else src.shop_id == obs.shop_id
            # Listed scope: a quote from the product itself must be in the chosen variant's own text
            # (title, its options, SKU, description), not in a sibling variant's.
            quoted_in = own_text if listed and src.obs_id == obs.obs_id else src.text
            if listed and src.obs_id == obs.obs_id and page_specs:
                quoted_in = quoted_in + ' | ' + page_specs   # the same capture's own page (single-variant only)
            if status != 'met' and implied_5g(r.requirement, offer_text):
                status, r = 'met', r.model_copy(update=dict(quote=None))
                implied = True
            else:
                implied = False
            if status == 'met' and not implied and not (r.quote and contains_quote(quoted_in, r.quote) and bound):
                status = 'unknown'
            deadline = bool(DEADLINE.search(r.requirement))
            if deadline and status == 'met' and price_limit(r.requirement) is None:
                status = 'unknown'  # a published delivery estimate is not a guaranteed date
            covered = not deadline and re.search(
                r'\b(new|condition|deliver\w*|shipping|stock|available|price|vat|pick ?up|branch)\b',
                r.requirement, re.IGNORECASE)
            # A requirement that only restates the buyer's price limit is decided by code from the checked price,
            # never by a quote (#665: "not confirmed: Up to $1400" was shown under a price of $1299).
            limit = price_limit(r.requirement)
            if limit is not None and (limit == budget or limit in buyer_figures):
                usd_price = price if currency and currency.upper() == 'USD' else None
                if limit == budget and usd_price is not None:
                    quoted = status == 'met'
                    status = 'met' if usd_price <= budget else 'unmet'   # code's comparison, whatever the model said
                    if status == 'met' and not quoted:
                        covered, implied = True, True
                elif status == 'unknown':
                    covered = True   # an approximate budget, or a price not in USD, which has its own gap
                if status == 'met' and not implied and not (r.quote and contains_quote(quoted_in, r.quote) and bound):
                    covered, implied = True, True
                deadline = False
            if deadline and status == 'unknown':
                gaps.append(f'not guaranteed: {r.requirement} (delivery estimates are not guarantees)')
            elif status == 'unknown' and not covered:
                # condition, delivery, stock, price and VAT already have their own gap wording
                gaps.append(f'not confirmed: {r.requirement}')
            if status == 'unmet' and not (limit is not None and limit == budget):   # over the maximum: the budget check below says it
                unmet.append(r.requirement)
            reqs.append(dict(requirement=r.requirement, status=status,
                             quote=None if status != 'met' or limit is not None and implied and covered
                             else 'implied: this model is only sold with 5G' if implied else r.quote,
                             obs=None if implied else (src.obs_id if status == 'met' else None),
                             covered_elsewhere=bool(covered)))
        identity_gaps = [r['requirement'] for r in reqs if r['status'] == 'unknown'
                         and IDENTITY_WORDS.search(r['requirement'])]
        if identity == 'exact' and identity_gaps:
            identity = 'near'  # an unconfirmed Wi-Fi/colour/storage/model requirement is not an exact match
            downgrades.append('identity not fully confirmed: ' + '; '.join(identity_gaps))
        if price is None:
            gaps.append('no current price published')
        usd = bool(currency) and currency.upper() == 'USD'
        if price is not None and not currency:
            gaps.append('currency is not published')
        elif currency and not usd:
            gaps.append(f'price is in {currency}, not USD')
        if available is None:
            gaps.append(f'stock is not confirmed ({stock_text})' if stock_text else 'stock is not published')
        # Delivery fee and total (not part of the listed-price scope).
        fee, total, basis = None, None, None
        if listed:
            if mode == 'pickup':
                gaps.append('pickup branch stock is not confirmed (online stock only)')
        elif mode == 'delivery':
            dobs = evidence.get(claim.delivery_obs)
            fee = dec(claim.delivery_fee_usd)
            quote = claim.delivery_quote or ''
            threshold = dec(claim.free_delivery_over_usd) or free_threshold(quote)
            ok = (dobs is not None and dobs.shop_id == obs.shop_id and quote
                  and contains_quote(dobs.text, quote) and fee is not None)
            problem = fee_problem(quote, fee, threshold, price, request.get('destination') or '') if ok else None
            if problem:
                ok = False
                downgrades.append(problem)
            if ok and price is not None and usd:
                if threshold is not None and price >= threshold and any(
                        a[0] == threshold for a in currency_amounts(quote)) and 'free' in quote.lower():
                    fee = Decimal('0.00')
                total = (price + fee).quantize(Decimal('0.01'))
                basis = (f'listed price + delivery fee published by {obs.shop_id} '
                         f'("{quote[:120]}", {dobs.obs_id})')
                evidence_rows.append(dict(obs=dobs.obs_id, url=dobs.url, source='shop delivery terms',
                                          observed_at=dobs.observed_at.isoformat(timespec='seconds'),
                                          sha256=dobs.sha256))
            else:
                fee = None
                gaps.append('delivery fee to your area is not published or not confirmed')
        else:
            gaps.append('pickup branch stock is not confirmed (online stock only)')
        vat_found = bool(claim.vat_quote) and any(contains_quote(o.text, claim.vat_quote)
                                                  for o in evidence.all() if o.shop_id == obs.shop_id)
        vat = vat_status(claim.vat_quote, vat_found)
        vat_ok = vat == 'included'
        if listed:
            pass
        elif vat == 'excluded':
            gaps.append('VAT is added on top of the listed price (the total excludes it)')
        elif not vat_ok:
            gaps.append('VAT not stated by the shop')
        # Seller location basis from the directory (Shopify: the shop's own meta.json).
        if shop is not None:
            where = ', '.join(x for x in (shop.city, shop.country) if x)
            seller = (f'{shop.name}: Lebanese shop in the reviewed directory'
                      + (f' (shop metadata: {where})' if where else ''))
        else:
            seller = OUTSIDE_SELLER_BASIS
            gaps.append('seller location not established')
        tier = 'best'
        if identity == 'different' or (condition in NOT_NEW and not used_ok) or unmet:
            tier = 'rejected'
            if unmet:
                downgrades.append('does not meet: ' + '; '.join(unmet))
            # For a request that cannot exist as asked, the closest real product is the useful answer.
            if (final.status == 'impossible' and unmet and identity != 'different'
                    and condition not in ('used', 'refurbished', 'open_box')):
                tier, identity = 'alternative', 'near'
        if tier != 'rejected':
            if available is False:
                tier = 'unavailable'
            elif identity == 'near':
                tier = 'alternative'
        if budget is not None and tier in ('best', 'alternative') and not usd and price is not None:
            gaps.append(f'cannot compare with your USD {budget} maximum (price not in USD)')
        if budget is not None and tier in ('best', 'alternative') and usd:
            amount = total if total is not None else price
            if amount is not None and amount > budget:
                tier = 'rejected'
                downgrades.append(f'over the stated maximum of USD {budget}')
            elif total is None and price is not None and not listed:
                gaps.append(f'may exceed USD {budget} once delivery is added')
        checked = (tier == 'best' and identity == 'exact' and available is True
                   and all(r['status'] == 'met' for r in reqs if not r['covered_elsewhere'])
                   and price is not None and usd and shop is not None)
        confirmed = checked and condition == 'new'
        # Contract v2 (listed scope): an exact, in-stock offer with a price read in this run is a verified
        # output when its condition is evidenced new, or not stated (the gap above says so), or other than
        # new for a buyer who opted in. A condition the shop publishes as something else is not verified.
        # Online stock never proves pickup stock at a branch, so a pickup request is never "complete".
        verified = checked and (condition == 'new' or (condition == 'unknown' and not condition_conflict)
                                or (condition in NOT_NEW and used_ok))
        # Contract v1 (total scope) also needs new condition, the evidenced delivery fee and the VAT position.
        complete = (verified and mode != 'pickup') if listed else (
            confirmed and mode == 'delivery' and total is not None and vat_ok)
        outside = shop is None
        if outside:
            # Buyer contract, "A link to a seller outside the directory" (#438): whatever the model or the checks
            # above say, an unreviewed seller's offer is never complete and never in a recommendation tier.
            complete = False
            if tier != 'rejected':
                tier = BUYER_LISTING
            downgrades.append(OUTSIDE_SELLER_DOWNGRADE)
        out.append(CheckedOffer(
            tier=tier, shop=obs.product.shop_name if obs.product else (shop.name if shop else obs.shop_id or ''),
            shop_id=obs.shop_id or '', title=title, variant=vtitle, url=url, price=price, currency=currency,
            in_stock=available, condition=condition, identity=identity, identity_reason=claim.identity_reason,
            delivery_fee=fee, total=total, total_basis=basis, complete=complete, gaps=_dedupe(gaps),
            requirements=reqs, evidence=evidence_rows, seller_basis=seller, downgrades=downgrades,
            outside_directory=outside))
    order = TIER_ORDER
    # Offers from sellers outside the directory come after every directory offer, whatever their price (#438).
    # Within a tier: offers with an evidenced delivered total, ranked by total; then listed prices with the
    # fee still to confirm, established-new first, ranked by price. Totals and listed prices are never
    # ranked against each other (buyer contract: only comparable totals are ranked).
    if listed:
        flag_price_outliers(out, request.get('category'), same_product=final.request_kind != 'needs')
        out.sort(key=lambda o: (o.outside_directory, order[o.tier], not o.complete,
                                o.price if o.price is not None else Decimal('1e9')))
        return out
    out.sort(key=lambda o: (o.outside_directory, order[o.tier], o.total is None,
                            (o.total if o.total is not None else Decimal('1e9')),
                            o.condition != 'new', o.price if o.price is not None else Decimal('1e9')))
    return out


OUTLIER_SHARE = Decimal('0.5')    # a matching offer under half the typical price of the other matches
PAIR_SHARE = Decimal('0.3')       # with one other match only, under 30% of it
RUN_SHARE = Decimal('0.2')        # any offer under a fifth of the typical price of every other offer shown
ABSOLUTE_FLOOR = Decimal('1')     # USD; a price under this is a placeholder, whatever the product
# Lowest believable new price per category (USD), used only when the request names its category.
CATEGORY_FLOOR = {'laptop': Decimal('100'), 'phone': Decimal('25'), 'tablet': Decimal('25'),
                  'monitor': Decimal('25'), 'audio': Decimal('5')}


def _median(values: list[Decimal]) -> Decimal:
    v = sorted(values)
    return v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2


def _doubt(offer: 'CheckedOffer', reason: str) -> None:
    offer.complete = False
    if reason not in offer.gaps:
        offer.gaps.append(reason)


def flag_price_outliers(offers: list[CheckedOffer], category: str | None = None, *, same_product: bool = True) -> None:
    """A listing priced far below what it should cost is usually a placeholder (USD 0.10, 5.19), an accessory,
    a deposit or a different item under the same name. It stays visible with the doubt named and is never
    counted as verified, so a reply cannot present it as confirmed. The comparisons use only prices read in
    this run:
    - the same product at other shops (not for needs requests, whose matches are different models): under half the typical price when there are three or more matches,
      or under 30% of the other one when there are two;
    - every other priced offer shown for the request (needs requests compare different models): under a fifth
      of their typical price, with at least three others to compare;
    - an absolute floor of USD 1, and a per-category floor when the request names its category."""
    priced = [o for o in offers if o.tier in ('best', 'alternative') and o.price is not None
              and (o.currency or '').upper() == 'USD']
    matches = [o for o in priced if o.tier == 'best' and o.identity == 'exact'] if same_product else []
    for offer in matches:
        others = [o.price for o in matches if o is not offer]
        if len(others) >= 2 and offer.price < _median(others) * OUTLIER_SHARE:
            _doubt(offer, f'the price is far below the other shops (typically USD {_median(others).quantize(Decimal("0.01"))}); '
                          'check that it is the genuine product')
        elif len(others) == 1 and offer.price < others[0] * PAIR_SHARE:
            _doubt(offer, f'the price is far below the other shop (USD {others[0].quantize(Decimal("0.01"))}); '
                          'check that it is the genuine product')
    for offer in priced:
        others = [o.price for o in priced if o is not offer]
        if len(others) >= 3 and offer.price < _median(others) * RUN_SHARE:
            _doubt(offer, f'the price is far below every other offer found (typically USD '
                          f'{_median(others).quantize(Decimal("0.01"))}); it may be a placeholder or a different item')
    floor = CATEGORY_FLOOR.get((category or '').lower())
    for offer in priced:
        if offer.price < ABSOLUTE_FLOOR or (floor is not None and offer.price < floor):
            _doubt(offer, f'USD {offer.price} is not a believable price for this product; it may be a placeholder')


def region_mismatch(quote: str, destination: str) -> str | None:
    """A fee quoted for inside Beirut cannot price a delivery outside it, and vice versa."""
    q, d = quote.lower(), destination.lower()
    if not d:
        return None
    in_beirut = 'beirut' in d or 'بيروت' in d
    inside = re.search(r'(inside|within|in)\s+(greater\s+)?beirut', q)
    outside = re.search(r'(outside|out of|beyond)\s+(of\s+)?beirut', q)
    if inside and not outside and not in_beirut:
        return f'the quoted fee is for Beirut, not {destination}'
    if outside and not inside and in_beirut:
        return f'the quoted fee is for outside Beirut, not {destination}'
    return None


def fee_problem(quote: str, fee: Decimal, threshold: Decimal | None, price: Decimal | None,
                destination: str) -> str | None:
    """Why a claimed delivery fee cannot be applied to this offer, or None when it can.

    The fee must be a currency amount in the quote (or an unconditional "free"); a free-delivery
    threshold only applies when the price reaches it; when the quote names several fees, the fee
    must be the one written next to the buyer's region or a nationwide rule."""
    if not destination:
        return 'no delivery destination was given'
    amounts = [a for a in currency_amounts(quote) if a[1] == 'USD']
    if fee == 0:
        q = quote.lower()
        if 'free' not in q:
            return 'the quote does not say delivery is free'
        qualifier = FREE_QUALIFIER.search(q)
        if qualifier:
            return f'free delivery in the quote is conditional ("{qualifier.group(0)}")'
        if CONDITIONAL_FREE.search(q):
            limit = threshold if threshold is not None else (amounts[0][0] if amounts else None)
            if limit is None or price is None or price < limit or not any(a[0] == limit for a in amounts):
                return 'free delivery in the quote depends on a minimum order this price does not reach'
        # Region rules apply to free delivery too ("Free delivery in Beirut" does not cover Tripoli).
        problem = region_mismatch(quote, destination)
        if problem:
            return problem
        d = destination.lower()
        in_beirut = 'beirut' in d or 'بيروت' in d
        if not in_beirut and re.search(r'\bbeirut\b|بيروت', q) and not NATIONWIDE.search(q):
            return f'the free delivery in the quote is for Beirut, not {destination}'
        return None
    if not any(a[0] == fee for a in amounts):
        return 'the fee is not written as a currency amount in the quote'
    problem = region_mismatch(quote, destination)
    if problem:
        return problem
    for amount, _, a_start, a_end in amounts:
        if amount != fee:
            continue
        kind = nearest_region(quote, a_start, a_end, destination)
        if kind is None and len({a[0] for a in amounts}) == 1:
            return None  # a single fee with no region named: the shop's general delivery fee
        d = destination.lower()
        in_beirut = 'beirut' in d or 'بيروت' in d
        if kind in ('destination', 'nationwide') or (kind == 'inside' and in_beirut) \
                or (kind == 'outside' and not in_beirut):
            return None
    return 'the quote lists several fees and this one is not stated for your area'


REGION_MENTIONS = (
    ('inside', re.compile(r'(inside|within|in)\s+(greater\s+)?beirut', re.IGNORECASE)),
    ('outside', re.compile(r'(outside|out of|beyond)\s+(of\s+)?beirut', re.IGNORECASE)),
    ('nationwide', NATIONWIDE),
    ('inside', re.compile(r'\bbeirut\b|بيروت', re.IGNORECASE)),  # a bare "Beirut:" label means Beirut itself
)


def nearest_region(quote: str, start: int, end: int, destination: str) -> str | None:
    """The region label written closest to an amount, without crossing a comma, semicolon or full stop
    (a crossing costs heavily). 'destination' when the buyer's own city is the nearest label."""
    mentions = []
    for kind, rx in REGION_MENTIONS:
        mentions += [(kind, m.start(), m.end()) for m in rx.finditer(quote)]
    city = destination.lower().split(',')[0].strip()
    if city and city != 'beirut':
        mentions += [('destination', m.start(), m.end()) for m in re.finditer(re.escape(city), quote.lower())]
    best, best_score = None, None
    for kind, m_start, m_end in mentions:
        gap = quote[m_end:start] if m_end <= start else quote[end:m_start] if m_start >= end else ''
        score = len(gap) + 100 * sum(gap.count(c) for c in ',;.|\n')
        if best_score is None or score < best_score:
            best, best_score = kind, score
    return best


def free_threshold(quote: str) -> Decimal | None:
    """'Free delivery on orders over $100' -> 100 (a currency amount after the condition word)."""
    m = re.search(r'free[^.;|]{0,60}?\b' + THRESHOLD_WORD + r'\s*', quote or '', re.IGNORECASE)
    if not m:
        return None
    after = [a for a in currency_amounts((quote or '')[m.end():m.end() + 40]) if a[1] == 'USD']
    return after[0][0] if after else None


def vat_status(quote: str | None, found: bool) -> str:
    """'included' (stated included or not charged), 'excluded' (added on top), or 'unknown'.

    Judged per sentence that mentions VAT or tax, so "Tax included. Shipping calculated at
    checkout." reads as included (the second sentence is about shipping)."""
    if not quote or not found:
        return 'unknown'
    verdicts = set()
    for sentence in re.split(r'(?<=[.!;|\n])\s+', quote):
        if not VAT_WORD.search(sentence):
            continue
        if VAT_EXCLUDED.search(sentence):
            verdicts.add('excluded')
        elif VAT_INCLUDED.search(sentence):
            verdicts.add('included')
    if 'excluded' in verdicts:
        return 'excluded'
    return 'included' if 'included' in verdicts else 'unknown'


IDENTITY_WORDS = re.compile(r'(wi-?fi|cellular|\blte\b|\b[45]g\b|colou?r|black|white|blue|silver|gr[ae]y|gold|green|'
                            r'pink|purple|midnight|starlight|titanium|storage|\d+\s?(?:gb|tb)\b|\bram\b|model|'
                            r'generation|\bchip\b|\binch|\bsize\b)', re.IGNORECASE)
PREORDER = re.compile(r'(pre-?\s?order|preorder|coming soon|available soon|on backorder|backorder)', re.IGNORECASE)
MODEL_CODE = re.compile(r'\b(?:[A-Z]{4,5}[0-9][A-Z0-9]{0,6}|[A-Z]{2,3}[0-9][A-Z0-9]{2,6})\b')  # MLXY3, MD4A4QA


def preorder_marker(product, variant, evidence: Evidence, obs: Observation) -> str | None:
    """'Pre-order' on the product itself: its title, variant, tags or description, or within 200
    characters of the product title on a page read of the same product (not a site-wide menu)."""
    fields = ' '.join([product.title, variant.title, ' '.join(map(str, product.extra.get('tags', []))),
                       (product.description or '')[:600]])
    m = PREORDER.search(fields)
    if m:
        return m.group(0)
    head = normalize(product.title)[:30]
    for o in evidence.all():
        if o.kind != 'page' or o.shop_id != obs.shop_id or _path(o.url) != _path(product.url) or not head:
            continue
        text = normalize((o.meta or {}).get('visible_text', o.text))   # not what the page hides (#511)
        at = text.find(head)
        if at >= 0:
            m = PREORDER.search(text[max(0, at - 200):at + len(head) + 200])
            if m:
                return m.group(0)
    return None


# Page wording that says the item cannot be bought now, or that stock must be asked for (#474).
STOCK_DOUBT = re.compile(r'(check (?:for )?(?:the )?availability|(?:call|contact us|ask|whatsapp us|inquire) for '
                         r'(?:the )?(?:availability|stock)|out[- ]of[- ]stock|sold[- ]out|currently unavailable|'
                         r'available on request|غير متوفر|نفذ(?:ت)?\s+(?:الكمية|من المخزون)|نفدت?\s+الكمية)',
                         re.IGNORECASE)
# The same, as the value of the page's own availability label ("Availability: Out of stock"), anywhere on it.
STOCK_LABEL = re.compile(r'\b(?:availability|stock(?:\s+status)?)\s*[:：-]\s*(?:' + STOCK_DOUBT.pattern[1:-1] +
                         r'|unavailable|not available|on request)', re.IGNORECASE)
DOUBT_DENIED = re.compile(r'(\bif\b|\bwhen\b|\bonce\b|\bnot\b|\bnever\b)[^.!?\n]{0,15}$', re.IGNORECASE)
# Page wording that says the item can be bought now, against a structured "sold out" (#511).
STOCK_IN = re.compile(r'((?<!back )\bin[- ]stock\b|\bavailable now\b|(?<!غير )متوفر(?!\S))', re.IGNORECASE)
STOCK_IN_LABEL = re.compile(r'\b(?:availability|stock(?:\s+status)?)\s*[:：-]\s*(?:in[- ]stock|available(?!\s+on\s+request)|متوفر)\b',
                            re.IGNORECASE)
# Both stock states printed side by side ("In stock Out of stock"): a theme template whose shown half only the
# stylesheet picks (#511), so neither half is a statement.
STOCK_PAIR = re.compile(r'\bin[- ]stock\W{0,3}out[- ]of[- ]stock\b|\bout[- ]of[- ]stock\W{0,3}in[- ]stock\b',
                        re.IGNORECASE)
# A question on the page (#522): a sentence ending in a question mark, or one led by a question word ("Is the
# monitor currently in stock", "Do you have it in stock", "هل المنتج متوفر"). It asks; it states no stock.
QUESTION = re.compile(r'[^.!?؟\n]{0,120}[?؟]|(?:^|(?<=[.!]\s))(?:is|are|does|do you|can i|can you|will|when will|'
                      r'how (?:long|soon)|هل|متى)\b[^.!?؟\n]*', re.IGNORECASE | re.MULTILINE)


def _stock_page_text(meta: dict, fallback: str) -> str:
    """The page text that may be read as the shop's stock statement: its statement text (shown, outside FAQ,
    accordion and help blocks, #522), else its visible text (#511), else the text as read."""
    return meta.get('statement_text', meta.get('visible_text', fallback)) or ''


def _stock_texts(product, evidence: Evidence, obs: Observation) -> list[str]:
    """The visible page text read in this run for this product (#511): the capture's own page, and pages read
    of the same product URL at the same shop. Content the page hides (a ``hidden`` element, ``display:none``, a
    theme badge that is not switched on) is not a stock statement; a text with no separate visible copy recorded
    was read as shown. Nor are FAQ, accordion and help blocks, or questions anywhere on the page (#522)."""
    meta = obs.meta or {}
    texts = [_stock_page_text(meta, meta.get('page_text') or '')]
    texts += [_stock_page_text(o.meta or {}, o.text) for o in evidence.all()
              if o.kind == 'page' and o.shop_id == obs.shop_id and _path(o.url) in (_path(product.url), _path(obs.url))]
    return [STOCK_PAIR.sub(' ', normalize(QUESTION.sub(' ', t))) for t in texts if t]


def _stock_wording(product, texts: list[str], label: re.Pattern, phrase: re.Pattern, near_title: bool) -> str | None:
    """A stock label anywhere on the page, or stock wording within 250 characters of the product's title (not a
    site-wide menu or a related product) when ``near_title``."""
    # The product's name: its title without a " - Shop" suffix, and the structured name of its variants.
    names = [re.split(r'\s[-|–]\s', product.title or '')[0], *(v.title for v in product.variants)]
    heads = {normalize(n)[:30] for n in names if len(normalize(n)) >= 6}
    for text in texts:
        m = label.search(text)
        if m:
            return m.group(0)
        if not near_title:
            continue
        for head in heads:
            at = text.find(head)
            while at >= 0:
                window = text[max(0, at - 250):at + len(head) + 250]
                for m in phrase.finditer(window):
                    if not DOUBT_DENIED.search(window[:m.start()]):
                        return m.group(0)
                at = text.find(head, at + 1)
    return None


def stock_doubt(product, evidence: Evidence, obs: Observation) -> str | None:
    """Stock wording read in this run that contradicts a structured "in stock" (#474): in the product's own
    description, on the same capture's visible page text, or on a page read of the same product URL at the
    same shop. On a page, an availability label counts anywhere; other wording only near the product's title,
    and only for a single-variant product, whose page shows the one variant offered."""
    description = normalize(product.description or '')
    for m in STOCK_DOUBT.finditer(description):
        if not DOUBT_DENIED.search(description[:m.start()]):
            return m.group(0)
    return _stock_wording(product, _stock_texts(product, evidence, obs), STOCK_LABEL, STOCK_DOUBT,
                          len(product.variants) <= 1)


def stock_said_in(product, evidence: Evidence, obs: Observation) -> str | None:
    """Visible page wording read in this run that says in stock while the structured data says sold out (#511).
    Single-variant products only: on a page of several variants the label shows the selected one, which need
    not be the variant offered."""
    if len(product.variants) > 1:
        return None
    return _stock_wording(product, _stock_texts(product, evidence, obs), STOCK_IN_LABEL, STOCK_IN, True)


def description_for_other_model(obs: Observation, quote: str, offer_text: str) -> bool:
    """A 'new' statement taken from a product description that names another model code (a spec
    block copied from a different SKU on a multi-variant page) is not evidence for this variant."""
    if obs.kind != 'product' or obs.product is None or len(obs.product.variants) < 2:
        return False
    if contains_quote(offer_text, quote):
        return False  # the statement is in the title or the selected variant itself
    codes = set(MODEL_CODE.findall(obs.product.description or ''))
    own = offer_text.upper() + ' ' + ' '.join((v.sku or '').upper() for v in obs.product.variants)
    return bool(codes) and not any(code in own for code in codes)


POLICY_PATH = re.compile(r'polic|shipping|delivery|faq|terms|about|warranty|llm-context|meta\.json', re.IGNORECASE)


def condition_sources(evidence: Evidence, obs: Observation, cited: str | None, url: str) -> list[Observation]:
    """Where a 'new' quote may come from: the product observation itself, a page read of the same
    product URL at the same shop, or the same shop's policy pages (a shop-wide statement)."""
    sources = [obs]
    extra = evidence.get(cited)
    if extra is not None and extra.shop_id == obs.shop_id and extra.obs_id != obs.obs_id:
        same_product = _path(extra.url) == _path(url) or _path(extra.url) == _path(obs.url)
        if same_product or POLICY_PATH.search(extra.url):
            sources.append(extra)
    return sources


def _path(url: str) -> str:
    from urllib.parse import urlsplit
    return urlsplit(url or '').path.rstrip('/').lower()


def _amount_in(quote: str, amount: Decimal) -> bool:
    for m in MONEY_IN.findall(quote or ''):
        d = dec(m)
        if d is not None and d == amount:
            return True
    return False


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))
