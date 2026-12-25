import struct
import unittest
from unittest.mock import patch
from volpe.array_output import OUTPUT, limit_pcm, playback_levels
from volpe.audio import AudioManager


class ArrayPlayback(unittest.TestCase):
    def test_peak(self):
        x = struct.pack("<hhh", -32768, 0, 32767)
        y = limit_pcm(x)
        self.assertLessEqual(max(map(abs, struct.unpack("<hhh", y))), 14000)
        self.assertEqual(y, limit_pcm(y))

    @patch("volpe.array_output.present", return_value=True)
    @patch("volpe.array_output.mixer")
    def test_restore_after_interruption(self, mixer, present):
        mixer.side_effect = ["40,41", "60,60", "39", "60", "39", "40,41"]
        audio = AudioManager(enabled=True, output_device=OUTPUT)
        with patch.object(audio, "_supervise_process", return_value="interrupted"):
            self.assertEqual(audio._play_process(["aplay"], bytes(320), sample_rate=16000), "interrupted")
        self.assertEqual([c.args for c in mixer.call_args_list[-2:]], [(1, "39"), (0, "40,41")])

    @patch("volpe.array_output.present", return_value=True)
    @patch("volpe.array_output.mixer")
    def test_partial_setup(self, mixer, present):
        mixer.side_effect = ["40,40", "60,60", OSError(), "40,40"]
        with self.assertRaises(OSError), playback_levels():
            self.fail("must not start")
        self.assertEqual(mixer.call_args.args, (0, "40,40"))
