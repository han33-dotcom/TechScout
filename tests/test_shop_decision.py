"""A team member's decision on a shop (#556), offline: SQLite, synthetic shops, no GitHub."""
from datetime import timedelta
from pathlib import Path
import unittest
from unittest import mock

from app.scout import admission as adm
from app.scout import catalog_store as cs
from app.scout import shop_decision as sd

from test_shop_store import BOT, T0, DirectoryCase, record, shop

PERSON = 'Ahmad860187'
PASS = dict(passed=True, checks={}, failed=[], unclear=[])


def failing(*checks, unclear=()):
    return dict(passed=False, checks={}, failed=list(checks), unclear=list(unclear))


class DecisionCase(DirectoryCase):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(adm, 'registry_phones', return_value={}),
                  mock.patch.object(adm, 'evaluation_text', return_value='')):
            p.start()
            self.addCleanup(p.stop)

    def candidate(self, sid='alpha', decision=None, status='candidate', **kw):
        fields = {k: v for k, v in shop(sid, **kw).items() if k != 'shop_id'}
        self.shops.apply(sid, to_status=status, fields=fields, reason='checked by the contract', actor=BOT)
        self.shops.record_admission(sid, dict(record(sid), decision=decision or failing('products')),
                                    kind='collect', actor=BOT)

    def decide(self, decision, sid='alpha', **kw):
        kw.setdefault('issue', 335)
        kw.setdefault('login', PERSON)
        kw.setdefault('reason', 'checked by hand on the shop site')
        return sd.decide(decision, self.shops, sid, **kw)


class Approve(DecisionCase):
    def test_a_waiver_puts_a_candidate_on_trial_and_is_recorded(self):
        self.candidate()
        with mock.patch.object(adm, 'decide', return_value=failing('products')):
            out = self.decide('approve', checks=['products'])
        self.assertEqual(out['status'], 'trial')
        self.assertEqual(self.shops.shop('alpha')['status'], 'trial')
        self.assertEqual(self.shops.approvals(), [dict(shop_id='alpha', checks=['products'], issue=335,
                                                       approved_by=PERSON)])
        event = self.shops.events('alpha')[0]
        self.assertEqual((event['actor'], event['from_status'], event['to_status']),
                         (f'github:{PERSON}', 'candidate', 'trial'))
        self.assertIn('issues/335', event['evidence_ref'])

    def test_a_shop_discovery_rejected_can_still_be_approved_by_the_team(self):
        self.candidate(status='rejected')
        with mock.patch.object(adm, 'decide', return_value=failing('products')):
            self.decide('approve', checks=['products'])
        self.assertEqual([(e['from_status'], e['to_status']) for e in self.shops.events('alpha')][:2],
                         [('candidate', 'trial'), ('rejected', 'candidate')])

    def test_the_contract_is_re_run_and_every_open_check_must_be_waived(self):
        self.candidate()
        with mock.patch.object(adm, 'decide', return_value=failing('products', unclear=['delivery'])):
            with self.assertRaisesRegex(sd.DecisionError, 'delivery still fail or are unclear'):
                self.decide('approve', checks=['products'])
        self.assertEqual(self.shops.shop('alpha')['status'], 'candidate')
        self.assertEqual(self.shops.approvals(), [])

    def test_only_waivable_checks_may_be_waived(self):
        self.candidate()
        for check in ('robots', 'not_duplicate', 'not_blocked', 'not_evaluation', 'platform'):
            with self.subTest(check=check), self.assertRaisesRegex(sd.DecisionError, 'cannot be waived'):
                self.decide('approve', checks=[check])

    def test_a_trial_shop_below_the_product_rule_goes_live_with_a_products_waiver(self):
        self.candidate(status='trial', decision=PASS)
        self.shops.record_admission('alpha', dict(record('alpha'), decision=PASS,
                                                  trial=dict(first_read=dict(passed=False, status='ok'))),
                                    kind='trial', actor=BOT)
        with mock.patch.object(adm, 'decide', return_value=PASS):
            with self.assertRaisesRegex(sd.DecisionError, 'products'):
                self.decide('approve', checks=[])
            self.assertEqual(self.decide('approve', checks=['products'])['status'], 'live')

    def test_a_trial_shop_without_a_finished_first_read_never_goes_live(self):
        self.candidate(status='trial', decision=PASS)
        with mock.patch.object(adm, 'decide', return_value=PASS):
            for trial in ({}, dict(first_read=dict(status='error', passed=False)), dict(retried_by=PERSON)):
                self.shops.record_admission('alpha', dict(record('alpha'), decision=PASS, trial=trial),
                                            kind='trial', actor=BOT)
                with self.subTest(trial=trial), self.assertRaisesRegex(sd.DecisionError, 'has not finished'):
                    self.decide('approve', checks=['products'])
        self.assertEqual(self.shops.shop('alpha')['status'], 'trial')
        self.assertEqual(self.shops.approvals(), [])

    def test_the_first_read_is_re_derived_and_its_passed_flag_is_not_trusted(self):
        self.candidate(status='trial', decision=PASS)

        def save(counts):
            first = dict(status='ok', passed=True, priced_by_category=counts)
            self.shops.record_admission('alpha', dict(record('alpha'), decision=PASS, trial=dict(first_read=first)),
                                        kind='trial', actor=BOT)
        with mock.patch.object(adm, 'decide', return_value=PASS):
            save(dict(phones=2))
            with self.assertRaisesRegex(sd.DecisionError, 'products'):
                self.decide('approve')
            save({c: 20 for c in adm.CATEGORIES})
            self.assertEqual(self.decide('approve')['status'], 'live')

    def test_only_team_members_decide_and_every_decision_has_a_reason_and_an_issue(self):
        self.candidate()
        with self.assertRaisesRegex(sd.DecisionError, 'not a team member'):
            self.decide('reject', login='someone-else')
        with self.assertRaisesRegex(sd.DecisionError, 'reason'):
            self.decide('reject', reason=' ')
        with self.assertRaisesRegex(sd.DecisionError, 'issue'):
            self.decide('reject', issue=0)
        self.assertEqual(self.shops.shop('alpha')['status'], 'candidate')


class OtherDecisions(DecisionCase):
    def test_reject(self):
        self.candidate('alpha')
        self.candidate('beta', status='trial', decision=PASS)
        self.assertEqual(self.decide('reject', 'alpha')['status'], 'rejected')
        self.assertEqual(self.decide('reject', 'beta')['status'], 'disabled')
        with self.assertRaisesRegex(sd.DecisionError, 'cannot be rejected'):
            self.decide('reject', 'alpha')

    def test_block_and_unblock(self):
        self.candidate()
        self.decide('block', reason='a marketplace, not a shop')
        self.assertEqual(self.shops.blocked(), [dict(host='alpha.test', reason='a marketplace, not a shop')])
        self.assertEqual(self.shops.shop('alpha')['status'], 'blocked')
        self.decide('unblock', reason='it became a shop with its own stock')
        self.assertEqual(self.shops.blocked(), [])
        self.assertEqual(self.shops.shop('alpha')['status'], 'candidate')
        out = self.decide('block', None, host='https://www.olx.com.lb', reason='classifieds')
        self.assertEqual(out['host'], 'olx.com.lb')

    def test_set_fields(self):
        self.candidate(status='trial', decision=PASS)
        out = self.decide('set', fields=dict(nightly_refresh=False, github_blocked=True),
                          reason='the firewall refuses GitHub runners')
        self.assertEqual(out['changes'], dict(nightly_refresh=[True, False], github_blocked=[False, True]))
        for field in ('origin', 'name', 'provenance', 'currency'):
            with self.subTest(field=field), self.assertRaisesRegex(sd.DecisionError, 'cannot be set'):
                self.decide('set', fields={field: 'https://other.test'})
        with self.assertRaisesRegex(sd.DecisionError, 'JSON object'):
            self.decide('set', fields={})

    def test_set_refuses_urls_off_the_shop_s_own_site(self):
        self.candidate(status='trial', decision=PASS)
        refused = dict(feed_url=('https://other.test/feed.xml', 'https://alpha.test.other.test/feed', '',
                                 'http://alpha.test/feed.xml', 'https://alpha.test@other.test/feed', 7,
                                 'https://user:pw@alpha.test/feed', 'https://alpha.test:8443/feed',
                                 'https://alpha.test:bad/feed', 'https://alpha.test/cart'),
                       search_url=('https://other.test/s?q={q}', 'https://alpha.test/s',
                                   'https://alpha.test/s?q={q}&r={q}'))
        for name, urls in refused.items():
            for url in urls:
                with self.subTest(name=name, url=url), self.assertRaises(sd.DecisionError):
                    self.decide('set', fields={name: url})
        self.assertIsNone(self.shops.shop('alpha')['feed_url'])
        ok = dict(feed_url='https://www.alpha.test/feed.xml', search_url='https://alpha.test/search?q={q}')
        self.decide('set', fields=ok)
        self.assertEqual({k: self.shops.shop('alpha')[k] for k in ok}, ok)
        self.decide('set', fields=dict(feed_url=None, search_url=None))
        self.assertIsNone(self.shops.shop('alpha')['search_url'])

    def test_retry_trial_clears_the_trial_record(self):
        self.candidate(status='trial', decision=PASS)
        self.shops.record_admission('alpha', dict(record('alpha'), trial=dict(tries=dict(first_read=3))),
                                    kind='trial', actor=BOT)
        self.decide('retry-trial')
        trial = self.shops.latest_record('alpha')['trial']
        self.assertNotIn('tries', trial)
        self.assertEqual(trial['retried_by'], PERSON)
        with self.assertRaisesRegex(sd.DecisionError, 'only a shop on trial'):
            self.decide('retry-trial', 'nobody')

    def test_an_evaluation_lock_refuses_decisions(self):
        self.candidate()
        run = self.store.begin(mode='daily', trigger='schedule', now=T0)
        with self.store.engine.begin() as db:
            db.execute(cs.RUNS.update().where(cs.RUNS.c.run_id == run).values(finished_at=T0 + timedelta(hours=1)))
        self.store.lock_start(394, run, now=T0 + timedelta(hours=2))
        with self.assertRaises(cs.EvalLocked):
            self.decide('reject')
        self.store.lock_end(394)

    def test_review_issue_check(self):
        def run(labels):
            out = mock.Mock(stdout='{"number": 1, "labels": [%s]}' % ','.join(f'{{"name": "{lbl}"}}'
                                                                            for lbl in labels))
            return lambda *a, **k: out
        self.assertIsNone(sd.review_issue_ok(1, 'o/r', run=run(['shop-review'])))
        self.assertIsNone(sd.review_issue_ok(1, 'o/r', run=run(['catalogue-health'])))
        self.assertIn('not labelled', sd.review_issue_ok(1, 'o/r', run=run(['bug'])))


class Workflows(unittest.TestCase):
    def test_a_failing_command_piped_to_tee_fails_the_step(self):
        for name in ('shop-directory.yml', 'shop-decision.yml'):
            text = (Path(__file__).resolve().parents[1] / '.github' / 'workflows' / name).read_text(encoding='utf-8')
            for step in text.split('run: |')[1:]:
                if '| tee' in step:
                    self.assertIn('set -o pipefail', step.split('| tee')[0], name)


class Guard(unittest.TestCase):
    def test_pull_requests_may_not_add_or_edit_directory_files_but_may_delete_them(self):
        diff = '\n'.join(['M\tconfig/scout-shops.json', 'A\tconfig/shop-admission/new.json',
                          'D\tconfig/shop-admission/old.json', 'R100\tconfig/x.json\tconfig/shop-admission/y.json'])
        self.assertEqual(adm.directory_changes(diff),
                         ['config/scout-shops.json', 'config/shop-admission/new.json', 'config/shop-admission/y.json'])
        self.assertEqual(adm.directory_changes('D\tconfig/scout-shops.json\n'), [])
        self.assertEqual(adm.directory_changes(''), [])

    def test_a_repair_fix_names_the_decision_inputs_instead_of_a_pull_request(self):
        from types import SimpleNamespace
        from app.scout import repair
        text = repair.database_fix_text(SimpleNamespace(shop_id='tech_zone'),
                                        dict(platform='html', search_url=None, enabled=False))
        self.assertIn('decision `set`, shop `tech_zone`, this issue, fields `{"platform": "html", "search_url": null}`',
                      text)
        self.assertIn('decision `reject` (disables it), shop `tech_zone`', text)


if __name__ == '__main__':
    unittest.main()
