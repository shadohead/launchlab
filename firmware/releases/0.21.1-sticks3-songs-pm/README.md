# Firmware 0.21.1 (beta)

Runtime: `0.21.1-sticks3-songs-pm` · M5StickS3 K150 · ESP32-S3.

**Beta.** It passed the automated release gate (host suite and the on-device hardware-in-the-loop suite on a real M5) and has not yet been hand-tested for stable. The updater installs stable 0.21.0 unless you turn on Beta.

- Changed: a pull slower than Min RPM now shows TOO SLOW for a moment instead of REARM, so it is clear the pull was seen and not counted.
- Changed: Min RPM is 3,000 rpm by default (was 4,000). A Min RPM you chose yourself is kept. If rewinding the string is counted as a pull, set Min RPM to 4,000.
- New: the Best effect setting points to Customize at launchlab.beywatch.gg for more effects.
- Known issue: rarely, after a restart, the device's USB connection stops responding while the device keeps working. Unplug and replug the USB cable to restore it (or hold the side key 6 s). Turning Bluetooth on or off restarts the device.
- Includes everything in 0.21.0.

Everything in 0.21.0 is retained. Ordinary updates write only the application at `0x10000`; the bootloader and partition table are unchanged. Going back to 0.21.0 is a deliberate Repair / rollback in the updater.

The shipping application is the exact installed and read-back image. Source is frozen in `source/` and the compiled-source ZIP. See [build context](../../../docs/FIRMWARE_0.21.1.md).
