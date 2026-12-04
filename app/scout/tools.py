"""The scout agent's tools. Each returns a compact, JSON-safe result the model reads next turn.

Tool results are data. Page text is wrapped and labelled as retailer content, and the
agent is told never to follow instructions found inside it.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import re
import threading
import time
from urllib.parse import urlsplit

from app.scout import pages
from app.scout.catalog import ShopSearch
from app.scout.evidence import Evidence, product_text
from app.scout.storefronts import NOT_OFFERED, Shopify, ShopifyCatalog, WooCommerce, product_from_html
from app.scout.terms import live_terms
from app.scout.web import FetchError, SafeWeb

PAGE_CHARS = 3500
TERMS_HINT = re.compile(r'deliver|shipping|ship|fee|charge|vat|tax|cash on|location|address|branch|store|contact|'
                        r'warranty|return|توصيل|شحن', re.IGNORECASE)
POLICY_LINK = r'shipping|delivery|faq|contact|about|terms|policy|policies|location|branches|stores|warranty'


class Tools:
    def __init__(self, web: SafeWeb, search: ShopSearch, evidence: Evidence, *, shops=None,
                 extra_hosts: set[str] | None = None):
        self.web, self.search_engine, self.evidence = web, search, evidence
        self.shops = {s.shop_id: s for s in (shops if shops is not None else search.shops)}
        self.by_host = {}
        for s in self.shops.values():
            self.by_host[s.host.lower()] = s
            self.by_host[s.host.lower().removeprefix('www.')] = s
        self.extra_hosts = {h.lower() for h in (extra_hosts or set())}
        self.link_pages: set[str] = set()     # pages of a buyer's own links outside the directory (#368)
        self._link_pending: set[str] = set()  # of those, not yet opened: one open each, then nothing new (#368)
        self.calls: list[dict] = []
        self.deadline: float | None = None
        self._terms: dict[str, dict | None] = {}
        self._terms_lock = threading.Lock()
        self._opened: dict[str, str] = {}   # URL opened (no query) -> observation ID
        self._open_locks: dict[str, threading.Lock] = {}   # one open at a time per URL (#409)
        self.leads: list[dict] = []          # search leads, kept for an honest fallback answer
        self.attach_terms = True             # False in the listed-price scope: delivery terms are not read
        self.searches: list[dict] = []       # per search: shops asked, answered and failed, top hits (diagnostics)
        self.read_products: dict[str, object] = {}   # products a shop returned with a search answer in this run

    # ---- dispatch ----------------------------------------------------------------------------
    def run_many(self, calls: list[dict]) -> list[dict]:
        with ThreadPoolExecutor(max_workers=6) as pool:
            return list(pool.map(self.run_one, calls))

    def run_one(self, call: dict) -> dict:
        tool = call.get('tool')
        started = time.monotonic()
        try:
            if tool == 'search':
                out = self.search(call.get('query') or '', call.get('shop_ids') or None)
            elif tool == 'open':
                out = self.open(call.get('url') or '')
            elif tool == 'read':
                out = self.read(call.get('url') or '', call.get('terms') or [])
            elif tool == 'shop_info':
                out = self.shop_info((call.get('shop_ids') or [None])[0])
            else:
                out = dict(error='unknown tool')
        except FetchError as exc:
            out = dict(error=exc.code, reason=exc.reason)
        except Exception as exc:  # noqa: BLE001 - a tool failure is reported, never fatal
            out = dict(error='tool_failure', reason=type(exc).__name__)
        self.calls.append(dict(tool=tool, ms=round((time.monotonic() - started) * 1000),
                               ok='error' not in out, error=out.get('error')))
        return dict(call=_echo(call), result=out)

    # ---- tools -------------------------------------------------------------------------------
    def search(self, query: str, shop_ids: list[str] | None) -> dict:
        query = ' '.join(query.split())[:120]
        if len(query) < 2:
            return dict(error='empty_query', reason='write a short product query, e.g. "galaxy s24 ultra 256"')
        report = self.search_engine.search(query, shop_ids=shop_ids, deadline=self.deadline)
        hits = report.hits[:15]
        self.remember(report.products)
        self.searches.append(dict(query=query, seconds=report.seconds, local_s=report.local_s,
                                  slowest_live=list(report.slowest), shops_asked=report.shops_asked,
                                  shops_answered=report.shops_answered, failed=dict(report.failures),
                                  **catalogue_fields(report),
                                  top=[dict(shop=h.shop_id, title=h.title[:80], price=_money(h.price), url=h.url)
                                       for h in hits]))
        with self._terms_lock:
            for h in hits[:5]:
                if all(h.url != x['url'] for x in self.leads):
                    self.leads.append(dict(shop=h.shop_name, title=h.title[:100], url=h.url))
        out = dict(query=query, shops_answered=report.shops_answered, shops_asked=report.shops_asked,
                   failed_shops=sorted(report.failures), seconds=report.seconds,
                   **({'searched_live': sorted(live)} if (live := live_without_catalogue(report)) else {}),
                   hits=[dict(shop=h.shop_name, title=h.title, price=_money(h.price), cur=h.currency,
                              in_stock=h.available, url=h.url) for h in hits],
                   note='Leads only. The best matches are already opened below (details); open others if needed.')
        out['details'] = self.preopen(query, hits)
        return out

    def preopen(self, query: str, hits, *, k: int = 3) -> list[dict]:
        """Open the strongest few leads at once (free, ~1 s) so the agent can often skip an 'open' turn."""
        from app.scout.catalog import score
        chosen, seen = [], set()
        from app.scout.verify import USED
        # Strongest text match first; listings marked used or open box after new ones; in stock first.
        rank = self.search_engine.rank
        for h in sorted(hits, key=lambda h: (-round(rank(query, h.title), 2), bool(USED.search(h.title)),
                                             h.available is False)):
            key = url_key(h.url)
            if rank(query, h.title) < 0.6 or key in seen or key in self._opened:
                continue
            seen.add(key)
            chosen.append(h.url)
            if len(chosen) == k:
                break
        if not chosen:
            return []
        from concurrent.futures import wait
        pool = ThreadPoolExecutor(max_workers=k)
        futures = [pool.submit(self._safe_open, url) for url in chosen]
        done, _ = wait(futures, timeout=10)
        pool.shutdown(wait=False, cancel_futures=True)
        results = [f.result() for f in futures if f in done]
        return [_compact_product(r) for r in results if r and 'error' not in r]

    def _safe_open(self, url: str) -> dict | None:
        try:
            return self.open(url)
        except FetchError as exc:
            return dict(error=exc.code)
        except Exception:  # noqa: BLE001
            return None

    def _shop_for(self, url: str):
        host = (urlsplit(url).hostname or '').lower().rstrip('.')
        return self.by_host.get(host) or self.by_host.get(host.removeprefix('www.'))

    def allow_link(self, url: str) -> None:
        """Allow one ``open`` of a page a buyer linked from a seller outside the directory (#368), by its exact normal
        form (``links.link_key``, query included). The allowance is used up by that open, whether the read works or
        not (``close_link``): afterwards an open of a page already read returns its observation without a request,
        and anything else on that site (another page, another query string, the failed page again) is refused.
        ``read`` is always refused for it. So each linked page is requested once with its robots.txt, plus any
        same-site redirect hops (each checked against its host's robots.txt) and, as for every shop, once more after
        a "slow down" answer."""
        from app.scout.links import link_key, page_key
        key = link_key(url)
        with self._terms_lock:
            self.link_pages.add(page_key(url))
            if key and key not in self._opened:
                self._link_pending.add(key)

    def close_link(self, url: str) -> None:
        from app.scout.links import link_key
        with self._terms_lock:
            self._link_pending.discard(link_key(url))

    def _check_scope(self, url: str, tool: str = 'read'):
        shop = self._shop_for(url)
        host = (urlsplit(url).hostname or '').lower().rstrip('.')
        if shop is None and host not in self.extra_hosts:
            from app.scout.links import directory_entry, link_key, page_key
            entry = directory_entry(self, host)
            if entry is not None:   # in the directory but not live (#368): say so, request nothing
                why = 'it is on its admission trial' if entry.enabled else (entry.notes or 'no reason recorded')
                raise FetchError('SHOP_DISABLED', f'{entry.name} is not live in the directory: {why[:120]}')
            if tool == 'open':
                key = link_key(url)
                with self._terms_lock:
                    pending = key in self._link_pending
                    self._link_pending.discard(key)
                if pending or (key and key in self._opened):
                    return None   # the buyer's link: its one open, or the same page again from this run's read
            if page_key(url) in self.link_pages:
                raise FetchError('OUT_OF_DIRECTORY', "the buyer's link outside the directory was opened once; "
                                                     'it is not requested again')
            raise FetchError('OUT_OF_DIRECTORY', 'this host is not in the reviewed Lebanese shop directory')
        if shop is not None and not shop.enabled:
            raise FetchError('SHOP_DISABLED', f'{shop.name} is disabled in the directory: {shop.notes[:120]}')
        return shop

    def remember(self, products) -> None:
        """Keep products a shop returned with its search answer: opening one needs no second request."""
        for product in products or ():
            self.read_products.setdefault(url_key(product.url), product)

    def open(self, url: str) -> dict:
        """Read one product. Each URL is read once per run (#409): opening a URL that the search's pre-open or an
        earlier open already read returns that observation and sends the shop nothing. A second open of the same URL
        while the first is still reading waits for it, for no longer than the run's deadline allows. ``read`` is the
        tool that reads a page again."""
        shop = self._check_scope(url, tool='open')
        key = self._open_key(url, shop)
        with self._terms_lock:
            lock = self._open_locks.setdefault(key, threading.Lock())
        locked = lock.acquire(timeout=self._wait_seconds())
        try:
            again = self._already_opened(key)
            if again is not None:
                return again
            return self._open(url, shop, key)
        finally:
            if locked:
                lock.release()

    def _open_key(self, url: str, shop) -> str:
        """The open-once key (#409): a directory shop's URL without query or fragment; an outside page's normal form
        with its query (#368), since an outside site may route its pages by query string."""
        if shop is not None:
            return url_key(url)
        from app.scout.links import link_key
        return link_key(url) or url_key(url)

    def _wait_seconds(self) -> float:
        """How long an open may wait for the same URL's open in progress: until the run's deadline, at most 30 s."""
        if self.deadline is None:
            return 30.0
        return max(0.0, min(30.0, self.deadline - time.monotonic()))

    def _already_opened(self, key: str) -> dict | None:
        """The result of an earlier open of this URL in this run, from its observation (no request), or None."""
        obs = self.evidence.get(self._opened.get(key))
        if obs is None:
            return None
        note = 'Already read in this run: the same observation, nothing was requested again.'
        if obs.product is not None:
            return dict(obs=obs.obs_id, kind='product', **obs.product.compact(), note=note)
        return dict(obs=obs.obs_id, kind='page', note=note + ' No structured product data; read the text.',
                    title=obs.meta.get('title', ''), url=obs.url, text=_window(obs.text, 0, PAGE_CHARS))

    def _open(self, url: str, shop, key: str) -> dict:
        product, page_parsed = self.read_products.get(key), False
        if product is not None:
            pass   # already read from the shop in this run
        elif shop is not None and shop.platform == 'shopify' and '/products/' in url:
            if self.search_engine.agent_interface:
                try:
                    product = ShopifyCatalog(self.web, shop).product(url, deadline=self.deadline)
                except FetchError as exc:
                    if exc.code not in NOT_OFFERED + ('NOT_PRODUCT',):
                        raise
            if product is None:
                product = Shopify(self.web, shop).product(url, deadline=self.deadline)
        elif shop is not None and shop.platform == 'woocommerce':
            try:
                product = WooCommerce(self.web, shop).product(url, deadline=self.deadline)
            except FetchError as exc:
                if exc.code in ('RATE_LIMITED', 'RESTING'):
                    raise   # a shop that said "slow down" is not asked again through another page
                product = None
        if product is None:
            page = self.web.get(url, accept='html', deadline=self.deadline)
            product, parsed = product_from_html(page, shop or _Anon(url))
            page_parsed = product is not None
            if product is None:
                # An outside page gets its host as the seller id, as a product read from it would (#368).
                obs = self.evidence.add('T', kind='page', url=page.final_url, shop_id=(shop or _Anon(url)).shop_id,
                                        observed_at=page.observed_at, sha256=page.sha256, text=parsed.text,
                                        meta=dict(title=parsed.title, **pages.visible_meta(parsed)))
                self._opened[key] = obs.obs_id
                return dict(obs=obs.obs_id, kind='page', note='No structured product data; read the text.',
                            title=parsed.title, url=page.final_url, text=_window(parsed.text, 0, PAGE_CHARS))
        page_text = parsed.text[:30000] if page_parsed else ''
        meta = dict(page_text=page_text, **pages.visible_meta(parsed, 30000)) if page_text else {}
        obs = self.evidence.add('P', kind='product', url=product.url, shop_id=product.shop_id,
                                observed_at=product.observed_at, sha256=product.sha256,
                                text=product_text(product),
                                product=product, meta=meta)
        self._opened[self._open_key(product.url, shop)] = obs.obs_id
        self._opened[key] = obs.obs_id   # the URL asked for, when the shop's own product URL differs
        shown = product.compact()
        out = dict(obs=obs.obs_id, kind='product', **shown)
        if shop is not None and self.attach_terms:
            terms = self.terms_for(shop)
            if terms:
                out['shop_terms'] = terms
        return out

    def terms_for(self, shop) -> dict | None:
        """The shop's published delivery/VAT/address terms, re-read once per run (current receipts)."""
        with self._terms_lock:
            if shop.shop_id in self._terms:
                cached = self._terms[shop.shop_id]
                return dict(cached, note='same terms as shown earlier in this run') if cached else None
            self._terms[shop.shop_id] = None
        found = live_terms(self.web, self.evidence, shop, deadline=self.deadline)
        with self._terms_lock:
            self._terms[shop.shop_id] = found
        return found

    def read(self, url: str, terms: list[str]) -> dict:
        shop = self._check_scope(url)
        page = self.web.get(url, accept='any', deadline=self.deadline)
        if page.content_type.endswith('json'):
            text = page.text()[:60000]
            parsed = None
        else:
            parsed = pages.parse_html(page.text(), page.final_url)
            text = parsed.text
        obs = self.evidence.add('T', kind='page', url=page.final_url, shop_id=getattr(shop, 'shop_id', None),
                                observed_at=page.observed_at, sha256=page.sha256, text=text,
                                meta=dict(title=parsed.title, **pages.visible_meta(parsed)) if parsed else dict(title=''))
        terms = [t for t in terms if isinstance(t, str)][:8]
        found = pages.snippets(text, terms) if terms else []
        out = dict(obs=obs.obs_id, kind='page', url=page.final_url, title=parsed.title if parsed else '',
                   chars=len(text), snippets=found)
        if not found:
            out['text'] = _window(text, 0, PAGE_CHARS)
        if parsed:
            out['policy_links'] = pages.same_site_links(parsed, page.final_url, pattern=POLICY_LINK, limit=15)
        return out

    def shop_info(self, shop_id: str | None) -> dict:
        shop = self.shops.get(shop_id or '')
        if shop is None:
            return dict(error='unknown_shop', known=sorted(self.shops)[:60])
        info = dict(shop_id=shop.shop_id, name=shop.name, origin=shop.origin, platform=shop.platform,
                    directory_country=shop.country, directory_city=shop.city, provenance=shop.provenance,
                    notes=shop.notes)
        facts = []
        if shop.platform == 'shopify':
            try:
                meta = Shopify(self.web, shop).meta(deadline=self.deadline)
                page_text = json.dumps(meta, ensure_ascii=False)
                obs = self.evidence.add('T', kind='page', url=shop.origin + '/meta.json', shop_id=shop.shop_id,
                                        observed_at=_now(), sha256='', text=page_text, meta=dict(title='meta.json'))
                facts.append(dict(obs=obs.obs_id, source='shop meta.json', data=meta))
            except FetchError as exc:
                facts.append(dict(source='shop meta.json', error=exc.code))
        if shop.shop_id == 'technodel':
            try:
                page = self.web.get(shop.origin + '/api/llm-context', accept='json', deadline=self.deadline)
                data = json.loads(page.body).get('_metadata', {})
                keep = {k: data.get(k) for k in ('site', 'stores', 'delivery', 'warranty', 'returns', 'currency')}
                text = json.dumps(keep, ensure_ascii=False)
                obs = self.evidence.add('T', kind='page', url=page.final_url, shop_id=shop.shop_id,
                                        observed_at=page.observed_at, sha256=page.sha256, text=text,
                                        meta=dict(title='llm-context'))
                facts.append(dict(obs=obs.obs_id, source='technodel /api/llm-context', data=keep))
            except (FetchError, ValueError) as exc:
                facts.append(dict(source='llm-context', error=getattr(exc, 'code', 'bad_json')))
        try:
            page = self.web.get(shop.origin + '/', accept='html', deadline=self.deadline)
            parsed = pages.parse_html(page.text(), page.final_url)
            links = pages.same_site_links(parsed, page.final_url, pattern=POLICY_LINK, limit=20)
            lines = [ln for ln in parsed.text.split('\n') if TERMS_HINT.search(ln) and len(ln) < 300][:25]
            obs = self.evidence.add('T', kind='page', url=page.final_url, shop_id=shop.shop_id,
                                    observed_at=page.observed_at, sha256=page.sha256, text=parsed.text,
                                    meta=dict(title=parsed.title))
            facts.append(dict(obs=obs.obs_id, source='home page', delivery_and_store_lines=lines,
                              policy_links=links))
        except FetchError as exc:
            facts.append(dict(source='home page', error=exc.code))
        info['facts'] = facts
        return info


def url_key(url: str) -> str:
    """The open-once key of a URL: the URL without its query string or fragment (#409)."""
    return url.split('#')[0].split('?')[0]


class _Anon:
    def __init__(self, url):
        self.shop_id = (urlsplit(url).hostname or 'unknown')
        self.name = self.shop_id
        self.platform = 'html'


def live_without_catalogue(report) -> dict[str, str]:
    """Shops this search asked live because they had no fresh catalogue snapshot: shop_id -> reason."""
    no_fresh = getattr(report, 'no_fresh', None) or {}
    sources = getattr(report, 'sources', None) or {}
    return {k: v for k, v in no_fresh.items() if sources.get(k) == 'live'}


def catalogue_fields(report) -> dict:
    """The catalogue part of a search's diagnostics (#305): how many shops were searched in the daily
    catalogue, which were asked live for want of a fresh snapshot, and which had only an older file."""
    no_fresh = getattr(report, 'no_fresh', None) or {}
    sources = getattr(report, 'sources', None) or {}
    return dict(catalogue_shops=sum(1 for v in sources.values() if v == 'catalog'),
                searched_live=live_without_catalogue(report),
                older_catalogue={k: v for k, v in no_fresh.items() if sources.get(k) == 'index' and v == 'stale'})


def catalogue_shops(searches: list[dict], shops: dict) -> dict:
    """The names of the shops this run searched without a fresh catalogue: ``live`` (asked on the shop's own site)
    and ``older`` (searched in an older catalogue file), each as one text ('' when none), at most six names."""
    def names(key):
        ids = list(dict.fromkeys(i for s in searches for i in (s.get(key) or {})))
        shown = [getattr(shops.get(i), 'name', i) for i in ids[:6]]
        return ', '.join(shown) + (f' (+{len(ids) - 6})' if len(ids) > 6 else '') if ids else ''
    return dict(live=names('searched_live'), older=names('older_catalogue'))


def catalogue_lines(searches: list[dict], shops: dict, lang: str = 'en') -> dict:
    """The buyer-facing lines of ``catalogue_note``, apart (#665, for the chat): ``live`` (the shops were asked on
    their own sites instead: nothing is missing) and ``older`` (searched in an older catalogue file: newer items may
    be missing). Only the lines that apply are present."""
    from app.scout.language import t
    named = catalogue_shops(searches, shops)
    live, older = named['live'], named['older']
    if (live or older) and not any(s.get('catalogue_shops') for s in searches):
        return dict(live=t('no_catalogue', lang))   # no shop had a fresh catalogue: one line, not the whole directory
    return {k: v for k, v in (('live', t('searched_live', lang, shops=live) if live else ''),
                              ('older', t('older_catalogue', lang, shops=older) if older else '')) if v}


def catalogue_note(searches: list[dict], shops: dict, lang: str = 'en') -> str:
    """The buyer-facing line naming shops searched without a fresh catalogue in this run ('' if none)."""
    return '\n'.join(catalogue_lines(searches, shops, lang).values())


def with_catalogue_note(message: str, searches: list[dict], shops: dict, lang: str = 'en') -> str:
    note = catalogue_note(searches, shops, lang)
    return message.rstrip() + '\n' + note if note else message


def catalog_record(search) -> dict | None:
    """The catalogue run id and per-shop snapshot ages for a run record (None for a search without one)."""
    record = getattr(search, 'catalog_record', None)
    if record is None:
        return None
    try:
        return record()
    except Exception as exc:  # noqa: BLE001 - a record problem never sinks the buyer's answer
        return dict(error=type(exc).__name__)


def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc)


def _money(value):
    return None if value is None else format(value, 'f')


def _compact_product(r: dict) -> dict:
    """A product result without the bulk: up to 12 variants, 400 characters of description."""
    keep = {k: r.get(k) for k in ('obs', 'shop', 'shop_id', 'title', 'url', 'vendor', 'condition', 'source')}
    keep['variants'] = [{k: v.get(k) for k in ('variant_id', 'title', 'price', 'currency', 'available', 'sku')
                         if v.get(k) not in (None, '')} for v in (r.get('variants') or [])[:12]]
    keep['description'] = (r.get('description') or '')[:400]
    if r.get('shop_terms'):
        keep['shop_terms'] = r['shop_terms']
    return {k: v for k, v in keep.items() if v not in (None, '', [])}


def _window(text: str, start: int, size: int) -> str:
    return text[start:start + size]


def _echo(call: dict) -> dict:
    return {k: v for k, v in call.items() if v not in (None, [], '')}
