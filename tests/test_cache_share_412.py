"""Offline tests for eval/cache_share_412.py (#412) with small synthetic run records and ledger rows."""
from decimal import Decimal
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from eval import cache_share_412 as cs

D = Decimal
RATES = dict(input='2.0000000', cached='0.1000000', cache_write='2.5000000', output='10.0000000', request='0')


def usage(i, o, usd):
    return dict(actual_usd=usd, reserved_usd='0.2900000', billing='known',
                tokens=dict(input_tokens=i, output_tokens=o, total_tokens=i + o))


def loop_call(turn, i, o, usd, attempt=1, status='completed'):
    return dict(turn=turn, attempt=attempt, status=status, ms=5000, usage=usage(i, o, usd), must_finish=False)


def ledger(i, o, usd, cached, written, created):
    return dict(created=created, ledger_status='completed', status='completed', billing='known',
                prompt_version='scout-5', actual_usd=usd, reserved_usd='0.2900000', pricing=RATES, latency_ms=4000,
                tokens=dict(input_tokens=i, output_tokens=o, total_tokens=i + o, cached_tokens=cached,
                            cache_write_tokens=written, reasoning_tokens=0))


def record(run_id, calls, *, arm='A', turns=None, seconds=40.0, status='offers'):
    return dict(run_id=run_id, request=dict(id=run_id.upper(), text='x'), status=status, model_calls=calls,
                turns=turns or [], seconds=seconds, spend=dict(settled_usd='0', uncertain_usd='0', ledger_job=run_id),
                prompt_version='scout-5', fallback=False, arm=arm)


# #289 E01, turn 1: 3 plain + 2557 read + 1237 written input tokens and 148 output tokens settled at USD 0.0048342.
E01 = (3797, 148, '0.0048342', 2557, 1237)


class MoneyTest(unittest.TestCase):
    def test_parts_reproduce_the_settled_cost_in_decimal(self):
        i, o, usd, c, w = E01
        m = cs.money(dict(input_tokens=i, output_tokens=o, cached_tokens=c, cache_write_tokens=w, pricing=RATES))
        self.assertEqual(m['estimate_usd'], D(usd))
        self.assertEqual(m['read_saving_usd'], D('0.0048583'))      # 2557 x (2.00 - 0.10) per million
        self.assertEqual(m['write_premium_usd'], D('0.0006185'))    # 1237 x (2.50 - 2.00) per million
        self.assertEqual(m['net_saving_usd'], D('0.0042398'))
        self.assertTrue(all(isinstance(v, Decimal) for v in m.values()))

    def test_an_unknown_count_gives_no_money_rather_than_zero(self):
        row = dict(input_tokens=100, output_tokens=10, cached_tokens=None, cache_write_tokens=0, pricing=RATES)
        self.assertIsNone(cs.money(row))
        self.assertIsNone(cs.share(0, 0))


class JoinTest(unittest.TestCase):
    def test_ledger_rows_are_matched_by_tokens_and_cost_not_by_order(self):
        rec = record('run-a', [loop_call(1, *E01[:3]), loop_call(2, 9000, 300, '0.0220000')])
        rows = [ledger(9000, 300, '0.0220000', 8900, 97, created=2.0),   # listed first, but it is the second call
                ledger(5000, 100, '0.0100000', 0, 4997, created=0.5),    # another call, not in the record
                ledger(*E01, created=1.0)]
        calls = cs.calls(dict(arm='A', id='R1', record=rec), rows)
        self.assertEqual([(c['cached_tokens'], c['cache_write_tokens']) for c in calls], [(2557, 1237), (8900, 97)])
        self.assertEqual([c['stage'] for c in calls], ['first call', 'later calls'])
        self.assertFalse(calls[1]['prefix_lost'])      # it read the previous prompt (3797 tokens) and more
        s = cs.summarize(calls)
        self.assertEqual((s['input_tokens'], s['cached_tokens']), (12797, 11457))
        self.assertEqual(s['cached_share'], D('0.895'))
        self.assertEqual(s['settled_usd'], D('0.0268342'))
        self.assertEqual(s['estimate_matches'], 1)      # the second call's synthetic cost is not at these rates

    def test_a_later_call_that_reads_only_the_system_block_lost_its_prefix(self):
        rec = record('run-b', [loop_call(1, *E01[:3]), loop_call(2, 9000, 300, '0.0220000')])
        rows = [ledger(*E01, created=1.0), ledger(9000, 300, '0.0220000', 2557, 6440, created=2.0)]
        calls = cs.calls(dict(arm='A', id='R1', record=rec), rows)
        self.assertIsNone(calls[0]['prefix_lost'])
        self.assertTrue(calls[1]['prefix_lost'])
        self.assertEqual(cs.summarize(calls)['prefix_lost'], 1)
        # Estimate only: reading the previous prompt less its 64-token tail would move 3797 - 64 - 2557 = 1176
        # tokens from cache-write (2.50) to cached (0.10) prices.
        self.assertEqual(cs.append_saving(calls[1]), D('0.0028224'))
        self.assertIsNone(cs.append_saving(calls[0]))
        self.assertEqual(cs.summarize(calls)['append_saving_estimate_usd'], D('0.0028224'))

    def test_append_estimate_is_not_applicable_apart_from_unknown(self):
        rec = record('run-f', [loop_call(1, *E01[:3])])
        first = cs.calls(dict(arm='A', id='R1', record=rec), [ledger(*E01, created=1.0)])   # fully known
        s = cs.summarize(first)
        self.assertEqual((s['append_saving_estimate_usd'], s['append_estimate_calls']), ('n/a', 0))
        self.assertEqual(s['calls_cache_unknown'], 0)
        sec = cs.section([dict(arm='A', id='R1', record=rec)], {'run-f': [ledger(*E01, created=1.0)]})
        row = next(line for line in cs.markdown('x', sec).splitlines() if line.startswith('| A | loop: first call'))
        self.assertTrue(row.endswith('| 0/0 | n/a |'))
        self.assertNotIn('unknown', row)
        c_call = dict(role='verifier', status='completed', ms=3000, at_s=1.0, attempt=1, usage=usage(2000, 200, '0.007'))
        c_rows = cs.calls(dict(arm='C', id='R2', record=record('run-g', [c_call], arm='C')), [])
        self.assertEqual(cs.summarize(c_rows)['append_saving_estimate_usd'], 'n/a')   # design C: never applies
        later = dict(turn=2, attempt=1, status='timeout', ms=25000, must_finish=False,
                     usage=dict(actual_usd=None, reserved_usd='0.2900000', billing='unknown', tokens=None))
        rows = cs.calls(dict(arm='A', id='R3', record=record('run-h', [loop_call(1, *E01[:3]), later])), [])
        s = cs.summarize(rows)
        self.assertIsNone(s['append_saving_estimate_usd'])          # it applies, but its inputs are unknown
        self.assertEqual((s['append_estimate_calls'], s['append_estimate_unknown']), (1, 1))
        self.assertEqual(cs.jsonable(dict(x=s['append_saving_estimate_usd'], y='n/a')), dict(x=None, y='n/a'))

    def test_unknown_usage_is_counted_apart_and_never_as_zero(self):
        timed_out = dict(turn=2, attempt=1, status='timeout', ms=25000, must_finish=True,
                         usage=dict(actual_usd=None, reserved_usd='0.2900000', billing='unknown', tokens=None))
        rec = record('run-c', [loop_call(1, *E01[:3]), timed_out, loop_call(2, 6000, 900, '0.0300000', attempt=2)])
        calls = cs.calls(dict(arm='A', id='R1', record=rec), [ledger(*E01, created=1.0)])   # no row for call 3
        s = cs.summarize(calls)
        self.assertEqual((s['calls'], s['calls_usage_unknown'], s['calls_cache_unknown']), (3, 1, 1))
        self.assertEqual(s['input_tokens'], 3797)            # only the call whose counts are all known
        self.assertEqual(s['uncertain_usd'], D('0.29'))
        self.assertEqual(s['settled_usd'], D('0.0348342'))   # both calls with known usage
        empty = cs.summarize(calls[1:2])                     # only the timed-out call: nothing is known
        for key in ('cached_share', 'input_tokens', 'cached_tokens', 'cache_write_tokens', 'settled_usd',
                    'input_usd', 'read_saving_usd', 'write_premium_usd', 'net_saving_usd',
                    'append_saving_estimate_usd'):
            self.assertIsNone(empty[key], key)
        self.assertEqual(empty['uncertain_usd'], D('0.29'))  # the reservation it keeps is known
        no_cache = cs.summarize(calls[2:])                   # usage known, cache counts not in the ledger
        self.assertEqual(no_cache['settled_usd'], D('0.03'))
        self.assertIsNone(no_cache['input_tokens'])
        self.assertIsNone(no_cache['net_saving_usd'])
        self.assertIn('| unknown | unknown |', cs.markdown('x', cs.section([dict(arm='A', id='R1', record=rec)], {})))

    def test_runs_with_nothing_known_drop_out_of_the_per_run_figures(self):
        known = record('run-k', [loop_call(1, *E01[:3])])
        missing = record('run-m', [loop_call(1, 30000, 500, '0.0700000')])     # its ledger job was not fetched
        timed_out = record('run-t', [dict(turn=1, attempt=1, status='timeout', ms=25000, must_finish=False,
                                          usage=dict(actual_usd=None, reserved_usd='0.2900000', billing='unknown',
                                                     tokens=None))])
        entries = [dict(arm='A', id=r['run_id'], record=r) for r in (known, missing, timed_out)]
        per_run = cs.section(entries, {'run-k': [ledger(*E01, created=1.0)]})['per_run']['A']
        self.assertEqual((per_run['net_saving_usd']['n'], per_run['cached_share']['n']), (1, 1))
        self.assertEqual(per_run['settled_usd']['n'], 2)                       # the timed-out run's cost is unknown
        self.assertEqual(per_run['settled_usd']['mean'], D('0.0374171'))       # (0.0048342 + 0.07) / 2

    def test_design_c_orchestrator_plan_and_review_are_told_apart(self):
        def c_call(role, i, o, usd):
            return dict(role=role, status='completed', ms=3000, at_s=1.0, attempt=1, usage=usage(i, o, usd))
        rec = record('run-d', [c_call('orchestrator', 808, 149, '0.0031060'), c_call('search_agent', 403, 39, '0.0011960'),
                               c_call('verifier', 2000, 200, '0.0070000'), c_call('orchestrator', 1500, 300, '0.0060000')],
                     arm='C')
        rows = [ledger(808, 149, '0.0031060', 0, 0, 1.0), ledger(1500, 300, '0.0060000', 0, 1497, 4.0)]
        calls = cs.calls(dict(arm='C', id='R1', record=rec), rows)
        self.assertEqual([c['stage'] for c in calls], ['plan', 'search_agent', 'verifier', 'review (writes the answer)'])
        sec = cs.section([dict(arm='C', id='R1', record=rec)], {'run-d': rows})
        self.assertIn('C | orchestrator: plan', sec['groups'])
        self.assertEqual(sec['groups']['C | orchestrator']['cached_share'], D('0'))
        self.assertEqual(sec['groups']['C | all roles']['calls_cache_unknown'], 2)
        self.assertNotIn('first_call_s', sec['runs'][0])


class RunsTest(unittest.TestCase):
    def test_timing_is_the_first_completed_call_and_the_final_answer(self):
        turns = [dict(turn=1, at_s=6.9), dict(turn=2, at_s=20.3), dict(turn=3, at_s=48.8, finished=True)]
        self.assertEqual(cs.timing(dict(turns=turns, seconds=49.0)),
                         dict(first_call_s=6.9, final_answer_s=48.8, run_s=49.0))
        self.assertEqual(cs.timing(dict(turns=turns[:2], seconds=90.0))['final_answer_s'], None)   # a fallback

    def test_before_and_after_sections_pair_by_request(self):
        before = record('b1', [loop_call(1, *E01[:3])], turns=[dict(turn=1, at_s=7.0, finished=True)])
        after = record('a1', [loop_call(1, *E01[:3])], turns=[dict(turn=1, at_s=6.0, finished=True)])
        for r in (before, after):
            r['request']['id'] = 'D01'
        ledger_rows = {'b1': [ledger(*E01, created=1.0)], 'a1': [ledger(*E01, created=2.0)]}
        b = cs.section([dict(arm='A', id='D01', record=before)], ledger_rows)
        a = cs.section([dict(arm='A', id='D01', record=after)], ledger_rows)
        (pair,) = cs.pairs(b, a)
        self.assertEqual((pair['before']['first_call_s'], pair['after']['first_call_s']), (7.0, 6.0))
        self.assertEqual(b['per_run']['A']['settled_usd']['mean'], D('0.0048342'))
        out = cs.jsonable(dict(x=D('0.0048342'), y=D('0E-7'), z=[D('3')]))
        self.assertEqual(out, dict(x='0.0048342', y='0', z=['3']))

    def test_records_load_from_a_gzip_file_and_from_a_report_folder(self):
        rec = record('run-e', [loop_call(1, *E01[:3])])
        with tempfile.TemporaryDirectory() as tmp:
            gz = Path(tmp) / 'runs.jsonl.gz'
            with gzip.open(gz, 'wt', encoding='utf-8') as fh:
                fh.write(json.dumps(dict(model='sol62', arm='A', id='E01', set='eval-20', record=rec)) + '\n')
            folder = Path(tmp) / 'after'
            folder.mkdir()
            (folder / 'D01.json').write_text(json.dumps(rec), encoding='utf-8')
            (folder / 'summary.json').write_text('[]', encoding='utf-8')
            self.assertEqual([e['id'] for e in cs.load_records(gz)], ['E01'])
            self.assertEqual([(e['arm'], e['id']) for e in cs.load_records(folder)], [('A', 'RUN-E')])

    def test_ledger_file_round_trips_and_its_gzip_is_byte_reproducible(self):
        data = {'run-b': [ledger(*E01, created=2.0)], 'run-a': [ledger(9000, 300, '0.0220000', 8900, 97, 1.0)]}
        with tempfile.TemporaryDirectory() as tmp:
            one, two = Path(tmp) / 'one.json.gz', Path(tmp) / 'two.json.gz'
            cs.write_ledger(one, data)
            cs.write_ledger(two, data)
            self.assertEqual(one.read_bytes(), two.read_bytes())
            self.assertEqual(cs.read_ledger(one), data)
            plain = Path(tmp) / 'ledger.json'
            cs.write_ledger(plain, data)
            self.assertEqual(cs.read_ledger(plain), data)

    def test_ledger_rows_keep_only_model_attempts_without_text(self):
        attempts = [dict(kind='source', created=1.0, status='completed'),
                    dict(kind='model', created=3.0, status='completed', provider_usage=dict(
                        status='completed', billing='known', tokens=dict(input_tokens=1), actual_usd='0.1',
                        pricing=RATES, prompt_version='scout-5', response_id='gen-1', system_fingerprint='fp')),
                    dict(kind='model', created=2.0, status='uncertain', provider_usage=dict(status='timeout'))]
        rows = cs.ledger_rows(attempts)
        self.assertEqual([r['created'] for r in rows], [2.0, 3.0])
        self.assertNotIn('response_id', rows[1])


if __name__ == '__main__':
    unittest.main()
