"""Code checks on the facts a model states in its free-text summary (#414).

The offer cards are checked by ``app.scout.verify``; the summary a buyer reads first is the model's own
words. ``app.scout.agent.unsupported_amounts`` already checks money and free-delivery wording. This module
checks the other facts a summary can state about an offer:

* stock: "in stock", "available now", "متوفر";
* condition: "brand new", "it is new", "جديد"; "sealed", "unopened" or "مختوم" also needs sealed wording on
  that offer's own listing, since it says more than "new" (#476);
* identity: "exact match", "exactly the model you asked for", "the same model";
* price rank: "the cheapest", "lowest price", "cheaper than";
* specs and variant: a storage, RAM or screen figure, another unit figure (Hz, mAh, MP, W, nits, GHz)
  or a model tier word (Pro, Max, Plus, Ultra...) said of an offer; an OS edition ("Windows 11 Pro") is not a
  tier;
* connectivity and named features (#476): "Wi-Fi", "cellular", "LTE", "5G", "Wi-Fi version" (Wi-Fi only),
  "microphone", "ANC" or "noise cancelling", in English and Arabic, need the offer's own title, variant, met
  requirement quotes or description (features also its single-variant page text), or a Samsung tablet model
  code whose last digit says Wi-Fi only (0) or cellular (5-8); a 5G claim is also met by a 5G-only model;
* the recommendation, for a seller outside the shop directory (#438): "the best price", "the cheapest",
  "I recommend", "the best offer" or "go with" said of the buyer's listing from an unreviewed seller. Such an
  offer is never the recommendation, so a price rank or a recommendation about it is never supported.

Each claim is bound to the offers it is about: the shops named in the same clause or sentence, else the
shops named in the sentence before ("Alpha has it. It is in stock."). A claim that names no shop must hold
for every offer shown when it says "all", "both" or "every", and for at least one offer otherwise. A
negated or hedged statement ("I could not verify it is new", "check that it is in stock") states nothing
and is never flagged; a hypothetical spec in advice ("if you need 512GB, ...") or a figure the buyer
asked for ("you asked for 512GB") is not said of an offer.

A spec, connectivity or feature term the buyer's own request states ("MacBook Air", "Wi-Fi", "not the 165Hz
version") is the buyer's words, not a claim the model added (#512). It is flagged only when an offer it is said of
states a conflicting value of the same kind: another storage, RAM, screen or unit figure, a near or different
model without that tier, or Wi-Fi only against cellular. Stock, condition, identity and price rank are always
checked: a buyer asking for a "new" phone never makes the model's "it is new" true.

The check only removes: when a claim is unsupported, the caller replaces the summary with the
deterministic one built from the checked cards. It never edits the model's words. English is checked in
full; Arabic and Arabizi wording is checked for stock, "new", "sealed", "cheapest", Wi-Fi and features.
"""
from __future__ import annotations

from decimal import Decimal
import re

from app.scout.evidence import Evidence
from app.scout.verify import (FIVE_G_ONLY, buyer_terms, GB, NEW_MARKETING, CheckedOffer, currency_amounts, max_is_tier,
                              storage_values, tier_words)

SHOWN = ('best', 'alternative')

# ---- claim wording ---------------------------------------------------------------------------
STOCK = re.compile(r"(\bin[- ]stock\b|\bavailable (?:now|today|to (?:order|buy)|for (?:immediate )?(?:delivery|pickup))\b|"
                   r"\b(?:is|are|it's|they're)\s+(?:currently\s+|still\s+|both\s+|all\s+)?available\b(?!\s+(?:in|on|with)\b)|"
                   r"\bready to ship\b|\bships? (?:today|immediately)\b|"
                   r"(?<!غير )(?<!مش )متو[فا]ر(?:ة|ين)?|\bm[ie]tw?a?ff?ar\w*|\bmawjou?d\w*)", re.IGNORECASE)
NEW = re.compile(r"(\bbrand[- ]new\b|\bnew in (?:the )?box\b|"
                 r"\bcondition\s*[:=-]?\s*new\b|\bnew condition\b|"
                 r"\b(?:is|are|it's|they're|be|listed as|sold as|marked(?: as)?|tagged(?: as)?|labell?ed(?: as)?)\s+"
                 r"(?:also\s+|both\s+|all\s+)?[\"“'‘]?new\b|"
                 r"[\"“‘]new[\"”’]|"   # a quoted "New", the shop's tag repeated as a condition (#610 S07)
                 r"\b(?:has|have|sells?|offers?)\s+(?:it|them|one)\s+new\b|"
                 r"(?<!ال)جديد(?:ة)?|\bjdide?\b)", re.IGNORECASE)
EXACT = re.compile(r"(\bexact(?:ly)?[- ](?:match(?:es|ing)?|model|one|product|item|version|variant|configuration|spec\w*)\b|"
                   r"\bmatch(?:es)?\s+(?:your (?:request|search)\s+)?exactly\b|"
                   r"\bexactly\s+(?:what you|the (?:one|model|phone|laptop|tablet|monitor|item|product|configuration))\b|"
                   r"\bidentical\b|\bthe same (?:model|product|configuration|variant)\b|"
                   r"نفس\s+(?:الموديل|الطراز|المنتج)|مطابق(?:ة)?)", re.IGNORECASE)
CHEAPEST = re.compile(r"(\bcheapest\b|\blowest[- ](?:price[ds]?|priced?|cost)\b|\blowest\s+(?:listed\s+)?price\b|"
                      r"\bleast expensive\b|\bbest price\b|(?:ال)?[أا]رخص|\bar5as\b|\barkha[s9]\b)", re.IGNORECASE)
# Recommendation wording. Checked only against offers from sellers outside the shop directory (#438); for a
# directory shop it is not a checked claim (residual risk R1 in docs/threat-model.md).
RECOMMEND = re.compile(r"(\brecommend\w*|\bbest (?:offer|deal|option|choice|buy|bet|pick|value)\b|\btop pick\b|"
                       r"\bgo (?:with|for)\b|\bworth (?:it|buying)\b|\bgood deal\b|\bgreat deal\b|"
                       r"(?:أنصح|ننصح|أفضل\s+عرض|افضل\s+عرض)|\bansa7\w*|\ba7san\s+(?:3ard|offer|deal)\b)", re.IGNORECASE)
CHEAPER_THAN = re.compile(r"\b(?:cheaper|less expensive|lower[- ]priced)\s+than\b", re.IGNORECASE)
# "Found" wording: the reply says a shop has the product the buyer asked for (#610 S13: "I found the <model> at <shop>"
# while the card said the listing is another tier). Checked only when the clause names the requested product.
FOUND = re.compile(r"(\b(?:i|we)\s+(?:have\s+)?(?:found|located|got)\b|\bfound\s+(?:the|an?|it|one|you|your)\b|"
                   r"\bhere(?:'s|’s| is)\s+the\b|\b(?:has|have|carr(?:y|ies)|sells?|stocks?|lists?)\s+(?:the|your)\b|"
                   r"(?<!\w)(?:لقيت|لقينا|وجدت|وجدنا|عثرت)(?!\w)|\bla2[ae]?[iy]?t\w*|\bl2[ei]t\w*|\b3and(?:o|on|a|hon)\b)",
                   re.IGNORECASE)
# Words that make a "found" clause about a similar or other listing, not the requested product.
NEAR_WORDS = re.compile(r"(\bsimilar\b|\bclose(?:st)?\b|\balternatives?\b|\binstead\b|\bdifferent\b|\banother\b|"
                        r"\bother\b|\brelated\b|\bolder\b|\bnewer\b|\bversion of\b|\bvariant of\b|\bnearest\b|"
                        r"شبيه|مشابه|بديل|(?<!\w)غير(?!\w)|\btani\b|\bmetl\w*|\bshi metl\w*)", re.IGNORECASE)
# Calling a listing another model or no option (#610 C09: the reply called its own exact picks "a different model").
NOT_IT = re.compile(r"(\b(?:is|are|it's|they're)?\s*(?:a|an)?\s*different\s+(?:model|product|phone|laptop|tablet|"
                    r"monitor|item|variant|version)\b|\bnot an option\b|\bnot the (?:same|right|requested) model\b)",
                    re.IGNORECASE)
# Words that make a statement a denial, a doubt or advice to check, not a claim.
HEDGE = re.compile(r"(\bnot\b|n't\b|\bno\b|\bnever\b|\bcannot\b|\bunable\b|\bunclear\b|\bunknown\b|\bunconfirmed\b|"
                   r"\bunverified\b|\bwhether\b|\bif\b|\bverify\b|\bconfirm\b|\bcheck\b|\bask\b|\bmay\b|\bmight\b|"
                   r"\bcould\b|\bprobably\b|\blikely\b|\bseems?\b|\bappears?\b|\bonly if\b|"
                   r"\bmish\b|\bmesh\b|\bmsh\b|\bma\b|(?<!\w)(?:مش|غير|لا|ما|لم|ليس)(?!\w))", re.IGNORECASE)
HEDGE_AFTER = re.compile(r"^[^.;,]{0,30}?\b(?:not (?:confirmed|stated|verified|published|clear)|unconfirmed|unverified|"
                         r"unknown|to be confirmed|tbc)\b", re.IGNORECASE)
ALL_WORDS = re.compile(r"(\ball\b|\bboth\b|\bevery\b|\beach\b|\bthey\b|\bthese\b|\bthose\b|كل|الاثنين|\bt[e]?nayn\w*)",
                       re.IGNORECASE)
# A clause that talks about what the buyer asked for or might want, not about an offer.
ADVICE = re.compile(r"(\bif\b|\bconsider\b|\blook for\b|\bwait for\b|\byou (?:asked|wanted|want|need|requested|prefer|"
                    r"could|might|may)\b|\byour request\b|\brequested\b|\blooking for\b|\binstead of\b|"
                    r"\bnone\b|\bno shop\b|\bnot (?:found|available|listed)\b|\bcouldn't find\b|\bcould not find\b)",
                    re.IGNORECASE)
CLAUSE_SPLIT = re.compile(r"\s*(?:;|,\s*(?:but|while|whereas|and|although)\b|\s(?:but|while|whereas|although)\s|"
                          r"\s-\s)\s*", re.IGNORECASE)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?؟])\s+|\n+")
UNIT = re.compile(r"(\d{2,5}(?:\.\d)?)\s?(hz|mah|mp|nits|ghz|w)\b", re.IGNORECASE)
# Screen sizes, phones included ("6.7-inch"); verify.INCH reads only two-digit sizes for identity checks.
INCH = re.compile(r'(?<![\d.])(\d{1,2}(?:\.\d)?)\s?(?:-?\s?inch(?:es)?\b|in\b(?!\s+(?:stock|black|white|blue|the|a)\b)|"|”|\'\')',
                  re.IGNORECASE)
TIER = re.compile(r"(?<![A-Za-z])(Pro|PRO|Max|MAX|Plus|PLUS|Ultra|ULTRA|Mini|MINI|mini|Lite|LITE|FE|Air|AIR|Edge|EDGE)"
                  r"(?![A-Za-z])|(?<=[A-Za-z0-9])\+(?![\d+])")

# "Sealed" says more than "new": it needs sealed wording on that offer's own page (#476).
SEALED = re.compile(r"(\bfactory[- ]sealed\b|\bsealed\b|\bunopened\b|مختوم(?:ة)?|\bmakhtoum\w*)", re.IGNORECASE)
SEAL_DENIED = re.compile(r"(\bnot\b|\bno\b|\bnever\b|n't\b|\bbroken\b|\bopened\b|غير|مش)[^.!?\n]{0,15}$", re.IGNORECASE)
# Connectivity and named features said of an offer (#476). A "Wi-Fi version" says Wi-Fi only.
WIFI_ONLY = re.compile(r"(\bwi-?fi[- ]only\b|\bwi-?fi\s+(?:version|model|variant|edition)\b|"
                       r"(?:نسخة|موديل|إصدار|اصدار)\s+(?:ال)?(?:واي\s?فاي|wi-?fi)|(?:واي\s?فاي|wi-?fi)\s+فقط)",
                       re.IGNORECASE)
WIFI = re.compile(r"(\bwi-?fi\b|\bwlan\b|واي\s?فاي)", re.IGNORECASE)
CELLULAR = re.compile(r"(\bcellular\b|\blte\b|\b4g\b|\b5g\b|خلوي|\bsim\b)", re.IGNORECASE)
CELLULAR_CLAIM = re.compile(r"(\bcellular\b|\blte\b|\b4g\b|خلوي)", re.IGNORECASE)
FIVE_G = re.compile(r"\b5g\b", re.IGNORECASE)
# Samsung tablet model codes: the last digit is 0 for Wi-Fi only and 5-8 for LTE or 5G (SM-X210, SM-T505).
SAMSUNG_TAB = re.compile(r"\bSM-?[XTP]\d{2}(\d)[A-Z]{0,3}\b", re.IGNORECASE)
FEATURES = {
    'microphone': re.compile(r"(\bmic(?:rophones?|s)?\b|ميكروفون|مايك)", re.IGNORECASE),
    'noise cancelling': re.compile(r"(\banc\b|\b(?:active\s+)?noise[- ]cancel\w*|(?:عزل|إلغاء|الغاء)\s+(?:ال)?ضوضاء)",
                                   re.IGNORECASE),
}
# An operating-system edition ("Windows 11 Pro") is not a device tier (#476).
OS_EDITION = re.compile(r"\bwindows\s*(?:\d{1,2}\s*)?$", re.IGNORECASE)


# A storage figure that is a limit or an upgrade path, not the item's own capacity (#608 review).
EXPANSION = re.compile(r"(?:\bexpandable|\bextendable|\bupgrad(?:e)?able|\bexpand(?:s|ing)?|\bmicro\s?-?sd(?:xc|hc)?\b|"
                       r"\bsd\s?card|\bmemory card|\bcard slot|\bsupports?|\bmax(?:imum)?\.?|\bup to)"
                       r"[^|,;()\d]{0,25}\d{1,4}\s?(?:gb|tb)\b", re.IGNORECASE)


# ---- what each offer is known to be ----------------------------------------------------------
class _Facts:
    def __init__(self, offer: CheckedOffer, evidence: Evidence | None, request_text: str):
        self.offer = offer
        quotes = ' | '.join(r.get('quote') or '' for r in offer.requirements if r.get('status') == 'met')
        own = f'{offer.title} | {offer.variant} | {quotes}'   # the variant itself: never a sibling's options
        self.gb = storage_values(own)
        self.tiers = tier_words(own) | {w.lower() for w in re.findall(r'[A-Za-z]+', own)} & {'air', 'slim'}
        obs = evidence.get(offer.evidence[0]['obs']) if evidence is not None and offer.evidence else None
        described = ''
        if obs is not None:
            described = (obs.product.description or '') if obs.product is not None else obs.text
        # A description's memory figure counts (titles often omit the RAM) unless it also names other
        # configurations, the same rule as verify.identity_conflicts.
        in_description = storage_values(described)
        if in_description and in_description <= (self.gb | storage_values(request_text)):
            self.gb |= in_description
        # The capacities the item itself has, for a minimum ("at least 512 GB", #608 review): a card-slot limit or an
        # upgrade ceiling ("microSD up to 1TB", "expandable to 2TB") is not the item's storage.
        self.fixed_gb = storage_values(EXPANSION.sub(' ', own))
        # Sealed wording, connectivity and named features (#476): the listing's own text and description;
        # features also from the same capture's page text (a single-variant page's spec table).
        page = ''
        if obs is not None and obs.product is not None and len(obs.product.variants) <= 1:
            page = (obs.meta or {}).get('page_text') or ''
        skus = ''
        if obs is not None and obs.product is not None:
            skus = ' '.join(v.sku or '' for v in obs.product.variants if v.title == offer.variant)
        self.listing = f'{own} | {described} | {skus}'
        self.sealed = any(not SEAL_DENIED.search(text[max(0, m.start() - 30):m.start()])
                          for text in (self.listing, page) for m in SEALED.finditer(text))
        codes = {m.group(1) for m in SAMSUNG_TAB.finditer(self.listing)}
        self.wifi_only = codes == {'0'} or (not codes and bool(WIFI.search(self.listing))
                                            and not CELLULAR.search(self.listing))
        self.wifi = bool(WIFI.search(self.listing)) or '0' in codes
        self.cellular = bool(CELLULAR.search(self.listing)) or bool(codes - {'0'})
        self.five_g = bool(FIVE_G.search(self.listing)) or bool(FIVE_G_ONLY.search(f'{offer.title} {offer.variant}'))
        self.features = {name for name, rx in FEATURES.items() if rx.search(self.listing) or rx.search(page)}
        # Screen size and other unit figures may also come from the listing's own description.
        self.inch = {float(x) for x in INCH.findall(own + ' | ' + described)}
        self.units = {(Decimal(n).normalize(), u.lower()) for n, u in UNIT.findall(own + ' | ' + described)}


# Words just before a term that make it an exclusion, not a claim: "not the 165Hz version", "mesh el 4G".
EXCLUDED = re.compile(r"(\bnot\b|n't\b|\bno\b|\bnever\b|\bwithout\b|\binstead of\b|\brather than\b|\bexcept\b|"
                      r"\bmish\b|\bmesh\b|\bmsh\b|(?<!\w)(?:مش|غير|ليس|بدون)(?!\w))[^.;,!?]{0,30}$", re.IGNORECASE)


# A storage or memory figure stated as a minimum: "at least 512 GB", "16 GB or more", "512GB+" (#608).
MIN_BEFORE = re.compile(r"(\bat least|\bminimum(?: of)?|\bmin\.?|\bno less than|\bstarting (?:at|from)|"
                        r"(?:≥|>=))\s*(?:\d{1,4}\s?(?:gb|tb)\s*(?:of\s+)?(?:ram|memory)?\s*(?:and|&|,|/)\s*)?$",
                        re.IGNORECASE)
MIN_AFTER = re.compile(r"^(?:\s?(?:ram|ssd|storage|memory))?\s*(?:or (?:more|higher|above|bigger|larger)\b|\+(?!\d))",
                       re.IGNORECASE)


# ---- what the buyer's own request states (#512) ----------------------------------------------
TIER_ASKED = re.compile(r"(?<![A-Za-z])(pro|max|plus|ultra|mini|lite|fe|air|edge)(?![A-Za-z])"
                        r"|(?<=[A-Za-z0-9])\+(?![\d+])", re.IGNORECASE)


class _Asked:
    """The spec, connectivity and feature terms the buyer's request itself states."""

    def __init__(self, text: str):
        self.gb = storage_values(text)
        self.inch = {float(x) for x in INCH.findall(text)}
        self.units = {(Decimal(n).normalize(), u.lower()) for n, u in UNIT.findall(text)}
        self.tiers = {('plus' if m.group(0) == '+' else m.group(0).lower()) for m in TIER_ASKED.finditer(text)
                      if m.group(0).lower() != 'max' or max_is_tier(text, m.start(), m.end())}
        self.wifi_only = bool(WIFI_ONLY.search(text))
        self.wifi = bool(WIFI.search(text))
        self.cellular = bool(CELLULAR_CLAIM.search(text))
        self.five_g = bool(FIVE_G.search(text))
        self.features = {name for name, rx in FEATURES.items() if rx.search(text)}

    def has_inch(self, size: float) -> bool:
        return any(abs(size - s) < (0.95 if size >= 10 else 0.25) for s in self.inch)


def _names(*names: str | None) -> list[str]:
    return [n for n in set(names) if n and len(n) >= 3]


def _shop_names(offers: list[CheckedOffer], shops: dict | None) -> dict[str, list[str]]:
    """Shop key -> the names a summary may use for it: every offer's shop, and every directory shop."""
    out: dict[str, list[str]] = {}
    for o in offers:
        out.setdefault(o.shop_id or o.shop, [])
        out[o.shop_id or o.shop] += _names(o.shop, o.shop_id)
    for sid, shop in (shops or {}).items():
        out.setdefault(sid, [])
        out[sid] += _names(sid, getattr(shop, 'name', None))
    return out


def _named(text: str, names: dict[str, list[str]]) -> list[tuple[int, str]]:
    """(position, shop key) for every shop named in the text."""
    out = []
    for key, aliases in names.items():
        hits = [m.start() for a in aliases for m in re.finditer(r'(?<!\w)' + re.escape(a) + r'(?!\w)', text,
                                                                 re.IGNORECASE)]
        if hits:
            out.append((min(hits), key))
    return out


def shop_namer(offers: list[CheckedOffer], shops: dict | None):
    """A test for "this text names a shop" (one with a checked offer, or any directory shop), by the same names the
    claim check uses. For ``agent.salvaged``: a sentence that names its own shop does not lean on the one before it."""
    names = _shop_names(offers, shops)
    return lambda text: bool(_named(text or '', names))


def _group(found: list[tuple[int, str]], offers: list[CheckedOffer]) -> list[list[CheckedOffer]]:
    """The checked offers of each named shop: a claim about a shop holds when one of that shop's offers
    supports it. A shop named without any checked offer gets an empty group, so no claim about it holds."""
    return [[o for o in offers if (o.shop_id or o.shop) == key] for key in dict.fromkeys(k for _, k in found)]


def _hedged(clause: str, start: int, end: int) -> bool:
    return bool(HEDGE.search(clause[:start]) or HEDGE_AFTER.search(clause[end:]))


def _holds(groups: list[list[CheckedOffer]] | None, shown: list[CheckedOffer], everyone: bool, test,
           pool: list[CheckedOffer] | None = None) -> bool:
    """Named shops: each needs one offer that passes. Unnamed "all/both": every offer shown passes.
    Otherwise: at least one checked offer (``pool``, default the offers shown) passes."""
    if groups:
        return all(any(test(o) for o in g) for g in groups)
    if everyone:
        return bool(shown) and all(test(o) for o in shown)
    return any(test(o) for o in (shown if pool is None else pool))


def _cheapest(offer: CheckedOffer, offers: list[CheckedOffer]) -> bool:
    """The offer has the lowest USD price among the shown offers of its tier, or among all shown offers."""
    if offer.price is None or (offer.currency or '').upper() != 'USD' or offer.outside_directory:
        return False   # an unreviewed seller's listing is never "the best price" (#438)
    priced = [o for o in offers if o.tier in SHOWN and o.price is not None and (o.currency or '').upper() == 'USD']
    same_tier = [o.price for o in priced if o.tier == offer.tier]
    return offer.price <= min([o.price for o in priced] or [offer.price]) or (
        offer.tier in SHOWN and offer.price <= min(same_tier or [offer.price]))


def _usd(o: CheckedOffer) -> Decimal | None:
    return o.price if o.price is not None and (o.currency or '').upper() == 'USD' else None


# Wording that says a sentence describes which configurations a product line has, not one offer (#608).
LINEUP = re.compile(r"(\bconfigurations?\b|\bnever (?:made|came|shipped|sold)\b|\bdo(?:es)?(?:n't| not) exist\b|"
                    r"\bno such\b|\bis (?:only )?(?:made|sold|offered) (?:only )?(?:with|in)\b)", re.IGNORECASE)
# Words that point at the offers shown, or (after a shop sentence) at one of them: such a sentence is about an offer.
OFFER_REF = re.compile(r"(\bboth\b|\beach\b|\ball (?:three|two|four|of them)\b|\bthese\b|\bthose\b|\beither\b|"
                       r"\bneither\b|\balternatives?\b|\boffers?\b|\blistings?\b|\bpicks?\b|\bthis one\b|"
                       r"\bthe one\b|\bshown\b|\babove\b|\bbelow\b)", re.IGNORECASE)
PRONOUN = re.compile(r"\b(?:it|its|it's|they|their|them|this|that)\b", re.IGNORECASE)


def lineup_sentence(sentence: str, named: bool, carried) -> bool:
    """In an "impossible" answer (#608): a sentence that explains which configurations the product line has ("The
    512 GB version has 8 GB of RAM; the 1 TB and 2 TB versions have 16 GB"). Its storage, size, unit and tier figures
    describe the product line, not an offer, so they are not spec claims. It must name no shop and no amount and point
    at no offer shown ("both alternatives", "the listing"). Before any shop sentence that is enough; after one it also
    needs line-up wording ("configurations", "never made") and no pronoun, which would point back at that shop's offer.
    Feature, connectivity, stock, condition, identity and price-rank wording in it is always checked."""
    if named or currency_amounts(sentence) or OFFER_REF.search(sentence):
        return False
    if carried is None:
        return True
    return bool(LINEUP.search(sentence)) and not PRONOUN.search(sentence)


def unsupported_claims(message: str, offers: list[CheckedOffer], request: dict,
                       evidence: Evidence | None = None, shops: dict | None = None,
                       status: str | None = None) -> list[str]:
    """Stock, condition, identity, price-rank and spec statements in the summary that the checked offers of
    this run do not support. Returns the offending phrases (empty when every claim is supported).

    ``shops`` is the shop directory: a claim about a directory shop with no checked offer is unsupported.
    ``status`` is the answer's status: an "impossible" answer may explain the configurations a product line has
    (``lineup_sentence``) without those figures being read as claims about an offer (#608)."""
    names = _shop_names(offers, shops)
    request_text = buyer_terms(request).text   # in a conversation: the brief's words, never Scout's (#582)
    facts = {id(o): _Facts(o, evidence, request_text) for o in offers}
    asked = _Asked(request_text)
    wanted = _content_words(request_text)   # the requested product's words, for "found" claims
    shown = [o for o in offers if o.tier in SHOWN]
    bad: list[str] = []
    carried: list[list[CheckedOffer]] | None = None   # shops named in the previous sentence
    for sentence in SENTENCE_SPLIT.split(message or ''):
        if not sentence.strip():
            continue
        sentence_named = _named(sentence, names)
        sentence_groups = _group(sentence_named, offers) if sentence_named else carried
        lineup = status == 'impossible' and lineup_sentence(sentence, bool(sentence_named), carried)
        for clause in CLAUSE_SPLIT.split(sentence):
            if not clause.strip():
                continue
            named = _named(clause, names)
            groups = _group(named, offers) if named else sentence_groups
            everyone = bool(ALL_WORDS.search(clause))

            def check(rx, test, label):
                for m in rx.finditer(clause):
                    if _hedged(clause, m.start(), m.end()):
                        continue
                    if rx is NEW and NEW_MARKETING.search(clause[m.start():m.end() + 25]):
                        continue   # "they are new models": the range, not this item's condition
                    if not _holds(groups, shown, everyone, test, offers):
                        bad.append(f'{label}: "{m.group(0).strip()}"')

            check(STOCK, lambda o: o.in_stock is True, 'stock')
            check(NEW, lambda o: o.condition == 'new', 'condition')
            check(SEALED, lambda o: o.condition == 'new' and facts[id(o)].sealed, 'condition')
            check(EXACT, lambda o: o.identity == 'exact', 'identity')
            bad += _found_problems(clause, groups, shown, offers, everyone, facts, asked, wanted, names)
            for m in CHEAPEST.finditer(clause):
                if _hedged(clause, m.start(), m.end()):
                    continue
                if not _holds(groups, [o for o in shown if _usd(o) is not None], False,
                              lambda o: _cheapest(o, offers)):
                    bad.append(f'price rank: "{m.group(0).strip()}"')
            for m in RECOMMEND.finditer(clause):
                if _hedged(clause, m.start(), m.end()):
                    continue
                if not _holds(groups, shown, everyone, lambda o: not o.outside_directory, offers):
                    bad.append(f'recommendation: "{m.group(0).strip()}"')
            for m in CHEAPER_THAN.finditer(clause):
                if _hedged(clause, m.start(), m.end()):
                    continue
                before = [o for g in _group([n for n in named if n[0] < m.start()], offers) for o in g]
                after = [o for g in _group([n for n in named if n[0] > m.end()], offers) for o in g]
                if before and after and not all(_usd(a) is not None and _usd(b) is not None and _usd(a) < _usd(b)
                                                and not a.outside_directory for a in before for b in after):
                    bad.append(f'price rank: "{m.group(0).strip()}"')
            if ADVICE.search(clause):
                continue   # a figure in advice or about the request is not said of an offer
            # A line-up sentence's figures are about the product line; its features are still checked (#608).
            bad += _spec_problems(_without_shop_names(clause, names), groups, shown, offers, everyone, facts,
                                  asked, figures=not lineup)
        carried = _group(sentence_named, offers) if sentence_named else carried
    return list(dict.fromkeys(bad))


# Wording that says an offer has or can do something, in English, Arabic and Arabizi.
ASSERTS = re.compile(r"(\bhas\b|\bhave\b|\bcomes? with\b|\bincludes?\b|\bsupports?\b|\bhandles?\b|\benough\b|\bgood\b|"
                     r"\bgreat\b|\bfine\b|\bperfect\b|\bideal\b|\bsuit(?:s|able|ed)\b|\bworks?\b|\bmeets?\b|\bcovers?\b|"
                     r"\bcan\b|\bwill\b|\boffers\b|\bfeatures\b|\blets\b|\bdoes\b|"
                     r"\bby[ei]kf[ei]\w*|\bbikaff?[ei]\w*|\bmn[ie]7\w*|\bmni7\w*|\bmn[ei]h\b|\bmumtaz\w*|\bmn[ae]seb\w*|"
                     r"\bbynes[ae]b\w*|\bbyenfa3\w*|\bbyed3am\w*|\bbya3mel\w*|\bbt?ezbat\w*|\bbyezbat\w*|\b3and[oa]\b|"
                     r"يكفي|بيكفي|منيح|ممتاز|مناسب|بيناسب|يناسب|يدعم|بيدعم|عنده|مزود)", re.IGNORECASE)
# Anything in a clause that denies, doubts or only talks about what a page says: such a clause claims nothing.
DENIES = re.compile(r"(\bdoes(?:n't| not)\b|\bno word\b|\bunproven\b|\bask\b|\b(?:not|isn't|aren't)\b|"
                    r"\bma\s?b?t?[yi]?e?zko?r\w*|\bmesh m2akkad\w*|\bmesh\b|\bmish\b|\bma\b|"
                    r"(?<!\w)(?:لا|ما|مش|غير|لم|ليس|ليست)(?!\w))", re.IGNORECASE)
# General advice or the buyer's request said again: about no offer.
GENERAL = re.compile(r"(\bany\b|\bmost\b|\bneeds?\b|\bsince you\b|\byou (?:asked|want\w*|need\w*|will)\b|^\s*for your\b|"
                     r"^\s*an? (?!\w+ from\b))", re.IGNORECASE)
PREFACE = re.compile(r"^\s*(?:no (?:worries|problem)|if [^,]{0,60})\s*,\s*", re.IGNORECASE)
TURNS = re.compile(r"\s*(?:,?\s*\bthough\b|\bbas\b|(?<!\w)(?:بس|لكن)(?!\w))\s*", re.IGNORECASE)
_REQUIREMENT_STOP = frozenset("""a an the and or of for to in on with at is be must has have my your new good la lal li el l w
ma3 men bi b 3al while when support supports capable suitable phone phones smartphone mobile laptop laptops tablet tablets
monitor monitors screen headphone headphones headset earbud earbuds telephone telefon telefonet device model android ram
storage ssd price usd في من على مع عن و أو او لل هاتف تلفون لابتوب شاشة سماعات جهاز تابلت""".split())
_WORDS = re.compile(r"[a-z0-9]+(?:['-][a-z0-9]+)*|[\u0600-\u06ff]+", re.IGNORECASE)


def _content_words(text: str) -> set[str]:
    """The words of a requirement or a clause that carry its meaning; a plural counts as its singular, and an Arabic
    word as the word without its attached particle and article."""
    words = set()
    for w in _WORDS.findall((text or '').lower()):
        if not w.isascii():
            bare = re.sub(r'^(?:و|ف)?(?:لل|بال|كال|ال|ل|ب)(?=\w{3})', '', w)
            w = w if w in _REQUIREMENT_STOP else bare
        if w in _REQUIREMENT_STOP or len(w) < 2:
            continue
        words.add(w[:-1] if len(w) > 3 and w.isascii() and w.endswith('s') and not w.endswith('ss') else w)
    return words


def model_tokens(text: str) -> set[str]:
    """Words that name a model: a letter and a digit together ("a07", "r50i")."""
    return {w for w in re.findall(r'[a-z0-9]+', (text or '').lower())
            if re.search(r'[a-z]', w) and re.search(r'\d', w) and not re.fullmatch(r'\d+(?:gb|tb|hz|mp|mah|w|g|k)', w)}


def unknown_requirement_claims(message: str, offers: list[CheckedOffer], shops: dict | None = None) -> list[str]:
    """Statements that an offer meets a requirement the checker left "unknown" for it (#665: the chat recommended a
    phone as "byekfe la video calls" while its card said video calls were not confirmed). Only for the chat, whose
    rejected replies are shortened or rewritten instead of replaced whole.

    Deliberately narrow: wording it misses is answered by code's own line (``agent.unconfirmed_note``). A clause is a
    claim when it asserts something, denies and doubts nothing, and holds the requirement's own words (all of them, or
    at least two and half; a requirement with fewer than two such words is not checked). It is unsupported when the
    requirement is unknown for every shown offer of the shop it is said of (of every shop, when none is named) and
    those words are not in a title or a proved quote."""
    names = _shop_names(offers, shops)
    shown = [o for o in offers if o.tier in SHOWN]
    bad: list[str] = []
    carried: list[list[CheckedOffer]] | None = None
    for sentence in SENTENCE_SPLIT.split(message or ''):
        if sentence.rstrip().endswith(('?', '؟')):
            continue
        sentence_named = _named(sentence, names)
        sentence_groups = _group(sentence_named, shown) if sentence_named else carried
        for part in CLAUSE_SPLIT.split(PREFACE.sub('', sentence)):
            for clause in TURNS.split(part):
                if not ASSERTS.search(clause) or HEDGE.search(clause) or DENIES.search(clause) \
                            or GENERAL.search(clause) or ADVICE.search(clause):
                    continue
                named = _named(clause, names)
                groups = _group(named, shown) if named else sentence_groups
                if not groups:   # no shop: only a sentence that names a shown model is about an offer
                    models = model_tokens(sentence)
                    groups = [g for g in ([o for o in shown if models & model_tokens(o.title)],) if g]
                said = _content_words(clause)
                for group in groups:
                    by_name: dict[frozenset, list[tuple[CheckedOffer, dict]]] = {}
                    for o in group:
                        for r in o.requirements:
                            words = frozenset(_content_words(r.get('requirement') or ''))
                            if len(words) >= 2 and not r.get('covered_elsewhere'):
                                by_name.setdefault(words, []).append((o, r))
                    for words, rows in by_name.items():
                        shared = words & said
                        if not (words <= said or len(shared) >= 2 and 2 * len(shared) >= len(words)) \
                                or any(r.get('status') != 'unknown' for _, r in rows):
                            continue
                        own = set().union(*(_content_words(f'{o.title} {o.variant} ' + ' '.join(
                            x.get('quote') or '' for x in o.requirements if x.get('status') == 'met')) for o, _ in rows))
                        if not shared <= own:
                            bad.append(f'not confirmed for that offer: "{rows[0][1]["requirement"]}"')
        carried = sentence_groups if sentence_named else carried
    return list(dict.fromkeys(bad))


_FIGURE_WORD = r'\d*(?:gb|tb|ssd|ram|hz|mah|mp|inch|inches|in|model|version|variant|configuration|option)'


def _found_problems(clause: str, groups, shown: list[CheckedOffer], offers: list[CheckedOffer], everyone: bool,
                    facts: dict, asked: _Asked, wanted: set[str], names: dict[str, list[str]]) -> list[str]:
    """Identity said in other words than "exact match" (#610 S13, C09):

    * "found" / "has the" / "لقيت" with the requested product's words (at least two of them), said of a shop whose
      offers are all near or different matches (or not shown): the card says it is not that product. A clause about
      a similar listing ("a similar model", "instead"), a hedged one, or one that names the listing's own figures or
      tier rather than the requested ones ("Alpha has the X 128GB" for a 256GB request) is not this claim;
    * "a different model" / "not an option" said of an exact best pick, bound by its shop or its model code."""
    problems: list[str] = []
    f = lambda o: facts[id(o)]   # noqa: E731
    clean = _without_shop_names(clause, names)

    def describes_own(o) -> bool:
        own_gb = {g for g in storage_values(clean) if g in f(o).gb and g not in asked.gb}
        tiers = {('plus' if m.group(0) == '+' else m.group(0).lower()) for m in TIER.finditer(clean)}
        return bool(own_gb or (tiers & f(o).tiers) - asked.tiers)

    shared = _content_words(clean) & wanted
    # The requested product is named: two shared words, one of them a name rather than a figure, unit or generic word
    # ("512 GB model" alone names no product, #608).
    if len(shared) >= 2 and any(re.search(r'[a-z؀-ۿ]', w) and not re.fullmatch(_FIGURE_WORD, w)
                                for w in shared) and not NEAR_WORDS.search(clause):
        for m in FOUND.finditer(clause):
            if _hedged(clause, m.start(), m.end()):
                continue
            if not _holds(groups, shown, everyone,
                          lambda o: (o.identity == 'exact' and o.tier in SHOWN) or describes_own(o), offers):
                problems.append(f'identity: "{m.group(0).strip()}"')
            break
    for m in NOT_IT.finditer(clause):
        if _hedged(clause, m.start(), m.end()):
            continue
        bound = groups
        if not bound:
            models = model_tokens(clause)
            bound = [[o for o in shown if models & model_tokens(o.title)]] if models else []
            bound = [g for g in bound if g]
        if bound and not _holds(bound, shown, False, lambda o: not (o.identity == 'exact' and o.tier == 'best')):
            problems.append(f'identity: "{m.group(0).strip()}"')
    return problems


def _without_shop_names(text: str, names: dict[str, list[str]]) -> str:
    """A shop's own name ("iStore Pro") is not a tier or spec claim."""
    for aliases in names.values():
        for name in aliases:
            text = re.sub(r'(?<!\w)' + re.escape(name) + r'(?!\w)', ' ', text, flags=re.IGNORECASE)
    return text


def _spec_problems(clause: str, groups, shown: list[CheckedOffer], offers: list[CheckedOffer], everyone: bool,
                   facts: dict, asked: _Asked | None = None, figures: bool = True) -> list[str]:
    """Storage, RAM, screen size, unit figures and tier words said of an offer must be in that offer's own
    title, variant or met requirement quotes (other unit figures may also come from its description).

    A term the buyer's request states (``asked``) is the buyer's words: it is flagged only when an offer it is
    said of conflicts with it (#512). ``figures`` False (a line-up sentence of an impossible answer, #608) skips
    the storage, size, unit and tier figures; connectivity and features are still checked."""
    problems = []
    asked = asked or _Asked('')
    f = lambda o: facts[id(o)]   # noqa: E731

    def holds(test):
        return _holds(groups, shown, everyone, test, offers)

    def ok(test, in_request: bool, conflict, pos: int | None = None, doubt=None) -> bool:
        if not in_request:
            return holds(test)
        if pos is not None and pos >= 0 and EXCLUDED.search(clause[max(0, pos - 40):pos]):
            return True   # the buyer's own exclusion repeated: "not the older 165Hz version"
        # The buyer's own term: it fails only when an offer it is said of states something else, or when the
        # checker left that requirement unmet or unconfirmed for it and its own listing does not state it (#610 S07:
        # "listed with 16GB RAM" for a card whose check said "requested 16 GB not in the listed variant"). With no
        # checked offer and no shop named, it is said of nothing ("no Tab S9 Wi-Fi 128GB was found").
        return holds(lambda o: not conflict(o) and not (doubt is not None and doubt(o) and not test(o))) \
            or (not groups and not offers)

    def doubted(match):
        """The offer's checks leave a requirement on this term unmet or unconfirmed (none met), or a downgrade says the
        listed variant lacks it."""
        def test(o) -> bool:
            reqs = [r for r in o.requirements if match(r.get('requirement') or '') and not r.get('covered_elsewhere')]
            if any(r.get('status') == 'met' for r in reqs):
                return False
            return bool(reqs) or any(match(d) for d in o.downgrades
                                     if 'not in the listed variant' in d or 'lacks the requested' in d)
        return test

    def storage_conflict(g, minimum=False):
        # Storage (64 GB and up) against the offer's storage figures, RAM against its RAM figures. A minimum ("at
        # least 512 GB") is met by more: a 1 TB laptop does not conflict with it (#608).
        # The larger figure must be the item's own capacity of the same kind, never a card or upgrade limit.
        same_kind = lambda o: {x for x in f(o).gb if (x >= 64) == (g >= 64)}   # noqa: E731
        return lambda o: bool(same_kind(o)) and g not in same_kind(o) and not (minimum and bigger(o, g))

    def bigger(o, g):
        return any(x > g for x in f(o).fixed_gb if (x >= 64) == (g >= 64))

    for g in sorted(storage_values(clause)) if figures else []:
        hit = next((m for m in GB.finditer(clause) if int(m.group(1)) in (g, g // 1024)), None)
        text = hit.group(0) if hit else f'{g} GB'
        pos = hit.start() if hit else clause.find(str(g))
        minimum = hit is not None and bool(MIN_BEFORE.search(clause[max(0, hit.start() - 25):hit.start()])
                                           or MIN_AFTER.search(clause[hit.end():hit.end() + 25]))
        if not ok(lambda o: g in f(o).gb or (minimum and bigger(o, g)),
                  g in asked.gb, storage_conflict(g, minimum), pos,
                  doubted(lambda t, g=g: g in storage_values(t)) if not minimum else None):
            problems.append(f'spec: "{text}"')
    sizes: dict[float, int] = {}
    for m in INCH.finditer(clause) if figures else []:
        sizes.setdefault(float(m.group(1)), m.start())
    for size, pos in sizes.items():
        # Nominal sizes: a "13-inch" MacBook Air is listed as 13.6", a "24-inch" monitor as 23.8"; phone and
        # small tablet sizes are written exactly, so 6.1" and 6.7" are different models.
        tolerance = 0.95 if size >= 10 else 0.25
        match = lambda o: any(abs(size - s) < tolerance for s in f(o).inch)   # noqa: E731
        said_size = lambda t, size=size, tolerance=tolerance: any(   # noqa: E731
            abs(size - float(x)) < tolerance for x in INCH.findall(t))
        if not ok(match, asked.has_inch(size), lambda o: bool(f(o).inch) and not match(o), pos, doubted(said_size)):
            problems.append(f'spec: "{size:g} inch"')
    for u in UNIT.finditer(clause) if figures else []:
        n, unit = u.group(1), u.group(2)
        key = (Decimal(n).normalize(), unit.lower())
        conflict = lambda o: key not in f(o).units and any(u == key[1] for _, u in f(o).units)   # noqa: E731
        if not ok(lambda o: key in f(o).units, key in asked.units, conflict, u.start()):
            problems.append(f'spec: "{n} {unit}"')
    for m in TIER.finditer(clause) if figures else []:
        word = 'plus' if m.group(0) == '+' else m.group(0).lower()
        if not clause[:m.start()].strip():
            continue   # a capital at the start of a clause is ordinary English ("Plus, ...")
        if word == 'max' and not max_is_tier(clause, m.start(), m.end()):
            continue
        if OS_EDITION.search(clause[:m.start()]):
            continue   # "Windows 11 Pro" is the operating system's edition, not the device's tier
        # The buyer's tier word conflicts with an offer that is not the exact product and lacks it ("Alpha has
        # the iPhone 15 Pro" for Alpha's iPhone 15); an exact pick for "my MacBook Air" (a monitor) does not.
        if not ok(lambda o: word in f(o).tiers, word in asked.tiers,
                  lambda o: word not in f(o).tiers and o.identity != 'exact', m.start()):
            problems.append(f'spec: "{m.group(0)}"')

    def stated(m) -> bool:
        return not (_hedged(clause, m.start(), m.end()) or re.search(r'\bwithout\b|بدون', clause[:m.start()], re.I))

    only = [m for m in WIFI_ONLY.finditer(clause) if stated(m)]
    for m in only:
        if not ok(lambda o: f(o).wifi_only, asked.wifi_only, lambda o: f(o).cellular):
            problems.append(f'connectivity: "{m.group(0)}"')
    for rx, test, in_request, conflict in (
            (WIFI, lambda o: f(o).wifi, asked.wifi, lambda o: False),
            (CELLULAR_CLAIM, lambda o: f(o).cellular, asked.cellular, lambda o: f(o).wifi_only),
            (FIVE_G, lambda o: f(o).five_g, asked.five_g, lambda o: f(o).wifi_only)):
        for m in rx.finditer(clause):
            if not stated(m) or any(a.start() <= m.start() < a.end() for a in only):
                continue
            doubt = doubted(lambda t: bool(FIVE_G.search(t))) if rx is FIVE_G else None
            if not ok(test, in_request, conflict, None, doubt):
                problems.append(f'connectivity: "{m.group(0)}"')
    for name, rx in FEATURES.items():
        for m in rx.finditer(clause):
            if stated(m) and not ok(lambda o: name in f(o).features, name in asked.features, lambda o: False):
                problems.append(f'feature: "{m.group(0)}"')
    return problems
