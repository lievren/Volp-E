"""One-use local pairing codes and revocable device cookies; no API credentials."""
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from pathlib import Path


class MobileAuth:
    def __init__(self, directory, clock=time.time):
        directory = Path(directory)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.clock, self.lock = clock, threading.RLock()
        self.db = sqlite3.connect(str(directory / 'devices.sqlite3'), timeout=3, check_same_thread=False)
        (directory / 'devices.sqlite3').chmod(0o600)
        self.db.execute('CREATE TABLE IF NOT EXISTS control(id INTEGER PRIMARY KEY, secret TEXT, code TEXT, until REAL, window REAL, attempts INTEGER)')
        self.db.execute('INSERT OR IGNORE INTO control(id,secret,code,until,window,attempts) VALUES(1, ?, ?, 0, 0, 0)', (secrets.token_hex(32), ''))
        if 'recovery' not in {row[1] for row in self.db.execute('PRAGMA table_info(control)')}:
            self.db.execute("ALTER TABLE control ADD COLUMN recovery TEXT NOT NULL DEFAULT ''")
        self.db.execute('CREATE TABLE IF NOT EXISTS devices(digest TEXT PRIMARY KEY, expires REAL)')
        self.db.commit()

    def _digest(self, value):
        secret = self.db.execute('SELECT secret FROM control WHERE id=1').fetchone()[0]
        return hmac.new(secret.encode(), value.encode(), hashlib.sha256).hexdigest()

    def pairing_code(self):
        code = ''.join(secrets.choice('0123456789') for _ in range(8))
        with self.lock, self.db:
            self.db.execute('UPDATE control SET code=?, until=? WHERE id=1', (self._digest(code), self.clock()+600))
        return {'code': code, 'expires_in': 600}

    def recovery_code(self):
        # Shown only on explicit local owner request; store a keyed digest only.
        code = secrets.token_urlsafe(18)
        with self.lock, self.db:
            self.db.execute('UPDATE control SET recovery=? WHERE id=1', (self._digest(code),))
        return {'code': code, 'recovery': True}

    def pair(self, code):
        now = self.clock()
        with self.lock:
            try:
                self.db.execute('BEGIN IMMEDIATE')
                digest, until, window, attempts, recovery = self.db.execute('SELECT code,until,window,attempts,recovery FROM control WHERE id=1').fetchone()
                attempts = attempts if now < window+60 else 0
                if attempts >= 5:
                    self.db.rollback()
                    return None
                self.db.execute('UPDATE control SET window=?, attempts=? WHERE id=1', (window if now < window+60 else now, attempts+1))
                valid = False
                if isinstance(code, str) and code.isascii():
                    valid = ((len(code) == 8 and code.isdigit() and now < until and hmac.compare_digest(digest, self._digest(code)))
                             or (len(code) == 24 and recovery and hmac.compare_digest(recovery, self._digest(code))))
                if not valid:
                    self.db.commit()
                    return None
                self.db.execute('DELETE FROM devices WHERE expires<=?', (now,))
                if self.db.execute('SELECT COUNT(*) FROM devices').fetchone()[0] >= 8:
                    self.db.commit()
                    return None
                token = secrets.token_urlsafe(32)
                self.db.execute('INSERT INTO devices VALUES(?,?)', (self._digest(token), now+30*86400))
                self.db.execute('UPDATE control SET code=?,until=0 WHERE id=1', ('',))
                self.db.commit()
                return token
            except Exception:
                self.db.rollback()
                raise

    def authenticated(self, token):
        if not isinstance(token, str) or not 30 <= len(token) <= 100:
            return False
        with self.lock:
            return self.db.execute('SELECT 1 FROM devices WHERE digest=? AND expires>?', (self._digest(token), self.clock())).fetchone() is not None

    def csrf(self, token):
        with self.lock:
            return self._digest('csrf:' + token)

    def revoke(self, token):
        with self.lock, self.db:
            self.db.execute('DELETE FROM devices WHERE digest=?', (self._digest(token),))

    def close(self):
        self.db.close()
