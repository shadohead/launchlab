# Firmware 1.1.0 (beta)

Runtime: `1.1.0-sticks3-songs-pm` · M5StickS3 K150 · ESP32-S3.

**Beta.** It passed the automated release gate (host suite and the on-device hardware-in-the-loop suite on a real M5) and has not yet been hand-tested for stable. The updater installs stable 0.21.0 unless you turn on Beta.

- New: a splash screen as your LaunchLab starts or wakes. Make one from a photo at launchlab.beywatch.gg, Customize, Splash screen, or choose the LaunchLab logo in Settings. It is off until you choose it.
- New: a Battles match can be first to any number of points from 1 to 15 (Menu, Battles, Match: A adds a point, hold A takes one off). It was 4 or 7; 4 is still the default.
- Fixed: with Bluetooth on, LaunchLab sometimes restarted itself about two seconds after it started.
- Changed: Settings has a Splash screen row under Best effect, so Flip display and Mounting moved to the second page.
- Known issue: rarely, after a restart, the device's USB connection stops responding while the device keeps working. Unplug and replug the USB cable to restore it (or hold the side key 6 s). Turning Bluetooth on or off restarts the device.
- Includes everything in 1.0.1. Coming from stable 0.21.0, see the 1.0.0 and 1.0.1 notes too: Training, Bey Compass, a history of spins in Analysis, shorter menus, and many fixes.

Everything in 1.0.1 is retained. Ordinary updates write only the application at `0x10000`; the bootloader and partition table are unchanged. Going back to 1.0.1, 1.0.0, 0.22.1, 0.22.0, 0.21.1 or 0.21.0 is a deliberate Repair / rollback in the updater.

The shipping application is the exact installed and read-back image. Source is frozen in `source/` and the compiled-source ZIP. See [build context](../../../docs/FIRMWARE_1.1.0.md).
