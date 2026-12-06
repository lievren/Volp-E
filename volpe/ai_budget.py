"""Persistent, atomic reservations before each possibly billable attempt.

No refunds for ambiguous failures or cancellations. This conservative local
guard is not an OpenAI billing cap. Only dates and numerical counters persist.
"""

import sqlite3
import threading
import time
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_CEILING
from pathlib import Path

from .ai_types import BudgetExceeded


def nano_usd(value):
    return int((Decimal(str(value)) * 1000000000).to_integral_value(rounding=ROUND_CEILING))


class UsageBudget:
    def __init__(self, path, settings, clock=time.time):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.settings, self.clock = settings, clock
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False, timeout=2)
        self._db.execute("CREATE TABLE IF NOT EXISTS ai_days(day TEXT PRIMARY KEY, requests INTEGER, cost INTEGER, input_tokens INTEGER, output_tokens INTEGER, audio_ms INTEGER)")
        self._db.execute("CREATE TABLE IF NOT EXISTS ai_control(id INTEGER PRIMARY KEY CHECK(id=1), minute INTEGER, requests INTEGER, blocked INTEGER)")
        self._db.execute("INSERT OR IGNORE INTO ai_control VALUES(1, -1, 0, 0)")
        self._db.commit()

    def reserve(self, cost, input_tokens=0, output_tokens=0, audio_ms=0):
        cost = nano_usd(cost)
        if cost <= 0 or any(type(v) is not int or v < 0 for v in (input_tokens, output_tokens, audio_ms)):
            raise ValueError("invalid reservation")
        timestamp = self.clock()
        now = datetime.fromtimestamp(timestamp, timezone.utc)
        day, month, minute = now.date().isoformat(), now.strftime("%Y-%m"), int(timestamp // 60)
        s = self.settings
        with self._lock:
            try:
                self._db.execute("BEGIN IMMEDIATE")
                old_minute, requests, blocked = self._db.execute("SELECT minute, requests, blocked FROM ai_control WHERE id=1").fetchone()
                daily = self._db.execute("SELECT requests,cost,input_tokens,output_tokens,audio_ms FROM ai_days WHERE day=?", (day,)).fetchone() or (0, 0, 0, 0, 0)
                monthly = self._db.execute("SELECT COALESCE(SUM(cost),0) FROM ai_days WHERE day LIKE ?", (month + "%",)).fetchone()[0]
                rate = requests if minute <= old_minute else 0
                limits = ((blocked, 'budget_review_required'),
                    (cost > nano_usd(s.per_request_usd), 'per_request_budget'),
                    (daily[1]+cost > nano_usd(s.daily_usd), 'daily_budget'),
                    (monthly+cost > nano_usd(s.monthly_usd), 'monthly_budget'),
                    (rate >= s.requests_per_minute, 'request_rate_limit'),
                    (daily[0] >= s.requests_per_day, 'daily_requests'),
                    (daily[2]+input_tokens > s.input_tokens_per_day, 'daily_input_tokens'),
                    (daily[3]+output_tokens > s.output_tokens_per_day, 'daily_output_tokens'),
                    (daily[4]+audio_ms > s.audio_seconds_per_day*1000, 'daily_audio'))
                for exceeded, reason in limits:
                    if exceeded:
                        error = BudgetExceeded(reason)
                        if reason == 'request_rate_limit':
                            error.retry_after = max(1,60-timestamp%60)
                        raise error
                self._db.execute("INSERT OR IGNORE INTO ai_days VALUES(?,0,0,0,0,0)", (day,))
                self._db.execute("UPDATE ai_days SET requests=requests+1,cost=cost+?,input_tokens=input_tokens+?,output_tokens=output_tokens+?,audio_ms=audio_ms+? WHERE day=?", (cost, input_tokens, output_tokens, audio_ms, day))
                self._db.execute("UPDATE ai_control SET minute=?,requests=? WHERE id=1", (max(old_minute, minute), rate + 1))
                self._db.execute("DELETE FROM ai_days WHERE day<?", ((now.date() - timedelta(days=400)).isoformat(),))
                self._db.commit()
            except Exception:
                self._db.rollback()
                raise

    def block(self):
        """Fail closed if actual usage exceeds the conservative reservation."""
        with self._lock, self._db:
            self._db.execute("UPDATE ai_control SET blocked=1 WHERE id=1")

    def snapshot(self):
        now = datetime.fromtimestamp(self.clock(), timezone.utc)
        with self._lock:
            day = self._db.execute("SELECT requests,cost,audio_ms FROM ai_days WHERE day=?", (now.date().isoformat(),)).fetchone() or (0, 0, 0)
            month = self._db.execute("SELECT COALESCE(SUM(cost),0) FROM ai_days WHERE day LIKE ?", (now.strftime("%Y-%m") + "%",)).fetchone()[0]
            blocked = self._db.execute("SELECT blocked FROM ai_control WHERE id=1").fetchone()[0]
        return {"requests_today": day[0], "reserved_usd_today": day[1] / 1e9,
                "reserved_usd_month": month / 1e9, "blocked": bool(blocked),
                "audio_seconds_remaining": max(0, self.settings.audio_seconds_per_day-day[2]/1000),
                "daily_usd_limit": self.settings.daily_usd, "monthly_usd_limit": self.settings.monthly_usd}

    def rate_status(self):
        """Read-only rate diagnostic, separate from durable billing counters."""
        now=self.clock()
        with self._lock:
            minute,count=self._db.execute('SELECT minute,requests FROM ai_control WHERE id=1').fetchone()
        count=count if int(now//60)<=minute else 0
        return {'requests_this_minute':count,'limit':self.settings.requests_per_minute,
                'retry_in_seconds':max(1,60-now%60) if count>=self.settings.requests_per_minute else 0}

    def close(self):
        with self._lock:
            self._db.close()
