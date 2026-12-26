"""Service loss/recovery and stale-result exclusion, without real Internet or USB."""
import asyncio
import json
import os
import tempfile
import threading
import unittest
import wave
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from volpe.ai import ProviderRouter
from volpe.ai_settings import OpenAISettings
from volpe.ai_types import BudgetExceeded, ProviderHTTPError, ProviderUnavailable, TurnCancelled
from volpe.audio import AudioManager
from volpe.audio_interaction import InteractionGate, ListeningContext
from volpe.audio_segments import SpeechSegment
from volpe.config import load_config
from volpe.core import BrainCore
from volpe.local_stt import VoskCommandTranscriber
from volpe.offline import OfflineAudioAdapter, OfflineController, OfflineSettings, ServiceOffline
from volpe.openai_provider import OpenAIProvider

ROOT = Path(__file__).resolve().parents[1]
SEGMENT = SpeechSegment(b'\0\0' * 8000, 16000, 500, 0, 'silence')


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.now = [0.0]
        self.controller = OfflineController(True, clock=lambda: self.now[0])
        self.addCleanup(self.controller.close)

    def test_stt_recovery_does_not_replay_failed_or_blocked_segments(self):
        provider = Mock()
        provider.transcribe_segment.side_effect = [TimeoutError(), "Bonjour"]
        adapter = OfflineAudioAdapter(provider, self.controller)
        for segment in (SEGMENT, replace(SEGMENT, pcm=b"blocked")):
            with self.assertRaises(ServiceOffline) as caught:
                adapter.transcribe_segment(segment, None)
            self.assertEqual(caught.exception.reason, "network")
        self.assertEqual(provider.transcribe_segment.call_count, 1)
        self.now[0] = 100
        fresh = replace(SEGMENT, pcm=b"new!")
        self.assertEqual(adapter.transcribe_segment(fresh, None), "Bonjour")
        self.assertIs(provider.transcribe_segment.call_args.args[0], fresh)
        self.assertEqual(provider.transcribe_segment.call_count, 2)
        self.assertEqual(self.controller.snapshot()["channels"]["stt"]["state"], "online")

    def test_network_probe_recovers_before_paid_retry(self):
        probe = Mock(side_effect=[True, TimeoutError(), True])
        self.assertTrue(self.controller.check_service(probe))
        self.controller.report_unavailable("stt")
        self.now[0] = 2.9
        self.assertFalse(self.controller.check_service(probe))
        self.now[0] = 3
        self.assertFalse(self.controller.check_service(probe))
        self.now[0] = 7
        self.assertFalse(self.controller.check_service(probe))
        self.now[0] = 8
        self.assertTrue(self.controller.check_service(probe))
        self.assertEqual(probe.call_count, 3)
        self.assertEqual(self.controller.snapshot()["channels"]["stt"]["state"], "unknown")
        self.assertEqual(self.controller.call("stt", lambda stop: "new"), "new")

    def test_network_recovery_preserves_existing_audio_budget(self):
        with self.assertRaises(ServiceOffline):
            self.controller.call("stt", Mock(side_effect=BudgetExceeded("daily_budget")))
        self.controller.report_unavailable("text")
        self.now[0] = 3
        self.assertTrue(self.controller.check_service(lambda *args: True))
        self.assertEqual(self.controller.snapshot()["channels"]["stt"]["detail"], "daily_budget")

    def test_recovery_after_minute_outage_never_replays_audio(self):
        probe = Mock(side_effect=lambda *args: self.now[0] >= 60)
        self.controller.report_unavailable("stt")
        for second in range(1, 67):
            self.now[0] = second
            if self.controller.check_service(probe):
                break
        self.assertEqual(second, 66)
        self.assertEqual(probe.call_count, 8)
        self.assertEqual(self.controller.snapshot()["metrics"].get("attempts", 0), 0)
        self.assertFalse(self.controller.check_service(probe))

    def test_wifi_is_not_assumed_to_prove_service_access(self):
        self.assertEqual(self.controller.snapshot()['mode'], 'unknown')
        self.assertFalse(self.controller.check_service(lambda stop, timeout: False))
        self.assertEqual(self.controller.snapshot()['mode'], 'offline')

    def test_failure_backoff_and_recovery_execute_only_new_requests(self):
        cloud = Mock()
        cloud.reply.side_effect = [TimeoutError(), 'réponse au nouveau tour']
        router = ProviderRouter(cloud, controller=self.controller)
        first = [{'role': 'user', 'content': 'premier tour'}]
        second = [{'role': 'user', 'content': 'nouveau tour'}]
        self.assertIn('mode local', router.reply(first))
        router.reply(first)
        self.assertEqual(cloud.reply.call_count, 1)
        self.now[0] = 31
        self.assertEqual(router.reply(second), 'réponse au nouveau tour')
        self.assertEqual(cloud.reply.call_count, 2)
        self.assertEqual(cloud.reply.call_args.args[0], second)
        self.assertEqual(self.controller.snapshot()['mode'], 'online')

    def test_stale_late_result_cannot_escape_after_loss_and_recovery(self):
        entered, release = threading.Event(), threading.Event()
        results = []
        def request(token):
            entered.set()
            release.wait(2)
            return 'STALE PRIVATE ANSWER'
        def run():
            try:
                results.append(self.controller.call('text', request))
            except ServiceOffline:
                results.append('discarded')
        thread = threading.Thread(target=run)
        thread.start()
        try:
            self.assertTrue(entered.wait(1))
            self.controller.report_unavailable()
            self.now[0] = 31
            self.assertEqual(self.controller.call('text', lambda token: 'fresh'), 'fresh')
            release.set()
            thread.join(2)
            self.assertEqual(results, ['discarded'])
            self.assertEqual(self.controller.snapshot()['mode'], 'online')
        finally:
            release.set()
            thread.join(2)

    def test_loss_cancels_all_in_flight_network_work_cooperatively(self):
        entered, stopped = threading.Event(), threading.Event()
        def request(token):
            entered.set()
            for _ in range(100):
                if token.is_set():
                    stopped.set()
                    raise TurnCancelled('turn_interrupted')
                threading.Event().wait(0.01)
        errors = []
        def run():
            try:
                self.controller.call('stt', request)
            except ServiceOffline:
                errors.append('network_cancelled')
        thread = threading.Thread(target=run)
        thread.start()
        try:
            self.assertTrue(entered.wait(1))
            self.controller.report_unavailable('text', reason='network')
            self.assertTrue(stopped.wait(1))
        finally:
            thread.join(2)
        self.assertEqual(errors, ['network_cancelled'])

    def test_user_cancellation_does_not_mark_service_offline(self):
        cancel = threading.Event()
        def request(token):
            cancel.set()
            raise TurnCancelled('turn_interrupted')
        with self.assertRaises(TurnCancelled):
            self.controller.call('text', request, cancel)
        self.assertEqual(self.controller.snapshot()['mode'], 'unknown')

    def test_tts_service_failure_does_not_disable_working_text(self):
        self.controller.call('text', lambda token: 'ok')
        with self.assertRaises(ServiceOffline):
            self.controller.call('tts', Mock(side_effect=ProviderHTTPError(503)))
        self.assertEqual(self.controller.snapshot()['mode'], 'degraded')
        self.assertEqual(self.controller.call('text', lambda token: 'encore'), 'encore')

    def test_budget_or_auth_failure_is_not_cleared_by_metadata_probe(self):
        for error in (BudgetExceeded('budget_exceeded'), ProviderHTTPError(401)):
            controller = OfflineController(True, clock=lambda: self.now[0])
            with self.assertRaises(ServiceOffline):
                controller.call('text', Mock(side_effect=error))
            self.now[0] += 301
            controller.check_service(lambda stop, timeout: True)
            self.assertEqual(controller.snapshot()['channels']['text']['state'], 'offline')
            controller.close()

    def test_probe_proves_reachability_but_not_generation(self):
        self.assertTrue(self.controller.check_service(lambda stop, timeout: True))
        self.assertEqual(self.controller.snapshot()['mode'], 'recovering')
        self.assertEqual(self.controller.snapshot()['channels']['stt']['state'], 'unknown')
        self.controller.call('text', lambda token: 'réponse')
        self.assertEqual(self.controller.snapshot()['mode'], 'online')

    def test_probe_race_cannot_poison_a_newer_successful_request(self):
        def probe(stop, timeout):
            self.controller.call('text', lambda token: 'newer success')
            raise TimeoutError()
        self.controller.check_service(probe)
        self.assertEqual(self.controller.snapshot()['mode'], 'online')

    def test_busy_is_not_an_internet_failure(self):
        with self.assertRaises(ServiceOffline):
            self.controller.call('text', Mock(side_effect=ProviderUnavailable('provider_busy')))
        self.controller.check_service(Mock(side_effect=ProviderUnavailable('provider_busy')))
        self.assertEqual(self.controller.snapshot()['mode'], 'unknown')

    def test_single_half_open_attempt_and_bounded_concurrency(self):
        self.controller.report_unavailable()
        self.now[0] = 31
        entered, release = threading.Event(), threading.Event()
        def request(token):
            entered.set()
            release.wait(2)
            return 'ok'
        thread = threading.Thread(target=lambda: self.controller.call('text', request))
        thread.start()
        try:
            self.assertTrue(entered.wait(1))
            with self.assertRaises(ServiceOffline):
                self.controller.call('text', lambda token: 'second forbidden')
        finally:
            release.set()
            thread.join(2)

    def test_no_spontaneous_or_repeated_network_announcements(self):
        self.controller.report_unavailable()
        self.assertIsNone(self.controller.take_notice())
        self.assertIn('mode local', self.controller.take_notice(relevant=True))
        self.assertIsNone(self.controller.take_notice(relevant=True))
        self.now[0] = 301
        self.controller.call('text', lambda token: 'ok')
        self.assertIn('de nouveau', self.controller.take_notice(relevant=True))
        self.assertIsNone(self.controller.take_notice(relevant=True))

    def test_finishing_old_work_does_not_release_a_new_recovery_trial(self):
        old_entered, old_release = threading.Event(), threading.Event()
        new_entered, new_release = threading.Event(), threading.Event()
        errors = []
        def old_request(token):
            old_entered.set()
            old_release.wait(2)
            return 'old'
        def new_request(token):
            new_entered.set()
            new_release.wait(2)
            return 'new'
        def run(function):
            try:
                self.controller.call('text', function)
            except ServiceOffline:
                errors.append('discarded')
        old = threading.Thread(target=run, args=(old_request,))
        new = threading.Thread(target=run, args=(new_request,))
        old.start()
        try:
            self.assertTrue(old_entered.wait(1))
            self.controller.report_unavailable()
            self.now[0] = 31
            new.start()
            self.assertTrue(new_entered.wait(1))
            old_release.set()
            old.join(1)
            with self.assertRaises(ServiceOffline):
                self.controller.call('text', lambda token: 'extra forbidden trial')
        finally:
            old_release.set()
            new_release.set()
            old.join(2)
            if new.ident is not None:
                new.join(2)
        self.assertEqual(errors, ['discarded'])

    def test_monitor_is_single_and_stops_without_waiting_for_timer(self):
        entered = threading.Event()
        def probe(stop, timeout):
            entered.set()
            stop.wait(2)
            return True
        provider = SimpleNamespace(supports_service_probe=True, probe_service=probe)
        self.controller.start(provider)
        self.assertTrue(entered.wait(1))
        thread = self.controller._thread
        self.controller.start(provider)
        self.assertIs(self.controller._thread, thread)
        self.controller.close()
        self.assertFalse(thread.is_alive())

    def test_disabled_channels_stay_disabled(self):
        controller = OfflineController(True, enabled_channels=('text',))
        try:
            controller.report_unavailable()
            self.assertEqual(controller.snapshot()['channels']['tts']['state'], 'disabled')
            with self.assertRaises(ServiceOffline):
                controller.call('tts', lambda token: 'forbidden')
        finally:
            controller.close()

    def test_settings_and_inputs_are_validated(self):
        for values in ({'monitor_enabled': 1}, {'probe_interval_seconds': 0},
                       {'probe_timeout_seconds': float('nan')}, {'max_retry_seconds': 0}):
            with self.assertRaises(ValueError):
                OfflineSettings(**values)
        with self.assertRaises(ValueError):
            self.controller.report_unavailable(reason='wifi_disconnected')


class LocalAudioTests(unittest.TestCase):
    def test_offline_transcription_uses_installed_adapter_and_never_cloud_replay(self):
        controller = OfflineController(True)
        self.addCleanup(controller.close)
        cloud, local = Mock(), Mock()
        cloud.transcribe_segment.side_effect = TimeoutError()
        local.transcribe_segment.return_value = 'cligne des yeux'
        adapter = OfflineAudioAdapter(cloud, controller, local)
        cancel = threading.Event()
        self.assertEqual(adapter.transcribe_segment(SEGMENT, cancel), 'cligne des yeux')
        self.assertEqual(adapter.transcribe_segment(SEGMENT, cancel), 'cligne des yeux')
        cloud.transcribe_segment.assert_not_called()
        self.assertEqual(local.transcribe_segment.call_count, 2)

    def test_unknown_local_speech_uses_cloud_only_when_available(self):
        now = [0]
        controller = OfflineController(True, clock=lambda: now[0])
        self.addCleanup(controller.close)
        cloud, local = Mock(), Mock()
        local.transcribe_segment.return_value = ''
        cloud.transcribe_segment.side_effect = [TimeoutError(), 'Bonjour de nouveau']
        adapter = OfflineAudioAdapter(cloud, controller, local)
        self.assertEqual(adapter.transcribe_segment(SEGMENT, threading.Event()), '')
        self.assertEqual(adapter.transcribe_segment(SEGMENT, threading.Event()), '')
        self.assertEqual(cloud.transcribe_segment.call_count, 1)
        now[0] = 31
        self.assertEqual(adapter.transcribe_segment(SEGMENT, threading.Event()), 'Bonjour de nouveau')
        self.assertEqual(cloud.transcribe_segment.call_count, 2)

    def test_user_cancelled_stt_never_falls_back_to_local(self):
        controller = OfflineController(True)
        self.addCleanup(controller.close)
        cancel, local = threading.Event(), Mock()
        cancel.set()
        with self.assertRaises(TurnCancelled):
            OfflineAudioAdapter(Mock(), controller, local).transcribe_segment(SEGMENT, cancel)
        local.transcribe_segment.assert_not_called()

    def test_cloud_tts_loss_speaks_once_locally(self):
        controller = OfflineController(True)
        self.addCleanup(controller.close)
        cloud, runner = Mock(), Mock()
        cloud.synthesize_sync.side_effect = TimeoutError()
        audio = AudioManager(enabled=True, runner=runner)
        audio.attach_synthesizer(OfflineAudioAdapter(cloud, controller))
        self.assertEqual(audio.speak('Bonjour'), 'spoken')
        runner.assert_called_once()
        self.assertEqual(audio.speak('Deuxième phrase'), 'spoken')
        self.assertEqual(cloud.synthesize_sync.call_count, 1)

    def test_registered_wav_can_play_without_cloud_or_tts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bonjour.wav'
            with wave.open(str(path), 'wb') as clip:
                clip.setnchannels(1)
                clip.setsampwidth(2)
                clip.setframerate(16000)
                clip.writeframes(b'\0\0' * 1600)
            audio = AudioManager(enabled=True, runner=Mock())
            audio.register_local_phrase('Salut ! Je suis là.', path)
            audio.attach_synthesizer(Mock())
            with patch.object(audio, '_play_process', return_value='spoken') as play:
                self.assertEqual(audio.speak('Salut ! Je suis là.', local_only=True), 'spoken')
                self.assertEqual(play.call_args.args[0][0], 'aplay')
                self.assertEqual(len(play.call_args.args[1]), 3200)
            audio._synthesizer.synthesize_sync.assert_not_called()
            path.unlink()
            self.assertEqual(audio.speak('Salut ! Je suis là.', local_only=True), 'spoken')
            audio.runner.assert_called_once()

    def test_local_vosk_rejects_unknown_low_confidence_and_multiple_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            recognizer = Mock()
            recognizer.AcceptWaveform.return_value = False
            module = Mock()
            module.KaldiRecognizer.return_value = recognizer
            adapter = VoskCommandTranscriber(tmp, vosk_module=module)
            def result(text, confidence):
                recognizer.FinalResult.return_value = json.dumps({'text': text, 'result': [{'conf': confidence}]})
                return adapter.transcribe_segment(SEGMENT, threading.Event())
            self.assertEqual(result('cligne des yeux', .99), 'cligne des yeux')
            self.assertEqual(result('cligne des yeux', .4), '')
            self.assertEqual(result('une conversation entendue', .99), '')
            self.assertEqual(result('arrête les yeux démarre les yeux', .99), '')
            self.assertEqual(module.Model.call_count, 1)
            self.assertIn('[unk]', module.KaldiRecognizer.call_args.args[2])

    def test_local_commands_still_need_fresh_attention_and_single_person(self):
        gate = InteractionGate()
        context = ListeningContext(0, 1, True, True, False, 'person')
        self.assertEqual(gate.decide('cligne des yeux', context, 0), 'probably_addressed')
        self.assertEqual(gate.decide('cligne des yeux', replace(context, other_conversation=True), 0), 'uncertain_context')
        self.assertEqual(gate.decide('cligne des yeux', context, 5), 'uncertain_context')


class CoreOfflineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        config = replace(load_config(ROOT / 'config/pi-core.json'),
                         memory_path=Path(self.tmp.name) / 'memory.db', eyes_simulation=True)
        self.core = BrainCore.from_config(config)
        self.addCleanup(self.core.close)

    def test_local_hardware_and_memory_work_with_no_pc_and_no_cloud(self):
        self.core.provider.reply = Mock(side_effect=AssertionError('no cloud needed'))
        for text in ('démarre les yeux', 'cligne des yeux', 'mode repos', 'arrête les yeux'):
            result = self.core.chat(text)
            self.assertEqual(result['source'], 'local_command')
            self.assertEqual(result['text'], "D'accord.")
        self.assertEqual(self.core.eyes.firmware_mode, 'STOP')
        self.core.chat('Souviens-toi que mon robot est Volp-E')
        self.assertEqual(len(self.core.memory.facts()), 1)

    def test_recovery_never_replays_a_hardware_command(self):
        self.core.eyes.blink = Mock()
        self.core.chat('cligne des yeux')
        cloud = Mock()
        cloud.reply.side_effect = [TimeoutError(), 'Reprise normale']
        self.core.provider = ProviderRouter(cloud, retry_seconds=1)
        self.core.offline = self.core.provider.controller
        self.core.chat('une première question')
        self.core.offline._circuits['text'].retry_at = 0
        result = self.core.chat('une nouvelle question')
        self.assertEqual(result['text'], 'Reprise normale')
        self.core.eyes.blink.assert_called_once()
        self.assertEqual(cloud.reply.call_count, 2)

    def test_local_speech_commands_cut_microphone_silence_and_initiatives(self):
        self.core.audio.disable_microphone = Mock()
        self.core.chat('coupe le microphone')
        self.core.audio.disable_microphone.assert_called_once()
        self.core.chat('mode silencieux')
        self.assertTrue(self.core.audio.silent)
        self.core.chat('désactive les initiatives')
        self.assertFalse(self.core.behavior.snapshot()['initiatives_enabled'])

    def test_outage_during_chat_preserves_eyes_and_discards_late_cloud_answer(self):
        self.core.chat('démarre les yeux')
        entered, release = threading.Event(), threading.Event()
        class SlowService:
            cancellable = True
            def reply(self, messages, cancelled=None):
                entered.set()
                release.wait(2)
                return 'LATE CLOUD ANSWER'
        self.core.provider = ProviderRouter(SlowService())
        self.core.offline = self.core.provider.controller
        results = []
        thread = threading.Thread(target=lambda: results.append(self.core.chat('une question')))
        thread.start()
        try:
            self.assertTrue(entered.wait(1))
            self.core.offline.report_unavailable()
            release.set()
            thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertEqual(results[0]['source'], 'offline')
            self.assertNotIn('LATE CLOUD', json.dumps(self.core.memory.messages()))
            self.assertEqual(self.core.eyes.firmware_mode, 'IDLE')
        finally:
            release.set()
            thread.join(2)


class NativeProviderRecoveryTests(unittest.TestCase):
    def test_model_probe_sends_no_user_data_and_reserves_no_generation_budget(self):
        async def request(path, **kwargs):
            self.assertEqual(path, '/models/' + OpenAISettings().text_model)
            self.assertNotIn('payload', kwargs)
            return {'id': OpenAISettings().text_model, 'object': 'model'}
        budget = Mock()
        provider = OpenAIProvider(OpenAISettings(), budget, transport=SimpleNamespace(request=request))
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'test-only'}):
            self.assertTrue(provider.probe_service(threading.Event(), 1))
        budget.reserve.assert_not_called()

    def test_ambiguous_post_network_failure_is_not_retried(self):
        calls = []
        async def request(path, **kwargs):
            calls.append(path)
            raise ProviderUnavailable('provider_network_error')
        provider = OpenAIProvider(OpenAISettings(retry_attempts=3), Mock(),
                                  transport=SimpleNamespace(request=request))
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'test-only'}), self.assertRaises(ProviderUnavailable):
            provider.reply([{'role': 'user', 'content': 'pas de répétition'}])
        self.assertEqual(calls, ['/responses'])

    def test_ambiguous_http_server_failure_is_not_retried(self):
        calls = []
        async def request(path, **kwargs):
            calls.append(path)
            raise ProviderHTTPError(503)
        provider = OpenAIProvider(OpenAISettings(retry_attempts=3), Mock(),
                                  transport=SimpleNamespace(request=request))
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'test-only'}), self.assertRaises(ProviderHTTPError):
            provider.reply([{'role': 'user', 'content': 'pas de répétition'}])
        self.assertEqual(calls, ['/responses'])


if __name__ == '__main__':
    unittest.main()
