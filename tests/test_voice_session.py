"""An explicit microphone lease must expire, revoke context and avoid extra workers."""
import threading
import time
import unittest
import json
import tempfile
from dataclasses import replace
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from unittest.mock import Mock, patch
from volpe.voice_session import ExplicitVoiceSession, VoiceSessionBusy
from volpe.config import load_config
from volpe.core import BrainCore
from volpe.api import CoreServer
from volpe.gaze_settings import GazeSettings


class SessionTests(unittest.TestCase):
    def test_attentive_hold_survives_a_chat_and_releases_only_when_session_ends(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg=replace(load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json'),
                        memory_path=Path(folder)/'db',eyes_simulation=True,eyes_firmware='0.5',
                        gaze=GazeSettings(enabled=True,simulation=False,hardware_authorized=True))
            core=BrainCore.from_config(cfg)
            try:
                core.eyes.start()
                with patch.object(core.audio,'enable_microphone'),patch.object(core.audio,'disable_microphone'):
                    core.voice_session.start(5,attention_confirmed=True)
                    self.assertEqual(core.eyes.firmware_mode,'INTERACTION')
                    core.chat('Bonjour')
                    self.assertTrue(core.gaze.tracker.interaction)
                    core._expressions_enabled=True
                    core.provider.mode='cloud';core.provider.last_expression='HAPPY'
                    with patch.object(core.provider,'reply',return_value='Une réponse de test'):
                        core.chat('Question de test')
                    self.assertTrue(core.gaze.snapshot()['listening_hold'])
                    # Expiry while a reply is active must not leak a behavior lease.
                    core.behavior.begin_interaction()
                    with core._conversation:
                        core.voice_session.stop()
                    core.behavior.end_interaction()
                    self.assertEqual(core.behavior._manual_depth,0)
                    core._release_listening_hold()
                    self.assertFalse(core.gaze.tracker.interaction)
                self.assertNotIn(b'BLINK\n',core.eyes._serial.writes)
            finally:core.close()

    def test_expiration_releases_real_timer_and_revokes_attention(self):
        mic={'enabled':False};stopped=threading.Event()
        audio=Mock()
        audio.listening_status.side_effect=lambda:{'microphone_enabled':mic['enabled']}
        audio.enable_microphone.side_effect=lambda:mic.update(enabled=True)
        def disable():
            mic['enabled']=False;stopped.set()
        audio.disable_microphone.side_effect=disable
        session=ExplicitVoiceSession(audio)
        try:
            session.start(1,attention_confirmed=True)
            self.assertTrue(mic['enabled'])
            self.assertTrue(session.context().attention_to_robot)
            self.assertTrue(audio.prime_interaction.call_args.args[0].attention_to_robot)
            with self.assertRaises(VoiceSessionBusy):session.start(1,attention_confirmed=True)
            self.assertTrue(stopped.wait(3))
            self.assertIsNone(session.context())
            self.assertFalse(session.snapshot()['active'])
            self.assertFalse(mic['enabled'])
            self.assertEqual(audio.enable_microphone.call_count,1)
            self.assertEqual(audio.disable_microphone.call_count,1)
        finally:session.close()

    def test_invalid_or_unconfirmed_requests_never_capture(self):
        audio=Mock();session=ExplicitVoiceSession(audio)
        for value in (0,61,True,float('nan'),'30'):
            with self.assertRaises(ValueError):session.start(value,attention_confirmed=True)
        for confirmation in (False,None,1,'yes'):
            with self.assertRaises(ValueError):session.start(30,attention_confirmed=confirmation)
        audio.enable_microphone.assert_not_called()
        audio.listening_status.return_value={'microphone_enabled':True}
        with self.assertRaises(VoiceSessionBusy):session.start(30,attention_confirmed=True)
        session.close()
        audio.disable_microphone.assert_not_called()

    def test_expired_clock_and_old_timer_cannot_authorize_or_stop_a_new_session(self):
        now=[10.]
        class Timer:
            def __init__(self,seconds,callback):self.callback=callback
            def start(self):pass
            def cancel(self):pass
        audio=Mock();audio.listening_status.return_value={'microphone_enabled':False}
        session=ExplicitVoiceSession(audio,clock=lambda:now[0],timer_factory=Timer)
        session.start(2,attention_confirmed=True)
        old=session._timer
        now[0]=13
        self.assertIsNone(session.context())
        session.stop()
        session.start(2,attention_confirmed=True)
        old.callback()
        self.assertTrue(session.snapshot()['active'])
        self.assertIsNotNone(session.context())
        self.assertEqual(audio.disable_microphone.call_count,1)
        session.close()

    def test_api_requires_confirmed_attention_and_mic_off_revokes_session(self):
        with tempfile.TemporaryDirectory() as folder:
            config=replace(load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json'),
                           memory_path=Path(folder)/'memory.db')
            core=BrainCore.from_config(config)
            server=CoreServer(('127.0.0.1',0),core)
            thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01})
            thread.start()
            base='http://127.0.0.1:'+str(server.server_port)
            def post(path,data):
                return urlopen(Request(base+path,data=json.dumps(data).encode(),
                               headers={'Content-Type':'application/json'}),timeout=3)
            try:
                with patch.object(core.audio,'enable_microphone') as enable, \
                     patch.object(core.audio,'disable_microphone') as disable:
                    with self.assertRaises(HTTPError) as error:
                        post('/audio/session',{'seconds':30,'attention_confirmed':False})
                    self.assertEqual(error.exception.code,400);error.exception.close()
                    enable.assert_not_called()
                    with post('/audio/session',{'seconds':5,'attention_confirmed':True}) as response:
                        self.assertTrue(json.load(response)['active'])
                    self.assertTrue(core.listening_context().attention_to_robot)
                    with self.assertRaises(HTTPError) as error:
                        post('/audio/session',{'seconds':5,'attention_confirmed':True})
                    self.assertEqual(error.exception.code,409);error.exception.close()
                    with post('/audio/microphone',{'enabled':False}) as response:json.load(response)
                    self.assertFalse(core.voice_session.snapshot()['active'])
                    self.assertFalse(core.listening_context().attention_to_robot)
                    disable.assert_called()
            finally:
                server.shutdown();thread.join(3);server.server_close();core.close()


if __name__=='__main__':unittest.main()
