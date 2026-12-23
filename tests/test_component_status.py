"""Read-only status, privacy, post-restart microphone start and safe errors."""
import json
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from volpe.config import load_config
from volpe.core import BrainCore
from volpe.api import CoreServer
from volpe.component_status import SystemTelemetry
from volpe.eyes import EyesConnectionError
from volpe.gaze_settings import GazeSettings
from volpe.voice_session import CapturePreparationError


class ComponentTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        cfg=replace(load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json'),
            memory_path=Path(self.folder.name)/'memory.db',eyes_simulation=True,eyes_firmware='0.5',
            gaze=GazeSettings(simulation=False,hardware_authorized=True))
        self.core=BrainCore.from_config(cfg);self.addCleanup(self.core.close)

    def test_start_after_restart_connects_without_start_or_movement_and_stop_stays_priority(self):
        core=self.core
        with patch.object(core.audio,'enable_microphone'),patch.object(core.audio,'disable_microphone'):
            self.assertIsNone(core.eyes.firmware_mode)
            core.voice_session.start(continuous=True,attention_confirmed=True)
            self.assertEqual(core.eyes.firmware_mode,'STOP')
            self.assertTrue(core.voice_session.snapshot()['active'])
            self.assertTrue(all(command in (b'STATUS\n',b'CAPS\n') for command in core.eyes._serial.writes))
            core.voice_session.stop()
            self.assertFalse(core.voice_session.snapshot()['active'])
            self.assertEqual(core.behavior._manual_depth,0)

    def test_unavailable_eyes_fail_closed_with_fixed_code_and_release_behavior_hold(self):
        with patch.object(self.core.eyes,'connect',side_effect=EyesConnectionError('PRIVATE PORT DETAIL')), \
             patch.object(self.core.audio,'enable_microphone') as capture:
            with self.assertRaises(CapturePreparationError) as caught:
                self.core.voice_session.start(continuous=True,attention_confirmed=True)
            self.assertEqual(caught.exception.code,'eyes_unavailable')
            self.assertNotIn('PRIVATE',str(caught.exception))
            capture.assert_not_called()
            self.assertFalse(self.core.voice_session.snapshot()['active'])
            self.assertEqual(self.core.behavior._manual_depth,0)

    def test_status_contains_counts_not_contents_and_never_connects_or_captures(self):
        core=self.core
        core.memory.remember('PRIVATE_MEMORY_TEST')
        with patch.object(core._telemetry,'snapshot',return_value={}), \
             patch.object(core.eyes,'connect') as connect,patch.object(core.audio,'enable_microphone') as capture:
            state=core.components_state();text=json.dumps(state)
            self.assertEqual(state['memory']['entries'],1)
            self.assertNotIn('PRIVATE_MEMORY_TEST',text)
            self.assertNotIn(str(core.memory.path),text)
            self.assertFalse(state['eyes']['vertical_enabled'])
            self.assertFalse(state['session']['active'])
            connect.assert_not_called();capture.assert_not_called()
            self.assertLess(len(text),30000)

    def test_stale_vision_cannot_report_old_fps_as_current(self):
        with patch.object(self.core.gaze,'snapshot',return_value={'last_frame_age_seconds':1000.,'vision_metrics':{'fps':6.2,'source':'coral-test'},'detections':[{'kind':'person'}]}):
            state=self.core.components_state()['vision']
        self.assertFalse(state['fresh']);self.assertIsNone(state['fps']);self.assertIsNone(state['persons'])

    def test_api_returns_typed_failure_and_read_only_status(self):
        server=CoreServer(('127.0.0.1',0),self.core)
        thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01});thread.start()
        base='http://127.0.0.1:'+str(server.server_port)
        try:
            with patch.object(self.core.eyes,'connect',side_effect=EyesConnectionError('PRIVATE')):
                with self.assertRaises(HTTPError) as caught:
                    urlopen(Request(base+'/audio/session',data=b'{"mode":"continuous","attention_confirmed":true}',
                        headers={'Content-Type':'application/json'}),timeout=3)
                self.assertEqual(caught.exception.code,503)
                self.assertEqual(json.load(caught.exception)['code'],'eyes_unavailable');caught.exception.close()
            with patch.object(self.core._telemetry,'snapshot',return_value={}):
                with urlopen(base+'/components/state',timeout=3) as response:
                    self.assertTrue(json.load(response)['ok'])
        finally:server.shutdown();thread.join(3);server.server_close()


class SystemTests(unittest.TestCase):
    def test_cached_resource_sampling_handles_missing_metrics_and_cpu_delta(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);proc=root/'proc';sys=root/'sys';proc.mkdir();sys.mkdir()
            (proc/'meminfo').write_text('MemTotal: 400000 kB\nMemAvailable: 100000 kB\nSwapTotal: 1000 kB\nSwapFree: 200 kB\n')
            (proc/'stat').write_text('cpu 10 0 10 80 0 0 0 0\n')
            (proc/'uptime').write_text('1234 1')
            now=[0.];probe=SystemTelemetry(root,clock=lambda:now[0],proc=proc,sys=sys)
            def run(command,**kwargs):
                return SimpleNamespace(stdout='[]' if command[0]=='ip' else '')
            with patch('volpe.component_status.subprocess.run',side_effect=run) as commands:
                first=probe.snapshot();self.assertIsNone(first['cpu_percent'])
                now[0]=2.;probe.snapshot();self.assertEqual(commands.call_count,2)
                now[0]=6.;(proc/'stat').write_text('cpu 20 0 20 160 0 0 0 0\n')
                second=probe.snapshot();self.assertEqual(second['cpu_percent'],20.)
                self.assertAlmostEqual(second['memory_available_mib'],97.7,places=1)
                self.assertIsNone(second['temperature_c'])
                self.assertEqual(commands.call_count,4)

    def test_no_linux_metrics_is_reported_as_unknown_without_subprocesses(self):
        with tempfile.TemporaryDirectory() as folder:
            probe=SystemTelemetry(folder,proc=Path(folder)/'absent',sys=Path(folder)/'absent')
            with patch('volpe.component_status.subprocess.run') as commands:
                state=probe.snapshot()
                self.assertIsNone(state['coral_usb_present']);self.assertEqual(state['services'],{})
                commands.assert_not_called()
