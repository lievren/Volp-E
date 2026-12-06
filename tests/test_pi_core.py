"""Foundation tests run without a Pi, credentials, network, or serial hardware."""

import io
import json
import os
import subprocess
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from volpe.ai import CloudProvider, ProviderRouter
from volpe.api import CoreServer
from volpe.audio import AudioManager
from volpe.config import Config, load_config
from volpe.core import BrainCore, BusyError
from volpe.eyes import EyesController
from volpe.memory import MemoryManager


ROOT = Path(__file__).resolve().parents[1]


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = replace(load_config(ROOT / "config/pi-core.json"),
                              memory_path=Path(self.tmp.name) / "memory.sqlite3", port=0)
        self.core = BrainCore.from_config(self.config)
        self.addCleanup(self.core.close)

    def test_offline_without_pc(self):
        with patch("volpe.ai.build_opener", side_effect=AssertionError("no network")):
            result = self.core.chat("Bonjour")
        self.assertEqual(result["source"], "offline")
        self.assertEqual(self.core.health()["state"], "idle")
        self.assertEqual(self.core.health()["stt"], "not_configured")

    def test_memory_survives_restart_and_preserves_owner(self):
        answer = self.core.chat("Souviens-toi que mon jeu préféré est Portal")
        self.assertEqual(answer["source"], "memory")
        other = MemoryManager(self.config.memory_path)
        try:
            self.assertEqual(other.facts(), [{"text": "mon jeu préféré est Portal", "subject": "user"}])
        finally:
            other.close()
        self.core.chat("Mémorise que tu es Volp-E")
        self.assertEqual(self.core.memory.facts()[-1]["subject"], "volpe")
        self.core.chat("Souviens-toi que mon jeu préféré est Portal")
        self.assertEqual(len(self.core.memory.facts()), 2)

    def test_explicit_memory_variants(self):
        for command in ("Retiens", "Mémorise", "N’oublie pas", "Garde en mémoire"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.core.behavior.memory_command(command + " que je construis un robot"))

    def test_sensor_truth_bypasses_ai_and_expires(self):
        self.core.provider.reply = Mock(side_effect=AssertionError("AI must not arbitrate sensors"))
        now = [0.0]
        self.core.clock = lambda: now[0]
        self.assertIn("pas de mesure", self.core.chat("Tu me vois ?")["text"])
        self.core.observe_presence(True)
        self.assertTrue(self.core.chat("Tu me vois ?")["text"].startswith("Oui"))
        self.core.observe_presence(False)
        self.assertTrue(self.core.chat("Tu me vois ?")["text"].startswith("Non"))
        now[0] = 3
        self.assertIn("pas de mesure", self.core.chat("Tu me vois ?")["text"])

    def test_history_bounded_and_current_context_after_history(self):
        for _ in range(15):
            self.core.chat("Bonjour")
        self.assertEqual(len(self.core.memory.messages()), 12)
        self.core.provider.reply = Mock(return_value="D'accord.")
        self.core.chat("Parlons du robot")
        messages = self.core.provider.reply.call_args.args[0]
        self.assertIn("État capteur actuel", messages[-2]["content"])
        self.assertEqual(messages[-1]["role"], "user")

    def test_concurrent_chat_rejected_and_priority(self):
        entered, release = threading.Event(), threading.Event()
        def slow(messages):
            entered.set()
            release.wait(2)
            return "Réponse"
        self.core.provider.reply = slow
        thread = threading.Thread(target=self.core.chat, args=("Question",))
        thread.start()
        try:
            self.assertTrue(entered.wait(1))
            with self.assertRaises(BusyError):
                self.core.chat("Autre question")
            self.assertEqual(self.core.autonomous_phrase("face_close"), "")
        finally:
            release.set()
            thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(self.core.autonomous_phrase("face_close"), "")

    def test_audio_error_does_not_break_text_or_leave_state_busy(self):
        self.core.audio.speak = Mock(side_effect=FileNotFoundError())
        result = self.core.chat("Bonjour", speak=True)
        self.assertEqual(result["audio"], "error")
        self.assertTrue(result["text"])
        self.assertEqual(self.core.state, "idle")

    def test_exception_releases_conversation_lock(self):
        self.core.memory.record_turn = Mock(side_effect=OSError())
        with self.assertRaises(OSError):
            self.core.chat("Bonjour")
        self.assertEqual(self.core.state, "idle")
        self.assertTrue(self.core._conversation.acquire(False))
        self.core._conversation.release()

    def test_personal_phrases_reused_without_repeat(self):
        bank = self.core.behavior.phrases["face_close"]
        first = self.core.behavior.phrase("face_close")
        self.assertIn(first, bank)
        self.assertNotEqual(first, self.core.behavior.phrase("face_close"))

    def test_http_chat_health_and_invalid_payloads(self):
        server = CoreServer(("127.0.0.1", 0), self.core)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        base = "http://127.0.0.1:" + str(server.server_port)
        try:
            with urlopen(base + "/health", timeout=2) as response:
                self.assertTrue(json.load(response)["ok"])
            # A sustained local detector must not retain one Thread per frame
            # on the Pi's CPython 3.9.2. No camera or servo is involved here.
            for _ in range(300):
                with urlopen(base + '/api/vision?face=0', timeout=2) as response:
                    response.read()
            tracked = getattr(server, '_threads', None)
            if isinstance(tracked, list):
                self.assertLessEqual(len(tracked), 4)
            self.assertLessEqual(len(server._workers._threads), 4)
            with patch.object(self.core.eyes, 'send_command') as move:
                with urlopen(base + '/api/vision?face=1&x=0.1&y=-0.2&size=0.3', timeout=2) as response:
                    self.assertTrue(json.load(response)['ok'])
                with urlopen(base + '/sensors/state', timeout=2) as response:
                    self.assertTrue(json.load(response)['person']['detected'])
                self.assertFalse(self.core.listening_context().attention_to_robot)
                move.assert_not_called()
            with self.assertRaises(HTTPError) as invalid_presence:
                urlopen(base + '/api/vision?face=perhaps', timeout=2)
            self.assertEqual(invalid_presence.exception.code, 400)
            invalid_presence.exception.close()
            with urlopen(base + "/network/state", timeout=2) as response:
                self.assertEqual(json.load(response)["mode"], "offline")
            def post(data):
                return urlopen(Request(base + "/chat", data=data, headers={"Content-Type": "application/json"}), timeout=2)
            with post(json.dumps({"text": "Bonjour"}).encode()) as response:
                self.assertEqual(json.load(response)["source"], "offline")
            for route, payload in (("/audio/silent", {"enabled": True}),
                                   ("/audio/microphone", {"enabled": False})):
                with urlopen(Request(base + route, data=json.dumps(payload).encode()), timeout=2) as response:
                    self.assertTrue(json.load(response)["ok"])
            with urlopen(base + "/audio/state", timeout=2) as response:
                state = json.load(response)
                self.assertTrue(state["silent"])
                self.assertFalse(state["microphone_enabled"])
            with self.assertRaises(HTTPError) as invalid:
                urlopen(Request(base + "/audio/microphone", data=b'{"enabled":"false"}'), timeout=2)
            self.assertEqual(invalid.exception.code, 400)
            invalid.exception.close()
            with patch.object(self.core.audio, "enable_microphone") as enable:
                with urlopen(Request(base + "/audio/microphone", data=b'{"enabled":true}'), timeout=2) as response:
                    self.assertTrue(json.load(response)["ok"])
                enable.assert_called_once()
            with urlopen(base + "/ai/usage", timeout=2) as response:
                self.assertFalse(json.load(response)["enabled"])
            with urlopen(Request(base + "/chat/interrupt", data=b"{}"), timeout=2) as response:
                self.assertFalse(json.load(response)["interrupted"])
            for data, expected in ((b"[]", 400), (b"not json", 400),
                                   (b'{"text":"hi","speak":"false"}', 400),
                                   (b"x" * 16385, 413), (b"{}", 400)):
                with self.subTest(data=data[:25]):
                    with self.assertRaises(HTTPError) as error:
                        post(data)
                    self.assertEqual(error.exception.code, expected)
                    error.exception.close()
        finally:
            server.shutdown()
            thread.join(3)
            server.server_close()


class MemoryTests(unittest.TestCase):
    def test_bounded_transactional_idempotent_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            memory = MemoryManager(path / "memory.db", max_items=2)
            try:
                source = path / "legacy.json"
                data = {"version": 1, "items": [{"text": "UTILISATEUR : mon robot", "subject": "user"}]}
                original = json.dumps(data)
                source.write_text(original, encoding="utf-8")
                self.assertEqual(memory.import_legacy(source), 1)
                self.assertEqual(memory.import_legacy(source), 0)
                self.assertEqual(source.read_text(encoding="utf-8"), original)
                self.assertEqual(memory.facts()[0]["text"], "mon robot")
                memory.remember("deux", "general")
                memory.remember("trois", "volpe")
                self.assertEqual(len(memory.facts()), 2)
                data["items"].append({"text": "bad", "subject": "invalid"})
                source.write_text(json.dumps(data), encoding="utf-8")
                before = memory.facts()
                with self.assertRaises(ValueError):
                    memory.import_legacy(source)
                self.assertEqual(memory.facts(), before)
            finally:
                memory.close()


class ProviderTests(unittest.TestCase):
    def test_failure_backoff_then_cloud_recovery(self):
        cloud = Mock()
        cloud.reply.side_effect = [TimeoutError(), "Je suis connecté."]
        now = [0]
        router = ProviderRouter(cloud, clock=lambda: now[0])
        messages = [{"role": "user", "content": "Bonjour"}]
        self.assertIn("Salut", router.reply(messages))
        router.reply(messages)
        self.assertEqual(cloud.reply.call_count, 1)
        now[0] = 31
        self.assertEqual(router.reply(messages), "Je suis connecté.")
        self.assertEqual(router.mode, "cloud")

    def test_cloud_gateway_contract_and_limits(self):
        config = Config(Path("memory.db"), Path("phrases.json"), cloud_url="https://gateway.example/chat")
        opener = Mock(return_value=io.BytesIO(b'{"text":"Bonjour"}'))
        with patch.dict(os.environ, {"VOLPE_CLOUD_API_KEY": "test-secret"}):
            self.assertEqual(CloudProvider(config, opener).reply([]), "Bonjour")
        request = opener.call_args.args[0]
        self.assertEqual(json.loads(request.data), {"messages": []})
        self.assertEqual(opener.call_args.kwargs["timeout"], 5)
        for value in (b"[]", b"{}", b'{"text":42}', b"x" * 65537):
            with self.subTest(value=value[:20]), patch.dict(os.environ, {"VOLPE_CLOUD_API_KEY": "test"}):
                with self.assertRaises(ValueError):
                    CloudProvider(config, Mock(return_value=io.BytesIO(value))).reply([])

    def test_no_credential_skips_network(self):
        config = Config(Path("m"), Path("p"), cloud_url="https://gateway.example/chat")
        opener = Mock()
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(RuntimeError):
            CloudProvider(config, opener).reply([])
        opener.assert_not_called()


class ConfigAudioTests(unittest.TestCase):
    def test_config_validation(self):
        config = Config(Path("m"), Path("p"))
        for changes in ({"cloud_url": "http://example.com"}, {"cloud_url": "https://key@example.com"},
                        {"cloud_url": "https://example.com/?key=secret"}, {"host": "0.0.0.0"},
                        {"cloud_timeout": float("nan")}, {"memory_items": 0},
                        {"history_turns": True}, {"audio_enabled": "false"}, {"serial_baudrate": 115200}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(config, **changes)

    def test_config_paths_do_not_depend_on_cwd(self):
        config = load_config(ROOT / "config/pi-core.json")
        self.assertEqual(config.phrases_path, ROOT / "desktop-brain/phrases.json")

    def test_audio_stdin_timeout_and_disabled(self):
        runner = Mock()
        AudioManager(enabled=True, runner=runner).speak("Volp-E --danger")
        args, kwargs = runner.call_args
        self.assertNotIn("--danger", args[0])
        self.assertEqual(kwargs["input"], "Volpi --danger")
        self.assertEqual(kwargs["timeout"], 12)
        runner.reset_mock()
        self.assertEqual(AudioManager(runner=runner).speak("Bonjour"), "disabled")
        runner.assert_not_called()


if __name__ == "__main__":
    unittest.main()
