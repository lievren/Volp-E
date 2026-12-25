"""Interaction state/renderer acknowledgments without microphone or motors."""
import socket
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from volpe.config import load_config
from volpe.core import BrainCore
from volpe.mouth import MouthControl, MouthEngine
from volpe.mouth_ipc import MouthClient, MouthServer
from volpe.mouth_settings import MouthSettings
from volpe.audio import AudioManager

ROOT = Path(__file__).resolve().parents[1]


class InteractionTests(unittest.TestCase):
    def test_real_render_feedback_and_silence_close_lips(self):
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        settings = MouthSettings(socket_path='test-socket')
        engine = MouthEngine(settings)
        server = MouthServer(engine, listener=listener)
        client = MouthClient(settings, connector=lambda p, t: socket.create_connection(listener.getsockname(), t))
        try:
            client.start()
            for state, level in [('listening', 0), ('thinking', 0), ('speaking', .8),
                                 ('speaking', 0), ('idle', 0)]:
                client.set_state(state)
                client.set_level(level)
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    server.poll()
                    engine.step()
                    server.report_frame()
                    result = client.status()
                    feedback = result['renderer']
                    if (result['renderer_fresh'] and feedback['state'] == state
                            and (feedback['opening'] > .3 if level else feedback['opening'] < .05)):
                        break
                    time.sleep(.01)
                else:
                    self.fail('rendered state/PCM envelope not acknowledged: ' + state)
            self.assertLessEqual(len(server._pending_feedback), 1024)
        finally:
            client.close()
            server.close()

    def test_core_sends_thinking_and_resets_on_provider_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = replace(load_config(ROOT / 'config/pi-core.json'), memory_path=Path(tmp) / 'db')
            core = BrainCore.from_config(cfg)
            core.mouth = MouthControl()
            # close() expects a transport lifecycle, not a graphical engine.
            core.mouth.close = lambda: None
            try:
                def fail(messages):
                    self.assertEqual(core.mouth.snapshot()['state'], 'thinking')
                    raise OSError('offline fixture')
                with patch.object(core.provider, 'reply', side_effect=fail):
                    with self.assertRaises(OSError):
                        core.chat('Une question de test')
                self.assertEqual(core.mouth.snapshot()['state'], 'idle')
                core.audio.listening_status = Mock(return_value={
                    'microphone_enabled': True, 'capture': 'listening', 'speech_active': True})
                self.assertEqual(core._mouth_state(), 'listening')
            finally:
                core.close()

    def test_tts_amplitude_cannot_enable_digital_boost(self):
        cfg = load_config(ROOT / 'config/pi-core.json')
        self.assertEqual(AudioManager.from_config(replace(cfg, local_tts_amplitude=85)).local_tts_amplitude, 85)
        for value in (True, 0, 101, 200, '100'):
            with self.assertRaises(ValueError):
                replace(cfg, local_tts_amplitude=value)

    def test_tts_rate_is_configurable_on_both_output_paths(self):
        cfg = replace(load_config(ROOT / 'config/pi-core.json'), local_tts_rate=160, local_voice_profile="classic")
        audio = AudioManager.from_config(cfg)
        audio._play_process = Mock(return_value='interrupted')
        for device in ('default', 'plughw:CARD=Headphones,DEV=0'):
            audio.output_device = device
            audio._speak_process('Bonjour')
            command = audio._play_process.call_args[0][0]
            self.assertEqual(command[command.index('-s') + 1], '160')
        for value in (True, 99, 251, '160'):
            with self.assertRaises(ValueError):
                replace(cfg, local_tts_rate=value)
            with self.assertRaises(ValueError):
                AudioManager(local_tts_rate=value)


if __name__ == '__main__':
    unittest.main()
