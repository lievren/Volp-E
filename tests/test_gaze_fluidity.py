"""Sensitivity/speed changes stay within the previously validated firmware travel."""
import unittest
from dataclasses import replace
from volpe.gaze import GazeTracker
from volpe.gaze_models import Detection
from volpe.gaze_settings import GazeSettings,position_to_us

class FluidityTests(unittest.TestCase):
    def test_gain_preserves_asymmetric_centre_clamps_and_direction(self):
        settings=GazeSettings(tracking_gain=1.5,filter_seconds=.03)
        for x,expected in ((0.,0.),(.4,.35),(.5,.5),(.6,.65),(1.,1.)):
            tracker=GazeTracker(settings,clock=lambda:0.)
            detection=Detection(x,.5,(max(0,x-.01),.4,min(1,x+.01),.6),.9)
            tracker._update_target(detection,10.)
            self.assertAlmostEqual(tracker.filtered_x,expected)
            self.assertGreaterEqual(position_to_us(tracker.filtered_x),1300)
            self.assertLessEqual(position_to_us(tracker.filtered_x),2200)
        with self.assertRaises(ValueError):GazeSettings(tracking_gain=float('nan'))

    def test_faster_profile_respects_velocity_and_serial_rate(self):
        baseline=GazeSettings(enabled=True,max_speed=.12,command_hz=5,dead_zone=.004,command_delta=.002)
        faster=replace(baseline,tracking_gain=1.5,max_speed=.28,command_hz=10,filter_seconds=.12,dead_zone=.008,command_delta=.003)
        def simulate(settings):
            tracker=GazeTracker(settings,clock=lambda:0.)
            tracker.target=Detection(.8,.5,(.7,.4,.9,.6),.9)
            tracker.filtered_x=.95;last=.5;commands=[]
            for i in range(1,101):
                now=i*.02;tracker.last_seen=tracker._frame_at=now
                command=tracker.step(now)
                self.assertLessEqual(abs(tracker.position-last),settings.max_speed*.02+1e-8)
                self.assertTrue(0<=tracker.position<=1);last=tracker.position
                if command:commands.append((now,command))
            for a,b in zip(commands,commands[1:]):self.assertGreaterEqual(b[0]-a[0],1/settings.command_hz-1e-8)
            return tracker.position,len(commands)
        old=simulate(baseline);new=simulate(faster)
        self.assertGreater(new[0],old[0]);self.assertLessEqual(new[1],20)
