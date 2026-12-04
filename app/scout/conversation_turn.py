"""What Scout does with one buyer message or click (#585, tasks 3.2 and 3.3). Design: `docs/conversation-design.md`,
section 1 and the 2 Dec revision.

The API (#584) calls ``ScoutTurns.prepare`` in its quick lane, then runs the returned plan in the lane it names:

- ``prepare`` reads a typed message with the reader (one small model call, #585 task 3.1) and applies it to the list
  with code's rules (``conversation.apply_turn``), or applies a click (``apply_action``). It never searches.
- It then picks the first row that applies: a scope reply; a question (code's, or the reader's when the message is
  unclear); a fixed reply to a click, a choice or a thanks; a refine of the cards already checked (a rejection or a
  stricter limit with a suitable card left); otherwise a **search** with the list.
- A refine or a choice **re-reads** its cards first, in this turn (#587 tasks 4.2 and 4.2b,
  ``conversation_recheck.recheck``): up to three pages within 10 s, the same shop rules and the same checker as a search,
  and no model call. Only a card that passes is shown or confirmed, with the price read now; one that cannot be re-read
  or no longer fits is not a current option, and the reply says so. A refine may fill its three places with spare cards
  the searches already checked but did not show, each re-read the same way. If no card passes, the turn searches. The
  re-check runs in ``prepare`` (the quick lane), so the lane is known before ``run``, and its shop requests are reported
  in the turn's output (and on ``Prepared.shop_requests``) so the conversation's limit counts them.
- The first message's search is today's evaluated search on the buyer's exact words (``first_search_request``), unless
  the request is broad with no budget: then code asks the budget first (revision row 2). Every later search sends the
  list (``checker_request``): the checker reads the maximum, used opt-in and identity words from it, the model sees
  earlier offers only as leads, and code leaves out every offer the buyer rejected (``agent.excluded_offers``).

Every reply here is written by code in the buyer's language (English, Arabic, Arabizi); only a search's summary is
model-written, and it passes the same claim checks as today. Nothing here buys, reserves or messages a shop.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import logging
import re
import uuid
from typing import Callable

from app.scout import scope as scope_gate
from app.scout.agent import listing_page
from app.scout.conversation import (Brief, BriefError, Change, Outcome, apply_action, apply_turn, ask, carry_language,
                                    checker_request, first_search_request, turn_scope)
from app.scout.conversation_cards import CardStream
from app.scout.links import links_in
from app.scout.conversation_reader import interpret, read_message
from app.scout import conversation_answer as ca
from app.scout import conversation_hybrid as ch
from app.scout import conversation_recheck as rc
from app.scout import conversation_steps as cs
from app.scout import conversation_undo as cu
from app.scout import conversation_wishes as cw
from app.scout import conversation_words as W

log = logging.getLogger(__name__)

TIERS_SHOWN = ('best', 'alternative')
READER_HOLDS_USD = Decimal('1000')   # only follows what the reader's calls hold; never a limit of its own
# A search that fails, or reports no cost, may still have spent up to the turn's cap: counted, never zero.
SEARCH_CAP_USD = Decimal('1.00')
MAX_EARLIER_LEADS = 12
QUICK, SEARCH = 'quick', 'search'
# A refine that leaves fewer suitable cards than this searches for more (#658, Hasan's V1.4 and V5.4).
MIN_OPTIONS = 2
# The state of a card from a link the buyer sent (#658, buyer contract): shown apart, never an option or a pick.
BUYER_LINK = 'buyer_link'
LINK_EXCLUDED = {'en': 'I read your link ({shop}), but it is not one of the options: {reason}.',
                 'ar': 'قريت الرابط اللي بعتّه ({shop})، بس مش من الخيارات: {reason}.',
                 'arabizi': '2reet el link li ba3atto ({shop}), bas mesh men el options: {reason}.'}
LINK_REASON = {
    'over_max': {'en': 'its price is over your maximum', 'ar': 'سعره فوق الحد الأقصى تبعك',
                 'arabizi': 'se3ro fo2 el max taba3ak'},
    'different': {'en': 'it is a different product from the one you asked for', 'ar': 'هيدا منتج غير اللي طلبته',
                  'arabizi': 'hayda product ghayr li talabto'},
    'not_new': {'en': 'it is not new, and your list is new only', 'ar': 'مش جديد، ولائحتك جديد بس',
                'arabizi': 'mesh jdid, w el list taba3ak jdid bas'},
    'unmet': {'en': "it doesn't meet what you need", 'ar': 'ما بيلبّي اللي بدك ياه', 'arabizi': 'ma byilabbi li baddak yeh'},
    'other': {'en': "it did not pass TechScout's checks", 'ar': 'ما مرق بفحوصات TechScout',
              'arabizi': 'ma mere2 b fu7usat TechScout'},
}
# Which path a typed message takes (#585, design revision row 1). 'hybrid' (``conversation_hybrid``, the default since
# 3 Dec 2026, after the pre-registered mixed development conversations:
# acceptance/scout/reader-583/development-mixed) answers a question about shown cards that code's answer fully covers in
# code (about 10 s, no model call) and gives every other message that needs judgment to the multi-step run, including a
# reaction with a new request (no spare-first refine). 'steps' adds the multi-step run (``conversation_steps``) for every
# typed message the table would answer with a search and every question about shown offers. 'table' is the one-step
# decision table of design section 1, the fallback; 'run' is the table plus the spare-first re-check (revision row 7): a
# reaction the table would answer with a new search first re-checks the spare offers the searches already opened. Set
# by TECHSCOUT_CONVERSATION_TURNS; unset or any other value is the default.
TURNS_ENV = 'TECHSCOUT_CONVERSATION_TURNS'
TURN_MODES = ('table', 'run', 'steps', ch.HYBRID)
RUN_MODES = (cs.STEPS, ch.HYBRID)   # the modes whose later searches are the multi-step run
DEFAULT_TURN_MODE = ch.HYBRID


def turn_mode(environ) -> str:
    """The configured path for typed messages: one of ``TURN_MODES`` when asked for exactly; otherwise the default."""
    value = str(environ.get(TURNS_ENV, '') or '').strip().lower()
    return value if value in TURN_MODES else DEFAULT_TURN_MODE

# Fixed questions in the buyer's language. {amount}, {model}, {need}, {new}, {offer} come from the change asked.
QUESTIONS = {
    'budget': {'en': "What's the most you want to spend, in dollars?",
               'ar': 'شو أقصى مبلغ بدك تدفعه، بالدولار؟',
               'arabizi': 'Ade aktar shi baddak tedfa3, bel dollar?'},
    'budget_usd': {'en': 'I compare prices in US dollars. What is your maximum in dollars?',
                   'ar': 'بقارن الأسعار بالدولار. قديش أقصى مبلغ بالدولار؟',
                   'arabizi': 'Bqaren el as3ar bel dollar. Ade el max taba3ak bel dollar?'},
    'use': {'en': 'What will you mostly use it for?', 'ar': 'لشو رح تستعمله بالأكثر؟',
            'arabizi': 'La shu bado yeste3mlo aktar shi?'},
    'used': {'en': 'Should I include used or refurbished offers too?',
             'ar': 'بتحب ضيف عروض مستعملة أو مجددة كمان؟',
             'arabizi': 'Baddak zid 3orod mosta3mal aw refurbished kamen?'},
    'raise_max': {'en': 'Raise your maximum to ${amount}?', 'ar': 'رفّع الحد الأقصى لـ {amount}$؟',
                  'arabizi': 'Ballesh el max la {amount}$?'},
    'check_max': {'en': 'Set your maximum to ${amount}?', 'ar': 'خلّي الحد الأقصى {amount}$؟',
                  'arabizi': 'Khalli el max {amount}$?'},
    'remove_max': {'en': 'Remove your maximum price?', 'ar': 'شيل الحد الأقصى للسعر؟',
                   'arabizi': 'Shil el max lal se3er?'},
    'undo': {'en': 'Bring back {offer}?', 'ar': 'رجّع {offer}؟', 'arabizi': 'Rajje3 {offer}?'},
    'drop_need': {'en': 'Drop "{need}" from what you need?', 'ar': 'شيل "{need}" من الشروط؟',
                  'arabizi': 'Shil "{need}" men el shurut?'},
    'replace_need': {'en': 'Replace "{need}" with "{new}"?', 'ar': 'بدّل "{need}" بـ "{new}"؟',
                     'arabizi': 'Baddel "{need}" b "{new}"?'},
    'widen_model': {'en': 'Look for {model} instead of only the exact model?', 'ar': 'دوّر على {model} بدل الموديل بالضبط؟',
                    'arabizi': 'Dawwer 3a {model} badal el model bel zabet?'},
    # Another storage size of the exact model, read as a wish or a need: switched only on a yes (review of #592).
    'swap_model': {'en': 'Switch to {model}?', 'ar': 'بدّل لـ {model}؟', 'arabizi': 'Baddel la {model}?'},
    'any_model': {'en': 'Look beyond the exact model you named?', 'ar': 'دوّر أبعد من الموديل اللي سمّيته؟',
                  'arabizi': 'Dawwer ab3ad men el model li sammeyto?'},
    'soft': {'en': 'Add "{need}" as a wish?', 'ar': 'ضيف "{need}" كأمنية؟', 'arabizi': 'Zid "{need}" ka amniye?'},
    'reference': {'en': 'Which option do you mean? Tap it or tell me its number.',
                  'ar': 'أي خيار بتقصد؟ كبسة عليه أو قلّي رقمه.',
                  'arabizi': 'Aya option ba2sod? Dos 3leh aw 2elle ra2mo.'},
    # Undoing a change that would loosen the list is confirmed with one tap, like any loosening (#587 task 4.1b).
    'undo_change': {'en': 'Undo "{change}"? That lets more offers through.',
                    'ar': 'رجّع "{change}"؟ هيك بيمرق عروض أكتر.',
                    'arabizi': 'Rajje3 "{change}"? Hek bimre2 3orod aktar.'},
    'clarify': {'en': 'Sorry, I did not get that. What would you like to change?',
                'ar': 'عذراً، ما فهمت. شو بدك تغيّر؟', 'arabizi': 'Sorry, ma fhemt. Shu baddak tghayyer?'},
}
YES_NO = {'en': ('Yes', 'No'), 'ar': ('نعم', 'لا'), 'arabizi': ('Eh', 'La2')}
REPLIES = {
    'failed': {'en': "I couldn't read that just now. Try again.", 'ar': 'ما قدرت إقرا رسالتك هلق. جرّب مرة تانية.',
               'arabizi': "Ma 2deret e2ra risaltak halla2. Jarreb kamen marra."},
    'thanks': {'en': "You're welcome. Tell me if you want to change anything.",
               'ar': 'أهلا وسهلا. قلّي إذا بدك تغيّر شي.', 'arabizi': 'Ahla w sahla. 2elle iza baddak tghayyer shi.'},
    # Said only of a card that passed a re-check in this turn: the price is the one read now (#587 task 4.2). The final
    # card below it shows the shop, title, stock, condition and link, so the reply does not repeat them (#658).
    'choose': {'en': "Good choice. I re-checked it at {time}: {price}, as listed (VAT and delivery not checked). Buy it on the shop's "
                     'site with the link on the card; nothing is ordered here.',
               'ar': 'اختيار منيح. رجعت فحصته الساعة {time}: {price}، السعر المعروض (من دون التحقق من الضريبة والتوصيل). اشتريه من موقع المحل من الرابط '
                     'عالبطاقة؛ ما في شي انطلب من هون.',
               'arabizi': 'Ikhtiyar mni7. Reje3t fa7asto 3al {time}: {price}, el se3er el ma3rud (bala ma net2akkad men el TVA wel delivery). Eshtri men site '
                          'el ma7al bel link 3al card; ma fi shi ntalab men hon.'},
    'choose_failed': {'en': "I couldn't re-check {title} at {shop} just now, so it is not a current option. Try again "
                            'or pick another.',
                      'ar': 'ما قدرت إرجع إفحص {title} عند {shop} هلق، فما بعتبره خيار حالي. جرّب كمان مرة أو نقّي غيره.',
                      'arabizi': "Ma 2deret erja3 efa7es {title} 3and {shop} halla2, fa mesh option 7ali. Jarreb kamen "
                                 'marra aw na22i ghayro.'},
    'choose_gone': {'en': '{title} at {shop} is no longer a current option: {reason}. Pick another or ask me to search.',
                    'ar': '{title} عند {shop} ما عاد خيار حالي: {reason}. نقّي غيره أو قلّي دوّر.',
                    'arabizi': '{title} 3and {shop} ma 3ad option 7ali: {reason}. Na22i ghayro aw 2elle dawwer.'},
    # A refine's one line above its cards (#658): the cards show each title, shop, price, stock and condition.
    'refine': {'en': 'These still fit your list. I re-checked them at {time}.',
               'ar': 'هول بعدهن بيناسبوا لائحتك. رجعت فحصتهن الساعة {time}.',
               'arabizi': 'Hawdi ba3don byenesbo el list taba3ak. Reje3t fa7asthon 3al {time}.'},
    'refine_one': {'en': 'This one still fits your list. I re-checked it at {time}.',
                   'ar': 'هيدا بعده بيناسب لائحتك. رجعت فحصته الساعة {time}.',
                   'arabizi': 'Hayda ba3do byenseb el list taba3ak. Reje3t fa7asto 3al {time}.'},
    # The first options of a conversation, from the search that ran while Scout asked the budget (#625): the buyer has
    # no list yet, so "still fit your list" would be wrong (#665).
    'found': {'en': 'Here is what I found. I checked each one at {time}.',
              'ar': 'هيدا اللي لقيته. فحصت كل واحد الساعة {time}.',
              'arabizi': 'Hayda li l2ito. Fa7ast kel wa7ad 3al {time}.'},
    'found_one': {'en': 'Here is the one I found. I checked it at {time}.',
                  'ar': 'هيدا اللي لقيته. فحصته الساعة {time}.',
                  'arabizi': 'Hayda li l2ito. Fa7asto 3al {time}.'},
    # Before the message of a search that a rejection or a stricter limit started (#658).
    'few_left': {'en': 'Only one option still fits your list, so I looked for more.',
                 'ar': 'بس خيار واحد بعده بيناسب لائحتك، فدوّرت على غيره.',
                 'arabizi': 'Bas option wa7ad ba3do byenseb el list taba3ak, fa dawwart 3a ghayro.'},
    'none_left': {'en': 'None of the options shown fits your list any more, so I searched again.',
                  'ar': 'ولا خيار من اللي عرضتهن بعده بيناسب لائحتك، فدوّرت من جديد.',
                  'arabizi': 'Wala option men li 3radton ba3do byenseb el list taba3ak, fa dawwart men jdid.'},
    'not_current': {'en': 'Not current options now:', 'ar': 'ما عادوا خيارات حالية:',
                    'arabizi': 'Ma 3ad options 7aliye:'},
    'noted': {'en': 'Noted.', 'ar': 'تمام.', 'arabizi': 'Tamem.'},
    # A question about used offers while the list is new only (#592, V3 turn 3): only new offers were read, so Scout
    # says it cannot tell, and states no used price.
    'used_unknown': {'en': "These are new offers only. I didn't read any used offers, so I can't tell whether a used one "
                           "would be cheaper. Say so if you want me to include used or refurbished offers.",
                     'ar': 'هول عروض جديدة بس. ما قريت ولا عرض مستعمل، فما فيني قول إذا المستعمل بيطلع أرخص. قلّي إذا بدك '
                           'ضيف عروض مستعملة أو مجددة.',
                     'arabizi': 'Hawde 3orod jdide bas. Ma 2reet wala 3ard mosta3mal, fa ma fiye 2ol iza el mosta3mal '
                                'byetla3 arkhas. 2elle iza baddak zid 3orod mosta3mal aw refurbished.'},
    # Choosing the buyer's own link (#658): never confirmed as a pick, nothing re-read from an unreviewed seller.
    'choose_link': {'en': "That's your link, from a seller TechScout has not reviewed, so I can't confirm it as a pick. "
                          'If you trust the seller, buy it on its own page.',
                    'ar': 'هيدا الرابط اللي بعتّه، من بائع ما راجعه TechScout، فما فيني أكّده كاختيار. إذا بتوثق بالبائع، '
                          'اشتريه من صفحته.',
                    'arabizi': 'Hayda el link li ba3atto, men bayya3 TechScout ma raja3o, fa ma fiye akkdo ka ikhtiyar. '
                               'Iza btew2ad bel bayya3, eshtri men el page taba3o.'},
    'rejected_choice': {'en': 'That one is on your "not this" list. Undo it first if you want it.',
                        'ar': 'هيدا من اللي رفضتهن. رجّعه أول إذا بدك ياه.',
                        'arabizi': 'Hayda men li rafadton. Rajj3o awwal iza baddak yeh.'},
    'out_of_scope': {'en': "I compare phones, laptops, tablets, monitors and headphones from shops in Lebanon. I can't "
                           "deliver, take orders or payment: buying happens on the shop's site.",
                     'ar': 'بقارن تلفونات ولابتوبات وتابلتات وشاشات وسماعات من محلات بلبنان. ما فيني وصّل أو آخد طلبات أو '
                           'دفع: الشرا بيصير على موقع المحل.',
                     'arabizi': "Bqaren telefonet, laptops, tablets, screens w headphones men ma7alet b Lebnen. Ma fiye "
                                "wassel aw e5od orders aw daf3: el shira bisir 3a site el ma7al."},
    'stopped': {'en': 'Stopped. Your list is kept.', 'ar': 'وقّفت. لائحتك محفوظة.', 'arabizi': 'Wa22aft. El list mahfouza.'},
    'search_failed': {'en': 'The search could not finish. Your list is kept; try again.',
                      'ar': 'ما قدر البحث يخلص. لائحتك محفوظة، جرّب مرة تانية.',
                      'arabizi': 'El ba7es ma 2eder yekhlas. El list mahfouza, jarreb kamen marra.'},
}
# A code reply states only a price read in this turn (AGENTS.md evidence rule, #587 task 4.2); since #658 a refine
# states none: its cards carry the prices read now. An earlier price is never restated as current.
GONE_LINE = {'en': '{number}. {title} at {shop}: {reason}', 'ar': '{number}. {title} عند {shop}: {reason}',
             'arabizi': '{number}. {title} 3and {shop}: {reason}'}
# Why a card is not a current option after its re-check, in code's words (no price is repeated).
RECHECK_REASON = {
    rc.FAILED: {'en': "couldn't re-check it just now", 'ar': 'ما قدرت إرجع إفحصه هلق',
                'arabizi': "ma 2deret erja3 efa7so halla2"},
    rc.UNMATCHED: {'en': "couldn't re-check it: the listing changed", 'ar': 'ما قدرت إرجع إفحصه: الصفحة تغيّرت',
                   'arabizi': "ma 2deret erja3 efa7so: el listing tghayyar"},
    rc.OUT_OF_STOCK: {'en': 'the shop shows it out of stock now', 'ar': 'المحل عم يعرضه مش متوفر هلق',
                      'arabizi': 'el ma7al 3am ywarji mesh mitwaffer halla2'},
    rc.OVER_MAX: {'en': 'its price now is over your maximum', 'ar': 'سعره هلق فوق الحد الأقصى تبعك',
                  'arabizi': 'se3ro halla2 fo2 el max taba3ak'},
    rc.NOT_SUITABLE: {'en': 'it no longer fits your list', 'ar': 'ما عاد يناسب لائحتك',
                      'arabizi': 'ma 3ad ynesib el list taba3ak'},
}


def _lang(brief: Brief) -> str:
    return brief.language if brief.language in ('en', 'ar', 'arabizi') else 'en'


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _money_text(value) -> str:
    d = Decimal(str(value))
    return f'{d:,.0f}' if d == d.to_integral_value() else f'{d:,.2f}'


def _offer_title(entry: dict) -> str:
    o = entry.get('offer') or {}
    return str(o.get('title') or '').strip()[:120]


def question_text(brief: Brief, conversation: dict) -> str:
    """The pending question in the buyer's language, filled from the change it proposes."""
    q = brief.pending
    lang = _lang(brief)
    kind = q.kind
    c = q.change or {}
    value = c.get('value')
    fill = {}
    if kind in ('raise_max', 'check_max'):
        fill['amount'] = _money_text(value)
    elif kind == 'undo':
        if isinstance(value, dict) and 'offer' in value:
            entry = (conversation.get('offers') or {}).get(value['offer'], {})
            fill['offer'] = f'{entry.get("number", "")}. {_offer_title(entry)}'.strip('. ') or value['offer']
        else:
            fill['offer'] = (value or {}).get('words', '')
    elif kind == 'drop_need':
        fill['need'] = (value or {}).get('text', '')
    elif kind == 'replace_need':
        fill['need'], fill['new'] = (value or {}).get('from', ''), (value or {}).get('to', '')
    elif kind == 'widen_model':
        if value is None:
            kind = 'any_model'
        fill['model'] = value or ''
    elif kind == 'swap_model':
        fill['model'] = value or ''
    elif kind == 'soft':
        fill['need'] = value or ''
    elif kind == 'undo_change':
        rec = cu.find(conversation, value)
        fill['change'] = cu.label(rec, conversation.get('offers'), lang) if rec else ''
    return QUESTIONS.get(kind, QUESTIONS['clarify'])[lang].format(**fill)


def quick_replies(brief: Brief) -> list[dict]:
    """One-tap answers: Yes and No for a question that proposes one change."""
    q = brief.pending
    if q is None or q.change is None:
        return []
    yes, no = YES_NO[_lang(brief)]
    return [dict(text=yes, action=dict(type='answer', question=q.id, value='yes')),
            dict(text=no, action=dict(type='answer', question=q.id, value='no'))]


def card_rejected(brief: Brief, oid: str, entry: dict, conversation: dict | None = None) -> bool:
    """A card the buyer rejected: by its id, by brand or model words, by its stored state, or because it is the page of
    a rejected listing found again under another variant or query."""
    o = entry.get('offer') or {}
    if entry.get('state') == 'rejected' or brief.is_rejected(oid, str(o.get('title') or '')):
        return True
    page = listing_page(o.get('url'))
    if page is None or conversation is None:
        return False
    return any(listing_page((e.get('offer') or {}).get('url')) == page and brief.is_rejected(k, '')
               for k, e in (conversation.get('offers') or {}).items() if k != oid)


def suitable(brief: Brief, oid: str, entry: dict, conversation: dict | None = None) -> bool:
    """A card already checked that still fits the list: shown as a current option, not rejected, within the maximum,
    and new unless the buyer opted into used items. Its price and condition are those read when it was checked."""
    o = entry.get('offer') or {}
    if entry.get('state') != 'current' or o.get('tier') not in TIERS_SHOWN:
        return False
    if card_rejected(brief, oid, entry, conversation):
        return False
    if brief.max_usd is not None:
        price = o.get('price')
        if price is None or o.get('currency') not in (None, 'USD') or Decimal(str(price)) > Decimal(brief.max_usd):
            return False
    if brief.condition == 'new_only' and o.get('condition') in ('used', 'refurbished', 'open_box'):
        return False
    return True


STILL_FITS = {'en': 'Your options above still fit your list: {cards}. Pick one, or tell me what to change.',
              'ar': 'الخيارات اللي فوق بعدها بتناسب لائحتك: {cards}. اختار واحد، أو قلّي شو بدك تغيّر.',
              'arabizi': 'El options li fo2 ba3da btenseb el list taba3ak: {cards}. Na2e wa7ad, aw 2elle shu baddak '
                         't8ayyer.'}


def still_fits_line(brief: Brief, conversation: dict, n: int) -> str:
    """A line naming the options of the newest list that still fit the buyer's list, by number and title (no price:
    nothing was read in this turn), or '' when none does. Said after a reply that answers no shopping question, so
    the turn never ends with the buyer's options forgotten (#610)."""
    offers = conversation.get('offers') or {}
    listed = newest_list(conversation, n) or sorted(offers, key=lambda k: offers[k].get('number') or 0)
    fit = [oid for oid in listed if oid in offers and suitable(brief, oid, offers[oid], conversation)]
    if not fit:
        return ''
    cards = ', '.join(f'{offers[oid].get("number")}. {_offer_title(offers[oid])[:60]}' for oid in fit[:3])
    return '\n' + STILL_FITS[_lang(brief)].format(cards=cards)


def _same_need(brief: Brief, entry: dict, *, missing_ok: bool) -> bool:
    need = entry.get('need')
    return missing_ok if need is None else need == rc.need_key(brief)


def refine_candidates(brief: Brief, conversation: dict) -> list[str]:
    """The cards a refine may show, in order, before their re-check: first the current options that still fit the
    list (by number), then spare cards the searches already checked but did not show (revision row 4): earlier,
    unchecked or unavailable cards checked for the same need (``need_key``), not rejected, from a directory shop, of
    an identity and condition the list accepts and last read within the maximum. The re-check decides; this only
    chooses which pages are worth reading."""
    offers = conversation.get('offers') or {}
    current = sorted((oid for oid, e in offers.items()
                      if suitable(brief, oid, e, conversation) and _same_need(brief, e, missing_ok=True)),
                     key=lambda k: offers[k].get('number', 0))
    spare = []
    for oid, e in offers.items():
        o = e.get('offer') or {}
        if e.get('state') not in ('earlier', 'unchecked', 'unavailable') or oid in current:
            continue
        if not _same_need(brief, e, missing_ok=False) or card_rejected(brief, oid, e, conversation):
            continue
        if o.get('outside_directory') or o.get('identity') not in ('exact', 'near') or not o.get('url'):
            continue
        if brief.condition == 'new_only' and o.get('condition') in ('used', 'refurbished', 'open_box'):
            continue
        if brief.max_usd is not None:
            price = o.get('price')
            if price is None or o.get('currency') not in (None, 'USD') or Decimal(str(price)) > Decimal(brief.max_usd):
                continue
        spare.append(oid)
    order = {'best': 0, 'alternative': 1}
    spare.sort(key=lambda k: (offers[k].get('state') == 'unavailable', order.get(offers[k]['offer'].get('tier'), 2),
                              offers[k].get('number', 0)))
    return current + spare


def wish_order(b: Brief, offers: dict, shown: list[str], pages: dict) -> tuple[list[str], str | None]:
    """The suitable cards ``shown`` in this turn, ordered by the list's wishes (#587 task 4.3c,
    ``conversation_wishes``), and the code-written lines that explain the order (None when nothing was ordered).
    ``pages`` maps each card to its page as read in this turn; only these pages are evidence."""
    rows = [dict(oid=oid, number=offers[oid].get('number'), title=_offer_title(offers[oid]),
                 shop=(offers[oid].get('offer') or {}).get('shop', ''), offer=offers[oid].get('offer') or {},
                 page=pages.get(oid)) for oid in shown]
    ranked, block = cw.order(b, rows, _lang(b))
    return [r['oid'] for r in ranked], block


def _price_text(o: dict) -> str:
    """A price read in this turn, as the shop lists it (currency code and amount)."""
    return f'{o.get("currency") or ""} {_money_text(o["price"])}'.strip()


def reader_offers(conversation: dict) -> list[dict]:
    """The cards the reader may refer to: current ones first, then earlier ones, by number."""
    rows = []
    for oid, entry in (conversation.get('offers') or {}).items():
        o = entry.get('offer') or {}
        rows.append(dict(id=oid, number=entry.get('number'), title=_offer_title(entry), price_usd=o.get('price'),
                         condition=o.get('condition'), _current=entry.get('state') == 'current'))
    rows.sort(key=lambda r: (not r['_current'], r['number'] or 0))
    return [{k: v for k, v in r.items() if k != '_current'} for r in rows]


_USED_WORDS = re.compile(r'\bused\b|pre-?owned|refurb|second[- ]?hand|open[- ]?box|\brenewed\b|mosta3mal|msta3mal|'
                         r'musta3mal|mista3mal|مستعمل|مجدد', re.I)


def asks_about_used(text: str | None) -> bool:
    """The message mentions used, refurbished or open-box items (in English, Arabic or Arabizi)."""
    return bool(_USED_WORDS.search(text or ''))


def card_price(entry: dict) -> tuple | None:
    """A shown card's own price as (Decimal, currency), or None when it has no usable price."""
    o = (entry or {}).get('offer') or {}
    try:
        price = Decimal(str(o.get('price'))) if o.get('price') not in (None, '') else None
    except (InvalidOperation, ValueError):
        price = None
    if price is None or not price.is_finite() or price <= 0:
        return None
    return price, str(o.get('currency') or '').upper() or None


def newest_list(conversation: dict, n: int) -> list[str]:
    """The cards of the newest Scout message that listed offers before turn ``n``, in the order shown: what "the first"
    and "the second" mean (design section 3)."""
    offers = conversation.get('offers') or {}
    for m in reversed(conversation.get('messages') or []):
        if m.get('role') == 'scout' and m.get('turn', 0) < n and m.get('offers'):
            # The buyer's own link is shown apart, never one of "the first" or "the second" (#658).
            return [oid for oid in m['offers'] if isinstance(oid, str)
                    and (offers.get(oid) or {}).get('state') != BUYER_LINK]
    return []


# Ordinal words of the three languages: 1, 2, 3, or -1 for "last". Phrases that only look like one are removed first:
# "second-hand", "first time", "at last", "last year", "أول مرة", "marra tene". Arabizi and Arabic ordinals other than
# "first" count only with the article ("l tene", "التاني", "el akher"): alone they also mean "another" or "again"
# ("wa7ad tene", "بدي واحد تاني"). "Last" counts only as "the last (one)". These words only ever confirm or fill the
# reader's reference; when they disagree with it, Scout asks (``resolve_ordinals``).
_NOT_ORDINAL = re.compile(
    r"\b(?:first|second|1st|2nd)[\s-]*hand(?:ed)?\b|\bhand\b"
    r"|\b(?:first|second|third|last|1st|2nd|3rd)\s+(?:time|times|year|week|month|night|season|generation|gen)\b"
    r"|\b(?:on\s+)?second\s+thoughts?\b|\bat\s+(?:first|last)\b|\bfirst\s+of\s+all\b|\bfirst\s+thing\b"
    r"|\b(?:awwal|awal|2awwal|2awal)\s+(?:shi|marra|mara)\b|\bmarra\b|\bmara\b"
    r"|(?<!\w)(?:بالأول|بالاول)(?!\w)|(?<!\w)(?:ال)?(?:أول|اول)\s+(?:شي|مرة|مره)(?!\w)|(?<!\w)(?:مرة|مره)(?!\w)", re.I)
_ORDINALS = [
    (re.compile(r'\b(?:first|1st|awwal|awal|2awwal|2awal)\b|(?<!\w)(?:ال)?(?:أول|اول|أولى|اولى)(?!\w)', re.I), 1),
    (re.compile(r'\b(?:second|2nd)\b|\b(?:el|l)\s+(?:tene|tenye|tenyi|tani|2ani|tanye)\b'
                r'|(?<!\w)ال(?:تاني|ثاني|تانية|ثانية|تانيه|ثانيه)(?!\w)', re.I), 2),
    (re.compile(r'\b(?:third|3rd)\b|\b(?:el|l)\s+(?:talet|tellet|telet|3alet|talte)\b'
                r'|(?<!\w)ال(?:تالت|ثالث|تالتة|ثالثة|تالته|ثالثه)(?!\w)', re.I), 3),
    (re.compile(r'\bthe\s+(?:very\s+)?last(?:\s+one)?\b(?!\s+(?:time|year|week|month|night))'
                r'|\b(?:el|l)\s+(?:akher|akhir|a5er|a5ir)\b(?!\s+shi)'
                r'|(?<!\w)ال(?:أخير|اخير|أخيرة|اخيرة|أخيره|اخيره)(?!\w)', re.I), -1),
]
_FIRST_SEVERAL = re.compile(r'\b(?:first|awwal|awal)\s+(two|2|three|3|tnen|tleteh)\b|(?<!\w)(?:أول|اول)\s+(تنين|اتنين|ثلاثة|تلاتة)(?!\w)',
                            re.I)


def ordinal_positions(text: str) -> list[int]:
    """Card positions an ordinal in the message names ("the first one" -> [1], "compare the first two" -> [1, 2],
    "l awwal" -> [1], "التاني" -> [2], "the last one" -> [-1]), in order; [] when there is none."""
    t = _NOT_ORDINAL.sub(' ', text or '')
    several = _FIRST_SEVERAL.search(t)
    if several:
        word = (several.group(1) or several.group(2) or '').lower()
        return [1, 2] if word in ('two', '2', 'tnen', 'تنين', 'اتنين') else [1, 2, 3]
    found = []
    for pattern, position in _ORDINALS:
        m = pattern.search(t)
        if m:
            found.append((m.start(), position))
    return [p for _, p in sorted(found)]


# Price words that point at shown cards (weakness 1 after #610: "the cheapest of them" was read as a card that was not
# on screen). Only the reference form counts: "the cheapest one", "the cheapest of them/these", "the cheapest" ending a
# clause, "الأرخص", "el arkhas"; "show me the cheapest laptop with 16GB" asks for a search, not a card.
_REF_END = r'(?=\s*(?:one\b|ones\b|of\b|option\b|card\b|$|[.,!?;:؟،]|and\b|or\b|please\b|pls\b))'
_CHEAPEST = re.compile(r'\bthe\s+(?:very\s+)?(?:cheapest|least\s+expensive|lowest[- ]priced)\b' + _REF_END +
                       r'|(?<!\w)(?:الأرخص|الارخص)(?!\w)|(?<!\w)(?:أرخص|ارخص)\s+(?:واحد|وحدة|وحده|فيهن|فيهم|بينهن)(?!\w)'
                       r'|\b(?:el|l)\s+(?:arkhas|ar5as|arkhass|ar5ass)\b'
                       r'|\b(?:arkhas|ar5as)\s+(?:wa7ad|wa7de|wa7da|fihon|fiyon|benon)\b', re.I)
_DEAREST = re.compile(r'\bthe\s+(?:very\s+)?(?:most\s+expensive|priciest|highest[- ]priced)\b' + _REF_END +
                      r'|(?<!\w)(?:الأغلى|الاغلى)(?!\w)|(?<!\w)(?:أغلى|اغلى)\s+(?:واحد|وحدة|وحده|فيهن|فيهم|بينهن)(?!\w)'
                      r'|\b(?:el|l)\s+(?:a8la|aghla|a8le|aghle)\b'
                      r'|\b(?:a8la|aghla)\s+(?:wa7ad|wa7de|wa7da|fihon|fiyon|benon)\b', re.I)
# "The cheaper one" names a card only between two.
_CHEAPER = re.compile(r'\bthe\s+(?:cheaper|less\s+expensive|lower[- ]priced)\b' + _REF_END, re.I)
_DEARER = re.compile(r'\bthe\s+(?:more\s+expensive|pricier|higher[- ]priced)\b' + _REF_END, re.I)
# A card by its number ("number 2", "option 11", "#3", "رقم ٢", "ra2m 2").
_NUMBER_REF = re.compile(r'\b(?:number|no\.|option|card|choice)\s*#?\s*(\d{1,3})\b|(?<![\w#])#(\d{1,3})\b'
                         r'|(?<!\w)(?:رقم|الخيار|خيار)\s*([0-9٠-٩]{1,3})(?!\w)'
                         r'|\b(?:ra2m|raqam|ra2em|r2m)\s*(\d{1,3})\b', re.I)
_ARABIC_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')


def price_references(text: str, newest: list[str], prices: dict | None, numbers: dict | None = None
                     ) -> tuple[list[str], bool]:
    """Cards of the newest list the message names by price or by number, and whether a reference it makes cannot be
    resolved for certain (a tie, a card with no price or another currency, "the cheaper one" among three, a number
    not on the list). Prices are the cards' own, compared as Decimal in one currency."""
    t = _NOT_ORDINAL.sub(' ', text or '')
    targets, doubt = [], False
    words = [(_CHEAPEST, min, False), (_DEAREST, max, False), (_CHEAPER, min, True), (_DEARER, max, True)]
    found = [(m.start(), pick, pair) for rx, pick, pair in words for m in [rx.search(t)] if m]
    for _, pick, pair in sorted(found, key=lambda x: x[0]):
        if pair and len(newest) != 2:
            doubt = True
            continue
        priced = [(oid, (prices or {}).get(oid)) for oid in newest]
        if any(p is None or p[0] is None for _, p in priced) or len({p[1] for _, p in priced}) != 1:
            doubt = True
            continue
        best = pick(p[0] for _, p in priced)
        hits = [oid for oid, p in priced if p[0] == best]
        if len(hits) != 1:
            doubt = True
            continue
        targets.append(hits[0])
    for m in _NUMBER_REF.finditer(t):
        n = int(next(g for g in m.groups() if g).translate(_ARABIC_DIGITS))
        by_number = [oid for oid in newest if (numbers or {}).get(oid) == n]
        if by_number:
            targets.append(by_number[0])
        elif 1 <= n <= len(newest):
            targets.append(newest[n - 1])
        else:
            doubt = True
    return list(dict.fromkeys(targets)), doubt


def _names_offer(c: Change) -> str | None:
    """The card a change names (a like, a choice or a listing rejection), if any."""
    if c.field in ('liked', 'chosen') and isinstance(c.value, str):
        return c.value
    if c.field == 'rejected' and isinstance(c.value, dict) and isinstance(c.value.get('offer'), str):
        return c.value['offer']
    return None


def _with_offer(c: Change, oid: str) -> Change:
    """The same change naming another card."""
    if c.field in ('liked', 'chosen'):
        return replace(c, value=oid)
    return replace(c, value=dict(c.value, offer=oid))


def resolve_ordinals(reading, text: str, newest: list[str], numbers: dict | None = None, prices: dict | None = None):
    """"First", "second", "third" and "the last" mean cards of the newest list, in the order shown (design section 3).
    Card numbers keep counting across searches (10, 11, 12), so the reader can take "the first one" for another card
    (#592, V1 turn 5 of the live development run). The rule (review of #592, findings 1-4): code never overrides the
    reader. When the reader named no card and the message chooses, reacts to or asks about cards, code's ordinal fills
    the reference. When the reader's cards and code's agree, the reading stands. When they disagree, Scout asks which
    option the buyer means: the changes that name a card wait for the answer; the rest of the message still applies.
    Positions not on the list leave the reading as it is.

    One disagreement is not a doubt: the reader's own rule reads "the second one" as card number 2 (its prompt), while
    the newest list shows other cards (4, 5, 6). When every card the reader named has the number of the ordinal and none
    of them is on the newest list, the reader followed that rule, not the buyer's meaning: code's position stands, with
    no question (development conversations on the multi-step run, 3 Dec). ``numbers``: card id -> its number.

    Weakness 1 after #610 (reference understood broke on 3 of 10 cards): price words ("the cheapest of them", "the
    more expensive one", "الأرخص", "el arkhas") and card numbers ("number 2", "option 11") resolve here too, from the
    newest list's own prices (``prices``: card id -> (Decimal price, currency)). A card the reader named that is not on
    the newest list (an older list, or never shown) never stands against code's reading: code's card replaces it. A
    reference code cannot resolve for certain (a position past the list, a tie, a missing price) asks which option,
    whenever the message is about cards; nothing is guessed."""
    if reading is None or reading.failed or not newest:
        return reading
    positions = ordinal_positions(text)
    by_price, doubt = price_references(text, newest, prices, numbers)
    if any(p > len(newest) for p in positions):
        doubt = True
    if not positions and not by_price and not doubt:
        return reading
    named = list(dict.fromkeys(list(reading.references) + [o for o in map(_names_offer, reading.changes) if o]))
    about_cards = bool(named) or reading.intent in ('choose', 'feedback', 'ask_offers')

    def asked():
        return replace(reading, intent='unclear', question='reference', references=[],
                       changes=[c for c in reading.changes if _names_offer(c) is None])
    if doubt:
        return asked() if about_cards else reading
    targets = list(dict.fromkeys([newest[p - 1] if p > 0 else newest[-1] for p in positions] + by_price))
    if not named:
        if reading.intent in ('choose', 'feedback', 'ask_offers'):
            return replace(reading, references=targets)
        return reading
    if set(named) <= set(targets):
        return reading
    off_list = [o for o in named if o not in newest]
    if off_list and len(off_list) == len(named):
        # The reader's cards are all from another list or never shown: code's reading of the fixed words wins.
        if len(named) == 1 and len(targets) == 1:
            old, new = named[0], targets[0]
            return replace(reading, references=[new if r == old else r for r in reading.references],
                           changes=[_with_offer(c, new) if _names_offer(c) == old else c for c in reading.changes])
        if not any(_names_offer(c) for c in reading.changes):
            return replace(reading, references=targets)   # a question or comparison about those cards
    return asked()


def is_first(conversation: dict, n: int) -> bool:
    return not any(m.get('role') == 'scout' for m in conversation.get('messages') or [] if m.get('turn', 0) < n)


@dataclass
class Plan:
    """What ``prepare`` decided. ``run`` carries it out in its lane."""
    lane: str
    kind: str                     # ask | reply | refine | search | first_search | failed
    brief: Brief
    turn: int
    text: str | None = None
    reply: str | None = None
    shown: list[str] = field(default_factory=list)
    reading: dict | None = None
    spend: Decimal = Decimal('0')
    offers: dict | None = None    # the cards after this turn's re-check (None: unchanged)
    shop_requests: int = 0        # shop requests made while preparing (the re-check)
    card: dict | None = None      # the final card of a confirmed choice (#587 task 4.3a)
    background: bool = False      # a question asked while one search runs in the background (#625)
    uses_background: bool = False  # this turn takes the background search's offers (#625)
    references: list = field(default_factory=list)   # cards the buyer referred to, for the multi-step run (#585)
    lead: str | None = None       # code's line before a search's message: why it searched (#658)
    keep: list = field(default_factory=list)   # cards re-read in this turn that stay shown after the search (#658)
    fallback: 'Plan | None' = None   # the quick plan to run when the conversation's limits refuse this search (#658)


class Prepared:
    """A prepared turn: ``lane`` is 'quick' or 'search'; ``run`` returns the turn's output for the API (#584)."""

    def __init__(self, turns: 'ScoutTurns', conversation: dict, plan: Plan):
        if plan.offers is not None:
            conversation = dict(conversation, offers=plan.offers)   # the re-checked cards: a search starts from them
        self._turns, self._conversation, self.plan = turns, conversation, plan
        self.lane = plan.lane
        self.search_allowance_usd: Decimal | None = None   # set by the API: what this search may spend
        # Set by the API before ``run`` when ``uses_background``: the background search's result (``public``), or
        # None when it failed or was stopped (#625).
        self.background_result: dict | None = None

    @property
    def background(self) -> 'BackgroundSearch | None':
        """The search to start in the background while the buyer answers this turn's question (#625), or None."""
        if not self.plan.background:
            return None
        return BackgroundSearch(self._turns, self.plan.text or '', self.plan.turn, self.plan.brief.subject)

    @property
    def if_refused(self) -> 'Prepared | None':
        """What to run instead when the API refuses this search for a limit (#658): the refine of the cards that still
        fit, re-read in this turn. None: the API's refusal notice."""
        if self.plan.fallback is None or self.lane != SEARCH:
            return None
        return Prepared(self._turns, self._conversation, self.plan.fallback)

    @property
    def uses_background(self) -> bool:
        """This turn takes the background search's offers (so the API neither cancels it nor merges them again)."""
        return self.plan.uses_background

    @property
    def spend_usd(self) -> str:
        """What preparing cost (the reader's call), for the API's limits."""
        return format(self.plan.spend, 'f')

    @property
    def shop_requests(self) -> int:
        """Shop requests made by preparing (a re-check), for the API's limit when the turn ends without output."""
        return self.plan.shop_requests

    def run(self, emit: Callable[[dict], None], cancelled: Callable[[], bool]) -> dict:
        out = self._turns._run(self._conversation, self.plan, emit, cancelled, self.search_allowance_usd,
                               background=self.background_result)
        return with_changes(self._conversation, out, self.plan.turn)


class ScoutTurns:
    """The turn runner the conversation API calls (``TurnRunner`` in `app/scout/conversation_api.py`).

    reader_provider: the model provider for the reader (one strict call per typed message).
    runner_factory: makes a search runner (a ``ScoutAgent``) for one search.
    reader_budget: optional callable(run_id) -> budget for the reader's ledger reservation.
    shop_access: makes a ``(SafeWeb, ShopSearch)`` pair for a re-check, with the search's shop rules. When it is not
    given, the web and search of a runner made by ``runner_factory`` are used; a runner without them means no card can
    be re-checked (each says "couldn't re-check")."""

    def __init__(self, *, reader_provider, runner_factory: Callable[[], object], reader_budget=None, clock=utc_now,
                 design: str = 'A', shop_access: Callable[[], tuple] | None = None, mode: str = DEFAULT_TURN_MODE,
                 search_while_asking: bool = True):
        self.search_while_asking = search_while_asking   # #625: off keeps "ask, then search"
        if mode not in TURN_MODES:
            raise ValueError(f'unknown turn mode {mode!r}')
        self.mode = mode
        self.reader_provider = reader_provider
        self.runner_factory = runner_factory
        self.reader_budget = reader_budget
        self.clock = clock
        self.design = design
        self.shop_access = shop_access

    def _time(self, read_at, lang: str) -> str:
        """A read time for the buyer: Beirut time, the day only when not today (#658); UTC stays in the data."""
        return W.clock_text(read_at, lang, self.clock()) or {'en': 'just now', 'ar': 'هلق', 'arabizi': 'halla2'}[lang]

    def _access(self) -> tuple:
        if self.shop_access is not None:
            return self.shop_access()
        runner = self.runner_factory()
        web, search = getattr(runner, 'web', None), getattr(runner, 'search', None)
        if web is None or search is None or not hasattr(web, 'requests'):
            raise LookupError('no shop access for a re-check')
        return web, search

    def recheck(self, conversation: dict, b: Brief, oids: list[str], n: int) -> tuple[dict, dict, int]:
        """Re-read the cards ``oids`` in this turn (#587 task 4.2). Returns (each card's result, the cards with the
        results applied, shop requests made). A card that passed is 'current' with the offer and time read now; any
        other becomes 'unavailable' (not a current option; a buyer's rejection keeps its own state), with the outcome
        in ``recheck``."""
        run_id = f'recheck-{conversation.get("id", "x")}-{n}'
        results, requests = rc.recheck(self._access, conversation, b, oids, run_id=run_id)
        offers = copy.deepcopy(conversation.get('offers') or {})
        at = _stamp(self.clock())
        for oid, r in results.items():
            e = offers.get(oid)
            if e is None:
                continue
            if r.offer is not None:
                e['offer'], e['read_at'] = r.offer, r.read_at
            if e.get('state') != 'rejected':
                e['state'] = 'current' if r.current else 'unavailable'
            e['recheck'] = dict(outcome=r.outcome, at=at)
        return results, offers, requests

    # ------------------------------------------------------------------------------------------------ prepare
    def prepare(self, conversation: dict, turn: dict) -> Prepared:
        n = turn.get('n')
        brief = Brief.from_dict(conversation.get('brief') or Brief().to_dict())
        action, text = turn.get('action'), turn.get('text')
        if action is not None:
            plan = self._click(conversation, brief, n, action)
        else:
            plan = self._typed(conversation, brief, n, (text or '').strip())
        plan = self._with_background(conversation, plan)
        return Prepared(self, conversation, plan)

    # -------------------------------------------------------------------------------------- search while asking
    def _with_background(self, conversation: dict, plan: Plan) -> Plan:
        """A turn that would search while a background search for the same product runs or has finished (#625) takes
        that search's offers instead: the list (with the buyer's answer) is already applied; the offers are filtered by
        it and re-read before they are shown. Still running: the turn waits for it in the search lane."""
        bg = conversation.get('background')
        if not isinstance(bg, dict) or plan.kind not in ('search', 'run') or plan.lane != SEARCH:
            return plan
        b = plan.brief
        if b.exact_model is not None or b.models or b.subject is None or b.subject != bg.get('subject'):
            return plan   # the buyer now wants something else: a new search (the API stops the background one)
        if bg.get('state') == 'running':
            plan.kind, plan.uses_background = 'await_background', True
            return plan
        if bg.get('state') == 'done' and isinstance(bg.get('result'), dict):
            base = dict(conversation, offers=plan.offers) if plan.offers is not None else conversation
            new = self._from_background(base, plan, bg['result'])
            new.uses_background = True
            return new
        return plan

    def _from_background(self, conversation: dict, plan: Plan, public: dict) -> Plan:
        """The background search's offers, given card ids, filtered by the list as it stands now and re-read in this
        turn (``conversation_recheck``): the ones that pass are shown; if none does, a normal search with the list."""
        b, n = plan.brief, plan.turn
        offers, found = merge_offers(conversation.get('offers') or {}, public, b, self.clock())
        for oid in found:   # checked by the background run, not yet against the answer nor read in this turn
            offers[oid].update(state='unchecked', background=True)
        base = dict(conversation, offers=offers)
        candidates = [oid for oid in found if suitable(b, oid, dict(offers[oid], state='current'), base)]
        search = Plan(SEARCH, 'search', b, n, text=plan.text, reading=plan.reading, spend=plan.spend, offers=offers,
                      shop_requests=plan.shop_requests)
        candidates = candidates[:rc.RECHECK_OFFERS]
        if not candidates:
            return search
        results, rechecked, requests = self.recheck(base, b, candidates, n)
        after = dict(base, offers=rechecked)
        shown = []
        for oid in candidates:
            r = results[oid]
            if r.current and suitable(b, oid, rechecked[oid], after):
                shown.append(oid)
            elif r.current:
                r.outcome = rc.NOT_SUITABLE
                rechecked[oid].update(state='unavailable',
                                      recheck=dict(rechecked[oid]['recheck'], outcome=rc.NOT_SUITABLE))
        search.offers, search.shop_requests = rechecked, plan.shop_requests + requests
        if not shown:
            return search
        gone = [oid for oid in candidates if oid not in shown]
        shown, wish = wish_order(b, rechecked, shown, {oid: results[oid].page for oid in shown})
        reply = self._shown_lines(b, rechecked, shown, gone, results, wish, first=True)
        return Plan(QUICK, 'refine', b, n, reply=reply, shown=shown, reading=plan.reading, spend=plan.spend,
                    offers=rechecked, shop_requests=plan.shop_requests + requests)

    def _click(self, conversation: dict, brief: Brief, n: int, action: dict) -> Plan:
        offers = conversation.get('offers') or {}
        kind = action.get('type') if isinstance(action, dict) else None
        if kind == 'show_options':
            return Plan(SEARCH, 'search', brief, n, text=None)
        if kind == 'undo':
            return self._undo(conversation, brief, n, action.get('change'), None, confirmed=False)
        if kind == 'answer':
            # A one-tap answer to the pending question: "yes"/"no", or an open question's value ("Studying").
            q = brief.pending
            if q is None or action.get('question') != q.id:
                raise BriefError('that question is no longer open')
            value = action.get('value')
            if not isinstance(value, str) or not value.strip():
                raise BriefError('an answer needs a value')
            changes = []
            if q.kind == 'use':
                changes = [Change('use', 'add', value.strip(), value.strip())]
            out = apply_turn(brief, n, value.strip(), changes, offers)
            return self._after(conversation, brief, out, n, value.strip(), reading=None, intent='reply')
        if kind == 'choose' and isinstance(action.get('offer'), str) and action['offer'] in offers:
            return self._choose(conversation, copy.deepcopy(brief), n, action['offer'])
        out = apply_action(brief, n, action, {k: dict(title=_offer_title(e)) for k, e in offers.items()})
        b = out.brief
        if out.ask is not None:
            return self._question(b, n, conversation)
        if kind == 'choose':
            return self._choose(conversation, b, n, action['offer'])
        if kind == 'reject' or kind == 'remove_chip':
            return self._refine_or_search(conversation, b, n, None)
        return Plan(QUICK, 'reply', b, n, reply=REPLIES['noted'][_lang(b)])

    def _typed(self, conversation: dict, brief: Brief, n: int, text: str) -> Plan:
        offers = reader_offers(conversation)
        recent = [m for m in conversation.get('messages') or [] if m.get('turn', 0) < n]
        try:
            budget = self.reader_budget(f'reader-{conversation.get("id", "x")}-{n}') if self.reader_budget else None
        except Exception as exc:  # noqa: BLE001 - the ledger could not be reached: nothing was reserved or sent
            log.exception("conversation %s turn %s: the reader's ledger job could not be opened",
                          conversation.get('id'), n)
            raise TurnStopped('the ledger could not be reached', spend=Decimal('0')) from exc
        # The reader's holds are followed as a search's are (``CappedBudget``; the cap is never reached): a call that
        # raised after it was sent reports no usage, and would count as nothing (found in review, #665).
        held = CappedBudget(budget, READER_HOLDS_USD) if budget is not None else None
        raw = read_message(self.reader_provider, brief, offers, recent, text, budget=held if held is not None else budget)
        numbers = {oid: e.get('number') for oid, e in (conversation.get('offers') or {}).items() if isinstance(e, dict)}
        prices = {oid: card_price(e) for oid, e in (conversation.get('offers') or {}).items() if isinstance(e, dict)}
        tr = interpret(brief, n, text, offers, resolve_ordinals(raw, text, newest_list(conversation, n), numbers,
                                                                prices))
        reading = dict(status=tr.reading.status, intent=tr.intent, references=tr.references,
                       calls=tr.reading.calls, applied=[_change_view(c) for c in tr.outcome.applied],
                       refused=[[_change_view(c), r] for c, r in tr.outcome.refused],
                       asked=tr.outcome.ask.kind if tr.outcome.ask else None)
        spend = _reader_spend(tr.reading.calls)
        if held is not None:
            spend = max(spend, held._held)
        first = is_first(conversation, n)
        if tr.reading.language in ('en', 'ar', 'arabizi') and tr.outcome.brief.language != tr.reading.language \
                and not first:
            tr.outcome.brief.language = tr.reading.language   # replies only: the reader sees Arabizi code may miss
        if tr.reading.failed:
            b = copy.deepcopy(brief)
            b.language = carry_language(brief.language if not first else None, text)
            if first:
                # The first search never needs the list: it is today's evaluated search on the buyer's words.
                return Plan(SEARCH, 'first_search', b, n, text=text, reading=reading, spend=spend)
            return Plan(QUICK, 'failed', b, n, reply=REPLIES['failed'][_lang(b)], reading=reading, spend=spend)
        plan = self._after(conversation, brief, tr.outcome, n, text, reading=reading, intent=tr.intent,
                           references=tr.references, question=tr.question, first=first, read=tr.reading)
        if self.mode in RUN_MODES and plan.kind == 'search' and not first:
            plan.kind, plan.references = 'run', list(tr.references or ())   # the multi-step run (#585)
        plan.spend += spend
        return plan

    def _after(self, conversation: dict, before: Brief, out: Outcome, n: int, text: str, *, reading, intent=None,
               references=(), question=None, first=False, read=None) -> Plan:
        """The first row that applies to a message or a one-tap answer. ``read``: the reader's ``Reading`` (None for a
        click), which the hybrid mode uses to tell a question code fully answers from one the run should take."""
        b = out.brief
        lang = _lang(b)
        about_shown = bool(conversation.get('offers'))
        if first:
            gate = scope_gate.classify(text)
            if gate.answer_now:
                return Plan(SEARCH, 'first_search', b, n, text=text, reading=reading)   # today's code reply, no model
        else:
            gate = turn_scope(text, about_shown_offers=about_shown)
            if gate.answer_now:
                reply = scope_gate.reply(gate, lang)
                fits = still_fits_line(b, conversation, n)
                if fits:
                    # Options are on screen: never ask the buyer to name a product again (#610: a declined delivery
                    # question ended with "tell me which phone ... you want" and no product).
                    reply = '\n'.join(x for x in reply.split('\n') if x != scope_gate.TEXT['ask_product'][lang])
                return Plan(QUICK, 'reply', b, n, reply=reply + fits, reading=reading)
            if intent == 'out_of_scope' and not out.applied and out.ask is None:
                # Delivery, payment, chit-chat or another product kind the regex gate misses: code's reply, no search.
                # The options that still fit stay named (#610: a declined delivery question ended with no product).
                return Plan(QUICK, 'reply', b, n, reading=reading,
                            reply=REPLIES['out_of_scope'][lang] + still_fits_line(b, conversation, n))
        if out.ask is not None:
            return self._question(b, n, conversation, reading)
        if first and links_in(text) and not (intent == 'unclear' and question in ('max_usd', 'currency')):
            # A link in the first message is read by today's search, whatever the reader made of the words around it:
            # "is this a good price? <link>" was read as unclear and answered "Which option do you mean?" with no
            # option on screen (#665). A question about the buyer's money ("for 500000?": which currency) is still
            # asked first.
            return Plan(SEARCH, 'first_search', b, n, text=text, reading=reading)
        if intent == 'unclear':
            kind = {'max_usd': 'budget', 'currency': 'budget_usd', 'reference': 'reference'}.get(question, 'clarify')
            if kind == 'reference' and not about_shown:
                kind = 'clarify'   # no card is on screen to point at
            ask(b, kind, n)
            return self._question(b, n, conversation, reading)
        if first:
            # Budget first (revision row 2): a broad request with no budget gets code's budget question, once. An
            # exact model, a link, "just show me" or a stated budget goes straight to today's search.
            broad = (b.exact_model is None and not b.models and b.max_usd is None and b.target_usd is None
                     and intent == 'need' and 'http' not in text.lower())
            if broad and b.questions_asked == 0:
                ask(b, 'budget', n)
                plan = self._question(b, n, conversation, reading)
                if self.search_while_asking and b.subject:
                    # #625, revision row 11: the message names a category, so today's evaluated search on the
                    # buyer's exact words starts in the background while the buyer answers.
                    plan.background, plan.text = True, text
                return plan
            return Plan(SEARCH, 'first_search', b, n, text=text, reading=reading)
        if intent == 'choose' and (b.chosen or references):
            oid = b.chosen or references[0]
            if oid in (conversation.get('offers') or {}):
                return self._choose(conversation, b, n, oid, reading)
        if intent == 'acknowledge' and not out.applied:
            return Plan(QUICK, 'reply', b, n, reply=REPLIES['thanks'][lang], reading=reading)
        if intent == 'ask_offers' and conversation.get('offers'):
            # steps: the run re-opens the cards and compares them (#585). hybrid: code answers when its answer covers
            # the whole message, else the run (``conversation_hybrid``).
            if self.mode == cs.STEPS or (self.mode == ch.HYBRID and not ch.code_answers(
                    read, intent, references, text, conversation)):
                return Plan(SEARCH, 'search', b, n, text=text, reading=reading)
            return self._answer(conversation, b, n, text, references, reading)
        # A plainly typed looser change applied at once (a raise, used items, another storage size; 4 Dec 2026)
        # lets in offers the cards shown never held: search again, as after a yes to a looser question.
        if out.applied and cu.loosens(before, b):
            return Plan(SEARCH, 'search', b, n, text=text, reading=reading)
        # Section 1 row 6: a rejection, a sort or a stricter limit ("make it $960 instead", read as a need) refines
        # the cards already checked; a new product, model, use, need or wish searches.
        if intent in ('feedback', 'reply', 'need') and out.applied and not any(
                c.field in ('subject', 'exact_model', 'use', 'requirements', 'preferences') for c in out.applied):
            return self._refine_or_search(conversation, b, n, text, reading)
        if out.answered == 'no':
            return Plan(QUICK, 'reply', b, n, reply=REPLIES['noted'][lang], reading=reading)
        if out.answered == 'yes':
            asked = before.pending.kind if before.pending is not None else None
            if asked == 'undo_change':   # the one tap that confirms a looser undo
                return self._undo(conversation, b, n, (before.pending.change or {}).get('value'), reading,
                                  confirmed=True)
            if asked in ('check_max', 'soft'):
                return self._refine_or_search(conversation, b, n, text, reading)   # stricter, or a wish
            return Plan(SEARCH, 'search', b, n, text=text, reading=reading)          # a looser list: search again
        if self.mode in ('run', cs.STEPS) and intent == 'feedback' and b.subject == before.subject \
                and b.exact_model == before.exact_model and b.models == before.models:
            # Revision row 7: a reaction ("like the first, but lighter") tries the spare offers first.
            return self._refine_or_search(conversation, b, n, text, reading, spare_only=True)
        return Plan(SEARCH, 'search', b, n, text=text, reading=reading)

    def _undo(self, conversation: dict, b: Brief, n: int, change_id, reading, *, confirmed: bool) -> Plan:
        """Undo one change the list took (#587 task 4.1b). A stricter or neutral undo applies at once; one that would
        loosen the list (a higher or no maximum, used items, an offer back, a hard need or the model dropped) is asked
        with one tap first, and a yes applies it, as every loosening is (revision row 13)."""
        lang = _lang(b)
        rec = cu.find(conversation, change_id)
        try:
            if rec is None:
                raise BriefError('unknown change')
            restored = cu.undo(b, rec, n)
        except BriefError:
            return Plan(QUICK, 'reply', b, n, reply=cu.NOT_UNDOABLE[lang], reading=reading)
        if cu.loosens(b, restored):
            if not confirmed:
                ask(b, 'undo_change', n, dict(field='undo', op='set', value=rec['id']))
                return self._question(b, n, conversation, reading)
            return Plan(SEARCH, 'search', restored, n, text=None, reading=reading)   # a looser list: search again
        if rec['field'] in ('use', 'preferences', 'liked', 'order', 'target_usd'):
            return Plan(QUICK, 'reply', restored, n, reply=cu.UNDONE[lang].format(got_it=cu.got_it(restored, conversation.get('offers'))),
                        reading=reading)
        return self._refine_or_search(conversation, restored, n, None, reading)   # stricter: re-check the cards

    def _question(self, b: Brief, n: int, conversation: dict, reading=None) -> Plan:
        return Plan(QUICK, 'ask', b, n, reply=question_text(b, conversation), reading=reading)

    def _choose(self, conversation: dict, b: Brief, n: int, oid: str, reading=None) -> Plan:
        entry = (conversation.get('offers') or {}).get(oid) or {}
        o = entry.get('offer') or {}
        if card_rejected(b, oid, entry, conversation):
            if b.chosen == oid:
                b.chosen = None
            return Plan(QUICK, 'reply', b, n, reply=REPLIES['rejected_choice'][_lang(b)], reading=reading)
        if entry.get('state') == BUYER_LINK:
            if b.chosen == oid:
                b.chosen = None
            return Plan(QUICK, 'reply', b, n, reply=REPLIES['choose_link'][_lang(b)], reading=reading)
        if b.chosen != oid:
            try:
                b = apply_action(b, n, dict(type='choose', offer=oid), set(conversation.get('offers') or {})).brief
            except BriefError:
                return Plan(QUICK, 'reply', b, n, reply=QUESTIONS['reference'][_lang(b)], reading=reading)
        # Only a card that passes a re-check in this turn is confirmed, with the price read now (#587 task 4.2).
        results, offers, requests = self.recheck(conversation, b, [oid], n)
        r = results[oid]
        lang = _lang(b)
        title, shop = _offer_title(entry), o.get('shop', '')
        if r.current and suitable(b, oid, offers[oid], dict(conversation, offers=offers)):
            now = offers[oid]['offer']
            reply = REPLIES['choose'][lang].format(time=self._time(offers[oid]['read_at'], lang),
                                                   price=_price_text(now))
            card = final_card(oid, offers[oid], r.page, lang)
            return Plan(QUICK, 'reply', b, n, reply=reply, shown=[oid], reading=reading, offers=offers,
                        shop_requests=requests, card=card)
        if r.current:   # read and checked, but the list no longer allows it
            r.outcome = rc.NOT_SUITABLE
            offers[oid].update(state='unavailable', recheck=dict(offers[oid]['recheck'], outcome=rc.NOT_SUITABLE))
        b.chosen = None
        if r.outcome in (rc.FAILED, rc.UNMATCHED):
            reply = REPLIES['choose_failed'][lang].format(title=title, shop=shop)
        else:
            reply = REPLIES['choose_gone'][lang].format(title=title, shop=shop, reason=RECHECK_REASON[r.outcome][lang])
        return Plan(QUICK, 'reply', b, n, reply=reply, reading=reading, offers=offers, shop_requests=requests)

    def _answer(self, conversation: dict, b: Brief, n: int, text: str, references, reading=None) -> Plan:
        """A question about cards on screen ("which is lighter?", "the second one's battery?", "compare the first two"),
        answered without a search (#585 3.2, #587 4.3b): the cards named (else the current options, at most three) are
        re-read in this turn and the answer is written by code from that read only (``conversation_answer``). A card
        that cannot be re-checked or no longer fits is named as not current, with no price. Only when nothing could be
        read at all does the turn search."""
        offers = conversation.get('offers') or {}
        refs = [r for r in dict.fromkeys(references or ()) if r in offers]
        if not refs:
            refs = sorted((oid for oid, e in offers.items() if e.get('state') == 'current'),
                          key=lambda k: offers[k].get('number', 0))
        wanted = [oid for oid in refs if not card_rejected(b, oid, offers[oid], conversation)]
        if refs and not wanted:
            return Plan(QUICK, 'reply', b, n, reply=REPLIES['rejected_choice'][_lang(b)], reading=reading)
        wanted = wanted[:rc.RECHECK_OFFERS]
        if not wanted:
            return Plan(SEARCH, 'search', b, n, text=text, reading=reading)
        results, new, requests = self.recheck(conversation, b, wanted, n)
        after = dict(conversation, offers=new)
        current = []
        for oid in wanted:
            r = results[oid]
            if r.current and suitable(b, oid, new[oid], after):
                current.append(oid)
            elif r.current:
                r.outcome = rc.NOT_SUITABLE
                new[oid].update(state='unavailable', recheck=dict(new[oid]['recheck'], outcome=rc.NOT_SUITABLE))
        if all(results[oid].outcome == rc.FAILED for oid in wanted):
            # Nothing could be read in this turn: no answer can cite a page, so the list searches again.
            return Plan(SEARCH, 'search', b, n, text=text, reading=reading, offers=new, shop_requests=requests)
        lang = _lang(b)
        lines = []
        if current:
            current, wish = wish_order(b, new, current, {oid: results[oid].page for oid in current})
            rows = [dict(number=new[oid].get('number'), title=_offer_title(new[oid]), shop=new[oid]['offer'].get('shop', ''),
                         offer=new[oid]['offer'], page=results[oid].page) for oid in current]
            read = max(new[oid].get('read_at') or '' for oid in current)
            lines.append(ca.compose(lang, text, rows, self._time(read, lang)))
            if wish:
                lines.append(wish)
        gone = [oid for oid in wanted if oid not in current]
        if gone:
            lines.append(REPLIES['not_current'][lang])
            for oid in gone:
                e = new[oid]
                lines.append(GONE_LINE[lang].format(number=e.get('number'), title=_offer_title(e),
                                                    shop=(e.get('offer') or {}).get('shop', ''),
                                                    reason=RECHECK_REASON[results[oid].outcome][lang]))
        if b.condition == 'new_only' and asks_about_used(text):
            lines.append(REPLIES['used_unknown'][lang])
        return Plan(QUICK, 'answer', b, n, reply='\n'.join(lines), shown=current, reading=reading, offers=new,
                    shop_requests=requests)

    def _refine_or_search(self, conversation: dict, b: Brief, n: int, text: str | None, reading=None, *,
                          spare_only: bool = False) -> Plan:
        """A rejection or a stricter limit: the checked cards that still fit, then spare ones (revision row 4), up to
        three, each re-read in this turn (#587 tasks 4.2 and 4.2b). The ones that pass are shown with the price read
        now; if none passes, or none is left to try, a new search."""
        candidates = refine_candidates(b, conversation)
        if spare_only:   # only offers not on screen: the buyer asked for something other than what is shown
            offers = conversation.get('offers') or {}
            candidates = [oid for oid in candidates if offers[oid].get('state') != 'current']
        candidates = candidates[:rc.RECHECK_OFFERS]
        if not candidates:
            return Plan(SEARCH, 'search', b, n, text=text, reading=reading)
        results, offers, requests = self.recheck(conversation, b, candidates, n)
        after = dict(conversation, offers=offers)
        shown = []
        for oid in candidates:
            r = results[oid]
            if r.current and suitable(b, oid, offers[oid], after):
                shown.append(oid)
            elif r.current:   # read and checked, but the list no longer allows it
                r.outcome = rc.NOT_SUITABLE
                offers[oid].update(state='unavailable', recheck=dict(offers[oid]['recheck'], outcome=rc.NOT_SUITABLE))
        lang = _lang(b)
        gone = [oid for oid in candidates if oid not in shown]
        if not shown:
            # Why the cards on screen went, before the new search's own message (#658).
            lead = [] if spare_only else [REPLIES['none_left'][lang]] + self._gone_lines(b, offers, gone, results)
            return Plan(SEARCH, 'search', b, n, text=text, reading=reading, offers=offers, shop_requests=requests,
                        lead='\n'.join(lead) or None)
        shown, wish = wish_order(b, offers, shown, {oid: results[oid].page for oid in shown})
        reply = self._shown_lines(b, offers, shown, gone, results, wish)
        refine = Plan(QUICK, 'refine', b, n, reply=reply, shown=shown, reading=reading, offers=offers,
                      shop_requests=requests)
        if len(shown) < MIN_OPTIONS:
            # #658 (Hasan's V1.4, V5.4): one card left is not a choice. Search with the list, as a later search does;
            # the card that still fits was re-read in this turn and stays on the list (``keep``) unless the search reads
            # it again. When the conversation's limits refuse the search, the refine is shown instead (``fallback``).
            return Plan(SEARCH, 'search', b, n, text=text, reading=reading, offers=offers, shop_requests=requests,
                        lead='\n'.join([REPLIES['few_left'][lang]] + self._gone_lines(b, offers, gone, results)),
                        keep=list(shown), fallback=refine)
        return refine

    def _shown_lines(self, b: Brief, offers: dict, shown: list[str], gone: list[str], results: dict,
                     wish: str | None = None, *, first: bool = False) -> str:
        """A refine's reply: one line above the cards (#658: the cards show each card's facts), the lines that explain
        the wishes' order, then the ones that are not current options. ``first``: these are the conversation's first
        options (the search while asking), so the line says what was found, not what still fits."""
        lang = _lang(b)
        read = max((offers[oid].get('read_at') or '' for oid in shown), default='')
        key = ('found' if first else 'refine') + ('_one' if len(shown) == 1 else '')
        lines = [REPLIES[key][lang].format(time=self._time(read, lang))]
        if wish:
            lines.append(wish)
        return '\n'.join(lines + self._gone_lines(b, offers, gone, results))

    def _gone_lines(self, b: Brief, offers: dict, gone: list[str], results: dict) -> list[str]:
        """The cards re-read in this turn that are not current options now, each with why (no price repeated)."""
        lang = _lang(b)
        if not gone:
            return []
        lines = [REPLIES['not_current'][lang]]
        for oid in gone:
            e = offers[oid]
            lines.append(GONE_LINE[lang].format(number=e.get('number'), title=_offer_title(e),
                                                shop=(e.get('offer') or {}).get('shop', ''),
                                                reason=RECHECK_REASON[results[oid].outcome][lang]))
        return lines

    # ---------------------------------------------------------------------------------------------------- run
    def _run(self, conversation: dict, plan: Plan, emit, cancelled, allowance: Decimal | None = None, *,
             background: dict | None = None) -> dict:
        b = plan.brief
        lang = _lang(b)
        if plan.kind == 'await_background':
            # The buyer answered before the background search ended; it has ended now (the API waits for it). Its
            # offers are filtered by the list and re-read; if none fits, or it failed, a normal search runs (#625).
            if not cancelled() and isinstance(background, dict):
                emit(dict(type='progress', kind='rechecking'))
                taken = self._from_background(conversation, plan, background)
                if taken.lane == QUICK:
                    return self._run(dict(conversation, offers=taken.offers), taken, emit, cancelled, allowance)
                conversation, plan = dict(conversation, offers=taken.offers), taken
            else:
                plan = Plan(**{**plan.__dict__, 'kind': 'search'})
        if plan.lane == QUICK:
            kind = 'question' if plan.kind == 'ask' else ('options' if plan.kind == 'refine' else 'answer')
            if plan.kind == 'failed':
                kind = 'notice'
            message = self._message(plan, kind, plan.reply, plan.shown, b)
            if plan.kind == 'failed':
                message['retry'] = True   # the page offers "Try again" (#665)
            if plan.card is not None:
                message['card'] = plan.card
            offers = copy.deepcopy(conversation.get('offers') or {})
            if plan.offers is not None:
                for oid in plan.shown:   # each card re-checked in this turn, as an event (revision row 10)
                    emit(dict(type='offer', id=oid, entry=copy.deepcopy(offers[oid])))
            return self._output(b, [message], offers, plan.spend, False, plan.shop_requests, plan.reading)
        if cancelled():
            return self._output(b, [self._message(plan, 'notice', REPLIES['stopped'][lang], [], b)],
                                copy.deepcopy(conversation.get('offers') or {}), plan.spend, False, plan.shop_requests,
                                plan.reading)
        run_id = f'scout-conv-{self.clock().strftime("%Y%m%dT%H%M%S")}-{uuid.uuid4().hex[:6]}'
        if plan.kind == 'first_search':
            request = first_search_request(plan.text or '', run_id, self.design)
        elif plan.kind == 'run':
            request = cs.steps_request(self, conversation, b, plan.text, run_id, plan.references)
        else:
            request = self.search_request(conversation, b, plan.text, run_id)
        emit(dict(type='progress', kind='searching'))   # the API's event shapes (#584)
        # Each card is sent as soon as the checker passes it, and dropped if a later step drops it (#624).
        stream = CardStream(conversation.get('offers') or {}, b, emit, self.clock)
        runner, cap, held = self._runner(allowance, emit, stream=stream)
        if plan.kind == 'run':
            try:   # the cards the run re-opens are checked as soon as they are read (#624)
                runner.on_reads = cs.LeadChecks(conversation, b, stream, run_id)
            except AttributeError:
                pass
        try:
            result = runner.run(request)
        except Exception:  # noqa: BLE001 - the buyer sees a fixed message; the list is kept
            log.exception('conversation %s turn %s: the search failed (%s)', conversation.get('id'), plan.turn, run_id)
            stream.finish({}, [], None, kept=conversation.get('offers') or {})
            # What the failed search can have spent: what its ledger budget held when it failed (``failed_spend``).
            notice = dict(self._message(plan, 'notice', REPLIES['search_failed'][lang], [], b), retry=RETRY_LIST)
            return self._output(b, [notice], copy.deepcopy(conversation.get('offers') or {}),
                                plan.spend + failed_spend(held, cap), True, plan.shop_requests, plan.reading)
        public = result.public() if hasattr(result, 'public') else dict(result)
        if plan.kind == 'run':
            return cs.run_output(self, conversation, plan, public, stream, cap)
        offers, shown = merge_offers(conversation.get('offers') or {}, public, b, stream.stamp(), stream.reserved)
        status = public.get('status')
        wish = None
        if status != 'clarify':
            shown = kept_after_search(plan, conversation, offers, shown, public)
            # The options ordered by the wishes, from the product data this run read (#587 4.3c).
            shown, wish = wish_order(b, offers, shown, cw.search_pages(public, offers, shown))
        stream.finish(offers, shown, public)
        spend = plan.spend + search_spend(public, cap)
        kind = 'question' if status == 'clarify' else ('options' if shown else 'answer')
        if plan.kind == 'first_search' and b.language is None:
            b.language = carry_language(None, plan.text or '')
        text = chat_text(public, bool(shown))
        if wish:
            text = f'{text}\n\n{wish}' if text else wish
        if plan.lead and status != 'clarify':
            text = f'{plan.lead}\n{text}' if text else plan.lead
        # The buyer's own link: its card apart (never an option or a pick) and why it was left out or not read (#658).
        links = buyer_link_cards(offers, public, plan.text) if status != 'clarify' else []
        text = with_link_lines(text, offers, links, public, _lang(b), unreadable_only=status == 'clarify')
        message = self._message(plan, kind, text, shown + links, b, run_id=public.get('run_id'))
        mark_search_message(message, public, offers, shown, status != 'clarify', b.max_usd)
        return self._output(b, [message], offers, spend, True,
                            plan.shop_requests + int(public.get('retailer_requests') or 0), plan.reading, run=public)

    def _runner(self, allowance, emit, cancelled=None, stream: 'CardStream | None' = None):
        """A search runner kept within ``allowance`` (and the turn cap): every model call reserves its worst case
        first; once the allowance is used up, or ``cancelled()`` turns true, further calls are refused and the run ends
        with its honest fallback answer (#584 limits). With ``stream``, the offers the checker passes are sent as cards
        at once (#624)."""
        runner = self.runner_factory()
        cap = SEARCH_CAP_USD if allowance is None else min(SEARCH_CAP_USD, Decimal(str(allowance)))
        inner_factory = getattr(runner, 'budget_factory', None)
        # The ledger budgets this search opened (one, normally), for ``failed_spend``; None when the runner has no
        # budget factory, so what it spends cannot be known here.
        held: list | None = None
        if inner_factory is not None:
            held = []

            def factory(run_id):
                budget, job = _capped(inner_factory(run_id), cap, cancelled)
                held.append(budget)
                return budget, job
            runner.budget_factory = factory

        def on_event(e):
            if stream is not None and isinstance(e, dict) and e.get('kind') == 'checked':
                stream.checked(e.get('offers'))
            else:
                emit(dict(type='progress', kind='searching'))   # never the model's notes
        try:
            runner.on_event = on_event
        except AttributeError:
            pass
        try:
            # The chat keeps the sentences of a summary that code can confirm (``agent.salvaged``, #665).
            runner.keep_confirmed_sentences = True
        except AttributeError:
            pass
        return runner, cap, held

    def search_request(self, conversation: dict, b: Brief, latest: str | None, run_id: str) -> dict:
        """A later search: the list for the checker, the buyer's words still in force for the model, earlier offers
        as leads (never evidence) and what the buyer rejected (task 3.3)."""
        offers = conversation.get('offers') or {}
        earlier, excluded = [], []
        for oid, e in sorted(offers.items(), key=lambda kv: kv[1].get('number', 0)):
            o = e.get('offer') or {}
            row = dict(title=_offer_title(e), shop=o.get('shop'), url=o.get('url'))
            if card_rejected(b, oid, e, conversation):
                excluded.append(row)
            elif e.get('state') == BUYER_LINK:
                continue   # the buyer's own link is never a lead (#658); a link in this message is read below
            elif len(earlier) < MAX_EARLIER_LEADS:
                earlier.append(dict(row, price_usd=o.get('price'), read_at=e.get('read_at'),
                                    note='lead, not evidence: open it again before proposing it'))
        text = model_text(b) or (latest or '')
        from app.scout.links import links_in
        links = [u for u in links_in(latest) if u not in text]
        if links:
            # A link in this message is read in this search, as in a first message (#658; buyer contract): the
            # search reads the links in its request text.
            text = '\n'.join([text] + links)
        request = checker_request(b, text, run_id, self.design)
        request['conversation'] = dict(latest_message=(latest or '')[:1500], earlier_offers=earlier, excluded=excluded,
                                       rejected_words=[r['words'] for r in b.rejected if 'words' in r])
        return request

    def _message(self, plan: Plan, kind: str, text: str, shown: list[str], b: Brief, run_id: str | None = None) -> dict:
        m = dict(turn=plan.turn, role='scout', kind=kind, text=text, offers=list(shown),
                 quick_replies=quick_replies(b) if kind == 'question' else [], at=_stamp(self.clock()), lang=_lang(b))
        if run_id:
            m['run_id'] = run_id
        return m

    def _output(self, b: Brief, messages: list[dict], offers: dict, spend: Decimal, searched: bool, requests: int,
                reading, run: dict | None = None) -> dict:
        out = dict(brief=b.to_dict(), messages=messages, offers=offers, spend_usd=format(spend, 'f'), searched=searched,
                   shop_requests=requests, notice=None, reading=reading)
        if run is not None:
            out['run'] = run
        return out


def kept_after_search(plan: Plan, conversation: dict, offers: dict, shown: list[str], public: dict | None = None
                      ) -> list[str]:
    """The cards a refine re-read in this turn before it searched for more (#658, ``Plan.keep``), added after the
    search's own options when the search did not read them again (``merge_offers`` just made them 'earlier'). A card
    whose listing page the search read again keeps the search's verdict. Each one passed its re-check in this turn, so
    its price is current."""
    before = conversation.get('offers') or {}
    read_again = {listing_page(o.get('url')) for o in (public or {}).get('offers') or [] if isinstance(o, dict)}
    out = list(shown)
    for oid in plan.keep:
        entry = before.get(oid)
        if oid in out or entry is None or entry.get('state') != 'current' or (offers.get(oid) or {}).get('state') != \
                'earlier' or card_rejected(plan.brief, oid, entry, dict(conversation, offers=offers)):
            continue
        if listing_page((entry.get('offer') or {}).get('url')) in read_again - {None}:
            continue
        offers[oid] = copy.deepcopy(entry)
        out.append(oid)
    return out


class TurnStopped(RuntimeError):
    """A turn that ended in ``prepare`` with a known cost. The API reads ``spend_usd`` from any exception a runner
    raises (``conversation_api.TurnFailed`` has the same field) and settles the turn at that amount."""

    def __init__(self, message: str, *, spend: Decimal):
        super().__init__(message)
        self.spend_usd = format(spend, 'f')


def failed_spend(held: list | None, cap: Decimal) -> Decimal:
    """What a search that raised can have spent, for the conversation's limits (#665: on 3 Dec 2026 a search that
    failed before any model call still counted its whole USD 1.00 allowance, and a few such failures would use up the
    page's day). ``held``: the ``CappedBudget`` of each ledger job the search opened. Each holds its settled calls at
    their real cost and every call that was reserved and not settled at its worst case, so the sum is never less than
    the real spend; a search that failed before it reserved anything spent nothing. With no ledger budget at all
    (``held`` is None) the cost cannot be known and the whole allowance counts, as before."""
    if held is None:
        return cap
    return min(cap, sum((b._held for b in held), Decimal('0')))


def search_spend(public: dict, cap: Decimal) -> Decimal:
    """What a search spent (settled + uncertain); no cost reported counts at its whole allowance, never zero."""
    spent = public.get('spend') if isinstance(public.get('spend'), dict) else None
    if spent is None or spent.get('settled_usd') in (None, ''):
        return cap
    return Decimal(str(spent['settled_usd'])) + Decimal(str(spent.get('uncertain_usd') or '0'))


class BackgroundSearch:
    """The search that runs while the buyer answers the budget question (#625, revision row 11): today's evaluated
    search on the buyer's exact first words (``first_search_request``), within the allowance the API reserved for it.
    The API runs it in its search lane and counts it toward the conversation's searches and money; its offers are shown
    only after a later turn filters them by the list and re-reads them. Stop refuses its further model calls (between
    steps); a call already sent finishes and its cost is counted."""

    def __init__(self, turns: 'ScoutTurns', text: str, turn: int, subject: str | None):
        self.turns, self.text, self.turn, self.subject = turns, text, turn, subject

    def run(self, cancelled: Callable[[], bool], allowance) -> dict:
        """Returns ``{'public': the search's result or None, 'spend_usd': Decimal text, 'shop_requests': int,
        'started': bool}``. A failed search counts what its ledger budget held (``failed_spend``), never less."""
        if cancelled():
            return dict(public=None, spend_usd='0', shop_requests=0, started=False)
        t = self.turns
        run_id = f'scout-conv-{t.clock().strftime("%Y%m%dT%H%M%S")}-{uuid.uuid4().hex[:6]}'
        request = first_search_request(self.text, run_id, t.design)
        runner, cap, held = t._runner(allowance, lambda e: None, cancelled)
        try:
            result = runner.run(request)
        except Exception:  # noqa: BLE001 - a failed background search: the answer turn searches normally
            log.exception('the search while asking failed (%s)', run_id)
            return dict(public=None, spend_usd=format(failed_spend(held, cap), 'f'), shop_requests=0, started=True)
        public = result.public() if hasattr(result, 'public') else dict(result)
        requests = public.get('retailer_requests')
        out = dict(public=public, spend_usd=format(search_spend(public, cap), 'f'),
                   shop_requests=requests if type(requests) is int and requests >= 0 else 0, started=True)
        if cancelled():
            out['public'] = None   # stopped: what it found is not used; what it spent still counts
        return out


def with_changes(conversation: dict, out: dict, turn: int) -> dict:
    """Add to the turn's first Scout message each change the list took in this turn, with its undo action, and the
    "Got it" line: what the list now holds, from its chips (#587 task 4.1b, revision row 9)."""
    messages = out.get('messages') or []
    if not messages:
        return out
    try:
        before = Brief.from_dict(conversation.get('brief') or Brief().to_dict())
        after = Brief.from_dict(out['brief'])
    except (BriefError, KeyError, TypeError):
        return out
    offers = dict(conversation.get('offers') or {}, **(out.get('offers') or {}))
    # A card the list rejects is shown as rejected, whatever state it had (a rejection applied without a search left
    # it 'current'); a card whose rejection was undone is 'earlier': it is shown again only after a re-check.
    marked = {}
    for oid, e in offers.items():
        rejected = card_rejected(after, oid, dict(e, state=None), dict(conversation, offers=offers))
        if rejected and e.get('state') != 'rejected':
            marked[oid] = dict(e, state='rejected')
        elif not rejected and e.get('state') == 'rejected':
            marked[oid] = dict(e, state='earlier')
    if marked:
        out['offers'] = dict(out.get('offers') or {}, **marked)
        offers.update(marked)
    # The tier each card had when this message was written: a later search can change a card's tier, and the heading
    # above an earlier message's cards must not change with it (#665).
    for m in messages:
        tiers = {oid: (offers[oid].get('offer') or {}).get('tier') for oid in m.get('offers') or [] if oid in offers}
        if tiers:
            m['tiers'] = tiers
    messages[0]['changes'] = cu.changes(before, after, turn, offers)
    messages[0]['got_it'] = cu.got_it(after, offers)
    return out


def final_card(oid: str, entry: dict, page: dict | None, lang: str) -> dict:
    """The final card of a confirmed choice (#587 task 4.3a), from the read in this turn only: the shop, the price read
    now (as listed; VAT and delivery not checked), stock as the shop states it now, condition as evidenced, the link, and that
    buying happens on the shop's site. Nothing is ordered or reserved."""
    o = entry['offer']
    quote = (page or {}).get('condition_quote')
    condition = o.get('condition') if o.get('condition') in ('new', 'used', 'refurbished', 'open_box') else 'unknown'
    if condition == 'new' and not quote:
        condition = 'unknown'   # "new" only with the shop's own wording read now
    return dict(offer=oid, number=entry.get('number'), title=_offer_title(entry), shop=o.get('shop', ''),
                price=o.get('price'), currency=o.get('currency'), price_note='listed price; VAT and delivery not checked',
                in_stock=True if o.get('in_stock') is True else None, condition=condition,
                condition_quote=quote[:60] if condition == 'new' else None, url=o.get('url'),
                read_at=entry.get('read_at'), buy_note="Buying happens on the shop's site; Scout orders nothing.",
                facts=dict(stock=ca.facts(o, page, 'stock', lang), condition=ca.facts(o, page, 'condition', lang)))


def merge_offers(existing: dict, public: dict, b: Brief, now: datetime,
                 reserved: dict | None = None) -> tuple[dict, list[str]]:
    """Give each checked offer of a search its card id: the same listing keeps its id across turns; new ones get the
    next number. Offers of this search that fit become 'current'; earlier current ones become 'earlier'; ones the
    buyer rejected never come back as current. ``reserved`` maps card keys to the ids already sent to the page in this
    run (#624), so a card keeps its id from its first event to the saved turn."""
    offers = copy.deepcopy(existing)
    for e in offers.values():
        if e.get('state') == 'current':
            e['state'] = 'earlier'
    by_url = {_card_key(e.get('offer') or {}): oid for oid, e in offers.items()}
    for key, oid in (reserved or {}).items():
        by_url.setdefault(key, oid)
    # A rejected listing stays rejected when a search finds its page again with another variant or query.
    rejected_pages = {listing_page((e.get('offer') or {}).get('url')) for oid, e in offers.items()
                      if b.is_rejected(oid, '')} - {None}
    numbers = [e.get('number', 0) for e in offers.values()] + [int(oid[1:]) for oid in (reserved or {}).values()]
    shown = []
    read_at = _stamp(now)
    for o in public.get('offers') or []:
        if not isinstance(o, dict):
            continue
        url = o.get('url')
        key = _card_key(o)
        oid = by_url.get(key)
        if oid in shown:
            continue   # the same card twice in one search: the first (better tier) stays
        if oid is None:
            nxt = max(numbers, default=0) + 1
            numbers.append(nxt)
            oid = f'o{nxt}'
            offers[oid] = dict(number=nxt)
            by_url[key] = oid
        elif oid not in offers:   # an id reserved by this run's earlier event
            offers[oid] = dict(number=int(oid[1:]))
        rejected = b.is_rejected(oid, str(o.get('title') or '')) or listing_page(url) in rejected_pages
        if o.get('tier') in TIERS_SHOWN and not rejected:
            state = 'current'
            shown.append(oid)
        elif rejected:
            state = 'rejected'
        elif o.get('outside_directory') or o.get('tier') == 'buyer_listing':
            # The buyer's own link to a seller TechScout has not reviewed (#658, buyer contract): shown apart, never an
            # option or a pick; checked and excluded keeps its tier 'rejected' (``buyer_link_cards``).
            state = BUYER_LINK
        else:
            state = 'unavailable' if o.get('tier') == 'unavailable' else 'unchecked'
        offers[oid].update(state=state, offer=o, read_at=read_at, need=rc.need_key(b))
        offers[oid].pop('recheck', None)
    return offers, shown


def chat_text(public: dict, cards: bool) -> str:
    """A search's message as the chat shows it (#665); the run record and the single-search page keep the whole
    message. Two things are left out, using the parts the run reports (``RunResult.parts``; a result without them is
    shown as it is): the lines about which shops were searched on their sites or in an older catalogue file (wording
    for the team, no use to a buyer), and, when code replaced the model's summary and ``cards`` are shown under the
    message, the offers listed again as text (the run's ``brief`` replacement says so in one line)."""
    text = public.get('message') or ''
    parts = public.get('parts')
    if not isinstance(parts, dict):
        return text
    coverage = parts.get('catalogue') if isinstance(parts.get('catalogue'), dict) else {}
    dropped = {line for line in coverage.values() if isinstance(line, str) and line}
    text = '\n'.join(line for line in text.split('\n') if line not in dropped)   # whole lines only
    summary, brief = parts.get('summary'), parts.get('brief')
    if cards and parts.get('replaced') and isinstance(summary, str) and summary and isinstance(brief, str) and brief \
            and summary in text:
        text = text.replace(summary, brief, 1)
    return text.strip()


EXCLUDED_SHOWN = 3
# A message's ``retry`` when the turn saved the list before its search failed or ran out of time: after a click (a
# tapped "Yes", which is applied and cannot be tapped again) the page's Try again searches with the list as it stands.
# A turn that changed nothing has ``retry: true``: the page sends the same words or the same click again.
RETRY_LIST = 'list'


def excluded_cards(offers: dict, public: dict, max_usd=None) -> list[dict]:
    """The cards of this search that the checker read and excluded, with why, for an answer that shows no option
    (#665: a reply named an offer and its price, and there was no card or link to open). At most ``EXCLUDED_SHOWN``,
    in the search's order; never a card the buyer rejected, never a listing of a seller outside the directory or a
    link the checker excluded (those are shown apart, as the buyer's link) and never one without a page to open.

    Why, the first that applies, facts read from the page before the model's judgment: 'not_new' (used, refurbished
    or open box), 'over_max' (its USD price is over the list's maximum ``max_usd``, or the checker said so),
    'out_of_stock', 'different' (the checker found it is another product, or a similar one that does not meet what
    was asked), 'unmet', else 'other'. A "similar" verdict alone is not a reason: it is also what a listing gets
    that no model reviewed."""
    try:
        ceiling = Decimal(str(max_usd)) if max_usd not in (None, '') else None
    except ArithmeticError:
        ceiling = None
    ids = {}
    for oid, e in offers.items():
        ids.setdefault(_card_key(e.get('offer') or {}), oid)
    out = []
    for o in public.get('offers') or []:
        if not isinstance(o, dict) or o.get('tier') not in ('rejected', 'unavailable') or o.get('outside_directory') \
                or not o.get('url'):
            continue
        oid = ids.get(_card_key(o))
        if oid is None or offers[oid].get('state') in ('rejected', BUYER_LINK) or any(x['offer'] == oid for x in out):
            continue
        downgrades = ' '.join(str(d) for d in o.get('downgrades') or [])
        unmet = 'does not meet' in downgrades
        try:
            price = Decimal(str(o['price'])) if (o.get('currency') or 'USD').upper() == 'USD' else None
        except (ArithmeticError, KeyError, TypeError):
            price = None
        if o.get('condition') in ('used', 'refurbished', 'open_box'):
            why = 'not_new'
        elif 'over the stated maximum' in downgrades or (ceiling is not None and price is not None and price > ceiling):
            why = 'over_max'
        elif o.get('tier') == 'unavailable' or o.get('in_stock') is False:
            why = 'out_of_stock'
        elif o.get('identity') == 'different' or (o.get('identity') == 'near' and unmet):
            why = 'different'
        elif unmet:
            why = 'unmet'
        else:
            why = 'other'
        out.append(dict(offer=oid, why=why))
        if len(out) == EXCLUDED_SHOWN:
            break
    return out


def mark_search_message(message: dict, public: dict, offers: dict, shown: list[str], answered: bool,
                        max_usd=None) -> None:
    """What the page needs beside a search's text (#665): ``retry`` (``RETRY_LIST``) when the search ended without an
    answer of its own (its fallback: out of time, a failed model call), so the page offers "Try again"; and
    ``excluded``, the cards the search read and excluded, when the answer shows no option."""
    if public.get('fallback'):
        message['retry'] = RETRY_LIST
    # After a fallback no model reviewed the listings, so the checker's verdicts on them are defaults, not reasons.
    if answered and not shown and not public.get('fallback'):
        excluded = excluded_cards(offers, public, max_usd)
        if excluded:
            message['excluded'] = excluded


def buyer_link_cards(offers: dict, public: dict, text: str | None) -> list[str]:
    """The cards of this search that come from a link the buyer sent (#658, buyer contract "A link to a seller outside
    the directory"): a listing from a seller TechScout has not reviewed (tier ``buyer_listing``, or ``rejected`` when it
    was checked and excluded), or a directory shop's page the buyer linked that the checker excluded. They get the state
    ``BUYER_LINK``: the page shows them in their own group, labelled as the buyer's link; they are never an option, never
    a pick and never a lead. A card the buyer rejected stays rejected."""
    from app.scout.links import links_in
    pages = {listing_page(u) for u in links_in(text or '')} - {None}
    ids = {}
    for oid, e in offers.items():
        ids.setdefault(_card_key(e.get('offer') or {}), oid)
    out = []
    for o in public.get('offers') or []:
        if not isinstance(o, dict):
            continue
        oid = ids.get(_card_key(o))
        if oid is None or oid in out:
            continue
        e = offers[oid]
        linked = o.get('tier') == 'rejected' and listing_page(o.get('url')) in pages and e.get('state') == 'unchecked'
        if e.get('state') == BUYER_LINK or linked:
            e['state'] = BUYER_LINK
            out.append(oid)
    return out


def link_lines(offers: dict, ids: list[str], public: dict, lang: str, said: str, *, unreadable_only: bool = False
               ) -> list[str]:
    """Code's lines about the buyer's links, in the buyer's language, that ``said`` does not hold yet: why a link could
    not be read (the search's own wording, ``links.link_notes``), and why a link that was read is not one of the options
    (#658). A buyer's listing that is shown has its fixed label in the search's message already."""
    from types import SimpleNamespace
    from app.scout.links import link_notes
    rows = [r for r in public.get('buyer_links') or [] if isinstance(r, dict) and r.get('status')]
    checked = [SimpleNamespace(evidence=o.get('evidence') or []) for o in public.get('offers') or [] if isinstance(o, dict)]
    lines = []
    try:
        lines = [x for x in link_notes(rows, checked, lang, unreadable_only=unreadable_only).split('\n') if x.strip()]
    except (KeyError, TypeError, ValueError):
        lines = []
    if not unreadable_only:
        for oid in ids:
            o = (offers.get(oid) or {}).get('offer') or {}
            if o.get('tier') != 'rejected':
                continue
            downgrades = ' '.join(str(d) for d in o.get('downgrades') or [])
            if 'over the stated maximum' in downgrades:
                why = 'over_max'
            elif o.get('identity') == 'different':
                why = 'different'
            elif o.get('condition') in ('used', 'refurbished', 'open_box'):
                why = 'not_new'
            elif 'does not meet' in downgrades:
                why = 'unmet'
            else:
                why = 'other'
            lines.append(LINK_EXCLUDED[lang].format(shop=o.get('shop') or '', reason=LINK_REASON[why][lang]))
    return [x for x in dict.fromkeys(lines) if x not in (said or '')]


def with_link_lines(text: str, offers: dict, ids: list[str], public: dict, lang: str, *,
                    unreadable_only: bool = False) -> str:
    extra = link_lines(offers, ids, public, lang, text, unreadable_only=unreadable_only)
    return '\n'.join([text] + extra) if text and extra else (text or '\n'.join(extra))


class CappedBudget:
    """A run's ledger budget that refuses a reservation once what it holds would pass ``cap``. A call holds its worst
    case while it runs; once it settles, it holds what it really cost (the whole worst case when the cost is unknown),
    and an unsent call holds nothing. So the run's real spend stays within the cap, and settled calls no longer count
    at their worst case (#592: a later search was cut after three or four calls while it had spent a tenth of its
    allowance). Everything else is the ledger budget's."""

    def __init__(self, inner, cap: Decimal, cancelled=None):
        object.__setattr__(self, '_inner', inner)
        object.__setattr__(self, '_cap', cap)
        object.__setattr__(self, '_held', Decimal('0'))
        object.__setattr__(self, '_cancelled', cancelled)   # Stop: no further call is reserved (#625)

    def reserve_spend(self, amount):
        if self._cancelled is not None and self._cancelled():
            return None
        if amount is None:   # an unknown cost: the ledger refuses and records it
            return self._inner.reserve_spend(None) if self._inner is not None else None
        want = Decimal(str(amount))
        if self._held + want > self._cap:
            return None
        reservation = self._inner.reserve_spend(amount) if self._inner is not None else _Free()
        if reservation is None:
            return None
        object.__setattr__(self, '_held', self._held + want)
        return _Held(self, reservation, want)

    def _settled(self, want: Decimal, now: Decimal) -> None:
        object.__setattr__(self, '_held', self._held - want + now)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __setattr__(self, name, value):
        setattr(self._inner, name, value)


class _Held:
    """One reservation of a ``CappedBudget``: settling it tells the cap what the call really cost."""

    def __init__(self, budget: CappedBudget, inner, want: Decimal):
        self._budget, self._inner, self._want, self._open = budget, inner, want, True

    def commit(self, actual):
        self._inner.commit(actual)   # a refusal keeps the whole worst case held
        cost = None
        try:
            cost = Decimal(str(actual)) if actual is not None else None
        except ArithmeticError:
            pass
        if self._open and cost is not None and cost.is_finite() and Decimal('0') <= cost <= self._want:
            self._open = False
            self._budget._settled(self._want, cost)   # unknown or odd costs stay at the worst case

    def release(self):
        self._inner.release()
        if self._open:
            self._open = False
            self._budget._settled(self._want, Decimal('0'))   # never sent: nothing spent

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _Free:
    """A reservation when the run has no ledger budget (tests): records nothing."""

    def record(self, usage):
        pass

    def dispatch(self):
        pass

    def commit(self, actual):
        pass

    def release(self):
        pass


def _capped(made, cap: Decimal, cancelled=None):
    budget, job = made
    return CappedBudget(budget, cap, cancelled), job


def _card_key(o: dict) -> tuple:
    """One card per listing variant: a product page sells several variants (colours, storage)."""
    return (o.get('url'), o.get('variant'), None if o.get('url') else o.get('title'))


def model_text(b: Brief) -> str:
    """What a later search asks the model for, from the list only (buyer words and fixed code wording): the product,
    its use, hard needs, wishes and limits. The checker still reads its own terms from the brief."""
    lines = []
    if b.exact_model:
        lines.append(b.exact_model)
    elif b.models:
        # Alternatives (weakness 4 after #610): each one is searched, and only these count.
        lines.append('one of these models; search for each: ' + '; '.join(b.models))
    elif b.subject:
        lines.append(b.subject)
    if b.use:
        lines.append('for ' + ', '.join(b.use))
    lines += [r['text'] for r in b.requirements if r['hard']]
    soft = [r['text'] for r in b.requirements if not r['hard']] + list(b.preferences)
    if soft:
        lines.append('preferably ' + ', '.join(soft))
    rest = b.checker_text().split('\n')
    lines += [x for x in rest if x and x not in lines]
    return '\n'.join(lines)


def _change_view(c) -> dict | None:
    if not isinstance(c, Change):
        return None
    return dict(field=c.field, op=c.op, value=c.value, quote=c.quote)


def _reader_spend(calls: list[dict]) -> Decimal:
    total = Decimal('0')
    for c in calls or []:
        u = c.get('usage') or {}
        if u.get('actual_usd') not in (None, ''):
            total += Decimal(str(u['actual_usd']))
        elif u.get('reserved_usd') not in (None, ''):
            total += Decimal(str(u['reserved_usd']))   # unknown cost counts as its whole reservation, never zero
    return total


def _progress(event: dict) -> dict:
    """A small view of the search runner's progress event for the page."""
    if not isinstance(event, dict):
        return {}
    keep = ('kind', 'turn', 'at_s', 'finishing')
    return {k: event[k] for k in keep if k in event}
