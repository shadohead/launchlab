# Firmware 1.0.1 (beta)

Runtime: `1.0.1-sticks3-songs-pm` · M5StickS3 K150 · ESP32-S3.

**Beta.** It passed the automated release gate (host suite and the on-device hardware-in-the-loop suite on a real M5) and has not yet been hand-tested for stable. The updater installs stable 0.21.0 unless you turn on Beta.

- Changed: Training asks for a plain RPM, the same for everyone: Full power 8,000 and up, Flat launch 6,000 and up, Soft launch 4,000 to 6,000. It used to be a percentage of your own best set.
- Changed: set your own RPM for a drill (A on the drill's page), 2,000 to 14,000 in steps of 500. A percentage you had set goes back to the drill's own number; your stars, tilts and launches per set are kept.
- Changed: a Training result shows the RPM you made with the drill's goal under it.
- Known issue: rarely, after a restart, the device's USB connection stops responding while the device keeps working. Unplug and replug the USB cable to restore it (or hold the side key 6 s). Turning Bluetooth on or off restarts the device.
- Includes everything in 1.0.0. Coming from stable 0.21.0, see the 1.0.0 notes too: Training, Bey Compass, a history of spins in Analysis, shorter menus, and many fixes.

Everything in 1.0.0 is retained. Ordinary updates write only the application at `0x10000`; the bootloader and partition table are unchanged. Going back to 1.0.0, 0.22.1, 0.22.0, 0.21.1 or 0.21.0 is a deliberate Repair / rollback in the updater.

The shipping application is the exact installed and read-back image. Source is frozen in `source/` and the compiled-source ZIP. See [build context](../../../docs/FIRMWARE_1.0.1.md).
