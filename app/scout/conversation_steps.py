"""The multi-step run of a later turn (#585, design revision row 1), on ``TECHSCOUT_CONVERSATION_TURNS=steps`` for every
turn that needs judgment, and on the ``hybrid`` default (``conversation_hybrid``, since 3 Dec 2026, after the mixed
development conversations: `acceptance/scout/reader-583/development-mixed`) for every such turn except a question about
shown cards that code's answer fully covers. ``table`` keeps the one-step table, the fallback, and ``run`` the table plus
spare-offer re-checks (row 7).

A typed message that needs judgment (a question about shown offers, a reaction no code row settles, a new need, or any
turn the table would answer with a search) gets one run of the existing tool loop (``ScoutAgent``) instead of a plain
search. The reader has already updated the list and code has guarded it; code rows still answer first (scope replies,
code's questions and every loosening's one-tap confirmation, clicks, thanks, choices, refines of shown cards).

In the run the model may, in any order and within today's turn limits (``RunConfig``: 120 s and at most 7 model calls
of up to 6 tool calls each, ``SafeWeb``'s 220 shop requests and 40 per host, the API's allowance through
``CappedBudget``):

- **re-check** shown cards: they are listed as leads with their number and whether they are on screen
  (``on_screen``), with the card numbers the buyer referred to; re-opening one is a page read in this run;
- **compare** or answer about them from that read, without a search;
- **search** when the shown and spare offers cannot answer;
- **ask**: the model only names the kind of question ("budget", "use" or "clarify"); code writes the question in the
  buyer's language, at most ``MAX_QUESTIONS`` per conversation, and never a loosening (those stay code's one-tap
  questions).

Evidence is unchanged: earlier offers are leads, never evidence; every offer passes ``verify.check_offers`` on a page read
in this run, and the message passes today's amount and claim checks. ``agent.excluded_offers`` and the turn's
``merge_offers`` keep every rejected offer out. A card the run re-opens is checked by code as soon as it is read
(``LeadChecks``, the re-check rules of ``conversation_recheck``) and sent to the page at once (#624). The prompt gets
``agent.STEPS_NOTE`` only when ``request.conversation.steps`` is true, so the first search is unchanged.
"""
from __future__ import annotations

import copy
import re

from app.scout import conversation_recheck as rc
from app.scout.agent import listing_page
from app.scout.verify import Final, check_offers

STEPS = 'steps'
MAX_QUESTIONS = 2
MAX_LEADS = 12
TIERS_SHOWN = ('best', 'alternative')
# When the run would ask but the conversation has had its questions: code says so, with no new question.
NO_MORE_QUESTIONS = {
    'en': "I couldn't confirm an option for that. Tell me what to change, or ask me to show options.",
    'ar': 'ما قدرت أكّد خيار لهيدا. قلّي شو بدك تغيّر، أو اطلب مني إعرض خيارات.',
    'arabizi': "Ma 2deret akked option la hayda. 2elle shu baddak tghayyer, aw 2elle a3red options.",
}


def steps_request(turns, conversation: dict, b, latest: str | None, run_id: str, references=()) -> dict:
    """The run's request: the later search's request (the list for the checker, the buyer's words in force, exclusions),
    with the cards as numbered leads, on-screen ones first, and the numbers the buyer referred to."""
    from app.scout.conversation_turn import _offer_title, card_rejected
    request = turns.search_request(conversation, b, latest, run_id)
    offers = conversation.get('offers') or {}
    keep = [oid for oid, e in offers.items() if not card_rejected(b, oid, e, conversation)
            and e.get('state') != 'buyer_link']   # the buyer's own link is never a lead (#658)
    keep.sort(key=lambda k: (offers[k].get('state') != 'current', offers[k].get('number', 0)))
    leads = []
    for oid in keep[:MAX_LEADS]:
        e = offers[oid]
        o = e.get('offer') or {}
        leads.append(dict(number=e.get('number'), on_screen=e.get('state') == 'current', title=_offer_title(e),
                          shop=o.get('shop'), url=o.get('url'), variant=o.get('variant'), price_usd=o.get('price'),
                          read_at=e.get('read_at'), condition_then=o.get('condition'),
                          note='lead, not evidence: open it again before proposing it'))
    conv = request['conversation']
    conv['earlier_offers'] = leads
    conv['buyer_refers_to'] = [offers[r].get('number') for r in dict.fromkeys(references or ()) if r in keep]
    conv['steps'] = True
    return request


class LeadChecks:
    """Called by the run after each research turn (``ScoutAgent.on_reads``): a card the run has just re-opened is bound
    to the same listing and variant and checked by code with the list, as a re-check is (``conversation_recheck``). A
    card that passes is sent to the page at once (``CardStream.rechecked``). Only cards a refine could show are tried:
    current ones that fit, and spare ones checked for the same need (``refine_candidates``)."""

    def __init__(self, conversation: dict, brief, stream, run_id: str):
        from app.scout.conversation_turn import refine_candidates
        self.conversation, self.brief, self.stream, self.run_id = conversation, brief, stream, run_id
        self.offers = conversation.get('offers') or {}
        self.by_page: dict[str, list[str]] = {}
        for oid in refine_candidates(brief, conversation):
            page = listing_page((self.offers[oid].get('offer') or {}).get('url'))
            if page is not None:
                self.by_page.setdefault(page, []).append(oid)
        self.seen: set[str] = set()
        self.passed: set[str] = set()

    def __call__(self, evidence, shops) -> None:
        for obs in list(evidence.products()):
            if obs.obs_id in self.seen:
                continue
            self.seen.add(obs.obs_id)
            pages = {listing_page(obs.product.url)} | {listing_page(v.url) for v in obs.product.variants if v.url}
            for page in pages - {None}:
                for oid in self.by_page.get(page, []):
                    if oid not in self.passed:
                        entry = self.check(oid, obs, evidence, shops)
                        if entry is not None:
                            self.passed.add(oid)
                            self.stream.rechecked(oid, entry)

    def check(self, oid: str, obs, evidence, shops) -> dict | None:
        from app.scout.conversation import checker_request
        from app.scout.conversation_turn import suitable
        card = self.offers[oid].get('offer') or {}
        variant = rc.bind_variant(obs.product, card)
        claim = rc._claim(obs, variant, card) if variant is not None else None
        if claim is None:
            return None
        b = self.brief
        final = Final(status='offers', request_kind='exact' if (b.exact_model or b.models) else 'needs', message='Re-check.',
                      offers=[claim], question=None, budget_max_usd=None)
        for c in check_offers(final, evidence, shops, checker_request(b, b.checker_text(), self.run_id)):
            if c.tier not in TIERS_SHOWN or c.price is None:
                continue
            at = rc._stamp(obs.observed_at)
            entry = dict(copy.deepcopy(self.offers[oid]), state='current', offer=c.public(), read_at=at,
                         recheck=dict(outcome=rc.CURRENT, at=at))
            after = dict(self.conversation, offers=dict(self.offers, **{oid: entry}))
            if suitable(b, oid, entry, after):
                return entry
        return None


def question_kind(question, b) -> str:
    """The question code asks when the run asks: 'budget' or 'use' when the model names it and the list lacks it,
    otherwise code's general 'clarify'. The model's own words are never shown."""
    word = re.sub(r'[^a-z]', '', str(question or '').lower())
    if word == 'budget' and b.max_usd is None and b.target_usd is None:
        return 'budget'
    if word == 'use' and not b.use:
        return 'use'
    return 'clarify'


def same_order(conversation: dict, plan, shown: list[str], wish) -> list[str]:
    """A question about the cards on screen that brings the same cards back keeps their order (#665: after "which one
    won't fall out when I run?" the same three cards came back as 3, 1, 2). The order changes only when the cards
    change or the list's wishes order them (``wish``)."""
    from app.scout.conversation_turn import newest_list
    intent = (plan.reading or {}).get('intent') if isinstance(plan.reading, dict) else None
    before = newest_list(conversation, plan.turn)
    if wish or intent != 'ask_offers' or set(before) != set(shown) or len(before) != len(shown):
        return shown
    return list(before)


def run_output(turns, conversation: dict, plan, public: dict, stream, cap) -> dict:
    """The turn's output after the run: code's question when it asks; otherwise its checked cards and checked message.
    When the run ended without an answer (its fallback), the cards it re-checked during the run stay shown."""
    from app.scout.conversation import ask
    from app.scout.conversation_turn import (REPLIES, _lang, asks_about_used, card_rejected, merge_offers,
                                             question_text, search_spend)
    b = plan.brief
    spend = plan.spend + search_spend(public, cap)
    requests = plan.shop_requests + int(public.get('retailer_requests') or 0)
    if public.get('status') == 'clarify':
        stream.finish({}, [], public, asking=True, kept=conversation.get('offers') or {})
        if b.questions_asked < MAX_QUESTIONS and b.pending is None:
            ask(b, question_kind(public.get('question'), b), plan.turn)
            message = turns._message(plan, 'question', question_text(b, conversation), [], b,
                                     run_id=public.get('run_id'))
        else:
            message = turns._message(plan, 'answer', NO_MORE_QUESTIONS[_lang(b)], [], b, run_id=public.get('run_id'))
        # Code writes the question, so why a link the buyer sent could not be read is added here (#658).
        from app.scout.conversation_turn import with_link_lines
        message['text'] = with_link_lines(message['text'], {}, [], public, _lang(b), unreadable_only=True)
        return turns._output(b, [message], copy.deepcopy(conversation.get('offers') or {}), spend, True, requests,
                             plan.reading, run=public)
    offers, shown = merge_offers(conversation.get('offers') or {}, public, b, stream.stamp(), stream.reserved)
    if public.get('fallback'):
        # No answer: the fallback lists what the run read as "not reviewed". A card code re-checked in this run keeps
        # that re-check (the same listing and variant, read now), which says more than the fallback's own card.
        for oid, entry in stream.kept.items():
            if not card_rejected(b, oid, entry, dict(conversation, offers=offers)):
                offers[oid] = copy.deepcopy(entry)
                if oid not in shown:
                    shown.append(oid)
    # The options ordered by the wishes, from the product data this run read (#587 task 4.3c).
    from app.scout.conversation_turn import kept_after_search, wish_order
    from app.scout.conversation_wishes import search_pages
    shown = kept_after_search(plan, conversation, offers, shown, public)   # a refine's card re-read this turn (#658)
    shown, wish = wish_order(b, offers, shown, search_pages(public, offers, shown))
    shown = same_order(conversation, plan, shown, wish)
    stream.finish(offers, shown, public)
    from app.scout.conversation_turn import chat_text, mark_search_message
    text = chat_text(public, bool(shown))
    if wish:
        text = f'{text}\n\n{wish}' if text else wish
    if getattr(plan, 'lead', None):
        text = f'{plan.lead}\n{text}' if text else plan.lead
    if b.condition == 'new_only' and asks_about_used(plan.text):
        # "Would used be cheaper?" with the list new only: the run read new offers only, so code says it can't tell
        # and how to include used ones, as the table's answer does (#592 F4); used stays closed.
        used = REPLIES['used_unknown'][_lang(b)]
        text = f'{text}\n\n{used}' if text else used
    # The buyer's own link: its card apart (never an option or a pick) and why it was left out or not read (#658).
    from app.scout.conversation_turn import buyer_link_cards, with_link_lines
    links = buyer_link_cards(offers, public, plan.text)
    text = with_link_lines(text, offers, links, public, _lang(b))
    message = turns._message(plan, 'options' if shown else 'answer', text, shown + links, b,
                             run_id=public.get('run_id'))
    mark_search_message(message, public, offers, shown, True, b.max_usd)
    return turns._output(b, [message], offers, spend, True, requests, plan.reading, run=public)
