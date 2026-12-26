import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from struct import pack

from volpe.respeaker import ServoFilter, present, DEVICE
from volpe.audio import AudioManager
from volpe.audio_segments import ListeningSettings, SpeechSegmenter


class TestArray(unittest.TestCase):
    def setUp(self):
        self.gate = ServoFilter(vad_factory=lambda _: Mock(is_speech=lambda *_: True))

    def feed(self, a, b, n=1):
        frame = pack("<hh", a, b)*320
        return [self.gate.feed(frame, True)[1] for _ in range(n)]

    def test_noise_impulses_and_single_channel(self):
        for x,y,n in [(400,380,60),(2500,2100,3),(1200,150,50),(0,0,30)]:
            self.assertFalse(any(self.feed(x,y,n)))

    def test_speech_during_motion_and_release(self):
        self.assertTrue(self.feed(2100,1500,7)[-1])
        self.assertTrue(all(self.feed(500,480,15)))
        self.assertFalse(self.feed(0,0,10)[-1])
        self.assertLessEqual(len(self.gate.votes),11)
        self.assertEqual(self.gate.feed(pack("<hh",-71,99)*320)[0],pack("<h",-71)*320)
        with self.assertRaises(ValueError):
            self.gate.feed(bytes(640))

    def test_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            card = root/"Array"
            card.mkdir()
            (card/"stream0").write_text("Capture:\nFormat: S16_LE\nChannels: 2\nRates: 16000")
            for value, expected in [("aaaa:1111",False),("2886:001a",True)]:
                (card/"usbid").write_text(value)
                self.assertEqual(present(root),expected)
            (card/"stream0").write_text("Capture:\nChannels: 6")
            self.assertFalse(present(root))

    def test_profile_and_fallback(self):
        audio = AudioManager(microphone_device="old")
        audio.select_array(lambda: True)
        with patch("volpe.audio_listener.AudioListener.start"):
            listener = audio.start_listening()
            self.assertEqual(listener.device,DEVICE)
            self.assertEqual(listener.settings.pre_roll_ms,400)
            self.assertEqual(listener.settings.end_silence_ms,800)
            audio.select_array(None)
            self.assertEqual(audio.start_listening().device,"old")

    def test_shorter_tail_only_after_fluent_speech(self):
        def finish_after(flags, quick=600):
            segmenter = SpeechSegmenter(ListeningSettings(end_silence_ms=800))
            for i, voiced in enumerate(flags + [False]*40):
                _, segment = segmenter.feed(bytes(640), voiced, i*.02, quick_end_ms=quick)
                if segment:
                    return (i+1-len(flags))*20
        self.assertEqual(finish_after([True]*65), 600)
        self.assertEqual(finish_after([True]*65, None), 800)
        self.assertEqual(finish_after([True]*65, 760), 760)
        self.assertEqual(finish_after([True]*25), 800)
        self.assertEqual(finish_after([True]*25+[False]*35+[True]*65), 800)

    def test_internal_pause_and_one_segment(self):
        segmenter = SpeechSegmenter(ListeningSettings(pre_roll_ms=400,end_silence_ms=800))
        flags = self.feed(2000,1800,30)+self.feed(0,0,36)+self.feed(2000,1800,30)+self.feed(0,0,55)
        results = [segmenter.feed(bytes(640),f,i*.02)[1] for i,f in enumerate(flags)]
        self.assertEqual(sum(bool(x) for x in results),1)
