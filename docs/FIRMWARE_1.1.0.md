# Firmware 1.1.0 build context

<!-- current-release:start channel 1.1.0 -->
Firmware 1.1.0 is a **beta**: it passed the automated gates and has not been hand-tested for stable.
<!-- current-release:end -->
This document describes the preserved 1.1.0 release; the updater guide names [the current release](UPDATER.md#current-release).

The shipping runtime is `1.1.0-sticks3-songs-pm`, application SHA-256 `c66e21b51a9be6f7127788f61baea6bf7e10dce4adf4a1545574c6276b68f8a0`. The compiled source snapshot is frozen in the [release directory](../firmware/releases/1.1.0-sticks3-songs-pm/). It uses the same PM SDK, toolchain, bootloader and partition table as [0.13.5](FIRMWARE_0.13.5.md). Use the [USB updater](https://launchlab.beywatch.gg/update) for the shipping image.

## Build from source

Install Arduino CLI, Python 3 and curl, then run `bash scripts/build-firmware.sh` from the repository root. It pins ESP32 core 3.3.0, M5Unified 0.2.23 and M5GFX 0.2.30, downloads and verifies the full PM SDK, stages current source, compiles and checks stack budgets. `ARDUINO_CLI` can select the CLI executable; `LAUNCHLAB_ARDUINO_CACHE` can select its cache directory.

The SDK release asset `launchlab-esp32s3-pm-sdk.tar.gz` has SHA-256 `5d322bcc98a71beba048d34e87fe5821b758d05ef204eb1771c0a736254b6865`. To use an already extracted SDK, set `LAUNCHLAB_PM_SDK` to its `esp32-arduino-libs` directory. SDK payload hashes are verified before compilation. The upstream Arduino stock SDK has PM disabled; adding a header define alone is insufficient.

The ESP32-S3 target uses 8 MB flash, OPI PSRAM, hardware USB CDC and default_8MB partitions. Compilation explicitly enables `LAUNCHLAB_MOTION_ADC_GATE=1` and `LAUNCHLAB_CPU_PM=1` together with VQF single precision, and passes `-mtext-section-literals` so each function's literal pool stays beside its code (the sketch now holds more code than an `l32r` can reach across). Source defaults remain disabled for builds that do not opt into these features. The runtime selects max 80 MHz/min 40 MHz, holds an 80 MHz lock during ADC acquisition and disables automatic light sleep.

## SDK lineage

- ESP32 Arduino lib-builder: `afa5cdd0d41d7e465d2e39867b24aef48b1c7b84`
- ESP-IDF: `b66b5448e0dfac6be135e6f0ac21010aba231180`
- Arduino: `554de56f40e68d591b945bd1a8c931798e8a9167`
- TinyUSB: `8a78804ff91271fb32008288777fad9fe73f5735`

The full qio_opi SDK was rebuilt with `CONFIG_PM_ENABLE=y` and `CONFIG_PM_PROFILING=y`; generated `CONFIG_PM_LIGHTSLEEP_RTC_OSC_CAL_INTERVAL=1` is the only additional header difference. `CONFIG_PM_DFS_INIT_AUTO` stays disabled. The original dependency lock is preserved; stock bootloader ELFs and speech model bytes are unchanged. The asset includes verification metadata, the dependency lock and upstream license notices.

## IMU acquisition

The BMI270 accelerometer is programmed to ±16 g and verified after every IMU initialization; the gyro stays at its ±2000 °/s maximum. Samples come from the header-mode FIFO (gyro 200 Hz, accelerometer 100 Hz), read in single I2C transactions and timestamped by a phase-locked sensor timeline. FIFO reads stop while flash is written: a save waits up to 250 ms for a read in progress and is otherwise deferred. Frames are timestamped at the FIFO length read. A full or stalled read is discarded and reported as a gap. Before the first bus use, startup clocks the internal I2C bus free if a reset interrupted a transfer (`I2C_RECOVERY`). Startup compares a resting FIFO frame with M5Unified's reading to prove the axis mapping and scale. Serial `p` reports `IMU_FIFO_STATUS`, `MOTION_CLIP` and recent `MOTION_GAP` records.

## RPM detection

The optical detector cannot see direction, so the cord rewind after a pull looks like a new pull. While the rearm window expects that rewind, irregular strong turns extend it; once the rewind is recognized (three turns gaining 15% in speed), only matching turns do. A second pull less than about 1.1 s after the first one's marks stop, with no rewind between, is therefore absorbed; from about 1.1 s it is measured. Sharp pulls confirm on monotonic windows, a missed mark near the peak waits for the next marks instead of ending the burst, and lost ADC samples keep a finished result. All recorded replays keep identical launch counts and RPM.

## USB serial

Output is drained with a bounded wait and never discarded; the Arduino core's `Serial.flush()` empties the whole transmit buffer after a 10 ms host pause, so it is not used. Backup `K`, restore `R` and the status letters run at once. Every other single-letter command (power off, sleep, settings, session, buttons, storage checks) runs only when it stands alone: after a newline or 20 ms with the receive queue empty, and followed by a newline or the same quiet. `PERF` reports `usb_drain_timeouts` and `usb_rejected_commands`.

## Custom themes

Every UI color comes from a palette with eight roles: background, text, muted, accent, number, warning, ready and alert. The other colors are derived from these. The ten built-in themes map to palettes that render pixel-identical to 0.13.9. A custom theme is a name of up to 14 characters plus the eight roles. Validation requires a dark background and at least 4.5:1 contrast for text roles, and a lower bound for muted text. Custom themes are stored in their own NVS namespace, travel in backup format 2 (format 1 backups still restore), and a damaged record falls back to the default theme. The website theme editor previews the screens with the firmware's own drawing code and uploads over USB.

## RPM milestones

Settings > Celebrate selects New best, Milestones or Both (the default from 0.18 for a unit that never saved a choice). The milestone table holds up to eight rows of an RPM threshold (1,000 to 30,000, unique, sorted) and an effect. A valid pull plays the effect of the highest threshold its displayed RPM reaches, on every pull; with Both, a pull that is also a personal best plays the milestone effect once and keeps the NEW BEST label. The default ladder is 9K to 15K, from Sparkles to Slash. The table and mode are stored together; a damaged record falls back to the defaults. Backup format 3 carries the table only when it differs from the defaults. The USB commands `M` (read) and `U` (write) follow the stand-alone command rule. The Slash effect's slowest frame is 7.8 ms on device.

## Celebration effects and milestone pools

Sixteen effects are available: Orbit, Flames, Sparkles, Shockwave, Lightning and Slash, plus Tidal, Frost, Gale, Eclipse, Radiance, Spin, Storm, Quickdraw, Leaves and Bloom (stored values 8 to 17; earlier values never move). Each runs about five seconds: an anticipation and an impact, a sustain that keeps moving, then a settle. Anything that dims, moves or covers the RPM ends by about 2.1 s, sounds stay 1.3 to 2.8 s, and the recap holds until the celebration ends. Every frame of every effect is bounded below 10 ms at 80 MHz, checked on the host and on device. Milestones (up to 12, at any RPM from 1,000 to 30,000) each hold a pool of effects; a pull reaching one plays a random pick from its pool without repeating the previous pick. 0.15 milestone tables import unchanged; backups stay format 3 when 0.15 can hold the table and use format 4 otherwise, which 0.15 refuses without writing. Custom themes accept any colors; the website warns about light backgrounds and low contrast.

## The 0.17 effects and the effect set

25 more effects are available, in five sets of five: Crimson, Bulwark, Crux, Klaxon and Prism; Sunwheel, Torrent, Blitz, Tigerclaw and Butterfly; Birdsong, Spiral, Pinwheel, Overdrive and Summon; Breach, Bladework, Moonpetal, Barrage and Glitch; Rupture, Boundless, Precision, Umbra and Ravage (stored values 18 to 42; earlier values never move). Each follows the same rules as the 0.16 effects: about five seconds, the RPM readable on every frame, a sound of 1.9 to 2.8 s, and every frame under 10 ms at 80 MHz on device (slowest 8.9 ms).
Every effect stays compiled in, and the effect set picks which ones Settings > Best effect offers and Random plays: a 28-byte record with a 128-bit mask of stored effect values, written only from the website (USB `U` op 3) or a restore. The default is the 16 effects of 0.16, so an updated device behaves as before until the set is changed; a saved Best effect outside the set keeps playing. Milestones can play any effect. `M` reports the set; 0.15 and 0.16 refuse op 3 without writing. Backup format 5 adds the set after the pooled milestones, only when the set differs from the default; other backups keep their format byte for byte, and 0.15 and 0.16 refuse format 5 without writing.

## The 0.18 effects and 128-bit milestone pools

40 more effects are available, in eight sets of five: Haymaker, Palms, Elastic, Chains and Waterleaf; Transmute, Ignition, Spires, Gate and Fracture; Timestop, Zipper, Rush, Menace and Sequel; Swordland, Treasury, Sunblade, Aegis and Trace; Volley, Starfall, Mimic, Scales and Meadow; Rev, Hammer, Foxbite, Detonate and Sharkfin; Slingshot, Presence, Threefold, Banner and Vapor; Crescent, Release, Petalfall, Mask and Blink (stored values 43 to 82; earlier values never move). Boundless is redesigned over the whole screen. Each follows the same rules as before, and every frame of all 81 effects is under 10 ms at 80 MHz on device (slowest: Sunblade, 9.1 ms).
Milestone pools reach every effect: USB request v3 carries 128-bit pools (v1 and v2 requests still apply; older firmware refuses v3 whole), and backup format 6 is written only when a pool holds an effect past 63; other backups keep their format byte for byte, and 0.15 to 0.17 refuse format 6 without writing. Every table stays in 0.16 and 0.17's own NVS slots: a narrow table is their record byte for byte, a wide one a packed record of the same size, with 0.16's view of it in the other slot, so a rolled-back unit keeps its table and the room its saves need.

## Saves and the history log

Automatic saves (history, personal bests and the battery log) go to a log in the `spiffs` partition, which no earlier firmware used and the updater never writes. A save only programs flash that was erased ahead while nothing was measured, a few milliseconds, and the ADC keeps sampling throughout, so a pull that starts during a save is measured in full. Its DMA frames are 4092 bytes, a 102 ms ring that rides one flash operation, and a watchdog restarts the ADC if frames stop for 250 ms (`PERF adc_stalls`). Each record counts only once it is complete, so a power loss leaves the previous save or the new one.
NVS keeps the 0.15 to 0.17 records as a mirror, written at sleep, power-off and restore, so a unit rolled back keeps its history and settings. At boot the newest wins: the log, unless NVS changed since the last mirror (an older firmware saved after a rollback). Settings, themes, milestone tables and the effect set still save to NVS. A save that would grow NVS (a first custom theme, a table or effect set slot filled for the first time) is refused unless 97 entries stay free, so history saves never slow down; the website says so plainly. Wipe all also erases the log.

## Defaults

A unit that never saved these choices now uses the 1-turn peak RPM method, 30% brightness and Celebrate Both. Saved settings are kept.

## 0.18.1

- **USB requests arrive whole.** Every build reads USB into an 8 KB queue (`USB_RX_BUFFER_BYTES`, set before `Serial.begin`). 0.18.0 kept the core's 256-byte queue, which dropped the end of a v3 milestone request (312 characters sent in one write), so milestone saves from the website went unanswered. `check_usb_config` holds one USB configuration for every build, above the longest request line. The website also sends each line in 64-byte pieces, which fixes 0.18.0 units. The queue costs about 8 KB of internal heap; after start-up about 54 KB of DMA-capable internal RAM stays free.
- **Refused lines run nothing.** When a restore, theme or milestone request refuses a line partway, the rest of that line is dropped up to its newline (or after 20 ms of quiet), so a letter inside it cannot start another transfer or run as a command.
- **Sound in step with the frames.** The effect clock moves at its cue to where the sound will be heard, from the measured present lag and the speaker's DMA ring; a sound ready only later joins at the matching sample, and the editor's preview holds its first frame while its sound renders. The speaker mixes mono (M5Unified sets the StickS3 up as stereo), which halves its work on the UI core during frames at the same loudness.
- **IMU task.** A late IMU poll skips the missed 5 ms periods instead of running through them back to back, which could keep the idle task off core 0 until the task watchdog reset the device.
- **Effects.** Sunblade and the slow effects step only what they can draw, with identical frames. Every effect's slowest frame is under 10 ms at 80 MHz with Sound on.

## 0.19.0: added celebration effects

- **Effects without a firmware update.** An added effect is an LLFX file: loop-free bytecode that calls the built-in renderer's own 35 drawing primitives (dots, lines, emitters, strokes, arc trails, sprites and more). It is never native code. The loader bounds every file before it plays (24,000 instructions and 3,000 draws a frame, 4 KB of internal RAM), and a guard stops any frame at 9 ms; after three stopped frames in one play the effect gives way to the plain recap and `FX_OVERRUN` is logged.
- **The store.** Up to 32 added effects live in their own region of the `spiffs` partition (36 slots of 16 KB, beside the history log), written a slot at a time so a power cut leaves the old effect or the new one whole. They take stored values 96 to 127 and play like built-ins: as Best effect, in Random through the effect set, and in milestone pools. Each names a built-in fallback, which plays wherever the effect is removed or cannot play.
- **Sound.** An added effect can carry its own sound: up to 16 native voices (tones and noise, each with a filter and an envelope) set every 2 ms, with notes timed to the sample, rendered into the same buffers as the built-in sounds and synced the same way.
- **USB.** `F` lists the store and each slot. `X` installs, removes, clears or reads back a slot's source as one framed, checksummed request, refused while a pull is measured. `M` adds `loaded=`, the added effects that play, and `CELEBRATION` names the effect that plays.
- **Rollback and backups.** Records that name an added effect are also saved with an older view (its fallback in its place), so 0.18 and 0.15 read their own records after a rollback; older firmware never opens the effect region, so a re-upgrade finds every effect where it was. Backup format 7 carries the added effects and is written only when a unit has or names one; every other backup keeps its format byte for byte, and older firmware refuses format 7 without writing.
- **Sharing.** Effects are shared as text codes (`LLFX1:` and the tokenized, compressed source, about 1,500 characters) or `.llfx` files. The website's effects library compiles them, checks them against the device's frame budget on real recaps and sends them over USB; its compiler, checker and renderer are this firmware's own code compiled to WebAssembly. The compiler and the example effects are in `firmware/tools/fx`.
- **Memory.** The runtime lives in PSRAM and takes 4 KB of internal RAM only when an added effect first plays (if it cannot have it then, the effect plays its stock fallback), so a unit without added effects keeps its DMA-capable memory: about 53 KB stays free after start-up.

## 0.20.0: songs

- **Songs.** An added effect can carry a song of up to 120 s on up to 8 channels, which plays on after its animation until it ends or a pull starts. A song is patterns of rows at a tempo with an order to play them in: notes, note offs, volume and voice changes, at most 64 patterns of 255 rows, 256 order entries and 8 KB compiled.
- **Voices.** Besides 0.19's tones and noise, engine level 2 adds a band-limited pulse with any duty, a 16-point wavetable, two-operator FM, stepped noise and drums. The drums are a bank of eight original synthesized samples (kick, snare, hat, open hat, clap, low tom, high tom, rim) in 16 kHz IMA ADPCM, 13.8 KB of the image; the bank only grows, and a file that names a drum the firmware lacks is refused as needing a newer engine.
- **Streaming.** A song renders in its own task on core 0 at priority 1, below the optical ADC and the IMU, into a ring of four 512-sample blocks (32 ms each) in PSRAM, which the UI feeds to the speaker. The task renders one block at a time and sleeps in proportion, busy at most 60% of the time and always yielding at least 1 ms, so the idle task always runs; a song that cannot keep up leaves gaps of silence, counted as underruns in `MUSIC_STATUS`, and never stalls. A pull fades the song to silence within 20 ms. RPM capture and the 10 ms effect frame budget are unchanged.
- **Render budget.** A song must fit a render budget, as an effect's frames fit the frame budget: at its busiest block it may take at most 20% of core 0 at 80 MHz, by a cost per sounding voice measured on the device for each voice type. The compiler's check (`fxc check`) and the website compute it by rendering the song and refuse a song over it. On the device a song at the budget, over the heaviest effect frames, played its 120 s with no underrun.
- **Compatibility.** An effect that uses no 0.20 feature compiles byte for byte to the 0.19.0 file and plays the same on 0.19.0. A file with a song or a new voice says engine level 2: 0.19.0 keeps it stored whole, lists it as needing an update and plays its fallback in its place, and coming back to 0.20.0 plays it. Share codes add 21 words for the new voices, songs and drums, after version 1's existing words.
- **Website and examples.** The effects library imports MIDI files (formats 0 and 1), turns them into song source, and previews the song with this firmware's own compiler and renderer compiled to WebAssembly; a part that would put a song over its budget is left out. Three original example songs are in `firmware/tools/fx/effects/music`.
- **Memory.** While a song plays the speaker holds about 8.4 KB of internal RAM, as any sound does. The automatic history, best and battery-log saves now build their records in PSRAM, so a save during a song keeps at least 32 KB of DMA-capable internal RAM free.
- **RPM range.** Readings are within about 2% up to 22,000 rpm. Above that they can read up to 6% low (at 25,000-29,000 rpm), as in 0.18 and 0.19: the detector places each mark on a 100 µs grid, which is a few percent of a turn at those speeds. Interpolating the mark between grid points is planned for 0.20.1.

## 0.20.1: RPM at high speed, 6 s songs, a start floor while sound plays

- **Sub-grid edges.** The detector evaluates its 0.5 ms mean every 100 µs and used to place each mark edge on the grid point after its threshold crossing, so periods were whole 100 µs steps: 15,500 rpm read +1.9% and 22,000 rpm +1.0%. Each edge is now interpolated at its crossing between grid points, for both estimators, with the same latency offset.
- **Noise band during a pull.** From about 25,000 rpm the mean sits on a mark's transition at most grid points, so the median slope the noise band is built from became a transition's slope; the band exceeded the marks' whole swing and the burst ended before its peak (27,000-29,000 rpm read up to 11% off). During a confirmed pull the band is now capped at the larger of the band the pull started in and half the marks' swing. Outside a pull it is unchanged.
- **Accuracy.** On the hardware-in-the-loop generator, three pulls at each of 8,000, 12,000, 15,500, 22,000, 25,000, 27,000 and 29,000 rpm read within +0.29% (0.20.0: -10% to +11% above 25,000 rpm). Over the recorded corpus no pull gains or loses validity and readings move by -0.57% to +0.71%.
- **Songs last as long as a celebration.** A song plays at most 6 s. The compiler and the validator the website runs refuse a longer one in plain words. Songs installed under 0.20.0 keep working: a longer one plays its first 6 s and fades out over 300 ms. The example songs are phrases that end, and the MIDI importer takes a 6 s excerpt in whole bars that fades out when the file runs on.
- **A pull's start while a sound plays.** The speaker couples into the optical input. While any sound plays and the detector waits for a pull, a launch must start on marks of at least half the median weakest start mark of the unit's last five confirmed pulls (at least the sensor's own floor, at most 400 counts; three pulls before it applies). It is kept per sensor profile, saved at shutdown within the storage reserve, and cleared by a sensor change or Wipe all. Every recorded pull starts and reads as before; on the host, speaker-shaped coupling that made phantom launches makes none.

## 0.20.2: a 1-minute default sleep and Shake to wake

- **Sleep after** defaults to 1 minute instead of 3 for a unit that never chose. A saved choice, the old 3-minute default included, is kept. An invalid saved value falls back to 1 and is kept as it is. A pull's history is saved before the unit sleeps, as before.
- **Shake to wake**, a new Settings row after Sleep after, On by default. Off makes the inactivity sleep the side key's power-off: the IMU is not armed and its supply not held, a deeper sleep on battery, and only the side key wakes the unit. It is stored in its own NVS key and in byte 6 of the backup's settings section (1 for Off): backups from units with it On are byte for byte as before, and firmware before 0.20.2 refuses one with it Off before writing anything.
- Otherwise the frozen 0.20.1.
- Known issue: a website save while a song plays can make the next song drop out once (the UI loop feeds the speaker); fixed in 0.21, which feeds it independently of the UI.
- Known issue: rarely, after a restart, the device's USB connection stops responding while the device keeps working. Unplug and replug the USB cable to restore it (or hold the side key 6 s).

## 1.1.0: A splash screen of your own, and matches to any number of points

- **Splash screen** (off by default): the LaunchLab logo or the player's own 135 x 240 picture for 1.5 s as it starts or wakes. A press only dismisses it, and a pull takes the screen from it. Not after a crash or a Bluetooth restart.
- **USB**: `B` lists it (`SPLASH_LIST`), `D` puts a picture of 1 to 168 RGB565 colors, selects a mode or clears it. The picture has region kind 7 of the `spiffs` partition, 32 KB at 0x0E8000.
- **Battles**: the match length is any number from 1 to 15 points. The longer of the two players' choices counts, as before.
- **Bluetooth**: the SDK's IPC tasks (`ipc0`, `ipc1`) get 2 KB of stack, not 1 KB, through a linker wrap of `xTaskCreatePinnedToCore` (`ipc_stack.h`). Starting the radio overflowed `ipc0` when an interrupt arrived inside it, and the stick restarted. A build without the wrap, such as the Arduino IDE's, keeps the SDK's 1 KB.

## 1.0.1: Training in plain RPM

- **Training**: each drill asks for a plain RPM, the same for everyone, where it asked for a percentage of the player's power base. Full power 8,000+, Flat launch 6,000+, Soft launch 4,000-6,000, Tilt launch 5,000+, X dash 7,500+, Wind-up, Tungsten and Drop stall 6,000+, Reverse X dash 6,500+.
- **Own targets**: a player's own RPM steps by 500 from 2,000 to 14,000. A percentage set on 1.0.0 reads as the drill's own number; stars, tilts and launches per set are kept, also after going back to 1.0.0.
- **Serial**: `TRAINING_LAUNCH` has `target_rpm=min-max` in place of `power_pct=` and `base_rpm=`.

## 1.0.0: the first major version

- **Bey Compass**: one arrow beside the live level estimates the Bey's first direction of travel for your tilt. Settings, Bey Compass: Right spin (default), Left spin or Off.
- **Tournament logo**: Customize adds the LaunchLab symbol or your own 48 x 48 one-bit image above Recording Only, over USB. It is not in a backup.
- **Training**: Training opens armed: launch and it counts. No explanation pages; tilt, power and launches per set can be set per drill and are remembered; hit and miss sounds.
- **Analysis history**: Analysis lists the last 32 spins and compares two, or up to five each, by how long they kept spinning after 5,000 RPM; a difference one Bey also shows from spin to spin is called Too close.
- **Analysis finish**: Analysis shows the finish as a range from one spin law, or says it has not heard enough (still experimental). Details end where the Bey topples, not at a standstill.
- **Launch RPM**: Launches read correctly where the dark part of the shaft clips the sensor, and a change of light mid-pull no longer inflates the peak RPM.
- **Storage**: Pulls saved after a storage error survive a restart, a restore no longer risks added effects, and a setting storage refuses no longer keeps the sensor awake.
- **Battery**: The battery percentage follows the cell's curve, an empty battery saves and switches off, and menus and idle Bluetooth use less power (calculated, not measured).
- **Speed and sound**: Menus and pages draw faster (host benchmark), sounds play to their end, the effect editor answers while a sound loads, and the Beyblade X page shows each pull's result.
- **Menus**: A shorter Menu with Training first; Settings most-changed first with hold A for the next page or a step back; History opens on the launches; New session at once; String wear check takes back a pull.
- **Battles and Bluetooth**: Battle results reach the other device reliably and several devices pair up correctly; Bluetooth turns on in fewer presses; a first phone pairs by itself only on the Bluetooth page.
- **Sleep**: a device unplugged from a computer now sleeps after its Sleep after time, even when its power controller keeps reporting USB power; a computer whose USB stays silent holds it awake 10 seconds at most.

## 0.22.1: Audit fixes, a faster restart and a steady battery percentage

- **Battery**: plugging in no longer drops the percentage about ten points, and unplugging mid-charge no longer makes it jump; the shown value holds until the estimate catches up, for 30 minutes at most.
- **Storage**: a failed read of a storage superblock no longer formats the history or effects region, and a backup fails instead of leaving out a playable effect.
- **Sleep**: fault paths that could keep the device awake on battery now end on their own.
- **Speed**: restart to READY in about 2.5 s instead of 4.5 s, less CPU in the optical task, fewer pixels sent per frame.

## 0.22.0: Training, and USB output that no longer waits

- **Training**: Menu, Training holds drills in three playlists (Basics, Attack, Stall). A drill explains a launch, asks for five, and marks each on its RPM and the launcher's tilt as the Bey leaves; a set earns up to three stars and the stick keeps each drill's best. Power is marked as a share of your own power base, set by the Full power drill.
- **Backups**: a backup from a unit that has played a drill carries its Training stars and power base (format 8); firmware before 0.22 cannot restore it.
- **USB**: lines the device prints no longer wait for the next line to be sent.

## 0.21.1: TOO SLOW, Min RPM 3,000 by default, more effects online

- **TOO SLOW**: while the detector rearms after a pull that Min RPM kept back, the status line says TOO SLOW in the warning colour instead of REARM, and such a pull ends the last pull's recap so the message is seen; USB lines are unchanged.
- **Min RPM 3,000 by default**: a unit that never chose Min RPM keeps back pulls under 3,000 rpm instead of 4,000; a saved choice is kept.
- **More effects**: the Best effect editor points to Customize at launchlab.beywatch.gg.

## 0.21.0: Analysis (experimental) in place of Mic RPM, Battles, Min RPM and the audit fixes

- **Analysis (experimental)**, Analysis 1.0-rc.5: a recording per launch with a live finish forecast, the fitted decay curve and Details; the newest 32 sessions are archived for export (`J`, `Z`, `scripts/calibration_export.py`). It replaces the Mic RPM page and has its Menu row. Contributed by trumantse1 ([#43](https://github.com/shadohead/launchlab/pull/43)).
- **Battles**: two sticks launched together pair over Bluetooth advertisements, show both launches and keep each rival's record (history-log record type 4). See `docs/FIRMWARE_BATTLES.md` and `docs/BLE_PROTOCOL.md`.
- **Min RPM** (setting 15, 4,000 rpm by default): a slower valid result is never published; `LAUNCH_BELOW_MIN` logs it.
- **Audit fixes**: an all-or-nothing restore, a bounded Bluetooth options list, cut USB transfers dropped, the whole milestone list, Wipe all kept after a rollback, the blocked wipe page's sleep and side key, a bounded sleep deferral and one route for every pull.
- Wake layout `0x4e64`; `SettingsSave` items are 32 bits.

## 0.20.11: The Beyblade X app registers and syncs the stick: the pass button, the clear and power-off, and the curve over the whole pull

- **A Beyblade X page** under Bluetooth: whether an app is here, the launches waiting and the last sync, and the pass's button, A held, which the app asks for to register a pass (status `0x10`).
- **Clear (`0x75`)**: the latest launch number is saved (NVS key `bp_confirmed`), later launches only are listed and the count starts from 0; the answer is A1, the status and the empty list. `BATTLE_PASS_CLEAR confirmed= listed=` is printed.
- **Power-off (`0x63`)**: the link ends 300 ms later, once its packets have gone.
- **The curve over the whole pull**: 32 equal time spans from the pull's start to its last turn, each the RPM averaged over its span.
- Contributed by MaximilianRTS ([#47](https://github.com/shadohead/launchlab/pull/47)).

## 0.20.10: Battery savers for a carried stick and a held one, and a battery percentage that no longer reads high while charging

- **A carried stick stops waking itself**: each shake wake that ends with no button, pull or command is counted (NVS key `idle_wakes`), and the third in a row sleeps for the side key alone. Any use clears the count and arms the shake wake again.
- **A shorter unused shake wake**: 15 seconds after the movement stops and at most 60 seconds after the wake (30 and 120 through 0.20.9).
- **The screen dims while held**: 30 seconds after the last button, pull, USB command or recap, whether the stick moves or not.
- **Default brightness 20%** for a stick with no saved brightness.
- **Charging percentage**: the charger's 150 mV rise is taken off the reading while it charges; through 0.20.9 it showed 50% at about a quarter charged and 100% at 84%. No current saving has been measured for any of these.

## 0.20.9: Experimental Bluetooth that Battle Pass apps can read, a Menu in groups, and a charging icon on the main page

- **Bluetooth (experimental)** under Menu → Bluetooth, with two profiles: the Battle Pass profile (`docs/BLE_BATTLE_PASS.md`), read without pairing by apps written for the BEYBATTLE PASS, and the paired LaunchLab profile (`docs/BLE_PROTOCOL.md`), built on a prototype contributed by MaximilianRTS. Off by default; while off the stack is never started. Turning it on shows an Experimental notice first and restarts the stick. A connected phone keeps the stick awake for 10 minutes after the last button press or pull at most.
- **Orientation over Bluetooth** on the LaunchLab profile: live orientation (a quaternion about ten times a second, event type 2, op 12) and the latest pull's tilt replay (op 11), the poses the recap draws.
- **The Menu** is in three groups: History, New session, Tournament; String wear check, Mic RPM; Battery, Bluetooth, Settings; then Back. A saved navigation state from an older release wakes on the same row.
- **Charging icon**: while the stick charges, the main page shows the corner battery with a bolt through it; the Menu and Settings pages draw the same bolt. Battery icon Off hides it.
- The Bluetooth setting is id 14 in the protocol (11 in the prototype), and it is not part of device backups. Poses are the stick's own; the prototype's launcher model and level reference are not in this release.

## 0.20.8: About, the battery icon and songs without gaps

- **About** in Settings, after Wipe all: the firmware release and build, the unit's ID (its factory MAC, which is also its USB serial number, so it matches what the updater shows) and how many pulls its history holds. It edits nothing; A or hold B returns to its row.
- **Battery icon** in the top right corner of the Menu and History lists, Settings, its editors and About: the charge as a phone shows it, with no percentage, in the theme's text color, its warning color at 20% or less and its ready color while charging, from the Battery page's own reading every 5 s. Not on Main, the recap, the graphs or the Battery page. Settings → Battery icon: On (the default) or Off, saved as NVS key `battery_icon`; the device backup carries Off in the settings section's last reserved byte, so older backups restore as On and firmware before 0.20.8 refuses a backup with it Off before writing anything.
- **Saved navigation.** About is setting 12 and Battery icon 13, so Back moves to 14 and the wake state gets a new schema (`WAKE_MAGIC` 0x4e5f); a state saved by 0.20.3-0.20.7 still wakes on Back.
- **Songs without gaps.** The music task frees a ring slot from the speaker's own count of the requests it holds instead of waiting for the UI loop's next feed; the ring holds 16 blocks (512 ms, in PSRAM); a song's first 8 blocks render back to back; a song starts once 3 are rendered and the UI queues spans of up to 4 blocks in each of the channel's two requests, so a single 200 ms UI stall plays no silence. A song's effect holds its first frame until its first block is queued, then lines up with it. `MUSIC_STATUS` adds `begin_ms` and `max_dry_ms`.
- Otherwise the frozen 0.20.7.

## 0.20.7: Mic RPM

- **Mic RPM** on the Menu, between String wear check and Back. The built-in mic runs only while the page is open: after each pull it plots the RPM heard from the spin over time, seeded by the optical peak, which stays a separate marker. The mic and speaker share the ES8311, so the speaker is muted while the page is open and comes back by every way out. The mic starts only with 9 KB above the 32 KB DMA heap floor and stops if the heap falls through it.
- **Sleep.** Sleep and the side key leave the page and wait for the mic to stop, 30 s at most (`POWER_OFF_NOTICE mic_stop_timeout`). After 0.20.6's codec power-down at the end of a sound, the mic's own ES8311 list powers the codec back up.
- **Internal heap.** The mic's state and USB `t`'s demo history live in PSRAM, and the mic task makes no IRAM-placed FreeRTOS calls: static internal RAM is 2,648 bytes below 0.20.6's. The USB status leaves the mic's lines out while the speaker is powered and feeds a playing song between its groups of lines.
- Serial: USB `m` opens or closes the page; while it is open `A` sends the last pull's sound and `Y` reruns the mic bench; `W` keeps each spin's 4 kHz tracker line in PSRAM until the next boot and `V` sends them. `MIC_STATE`, `MIC_SPIN`, and in `p` `MIC_STATUS`, `MIC_READING`, `MIC_BENCH` and `MIC_SPIN_LOG`.
- Otherwise the frozen 0.20.6.

## 0.20.6: the battery and sleep fixes

- **Units that never slept.** Four paths kept a unit awake until its battery was flat, each without a time limit: movement after use (any movement restarted the sleep timer), a write NVS refused at power-off (the history copy or the wake page marker), steady optical marks (a flickering light or a fan held the detector measuring) and a button held down. Movement now keeps a used unit awake at most 5 minutes after its last button, pull or command, or the selected Sleep after if longer; with the history log holding the pulls a refused NVS copy no longer stops the sleep, and the unit wakes on Main without a refused marker; a measuring phase counts as a pull for 30 s, and after two refused sleeps a minute apart the next one stops sampling anyway, dropping the marks; a held button counts for 30 s. The side key stops sampling after its 10 s wait instead of giving up.
- **Standby.** A shake wake in a moving bag sleeps within 2 minutes. A standby begun on a charger finishes its power-off when the cable is pulled (the PM1's 5 V removed interrupt, and a 15-minute re-check on a charger). The ES8311 codec is powered down after every sound and before any sleep, the standby leaves the green LED off, an IMU that cannot be armed sleeps for the side key, and charging is turned back on at every boot.
- **Screen and sampling.** The display sends only the rows of a frame that changed, and a whole frame at least every 10 s. Every start of the optical ADC is re-timed to the clock it runs at, so it always samples at 50 kS/s.
- Serial: `POWER_OFF` adds `since_use_ms=` and `forced=`; `POWER_OFF_DEFERRED optical_busy`; `POWER_OFF_NOTICE nvs_copy_failed` and `wake_mode_save_failed`; `PERF` adds `frames`, `whole_frames`, `unchanged_frames`, `pushed_rows` and `adc_retimes`.
- The battery lab build (`LAUNCHLAB_POWER_LAB`, `firmware/build-m5-lab.sh`, `firmware/tools/power_lab.py`) measures screen-on savers and is never shipped.
- Otherwise the frozen 0.20.5.

## 0.20.5: the recap graphs RPM turn by turn

- **RPM per turn.** The recap graphs the pull's RPM turn by turn in place of the frozen Start/End level dots: time across, 0 RPM at the foot, the fastest turn on the top line labelled in thousands (6.5K, 12K), with two or three faint whole-thousand reference lines below it. Each turn is a dot on the line, the fastest larger. After a restart the recap says "No RPM curve".
- The RPM detector keeps a curve of every strong turn of the current or last launch: up to three slower turns as the gear starts (at least 300 RPM), the confirming turns, every strong turn through the peak, and the slow turns that end it. A pull past 96 points folds them in pairs, keeping the faster turn, so the peak survives. Nothing in the detector reads the curve: the RPM, the launch floor and the re-arm are unchanged.
- **The tilt replay** plays twice after a pull, each pass holding its last frame 500 ms, and the recap closes after 5 s, or once both passes and a second's hold are over for a long recording. Opened with A it loops until A again or a pull. Its progress runs down a track at the right edge; the up arrow is gone.
- Automatic history and power-log writes wait for a pull's recap as before, and for a loop only through its first pass.
- Serial: `RPM_CURVE` when the UI takes a pull's curve; `e` exports `RPM_CURVE_EXPORT` and one `RPM_CURVE_POINT t_ms= rpm=` per turn.
- Otherwise the frozen 0.20.4.

## 0.20.4: String wear check measures the retraction

- **String wear check** (renamed from Wear check) measures the retraction after a hold, never the pull out. In 0.20.3 a pull out faster than the 1,000 RPM launch floor was counted as the pull, and a retraction let go within the detector's re-arm second was lost.
- Each pull is: PULL OUT (WAIT while the detector re-arms), HOLD (no strong turn of the gear for 0.5 s and the detector ready to measure), then LET GO; the next measured burst is the retraction and is judged by its tilt as before. A measured pull out is logged and never counted. Letting go before LET GO shows "Retry: hold longer"; turns after LET GO that never become a result show "Retry: not measured".
- Movement is a run of five strong turns of the gear: single marks and the swings of handling the unit are not a pull. The RPM detector only gains a read-only counter of strong turns; its measurement is unchanged.
- The tilt is read in Settings, Mounting (Top or Sidecar), and the page shows it. On the level stage, a unit held level in the other Mounting but not in its own shows "Sidecar install?" (or "Top install?") and "Settings > Mounting".
- Otherwise the frozen 0.20.3.

## 0.20.3: Wear check

- **Wear check**, a new Menu row (Back moves to row 6): a guided measurement of how fast the launcher's string rewinds, in three stages of three pulls, level, pulled down at 90 degrees and pulled up at 90 degrees, each within 12 degrees of its target. The first accepted pulled-down pull fixes the direction and the third stage must point the other way. The result shows the average retraction RPM over the nine pulls, the mean of the stage medians and each stage's average. There is no health percentage yet (`WearCheck::FRESH_BASELINE_RPM` is 0 until it is calibrated against a fresh launcher).
- Its pulls go to the wear check only: not to the history, the session, personal bests, milestones, celebrations, songs, the tilt replay, the start-mark reference or NVS. Leaving the page hands pulls back to history.
- The RPM detector is unchanged: a retraction is measured like any pull, from the 1,000 RPM launch floor. After each pull the detector re-arms for a second, extended while turns continue, and a release inside that time is the pull's own rewind and is never reported; on target the page shows WAIT until a release would be measured.
- A pull held on target before its burst may end up to 18 degrees off (release recoil). Saved wake navigation has a new layout, so an older Menu Back row still wakes on Back.
- Otherwise the frozen 0.20.2.
- Known issue: a website save while a song plays can make the next song drop out once (the UI loop feeds the speaker); fixed in 0.21, which feeds it independently of the UI.
- Known issue: rarely, after a restart, the device's USB connection stops responding while the device keeps working. Unplug and replug the USB cable to restore it (or hold the side key 6 s).

## Flash layout and checks

Bootloader: `0x0`; partitions: `0x8000`; boot selection: `0xe000`; application: `0x10000`. Ordinary updates and deliberate rollback write only the application and preserve settings/history. First install uses all four images after the updater's explicit confirmation.

Run `bash scripts/test-firmware.sh`, `python3 scripts/verify-artifacts.py`, and `npm test` in `site/` to check firmware behavior, frozen artifact identities and updater guards. `npm run build` in `site/` creates the compatibility redirect and copies the unchanged public artifacts; it builds no flashing interface.
