"""Audit changes: fake providers, simulated serial and fake systemctl only."""
import json,tempfile,unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from volpe.config import load_config
from volpe.core import BrainCore
from volpe.performance import ConversationPerformance
from volpe.power import PowerError
from volpe.memory import MemoryManager

class PerformanceTests(unittest.TestCase):
    def test_bounded_content_free_trace_and_missing_metrics(self):
        now=[1.];p=ConversationPerformance(lambda:now[0],capacity=2)
        for _ in range(4):
            token=p.begin();p.mark('request_start');now[0]+=.5;p.mark('response_end');p.finish(token)
        state=p.snapshot();self.assertEqual(state['turns'],2)
        self.assertEqual(state['stats']['provider']['median_ms'],500)
        self.assertIsNone(state['stats']['first_token']['p95_ms'])
        self.assertNotIn('content',json.dumps(state))
        with self.assertRaises(ValueError):p.mark('transcript')
    def test_nested_trace_and_renderer_feedback_after_turn(self):
        now=[1.];p=ConversationPerformance(lambda:now[0]);token=p.begin('audio')
        self.assertIsNone(p.begin('text'));p.mark('playback_launch');p.expect_mouth(3)
        p.mark('playback_end');p.expect_listening();p.finish(token)
        now[0]=2.;p.mouth_feedback({'seq':3,'state':'speaking','at':1.1});p.listening_ready()
        state=p.snapshot()['stats'];self.assertEqual(state['mouth_sync']['median_ms'],100)
        self.assertEqual(state['return_to_listening']['median_ms'],1000)

class CheckpointTests(unittest.TestCase):
    def test_context_matches_original_selection_and_character_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            m=MemoryManager(Path(folder)/'m.db')
            try:
                for i in range(30):m.set_preference(str(i),'é"'+str(i)+'x'*200)
                expected=[]
                for e in m.list(limit=m.settings.context_items):
                    item={'text':e.text,'kind':e.kind,'subject':e.subject,'key':e.key}
                    if len(json.dumps(expected+[item],ensure_ascii=False))<=m.settings.context_characters:expected.append(item)
                self.assertEqual(m.context(),expected)
            finally:m.close()
    def test_checkpoint_is_explicit_bounded_restored_once_and_facts_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'m.db';m=MemoryManager(path)
            m.remember('préférence');m.record_turn('question','réponse');m.checkpoint_history();m.close()
            m=MemoryManager(path);self.assertEqual(len(m.messages()),2);self.assertEqual(len(m.list()),1);m.close()
            m=MemoryManager(path);self.assertEqual(m.messages(),[]);m.close()
    def test_edit_invalidates_checkpoint_and_expired_is_not_restored(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'m.db';m=MemoryManager(path,clock=lambda:100.)
            entry=m.add('avant');m.record_turn('question','avant');m.checkpoint_history()
            m.update(entry.id,'après');m.close();m=MemoryManager(path,clock=lambda:101.)
            self.assertEqual(m.messages(),[]);m.record_turn('autre','réponse');m.checkpoint_history(60);m.close()
            m=MemoryManager(path,clock=lambda:162.);self.assertEqual(m.messages(),[]);m.close()

    def test_history_checkpoint_can_be_disabled_in_central_configuration(self):
        from volpe.memory_settings import MemorySettings
        with tempfile.TemporaryDirectory() as folder:
            m=MemoryManager(Path(folder)/'m.db',settings=MemorySettings(shutdown_history_seconds=0))
            try:
                m.record_turn('question','réponse');self.assertTrue(m.checkpoint_history()['disabled'])
                self.assertIsNone(m._db.execute("SELECT name FROM sqlite_master WHERE name='dialogue_checkpoint'").fetchone())
            finally:m.close()

class PowerTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        cfg=load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json')
        self.cfg=replace(cfg,memory_path=Path(self.folder.name)/'m.db',eyes_simulation=True,eyes_firmware='0.14',gaze=replace(cfg.gaze,travel_profile='v06-expanded',safe_min_us=1100,safe_max_us=2400))
        self.core=BrainCore.from_config(self.cfg);self.addCleanup(self.core.close)
    def test_dry_run_has_no_effect_or_serial_connection(self):
        before=self.core.gaze.snapshot()['enabled']
        result=self.core.power.prepare('a'*32,True)
        self.assertTrue(result['simulated']);self.assertFalse(self.core.power.active)
        self.assertEqual(self.core.gaze.snapshot()['enabled'],before);self.assertIsNone(self.core.eyes._serial)
        self.assertFalse(self.core.power.path.exists())
    def test_prepare_never_starts_stopped_eyes_and_latches_same_boot(self):
        c=self.core;c.eyes.connect();c.memory.record_turn('question','réponse')
        result=c.power.prepare('a'*32)
        self.assertTrue(result['servo_stop_confirmed']);self.assertFalse(result['parked'])
        self.assertNotIn(b'START\n',c.eyes._serial.writes)
        self.assertTrue(c.power.prepare('a'*32)['duplicate'])
        with self.assertRaises(PowerError):c.chat('bonjour')
        with self.assertRaises(PowerError):c.eyes.happy()
        c.eyes.stop()
        other=BrainCore.from_config(self.cfg)
        try:self.assertTrue(other.power.active);self.assertFalse(other.start_eyes())
        finally:other.close()
    def test_failed_stop_prevents_prepared_result(self):
        self.core.eyes.connect()
        with patch.object(self.core.eyes,'stop',return_value='ERR:STOP'):
            with self.assertRaises(PowerError):self.core.power.prepare('a'*32)
        self.assertEqual(self.core.power.phase,'error');self.assertTrue(self.core.power.active)
    def test_invalid_marker_fails_closed(self):
        self.core.power.path.write_text('{}')
        from volpe.power import PowerPreparation
        self.assertTrue(PowerPreparation(self.core).active)

    def test_priority_stop_cancels_parking_and_never_restarts(self):
        c=self.core;c.eyes.start()
        def stop_during_settle(seconds):
            c.eyes.stop();return True
        with patch.object(c.power.cancelled,'wait',side_effect=stop_during_settle):
            result=c.power.prepare('a'*32)
        self.assertFalse(result['parked']);self.assertTrue(result['servo_stop_confirmed'])
        commands=c.eyes._serial.writes
        self.assertEqual(commands.count(b'START\n'),1)
        self.assertEqual(commands[-1],b'STOP\n')
