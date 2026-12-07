#!/usr/bin/env python3
"""upgrade_check.plain_status: the status block a `p` asks for, even when the
unit's own 2 s status print is under way as it goes out. In the 0.20.7 gate
songs_rollback sent `p` in the middle of such a block: its MOTION_CLIP ended
the wait before the requested block's STATUS line, and 0.19.0's runtime read
as empty on a unit that was running it."""
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / 'tools/hil'
sys.path.insert(0, str(TOOLS))
# The rig modules open serial ports; the status read needs none of that.
sys.modules.setdefault('serial', types.ModuleType('serial'))
guard = types.ModuleType('port_guard')
guard.require_free = lambda port: None
sys.modules.setdefault('port_guard', guard)
import hil_device  # noqa: E402
import upgrade_check  # noqa: E402

BLOCK = ['STATUS v={v} board=StickS3', 'POWER_STATUS auto_off_s=60', 'MOTION_CLIP accel_range_g=16']


class Unit:
    """Lines arriving as on the rig's port, one at a time while a wait reads
    them: `p` is answered after `pending`, the rest of a block the unit was
    already printing, and only lines that have arrived can be read."""
    def __init__(self, pending, runtime):
        self.lines, self.incoming, self.pending, self.runtime = [], [], pending, runtime

    def add(self, text):
        self.lines.append(hil_device.Line(len(self.lines), 0.0, text))

    def mark(self):
        return len(self.lines)

    def write(self, text):
        assert text == 'p'
        self.incoming += self.pending + [line.format(v=self.runtime) for line in BLOCK]

    def since(self, index, tag=None):
        return [l for l in self.lines[index:] if tag is None or l.text.startswith(tag)]

    def wait(self, predicate, timeout, since=None, fail=None):
        test = (lambda l: l.text.startswith(predicate)) if isinstance(predicate, str) else predicate
        found = next((l for l in self.lines[since or 0:] if test(l)), None)
        while found is None and self.incoming:
            self.add(self.incoming.pop(0))
            found = self.lines[-1] if test(self.lines[-1]) else None
        return found


class PlainStatus(unittest.TestCase):
    def test_a_quiet_unit(self):
        status = upgrade_check.plain_status(Unit([], '0.19.0-sticks3-loadable-pm'), timeout=0)
        self.assertEqual(status['STATUS']['v'], '0.19.0-sticks3-loadable-pm')

    def test_its_own_status_print_under_way(self):
        unit = Unit(['POWER_STATUS auto_off_s=60', 'MOTION_CLIP accel_range_g=16'], '0.19.0-sticks3-loadable-pm')
        status = upgrade_check.plain_status(unit, timeout=0)
        self.assertEqual(status.get('STATUS', {}).get('v'), '0.19.0-sticks3-loadable-pm')

    def test_no_status_at_all(self):
        unit = Unit([], '')
        unit.write = lambda text: unit.incoming.append('MOTION_CLIP accel_range_g=16')
        self.assertNotIn('STATUS', upgrade_check.plain_status(unit, timeout=0))


class PollUnit(Unit):
    def __init__(self, replies):
        super().__init__([], '')
        self.replies = iter(replies)
        self.now, self.requests = 0, 0

    def write(self, text):
        assert text == 'p'
        self.requests += 1
        self.incoming += next(self.replies, [])

    def wait(self, predicate, timeout, since=None):
        line = super().wait(predicate, timeout, since)
        if not line:
            self.now += timeout
        return line

    def latest(self, tag, since=0):
        return next((l for l in reversed(self.since(since)) if l.tag == tag), None)


class Rollback(unittest.TestCase):
    def test_a_slow_boot_with_no_banner_needs_fresh_expected_status(self):
        unit = PollUnit([[], ['STATUS v=old'], ['STATUS v=new']])
        unit.add('STATUS v=new')
        with mock.patch.object(upgrade_check.time, 'monotonic', lambda: unit.now):
            upgrade_check.wait_runtime(unit, 'new', 4)
        self.assertEqual((unit.requests, unit.now), (3, 1))

    def test_wrong_runtime_times_out_before_a_hil_command(self):
        unit = PollUnit([['STATUS v=old']])
        unit.close = mock.Mock()
        with mock.patch.object(upgrade_check.time, 'monotonic', lambda: unit.now), \
                mock.patch.object(upgrade_check, 'Device', return_value=unit), \
                self.assertRaisesRegex(hil_device.DeviceError, 'expected new.*STATUS v=old'):
            upgrade_check.connect('mock', None, 'new')
        self.assertEqual(unit.now, 4)
        unit.close.assert_called_once()

    def test_only_a_silent_port_gets_recovered(self):
        unit = PollUnit([])
        def recover(why):
            self.assertEqual((why, unit.now), ('p', 4))
            unit.replies = iter([['STATUS v=new']])
            return True
        unit.reenumerate = recover
        with mock.patch.object(upgrade_check.time, 'monotonic', lambda: unit.now):
            upgrade_check.wait_runtime(unit, 'new', 4)

    def test_wait_for_counter_advance_or_the_old_save_delay(self):
        for counts, expected, elapsed in [([6], True, 0), ([5, 5, 6], True, 1), ([5], False, 1.5)]:
            unit = PollUnit([[f'HISTORY_STATUS pending=0 saves={n}'] for n in counts])
            unit.add('HISTORY_STATUS pending=0 saves=6')
            with self.subTest(counts=counts), mock.patch.object(upgrade_check.time, 'monotonic', lambda: unit.now):
                self.assertEqual(bool(upgrade_check.wait_for_save(unit, {'saves': '5'})), expected)
            self.assertEqual(unit.now, elapsed)

    def test_first_failure_writes_partial_evidence_before_a_later_flash(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            candidate, frozen = out / 'hil.bin', out / 'frozen.bin'
            candidate.write_bytes(b'\x000.22.0-sticks3-songs-hil-pm\x00')
            frozen.write_bytes(b'\x07B0.15.0-sticks3-milestone-pm\x00')
            dev = mock.Mock()
            dev.hil.return_value = hil_device.Line(0, 0, 'HIL_OK newerforget ok=1')
            dev.restore.return_value = None
            dev.backup.side_effect = AssertionError('backup started after the failed restore')
            args = ['upgrade_check.py', '--port', 'mock', '--out', str(out), '--frozen', str(frozen),
                    '--hil-image', str(candidate), '--backup', str(frozen), '--rollback', '0.15.0', str(frozen), str(candidate)]
            with mock.patch.object(sys, 'argv', args), mock.patch.object(upgrade_check, 'Device', return_value=dev), \
                    mock.patch.object(upgrade_check.time, 'sleep'), \
                    mock.patch.object(upgrade_check, 'port_guard'), mock.patch.object(upgrade_check, 'flash') as flash:
                self.assertEqual(upgrade_check.main(), 1)
            flash.assert_called_once_with('esptool', 'mock', frozen)
            dev.backup.assert_not_called()
            result = json.loads((out / 'results.json').read_text())
            self.assertEqual(result['nvs'], [])
            self.assertEqual([(c['name'], c['ok']) for c in result['checks']],
                             [('0.16+ records removed', True), ('0.15 restores the full-history backup', False)])
            self.assertIn('2 checks, 1 failed.', (out / 'summary.md').read_text())

    def test_only_a_verified_candidate_skips_the_initial_write(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'hil.bin'
            image.write_bytes(b'candidate')
            for verify, reply, written in [(False, (0, upgrade_check.VERIFIED), True),
                                           (True, (0, upgrade_check.VERIFIED), False),
                                           (True, (1, upgrade_check.VERIFIED), True), (True, (0, ''), True)]:
                with self.subTest(verify=verify, reply=reply), mock.patch.object(upgrade_check, 'IMAGES', []), \
                        mock.patch.object(upgrade_check, 'require_free'), \
                        mock.patch.object(upgrade_check, 'run_esptool', return_value=reply) as probe, \
                        mock.patch.object(upgrade_check.subprocess, 'run', return_value=types.SimpleNamespace(
                            returncode=0, stdout='Hash of data verified.', stderr='')) as write:
                    upgrade_check.flash('tool', 'mock', image, verify_first=verify)
                    self.assertEqual(write.called, written)
                    self.assertEqual(bool(upgrade_check.IMAGES), written)
                    if verify:
                        probe.assert_called_once_with('tool', 'mock', 'verify-flash', '--flash-mode', 'keep',
                                                      '--flash-size', 'keep', '0x10000', str(image))
                    else:
                        probe.assert_not_called()

    def test_standalone_rollback_tools_install_unless_the_gate_requests_verification(self):
        import loaded_rollback
        import songs_rollback
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'hil.bin'
            runtime = '0.22.0-sticks3-songs-hil-pm'
            image.write_bytes(b'\xe9\x00' + runtime.encode() + b'\x00')
            for tool in (loaded_rollback, songs_rollback):
                for flags in ([], ['--verify-installed']):
                    args = ['tool', '--port', 'mock', '--out', temp, '--hil-image', str(image),
                            '--rollback', '0.19.0', 'older.bin', *flags]
                    with self.subTest(tool=tool.__name__, flags=flags), mock.patch.object(sys, 'argv', args), \
                            mock.patch.object(tool, 'port_guard'), mock.patch.object(tool, 'flash') as flash, \
                            mock.patch.object(tool, 'connect', side_effect=hil_device.DeviceError('wrong runtime')) as connect, \
                            self.assertRaisesRegex(hil_device.DeviceError, 'wrong runtime'):
                        tool.main()
                    flash.assert_called_once_with('esptool', 'mock', image, verify_first=bool(flags))
                    connect.assert_called_once_with('mock', Path(temp) / 'serial.log', runtime)


if __name__ == '__main__':
    unittest.main()
