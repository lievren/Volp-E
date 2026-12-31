"""Synthetic facts, fake provider, no microphone or hardware."""
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from volpe.audio_interaction import InteractionGate, ListeningContext
from volpe.config import load_config
from volpe.core import BrainCore
from volpe.memory import MemoryManager
from volpe.memory_dialogue import candidate


class DialogueTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "brain.db"
        config = replace(load_config(Path(__file__).resolve().parents[1] / "config/pi-core.json"),
                         memory_path=self.path, eyes_simulation=True, ai_provider="fake")
        self.core = BrainCore.from_config(config)
        self.addCleanup(self.core.close)
        self.chat = self.core.chat
        self.memory = self.core.memory
        self.now = 0
        self.core.memory_dialogue.clock = lambda: self.now

    def test_offer_confirmation_local_recall_restart(self):
        self.assertIn("oui, je confirme", self.chat("Ma couleur préférée est le bleu.")["text"])
        self.assertFalse(self.memory.facts())
        self.chat("Oui")
        self.assertFalse(self.memory.facts())
        self.chat("Oui, retiens ça !")
        other = MemoryManager(self.path)
        self.addCleanup(other.close)
        self.assertIn("bleu", other.by_key("preference", "couleur").text)
        self.assertIn("bleu", self.chat("Quelle est ma couleur préférée ?")["text"])
        self.assertEqual(self.core.provider.cloud.calls, 0)
        self.assertEqual(self.memory.messages(), [])

    def test_decline_expiry_interruption_and_session_change(self):
        for action in ("non", "expiry", "interrupt", "session", "new topic"):
            self.chat("Mon projet Atlas est en phase de test.")
            if action == "non":
                self.chat("Non merci.")
            elif action == "expiry":
                self.now += 46
            elif action == "interrupt":
                self.core.interrupt()
            elif action == "new topic":
                self.chat("Bonjour")
            self.chat("Oui, retiens ça", voice_generation=3 if action == "session" else None)
            self.assertFalse(self.memory.facts())
            self.assertNotIn("Atlas", json.dumps(self.memory.messages()))

    def test_confirmed_correction_only(self):
        self.chat("Mon projet Atlas est en test")
        self.chat("Oui, retiens ça.")
        first = self.memory.by_key("project", "atlas")
        self.chat("Mon projet Atlas est terminé")
        self.chat("Non")
        self.assertEqual(first, self.memory.by_key("project", "atlas"))
        self.chat("Mon projet Atlas est terminé")
        self.chat("Oui, retiens ça")
        self.assertEqual(self.memory.by_key("project", "atlas").id, first.id)
        self.assertIn("terminé", self.chat("Où en est mon projet Atlas ?")["text"])
        self.assertEqual(len(self.memory.facts()), 1)

    def test_voice_confirmation_visible_in_companion(self):
        with patch.object(self.core.audio, "speak", return_value="spoken") as speak:
            for i, reply in enumerate(("Oui, retiens ça.", "Oui. Retiens ça !",
                                       "Oui… retient sa.", "Oui, je confirme.")):
                project = f"Mon projet Orion{i} en est au montage"
                self.assertTrue(self.core._audio_turn(project))
                self.assertTrue(self.core._audio_turn(reply))
                self.assertIn("noté", speak.call_args.args[0])
                rows = self.core.companion.handle({"action": "list", "offset": 0})["notes"]
                self.assertIn(project, [row["text"] for row in rows])
            self.assertEqual(self.core.provider.cloud.calls, 0)

    def test_ambiguous_confirmation_and_failed_write(self):
        self.chat("Mon projet Orion est prêt")
        self.chat("Oui, retiens ça ?")
        self.assertFalse(self.memory.facts())
        with patch.object(self.memory, "set_project"):
            self.assertIn("pas pu vérifier", self.chat("Oui, retiens ça.")["text"])
        self.chat("Mon projet Orion est prêt")
        self.chat("Oui, retiens ça. Non, finalement.")
        self.assertFalse(self.memory.facts())

    def test_clipped_voice_and_retry(self):
        with patch.object(self.core.audio, "speak", return_value="spoken"):
            for i, reply in enumerate(("Je confirme.", "Oui, je confirme ?", "Oui, je confie.")):
                self.core._audio_turn(f"Mon projet S{i} est prêt")
                self.core._audio_turn(reply)
                if i:
                    self.assertEqual(len(self.memory.facts()), i)
                    self.core._audio_turn("Enregistre ce souvenir.")
                self.assertEqual(len(self.memory.facts()), i + 1)
            self.assertEqual(self.core.provider.cloud.calls, 0)

    def test_retry_does_not_override_no_or_repeat_forever(self):
        for reply in ("Je ne confirme pas", "Oui mais non", "Non merci", "Oui ?"):
            self.chat("Mon projet Orion est prêt")
            self.chat("Oui ?")
            self.chat(reply)
            self.chat("Enregistre ce souvenir")
            self.assertFalse(self.memory.facts())

    def test_probe_and_memory_request(self):
        control = self.core.companion.handle
        ticket = control({"action":"probe_start"})
        with patch.object(self.core.audio, "speak", return_value="spoken"):
            self.core._audio_turn("Peux-tu enregistrer ce souvenir ?")
            self.core._audio_turn("Mon projet Orion, en est à la conception du châssis.")
            self.core._audio_turn("Oui, je confirme.")
        with self.assertRaises(ValueError):
            control({"action":"probe_read","token":"wrong"})
        query = {"action":"probe_read", **ticket}
        rows = control(query)["rows"]
        self.assertEqual([r["source"] for r in rows], ["memory"] * 3)
        self.assertEqual(len(self.memory.facts()), 1)
        with self.assertRaises(ValueError):
            control(query)

    def test_false_cloud_claim(self):
        from volpe.memory_dialogue import unverified_claim
        self.assertTrue(unverified_claim("Le Brain local a enregistré ton souvenir."))
        self.assertTrue(unverified_claim("Je l’ai bien enregistré."))
        self.assertFalse(unverified_claim("Pour enregistrer un fichier, clique ici."))

    def test_corrected_name_and_original_key_share_one_project(self):
        original = self.memory.set_project("estar", "Mon projet eStar est prêt")
        self.memory.update(original.id, "Mon projet ISTAR est prêt")
        for name in ("ISTAR", "eStar", "I-Star", "I STAR"):
            answer = self.chat(f"Où en est mon projet {name} ?")
            self.assertIn("ISTAR", answer["text"])
            self.assertEqual(answer["source"], "memory")
        self.assertIn("ISTAR", self.chat("Mon projet eStar est en test")["text"])
        self.chat("Non")
        self.assertIn("prêt", self.memory.get(original.id).text)
        self.chat("Mon projet ISTAR est en test")
        self.chat("Oui, je confirme")
        self.assertEqual(len(self.memory.list()), 1)
        self.assertEqual(self.memory.get(original.id).text, "Mon projet ISTAR est en test")
        self.assertEqual(self.core.provider.cloud.calls, 0)

    def test_stage_follows_local_recall_only_once(self):
        row = self.memory.set_project("nova", "Mon projet Nova est prêt")
        self.chat("Où en est Nova ?")
        self.assertIn("Nova", self.chat("Il en est au montage.")["text"])
        self.assertEqual(self.memory.get(row.id), row)
        self.chat("Oui, je confirme")
        self.assertIn("montage", self.memory.get(row.id).text)
        for stop in ("expire", "interrupt", "topic"):
            self.chat("Où en est Nova ?")
            if stop == "expire":
                self.now += 91
            elif stop == "interrupt":
                self.core.interrupt()
            else:
                self.chat("Bonjour")
            self.chat("Ce projet est maintenant terminé")
            self.assertIsNone(self.core.memory_dialogue.pending)

    def test_voice_stage_diagnostic_with_corrected_alias(self):
        a = self.memory.set_project("estar", "Mon projet ISTAR est en impression")
        self.memory.set_project("istar", "Mon projet ISTAR est en test")
        control = self.core.companion.handle
        for stage in ("Il en est au montage maintenant.", "Maintenant, il en est au montage.",
                      "Il en est maintenant au montage.", "Ce projet est passé au montage."):
            ticket = control({"action":"probe_start"})
            with patch.object(self.core.audio, "speak", return_value="spoken") as speak:
                self.core._audio_turn("Où en est mon projet eStar ?")
                self.core._audio_turn(stage)
                self.assertIn("fiche que je viens de te lire", speak.call_args.args[0])
                self.core._audio_turn("Non merci")
            rows = control({"action":"probe_read", **ticket})["rows"]
            self.assertEqual([r["detail"] for r in rows[:2]], ["fiche retrouvée", "mise à jour proposée"])
            self.assertEqual(self.memory.get(a.id), a)
        self.assertEqual(self.core.provider.cloud.calls, 0)

    def test_no_project_no_guess_and_no_proposal_on_question(self):
        self.assertIn("De quel projet", self.chat("Il en est au montage maintenant.")["text"])
        self.assertIsNone(self.core.memory_dialogue.pending)
        self.memory.set_project("nova", "Mon projet Nova est prêt")
        self.chat("Où en est Nova ?")
        self.chat("Il en est au montage maintenant ?")
        self.assertIsNone(self.core.memory_dialogue.pending)

    def test_unique_spoken_alias_with_shared_corrected_label(self):
        a = self.memory.set_project("estar", "Mon projet ISTAR est en impression")
        b = self.memory.set_project("istar", "Mon projet ISTAR est en test")
        def offer():
            answer = self.chat("Où en est mon projet eStar ?")
            self.assertIn("impression", answer["text"])
            reply = self.chat("Il en est au montage maintenant.")
            self.assertIn("fiche que je viens de te lire", reply["text"])
            self.assertEqual(reply["source"], "memory")
        offer()
        self.chat("Non merci")
        self.assertEqual(self.memory.get(a.id), a)
        offer()
        self.chat("Oui, je confirme")
        self.assertIn("montage", self.memory.get(a.id).text)
        self.assertEqual(self.memory.get(b.id), b)
        self.assertEqual(len(self.memory.list()), 2)
        self.assertIn("Plusieurs", self.chat("Où en est mon projet ISTAR ?")["text"])
        self.assertEqual(self.core.provider.cloud.calls, 0)

    def test_recalled_project_deleted_before_confirmation(self):
        a = self.memory.set_project("estar", "Mon projet ISTAR est en impression")
        self.chat("Où en est mon projet eStar ?")
        self.chat("Il en est au montage maintenant.")
        self.memory.delete(a.id)
        self.assertIn("changé", self.chat("Oui, je confirme")["text"])
        self.assertFalse(self.memory.facts())

    def test_paired_primary_and_alias_do_not_merge_history(self):
        a = self.memory.set_project("estar", "Mon projet ISTAR est au montage")
        b = self.memory.set_project("istar", "Mon projet ISTAR est en impression")
        control = self.core.companion.handle
        listing = dict(action="list",offset=0)
        self.assertEqual([n["matches"] for n in control(listing)["notes"]], [2,2])
        command = dict(action="route_project", id=a.id, version=a.updated_at,
                       aliases=["eStar", "Histar"], primary=True, confirm=True)
        for invalid in (dict(confirm=False),dict(aliases=[" "]),dict(aliases=["a"]*7)):
            with self.assertRaises(ValueError):
                control({**command, **invalid})
        self.assertTrue(control(dict(command,version=-1))["conflict"])
        self.assertFalse(self.memory.project_aliases())
        control(command)
        self.assertEqual(self.memory.get(b.id),b)
        self.assertEqual(self.memory.get(a.id),a)
        self.assertEqual(sum(n["primary"] for n in control(listing)["notes"]),1)
        other = MemoryManager(self.path)
        self.addCleanup(other.close)
        self.assertEqual(other.project_aliases()["istar"],a.id)
        for name in ("ISTAR","Histar","eStar"):
            self.assertIn("montage", self.chat(f"Où en est mon projet {name} ?")["text"])
            self.assertEqual([r["text"] for r in self.memory.context(name)], [a.text])
        self.chat("Mon projet Histar est en test")
        self.chat("Non")
        self.assertEqual(self.memory.get(a.id),a)
        self.chat("Mon projet Histar est en test")
        self.chat("Oui, je confirme")
        self.assertEqual(self.memory.get(a.id).text,"Mon projet ISTAR est en test")
        self.assertEqual(self.memory.get(b.id),b)
        self.memory.delete(a.id)
        self.assertFalse(other.project_aliases())

    def test_collision_and_deleted_offer(self):
        first = self.memory.set_project("a-b", "Mon projet A-B est prêt")
        second = self.memory.set_project("ab", "Mon projet AB est terminé")
        self.assertIn("Plusieurs", self.chat("Mon projet AB est en test")["text"])
        self.chat("Oui, je confirme")
        self.assertEqual(len(self.memory.list()), 2)
        self.memory.delete(second.id)
        self.chat("Mon projet AB est en test")
        self.memory.delete(first.id)
        self.chat("Oui, je confirme")
        self.assertFalse(self.memory.facts())

    def test_context_does_not_copy_old_topic_into_unrelated_request(self):
        self.memory.set_project("orion", "Châssis assemblé")
        self.assertTrue(self.memory.context("Et ensuite ?", previous="Projet Orion"))
        self.assertFalse(self.memory.context("Quel temps fait-il ?", previous="Projet Orion"))

    def test_voice_failure_never_arms_confirmation(self):
        with patch.object(self.core.audio, "speak", return_value="error"):
            self.chat("Je préfère les oranges", speak=True)
        self.chat("Oui, retiens ça")
        self.assertFalse(self.memory.facts())

    def test_topic_and_followup_preserve_relevant_older_project(self):
        self.memory.set_project("atlas", "Moteur monté")
        for i in range(26):
            self.memory.set_project("autre" + str(i), "Mon projet Autre état " + str(i))
        self.core.provider.reply = Mock(return_value="Bien reçu")
        for question in ("Parlons du projet Atlas", "Et ensuite ?"):
            self.chat(question)
            prompt = self.core.provider.reply.call_args.args[0]
            self.assertIn("Moteur monté", prompt[1]["content"])
            self.assertNotIn("Autre état", prompt[1]["content"])
            self.assertIn("complice", prompt[0]["content"])
        self.assertEqual(self.memory.context("Météo demain"), [])

    def test_explicit_session_still_requires_attention(self):
        gate = InteractionGate()
        context = ListeningContext(1, 1, True, True, False, "explicit-test-3")
        phrase = "Ma couleur préférée est le bleu"
        self.assertEqual(gate.decide(phrase, context, 1), "probably_addressed")
        self.assertNotEqual(gate.decide(phrase, replace(context, person_count=2), 1), "probably_addressed")
        self.assertNotEqual(gate.decide(phrase, replace(context, interlocutor_id="x"), 1), "probably_addressed")

    def test_companion_after_pause(self):
        gate = InteractionGate()
        ctx = ListeningContext(1, 1, True, True, False, "explicit-test-3")
        gate.accept(ctx, 1)
        fresh = replace(ctx, observed_at=30)
        for phrase in ("Pourquoi le ciel est bleu ?", "Sept plus huit", "Non merci.", "Et demain ?"):
            self.assertEqual(gate.decide(phrase, fresh, 30), "probably_addressed")
            self.assertEqual(gate.decide(phrase, ctx, 30), "uncertain_context")
            self.assertEqual(gate.decide(phrase, replace(fresh, other_conversation=True), 30), "uncertain_context")
        self.assertNotEqual(gate.decide("...", fresh, 30), "probably_addressed")
        self.assertEqual(gate.decide("Et demain ?", replace(fresh, interlocutor_id="person"), 30), "uncertain_addressee")

    def test_project_stage_and_masculine_preference(self):
        self.chat("Mon projet Atlas en est au montage")
        self.chat("Oui, retiens ça.")
        self.assertIn("montage", self.chat("Où en est mon projet Atlas ?")["text"])
        self.chat("Mon jeu préféré est Portal")
        self.chat("Oui, retiens ça.")
        self.assertIn("Portal", self.chat("Quel est mon jeu préféré ?")["text"])

    def test_ordinary_questions_are_not_proposals(self):
        for value in ("Je préfère que tu parles doucement", "Je préfère ne pas enregistrer",
                      "Mon projet Atlas est prêt ?", "Mon projet secret est terminé",
                      "Je préfère un mot de passe différent", "J’adore ça, et toi ?"):
            self.assertIsNone(candidate(value), value)
