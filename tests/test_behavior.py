"""Behavior policy with virtual time, plus cancellation and output integration."""

import importlib.util
import json
import os
import tempfile
import threading
import unittest
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from volpe.behavior import BehaviorEngine
from volpe.behavior_diagnostic import SimulationClock, simulate
from volpe.behavior_runtime import BehaviorContext, BehaviorEvent, PRIORITIES, PRODUCERS
from volpe.behavior_settings import BehaviorSettings
from volpe.config import load_config
from volpe.core import BrainCore
from volpe.api import CoreServer


ROOT = Path(__file__).resolve().parents[1]


class BehaviorTests(unittest.TestCase):
    def setUp(self):
        self.clock = SimulationClock()
        self.settings = BehaviorSettings(enabled=True, startup_quiet_seconds=0,
                                         minimum_event_age_seconds=0)
        self.engine = BehaviorEngine(ROOT / "desktop-brain/phrases.json", settings=self.settings,
                                     clock=self.clock, wall_clock=self.clock.wall)
        self.addCleanup(self.engine.close)

    def context(self, **kwargs):
        return replace(BehaviorContext(self.clock(), "person", 1, True, True, False,
                                       self.clock() - 10, False, output_allowed=True), **kwargs)

    def event(self, kind="contextual_followup", topic="le robot", **kwargs):
        values = dict(kind=kind, evidence_id="record", topic=topic, interlocutor_id="person",
                      observed_at=self.clock(), source=sorted(PRODUCERS[kind] - {"user"})[0])
        values.update(kwargs)
        return BehaviorEvent(**values)

    def select(self, context=None):
        for _ in range(3):
            action = self.engine.next_action(context or self.context())
            if action is None or action.kind == "speech":
                return action
        return None

    def test_no_invented_observation_without_event(self):
        for hour in range(24):
            self.clock.seconds = hour * 3600
            self.assertIsNone(self.select())

    def test_grounded_local_phrase_and_priority(self):
        self.engine.post_event(self.event("recent_question", "Portal"))
        self.engine.post_event(self.event("unfinished_interaction", "la construction"))
        action = self.select()
        self.assertEqual(action.event.kind, "unfinished_interaction")
        self.assertIn("la construction", action.text)
        self.assertEqual(action.expression, "CURIOUS")
        self.assertTrue(self.engine.ready_to_speak(action, self.context()))

    def test_unknown_or_unsafe_context_blocks(self):
        self.engine.post_event(self.event())
        for change in ({"person_speaking": None}, {"person_speaking": True},
                       {"other_conversation": None}, {"other_conversation": True},
                       {"person_count": 2}, {"person_count": True}, {"attentive": False},
                       {"nearby": False}, {"interlocutor_id": "other"},
                       {"observed_at": -100}, {"quiet_since": None},
                       {"quiet_since": self.clock()}, {"output_allowed": False},
                       {"manual_busy": True}, {"output_busy": True}):
            with self.subTest(change=change):
                self.assertIsNone(self.select(self.context(**change)))
        self.assertIsNotNone(self.select())

    def test_own_voice_and_ai_cannot_generate_events(self):
        for source in ("tts", "robot_voice", "ai"):
            for _ in range(1000):
                self.assertFalse(self.engine.post_event(self.event(source=source)))
        self.assertEqual(self.engine.snapshot()["queued_events"], 0)

    def test_explicit_user_request_overrides_night_and_foreign_speech(self):
        self.engine.set_night_mode("on")
        self.engine.set_enabled(False)
        self.engine.post_event(self.event(source="user", requested=True))
        action = self.select(self.context(person_speaking=True, other_conversation=True))
        self.assertIsNotNone(action)
        self.assertFalse(self.engine.ready_to_speak(action, self.context(output_allowed=False)))

    def test_only_user_can_claim_explicit_priority(self):
        with self.assertRaises(ValueError):
            self.event(requested=True)

    def test_cancel_immediately_on_disable_and_do_not_replay(self):
        self.engine.post_event(self.event())
        action = self.select()
        self.engine.set_enabled(False)
        self.assertTrue(action.cancelled.is_set())
        self.engine.complete(action, False)
        self.engine.set_enabled(True)
        self.assertIsNone(self.select())

    def test_manual_interaction_preempts_and_respects_silence_afterward(self):
        self.engine.post_event(self.event())
        action = self.select()
        self.engine.begin_interaction()
        self.assertTrue(action.cancelled.is_set())
        self.assertEqual(self.engine.snapshot()["mode"], "INTERACTION")
        self.engine.complete(action, False)
        self.assertEqual(self.engine.snapshot()["expression"], "LISTENING")
        self.engine.end_interaction()
        self.clock.seconds += 30
        self.engine.post_event(self.event("unusual_event", "un signal confirmé"))
        self.assertIsNone(self.select())

    def test_context_change_rechecked_before_playback(self):
        self.engine.post_event(self.event())
        action = self.select()
        self.assertFalse(self.engine.ready_to_speak(action, self.context(person_speaking=True)))
        self.clock.seconds += 3
        self.assertFalse(self.engine.ready_to_speak(action, self.context(observed_at=0)))

    def test_echo_suppression_does_not_cancel_own_output(self):
        self.engine.post_event(self.event())
        action = self.select()
        self.engine.set_audio_phase("speaking")
        own = self.context(person_speaking=None, quiet_since=None, acoustic_suppressed=True,
                           output_busy=True)
        self.assertTrue(self.engine.ready_to_speak(action, own))
        self.assertFalse(self.engine.ready_to_speak(action, replace(own, other_conversation=True)))

    def test_dedup_ignores_changed_record_id_and_topic_case(self):
        self.engine.post_event(self.event())
        self.select()
        self.assertFalse(self.engine.post_event(self.event(evidence_id="different", topic="LE ROBOT")))

    def test_stale_or_future_event_rejected(self):
        for at in (-301, 1):
            self.assertFalse(self.engine.post_event(self.event(observed_at=at)))

    def test_exact_phrase_is_not_repeated_when_dedup_window_expires(self):
        texts = []
        for hour in range(3):
            self.clock.seconds = hour * 3600
            self.engine.post_event(self.event())
            action = self.select()
            if action:
                texts.append(action.text)
                self.engine.complete(action, True)
        self.assertEqual(len(texts), 2)
        self.assertEqual(len(set(texts)), 2)
        self.assertEqual(self.engine.snapshot()["metrics"]["no_fresh_phrase"], 1)

    def test_failed_attempt_counts_against_cooldown(self):
        self.engine.post_event(self.event())
        self.engine.complete(self.select(), False)
        self.clock.seconds = 60
        self.engine.post_event(self.event("unusual_event", "un autre fait"))
        self.assertIsNone(self.select())
        self.assertEqual(self.engine.snapshot()["attempts_today"], 1)

    def test_bounded_state_after_many_explicit_requests(self):
        for i in range(2000):
            self.clock.seconds = i * 2
            self.engine.post_event(self.event(source="user", requested=True, evidence_id=str(i)))
            action = self.select()
            self.assertIsNotNone(action)
            self.engine.complete(action, False)
        self.assertLessEqual(len(self.engine._seen), 128)
        self.assertLessEqual(len(self.engine._recent_phrases), 32)
        self.assertLessEqual(len(self.engine._category_last), len(PRIORITIES))

    def test_queue_bounded_and_high_priority_eviction(self):
        for i in range(100):
            self.engine.post_event(self.event("recent_question", str(i)))
        self.assertEqual(self.engine.snapshot()["queued_events"], 32)
        self.assertTrue(self.engine.post_event(self.event("unfinished_interaction", "important")))
        self.assertEqual(self.select().event.topic, "important")

    def test_night_uses_configured_timezone_and_midnight(self):
        # Origin 07:00 UTC = 08:00 Zurich in November.
        self.assertFalse(self.engine.snapshot()["night"])
        self.clock.seconds = 14 * 3600  # 22:00 Zurich
        self.assertTrue(self.engine.snapshot()["night"])
        self.clock.seconds = 20 * 3600  # 04:00 next day
        self.assertTrue(self.engine.snapshot()["night"])
        self.clock.seconds = 24 * 3600
        self.assertFalse(self.engine.snapshot()["night"])

    def test_startup_and_minimum_age(self):
        engine = BehaviorEngine(ROOT / "desktop-brain/phrases.json",
                                settings=BehaviorSettings(enabled=True), clock=self.clock,
                                wall_clock=self.clock.wall)
        engine.post_event(self.event())
        engine.next_action(self.context())
        self.assertIsNone(engine.next_action(self.context()))
        self.clock.seconds = 120
        self.assertEqual(engine.next_action(self.context()).kind, "speech")

    def test_old_mode_action_cannot_override_new_interaction(self):
        action = self.engine.next_action(self.context())
        self.engine.begin_interaction()
        self.assertFalse(self.engine.mode_is_current(action))

    def test_presentation_tracks_actual_playback_phase(self):
        for phase, mouth in (("preparing", "closed"), ("speaking", "speaking"), ("idle", "closed")):
            self.engine.set_audio_phase(phase)
            self.assertEqual(self.engine.snapshot()["mouth"], mouth)
            self.assertEqual(self.engine.presentation()["voice"]["status"],
                             "speaking" if phase == "speaking" else "idle")

    def test_week_simulation_quotas_and_bounded_queue(self):
        result = simulate(168)
        self.assertEqual(result["violations"], [])
        self.assertLessEqual(result["maximum_queue"], 32)
        self.assertGreater(result["initiatives"], 0)
        self.assertTrue(all(n <= 8 for n in result["daily_counts"].values()))
        self.assertEqual(simulate(8, blocked=True)["initiatives"], 0)

    def test_worker_can_be_disabled_while_executor_waits(self):
        entered, cancelled = threading.Event(), threading.Event()
        def execute(action):
            if action.kind == "speech":
                entered.set()
                if action.cancelled.wait(2):
                    cancelled.set()
            return False
        self.engine.post_event(self.event())
        self.engine.start(execute, self.context)
        self.assertTrue(entered.wait(2))
        self.engine.set_enabled(False)
        self.assertTrue(cancelled.wait(1))
        self.engine.close()
        self.assertTrue(self.engine.wait_stopped(1))

    def test_invalid_settings_and_observations_fail_closed(self):
        for options in ({"enabled": 1}, {"max_per_hour": 99}, {"queue_size": 100000},
                        {"minimum_interval_seconds": float("nan")}, {"timezone": "Invalid/Zone"}):
            with self.assertRaises(ValueError):
                BehaviorSettings(**options)
        with self.assertRaises(ValueError):
            self.event(topic="")


class BehaviorIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        config = replace(load_config(ROOT / "config/pi-core.json"),
                         memory_path=Path(self.tmp.name) / "memory.db", audio_enabled=True,
                         behavior=BehaviorSettings(enabled=True, startup_quiet_seconds=0,
                                                   minimum_event_age_seconds=0, night_enabled=False))
        self.core = BrainCore.from_config(config)
        self.addCleanup(self.core.close)
        self.core.behavior_context = lambda: BehaviorContext(
            self.core.clock(), "person", 1, True, True, False, self.core.clock() - 10,
            False, output_allowed=True)

    def action(self):
        engine = self.core.behavior
        engine.post_event(BehaviorEvent("recent_question", "fact", "la fabrication", "person",
                                        engine.clock(), "conversation"))
        for _ in range(3):
            action = engine.next_action(self.core.behavior_context())
            if action and action.kind == "speech":
                return action
        self.fail("missing speech action")

    def test_initiative_uses_local_audio_only_and_real_history(self):
        self.core.audio.runner = Mock()
        cloud = Mock()
        self.core.audio.attach_synthesizer(cloud)
        self.core.provider.reply = Mock(side_effect=AssertionError("no cloud request"))
        action = self.action()
        self.assertTrue(self.core._execute_behavior(action))
        cloud.synthesize_sync.assert_not_called()
        self.assertEqual(self.core.memory.messages(), [{"role": "assistant", "content": action.text}])
        self.assertEqual(self.core.behavior.snapshot()["audio_phase"], "idle")

    def test_failed_audio_does_not_fabricate_conversation(self):
        self.core.audio.set_silent(True)
        self.assertFalse(self.core._execute_behavior(self.action()))
        self.assertEqual(self.core.memory.messages(), [])

    def test_explicit_chat_cancels_autonomous_without_waiting_for_its_worker(self):
        action = self.action()
        self.core.chat("Souviens-toi que je construis Volp-E")
        self.assertTrue(action.cancelled.is_set())
        self.assertFalse(self.core._execute_behavior(action))

    def test_hardware_remains_opt_in_and_does_not_start_firmware(self):
        self.core.eyes.start = Mock(side_effect=AssertionError("never start hardware"))
        self.core.eyes.interaction = Mock()
        self.core.audio.runner = Mock()
        self.core._execute_behavior(self.action())
        self.core.eyes.interaction.assert_not_called()
        self.core.eyes.start.assert_not_called()

    def test_manual_chat_preempts_running_autonomous_worker(self):
        entered, stopped = threading.Event(), threading.Event()
        def speak(text, cancelled=None, **kwargs):
            entered.set()
            stopped.set() if cancelled.wait(2) else None
            return "interrupted"
        self.core.audio.speak = speak
        engine = self.core.behavior
        engine.post_event(BehaviorEvent("recent_question", "fact", "la fabrication", "person",
                                        engine.clock(), "conversation"))
        self.core.start_behavior()
        self.assertTrue(entered.wait(2))
        self.core.chat("Souviens-toi que je fabrique un robot")
        self.assertTrue(stopped.wait(1))
        self.assertEqual([m["role"] for m in self.core.memory.messages()], ["user", "assistant"])

    def test_real_context_adapter_requires_live_acoustic_metadata(self):
        self.core.observe_attention(person_count=1, attention_to_robot=True, nearby=True,
                                    interlocutor_id="person", other_conversation=False)
        context = BrainCore.behavior_context(self.core)
        self.assertIsNone(context.person_speaking)
        snapshot = {"microphone_enabled": True, "capture": "listening",
                    "acoustic_observed_at": self.core.clock(), "speech_active": False,
                    "quiet_since": self.core.clock() - 10, "acoustic_suppressed": False}
        with patch.object(self.core.audio, "listening_status", return_value=snapshot):
            self.assertIs(BrainCore.behavior_context(self.core).person_speaking, False)
            snapshot["capture"] = "reconnecting"
            self.assertIsNone(BrainCore.behavior_context(self.core).person_speaking)

    def test_local_api_controls_and_private_state(self):
        server = CoreServer(("127.0.0.1", 0), self.core)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        def request(path, payload=None):
            body = json.dumps(payload).encode() if payload is not None else None
            with urlopen(Request("http://127.0.0.1:" + str(server.server_port) + path,
                                 body, {"Content-Type": "application/json"}), timeout=2) as response:
                return json.load(response)
        try:
            self.action()
            state = request("/behavior/state")
            self.assertNotIn("la fabrication", json.dumps(state))
            self.assertFalse(request("/behavior/initiatives", {"enabled": False})["initiatives_enabled"])
            self.assertTrue(request("/behavior/night", {"mode": "on"})["night"])
            self.assertIn("voice", request("/behavior/presentation"))
            for path, payload in (("/behavior/initiatives", {"enabled": 1}),
                                  ("/behavior/night", {"mode": []})):
                with self.assertRaises(HTTPError) as error:
                    request(path, payload)
                self.assertEqual(error.exception.code, 400)
        finally:
            server.shutdown()
            thread.join(2)
            server.server_close()

    def test_renderer_keeps_legacy_default_and_supports_embedded_url(self):
        path = ROOT / "face/fb_face.py"
        def load():
            spec = importlib.util.spec_from_file_location("behavior_face", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
        with patch.dict(os.environ):
            os.environ.pop("VOLPE_FACE_STATE_URL", None)
            self.assertEqual(load().API_STATE, "http://127.0.0.1:8765/api/state")
            os.environ["VOLPE_FACE_STATE_URL"] = "http://127.0.0.1:8766/behavior/presentation"
            self.assertEqual(load().API_STATE, os.environ["VOLPE_FACE_STATE_URL"])


if __name__ == "__main__":
    unittest.main()
