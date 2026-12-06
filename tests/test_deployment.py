"""Deployment preparation cannot overwrite the legacy app or carry local secrets."""
import hashlib
import importlib.util
import io
import json
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path, PurePosixPath
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from package_embedded import EXPLICIT, build, verify
from pi_unpack import unpack
from pi_stage import draft_unit, draft_vision_unit, profile


class DeploymentTests(unittest.TestCase):
    def test_optional_vision_has_only_new_brain_dependency(self):
        unit = draft_vision_unit('renaud', PurePosixPath('/home/renaud/release'), PurePosixPath('/opt/volp-e/models'))
        self.assertIn('Wants=volpe-embedded-core.service', unit)
        self.assertNotIn('volpe-brain.service', unit)
        self.assertIn('VOLPE_BRAIN_URL=http://127.0.0.1:8766/api/vision', unit)
        self.assertIn('VOLPE_MODELS_DIR=/opt/volp-e/models', unit)
        self.assertIn('ExecStart=/usr/bin/python3 /home/renaud/release/vision/face_tracker.py', unit)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'source'
        self.root.mkdir()
        for name in EXPLICIT:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'fixture\r\n')
        for name in ('volpe/core.py', 'tests/test_core.py', 'tools/pi_audit.py', 'tools/package_embedded.py'):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'print("test")\r\n')

    def build(self, name='bundle.tar.gz'):
        path = Path(self.tmp.name) / name
        with patch('package_embedded.subprocess.check_output', side_effect=OSError()):
            result = build(self.root, path)
        return path, result

    def test_archive_is_reproducible_and_includes_untracked_modules_not_secrets(self):
        for name in ('.env', 'var/memory.sqlite3', '.venv/private', '.ai-test-deps/key', 'desktop-brain/memory.json'):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('PRIVATE', encoding='utf-8')
        first, metadata = self.build()
        second, _ = self.build('second.tar.gz')
        self.assertEqual(first.read_bytes(), second.read_bytes())
        with tarfile.open(first) as archive:
            names = archive.getnames()
            self.assertIn('volpe/core.py', names)
            self.assertFalse(any('.env' in name or 'var/' in name or '.venv/' in name for name in names))
            self.assertEqual(archive.extractfile('volpe/core.py').read(), b'print("test")\n')
        self.assertEqual(metadata['sha256'], hashlib.sha256(first.read_bytes()).hexdigest())

    def test_verify_detects_modified_payload_and_preserves_existing_destination(self):
        archive, metadata = self.build()
        destination = Path(self.tmp.name) / 'release'
        unpack(archive, destination, metadata['sha256'])
        self.assertEqual(verify(destination)['release_id'], metadata['release_id'])
        with self.assertRaises(FileExistsError):
            unpack(archive, destination, metadata['sha256'])
        (destination / 'volpe/core.py').write_text('changed', encoding='utf-8')
        with self.assertRaises(ValueError):
            verify(destination)

    def test_wrong_hash_never_creates_a_destination(self):
        archive, metadata = self.build()
        destination = Path(self.tmp.name) / 'release'
        with self.assertRaises(ValueError):
            unpack(archive, destination, '0' * 64)
        self.assertFalse(destination.exists())

    def test_path_traversal_is_rejected_before_any_extraction(self):
        archive = Path(self.tmp.name) / 'malicious.tar.gz'
        with tarfile.open(archive, 'w:gz') as output:
            for name in ('release-manifest.json', '../escape'):
                item = tarfile.TarInfo(name)
                item.size = 1
                output.addfile(item, io.BytesIO(b'x'))
        destination = Path(self.tmp.name) / 'release'
        with self.assertRaises(ValueError):
            unpack(archive, destination, hashlib.sha256(archive.read_bytes()).hexdigest())
        self.assertFalse(destination.exists())
        self.assertFalse((Path(self.tmp.name) / 'escape').exists())

    def test_profile_has_no_real_hardware_cloud_microphone_or_spontaneous_actions(self):
        original = json.loads((ROOT / 'config/pi-core.json').read_text(encoding='utf-8'))
        original['eyes_start_on_boot'] = True  # A staging profile must revoke this opt-in.
        data = profile(original, PurePosixPath('/home/robot/volpe-embedded/releases/123'), PurePosixPath('/home/robot/volpe-embedded'))
        self.assertEqual(data['ai_provider'], 'offline')
        self.assertEqual(data['serial_port'], '')
        self.assertFalse(data['eyes_simulation'])
        self.assertFalse(data['eyes_start_on_boot'])
        self.assertFalse(data['gaze']['enabled'])
        self.assertTrue(data['gaze']['simulation'])
        self.assertFalse(data['gaze']['hardware_authorized'])
        self.assertFalse(data['audio_enabled'])
        self.assertFalse(data['microphone_enabled'])
        self.assertFalse(data['behavior']['enabled'])
        self.assertFalse(data['behavior']['hardware_intents_enabled'])
        self.assertFalse(data['openai']['expressions_enabled'])
        self.assertIsNone(data['local_stt_model_path'])
        self.assertEqual(data['memory_path'], '/home/robot/volpe-embedded/state/brain.sqlite3')

    def test_units_use_staged_venv_and_never_run_a_legacy_installer(self):
        text = draft_unit('core', 'robot', PurePosixPath('/home/robot/release'), PurePosixPath('/home/robot/config.json'), PurePosixPath('/home/robot'))
        self.assertIn('/home/robot/release/.venv/bin/python -m volpe', text)
        self.assertIn('After=network.target volpe-embedded-mouth.service', text)
        self.assertNotIn('install.sh', text)
        self.assertNotIn('enable ', text)
        self.assertNotIn('/opt/volp-e', text)
        mouth = draft_unit('mouth', 'robot', PurePosixPath('/home/robot/release'), PurePosixPath('/home/robot/config.json'), PurePosixPath('/home/robot'))
        self.assertIn('After=display-manager.service systemd-user-sessions.service', mouth)
        self.assertNotIn('After=graphical.target', mouth)
        self.assertIn('WantedBy=graphical.target', mouth)
        fb = draft_unit('mouth', 'robot', PurePosixPath('/home/robot/release'), PurePosixPath('/home/robot/config.json'), PurePosixPath('/home/robot'), True)
        self.assertIn('After=systemd-user-sessions.service', fb)
        self.assertIn('WantedBy=multi-user.target', fb)
        self.assertNotIn('display-manager.service', fb)


if __name__ == '__main__':
    unittest.main()
