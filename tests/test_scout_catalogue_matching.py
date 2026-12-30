"""Catalogue search matching gaps found by #305's final check, offline with synthetic catalogue rows.

* model codes typed with or without hyphens or spaces ("WHCH520" / "WH-CH520", "WH1000XM5" / "WH-1000XM5");
* storage written "256 GB" or "256GB";
* broad queries: a shop's listing of the exact model is not pushed out by its Pro / Max / used variants.
"""
from __future__ import annotations

import unittest

from app.catalogue.search import PreparedIndex, score, tokens
from tests.test_scout import ALPHA, GAMMA, web
from tests.test_scout_catalogue_first import Folder, search_in


def row(title, url, price='100.00'):
    return dict(title=title, url=url, price_min=price, price=price, currency='USD', available=True, platform='shopify')


CH520 = row('Sony WH-CH520 Wireless On-Ear Headphones', 'https://alpha.example/p/ch520', '45.00')
XM5 = row('Sony WH-1000XM5 Noise Cancelling Headphones', 'https://alpha.example/p/xm5', '299.00')
XM5_GLUED = row('Sony WH1000XM5 Wireless Headphones', 'https://alpha.example/p/xm5-glued', '289.00')
OTHER = row('Sony WH-CH720N Headphones', 'https://alpha.example/p/ch720n', '79.00')


def urls(hits):
    return [h.url for h in hits]


class ModelCodeTests(unittest.TestCase):
    def setUp(self):
        self.index = PreparedIndex([CH520, XM5, XM5_GLUED, OTHER])

    def best(self, query):
        return [r['url'] for s, r in self.index.best(query, 6) if s > 0]

    def test_a_code_typed_without_hyphens_finds_the_hyphenated_title(self):
        self.assertEqual(self.best('WHCH520')[0], CH520['url'])
        self.assertNotIn(OTHER['url'], self.best('WHCH520'))
        self.assertEqual(self.best('WH1000XM5')[:2], [XM5_GLUED['url'], XM5['url']])

    def test_a_hyphenated_code_finds_the_title_written_together(self):
        for query in ('WH-1000XM5', 'WH 1000XM5', 'Sony WH-1000XM5'):
            with self.subTest(query=query):
                found = self.best(query)
                self.assertIn(XM5_GLUED['url'], found)
                self.assertIn(XM5['url'], found)
                self.assertEqual(score(query, XM5_GLUED['title']), 1.0)

    def test_the_same_scale_scores_live_titles(self):
        # rank() scores live hits with score(): a glued query matches a hyphenated live title fully.
        self.assertEqual(score('WHCH520', 'Sony WH-CH520 headphones'), 1.0)
        self.assertEqual(score('WH-1000XM5', 'Sony WH1000XM5'), 1.0)
        self.assertLess(score('WHCH520', 'Sony WH-CH720N headphones'), 0.5)

    def test_short_words_do_not_glue_into_false_codes(self):
        # "pro" + "max" is not a code: a shop name such as "IT Promax" in a title does not match "Pro Max".
        self.assertLess(score('iPhone 17 Pro Max', 'iPhone 17 Air | IT Promax'), 1.0)


class StorageSpacingTests(unittest.TestCase):
    def test_storage_is_one_word_however_it_is_spaced(self):
        self.assertEqual(tokens('256 GB'), ['256gb'])
        self.assertEqual(tokens('256GB'), ['256gb'])
        self.assertEqual(tokens('1 TB SSD, 16 gb RAM'), ['1tb', 'ssd', '16gb', 'ram'])
        self.assertEqual(tokens('8GB/256GB'), ['8gb', '256gb'])

    def test_a_spaced_query_ranks_the_right_storage_first(self):
        index = PreparedIndex([row('iPhone 17 Pro Max 512GB', 'https://a.example/512'),
                               row('iPhone 17 Pro Max 1TB', 'https://a.example/1tb'),
                               row('iPhone 17 Pro Max 256GB', 'https://a.example/256')])
        for query in ('iPhone 17 Pro Max 256 GB', 'iPhone 17 Pro Max 256GB'):
            with self.subTest(query=query):
                self.assertEqual(index.best(query, 1)[0][1]['url'], 'https://a.example/256')
        self.assertEqual(score('iPhone 17 Pro Max 256 GB', 'Apple iPhone 17 Pro Max 256GB'), 1.0)


class BroadQueryTests(unittest.TestCase):
    VARIANTS = [row(t, f'https://alpha.example/p/{i}', p) for i, (t, p) in enumerate([
        ('Apple iPhone 16 Pro Max Natural Titanium', '1199.00'), ('Apple iPhone 16 Pro Black', '999.00'),
        ('Apple iPhone 16 Plus 128GB', '899.00'), ('Used Apple iPhone 16 Pro', '650.00'),
        ('Apple iPhone 16 Pro Max Open Box', '950.00'), ('Apple iPhone 16 Plus Ultramarine', '899.00'),
        ('Apple iPhone 16e 128GB', '599.00'), ('Apple iPhone 16 128GB Black', '799.00')])]

    def test_the_exact_model_is_kept_among_a_shops_variants(self):
        found = [r['url'] for _, r in PreparedIndex(self.VARIANTS).best('iPhone 16', 6)]
        self.assertEqual(found[0], 'https://alpha.example/p/7')   # "Apple iPhone 16 128GB Black"

    def test_a_shops_first_hit_in_a_search_is_the_exact_model(self):
        folder = Folder(self).add('alpha', self.VARIANTS, age_h=2).add('gamma', [CH520], age_h=2)
        w = web()
        report = search_in(folder, [ALPHA, GAMMA], w).search('iPhone 16')
        self.assertEqual(w.requests, 0)
        alpha = [h for h in report.hits if h.shop_id == 'alpha']
        self.assertEqual(alpha[0].title, 'Apple iPhone 16 128GB Black')
        # Asked for the Pro Max, the Pro Max comes first.
        report = search_in(folder, [ALPHA, GAMMA], w).search('iPhone 16 Pro Max')
        self.assertIn('Pro Max', [h for h in report.hits if h.shop_id == 'alpha'][0].title)


class AccessoryTests(unittest.TestCase):
    PHONE = row('Apple iPhone 17 Pro Max 256GB', 'https://alpha.example/p/phone', '1450.00')
    EXTRAS = [row(t, f'https://alpha.example/p/x{i}', p) for i, (t, p) in enumerate([
        ('Camera Armor For iPhone 17/17 Pro Max', '5.00'), ('ZAGG Cases Luxe Snap Apple iPhone 17 Pro Max', '12.00'),
        ('TELESIN Master Grip for iPhone 17 Pro Max', '113.00'), ('SKINARMA Myst for Apple iPhone 17 Pro Max', '24.00')])]

    def test_cheap_accessories_do_not_rank_above_the_phone(self):
        for title in [r['title'] for r in self.EXTRAS]:
            with self.subTest(title=title):
                self.assertLess(score('iPhone 17 Pro Max', title), score('iPhone 17 Pro Max', self.PHONE['title']))
        found = [r['url'] for _, r in PreparedIndex(self.EXTRAS + [self.PHONE]).best('iPhone 17 Pro Max', 6)]
        self.assertEqual(found[0], self.PHONE['url'])

    def test_a_shops_first_hit_is_the_phone_not_a_five_dollar_case(self):
        folder = Folder(self).add('alpha', self.EXTRAS + [self.PHONE], age_h=2).add('gamma', [CH520], age_h=2)
        report = search_in(folder, [ALPHA, GAMMA]).search('iPhone 17 Pro Max')
        self.assertEqual(report.hits[0].url, self.PHONE['url'])

    def test_an_asked_for_accessory_still_ranks_first(self):
        found = [r['url'] for _, r in PreparedIndex(self.EXTRAS + [self.PHONE]).best('iPhone 17 Pro Max grip', 1)]
        self.assertEqual(found, ['https://alpha.example/p/x2'])

    def test_battery_life_in_a_device_title_is_not_an_accessory(self):
        title = 'Sony WH-1000XM5 (Wireless Noise Canceling Headphones, 30-Hour Battery, Voice Control)'
        self.assertEqual(score('WH1000XM5', title), 1.0)
        self.assertEqual(score('Galaxy S25', 'Samsung Galaxy S25 128GB, all-day battery life'), 1.0)
        # A battery sold for a phone still ranks below the phone.
        self.assertLess(score('iPhone 13', 'Replacement Battery for iPhone 13'), 0.5)

    def test_for_after_the_model_is_not_an_accessory(self):
        self.assertEqual(score('Vivobook 15', 'ASUS Vivobook 15 laptop for students'), 1.0)


if __name__ == '__main__':
    unittest.main()
