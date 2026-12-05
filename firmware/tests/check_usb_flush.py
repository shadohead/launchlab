#!/usr/bin/env python3
"""Firmware must never call HWCDC::flush() (Serial.flush()), and loop() keeps
queued USB output moving on every pass.

The core's flush() discards the whole USB TX ring once the host has not read
for the TX timeout, or at once when it already considers the host gone, so
the output it was meant to push out is deleted (a lost HIL reply and status
block on 2026-10-17; RESTORE_OK and WIPE_RESTART were exposed the same way).
Use UsbTx::drain() from usb_tx.h instead.

A line can sit in the TX ring with the refill interrupt idle until the next
write (a Battles tell held 1.1 s, 2026-12-03), so loop() must call
UsbTx::keepMoving() first thing, before any path can return.
"""
import re
from pathlib import Path

SOURCES = Path(__file__).resolve().parents[1] / 'LaunchLabMini'
pattern = re.compile(r'\bSerial\s*\.\s*flush\s*\(')
problems = [f'{path.name}:{number}: {line.strip()}'
            for path in sorted(SOURCES.glob('*.[hi]*')) if path.suffix in ('.h', '.ino')
            for number, line in enumerate(path.read_text().splitlines(), 1)
            if pattern.search(line) and not line.lstrip().startswith('//')]
if problems:
    raise SystemExit('Serial.flush() discards queued USB output; use UsbTx::drain():\n' + '\n'.join(problems))
print('PASS: no Serial.flush() in the firmware sources; USB output is drained without discarding')

sketch = (SOURCES / 'LaunchLabMini.ino').read_text()
start = sketch.index('\nvoid loop() {')
body = sketch[start:sketch.index('\n}\n', start)]
statements = [line.strip() for line in body.splitlines()[1:] if line.strip() and not line.strip().startswith('//')]
keep = next((i for i, line in enumerate(statements) if line.startswith('UsbTx::keepMoving();')), None)
if keep is None:
    raise SystemExit('loop() never calls UsbTx::keepMoving(): a line stuck in the USB TX ring waits for the next line')
early = [line for line in statements[:keep] if 'return' in line]
if early:
    raise SystemExit('loop() can return before UsbTx::keepMoving():\n' + '\n'.join(early))
print('PASS: loop() keeps queued USB output moving on every pass, before any return')
