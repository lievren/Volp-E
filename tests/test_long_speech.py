"""Accelerated playback beyond old 12/20-second bounds, without sound or sleep."""
import subprocess
import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

from volpe.audio import AudioManager
from volpe.mouth_audio import pcm_levels
from volpe.local_commands import LONG_VOICE_TEST


class LongSpeechTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('espeak-ng'), 'native espeak integration')
    def test_native_long_synthesis_envelope_and_duration_without_playing_sound(self):
        audio = AudioManager(enabled=True,output_device='plughw:CARD=Headphones,DEV=0',local_tts_rate=160)
        audio.set_level_observer(lambda _:None)
        observed = {}
        def supervise(command,stream,levels,phase,text_mode,timeout):
            if phase == 'preparing':
                subprocess.run(command,stdin=stream,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=timeout,check=True)
            else:
                duration = len(stream.read())/(22050*2)
                observed['duration'] = duration
                self.assertGreater(duration,20)
                self.assertLess(duration,60)
                self.assertGreaterEqual(timeout,duration+2)
                self.assertGreater(len(levels),1000)
            return 'spoken'
        with patch.object(audio,'_supervise_process',side_effect=supervise):
            self.assertEqual(audio._speak_process(LONG_VOICE_TEST),'spoken')
        self.assertGreater(observed['duration'],20)

    def player(self, audio, *, finishes=25, cancel_at=None, preparing=False):
        now, killed = [0.], [False]
        process = Mock(returncode=0)
        process.poll.side_effect = lambda:0 if killed[0] else None
        process.kill.side_effect = lambda:killed.__setitem__(0,True)
        def communicate(timeout):
            if killed[0]:return (None,None)
            now[0] += timeout
            if cancel_at is not None and now[0] >= cancel_at:audio._output_cancelled.set()
            if now[0] >= finishes:return (None,None)
            raise subprocess.TimeoutExpired('fixture',timeout)
        process.communicate.side_effect = communicate
        with patch('volpe.audio.subprocess.Popen',return_value=process), patch('volpe.audio.time.monotonic',side_effect=lambda:now[0]):
            value = audio._play_process(['fixture'], 'texte' if preparing else b'\0\0'*16000*30,
                text_mode=preparing,sample_rate=None if preparing else 16000,
                phase='preparing' if preparing else 'speaking')
        return value, now[0], process

    def test_thirty_second_pcm_does_not_hit_twelve_second_deadline(self):
        audio = AudioManager(timeout=12)
        audio.set_level_observer(lambda _:None)
        value, elapsed, _ = self.player(audio)
        self.assertEqual(value,'spoken')
        self.assertGreater(elapsed,20)

    def test_long_playback_remains_interruptible(self):
        value, elapsed, process = self.player(AudioManager(timeout=12),finishes=30,cancel_at=15)
        self.assertEqual(value,'interrupted')
        self.assertGreaterEqual(elapsed,15)
        process.kill.assert_called_once()

    def test_stalled_playback_and_synthesis_still_time_out(self):
        audio = AudioManager(timeout=12)
        with self.assertRaises(subprocess.TimeoutExpired):self.player(audio,finishes=100)
        self.assertEqual(audio.last_output_error,'playback_timeout')
        with self.assertRaises(subprocess.TimeoutExpired):self.player(audio,finishes=100,preparing=True)
        self.assertEqual(audio.last_output_error,'synthesis_timeout')

    def test_long_tts_file_is_bounded_but_recordings_keep_twenty_second_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'long.wav'
            with wave.open(str(path),'wb') as clip:
                clip.setparams((1,2,22050,0,'NONE','not compressed'))
                clip.writeframes(b'\x00\x00'*22050*30)
            self.assertGreater(path.stat().st_size,1048576)
            self.assertEqual(len(AudioManager._read_phrase(path,rates=(22050,),max_seconds=60)[1]),22050*30*2)
            pcm = path.read_bytes()[44:]
            self.assertEqual(len(pcm_levels(pcm,22050,max_seconds=60)),1500)
            with self.assertRaises(ValueError):pcm_levels(pcm,22050)
            with self.assertRaises(ValueError):AudioManager._read_phrase(path,rates=(22050,))
            with self.assertRaises(ValueError):AudioManager(local_tts_max_seconds=19)
            with self.assertRaises(ValueError):AudioManager()._play_process(['not-started'],b'\0\0'*16000*61,sample_rate=16000)
