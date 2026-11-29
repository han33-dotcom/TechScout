"""Score the scout's answers with WebMall's own metrics.

WebMall (``analyze_agentlab_results/summarize_study.py``, ``calculation_results``) scores each task by
comparing the set of offer URLs the agent submitted with the expected set:

* completion: 1 when the two sets are equal, else 0;
* precision: |correct| / |submitted|, and 0 when nothing was submitted;
* recall: |correct| / |expected|.

Within a category, completion, precision and recall are averaged over its tasks, and F1 is computed from
the averaged precision and recall. A task group's figures in the paper's Table 3 are the plain average of
its categories' figures (for example 69.32 = mean of 75.00 and 63.64 for GPT-5.4 AX-Tree).

The scout has no "submit" step, so the submitted set is defined from its checked offers before the run:

* ``shown`` (headline): offers in tier best or alternative, the picks a buyer is shown;
* ``best``: tier best only (exact, in stock);
* ``listed``: best, alternative and unavailable (everything not rejected).

URLs are compared after mapping each stand-in host back to its ``{{URL_n}}`` placeholder, dropping the
query and fragment, decoding the path and removing a trailing slash. WebMall's evaluator also strips the
scheme and trailing slash but keeps the query; dropping it here only matters for variation links.
"""
from __future__ import annotations

from collections import defaultdict
from urllib.parse import unquote, urlsplit

from eval.webmall.registry import BRIDGE_HOSTS, DEFAULT_LOCAL

RULES = {'shown': ('best', 'alternative'), 'best': ('best',), 'listed': ('best', 'alternative', 'unavailable')}

# Published WebMall baselines for the three search groups: completion rate / F1 in %, from
# arXiv 2508.13024v3 Table 3 (browser agents, Browsergym/AgentLab, 50 steps). Checked on 29 Nov 2026.
PUBLISHED = {
    'GPT-5.4 AX-Tree': {'Specific Product Search': (69.32, 84.78), 'Cheapest Product Search': (54.44, 65.44),
                        'Vague Product Search': (64.44, 85.13)},
    'GPT-5.4 AX-Tree + Memory': {'Specific Product Search': (65.15, 76.60),
                                 'Cheapest Product Search': (63.33, 68.32),
                                 'Vague Product Search': (54.72, 77.38)},
    'Qwen 3.6 Plus AX-Tree': {'Specific Product Search': (51.52, 74.03), 'Cheapest Product Search': (54.44, 61.76),
                              'Vague Product Search': (38.33, 55.60)},
    'Qwen 3.6 Plus AX-Tree + Memory': {'Specific Product Search': (68.94, 77.84),
                                       'Cheapest Product Search': (54.44, 62.37),
                                       'Vague Product Search': (43.89, 59.33)},
}


def normalize(url: str, hosts: tuple[str, ...] = BRIDGE_HOSTS, local: tuple[str, ...] = DEFAULT_LOCAL) -> str:
    """``https://webmall-2.test/product/x/?a=b`` and ``{{URL_2}}/product/x/`` both become ``{{URL_2}}/product/x``."""
    url = (url or '').strip()
    if url.startswith('{{URL_'):
        head, _, rest = url.partition('}}')
        path = urlsplit('https://placeholder' + rest).path
        return head + '}}' + unquote(path).rstrip('/')
    parts = urlsplit(url)
    origin = f'{parts.scheme}://{parts.netloc}'.lower()
    for i, host in enumerate(hosts, start=1):
        if (parts.hostname or '').lower() == host.lower() or origin == local[i - 1].lower().rstrip('/'):
            return f'{{{{URL_{i}}}}}' + unquote(parts.path).rstrip('/')
    return origin + unquote(parts.path).rstrip('/')


def submitted(report: dict, rule: str = 'shown') -> set[str]:
    """The offer URLs a run report counts as its answer under ``rule``."""
    tiers = RULES[rule]
    return {normalize(o['url']) for o in report.get('offers') or [] if o.get('tier') in tiers and o.get('url')}


def task_scores(gold, model) -> tuple[int, float, float]:
    gold, model = set(gold or ()), set(model or ())
    hit = len(gold & model)
    return (int(gold == model), hit / len(model) if model else 0.0, hit / len(gold) if gold else 0.0)


def combine(rows: list[tuple[int, float, float]]) -> dict:
    """Completion, precision and recall averaged over tasks; F1 from the averages (WebMall's formula)."""
    if not rows:
        return dict(n=0, cr=0.0, p=0.0, r=0.0, f1=0.0)
    n = len(rows)
    cr, p, r = (sum(x[i] for x in rows) / n for i in range(3))
    return dict(n=n, cr=cr, p=p, r=r, f1=2 * p * r / (p + r) if p + r else 0.0)


def aggregate(results: list[dict]) -> dict:
    """``results``: one dict per task with ``group``, ``category_name``, ``gold`` and ``model`` sets.
    Returns per-category figures and per-group figures (the mean of the group's categories)."""
    by_category: dict[tuple[str, str], list] = defaultdict(list)
    for row in results:
        by_category[(row['group'], row['category_name'])].append(task_scores(row['gold'], row['model']))
    categories = {key: combine(rows) for key, rows in by_category.items()}
    groups: dict[str, dict] = {}
    for group in sorted({g for g, _ in categories}):
        parts = [v for (g, _), v in categories.items() if g == group]
        groups[group] = dict(categories=len(parts), n=sum(v['n'] for v in parts),
                             **{k: sum(v[k] for v in parts) / len(parts) for k in ('cr', 'p', 'r', 'f1')})
    return dict(categories={f'{g} / {c}': v for (g, c), v in sorted(categories.items())}, groups=groups)
