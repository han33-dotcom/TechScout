"""What the buyer is shown is what the shop's page says: price, budget, stock and specs, and an undo that restores the
list. Offline, on made-up pages; each case was read wrongly before 29 Dec 2026, or 30 Dec for ReadPageTests and
AmountTests."""
from decimal import Decimal as D
import unittest

import httpx2

from app.agentic import agent, lebtech, listing, verify
from app.scout.catalog import ShopSearch
from app.scout.evidence import Evidence
from app.scout.shops import Shop
from app.scout.tools import Tools
from app.scout.web import SafeWeb
from test_agentic_threats import AgenticCase, final, honest_pick, honest_shops, opens, run_page_turn, SHOP
from test_scout import PUBLIC
from test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real var/scout-catalog

URL = 'https://shop.example.lb/p/phone-x'


def page(**changes):
    return verify.Page(**dict(dict(
        url=URL, shop='Shop', directory=True, read_at='2026-12-05T09:00:00Z', title='Phone X 256GB',
        core='Phone X 256GB, brand new', text='Phone X 256GB, brand new. USD 999. 6.7-inch screen, 5,000 mAh. RAM: 12',
        prices=[(D('999'), 'USD')], conditions=['new']), **changes))


def pick(**changes):
    return dict(dict(url=URL, title='Phone X 256GB', price='999', currency='USD', stock='not_stated', condition='new',
                     quotes=[]), **changes)


def check(*picks, message='Here it is.', on=None, buyer='a phone', **limits):
    on = on or page()
    return verify.check(dict(message=message, picks=list(picks)), {verify.key(URL): on},
                        dict(listing.fresh(), **limits), buyer)


class WholeTurnTests(AgenticCase):
    def test_the_card_on_the_page_carries_the_shops_price(self):
        # The made-up shop's page says USD 395; the model rounds it to 394 in the offer and says 395 in its message.
        r = run_page_turn([opens(SHOP), final(dict(message='Shop LB has it at $395.', picks=[dict(honest_pick(), price='394')]))],
                          honest_shops(), 'Phone X 256GB in Lebanon?')
        self.assertEqual([c['price'] for c in r.cards], ['395.00'])


class PriceTests(unittest.TestCase):
    def test_the_buyer_sees_the_pages_price_not_the_drafts(self):
        pages = {verify.key(URL): page()}
        draft = verify.settle(dict(message='m', picks=[pick(price='990')], alternatives=[
            pick(price='1000', why='other')]), pages)
        self.assertEqual([p['price'] for p in draft['picks'] + draft['alternatives']], ['999', '999'])
        self.assertIn('USD 999.00', verify.render(draft, pages, 'en', '')[0])

    def test_the_nearest_of_two_close_variants_is_used_and_a_wrong_price_is_still_refused(self):
        on = {verify.key(URL): page(prices=[(D('999'), 'USD'), (D('1005'), 'USD')])}
        self.assertEqual(verify.settle(dict(picks=[pick(price='1004')]), on)['picks'][0]['price'], '1005')
        self.assertEqual(verify.settle(dict(picks=[pick(price='900')]), on)['picks'][0]['price'], '900')
        self.assertIn('is not a price this page states', check(pick(price='900'))[0][0])

    def test_the_budget_is_compared_with_the_pages_price(self):
        problems, failed = check(pick(price='990'), max_usd='990')
        self.assertEqual(failed, [1])
        self.assertIn("USD 999 is over the buyer's maximum of USD 990", problems[0])
        self.assertEqual(check(pick(price='999'), max_usd='999'), ([], []))

    def test_the_message_may_state_only_the_pages_price(self):
        self.assertEqual(check(pick(price='990'), message='It costs $999.')[0], [])
        self.assertIn("'$990'", check(pick(price='990'), message='It costs $990.')[0][0])


class SmallRulesTests(unittest.TestCase):
    def test_no_more_than_three_picks_are_shown(self):
        problems, failed = check(*[pick()] * 5)
        self.assertEqual((problems, failed), (['at most 3 picks: keep the best ones'], [4, 5]))
        self.assertEqual(len(verify.strip_failed(dict(picks=[pick()] * 5), failed)['picks']), 3)
        self.assertEqual(check(*[pick()] * 3), ([], []))

    def test_the_buyer_never_reads_a_code_name(self):
        lst = listing.fresh()
        for field, value in (('subject', 'phone'), ('exact_model', 'Phone X'), ('use', 'work'), ('max_usd', 150),
                             ('target_usd', 150), ('condition', 'used_ok'), ('needs', '16GB'), ('rejected', 'Phone Y')):
            said = 'phone X or Y for work, 16GB, used, 150'
            self.assertTrue(listing.update(lst, dict(field=field, value=value, op='add' if field in ('needs', 'rejected')
                                                     else 'set', quote=said), said, 1)[0], field)
        for lang in ('en', 'ar', 'arabizi'):
            self.assertEqual(set(listing.NAMES[lang]), set(listing.FIELDS))
            self.assertNotRegex(listing.line(lst, lang, 1), r'_usd|exact_model|used_ok|subject|rejected')

    def test_a_lebtech_answer_is_kept_for_an_hour(self):
        now, asked = [0.0], []
        client = lebtech.LebTech(post=lambda m: asked.append(1) or dict(result=dict(content=[dict(text='x')])),
                                 clock=lambda: now[0], sleep=lambda s: None)
        for now[0] in (0, 3599, 3601, 3602):
            client.call('price_history', dict(product='phone-x'))
        self.assertEqual(len(asked), 2)


class StockTests(unittest.TestCase):
    def quote(self, text, page_text):
        return check(pick(stock='in_stock', quotes=[dict(claim='stock', text=text)]), on=page(text=page_text))[1]

    def test_words_that_deny_stock_are_no_proof_of_it(self):
        for text in ('This item is not available', 'No longer available', "It isn't available", 'Not currently in stock',
                     'المنتج غير متاح', 'mesh mawjoud halla2'):
            with self.subTest(text):
                self.assertEqual(self.quote(text, text + '.'), [1])

    def test_a_quote_cut_out_of_a_denial_is_no_proof_either(self):
        self.assertEqual(self.quote('available', 'This item is not available right now.'), [1])
        self.assertEqual(self.quote('available', 'Currently unavailable.'), [1])

    def test_real_stock_wording_still_counts(self):
        for text, whole in (('In stock', 'In stock, ships today.'), ('Available', 'Black: sold out. White: Available.'),
                            ('متوفر', 'متوفر في المتجر')):
            with self.subTest(text):
                self.assertEqual(self.quote(text, whole), [])


class ReadPageTests(unittest.TestCase):
    """Pages without product data, read by the real reader: only the page's text can prove a price or stock."""

    def problems(self, body, quote=None, *, title='Lumen Mini', price='800'):
        html = (f'<html><head><title>{title} | Demo</title></head><body><h1>{title}</h1><p>$800.00</p>{body}'
                '<button>Add to cart</button></body></html>')

        def shop_page(request):
            if request.url.path == '/robots.txt':
                return httpx2.Response(404)
            return httpx2.Response(200, text=html, headers={'content-type': 'text/html'})
        shop = Shop('demo', 'Demo Shop', 'https://demo.example', platform='html', currency='USD', provenance='test')
        web = SafeWeb(transport=httpx2.MockTransport(shop_page), resolver=lambda host, port: [PUBLIC],
                      sleep=lambda s: None, min_interval_s=0)
        box = agent.Box(dict(list=listing.fresh(), turn=1), title, None, Tools(web, ShopSearch(web, [shop]), Evidence()))
        url = 'https://demo.example/p/1'
        self.assertNotIn('error', box.open_page(url))
        quotes = [dict(claim='price', text='$800.00')] + ([dict(claim='stock', text=quote)] if quote else [])
        draft = dict(message=f'{title} $800 at Demo Shop.', picks=[dict(
            url=url, title=title, price=price, currency='USD', stock='in_stock' if quote else 'not_stated',
            condition='not_stated', quotes=quotes)])
        return verify.check(draft, box.pages, listing.fresh(), title)[0]

    def test_stock_a_visitor_can_read_counts(self):
        self.assertEqual(self.problems('<p>In stock</p>', 'In stock'), [])
        self.assertEqual(self.problems('<p>In stock. Any questions?</p>', 'In stock'), [])

    def test_stock_a_visitor_cannot_read_or_that_only_asks_is_no_proof(self):
        for body, quote in (
                ('<p style="display:none">In stock</p>', 'In stock'),
                ('<p hidden>In stock</p><p>Sold out</p>', 'In stock'),
                ('<div><span class="in-stock">In stock</span><span class="out-of-stock">Out of stock</span></div>', 'In stock'),
                ('<h3>Is the Lumen Mini currently in stock?</h3>', 'currently in stock'),
                ('<div class="faq"><p>Every item shown is in stock.</p></div>', 'Every item shown is in stock')):
            with self.subTest(body):
                (problem,) = self.problems(body, quote)
                self.assertIn('"in stock" needs the page', problem)

    def test_a_number_in_the_name_is_not_the_price(self):
        self.assertEqual(self.problems('', title='Lumen Phone 15'), [])       # it read "15 $" as USD 15
        self.assertTrue(self.problems('', title='Lumen Phone 15', price='15'))


class AmountTests(unittest.TestCase):
    def test_the_dollar_sign_belongs_to_its_own_number(self):
        for text, amounts in (('iPhone 15 $800', ['800']), ('Galaxy A55 $320.00', ['320.00']), ('Note 13 USD 180', ['180']),
                              ('iPhone 15 $ 800 256GB', ['800']), ('AirPods Pro 3 $205', ['205']), ('$1,299', ['1299']),
                              ('1299$ 256GB', ['1299']), ('450 USD 2 years warranty', ['450']), ('450$ 2 years', ['450']),
                              ('was 500 $ now 450 $', ['500', '450']), ('829 USD 849 USD', ['829', '849']),
                              ('up to 1000 dollars', ['1000']), ('100 دولار', ['100'])):
            with self.subTest(text):
                self.assertEqual([str(verify.money(m.group(1) or m.group(2)))
                                  for m in verify.MONEY.finditer(listing.norm(text))], amounts)


class SpecTests(unittest.TestCase):
    def refused(self, message, **kw):
        return [p for p in check(pick(), message=message, **kw)[0] if 'is on no page' in p]

    def test_digits_inside_another_number_are_no_evidence(self):
        for text in ('It has 25 GB of memory.', 'It has a 99 Hz screen.', 'It has 56GB of storage.'):
            with self.subTest(text):
                self.assertEqual(len(self.refused(text)), 1)

    def test_a_number_the_page_gives_with_another_unit_is_refused(self):
        self.assertEqual(len(self.refused('It weighs 256 g.')), 1)

    def test_the_same_spec_written_another_way_is_accepted(self):
        for text in ('256 GB of storage.', 'A 6.7" screen.', 'A 6.7 inch screen.', '5000 mAh battery.', '12GB of RAM.'):
            with self.subTest(text):
                self.assertEqual(self.refused(text), [])
        self.assertEqual(self.refused('It fits your 16GB need.', buyer='16 GB please'), [])

    def test_words_that_only_look_like_specs_are_left_alone(self):
        for text in ('A 5G phone.', 'I found 2 in Beirut.', 'It shows 3 in stock.', 'El shashe wad7in.'):
            with self.subTest(text):
                self.assertEqual(self.refused(text), [])


class UndoTests(unittest.TestCase):
    def change(self, lst, turn, message, **change):
        return listing.update(lst, dict(dict(quote=message), **change), message, turn)

    def test_undo_restores_a_budget_without_the_amount_being_repeated(self):
        lst = listing.fresh()
        self.change(lst, 1, 'under $150', field='max_usd', value=150)
        self.change(lst, 2, 'max is now $120', field='max_usd', value=120)
        self.assertEqual(self.change(lst, 3, 'undo', field='max_usd', op='undo', value=None), (True, 'applied'))
        self.assertEqual(lst['max_usd'], '150')
        self.assertIn('changed now: maximum price;', listing.line(lst, 'en', 3))
        self.change(lst, 4, 'undo', field='max_usd', op='undo', value=None)      # one step further back
        self.assertIsNone(lst['max_usd'])
        applied, why = self.change(lst, 5, 'undo', field='max_usd', op='undo', value=None)
        self.assertEqual((applied, why), (False, 'no change of max_usd to undo'))

    def test_undo_takes_back_everything_the_turn_did_to_a_field(self):
        lst = listing.fresh()
        self.change(lst, 1, 'wireless', field='needs', op='add', value='wireless')
        for need in ('16GB', 'light'):
            self.change(lst, 2, '16GB and light', field='needs', op='add', value=need, quote=need)
        self.change(lst, 3, 'رجّع', field='needs', op='undo', value=None)
        self.assertEqual(lst['needs'], ['wireless'])

    def test_undo_needs_the_buyers_words_and_a_change_to_take_back(self):
        lst = listing.fresh()
        self.assertFalse(self.change(lst, 1, 'undo', field='condition', op='undo', value=None)[0])
        self.change(lst, 1, 'used is fine', field='condition', value='used_ok')
        self.assertFalse(listing.update(lst, dict(field='condition', op='undo', value=None, quote='undo'), 'thanks', 2)[0])
        self.assertEqual(lst['condition'], 'used_ok')

    def test_a_list_saved_before_this_change_is_left_alone(self):
        lst = dict(listing.fresh(), max_usd='120', changes=[dict(turn=1, field='max_usd', op='set', value=120, quote='x')])
        self.assertFalse(self.change(lst, 2, 'undo', field='max_usd', op='undo', value=None)[0])
        self.assertEqual(lst['max_usd'], '120')


if __name__ == '__main__':
    unittest.main()
