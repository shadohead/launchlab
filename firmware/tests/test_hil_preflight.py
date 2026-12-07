#!/usr/bin/env python3
"""run_hil.py puts the unit back before its first scenario (scenarios.preflight).
The 0.20.8 gate lost three 85-minute HIL all runs to state on the unit, not to
the firmware: the owner's Mounting Sidecar (wear_check, whose main cases assume
Top, failed 54 checks) and nvs_tight's filler left by a run stopped inside it
(themes failed 21 checks on nvs_space). Min RPM (0.21.0) goes to 1,000 rpm:
its 4,000 rpm default would keep back the slower pulls many scenarios measure."""
import inspect
from pathlib import Path
import sys
import types
import unittest

TOOLS = Path(__file__).resolve().parents[1] / 'tools/hil'
sys.path.insert(0, str(TOOLS))
# The rig modules open serial ports; the preflight needs none of that.
sys.modules.setdefault('serial', types.ModuleType('serial'))
guard = types.ModuleType('port_guard')
guard.require_free = lambda port: None
sys.modules.setdefault('port_guard', guard)
import hil_device  # noqa: E402
import run_hil  # noqa: E402
import scenarios  # noqa: E402


class Unit:
    """A HIL image's answers to the preflight's commands."""
    def __init__(self, mounting, filler, clears=True, bluetooth=None, restarts=True, min_rpm='1000'):
        self.mounting, self.filler, self.clears, self.sent = mounting, filler, clears, []
        self.min_rpm = min_rpm
        self.bluetooth, self.restarts, self.boot = bluetooth, restarts, 7

    def mark(self):
        return len(self.sent)

    def wait(self, prefix, timeout, since=0):
        return hil_device.Line(len(self.sent), 0.0, f'HIL_BOOT boot_id={self.boot}') if prefix == 'HIL_BOOT' else None

    def hil(self, command, expect=None, timeout=5):
        self.sent.append(command)
        if command == 'reset':
            text = 'HIL_OK reset'
        elif command == 'nvsfill 0':
            if self.clears:
                self.filler = 0
            text = f'HIL_OK nvsfill ok=1 entries={self.filler} keys={1 if self.filler else 0}'
        elif command == f'set {scenarios.MOUNT_ROW} 0':
            self.mounting = 'Top'
            text = f'HIL_SET row={scenarios.MOUNT_ROW} value=0 error=0 page=5 ms=1'
        elif command == f'set {scenarios.MIN_RPM_ROW} {scenarios.MIN_RPM_OFF}':
            self.min_rpm = '1000'
            text = f'HIL_SET row={scenarios.MIN_RPM_ROW} value={scenarios.MIN_RPM_OFF} error=0 page=5 ms=1'
        elif command == f'set {scenarios.BLUETOOTH_ROW} 0':
            if self.restarts:
                self.bluetooth, self.boot = '0', self.boot + 1
            text = f'HIL_SET row={scenarios.BLUETOOTH_ROW} value=0 error=0 page=0 ms=1'
        elif command == 'home':
            return None
        else:
            raise AssertionError(command)
        return hil_device.Line(len(self.sent), 0.0, text)

    def status(self):
        status = {'MOUNT_STATUS': {'selected': self.mounting}, 'NVS_STATUS': {'used_entries': str(361 + self.filler)},
                  'RPM_STATUS': {'min_rpm': self.min_rpm}}
        if self.bluetooth is not None:
            status['BLE_STATUS'] = {'started': self.bluetooth}
        return status


def rig(unit):
    return types.SimpleNamespace(dev=unit, boot_id=7, hil_boot=lambda: {'boot_id': unit.boot})


class Preflight(unittest.TestCase):
    def test_the_owners_unit_after_a_stopped_run(self):
        unit = Unit('Sidecar', 45)
        found = scenarios.preflight(rig(unit))
        self.assertEqual(unit.sent, ['reset', 'nvsfill 0', f'set {scenarios.MOUNT_ROW} 0', 'home'])
        self.assertEqual((unit.mounting, unit.filler), ('Top', 0))
        self.assertEqual(found, {'mounting_was': 'Sidecar', 'nvs_used_before': '406', 'nvs_used_after_filler': '361'})

    def test_a_clean_unit_on_top(self):
        unit = Unit('Top', 0)
        self.assertEqual(scenarios.preflight(rig(unit))['mounting_was'], 'Top')
        self.assertEqual(unit.sent, ['reset', 'nvsfill 0'])

    def test_the_owners_unit_with_bluetooth_on(self):
        # The owner's unit, which is also the rig, came to the 0.20.9 gate with Bluetooth On.
        unit = Unit('Top', 0, bluetooth='1')
        r = rig(unit)
        found = scenarios.preflight(r)
        self.assertEqual(unit.sent, [f'set {scenarios.BLUETOOTH_ROW} 0', 'reset', 'nvsfill 0'])
        self.assertEqual((unit.bluetooth, r.boot_id, found.get('bluetooth_was')), ('0', 8, 'On'))
        off = Unit('Top', 0, bluetooth='0')
        self.assertNotIn('bluetooth_was', scenarios.preflight(rig(off)))
        self.assertEqual(off.sent, ['reset', 'nvsfill 0'])
        with self.assertRaises(RuntimeError):
            scenarios.preflight(rig(Unit('Top', 0, bluetooth='1', restarts=False)))

    def test_min_rpm_at_its_default(self):
        # A freshly flashed unit has Min RPM 4000 (0.21.0): the preflight sets 1000.
        unit = Unit('Top', 0, min_rpm='4000')
        found = scenarios.preflight(rig(unit))
        self.assertEqual(unit.sent, ['reset', 'nvsfill 0', f'set {scenarios.MIN_RPM_ROW} {scenarios.MIN_RPM_OFF}', 'home'])
        self.assertEqual((unit.min_rpm, found.get('min_rpm_was')), ('1000', '4000'))
        self.assertEqual(scenarios.MIN_RPM_OFF * 500, 1000)

    def test_filler_that_stays(self):
        with self.assertRaises(RuntimeError):
            scenarios.preflight(rig(Unit('Top', 45, clears=False)))

    def test_run_hil_runs_it_before_the_first_scenario(self):
        source = inspect.getsource(run_hil.main)
        self.assertLess(source.index('scenarios.preflight(rig)'), source.index('for name in names:'))
        self.assertLess(source.index('rig.require_hil_build()'), source.index('scenarios.preflight(rig)'))



def reachable(names):
    """Every scenarios.py function the named scenarios call, directly or through helpers."""
    seen, todo = set(), [scenarios.SCENARIOS[n].__name__ for n in names]
    while todo:
        name = todo.pop()
        fn = getattr(scenarios, name, None)
        if name in seen or not inspect.isfunction(fn) or fn.__module__ != scenarios.__name__:
            continue
        seen.add(name)
        todo.extend(fn.__code__.co_names)
        for const in fn.__code__.co_consts:
            if inspect.iscode(const):
                todo.extend(const.co_names)
    return seen


class StaysOnUsb(unittest.TestCase):
    """A real USB-retained standby never came back on the owner's Mac (2026-11-17,
    and 2026-12-07, when sleep_blockers' side-key cases took one inside `all` and
    left rig 70:04 off USB until its side key was pressed). Scenarios in `all` take
    the side key's off only with PM1 refusing it; the real standbys run by name."""

    def test_no_real_standby_in_all(self):
        for name in sorted(reachable(run_hil.DEFAULT)):
            source = inspect.getsource(getattr(scenarios, name))
            self.assertFalse('usbstandby' in source and 'cut_boot(' in source,
                             f'{name} waits for a boot after a real USB standby inside `all`')

    def test_real_standbys_run_by_name(self):
        for name in ('usb_standby', 'shutdown_pull', 'wipe_blocked', 'pm1_refusal_standby'):
            self.assertIn(name, scenarios.SCENARIOS)
            self.assertNotIn(name, run_hil.DEFAULT)


class SignalStops(unittest.TestCase):
    """A SIGTERM inside a scenario whose finally: then fails (the unit off USB) left
    DeviceError in place of Stopped, and the run went on through every scenario
    (2026-12-07): run_hil keeps the signal and stops after that scenario."""

    def test_signal_checked_after_each_scenario(self):
        source = inspect.getsource(run_hil.main)
        loop = source[source.index('for name in names:'):source.index('except Stopped')]
        self.assertIn('signalled.append(signum)', source)
        self.assertIn("if signalled:\n                raise Stopped(", loop)


if __name__ == '__main__':
    unittest.main()
