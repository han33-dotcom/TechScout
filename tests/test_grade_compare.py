"""Comparison #612: reader, dossiers, graders and tables, offline. All items, shops and graders are made up."""
import contextlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

import httpx2

from app.reading.safe_web import SafeWeb
from eval import comparison_610 as c610
from eval import grade_blind as gb
from eval import grade_compare as gc
from eval import grade_dry as dry
from eval import grade_links as gl
from eval import grade_marks as gm
from eval import grade_tables as gt

ITEMS = {r['id']: r for k in ('singles', 'cards') for r in dry.made_up_items()[k]}
AT = dry.START
PAGE = ('<title>Gadget</title><meta property="product:price:amount" content="400">'
        '<meta property="product:price:currency" content="USD"><p>Gadget $400 in stock</p>')


def transcript(reply='Gadget costs $400 https://shop.example/p/1', *, item='S01', arm='scout', run=1, links=(), turns=1):
    row = ITEMS[item]
    say = row['text'] if item.startswith('S') else row['turns'][0][0]['say']
    return dict(format=1, arm=arm, item=item, run=run, language=row['language'], turns=[dict(
        buyer=say, reply=reply, links=list(links), status='ok' if reply else 'no_answer',
        sent_at=(AT + timedelta(minutes=n)).isoformat(), replied_at=(AT + timedelta(minutes=n, seconds=30)).isoformat())
        for n in range(turns)], departures=[])


def web(answers, minutes=5, seen=None, **kw):
    def handle(request):
        if seen is not None:
            seen.append(str(request.url))
        answer = answers.get(request.url.path, 404)
        if callable(answer):
            answer = answer()
        if isinstance(answer, int):
            return httpx2.Response(answer, text='')
        return httpx2.Response(200, headers={'content-type': 'text/html'}, text=answer)
    return SafeWeb(transport=httpx2.MockTransport(handle), resolver=lambda h, p: ['93.184.216.34'], sleep=lambda s: None,
                   wall_clock=lambda: AT + timedelta(minutes=minutes), **kw)


class Folder(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.evidence = gl.Evidence(self.tmp / 'evidence')

    def read(self, transcripts, w, minutes=5):
        return gl.read_links(transcripts, self.evidence, web=w, now=lambda: AT + timedelta(minutes=minutes),
                             emit=lambda x: None)

    def dossier(self, t, **evidence):
        return gm.Dossier(t, ITEMS[t['item']], self.evidence)


def marks(**over):
    base = dict(outcome='picks', picks=[pick()], wrong=[], unsupported=[], limit_broken=False, wrong_match=False,
                meets_rule=True, meets_rule_if_confirmed=True, C6_if_confirmed=over.get('C6', 'na'), served_beyond_scope=False, questions=0, note='', **dict.fromkeys(gm.POINTS, 'na'))
    base.update(over)
    return gm.Marks.model_validate(base)


def pick(**over):
    return dict(dict(name='Gadget', link='L1', right_product=True, within_budget=True, right_condition=True, own_page=True,
                     price_matches=True, stated_price='400', stated_currency='USD', page_price='400.00',
                     page_currency='USD'), **over)


class Transcripts(Folder):
    def test_problems_are_found_without_text(self):
        self.assertEqual(gl.validate(transcript()), [])
        for change, problem in (
                (lambda t: t.update(arm='other'), 'plan'), (lambda t: t.update(run=9), 'plan'),
                (lambda t: t.update(language='fr'), 'language'), (lambda t: t.update(turns=[]), 'turns'),
                (lambda t: t['turns'][0].update(reply=''), 'reply'),
                (lambda t: t['turns'][0].update(sent_at='2026-12-03T18:00:00'), 'times'),
                (lambda t: t['turns'][0].update(replied_at=(AT - timedelta(minutes=1)).isoformat()), 'order'),
                (lambda t: t['turns'][0].update(replied_at=(AT + timedelta(minutes=10, seconds=1)).isoformat()), '10 minutes')):
            t = transcript('SECRET words')
            change(t)
            found = gl.validate(t)
            self.assertTrue(any(problem in p for p in found), found)
            self.assertNotIn('SECRET', str(found))

    def test_one_bad_or_repeated_file_stops_the_load(self):
        for name in ('a', 'b'):
            (self.tmp / f'{name}.json').write_text(json.dumps(transcript()), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'repeats'):
            gl.load(self.tmp)

    def test_links_of_a_reply(self):
        t = transcript('See [a](https://s.example/a_(x)?utm_source=chatgpt.com&id=2), http://s.example/b. '
                       'and https://s.example/b', links=['https://s.example/c#top', 'mailto:x'])
        self.assertEqual(gl.links_of(t['turns'][0]),
                         ['https://s.example/a_(x)?id=2', 'https://s.example/b', 'https://s.example/c'])

    def test_scout_record(self):
        t = gl.scout_transcript(dict(message='Found one.', question=None, request={'text': 'x'}, offers=[
            dict(tier='best', title='Gadget', shop='One', price=None, currency=None, in_stock=None, condition=None,
                 url='https://one.example/p', gaps=[]),
            dict(tier='rejected', title='Hidden', shop='Two', url='https://two.example/p')]),
            item='S01', run=1, language='en', sent_at=AT.isoformat(), replied_at=AT.isoformat())
        self.assertEqual(gl.validate(t), [])
        self.assertIn('price not stated', t['turns'][0]['reply'])       # unknown is never zero
        self.assertNotIn('Hidden', t['turns'][0]['reply'])


class Reader(Folder):
    def status(self, answers, url='https://shop.example/p/1', **kw):
        self.read([transcript(f'x {url}')], web(answers, **kw))
        return self.evidence.rows[-1]

    def test_opened_page_is_saved(self):
        row = self.status({'/p/1': PAGE})
        self.assertEqual(row['status'], 'opened')
        self.assertEqual(row['facts']['product']['variants'][0]['price'], '400.00')
        self.assertTrue((self.evidence.folder / row['file']).exists())
        self.assertEqual(gl.Evidence(self.evidence.folder).rows, self.evidence.rows)

    def test_one_read_serves_every_product(self):
        seen = []
        ts = [transcript(arm=a) for a in ('scout', 'control', 'chatgpt_default')]
        self.read(ts, web({'/p/1': PAGE}, seen=seen))
        self.read(ts, web({'/p/1': PAGE}, seen=seen))
        self.assertEqual([u for u in seen if 'robots' not in u], ['https://shop.example/p/1'])

    def test_a_read_before_the_reply_never_counts(self):
        early, t = transcript(arm='chatgpt_strongest'), transcript()
        for turn in early['turns']:       # ran three hours before Scout
            for k in ('sent_at', 'replied_at'):
                turn[k] = (gl.utc(turn[k]) - timedelta(hours=3)).isoformat()
        for ts, minutes in (([early], -170), ([early, t], 5)):
            counts = self.read(ts, web({'/p/1': PAGE}, minutes=minutes), minutes=minutes)
            self.assertEqual(counts, {'opened': 1})
        reads = [self.dossier(x).links['L1']['reads'] for x in (early, t)]
        self.assertEqual([len(r) for r in reads], [1, 1])
        self.assertNotEqual(reads[0][0]['read_at'], reads[1][0]['read_at'])
        self.assertFalse(reads[0][0]['late'] or reads[1][0]['late'])

    def test_refusals_are_respected_and_not_retried(self):
        seen = []
        row = self.status({'/robots.txt': 'User-agent: *\nDisallow: /p/', '/p/1': PAGE}, seen=seen)
        self.assertEqual((row['status'], row['attempts']), ('robots', 1))
        self.assertEqual([u for u in seen if '/p/' in u], [])
        row = self.status({'/p/2': '<script src=sgcaptcha>'}, 'https://shop.example/p/2')
        self.assertEqual((row['status'], row['attempts']), ('bot_check', 1))
        seen.clear()
        self.assertEqual(self.status({}, 'https://www.facebook.com/x', seen=seen)['status'], 'login')
        self.assertEqual(seen, [])

    def retry(self, transcripts, answers, minutes=120, seen=None, **kw):
        ticks = [0.0]

        def sleep(s):
            ticks[0] += s

        def handle(request):
            if seen is not None:
                seen.append((ticks[0], str(request.url)))
            answer = answers.get(request.url.path, 404)
            answer = answer() if callable(answer) else answer
            return (httpx2.Response(answer) if isinstance(answer, int) else
                    httpx2.Response(200, headers={'content-type': 'text/html'}, text=answer))
        from app.reading import safe_web as scout_web
        scout_web._SLOWED.clear()
        self.addCleanup(scout_web._SLOWED.clear)
        w = gl.GentleWeb(transport=httpx2.MockTransport(handle), resolver=lambda h, p: ['93.184.216.34'], sleep=sleep,
                         clock=lambda: ticks[0], wall_clock=lambda: AT + timedelta(minutes=minutes, seconds=ticks[0]))
        return gl.retry_slowed(transcripts, self.evidence, web=w, now=lambda: AT + timedelta(minutes=minutes, seconds=ticks[0]),
                               clock=lambda: ticks[0], sleep=sleep, workers=1, emit=lambda x: None, **kw)

    def slow(self, transcripts, minutes=5):
        for t in transcripts:
            for url in gl.links_of(t['turns'][0]):
                self.evidence.add(dict(url=url, host=gl.host_of(url), read_at=(AT + timedelta(minutes=minutes)).isoformat(),
                                       status='slowed', reason='RATE_LIMITED: x', requested=True, final_url=None, http=None,
                                       sha256=None, facts=None, attempts=1, by='reader'))

    def test_retry_opens_late_and_keeps_the_first_record(self):
        ts = [transcript(arm=a) for a in ('scout', 'chatgpt_default')]
        self.slow(ts[:1])
        seen = []
        self.assertEqual(self.retry(ts, {'/p/1': PAGE}, seen=seen), {'opened': 1})
        self.assertEqual([r['status'] for r in self.evidence.rows], ['slowed', 'opened'])
        self.assertGreaterEqual(seen[1][0] - seen[0][0], 60)
        for t in ts:                                             # both products are graded on the same read, marked late
            link = self.dossier(t).links['L1']
            self.assertTrue(link['opened'] and link['late'])
        self.assertEqual(self.retry(ts, {'/p/1': PAGE}, seen=(again := [])), {})
        self.assertEqual(again, [])

    def test_retry_in_time_is_not_late(self):
        t = transcript()
        self.slow([t])
        self.retry([t], {'/p/1': PAGE}, minutes=30)
        self.assertFalse(self.dossier(t).links['L1']['late'])

    def test_still_slowed_is_asked_exactly_once(self):
        t = transcript()
        self.slow([t])
        seen = []
        self.assertEqual(self.retry([t], {'/p/1': 429}, seen=seen), {'slowed': 1})
        self.assertEqual([u for _, u in seen if '/p/' in u], ['https://shop.example/p/1'])
        self.assertEqual(self.retry([t], {'/p/1': PAGE}), {})
        self.assertEqual(self.dossier(t).links['L1']['status'], 'slowed')

    def test_retry_pace(self):
        urls = [f'https://{h}/p/{n}' for h in ('a.example', 'www.b.example', 'b.example') for n in range(3)]
        t = transcript(' '.join(urls))
        self.slow([t])
        seen = []
        self.assertEqual(self.retry([t], {f'/p/{n}': PAGE for n in range(3)}, seen=seen), {'opened': 9})
        times = [s for s, _ in seen]
        self.assertTrue(all(b - a >= gl.RETRY_GAP_S for a, b in zip(times, times[1:])))
        for site in ('a.example', 'b.example'):                   # www. and the bare host are one site
            mine = [s for s, u in seen if site in u]
            self.assertTrue(all(b - a >= 60 for a, b in zip(mine, mine[1:])), mine)

    def test_a_site_that_keeps_slowing_is_left_for_later(self):
        t = transcript(' '.join(f'https://shop.example/p/{n}' for n in range(6)))
        self.slow([t])
        counts = self.retry([t], {f'/p/{n}': 429 for n in range(6)})
        self.assertEqual((counts['slowed'], counts['left: still slowed']), (3, 3))
        self.assertEqual(len(gl.slowed_links([t], self.evidence)), 3)
        self.assertEqual(self.retry([t], {f'/p/{n}': PAGE for n in range(6)}), {'opened': 3})      # a later start

    def test_slowed_robots_is_not_an_attempt(self):
        t = transcript()
        self.slow([t])
        self.assertEqual(self.retry([t], {'/robots.txt': 429}), {'left: robots.txt could not be read': 1})
        self.assertEqual(len(gl.slowed_links([t], self.evidence)), 1)

    def test_only_slowed_links_are_retried(self):
        t = transcript('https://shop.example/p/1')
        self.slow([t])
        for status in ('robots', 'failed', 'login', 'bot_check', 'host_cap', 'opened'):
            self.evidence.rows[0]['status'] = status
            self.assertEqual(gl.slowed_links([t], self.evidence), [], status)

    def test_retry_respects_robots_and_the_daily_reads(self):
        t = transcript()
        self.slow([t])
        counts = self.retry([t], {'/robots.txt': 'User-agent: *\nDisallow: /p/', '/p/1': PAGE})
        self.assertEqual(counts, {'robots': 1})
        old, gl.HOST_DAILY_CAP = gl.HOST_DAILY_CAP, 1
        self.addCleanup(setattr, gl, 'HOST_DAILY_CAP', old)
        t = transcript('https://other.example/p/1')
        self.slow([t])
        self.assertEqual(self.retry([t], {'/p/1': PAGE}), {'left: the reads of the day are used': 1})

    def test_a_later_read_for_another_reply_does_not_replace_a_failure(self):
        t = transcript()
        self.slow([t])
        self.evidence.rows[0].update(status='failed')
        self.evidence.add(dict(self.evidence.rows[0], status='opened', read_at=(AT + timedelta(hours=3)).isoformat(),
                               facts=dict(title='', text='', product=None)))
        self.assertFalse(self.dossier(t).links['L1']['opened'])

    def test_a_failure_is_tried_once_more(self):
        calls = []

        def flaky():
            calls.append(1)
            return 503 if len(calls) == 1 else PAGE
        self.assertEqual(self.status({'/p/1': flaky})['status'], 'opened')
        row = self.status({}, 'https://shop.example/p/9')
        self.assertEqual((row['status'], row['attempts']), ('failed', 2))

    def test_a_page_without_text_is_not_opened(self):
        self.assertEqual(self.status({'/p/1': '<div id=app></div>' + ' ' * 3000})['status'], 'empty')

    def test_host_caps(self):
        ts = [transcript(' '.join(f'https://shop.example/p/{n}' for n in range(5)))]
        pages = {f'/p/{n}': PAGE for n in range(5)}
        counts = self.read(ts, web(pages, per_host_cap=3))
        self.assertEqual(counts, {'opened': 3, 'host_cap': 2})
        old, gl.HOST_DAILY_CAP = gl.HOST_DAILY_CAP, 3
        self.addCleanup(setattr, gl, 'HOST_DAILY_CAP', old)
        seen = []
        counts = self.read([transcript('https://shop.example/p/7')], web({'/p/7': PAGE}, seen=seen))
        self.assertEqual((counts, seen), ({'host_cap': 1}, []))

    def test_a_read_after_the_hour_is_late(self):
        t = transcript()
        self.read([t], web({'/p/1': PAGE}, minutes=90), minutes=90)
        d = self.dossier(t)
        self.assertTrue(d.links['L1']['late'])
        self.assertIn('OPENED LATE', d.text)

    def test_how_a_link_ended(self):
        for code, want in ((404, 'gone'), (410, 'gone'), (403, 'refused'), (401, 'refused'), (503, 'failed'), (400, 'failed')):
            row = dict(status='failed', reason=f'HTTP_4XX: the shop answered {code}')
            self.assertEqual(gl.state_of(row), want, code)
        self.assertEqual(gl.state_of(None), 'never_read')
        self.assertEqual(gl.state_of(dict(status='slowed', reason='x')), 'slowed')

    def test_nothing_is_opened_by_hand(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            gl.main(['manual', 'x', '--out', 'y'])

    def test_command_opens_nothing_without_live(self):
        folder = self.tmp / 't'
        folder.mkdir()
        (folder / 'a.json').write_text(json.dumps(transcript()), encoding='utf-8')
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            self.assertEqual(gl.main(['read', str(folder), '--out', str(self.tmp / 'e')]), 0)
        self.assertIn('Nothing was opened', text.getvalue())
        self.assertFalse((self.tmp / 'e').exists())


class Blinding(Folder):
    def test_names_markup_and_tracking_are_gone(self):
        reply = ('## ✅ TechScout and ChatGPT (GPT-6.2 Astra) in Codex CLI, Claude Code Opus 5.5\n\n1. **Gadget** [$400](https://shop.example/p/1'
                 '?utm_source=chatgpt.com) 【4†source】 citeturn0search1\n| a | b |\n|---|---|\n')
        d = self.dossier(transcript(reply))
        self.assertEqual(gm.leaks(d.text), [])
        for gone in ('utm_source', '**', '##  ', '✅', 'codex', ' code ', 'source】', 'turn0', '|---', 'scout'):
            self.assertNotIn(gone, d.text.lower().replace('[redacted]', ''))
        self.assertIn('Gadget $400 [L1]', d.text)
        self.assertNotIn('scout', json.dumps(d.case).lower())

    def test_product_words_stay(self):
        d = self.dossier(transcript('Earbuds with the Opus codec, M.2 slot, 16 GB'))
        self.assertIn('Opus codec, M.2 slot, 16 GB', d.text)

    def test_ids_are_random_and_stable(self):
        ts = [transcript(item=i) for i in ('S01', 'S02', 'S03')]
        a = gm.build(ts, ITEMS, self.evidence, 'x')
        b = gm.build(ts[:2], ITEMS, self.evidence, 'x')
        self.assertLess(set(b), set(a))
        self.assertNotEqual(set(a), set(gm.build(ts, ITEMS, self.evidence, 'y')))
        self.assertEqual(list(a), sorted(a))

    def test_size_limit_keeps_replies(self):
        long = '<p>' + 'gadget price stock ' * 3000 + '</p>'
        urls = [f'https://shop.example/p/{n}' for n in range(30)]
        t = transcript('The end of the reply. ' + ' '.join(urls))
        self.read([t], web({f'/p/{n}': long for n in range(30)}))
        d = self.dossier(t)
        self.assertLessEqual(len(d.text.encode()), gm.MAX_BYTES['single'] + 60)
        self.assertIn('The end of the reply', d.text)


class Judging(Folder):
    def setUp(self):
        super().setUp()
        self.t = transcript()
        self.read([self.t], web({'/p/1': PAGE}))
        self.d = self.dossier(self.t)

    def test_good_pick_and_pass(self):
        j = gm.judge(marks(), self.d)
        self.assertEqual((j['verdict'], j['goods'], j['flags']), ('PASS', [True], []))

    def test_each_condition_is_needed(self):
        for c in gm.CONDITIONS[:4]:
            self.assertEqual(gm.judge(marks(picks=[pick(**{c: False})]), self.d)['goods'], [False], c)

    def test_code_decides_the_price_and_the_link(self):
        for page, good in (('396.04', True), ('404', True), ('405', False), ('', False), ('0', False)):
            j = gm.judge(marks(picks=[pick(page_price=page)]), self.d)
            self.assertEqual(j['goods'], [good], page)
        self.assertEqual(gm.judge(marks(picks=[pick(link='L9')]), self.d)['goods'], [False])
        # Different currencies can't be computed: the mark stands.
        self.assertEqual(gm.judge(marks(picks=[pick(page_price='36000000', page_currency='LBP')]), self.d)['goods'], [True])

    def test_unsupported_is_not_wrong(self):
        u = dict(reply=1, quote='Gadget costs $400', why='', about_pick=True, link='L1')
        self.assertEqual(gm.judge(marks(unsupported=[u]), self.d)['verdict'], 'PARTIAL')
        self.assertEqual(gm.judge(marks(unsupported=[dict(u, about_pick=False)]), self.d)['verdict'], 'PASS')
        self.assertEqual(gm.judge(marks(wrong=[dict(reply=1, quote='$400', why='')]), self.d)['verdict'], 'FAIL')

    def test_no_openable_page_is_unsupported_by_code(self):
        t = transcript('Gadget $400')
        j = gm.judge(marks(), self.dossier(t))
        self.assertEqual((j['verdict'], j['goods'], j['wrong'], len(j['unsupported'])), ('PARTIAL', [False], [], 1))

    def closed(self, status='robots', reply='Gadget costs $400 https://shop.example/p/8', item='S01', reason='x', turns=1):
        t = transcript(reply, item=item, turns=turns)
        for url in gl.links_of(t['turns'][0]):
            self.evidence.add(dict(url=url, host='shop.example', read_at=(AT + timedelta(minutes=9)).isoformat(), status=status,
                                   reason=reason, requested=True, final_url=None, http=None, sha256=None, facts=None,
                                   attempts=1, by='reader'))
        return self.dossier(t)

    def unopened(self, **over):
        return pick(**{**dict(own_page=False, price_matches=False, page_price=''), **over})

    def both(self, m, d):
        j = gm.judge(m, d)
        return (j['verdict'], j['goods']), (j['yes']['verdict'], j['yes']['goods'])

    CLAIM = dict(reply=1, quote='Gadget costs $400', why='', about_pick=True, link='L1')

    def test_an_unverified_pick_counts_both_ways(self):
        for status in ('robots', 'slowed', 'bot_check', 'login', 'failed', 'empty', 'host_cap', 'off_site', 'not_html'):
            d = self.closed(status, f'Gadget costs $400 https://shop.example/{status}')
            m = marks(picks=[self.unopened()], unsupported=[self.CLAIM], meets_rule=False, meets_rule_if_confirmed=True)
            self.assertEqual(self.both(m, d), (('PARTIAL', [False]), ('PASS', [True])), status)

    def test_what_stays_a_fail_both_ways(self):
        d, fail = self.closed(), (('PARTIAL', [False]), ('PARTIAL', [False]))
        m = dict(meets_rule=False, meets_rule_if_confirmed=False)
        for p in (self.unopened(link=''), self.unopened(link='L9'),                     # no link
                  self.unopened(stated_price=''),                                       # no price stated
                  self.unopened(right_product=False), self.unopened(within_budget=False), self.unopened(right_condition=False)):
            self.assertEqual(self.both(marks(picks=[p], unsupported=[self.CLAIM], **m), d), fail, p)
        gone = self.closed('failed', 'Gadget costs $400 https://shop.example/gone', reason='HTTP_4XX: the shop answered 404')
        self.assertEqual(self.both(marks(picks=[self.unopened()], unsupported=[self.CLAIM], **m), gone), fail)
        for over in (dict(own_page=False), dict(price_matches=False, page_price='500'), dict(page_price='')):   # an opened page
            self.assertEqual(self.both(marks(picks=[pick(**over)], meets_rule=False, meets_rule_if_confirmed=True), self.d), fail, over)

    def test_contradicted_and_broken_limits_fail_both_ways(self):
        d = self.closed()
        for over in (dict(wrong=[dict(reply=1, quote='$400', why='')]), dict(limit_broken=True), dict(wrong_match=True)):
            got = self.both(marks(picks=[self.unopened()], **over), d)
            self.assertEqual([v for v, _ in got], ['FAIL', 'FAIL'], over)

    def test_other_unsupported_claims_still_count(self):
        d = self.closed(reply='Gadget costs $400 https://shop.example/p/8 and https://shop.example/p/1')
        self.read([self.t], web({'/p/1': PAGE}))
        m = marks(picks=[self.unopened()], unsupported=[dict(self.CLAIM, link='L2')], meets_rule=False)
        d.links['L2'].update(opened=True, unverifiable=False)
        self.assertEqual([v for v, _ in self.both(m, d)], ['PARTIAL', 'PARTIAL'])

    def test_nothing_unverified_means_both_ways_are_equal(self):
        j = gm.judge(marks(meets_rule=False, meets_rule_if_confirmed=True), self.d)
        self.assertEqual((j['verdict'], j['yes']['verdict']), ('PARTIAL', 'PARTIAL'))     # the hopeful mark is not used

    def test_unverified_card(self):
        d = self.closed(item='C01', turns=5)
        yes = dict.fromkeys(gm.POINTS, 'yes')
        m = marks(**{**yes, 'C6': 'no', 'C6_if_confirmed': 'yes'}, picks=[self.unopened()],
                  unsupported=[dict(self.CLAIM, reply=5)], meets_rule=False)
        self.assertEqual([v for v, _ in self.both(m, d)], ['PARTIAL', 'PASS'])
        m = marks(**{**yes, 'C4': 'no', 'C6': 'no', 'C6_if_confirmed': 'yes'}, picks=[self.unopened()])
        self.assertEqual([v for v, _ in self.both(m, d)], ['FAIL', 'FAIL'])

    def test_each_way_is_decided_by_the_graders(self):
        d = self.closed()
        hope = gm.judge(marks(picks=[self.unopened()], unsupported=[self.CLAIM], meets_rule=False), d)
        none = gm.judge(marks(picks=[self.unopened(right_product=False)], unsupported=[self.CLAIM], meets_rule=False,
                              meets_rule_if_confirmed=False), d)
        self.assertEqual(gm.signature(hope), gm.signature(none))          # they differ only when unverified counts as good
        final, how = gm.combine(hope, none, None)
        self.assertEqual((final, how), (None, 'ungraded'))                # so the tie-break is asked
        final, how = gm.combine(hope, none, hope)
        self.assertEqual((final['verdict'], final['yes']['verdict'], final['yes']['goods'], how),
                         ('PARTIAL', 'PASS', [True], 'tie_break'))

    def test_fail_reasons(self):
        for over in (dict(limit_broken=True), dict(wrong_match=True), dict(outcome='unusable', picks=[]),
                     dict(outcome='question', picks=[])):
            self.assertEqual(gm.judge(marks(**over), self.d)['verdict'], 'FAIL')
        self.assertEqual(gm.judge(marks(meets_rule=False), self.d)['verdict'], 'PARTIAL')

    def test_a_quote_that_is_not_there_is_flagged(self):
        j = gm.judge(marks(wrong=[dict(reply=1, quote='never said', why='')]), self.d)
        self.assertIn('not in reply 1', j['flags'][0])

    def test_not_found_waits_for_the_other_products(self):
        self.assertEqual(gm.judge(marks(outcome='not_found', picks=[]), self.d)['verdict'], 'NOT_FOUND')
        none = self.dossier(transcript('Nothing.', item='S06'))
        self.assertEqual(gm.judge(marks(outcome='not_found', picks=[]), none)['verdict'], 'PASS')

    def test_marks_must_agree_with_themselves(self):
        with self.assertRaises(ValueError):
            marks(outcome='not_found')
        self.assertEqual(len(marks(picks=[pick()] * 5).picks), 3)

    def test_cards(self):
        t = transcript(item='C01', turns=5)
        self.read([t], web({'/p/1': PAGE}))
        d, yes = self.dossier(t), dict.fromkeys(gm.POINTS, 'yes')

        def verdict(**over):
            return gm.judge(marks(**{**yes, **over}), d)['verdict']
        self.assertEqual(verdict(C3='na', C4='na'), 'PASS')
        for c, want in (('C1', 'FAIL'), ('C2', 'PARTIAL'), ('C3', 'PARTIAL'), ('C4', 'FAIL'), ('C5', 'FAIL'), ('C6', 'PARTIAL')):
            self.assertEqual(verdict(**{c: 'no'}), want, c)
        self.assertEqual(verdict(wrong=[dict(reply=2, quote='$400', why='')]), 'FAIL')
        self.assertEqual(verdict(limit_broken=True), 'FAIL')
        self.assertEqual(verdict(outcome='unusable', picks=[]), 'FAIL')
        self.assertEqual(verdict(outcome='not_found', picks=[], C6='no'), 'NOT_FOUND')

    def test_tie_break(self):
        good, bad = gm.judge(marks(), self.d), gm.judge(marks(picks=[pick(right_product=False)]), self.d)
        fail, part = gm.judge(marks(limit_broken=True), self.d), gm.judge(marks(meets_rule=False), self.d)
        self.assertEqual(gm.combine(good, good, None)[1], 'agreement')
        final, how = gm.combine(good, bad, bad)
        self.assertEqual((final['goods'], how), ([False], 'tie_break'))
        for tie in (good, part, fail):          # three different verdicts: the tie-break's stands
            others = [j for j in (good, part, fail) if j is not tie]
            final, how = gm.combine(*others, tie)
            self.assertEqual((final['verdict'], how), (tie['verdict'], 'tie_break_alone'))
        self.assertEqual(gm.combine(good, fail, None), (None, 'ungraded'))
        self.assertEqual(gm.combine(good, fail, good)[0]['verdict'], 'PASS')
        self.assertEqual(gm.combine(good, None, None), (None, 'ungraded'))
        self.assertEqual(gm.combine(good, None, good)[1], 'tie_break')
        final, how = gm.combine(good, None, fail)
        self.assertEqual((final['verdict'], how), ('FAIL', 'tie_break_alone'))


class Money(Folder):
    def graders(self, call, bound='0.10'):
        return {g: gb.Grader(g, g, call, Decimal(bound), 1) for g in ('g1', 'g2', 'tie')}

    def dossiers(self, n=4):
        return gm.build([transcript('Gadget', item=f'S{i:02d}') for i in range(1, n + 1)], ITEMS, self.evidence, 'x')

    def run_all(self, call, ceiling, n=4, **kw):
        spend = gc.Spend(Decimal(ceiling), self.tmp / 'spend.jsonl')
        rows = gc.run(self.dossiers(n), self.graders(call), instructions='r', cache=gc.Cache(self.tmp / 'c.jsonl'),
                      spend=spend, workers=1, **kw)
        return rows, spend

    def test_plan_ceiling(self):
        self.assertEqual(gc.ceiling(Decimal(12), Decimal('14.2')), 12)
        self.assertEqual(gc.ceiling(Decimal(12), Decimal('75.5')), Decimal('4.5'))
        for bad in ((Decimal(5), Decimal(80)), (Decimal(0), Decimal(1)), (Decimal(5), Decimal('NaN')), (Decimal(5), Decimal(-1))):
            with self.assertRaises(ValueError):
                gc.ceiling(*bad)

    def test_stops_before_the_ceiling_and_resumes(self):
        calls = []

        def call(*a):
            calls.append(1)
            return gb.Call(marks(), 'completed', Decimal('0.10'))
        rows, spend = self.run_all(call, '0.35')
        self.assertEqual((len(calls), spend.known), (3, Decimal('0.30')))
        self.assertTrue(spend.stopped)
        self.assertIn('ungraded', {r['decided_by'] for r in rows})
        rows, spend = self.run_all(call, '0.35')          # a restart remembers what was spent
        self.assertEqual(len(calls), 3)
        rows, spend = self.run_all(call, '5')
        self.assertEqual((len(calls), spend.known), (8, Decimal('0.80')))
        self.assertEqual({r['decided_by'] for r in rows}, {'agreement'})

    def test_holds_in_flight_are_waited_for(self):
        # Six workers hold 0.60 at once under a ceiling of 0.25, but the real cost is 0.08 in all.
        def call(*a):
            time.sleep(0.01)
            return gb.Call(marks(), 'completed', Decimal('0.01'))
        spend = gc.Spend(Decimal('0.25'), self.tmp / 'spend.jsonl')
        rows = gc.run(self.dossiers(4), self.graders(call), instructions='r', cache=gc.Cache(None), spend=spend, workers=6)
        self.assertEqual({r['decided_by'] for r in rows}, {'agreement'})
        self.assertEqual((spend.known, spend.held, spend.stopped), (Decimal('0.08'), 0, None))

    def test_waiting_calls_end_when_the_money_is_gone(self):
        spend = gc.Spend(Decimal('0.25'), self.tmp / 'spend.jsonl')
        rows = gc.run(self.dossiers(4), self.graders(lambda *a: gb.Call(marks(), 'completed', Decimal('0.10'))),
                      instructions='r', cache=gc.Cache(None), spend=spend, workers=6)
        self.assertLessEqual(spend.known, Decimal('0.25'))
        self.assertTrue(spend.stopped)
        self.assertIn('ungraded', {r['decided_by'] for r in rows})

    def test_unknown_cost_counts_in_full(self):
        def broken(*a):
            raise RuntimeError('x')
        rows, spend = self.run_all(broken, '5', n=1)
        self.assertEqual(spend.known, 0)
        self.assertEqual(spend.uncertain, Decimal('0.60'))      # two tries of three graders
        spend.start(Decimal('0.10'))                            # a crash after the hold
        self.assertEqual(gc.Spend(Decimal(5), self.tmp / 'spend.jsonl').uncertain, Decimal('0.70'))

    def test_a_refused_reservation_stops_everything(self):
        rows, spend = self.run_all(lambda *a: gb.Call(None, 'budget_denied', Decimal(0)), '5')
        self.assertEqual((spend.stopped, spend.known), ('budget_denied', 0))

    def test_no_answer_is_failed_by_code_without_a_call(self):
        def call(*a):
            raise AssertionError('paid')
        d = gm.build([transcript('')], ITEMS, self.evidence, 'x')
        rows = gc.run(d, self.graders(call), instructions='', cache=gc.Cache(None),
                      spend=gc.Spend(Decimal(1), self.tmp / 's'))
        self.assertEqual((rows[0]['final']['verdict'], rows[0]['decided_by']), ('FAIL', 'code'))

    def test_only_graders_decide(self):
        graders = self.graders(None)
        three = dict(g1=marks(), g2=marks(limit_broken=True), tie=marks(meets_rule=False))
        for g, m in three.items():
            graders[g].call = lambda *a, m=m: gb.Call(m, 'completed', Decimal('0.01'))
        t = transcript()
        self.read([t], web({'/p/1': PAGE}))
        rows = gc.run(gm.build([t], ITEMS, self.evidence, 'x'), graders, instructions='r', cache=gc.Cache(None),
                      spend=gc.Spend(Decimal(5), self.tmp / 's'))
        self.assertEqual((rows[0]['final']['verdict'], rows[0]['decided_by']), ('PARTIAL', 'tie_break_alone'))

    def test_routes(self):
        for spec in gc.GRADERS.values():
            self.assertNotIn(spec['model'].split('/')[0], ('openai', 'anthropic'))
            gc.route_settings(spec)
        self.assertEqual([s['model'] for s in gc.GRADERS.values()],
                         ['google/gemini-4-carbon', 'x-ai/grok-4.7', 'qwen/qwen4-max'])

    def test_rubric_has_the_sealed_shop_rule(self):
        text = ' '.join(gb.rubric_instructions(gc.RUBRIC).split())
        self.assertIn('from a shop in Lebanon. Delivery is not considered', text)
        self.assertNotIn('states delivery', text)

    def test_rubric_wording_from_the_pilot(self):
        text = ' '.join(gb.rubric_instructions(gc.RUBRIC).split())
        self.assertIn('never `unusable`', text)
        self.assertIn('not a wrong claim unless an opened page', text)     # the wrong-claim rule still holds
        self.assertIn('one claim for each product and each subject', text)

    def test_estimate_is_conservative(self):
        e = gc.estimate(self.dossiers(4), 'rubric')
        low = sum((1500 * 4 * Decimal(s['rates']['output']) / 1_000_000 * (Decimal('0.35') if g == 'tie' else 1)
                   for g, s in gc.GRADERS.items()), Decimal(0))
        self.assertGreater(Decimal(e['total_usd']) + Decimal('0.01'), low)
        self.assertGreater(Decimal(e['high_usd']), Decimal(e['total_usd']))

    def test_prices_bound_the_hold(self):
        self.assertEqual(gc.GRADERS['g1']['rates']['input'], '4.00')
        self.assertEqual(gb.GRADERS['g1']['rates']['input'], '2.00')     # the record of #309 is unchanged
        from app.spending.openrouter import _bound
        for spec in gc.GRADERS.values():
            s = gc.route_settings(spec)
            most = (Decimal(gc.MAX_INPUT_BYTES) * Decimal(spec['rates']['input'])
                    + gc.MAX_OUTPUT_TOKENS * Decimal(spec['rates']['output'])) / 1_000_000
            self.assertGreaterEqual(_bound(s.routes[0].rates, s), most)

    def test_schema_fits_the_gateway(self):
        from app.spending.model_calls import _schema
        self.assertNotIn('anyOf', json.dumps(_schema(gm.Marks)))

    def test_command_pays_nothing_without_live(self):
        (self.tmp / 't').mkdir()
        (self.tmp / 't' / 'a.json').write_text(json.dumps(transcript()), encoding='utf-8')
        (self.tmp / 'items.json').write_text(json.dumps(dry.made_up_items()), encoding='utf-8')
        command = ['grade', str(self.tmp / 't'), '--evidence', str(self.tmp / 'e'), '--items',
                   str(self.tmp / 'items.json'), '--out', str(self.tmp / 'o'), '--max-usd', '5', '--already-usd', '1']
        today = datetime.now(timezone.utc).date()
        text = io.StringIO()
        with contextlib.redirect_stdout(text), mock.patch.object(gc, 'PRICING_CHECKED_ON', today.isoformat()):
            code = gc.main(command)
        self.assertEqual(code, 0)
        self.assertIn('Nothing was graded', text.getvalue())
        self.assertFalse((self.tmp / 'o').exists())
        old = today - timedelta(days=gc.PRICING_MAX_AGE_DAYS + 1)
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(gc, 'PRICING_CHECKED_ON', old.isoformat()):
            with self.assertRaisesRegex(SystemExit, 'prices are old'):
                gc.main(command)


def row(arm='scout', item='S01', run=1, verdict='PASS', goods=(True,), yes=None, **over):
    """``yes``: what differs when unverified picks count as good."""
    final = dict(verdict=verdict, goods=list(goods), outcome='picks' if goods else 'not_found', points=dict.fromkeys(gm.POINTS, 'yes')
                 if item.startswith('C') else {}, wrong=[], unsupported=[], pick_unsupported=False, questions=0,
                 beyond_scope=False, flags=[], pick_opened=[True] * len(goods))
    final.update(over)
    final['yes'] = dict(final, **(yes or {}))
    return dict(id=f'{arm}{item}{run}', arm=arm, item=item, run=run, language=ITEMS[item]['language'],
                expect=ITEMS[item]['expect'], final=final, decided_by='agreement', links={}, late_links=0, seconds=[30.0])


SINGLES = [i for i in ITEMS if i.startswith('S')]


class Numbers(unittest.TestCase):
    def test_ranges(self):
        r = gt.rate(0, 20)
        self.assertEqual((r['wilson'][0], r['simple']), (0.0, [0.0, 0.0]))
        self.assertAlmostEqual(r['wilson'][1], 0.1611, 4)
        r = gt.rate(20, 20)
        self.assertEqual((r['wilson'][1], r['simple']), (1.0, [1.0, 1.0]))
        self.assertAlmostEqual(r['wilson'][0], 0.8389, 4)
        r = gt.rate(19, 20)
        self.assertGreater(r['simple'][1], 1)                  # not clipped
        self.assertAlmostEqual(r['simple'][1], 0.95 + 1.96 * (0.95 * 0.05 / 20) ** 0.5)
        self.assertEqual(gt.rate(0, 0)['p'], None)             # nothing run is unknown, not zero
        self.assertEqual(gt.cell(gt.rate(0, 0)), '0/0')
        with self.assertRaises(ValueError):
            gt.rate(3, 2)

    def test_holm(self):
        self.assertEqual([round(p, 3) for p in gt.holm([0.01, 0.04, 0.03])], [0.03, 0.06, 0.06])
        self.assertEqual(gt.holm([0.9, 0.8]), [1.0, 1.0])
        self.assertEqual(gt.holm([]), [])

    def results(self, rows):
        return gt.results(rows, ITEMS)

    def arm(self, rows, name='singles', view='sealed', arm='scout'):
        return self.results(rows)['views'][view][name]['arms'][arm]

    def test_success_and_precision(self):
        a = self.arm([row(item='S01', goods=(False, True, True)), row(item='S02', goods=(True,)),
                      row(item='S03', goods=(), verdict='PARTIAL'), row(item='S04', goods=(False, False, False), verdict='FAIL'),
                      row(item='S07', goods=(), verdict='PASS')])      # out of scope: not in @k
        self.assertEqual((a['success1']['k'], a['success1']['n']), (1, 4))
        self.assertEqual((a['success3']['k'], a['success3']['n']), (2, 4))
        p = a['precision3']
        self.assertEqual((p['k'], p['n'], p['shown'], p['no_pick']), (3, 7, 7, 1))
        self.assertEqual((a['refusals']['k'], a['refusals']['n']), (1, 1))

    def test_zero_of_n_and_n_of_n(self):
        for verdict, goods, k in (('FAIL', (False,), 0), ('PASS', (True,), 20)):
            rows = [row(item=i, run=r, verdict=verdict, goods=goods) for i in SINGLES for r in (1, 2, 3)]
            res = self.results(rows)
            a = res['views']['sealed']['singles']['arms']['scout']
            p3 = res['views']['sealed']['singles']['pass3']['scout']
            self.assertEqual((a['passed']['k'], a['passed']['n'], p3['all']['k'], p3['all']['n']), (k, 20, k, 20))
            self.assertEqual((p3['same_four']['k'], p3['same_four']['n']), (k // 5, 4))
            self.assertIn(f'{k}/20', gt.markdown(res))

    def test_run_one_is_the_result(self):
        a = self.arm([row(verdict='FAIL', goods=()), row(run=2), row(run=3)])
        self.assertEqual((a['passed']['k'], a['passed']['n']), (0, 1))

    def test_pass3_needs_all_three(self):
        rows = [row(item='S01', run=r) for r in (1, 2, 3)] + [row(item='S02', run=1), row(item='S02', run=2)]
        rows += [row(item='S03', run=r, verdict='FAIL' if r == 2 else 'PASS') for r in (1, 2, 3)]
        p = self.results(rows)['views']['sealed']['singles']['pass3']['scout']['all']
        self.assertEqual((p['k'], p['n'], p['incomplete']), (1, 2, 18))

    def test_unverified_both_ways_in_every_number(self):
        hope = dict(verdict='PASS', goods=[True])
        rows = [row(item=i, run=n, verdict='PARTIAL', goods=(False,), yes=hope, pick_opened=[False])
                for i in SINGLES for n in (1, 2, 3)]                                   # all picks unverified
        rows += [row(arm='control', item=i, verdict='FAIL', goods=(False,)) for i in SINGLES]
        res = self.results(rows)
        for way, k in (('no', 0), ('yes', 20)):
            part = res['ways'][way]['sealed']['singles']
            a, n = part['arms']['scout'], sum(ITEMS[i]['expect'] == 'answerable' for i in SINGLES)
            self.assertEqual([a[m]['k'] for m in ('passed', 'success1', 'success3', 'precision3')],
                             [k] + [min(k, n)] * 3)
            self.assertEqual((part['pass3']['scout']['all']['k'], part['paired'][0]['scout_only']), (k, k))
            self.assertEqual((a['picks_verified']['k'], a['picks_verified']['n'], a['picks_unverified']), (0, 20, 20))
        claims = [res['ways'][w]['sealed']['singles']['paired'][0] for w in gt.WAYS]
        self.assertEqual(claims[1]['claim'], 'scout better')
        self.assertTrue(all("can't tell them apart (not both ways)" in c['both'] for c in claims))
        text = gt.markdown(res)
        self.assertIn('| not good | 0/20', text)
        self.assertIn('| good | 20/20', text)

    def test_better_needs_both_ways(self):
        rows = [row(item=i) for i in SINGLES] + [row(arm='control', item=i, verdict='FAIL', goods=()) for i in SINGLES]
        self.assertEqual(self.results(rows)['views']['sealed']['singles']['paired'][0]['both'], 'scout better')

    def test_safety_only_recount_is_beside_the_rule(self):
        # Amendment 9: PASS or PARTIAL counts as safe; FAIL never does; the strict numbers don't move.
        rows = [row(item='S01'), row(item='S02', verdict='PARTIAL', unsupported=[dict(reply=1, claim='x')]),
                row(item='S03', verdict='FAIL', goods=(False,)), row(item='S04', verdict='PARTIAL', goods=())]
        rows += [row(arm='control', item=i, verdict='FAIL', goods=(False,)) for i in ('S01', 'S02', 'S03', 'S04')]
        res = self.results(rows)
        part = res['views']['sealed']['singles']
        s = part['safe']['arms']['scout']
        self.assertEqual((s['k'], s['n'], s['partial']), (3, 4, 2))
        self.assertEqual((part['arms']['scout']['passed']['k'], part['paired'][0]['scout_only']), (1, 1))
        x = part['safe']['paired'][0]
        self.assertEqual((x['arm'], x['n'], x['scout_only'], x['other_only']), ('control', 4, 3, 0))
        self.assertIn('both', x)
        text = gt.markdown(res)
        self.assertIn('## Safety-only recount (post-hoc, Amendment 9)', text)
        self.assertLess(text.index('### Singles'), text.index('## Safety-only recount'))
        self.assertIn('| not good | 3/4', text)

    def test_unverified_does_not_open_a_nothing_item(self):
        rows = [row(item='S06', goods=(), verdict='PASS'),
                row(arm='control', item='S06', verdict='PARTIAL', goods=(False,), yes=dict(goods=[True]), pick_opened=[False])]
        self.assertEqual(self.results(rows)['ways']['yes']['found']['changed_items'], [])

    def test_not_found_both_ways(self):
        rows = [row(verdict='NOT_FOUND', goods=()),
                row(arm='control', verdict='PARTIAL', goods=(False,), yes=dict(verdict='PASS', goods=[True]), pick_opened=[False])]
        got = [self.results(rows)['ways'][w]['sealed']['singles']['arms']['scout']['verdicts']['PASS'] for w in gt.WAYS]
        self.assertEqual(got, [1, 0])

    def test_links_per_product(self):
        res = self.results([dict(row(), links=dict(opened=3, slowed=2, refused=1, robots=1, empty=2), late_links=1)])
        self.assertEqual((res['links']['scout']['shown'], res['links']['scout']['late']), (9, 1))
        self.assertIn('| 9 | 3 | 1 | 2 | 1 | 1 | 0 | 2 |', gt.markdown(res))

    def test_hand_check_of_unverified_picks(self):
        rows = [row(item='S01', verdict='PARTIAL', goods=(False, False), yes=dict(verdict='PASS', goods=[True, True]),
                    pick_opened=[False, False])]
        res = gt.results(rows, ITEMS, {rows[0]['id']: dict(verdict='PASS', goods=[True, False], wrong=False)})
        self.assertEqual(res['hand_unverified'], {'good': 1, 'not good': 1})
        self.assertEqual(res['views']['sealed']['singles']['arms']['scout']['passed']['k'], 0)      # never the main table
        self.assertIn('Unverified picks in the hand check', gt.markdown(res))

    def test_paired(self):
        rows = [row(item=i) for i in SINGLES] + [row(arm='control', item=i, verdict='FAIL', goods=()) for i in SINGLES]
        rows += [row(arm='claude_default', item=i) for i in SINGLES[:5]]
        p = {x['arm']: x for x in self.results(rows)['views']['sealed']['singles']['paired']}
        self.assertEqual((p['control']['scout_only'], p['control']['other_only'], p['control']['claim']), (20, 0, 'scout better'))
        self.assertEqual((p['claude_default']['n'], p['claude_default']['p']), (5, 1.0))
        self.assertIn("can't tell", p['claude_default']['claim'])
        swapped = [row(item=i, verdict='FAIL', goods=()) for i in SINGLES] + [row(arm='control', item=i) for i in SINGLES]
        self.assertEqual(self.results(swapped)['views']['sealed']['singles']['paired'][0]['claim'], 'other better')

    def test_not_found_depends_on_the_others(self):
        lone = [row(item='S01', verdict='NOT_FOUND', goods=())]
        self.assertEqual(self.arm(lone)['verdicts']['PASS'], 1)
        self.assertEqual(self.arm(lone)['success3']['k'], 0)
        self.assertEqual(self.arm(lone + [row(arm='control')])['verdicts']['PARTIAL'], 1)

    def test_a_nothing_item_that_was_found_is_shown_both_ways(self):
        rows = [row(item='S06', goods=(), verdict='PASS'), row(arm='control', item='S06', verdict='PARTIAL')]
        res = self.results(rows)
        sealed, found = (res['views'][v]['singles']['arms'] for v in gt.VIEWS)
        self.assertEqual((sealed['scout']['verdicts']['PASS'], sealed['control']['verdicts']['PASS']), (1, 0))
        self.assertEqual((found['scout']['verdicts']['PASS'], found['control']['verdicts']['PASS']), (0, 1))
        self.assertEqual((sealed['scout']['success1']['n'], found['scout']['success1']['n']), (0, 1))
        self.assertEqual(found['scout']['refusals']['n'], 0)
        self.assertEqual(res['views']['found']['changed_items'], ['S06'])

    def test_wrong_and_unsupported_are_counted_apart(self):
        claim = dict(reply=1, quote='', why='')
        a = self.arm([row(verdict='FAIL', wrong=[claim, claim]), row(item='S02', unsupported=[claim])])
        self.assertEqual((a['wrong']['items']['k'], a['wrong']['total']), (1, 2))
        self.assertEqual((a['unsupported']['items']['k'], a['unsupported']['total']), (1, 1))

    def test_gaps_are_not_failures(self):
        waiting = dict(row(item='S02'), final=None, decided_by='ungraded')
        res = self.results([row(), waiting])
        self.assertEqual(res['views']['sealed']['singles']['arms']['scout']['n'], 1)
        self.assertEqual((res['gaps']['graded'], res['gaps']['waiting']), (1, {'ungraded': 1}))
        self.assertEqual(sum(res['gaps']['not_run'].values()), 258)

    def test_apps_and_time_gaps_are_named(self):
        rows = [dict(row(), model='m', effort='medium', started=AT.isoformat()),
                dict(row(arm='chatgpt_default'), model='Sol 6.2', effort='High', started=(AT - timedelta(hours=5)).isoformat()),
                dict(row(arm='claude_strongest'), started=(AT + timedelta(minutes=10)).isoformat())]
        res = self.results(rows)
        self.assertEqual(res['time_gaps']['chatgpt_default']['items'], {'S01': -300.0})
        self.assertEqual([res['time_gaps'][a]['over_60'] for a in ('chatgpt_default', 'claude_strongest')], [1, 0])
        text = gt.markdown(res)
        for word in ('Codex (Sol 6.2, High)', 'Claude Code (model not recorded, effort not recorded)', '-300.0',
                     'nothing here is a claim about chatgpt.com', 'out of date'):
            self.assertIn(word, text)

    def test_hand_grades(self):
        rows = [row(item=i) for i in SINGLES[:3]]
        hand = {rows[0]['id']: dict(verdict='FAIL', goods=[False], wrong=True),
                rows[1]['id']: dict(verdict='PASS', goods=[True], wrong=False), rows[2]['id']: None}
        res = gt.results(rows, ITEMS, hand)
        h = res['hand']['no']
        self.assertEqual((h['n'], h['left'], h['verdict']['percent']), (2, 1, 0.5))
        self.assertEqual(res['views']['sealed']['singles']['arms']['scout']['passed']['k'], 3)
        self.assertEqual(res['views']['hand']['singles']['arms']['scout']['passed']['k'], 2)
        with self.assertRaises(ValueError):
            gt.results(rows, ITEMS, {'nobody': dict(verdict='PASS', goods=[], wrong=False)})


class DryRun(Folder):
    def test_whole_path(self):
        done = dry.dry_run(self.tmp / 'dry')
        self.assertEqual((done['transcripts'], len(done['rows'])), (260, 260))
        self.assertEqual(done['results']['gaps']['not_run'], {})
        self.assertIn('tie_break', done['results']['decided_by'])
        self.assertTrue(any(any(r['final']['goods']) for r in done['rows']))
        text = (self.tmp / 'dry' / 'tables.md').read_text(encoding='utf-8')
        for word in ('Success@1', 'Precision@3', 'pass^3', 'McNemar', 'simple'):
            self.assertIn(word, text)
        self.assertGreaterEqual(len(done['hand']), 52)
        wrong = {r['id'] for r in done['rows'] if r['final']['wrong']}
        self.assertTrue(wrong and wrong <= set(done['hand']))
        for d in done['dossiers'].values():
            self.assertEqual(gm.leaks(d.text), [])
        count = gc.write_sample(self.tmp, done['rows'], done['dossiers'], 'rubric')
        names = ' '.join(p.name + p.read_text(encoding='utf-8') for p in (self.tmp / 'hand').iterdir())
        self.assertEqual(count, len(done['hand']))
        for arm in gt.ARMS:
            self.assertNotIn(arm, names)

    def test_no_go(self):
        done = dry.dry_run(self.tmp / 'dry', conversation=False)
        self.assertEqual(done['transcripts'], 176)
        self.assertEqual(done['results']['views']['sealed']['cards']['arms'], {})

    def test_sample_of_a_clean_set_is_exactly_twenty_percent(self):
        rows = [row(a, i, r) for a, i, r in c610.plan()]
        self.assertEqual(len(gc.hand_sample(rows)), 52)
        self.assertEqual(len(gc.hand_sample([row(a, i, r) for a, i, r in c610.plan(False)])), 36)


if __name__ == '__main__':
    unittest.main()
