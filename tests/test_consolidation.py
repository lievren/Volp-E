"""Peripheral transform and security guards, without network or actuators."""
import unittest
from dataclasses import replace
from unittest.mock import patch
from volpe.gaze import horizontal_target,GazeTracker
from volpe.gaze_settings import GazeSettings
from volpe.eyes import EyesController
from volpe.ai_transport import websocket_connection
from volpe.ai_types import ProviderUnavailable
from tools.project_audit import inspect_bytes


class ConsolidationTests(unittest.TestCase):
    def test_edge_correction_preserves_centre_symmetry_and_monotonicity(self):
        cfg=GazeSettings(tracking_gain=1.5,edge_softening=.08)
        old=replace(cfg,edge_softening=0)
        for x in (.3,.4,.5,.6,.7):
            self.assertAlmostEqual(horizontal_target(x,cfg),horizontal_target(x,old))
        values=[horizontal_target(i/1000,cfg) for i in range(1001)]
        self.assertTrue(all(a<=b for a,b in zip(values,values[1:])))
        self.assertGreater(values[0],0);self.assertLess(values[-1],1)
        for i in range(1001):self.assertAlmostEqual(values[i]+values[1000-i],1)
        inverted=replace(cfg,invert_x=True)
        for i in range(1001):self.assertAlmostEqual(horizontal_target(i/1000,inverted),values[1000-i])

    def test_invalid_softening_rejected(self):
        for value in (-.01,.21,True,float('nan')):
            with self.assertRaises(ValueError):GazeSettings(edge_softening=value)

    def test_fast_tracking_does_not_truncate_expression_and_stop_preempts(self):
        now=[0.];tracker=GazeTracker(GazeSettings(manual_hold_seconds=.1),clock=lambda:now[0])
        tracker.note_command('EXPR:TIRED');now[0]=1.1
        self.assertEqual(tracker.mode(),'MANUAL')
        tracker.note_command('STOP');self.assertEqual(tracker.mode(),'STOP')

    def test_v010_profile_uses_existing_xy_contract(self):
        eyes=EyesController(simulate=True,firmware_version='0.10');self.addCleanup(eyes.close)
        eyes.connect();eyes.start()
        eyes.send_tracking_intent('CAPS',lambda:True)
        eyes.send_tracking_intent('MODE:TRACKING',lambda:True)
        self.assertEqual(eyes.send_tracking_intent('GAZE:XY:500:750',lambda:True).raw,'OK:GAZE:XY:500:750')
        eyes.stop()

    def test_vulnerable_optional_transport_is_refused_before_connect(self):
        for version in ('15.0.1','17.3','17.4rc1'):
            with patch('importlib.metadata.version',return_value=version):
                with self.assertRaises(ProviderUnavailable):websocket_connection('model','not-a-secret',1)

    def test_secret_scan_never_returns_matched_material(self):
        sample=b'password = "'+b'x'*24+b'"'
        found=inspect_bytes(sample)
        self.assertTrue(found)
        self.assertNotIn('x'*24,str(found))
