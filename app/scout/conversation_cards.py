"""Offer cards sent to the page as soon as code has checked them (#624, design revision row 10).

A search used to show its cards only when the whole turn ended. Now each card reaches the page as an event as soon as
the checker has passed it:

- **After the check.** The search runner (``ScoutAgent``) runs the checker (``verify.check_offers``) on the answer the
  model proposes and at once sends a ``checked`` event with the offers it passed, before the message is assembled and
  its claims are checked. ``CardStream.checked`` gives each offer its card id (the same listing keeps its id) and sends
  ``{'type': 'offer', 'id', 'entry'}``, the API's event shape. A card the buyer rejected is never sent.
- **Checked during the run.** In a conversation's multi-step run (#585), a card the run re-opens is checked by code as
  soon as it is read (``conversation_steps.LeadChecks``) and sent at once (``CardStream.rechecked``).
- **Dropped later.** A card sent early never turns into an unchecked card on the page. When a later step of the same
  run drops it (outside the categories, the buyer's rejection, the run asks a question instead, or the answer no longer
  includes it), ``finish`` sends ``{'type': 'drop', 'id', 'reason'}`` and the page removes it. A card whose entry changed
  (a pick moved to "another option") is sent again with its new entry.

Why after the check and not earlier in the first search: the checker needs the model's proposal (which variant, its
identity, condition and requirement quotes), and the model proposes offers only in its final step. Checking earlier
would mean asking the model to propose offers mid-run, which changes the evaluated first search. Only re-opened cards of
a later turn are checked mid-run, because code already knows what they are.
"""
from __future__ import annotations

import copy
import threading
from typing import Callable

TIERS_SHOWN = ('best', 'alternative')


class CardStream:
    """The cards one run has sent to the page, and the ids it reserved for them."""

    def __init__(self, existing: dict, brief, emit: Callable[[dict], None], clock):
        self.existing = existing or {}
        self.brief = brief
        self._emit = emit
        self._clock = clock
        self.now = None               # when the checker first passed offers in this run (their cards' read_at)
        self.sent: dict[str, dict] = {}       # card id -> entry as last sent
        self.reserved: dict[tuple, str] = {}  # card key -> id, for cards first sent in this run
        self.kept: dict[str, dict] = {}       # cards re-checked during the run (multi-step run)
        self._lock = threading.Lock()

    def stamp(self):
        return self.now if self.now is not None else self._clock()

    def checked(self, offers: list) -> None:
        """The offers the checker just passed (the agent's ``checked`` event)."""
        from app.scout.conversation_turn import _card_key, merge_offers
        rows = [o for o in offers or [] if isinstance(o, dict) and o.get('tier') in TIERS_SHOWN]
        with self._lock:
            if self.now is None:
                self.now = self._clock()
            merged, shown = merge_offers(self.existing, dict(offers=rows), self.brief, self.now, self.reserved)
            for oid in shown:
                self.reserved.setdefault(_card_key(merged[oid]['offer']), oid)
                self._send(oid, merged[oid])

    def rechecked(self, oid: str, entry: dict) -> None:
        """A card re-read and passed by code during the run."""
        with self._lock:
            self.kept[oid] = copy.deepcopy(entry)
            self._send(oid, entry)

    def finish(self, offers: dict, shown: list[str], public: dict | None, *, asking: bool = False,
               kept: dict | None = None) -> None:
        """The turn's final cards: first a drop for each card sent that is not shown now, then each shown card that is
        new or changed. ``kept``: the saved cards when the turn keeps the list as it was (a question, a failure). A card
        sent during the run that the saved list still holds as current is sent again as saved, never dropped, so the
        page and the saved turn agree (review of #624)."""
        with self._lock:
            for oid in list(self.sent):
                saved = (kept or {}).get(oid)
                if oid not in shown and isinstance(saved, dict) and saved.get('state') == 'current':
                    self._send(oid, saved)
                    continue
                if oid not in shown:
                    reason = 'asking' if asking else self._reason(oid, offers, public or {})
                    del self.sent[oid]
                    self._emit(dict(type='drop', id=oid, reason=reason))
            for oid in shown:
                self._send(oid, offers[oid])

    def _send(self, oid: str, entry: dict) -> None:
        if self.sent.get(oid) == entry:
            return
        self.sent[oid] = copy.deepcopy(entry)
        self._emit(dict(type='offer', id=oid, entry=copy.deepcopy(entry)))

    def _reason(self, oid: str, offers: dict, public: dict) -> str:
        """Why a card sent earlier in this run is not shown now, from the run's own result."""
        from app.scout.conversation_turn import _card_key
        sent = self.sent[oid].get('offer') or {}
        if (offers.get(oid) or {}).get('state') == 'rejected' or self.brief.is_rejected(oid, str(sent.get('title') or '')):
            return 'rejected_by_buyer'
        if public.get('status') == 'clarify':
            return 'asking'
        final = {_card_key(o): o for o in public.get('offers') or [] if isinstance(o, dict)}.get(_card_key(sent))
        if final is None:
            return 'not_in_answer'
        downgrades = ' '.join(str(d) for d in final.get('downgrades') or [])
        if final.get('tier') == 'unavailable':
            return 'out_of_stock'
        if 'over the stated maximum' in downgrades:
            return 'over_max'
        if 'outside TechScout categories' in downgrades:
            return 'outside_scope'
        if final.get('tier') in TIERS_SHOWN:
            return 'rejected_by_buyer'   # shown by the checker, left out by the list (a rejected listing page)
        return 'failed_check'
