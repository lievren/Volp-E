import unittest
from volpe.gaze import GazeTracker
from volpe.gaze_settings import GazeSettings
from volpe.gaze_diagnostic import person


class DirectionTests(unittest.TestCase):
    def setUp(self):
        self.t = GazeTracker(GazeSettings(enabled=True, speaker_enabled=True,
                             speaker_front_deg=350, vertical_enabled=True), clock=lambda: 0)
        self.s = self.t.speaker
        self.i = 0
        self.people = [person(.5, 'A'), person(.8, 'B', y=.3)]
        self.feed(None)

    def feed(self, angle, n=10):
        self.s.reader = lambda: angle
        for _ in range(n):
            self.i += 1
            now = self.i*.16
            self.s.poll(now, angle is not None)
            self.t.observe(dict(version=1, stream_id='cam', seq=self.i,
                                captured_at=now, detections=self.people), now)

    def test_two_people_wrap_and_return(self):
        self.assertEqual(self.t.target.track_id, 'A')
        self.feed(7, 4)
        self.assertEqual(self.t.target.track_id, 'A')
        self.feed(7)
        self.assertEqual(self.t.target.track_id, 'B')
        self.assertAlmostEqual(self.t.target.y, .3)
        self.feed(None)
        self.assertEqual(self.t.target.track_id, 'B')
        self.feed(350)
        self.assertEqual(self.t.target.track_id, 'A')

    def test_priority(self):
        for key, value in [('stopped', True), ('manual_until', 100),
                           ('interaction', True), ('explicit_target', 'A'),
                           ('enabled', False), ('resource_ok', False)]:
            old = getattr(self.t, key)
            setattr(self.t, key, value)
            self.feed(7)
            self.assertEqual(self.t.target.track_id, 'A')
            setattr(self.t, key, old)

    def test_ambiguous_stale_or_behind(self):
        self.feed(359)
        self.feed(170)
        self.assertEqual(self.t.target.track_id, 'A')
        self.feed(7, 3)
        self.assertIsNone(self.s.choose(self.t._latest, self.i*.16+1))
        self.s.poll(20, False)
        self.assertIsNone(self.s.hint)

    def test_missing_usb(self):
        def missing():
            raise PermissionError()
        self.s.reader = missing
        self.s.poll(3, True)
        self.s.poll(4, True)
        self.assertEqual(self.s.errors, 1)
        self.assertIsNone(self.s.hint)

    def test_anonymous_detections_and_reversed_order(self):
        self.people = [person(.5, None), person(.8, None)]
        self.feed(7)
        self.assertAlmostEqual(self.t.target.x, .8)
        self.people.reverse()
        self.feed(350)
        self.assertAlmostEqual(self.t.target.x, .5)

    def test_unstable_angle_and_explicit_point(self):
        for _ in range(8):
            self.feed(7, 1)
            self.feed(325, 1)
        self.assertIsNone(self.s.hint)
        self.assertEqual(self.t.target.track_id, 'A')
        self.t.explicit_point = (.5, .5)
        self.feed(7, 1)
        self.assertEqual(self.t.target.track_id, 'A')
