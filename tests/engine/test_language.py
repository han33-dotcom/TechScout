"""The buyer's language, read from their own words (app/engine/language.py). Offline."""
import unittest

from app.engine.language import carry_language, detect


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

    def test_a_link_never_decides_the_language(self):
        self.assertEqual(detect('Is this a good deal? https://shop.example/galaxy-a55-5g-8gb-256gb-a7la-3ard'), 'en')
        self.assertEqual(detect('شو رأيك بهالسعر؟ https://shop.example/iphone-17-pro-max-256gb'), 'ar')


class CarryTests(unittest.TestCase):
    """The language of a conversation after each message."""

    def test_a_short_unclear_reply_keeps_the_language(self):
        for reply in ('eh', 'el tene', 'khalliha 600$', 'tayeb', 'sure'):
            self.assertEqual(carry_language('arabizi', reply), 'arabizi', reply)
        self.assertEqual(carry_language('ar', 'ok 800$'), 'ar')

    def test_a_clear_message_switches_it(self):
        self.assertEqual(carry_language('arabizi', 'ما بدي مستعمل'), 'ar')
        self.assertEqual(carry_language('en', 'la2 l tene t2il, baddi shi akhaf'), 'arabizi')
        self.assertEqual(carry_language('arabizi', 'show me the cheaper one please'), 'en')
        self.assertEqual(carry_language(None, 'baddi laptop'), 'arabizi')

    def test_a_first_arabic_message_naming_a_latin_model_is_arabic(self):
        self.assertEqual(carry_language(None, 'بدي iPhone 15 Pro'), 'ar')


if __name__ == '__main__':
    unittest.main()
