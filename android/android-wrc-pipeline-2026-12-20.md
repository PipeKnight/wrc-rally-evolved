# Android WRC pipeline and cache experiments • 20 December 2026

Follow-up with full VU1 strip replacement, differential checks and device timings in [the native geometry pilot](android-wrc-native-geometry-2026-12-20.md).

This extends [the architecture review](android-architecture-2026-12-20.md). Local pilot on Xiaomi 13 Ultra / Adreno 740, PAL WRC, 1×. No release. WRC still needs 20 ms per guest field. Gameplay performance has **not** passed.

## Measurement

Compare the same scripted drive, fields 14300–14500, before the car comes to a stop off-road. The camera, pad timeline, local disc and 640×480 test surface stay fixed. A pass has to match the reference at fields 14000, 14500 and 14599. The interval is short, with no audio playback in the instrumented runner. CPU times overlap. These are rates of guest fields, not independent images or the results of a complete rally. IDs below are the local time suffixes of private runs on 2026-12-20.

| Run | Variant | Fields/s | Main CPU ms | Render CPU ms | Result |
|---|---|---:|---:|---:|---|
| 143543 | Original native32 compute | 13.50 | 46.05 | 37.13 | Reference |
| 155449 | Packed strips | 13.58 | 46.25 | 34.24 | All three images exact |
| 155833 | Strips, indexed texture planning and dispatch | 13.29 | 36.71 | 24.93 | All three images exact |
| 160659 | Save benchmark state at field 13900 | 13.37 | 37.59 | 26.00 | Baseline for replay |
| 161029 | Load that state on a new process | 13.51 | 37.58 | 26.22 | All three match 160659 exactly |
| 161259 | Same replay with VU worker | 13.39 | 25.36 | 21.83 | All three match 143543 exactly |
| 154424 | Existing hardware route | 8.68 | 37.67 | 32.15 | Most Z32 draws fell back |
| 160200 | Normalized Z32 hardware trial | 8.35 | 45.66 | 58.36 | Expensive overlap checks, inexact depth |
| 161505 | Z32 with vertex alpha ranges and VU worker | 8.52 | 28.16 | 58.46 | Only 3.05 M of 20.12 M considered shapes passed early |
| 161142 | Unsafe merged ordering, diagnostic | — | — | — | Rejected, 13.21% over 16 at 14500 |
| 161651 | Simplified alpha discard, diagnostic | — | — | — | Rejected, 3.23% over 16 at 14599 |

## Why the current ceiling is low

* Run 154051 deliberately excludes part of the work. On adjacent 100-field intervals the guest takes 36.84 ms with XGKICK delivery removed, then 28.52 ms with VU1 skipped. These are destructive diagnostics in a disposable process without a player card. The game state and scene can change. They are neither valid speed results nor a theoretical bound on the redesigned code.
* On-CPU sampling in 155036 attributed 32.21% of 2,130 main thread samples to loaded_at and 28.42% of 1,608 render samples to plan_decodes. The first lookup repeated full validation even for an already registered instance whose result would be ignored. Check membership first, retain the original in-place and new-module checks. The second repeatedly scanned the same batch. The [index](mobile_decode.hpp) compares all eight setup words and the format bit after probing. It holds no persistent texture references. It clears on each batch, and failed allocations never enter the index.
* In the 20-field observation window before launch, 6,687,870 of 7,841,429 GIF quadwords were in candidate ST / RGBAQ / XYZ2 strips. The [strip path](strip_span.hpp) decodes blocks of 32 vertices and carries the preceding two through block boundaries. It preserves suppressed kicks and GS register tails. Only a definitely empty sample box at 1× is discarded. Other formats, partial runs, active tracing, alternate scales and CPU rasterization retain the usual route.
* On the replay with the VU worker, the GPU submission and presentation path still blocks progress. One 100-vblank reporting window spent 53.6 ms per vblank in present, including backpressure. That time is not a GPU execution timestamp.
* The original hardware trial sent only 20,244 shapes to hardware over the full run. The [Z32 experiment](mobile_depth.py) sends 64.70 M of 82.31 M to hardware, while preserving the original 16/24-bit mapping. 32-bit integer depth is not lossless in D32Float. The new path issued 14.79 M draws including 6.70 M ordering cuts. A common alpha test passes at 105 and writes only the frame buffer on failure. Removing the second pass changes the picture. Keep the hardware route experimental.

## What is actually reusable

Run 161941 compared source blocks at the VIF1 boundary with the first eligible transformed strip of a logical VU call. In a 20-field window there were 74,482 candidate submissions after warm-up. 9,945 had an exact match to an unambiguous source in the preceding field under this conservative key, with the same vertex count. ADC patterns matched in 9,906. Recovered UVs matched across the full strip in 9,926 at a tolerance of 0.00001, including 3,868 with matching connectivity and primitive blending disabled. Colors matched in 7,464. **No strip repeated every projected position.** This rules out caching the finished strip by the largest UNPACK payload alone. The key captures neither every source nor every transform. Blending disabled does not prove a surface opaque. No data from this audit is submitted for drawing.

The next replacement should use a verified object-space vertex stream, separate transform, lighting and clip inputs, and a persistent GPU mesh. Start with one non-feedback group. Check texture state, visibility, draw order, VU memory writes and post-call registers before enabling reuse. For alpha-tested passes the alternative must implement ordered color and conditional depth writes on the device. A solution that always draws the color pass and then the Z pass for the entire scene already failed.


## Pipeline warm-up and texture reuse on the phone

The hardware experiment stores the list of PSO descriptions seen at runtime in the app's private directory, separately from the interactive build. It asks the driver to build them before the benchmark on subsequent processes. This is a replay of keys, without serialized Vulkan driver binaries. The first run had no application list. OS and driver caches were left intact. Both runs use the same segments APK, Z32 trial, VU worker and input.

| Run | Initial list | Pipeline work | Pending routes | Fields/s | Worst block p95 ms |
|---|---:|---|---:|---:|---:|
| 162219 | 0 | 21 created in background | 18,038 | 8.40 | 167.17 |
| 162407 | 21 | 2,609.5 ms up front | 0 | 8.43 | 165.64 |

A pending route means an operation used the compute fallback while a specialized pipeline was still being built. Many operations contribute to a single field. The counter cannot measure visible hitches. All three images agreed between the two runs. Paying the full cost at startup bought no clear improvement in sustained rate. Keep this isolated from normal compute mode. If hardware drawing becomes viable, prefetch high-frequency entries during loading and track the first-use latency, time to the menu and memory cost. Never transfer driver blobs blindly between devices.

The following tests use the faster native32 compute path with the geometry worker. The decoded texture cache is in memory and reused across batches. The budget excludes a separate 16 MiB transient area. The interval for the cache counters covers the 300 fields ending at 14400, distinct from the 200-field timing interval. The two A runs use one APK and B uses a separate build with the budget adjustable at device creation. It checks the device's buffer and storage binding limits before requesting 64 MiB.

| Run | Build | Budget MiB | Hits | Evictions | Fields/s | Worst block p95 ms |
|---|---|---:|---:|---:|---:|---:|
| 162551 | A | 32 | 88.7% | 14,740 | 13.48 | 79.41 |
| 162717 | A | Off | — | 0 | 9.58 | 109.99 |
| 163135 | B | 64 | 90.5% | 9,682 | 13.50 | 79.39 |
| 163259 | B | 32 | 88.7% | 14,740 | 13.46 | 79.96 |
| 163408 | B | 16 | 78.7% | 38,500 | 13.26 | 80.72 |
| 163522 | B | Off | — | 0 | 9.59 | 109.68 |

Every image from these variants matched A at 32 MiB. On B with cache off, 261,808 transient images were decoded, versus 9,378 at 32 MiB. The sampled GPU pass averaged 11.88 vs 6.70 ms on the same input (100 samples out of 801 passes, not a sum over the frame). Reusing decoded textures already pays for itself. Leave the default alone. Doubling the budget to 64 MiB changed the rate by only 0.3% in this single comparison. The 16 MiB setting saved memory with 70 allocation refusals handled by the fallback. No recommendation for low-RAM devices until longer runs test other games and camera changes.

## Reproducing the trials

In the prepared private Linux build directory use the shared script with the Android source root. The script does not overwrite the regular APK. Keep the same disc, compiled guest, pad script and state layout across repeats. Invalidate the versioned pilot state if any of them change. The state is local and disposable. The private checkpoint harness does not mount a player card.

```sh
bash "$src/build-pilot-variant.sh" wrc replay
bash "$src/build-pilot-variant.sh" wrc segments audit
bash "$src/build-pilot-variant.sh" wrc source
```

From this directory on the ADB host, append the explicit ADB path and port as needed. Run each APK once with installation, then omit that option on subsequent launches of the same APK. The first run without a checkpoint must reach field 13900. Do not mix the hardware and compute results.

```sh
python run_pilot.py wrc --install --worker --waits --fast-until 12900 --end-at 14600 --replay --geometry --native32 --texture-cache default
python run_pilot.py wrc --worker --waits --fast-until 12900 --end-at 14600 --replay --geometry --native32 --texture-cache off
python run_pilot.py wrc --install --worker --waits --fast-until 12900 --end-at 14600 --replay --geometry --raster
python run_pilot.py wrc --install --worker --waits --fast-until 12900 --end-at 14600 --replay --native32 --sources
python verify_install.py wrc --install
```

For budget sweeps use `16`, `default` or `64` after `--texture-cache`. Check the emitted budget in runtime-waits.txt. Timings from runs instrumented with `--sources` do not qualify for performance claims.

## Object-space cache prototype

Run 163658 grouped the first eligible strip of each VU call. In the 19 measured fields after the initial sample, 62,730 packets at entry 1810 and 2,913 at 19a0 used V4-16 with four input words per output vertex. These counts are from layout groups with at least 25 packets each. Entry addresses are observations only. No game ID, executable address or disc fingerprint selects the decoder.

Runs 163959 and 164451 used the [layout audit](mobile_layout.hpp) over 20 fields. It tries four interpretations of two packed vectors per vertex, with either alternating vectors or separate planes. Use signed XYZ from one vector and the reference Q. Fit the projection of each strip on two thirds of the vertices and check the whole strip including the held-out third. Require less than two 12.4 fixed-point units per screen axis, a normalized W residual below 0.0001 and a nontrivial projected extent. Of 51,300 candidates with 12–64 vertices, 50,605 passed for the first alternating vector. None passed for the other three. This identifies a likely source layout. The audit still needs the reference output and does not prove a pre-VU transform, depth, clipping or exact pixel equivalence.

The [object store](mobile_geometry.hpp) retains signed XYZ, a constant W and ADC-aware triangle indices in immutable slots. Its open-addressed index checks the entire zero-initialized mesh on a hash match. A match can occur within the same field or across fields. Multiple instances are allowed. This is intentionally a different question from the conservative source audit above. A slot never substitutes for the attributes, texture state, transforms or VU side effects. An unsupported input or a full store always leaves the reference in control.

On the Xiaomi, run 164451 created 252 distinct meshes from 51,300 candidates, with 51,048 exact hits. In 48,707 cases the [device thread](mobile_geometry_gpu.hpp) had already queued the corresponding bytes. It sent 223,776 bytes in five writes to a 1,818,624-byte vertex/index buffer, with no capacity refusals. The buffer only lives during this diagnostic. Queueing is not a GPU completion fence. All three images matched 162551. Timing is excluded since the experiment still draws with the original code and measures the cache on top. The shared source variant also built against Sega Rally's backend. Its vertex layout and performance remain unverified.

Next, recover the original transform and the conditions controlling ADC from pre-call memory, without fitting to emitted vertices. Compare a separate draw with the original at identical inputs, including occluded triangles, cutouts, shadows and depth. Skip the original work only after a complete match including guest state. End-to-end acceptance needs a continuous live stage with sound, controls and elapsed game time checked against wall time.

## Predicting the transform before VU execution

In 165003 the [camera audit](mobile_camera.hpp) sampled one of every 53 candidate inputs. There were 968 varying-depth strips in the resulting sample. Direct multiplication by four consecutive vectors using unscaled integers gave no matrix with three or more matches. In 165226 the auxiliary search fitted a depth scale on two points and validated on the remaining points. Locations 149 and 312 in VU data memory shared the same scale of 1/4096. In 165535 the fixed scale predicted Q and XY for all 968 strips when allowed to search both register banks and choose based on reference output. One choice at TOP + 149 matched 945. This was discovery, with access to the oracle. The check concerns homogeneous W and screen X/Y. Actual GS Z requires a separate test.

The [independent predictor](mobile_project.hpp) now uses a single matrix supplied by a per-title adapter. Only the WRC pilot nominates TOP + 149. Projection of the largest eligible UNPACK begins at the VU call boundary, before any output packet is available. The comparison still needs an eligible original strip to determine whether the candidate covered the call. It cannot itself select work to bypass. Repeating the same input validates a hypothesis on this scene. Try a different stage, camera and weather to test generalization.

Run 165830 tested this predetermined rule across the entire window. It produced 51,280 finite, positive-W groups out of 51,300 candidates. Q agreed within a relative tolerance of 0.0001 and both screen coordinates within two fixed-point units for all vertices of 49,692 groups. Of the 51,300 groups, 47,106 also matched truncated X/Y exactly. For 41,024 the predicted Z multiplied by 16 and truncated was exact across the strip with the Q and screen tolerance in force. The latter count does not require bitwise X/Y equality. With an absolute Z tolerance below 2 the depth count reached 49,408. These are geometry diagnostics on the same recorded scene. No draw or timing improvement is attributed to this predictor.

The next step is to separate the failing VU programs and compare their unpack, multiply-add, reciprocal, clip and conversion rules. Do not select a matrix by comparing with the answer in live play. An eligible call also needs independently predicted connectivity, attributes, and post-call machine state. The original renderer remains authoritative. The source variant was built for WRC and Sega Rally. Other games require independent identification of the matrix slot.

## External examples

* [Unreal Engine for Android](https://dev.epicgames.com/documentation/unreal-engine/creating-bundled-pso-caches-for-android-in-unreal-engine) documents collecting graphics states and precompiling them, with a tradeoff in startup time.
* [Khronos, Vulkan pipeline management](https://docs.vulkan.org/samples/latest/samples/performance/pipeline_cache/README.html) measures pipeline recreation on a Mali device. That experiment uses a driver cache. Our WRC test replays descriptions.
* [Dolphin's performance guide](https://dolphin-emu.org/docs/guides/performance-guide/) describes background compilation with hybrid shaders and precompilation of previously seen variants.
* [PPSSPP graphics settings](https://www.ppsspp.org/docs/settings/graphics/) explains why caching transformed data requires renewed validation as the decoder improves.
