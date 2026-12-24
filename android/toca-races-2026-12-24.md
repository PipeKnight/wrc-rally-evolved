# TOCA: fewer left-out pictures, whole races, heat and CHD · 24 December 2026

Xiaomi 13 Ultra (Adreno 740), Android 15, stock power mode, sound on, the [race bench](interactive/bench/README.md). Second record of
the day; the [first](toca-mobile-2026-12-24.md) brought full speed for a minute, but TOCA 3 left out 31 % of its pictures to hold it.

Pictures are counted only in the measured fields. All arms of one route ended with the same guest memory and cycle count.

| One minute, normal speed, sound on | Before | Now |
|---|---|---|
| TOCA 3, Oschersleben in traffic, fields 5500–9000 | 1,042 of 3,500 left out (30 %) | 52, 55 and 68 of 3,500 (under 2 %) |
| TOCA 2, Hockenheim, start among 21 cars, fields 8100–11100 | 184 and 181 of 2,900 (6 %; 35 % in the first two seconds) | 2 and 4 of 2,900 |
| TOCA 2, Hockenheim alone, fields 8700–11700 | 6 of 2,900 | 0 of 2,900 |

Speed was 100 % and there were no audio underruns in any of these runs. The start of a TOCA 3 race with 20 cars is still the hardest place:
158, 158 and 160 of 1,400 pictures (11 %) in its first 25 seconds.

## What lowered the load

The two earlier programmes each found savings that were tested one at a time and never together. Modes 64 (TOCA 3) and 65 (TOCA 2) in
[ordered_strip.hpp](ordered_strip.hpp) combine them; `parts` turns each off for a trial. The graphics chip then needs 14.9 instead of
20.8 ms per field in TOCA 3 and 12.5 instead of about 17.7 ms in TOCA 2 without pacing.

Left-out pictures in the heaviest stretch of TOCA 3 (fields 5500–7000, 1,500 pictures) with one saving turned off. One run each; the
full set gave 31 and 42 at the two ends of the series, so differences under about 15 mean nothing.

| Turned off | Left out | What it does |
|---|---:|---|
| nothing | 31, 42 | |
| joined uploads | 110 | neighbouring texture uploads share one command |
| lanes | 88 | wide flat strips use 16-pixel columns |
| palette | 86 | one palette load per group instead of 16 |
| inset | 86 | a shader for textures inside a known area |
| columns | 78 | a shader for tall strips |
| overlay | 66 | a shader for see-through layers |
| mip shader (new) | 48 | opaque textured surfaces with distance levels |
| plain shader (new) | 43 | opaque surfaces without a texture |

The combined mode also stopped decoding the reflection picture of TOCA 3 again for every car: about 28 times per field.

**Pictures:** 52 of 52 compared fields in TOCA 3 and 50 of 50 in TOCA 2 are bit-identical to the renderer before, over the whole routes.

Tried without gain and removed: skipping uploads that repeat what memory already holds (about 1 % of the pixels, no time saved), mailbox
presentation, a later start of leaving out pictures, and fewer wake-ups between threads (`PS2_HANDOVER_WAKE_KB=1024`).

## Whole races

| | Length | Speed | Underruns | Left out | Battery |
|---|---|---|---:|---|---|
| TOCA 2, Hockenheim, all 3 laps to the results | 9.3 min, 14.3 km | 100.00 % | 0 | 0 of 27,898 | 37.9 → 39.0 °C |
| TOCA 2, Adria, 1 lap, then the car stood at a wall | 6.6 min | 100.00 % | 0 | 20 of 19,900 | 37.8 → 39.5 °C |
| TOCA 3, Clio Cup at Hockenheim Short, laps 1–15 of 20, first 20 minutes | 20 min | 100.00 % | 0 | 1,967 of 72,000 (3 %) | 37.9 → 42.8 °C |
| the same run, the rest | 11.7 min | 98.3 % | 3,797 | 4,800 of 42,000 (11 %) | 42.8 → 43.5 °C |

A driver program steers these races, brakes early and soon drives at the back. The starts and the minute above are the ones with cars around.
The Adria race is not a complete one; the driver can now back away from a wall, and the race has to be repeated.

## Heat

**TOCA 3 stays clean for about 20 minutes, then the phone slows itself down.** The battery passed 40 °C after 6 minutes, 42 °C after 14 and ended at
43.5 °C, above the 38–40 °C that the owner accepts. From minute 21 on (above 42.8 °C) the system
capped the processor at 1,056 MHz (1,401 before): up to 16 % left out in a minute, and gaps in the sound. The battery was full and not
charging, so this is the game's own heat. The room temperature is not known and the phone was already warm.

**A cooler mode, not proven yet.** "Half the pictures (cooler phone)" on the start screen draws every second picture, evenly. It is off by
default. In two one-minute runs the graphics chip and the processor did less (31.0 and 31.3 instead of 34.4 and 34.7 ms of processor time per field) and the skin sensor
ended at 45.6 and 45.7 °C against 47.4 and 48.7 °C, but those runs also started cooler. A 20-minute run was cut short after 3 minutes because the owner
needed the phone. Keep or remove the switch after that run.

## CHD

The games now also open a CHD ([disc](disc/README.md)). TOCA 3 shrinks from 4.70 to 2.58 GB and TOCA 2 from 4.69 to 2.70 GB.

- Every byte of four images equals the ISO: both games with default settings, and TOCA 3 also with zstd and as a CD image made by mistake.
- On the phone the race minute of TOCA 3 from the CHD ended on the same memory and cycles as from the ISO: 60 and 63 pictures left out against 52
  and 55 (TOCA 2 was not raced from its CHD), no underruns. The game waited 0.11–0.12 s in total for unpacking, over the whole run with the start of the game.
- Reading ahead: the runtime announces a read when the simulated drive starts it, and a worker unpacks it meanwhile. The longest single wait was 90 ms. It
  probably belongs to loading the program at the start; the bench now resets the counter at the first measured field.
- Not measured yet: a cold start and the loading screens from a CHD with sound. The ISO run was interrupted in the menus
  (field 5250); it had 6 underruns by then, 4 of them in one place near field 2900.

## Still to run on the phone

1. The new APKs: start screen with the new switch, ISO and CHD, card and disc kept over the update.
2. TOCA 2 at Adria, all 3 laps. 3. TOCA 2 cold start, ISO against CHD. 4. TOCA 3 for 20 minutes with half the pictures.

## Not covered

- A race against rivals that stay close for several laps, rain, split screen, replays and the career.
- Other phones, and how two thumbs feel. The owner has a short list to try by hand.
