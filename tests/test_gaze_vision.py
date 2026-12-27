"""Reuse existing detector outputs; fake the SDK, never load a camera/model."""
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from volpe.api import CoreServer
from volpe.config import load_config
from volpe.core import BrainCore
from dataclasses import replace

ROOT = Path(__file__).resolve().parents[1]


def load_vision():
    spec = importlib.util.spec_from_file_location('gaze_test_vision', ROOT/'vision/face_tracker.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CameraMountTests(unittest.TestCase):
    def test_v4l2_mount_before_inference(self):
        cv = Mock()
        cv.resize.side_effect = lambda frame, *a, **kw: frame
        cv.rotate.side_effect = lambda frame, mode: frame[::-1]
        with patch.dict(sys.modules, {"cv2": cv}), patch.dict(os.environ):
            os.environ.pop("VOLPE_CAMERA_ROTATE_180", None)
            self.assertEqual(load_vision().normalize_frame("ABCD"), "ABCD")
            cv.rotate.assert_not_called()
            os.environ["VOLPE_CAMERA_ROTATE_180"] = "1"
            self.assertEqual(load_vision().normalize_frame("ABCD"), "DCBA")
            cv.rotate.assert_called_once_with("ABCD", cv.ROTATE_180)


class VisionMetadataTests(unittest.TestCase):
    def test_coral_single_invoke_exposes_all_people_and_preserves_legacy_result(self):
        vision = load_vision()
        interpreter = Mock()
        common = types.SimpleNamespace(input_size=lambda _: (300, 300), set_input=Mock())
        boxes = [types.SimpleNamespace(id=0, score=.9, bbox=types.SimpleNamespace(xmin=130, ymin=30, xmax=170, ymax=270)),
                 types.SimpleNamespace(id=0, score=.8, bbox=types.SimpleNamespace(xmin=0, ymin=0, xmax=120, ymax=300)),
                 types.SimpleNamespace(id=2, score=.99, bbox=types.SimpleNamespace(xmin=0, ymin=0, xmax=300, ymax=300))]
        modules = {'pycoral.adapters': types.SimpleNamespace(common=common,
                        detect=types.SimpleNamespace(get_objects=lambda *a: boxes)),
                   'pycoral.utils.edgetpu': types.SimpleNamespace(make_interpreter=lambda _: interpreter),
                   'cv2': types.SimpleNamespace(INTER_LINEAR=1, resize=lambda *a, **kw: 'resized')}
        with patch.dict(sys.modules, modules), patch.dict(os.environ, {'VOLPE_DISABLE_CORAL': '0'}), \
                patch.object(vision.Path, 'exists', return_value=True):
            detector = vision.make_coral_detector()
            result = detector('frame')
        interpreter.invoke.assert_called_once()
        self.assertEqual(len(detector.latest_detections), 2)
        self.assertEqual(detector.source, 'coral-person')
        self.assertAlmostEqual(detector.latest_detections[0]['x'], .5)
        self.assertEqual(detector.latest_detections[0]['track_id'], None)
        self.assertEqual(detector.latest_detections[0]['kind'], 'person')
        # The old endpoint still receives its original signed/negated coordinate.
        self.assertAlmostEqual(result[0], .6)
        self.assertGreaterEqual(detector.inference_ms, 0)

    def test_structured_post_uses_metadata_only_and_legacy_fallback(self):
        vision = load_vision()
        observations = {'version': 1, 'detections': []}
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with patch.dict(os.environ, {'VOLPE_VISION_STRUCTURED': '1'}), \
                patch.object(vision.urllib.request, 'urlopen', return_value=response) as open_url:
            self.assertTrue(vision.post_vision(False, observations=observations))
            self.assertEqual(json.loads(open_url.call_args.args[0].data), observations)
            open_url.assert_called_once()
        with patch.dict(os.environ, {'VOLPE_VISION_STRUCTURED': '1'}), \
                patch.object(vision.urllib.request, 'urlopen', side_effect=[OSError(), response]) as open_url:
            self.assertFalse(vision.post_vision(True, .3, .1, .4, observations=observations))
            self.assertEqual(open_url.call_count, 2)
            self.assertIn('face=1', open_url.call_args.args[0])

    def test_legacy_mode_does_not_change_transport(self):
        vision = load_vision()
        with patch.dict(os.environ, {'VOLPE_VISION_STRUCTURED': '0'}), \
                patch.object(vision.urllib.request, 'urlopen', return_value=Mock()) as open_url:
            vision.post_vision(True, .2, .3, .4, observations={'anything': 'ignored'})
        self.assertIsInstance(open_url.call_args.args[0], str)
        self.assertIn('x=0.200', open_url.call_args.args[0])


class GazeApiTests(unittest.TestCase):
    def test_structured_metadata_selection_and_hardware_fence(self):
        with tempfile.TemporaryDirectory() as folder:
            config = replace(load_config(ROOT/'config/pi-core.json'), memory_path=Path(folder)/'memory.db')
            core = BrainCore.from_config(config)
            server = CoreServer(('127.0.0.1', 0), core)
            thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .01})
            thread.start()
            url = 'http://127.0.0.1:'+str(server.server_port)
            def post(path, value):
                return urlopen(Request(url+path, data=json.dumps(value).encode(),
                                       headers={'Content-Type': 'application/json'}), timeout=3)
            try:
                core.eyes.factory = Mock(side_effect=AssertionError('opened hardware'))
                with post('/api/vision', {'version': 1, 'seq': 1, 'stream_id': 'camera',
                        'captured_at': time.monotonic(), 'detections': []}) as response:
                    self.assertTrue(json.load(response)['ok'])
                with post('/gaze/control', {'enabled': True, 'simulation': True, 'target_point': [.4, .5]}) as response:
                    state = json.load(response)
                    self.assertTrue(state['simulation'])
                    self.assertFalse(state['hardware_compatible'])
                for route, data, code in (('/gaze/control', {'simulation': False}, 409),
                        ('/gaze/control', {'servo': 3}, 400),
                        ('/api/vision', {'version': 1, 'seq': 2, 'stream_id': 'camera',
                         'captured_at': time.monotonic()-10, 'detections': []}, 400)):
                    with self.assertRaises(HTTPError) as error:
                        post(route, data)
                    self.assertEqual(error.exception.code, code)
                    error.exception.close()
                with urlopen(url+'/gaze/state', timeout=3) as response:
                    self.assertFalse(json.load(response)['vertical_actuation'])
                with urlopen(url+'/gaze', timeout=3) as response:
                    self.assertIn('text/html', response.headers['Content-Type'])
                    self.assertIn('Activer la simulation', response.read().decode())
                with core._conversation:
                    with post('/eyes/stop', {}) as response:
                        self.assertEqual(json.load(response)['reply'], 'disabled')
                self.assertEqual(core.gaze.snapshot()['mode'], 'STOP')
                self.assertFalse(core.listening_context().attention_to_robot)
                core.eyes.factory.assert_not_called()
            finally:
                server.shutdown()
                thread.join(3)
                server.server_close()
                core.close()


if __name__ == '__main__':
    unittest.main()
