"""A shop directory in a temporary database."""
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from sqlalchemy import text

from app.catalogue import store as cs
from app.shops import store as ss


T0 = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)

BOT = 'workflow:Shop trial#123'

PERSON = 'github:Ahmad860187'


def shop(sid, **kw):
    row = dict(shop_id=sid, name=sid.title(), origin=f'https://{sid}.test', platform='shopify', provenance='seed')
    row.update(kw)
    return row


def record(sid, passed=True, origin=None):
    return dict(shop_id=sid, name=sid.title(), origin=origin or f'https://{sid}.test', contract=2,
                checked_at='2026-11-29T19:41:58Z', provenance='onesouq', provenance_key='seed',
                detected=dict(platform='woocommerce'),
                decision=dict(passed=passed, checks={}, failed=[] if passed else ['products'], unclear=[]))


class DirectoryCase(unittest.TestCase):
    url = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.store = cs.CatalogStore(self.url or f'sqlite:///{self.dir / "catalog.db"}')
        self.store.create()
        self.shops = ss.ShopDirectory(self.store)
        self.shops.create()
        self.shops.create()   # idempotent

    def tearDown(self):
        if self.store.engine.dialect.name == 'postgresql':
            ss.shop_metadata.drop_all(self.store.engine)
            cs.metadata.drop_all(self.store.engine)
            with self.store.engine.begin() as db:
                db.execute(text('DROP FUNCTION IF EXISTS catalog.shop_history_append_only()'))
        self.store.engine.dispose()
        self.tmp.cleanup()

    def add(self, sid='alpha', status='trial', **kw):
        fields = {k: v for k, v in shop(sid, **kw).items() if k != 'shop_id'}
        return self.shops.apply(sid, to_status=status, fields=fields, reason='admitted by the contract',
                                actor=BOT, evidence_ref='admission 1', source_commit='a' * 40, now=T0)

    def fill(self):
        """A directory with a trial, a live and a disabled shop, evidence, a waiver and a blocked host."""
        self.shops.block_host('onesouqlb.com', 'price-comparison site', actor=BOT)
        with self.store.engine.begin() as db:
            db.execute(ss.PROVENANCE.insert().values(key='seed', description='test seed'))
        phone = dict(record('alpha'), evidence=dict(lebanese=[dict(kind='phone', quote='+961 70686066')]))
        self.add('alpha', notes='n')
        self.add('beta', platform='html', city='Beirut')
        self.shops.apply('beta', to_status='live', reason='clean first read', actor=BOT)
        self.add('gamma')
        self.shops.apply('gamma', to_status='disabled', reason='shop closed', actor=BOT)
        self.shops.record_admission('alpha', phone, kind='collect', actor=BOT)
        self.shops.record_admission('beta', record('beta', passed=False), kind='collect', actor=BOT)
        waiver = dict(shop_id='beta', checks=['products'], issue=337, approved_by='Ahmad860187')
        self.shops.record_admission('beta', waiver, kind='waiver', actor=PERSON, waived=['products'], review_issue=337)
        return dict(alpha=phone, beta=record('beta', passed=False)), waiver
