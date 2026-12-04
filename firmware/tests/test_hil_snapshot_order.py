#!/usr/bin/env python3
"""HIL min_rpm: whether its snapshot shows the screen from before READY.

The device sends the frame it had when it printed the SNAP header; the 64,800
bytes after it can take more than the rearm second at USB speed. The 0.21.1
gate (2026-12-03) failed min_rpm's "screen caught while it rearms" on a TOO
SLOW frame whose SNAP came 110 ms after the kept-back pull and READY 970 ms
after it, because the check ordered READY against the end of the transfer.
snapped_before orders it against the SNAP header. The lines here are that
run's serial log."""
from pathlib import Path
import sys
import types
import unittest

FIRMWARE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FIRMWARE / 'tools/hil'))
# The rig modules open serial ports; nothing here needs one.
sys.modules.setdefault('serial', types.ModuleType('serial'))
guard = types.ModuleType('port_guard')
guard.require_free = lambda port: None
sys.modules.setdefault('port_guard', guard)
import scenarios  # noqa: E402
from hil_device import Line  # noqa: E402

READY = 'RPM_STATE state=READY'
GATE = [
    (690.497, 'LAUNCH_BELOW_MIN rpm=2800.1 min_rpm=3000 count=2 t_us=35620860'),
    (690.497, 'MAIN_FEEDBACK shown=0 reason=below_min t_ms=37094'),
    (690.497, 'RPM_STATE state=REARM t_us=35620860 contrast=1005.0 noise=8.0'),
    (690.607, 'SNAP 135 240 64800'),
    (691.576, 'RPM_STATE state=READY t_us=36700160 contrast=0.0 noise=4.8'),
]


class Device:
    def __init__(self, lines):
        self.lines = [Line(i, t, text) for i, (t, text) in enumerate(lines)]

    def since(self, index, tag=None):
        return [line for line in self.lines[index:] if tag is None or line.tag == tag]


def old_rule(d, start, looked):
    """Through 0.21.1's second gate: READY against the line count once the frame had arrived."""
    return not any('state=READY' in line.text for line in d.since(start, 'RPM_STATE') if line.index < looked)


class SnapshotOrder(unittest.TestCase):
    def test_gate_frame_counts_as_before_ready(self):
        self.assertTrue(scenarios.snapped_before(Device(GATE), 0, READY))

    def test_old_rule_failed_the_gate_frame(self):
        d = Device(GATE)
        self.assertFalse(old_rule(d, 0, len(d.lines)))

    def test_ready_before_the_header_fails(self):
        lines = GATE[:3] + [GATE[4], GATE[3]]
        self.assertFalse(scenarios.snapped_before(Device(lines), 0, READY))

    def test_no_snapshot_fails(self):
        self.assertFalse(scenarios.snapped_before(Device(GATE[:3] + GATE[4:]), 0, READY))

    def test_the_last_snapshot_since_start_decides(self):
        lines = [(689.0, 'SNAP 135 240 64800')] + GATE
        self.assertTrue(scenarios.snapped_before(Device(lines), 1, READY))
        later = GATE + [(692.0, 'SNAP 135 240 64800')]
        self.assertFalse(scenarios.snapped_before(Device(later), 0, READY))


if __name__ == '__main__':
    unittest.main()
