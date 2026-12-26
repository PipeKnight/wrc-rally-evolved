# TOCA on the phone at full speed with sound · 24 December 2026

> **Correction, 26 December 2026: every speed, sound gap, left-out picture and temperature on this page comes from TEST builds.** In the players' APKs of
> 24 and 25 December the options for leaving out pictures did nothing ([cause](toca-release-2026-12-26.md#rehearsal-26-december)), so those apps draw every picture, run slower in heavy scenes and
> get hotter than these numbers say. What a player's app of that time does is measured only at the start of a race: about 800 sound gaps in TOCA 3 and 210 in TOCA 2, against 0 with the options at work.

Xiaomi 13 Ultra (Adreno 740), Android 15, stock power mode, about 32–38 °C at the battery. Both games now hold their speed
for a race minute with AAudio running. Speed is guest fields over wall time. Every run of a route ended with the
same guest memory hash and cycle count, so the settings below change nothing in the game itself.

| Same route, sound on | Before | After |
|---|---|---|
| TOCA 3, World Tour, fields 5400–9000 (60 s) | 79.2 % and 79.0 %, 3,363 and 3,378 underruns | 100.00 % and 100.02 %, 2 and 0 underruns |
| TOCA 3, slowest 100 fields | 25.2 and 25.5 ms per field | 16.9 and 17.0 ms (target 16.67) |
| TOCA 3, pictures left out | none | 1,183 and 1,191 of 3,899 (31 %) |
| TOCA 2, DTM at Hockenheim, fields 8700–11700 (60 s) | 100.0 % and 99.6 %, 9 and 37 underruns | 100.02 % and 100.00 %, 0 and 0 underruns |
| TOCA 2, slowest 100 fields | 20.6 and 21.2 ms | 20.0 and 20.1 ms (target 20) |
| TOCA 2, pictures left out | none | 302 and 300 of 3,700 (8 %) |

"Before" is the renderer of the [23 December APKs](toca-mobile-2026-12-23.md) in the same measuring program with both new
settings off, in the order before, after, after, before. The "after" column is from the final code, measured half an hour later on a warmer
phone. Left-out pictures are counted from the start of the lead-in.

The TOCA 3 drive is the verified recording of 22 December and ends on its cycle count (44,236,939,938). The TOCA 2 recording did not fit: the app's
build is 19 fields off, which put the car into a wall. The numbers above are from the bench's own driver, which followed the racing line for
1.26 km in every run. That car starts last and soon drives alone, so TOCA 2 with a full field around the car is not covered. The 23 December tutorial
race with traffic was slower (92.9 %).

Not measured: anything longer than a minute, other tracks, weather and split screen, other phones, and how the uneven picture rate
feels. The [release gate](https://github.com/PipeKnight/toca-race-driver-2/blob/ci/android-arm64/android/README.md#acceptance-before-release) is still open.

## What limited the speed

- **TOCA 3 was held back by the graphics chip**, not by the game's own thread as the handoff assumed. The chip was
  busy 95 % of the time, and not showing the pictures at all gained only 2 points.
- Fixing the game thread to the fastest core made it four times slower: the system keeps that core at 864 MHz.
- The system also caps the processor clusters at 2,592 and 2,227 MHz and the graphics chip at its third step. Xiaomi's performance
  mode may lift that. It is a setting of the owner's phone and was not touched.

## What changed

1. **A thread for the vector unit.** `Render(true)` in [mobile-fast.hpp](interactive/mobile-fast.hpp) starts the worker that the desktop
   versions already use. The game thread went from 16.4 to 10.7 ms per field in TOCA 3 and from 16.0 to 9.4 ms in TOCA 2.
   On its own it gains almost nothing while the graphics chip is the limit, but it leaves time for the next step.
2. **Whole pictures are left out while the chip is behind** ([frame_drop.hpp](interactive/frame_drop.hpp)). Only draws into a buffer that will
   be shown go, plus side pictures (mirror, reflection) that the game has redrawn for each of its last 16 pictures. Uploads,
   palettes and everything else always run, and a buffer that misses its draws is never shown. It starts when two fields wait and the game is
   less than 1 ms ahead. The start screen has a switch for it. A game that reads its picture back must not use it.
3. **Pacing.** When the full audio buffer had held the game back, the clock counted that as being late. The game then left out pictures
   for no reason: 40 % in TOCA 2 instead of 8 %, on the same drive.
4. **Sound starts with 80 ms in the buffer** instead of 40. With 40 ms, and before the pacing change, one of two TOCA 3 minutes had 5
   underruns. The two that remain now came in one slow stretch at field 6250.

Pictures that were drawn are the same: 111 of 111 compared fields in TOCA 2 and 37 of 37 in TOCA 3 are bit-identical to the old settings.

## Tried and left out

- The two GIF/VIF patches of The Fast and the Furious (`held-textures`, `vif-in-place`, commit `b1a9d70`): same guest state, the
  vector thread went from 10.67 to 9.80 ms per field in TOCA 3 (two pairs). The speed was at its limit already. Worth taking with the
  next change of the runtime, for heat and for the slower games.
- Waiting for three queued fields before leaving pictures out: 86 % and 116 underruns.

## VU0 is already compiled

Battle Gear 3 lost most of its emulation thread to the VU0 interpreter. Neither TOCA game does. Counted from the checkpoint over the race drive:

| | Fields | VU0 calls | Interpreted | Game thread if forced to interpret |
|---|---:|---:|---:|---:|
| TOCA 2 | 1,900 | 154,894 | 0 | 7.02 to 7.33 ms per field |
| TOCA 3 | 1,500 | 942,769 | 0 | 9.82 to 11.28 ms per field |

The forced arm (`PS2_VU0_INTERPRET=1`) moved every call to the other counter and ended on the same guest memory, so the counters work. Its cost is
from one run per arm. Menus, other tracks and other cars were not counted. The bench prints both counters after each trial.

## Controls

The [touch controls](touch/README.md) of GT3 Revisited replace the old zones. In a race with scripted buttons, both games use Cross for gas, Square for
the brake, Circle for the handbrake, Triangle for the camera and R2 to look back. The shift buttons (R1, L1) are not confirmed: the profiles
used have automatic gears. [touch-check.py](interactive/touch-check.py) covers installation, menus by finger, pedal, steering, Home and return, handing over to
a controller, quitting and starting again.

## Next

- Done in the [second record](toca-races-2026-12-24.md): lower the cost on the graphics chip, so that fewer pictures are left out in TOCA 3. MIT commits of ps2-native-recomp to try: `99c285a`, `30b9aaf`,
  `89ac149`, `2ab7d56`, `c6a9afb`.
- TOCA 2 in traffic, on the same bench.
- Three clean minutes in a row per game, then the 20-minute routes.
- The measuring program is in [interactive/bench](interactive/bench/README.md).
