#!/usr/bin/env python3
"""LaunchLab firmware host suite: every regression test that needs no device.

Runs the ASan/UBSan C++ suites, the Python harnesses that compile real sketch
code with fakes, and the replay checks on the retained public evidence, in
parallel (one job per core by default). Each suite's output is captured and
printed as one block; failures always print in full. Exit status is non-zero
when any suite fails.

  scripts/test-firmware.sh                 # parallel, one status line per suite
  scripts/test-firmware.sh --serial        # one at a time, live output, no cache (debugging)
  scripts/test-firmware.sh -k usb -v       # only suites whose name contains "usb"
  scripts/test-firmware.sh --no-cache --result-json OUT.json   # release run
  scripts/test-firmware.sh --list
  scripts/test-firmware.sh --affected origin/main   # development: only suites whose inputs changed

Compiles go through a cache keyed on preprocessed sources (host_cc_cache.py);
the test binaries always run. The build gate (firmware/tools/host_suite_gate.sh)
uses --gate-dir: the run is tied to a fingerprint of the exact working tree,
refused when the tree changes during the run, and a pass is remembered so an
unchanged tree is not tested twice. The fingerprint is a digest of the input
files' contents (scripts/firmware_test_inputs.py), so committing a tested tree
unchanged keeps its pass. A partial run (-k, --affected) never records one.

Every test_*.cpp and check_*.py in firmware/tests must be a suite here or be
listed in NOT_IN_HOST_SUITE with a reason, so a new test cannot be left out.

The public launchlab repository holds a copy of this file and of every test
that needs nothing private (scripts/sync_public_firmware.py). Its
firmware/SYNC.json marks that copy: there the PRIVATE_ONLY suites are not
run, and their files must not be present.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import queue
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

if str(Path(__file__).resolve().parent) not in sys.path:  # also when loaded by path (importlib)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import firmware_test_inputs as inputs  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TESTS = 'firmware/tests'
# Everything the suite and the firmware build read. Build outputs are ignored. A pass is reused
# for an unchanged fingerprint, so a file a suite reads must be here, or be a module a Python suite
# imports or a script it names (added by firmware_test_inputs.input_paths), less FINGERPRINT_EXCLUDE there;
# firmware/tests/test_ci_checkout.py checks that, and that the host suite workflow's path filters cover the same files.
FINGERPRINT_PATHS = ['firmware', 'scripts/test-firmware.sh', 'scripts/firmware_tests.py', 'scripts/host_cc_cache.py',
                     'scripts/firmware_test_inputs.py',
                     'scripts/check-release-gate.py', 'scripts/firmware-channel.py', 'scripts/firmware_proof.py',
                     'scripts/sync_public_firmware.py', 'docs/FIRMWARE_HAND_TEST_CHECKLIST.md',
                     'scripts/build_splash_logo.py', 'brand/launchlab-mark-mono.svg', 'brand/launchlab-wordmark-dark.svg',
                     '.github/workflows/firmware-host-suite.yml', '.github/workflows/firmware-device-build.yml']
SUITE_TIMEOUT_S = 900
TREE_CHANGED = 3  # exit status: the result does not belong to one tree

SANITIZE = ['-std=c++17', '-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
INCLUDES = ['-Ifirmware/tests/fakes', '-Ifirmware/LaunchLabRpm', '-Ifirmware/LaunchLabMini']

# C++ suites built with the VQF filter (single precision, as on the device).
VQF_SUITES = '''
decay_models decay_record stopped_estimate analysis_rpm_filter analysis_mode analysis_ui
relative_pitch audio_metadata audio_metadata_store settings_save
accel_range bmi270_fifo i2c_bus_recovery appearance nvs_budget best_effect_sound
device_backup device_restore device_wipe wipe_confirmation sticks3 sticks3_level bey_compass sticks3_power
motion_activity low_battery sensor_idle launch_feedback launch_motion motion_replay
motion_store practice_history practice_store orientation_estimator
mount_orientation mount_orientation_setting analog_tachometer swing_reset
edge_start edge_interpolation sound_interference start_mark_reference mark_light startup_single_peak paired_rpm_estimators rpm_hardening
rpm_estimator_setting sensor_profile_setting display_flip wake_ui_state controls
controls_ui power_diagnostics weak_slowdown power_signal_recovery store_presence
practice_views history_idle_checkpoint usb_awake usb_tx hil_resync
usb_command_guard pm1_idle power_key palette milestones physical_effects classic_effects
elemental_effects effect_set effect_set_compat milestone_rollback flash_log storage_faults history_log_compat
eva_effects slayer_effects ninja_effects nier_effects sorcery_effects
aura_effects alchemy_effects phantom_effects armory_effects grimoire_effects ripsaw_effects corsair_effects reaper_effects
fx_effects fx_sound fx_music music_stream fx_fuzz fx_share effect_store effect_store_compat training_compat loaded_compat loaded_effects fx_transfer
shake_wake wear_check rpm_curve power_lab frame_rows celebration_pacing adc_clock mic_rpm mic_view mic_session
dark_display ble_advertising ble_security ble_battle_pass ble_motion bluetooth_setting radio_calibration ipc_stack
battle_beacon rival_book battle_session battle_table battle_ui training training_ui splash
spin_forecast previous_forecast spin_history spin_history_curves
'''.split()

# CPU seconds of the suites that take longest, compiled from scratch (Apple M2 Max, 2026-12-22). They only set the
# order: the longest start first, so that none of them is left running alone at the end.
SUITE_SECONDS = {
    'test_appearance': 40, 'check_ui_render': 36, 'test_fx_effects': 34, 'test_fx_fuzz': 27, 'check_best_sound_pipeline': 20,
    'test_fx_share': 18, 'test_fx_sound': 17, 'test_loaded_effects': 11, 'test_firmware_proof': 11, 'check_restore_pipeline': 11,
    'test_fx_music': 11, 'check_pm1_idle': 11, 'test_best_effect_sound': 10, 'test_device_backup': 10, 'test_release_gate': 10,
    'test_sound_interference': 10, 'check_backup_export': 9, 'test_music_stream': 9, 'test_effect_store': 9,
    'check_start_floor_replays': 9, 'test_sync_public_firmware': 8, 'check_save_paths': 7, 'test_firmware_channels': 6,
    'check_paired_rpm_replays': 6, 'test_captured_replay_runner': 5, 'test_device_restore': 5, 'test_gate_evidence': 5,
}

# Of those, the ones that draw with BestEffectUI::Renderer. Compiling its draw() takes half a minute, so they link
# one compiled copy (firmware/tests/effect_renderer.cpp).
RENDERER_SUITES = [name for name in VQF_SUITES if name.endswith('_effects') and name != 'loaded_effects'] + ['appearance']

# Libraries a VQF suite links besides the filter: share codes are zlib streams; appearance draws its themes on threads.
SUITE_LIBS = {'fx_share': ['-lz'], 'appearance': ['-pthread']}

# C++ suites for the original LaunchLab RPM board (firmware/LaunchLabRpm).
RPM_BOARD_SUITES = 'launch_detector launch_history optical_calibration touch_filter'.split()

# Python harnesses that extract and compile production sketch code.
PYTHON_HARNESSES = '''
motion_playback motion_pipeline power_log_retry history_retry usb_pipeline
imu_startup mount_pipeline wipe_pipeline controls_pipeline best_sound_pipeline
pm1_idle power_key_pipeline idle_power_pipeline sensor_idle_pipeline save_paths
cpu_power_pipeline hil_isolation mic_isolation usb_flush hil_rig_upload usb_command_pipeline
ui_render hil_themes hil_milestones hil_commands usb_config wear_pipeline usb_standby_pipeline keep_awake status_feeds
codec_handover sleep_scale hil_since_boot main_layout listing_pipeline restore_pipeline backup_export hil_power_bounds hil_stalled_transfers
analysis_pipeline analysis_lifecycle spin_history_pipeline analysis_worker analysis_result_persistence calibration_export analysis_release forecast_score training_pipeline ble_link page_overlays press_aim splash_pipeline
'''.split()

# Python unit tests: the private-corpus runner's synthetic contracts (no
# private data), the mic capture tool, the release gate, its orchestration plan and its evidence keys, the since-boot check, the host suite's
# compile cache, the build gate, the build's static RAM check and its wrapped-function check, the HIL settings walk, the public
# repo's include layout, the CI checkout's frozen releases, the rig's status read, the HIL preflight, the mic stop wait,
# the mic page's IMU gaps, nvs_tight's history fill, restore_partial's checks, nvs_erased against a firmware model, boot notices after a restart that lost its USB output, min_rpm's snapshot order, milestone rows naming added effects, Training's held pull, the host's USB wedge recovery, the unit flashing tool and its ledger, the contributor proof, the public sync, and this runner's inputs and order.
PYTHON_TESTS = ('captured_replay_runner mic_capture release_gate release_gate_plan gate_evidence hil_since_boot firmware_channels host_cc_cache build_gate '
                'static_ram link_wraps hil_overhead hil_settings_walk public_layout ci_checkout hil_status_read hil_preflight hil_mic_stop_wait hil_mic_gaps hil_history_fill hil_restore_partial hil_nvs_erased '
                'hil_boot_notice hil_snapshot_order hil_milestone_list hil_held_pull hil_usb_recovery flash_unit '
                'firmware_proof sync_public_firmware host_suite_inputs host_suite_runner toolchain').split()

# Replay checks on firmware/evidence: (check script, replay source or None).
REPLAY_CHECKS = [
    ('check_analog_replays', 'replay_analog_tachometer.cpp'),
    ('check_sticks3_replays', 'replay_sticks3.cpp'),
    ('check_tcrt_sensitivity', 'replay_sticks3.cpp'),
    ('check_paired_rpm_replays', None),
    ('check_start_floor_replays', 'replay_sticks3.cpp'),
    ('check_clipped_replays', 'replay_sticks3.cpp'),
]

NOT_IN_HOST_SUITE = {
    'check_captured_replays.py': 'private recordings; run scripts/test-real-captures.sh',
    'check_usb_awake.py': 'compiles test_usb_awake.cpp, already the usb_awake suite',
}

# Suites that need what only this repository has. The public copy leaves
# their files out and runs every other suite.
RECORDINGS = 'replays the pull recordings in firmware/evidence, which stay private'
PRIVATE_ONLY = {
    **{check: RECORDINGS for check, _ in REPLAY_CHECKS},
    'check_wear_pipeline': RECORDINGS,
    'check_forecast_score': 'scores against launches measured in the owner\'s videos, which stay private',
    'test_spin_history_curves': "replays the owner's filmed launches, which stay private",
    'test_sound_interference': 'replays the song-coupling captures in firmware/evidence, which stay private',
    **{f'test_{name}': 'the original RPM board firmware (firmware/LaunchLabRpm) is not published'
       for name in RPM_BOARD_SUITES},
    'test_captured_replay_runner': 'tests the runner for the private capture corpus',
    'test_mic_capture': 'tests the mic recording tool, which stays private',
    'test_release_gate': 'tests the release gate tooling, which stays private',
    'test_release_gate_plan': "tests the release gate's plan, which stays private",
    'test_gate_evidence': "tests the release gate's evidence keys, which stay private",
    'test_firmware_channels': 'tests the release channel tooling, which stays private',
    'test_flash_unit': "tests the owner's unit flashing tool, which stays private",
    'test_build_gate': 'tests the private build scripts (the public repo builds with scripts/build-firmware.sh)',
    'test_ci_checkout': "tests this repository's CI checkout",
    'test_sync_public_firmware': 'tests the sync to the public repository, which runs here',
}
# Files in firmware/tests that stay private without a suite of their own.
PRIVATE_FILES = {
    'fixtures/spin_forecast/launches.json': "launches measured in the owner's videos",
    'fixtures/spin_history_heard.txt': "the owner's filmed launches",
    'check_captured_replays.py': 'private recordings',
    'replay_captured_detector.cpp': 'replays private recordings',
    'replay_launch.cpp': 'replays recordings with the original RPM board detector',
    'replay_calibration.cpp': 'replays recordings with the original RPM board calibration',
}
# The marker of the public copy, written by scripts/sync_public_firmware.py.
PUBLIC_MARKER = 'firmware/SYNC.json'


def public_checkout():
    return (ROOT / PUBLIC_MARKER).is_file()


class Suite:
    def __init__(self, name, steps, sources):
        self.name, self.steps, self.sources = name, steps, sources


class SharedStep:
    """A command several suites need. It runs once, as work of its own (Runner.run_all)."""
    def __init__(self, name, command):
        self.name, self.command = name, command
        self.result = None  # (exit status, output) once it ran

    def ready(self):
        return True

    def go_on(self, runner):
        try:
            self.result = runner.execute(self.command, runner.suite_env(self.name))
        except Exception as error:
            self.result = 1, f'{type(error).__name__}: {error}\n'

    def take(self):
        """The result for one suite. A failure is explained by the first that asks: 130 suites link the filter."""
        result = self.result
        if result[0] != 0:
            self.result = result[0], f'{self.name} failed; another suite above or below has its output\n'
        return result


class Progress:
    """One suite on its way through its steps."""
    def __init__(self, suite):
        self.suite, self.next, self.seconds, self.output = suite, 0, 0.0, []

    def ready(self):
        step = self.suite.steps[self.next]
        return not isinstance(step, SharedStep) or step.result is not None

    def go_on(self, runner):
        """Run the steps left; the suite's result, or None when it has to wait for a shared step."""
        start = time.monotonic()
        try:
            env = runner.suite_env(self.suite.name)
            while self.next < len(self.suite.steps):
                if not self.ready():
                    self.seconds += time.monotonic() - start
                    return None
                step = self.suite.steps[self.next]
                self.next += 1
                shared = isinstance(step, SharedStep)
                returncode, output = step.take() if shared else runner.execute(step, env)
                self.output.append(output)
                if returncode != 0:
                    self.output.append(f'FAILED (exit {returncode}): {" ".join(step.command if shared else step)}\n')
                    break
            else:
                returncode = 0
        except Exception as error:  # a broken step is a failed suite, not a crashed run
            returncode = 1
            self.output.append(f'{type(error).__name__}: {error}\n')
        return self.suite, returncode == 0, self.seconds + time.monotonic() - start, ''.join(self.output)


def suites(build, cxx):
    """Every suite. Runner.run_all starts the longest first (SUITE_SECONDS), whatever their order here."""
    result = []
    for check, replay in REPLAY_CHECKS:
        if replay is None:
            # Builds its own replay binaries; its report stays out of the repository.
            steps = [[sys.executable, f'{TESTS}/{check}.py', str(build / f'{check}.json')]]
        else:
            exe = str(build / check)
            steps = [[*cxx, '-std=c++17', '-O2', *INCLUDES, f'{TESTS}/{replay}', '-o', exe],
                     [sys.executable, f'{TESTS}/{check}.py', exe]]
        result.append(Suite(check, steps, [f'{check}.py'] + ([replay] if replay else [])))
    for name in PYTHON_TESTS:
        result.append(Suite(f'test_{name}', [[sys.executable, f'{TESTS}/test_{name}.py']], [f'test_{name}.py']))
    for name in PYTHON_HARNESSES:
        # Some harnesses compile a test_<name>.cpp around the extracted code.
        result.append(Suite(f'check_{name}', [[sys.executable, f'{TESTS}/check_{name}.py']],
                            [f'check_{name}.py', f'test_{name}.cpp']))
    for name in ('calibration_audio', 'local_firmware', 'audio_capture', 'replay_calibration'):
        result.append(Suite(f'test_{name}', [[sys.executable, f'scripts/test_{name}.py']], []))
    # Separate RTOS stand-ins give the result worker real thread ownership.
    exe = str(build / 'analysis_result_service')
    result.append(Suite('test_analysis_result_service', [
        [*cxx, *SANITIZE, '-pthread', '-Ifirmware/tests/fakes/analysis_result_host', *INCLUDES,
         f'{TESTS}/test_analysis_result_service.cpp', '-o', exe],
        [exe]], ['test_analysis_result_service.cpp']))
    # The filter is compiled once and linked into every suite that uses it.
    vqf_flags = [*SANITIZE, '-DVQF_SINGLE_PRECISION', *INCLUDES]
    vqf = SharedStep('vqf.o', [*cxx, *vqf_flags, '-c', 'firmware/LaunchLabMini/src/vqf/vqf.cpp',
                               '-o', str(build / 'vqf.o')])
    # The Best celebrations' renderer, once for the suites that draw with it, without fused
    # multiply-adds like the device's build of it (best_effect_ui.h).
    renderer = SharedStep('effect_renderer.o', [*cxx, *vqf_flags, '-ffp-contract=off', '-c', f'{TESTS}/effect_renderer.cpp',
                                                '-o', str(build / 'effect_renderer.o')])
    for name in VQF_SUITES:
        exe, draws = str(build / name), name in RENDERER_SUITES
        result.append(Suite(f'test_{name}', [
            [*cxx, *vqf_flags, *(['-DBEST_EFFECT_DRAW_LINKED'] if draws else []),
             '-c', f'{TESTS}/test_{name}.cpp', '-o', f'{exe}.o'],
            vqf, *([renderer] if draws else []),
            [*cxx, *SANITIZE, f'{exe}.o', *([str(build / 'effect_renderer.o')] if draws else []), str(build / 'vqf.o'),
             *SUITE_LIBS.get(name, []), '-o', exe],
            [exe]], [f'test_{name}.cpp']))
    # The production optical owner on the synchronous ESP-IDF stand-ins.
    exe = str(build / 'acquisition_owner')
    result.append(Suite('test_acquisition_owner', [
        [*cxx, *SANITIZE, '-Ifirmware/tests/fakes/acquisition_host', *INCLUDES,
         f'{TESTS}/test_acquisition_owner.cpp', '-o', exe],
        [exe]], ['test_acquisition_owner.cpp']))
    for name in RPM_BOARD_SUITES:
        exe = str(build / name)
        result.append(Suite(f'test_{name}', [
            [*cxx, *SANITIZE, *INCLUDES, f'{TESTS}/test_{name}.cpp', '-o', exe],
            [exe]], [f'test_{name}.cpp']))
    return result


def unlisted_tests(all_suites):
    covered = {source for suite in all_suites for source in suite.sources} | set(NOT_IN_HOST_SUITE)
    present = {path.name for pattern in ('test_*.cpp', 'test_*.py', 'check_*.py')
               for path in (ROOT / TESTS).glob(pattern)}
    return sorted(present - covered)


def private_test_files(all_suites):
    """Files in firmware/tests that never go to the public repository."""
    unknown = sorted(set(PRIVATE_ONLY) - {suite.name for suite in all_suites})
    assert not unknown, f'PRIVATE_ONLY names no suite: {unknown}'
    owned = {source for suite in all_suites if suite.name in PRIVATE_ONLY for source in suite.sources}
    # A source a public suite also uses (replay_sticks3.cpp is not) cannot be left out.
    shared = owned & {source for suite in all_suites if suite.name not in PRIVATE_ONLY for source in suite.sources}
    assert not shared, f'private-only suites share files with public ones: {sorted(shared)}'
    return sorted(owned | set(PRIVATE_FILES))


def checkout_suites(all_suites):
    """The suites this checkout runs: all of them here, the public ones in the public copy."""
    if not public_checkout():
        return all_suites
    return [suite for suite in all_suites if suite.name not in PRIVATE_ONLY]


def leaked_private_files(all_suites):
    """Private-only test files present in the public copy (none may be)."""
    if not public_checkout():
        return []
    return [name for name in private_test_files(all_suites) if (ROOT / TESTS / name).exists()]


def git(*args, root=ROOT):
    return subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True).stdout


def input_paths(root=ROOT):
    """FINGERPRINT_PATHS and the scripts the registered Python suites import or name."""
    return inputs.input_paths(Path(root), FINGERPRINT_PATHS, suites(Path('build'), ['c++']))


def fingerprint(root=ROOT):
    """Digest of the contents of everything the suite and the build read, without writing to git.

    It is the same for the same file contents whatever is committed, and ignores
    files outside the inputs (firmware_test_inputs.FINGERPRINT_EXCLUDE).
    """
    return inputs.digest(inputs.tree_entries(Path(root), input_paths(root)))


class Runner:
    def __init__(self, verbose, serial, build, env):
        self.verbose, self.serial, self.build, self.env = verbose, serial, build, env
        self.lock = threading.RLock()
        self.processes = set()
        self.stopping = False

    def run_all(self, selected, jobs):
        """Run the suites, and the shared steps they need, on `jobs` threads; yield each suite's
        (suite, passed, seconds, output) as it ends.

        Shared steps start first, then the suites, longest first (SUITE_SECONDS). A suite that comes
        to a shared step still to finish goes back to its place in line, so no thread stands still for it.
        """
        shared = dict.fromkeys(step for suite in selected for step in suite.steps if isinstance(step, SharedStep))
        order = [*shared, *(Progress(suite) for suite in
                            sorted(selected, key=lambda suite: -SUITE_SECONDS.get(suite.name, 0)))]
        line, place = list(order), {work: i for i, work in enumerate(order)}
        changed, results = threading.Condition(self.lock), queue.SimpleQueue()

        def worker():
            while True:
                with changed:
                    while (work := next((w for w in line if w.ready()), None)) is None:
                        if not line:
                            return
                        changed.wait()
                    line.remove(work)
                result = work.go_on(self)
                with changed:
                    if result is None and isinstance(work, Progress):
                        line.append(work)
                        line.sort(key=place.get)
                    changed.notify_all()
                if result is not None:
                    results.put(result)

        threads = [threading.Thread(target=worker, daemon=True) for _ in range(min(jobs, len(order)))]
        for thread in threads:
            thread.start()
        try:
            for _ in selected:
                yield results.get()
        except BaseException:
            self.stop()  # what is left ends at once: execute() starts nothing more
            raise
        finally:
            for thread in threads:
                thread.join()

    def suite_env(self, name):
        """Each suite's temporary files stay in its own directory, removed with the run."""
        env = dict(self.env, TMPDIR=str(self.build / 'tmp' / name))
        os.makedirs(env['TMPDIR'], exist_ok=True)
        return env

    def execute(self, command, env):
        with self.lock:
            if self.stopping:
                return 1, 'stopped\n'
            process = subprocess.Popen(
                command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, start_new_session=True,
                stdout=None if self.serial else subprocess.PIPE,
                stderr=None if self.serial else subprocess.STDOUT)
            self.processes.add(process)
        timeout = ''
        try:
            out, _ = process.communicate(timeout=SUITE_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            out, _ = process.communicate()
            timeout = f'TIMEOUT after {SUITE_TIMEOUT_S} s\n'
        finally:
            with self.lock:
                self.processes.discard(process)
        return process.returncode, (out or b'').decode(errors='replace') + timeout

    def stop(self):
        with self.lock:
            self.stopping = True
            for process in self.processes:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass

    def report(self, suite, ok, seconds, output):
        status = 'PASS' if ok else 'FAIL'
        with self.lock:
            if self.serial or not (self.verbose or not ok):
                print(f'{status}  {suite.name}  {seconds:.1f} s', flush=True)
                return
            print(f'===== {status}  {suite.name}  {seconds:.1f} s =====', flush=True)
            print(output.rstrip('\n'), flush=True)
            print(f'===== end {suite.name} =====', flush=True)


def compiler_setup(build, cache_dir):
    """(compiler argv for the suites, environment).

    A `c++` shim stands in for both `c++` and $CXX, so harnesses that call
    `c++` directly use $CXX too; with a cache directory it is the cache.
    """
    real = shlex.split(os.environ.get('CXX', 'c++'))
    real[0] = shutil.which(real[0]) or real[0]
    identity = subprocess.run(real + ['--version'], capture_output=True, text=True).stdout
    shim_dir = build / 'bin'
    shim_dir.mkdir()
    shim = shim_dir / 'c++'
    target = [sys.executable, str(ROOT / 'scripts/host_cc_cache.py')] if cache_dir else real
    shim.write_text(f'#!/bin/sh\nexec {shlex.join(target)} "$@"\n')
    shim.chmod(0o755)
    env = dict(os.environ, PATH=f'{shim_dir}{os.pathsep}{os.environ.get("PATH", "")}', CXX=str(shim),
               LAUNCHLAB_REAL_CXX=json.dumps(real), LAUNCHLAB_CXX_ID=identity, LAUNCHLAB_SUITE_TMP=str(build))
    if cache_dir:
        env['LAUNCHLAB_CC_CACHE'] = str(cache_dir)
    # Undefined behaviour fails the suite: by default UBSan only prints a
    # report and the test carries on (a negative shift once went unnoticed).
    env.setdefault('UBSAN_OPTIONS', 'halt_on_error=1:print_stacktrace=1')
    return [str(shim)], env, identity


def prune_cache(cache_dir, keep_bytes):
    """Drop least recently used entries beyond the size budget."""
    entries = sorted(cache_dir.glob('*/*.out'), key=lambda path: path.stat().st_mtime, reverse=True)
    total = 0
    for entry in entries:
        total += entry.stat().st_size
        if total > keep_bytes:
            entry.unlink(missing_ok=True)
            entry.with_suffix('.err').unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('-j', '--jobs', type=int, default=os.cpu_count() or 1)
    parser.add_argument('--serial', action='store_true',
                        help='one suite at a time with live output and no compile cache (debugging)')
    parser.add_argument('-v', '--verbose', action='store_true', help='print every suite\'s output, not only failures')
    parser.add_argument('-k', dest='only', action='append', default=[], help='run suites whose name contains this')
    parser.add_argument('--affected', metavar='BASE',
                        help='development only: run the suites whose inputs differ from the commit BASE '
                             '(never a full pass: no gate stamp, an incomplete --result-json)')
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--no-cache', action='store_true', help='compile everything from scratch')
    parser.add_argument('--cache-dir', type=Path, default=ROOT / 'firmware/build-host-suite/cc-cache')
    parser.add_argument('--cache-mb', type=int, default=2048, help='compile cache size budget')
    parser.add_argument('--result-json', type=Path, help='write the run\'s result here (for the release gate)')
    parser.add_argument('--fingerprint', action='store_true', help='print the working-tree fingerprint and exit')
    parser.add_argument('--gate-dir', type=Path, help='build gate: remember passes per working-tree fingerprint')
    parser.add_argument('--expect-fingerprint', help='build gate: fail unless the tree has this fingerprint')
    parser.add_argument('--build-info', nargs=2, metavar=('BUILD_DIR', 'STATUS'),
                        help='build gate: record the image\'s provenance and host suite status, then exit')
    args = parser.parse_args()

    if args.fingerprint:
        print(fingerprint())
        return 0
    # The build gate starts the suite as a background job, which inherits
    # SIGINT and SIGQUIT ignored, and ignored signals stay ignored across exec.
    # Suites must see the same dispositions as from a terminal.
    if signal.getsignal(signal.SIGINT) is signal.SIG_IGN:
        signal.signal(signal.SIGINT, signal.default_int_handler)
    if signal.getsignal(signal.SIGQUIT) is signal.SIG_IGN:
        signal.signal(signal.SIGQUIT, signal.SIG_DFL)
    if args.build_info:
        write_build_info(Path(args.build_info[0]), args.build_info[1], args.expect_fingerprint or fingerprint())
        return 0
    build = Path(tempfile.mkdtemp(prefix='launchlab-host-suite-'))
    try:
        return run_suite(args, build)
    finally:
        shutil.rmtree(build, ignore_errors=True)


def run_suite(args, build):
    cache_dir = None if args.no_cache or args.serial else args.cache_dir
    if cache_dir:
        cache_dir.mkdir(parents=True, exist_ok=True)
    cxx, env, identity = compiler_setup(build, cache_dir)
    every_suite = suites(build, cxx)
    selected = all_suites = checkout_suites(every_suite)
    if args.list:
        print('\n'.join(suite.name for suite in all_suites))
        return 0
    missing = unlisted_tests(every_suite)
    if missing:
        print('Tests in firmware/tests that the host suite does not run (add them to scripts/firmware_tests.py, '
              'or to NOT_IN_HOST_SUITE with a reason):\n  ' + '\n  '.join(missing), file=sys.stderr)
        return 1
    leaked = leaked_private_files(every_suite)
    if leaked:
        print(f'Private-only tests in the public copy ({PUBLIC_MARKER} is present); they need what only the '
              'private repository has:\n  ' + '\n  '.join(leaked), file=sys.stderr)
        return 1
    if args.only:
        selected = [suite for suite in all_suites if any(key in suite.name for key in args.only)]
        if not selected:
            print(f'No suite matches {args.only}', file=sys.stderr)
            return 1
    affected = getattr(args, 'affected', None)
    partial = bool(args.only or affected)
    if affected:
        if args.gate_dir or args.expect_fingerprint:
            print('--affected is for development only, not for the build gate', file=sys.stderr)
            return 2
        selected = affected_suites(args, selected, env)
        if selected is None:
            return 2
        if not selected:
            print('HOST SUITE: nothing to run')
            return 0

    tree = fingerprint()
    if args.expect_fingerprint and tree != args.expect_fingerprint:
        print(f'Working tree changed before the host suite started ({tree} != {args.expect_fingerprint})',
              file=sys.stderr)
        return TREE_CHANGED
    stamp = args.gate_dir / f'{tree}.pass' if args.gate_dir and not partial else None
    # A release run (--result-json) always runs: it records this run, not an earlier pass.
    if stamp and stamp.exists() and not args.result_json:
        print(f'HOST SUITE PASSED: already passed for this exact working tree ({tree}); not re-run')
        return 0

    jobs = 1 if args.serial else max(1, args.jobs)
    runner = Runner(args.verbose, args.serial, build, env)
    signal.signal(signal.SIGTERM, lambda *_: (runner.stop(), sys.exit(143)))
    started = datetime.datetime.now(datetime.timezone.utc)
    start = time.monotonic()
    not_run = sorted(set(PRIVATE_ONLY)) if public_checkout() else []
    print(f'Host suite: {len(selected)} suites, {jobs} parallel job{"s" * (jobs != 1)}'
          f'{", compile cache " + str(cache_dir) if cache_dir else ", no compile cache"}'
          f'{f" ({len(not_run)} private-only suites are not in this public copy)" if not_run else ""}', flush=True)
    failed = []
    try:
        for suite, ok, seconds, output in runner.run_all(selected, jobs):
            runner.report(suite, ok, seconds, output)
            if not ok:
                failed.append(suite.name)
    except KeyboardInterrupt:
        runner.stop()
        raise
    elapsed = time.monotonic() - start
    changed = fingerprint() != tree
    passed = not failed and not changed
    if failed:
        print(f'HOST SUITE FAILED: {len(failed)} of {len(selected)} suites in {elapsed:.0f} s: {" ".join(sorted(failed))}')
    elif changed:
        print('HOST SUITE RESULT DISCARDED: the working tree changed while it ran; run it again.')
    else:
        print(f'HOST SUITE PASSED: {len(selected)} suites in {elapsed:.0f} s'
              f'{f" (partial: {len(selected)} of {len(all_suites)}, not a full pass)" if partial else ""}')
    if args.result_json:
        write_result(args.result_json, passed=passed, suites=[suite.name for suite in selected],
                     failed=sorted(failed), complete=not partial, tree=tree, tree_changed=changed,
                     compile_cache=cache_dir is not None, started=started, seconds=elapsed, compiler=identity,
                     not_run=not_run)
    if passed and stamp:
        args.gate_dir.mkdir(parents=True, exist_ok=True)
        stamp.write_text(f'{len(selected)} suites passed in {elapsed:.0f} s\n')
        for old in sorted(args.gate_dir.glob('*.pass'), key=lambda path: path.stat().st_mtime)[:-100]:
            old.unlink(missing_ok=True)
    if cache_dir:
        prune_cache(cache_dir, args.cache_mb << 20)
    return 0 if passed else 1 if failed else TREE_CHANGED


def affected_suites(args, candidates, env):
    """The suites of `candidates` whose inputs differ from args.affected, or None when that is not a commit."""
    try:
        changed = inputs.changed_since(ROOT, args.affected, input_paths())
    except subprocess.CalledProcessError as error:
        print(f'--affected {args.affected}: {error.stderr.decode(errors="replace").strip()}', file=sys.stderr)
        return None
    start = time.monotonic()
    real = json.loads(env['LAUNCHLAB_REAL_CXX'])
    names, reason = inputs.affected(changed, inputs.suite_inputs(
        ROOT, candidates, real, args.cache_dir.parent / 'deps', max(1, args.jobs)))
    chosen = candidates if names is None else [suite for suite in candidates if suite.name in names]
    print(f'Affected since {args.affected}: {len(chosen)} of {len(candidates)} suites '
          f'({"all: " if names is None else ""}{reason}; worked out in {time.monotonic() - start:.1f} s). '
          'A partial run: the build gate and CI still run every suite.', flush=True)
    return chosen


def source(root=None):
    """(HEAD commit, whether anything the suite or build reads differs from it)."""
    root = root or ROOT
    try:
        status = git('status', '--porcelain', '-z', '--no-renames', '--', *input_paths(root), root=root).decode().split('\0')
        return (git('rev-parse', 'HEAD', root=root).decode().strip(),
                any(line[3:] and not inputs.excluded(line[3:]) for line in status))
    except (OSError, subprocess.CalledProcessError):
        return None, True


def write_build_info(build_dir, status, tree):
    """Provenance of a gated firmware image, read by run_hil.py and the release gate."""
    commit, dirty = source()
    image = build_dir / 'LaunchLabMini.ino.bin'
    info = {
        'host_suite': status,
        'tree_fingerprint': tree,
        'source_commit': commit,
        'source_dirty': dirty,
        'image': image.name,
        'image_sha256': hashlib.sha256(image.read_bytes()).hexdigest() if image.exists() else None,
        'built_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
    }
    (build_dir / 'build-info.json').write_text(json.dumps(info, indent=1) + '\n')


def write_result(path, *, passed, suites, failed, complete, tree, tree_changed, compile_cache, started, seconds,
                 compiler, not_run=()):
    commit, dirty = source()
    result = {
        'tool': 'scripts/firmware_tests.py',
        'passed': passed,
        'complete': complete,
        'checkout': 'public' if public_checkout() else 'private',
        'suites': suites,
        'private_only_not_run': list(not_run),
        'failed': failed,
        'source_commit': commit,
        'source_dirty': dirty,
        'tree_fingerprint': tree,
        'tree_changed_during_run': tree_changed,
        'compile_cache': compile_cache,
        'started_utc': started.isoformat(timespec='seconds'),
        'seconds': round(seconds, 1),
        'compiler': compiler.splitlines()[0] if compiler else None,
        'platform': platform.platform(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=1) + '\n')


if __name__ == '__main__':
    sys.exit(main())
