"""Audio routing without hardware and Linux serial exclusivity with a pseudo terminal."""
import os
import sys
import tempfile
import unittest
import wave
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from volpe.audio import AudioManager
from volpe.config import load_config
from volpe.core import BrainCore

ROOT = Path(__file__).resolve().parents[1]
JACK = 'plughw:CARD=Headphones,DEV=0'


class EyesStartupTests(unittest.TestCase):
    def test_startup_is_opt_in_and_failures_do_not_abort_brain(self):
        with tempfile.TemporaryDirectory() as folder:
            config = replace(load_config(ROOT / 'config/pi-core.json'),
                             memory_path=Path(folder) / 'memory.db', eyes_simulation=True)
            core = BrainCore.from_config(config)
            try:
                with patch.object(core.eyes, 'start', return_value='OK:IDLE') as start:
                    self.assertFalse(core.start_eyes())
                    start.assert_not_called()
                    core._eyes_start_on_boot = True
                    self.assertTrue(core.start_eyes())
                    start.assert_called_once()
                with patch.object(core.eyes, 'start', side_effect=OSError('unplugged')) as start:
                    self.assertFalse(core.start_eyes())
                    start.assert_called_once()
                self.assertEqual(core.chat('Bonjour')['source'], 'offline')
            finally:
                core.close()

    def test_startup_configuration_requires_port_and_strict_boolean(self):
        config = load_config(ROOT / 'config/pi-core.json')
        for changes in ({'eyes_start_on_boot': 'yes'}, {'eyes_start_on_boot': True}):
            with self.assertRaises(ValueError):
                replace(config, **changes)


class AudioRoutingTests(unittest.TestCase):
    def test_slow_player_receives_full_pcm_after_first_poll_timeout(self):
        audio = AudioManager(enabled=True, timeout=3)
        pcm = b'\0\0' * 96000
        command = [sys.executable, '-c',
                   'import sys,time; time.sleep(.25); data=sys.stdin.buffer.read(); '
                   'sys.exit(0 if len(data)==192000 else 1)']
        self.assertEqual(audio._play_process(command, pcm, sample_rate=16000), 'spoken')

    def test_config_preserves_default_and_validates_output_device(self):
        config = load_config(ROOT / 'config/pi-core.json')
        self.assertEqual(config.audio_output_device, 'default')
        self.assertEqual(AudioManager.from_config(replace(config, audio_output_device=JACK)).output_device, JACK)
        for value in ('', None, True, 'bad\nname'):
            with self.assertRaises(ValueError):
                replace(config, audio_output_device=value)

    def test_explicit_local_tts_uses_pcm_levels_and_deletes_temporary_clip(self):
        audio = AudioManager(enabled=True, output_device=JACK)
        paths, phases = [], []
        def play(command, content, **kwargs):
            phases.append(kwargs.get('phase', 'speaking'))
            if command[0] == 'espeak-ng':
                path = Path(command[command.index('-w') + 1])
                paths.append(path)
                self.assertEqual(content, 'Bonjour')
                with wave.open(str(path), 'wb') as clip:
                    clip.setparams((1, 2, 22050, 0, 'NONE', 'not compressed'))
                    clip.writeframes(b'\x01\x10' * 2205)
            else:
                self.assertEqual(command[command.index('-D') + 1], JACK)
                self.assertEqual(kwargs['sample_rate'], 22050)
                self.assertEqual(len(content), 4410)
            return 'spoken'
        with patch.object(audio, '_play_process', side_effect=play):
            self.assertEqual(audio.speak('Bonjour'), 'spoken')
        self.assertEqual(phases, ['preparing', 'speaking'])
        self.assertFalse(paths[0].exists())

    def test_interrupted_synthesis_never_starts_playback(self):
        audio = AudioManager(enabled=True, output_device=JACK)
        with patch.object(audio, '_play_process', return_value='interrupted') as play:
            self.assertEqual(audio.speak('Bonjour'), 'interrupted')
        self.assertEqual(play.call_count, 1)
        self.assertEqual(audio.activity_phase, 'idle')

    def test_recording_uses_same_output_device(self):
        audio = AudioManager(enabled=True, output_device=JACK)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'phrase.wav'
            with wave.open(str(path), 'wb') as clip:
                clip.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
                clip.writeframes(b'\0\0' * 160)
            audio.register_local_phrase('Bonjour', path)
            with patch.object(audio, '_play_process', return_value='spoken') as play:
                self.assertEqual(audio.speak('Bonjour'), 'spoken')
            self.assertIn(JACK, play.call_args.args[0])


@unittest.skipUnless(sys.platform == 'linux', 'Linux TIOCEXCL test')
class SerialExclusivityTests(unittest.TestCase):
    def test_noncooperating_second_opener_is_rejected_without_hardware(self):
        import pty
        from volpe.eyes import open_serial
        master, slave = pty.openpty()
        connection = None
        try:
            path = os.ttyname(slave)
            os.close(slave)
            slave = None
            connection = open_serial(path, 9600, .1)
            with self.assertRaises(OSError):
                descriptor = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
                os.close(descriptor)
        finally:
            if connection is not None:
                connection.close()
            if slave is not None:
                os.close(slave)
            os.close(master)


if __name__ == '__main__':
    unittest.main()
