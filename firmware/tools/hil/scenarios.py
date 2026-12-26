"""Scenario library. Each scenario takes a Rig and records checks.

Severity: 'fail' marks behaviour the owner's goals rule out (no RPM, a crash,
a hung save, "Motion out of range", a lost valid pull); 'warn' marks
degradations worth a look (e.g. a pull that starts inside the rearm second).
"""
import base64
import random
import re
import subprocess
import time
from pathlib import Path

import fx_client
import milestones
import ble_scenarios
import signals
import splash
import themes
from hil_device import DeviceError, Line, number
from rig import GRAVITY

PROFILES = {'standard': 0, 'tcrt5000': 1}


def settle(rig, seconds=2.5):
    """Idle sources, then a fused, settled orientation and a READY detector."""
    rig.idle_sources()
    time.sleep(seconds)
    block = rig.wait_ready(25)
    rig.check('detector ready and fusion settled', block is not None)
    return block


def drain_history(rig, timeout=25):
    """Let the coalesced history save run so the next scenario starts clean."""
    d = rig.dev
    end = time.time() + timeout
    while time.time() < end:
        block = d.status()
        if block.get('HISTORY_STATUS', {}).get('pending') == '0' and block.get('MOTION_STATUS', {}).get('pending') == '0':
            return True
        time.sleep(1)
    return False


def counter(block, tag, key):
    """A status count, for a before/after difference: most counts are since boot (SINCE_BOOT)."""
    return int(number(block.get(tag, {}).get(key), 0))


# Status figures that count from boot: low-water marks, maxima and counters the
# firmware resets only at a restart (a whole line when the tag has no fields:
# every status reprints the recent MOTION_GAP lines). In HIL all they hold what
# every earlier scenario did, so a check decided on one reboots first (reboot()),
# takes a before/after difference (counter()), or is listed in SINCE_BOOT_OK
# with how it guards against an earlier scenario. check_hil_since_boot.py
# enforces it; 0.20.7's gate lost two reruns to such reads.
SINCE_BOOT = {
    'HEAP_STATUS': ('internal_min_free', 'dma_min_free'),  # heap_caps_get_minimum_free_size()
    'STACK': ('loop_min_free_bytes',),  # uxTaskGetStackHighWaterMark()
    'PERF': ('max_batch_us', 'max_read_gap_us', 'invalid_frames', 'lost_events', 'adc_stalls', 'ui_stalls',
             'usb_drain_timeouts', 'usb_rejected_commands', 'usb_stuck_restarts', 'adc_retimes'),
    'MOTION_STATUS': ('max_gap_us', 'gaps', 'max_poll_us', 'gate_misses', 'late_polls', 'missed_polls'),
    'IMU_FIFO_STATUS': ('errors', 'skipped_frames', 'anchors', 'max_bytes', 'length_errors', 'data_errors', 'parse_errors',
                        'oversize', 'overflows', 'stalls'),
    'HISTORY_STATUS': ('save_errors', 'max_save_us'),
    'SOUND_STATUS': ('max_slice_us', 'max_begin_us', 'max_end_us', 'lock_misses', 'codec_failures'),
    # mic_listener.h keeps these over every session (only the interval pair resets, at each status).
    'MIC_STATUS': ('samples', 'late_chunks', 'record_misses', 'restarts', 'starts', 'stop_max_ms', 'gate_max_us',
                   'heap_low', 'behind_max_ms', 'overruns', 'late_starts', 'lost_steps', 'reading_us_max'),
    'MOTION_GAP': (),
}
# {scenario: {figure: how the scenario guards it}}: deliberate since-boot reads with no reboot first.
SINCE_BOOT_OK = {}


# --------------------------------------------------------------------------- 1
# Internal DMA-capable heap a unit keeps after init, for 0.19's loaded effects
# (their placed code) and 0.20's music on top of today's speaker ring.
DMA_FLOOR_BYTES = 32 * 1024


def normal_pulls(rig, rpms=(3000, 4500, 6000, 7500, 9000, 10500, 12000)):
    """Normal pulls 3k-12k RPM with moderate tilt: valid RPM and tilt replay. First,
    the internal DMA-capable heap after init: the ADC, the speaker's I2S ring and
    USB allocate from it, and a build once boot-looped when the ADC found none."""
    settle(rig)
    heap = rig.dev.status().get('HEAP_STATUS', {})
    dma_free = int(number(heap.get('dma_free'), 0))
    rig.check(f'internal DMA-capable heap after init at least {DMA_FLOOR_BYTES // 1024} KB', dma_free >= DMA_FLOOR_BYTES,
              f"dma_free={heap.get('dma_free')} dma_largest={heap.get('dma_largest')} internal_free={heap.get('internal_free')}")
    rig.note(f"heap after init: dma_free={heap.get('dma_free')} dma_largest={heap.get('dma_largest')} dma_min_free={heap.get('dma_min_free')} "
             f"internal_free={heap.get('internal_free')} internal_largest={heap.get('internal_largest')}")
    for i, rpm in enumerate(rpms):
        optical = signals.standard_pull(rpm)
        motion = signals.launch_motion(tilt_rate_dps=250 + 30 * i, pull_g=3 + i * 0.4, seed=10 + i)
        r = rig.pull(optical, motion)
        rig.check_pull(r, tolerance=0.03, saturated=False)
        if i == 2:
            rig.screenshot('normal_recap')
        time.sleep(1.5)
    r = rig.pull(signals.lead_turn_pull(1600, 2733), signals.launch_motion(seed=19))
    rig.check_pull(r, tolerance=0.03, saturated=False)
    rig.screenshot('lead_turn_recap')
    time.sleep(1.5)
    drain_history(rig)


# --------------------------------------------------------------------------- 2
def hard_pulls(rig):
    """8-13 g stops and gyro saturation: valid or Tilt approx., never out of range."""
    settle(rig)
    cases = [
        ('8 g stop, 1500 dps', dict(tilt_rate_dps=1500, pull_g=6, stop_g=8)),
        ('10 g stop, 1900 dps', dict(tilt_rate_dps=1900, pull_g=7, stop_g=10)),
        ('13 g stop, 2200 dps (gyro saturates)', dict(tilt_rate_dps=2200, pull_g=8, stop_g=13)),
        ('13 g stop, 3000 dps (gyro saturates)', dict(tilt_rate_dps=3000, pull_g=9, stop_g=13)),
        ('21 g stop (accel saturates)', dict(tilt_rate_dps=1200, pull_g=8, stop_g=21)),
        ('24 g stop, 3500 dps (both saturate)', dict(tilt_rate_dps=3500, pull_g=10, stop_g=24)),
    ]
    for i, (label, kw) in enumerate(cases):
        rpm = 7000 + 900 * i
        optical = signals.standard_pull(rpm, label=f'{label} @ {rpm}')
        motion = signals.launch_motion(seed=30 + i, **kw)
        r = rig.pull(optical, motion)
        rig.check_pull(r, saturated=motion.expect_saturated)
        if motion.expect_saturated and i == 2:
            rig.screenshot('hard_pull_tilt_approx')
        time.sleep(1.5)
    drain_history(rig)


# --------------------------------------------------------------------------- 3
def weak_noisy_optical(rig):
    """Weak, noisy, clipped and interrupted marks: RPM whenever the floor allows, no false pulls."""
    settle(rig)
    d = rig.dev
    before = rig.counters()
    launches = counter(before, 'RPM_STATUS', 'launches')
    cpu_before = task_run_us(rig)
    # Marks above the 80-count floor with heavy noise: still measured.
    for depth, noise in ((150, 10), (110, 14), (400, 40)):
        r = rig.pull(signals.standard_pull(6000, depth=depth, noise=noise, label=f'depth {depth} noise {noise}'))
        rig.check(f'depth {depth} noise {noise}: rpm reported', r.valid and abs(r.rpm - 6000) / 6000 < 0.05,
                  f'valid={int(r.valid)} rpm={r.rpm:.0f}')
        time.sleep(1.5)
    cpu_after = task_run_us(rig)
    rig.note(f"optical task during noisy pulls and rearm: {cpu_after.get('optical', 0) - cpu_before.get('optical', 0)} us")
    # Below the floor: no launch, no crash.
    r = rig.pull(signals.standard_pull(6000, depth=40, noise=4, label='depth 40 (below floor)'), expect_launch=False)
    rig.check('below-floor marks: no launch', not r.valid, f'launch={r.launch}')
    time.sleep(1)
    # Pure noise bursts: never a phantom pull.
    pull = signals.OpticalPull([(0, 0, 0, 60), (1500, 0, 0, 60)], label='noise burst 60 counts')
    r = rig.pull(pull, expect_launch=False, timeout=3)
    rig.check('noise-only burst: no phantom pull', r.launch is None or not r.valid, f'launch={r.launch}')
    # Dropouts inside the pull: RPM still reported (honest end if the gap is long).
    for gaps in ([(250, 20)], [(200, 15), (450, 15)], [(300, 120)]):
        r = rig.pull(signals.dropout_pull(8000, gaps))
        rig.check(f'{r.label}: rpm reported', r.valid, f"rpm={r.rpm:.0f} end={(r.launch or {}).get('end')}")
        if r.valid:
            rig.check(f'{r.label}: rpm plausible', abs(r.rpm - 8000) / 8000 < 0.05, f'{r.rpm:.0f}', severity='warn')
        time.sleep(1.5)
    # The dark part of each turn clipped at the ADC's top, as on a shaft that
    # returns little light: before 1.0.0 the noise on the marks was then read
    # as marks of its own (+3.8% here, and pulls lost on uneven ones).
    d.hil('idle 4215 3')
    time.sleep(1.5)
    for rpm, noise in ((4000, 8), (6000, 12)):
        r = rig.pull(signals.standard_pull(rpm, depth=700, noise=noise, baseline=4215, label=f'{rpm} rpm, dark part clipped'))
        rig.check_pull(r, tolerance=0.01, motion=False)
        time.sleep(1.5)
    # The light level moving as a mark arrives: one late edge must not set the
    # peak (7,300 to 7,400 before 1.0.0). The same clip in the host's replay
    # reads 5,565. A hard pull has its peak in the turns that start the
    # launch: 6,709 before the fix round of 1.0.0, 5,588 on the host now.
    for clip, label in ((signals.light_shift_clip(), 'light level moves mid-pull'),
                        (signals.light_shift_clip(at_ms=42, hard=True), 'light level moves as the pull starts')):
        d.hil('idle 650 5')
        d.upload_optical(clip)
        d.hil('opt buf')
        d.hil('imu const')
        time.sleep(1.5)
        shifted = signals.OpticalPull([(0, 0, 0, 0), (len(clip) * 1000 / signals.SAMPLE_HZ, 0, 0, 0)], expected_rpm=5580, label=label)
        r = rig.pull(shifted, program=False)
        rig.check_pull(r, tolerance=0.02, motion=False)
        # Whichever method the unit is set to: the 3-turn average read 6,021 and
        # 5,887 on the first rig run, which no host test had asked for.
        both = {k: float((r.metrics or {}).get(k, 0)) for k in ('three_turn_peak_rpm', 'single_turn_peak_rpm')}
        rig.check(f'{label}: both RPM methods within 2%', all(abs(v - 5580) <= 0.02 * 5580 for v in both.values()), str(both))
        time.sleep(1.5)
    # Low rail for >1 s: CHECK SENSOR, then recovery and a good pull.
    start = d.mark()
    d.hil('idle 2 0')
    time.sleep(2.0)
    fault = d.wait(lambda l: l.text.startswith('RPM_STATE state=CHECK SENSOR'), 1, since=start)
    rig.check('low rail reports CHECK SENSOR', fault is not None)
    d.hil('idle 1800 3')
    time.sleep(2.5)
    r = rig.pull(signals.standard_pull(7000, label='after sensor fault'))
    rig.check_pull(r, motion=False)
    after = rig.counters()
    rig.note(f"launches {launches} -> {counter(after, 'RPM_STATUS', 'launches')}")
    drain_history(rig)


# --------------------------------------------------------------------------- 4
def back_to_back(rig, gaps_s=(1, 1.5, 2, 3, 5, 8, 12, 15)):
    """Pulls 1-15 s apart (end to start); the 10 s coalesced history save lands between them."""
    settle(rig)
    d = rig.dev
    added, missed = 0, []
    for i, gap in enumerate(gaps_s):
        rpm = 5000 + 700 * i
        r = rig.pull(signals.standard_pull(rpm, label=f'gap {gap}s @ {rpm}'),
                     signals.launch_motion(tilt_rate_dps=400, pull_g=4, seed=50 + i))
        if r.added:
            added += 1
        else:
            missed.append(gap)
        sev = 'fail' if gap >= 2 else 'warn'
        rig.check(f'gap {gap}s: rpm reported and recorded', r.valid and r.added is not None,
                  f"rpm={r.rpm:.0f} end={(r.launch or {}).get('end')}", severity=sev)
        if r.motion:
            rig.check(f'gap {gap}s: tilt replay', r.motion.get('quality') == 'valid',
                      f"quality={r.motion.get('quality')} issue={r.issue}", severity='warn')
        time.sleep(gap)
    rig.note(f'recorded {added}/{len(gaps_s)}; missed gaps {missed}')
    saves = [l.text for l in d.since(rig.scenario['start_line'], 'HISTORY_SAVE')]
    rig.note(f'history saves during scenario: {saves}')
    rig.check('every history save succeeded', all(' ok=1' in s for s in saves))
    drain_history(rig)


def armed_pull(rig, optical, key, delay_ms, slow_ms, motion=None, then=None):
    """Start `optical` from inside the next NVS write of `key`, slowed by slow_ms.

    The loop task that would read a USB !pull is busy writing, so the device
    starts the pull itself (!arm). delay_ms is relative to the write's start.
    """
    d = rig.dev
    signals.program_optical(d, optical)
    if motion:
        signals.program_imu(d, motion)
    else:
        d.hil('imu const')
    d.hil(f'nvs slow {slow_ms} 1 {key}')
    start = d.mark()
    d.hil(f'arm {key} {delay_ms}')
    if then:
        d.hil(then)
    trigger = d.wait(lambda l: l.text.startswith('HIL_PULL') and 'trigger=nvs' in l.text, 40, since=start)
    if not trigger:
        return None, None
    return collect(rig, optical, trigger.index, motion), trigger


def pull_during_history_save(rig, delays_ms=(-150, 0, 100, 250, 380, 600)):
    """A pull that starts inside the coalesced history save (10 s after a pull).

    The history write is slowed to 400 ms; the pull starts from inside it. Its
    first revolutions are lost to the stopped ADC, but an RPM must still be
    reported and recorded, and the save must succeed.
    """
    settle(rig)
    d = rig.dev
    for i, delay in enumerate(delays_ms):
        first = rig.pull(signals.standard_pull(6000, label=f'priming pull {i}'))
        rig.check(f'priming pull {i}: recorded', first.added is not None)
        optical = signals.standard_pull(9000, label=f'pull {delay:+d} ms into a 400 ms history write')
        r, trigger = armed_pull(rig, optical, 'history', delay, 400, signals.launch_motion(seed=60 + i))
        if r is None:
            rig.check(f'history save started (delay {delay})', False)
            continue
        save = d.wait('HISTORY_SAVE', 5, since=trigger.index)
        rig.check(f'save with pull {delay:+d} ms: HISTORY_SAVE ok', save is not None and ' ok=1' in save.text,
                  save.text if save else 'none')
        rig.check(f'{optical.label}: rpm reported', r.valid, f"rpm={r.rpm:.0f} end={(r.launch or {}).get('end')}")
        rig.check(f'{optical.label}: recorded', r.added is not None)
        if r.valid:
            rig.check(f'{optical.label}: rpm within 3%', abs(r.rpm - 9000) / 9000 <= 0.03, f'{r.rpm:.0f}', severity='warn')
        q = (r.motion or {}).get('quality')
        rig.check(f'{optical.label}: motion honest', q in ('valid', 'Motion incomplete'), f'quality={q} issue={r.issue}', severity='warn')
        drain_history(rig)
    d.hil('nvs clear')


def pull_during_long_save(rig, delays_ms=(-150, 0, 300, 700, 1200)):
    """A history save forced to take 1.5 s (`nvs slow` on the history write)
    with a pull starting before and inside it. 0.18 saves to the history log
    without stopping the ADC, so every pull is reported and recorded in full
    and the save succeeds, however long it takes."""
    settle(rig)
    d = rig.dev
    stalls = counter(d.status(), 'PERF', 'adc_stalls')
    for i, delay in enumerate(delays_ms):
        first = rig.pull(signals.standard_pull(6000, label=f'priming pull {i}'))
        rig.check(f'priming pull {i}: recorded', first.added is not None)
        optical = signals.standard_pull(9000, label=f'pull {delay:+d} ms into a 1.5 s history save')
        r, trigger = armed_pull(rig, optical, 'history', delay, 1500, signals.launch_motion(seed=90 + i))
        if r is None:
            rig.check(f'history save started (delay {delay})', False)
            continue
        save = d.wait('HISTORY_SAVE', 8, since=trigger.index)
        rig.check(f'save with pull {delay:+d} ms: HISTORY_SAVE ok', save is not None and ' ok=1' in save.text, save.text if save else 'none')
        rig.check(f'save with pull {delay:+d} ms: took the forced 1.5 s', save is not None and int(number(save.f.get('duration_us'), 0)) >= 1500000,
                  save.text if save else 'none')
        rig.check(f'{optical.label}: rpm reported', r.valid, f"rpm={r.rpm:.0f} end={(r.launch or {}).get('end')}")
        rig.check(f'{optical.label}: recorded', r.added is not None)
        if r.valid:
            rig.check(f'{optical.label}: rpm within 3%', abs(r.rpm - 9000) / 9000 <= 0.03, f'{r.rpm:.0f}')
        drain_history(rig)
    d.hil('nvs clear')
    status = d.status()
    # adc_stalls counts from boot, and adc_stall (after this in all) adds one on purpose.
    rig.check('no ADC stall or overflow', counter(status, 'PERF', 'adc_stalls') == stalls,
              f'adc_stalls {stalls} -> {status.get("PERF", {}).get("adc_stalls")}: {status.get("PERF", {})}')


def adc_stall(rig):
    """No frames reach the acquisition owner for 300 ms (`!adcstall`), as from
    a DMA that stopped with its interrupt held off past the ring: reads find
    nothing and nothing reports an overflow. The silence watchdog must
    restart it within 250 ms and count it (PERF adc_stalls), the detector come
    back to READY, and the next pull read correctly."""
    settle(rig)
    d = rig.dev
    before = counter(d.status(), 'PERF', 'adc_stalls')
    line = d.hil('adcstall 300', expect='HIL_OK adcstall')
    rig.check('frames stopped for 300 ms', line is not None, line.text if line else 'none')
    time.sleep(1.5)
    after = counter(d.status(), 'PERF', 'adc_stalls')
    rig.check('the stall is counted (adc_stalls)', after == before + 1, f'{before} -> {after}')
    rig.check('sampling again: READY', rig.wait_ready(10) is not None)
    # The restart configures the ADC while DFS may hold the CPU at 40 MHz and
    # starts it at 80: every start re-times it (adc_clock.h), so the rate is
    # still 50 kS/s, never 100.
    time.sleep(1.0)
    status = d.status()
    sps = number(status.get('STATUS', {}).get('delivered_sps'), 0)
    rig.check('sampling at 50 kS/s after the restart', abs(sps - 50000) <= 500, f'delivered_sps={sps:.0f}')
    rig.note(f"adc_retimes={status.get('PERF', {}).get('adc_retimes')} (starts whose timing had to be corrected)")
    r = rig.pull(signals.standard_pull(9000, label='pull after the stall'), signals.launch_motion(seed=77))
    rig.check_pull(r, tolerance=0.03, saturated=False)
    drain_history(rig)


def pull_during_power_log_save(rig, delays_ms=(-100, 0, 150, 280, 450)):
    """A pull starting inside, or just after, the 5-minute power-log checkpoint write (300 ms)."""
    settle(rig)
    d = rig.dev
    for delay in delays_ms:
        drain_history(rig)
        time.sleep(11)  # practiceIdle: 10 s quiet since the last accepted pull
        optical = signals.standard_pull(8000, label=f'pull {delay:+d} ms into a 300 ms power-log write')
        r, trigger = armed_pull(rig, optical, 'log', delay, 300, signals.launch_motion(seed=65), then='powerlog')
        rig.check(f'power-log write ran (delay {delay})', trigger is not None)
        if r is None:
            continue
        rig.check(f'{optical.label}: rpm reported', r.valid, f"rpm={r.rpm:.0f} end={(r.launch or {}).get('end')}")
        rig.check(f'{optical.label}: recorded', r.added is not None)
        if r.valid:
            rig.check(f'{optical.label}: rpm within 3%', abs(r.rpm - 8000) / 8000 <= 0.03, f'{r.rpm:.0f}', severity='warn')
        notice = [l.text for l in d.since(trigger.index, 'POWER_LOG_NOTICE')]
        rig.check(f'{optical.label}: power log saved', not notice, str(notice))
    d.hil('nvs clear')


SHAKE_ROW, SLEEP_ROW = 10, 0  # Controls::Setting::ShakeWake and Sleep (0.20.2)
# Controls::Setting::MinRpm (0.21.0): its value is rpm / 500. The scenarios
# assume 1,000 rpm, the detector's own floor (preflight); min_rpm checks the
# default, 3,000 from 0.21.1 (4,000 in 0.21.0).
MIN_RPM_ROW, MIN_RPM_OFF, MIN_RPM_DEFAULT = 15, 2, 6
MIN_RPM_DEFAULT_TEXT = str(MIN_RPM_DEFAULT * 500)


def preflight(rig):
    """Before the first scenario, put back what a stopped run or the owner's
    own settings leave on the unit: the HIL fault modes (`!reset`), nvs_tight's
    filler (a 0.20.8 gate run stopped inside nvs_tight left 45 entries, and the
    next HIL all's themes failed 21 checks on nvs_space) and Mounting Top, which
    the scenarios assume (the owner's unit is set to Sidecar, and the 0.20.8
    gate's first HIL all failed 54 wear_check checks on it). Bluetooth On, which
    the owner's unit may have from 0.20.9, is turned Off first, with the restart
    that applies it: the scenarios assume it Off and turn it on themselves.
    Min RPM goes to 1,000 rpm, the detector's own floor (0.21.0): its 3,000 rpm
    default (4,000 in 0.21.0) would keep back the slower pulls many scenarios measure (min_rpm
    checks the default). Returns what it found, for run.json."""
    d = rig.dev
    bluetooth = d.status().get('BLE_STATUS', {}).get('started')
    if bluetooth not in (None, '0'):
        start = d.mark()
        line = d.hil(f'set {BLUETOOTH_ROW} 0', expect='HIL_SET', timeout=8)
        if line is None or line.f.get('error') != '0':
            raise RuntimeError(f'preflight: Bluetooth Off refused: {line.text if line else "no HIL_SET"}')
        if d.wait('HIL_BOOT', 15, since=start) is None:
            d.reopen()  # a reset can leave the USB link silent
        time.sleep(1.5)
        rig.boot_id = rig.hil_boot().get('boot_id')
        if d.status().get('BLE_STATUS', {}).get('started') != '0':
            raise RuntimeError('preflight: Bluetooth is still on after its restart')
    reset = d.hil('reset', expect='HIL_OK reset')
    before = d.status().get('NVS_STATUS', {}).get('used_entries')
    fill = d.hil('nvsfill 0', expect='HIL_OK nvsfill', timeout=8)
    status = d.status()
    mounting = status.get('MOUNT_STATUS', {}).get('selected')
    if mounting != 'Top':
        line = d.hil(f'set {MOUNT_ROW} 0', expect='HIL_SET', timeout=8)
        if line is None or line.f.get('error') != '0':
            raise RuntimeError(f'preflight: Mounting Top refused: {line.text if line else "no HIL_SET"}')
        d.hil('home')
    min_rpm = status.get('RPM_STATUS', {}).get('min_rpm')
    if min_rpm != '1000':
        line = d.hil(f'set {MIN_RPM_ROW} {MIN_RPM_OFF}', expect='HIL_SET', timeout=8)
        if line is None or line.f.get('error') != '0':
            raise RuntimeError(f'preflight: Min RPM 1000 refused: {line.text if line else "no HIL_SET"}')
        d.hil('home')
    after = status.get('NVS_STATUS', {}).get('used_entries')
    if reset is None or fill is None or fill.f.get('keys') != '0':
        raise RuntimeError(f'preflight: reset {reset.text if reset else None}, filler {fill.text if fill else None}')
    found = {'mounting_was': mounting, 'nvs_used_before': before, 'nvs_used_after_filler': after}
    if min_rpm != '1000':
        found['min_rpm_was'] = min_rpm
    if bluetooth not in (None, '0'):
        found['bluetooth_was'] = 'On'
    return found


def standby_dry_run(rig, wait_s, request=False, timeout=20):
    """The inactivity sleep with !sleepdry 1: its whole path up to PM1's power-off
    and deep sleep, then back. Waits `wait_s` of idle for the timeout (or asks at
    once with `S`); returns the lines from POWER_OFF to its POWER_OFF_DEFERRED."""
    d = rig.dev
    start = d.mark()
    if request:
        d.write('S\n')
    end = d.wait(lambda l: l.text.startswith('POWER_OFF_DEFERRED reason='), wait_s + timeout, since=start)
    return [l for l in d.since(start, '') if end is None or l.index <= end.index], end


def standby(rig):
    """Sleep after's 1-minute default and Shake to wake (0.20.2), with the
    inactivity sleep's dry run (!sleepdry 1): the rig's USB host is attached and
    a real sleep there needs the side key to recover, so the path runs to the
    point where PM1 would power off, reports the wake state it set up, and
    restores. A real wake (shake, side key) is the owner's battery hand test.

    1. A pull, then 60 s of idle at the 1-minute default: the pull's history is
       saved before the sleep, and none is lost.
    2. Shake to wake On: the IMU's motion wake is armed (PM1 wake GPIO4, the
       IMU supply held), SHAKE_SLEEP wake=imu_motion.
    3. Shake to wake Off: nothing is armed (no SHAKE_WAKE_ARM, PM1 wake and
       hold clear), SHAKE_SLEEP wake=side_key mode=power_off; POWER_STATUS
       reports it, and a pull afterwards is measured as ever.
    Leaves Shake to wake On, Sleep after 1 min and no dry run.
    """
    settle(rig)
    d = rig.dev
    for row, value in ((SLEEP_ROW, 1), (SHAKE_ROW, 1)):
        line = d.hil(f'set {row} {value}', expect='HIL_SET', timeout=6)
        rig.check(f'set row {row} to {value}', line is not None and line.f.get('error') == '0', line.text if line else 'none')
    d.hil('home')
    d.hil('sleepdry 1', expect='HIL_OK sleepdry')
    d.hil('sleepok 1', expect='HIL_OK sleepok')
    try:
        power = d.status().get('POWER_STATUS', {})
        rig.check('POWER_STATUS: 1-minute default sleep, Shake to wake On',
                  power.get('auto_off_s') == '60' and power.get('shake_wake') == '1' and power.get('wake') == 'shake', str(power))
        # 1. A pull, then a minute of idle: saved before the sleep, nothing lost.
        before = int(number(d.status().get('HISTORY_STATUS', {}).get('generation'), -1))
        r = rig.pull(signals.standard_pull(9000), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=81))
        rig.check_pull(r, tolerance=0.03)
        lines, end = standby_dry_run(rig, 60 + 5)
        off = next((l for l in lines if l.text.startswith('POWER_OFF reason=inactivity')), None)
        saves = [l for l in lines if l.text.startswith('HISTORY_SAVE ')]
        rig.check('60 s idle: the inactivity sleep ran (dry run)', off is not None and end is not None, end.text if end else 'no POWER_OFF_DEFERRED')
        rig.check('60 s idle: the pull is saved before the sleep',
                  off is not None and ' saved=1' in off.text and all(' ok=1 ' in l.text for l in saves) and
                  any(l.index < off.index and int(number(l.f.get('generation'), -1)) >= before + 1 for l in saves),
                  [l.text for l in saves] + [off.text if off else 'no POWER_OFF'])
        after = d.status().get('HISTORY_STATUS', {})
        rig.check('60 s idle: no pull lost (one more generation, nothing pending)',
                  r is not None and r.added is not None and int(number(after.get('generation'), -2)) >= before + 1 and after.get('pending') == '0',
                  f"generation {before} -> {after.get('generation')}, pending {after.get('pending')}")
        # 2. Shake to wake On: armed.
        armed = next((l for l in lines if l.text.startswith('SHAKE_WAKE_ARM ')), None)
        dry = next((l for l in lines if l.text.startswith('SLEEP_DRY_RUN ')), None)
        sleep = next((l for l in lines if l.text.startswith('SHAKE_SLEEP ')), None)
        rig.check('Shake to wake On: the IMU motion wake is armed', armed is not None and armed.f.get('ok') == '1' and
                  dry is not None and dry.f.get('imu_wake_armed') == '1' and dry.f.get('arm_imu') == '1',
                  f"{armed.text if armed else 'no SHAKE_WAKE_ARM'} | {dry.text if dry else 'no SLEEP_DRY_RUN'}")
        rig.check('Shake to wake On: SHAKE_SLEEP wake=imu_motion', sleep is not None and sleep.f.get('wake') == 'imu_motion', sleep.text if sleep else 'none')
        rig.check('Shake to wake On: the green LED is off and the speaker powered down for standby (0.20.6)',
                  dry is not None and dry.f.get('led') == '0' and dry.f.get('speaker_powered') == '0', dry.text if dry else 'no SLEEP_DRY_RUN')
        rig.check('Shake to wake On: restored after the dry run', end is not None and end.f.get('restored') == '1', end.text if end else 'none')
        # 3. Shake to wake Off: nothing armed, the side key's power-off state.
        line = d.hil(f'set {SHAKE_ROW} 0', expect='HIL_SET', timeout=6)
        rig.check('Shake to wake set Off', line is not None and line.f.get('error') == '0', line.text if line else 'none')
        d.hil('home')
        power = d.status().get('POWER_STATUS', {})
        rig.check('POWER_STATUS reports Shake to wake Off', power.get('shake_wake') == '0' and power.get('wake') == 'side_key' and power.get('sleep') == 'power_off', str(power))
        lines, end = standby_dry_run(rig, 0, request=True)
        armed = [l for l in lines if l.text.startswith('SHAKE_WAKE_ARM ')]
        dry = next((l for l in lines if l.text.startswith('SLEEP_DRY_RUN ')), None)
        sleep = next((l for l in lines if l.text.startswith('SHAKE_SLEEP ')), None)
        wake = int(dry.f.get('pm1_wake', '0xff'), 16) if dry else 0xff
        hold = int(dry.f.get('pm1_hold', '0xff'), 16) if dry else 0xff
        rig.check('Shake to wake Off: the IMU is not armed (no SHAKE_WAKE_ARM, PM1 wake and hold clear)',
                  not armed and dry is not None and dry.f.get('ok') == '1' and dry.f.get('arm_imu') == '0' and not (wake & 0x18) and not (hold & 0x60),
                  f"{[l.text for l in armed]} | {dry.text if dry else 'no SLEEP_DRY_RUN'}")
        rig.check('Shake to wake Off: SHAKE_SLEEP wake=side_key mode=power_off',
                  sleep is not None and sleep.f.get('wake') == 'side_key' and sleep.f.get('mode') == 'power_off', sleep.text if sleep else 'none')
        rig.check('Shake to wake Off: restored after the dry run', end is not None and end.f.get('restored') == '1', end.text if end else 'none')
        time.sleep(2)
        r = rig.pull(signals.standard_pull(9000), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=82))
        rig.check_pull(r, tolerance=0.03)
    finally:
        d.hil('sleepok 0', expect='HIL_OK sleepok')
        d.hil('sleepdry 0', expect='HIL_OK sleepdry')
        d.hil(f'set {SHAKE_ROW} 1', expect='HIL_SET', timeout=6)
        d.hil('home')


MOTION_LIMIT_S = 300  # InactivityTimer::MOTION_LIMIT_MS (0.20.6)
UNUSED_SHAKE_S = 15   # InactivityTimer::UNUSED_SHAKE_MS (30 through 0.20.9)
UNUSED_SHAKE_LIMIT_S = 60  # InactivityTimer::UNUSED_SHAKE_LIMIT_MS (120 through 0.20.9)
UNUSED_WAKES_LIMIT = 3     # UnusedWakes::LIMIT
MEASURE_LIMIT_S = 30  # OpticalSleepGuard::MEASURE_LIMIT_MS
FORCE_AFTER = 2       # OpticalSleepGuard::FORCE_AFTER
MIC_STOP_LIMIT_S = 30  # MicSession::STOP_LIMIT_MS (0.20.7)
SLEEP_RETRY_S = 60    # autoPowerOff's retry after a deferred sleep
SAVE_REFUSALS = 3     # ShutdownSaveGuard::LIMIT (after 0.20.10)
HOST_RETAIN_S = 10    # UsbHostAwake::HOST_RETAIN_MS (0.22.2)
# sleep_blockers waits for each sleep with every sleep limit divided by this
# (!sleepscale, power_status.h sleepLimit()): seconds, not the real minutes.
# standby keeps the real limits, so one sleep in every gate runs at them.
SLEEP_SCALE = 10
HOST_RECHECK_US = str(4 * 3600 * 1000000)  # StickS3ShakeWake::HOST_RECHECK_US
EMPTY_MV = 3200  # EmptyBattery::OFF_MV (low_battery.h)


class sleep_scale:
    """`with sleep_scale(rig):` every sleep limit divided by SLEEP_SCALE inside the
    block, the real ones again after it (also on an error)."""

    def __init__(self, rig, scale=SLEEP_SCALE):
        self.rig, self.scale = rig, scale

    def __enter__(self):
        line = self.rig.dev.hil(f'sleepscale {self.scale}', expect='HIL_OK sleepscale')
        self.rig.check(f'sleep limits divided by {self.scale}', line is not None and line.text.endswith(f' {self.scale}'),
                       line.text if line else 'no HIL_OK sleepscale')
        return self.scale

    def __exit__(self, *exc):
        self.rig.dev.hil('sleepscale 1', expect='HIL_OK sleepscale')
        return False


def mic_stop_wait(lines, asked):
    """Seconds from `asked`, the host's time as it sent the sleep request, to
    the sleep's POWER_OFF. The device asks the mic to stop only after the
    request and holds the sleep MIC_STOP_LIMIT_S from that, so the wait is at
    least the limit however late a line is read. Timed from the host's read of
    MIC_STATE stopping it was not: in the 0.20.8 gate that line arrived 1.3 s
    late, with the unit's 2 s status print, and a sleep 30.0 s after the
    request measured 28.7 s."""
    off = next((l for l in lines if l.text.startswith('POWER_OFF reason=inactivity')), None)
    return off.t - asked if off else None


def sleep_blockers(rig):
    """Ways a unit could stay awake until its battery was flat, each through
    the inactivity sleep's dry run (!sleepdry 1: the rig's host is attached) at
    Sleep after's 1-minute default. The first three were fixed in 0.20.6.

    1. Movement after use. A pull, then the IMU reports jostling (20 dps and
       0.03 g of noise, a unit in a pocket or bag; the movement threshold is
       2 dps). Movement keeps a used unit awake at most 5 minutes after its
       last button, pull or command: the sleep runs 4-6 minutes after the pull.
    2. A failed NVS history copy. With the history log holding the pull, NVS
       refusing the shutdown copy (!nvs fail, as when NVS is full) no longer
       defers the sleep every minute: it runs, with POWER_OFF_NOTICE.
    3. Optical marks that never end. A steady 7,200 RPM signal (a light
       flickering into the sensor, a fan) holds the detector in Launch: after
       30 s it no longer counts as a pull being measured, and after two sleeps
       refused a minute apart the next one stops sampling anyway.
    4. A mic stop that never ends (0.20.7, Analysis since 0.21.0). Sleep leaves the page and
       waits for the mic, which holds the codec, to stop; with its task held
       before it takes the mic down (!micstall, as one stuck in a spin or in
       M5.Mic's end() would be), the sleep runs 30 s after the stop was asked,
       with POWER_OFF_NOTICE mic_stop_timeout, and the mic stops once the task
       goes on.
    5. A carried unit. A shake wake nobody uses (`!shakewake`: the rig cannot
       be shaken) sleeps 15 s after the wake when still and 60 s after it while
       it keeps moving (30 s and 2 minutes through 0.20.9). Each is counted;
       the third in a row sleeps for the side key alone (no IMU wake armed),
       and a sleep after use arms the shake wake again and clears the count.
    7. A computer gone while PM1 still reads 5VIN (0.22.2). Unplugged from a
       computer, a production 0.22.1 unit read PM1 5VIN present for all 92 s
       it ran on battery, and the remembered host held its sleep off until the
       cable came back. `!hostgone 1` makes the USB policy see the rig's SOF
       stop while PM1 reads the rig's real 5VIN: the host is released
       HOST_RETAIN_S after its last SOF (reason host_retain_expired), the
       sleep runs a full Sleep after later and its standby still takes the
       computer's slow re-check (4 hours, 1.0.0); `!hostgone 0` brings the host back.
       Runs between cases 5 and 6, with the dry run judging the USB host.
    8. An empty battery (1.0.0). `!batt` puts a voltage in place of PM1's: at
       EMPTY_MV or less for three readings the notice shows, and one reading
       later the unit switches itself off (a dry run here, always). Through
       0.22.2 it ran on until the rail gave way. Runs after case 7.
    6. A save no store takes. With the history log closed (`!logclose`, as
       after a newer layout or a flash failure) NVS is the only store; with it
       refusing the pull (!nvs fail) every sleep deferred, every minute, until
       flat, through 0.20.10. Now the sleep is refused SAVE_REFUSALS - 1 times
       a minute apart and then goes ahead unsaved (POWER_OFF_NOTICE
       history_unsaved, POWER_OFF saved=0). The rig keeps the pull: NVS takes
       it once it stops refusing, and a reboot opens the log again.
    Then a pull is measured as ever. Leaves Shake to wake On, Sleep after 1 min,
    no unused wakes counted and no dry run.

    Cases 1, 3, 5 and 6 wait for their sleeps with every sleep limit divided by
    SLEEP_SCALE (`!sleepscale`): 30 s for the 5-minute movement limit, 3 s
    for the 30 s measured-pull limit and 6 s between refused sleeps, about a
    minute and a half in all instead of nine. Case 4 waits the real 30 s:
    MicSession::STOP_LIMIT_MS is not a sleepLimit().
    """
    settle(rig)
    d = rig.dev
    for row, value in ((SLEEP_ROW, 1), (SHAKE_ROW, 1)):
        line = d.hil(f'set {row} {value}', expect='HIL_SET', timeout=6)
        rig.check(f'set row {row} to {value}', line is not None and line.f.get('error') == '0', line.text if line else 'none')
    d.hil('home')
    d.hil('sleepdry 1', expect='HIL_OK sleepdry')
    d.hil('sleepok 1', expect='HIL_OK sleepok')
    still = 'const {:.4f} {:.4f} {:.4f} 0 0 0 0.004 0.08'.format(*GRAVITY)
    try:
        # 1. Movement after use. HIL commands and `p` never count as use.
        r = rig.pull(signals.standard_pull(9000), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=83))
        rig.check_pull(r, tolerance=0.03)
        pulled = time.monotonic()
        d.hil('const {:.4f} {:.4f} {:.4f} 0 0 0 0.03 20'.format(*GRAVITY))
        d.hil('imu const')
        time.sleep(3)
        activity = d.status().get('MOTION_ACTIVITY', {})
        rig.check('the injected jostling counts as movement', activity.get('moving') == '1', str(activity))
        # Scaled once the unit moves: the 6 s timeout alone would have run out first.
        with sleep_scale(rig) as scale:
            limit, timeout = MOTION_LIMIT_S / scale, 60 / scale
            lines, end = standby_dry_run(rig, limit + timeout - (time.monotonic() - pulled), timeout=30)
        off = next((l for l in lines if l.text.startswith('POWER_OFF reason=inactivity')), None)
        after = (off.t if off else time.monotonic()) - pulled
        rig.note(f'moving after a pull: sleep {"ran" if off else "never ran"} {after:.0f} s after the pull '
                 f'(limits / {scale}: {limit:.0f} s for movement, {timeout:.0f} s Sleep after)')
        rig.check(f'moving: still awake past the {timeout:.0f} s timeout (movement extends it)', off is None or after >= 0.8 * limit, f'{after:.1f} s')
        rig.check(f'moving: the sleep runs within the {limit:.0f} s movement limit of the last use',
                  off is not None and end is not None and after <= limit + 5, f'{after:.1f} s, {end.text if end else "no sleep"}')
        d.hil(still)
        # 2. NVS refuses the history copy once the log holds the pull.
        time.sleep(2)
        r = rig.pull(signals.standard_pull(8000), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=84))
        rig.check_pull(r, tolerance=0.03)
        rig.check('the history log holds the pull', drain_history(rig))
        d.hil('nvs fail 1000 history', expect='HIL_OK nvs')
        lines, end = standby_dry_run(rig, 0, request=True, timeout=30)
        d.hil('nvs clear', expect='HIL_OK nvs')
        off = next((l for l in lines if l.text.startswith('POWER_OFF reason=inactivity')), None)
        deferred = [l.text for l in lines if l.text.startswith('POWER_OFF_DEFERRED ') and 'sleep_dry_run' not in l.text]
        notice = next((l for l in lines if l.text.startswith('POWER_OFF_NOTICE ')), None)
        rig.check('NVS copy refused: the sleep still runs (the log holds the pull)',
                  off is not None and end is not None and not deferred, deferred or (end.text if end else 'no sleep'))
        rig.check('NVS copy refused: POWER_OFF_NOTICE names it', notice is not None and 'history' in notice.text, notice.text if notice else 'none')
        rig.check('NVS copy refused: nothing pending afterwards', d.status().get('HISTORY_STATUS', {}).get('pending') == '0')
        # 3. Marks that never stop.
        steady = signals.OpticalPull([(0, 7200, 1000, 4), (600000, 7200, 1000, 4)], expected_rpm=7200, label='steady 7200 rpm marks')
        signals.program_optical(d, steady)
        d.hil('pull 60', expect='HIL_PULL')
        started = time.monotonic()
        # Scaled once the marks hold the detector: before them the 6 s timeout
        # since the last dry run could run out and sleep without a refusal.
        with sleep_scale(rig) as scale:
            time.sleep(1)
            rig.note(f"steady marks: detector {d.status().get('RPM_STATUS', {}).get('state')}")
            wait = (MEASURE_LIMIT_S + SLEEP_RETRY_S * (FORCE_AFTER + 1)) / scale
            lines, end = standby_dry_run(rig, wait - (time.monotonic() - started), timeout=20)
        off = next((l for l in lines if l.text.startswith('POWER_OFF reason=inactivity')), None)
        busy = [l for l in lines if l.text.startswith('POWER_OFF_DEFERRED optical_busy')]
        after = (off.t if off else time.monotonic()) - started
        rig.note(f'steady marks: sleep {"ran" if off else "never ran"} {after:.1f} s after they began (limits / {scale}); '
                 f'refusals {[l.text for l in busy]}')
        rig.check('steady marks: the sleep runs anyway', off is not None and end is not None, f'{after:.0f} s')
        rig.check(f'steady marks: refused {FORCE_AFTER} times first, then forced',
                  len(busy) == FORCE_AFTER and off is not None and 'forced=1' in off.text, [l.text for l in busy] + [off.text if off else 'no POWER_OFF'])
        d.hil('gen clear')
        rig.idle_sources()
        d.hil('sleepdry 1', expect='HIL_OK sleepdry')
        d.hil('sleepok 1', expect='HIL_OK sleepok')
        block = rig.wait_ready(25)
        rig.check('READY again after the forced sleep', block is not None)
        # 4. A mic stop that never ends. The HIL image has less internal heap than
        # production: the mic's floor drops by the same amount, as in mic_page.
        d.hil(f'micfloor {heap_floor(rig)}', expect='HIL_OK micfloor')
        rig.check('Analysis opens with the mic', mic_open(rig) is not None)
        d.hil('micstall 1', expect='HIL_OK micstall')
        asked = time.monotonic()
        lines, end = standby_dry_run(rig, MIC_STOP_LIMIT_S, request=True, timeout=30)
        start = d.mark()
        d.hil('micstall 0', expect='HIL_OK micstall')
        stopping = next((l for l in lines if l.text.startswith('MIC_STATE ') and l.f.get('state') == 'stopping'), None)
        notice = next((l for l in lines if l.text.startswith('POWER_OFF_NOTICE mic_stop_timeout')), None)
        off = next((l for l in lines if l.text.startswith('POWER_OFF reason=inactivity')), None)
        after = mic_stop_wait(lines, asked)
        rig.note(f'stuck mic stop: sleep {"ran" if off else "never ran"}' + (f' {after:.1f} s after it was asked' if after is not None else ''))
        rig.check('stuck mic stop: the sleep leaves the page and asks the mic to stop', stopping is not None and (off is None or stopping.index < off.index),
                  ' / '.join(l.text for l in lines[:4]))
        rig.check(f'stuck mic stop: the sleep runs anyway, {MIC_STOP_LIMIT_S} s after it was asked, with its notice',
                  off is not None and end is not None and notice is not None and after is not None and MIC_STOP_LIMIT_S - 1 <= after <= MIC_STOP_LIMIT_S + 5,
                  f'{after} s, {notice.text if notice else "no notice"}, {end.text if end else "no sleep"}')
        rig.check('stuck mic stop: the mic stops once its task goes on', mic_wait(rig, 'off', 5, start) is not None)
        rig.check('stuck mic stop: the sleep left Analysis for Main', ui_state(rig).get('page') == MAIN_PAGE, str(ui_state(rig)))
        d.hil('sleepdry 1', expect='HIL_OK sleepdry')
        d.hil('sleepok 1', expect='HIL_OK sleepok')
        d.hil('home')
        # The dry run restarts sampling and the IMU: its motion warms up again first.
        rig.check('READY again after the stuck stop\'s sleep', rig.wait_ready(25) is not None)
        # 5. A carried unit: shake wakes nobody uses.
        d.hil('unusedwakes 0', expect='HIL_OK unusedwakes')

        def unused_wake(moving):
            # One shake wake nobody uses, to its sleep: (seconds from wake to sleep, the sleep's lines).
            if moving:
                d.hil('const {:.4f} {:.4f} {:.4f} 0 0 0 0.03 20'.format(*GRAVITY))
                d.hil('imu const')
                time.sleep(3)
            with sleep_scale(rig) as scale:
                d.hil('shakewake', expect='HIL_OK shakewake')
                woke = time.monotonic()
                lines, end = standby_dry_run(rig, (UNUSED_SHAKE_LIMIT_S if moving else UNUSED_SHAKE_S) / scale, timeout=25)
            if moving:
                d.hil(still)
            off = next((l for l in lines if l.text.startswith('POWER_OFF reason=inactivity')), None)
            return (off.t - woke if off else None), lines, end, scale

        def wake_state(lines):
            count = next((l for l in lines if l.text.startswith('UNUSED_WAKES ')), None)
            slept = next((l for l in lines if l.text.startswith('SHAKE_SLEEP ')), None)
            dry = next((l for l in lines if l.text.startswith('SLEEP_DRY_RUN ')), None)
            armed = any(l.text.startswith('SHAKE_WAKE_ARM ') for l in lines)
            return count, slept, dry, armed

        after, lines, end, scale = unused_wake(moving=False)
        count, slept, dry, armed = wake_state(lines)
        limit = UNUSED_SHAKE_S / scale
        rig.note(f'unused shake wake, still: sleep {"ran" if after is not None else "never ran"} '
                 f'{after if after is None else round(after, 1)} s after the wake (limit {limit:.1f} s)')
        rig.check(f'unused wake, still: the sleep runs {limit:.1f} s after the wake',
                  after is not None and end is not None and 0.8 * limit <= after <= limit + 4, f'{after} s')
        rig.check('unused wake 1: counted, the shake wake armed',
                  count is not None and count.f.get('count') == '1' and count.f.get('shake_armed') == '1' and armed and
                  slept is not None and slept.f.get('wake') == 'imu_motion' and dry is not None and dry.f.get('imu_wake_armed') == '1',
                  ' / '.join(l.text for l in (count, slept, dry) if l))
        after, lines, end, scale = unused_wake(moving=True)
        count, slept, dry, armed = wake_state(lines)
        limit, quiet = UNUSED_SHAKE_LIMIT_S / scale, UNUSED_SHAKE_S / scale
        rig.note(f'unused shake wake, moving: sleep {"ran" if after is not None else "never ran"} '
                 f'{after if after is None else round(after, 1)} s after the wake (limit {limit:.1f} s)')
        rig.check(f'unused wake, moving: awake past {quiet:.1f} s, asleep within {limit:.1f} s of the wake',
                  after is not None and end is not None and after >= 0.8 * limit and after <= limit + 4, f'{after} s')
        rig.check('unused wake 2: counted, the shake wake armed',
                  count is not None and count.f.get('count') == '2' and count.f.get('shake_armed') == '1' and armed,
                  count.text if count else 'none')
        after, lines, end, scale = unused_wake(moving=False)
        count, slept, dry, armed = wake_state(lines)
        rig.check(f'unused wake {UNUSED_WAKES_LIMIT}: the sleep is for the side key alone',
                  end is not None and count is not None and count.f.get('count') == str(UNUSED_WAKES_LIMIT) and count.f.get('shake_armed') == '0' and
                  not armed and slept is not None and slept.f.get('wake') == 'side_key' and slept.f.get('mode') == 'power_off' and
                  dry is not None and dry.f.get('imu_wake_armed') == '0',
                  ' / '.join(l.text for l in (count, slept, dry) if l) or 'no sleep')
        policy = d.status().get('POWER_POLICY', {})
        rig.check('the count is kept', policy.get('unused_wakes') == str(UNUSED_WAKES_LIMIT), str(policy))
        # Use (the USB S command), then its sleep: armed again, the count cleared.
        lines, end = standby_dry_run(rig, 0, request=True, timeout=30)
        count, slept, dry, armed = wake_state(lines)
        rig.check('a sleep after use arms the shake wake again and clears the count',
                  end is not None and count is not None and count.f.get('count') == '0' and count.f.get('shake_armed') == '1' and armed and
                  slept is not None and slept.f.get('wake') == 'imu_motion' and dry is not None and dry.f.get('imu_wake_armed') == '1',
                  ' / '.join(l.text for l in (count, slept, dry) if l) or 'no sleep')
        healthy = next((l for l in lines if l.text.startswith('SLEEP_DRY_VIN ')), None)
        rig.check('verified host unplug IRQ: the standby re-checks every 4 hours', healthy and healthy.f.get('recheck_us') == HOST_RECHECK_US)
        d.hil('nvs fail 100 idle_wakes', expect='HIL_OK nvs')
        d.hil('sleepfault vin 1', expect='HIL_OK sleepfault')
        for _ in range(2):
            _, lines, end, _ = unused_wake(moving=False)
            count, slept, dry, armed = wake_state(lines)
            rig.check('refused counter leaves a key-only standby', end and count and count.f.get('saved') == '0' and
                      count.f.get('count') == '1' and not armed and dry and dry.f.get('imu_wake_armed') == '0' and
                      slept and slept.f.get('wake') == 'side_key' and any('unused_wakes_save_failed' in l.text for l in lines))
            rig.check('failed unplug IRQ selects the 15 minute recheck', any(
                l.text.startswith('SLEEP_DRY_VIN ') and l.f.get('recheck_us') == '900000000' for l in lines))
        d.hil('sleepfault vin 0', expect='HIL_OK sleepfault')
        d.hil('nvs clear', expect='HIL_OK nvs')
        rig.check('READY again after the unused wakes', rig.wait_ready(25) is not None)
        # 7. The computer's SOF stops while PM1 still reads 5VIN. A pull first:
        # use, not a leftover unused shake wake, sets the timer.
        r = rig.pull(signals.standard_pull(8500), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=88))
        rig.check_pull(r, tolerance=0.03)
        usb = d.status().get('USB_POWER', {})
        rig.check('the rig is a remembered host with PM1 reading 5VIN', usb.get('host_sof') == '1' and usb.get('host_seen') == '1' and
                  int(usb.get('source', '0x00'), 16) & 0x01, str(usb))
        start = d.mark()
        d.hil('hostgone 1', expect='HIL_OK hostgone')
        gone = time.monotonic()
        edge = d.wait(lambda l: l.text.startswith('USB_AUTO_OFF inhibited=0'), HOST_RETAIN_S + 5, since=start)
        held = (edge.t if edge else time.monotonic()) - gone
        rig.check(f'host gone, PM1 reading 5VIN: released {HOST_RETAIN_S} s after the last SOF, not held by 5VIN',
                  edge is not None and edge.f.get('reason') == 'host_retain_expired' and edge.f.get('sof') == '0' and
                  HOST_RETAIN_S - 1 <= held <= HOST_RETAIN_S + 2, f"{edge.text if edge else 'still inhibited'} after {held:.1f} s")
        lines, end = standby_dry_run(rig, 60, timeout=20)
        off = next((l for l in lines if l.text.startswith('POWER_OFF reason=inactivity')), None)
        after = (off.t if off else time.monotonic()) - (edge.t if edge else gone)
        rig.note(f'host gone: released after {held:.1f} s, sleep {after:.0f} s after the release')
        rig.check('host gone: the sleep runs a full Sleep after (60 s) from the release',
                  off is not None and end is not None and 55 <= after <= 70, f"{after:.1f} s, {end.text if end else 'no sleep'}")
        vin = next((l for l in lines if l.text.startswith('SLEEP_DRY_VIN ')), None)
        rig.check('host gone: the standby still treats it as a computer (unplug IRQ, a re-check every 4 hours)',
                  vin is not None and vin.f.get('recheck_us') == HOST_RECHECK_US, vin.text if vin else 'none')
        start = d.mark()
        d.hil('hostgone 0', expect='HIL_OK hostgone')
        back = d.wait(lambda l: l.text.startswith('USB_AUTO_OFF inhibited=1'), 5, since=start)
        rig.check('the host is back at its first SOF', back is not None and back.f.get('reason') == 'usb_host', back.text if back else 'none')
        # The dry run's restore resets the fusion: case 6's pull 50 ms later read
        # "Motion warming up" (0.22.2's first gate).
        rig.check('READY again after the host-gone sleep', rig.wait_ready(25) is not None)
        # 8. An empty battery: three polls 5 s apart, the notice, off at the next.
        # No sleep in between: the case is longer than the time left on the timer.
        d.hil('sleepok 0', expect='HIL_OK sleepok')
        use = int(d.status().get('POWER_STATUS', {}).get('idle_s', 0))
        start = d.mark()
        d.hil(f'batt {EMPTY_MV + 10}', expect='HIL_OK batt')
        time.sleep(22)
        rig.check(f'{EMPTY_MV + 10} mV is not empty', not any(l.text.startswith('BATTERY_EMPTY') for l in d.since(start, '')))
        start = d.mark()
        asked = time.monotonic()
        d.hil(f'batt {EMPTY_MV - 10}', expect='HIL_OK batt')
        notice = d.wait(lambda l: l.text.startswith('BATTERY_EMPTY shown=1'), 25, since=start)
        off = d.wait(lambda l: l.text.startswith('POWER_OFF_DEFERRED reason=sleep_dry_run battery_empty=1'), 10, since=start)
        rig.check('empty: the notice after three readings (10-16 s), the power-off one reading later (5 s)',
                  notice is not None and off is not None and 9 <= notice.t - asked <= 17 and 4 <= off.t - notice.t <= 7,
                  f"{notice.text if notice else 'no notice'} at {(notice.t if notice else 0) - asked:.1f} s, {off.text if off else 'no power-off'}")
        start = d.mark()
        d.hil('batt 0', expect='HIL_OK batt')
        cleared = d.wait(lambda l: l.text.startswith('BATTERY_EMPTY shown=0'), 10, since=start)
        rig.check('the charger takes the notice away', cleared is not None, cleared.text if cleared else 'none')
        idle = int(d.status().get('POWER_STATUS', {}).get('idle_s', 0))
        rig.check('an empty battery is not use: the sleep timer ran on', idle >= use + 30, f'{use} to {idle} s')
        d.hil('sleepok 1', expect='HIL_OK sleepok')
        # 6. The history log closed and NVS refusing the pull.
        line = d.hil('logclose', expect='HIL_OK logclose')
        rig.check('the history log is closed', line is not None and line.f.get('open') == '0', line.text if line else 'none')
        r = rig.pull(signals.standard_pull(8000), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=87))
        rig.check_pull(r, tolerance=0.03)
        d.hil('nvs fail 1000 history', expect='HIL_OK nvs')
        with sleep_scale(rig) as scale:
            wait = SLEEP_RETRY_S * (SAVE_REFUSALS - 1) / scale
            lines, end = standby_dry_run(rig, wait, request=True, timeout=30)
        d.hil('nvs clear', expect='HIL_OK nvs')
        refused = [l for l in lines if l.text.startswith('POWER_OFF_DEFERRED history_save_failed')]
        notice = next((l for l in lines if l.text.startswith('POWER_OFF_NOTICE history_unsaved')), None)
        off = next((l for l in lines if l.text.startswith('POWER_OFF reason=inactivity')), None)
        rig.note(f'log closed, NVS refusing: {[l.text for l in refused]} then {off.text if off else "no sleep"}')
        rig.check(f'log closed, NVS refusing: the sleep is refused {SAVE_REFUSALS - 1} times, then goes ahead',
                  len(refused) == SAVE_REFUSALS - 1 and off is not None and end is not None and notice is not None and
                  all(l.index < notice.index for l in refused) and notice.index < off.index,
                  [l.text for l in refused] + [notice.text if notice else 'no notice', off.text if off else 'no POWER_OFF'])
        rig.check('log closed, NVS refusing: the sleep says the pull was not saved',
                  off is not None and off.f.get('saved') == '0' and notice is not None and notice.f.get('refusals') == str(SAVE_REFUSALS),
                  f"{off.text if off else 'no POWER_OFF'} | {notice.text if notice else 'no notice'}")
        rig.check('log closed: NVS takes the pull once it stops refusing', drain_history(rig, 40))
        reboot(rig)
        line = d.hil('logstatus', expect='HIL_OK logstatus')
        rig.check('the history log is open again after the reboot', line is not None and line.f.get('open') == '1', line.text if line else 'none')
        shutdown_faults(rig)
        r = rig.pull(signals.standard_pull(9000), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=86))
        rig.check_pull(r, tolerance=0.03)
    finally:
        for fault in ('capture', 'vin', 'off', 'owner'):
            d.hil(f'sleepfault {fault} 0')
        d.hil('bletap 0')
        d.hil('hostgone 0')
        d.hil('batt 0')
        d.hil('sleepscale 1', expect='HIL_OK sleepscale')
        d.hil('unusedwakes 0')
        d.hil('micstall 0')
        d.hil('micfloor')  # MicSession::FLOOR_BYTES again
        d.hil('nvs clear')
        d.hil('gen clear')
        d.hil(still)
        d.hil('sleepok 0', expect='HIL_OK sleepok')
        d.hil('sleepdry 0', expect='HIL_OK sleepdry')
        d.hil(f'set {SHAKE_ROW} 1', expect='HIL_SET', timeout=6)
        d.hil('home')


def shutdown_faults(rig):
    """Additional sleep_blockers cases. The side key's off runs with PM1 refusing it once
    (`!sleepfault off 1`): the path prints everything up to POWER_OFF and then
    POWER_KEY_OFF_FAILED, and the unit stays on USB. A real USB-retained standby never
    comes back on some hosts (this Mac, 2026-11-17 and 2026-12-07) and strands the rig
    until its side key is pressed, so it stays out of `all` (pm1_refusal_standby)."""
    d = rig.dev
    d.hil('bletap 1', expect='HIL_OK bletap')
    start = d.mark()
    reply, error = ble_scenarios.ask(rig, '0f00')
    dark = d.wait(lambda l: l.text.startswith('DISPLAY_POWER ') and l.f.get('asleep') == '1', 4, since=start)
    rig.check('phone command sleeps the panel', reply == bytes([0]) and not error and dark and dark.f.get('backlight') == '0')
    start = d.mark()
    d.hil('bletap 0', expect='HIL_OK bletap')
    lit = d.wait(lambda l: l.text.startswith('DISPLAY_POWER ') and l.f.get('asleep') == '0', 4, since=start)
    rig.check('ending the phone link wakes the panel', lit and int(lit.f.get('backlight', 0)) > 0)

    for side_key in (False, True):
        d.hil(f'micfloor {heap_floor(rig)}', expect='HIL_OK micfloor')
        rig.check('open Analysis before the allocation fault', mic_open(rig) is not None)
        result = rig.pull(signals.standard_pull(8000), wait_motion=False)
        rig.check_pull(result, tolerance=0.03, motion=False)
        d.hil('sleepfault capture 1', expect='HIL_OK sleepfault')
        start = d.mark()
        analysis_stop(rig, 0)
        rig.check('the stopped trace cannot allocate', d.wait('CAL_ERROR stop_capture_no_memory', 5, since=start) is not None)
        with sleep_scale(rig) as scale:
            start = d.mark()
            asked = time.monotonic()
            if side_key:
                d.hil('sleepfault off 1', expect='HIL_OK sleepfault')
                d.hil('usbstandby 5', expect='HIL_OK usbstandby')
            else:
                d.hil('sleepdry 1')
                d.hil('sleepok 1')
                d.write('S\n')
            expired = d.wait('POWER_OFF_NOTICE calibration_capture_timeout', 10, since=start)
            rig.check('capture grace expires from shutdown', expired and MIC_STOP_LIMIT_S / scale - 0.5 <= expired.t - asked <= 9)
            reason = 'power_key' if side_key else 'inactivity'
            off = d.wait(f'POWER_OFF reason={reason}', 30, since=start)
            lines = d.since(start)
            rig.check(f'{reason} finishes with the capture reported unsaved', off and off.f.get('saved') == '0' and
                      any(l.text.startswith('POWER_OFF_NOTICE calibration_unsaved') and l.index < off.index for l in lines))
            rig.check('the page stopped its mic before shutdown', off and any(l.text.startswith('MIC_STATE ') and
                      l.f.get('state') == 'off' and l.index < off.index for l in lines))
            if side_key:
                rig.check('the refused off leaves the unit on USB', d.wait('POWER_KEY_OFF_FAILED', 10, since=start) is not None)
        reboot(rig)  # also clears the PM1 refusal count

    # Do not wait for READY on the boot where the optical task was never created.
    d.hil('sleepfault owner 1', expect='HIL_OK sleepfault')
    start, before = d.mark(), rig.boot_id
    d.hil('reboot', expect='HIL_REBOOT')
    if d.wait('HIL_BOOT', 8, since=start) is None:
        d.reopen(30)
    rig.boot_id = rig.hil_boot().get('boot_id')
    rig.check('booted without an ADC owner', rig.boot_id not in (None, before) and
              d.status().get('RPM_STATUS', {}).get('state', '').startswith('ADC'))
    d.hil('sleepdry 1')
    d.hil('sleepok 1')
    lines, end = standby_dry_run(rig, 0, request=True)
    rig.check('missing owner permits the inactivity checkpoint', end and any(l.text.startswith('POWER_OFF reason=inactivity') for l in lines))
    start = d.mark()
    d.hil('sleepfault off 1', expect='HIL_OK sleepfault')
    d.hil('usbstandby 5', expect='HIL_OK usbstandby')
    rig.check('missing owner permits the side-key checkpoint', d.wait('POWER_OFF reason=power_key', 10, since=start) is not None and
              d.wait('POWER_KEY_OFF_FAILED', 10, since=start) is not None)
    reboot(rig)  # the optical owner again, and no PM1 refusal count

    # Two PM1 refusals in a row return awake; the third (pm1_refusal_standby) deep-sleeps.
    pm1_refusals(rig, 2)
    reboot(rig)


def pm1_refusals(rig, count):
    """`count` side-key offs that PM1 refuses, each returning awake on USB."""
    d = rig.dev
    d.hil(f'sleepfault off {count}', expect='HIL_OK sleepfault')
    for _ in range(count):
        start = d.mark()
        d.hil('usbstandby 5', expect='HIL_OK usbstandby')
        rig.check('transient PM1 refusal returns awake', d.wait('POWER_KEY_OFF_FAILED', 10, since=start) is not None)


def pm1_refusal_standby(rig):
    """By name, not in `all`: the unit leaves USB. The third PM1 refusal in a row
    enters a timed deep sleep while the panel and ADC are down, and the timer brings
    it back. On a host where a USB-retained standby never returns (this Mac) it
    strands the rig until its side key is pressed, as usb_standby does."""
    d = rig.dev
    pm1_refusals(rig, 2)
    d.hil('sleepfault off 1', expect='HIL_OK sleepfault')
    start = d.mark()
    d.hil('usbstandby 5', expect='HIL_OK usbstandby')
    cut_boot(rig, start)
    lines = d.since(start)
    rig.check('third PM1 refusal entered the timed fallback',
              any(l.text.startswith('POWER_OFF_NOTICE pm1_refused_deep_sleep') for l in lines) and
              not any(l.text.startswith('POWER_KEY_OFF_FAILED') for l in lines))
    receipt = d.hil('standbywake', expect='HIL_STANDBY_WAKE')
    rig.check('recovered through the standby timer', receipt and receipt.f.get('esp_cause') == '4' and
              receipt.f.get('in_standby') == '1')


def usb_standby(rig, recheck_s=20):
    """The USB-retained standby (0.20.6). On USB the PM1 power-off cannot cut
    the ESP32's rail, so the unit deep-sleeps instead; through 0.20.5 nothing
    re-checked once the cable was pulled, and that rail also feeds the sensor's
    emitter (about 20 mA). Now the standby also wakes on PM1's 5VIN-removed
    IRQ (0x44 bit 1 unmasked before the power-off) and on a timer that
    re-checks USB. `!usbstandby <s>` takes the side key's real power-off path
    with an s-second re-check that boots rather than sleeping again, so the
    rig gets the unit back; the unplug and the re-sleep stay a bench check.

    1. The power-off saves (POWER_OFF reason=power_key) and the unit leaves USB.
    2. It comes back by the timer (esp_cause 4) still in standby: in_standby=1
       key_only=1 finish=0, the re-check read PM1 (5VIN present) and found the
       5VIN-removal IRQ still unmasked after the power-off.
    3. It is a normal unit again: a pull is measured.
    """
    settle(rig)
    d = rig.dev
    start = d.mark()
    d.hil(f'usbstandby {recheck_s}', expect='HIL_OK usbstandby')
    off = d.wait(lambda l: l.text.startswith(('POWER_OFF reason=power_key', 'POWER_KEY_OFF', 'POWER_KEY_IGNORED')), 20, since=start)
    rig.check('the side key power-off path ran and saved', off is not None and off.text.startswith('POWER_OFF reason=power_key') and ' saved=1' in off.text,
              off.text if off else 'none')
    gone = d.wait('HOST_DISCONNECT', 15, since=start)
    rig.check('the unit left USB for its deep sleep', gone is not None, gone.text if gone else 'still on USB')
    back = d.wait(lambda l: l.text.startswith(('HOST_RECONNECT', 'HIL_BOOT')), recheck_s + 60, since=start)
    if back is None:
        d.reopen(30)
    before = rig.boot_id
    status = rig.hil_boot()
    rig.check('it came back by itself after the re-check', status.get('boot_id') not in (None, before), f"boot_id {before} -> {status.get('boot_id')}")
    rig.idle_sources()
    rig.boot_id = status.get('boot_id')
    rig.scenario['start_line'] = d.mark()
    line = d.hil('standbywake', expect='HIL_STANDBY_WAKE', timeout=5)
    f = line.f if line else {}
    mask = int(f.get('recheck_irq_mask', '0xff'), 16)
    source = int(f.get('recheck_source', '0x00'), 16)
    rig.check('the timer woke it (esp_cause 4), still in the side-key standby, not finished',
              f.get('esp_cause') == '4' and f.get('in_standby') == '1' and f.get('key_only') == '1' and f.get('finish') == '0', line.text if line else 'none')
    rig.check('the re-check read PM1 before the boot: 5VIN present', f.get('recheck') == '1' and f.get('recheck_read') == '1' and source & 0x01,
              line.text if line else 'none')
    rig.check('the 5VIN-removal IRQ stayed unmasked through the power-off', f.get('recheck_read') == '1' and not mask & 0x02, line.text if line else 'none')
    time.sleep(1.5)
    settle(rig)
    r = rig.pull(signals.standard_pull(9000), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=83))
    rig.check_pull(r, tolerance=0.03)


WIPE_IDLE_S = 120  # WipeBlockedPower::IDLE_MS (after 0.20.10)


def blocked_boot(rig, start, timeout=30):
    """A boot into the blocked Wipe page, from `start`: its HIL_BOOT (or a reopened
    port, if the reset left the link silent), tracked as the current boot, and the
    page's state from `!wipemarker status`. Never idles the sources: a blocked
    unit refuses every command that could write (hil.h Hil::blockedCommand)."""
    d = rig.dev
    if d.wait('HIL_BOOT', timeout, since=start) is None:
        d.reopen(30)
    status = rig.hil_boot()
    rig.boot_id = status.get('boot_id')
    line = d.hil('wipemarker status', expect='HIL_OK wipemarker')
    return line.f if line else {}


def no_writes(lines):
    """Every NVS write a HIL image makes prints HIL_NVS (or HIL_FAULT nvs_...)."""
    return [l.text for l in lines if l.text.startswith(('HIL_NVS ', 'HIL_FAULT nvs'))]


def wipe_blocked(rig):
    """A failed wipe, or a boot that finds a wipe marker it cannot resume, blocks
    every save until restart (docs/FIRMWARE_WIPE_ALL.md). Through 0.20.10 that
    page also ignored the side key and never slept, and the next boot blocked
    again: a drain until flat. `!wipemarker invalid` writes a marker boot cannot
    resume (nothing is erased) and the rig reboots into the blocked page.

    1. The boot blocks: no normal load, and a command that could write is refused.
    2. The side key (`!powerkey`, a click as pollPowerKey reads it; dry run):
       POWER_OFF reason=power_key wipe_blocked=1 saved=0, and no NVS write.
    3. No button (dry run, limits / SLEEP_SCALE): POWER_OFF reason=inactivity
       WIPE_IDLE_S / scale after the last use, no NVS write.
    4. A real power-off by the side key (`!usbstandby`: its timer re-check boots
       instead of sleeping again, so the rig gets the unit back). The unit leaves
       USB, comes back from that standby, and is blocked again.
    Then `!wipemarker clear` removes the injected marker (it removes only one
    boot cannot resume) and a reboot finds the history as it was. By name, not
    in `all` until it has run and been timed on a rig.
    """
    settle(rig)
    d = rig.dev
    history = d.status().get('HISTORY_STATUS', {})
    injected = False
    try:
        line = d.hil('wipemarker invalid', expect='HIL_OK wipemarker')
        injected = line is not None and line.f.get('ok') == '1'
        rig.check('an unresumable wipe marker is written', injected and line.f.get('state') == 'invalid', line.text if line else 'none')
        # 1. The boot blocks.
        start = d.mark()
        d.hil('reboot', expect='HIL_REBOOT')
        state = blocked_boot(rig, start)
        rig.check('1. the boot blocks on the marker, with no normal load',
                  state.get('blocked') == '1' and state.get('boot_recovery') == '1' and state.get('state') == 'invalid' and
                  not d.since(start, 'BOOT '), str(state))
        try:
            d.hil('home', timeout=3)
            refused = None
        except DeviceError as e:
            refused = str(e)
        rig.check('1. a command outside the blocked set is refused', refused is not None and 'wipe_blocked' in refused, refused or 'it ran')
        # 2. The side key, dry run.
        d.hil('sleepdry 1', expect='HIL_OK sleepdry')
        start = d.mark()
        keyed = time.monotonic()
        d.hil('powerkey', expect='HIL_OK powerkey')
        end = d.wait(lambda l: l.text.startswith('POWER_OFF_DEFERRED reason='), 5, since=start)
        lines = d.since(start)
        off = next((l for l in lines if l.text.startswith('POWER_OFF reason=')), None)
        rig.check('2. the side key powers the blocked page off, saving nothing',
                  off is not None and off.f.get('reason') == 'power_key' and off.f.get('wipe_blocked') == '1' and off.f.get('saved') == '0' and
                  end is not None and end.f.get('reason') == 'sleep_dry_run', f"{off.text if off else 'no POWER_OFF'} | {end.text if end else 'no end'}")
        rig.check('2. no NVS write on the way', not no_writes(lines), no_writes(lines))
        # 3. No button: the timeout.
        with sleep_scale(rig) as scale:
            d.hil('sleepok 1', expect='HIL_OK sleepok')
            start = d.mark()
            limit = WIPE_IDLE_S / scale
            off = d.wait(lambda l: l.text.startswith('POWER_OFF reason='), limit + 10, since=start)
            end = d.wait(lambda l: l.text.startswith('POWER_OFF_DEFERRED reason='), 5, since=start)
            d.hil('sleepok 0', expect='HIL_OK sleepok')
        lines = d.since(start)
        after = (off.t if off else time.monotonic()) - keyed
        rig.note(f'blocked page: the timeout ran {after:.1f} s after the last use (limit / {scale}: {limit:.0f} s)')
        rig.check(f'3. with no button the blocked page powers off {limit:.0f} s after the last use, saving nothing',
                  off is not None and off.f.get('reason') == 'inactivity' and off.f.get('wipe_blocked') == '1' and off.f.get('saved') == '0' and
                  end is not None and 0.8 * limit <= after <= limit + 4, f"{after:.1f} s, {off.text if off else 'no POWER_OFF'}")
        rig.check('3. no NVS write on the way', not no_writes(lines), no_writes(lines))
        # 4. A real power-off by the side key, and the next boot.
        d.hil('sleepdry 0', expect='HIL_OK sleepdry')
        before = rig.boot_id
        start = d.mark()
        d.hil('usbstandby 20', expect='HIL_OK usbstandby')
        off = d.wait(lambda l: l.text.startswith('POWER_OFF reason='), 10, since=start)
        rig.check('4. the side key\'s real power-off runs from the blocked page, saving nothing',
                  off is not None and off.f.get('reason') == 'power_key' and off.f.get('wipe_blocked') == '1' and off.f.get('saved') == '0',
                  off.text if off else 'none')
        gone = d.wait('HOST_DISCONNECT', 15, since=start)
        rig.check('4. the unit left USB for its deep sleep', gone is not None, gone.text if gone else 'still on USB')
        if d.wait(lambda l: l.text.startswith(('HOST_RECONNECT', 'HIL_BOOT')), 20 + 60, since=start) is None:
            d.reopen(30)
        state = blocked_boot(rig, start, timeout=5)
        rig.check('4. it came back by itself after the re-check', rig.boot_id not in (None, before), f'boot_id {before} -> {rig.boot_id}')
        rig.check('4. the next boot is blocked again', state.get('blocked') == '1' and state.get('boot_recovery') == '1', str(state))
        line = d.hil('standbywake', expect='HIL_STANDBY_WAKE', timeout=5)
        f = line.f if line else {}
        rig.check('4. it booted from the side key\'s standby (timer, key only)',
                  f.get('esp_cause') == '4' and f.get('in_standby') == '1' and f.get('key_only') == '1', line.text if line else 'none')
        rig.check('4. no NVS write through the power-off and the next boot', not no_writes(d.since(start)), no_writes(d.since(start)))
        rig.scenario['start_line'] = d.mark()
    finally:
        d.hil('sleepscale 1')
        d.hil('sleepok 0')
        d.hil('sleepdry 0')
        if injected:
            line = d.hil('wipemarker clear', expect='HIL_OK wipemarker')
            rig.check('the injected marker is removed', line is not None and line.f.get('ok') == '1' and line.f.get('state') == 'clean',
                      line.text if line else 'none')
            reboot(rig)
            after = d.status().get('HISTORY_STATUS', {})
            rig.check('a normal boot again, the history as it was',
                      after.get('records') == history.get('records') and after.get('generation') == history.get('generation'),
                      f"records {history.get('records')} -> {after.get('records')}, generation {history.get('generation')} -> {after.get('generation')}")


# --------------------------------------------------------------------------- 5
IMU_FAULTS = [
    ('length read failures x5', 'fault lenfail 5', 'length_errors'),
    ('data read failures x3', 'fault datafail 3', 'data_errors'),
    ('corrupt header x3', 'fault corrupt 3', 'parse_errors'),
    ('stalled transfer 25 ms x2', 'fault stall 25 2', 'stalls'),
    ('FIFO overflow x2', 'fault overflow 2', 'overflows'),
    ('oversize length x2', 'fault oversize 2', 'oversize'),
    ('skip frame 20 frames', 'fault skip 20', 'skipped_frames'),
]


def imu_faults(rig):
    """I2C/FIFO faults at idle: counted honestly, no crash, fusion recovers."""
    settle(rig)
    d = rig.dev
    for label, command, field in IMU_FAULTS:
        before = rig.counters()
        d.hil(command)
        time.sleep(1.5)
        after = rig.wait_ready(15) or rig.counters()
        delta = counter(after, 'IMU_FIFO_STATUS', field) - counter(before, 'IMU_FIFO_STATUS', field)
        rig.check(f'{label}: counted in IMU_FIFO_STATUS {field}', delta > 0, f'+{delta}')
        rig.check(f'{label}: fusion ready again', after.get('ORIENTATION_STATUS', {}).get('ready') == '1')
        gaps = counter(after, 'MOTION_STATUS', 'gaps') - counter(before, 'MOTION_STATUS', 'gaps')
        rig.note(f'{label}: motion gaps +{gaps}, max_gap_us={after.get("MOTION_STATUS", {}).get("max_gap_us")}')
    # Silent value corruption (a flipped payload byte) must stay finite.
    d.hil('fault garble 20')
    time.sleep(1)
    rig.check('garbled payloads: device alive', rig.check_alive())
    # Sensor stops producing frames (frozen), then resumes.
    before = rig.counters()
    d.hil('fault freeze 1')
    time.sleep(2)
    d.hil('fault freeze 0')
    after = rig.wait_ready(15) or rig.counters()
    # The gap is counted when frames come back, which can be after the status
    # block that answers the unfreeze (0.21.0 smoke: gaps=11 and max_gap_us
    # 2,079,063 printed 120 ms after a block that still said 10).
    deadline = time.time() + 5
    while counter(after, 'MOTION_STATUS', 'gaps') <= counter(before, 'MOTION_STATUS', 'gaps') and time.time() < deadline:
        time.sleep(0.5)
        after = rig.counters()
    rig.check('frozen sensor 2 s: gap reported', counter(after, 'MOTION_STATUS', 'gaps') > counter(before, 'MOTION_STATUS', 'gaps'),
              f"gaps {counter(before, 'MOTION_STATUS', 'gaps')} -> {counter(after, 'MOTION_STATUS', 'gaps')}, max_gap_us={after.get('MOTION_STATUS', {}).get('max_gap_us')}")
    rig.check('frozen sensor: fusion recovers', after.get('ORIENTATION_STATUS', {}).get('ready') == '1')
    # Long gate hold: the real FIFO model overflows (> ~1 s of frames).
    before = rig.counters()
    d.hil('gate 1600')
    time.sleep(2.5)
    after = rig.wait_ready(15) or rig.counters()
    ov = counter(after, 'IMU_FIFO_STATUS', 'overflows') - counter(before, 'IMU_FIFO_STATUS', 'overflows')
    rig.check('1.6 s gate hold: overflow reported as a gap', ov > 0, f'overflows +{ov}')
    rig.check('1.6 s gate hold: fusion recovers', after.get('ORIENTATION_STATUS', {}).get('ready') == '1')
    # Clock drift and timestamp jitter: the timeline follows without anchors piling up.
    for label, command in (('sensor clock +3%', 'fault drift 30000'), ('sensor clock -3%', 'fault drift -30000'),
                           ('sensor frame jitter 3 ms', 'fault sensorjitter 3000'),
                           ('length-read latency jitter 4 ms', 'fault jitter 4000')):
        before = rig.counters()
        d.hil(command)
        time.sleep(4)
        after = rig.counters()
        d.hil('fault clear')
        anchors = counter(after, 'IMU_FIFO_STATUS', 'anchors') - counter(before, 'IMU_FIFO_STATUS', 'anchors')
        gaps = counter(after, 'MOTION_STATUS', 'gaps') - counter(before, 'MOTION_STATUS', 'gaps')
        period = after.get('IMU_FIFO_STATUS', {}).get('period_us')
        rig.check(f'{label}: no gaps', gaps == 0, f'gaps +{gaps} anchors +{anchors} period_us={period}', severity='warn')
        r = rig.pull(signals.standard_pull(7000, label=f'pull after {label}'), signals.launch_motion(seed=70))
        rig.check_pull(r)
    d.hil('fault clear')
    drain_history(rig)


def imu_faults_during_pull(rig):
    """Faults inside a pull: RPM always reported; motion honest (incomplete), never a crash."""
    settle(rig)
    d = rig.dev
    cases = [('data failure', 'fault datafail 1'), ('stall', 'fault stall 30 1'), ('overflow', 'fault overflow 1'),
             ('corrupt', 'fault corrupt 1'), ('gate held 600 ms', 'gate 600')]
    for i, (label, command) in enumerate(cases):
        optical = signals.standard_pull(8000 + 400 * i, label=f'{label} mid-pull')
        motion = signals.launch_motion(tilt_rate_dps=500, pull_g=5, seed=80 + i)
        signals.program_optical(d, optical)
        signals.program_imu(d, motion)
        if command == 'gate 600':
            polls = int(d.hil('hil', expect='HIL_FAULTS').f['gate_button_polls'])
        start = d.mark()
        d.hil('pull 60', expect='HIL_PULL')
        time.sleep(0.35)
        d.hil(command)
        r = collect(rig, optical, start, motion)
        rig.check(f'{label} mid-pull: rpm reported', r.valid, f"rpm={r.rpm:.0f}")
        rig.check(f'{label} mid-pull: recorded', r.added is not None)
        q = (r.motion or {}).get('quality')
        rig.check(f'{label} mid-pull: motion honest', q in ('valid', 'Motion incomplete'), f'quality={q} issue={r.issue}')
        rig.check(f'{label} mid-pull: never out of range', q != 'Motion out of range')
        if command == 'gate 600':
            after = int(d.hil('hil', expect='HIL_FAULTS').f['gate_button_polls'])
            rig.check('GPIO buttons polled during the held I2C gate', after > polls, f'{after - polls} polls')
        time.sleep(2)
    drain_history(rig)


def imu_backlog(rig, hold_s=60):
    """The IMU loop held up for a minute must not spin through its missed polls.

    Another task holds the IMU gate, so every poll waits 20 ms for it and
    starts late. The 0.15-0.18 loop (5 ms polls) fell about 45 s behind and
    then ran back-to-back through every missed period without blocking, IDLE0
    never ran on core 0 and the task watchdog reset the device. Late polls
    must skip the backlog (counted), IDLE0 keep running, and tilt replay stay
    valid.
    """
    settle(rig)
    d = rig.dev
    d.hil('idle0 reset', expect='HIL_IDLE0')
    before = rig.counters()
    d.hil(f'gate {hold_s * 1000}')
    # The old loop's spin began at the release and lasted well past 5 s.
    time.sleep(hold_s + 12)
    alive = rig.check_alive()
    after = rig.wait_ready(25) or rig.counters()
    idle = d.hil('idle0', expect='HIL_IDLE0')
    gap = int(number(idle.f.get('max_gap_us'), 0)) if idle else -1
    rig.check('IDLE0 kept running on core 0 (watchdog margin)', alive and 0 <= gap < 1000000, f'max_gap_us={gap}')

    def delta(key):
        return counter(after, 'MOTION_STATUS', key) - counter(before, 'MOTION_STATUS', key)
    misses, late, missed = delta('gate_misses'), delta('late_polls'), delta('missed_polls')
    rig.check('gate held: polls missed the gate', misses > hold_s * 25, f'gate_misses +{misses}')
    rig.check('late polls restart the schedule instead of catching up', late >= misses,
              f'late_polls +{late} missed_polls +{missed}')
    rig.check('fusion ready again', after.get('ORIENTATION_STATUS', {}).get('ready') == '1')
    r = rig.pull(signals.standard_pull(8000, label='pull after a 60 s IMU stall'),
                 signals.launch_motion(tilt_rate_dps=400, pull_g=4, seed=91))
    rig.check_pull(r)
    drain_history(rig)


def collect(rig, optical, start, motion=None):
    """Collect the result lines of a pull already started at line index `start`."""
    from rig import PullResult
    d = rig.dev
    r = PullResult(optical.label, optical.expected_rpm)
    if motion:
        r.expected_gyro, r.expected_saturated = motion.peak_gyro_dps, motion.expect_saturated
    launch = d.wait('LAUNCH_RESULT', optical.duration_ms / 1000 + 4, since=start)
    if launch:
        r.launch = launch.f
        m = d.wait('LAUNCH_METRICS', 1, since=launch.index)
        a = d.wait('HISTORY_ADDED', 1, since=launch.index)
        r.metrics, r.added = (m.f if m else None), (a.f if a else None)
        mo = d.wait('MOTION_RESULT', 3, since=launch.index)
        if mo:
            r.motion = mo.f
            r.motion['quality'] = mo.text.split('quality=')[1].split(' points=')[0]
            issue = d.wait('MOTION_ISSUE', 0.3, since=mo.index)
            r.issue = issue.f if issue else None
            recap = d.wait('RECAP_PRESENT', 2.0, since=mo.index)
            r.recap = recap.f if recap else None
    r.states = [l.text for l in d.since(start, 'RPM_STATE')]
    rig.scenario['pulls'].append(r.__dict__)
    print('   ', r.summary())
    return r


# --------------------------------------------------------------------------- 6
def check_tournament_logo(rig):
    """Use the site's framing on the real USB receiver. Leave no test logo."""
    d = rig.dev
    for op in ('upload', 'bad checksum', 'remove'):
        data = bytearray(300)
        data[:4] = b'LLI1'
        if op != 'remove':
            data[4] = 1
            data[8:14] = b'\xff' * 6
        checksum = 2166136261
        for value in data[:-4]:
            checksum = ((checksum ^ value) * 16777619) & 0xffffffff
        data[-4:] = checksum.to_bytes(4, 'little')
        if op == 'bad checksum':
            data[-1] ^= 1
        text = base64.b64encode(data).decode()
        time.sleep(0.1)
        mark = d.mark()
        d.write('I\n')
        if not d.wait('LOGO_READY v=1 chars=400', 5, since=mark):
            raise DeviceError('no logo handshake')
        for start in range(0, len(text), 96):
            mark = d.mark()
            d.write(text[start:start+96] + '\n')
            if not d.wait(f'LOGO_CHUNK chars={min(start+96, len(text))}', 5, since=mark):
                raise DeviceError('missing logo chunk acknowledgement')
        mark = d.mark()
        d.write('.\n')
        reply = d.wait(lambda line: line.text.startswith(('LOGO_OK', 'LOGO_ERROR')), 8, since=mark)
        expected = 'LOGO_ERROR reason=invalid' if op == 'bad checksum' else f'LOGO_OK present={data[4]}'
        rig.check(f'Tournament logo {op}', reply is not None and reply.text == expected, reply.text if reply else 'no reply')


def rest_pulls(rig):
    """Pulls that end a rest by themselves (1.0.0): on Main and on the Menu the
    optical ADC stops 30 s after the unit was last moved, and the motion that
    comes with the pull has to start it again in time. The pull is booked past
    the rest, since every serial command ends one. Auto battles says to
    launch, so it never rests. Needs `!usbidle 1`."""
    d = rig.dev
    for page, name in ((MAIN_PAGE, 'Main'), (MENU_PAGE, 'the Menu')):
        d.hil('home')
        if page == MENU_PAGE:
            key(rig, 'h')
        rig.check(f'{name} is open', ui_state(rig).get('page') == page)
        for rpm, lead_ms in ((8000, 0), (6500, 100)):
            optical = signals.standard_pull(rpm, label=f'pull from rest on {name}')
            motion = signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=91)
            signals.program_optical(d, optical)
            signals.program_imu(d, motion, -lead_ms)
            start = d.mark()
            d.hil('pull 38000', expect='HIL_PULL')
            paused = d.wait(lambda l: l.text.startswith('SENSOR_IDLE_CHANGE pause=1 ok=1'), 37, since=start)
            # The rest starts about 30 s in and the pull comes 38 s in: up to 9 s later.
            resumed = d.wait(lambda l: l.text.startswith('SENSOR_IDLE_CHANGE pause=0 ok=1'), 14, since=paused.index) if paused else None
            result = d.wait('LAUNCH_RESULT', 8, since=start)
            rig.check(f'{name}: the ADC rests 30 s after use and the pull ends the rest', paused is not None and resumed is not None,
                      f"{paused.text if paused else 'never rested'} / {resumed.text if resumed else 'no resume'}")
            read = number(result.f.get('peak_rpm'), 0) if result else 0
            rig.check(f'{name}: {rpm} rpm from rest, motion {lead_ms} ms before the string, is measured within 3%',
                      result is not None and result.f.get('valid') == '1' and abs(read - optical.expected_rpm) <= optical.expected_rpm * 0.03,
                      result.text if result else 'no LAUNCH_RESULT')
            d.hil('imu const')
    d.hil('home')
    for _ in range(MENU_ROWS.index('Battles') + 1):
        key(rig, 'h', 0.3)
    key(rig, 'a')
    rig.check('Auto battles is open', ui_state(rig).get('page') == BATTLES_PAGE)
    optical = signals.standard_pull(8000, label='pull from a still Auto battles page')
    signals.program_optical(d, optical)
    signals.program_imu(d, signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=91), 0)
    start = d.mark()
    d.hil('pull 38000', expect='HIL_PULL')
    result = d.wait('LAUNCH_RESULT', 45, since=start)
    rested = [l.text for l in d.since(start, 'SENSOR_IDLE_CHANGE pause=1')]
    rig.check('Auto battles: the ADC never rests while it waits for a launch', not rested, str(rested))
    read = number(result.f.get('peak_rpm'), 0) if result else 0
    rig.check('Auto battles: a pull after 38 s still is measured within 3%',
              result is not None and result.f.get('valid') == '1' and abs(read - optical.expected_rpm) <= optical.expected_rpm * 0.03,
              result.text if result else 'no LAUNCH_RESULT')
    d.hil('imu const')
    d.hil('home')


def settings_saves(rig):
    """Settings Apply while idle, resting, during/just after a pull, with vetoes and NVS faults."""
    settle(rig)
    d = rig.dev
    for value, label in enumerate(('Right spin', 'Left spin', 'Off', 'Right spin')):
        cmd = d.hil(f'set 16 {value % 3}', expect='HIL_SET', timeout=6)
        rig.check(f'Bey Compass applies {label}', cmd.f.get('error') == '0', cmd.text)
        d.hil('home')
    settle(rig)
    check_tournament_logo(rig)
    settle(rig)
    brightness = [50, 40]
    def apply(label, value=None, severity='fail', expect_saved=True):
        v = value if value is not None else brightness[len(rig.scenario['checks']) % 2]
        line = d.hil(f'set 2 {v}', expect='HIL_SET', timeout=6)
        f = line.f
        saved = f.get('error') == '0'
        rig.check(f'{label}: Apply returns promptly', number(f.get('ms'), 99999) < 3000, f"{f.get('ms')} ms")
        if expect_saved:
            rig.check(f'{label}: saved', saved, f"error={f.get('error')} page={f.get('page')}", severity=severity)
        d.hil('home')
        return saved

    apply('idle')
    # Immediately after a pull (recap shown, capture pending, rearm second).
    for after_ms in (0, 300, 1200, 2500, 6000):
        signals.program_optical(d, signals.standard_pull(6000))
        signals.program_imu(d, signals.launch_motion(seed=90))
        start = d.mark()
        d.hil('pull 60', expect='HIL_PULL')
        r = collect(rig, signals.standard_pull(6000, label=f'pull before Apply +{after_ms} ms'), start)
        time.sleep(after_ms / 1000)
        saved = apply(f'Apply {after_ms} ms after pull end', severity='warn')
        if not saved:
            # A user would press Apply again: it must succeed within a few seconds.
            ok = False
            for attempt in range(8):
                time.sleep(1)
                if apply(f'retry {attempt + 1} after +{after_ms} ms', expect_saved=False):
                    ok = True
                    break
            rig.check(f'Apply +{after_ms} ms: succeeds on retry', ok)
    # During a pull (MEASURING): rejected, never hung, never mid-burst write.
    signals.program_optical(d, signals.standard_pull(7000, ramp_ms=700, hold_ms=300))
    d.hil('imu const')
    start = d.mark()
    d.hil('pull 30', expect='HIL_PULL')
    time.sleep(0.3)
    apply('Apply during MEASURING', expect_saved=False)
    r = collect(rig, signals.standard_pull(7000, label='pull with Apply mid-burst'), start)
    rig.check('pull with Apply mid-burst: rpm reported', r.valid, f'rpm={r.rpm:.0f}')
    time.sleep(3)
    # IMU gate held beyond the 250 ms quiet wait: vetoed, then retry succeeds.
    d.hil('gate 700')
    time.sleep(0.05)
    vetoed = not apply('Apply with IMU gate held 700 ms', expect_saved=False)
    rig.check('gate held: checkpoint vetoed (no write with a transfer in flight)', vetoed, severity='warn')
    time.sleep(1)
    apply('Apply after gate released')
    # NVS write failure: Apply still returns at once (applied in RAM), the
    # failed write is counted, and the queued record is retried until saved.
    before = d.status().get('SETTINGS_SAVE_STATUS', {})
    d.hil('nvs fail 1 bright_pct')
    apply('Apply with NVS failure', value=70, expect_saved=False)
    deadline = time.time() + 12
    after = before
    while time.time() < deadline:
        after = d.status().get('SETTINGS_SAVE_STATUS', {})
        retried = number(after.get('errors'), 0) > number(before.get('errors'), 0)
        if retried and number(after.get('saves'), 0) > number(before.get('saves'), 0) and after.get('pending') == '0x000':
            break
        time.sleep(1)
    rig.check('NVS failure counted as a save error', number(after.get('errors'), 0) > number(before.get('errors'), 0),
              f"errors {before.get('errors')} -> {after.get('errors')}")
    rig.check('failed setting retried and saved', after.get('pending') == '0x000' and after.get('failed') == '0'
              and number(after.get('saves'), 0) > number(before.get('saves'), 0),
              f"pending={after.get('pending')} failed={after.get('failed')} saves {before.get('saves')} -> {after.get('saves')}")
    apply('Apply after NVS failure')
    # A setting NVS keeps refusing: each try stops the ADC, so after three they
    # come 10, 20, ... s apart (settings_save.h). A new choice brings the usual
    # pace back, and both are saved once NVS takes them.
    before = d.status().get('SETTINGS_SAVE_STATUS', {})
    d.hil('nvs fail 999 bright_pct')
    apply('Apply while NVS keeps refusing', value=60, expect_saved=False)
    time.sleep(45)
    after = d.status().get('SETTINGS_SAVE_STATUS', {})
    tries = number(after.get('errors'), 0) - number(before.get('errors'), 0)
    rig.check('a save that keeps failing backs off', 3 <= tries <= 7 and after.get('pending') != '0x000', f'{tries:.0f} tries in 45 s, {after}')
    d.hil('nvs clear')
    d.hil('set 16 1', expect='HIL_SET', timeout=6)
    d.hil('home')
    deadline = time.time() + 15
    while time.time() < deadline and after.get('pending') != '0x000':
        time.sleep(1)
        after = d.status().get('SETTINGS_SAVE_STATUS', {})
    rig.check('the refused setting is saved with the next one', after.get('pending') == '0x000' and after.get('failed') == '0', str(after))
    d.hil('set 16 0', expect='HIL_SET', timeout=6)
    d.hil('home')
    # Slow flash write (600 ms): completes, IMU quiet window covers it.
    d.hil('nvs slow 600 1 bright_pct')
    apply('Apply with 600 ms flash write')
    # Resting (sensor idle pause): Apply must resume or save, not hang.
    d.hil('usbidle 1')
    deadline = time.time() + 75
    resting = None
    while time.time() < deadline:
        resting = d.wait(lambda l: l.text.startswith('SENSOR_IDLE_CHANGE pause=1 ok=1'), 5)
        if resting:
            break
    rig.check('sensor idle pause reached with USB idle override', resting is not None, severity='warn')
    if resting:
        # Reading !tasks can itself be USB activity. Use the passive status stream
        # to check the stopped owner while no command arrives.
        mark = d.mark()
        line = d.wait('RPM_STATUS', 5, since=mark)
        rig.check('stopped optical owner keeps its published state', line is not None and line.f.get('state') == 'RESTING')
        apply('Apply while resting')
        r = rig.pull(signals.standard_pull(6500, label='pull after resting Apply'))
        rig.check('pull after resting Apply: rpm reported', r.valid)
        rest_pulls(rig)
    d.hil('usbidle 0')
    apply('restore brightness 40', value=40)
    drain_history(rig)


# --------------------------------------------------------------------------- 7
def corpus_replay(rig, corpus, cases=None, margin_s=2.0):
    """Recorded optical waveforms from the private replay corpus, at true speed."""
    import json
    from pathlib import Path
    root = Path(corpus)
    manifest = json.loads((root / 'manifest.json').read_text())
    settle(rig)
    d = rig.dev
    seen = set()
    for case in manifest['cases']:
        if case['sample_file'] in seen or (cases and case['id'] not in cases):
            continue
        if case.get('estimator') != 'three_turn_peak' or case.get('classification') != 'confirmed':
            continue
        events = case['oracle'].get('events') or []
        if not events:
            continue
        seen.add(case['sample_file'])
        profile = PROFILES[case['profile']]
        d.hil(f'set 4 {profile}', expect='HIL_SET', timeout=6)
        d.hil('home')
        for n, event in enumerate(events):
            a, b = event['time_us']
            t0, t1 = max(0, a / 1e6 - margin_s), b / 1e6 + margin_s
            clip = signals.load_clip(root / case['sample_file'], t0, t1)
            base = sorted(clip[:5000])[2500]
            d.hil(f'idle {base} 2')
            d.upload_optical(clip)
            d.hil('opt buf')
            d.hil('imu const')
            start = d.mark()
            d.hil('pull 30', expect='HIL_PULL')
            label = f"{case['sample_file'].split('/')[1]} event {n + 1}"
            launch = d.wait('LAUNCH_RESULT', (t1 - t0) + 3, since=start)
            ok = launch is not None and launch.f.get('valid') == '1'
            rig.check(f'{label}: launch measured', ok, launch.text if launch else 'none')
            d.hil('opt idle')
            time.sleep(2)
    d.hil('set 4 0', expect='HIL_SET', timeout=6)
    d.hil('home')
    drain_history(rig)


# --------------------------------------------------------------------------- 8
def soak(rig, minutes=10, seed=7, switch_themes=False, milestone_mode=False):
    """Random pulls, gaps, faults and settings for a long run: no crash, no lost pull.

    With switch_themes, the theme also changes between pulls (USB `T` select),
    among the built-ins and the custom themes already on the device, and the
    device must show each one. With milestone_mode, Celebrate is Both with the
    default table, pulls reach up to 16k RPM, and every pull's celebration
    must follow the rule; the defaults are restored at the end.
    """
    rng = random.Random(seed)
    settle(rig)
    d = rig.dev
    choices = []
    if switch_themes:
        header, slots = theme_list(rig)
        customs = [themes.BUILT_INS + i for i, slot in sorted(slots.items()) if slot['state'] == 'valid']
        rig.check('soak themes: custom themes on the device', len(customs) >= 3, str(customs))
        choices = customs * 3 + [0, 3, 8]
    switches = 0
    if milestone_mode:
        f, text = milestone_request(rig, milestones.request_line('set', 'both', milestones.DEFAULTS))
        rig.check('soak milestones: Both with the default table', text.startswith('MILESTONE_OK'), text)
    celebrations = {}
    end = time.time() + minutes * 60
    pulls = recorded = valid = 0
    qualities = {}
    first = rig.counters()
    while time.time() < end:
        action = rng.random()
        if action < 0.65:
            rpm = rng.uniform(3000, 16000 if milestone_mode else 12500)
            hard = rng.random() < 0.3
            motion = signals.launch_motion(tilt_rate_dps=rng.uniform(150, 3000 if hard else 900),
                                           pull_g=rng.uniform(2, 9), stop_g=rng.uniform(8, 20) if hard else None,
                                           seed=rng.randrange(1 << 30))
            optical = signals.standard_pull(rpm, depth=rng.choice((1000, 900, 600, 300)), noise=rng.uniform(2, 15))
            if rng.random() < 0.15:
                d.hil(rng.choice(['fault datafail 1', 'fault stall 30 1', 'fault overflow 1', 'fault lenfail 2']))
            mark = d.mark()
            r = rig.pull(optical, motion)
            pulls += 1
            if milestone_mode and r.added is not None:
                line = d.wait('CELEBRATION', 2, since=mark)
                if line is None:
                    rig.check(f'soak pull {pulls}: celebration decided', False, r.summary())
                else:
                    f = line.f
                    # Best effect is the device's own (Random may pick any): only the milestone part is checked.
                    show, milestone, effect = milestones.decide('milestones', milestones.DEFAULTS, f['valid'] == '1',
                                                                int(f['shown_rpm']), False, 'Off')
                    if milestone:
                        ok = f['milestone'] == str(milestone) and f['effect'] == effect
                    else:
                        ok = f['milestone'] == '0' and f['celebrate'] == f['best']
                    rig.check(f"soak pull {pulls} ({f['shown_rpm']} rpm): celebration", ok, line.text)
                    key = f['effect'] if f['celebrate'] == '1' else 'none'
                    celebrations[key] = celebrations.get(key, 0) + 1
            recorded += r.added is not None
            valid += r.valid
            if not r.valid or r.added is None:
                rig.check(f'soak pull {pulls} ({rpm:.0f} rpm): recorded', False, r.summary())
            elif abs(r.rpm - rpm) / rpm > 0.03:
                rig.check(f'soak pull {pulls}: rpm within 3%', False, r.summary(), severity='warn')
            q = (r.motion or {}).get('quality')
            qualities[q] = qualities.get(q, 0) + 1
            if q not in ('valid', None):
                rig.check(f'soak pull {pulls}: tilt replay', False, f'quality={q} ({r.summary()})', severity='warn')
            if q == 'Motion out of range':
                rig.check(f'soak pull {pulls}: never out of range', False, r.summary())
        elif action < 0.75:
            line = d.hil(f'set 2 {rng.choice((30, 40, 50))}', expect='HIL_SET', timeout=6)
            rig.check('soak Apply returns promptly', number(line.f.get('ms'), 1e9) < 3000, line.text, severity='warn')
            d.hil('home')
        elif action < 0.82:
            d.hil(f'gate {rng.choice((100, 300, 800))}')
        elif choices and action < 0.92:
            theme = rng.choice(choices)
            f, text = theme_request(rig, themes.request_line('select', theme))
            switches += 1
            if not text.startswith('THEME_OK'):
                rig.check(f'soak theme switch {switches} to {theme}', False, text)
            elif switches % 4 == 0:
                header, _ = theme_list(rig)
                rig.check(f'soak theme switch {switches}: showing {theme}', header.get('showing') == str(theme), str(header))
        time.sleep(rng.choice((0.5, 1, 2, 4, 8, 11, 15)))
    last = rig.counters()
    rig.check('soak: every pull recorded', recorded == pulls, f'{recorded}/{pulls} recorded, {valid} valid')
    heap0 = counter(first, 'HEAP_STATUS', 'internal_min_free')
    heap1 = counter(last, 'HEAP_STATUS', 'internal_min_free')
    rig.check('soak: internal heap low-water stable', heap1 > heap0 - 4096, f'{heap0} -> {heap1}', severity='warn')
    saves = [l.text for l in d.since(rig.scenario['start_line'], 'HISTORY_SAVE')]
    rig.check('soak: every history save ok', all(' ok=1' in s for s in saves), f'{len(saves)} saves')
    rig.note(f'motion qualities: {qualities}')
    rig.note(f"PERF {last.get('PERF')}")
    if milestone_mode:
        rig.note(f'celebrations: {celebrations}')
        rig.check('soak milestones: several milestones celebrated', sum(v for k, v in celebrations.items() if k != 'none') >= 5, str(celebrations))
        f, text = milestone_request(rig, milestones.request_line('reset'))
        rig.check('soak milestones: defaults restored', text.startswith('MILESTONE_OK'), text)
    if choices:
        rig.check('soak themes: switched during the soak', switches >= 5, f'{switches} switches')
        theme_request(rig, themes.request_line('select', choices[0]))
        rig.note(f'theme switches: {switches}; left on theme {choices[0]}')
    drain_history(rig)


def aligned(rig, label, seed=0):
    """One pull with a 383 dps scripted motion; True when its capture holds that motion."""
    motion = signals.launch_motion(seed=seed)
    r = rig.pull(signals.standard_pull(7000, label=label), motion)
    got = number((r.motion or {}).get('peak_gyro_dps'), 0)
    ok = r.motion is not None and abs(got - motion.peak_gyro_dps) <= 0.25 * motion.peak_gyro_dps
    rig.check(f'{label}: tilt replay aligned with the pull', ok,
              f"peak gyro {got:.0f} vs {motion.peak_gyro_dps:.0f} dps, quality={(r.motion or {}).get('quality')}")
    return ok


def timeline_window(rig, seconds):
    a = rig.counters()
    time.sleep(seconds)
    b = rig.counters()
    anchors = counter(b, 'IMU_FIFO_STATUS', 'anchors') - counter(a, 'IMU_FIFO_STATUS', 'anchors')
    return anchors, b.get('IMU_FIFO_STATUS', {}).get('period_us')


def imu_timeline(rig):
    """FIFO timestamp timeline under sensor-clock error and its recovery.

    The timeline stamps gyro frames from the FIFO length-read time with a
    phase-locked period. Captures are cut by host time, so a timeline that
    drifts away from the host clock silently captures the wrong motion.
    """
    settle(rig)
    d = rig.dev
    anchors, period = timeline_window(rig, 4)
    rig.check('nominal clock: no re-anchoring', anchors == 0, f'anchors +{anchors} period_us={period}')
    aligned(rig, 'nominal clock')
    # Identical 7,500 rpm marks from 100 to 292 ms. Delay the real DMA reader
    # over confirmation, then over gap publication. The input keeps converting.
    d.hil('idle 1800 0')
    d.upload_optical([1800] * 5000 + ([2400] * 200 + [1800] * 200) * 24 + [1800] * 8000)
    d.hil('opt buf')
    stamps = []
    backlogs = int(d.hil('optclock', expect='HIL_OPTCLOCK').f['backlogs'])
    for lag in (-1, 95, 285):
        rig.wait_ready(15)
        mark = d.mark()
        trigger = d.hil(f'pull 80 {lag}', expect='HIL_PULL')
        result = d.wait('LAUNCH_RESULT', 4, since=mark)
        recap = d.wait('MOTION_RESULT', 4, since=mark)
        clock = d.hil('optclock', expect='HIL_OPTCLOCK').f
        origin = int(trigger.f['start_us'])
        stamps.append((int(clock['start_us']) - origin, int(clock['end_us']) - origin))
        rig.check(f'DMA backlog {lag}: RPM and full recap', result and abs(number(result.f.get('peak_rpm'), 0) - 7500) < 80
                  and recap and recap.f.get('points') == '48', str(stamps[-1]))
        backlogs += int(lag >= 0)
        rig.check(f'DMA backlog {lag}: reader delay count', int(clock['backlogs']) == backlogs)
    rig.check('queued frames retain both burst timestamps within 2 ms',
              all(abs(value - stamps[0][j]) <= 2000 for pair in stamps[1:] for j, value in enumerate(pair)), str(stamps))
    rig.note(f"recap capture_max_us={d.status().get('MOTION_RING', {}).get('capture_max_us')}")
    for ppm in (10000, 20000, 30000, -10000, -20000, -30000):
        rig.idle_sources()  # resets faults; the IMU source stays virtual and continuous
        time.sleep(3)
        d.hil(f'fault drift {ppm}')
        time.sleep(15)
        anchors, period = timeline_window(rig, 5)
        rig.check(f'steady {ppm / 1e4:+.0f}% clock: locked (no re-anchoring)', anchors <= 1, f'anchors +{anchors} period_us={period}')
        aligned(rig, f'steady {ppm / 1e4:+.0f}% clock', seed=ppm % 97)
        d.hil('fault drift 0')
        time.sleep(10)
        anchors, period = timeline_window(rig, 5)
        rig.check(f'after {ppm / 1e4:+.0f}% clock returns to nominal: re-locks within 10 s', anchors <= 1,
                  f'anchors +{anchors} in 5 s, period_us={period}')
        aligned(rig, f'after {ppm / 1e4:+.0f}% clock returns to nominal', seed=ppm % 89)
        # A FIFO discard resets the timeline; use one so the next case starts clean.
        d.hil('fault overflow 1')
        time.sleep(2)
    for jitter in (2000, 4000):
        d.hil(f'fault jitter {jitter}')
        time.sleep(8)
        anchors, period = timeline_window(rig, 5)
        rig.check(f'length-read latency jitter {jitter} us: no re-anchoring', anchors <= 1, f'anchors +{anchors} period_us={period}')
        aligned(rig, f'length-read latency jitter {jitter} us')
        d.hil('fault jitter 0')
        d.hil('fault overflow 1')
        time.sleep(2)
    drain_history(rig)


def rearm(rig, seconds=(0.8, 1.2, 1.6, 2.0, 2.5, 3.0)):
    """A second pull starting `s` seconds after the first pull's marks stop.

    The detector needs one quiet second after a burst (REARM) before READY.
    Each pair is one generator program, so the spacing is exact. Then the same
    with a settings Apply 0.3 s after the first result (its checkpoint restarts
    the quiet second).
    """
    settle(rig)
    d = rig.dev
    for apply in (False, True):
        for gap in seconds:
            a = signals.standard_pull(6000, label='first')
            b = signals.standard_pull(9000, label='second')
            start_b = a.duration_ms + gap * 1000
            program = signals.sequence([(0, a), (start_b, b)])
            signals.program_optical(d, program)
            d.hil('imu const')
            start = d.mark()
            d.hil('pull 60', expect='HIL_PULL')
            first = d.wait('LAUNCH_RESULT', 4, since=start)
            if apply and first:
                time.sleep(0.3)
                d.hil('set 2 50', expect='HIL_SET', timeout=6)
                d.hil('home')
            second = d.wait(lambda l: l.text.startswith('LAUNCH_RESULT') and l.index != (first.index if first else -1),
                            start_b / 1000 + 4, since=start)
            label = f"second pull {gap:.1f} s after the first's marks stop" + (' (Apply between)' if apply else '')
            ok = second is not None and second.f.get('valid') == '1' and abs(number(second.f.get('peak_rpm'), 0) - 9000) < 300
            ext = [l.f.get('rearm_extensions') for l in d.since(start, 'RPM_STATUS')][-1:]
            rig.check(f'{label}: measured', ok, (second.text[:90] if second else 'no LAUNCH_RESULT') + f' rearm_extensions={ext}',
                      severity='warn' if gap < 1.5 else 'fail')
            time.sleep(4)
    d.hil('set 2 40', expect='HIL_SET', timeout=6)
    d.hil('home')
    drain_history(rig)


# --------------------------------------------------------------------------- stray bytes
# Lines only a state-changing USB letter prints (usb_command_guard.h): power
# off, sleep, a new session, settings/GPIO/5 V, IMU/storage tests, the recap
# demo, exports and screen dumps. K (backup), R (restore, validated) and the
# status letters p/P/C are allowed to run inside a burst.
STRAY_FORBIDDEN = ('POWER_KEY_TEST', 'POWER_SLEEP_TEST', 'POWER_OFF', 'SHAKE_SLEEP', 'HISTORY_SESSION',
                   'SETTING_APPLY', 'COMMAND_ERROR gpio', 'EXT_POWER', 'SHAKE_WAKE_CHECK', 'IMU_QUIET_TEST',
                   'HISTORY_CHECK', 'MOTION_CHECK', 'RECAP_DEMO', 'HISTORY_DEMO', 'HISTORY_EXPORT',
                   'MOTION_EXPORT', 'FLIGHT_EXPORT', 'RAW_BEGIN', 'SNAP ', 'THEME_')


# Each line transfer and the line that opens it (stray_bytes refuses a line in each).
REFUSED_TRANSFERS = (('R', 'RESTORE'), ('T\n', 'THEME'), ('U\n', 'MILESTONE'))
REFUSED_TRANSFERS += (('X\n', 'FX'),)


def stray_bytes(rig, bursts=12, size=2048, seed=17):
    """Random USB bytes with runs of the dangerous letters inside bursts.

    Bytes come as one write per burst (USB speed) with 100-300 ms pauses, like
    an upload gone wrong or a buggy updater. '!' is left out: HIL lines are a
    test-only parser. Asserts no power-off, sleep, setting, session, page or
    export action, and that the device stays up and answers. Then the rest of
    a line a transfer refused, and what a host sends after stalling a transfer
    past its timeout (stalled_transfers), run nothing.
    """
    settle(rig)
    d = rig.dev
    before = rig.counters()
    rng = random.Random(seed)
    letters = 'OSxgiaodhceQEqbnutyzvwjsLT'
    start = d.mark()
    for index in range(bursts):
        # Some bursts start or end on a dangerous letter; inside, runs of them,
        # and long-printing letters (P, K, p, C) right before one: a slow pass
        # once made the next byte look quiet (a stray 'n' after 'P').
        burst = bytearray(rng.choice(letters).encode() if index % 3 == 1 else b'')
        burst.append(0x80 | rng.randrange(128))
        while len(burst) < size:
            r = rng.random()
            if r < 0.01:
                burst += b'OOSSxxnnggaa\n' + rng.choice(letters).encode() + b'\n'
            elif r < 0.02:
                burst += rng.choice('PKpC').encode() + rng.choice(letters).encode() + b'\n'
            else:
                value = rng.randrange(256)
                burst.append(value if value != ord('!') else 0)
        if index % 3 == 2:
            burst += b'\n' + rng.choice(letters).encode()
        d.write(bytes(burst))
        time.sleep(rng.uniform(0.1, 0.3))
    d.write(b'\n')
    time.sleep(1.5)
    after = rig.counters()
    acted = [l.text for l in d.since(start) if l.text.startswith(STRAY_FORBIDDEN)]
    rig.check('no state-changing command ran', not acted, str(acted[:6]))
    for tag, key in (('SETTINGS_SAVE_STATUS', 'saves'), ('SETTINGS_SAVE_STATUS', 'pending'),
                     ('HISTORY_STATUS', 'session'), ('HISTORY_STATUS', 'records'), ('UI_STATUS', 'page'),
                     ('RPM_STATUS', 'launches')):
        b, a = before.get(tag, {}).get(key), after.get(tag, {}).get(key)
        rig.check(f'{tag} {key} unchanged', b == a, f'{b} -> {a}')
    rejected = [l.text for l in d.since(start, 'PERF')][-1:]
    rig.note(f'PERF after: {rejected}')
    # Begin a binary export while a periodic report is in flight.
    mark = d.mark()
    d.read_delay = 0.003
    try:
        head = d.wait('BLE_STATUS', 4, since=mark)
        shot = d.snapshot()
    finally:
        d.read_delay = 0.0
    rig.check('binary screen export during periodic status', head is not None and shot is not None and
              len(shot.data) == shot.width * shot.height * 2 and b'STATUS ' not in shot.data and b'PERF ' not in shot.data)
    # The rest of a line a transfer refused runs nothing, K and R included: an
    # R in a backup line 0.18 refused started another restore, which took the
    # commands after it. '*' is refused as a bad character.
    opened = ('RESTORE_READY', 'THEME_READY', 'MILESTONE_READY', 'FX_READY', 'BACKUP_BEGIN')
    for opener, tag in REFUSED_TRANSFERS:
        for rest in ('KR', 'X'):
            time.sleep(0.05)
            mark = d.mark()
            d.write(opener)
            if d.wait(lambda l: l.text.startswith(opened), 5, since=mark) is None:
                rig.check(f'{tag}: opens', False)
                continue
            mark = d.mark()
            d.write(f'QUJD*{rest}\n')
            error = d.wait(f'{tag}_ERROR', 5, since=mark)
            time.sleep(0.5)
            ran = [l.text for l in d.since(mark) if l.text.startswith(opened)]
            rig.check(f'{tag}: the rest of a refused line ("{rest}") runs nothing', error is not None and not ran,
                      (error.text if error else None, ran[:2]))
    time.sleep(0.05)
    mark = d.mark()
    d.write('L\n')
    rig.check('a command after the refused lines runs', d.wait('THEME_LIST_END', 5, since=mark) is not None)
    stalled_transfers(rig)


# What the letters that run at once print: a backup, a restore, the power log
# and the CPU power trace. `p` prints the status block, which the firmware
# also prints by itself: status_command_ran tells the two apart.
IMMEDIATE_OUTPUT = ('BACKUP_BEGIN', 'RESTORE_READY', 'POWER_LOG ', 'CPU_PM_TRACE')
# The firmware prints its status block this often while a host is attached,
# and never sooner after the last one; a `p` does not move that clock.
STATUS_PERIOD_S = 2.0


def status_command_ran(d, mark, written):
    """Whether a `p` ran after `mark` (taken just before a write that returned
    at monotonic time `written`). The periodic blocks are a period apart, so a command's
    block lies less than half a period from the periodic one before or after
    it: any block after `mark` closer than three quarters of a period to the
    block before it means a command printed one. Waits until a period and a
    quarter after the write, so the periodic block that follows is in."""
    deadline = written + 1.25 * STATUS_PERIOD_S
    while time.monotonic() < deadline:
        time.sleep(min(0.05, max(deadline - time.monotonic(), 0)))
    blocks = d.since(0, 'MOTION_CLIP')
    return any(later.index >= mark and later.t - earlier.t < 0.75 * STATUS_PERIOD_S
               for earlier, later in zip(blocks, blocks[1:]))
# A 96-character base64 line with K, R, C, p and P in every 12 characters.
STALLED_LINE = 'KRCpPQUJDRA0' * 8
TRANSFER_TIMEOUT_S = 15


def stalled_transfers(rig):
    """A host stalls past a transfer's 15 s timeout, then sends the rest.

    In 0.20.10 the timeout handed what the host sent next to the command
    parser: in its next base64 line each K exported a full backup and each R
    started a restore (a throttled background tab stalls this long). Each case
    opens a transfer, sends a whole line (the stall falls between lines, as
    when the site waits for each acknowledgement) or part of one, waits out
    the timeout and sends what that host would: nothing, its next line, that
    line in the site's 64-byte pieces 30 ms apart, several lines and "." at
    once (a host that does not wait per line), or the rest of its line, here
    a one-character "K". None may print a backup, restore, status, power log
    or CPU trace, or open a transfer. Then the next request runs: `p`, `T` or
    `L` as a line, the first thing after the timeout or after the resumed
    lines, or after an unfinished line the rig's bare `p`.

    The firmware prints the status block by itself every 2 s, so a status
    block alone proves nothing either way (on its first rig run one fell in a
    "runs nothing" window): status_command_ran tells a command's block from it.
    """
    d = rig.dev
    opened = IMMEDIATE_OUTPUT + ('THEME_READY', 'MILESTONE_READY', 'FX_READY')
    lines = (STALLED_LINE + '\n') * 2 + STALLED_LINE[:40] + '\n.\n'
    cases = (('R', 'RESTORE', 'QUJDRA==\n', None, 'p\n'),
             ('T\n', 'THEME', 'QUJD\n', None, 'T\n'),
             ('U\n', 'MILESTONE', 'QUJD\n', None, 'L\n'),
             ('R', 'RESTORE', 'QUJDRA==\n', 'line', 'L\n'),
             ('R', 'RESTORE', 'QUJDRA==\n', 'paced', 'L\n'),
             ('U\n', 'MILESTONE', 'QUJD\n', 'lines', 'L\n'),
             ('T\n', 'THEME', 'QUJD', 'tail', 'L\n'),
             ('U\n', 'MILESTONE', 'QUJD', None, 'p'))
    for opener, tag, sent, after, then in cases:
        name = f'stalled {tag} ({"inside a line" if not sent.endswith(chr(10)) else "between lines"}, then {after or "nothing"})'
        time.sleep(0.05)
        mark = d.mark()
        d.write(opener)
        if d.wait(f'{tag}_READY', 5, since=mark) is None:
            rig.check(f'{name}: opens', False)
            continue
        d.write(sent)
        mark = d.mark()
        timeout = d.wait(f'{tag}_ERROR', TRANSFER_TIMEOUT_S + 5, since=mark)
        rig.check(f'{name}: times out', timeout is not None and 'reason=timeout' in timeout.text,
                  timeout.text if timeout else None)
        time.sleep(1)
        mark = d.mark()
        if after == 'line':
            d.write(STALLED_LINE + '\n')
        elif after == 'paced':
            d.write(STALLED_LINE[:64])
            time.sleep(0.03)
            d.write(STALLED_LINE[64:] + '\n')
        elif after == 'lines':
            d.write(lines)
        elif after == 'tail':
            d.write('K\n' + STALLED_LINE + '\n')
        if after:
            status = status_command_ran(d, mark, time.monotonic())
            ran = [l.text for l in d.since(mark) if l.text.startswith(opened)] + ['a status block (p)'] * status
            rig.check(f'{name}: what the host sent after the timeout runs nothing', not ran, str(ran[:3]))
        if then == 'p':
            block = d.status()
            rig.check(f'{name}: then a bare p runs', 'MOTION_CLIP' in block, str(sorted(block)[:6]))
            continue
        time.sleep(0.05)
        mark = d.mark()
        d.write(then)
        if then == 'p\n':
            rig.check(f'{name}: then p runs', status_command_ran(d, mark, time.monotonic()))
            continue
        expect = {'T\n': 'THEME_READY', 'L\n': 'THEME_LIST_END'}[then]
        rig.check(f'{name}: then {then.strip()} runs', d.wait(expect, 5, since=mark) is not None)
        if then == 'T\n':
            mark = d.mark()
            d.write('.\n')  # close the empty request it opened
            d.wait(lambda l: l.text.startswith(('THEME_OK', 'THEME_ERROR')), 5, since=mark)


# ---- custom themes (USB L / T, theme_library.h)
HIL_THEME = ('HIL Navy', (0x0006, 0xffff, 0x5aeb, 0x2d7f, 0xfea0, 0xfda0, 0x07e0, 0xf800))
# Paper from fixtures/theme_vectors.json: a white background, every role readable.
LIGHT_THEME = ('HIL Paper', (0xffff, 0x0000, 0x738e, 0x001f, 0x0000, 0x9a00, 0x0400, 0xc000))


def theme_list(rig):
    d = rig.dev
    time.sleep(0.05)  # a guarded command starts after input quiet
    start = d.mark()
    d.write('L\n')
    end = d.wait('THEME_LIST_END', 5, since=start)
    if end is None:
        raise DeviceError('no THEME_LIST_END')
    return themes.parse_list(l.text for l in d.since(start))


def theme_request(rig, line):
    """One framed `T` request; returns the THEME_OK / THEME_ERROR fields and text."""
    d = rig.dev
    time.sleep(0.05)
    start = d.mark()
    d.write('T\n')
    if not d.wait('THEME_READY', 5, since=start):
        raise DeviceError('theme request not ready')
    mark = d.mark()
    d.write(line + '\n')
    reply = d.wait(lambda l: l.text.startswith(('THEME_CHUNK', 'THEME_ERROR')), 5, since=mark)
    if reply is None:
        raise DeviceError('no THEME_CHUNK')
    if reply.text.startswith('THEME_CHUNK'):
        mark = d.mark()
        d.write('.\n')
        reply = d.wait(lambda l: l.text.startswith(('THEME_OK', 'THEME_ERROR')), 8, since=mark)
        if reply is None:
            raise DeviceError('no THEME_OK/THEME_ERROR')
    return reply.f, reply.text


def main_screen(rig, name):
    """The main page's frame: background and RPM readout colors (RGB565)."""
    rig.dev.hil('home')
    time.sleep(0.4)
    snap = rig.dev.snapshot()
    if snap is None:
        raise DeviceError('no screen snapshot')
    rig.screenshot(name)
    def pixel(x, y):
        i = (y * snap.width + x) * 2
        return snap.data[i] << 8 | snap.data[i + 1]
    background = pixel(2, 120)
    readout = {pixel(x, y) for y in range(50, 95) for x in range(10, 125)} - {background}
    return background, readout


def reboot(rig):
    """A deliberate restart: wait for the new boot, then track it as the current one."""
    d = rig.dev
    start = d.mark()
    before = rig.boot_id
    d.hil('reboot', expect='HIL_REBOOT')
    return restarted(rig, start, before)


def restarted(rig, start, before):
    """After a restart from line `start` (a `!reboot`, or a restore's own): wait for
    the new boot, then track it as the current one; THEME_NOTICE lines since `start`."""
    d = rig.dev
    boot = d.wait('HIL_BOOT', 5, since=start)
    # Whether this boot's own lines (HIL_BOOT and the notices before it) were lost.
    rig.boot_lines_lost = boot is None
    if boot is None:
        # A reset can leave the USB link silent (2026-10-22): reopen the port and
        # ask for the new boot's id instead of waiting for its lost HIL_BOOT.
        reopened = d.reopen()
        status = rig.hil_boot() if reopened else {}
        rig.note(f'reboot: no HIL_BOOT in 5 s, port reopened={reopened} boot_id={status.get("boot_id")}')
        boot = status if status.get('boot_id') not in (None, before) else None
    rig.check('rebooted', boot is not None)
    # A HIL build reads the real (on the rig, floating) input from boot until the
    # host idles its sources: do that at once, or noise there can make a launch
    # (0.20.2 gate: 9,901 rpm, amplitude 134, 1.5 s after boot, shown as a recap).
    rig.idle_sources()
    time.sleep(1.5)
    rig.boot_id = rig.hil_boot().get('boot_id')
    rig.scenario['start_line'] = d.mark()
    settle(rig)
    return [l.text for l in d.since(start) if l.text.startswith('THEME_NOTICE')]


def snapped_before(d, start, prefix):
    """Whether the last screen snapshot since line `start` shows the screen from
    before the first line starting with `prefix`. The device sends the frame it
    had when it printed the SNAP header, and its loop draws nothing more until
    the 64,800 bytes are out; at USB speed they can outlast a second, so a line
    printed meanwhile arrives after the frame (0.21.1 gate, 2026-12-03: SNAP
    110 ms after the kept-back pull, READY 970 ms after it, a TOO SLOW frame)."""
    lines = d.since(start)
    header = next((line for line in reversed(lines) if line.text.startswith('SNAP ')), None)
    return header is not None and not any(line.text.startswith(prefix) for line in lines if line.index < header.index)


def check_boot_notice(rig, name, notices, want):
    """A notice the boot prints once, from the restart `restarted` just tracked.
    Boot lines before the port reopened can be lost: when the boot's HIL_BOOT was
    lost too, a missing notice is noted, not failed (the 0.21.1 gate's effect_set,
    2026-12-03). A wrong notice, or none from a boot whose lines arrived, fails;
    the scenario's state checks decide whether the boot took the record as damaged."""
    if not notices and getattr(rig, 'boot_lines_lost', False):
        rig.note(f'{name}: not seen, the boot\'s lines were lost with the USB link')
        return
    rig.check(name, any(want in n for n in notices), str(notices))


def effect_preview(rig, digit):
    """USB E<digit>: that effect on the latest pull's recap; the EFFECT_PREVIEW(_ERROR) line."""
    time.sleep(0.1)
    start = rig.dev.mark()
    rig.dev.write(f'E{digit}\n')
    return rig.dev.wait('EFFECT_PREVIEW', 5, since=start)


def custom_themes(rig):
    """Upload, list, select, reboot, delete and corrupt-record fallback of custom themes;
    low-contrast and light palettes accepted with warnings, a light one drawn under celebrations.

    Clears the device's custom themes: take a `K` backup first and restore it after.
    """
    settle(rig)
    name, roles = HIL_THEME
    theme_id = themes.BUILT_INS + 1
    f, text = theme_request(rig, themes.request_line('clear'))
    rig.check('clear: ok', text.startswith('THEME_OK') and f.get('op') == 'clear', text)
    black, readout = main_screen(rig, 'themes_0_default')
    rig.check('default: black background', black == 0x0000, f'{black:04x}')
    # Upload: a valid theme lands in its slot; checkpointed NVS write.
    start = rig.dev.mark()
    f, text = theme_request(rig, themes.request_line('put', 1, name, roles))
    rig.check('put: ok and valid', f.get('op') == 'put' and f.get('state') == 'valid', text)
    rig.check('put: one NVS write of the themes key', any('key=themes' in l.text for l in rig.dev.since(start, 'HIL_NVS')))
    header, slots = theme_list(rig)
    rig.check('list: slot 1 holds the theme', slots.get(1, {}).get('state') == 'valid' and slots[1]['name'] == name,
              str(slots.get(1)))
    rig.check('list: other slots empty', all(slots.get(i, {}).get('state') == 'empty' for i in (0, 2, 3)))
    rig.check('list: any colors accepted (colors=any)', header.get('colors') == 'any', str(header))
    # Refused uploads change nothing: only a malformed name or request is refused.
    f, text = theme_request(rig, themes.request_line('put', 2, ' Lead', roles))
    rig.check('name with a leading space refused', f.get('reason') == 'name', text)
    corrupt = bytearray(themes.request('put', 2, name, roles))
    corrupt[20] ^= 0x01
    f, text = theme_request(rig, base64.b64encode(bytes(corrupt)).decode())
    rig.check('corrupt upload refused', f.get('reason') == 'invalid_request', text)
    f, text = theme_request(rig, themes.request_line('select', themes.BUILT_INS + 2))
    rig.check('selecting an empty slot refused', f.get('reason') == 'unavailable', text)
    header, slots = theme_list(rig)
    rig.check('refusals left the library unchanged', slots.get(2, {}).get('state') == 'empty' and header.get('revision') == '1',
              str(header))
    # Low contrast is a warning, not a refusal.
    for grey, warning in ((0x4a49, 'low_contrast:text'), (0x2104, 'invisible:text')):
        unreadable = list(roles)
        unreadable[1] = grey  # grey text on navy
        f, text = theme_request(rig, themes.request_line('put', 2, 'Low Ink', unreadable))
        rig.check(f'{warning} accepted with its warning', f.get('state') == 'valid'
                  and f.get('warnings') == themes.warnings(unreadable) == warning, text)
    f, text = theme_request(rig, themes.request_line('delete', 2))
    rig.check('low-contrast theme deleted', f.get('state') == 'empty', text)
    # Select: the screen uses the theme at once and after a reboot.
    f, text = theme_request(rig, themes.request_line('select', theme_id))
    rig.check('select: ok', text.startswith('THEME_OK'), text)
    time.sleep(1.5)
    rig.check('select: saved', rig.dev.status().get('SETTINGS_SAVE_STATUS', {}).get('pending') == '0x000')
    background, readout = main_screen(rig, 'themes_1_custom')
    rig.check('custom: navy background', background == roles[0], f'{background:04x}')
    rig.check('custom: RPM in the number color', roles[4] in readout, str(sorted(f'{v:04x}' for v in readout)[:8]))
    notices = reboot(rig)
    rig.check('reboot: no theme notice', not notices, str(notices))
    header, slots = theme_list(rig)
    rig.check('reboot: selection and slot kept', header.get('selected') == str(theme_id) and header.get('showing') == str(theme_id)
              and slots.get(1, {}).get('state') == 'valid', str(header))
    background, readout = main_screen(rig, 'themes_2_after_reboot')
    rig.check('reboot: custom colors shown', background == roles[0] and roles[4] in readout, f'{background:04x}')
    # Settings Apply refuses a theme that is not there.
    line = rig.dev.hil(f'set 5 {themes.BUILT_INS + 3}', expect='HIL_SET')
    rig.check('Settings Apply refuses an empty slot', line.f.get('error') == '1', line.text)
    rig.dev.hil('home')
    # Delete the selected theme: the default returns and is saved.
    f, text = theme_request(rig, themes.request_line('delete', 1))
    rig.check('delete: ok', f.get('op') == 'delete' and f.get('state') == 'empty', text)
    time.sleep(1.5)
    header, _ = theme_list(rig)
    rig.check('delete: selection returns to the default', header.get('selected') == '0' and header.get('showing') == '0', str(header))
    background, _ = main_screen(rig, 'themes_3_deleted')
    rig.check('delete: black background', background == 0x0000, f'{background:04x}')
    # A damaged stored record: the default shows, the record is kept until cleared.
    theme_request(rig, themes.request_line('put', 1, name, roles))
    theme_request(rig, themes.request_line('select', theme_id))
    time.sleep(1.5)
    rig.check('corrupt record written', rig.dev.hil('themecorrupt', expect='HIL_OK').f.get('ok') == '1')
    notices = reboot(rig)
    check_boot_notice(rig, 'corrupt record: boot notice', notices, 'invalid_record_retained')
    header, slots = theme_list(rig)
    rig.check('corrupt record: unreadable, default shown', header.get('store') == 'unreadable' and header.get('showing') == '0'
              and header.get('selected') == str(theme_id), str(header))
    background, readout = main_screen(rig, 'themes_4_corrupt_fallback')
    rig.check('corrupt record: black background, white RPM', background == 0x0000 and 0xffff in readout, f'{background:04x}')
    f, text = theme_request(rig, themes.request_line('put', 0, name, roles))
    rig.check('corrupt record: uploads refused until cleared', f.get('reason') == 'store_unreadable', text)
    f, text = theme_request(rig, themes.request_line('clear'))
    rig.check('corrupt record: clear ok', text.startswith('THEME_OK'), text)
    f, text = theme_request(rig, themes.request_line('put', 0, name, roles))
    rig.check('after clear: upload ok', f.get('state') == 'valid', text)
    # A light palette: accepted with its warning, selected, drawn on Main and
    # under a celebration on the recap.
    light, light_roles = LIGHT_THEME
    f, text = theme_request(rig, themes.request_line('put', 2, light, light_roles))
    rig.check('light palette accepted with a light_background warning', f.get('state') == 'valid'
              and f.get('warnings') == themes.warnings(light_roles) == 'light_background', text)
    f, text = theme_request(rig, themes.request_line('select', themes.BUILT_INS + 2))
    rig.check('light palette selected', text.startswith('THEME_OK'), text)
    time.sleep(1.5)
    header, slots = theme_list(rig)
    rig.check('light palette in use', header.get('showing') == str(themes.BUILT_INS + 2) and slots.get(2, {}).get('name') == light,
              str(header))
    background, readout = main_screen(rig, 'themes_5_light_main')
    rig.check('light: white background, RPM in the number color', background == light_roles[0] and light_roles[4] in readout,
              f'{background:04x} {sorted(f"{v:04x}" for v in readout)[:8]}')
    for digit, effect in ((0, 'Orbit'), (7, 'Slash')):
        line = effect_preview(rig, digit)
        if line is not None and line.text.startswith('EFFECT_PREVIEW_ERROR'):
            # The reboots above cleared the latest pull: make a recap to celebrate on.
            r = rig.pull(signals.standard_pull(9000), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=50))
            rig.check_pull(r, tolerance=0.03)
            time.sleep(2.5)
            line = effect_preview(rig, digit)
        rig.check(f'light: {effect} preview started', line is not None and line.f.get('effect') == effect, line.text if line else 'none')
        time.sleep(0.5 if effect == 'Slash' else 0.35)
        snap = rig.dev.snapshot()
        rig.screenshot(f'themes_6_light_{effect.lower()}')
        colors = {snap.data[i] << 8 | snap.data[i + 1] for i in range(0, len(snap.data), 2)} if snap else set()
        # The recap draws its readout in the accent and its labels in muted.
        rig.check(f'light: {effect} frame keeps the background and the accent RPM readout',
                  light_roles[0] in colors and light_roles[3] in colors, f'{len(colors)} colors: {sorted(f"{c:04x}" for c in colors)[:6]}')
        time.sleep(2.0)
    rig.check('light: device alive after the celebrations', rig.check_alive())
    rig.dev.hil('home')
    # Leave no custom theme selected or stored.
    theme_request(rig, themes.request_line('clear'))
    theme_request(rig, themes.request_line('select', 0))
    time.sleep(1.5)
    header, _ = theme_list(rig)
    rig.check('clean end state', header.get('selected') == '0' and header.get('store') in ('empty', 'ok'), str(header))


# ---- RPM milestones (USB M / U, milestones.h)
def milestone_list(rig):
    d = rig.dev
    time.sleep(0.05)  # a guarded command starts after input quiet
    start = d.mark()
    d.write('M\n')
    if d.wait('MILESTONE_LIST_END', 5, since=start) is None:
        raise DeviceError('no MILESTONE_LIST_END')
    return milestones.parse_list(l.text for l in d.since(start))


def milestone_request(rig, line, paced=False):
    """One framed `U` request; returns the MILESTONE_OK / MILESTONE_ERROR fields and text.
    `paced` sends the line in 64-byte pieces 30 ms apart, as beywatch does: firmware
    up to 0.18.0 reads USB into a 256-byte queue that drops the end of a longer burst."""
    d = rig.dev
    time.sleep(0.05)
    start = d.mark()
    d.write('U\n')
    if not d.wait('MILESTONE_READY', 5, since=start):
        raise DeviceError('milestone request not ready')
    mark = d.mark()
    data = (line + '\n').encode()
    if paced:
        for at in range(0, len(data), 64):
            if at:
                time.sleep(0.03)
            d.write(data[at:at + 64])
    else:
        d.write(data)
    reply = d.wait(lambda l: l.text.startswith(('MILESTONE_CHUNK', 'MILESTONE_ERROR')), 5, since=mark)
    if reply is None:
        raise DeviceError('no MILESTONE_CHUNK')
    if reply.text.startswith('MILESTONE_CHUNK'):
        mark = d.mark()
        d.write('.\n')
        reply = d.wait(lambda l: l.text.startswith(('MILESTONE_OK', 'MILESTONE_ERROR')), 8, since=mark)
        if reply is None:
            raise DeviceError('no MILESTONE_OK/MILESTONE_ERROR')
    return reply.f, reply.text



def request_burst(rig):
    """A v3 milestone request (312 characters) written in one burst arrives whole.
    Tools send each request line in one write; 0.18.0's production RX queue (256
    bytes) lost its end while HIL builds, with a larger queue, passed
    (2026-10-23). The HIL build now has production's USB configuration
    (check_usb_config), so this is what a customer's unit receives. The unit's
    own table is sent back unchanged, unless it names an added effect: a new
    table may name only one installed now, and a stored one keeps slots deleted
    since (a gate's loaded rollback leaves such a row), so the default table
    goes instead."""
    settle(rig)
    header, rows = milestone_list(rig)
    added = [e for _, row in rows for e in (row if isinstance(row, tuple) else (row,)) if not isinstance(e, str)]
    if added:
        rig.note(f'request_burst: the table names added effects {added}; sending the default table')
        rows = list(milestones.DEFAULTS)
    table = [(rpm, list(e) if isinstance(e, tuple) else e) for rpm, e in rows]
    line = milestones.request_line('set', header.get('mode', 'best'), table, version=3)
    rig.check('a v3 request is one 312-character line', len(line) == 312, str(len(line)))
    f, text = milestone_request(rig, line)  # the whole line in one write
    after_header, after = milestone_list(rig)
    rig.check('a v3 request sent in one burst is received and saved', text.startswith('MILESTONE_OK') and after == rows,
              f'{text} rows={after}')


def celebrated_pull(rig, rpm, rows, best_effect, screenshot=None, seed=0, expect_pick=None):
    """One pull; checks its CELEBRATION against the rule for the device's own RPM, and that the effect starts."""
    d = rig.dev
    start = d.mark()
    r = rig.pull(signals.standard_pull(rpm), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=40 + seed))
    rig.check_pull(r, tolerance=0.03)
    line = d.wait('CELEBRATION', 2, since=start)
    rig.check(f'{rpm} rpm: celebration decided', line is not None)
    if line is None:
        return None
    f = line.f
    show, milestone, effect = milestones.decide(f['mode'], rows, f['valid'] == '1', int(f['shown_rpm']), f['best'] == '1', best_effect)
    # A pool plays one of its effects: the one the device announced as the row's next pick.
    pooled = isinstance(effect, tuple)
    expected = (expect_pick or effect) if pooled else effect
    rig.check(f"{rpm} rpm ({f['shown_rpm']} shown, {f['mode']}, best={f['best']}): "
              f"{expected if show else 'nothing'}{f' at {milestone}' if milestone else ''}",
              f['celebrate'] == str(int(show)) and int(f['milestone']) == milestone and
              (f['effect'] in effect and (expect_pick is None or f['effect'] == expect_pick) if pooled and show else f['effect'] == (effect if show else 'none')),
              line.text)
    effect = f['effect'] if pooled and show else effect
    started = d.wait(lambda l: l.text.startswith('CELEBRATION_START') and l.f.get('launch') == f['launch'], 3, since=line.index)
    moves = show and effect != 'Off'
    rig.check(f"{rpm} rpm: {'the effect starts' if moves else 'no effect starts'}",
              (started is not None) == show and (not started or started.f.get('effect') == effect), started.text if started else 'none')
    if started and screenshot:
        time.sleep(0.5 if effect == 'Slash' else 0.35)
        rig.screenshot(screenshot)
    # Effects run about 5 s and the recap holds 1 s after; let both finish.
    time.sleep(6.5)
    return f


def rpm_milestones(rig):
    """Celebrate modes and the milestone table: pulls at 8.5k, 9k, 12.3k and 15.5k RPM
    play the right effect or none; Settings changes the mode; upload, refused
    requests, reboot and a damaged record falling back to the defaults.

    Leaves the device on the default mode and table, and sets Best effect to
    Orbit: take a `K` backup first and restore it after.
    """
    settle(rig)
    d = rig.dev
    f, text = milestone_request(rig, milestones.request_line('reset'))
    rig.check('reset to the defaults', text.startswith('MILESTONE_OK'), text)
    header, rows = milestone_list(rig)
    rig.check(f'defaults: {milestones.DEFAULT_MODE}, 9K..15K, Slash on top', header.get('mode') == milestones.DEFAULT_MODE and header.get('default') == '1'
              and rows == milestones.DEFAULTS, str((header, rows)))
    # A fixed Best effect, so a new best's effect is known.
    line = d.hil('set 6 0', expect='HIL_SET', timeout=6)
    rig.check('Best effect Orbit applied', line.f.get('error') == '0', line.text)
    d.hil('home')
    # Milestones only: the table decides, pull by pull.
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', milestones.DEFAULTS))
    rig.check('upload: Milestones with the default table', text.startswith('MILESTONE_OK') and f.get('mode') == 'milestones', text)
    for i, rpm in enumerate((8500, 9000, 12300, 15500)):
        celebrated_pull(rig, rpm, milestones.DEFAULTS, 'Orbit', screenshot=f'milestones_{rpm}' if rpm >= 12000 else None, seed=i)
    # Settings (the device's own Apply path): New best ignores the table, Both combines.
    for mode, value in (('best', 0), ('both', 2)):
        line = d.hil(f'set 7 {value}', expect='HIL_SET', timeout=6)
        rig.check(f'Celebrate {mode} applied on the device', line.f.get('error') == '0', line.text)
        d.hil('home')
        time.sleep(1.5)
        header, _ = milestone_list(rig)
        rig.check(f'Celebrate {mode} saved', header.get('mode') == mode, str(header))
        for i, rpm in enumerate((12300, 15500)):
            celebrated_pull(rig, rpm, milestones.DEFAULTS, 'Orbit', seed=10 + value * 3 + i)
    rig.check('settings saved', d.status().get('SETTINGS_SAVE_STATUS', {}).get('pending') == '0x000')
    # A custom table survives a reboot.
    table = [(8000, 'Orbit'), (12000, 'Lightning'), (15000, 'Slash')]
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', table))
    rig.check('upload: a three-row table', text.startswith('MILESTONE_OK') and f.get('rows') == '3', text)
    drain_history(rig)  # the pulls so far reach flash before the restart
    reboot(rig)
    header, rows = milestone_list(rig)
    rig.check('reboot: mode and table kept', header.get('mode') == 'milestones' and rows == table and header.get('store') == 'ok', str((header, rows)))
    celebrated_pull(rig, 12300, table, 'Orbit', seed=20)
    # Refused requests change nothing.
    revision = header.get('revision')
    bad = milestones.request('set', 'milestones', [(9000, 'Orbit'), (9000, 'Slash')])
    f, text = milestone_request(rig, base64.b64encode(bad).decode())
    rig.check('two rows at one RPM refused', f.get('reason') == 'invalid_table' and f.get('problem') == 'order' and f.get('row') == '1', text)
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', [(999, 'Orbit')]))
    rig.check('999 RPM refused', f.get('problem') == 'range', text)
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', [(9000, 'Random')]))
    rig.check('Random refused as a row effect', f.get('problem') == 'effect', text)
    corrupt = bytearray(milestones.request('set', 'both', table))
    corrupt[14] ^= 1
    f, text = milestone_request(rig, base64.b64encode(bytes(corrupt)).decode())
    rig.check('corrupt request refused', f.get('reason') == 'invalid_request', text)
    header, rows = milestone_list(rig)
    rig.check('refusals left the table unchanged', rows == table and header.get('revision') == revision, str(header))
    # The 0.16 effects play from a milestone like the first six; ids past the
    # firmware's last effect are refused.
    rig.check('the listing reports every effect id', header.get('effects') == str(len(milestones.EFFECTS)), str(header))
    newer = [(9000, 'Tidal'), (12000, 'Eclipse'), (15000, 'Bloom')]
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', newer))
    rig.check('upload: a table of 0.16 effects', text.startswith('MILESTONE_OK'), text)
    for i, rpm in enumerate((9500, 12300, 15500)):
        celebrated_pull(rig, rpm, newer, 'Orbit', seed=30 + i)
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', [(9000, len(milestones.EFFECTS))]))
    rig.check('an effect id past the last refused', f.get('problem') == 'effect', text)
    # An effect pool: each pull at the row plays its announced next pick, never
    # the same effect twice in a row while the pool has another.
    pool = ['Tidal', 'Frost', 'Bloom']
    pooled = [(9000, 'Sparkles'), (12000, pool), (15000, 'Slash')]
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', pooled))
    rig.check('upload: a three-effect pool', text.startswith('MILESTONE_OK'), text)
    header, rows = milestone_list(rig)
    rig.check('the listing reports version 3 and the pool', header.get('version') == '3' and rows[1] == (12000, tuple(pool)), str((header, rows)))
    played = []
    for i in range(4):
        header, _ = milestone_list(rig)
        announced = header['next'][1]
        f = celebrated_pull(rig, 12300, pooled, 'Orbit', seed=40 + i, expect_pick=announced)
        played.append(f['effect'] if f else None)
    rig.check('pool: never the same effect twice in a row', all(a != b for a, b in zip(played, played[1:])) and None not in played, str(played))
    # 0.18: a pool holding effects past value 63 (the 128-bit pool), saved,
    # listed and played; and 0.16's and 0.17's request format still applies.
    wide_pool = ['Volley', 'Starfall', 'Sharkfin']
    wide = [(9000, 'Haymaker'), (12000, wide_pool), (15000, 'Meadow')]
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', wide))
    header, rows = milestone_list(rig)
    rig.check('upload: a pool past value 63', text.startswith('MILESTONE_OK') and rows == [(9000, 'Haymaker'), (12000, tuple(wide_pool)), (15000, 'Meadow')], str((text, rows)))
    for i in range(3):
        header, _ = milestone_list(rig)
        celebrated_pull(rig, 12300, wide, 'Orbit', seed=70 + i, expect_pick=header['next'][1])
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', pooled, version=2))
    header, rows = milestone_list(rig)
    rig.check('a v2 (0.16, 0.17) request still applies', text.startswith('MILESTONE_OK') and rows[1] == (12000, tuple(pool)), str((text, rows)))
    # A custom ladder: twelve rows every 500 RPM from 9,000, a different effect each.
    ladder = [(9000 + 500 * i, milestones.EFFECTS[milestones.DRAWN[i % len(milestones.DRAWN)]]) for i in range(12)]
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', ladder))
    header, rows = milestone_list(rig)
    rig.check('upload: a twelve-row 500 RPM ladder', text.startswith('MILESTONE_OK') and rows == ladder and header.get('max_rows') == '12', str((text, rows)))
    saved_level = d.status()['SOUND_STATUS']['level']
    try:
        extra = milestones.DRAWN[12]
        d.hil(f'set 6 {extra}', expect='HIL_SET')
        d.hil('set 7 2', expect='HIL_SET')
        d.hil('set 8 1', expect='HIL_SET')
        wanted = {name for _, name in ladder} | {milestones.EFFECTS[extra]}
        deadline = time.monotonic() + 60
        while True:
            warm = d.status().get('SOUND_STATUS', {})
            if set(warm.get('rendered', '').split(',')) == wanted or time.monotonic() >= deadline:
                break
            time.sleep(0.5)
        rig.check('Both keeps twelve row clips and the independent Best', set(warm.get('rendered', '').split(',')) == wanted, str(warm))
        time.sleep(2)
        after = d.status()
        rig.check('no more evictions after warming', warm.get('buffers') == '13' and
                  after.get('SOUND_STATUS', {}).get('evictions') == warm.get('evictions'), str(warm))
        rig.note(f"thirteen clips: psram_free={after.get('HEAP_STATUS', {}).get('psram_free')}")
    finally:
        d.hil(f'set 8 {("Off", "Low", "High").index(saved_level)}', expect='HIL_SET')
        d.hil('set 6 0', expect='HIL_SET')
        d.hil('set 7 1', expect='HIL_SET')
        d.hil('home')
    for i, rpm in enumerate((9250, 11800, 14700)):
        celebrated_pull(rig, rpm, ladder, 'Orbit', seed=50 + i)
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', ladder + [(15500, 'Slash')]))
    rig.check('a thirteenth row refused', f.get('problem') == 'count', text)
    # 0.15's request format still works for a table it can hold.
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', table, version=1))
    rig.check('a v1 (0.15) request still applies', text.startswith('MILESTONE_OK'), text)
    header, rows = milestone_list(rig)
    rig.check('three-row table back', rows == table, str(rows))
    header, rows = milestone_list(rig)
    revision = header.get('revision')
    # A damaged record: the defaults show until the next change replaces it.
    drain_history(rig)
    rig.check('record damaged', d.hil('milecorrupt', expect='HIL_OK').f.get('ok') == '1')
    start = d.mark()
    reboot(rig)
    notices = [l.text for l in d.since(start) if l.text.startswith('MILESTONE_NOTICE')]
    check_boot_notice(rig, 'damaged record: boot notice', notices, 'invalid_record_using_defaults')
    header, rows = milestone_list(rig)
    rig.check('damaged record: defaults shown', header.get('store') == 'damaged' and header.get('mode') == milestones.DEFAULT_MODE
              and rows == milestones.DEFAULTS, str((header, rows)))
    celebrated_pull(rig, 15500, milestones.DEFAULTS, 'Orbit', seed=21)
    f, text = milestone_request(rig, milestones.request_line('reset'))
    header, rows = milestone_list(rig)
    rig.check('damaged record replaced by a reset', text.startswith('MILESTONE_OK') and header.get('store') == 'ok'
              and header.get('default') == '1', str(header))
    drain_history(rig)
    reboot(rig)
    header, _ = milestone_list(rig)
    rig.check('clean end state', header.get('store') == 'ok' and header.get('mode') == milestones.DEFAULT_MODE, str(header))
    drain_history(rig)


# ---- The effect set (USB M / U op 3, effect_set.h)
def effect_set_state(rig):
    """MILESTONE_LIST's effect set fields: (offered IDs, store, default flag, header)."""
    header, _ = milestone_list(rig)
    return milestones.effect_ids(header.get('effect_set', '0')), header.get('effect_set_store'), header.get('effect_set_default'), header


def cycle(rig, presses):
    """!cycle: the Best effect editor through the real controls; (start, [drafts])."""
    line = rig.dev.hil(f'cycle {presses}', expect='HIL_CYCLE', timeout=6)
    values = line.f.get('values', '')
    return int(line.f.get('start', -1)), [int(v) for v in values.split(',') if v]


def expected_cycle(start, offered, presses):
    out, effect = [], start
    for _ in range(presses):
        effect = milestones.next_choice(effect, offered)
        out.append(effect)
    return out


def check_cycle(rig, label, offered, presses=None):
    presses = presses or len(offered) + 3
    start, values = cycle(rig, presses)
    want = expected_cycle(start, offered, presses)
    allowed = set(offered) | {milestones.EFFECTS.index('Off'), milestones.EFFECTS.index('Random')}
    rig.check(f'{label}: the Best effect editor visits only offered effects, in Settings order',
              values == want and set(values) <= allowed, f'start={start} values={values} expected={want}')
    return start, values


def effect_set(rig):
    """The web-picked effect set: upload over U op 3, the M fields, the Best
    effect editor's cycle through the real controls, Random picks (USB E
    previews and pulls) staying in the set, refused requests, a reboot, a
    damaged record falling back to the default and the reset to it.

    Leaves the default set and Best effect Orbit: take a `K` backup first and restore it after.
    """
    settle(rig)
    d = rig.dev
    names = milestones.EFFECTS
    f, text = milestone_request(rig, milestones.effect_set_line(mask=milestones.effect_mask(milestones.DEFAULT_EFFECT_SET)))
    rig.check('start from the default set', text.startswith('MILESTONE_OK') and f.get('op') == 'set_effects', text)
    offered, store, default, header = effect_set_state(rig)
    rig.check('M reports the default set', offered == milestones.DEFAULT_EFFECT_SET and store == 'ok' and default == '1', str(header))
    check_cycle(rig, 'default set', milestones.DEFAULT_EFFECT_SET)
    # A picked set: Slash, Tidal and two anime effects.
    mine = frozenset(names.index(n) for n in ('Slash', 'Tidal', 'Crimson', 'Ravage'))
    f, text = milestone_request(rig, milestones.effect_set_line(mine))
    rig.check('upload: four effects', text.startswith('MILESTONE_OK') and f.get('op') == 'set_effects' and f.get('effects') == '4', text)
    offered, store, default, header = effect_set_state(rig)
    rig.check('M reports the picked set', offered == mine and store == 'ok' and default == '0', str(header))
    # Random first: the cycle from Random.
    line = d.hil('set 6 6', expect='HIL_SET', timeout=6)
    rig.check('Best effect Random applied', line.f.get('error') == '0', line.text)
    d.hil('home')
    start, _ = check_cycle(rig, 'picked set from Random', mine)
    rig.check('the editor opens on Random', start == names.index('Random'), str(start))
    # A saved effect outside the set stays selected; B continues from its position.
    line = d.hil('set 6 0', expect='HIL_SET', timeout=6)
    rig.check('Best effect Orbit (not offered) still applies', line.f.get('error') == '0', line.text)
    d.hil('home')
    start, values = check_cycle(rig, 'picked set from Orbit', mine, 3)
    rig.check('the editor opens on Orbit and steps to Slash', start == 0 and values[:1] == [names.index('Slash')], f'{start} {values}')
    line = d.hil('set 6 6', expect='HIL_SET', timeout=6)
    d.hil('home')
    # Random's picks stay in the set: USB E previews take the real pick path
    # (celebrationEffect, then the next pick at the first frame).
    r = rig.pull(signals.standard_pull(9000), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=70))
    rig.check_pull(r, tolerance=0.03)
    time.sleep(3.0)
    picks = []
    for i in range(16):
        time.sleep(0.1)
        start = d.mark()
        d.write('E\n')
        line = d.wait('EFFECT_PREVIEW', 5, since=start)
        if line is not None:
            picks.append(line.f.get('effect'))
        time.sleep(0.6)
    rig.check('Random previews: every pick offered', len(picks) == 16 and all(p in names and names.index(p) in mine for p in picks), str(picks))
    rig.check('Random previews: never the same twice running', all(a != b for a, b in zip(picks, picks[1:])), str(picks))
    rig.check('Random previews: the whole set over 16 picks', {names.index(p) for p in picks if p in names} == mine, str(picks), severity='warn')
    time.sleep(3.0)
    # New best only: under Both (the default) these pulls would play the 15K milestone instead.
    f, text = milestone_request(rig, milestones.request_line('set', 'best', milestones.DEFAULTS))
    rig.check('Celebrate New best for the best pulls', text.startswith('MILESTONE_OK') and f.get('mode') == 'best', text)
    # Pulls: each new best plays an offered effect. The bests start cleared, as
    # on a new unit, so the first pull seeds them and every later one beats them
    # (the 0.20.1 gate's rig held a 29,000 rpm best from a sweep: no new best).
    line = d.hil('bests clear', expect='HIL_OK bests')
    rig.check('bests cleared', line is not None and line.f.get('standard_three') == '0.0' and line.f.get('standard_single') == '0.0', line.text if line else 'none')
    bests = []
    for i, rpm in enumerate((16000, 17500, 19000, 20500, 22000, 23500)):
        start = d.mark()
        r = rig.pull(signals.standard_pull(rpm), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=72 + i))
        rig.check_pull(r, tolerance=0.03)
        line = d.wait('CELEBRATION', 2, since=start)
        if line is not None and line.f.get('best') == '1':
            bests.append(line.f.get('effect'))
        time.sleep(3.0)
    rig.check('pulls: every new best plays an offered effect', all(b in names and names.index(b) in mine for b in bests), str(bests))
    rig.check('pulls: every pull after the first is a new best', len(bests) == 5, str(bests))
    # A milestone may still play an effect outside the set.
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', [(9000, 'Bloom')]))
    rig.check('a milestone row may name an effect outside the set', text.startswith('MILESTONE_OK'), text)
    f, text = milestone_request(rig, milestones.request_line('reset'))
    # Refused requests change nothing.
    for label, line, want in (('an empty set', milestones.effect_set_line(mask=0), ('invalid_effects', 'empty', None)),
                              ('Off', milestones.effect_set_line(mine | {names.index('Off')}), ('invalid_effects', 'effect', '5')),
                              ('Random', milestones.effect_set_line(mask=1 << names.index('Random')), ('invalid_effects', 'effect', '6')),
                              ('an id past the last', milestones.effect_set_line(mask=1 << len(names)), ('invalid_effects', 'effect', str(len(names))))):
        f, text = milestone_request(rig, line)
        rig.check(f'{label} refused', f.get('reason') == want[0] and f.get('problem') == want[1] and (want[2] is None or f.get('effect') == want[2]), text)
    corrupt = bytearray(milestones.effect_set_request(mine))
    corrupt[9] ^= 1
    f, text = milestone_request(rig, base64.b64encode(bytes(corrupt)).decode())
    rig.check('corrupt request refused', f.get('reason') == 'invalid_request', text)
    offered, store, default, header = effect_set_state(rig)
    rig.check('refusals left the set unchanged', offered == mine and store == 'ok', str(header))
    # Reboot: the set is kept.
    drain_history(rig)
    reboot(rig)
    offered, store, default, header = effect_set_state(rig)
    rig.check('reboot: the set kept', offered == mine and store == 'ok' and default == '0', str(header))
    check_cycle(rig, 'after reboot', mine)
    # A damaged record: the default set until the next change replaces it.
    drain_history(rig)
    rig.check('record damaged', d.hil('esetcorrupt', expect='HIL_OK').f.get('ok') == '1')
    start = d.mark()
    reboot(rig)
    notices = [l.text for l in d.since(start) if l.text.startswith('EFFECT_SET_NOTICE')]
    check_boot_notice(rig, 'damaged record: boot notice', notices, 'invalid_record_using_defaults')
    offered, store, default, header = effect_set_state(rig)
    rig.check('damaged record: the default set offered', offered == milestones.DEFAULT_EFFECT_SET and store == 'damaged' and default == '1', str(header))
    check_cycle(rig, 'damaged record', milestones.DEFAULT_EFFECT_SET)
    # The reset to the default replaces it.
    f, text = milestone_request(rig, milestones.effect_set_line(mask=milestones.effect_mask(milestones.DEFAULT_EFFECT_SET)))
    offered, store, default, header = effect_set_state(rig)
    rig.check('damaged record replaced by the default set', text.startswith('MILESTONE_OK') and store == 'ok' and default == '1', str(header))
    line = d.hil('set 6 0', expect='HIL_SET', timeout=6)
    d.hil('home')
    drain_history(rig)
    reboot(rig)
    offered, store, default, header = effect_set_state(rig)
    rig.check('clean end state', offered == milestones.DEFAULT_EFFECT_SET and store == 'ok' and default == '1', str(header))
    drain_history(rig)


# Every drawn effect by its stored value (USB E<id>), with the moment its
# mid-effect screenshot is taken. Orbit, Flames, Shockwave and Lightning
# measured 9.4-12 ms before 0.15 and stay warnings until they are reworked;
# every other effect must keep within the 10 ms budget.
EFFECTS = ((0, 'Orbit', .35), (1, 'Flames', .35), (2, 'Sparkles', .35), (3, 'Shockwave', .35), (4, 'Lightning', .35),
           (7, 'Slash', .5), (8, 'Tidal', .8), (9, 'Frost', 1.0), (10, 'Gale', .6), (11, 'Eclipse', 1.1),
           (12, 'Radiance', .75), (13, 'Spin', 1.3), (14, 'Storm', 1.6), (15, 'Quickdraw', 1.0), (16, 'Leaves', 1.15),
           (17, 'Bloom', 1.35),
           # 0.17's anime-inspired sets.
           (18, 'Crimson', 1.1), (19, 'Bulwark', 1.1), (20, 'Crux', 0.8), (21, 'Klaxon', 0.5), (22, 'Prism', 1.0),
           (23, 'Sunwheel', 1.05), (24, 'Torrent', 1.1), (25, 'Blitz', 0.85), (26, 'Tigerclaw', 0.85), (27, 'Butterfly', 1.25),
           (28, 'Birdsong', 1.05), (29, 'Spiral', 1.65), (30, 'Pinwheel', 1.35), (31, 'Overdrive', 1.0), (32, 'Summon', 1.15),
           (33, 'Breach', 1.45), (34, 'Bladework', 1.05), (35, 'Moonpetal', 1.3), (36, 'Barrage', 1.55), (37, 'Glitch', 0.8),
           (38, 'Rupture', 0.7), (39, 'Boundless', 1.05), (40, 'Precision', 1.15), (41, 'Umbra', 1.3), (42, 'Ravage', 1.55),
           # 0.18's six sets.
           (43, 'Haymaker', 1.0), (44, 'Palms', 1.0), (45, 'Elastic', 1.0), (46, 'Chains', 1.0), (47, 'Waterleaf', 1.0),
           (48, 'Transmute', 1.0), (49, 'Ignition', 1.0), (50, 'Spires', 1.0), (51, 'Gate', 1.0), (52, 'Fracture', 1.0),
           (53, 'Timestop', 1.0), (54, 'Zipper', 1.0), (55, 'Rush', 1.0), (56, 'Menace', 1.0), (57, 'Sequel', 1.0),
           (58, 'Swordland', 1.0), (59, 'Treasury', 1.0), (60, 'Sunblade', 1.0), (61, 'Aegis', 1.0), (62, 'Trace', 1.0),
           (63, 'Volley', 1.0), (64, 'Starfall', 1.0), (65, 'Mimic', 1.0), (66, 'Scales', 1.0), (67, 'Meadow', 1.0),
           (68, 'Rev', 1.0), (69, 'Hammer', 1.0), (70, 'Foxbite', 1.0), (71, 'Detonate', 1.0), (72, 'Sharkfin', 1.0),
           (73, 'Slingshot', 1.0), (74, 'Presence', 1.0), (75, 'Threefold', 1.0), (76, 'Banner', 1.0), (77, 'Vapor', 1.0),
           (78, 'Crescent', 1.0), (79, 'Release', 1.0), (80, 'Petalfall', 1.0), (81, 'Mask', 1.0), (82, 'Blink', 1.0))
KNOWN_SLOW_EFFECTS = {'Orbit', 'Flames', 'Shockwave', 'Lightning'}


# The default effect set: every drawn effect below Crimson (value 18), 0.16's sixteen.
DEFAULT_SET_MASK = sum(1 << i for i in range(18) if milestones.EFFECTS[i] not in ('Off', 'Random'))


HISTORY_RECORDS = 128  # the history's capacity


def fill_history(rig, full=HISTORY_RECORDS):
    """Pulls until the history holds `full` records; returns the count it reached.

    nvs_tight needs a full history and used to count on the scenarios before
    it for one. In HIL all they leave it full, but a resumed gate
    (release_gate.py --resume) starts after them: the 0.20.9 gate's resume ran
    nvs_tight on 107 records and failed on that alone. A history that is
    already full costs one status read."""
    def records():
        return int(number(rig.dev.status().get('HISTORY_STATUS', {}).get('records'), 0))
    have = records()
    for i in range(full):
        if have >= full:
            break
        r = rig.pull(signals.standard_pull(6000 + 250 * (i % 16), label=f'history fill {i + 1}'), signals.launch_motion(seed=300 + i))
        rig.check_pull(r, tolerance=0.03)
        drain_history(rig)
        after = records()
        if after <= have:
            break  # a pull that adds nothing will not fill it: the caller's check says so
        have = after
    return have


def nvs_tight(rig, delays_ms=(-150, 0, 100, 250, 380)):
    """NVS at the reserve edge (NvsBudget::RESERVE_ENTRIES): a full history,
    a twelve-row table of every effect and an effect set in both slots, 0.15's
    table in both of its slots, then `!nvsfill` filler up to the edge, 87 +
    10 free entries. A first custom theme (8 entries more) is refused there
    for space; a table rewrite in place is not, nor is Shake to wake's first
    record (0.20.2), a setting. History saves must stay at
    their normal latency and within the 400 ms an automatic checkpoint may
    stop the ADC (history_checkpoint.h), pulls around natural history writes
    must be reported and recorded, and history_save_pull's slowed-write pulls
    must still count.

    Ends with no filler, the themes cleared, the default table and set, and
    0.15's keys removed; take a `K` backup first and restore it after.
    """
    settle(rig)
    d = rig.dev
    name, roles = HIL_THEME
    edge = 87 + 10  # NvsBudget::RESERVE_ENTRIES
    f, text = theme_request(rig, themes.request_line('clear'))
    rig.check('themes cleared', text.startswith('THEME_OK'), text)
    d.hil('nvsfill 0', expect='HIL_OK nvsfill')
    every = [e for e in milestones.EFFECTS if e not in ('Off', 'Random')]
    rows = [(8000 + 1500 * i, every) for i in range(milestones.MAX_ROWS)]
    for mode in ('both', 'milestones'):  # two saves: both slots written
        f, text = milestone_request(rig, milestones.request_line('set', mode, rows))
        rig.check(f'twelve rows of every effect saved ({mode})', text.startswith('MILESTONE_OK'), text)
    for effects in (every, every[:-1]):
        f, text = milestone_request(rig, milestones.effect_set_line(effects))
        rig.check(f'effect set of {len(effects)} saved', text.startswith('MILESTONE_OK'), text)
    line = d.hil('legacytable write', expect='HIL_OK legacytable')
    rig.check("0.15's table in both of its slots", line is not None and line.f.get('ok') == '1', line.text if line else 'none')
    records = fill_history(rig)
    rig.check('a full history (128 records)', records == HISTORY_RECORDS, str(records))
    free = int(number(d.status().get('NVS_STATUS', {}).get('available_entries'), -1))
    rig.note(f'records in place, before filler: available_entries={free}')
    # Blob overhead and page packing vary with the store's layout (a freshly
    # erased store landed 4 over), so refill, measuring each time, until free
    # lands at the edge; each fill replaces the last.
    want, nvs = 0, d.status().get('NVS_STATUS', {})
    for attempt in range(4):
        if edge <= free < edge + 4 or want + free - edge <= 0:
            break
        want += free - edge
        d.hil(f'nvsfill {want}', expect='HIL_OK nvsfill')
        nvs = d.status().get('NVS_STATUS', {})
        free = int(number(nvs.get('available_entries'), -1))
        rig.note(f'filler of {want} entries: available_entries={free}')
    rig.check(f'at the reserve edge ({edge} free)', edge <= free < edge + 4, str(nvs))
    rig.scenario['nvs_tight'] = {'available_entries': free, 'edge': edge}
    # A first theme would take 8 more entries: refused for space; a rewrite in place is not.
    f, text = theme_request(rig, themes.request_line('put', 0, name, roles))
    rig.check('a first custom theme is refused for space at the edge', f.get('reason') == 'nvs_space', text)
    f, text = milestone_request(rig, milestones.request_line('set', 'both', rows[:-1]))
    rig.check('a table rewrite in place is saved at the edge', text.startswith('MILESTONE_OK'), text)
    # Shake to wake (0.20.2) is a setting: its first record is saved at the edge
    # (settings never wait for the optional-record reserve), then turned back On.
    for value in (0, 1):
        start = d.mark()
        line = d.hil(f'set {SHAKE_ROW} {value}', expect='HIL_SET', timeout=6)
        # The tag exactly: a prefix also matches SETTINGS_SAVE_STATUS, and the
        # 0.21.1 gate's first run read a status block printed just before the
        # save (saved=0x400 was in the log) as no save.
        save = d.wait(lambda l: l.tag == 'SETTINGS_SAVE', 3, since=start)
        rig.check(f'Shake to wake {"Off" if value == 0 else "On"} saved at the edge',
                  line is not None and line.f.get('error') == '0' and save is not None and int(save.f.get('saved', '0'), 16) & 0x400,
                  f"{line.text if line else 'none'} | {save.text if save else 'no SETTINGS_SAVE'}")
    d.hil('home')

    # Natural history saves: each within the checkpoint budget.
    durations, stores = [], []
    for i in range(6):
        start = d.mark()
        r = rig.pull(signals.standard_pull(6000 + 1000 * i, label=f'pull {i + 1} on the tight store'),
                     signals.launch_motion(seed=70 + i))
        rig.check_pull(r, tolerance=0.03, saturated=False)
        save = d.wait('HISTORY_SAVE', 40, since=start)
        ok = save is not None and ' ok=1' in save.text
        us = int(number(save.f.get('duration_us'), 0)) if save else 0
        durations.append(us)
        stores.append(save.f.get('store', 'nvs') if save else None)
        rig.check(f'history save {i + 1}: ok within 400 ms', ok and us <= 400000, save.text if save else 'none')
        nvs = d.status().get('NVS_STATUS', {})
        rig.check(f'history save {i + 1}: still at the edge', int(number(nvs.get('available_entries'), -1)) >= 87, str(nvs))
        drain_history(rig)
    rig.note('history save us: ' + ', '.join(str(u) for u in durations))
    # Normal latency: a full history's median with room is 290-311 ms (one page
    # erase); below the knee two-erase saves of 460-470 ms appear (nvs_sweep.py).
    median = sorted(durations)[len(durations) // 2] if durations else 0
    rig.check('history saves at their normal median (320 ms or less)', 0 < median <= 320000, f'median_us={median}')
    # To the flash log (0.18 on). A record written straight from PSRAM took
    # 30 ms (ESP-IDF's 32-byte bounce path); it goes through an internal chunk
    # (flash_chunks.h), and this check is the tripwire for that path coming back.
    # Gate medians grew in steps with the releases, never in one jump: 12.8 ms
    # (0.18.1, 0.19.0), 15.4 (0.20.0), 15.6-17.8 (0.20.1-0.20.8), 19.0-19.2
    # (0.20.9, 0.20.10 on 14:C1), and units differ: 17.7 on 7C:E8 and 20.3 on
    # 70:04, where 0.20.10's gated image measured the same as 0.20.11's
    # (2026-11-15, two rounds each). 25 ms keeps that apart from the 30 ms path;
    # the history budget is the 320 ms check above.
    if stores and all(x == 'log' for x in stores):
        rig.check('log saves at their normal median (25 ms or less)', 0 < median <= 25000, f'median_us={median}')
    rig.scenario['history_save_us'] = durations

    # Pulls around natural (unslowed) history writes.
    for i, delay in enumerate(delays_ms):
        first = rig.pull(signals.standard_pull(6000, label=f'priming pull {i}'))
        rig.check(f'priming pull {i}: recorded', first.added is not None)
        optical = signals.standard_pull(9000, label=f'pull {delay:+d} ms into a natural history write')
        r, trigger = armed_pull(rig, optical, 'history', delay, 0, signals.launch_motion(seed=80 + i))
        if r is None:
            rig.check(f'history save started (delay {delay})', False)
            continue
        save = d.wait('HISTORY_SAVE', 5, since=trigger.index)
        rig.check(f'save with pull {delay:+d} ms: HISTORY_SAVE ok', save is not None and ' ok=1' in save.text, save.text if save else 'none')
        rig.check(f'{optical.label}: rpm reported', r.valid, f"rpm={r.rpm:.0f} end={(r.launch or {}).get('end')}")
        rig.check(f'{optical.label}: recorded', r.added is not None)
        drain_history(rig)
    d.hil('nvs clear')
    # The slowed-write pulls of history_save_pull, on the tight store.
    pull_during_history_save(rig)

    # Back to the defaults; the filler and 0.15's keys go.
    d.hil('nvsfill 0', expect='HIL_OK nvsfill')
    theme_request(rig, themes.request_line('clear'))
    milestone_request(rig, milestones.request_line('reset'))
    milestone_request(rig, milestones.effect_set_line(mask=DEFAULT_SET_MASK))
    d.hil('legacytable forget', expect='HIL_OK legacytable')
    nvs = d.status().get('NVS_STATUS', {})
    rig.note(f"after: available_entries={nvs.get('available_entries')}")


def nvs_erased(rig):
    """Wipe all on 0.15-0.17 after a rollback erases NVS only: those firmwares
    do not know the history log (0.18 on). Upgraded again before any pull, the
    log's history, bests and power log must stay wiped: its records say NVS
    held them (history_log.h). The log must still load when NVS refused the
    copies (full), whether NVS held none of them or an older one, and when the
    Arduino core erased NVS whole at boot (NO_FREE_PAGES or NEW_VERSION_FOUND):
    lost, not wiped, told apart by NVS having no namespace at all. Last, a
    flash write refused inside a history save (`!logfail`): the retry's record
    must be the one the next boot loads, and a pull saved after that restart
    the one the boot after loads.

    `!oldwipe` clears the namespaces those firmwares' Wipe all clears, behind
    the firmware's back, leaving the namespaces and the log; `!nvslost` erases
    the NVS partition as the core does and restarts; `!mirror` writes the
    NVS copies a sleep would and logs them again with what NVS holds (with
    `refused`, NVS refuses each through the --wrap fault, as a full one does).
    Takes a `K` backup first and restores it at the end (settings included);
    the power log is not in a backup and starts over.
    """
    settle(rig)
    d = rig.dev
    saved = d.backup()
    begin = next((l for l in saved.splitlines() if l.startswith('BACKUP_BEGIN')), '')
    kept = int(number(Line(0, 0.0, begin).f.get('records'), -1)) if begin else -1

    def logstatus():
        line = d.hil('logstatus', expect='HIL_OK logstatus')
        return line.f if line else {}

    def picks():
        return tuple((logstatus().get('from') or '').split(','))

    def records():
        return int(number(d.status().get('HISTORY_STATUS', {}).get('records'), -1))

    def bests():
        line = d.hil('bests', expect='HIL_OK bests')
        return [float(number(line.f.get(k), -1)) for k in ('standard_three', 'standard_single', 'tcrt_three', 'tcrt_single')] if line else []

    def power_boots():
        start = d.mark()
        d.write('P')
        line = d.wait(lambda l: l.tag == 'POWER_LOG', 4, since=start)  # not POWER_LOG_NOTICE
        return int(number(line.f.get('boots'), -1)) if line else -1

    def mirror(refused=False):
        line = d.hil('mirror refused' if refused else 'mirror', expect='HIL_OK mirror', timeout=8)
        return line.f if line else {}

    def pull(rpm, label, seed):
        r = rig.pull(signals.standard_pull(rpm, label=label), signals.launch_motion(seed=seed))
        rig.check_pull(r, tolerance=0.03)
        drain_history(rig)

    # History, bests and the power log in NVS and in the log, each logged after NVS held its copy.
    d.hil('bests clear', expect='HIL_OK bests')
    pull(7000, 'pull before the old wipe', 401)
    m = mirror()
    rig.check('NVS holds the three copies and the log says so',
              all(m.get(k) == '1' for k in ('ok', 'history', 'bests', 'power', 'logged')) and
              m.get('nvs_generation') == m.get('generation') not in (None, '0'), str(m))
    before, boots = records(), power_boots()
    rig.check('history and bests before the old wipe', before >= 1 and max(bests() or [0]) > 0, f'records={before}')

    # Wipe all on the older firmware, then this one again, before any pull.
    line = d.hil('oldwipe', expect='HIL_OK oldwipe')
    rig.check('the history, bests and power log namespaces erased', line is not None and line.f.get('ok') == '1',
              line.text if line else 'none')
    reboot(rig)
    p = picks()
    rig.check('boot loads none of the wiped records', p == ('none', 'none', 'none'), str(p))
    n = records()
    rig.check('no history after the old wipe', n == 0, f'records={n} (were {before})')
    b = bests()
    rig.check('no bests after the old wipe', b == [0.0] * 4, str(b))
    pb = power_boots()
    rig.check('a fresh power log after the old wipe', pb == 1, f'boots={pb} (were {boots})')
    # Boot logged the empty records over the wiped ones: the next boot loads those.
    reboot(rig)
    p, n = picks(), records()
    rig.check('the next boot loads the empty records', p == ('log', 'log', 'log') and n == 0, f'{p} records={n}')

    # NVS refuses the copies (full) and holds none: the log is the only copy and loads.
    pull(7500, 'pull while NVS refuses its copy', 402)
    m = mirror(refused=True)
    rig.check('NVS refused the three copies, the log took them',
              m.get('ok') == '1' and m.get('logged') == '1' and all(m.get(k) == '0' for k in ('history', 'bests', 'power', 'nvs_generation')), str(m))
    reboot(rig)
    p, n, b = picks(), records(), bests()
    rig.check('the log loads when NVS refused every copy', p == ('log', 'log', 'log') and n == 1 and max(b or [0]) > 0, f'{p} records={n} bests={b}')

    # NVS holds an older copy and refuses the next: still at the mirrored generation, the log loads.
    m = mirror()
    rig.check('NVS takes the copies', m.get('history') == '1' and m.get('nvs_generation') == m.get('generation'), str(m))
    pull(8000, 'pull after NVS took its copy', 403)
    m = mirror(refused=True)
    rig.check('NVS refused the newer copy', m.get('logged') == '1' and m.get('history') == '0' and
              m.get('nvs_generation') not in (None, '0', m.get('generation')), str(m))
    reboot(rig)
    p, n = picks(), records()
    rig.check('the log loads over the older NVS copy', p[:1] == ('log',) and n == 2, f'{p} records={n}')

    # The core erases NVS whole at boot (no free page after a power cut in a page move): lost, not
    # wiped. The records said NVS held them; with no namespace left they load, that boot and after.
    m = mirror()
    rig.check('NVS holds the copies before the core erase', m.get('logged') == '1' and m.get('nvs_generation') == m.get('generation') != '0', str(m))
    before, held, boots = records(), bests(), power_boots()
    start, before_id = d.mark(), rig.boot_id
    line = d.hil('nvslost', expect='HIL_OK nvslost')
    rig.check('the NVS partition erased', line is not None and line.f.get('ok') == '1', line.text if line else 'none')
    restarted(rig, start, before_id)
    status = logstatus()
    p, n, b, pb = tuple((status.get('from') or '').split(',')), records(), bests(), power_boots()
    rig.check('boot after the core erase loads the log', status.get('nvs_lost') == '1' and p == ('log', 'log', 'log'), str(status))
    rig.check('history, bests and the power log kept through the core erase', n == before and b == held and pb == boots + 1,
              f'records={n}/{before} bests={b}/{held} boots={pb}/{boots}')
    reboot(rig)
    status, n, b = logstatus(), records(), bests()
    rig.check('and the boot after that', status.get('nvs_lost') == '0' and status.get('from') == 'log,log,log' and n == before and b == held,
              f'{status} records={n} bests={b}')

    # A write refused inside the history save (the new sector's sequence, then a record's header):
    # the save is retried, and `!reboot`, which saves nothing, loads the retry's record.
    for nth, part in ((1, 'sector sequence'), (2, 'record header')):
        d.hil(f'logfail {nth}', expect='HIL_OK logfail')
        start = d.mark()
        pull(8200 + 100 * nth, f'pull whose save meets a refused {part}', 403 + nth)
        rig.check(f'refused {part}: the save failed once', any('ok=0' in l.text for l in d.since(start, 'HISTORY_SAVE')), severity='warn')
        d.hil('logfail 0', expect='HIL_OK logfail')
        n = records()
        reboot(rig)
        after = records()
        rig.check(f'refused {part}: the next boot has the pull', picks()[:1] == ('log',) and after == n, f'{picks()} records={after}/{n}')
        # The sector the refused write opened and the retry's: a save after the restart goes past both.
        pull(8250 + 100 * nth, f'pull after the restart that followed a refused {part}', 406 + nth)
        n = records()
        reboot(rig)
        after = records()
        rig.check(f'refused {part}: the boot after that has the next pull too', picks()[:1] == ('log',) and after == n, f'{picks()} records={after}/{n}')

    d.hil('nvs clear')
    start, before_id = d.mark(), rig.boot_id
    d.restore(saved)
    restarted(rig, start, before_id)
    n = records()
    rig.check('the backup restored', n == kept, f'records={n} backup={kept}')


def effect_frame_times(rig, rounds=1):
    """Each drawn effect previewed on the recap (USB E<id>): its slowest
    effect pass (PERF max_effect_us) within the 10 ms budget, and a
    screenshot mid-effect. `rounds` repeats the whole cycle (a soak).
    Sound plays at Low throughout: the speaker task refills its DMA on the UI
    core during frames, about 0.6-1 ms of a worst frame (0.18.1 A/B), so the
    budget is held with sound on. The unit's own level is put back."""
    d = rig.dev
    levels = {'Off': 0, 'Low': 1, 'High': 2}
    sound = d.status().get('SOUND_STATUS', {})
    before, plays = levels.get(sound.get('level'), 0), int(number(sound.get('plays'), 0))
    # `set` leaves the Settings page open; settle() goes home, so the pull's recap shows.
    line = d.hil('set 8 1', expect='HIL_SET', timeout=6)
    rig.check('Sound set to Low', line is not None and line.f.get('error') == '0', line.text if line else 'none')
    settle(rig)
    try:
        _effect_frame_times(rig, rounds)
        played = int(number(d.status().get('SOUND_STATUS', {}).get('plays'), 0)) - plays
        rig.check('every preview played its sound', played >= rounds * len(EFFECTS), f'{played} plays for {rounds * len(EFFECTS)} previews')
    finally:
        d.hil(f'set 8 {before}', expect='HIL_SET', timeout=6)
        d.hil('home')


def _effect_frame_times(rig, rounds):
    d = rig.dev
    r = rig.pull(signals.standard_pull(15500), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=60))
    rig.check_pull(r, tolerance=0.03)
    time.sleep(2.5)
    times, frame_times = {}, {}
    for round_ in range(rounds):
        for effect_id, name, shot in EFFECTS:
            time.sleep(0.1)
            start = d.mark()
            d.write(f'E{effect_id}\n')
            line = d.wait('EFFECT_PREVIEW', 5, since=start)
            rig.check(f'{name}: preview started', line is not None and line.f.get('effect') == name, line.text if line else 'none')
            began = time.time()
            time.sleep(shot)
            if round_ == 0:
                rig.screenshot(f'effect_{name}')
            # The whole effect (about 5 s) counts, not only its impact.
            duration = int(line.f.get('duration_ms', 5200)) / 1000 if line else 5.2
            time.sleep(max(0.5, duration + 0.6 - (time.time() - began)))
            perf = d.status().get('PERF', {})
            measured = (int(number(perf.get('max_effect_us'), 0)), int(number(perf.get('max_draw_us'), 0)))
            times[name] = max(times.get(name, (0, 0)), measured)
            frames = d.hil('effectframes', expect='HIL_EFFECT_FRAMES')
            if frames is not None and round_ == 0:
                frame_times[name] = [tuple(int(v) for v in pair.split(':')) for pair in frames.text.split()[2:]]
            rig.check(f'{name}: slowest effect pass within 10 ms', measured[0] <= 10000,
                      f'max_effect_us={measured[0]} max_draw_us={measured[1]}',
                      severity='warn' if name in KNOWN_SLOW_EFFECTS else 'fail')
    rig.note('max_effect_us/max_draw_us: ' + ', '.join(f'{k} {v[0]}/{v[1]}' for k, v in times.items()))
    rig.scenario['effect_times'] = times
    rig.scenario['effect_frame_times'] = frame_times


def effect_frame_times_low(rig):
    """effect_times with Sound at Low, the setting the 9 ms budget is held to:
    the speaker's task shares the drawing core while a sound plays."""
    line = rig.dev.hil('set 8 1', expect='HIL_SET', timeout=6)
    rig.check('Sound set to Low', line is not None and line.f.get('error') == '0', line.text if line else 'none')
    try:
        effect_frame_times(rig)
    finally:
        rig.dev.hil('set 8 0', expect='HIL_SET', timeout=6)


def sound_sync(rig):
    """Effect sounds in step with their frames (SoundSync, 0.18.1): with Sound
    at Low, USB previews from a cold codec and one cutting into a playing
    sound; SOUND_SYNC reports each start's present lag, output latency and
    the clock shift that lines the frames up with the sound."""
    d = rig.dev
    # Cold Best editor previews stay silent. The Sound editor can audition
    # a draft before the owner applies it.
    d.hil('set 8 0', expect='HIL_SET', timeout=6)
    reboot(rig)
    settle(rig)
    saved, _ = cycle(rig, 0)
    try:
        d.hil('set 6 0', expect='HIL_SET', timeout=6)  # Orbit, cursor on Best effect
        key(rig, 'a')
        key(rig, 'h')
        silent = d.status().get('SOUND_STATUS', {})
        rig.check('cold Best previews allocate no sound', silent.get('level') == 'Off' and
                  silent.get('buffers') == '0' and silent.get('plays') == '0', str(silent))
        key(rig, 'b')
        d.hil('set 8 0', expect='HIL_SET', timeout=6)
        key(rig, 'a')
        key(rig, 'h')  # draft Low; synthesis runs in idle slices
        draft = {}
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            draft = d.status().get('SOUND_STATUS', {})
            if draft.get('plays') == '1':
                break
            time.sleep(0.2)
        rig.check('Low draft plays while saved Sound is Off', draft.get('level') == 'Off' and draft.get('plays') == '1', str(draft))
        key(rig, 'b')
    finally:
        d.hil(f'set 6 {saved}', expect='HIL_SET', timeout=6)
    # `set` leaves the Settings page open; settle() goes home, so the pull's recap shows.
    line = d.hil('set 8 1', expect='HIL_SET', timeout=6)
    rig.check('Sound set to Low', line is not None and line.f.get('error') == '0', line.text if line else 'none')
    settle(rig)
    r = rig.pull(signals.standard_pull(15500), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=61))
    rig.check_pull(r, tolerance=0.03)
    time.sleep(2.5)
    results = []
    for effect_id, name, interrupt in ((0, 'Orbit', False), (7, 'Slash', False), (39, 'Boundless', False), (30, 'Pinwheel', False), (8, 'Tidal', True)):
        start = d.mark()
        d.write(f'E{effect_id}\n')
        preview = d.wait('EFFECT_PREVIEW', 8, since=start)
        rig.check(f'{name}: preview started', preview is not None and preview.f.get('effect') == name, preview.text if preview else 'none')
        if interrupt:
            # A second preview while the first still plays: the whole DMA ring is ahead of it.
            time.sleep(0.8)
            start = d.mark()
            d.write(f'E{effect_id}\n')
            d.wait('EFFECT_PREVIEW', 8, since=start)
        time.sleep(0.6)
        status = d.status()
        sync, sound = status.get('SOUND_SYNC', {}), status.get('SOUND_STATUS', {})
        results.append((name, interrupt, dict(sync), sound.get('max_begin_us'), sound.get('plays')))
        rig.check(f'{name}: sound started', int(number(sound.get('plays'), 0)) > 0, str(sound))
        time.sleep(6)
    d.hil('set 8 0', expect='HIL_SET', timeout=6)
    rig.note('sound sync: ' + '; '.join(f'{n}{" (into a playing sound)" if i else ""} {s} begin_us={b} plays={p}' for n, i, s, b, p in results))
    rig.scenario['sound_sync'] = results


STAGE_NAMES = ('setup', 'glint', 'dark', 'eyes', 'header_mask', 'disc_edges', 'header_fill', 'covered_fill',
               'band_edges', 'band_fill', 'detail', 'stars')


def effect_stage_times(rig):
    """A profiling build only (BEST_EFFECT_PROFILE): Boundless previewed on the
    recap, then each pass's cycles per renderer stage (`!effectstages`)."""
    settle(rig)
    d = rig.dev
    r = rig.pull(signals.standard_pull(15500), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=60))
    rig.check_pull(r, tolerance=0.03)
    time.sleep(2.5)
    start = d.mark()
    d.write('E39\n')
    line = d.wait('EFFECT_PREVIEW', 5, since=start)
    rig.check('Boundless: preview started', line is not None and line.f.get('effect') == 'Boundless', line.text if line else 'none')
    time.sleep(6)
    start = d.mark()
    done = d.hil('effectstages', expect='HIL_EFFECT_STAGES', timeout=15)
    rig.check('effectstages answered (a BEST_EFFECT_PROFILE build)', done is not None and done.text.startswith('HIL_EFFECT_STAGES'),
              done.text if done else 'none')
    stages = []
    for l in d.lines[start:]:
        if l.text.startswith('HIL_EFFECT_STAGE '):
            stages.append(l.text)
    rig.scenario['effect_stages'] = stages
    rig.note(f'{len(stages)} stage lines')


def host_bench_hashes(step=100):
    """Effect -> frame hash from ui_render --bench-hashes, built from this checkout: what a device build that draws
    exactly the host's frames reports from `!effectbench ... fixed`."""
    firmware = Path(__file__).resolve().parents[2]
    build = firmware / 'build-ui-render'
    subprocess.run(['bash', str(firmware / 'tools/ui_render/build.sh'), str(build)], check=True, capture_output=True)
    out = subprocess.run([str(build / 'ui_render'), '--bench-hashes', str(step)], check=True, capture_output=True, text=True).stdout
    return dict(line.split() for line in out.splitlines())


def loaded_effects(rig):
    """The loadable-effects spike (hil_fx.h, docs/FIRMWARE_LOADABLE_EFFECTS.md):
    each built-in file previewed on the recap through the real UI loop with
    the 9 ms guard, next to its native effect; then the offscreen bench of
    every file, guarded and (for the worst case and the instruction
    benchmark) unguarded."""
    settle(rig)
    d = rig.dev
    r = rig.pull(signals.standard_pull(15500), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=60))
    rig.check_pull(r, tolerance=0.03)
    time.sleep(2.5)
    start = d.mark()
    d.hil('fxlist', expect='HIL_FX_LIST_END')
    files = [line.f for line in d.since(start, 'HIL_FX_FILE')]
    rig.check('fx files load', bool(files) and all(f.get('load') == 'none' for f in files), str(files))
    native_ids = {name: effect_id for effect_id, name, _ in EFFECTS}
    played = {}
    for f in files:
        name, index = f['name'], int(f['index'])
        title = name.split('/')[-1].capitalize()
        runs = [('loaded', f'fxplay {index}')]
        if title in native_ids:
            runs.append(('native', None))
        for kind, command in runs:
            time.sleep(0.1)
            if kind == 'loaded':
                line = d.hil(command, expect='HIL_FX_PLAY')
                duration = int(line.f.get('duration_ms', 5000)) / 1000
            else:
                mark = d.mark()
                d.write(f'E{native_ids[title]}\n')
                line = d.wait('EFFECT_PREVIEW', 5, since=mark)
                duration = int(line.f.get('duration_ms', 5000)) / 1000 if line else 5.2
            time.sleep(duration + 0.6)
            perf = d.status().get('PERF', {})
            frames = d.hil('effectframes', expect='HIL_EFFECT_FRAMES')
            stops = d.hil('fxstops', expect='HIL_FX_STOPS').f.get('stops') if kind == 'loaded' else None
            pairs = [tuple(int(v) for v in pair.split(':')) for pair in frames.text.split()[2:]]
            played[f'{name}:{kind}'] = {'max_effect_us': int(number(perf.get('max_effect_us'), 0)),
                                        'max_draw_us': int(number(perf.get('max_draw_us'), 0)),
                                        'frames': pairs, 'guard_stops': stops}
            if name not in ('worst', 'opbench'):
                rig.check(f'{name} {kind}: slowest effect pass within 9 ms', played[f'{name}:{kind}']['max_effect_us'] <= 9000,
                          str(played[f'{name}:{kind}']['max_effect_us']), severity='warn')
    bench = []
    # Guarded as on a real unit, then unguarded to see each file's true cost.
    for args in ('', '-1 0'):
        start = d.mark()
        d.hil(('fxbench ' + args).strip(), expect='HIL_FX_BENCH_END', timeout=300)
        bench += [line.text for line in d.since(start, 'HIL_FX_BENCH') if 'name=' in line.text]
        bench += [line.text for line in d.since(start, 'HIL_FX_FRAMES')]
        bench += [line.text for line in d.since(start, 'HIL_FX_PRIMS')]
    start = d.mark()
    d.hil('fxsound 0', expect='HIL_FX_SOUND', timeout=30)
    bench += [line.text for line in d.since(start, 'HIL_FX_SOUND')]
    rig.note('fx play: ' + ', '.join(f'{k} {v["max_effect_us"]}/{v["max_draw_us"]}' for k, v in played.items()))
    for line in bench:
        rig.note(line)
    rig.scenario['loaded_effects'] = {'play': played, 'bench': bench}


def cut_boot(rig, start):
    """After a simulated power cut or a restore's own restart: wait for the new
    boot and track it as the current one."""
    d = rig.dev
    before = rig.boot_id
    boot = d.wait('HIL_BOOT', 30, since=start)
    rig.boot_lines_lost = boot is None
    if boot is None:
        # As in restarted(): a reset can leave the USB link silent (0.21.1 gate,
        # 2026-12-03: the ROM banner, then nothing for 40 s after a restore).
        # Reopen the port and ask for the new boot's id.
        reopened = d.reopen()
        status = rig.hil_boot() if reopened else {}
        rig.note(f'power cut: no HIL_BOOT in 30 s, port reopened={reopened} boot_id={status.get("boot_id")}')
        boot = status if status.get('boot_id') not in (None, before) else None
    rig.check('power cut: the unit restarted', boot is not None)
    time.sleep(1.5)
    rig.boot_id = rig.hil_boot().get('boot_id')
    rig.scenario['start_line'] = d.mark()
    settle(rig)
    return boot


def wait_history_saved(rig, seconds=25):
    """True once no pull waits for its save (it comes 10 s after the last pull)."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if rig.dev.status().get('HISTORY_PENDING', {}).get('unsaved_pulls') == '0':
            return True
        time.sleep(1)
    return False


def splash_screen(rig):
    """The splash screen (docs/FIRMWARE_SPLASH.md): a picture sent as the
    website sends it is stored, chosen, saved and shown, and shown again by the
    next boot; the logo and Off are chosen the same way; a pull takes the panel
    from it at once and is measured; a power cut anywhere in a save leaves a
    whole picture or none; and it adds next to nothing to a boot.

    Removes the picture the unit has: the backup does not hold it."""
    settle(rig)
    d = rig.dev

    def shown():
        return ui_state(rig).get('splash') == '1'

    def boot(label, expected):
        """Restarts; the SPLASH_BOOT line, and the ms from it to this boot's HIL_BOOT."""
        start = d.mark()
        reboot(rig)
        lines = [l for l in d.since(start) if l.text.startswith('SPLASH_BOOT')]
        if rig.boot_lines_lost or not lines:
            rig.check(f'{label}: the boot said what it showed', False, 'its lines were lost', severity='info')
            return None
        f = lines[0].f
        rig.check(f'{label}: the boot shows it', all(f.get(k) == v for k, v in expected.items()), lines[0].text)
        return f

    reply = splash.clear(d)
    f = splash.state(d)
    rig.check('cleared: no picture', reply.text.startswith('SPLASH_OK') and f.get('picture') == 'none' and f.get('mode') != 'custom', f'{reply.text} {f}')
    reply = splash.select(d, splash.CUSTOM)
    rig.check('Custom without a picture: no_picture', reply.f.get('reason') == 'no_picture', reply.text)
    splash.select(d, splash.OFF)
    time.sleep(1.5)
    off = boot('Off', {'mode': 'off', 'shown': '0'})
    # The logo: up at once, gone by itself.
    reply = splash.select(d, splash.LAUNCHLAB)
    rig.check('the logo shows as it is chosen', reply.text.startswith('SPLASH_OK') and shown(), reply.text)
    time.sleep(1.8)
    rig.check('and goes by itself', not shown())
    rig.check('the choice is saved', d.status().get('SETTINGS_SAVE_STATUS', {}).get('pending') == '0x000')
    logo = boot('LaunchLab', {'mode': 'launchlab', 'picture': '0', 'shown': '1'})
    # A picture of the largest size, sent as the website sends it.
    first, second = splash.picture(168, 1), splash.picture(60, 2)
    began = time.monotonic()
    reply = splash.put(d, first)
    rig.note(f'a picture of {len(first)} bytes sent and stored in {time.monotonic() - began:.1f} s')
    rig.check('picture stored, chosen and shown', reply.text.startswith('SPLASH_OK') and reply.f.get('mode') == 'custom' and shown(), reply.text)
    f = splash.state(d)
    rig.check('B says so', f.get('picture') == 'stored' and f.get('colors') == '168' and f.get('crc') == reply.f.get('crc'), str(f))
    # Every pixel is the one sent.
    splash.select(d, splash.CUSTOM)
    up, snap = shown(), d.snapshot(panel=True)
    rig.check('the panel holds the picture, pixel for pixel', up and snap is not None and snap.data == splash.pixels(first),
              'no snapshot' if snap is None else f'{snap.width} x {snap.height}, splash up: {up}')
    time.sleep(1.8)
    custom = boot('Custom', {'mode': 'custom', 'picture': '1', 'shown': '1'})
    reply = splash.put(d, first)
    rig.check('the same picture again: nothing written', reply.f.get('unchanged') == '1', reply.text)
    for label, b in (('Off', off), ('LaunchLab', logo), ('Custom', custom)):
        if b:
            rig.note(f'{label}: splash {int(b["us"]) / 1000:.1f} ms of the boot, {b["at_ms"]} ms after it began')
            rig.check(f'{label}: adds under 150 ms to the boot', int(b['us']) < 150000, b['us'])
    # A pull while it is up: the panel is its own, the result is the pull's.
    for mode in (splash.LAUNCHLAB, splash.CUSTOM):
        optical, motion = signals.standard_pull(9000), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=61)
        signals.program_optical(d, optical)
        signals.program_imu(d, motion, 0)
        time.sleep(0.3)
        splash.select(d, mode)
        rig.check('up as the pull comes', shown())
        r = rig.pull(optical, motion, program=False)
        rig.check_pull(r, tolerance=0.03)
        rig.check('gone with the pull', not shown())
        settle(rig)
    # The cut counts every byte written to the partition: the pulls are saved first.
    rig.check('the pulls are saved', wait_history_saved(rig))
    # The power cut anywhere in a save: the old picture is gone, never half a new one.
    for point, cut in (('first sector', 40), ('middle', len(second) // 2), ('header', len(second) + 6)):
        splash.put(d, first)
        d.hil(f'fxcut {cut}')
        start = d.mark()
        try:
            splash.put(d, second, timeout=5)
        except Exception:
            pass  # the unit restarts mid-request
        cut_boot(rig, start)
        f = splash.state(d)
        rig.check(f'power cut in the {point}: no picture, and the logo in its place', f.get('picture') == 'none' and f.get('mode') == 'launchlab', str(f))
    reply = splash.put(d, second)
    f = splash.state(d)
    rig.check('and the next save works', reply.text.startswith('SPLASH_OK') and f.get('colors') == '60' and f.get('picture') == 'stored', f'{reply.text} {f}')
    # As the unit was new: no picture, Off.
    splash.clear(d)
    splash.select(d, splash.OFF)
    time.sleep(1.5)
    boot('removed', {'mode': 'off', 'picture': '0', 'shown': '0'})
    settle(rig)
    r = rig.pull(signals.standard_pull(8000), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=62))
    rig.check_pull(r, tolerance=0.03)


def backup_effect_section(text):
    data = base64.b64decode(''.join(line.split()[1] for line in text.splitlines() if line.startswith('BACKUP_DATA ')), validate=True)
    if len(data) != int.from_bytes(data[8:12], 'little') or fx_client.fnv1a(data[:-4]) != int.from_bytes(data[-4:], 'little'):
        raise DeviceError('incomplete backup')
    at = 44
    while at + 8 <= len(data) - 4:
        end = at + 8 + int.from_bytes(data[at + 4:at + 8], 'little')
        if end > len(data) - 4:
            raise DeviceError('short backup section')
        if data[at] == 10:
            return data[at + 8:end]
        at = end
    raise DeviceError('missing loaded effects')


def restore_buffer_heap(rig):
    d = rig.dev

    def heap():
        time.sleep(0.05)  # A refused upload may still own its line.
        start = d.mark()
        d.hil('heap', expect='HIL_OK heap')
        fields = d.latest('HEAP_STATUS', since=start).f
        return tuple(int(fields[key]) for key in ('psram_free', 'psram_largest'))

    before = heap()
    for tail, reason in (('*\n', 'bad_character'), ('QQ==\n.\n', 'invalid_backup'), ('', 'timeout')):
        start = d.mark()
        d.write('R')
        ready = d.wait('RESTORE_READY', 5, since=start)
        if ready is None:
            raise DeviceError('restore did not open')
        if tail:
            d.write(tail)
        error = d.wait('RESTORE_ERROR', 20, since=start)
        rig.check(f'restore {reason}: written=0', error and error.f.get('reason') == reason and error.f.get('written') == '0',
                  error.text if error else 'timeout')
        after = heap()
        rig.check(f'restore {reason}: PSRAM free and largest block recovered',
                  all(b - a < 4096 for b, a in zip(before, after)), f'{before} -> {after}')


def loaded_store(rig):
    """The loaded-effect store (effect_store.h, USB F and X): the first install
    formats the effect region, an installed effect plays as E96 within the 9 ms
    guard, the same uid replaces itself, a full store refuses the 33rd, a
    power cut at any point of a replace leaves the old or the new effect whole,
    a deleted effect that a milestone row names celebrates as its fallback,
    and everything survives a reboot."""
    settle(rig)
    d = rig.dev
    r = rig.pull(signals.standard_pull(15500), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=61))
    rig.check_pull(r, tolerance=0.03)
    time.sleep(2.5)
    # Records that name a deleted effect keep its slot (an earlier run's, a
    # rollback's): start from a table and an effect set without added effects.
    milestone_request(rig, milestones.request_line('reset'))
    header, _ = milestone_list(rig)
    kept = [i for i in milestones.effect_ids(header.get('effect_set', '0')) if i < 96]
    if kept:
        milestone_request(rig, milestones.effect_set_line(kept))
    fx_client.clear(d)
    store, slots = fx_client.listing(d)
    rig.check('F lists the store', store.get('limit') == '32' and store.get('first_id') == '96', str(store))
    held = {s: f['references'] for s, f in slots.items() if f['references'] != 'none'}
    rig.check('no record names an added effect', not held, str(held))
    comet = fx_client.compile_text(fx_client.effect_source(0xC0FFEE01, 'Comet', fallback='Tidal'))
    start = d.mark()
    reply = fx_client.put(d, comet, b'packed source', timeout=60)
    formatted = [l.text for l in d.since(start) if l.text.startswith('FX_NOTICE store_formatted')]
    rig.check('install: FX_OK in slot 0 (id 96)', reply.text.startswith('FX_OK') and reply.f.get('slot') == '0' and reply.f.get('id') == '96', reply.text)
    rig.note(f'first install: {formatted[0] if formatted else "store already formatted"}')
    store, slots = fx_client.listing(d)
    rig.check('F lists Comet as ok', slots.get(0, {}).get('state') == 'ok' and slots[0]['name'] == 'Comet' and slots[0]['fallback'] == 'Tidal', str(slots.get(0)))
    packed, reply = fx_client.source(d, 0)
    rig.check('X source reads the packed source back', packed == b'packed source', reply.text)
    _, reply = fx_client.source(d, 5)
    rig.check('X source of an empty slot: not_found', reply.f.get('reason') == 'not_found', reply.text)
    def timed_preview(label):
        line = effect_preview(rig, 96)
        rig.check(f'{label}: E96 previews Comet', line is not None and line.f.get('effect') == 'Comet', line.text if line else 'none')
        time.sleep(3.6)
        frames = d.hil('effectframes', expect='HIL_EFFECT_FRAMES')
        costs = [tuple(map(int, pair.split(':'))) for pair in frames.text.split()[2:]] if frames else []
        rig.check(f'{label}: first timed pass and warm frames', len(costs) > 1 and costs[0][0] == 0, str(costs[:3]))
        rig.note(f'{label}: first and subsequent frame times {costs[:5]}')
        perf = d.status().get('PERF', {})
        rig.check(f'{label}: slowest effect pass within the guard', 0 < int(number(perf.get('max_effect_us'), 0)) <= 10000, str(perf))
    timed_preview('install')
    # The same uid replaces itself in its slot.
    comet2 = fx_client.compile_text(fx_client.effect_source(0xC0FFEE01, 'Comet', fallback='Tidal', revision=2, size=3))
    reply = fx_client.put(d, comet2)
    store, slots = fx_client.listing(d)
    rig.check('replace: same slot, revision 2', reply.text.startswith('FX_OK') and reply.f.get('slot') == '0' and slots[0].get('revision') == '2', reply.text)
    timed_preview('replacement')
    # Power cut at points through a replace (payload start, middle, inside the
    # header written last): old or new, whole.
    for point in ('start', 'middle', 'header'):
        replacement = fx_client.compile_text(fx_client.effect_source(0xC0FFEE01, 'Comet', fallback='Tidal', revision=10 + len(point), size=2))
        cut = {'start': 10, 'middle': len(replacement) // 2, 'header': len(replacement) + 10}[point]
        d.hil(f'fxcut {cut}')
        start = d.mark()
        try:
            fx_client.put(d, replacement, timeout=5)
        except Exception:
            pass  # the unit restarts mid-request
        cut_boot(rig, start)
        store, slots = fx_client.listing(d)
        state = slots.get(0, {})
        rig.check(f'power cut in the {point}: slot 0 ok, one copy', state.get('state') == 'ok' and store.get('installed') == '1', f'{store} {state}')
    for copy in (0, 1):
        probe = d.hil(f'superread {copy}', expect='HIL_OK superread')
        rig.check(f'layout read failure at copy {copy}: both stores refuse without writing',
                  all(probe.f.get(key) == '1' for key in ('history', 'effects', 'refused')) and probe.f.get('mutations') == '0', probe.text)
    restore_buffer_heap(rig)
    # A full store refuses the 33rd effect; clear empties it.
    for k in range(31):
        reply = fx_client.put(d, fx_client.compile_text(fx_client.effect_source(0xF00D0000 + k, f'Fill {k}')), b'fill source')
        if not reply.text.startswith('FX_OK'):
            break
    store, _ = fx_client.listing(d)
    rig.check('32 installed', store.get('installed') == '32' and store.get('free_slots') == '4', str(store))
    reply = fx_client.put(d, fx_client.compile_text(fx_client.effect_source(0xF00DFFFF, 'One too many')))
    rig.check('the 33rd: slots_full', reply.f.get('reason') == 'slots_full', reply.text)
    for part in (0, 1):
        d.hil(f'fxunread 31 {part}', expect='HIL_OK fxunread')
        start = d.mark()
        d.write('K')
        end = d.wait(lambda l: l.text.startswith(('BACKUP_ERROR', 'BACKUP_END')), 30, since=start)
        rig.check(f'backup read failure at slot 31 part {part}: no partial backup', end and end.text == 'BACKUP_ERROR effect_read_failed'
                  and not d.since(start, 'BACKUP_BEGIN'), end.text if end else 'timeout')
    full = d.backup()
    effects = backup_effect_section(full)
    rig.check('backup contains all 32 slots', effects[0] == 32, str(effects[0]))
    start = d.mark()
    d.restore(full)
    cut_boot(rig, start)
    rig.check('all 32 files, sources and slot numbers match after restore and reboot', backup_effect_section(d.backup()) == effects)
    reply = fx_client.clear(d)
    rig.check('clear: none installed', reply.text.startswith('FX_OK') and reply.f.get('installed') == '0', reply.text)
    # A milestone row names the effect; deleted, it celebrates as its fallback (Tidal).
    reply = fx_client.put(d, comet)
    rows = [(9000, 96)]
    f, text = milestone_request(rig, milestones.request_line('set', 'milestones', rows))
    rig.check('milestone row names id 96', text.startswith('MILESTONE_OK'), text)
    header, _ = milestone_list(rig)
    rig.check('M lists the added effect as playable (loaded=)', milestones.effect_ids(header.get('loaded', '0')) == {96}, header.get('loaded'))
    reply = fx_client.delete(d, 0)
    rig.check('delete: names the milestone row', reply.text.startswith('FX_OK') and reply.f.get('references') == 'milestones', reply.text)
    start = d.mark()
    r = rig.pull(signals.standard_pull(9800), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=62))
    line = d.wait('CELEBRATION', 2, since=start)
    rig.check('the deleted effect celebrates as Tidal', line is not None and line.f.get('effect') == 'Tidal', line.text if line else 'none')
    # Reboot: the store (empty slot 0 with its tombstone) and the table persist.
    reboot(rig)
    store, slots = fx_client.listing(d)
    rig.check('after reboot: slot 0 deleted, fallback kept', slots.get(0, {}).get('state') == 'deleted' and slots[0].get('fallback') == 'Tidal', str(slots.get(0)))
    # A backup carries the effects (format 7) and a restore puts them back in their own slots.
    fx_client.clear(d)
    first = fx_client.compile_text(fx_client.effect_source(0xBAC0, 'Kept one', fallback='Sparkles'))
    second = fx_client.compile_text(fx_client.effect_source(0xBAC1, 'Kept two', fallback='Slash'))
    # The table still names slot 0's tombstone, so these go to other slots.
    # A 6 KB source, so a cut 5.8 KB into a restore's flash writes (after its
    # 2.8 KB of history and bests) falls inside this effect's.
    kept = [int(fx_client.put(d, first, b'first source' * 500).f.get('slot', -1)), int(fx_client.put(d, second).f.get('slot', -1))]
    milestone_request(rig, milestones.request_line('set', 'milestones', [(9000, 96 + kept[1])]))
    text = d.backup()
    begin = next((l for l in text.splitlines() if l.startswith('BACKUP_BEGIN')), '')
    rig.check('backup: format 7 with two effects', 'format=7' in begin and 'effects=2' in begin, begin)
    # Power lost inside a restore's effects: every effect the unit had is still
    # there (each is replaced only once its new copy is whole, and the ones the
    # backup lacks go last), and the same restore then finishes.
    fx_client.put(d, fx_client.compile_text(fx_client.effect_source(0xBAC0, 'Kept one', fallback='Sparkles', revision=2)))
    own = int(fx_client.put(d, fx_client.compile_text(fx_client.effect_source(0xBAC2, 'Own one'))).f.get('slot', -1))
    d.hil('fxcut 5800', expect='HIL_OK fxcut')
    start = d.mark()
    try:
        d.restore(text, timeout=15)
    except Exception:
        pass  # the unit restarts mid-restore
    cut_boot(rig, start)
    store, slots = fx_client.listing(d)
    state = {k: (slots.get(k, {}).get('state'), slots.get(k, {}).get('name')) for k in (*kept, own)}
    rig.check('power cut inside a restore: all three effects still there', store.get('installed') == '3' and
              all(s == 'ok' for s, _ in state.values()), f'{store} {state}')
    start = d.mark()
    d.restore(text)
    cut_boot(rig, start)
    store, slots = fx_client.listing(d)
    rig.check('the restore again: only the two from the backup', store.get('installed') == '2' and slots.get(kept[0], {}).get('revision') == '1' and
              slots.get(own, {}).get('state') != 'ok', f'{store} {slots.get(own)}')
    fx_client.clear(d)
    milestone_request(rig, milestones.request_line('reset'))
    start = d.mark()
    d.restore(text)
    cut_boot(rig, start)
    store, slots = fx_client.listing(d)
    rig.check(f'restore: both effects back in their slots {kept}', slots.get(kept[0], {}).get('name') == 'Kept one' and
              slots.get(kept[1], {}).get('name') == 'Kept two' and slots[kept[1]].get('references') == 'milestones', str({k: slots.get(k) for k in kept}))
    milestone_request(rig, milestones.request_line('reset'))
    fx_client.clear(d)


def user_state(rig):
    """What the unit shows of the records a restore replaces: the newest
    history record (number, rpm), the record count and the personal bests."""
    d = rig.dev
    bests = d.hil('bests', expect='HIL_OK bests')
    records = d.status().get('HISTORY_STATUS', {}).get('records')
    return {'newest': d.newest_launch(), 'records': records,
            'bests': tuple(bests.f.get(k) for k in ('standard_three', 'standard_single', 'tcrt_three', 'tcrt_single')) if bests else None}


def restore_fault(d, start, fault):
    """Whether an NVS fault hit a write of the restore itself: its HIL_FAULT line
    after the restore's RESTORE_VALID. A save of the unit's own that runs while
    the backup uploads (the boot's history copy, about 10 s after a restart)
    takes an armed fault before RESTORE_VALID, and the restore then meets none."""
    valid = next((l for l in d.since(start) if l.text.startswith('RESTORE_VALID')), None)
    return valid is not None and any(l.text.startswith(fault) and l.index > valid.index for l in d.since(start))


def restore_partial(rig):
    """A USB restore is all or nothing as the unit shows it, and what it shows
    afterwards is what it loads at the next boot (device_restore.h).

    The unit's own backup A is taken; its bests cleared and three pulls make
    it differ (B). Then A is restored:
    1. the look record refused (`!nvs fail 1 cfg`): RESTORE_ERROR record=look
       written=0 with no restart; the unit shows B, and after a restart
       without a save (`!reboot`) it loads B, with the start marks its pulls
       left (saved before the restore, not in a backup);
    2. the history record written without reading back, the history log
       closed (`!logclose`, `!nvs unread 1 history`: NVS holds A's history
       above the unit's own, the store still names the unit's): RESTORE_ERROR
       record=history written=0 with no restart only because the unit's own
       history went back over it; the unit shows B and loads B after
       `!reboot`, which opens the log again;
    3. the look refused again, then one pull and the sleep path's save (`S`,
       dry run, which saves as the side key's power-off does), NVS refusing
       its start marks once (`!nvs fail 1 start_marks`), then `!reboot`: the
       pull is kept, and so are the start marks;
    4. the history NVS mirror refused (`!nvs fail 1 history`, a full NVS for
       its 87-entry rewrite): with the history log open the restore succeeds
       (RESTORE_NOTICE nvs_copy_failed history=1, RESTORE_OK) and the unit
       restarts on A from the log (HISTORY_LOG_LOAD from=log);
    5. two pulls (B again), then NVS filled (`!nvsfill`) to 60 free entries,
       below the history rewrite: whatever the outcome, never a mix: restored
       (A after the restart) or refused whole (B shown and loaded);
    6. a Bey Compass choice NVS refuses (`!nvs fail 99 bey_compass`; no backup
       carries it): the restore is refused too, reason=choice_unsaved
       written=0; asked for again once NVS takes it, the choice is written
       first and A puts the unit back as it was.
    Ends with no filler, no NVS faults and no dry run, the history log open
    and the unit's own data restored from A.
    """
    settle(rig)
    d = rig.dev
    rig.boot_id = rig.hil_boot().get('boot_id')  # "no restart" compares with it
    d.hil('nvsfill 0', expect='HIL_OK nvsfill')
    d.hil('nvs clear')
    log = d.hil('logstatus', expect='HIL_OK logstatus')
    log_open = log is not None and log.f.get('open') == '1'
    rig.check('the history log is open', log_open, log.text if log else 'none')
    own = d.backup()
    a = user_state(rig)
    rig.note(f'A: {a}')
    try:
        d.hil('bests clear', expect='HIL_OK bests')
        for i, rpm in enumerate((14100, 14300, 14500)):
            # Each its own pull: the last one's rearm ends first (rig.pull does not wait,
            # and the host now programs a pull within a second of the last result).
            rig.check('detector READY before the pull', rig.wait_ready(15, fusion=False) is not None)
            r = rig.pull(signals.standard_pull(rpm, label=f'B pull {i + 1}'), signals.launch_motion(seed=90 + i))
            rig.check_pull(r, tolerance=0.03)
        drain_history(rig)
        b = user_state(rig)
        rig.check('B differs from A (newest record and bests)', b['newest'] != a['newest'] and b['bests'] != a['bests'], f'A {a} B {b}')

        def same_boot():
            return rig.hil_boot().get('boot_id') == rig.boot_id

        def marks():
            rpm = d.status().get('RPM_STATUS', {})
            return rpm.get('ref_pulls'), rpm.get('ref_median')

        # 1. A refused record: nothing restored, before and after a restart.
        learned = marks()
        d.hil('nvs fail 1 cfg', expect='HIL_OK nvs')
        reply = d.restore(own, refused_ok=True)
        d.hil('nvs clear')
        rig.check('look refused: RESTORE_ERROR record=look written=0', reply.text.startswith('RESTORE_ERROR') and
                  reply.f.get('record') == 'look' and reply.f.get('written') == '0', reply.text)
        rig.check('look refused: no restart', same_boot())
        rig.check('look refused: the unit shows B', user_state(rig) == b, str(user_state(rig)))
        reboot(rig)
        rig.check('look refused: after a restart it loads B', user_state(rig) == b, str(user_state(rig)))
        rig.check('look refused: the start marks were saved before it', marks() == learned and learned[0] not in (None, '0'), f'{marks()} were {learned}')

        # 2. A history write that lands without reading back, the log closed:
        # rolled back only by writing the unit's own history over it.
        d.hil('logclose', expect='HIL_OK logclose')
        rig.check('history unread: no save of the unit\'s own is pending when the fault is armed', drain_history(rig, 40))
        d.hil('nvs unread 1 history', expect='HIL_OK nvs')
        start = d.mark()
        reply = d.restore(own, refused_ok=True)
        unread = restore_fault(d, start, 'HIL_FAULT nvs_unread')
        d.hil('nvs clear')
        rig.check('history unread: the readback of the restored history failed', unread)
        rig.check('history unread: RESTORE_ERROR record=history written=0', reply.text.startswith('RESTORE_ERROR') and
                  reply.f.get('record') == 'history' and reply.f.get('written') == '0', reply.text)
        rig.check('history unread: no restart', same_boot())
        rig.check('history unread: the unit shows B', user_state(rig) == b, str(user_state(rig)))
        reboot(rig)
        rig.check('history unread: after a restart it loads B', user_state(rig) == b, str(user_state(rig)))
        log = d.hil('logstatus', expect='HIL_OK logstatus')
        rig.check('history unread: the restart opened the history log again', log is not None and log.f.get('open') == '1', log.text if log else 'none')

        # 3. One pull after the failed restore, saved by the sleep path's flush.
        d.hil('nvs fail 1 cfg', expect='HIL_OK nvs')
        reply = d.restore(own, refused_ok=True)
        d.hil('nvs clear')
        rig.check('one pull after: the restore refused, written=0', reply.text.startswith('RESTORE_ERROR') and reply.f.get('written') == '0', reply.text)
        r = rig.pull(signals.standard_pull(14700, label='pull after the failed restore'), signals.launch_motion(seed=95))
        rig.check_pull(r, tolerance=0.03)
        shown, learned = user_state(rig), marks()
        d.hil('sleepdry 1', expect='HIL_OK sleepdry')
        d.hil('sleepok 1', expect='HIL_OK sleepok')
        d.hil('nvs fail 1 start_marks', expect='HIL_OK nvs')
        start = d.mark()
        lines, end = standby_dry_run(rig, 0, request=True)
        refused = any(l.text.startswith('HIL_FAULT nvs_fail key=start_marks') for l in d.since(start))
        d.hil('nvs clear')
        rig.check('one pull after: the start marks\' first write was refused', refused)
        d.hil('sleepdry 0', expect='HIL_OK sleepdry')
        d.hil('sleepok 0', expect='HIL_OK sleepok')
        off = next((l for l in lines if l.text.startswith('POWER_OFF ')), None)
        rig.check('one pull after: the sleep path saved', end is not None and off is not None and ' saved=1' in off.text,
                  off.text if off else (end.text if end else 'no POWER_OFF_DEFERRED'))
        reboot(rig)
        b = user_state(rig)
        rig.check('one pull after: the next boot keeps the pull and B', b == shown and b['newest'] is not None and
                  abs(b['newest'][1] - 14700) <= 14700 * 0.03, f'shown {shown} loaded {b}')
        rig.check('one pull after: the start marks were written at the second try', marks() == learned, f'{marks()} were {learned}')

        # 4. The history mirror refused, the log open: restored through the log.
        rig.check('history mirror refused: no save of the unit\'s own is pending when the fault is armed', drain_history(rig, 40))
        d.hil('nvs fail 1 history', expect='HIL_OK nvs')
        start = d.mark()
        reply = d.restore(own, refused_ok=True)
        refused = restore_fault(d, start, 'HIL_FAULT nvs_fail')
        notice = next((l for l in d.since(start) if l.text.startswith('RESTORE_NOTICE nvs_copy_failed')), None)
        rig.check('history mirror refused: the restore\'s own NVS history write was refused', refused)
        if log_open:
            rig.check('history mirror refused: RESTORE_OK', reply.text.startswith('RESTORE_OK'), reply.text)
            rig.check('history mirror refused: RESTORE_NOTICE nvs_copy_failed history=1', notice is not None and notice.f.get('history') == '1',
                      notice.text if notice else 'none')
        if reply.text.startswith('RESTORE_OK') or 'restarting=1' in reply.text:
            cut_boot(rig, start)
        load = next((l for l in d.since(start) if l.text.startswith('HISTORY_LOG_LOAD ')), None)
        if log_open:
            rig.check('history mirror refused: the next boot loads A', user_state(rig) == a, str(user_state(rig)))
            # Boot lines before the port reopened can be lost: a missing line is noted, a wrong one fails.
            rig.check('history mirror refused: HISTORY_LOG_LOAD from=log', load is None or load.f.get('from') == 'log', load.text if load else 'none')
            if load is None:
                rig.note('history mirror refused: HISTORY_LOG_LOAD not seen after the restart')

        # 5. NVS below the history rewrite: restored or refused whole, never a mix.
        for i, rpm in enumerate((14900, 15100)):
            # Each its own pull: the last one's rearm ends first (rig.pull does not wait,
            # and the host now programs a pull within a second of the last result).
            rig.check('detector READY before the pull', rig.wait_ready(15, fusion=False) is not None)
            r = rig.pull(signals.standard_pull(rpm, label=f'B2 pull {i + 1}'), signals.launch_motion(seed=97 + i))
            rig.check_pull(r, tolerance=0.03)
        drain_history(rig)
        b = user_state(rig)
        want, free = 0, int(number(d.status().get('NVS_STATUS', {}).get('available_entries'), -1))
        for attempt in range(4):
            if free <= 64 or want + free - 60 <= 0:
                break
            want += free - 60
            d.hil(f'nvsfill {want}', expect='HIL_OK nvsfill')
            free = int(number(d.status().get('NVS_STATUS', {}).get('available_entries'), -1))
        rig.note(f'nvsfill {want}: available_entries={free}')
        rig.check('NVS below a history rewrite (87 entries)', 0 <= free < 87, str(free))
        start = d.mark()
        reply = d.restore(own, refused_ok=True)
        rig.note(f'full NVS restore: {reply.text}')
        if reply.text.startswith('RESTORE_OK'):
            cut_boot(rig, start)
            rig.check('full NVS: restored, the next boot loads A', user_state(rig) == a, str(user_state(rig)))
        else:
            rig.check('full NVS: refused whole (written=0), no restart', reply.f.get('written') == '0' and same_boot(), reply.text)
            rig.check('full NVS: refused, the unit shows B', user_state(rig) == b, str(user_state(rig)))
            reboot(rig)
            rig.check('full NVS: refused, after a restart it loads B', user_state(rig) == b, str(user_state(rig)))
        d.hil('nvsfill 0', expect='HIL_OK nvsfill')
    finally:
        d.hil('nvs clear')
        d.hil('nvsfill 0', expect='HIL_OK nvsfill')
        d.hil('sleepdry 0', expect='HIL_OK sleepdry')
        d.hil('sleepok 0', expect='HIL_OK sleepok')
        # 6. A choice no backup carries, its save refused: the restore waits for it.
        same = rig.hil_boot().get('boot_id')
        d.hil('nvs fail 99 bey_compass', expect='HIL_OK nvs')
        for value in (1, 0):  # one of them is a change; ends on Right spin, the default
            d.hil(f'set 16 {value}', expect='HIL_SET', timeout=8)
        d.hil('home')
        reply = d.restore(own, refused_ok=True)
        rig.check('choice refused: the restore too, nothing written', reply.f.get('reason') == 'choice_unsaved' and reply.f.get('written') == '0' and
                  rig.hil_boot().get('boot_id') == same, reply.text)
        # The unit's own data back.
        start = d.mark()
        d.hil('nvs clear')
        reply = d.restore(own, refused_ok=True)
        rig.check('choice taken: written before the restart', any(l.text.startswith('HIL_NVS key=bey_compass') for l in d.since(start)))
        rig.check('A restored: RESTORE_OK', reply.text.startswith('RESTORE_OK'), reply.text)
        if reply.text.startswith('RESTORE_OK'):
            cut_boot(rig, start)
    rig.check('A restored: the unit shows A', user_state(rig) == a, str(user_state(rig)))


# run_hil.py --sensor: 'fitted', 'absent' or None (not declared).
SENSOR = None
# run_hil.py: the flashed HIL build's hil-overhead.json (tools/hil_overhead.py), or None.
HIL_OVERHEAD = None


def heap_floor(rig):
    """The DMA-capable heap floor for this HIL run: production's 32 KB less the
    HIL image's measured extra internal RAM, so the check means what it means
    on production (where production_songs.py and the release gate hold the
    full 32 KB). Without the measurement, the full 32 KB."""
    if not HIL_OVERHEAD:
        rig.note('heap floor 32768: no hil-overhead.json for the flashed build (build it with build-m5-hil.sh)')
        return 32768
    o = HIL_OVERHEAD
    rig.note(f"heap floor {o['hil_floor']} = {o['production_floor']} - {o['overhead_bytes']} HIL-only internal bytes "
             f"(static {o['static_delta']:+d}, IRAM shadow {o['iram_shadow_delta']:+d}; tree {o['tree_fingerprint']})")
    return int(o['hil_floor'])
# The example songs (firmware/tools/fx/effects/music) and their lengths in seconds (test_fx_music pins them).
SONGS = (('victory_lap', 'Victory Lap', 5.143), ('night_spin', 'Night Spin', 6.0), ('ripcord', 'Ripcord', 2.0))


def task_run_us(rig):
    """`!tasks`: each task's CPU time so far, by name."""
    d = rig.dev
    start = d.mark()
    d.hil('tasks', expect='HIL_TASKS', timeout=6)
    return {l.f.get('name'): int(number(l.f.get('run_us'), 0)) for l in d.since(start, 'HIL_TASK ')}


# The music task's share over one play varies by up to 0.3 points from play to play on one image, around
# 20.7% (14 plays on two images, 2026-12-25), and one play in 1.1.0's gate read 21.03%, over the limit, on an
# image whose average was the one before's. So the first worst song is judged on the average of three.
WORST_SONG_PLAYS = 3


def worst_song(rig, kind, floor, until_save=False, short_frames=False):
    """fx_client.worst_song_source(), a 6 s song at the render budget,
    previewed to its end, back to back: WORST_SONG_PLAYS times, or with `until_save` until a
    history save (the pull just before leaves one pending, 10-60 s later)
    lands inside a play, 90 s at most. A save waits while a celebration is
    shown, so for that the song comes after 1 s of frames (`short_frames`). Every play streams every block with no
    underrun; IDLE0 keeps running; the music task's share while the song
    plays (1-5 s into each play) is within the budget plus noise and near the
    cost model's over the same window; the `kind` heap stays above `floor`,
    sampled every second, and its low-water mark after the last play."""
    d = rig.dev
    source = fx_client.worst_song_source(short_frames)
    reply = fx_client.put(d, fx_client.compile_text(source), timeout=60)
    rig.check('worst song: installed', reply.text.startswith('FX_OK'), reply.text)
    if not reply.text.startswith('FX_OK'):
        return None
    seconds = fx_client.WORST_SONG_SECONDS
    expected = -(-round(seconds * 16000) // 512)
    earlier = int(number(d.status().get('HEAP_STATUS', {}).get(f'{kind}_min_free'), 0))
    d.hil('idle0 reset', expect='HIL_IDLE0')
    t0 = time.monotonic()
    samples, plays, saves, inside, busy = [], [], [], False, []
    while len(plays) < (1 if until_save else WORST_SONG_PLAYS) or (until_save and not inside and time.monotonic() - t0 < 90):
        before = d.status().get('MUSIC_STATUS', {})
        start = d.mark()
        d.write(f"E{reply.f['id']}\n")
        preview = d.wait('EFFECT_PREVIEW', 8, since=start)
        played_from = time.monotonic()
        window = []
        while time.monotonic() - played_from < seconds + 0.8:
            time.sleep(1)
            # The music task's run time 1 s and 5 s in: its share while the song plays.
            if len(window) < 2 and time.monotonic() - played_from >= (1.0, 5.0)[len(window)]:
                window.append((task_run_us(rig).get('music', 0), time.monotonic()))
            # !heap, not a full status: that prints from the loop that feeds the speaker.
            mark = d.mark()
            d.hil('heap', expect='HIL_OK heap')
            h = (d.latest('HEAP_STATUS', since=mark) or Line(0, 0, '')).f
            m = (d.latest('MUSIC_STATUS', since=mark) or Line(0, 0, '')).f
            samples.append({'s': round(time.monotonic() - t0, 1), 'free': int(number(h.get(f'{kind}_free'), 0)),
                            'min': int(number(h.get(f'{kind}_min_free'), 0)), 'streaming': m.get('streaming')})
        after = d.status().get('MUSIC_STATUS', {})
        # Inside the play: between its preview and the song's end (device line times).
        end = preview.t + seconds if preview is not None else 0
        here = [l.text for l in d.since(start, 'HISTORY_SAVE ') if l.t <= end]
        saves += [l.text for l in d.since(start, 'HISTORY_SAVE ')]
        inside = inside or bool(here)
        if len(window) == 2:
            busy.append((window[1][0] - window[0][0], window[1][1] - window[0][1]))
        plays.append({'preview': preview is not None and 'effect=Worst Song' in preview.text,
                      'plays': int(number(after.get('plays'), 0)) - int(number(before.get('plays'), 0)),
                      'underruns': int(number(after.get('underruns'), 0)),  # start() resets the count
                      'blocks': int(number(after.get('played_blocks'), 0)), 'streaming': after.get('streaming'), 'saves_inside': len(here),
                      'max_dry_ms': int(number(after.get('max_dry_ms'), -1)), 'begin_ms': int(number(after.get('begin_ms'), -1))})
    idle = d.hil('idle0', expect='HIL_IDLE0')
    gap = int(number(idle.f.get('max_gap_us'), -1)) if idle else -1
    share = sum(u for u, _ in busy) / (sum(w for _, w in busy) * 1e6) if busy else -1
    model = fx_client.song_model(source, 1000, 5000)
    rig.check('worst song: every preview started', all(p['preview'] for p in plays), plays)
    # At the render budget (20% of core 0 by the cost model) the song plays with no underrun,
    # IDLE0 runs throughout, and the music task's measured share stays near the model's.
    rig.check('worst song: IDLE0 kept running (watchdog margin)', 0 <= gap < 1000000, f'max_gap_us={gap}')
    # The model refitted in 0.21 reads the device within a few percent (2.2% rms over 31
    # songs; repeated runs differ by up to 0.5 points): the budget plus a point of noise.
    rig.check('worst song: the music task within the 20% budget plus noise while it plays (at most 21%)', 0 <= share <= 0.21,
              f"{share:.1%} over {len(busy)} plays ({', '.join(f'{u / (w * 1e6):.2%}' for u, w in busy)}), modelled {model:.1%} over the same window")
    rig.check('worst song: the music task within a point of the cost model', 0 <= share and abs(share - model) <= 0.01,
              f'{share:.1%} measured, {model:.1%} modelled', severity='warn')
    rig.check(f'worst song: each of {len(plays)} plays streamed its 6 s without an underrun',
              all(p['plays'] == 1 and p['underruns'] == 0 and p['streaming'] == '0' and p['blocks'] == expected for p in plays),
              [(p['plays'], p['underruns'], p['streaming'], p['blocks']) for p in plays] + [f'blocks expected {expected}'])
    rig.check('worst song: its channel never empty long enough for the speaker to write silence',
              all(0 <= p['max_dry_ms'] < fx_client.MUSIC_DRY_LIMIT_MS for p in plays),
              [(p['max_dry_ms'], p['begin_ms']) for p in plays] + [f'max_dry_ms, begin_ms; limit {fx_client.MUSIC_DRY_LIMIT_MS}'])
    playing = [x for x in samples if x['streaming'] == '1']
    # The low-water mark is since boot: it speaks for the plays (and the save
    # inside one) only if nothing before them had already taken it under the floor.
    low = min([x['free'] for x in playing] + ([x['min'] for x in samples[-1:]] if earlier >= floor else [])) if samples else 0
    rig.check(f'worst song: {kind} heap above the {floor}-byte floor while it plays', bool(playing) and low >= floor,
              f"lowest {low}; " + ', '.join(f"{x['s']} s {x['free']}" for x in samples[:12]))
    if earlier < floor:
        rig.check(f'worst song: {kind} low-water mark through the plays', False,
                  f'not covered: earlier runs had already taken it to {earlier}, under the {floor}-byte floor', severity='info')
    rig.note(f"worst song: {len(plays)} plays, music {share:.1%} of core 0, IDLE0 gap {gap} us, {kind} heap low-water "
             f"{samples[-1]['min'] if samples else '?'}, saves {saves}")
    return {'plays': plays, 'low': low, 'share': round(share, 4), 'max_gap_us': gap, 'saves': saves, 'save_inside': inside}


def songs(rig):
    """Songs (engine level 2, 0.20; docs/FIRMWARE_SOUND_0_20.md), installed
    over USB as the effects page sends them and played at Sound Low.

    1. Each song previews and streams to its end through the music task (core
       0, priority 1): no underrun, every block played, the task's share of
       core 0 and IDLE0's longest gap; HEAP_STATUS before, in the middle of
       each song and after. Nothing of the rig's own runs meanwhile, so the
       heap is the firmware's: a song takes what any sound does, the speaker
       task and its I2S buffers (8.4 KB), plus 0.19's hot block on the first
       added-effect play, and gives the rest back.
    2. The worst case (worst_song): the heaviest frames the M5 accepts with a
       6 s song of every voice type at the render budget, the heap sampled
       every second; then the same song after 1 s of frames (a save waits
       while a celebration is shown), back to back until a history save (from
       a pull just before) lands inside a play.
    3. The heap holds heap_floor() mid-song, through the worst case and at its
       low-water mark: production's 32 KB less the HIL image's measured extra
       internal RAM (production_songs.py and the release gate hold a
       production image to the full 32 KB).
    4. ADC: the real input (`!reset`) while each song plays against 2 s of
       silence before it (`!sndwatch`, from its own task so the UI loop keeps
       feeding the song; it takes 3.5 KB of heap, so it runs only after the
       heap is judged). Interference is a property of the sensor's circuit:
       its checks count only on a run declared `--sensor fitted` and are
       listed as not covered otherwise, with the readings noted either way.
       Then the generator holds a noiseless idle input while each song plays:
       no detector edge and no launch.
    5. A pull during a song is measured as without one, with the start floor
       (half the unit's own marks, 400 at most) in force, and fades the song out;
       then a new best with a song as Best effect (Celebrate Best effect, the
       bests cleared first so the second pull is one) plays it whole.
    Leaves no added effects, Sound Off, Best effect Orbit and Celebrate Both.
    """
    d = rig.dev
    # Sound first: set leaves the Settings page open, which would hide the opening pull's recap.
    line = d.hil('set 8 1', expect='HIL_SET', timeout=6)
    rig.check('Sound set to Low', line is not None and line.f.get('error') == '0', line.text if line else 'none')
    d.hil('home')
    settle(rig)
    fx_client.clear(d)
    reboot(rig)
    settle(rig)
    empty = d.status().get('MUSIC_STATUS', {})
    rig.check('empty store boots without a music worker', empty.get('ready') == '0', str(empty))
    # A recap to preview on.
    r = rig.pull(signals.standard_pull(9000), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=71))
    rig.check_pull(r, tolerance=0.03)
    time.sleep(2.5)
    # A built-in sound ends by itself: the codec stays on until its last samples are out (1.0.0), then goes off.
    d.write('E0\n')
    d.wait('EFFECT_PREVIEW', 8)
    heard, sound, deadline = False, {}, time.monotonic() + 10
    while time.monotonic() < deadline:
        sound = d.status().get('SOUND_STATUS', {})
        if sound.get('playing') == '1':
            heard = heard or sound.get('powered') == '1'
        elif heard:
            break
        time.sleep(0.1)
    time.sleep(0.5)
    ended = d.status().get('SOUND_STATUS', {})
    rig.check('a built-in sound plays with the codec on, which is off within half a second of its end',
              heard and ended.get('playing') == '0' and ended.get('powered') == '0' and ended.get('codec_failures') == '0', f'{sound} -> {ended}')
    music = fx_client.ROOT / 'tools/fx/effects/music'
    ids, results = {}, []
    for key, name, _ in SONGS:
        reply = fx_client.put(d, fx_client.compile_text((music / f'{key}.fx').read_text()), timeout=60)
        rig.check(f'{name}: installed', reply.text.startswith('FX_OK'), reply.text)
        ids[key] = int(reply.f.get('id', 0))
        if len(ids) == 1:
            worker = d.status().get('MUSIC_STATUS', {})
            rig.check('first installed song starts its worker', worker.get('ready') == '1', str(worker))

    # 1. Streaming, core 0 and the heap, with nothing of the rig's own running.
    heap0 = d.status().get('HEAP_STATUS', {})
    heaps = []
    for key, name, seconds in SONGS:
        d.hil('idle0 reset', expect='HIL_IDLE0')
        before, tasks0, t0 = d.status().get('MUSIC_STATUS', {}), task_run_us(rig), time.monotonic()
        start = d.mark()
        d.write(f'E{ids[key]}\n')
        preview = d.wait('EFFECT_PREVIEW', 8, since=start)
        # Song names carry spaces, which the field parser splits at.
        rig.check(f'{name}: preview started', preview is not None and f'effect={name} duration_ms=' in preview.text, preview.text if preview else 'none')
        time.sleep(min(1.0, seconds / 2))
        mid = d.status()
        heaps.append((name, mid.get('HEAP_STATUS', {}), mid.get('MUSIC_STATUS', {}).get('streaming')))
        time.sleep(max(0.0, seconds + 1.0 - (time.monotonic() - t0)))
        after, tasks1, wall = d.status().get('MUSIC_STATUS', {}), task_run_us(rig), time.monotonic() - t0
        gaps = d.hil('feedgaps', expect='HIL_OK feedgaps')
        rig.note(f'{name}: longest song feed interval {gaps.f.get("max_us")} us')
        idle = d.hil('idle0', expect='HIL_IDLE0')
        plays = int(number(after.get('plays'), 0)) - int(number(before.get('plays'), 0))
        # start() resets the count: this play's own (a difference failed the next song too).
        underruns = int(number(after.get('underruns'), 0))
        blocks, expected = int(number(after.get('played_blocks'), 0)), -(-round(seconds * 16000) // 512)
        rig.check(f'{name}: streamed to its end without an underrun', plays == 1 and underruns == 0 and after.get('streaming') == '0' and blocks == expected,
                  f'plays +{plays} underruns {underruns} streaming={after.get("streaming")} blocks {blocks}/{expected}')
        dry = int(number(after.get('max_dry_ms'), -1))
        rig.check(f'{name}: its channel never empty long enough for the speaker to write silence', 0 <= dry < fx_client.MUSIC_DRY_LIMIT_MS,
                  f'max_dry_ms={dry} (limit {fx_client.MUSIC_DRY_LIMIT_MS}), begin_ms={after.get("begin_ms")}')
        share = (tasks1.get('music', 0) - tasks0.get('music', 0)) / (wall * 1e6)
        gap = int(number(idle.f.get('max_gap_us'), -1)) if idle else -1
        rig.check(f'{name}: music task under 25% of core 0', 0 <= share < 0.25, f'{share:.1%}', severity='warn')
        rig.check(f'{name}: IDLE0 kept running (watchdog margin)', 0 <= gap < 1000000, f'max_gap_us={gap}')
        results.append({'song': name, 'share': round(share, 4), 'max_gap_us': gap, 'blocks': blocks,
                        'max_dry_ms': dry, 'begin_ms': int(number(after.get('begin_ms'), -1))})
    # The music task's stack (MUSIC_STACK, 3,584 bytes internal) at its deepest: sized from a
    # 2,016-byte peak over the three songs with 1.5 KB to spare, so at least 1 KB must stay free.
    start = d.mark()
    d.hil('tasks', expect='HIL_TASKS', timeout=6)
    task = next((l.f for l in d.since(start, 'HIL_TASK ') if l.f.get('name') == 'music'), {})
    free = int(number(task.get('stack_free'), -1))
    rig.note(f"music task: stack_free {free} bytes, core {task.get('core', '?')}, priority {task.get('priority', '?')}")
    rig.check('music task stack keeps at least 1 KB free', free >= 1024, f'stack_free={free}')
    rig.scenario['songs_music_task'] = dict(task)

    # 2. The worst case over a whole song, and 3. the floor. A pull just
    # before it leaves a history save pending, which runs 10-60 s later; the
    # 6 s song plays back to back until the save lands inside a play: its
    # buffers must not come from internal RAM (0.20 gate, 2026-10-23: 5.4 KB of
    # it, under the floor; history_log.h).
    kind = 'dma' if 'dma_free' in heap0 else 'internal'
    floor = heap_floor(rig)
    rig.scenario['songs_floor'] = floor
    rig.scenario['songs_worst'] = worst_song(rig, kind, floor)
    r = rig.pull(signals.standard_pull(9500), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=72))
    rig.check_pull(r, tolerance=0.03)
    time.sleep(2.5)
    worst = worst_song(rig, kind, floor, until_save=True, short_frames=True)
    rig.scenario['songs_worst_save'] = worst
    saves = worst['saves'] if worst else []
    rig.check('worst song: the pull\'s history save ran while it played, and succeeded',
              bool(worst) and worst['save_inside'] and all(' ok=1 ' in t for t in saves), [(p['saves_inside']) for p in (worst or {}).get('plays', [])] + saves)
    time.sleep(1.0)
    heap1 = d.status().get('HEAP_STATUS', {})
    def heap(h, field):
        return int(number(h.get(f'{kind}_{field}'), 0))
    for name, h, streaming in heaps:
        used = heap(heap0, 'free') - heap(h, 'free')
        # The speaker's own (8,364 bytes on a production image, 2026-10-23), and 0.19's hot block on the first added-effect play.
        rig.check(f'{name}: while it plays, only the speaker\'s own heap is taken (<= 9 KB, plus 0.19\'s 4.5 KB hot block)', streaming == '1' and used <= 9216 + 4608,
                  f"streaming={streaming} {kind}_free {heap(heap0, 'free')} -> {heap(h, 'free')} ({used:+d} bytes)")
        rig.check(f'{name}: {kind} heap above the {floor}-byte floor while it plays', heap(h, 'free') >= floor,
                  f"{kind}_free={heap(h, 'free')} {kind}_min_free={heap(h, 'min_free')}")
    kept = heap(heap0, 'free') - heap(heap1, 'free')
    rig.check(f'after the songs the {kind} heap is back (within 1 KB, besides 0.19\'s 4.5 KB hot block)', kept <= 1024 + 4608, f"{kind}_free {heap(heap0, 'free')} -> {heap(heap1, 'free')} ({kept:+d} bytes)")
    # The low-water mark is since boot: it says something about the songs only
    # if the scenarios before them left it above the floor.
    low, earlier = heap(heap1, 'min_free'), heap(heap0, 'min_free')
    if earlier >= floor:
        rig.check(f'{kind} heap low-water mark above the {floor}-byte floor after the songs and the worst case', low >= floor, f'{kind}_min_free={low}')
    else:
        rig.check(f'{kind} heap low-water mark through the songs', False,
                  f'not covered: earlier scenarios had already taken it to {earlier}, under the {floor}-byte floor (now {low})', severity='info')
    rig.note(f"HEAP_STATUS {kind} free / largest / min: before {heap(heap0, 'free')} / {heap(heap0, 'largest')} / {heap(heap0, 'min_free')}, "
             + ', '.join(f"{n} playing {heap(h, 'free')} / {heap(h, 'largest')} / {heap(h, 'min_free')}" for n, h, _ in heaps)
             + f", after {heap(heap1, 'free')} / {heap(heap1, 'largest')} / {heap(heap1, 'min_free')}")
    rig.scenario['songs_heap'] = {'before': dict(heap0), 'playing': {n: dict(h) for n, h, _ in heaps}, 'after': dict(heap1)}

    # 4. ADC interference: the real input, now that the heap is judged.
    d.hil('reset', expect='HIL_OK')
    rest = d.hil('sndwatch 2000', expect='HIL_SNDWATCH', timeout=6)
    covered = SENSOR == 'fitted'
    rig.note(f"ADC at rest (real input, sensor {SENSOR or 'not declared'}): "
             f"{rest.f.get('min')}..{rest.f.get('max')} edges={rest.f.get('edges')}" if rest else 'ADC at rest: no reply')
    if not covered:
        rig.check('ADC interference while songs play', False,
                  'no sensor' if SENSOR == 'absent' else 'sensor not declared (run with --sensor fitted)', severity='info')
    for (key, name, seconds), result in zip(SONGS, results):
        quiet = d.hil('sndwatch 2000', expect='HIL_SNDWATCH', timeout=6)
        start = d.mark()
        d.write(f'!sndwatch {int(seconds * 1000)}\n')
        d.write(f'E{ids[key]}\n')
        playing = d.wait('HIL_SNDWATCH', seconds + 6, since=start)
        time.sleep(1.5)
        q, p = (quiet.f if quiet else {}), (playing.f if playing else {})
        if covered:
            rig.check(f'{name}: no detector edges or launches while it plays', playing is not None and p.get('edges') == '0' and p.get('launches') == '0',
                      playing.text if playing else 'none')
            widened = (int(number(q.get('min'), 0)) - int(number(p.get('min'), 0)), int(number(p.get('max'), 0)) - int(number(q.get('max'), 0)))
            rig.check(f'{name}: ADC range while it plays within the quiet range (+-100)', playing is not None and quiet is not None and max(widened) <= 100,
                      f'quiet {q.get("min")}..{q.get("max")} playing {p.get("min")}..{p.get("max")}', severity='warn')
        result.update(quiet=dict(q), playing=dict(p))
    rig.scenario['songs_adc'] = {'sensor': SENSOR or 'not declared', 'covered': covered, 'rest': dict(rest.f) if rest else None}

    # 4b. The generator holding an idle input (the HIL baseline, noise 4) while
    # each song plays: the music task's load must not disturb acquisition, so
    # the detector takes no edge and no launch (0.20.1: the noise band is held
    # to stricter bars than before; the speaker cannot couple into generated
    # samples, test_sound_interference covers that on the host).
    # A noiseless input (any edge would be the music disturbing acquisition:
    # with the generator's usual 4 counts of noise, edges come and go at
    # random, songs or not): no edge, no launch.
    d.hil('idle 1800 0', expect='HIL_OK idle')
    d.hil('opt idle', expect='HIL_OK opt')
    time.sleep(2.0)
    idle_watch = {}
    for key, name, seconds in SONGS:
        start = d.mark()
        d.write(f'!sndwatch {int(seconds * 1000)}\n')
        d.write(f'E{ids[key]}\n')
        playing = d.wait('HIL_SNDWATCH', seconds + 6, since=start)
        time.sleep(1.5)
        p = playing.f if playing else {}
        rig.check(f'{name} over a noiseless idle generator: no detector edge or launch while it plays',
                  playing is not None and p.get('edges') == '0' and p.get('launches') == '0' and p.get('min') == p.get('max'),
                  playing.text if playing else 'none')
        idle_watch[name] = dict(p)
    rig.scenario['songs_idle_generator'] = idle_watch
    d.hil('reset', expect='HIL_OK')

    # 5. A pull while a song plays: measured as ever, and the song faded out.
    start = d.mark()
    d.write(f'E{ids["night_spin"]}\n')
    d.wait('EFFECT_PREVIEW', 8, since=start)
    time.sleep(2.0)
    st = d.status()
    streaming, rs = st.get('MUSIC_STATUS', {}).get('streaming'), st.get('RPM_STATUS', {})
    # While a sound plays a pull must start on marks half as strong as this
    # unit's own (0.20.1, StartMarkReference): the run's earlier pulls set it.
    pulls, median = int(number(rs.get('ref_pulls'), 0)), number(rs.get('ref_median'), 0)
    min_mark = number(rs.get('min_mark'), 80)
    expected = min(max(0.5 * median, min_mark), max(min_mark, 400)) if pulls >= 3 else min_mark
    rig.check('while a song plays the start floor is half the unit\'s own marks (400 at most)',
              streaming == '1' and abs(number(rs.get('start_floor'), -1) - expected) < 1,
              f"start_floor={rs.get('start_floor')} ref_pulls={pulls} ref_median={median} expected {expected:.0f}")
    r = rig.pull(signals.standard_pull(10500), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=72))
    rig.check_pull(r, tolerance=0.03)
    rig.check('a pull during a song is measured with the floor in force', r.valid and r.added is not None, f'rpm={r.rpm:.0f}')
    after = d.status().get('MUSIC_STATUS', {})
    rig.check('a pull during a song fades it out', streaming == '1' and after.get('streaming') == '0', f'before={streaming} after={after}')
    time.sleep(6.5)
    st = d.status()
    rs, playing = st.get('RPM_STATUS', {}), st.get('SOUND_STATUS', {}).get('playing')
    rig.check('with no sound playing the start floor is off', playing == '0' and number(rs.get('start_floor'), -1) == 0,
              f"start_floor={rs.get('start_floor')} sound playing={playing}")
    # A new best with a song as Best effect: the song outlasts the frames.
    # Celebrate Best effect only, so the milestone table cannot pick another effect for the new best.
    d.hil('set 7 0', expect='HIL_SET', timeout=6)
    line = d.hil(f'set 6 {ids["night_spin"]}', expect='HIL_SET', timeout=6)
    rig.check('Best effect Night Spin applied', line is not None and line.f.get('error') == '0', line.text if line else 'none')
    d.hil('home')
    # Bests persist across sessions: cleared, the first pull seeds them and the next beats them.
    line = d.hil('bests clear', expect='HIL_OK bests')
    rig.check('bests cleared', line is not None and line.f.get('standard_three') == '0.0', line.text if line else 'none')
    celebration = None
    for seed, rpm in enumerate((19000, 20500, 22000)):
        start = d.mark()
        r = rig.pull(signals.standard_pull(rpm), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=73 + seed))
        rig.check_pull(r, tolerance=0.03)
        celebration = d.wait('CELEBRATION', 3, since=start)
        if celebration is not None and celebration.f.get('best') == '1':
            break
        time.sleep(6.5)
    best = celebration is not None and celebration.f.get('best') == '1'
    rig.check('a new best plays a song as Best effect', best, celebration.text if celebration is not None else 'no celebration')
    if best:
        rig.check('the new best plays Night Spin', ' effect=Night Spin ' in celebration.text, celebration.text)
        # Night Spin's song is as long as its frames, 6 s (0.20.1): it plays whole, then ends.
        time.sleep(3.0)
        status = d.status().get('MUSIC_STATUS', {})
        rig.check('the song plays with the celebration', status.get('streaming') == '1', str(status))
        time.sleep(5.0)
        status = d.status().get('MUSIC_STATUS', {})
        rig.check('and ends whole (188 blocks, 6 s) with no underrun', status.get('streaming') == '0' and
                  status.get('underruns') == after.get('underruns') and status.get('played_blocks') == '188', str(status))
    d.hil('set 6 0', expect='HIL_SET', timeout=6)
    d.hil(f"set 7 {milestones.MODES.index(milestones.DEFAULT_MODE)}", expect='HIL_SET', timeout=6)
    d.hil('set 8 0', expect='HIL_SET', timeout=6)
    fx_client.clear(d)
    rig.note('songs: ' + '; '.join(f"{x['song']} music {x['share']:.1%} of core 0, IDLE0 gap {x['max_gap_us']} us, "
                                   f"ADC quiet {x.get('quiet', {}).get('min')}..{x.get('quiet', {}).get('max')} "
                                   f"playing {x.get('playing', {}).get('min')}..{x.get('playing', {}).get('max')}"
                                   for x in results))
    rig.scenario['songs'] = results


def effect_bench(rig, fixed=False):
    """`!effectbench` on the recap: each cost-model primitive's cycles per
    call, then every drawn effect drawn over the recap every 100 ms, each
    frame timed and hashed, so two builds can be compared frame for frame
    (a frame hash that changes between builds means different pixels)."""
    settle(rig)
    d = rig.dev
    r = rig.pull(signals.standard_pull(15500), signals.launch_motion(tilt_rate_dps=300, pull_g=4, seed=60))
    rig.check_pull(r, tolerance=0.03)
    time.sleep(2.5)
    start = d.mark()
    done = d.hil('effectbench 2000 100 fixed' if fixed else 'effectbench', expect='HIL_EFFECT_BENCH_DONE', timeout=240)
    lines = [l.text for l in d.since(start, 'HIL_EFFECT_BENCH')]
    ops = next((l for l in lines if l.startswith('HIL_EFFECT_BENCH_OPS ')), '')
    effects = [l for l in lines if l.startswith('HIL_EFFECT_BENCH effect=')]
    rig.check('effectbench timed every primitive', ' ok=1 ' in ops, ops or 'no HIL_EFFECT_BENCH_OPS')
    drawn = int(number(done.f.get('effects'), 0))
    rig.check('effectbench drew every effect', drawn > 0 and len(effects) == drawn, f'{len(effects)} of {drawn}; {done.text}')
    if fixed:
        # The device must draw exactly the host's frames (tests, cost model and web previews use the host's).
        try:
            host = host_bench_hashes()
        except (OSError, subprocess.CalledProcessError) as e:
            rig.check('host frames to compare with (ui_render --bench-hashes)', False, str(e), severity='warn')
        else:
            device = {m.group(1): m.group(2) for m in (re.match(r'HIL_EFFECT_BENCH effect=(\w+) frames=([0-9a-f]+)', l) for l in effects) if m}
            differ = sorted(e for e in host if device.get(e) != host[e])
            rig.check('every effect draws exactly the host\'s frames', not differ and len(device) == len(host),
                      f'{len(differ)} of {len(host)} differ: {", ".join(differ[:20])}' if differ else f'{len(host)} effects equal')
    rig.scenario['effect_bench'] = lines
    rig.note(ops)


# ---------------------------------------------------------------- wear check
WEAR_PAGE, MENU_PAGE, MAIN_PAGE = '10', '1', '0'  # Controls::Page::WearCheck, Menu, Main
BATTLES_PAGE = '17'  # Controls::Page::Battles
# Accelerometer at rest (board axes, Top frame): level; ripcord (+Y) toward the
# floor (2/3 String down); ripcord toward the ceiling (3/3 String up); 30 degrees off level.
WEAR_LEVEL, WEAR_DOWN, WEAR_UP, WEAR_OFF = (0.0, 0.0, 1.0), (0.0, -1.0, 0.0), (0.0, 1.0, 0.0), (0.5, 0.0, 0.866)
# A Sidecar unit sits on its side: board +X up with the launcher level (its
# screen faces up only with the launcher on end). The ripcord poses are as Top.
WEAR_SIDECAR_LEVEL = (1.0, 0.0, 0.0)
MOUNT_ROW = 9  # Controls::Setting::Mount
BLUETOOTH_ROW = 14  # Controls::Setting::Bluetooth: its Settings row opens the Bluetooth page, where it is changed


def ui_state(rig):
    return rig.dev.status().get('UI_STATUS', {})


def key(rig, letter, wait=0.4):
    """One USB button letter on its own line: a=A, h=B, o=hold A, b=hold B."""
    rig.dev.write(letter + '\n')
    time.sleep(wait)


# The Menu top to bottom (Controls::MenuRow, 1.0.0's order): B from Main opens it on
# row 0, and each B after that goes one row down.
MENU_ROWS = ['Training', 'History', 'New session', 'Settings', 'Battles', 'Tournament', 'Analysis', 'String wear check', 'Back']
SETTINGS_MENU_ROW, WEAR_MENU_ROW = MENU_ROWS.index('Settings'), MENU_ROWS.index('String wear check')
HISTORY_MENU_ROW, SESSION_MENU_ROW = MENU_ROWS.index('History'), MENU_ROWS.index('New session')

# Controls::Page::Settings, Edit, Battery (the Device page) and History; Setting::About, the row that opens Device.
SETTINGS_PAGE, EDIT_PAGE, BATTERY_PAGE, HISTORY_PAGE, ABOUT_ROW = '5', '6', '4', '3', '12'
# The Settings rows top to bottom (Controls::ORDER, then Back as SETTING_COUNT), six to a page and Back under the last.
SETTINGS_ORDER = ['2', '8', '5', '7', '6', '17', '3', '9', '0', '10', '16', '15', '1', '4', '13', '14', '12', '11', '18']
SETTINGS_PAGE_ROWS = 6


def settings_walk(rig, target):
    """B on Settings as an owner presses it: one full lap of the rows, then on
    to `target`. Settings keeps the row it was last on (a `!set` leaves it on
    its row), so the lap starts wherever that is. Returns whether the cursor
    went through the rows in SETTINGS_ORDER, and the rows it stood on."""
    rows = [ui_state(rig).get('setting')]
    if rows[0] not in SETTINGS_ORDER:
        return False, rows
    start = SETTINGS_ORDER.index(rows[0])
    steps = len(SETTINGS_ORDER) + (SETTINGS_ORDER.index(target) - start) % len(SETTINGS_ORDER)
    for _ in range(steps):
        key(rig, 'h', 0.2)
        rows.append(ui_state(rig).get('setting'))
    return rows == [SETTINGS_ORDER[(start + i) % len(SETTINGS_ORDER)] for i in range(steps + 1)], rows


def bluetooth_off(rig):
    """Bluetooth (0.20.9, experimental) is Off unless the owner turns it on
    under Settings, Bluetooth. Off, nothing of it runs: the stack was never started
    (no init task, no reply buffer, no controller, so no radio and no
    advertising), from boot. The rig's unit never has it on: a unit that does
    fails here; run_hil's preflight turns it off, with a restart, before the
    first scenario."""
    settle(rig)
    b = rig.dev.status().get('BLE_STATUS', {})
    rig.check('Bluetooth is Off: its status line is there and the stack never started',
              b.get('started') == '0' and b.get('init_failed') == '0' and b.get('state') == '0', str(b))
    rig.check('no radio: not advertising, no link since boot, nothing allocated for it',
              b.get('adv_active') == '-1' and b.get('connects') == '0' and b.get('notifies') == '0' and b.get('heap_before') == '0', str(b))


def about_page(rig):
    """Settings by the buttons as an owner uses them (1.0.0): B goes down every
    row, hold A turns the page, and the Device row opens a page of the battery,
    the firmware, the unit's ID and its saved launches. B does nothing there, A
    and hold B return to its row. In an editor hold A steps back where B stepped
    on, and hold B drops the change. Then the Menu's History opens the
    launches, whose views A steps through. Nothing is applied or saved."""
    settle(rig)
    d = rig.dev
    d.hil('home')
    key(rig, 'h')  # Main: B opens the Menu on its first row
    for _ in range(SETTINGS_MENU_ROW):  # down to Settings
        key(rig, 'h', 0.2)
    key(rig, 'a')
    u = ui_state(rig)
    rig.check('the Menu opens Settings', u.get('page') == SETTINGS_PAGE, str(u))
    ordered, rows = settings_walk(rig, ABOUT_ROW)
    u = ui_state(rig)
    rig.check('B goes through the rows in order and stops on Device',
              ordered and u.get('page') == SETTINGS_PAGE and u.get('setting') == ABOUT_ROW, f'rows={rows} {u}')
    rig.screenshot('settings_device_row')
    before = d.status().get('SETTINGS_SAVE_STATUS', {})
    key(rig, 'a')
    u = ui_state(rig)
    rig.check('A opens the Device page', u.get('page') == BATTERY_PAGE, str(u))
    rig.screenshot('device')
    key(rig, 'h')
    rig.check('B does nothing on Device', ui_state(rig).get('page') == BATTERY_PAGE)
    key(rig, 'a')
    u = ui_state(rig)
    rig.check('A returns to the Device row', u.get('page') == SETTINGS_PAGE and u.get('setting') == ABOUT_ROW, str(u))
    key(rig, 'a')
    key(rig, 'b', 1.0)
    u = ui_state(rig)
    rig.check('hold B returns to the Device row too', u.get('page') == SETTINGS_PAGE and u.get('setting') == ABOUT_ROW, str(u))
    pages = [SETTINGS_ORDER[i] for i in range(0, len(SETTINGS_ORDER) - 1, SETTINGS_PAGE_ROWS)]
    turned = []
    for _ in pages:
        key(rig, 'o', 0.3)
        turned.append(ui_state(rig).get('setting'))
    rig.check('hold A turns the page: from the last to the first row of each', turned == pages, f'{turned} expected {pages}')
    key(rig, 'o', 0.3)  # to the first page: Brightness
    key(rig, 'a')
    u = ui_state(rig)
    draft = u.get('draft')
    key(rig, 'h')
    stepped = ui_state(rig).get('draft')
    key(rig, 'o')
    back = ui_state(rig)
    rig.check('Brightness: B steps on, hold A steps back', u.get('page') == EDIT_PAGE and stepped != draft and back.get('draft') == draft
              and back.get('page') == EDIT_PAGE, f'{u} stepped={stepped} {back}')
    key(rig, 'b', 1.0)
    after = d.status().get('SETTINGS_SAVE_STATUS', {})
    rig.check('nothing was applied or saved', after.get('saves') == before.get('saves') and after.get('pending') == before.get('pending'),
              f'{before} -> {after}')
    d.hil('home')
    key(rig, 'h')
    for _ in range(HISTORY_MENU_ROW):
        key(rig, 'h', 0.2)
    key(rig, 'a')
    views = []
    for name in ('launches', 'launch_trend', 'session_trend', None):
        u = ui_state(rig)
        views.append((u.get('page'), u.get('history')))
        if name:
            rig.screenshot(f'history_{name}')
            key(rig, 'a')
    rig.check('History opens the launches, and A steps through its views', views == [(HISTORY_PAGE, v) for v in '0120'], str(views))
    key(rig, 'b', 1.0)
    rig.check('hold B leaves History for the Menu', ui_state(rig).get('page') == MENU_PAGE)
    d.hil('home')


BATTERY_ICON_ROW = '13'  # Setting::BatteryIcon
CORNER_FILL = 14  # ControlsUI::CornerBattery::FILL


def corner(rig, name):
    """The top right corner of the frame on screen (ControlsUI::CornerBattery:
    an 18 x 8 outline from 24 px left of the right edge, 2 px down, and a
    1-column terminal): the outline's and terminal's pixels, the fill's width
    in its middle row, whether the charging bolt is drawn, and whether
    anything is drawn just left of it."""
    time.sleep(0.4)
    snap = rig.dev.snapshot()
    if snap is None:
        raise DeviceError('no screen snapshot')
    rig.screenshot(name)
    def pixel(x, y):
        i = (y * snap.width + x) * 2
        return snap.data[i] << 8 | snap.data[i + 1]
    background, x0 = pixel(2, 120), snap.width - 24
    outline = all(pixel(x, y) != background for x, y in ((x0 + 3, 2), (x0 + 3, 9), (x0, 5), (x0 + 17, 5), (x0 + 18, 5)))
    fill = sum(1 for x in range(x0 + 2, x0 + 2 + CORNER_FILL) if pixel(x, 5) != background)
    # The charging bolt's two ends, a row above and below the outline.
    bolt = all(pixel(x, y) != background for x, y in ((x0 + 10, 1), (x0 + 11, 1), (x0 + 6, 10), (x0 + 7, 10)))
    beside = any(pixel(x, y) != background for x in range(x0 - 4, x0) for y in range(0, 11))
    blank = not any(pixel(x, y) != background for x in range(x0, snap.width) for y in range(0, 11))
    return {'outline': outline, 'fill': fill, 'beside': beside, 'blank': blank, 'bolt': bolt}


def expected_fill(status):
    """The fill ControlsUI::cornerBattery draws for the unit's reading."""
    power = status.get('POWER_STATUS', {})
    pct = int(number(power.get('battery_pct'), -1))
    return max(1, (min(pct, 100) * CORNER_FILL + 50) // 100) if power.get('battery_valid') == '1' and pct >= 0 else 0


def charging(status):
    return status.get('POWER_STATUS', {}).get('charging') == 'charging'


def expected_fill_pixels(status):
    """What corner() counts in the icon's middle row: the fill, or while the
    unit charges the fill outside the bolt's halo (columns 5 to 12 of the
    icon) and the bolt's own five columns."""
    fill = expected_fill(status)
    if not fill or not charging(status):
        return fill
    return sum(1 for column in range(2, 2 + fill) if column < 5 or column > 12) + 5


def battery_icon(rig):
    """Battery icon (0.20.8): the charge in the top right corner of the Menu
    and Settings pages, on by default. The Menu's corner holds the outline and
    a fill as wide as the unit's reading (and since 0.21.0 the percentage left of it), with a bolt through it while the unit
    charges; Main has it only while charging, and the Device page never. Settings by the buttons: its row
    edits it, B previews Off in the corner, hold B cancels, A applies and
    saves; Off survives a reboot, and On brings it back."""
    settle(rig)
    d = rig.dev
    try:
        d.hil('set 13 1', expect='HIL_SET')
        d.hil('home')
        time.sleep(5.5)  # a battery poll on Main, so the corner follows the charge state read below
        status = d.status()
        c = corner(rig, 'battery_icon_main')
        u = status.get('UI_STATUS', {})
        rig.check('Battery icon is On', u.get('battery_icon') == '1', str(u))
        # Main shows the corner battery only while the unit charges (0.20.9), with the bolt.
        if charging(status):
            rig.check('Main, charging: the corner battery with its bolt',
                      c['outline'] and c['bolt'] and not c['beside'] and u.get('corner_bolt') == '1' and u.get('corner_fill') == str(expected_fill(status)),
                      f"{c} {u} {status.get('POWER_STATUS')}")
        elif int(status.get('POWER_STATUS', {}).get('battery_pct', -1)) in range(0, 11):  # nearly empty shows too (1.0.0)
            rig.check('Main, nearly empty: the corner battery without a bolt', c['outline'] and not c['bolt'] and u.get('corner_fill') != '0', f'{c} {u}')
        else:
            rig.check('Main, not charging: no corner battery', c['blank'] and u.get('corner_fill') == '0' and u.get('corner_bolt') == '0',
                      f"{c} {u} {status.get('POWER_STATUS')}")
        key(rig, 'h')  # Main: B opens the Menu
        status = d.status()
        c = corner(rig, 'battery_icon_menu')
        u = status.get('UI_STATUS', {})
        want = expected_fill(status)
        # The Menu (0.21.0) also prints the percentage just left of it; Settings and Main do not.
        rig.check('the Menu draws the corner battery: outline and terminal, its percentage beside it', u.get('page') == MENU_PAGE and c['outline'] and c['beside'], f'{c} {u}')
        rig.check('the fill is as wide as the reading', want > 0 and c['fill'] == expected_fill_pixels(status) and u.get('corner_fill') == str(want),
                  f"{c} corner_fill={u.get('corner_fill')} want={want} {status.get('POWER_STATUS', {}).get('battery_pct')}%")
        rig.check('the bolt shows exactly while the unit charges', c['bolt'] == charging(status) and u.get('corner_bolt') == ('1' if charging(status) else '0'),
                  f"{c} {u} {status.get('POWER_STATUS')}")
        for _ in range(SETTINGS_MENU_ROW):  # down to Settings
            key(rig, 'h', 0.2)
        key(rig, 'a')
        # The Device page shows its own battery, not the corner one.
        settings_walk(rig, ABOUT_ROW)
        key(rig, 'a')
        u = ui_state(rig)
        rig.check('the Device page has no corner battery', u.get('page') == BATTERY_PAGE and u.get('corner_fill') == '0', str(u))
        key(rig, 'a')
        ordered, rows = settings_walk(rig, BATTERY_ICON_ROW)
        u = ui_state(rig)
        c = corner(rig, 'settings_battery_icon_row')
        rig.check('B goes through the rows in order and stops on Battery icon',
                  ordered and u.get('page') == SETTINGS_PAGE and u.get('setting') == BATTERY_ICON_ROW, f'rows={rows} {u}')
        rig.check('Settings draws the corner battery', c['outline'] and c['fill'] > 0 and not c['beside'], str(c))
        key(rig, 'a')
        key(rig, 'h')
        u = ui_state(rig)
        c = corner(rig, 'battery_icon_editor_off')
        rig.check('B previews Off: the editor shows no corner battery, nothing applied yet',
                  u.get('page') == EDIT_PAGE and u.get('draft') == '0' and u.get('battery_icon') == '1' and c['blank'], f'{u} {c}')
        key(rig, 'b', 1.0)
        u = ui_state(rig)
        c = corner(rig, 'battery_icon_cancelled')
        rig.check('hold B cancels: still On, the corner battery back', u.get('page') == SETTINGS_PAGE and u.get('battery_icon') == '1' and c['outline'],
                  f'{u} {c}')
        start = d.mark()
        key(rig, 'a')
        key(rig, 'h')
        key(rig, 'a', 1.0)
        u = ui_state(rig)
        applied = d.wait(lambda l: l.text.startswith('SETTING_APPLY row=13'), 3, since=start)
        saved = d.wait(lambda l: l.tag == 'SETTINGS_SAVE' and l.f.get('saved') == '0x800', 5, since=start)
        rig.check('A applies Off and saves its key', u.get('battery_icon') == '0' and applied is not None and 'value=0 applied=1 changed=1' in applied.text
                  and saved is not None, f"{u} {applied.text if applied else 'no SETTING_APPLY'} {saved.text if saved else 'no SETTINGS_SAVE 0x800'}")
        c = corner(rig, 'battery_icon_off_settings')
        rig.check('Off: Settings has no corner battery', c['blank'] and ui_state(rig).get('corner_fill') == '0', str(c))
        d.hil('home')
        key(rig, 'h')
        c = corner(rig, 'battery_icon_off_menu')
        rig.check('Off: the Menu has no corner battery', c['blank'] and ui_state(rig).get('corner_fill') == '0', str(c))
        reboot(rig)
        settle(rig)
        d.hil('home')
        key(rig, 'h')
        c = corner(rig, 'battery_icon_off_rebooted')
        u = ui_state(rig)
        rig.check('Off survives a reboot', u.get('battery_icon') == '0' and u.get('page') == MENU_PAGE and c['blank'], f'{c} {u}')
        d.hil('set 13 1', expect='HIL_SET')
        d.hil('home')
        key(rig, 'h')
        c = corner(rig, 'battery_icon_on_again')
        rig.check('On brings the corner battery back to the Menu', c['outline'] and c['fill'] > 0, str(c))
    finally:
        d.hil('set 13 1', expect='HIL_SET')
        d.hil('home')


def frame_rows(rig):
    """Changed-row display pushes (frame_rows.h, 0.20.6): tilting the unit on
    the Main page redraws only the level, so most frames send far fewer than
    the panel's 240 rows, a whole frame goes out at least every 10 s, and a
    pull still reads correctly. PERF counts frames, whole frames, frames with
    nothing to send and rows sent. The panel cannot be read back: a person
    checks that it looks right while tilting."""
    settle(rig)
    d = rig.dev
    first = d.status().get('PERF', {})
    rig.check('PERF reports the push counters', all(k in first for k in ('frames', 'whole_frames', 'unchanged_frames', 'pushed_rows')), str(first))
    rig.check('the row hashes were allocated (in PSRAM)', first.get('row_hashes') == '1', str(first.get('row_hashes')))
    # The Main page's level is in the mount's frame (these poses read 60 and
    # 90 there, 30 and 0 on the Wear check page): wait for each to settle.
    readings = [settle_level(rig, gravity) for gravity in (WEAR_OFF, WEAR_LEVEL, WEAR_OFF, WEAR_LEVEL)]
    rig.check('the level settles at each pose and moves between them',
              None not in readings and min(abs(a - b) for a, b in zip(readings, readings[1:])) >= 20, str(readings))
    last = d.status().get('PERF', {})
    delta = {k: int(number(last.get(k), 0)) - int(number(first.get(k), 0)) for k in ('frames', 'whole_frames', 'unchanged_frames', 'pushed_rows')}
    partial = delta['frames'] - delta['whole_frames'] - delta['unchanged_frames']
    rig.note(f'frames={delta["frames"]} whole={delta["whole_frames"]} unchanged={delta["unchanged_frames"]} partial={partial} rows={delta["pushed_rows"]}')
    rig.check('the level redrew', delta['frames'] >= 10, str(delta))
    rig.check('frames sent only part of the panel', partial > 0, str(delta))
    rig.check('fewer rows than whole frames would send', delta['pushed_rows'] < 240 * delta['frames'], str(delta))
    rig.check('a whole frame still goes out', delta['whole_frames'] >= 1, str(delta))
    if partial > 0:
        rig.note(f"rows per partial frame: {(delta['pushed_rows'] - 240 * delta['whole_frames']) / partial:.0f} of 240")
    r = rig.pull(signals.standard_pull(9000, label='pull after tilting'), signals.launch_motion(seed=78))
    rig.check_pull(r, tolerance=0.03, saturated=False)
    # Arm the same generator program against moving recap frames, varying
    # the start through a 50 ms frame period. Stress bypasses the draw gate.
    optical = signals.standard_pull(9000, label='pull during animation')
    motion = signals.launch_motion(seed=78)
    signals.program_optical(d, optical)
    signals.program_imu(d, motion, 0)
    before = d.status()
    for lead in (60, 77, 94):
        rig.check('ready for the next redraw pull', rig.wait_ready(25) is not None)
        preview = effect_preview(rig, 0)
        rig.check('Orbit preview started', preview is not None and preview.f.get('effect') == 'Orbit')
        r = rig.pull(optical, motion, lead_ms=lead, program=False)
        rig.check_pull(r, tolerance=0.03, saturated=False)
    after = d.status()
    rig.check('no optical event lost across redraw pulls',
              counter(after, 'PERF', 'lost_events') == counter(before, 'PERF', 'lost_events'))
    rig.note(f"redraw pulls: max_read_gap_us={after.get('PERF', {}).get('max_read_gap_us')}")
    drain_history(rig)


def settle_level(rig, gravity, timeout=45):
    """The unit held still at `gravity` until its level reading stops moving;
    the degrees it settled at, or None."""
    d = rig.dev
    d.hil('const {:.4f} {:.4f} {:.4f} 0 0 0 0.004 0.08'.format(*gravity))
    d.hil('imu const')
    time.sleep(1.5)  # fusion has started to follow the new pose
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        level = d.status().get('LEVEL_STATUS', {})
        degrees = number(level.get('degrees'), None) if level.get('state') == 'valid' else None
        if degrees is not None and last is not None and abs(degrees - last) <= 0.2:
            return degrees
        last = degrees
        time.sleep(1.0)
    return None


def hold_still(rig, gravity, degrees, timeout=45):
    """The unit held still at `gravity` until its level reads `degrees`: fusion
    follows the accelerometer over a few seconds. Both vertical poses read 90,
    so a 180-degree flip between them goes through level first."""
    d = rig.dev
    d.hil('const {:.4f} {:.4f} {:.4f} 0 0 0 0.004 0.08'.format(*gravity))
    d.hil('imu const')
    deadline = time.time() + timeout
    level = {}
    while time.time() < deadline:
        level = d.status().get('LEVEL_STATUS', {})
        if level.get('state') == 'valid' and abs(number(level.get('degrees'), -99) - degrees) <= 1.0:
            return True
        time.sleep(0.5)
    rig.check(f'level reads {degrees} degrees', False, f"state={level.get('state')} degrees={level.get('degrees')}")
    return False


JUDGED = ('accepted', 'completed', 'rejected_level', 'rejected_vertical', 'rejected_flip', 'rejected_no_imu', 'rejected_signal')


def wear_pull(rig, optical, outcomes, stage, count, out_rpm=4800, tolerance=0.03, shots=()):
    """One scripted Wear check pull (signals.wear_pull: out, hold, let go): its
    WEAR_CHECK_PULL lines in order (`outcomes`, e.g. ('extension', 'accepted')),
    each showing `count` pulls of `stage` counted after it (the pull out only
    after the retraction), the pull out's RPM only on its extension line, the
    retraction's on the judged one, and no trace in history or motion. shots: screenshots taken
    'hold' (after the pull out's result), 'let_go' (at LET GO) and 'wait'
    (inside the rearm second after the retraction, where PULL OUT waits)."""
    d = rig.dev
    rig.wait_ready(15, fusion=False)
    signals.program_optical(d, optical)
    d.hil('imu const')
    start = d.mark()
    d.hil('pull 60', expect='HIL_PULL')
    def final(l):
        return l.text.startswith('WEAR_CHECK_PULL') and l.f.get('outcome') != 'extension'
    label = f'{optical.label}: {" then ".join(outcomes)}'
    if 'hold' in shots:
        out = d.wait(lambda l: l.text.startswith('WEAR_CHECK_PULL') and l.f.get('outcome') == 'extension', optical.duration_ms / 1000, since=start)
        if out:
            rig.screenshot('wear_check_hold')
    if 'let_go' in shots:
        if d.wait(lambda l: l.text.startswith('WEAR_CHECK_STEP') and l.f.get('step') == 'let_go', optical.duration_ms / 1000 + 2, since=start):
            rig.screenshot('wear_check_let_go')
    end = d.wait(final, optical.duration_ms / 1000 + 4.0, since=start)
    if 'wait' in shots and end:
        rig.screenshot('wear_check_wait')
        taken = time.monotonic()
        ready = d.wait(lambda l: l.text.startswith('RPM_STATE state=READY'), 5, since=end.index)
        rig.check(f'{label}: screenshot inside the rearm second (WAIT)', ready is not None and ready.t > taken,
                  f'READY {ready.t - taken:+.2f} s after the screenshot' if ready else 'no READY')
    time.sleep(0.3)
    lines = d.since(start, 'WEAR_CHECK_PULL')
    got = tuple(l.f.get('outcome') for l in lines)
    rig.check(f'{label}: outcomes in order', got == tuple(outcomes), ' | '.join(l.text for l in lines) or 'no WEAR_CHECK_PULL')
    counted = outcomes[-1] in ('accepted', 'completed')
    for line in lines:
        f, rpm = line.f, number(line.f.get('rpm'), 0)
        before = f.get('outcome') == 'extension' and counted
        rig.check(f'{label}: {f.get("outcome")} line shows {stage} {count - before}/3',
                  f.get('stage') == stage and f.get('pull') == f'{count - before}/3', line.text)
        if f.get('outcome') == 'extension':
            rig.check(f'{label}: the pull out carries its own RPM', abs(rpm - out_rpm) <= tolerance * out_rpm, line.text)
        elif f.get('outcome') in JUDGED:
            rig.check(f'{label}: the judged pull is the retraction, never the pull out', abs(rpm - optical.expected_rpm) <=
                      tolerance * optical.expected_rpm and abs(rpm - out_rpm) > tolerance * out_rpm, line.text)
    rig.check(f'{label}: kept out of history and motion', not any(d.since(start, t) for t in ('HISTORY_ADDED', 'MOTION_RESULT', 'CELEBRATION')))
    rig.scenario['pulls'].append({'label': label, 'wear': [l.text for l in lines]})
    print('   ', label, '->', ' | '.join(l.text for l in lines) or 'no WEAR_CHECK_PULL')
    return lines[-1] if lines else None


def wear_check(rig):
    """Wear check through the real buttons: its Menu row opens it; three pulls
    level, three with the ripcord down, three with it up. Each pull is pulled
    out (a measured burst), held, and let go (0.20.4): only the retraction is
    judged, the pull out is never counted. A pull 30 degrees off level and one
    flipped the wrong way are rejected and retried. Its pulls never reach
    history, bests, motion or a celebration; leaving it hands pulls back to
    history. Then the steps' edges: 1,200 and 25,000 RPM retractions, a slow
    pull out the detector does not measure, a long hold (LET GO), the string
    let go too early (no measurement, retry) and a retraction too slow to
    measure (missed, retry)."""
    d = rig.dev
    settle(rig)
    began = d.mark()
    # With no bests, any pull that leaked into them would be a new best. The
    # clear saves; take the baseline after that save.
    mark = d.mark()
    d.hil('bests clear')
    d.wait('HISTORY_SAVE', 20, since=mark)
    time.sleep(1)
    before = d.status()
    bests = d.hil('bests', expect='HIL_OK bests').f
    start = d.mark()
    key(rig, 'h')
    for _ in range(WEAR_MENU_ROW):
        key(rig, 'h', 0.3)
    u = ui_state(rig)
    rig.check('B goes down the Menu to String wear check', u.get('page') == MENU_PAGE and u.get('menu') == str(WEAR_MENU_ROW), str(u))
    key(rig, 'a')
    u = ui_state(rig)
    rig.check('A on its row opens Wear check', u.get('page') == WEAR_PAGE, str(u))
    rig.screenshot('wear_check_level')

    # 1/3 Level, with a pull 30 degrees off level rejected and retried.
    ok = ('extension', 'accepted')
    wear_pull(rig, signals.wear_pull(3200), ok, 'level', 1, shots=('hold', 'wait'))
    hold_still(rig, WEAR_OFF, 30)
    wear_pull(rig, signals.wear_pull(3300), ('extension', 'rejected_level'), 'level', 1)
    rig.screenshot('wear_check_retry')
    hold_still(rig, WEAR_LEVEL, 0)
    wear_pull(rig, signals.wear_pull(3260, held_ms=3000), ok, 'level', 2, shots=('let_go',))
    wear_pull(rig, signals.wear_pull(3320), ok, 'level', 3)
    # 2/3 Pull Down; the first accepted pull fixes which way is down, so a
    # pull flipped 180 degrees is rejected.
    hold_still(rig, WEAR_DOWN, 90)
    rig.screenshot('wear_check_down')
    wear_pull(rig, signals.wear_pull(2000), ok, 'pull_down', 1)
    hold_still(rig, WEAR_LEVEL, 0)
    hold_still(rig, WEAR_UP, 90)
    wear_pull(rig, signals.wear_pull(2100), ('extension', 'rejected_flip'), 'pull_down', 1)
    rig.screenshot('wear_check_flip')
    hold_still(rig, WEAR_LEVEL, 0)
    hold_still(rig, WEAR_DOWN, 90)
    wear_pull(rig, signals.wear_pull(2040), ok, 'pull_down', 2)
    wear_pull(rig, signals.wear_pull(2080), ok, 'pull_down', 3)
    # 3/3 Pull Up.
    hold_still(rig, WEAR_LEVEL, 0)
    hold_still(rig, WEAR_UP, 90)
    wear_pull(rig, signals.wear_pull(3700), ok, 'pull_up', 1)
    wear_pull(rig, signals.wear_pull(3740), ok, 'pull_up', 2)
    done = d.mark()
    wear_pull(rig, signals.wear_pull(3780), ('extension', 'completed'), 'pull_up', 3)
    result = d.wait('WEAR_CHECK_RESULT', 2.0, since=done)
    f = result.f if result else {}
    want = {'level_rpm': 3260, 'pull_down_rpm': 2040, 'pull_up_rpm': 3740, 'rpm': (3260 + 2040 + 3740) / 3}
    rig.check('wear check result: nine retractions, averages per stage within 3%', result is not None and f.get('pulls') == '9' and
              all(abs(number(f.get(k), 0) - v) <= 0.03 * v for k, v in want.items()), result.text if result else 'no WEAR_CHECK_RESULT')
    rig.screenshot('wear_check_result')

    after = d.status()
    bests_after = d.hil('bests', expect='HIL_OK bests').f
    for tag, field in (('HISTORY_STATUS', 'records'), ('HISTORY_STATUS', 'generation'), ('HISTORY_STATUS', 'saves')):
        rig.check(f'wear check leaves {tag} {field} unchanged', before.get(tag, {}).get(field) == after.get(tag, {}).get(field),
                  f"{before.get(tag, {}).get(field)} -> {after.get(tag, {}).get(field)}")
    rig.check('wear check leaves personal bests unchanged', bests_after.get('revision') == bests.get('revision'),
              f"revision {bests.get('revision')} -> {bests_after.get('revision')}")
    rig.check('no history, motion, celebration or recap during the check',
              not any(d.since(start, t) for t in ('HISTORY_ADDED', 'MOTION_RESULT', 'CELEBRATION', 'RECAP_PRESENT')))

    # A starts again; a reset check accepts pulls from 1/3.
    key(rig, 'a')
    hold_still(rig, WEAR_LEVEL, 0)
    rig.check('A on the result starts a new check', ui_state(rig).get('page') == WEAR_PAGE)
    # The detector's window: its 1,000 RPM launch floor, and fast retractions.
    wear_pull(rig, signals.wear_pull(1200, ramp_ms=500, hold_ms=600), ok, 'level', 1)
    wear_pull(rig, signals.wear_pull(25000, ramp_ms=300, hold_ms=150), ok, 'level', 2)
    # Let go 400 ms after the pull out, before LET GO: the detector takes the
    # retraction as the pull's rewind; nothing is counted and the page asks
    # for a longer hold.
    early = d.mark()
    wear_pull(rig, signals.wear_pull(3150, held_ms=400), ('extension', 'early_release'), 'level', 2)
    rig.check('let go early: the retraction is not measured', len(d.since(early, 'LAUNCH_RESULT')) == 1)
    rig.screenshot('wear_check_early')
    # A retraction under the 1,000 RPM launch floor after LET GO: missed.
    wear_pull(rig, signals.wear_pull(800), ('extension', 'missed'), 'level', 2)
    # Pulled out slowly (600 RPM, under the launch floor), held, let go: the
    # retraction is measured although its pull out was not.
    wear_pull(rig, signals.wear_pull(3100, out_rpm=600), ('accepted',), 'level', 3, out_rpm=600)

    # A takes back the last pull, and only that one (1.0.0): 3 of 3 level is 2 of 3 again.
    undone = d.mark()
    key(rig, 'a')
    undo = d.wait('WEAR_CHECK_UNDO', 3, since=undone)
    rig.check('A undoes the last pull', undo is not None and undo.f.get('pulls') == '3' and undo.f.get('source') == 'usb_a', undo.text if undo else 'no WEAR_CHECK_UNDO')
    wear_pull(rig, signals.wear_pull(3120), ok, 'level', 3)

    # Leaving mid-check: hold B to the Menu (its row), hold B to Main; pulls go to history again.
    hold_still(rig, WEAR_DOWN, 90)
    wear_pull(rig, signals.wear_pull(2050), ok, 'pull_down', 1)
    # The page closes while the string goes back (1.0.0): the retraction is
    # still the string's, not a launch of the Menu's.
    optical = signals.wear_pull(2300, ramp_ms=700, hold_ms=900)
    rig.wait_ready(15, fusion=False)
    signals.program_optical(d, optical)
    d.hil('imu const')
    shown = d.status().get('RPM_STATUS', {})
    start = d.mark()
    d.hil('pull 60', expect='HIL_PULL')
    let_go = d.wait(lambda l: l.text.startswith('WEAR_CHECK_STEP') and l.f.get('step') == 'let_go', optical.duration_ms / 1000 + 2, since=start)
    measuring = d.wait(lambda l: l.text.startswith('RPM_STATE state=MEASURING'), 4, since=let_go.index) if let_go else None
    key(rig, 'b', 0.2)
    u = ui_state(rig)
    launch = d.wait('LAUNCH_RESULT', 6, since=measuring.index) if measuring else None
    asked = next(iter(d.since(start, 'UI_STATUS')), None)
    rig.check('hold B closed Wear check while the retraction was being measured', u.get('page') == MENU_PAGE and launch is not None and
              asked is not None and asked.index < launch.index and launch.f.get('valid') == '1', f"page={u.get('page')} {launch.text if launch else 'no LAUNCH_RESULT'}")
    time.sleep(1.5)
    rig.check('the retraction it closed on is no launch', not any(d.since(start, t) for t in ('HISTORY_ADDED', 'MOTION_RESULT', 'CELEBRATION', 'LAUNCH_METRICS')),
              ' | '.join(l.text for l in d.since(start, 'HISTORY_ADDED')))
    u = ui_state(rig)
    rig.check('hold B leaves Wear check for its Menu row', u.get('page') == MENU_PAGE and u.get('menu') == str(WEAR_MENU_ROW), str(u))
    key(rig, 'b', 0.6)
    rig.check('hold B again returns to Main', ui_state(rig).get('page') == '0')
    status = d.status().get('RPM_STATUS', {})
    rig.check('Main still shows the last launch, not the string', status.get('peak_rpm') is not None and
              all(status.get(k) == shown.get(k) for k in ('valid', 'peak_rpm')) and abs(number(status.get('peak_rpm'), 0) - 2300) > 100, str(status))
    hold_still(rig, WEAR_LEVEL, 0)
    rig.wait_ready(15)
    start = d.mark()
    r = rig.pull(signals.standard_pull(6000), signals.launch_motion(seed=41))
    rig.check_pull(r)
    rig.check('a pull after leaving Wear check is not a wear pull', not d.since(start, 'WEAR_CHECK_PULL'))
    drain_history(rig)
    wear_check_sidecar(rig)
    # The only start-over is the scenario's own A on the result; nothing
    # presses the rig's buttons.
    resets = d.since(began, 'WEAR_CHECK_RESET')
    rig.check('the only reset is the scenario A after the result', len(resets) == 1 and resets[0].f.get('source') == 'usb_a'
              and resets[0].f.get('stage') == 'complete', ' | '.join(l.text for l in resets) or 'no WEAR_CHECK_RESET')
    buttons = d.since(began, 'HIL_BUTTON')
    rig.check('no physical button edge on the rig', not buttons, ' | '.join(l.text for l in buttons[:3]))


TRAINING_PAGE, DRILLS_PAGE, TARGETS_PAGE = '19', '20', '21'  # Controls::Page::Training, Drills, Targets
TRAINING_MENU_ROW = MENU_ROWS.index('Training')
READY, RESULT, SUMMARY = '0', '1', '2'  # Training::Run::Phase
UNDER_MIN = '2'  # Training::Run::Notice::UnderMin
# The launcher 15 degrees off level at release (Top frame): outside Flat launch's
# "under 8" and a player's "under 10", inside Tilt launch's 6 to 18.
TRAINING_TILT = (0.2588, 0.0, 0.9659)


def training_state(rig):
    """`!training`: the record (base, played drills as id:best/sets), the setup (last drill, launches a set, the drill's targets, saved) and the open set."""
    line = rig.dev.hil('training', expect='HIL_OK training')
    return line.f if line else {}


def training_launch(rig, rpm, gravity, seed, label, shot=None):
    """One launch with Training's page up, the launcher still at `gravity` through
    the pull: recorded like any other launch, then marked once its motion is
    in. Returns its TRAINING_LAUNCH fields.

    Training marks the tilt the orientation filter reads as the optical burst
    ends, so this pull keeps it at the rest pose: it turns the unit about
    gravity, and the launcher is held (push and pull back cancel, 1.5 g).
    The usual launch_motion swings the unit about 80 degrees out and back,
    making the mark depend on the burst's timing, and its one-way 4 g push
    leaves the filter 12 to 16 degrees off: the first smoke read 4 to 26
    degrees for a level rest. On the host the filter (VQF) reads this pull
    about 2 degrees off level, and a 15-degree rest at about 16.5."""
    d = rig.dev
    rig.wait_ready(15)
    start = d.mark()
    r = rig.pull(signals.standard_pull(rpm), signals.launch_motion(tilt_rate_dps=250, axis=gravity, pull_g=1.5, gravity=gravity, seed=seed, held=True))
    line = d.wait('TRAINING_LAUNCH', 4.0, since=start)
    if shot and line:
        rig.screenshot(shot)
    rig.check(f'{label}: recorded in history like any launch', r.added is not None, str(r.launch))
    rig.check(f'{label}: the drill marks it, with its motion', line is not None and line.f.get('counted') == '1' and line.f.get('motion') == '1',
              line.text if line else 'no TRAINING_LAUNCH')
    rpm_seen = number(line.f.get('rpm'), 0) if line else 0
    rig.check(f'{label}: marked at the launch RPM', abs(rpm_seen - rpm) <= 0.03 * rpm, line.text if line else '')
    print('   ', label, '->', line.text if line else 'no TRAINING_LAUNCH')
    rig.scenario['pulls'].append({'label': label, 'training': line.text if line else None})
    return line.f if line else {}


def training(rig):
    """Training (1.0.0's flow) through the real buttons. The Menu's Training row
    lands on an armed page: Full power on a cleared unit, with no further
    press. Its targets are plain RPM, the same for everyone (1.0.1): with the
    record and the bests cleared, a first launch at 7,000 rpm is a miss under
    8,000 (1.0.0 had nothing to mark it against), and four over it are hits;
    two stars. A on the summary goes on to Flat launch, 6,000 rpm and up: a
    level hit at 6,500 (a miss at 1.0.0's 70% of the 10,000 just launched), a
    15-degree launch missed on its tilt, a 5,500 rpm launch missed on its
    power, a pull under Min RPM that the drill never sees and says so, two
    more hits; one star.
    Launching again on the summary starts the next set by itself, also after a
    new session, which leaves the drill on the screen; a launch followed at once
    by B and A counts too. Then the
    player's own targets: the tilt limit and the RPM each a step up, and hold B
    is back on the armed page, in a set of three whose hits leave the drill's
    stars as they were. The launches are in history. The record and the setup survive a
    reboot (Training opens on the same drill and targets); the record travels
    in the backup (format 8) and is restored from it, the setup stays the
    device's. Leaves both cleared, so later backups stay the format they were."""
    d = rig.dev
    settle(rig)
    began = d.mark()
    d.hil('training clear', expect='HIL_OK training')
    d.hil('bests clear')
    try:
        # Preflight leaves every run at Min RPM 1,000; a player's unit is at 3,000.
        line = d.hil(f'set {MIN_RPM_ROW} {MIN_RPM_DEFAULT}', expect='HIL_SET', timeout=8)
        rig.check(f'Min RPM {MIN_RPM_DEFAULT_TEXT}, the default', line is not None and line.f.get('error') == '0', line.text if line else 'none')
        d.hil('home')
        settle(rig, 1.5)
        mark = d.mark()
        d.wait('HISTORY_SAVE', 20, since=mark)
        st = training_state(rig)
        rig.check('cleared: no drill played, the drills as they come', st.get('base') == '0' and st.get('played') == 'none' and
                  st.get('last') == '0' and st.get('launches') == '5', str(st))
        hold_still(rig, WEAR_LEVEL, 0)

        # Main to an armed page: B to the Menu, B down to the row, A.
        key(rig, 'h')
        for _ in range(TRAINING_MENU_ROW):
            key(rig, 'h', 0.3)
        u = ui_state(rig)
        rig.check('B goes down the Menu to Training', u.get('page') == MENU_PAGE and u.get('menu') == str(TRAINING_MENU_ROW), str(u))
        key(rig, 'a')
        st = training_state(rig)
        rig.check('A opens Training armed: Full power, ready for launch 1 of 5', ui_state(rig).get('page') == TRAINING_PAGE and
                  st.get('open') == '1' and st.get('drill') == '0' and st.get('phase') == READY and st.get('count') == '0' and st.get('reps') == '5' and
                  st.get('ranked') == '1' and st.get('power') == '8000-0', str(st))
        rig.screenshot('training_launch')

        # Full power: five level launches, the first under the drill's 8,000 rpm.
        rpms = (7000, 9600, 10000, 9800, 9400)
        for i, rpm in enumerate(rpms):
            f = training_launch(rig, rpm, WEAR_LEVEL, 300 + i, f'Full power {i + 1}/5 at {rpm}', shot='training_hit' if i == 0 else None)
            rig.check(f'Full power {i + 1}/5: level, ' + ('over 8,000 rpm, a hit' if i else 'under 8,000 rpm, a miss on a unit with no launches'),
                      f.get('target_rpm') == '8000-0' and f.get('rep') == f'{i + 1}/5' and f.get('hit') == ('1' if i else '0') and
                      number(f.get('tilt_deg'), 99) < 5, str(f))
        done = d.wait('TRAINING_SET', 3.0, since=began)
        rig.check('Full power: four hits, two stars',
                  done is not None and done.f.get('drill') == '0' and done.f.get('hits') == '4/5' and done.f.get('stars') == '2', done.text if done else 'no TRAINING_SET')
        # The last result gives way to the summary by itself (Run::RESULT_MS), and takes A once it has settled.
        time.sleep(5.0)
        st = training_state(rig)
        rig.check('the last result gives way to the summary', st.get('phase') == SUMMARY, str(st))
        rig.screenshot('training_summary')

        # Flat launch: 6,000 rpm and up, whatever Full power's launches were.
        key(rig, 'a')
        st = training_state(rig)
        rig.check('A on the summary goes on to Flat launch, armed, 6,000 rpm and up', st.get('drill') == '1' and st.get('phase') == READY and
                  st.get('count') == '0' and st.get('power') == '6000-0', str(st))
        f = training_launch(rig, 6500, WEAR_LEVEL, 320, 'Flat launch 1/5: level, 6,500 rpm')
        rig.check('Flat launch 1/5: a hit over 6,000 rpm', f.get('hit') == '1' and f.get('target_rpm') == '6000-0', str(f))
        hold_still(rig, TRAINING_TILT, 15)
        f = training_launch(rig, 9000, TRAINING_TILT, 321, 'Flat launch 2/5: 15 degrees, 9,000 rpm', shot='training_miss_tilt')
        # The filter reads this pull's 15 degrees at about 16.5 (17.3 on rig 70:04).
        rig.check('Flat launch 2/5: missed on the tilt, read at 15 degrees', f.get('hit') == '0' and abs(number(f.get('tilt_deg'), 0) - 15) <= 4, str(f))
        hold_still(rig, WEAR_LEVEL, 0)
        f = training_launch(rig, 5500, WEAR_LEVEL, 322, 'Flat launch 3/5: level, 5,500 rpm', shot='training_miss_power')
        rig.check('Flat launch 3/5: missed on power under 6,000 rpm', f.get('hit') == '0' and number(f.get('tilt_deg'), 99) < 8.5 and
                  number(f.get('rpm'), 9999) < 5999, str(f))
        # Under Min RPM (3,000 by default): never recorded, so never the drill's; the page says so.
        rig.wait_ready(15)
        start = d.mark()
        # Held and turned about gravity like training_launch's: the usual push leaves the filter tilted for the next launch.
        rig.pull(signals.standard_pull(2500), signals.launch_motion(tilt_rate_dps=250, axis=WEAR_LEVEL, pull_g=1.5, seed=323, held=True),
                 until='LAUNCH_BELOW_MIN')
        time.sleep(1.0)
        st = training_state(rig)
        rig.check('under Min RPM: kept back, not marked, the set waits and says so',
                  d.since(start, 'LAUNCH_BELOW_MIN') and not d.since(start, 'TRAINING_LAUNCH') and st.get('count') == '3' and st.get('notice') == UNDER_MIN, str(st))
        rig.screenshot('training_under_min')
        for i in (4, 5):
            f = training_launch(rig, 9000, WEAR_LEVEL, 320 + i, f'Flat launch {i}/5: level, 9,000 rpm')
            rig.check(f'Flat launch {i}/5: a hit', f.get('hit') == '1', str(f))
        flat = d.wait(lambda l: l.text.startswith('TRAINING_SET') and l.f.get('drill') == '1', 3.0, since=began)
        rig.check('Flat launch: three hits of five, one star', flat is not None and flat.f.get('hits') == '3/5' and flat.f.get('stars') == '1',
                  flat.text if flat else 'no TRAINING_SET')
        key(rig, 'a')
        st = training_state(rig)
        rig.check('A on the last result shows the summary', st.get('phase') == SUMMARY, str(st))
        # New session, as the phone sends it: the drill stays the page drawn, so
        # the next launch opens no recap over it (1.0.0; Main was drawn before).
        start = d.mark()
        key(rig, 'n')
        rig.check('a new session starts', bool(d.since(start, 'HISTORY_SESSION')))
        rig.screenshot('training_new_session')
        f = training_launch(rig, 9000, WEAR_LEVEL, 330, 'Launched again on the summary')
        rig.check('a launch on the summary is the first of the next set', f.get('drill') == '1' and f.get('rep') == '1/5' and f.get('hit') == '1', str(f))
        rig.check('after a new session the drill is still on the screen: no recap over it', ui_state(rig).get('page') == TRAINING_PAGE and
                  not d.since(start, 'MAIN_FEEDBACK shown=1'), str([l.text for l in d.since(start, 'MAIN_FEEDBACK')]))

        # B to the drills and A back at once, before the motion is in where the
        # link is quick enough: the launch counts whichever comes first.
        rig.wait_ready(15)
        start = d.mark()
        rig.pull(signals.standard_pull(9000), signals.launch_motion(tilt_rate_dps=250, axis=WEAR_LEVEL, pull_g=1.5, seed=331, held=True),
                 until='HISTORY_ADDED')
        key(rig, 'h', 0.05)
        key(rig, 'a', 0.05)
        line = d.wait('TRAINING_LAUNCH', 4.0, since=start)
        rig.check('a launch counts after a look at the drills', line is not None and line.f.get('counted') == '1' and line.f.get('rep') == '2/5' and
                  ui_state(rig).get('page') == TRAINING_PAGE, line.text if line else 'no TRAINING_LAUNCH')

        # The player's own targets, from the armed page: A Targets, A the tilt's next value, hold B back.
        key(rig, 'a')
        st = training_state(rig)
        rig.check('A on a result goes to the next launch', st.get('phase') == READY and st.get('count') == '2', str(st))
        key(rig, 'a')
        rig.check('A opens Targets', ui_state(rig).get('page') == TARGETS_PAGE)
        rig.screenshot('training_targets')
        key(rig, 'a')       # tilt: 8 up to 10
        key(rig, 'h', 0.3)
        key(rig, 'a')       # RPM: 6,000 up to 6,500
        key(rig, 'h', 0.3)
        key(rig, 'o', 0.6)  # hold A: 5 launches back to 3
        key(rig, 'b', 0.6)
        st = training_state(rig)
        rig.check('hold B: armed again on the new targets, a set of 3 that is not ranked', ui_state(rig).get('page') == TRAINING_PAGE and
                  st.get('phase') == READY and st.get('count') == '0' and st.get('reps') == '3' and st.get('tilt') == '0-10' and st.get('power') == '6500-0' and
                  st.get('ranked') == '0', str(st))
        for i in range(3):
            f = training_launch(rig, 9000, WEAR_LEVEL, 340 + i, f'Own targets {i + 1}/3')
            rig.check(f'Own targets {i + 1}/3: a hit', f.get('hit') == '1' and f.get('rep') == f'{i + 1}/3' and f.get('target_rpm') == '6500-0', str(f))
        own = d.wait(lambda l: l.text.startswith('TRAINING_SET') and l.f.get('ranked') == '0', 3.0, since=began)
        rig.check("own targets: three hits, no stars, the drill's best as it was", own is not None and own.f.get('hits') == '3/3' and
                  own.f.get('stars') == '0' and own.f.get('best_stars') == '1' and own.f.get('sets') == '1', own.text if own else 'no TRAINING_SET')
        added = d.since(began, 'HISTORY_ADDED')
        rig.check('every launch a drill marked is in history (the one under Min RPM is not)', len(added) == 15, f'{len(added)} HISTORY_ADDED')
        key(rig, 'h')
        rig.check('B opens the drills', ui_state(rig).get('page') == DRILLS_PAGE)
        rig.screenshot('training_drills')
        key(rig, 'b', 0.6)
        rig.check('hold B: back on the drill', ui_state(rig).get('page') == TRAINING_PAGE)
        key(rig, 'b', 0.6)
        u = ui_state(rig)
        rig.check('hold B once more: back on the Menu', u.get('page') == MENU_PAGE, str(u))
        key(rig, 'b', 0.6)

        # The record and the setup are saved with the settings, once off Training: they survive a reboot.
        settle(rig, 4)
        want = training_state(rig)
        rig.check('the record: Full power 2 stars, Flat launch 1 star, each ranked set once',
                  want.get('played') == '0:2/1,1:1/1' and want.get('base') == '0', str(want))
        rig.check('the setup is saved: Flat launch last, tilt 0-10, 6,500 rpm and up, sets of 3',
                  want.get('saved') == '1' and want.get('last') == '1' and want.get('tilt') == '0-10' and want.get('power') == '6500-0' and
                  want.get('launches') == '3', str(want))
        start = d.mark()
        d.hil('reboot', expect='HIL_REBOOT')
        restarted(rig, start, rig.boot_id)
        st = training_state(rig)
        kept = ('base', 'played', 'last', 'launches', 'tilt', 'power')
        rig.check('after a reboot the record and the setup are the same', all(st.get(k) == want.get(k) for k in kept), str(st))

        # The record in the backup (format 8), and back from it; the setup is the device's own.
        text = d.backup()
        begin = next((l for l in text.splitlines() if l.startswith('BACKUP_BEGIN')), '')
        rig.check('backup: format 8, carrying Training', 'format=8' in begin and 'training=1' in begin, begin)
        d.hil('training clear', expect='HIL_OK training')
        settle(rig, 4)
        start = d.mark()
        d.restore(text)
        cut_boot(rig, start)
        st = training_state(rig)
        rig.check('restored from the backup: the record is back, the setup is not in it', st.get('base') == want.get('base') and
                  st.get('played') == want.get('played') and st.get('last') == '0' and st.get('launches') == '5', str(st))
    finally:
        d.hil('training clear', expect='HIL_OK training')
        line = d.hil(f'set {MIN_RPM_ROW} {MIN_RPM_OFF}', expect='HIL_SET', timeout=8)
        d.hil('home')
        settle(rig, 4)
    rig.check('Min RPM back at 1000', line is not None and line.f.get('error') == '0', line.text if line else 'none')
    text = d.backup()
    begin = next((l for l in text.splitlines() if l.startswith('BACKUP_BEGIN')), '')
    rig.check('cleared again: the backup no longer carries Training', 'training=0' in begin and 'format=8' not in begin, begin)
    buttons = d.since(began, 'HIL_BUTTON')
    rig.check('no physical button edge on the rig', not buttons, ' | '.join(l.text for l in buttons[:3]))


def open_wear_check(rig):
    """From Main: B until the Menu is on its row (a recap still on Main takes
    the first B), then A opens it."""
    for _ in range(10):
        u = ui_state(rig)
        if u.get('page') == MENU_PAGE and u.get('menu') == str(WEAR_MENU_ROW):
            break
        key(rig, 'h', 0.3)
    key(rig, 'a')
    return ui_state(rig).get('page') == WEAR_PAGE


def wear_check_sidecar(rig):
    """Settings, Mounting = Sidecar (0.20.4, owner): the tilt is read in the
    Sidecar frame. The unit on its side is level and accepted, the Top level
    pose (screen up) is 90 degrees off and refused, and the ripcord poses work
    as on Top. The page names its Mounting. Mounting goes back to Top."""
    d = rig.dev
    line = d.hil(f'set {MOUNT_ROW} 1', expect='HIL_SET')
    try:
        rig.check('Mounting set to Sidecar', line is not None and line.f.get('error') == '0', line.text if line else 'no HIL_SET')
        d.hil('home')
        mount = d.status().get('MOUNT_STATUS', {})
        rig.check('IMU maps the Sidecar frame to the launcher', mount.get('selected') == 'Sidecar' and mount.get('imu_frame') == 'Sidecar'
                  and mount.get('accel_gyro_frame') == 'launcher', str(mount))
        hold_still(rig, WEAR_SIDECAR_LEVEL, 0)
        rig.check('Sidecar: the Menu row opens String wear check', open_wear_check(rig))
        rig.screenshot('wear_check_sidecar')
        ok = ('extension', 'accepted')
        wear_pull(rig, signals.wear_pull(3150), ok, 'level', 1)
        hold_still(rig, WEAR_LEVEL, 90)
        wear_pull(rig, signals.wear_pull(3250), ('extension', 'rejected_level'), 'level', 1)
        hold_still(rig, WEAR_SIDECAR_LEVEL, 0)
        wear_pull(rig, signals.wear_pull(3200), ok, 'level', 2)
        wear_pull(rig, signals.wear_pull(3300), ok, 'level', 3)
        hold_still(rig, WEAR_DOWN, 90)
        wear_pull(rig, signals.wear_pull(2100), ok, 'pull_down', 1)
    finally:
        d.hil('home')
        line = d.hil(f'set {MOUNT_ROW} 0', expect='HIL_SET')
        d.hil('home')
        hold_still(rig, WEAR_LEVEL, 0)
        mount = d.status().get('MOUNT_STATUS', {})
        rig.check('Mounting back to Top', line is not None and line.f.get('error') == '0' and mount.get('selected') == 'Top', str(mount))



def flushed_off(rig, start, recheck_s):
    """After `!flushpull`: the off it asked for, the unit's USB-retained standby
    and its return by the timer re-check. (POWER_OFF line or None, the lines
    from `start` to it.)"""
    d = rig.dev
    off = d.wait(lambda l: l.text.startswith(('POWER_OFF reason=power_key', 'POWER_KEY_OFF', 'POWER_KEY_IGNORED')), 30, since=start)
    lines = d.since(start)
    if off is not None:
        lines = [l for l in lines if l.index <= off.index]
    rig.check('the side key power-off path ran and saved', off is not None and off.text.startswith('POWER_OFF reason=power_key') and
              ' saved=1' in off.text, off.text if off else 'none')
    if off is not None:
        d.wait('HOST_DISCONNECT', 15, since=off.index)
        if d.wait(lambda l: l.text.startswith(('HOST_RECONNECT', 'HIL_BOOT')), recheck_s + 60, since=off.index) is None:
            d.reopen(30)
    before = rig.boot_id
    status = rig.hil_boot()
    rig.check('it came back by itself after the re-check', status.get('boot_id') not in (None, before), f"boot_id {before} -> {status.get('boot_id')}")
    rig.idle_sources()
    rig.boot_id = status.get('boot_id')
    rig.scenario['start_line'] = d.mark()
    time.sleep(1.5)
    settle(rig)
    return off, lines


def shutdown_pull(rig, recheck_s=20):
    """A pull whose result the side key's shutdown flush drains: the
    burst ended between the loop's drain and the off. Through 0.20.10 the flush
    had its own copy of the loop's handling: it saved a Wear check retraction
    as a practice pull (a best, a motion capture, a start mark) and printed no
    LAUNCH_RESULT or HISTORY_ADDED. Both now go through routeEvent.
    `!flushpull <s>` leaves the next result for the flush and asks the off as
    soon as the detector counts the pull (HIL_FLUSH_PULL); the USB-retained
    standby re-checks after s seconds and boots. By name, not in `all`: the
    unit leaves USB twice for about 20 s (as usb_standby).

    1. Wear check, a retraction drained by the flush: LAUNCH_RESULT and its
       WEAR_CHECK_PULL (accepted) after HIL_FLUSH_PULL, no HISTORY_ADDED,
       MOTION_RESULT or CELEBRATION; history and bests unchanged.
    2. Main, a pull drained by the flush: LAUNCH_RESULT and HISTORY_ADDED after
       HIL_FLUSH_PULL, its motion captured, no celebration (CELEBRATION
       celebrate=0: the unit is powering off), saved: one more record."""
    d = rig.dev
    settle(rig)
    # With no bests, a retraction that leaked into them would be a new best.
    mark = d.mark()
    d.hil('bests clear')
    d.wait('HISTORY_SAVE', 20, since=mark)
    time.sleep(1)
    before = d.status().get('HISTORY_STATUS', {})
    bests = d.hil('bests', expect='HIL_OK bests').f
    rig.check('Wear check opens from the Menu', open_wear_check(rig))
    hold_still(rig, WEAR_LEVEL, 0)

    # 1. Wear check. Armed at LET GO, after the pull out's result went through the loop.
    optical = signals.wear_pull(3200, held_ms=3000)
    rig.wait_ready(15, fusion=False)
    signals.program_optical(d, optical)
    d.hil('imu const')
    start = d.mark()
    d.hil('pull 60', expect='HIL_PULL')
    let_go = d.wait(lambda l: l.text.startswith('WEAR_CHECK_STEP') and l.f.get('step') == 'let_go', optical.duration_ms / 1000 + 2, since=start)
    rig.check('Wear check: the pull out went through the loop to LET GO', let_go is not None)
    armed = d.hil(f'flushpull {recheck_s}', expect='HIL_OK flushpull')
    off, lines = flushed_off(rig, start, recheck_s)
    held = next((l for l in lines if l.text.startswith('HIL_FLUSH_PULL')), None)
    after_held = [l for l in lines if held and l.index > held.index]
    launch = next((l for l in after_held if l.text.startswith('LAUNCH_RESULT')), None)
    wear = [l for l in lines if l.text.startswith('WEAR_CHECK_PULL')]
    rig.check('Wear check: the off was asked once the retraction was counted', armed is not None and held is not None, held.text if held else 'no HIL_FLUSH_PULL')
    rig.check('Wear check: the flush printed the retraction\'s LAUNCH_RESULT', launch is not None and launch.f.get('valid') == '1' and
              abs(number(launch.f.get('peak_rpm'), 0) - optical.expected_rpm) <= 0.03 * optical.expected_rpm, launch.text if launch else 'none')
    rig.check('Wear check: the drained retraction went to Wear check (extension, then accepted after HIL_FLUSH_PULL)',
              [l.f.get('outcome') for l in wear] == ['extension', 'accepted'] and held is not None and wear[-1].index > held.index and
              abs(number(wear[-1].f.get('rpm'), 0) - optical.expected_rpm) <= 0.03 * optical.expected_rpm, ' | '.join(l.text for l in wear) or 'none')
    rig.check('Wear check: no practice pull, motion capture or celebration from the drained retraction',
              not any(l.text.startswith(('HISTORY_ADDED', 'MOTION_RESULT', 'CELEBRATION', 'LAUNCH_METRICS')) for l in lines))
    rig.check('Wear check: POWER_OFF saved the records there were', off is not None and off.f.get('records') == before.get('records'),
              f"{before.get('records')} -> {off.f.get('records') if off else None}")
    after = d.status().get('HISTORY_STATUS', {})
    bests_after = d.hil('bests', expect='HIL_OK bests').f
    rig.check('Wear check: history unchanged after the reboot', after.get('records') == before.get('records'),
              f"records {before.get('records')} -> {after.get('records')}")
    rig.check('Wear check: personal bests unchanged after the reboot', bests_after.get('revision') == bests.get('revision'),
              f"revision {bests.get('revision')} -> {bests_after.get('revision')}")

    # 2. Main (the boot's page).
    d.hil('home')
    rig.check('Main after the boot', ui_state(rig).get('page') == '0', str(ui_state(rig)))
    rig.wait_ready(15)
    optical = signals.standard_pull(7000)
    signals.program_optical(d, optical)
    signals.program_imu(d, signals.launch_motion(seed=93))
    armed = d.hil(f'flushpull {recheck_s}', expect='HIL_OK flushpull')
    start = d.mark()
    d.hil('pull 60', expect='HIL_PULL')
    off, lines = flushed_off(rig, start, recheck_s)
    held = next((l for l in lines if l.text.startswith('HIL_FLUSH_PULL')), None)
    after_held = [l for l in lines if held and l.index > held.index]
    def first(tag):
        return next((l for l in after_held if l.text.startswith(tag)), None)
    launch, added, celebration, motion = first('LAUNCH_RESULT'), first('HISTORY_ADDED'), first('CELEBRATION'), first('MOTION_RESULT')
    rig.check('Main: the off was asked once the pull was counted', armed is not None and held is not None, held.text if held else 'no HIL_FLUSH_PULL')
    rig.check('Main: the flush printed LAUNCH_RESULT and HISTORY_ADDED', launch is not None and added is not None and
              abs(number(added.f.get('rpm'), 0) - optical.expected_rpm) <= 0.03 * optical.expected_rpm,
              ' | '.join(l.text for l in (launch, added) if l) or 'none')
    rig.check('Main: a pull drained at power-off celebrates nothing', celebration is not None and celebration.f.get('celebrate') == '0',
              celebration.text if celebration else 'no CELEBRATION')
    rig.check('Main: its motion was captured before the off', motion is not None, motion.text if motion else 'no MOTION_RESULT')
    want = str(min(int(before.get('records', '0')) + 1, HISTORY_RECORDS))  # a full history keeps its size
    rig.check('Main: POWER_OFF saved the drained pull', off is not None and off.f.get('records') == want,
              f"{before.get('records')} -> {off.f.get('records') if off else None}")
    after = d.status().get('HISTORY_STATUS', {})
    rig.check('Main: the drained pull survives the reboot', after.get('records') == want, f"records {before.get('records')} -> {after.get('records')}")
    drain_history(rig)


MIC_PAGE = '11'  # Controls::Page::Analysis (0.21.0; Mic RPM's value through 0.20.11)
MIC_WARMUP_S = 1.0  # MicListener::WARMUP_MS: the ES8311 gives zeros until then
MIC_ROW = MENU_ROWS.index('Analysis')


def mic_wait(rig, state, timeout, since):
    """The session reaching `state`, by its own MIC_STATE line."""
    return rig.dev.wait(lambda l: l.text.startswith('MIC_STATE ') and l.f.get('state') == state, timeout, since=since)


def mic_open(rig):
    """The page by its Menu row, as an owner reaches it; returns MIC_STATE on."""
    d = rig.dev
    d.hil('home')
    start = d.mark()
    for _ in range(MIC_ROW + 4):  # a recap still on Main takes the first B
        u = ui_state(rig)
        if u.get('page') == MENU_PAGE and u.get('menu') == str(MIC_ROW):
            break
        key(rig, 'h', 0.2)
    key(rig, 'a', 0.1)
    return mic_wait(rig, 'on', 4, start)


def mic_tone_pull(rig, rpm, tone):
    """A scripted pull with the sound of `tone` (hz, fall, seconds, noise_s) after it."""
    d = rig.dev
    rig.wait_ready(15, fusion=False)
    d.hil('mictone ' + ' '.join(str(v) for v in tone), expect='HIL_OK')
    return rig.pull(signals.standard_pull(rpm), wait_motion=False)


def mic_spin(rig, launch, timeout, since):
    return rig.dev.wait(lambda l: l.text.startswith('MIC_SPIN ') and l.f.get('launch') == launch, timeout, since=since)


def analysis_stop(rig, after_s):
    """Tap B `after_s` seconds from now, as a player does when the Bey stops.
    Analysis (0.21.0) follows a spin until it is stopped, a newer launch takes
    over or its time limit; the Mic RPM page's follow ended on silence, and
    MIC_SPIN comes when the follow ends."""
    time.sleep(after_s)
    key(rig, 'h', 0.2)


def gaps_beyond_saves(lines, before=0):
    """The IMU gaps in `lines` that a history log save does not explain.

    Every status reprints the unit's recent gaps (MOTION_GAP n=...), so only
    those numbered past `before`, the gaps count when the window opened, are
    new: in HIL all (0.20.7 gate) a gap from an earlier scenario was counted.

    A log append runs without an IMU quiet window (its comment says why), so its
    flash stall can stretch a poll past the 35 ms that counts as a gap. The
    0.20.5 release gate's run, with no mic, has two: 41,872 and 44,799 us, polls
    of 17-19 ms, on saves. Only that shape, on a save, passes here.

    A gap carries the unit's uptime (at_ms) and a save only the host's read
    time, so the two clocks are tied by the HIL_STATUS lines in the window:
    each prints uptime_ms as it is sent, and the smallest difference is the one
    the host read soonest. LAUNCH_RESULT cannot tie them: its t_us is the
    launch and it prints when the pull has ended, a second later, which put a
    save's gap a second after its save (0.20.9 gate: 1.04 s against 0.03 s)."""
    offsets = [l.t - number(l.f.get('uptime_ms'), 0) / 1000 for l in lines
               if l.text.startswith('HIL_STATUS ') and 'uptime_ms' in l.f]
    saves = [l.t for l in lines if l.text.startswith('HISTORY_SAVE ')]
    seen, unexplained = {}, []
    for line in lines:
        if line.text.startswith('MOTION_GAP ') and number(line.f.get('n'), 0) > before:
            seen[line.f.get('at_ms')] = line.f
    for at, f in seen.items():
        stretched = number(f.get('gap_us'), 1e9) < 60000 and number(f.get('polls'), 99) <= 4 and number(f.get('max_poll_us'), 0) >= 10000
        when = int(at) / 1000 + min(offsets) if offsets else None
        if not (stretched and when is not None and any(abs(t - when) < 0.3 for t in saves)):
            unexplained.append(f)
    return len(seen), unexplained


def mic_gaps_beyond_saves(rig, start, before=0):
    """gaps_beyond_saves over the rig's lines since `start`; the caller reads a
    status inside that window first, for the clock tie."""
    return gaps_beyond_saves(rig.dev.since(start), before)


SAVE_STALL_POLLS = 3  # a save's stall counts under 60 ms (gaps_beyond_saves) and a poll is 20 ms


def missed_polls_beyond_saves(lines, base, after):
    """The polls the IMU task missed between two counter readings that the
    history log saves in `lines` do not cover.

    The same flash stall that stretches a poll into a gap (gaps_beyond_saves)
    can instead fall while the task sleeps and wake it a period late: a late
    poll that skips ahead, with nothing lost (the FIFO holds the samples). On
    the 14:C1 rig every save in mic_page did that (0.20.9 gate: nine saves of
    17-24 ms, one missed poll each, no gap), where the 7C:E8 rig's saves made
    none. Each save covers what a stall under 60 ms can skip; anything past
    that, or with no save, is the mic's."""
    saves = sum(1 for l in lines if l.text.startswith('HISTORY_SAVE '))
    return max(0, after['missed_polls'] - base['missed_polls'] - SAVE_STALL_POLLS * saves)


def mic_counters(block):
    motion = block.get('MOTION_STATUS', {})
    return {k: int(number(motion.get(k), 0)) for k in ('gaps', 'gate_misses', 'late_polls', 'missed_polls')}


def mic_page(rig):
    """Analysis's mic on a device (the Mic RPM page's through 0.20.11, which
    Analysis replaced in 0.21.0): off until the page opens, the mic up and down
    without holding the IMU bus, the heap floor kept, the speaker given back by
    every way out, and a reading's real cost at 80 MHz with the page open.

    The sound is synthetic (`!mictone`, hil_mic.h, replacing each captured chunk),
    so this proves timing, memory and paths, not what the mic hears. The speaker
    is exercised for real.

    It starts from a fresh boot: MIC_STATUS's maxima (stop_max_ms,
    behind_max_ms) and the heap's low-water count from boot, and in HIL all
    sleep_blockers' deliberately stuck stop (30 s) runs earlier in the same one.
    """
    reboot(rig)
    d = rig.dev
    floor = heap_floor(rig)
    d.hil(f'micfloor {floor}', expect='HIL_OK')
    d.hil('home')
    before = d.status()
    mic = before.get('MIC_STATUS', {})
    rig.check('the mic is off until the page opens', mic.get('state') == 'off', str(mic))
    heap_off = int(number(before.get('HEAP_STATUS', {}).get('dma_free'), 0))
    ui = before.get('PERF', {})
    stalls = int(number(ui.get('ui_stalls'), 0))
    rig.note(f'dma_free {heap_off} with the mic off, floor {floor}')

    # Up, by the Menu row.
    started = mic_open(rig)
    rig.check('the Menu row opens the page and starts the mic', started is not None and ui_state(rig).get('page') == MIC_PAGE, str(ui_state(rig)))
    rig.screenshot('mic_warming')
    time.sleep(1.5)
    rig.screenshot('mic_ready')
    on = d.status()
    mic, heap = on.get('MIC_STATUS', {}), on.get('HEAP_STATUS', {})
    # The mic's own low-water (MIC_STATUS heap_low, taken each loop pass while it
    # runs), not dma_min_free: that is since boot, and in HIL all an earlier
    # scenario's effect preview had already taken it under the floor (0.20.6's
    # all run too) before this page opened.
    rig.check('the DMA heap stays above the floor with the mic on', min(int(number(heap.get('dma_free'), 0)), int(number(mic.get('heap_low'), 0))) >= floor,
              f"dma_free={heap.get('dma_free')} mic heap_low={mic.get('heap_low')} floor={floor} (since boot: dma_min_free={heap.get('dma_min_free')})")
    rig.check('a codec write holds the IMU gate for under 5 ms', 0 < int(number(mic.get('gate_max_us'), 0)) < 5000, f"gate_max_us={mic.get('gate_max_us')}")
    rig.check('the mic starts within 2 s', 0 < int(number(mic.get('start_ms'), 0)) < 2000, f"start_ms={mic.get('start_ms')}")
    rig.check('no speaker power while it runs', on.get('SOUND_STATUS', {}).get('powered') == '0', str(on.get('SOUND_STATUS')))
    rig.note(f"mic on: dma_free={heap.get('dma_free')} (was {heap_off}) psram_free={heap.get('psram_free')} start_ms={mic.get('start_ms')} gate_max_us={mic.get('gate_max_us')}")

    prior = number(before.get('MIC_BENCH', {}).get('runs'), -1)
    rig.check('opening the page leaves the bench idle', prior >= 0 and number(on.get('MIC_BENCH', {}).get('runs'), -1) == prior, str(on.get('MIC_BENCH')))
    d.write('Y\n')
    # It runs at the idle priority: with Analysis's page drawing and the status
    # polled every second it can wait (0.21.0 smoke: none within 20 s).
    deadline = time.time() + 60
    block = on
    while time.time() < deadline and number(block.get('MIC_BENCH', {}).get('runs'), -1) <= prior:
        time.sleep(3)
        block = d.status()
    bench = block.get('MIC_BENCH', {})
    rig.check('USB Y ran the bench', number(bench.get('runs'), -1) > prior, str(bench))
    # The bench times each FFT once, by wall clock, in an idle-priority task: a
    # frame drawn in between lands in either figure (HIL all, 0.20.7 gate:
    # esp-dsp 31,113 us against 10,732, the smoke 7,986 against 8,684). Up to
    # three runs (USB Y), each FFT's fastest: preemption only ever adds.
    runs = [bench]
    while len(runs) < 3 and min(number(b.get('fft_us'), 1e9) for b in runs) > min(number(b.get('plain_fft_us'), 1e9) for b in runs):
        have = number(block.get('MIC_BENCH', {}).get('runs'), 0)
        d.write('Y\n')
        deadline = time.time() + 20
        while time.time() < deadline and number(block.get('MIC_BENCH', {}).get('runs'), 0) <= have:
            time.sleep(1)
            block = d.status()
        runs.append(block.get('MIC_BENCH', {}))
    fft, plain = min(number(b.get('fft_us'), 1e9) for b in runs), min(number(b.get('plain_fft_us'), 1e9) for b in runs)
    rig.check('esp-dsp and the portable FFT agree', all(number(b.get('fft_error'), 1) < 0.001 for b in runs) and 0 < fft <= plain,
              f'fastest of {len(runs)}: esp-dsp {fft:.0f} us, portable {plain:.0f} us; ' + ' | '.join(str(b) for b in runs))
    rig.note('bench at 80 MHz: ' + ' '.join(f'{k}={v}' for k, v in bench.items()))

    # A 30 s spin with the page open: past the 8 s ring, where a slow tracker
    # falls off. It must keep up, and cost under 50 ms a reading.
    base = mic_counters(block)
    start = d.mark()
    r = mic_tone_pull(rig, 7500, (118, 1, 30, 0.5))
    rig.check('a pull on the page is measured', r.valid and abs(r.rpm - 7500) <= 7500 * 0.03, r.summary())
    analysis_stop(rig, 31)
    spin = mic_spin(rig, r.launch.get('launches'), 10, start)
    rig.check('MIC_SPIN reports the spin', spin is not None)
    rig.screenshot('mic_spin')
    block = d.status()
    mic = block.get('MIC_STATUS', {})
    rig.check('the tracker keeps up past the ring', number(mic.get('behind_max_ms'), 1e9) < 1000 and mic.get('overruns') == '0',
              f"behind_max_ms={mic.get('behind_max_ms')} overruns={mic.get('overruns')}")
    rig.check('no capture chunk lost or late', mic.get('late_chunks') == '0' and mic.get('record_misses') == '0' and mic.get('lost_steps') == '0', str(mic))
    if spin:
        f = spin.f
        rig.check('the spin is heard from the prior, at one cycle a turn', f.get('cycles') == '1' and abs(number(f.get('first_hz'), 0) - 118) <= 3, spin.text)
        rig.check('the first reading comes within 1.5 s', 0 < number(f.get('first_ms'), 0) <= 1500, spin.text)
        rig.check('the spin is followed to its end', number(f.get('valid'), 0) >= 100, spin.text)
        rig.note('spin: ' + spin.text)
    readings = {l.f.get('search'): l.f for l in d.since(0, 'MIC_READING ')}
    rig.note('readings: ' + str(readings))
    near = readings.get('near', {})
    rig.check('a locked reading costs under 50 ms with the page open', 0 < number(near.get('mean_us'), 0) < 50000, str(near))
    rig.check('a search reading fits its 100 ms hop', 0 < number(readings.get('prior', {}).get('mean_us'), 0) < 100000, str(readings.get('prior')))
    after = mic_counters(block)
    gaps, unexplained = mic_gaps_beyond_saves(rig, start, base['gaps'])
    rig.check('no IMU gap with the mic on, beyond a history save\'s', after['gaps'] - base['gaps'] == gaps and not unexplained, f'{base} -> {after}; {gaps} logged; unexplained {unexplained}')
    beyond = missed_polls_beyond_saves(d.since(start), base, after)
    rig.check('no missed poll or gate miss with the mic on, beyond a history save\'s', beyond == 0 and after['gate_misses'] == base['gate_misses'],
              f'{base} -> {after}; {beyond} missed beyond the saves')
    rig.check('the UI did not stall', int(number(block.get('PERF', {}).get('ui_stalls'), 0)) == stalls, str(block.get('PERF')))

    # The page's worst frame, with the tracker idle.
    d.hil('micframe', expect='HIL_OK')
    time.sleep(0.6)
    rig.screenshot('mic_long')
    rig.note(f"max_draw_us={d.status().get('PERF', {}).get('max_draw_us')}")

    # Two sound cycles a turn.
    start = d.mark()
    r = mic_tone_pull(rig, 7500, (236, 2, 4, 0.5))
    analysis_stop(rig, 5)
    spin = mic_spin(rig, r.launch.get('launches') if r.launch else '', 10, start)
    rig.check('a tone at twice the turn rate reads as two cycles a turn', spin is not None and spin.f.get('cycles') == '2', spin.text if spin else 'none')

    # A new pull takes over from the spin being heard, on the same mic.
    start = d.mark()
    first = mic_tone_pull(rig, 7500, (118, 1, 30, 0.5))
    time.sleep(3)
    second = mic_tone_pull(rig, 6000, (94, 1, 3, 0.5))
    spin = mic_spin(rig, first.launch.get('launches') if first.launch else '', 5, start)
    rig.check('a new pull ends the last spin at once', spin is not None, str(first.launch))
    analysis_stop(rig, 4)
    spin = mic_spin(rig, second.launch.get('launches') if second.launch else '', 10, start)
    rig.check('the new pull is followed from its own prior', spin is not None and abs(number(spin.f.get('first_hz'), 0) - 94) <= 3, spin.text if spin else 'none')

    # The owner's a8ee2234 session: pulls 3-6 were never analyzed (frames=0,
    # overruns=4), each taken with its release over 8 s behind the ring.
    def heard(label, spin, fresh=True):
        rig.check(f'{label}: heard', spin is not None and number(spin.f.get('frames'), 0) > 0 and number(spin.f.get('valid'), 0) > 0, spin.text if spin else 'none')
        if spin and fresh:
            rig.check(f'{label}: taken at once, from its release', number(spin.f.get('wake_ms'), 1e9) < 500 and spin.f.get('skipped_ms') == '0', spin.text)
        if spin:
            rig.note(f'{label}: ' + spin.text)

    # Back to back, as the owner pulls: each relaunch while the last is heard.
    start = d.mark()
    pulls = []
    for rpm, hz in ((7000, 110), (6500, 102), (6200, 97)):
        pulls.append(mic_tone_pull(rig, rpm, (hz, 1, 20, 0.5)))
        time.sleep(4)
    analysis_stop(rig, 17)  # the last one's tone has ended
    for i, r in enumerate(pulls):
        heard(f'back-to-back pull {i + 1}', mic_spin(rig, r.launch.get('launches') if r.launch else '', 40, start))

    # After a spin followed to its end, the next pull is still heard.
    start = d.mark()
    r = mic_tone_pull(rig, 7500, (118, 1, 20, 0.5))
    analysis_stop(rig, 21)
    mic_spin(rig, r.launch.get('launches') if r.launch else '', 10, start)
    start = d.mark()
    r = mic_tone_pull(rig, 6500, (102, 1, 6, 0.5))
    analysis_stop(rig, 7)
    heard('a pull after a long follow', mic_spin(rig, r.launch.get('launches') if r.launch else '', 10, start))

    # A result that reaches the task 9 s late: the ring has lost the release,
    # and the spin is heard from its oldest sample on the spin's own clock.
    before = d.status().get('MIC_STATUS', {})
    d.hil('miclag 9000', expect='HIL_OK')
    start = d.mark()
    r = mic_tone_pull(rig, 7500, (118, 1, 25, 0.5))
    analysis_stop(rig, 26)
    spin = mic_spin(rig, r.launch.get('launches') if r.launch else '', 15, start)
    d.hil('miclag 0', expect='HIL_OK')
    heard('a release the ring has lost', spin, fresh=False)
    after = d.status().get('MIC_STATUS', {})
    if spin:
        rig.check('the lost seconds are skipped, not the spin', 8000 <= number(spin.f.get('lag_ms'), 0) and number(spin.f.get('skipped_ms'), 0) > 0
                  and number(spin.f.get('first_ms'), 0) >= number(spin.f.get('skipped_ms'), 0), spin.text)
    rig.check('a late start is counted as one', number(after.get('late_starts'), 0) == number(before.get('late_starts'), 0) + 1, f'{before} -> {after}')

    # Out and back in, then a pull.
    key(rig, 'b', 0.1)
    mic_open(rig)
    time.sleep(1.2)
    start = d.mark()
    r = mic_tone_pull(rig, 6800, (106, 1, 6, 0.5))
    analysis_stop(rig, 7)
    heard('a pull after reopening the page', mic_spin(rig, r.launch.get('launches') if r.launch else '', 10, start))
    mic = d.status().get('MIC_STATUS', {})
    rig.check('no spin dropped mid-way', mic.get('overruns') == '0', str(mic))
    rig.check('the stop in between was quick', 0 < number(mic.get('stop_max_ms'), 0) < 500, str(mic))

    # Every way out, each with the mic down and the memory back.
    def gone(label, way, heap_slack=512):
        start = d.mark()
        way()
        off = mic_wait(rig, 'off', 2, start)
        rig.check(f'{label}: the mic stops', off is not None)
        time.sleep(0.4)
        block = d.status()
        now = int(number(block.get('HEAP_STATUS', {}).get('dma_free'), 0))
        rig.check(f'{label}: the heap comes back', now >= heap_off - heap_slack, f'{now} vs {heap_off}')
        rig.check(f'{label}: the task stopped within 500 ms', 0 < int(number(block.get('MIC_STATUS', {}).get('stop_ms'), 0)) < 500, str(block.get('MIC_STATUS')))
        rig.check(f'{label}: the task left no stack short', int(number(block.get('MIC_STATUS', {}).get('task_stack_free'), 0)) >= 256, str(block.get('MIC_STATUS')))
    gone('hold B', lambda: key(rig, 'b', 0.1))
    rig.check('hold B returns to Main', ui_state(rig).get('page') == MAIN_PAGE, str(ui_state(rig)))
    mic_open(rig)
    gone('home', lambda: d.hil('home'))

    # The speaker works again, on the same ES8311.
    sound = d.status().get('SOUND_STATUS', {})
    plays = int(number(sound.get('plays'), 0))
    d.hil('set 8 1', expect='HIL_SET', timeout=6)  # Sound quiet
    d.hil('home')
    time.sleep(1)
    rig.pull(signals.standard_pull(5000), signals.launch_motion(tilt_rate_dps=250, pull_g=3, seed=10))
    time.sleep(1)
    effect_preview(rig, 2)
    time.sleep(1.5)
    sound = d.status().get('SOUND_STATUS', {})
    rig.check('the speaker plays after the mic', int(number(sound.get('plays'), 0)) > plays and sound.get('lock_misses', '0') == '0', str(sound))

    # A sound on the mic's way in: it stops, then the mic starts. The sound
    # ends with the codec powered down (Es8311Power, 0.20.6); with no tone the
    # chunks are the real mic, and a codec left down gives exact zeros.
    d.hil('mictone off', expect='HIL_OK')
    start = d.mark()
    effect_preview(rig, 2)
    d.write('m\n')
    rig.check('a sound playing gives way to the mic', mic_wait(rig, 'on', 4, start) is not None)
    block = d.status()
    rig.check('the speaker is off with the mic on', block.get('SOUND_STATUS', {}).get('powered') == '0', str(block.get('SOUND_STATUS')))
    time.sleep(MIC_WARMUP_S + 0.5)
    d.status()  # the peak counts from here, past the warm-up's zeros
    time.sleep(1)
    heard = d.status().get('MIC_STATUS', {})
    rig.note(f"real mic after a sound's codec power-down: peak={heard.get('peak')}")
    rig.check('after a sound powered the codec down, the mic hears the room (peak above 0)', int(number(heard.get('peak'), 0)) > 0, str(heard))
    d.hil('home')  # leaving by the Main screen
    rig.check('home leaves it too', mic_wait(rig, 'off', 2, start) is not None)

    # In and out as fast as USB goes: it always lands on the page's state.
    d.hil('home')
    for _ in range(6):
        d.write('m\n')
        time.sleep(0.12)
    time.sleep(1.5)
    block = d.status()
    rig.check('quick toggles land off, on Main', block.get('MIC_STATUS', {}).get('state') == 'off' and block.get('UI_STATUS', {}).get('page') == MAIN_PAGE, str(block.get('MIC_STATUS')))
    rig.check('quick toggles break no capture chain', block.get('MIC_STATUS', {}).get('record_misses') == '0', str(block.get('MIC_STATUS')))

    # Sleep never meets a running mic: the page closes first.
    mic_open(rig)
    d.hil('sleepok 1')
    d.hil('sleepdry 1')
    lines, end = standby_dry_run(rig, 0, request=True)
    off = [i for i, l in enumerate(lines) if l.text.startswith('MIC_STATE ') and l.f.get('state') == 'off']
    power = [i for i, l in enumerate(lines) if l.text.startswith('POWER_OFF reason=')]
    rig.check('the inactivity sleep stops the mic before it powers off', bool(off and power and off[0] < power[0] and end is not None), ' / '.join(l.text for l in lines[:6]))
    stopped = d.status().get('MIC_STATUS', {})
    rig.check('a stop just after a start is as quick', 0 < int(number(stopped.get('stop_ms'), 0)) < 500, str(stopped))
    rig.check('sleep leaves Analysis for Main, never the page', ui_state(rig).get('page') == MAIN_PAGE, str(ui_state(rig)))
    d.hil('sleepdry 0')
    d.hil('sleepok 0')

    # The floor: the page refuses, and a heap that falls through it stops the mic.
    d.hil('micfloor 4000000', expect='HIL_OK')
    start = d.mark()
    d.write('m\n')
    refused = mic_wait(rig, 'refused', 3, start)
    rig.check('too little heap refuses the mic', refused is not None and refused.f.get('why') == 'memory', refused.text if refused else 'none')
    rig.screenshot('mic_memory')
    rig.check('a refused page leaves the speaker free', d.status().get('MIC_STATUS', {}).get('state') == 'refused')
    d.hil(f'micfloor {floor}', expect='HIL_OK')
    start = d.mark()
    d.write('m\n')
    rig.check('leaving a refused page ends it', mic_wait(rig, 'off', 2, start) is not None)
    started = mic_open(rig)
    rig.check('the mic starts again', started is not None)
    start = d.mark()
    d.hil('micfloor 4000000', expect='HIL_OK')
    refused = mic_wait(rig, 'refused', 3, start)
    rig.check('falling through the floor stops the mic', refused is not None and refused.f.get('why') == 'memory', refused.text if refused else 'none')
    mic = d.status().get('MIC_STATUS', {})
    rig.check('the capture chain never broke', mic.get('record_misses') == '0' and mic.get('restarts') == '0', str(mic))
    rig.check('every stop took under 500 ms', 0 < int(number(mic.get('stop_max_ms'), 0)) < 500, str(mic))
    d.hil(f'micfloor {floor}', expect='HIL_OK')
    d.hil('mictone off', expect='HIL_OK')
    d.hil('home')
    d.hil('set 8 0', expect='HIL_SET', timeout=6)


def min_rpm(rig):
    """Min RPM (0.21.0) at its default, 3,000 rpm from 0.21.1. One optical channel cannot
    tell a pull from the string fed back into the launcher (owner captures,
    2026-10-27: 3,515-3,991 rpm), so a result slower than the floor is
    measured but never published.

    1. A slow pull out, the string held, then let go: a retraction
       (signals.retraction; 2,600 rpm under the 3,000 default). LAUNCH_BELOW_MIN, no LAUNCH_RESULT or
       HISTORY_ADDED; the launch count and the result shown stay.
    2. A 6,000 rpm pull: measured and recorded as the next launch.
    3. A 2,800 rpm pull is kept back the same way, and while the detector
       rearms after it the status line says TOO SLOW (0.21.1), not REARM;
       RPM_STATUS counts both.
    4. String wear check measures retractions: its page takes every result.
    5. At 1,000 rpm (preflight's) the same retraction is measured again.
    Leaves Min RPM at 1,000 rpm."""
    settle(rig)
    d = rig.dev
    try:
        line = d.hil(f'set {MIN_RPM_ROW} {MIN_RPM_DEFAULT}', expect='HIL_SET', timeout=8)
        rig.check(f'Min RPM {MIN_RPM_DEFAULT_TEXT} applies', line is not None and line.f.get('error') == '0', line.text if line else 'none')
        d.hil('home')
        settle(rig, 1.5)
        before = d.status().get('RPM_STATUS', {})
        rig.check(f'RPM_STATUS reports Min RPM {MIN_RPM_DEFAULT_TEXT}', before.get('min_rpm') == MIN_RPM_DEFAULT_TEXT, str(before))
        hidden = int(before.get('below_min', '0'))

        # Main's status line: the top rows left of the battery icon, drawn
        # without antialiasing in the default theme's colours (palette.h).
        WARNING, READY_GREEN = 0xfda0, 0x07e0

        def status_pixels(snap, color):
            return sum(1 for y in range(25) for x in range(105)
                       if (snap.data[(y * snap.width + x) * 2] << 8 | snap.data[(y * snap.width + x) * 2 + 1]) == color)

        def kept_back(optical, motion, count, screen=False):
            start = d.mark()
            r = rig.pull(optical, motion, expect_launch=False, until='LAUNCH_BELOW_MIN')
            # The screen at once: the detector rearms for a quiet second after it.
            snap = d.snapshot() if screen and r.until is not None else None
            line = r.until
            rig.check(f'{optical.label}: kept back (LAUNCH_BELOW_MIN)', line is not None and line.get('min_rpm') == MIN_RPM_DEFAULT_TEXT and
                      line.get('count') == str(count), str(line))
            if line is not None:
                rpm = number(line.get('rpm'), 0)
                rig.check(f'{optical.label}: measured at its own speed', abs(rpm - optical.expected_rpm) / optical.expected_rpm <= 0.05,
                          f'{rpm:.0f} vs {optical.expected_rpm:.0f}')
            # The rest of the pull's window, as for any pull that is not counted.
            late = d.wait('LAUNCH_RESULT', optical.duration_ms / 1000 + 4.0, since=start)
            rig.check(f'{optical.label}: no result and no record', late is None and not d.since(start, 'HISTORY_ADDED'),
                      late.text if late else '')
            if screen:
                # 0.21.1: the status line says TOO SLOW in the warning colour
                # while it rearms, where 0.21.0 showed REARM in the ready
                # colour, then READY as if the pull had not been seen.
                rearming = snap is not None and snapped_before(d, start, 'RPM_STATE state=READY')
                rig.check(f'{optical.label}: screen caught while it rearms', rearming, 'snapshot missing or after READY')
                if snap is not None:
                    path = Path(rig.out) / 'min_rpm_too_slow.png'
                    snap.write_png(path)
                    rig.scenario.setdefault('screens', []).append(str(path))
                time.sleep(1.0)
                ready = d.snapshot()
                rig.screenshot('min_rpm_ready_after')
                # The smoke of 2026-12-02 photographed the last pull's recap
                # here (a frame merely unlike READY passed): the status line
                # itself must be in the warning colour, then READY's green.
                if snap is not None and ready is not None:
                    slow_warning, slow_green = status_pixels(snap, WARNING), status_pixels(snap, READY_GREEN)
                    ready_green = status_pixels(ready, READY_GREEN)
                    rig.check(f'{optical.label}: Main says TOO SLOW in the warning colour while it rearms',
                              slow_warning >= 30 and slow_green == 0,
                              f'status line: {slow_warning} warning px, {slow_green} ready px')
                    rig.check(f'{optical.label}: then READY in green', ready_green >= 30, f'status line: {ready_green} ready px')
            return r

        # 1. The string fed back in after a hold.
        kept_back(signals.retraction(2600, extend_rpm=600, label='2600 rpm retraction after a hold'), None, hidden + 1)
        time.sleep(1.5)
        after = d.status().get('RPM_STATUS', {})
        rig.check('the launch count and the result shown stay', after.get('launches') == before.get('launches') and
                  after.get('peak_rpm') == before.get('peak_rpm') and after.get('valid') == before.get('valid'), f'{before} -> {after}')
        # 2. A pull above the floor: the next launch, recorded.
        r = rig.pull(signals.standard_pull(6000, label='6000 rpm pull'), signals.launch_motion(seed=83))
        rig.check_pull(r, tolerance=0.03)
        rig.check('it is the next launch', r.launch is not None and int(r.launch.get('launches', 0)) == int(before.get('launches', 0)) + 1,
                  str(r.launch))
        time.sleep(1.5)
        # 3. A pull slower than the floor goes the same way. It comes while
        # the 6,000 rpm pull's recap still shows (5 s): it ends the recap.
        mark = d.mark()
        kept_back(signals.standard_pull(2800, label='2800 rpm pull'), signals.launch_motion(seed=84), hidden + 2, screen=True)
        rig.check('the kept-back pull ended the last recap', bool(d.since(mark, 'MAIN_FEEDBACK shown=0 reason=below_min')))
        time.sleep(1.5)
        status = d.status().get('RPM_STATUS', {})
        rig.check('RPM_STATUS counts both', status.get('below_min') == str(hidden + 2) and status.get('peak_rpm', '0')[:2] == '60', str(status))
        # 4. String wear check takes every result.
        key(rig, 'h')
        for _ in range(WEAR_MENU_ROW):
            key(rig, 'h', 0.3)
        key(rig, 'a')
        page = ui_state(rig).get('page')
        status = d.status().get('RPM_STATUS', {})
        rig.check('String wear check sets no floor', page == WEAR_PAGE and status.get('min_rpm') == '0', f'page={page} {status}')
        d.hil('home')
        time.sleep(0.5)
        rig.check('leaving it restores Min RPM', d.status().get('RPM_STATUS', {}).get('min_rpm') == MIN_RPM_DEFAULT_TEXT)
    finally:
        line = d.hil(f'set {MIN_RPM_ROW} {MIN_RPM_OFF}', expect='HIL_SET', timeout=8)
        d.hil('home')
    rig.check('Min RPM back at 1000', line is not None and line.f.get('error') == '0', line.text if line else 'none')
    # 5. The same retraction at 1,000 rpm: measured, as through 0.20.11.
    settle(rig, 1.5)
    r = rig.pull(signals.retraction(2600, extend_rpm=600, label='2600 rpm retraction at Min RPM 1000'), None)
    rig.check('at 1000 the retraction is measured', r.valid and abs(r.rpm - 2600) / 2600 <= 0.05, r.summary() if r.launch else 'no result')
    drain_history(rig)


SPINS_CLOSED, SPINS_LIST, SPINS_COMPARE = '0', '1', '2'  # SpinHistory::Browser::View
VERDICT_UNMEASURED, VERDICT_RIGHT = '2', '5'  # SpinHistory::Verdict::Kind


def spins_state(rig, timeout=0.0):
    """`!spins`, once every listed spin is read or after `timeout`; tick_max_us
    is the longest pass of the whole wait."""
    deadline, longest = time.time() + timeout, 0
    while True:
        line = rig.dev.hil('spins', expect='HIL_OK spins')
        f = dict(line.f) if line else {}
        longest = max(longest, int(number(f.get('tick_max_us'), 0)))
        f['tick_max_us'] = str(longest)
        if time.time() >= deadline or (number(f.get('count'), 0) > 0 and f.get('waiting') == '0'):
            return f
        time.sleep(0.2)


def spins(rig):
    """Analysis's past spins (1.0.0) through the real buttons: the list from the
    flash archive, Compare one press from a spin just stopped, both given up to
    the next launch, and the same figures after a reboot.

    The sound is synthetic (`!mictone`): a tone from 118 Hz falling 2.5 or 3 Hz
    a second passes 5,000 RPM 13.2 or 10.9 s after the launch
    (test_spin_history.cpp, the rig's tones), so stopping after 31 and 21 s
    makes times after 5K of about 18 and 10 s. It proves reading, memory and paths, not
    what the mic hears. The spins stay in the unit's archive, like mic_page's.
    From a fresh boot, since the counters it reads count from one."""
    reboot(rig)
    d = rig.dev
    settle(rig)
    d.hil(f'micfloor {heap_floor(rig)}', expect='HIL_OK')
    st = spins_state(rig)
    rig.check('nothing is held while Analysis is closed', st.get('view') == SPINS_CLOSED and st.get('held') == '0', str(st))
    mic_open(rig)
    time.sleep(1.5)

    # The list, from flash, however many spins the unit has.
    block = d.status()
    base, stalls = mic_counters(block), int(number(block.get('PERF', {}).get('ui_stalls'), 0))
    start = d.mark()
    key(rig, 'a', 0.1)
    began = time.time()
    st = spins_state(rig, 15)
    rig.check('A on a ready Analysis opens Spins', st.get('view') == SPINS_LIST, str(st))
    rig.check('every stored spin is read', st.get('waiting') == '0', str(st))
    rig.note(f"list: {st.get('count')} spins, {st.get('unreadable')} unreadable, read in {time.time() - began:.1f} s, longest pass {st.get('tick_max_us')} us, {st.get('held')} bytes")
    rig.screenshot('spins_list')
    if number(st.get('count'), 0) > 1:
        key(rig, 'h', 0.2)
        rig.check('B goes to the next spin', spins_state(rig).get('row') == '1')
    key(rig, 'b', 0.2)
    rig.check('a held B goes back to Analysis', spins_state(rig).get('view') == SPINS_CLOSED and ui_state(rig).get('page') == MIC_PAGE, str(ui_state(rig)))

    # Two spins; the second loses its speed sooner and stops sooner.
    seen = []
    for label, fall, lasts, hold in (('first', 2.5, 31, 17.8), ('second', 3, 21, 10.1)):
        r = mic_tone_pull(rig, 7500, (118, fall, lasts - 1, 0.5))
        rig.check(f'{label} spin: its launch is measured', r.valid, r.summary())
        analysis_stop(rig, lasts)
        time.sleep(1)
        key(rig, 'a', 0.1)
        st = spins_state(rig, 15)
        rig.check(f'{label} spin: A opens Compare, with it as the newest', st.get('view') == SPINS_COMPARE and st.get('end') == '1' and
                  abs(number(st.get('launch'), 0) - 7500) <= 7500 * 0.03 and lasts - 1 <= number(st.get('seconds'), 0) <= lasts + 4, str(st))
        # The stop is the host's tap, so the time after 5K is checked against the time it made.
        expect = number(st.get('seconds'), 0) - lasts + hold
        rig.check(f'{label} spin: its time after 5K', abs(number(st.get('after_5k'), -1) - expect) <= 1.5, f"{st.get('after_5k')} s, expected about {expect:.1f}")
        rig.screenshot(f'spins_compare_{label}')
        seen.append(st)
    rig.check('the older of the two held longer', st.get('verdict') == VERDICT_RIGHT and number(st.get('percent'), 0) > 40, str(st))

    # The next launch takes the page back at once, and is recorded.
    r = mic_tone_pull(rig, 7500, (118, 1, 5, 0.5))
    st = spins_state(rig)
    rig.check('a launch closes Compare and is measured', r.valid and st.get('view') == SPINS_CLOSED, f'{r.summary()} {st}')
    analysis_stop(rig, 5)
    time.sleep(1)
    key(rig, 'a', 0.1)
    st = spins_state(rig, 15)
    rig.check('a spin stopped above 5,000 RPM has no time after 5K and no verdict', str(st.get('after_5k')).lstrip('-') == 'nan' and st.get('verdict') == VERDICT_UNMEASURED, str(st))
    rig.screenshot('spins_compare_unheard')

    block = d.status()
    mic, after = block.get('MIC_STATUS', {}), mic_counters(block)
    rig.check('the mic kept its memory and lost no sound', number(mic.get('heap_low'), 0) >= heap_floor(rig) and mic.get('lost_steps') == '0' and
              mic.get('overruns') == '0', str(mic))
    beyond = missed_polls_beyond_saves(d.since(start), base, after)
    rig.check('no missed poll or gate miss, beyond a save\'s', beyond == 0 and after['gate_misses'] == base['gate_misses'], f'{base} -> {after}; {beyond} beyond the saves')
    rig.check('the UI did not stall', int(number(block.get('PERF', {}).get('ui_stalls'), 0)) == stalls, str(block.get('PERF')))

    # Once saved, a reboot changes nothing.
    settle(rig, 6)
    reboot(rig)
    d.hil(f'micfloor {heap_floor(rig)}', expect='HIL_OK')
    mic_open(rig)
    time.sleep(1.5)
    key(rig, 'a', 0.1)
    again = spins_state(rig, 15)
    rig.check('the last spin is still the newest after a reboot', again.get('newest') == st.get('newest') and again.get('seconds') == st.get('seconds') and
              again.get('after_5k') == st.get('after_5k') and again.get('waiting') == '0', f'{st} -> {again}')
    rig.check('a pass of the reading stays under 50 ms', max(int(number(s.get('tick_max_us'), 1e9)) for s in seen + [again]) < 50000, again.get('tick_max_us', ''))
    rig.screenshot('spins_after_reboot')
    d.hil('home')
    time.sleep(0.5)
    st = spins_state(rig)
    rig.check('leaving Analysis gives the memory back', st.get('view') == SPINS_CLOSED and st.get('held') == '0', str(st))


SCENARIOS = {
    'rearm': rearm,
    'imu_timeline': imu_timeline,
    'normal': normal_pulls,
    'hard': hard_pulls,
    'weak': weak_noisy_optical,
    'back_to_back': back_to_back,
    'history_save_pull': pull_during_history_save,
    'long_save_pull': pull_during_long_save,
    'adc_stall': adc_stall,
    'frame_rows': frame_rows,
    'power_log_pull': pull_during_power_log_save,
    'standby': standby,
    'sleep_blockers': sleep_blockers,
    'usb_standby': usb_standby,
    'pm1_refusal_standby': pm1_refusal_standby,
    'wipe_blocked': wipe_blocked,
    'imu_faults': imu_faults,
    'imu_faults_pull': imu_faults_during_pull,
    'imu_backlog': imu_backlog,
    'settings': settings_saves,
    'about_page': about_page,
    'bluetooth_off': bluetooth_off,
    'ble_tap': ble_scenarios.ble_tap,
    'battle': ble_scenarios.battle,
    'battle_air': ble_scenarios.battle_air,
    'battle_air_soak': ble_scenarios.battle_air_soak,
    'bluetooth_storage': ble_scenarios.bluetooth_storage,
    'battery_icon': battery_icon,
    'min_rpm': min_rpm,
    'corpus': corpus_replay,
    'soak': soak,
    'soak_themes': lambda rig, minutes=10: soak(rig, minutes, switch_themes=True),
    'stray_bytes': stray_bytes,
    'themes': custom_themes,
    'milestones': rpm_milestones,
    'nvs_tight': nvs_tight,
    'nvs_erased': nvs_erased,
    'effect_set': effect_set,
    'request_burst': request_burst,
    'effect_times': effect_frame_times,
    'loaded_effects': loaded_effects,
    'loaded_store': loaded_store,
    'splash': splash_screen,
    'restore_partial': restore_partial,
    'effect_times_low': effect_frame_times_low,
    'effect_stages': effect_stage_times,
    'effect_bench': effect_bench,
    # Over Renderer::benchCanvas(): frame hashes comparable with ui_render --bench-hashes 100.
    'effect_bench_fixed': lambda rig: effect_bench(rig, fixed=True),
    'sound_sync': sound_sync,
    'songs': songs,
    'wear_check': wear_check,
    'training': training,
    'shutdown_pull': shutdown_pull,
    'mic_page': mic_page,
    'spins': spins,
    # One round previews every drawn effect for its whole length (about 6 s each with the readout).
    'soak_effects': lambda rig, minutes=10: effect_frame_times(rig, rounds=max(1, int(minutes * 60 // (6.2 * len(EFFECTS))))),
    'soak_milestones': lambda rig, minutes=10: soak(rig, minutes, milestone_mode=True),
}
