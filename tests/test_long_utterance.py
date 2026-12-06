"""Bounded long requests preserve authorized attention, never revive it."""
import asyncio
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from volpe.audio_segments import ListeningSettings, SpeechSegmenter, SpeechSegment
from volpe.audio_interaction import InteractionGate, ListeningContext
from volpe.audio_listener import AudioListener
from volpe.voice_session import ExplicitVoiceSession
from volpe.ai_settings import OpenAISettings
from volpe.ai_budget import UsageBudget
from volpe.openai_provider import OpenAIProvider
from tests.test_ai import FakeTransport
from tests.test_audio import SequenceSource, MarkerVad


class LongUtteranceTests(unittest.TestCase):
    def test_thirty_second_followup_crosses_old_attention_deadline(self):
        now=[0.0]
        audio=Mock();audio.listening_status.return_value={'microphone_enabled':False}
        session=ExplicitVoiceSession(audio,clock=lambda:now[0])
        session.start(continuous=True,attention_confirmed=True)
        settings=ListeningSettings(max_segment_ms=60000,segment_ttl_seconds=30)
        gate=InteractionGate();gate.accept(session.context(),now[0])
        # A follow-up starts while both leases are valid, then lasts 30 s.
        now[0]=15.;gate.accept(session.context(),now[0])
        now[0]=50.;session.confirm_attention();gate.accept(session.context(),now[0])
        now[0]=105.
        # Renewed attention expires at 110; follow-up gate at 120 for this test.
        gate.accept(session.context(),now[0])
        delivered=[];segments=[]
        class Source(SequenceSource):
            def read_frame(self,size,stop):
                frame=super().read_frame(size,stop)
                if frame:now[0]+=.02
                return frame
        class Transcriber:
            def transcribe_segment(self,segment,cancelled):
                segments.append(segment);return 'Une demande naturelle sans formule obligatoire'
        listener=AudioListener(settings=settings,vad=MarkerVad(),gate=gate,
            context_provider=session.context,on_utterance=session.reserve_utterance,
            transcriber=Transcriber(),on_text=lambda text:delivered.append(True) or True,
            clock=lambda:now[0])
        def source():
            # Capture start clears the gate; the real session primes it after
            # opening capture. Prime here before supplying the first test frame.
            gate.accept(session.context(),now[0])
            return Source([b'\x01'*640]*1500+[b'\0'*640]*30)
        try:
            listener.start(source)
            self.assertTrue(listener.wait_idle(3))
            self.assertEqual(len(delivered),1,listener.snapshot())
            self.assertGreater(segments[0].duration_ms,30000)
            self.assertTrue(session.snapshot()['attention_confirmed'])
            self.assertEqual(listener.snapshot()['too_long'],0)
            session.stop()
            self.assertIsNone(session.context())
        finally:listener.close();session.close()

    def test_expired_or_ambiguous_attention_cannot_be_reserved(self):
        now=[0.];safe=[True];audio=Mock()
        audio.listening_status.return_value={'microphone_enabled':False}
        session=ExplicitVoiceSession(audio,clock=lambda:now[0],attention_guard=lambda:safe[0])
        try:
            session.start(continuous=True,attention_confirmed=True)
            now[0]=61.;session.reserve_utterance(91)
            self.assertIsNone(session.context())
            session.confirm_attention();safe[0]=False;session.reserve_utterance(91)
            safe[0]=True;now[0]=122.
            self.assertIsNone(session.context())
            with self.assertRaises(ValueError):session.reserve_utterance(float('inf'))
        finally:session.close()

    def test_oversized_speech_warns_and_recovers_without_transcribing_a_tail(self):
        now=[0.];settings=ListeningSettings(max_segment_ms=2000)
        listener=AudioListener(settings=settings,vad=MarkerVad(),clock=lambda:now[0])
        try:
            listener.start(lambda:SequenceSource([b'\x01'*640]*200+[b'\0'*640]*30))
            self.assertTrue(listener.wait_idle(3))
            self.assertEqual(listener.snapshot()['input_error'],'utterance_too_long')
            self.assertEqual(listener.snapshot()['metrics'].get('transcriptions',0),0)
            self.assertLessEqual(listener.snapshot()['buffered_bytes'],6400)
        finally:listener.close()

    def test_sixty_second_bound_releases_buffer_and_rejects_unbounded_settings(self):
        settings=ListeningSettings(max_segment_ms=60000)
        segmenter=SpeechSegmenter(settings)
        for i in range(3100):segmenter.feed(b'\x01'*640,True,i*.02)
        self.assertEqual(segmenter.too_long,1)
        self.assertLessEqual(segmenter.buffered_bytes,6400)
        with self.assertRaises(ValueError):replace(settings,max_segment_ms=60001)

    def test_provider_accepts_thirty_seconds_and_bills_actual_audio_duration(self):
        with tempfile.TemporaryDirectory() as folder:
            transport=FakeTransport({'text':'Question test'})
            settings=OpenAISettings(stt_enabled=True)
            budget=UsageBudget(Path(folder)/'budget.sqlite3',settings)
            provider=OpenAIProvider(settings,budget,transport=transport)
            try:
                segment=SpeechSegment(b'\0'*960000,16000,30000,0,'silence')
                with patch.dict(os.environ,{settings.key_env:'test-key'}):
                    self.assertEqual(asyncio.run(provider.transcribe(segment)),'Question test')
                self.assertEqual(provider.budget.snapshot()['audio_seconds_remaining'],270)
                with self.assertRaises(ValueError):
                    asyncio.run(provider.transcribe(replace(segment,pcm=b'\0'*1920002)))
            finally:budget.close()
