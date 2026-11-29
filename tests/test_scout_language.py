"""#287: the lines code writes for the buyer follow the buyer's language. Offline, synthetic data only."""
from decimal import Decimal
from types import SimpleNamespace
import unittest

from app.scout.agent import SCOPE_NOTE, deterministic_message, fallback_final, with_contract_notes
from app.scout.evidence import Evidence
from app.scout.language import TEXT, detect, has_scope_note, t
from app.scout.pipeline import listed_message, unchecked_note, unreviewed_note
from app.scout.verify import CheckedOffer


def card(tier='best', complete=True, condition='new', price='99.00'):
    return CheckedOffer(tier=tier, shop='Alpha Shop', shop_id='alpha', title='Sony WH-CH520', variant='Black',
                        url='https://alpha.example/products/x', price=Decimal(price), currency='USD', in_stock=True,
                        condition=condition, identity='exact', identity_reason='same model', complete=complete)


PLAN = SimpleNamespace(status='search', explanation='')
FINAL = SimpleNamespace(question=None)


class DetectTests(unittest.TestCase):
    def test_languages(self):
        cases = {
            'بدي سماعة جديدة للركض': 'ar',
            'shu a7san laptop lal jem3a?': 'arabizi',
            'baddi telephone jdid, shu btnsa7ne?': 'arabizi',
            'Which tablet is best for drawing?': 'en',
            'New Sony WH-CH520 in black, 2 pairs': 'en',
            'Galaxy S24 5G 256GB': 'en',
            'MacBook Air M3 2TB with 5GHz Wi-Fi, 3rd gen pen, PS5 controller': 'en',
            '': 'en',
        }
        for text, lang in cases.items():
            self.assertEqual(detect(text), lang, text)

    def test_every_line_has_all_three_languages(self):
        for key, table in TEXT.items():
            self.assertEqual(set(table), {'en', 'ar', 'arabizi'}, key)


class TemplateLanguageTests(unittest.TestCase):
    def test_the_pipeline_template_follows_the_language(self):
        cards = [card(), card(condition='unknown'), card(tier='alternative', complete=False)]
        english = listed_message(PLAN, cards, 10)
        self.assertIn('Confirmed offers', english)
        for lang in ('ar', 'arabizi'):
            text = listed_message(PLAN, cards, 10, lang)
            self.assertNotIn('Confirmed offers', text)
            self.assertIn(t('confirmed', lang), text)
            self.assertIn(t('alternatives', lang), text)
            self.assertIn(t('scope_pipeline', lang), text)
            self.assertIn('Sony WH-CH520', text)   # shop data stays as published

    def test_the_no_offer_line_follows_the_language(self):
        where = t('where_some', 'ar', answered=7, total=10)
        self.assertIn(t('none_found_at', 'ar', where=where), listed_message(PLAN, [], (7, 10), 'ar'))
        self.assertIn('Ma l2et', listed_message(PLAN, [], 10, 'arabizi'))

    def test_notes_follow_the_language(self):
        lead = dict(shop='Beta', title='Sony WH-CH520', url='https://beta.example/p', currency='USD', price='90')
        self.assertIn(t('unchecked', 'ar'), unchecked_note([lead], set(), 'ar'))
        self.assertIn(t('unreviewed', 'arabizi'), unreviewed_note([dict(shop='Beta', title='X', price=None)], 'arabizi'))

    def test_the_replaced_summary_follows_the_language(self):
        self.assertEqual(deterministic_message(FINAL, [], 'ar'), t('none_confirmed', 'ar'))
        text = deterministic_message(FINAL, [card(complete=False)], 'arabizi')
        self.assertTrue(text.startswith(t('checked_offers', 'arabizi')))

    def test_contract_notes_are_added_once_in_the_buyers_language(self):
        offers = [card(condition='unknown')]
        arabic = with_contract_notes('هذا هو العرض.', offers, 'ar')
        self.assertIn(t('scope', 'ar'), arabic)
        self.assertNotIn(SCOPE_NOTE, arabic)
        self.assertIn('Alpha Shop', arabic)
        self.assertEqual(with_contract_notes(arabic, offers, 'ar').count(t('scope', 'ar')), 1)
        self.assertIn(SCOPE_NOTE, with_contract_notes('Here it is.', offers))
        self.assertTrue(has_scope_note('Hayde l as3ar abel el TVA wel delivery', 'arabizi'))

    def test_the_fallback_follows_the_request_language(self):
        final = fallback_final(dict(text='بدي سماعة جديدة للركض'), Evidence())
        self.assertEqual(final.message, t('fallback_none', 'ar'))
        final = fallback_final(dict(text='A new pair of running headphones'), Evidence())
        self.assertEqual(final.message, t('fallback_none', 'en'))


if __name__ == '__main__':
    unittest.main()
