"""Accelerated continuous sessions: indefinite VAD, expiring cloud attention."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from volpe.config import load_config
from volpe.core import BrainCore
from volpe.voice_session import ExplicitVoiceSession
from volpe.conversation_settings import ConversationSettings


class ContinuousTests(unittest.TestCase):
    def test_hours_keep_one_capture_but_expire_attention_without_cloud(self):
        now = [100.]
        audio = Mock()
        audio.listening_status.return_value = {'microphone_enabled': False}
        timers = Mock()
        session = ExplicitVoiceSession(audio, clock=lambda:now[0], timer_factory=timers)
        try:
            session.start(continuous=True, attention_confirmed=True)
            self.assertIsNotNone(session.context())
            for minute in range(1, 24*60):
                now[0] = 100+minute*60
                self.assertTrue(session.snapshot()['active'])
                self.assertIsNone(session.context())
            self.assertEqual(session.snapshot()['mode'], 'continuous')
            timers.assert_not_called()
            audio.enable_microphone.assert_called_once()
            session.confirm_attention()
            self.assertIsNotNone(session.context())
        finally:
            session.stop()
        audio.disable_microphone.assert_called_once()

    def test_ambiguous_context_and_stale_reply_cannot_renew_replacement(self):
        now, safe = [10.], [True]
        audio = Mock()
        audio.listening_status.return_value = {'microphone_enabled': False}
        session = ExplicitVoiceSession(audio, clock=lambda:now[0], attention_guard=lambda:safe[0])
        try:
            old = session.start(continuous=True, attention_confirmed=True)['generation']
            safe[0] = False
            self.assertIsNone(session.context())
            safe[0] = True
            now[0] += 50
            session.accepted_turn(old)
            now[0] += 50
            self.assertIsNotNone(session.context())
            session.stop()
            session.start(continuous=True, attention_confirmed=True)
            now[0] += 61
            session.accepted_turn(old)
            self.assertIsNone(session.context())
        finally:
            session.stop()

    def test_failed_capture_releases_hold_and_invalid_requests_never_start(self):
        audio = Mock()
        audio.listening_status.return_value = {'microphone_enabled':False}
        after = Mock()
        session = ExplicitVoiceSession(audio, after_capture=after)
        for kwargs in ({'seconds':30,'continuous':True}, {'continuous':1}, {'continuous':True,'attention_confirmed':1}):
            values = {'attention_confirmed':True, **kwargs}
            with self.assertRaises(ValueError):session.start(**values)
        audio.enable_microphone.assert_not_called()
        audio.enable_microphone.side_effect = OSError()
        with self.assertRaises(OSError):session.start(continuous=True,attention_confirmed=True)
        self.assertFalse(session.snapshot()['active'])
        after.assert_called_once()

    def test_expired_explicit_context_never_uses_stale_core_attention(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg = replace(load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json'), memory_path=Path(folder)/'db')
            core = BrainCore.from_config(cfg)
            now = [20.]
            core.voice_session.clock = lambda:now[0]
            try:
                with patch.object(core.audio,'enable_microphone'), patch.object(core.audio,'disable_microphone'):
                    core.observe_attention(person_count=1, attention_to_robot=True, nearby=True, interlocutor_id='old',other_conversation=False)
                    core.voice_session.start(continuous=True,attention_confirmed=True)
                    now[0] += 61
                    self.assertFalse(core.listening_context().attention_to_robot)
            finally:core.close()

    def test_group_can_comment_in_companion(self):
        from volpe.audio_interaction import InteractionGate
        with tempfile.TemporaryDirectory() as folder:
            cfg = replace(load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json'), memory_path=Path(folder)/'db')
            core = BrainCore.from_config(cfg)
            try:
                with patch.object(core.audio, 'enable_microphone'), patch.object(core.audio, 'disable_microphone'):
                    core.voice_session.start(continuous=True, attention_confirmed=True)
                    core.observe_attention(person_count=2, attention_to_robot=True, nearby=True,
                                           interlocutor_id='group', other_conversation=False)
                    ctx = core.listening_context()
                    self.assertEqual(InteractionGate().decide("On a fini le montage.", ctx, core.clock()), "probably_addressed")
                    core.observe_attention(person_count=2, attention_to_robot=False, nearby=True,
                                           interlocutor_id='group', other_conversation=True)
                    self.assertFalse(core.listening_context().attention_to_robot)
                    core.voice_session.stop()
            finally:
                core.close()

    def test_attention_configuration_is_bounded(self):
        for value in (True, 0, 301, float('nan')):
            with self.assertRaises(ValueError):ConversationSettings(value)


if __name__ == '__main__':unittest.main()
