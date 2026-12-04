#!/usr/bin/env python3
"""Make the release gate's full-history backup on a test rig, from nothing.

upgrade_check.py restores "a full-history backup (format 1)" under frozen
0.15.0: what a 0.15 customer's unit holds, 128 history records and the
default milestones. The gate's store kept one taken from a unit in October
2026; the store was lost on 2026-12-01 and nothing else held a copy. This
makes a new one on a rig:

 1. a USB `K` backup of whatever the rig holds, beside OUT (if it answers);
 2. NVS erased (the rig's history and settings: a test rig only), then a HIL
    build of 0.15.0 installed, application only;
 3. scripted pulls (rig.py, as the gate's own) at varied speeds until 0.15
    holds 128 records, and its history saved;
 4. 0.15's own `K` backup, which must say format=1 records=128, written to
    OUT as the decoded bytes (what upgrade_check.backup_lines sends back).

It leaves the 0.15.0 HIL build on the rig; the gate installs its own.

  python firmware/tools/hil/make_full_history_backup.py --port /dev/cu.usbmodem83101 \\
      --hil-015 STORE/hil-rebuilt/hil-0.15.0.bin --out STORE/full-history-backup.bin
"""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hil_device import Device  # noqa: E402
import port_guard  # noqa: E402
from port_guard import require_free  # noqa: E402
from rig import Rig  # noqa: E402
import signals  # noqa: E402

RECORDS = 128
NVS_OFFSET, NVS_SIZE = 0x9000, 0x5000  # the same in every release's partition table


def esptool(tool, port, *args):
    require_free(port)
    out = subprocess.run([tool, '--chip', 'esp32s3', '--port', port, *args], capture_output=True, text=True)
    if out.returncode:
        raise SystemExit(f'esptool {" ".join(args)} failed:\n{out.stdout[-2000:]}\n{out.stderr[-2000:]}')
    return out.stdout


def history(dev):
    return dev.status().get('HISTORY_STATUS', {})


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--port', required=True)
    p.add_argument('--hil-015', type=Path, required=True, help='a HIL build of 0.15.0 (its frozen source, build-m5-hil.sh)')
    p.add_argument('--out', type=Path, required=True, help='the backup file to write')
    p.add_argument('--esptool', default='esptool')
    port_guard.add_arguments(p)
    a = p.parse_args()
    port_guard.apply(a, a.port)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    log = a.out.with_suffix('.serial.log')

    dev = Device(a.port, log)
    time.sleep(3)
    try:
        before = dev.backup()
        a.out.with_suffix('.rig-before.txt').write_text(before)
        print('rig backup:', next((l for l in before.splitlines() if l.startswith('BACKUP_BEGIN')), ''))
    except Exception as exc:  # a rig in any state: the backup is a courtesy
        print(f'rig backup skipped: {exc}')
    dev.close()

    esptool(a.esptool, a.port, '--after', 'no_reset', 'erase-region', hex(NVS_OFFSET), hex(NVS_SIZE))
    esptool(a.esptool, a.port, '--after', 'watchdog_reset', 'write-flash', '--flash-mode', 'keep', '--flash-size', 'keep',
            '0x10000', str(a.hil_015))
    dev = Device(a.port, log)
    time.sleep(4)
    rig = Rig(dev, a.out.parent)
    rig.begin('full-history backup')
    runtime = rig.require_hil_build()
    if not runtime.startswith('0.15.0'):
        raise SystemExit(f'expected a 0.15.0 HIL build, the rig runs {runtime}')
    rig.idle_sources()
    if rig.wait_ready() is None:
        raise SystemExit('the 0.15.0 HIL build never came READY')
    start = int(history(dev).get('records', '-1'))
    if start != 0:
        raise SystemExit(f'expected an empty history after the NVS erase, found {start} records')

    speeds = [5200, 6100, 7000, 7900, 8800, 9700, 10600, 11500]
    n = 0
    while int(history(dev).get('records', '0')) < RECORDS:
        if n >= RECORDS + 20:
            raise SystemExit(f'{n} pulls and still {history(dev).get("records")} records')
        r = rig.pull(signals.standard_pull(speeds[n % len(speeds)]), signals.launch_motion(seed=1000 + n))
        if r.launch is None:
            print(f'pull {n + 1}: no result')
        n += 1
        time.sleep(1.0)
        if n % 16 == 0:
            print(f'{n} pulls, {history(dev).get("records")} records')

    deadline = time.time() + 120
    while time.time() < deadline and history(dev).get('pending') != '0':
        time.sleep(2)
    status = history(dev)
    if status.get('pending') != '0' or status.get('save_errors') != '0':
        raise SystemExit(f'history not saved: {status}')

    text = dev.backup()
    begin = next((l for l in text.splitlines() if l.startswith('BACKUP_BEGIN')), '')
    if f'records={RECORDS}' not in begin.split() or 'format=1' not in begin.split():
        raise SystemExit(f'not a format 1 backup of {RECORDS} records: {begin}')
    data = base64.b64decode(''.join(l.split(' ', 1)[1] for l in text.splitlines() if l.startswith('BACKUP_DATA ')))
    a.out.write_bytes(data)
    a.out.with_suffix('.json').write_text(json.dumps({
        'made_by': 'firmware/tools/hil/make_full_history_backup.py', 'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'runtime': runtime, 'hil_015': str(a.hil_015), 'pulls': n, 'backup_begin': begin, 'bytes': len(data)}, indent=1) + '\n')
    dev.close()
    print(f'{a.out}: {len(data)} bytes, {begin}')


if __name__ == '__main__':
    main()
