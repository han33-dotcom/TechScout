"""#288: design C's reply says what was not found and quotes real prices above an impossible budget.
Offline, synthetic cards only."""
from decimal import Decimal
from types import SimpleNamespace
import unittest

from app.scout.pipeline import REVIEW_PROMPT, listed_message, over_budget
from app.scout.verify import CheckedOffer


def card(tier, price, *, shop='Alpha Shop', title='LG 27UL500 27-inch 4K Monitor', complete=False, downgrades=()):
    return CheckedOffer(tier=tier, shop=shop, shop_id=shop.split()[0].lower(), title=title, variant='',
                        url=f'https://{shop.split()[0].lower()}.example/p', price=Decimal(price), currency='USD',
                        in_stock=True, condition='new', identity='near', identity_reason='', complete=complete,
                        downgrades=list(downgrades))


def plan(kind='exact', status='search'):
    return SimpleNamespace(kind=kind, status=status, explanation='')


OVER = 'over the stated maximum of USD 150.00'


class ExactNotFoundTests(unittest.TestCase):
    def test_an_exact_request_with_only_alternatives_says_so_first(self):
        text = listed_message(plan(), [card('alternative', '120.00')], 10)
        lines = text.splitlines()
        self.assertEqual(lines[0], "I couldn't confirm the exact product you asked for at the shops checked.")
        self.assertEqual(lines[1], 'Close alternatives:')

    def test_a_found_exact_product_or_a_needs_request_gets_no_such_line(self):
        found = listed_message(plan(), [card('best', '99.00', complete=True)], 10)
        needs = listed_message(plan(kind='needs'), [card('alternative', '120.00')], 10)
        for text in (found, needs):
            self.assertNotIn("couldn't confirm the exact product", text)


class OverBudgetTests(unittest.TestCase):
    def test_real_prices_above_an_impossible_budget_are_quoted_cheapest_first(self):
        cards = [card('rejected', '1400.00', shop='Gamma Shop', downgrades=[OVER]),
                 card('rejected', '925.00', shop='Beta Shop', downgrades=[OVER]),
                 card('rejected', '1075.00', shop='Delta Shop', downgrades=[OVER, 'does not meet: 32-inch class'])]
        self.assertEqual([c.shop for c in over_budget(cards)], ['Beta Shop', 'Gamma Shop'])
        text = listed_message(plan(kind='needs'), cards, 10)
        self.assertIn('Nothing fits your maximum', text)
        self.assertLess(text.index('Beta Shop'), text.index('Gamma Shop'))
        self.assertNotIn('Delta Shop', text)   # refused for another reason too: not the product asked for
        self.assertNotIn('Confirmed offers', text)

    def test_no_over_budget_line_when_something_fits(self):
        cards = [card('best', '140.00', complete=True), card('rejected', '925.00', shop='Beta Shop', downgrades=[OVER])]
        self.assertNotIn('Nothing fits your maximum', listed_message(plan(kind='needs'), cards, 10))

    def test_the_reviewer_is_told_the_new_rules(self):
        flat = ' '.join(REVIEW_PROMPT.split())
        self.assertIn('When no card is the exact product the buyer asked for, say so in the first sentence', flat)
        self.assertIn('including over_budget cards', flat)
        self.assertIn('Never suggest used, refurbished or open-box items unless the buyer said they accept them', flat)


if __name__ == '__main__':
    unittest.main()
