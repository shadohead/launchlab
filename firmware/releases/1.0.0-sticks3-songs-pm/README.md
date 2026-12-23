# Firmware 1.0.0 (beta)

Runtime: `1.0.0-sticks3-songs-pm` · M5StickS3 K150 · ESP32-S3.

**Beta.** It passed the automated release gate (host suite and the on-device hardware-in-the-loop suite on a real M5) and has not yet been hand-tested for stable. The updater installs stable 0.21.0 unless you turn on Beta.

- New: Bey Compass. One arrow beside the live level points where the Bey should first travel for your tilt. Settings, Bey Compass: Right spin (default), Left spin or Off.
- New: an optional Tournament logo. Customize, Tournament logo adds the LaunchLab symbol or your own image above Recording Only. The screen starts with no logo.
- New: Training opens ready. Menu, Training, then launch: it counts. There are no explanation pages any more, just one line with the target and your live tilt.
- New: set your own tilt, power and number of launches for a Training drill (A on the drill's page). They are remembered. Hear a hit or a miss when Sound is on.
- New: Analysis keeps your last 32 spins, including those from 0.21 and 0.22. Tap A after a spin to compare it with the one before: how long each kept spinning after it slowed to 5,000 RPM, with both curves on one graph.
- Compare says "Too close" when one Bey varies as much from spin to spin. More spins on each side can tell smaller differences. The replay is now in Details.
- Changed: Analysis shows the finish as a range, such as 1:55-2:25, and says so when it has not heard enough. Still experimental.
- Fixed: Analysis Details worked out stamina, revolutions and the time per band as if a Bey spins down to a standstill. They now end where it topples.
- Fixed: launches read correctly on launchers whose sensor sees a very dark shaft. Some were lost or misread.
- Fixed: a change of light during a pull, or just as it starts, no longer inflates its RPM, and the recap graph shows the same peak as the result, at the moment it happened.
- Fixed: leaving String wear check while the string goes back no longer adds a launch, and Main keeps your last launch's RPM after it.
- Fixed: after a storage error, your launches, bests, Training stars and added effects are as you left them after a restart.
- Changed: restoring a backup no longer risks your added effects if power is lost, and is faster when they have not changed. If something the backup does not hold (Bluetooth, Bey Compass, battles) cannot be saved first, the restore stops with nothing changed: try again.
- Changed: the battery percentage follows the battery's own curve, so it reads lower near empty than before, and it no longer ticks up. Main shows the battery at 10% and below.
- New: an empty battery saves your launches and switches the device off.
- Changed: uses less power left on a menu, or with Bluetooth on and no phone.
- Faster: menus and pages draw quicker, and the effect editor answers B while a sound loads.
- Fixed: celebration sounds no longer lose their last moment, and winning a match plays yours to the end. A tap no longer flashes the hold label.
- Fixed: the Beyblade X page shows each pull's result.
- Fixed: Beyblade X app: a pull during a sync no longer breaks it, and no launch is skipped. Entering Tournament stops any phone in the middle of reading launches.
- Fixed: with the screen turned off from a phone, the press that wakes it does nothing else, and Wipe all can no longer be confirmed on a dark screen. Wipe all also disconnects the phone first.
- Fixed: a new session started from the phone no longer hides the page you are on.
- Changed: a shorter Menu with Training first. Bluetooth and Device are now in Settings, and Device also shows what About did.
- Changed: Settings starts with what you change most. Hold A for the next page, or to step a value back.
- Changed: History opens on your launches, with the session's average, low and best. A shows the trends. New session starts at once.
- New: String wear check, A takes back the last pull. 10,000 RPM and up is shown full size.
- Fixed: Battle results reach the other device reliably, and several devices launching together pair up correctly.
- Fixed: a battle result stays up for its 8 seconds from when you can see it.
- Fixed: a press only ever acts on the screen it was made on. A tap meant for something else can no longer pair a phone, pick a battle result or open the Menu, and a pairing number no longer covers Wipe all's warnings.
- Changed: turning Bluetooth on takes fewer presses. A first phone pairs by itself only while the Bluetooth page is open; anywhere else, A confirms it.
- Fixed: after being unplugged from a computer, the device could stay awake until the battery ran down. It now sleeps after its Sleep after time.
- The Bey Compass arrow is an estimate: hand motion, the bit and the stadium can change the path.
- The logo and the spin setting stay on the device and are not in a backup, so keep your original image. Wipe all removes both.
- Known issue: rarely, after a restart, the device's USB connection stops responding while the device keeps working. Unplug and replug the USB cable to restore it (or hold the side key 6 s). Turning Bluetooth on or off restarts the device.
- Coming from stable 0.21.0, you also get 0.21.1, 0.22.0 and 0.22.1: Training drills with stars; TOO SLOW for a pull under Min RPM, which is now 3,000 rpm by default (a value you chose is kept); a steady battery percentage at plug-in and unplug; storage and sleep fixes; and a restart about two seconds faster.

Everything in 0.22.1 is retained. Ordinary updates write only the application at `0x10000`; the bootloader and partition table are unchanged. Going back to 0.22.1, 0.22.0, 0.21.1 or 0.21.0 is a deliberate Repair / rollback in the updater.

The shipping application is the exact installed and read-back image. Source is frozen in `source/` and the compiled-source ZIP. See [build context](../../../docs/FIRMWARE_1.0.0.md).
