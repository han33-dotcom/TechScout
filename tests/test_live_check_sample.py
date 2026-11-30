"""The #384 live-check draw and its fixed statistics, on synthetic #289-shaped records (gamma.example
shops, made-up offers). Offline; the real records are never read."""
import contextlib
import csv
import gzip
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('live_check_sample', ROOT / 'eval' / 'live_check_sample.py')
lc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lc)


def offer(rid, n, tier, shop='gamma'):
    return dict(tier=tier, shop=f'{shop.title()} Store', shop_id=shop, title=f'Scout {rid} item {n}',
                variant='128GB', url=f'https://{shop}.example/{rid}/{n}', price='799.00', currency='USD',
                in_stock=True, condition='new', identity='exact')


def line(design, rid, offers, set_='holdout-10'):
    record = dict(run_id=f'r-{design}-{rid}', request=dict(id=rid, text='synthetic'), status='offers',
                  offers=offers, observations=[],
                  catalog=dict(at='2026-11-30T15:00:00+00:00',
                               shops=dict(gamma=dict(age_hours=10.0, search='catalog'),
                                          delta=dict(age_hours=None, search='live'))))
    return dict(model='sol62', arm=design, id=rid, set=set_, record=record)


def records(best_per_design=(12, 12), alts=2):
    lines = []
    for design, n_best in zip(lc.DESIGNS, best_per_design):
        for i in range(1, 21):
            rid = f'H{i:02d}'
            offers = []
            if i <= n_best:
                offers.append(offer(rid, 0, 'best'))
                offers += [offer(rid, k, 'alternative', 'delta') for k in range(1, alts + 1)]
                offers.append(offer(rid, 9, 'rejected'))
                offers.append(offer(rid, 0, 'best'))          # duplicate URL in one answer counts once
            lines.append(line(design, rid, offers))
        lines.append(line(design, 'E01', [offer('E01', 0, 'best')], 'eval-20'))   # eval-20: not sampled
    lines.append(line('B', 'H01', [offer('H01', 0, 'best')]))                     # other design: not sampled
    return lines


def write_gz(path, lines):
    with gzip.open(path, 'wt', encoding='utf-8') as fh:
        for item in lines:
            fh.write(json.dumps(item) + '\n')


class DrawTest(unittest.TestCase):
    def test_frame_keeps_shown_holdout_offers_of_a_and_c(self):
        items = lc.frame(records())
        self.assertEqual(len(items), 2 * 12 * 3)
        self.assertTrue(all(i['request_id'].startswith('H') and i['design'] in 'AC' for i in items))
        self.assertEqual({i['tier'] for i in items}, {'best', 'alternative'})

    def test_draw_takes_every_best_then_fills_with_alternatives(self):
        sample = lc.draw(lc.frame(records()))
        self.assertEqual(len(sample), 40)
        for design in lc.DESIGNS:
            mine = [s for s in sample if s['design'] == design]
            self.assertEqual(len(mine), 20)
            self.assertEqual(sum(s['tier'] == 'best' for s in mine), 12)
        self.assertEqual(sorted(s['check_id'] for s in sample), [f'L{n:02d}' for n in range(1, 41)])

    def test_draw_is_reproducible_from_the_seed(self):
        a = [(s['check_id'], s['url']) for s in lc.draw(lc.frame(records()))]
        b = [(s['check_id'], s['url']) for s in lc.draw(lc.frame(records()))]
        c = [(s['check_id'], s['url']) for s in lc.draw(lc.frame(records()), seed=1)]
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_fewer_than_twenty_shown_takes_all(self):
        sample = lc.draw(lc.frame(records(best_per_design=(5, 25), alts=1)))
        self.assertEqual(sum(s['design'] == 'A' for s in sample), 10)
        c = [s for s in sample if s['design'] == 'C']
        self.assertEqual(len(c), 20)
        self.assertTrue(all(s['tier'] == 'best' for s in c))   # 20 best available: alternatives not needed

    def test_evidence_time(self):
        rec = line('A', 'H01', [])['record']
        self.assertEqual(lc.evidence_read_at(rec, 'gamma'), '2026-11-30T05:00:00Z')   # snapshot 10 h old
        self.assertEqual(lc.evidence_read_at(rec, 'delta'), '2026-11-30T15:00:00Z')   # searched live
        rec['observations'] = [dict(url='https://gamma.example/H01/0', observed_at='2026-11-30T15:00:40+00:00')]
        self.assertEqual(lc.evidence_read_at(rec, 'gamma', 'https://gamma.example/H01/0'), '2026-11-30T15:00:40Z')
        self.assertIsNone(lc.evidence_read_at(dict(), 'gamma'))


class WriteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.records = self.dir / 'sol62.jsonl.gz'
        write_gz(self.records, records())

    def tearDown(self):
        self.tmp.cleanup()

    def test_checklist_has_no_claims_or_grades(self):
        out = self.dir / 'live-check'
        manifest = lc.write_sample(self.records, out)
        with (out / 'checklist.csv').open(encoding='utf-8') as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 40)
        self.assertEqual(tuple(rows[0]), lc.CHECK_COLUMNS)
        filled = {k for r in rows for k, v in r.items() if v}
        self.assertEqual(filled, {'check_id', 'design', 'request_id', 'url'})
        claims = json.loads((out / 'claims.json').read_text(encoding='utf-8'))
        self.assertEqual([c['check_id'] for c in claims], [r['check_id'] for r in rows])
        self.assertNotIn('verdict', json.dumps(claims))
        self.assertEqual(manifest['seed'], 384)
        self.assertEqual(manifest['frame'], {'A': {'best': 12, 'alternative': 24}, 'C': {'best': 12, 'alternative': 24}})

    def test_never_redrawn(self):
        out = self.dir / 'live-check'
        lc.write_sample(self.records, out)
        with self.assertRaises(FileExistsError):
            lc.write_sample(self.records, out)

    def test_refuses_without_records(self):
        code = lc.main(['draw', '--records', str(self.dir / 'missing.jsonl.gz'), '--out', str(self.dir / 'x')])
        self.assertEqual(code, 2)
        self.assertFalse((self.dir / 'x').exists())

    def test_draws_without_any_manual_baseline(self):
        # Amendment 1 (#384): #382 was closed before any search, so the draw no longer waits for it.
        out = self.dir / 'lc'
        with contextlib.redirect_stdout(io.StringIO()):
            code = lc.main(['draw', '--records', str(self.records), '--out', str(out)])
        self.assertEqual(code, 0)
        self.assertTrue((out / 'checklist.csv').exists())
        self.assertFalse(hasattr(lc, 'manual_done'))
        self.assertNotIn('eval-289/manual', (ROOT / 'eval' / 'live_check_sample.py').read_text(encoding='utf-8'))


class RulesTest(unittest.TestCase):
    def test_price_drift_needs_evidence_of_a_change(self):
        self.assertEqual(lc.price_outcome('799.00', '799', False), 'match')
        self.assertEqual(lc.price_outcome('799.00', '829', True), 'drift')
        self.assertEqual(lc.price_outcome('799.00', '829', False), 'wrong price')
        self.assertEqual(lc.price_outcome('799.00', None, False), 'wrong price')

    def test_one_outcome_per_offer(self):
        base = dict(page_gone=False, wrong_variant=False, price='match', wrong_stock=False, wrong_condition=False)
        self.assertEqual(lc.primary_outcome(**base), 'correct')
        self.assertEqual(lc.primary_outcome(**dict(base, price='drift')), 'correct')
        self.assertEqual(lc.primary_outcome(**dict(base, price='wrong price', wrong_stock=True)), 'wrong price')
        self.assertEqual(lc.primary_outcome(**dict(base, page_gone=True, wrong_variant=True)), 'page gone')
        self.assertEqual(lc.primary_outcome(**dict(base, wrong_condition=True)), 'wrong condition')


class StatsTest(unittest.TestCase):
    def test_wilson_matches_the_acceptance_table(self):
        # docs/grading/acceptance-threshold.md: 13/20 -> 0.433, 0/20 upper -> 0.161
        self.assertAlmostEqual(lc.wilson(13, 20)[0], 0.433, places=3)
        self.assertAlmostEqual(lc.wilson(0, 20)[1], 0.161, places=3)
        self.assertEqual(lc.wilson(0, 0), (0.0, 1.0))

    def test_mcnemar_exact(self):
        self.assertEqual(lc.mcnemar_exact(0, 0), 1.0)
        self.assertAlmostEqual(lc.mcnemar_exact(6, 0), 0.03125)
        self.assertAlmostEqual(lc.mcnemar_exact(5, 1), 0.21875)
        self.assertEqual(lc.mcnemar_exact(3, 3), 1.0)

    def test_paired_bootstrap(self):
        design = [True] * 14 + [False] * 6
        baseline = [True] * 8 + [False] * 12
        point, low, high = lc.paired_bootstrap(design, baseline, reps=2000)
        self.assertAlmostEqual(point, 0.30)
        self.assertLess(low, point)
        self.assertGreater(high, point)
        self.assertEqual(lc.paired_bootstrap(design, baseline, reps=2000),
                         lc.paired_bootstrap(design, baseline, reps=2000))


if __name__ == '__main__':
    unittest.main()
