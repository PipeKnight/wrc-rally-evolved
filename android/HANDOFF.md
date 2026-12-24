# Android engineering handoff · 25 December 2026

**WRC: Rally Evolved** has its own app in [`wrc/`](wrc/README.md). Results, gaps and what to measure on a phone: [25 December](wrc-mobile-2026-12-25.md).

**Work has resumed.** Start with the [latest results](toca-races-2026-12-24.md), then the [first record of 24 December](toca-mobile-2026-12-24.md). TOCA 3 was limited by the graphics chip, not by the
producer's processor time as older entries below say. The [race bench](interactive/bench/README.md) replaces the pilot APKs for
speed trials: the same app, one recorded drive, paired settings, about a minute per arm. The phone is on ADB port 5037 now.

The entries below are the state of 23 December and earlier.

**The interactive builds.** The [two personal APKs](toca-mobile-2026-12-23.md#accelerated-personal-builds)
have been installed and tested. Keep the [reviewed restart plan](serial-restart-20261223.ps1)
offline until work resumes. Its default invocation checks the private inputs without starting ADB.

**Touch controls** are ported for both TOCA games. Open points: [GT3 Revisited controls port](backlog.md#high-priority-port-gt3-revisited-touch-controls) for the shared Android host. Review [remaining delivery checks](backlog.md#other-open-work-from-the-feasibility-study) alongside performance work. The original delivery stages and the performance stages use different numbering and acceptance criteria.

**Current audible DTM control:** [VU1 cleanup v2 `080301`](stage-6-2026-12-22.md#dtm-cleanup-decision) passed all three pairs (+5.076% median speed gain; 91.850 → 96.628% PAL). Race xruns fell to 353 / 282 / 325. Retain the new control for combinations and keep the already specified independent stock tests. `--serial-from` rechecks promotion before a separate entry. `[9000,9300)` worsened in the three clean pairs, and even high-clock `[10900,11100)` still averaged 22.918 ms in the candidate profile.

**One phone queue:** `local/android/serial-20261223-0805.jsonl` stopped before DTM group. Three [audited memory refusals](stage-6-2026-12-22.md#serial-queue-and-recovery) require fresh starts, with `--reviewed` hashes and `--wait-memory`. Preserve the two failed watcher transcripts. The [watcher](toca_review.py) handles closed leases only. Never resume an incomplete series. Both stock installs were checked. Keep the two [reviewed split histories](toca_queue.py) and the [bundle trials](stage-6-2026-12-22.md#adjacent-vif1-commands) in the next queue. Only a promoted split can authorize `--worker-from`.

**VU1 Android checks:** [position, fixed conversion and joint dispatch](stage-6-2026-12-22.md#sampled-vu1-transforms) passed. The position dispatch improved CPU throughput 13.83% / 11.31% on the two corpora. Test both position APKs independently against stock. These checks do not qualify an interactive APK or a race.

**[SPU2 write gaps](stage-6-2026-12-22.md#spu2-write-gaps-and-queue-depth):** 18 profiles, 57,600 fields. On DTM `081827`, 466 of 471 race xrun increments were in intervals exceeding the main CPU budget. A full initial queue still cannot cover the measured wall schedule. The offline watcher now adds `write-gaps-v1.json` for short profiles.

**23 December:** [DTM `011249`](stage-6-2026-12-22.md#dtm-with-game-audio--23-december) failed three clean minutes with audio (92.42–95.39% PAL, 446–587 race xruns). [World Tour `024219`](stage-6-2026-12-22.md#world-tour-with-game-audio--23-december) failed at 67.67–69.78% NTSC, 4,099–4,258 xruns. Use `toca_demand.py --series` for the CPU, sound and raster joins. Focus on the opening and `[10800,11300)` in DTM; in World Tour include the repeatable `[5500,5900)` slowdown and the variable `[6100,6300)` and `[8000,8300)` sections.

**[DTM stream `030751`](stage-6-2026-12-22.md#dtm-stream-decision) rejected.** Clean paired speed gains +2.915%, +6.632%, −1.663%. The late window improved in all three pairs, but `035258` lost time at the opening and again at `[9500,10100)`. Preserve the stock serial control. DTM split `015426` and UNPACK `021152` stopped before A/B. Both leaf and matrix passed their separate Android standalone differentials. Compare `--place`, `--split`, `--unpack`, World Tour `--stream`, `--leaf`, `--matrix`, `--path1` and `--burst` on [independent controls](stage-6-2026-12-22.md#serial-cpu-experiments). Use `toca_hotspots.py --series` for field-aligned diagnostics and `toca_queue.py` for fresh serial series. `--samples` and `toca_dispatch.py` cannot promote an optimization.

**[CPU samples `035801` / `041244`](stage-6-2026-12-22.md#android-cpu-samples):** `CF97…` leads DTM VU1 hits at the opening; `C25C…` leads late. World Tour VU0 `3C0F…` had 1,739 producer samples, more than any individual VU1 program. Keep 20,552 / 26,302 overruns separate. All 902 unmapped hits are in PLT stubs. The [queue replay](stage-6-2026-12-22.md#audio-supply-at-field-boundaries) rules out initial depth alone as the remedy. [Standalone Android checks](stage-6-2026-12-22.md#sampled-vu1-transforms) passed for both clip, reciprocal and cleanup objects and World Tour ESUM. The [VU0 shadow](stage-6-2026-12-22.md#world-tour-vu0-corners) uses `box.bin`, not the VU1 corpus.

**[Single-kick controls](stage-6-2026-12-22.md#single-kick-leaf-trials):** DTM `043026` stopped before A/B at 7.476% noise. Use `toca_hotspots.py --noise` for rejected A/A series. Reject World Tour `045942`: 2.703% median gain versus 5% required and 2.632% saving below 3.180% noise. The VU0 box device differential passed. Verify `toca_leaf_device.py osc --esum --audit` against the [timed ESUM object](stage-6-2026-12-22.md#world-tour-timed-sums) before live testing.

**Fresh trials:** DTM [placement `055003`](stage-6-2026-12-22.md#producer-placement) failed to prove residency. Use `--place` v2 and inspect `affinity-v2` in `timing.log`. [Group `060831`](stage-6-2026-12-22.md#grouped-render-publication) stopped on the host before A/A. Preserve its rejection and use `group-2.log` for the restart. Check [role](stage-6-2026-12-22.md#serial-role-checks), [RAM](stage-6-2026-12-22.md#sampled-ee-memory-paths), [hints and external samples](stage-6-2026-12-22.md#scheduling-and-external-samples) independently. Inspect phone-slot users and per-APK logs before scheduling; Python processes reading stdin can also own the lock.

Linux matched both [1,200-second steering tapes](stage-6-2026-12-22.md#longer-grids). For endurance, use `--grid` and then `--twenty-from` with a passing local grid receipt. The original World Tour and DTM minute receipts are not grid qualifications.

**Update · 21 December** · All nine private ARM64 builds have reached driving on a Xiaomi 13 Ultra (Adreno 740). None has passed the 20-minute gameplay test with steering and audio. [Stage 0](stage-0-2026-12-21.md) established a fixed steering route and clean timing reference. [Stage 1](stage-1-2026-12-21.md#bounds) measured waits and conditional CPU demand. [Stage 2](stage-2-2026-12-21.md#architecture-decision) retained the local renderer: all 416 local pictures matched, while ARMSX2 Vulkan diverged in all four captures. [Stage 3A](stage-3a-2026-12-21.md#live-steering) passed on TOCA 2: 45.39 → 29.01 ms/field. [TOCA 3 steering](stage-3b-2026-12-21.md#world-tour-clean-pairs) passed the mode 12 timing gate: 48.71 → 32.46 ms/field with the original VU archive. Keep the P/Q correction on its own matched series. Use `wrc-rally-evolved/android` as the active source tree and an isolated WSL stage for builds.

**Latest Hockenheim control:** [mode 43, `194402`](stage-3a-2026-12-21.md#feedback-steering-decision), `d7316806e808`. Compared with 26, 21.15411 → 19.98143 ms/field, 5.85367% speed gain, 100.093% PAL with steering without audio. Compare combinations against 43. Keep 26 for independent trials and 12 for the shared revision comparison. [Foreground and distance](stage-6-2026-12-22.md) tracks real SPU2 supply and the separate one-minute recordings. Preserve `203211` for GS verification; never reuse incomplete foreground trials.

**Latest corrected World Tour control:** [mode 47, `135034` / `135921`](stage-3b-2026-12-21.md#mode-47-steering-decision), `d4f943bfc988`. Compared with 15 on `063549`, 25.34236 → 24.18922 ms/field, 5.05462% median speed gain, 68.90121% of NTSC without audio and 7.52255 ms still required. Main CPU still exceeds budget by 1.33633 ms. Keep both PGS1 windows, the 5534 diagnostic and the corrected scalar VU archive together. Mode 36 gained 2.606% against a required 5%; test 61 directly against 47. Finish independent 39/42/45/50/52/54/56 trials against 15. After the 42 verdict test joined uploads on top of 47 against 47 itself.

**Next comparisons:** [whole uploads and decoded feedback](stage-3a-2026-12-21.md#whole-uploads-and-decoded-feedback--2026-12-21) passed the within-Mesa comparisons on both games. Use the matched v5/v6 archives and [World Tour controls](stage-3b-2026-12-21.md#matched-upload-and-feedback-controls). The [turn and sound probes](stage-3a-2026-12-21.md#turn-and-sound-controls) address local stalls that survive normalizing the average game speed. Keep separate evidence for steering, actual SPU2 output, display timestamps and continuous driving.

**Stage 3B accepted.** The [same-revision Hockenheim repeat](stage-3b-2026-12-21.md#same-revision-hockenheim-repeat) passed: 45.40 → 29.26 ms, 35.55% paired savings against 0.35% noise. The [mode 12 budgets](stage-3b-2026-12-21.md#shared-renderer-budget) describe the original shared experiment. [Corrected P/Q](stage-3b-2026-12-21.md#corrected-lighting-and-graphics) changes the lighting: use `063235` for attribution, `063549` for steering and `063753` / `064220` for graphics. Keep the timing probes separate from the audio and sustained driving tests. [Stage 4](stage-4-2026-12-21.md) uses the WRC-specific runtime.

The [corrected steering comparison](stage-3b-2026-12-21.md#corrected-world-tour-clean-pairs) `064721` passed at 48.38 → 32.39 ms/field, 33.04% paired savings, 0.87% noise. Use that comparison with corrected VU experiments. [Sega Z24](stage-5b-2026-12-21.md) uses separate captures for 10800 and 11020.

After each large series, check disk use on Windows and inside WSL. Retire temporary object trees and redundant build copies only after verifying the retained binaries. Keep capture digests, raw inputs, acceptance evidence and private replays. The retired external runner build uses `runner-libs/sha256.json` and the two matching shared libraries in staging. Reinstall NDK r29 (`29.0.14206865`) for a fresh external or standalone Vulkan build. The active pilot still uses r27c.

Start with [the device procedure](VULKAN.md), [pilot setup](README.md) and [the measured comparison](android-raster-2026-12-20.csv). The [timeline](android-blocks-2026-12-20.csv) shows why a single average hides severe stalls. Read [the geometry report](android-wrc-native-geometry-2026-12-20.md) before touching WRC. `ps2-qa/android` is a historical copy. Changes do not propagate between copies.

## How to read the numbers

A field advances one tick of the guest video clock. Different games can display a new image every one or two fields. Timing is in milliseconds per field at the game's native internal scale. PAL requires 50 ticks/s (20 ms), NTSC approximately 60 (16.67 ms). Dropping below those rates slows simulation and depletes audio buffers. Running a PAL game at 40 ticks/s still gives only 80% speed. Count unique pictures separately before proposing frame interpolation.

Use the [adaptive decision](rig_report.py) for each incremental change. Minimum median paired speed gain: 5% below 70% of target, 2% from 70% to below 90%, 1% at 90% or higher. Choose the tier from paired A alone. Every pair must improve and median field-time savings must beat A/A noise. Preserve the existing accuracy, device and latency checks. Keep smaller repeatable gains for combined testing. Evaluate stage targets separately against the original stage control.

Use [android-rgb-v2](android_rgb.py) on native display RGB and [proven CT32 buffers](ordered_rgb.hpp). At most 1% of pixels in each image may differ by ≥20 in any channel. Do not pool fields or pages. Keep alpha, Z, CLUT, other storage and guest responses exact. The [thermal gate](ordered_live.py) requires three readings ≤37.7 °C, or ≤36.2 °C on cooled retries, and ≤38.0 °C at launch. `164813` lost both CPU ceilings at 37.4 °C. Recheck the [headless evidence](gs_screen_audit.py) before repeating all 14 steering trials.

The checkpoint tests drive with scripted input on an ImageReader surface. Their benchmark mode skips early rendering. Only the paced interval counts. Activity tests include a real surface and AAudio. Most routes accelerate without steering and eventually leave the road. CPU measurements are per thread and overlap. A ring wait means the producer ran out of free queue space. A present wait can include prior GPU work. A download wait includes dependencies. None of these identifies an individual slow shader. GPU timestamp averages refer to sampled passes, and serialized diagnostic traces perturb timing. Do not add these columns.

| Pilot and test | Fields | Fields/s | Wall ms | Main / render CPU ms | Observed pressure | Speed needed |
|---|---|---:|---:|---:|---|---:|
| WRC 201338, experimental coverage | 14300–14500 | 14.10 | 70.90 | 22.19 / 19.80 | Geometry uploads and raster work after VU offload | 3.55× |
| Sega 115258, full quality | 10000–11200 | 19.02 | 52.58 | 22.02 / 9.69 | 30.48 ms waiting on depth | 3.15× |
| RRE 144707, full rate | 6300–7000 | 20.28 | 49.32 | 21.81 / 13.44 | 27.22 ms present | 2.96× |
| TOCA 2 144446, full rate | 6400–7200 | 22.66 | 44.14 | 19.76 / 13.44 | 23.29 ms ring full | 2.21× |
| TOCA 3 144225, full rate | 5500–6200 | 22.22 | 45.00 | 20.79 / 14.28 | 24.14 ms ring full | 2.70× |

These are individual recorded runs selected to expose the bottleneck, not guarantees. IDs are local clock suffixes in `local/android/run-20261220-HHMMSS` or `screen-20261220-HHMMSS`. Recheck the same inputs three times in alternating order and record thermal state, power mode, clock frequencies, OS, driver and surface dimensions before promoting a change.

## What is running

1. A desktop build prepares EE code and recorded VU programs for ARM64. The Android app has no desktop compiler. A runtime fallback handles certain misses. A boot with zero error messages can still have no useful geometry.
2. [Pilot.java](Pilot.java) owns surface lifetime, disc selection and touch. [game.cpp](game.cpp) connects guest timing, Android input, the graphics worker and AAudio. Preserve the Java package and local signing identity for upgrades. The touch bridge is covered by host tests. On-device full race control, suspend, restoration and saving remain acceptance tasks.
3. The current Vulkan route runs a GS-compatible compute rasterizer through wgpu-native. It still produces and consumes guest packets, bins triangles and emulates PS2 blending, color/depth masks, sampling and feedback. Executing compute on a GPU does not remove that work. The original software route is useful for comparisons.
4. The common backend and the WRC overlay have different ABIs. The common build uses MOBILE32 for 32-bit color with Z24 or Z32. WRC can select a separate NATIVE32 triangle pipeline. Never transplant the triangle-only assumptions to a mixed sprite batch. Optimized raster, VU worker and submission experiments are independent. Confirm actual use in logs.
5. The shader and decoded-texture caches reduce repeated setup or texture preparation. A high hit rate cannot eliminate the cost of drawing each visible surface, reconstructing a GS packet or stalling for the guest to read it back.

## WRC Rally Evolved

* The plain fallback stalled in syscall 0x83 at 003E8BC4. Use the eight prepared EE windows, deferred XGKICK and matching WRC runtime. With the common runtime only 17 shapes appeared by field 500, versus 27,283 with the overlay. See [the prepared probe](pilot-prepared-2026-12-19.jsonl).
* On the same build the full-rate 32-bit shader raised the moving result from 10.77 to 13.50 fields/s. Queue waits fell from 47.31 to 29.46 ms. The packed strip path, indexed texture planning and dispatch lookup plus VU worker reduced CPU time. In 161259 main and render CPU were 25.36 and 21.83 ms, versus 46.05 and 37.13 in 143543. Wall time remained around 74 ms.
* [The native strip implementation](wrc_strip.hpp) fully replaces one hot VU1 program on eligible calls. At the last phone counter boundary 2 million shadow comparisons agreed on registers, memory at kick, post-call memory, target and hop. The cache reused 99.41% of those inputs. The camera, lights, projection and trailing speculative loads still run. The live test reached 13.49 fields/s on the same route as the translated 13.46. Unrelated programs and downstream GS work remain.
* [The last coverage trial](strip_span.hpp) rejects tiny triangles that cannot reach a sample. It also enables native tile bounds. At the same 46,226,563 input shapes it rejected 12,205,528 versus 9,667,213 previously. Three RGB checkpoints were exact. 14.10 versus 13.49 fields/s is a single pair with two changes. Separate their effects before adoption. The lane regrouping shader reached 9.96 despite matching all three images. Keep it off.
* Heavy scenes still send around 8–10 MiB per field and hundreds of compute dispatches. A real foreground run 195946 with the replacement before coverage took 74.69 ms/field and counted 512 AAudio xruns over 200 moving fields. An xrun count does not equal a count of audible clicks. The car then stops off-road. The earlier merged-order and alpha-discard trials produced severe visual differences. [Recorded rejections](android-wrc-pipeline-2026-12-20.md) matter when redesigning the renderer.
* The [omission checks](stage-4-2026-12-21.md#visible-contribution) ruled out the road-only classification. Test direct compact transport and ordered color/Z with both camera controls. The [upload-ring experiment](stage-4-2026-12-21.md#upload-ring-eviction) isolates false evictions on the same raster path. Count through-consumer GPU time, host preparation, submitted bytes and clean race speed separately.

## Sega Rally 2006

A serialized trace (105811) attributed 32.94 of 36.08 ms of measured GPU operations per field to rasterization. The three largest groups took 16.95, 6.53 and 3.29 ms. Only 48 bytes of 4×4 Z24 depth data are required in the slow window. Combining the three partial reads into a single snapshot cut waiting from 49.75 to 30.48 ms in the early pair. The guest still waits for the draws producing those bytes. In 10800–10900 the waits reach 47–48 ms. Screen run 115643 averaged 20.84, fell to 11.75 in that block and counted 2,300 xruns across the route. Full-rate mobile shading in 143907 regressed to 16.86. A separate VU thread did not solve this.

Start with an eight-field trace inside that slow block. List the last writer to each of the 16 depth values and identify whether unrelated color passes can stay queued. Try an early ordered fence after the last required writer. Check all 48 bytes, split reads, cursor advancement, transfer invalidation and animated occluders against the reference. Do not substitute previous-field depth. CPU work above 16.67 ms remains even after the read is shortened.

## R: Racing Evolution

[Motegi `111056`](stage-5a-2026-12-21.md#decision-and-stage-1-return) passed the 52-process matrix audit. Offscreen clean medians were 49.19/49.15 ms at caps 1/2, with a two-second final drain. All six offscreen profiles measured 42 GPU pictures pending. Keep the presentation control and return to Stage 1 with `motegi_floor.py`. Physical display timing remains open: all 120 SurfaceFlinger histories gave a refresh period only. SurfaceView with audio still gained 1,371–1,382 xruns per clean interval.

## TOCA Race Driver 2

Hockenheim ran on the phone. The original software sample was 3.17 fields/s. The Vulkan control reached 22.04. A quarter-rate trial reached 23.30 and softened the car. The full-rate result was 22.66, with the CPU nearly at the whole 20 ms budget. There were 92 interpreted VU1 calls in the timed interval. The final car was stationary, and 3.20% of pixels at field 7199 differed by over 16 channel levels from control. For steering tests use the [December 21 Free Race baseline](stage-0-2026-12-21.md#clean-hockenheim) instead: six clean runs at a median 21.96 fields/s on ImageReader without audio, slowest common window 8700–8800. Attribute full-ring intervals to primitive and texture upload bursts. Compare material IDs and replay identical commands before attributing the visible changes to the shader.

## TOCA Race Driver 3

Oschersleben reached driving, including grass. The original software sample was 2.89 fields/s. Vulkan control reached 21.90. The optimized full-rate path reached 22.22 and its slowest 100 fields ran at 18.42. The quarter-rate trial broke a road line. Two controls already differed on the car, with 3.37% of pixels above the 16-level threshold at 6199. The on/off comparison showed 3.94%. Do not certify image parity. Trace the 912 interpreted VU1 calls, prepare missing programs from the matching disc and verify dispatch. Compare identical draw streams for paint and reflections. A faster VU producer alone can increase queue pressure.

## Tokyo Xtreme Racer series

The four [guarded cold pairs](stage-5c-2026-12-21.md#what-the-controls-establish) reached steering, replay and the menu on desktop with no EE or VU1 interpreter calls. The [first ARM64 routes](stage-5c-2026-12-21.md#first-phone-routes) matched the desktop guest clock endpoints with zero interpreter counts. All 150 native RGB comparisons passed, including 25 recovered Drift pictures. Racer 3 `161000` failed the graphics totals and acquisition checks; verify the [joined FIFO build](tokyo_racer.py) separately.

| Title | Desktop cold pair · fields / exact pictures | Android moving interval |
|---|---|---|
| Zero | `082737` / `083011` · 20,000 / 33 | `[12600,13200)` |
| Drift 2 | `083237` / `083613` · 30,000 / 43 | `[9400,10300)` |
| Drift | `082002` / `082313` · 18,200 / 25 | `[7800,8400)` |
| Racer 3 | `083721` / `084057` · 25,700 / 49 | `[17200,18100)` |

Use the [disc selector](tokyo.py) and compare the entire cached ELF. Some discs share a boot program. Use [two full phone runs and six separate profiles](tokyo_series.py) per game; compare native RGB at the same field.

## Resuming work locally

* Use the native Linux staging directory under `$HOME` in WSL. Host tests use `$HOME/ps2-android/test-pad.so`. Preserve the staged runtimes, local signing material, private recordings, checkpoints and generated per-disc inputs. Do not rerun prepare.sh into a populated directory. Use a fresh private directory for a new build, as described in [README](README.md) and [VULKAN](VULKAN.md). The tree used Android NDK r27c, clang++-18 for host checks, SDK tools, JDK, CMake and Ninja. Source-only checkout requires local preparation. No SDK, key or game data is embedded in Git.
* Pass `--adb <path-to-adb> --port 5038` to device commands for the current host USB setup. Serialize complete phone experiments, including install and restore, using the [device slot](device_slot.py) at the outer CLI. Keep saves intact. For the [Motegi surface matrix](stage-5a-2026-12-21.md) check the keyguard as well as wakefulness.
* The app IDs use `org.pipeknight.<game>.pilot`. The game keys are wrc, sega, rre, toca2, toca3, txrz, txrd2, txrd and txr3. Each repository stores private builds in `local/android/`. Keep the corresponding ISO in the app's files directory or select the same uncompressed image on the phone. A different regional executable needs its own preparation. The install integrity digest does not restrict supported disc hashes.
* [The route file](pilot-routes.json) supplies the same scripted input. See [the timing parser](timing_report.py), [the wait parser](wait_report.py), [the comparison script](compare_mobile.py) and [the image comparator](compare_png.cpp). Checkpoint replay assumes the matching installation and state. If they change, regenerate the private reference before comparing.

From the existing WSL staging directory, set SRC to the synchronized Android source directory. The examples assume the sibling repositories are in place.

~~~bash
cd "$HOME/ps2-android"
SRC="$HOME/Decomps/wrc-rally-evolved/android"
PS2_TOUCH_TEST_LIB="$PWD/test-pad.so" python3 -B -m unittest discover -s "$SRC" -p 'test_*.py'
python3 -B "$SRC/check_native_kernel.py"
for backend in engine engine-wrc; do
  clang++-18 -std=c++20 -O2 -I"$backend/runtime/include" -I"$backend/runtime/src" \
    "$SRC/test_strip_span.cpp" -o "test-coverage-$backend" && "./test-coverage-$backend"
done
# This produces a private test package and requires local WRC VU recordings.
bash "$SRC/build-pilot-variant.sh" wrc kernel coverage
~~~

For the last experiment, install and compare the probe and restore the regular APK from the host. The checkpoint must already have been saved at 13900. Compare test-14000.png, test-14500.png and test-14599.png against run 162551. Never use an exclusion build as a speed result.

~~~text
python run_pilot.py wrc --install --worker --waits --fast-until 12900 --end-at 14600 --replay --native32 --geometry --kernel
python verify_install.py wrc --install
~~~

## Exit criteria before sharing a mobile build

1. Produce a personal build from an independently prepared disc with all runtime and generated inputs accounted for. Publish only original tools and game-free components. Keep the desktop CI matrix independent.
2. Repeat a moving, steered race three times cold and three times warm, then drive continuously for 20 minutes under normal device cooling on SurfaceView with AAudio (60,000 PAL or 72,000 NTSC fields). Log process, main, render, GPU, queue stalls, AAudio deltas, unique images, guest speed, memory and temperature. Require 99.9–100.1% speed overall, 99–101% each minute, game-clock drift ≤0.1%, no unexplained pauses over 100 ms and no new xruns.
3. Validate multiple cameras, weather, car surfaces, road shadows, depth readbacks, transparency and menus. Check motion over consecutive frames. A few matching RGB images cannot establish temporal correctness.
4. Test multitouch and an external controller including partial throttle, braking and steering together. Pause, rotate, suspend, resume, finish, save and reload after a cold start using an isolated card. Recheck updates with preserved data.
5. Verify another GPU family and a second supported executable per game before making compatibility claims. Keep unknown devices on the safe fallback. The main open risk is the amount of work performed per field, even when shader and geometry caches are warm.
