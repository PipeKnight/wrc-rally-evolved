# Race bench

Repeats one recorded drive on the USB phone with different host settings and compares speed, sound and pictures. The
`.bench` package has its own ID, key and memory card, so that the player's `.personal` app is never touched. It contains
translated game code: keep it local.

- `build.sh GAME NAME [OBJECT ...]` links the app from an existing private build. Extra objects replace archive members. See its
  header for the environment.
- `bench.hpp` is compiled into `android/driver.cpp` with `-DBENCH`. It reads `bench.txt` beside the installed disc: a tape of pad
  input, a checkpoint, where to measure, and settings such as `split` (vector thread), `drop` (pictures that may be left out in a row) and
  `prime` (audio frames before the sound starts).
- `drive.hpp` follows a racing line (`road`, `player`, `drive` in the plan) where a tape does not fit: a tape recorded on another
  build can be a few fields off and send the car into a wall. Look at the pictures of a route before you time it.
- `bench.py GAME APK --plan plan.json` runs the arms of a plan in the given order and prints speed, time per thread, underruns and the
  hash of guest memory. The hash must be the same in every arm. It waits while the battery is above 38 °C, takes the
  [phone lease](../../device_slot.py) and stops if another app has the screen.
- `shots.py CONTROL CANDIDATE` compares raw pictures of two trials (`"shots": N` in the plan) by the project's colour rule. Never
  time a trial with pictures.
- `sheet.py FOLDER OUT.png` puts all pictures of a trial on one sheet.
- `clocks.py` records processor clocks with Perfetto.

A field is one tick of the guest's video clock: 20 ms PAL, 16.67 ms NTSC. "Potential" in the output is the speed without the
sleep that paces the game. It says nothing when the audio buffer did the pacing.
