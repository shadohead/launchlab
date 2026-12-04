#!/usr/bin/env python3
"""HIL boot notices after a restart whose USB output was lost.

A reset can leave the rig's USB link silent: restarted() reopens the port and
reads the new boot's id, but the lines the boot printed before that, its
HIL_BOOT and its one-time notices, are gone. The 0.21.1 gate (2026-12-03)
failed effect_set's "damaged record: boot notice" that way while the device
had taken the record as damaged. check_boot_notice notes a notice missing from
such a boot, and still fails a wrong notice, or a missing one from a boot whose
lines arrived. Driven through the real restarted() with a fake rig.

cut_boot(), after a simulated power cut or a restore's own restart, had no
such recovery: the same gate's loaded_store failed "power cut: the unit
restarted" when the link went silent for 40 s after a restore. It now
reopens the port and takes a new boot id as the restart, as restarted() does.
So does upgrade_check.reboot(), whose notice checks are noted when the
boot's lines were lost."""
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

FIRMWARE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FIRMWARE / 'tools/hil'))
# The rig modules open serial ports; nothing here needs one.
sys.modules.setdefault('serial', types.ModuleType('serial'))
guard = types.ModuleType('port_guard')
guard.require_free = lambda port: None
sys.modules.setdefault('port_guard', guard)
import scenarios  # noqa: E402
import upgrade_check  # noqa: E402
from hil_device import Line  # noqa: E402

NOTICE = 'EFFECT_SET_NOTICE invalid_record_using_defaults'


class Device:
    """The lines a restart leaves: with the USB output lost, nothing until the port reopens."""

    def __init__(self, boot_lines):
        self.lines = []
        self.boot_lines = boot_lines

    def mark(self):
        return len(self.lines)

    def _add(self, text):
        self.lines.append(Line(len(self.lines), 0.0, text))

    def wait(self, predicate, timeout, since=None, fail=None):
        for text in self.boot_lines:
            self._add(text)
        self.boot_lines = []
        return next((line for line in self.lines[since or 0:] if line.text.startswith(predicate)), None)

    def since(self, index, tag=None):
        return [line for line in self.lines[index:] if tag is None or line.tag == tag]

    def reopen(self, timeout=None):
        return True


class Rig:
    def __init__(self, boot_lines):
        self.dev = Device(boot_lines)
        self.boot_id = 'old'
        self.scenario = {}
        self.checks, self.notes = [], []

    def hil_boot(self):
        return {'boot_id': 'new'}

    def idle_sources(self):
        pass

    def check(self, name, ok, detail=''):
        self.checks.append((name, bool(ok), detail))
        return ok

    def note(self, text):
        self.notes.append(text)

    def failed(self):
        return [c for c in self.checks if not c[1]]


def restart(boot_lines, want='invalid_record_using_defaults', check=scenarios.check_boot_notice):
    rig = Rig(boot_lines)
    start = rig.dev.mark()
    with mock.patch.object(scenarios, 'settle'), mock.patch.object(scenarios.time, 'sleep'):
        scenarios.restarted(rig, start, 'old')
    notices = [line.text for line in rig.dev.since(start) if line.text.startswith('EFFECT_SET_NOTICE')]
    check(rig, 'damaged record: boot notice', notices, want)
    return rig


def old_check(rig, name, notices, want):
    """Through 0.21.1's first gate: the notice required whatever happened to the boot's lines."""
    rig.check(name, any(want in n for n in notices), str(notices))


def cut(boot_lines, boot_id):
    rig = Rig(boot_lines)
    rig.hil_boot = lambda: {'boot_id': boot_id}
    with mock.patch.object(scenarios, 'settle'), mock.patch.object(scenarios.time, 'sleep'):
        scenarios.cut_boot(rig, rig.dev.mark())
    return rig


def old_cut_boot(rig, start):
    """Through 0.21.1's third gate: HIL_BOOT or a failure."""
    boot = rig.dev.wait('HIL_BOOT', 30, since=start)
    rig.check('power cut: the unit restarted', boot is not None)


class CutBoot(unittest.TestCase):
    def test_lost_boot_lines_take_the_new_boot_id(self):
        rig = cut([], 'new')
        self.assertEqual(rig.failed(), [])
        self.assertTrue(rig.boot_lines_lost)
        self.assertTrue(any('no HIL_BOOT in 30 s, port reopened=True boot_id=new' in n for n in rig.notes), rig.notes)

    def test_old_cut_boot_failed_on_lost_boot_lines(self):
        rig = Rig([])
        old_cut_boot(rig, 0)
        self.assertEqual([c[0] for c in rig.failed()], ['power cut: the unit restarted'])

    def test_the_same_boot_id_is_no_restart(self):
        rig = cut([], 'old')
        self.assertEqual([c[0] for c in rig.failed()], ['power cut: the unit restarted'])

    def test_a_boot_that_arrived(self):
        rig = cut(['HIL_BOOT boot_id=new'], 'new')
        self.assertEqual(rig.failed(), [])
        self.assertFalse(rig.boot_lines_lost)


class Stick(Device):
    """upgrade_check's device: `!hil` answers with the running boot's id; `!reboot` starts a new one."""

    def __init__(self, boot_lines, new_id='new'):
        super().__init__(boot_lines)
        self.id, self.new_id = 'old', new_id

    def hil(self, command, expect=None, timeout=None):
        if command == 'reboot':
            self._add('HIL_REBOOT')
            self.id = self.new_id
        else:
            self._add(f'HIL_STATUS boot_id={self.id}')
            self._add('HIL_FAULTS none')
        return self.lines[-1]

    def latest(self, tag, since=None):
        return next((line for line in reversed(self.lines[since or 0:]) if line.tag == tag), None)


class UpgradeCheckReboot(unittest.TestCase):
    def reboot(self, stick):
        with mock.patch.object(upgrade_check.time, 'sleep'):
            return upgrade_check.reboot(stick)

    def test_a_boot_that_arrived_returns_its_lines(self):
        lines = self.reboot(Stick(['MILESTONE_NOTICE imported_v1_table', 'HIL_BOOT boot_id=new']))
        self.assertIn('MILESTONE_NOTICE imported_v1_table', lines)
        self.assertIn('HIL_BOOT boot_id=new', lines)

    def test_lost_lines_with_a_new_boot_return_none(self):
        self.assertIsNone(self.reboot(Stick([])))

    def test_no_new_boot_returns_no_lines(self):
        self.assertEqual(self.reboot(Stick([], new_id='old')), [])


class BootNotice(unittest.TestCase):
    def test_lost_boot_lines_note_the_notice(self):
        rig = restart([])
        self.assertEqual(rig.failed(), [])
        self.assertTrue(any('damaged record: boot notice: not seen' in n for n in rig.notes), rig.notes)

    def test_old_check_failed_on_lost_boot_lines(self):
        rig = restart([], check=old_check)
        self.assertEqual([c[0] for c in rig.failed()], ['damaged record: boot notice'])

    def test_notice_from_a_boot_that_arrived(self):
        rig = restart([NOTICE, 'HIL_BOOT boot_id=new'])
        self.assertEqual(rig.failed(), [])
        self.assertIn(('damaged record: boot notice', True, str([NOTICE])), rig.checks)

    def test_missing_notice_from_a_boot_that_arrived_fails(self):
        rig = restart(['HIL_BOOT boot_id=new'])
        self.assertEqual([c[0] for c in rig.failed()], ['damaged record: boot notice'])

    def test_wrong_notice_fails_even_when_boot_lines_were_lost(self):
        rig = Rig([])
        rig.boot_lines_lost = True
        scenarios.check_boot_notice(rig, 'damaged record: boot notice',
                                    ['EFFECT_SET_NOTICE storage_unavailable_using_defaults'], 'invalid_record_using_defaults')
        self.assertEqual([c[0] for c in rig.failed()], ['damaged record: boot notice'])


if __name__ == '__main__':
    unittest.main()
