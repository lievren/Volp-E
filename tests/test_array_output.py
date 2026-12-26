import struct
import unittest
from unittest.mock import patch
from volpe.array_output import OUTPUT, limit_pcm, playback_levels, read_levels
from volpe.audio import AudioManager


class ArrayPlayback(unittest.TestCase):
    def test_peak(self):
        x = struct.pack("<hhh", -32768, 0, 32767)
        y = limit_pcm(x)
        self.assertLessEqual(max(map(abs, struct.unpack("<hhh", y))), 14000)
        self.assertEqual(y, limit_pcm(y))

    @patch("volpe.array_output.read_levels", return_value={0:"40,41",1:"39"})
    @patch("volpe.array_output.present", return_value=True)
    @patch("volpe.array_output.mixer")
    def test_restore_after_interruption(self, mixer, present, read):
        mixer.side_effect = ["60,60", "60", "39", "40,41"]
        audio = AudioManager(enabled=True, output_device=OUTPUT)
        with patch.object(audio, "_supervise_process", return_value="interrupted"):
            self.assertEqual(audio._play_process(["aplay"], bytes(320), sample_rate=16000), "interrupted")
        self.assertEqual([c.args for c in mixer.call_args_list[-2:]], [(1, "39"), (0, "40,41")])

    @patch("volpe.array_output.read_levels", return_value={0:"40,41",1:"39"})
    @patch("volpe.array_output.present", return_value=True)
    @patch("volpe.array_output.mixer")
    def test_partial_setup(self, mixer, present, read):
        mixer.side_effect = ["60,60", OSError(), "39", "40,41"]
        with self.assertRaises(OSError), playback_levels():
            self.fail("must not start")
        self.assertEqual(mixer.call_args.args, (0, "40,41"))

    @patch("volpe.array_output.subprocess.run")
    def test_single_read_checks_both_levels(self, run):
        stereo = "numid=5,iface=MIXER,name='PCM Playback Volume'\n min=0,max=60,step=0\n : values=40,41\n max=0.00dB\n"
        mono = stereo.replace("5,", "6,").replace("Volume'", "Volume',index=1").replace("40,41", "39")
        run.return_value.stdout = mono + stereo
        self.assertEqual(read_levels(), {0: "40,41", 1: "39"})
        run.assert_called_once()
        for invalid in (stereo, mono + mono, stereo + mono.replace("39", "61"), stereo + stereo):
            run.return_value.stdout = invalid
            with self.assertRaises(OSError):
                read_levels()
