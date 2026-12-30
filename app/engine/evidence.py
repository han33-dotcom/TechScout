"""What was read in one turn. Product reads get ``P1, P2, ...`` and page reads ``T1, T2, ...``.

Each observation keeps the URL actually read, the UTC time, the SHA-256 of the response and the text. It lives for one
turn, so nothing from an earlier turn or from the model's memory can pass as current evidence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import json
import threading

from app.reading.storefronts import Product


@dataclass
class Observation:
    obs_id: str
    kind: str                 # 'product' | 'page'
    url: str
    shop_id: str | None
    observed_at: datetime
    sha256: str
    text: str                 # what the agent saw, used for quote checks
    product: Product | None = None
    meta: dict = field(default_factory=dict)


class Evidence:
    def __init__(self):
        self._lock = threading.Lock()
        self._items: dict[str, Observation] = {}
        self._counters = {'P': 0, 'T': 0}

    def add(self, prefix: str, **kwargs) -> Observation:
        with self._lock:
            self._counters[prefix] += 1
            obs = Observation(obs_id=f'{prefix}{self._counters[prefix]}', **kwargs)
            self._items[obs.obs_id] = obs
            return obs

    def get(self, obs_id: str | None) -> Observation | None:
        if not obs_id:
            return None
        return self._items.get(str(obs_id).strip().upper())


def product_text(product: Product) -> str:
    """The searchable text of a product observation (what quotes are checked against)."""
    compact = product.compact()
    return json.dumps(compact, ensure_ascii=False)

