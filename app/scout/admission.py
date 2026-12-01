"""The shop admission contract (#310): which shops may join ``config/scout-shops.json``, decided by code.

A candidate shop passes only if every check holds (``AGENTS.md``, Shop directory rule):

* ``lebanese``: a Lebanese phone number, a Lebanese address or a ``.lb`` domain, quoted from the shop's own pages;
* ``currency``: prices in USD or LBP, quoted from the shop's own structured data;
* ``delivery``: delivery or pickup in Lebanon, one sentence quoted from the shop's own pages;
* ``platform``: a platform the catalogue can read (Shopify, WooCommerce Store API, or a sitemap shop whose
  product pages publish schema.org data);
* ``robots``: robots.txt allows the catalogue listing and every page the evidence was read from;
* ``products`` (#402): a category of ours (phones, laptops, tablets, monitors, headphones and earbuds) counts
  with at least ``MIN_PER_CATEGORY`` priced products, and the shop needs ``MIN_TOTAL_PRODUCTS`` priced
  products across the categories that count; recounted from the priced items listed in the record;
* ``own_stock``: no marketplace or classifieds markers ("become a seller", "Sold by:", "post an ad",
  multi-vendor plugins, vendor-store sitemaps) on the pages read;
* ``not_duplicate``, ``not_blocked``, ``not_evaluation``: the host, domain, name and phone numbers are not
  already in the directory, the host is not (a subdomain of a host) in ``config/shop-admission/blocked.json``,
  and it is not mentioned in the evaluation request or expectations files. Those files are searched for the
  shop's host and name only; nothing else in them is read or shown.

``collect`` reads a few public pages per candidate through ``SafeWeb`` (robots.txt obeyed, 2 s a page) and
writes the evidence as ``config/shop-admission/<shop_id>.json``: URLs, page hashes and short quotes, never
anything secret. ``decide`` re-derives every check from that record: a quote counts only if it matches the
check's pattern, and the stored verdict is never trusted. Shop pages are data: they are matched against fixed
patterns, so no text on a page can change the contract or the decision.

``ci`` is the CI check: for every shop a pull request adds to the registry, or turns back on after it was
disabled, it requires a passing evidence
record, ``"trial": true``, and (with ``--live``) that every quote still occurs on the page it came from. A shop
whose ``trial`` flag is turned off needs a passing first read and spot-check in its record.

The same-day trial: ``first-read`` checks the shop's first full catalogue file, and ``spot-check`` re-reads
about 20 random catalogue pages live (at least 15) and compares price and stock. ``review-issue`` drafts (or,
with ``--open``, opens) the ``shop-review`` issue for a shop that did not pass; ``recheck`` collects fresh
evidence for listed shops admitted before the current contract, into ``var/shop-recheck/``; ``trials`` lists
trial shops past ``TRIAL_MAX_DAYS``.

    python -m app.scout.admission collect <shop_id> <origin> --name NAME --provenance TEXT
    python -m app.scout.admission decide <shop_id> [...]
    python -m app.scout.admission ci --base <git-ref> [--live]
    python -m app.scout.admission first-read <shop_id> --report <refresh-report.jsonl> [--catalog DIR]
    python -m app.scout.admission spot-check <shop_id> [--catalog DIR] [--pages 20]
    python -m app.scout.admission review-issue <shop_id> [...] [--open]
    python -m app.scout.admission recheck [<shop_id> ...] [--out DIR]
    python -m app.scout.admission trials
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import html as html_lib
import json
from pathlib import Path
import random
import re
import subprocess
import sys
from typing import Callable
from urllib.parse import unquote, urljoin, urlsplit

from app.scout import shops as shop_dir
from app.scout.web import FetchError, SafeWeb

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_DIR = ROOT / 'config' / 'shop-admission'
BLOCKED_PATH = EVIDENCE_DIR / 'blocked.json'
APPROVED_PATH = EVIDENCE_DIR / 'approved.json'   # the team's decisions on shop-review exceptions
REGISTRY_PATH = ROOT / 'config' / 'scout-shops.json'
CATALOG_DIR = ROOT / 'var' / 'scout-catalog'
# The frozen evaluation requests and their expectations. Only the shop's host and name are searched for.
EVALUATION_FILES = ('acceptance/scout/requests/eval-20.json', 'acceptance/scout/requests/eval-20-expectations.json',
                    'acceptance/scout/requests/holdout-10.json',
                    'acceptance/scout/requests/holdout-10-expectations.json',
                    'acceptance/scout/requests/holdout-10b.json',
                    'acceptance/scout/requests/holdout-10b-expectations.json',
                    'acceptance/scout/requests/holdout-20.json')
EVALUATION_DIRS = ('acceptance/scout/heldout/frozen',)

CONTRACT_VERSION = 2            # 2 (#402): per-category product rule, priced items listed in the record
# The product rule (#402): a category counts for a shop only when it has at least MIN_PER_CATEGORY priced
# products in it, and the shop needs at least MIN_TOTAL_PRODUCTS priced products across the categories that
# count. One category is enough, so specialists qualify; stray items (two tablets in an accessories shop) do
# not count, and a shop with almost nothing relevant stays out, since every shop costs nightly catalogue reads
# and a request in every search.
CATEGORIES = ('phones', 'laptops', 'tablets', 'monitors', 'audio')
MIN_PER_CATEGORY = 5
MIN_TOTAL_PRODUCTS = 15
MIN_CATEGORY_PRODUCTS = MIN_TOTAL_PRODUCTS   # the old name, kept for callers that print the minimum
ITEMS_PER_CATEGORY = 25         # priced items kept per category in the record, so CI can recount them
LISTING_PAGES = 10              # Shopify: up to 2,500 products counted (250 a page)
WOO_LISTING_PAGES = 20          # WooCommerce Store API: up to 2,000 products counted (100 a page)
WOO_PRODUCTS = '/wp-json/wc/store/v1/products'
WOO_CATEGORY_LIMIT = 12         # WooCommerce: the shop's categories of ours read, largest first (#466)
SITEMAP_PRICE_READS = 40        # sitemap shops: product pages read, at most, to find priced products
REVERIFY_ITEMS = 5              # CI --live: recorded products re-read to confirm the listing is real
# A robots.txt or listing that answers "slow down", times out or fails is not evidence either way: the
# record is marked incomplete and the shop is collected again later, never reported as failing. Once one
# listing page was read, platform and robots are settled and only the product count can stay open (#466).
TRANSIENT = frozenset({'RATE_LIMITED', 'RESTING', 'TIMEOUT', 'DEADLINE', 'NETWORK', 'HTTP_5XX', 'DNS'})
# Device words that also name other things (a paper notebook, a writing pad, a display stand): they count
# only next to a brand or an unambiguous device word.
AMBIGUOUS_WORDS = frozenset('''notebook notebooks pad tab display mobile mobiles surface buds band swift envy yoga
legion omen nitro predator pavilion aspire tuf rog beats xps honor moto poco wh wf
xiaomi huawei oppo realme vivo infinix tecno nokia motorola oneplus zte itel blackview jbl bose sennheiser
soundcore'''.split())
# Words that put a listing outside our categories even when it names a device (a book about phones, a blood
# pressure monitor, a baby monitor), on top of the catalogue's accessory words.
NOT_OURS = frozenset('''book books paperback hardcover novel edition stories blood pressure baby glucose
diffuser refill vacuum scale scooter scooters kettle purifier humidifier trimmer shaver toothbrush fryer blender
fan fans projector projectors bulb bulbs lamp drone drones gimbal tripod selfie cooler cooling controller
gamepad pencil pencils popsocket popsockets eartips lightbar screenbar supercharge'''.split())
# Accessories the word lists miss (#402): always outside our categories, wherever they stand in the title.
ACCESSORY_PHRASE = re.compile(r'\b(?:power\s?banks?|monitor\s(?:arms?|lights?|mounts?)|light\s?bars?|ring\s?lights?|'
                              r'(?:phone|pop)\s?grips?|magsafe\s(?:wallets?|cards?)|card\s?holders?|ear\s?tips|'
                              r'charging\s(?:pad|stand|station|dock|base)s?|selfie\s?sticks?|apple\spencil)\b',
                              re.IGNORECASE)
# Words that make a listing an accessory when they come before the first device word ("Leather wallet for
# iPhone"), but not after it ("iPhone 15 with MagSafe wallet" is still rare enough to accept).
LEADING_ACCESSORY = frozenset('wallet wallets grip grips tips ring'.split())
FOR_WORDS = frozenset('for compatible fits fit'.split())
# The device's kind, by the strongest word in the title: an explicit noun first, then a short noun that also
# names other things, then a model family, then a phone brand with a model ("Huawei Mate 60").
TYPE_WORDS = (
    ('audio', frozenset('headphone headphones headset headsets earbuds earbud earphone earphones airpods freebuds '
                        'buds'.split())),
    ('tablets', frozenset('tablet tablets ipad matepad'.split())),
    ('monitors', frozenset('monitor monitors'.split())),
    ('laptops', frozenset('laptop laptops notebook notebooks macbook chromebook'.split())),
    ('phones', frozenset('phone phones smartphone smartphones iphone mobile mobiles'.split())),
)
SHORT_TYPE_WORDS = (('tablets', frozenset({'tab', 'pad'})), ('monitors', frozenset({'display'})))
FAMILY_WORDS = (
    ('audio', frozenset('beats wh wf soundcore jbl bose sennheiser'.split())),
    ('monitors', frozenset('odyssey ultragear'.split())),
    ('laptops', frozenset('''thinkpad thinkbook ideapad yoga legion vivobook zenbook expertbook rog tuf pavilion
envy omen victus elitebook probook latitude inspiron vostro xps alienware aspire nitro predator swift
surface'''.split())),
    ('phones', frozenset('galaxy pixel redmi poco honor moto'.split())),
)
PHONE_BRANDS = frozenset('''xiaomi huawei oppo realme vivo infinix tecno nokia motorola oneplus zte itel blackview
honor'''.split())
PHONE_MODEL_WORDS = frozenset('mate nova pura nord reno find note magic spark camon pova hot zero edge razr blade'
                              .split())
WATTS = re.compile(r'\b\d+\s?(?:w|mah)\b', re.IGNORECASE)   # a charger or power bank, not a phone
# Arabic titles and slugs (#402): device words, and accessory words that put a listing outside our categories.
ARABIC_DEVICE = (
    ('audio', re.compile(r'سماعات|سماعة')),
    ('tablets', re.compile(r'تابلت|[اآأ]يباد|جهاز لوحي')),
    ('monitors', re.compile(r'شاشة (?:كمبيوتر|ألعاب|العاب)|مونيتور')),
    ('laptops', re.compile(r'لابتوب|لاب توب|(?:حاسوب|كمبيوتر) محمول|ماك ?بوك')),
    ('phones', re.compile(r'هاتف|جوال|موبايل|[اآأ]يفون|سمارت ?فون')),
)
ARABIC_ACCESSORY = re.compile(r'كفر|جراب|غطاء|شاحن|كابل|كيبل|حماية|لاصق|ستاند|حامل|بطارية|باور ?بانك|قلم')
# The shop's own category names that name one of ours ("Laptops", "Gaming Monitors", "Smartphones").
CATEGORY_NAME = re.compile(
    r'^(?:(?:gaming|business|new|all|apple|samsung|android|wireless|bluetooth|true wireless|computer|pc|office|'
    r'student|premium|5g)\s+)*(?P<n>smart ?phones?|mobile phones?|cell ?phones?|phones?|mobiles?|iphones?|laptops?|'
    r'macbooks?|chromebooks?|tablets?|ipads?|monitors?|headphones?|earphones?|earbuds?|headsets?|airpods)$')
CATEGORY_NAME_AR = (('phones', re.compile(r'^(?:هواتف|موبايلات|جوالات)')), ('laptops', re.compile(r'^لابتوبات')),
                    ('tablets', re.compile(r'^(?:تابلت|أجهزة لوحية)')), ('monitors', re.compile(r'^شاشات')),
                    ('audio', re.compile(r'^سماعات')))
CATEGORY_OF_NAME = {'phone': 'phones', 'mobile': 'phones', 'iphone': 'phones', 'smartphone': 'phones',
                    'laptop': 'laptops', 'macbook': 'laptops', 'chromebook': 'laptops', 'tablet': 'tablets',
                    'ipad': 'tablets', 'monitor': 'monitors', 'headphone': 'audio', 'earphone': 'audio',
                    'earbud': 'audio', 'headset': 'audio', 'airpod': 'audio'}
ISBN = re.compile(r'(?<![0-9])97[89][0-9]{10}(?![0-9])')   # a book's ISBN-13 in a product URL
NEAR = 50                       # delivery evidence in a long sentence: Lebanon within this many characters
SAMPLE_PAGES = 3                # sitemap shops: product pages read to prove schema.org prices (at least)
EVIDENCE_PAGES = 8              # contact, delivery, FAQ and about pages read besides the home page
QUOTE_CHARS = 160
DELIVERY_QUOTE_CHARS = 320      # delivery evidence is one sentence or block, up to this long
COLLECT_MAX_BYTES = 12 * 1024 * 1024   # home pages of large Shopify themes run to several MB
STORE_API_READ_TIMEOUT_S = 45.0   # some shops build a Store API page of 100 products in ~17 s (#466); still bounded
CHECKS = ('lebanese', 'currency', 'delivery', 'platform', 'robots', 'products', 'own_stock', 'not_duplicate',
          'not_blocked', 'not_evaluation')
READABLE = ('shopify', 'woocommerce', 'html')
# own_stock stays waivable for now: #402 part 7 (curated marketplaces) is deferred until after 5 December and
# settles it together with the AGENTS.md wording.
WAIVABLE = frozenset({'lebanese', 'currency', 'delivery', 'products', 'own_stock'})
# Team logins that may approve a shop-review exception in approved.json.
TEAM_LOGINS = frozenset({'han33-dotcom', 'Ahmad860187', 'MohamadNasrallah'})
REPO = 'han33-dotcom/TechScout'
# A trial shop should finish its first read and spot-check the same day; one still on trial this many days
# after its evidence was collected is flagged by the CI check.
TRIAL_MAX_DAYS = 14
# Spot-check: about 20 random priced catalogue pages, read live a few hours after the first read; at least 15
# must be read whatever --pages says.
SPOT_PAGES = 20
SPOT_MIN_COMPARED = 15
SPOT_MIN_MATCH = Decimal('0.9')

# ---- the patterns the evidence must match --------------------------------------------------------------
# Lebanese numbers: +961 / 00961 / 961 with separators, WhatsApp links, and local forms (01, 03, 70, 71, 76,
# 78, 79, 81 and six digits) written with a separator or after a phone word.
LOCAL_PREFIX = r'(?:01|03|70|71|76|78|79|81)'
PHONE = re.compile(
    r'(?:\+|00)\s?961[\s\-./()]*\d(?:[\s\-./()]*\d){5,7}(?!\d)'
    r'|(?:wa\.me/|api\.whatsapp\.com/send/?\?phone=(?:%2B|\+)?|tel:)961\d{7,8}(?!\d)'
    r'|(?<![\d+])961[\s\-.]\d{1,2}[\s\-.]?\d{3}[\s\-.]?\d{3}(?!\d)'
    r'|(?<![\d+.,$])' + LOCAL_PREFIX + r'[\s\-./]\d{3}[\s\-./]?\d{3}(?!\d|[.,/]\d)'
    r'|(?:tel|phone|call(?: us)?|mobile|whatsapp|hotline|هاتف|اتصل)\W{0,3}' + LOCAL_PREFIX + r'\d{6}(?!\d)',
    re.IGNORECASE)
LEBANON = re.compile(r'\b(?:lebanon|liban|lebanese)\b|لبنان', re.IGNORECASE)
PLACES = re.compile(r'\b(?:beirut|beyrouth|tripoli|saida|sidon|tyre|sour|jounieh|zahle|zahleh|byblos|jbeil|'
                    r'batroun|baabda|aley|chouf|metn|dbayeh|dbayé|antelias|jdeideh|jdeidet|zalka|zouk|kaslik|'
                    r'hamra|achrafieh|ashrafieh|verdun|mar mikhael|badaro|hazmieh|hadath|dora|sin el fil|'
                    r'sin el-fil|furn el chebbak|bourj hammoud|chtaura|nabatieh|baalbek|halba|kesrouan|keserwan|'
                    r'jal el dib|naccache|bsalim|mansourieh|ghazir|amchit|chekka|koura|zgharta|'
                    r'khaldeh|choueifat|damour|jiyeh|bekaa|marjayoun)\b'
                    # Arabic place names (#402); short words that are also ordinary words (صور, pictures) are left out.
                    r'|بيروت|طرابلس|صيدا|جونية|زحلة|جبيل|البترون|بعبدا|عاليه|الشوف|المتن|النبطية|بعلبك|الحمرا|'
                    r'الأشرفية|الاشرفية|الضبية|انطلياس|الجديدة|الزلقا|الكسليك|سن الفيل|برج حمود|شتورة|حلبا|كسروان|'
                    r'خلدة|الشويفات|الدامور|جل الديب|المنصورية|عمشيت|زغرتا|الكورة|مرجعيون|البقاع|ذوق مصبح|فرن الشباك',
                    re.IGNORECASE)
# Places that also exist abroad or are ordinary words: they need "Lebanon" next to them, a street is not enough.
PLACES_ABROAD = frozenset('tyre sour tripoli verdun dora koura'.split())
STREET = re.compile(r'\b(?:street|st\.|str\.|road|rd\.|highway|hwy|avenue|ave\.|blvd|boulevard|building|bldg|'
                    r'center|centre|square|floor|main road)(?=\W|$)|شارع|بناية|طريق|مبنى|الطابق', re.IGNORECASE)
DELIVERY = re.compile(r'\b(?:deliver(?:y|ies|ed|s|ing)?|shipping|ship(?:s|ped)?|pick[\s-]?up|in-store pickup|'
                      r'collect in store|usually ready in|livraisons?|livrons|livr[ée]e?s?|exp[ée]di[ée]e?s?)\b'
                      r'|توصيل|شحن|ديليفري|دليفري', re.IGNORECASE)
# "Delivery to all areas": accepted when the shop is otherwise clearly Lebanese (.lb, +961 or an address).
NATIONWIDE = re.compile(r'\b(?:nationwide|all (?:areas|regions|over the country|across the country)|'
                        r'across the country|everywhere in the country|all lebanese regions|partout)\b'
                        r'|جميع المناطق|كل المناطق|كافة المناطق|جميع الأراضي', re.IGNORECASE)
CURRENCY_RAW = re.compile(r'"(?:currency|currency_code|priceCurrency)"\s*:\s*"([A-Za-z]{3}|LL|ll|L\.L\.)"')
CURRENCY_ALIASES = {'LL': 'LBP', 'L.L.': 'LBP'}
MARKETPLACE = re.compile(r'\b(?:become an? (?:seller|vendor|merchant)|sell (?:on|with) (?:us|our)|start selling|'
                         r'vendor registration|seller registration|register as an? (?:vendor|seller)|'
                         r'join as an? (?:vendor|seller|merchant)|be a partner|sold by\s*:|'
                         r'post (?:an|your|a free) ad|post free ads?|classifieds|multi-?vendor marketplace|'
                         r'vendor dashboard|seller centre|seller center)(?!\w)', re.IGNORECASE)
# "Trade-in: sell with us" is a shop buying used phones, not a marketplace.
TRADE_IN = re.compile(r'trade[\s-]?in|sell (?:us )?your (?:old |used )?(?:phone|device|laptop|iphone)',
                      re.IGNORECASE)
MARKETPLACE_RAW = re.compile(r'(?:wp-content/plugins/(?:dokan|wc-vendors|wc-multivendor|wcfm)|dokan-store|'
                             r'wcfmmp|/vendor-registration)', re.IGNORECASE)
# A sitemap of seller or vendor stores (Dokan, WCFM, MultiVendorX): a marketplace.
MARKETPLACE_SITEMAP = re.compile(r'(?:sellers?|vendors?|dokan[_-]?stores?|wcfm[_-]?\w*|mvx[_-]?\w*)[-_]?sitemap'
                                 r'|sitemap[-_](?:sellers?|vendors?)', re.IGNORECASE)
EVIDENCE_LINK = re.compile(r'contact|about|deliver|shipping|livraison|policy|policies|faq|help|terms|store-locat|'
                           r'branches|locations|find-us|visit|our-stores?', re.IGNORECASE)
# Evidence pages in order: delivery first, then contact, FAQ, about; privacy and refund pages never take a slot.
LINK_RANK = (re.compile(r'deliver|shipping|livraison', re.I), re.compile(r'contact', re.I),
             re.compile(r'faq|help', re.I), re.compile(r'about|store-locat|branches|locations|find-us|visit|stores?',
                                                        re.I))
SKIP_LINK = re.compile(r'privacy|refund|return|cookie|gdpr|data-protection', re.IGNORECASE)
PAGE_SITEMAP = re.compile(r'page', re.IGNORECASE)
TAG = re.compile(r'<[^>]+>')
BLOCK_TAG = re.compile(r'</?(?:p|div|li|ul|ol|br|hr|h[1-6]|tr|td|th|table|section|article|header|footer|nav|address|'
                       r'aside|main|form|dd|dt|dl|blockquote|figure|figcaption|option|button)\b[^>]*>', re.IGNORECASE)
SENTENCE_END = re.compile(r'(?<=[.!?؟])\s+(?=[A-Z0-9"\'(؀-ۿ])|\s+[|•·]\s+')
TITLE = re.compile(r'<title[^>]*>(.*?)</title>', re.IGNORECASE | re.DOTALL)
SITE_NAME = re.compile(r'<meta[^>]+property=["\']og:site_name["\'][^>]+content=["\']([^"\']+)["\']', re.IGNORECASE)
DROP = re.compile(r'<(script|style|noscript|svg)\b.*?</\1\s*>', re.IGNORECASE | re.DOTALL)
SPACE = re.compile(r'\s+')
HREF = re.compile(r'href\s*=\s*["\']([^"\'#]+)["\']', re.IGNORECASE)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def visible_text(body: str) -> str:
    """The page's text as a buyer reads it: scripts and styles dropped, tags removed, whitespace collapsed."""
    return SPACE.sub(' ', html_lib.unescape(TAG.sub(' ', DROP.sub(' ', body)))).strip()


def bare_host(origin_or_url: str) -> str:
    host = urlsplit(origin_or_url if '://' in origin_or_url else 'https://' + origin_or_url).hostname or ''
    return host.lower().removeprefix('www.')


def same_site(url: str, origin: str) -> bool:
    return bare_host(url) == bare_host(origin)


def name_key(name: str) -> str:
    return re.sub(r'[^a-z0-9]+', '', (name or '').lower())


def _flat(values) -> list[str]:
    out = []
    for value in values:
        if isinstance(value, (list, tuple, set)):
            out += _flat(value)
        elif value not in (None, ''):
            out.append(str(value))
    return out


def shop_category(names) -> str | None:
    """Our category when one of the shop's own category names (or a Shopify type or tag) names it exactly:
    "Laptops", "Gaming Monitors", "Smartphones", "Phones & Tablets". Names such as "Phone Accessories" or
    "Laptop Bags" name no category of ours."""
    for name in _flat([names]):
        for part in re.split(r'\s*(?:&|/|,|\band\b|\+)\s*', name.strip().lower()):
            part = SPACE.sub(' ', part).strip()
            m = CATEGORY_NAME.match(part)
            if m:
                noun = re.sub(r'\s+', '', m.group('n')).removesuffix('s')
                return CATEGORY_OF_NAME.get(noun.removeprefix('mobile').removeprefix('cell') or noun)
            for cat, pattern in CATEGORY_NAME_AR:
                if pattern.match(part):
                    return cat
    return None


def classify(title, categories=()) -> tuple[str | None, bool]:
    """``(category, vetoed)`` for one listing. ``category`` is one of ``CATEGORIES`` or None; ``vetoed`` says
    the title names an accessory or something outside our categories (so no other text may rescue it).

    The title is judged with the catalogue's own word lists (``catalog_refresh``): a device word, and no
    accessory word unless it is the device's spec line ("16GB RAM 512GB SSD", "with charging case"). The shop's
    own category names decide only when the title names no device ("Dell P2425H 24"" under "Monitors")."""
    from app.scout.catalog_refresh import (BRAND_WORDS, DEVICE_WORDS, NOT_TARGET_WORDS, WORD, _spec_line,
                                           TABLET_COUNT, TABLET_WORDS, is_supplement,
                                           not_device_words)
    text = str(title or '')
    low = text.lower()
    words = WORD.findall(low)
    wordset = set(words)
    if (ACCESSORY_PHRASE.search(low) or ARABIC_ACCESSORY.search(text) or wordset & NOT_OURS
            or is_supplement(text)):
        return None, True
    # "30 Tablets" of a supplement, a "GALAXY 8" sportswear line: those words name no device here (#509).
    drop = not_device_words(text)
    if drop & TABLET_WORDS and TABLET_COUNT.search(low):
        return None, True   # a pill count: not even a shop category named "Tablets" makes it a device
    device_words = DEVICE_WORDS - drop
    vetoes = wordset & NOT_TARGET_WORDS
    if 'case' in vetoes and all(i and words[i - 1] == 'charging' for i, w in enumerate(words) if w == 'case'):
        vetoes.discard('case')   # earbuds "with charging case"
    if vetoes and not _spec_line(words, vetoes):
        return None, True
    device_at = [i for i, w in enumerate(words) if w in device_words or w in PHONE_BRANDS]
    first = device_at[0] if device_at else len(words)
    if wordset & LEADING_ACCESSORY and any(w in LEADING_ACCESSORY for w in words[:first]):
        return None, True
    # "Apple Pencil for iPad", "Ear tips for AirPods Pro": no device before "for", a device after it.
    if any(w in FOR_WORDS for w in words[:first]) and device_at:
        return None, True
    devices = wordset & device_words
    model = any(w.isdigit() or w in PHONE_MODEL_WORDS for w in words)
    known = bool(devices - AMBIGUOUS_WORDS) or bool(devices and wordset & BRAND_WORDS) or (
        bool(wordset & PHONE_BRANDS) and model and not WATTS.search(low))
    if known:
        for table in (TYPE_WORDS, SHORT_TYPE_WORDS, FAMILY_WORDS):
            for cat, vocab in table:
                if (wordset - drop) & vocab:
                    return cat, False
        if wordset & PHONE_BRANDS:
            return 'phones', False
    for cat, pattern in ARABIC_DEVICE:
        if pattern.search(text):
            return cat, False
    return shop_category(categories), False


def category_of(title, categories=(), url: str | None = None) -> str | None:
    """The listing's category, from its title, then the shop's category names, then (when the title names
    nothing and no accessory) the words of its URL."""
    cat, vetoed = classify(title, categories)
    if cat is None and not vetoed and url:
        if ISBN.search(url):
            return None
        cat, _ = classify(unquote(urlsplit(url).path).replace('-', ' ').replace('_', ' ').replace('/', ' '))
    return cat


def in_our_categories(title, *categories) -> bool:
    """A listing is in our five categories when its title names a device and no accessory, or the title names
    nothing and the shop files it under one of our categories."""
    return category_of(title, _flat(categories)) is not None


def product_rule(counts: dict) -> dict:
    """The #402 product rule on priced counts per category: categories with at least ``MIN_PER_CATEGORY``
    count, and their total must reach ``MIN_TOTAL_PRODUCTS``."""
    counts = {c: int(counts.get(c) or 0) for c in CATEGORIES}
    counting = {c: n for c, n in counts.items() if n >= MIN_PER_CATEGORY}
    total = sum(counting.values())
    shown = ', '.join(f'{c} {n}' for c, n in counts.items() if n) or 'none'
    reason = (f'priced products by category: {shown}; {total} in the categories that count (each needs at least '
              f'{MIN_PER_CATEGORY}; the shop needs {MIN_TOTAL_PRODUCTS})')
    return dict(passed=total >= MIN_TOTAL_PRODUCTS, by_category=counts, counting=sorted(counting), total=total,
                reason=reason)


def priced(value) -> Decimal | None:
    """A price above zero, or None ("call for price", 0, blank or unreadable)."""
    amount = _decimal(value)
    return amount if amount is not None and amount > 0 else None


def recount(items: list, origin: str) -> dict:
    """Priced products per category, re-derived from the items in an evidence record: own-site URLs only,
    each URL once, the category judged again from the title and the shop's category names."""
    counts, seen = {c: 0 for c in CATEGORIES}, set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get('url') or '')
        if not url or url in seen or not same_site(url, origin) or priced(item.get('price')) is None:
            continue
        cat = category_of(item.get('title'), item.get('categories') or [], url)
        if cat:
            seen.add(url)
            counts[cat] += 1
    return counts


def phone_key(quote: str) -> str:
    """A Lebanese number's national digits, for matching the same business across sites."""
    digits = re.sub(r'\D', '', str(quote or ''))
    digits = digits.removeprefix('00').removeprefix('961').lstrip('0')
    return digits if 7 <= len(digits) <= 8 else ''


PLATFORM_HOSTS = frozenset({'myshopify', 'wixsite', 'wordpress', 'blogspot', 'square', 'webflow', 'shopify'})
SECOND_LEVEL = frozenset('com net org co edu gov'.split())


def site_stem(host: str) -> str:
    """The business part of a host: ``shop`` for shop.com, shop.com.lb, www.shop.lb and lb.shop.com."""
    labels = bare_host(host).split('.')
    if len(labels) > 1:
        labels.pop()                                  # the top-level domain
    while len(labels) > 1 and labels[-1] in SECOND_LEVEL:
        labels.pop()
    stem = labels[-1] if labels else ''
    return bare_host(host) if stem in PLATFORM_HOSTS else stem


GENERIC_NAME_WORDS = frozenset('store stores shop lb lebanon electronics online the sal sarl co'.split())


def close_names(a: str, b: str) -> bool:
    """Two shop names that are the same business: equal once generic words are dropped, one containing the
    other (at least 6 letters), or nearly the same spelling."""
    from difflib import SequenceMatcher

    def key(name):
        words = [w for w in re.findall(r'[a-z0-9]+', (name or '').lower()) if w not in GENERIC_NAME_WORDS]
        return ''.join(words)
    if name_key(a) and name_key(a) == name_key(b):
        return True
    ka, kb = key(a), key(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    short, long_ = sorted((ka, kb), key=len)
    if len(short) >= 6 and short in long_:
        return True
    return min(len(ka), len(kb)) >= 5 and SequenceMatcher(None, ka, kb).ratio() >= 0.88


def near_quote(text: str, start: int, end: int) -> str | None:
    """Delivery is evidence only when Lebanon or a Lebanese place is named within ``NEAR`` characters of the
    delivery word ("delivery all over Lebanon"), not when a menu link sits next to a footer address. The quote
    is that span with a few words around it."""
    lo, hi = max(0, start - NEAR), min(len(text), end + NEAR)
    hits = [m for pattern in (LEBANON, PLACES) for m in pattern.finditer(text, lo, hi)]
    if not hits:
        return None
    a, b = min([start] + [m.start() for m in hits]), max([end] + [m.end() for m in hits])
    a = text.rfind(' ', 0, max(0, a - 20)) + 1
    b = text.find(' ', min(len(text), b + 20))
    return text[a:b if b != -1 else len(text)].strip()


def _window(text: str, start: int, end: int) -> str:
    half = max(0, (QUOTE_CHARS - (end - start)) // 2)
    return text[max(0, start - half):min(len(text), end + half)].strip()


def sentences(body: str) -> list[str]:
    """The page's visible text cut into blocks (paragraphs, list items, cells) and then sentences. Each piece
    occurs verbatim in ``visible_text(body)``, so CI can find it on the page again."""
    text = BLOCK_TAG.sub('\n', SPACE.sub(' ', DROP.sub(' ', body)))
    out = []
    for block in html_lib.unescape(TAG.sub(' ', text)).split('\n'):
        block = SPACE.sub(' ', block).strip()
        if block:
            out += [s.strip() for s in SENTENCE_END.split(block) if s and s.strip()]
    return out


def site_title(body: str) -> str:
    """The page's own title and og:site_name, which name the shop rather than state anything."""
    parts = [visible_text(m.group(1)) for m in TITLE.finditer(body[:200_000])][:1]
    parts += [html_lib.unescape(m.group(1)).strip() for m in SITE_NAME.finditer(body[:200_000])][:1]
    return ' | '.join(p for p in parts if p)[:200]


def own_names(record: dict) -> list[str]:
    """Text that names the shop itself: its name and the parts of its site title that mention Lebanon
    ("Mobile X Lebanon"). "Lebanon" inside them is the shop's name, not a delivery area (#402)."""
    names = [str(record.get('name') or '')]
    for part in re.split(r'\s+[|\-–—:·]\s+|\s*\|\s*', str(record.get('site_title') or '')):
        if LEBANON.search(part):
            names.append(part.strip())
    return sorted({n for n in names if len(n) >= 3}, key=len, reverse=True)


def strip_names(text: str, names: list[str]) -> str:
    for name in names:
        text = re.sub(re.escape(name), ' ', text, flags=re.IGNORECASE)
    return text


def delivery_kind(quote: str, names: list[str]) -> str | None:
    """``'lebanon'`` when the sentence states delivery or pickup and names Lebanon or a Lebanese place (the
    shop's own name and site title not counted), ``'nationwide'`` when it states delivery to all areas, or
    None."""
    text = strip_names(quote, names)
    if not DELIVERY.search(text):
        return None
    if LEBANON.search(text) or PLACES.search(text):
        return 'lebanon'
    return 'nationwide' if NATIONWIDE.search(text) else None


def delivery_quote(sentence: str, names: list[str]) -> tuple[str, str] | None:
    """``(quote, kind)`` from one sentence: the sentence itself when it is short enough, else the words around
    the delivery word (``near_quote``)."""
    kind = delivery_kind(sentence, names)
    if kind is None:
        return None
    if len(sentence) <= DELIVERY_QUOTE_CHARS:
        return sentence, kind
    for m in DELIVERY.finditer(sentence):
        quote = near_quote(sentence, m.start(), m.end())
        if quote and len(quote) <= DELIVERY_QUOTE_CHARS and delivery_kind(quote, names):
            return quote, delivery_kind(quote, names)
    return None


def lebanese_address(quote: str) -> bool:
    """An address in Lebanon: a Lebanese place with "Lebanon", or with a street or building ("Hamra Street,
    Beirut") when the place does not also exist abroad."""
    places = [m.group(0).lower() for m in PLACES.finditer(quote)]
    if not places:
        return False
    if LEBANON.search(quote):
        return True
    return bool(STREET.search(quote)) and any(p not in PLACES_ABROAD for p in places)


def marketplace_match(text: str):
    """The first marketplace marker in the text that is not a trade-in offer ("Trade-in: sell with us")."""
    for m in MARKETPLACE.finditer(text):
        if not TRADE_IN.search(text[max(0, m.start() - 40):m.end() + 20]):
            return m
    return None


# ---- evidence collection (network) -------------------------------------------------------------------
class Collector:
    """Reads a candidate's own public pages and records what the contract needs. Pages are only matched
    against the fixed patterns above; nothing on a page is followed as an instruction."""

    def __init__(self, web: SafeWeb, *, now: Callable[[], str] = utc_now):
        self.web, self.now = web, now

    def collect(self, shop_id: str, origin: str, *, name: str, provenance: str,
                provenance_url: str | None = None, provenance_key: str | None = None) -> dict:
        origin = self.canonical(origin.rstrip('/'))
        record = dict(contract=CONTRACT_VERSION, shop_id=shop_id, name=name, origin=origin, provenance=provenance,
                      provenance_key=provenance_key, provenance_url=provenance_url, checked_at=self.now(),
                      site_title='', pages=[], detected={},
                      robots=dict(listing_url=None, listing_allowed=None, disallow_all=None),
                      evidence=dict(lebanese=[], currency=[], delivery=[], marketplace=[]),
                      products=dict(source=None, counted=0, in_categories=0, by_category={c: 0 for c in CATEGORIES},
                                    unpriced_in_categories=0, complete=False, items=[], sample=[],
                                    readable_sample=0, listing_pages=0),
                      errors=[])
        detected = shop_dir.detect(self.web, origin)
        record['detected'] = {k: v for k, v in detected.items() if k in (
            'platform', 'robots', 'hint', 'country', 'city', 'currency', 'catalog_allowed', 'error')}
        try:
            robots = self.web.robots_for(origin + '/')
            record['robots']['disallow_all'] = bool(robots.disallow_all)
        except FetchError as exc:
            record['errors'].append(f'robots.txt: {exc.code}')
            if exc.code in TRANSIENT:
                record['incomplete'] = f'robots.txt answered {exc.code}; collect again later'
            else:
                record['robots']['disallow_all'] = True
            return record
        if detected.get('robots') in TRANSIENT:
            record['incomplete'] = f"robots.txt answered {detected['robots']} during detection; collect again later"
            return record
        if bare_host(origin).endswith('.lb'):
            record['evidence']['lebanese'].append(dict(kind='domain', url=origin + '/', quote=bare_host(origin),
                                                       where='url'))
        home = self._page(record, origin + '/', home=True)
        platform = detected.get('platform')
        links = self._evidence_links(home or '', origin, platform, self._sitemap_pages(record, origin, robots))
        for url in links:
            self._page(record, url)
        if platform == 'shopify':
            self._shopify(record, origin, robots)
        elif platform == 'woocommerce':
            self._woocommerce(record, origin, robots)
        elif platform == 'html':
            self._sitemap(record, shop_id, name, origin, robots)
        return record

    def canonical(self, origin: str) -> str:
        """The shop's own host after a same-site redirect (bare to www or back): the catalogue keeps only
        sitemap and product URLs on the registered origin, so the registry must hold the host the shop uses."""
        try:
            page = self.web.get(origin + '/', accept='html')
        except FetchError:
            return origin
        final = urlsplit(page.final_url or origin)
        if final.scheme == 'https' and final.netloc and same_site(page.final_url, origin):
            return f'https://{final.netloc.lower()}'
        return origin

    def _sitemap_pages(self, record: dict, origin: str, robots) -> list[str]:
        """Contact, delivery, shipping and FAQ pages listed in the shop's page sitemap (a WordPress
        page-sitemap.xml, a Shopify sitemap_pages_1.xml), for shops whose home page links elsewhere (#350).
        Seller or vendor store sitemaps are recorded as marketplace evidence. At most three sitemap files."""
        from app.scout.catalog_refresh import SITEMAP_LOC
        queue = [u for u in (list(getattr(robots, 'sitemaps', None) or []) or [origin + '/sitemap.xml'])
                 if same_site(u, origin)][:2]
        found, reads, seen = [], 0, set()
        while queue and reads < 3:
            url = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            try:
                text = self.web.get(url, accept='xml').text()
            except FetchError as exc:
                record['errors'].append(f'{url}: {exc.code}')
                continue
            reads += 1
            locs = [html_lib.unescape(m.group(1)) for m in SITEMAP_LOC.finditer(text)]
            if '<sitemapindex' in text[:4000].lower():
                for loc in locs:
                    m = MARKETPLACE_SITEMAP.search(urlsplit(loc).path)
                    if m and same_site(loc, origin):
                        record['evidence']['marketplace'].append(dict(url=url, quote=loc[:QUOTE_CHARS],
                                                                      where='sitemap'))
                queue = [loc for loc in locs if same_site(loc, origin) and PAGE_SITEMAP.search(
                    urlsplit(loc).path.rsplit('/', 1)[-1])][:2] + queue
                continue
            found += [loc for loc in locs if same_site(loc, origin)]
        return found

    def _evidence_links(self, body: str, origin: str, platform: str | None, listed=()) -> list[str]:
        """The pages most likely to state delivery and the shop's address, best first: delivery and shipping,
        contact, FAQ, about and store pages, from the home page's links (header and footer) and the page
        sitemap. Privacy, refund and cookie pages never take a slot (#402)."""
        candidates = []
        if platform == 'shopify':
            candidates += [origin + '/policies/shipping-policy', origin + '/pages/contact']
        candidates += [urljoin(origin + '/', html_lib.unescape(h.strip())) for h in HREF.findall(body)]
        candidates += list(listed)
        out, seen = [], {origin + '/'}
        for url in candidates:
            parts = urlsplit(url)
            if parts.scheme != 'https' or not same_site(url, origin):
                continue
            path = unquote(parts.path)
            if not EVIDENCE_LINK.search(path) or SKIP_LINK.search(path):
                continue
            url = f'{parts.scheme}://{parts.netloc}{parts.path}'
            if url not in seen:
                seen.add(url)
                out.append(url)

        def rank(url):
            path = unquote(urlsplit(url).path)
            return next((i for i, pattern in enumerate(LINK_RANK) if pattern.search(path)), len(LINK_RANK))
        return sorted(out, key=rank)[:EVIDENCE_PAGES]

    def _page(self, record: dict, url: str, *, home: bool = False) -> str | None:
        try:
            page = self.web.get(url, accept='html')
        except FetchError as exc:
            record['errors'].append(f'{url}: {exc.code}')
            return None
        body = page.text()
        record['pages'].append(dict(url=url, sha256=hashlib.sha256(page.body).hexdigest(),
                                    read_at=self.now()))
        if home:
            record['site_title'] = site_title(body)
        self.scan(record, url, body)
        return body

    @staticmethod
    def scan(record: dict, url: str, body: str) -> None:
        """Quote the contract's evidence from one page. Only fixed patterns are matched."""
        text, ev = visible_text(body), record['evidence']
        if len(ev['lebanese']) < 6:
            for where, source in (('text', text), ('raw', body)):
                m = PHONE.search(source)
                if m:
                    ev['lebanese'].append(dict(kind='phone', url=url, quote=m.group(0), where=where))
                    break
            for m in PLACES.finditer(text):
                quote = _window(text, m.start(), m.end())
                if lebanese_address(quote):
                    ev['lebanese'].append(dict(kind='address', url=url, quote=quote, where='text'))
                    break
        if len(ev['delivery']) < 4:
            names, best = own_names(record), None
            for sentence in sentences(body):
                found = delivery_quote(sentence, names)
                if found and (best is None or (found[1] == 'lebanon' and best[1] != 'lebanon')):
                    best = found
                    if found[1] == 'lebanon':
                        break
            if best:
                ev['delivery'].append(dict(url=url, quote=best[0], kind=best[1], where='text'))
        m = marketplace_match(text)
        if m:
            ev['marketplace'].append(dict(url=url, quote=_window(text, m.start(), m.end()), where='text'))
        m = MARKETPLACE_RAW.search(body)
        if m:
            ev['marketplace'].append(dict(url=url, quote=m.group(0), where='raw'))

    def _currency(self, record: dict, url: str, body: str) -> None:
        for m in CURRENCY_RAW.finditer(body):
            record['evidence']['currency'].append(dict(url=url, quote=m.group(0), currency=currency_code(m.group(1)),
                                                       where='raw'))
            return

    def _listing_robots(self, record: dict, robots, url: str) -> bool:
        record['robots']['listing_url'] = url
        record['robots']['listing_allowed'] = allowed = bool(robots.allows(url))
        return allowed

    @staticmethod
    def _count(record: dict, *, url: str, title, categories, price) -> None:
        """Count one listed product: its category, whether it is priced, and (up to ``ITEMS_PER_CATEGORY``
        per category) the item itself, so ``decide`` can recount it."""
        products = record['products']
        products['counted'] += 1
        cats = [str(c)[:60] for c in _flat([categories])][:6]
        cat = category_of(title, cats, url)
        if cat is None:
            return
        amount = priced(price)
        if amount is None:
            products['unpriced_in_categories'] += 1
            return
        products['in_categories'] += 1
        products['by_category'][cat] += 1
        if products['by_category'][cat] <= ITEMS_PER_CATEGORY:
            products['items'].append(dict(url=url, title=str(title or '')[:120], price=format(amount, 'f'),
                                          categories=cats, category=cat))
        if len(products['sample']) < 5:
            products['sample'].append(dict(url=url, title=str(title or '')[:120]))

    def _shopify(self, record: dict, origin: str, robots) -> None:
        try:
            page = self.web.get(origin + '/meta.json', accept='json')
            self._currency(record, origin + '/meta.json', page.text())
        except FetchError as exc:
            record['errors'].append(f'meta.json: {exc.code}')
        first = origin + '/products.json?limit=250&page=1'
        if not self._listing_robots(record, robots, first):
            return
        products = record['products']
        products['source'] = 'products_json'
        for n in range(1, LISTING_PAGES + 1):
            try:
                raw = json.loads(self.web.get(f'{origin}/products.json?limit=250&page={n}', accept='json').body)
            except (FetchError, ValueError) as exc:
                record['errors'].append(f'products.json page {n}: {getattr(exc, "code", "JSON")}')
                if getattr(exc, 'code', None) in TRANSIENT and not product_rule(products['by_category'])['passed']:
                    record['incomplete'] = f'products.json answered {exc.code}; collect again later'
                break
            items = raw.get('products') if isinstance(raw, dict) else None
            if isinstance(items, list):
                products['listing_pages'] += 1   # the listing answered: platform and robots are settled
            if not items:
                products['complete'] = True
                break
            for p in items:
                if not isinstance(p, dict):
                    continue
                prices = [priced(v.get('price')) for v in p.get('variants') or [] if isinstance(v, dict)]
                prices = [x for x in prices if x is not None]
                self._count(record, url=f"{origin}/products/{p.get('handle')}", title=p.get('title'),
                            categories=[p.get('product_type')] + list(p.get('tags') or []),
                            price=min(prices) if prices else None)
            if len(items) < 250:
                products['complete'] = True
                break

    def _woocommerce(self, record: dict, origin: str, robots) -> None:
        """The Store API listing. The shop's own categories that name one of ours are read first, and reading
        stops once the product rule holds (#466: a shop of cables and chargers builds each page of its full
        listing slowly). The full listing is read when the categories endpoint is missing, disallowed or names
        none of ours."""
        products = record['products']
        chosen = self._woo_categories(record, origin, robots)
        if record.get('incomplete'):
            return
        if chosen:
            first = f"{origin}{WOO_PRODUCTS}?category={chosen[0]['id']}&per_page=100&page=1"
            if self._listing_robots(record, robots, first):
                products['source'] = 'store_api_categories'
                seen: set[str] = set()
                self._woo_listing(record, origin, [f"category={c['id']}&" for c in chosen], stop_when_met=True,
                                  seen=seen)
                if record.get('incomplete') or product_rule(products['by_category'])['passed']:
                    return
                # The matching categories were read in full but do not meet the rule: devices may be filed under
                # other names, so the full listing is read too (each product still counts once).
                full = f'{origin}{WOO_PRODUCTS}?per_page=100&page=1'
                if not self._listing_robots(record, robots, full):
                    return
                products['store_categories']['outcome'] = 'used; rule not met, full listing read too'
                products['source'] = 'store_api_categories+store_api'
                products['complete'] = False
                self._woo_listing(record, origin, [''], stop_when_met=True, seen=seen)
                return
            products['store_categories']['outcome'] = 'category listing disallowed by robots.txt'
        first = f'{origin}{WOO_PRODUCTS}?per_page=100&page=1'
        if not self._listing_robots(record, robots, first):
            return
        products['source'] = 'store_api'
        self._woo_listing(record, origin, [''], stop_when_met=False)

    def _woo_categories(self, record: dict, origin: str, robots) -> list[dict]:
        """The shop's Store API categories whose names name one of ours (``shop_category``, the counter's own
        rule), largest first; recorded in ``products.store_categories``. Empty when the endpoint is missing,
        disallowed, unreadable or names none of ours."""
        url = f'{origin}{WOO_PRODUCTS}/categories'
        note = record['products']['store_categories'] = dict(url=url, outcome=None, used=[])
        if not robots.allows(url):
            note['outcome'] = 'disallowed by robots.txt'
            return []
        try:
            raw = json.loads(self.web.get(url, accept='json', timeout=STORE_API_READ_TIMEOUT_S).body)
        except (FetchError, ValueError) as exc:
            code = getattr(exc, 'code', 'JSON')
            record['errors'].append(f'Store API categories: {code}')
            note['outcome'] = f'unreadable ({code})'
            if code in TRANSIENT:
                # A slow or busy shop would only be slower on its full listing: collect again later.
                record['incomplete'] = f'the Store API category list answered {code}; collect again later'
            return []
        chosen = []
        for c in raw if isinstance(raw, list) else []:
            if not isinstance(c, dict):
                continue
            name = html_lib.unescape(str(c.get('name') or '')).strip()[:60]
            try:
                cid, count = int(c.get('id')), int(c.get('count') or 0)
            except (TypeError, ValueError):
                continue
            cat = shop_category(name)
            if cat and cid > 0 and count > 0:
                chosen.append(dict(id=cid, name=name, category=cat, count=count))
        chosen.sort(key=lambda c: (-c['count'], c['id']))
        chosen = chosen[:WOO_CATEGORY_LIMIT]
        note['used'] = chosen
        note['outcome'] = 'used' if chosen else ('names none of our categories' if isinstance(raw, list)
                                                  else 'not a category list')
        return chosen

    def _woo_listing(self, record: dict, origin: str, queries: list[str], *, stop_when_met: bool,
                     seen: set[str] | None = None) -> None:
        """Read Store API listing pages for each query in turn (100 products a page, at most
        ``WOO_LISTING_PAGES`` pages in all). A product listed under two categories counts once."""
        products, reads = record['products'], 0
        seen = set() if seen is None else seen
        for query in queries:
            for n in range(1, WOO_LISTING_PAGES + 1):
                if stop_when_met and product_rule(products['by_category'])['passed']:
                    return
                if reads >= WOO_LISTING_PAGES:
                    return
                url = f'{origin}{WOO_PRODUCTS}?{query}per_page=100&page={n}'
                reads += 1
                try:
                    page = self.web.get(url, accept='json', timeout=STORE_API_READ_TIMEOUT_S)
                    items = json.loads(page.body)
                except (FetchError, ValueError) as exc:
                    code = getattr(exc, 'code', 'JSON')
                    record['errors'].append(f"Store API {query.rstrip('&') or 'listing'} page {n}: {code}")
                    if code in TRANSIENT and not product_rule(products['by_category'])['passed']:
                        record['incomplete'] = f'the Store API answered {code}; collect again later'
                    return
                if not isinstance(items, list):
                    return
                products['listing_pages'] += 1   # the listing answered: platform and robots are settled
                if items and not record['evidence']['currency']:
                    self._currency(record, url, page.text())
                for p in items:
                    if not isinstance(p, dict):
                        continue
                    permalink = str(p.get('permalink') or '')
                    if permalink and permalink in seen:
                        continue
                    seen.add(permalink)
                    cats = [c.get('name') for c in p.get('categories') or [] if isinstance(c, dict)]
                    self._count(record, url=permalink, title=html_lib.unescape(str(p.get('name') or '')),
                                categories=cats, price=woo_price(p.get('prices')))
                if len(items) < 100:
                    break
        products['complete'] = True

    def _sitemap(self, record: dict, shop_id: str, name: str, origin: str, robots) -> None:
        """Sitemap shops: product URLs from the sitemaps, grouped by the category their words name; then
        product pages read in turn across the categories that could count, until the product rule holds or
        ``SITEMAP_PRICE_READS`` pages were read. Only pages that publish a price count."""
        import tempfile
        from app.scout.catalog_refresh import ShopRefresh, Stop
        from app.scout.storefronts import product_from_html
        shop = shop_dir.Shop(shop_id=shop_id, name=name, origin=origin, platform='html')
        products = record['products']
        products['source'] = 'sitemap'
        with tempfile.TemporaryDirectory() as tmp:
            reader = ShopRefresh(self.web, shop, cache_dir=Path(tmp), sleep=lambda s: None)
            try:
                entries, complete = reader.sitemap_entries()
            except (Stop, FetchError) as exc:
                record['errors'].append(f'sitemap: {getattr(exc, "reason", exc)}'[:200])
                return
        urls = sorted(entries)
        if urls:
            self._listing_robots(record, robots, urls[0])
        products['counted'] = len(urls)
        products['complete'] = bool(complete)
        named: dict[str, list[str]] = {c: [] for c in CATEGORIES}
        for url in urls:
            cat = None if ISBN.search(url) else category_of('', (), url)
            if cat:
                named[cat].append(url)
        products['named_by_category'] = {c: len(v) for c, v in named.items()}
        rng = random.Random(shop_id)
        queues = {c: rng.sample(v, len(v)) for c, v in named.items() if len(v) >= MIN_PER_CATEGORY}
        if not queues:   # no category can count; still read a few pages to judge the platform
            pool = [u for v in named.values() for u in v]
            queues = {'any': rng.sample(pool, min(SAMPLE_PAGES, len(pool)))} if pool else {}
        reads = 0
        while queues and reads < SITEMAP_PRICE_READS:
            if product_rule(products['by_category'])['passed'] and products['readable_sample'] >= SAMPLE_PAGES:
                break
            for cat in list(queues):
                if not queues[cat]:
                    del queues[cat]
                    continue
                if reads >= SITEMAP_PRICE_READS:
                    break
                url = queues[cat].pop()
                reads += 1
                try:
                    page = self.web.get(url, accept='html')
                except FetchError as exc:
                    record['errors'].append(f'{url}: {exc.code}')
                    continue
                product, _ = product_from_html(page, shop)
                prices = [v.price for v in (product.variants if product else []) if v.price is not None]
                if not prices:
                    continue
                products['readable_sample'] += 1
                self._currency(record, url, page.text())
                before = products['counted']
                self._count(record, url=url, title=(product.title or ''), categories=[product.product_type],
                            price=min(prices))
                products['counted'] = before          # the sitemap already counted this URL
        products['pages_read'] = reads


# ---- the decision (no network) -----------------------------------------------------------------------
def load_registry(path: Path = REGISTRY_PATH) -> list[dict]:
    return json.loads(Path(path).read_text(encoding='utf-8'))['shops']


def load_blocked(path: Path = BLOCKED_PATH) -> list[dict]:
    path = Path(path)
    return json.loads(path.read_text(encoding='utf-8')).get('blocked', []) if path.exists() else []


def evaluation_text(root: Path = ROOT) -> str:
    """The evaluation files as one lowercased string, searched only for a shop's host and name."""
    parts = []
    for rel in EVALUATION_FILES:
        p = root / rel
        if p.exists():
            parts.append(p.read_text(encoding='utf-8', errors='replace'))
    for rel in EVALUATION_DIRS:
        d = root / rel
        if d.is_dir():
            parts.extend(f.read_text(encoding='utf-8', errors='replace') for f in sorted(d.glob('*.json')))
    return '\n'.join(parts).lower()


def _ok(state: str, reason: str) -> dict:
    return dict(state=state, reason=reason)


def _own(items: list, origin: str) -> list[dict]:
    return [i for i in items or [] if isinstance(i, dict) and same_site(str(i.get('url', '')), origin)]


def _int(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def currency_code(raw: str) -> str:
    code = str(raw or '').strip().upper()
    return CURRENCY_ALIASES.get(code, code)


def woo_price(prices) -> Decimal | None:
    """A WooCommerce Store API price (an integer string in minor units) as a Decimal, or None."""
    if not isinstance(prices, dict):
        return None
    amount = _decimal(prices.get('price'))
    if amount is None:
        return None
    try:
        minor = int(prices.get('currency_minor_unit', 2))
    except (TypeError, ValueError):
        minor = 2
    return amount / (Decimal(10) ** max(0, min(minor, 4)))


def registry_phones(registry: list[dict], folder: Path = EVIDENCE_DIR) -> dict[str, set[str]]:
    """The Lebanese phone numbers quoted in the evidence records of the shops already in the directory."""
    out = {}
    for shop in registry:
        try:
            record = read_record(str(shop.get('shop_id', '')), folder)
        except ValueError:
            continue
        keys = {phone_key(i.get('quote')) for i in ((record or {}).get('evidence') or {}).get('lebanese') or []
                if isinstance(i, dict) and i.get('kind') == 'phone'}
        keys.discard('')
        if keys:
            out[shop['shop_id']] = keys
    return out


def decide(record: dict, *, registry: list[dict], blocked: list[dict], eval_text: str,
           self_entry: bool = False, known_phones: dict[str, set[str]] | None = None) -> dict:
    """Every check from the evidence record alone, re-derived. ``self_entry``: the registry already holds
    this shop's own entry (the CI check runs after the addition), which is not a duplicate of itself.
    ``known_phones``: phone numbers of the shops in the directory (``registry_phones``), to catch the same
    business on another domain."""
    checks: dict[str, dict] = {}
    origin = str(record.get('origin', ''))
    host = bare_host(origin)
    ev = record.get('evidence') or {}

    leb, phones = [], set()
    for item in _own(ev.get('lebanese'), origin):
        quote, kind = str(item.get('quote', '')), item.get('kind')
        if kind == 'phone' and PHONE.fullmatch(quote):
            leb.append('phone')
            phones.add(phone_key(quote))
        elif kind == 'address' and len(quote) <= QUOTE_CHARS + 40 and lebanese_address(quote):
            leb.append('address')
        elif kind == 'domain' and quote == host and host.endswith('.lb'):
            leb.append('domain')
    phones.discard('')
    checks['lebanese'] = (_ok('pass', f"Lebanese merchant evidence: {', '.join(sorted(set(leb)))}") if leb else
                          _ok('unclear', 'no Lebanese phone number, Lebanese address or .lb domain on the pages read'))

    currencies = set()
    for item in _own(ev.get('currency'), origin):
        m = CURRENCY_RAW.fullmatch(str(item.get('quote', '')))
        if m:
            currencies.add(currency_code(m.group(1)))
    if currencies & {'USD', 'LBP'}:
        checks['currency'] = _ok('pass', f"prices in {', '.join(sorted(currencies & {'USD', 'LBP'}))}")
    elif currencies:
        checks['currency'] = _ok('fail', f"prices in {', '.join(sorted(currencies))}, not USD or LBP")
    else:
        checks['currency'] = _ok('unclear', 'no price currency found in the shop\'s structured data')

    names, kinds = own_names(record), set()
    for item in _own(ev.get('delivery'), origin):
        quote = str(item.get('quote', ''))
        if len(quote) <= DELIVERY_QUOTE_CHARS:
            kind = delivery_kind(quote, names)
            if kind:
                kinds.add(kind)
    if 'lebanon' in kinds:
        checks['delivery'] = _ok('pass', 'delivery or pickup in Lebanon is stated')
    elif 'nationwide' in kinds and leb:
        checks['delivery'] = _ok('pass', 'delivery to all areas is stated by a shop with Lebanese merchant evidence')
    else:
        checks['delivery'] = _ok('unclear', 'no statement of delivery or pickup in Lebanon on the pages read')

    detected = record.get('detected') or {}
    products = record.get('products') or {}
    platform = detected.get('platform')
    if platform not in READABLE:
        checks['platform'] = _ok('fail', f'platform {platform or "unknown"} cannot be read by the catalogue')
    elif platform == 'html' and not products.get('readable_sample'):
        checks['platform'] = _ok('fail', 'sitemap shop whose sampled product pages publish no schema.org price')
    else:
        checks['platform'] = _ok('pass', f'{platform} ({products.get("source")})')

    robots = record.get('robots') or {}
    # A listing page that was read settles platform and robots; a later timeout leaves only the count open.
    listing_read = platform in ('shopify', 'woocommerce') and _int(products.get('listing_pages')) >= 1
    if record.get('incomplete'):
        for name in ('products',) if listing_read else ('platform', 'robots', 'products'):
            checks[name] = _ok('unclear', str(record['incomplete']))
    if record.get('incomplete') and not listing_read:
        pass
    elif robots.get('disallow_all'):
        checks['robots'] = _ok('fail', 'robots.txt disallows everything or could not be read')
    elif robots.get('listing_allowed') is not True:
        checks['robots'] = _ok('fail', f"robots.txt does not allow the catalogue listing "
                                       f"({robots.get('listing_url') or 'none found'})")
    else:
        checks['robots'] = _ok('pass', 'robots.txt allows the listing and the evidence pages')

    # The product count is recounted from the priced items in the record, never taken from a stored number
    # (a record edited to "in_categories": 999 used to pass, #402).
    if not record.get('incomplete'):
        if int(record.get('contract') or 1) < 2 or not isinstance(products.get('items'), list):
            checks['products'] = _ok('unclear', 'the record was collected under contract 1 and lists no priced '
                                                'products per category; collect it again')
        else:
            rule = product_rule(recount(products['items'], origin))
            reason = (f"{rule['reason']}; recounted from the priced items in the record (at most "
                      f"{ITEMS_PER_CATEGORY} kept per category)")
            checks['products'] = dict(_ok('pass' if rule['passed'] else 'fail', reason),
                                      by_category=rule['by_category'])

    markers = []
    for i in _own(ev.get('marketplace'), origin):
        quote = str(i.get('quote', ''))
        if (i.get('where') == 'sitemap' and MARKETPLACE_SITEMAP.search(urlsplit(quote).path)
                and same_site(quote, origin)) or marketplace_match(quote) or MARKETPLACE_RAW.search(quote):
            markers.append(i)
    checks['own_stock'] = (_ok('fail', f"marketplace or classifieds marker: {markers[0]['quote'][:80]!r}")
                           if markers else _ok('pass', 'no marketplace or classifieds markers on the pages read'))

    shop_id, name, stem = record.get('shop_id'), str(record.get('name', '')), site_stem(host)
    dupes = []
    for s in registry:
        if self_entry and s.get('shop_id') == shop_id:
            continue
        other = bare_host(s.get('origin', ''))
        why = ('host' if other == host else 'shop id' if s.get('shop_id') == shop_id else
               'domain' if len(stem) >= 4 and site_stem(other) == stem else
               'name' if close_names(name, s.get('name', '')) else
               'phone' if phones & (known_phones or {}).get(s.get('shop_id'), set()) else None)
        if why:
            dupes.append(f"{s['shop_id']} (same {why})")
    checks['not_duplicate'] = (_ok('fail', f'already in the directory as {", ".join(dupes)}') if dupes else
                               _ok('pass', 'host, domain, id, name and phone are new'))

    hit = [b for b in blocked if (lambda b_host: b_host and (host == b_host or host.endswith('.' + b_host)))(
        bare_host(str(b.get('host', ''))))]
    checks['not_blocked'] = (_ok('fail', f"on the blocked list: {hit[0].get('reason', '')}") if hit else
                             _ok('pass', 'not on the blocked list'))

    key = name_key(name)
    names_searched = {host}
    if len(key) >= 4:
        names_searched.add(name.lower())
    found = any(re.search(r'(?<![a-z0-9])' + re.escape(n) + r'(?![a-z0-9])', eval_text)
                for n in names_searched if n)
    checks['not_evaluation'] = (_ok('fail', 'named in the evaluation requests or expectations') if found else
                                _ok('pass', 'not named in the evaluation requests or expectations'))
    provenance = str(record.get('provenance', ''))
    if not provenance or re.search(r'eval|holdout|expectation|frozen', provenance, re.IGNORECASE):
        checks['not_evaluation'] = _ok('fail', 'provenance is missing or points at evaluation material')

    passed = all(c['state'] == 'pass' for c in checks.values())
    return dict(passed=passed, checks=checks,
                failed=[k for k, c in checks.items() if c['state'] == 'fail'],
                unclear=[k for k, c in checks.items() if c['state'] == 'unclear'])


def _title_key(text: str) -> str:
    return re.sub(r'[^a-z0-9؀-ۿ]+', '', str(text or '').lower())


def reverify(record: dict, web: SafeWeb) -> list[str]:
    """Re-read every page a quote came from and say which quotes no longer occur there; then re-read a few of
    the recorded priced products and say which no longer show their title or a positive price (the count is not taken on
    trust, #402)."""
    problems, bodies = [], {}

    def body_of(url):
        if url not in bodies:
            try:
                bodies[url] = web.get(url, accept='any').text()
            except FetchError as exc:
                bodies[url] = None
                problems.append(f'{url}: {exc.code}')
        return bodies[url]
    ev = record.get('evidence') or {}
    for group in ('lebanese', 'currency', 'delivery'):
        for item in ev.get(group) or []:
            url, where = item.get('url'), item.get('where')
            if where == 'url':
                continue
            body = body_of(url)
            if body is None:
                continue
            haystack = body if where == 'raw' else visible_text(body)
            if str(item.get('quote', '')) not in haystack:
                problems.append(f'{group} quote no longer on {url}')
    from types import SimpleNamespace
    from app.scout.storefronts import product_from_html
    shop = SimpleNamespace(shop_id=str(record.get('shop_id') or ''), name=str(record.get('name') or ''),
                           platform='html', origin=str(record.get('origin') or ''))
    items = [i for i in ((record.get('products') or {}).get('items') or []) if isinstance(i, dict) and i.get('url')]
    rng = random.Random(str(record.get('shop_id')))
    for item in rng.sample(items, min(REVERIFY_ITEMS, len(items))):
        url = item['url']
        try:
            page = web.get(url, accept='any')
        except FetchError as exc:
            problems.append(f'{url}: {exc.code}')
            continue
        body = page.text()
        title = _title_key(item.get('title'))[:40]
        if title and title not in _title_key(visible_text(body)):
            problems.append(f'listed product no longer on {url}')
            continue
        # The rule counts priced products (#402), so the product must still publish a positive price.
        try:
            product, _ = product_from_html(page, shop)
        except Exception:  # noqa: BLE001 - an unreadable page is reported, never trusted
            product = None
        prices = [v.price for v in (product.variants if product else []) if v.price is not None and v.price > 0]
        if not prices:
            problems.append(f'listed product no longer priced on {url}')
    return problems


# ---- evidence records --------------------------------------------------------------------------------
def record_path(shop_id: str, folder: Path = EVIDENCE_DIR) -> Path:
    if not re.fullmatch(r'[a-z0-9_]{2,40}', shop_id):
        raise ValueError(f'bad shop id {shop_id!r}')
    return Path(folder) / f'{shop_id}.json'


def read_record(shop_id: str, folder: Path = EVIDENCE_DIR) -> dict | None:
    path = record_path(shop_id, folder)
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def write_record(record: dict, folder: Path = EVIDENCE_DIR) -> Path:
    path = record_path(record['shop_id'], folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return path


# ---- GitHub (read-only for the CI check; opening issues only when asked) ------------------------------
class GitHubIssues:
    """Reads issues through the REST API with ``GITHUB_TOKEN`` (CI) or through ``gh api`` (a member's
    login). ``open_issue`` is used only by ``review-issue --open``."""

    def __init__(self, repo: str = REPO, *, token: str | None = None, run: Callable = subprocess.run):
        import os
        self.repo, self.run = repo, run
        self.token = token if token is not None else os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN')

    def _get(self, path: str):
        if self.token:
            import urllib.request
            request = urllib.request.Request(f'https://api.github.com{path}', headers={
                'Authorization': f'Bearer {self.token}', 'Accept': 'application/vnd.github+json',
                'User-Agent': 'techscout-admission'})
            try:
                with urllib.request.urlopen(request, timeout=20) as response:   # noqa: S310 - fixed host
                    return json.loads(response.read().decode('utf-8'))
            except Exception as exc:  # noqa: BLE001 - a missing issue and a failed read both fail the waiver
                if getattr(exc, 'code', None) == 404:
                    return None
                raise
        out = self.run(['gh', 'api', path], capture_output=True, text=True, encoding='utf-8')
        if out.returncode != 0:
            if 'Not Found' in (out.stderr or '') or '404' in (out.stderr or ''):
                return None
            raise RuntimeError('gh api failed')
        return json.loads(out.stdout or 'null')

    def issue(self, number: int) -> dict | None:
        raw = self._get(f'/repos/{self.repo}/issues/{int(number)}')
        if not isinstance(raw, dict) or raw.get('pull_request'):
            return None
        return dict(number=raw.get('number'), title=raw.get('title') or '', body=raw.get('body') or '',
                    state=raw.get('state'), labels=[lbl.get('name') for lbl in raw.get('labels') or []
                                                    if isinstance(lbl, dict)])

    def reviewed_hosts(self) -> set[str]:
        from app.scout.discovery import GitHub
        return GitHub(self.repo, run=self.run).reviewed_hosts()

    def open_issue(self, title: str, body: str) -> str:
        from app.scout.discovery import GitHub
        return GitHub(self.repo, run=self.run).open_issue(title, body)


def waiver_problems(sid: str, record: dict, waiver: dict, github) -> list[str]:
    """Problems with one ``approved.json`` entry: it names a ``shop-review`` issue that exists, has that label
    and names the shop, and the approver is a team member (``TEAM_LOGINS``)."""
    number, approver = waiver.get('issue'), waiver.get('approved_by')
    if not isinstance(number, int) or isinstance(number, bool) or not approver:
        return [f'{sid}: an approval needs its shop-review issue number and approver']
    if str(approver).lower() not in {login.lower() for login in TEAM_LOGINS}:
        return [f'{sid}: the approval is by {approver!r}, who is not a team member ({", ".join(sorted(TEAM_LOGINS))})']
    if github is None:
        return [f'{sid}: the approval on issue #{number} could not be checked (no GitHub access)']
    try:
        issue = github.issue(number)
    except Exception as exc:  # noqa: BLE001 - never print tokens or responses
        return [f'{sid}: the approval on issue #{number} could not be checked ({type(exc).__name__})']
    if issue is None:
        return [f'{sid}: the approval names issue #{number}, which does not exist']
    if 'shop-review' not in (issue.get('labels') or []):
        return [f'{sid}: issue #{number} named by the approval has no shop-review label']
    text = f"{issue.get('title', '')}\n{issue.get('body', '')}".lower()
    host, name = bare_host(str(record.get('origin', ''))), str(record.get('name', '')).lower()
    if host not in text and (len(name_key(name)) < 4 or name not in text):
        return [f'{sid}: issue #{number} named by the approval does not name the shop ({host})']
    return []


# ---- the same-day trial ------------------------------------------------------------------------------
def first_read_check(report: dict | None, rows: list[dict]) -> dict:
    """A clean first full read: the refresh finished ``ok`` and its priced rows meet the product rule (at
    least 5 priced in a category for it to count, at least 15 across the categories that count)."""
    counts, priced_rows = {c: 0 for c in CATEGORIES}, 0
    for r in rows:
        if priced(r.get('price')) is None:
            continue
        priced_rows += 1
        cat = category_of(r.get('title'), [r.get('product_type')] + list(r.get('tags') or []), r.get('url'))
        if cat:
            counts[cat] += 1
    rule = product_rule(counts)
    status = (report or {}).get('status')
    passed = status == 'ok' and rule['passed']
    reason = f'refresh {status or "unknown"}, {len(rows)} rows, {priced_rows} priced; {rule["reason"]}'
    return dict(passed=passed, reason=reason, rows=len(rows), priced=priced_rows,
                priced_in_categories=sum(counts.values()), priced_by_category=counts, status=status,
                checked_at=utc_now())


def _decimal(value) -> Decimal | None:
    try:
        return Decimal(str(value)) if value not in (None, '') else None
    except InvalidOperation:
        return None


def compare_page(row: dict, live_prices: list[Decimal], live_stock: list[bool | None]) -> dict:
    """One spot-checked page: the catalogue row's price and stock against the page read now.

    The catalogue keeps a product's lowest variant price and "in stock" when any variant is; the live read
    is reduced the same way. An unknown on either side is a mismatch, never a match."""
    want_price, want_stock = _decimal(row.get('price')), row.get('available')
    got_price = min(live_prices) if live_prices else None
    got_stock = True if any(s is True for s in live_stock) else (
        False if live_stock and all(s is False for s in live_stock) else None)
    price_ok = want_price is not None and got_price is not None and want_price == got_price
    stock_ok = want_stock is not None and got_stock is not None and bool(want_stock) == got_stock
    return dict(url=row.get('url'), catalogue_price=row.get('price'), live_price=None if got_price is None
                else format(got_price, 'f'), catalogue_stock=want_stock, live_stock=got_stock,
                match=price_ok and stock_ok)


def spot_verdict(results: list[dict], wanted: int = SPOT_PAGES) -> dict:
    """At least ``SPOT_MIN_COMPARED`` pages read and ``SPOT_MIN_MATCH`` of them matching. Asking for fewer
    pages does not lower the bar (``--pages 1`` used to pass, #402)."""
    compared = [r for r in results if isinstance(r, dict) and not r.get('error')]
    matched = sum(1 for r in compared if r.get('match') is True)
    ratio = Decimal(matched) / Decimal(len(compared)) if compared else Decimal(0)
    passed = len(compared) >= SPOT_MIN_COMPARED and ratio >= SPOT_MIN_MATCH
    return dict(passed=passed, pages=len(results), compared=len(compared), matched=matched,
                reason=f'{matched} of {len(compared)} pages read match the catalogue ({len(results)} sampled; '
                       f'needs {SPOT_MIN_COMPARED} read and {SPOT_MIN_MATCH:.0%} matching)',
                checked_at=utc_now(), results=results)


def trial_problems(sid: str, record: dict | None) -> list[str]:
    """Why a shop may not leave trial yet, re-derived from its record rather than the stored ``passed``
    flags: the first read must be an ``ok`` refresh whose priced counts meet the product rule, and the
    spot-check's own page results must show at least 15 pages read and 90% matching."""
    trial = (record or {}).get('trial') or {}
    first, spot = trial.get('first_read') or {}, trial.get('spot_check') or {}
    problems = []
    counts = first.get('priced_by_category')
    if not (first.get('status') == 'ok' and isinstance(counts, dict) and product_rule(counts)['passed']):
        problems.append(f'{sid}: goes live without a passing first full read in its evidence record')
    results = spot.get('results')
    if not (isinstance(results, list) and spot_verdict(results)['passed']):
        problems.append(f'{sid}: goes live without a passing spot-check of at least {SPOT_MIN_COMPARED} pages in '
                        'its evidence record')
    return problems


def expired_trials(registry: list[dict], *, folder: Path = EVIDENCE_DIR, today: datetime | None = None,
                   max_days: int = TRIAL_MAX_DAYS) -> list[str]:
    """Trial shops whose evidence was collected more than ``max_days`` ago and that still have no passing
    first read and spot-check: they should be finished or removed."""
    today = today or datetime.now(timezone.utc)
    out = []
    for entry in registry:
        if entry.get('trial') is not True or entry.get('enabled', True) is False:
            continue
        try:
            record = read_record(entry['shop_id'], folder)
        except ValueError:
            continue
        started = (((record or {}).get('trial') or {}).get('started') or (record or {}).get('checked_at') or '')
        try:
            when = datetime.fromisoformat(str(started).replace('Z', '+00:00'))
        except ValueError:
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        age = (today - when).days
        if age > max_days and trial_problems(entry['shop_id'], record):
            out.append(f"{entry['shop_id']}: on trial for {age} days without a passing first read and spot-check "
                       f'(limit {max_days}); finish the trial or remove the shop')
    return out


# ---- the CI check ------------------------------------------------------------------------------------
def blocked_additions(before: list[dict], after: list[dict]) -> list[str]:
    """Added or re-enabled shops marked ``github_blocked``: their CI re-read runs on the demo server (#532)."""
    old = {s['shop_id']: s for s in before}
    out = []
    for entry in after:
        prior = old.get(entry['shop_id'])
        returning = prior is not None and prior.get('enabled') is False and entry.get('enabled', True) is not False
        if (prior is None or returning) and entry.get('github_blocked') is True:
            out.append(entry['shop_id'])
    return out


def registry_at(ref: str, root: Path = ROOT) -> list[dict]:
    out = subprocess.run(['git', 'show', f'{ref}:config/scout-shops.json'], cwd=root, capture_output=True,
                         text=True, encoding='utf-8')
    if out.returncode != 0:
        return []
    return json.loads(out.stdout)['shops']


def load_approved(path: Path = APPROVED_PATH) -> list[dict]:
    path = Path(path)
    return json.loads(path.read_text(encoding='utf-8')).get('approved', []) if path.exists() else []


def ci_check(before: list[dict], after: list[dict], *, folder: Path = EVIDENCE_DIR, blocked: list[dict],
             eval_text: str, web: SafeWeb | None = None, approved: list[dict] | None = None,
             github=None, server_reverify: Callable[[dict], list[str]] | None = None) -> list[str]:
    """Problems with a registry change: added shops without passing evidence, and trial flags turned off
    without a passing first read and spot-check. An empty list means the change may merge.

    ``approved`` holds the team's decisions on ``shop-review`` exceptions (``approved.json``): a check in
    ``WAIVABLE`` that failed or stayed unclear may be waived for one shop, naming the issue and who approved.
    ``github`` (``GitHubIssues`` or a fake) confirms the issue exists, carries ``shop-review`` and names the
    shop; the approver must be a team member. Robots, platform, duplicate, blocked and evaluation checks can
    never be waived.

    A shop marked ``"github_blocked": true`` refuses GitHub's runners, so with ``web`` (``--live``) its
    re-read runs on the AWS demo server through ``server_reverify`` instead (#532): the same ``reverify``,
    the same pages, from another address. Without it, or when the server can't read, the check fails."""
    problems = []
    old = {s['shop_id']: s for s in before}
    phones = registry_phones(after, folder)
    for entry in after:
        sid = entry['shop_id']
        prior = old.get(sid)
        record = None
        try:
            record = read_record(sid, folder)
        except ValueError as exc:
            problems.append(f'{sid}: {exc}')
            continue
        # A disabled shop that is turned back on returns through the contract like a new one (#348).
        returning = prior is not None and prior.get('enabled') is False and entry.get('enabled', True) is not False
        if prior is None or returning:
            if record is None:
                problems.append(f'{sid}: added without an evidence record in config/shop-admission/{sid}.json')
                continue
            if record.get('origin') != entry.get('origin') or record.get('shop_id') != sid:
                problems.append(f'{sid}: the evidence record is for {record.get("origin")}, '
                                f'not {entry.get("origin")}')
                continue
            if entry.get('trial') is not True:
                problems.append(f'{sid}: a new shop is added with "trial": true')
            if entry.get('provenance') != record.get('provenance') and \
                    entry.get('provenance') not in (record.get('provenance_key'), None):
                problems.append(f'{sid}: the registry provenance does not match the evidence record')
            own_phones = {k: v for k, v in phones.items() if k != sid}
            verdict = decide(record, registry=after, blocked=blocked, eval_text=eval_text, self_entry=True,
                             known_phones=own_phones)
            bad = verdict['failed'] + verdict['unclear']
            waiver = next((a for a in (approved or []) if a.get('shop_id') == sid), None)
            if bad and waiver:
                trouble = waiver_problems(sid, record, waiver, github)
                if trouble:
                    problems += trouble
                    continue
                waived = set(waiver.get('checks') or []) & WAIVABLE
                bad = [k for k in bad if k not in waived]
            if bad:
                problems.append(f'{sid}: fails the admission contract: ' + '; '.join(
                    f'{k}: {verdict["checks"][k]["reason"]}' for k in bad))
                continue
            if web is not None and entry.get('github_blocked') is True:
                if server_reverify is None:
                    problems.append(f'{sid}: GitHub-blocked shop: its live re-read must run on the demo server (#532)')
                else:
                    problems += [f'{sid}: {p}' for p in server_reverify(record)]
            elif web is not None:
                problems += [f'{sid}: {p}' for p in reverify(record, web)]
        elif prior.get('trial') and not entry.get('trial'):
            problems += trial_problems(sid, record)
    return problems


# ---- shop-review issues and re-checks --------------------------------------------------------------
def _safe(text, limit: int = 200) -> str:
    """Text from a page, as inert inline code: no mentions, links, HTML or table breaks."""
    return '`' + re.sub(r'[`@<>\[\]|\r\n]', ' ', str(text))[:limit].strip() + '`'


def review_issue(record: dict, verdict: dict) -> tuple[str, str]:
    """The title and body of the ``shop-review`` issue for a shop that did not pass."""
    host = bare_host(str(record.get('origin', '')))
    bad = verdict['failed'] + verdict['unclear']
    title = f"[shop-review] {host}: {'failed' if verdict['failed'] else 'unclear on'} the admission contract " \
            f"({', '.join(bad)})"
    lines = [f"{_safe(record.get('name', ''), 80)} ({record.get('origin')}) was checked against the admission "
             f"contract (`app/scout/admission.py`, contract {record.get('contract')}) on "
             f"{str(record.get('checked_at', ''))[:10]} and did not pass.", '',
             '| Check | State | Reason |', '| --- | --- | --- |']
    for name, check in verdict['checks'].items():
        lines.append(f"| `{name}` | {check['state']} | {_safe(check['reason'])} |")
    lines += ['', f"Provenance: {_safe(record.get('provenance', ''))}. Pages read: {len(record.get('pages') or [])}.",
              f"Rebuild the record with `python -m app.scout.admission collect {record.get('shop_id')} "
              f"{record.get('origin')} --name ... --provenance ...`.", '',
              'Any team member may approve (an entry in `config/shop-admission/approved.json` naming this issue, '
              'the approver and the waived checks, then the on-trial PR) or reject (close this issue). Waivable: '
              + ', '.join(f'`{c}`' for c in sorted(WAIVABLE)) + '. Robots, platform, duplicate, blocked and '
              'evaluation checks cannot be waived.']
    return title, '\n'.join(lines)


def open_review_issues(records: list[dict], github, *, registry: list[dict], blocked: list[dict],
                       eval_text: str, known_phones: dict | None = None, dry_run: bool = True) -> list[dict]:
    """A ``shop-review`` issue for every record that does not pass, unless an issue already names its host
    (open or closed). With ``dry_run`` nothing is opened; the planned issues are returned either way."""
    reviewed = github.reviewed_hosts() if github is not None else set()
    out = []
    for record in records:
        in_registry = any(s.get('shop_id') == record.get('shop_id') for s in registry)
        verdict = decide(record, registry=registry, blocked=blocked, eval_text=eval_text, self_entry=in_registry,
                         known_phones=known_phones)
        if verdict['passed'] or record.get('incomplete'):
            continue
        host = bare_host(str(record.get('origin', '')))
        title, body = review_issue(record, verdict)
        planned = dict(shop_id=record.get('shop_id'), host=host, title=title, body=body, url=None)
        if host in reviewed:
            planned['skipped'] = 'a shop-review issue already names this host'
        elif not dry_run:
            planned['url'] = github.open_issue(title, body)
            reviewed.add(host)
        out.append(planned)
    return out


def recheck(collector: Collector, shops: list[dict], *, out_dir: Path, registry: list[dict],
            blocked: list[dict], eval_text: str, folder: Path = EVIDENCE_DIR) -> list[dict]:
    """Collect fresh evidence for directory shops that were admitted before the contract, or under an older
    contract, and say whether they pass now. Records are written to ``out_dir``; the directory and the
    committed evidence records are not changed."""
    phones = registry_phones(registry, folder)
    summary = []
    for shop in shops:
        record = collector.collect(shop['shop_id'], shop['origin'], name=shop.get('name') or shop['shop_id'],
                                   provenance=f"re-check of directory shop (provenance {shop.get('provenance')})",
                                   provenance_key=shop.get('provenance'))
        verdict = decide(record, registry=registry, blocked=blocked, eval_text=eval_text, self_entry=True,
                         known_phones={k: v for k, v in phones.items() if k != shop['shop_id']})
        record['decision'] = verdict
        write_record(record, out_dir)
        summary.append(dict(shop_id=shop['shop_id'], passed=verdict['passed'], failed=verdict['failed'],
                            unclear=verdict['unclear']))
    return summary


def recheck_candidates(registry: list[dict], folder: Path = EVIDENCE_DIR) -> list[dict]:
    """Enabled directory shops without an evidence record under the current contract."""
    out = []
    for shop in registry:
        if shop.get('enabled', True) is False:
            continue
        try:
            record = read_record(shop['shop_id'], folder)
        except ValueError:
            continue
        if record is None or int(record.get('contract') or 1) < CONTRACT_VERSION:
            out.append(shop)
    return out


def live_read(web: SafeWeb, shop, url: str) -> tuple[list[Decimal], list[bool | None]]:
    from app.scout.storefronts import Shopify, WooCommerce, product_from_html
    if shop.platform == 'shopify':
        product = Shopify(web, shop).product(url)
    elif shop.platform == 'woocommerce':
        product = WooCommerce(web, shop).product(url)
    else:
        product, _ = product_from_html(web.get(url, accept='html'), shop)
    variants = product.variants if product else []
    return [v.price for v in variants if v.price is not None], [v.available for v in variants]


def spot_check(web: SafeWeb, shop, rows: list[dict], *, pages: int = SPOT_PAGES, seed: int | None = None,
               reader: Callable | None = None) -> dict:
    rows_priced = [r for r in rows if r.get('price') not in (None, '') and r.get('url')]
    rng = random.Random(seed)
    sample = rng.sample(rows_priced, min(pages, len(rows_priced)))
    reader = reader or (lambda url: live_read(web, shop, url))
    results = []
    for row in sample:
        try:
            prices, stock = reader(row['url'])
            results.append(compare_page(row, prices, stock))
        except (FetchError, ValueError) as exc:
            results.append(dict(url=row['url'], error=getattr(exc, 'code', type(exc).__name__), match=False))
    return spot_verdict(results, wanted=pages)


# ---- command line ------------------------------------------------------------------------------------
USAGE = ('usage: python -m app.scout.admission collect <shop_id> <origin> --name NAME --provenance TEXT '
    '[--provenance-url URL] | decide <shop_id> ... | ci --base REF [--live] | '
    'first-read <shop_id> --report FILE [--catalog DIR] | spot-check <shop_id> [--catalog DIR] [--pages N] | '
    'review-issue <shop_id> ... [--open] | recheck [<shop_id> ...] [--out DIR] | trials')


def _opt(args: list[str], flag: str, default=None):
    if flag in args:
        i = args.index(flag)
        value = args[i + 1] if i + 1 < len(args) else default
        del args[i:i + 2]
        return value
    return default


def _no_eval_lock() -> bool:
    """Registry changes and catalogue reads are refused during an evaluation (#310, #324)."""
    from app.scout.catalog import active_eval_lock
    try:
        lock = active_eval_lock()
    except Exception as exc:  # noqa: BLE001 - never print connection details
        print(f'admission: the evaluation lock could not be checked ({type(exc).__name__})', file=sys.stderr)
        return False
    if lock:
        print(f"admission: evaluation lock #{lock['issue']} is active; no shop additions until it ends",
              file=sys.stderr)
        return False
    return True


def main(argv: list[str]) -> int:
    args = list(argv)
    cmd = args.pop(0) if args else ''
    if cmd == 'collect' and len(args) >= 2:
        name, provenance = _opt(args, '--name'), _opt(args, '--provenance')
        provenance_url, provenance_key = _opt(args, '--provenance-url'), _opt(args, '--provenance-key')
        if not name or not provenance or len(args) != 2:
            print(USAGE, file=sys.stderr)
            return 2
        if not _no_eval_lock():
            return 3
        web = SafeWeb(min_interval_s=2.0, per_host_cap=400, run_cap=1000, max_bytes=COLLECT_MAX_BYTES)
        record = Collector(web).collect(args[0], args[1], name=name, provenance=provenance,
                                        provenance_url=provenance_url, provenance_key=provenance_key)
        registry = load_registry()
        record['decision'] = decide(record, registry=registry, blocked=load_blocked(),
                                    eval_text=evaluation_text(), known_phones=registry_phones(registry))
        path = write_record(record)
        d = record['decision']
        print(json.dumps(dict(shop_id=record['shop_id'], passed=d['passed'], failed=d['failed'],
                              unclear=d['unclear'], record=str(path.relative_to(ROOT))), ensure_ascii=False))
        if not d['passed'] and not record.get('incomplete'):
            print(f'admission: open a shop-review issue: python -m app.scout.admission review-issue '
                  f'{record["shop_id"]} --open', file=sys.stderr)
        return 0
    if cmd == 'decide' and args:
        registry, blocked, text = load_registry(), load_blocked(), evaluation_text()
        phones = registry_phones(registry)
        for sid in args:
            record = read_record(sid)
            if record is None:
                print(json.dumps(dict(shop_id=sid, error='no evidence record')))
                continue
            in_registry = any(s['shop_id'] == sid for s in registry)
            d = decide(record, registry=registry, blocked=blocked, eval_text=text, self_entry=in_registry,
                       known_phones={k: v for k, v in phones.items() if k != sid})
            print(json.dumps(dict(shop_id=sid, **d), ensure_ascii=False))
        return 0
    if cmd == 'ci':
        base, live = _opt(args, '--base'), '--live' in args
        if not base:
            print(USAGE, file=sys.stderr)
            return 2
        before, after = registry_at(base), load_registry()
        shop_dir.load(REGISTRY_PATH)     # the registry itself must still load
        web = SafeWeb(min_interval_s=2.0, per_host_cap=60, run_cap=1000, max_bytes=COLLECT_MAX_BYTES) if live else None
        import os
        github = GitHubIssues(os.environ.get('GITHUB_REPOSITORY') or REPO)
        server_reverify = None
        if live and blocked_additions(before, after):
            # #532: re-read on the demo server by admission-server.yml, run from main; this job holds no token.
            from app.scout import server_reads
            import os as _os
            head = _os.environ.get('ADMISSION_HEAD_SHA') or subprocess.run(
                ['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
            base_sha = base if re.fullmatch(r'[0-9a-f]{40}', base or '') else ''

            def gh(*a):
                return subprocess.run(['gh', *a], cwd=ROOT, check=True, capture_output=True, text=True,
                                      encoding='utf-8').stdout
            server_reverify = server_reads.MainSideCheck(head, base_sha, gh=gh, repo=_os.environ.get(
                'GITHUB_REPOSITORY') or REPO)
        problems = ci_check(before, after, blocked=load_blocked(), eval_text=evaluation_text(), web=web,
                            approved=load_approved(), github=github, server_reverify=server_reverify)
        added = sorted({s['shop_id'] for s in after} - {s['shop_id'] for s in before})
        print(f'admission check: {len(added)} shop(s) added ({", ".join(added) or "none"}); '
              f'{len(problems)} problem(s)')
        for p in expired_trials(after):
            print(f'::warning::{p}')
        for p in problems:
            print(f'::error::{p}')
        return 1 if problems else 0
    if cmd == 'blocked-additions':
        base = _opt(args, '--base')
        if not base:
            print(USAGE, file=sys.stderr)
            return 2
        print('true' if blocked_additions(registry_at(base), load_registry()) else 'false')
        return 0
    if cmd == 'trials':
        expired = expired_trials(load_registry())
        for p in expired:
            print(p)
        print(f'{len(expired)} trial shop(s) past {TRIAL_MAX_DAYS} days without a passing trial')
        return 1 if expired else 0
    if cmd == 'review-issue' and args:
        do_open = '--open' in args
        args = [a for a in args if a != '--open']
        registry = load_registry()
        records = [r for r in (read_record(sid) for sid in args) if r is not None]
        github = GitHubIssues() if do_open else None
        planned = open_review_issues(records, github, registry=registry, blocked=load_blocked(),
                                     eval_text=evaluation_text(), known_phones=registry_phones(registry),
                                     dry_run=not do_open)
        for p in planned:
            print(json.dumps(dict(p, body=None if do_open else p['body']), ensure_ascii=False))
        return 0
    if cmd == 'recheck':
        out_dir = Path(_opt(args, '--out', str(ROOT / 'var' / 'shop-recheck')))
        registry = load_registry()
        shops = [s for s in registry if s['shop_id'] in args] if args else recheck_candidates(registry)
        if not shops:
            print('recheck: no shops to re-check')
            return 0
        if not _no_eval_lock():
            return 3
        web = SafeWeb(min_interval_s=2.0, per_host_cap=400, run_cap=400 * len(shops), max_bytes=COLLECT_MAX_BYTES)
        summary = recheck(Collector(web), shops, out_dir=out_dir, registry=registry, blocked=load_blocked(),
                          eval_text=evaluation_text())
        for row in summary:
            print(json.dumps(row, ensure_ascii=False))
        return 0
    if cmd == 'first-read' and args:
        report_file, folder = _opt(args, '--report'), Path(_opt(args, '--catalog', str(CATALOG_DIR)))
        sid = args[0]
        record = read_record(sid)
        if record is None or not report_file:
            print('first-read needs an evidence record and --report <refresh output>', file=sys.stderr)
            return 2
        report = None
        for line in Path(report_file).read_text(encoding='utf-8').splitlines():
            if line.strip().startswith('{'):
                row = json.loads(line)
                if row.get('shop_id') == sid:
                    report = row
        rows = json.loads((folder / f'{sid}.json').read_text(encoding='utf-8'))['rows']
        result = first_read_check(report, rows)
        result['catalog_run'] = (report or {}).get('run_id')
        record.setdefault('trial', {})['first_read'] = result
        write_record(record)
        print(json.dumps(dict(shop_id=sid, **result), ensure_ascii=False))
        return 0 if result['passed'] else 1
    if cmd == 'spot-check' and args:
        folder = Path(_opt(args, '--catalog', str(CATALOG_DIR)))
        pages = int(_opt(args, '--pages', str(SPOT_PAGES)))
        if pages < SPOT_MIN_COMPARED:
            print(f'spot-check: --pages must be at least {SPOT_MIN_COMPARED}', file=sys.stderr)
            return 2
        sid = args[0]
        shop = next((s for s in shop_dir.load() if s.shop_id == sid), None)
        record = read_record(sid)
        if shop is None or record is None:
            print(f'{sid}: not in the registry or no evidence record', file=sys.stderr)
            return 2
        rows = json.loads((folder / f'{sid}.json').read_text(encoding='utf-8'))['rows']
        web = SafeWeb(min_interval_s=3.0, per_host_cap=pages * 3, run_cap=pages * 3)
        result = spot_check(web, shop, rows, pages=pages)
        record.setdefault('trial', {})['spot_check'] = result
        write_record(record)
        print(json.dumps(dict(shop_id=sid, **{k: v for k, v in result.items() if k != 'results'}),
                         ensure_ascii=False))
        return 0 if result['passed'] else 1
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
