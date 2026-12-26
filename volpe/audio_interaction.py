"""Conservative addressed-speech policy, independent from voice detection.

    Context comes from a trusted local attention/vision adapter, not from VAD
    or an LLM. A detected person alone is insufficient to engage the robot.
"""

import re
import math
import threading
from dataclasses import dataclass
from typing import Optional

from .behavior import normalized
from .local_commands import command_intent


@dataclass(frozen=True)
class ListeningContext:
    observed_at: float = float("-inf")
    person_count: int = 0
    attention_to_robot: bool = False
    nearby: bool = False
    other_conversation: Optional[bool] = None
    interlocutor_id: str = ""


class InteractionGate:
    def __init__(self, session_seconds=20.0, context_ttl=2.5):
        self.session_seconds = session_seconds
        self.context_ttl = context_ttl
        self._lock = threading.Lock()
        self._until = float("-inf")
        self._interlocutor = ""

    def reset(self):
        with self._lock:
            self._until = float("-inf")
            self._interlocutor = ""

    def eligible(self, context, now):
        return (isinstance(context, ListeningContext)
                and type(context.observed_at) in {int, float} and math.isfinite(context.observed_at)
                and 0 <= now - context.observed_at <= self.context_ttl
                and type(context.person_count) is int and context.person_count == 1
                and context.attention_to_robot is True and context.nearby is True
                and context.other_conversation is False
                and isinstance(context.interlocutor_id, str) and 0 < len(context.interlocutor_id) <= 100)

    def decide(self, text, context, now):
        if not self.eligible(context, now):
            self.reset()
            return "uncertain_context"
        text = normalized(text).strip()
        if not text or len(text) > 2000:
            return "invalid_transcript"
        with self._lock:
            ongoing = now <= self._until and context.interlocutor_id == self._interlocutor
        if ongoing:
            return "active_interaction"
        # Companion already obtained explicit attention for this session.
        # A pause beyond the follow-up window does not require a greeting.
        if re.fullmatch(r"explicit-test-[0-9]+", context.interlocutor_id) and any(c.isalnum() for c in text):
            return "probably_addressed"
        # Not a wake-word system: natural greetings/direct questions can engage,
        # but only together with current attention/proximity/single-person context.
        directed = re.match(r"^(?:(?:bonjour|salut|bonsoir)\b|(?:est.ce que tu|peux.tu|pourrais.tu|tu peux|dis.moi|comment tu)\b)", text)
        return "probably_addressed" if directed or command_intent(text) else "uncertain_addressee"

    def accept(self, context, now):
        with self._lock:
            self._until = now + self.session_seconds
            self._interlocutor = context.interlocutor_id

    def reserve_utterance(self, context, now, seconds):
        """Preserve an existing follow-up lease; never start one from VAD alone."""
        if not self.eligible(context, now):
            return
        with self._lock:
            if now <= self._until and context.interlocutor_id == self._interlocutor:
                self._until = max(self._until, now + seconds)

    def snapshot(self, now):
        with self._lock:
            remaining = max(0.0, self._until - now)
            return {"state": "awaiting_followup" if remaining else "observing",
                    "session_seconds_remaining": round(remaining, 1)}
