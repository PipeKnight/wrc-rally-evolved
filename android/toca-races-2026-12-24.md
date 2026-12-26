# TOCA: fewer left-out pictures, whole races, heat and CHD · 24 December 2026

> **Correction, 26 December 2026: every speed, sound gap, left-out picture and temperature on this page comes from TEST builds.** In the players' APKs of
> 24 and 25 December the options for leaving out pictures did nothing ([cause](toca-release-2026-12-26.md#rehearsal-26-december)), so those apps draw every picture, run slower in heavy scenes and
> get hotter than these numbers say. What a player's app of that time does is measured only at the start of a race: about 800 sound gaps in TOCA 3 and 210 in TOCA 2, against 0 with the options at work.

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
| TOCA 2, Adria, all 3 laps to the results | 7.3 min, 8.7 km | 99.99 % | 1, in the menu after the race | 14 of 21,601 | 36.4 → 37.7 °C |
| TOCA 3, Clio Cup at Hockenheim Short, laps 1–15 of 20, first 20 minutes | 20 min | 100.00 % | 0 | 1,967 of 72,000 (3 %) | 37.9 → 42.8 °C |
| the same race, the rest | 11.7 min | 98.3 % | 3,797 | 4,800 of 42,000 (11 %) | 42.8 → 43.5 °C |

A driver program steers these races, brakes early and soon drives at the back. The starts and the minute above are the ones with cars around.

## Heat

**TOCA 3 stays clean for about 20 minutes, then the phone slows itself down.** The battery passed 40 °C after 6 minutes, 42 °C after 14 and ended at
43.5 °C, above the 38–40 °C that the owner accepts. From minute 21 on (above 42.8 °C) the system
capped the processor at 1,056 MHz (1,401 before): up to 16 % left out in a minute, and gaps in the sound. The battery was full and not
charging, so this is the game's own heat. The room temperature is not known and the phone was already warm.
The repeat below started 2 °C cooler and stayed clean for its 20 minutes, but it too was at 42.1 °C when it ended.

**Half the pictures keeps the phone inside the limit.** The switch "Half the pictures (cooler phone)" on the start screen draws every second
picture, evenly. The same 20 minutes of the Clio race, one run each, both started at 35.9 °C and ended on the same guest memory and cycles:

| | All pictures | Half |
|---|---:|---:|
| Speed, underruns | 100.00 %, 0 | 100.00 %, 0 |
| Left out | 1,794 of 71,900 (2.5 %) | 35,951 of 71,901 (50 %) |
| Battery after 10 and 20 minutes | 40.0, 42.1 °C | 38.2, 39.5 °C |
| Skin sensor after 20 minutes | 51.9 °C | 48.2 °C |
| Processor time per field | 39.4 ms | 33.2 ms |

The battery was still rising by about 0.2 °C every two minutes at the end, so 40 °C may be passed in a longer race. Movement is 30 instead
of 60 pictures a second. The owner chose it as the default for TOCA 3 on
24 December; TOCA 2 stayed under 40 °C in its races and keeps every picture (`half` in each game's `game.env`). A race minute with a test build whose switch was on
left out 1,750 of 3,500. That holds for the TEST build only: in the players' APKs the switch did not reach the renderer until 26 December. A menu that keeps one picture buffer still shows every picture.

## CHD

The games now also open a CHD ([disc](disc/README.md)). TOCA 3 shrinks from 4.70 to 2.58 GB and TOCA 2 from 4.69 to 2.70 GB.

- Every byte of four images equals the ISO: both games with default settings, and TOCA 3 also with zstd and as a CD image made by mistake.
- On the phone the race minute of TOCA 3 from the CHD ended on the same memory and cycles as from the ISO: 60 and 63 pictures left out against 52
  and 55 (TOCA 2 was not raced from its CHD), no underruns. The game waited 0.11–0.12 s in total for unpacking, over the whole run with the start of the game.
- Reading ahead: the runtime announces a read when the simulated drive starts it, and a worker unpacks it meanwhile. The longest single wait was 90 ms. It
  probably belongs to loading the program at the start; the bench now resets the counter at the first measured field.
- Cold start with sound, from power-on to the race, ISO against CHD, two runs each per game: speed 99.98–100 % everywhere. TOCA 3 had no underrun.
  TOCA 2 had 1 and 2 with the ISO and 2 and 4 with the CHD, always while the race loads (fields 7900–8100), where it also leaves out about 85 pictures.
  Whether the CHD adds one or two there cannot be told from two runs. The game waited 0.2 s (TOCA 3) and 0.9–1.1 s (TOCA 2) in total for unpacking; the longest
  single wait was 11 ms.
- With the console's clock fixed, both games ended the cold start on the same memory and cycles from ISO and CHD. Without that the memory differs
  in every run, because the games read the date.

## The new APKs

The build before the change of the default was tried on the phone; the change itself on an emulator: on in TOCA 3, off in TOCA 2, and a player's choice is kept.
Both installed over the old ones and kept the installed disc. The start screen shows all four options without scrolling. TOCA 3 started from a CHD chosen in the file
picker, TOCA 2 from its installed ISO, both with sound and without underruns in the opening films, and both closed cleanly with Back. The new switch is kept between
starts. Races were driven only in the TEST builds. They have the same runtime and renderer, but not the same effect of the picture options: see the correction at the top. TOCA 2 was not started from a CHD in the final APK.

## Not covered

- A race against rivals that stay close for several laps, rain, split screen, replays and the career.
- Other phones, and how two thumbs feel. The owner has a short list to try by hand.
