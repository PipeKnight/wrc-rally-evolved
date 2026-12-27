# TOCA 2 and 3 on Android: release candidates, other phones and one acceptance visit · 26 December 2026

Nothing here is released. The [acceptance list](https://github.com/PipeKnight/toca-race-driver-2/blob/ci/android-arm64/android/README.md#acceptance-before-release)
is open for both games, and neither is published before both pass.

## Candidates

**The present candidates are [those of 27 December, 12:34](#the-candidates-of-27-december-1234), and [this is where they stand](#where-the-acceptance-stands-27-december-1740).** This section describes the packages of the day before.

**Packaged again on 26 December, 16:51, and not final.** The owner chose the icons as the default look of the touch buttons. The owner keeps the present signing keys, one per game. [Acceptance](#the-acceptance-races) remains open, and [new libraries](#vector-programs-taken-from-the-disc) make new candidates.
Against the packages of 15:10 (`da0ae1ce…`, `7a79efca…`) only `classes.dex` differs.

| | TOCA Race Driver 2 | TOCA Race Driver 3 |
|---|---|---|
| Package, version | `org.pipeknight.toca2`, 0.1.0 | `org.pipeknight.toca3`, 0.1.0 |
| Source | library `fe557e0`, app `76238be` | library `31586d2`, app `09f080a` |
| APK | `bdb5723e04a444a9ee02ff4e1c246ca88ecd3178e2c63677004c7063b2f8a97d` | `62fee178be94fc76a1804a46082be115ce9f8d5a31f084af980daf8fedac1e41` |
| `libdriver.so` | `68b5520147917073f170044403c5a287976ca298d411928677db244e80019113` | `fd7d4030c9444ce113cbdce9529a31b4df2fd0f85747d67822f527fbb77745fa` |
| Icon | the official cover from `store-art` | the official cover from `store-art` |

The native library comes from the build server, the package and the signature from the owner's PC. As a control the server also built the sources of 25 December. Its libraries have the size and the
sections of the shipped ones (`4d45ff6b…`, `0c203452…`) but are not byte-identical. Every difference counted lies in the read-only strings and in 2,991 (TOCA 2) and
8,537 (TOCA 3) bytes of code, by name the functions of the runtime and of the graphics library that use such strings. That fits another order of the strings; it was not proved for each byte.

The APKs of 25 December (`19e57c0e…`, `3b03bbef…`) could not be candidates: package `….personal`, version `0.1.0-personal`, and a start screen that says
"Experimental build. Slowdowns and audio gaps are expected". `RELEASE=1` builds the package for players. New against them: the test report, a message
instead of the silent software renderer, and the release texts. The game code, vector programs, renderer and shared sources (`53e6855`) are the same.

**Signing key.** An Android app can only be updated with the key of its first release. The owner decided on 26 December to keep the existing
key of each `.personal` app. Both copies are on the owner's PC; one should lie elsewhere before a release.

**Still interpreted.** Counted by the runtime in the trials of 24 December, with TEST builds:

| Route | VU1 calls | VU0 calls |
|---|---|---|
| TOCA 3, Oschersleben, race minute | 0 | 0 |
| TOCA 3, Clio Cup, 20 minutes | 6,233,568, or 86 per field | 0 of 47.9 million |
| TOCA 2, start among 21 cars, 1,000 fields | 324 | 0 |

The Clio race still held 100 % in the TEST build, on the vector thread's 12.5 ms per field. Translating those programs would save heat; it is not needed for the limits.
Main processor code outside the translated entries is interpreted too and was never counted. The test report counts all three from now on.

## The Snapdragon 8 Elite Gen 5 (Adreno 840)

A friend of the owner ran builds of 24 December or older on such a phone, and they ran very badly. No log exists, so the cause is **not known**.

| Possible cause | What speaks for it | In the report |
|---|---|---|
| **The Vulkan device does not start.** Our builds then went on with the software renderer without a word: 2.9 to 3.2 fields a second on the Xiaomi | With the Adreno 840 driver of 30 July 2026 [device creation fails with `VK_INCOMPLETE`](https://github.com/andrewnakas/gtav-recomp/issues/110) in another recomp; the driver of 3 February worked | driver date, `[gpu] device:` and `no device on Vulkan`; the game stops with a message |
| **The driver loses the device or stalls** in compute work, which is all our drawing | Adreno 830 with wgpu: [device lost in a compute pass](https://github.com/CyberTimon/RapidRAW/issues/2564), [stalls of 10 to 13 seconds](https://github.com/bevyengine/bevy/issues/26691) (there with indirect draws, which we do not use) | `[gpu] error`, longest field, the last exit |
| **Wrong results from the shader compiler** | [Wrong integer results on the Adreno 840](https://github.com/ggml-org/llama.cpp/issues/30654) where the same shader is right on Intel | only the player's eyes: is the picture right? |
| **An old build.** The one of 23 December drew every picture on fewer threads. Both of 24 December have the fault [described below](#rehearsal-26-december): they too draw every picture, whatever the options say | On our own phone it reached 79 % in TOCA 3 with 3,363 sound gaps in a minute | the version |
| **Low clocks or slow cores** for the game thread | Not tested on this chip. On the Xiaomi performance hints gained nothing in TOCA 2 and were not kept | cores and clocks of the three threads, processor time per field |
| Power saving, a game mode of the phone, a lower refresh rate, heat | common | options line, battery, heat, refresh rate |
| Sound buffers | a device with a smaller buffer starts with less than 80 ms | sound line |

Ruled out by reading: **page size** (all load segments are aligned to 16 KiB, and nothing in the Android build maps or protects memory by 4 KiB pages) and
**fixed core numbers** (only the test builds can pin threads).

**How to read two reports**, one normal and one with "Half the pictures" changed:

- No `on Vulkan` line, or a device error: the driver.
- Many pictures left out, low processor time, and half the pictures brings 100 %: the graphics chip or its driver is too slow.
- Processor time of one thread near a whole field (16.7 or 20 ms): the clocks and cores say whether the phone holds it back.
- 100 % and no gaps: it was the old build.

## The acceptance races

**TOCA 2, 26 December:** [The converted 16-lap grid started on Android](#toca-2-the-16-lap-grid). The recording run covered 944 m and does not count towards acceptance.

**TOCA 2, 27 December, new library, cold: passed.** TEST app `e49bba5a…` with the `libdriver.so` of candidate `379e18b4…`, 09:15 to 09:37, 24.6 km, no picture left out in the counted part:

| | Result | Limit |
|---|---|---|
| Speed of the 60,000 counted fields | 99.9999 % | 99.9 to 100.1 % |
| Slowest and fastest minute | 99.994 and 100.005 % | 99 to 101 % |
| Longest field | 29 ms | 100 ms |
| Clock against the guest timer | 0.0001 % | 0.1 % |
| Underruns, lost sound | 0, 0 | 0 |
| Battery | 29.9 to 40.7 °C | 44 °C |
| Vector, drawing and game thread in the last minutes, mean ms per field | 12.3, 10.2, 7.7 | 20 |

The phone lowered its clocks here too, to 1,401 MHz, and the game thread sat on core 7 from minute 9 on (81 to 96 % of the samples). The vector thread was there in at most 65 %, and a field has 20 ms instead of 16.7.
**The warm race is still to be driven:** five minutes after the first one the battery had 38.2 °C, 0.2 above the limit, and the time agreed for the phone was too short for another start.

The same visit, 09:42 to 09:57:

- The new library against the interpreter on the phone: 434,600 sampled calls, 0 differences.
- Candidate `379e18b4…` by touch: start screen, a file that is no disc, the other game's disc, the menus, a race minute without an underrun, quit, start again.
- **Saves, settled the same day** ([below](#leaving-the-app-during-a-save-27-december)). After that restart all three profile slots were empty. The menus had made a profile, and on the PC the game writes it at that moment. The app's report leaves out the runtime's lines about the memory card, so the cause is not known.
  The next visit repeats it. The TEST autopilot now logs every write of the card (field, size, sum, saves in it, duration, result) and what the card holds at the start and at the end.
  - The app was ended normally: Back twice at field 9482, about 5,000 fields after the menu steps that make the profile, then the last flush of the card. It was not installed again in between and no data was cleared.
  - The Android libraries of both games hold the plain card writing of the backend, on the game's thread 50 fields after the last change, not the desktop's `z-card-write` patch: `prepare.py` does not list it.
  - **Cause found the same day, on the server: the test had told the game not to save.** The Android sources with the desktop's main program, an empty card and the same presses: 1 page read, 0 page writes, no card file.
    The game asks whether to format the new card, with NO selected; the test pressed Cross. Later it chose YES at "switch autosave off? The profile will not be saved". The desktop session found the same in the published 1.0.23.
  - With YES at "format it?" and again at "are you sure?" (NO is selected there too) the game formats, saves and says so. The program was then killed with `kill -9` about 1,900 fields after the last write. A cold start showed the profile and loaded it.
    This ran the software renderer on a PC processor. The phone showed the same later that day.
  - A player with a new card who only presses Cross loses the profile in the same way. That is how the original game behaves with an unformatted card.
- **A save could be lost when the app was paused; corrected in both games** (see [below](#leaving-the-app-during-a-save-27-december)). The game thread then waited before the place that writes the card. If the game had saved less than 50 fields earlier and Android ended the paused app, the file never got that save.
  Quitting with Back writes the card. The file on the storage is always a whole card, the old or the new one.

**TOCA 3, 26 December:** [The cold log is incomplete and the warm run had 18 AAudio underruns](interactive/pilot/toca3-audio-2026-12-26.md). Both drives covered 25.835 km. Neither counts as a pass.

**TOCA 3, 27 December, new library, cold: failed.** 87 underruns in one stretch of about eight seconds, 16.5 minutes into the race. See [the heat](#the-heat-27-december). The warm race was not driven.

The owner decided on 26 December 2026 that the autopilot drives all four 20-minute races. They look at both games themselves after that and before any release.

One visit per game, 45 to 60 minutes, between the turns of the GRID project:

| Minutes | What | Which APK |
|---|---|---|
| 0–8 | install, start screen, icon, a file that is no disc, quit and start again | candidate |
| 8–28 | 20 minutes of a race from a cold phone (34 °C or less) | TEST app with the autopilot |
| 28–48 | 20 more at once, warm | TEST app with the autopilot |
| 48–60 | a race minute with real touches, save, restart, update in place, virtual controller in both layouts | candidate |

**The TEST app holds the same `libdriver.so`, byte for byte.** [pilot/build.py](interactive/pilot/build.py) takes it out of the candidate, compares it again in the finished
app and prints the hash. The differences are the package ID, name, icon, version and signature, an automatic start with its own disc, and
[libpilot.so](interactive/pilot/pilot.cpp). That library is loaded first, so two calls of `libdriver.so` pass through it: `set_pad_connected`, where it loads the saved race, and
`latch_pads_now`, where it sets the pad in every field. It can read the race timer. The candidate library handles rendering, sound and pacing. The autopilot proves nothing about touch or controllers.

[report-check.py](interactive/report-check.py) summarizes complete rows. Use the
[race audit](interactive/pilot/README.md) to check a full minute or twenty minutes,
including the guest timer and steering at each field.

### Rehearsal, 26 December

TEST apps around the unchanged libraries of 25 December (`4d45ff6b…`, `0c203452…`), sound on, the player's default settings, freshly installed:

| | Driven by itself | Speed after the start | Sound gaps | Battery |
|---|---|---|---|---|
| TOCA 2, fields 8000–14500 | yes | 50.0 fields/s from field 8500 on | 196, all before field 8500 | not read separately |
| TOCA 3, fields 7100–15100 | 2.7 km | 60.0 fields/s from field 8000 on, short dips near 9750 and 11500 | 792 before field 8000, then 104 | 30.3 to 32.5 °C |

**The start of the TOCA 3 race was too slow, 46 to 55 fields/s up to field 8000, and the cause is found.** The options *Skip pictures to keep speed* and
*Half the pictures* did nothing in the players' apps. `driver.cpp` includes `mobile-fast.hpp` inside its unnamed namespace, and `frame_drop.hpp` came in there for the first
time. So the app set a private copy of the variables, and the renderer went on with its own, which say "draw everything". The TEST apps include `bench.hpp` at the top, which
happens to put that header in the right place. That is why no measurement showed it. All three apps are affected: TOCA 2, TOCA 3 and WRC: Rally Evolved, every build until now.

How it was narrowed down, fields 7100–8800, the same autopilot and state each time:

| Library | Setting | Sound gaps up to field 8000 |
|---|---|---|
| 25 December, the player's | as it is, 10 starts; also with the checkbox off, and 30 s after the start | 780 to 809 |
| 24 December, TEST | skip on, 3 starts | 0 |
| 25 December, the player's | skip set from outside, in the variables that the renderer reads | 0, two starts |
| TOCA 2, 25 December, the player's, fields 7990–9500 | as it is | 210 |
| the same | skip set from outside | 0 |

The variables, read in the running app: limit 0, nothing left out, although both boxes were ticked. Corrected by including the header at the top of each `driver.cpp`.
`verify.py` now refuses a library that does not export `frame_drop::configure`.

**The corrected libraries, 15:18 to 15:24.** The autopilot around the unchanged `libdriver.so` of each build, default settings, a fresh installation, one run each:

| | Library | Speed | Sound gaps | Left out | Battery |
|---|---|---|---|---|---|
| TOCA 3, fields 7100–9700 | `fd7d4030…`, candidate | 60.0 fields/s | 0 | 1,200 of 2,399 (half the pictures is its default) | 30.4 °C |
| TOCA 2, fields 7990–9850 | `68b55201…`, candidate | 50.0 | 0 | 95 of 1,799 | not noted |
| WRC, fields 25200–28300 | `3331e3dd…`, the player's before the correction | **36.0** (72 %) | 3,567 | 0 | 31.2 to 32.0 °C |
| the same | `b4d0af5a…`, corrected | 50.0 | 0 | 985 of 3,049 (32 %) | 32.3 to 33.0 °C |

The WRC runs start from a saved state in which the car stands near the start of the stage. They compare the two libraries, and say nothing about a whole stage.

A virtual controller (Android's `hid` command) works with the app's own code in both layouts: a quarter, half and full pressure, release, both pedals together, and
buttons at the same time, 20 of 20 steps.

**The owner's three apps carry the correction since 26 December, 16:29.** With the owner's yes `org.pipeknight.toca2.personal`, `toca3.personal` and `wrc.personal` were updated in place:
`4e8e336a…`, `967e80a3…` and `a56b7ef8…`. The installed files have these hashes, and first install time, user id and signature stayed the same. The stored permissions for the three disc images,
given on 25 December, are still there. adb cannot read the saves in the apps' private folders, and none of the apps was started, so the first start and the saves are for the owner to see.
These three were built before the choice of the icons, so they start with the outlines until the player selects *icons* once.

### Vector programs taken from the disc

The Clio race of TOCA 3 runs eight vector programs without a translation, up to 120,000 calls in ten seconds. They were recorded on the phone (`record 1` in the plan of the TEST app).
That is time the vector thread does not have on a warm phone; whether it explains the 18 underruns is not shown yet.

All vector code of both games lies in the boot program, 15 modules each. Listing every place where a program can start (the head of a module, the target of a branch, the place after
an end or an unconditional jump) gives 761 in TOCA 3 and 637 in TOCA 2, whatever the car, the track or the weather. Of the 77 programs recorded so far all but four are among them; three
of those are translated already, and `3AEB87CCF81C9054` at `2888` cannot be. The new libraries keep the checked translations and add the missing ones. Before any race the translated
programs are compared with the interpreter on the phone (`check 1`). The list comes from [`vector_starts.py`](interactive/vector_starts.py).

| 26 December, 19:31 to 19:41 | Before | New |
|---|---|---|
| TOCA 3, `libdriver.so` | `fd7d4030…`, 51.0 MB | `efae50d3…`, 72.3 MB |
| TOCA 3, candidate, not final | `62fee178…`, 51.1 MB | `35785a94…`, 72.4 MB |
| TOCA 2, `libdriver.so` | `68b55201…`, 47.6 MB | `a479e414…`, 64.5 MB |
| TOCA 2, candidate, not final | `bdb5723e…`, 47.7 MB | `379e18b4…`, 64.6 MB |
| Clio race, 100 seconds, interpreted VU1 calls in ten seconds | 6,420 to 123,355 | 0 to 3 |
| the same, vector thread, ms per field after the first ten seconds | 11.4 to 13.1 at 37.0 to 37.1 °C | 11.9 to 13.2 at 37.9 °C |

- **The programs calculate right in the Clio race:** 705,900 sampled calls on the phone, 0 differences from the interpreter. This covers the programs that this stretch uses, not all that were added.
- **They do not make the thread's milliseconds shorter.** The phone ran both at 100 % and picks its clock by the load, so these single runs at different temperatures do not show what is gained or
  lost. The warm race decides.
- The checked translations are byte for byte the same objects as before, and the added ones stand behind them in the archive. Only `libdriver.so` differs between the old and the new packages; the signing
  certificates are the same.
- With the new library the race start by touch had no underrun in 135 seconds. Its longest field after the boot took 62 ms, at the change from the menus to the race.
- A race chosen in the menus still interprets up to 800 calls in ten seconds with either library. They cost nothing measurable, and which program it is has not been looked at.
- TOCA 2's new library has not run on a phone yet.

**Every added program from random states, 27 December, on the build server.** [`test_vector_programs.cpp`](interactive/test_vector_programs.cpp) starts each one from 200 random states and compares registers, memory
and what goes to the graphics unit with the interpreter:

| | Programs that differ | Equal states | Never compared |
|---|---|---|---|
| TOCA 3, 769 starts | 0 | 96,547 | up to 176 |
| TOCA 2, 637 starts | 0 | 80,847 | up to 105 |

- "Never compared": from random data the program does not end, or it jumps to a place without a translation. Nothing is proved for these.
- The test runs the generated C++ on a PC processor, so it does not cover the compiler for ARM. The check on the phone does.
- A first run reported 285 and 244 programs. It counted two known differences: the interpreter skips the flags when no program in the memory reads them, and for MAX and MINI it puts -0 below +0, where all translations,
  old and new, take the zeros as equal and keep the first operand. The console's rule for that is not known. The test now ignores such flags and gives the interpreter the translations' rule.

### Leaving the app during a save, 27 December

The runtime writes the card file 50 fields after the game's last change of the card. An app paused before that lost the save. A first correction (APKs `ae19f30b…` and `eaec0974…`, **withdrawn**) wrote the card at once;
the desktop session pointed out that this can put half a save over the last whole card. The rule now, in both games ([`save_first.hpp`](https://github.com/PipeKnight/toca-race-driver-2/blob/ci/android-arm64/android/save_first.hpp)):
when the app is paused, closed or loses its audio device, the game goes on unseen, silent and without input until the card is written, for at most 400 fields, and stops then. If the save has not ended by then, the card file stays as it is and the report says so.

Tried on the server with TOCA 2: a card with a profile, a second profile being saved, the app left at fields 3616, 3618, 3620 and 3622 of a save that changes the card up to field 3623:

| | Card file |
|---|---|
| Nothing done, killed | as before the save |
| Written at once (withdrawn), killed | **neither the old card nor the new one**; after a cold start the old profile loaded in the three points tried, the new one was missing |
| The rule, then killed | the whole new save, both profiles after a cold start |
| The rule, but killed two fields later | as before the save |
| Closed with Back | the whole new save |
| Limit reached (two fields in the test) | as before the save; when closing, the unfinished card lies beside it |
| Back in the app after ten fields | the whole new save; the five pictures compared are the same as without leaving |

**On the phone, TOCA 2, 12:37 to 12:46**, TEST app `c2201cea…` with the `libdriver.so` of candidate `609e5bf9…`, an empty card each time, both format questions answered with YES:

- **Saved, ended, started again:** the card was written at fields 4300 (formatted) and 4475 (with the save), 49 ms each, as on the server. After the start the profile was there and loaded.
- **Home within a second of the save:** Home was sent for field 4450. The game went on behind the launcher, wrote the card at field 4475 and paused its sound 4 ms later. `am kill`, which ends only apps in the background, then ended it. After the start the profile was there and loaded.
- A first attempt at 11:54 saved nothing: the tapes pressed Cross without its pressure, so the menus never moved. It says nothing about the game.

Not covered: the real limit of 400 fields, whether the unseen moment is really silent (nobody listened) and released input. TOCA 3 was tried [the same afternoon](#both-candidates-by-touch-27-december-1617-to-1646), with one gap on a new card.

### The candidates of 27 December, 12:34

| | TOCA Race Driver 2 | TOCA Race Driver 3 |
|---|---|---|
| Source | `f286204` | `1fbdbfc`, with [`vector-thread.patch`](interactive/vector-thread.patch) |
| APK | `609e5bf9438a625f5462db962a7bea4bb433fe5c59141743dde58fabbc6fe024` | `febbc2ce410b628ea50c9d26dfe15935abac0414e71936d3d5e32dac9fc8f072` |
| `libdriver.so` | `d1734f30afad28843e0e7fb081040a39abaec70716e8502f7fd4a80a6b085961` | `d50cd193750739d1141772a2992ed3f7de65a4a44df0115c6806f7ed279a505d` |
| TEST app for the races | `c2201cea…` | `747f511f…` |

Only `libdriver.so` differs from the packages before; the signing certificates are the same.

**What this morning's cold race of TOCA 2 still says.** It ran with `a479e414…`. [`lib-diff.py`](interactive/lib-diff.py) compares the 13.6 million instructions of both libraries by exported function, leaving out addresses that moved:

- Different are the app's own session code (start, field loop, sound, end) and the two small functions of the card rule. In a race this means one more question per field, whether the player has left, and one per sound packet.
- 64 loads at the start of a memory page go through a copy in one library and not in the other. The linker does that against a fault of the Cortex-A53, and it depends on the addresses.
- All other code is the same: the game, the vector programs, the renderer. The read-only data has new texts in it, so the bytes behind them moved; they were not compared one by one.

**So for the race:** speed, heat and sound of the cold race were measured on the same game, vector and drawing code as in the candidate. It is not a race of the candidate itself. The warm race is driven with the final library and covers the changed session code for 20 minutes as well.

The same holds for TOCA 3 between today's ride (`b383bc74…`) and its candidate.

### TOCA 3's two 20-minute races, 27 December: passed

Clio race from a cold start of the game, 20 cars, the autopilot at the wheel. How the phone lay and the room's temperature were not recorded. **Both were driven by the TEST app `747f511f…`, whose `libdriver.so` is byte for byte the candidate's (`d50cd193…`).** 72,000 counted fields each (7,700 to 79,700), the same input in both:

| | Cold, 14:59 to 15:20 | Warm, 15:27 to 15:48 | Limit |
|---|---|---|---|
| Battery at the start / end | 33.9 / 41.5 °C | 37.9 / 42.0 °C | start 34 / 38, stop at 44 |
| Speed | 99.999 % | 100.000 % | 99.9 to 100.1 % |
| Slowest / fastest minute | 99.988 / 100.010 % | 99.991 / 100.009 % | 99 to 101 % |
| Sound gaps, lost sound pieces | 0, 0 | 0, 0 | 0 |
| Longest field in the test report | 36 ms | 27 ms | 100 ms |
| Longest step of the counted clock | 44 ms | 30 ms | 100 ms |
| Clock against the guest timer | 0.0008 % | 0.0003 % | 0.1 % |
| Distance | 25,488 m | 25,488 m | |

**What is left of the 16.7 ms a field has**, processor time per field in means over 250 fields:

| | Vector thread | Game thread |
|---|---|---|
| Last three minutes of the warm race, mean | 12.1 ms, 27 % left | 10.4 ms, 38 % left |
| Heaviest 250 fields of either race (71,500 to 71,750) | 14.9 ms, **11 % left** | 13.3 ms, 20 % left |

The phone was at its lowest clock step of that day by then, 1,401 MHz for cores 3 to 6 and 1,363 for core 7, and Android's thermal status stayed 0. The morning's race broke at the same step with 16.9 ms and the library before.
No race of the day showed a lower step, so what happens there is not known. **"Half the pictures" is on, as in the app's default; with all pictures these races were not driven.**

### TOCA 2's warm 20-minute race, 27 December: passed

DTM race, 21 cars, 15:56 to 16:17, **driven by the TEST app `c2201cea…`, whose `libdriver.so` is byte for byte the candidate's (`d1734f30…`)**. 60,000 counted fields (8,700 to 68,700), all pictures drawn but 75 of 62,249 (counted from the start of the app):

| | Warm race | Limit |
|---|---|---|
| Battery at the start / end | 37.9 / 42.2 °C | start 38, stop at 44 |
| Speed; slowest / fastest minute | 100.000 %; 99.995 / 100.003 % | 99.9 to 100.1 %; 99 to 101 % |
| Sound gaps, lost sound pieces | 0, 0 | 0 |
| Longest field in the test report; longest step of the counted clock | 27 ms; 38 ms | 100 ms |
| Clock against the guest timer | 0.00005 % | 0.1 % |

**What is left of the 20 ms a field has**, processor time per field in means over 250 fields:

| | Vector thread | Game thread |
|---|---|---|
| Last three minutes, mean | 13.3 ms, 34 % left | 8.0 ms, 60 % left |
| Heaviest 250 fields | 17.9 ms, **11 % left** (37,500 to 37,750) | 10.2 ms, 49 % left |

### TOCA 2's cold 20-minute race with the final library, 27 December: passed

The same race, fields and TEST app `c2201cea…` (library `d1734f30…`), 17:15 to 17:36. Nobody had touched the phone for 28 minutes. The [cold race of the morning](#the-acceptance-races) used [the library before](#the-candidates-of-27-december-1234); this one replaces it.

| | Cold race | Limit |
|---|---|---|
| Battery at the start / end | 31.7 / 41.5 °C | start 34, stop at 44 |
| Speed; slowest / fastest minute | 100.000 %; 99.990 / 100.011 % | 99.9 to 100.1 %; 99 to 101 % |
| Sound gaps, lost sound pieces | 0, 0 | 0 |
| Longest field in the test report; longest step of the counted clock | 22 ms; 33 ms | 100 ms |
| Clock against the guest timer | 0.0001 % | 0.1 % |
| Vector thread, last three minutes / heaviest 250 fields | 13.1 ms, 35 % left / 17.7 ms, 11 % left (60,750 to 61,000) | 20 ms |
| Game thread, last three minutes / heaviest 250 fields | 7.9 ms, 60 % left / 9.4 ms, 53 % left | 20 ms |

### Both candidates by touch, 27 December, 16:17 to 16:46

The packages themselves, `609e5bf9…` and `febbc2ce…`, freshly installed, one finger at a time through `adb`. The former version is 0.0.9 with the libraries of 26 December (`3e368b4e…`, `757416e7…`) and the same signature.

| | TOCA Race Driver 2 | TOCA Race Driver 3 |
|---|---|---|
| A file that is no disc | in the morning, candidate `379e18b4…`: refused with a message | "Cannot read the PS2 boot program." |
| The other game's disc | the same | "Choose the SLUS_211.82 disc with the RDH archives." |
| New card | asks twice before formatting, NO selected both times | the same |
| Save, quit, start again | with the TEST app at noon, same library | the profile is there, "Load Successful" |
| Race by touch | a minute in the morning, candidate `379e18b4…`, no underrun | fields 5,500 to 9,500, 20 cars: 100 %, no underrun |
| Home for eight seconds | at a menu message: sound and game stop and go on, no underrun | in the race: the same |
| 0.0.9 with a profile, then the candidate over it | the profile is listed and loads; the chosen disc is remembered | the same |

**Home half a second after the button that saves, then the app ended in the background (`am kill`)**, TOCA 3:

- On a formatted card: the game finished the save behind the launcher. After the start the profile was there and loaded.
- **On a new card the profile was missing, twice in two tries.** The card was whole and formatted, and the next start saved without asking again. The game formats first and saves later, and in between it leaves the card alone for longer than the 50 fields after
  which the runtime writes the file. So the app saw a finished card and stopped. A player loses a profile that is seconds old, and only if Android ends the app before they come back. See [the correction](#a-card-that-is-formatted-from-the-start-tried-not-built).

Seen on the way:

- The first save costs TOCA 3 one to three underruns, in the menu. The races had none.
- TOCA 3 shows the time of a save in UTC, two hours behind the phone.
- In TOCA 2's 0.0.9 three short presses on *Choose ISO or CHD* did nothing; a later one worked. The candidate answered 4 of 4, also as the first press after the installation. The cause is not known.
- TOCA 3: a direction button held for 300 ms moves the YES/NO selection twice, back to where it was; 110 ms moves it once. Whether a console does the same was not compared.
- The disc image of TOCA 2 on the test phone shows Russian menus. Its boot program is the reference one, because the app refuses any other by its SHA-256. An image with English menus has not been tried on the phone.

### A card that is formatted from the start: tried, then built

The app puts an empty, already formatted card in place when there is none yet, before the game starts. The backend's own `scripts/mcformat.py` (MIT) makes it, 8.8 KB when packed. The game then has nothing to format, asks neither question, and every save is a single step.
Only the Java part and one small file in the package changed; `libdriver.so` is the same, byte for byte. A card that is there already is not touched.

Tried on the server with TOCA 2, the Android sources, the software renderer and `save_first.hpp`; "left" means the app is left and then killed. After a cold start:

| Card | | Profile |
|---|---|---|
| Blank, both questions YES, left at field 4230 during the formatting | file written at 4300, stopped at 4301 | **missing**, as on the phone with TOCA 3 |
| Formatted from the start, saved and ended | written at 3829, no question asked | there, loads |
| Formatted from the start, left 50 fields before the save is written | written at 3829, stopped at 3830 | there, loads |

TOCA 3's European disc did not get far enough on the server: this runner, built for TOCA 2, repeats an unknown system call (0x83) from the start. The phone answered the question instead.

### The candidates of 27 December, 17:55, version 1.1.0

| | TOCA Race Driver 2 | TOCA Race Driver 3 |
|---|---|---|
| APK, SHA-256 | `1373bc702d88589ba36c931e733157b08bf94eedeabc42449c37bcfb47be553f` | `0fa5d042fb005fb139693911670c0d57d7a835d5790738323831b7d9edb3c229` |
| `libdriver.so`, the one of the races | `d1734f30afad28843e0e7fb081040a39abaec70716e8502f7fd4a80a6b085961` | `d50cd193750739d1141772a2992ed3f7de65a4a44df0115c6806f7ed279a505d` |
| versionCode | 10100, before 1 | 10100, before 1 |

The library was compared byte for byte with the former candidate and with the TEST app that drove the races. The signing certificates are the same. Only `AndroidManifest.xml`, `classes.dex` and the new `assets/card.bin` differ. Every packaging run tests on the PC that a card with a save, a blank one, a damaged one and an empty file stay as they are.

By touch on the Xiaomi 13 Ultra, 18:24 to 18:41, 33.8 to 34.6 °C. Pictures of every step are kept locally.

| | TOCA Race Driver 2 | TOCA Race Driver 3 |
|---|---|---|
| New installation | no question about formatting | no question about formatting |
| Home about half a second after the button that saves, `am kill`, start again | **profile missing**: the app stopped at field 3721, before the game wrote anything | profile there, loads |
| The same, Home one second later | stopped at field 3860, profile there, loads | not needed |
| Former candidate 0.1.0 with a profile, 1.1.0 over it | profile there, loads | profile there, loads |

**What TOCA 2 does in between.** After the button it first says that it is checking the memory card, then that it is saving. On the server the app was left 5 to 120 fields after the button: up to 70 fields (1.4 s) nothing had been written and the card stayed empty; from 90 fields (1.8 s) on the save was finished first and was whole. Pictures of the same run: "checking" from field 15 to 50, no message at 70, "saving" at 90.
So the formatted card closes the gap between the formatting and the save, but a player who leaves during the check has no save yet. The game is only paused then: whoever comes back before Android closes the app finds it going on with the save. Ending the app in that moment loses the new profile, and nothing else.
Closing this gap too would need a change in the library, and the races would have to be driven again.

**Seen on the side.**
- After a new installation the first scripted tap on **Choose ISO or CHD** did nothing in three of five cases; the second worked each time. See [below](#the-lost-first-tap-not-the-app).
- While TOCA 2 finished its save in the background, the sound had 138 underruns. That lasts at most a second or two after leaving.

### The lost first tap: not the app

Android's event log of the visit, read once at 19:20, names the windows that receive a touch; it writes a line when they change. In all five new installations the app's window got its first touch when the picker opened:

| | App started | First touch at the app's window | Picker requested |
|---|---|---|---|
| TOCA 3, first tap lost | 18:25:09.76 | 18:25:21.10, the second tap | 0.12 s later |
| TOCA 3, first tap lost | 18:27:29.31 | 18:27:41.70, the second tap | 0.12 s later |
| TOCA 2, first tap lost | 18:30:07.49 | 18:30:22.54, the second tap | 0.14 s later |
| TOCA 2 | 18:34:00.99 | 18:34:06.72, the first tap | 0.13 s later |
| TOCA 2 | 18:38:00.91 | 18:38:06.66, the first tap | 0.12 s later |

So the lost taps never reached the app, and every first touch that did opened the picker. Between the start and the touch the log has no restart of the screen and no change of focus. The Java code has no view over the button, no dialog and no permission question there. In the case with pictures the screen had stood complete for about three seconds before the tap, so the tap was not too early.
**The cause, found at 20:58 on the next lost tap:** Android refused the script's touch. For the whole gesture its input system logged `Input event injection from pid … failed`, and the app's window had no other window over it. The refusal concerns touches that `adb shell input` makes; a finger does not take that way. Why Android refuses some of them is not known. It is not tied to a new installation: in the visit below three of five taps on *Play* were lost too. A finger has not been tried on a new installation.

### The owner's phone: version 1.1.0 for the look, 20:55 to 20:59

The owner looks at packages of their own, `org.pipeknight.toca2.personal` and `org.pipeknight.toca3.personal`, so that one app per game stays on the phone and the saves with it. They were updated in place (`install -r`).

| | TOCA Race Driver 2 | TOCA Race Driver 3 |
|---|---|---|
| Package before | 0.1.0-personal, versionCode 1, of 26 December | the same |
| APK now, 1.1.0-personal, versionCode 10100 | `f5fa8af0c49f7566c36028a39abe5a0851773a35f349f2714ad4d5baf2f63459` | `3ced472713e0b4afe293fc0e367442255b58aa84f97cf2c788a3381bdb227f04` |
| First installation date, app id, signature | unchanged | unchanged |
| Chosen disc | remembered | remembered |
| Options | the same, but the buttons show icons instead of outlines | the same, but the buttons show icons instead of outlines |
| One start | first pictures, 1,114 fields, closed with Back | first pictures, 1,132 fields, closed with Back |

The change of the buttons is the new default of 26 December; a choice made by hand would have stayed. The memory cards cannot be read from outside, so the profiles themselves were not checked. 0.0.9 was not on the phone; going straight from 0.0.9 to 1.1.0 is untested.

**What differs from the packages for players:** the package name, `-personal` in the version name, and the text on the start screen. The owner's says "SLES_526.38 · 1.02 · Offline EE + VU · Ordered Vulkan" (with TOCA 3's own number) and "Experimental build. Slowdowns and audio gaps are expected."; the players' says "Version 1.1.0 · needs your own disc …, version 1.02, as an ISO or CHD". `libdriver.so`, the empty card, the controls and the defaults are the same.

### Where the acceptance stands, 28 December, 01:00

| | TOCA Race Driver 2 | TOCA Race Driver 3 |
|---|---|---|
| Cold race | passed (17:15 to 17:36) | passed |
| Warm race | passed | passed |
| Entry point, wrong disc, restart, save, pause, update | passed, parts of it with the packages named above; leaving during the card check loses a new profile | passed |
| The owner's look, version 1.1.0 | "Both are fine", 28 December | the same |
| Both controller layouts | 20 of 20 steps with a virtual controller on 26 December; no real controller | the same |
| Other phones, other Android versions | none | none |

### TOCA 3's vector thread, faster

[`vector-thread.patch`](interactive/vector-thread.patch) takes three costs off it. On a PC six random runs of masked PATH3 traffic give the same messages with the old and the new code ([test](interactive/test_path3_held.cpp)), and 27,135 UNPACKs follow the
lane-by-lane rules in the new form without SSE4.1.

On the phone, 27 December, 11:59 to 12:09, TEST app `eddecf6a…`, the first ten minutes of the Clio race with all of the game's threads kept off core 7, against the same fields of the morning's race with the library before:

| Minutes | Highest clock of cores 3 to 6 | Vector thread before | now | Drawing thread before | now |
|---|---|---|---|---|---|
| 2 to 5 | 2,592 MHz | 8.9 to 10.0 ms | 7.6 to 8.4 | 5.9 to 6.5 | 5.9 to 6.5 |
| 7 to 10 | 1,920 MHz | 11.0 to 12.4 | 9.3 to 10.7 | 6.6 to 7.7, mostly on core 7 | 7.0 to 8.0 |

About 15 % less. The vector thread ran on cores 3 to 6 in both, for 84 % or more of the samples in the morning. The ride had no sound gap, 100.00 % from the second minute on, 32.3 to 38.4 °C.
The game thread needs 9 to 12 ms there instead of 8 to 9 on core 7. 
**With and without core 7.** The second ride, 12:46 to 12:56, same TEST app and fields, cores as the system chooses them: no sound gap, 100.00 % from the second minute on, 33.9 to 39.5 °C. It started 1.6 °C warmer, so the rides are compared at the same battery temperature:

| Battery | Off core 7: game / vector | Free choice: game / vector | Slowest thread, mean: off core 7 / free |
|---|---|---|---|
| 36 °C | 10.5 / 9.1 ms | 8.9 / 9.4 ms | 10.5 / 9.6 ms |
| 37 °C | 11.1 / 9.9 | 8.8 / 10.0 | 11.1 / 10.0 |
| 38 °C | 11.0 / 9.6 | 8.9 / 10.4 | 11.0 / 10.4 |
| 39 °C | not reached | 9.2 / 10.8 | – / 10.8 |

Keeping the threads off core 7 gives the vector thread a little and takes more from the game thread, of the 16.7 ms a field has. **The library stays as it is.** One ride each way, 7 to 14 samples per line; whether avoiding core 7 heats the phone more slowly cannot be told from two different starts.

The highest reading of either thread in the second ride was 12.4 ms. That is ten minutes; the 20-minute races are still to be driven, and the morning's failure came in minute 17.

### The heat, 27 December

Clio race, 20 minutes from 30.8 °C, TEST app `7f902e98…` with the `libdriver.so` of candidate `35785a94…`, 07:45 to 08:06:

| | Result | Limit |
|---|---|---|
| Speed of the 72,000 counted fields | 99.97 % | 99.9 to 100.1 % |
| Slowest minute (fields 65,300 to 68,900) | 99.3 % | 99 to 101 % |
| Longest field after the start | 34 ms | 100 ms |
| Clock against the guest timer | 0.035 % | 0.1 % |
| Underruns | **87**, all in fields 66,000 to 66,500 | 0 |
| Battery at the end | 41.1 °C | 44 °C |

It is no standstill like scrcpy's. The game itself ran slower than the console: for 250 fields the vector thread needed 16.9 ms per field of the 16.7 there are. The phone lowers its clocks with heat, and Android's
thermal status stayed 0 meanwhile:

| Fields from | Highest clock seen, cores 3 to 6 | Core 7 | Vector thread | Game thread |
|---|---|---|---|---|
| 12,250 | 2,592 MHz | 2,227 MHz | 9.1 ms | 8.0 ms |
| 32,250 | 1,920 | 1,843 | 12.3 | 8.8 |
| 57,250 | 1,651 | 1,593 | 12.7 | 9.4 |
| 67,250 | 1,401 | 1,363 | 13.5 | 10.4 |

**The phone lost its clocks earlier than the day before.** In the cold race of 26 December with the old library cores 3 to 6 kept 2,592 MHz up to about field 62,000, core 7 idled at 864 MHz for most of the time, and
the logged part had no underrun. Why the game thread went to core 7 this time is **not known**.

**The new library is not slower.** Both drives and the warm one of 26 December run the same fields, so they can be compared at the same clock limit of cores 3 to 6, vector thread, ms per field:

| Limit | Old library, mean / longest 250 fields | New library | Budget |
|---|---|---|---|
| 1,920 MHz | 12.4 / 14.3 | 11.7 / 14.5 | 16.7 |
| 1,651 | 13.0 / 15.6 | 12.6 / 14.9 | 16.7 |
| 1,401 | 13.8 / 16.3 | 13.7 / **16.9** | 16.7 |

Only the last step breaks the race. Around field 66,500 the thread needed 12.8 ms at 1,920 MHz and 16.9 at 1,401.

**Core 7 gets crowded.** The report notes once a second where each thread runs:

| Minute | Game thread on core 7 | Vector thread on core 7 | Both together, ms per field | Underruns |
|---|---|---|---|---|
| 1 to 6 | 50 to 76 % | 3 to 16 % | 17 to 18 | 0 |
| 13 to 16 | 80 to 85 % | 20 to 43 % | 21 to 23 | 0 |
| 17 | 81 % | 83 % | 25 | 87 |
| 18 to 21 | 81 to 91 % | 95 to 98 % | 23 to 25 | 0 |

One core has 16.7 ms per field, so the two get in each other's way and the system has to move them. That this caused the underruns is likely, not proved. Next: ten minutes each from 34 °C with the same library, once as it is and once with
the game's threads off core 7 (`cores 0x7f` in the plan of the TEST app). [`cool_cores.hpp`](interactive/cool_cores.hpp) holds that as a setting for the app, off by default and not in any candidate. It judges the cores by
Linux's `cpu_capacity`; its [test](interactive/test_cool_cores.cpp) covers the choice, not the phone.

### Where the vector thread spends its time

TOCA 3, Clio race, 4,500 fields, 27 December, 13:01, from 37.8 °C, 10,516 samples, library `b383bc74…`. The names come from its exported functions, so the places in between are grouped by address:

| Part | Share |
|---|---|
| Vector programs, three of them alone 36.1 % | 56 % |
| Reading the VIF stream and unpacking | 20 % |
| Outside the library, mostly copying in the C library | 10 % |
| EFU, interpreted steps and other helpers | 6 % |
| Rest of the library, mostly passing work to the renderer | 8 % |

There is no profile of TOCA 3 from before the three changes, so this shows what is left, not what they saved.

TOCA 2, DTM race, 4,000 fields, 27 December, 09:48, the thread's own processor time sampled on the phone (`profile 4000`, 8,522 samples). The names come from a second link of the same objects; all 7,131 exported functions
of the candidate lie at the same addresses.

| Part | Share |
|---|---|
| Vector programs, four of them alone 43.8 % | 51 % |
| Reading the VIF stream and unpacking | 24 % |
| of these, the general loop for masked UNPACKs | 6.5 % |
| Copying in `gif::release` and `Ring::post` | 12 % |
| Emulated thread-local storage: Android has the real one from API 29 on, the app starts at 28 | about 5 % |

The profile of 22 December had suggested 1.2 % for the masked loop, in another build and for the emulation thread. For this library that is wrong.

### The TOCA 3 candidate by touch, 18:04 to 18:09

Start screen, a file that is no disc, the other game's disc, the menus and a race work with real touches. That session had 94 underruns, 91 of them in one pause of about 240 ms
between fields 5250 and 5500, where the race starts. Restart, saves and the update are not checked.

**The pause was probably scrcpy's, not the game's.** At 18:41 the TEST app with the same `libdriver.so` went the same way by touch and named the busy threads of every field over 30 ms (`slow 30`
in the plan). The race started at 100 % without an underrun. Field 7327 then took 156 ms (8 underruns) with 10 ms of work in each of the game's threads. In that moment scrcpy closed on the PC and switched
the phone's screen power on, for which SurfaceFlinger needed 241 ms (`Finished setting power mode On(2)`), and the game waited for the screen. The phone's log of the first session is gone, so for that one
only the length of the pause fits. Counted races run without scrcpy, or with it untouched from start to end.

### TOCA 2: the 16-lap grid

The [16-lap DTM checkpoint](stage-6-2026-12-22.md) uses the pilot's state format 12.
The translated RD2 build at `fe557e0` uses backend `157e1781` with
[`vector-2.patch`](interactive/vector-2.patch) and accepts at most version 11.
The [host test](interactive/pilot/test_dtm_grid.cpp) reproduced `state file from another version`
with the original. The [converter](interactive/pilot/dtm_grid_v11.py) accepts just that checkpoint.
It checks that no VU0 wait or early envelope is active and that sound RAM reproduces all 96
buffered block flags. It removes those extra fields from a new copy. Leave TOCA 3's state alone.

On 26 December the same Linux loader accepted the copy at field 8000. Position
`(-462.754, -281.680)` and heading `(-0.431, 0.903)` matched the earlier grid.
The [GS/GIF bytes](gs_snapshot.py) were identical. The copy has SHA-256
`e2e6a02bca1840f0ea5d13b8aad4161b860daf55cbcd40f84d209249db5d51e4`.

Reproduce in a private workspace with the translated RD2 runtime sources and a host
`libps2runtime.a` built with the vector patch. Keep both states out of Git.

```sh
python3 -B "$pilot/dtm_grid_v11.py" dtm16-8000.state dtm16-grid-v11.state
clang++-18 -std=c++20 -O2 -I"$runtime/include" "$pilot/test_dtm_grid.cpp" \
    "$build/libps2runtime.a" -lpthread -ldl -o check-grid
./check-grid dtm16-8000.state dtm16-grid-v11.state
```

For the [autopilot](interactive/pilot/pilot.cpp), use that copy, neutral input until field
8470, the 314-point DTM road with its original speed limits, `player 0x005B2CE0`,
`rate 50` and `drive 8470`. The intended window is `[8700,68700)`. Keep the app
running after field 68700 for the report copy as described in the race audit.

**Android restore check, 18:13, Xiaomi 13 Ultra, Android 16.** The TEST app restored
field 8000, booted `SLES_526.38` with Vulkan and sound, and stopped at the requested
field 10950 after 944 m. Both captures show lap 1/16 at position 21/21. The race
clock advanced from 00:17.26 to 00:40.39 and the speedometer read 86 and 79 km/h.
All 11 logged audio samples (fields 8250–10750) matched 960 frames per field
with zero missed writes and zero xruns. Those 2,500 fields took 50.002 s.

The readable report covers five complete ten-second rows. The first includes a
220 ms field at startup (96.75% speed); the next four show 100.00–100.01%,
20 ms worst field and 37.0 °C. This was a short VU1 recording run (`record 1`),
with only 45 seconds after field 8700. It proves neither a qualifying minute
nor clock drift or audible continuity. Keep the captures and traces private.

| Local evidence | SHA-256 |
|---|---|
| TEST APK, same `libdriver.so` as the candidate | `7925614db08b763d4c9d213d2bb7e7ae4c46f56b5088f1230b70fca393fbba3b` |
| Stream from launch | `3a4f356c5ca09a9828fc613e3d8c8f05ebf48df18841842aa57d927d0466ac67` |
| Test report | `ca6b04f66910ba67b5d3706a54cc0256076c2c27517a0740d5feba0e585af922` |
