"""Cost and per-response limits are explicit and never mistaken for Wi-Fi loss."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock
from volpe.ai import ProviderRouter
from volpe.ai_budget import UsageBudget
from volpe.ai_settings import OpenAISettings
from volpe.ai_types import BudgetExceeded, ProviderProtocolError
from volpe.offline import OfflineController, ServiceOffline
from volpe.config import load_config
from volpe.core import BrainCore


class ServiceLimitTests(unittest.TestCase):
    def test_token_truncation_does_not_poison_the_next_turn_or_retry(self):
        cloud = Mock(cancellable=True)
        cloud.reply.side_effect = [ProviderProtocolError('response_length_limit'),'Une réponse complète.']
        controller = OfflineController(True)
        router = ProviderRouter(cloud,controller=controller)
        try:
            self.assertIn('limite de longueur',router.reply([{'role':'user','content':'Test'}]))
            self.assertNotEqual(controller.snapshot()['channels']['text']['state'],'offline')
            self.assertEqual(router.reply([{'role':'user','content':'Suite'}]),'Une réponse complète.')
            self.assertEqual(cloud.reply.call_count,2)
        finally:router.close()

    def test_daily_audio_and_request_rate_are_reported_without_resetting_spend(self):
        now = [120.]
        with tempfile.TemporaryDirectory() as folder:
            settings = replace(OpenAISettings(),requests_per_minute=1,audio_seconds_per_day=600)
            budget = UsageBudget(Path(folder)/'budget',settings,clock=lambda:now[0])
            try:
                budget.reserve(.001,audio_ms=590000)
                with self.assertRaises(BudgetExceeded) as caught:budget.reserve(.001)
                self.assertEqual(str(caught.exception),'request_rate_limit')
                self.assertEqual(caught.exception.retry_after,60)
                now[0] += 61
                with self.assertRaises(BudgetExceeded) as caught:budget.reserve(.001,audio_ms=10001)
                self.assertEqual(str(caught.exception),'daily_audio')
                self.assertEqual(budget.snapshot()['reserved_usd_today'],.001)
                self.assertEqual(budget.snapshot()['audio_seconds_remaining'],10)
            finally:budget.close()

    def test_safe_detail_and_retry_delay_are_exposed_without_exception_body(self):
        controller = OfflineController(True,clock=lambda:0)
        error = BudgetExceeded('request_rate_limit');error.retry_after=11
        try:
            with self.assertRaises(ServiceOffline):controller.call('stt',Mock(side_effect=error))
            state = controller.snapshot()['channels']['stt']
            self.assertEqual(state['detail'],'request_rate_limit')
            self.assertEqual(state['retry_in_seconds'],11)
        finally:controller.close()

    def test_local_long_voice_diagnostic_does_not_use_ai(self):
        with tempfile.TemporaryDirectory() as folder:
            config = replace(load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json'),memory_path=Path(folder)/'db')
            core = BrainCore.from_config(config)
            core.provider.reply = Mock(side_effect=AssertionError('cloud called'))
            try:
                reply = core.chat('Test de voix longue')
                self.assertEqual(reply['source'],'local_command')
                self.assertGreater(len(reply['text'].split()),85)
                core.provider.reply.assert_not_called()
            finally:core.close()
