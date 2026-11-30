"""WebMall's task file as buyer requests for the scout.

The task file is ``task_sets.json`` from WebMall's BrowserGym fork
(``browsergym/webmall/src/browsergym/webmall/task_sets.json``, Apache 2.0). It is downloaded only for the
approved run and never committed. Each task has a ``task`` text with ``{{URL_1}}``..``{{URL_4}}``
placeholders for the shops, a ``category`` and a ``correct_answer``.

``load_requests`` returns what the agent may see (no answers). ``load_gold`` returns the answers and is
called only by the scorer, after every run has finished.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re

from eval.webmall.registry import BRIDGE_HOSTS, SHOP_NAMES

# WebMall category -> (task group, category name) as in the paper's Table 2 (arXiv 2508.13024v3).
GROUPS = {
    'Specific_Product': ('Specific Product Search', 'Find Specific Product'),
    'Best_Fit_Specific': ('Specific Product Search', 'Products Fulfilling Specific Requirements'),
    'Best_Fit_Vague': ('Vague Product Search', 'Products Satisfying Vague Requirements'),
    'Substitute': ('Vague Product Search', 'Find Substitutes'),
    'Compatible_Products': ('Vague Product Search', 'Find Compatible Products'),
    'Cheapest_Product': ('Cheapest Product Search', 'Find Cheapest Offer'),
    'Cheapest_Best_Fit_Specific': ('Cheapest Product Search', 'Cheapest Offer Specific Requirements'),
    'Cheapest_Best_Fit_Vague': ('Cheapest Product Search', 'Cheapest Offer Vague Requirements'),
    'Add_To_Cart': ('Action & Transaction', 'Add to Cart'),
    'Checkout': ('Action & Transaction', 'Checkout'),
    'FindAndOrder': ('End To End', 'End To End'),
}
SEARCH_GROUPS = ('Specific Product Search', 'Cheapest Product Search', 'Vague Product Search')

# A rough rule for "is this one of TechScout's five categories", written from our scope (phones, laptops,
# tablets, monitors, headphones and earbuds) before the WebMall task texts were read. It is reported as a
# secondary breakdown only; the headline covers every in-scope task.
OUR_CATEGORY_WORDS = re.compile(
    r'\b(phones?|smartphones?|iphones?|galaxy|pixel|xiaomi|redmi|laptops?|notebooks?|macbooks?|chromebooks?|'
    r'tablets?|ipads?|monitors?|headphones?|headsets?|earbuds?|earphones?|airpods|buds)\b', re.IGNORECASE)
PLACEHOLDER = re.compile(r'\{\{URL_([1-4])\}\}')


@dataclass(frozen=True)
class WebMallTask:
    id: str
    category: str          # WebMall's own category key, e.g. Cheapest_Product
    group: str             # the paper's task group, e.g. Cheapest Product Search
    category_name: str     # the paper's category name
    text: str              # the buyer request the scout receives (stand-in shop URLs, shop names)
    in_scope: bool         # answered by listing offers; cart and checkout tasks are not attempted
    our_categories: bool   # the rough five-category rule above

    def request(self) -> dict:
        return dict(id=self.id, text=self.text, mode=None, destination=None, category=None)


def _read(path: Path | str):
    # utf-8-sig: a file saved by PowerShell's Out-File starts with a byte-order mark.
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def _tasks(raw) -> list[dict]:
    if not isinstance(raw, list):
        raise ValueError('task_sets.json must be a list of task sets')
    return [t for s in raw for t in s.get('tasks', [])]


def buyer_text(text: str, hosts: tuple[str, ...] = BRIDGE_HOSTS) -> str:
    """The task text with the shop placeholders and shop labels WebMall's own task code replaces."""
    text = PLACEHOLDER.sub(lambda m: f'https://{hosts[int(m.group(1)) - 1]}', text.replace('\\n', '\n'))
    for i, name in enumerate(SHOP_NAMES, start=1):
        text = text.replace(f'Shop{i}', name)
    return text.strip()


def load_requests(path: Path | str, hosts: tuple[str, ...] = BRIDGE_HOSTS) -> list[WebMallTask]:
    """Every task, without its answer. The browser-specific instruction block (submit on the solution
    page) is left out: the scout answers with checked offers instead."""
    out = []
    for t in _tasks(_read(path)):
        group, name = GROUPS.get(t['category'], ('Other', t['category']))
        answer_type = (t.get('correct_answer') or {}).get('type', 'string')
        text = buyer_text(t.get('task', ''), hosts)
        out.append(WebMallTask(id=t['id'], category=t['category'], group=group, category_name=name, text=text,
                               in_scope=answer_type == 'string' and group in SEARCH_GROUPS,
                               our_categories=bool(OUR_CATEGORY_WORDS.search(text))))
    return out


def load_gold(path: Path | str) -> dict[str, list[str]]:
    """Task id -> expected offer URLs with ``{{URL_n}}`` placeholders. Only the scorer calls this."""
    return {t['id']: list(t['correct_answer'].get('answers') or [])
            for t in _tasks(_read(path))}
