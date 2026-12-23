"""How the host suite's runner orders its work (scripts/firmware_tests.py, Runner.run_all).

Steps several suites need run once, on their own; the longest suites start first; and a suite
that waits for a shared step does not keep a thread from other work. Every suite still runs
to its end or its first failing step, whatever the others do.
"""
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import firmware_tests  # noqa: E402
from firmware_tests import SharedStep, Suite  # noqa: E402


class Order(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='launchlab-runner-')
        self.addCleanup(temp.cleanup)
        self.runner = firmware_tests.Runner(False, False, Path(temp.name), dict(os.environ))
        self.log, self.release, self.running, self.lock = [], threading.Event(), threading.Event(), threading.Lock()
        self.runner.execute = self.execute
        seconds = firmware_tests.SUITE_SECONDS
        self.addCleanup(setattr, firmware_tests, 'SUITE_SECONDS', seconds)

    def execute(self, command, env):
        """A step is ['name'] or ['name', what to do]."""
        name, what = command[0], command[1] if len(command) > 1 else ''
        with self.lock:
            self.log.append(name)
        if name.startswith('run'):
            self.running.set()
        if what == 'wait':
            self.assertTrue(self.release.wait(20), f'{name}: nothing else ran meanwhile')
        if what == 'release':
            self.release.set()
            self.assertTrue(self.running.wait(20), f'{name}: nothing ran after the shared step')
        if what == 'raise':
            raise OSError('no such tool')
        return (1, f'{name} went wrong\n') if what == 'fail' else (0, f'{name} ran\n')

    def run_all(self, suites, jobs, seconds=None):
        firmware_tests.SUITE_SECONDS = seconds or {}
        return {suite.name: (ok, output) for suite, ok, _, output in self.runner.run_all(suites, jobs)}

    def test_the_longest_first(self):
        suites = [Suite(name, [[name]], []) for name in ('quick', 'long', 'other', 'longest')]
        results = self.run_all(suites, 1, {'long': 5, 'longest': 50})
        self.assertEqual(self.log, ['longest', 'long', 'quick', 'other'])
        self.assertEqual(results, {name: (True, f'{name} ran\n') for name in ('quick', 'long', 'other', 'longest')})

    def test_a_shared_step_runs_once_and_first(self):
        shared = SharedStep('filter.o', ['filter'])
        suites = [Suite(f's{i}', [[f'compile{i}'], shared, [f'run{i}']], []) for i in range(5)]
        results = self.run_all(suites, 1)
        self.assertEqual(self.log[0], 'filter')
        self.assertEqual(self.log.count('filter'), 1)
        self.assertEqual(sorted(self.log[1:]), sorted(f'{step}{i}' for i in range(5) for step in ('compile', 'run')))
        self.assertTrue(all(ok for ok, _ in results.values()))

    def test_a_wait_for_a_shared_step_leaves_the_threads_to_other_suites(self):
        # Two threads: one holds the shared step until 'free' has run, so the other must get past
        # both suites that need the step. It was one lock that every waiting thread sat on.
        # 'free' then stays until one of the two runs, so the other thread alone takes them, in line.
        shared = SharedStep('renderer.o', ['renderer', 'wait'])
        suites = [Suite('a', [['compile a'], shared, ['run a']], []), Suite('b', [['compile b'], shared, ['run b']], []),
                  Suite('free', [['free', 'release']], []), Suite('late', [['late']], [])]
        results = self.run_all(suites, 2, {'a': 3, 'b': 2})
        self.assertEqual({name: ok for name, (ok, _) in results.items()}, {'a': True, 'b': True, 'free': True, 'late': True})
        self.assertLess(self.log.index('free'), self.log.index('run a'))
        for later in ('run b', 'late'):
            self.assertLess(self.log.index('run a'), self.log.index(later), 'back at its place in line')

    def test_a_failed_shared_step_fails_the_suites_that_need_it(self):
        for what, said in (('fail', 'filter went wrong'), ('raise', 'OSError: no such tool')):
            with self.subTest(what=what):
                self.log.clear()
                shared = SharedStep('filter.o', ['filter', what])
                suites = [Suite(f's{i}', [[f'compile{i}'], shared, [f'run{i}']], []) for i in range(3)]
                results = self.run_all([*suites, Suite('free', [['free']], [])], 2)
                self.assertEqual({name: ok for name, (ok, _) in results.items()},
                                 {'s0': False, 's1': False, 's2': False, 'free': True})
                self.assertFalse([name for name in self.log if name.startswith('run')])
                self.assertTrue(any(said in output for _, output in results.values()))
                self.assertTrue(all('FAILED (exit 1): filter' in output for name, (_, output) in results.items() if name != 'free'))

    def test_a_failing_step_ends_its_suite_only(self):
        results = self.run_all([Suite('bad', [['one'], ['two', 'fail'], ['three']], []), Suite('broken', [['four', 'raise']], []),
                                Suite('good', [['five'], ['six']], [])], 3)
        self.assertEqual({name: ok for name, (ok, _) in results.items()}, {'bad': False, 'broken': False, 'good': True})
        self.assertNotIn('three', self.log)
        self.assertEqual(results['bad'][1], 'one ran\ntwo went wrong\nFAILED (exit 1): two fail\n')
        self.assertIn('OSError: no such tool', results['broken'][1])

    def test_an_interrupt_ends_every_thread(self):
        del self.runner.execute  # the real one, which starts nothing once the run stops
        suites = [Suite(f's{i}', [[sys.executable, '-c', f'import time; time.sleep({0 if i == 0 else 60})']], []) for i in range(6)]
        before, start = threading.active_count(), time.monotonic()
        firmware_tests.SUITE_SECONDS = {'s0': 1}
        running = self.runner.run_all(suites, 3)
        next(running)
        with self.assertRaises(KeyboardInterrupt):
            running.throw(KeyboardInterrupt())
        self.assertLess(time.monotonic() - start, 50)
        self.assertEqual(threading.active_count(), before)


class Suites(unittest.TestCase):
    def setUp(self):
        self.suites = {suite.name: suite for suite in firmware_tests.suites(Path('build'), ['c++'])}

    def test_the_tables_name_real_suites(self):
        self.assertEqual(sorted(set(firmware_tests.SUITE_SECONDS) - set(self.suites)), [])
        self.assertEqual(sorted(set(firmware_tests.RENDERER_SUITES) - set(firmware_tests.VQF_SUITES)), [])

    def test_a_suite_that_draws_effects_links_the_one_renderer(self):
        # Without it the suite still passes, half a minute later: its own copy of every effect.
        drawing = {path.stem[len('test_'):] for path in (ROOT / 'firmware/tests').glob('test_*.cpp')
                   if 'best_effect_ui.h"' in path.read_text()}
        self.assertTrue(drawing)
        self.assertEqual(sorted(drawing - set(firmware_tests.RENDERER_SUITES)), [])
        for name in firmware_tests.RENDERER_SUITES:
            compile_, *shared, link, _ = self.suites[f'test_{name}'].steps
            self.assertIn('-DBEST_EFFECT_DRAW_LINKED', compile_)
            self.assertEqual([step.name for step in shared], ['vqf.o', 'effect_renderer.o'])
            self.assertIn('build/effect_renderer.o', link)
        self.assertNotIn('-DBEST_EFFECT_DRAW_LINKED', self.suites['test_controls'].steps[0])


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]])
