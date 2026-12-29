"""Short-lived French memory offers. Only the user's next turn can confirm."""
import logging
import re
import sqlite3
from dataclasses import dataclass, replace
from .behavior import normalized


@dataclass(frozen=True)
class Note:
    kind: str
    key: str
    value: str
    retry: bool = False
    revision: tuple = ()
    recalled: bool = False


def phrase(text):
    return " ".join(text.replace("’", "'").split()).strip(" .!…")


def unverified_claim(text):
    return bool(re.search(
        r"\b(?:brain local|(?:j'ai|je l'ai|on a|il a|a ete|c'est|bien|deja|je viens de) "
        r"(?:(?:bien|deja|correctement|ete) )?(?:enregistr|memorise|sauvegard|retenu|note en memoire)|"
        r"(?:enregistr|memorise|sauvegard)\w* (?:dans|en) (?:ma |la )?memoire|je m'en souviendrai)",
        normalized(text)))


def candidate(text):
    """Accept simple statements, never extract embedded requests or questions."""
    text = re.sub(r"^(?:volp[- ]?e|volpi)[, !]+", "", phrase(text), flags=re.I)
    text = re.sub(r",\s+(?=en est |est )", " ", text, flags=re.I)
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


def project_label(text):
    match = re.fullmatch(r"mon projet ([\w -]{1,40}?) (?:en est|est) .+", text, re.I)
    if not match:
        match = re.fullmatch(r"je travaille sur (?:le |mon )?projet (.{1,60})", text, re.I)
    return match[1] if match else None


def project_id(name):
    return re.sub(r"[\s-]+", "", normalized(name))


def resolve_project(memory, name):
    """A corrected display name and the original key identify the same row."""
    target = project_id(name)
    preferred = memory.project_aliases().get(target)
    if preferred is not None:
        row = memory.get(preferred)
        if row and row.kind == "project" and row.subject == "user" and row.key:
            return row
    found = None
    for offset in range(0, memory.max_items, 100):
        rows = memory.list(kind="project", subject="user", limit=100, offset=offset)
        for row in rows:
            if not row.key or not target:
                continue
            label = project_label(row.text) or row.key
            if target in (project_id(row.key), project_id(label)):
                if found:
                    raise ValueError("ambiguous project")
                found = row
        if len(rows) < 100:
            break
    return found


def recall_key(text):
    q = normalized(phrase(text).rstrip(" ?"))
    q = re.sub(r"^(?:volp[- ]?e|volpi|dis-moi|peux-tu me dire)[, :]+", "", q)
    q = re.sub(r"[, ]+s'il te plait$", "", q)
    q = re.sub(r"^ou en est[, ]+(?:mon|le) projet[, :]+", "ou en est mon projet ", q)
    match = re.fullmatch(r"quel(?:le)? est (?:ma|mon) ([\w -]{2,40}?) preferee?", q)
    if match:
        return "preference", match[1]
    match = re.fullmatch(r"(?:ou en est|ou en suis-je avec|quel est le statut de) (?:(?:mon|le) projet )?([\w -]{1,60})", q)
    if match:
        return "project", match[1]
    return None


def stage_statement(text):
    """Keep a stage assertion distinct from a question or a prediction."""
    value = phrase(text)
    if re.search(r"[?;:.]", value):
        return None
    value = re.sub(r"^(?:maintenant|actuellement|en fait|alors)[, ]+", "", value, flags=re.I)
    match = re.fullmatch(
        r"(?:il|ce projet|le projet)[, ]+(?:en est|est maintenant|est actuellement|est passé)"
        r"[, ]+(?:(?:maintenant|actuellement)[, ]+)?((?:au|aux|à|en) .+)", value, re.I)
    if not match:
        other = re.fullmatch(r"(?:il|ce projet) (en est .+|est maintenant .+)", value, re.I)
        return other[1] if other else None
    return "en est " + re.sub(r"[, ]+(?:maintenant|actuellement)$", "", match[1], flags=re.I)


def decision(text):
    # Speech recognition can split the confirmation into two sentences.
    return re.sub(r"[\s,.!…:;\-‐‑–—]+", " ", normalized(phrase(text)).strip('«»"“” ')).strip()


SCOPED = {"je confirme", "enregistre ce souvenir", "confirme l'enregistrement", "je confirme l'enregistrement",
          "oui je confirme l'enregistrement", "oui confirme", "retiens ca", "retient ca"}
YES = {"oui tu peux le retenir", "oui je confirme", "oui enregistre ce souvenir"}
YES.update(f"oui {verb} {obj}" for verb in ("retiens", "retient", "memorise", "enregistre")
           for obj in ("ca", "sa", "le"))
NO = {"non", "non merci", "non ne retiens pas", "non ne retiens pas ca", "laisse tomber"}


class MemoryDialogue:
    def __init__(self, memory, clock):
        self.memory, self.clock = memory, clock
        self.clear()

    def clear(self):
        self.pending = None
        self.topic = None
        self.diagnostic = ""

    def offer(self, note, scope):
        # Start the delay after speech playback, not before it.
        self.pending = (note, scope, self.clock() + 45)

    def handle(self, text, scope, explicit):
        pending, self.pending = self.pending, None
        topic, self.topic = self.topic, None
        self.diagnostic = "suite non reconnue" if topic else ""
        reply = decision(text)
        if pending:
            affirmative = reply in YES or reply in SCOPED
            result = ("session_changed" if pending[1] != scope else
                      "expired" if self.clock() >= pending[2] else
                      "confirmed" if affirmative else "declined" if reply in NO else "other")
            logging.getLogger(__name__).info("memory_offer result=%s", result)
        if pending and pending[1] == scope and self.clock() < pending[2]:
            if affirmative:
                return self.save(pending[0]), None
            if reply in NO or re.match(r"^(?:non|annule|oublie ca|je refuse|je ne confirme pas)\b", reply):
                return "D’accord, je ne garde pas cette information.", None
            # One local retry for a clipped or ambiguous confirmation. Never
            # treat a fuzzy match as consent, or keep an offer across topics.
            if not explicit and len(reply.split()) <= 7 and re.match(
                    r"^(?:oui|ouais|ok|d'accord|(?:je )?confirm\w*|retiens?|retient|enregistr\w*|memorise)\b", reply):
                note = pending[0]
                if note.retry or re.search(r"\b(?:non|pas|jamais|annule|aucun|rien|refuse|plus)\b", reply):
                    return "Je n’ai rien enregistré.", None
                return ("Je n’ai pas compris ton choix. Pour garder cette note, dis « enregistre ce souvenir » ou « non ».",
                        replace(note, retry=True))
        if reply in YES or reply in {"enregistre ce souvenir", "je confirme"}:
            return "Je n’ai plus de proposition en attente. Redis-moi ce que tu veux retenir.", None

        if explicit:
            note = candidate(explicit[0])
            if note and note.kind != "project":
                return self.save(note), None
            if not note:
                stored = self.memory.remember(*explicit)
                return ("D’accord, je m’en souviendrai." if stored else "Je m’en souvenais déjà."), None

        key = recall_key(text)
        if key:
            try:
                entry = resolve_project(self.memory, key[1]) if key[0] == "project" else self.memory.by_key(*key)
            except ValueError:
                self.diagnostic = "plusieurs fiches possibles"
                return "Plusieurs projets correspondent. Peux-tu préciser le nom dans Companion ?", None
            if entry:
                if entry.kind == "project":
                    self.diagnostic = "fiche retrouvée"
                    self.topic = (scope, self.clock() + 90, entry.id, entry.updated_at)
                return f"Tu m’as dit « {entry.text} ».", None
            # Older explicit facts can still be used by the ordinary dialogue.
            self.diagnostic = "aucune fiche correspondante"
            return None, None

        recalled = None
        note = candidate(explicit[0] if explicit else text)
        if not note and not explicit:
            stage = stage_statement(text)
            if stage and (not topic or scope != topic[0] or self.clock() >= topic[1]):
                if topic or re.search(r"\b(?:montage|assemblage|impression|conception|prototype|construction)\b", stage, re.I):
                    self.diagnostic = "référence expirée" if topic else "aucun projet actif"
                    return "De quel projet parles-tu ? Redis-moi son nom et sa nouvelle étape dans la même phrase.", None
                return None, None
            if stage:
                entry = self.memory.get(topic[2])
                if entry and entry.updated_at == topic[3] and entry.kind == "project":
                    label = project_label(entry.text) or entry.key
                    if label:
                        note = candidate(f"Mon projet {label} {stage}")
                        if note and note.kind == "project" and note.key == normalized(label):
                            # The spoken alias already resolved to one specific row.
                            # Its corrected display name need not be unique.
                            recalled = entry
                            note = replace(note, recalled=True)
                            self.diagnostic = "étape reconnue"
                        else:
                            return "Je ne peux pas identifier la fiche à modifier. Peux-tu préciser le projet ?", None
                else:
                    self.diagnostic = "fiche modifiée ou supprimée"
                    return "La fiche a changé. Redemande-moi où en est le projet.", None
        if not note and re.search(
                r"\b(?:enregistre[rz]?|memorise[rz]?|sauvegarde[rz]?|retenir|retiens|garde[rz]?)\s+"
                r"(?:(?:moi|bien|donc|aussi) )?(?:ce souvenir|ca\b|cela\b|cette (?:info|note)|en memoire|dans (?:ta|la) memoire)"
                r"|\b(?:ce souvenir|cette note) (?:a ete |est )?(?:bien )?(?:enregistr|memorise|sauvegard)", reply):
            return "Je n’ai rien enregistré. Redis-moi la phrase en commençant par mon projet ou ma couleur préférée.", None
        if not note:
            return None, None
        if note.kind == "project":
            try:
                old = recalled or resolve_project(self.memory, note.key)
            except ValueError:
                return "Plusieurs projets correspondent. Je n’ai rien modifié.", None
            if old:
                label = project_label(old.text)
                spoken = project_label(note.value)
                value = note.value
                if label and spoken:
                    start = value.casefold().index("projet ") + len("projet ")
                    value = value[:start] + label + value[start + len(spoken):]
                note = replace(note, key=old.key, value=value, revision=(old.id, old.updated_at, old.text))
            if explicit:
                return self.save(note), None
        else:
            old = self.memory.by_key(note.kind, note.key)
        if old and normalized(old.text) == normalized(note.value):
            self.diagnostic = "étape déjà enregistrée"
            return "Ça, je m’en souviens déjà.", None
        if old and normalized(note.value).startswith("je travaille sur "):
            return None, None
        action = "Je mets ma note à jour" if old else "Je le retiens pour la prochaine fois"
        if note.recalled:
            action = "Je mets à jour la fiche que je viens de te lire"
            self.diagnostic = "mise à jour proposée"
        return f"« {note.value} ». {action} ? Dis « oui, je confirme » ou « non ».", note

    def save(self, note):
        try:
            write = self.memory.set_project if note.kind == "project" else self.memory.set_preference
            if note.kind == "project":
                current = (self.memory.get(note.revision[0]) if note.recalled or note.revision
                           else resolve_project(self.memory, project_label(note.value) or note.key))
                revision = (current.id, current.updated_at, current.text) if current else ()
                if revision != note.revision:
                    return "La fiche a changé. Je n’ai rien modifié."
            write(note.key, note.value)
            saved = self.memory.by_key(note.kind, note.key)
            if not saved or saved.text != note.value:
                return "Je n’ai pas pu vérifier cette note dans ma mémoire."
        except (ValueError, sqlite3.Error):
            return "Je n’ai pas pu enregistrer cette note. Peux-tu la préciser ?"
        return "C’est noté pour la prochaine fois."
