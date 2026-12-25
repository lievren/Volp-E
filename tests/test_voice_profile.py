import unittest
import shutil
import struct
from pathlib import Path
from unittest.mock import patch
from volpe.config import load_config
from volpe.voice_profile import obsidienne_pcm
from unittest.mock import Mock
from volpe.voice_profile import local_voice
from volpe.audio import AudioManager


class VoiceProfiles(unittest.TestCase):
    def test_v4_default_contours(self):
        cfg = load_config(Path(__file__).resolve().parents[1] / 'config/pi-core.json')
        self.assertEqual(AudioManager.from_config(cfg).local_voice_profile, 'obsidienne_v4')
        for text, pitch, speed in [('Renaud…', 29, 110), ('Tu tiens encore à tes outils ?', 33, 130),
                                   ('Pièces de secours.', 26, 112)]:
            args, spoken = local_voice(text, cfg.local_voice_profile, 100, 160)
            self.assertEqual(args[2], 'fr+m3')
            self.assertEqual(int(args[args.index('-s')+1]), speed)
            self.assertEqual(int(args[args.index('-p')+1]), pitch)
        self.assertEqual(spoken, 'Pièces de secourre.')

    def test_v4_peak_and_silence(self):
        silence = bytes(3200)
        self.assertEqual(obsidienne_pcm(silence, 16000, 100), (16000, silence))
        try:
            import audioop
        except ImportError:
            self.skipTest("audioop unavailable")
        rate, pcm = obsidienne_pcm(struct.pack('<hh', 32767, -32768)+silence, 16000, 100)
        self.assertEqual(len(pcm), 3204)
        self.assertLessEqual(audioop.max(pcm, 2), 14000)
        self.assertEqual(pcm[356:], bytes(len(pcm)-356))

    @unittest.skipUnless(shutil.which('espeak-ng'), 'native eSpeak integration')
    def test_v4_native_no_speaker(self):
        audio = AudioManager(enabled=True, local_voice_profile='obsidienne_v4',
                             local_tts_amplitude=100, local_tts_rate=160)
        audio.set_level_observer(lambda _: None)
        original = audio._supervise_process
        def inspect(command, stream, levels, phase, text_mode, timeout):
            if phase == 'preparing':
                return original(command, stream, levels, phase, text_mode, timeout)
            self.assertEqual(command[0], 'aplay')
            self.assertGreater(max(levels), 0)
            return 'spoken'
        with patch.object(audio, '_supervise_process', side_effect=inspect):
            self.assertEqual(audio.speak("Deux vis et un tournevis de secours."), 'spoken')

    def test_secours_final_r(self):
        text = "Pièces de secours. Au SECOURS ! Un secouriste vient secourir."
        self.assertEqual(local_voice(text, "robot", 90, 160)[1],
                         "Pièces de secourre. Au secourre ! Un secouriste vient secourir.")

    def test_spoken_copy(self):
        original = "Tu tiens encore à tes TOURNEVIS et aux deux vis ?"
        for name in ("robot", "classic", "robot_bright"):
            _, spoken = local_voice(original, name, 90, 160)
            self.assertEqual(spoken, "Tu tien encore à tes tournevisse et aux deux visse ?")

    def test_ambiguous_verbs_and_boundaries(self):
        text = "Je vis ici. Tu vis à Paris. Les vis-à-vis. Tiens encore ! Dévisse."
        self.assertEqual(local_voice(text, "classic", 90, 160)[1], text)

    def test_classic_unchanged(self):
        self.assertEqual(local_voice("Salut !", "classic", 100, 160),
                         (["espeak-ng", "-v", "fr", "-a", "100", "-s", "160"], "Salut !"))

    def test_robot_questions_and_exclamations(self):
        for profile in ("robot", "robot_bright"):
            def opts(text, speed=160):
                args, spoken = local_voice(text, profile, 90, speed)
                self.assertEqual(spoken, text)
                return dict(zip(args[1::2], args[2::2]))
            self.assertGreater(int(opts("« Prêt ? »")["-p"]), int(opts("Prêt.")["-p"]))
            self.assertGreater(int(opts("Prêt !")["-s"]), int(opts("Prêt.")["-s"]))
            self.assertEqual(opts("Oui ?", 100)["-s"], "100")
            self.assertLessEqual(int(opts("Oui !", 250)["-s"]), 250)

    def test_injected_runner(self):
        runner = Mock()
        audio = AudioManager(enabled=True, runner=runner, local_voice_profile="robot")
        self.assertEqual(audio.speak("Salut !"), "spoken")
        self.assertIn("fr+klatt3", runner.call_args.args[0])

    def test_invalid_profile(self):
        with self.assertRaises(ValueError):
            AudioManager(local_voice_profile="--help")
