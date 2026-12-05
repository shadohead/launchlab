# Firmware 0.22.0 (beta)

Runtime: `0.22.0-sticks3-songs-pm` · M5StickS3 K150 · ESP32-S3.

**Beta.** It passed the automated release gate (host suite and the on-device hardware-in-the-loop suite on a real M5) and has not yet been hand-tested for stable. The updater installs stable 0.21.0 unless you turn on Beta.

- New: Training. Menu, Training has drills that teach competitive Beyblade X launches: Full power, Flat, Soft, Tilt, X dash, Wind-up, Tungsten, Drop stall, Reverse X dash and Same again. Each marks five launches on their RPM and the launcher's tilt, earns up to three stars and keeps your best.
- New: a backup includes your Training stars and power base.
- Fixed: lines the device sends over USB could arrive up to two seconds late.
- Known issue: rarely, after a restart, the device's USB connection stops responding while the device keeps working. Unplug and replug the USB cable to restore it (or hold the side key 6 s). Turning Bluetooth on or off restarts the device.
- Includes everything in 0.21.1 and 0.21.0.

Everything in 0.21.1 is retained. Ordinary updates write only the application at `0x10000`; the bootloader and partition table are unchanged. Going back to 0.21.1 or 0.21.0 is a deliberate Repair / rollback in the updater.

The shipping application is the exact installed and read-back image. Source is frozen in `source/` and the compiled-source ZIP. See [build context](../../../docs/FIRMWARE_0.22.0.md).
