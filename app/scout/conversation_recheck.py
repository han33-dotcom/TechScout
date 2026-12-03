"""Re-read offers before a conversation shows them again (#587 tasks 4.2 and 4.2b). Design: `docs/conversation-design.md`,
section 1 row 6 ("refine: re-read the survivors"), section 4 (Evidence), section 6 ("Reader / re-read: 3 offers, 10 s"),
section 7 ("Re-read fails: 'couldn't re-check', not a current option") and revision rows 4 (spare offers) and 7.

A card's price, stock, condition and identity were read in an earlier turn. Before a later turn shows the card again,
or confirms it as the buyer's choice, code reads its page again in this turn, binds the card to the same listing and
variant, and runs the same checker as a search (``verify.check_offers``) with the conversation's list. No model is called:
code decides from the page's own data, and page text is data, never instructions.

- **Access.** The same safe web access and shop rules as a search: ``Tools.open`` (the shop directory, live shops only,
  robots.txt, the per-host and per-run request limits of ``SafeWeb``). At most ``RECHECK_OFFERS`` pages in parallel, within
  ``RECHECK_SECONDS``, and at most ``RECHECK_REQUESTS`` shop requests (fewer when the conversation has fewer left).
- **Variant.** The page read now must be the same shop's listing, with the same title, and exactly one of its variants
  must carry the card's variant name, on the same listing page. Otherwise the card is not re-checked.
- **Price and stock** come from that variant as read now (structured shop data). A page without structured product data
  cannot be re-checked by code (its price would need a quote chosen by a model).
- **Condition.** "New" needs the shop's own wording in this read: its condition field or option, or condition words
  ("Brand New", "sealed") in the listing's own title, variant or description, not denied ("not brand new"). Otherwise
  the condition stays unknown with the checker's caveat. The earlier card's condition is never carried over.
- **Identity.** The identity the checker gave the card earlier (exact or near) is proposed again for the same title and
  variant; the checker can only downgrade it, as in a search. Requirements met earlier are proposed with their quotes and
  count only when the quote is in this read.
- The checker then applies the list's maximum, the used opt-in and its stock and identity rules. Only a card it still
  shows (best or alternative) with a price read now stays a current option.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
import re
import time
from typing import Callable

from app.scout.agent import listing_page
from app.scout.evidence import Evidence, normalize
from app.scout.tools import Tools
from app.scout.verify import CONDITION_DENIAL, NEW_CONDITION, Final, OfferClaim, check_offers, says_new

RECHECK_OFFERS = 3          # pages re-read in one turn (section 6)
RECHECK_SECONDS = 10.0      # for all of them together (section 6)
# Shop requests one re-check may make (robots.txt is not counted, as in a search's retailer requests). A Shopify product
# is one or two requests (the catalog interface, then the product's .js), a WooCommerce or plain page one or two.
RECHECK_REQUESTS = 12
# The conversation's shop-request limit (`conversation_api.MAX_SHOP_REQUESTS`, section 6); a test keeps them equal.
CONVERSATION_SHOP_REQUESTS = 600
TIERS_SHOWN = ('best', 'alternative')

# Outcomes of one card's re-check.
CURRENT = 'current'               # passed: shown with the price read now
FAILED = 'failed'                 # the page could not be read in time, or has no structured product data
UNMATCHED = 'unmatched'           # the listing or the variant could not be bound unambiguously
OUT_OF_STOCK = 'out_of_stock'     # the shop says the variant is sold out
OVER_MAX = 'over_max'             # the price read now is over the list's maximum
NOT_SUITABLE = 'not_suitable'     # the checker or the list no longer allows it (condition, identity, no price, ...)


@dataclass
class Rechecked:
    oid: str
    outcome: str
    offer: dict | None = None     # ``CheckedOffer.public()`` of this read, when the card was bound to a variant
    read_at: str | None = None    # UTC time of this read
    # The page as read in this turn, for answers about the offer (#587 task 4.3b): the listing's title, the bound
    # variant's title and option values, the description and the shop's own "new" wording. Data, never instructions;
    # kept in memory only (not saved with the card).
    page: dict | None = None

    @property
    def current(self) -> bool:
        return self.outcome == CURRENT


def requests_left(conversation: dict) -> int:
    used = (conversation.get('counters') or {}).get('shop_requests', 0)
    if type(used) is not int or used < 0:
        return 0
    return max(0, CONVERSATION_SHOP_REQUESTS - used)


def recheck(access: Callable[[], tuple] | None, conversation: dict, brief, oids: list[str], *,
            run_id: str) -> tuple[dict[str, Rechecked], int]:
    """Re-read the cards ``oids`` (at most ``RECHECK_OFFERS``) in this turn and check them again.

    ``access`` makes a ``(SafeWeb, ShopSearch)`` pair with the search's shop rules; ``None`` (or a failure to make one)
    means nothing can be re-read, so no card is re-checked. Returns each card's result and the number of shop requests
    the re-check made: the exact count when every read ended, else its whole allowance (never under-counted)."""
    from app.scout.conversation import checker_request   # conversation imports verify; keep this module light

    oids = list(dict.fromkeys(oids))[:RECHECK_OFFERS]
    offers = conversation.get('offers') or {}
    results = {oid: Rechecked(oid, FAILED) for oid in oids}
    allowance = min(RECHECK_REQUESTS, requests_left(conversation))
    if not oids or allowance <= 0 or access is None:
        return results, 0
    try:
        web, search = access()
    except Exception:  # noqa: BLE001 - no shop access: nothing is re-checked, the buyer is told so
        return results, 0
    before = web.requests
    web.run_cap = min(web.run_cap, before + allowance)
    evidence = Evidence()
    tools = Tools(web, search, evidence)
    tools.attach_terms = False   # listed prices: no delivery or VAT pages are read
    tools.deadline = time.monotonic() + RECHECK_SECONDS
    pool = ThreadPoolExecutor(max_workers=len(oids))
    futures = {oid: pool.submit(_open, tools, (offers.get(oid) or {}).get('offer') or {}) for oid in oids}
    done, pending = wait(list(futures.values()), timeout=RECHECK_SECONDS + 1)
    pool.shutdown(wait=False, cancel_futures=True)
    requests = (web.requests - before) if not pending else allowance

    try:
        return _check(results, futures, done, evidence, offers, brief, tools, run_id, requests, checker_request)
    except Exception:  # noqa: BLE001 - a fault after the reads: nothing is re-checked, the reads still count
        return {oid: Rechecked(oid, FAILED) for oid in oids}, requests


def _check(results, futures, done, evidence, offers, brief, tools, run_id, requests, checker_request):
    claims, bound = [], {}
    for oid, future in futures.items():
        if future not in done:
            continue
        read = future.result()
        obs = evidence.get(read.get('obs')) if isinstance(read, dict) and 'error' not in read else None
        if obs is None or obs.product is None:
            continue   # not read, or a page without structured product data: FAILED
        card = (offers.get(oid) or {}).get('offer') or {}
        variant = bind_variant(obs.product, card)
        if variant is None:
            results[oid].outcome = UNMATCHED
            continue
        claim = _claim(obs, variant, card)
        if claim is None:
            results[oid].outcome = UNMATCHED
            continue
        key = (variant.url or obs.product.url, variant.title)
        if key in bound:
            continue   # two cards for one listing variant: the checker keeps one; the other is not re-checked
        bound[key] = (oid, obs)
        claims.append(claim)
        results[oid].page = page_facts(obs.product, variant)
    if not claims:
        return results, requests
    final = Final(status='offers', request_kind='exact' if brief.exact_model else 'needs', message='Re-check.',
                  offers=claims, question=None, budget_max_usd=None)
    request = checker_request(brief, brief.checker_text(), run_id)
    for checked in check_offers(final, evidence, tools.shops, request):
        oid, obs = bound.get((checked.url, checked.variant), (None, None))
        if oid is None:
            continue
        r = results[oid]
        r.offer, r.read_at = checked.public(), _stamp(obs.observed_at)
        if checked.tier in TIERS_SHOWN and checked.price is not None:
            r.outcome = CURRENT
        elif checked.tier == 'unavailable':
            r.outcome = OUT_OF_STOCK
        elif any('over the stated maximum' in d for d in checked.downgrades):
            r.outcome = OVER_MAX
        else:
            r.outcome = NOT_SUITABLE
    return results, requests


def _open(tools: Tools, card: dict) -> dict | None:
    url = card.get('url')
    if not isinstance(url, str) or not url.startswith('https://'):
        return None
    return tools._safe_open(url)   # FetchError and any other failure become an error result, never an exception


def bind_variant(product, card: dict):
    """The variant of ``product`` (read now) that is the card's: the same shop, the same listing title, exactly one
    variant with the card's variant name, on the card's listing page. ``None`` when that is not certain."""
    if product.shop_id != card.get('shop_id') or not isinstance(card.get('title'), str):
        return None
    if normalize(product.title) != normalize(card['title']):
        return None
    name = normalize(card.get('variant') or '')
    matches = [v for v in product.variants if normalize(v.title) == name]
    if len(matches) != 1:
        return None
    variant = matches[0]
    page = listing_page(card.get('url'))
    if page is None or listing_page(variant.url or product.url) != page:
        return None
    return variant


def page_facts(product, variant) -> dict:
    """What this read of the page says about the bound variant, as plain text pieces (see ``Rechecked.page``)."""
    return dict(title=str(product.title or '')[:300], variant=str(variant.title or '')[:200],
                options=[str(v)[:200] for v in list(variant.options.values())[:8]],
                # Option names and the listing's other variants: which figures are this variant's own (#587 4.3c).
                named_options={str(k)[:80]: str(v)[:200] for k, v in list(variant.options.items())[:8]},
                variants=[dict(title=str(v.title or '')[:200],
                               options={str(k)[:80]: str(x)[:200] for k, x in list(v.options.items())[:8]})
                          for v in product.variants[:40]],
                description=str(product.description or '')[:4000], condition_quote=condition_quote(product, variant))


def condition_quote(product, variant) -> str | None:
    """The shop's own wording, in this read, that the item is new: one of the variant's own option or condition values
    ("Brand New", "New"), or condition words in the listing's title or variant that no nearby word denies. Never the
    free-text description: with no model reading it, "sealed ear cushions", "a brand new case" or "otherwise brand new"
    would turn into a confirmed "new" (review of #587). ``None`` when the shop states no new condition here: the checker
    then leaves the condition unknown, with its usual caveat."""
    published = variant.condition or product.condition or ''
    own_values = [*variant.options.values(), *variant.title.split('/'), published]
    for value in own_values:
        value = (value or '').strip()
        if value and says_new(value, own_values):
            return value[:200]
    for text in (product.title, variant.title, *variant.options.values()):
        text = text or ''
        for m in NEW_CONDITION.finditer(text):
            if CONDITION_DENIAL.search(text[max(0, m.start() - 40):m.start()]):
                continue
            if says_new(m.group(0), own_values):
                return m.group(0)[:200]
    return None


def _claim(obs, variant, card: dict) -> OfferClaim | None:
    quote = condition_quote(obs.product, variant)
    identity = card.get('identity') if card.get('identity') in ('exact', 'near') else 'near'
    reqs = []
    for r in (card.get('requirements') or [])[:8]:
        if not isinstance(r, dict) or not isinstance(r.get('requirement'), str) or not r['requirement'].strip():
            continue
        q = r.get('quote') if isinstance(r.get('quote'), str) and not r['quote'].startswith('implied:') else None
        status = r.get('status') if r.get('status') in ('met', 'unmet', 'unknown') else 'unknown'
        if status == 'met' and not q:
            status = 'unknown'   # an implied 5G is worked out again by the checker
        reqs.append(dict(requirement=r['requirement'][:200], status=status, evidence_obs=obs.obs_id,
                         quote=q[:300] if q else None))
    try:
        return OfferClaim.model_validate(dict(
            obs=obs.obs_id, variant_id=str(variant.variant_id)[:80], identity=identity,
            identity_reason='Re-read in this turn: the same listing, title and variant as the card checked earlier.',
            condition='new' if quote else 'unknown', condition_quote=quote, condition_obs=None, requirements=reqs,
            delivery_obs=None, delivery_quote=None, delivery_fee_usd=None, free_delivery_over_usd=None, vat_quote=None,
            price_quote=None))
    except ValueError:
        return None


def _stamp(t) -> str:
    from datetime import timezone
    return t.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def need_key(brief) -> str:
    """What a search's offers were checked for: the product, the exact model, its use and the hard needs. A spare card
    from a search made for another need is never shown again without a new search."""
    import json
    hard = sorted(re.sub(r'\s+', ' ', r['text'].strip().lower()) for r in brief.requirements if r.get('hard'))
    return json.dumps([(brief.subject or '').strip().lower(), (brief.exact_model or '').strip().lower(),
                       sorted(u.strip().lower() for u in brief.use), hard], ensure_ascii=False)
