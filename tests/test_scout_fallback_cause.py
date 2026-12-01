"""The fallback answer names why the model gave no answer (#429).

When no model call gives a final answer, the buyer is told the real cause, in their language: the time ran out,
TechScout's spending limit was reached (the ledger refused a call), the model's replies could not be used, or the
model service failed. The run record's warning says the same and describes what the answer lists. Scripted
provider and synthetic shops from test_scout; no network, model or retailer.
"""
from __future__ import annotations

import unittest

from app.scout.agent import (FALLBACK_WARNING, RunConfig, ScoutAgent, fallback_cause, fallback_final, fallback_text,
                             fallback_warning)
from app.scout.catalog import ShopSearch
from app.scout.evidence import Evidence
from app.scout.language import t

from tests.test_scout import ALPHA, BETA, GAMMA, REQ, ScriptedProvider, step, web
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real var/scout-catalog

SEARCH = step('search', [dict(tool='search', query='sony wh-ch520', shop_ids=['alpha'])])
CAUSES = ('time', 'budget', 'replies', 'service')
SHAPES = ('related', 'leads', 'none')


def calls(*statuses):
    return [dict(status=s) for s in statuses]


class CauseTests(unittest.TestCase):
    def test_the_statuses_of_the_calls_decide_the_cause(self):
        cases = {
            ('completed', 'budget_denied', 'budget_denied'): 'budget',
            ('timeout', 'budget_denied'): 'budget',                        # a refusal is named even after a timeout
            ('invalid_output',) * 4: 'replies',
            ('completed', 'malformed_response', 'refused'): 'replies',
            ('completed', 'timeout', 'timeout'): 'time',
            ('invalid_output', 'timeout'): 'time',
            ('completed', 'cancelled'): 'time',
            ('completed', 'completed'): 'time',                             # turns or time ran out, no final answer
            (): 'time',                                                     # no time left to start a call
            ('insufficient_credits', 'insufficient_credits'): 'service',
            ('provider_unavailable', 'invalid_output'): 'service',
            ('rate_limited',): 'service',
        }
        for statuses, cause in cases.items():
            self.assertEqual(fallback_cause(calls(*statuses)), cause, statuses)

    def test_every_cause_and_shape_has_its_text_in_all_three_languages(self):
        for cause in CAUSES:
            for shape in SHAPES:
                texts = {lang: fallback_text(shape, cause, lang, names='Alpha Shop: Sony WH-CH520')
                         for lang in ('en', 'ar', 'arabizi')}
                self.assertEqual(len(set(texts.values())), 3, (cause, shape))
                if shape == 'leads':
                    self.assertTrue(all('Alpha Shop: Sony WH-CH520' in v for v in texts.values()))
                self.assertEqual('in time' in texts['en'], cause == 'time', (cause, shape))

    def test_the_time_wording_is_unchanged(self):
        for shape in SHAPES:
            self.assertEqual(fallback_text(shape, 'time', 'ar', names='x'), t(f'fallback_{shape}', 'ar', names='x'))

    def test_leads_are_named_after_the_cause(self):
        leads = [dict(shop='Alpha Shop', title='Sony WH-CH520', url='https://alpha.example/products/sony-ch520')]
        final = fallback_final(dict(REQ), Evidence(), leads, cause='budget')
        self.assertEqual(final.message, t('fallback_budget') + ' ' + t('fallback_rest_leads', names='Alpha Shop: Sony WH-CH520'))
        self.assertEqual((final.status, final.offers), ('no_match', []))

    def test_the_cause_is_in_the_buyers_language(self):
        arabic = fallback_final(dict(text='بدي سماعة جديدة للركض'), Evidence(), cause='replies')
        self.assertEqual(arabic.message, t('fallback_replies', 'ar') + ' ' + t('fallback_rest_none', 'ar'))
        arabizi = fallback_final(dict(text='baddi sam3a jdide, shu a7san wa7de?'), Evidence(), cause='budget')
        self.assertEqual(arabizi.message, t('fallback_budget', 'arabizi') + ' ' + t('fallback_rest_none', 'arabizi'))

    def test_the_warning_names_the_cause_and_what_is_listed(self):
        self.assertEqual(fallback_warning('replies', 'none'),
                         'The model did not finish: its replies could not be used; the answer has no listing to show.')
        self.assertEqual(fallback_warning('time', 'related'),
                         'The model did not finish in time; the answer lists related listings read in this run.')
        self.assertEqual(fallback_warning('service', 'leads', calls('completed', 'rate_limited', 'provider_unavailable')),
                         'The model did not finish: the model service failed (provider_unavailable, rate_limited); '
                         'the answer lists search leads that were not checked.')
        self.assertTrue(all(w.startswith('The model did not finish') for w in FALLBACK_WARNING.values()))


class AgentFallbackTests(unittest.TestCase):
    """The whole loop, with the scripted provider returning the failing status on each call."""

    def run_agent(self, steps):
        w = web()
        agent = ScoutAgent(ScriptedProvider(steps), web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]),
                           config=RunConfig(max_turns=5))
        return agent.run(dict(REQ))

    def test_replies_that_are_not_json_and_nothing_read(self):
        result = self.run_agent(['invalid_output'] * 6)
        self.assertEqual({c['status'] for c in result.model_calls}, {'invalid_output'})
        self.assertTrue(result.fallback)
        self.assertEqual(result.message.split('\n')[0], t('fallback_replies') + ' ' + t('fallback_rest_none'))
        self.assertNotIn('in time', result.message)
        self.assertEqual(result.warnings, ['The model did not finish: its replies could not be used; '
                                           'the answer has no listing to show.'])

    def test_a_ledger_refusal_after_products_were_read(self):
        result = self.run_agent([SEARCH, 'budget_denied', 'budget_denied'])
        self.assertEqual([c['status'] for c in result.model_calls], ['completed', 'budget_denied', 'budget_denied'])
        self.assertTrue(result.fallback and result.offers)
        self.assertTrue(result.message.startswith(t('fallback_budget') + ' ' + t('fallback_rest_related')))
        self.assertNotIn('in time', result.message)
        self.assertEqual(result.warnings[0], 'The model did not finish: the ledger refused a model call (spending '
                                             'limit reached); the answer lists related listings read in this run.')

    def test_timeouts_after_products_were_read(self):
        result = self.run_agent([SEARCH] + ['timeout'] * 6)
        self.assertTrue(result.fallback and result.offers)
        self.assertTrue(result.message.startswith(t('fallback_related')))
        self.assertEqual(result.warnings[0],
                         'The model did not finish in time; the answer lists related listings read in this run.')

    def test_a_model_service_failure_with_nothing_read(self):
        result = self.run_agent(['insufficient_credits'] * 6)
        self.assertTrue(result.fallback)
        self.assertEqual(result.message.split('\n')[0], t('fallback_service') + ' ' + t('fallback_rest_none'))
        self.assertEqual(result.warnings, ['The model did not finish: the model service failed (insufficient_credits); '
                                           'the answer has no listing to show.'])


if __name__ == '__main__':
    unittest.main()
