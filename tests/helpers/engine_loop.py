"""The engine's loop with fake tools, a fake clock and a fake ledger hold."""
from datetime import datetime, timezone
from decimal import Decimal
import json

from app.engine import agent
from app.engine.evidence import Evidence, product_text
from app.reading.storefronts import FetchError, Product, Variant


T0 = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)


def product(url='https://shop.lb/p/phone-x', price='395', condition='new'):
    return Product(shop_id='shoplb', shop_name='Shop LB', platform='shopify', product_id='1',
                   title='Phone X 256GB', url=url, source='json', endpoint=url, sha256='0', observed_at=T0,
                   condition=condition, description='Brand new, sealed. In stock.',
                   variants=[Variant(variant_id='1', title='256GB', price=Decimal(price), currency='USD',
                                     available=True)])


class FakeTools:
    def __init__(self):
        self.evidence = Evidence()
        self.opened, self.allowed = [], []

    def _shop_for(self, url):
        return object() if 'shop.lb' in url else None

    def search(self, query, shop_ids):
        return dict(hits=[dict(shop='Shop LB', title='Phone X', price='395', url='https://shop.lb/p/phone-x')])

    def allow_link(self, url):
        self.allowed.append(url)

    def open(self, url):
        if 'shop.lb' not in url and url not in self.allowed:
            raise FetchError('OUT_OF_DIRECTORY', 'not reviewed')
        self.opened.append(url)
        p = product(url)
        obs = self.evidence.add('P', kind='product', url=url, shop_id='shoplb', observed_at=T0, sha256='0',
                                text=product_text(p), product=p)
        return dict(obs=obs.obs_id)


def call(name, args, i):
    return dict(id=f'c{i}', type='function', function=dict(name=name, arguments=json.dumps(args)))


def reply(*calls):
    return dict(model=agent.MODEL, choices=[dict(message=dict(role='assistant', content=None, tool_calls=list(calls)))])


class Clock:
    def __init__(self, step=1.0):
        self.t, self.step = 0.0, step

    def __call__(self):
        self.t += self.step
        return self.t


GOOD = dict(message='My pick is the Shop LB one at $395.', picks=[dict(
    url='https://shop.lb/p/phone-x', title='Phone X 256GB', price='395', currency='USD', stock='in_stock', condition='new',
    quotes=[dict(claim='price', text='"price": "395"'), dict(claim='condition', text='Brand new, sealed'),
            dict(claim='stock', text='In stock')])])


class Hold:
    """A fake ledger hold that remembers how it ended."""
    log: list = []

    def __init__(self, job, usd, seconds):
        self.job, self.usd, self.end = job, usd, None
        Hold.log.append(self)

    def record(self, metadata):
        self.metadata = metadata

    def dispatch(self):
        pass

    def complete(self, cost, elapsed):
        self.end = ('settled', cost)

    def uncertain(self):
        self.end = ('uncertain', None)
