# Race bench

Repeats one recorded drive on the USB phone with different host settings and compares speed, sound and pictures. The
`.bench` package has its own ID, key and memory card, so that the player's `.personal` app is never touched. It contains
translated game code: keep it local.

- `build.sh GAME NAME [OBJECT ...]` links the app from an existing private build. Extra objects replace archive members. See its
  header for the environment.
- `bench.hpp` is compiled into `android/driver.cpp` with `-DBENCH`. It reads `bench.txt` beside the installed disc: a tape of pad
  input, a checkpoint, where to measure, and settings such as `split` (vector thread), `drop` (pictures that may be left out in a row) and
  `prime` (audio frames before the sound starts). `mode` and `parts` choose the renderer's combined savings (`Part` in
  [ordered_strip.hpp](../../ordered_strip.hpp)), `hide 1` leaves out showing the picture, because the panel's 60 Hz otherwise limits an unpaced run,
  and `disc FILE` boots another image, such as a CHD. A trial that boots the game needs `clock SECONDS`: the game reads the date, so its memory
  otherwise differs in every run.
- `drive.hpp` follows a racing line (`road`, `player`, `drive` in the plan) where a tape does not fit: a tape recorded on another
  build can be a few fields off and send the car into a wall. Look at the pictures of a route before you time it.
  `grip` (sideways m/s²) and `top` (m/s) make it race instead of cruise. For a long run, `heat N` reads the battery temperature every N seconds.
- `half 1` draws every second picture, `ahead N` lets the game run N fields ahead of the drawing before it waits (2 without it, 3 in WRC:
  Rally Evolved). With `swap N` it changes every N fields between `ahead` and `other`. `early 1` leaves out a skipped picture's vector programs too (`../picture_skip.hpp`, WRC only); `early_other` is the second value for `swap`. `env PS2_WAIT_STATS 1` with `log 1` writes to `runtime.txt` what the game thread waits for. `unserved` in the results is
  the time in which it was ready to run and got no processor core.
- Left-out pictures are counted from `first` on. The lead-in runs flat out and always leaves some out. Make `first` a multiple of 100.
- `bench.py GAME APK --plan plan.json` runs the arms of a plan in the given order and prints speed, time per thread, underruns and the
  hash of guest memory. The hash must be the same in every arm. It waits while the battery is above 38 °C, takes the
  [phone lease](../../device_slot.py) and stops if another app has the screen.
  While `local/android/phone-held.txt` exists it does not touch the phone, and it writes that file itself when another app takes the screen, so
  that no later trial starts. An open home screen does not prove that nobody is using the phone: ask.
  `ANDROID_ADB_SERVER_PORT` chooses the adb server (5037 without it).
- `shots.py CONTROL CANDIDATE` compares raw pictures of two trials (`"shots": N` in the plan) by the project's colour rule. Never
  time a trial with pictures.
- `sheet.py FOLDER OUT.png` puts all pictures of a trial on one sheet.
- `clocks.py` records processor clocks with Perfetto.
- `host.sh` builds the WRC driver for Linux with the same renderer, translations and plan, so a change can be checked for
  identical memory and pictures without a phone. Its times say nothing about a phone. `HOST_PROFILE=FROM,TO` samples the
  processor time of these fields, and `host-profile.py` names the samples.
- For long routes on a slow chip: `blind N` draws nothing before field N, `every N` draws only the last fields before each multiple
  of N, and `mute 1` (`host.sh` only) sends nothing to the chip at all. `write FILE` records a driven race as a tape.
- `scale`: metres in a unit of the game (1 without it). Rumble Racing: 5.
- `track`, `track_count` and `track_stride` take the racing line from the game's memory, from a start to a finish. `backwards` and
  `mirrored` describe the car's matrix.
  Where the addresses change from track to track, `track_gap METRES` finds the line by the distance of its points, and without `player` the
  bench holds the throttle for three and a half seconds to find the car, and takes the longest line under it. That much straight on must
  be possible at the start. `rescue BITS` holds these pad buttons for three seconds when the car stands still or leaves the line (1 is
  SELECT, which puts the car back on the road in WRC: Rally Evolved).

A field is one tick of the guest's video clock: 20 ms PAL, 16.67 ms NTSC. "Potential" in the output is the speed without the
sleep that paces the game. It says nothing when the audio buffer did the pacing.

## A recorded profile

`PROFILE=file.profdata` for `android/wrc/build.sh` hands clang a profile of the game (`-fprofile-instr-use`). To record one: compile the runtime,
the renderer, the vector programs and the busiest translated units for Linux with `-fprofile-instr-generate`, run a few typical places with
`LLVM_PROFILE_FILE` set, and merge the results with `llvm-profdata merge`. The translated libraries have to be compiled with the same profile.
Measure every thread afterwards. The first profile of WRC was recorded with `mute 1` and included the loading of the saved states. Used for the whole
program it made the game thread 14 % faster, but the vector thread took 1.5 times and the drawing thread 1.6 times as long.
Clang 18 on Linux and the NDK r27c understood the same file. The profile contains function names and counts of the game's code: never commit it.
