"""A made-up candidate shop for the admission contract."""
import json

import httpx2

from app.reading.safe_web import SafeWeb


PUBLIC = '93.184.216.34'

ALLOW = 'User-agent: *\nDisallow: /cart\n'
LEB_HOME = ('<html><body><header><a href="/pages/contact">Contact</a><a href="/pages/delivery">Delivery</a>'
            '</header><h1>Phones and laptops</h1><footer>Call us: +961 1 234 567. Showroom: Hamra Street, '
            'Beirut, Lebanon.</footer></body></html>')

LEB_DELIVERY = '<html><body><p>We deliver all over Lebanon within 2 to 3 working days.</p></body></html>'


def phones(n, start=0):
    return [dict(title=f'Galaxy A{start + i} phone 128GB', handle=f'galaxy-a{start + i}', product_type='Phones',
                 tags=['phone'], variants=[dict(price='199.00', available=True)]) for i in range(n)]


def product_page(product, origin, call_for_price=False):
    """A product page with schema.org JSON-LD, as real shops publish it; without a price when it is "Call for price"."""
    url = f"{origin}/products/{product['handle']}"
    if call_for_price:
        offer = dict(**{'@type': 'Offer'}, url=url, availability='https://schema.org/InStock')
        extra = '<p>Call for price</p>'
    else:
        price = (product.get('variants') or [{}])[0].get('price', '199.00')
        offer = dict(**{'@type': 'Offer'}, url=url, price=price, priceCurrency='USD',
                     availability='https://schema.org/InStock')
        extra = ''
    ld = json.dumps({'@context': 'https://schema.org', '@type': 'Product', 'name': product['title'], 'url': url,
                     'offers': offer})
    return (f'<html><head><title>{product["title"]}</title><script type="application/ld+json">{ld}</script></head>'
            f'<body><h1>{product["title"]}</h1>{extra}</body></html>')


class Site:
    """A synthetic Shopify shop; each test changes the pages it needs."""

    def __init__(self, *, home=LEB_HOME, pages=None, robots=ALLOW, currency='USD', products=None):
        self.home, self.robots, self.currency = home, robots, currency
        self.pages = {'/pages/delivery': LEB_DELIVERY, '/pages/contact': '<html><body>Write to us</body></html>'}
        self.pages.update(pages or {})
        self.products = phones(40) if products is None else products
        self.seen: list[str] = []
        self.call_for_price = False   # product pages publish no price ("Call for price")

    @staticmethod
    def origin_url(request):
        return f'{request.url.scheme}://{request.url.host}'

    def __call__(self, request):
        path = request.url.path
        self.seen.append(path)
        if path == '/robots.txt':
            return httpx2.Response(200, text=self.robots)
        if path == '/':
            return httpx2.Response(200, text=self.home, headers={'content-type': 'text/html'})
        if path == '/meta.json':
            return httpx2.Response(200, text=json.dumps({'myshopify_domain': 'x.myshopify.com',
                                                         'currency': self.currency, 'country': 'LB'}),
                                   headers={'content-type': 'application/json'})
        if path == '/products.json':
            page = int(request.url.params.get('page', '1'))
            items = self.products[(page - 1) * 250:page * 250]
            return httpx2.Response(200, json=dict(products=items))
        if path in self.pages:
            return httpx2.Response(200, text=self.pages[path], headers={'content-type': 'text/html'})
        if path.startswith('/products/'):
            product = next((p for p in self.products if f"/products/{p.get('handle')}" == path), None)
            if product is not None:
                return httpx2.Response(200, text=product_page(product, self.origin_url(request), self.call_for_price),
                                       headers={'content-type': 'text/html'})
        return httpx2.Response(404)


def make_web(handler):
    return SafeWeb(transport=httpx2.MockTransport(handler), resolver=lambda h, p: [PUBLIC], min_interval_s=0,
                   per_host_cap=10_000, run_cap=10_000, sleep=lambda s: None)
