"""Short-lived French memory offers. Only the user's next turn can confirm."""
import re
import sqlite3
from dataclasses import dataclass
from .behavior import normalized


@dataclass(frozen=True)
class Note:
    kind: str
    key: str
    value: str


def phrase(text):
    return " ".join(text.replace("’", "'").split()).strip(" .!…")


def candidate(text):
    """Accept simple statements, never extract embedded requests or questions."""
    text = phrase(text)
    if len(text) > 160 or re.search(r"[!?;:.@]", text):
        return None
    if re.search(r"\b(?:mot de passe|code secret|cle api|carte bancaire|adresse|telephone|identifiant|token|secret|oublie|ne retiens pas)\b",
                 normalized(text)):
        return None
    like = re.fullmatch(r"(?:ma|mon) ([\w -]{2,40}?) pr[ée]f[ée]r[ée]e? (?:est|c'est) (.+)", text, re.I)
    if like:
        return Note("preference", normalized(like[1]), text)
    like = re.fullmatch(r"(?:je pr[ée]f[èe]re|j'aime(?: beaucoup)?|j'adore) (.+)", text, re.I)
    if like and normalized(like[1]) not in {"ca", "bien", "beaucoup", "mieux", "pas"} and not (
            normalized(like[1]).startswith(("que ", "ne pas ", "pas ", "qu'", "quand tu ", "ta reponse"))):
        return Note("preference", "goût " + normalized(like[1])[:80], text)
    project = re.fullmatch(r"mon projet ([\w -]{1,40}?) (?:en est|est) (.+)", text, re.I)
    if project:
        return Note("project", normalized(project[1]), text)
    project = re.fullmatch(r"je travaille sur (?:le |mon )?projet (.{1,60})", text, re.I)
    if project:
        return Note("project", normalized(project[1]), text)
    return None


def recall_key(text):
    q = normalized(phrase(text).rstrip(" ?"))
    match = re.fullmatch(r"quel(?:le)? est (?:ma|mon) ([\w -]{2,40}?) preferee?", q)
    if match:
        return "preference", match[1]
    match = re.fullmatch(r"ou en est (?:mon|le) projet ([\w -]{1,60})", q)
    if match:
        return "project", match[1]
    return None


def decision(text):
    return " ".join(normalized(phrase(text)).replace(",", " ").replace("-", " ").split())


YES = {"oui retiens ca", "oui retiens le", "oui memorise ca", "oui tu peux le retenir"}
NO = {"non", "non merci", "non ne retiens pas", "non ne retiens pas ca", "laisse tomber"}


class MemoryDialogue:
    def __init__(self, memory, clock):
        self.memory, self.clock = memory, clock
        self.pending = None

    def clear(self):
        self.pending = None

    def offer(self, note, scope):
        # Start the delay after speech playback, not before it.
        self.pending = (note, scope, self.clock() + 45)

    def handle(self, text, scope, explicit):
        pending, self.pending = self.pending, None
        reply = decision(text)
        if pending and pending[1] == scope and self.clock() < pending[2]:
            if reply in YES:
                return self.save(pending[0]), None
            if reply in NO:
                return "D’accord, je ne garde pas cette information.", None
            if reply in {"oui", "d'accord", "ok"}:
                return "Pour confirmer, dis « oui, retiens ça ».", pending[0]
        if reply in YES:
            return "Je n’ai plus de proposition en attente. Redis-moi ce que tu veux retenir.", None

        if explicit:
            note = candidate(explicit[0])
            if note:
                return self.save(note), None
            stored = self.memory.remember(*explicit)
            return ("D’accord, je m’en souviendrai." if stored else "Je m’en souvenais déjà."), None

        key = recall_key(text)
        if key:
            entry = self.memory.by_key(*key)
            if entry:
                return f"Tu m’as dit « {entry.text} ».", None
            # Older explicit facts can still be used by the ordinary dialogue.
            return None, None

        note = candidate(text)
        if not note:
            return None, None
        old = self.memory.by_key(note.kind, note.key)
        if old and normalized(old.text) == normalized(note.value):
            return "Ça, je m’en souviens déjà.", None
        if old and normalized(note.value).startswith("je travaille sur "):
            return None, None
        action = "Je mets ma note à jour" if old else "Je le retiens pour la prochaine fois"
        return f"« {phrase(text)} ». {action} ? Dis « oui, retiens ça » ou « non ».", note

    def save(self, note):
        try:
            write = self.memory.set_project if note.kind == "project" else self.memory.set_preference
            write(note.key, note.value)
        except (ValueError, sqlite3.IntegrityError):
            return "Je n’ai pas pu enregistrer cette note. Peux-tu la préciser ?"
        return "C’est noté pour la prochaine fois."
