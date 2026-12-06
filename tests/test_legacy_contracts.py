"""Characterization of existing contracts, without changing legacy code."""

import copy
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LegacyContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        with patch.dict(os.environ, {"VOLPE_EXTERNAL_BRAIN_URL": "", "VOLPE_MEMORY_FILE": str(Path(cls.tmp.name) / "memory.json")}):
            cls.brain = load_module("legacy_brain", "brain/volpe_brain.py")
            cls.desktop = load_module("legacy_desktop", "desktop-brain/volpe_desktop_brain.py")
        cls.face = load_module("legacy_face", "face/fb_face.py")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        original = copy.deepcopy(self.brain.STATE)
        self.addCleanup(setattr, self.brain, "STATE", original)

    def test_sensor_answer_and_context_remain_grounded(self):
        handler = self.brain.VolpeHandler
        self.brain.STATE["vision"]["last_seen"] = 0
        self.assertFalse(handler.build_robot_context()["person"]["detected"])
        self.assertTrue(handler.answer_grounded_sensor_question("Tu me vois ?").startswith("Non"))
        self.brain.STATE["vision"]["last_seen"] = self.brain.time.time()
        self.assertTrue(handler.answer_grounded_sensor_question("Tu me vois ?").startswith("Oui"))

    def test_all_existing_talk_priority_states(self):
        for state in ("listening", "recorded", "processing", "transcribed", "thinking", "ready_to_speak", "responding"):
            with self.subTest(state=state):
                self.brain.STATE["talk"]["status"] = state
                self.assertTrue(self.brain.talk_has_priority())

    def test_scene_rule_response_contract(self):
        result = self.desktop.build_intention({"vision": {"face": True, "x": 0, "y": 0, "size": 0.8}})
        self.assertEqual(result["suggested_mode"], "alert")
        self.assertEqual(result["attention"]["priority"], "person")
        self.assertTrue({"description", "mood", "speech", "actions"} <= result.keys())

    def test_face_layers_and_voice_contract(self):
        self.assertEqual(self.face.choose_face_v2_eye(0, 0, True, "eyes_neutral", True), "eyes_blink")
        self.assertTrue(self.face.voice_is_active({"voice": {"status": "speaking"}}, 0))
        manifest = json.loads((ROOT / "face/assets/face-v2-layers/manifest.json").read_text(encoding="utf-8"))
        for name, layer in manifest["layers"].items():
            with self.subTest(layer=name):
                path = ROOT / "face/assets/face-v2-layers" / layer["file"]
                self.assertEqual(path.stat().st_size, layer["width"] * layer["height"] * 4)
