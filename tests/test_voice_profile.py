import unittest
from unittest.mock import Mock
from volpe.voice_profile import local_voice
from volpe.audio import AudioManager


class VoiceProfiles(unittest.TestCase):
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
