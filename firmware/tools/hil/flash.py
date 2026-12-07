#!/usr/bin/env python3
"""Install an application image on a unit and prove the flash took.

write-flash already compares an on-chip MD5 of the written region with the
file's ("Hash of data verified"); verify-flash then asks the chip for the MD5
of the same region again, in its own esptool session after the restart, and
compares it with the file ("Verification successful (digest matched)"). Both
are an exact check of every byte, in about two seconds instead of a full
read-flash of the 1.9 MB image. The image header is kept as built
(--flash-mode keep, --flash-size keep), so the region is the file byte for byte.

--readback also reads the region back with read-flash and compares it with the
file byte for byte: the release gate does that for the production image it
leaves on every rig it flashed.

Like every tool that touches a unit it refuses the owner's units and a port it
cannot identify (port_guard.py; --owner-ok MAC, --unknown-unit-ok).

  python3 firmware/tools/hil/flash.py --esptool ESPTOOL --port /dev/cu.usbmodemNNN [--readback] IMAGE
"""
import argparse
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_guard  # noqa: E402
from port_guard import require_free  # noqa: E402
import usb_reenumerate  # noqa: E402

APP_OFFSET = '0x10000'
WRITTEN = 'Hash of data verified.'
VERIFIED = 'Verification successful (digest matched).'


class FlashError(RuntimeError):
    pass


NO_DATA = 'No serial data received'
CHIP_IDENTIFIED = re.compile(r'Connected to ESP|Chip is ESP|Chip type:\s+ESP')


def esptool(tool, port, *args, run=subprocess.run, reenumerate=usb_reenumerate.reenumerate, after='watchdog_reset'):
    """One esptool call. A unit that gives esptool no serial data at all has the
    USB restart wedge (usb_reenumerate.py): its port is re-enumerated from the
    host, as a cable replug would, and the call is made once more. `after` is
    esptool's --after: 'no_reset' leaves the unit in its ROM loader for the next call."""
    command = [tool, '--chip', 'esp32s3', '--port', port, '--after', after, *args]
    require_free(port)
    out = run(command, capture_output=True, text=True)
    text = (out.stdout + out.stderr).replace('\r', '\n')
    if out.returncode and NO_DATA in text:
        try:
            location = reenumerate(port=port)
        except usb_reenumerate.Unavailable as e:
            return out.returncode, text + f'\nUSB re-enumeration not possible: {e}\n'
        require_free(port)
        out = run(command, capture_output=True, text=True)
        text = f'no serial data: re-enumerated the device at USB location {location} and tried again\n' + (out.stdout + out.stderr).replace('\r', '\n')
    return out.returncode, text


def readback_command(timing, command, capture_output, text):
    # Time from invoking this attempt to chip identification. Buffered CLI output
    # would make the connection look as long as the whole transfer.
    start = time.monotonic()
    timing['readback_connect_seconds'] = None
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=text,
                          env=dict(os.environ, PYTHONUNBUFFERED='1')) as proc:
        lines = []
        for line in proc.stdout:
            if timing['readback_connect_seconds'] is None and CHIP_IDENTIFIED.search(line):
                timing['readback_connect_seconds'] = round(time.monotonic() - start, 3)
            lines.append(line)
        return subprocess.CompletedProcess(command, proc.wait(), ''.join(lines), '')


def readback_details(text):
    version = re.search(r'esptool(?:\.py)? v(\S+)', text)
    loader = [line.strip() for line in text.splitlines() if re.search(r'\bstub\b|ROM (?:boot)?loader', line, re.I)]
    stub = re.search(r'stub(?: flasher)? (?:is (?:already )?)?running', text, re.I)
    payload = re.search(r'\bRead [\d,]+ bytes[^\n]*? in ([\d.]+) seconds?', text, re.I)
    # A ROM read can have no loader banner. Only infer it from an identified
    # chip and completed read, never from a missing or unrecognized transcript.
    mode = 'unknown'
    if stub:
        mode = 'stub'
    elif CHIP_IDENTIFIED.search(text) and payload and (not loader or re.search(r'using (?:the )?ROM', text, re.I)):
        mode = 'ROM'
    return {'esptool_version': version[1] if version else None, 'readback_loader': mode,
            'readback_loader_output': loader,
            'readback_payload_seconds': float(payload[1]) if payload else None}


def install(tool, port, image, offset=APP_OFFSET, run=None, settle=6.0, readback=False):
    """write-flash then verify-flash `image` at `offset` (and read-flash it back if `readback`);
    the record of each, or FlashError."""
    image = Path(image)
    data = image.read_bytes()
    record = {'image': str(image), 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
              'md5': hashlib.md5(data).hexdigest(), 'offset': offset, 'port': port}
    start = time.monotonic()
    status, text = esptool(tool, port, 'write-flash', '--flash-mode', 'keep', '--flash-size', 'keep', offset,
                           str(image), run=run or subprocess.run)
    if status or WRITTEN not in text:
        raise FlashError(f'write-flash of {image.name} on {port} failed:\n{text[-2000:]}')
    record['write_seconds'] = round(time.monotonic() - start, 1)
    record['write_hash_verified'] = True
    start = time.monotonic()
    status, text = esptool(tool, port, 'verify-flash', '--flash-mode', 'keep', '--flash-size', 'keep', offset,
                           str(image), run=run or subprocess.run)
    if status or VERIFIED not in text:
        raise FlashError(f'verify-flash of {image.name} on {port} failed:\n{text[-2000:]}')
    record['verify_seconds'] = round(time.monotonic() - start, 1)
    record['verify_flash'] = 'digest matched'
    if readback:
        start = time.monotonic()
        with tempfile.TemporaryDirectory(prefix='launchlab-readback-') as directory:
            copy = Path(directory) / 'readback.bin'
            record['readback_connect_seconds'] = None
            status, text = esptool(tool, port, 'read-flash', offset, str(len(data)), str(copy),
                                   run=run or partial(readback_command, record))
            back = copy.read_bytes() if copy.exists() else b''
        if status:
            raise FlashError(f'read-flash of {image.name} on {port} failed:\n{text[-2000:]}')
        if back != data:
            differ = next((i for i, (x, y) in enumerate(zip(back, data)) if x != y), min(len(back), len(data)))
            raise FlashError(f'read-flash of {image.name} on {port}: {len(back)} bytes read back, '
                             f'the first difference at byte {differ}')
        record['readback_seconds'] = round(time.monotonic() - start, 1)
        record.update(readback_details(text))
        record['readback'] = 'exact'
    time.sleep(settle)  # the app boots after the watchdog reset
    return record


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--esptool', default='esptool')
    p.add_argument('--port', required=True)
    p.add_argument('--offset', default=APP_OFFSET)
    p.add_argument('--readback', action='store_true', help='also read the region back and compare every byte')
    p.add_argument('image', type=Path)
    port_guard.add_arguments(p)
    a = p.parse_args(argv)
    port_guard.apply(a, a.port)
    try:
        print(json.dumps(install(a.esptool, a.port, a.image, a.offset, readback=a.readback), indent=1))
    except FlashError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
