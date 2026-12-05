#!/usr/bin/env python3
"""signals.launch_motion(held=True), Training's HIL pull.

Training marks the tilt the orientation filter (VQF) reads as a launch's
optical burst ends. launch_motion's usual half-sine push leaves the launcher
at about 20 m/s, which the filter partly reads as tilt (12 to 16 degrees as
the pull ends on the host; 0.22.0's first smoke read 4 to 26 degrees for a
level rest and failed the level band). A held launcher's push and pull back
cancel. These pin that the held pull leaves no speed, that the usual one is
unchanged for every other scenario, and that a turn about gravity keeps the
rest pose's tilt."""
from pathlib import Path
import math
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/hil'))
import signals  # noqa: E402

G = 9.80665


def net_world_x(motion):
    """Net speed along world X with no turn: the integral of a_x."""
    dt = 1 / signals.IMU_HZ
    return sum(frame[0] for frame in motion.frames) * dt * G


class HeldPull(unittest.TestCase):
    def test_held_leaves_no_speed(self):
        m = signals.launch_motion(tilt_rate_dps=0, pull_g=1.5, vibration_g=0, vibration_dps=0, held=True)
        self.assertLess(abs(net_world_x(m)), 0.1)

    def test_the_usual_push_is_unchanged(self):
        m = signals.launch_motion(tilt_rate_dps=0, pull_g=4, vibration_g=0, vibration_dps=0)
        self.assertGreater(net_world_x(m), 15)
        a = signals.launch_motion(tilt_rate_dps=250, pull_g=4, seed=7)
        b = signals.launch_motion(tilt_rate_dps=250, pull_g=4, seed=7, held=False)
        self.assertEqual(a.frames, b.frames)

    def test_a_turn_about_gravity_keeps_the_tilt(self):
        tilted = (0.2588, 0.0, 0.9659)
        m = signals.launch_motion(tilt_rate_dps=250, axis=tilted, pull_g=0, vibration_g=0, vibration_dps=0, gravity=tilted, held=True)
        for frame in m.frames:
            a = frame[:3]
            cos = sum(a[j] * tilted[j] for j in range(3)) / math.sqrt(sum(v * v for v in a)) / math.sqrt(sum(v * v for v in tilted))
            self.assertLess(math.degrees(math.acos(min(1.0, cos))), 0.05)


if __name__ == '__main__':
    unittest.main()
