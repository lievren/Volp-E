"""Local control UI never starts capture on GET and preserves bounded sessions."""
import json
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from volpe.api import CoreServer
from volpe.config import load_config
from volpe.core import BrainCore


class ConversationUiTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        cfg = replace(load_config(Path(__file__).resolve().parents[1] / 'config/pi-core.json'),
                      memory_path=Path(self.folder.name) / 'memory.db')
        self.core = BrainCore.from_config(cfg)
        self.server = CoreServer(('127.0.0.1', 0), self.core)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .01})
        self.thread.start()
        self.base = 'http://127.0.0.1:' + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(3)
        self.server.server_close()
        self.core.close()
        self.folder.cleanup()

    def post(self, path, data, origin=None):
        headers = {'Content-Type': 'application/json'}
        if origin is not None:
            headers['Origin'] = origin
        return urlopen(Request(self.base + path, data=json.dumps(data).encode(), headers=headers), timeout=4)

    def test_page_and_polling_are_read_only_and_need_no_external_assets(self):
        with patch.object(self.core.audio, 'enable_microphone') as enable:
            for route in ('/', '/conversation'):
                with urlopen(self.base + route, timeout=3) as response:
                    html = response.read().decode('utf-8')
                    self.assertIn('Démarrer la conversation', html)
                    self.assertIn('frame-ancestors', response.headers['Content-Security-Policy'])
                    self.assertNotIn('getUserMedia', html)
                    self.assertNotIn('<script src=', html)
                    self.assertIn('value="60"', html)
            with urlopen(self.base + '/conversation/state', timeout=3) as response:
                state = json.load(response)
                self.assertFalse(state['session']['active'])
                self.assertFalse(state['health']['listening']['microphone_enabled'])
                self.assertIsInstance(state['usage'], dict)
            enable.assert_not_called()

    def test_explicit_start_stop_interrupts_without_conversation_lock(self):
        with patch.object(self.core.audio, 'enable_microphone'), \
             patch.object(self.core.audio, 'disable_microphone') as disable, \
             patch.object(self.core, 'interrupt') as interrupt:
            with self.post('/audio/session', {'seconds': 30, 'attention_confirmed': True}, self.base) as response:
                self.assertTrue(json.load(response)['active'])
            with self.core._conversation:
                with self.post('/conversation/stop', {}, self.base) as response:
                    self.assertFalse(json.load(response)['active'])
            interrupt.assert_called_once()
            disable.assert_called()
            self.assertIsNone(self.core.voice_session.context())

    def test_foreign_page_cannot_open_microphone_and_invalid_stop_is_read_only(self):
        with patch.object(self.core.audio, 'enable_microphone') as enable, \
             patch.object(self.core, 'interrupt') as interrupt:
            for path, data, origin, status in (
                ('/audio/session', {'seconds': 30, 'attention_confirmed': True}, 'http://example.invalid', 403),
                ('/conversation/stop', {'unexpected': True}, self.base, 400),
                ('/audio/session', {'seconds': 61, 'attention_confirmed': True}, self.base, 400)):
                with self.assertRaises(HTTPError) as caught:
                    self.post(path, data, origin)
                self.assertEqual(caught.exception.code, status)
                caught.exception.close()
            enable.assert_not_called()
            interrupt.assert_not_called()

    def test_continuous_interrupt_and_priority_stop_use_the_same_core(self):
        with patch.object(self.core.audio, 'enable_microphone') as enable, \
             patch.object(self.core.audio, 'disable_microphone') as disable, \
             patch.object(self.core, 'interrupt') as interrupt, \
             patch.object(self.core.eyes, 'stop') as eyes_stop:
            with self.post('/audio/session', {'mode':'continuous','attention_confirmed':True}, self.base) as response:
                self.assertEqual(json.load(response)['mode'],'continuous')
            with self.post('/conversation/interrupt', {}, self.base):pass
            self.assertTrue(self.core.voice_session.snapshot()['active'])
            self.core.offline.report_unavailable('text',reason='network')
            self.assertTrue(self.core.voice_session.snapshot()['active'])
            with self.core._conversation:
                with self.post('/interactions/stop', {}, self.base):pass
            self.assertFalse(self.core.voice_session.snapshot()['active'])
            self.assertTrue(self.core.gaze.tracker.stopped)
            enable.assert_called_once();disable.assert_called();eyes_stop.assert_called_once()
            self.assertEqual(interrupt.call_count,2)


if __name__ == '__main__':
    unittest.main()
