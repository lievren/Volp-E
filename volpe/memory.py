"""Bounded SQLite curated memory; dialogue is in RAM except an explicit bounded shutdown checkpoint."""
import json
import math
import re
import unicodedata
import sqlite3
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from .memory_settings import KINDS, MemorySettings


_COMMON = set("avec cette dans des elle est les mon mes notre par pas pour que quel quelle quels quelles qui sans sur une vous ton tes nous aux comment pourquoi fait moi peux parler sais bien comme aussi projet projets prefere preferee adore aime beaucoup travaille cours".split())


def _terms(text):
    plain = unicodedata.normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode()
    return set(re.findall(r"[a-z0-9]{3,}", plain)) - _COMMON


@dataclass(frozen=True)
class MemoryEntry:
    id: int
    text: str
    subject: str
    kind: str
    key: Optional[str]
    created_at: float
    updated_at: float
    expires_at: Optional[float]


class MemoryManager:
    def __init__(self, path, max_items=50, history_turns=6, *, settings=None, clock=time.time):
        if type(max_items) is not int or not 1 <= max_items <= 5000:
            raise ValueError('max_items must be in 1..5000')
        if type(history_turns) is not int or not 1 <= history_turns <= 20:
            raise ValueError('history_turns must be in 1..20')
        self.settings = settings or MemorySettings()
        if not isinstance(self.settings, MemorySettings):
            raise ValueError('invalid memory settings')
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = Path(path)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False, timeout=3)
        self._db.execute('PRAGMA cache_size=-512')
        self._db.execute('PRAGMA secure_delete=ON')
        self._db.create_function('casefold', 1, lambda value: value.casefold(), deterministic=True)
        self.max_items, self.clock = max_items, clock
        self.history = deque(maxlen=history_turns * 2)
        try:
            self._migrate()
            self.purge()
            self._restore_checkpoint()
        except Exception:
            self._db.close()
            raise

    def _migrate(self):
        schema = '''(id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL,
            subject TEXT NOT NULL, kind TEXT NOT NULL, key TEXT,
            created_at REAL NOT NULL, updated_at REAL NOT NULL, expires_at REAL,
            UNIQUE(text, subject, kind))'''
        with self._lock, self._db:
            self._db.execute('BEGIN IMMEDIATE')
            if self._db.execute('PRAGMA user_version').fetchone()[0] > 1:
                raise ValueError('memory schema is newer than this software')
            columns = {row[1] for row in self._db.execute('PRAGMA table_info(facts)')}
            if columns and 'kind' not in columns:
                # Copy all facts and stable IDs atomically before replacing the old schema.
                self._db.execute('CREATE TABLE memory_migration ' + schema)
                now = self.clock()
                self._db.execute('''INSERT INTO memory_migration
                    (id,text,subject,kind,created_at,updated_at,expires_at)
                    SELECT id,text,subject,'explicit',?,?,? FROM facts''',
                    (now, now, self._expiry('explicit', now, None)))
                self._db.execute('DROP TABLE facts')
                self._db.execute('ALTER TABLE memory_migration RENAME TO facts')
            else:
                self._db.execute('CREATE TABLE IF NOT EXISTS facts ' + schema)
            self._db.execute('CREATE UNIQUE INDEX IF NOT EXISTS memory_keys ON facts(subject,kind,key) WHERE key IS NOT NULL')
            self._db.execute('CREATE INDEX IF NOT EXISTS memory_expiry ON facts(expires_at)')
            self._db.execute('CREATE TABLE IF NOT EXISTS project_aliases (name TEXT PRIMARY KEY, fact_id INTEGER NOT NULL)')
            self._db.execute('''CREATE TRIGGER IF NOT EXISTS remove_project_aliases AFTER DELETE ON facts
                WHEN OLD.kind='project' BEGIN DELETE FROM project_aliases WHERE fact_id=OLD.id; END''')
            self._db.execute('PRAGMA user_version=1')

    @staticmethod
    def _validate(text, subject, kind, key):
        if not isinstance(text, str):
            raise ValueError('invalid memory text')
        text = ' '.join(text.split())
        if not text or len(text) > 2000 or subject not in ('user', 'volpe', 'general') or kind not in KINDS:
            raise ValueError('invalid memory')
        if key is not None:
            if not isinstance(key, str) or not key.strip() or len(key) > 100 or any(ord(c) < 32 for c in key):
                raise ValueError('invalid memory key')
            key = key.strip()
        return text, key

    def _expiry(self, kind, now, ttl_days):
        days = getattr(self.settings, kind + '_days') if ttl_days is None else ttl_days
        if type(days) not in (int, float) or not math.isfinite(days) or not 0 <= days <= 36500:
            raise ValueError('invalid retention days')
        return now + days * 86400 if days else None

    def _purge(self):
        expired = self._db.execute('DELETE FROM facts WHERE expires_at IS NOT NULL AND expires_at<=?', (self.clock(),))
        excess = self._db.execute('''DELETE FROM facts WHERE id NOT IN
            (SELECT id FROM facts ORDER BY updated_at DESC,id DESC LIMIT ?)''', (self.max_items,))
        return expired.rowcount + excess.rowcount

    def purge(self):
        with self._lock, self._db:
            return self._purge()

    def _get(self, entry_id):
        row = self._db.execute('SELECT id,text,subject,kind,key,created_at,updated_at,expires_at FROM facts WHERE id=?',
                               (entry_id,)).fetchone()
        return MemoryEntry(*row) if row else None

    @staticmethod
    def _id(entry_id):
        if type(entry_id) is not int or entry_id < 1:
            raise ValueError('invalid memory id')

    def add(self, text, *, kind='explicit', subject='user', key=None, ttl_days=None):
        text, key = self._validate(text, subject, kind, key)
        now = self.clock()
        expiry = self._expiry(kind, now, ttl_days)
        with self._lock, self._db:
            self._purge()
            if key is not None:
                row = self._db.execute('SELECT id FROM facts WHERE subject=? AND kind=? AND key=?',
                                       (subject, kind, key)).fetchone()
                if row:
                    self._db.execute('UPDATE facts SET text=?,updated_at=?,expires_at=? WHERE id=?', (text, now, expiry, row[0]))
                    self._clear_history()
                    return self._get(row[0])
            self._db.execute('''INSERT OR IGNORE INTO facts
                (text,subject,kind,key,created_at,updated_at,expires_at) VALUES (?,?,?,?,?,?,?)''',
                (text, subject, kind, key, now, now, expiry))
            row = self._db.execute('SELECT id,key FROM facts WHERE text=? AND subject=? AND kind=?',
                                   (text, subject, kind)).fetchone()
            if row[1] != key:
                raise ValueError('same memory text already exists with a different key')
            self._purge()
            return self._get(row[0])

    def remember(self, text, subject='user'):
        """Compatible boolean API for explicit remember-that commands."""
        text, _ = self._validate(text, subject, 'explicit', None)
        with self._lock, self._db:
            self._purge()
            if self._db.execute("SELECT id FROM facts WHERE text=? AND subject=? AND kind='explicit'", (text, subject)).fetchone():
                return False
            now = self.clock()
            self._db.execute('''INSERT INTO facts(text,subject,kind,created_at,updated_at,expires_at)
                VALUES (?,?,'explicit',?,?,?)''', (text, subject, now, now, self._expiry('explicit', now, None)))
            self._purge()
            return True

    def set_preference(self, name, value, *, ttl_days=None):
        if name is None:
            raise ValueError('preference name required')
        return self.add(value, kind='preference', key=name, ttl_days=ttl_days)

    def set_project(self, name, description, *, ttl_days=None):
        if name is None:
            raise ValueError('project name required')
        return self.add(description, kind='project', key=name, ttl_days=ttl_days)

    def add_event(self, description, *, key=None, ttl_days=None):
        return self.add(description, kind='event', key=key, ttl_days=ttl_days)

    def add_conversation(self, summary, *, key=None, ttl_days=None):
        """Explicit curated summary, never called automatically by chat()."""
        return self.add(summary, kind='conversation', key=key, ttl_days=ttl_days)

    def by_key(self, kind, key):
        """Look up a user choice without exposing the other subjects."""
        with self._lock, self._db:
            self._purge()
            row = self._db.execute("SELECT id FROM facts WHERE subject='user' AND kind=? AND key=?",
                                   (kind, key)).fetchone()
            return self._get(row[0]) if row else None

    def get(self, entry_id):
        self._id(entry_id)
        with self._lock, self._db:
            self._purge()
            return self._get(entry_id)

    def list(self, *, kind=None, subject=None, query=None, limit=50, offset=0):
        if kind is not None and kind not in KINDS:
            raise ValueError('invalid memory kind')
        if subject is not None and subject not in ('user', 'volpe', 'general'):
            raise ValueError('invalid memory subject')
        if (type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0
                or (query is not None and (not isinstance(query, str) or len(query) > 200))):
            raise ValueError('invalid memory query')
        clauses, values = [], []
        for name, value in (('kind', kind), ('subject', subject)):
            if value is not None:
                clauses.append(name + '=?')
                values.append(value)
        if query is not None:
            clauses.append('instr(casefold(text),casefold(?))>0')
            values.append(query)
        where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
        with self._lock, self._db:
            self._purge()
            rows = self._db.execute('SELECT id,text,subject,kind,key,created_at,updated_at,expires_at FROM facts'
                                    + where + ' ORDER BY updated_at DESC,id DESC LIMIT ? OFFSET ?', (*values, limit, offset))
            return [MemoryEntry(*row) for row in rows]

    def update(self, entry_id, text, *, ttl_days=None):
        """Correct text; preserve expiry unless an explicit TTL is supplied."""
        self._id(entry_id)
        with self._lock, self._db:
            self._purge()
            old = self._get(entry_id)
            if old is None:
                raise KeyError(entry_id)
            text, _ = self._validate(text, old.subject, old.kind, old.key)
            now = self.clock()
            expiry = old.expires_at if ttl_days is None else self._expiry(old.kind, now, ttl_days)
            self._db.execute('UPDATE facts SET text=?,updated_at=?,expires_at=? WHERE id=?', (text, now, expiry, entry_id))
            self._clear_history()
            return self._get(entry_id)

    def delete(self, entry_id):
        self._id(entry_id)
        with self._lock, self._db:
            changed = self._db.execute('DELETE FROM facts WHERE id=?', (entry_id,)).rowcount == 1
            if changed:
                self._clear_history()
            return changed

    def clear(self, *, kind=None):
        if kind is not None and kind not in KINDS:
            raise ValueError('invalid memory kind')
        with self._lock, self._db:
            cursor = self._db.execute('DELETE FROM facts' + (' WHERE kind=?' if kind else ''), (kind,) if kind else ())
            self._clear_history()
            return cursor.rowcount

    def facts(self):
        """Compatible bounded projection; detailed categories use list()."""
        with self._lock, self._db:
            self._purge()
            return [{'text': text, 'subject': subject} for text, subject in
                    self._db.execute('SELECT text,subject FROM facts ORDER BY id LIMIT ?', (self.max_items,))]

    def project_aliases(self):
        with self._lock:
            return dict(self._db.execute('SELECT name,fact_id FROM project_aliases'))

    def route_project(self, entry_id, names):
        """Explicit mapping only. Never merge or delete a fact."""
        self._id(entry_id)
        with self._lock, self._db:
            self._purge()
            entry = self._get(entry_id)
            if not entry or entry.kind != 'project' or entry.subject != 'user' or not entry.key:
                raise ValueError('invalid project')
            self._db.execute('DELETE FROM project_aliases WHERE fact_id=?', (entry_id,))
            for name in names:
                self._db.execute('INSERT OR REPLACE INTO project_aliases VALUES (?,?)', (name,entry_id))
            self._clear_history()

    def context(self, query=None, *, previous=""):
        entries = self.list(limit=self.settings.context_items if query is None else 100)
        if query is not None:
            terms = _terms(query)
            # Only inherit a topic for an actual follow-up, not a new question.
            if previous and re.match(r"^(?:et (?:ensuite|après|maintenant|pour ça)|ensuite|et là|comment continuer|quelle est la suite)\b",
                                     query.strip().casefold()):
                terms |= _terms(previous)
            from .memory_dialogue import project_id, project_label
            routes = self.project_aliases()
            if routes:
                entries = [e for e in entries if e.kind != 'project' or e.subject != 'user'
                           or routes.get(project_id(project_label(e.text) or e.key or ''), e.id) == e.id]
            # Prefer matching keys, then matching words. Preserve recency on ties.
            def score(entry):
                alias = any(routes.get(t) == entry.id for t in terms)
                return 5 * alias + 3 * len(terms & _terms(entry.key or "")) + len(terms & _terms(entry.text))
            ranked = [(score(entry), entry) for entry in entries]
            ranked.sort(key=lambda pair: pair[0], reverse=True)
            entries = [entry for weight, entry in ranked
                       if weight or entry.kind not in ("project", "preference")]

        result = [];size=2  # Exact json.dumps list brackets, with its default separators.
        for entry in entries:
            if len(result) >= self.settings.context_items:
                break
            item = {'text': entry.text, 'kind': entry.kind, 'subject': entry.subject, 'key': entry.key}
            amount=len(json.dumps(item,ensure_ascii=False))+(2 if result else 0)
            if size+amount > self.settings.context_characters:
                continue
            result.append(item);size+=amount
        return result

    def _clear_history(self):
        self.history.clear()
        if self._db.execute("SELECT 1 FROM sqlite_master WHERE name='dialogue_checkpoint'").fetchone():
            self._db.execute('DELETE FROM dialogue_checkpoint')

    def _restore_checkpoint(self):
        """Only a deliberate safe-stop checkpoint persists bounded dialogue.

        Older releases ignore this separate table; no facts/schema migration.
        Expired checkpoints are ignored; production conversation data is not purged.
        """
        if self.settings.shutdown_history_seconds==0:return
        if not self._db.execute("SELECT 1 FROM sqlite_master WHERE name='dialogue_checkpoint'").fetchone():return
        row=self._db.execute('SELECT payload,expires FROM dialogue_checkpoint WHERE id=1').fetchone()
        if not row:return
        if row[1]<self.clock():return
        if not isinstance(row[0],str) or len(row[0])>262144:return
        try:
            messages=json.loads(row[0])
            if not isinstance(messages,list) or len(messages)>40:raise ValueError()
            for m in messages:
                if (not isinstance(m,dict) or set(m)!={'role','content'} or m['role'] not in {'user','assistant'}
                        or not isinstance(m['content'],str) or len(m['content'])>2000):raise ValueError()
            self.history.extend(messages)
            with self._db:self._db.execute('UPDATE dialogue_checkpoint SET expires=0 WHERE id=1')
        except (ValueError,TypeError):return

    def checkpoint_history(self,ttl_seconds=None):
        ttl_seconds=self.settings.shutdown_history_seconds if ttl_seconds is None else ttl_seconds
        if ttl_seconds==0:return {'messages':0,'ttl_seconds':0,'disabled':True}
        if type(ttl_seconds) not in (int,float) or not math.isfinite(ttl_seconds) or not 60<=ttl_seconds<=604800:
            raise ValueError('bounded history checkpoint lifetime required')
        with self._lock,self._db:
            self._db.execute('CREATE TABLE IF NOT EXISTS dialogue_checkpoint(id INTEGER PRIMARY KEY CHECK(id=1),payload TEXT NOT NULL,expires REAL NOT NULL)')
            self._db.execute('INSERT OR REPLACE INTO dialogue_checkpoint VALUES(1,?,?)',
                             (json.dumps(list(self.history),ensure_ascii=False),self.clock()+ttl_seconds))
        return {'messages':len(self.history),'ttl_seconds':ttl_seconds}

    def messages(self):
        with self._lock:
            return list(self.history)

    def record_turn(self, user, reply):
        if any(not isinstance(text, str) or len(text) > 2000 for text in (user, reply)):
            raise ValueError('invalid history message')
        with self._lock:
            self.history.extend([{'role': 'user', 'content': user}, {'role': 'assistant', 'content': reply}])

    def record_assistant(self, text):
        if not isinstance(text, str) or len(text) > 2000:
            raise ValueError('invalid history message')
        with self._lock:
            self.history.append({'role': 'assistant', 'content': text})

    def import_legacy(self, path):
        path = Path(path)
        if path.stat().st_size > 1048576:
            raise ValueError('legacy import too large')
        with path.open('rb') as source:
            body = source.read(1048577)
        if len(body) > 1048576:
            raise ValueError('legacy import too large')
        data = json.loads(body.decode('utf-8'))
        if (not isinstance(data, dict) or data.get('version') != 1
                or not isinstance(data.get('items'), list) or len(data['items']) > 5000):
            raise ValueError('unsupported legacy memory format')
        items = []
        for item in data['items']:
            if not isinstance(item, dict):
                raise ValueError('invalid legacy memory item')
            text, subject = item.get('text'), item.get('subject', 'general')
            if not isinstance(text, str):
                raise ValueError('invalid legacy memory text')
            for prefix in ('UTILISATEUR : ', 'VOLP-E : ', 'GÉNÉRAL : ', 'G?N?RAL : '):
                if text.startswith(prefix):
                    text = text[len(prefix):]
                    break
            text, _ = self._validate(text, subject, 'explicit', None)
            items.append((text, subject))
        with self._lock, self._db:
            self._purge()
            before, now = self._db.total_changes, self.clock()
            self._db.executemany('''INSERT OR IGNORE INTO facts
                (text,subject,kind,created_at,updated_at,expires_at) VALUES (?,?,'explicit',?,?,?)''',
                [(text, subject, now, now, self._expiry('explicit', now, None)) for text, subject in items])
            inserted = self._db.total_changes - before
            self._purge()
            return inserted

    def statistics(self):
        """Counts and storage only; read-only and never exposes remembered content."""
        with self._lock:
            counts=dict(self._db.execute('SELECT kind,COUNT(*) FROM facts GROUP BY kind'))
            pages=self._db.execute('PRAGMA page_count').fetchone()[0]
            size=self._db.execute('PRAGMA page_size').fetchone()[0]
            return {'available':True,'entries':sum(counts.values()),'by_kind':counts,
                    'database_kib':round(pages*size/1024,1),'ram_history_messages':len(self.history),
                    'max_entries':self.max_items}

    def close(self):
        with self._lock:
            self.history.clear()
            self._db.close()
