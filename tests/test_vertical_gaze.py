"""Two-axis intent generation, no camera inference or physical hardware."""
import tempfile,unittest
from dataclasses import replace
from pathlib import Path
from volpe.gaze_settings import GazeSettings,vertical_position_to_us
from volpe.gaze import GazeTracker
from volpe.gaze_runtime import GazeRuntime
from volpe.eyes import EyesController,EyesProtocolError,gaze_command
from volpe.config import load_config
from volpe.core import BrainCore
from tests.test_gaze import packet
from volpe.gaze_diagnostic import person,simulate

class VerticalTests(unittest.TestCase):
    def test_observation_reflection_and_stops(self):
        now=[0.]
        tr=GazeTracker(self.settings(horizontal_range_fraction=.4,vertical_range_fraction=.6),clock=lambda:now[0])
        g=tr.glances
        g.level=2
        def step():
            now[0]+=.05
            x,y=tr.position,tr.position_y
            tr.observe(packet(now[0],[person(.5)]))
            tr.step()
            self.assertLessEqual(abs(tr.position-x),tr.settings.max_speed*.05+1e-8)
            self.assertLessEqual(abs(tr.position_y-y),tr.settings.vertical_max_speed*.05+1e-8)
            self.assertTrue(.3<=tr.position<=.7 and .2<=tr.position_y<=.8)
        for _ in range(300):step()
        self.assertEqual(g.counts['observation'],1)
        g.listening=True
        for _ in range(300):step()
        self.assertEqual(g.counts['observation'],1)
        g.thinking=now[0]
        for _ in range(17):step()
        self.assertEqual(g.kind,'reflection')
        self.assertNotEqual(tr.position,.5)
        self.assertGreater(tr.position_y,.5)
        tr.note_command('STOP')
        last=tr.position,tr.position_y
        step()
        self.assertIsNone(g.kind)
        self.assertEqual(last,(tr.position,tr.position_y))

    def settings(self,**values):
        return replace(GazeSettings(enabled=True,vertical_enabled=True,vertical_range_fraction=1),**values)

    def test_asymmetric_mapping_margin_and_invalid_inputs(self):
        self.assertEqual([vertical_position_to_us(x) for x in (0,.25,.5,.75,1)],[1070,1275,1480,1595,1710])
        for x in (-.1,1.1,True,float('nan')):
            with self.assertRaises(ValueError):vertical_position_to_us(x)
        with self.assertRaises(ValueError):self.settings(vertical_min_us=1000)

    def test_y_only_motion_is_filtered_rate_limited_and_returns_to_centre(self):
        now=[0.];tracker=GazeTracker(self.settings(),clock=lambda:now[0]);last_y=.5;commands=[]
        for i in range(120):
            now[0]=i*.05
            tracker.observe(packet(now[0],[person(.5,y=.25)]))
            intent=tracker.step()
            self.assertLessEqual(abs(tracker.position_y-last_y),.20*.05+1e-9);last_y=tracker.position_y
            if intent:commands.append((now[0],intent['command']))
        self.assertGreater(tracker.position_y,.7);self.assertEqual(tracker.position,.5)
        self.assertTrue(all(command.startswith('GAZE:XY:500:') for _,command in commands))
        self.assertTrue(all(b[0]-a[0]>=.1-1e-9 for a,b in zip(commands,commands[1:])))
        for i in range(1,160):now[0]=6+i*.05;tracker.step()
        self.assertEqual(tracker.position_y,.5);self.assertIsNone(tracker.target)

    def test_camera_inversion_and_optional_person_bbox_anchor(self):
        profile = load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json').gaze
        self.assertEqual(profile.vertical_anchor_fraction, .35)
        def result(settings):
            now=[0.];t=GazeTracker(settings,clock=lambda:now[0])
            for i in range(100):
                now[0]=i*.05;t.observe(packet(now[0],[person(.5,y=.3)]));t.step()
            return t.position_y
        self.assertGreater(result(self.settings()),.5)
        self.assertLess(result(self.settings(invert_y=False)),.5)
        self.assertGreater(result(self.settings(vertical_anchor_fraction=.2)),result(self.settings()))
        # The synthetic box spans y=.1 to .5. Aim at .24, then invert y.
        self.assertAlmostEqual(result(self.settings(vertical_anchor_fraction=profile.vertical_anchor_fraction)),
                               .76, delta=.02)

    def test_atomic_protocol_and_legacy_refusal_before_any_serial_open(self):
        old=EyesController(simulate=True,firmware_version='0.8');self.addCleanup(old.close)
        with self.assertRaises(EyesProtocolError):old.send_tracking_intent('GAZE:XY:500:600',lambda:True)
        self.assertIsNone(old._serial)
        eyes=EyesController(simulate=True,firmware_version='0.9');self.addCleanup(eyes.close)
        eyes.connect();eyes.start();eyes.send_tracking_intent('CAPS',lambda:True);eyes.send_tracking_intent('MODE:TRACKING',lambda:True)
        self.assertEqual(eyes.send_tracking_intent('GAZE:XY:200:800',lambda:True).raw,'OK:GAZE:XY:200:800')
        for cmd in ('GAZE:XY:01:500','GAZE:XY:500:1001','GAZE:XY:500:-1','GAZE:XY:500:600:700'):
            self.assertFalse(gaze_command(cmd))
        eyes.stop()
        with self.assertRaises(Exception):eyes.send_tracking_intent('GAZE:XY:500:500',lambda:True)

    def test_runtime_keeps_atomic_xy_intentions_and_stop_priority(self):
        now=[0.];eyes=EyesController(simulate=True,firmware_version='0.9');self.addCleanup(eyes.close)
        cfg=self.settings(simulation=False,hardware_authorized=True,manual_hold_seconds=.1)
        runtime=GazeRuntime(eyes,cfg,clock=lambda:now[0],resource_guard=lambda _:True);self.addCleanup(runtime.close)
        eyes.set_intent_observer(runtime.note_command);eyes.connect();eyes.start()
        for i in range(100):
            now[0]=i*.05;runtime.observe(packet(now[0],[person(.7,y=.3)]));runtime.tick()
        commands=[r['command'] for r in runtime._recent if r['command'].startswith('GAZE:')]
        self.assertTrue(commands);self.assertTrue(all(c.startswith('GAZE:XY:') for c in commands))
        eyes.stop();count=len(eyes._serial.writes)
        for i in range(10):now[0]+=.05;runtime.tick()
        self.assertEqual(len(eyes._serial.writes),count)

    def test_neutral_status_and_quiet_audio_include_vertical_firmware(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg=replace(load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json'),
                memory_path=Path(folder)/'db',eyes_simulation=True,eyes_firmware='0.9',
                gaze=self.settings(travel_profile='v06-expanded',safe_min_us=1100,safe_max_us=2400))
            core=BrainCore.from_config(cfg)
            try:
                core.servos.settle_seconds=0
                state=core.servos.control('neutral',mechanisms_clear=True)
                self.assertTrue(state['vertical_enabled']);self.assertEqual(state['channels'],[0,1,2,3,4,5])
                core.servos.control('finish');core.eyes.start();core._quiet_eyes_before_listening()
                self.assertIn(b'EXPR:LISTENING\n',core.eyes._serial.writes)
                self.assertTrue(core.calibration.snapshot()['normal_motion_enabled'])
                from volpe.component_status import components_state
                self.assertTrue(components_state(core)['eyes']['vertical_enabled'])
            finally:core.close()

    def test_vertical_config_cannot_be_used_with_old_firmware(self):
        cfg=load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json')
        with self.assertRaises(ValueError):replace(cfg,eyes_firmware='0.8',gaze=self.settings(travel_profile='v06-expanded',safe_min_us=1100,safe_max_us=2400))

    def test_long_metadata_simulation_uses_one_bounded_worker(self):
        result=simulate(scenario='vertical',steps=72000,quiet=True,vertical=True)
        self.assertFalse(result['hardware_access']);self.assertLessEqual(result['retained_commands'],64)
        self.assertLessEqual(result['max_commands_in_one_second'],9)
