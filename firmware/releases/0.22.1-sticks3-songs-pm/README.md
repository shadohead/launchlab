# Firmware 0.22.1 (beta)

Runtime: `0.22.1-sticks3-songs-pm` · M5StickS3 K150 · ESP32-S3.

**Beta.** It passed the automated release gate (host suite and the on-device hardware-in-the-loop suite on a real M5) and has not yet been hand-tested for stable. The updater installs stable 0.21.0 unless you turn on Beta.

- Fixed: the battery percentage no longer drops about ten points when you plug in, or jumps when you unplug mid-charge.
- Fixed: a rare storage read error could erase saved history or effects; a backup could leave out an effect without saying so.
- Fixed: on battery, a few rare faults could keep the device awake until the battery ran down.
- Faster: the device is ready about two seconds sooner after a restart, and celebrations and menus draw more smoothly.
- Known issue: rarely, after a restart, the device's USB connection stops responding while the device keeps working. Unplug and replug the USB cable to restore it (or hold the side key 6 s). Turning Bluetooth on or off restarts the device.
- Includes everything in 0.22.0, 0.21.1 and 0.21.0.

Everything in 0.22.0 is retained. Ordinary updates write only the application at `0x10000`; the bootloader and partition table are unchanged. Going back to 0.22.0, 0.21.1 or 0.21.0 is a deliberate Repair / rollback in the updater.

The shipping application is the exact installed and read-back image. Source is frozen in `source/` and the compiled-source ZIP. See [build context](../../../docs/FIRMWARE_0.22.1.md).
