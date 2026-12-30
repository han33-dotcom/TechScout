"""#381 part 2 and the #384 task-level comparison, recomputed offline from the committed #289 files.

Reads only committed run records, grades and live-check outcomes; no model, no retailer. The committed
results.json must equal a fresh computation, and the headline verdicts are pinned so a change to the
inputs or to the pre-registered rules shows up here.
"""
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location('apply_381_384', ROOT / 'eval' / 'apply_381_384.py')
ap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ap)
OUT = ROOT / 'results' / '2-first-engine-test' / 'data' / 'extra-checks' / 'pass-threshold'


class Apply381384Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = json.loads(json.dumps(ap.compute()))

    def test_committed_results_match_a_fresh_computation(self):
        saved = json.loads((OUT / 'results.json').read_text(encoding='utf-8'))
        self.assertEqual(saved, self.r)
        self.assertEqual((OUT / 'results.md').read_text(encoding='utf-8'), ap.markdown(self.r))

    def test_threshold_verdicts(self):
        th = self.r['threshold']
        self.assertEqual(th['A']['misleading'], ['H03'])
        self.assertEqual(th['C']['misleading'], ['H14', 'H20'])
        self.assertEqual([th['A'][t] for t in ('T1', 'T2', 'T3', 'T4')], [False, True, True, True])
        self.assertEqual([th['C'][t] for t in ('T1', 'T2', 'T3', 'T4')], [False, True, True, False])
        self.assertFalse(th['A']['meets'])
        self.assertFalse(th['C']['meets'])
        self.assertEqual((th['A']['passes'], th['C']['passes']), (17, 15))
        self.assertEqual(th['A']['wilson'][0], 0.64)
        self.assertEqual(th['C']['wilson'][0], 0.531)

    def test_best_baseline_is_a_tie_and_t2_uses_the_higher_rate(self):
        base = self.r['best_baseline']
        self.assertEqual(base['tied'], ['onesouq-search', 'onesouq-ask-ai'])
        self.assertAlmostEqual(base['rate'], 3 / 18)

    def test_accept_and_review_counts(self):
        ar = self.r['accept_review']
        self.assertEqual((ar['A']['accept'], ar['A']['review']), (6, 14))
        self.assertEqual((ar['C']['accept'], ar['C']['review']), (8, 12))
        self.assertEqual(ar['A']['accept_fail_or_misleading'], [])
        self.assertEqual(ar['C']['accept_fail_or_misleading'], ['H20'])

    def test_live_check_of_accept_answers(self):
        live = self.r['live_wrong_accept']
        self.assertEqual(live['pooled']['first_offers_checked'], 1)
        self.assertEqual(live['pooled']['wrong'], 0)
        self.assertEqual((live['pooled']['any_best_offer_wrong'], live['pooled']['any_best_offer_checked']), (1, 21))
        self.assertEqual(live['A']['other_wrong'], ['L01'])
        self.assertEqual(live['C']['not_checked'], ['L06'])

    def test_task_level_counts_over_twenty_attempted(self):
        t = self.r['task_level']['holdout20']
        self.assertEqual({k: v['PASS'] for k, v in t.items()},
                         {'A': 17, 'C': 15, 'rules-baseline': 0, 'onesouq-search': 3, 'onesouq-ask-ai': 3,
                          'chatgpt-search': 2, 'claude-web-search': 2})
        self.assertTrue(all(v['attempted'] == 20 for v in t.values()))
        self.assertEqual(t['onesouq-ask-ai']['graded'], 18)
        self.assertEqual(t['onesouq-ask-ai']['not_captured'], ['H19', 'H20'])

    def test_paired_claim_holds_against_every_tied_baseline(self):
        by = {p['baseline']: p for p in self.r['paired']}
        self.assertEqual((by['onesouq-search']['b'], by['onesouq-search']['c']), (15, 1))
        self.assertEqual((by['onesouq-ask-ai']['b'], by['onesouq-ask-ai']['c']), (14, 0))
        for p in by.values():
            self.assertLess(p['mcnemar_p'], 0.05)
            self.assertGreater(p['bootstrap']['lo'], 0)
            self.assertTrue(p['supported'])
        self.assertTrue(self.r['claim_supported'])


if __name__ == '__main__':
    unittest.main()
