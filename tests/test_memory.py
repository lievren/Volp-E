"""Durable curated memory, atomic migration, retention and bounded prompt context."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from volpe.memory import MemoryManager
from volpe.memory_settings import MemorySettings


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'memory.sqlite3'
        self.now = [1000000.0]
        self.memory = MemoryManager(self.path, clock=lambda: self.now[0])
        self.addCleanup(self.memory.close)

    def test_all_five_categories_are_persistent_and_queryable(self):
        self.memory.remember('Mon robot est Volp-E')
        self.memory.set_preference('couleur', 'orange')
        self.memory.set_project('Volp-E', 'Construire un robot compagnon')
        self.memory.add_event('Premier test des yeux')
        self.memory.add_conversation('La prochaine étape est le microphone')
        other = MemoryManager(self.path, clock=lambda: self.now[0])
        try:
            self.assertEqual({entry.kind for entry in other.list()},
                             {'explicit', 'preference', 'project', 'event', 'conversation'})
            self.assertEqual(other.list(kind='project', query='compagnon')[0].key, 'Volp-E')
        finally:
            other.close()

    def test_preference_and_project_upserts_preserve_id_and_creation(self):
        first = self.memory.set_preference('couleur', 'bleu')
        self.now[0] += 60
        second = self.memory.set_preference('couleur', 'orange')
        self.assertEqual((first.id, first.created_at), (second.id, second.created_at))
        self.assertGreater(second.updated_at, first.updated_at)
        self.assertEqual(len(self.memory.list(kind='preference')), 1)
        project = self.memory.set_project('Volp-E', 'En cours')
        self.assertEqual(project.id, self.memory.set_project('Volp-E', 'Test audio').id)

    def test_correction_and_deletion_clear_ephemeral_stale_context(self):
        entry = self.memory.add('Je préfère le bleu')
        self.memory.record_turn('Ma couleur ?', 'Le bleu')
        self.assertEqual(self.memory.update(entry.id, 'Je préfère le vert').text, 'Je préfère le vert')
        self.assertEqual(self.memory.messages(), [])
        self.memory.record_assistant('Du vert')
        self.assertTrue(self.memory.delete(entry.id))
        self.assertFalse(self.memory.delete(entry.id))
        self.assertEqual(self.memory.messages(), [])
        self.assertIsNone(self.memory.get(entry.id))
        with self.assertRaises(KeyError):
            self.memory.update(entry.id, 'inconnu')

    def test_expiry_and_zero_retention(self):
        event = self.memory.add_event('important', ttl_days=1)
        explicit = self.memory.add('permanent')
        self.now[0] += 86400
        self.assertIsNone(self.memory.get(event.id))
        self.assertIsNotNone(self.memory.get(explicit.id))
        self.assertEqual(len(self.memory.list()), 1)

    def test_default_retention_per_category_and_explicit_renewal(self):
        entry = self.memory.add_conversation('Un résumé choisi')
        self.assertEqual(entry.expires_at - entry.created_at, 30 * 86400)
        self.now[0] += 86400
        corrected = self.memory.update(entry.id, 'Résumé corrigé')
        self.assertEqual(corrected.expires_at, entry.expires_at)
        renewed = self.memory.update(entry.id, 'Résumé conservé', ttl_days=60)
        self.assertEqual(renewed.expires_at, self.now[0] + 60 * 86400)

    def test_capacity_keeps_most_recently_updated_entries(self):
        self.memory.max_items = 2
        first = self.memory.add('un')
        self.now[0] += 1
        second = self.memory.add('deux')
        self.now[0] += 1
        self.memory.update(first.id, 'un corrigé')
        self.now[0] += 1
        self.memory.add('trois')
        self.assertIsNone(self.memory.get(second.id))
        self.assertIsNotNone(self.memory.get(first.id))

    def test_raw_conversation_never_persists(self):
        for _ in range(100):
            self.memory.record_turn('PRIVATE RAW INPUT', 'PRIVATE RAW RESPONSE')
        self.assertEqual(len(self.memory.messages()), 12)
        other = MemoryManager(self.path)
        try:
            self.assertEqual(other.messages(), [])
            self.assertEqual(other.facts(), [])
        finally:
            other.close()
        self.assertNotIn(b'PRIVATE RAW', self.path.read_bytes())

    def test_query_escapes_are_data_and_pagination_bounded(self):
        self.memory.add("x' OR 1=1 --")
        self.memory.add('autre')
        self.assertEqual(len(self.memory.list(query="' OR 1=1")), 1)
        self.assertEqual(len(self.memory.list(query='%')), 0)
        self.memory.add('Électronique du robot')
        self.assertEqual(len(self.memory.list(query='éLECTRONIQUE')), 1)
        self.assertNotEqual(self.memory.list(limit=1)[0].id, self.memory.list(limit=1, offset=1)[0].id)
        with self.assertRaises(ValueError):
            self.memory.list(limit=100000)

    def test_context_is_bounded_and_has_keys_and_kinds(self):
        for i in range(40):
            self.memory.add(str(i) + 'é' * 1900)
        self.assertLessEqual(len(json.dumps(self.memory.context(), ensure_ascii=False)), 6000)
        self.memory.set_preference('couleur', 'orange')
        self.assertEqual(self.memory.context()[0]['key'], 'couleur')

    def test_category_clear_and_same_text_in_different_categories(self):
        self.memory.add('orange')
        self.memory.set_preference('couleur', 'orange')
        self.assertEqual(self.memory.clear(kind='preference'), 1)
        self.assertEqual(len(self.memory.list()), 1)
        self.assertEqual(self.memory.clear(), 1)

    def test_invalid_input_does_not_corrupt_existing_data(self):
        self.memory.add('correct')
        for options in ({'text': ''}, {'text': 42}, {'text': 'x', 'kind': 'raw_audio'},
                        {'text': 'x', 'ttl_days': float('nan')}, {'text': 'x', 'ttl_days': -1},
                        {'text': 'x', 'key': 'x\n'}):
            with self.assertRaises(ValueError):
                self.memory.add(**options)
        self.assertEqual(len(self.memory.list()), 1)

    def test_atomic_conflicting_correction_rolls_back(self):
        first = self.memory.add('premier')
        second = self.memory.add('second')
        with self.assertRaises(sqlite3.IntegrityError):
            self.memory.update(second.id, first.text)
        self.assertEqual(self.memory.get(second.id).text, 'second')

    def test_concurrent_updates_remain_bounded(self):
        with ThreadPoolExecutor(max_workers=4) as executor:
            list(executor.map(lambda i: self.memory.set_preference('clé-' + str(i % 4), str(i)), range(100)))
        self.assertEqual(len(self.memory.list()), 4)

    def test_old_sqlite_facts_migrate_without_losing_ids_or_subjects(self):
        path = Path(self.tmp.name) / 'old.db'
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE facts(id INTEGER PRIMARY KEY,text TEXT NOT NULL,subject TEXT NOT NULL,UNIQUE(text,subject))')
            db.execute("INSERT INTO facts VALUES(7,'ancien souvenir','volpe')")
        migrated = MemoryManager(path, clock=lambda: self.now[0])
        try:
            self.assertEqual(migrated.get(7).text, 'ancien souvenir')
            self.assertEqual(migrated.get(7).subject, 'volpe')
            self.assertEqual(migrated.get(7).kind, 'explicit')
            self.assertGreater(migrated.add('nouveau').id, 7)
        finally:
            migrated.close()
        reopened = MemoryManager(path, clock=lambda: self.now[0])
        try:
            self.assertEqual(len(reopened.list()), 2)
        finally:
            reopened.close()

    def test_future_schema_is_not_overwritten(self):
        path = Path(self.tmp.name) / 'future.db'
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('PRAGMA user_version=999')
        with self.assertRaises(ValueError):
            MemoryManager(path)
        with closing(sqlite3.connect(path)) as db, db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 999)

    def test_retention_settings_validation(self):
        for options in ({'event_days': -1}, {'project_days': True}, {'explicit_days': float('inf')},
                        {'context_items': 10000}, {'context_characters': 0}):
            with self.assertRaises(ValueError):
                MemorySettings(**options)


if __name__ == '__main__':
    unittest.main()
