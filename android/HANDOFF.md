# Android engineering handoff · 20 December 2026

**Status** · Five private ARM64 builds have reached driving scenes on a Xiaomi 13 Ultra (Adreno 740). Four Tokyo builds have desktop translation probes only. None of the nine has passed mobile gameplay acceptance. Android work is paused here for the owner. Desktop releases and save formats are unchanged.

Start with [the device procedure](VULKAN.md), [pilot setup](README.md) and [the measured comparison](android-raster-2026-12-20.csv). The [timeline](android-blocks-2026-12-20.csv) shows why a single average hides severe stalls. Read [the geometry report](android-wrc-native-geometry-2026-12-20.md) before touching WRC. The repository copy lives in `wrc-rally-evolved/android`. The workspace used `ps2-qa/android` beside all nine game repositories. Both paths have the same depth. Pick one source tree for each experiment. Changes do not propagate between copies.

## How to read the numbers

A field advances one tick of the guest video clock. Different games can display a new image every one or two fields. Timing is in milliseconds per field at the game's native internal scale. PAL requires 50 ticks/s (20 ms), NTSC approximately 60 (16.67 ms). Dropping below those rates slows simulation and depletes audio buffers. Running a PAL game at 40 ticks/s still gives only 80% speed. Count unique pictures separately before proposing frame interpolation.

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
* Next experiment — intercept one verified static road material before the GS packet round trip. Keep indexed geometry and decoded textures resident, update transforms and the small draw state only, then use an ordered hardware pass. Preserve the CPU-visible postconditions of the original program. Retain the old path for framebuffer feedback, conditional alpha writes, uncertain depth and unknown programs. Compare the full depth and color outputs before subsequent passes consume them. Count bytes and timed GPU work per field alongside main-thread CPU. Reject a faster result that loses road shadows or changes the car's trajectory.

## Sega Rally 2006

A serialized trace (105811) attributed 32.94 of 36.08 ms of measured GPU operations per field to rasterization. The three largest groups took 16.95, 6.53 and 3.29 ms. Only 48 bytes of 4×4 Z24 depth data are required in the slow window. Combining the three partial reads into a single snapshot cut waiting from 49.75 to 30.48 ms in the early pair. The guest still waits for the draws producing those bytes. In 10800–10900 the waits reach 47–48 ms. Screen run 115643 averaged 20.84, fell to 11.75 in that block and counted 2,300 xruns across the route. Full-rate mobile shading in 143907 regressed to 16.86. A separate VU thread did not solve this.

Start with an eight-field trace inside that slow block. List the last writer to each of the 16 depth values and identify whether unrelated color passes can stay queued. Try an early ordered fence after the last required writer. Check all 48 bytes, split reads, cursor advancement, transfer invalidation and animated occluders against the reference. Do not substitute previous-field depth. CPU work above 16.67 ms remains even after the read is shortened.

## R: Racing Evolution

Motegi reached the start and acceleration. The software sample ran at 2.34 fields/s. Full-rate Vulkan ranged around 20.17–20.28. A submission thread alone reached 20.30 and left 28.61 ms of present wait. Three checkpoints at 6000, 6500 and 6999 matched. Profile the acquire fence, last producer, submission and SurfaceFlinger handoff on one timeline. Compare matched sizes on ImageReader and SurfaceView. Bound the outstanding frame count and test input latency, rotation, pause and surface destruction. Avoid unbounded queuing. Verify actual motion and race clocks separately from field cadence.

## TOCA Race Driver 2

Hockenheim ran on the phone. The original software sample was 3.17 fields/s. The Vulkan control reached 22.04. A quarter-rate trial reached 23.30 and softened the car. The full-rate result was 22.66, with the CPU nearly at the whole 20 ms budget. There were 92 interpreted VU1 calls in the timed interval. The final car was stationary, and 3.20% of pixels at field 7199 differed by over 16 channel levels from control. Record a steering route that stays on the asphalt. Attribute full-ring intervals to primitive and texture upload bursts. Compare material IDs and replay identical commands before attributing the visible changes to the shader.

## TOCA Race Driver 3

Oschersleben reached driving, including grass. The original software sample was 2.89 fields/s. Vulkan control reached 21.90. The optimized full-rate path reached 22.22 and its slowest 100 fields ran at 18.42. The quarter-rate trial broke a road line. Two controls already differed on the car, with 3.37% of pixels above the 16-level threshold at 6199. The on/off comparison showed 3.94%. Do not certify image parity. Trace the 912 interpreted VU1 calls, prepare missing programs from the matching disc and verify dispatch. Compare identical draw streams for paint and reflections. A faster VU producer alone can increase queue pressure.

## Tokyo Xtreme Racer series

No measured phone cost or Android race is available for any of the four. The [desktop coverage](pilot-coverage-2026-12-19.jsonl) and [diagnostic interpreter](pilot-fallback-2026-12-19.jsonl) records cover only 600 boot fields. Distinct fallback counting saturates at 128.

| Title | Desktop observation | First engineering task |
|---|---|---|
| Zero | English core passed the baseline with 965 shapes | Verify the actual core selected by the disc inspector. The launcher alone previously led to a blank screen. |
| Racer 3 | First missing EE entry 00330700, at least 128 fallback entries, 130,200 shapes | Capture the missing modules across garage and highway transitions, then verify VU1 coverage. |
| Drift | 003B2400, 120 fallback entries, 57,200 shapes | Prepare matching offline windows and test garage, first race and replay. |
| Drift 2 | 003E0C00, 23 fallback entries, 69,141 shapes | Select the English core. The selector alone looped. Check tree alpha and road edges after boot. |

Do not choose a core by serial alone. Some discs share a boot program. Inspect the executable and data layout, and invalidate prepared code when the actual executable changes. Add a route and app identity per title before using the five-game harness. Passing a desktop fallback does not establish ARM64 correctness.

## Resuming work locally

* The existing staging root is `/root/ps2-android` in WSL. Preserve the staged runtimes, local signing material, private recordings, the WRC checkpoint and the generated per-disc inputs. Do not rerun prepare.sh into this populated directory. Use a fresh private directory for a new build, as described in [README](README.md) and [VULKAN](VULKAN.md). The tree used Android NDK r27c, clang++-18 for host checks, SDK tools, JDK, CMake and Ninja. Source-only checkout requires local preparation. No SDK, key or game data is embedded in Git.
* Run the device scripts from the Android source directory on the host. The last setup used a USB ADB device and port 5041. Pass `--adb <path-to-adb> --port 5041` to each Python device command with that setup. Close the other pilots before testing. The regular WRC APK was restored and its digest and original icon verified after the last experiment. The specialized APK is separate. Do not overwrite or clear a player's saves.
* The app IDs use `org.pipeknight.<game>.pilot`. The current game keys are wrc, sega, rre, toca2 and toca3. Each repository stores its private build in `local/android/<game>-vk-arm64.apk`. Keep the corresponding ISO in the app's files directory or select the same uncompressed image on the phone. A different regional executable needs its own preparation. The install integrity digest does not restrict supported disc hashes.
* [The route file](pilot-routes.json) supplies the same scripted input. See [the timing parser](timing_report.py), [the wait parser](wait_report.py), [the comparison script](compare_mobile.py) and [the image comparator](compare_png.cpp). Checkpoint replay assumes the matching installation and state. If they change, regenerate the private reference before comparing.

From the existing WSL staging directory, set SRC to the Android source directory you intend to use. The original workspace root is /mnt/c/Dev/Decomps. The paths in the examples assume the sibling repositories are in place.

~~~bash
cd /root/ps2-android
SRC=/mnt/c/Dev/Decomps/wrc-rally-evolved/android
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
2. Repeat a moving, steered race three times cold and warm, then run for at least 15 minutes under normal device cooling. Log process, main, render, GPU, queue stalls, AAudio deltas, unique images, guest speed, memory and temperature. Compare reference clocks, input and physics. Require sustained guest timing without repeated audio starvation.
3. Validate multiple cameras, weather, car surfaces, road shadows, depth readbacks, transparency and menus. Check motion over consecutive frames. A few matching RGB images cannot establish temporal correctness.
4. Test multitouch and an external controller including partial throttle, braking and steering together. Pause, rotate, suspend, resume, finish, save and reload after a cold start using an isolated card. Recheck updates with preserved data.
5. Verify another GPU family and a second supported executable per game before making compatibility claims. Keep unknown devices on the safe fallback. The main open risk is the amount of work performed per field, even when shader and geometry caches are warm.
