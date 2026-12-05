#!/usr/bin/env python3
"""HIL `M` list rows that name an added effect, and request_burst on such a unit.

The 0.21.1 gate's loaded rollback left rig 70:04's table with a row naming an
added effect's slot deleted since: the device lists it as "effect=Missing
effect ... effects=" (a name with a space, nothing that plays). parse_list
split it into '' and request_burst, which sends the unit's own table back,
failed the 0.22.0 smoke with "tuple.index(x): x not in tuple". The row is now
read from its pool bits (slot 97), and request_burst sends the default table
when the unit's names an added effect, which a new table may name only while
it is installed. The lines are that smoke's serial log."""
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
import milestones  # noqa: E402
import scenarios  # noqa: E402

SMOKE = [
    'MILESTONE_LIST version=3 mode=milestones rows=3 max_rows=12 min_rpm=1000 max_rpm=30000 effects=83 revision=62 store=ok default=0',
    'MILESTONE_ROW index=0 rpm=9000 effect=Sparkles effect_id=2 pool=00000000000000000000000000000004 effects=Sparkles next=Sparkles',
    'MILESTONE_ROW index=1 rpm=12000 effect=Frost effect_id=9 pool=00000001000000000000000000000200 effects=Frost next=Frost',
    'MILESTONE_ROW index=2 rpm=15000 effect=Missing effect effect_id=97 pool=00000002000000000000000000000000 effects= next=Sparkles',
    'MILESTONE_LIST_END',
]
# An installed added effect whose name has a space, in a pool with Slash.
ADDED = 'MILESTONE_ROW index=0 rpm=9000 effect=Kept two effect_id=97 pool=00000002000000000000000000000080 effects=Slash+Kept two next=Slash'


def old_parse(lines):
    """Through 0.21.1: the row's names as printed, split on spaces."""
    rows = []
    for text in lines:
        if text.startswith('MILESTONE_ROW '):
            fields = dict(part.split('=', 1) for part in text.split()[1:] if '=' in part)
            effects = tuple(fields['effects'].split('+')) if 'effects' in fields else (fields['effect'],)
            rows.append((int(fields['rpm']), effects[0] if len(effects) == 1 else effects))
    return rows


class Rig:
    def __init__(self):
        self.checks, self.notes = [], []

    def check(self, name, ok, detail=''):
        self.checks.append((name, bool(ok), detail))
        return ok

    def note(self, text):
        self.notes.append(text)


class MilestoneList(unittest.TestCase):
    def test_a_deleted_slot_reads_from_its_pool(self):
        header, rows = milestones.parse_list(SMOKE)
        self.assertEqual(header['mode'], 'milestones')
        self.assertEqual(rows, [(9000, 'Sparkles'), (12000, 'Frost'), (15000, 97)])

    def test_the_old_parse_could_not_send_it_back(self):
        table = [(rpm, list(e) if isinstance(e, tuple) else e) for rpm, e in old_parse(SMOKE)]
        with self.assertRaises(ValueError):
            milestones.request_line('set', 'milestones', table, version=3)

    def test_an_added_name_with_a_space(self):
        _, rows = milestones.parse_list([ADDED])
        self.assertEqual(rows, [(9000, ('Slash', 97))])

    def test_built_in_rows_read_as_before(self):
        _, rows = milestones.parse_list(SMOKE[:3])
        self.assertEqual(rows, old_parse(SMOKE[:3]))


class RequestBurst(unittest.TestCase):
    def run_burst(self, lines):
        sent, rig, stored = [], Rig(), {'rows': milestones.parse_list(lines)[1]}

        def listing(_):
            return {'mode': 'milestones'}, stored['rows']

        def request(_, line):
            sent.append(line)
            stored['rows'] = list(milestones.DEFAULTS) if line == milestones.request_line('set', 'milestones', milestones.DEFAULTS, version=3) else stored['rows']
            return {}, 'MILESTONE_OK'
        with mock.patch.object(scenarios, 'settle'), mock.patch.object(scenarios, 'milestone_list', listing), \
                mock.patch.object(scenarios, 'milestone_request', request):
            scenarios.request_burst(rig)
        return rig, sent

    def test_a_table_naming_an_added_effect_sends_the_defaults(self):
        rig, sent = self.run_burst(SMOKE)
        self.assertEqual([c for c in rig.checks if not c[1]], [])
        self.assertEqual(sent, [milestones.request_line('set', 'milestones', milestones.DEFAULTS, version=3)])
        self.assertTrue(any('added effects [97]' in n for n in rig.notes), rig.notes)

    def test_a_built_in_table_goes_back_unchanged(self):
        lines = SMOKE[:3] + SMOKE[4:]
        rig, sent = self.run_burst(lines)
        self.assertEqual([c for c in rig.checks if not c[1]], [])
        self.assertEqual(sent, [milestones.request_line('set', 'milestones', [(9000, 'Sparkles'), (12000, 'Frost')], version=3)])
        self.assertEqual(rig.notes, [])


if __name__ == '__main__':
    unittest.main()
