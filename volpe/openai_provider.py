"""OpenAI Responses text first, bounded file STT, optional text-only Realtime TTS."""

import asyncio
import base64
import json
import os
import threading
from decimal import Decimal

from .ai_transport import HttpxTransport, cancellable, websocket_connection
from .ai_types import (AIReply, FACIAL_INTENTS, ProviderError, ProviderHTTPError, ProviderProtocolError,
                       ProviderUnavailable, SpeechAudio, TurnCancelled)
from .behavior import normalized
from .audio_segments import SpeechSegment


REPLY_SCHEMA = {"type": "object", "properties": {
    "text": {"type": "string"},
    "expression": {"type": "string", "enum": ["NONE", *FACIAL_INTENTS]}},
    "required": ["text", "expression"], "additionalProperties": False}


def run_sync(factory):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(factory())
    raise ProviderUnavailable("use_async_provider_methods_inside_event_loop")


def _usage(data):
    usage = data.get("usage", {})
    if not isinstance(usage, dict):
        raise ProviderProtocolError("invalid_usage")
    values = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
    if any(type(v) is not int or v < 0 for v in values):
        raise ProviderProtocolError("invalid_usage")
    return values


class OpenAIProvider:
    cancellable = True
    supports_service_probe = True

    def __init__(self, settings, budget, transport=None, ws_connect=websocket_connection):
        self.settings, self.budget = settings, budget
        self.transport = transport if transport is not None else HttpxTransport()
        self._owns_transport = transport is None
        self._run = self.transport.run_sync if self._owns_transport else run_sync
        self.ws_connect = ws_connect
        self._slots = threading.BoundedSemaphore(2)

    def _key(self):
        key = os.environ.get(self.settings.key_env, "")
        if not key or "\n" in key or "\r" in key:
            raise ProviderUnavailable("openai_key_missing_or_invalid")
        return key

    async def _operation(self, operation, cancelled, timeout):
        if cancelled is not None and cancelled.is_set():
            raise TurnCancelled("turn_interrupted")
        if not self._slots.acquire(False):
            raise ProviderUnavailable("provider_busy")
        try:
            return await cancellable(operation(), cancelled, timeout)
        except ProviderError:
            raise
        except (TypeError, ValueError, KeyError):
            raise ProviderProtocolError("provider_invalid_data") from None
        except Exception:
            raise ProviderUnavailable("provider_transport_failed") from None
        finally:
            self._slots.release()

    async def _reserve(self, *, input_tokens=0, output_tokens=0, audio_ms=0, speech=False):
        s = self.settings
        input_rate = s.speech_input_usd_per_million if speech else s.text_input_usd_per_million
        output_rate = s.speech_output_usd_per_million if speech else s.text_output_usd_per_million
        cost = (Decimal(input_tokens) * Decimal(str(input_rate))
                + Decimal(output_tokens) * Decimal(str(output_rate))) / 1000000
        if not speech:
            cost += Decimal(audio_ms) * Decimal(str(s.transcription_usd_per_minute)) / 60000
        await self._budget_call(self.budget.reserve, cost, input_tokens, output_tokens, audio_ms)

    async def _budget_call(self, function, *args):
        # Keep the provider slot until bounded SQLite work has actually stopped,
        # even if its asyncio caller is cancelled. No orphan executor backlog.
        task = asyncio.create_task(asyncio.to_thread(function, *args))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            try:
                await asyncio.shield(task)
            except Exception:
                pass
            raise

    async def _check_usage(self, usage, input_bound, output_bound):
        if usage[0] > input_bound or usage[1] > output_bound:
            await self._budget_call(self.budget.block)
            raise ProviderProtocolError("usage_exceeded_reservation_review_required")

    async def _request(self, path, key, reserve, cancelled, **kwargs):
        for attempt in range(self.settings.retry_attempts):
            if cancelled is not None and cancelled.is_set():
                raise TurnCancelled("turn_interrupted")
            await self._reserve(**reserve)
            try:
                return await self.transport.request(path, key=key,
                    timeout=self.settings.request_timeout, **kwargs)
            except ProviderHTTPError as exc:
                if exc.status != 429 or attempt + 1 == self.settings.retry_attempts:
                    raise
                await asyncio.sleep(max(exc.retry_after, 0.25 * 2 ** attempt))
            except ProviderUnavailable:
                # A broken connection may follow server acceptance: never replay an
                # ambiguous POST. The next user turn may retry after circuit recovery.
                raise

    def probe_service(self, cancelled, timeout):
        """Authenticated metadata GET; sends no conversation and reserves no tokens."""
        async def work():
            data = await self.transport.request("/models/" + self.settings.text_model,
                                               key=self._key(), timeout=timeout)
            if data.get("id") != self.settings.text_model or data.get("object") != "model":
                raise ProviderProtocolError("invalid_model_probe")
            return True
        return self._run(lambda: self._operation(work, cancelled, timeout))

    def _messages(self, messages):
        if not isinstance(messages, list) or not messages or len(messages) > 50:
            raise ValueError("invalid conversation messages")
        clean = []
        for message in messages:
            if (not isinstance(message, dict) or message.get("role") not in {"system", "developer", "user", "assistant"}
                    or not isinstance(message.get("content"), str)):
                raise ValueError("invalid conversation message")
            clean.append({"role": message["role"], "content": message["content"]})
        # Keep personality, newest live context, and latest user message.
        while len(json.dumps(clean, ensure_ascii=False).encode("utf-8")) > self.settings.max_input_bytes and len(clean) > 3:
            del clean[1]
        if len(json.dumps(clean, ensure_ascii=False).encode("utf-8")) > self.settings.max_input_bytes:
            raise ValueError("conversation input too large")
        return clean

    async def respond(self, messages, cancelled=None, *, speech=None):
        async def work():
            key = self._key()
            payload = {"model": self.settings.text_model, "input": self._messages(messages),
                       "store": False, "stream": False, "service_tier": "default",
                       "reasoning": {"effort": "none"},
                       "max_output_tokens": self.settings.max_output_tokens,
                       "text": {"format": {"type": "json_schema", "name": "volpe_reply",
                                            "strict": True, "schema": REPLY_SCHEMA}}}
            options = {}
            if speech is not None:
                from .voice_stream import VOICE_SCHEMA, VoiceDeltas
                deltas = VoiceDeltas(speech)
                payload["stream"] = True
                payload["text"]["format"].update(name="volpe_voice", schema=VOICE_SCHEMA)
                options["on_delta"] = deltas.feed
            # UTF-8 byte count + ample protocol margin, rather than a tokenizer/model.
            input_bound = len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) + 4096
            data = await self._request("/responses", key,
                {"input_tokens": input_bound, "output_tokens": self.settings.max_output_tokens}, cancelled,
                payload=payload, **options)
            await self._check_usage(_usage(data), input_bound, self.settings.max_output_tokens)
            if data.get("status") != "completed":
                details = data.get('incomplete_details')
                if isinstance(details,dict) and details.get('reason') == 'max_output_tokens':
                    raise ProviderProtocolError('response_length_limit')
                raise ProviderProtocolError("incomplete_model_response")
            texts = []
            for item in data.get("output", []):
                if not isinstance(item, dict) or item.get("type") != "message":
                    continue
                for content in item.get("content", []):
                    if content.get("type") == "refusal":
                        raise ProviderProtocolError("model_refusal")
                    if content.get("type") == "output_text":
                        texts.append(content.get("text", ""))
            try:
                raw = "".join(texts)
                reply = deltas.validate(raw) if speech is not None else json.loads(raw)
                if not isinstance(reply, dict) or set(reply) != {"text", "expression"}:
                    raise ValueError()
                if not isinstance(reply["expression"], str):
                    raise ValueError()
                expression = None if reply["expression"] == "NONE" else reply["expression"]
                return AIReply(reply["text"], expression, *_usage(data))
            except (TypeError, ValueError):
                raise ProviderProtocolError("invalid_structured_reply") from None
        return await self._operation(work, cancelled, self.settings.request_timeout)

    def reply(self, messages, cancelled=None):
        return self._run(lambda: self.respond(messages, cancelled))

    def reply_progressive(self, messages, speech, cancelled=None):
        return self._run(lambda: self.respond(messages, cancelled, speech=speech))

    async def transcribe(self, segment, cancelled=None):
        if not self.settings.stt_enabled:
            raise ProviderUnavailable("cloud_stt_disabled")
        if (not isinstance(segment, SpeechSegment) or segment.sample_rate != 16000
                or not isinstance(segment.pcm, bytes) or len(segment.pcm) % 2
                or not 0 < len(segment.pcm) <= 1920000):
            raise ValueError("invalid transcription segment")
        async def work():
            key = self._key()
            duration_ms = (len(segment.pcm) * 1000 + 31999) // 32000
            data = await self._request("/audio/transcriptions", key, {"audio_ms": duration_ms}, cancelled,
                files={"file": ("segment.wav", segment.wav_bytes(), "audio/wav")},
                data={"model": self.settings.transcription_model, "languages[]": "fr", "response_format": "json"})
            text = data.get("text")
            if not isinstance(text, str) or len(text) > 2000:
                raise ProviderProtocolError("invalid_transcription")
            return text.strip()
        return await self._operation(work, cancelled, self.settings.request_timeout)

    def transcribe_segment(self, segment, cancelled):
        return self._run(lambda: self.transcribe(segment, cancelled))

    async def synthesize(self, text, cancelled=None):
        if not self.settings.tts_enabled:
            raise ProviderUnavailable("cloud_tts_disabled")
        if not isinstance(text, str) or not text.strip() or len(text) > 2000:
            raise ValueError("invalid speech text")
        async def work():
            key = self._key()
            instructions = "Lis exactement le texte fourni en français, sans ajout, commentaire ni reformulation. Voix chaleureuse et naturelle."
            event = {"type": "response.create", "response": {"conversation": "none",
                "output_modalities": ["audio"], "max_output_tokens": self.settings.speech_output_tokens,
                "instructions": instructions,
                "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}]}}
            input_bound = len(json.dumps(event, ensure_ascii=False).encode("utf-8")) + 4096
            await self._reserve(input_tokens=input_bound, output_tokens=self.settings.speech_output_tokens,
                          audio_ms=20000, speech=True)
            pcm, transcript = bytearray(), ""
            async with self.ws_connect(self.settings.speech_model, key, self.settings.audio_timeout) as ws:
                created = json.loads(await ws.recv())
                if created.get("type") != "session.created":
                    raise ProviderProtocolError("realtime_session_not_created")
                await ws.send(json.dumps({"type": "session.update", "session": {"type": "realtime",
                    "model": self.settings.speech_model, "output_modalities": ["audio"],
                    "audio": {"input": {"turn_detection": None}, "output": {
                        "format": {"type": "audio/pcm", "rate": 24000}, "voice": self.settings.voice}}}}))
                # Wait for acknowledgement before creating a response.
                for _ in range(20):
                    incoming = json.loads(await ws.recv())
                    if incoming.get("type") == "error":
                        raise ProviderProtocolError("realtime_session_error")
                    if incoming.get("type") == "session.updated":
                        break
                else:
                    raise ProviderProtocolError("realtime_session_not_updated")
                await ws.send(json.dumps(event))
                try:
                    for _ in range(2048):
                        incoming = json.loads(await ws.recv())
                        kind = incoming.get("type")
                        if kind == "error":
                            raise ProviderProtocolError("realtime_generation_error")
                        if kind == "response.output_audio.delta":
                            pcm.extend(base64.b64decode(incoming.get("delta", ""), validate=True))
                            if len(pcm) > 960000:
                                raise ProviderProtocolError("speech_audio_too_large")
                        elif kind == "response.output_audio_transcript.done":
                            transcript += incoming.get("transcript", "")
                            if len(transcript) > 4000:
                                raise ProviderProtocolError("speech_transcript_too_large")
                        elif kind == "response.done":
                            response = incoming.get("response", {})
                            await self._check_usage(_usage(response), input_bound, self.settings.speech_output_tokens)
                            if response.get("status") != "completed":
                                raise ProviderProtocolError("speech_incomplete")
                            canonical = lambda value: "".join(c for c in normalized(value) if c.isalnum())
                            if canonical(text) != canonical(transcript):
                                raise ProviderProtocolError("speech_text_mismatch")
                            return SpeechAudio(bytes(pcm))
                    raise ProviderProtocolError("too_many_realtime_events")
                finally:
                    # Cancellation closes the socket; best-effort server cancel first.
                    if cancelled is not None and cancelled.is_set():
                        try:
                            await asyncio.wait_for(ws.send(json.dumps({"type": "response.cancel"})), 0.2)
                        except Exception:
                            pass
        return await self._operation(work, cancelled, self.settings.audio_timeout)

    def synthesize_sync(self, text, cancelled=None):
        return self._run(lambda: self.synthesize(text, cancelled))

    def close(self):
        if self._owns_transport:
            self.transport.close()
        self.budget.close()
