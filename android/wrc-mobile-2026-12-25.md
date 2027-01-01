# WRC: Rally Evolved on Android, 25 December 2026

> **Correction, 26 December 2026: every phone number on this page comes from the TEST app.** In the player's app the options for leaving out pictures, the longer lead and the late
> drawing did nothing ([cause](toca-release-2026-12-26.md#rehearsal-26-december)). Measured on 26 December over 62 seconds beside the start of the stage: 36.0 of 50 fields/s with 3,567 sound gaps before the correction, 50.0 and none after it. A whole stage in the player's app is not measured.

The phone run of the evening is [below](#on-the-phone). Everything else was measured on Linux. The Linux bench ran on a shared desktop PC with other load, so its times show direction only. On 21 December the phone reached 14.1 of 50 fields/s.

## Test route

The bench drives stage SS1 (Monte Carlo) along the game's own centreline (`track 0x00F04F90`, 1,095 points) and records the drive as a tape. The first complete drive finished in 05:00.26 with the result screen. All runs use a fixed clock. Runs are comparable only with the same RAM hash.

## What changed

| Change | Result |
|---|---|
| Code window lookup (`known_modules_first`) | One window has 838,250 check words. Three untranslated functions sent the search past it nine times per field, and each time all words were compared. Guest CPU per field, two pairs over fields 14100–14300: 24.2–27.6 → 11.9–13.1 ms. RAM identical. |
| Fast shader (`materials`) | Accepts the alpha tests NEVER/RGB_ONLY and NOTEQUAL, and gives lines a batch of their own. Primitives in the fast shader: 38.8 → 99.2 %. 50 of 50 pictures byte-identical. Software Vulkan, three pairs: 186–190 → 167–170 ms per field. |
| Leaving out pictures (`frame_drop::single`) | The game always shows one buffer and copies each finished picture into it, so a picture begins after that copy. The copy also clears depth: it may go only together with the whole scene. In a 50-field test all 33 pictures shown matched the full run, and RAM was identical. |
| VU1 programs (`wrc/vector-results.patch`) | The desktop's finished results plus an AArch64 half: FPCR rounds toward zero and flushes to zero, so no result needs an integer clean-up. A test program on the phone (Xiaomi 13 Ultra): 39 million values without a difference, a chain of multiply-adds 5 to 7 times faster. That is arithmetic, not game speed. |
| Exact sums (same patch) | The console's adder drops all but one bit of the smaller number before it adds. The desktop's cut sum ignores that, and at field 14050 a triangle of road lost its gravel layer. MADD and MSUB now add exactly: that picture is byte-identical to the exact interpreter. Cost on x86-64, two pairs: vector thread 11.8 → 17.9 ms per field, still below the guest thread. |
| VU0 programs (same patch) | Four lanes at once, from upstream. Guest thread on x86-64, two pairs: 21.98 → 19.16 ms per field. RAM identical. |
| Less copying (`wrc/in-place.patch`) | `held-textures` and `vif-in-place` from The Fast and the Furious. RAM identical. The gain is within the noise here (11.75 and 12.05 ms, one run each); TOCA 3 gained 8 % on the phone. |
| Touch controls | From the game's controls screen: Circle handbrake, L2 look back, L1/R1 gears, Select RESET. With clear places no round button covers the time, stage or rev counter at 2400 × 1080. 41 host tests pass. |

Renderer mode 0 (reference) and mode 66 (fast) matched in all 20 pictures compared, one every 500 fields from 14000 to 23500. The fast run went on to the result screen. The reference run was stopped before that.

The complete stage with the new vector code ended with the same RAM hash as before it (`6a94af1d37ec8991`, field 29950).

The lookup change is general: it can help every game with code windows, on the desktop too, when addresses without a translation are called often. The gain on a desktop build has not been measured.

### The vector thread against 20 ms

PAL leaves 20 ms per field. CPU time of the vector thread per field over the complete stage, in blocks of 500 fields, one run each on a 3.5 GHz E-core of a loaded server:

| Sums | Lowest block | Mean | Highest block |
|---|---|---|---|
| Cut | 6.2 ms | 8.9 ms | 12.0 ms |
| Exact, first form | 8.6 ms | 12.8 ms | 16.6 ms |
| Exact, present form (`vkeep`) | 8.5 ms | 12.6 ms | 17.0 ms |

All three runs ended at field 29950 with the same RAM hash and without an interpreted vector program.

So the thread fits on that processor with either. The phone is open: on 21 December it took about 30 ms there, before any of these changes. One program (`1235F1D42799E4F2`) makes six exact sums per vertex and takes a quarter of the thread.

The present form treats both numbers alike and does not wait for a comparison. Its 18 million test cases agree with the console's adder. Fields 14100 to 14600 on the same server, compared in two series of three rounds with a middle version: 18.0 → 17.6 ms, then 18.4 → 17.9 ms. RAM identical. All 15 pictures compared (one every 100 fields from 14000) are byte-identical to the first form.

`llvm-mca` predicts for the longest loops of the five busiest programs, in cycles per pass, exact against cut: 1.4 to 2.3 times on the fastest core (first form: 1.7 to 2.9) and 1.7 to 2.2 times on the middle ones. That is a model without caches, not a measurement. It says that exact sums cost more on the phone than on x86-64.

## The first stage of every rally

An earlier version of this record said that about the first minute of every rally had been driven. That was wrong. The autopilot followed something other than the car in entries 1, 3, 5 and 11, and in 5 and 11 the car stood almost all the time. In 12 and 15 it had the wrong line. That recording gave 14 programs, 263 in all.

The autopilot now takes the car's place from the matrices that agree and the longest line under it, and asks the game to put the car back when it is stuck. With it, all 15 first stages were driven to their end on Linux, with the default car, a fixed clock and no pictures. In entries 1 and 15, repeated with pictures, the finish, the way back to the menu and the prize screen or the question about saving are visible. In the other thirteen only the car's position says so: it reaches the last part of the line, is then put near the start of the line and stands.

| | |
|---|---|
| New programs from these stages | 7 (270 in all): five in entries 1, 6, 10, 12 and 14, two in trial drives before them |
| Interpreted VU1 calls before | with 263 programs 1: 1,490 · 4: 203 · 6: 165 · 12: 291 · 14: 2,757 · none in nine others; with 269 programs 10: 901 |
| The same six afterwards | none. RAM and guest cycles are identical in 1, 6, 10, 12 and 14. Entry 4 ran longer than before, because the first run ended before the finish, and has no comparison |

## Saving on Linux

A cold start without a card file, format with YES, one whole stage (Monte Carlo SS1) and a second cold start with the card it left:

- The finish shows the result table with 04:46.08, then the prize screen.
- The game saves by itself after the prize screen. The picture stands still in dark stripes meanwhile. That is the game's own picture: the reference renderer (mode 0) gives the same bytes in all seven pictures compared.
- After the restart the game asks for no name and goes to the main menu. Rewards, unlocks shows the profile with 3 miles and 20 points. The time is not in the stage's high scores, because it is slower than the last one there.

The rewards room needs one more vector program (`0DF2C6686C0762A7_1300`, 271 in all): 222,084 interpreted calls became none, RAM and the three pictures compared are identical. The apps have all 271.

### The question that starts on NO

After the name the game asks a question that starts on NO: "Format now?" on a blank card, "Create profile?" on a formatted one. NO leads to "Retry save?", which starts on YES, and YES leads back to the question. A player who only confirms goes round in this loop. An earlier version of this record said the player would go on without saves. That needs NO in the second question too.

- The app now makes a formatted card where none exists. It is byte for byte the card of the runtime's own tool, `mcformat.py`, and has no game data. A file, a backup or a card made beside it is never replaced. The first question is then "Create profile?".
- The card alone does not end the loop, so the start screen says to choose YES until the card has a profile.
- The menu buttons have L2 and R2 under L1 and R1. The name screen changes the letter case with L2.

On Linux the changed driver started without a card file, made the card, saved the profile and drove the stage to its result (04:46.08). A cold start with that card shows the profile with 3 miles and 20 points. The emulator shows the hint in full, and L2 on the screen changes the case of the letters.

The desktop versions start with a blank card on Windows, Linux and macOS, so players meet the same loop there.

## On the emulator

Android 11, x86-64, software renderer, apps with 271 programs. In the player's app: the start with **Play**, boot, the hint and the name screen with L2. Choosing the CHD in the file picker, the main menu and leaving were seen with the build of 269 programs that morning.

The TEST app played the recorded drive of Monte Carlo SS1 from a cold start, with a fixed clock and no pictures before field 28400:

- The result table shows 04:46.08 and the same five splits as Linux. The game saved and went back to its menu. No interpreted vector program.
- The card file is byte for byte the one of the Linux run that also let the game format its card (`c36c6a66…`). A backup from an earlier try kept the app from making its own card here. The app-made card with a whole stage was checked on Linux only.
- Started again with this card, the app shows the profile with 3 miles and 20 points.

This says nothing about speed or about the Vulkan renderer. For it, `blind N` of the test bench now works with the software renderer too.

## On the phone

One run on the evening of 25 December: Xiaomi 13 Ultra (Adreno 740), updated that day to Android 16 (`OS3.0.308.0.WMACNXM`), Vulkan driver 512.676.1 (build `bad34dcf83`). The measurements of 21 December were made on Android 15 with another driver, so the two are no clean comparison. The phone was on USB, and scrcpy kept it awake with its screen off.

The TEST app with 271 programs started cold, went through the menus without pictures and drove Monte Carlo SS1 with sound and the player's settings (mode 66, vector thread, up to two pictures left out in a row).

| Fields 14100–28100, 286 s | |
|---|---|
| Speed | 98.0 % of 50 fields/s, blocks of 1,000 fields between 94.6 and 99.8 % |
| Pictures | 27.7 per second |
| Underruns | 858. In 59 of 139 blocks of two seconds there was none |
| Processor time per field | guest 14.6 ms, vector thread 12.2 ms, renderer 11.8 ms, whole process 41.9 ms |
| Graphics chip busy | 89 % (81 samples) |
| Battery | 30.0 °C at the start, 36.3 °C at the end, no throttling reported. The skin sensor reached 49.5 °C |

- The hardest part is fields 25400–28100: 96 to 97 %, vector thread 14 to 15 ms.
- Result 04:46.08. RAM, guest cycles and the absence of interpreted vector programs are the same as on Linux, so exact sums and VU0 on ARM give the same game.
- A second cold start shows the profile with 3 miles and 20 points, again with the RAM and cycles of Linux. This card was made by the app itself.
- The player's app opened the ISO from the file picker, and its next start ran the game with one tap on **Play**.
- Not measured: repeated runs, the speed without scrcpy and with the screen on, more than one stage at a time, driving by hand.

### Why the sound has gaps

- The gaps come in slow stretches: blocks of two seconds at full speed hold 20 of the 858. The game thread is the longest one in all 140 blocks, also in the last third (15.7 ms, vector thread 13.4, drawing 12.7). But 14.6 ms of work do not fill a field of 20 ms.
- On average 5.1 ms per field are neither work nor the planned sleep. The same stretch on Linux without drawing has no wait for the vector thread and none for a picture read back, so it is the queue to the drawing thread or a missing processor core.
- The chip needs about 35 ms for a picture. The game was allowed to be two fields (40 ms) ahead of the drawing. Every picture that takes a little longer stops the game, and with it the sound.
- A model of the pacing with these times gives 98.2 % speed, 27 pictures/s, 4.5 ms of waiting and 565 gaps. The phone had 98.0 %, 27.7, 5.1 ms and 858. The model is a guide, not a measurement:

| Change, in the model | Speed | Gaps | Pictures/s |
|---|---|---|---|
| None | 98.2 % | 565 | 27 |
| Sound buffer twice as large (160 ms instead of 80) | 98.4 % | 521 | 27 |
| Three fields ahead instead of two | 99.9 % | 62 | 27 |
| Four fields ahead | 100.0 % | 11 | 27 |
| "Half the pictures" (already in the app) | 100.0 % | 8 | 25 |
| Game thread 2 ms faster | 99.6 % | 129 | 27 |
| Chip 15 % faster | 99.4 % | 231 | 32 |

A larger sound buffer would only add delay. The app now allows three fields (`frame_drop::ahead`). While the drawing is late, the player sees an input one field later than before. On Linux RAM and guest cycles are the same with two and three fields. So are five of five pictures without and 54 of 54 with leaving out. The phone confirmed the gain on 26 December, see [Two against three fields on the phone](#two-against-three-fields-on-the-phone).

These runs also corrected something: a picture after a left-out one is not always the picture of the full run. In 13 of 35 shown pictures up to a tenth of the pixels differed by at most 8 of 255 levels, with two fields as with three. The likely cause is the game's motion blur, which mixes in the picture before. The earlier test of 33 pictures did not meet it.

The desktop's strip patch (`strip-blocks.patch`) is not taken: this renderer already decodes whole strips, and the drawing thread is not what holds the game back.

### Built without WSL

`NATIVE_ONLY=1 bash android/wrc/build.sh --translations DIR` stops after the link. It needs the NDK r27c but no SDK, Java or key, so a Linux server can do it. The rest of the app is taken from the last APK while `Driver.java`, `TouchView.java`, `package.sh`, the icon and the licences are unchanged, and the APK is signed on the PC.

Check: the server's build of `54e6b37` is byte for byte the `libdriver.so` that ran on the phone, in the player's app and in the TEST app. The key of the kept runtime depended on the language setting of the machine; it is now sorted with `LC_ALL=C`.

The TEST app can change between two and three fields ahead during one drive (`swap`). Two drives with the settings the other way round then compare them on the same road. They have since [run on the phone](#two-against-three-fields-on-the-phone).

### Two against three fields on the phone

26 December, 03:53 to 04:33, same phone and driver as the day before, on USB, screen on, without scrcpy. Two drives over Monte Carlo SS1, each ending at 04:46.08. The setting changed every 1,000 fields, and the second drive had the settings the other way round, so every part of the road was driven once with each. The first 200 fields after a change do not count.

| | Two fields ahead | Three fields ahead |
|---|---|---|
| First drive, battery 34.1 to 39.7 °C | 96.6 %, 675 gaps | **99.7 %, 99 gaps** |
| Second drive, battery 37.9 to 41.0 °C | 93.1 %, 1,519 gaps | **96.5 %, 774 gaps** |
| Both, 11,200 fields each | 94.8 %, 2,194 gaps, 28.4 pictures/s | **98.0 %, 873 gaps, 27.9 pictures/s** |
| Waiting for the drawing, per field | 3.2 ms | 1.8 ms |

- Three fields leave out 60 % of the gaps. The target of 99.5 % and fewer than 60 gaps in a stage is **not reached**.
- What is left most likely comes with heat. In the hardest part (fields 25000–27000) the game thread needed 19 ms per field in the first drive and 22 ms in the second, the vector thread 18 and 20 ms. A field lasts 20 ms. On 25 December, with a battery at 30 °C at the start, they needed 17 and 15 ms there. Android's thermal service reported no throttling, but the [clocks fell](#the-clocks-fall-with-the-heat); the skin sensor reached 51 °C.
- The game thread hardly ever waits for a processor core (0.06 ms per field).
- The first drive has the RAM and cycles of Linux, and no vector program was interpreted. The second one ended early at field 28200, so there is no reference for it.
- The drive before the repeat does not count: the script had left the card of the first drive in place, so the menus went another way and led to Sardinia. That road ran at 99.2 % with 291 gaps, none of them counted for three fields ahead.
- One picture with the headlamps' light on the road, at 0:03 of the stage, shows no dots. Spain has not been looked at on the phone.
- The player's app was updated in place and still offered the disc.
- Not measured: a whole stage with three fields only, "Half the pictures", 20 minutes of play, driving by hand.

### The clocks fall with the heat

The highest clocks the TEST app read, middle cores and big core, in MHz:

| Drive | Clocks |
|---|---|
| 25 December, battery 30 to 36 °C, screen off | 2592 / 2227 up to field 25900, then 1920 / 1843 |
| 26 December, first, 34 to 40 °C, screen on | 2592 / 2227 up to field 16000, then 1920 / 1843, from field 22800 on 1651 / 1593 |
| 26 December, second, 38 to 41 °C, screen on | 1920 / 1843, from field 16100 on 1651 / 1593, from field 21500 on 1401 / 1363 |

So the phone does slow down, in steps, without telling the thermal service. Less work on any thread also means less heat and higher clocks for all of them.

### Less work per picture

Three changes. The numbers in this section are from Linux; the phone follows [below](#the-lighter-build-on-the-phone).

**What the short runs show.** Runs over fields 25200–28100 and 28000–30000 here start from a saved state (`heavy.state`). Its car is stuck near the start of the stage and never reaches the finish; the timer is past four minutes and the progress bar is almost empty. This was noticed only at the third phone visit. Two builds can be compared there, because both draw the same scene. It is not the hard part of the stage, and it says nothing about the finish.


- **The vector programs of a left-out picture are left out too** ([picture_skip.hpp](interactive/picture_skip.hpp)). Up to now such a picture (44 % of them on the phone) was dropped just before the graphics chip, after the vector thread had worked out its geometry. The vector thread now sees in its own stream where the next picture begins, decides there and tells the drawing thread. Data and registers still go to the vector unit and the GS. Fields 25200–25700 with every second picture left out: vector thread 8.9 → 5.5 ms per field, drawing thread 9.4 → 8.1 ms.
  - RAM and guest cycles are the same on five roads.
  - Pictures, old against new way of leaving out: 37 shots of Monte Carlo differ from the full run in the same six places and by the same number of pixels. In four other rallies (entries 4, 7, 10, 14) all compared pictures are the same except one or two right after the leaving out begins. 237 of 237 shots of the menus are the same.
  - The first version lost the background of the loading screen, which the game draws only once: the old stage map stayed on the screen. So a picture is left out only after 16 pictures with much geometry in a row, and its stream is kept until the next one ends. If a small picture follows, or the left-out one draws into a new buffer, what was left out is drawn after all. The loading screen was then right in all three positions of the skipping, 83 of 83 shots each.
  - Late drawing needs the picture's whole stream. Pictures of this game begin in the data of a DIRECT command that came one message earlier. The first version started after that command, so it read the picture's first registers as commands. Mostly that did no visible harm. With "Half the pictures" at field 28702, between the result and the prize screen, it gave 669 unknown commands and 33 interpreted programs, on the phone and in the same way on Linux. The stream now starts at the last point where no command and no packet was open, and the registers of VIF1 and the memories, registers and code of VU1 go back to where they stood there. The same place then runs without an unknown command or an interpreted program.
  - Forced every 23rd picture on the road (11 times), the corrected late drawing gave the same RAM and pictures with differences of at most 16 of 255 against the full run. The loading screen is right in all 70 shots. From the saved state (fields 28000–30000, every second picture left out) 71 of 81 shots are the same, the others differ by at most 24 of 255. At the end of the whole stage (fields 28110–30000, with the finish, the result and the menu) 173 of 176 shots are the same and the others differ by at most 16 of 255. All three late drawings of that run fall into this part, the one at field 28702 included.
  - It is only on for WRC. Another game needs its own check, because its programs may keep something from one picture to the next.
- **Calls inside a code window** (`in-place.patch`, dispatch.cpp): the game runs from such a window, and each call between its functions went through all units of the module, twice. The answer is now kept until the list of modules changes. Two pairs over fields 25300–25900: game thread 13.2 → 12.4 ms per field, RAM and cycles the same. Every game with code windows can use it, on the desktop too. **Fault, repaired on 1 January 2027:** when exactly one word of the window changed, the old translation kept running; the call that noticed it left the decision to a search that compares the next word. The module is now dropped at once. Found by the WRC 3 and 4 session, test by the ps2nr session ([window_answers_test.cpp](wrc/window_answers_test.cpp)): one of 13 checks failed before, none now. No player's report is known that fits it. The speed was not measured again; the new lines run only when a word differs.

The third change is a recorded profile for the compiler (`-fprofile-instr-use`), used only for the 130 busiest translated units. Fields 25300–25900 on Linux, three pairs, ms per field:

| Build | Game thread | Vector thread | Drawing thread |
|---|---:|---:|---:|
| Without a profile | 14.7 | 6.4 | 7.9 |
| Profile for the translated units | 13.9 | 6.4 | 7.9 |

That road is in the profile: it was recorded on Monte Carlo SS1 and on rally 7 (the run on rally 14 was cut off and gave nothing). On rally 4, which is not in it, three pairs over fields 14500–15300 gave 15.9 → 15.1 ms for the game thread (5 %), with the same RAM and guest cycles in all six runs. So the gain does not depend on the recorded road.

In another set of three pairs the whole program had the profile (`PROFILE=file.profdata`): game thread 16.6 → 14.3 ms, but vector thread 6.3 → 9.4 and drawing thread 8.9 → 14.1 ms. The training ran with `mute 1`, so the compiler took the drawing for rarely used code; the file loading at its start also weighed too much. That build is not used. The server had other work during both sets. The profile comes from the game's own code: keep it local.

### The lighter build on the phone

26 December, from 07:52 on, same phone, screen on, charger connected. Whole stage SS1 with sound and three fields ahead, 14,000 fields each. "Old" is the build of the night, "new" has the three changes above.

| Drive | Battery | Speed | Gaps | Pictures/s | Game / vector / drawing thread, ms per field |
|---|---|---:|---:|---:|---|
| Old 1 | 33.9 to 39.4 °C | 99.59 % | 259 | 29.2 | 15.7 / 13.5 / 12.2 |
| Old 2 | 34.0 to 39.0 °C | 99.56 % | 262 | 29.2 | 15.8 / 13.6 / 12.4 |
| New 2 | 33.9 to 39.0 °C | **99.92 %** | **42** | 30.4 | 14.7 / 11.8 / 11.5 |
| New 3 | 33.9 to 39.3 °C | 99.81 % | 109 | 30.5 | 14.7 / 11.8 / 11.5 |
| New 6 | 34.4 to 38.2 °C | **99.90 %** | **53** | 29.7 | 14.9 / 11.3 / 12.1 |
| New 1 | 37.4 to 40.4 °C | 99.21 % | 543 | 29.0 | 16.7 / 13.9 / 13.3 |
| New 4, right after new 3 | 39.3 to 41.7 °C | 99.03 % | 627 | 28.2 | 17.5 / 14.8 / 14.0 |
| New, "Half the pictures" | 38.9 to 41.3 °C | 99.75 % | 346 | 24.5 | 16.6 / 13.2 / 13.6 |

- The target is 99.5 % and fewer than 60 gaps in a stage. From a cool start the new build reaches the speed in all three drives and the gaps in two of three; the old one misses the gaps both times. **On a hot phone the new build misses both.**
- When hot, the big core stays at 1363 MHz. The game thread then needs up to 22 ms for a field of 20 ms. "Half the pictures" does not lighten that thread, but it kept the speed above the target.
- RAM and guest cycles are those of Linux in every complete drive. New 2 and "Half the pictures" ended with another hash than the others (`533b3e3af329b8d5`): the script had removed the card but left its backups, and then the app does not format a new one. Linux gives the same hash and cycles with an unformatted card.
- Late drawing of a left-out picture happened one to three times per drive.
- Three drives (new 4, "Half the pictures" and a fifth one, stopped after two minutes at 42 °C) started above the agreed limit of 38 °C. That was a mistake in the plan. The script now refuses it.
- A short run from the saved state with the stuck car (fields 25300–28100, battery 37 °C) had no gap at 99.9 %. Leaving out the vector programs saved the vector thread 0.6 ms there; few pictures are left out when the phone is cool.
- Five pictures of Spain (rally 14, 0:12 to 0:24) show no dots on the road. The car stood at the barrier most of that time, so its speed says nothing.
- In "Half the pictures" 33 vector programs were interpreted. That was a mistake in the late drawing, [see above](#less-work-per-picture).
- Not measured: 20 minutes of play, driving by hand.

### The corrected late drawing on the phone

26 December, 11:35 to 11:54, 12:43 to 12:53 and 14:07 to 14:12.

| Drive | Battery at the start | Speed | Gaps | RAM and cycles | Late drawings | Interpreted, unknown commands |
|---|---|---:|---:|---|---:|---|
| Whole stage, "Half the pictures" | 38.0 °C | 99.86 % | 202 | as on Linux | 3 | none |
| Whole stage, "Half the pictures", second drive | 34.0 to 39.3 °C | **100.0 %** | **9** | as on Linux | 3 | none |
| Whole stage, normal | 32.9 to 37.3 °C | 99.92 % | 42 | as on Linux | 1 | none |
| Saved state, "Half the pictures" | 37.9 °C | 100.0 % | 0 | as on Linux | 0 | none |
| Saved state, normal | 37.6 °C | 100.0 % | 0 | as on Linux | 0 | none |

- The two short drives were meant to show the finish. They do not, see above.
- In the second whole stage the result table, the prize screen and the save screen were looked at on the phone. They match the fully drawn run on Linux. The single picture at field 28702 itself was not caught; on Linux it matches.
- From a cool start "Half the pictures" meets the target, with 24.8 instead of about 30 pictures per second. That is one drive.
- The normal setting drew 29.6 pictures per second over the same stage. It was a little slow in several places (99.5 to 99.9 % in seven of 14 blocks of 1000 fields), so its sound had 42 gaps. It started 1.1 °C cooler than the drive it is compared with. One drive each.
- **Correction, 26 December, 14:50:** all drives in this file are drives of the TEST app. In the player's app the options for leaving out pictures did nothing until now, nor did the longer lead and the late drawing: [the cause](toca-release-2026-12-26.md#rehearsal-26-december). So the player's app is slower than these numbers. The next build has the correction.
- The player's app was then updated in place. It still offers the disc. Its card lies where adb cannot read it, so the saves were not looked at.

### TOCA 2 and TOCA 3 on Android 16

Same visit. The player's apps still offer their discs after the system update and start with one tap on **Play**. The race minutes were driven by the TEST apps of 24 December with their recorded drives, not by the player's apps.

| | Speed | Gaps | Pictures left out | Graphics chip | RAM |
|---|---|---|---|---|---|
| TOCA 2, fields 8100–11100 | 100.0 % | 0 | 8 of 2,901 | 80 % | as on 24 December |
| TOCA 3, fields 5400–9000 | 100.0 % | 0 | 33 of 3,500 | 86 % | as on 24 December |

Later the same morning, longer drives with the same TEST apps:

| | Speed | Gaps | Pictures left out | Battery |
|---|---|---|---|---|
| TOCA 2, fields 8100–17100 (3 minutes, 50 Hz) | 100.0 % | 0 | 8 of 8,901 | 35.9 to 37.6 °C |
| TOCA 3, fields 5400–16000 (3 minutes, 60 Hz) | 100.0 % | 0 | 60 of 10,500 | 36.4 to 38.2 °C |

The recording for TOCA 3 ends at field 9000. After that the car got no input, so only the first minute is a driven race. There is no reference for the RAM of these longer drives. The pictures look right. Saves were not looked at. TOCA 2 with another start state (`dtm16-8000.state`) did not get past its start; the reason is not known, and the proven state ran at once.

### Speed patches of the desktop

The desktop session offered its 31 speed patches. None is taken now:

- Already here: the VU0 programs with four lanes, most of the vector thread's patches (in `vector-results.patch`), the search for the code window.
- `upstream-packed-triplets`, `upstream-timer-wait` and `draw-shortcuts` apply and were tried together on Linux, fields 14300–14500, two runs each in the order old, new, new, old. RAM, guest cycles and five of five pictures are the same. The drawing thread took 11.3 ms per field in both, the game thread 11.9 without and 12.2 with them. Runs of the same program differ by more than that, so there is no gain to see.
- `upstream-defer-copies` only does something with texture packs, which the app does not have.
- `upstream-vu0-known-flushed` needs the whole game translated again. Not tried. It belongs to the next new translation.
- `decode-index` and the strip patch only relieve the drawing thread and need porting. They wait until a phone run shows that this thread holds the game back.

### Dots in the headlamps' light

The light on the road in front of the car was dotted. The desktop session found the cause: in the light pass one corner of a road triangle can come out one depth unit higher, and the two passes after it, which clear the alpha and add the light's texture, then fail the depth test by exactly one unit. They now get the same tolerance as the car's shadow, in both shaders of the app (`pictures` and `early_shadow` in [`wrc/prepare.py`](wrc/prepare.py)). Depth values are written as before.

Checked on Linux with the first seconds of six rallies, old against new:

- Entry 14 of the list (Spain SS1): 35 of 36 pictures from field 14025 to 14900 change, by up to 7,428 pixels. The dots are gone in the three pictures looked at.
- Entry 1: 14 of 14 compared pictures from field 13550 to 14200 change, by up to 2,970 pixels.
- In both, every changed pixel is brighter and none darker. Entries 4, 7, 10 and 12 are the same as before.
- RAM and guest cycles are the same. The fast and the general shader draw the same pictures of Spain.

The interpreter with exact arithmetic draws the same dots, as the desktop session reports. Whether a console shows them is not known. The cost on the phone's chip has not been measured.

## Known gaps

- **Interpreted vector programs.** The stage made 2,587,980 interpreted VU1 calls with the recording from December 21. With 32 more programs it makes none, from the start to the result screen. Android has no live compiler, so an unknown program stays in the interpreter, and other rallies need their own. See [the other rallies](#the-first-stage-of-every-rally). The other stages, the other cars, rally cross and the test track are unknown.
- Three EE functions (`002F52D0`, `002FE1B0`, `002D5B10`) have no translation and run in the interpreter.
- The emulator has no usable Vulkan for this renderer. wgpu leaves its adapter out. With `PS2_GPU_ANY=1`, lavapipe reports buffer limits of zero, and the attempt with SwiftShader ended with WSL out of memory. App checks there have to use the software renderer.
- Right after Android has started, the app can open without its **Play** button, because the file service does not answer yet. The next start shows it. Both TOCA games have the same code.

## To do on a phone

1. "Half the pictures" against the normal setting from the same temperature.
2. Exact against cut sums (`VU_FLAGS=-DPS2_VU_CUT_SUMS` for `vectors.sh`).
3. Twenty minutes of play: temperature, clocks and sound.
4. Handbrake and pedals by hand.
