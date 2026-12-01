"""End to end with a scripted model (#476): "sealed", connectivity and feature claims in the summary that the
run's evidence does not support never reach the buyer, in design A (ScoutAgent) and design C (ScoutPipeline).

The listing is the synthetic Alpha Shop Sony WH-CH520 from tests.test_scout: black, "Brand New", in stock,
USD 42.00, described only as "Wireless on-ear". It says nothing about a seal, a microphone, noise
cancelling, Wi-Fi or 5G. Offline: synthetic shops, scripted models, no network.
"""
import unittest

from app.scout.agent import CLAIMS_WARNING, RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch

from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401  (no real catalogue cache)
from tests.test_scout import ALPHA, BETA, GAMMA, REQ, ScriptedProvider, claim, step, web
from tests.test_scout_pipeline import RoleProvider, TeamTests, judge, pipeline

UNSUPPORTED = [
    'Alpha Shop has the black pair brand new and sealed at USD 42.00.',
    'Alpha Shop has the black pair at USD 42.00, factory sealed and in stock.',
    'Alpha Shop has the black pair at USD 42.00, with a built-in microphone for calls.',
    'Alpha Shop has the black pair at USD 42.00 with active noise cancellation.',
    'Alpha Shop has the black pair at USD 42.00; it is the 5G version.',
    'Alpha Shop has the black pair at USD 42.00, the Wi-Fi version.',
    'Alpha Shop عندو السماعة السوداء بـ 42.00 دولار، جديدة ومختومة.',
    'Alpha Shop عندو السماعة السوداء بـ 42.00 دولار مع مايك.',
]
# Supported by the checked card, or not a claim: kept as the model wrote it.
KEPT = [
    'Alpha Shop has the black pair brand new and in stock at USD 42.00.',
    "Alpha Shop has the black pair in stock at USD 42.00; the listing doesn't say whether it has a microphone.",
    'Alpha Shop has the black pair in stock at USD 42.00, sold without ANC.',
]


class DesignASummaryTests(unittest.TestCase):
    """Design A: the model's final.message is replaced by the deterministic summary when a claim fails."""

    def run_with(self, message):
        fin = dict(status='offers', request_kind='exact', message=message, offers=[claim('P1')],
                   question=None, budget_max_usd=None)
        w = web()
        agent = ScoutAgent(ScriptedProvider([step('open', [dict(tool='open',
                                                                 url='https://alpha.example/products/sony-ch520')]),
                                             step('done', final_=fin)]),
                           web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=5))
        return agent.run(dict(REQ))

    def test_unsupported_sealed_connectivity_and_feature_claims_fall_back(self):
        for message in UNSUPPORTED:
            with self.subTest(message):
                result = self.run_with(message)
                self.assertNotIn(message, result.message)
                self.assertTrue(any(w.startswith(CLAIMS_WARNING) for w in result.warnings), result.warnings)
                self.assertIn('42.00', result.message)   # the checked card is still shown

    def test_supported_claims_and_denials_are_kept(self):
        for message in KEPT:
            with self.subTest(message):
                result = self.run_with(message)
                self.assertTrue(result.message.startswith(message), result.message)
                self.assertFalse(any(w.startswith(CLAIMS_WARNING) for w in result.warnings), result.warnings)


class DesignCSummaryTests(unittest.TestCase):
    """Design C: the orchestrator's words are dropped and only the checked cards are shown."""

    def run_with(self, message):
        provider = RoleProvider(OrchPlan=TeamTests.ORCH, Queries=dict(queries=['sony wh-ch520']),
                                Picks=dict(indexes=[0, 1, 7]), Judgements=judge,
                                Review=dict(action='finish', search_brief='', message=message))
        return pipeline(provider, orchestrator='llm').run(dict(REQ))

    def test_unsupported_sealed_connectivity_and_feature_claims_are_dropped(self):
        for message in UNSUPPORTED:
            with self.subTest(message):
                result = self.run_with(message)
                self.assertNotIn(message, result.message)
                self.assertTrue(any(w.startswith(CLAIMS_WARNING) for w in result.warnings), result.warnings)
                self.assertIn('42.00', result.message)

    def test_supported_claims_and_denials_are_kept(self):
        for message in KEPT:
            with self.subTest(message):
                result = self.run_with(message)
                self.assertTrue(result.message.startswith(message), result.message)


if __name__ == '__main__':
    unittest.main()
