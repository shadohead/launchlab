#!/usr/bin/env python3
"""Score Analysis' finish forecast and Details on real, timed launches.

  python3 firmware/tools/spin_forecast/score.py             # every table
  python3 firmware/tools/spin_forecast/score.py --details-source firmware/releases/<release>/source

Every launch is replayed second by second through the firmware's own code
(scripts/replay_calibration.cpp), which gets each reading when the Stick would
have had it. Compared, at fixed times and at fixed parts of the spin:

  spin law        this firmware (spin_forecast.h); nothing in it was fitted to these launches
  0.21-0.22       the forecast it replaced (rc5/), sound stage included
  0.21-0.22 rpm   the same without its sound stage
  constant        the median finish of the other launches
  other Beys      the median finish of the launches with another Bey
  own last three  the mean of up to three launches before, whatever the Bey

Method, results and limits: docs/FIRMWARE_ANALYSIS_FORECAST.md.
"""
import argparse
import json
import math
import os
from pathlib import Path
import random
import re
from statistics import mean, median
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
LAUNCHES = ROOT / 'firmware/tests/fixtures/spin_forecast/launches.json'
TIMES = (10, 15, 20, 30, 45, 60, 90)
PARTS = (.1, .2, .3, .5, .7)
LAW, PREVIOUS, PREVIOUS_RPM = 'spin law', '0.21-0.22', '0.21-0.22 rpm'


def build(source, folder, *includes):
    exe = Path(folder) / Path(source).stem
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++17', '-O2', *(f'-I{path}' for path in includes),
                    str(source), '-o', str(exe)], check=True)
    return exe


def forecast_tool(folder):
    return build(ROOT / 'scripts/replay_calibration.cpp', folder, ROOT / 'firmware/LaunchLabMini', HERE / 'rc5')


def details_tool(folder, source=ROOT / 'firmware/LaunchLabMini'):
    return build(HERE / 'details.cpp', folder, source)


def load(path=LAUNCHES):
    spins = json.loads(Path(path).read_text())['launches']
    for spin in spins:
        spin['heard'] = sorted(tuple(map(int, line.split())) for line in spin['heard'])
        spin['sound'] = [spin['sound'][i:i + 38] for i in range(0, len(spin['sound']), 38)]
    return spins


def squeezed(spin, times):
    """The same launch with its time running `times` faster: a shorter spin, equally well heard."""
    heard, last = [], -1
    for arrival, at, *rest in sorted(spin['heard'], key=lambda reading: reading[1]):
        moved = round(at / times)
        if moved > last:  # Two readings cannot share a millisecond.
            heard.append((moved + arrival - at, moved, *rest))
            last = moved
    return {**spin, 'heard': sorted(heard), 'topple_s': spin['topple_s'] / times}


def replay(tool, spin, sound=True):
    """{second: ((low, high) or None, the previous forecast)} while the Bey is up."""
    seconds = range(1, int(spin['topple_s']) + 1)
    lines = [f"{spin['launch_rpm']} {len(seconds)}"]
    if sound:
        lines += [f"AUDIO {len(spin['sound'])}", *spin['sound']]
    at = 0
    for second in seconds:
        upto = at
        while upto < len(spin['heard']) and spin['heard'][upto][0] <= second * 1000:
            upto += 1
        lines += [f'{second * 1000} {upto - at}', *(' '.join(map(str, r)) for r in spin['heard'][at:upto])]
        at = upto
    out = subprocess.run([str(tool)], input='\n'.join(lines), text=True, capture_output=True, check=True).stdout
    result = {}
    for line in out.splitlines():
        ms, _, _, _, _, low, high, previous = map(float, line.split())
        result[round(ms / 1000)] = ((low, high) if low >= 0 else None, previous if previous >= 0 else None)
    return result


def forecasts(tool, spins):
    """{method: [{second: finish or None} per launch]}, and the law's ranges."""
    law, ranges, previous, rpm_only = [], [], [], []
    for spin in spins:
        full, silent = replay(tool, spin), replay(tool, spin, sound=False)
        law.append({s: (r[0] + r[1]) / 2 if r else None for s, (r, _) in full.items()})
        ranges.append({s: r for s, (r, _) in full.items()})
        previous.append({s: p for s, (_, p) in full.items()})
        rpm_only.append({s: p for s, (_, p) in silent.items()})
    truth = [spin['topple_s'] for spin in spins]
    always = lambda values: [{s: value for s in range(1, int(spin['topple_s']) + 1)} for value, spin in zip(values, spins)]
    constant = [median(truth[:i] + truth[i + 1:]) for i in range(len(spins))]
    others = [median(t for t, s in zip(truth, spins) if s['bey'] != spin['bey']) for spin in spins]
    own = [mean(truth[max(0, i - 3):i]) if i else None for i in range(len(spins))]
    return {LAW: law, PREVIOUS: previous, PREVIOUS_RPM: rpm_only, 'constant': always(constant),
            'other Beys': always(others), 'own last three': always(own)}, ranges


def errors(rows, spins, second):
    """Signed error per launch at second(spin); None where nothing was shown or the Bey was down."""
    result = []
    for row, spin in zip(rows, spins):
        value = row.get(second(spin))
        result.append(None if value is None else value - spin['topple_s'])
    return result


def spread(signed):
    shown = [e for e in signed if e is not None]
    if not shown:
        return 'nothing shown'
    size = [abs(e) for e in shown]
    return (f'{median(size):6.1f} {mean(size):6.1f} {max(size):6.1f} {mean(shown):+6.1f}   '
            f'{len(signed) - len(shown)} of {len(signed)}')


def bootstrap(change, spins, rounds=20000, seed=7):
    """95% intervals of a mean paired change: launches redrawn, then whole Beys."""
    rng = random.Random(seed)
    beys = {}
    for value, spin in zip(change, spins):
        beys.setdefault(spin['bey'], []).append(value)
    groups = list(beys.values())
    by_launch = sorted(mean(rng.choices(change, k=len(change))) for _ in range(rounds))
    by_bey = sorted(mean(sum(rng.choices(groups, k=len(groups)), [])) for _ in range(rounds))
    ends = lambda values: (values[int(.025 * rounds)], values[int(.975 * rounds)])
    return ends(by_launch), ends(by_bey)


def unit_table():
    """The 83 spins 0.21.0's sound stage was trained on, heard by a Stick's own
    microphone: {seconds: [(readings, slowing, time at 3,000 RPM, finish)]}."""
    text = (HERE / 'rc5/audio_finish_weights.h').read_text()
    rows = [([float('nan') if 'NA' in x else float(x) for x in features.split(',')], float(finish)) for features, finish
            in re.findall(r'\{\{([-\d.e, NA]+)\},\s*([\d.]+)\}', text)]
    rows = [(f, finish) for f, finish in rows if len(f) == 10]
    table = {}
    for seconds, start in ((10, 0), (15, 83), (25, 166)):
        table[seconds] = [(math.expm1(f[4]), f[7], f[8], finish) for f, finish in rows[start:start + 83]]
    return table


def law_from_pace(slowing, at_3k):
    """The law's finish from that table's two features (the readings themselves were not kept)."""
    a, b, c, topple = .0036, .0038, .00589, .578
    q = math.sqrt(4 * a * c - b * b)
    angle = lambda x: math.atan((2 * c * x + b) / q)
    rate = (5.5 ** 2 / 16 / slowing) / (a + b * 4.5 + c * 4.5 ** 2)
    return at_3k + 2 / q * (angle(3) - angle(topple)) / rate


def true_details(spin):
    """Revolutions, time to 1,000 RPM and time in each full band, from the measured curve."""
    times = [0, *range(1, len(spin['truth_rpm']) + 1), spin['topple_s']]
    rpm = [spin['launch_rpm'], *spin['truth_rpm'], spin['truth_rpm'][-1]]
    if times[-1] <= times[-2]:
        times, rpm = times[:-1], rpm[:-1]
    turns = sum((a + b) * (t1 - t0) / 120 for t0, t1, a, b in zip(times, times[1:], rpm, rpm[1:]))

    def down_to(speed):
        for t0, t1, a, b in zip(times, times[1:], rpm, rpm[1:]):
            if a > speed >= b:
                return t0 + (t1 - t0) * (a - speed) / (a - b)
        return spin['topple_s']
    first = spin['launch_rpm'] // 1000
    crossed = [down_to(1000 * k) for k in range(first, 0, -1)] + [spin['topple_s']]
    return turns, down_to(1000), {first - i: b - a for i, (a, b) in enumerate(zip(crossed, crossed[1:]))}


def details(tool, spins, heard=True):
    """Per launch: the curve's kind, and errors in turns (a fraction), stamina and band seconds."""
    lines = []
    for spin in spins:
        readings, last = [], -1
        for _, at, rpm, recovered, confidence, rejected in sorted(spin['heard'], key=lambda r: r[1]):
            if last < at < spin['topple_s'] * 1000:
                readings.append(f'{at} {rpm} {recovered} {confidence} {rejected}')
                last = at
        readings = readings if heard else []
        lines += [f"{spin['launch_rpm']} {round(spin['topple_s'] * 1000)} {len(readings)}", *readings]
    out = subprocess.run([str(tool)], input='\n'.join(lines), text=True, capture_output=True, check=True).stdout
    result = []
    for line, spin in zip(out.splitlines(), spins, strict=True):
        kind, _, turns, stamina, _, first, count, *seconds = line.split()
        true_turns, true_stamina, bands = true_details(spin)
        shown = {int(first) - i: float(s) for i, s in enumerate(seconds)}
        result.append({'kind': kind, 'turns': float(turns) / true_turns - 1, 'stamina': float(stamina) - true_stamina,
                       'bands': {k: shown[k] - bands[k] for k in shown if k in bands}})
    return result


def print_details(name, rows):
    kinds = sorted({row['kind'] for row in rows})
    print(f'{name}: ' + ', '.join(f"{sum(row['kind'] == kind for row in rows)} {kind}" for kind in kinds))
    print(f"  turns    off by {100 * mean(abs(row['turns']) for row in rows):.1f}% on average, {100 * mean(row['turns'] for row in rows):+.1f}% in the mean")
    print(f"  stamina  off by {mean(abs(row['stamina']) for row in rows):.1f} s on average, {mean(row['stamina'] for row in rows):+.1f} s in the mean")
    for band in range(1, 9):
        found = [row['bands'][band] for row in rows if band in row['bands']]
        if found:
            print(f'  {band}-{band - 1}K     off by {mean(map(abs, found)):.1f} s on average, {mean(found):+.1f} s in the mean')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('launches', nargs='?', type=Path, default=LAUNCHES, help='launches in the fixture\'s format')
    parser.add_argument('--details-source', type=Path, help='also score Details built from this sketch source')
    args = parser.parse_args()
    spins = load(args.launches)
    with tempfile.TemporaryDirectory(prefix='launchlab-score-') as folder:
        tool = forecast_tool(folder)
        methods, ranges = forecasts(tool, spins)
        print(f'{len(spins)} launches, {len({s["bey"] for s in spins})} Beys\n\nFinish forecast, seconds')
        header = f"{'':18}{'median':>6} {'mean':>6} {'worst':>6} {'bias':>6}   not shown"
        moments = [(f'{t} s in', lambda spin, t=t: t) for t in TIMES]
        moments += [(f'{round(100 * p)}% of the spin in', lambda spin, p=p: round(p * spin['topple_s'])) for p in PARTS]
        for title, second in moments:
            print(f'\n{title}\n{header}')
            for name, rows in methods.items():
                print(f'  {name:16}{spread(errors(rows, spins, second))}')
        print('\nChange of the mean absolute error, seconds (95% intervals: launches redrawn; Beys redrawn)')
        for name, other in ((LAW, PREVIOUS), (PREVIOUS_RPM, PREVIOUS), (LAW, PREVIOUS_RPM), (LAW, 'constant')):
            for t in TIMES[:5]:
                pairs = [(abs(a) - abs(b), spin) for a, b, spin in zip(errors(methods[name], spins, lambda _: t),
                         errors(methods[other], spins, lambda _: t), spins) if a is not None and b is not None]
                change = [pair[0] for pair in pairs]
                launch, bey = bootstrap(change, [pair[1] for pair in pairs])
                print(f'  {name} against {other}, {t} s in: {mean(change):+.1f}  '
                      f'[{launch[0]:+.1f}, {launch[1]:+.1f}]  [{bey[0]:+.1f}, {bey[1]:+.1f}]  better on {sum(c < 0 for c in change)} of {len(change)}')
        print('\nThe range on screen')
        for t in TIMES:
            shown = [(r[t], s['topple_s']) for r, s in zip(ranges, spins) if r.get(t)]
            if shown:
                print(f'  {t} s in: holds {sum(lo <= f <= hi for (lo, hi), f in shown)} of {len(shown)}, '
                      f'{mean(hi - lo for (lo, hi), _ in shown):.0f} s wide')
        print('\nThe same launches with time squeezed (mean error, mean absolute error at 15 s)')
        for times in (1, 1.5, 2, 3):
            short = [squeezed(spin, times) for spin in spins]
            table, _ = forecasts(tool, short)
            print(f"  {times}x, finish {mean(s['topple_s'] for s in short):.0f} s: " + '; '.join(
                f'{name} {mean(e):+.1f} ({mean(map(abs, e)):.1f})' for name in (LAW, PREVIOUS, PREVIOUS_RPM)
                for e in [[x for x in errors(table[name], short, lambda _: 15) if x is not None]] if e))
        print("\n83 spins heard by a Stick's own microphone (0.21.0's training table): the law, relative miss")
        for t, rows in unit_table().items():
            for low, high in ((3, 10), (10, 20), (20, 1000)):
                miss = sorted(abs(finish / max(t + 1, min(400, law_from_pace(slowing, at_3k))) - 1)
                              for n, slowing, at_3k, finish in rows if low <= round(n) < high and slowing == slowing)
                if len(miss) > 3:
                    print(f"  {t} s in, {low}{f' to {high - 1}' if high < 1000 else ' or more'} heard: {len(miss)} spins, "
                          f'median {median(miss):.2f}, four in five within {miss[math.ceil(.8 * len(miss)) - 1]:.2f}')
        print('\nDetails against the measured curve')
        tools = [('this firmware', details_tool(folder))]
        if args.details_source:
            other = Path(folder) / 'other'
            other.mkdir()
            tools.append((str(args.details_source), details_tool(other, args.details_source)))
        for name, exe in tools:
            print_details(f'{name}, with the sound', details(exe, spins))
            print_details(f'{name}, launch and stop only', details(exe, spins, heard=False))


if __name__ == '__main__':
    main()
