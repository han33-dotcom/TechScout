"""Made-up catalogue folders, product pages and a clock for refreshes."""
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.catalogue.search import MANIFEST, ShopSearch

from tests.helpers.shops import NOW, web


RUN = '20261129T010000Z-ab12'


class Folder:
    """A local catalogue folder as ``catalogue.store fetch`` writes it: shop files plus ``_snapshot.json``."""

    def __init__(self, test: unittest.TestCase, *, pinned: str | None = None, written_ago_h: float = 1.0):
        tmp = TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.pinned, self.written = pinned, NOW - timedelta(hours=written_ago_h)
        self.shops: dict[str, dict] = {}

    def add(self, shop_id: str, rows: list[dict], *, age_h: float, run_id: str = RUN, manifest: bool = True):
        fetched = (NOW - timedelta(hours=age_h)).isoformat()
        (self.path / f'{shop_id}.json').write_text(json.dumps(dict(shop_id=shop_id, fetched_at=fetched, rows=rows)),
                                                   encoding='utf-8')
        if manifest:
            self.shops[shop_id] = dict(run_id=run_id, sha256='0' * 64, rows=len(rows), priced=len(rows), fresh=True,
                                       fetched_at=fetched)
        self.write()
        return self

    def write(self):
        (self.path / MANIFEST).write_text(json.dumps(dict(fetched_by='catalog_store', written_at=self.written.isoformat(),
                                                          run_id=self.pinned, shops=self.shops)), encoding='utf-8')


def search_in(folder: Folder, shops, w=None, **kwargs) -> ShopSearch:
    return ShopSearch(w or web(), shops, cache_dir=folder.path, now=lambda: NOW, **kwargs)


class Clock:
    """A test clock that moves forward when the code sleeps, so pauses and retry-later times are real."""

    def __init__(self):
        self.t, self.slept = 1000.0, []

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.t += max(0.0, seconds)


ALLOW = 'User-agent: *\nDisallow: /cart\n'
