# TOCA on Android: every disc edition in one APK

28 December 2026. A study for a version after 1.1.0. Nothing was built and no phone was used. The published 1.1.0 APKs stay as they are.

**Result:** the European and the American TOCA Race Driver 3 discs hold the same boot program, byte for byte. The published library already contains all the translated code that the
European disc needs. TOCA Race Driver 2 has at least two different programs, and the American one needs a second translation.

## Editions

The Windows, Linux and macOS versions translate the player's own disc on the player's computer. They accept every serial in the table. An APK can only run the programs that were translated into it.

"Program" is the CRC that PCSX2 uses. "Ours" was calculated from our image. "List" comes from the public [mastercode files](https://github.com/PS2-Widescreen/Bare-Mastercodes-bin/tree/main/MASTERCODES).
Those files name the CRC of each boot program. They are not our own measurement.

| Game | Serial | Edition | Program | Source | Image here |
|---|---|---|---|---|---|
| 2 | `SLES-52638` 1.02 | DTM Race Driver 2, Europe, 50 Hz | `EE5EF293` | ours | PC and server; **in the APK 1.1.0** |
| 2 | `SLES-52637` | TOCA Race Driver 2, Europe, 50 Hz | `EE5EF293` | list | no |
| 2 | `SLES-52639` | V8 Supercars 2, Australia, 50 Hz | unknown | | no |
| 2 | `SLUS-21039` | USA, 60 Hz | `22C36E63` | list | no |
| 2 | `SLPM-66498` | Japan, 60 Hz | unknown | | no |
| 3 | `SLUS-21182` 1.02 | USA, 60 Hz | `EE0618ED` | ours | PC; **in the APK 1.1.0** |
| 3 | `SLES-53087` 1.01 | TOCA Race Driver 3, Europe, 50 Hz | `EE0618ED` | ours | PC and server |
| 3 | `SLES-53088` | DTM Race Driver 3, Europe, 50 Hz | `EE0618ED` | list | no |
| 3 | `SLES-53089` | V8 Supercars Australia 3, 50 Hz | unknown | | no |
| 3 | `SLPM-66881`, `SLPM-55046` | Japan, 60 Hz | unknown | | no |

- `SLES_530.87` and `SLUS_211.82` both have SHA-256 `350ec460…`. The third TOCA 3 image on the PC is another copy of `SLES-53087` with the same program and small changes in the archives.
- The two European discs of TOCA 2 have the same CRC in the list. A CRC of this kind is weak evidence. The app compares the SHA-256 anyway, so a disc with another program is refused, not run wrongly.
- Both programs contain the save names and titles of the European, German, Australian and American editions. This suggests that the Australian discs carry the same programs too. It proves nothing: the American TOCA 2
  is in the list as well and has a different program. No Japanese serial is in either program.
- The TOCA 2 image used in all tests shows Russian menus, so its archives are not the original ones. An untouched disc has not been tried on a phone.

## How much of the code is the same

| | Same as in the APK | Needed |
|---|---|---|
| TOCA 3, `SLES-53087` | 100 % of the game code, 100 % of the vector programs | nothing |
| TOCA 3, `SLES-53088`; TOCA 2, `SLES-52637` | 100 %, if the list is right | nothing |
| TOCA 2, `SLUS-21039` | cannot be measured without the disc | a second translation of the game code |
| Unknown programs | cannot be measured without the disc | a second translation, or nothing |

The one clue to the American TOCA 2 is the hook address in the mastercode files. It lies 256 bytes lower than in the European program (`0x44BAD8` against `0x44BBD8`), and so does the function it calls.
So the functions are probably almost the same ones at other addresses. That does not save space. The translated code carries the addresses as constants, and sharing it would mean changing the code
that passed acceptance. A second translation next to the first leaves the first untouched.

The vector programs are found by their content. Modules that are the same in both programs need only one translation.

## Size, storage and memory

Parts of `libdriver.so`, measured from the static libraries:

| MB | TOCA 2 | TOCA 3 |
|---|---:|---:|
| Translated game code | 29.8 | 33.5 |
| Translated vector programs | 18.8 | 23.1 |
| Engine, graphics library and the rest | 15.9 | 15.7 |
| **`libdriver.so`** | **64.5** | **72.3** |

| APK | MB | How sure |
|---|---:|---|
| TOCA 3 now | 72.4 | measured |
| TOCA 3 for USA and Europe | 72.4 | no code is added |
| TOCA 2 now | 64.6 | measured |
| TOCA 2 for Europe and USA, vector programs shared | about 95 | estimate |
| TOCA 2 for Europe and USA, nothing shared but the engine | about 113 | estimate |
| One APK per edition | about 65 or 72 each | estimate |

- The library is stored uncompressed and is not unpacked at installation, so the APK size is the storage it takes. The player's disc image takes 4.7 GB.
- **Memory should hardly grow.** Android reads code pages from the file when they are used, and can drop them again. Only one program runs, so the pages of the other are never needed.
  What does grow is the list of functions, by an estimated few hundred kilobytes. This follows from how loading works. It has not been measured.
- Speed should not change either, because a game runs its own code only. That has to be shown for any library that is built anew.

## What else depends on the edition

| Subject | Finding | Work |
|---|---|---|
| Disc check | `driver.cpp` wants one file name (`BOOT_FILE`) and one SHA-256. The European TOCA 3 disc fails on the name alone. | a table: known programs by SHA-256, any of the game's serials |
| 50/60 Hz | `PAL_DISC` is fixed when the app is built. It sets the field rate, the pacing and the clock of the test report. | read it from the disc (`VMODE`), as the desktop versions do |
| Renderer | The same `PAL_DISC` also picks the drawing mode and the vector programs of the game (`FeedbackStack` or `TourStack`, `register_leaf_vu` or `register_mobile_vu`). | **separate the game from the field rate**, or the European TOCA 3 gets TOCA 2's renderer |
| Picture size | A PAL picture shows 256 lines per field, NTSC 224. TOCA 3's fast renderer has only been checked at 60 Hz. | compare pictures with the reference renderer, then a race on the phone |
| Vector programs | They lie in the boot program: 15 modules in each game. Same program, same modules. | none for the same program |
| Fixed places in memory | The APK has none in normal play. The autopilot has some, for tests only. The wide picture exists only in the desktop versions and finds its place by an instruction pattern. | new autopilot data for 50 Hz TOCA 3 |
| Region | A small file in the archives, `SKU.INI`, says `EUR`, `GER`, `AUS` or `USA`. The two TOCA 3 discs differ there, in the network login module and in 64 single sectors of the third archive. | none |
| Saves | The program holds one save name per edition, such as `BESLES-53087` and `BASLUS-21182`. A player who changes the disc edition will probably start with an empty profile. The old one stays on the card. | one sentence for the player |
| Languages | The app always reports English as the console's language. The European discs also hold French, German, Italian and Spanish. | report the phone's language and see what the game does |
| Texts | The start screen and the disc messages name one serial. | name all editions |

## A smaller acceptance

The full acceptance of 1.1.0 covered the library, the heat and the app. An edition with the same program changes only part of that.

**A. Same program, other field rate: TOCA 3 from Europe.** About 45 minutes on the phone, after a comparison of pictures on the server.

| Minutes | What | Passed when |
|---|---|---|
| 0–8 | install as an update, choose each of the two discs, a wrong disc, menus, language | the right messages, both discs start |
| 8–28 | race with the autopilot, 20 minutes, from 34 °C or less | 100 % speed, no underrun, at most 44 °C |
| 28–38 | race minute by touch, save, Home, kill, start again | the profile is there |
| 38–45 | American disc again: old save, race minute | as in 1.1.0 |

The warm race can be left out if the cold one ends with at least a quarter of the time per field to spare. Work per second is similar: 17 % fewer fields, 14 % more lines in each. If less is left, drive the warm one too.

**B. Same program, same field rate: `SLES-52637`, `SLES-53088`.** 10 minutes each: start, menus, language, save, race minute. No long race. This needs the discs. Without them the app may
still accept these discs, because the program is checked by its SHA-256. The text must then say that they are untested, as the desktop versions do.

**C. Another program: `SLUS-21039`.** The full visit, about 90 minutes with cooling: cold and warm race, touch, saves. On the server first: every vector program against the interpreter, and pictures
against the reference. Then 15 minutes for the European disc, because the library is a new file. Compare its old parts byte for byte.

**D. Unknown programs: Australia and Japan.** Identify them first. A SHA-256 of the boot program is enough to tell B from C.

## Recommendation

1. **One APK per game, never one per edition.** Players keep one app, one save folder and one update path, and nobody has to pick the right file.
2. **First step: TOCA 3 for America and Europe, TOCA 2 for all discs with the program it already has.** No new translation and no larger download. Refused discs show their serial and a short code of their
   program, so that a player's report tells us which edition is missing.
3. **Second step: the American TOCA 2**, when the owner has the disc. About 30 MB more.
4. **Australia and Japan** only when a disc turns up. Unknown programs stay refused with a clear message. The interpreter could start them, but it is not expected to be fast enough on a phone.

| Step | Work | Phone | Needs |
|---|---|---|---|
| 1 | about half a day: disc table, field rate from the disc, language, texts, new autopilot data, one build of each game on the server, comparison of pictures | 45 minutes for TOCA 3, 15 for TOCA 2 | nothing new; `SLES-52637` and `SLES-53088` would help |
| 2 | about a day: second translation next to the first, vector programs, tests | 90 minutes for USA, 15 for Europe | a `SLUS-21039` disc image from the owner |
| 3 | a few minutes to identify a disc, then as step B or C | 10 or 90 minutes | the discs |

The times for the work are estimates. The main risk of step 1 is the fast renderer at 50 Hz in TOCA 3. If it fails, the European disc waits and the American one is not affected.

**Decided by the owner on 28 December 2026:** every Android port is to support the same disc images as its desktop version. A second translated program may go into TOCA 2's APK, at the size named above.
The same goal holds for later ports, WRC: Rally Evolved included. What may be published does not change: only the two TOCA games. A text names an edition as supported only after a test with its own image.

## Step 1, done without a phone

Both repositories (branch `ci/android-arm64`) recognise a disc by the SHA-256 of its boot program, from a table with room for several translations. 50 or 60 Hz comes from `VMODE` and no longer chooses the renderer.
The game gets the phone's language: English, French, German, Italian or Spanish, otherwise English. No translated code was added; each library grew by 8 KB.

Checked on Linux with the app's own driver and the software Vulkan driver, TOCA 3:

| Run | Pictures, fast drawing against the plain one | Sound |
|---|---|---|
| Menus, `SLES-53087`, 3,000 fields at 50 Hz | 60 of 60 identical | identical, 960 samples a field |
| Clio race, `SLES-53087`, 2,100 fields at 50 Hz | 21 of 21 identical | identical, no silence |
| Menus, `SLUS-21182`, 3,000 fields at 60 Hz | 60 of 60 identical | identical, 800 samples a field |
| Clio race, `SLUS-21182`, 2,100 fields at 60 Hz | 21 of 21 identical | identical, no silence |

- Languages, with the desktop build: the European disc shows all five, the American one English and French. An English profile opens with a German console, and the card file stays the same.
- One card holds the profiles of the European and the American edition side by side.
- The menus leave a black strip at the bottom at 50 Hz, on the desktop as well: the picture has 512 lines and the game draws 448. The race fills it.
- The race for the phone was replayed for 20 minutes without pictures: the autopilot drove 24.7 km and the game's clock ran 1,200.00 s. A race of 20 laps ends after 1,175 s, so the start was made again with 26.

Not measured here: speed, heat, sound gaps, the update from 1.1.0 and the file picker. Those need the phone.

## Step 1 on the phone

Xiaomi 13 Ultra, 28 December 2026, 14:50 to 15:32, TEST apps around the unchanged libraries of the candidates
(TOCA 2 `2ddc3e1e…`, TOCA 3 `47346a0d…`):

| Run | Result |
|---|---|
| TOCA 3, `SLES-53087`, 20 minutes of a race at 50 Hz, every second picture left out | 100.00 %, every minute 99.99 to 100.01 %, no sound gap, longest field 41 ms, 34.7 to 41.2 °C |
| TOCA 2, `SLES-52638`, 60 seconds of a race with all pictures | 100.00 %, no sound gap, longest field 28 ms, 37.9 to 38.4 °C |
| Update from 1.1.0, both games | setting, disc choice and profile are kept |
| TOCA 3, European disc after the update | 50 Hz, a profile of its own, which loads after a restart; the American profile still loads afterwards |
| The other game's disc | refused, and the text names the disc and the accepted ones |

Not covered: a race with all pictures from the European disc, whole races by hand, another phone, and every edition of which there was no image.

## Step 2, the American TOCA Race Driver 2

`SLUS-21039` 1.01, 28 December 2026. Its boot program is another one, so the APK holds a second translation and picks it by the program's SHA-256.
The TEST release APK grew from 64.6 MB (1.1.0) to 98.0 MB.

On Linux, with the app's own driver and the software Vulkan driver: 8 of 8 race pictures and 66 of 67 menu pictures are identical in the fast and the plain drawing. The last menu picture already belongs
to the race that starts behind it. Guest cycles and memory are equal.

On the phone (Xiaomi 13 Ultra, sound on, evening of the same day):

| Run | Result |
|---|---|
| Opening race at Laguna Seca, 90 seconds at 60 Hz | 96.7 % in the first ten seconds, then 100.0 %, no sound gap, longest field later 17 ms, 22 of 5,401 pictures left out, 36.9 to 38.0 °C |
| Road America, 20 cars, from the menus to the end of a race of two laps, about 8 minutes at 60 Hz | 100.0 % in every ten seconds of the race and no sound gap in it, 37.1 to 41 °C |
| The game's own replay after that race, 11 minutes | with all 20 cars in the picture the sound broke off 223 times within 40 seconds and the speed fell to 96.3 %; before and after that 100.0 % |
| Update from 1.1.0 to the candidate | setting, disc choice and profile are kept |
| American disc after the update | 60 Hz, English menus, a list of profiles of its own; a new profile can be made and loads after a restart |
| The TOCA 3 disc | refused with a text that names it |

The replay is limited by the thread that runs the vector programs: 16 to 17 ms of 16.7 per field. The phone was at 41 °C and held its fast cores at 1.4 GHz. The European disc has not been watched in a replay with
so many cars, so nothing is known about it. A race with more laps was not possible: the number on the screen can be changed, but the game ended the race after the second lap anyway.
