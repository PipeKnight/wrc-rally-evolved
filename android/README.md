# Android pilots, 24 December 2026

**WRC: Rally Evolved:** [state of 25 and 26 December](wrc-mobile-2026-12-25.md). The TEST app holds full speed over a whole stage; the player's app ran at 72 % until the correction of 26 December and is not measured over a whole stage.

**Numbers from TEST builds:** all Android speeds of 24 to 26 December come from TEST builds. In the players' APKs of all three games the options for leaving out pictures did nothing before the correction of 26 December: [cause and measurements](toca-release-2026-12-26.md#rehearsal-26-december).

**Latest:** [far fewer left-out pictures, whole races, heat and CHD](toca-races-2026-12-24.md). Before that, [the TEST builds of both TOCA games held full speed with sound for a race minute](toca-mobile-2026-12-24.md) and have the [GT3 Revisited touch controls](touch/README.md).

**Touch controls:** in both TOCA games since 24 December. [Remaining work for all nine games](backlog.md#high-priority-port-gt3-revisited-touch-controls). See the [delivery backlog](backlog.md) for the review of the original feasibility study.

[Nine-game performance roadmap](racing-performance.md) · [Interactive TOCA builds and measurements](toca-mobile-2026-12-23.md) · [Shared Android renderer and private translation inputs](interactive/README.md)

The first [interactive touch runs](toca-mobile-2026-12-23.md#short-touch-routes-on-the-delivered-apks)
reached 92.90% PAL in TOCA 2 and 73.61% NTSC in TOCA 3 over 1,000 fields each. Both had
audio underruns. The steering experiments below use separate pilot builds.

**Latest TOCA 2 result with sound:** [VU1 cleanup](stage-6-2026-12-22.md#dtm-cleanup-decision) improved speed in all three pairs, with a median gain of 5.08%. Median speed reached 96.63% of PAL and median race underruns fell from 742 to 325. Use this version for new DTM combinations. It still needs three qualifying clean minutes before endurance testing.

With steering and game audio, [TOCA 2](stage-6-2026-12-22.md#dtm-with-game-audio--23-december) reached 92.42–95.39% PAL and [TOCA 3](stage-6-2026-12-22.md#world-tour-with-game-audio--23-december) reached 67.67–69.78% NTSC in three clean minutes each. Both had underruns. See [CPU and raster workload checks](stage-6-2026-12-22.md#vif1-and-vu1-demand) before comparing producers. Both titles have independently replayed [20-minute Linux steering recordings](stage-6-2026-12-22.md#longer-grids). On Android, qualify the first minute on each grid's own protected APK before running the long tape.

The [DTM stream comparison](stage-6-2026-12-22.md#dtm-stream-decision) improved the late section three times but lost 1.66% on the third full minute. Keep the stock VIF1 decoder. [Android CPU samples](stage-6-2026-12-22.md#android-cpu-samples) put `CF97…` first among VU1 programs early in DTM and `C25C…` first late. In World Tour, [one VU0 program](stage-6-2026-12-22.md#world-tour-vu0-corners) accounted for 7.93% of delivered producer samples. Both games passed the [multi-kick Linux differential](stage-6-2026-12-22.md#multi-kick-clipping). The [audio supply replay](stage-6-2026-12-22.md#audio-supply-at-field-boundaries) identifies short CPU spikes that a faster average can hide.

The [single-kick trials](stage-6-2026-12-22.md#single-kick-leaf-trials) stopped at 7.48% control noise in DTM and missed the 5% speed target in World Tour (+2.70%). The World Tour VU0 standalone differential passed on Android and [ESUM](stage-6-2026-12-22.md#world-tour-timed-sums) matched 3,038,227 VU1 calls on Linux. Test [grouped GIF publication](stage-6-2026-12-22.md#grouped-render-publication), [serial role checks](stage-6-2026-12-22.md#serial-role-checks), [EE memory paths](stage-6-2026-12-22.md#sampled-ee-memory-paths), [placement v2](stage-6-2026-12-22.md#producer-placement) and [scheduling hints](stage-6-2026-12-22.md#scheduling-and-external-samples) independently.

Read the [December 21 baseline](stage-0-2026-12-21.md), [queue and CPU measurements](stage-1-2026-12-21.md), [GS replay and architecture decision](stage-2-2026-12-21.md), [TOCA 2 ordered compute trials](stage-3a-2026-12-21.md), [TOCA 3 portability checks](stage-3b-2026-12-21.md) and [Android handoff](HANDOFF.md) for results and limitations. The early boot observations below are historical.

The [shared baseline](stage-3b-2026-12-21.md#shared-renderer-budget) is mode 12 for both TOCA games. Use [matched VU producers](stage-3b-2026-12-21.md#corrected-lighting-and-graphics) when checking lighting. For [WRC SS1](stage-4-2026-12-21.md), read the [mobile renderer architecture review and on-device VU profiles](android-architecture-2026-12-20.md). Keep diagnostic timing separate from game speed tests.

See the [Vulkan builds and timing procedure](VULKAN.md) for updated phone tests, icon verification and profiling.

The [Hockenheim mode 43 follow-up](stage-3a-2026-12-21.md#feedback-steering-decision) reached **19.98143 ms/field** with steering without audio (100.093% PAL). Use 43 for combinations and keep 26 for already specified independent trials. See [audio and endurance preparation](stage-6-2026-12-22.md). The [live decision](rig_report.py) requires a reproducible 5%, 2% or 1% speed gain for a control below 70%, at 70–<90% or at ≥90% of the target. See [RRE presentation](stage-5a-2026-12-21.md), [Sega Z24](stage-5b-2026-12-21.md) and [Tokyo offline coverage and private pilots](stage-5c-2026-12-21.md).

Use [corrected World Tour mode 47](stage-3b-2026-12-21.md#mode-47-steering-decision) for new TOCA 3 combinations: **24.18922 ms/field** with steering without audio (68.90% NTSC, 7.52255 ms over budget). Both the 5480 and 6100 graphics windows must pass. Preserve mode 15 for independent trials already specified against it.

All nine games reached driving on the Xiaomi 13 Ultra, including the [four Tokyo routes](stage-5c-2026-12-21.md#first-phone-routes). The 20-minute steering and audio test is still open for every game. [Android RGB checks](android_rgb.py) allow at most 1% of pixels per image with an absolute difference of 20 or more in any RGB channel. Alpha, depth and guest-visible data remain exact. See the [power controls](stage-3b-2026-12-21.md#battery-and-operating-controls--2026-12-21) before running comparisons.

See the feasibility study in the private workspace at `ps2-qa/android-port-feasibility.md` for the original design. The offline checks below use Windows.

## Private device builds

The shared Java activity, touch bridge and software renderer now boot five local disc builds. These APKs include locally translated code. Keep them private with the source discs and signing key. Never attach these APKs to a public release or a player report. There is no network permission. Tap **Play installed disc** if the image is already in the app's external files directory. Otherwise use **Choose ISO** and select the same uncompressed local disc used for translation. The executable name is an early mismatch guard, not proof of revision compatibility.

| Pilot | Required boot name | Local Android 11 x86-64 observation |
| --- | --- | --- |
| rre | SLUS_207.21 | Motegi Arcade, accelerated from start to 15 mph at 1.916 s |
| toca2 | SLES_526.38 | Hockenheim DTM tutorial, 78 to 84 km/h |
| toca3 | SLUS_211.82 | Oschersleben tutorial, lap 3/3, clock advanced from 3:06.64 to 3:07.64 |
| sega | SLPM_662.12 | Memory card prompt after the interpreter fallback |
| wrc | SCES_532.47 | English selection and profile creation with the WRC runtime and eight offline overlays |

On the Xiaomi 13 Ultra all five ARM64 applications passed APK verification, installation and the separate disc boot test. On a repeat launch the primitive totals at field 300 were 142876, 1786, 430, 43087 and 11551 in table order. These counters measure drawing activity. The three races above ran on the x86-64 AOSP API 30 virtual device with audio disabled. Target Android 15 (35), minimum Android 9 (28).

### Xiaomi 13 Ultra gameplay, 20 December

The ARM64 pilots used the installed disc, an isolated QA memory card and touchscreen controls driven by ADB. In RRE select Arcade, Twin Ring Motegi, Start Race, then confirm BGM. In the TOCA tutorials continue without saving. Hold or drag Gas upward after the grid. A short tap can fall between input polls at these speeds. The first sampled TOCA 2 field was already off the asphalt. No lap completion, persistent save, audio quality or sustained speed claim is made here.

| Pilot | Phone observation | Guest fields | Wall seconds | Fields/s | Target Hz |
| --- | --- | --- | ---: | ---: | ---: |
| rre | Motegi, lap 1 of 2, GO at 9 mph to 27 mph at 3.250 s | 6500–6600 | 42.726 | 2.34 | 60 |
| toca2 | Hockenheim, lap 3 of 3, 0 to 4 km/h with throttle, 3:22.09 to 3:24.39 | 6400–6500 | 31.515 | 3.17 | 50 |
| toca3 | Oschersleben, lap 3 of 3, 79 to 70 mph, 3:05.71 to 3:07.21 | 5500–5600 | 34.575 | 2.89 | 60 |
| sega | Memory card prompt | | | | |
| wrc | English language selection | | | | |

These are short windows of guest vblank throughput. The counter updates every 100 fields. Screenshots are taken after a marker and can lag it by up to another sample. The metric does not count distinct pictures. Software rendering on both devices is far below playable speed. Profile CPU rasterization, VU and presentation separately before changing quality defaults.

Save only the pilot's log using adb logcat -d -v threadtime --pid=PID -s PS2Pilot:I while the process still exists. Keep private captures in the local QA folder. From this directory use the following commands with the corresponding logs. Do not mix runs or include menu transitions.

~~~text
python measure_fields.py xiaomi-rre-race.log 6500 6600 60
python measure_fields.py xiaomi-toca2-race.log 6400 6500 50
python measure_fields.py xiaomi-toca3-race.log 5500 5600 60
~~~

### Device checks

Run Test-PhysicalPilots.ps1 with -Install to update the five local ARM64 packages. Pass -Port for a separate ADB server. Start each application once to create its external directory. Copy only its matching private ISO to /sdcard/Android/data/org.pipeknight.GAME.pilot/files/Disc.iso, replacing GAME with the short ID above. Compare byte counts after the transfer. The app owns this copy and Android may remove it on uninstall. Keep the originals.

- -TestLaunch checks only the foreground activity.
- -TestDisc restarts each pilot with --ez qa true and a separate test.ps2. It requires increasing primitive counts after at least 300 guest fields. Check an in-game screenshot as well, since a black screen can still advance the counter. Regular launches use pilot.ps2 even with the staged file.
- Private evidence is in wrc-rally-evolved/local/qa/issues-20261217. Inspect xiaomi-*-138.png and the corresponding logs, rre-running130.png, toca2-play131.png, toca3-play131.png, sega-boot132.png and wrc-pinned136b.png.

### Local Linux or WSL build

Use a fresh private staging directory on a Linux filesystem, JDK 17, Python 3, OpenSSL, Ninja, CMake, Android NDK r27c, Android platform 35 and Build Tools 35.0.0. Supply a prepared software-capable backend and the three private generated code directories containing table.cpp. Use the same backend ABI for all three games. The pilot used the prepared TOCA 3 runtime. The script applies two compatibility edits to an isolated copy. It excludes a hardware-only diagnostic and uses the compiler's relaxed atomic load where the NDK lacks atomic_ref.

~~~bash
export ANDROID_NDK_HOME="$ANDROID_HOME/ndk/27.2.12479018"
export ANDROID_BUILD_TOOLS="$ANDROID_HOME/build-tools/35.0.0"
export ANDROID_JAR="$ANDROID_HOME/platforms/android-35/android.jar"
src=/path/to/wrc-rally-evolved/android
bash "$src/prepare.sh" "$ENGINE" "$RRE_GENERATED" "$TOCA2_GENERATED" "$TOCA3_GENERATED"
bash "$src/build.sh"
# For a local x86-64 emulator, include the second ABI
bash "$src/build.sh" --emulator
adb install -r packages/toca3/toca3.apk
adb logcat -s PS2Pilot:I AndroidRuntime:E
~~~

private.p12 and private.pass sign the pilot apps of all games: Android updates an installed app only when the new APK carries the same certificate. Copy both files out of the staging directory before you delete it, and never commit them. Compare certificates before every install and stop when they differ: uninstalling a pilot deletes its saves, which adb cannot copy out because the pilots are neither debuggable nor open to backups. All pilots up to 23 December 2026 carry the certificate SHA-256 f332775ff542466c85d4dc796587606b6c10a9c86dbc7e3c6e1563d090047bac. Each build writes packages/GAME/GAME.apk. To test, open the pilot, select the ISO from local storage, check the boot message and a steadily increasing frame count, then try Home, resume and the top-row buttons. Drag in the lower steering area and swipe up on the pedal zones. Relaunch the app to change discs. The renderer is fixed at 4:3 and uses CPU rendering. The first boot is a compatibility check. Translation coverage, audio under pressure, sustained races and save durability need separate tests.

### Five-game staging

In a new staging directory append the Sega and WRC generated paths to prepare.sh. Keep the patched WRC engine separate. Capture the eight source windows from the same local WRC disc on Windows with a fresh private EE directory, PS2_EE_LIVE_KEEP=1, PS2_EE_LIVE_BG=0 and PS2_EE_LIVE_QUICK=off. Use the same deferred XGKICK, repeated interpretation and interpreter range as Warm-Stage.py. Keep each work-*/src folder, in load order. Check that the first module is the boot window and all eight builds completed before continuing.

~~~bash
bash "$src/prepare.sh" "$ENGINE" "$RRE_GENERATED" "$TOCA2_GENERATED" "$TOCA3_GENERATED" "$SEGA_GENERATED" "$WRC_GENERATED"
bash "$src/prepare-wrc.sh" "$PREPARED_WRC_ENGINE" "${ordered_sources[@]}"
bash "$src/build.sh"
~~~

The shared backend uses the diagnostic fallback for missed aligned entries. For WRC, link its own prepared runtime with the static windows. The tool preserves entry checks and removes the live library exports. With only the fallback the phone produced zero primitives through field 600. With all eight windows on the common runtime the emulator still produced just 17 primitives at field 500. Switching to the WRC runtime produced 27283 at field 500. This comparison isolates a backend dependency, not an individual offending instruction.

## Reproduce the offline check

Run from the Decomps root with Python 3, a prepared local runner and a matching private ISO. Use one disc revision per recording directory. Never publish recordings, derived code, linked runners or states. The probe reads the nine game names from the shared registry. It disables live EE and VU compilation, creates a disposable card, checks frame continuity and reports interpreter activity separately. Reaching the final frame alone does not establish visual accuracy or full static coverage.

~~~powershell
$game = 'r-racing-evolution'
$runner = (Get-Item "$game/local/setup/ps2-native-*/build/native*/ps2run.exe").FullName
$disc = Read-Host 'Local SLUS-20721 v1.00 ISO path'
$keys = (python -B -c "import runpy; print(' '.join(runpy.run_path('r-racing-evolution/scripts/Warm-Stage.py')['SETUP_INPUT']['SLUS-20721','1.00'][2]))").Split(' ')
$buttons = @()
foreach ($key in $keys) { $buttons += '--press', $key }
$probe = 'wrc-rally-evolved/android/offline_probe.py'
python -B $probe $game $runner $disc 6600 --ntsc --coverage-only --record-vu --timeout 360 @buttons
if ($LASTEXITCODE) { throw 'Check the private failure log before relinking' }
python -B wrc-rally-evolved/android/relink_vu.py $runner --ninja wrc-rally-evolved/local/setup/portable/ninja/ninja.exe
if ($LASTEXITCODE) { throw 'Relink failed' }
$offline = "$game/local/android/offline.exe"
python -B $probe $game $offline $disc 6600 --ntsc --coverage-only --timeout 360 @buttons
~~~

The pilot relinker accepts only the existing RRE Ninja build with a VU0-only baseline in a path without spaces. It leaves the installed runner intact. To reproduce the two additional inputs, use the private checkpoints below with --state and --press, first recording with the original runner, then repeating after the relink. The exact program count depends on route coverage.

| Checkpoint under local/qa | Input | Stop | Intervals | Interpreted VU1 before / after |
| --- | --- | ---: | ---: | ---: |
| perf125-x-r-1/wide.state | 5985:cross:235 | 6240 | 259 | 303304 / 0 |
| perf140-monaco-r-1/next.state | 30381:cross:235 | 30680 | 299 | 345127 / 0 |
| Fresh boot with setup input | as above | 6600 | 6599 | unmeasured / 0 |

The combined local recordings produced 41 VU1 programs with 66 entries. The relink retained 12 static VU0 entries. The second pass reached all three endpoints with no recorded EE misses and 42,505,996 shapes on the fresh boot. Coverage mode disables frame limiting. Three additional VU0 programs still need interpreter fallback for control flow or pipeline behavior. The VU1 counter cannot certify VU0. Keep the fallback and compare the affected instructions against an interpreter trace before attempting replacements.

## Touch input

~~~powershell
python -B wrc-rally-evolved/android/build_touch.py wrc-rally-evolved/local/setup/portable/llvm-mingw/bin r-racing-evolution/local/android/libs
~~~

The freestanding Android API 28 targets arm64-v8a and x86_64 each produced three 16 KiB aligned load segments. The verifier checks architecture, alignment and write/execute flags. On x86_64 Linux or WSL from the same directory run

~~~sh
PS2_TOUCH_TEST_LIB=./r-racing-evolution/local/android/libs/x86_64/libps2touch.so python3 -B -m unittest discover -s ps2-qa/android -p test_mobile.py -v
~~~

Seven tests passed, including simultaneous steering and pedals, pointer release and cancellation. The x86_64 test exercises the freestanding library under Linux. ARM64 execution, Android input dispatch, lifecycle, audio and graphics are unverified.

## Nine-game desktop boot matrix

Each cold trial uses a private desktop runner, the corresponding ISO and a new memory card. The pass condition is 599 contiguous frame intervals ending on frame 600, nonzero geometry, a normal frame-limit stop, no timeout and no compiler attempts. A successful process exit by itself was misleading on all five missing-code stops. These trials use existing local development builds and only check early startup. They cannot establish that the main menu, race, audio, saves or ARM64 build work.

| Game | First missing EE address | Successful route | Shapes |
| --- | --- | --- | ---: |
| R: Racing Evolution | None | Baseline | 279347 |
| TOCA 2 | None | Baseline | 4251 |
| TOCA 3 | None | Baseline | 761 |
| Tokyo Xtreme Racer Zero | None | Baseline, English selector | 965 |
| Sega Rally 2006 | 00380680 | Interpreter fallback, 12 entries | 106562 |
| Tokyo Xtreme Racer 3 | 00330700 | Interpreter fallback, at least 128 entries | 130200 |
| Tokyo Xtreme Racer Drift | 003B2400 | Interpreter fallback, 120 entries | 57200 |
| Tokyo Xtreme Racer Drift 2 | 003E0C00 | Interpreter fallback, 23 entries, English selector | 69141 |
| WRC | 00100008 | Eight prepared EE modules | 34953 |

Use the [baseline](pilot-coverage-2026-12-19.jsonl), [single-page trials](pilot-diag-2026-12-19.jsonl), [fallback](pilot-fallback-2026-12-19.jsonl) and [prepared WRC](pilot-prepared-2026-12-19.jsonl) as separate results. Counts of distinct fallback entries stop at 128. The interpreted column in the raw data is a VU1 counter. Tokyo uses the existing disc inspector to select the matching slot and core program. Running the boot selector as if it were the actual game gave a loop on Drift 2 and a blank run on Zero.

For the following commands, use the original trusted Ninja-built Windows executable as $runner, including after relinking. Keep all generated executables and cached code private. Add --ntsc for NTSC discs outside Tokyo. The Tokyo inspector selects its own video mode.

~~~powershell
python -B wrc-rally-evolved/android/offline_probe.py $game $runner $disc 600 --coverage-only
python -B wrc-rally-evolved/android/relink_ee.py $runner --ninja wrc-rally-evolved/local/setup/portable/ninja/ninja.exe
python -B wrc-rally-evolved/android/offline_probe.py $game $runner $disc 600 --coverage-only --fallback-ee
~~~

Forcing the first missing 4 KiB page through the interpreter simply exposed a second missing address in each of the five games. The diagnostic relink uses the existing EE interpreter on missing aligned entries in guest RAM, then checks each branch for a return to translated code. It leaves the installed executable untouched. Missing entries may still produce incorrect game behavior. Verify control flow and timing before enabling any fallback in production.

WRC looped on syscall 0x83 at 003E8BC4 with the fallback alone. On the original runner use --prepared-ee with the trusted local card16-play/ee cache instead. The probe copies those libraries into the disposable directory, disables background compilation and points compiler discovery to an empty file. The successful test also uses the launcher's deferred XGKICK and existing interpreter range. On ARM64 the eight offline modules and WRC-specific runtime reached language selection. Monte Carlo remains unverified on Android.

## Next gates

1. Check mixed touch and physical controls at partial and full travel through the game's own telemetry.
2. Test ARM64 background, resume and card writes on a device. Compare the same two scenes for image accuracy, peak memory, audio gaps and sustained frame times.
3. Extend the boot tests to races on each sibling with its own disc, route and checkpoints. Only reuse the VU relink procedure after validating that project's generated table format and link command.
