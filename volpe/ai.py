"""Provider contract and optional HTTPS JSON gateway with bounded fallback."""

import json
import os
import time
from typing import Protocol
from urllib.request import Request, build_opener, HTTPRedirectHandler

from .ai_types import AIReply, AsyncAIProvider, TurnCancelled
from .offline import OfflineController, ServiceOffline


class AIProvider(AsyncAIProvider, Protocol):
    def reply(self, messages):
        """Synchronous bridge: AIReply for native providers, text for legacy adapters."""
        ...


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Do not forward the Authorization header to another endpoint.
        return None


class CloudProvider:
    """Gateway POST {messages: [{role, content}]} -> {text: str}.

    The gateway is provider-neutral. A vendor adapter is required when its
    native API has another schema. No vendor SDK or local model is loaded.
    """

    def __init__(self, config, opener=None):
        self.config = config
        self.opener = opener or build_opener(NoRedirect()).open

    def reply(self, messages):
        key = os.environ.get(self.config.cloud_key_env, "")
        if not key:
            raise RuntimeError("cloud credential unavailable")
        request = Request(self.config.cloud_url,
                          data=json.dumps({"messages": messages}).encode("utf-8"),
                          headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
                          method="POST")
        with self.opener(request, timeout=self.config.cloud_timeout) as response:
            body = response.read(65537)
        if len(body) > 65536:
            raise ValueError("cloud response too large")
        data = json.loads(body)
        text = data.get("text") if isinstance(data, dict) else None
        if not isinstance(text, str) or not text.strip() or len(text) > 2000:
            raise ValueError("invalid cloud response")
        return text.strip()


class OfflineProvider:
    def reply(self, messages):
        text = messages[-1]["content"].casefold()
        if any(word in text for word in ("bonjour", "salut")):
            return "Salut ! Je suis là."
        if "bonne nuit" in text:
            return "Bonne nuit ! Dors bien."
        return "Je reste avec toi en mode local. Ma conversation est limitée pour le moment."


class ProviderRouter:
    def __init__(self, cloud=None, retry_seconds=30, clock=time.monotonic, controller=None):
        self.cloud = cloud
        self.offline = OfflineProvider()
        self.retry_seconds = retry_seconds
        self.clock = clock
        self.retry_at = 0
        self.mode = "offline"
        self.cancel_event = None
        self.last_expression = None
        self.controller = controller or OfflineController(cloud is not None, retry_seconds=retry_seconds, clock=clock)

    def reply(self, messages, *, speech=None):
        self.last_expression = None
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise TurnCancelled("turn_interrupted")
        if self.cloud:
            try:
                def request(token):
                    if speech is not None:
                        return self.cloud.reply_progressive(messages, speech, cancelled=token)
                    if getattr(self.cloud, "cancellable", False) is True:
                        return self.cloud.reply(messages, cancelled=token)
                    return self.cloud.reply(messages)
                answer = self.controller.call("text", request, self.cancel_event)
                if self.cancel_event is not None and self.cancel_event.is_set():
                    raise TurnCancelled("turn_interrupted")
                self.mode = "fake" if getattr(self.cloud, "source_name", "") == "fake" else "cloud"
                if isinstance(answer, AIReply):
                    self.last_expression = answer.expression
                    return answer.text
                return answer
            except TurnCancelled:
                raise
            except ServiceOffline as exc:
                self.retry_at = self.clock() + self.retry_seconds
                if str(exc) == 'response_length_limit':
                    self.mode = 'offline'
                    return "Ma réponse a atteint sa limite de longueur. Je peux reprendre plus brièvement."
                state = self.controller.snapshot()['channels']['text']
                if state['reason'] == 'budget':
                    self.mode = 'offline'
                    if state.get('detail') == 'request_rate_limit':
                        return "Petite pause : la limite de requêtes par minute est atteinte. Tu pourras réessayer dans quelques instants."
                    return "Une limite de consommation du service est atteinte. Les fonctions locales restent disponibles."
        self.mode = "offline"
        return self.offline.reply(messages)

    def close(self):
        self.controller.close()
        if self.cloud is not None:
            close = getattr(self.cloud, "close", None)
            if callable(close):
                close()


def provider_from_config(config):
    selected = config.ai_provider
    if selected == "auto":
        selected = "gateway" if config.cloud_url else "offline"
    if selected == "openai":
        from .ai_budget import UsageBudget
        from .openai_provider import OpenAIProvider
        path = config.ai_budget_path or config.memory_path.parent / "ai-usage.sqlite3"
        cloud = OpenAIProvider(config.openai, UsageBudget(path, config.openai))
    elif selected == "fake":
        from .fake_provider import FakeProvider
        cloud = FakeProvider()
    else:
        cloud = CloudProvider(config) if selected == "gateway" else None
    controller = OfflineController(cloud is not None, retry_seconds=config.cloud_retry_seconds,
                                   settings=config.offline,
                                   enabled_channels=("text",) + (("stt",) if selected in {"openai", "fake"} and config.openai.stt_enabled else ())
                                   + (("tts",) if selected in {"openai", "fake"} and config.openai.tts_enabled else ()))
    return ProviderRouter(cloud, config.cloud_retry_seconds, controller=controller)
