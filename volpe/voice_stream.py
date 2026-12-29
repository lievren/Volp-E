"""One structured Responses stream, one early spoken sentence, one optional tail."""
import asyncio
import contextvars
import json
import re
import threading

from .ai_types import FACIAL_INTENTS, ProviderProtocolError, TurnCancelled


VOICE_SCHEMA = {
    "type": "object",
    "properties": {
        "first": {"type": "string", "description":
                  "Première phrase orale courte, autonome et utile. Commence directement par la réponse."},
        "rest": {"type": "string", "description":
                 "Suite naturelle sans répéter la première phrase. Chaîne vide si la réponse suffit."},
        "expression": {"type": "string", "enum": ["NONE", *FACIAL_INTENTS]},
    },
    "required": ["first", "rest", "expression"],
    "additionalProperties": False,
}


async def read_events(response, *, trailer_errors=(OSError,)):
    """Bound decoded bytes even for truncated or newline-free SSE input."""
    pending = bytearray()
    total = 0
    fields = []
    chunks = response.aiter_bytes()
    async for chunk in chunks:
        total += len(chunk)
        if total > 512 * 1024:
            raise ProviderProtocolError("stream_too_large")
        pending.extend(chunk)
        while b"\n" in pending:
            end = pending.index(10)
            line = bytes(pending[:end]).rstrip(b"\r")
            del pending[:end+1]
            if line.startswith(b"data:"):
                fields.append(line[5:].lstrip(b" "))
            if line or not fields:
                continue
            data = b"\n".join(fields)
            fields.clear()
            if data == b"[DONE]":
                raise ProviderProtocolError("incomplete_model_response")
            event = json.loads(data)
            if not isinstance(event, dict):
                raise ProviderProtocolError("invalid_stream_event")
            if event.get("type") in ("response.completed", "response.incomplete"):
                # Let HTTPX reach EOF and recycle the socket. A slow or broken
                # trailer must not delay or invalidate an already complete reply.
                async def finish_body():
                    remaining = 512 * 1024 - total
                    async for tail in chunks:
                        remaining -= len(tail)
                        if remaining < 0:
                            break

                try:
                    await asyncio.wait_for(finish_body(), .1)
                except (asyncio.TimeoutError, *trailer_errors):
                    pass
                yield event
                return
            yield event
    raise ProviderProtocolError("incomplete_model_response")


class VoiceDeltas:
    """Only release a complete JSON string. Never speak markup or raw deltas."""
    def __init__(self, output):
        self.output = output
        self.buffer = ""

    def feed(self, delta):
        if not isinstance(delta, str) or len(self.buffer) + len(delta) > 16384:
            raise ProviderProtocolError("invalid_stream_delta")
        if not delta:
            return
        if not self.buffer:
            self.output.performance.mark("first_token")
        self.buffer += delta
        if self.output.first or '"' not in delta:
            return
        match = re.match(r'^\s*\{\s*"first"\s*:\s*', self.buffer)
        if not match:
            return
        try:
            value, _ = json.JSONDecoder().raw_decode(self.buffer, match.end())
        except json.JSONDecodeError:
            return  # May be in the middle of an escape or a split code point.
        if not isinstance(value, str) or not value.strip() or len(value) > 2000 or "\x00" in value:
            raise ProviderProtocolError("invalid_reply_text")
        value.encode("utf-8")
        self.output.start(value.strip())

    def validate(self, raw):
        if self.buffer and self.buffer != raw:
            raise ProviderProtocolError("stream_final_mismatch")
        obj = json.loads(raw)
        if not isinstance(obj, dict) or set(obj) != set(VOICE_SCHEMA["required"]):
            raise ProviderProtocolError("invalid_structured_reply")
        first, rest = obj["first"], obj["rest"]
        if not isinstance(first, str) or not first.strip() or not isinstance(rest, str):
            raise ProviderProtocolError("invalid_reply_text")
        if self.output.first and first.strip() != self.output.first:
            raise ProviderProtocolError("stream_final_mismatch")
        text = (first.strip() + " " + rest.strip()).strip()
        if "\x00" in text:
            raise ProviderProtocolError("invalid_reply_text")
        text.encode("utf-8")
        return {"text": text, "expression": obj["expression"]}


class EarlySpeech:
    """The network loop never waits for audio. Join before fallback or next turn."""
    def __init__(self, core, cancelled):
        self.core = core
        self.performance = core.performance
        self.cancelled = cancelled
        self.first = ""
        self.worker = None
        self.status = None
        self.seconds_left = core.audio.local_tts_max_seconds

    def reserve_clip(self, duration):
        """The first clip and tail share the original per-answer PCM limit."""
        if duration > self.seconds_left:
            return False
        self.seconds_left -= duration
        return True

    def start(self, first):
        if self.cancelled.is_set():
            raise TurnCancelled("turn_interrupted")
        from .memory_dialogue import unverified_claim
        if unverified_claim(first):
            return
        self.first = first
        self.performance.mark("first_sentence")
        context = contextvars.copy_context()
        self.worker = threading.Thread(target=context.run, args=(self._play,), name="volpe-first")
        self.worker.start()

    def _play(self):
        try:
            if not self.cancelled.is_set():
                self.core._set_state("responding")
                self.status = self.core.audio.speak(self.first, cancelled=self.cancelled, local_only=True,
                                                    reserve_clip=self.reserve_clip)
        except Exception:
            self.status = "error"

    def finish(self, answer, source):
        if not self.first:
            return answer
        if source != "cloud" or not (answer == self.first or answer.startswith(self.first + " ")):
            # No local fallback or automatic replay after speech has begun.
            self.cancelled.set()
        self.worker.join()
        if self.cancelled.is_set() or self.status != "spoken":
            raise TurnCancelled("partial_voice_turn")
        return answer[len(self.first):].strip()

    def close(self):
        if self.worker is not None and self.worker.is_alive():
            self.cancelled.set()
            self.worker.join()
