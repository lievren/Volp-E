"""Deterministic decisions. Sensor truth and hardware never depend on an LLM."""

import json
import random
import re
import unicodedata
from collections import deque
from pathlib import Path

from .ai_types import FACIAL_INTENTS
from .behavior_runtime import BehaviorRuntime


def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold().replace("’", "'")) if unicodedata.category(c) != "Mn")


class BehaviorEngine(BehaviorRuntime):
    def __init__(self, phrases_path, *, settings=None, initiative_phrases_path=None,
                 clock=None, wall_clock=None, rng=None):
        initiative_phrases_path = initiative_phrases_path or Path(__file__).resolve().parents[1] / "config" / "behavior_phrases.json"
        initiatives = json.loads(initiative_phrases_path.read_text(encoding="utf-8"))
        from .behavior_runtime import PRIORITIES
        if not isinstance(initiatives, dict) or set(initiatives) != set(PRIORITIES):
            raise ValueError("invalid initiative phrase bank")
        for templates in initiatives.values():
            if not isinstance(templates, list) or not 1 <= len(templates) <= 20:
                raise ValueError("invalid initiative templates")
            for template in templates:
                if not isinstance(template, str) or len(template) > 300 or "{topic}" not in template:
                    raise ValueError("initiative template must reference its confirmed topic")
                template.format(topic="test")
        options = {"settings": settings, "initiative_phrases": initiatives, "rng": rng}
        if clock is not None:
            options["clock"] = clock
        if wall_clock is not None:
            options["wall_clock"] = wall_clock
        super().__init__(**options)
        self.phrases = json.loads(phrases_path.read_text(encoding="utf-8"))
        if not isinstance(self.phrases, dict):
            raise ValueError("invalid phrase bank")
        self.recent = deque(maxlen=5)

    def phrase(self, category):
        """Reuse the personal phrase bank, avoiding repeats when possible."""
        values = self.phrases.get(category, [])
        candidates = [v for v in values if isinstance(v, str) and v.strip()] if isinstance(values, list) else []
        if not candidates:
            return ""
        fresh = [v for v in candidates if v not in self.recent]
        answer = random.choice(fresh or candidates)
        self.recent.append(answer)
        return answer

    def memory_command(self, text):
        match = re.match(r"^(?:souviens[\s-]*toi que|retiens que|retient que|memorise que|n'oublie pas que|garde en memoire que)\s+", normalized(text))
        if not match:
            return None
        # Locate the separator in the original string to preserve accents.
        value = re.split(r"\bque\s+", text, maxsplit=1, flags=re.IGNORECASE)[-1].strip()
        lower = normalized(value)
        subject = "volpe" if lower.startswith(("tu ", "ton ", "ta ", "tes ", "volp-e ", "volpi ")) else "user" if lower.startswith(("je ", "j'", "mon ", "ma ", "mes ", "moi ")) else "general"
        return value, subject

    def sensor_answer(self, text, context):
        question = normalized(text)
        if not any(word in question for word in ("tu me vois", "me vois-tu", "tu vois quelqu", "vois-tu quelqu", "tu detectes quelqu", "detectes-tu quelqu", "tu detectes une personne", "tu vois une personne")):
            return None
        detected = context.get("person", {}).get("detected")
        if detected is True:
            return "Oui, je détecte une personne devant moi."
        if detected is False:
            return "Non, je ne détecte personne devant moi pour l'instant."
        return "Je n'ai pas de mesure récente de ma caméra pour le moment."

    def apply_expression_intent(self, expression, eyes, cancelled=None):
        """One allowlisted intention, no START, mode change, pulse or servo channel."""
        if expression not in FACIAL_INTENTS:
            raise ValueError("unsupported behavioral expression")
        if cancelled is not None and cancelled.is_set():
            return "interrupted"
        # A model cannot start an inactive controller or restore actuation after USB reset.
        if eyes.status not in {"connected", "simulated"} or eyes.firmware_mode not in {"IDLE", "INTERACTION", 'TRACKING'}:
            return "not_ready"
        return eyes.expression(expression)
