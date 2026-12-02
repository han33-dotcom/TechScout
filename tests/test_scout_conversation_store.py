"""Conversations saved on disk (#584, task 2.1): atomic files, versions, the write key, restart recovery and limits
of what a file may hold. Offline, in a temporary folder."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest import mock

from app.scout.conversation import Brief
from app.scout.conversation_store import (Conflict, ConversationCorrupt, ConversationStore, StoreError, key_hash)

T0 = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.clock = Clock()
        self.store = ConversationStore(Path(self.tmp.name), clock=self.clock)

    def tearDown(self):
        self.tmp.cleanup()


class SaveAndReadTests(StoreCase):
    def test_a_conversation_survives_a_new_store_on_the_same_folder(self):
        conv, key = self.store.create()
        conv.messages.append(dict(turn=1, role='buyer', text='a laptop under $1000', at='2026-12-03T09:00:00Z'))
        conv.brief = Brief(subject='laptop', max_usd='1000').to_dict()
        conv.turn = 1
        saved = self.store.save(conv, expects=1)
        again = ConversationStore(Path(self.tmp.name)).get(conv.id)
        self.assertEqual(again.to_dict(), saved.to_dict())
        self.assertEqual((again.version, again.brief_obj().max_usd), (2, '1000'))

    def test_ids_are_random_128_bit_and_the_key_is_stored_only_as_a_hash(self):
        a, key = self.store.create()
        b, _ = self.store.create()
        self.assertNotEqual(a.id, b.id)
        self.assertRegex(a.id, r'^[0-9a-f]{32}$')
        raw = (Path(self.tmp.name) / f'{a.id}.json').read_text(encoding='utf-8')
        self.assertNotIn(key, raw)
        self.assertEqual(a.key_hash, key_hash(key))
        self.assertTrue(a.can_write(key))
        self.assertFalse(a.can_write('wrong'))
        self.assertFalse(a.can_write(None))

    def test_times_are_utc_and_never_go_backwards(self):
        conv, _ = self.store.create()
        self.assertEqual(conv.created_at, '2026-12-03T09:00:00Z')
        self.clock.t = T0 - timedelta(hours=1)   # a clock step back
        saved = self.store.save(conv, expects=1)
        self.assertEqual(saved.updated_at, '2026-12-03T09:00:00Z')

    def test_the_write_key_cannot_be_replaced_by_a_save(self):
        conv, key = self.store.create()
        conv.key_hash = key_hash('attacker')
        saved = self.store.save(conv, expects=1)
        self.assertTrue(saved.can_write(key))
        self.assertFalse(saved.can_write('attacker'))


class VersionTests(StoreCase):
    def test_a_save_from_an_older_version_is_refused_with_the_current_one(self):
        conv, _ = self.store.create()
        tab1 = self.store.get(conv.id)
        tab2 = self.store.get(conv.id)
        tab1.turn = 1
        self.store.save(tab1, expects=1)
        tab2.turn = 7
        with self.assertRaises(Conflict) as caught:
            self.store.save(tab2, expects=1)
        self.assertEqual((caught.exception.current.version, caught.exception.current.turn), (2, 1))

    def test_concurrent_updates_lose_nothing(self):
        conv, _ = self.store.create()

        def bump():
            for _ in range(10):
                self.store.update(conv.id, lambda c: c.counters.__setitem__('messages', c.counters['messages'] + 1))
        threads = [threading.Thread(target=bump) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        final = self.store.get(conv.id)
        self.assertEqual((final.counters['messages'], final.version), (40, 41))

    def test_a_resend_with_the_same_client_id_is_recognised(self):
        conv, _ = self.store.create()
        conv.remember_client_id('c-1', 3)
        conv = self.store.save(conv, expects=1)
        self.assertEqual((conv.seen_client_id('c-1'), conv.seen_client_id('c-2')), (3, None))
        for n in range(30):
            conv.remember_client_id(f'x{n}', n)
        self.assertEqual(len(conv.client_ids), 20)


class FailureTests(StoreCase):
    def test_a_failed_write_leaves_the_last_saved_file_and_no_temporary_file(self):
        conv, _ = self.store.create()
        conv.turn = 1
        with mock.patch('app.scout.conversation_store.os.replace', side_effect=OSError('disk full')):
            with self.assertRaises(StoreError):
                self.store.save(conv, expects=1)
        self.assertEqual(self.store.get(conv.id).version, 1)
        self.assertEqual(list(Path(self.tmp.name).glob('.*.tmp')), [])

    def test_an_invalid_conversation_is_never_written(self):
        conv, _ = self.store.create()
        conv.counters['spend_settled_usd'] = 0.12   # a float is never money
        with self.assertRaises(ConversationCorrupt):
            self.store.save(conv, expects=1)
        conv, _ = self.store.create()
        conv.status = 'running'                     # running without its record
        with self.assertRaises(ConversationCorrupt):
            self.store.save(conv, expects=1)

    def test_a_conversation_too_large_is_refused(self):
        conv, _ = self.store.create()
        conv.messages = [dict(turn=n, role='buyer', text='x' * 1500, at='2026-12-03T09:00:00Z') for n in range(800)]
        with self.assertRaises(StoreError):
            self.store.save(conv, expects=1)
        self.assertEqual(self.store.get(conv.id).messages, [])

    def test_corrupt_and_tampered_files_are_reported_never_half_read(self):
        conv, _ = self.store.create()
        path = Path(self.tmp.name) / f'{conv.id}.json'
        good = json.loads(path.read_text(encoding='utf-8'))
        for bad in ('{not json', json.dumps(dict(good, status='hacked')), json.dumps(dict(good, extra=1)),
                    json.dumps(dict(good, id='0' * 32)), json.dumps(dict(good, brief=dict(good['brief'], max_usd=5.0))),
                    json.dumps(dict(good, updated_at='2026-12-03T09:00:00+02:00'))):
            path.write_text(bad, encoding='utf-8')
            with self.assertRaises(ConversationCorrupt, msg=bad[:60]):
                self.store.get(conv.id)
        self.assertEqual(self.store.recent(), [])   # skipped, not a crash

    def test_ids_never_reach_outside_the_folder(self):
        for cid in ('../secret', '..\\x', 'A' * 32, '', None, 'g' * 32):
            self.assertIsNone(self.store.get(cid))
        with self.assertRaises(KeyError):
            self.store.update('../x', lambda c: None)


class RestartTests(StoreCase):
    def test_a_turn_running_at_a_restart_is_interrupted_and_the_list_is_put_back(self):
        conv, _ = self.store.create()
        conv.brief_done = Brief(subject='laptop', max_usd='1000').to_dict()
        conv.brief = Brief(subject='laptop', max_usd='600').to_dict()   # the turn in progress had changed it
        conv.status, conv.running, conv.turn = 'running', dict(turn=2, kind='search', started_at='2026-12-03T09:00:00Z'), 2
        self.store.save(conv, expects=1)
        idle, _ = self.store.create()
        (Path(self.tmp.name) / f'.{conv.id}.dead.tmp').write_text('half', encoding='utf-8')
        restarted = ConversationStore(Path(self.tmp.name), clock=self.clock)
        self.assertEqual(restarted.recover(), [conv.id])
        back = restarted.get(conv.id)
        self.assertEqual((back.status, back.running, back.brief_obj().max_usd), ('interrupted', None, '1000'))
        self.assertEqual(restarted.get(idle.id).status, 'idle')
        self.assertEqual(list(Path(self.tmp.name).glob('.*.tmp')), [])
        self.assertEqual(restarted.recover(), [])   # nothing is rerun or changed twice


class PurgeAndRecentTests(StoreCase):
    def test_conversations_untouched_for_30_days_are_deleted(self):
        old, _ = self.store.create()
        self.clock.t = T0 + timedelta(days=29)
        fresh, _ = self.store.create()
        self.clock.t = T0 + timedelta(days=31)
        self.assertEqual(self.store.purge(), [old.id])
        self.assertIsNone(self.store.get(old.id))
        self.assertIsNotNone(self.store.get(fresh.id))

    def test_the_recent_list_is_newest_first_with_the_first_message(self):
        a, _ = self.store.create()
        a.messages.append(dict(turn=1, role='buyer', text='first one', at='2026-12-03T09:00:00Z'))
        self.store.save(a, expects=1)
        self.clock.t = T0 + timedelta(minutes=5)
        b, _ = self.store.create()
        rows = self.store.recent()
        self.assertEqual([r['id'] for r in rows], [b.id, a.id])
        self.assertEqual(rows[1]['first'], 'first one')
        self.assertNotIn('key_hash', rows[0])


if __name__ == '__main__':
    unittest.main()
