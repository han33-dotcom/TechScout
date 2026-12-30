"""The accept-or-review rule of docs/evaluation/pass-threshold.md (#381): ``classify`` in eval/apply_381_384.py, which reads a
published run result of the holdout evaluation. Offline: made-up results only."""
import unittest

from eval.apply_381_384 import ACCEPT, REVIEW, classify


def offer(shop='alpha', **changes):
    return dict(dict(shop_id=shop, tier='best', complete=True, identity='exact', in_stock=True, price='829.00',
                     currency='USD', condition='new', gaps=[],
                     seller_basis=f'{shop}: Lebanese shop in the reviewed directory'), **changes)


def result(*offers, **changes):
    return dict(dict(status='offers', fallback=False, warnings=[], offers=list(offers)), **changes)


class RuleTests(unittest.TestCase):
    def test_accept_two_reviewed_shops_exact_new_in_stock(self):
        self.assertEqual(classify(result(offer(), offer('beta'))), (ACCEPT, []))

    def test_review_when_the_first_offer_has_any_doubt(self):
        for changes, reason in ((dict(tier='alternative'), 'first offer tier is alternative'),
                                (dict(complete=False), 'not fully checked'),
                                (dict(identity='near'), 'identity is near'),
                                (dict(in_stock=None), 'stock not confirmed'), (dict(in_stock=False), 'out of stock'),
                                (dict(price=None), 'no USD price'), (dict(currency='LBP'), 'no USD price'),
                                (dict(condition='unknown'), 'condition not stated'),
                                (dict(condition='used'), 'condition is used'),
                                (dict(gaps=['price far below the others']), 'gaps: price far below the others'),
                                (dict(seller_basis='seller outside the directory'), 'seller not in the reviewed directory')):
            with self.subTest(changes):
                verdict, reasons = classify(result(offer(**changes), offer('beta'), offer('delta')))
                self.assertEqual((verdict, reasons), (REVIEW, [reason]))

    def test_review_when_only_one_shop_matched(self):
        self.assertEqual(classify(result(offer(), offer())), (REVIEW, ['only one shop matched']))

    def test_review_for_what_is_wrong_with_the_run(self):
        for changes, reason in ((dict(warnings=['The model summary mentioned amounts that were not verified: USD 700']),
                                 'summary amounts not verified'),
                                (dict(status='clarify'), 'status is clarify'), (dict(status='no_match'), 'status is no_match'),
                                (dict(fallback=True), 'fallback answer')):
            with self.subTest(changes):
                self.assertEqual(classify(result(offer(), offer('beta'), **changes)), (REVIEW, [reason]))
        self.assertEqual(classify(result()), (REVIEW, ['no offer']))


if __name__ == '__main__':
    unittest.main()
