"""The host suite's fingerprint and its --affected selection (scripts/firmware_test_inputs.py).

The fingerprint decides when the build gate may reuse a pass: it must follow
every file a suite reads, including a script a suite only imports, ignore
files no suite reads, and stay the same when a tested tree is committed
unchanged. --affected is a development aid; a change it cannot attribute runs
everything, and a partial run never records a pass.
"""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import firmware_test_inputs as inputs  # noqa: E402
import firmware_tests  # noqa: E402

CXX = os.environ.get('LAUNCHLAB_REAL_CXX')


def fresh_firmware_tests():
    spec = importlib.util.spec_from_file_location('firmware_tests_copy', ROOT / 'scripts/firmware_tests.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Scratch(unittest.TestCase):
    """A scratch repository with a registered suite that imports a script it never names."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='launchlab-inputs-')).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.write('firmware/tests/test_ci_checkout.py', 'import helper_module\n')
        self.write('scripts/helper_module.py', 'import nested_module\n')
        self.write('scripts/nested_module.py', 'VALUE = 1\n')
        self.write('scripts/unrelated.py', 'VALUE = 1\n')
        self.write('firmware/LaunchLabMini/LaunchLabMini.ino', 'void setup() {}\n')
        self.write('firmware/README.md', '# Firmware\n')
        self.write('firmware/legacy/old.ino', 'old\n')
        self.write('firmware/libraries/lvgl/lvgl.h', 'lvgl\n')
        self.write('docs/NOTES.md', 'notes\n')
        self.git('init', '-q')
        self.commit()

    def write(self, name, text, mode=None):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        if mode:
            path.chmod(mode)

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.root), '-c', 'user.name=t', '-c', 'user.email=t@t',
                               '-c', 'commit.gpgsign=false', *args], check=True, capture_output=True, text=True).stdout

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-q', '--allow-empty', '-m', 'commit')

    def fingerprint(self):
        return firmware_tests.fingerprint(self.root)


class Fingerprint(Scratch):
    def test_follows_a_script_a_suite_only_imports(self):
        paths = firmware_tests.input_paths(self.root)
        self.assertIn('scripts/helper_module.py', paths)
        self.assertIn('scripts/nested_module.py', paths)
        self.assertNotIn('scripts/unrelated.py', paths)
        before = self.fingerprint()
        self.write('scripts/nested_module.py', 'VALUE = 2\n')
        self.assertNotEqual(self.fingerprint(), before)

    def test_ignores_files_no_suite_reads(self):
        before = self.fingerprint()
        self.write('scripts/unrelated.py', 'VALUE = 2\n')
        self.write('docs/NOTES.md', 'other notes\n')
        self.write('firmware/legacy/old.ino', 'changed\n')
        self.write('firmware/legacy/new.ino', 'untracked\n')
        self.write('firmware/libraries/lvgl/lvgl.h', 'changed\n')
        self.assertEqual(self.fingerprint(), before)

    def test_follows_firmware_readme_which_the_channel_tests_read(self):
        before = self.fingerprint()
        self.write('firmware/README.md', '# Firmware, edited\n')
        self.assertNotEqual(self.fingerprint(), before)

    def test_committing_a_tested_tree_unchanged_keeps_the_fingerprint(self):
        self.write('firmware/LaunchLabMini/LaunchLabMini.ino', 'void setup() { edited(); }\n')
        self.write('firmware/LaunchLabMini/new.h', 'int added;\n')
        self.write('scripts/helper_module.py', 'import nested_module  # edited\n')
        tested = self.fingerprint()
        self.commit()
        self.assertEqual(self.fingerprint(), tested)
        # And the same contents in another commit layout: amend, then two commits.
        self.git('reset', '-q', '--soft', 'HEAD~1')
        self.git('add', 'firmware')
        self.git('commit', '-q', '-m', 'firmware')
        self.assertEqual(self.fingerprint(), tested)
        self.commit()
        self.assertEqual(self.fingerprint(), tested)

    def test_follows_untracked_deleted_and_mode_changes(self):
        base = self.fingerprint()
        self.write('firmware/LaunchLabMini/extra.h', 'int x;\n')
        untracked = self.fingerprint()
        self.assertNotEqual(untracked, base)
        (self.root / 'firmware/LaunchLabMini/extra.h').unlink()
        self.assertEqual(self.fingerprint(), base)
        (self.root / 'firmware/LaunchLabMini/LaunchLabMini.ino').unlink()
        self.assertNotEqual(self.fingerprint(), base)
        self.git('checkout', '--', 'firmware/LaunchLabMini/LaunchLabMini.ino')
        self.assertEqual(self.fingerprint(), base)
        (self.root / 'firmware/LaunchLabMini/LaunchLabMini.ino').chmod(0o755)
        self.assertNotEqual(self.fingerprint(), base)

    def test_a_symlink_counts_by_its_target(self):
        os.symlink('one', self.root / 'firmware/LaunchLabMini/link')
        first = self.fingerprint()
        (self.root / 'firmware/LaunchLabMini/link').unlink()
        os.symlink('two', self.root / 'firmware/LaunchLabMini/link')
        self.assertNotEqual(self.fingerprint(), first)

    def test_the_dirty_flag_ignores_excluded_files(self):
        self.write('firmware/legacy/old.ino', 'changed\n')
        self.assertFalse(firmware_tests.source(self.root)[1])
        self.write('firmware/LaunchLabMini/LaunchLabMini.ino', 'changed\n')
        self.assertTrue(firmware_tests.source(self.root)[1])


class Affected(unittest.TestCase):
    """The selection rules, on made-up suite inputs."""
    INPUTS = {'test_a': {'firmware/tests/test_a.cpp', 'firmware/LaunchLabMini/a.h'},
              'test_b': {'firmware/tests/test_b.cpp', 'firmware/LaunchLabMini/b.h', 'firmware/tests/fixtures'},
              'check_c': {'firmware/tests/check_c.py', 'firmware/LaunchLabMini'}}

    def test_a_change_selects_the_suites_that_read_it(self):
        self.assertEqual(inputs.affected(['firmware/LaunchLabMini/b.h'], self.INPUTS)[0], ['check_c', 'test_b'])
        self.assertEqual(inputs.affected(['firmware/tests/fixtures/x.json'], self.INPUTS)[0], ['test_b'])
        self.assertEqual(inputs.affected(['firmware/tests/test_a.cpp'], self.INPUTS)[0], ['test_a'])

    def test_nothing_changed_runs_nothing(self):
        self.assertEqual(inputs.affected([], self.INPUTS), ([], 'no input changed'))

    def test_an_unclaimed_change_runs_everything(self):
        names, reason = inputs.affected(['firmware/tests/fakes/Arduino.h'], self.INPUTS)
        self.assertIsNone(names)
        self.assertIn('firmware/tests/fakes/Arduino.h', reason)

    def test_a_runner_change_runs_everything(self):
        for name in inputs.RUNNER:
            self.assertIsNone(inputs.affected([name], self.INPUTS)[0], name)

    def test_a_suite_with_unknown_inputs_always_runs(self):
        names, _ = inputs.affected(['firmware/tests/test_a.cpp'], dict(self.INPUTS, test_unknown=None))
        self.assertEqual(names, ['test_a', 'test_unknown'])


@unittest.skipUnless(shutil.which('c++') or CXX, 'needs a C++ compiler for -MM')
class SuiteInputs(Scratch):
    """Dependency files and named paths on real sources in a scratch repository."""

    def setUp(self):
        super().setUp()
        self.write('firmware/LaunchLabMini/a.h', '#pragma once\nint a();\n')
        self.write('firmware/LaunchLabMini/b.h', '#pragma once\n#include "shared.h"\n')
        self.write('firmware/LaunchLabMini/shared.h', '#pragma once\n')
        self.write('firmware/tests/fakes/Arduino.h', '#pragma once\n')
        self.write('firmware/tests/test_a.cpp', '#include "a.h"\n#include "Arduino.h"\nint main() {}\n')
        self.write('firmware/tests/test_b.cpp', '#include <fstream>\n#include "b.h"\n'
                   'int main() { std::ifstream f("firmware/tests/fixtures/b.json"); }\n')
        self.write('firmware/tests/test_reads.cpp', '#include <fstream>\nint main(int, char **v) { std::ifstream f(v[1]); }\n')
        self.write('firmware/tests/fixtures/b.json', '{}\n')
        self.write('firmware/tests/check_py.py', 'import helper_module\nfrom pathlib import Path\n'
                   "DATA = Path(__file__).parent / 'fixtures' / 'b.json'\n")
        self.commit()
        self.cxx = [CXX and __import__('json').loads(CXX)[0] or shutil.which('c++')]

    def suite(self, name, source=None, python=None):
        flags = ['-std=c++17', '-Ifirmware/tests/fakes', '-Ifirmware/LaunchLabMini']
        steps = [['c++', *flags, '-c', f'firmware/tests/{source}', '-o', f'/nonexistent/{name}.o']] if source else []
        steps += [[sys.executable, f'firmware/tests/{python}']] if python else []
        return firmware_tests.Suite(name, steps, [s for s in (source, python) if s])

    def inputs(self):
        suites = [self.suite('test_a', 'test_a.cpp'), self.suite('test_b', 'test_b.cpp'),
                  self.suite('test_reads', 'test_reads.cpp'), self.suite('check_py', python='check_py.py')]
        cache = self.root / 'deps'
        return inputs.suite_inputs(self.root, suites, self.cxx, cache, jobs=2), cache

    def test_dependency_files_named_paths_and_unknown_reads(self):
        found, cache = self.inputs()
        self.assertEqual(found['test_a'], {'firmware/tests/test_a.cpp', 'firmware/LaunchLabMini/a.h',
                                           'firmware/tests/fakes/Arduino.h'})
        self.assertEqual(found['test_b'], {'firmware/tests/test_b.cpp', 'firmware/LaunchLabMini/b.h',
                                           'firmware/LaunchLabMini/shared.h', 'firmware/tests/fixtures/b.json'})
        self.assertIsNone(found['test_reads'], 'reads a file it does not name: its inputs are unknown')
        self.assertIn('scripts/helper_module.py', found['check_py'])
        self.assertIn('scripts/nested_module.py', found['check_py'])
        self.assertIn('firmware/tests/fixtures/b.json', found['check_py'], 'Path(__file__).parent / \'fixtures\' / \'b.json\'')
        # The depfiles are kept, keyed on their inputs' contents.
        self.assertTrue(list(cache.glob('*.json')))

    def test_a_new_include_is_followed_through_the_cache(self):
        self.inputs()
        self.write('firmware/LaunchLabMini/a.h', '#pragma once\n#include "shared.h"\nint a();\n')
        found, _ = self.inputs()
        self.assertIn('firmware/LaunchLabMini/shared.h', found['test_a'])

    def test_selection_since_a_commit(self):
        base = self.git('rev-parse', 'HEAD').strip()
        found, _ = self.inputs()
        self.write('firmware/LaunchLabMini/shared.h', '#pragma once\nint shared;\n')
        changed = inputs.changed_since(self.root, base, ['firmware', 'scripts'])
        self.assertEqual(changed, ['firmware/LaunchLabMini/shared.h'])
        self.assertEqual(inputs.affected(changed, found)[0], ['test_b', 'test_reads'])
        self.write('firmware/tests/fakes/Arduino.h', '#pragma once\nint fake;\n')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'fake')
        changed = inputs.changed_since(self.root, base, ['firmware', 'scripts'])
        self.assertEqual(inputs.affected(changed, found)[0], ['test_a', 'test_b', 'test_reads'])
        self.write('scripts/nested_module.py', 'VALUE = 3\n')
        changed = inputs.changed_since(self.root, base, ['firmware', 'scripts'])
        self.assertIn('check_py', inputs.affected(changed, found)[0])
        self.write('firmware/legacy/old.ino', 'ignored\n')
        self.assertNotIn('firmware/legacy/old.ino', inputs.changed_since(self.root, base, ['firmware']))


class PartialRun(unittest.TestCase):
    """A partial run (-k or --affected) never records a full pass."""

    def run_suite(self, **options):
        tests = fresh_firmware_tests()
        written = []
        tests.compiler_setup = lambda build, cache: (['c++'], {'LAUNCHLAB_REAL_CXX': '["c++"]'}, 'stand-in compiler')
        tests.suites = lambda build, cxx: [tests.Suite('test_one', [[sys.executable, '-c', '']], []),
                                           tests.Suite('test_two', [[sys.executable, '-c', '']], [])]
        tests.unlisted_tests = lambda suites: []
        tests.leaked_private_files = lambda suites: []  # in the public copy it checks the real suite list
        tests.fingerprint = lambda root=None: 'tree'
        tests.input_paths = lambda root=None: ['firmware']
        tests.inputs = types.SimpleNamespace(
            changed_since=lambda root, base, paths: ['firmware/tests/test_one.cpp'],
            suite_inputs=lambda root, suites, real, cache, jobs: {'test_one': {'firmware/tests/test_one.cpp'},
                                                                 'test_two': {'firmware/tests/test_two.cpp'}},
            affected=inputs.affected)
        tests.write_result = lambda path, **result: written.append(result)
        handler = signal.getsignal(signal.SIGTERM)
        self.addCleanup(signal.signal, signal.SIGTERM, handler)
        with tempfile.TemporaryDirectory() as folder:
            gate_dir = Path(folder) / 'gate'
            args = types.SimpleNamespace(no_cache=True, serial=False, list=False, only=[], expect_fingerprint=None,
                                         gate_dir=None, result_json=Path(folder) / 'r.json', jobs=1, verbose=False,
                                         affected=None, cache_dir=Path(folder) / 'cc-cache', cache_mb=1)
            for key, value in options.items():
                setattr(args, key, gate_dir if value == 'GATE' else value)
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                status = tests.run_suite(args, Path(folder))
            stamps = sorted(path.name for path in gate_dir.glob('*.pass')) if gate_dir.exists() else []
        return status, written, stamps, out.getvalue()

    def test_a_full_run_records_its_pass(self):
        status, written, stamps, _ = self.run_suite(gate_dir='GATE')
        self.assertEqual((status, stamps, written[0]['complete']), (0, ['tree.pass'], True))

    def test_an_affected_run_is_incomplete_and_runs_only_what_changed(self):
        status, written, stamps, out = self.run_suite(affected='HEAD')
        self.assertEqual((status, stamps), (0, []))
        self.assertEqual((written[0]['complete'], written[0]['suites']), (False, ['test_one']))
        self.assertIn('1 of 2 suites', out)

    def test_an_affected_run_refuses_the_build_gate(self):
        status, written, stamps, out = self.run_suite(affected='HEAD', gate_dir='GATE')
        self.assertEqual((status, written, stamps), (2, [], []))
        self.assertIn('development only', out)

    def test_a_k_run_records_no_pass(self):
        status, written, stamps, _ = self.run_suite(only=['one'], gate_dir='GATE')
        self.assertEqual((status, stamps, written[0]['complete']), (0, [], False))

    def test_a_tree_changed_during_the_run_is_discarded(self):
        tests_values = iter(['tree', 'other'])
        status = None
        tests = fresh_firmware_tests()
        tests.compiler_setup = lambda build, cache: (['c++'], {}, 'stand-in compiler')
        tests.suites = lambda build, cxx: [tests.Suite('test_one', [[sys.executable, '-c', '']], [])]
        tests.unlisted_tests = lambda suites: []
        tests.leaked_private_files = lambda suites: []  # in the public copy it checks the real suite list
        tests.fingerprint = lambda root=None: next(tests_values)
        handler = signal.getsignal(signal.SIGTERM)
        self.addCleanup(signal.signal, signal.SIGTERM, handler)
        with tempfile.TemporaryDirectory() as folder:
            gate_dir = Path(folder) / 'gate'
            args = types.SimpleNamespace(no_cache=True, serial=False, list=False, only=[], expect_fingerprint='tree',
                                         gate_dir=gate_dir, result_json=None, jobs=1, verbose=False, affected=None)
            with contextlib.redirect_stdout(io.StringIO()):
                status = tests.run_suite(args, Path(folder))
            self.assertFalse(gate_dir.exists() and list(gate_dir.glob('*.pass')))
        self.assertEqual(status, firmware_tests.TREE_CHANGED)


class ThisRepository(unittest.TestCase):
    def test_imported_scripts_are_inputs_and_nothing_excluded_is_named(self):
        paths = firmware_tests.input_paths()
        # Split, so these names are not themselves reads that test_ci_checkout follows.
        for module in ('scripts/' 'local_firmware.py', 'scripts/' 'test_local_firmware.py', 'scripts/' 'calibration_export.py',
                       'scripts/' 'firmware_test_inputs.py'):
            self.assertTrue(inputs.covered(module, paths), module)
        self.assertFalse(inputs.covered('scripts/' + 'render_top_mount_v3.py', paths), 'a CAD script no suite reads')

    def test_the_fingerprint_is_quick(self):
        import time
        start = time.monotonic()
        firmware_tests.fingerprint()
        self.assertLess(time.monotonic() - start, 10)


if __name__ == '__main__':
    unittest.main(verbosity=1, argv=[sys.argv[0]])
