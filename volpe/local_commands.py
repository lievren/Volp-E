"""Exact local intentions. Neither a model response nor arbitrary text is executable."""

import re
from .behavior import normalized


COMMANDS = {
    "test de voix longue": "long_voice_test",
    "arrête les yeux": "eyes_stop", "peux tu arrêter les yeux": "eyes_stop",
    "démarre les yeux": "eyes_start", "peux tu démarrer les yeux": "eyes_start",
    "cligne des yeux": "eyes_blink", "peux tu cligner des yeux": "eyes_blink",
    "mode repos": "eyes_idle", "mode interaction": "eyes_interaction",
    "mode silencieux": "silent", "désactive les initiatives": "initiatives_off",
    "active les initiatives": "initiatives_on", "coupe le microphone": "microphone_off",
    "peux tu couper le microphone": "microphone_off",
    "quel est ton état réseau": "network_status",
}

LONG_VOICE_TEST = (
    "Je vais maintenant parler un peu plus longtemps, pour vérifier que ma voix ne s'arrête pas au milieu d'une phrase. "
    "Pendant cet essai, tu peux observer les petits mouvements de ma bouche. "
    "Ils suivent le son que je produis et reviennent au repos quand je me tais. "
    "Cette phrase est préparée directement sur le Raspberry, sans appel au service de conversation. "
    "Je garde le même volume et le même débit. "
    "Voilà, nous arrivons tranquillement à la fin de cet essai, "
    "et je peux maintenant terminer ma dernière phrase sans être interrompu."
)


def canonical(text):
    return re.sub(r"\s+", " ", normalized(text).replace("-", " ")).strip(" .!?…")


_INTENTS = {canonical(text): intent for text, intent in COMMANDS.items()}


def command_intent(text):
    return _INTENTS.get(canonical(text)) if isinstance(text, str) else None
