# How to speed up PS2 racing games on Android

**High priority · approved, pending:** [Port GT3 Revisited touch controls](backlog.md#high-priority-port-gt3-revisited-touch-controls). Track [delivery checks](backlog.md) separately from the performance stages below.

**Interactive builds, 23 December.** Both [personal ARM64 APKs](toca-mobile-2026-12-23.md#short-touch-routes-on-the-delivered-apks) reached the race on the Xiaomi 13 Ultra. In short, unsteered touch runs, TOCA 2 reached 92.90% PAL with 169 additional AAudio underruns and TOCA 3 reached 73.61% NTSC with 1,032. These 1,000-field samples are distinct from the steered pilot runs below. Both releases remain pending.

**23 December 2026.** All nine games have reached driving on the Xiaomi 13 Ultra. None has passed a continuous 20-minute Android race with steering and audio. [TOCA 2's three clean minutes with sound](stage-6-2026-12-22.md#dtm-with-game-audio--23-december) reached **92.42–95.39% PAL** with 446–587 underruns. The worst 100 fields consistently fell in `[10800,11300)`, where geometry traffic increases sharply. [TOCA 3 at Oschersleben](stage-6-2026-12-22.md#world-tour-with-game-audio--23-december) reached **67.67–69.78% NTSC** with 4,099–4,258 underruns. The producer took over 26 ms/field early in the race against a 16.67 ms budget. Compare the CPU changes independently on the same recorded inputs. Linux author and fixed replay matched both [20-minute routes](stage-6-2026-12-22.md#longer-grids): 23.65 km in DTM and 24.59 km in Clio Cup.

[Phone sampling](stage-6-2026-12-22.md#android-cpu-samples) identified different VU1 programs at the opening and in the late DTM slowdown. In World Tour, one VU0 program was sampled more often than any single VU1 program. The [clipping comparison](stage-6-2026-12-22.md#multi-kick-clipping) matched 9,103,683 packet submissions and the [VU0 comparison](stage-6-2026-12-22.md#world-tour-vu0-corners) matched 2,255,575 calls on Linux. Starting with a full [audio buffer](stage-6-2026-12-22.md#audio-supply-at-field-boundaries) cannot cover the measured slow sections. Measure each change on Android with the same steering and game audio before selecting it.

[The DTM leaf trial](stage-6-2026-12-22.md#single-kick-leaf-trials) stopped at 7.48% control noise. One 100-field block accounted for 1.23 seconds of the 4.72-second gap between identical runs. World Tour gained 2.70% against a 5% requirement; its median saving was below noise. Retain the stock control. The Android VU0 differential passed. Compare [serial role checks](stage-6-2026-12-22.md#serial-role-checks), [EE memory access](stage-6-2026-12-22.md#sampled-ee-memory-paths), [scheduling hints](stage-6-2026-12-22.md#scheduling-and-external-samples), [render queue batching](stage-6-2026-12-22.md#grouped-render-publication) and [World Tour timed sums](stage-6-2026-12-22.md#world-tour-timed-sums) independently. Keep the 5% noise limit even during late-stage tuning.

## Stage acceptance rules

**23 December, Android builds.** [Both CI jobs and the Android 11 file picker checks passed](toca-mobile-2026-12-23.md). On the Xiaomi, startup and return from Home with the **local EE translations and Vulkan** had zero observed missed frames and xruns through field 1,000. The same builds with software rendering had 715 / 265 xruns. Keep the interpreter previews, interactive translations and measured steering pilots separate. Both releases remain gated on the intended translated APKs.

**Next CPU trials.** [On-device isolated VU1 dispatch](stage-6-2026-12-22.md#sampled-vu1-transforms) gained 25.27% / 21.29% for cleanup, 13.83% / 11.31% for position and 1.17% / 1.72% for reciprocal. Fixed conversion matched all 8,915 / 8,530 standalone variants. The single-phone restart plan has 36 independent comparisons, diagnostics and grids plus one qualified DTM entry. Start with fresh World Tour cleanup, both external sample profiles and both position comparisons. Retain the original controls and nine reviewed rejection hashes.

**Audio.** Across [18 audible profiles](stage-6-2026-12-22.md#spu2-write-gaps-and-queue-depth), 466 of 471 underruns in the DTM cleanup profile and 4,088 of 4,222 in the World Tour entry profile coincided with fields over the main CPU budget. Neither recorded schedule could be covered by starting with the entire 5,772-frame buffer full. Target CPU cost at the late DTM turn and the World Tour opening before increasing latency.

**23 December, first accepted producer change.** [TOCA 2 cleanup `080301`](stage-6-2026-12-22.md#dtm-cleanup-decision) improved all three audible pairs (+5.076%, +2.064%, +5.349%). Median PAL speed reached **96.63%**, up from 91.85%; median underruns fell from 742 to 325. Use cleanup as the control for new combinations. Its best paired minute still had 3.059% drift and 282 underruns. Recheck `[9000,9300)` and `[10800,11300)`. By 29 December, decide the remaining independent producer trials on audible clean pairs. Qualify the two long grids separately by 5 January.

**The goal for each game** is to finish a race on Android with steering input and audio at the intended game speed, then confirm the result in a 20-minute run. Make the first architecture decision by the end of workweek 5 and validate the shared prototype on both TOCA games by the end of week 15. The clock starts on the first day of work on the test rig.

| Checklist | Acceptance target | Deadline from stage start | Decision, date and link to measurements |
|---|---|---|---|
| [0](#stage-0-checklist) | Reproducible run and performance baseline | 5 working days | OpenCode · started 2026-12-21 · due 2026-12-25 · **accepted 2026-12-21**, `6496af7ea4fd` · [baseline and evidence](stage-0-2026-12-21.md) |
| [1](#stage-1-checklist) | Measured CPU floor and breakdown of delays | 4–8 working days | OpenCode · started 2026-12-21 · due 2026-12-30 · **accepted 2026-12-21**, `9fab5e9b083c` / `4f4f02fdaac0` · [timeline and conditional bounds](stage-1-2026-12-21.md#bounds) |
| [2](#stage-2-checklist) | Architecture choice based on identical GS captures | 6–12 working days | OpenCode · started 2026-12-21 · due 2027-01-05 · **accepted 2026-12-21**, `f1b629c1aa20` / `aef65ad0f9c5` · [keep one local GS](stage-2-2026-12-21.md#architecture-decision) |
| [3A](#stage-3a-checklist) | In-race improvement in TOCA 2 | 3–6 weeks for the external GS, 4–8 for a custom path | OpenCode · started 2026-12-21 · due 2027-02-01 · **accepted 2026-12-21**, `a528a5158037` · [36.09165% live steering savings](stage-3a-2026-12-21.md#live-steering) |
| [3B](#stage-3b-checklist) | Reproduce the improvement in TOCA 3 | 1–2 weeks | OpenCode · started 2026-12-21 · due 2027-01-04 · **accepted 2026-12-21**, `d45094875985` / `7dcffbd5ddb9` · [retain mode 12 for both games](stage-3b-2026-12-21.md#shared-renderer-budget) |
| [4](#stage-4-checklist) | One class of WRC geometry | 4–8 weeks | OpenCode · started 2026-12-21 · classification due 2027-01-04 · decision due 2027-02-15 · [SS1 controls](stage-4-2026-12-21.md) · [reject road-only classification](stage-4-2026-12-21.md#visible-contribution) |
| [5A](#stage-5a-checklist) | Cause of RRE presentation latency | 3–7 working days | OpenCode · diagnosed 2026-12-21 · [Motegi 111056](stage-5a-2026-12-21.md#decision-and-stage-1-return) → Stage 1. Physical display timing open. |
| [5B](#stage-5b-checklist) | Faster, exact depth readback in Sega | 1–3 weeks | OpenCode · started 2026-12-21 · due 2027-01-11 · [Z24 transfer and consumer audit](stage-5b-2026-12-21.md) |
| [5C](#stage-5c-checklist) | Zero: first on-device profile | 1–3 weeks | OpenCode · started 2026-12-21 · due 2027-01-11 · [Zero](stage-5c-2026-12-21.md#zero) |
| [5C](#stage-5c-checklist) | Drift 2: first on-device profile | 1–3 weeks | OpenCode · started 2026-12-21 · due 2027-01-11 · [Drift 2](stage-5c-2026-12-21.md#drift-2) |
| [5C](#stage-5c-checklist) | Drift: first on-device profile | 1–3 weeks | OpenCode · started 2026-12-21 · due 2027-01-11 · [Drift](stage-5c-2026-12-21.md#drift) |
| [5C](#stage-5c-checklist) | Racer 3: first on-device profile | 1–3 weeks | OpenCode · started 2026-12-21 · due 2027-01-11 · [Racer 3](stage-5c-2026-12-21.md#racer-3) |
| [6](#stage-6-checklist) | Complete race and sustained performance test | 1–2 weeks per game | — |

**Advancement rule.** Before starting a stage, the developer enters their name, start date and a deadline within the specified range in the last column. On completion, record the decision, date, build ID and a link to the local report with the underlying measurements. Use a separate row per game for 5C and 6. The numerical thresholds are proposed acceptance criteria.

- **Accepted** — every item on the relevant checklist is complete. Proceed to the next stage. In Stages 1, 2 and 5A, a conclusive test that rules out a hypothesis can be a valid outcome.
- **Needs rework** — a measurement is missing, the result is not reproducible or a defect remains. Record the first failed item, the next test and the retest date. Reaching the deadline does not close the stage.
- **Branch rejected** — a valid test shows incorrect output or no repeatable benefit. Record the evidence and follow the decision path below the checklist. Keep small repeatable gains available for a cumulative test. A stage milestone is not a minimum for every patch.

Stages 0 → 1 → 2 → 3A → 3B validate the shared path. Once the architecture is chosen, work on WRC, RRE and Sega can proceed independently. For the Tokyo games, first validate the shared path on both TOCA titles. Each game enters Stage 6 independently as soon as it meets the [entry criteria](#stage-6-race-validation-with-steering-and-audio). When returning to Stage 1 for an individual game, use its own route, worst 100 fields and time budget in place of the TOCA and WRC windows.

### Common measurement rules

1. **A/A control.** Run three pairs of repeats with the same version and input. For each metric, define noise as the largest absolute difference within any pair. For field time, express the difference as a percentage of the first run in the pair. If noise is ≥5%, stabilize the test rig first.
2. **A/B comparison.** A is the control and B is the candidate. Run three pairs in the order `AB → BA → AB`, keeping the route, window, scale, surface and thermal conditions identical. Field time is `T = elapsed ms / number of fields`. Savings per pair are `100 × (T_A − T_B) / T_A`. Every pair must improve and median savings must exceed A/A field-time noise. Apply the incremental rule below to individual changes; use the checklist targets for the cumulative stage comparison.
3. **Regression checks.** For live races, compare the medians across runs of p95 and p99 field time, the worst mean over 100 consecutive fields and p95 input-to-display latency. No metric may deteriorate by more than its own A/A noise. Report ImageReader acquisition separately as a proxy. Run PNG checks, tracing and dual execution separately from performance measurements.
4. **Android visual checks.** [android-rgb-v2](android_rgb.py) permits at most 1% significantly different pixels in **each** proven RGB image or color plane. Count a pixel once if any absolute 8-bit channel difference is ≥20. Compare the same native extent and field; reject missing frames and rendering defects. Preserve exact deltas, hashes and historical decisions. Alpha, depth, CLUT, unclassified storage, protocol data and all guest reads remain exact. Integer and ordering microtests remain exact.
5. **Device controls.** Before each new [TOCA trial](stage-3b-2026-12-21.md#battery-and-operating-controls--2026-12-21) require three consecutive samples at ≤37.7 °C (≤36.2 °C for a cooled retry), then ≤38.0 °C at launch. Reject changes to wakefulness, thermal status, power saver or CPU limits. Restart an interrupted live comparison in full.

### Incremental speed gains

Use [adaptive-v1](rig_report.py) for all nine games. Compute progress from **A alone**: `100000 / (target Hz × median paired A ms/field)`. Use 50 Hz for PAL and 60 Hz for NTSC. Count guest fields, not duplicate display images. Measure paired speed gain as `100 × (T_A / T_B − 1)` and take the median of the three gains. Compare unrounded values. A 1% speed gain saves 0.990099% of field time.

| Control as a share of target speed | Minimum median speed gain to adopt a patch |
|---|---:|
| Below 70% | 5% |
| 70% to below 90% | 2% |
| 90% or higher | 1% |

At every tier require the same correctness, device, noise and latency checks above. Record smaller repeatable gains for combination with other changes. Remeasure the combination against the current control rather than adding percentages. A one-off GPU result alone cannot promote a change. The original Stage 3A/3B architecture comparisons, Stage 4 transport and consumer goals, and [Stage 6 endurance criteria](#stage-6-checklist) remain independent.

## Stage 0. First five days: identify work we can eliminate

**Allow 3–5 working weeks for the first decision and roughly 7–15 weeks from the start for a prototype validated on both TOCA games.** These estimates assume one developer familiar with the runtime, locally prepared discs, a working build environment and access to a Xiaomi 13 Ultra. Release timing depends on the results. All phone figures below come from existing measurements. No new driving runs were conducted for this review.

| When | Action | Deliverables |
|---|---|---|
| Day 1 | Use a single `wrc-rally-evolved/android` tree. Verify the installed APKs, EE/VU versions, unmodified control, settings and actual driver. Rerun TOCA 2, short WRC windows and Motegi in RRE. | A manifest for each run, confirmation of the active threads and renderer, and a list of differences from the earlier windows. |
| Days 2–3 | Separate image validation from clean timing runs. Record steering and pedal input for Hockenheim and synchronize it with the game's controller reads. Run an A/A test: the same version against itself. | A repeatable corner taken on the asphalt, position and game-clock checkpoints, and a noise estimate. If gameplay diverges, identify the first divergent command on a fixed capture. |
| Days 4–5 | Collect a short queue, CPU and GPU profile. In the same scene, measure final presentation separately and replay prepared GPU work with `PS2_GPU_BENCH`. Start recording GS input for the external comparison. | For each window, identify which resources are busy or waiting, which command run blocks progress and the best-case time savings. If the capture does not yet replay correctly, fix the control first. |

**First run.** Preserve the prepared WSL workspace. Do not run `prepare.sh` over a populated workspace. Use a separate copy, the same signing key, local data for your disc revision and a test memory card. From `wrc-rally-evolved/android`, with the existing ADB server on port 5041 and `adb` in `PATH`, run:

```powershell
py -3 -B verify_install.py toca2 toca3 rre sega wrc --port 5041
py -3 -B run_pilot.py toca2 --port 5041 --worker --waits --fast-until 5650
py -3 -B run_pilot.py toca2 --port 5041 --worker --waits --fast-until 5650 --native32
```

This is a diagnostic control using the installed APK containing both variants. For WRC, repeat the `kernel coverage` procedure in [HANDOFF](HANDOFF.md): require `loaded` at 13900 and compare against 162551 at 14000, 14500 and 14599. `--kernel` selects a file: `audit`, `fast` and `coverage` all write to the same filename. Record the build and restore the standard version after the test with `py -3 -B verify_install.py wrc --install --port 5041` ([build script](build-pilot-variant.sh), [state handling](mobile_checkpoint.py), [Vulkan procedure](VULKAN.md)).

### Stage 0 checklist

- [x] Manifests for TOCA 2, WRC and RRE record the APK and EE/VU versions, driver, surface dimensions, settings and route ID. The log confirms which rendering path actually ran. [December 21 controls](stage-0-2026-12-21.md)
- [x] The TOCA 2 recording covers at least 800 fields of driving, including a turn on the asphalt. Controller responses and checkpoint order match across all six A/A runs. The car neither stops nor leaves the track. [1,000 fields at Hockenheim](stage-0-2026-12-21.md#fixed-input)
- [x] Field time, p95/p99, the worst 100 fields and input latency are recorded for this window. A/A field-time noise is <5%. Clean runs contain no diagnostic screenshots. [Six runs: 45.5464 ms/field, 0.0938% noise; input to next ImageReader buffer, not panel latency](stage-0-2026-12-21.md#clean-hockenheim)
- [x] A short queue profile, a sample of GS input commands and the command to repeat the run are saved. Another run using the same manifest reproduces the intended scene. [021837 → 023705: 33,202 matching queue records and 34 matching PNGs](stage-0-2026-12-21.md#repeat)

**Next → 1.** If the trajectories diverge, locate the first difference in SIO2 or game state. Until it is fixed, compare graphics only on a fixed capture and do not approve the race performance baseline.

### Required gains on the Xiaomi 13 Ultra

Adreno 740, ARM64, Vulkan, 1× internal resolution. A field here is one tick of the guest video clock. The pilot forces 50 or 60 ticks/s. A new image may appear only every other field. **40 fields/s in PAL means 80% game speed**, even if the display shows 120 frames/s ([timer](game.cpp), [routes](pilot-routes.json)).

| Game, run ID and window boundaries | Fields/s → target | ms/field → budget | Savings needed, ms | Required speedup | CPU main / render, ms | Where the delay appears |
|---|---:|---:|---:|---:|---:|---|
| TOCA 2 · 144446 · 6400–7200 | 22.66 → 50 | 44.14 → 20 | 24.14 | 2.21× | 19.76 / 13.44 | Full command ring, 23.29 ms |
| TOCA 3 · 144225 · 5500–6200 | 22.22 → 60 | 45.00 → 16.67 | 28.33 | 2.70× | 20.79 / 14.28 | Full ring, 24.14 ms |
| R: Racing Evolution · 144707 · 6300–7000 | 20.28 → 60 | 49.32 → 16.67 | 32.65 | 2.96× | 21.81 / 13.44 | Waiting for presentation, 27.22 ms |
| Sega Rally 2006 · 115258 · 10000–11200 | 19.02 → 60 | 52.58 → 16.67 | 35.91 | 3.15× | 22.02 / 9.69 | Depth readback, 30.48 ms |
| WRC Rally Evolved · 201338 · 14300–14500 | 14.10 → 50 | 70.90 → 20 | 50.90 | 3.55× | 22.19 / 19.80 | Geometry preparation and rasterization; their shares have yet to be isolated |

These are selected short runs on `ImageReader` without audio, using different build variants. The car is stationary by the end of the TOCA 2 run and leaves the road in WRC. Compare the old figures only with runs using the original input. A new route needs its own baseline. A full ring means the producer has caught up with the consumer. A wait in `present` can include all preceding GPU work. **Do not add thread times, waits and pass durations together** ([run table](android-raster-2026-12-20.csv), [100-field blocks](android-blocks-2026-12-20.csv), [WRC 201338](android-wrc-native-geometry-2026-12-20.md)).

### Why the previous hardware path lost

Vulkan is already in use through wgpu-native. The recompiled PS2 CPU (EE) feeds data through VIF, the VU1 vector unit transforms vertices, and GIF sends packets to the GS. The host then parses the packets again, prepares primitives and tile lists, and uses compute shaders to emulate PS2 rasterization. In demanding WRC windows, this means **8–10 MiB of writes and more than 400 compute dispatches per field**. Replacing one VU1 routine yielded 2 million successful shadow comparisons and a 99.41% hit rate for eligible calls, but only **13.46 → 13.49 fields/s**. Transforms, packet transfers and drawing still had to run ([rasterization](android-raster-2026-12-20.md), [VU validation](android-wrc-native-geometry-2026-12-20.md)).

The old `--raster` implementation chose a path only after preparing the primitives. In 154424, just 20,244 primitives reached the hardware renderer, yielding 8.68 fields/s. In 160200, an inexact Z32-to-D32Float conversion let 64.70 million of 82.31 million primitives through but incurred **14.79 million draw calls and 6.70 million splits to preserve ordering**. Throughput fell to 8.35 fields/s.

In warm replay 162407, switching back to compute accounted for **13,273 of 14,476 color and Z writebacks over 700 updates, or 91.69% by operation count**. That is not a share of time, bytes or potential savings. The unit to optimize is therefore an entire run of commands between dependencies rather than a single triangle ([experiments and warm-up](android-wrc-pipeline-2026-12-20.md); for the counter breakdown, see appendix item 1, §5).

Removing checks indiscriminately breaks rendering. With `GEQUAL 105 / AFAIL=FB_ONLY`, a pixel with alpha 104 can change color while retaining its previous depth. The next primitive must see exactly that pair. Merging across ordering boundaries corrupted 13.21% of pixels at field 14500; substituting `discard` corrupted 3.23% at 14599, using an RGB difference threshold of >16. Warming 21 pipelines cost 2.61 s at startup and yielded 8.40 → 8.43 fields/s. Keep the decoded texture cache at 32 MiB: disabling it hurt performance, and doubling it yielded 13.46 → 13.50. Quarter-rate sampling already caused gaps in TOCA 3 road markings ([rejected WRC variants](android-wrc-pipeline-2026-12-20.md), [TOCA checks](android-raster-2026-12-20.md)).

## Other ports show three ways to shorten the pipeline

The strongest evidence is a paired measurement of the same scene on the device. Source code shows how a mechanism works; an APK establishes that a build exists. Forks of the same work do not provide independent confirmation. The sample is incomplete: documented public successes are easier to find than abandoned attempts and private builds. For our nine games, the review found no reproducible external test matching the disc, route, exact GS reads and Xiaomi driver.

### Preserve GS commands, batch more work and verify presentation

**Crazy Frog Racer 2** is the closest example with wgpu-native and Android source code. Its first hardware implementation also lost. The developer detected full render-target overwrites, retained the old version for readers and grouped operations by dependency. A representative race needed **9 passes instead of 327**. On a **PC with an RTX 4050 Laptop GPU** using Vulkan, compute took 5.8–6.9 ms, the first hardware version 11–12.6 ms and the second 4.3–4.8 ms ([M1/M2 comparison](https://github.com/Ihor-Ihorevych/CrazyFrogRacer2Recomp/blob/e122984cddb66f882b0656961723e26f2830c6e5/docs/hw-renderer-progress.md#L11-L106)).

On a **phone with a Mali-G615** at 2170×976, combining field blending with a simplified presentation pass cut the diagnostic timing from 32–33 to 19–19.6 ms. Moving parameter reads from per-pixel processing to the vertex shader brought reported performance at 2712×1215 to 50 fps without instrumentation waits. This makes RRE's final pass worth measuring separately. Adopting the code wholesale carries a risk: one branch named `fallback` counts the primitive and returns without drawing it ([phone results](https://github.com/Ihor-Ihorevych/CrazyFrogRacer2Recomp/blob/e122984cddb66f882b0656961723e26f2830c6e5/docs/hw-renderer-progress.md#L166-L246), [fallback branch](https://github.com/Ihor-Ihorevych/CrazyFrogRacer2Recomp/blob/e122984cddb66f882b0656961723e26f2830c6e5/runtime/src/gs/gpu/hwr.cpp#L1541-L1561)).

**Rumble Racing** has an [Android release](https://github.com/PotatoRecomp/Rumble-Racing-Android/releases/tag/v1.1.1). The author reports 10–13 fps on compute and up to 60 with hardware triangles at PS2 resolution. Further work included batched vertex submission, NEON, profile-guided optimization and pipeline warm-up. With the counter at 60, only 2,244 of 2,400 images reached the display. After enforcing presentation order and warming the pipelines, the author measured **59.3–59.9 displayed fps across 15 tracks**. Image comparisons still showed differences, and the contribution of each change was not measured separately ([journal](https://github.com/PotatoRecomp/Rumble-Racing-Android/blob/v1.1.1/docs/JOURNAL.md#L18-L38), [batching command runs](https://github.com/PotatoRecomp/Rumble-Racing-Android/blob/v1.1.1/engine/ps2xRuntime/src/lib/gs/gs_hw_backend.inl#L1630-L1715)).

Other working examples help define the scope. **Gran Turismo 4 Mobile** ships an [APK with GSdx from ARMSX2](https://github.com/moesuito/gt4recomp-mobile/releases/tag/v1.3.0-rc15-mobile). Its [queue](https://github.com/moesuito/gt4recomp-mobile/blob/v1.3.0-rc15-mobile/android/armsx2gs/gt4gs_queue.cpp#L27-L126) limits bytes and outstanding VSyncs and pairs each FIFO request with a response. Returning zeros on timeout is unacceptable for Sega. [Road Trip Adventure](https://github.com/silentsudin/RoadTripAdventure-recomp/releases/tag/v0.2.3) has an APK, but its [hardware GS](https://github.com/silentsudin/PS2Recomp/blob/818f279be3f9cdecaa9c7b4a3a7cbe8fe44fd6e4/ps2xRuntime/src/lib/gs/hw/gs_hw_backend.cpp#L1003-L1015) lacks support for some copies and reads. **One racing game can get by with a smaller subset of GS functionality than nine games need.**

### Replace an entire VU call or extract the world in advance

**GTA Stories, PS2 Vice City Stories branch.** Most world geometry arrived via DMA `REF`, so the developers intercepted the VU1 launch after unpacking instead of intercepting `CALL`. `GSNativeDraw` shares the command list, render targets, depth and textures with regular commands. Geometry calculations and clipping were checked for 607,917 packets ([implementation](https://github.com/batinium/gta-stories-recompiled/blob/v0.3.3/docs/NATIVE_RENDERER.md#L277-L306)).

On **PC**, preparation time during a flyover fell from 36.7 to 12.1 ms, and throughput rose from 18.2 to 28.3 fps. During gameplay, faster preparation (10.6 → 5.3 ms) left the capped rate at 29.9 fps. On the **phone** at 2×/60, thermal status reached `severe` after 1–2 minutes and the CPU throttled to 1.3 GHz ([PC](https://github.com/batinium/gta-stories-recompiled/blob/v0.3.3/docs/NATIVE_RENDERER.md#L1-L14), [Android](https://github.com/batinium/gta-stories-recompiled/blob/v0.3.3/docs/ANDROID.md#L1563-L1591)).

**GTA San Andreas PS2 Recompiled.** Positions, UVs and connectivity stay on the GPU; lighting and transforms change at submission time. Even a cache hit still copied 48 bytes per vertex through the queue. A separate change removed that copy ([data lifetime](https://github.com/batinium/gta-sa-ps2-recompiled/blob/v0.1.2/src/game/sa_hle_world.cpp#L244-L304)).

**PC:** thread time per call improved across nine segments (2.59 → 1.92 µs). In one case, total time rose from 2.15 to 3.46 ms because the number of calls increased. **Phone:** the author reports 20–40 fps in demanding scenes. On the Honor Magic V6, pinning the game thread to the nominally fastest cores increased its time from 18–22 to 39–43 ms ([PC measurements](https://github.com/batinium/gta-sa-ps2-recompiled/blob/v0.1.2/docs/PERFORMANCE.md#L595-L636), [mobile constraints](https://github.com/batinium/gta-sa-ps2-recompiled/blob/v0.1.2/docs/ANDROID.md#L792-L867)).

**MotorStorm: Arctic Edge** for PS2 illustrates an intermediate approach: check clipping, reserve space in the ring, submit positions, UVs, RGBA, ADC and a matrix, and roll back the reservation on failure. The 120 fps quoted in the release includes frame generation ([Android APK](https://github.com/KushagraSingh78/MSAEPS2RecompAndroid/releases/tag/v0.1.0), [world geometry hook](https://github.com/KushagraSingh78/MSAEPS2RecompAndroid/blob/v0.1.0/core/ps2_runtime/src/lib/ps2_vu1_hle_world.cpp#L1054-L1206)).

**Precursor**, an Android fork of OpenGOAL, extracts Jak's world geometry and visibility groups during preparation. At runtime it selects visible ranges and applies the current camera. The project reports around 60 fps at the start of Jak 1; Jak 3 shows a white screen in the same beta ([TFrag extraction](https://github.com/thebardockgames/Precursor/blob/v0.2.1-beta/decompiler/level_extractor/extract_tfrag.cpp#L2100-L2167), [rendering](https://github.com/thebardockgames/Precursor/blob/v0.2.1-beta/game/graphics/opengl_renderer/background/TFragment.cpp#L440-L535), [Jak status](https://github.com/thebardockgames/Precursor/blob/v0.2.1-beta/README.md#L94-L113)).

**GT3 Revisited** goes further with a custom renderer and reconstructed physics running at 60 Hz. On a Moto G Power 2024 at Trial Mountain with six cars and 60% resolution scale, 4× MSAA added about 19% to frame time compared with no MSAA, and 2× added about 3%. This measures the cost of image quality in a different engine ([GT3 architecture](https://github.com/matt-pulsipher/GT3-revisited/blob/v0.9.7/README.md#L3-L29), [measurements](https://github.com/matt-pulsipher/GT3-revisited/blob/v0.9.7/docs/dev/RENDERING.md#L110-L117)).

### Separate game speed from rendering rate: lessons from PS1, PS3 and commercial releases

| Example | What carries over |
|---|---|
| PS1: [Gran Turismo on Pixel 7a](https://github.com/LorenzoAlfaro/GTStaticRecompAndroid/blob/21080de6ed9198885913ea40d13914840bb55d4b/README.md#L3-L36), [GT2 on phones](https://github.com/PhantasmProject/gt2-android/releases/tag/0.9.5.4) | The GT author reports full speed at 2×. An APK is confirmed for GT2. The [upstream GT2 branch](https://github.com/dubrovskiy-yevhen-stakelogic/gt-2-pc/blob/966b7da7d98de48d6cc4433c6505eb9d591ba2a2/src/gt2view/vk_scene_renderer.cpp#L2680-L2738) gathers visible indices in their original order, allowing batching without globally sorting by texture. |
| PS1: [Driver 2 on Quest 3](https://github.com/zobnin/redriver-vr-enhanced/blob/v0.3.3/quest/README.md#L76-L82), [Crash Team Racing on Android TV](https://github.com/LorenzoAlfaro/CTRStaticRecomp/blob/d548ab4f1669884b75823f80aec6be9365cbc56b/runtime/gpu_gl.cpp#L414-L582) | Driver 2 [keeps the city on the GPU](https://github.com/zobnin/redriver-vr-enhanced/blob/v0.3.3/src_rebuild/enhancements/render/city_gpu.cpp#L1193-L1267) and delivered about 72 stereo frames/s over 30 s with a 30 Hz simulation. In CTR, refreshing a render-target copy cost about 0.5 ms on a Mali-G52, but capping refreshes broke the glow of explosions. Check the modified region and the next reader. |
| PS3: [MotorStorm: Pacific Rift, AYN Thor, Adreno 740](https://github.com/SirTobyGirl/motorstorm-pacific-rift-pc/blob/b07e3b2646fee5e153842ae97f689f314cf6a553/docs/ANDROID.md#L61-L139) | Removing per-fragment zeroing of two arrays of 48 vectors each yielded **3.9 → 15.7 fps in the intro and menu** in an early test. Racing measured 20–24 fps, and a full grid in a different session yielded 8–11. In a later solo run, the author estimated 32 ms for RSX queue parsing alone. Even on the same GPU, the bottleneck changes with the scene ([change and measurements](https://github.com/SirTobyGirl/motorstorm-pacific-rift-pc/blob/b07e3b2646fee5e153842ae97f689f314cf6a553/docs/ANDROID.md#L171-L236)). |
| PS3: [Demon’s Souls](https://github.com/timboat/demons-souls-recomp/blob/ef8b04aa0d29e92dbc3d84d7fff35558308993e4/docs/ANDROID.md#L70-L104), [God of War II HD](https://github.com/andrebrumdev/gow2-recomp/blob/a7c1f64c825a04bce836059671d8deb2ec0db983/README.md#L222-L246), [PES 2013](https://github.com/erikomis/pes2013-recomp/blob/05be42e53424c48b157e9d6887689266511599c0/README.md#L130-L136) | On a Pixel 10 Pro XL, pipeline caching followed by direct presentation yielded 24.8 → 27.0 → 29.9 fps and 21 → 2 → 0 stalls of ≥100 ms per minute. On a Mali-G68, an extra thread alone did not help; with 32 KiB submissions, the median rose from 13 to 17 fps without audio. In PES, copying only the constants in use cut the rate of frame pacing violations from 18–23% to 10–12%. |

Among the **19 commercial games** with PS2 versions, some mobile ports came from other editions, such as [Crazy Taxi from the Dreamcast](https://www.androidauthority.com/crazy-taxi-app-review-245146/). For Dragon Quest VIII, TOSE converted the PS2 source, replaced the graphics library and combined small meshes into larger ones. Moving scaling to the vertex shader reduced the cost of **one operation** (about 60 → 15 ms). Total frame time was not published ([4Gamer's account of TOSE's talk](https://www.4gamer.net/games/210/G021014/20140408096/), [Famitsu](https://app.famitsu.com/20140407_350527/); catalog in appendix item 6).

## In 3–5 weeks, choose between the external GS, longer command runs and an earlier hook

### Stage 1. Break down the costs and measure the CPU floor independently

**December 21 starting point.** On the fixed steering route, the [clean median](stage-0-2026-12-21.md#clean-hockenheim) is 45.5464 ms/field, requiring a 25.5464 ms reduction. Use 8700–8800 (50.1992 ms/field) for the slowest common window, and 6500–6600 for the original route. Both had zero interpreted VU1 calls. The turn sample is a reproducibility control, not the slowest interval.

Allow another **4–8 days**. Separate two modes in [game.cpp](game.cpp), [Probe.java](Probe.java) and [run_pilot.py](run_pilot.py). **Clean timing:** real presentation, mandatory game reads, lightweight counters for command runs actually processed and timing for each field. **Diagnostics with the same input:** diagnostic readback every 500 fields and at the end, PNGs, `adb pull` for screenshots, traces, dual execution and VU recording. Decouple `--native32` from detailed `--waits` instrumentation.

For route v2, record `field, mask, lx, gas, brake` and the actual SIO2 response. In the original runtime, [buttons are latched before `on_vblank`](https://github.com/exoteric33/ps2-native-recomp/blob/157e1781de61c1b338986a8f6350024838c048f1/runtime/src/system.cpp#L413-L419), so copying field numbers directly from PC risks an input offset. Start from the three-lap DTM and Clio Cup tests (local reference) and synchronize to the starting lights. Record the ELF, EE/VU code generation, APK, saved state, thread configuration, limiter, camera, opponents, surface size, OS, driver, clock frequencies and initial thermal state in the manifest.

**Shared timeline.** Carry `field_seq → packet → batch → submit → fence → present` through the queues. In TOCA 2, analyze 6500–6600: 48.149 ms/field with **zero** interpreted VU1 calls. Record ring occupancy, command age, the blocked thread, the volume of GIF data, primitives, textures and uploads, the reason for submission, preparation time, GPU time and when the slot becomes free. Vary batch size and the number of jobs in flight independently. Increased steering latency is unacceptable ([blocks](android-blocks-2026-12-20.csv), [GPU accounting](gpu_counters.py)).

**Low-cost GPU control.** In the test copy, set `PS2_GPU_BENCH=<vblank>,<reps>` before GS initialization. Map the local `g_vblanks` value at `flush` to the game field after loading the state. Do not assume it is 14320. Start with `restore only`, `everything`, then runs without raster/decode/snapshot, followed by large and small command runs. Verify that the intended shader variant is replayed. Save every repeat: the baseline code prints the best of three. Prepared buffers, a VRAM copy and a group wait capture only part of the work. `PS2_GPU_BENCH_DUMP` writes **final VRAM, not the GIF stream** ([replay implementation](https://github.com/exoteric33/ps2-native-recomp/blob/157e1781de61c1b338986a8f6350024838c048f1/runtime/src/gs/gpu/gpu.cpp#L3896-L3933), [variants and dump](https://github.com/exoteric33/ps2-native-recomp/blob/157e1781de61c1b338986a8f6350024838c048f1/runtime/src/gs/gpu/gpu.cpp#L4186-L4275), [numbering](https://github.com/exoteric33/ps2-native-recomp/blob/157e1781de61c1b338986a8f6350024838c048f1/runtime/src/gs/gpu/gpu.cpp#L5544-L5548)).

To isolate cause and effect, restore identical VRAM, palettes, cache generations and working buffers, execute a common prefix and change one command run. After omitting work, stop before a dependent read or supply the exact result. `--trace` serializes eight fields and changes execution. The first material does not characterize the entire batch. The decision requires asynchronous timestamps for every pass, including copies and transitions. A missing timestamp means the cost is unknown ([limitations](VULKAN.md), [analyzer](raster_report.py)).

**CPU floor.** In the same optimized APK, separate busy time on the main, VU, render and submit threads from waits. On the main thread, measure recompiled EE code, interpretation, IOP, DMA, shadow VIF and copies. Separately compare EE `-O1/-O3` with VU code and precision held constant. The [standard script](build-ee-opt.sh) excludes WRC, which needs both EE libraries. Measure the cost of `[0x00257220, 0x00257600)` with its safeguards in place. The current `--cpu` option cannot be combined with `--replay --geometry` ([flags](build.sh), [run restrictions](run_pilot.py)).

Next, in diagnostic mode, replace the end of the GS pipeline with a sink that preserves VIF/GIF parsing and all events. Return a recorded response only when the sequence number, address, memory version and request match. Stop at the first divergence in EE/IOP state, input, timer or trajectory. Repeat with preparsed commands. The difference estimates preparation cost; the remainder is a conditional CPU floor for this architecture. The tests in 154051 that disabled XGKICK or VU1 changed the scene, so their 36.84 and 28.52 ms cannot establish that floor ([exclusion tests](android-wrc-pipeline-2026-12-20.md)).

#### Stage 1 checklist

- [x] For the 100 TOCA 2 intervals between markers 6500 and 6600, the timeline is complete from each field through GPU completion and presentation. No IDs are missing or duplicated. The worst window of the same length on the new route with steering has been analyzed separately. [024926 and 025143: 100/100 in both windows](stage-1-2026-12-21.md#timeline)
- [x] One table shows CPU time per thread, GPU busy time, transfer volume, causes of waits and field time for both windows. It identifies the specific dependency behind the most expensive wait and the command that resolves it. [Present #489669 and Path 2 #352807](stage-1-2026-12-21.md#timeline)
- [x] The normal run, the sink with verified GS responses and the preparsed command path have been compared with identical input. Requests, responses, clocks and game states at checkpoints show zero differences. [TOCA 2: 230 checked fields](stage-1-2026-12-21.md#toca-floor) · [WRC: 330 checked fields and 325 CSR responses](stage-1-2026-12-21.md#wrc-floor)
- [x] For TOCA 2 and the WRC control window, the record includes residual CPU time in ms/field, the gap to 20 ms and an upper bound on the savings from replacing the GS. It identifies the work that would remain even with instantaneous rendering. [O3: 16.147 and 15.733 ms with exclusion scheduling](stage-1-2026-12-21.md#bounds). [TOCA 2 on core 4: 20.966 ms even without graphics output](stage-1-2026-12-21.md#placement).

**Next → 2.** If a single CPU thread already exceeds the budget, the Stage 2 decision must include a separate task for that thread with a savings target in ms. Repeat the capture if the trace is incomplete.

### Stage 2. Compare the local and external GS renderers on equal terms

Allow **6–12 days** for the converter and comparison. Start with TOCA 2, then add TOCA 3, WRC and the Sega FIFO check. Save the GS registers, including privileged registers, VRAM, partial tags for all three GIF paths, the CLUT palette, transfer cursor including any partial pixel, ordered commands, fields and read requests locally. First achieve exact replay on the current GS. If the starting state cannot be transferred, replay the prefix from reset.

Build the [ARMSX2 `pcsx2-gsrunner` Android target](https://github.com/ARMSX2/ARMSX2/blob/e101b7feae6c0b0b55b8ef7121986691591e66af/pcsx2-gsrunner/CMakeLists.txt#L1-L37). Run it with `-renderer vulkan -upscale 1 -surfaceless`. On the Xiaomi, compare both GS implementations **from GIF input through completion of the last job**, without a window or frame limiter and with identical reads, warm-up and final wait. Measure ms per original field, CPU time and memory use. `-renderer nullhw` isolates the CPU cost of the hardware path.

Use `-vmhash-flush` and `-ladder-at` in separate validation runs. `-payload-readback` works with `-emit-payload`. Add a byte comparison to `ReadFIFO2`: the stock replay reads the bytes into a temporary array. Exclude validation readbacks from timing runs ([options](https://github.com/ARMSX2/ARMSX2/blob/e101b7feae6c0b0b55b8ef7121986691591e66af/pcsx2-gsrunner/Main.cpp#L1169-L1255), [dump execution](https://github.com/ARMSX2/ARMSX2/blob/e101b7feae6c0b0b55b8ef7121986691591e66af/pcsx2/GSDumpReplayer.cpp#L323-L393)).

Use the full game running in ARMSX2 as a separate reference, with the same ELF, EE at 100%, reads enabled and no cycle skipping, frame skipping, `SkipDraw`, frame generation or dynamic pacing. Record the GameDB settings, blending mode and required fixes actually applied. For example, XGKick, the sun and collision physics matter in WRC; one NetherSX2 database includes `skipDraw` for TOCA 3. Check shadows and a collision with an obstacle. Emulator speed does not isolate GS cost, and GS replay does not run race logic ([WRC](https://github.com/ARMSX2/ARMSX2/blob/e101b7feae6c0b0b55b8ef7121986691591e66af/bin/resources/GameIndex.yaml#L6026-L6044), [TOCA 3](https://github.com/Trixarian/NetherSX2-patch/blob/f5f89b3b76e89a8f684da91cf5ad6e542825c0cb/GameIndex%5Bmerged%5D.yaml#L58842-L58856)).

### Choose by measured results rather than the API name

These are proposed thresholds for deciding where to invest further effort, not measured results:

| Replay finding | Decision |
|---|---|
| The existing external GS is accurate, takes at least 20% less time than the local GS and uses ≤80% of the field budget in both TOCA games: ≤16.0 and ≤13.33 ms respectively. | Prototype a **full replacement of the shared GS** in TOCA 2 first. Verify the savings in-game and in TOCA 3. The remaining 20% is integration headroom, not proof that the CPU is fast enough. |
| The external GS costs too much, fails a mandatory read or is unsuitable for distribution, but long compatible command runs exist. | Keep one local GS. Route entire runs within it to a hardware pass or ordered compute. A WRC-only failure does not block TOCA. |
| Both GS implementations replay quickly, but live gameplay is limited by vertex production, GIF or CPU preparation. | Intercept and replace entire VU1 calls earlier using high-level emulation (HLE). If EE/IOP work outside geometry dominates, optimize that first. |
| Long command runs are rare, and memory overlaps or synchronous reads dominate. | Reduce copies and shorten the path from the last write to the consumer. Avoid spending months switching APIs while retaining the same dependencies. |

For a full replacement, another revision provides a model for the [`gs::Backend` contract](https://github.com/exoteric33/ps2-native-recomp/blob/265be956a342a7da756eff627d2e4d972e4cf1ad/runtime/src/gs/backend.hpp#L12-L61). Timers and `SIGNAL/FINISH/LABEL` stay in the runtime. Integration needs adapters for both ABIs, [Android Surface](https://github.com/ARMSX2/ARMSX2/blob/e101b7feae6c0b0b55b8ef7121986691591e66af/pcsx2/GS/Renderers/Vulkan/VKSwapChain.cpp#L175-L188) support and state save/restore. One complete GS owns the state for the entire run. On failure, restart from a verified state using the old GS. Before integration, decide whether distributing a linked build under the GPL terms, including providing source code, is acceptable. The external test can also guide an independent implementation ([NOTICE](https://github.com/exoteric33/ps2-native-recomp/blob/265be956a342a7da756eff627d2e4d972e4cf1ad/NOTICE.txt#L6-L19)).

#### Stage 2 checklist

- [x] There is one capture each for TOCA 2, TOCA 3, WRC and Sega, including the initial state and expected responses. Replaying each capture on the current GS reproduces the control result exactly, including FIFO data. [416 pictures, 257,812 privileged reads and 312 FIFO responses](stage-2-2026-12-21.md#exact-current-renderer--december-21).
- [x] Both GS implementations received identical commands and mandatory reads. Each mismatch is documented with the game, first divergent command and data up to the first read. A candidate error disqualifies it for the affected game. [Confirmed commands 38, 23, 9 and 3. First bad Sega FIFO at 7,633](stage-2-2026-12-21.md#results-on-the-xiaomi).
- [x] Correct variants have three pairs of measurements on the Xiaomi at 1× without a window: ms/field through GPU completion, CPU time and peak memory. A faulty variant is marked rejected regardless of speed. [Four controls; Sega requires three independent processes per arm](stage-2-2026-12-21.md#three-pair-controls).
- [x] The test record selects one implementation to try first in TOCA 2 and explains why the others were ruled out. To select the external GS, both TOCA games must show ≥20% GS time savings and stay within 16.0 and 13.33 ms respectively. Distribution terms have been checked. [Local ordered compute](stage-2-2026-12-21.md#architecture-decision) · [external licensing and configuration](stage-2-2026-12-21.md#external-runner).

**Next → 3A.** A negative ARMSX2 result concludes the comparison if the control is exact and the reason for rejection is reproducible. If no path offers measurable headroom, return to Stage 1 with a new hypothesis.

## The new path must save time through the next read

### Stage 3. Prove the shared approach in TOCA 2 and repeat it in TOCA 3

Allow **3–6 weeks** to integrate the chosen external GS or **4–8 weeks** to implement the first custom command class. Either path should deliver a build with a runtime switch, a breakdown of fallback reasons and a race replay. For the custom path, start in `gs/gs.cpp::write_packed_run` and `gs/gpu/gpu.cpp`. The current [hook](profile_strip.py) recognizes a strip but calls `gpu::draw` for each surviving triangle. Pass the entire vertex and index range together with its state. Preserve ADC, order, strip history and final registers ([strip_span.hpp](strip_span.hpp)). Verify that the format fits TOCA before enabling it. Never route a mix of sprites and triangles through WRC's `triangle-only` path.

**Memory ownership.** For physical VRAM blocks, track the bit mask, generation, owner and last write with its submission number. Account for changes in width and format and for overlaps between color, Z, textures and palettes. Keep targets live across adjacent compatible draws. Before a read through a different interpretation, a copy, a FIFO read or a return to compute, reconcile modified overlapping blocks on the GPU. If a target is fully overwritten and has no readers, its old contents can be discarded. Charge both conversions, barriers and the first dependent access to the command run ([PCSX2](https://github.com/PCSX2/pcsx2/blob/13d12a034773fcc2c7f2199766277cae900eda85/pcsx2/GS/Renderers/HW/GSTextureCache.cpp#L4859-L5181), [paraLLEl-GS PageTracker](https://github.com/Arntzen-Software/parallel-gs/blob/e687f142dfdbe5ce43539528a45496023f74fa2d/gs/page_tracker.cpp#L155-L366)).

| Dependency within a command run | First implementation and safe fallback |
|---|---|
| Full overwrite, no target reads, depth disabled or proven equivalent | Use a single indexed pass on the existing `WGPUDevice`. Pack color explicitly. Fall back to compute for the run if coverage or Z precision is lost. |
| The same pixel's previous color and Z are required | Start by keeping the exact pixel function in compute. Test building tile lists on the GPU in original primitive-number order, with one owner of each pixel's color/Z pair. Atomic append order does not guarantee GS order. |
| Neighboring pixel read, address reinterpretation, unknown mask or overflow | End the run before the conflict. Take an exact snapshot of the required version or execute the original command. Do not sort across the conflict or proceed with a partially modified target. |

**Driver-specific decision.** On the device itself, verify the driver version, enabled wgpu and Vulkan features and limits, support for `COLOR_ATTACHMENT | INPUT_ATTACHMENT` on two `R32_UINT` attachments, and coordinate and timestamp precision. A [public Xiaomi report for the Adreno 740](https://vulkan.gpuinfo.org/displayreport.php?id=54214) does not list rasterization order attachment access (ROAA); a [Mali-G710 report](https://vulkan.gpuinfo.org/displayreport.php?id=47341) does. [ARMSX2](https://github.com/ARMSX2/ARMSX2/blob/e101b7feae6c0b0b55b8ef7121986691591e66af/pcsx2/GS/Renderers/Common/GSGPUDriverProfile.cpp#L647-L663) prefers a target copy on the stock Qualcomm driver. Check the specific firmware rather than inferring support from the model.

If same-pixel dependencies dominate, run a standalone Vulkan test: first an equivalent pass without extensions, then [ROAA](https://docs.vulkan.org/refpages/latest/refpages/source/VK_EXT_rasterization_order_attachment_access.html) with two integer **color attachments** for color and Z, following the structure of [Play! Mobile](https://github.com/jpd002/Play-/blob/fcca0c4ad8dc6cbc4f182194a067247a9c564f7c/Source/gs/GSH_Vulkan/GSH_VulkanDrawMobile.cpp#L469-L600). A single subpass, a legal feedback layout or a pre-draw barrier cannot guarantee the order of overlaps within a draw. The pinned [wgpu C API](https://github.com/webgpu-native/webgpu-headers/blob/673658bc2bd70ec39fc55ebe6bb0173cf6d0a603/webgpu.h) exposes no such control. Direct Vulkan is justified only if it yields a net gain after transitions and can also host the fallback compute path, FIFO and presentation. Do not shuttle the frame between two devices through the CPU.

Microtest each driver: reorder overlapping triangles within and across draws, shift a shared edge by ±1 unit in 12.4 fixed point, test alpha 104/105/106, `>` and `>=`, equal and adjacent Z values, masks, the high byte of Z24 and a reread after a pass change. `0x80000000` and `0x80000001` map to the same value after [normalization to float32](mobile_depth.py). Even an integer target cannot correct interpolation errors. Before the first consumer, require **zero differences in affected RGBA and Z words, adjacent bits and subsequent reads**. Start unknown drivers on the verified path.

#### Stage 3A checklist

- [x] One build offers both the control and the new path. Counters confirm that the new code executes at Hockenheim. If the renderer selects a path for each command sequence, the log records how many sequences it accepted and why each fallback occurred. [`7dd0c11c1976`: 745,565 indexed runs, 32,576 format fallbacks](stage-3a-2026-12-21.md#first-screen).
- [x] Ordering, alpha and Z microtests pass on the actual driver. TOCA 2 replay matches the reference exactly. Forced fallback has been tested: for a full GS, restart from the control state; for a command run, fall back without skipping or repeating commands. [43 cases per mode; nine exact replays including forced fallback](stage-3a-2026-12-21.md#first-screen).
- [x] In a live race with steering, median field-time savings are ≥10% under the A/B rules. Latency checks pass and route checkpoints match. [36.09165% vs 0.40332% noise; all three pairs improved](stage-3a-2026-12-21.md#clean-pairs).
- [x] The build, A/B table and calculation of the remaining gap to 20 ms are saved. The resource now limiting performance is identified. [29.00718 ms/field, 9.00718 ms left; GPU compute leads, producer CPU also over budget](stage-3a-2026-12-21.md#remaining-budget).

**Follow-up · 2026-12-21.** [Mode 15 vs 12](stage-3a-2026-12-21.md#four-tap-steering-result) passed the incremental Hockenheim gate: 22.13717% median paired savings, 0.29494% noise, 22.39045 ms/field (89.32380% PAL), 2.39045 ms to recover. Verify portability separately.

**Current TOCA 2 control · 2026-12-21.** [Mode 43 vs 26](stage-3a-2026-12-21.md#feedback-steering-decision) passed: 5.52996% median field-time savings, 0.39140% noise and **5.85367% median speed gain**. Steering reached 19.98143 ms/field without audio. Compare combinations with 43; retain [26 vs 15](stage-3a-2026-12-21.md#mode-26-steering-and-adaptive-review) and the original baselines for independent trials. Use the 1% tier when the measured control is ≥90%.

**Next → 3B.** If only GS replay got faster, return to the live race profile in Stage 1. If replay loses too, test the next option from Stage 2.

**TOCA 3, another 1–2 weeks.** At Oschersleben in 6100–6200, both threads exceed the budget at 24.598 and 18.097 ms. Break down the 912 interpreted calls in 5500–6200 by program, cause and time. Prepare the missing programs and check registration and P/EFU latency in the generator and runtime. Compare paint, reflections, shadows and road markings on identical commands. At field 6199, two control runs already differed on 3.37% of pixels, and switching paths within one APK produced a 3.94% difference ([measurements](android-raster-2026-12-20.md), [EFU patch](https://github.com/PipeKnight/toca-race-driver-3/blob/main/patches/ps2-native-recomp-v0.0.5-toca-reflections.patch)).

#### Stage 3B checklist

- [x] TOCA 3 uses the same mechanism as 3A. The log confirms it runs while the car is moving. All interpreted VU1 calls in the repeat of 5500–6200 are broken down by cause and time, and any difference from the original 912 is explained. [Live mode 12](stage-3b-2026-12-21.md#steering-reference); [912 calls at `2888`, 359.071 ms CPU on restore](stage-3b-2026-12-21.md#world-tour-control-and-vu1); [945 on the alternate workload](stage-3b-2026-12-21.md#why-the-earlier-stream-counted-945).
- [x] P/EFU, bodywork, reflections, shadows and the road marking affected by quarter-rate shading have been checked on a fixed Oschersleben capture, including field 6199. RGBA/Z values and subsequent reads match exactly. [Two fixed streams per producer, 208 exact pictures per mode for each producer](stage-3b-2026-12-21.md#corrected-lighting-and-graphics). Original and corrected VU programs emit different RGB; compare renderers only within a producer.
- [x] On the route with steering, median field-time savings are ≥5% and latencies are within tolerance. A TOCA 2 rerun on this same revision still passes 3A. [World Tour 33.37844%](stage-3b-2026-12-21.md#world-tour-clean-pairs), [Hockenheim 35.54966%](stage-3b-2026-12-21.md#same-revision-hockenheim-repeat); every pair improved and all four latency checks passed.
- [x] A comparison table for both games gives the savings, remaining gap to 20/16.67 ms and next limiting resource. [9.25587 / 15.79596 ms left](stage-3b-2026-12-21.md#shared-renderer-budget). [The summed pass timings](stage-3b-2026-12-21.md#multipass-attribution) identify GPU compute first; main CPU also exceeds each budget.

**Current TOCA 3 control · 2026-12-21.** [Corrected 47 vs 15](stage-3b-2026-12-21.md#mode-47-steering-decision) passed both graphics windows and steering on `063549`: **24.18922 ms/field**, 68.90121% NTSC without audio, 7.52255 ms over budget. Median paired savings 4.81143%, noise 0.28130%, speed gain **5.05462%**, no latency regressions. The next comparison needs 5% speed gain while the measured control remains below 70%. Retain [mode 15 vs 12](stage-3b-2026-12-21.md#corrected-four-tap-steering) and the original controls for independent experiments. Test combined effects against 47.

**Next → keep the shared path for both TOCA games.** Porting to the Tokyo games can begin. Recheck each game's current control before promoting a new optimization.

### Stage 4. WRC: establish what the program draws, then eliminate the packet

Allow **4–8 weeks for one verified class** if the cost breakdown justifies the work. Retain `engine-wrc`, all eight EE windows and deferred XGKICK. By field 500, the shared engine had produced just 17 primitives instead of 27,283. Starting from `kernel fast`, run a **2×2 test: integer culling of empty triangles × new tile bounds**. Run 201338 enabled both changes, so neither alone can be credited with the gain (13.49 → 14.10 fields/s). Toggle registration of the native routine separately ([HANDOFF](HANDOFF.md), [native_kernel.py](native_kernel.py)).

**Do not assume `1810` draws the road.** In 152728, entry `1810 / 5C820F12789286BC` accounted for 47.91% of GIF bytes and 41.85% of time inside the measured VU scope. In a different window, 154051, the tag for the `1810 → emit 1a00` strip group had blending (`ABE`) enabled. This does not prove that the draw depends on the background, that it maps to the replaced routine `1235F1D42799E4F2` or that the material is asphalt. For a simple first test, also check `1540/c039` without ABE and possible layers `1618/16a8`. The effective state after `PRMODECONT`, `TEST`, masks, textures and Z writes matter more than the tag ([profile](android-architecture-2026-12-20.md), [tag capture](mesh_probe.hpp); recalculation in appendix item 1, §3).

In `[14320,14328)` and `[14460,14468)`, link the actual `VIF1 UNPACK` when `!dry` to the logical entry, each routine and microcode generation, kick, tag, effective GS state, draw and submission. Carry the ID through both fast and slow lookups. Use a separate target to mark coverage, color writes, Z writes and visible contribution. Check two camera angles and a previously unseen section. Rule out bodywork, trees, shadows, smoke and the HUD. If the marker picks up unrelated geometry, drop the road-specific rule and keep the general state classifier. For new hooks in `kernel`, explicitly rebuild `vif` and `vu_micro` as in the `source` variant ([instrumentation points](mobile_source.py), [build](build-pilot-variant.sh)).

**The second 2×2 experiment** separates submission from rasterization. Test A → C first using prepared reference vertices, then B and D. Use shadow mode to check equivalence and disable the second execution when timing.

| Submission / rasterization | Current compute | New pass under test |
|---|---|---|
| Original geometry and transforms | A — control | C — only drawing changes |
| Persistent vertex and index buffers, dynamic parameters | B — compact input, same pixel function | D — combined effect including transitions |

In 164451, 51,300 candidates yielded just 252 distinct combinations of positions and indices. Yet in 161941 no strip repeated all its screen coordinates, and in 165830 the `TOP+149` prediction produced exact Z for only 41,024 groups with a tolerance on XY/Q. Cache data in object space. Compare all static attributes, UVs, ADC and layout, and supply current matrices, lighting and material parameters. The diagnostic cache currently takes ADC from the finished output. The early path must derive it from the input ([experiments](android-wrc-pipeline-2026-12-20.md), [cache](mobile_geometry.hpp), [adapter](wrc_strip.hpp)).

**Early replacement contract.** In `native_strip::entry/execute`, reserve the object after validation but before the vertex loop. Initially, execute the original routine. `kick(dest)` occurs **before the final XYZ store**; `issue_kick()` sends the previous packet and `finish_kick()` completes the chain. Match the request to the bytes at actual GIF delivery, preserving original order. Compare all 16 KiB of VU RAM at kick and return, the registers, flags, two final loads, address and next branch, then the final GIF bytes and GS tail ([deferred delivery patch](../wrc-rally-evolved/patches/ps2-native-recomp-track-runtime.patch), [state validation](check_native_kernel.py)).

Once the results match, replace the expanded packet with an ordered `kMeshRun` command carrying a sequence number, object ID and generation, dynamic data, prefix, tail and immutable original for fallback. Suppress nothing until data availability is confirmed. On fallback, execute the outstanding portion exactly once without repeating signals or VU state changes. Remove the copy and redundant computation only after proving exact reconstruction is possible and no reads occur before the next overwrite. Release the slot after the last GPU submission using it completes. Change the generation on load, reset and device loss. This ensures a cache hit actually removes bytes from the queue.

#### Estimate the prototype gain and decide when to stop

For a target rate `f`, the budget is `B = 1000/f` and the required speedup is `S = T/B`. For a single limiting serial segment of duration `T`, let `p` be the replaceable fraction of **time**, `r > 1` the local speedup and `H` the added overhead in ms:

```text
T′ = T × (1 − p + p/r) + H
p_min = (1 − (B − H)/T) / (1 − 1/r)
```

If we treat WRC's 70.901 ms as one serial chain, even eliminating work entirely with no overhead requires covering **71.79% of the time**. With `r = 5` and `H = 2 ms`, the requirement rises to **93.27%**. Speeding up only half the work would leave **44.54 ms**. This is a way to test a hypothesis, not a forecast.

In practice, calculate the result separately for each serial resource and dependency chain. In 201338, the main thread needs to shed at least 2.19 ms, and the render thread has just 0.20 ms of headroom. In TOCA 2, the main thread averages 0.24 ms of headroom. If the remaining time still exceeds the budget as `r → ∞`, one class cannot solve the problem alone.

| Decision | Proposed criterion |
|---|---|
| The narrow mechanism works | B cuts the dynamic data transferred for the selected command run by at least half and reduces CPU preparation time. C cuts the median time from the start of the run to the next consumer by ≥20%. Identical commands produce zero discrepancies. |
| Expand the approach | At least three alternating A/B pairs all improve, and median field-time savings are ≥5% and above A/A noise. No sustained regression in p95/p99, the worst 100 fields or input response. A separate CPU pass may be retained if it removes a measured bottleneck and the next limit is known. |
| Invest in the shared path | Target ≥10% in-game savings in TOCA 2 and a repeatable gain in TOCA 3. On the old TOCA 2 baseline, that means ≤39.72 ms, still almost twice the budget. Recalculate against the clean baseline. After every WRC step, identify which **non-overlapping** costs could close the remaining portion of the 50.90 ms gap. |

#### Stage 4 checklist

- [ ] **By the end of week 2**, all four combinations of culling and tile bounds have been tested. The VU entry has been traced to the final draw in both eight-field windows. Time, bytes and transition costs have been measured for one class. Two camera angles and a new section revealed no false positives.
- [ ] All selected calls match on registers, VU memory at kick and return, deferred GIF contents, final RGBA/Z values and subsequent reads. Queue overflow, generation changes and unknown materials cause no skipped or repeated commands.
- [ ] For A/B/C/D with identical inputs, the record includes bytes, CPU preparation time, time through the next read and total field time. Accepting B requires ≥50% savings in dynamic bytes and lower CPU time; accepting C requires ≥20% savings in command-run time. Comparing D with the best individual variant establishes whether combining the changes is worthwhile.
- [ ] Against A with dual execution disabled, the selected variant saves ≥5% of field time while driving, passes latency checks and preserves the trajectory. This is confirmed in the original 14300–14500 window and separately on a route with steering.
- [ ] The report recalculates the gap to 20 ms for CPU, GPU and serial dependencies. It gives an upper bound on the next class's potential gain without counting time already saved.

**Next → another WRC class or Stage 6.** If no suitable command run has been identified by the end of week 2, stop specialization and revisit the cost breakdown. If B or C loses, the other variant can be accepted independently if it passes the end-to-end test. A cache hit alone does not qualify.

### Stage 5. Investigate game-specific dependencies and prepare the four Tokyo games

**R: Racing Evolution, 3–7 days.** At Motegi, a separate submission thread yielded just 20.30 versus 20.28 fields/s. The [baseline `post_present`](https://github.com/exoteric33/ps2-native-recomp/blob/157e1781de61c1b338986a8f6350024838c048f1/runtime/src/gs/gs.cpp#L1921-L1928) queues a third command before waiting. Repeat the same 640×480 blit offscreen with a final wait, then on `ImageReader`, then on `SurfaceView` without and with audio. Compare queue limits of 1/2, missed presentations and steering latency.

Correlate submission, GPU completion, `drain`, acquire, present, SurfaceFlinger and actual visibility. If the GPU is idle and the delay appears only onscreen, change the presentation path. If it persists offscreen, investigate the preceding commands. If [FrameTimeline](https://perfetto.dev/docs/data-sources/frametimeline) lacks `SurfaceView` events, use custom timestamps and an external camera.

#### Stage 5A checklist

- [x] The Motegi table covers all eight combinations: four presentation modes × queue limits of 1/2. All use identical input, internal resolution, final blit and measurement boundaries.
- [ ] Three repeats of each mode separately measure the wait for the preceding GPU job, surface acquisition and image handoff. Onscreen modes also have records of actual presentations, `acquire` errors and steering latency.
- [x] Differences between modes and the timeline identify where the main delay occurs. If the differences are within A/A noise, the record identifies the preceding work holding up the queue.
- [x] If a new presentation method is selected, it saves ≥5% of field time on `SurfaceView` with audio under the A/B rules, with no additional missed presentations, `acquire` errors or input regression. Otherwise, the control is retained and the reason recorded.

**2026-12-21 decision:** keep the presentation control. Even without a surface, `112442` spent 46.86 ms/field in compute and ended with 42 submitted pictures waiting on the GPU. Clean medians at caps 1/2 were 49.19/49.15 ms. Return to Stage 1 for the blocking GS commands in `[6500,6600)`. All 120 layer histories contained a refresh period only; steering-to-display and missed presentations remain unverified.

**Next → 6 once the entry criteria are met.** If presentation is ruled out, return RRE to Stage 1 with the ID of the blocking command run. If presentation is the cause but the fix falls short, test the next option against the same matrix. The 5A diagnosis is complete in either case.

**Sega Rally 2006, 1–3 weeks.** In 105811, rasterization accounted for 32.94 of the 36.08 ms of measured GPU time in 10310–10317. The worst window was elsewhere: 10800–10900, with a wait of about 48 ms for one read. Three-part coalescing and an early submission heuristic already exist. Isolate **coalescing on/off × early submission on/off** in one build and verify that both paths activate outside `--trace` ([measurements](mobile-performance-2026-12-20.md), [early submission](early_submit.py), [readback](depth_fifo.py)).

Capture eight fields starting at 10820 and another eight at 11020. For each of the 16 Z24 points, identify the last clear, write and copy and the first consumer. Place a copy and fence immediately after the last required write. Leave independent color work queued. A new write invalidates the prepared response. If depth is ready too late, test an exact CPU calculation for just those 16 points, accounting for alpha, palette and masks. When in doubt, use the standard readback.

**All 48 bytes of the current transfer** must match for splits of 1+1+1, 1+2, 2+1 and 3 quadwords. Check the cursor, partial-pixel carry, page boundaries, reset and moving obstacles. The goal is to cut p95 request latency by at least 25% and reduce field time. Never use depth from the previous field or substitute zeros ([FIFO model](test_mobile_fifo.py), [ARMSX2 example](https://github.com/ARMSX2/ARMSX2/blob/e101b7feae6c0b0b55b8ef7121986691591e66af/pcsx2/GS/Renderers/Vulkan/GSDeviceVK.cpp#L10570-L10665)).

#### Stage 5B checklist

- [ ] For the eight fields starting at 10820 and the eight at 11020, the last write and first read are identified for each of the 16 Z24 points. Queue time, work preceding the write, copying and CPU wake-up time are measured separately.
- [ ] All four combinations of coalescing and early submission have been tested in one build. Logs confirm activation. A correct control predating the new optimization is selected and recorded for A/B testing.
- [ ] For **every** transfer, 48 out of 48 bytes match under all four splits, including tests with resets, page boundaries and changing obstacles. The cursor, partial-pixel carry and next read match exactly.
- [ ] In 10800–10900, the median paired reduction in p95 time from the first request to receipt of all 48 bytes is ≥25%. Across 10000–11200, field time falls in all three pairs and median savings exceed A/A noise. The 11000–11100 control shows no regression beyond noise.

**Next → 6 once the entry criteria are met.** If the depth write itself consumed the savings, keep the exact FIFO implementation and measure the cost of rendering its source. Reject the candidate if even one byte differs.

**Tokyo Xtreme Racer, 1–3 weeks per game to the first profile.** After validating the shared path, extend the [pilot registry](run_pilot.py), [core selection](offline_probe.py), packaging and route. Select by loader, data layout and language. Bind the cache to a byte-for-byte match of the actual ELF. Exercise the garage, transition, race and replay first on PC without live compilation, then on ARM64. The existing 600 boot fields on PC do not establish gameplay performance ([HANDOFF, four Tokyo games](HANDOFF.md)).

| Order | Requirements before timing |
|---|---|
| [Zero](https://github.com/PipeKnight/tokyo-xtreme-racer-zero/blob/main/scripts/Inspect-Disc.py) | Boot the English PAL core instead of stopping at a blank loader screen. Check night driving and an opponent. Negative test: simulate a disc mix-up by supplying the Racer 3 disc. |
| [Drift 2](https://github.com/PipeKnight/tokyo-xtreme-racer-drift-2/blob/main/README.md) | Exit the PAL selector into the English NTSC core. First EE miss: `003E0C00`, 23 addresses. Check foliage and road edges. |
| [Drift](https://github.com/PipeKnight/tokyo-xtreme-racer-drift/blob/main/scripts/Inspect-Disc.py) | `003B2400`, 120 addresses. Prepare EE windows for the garage, first track, replay and return to the menu. |
| [Racer 3](https://github.com/PipeKnight/tokyo-xtreme-racer-3/blob/main/scripts/Inspect-Disc.py) | `00330700`, ≥128 addresses: the counter is saturated. Remove the counting limit, analyze module loading and 109,060 VU1 interpreter calls, and check highway lights and reflections. |

#### Stage 5C checklist

Use the [per-game checklists and first ARM64 diagnostics](stage-5c-2026-12-21.md#first-phone-routes) below. All four drove the full script once. All 150 image checks passed, including 25 recovered Drift images. Racer 3 still needs a fresh post-join counter and acquisition check. Check the box next to a game's name only after all four checks below pass.

- [ ] Language, video mode and the actual ELF are confirmed. A negative test with the wrong disc or a different revision prevents an incompatible cache from loading.
- [ ] The sequence “boot → garage → race → replay → menu” has run twice on both PC and ARM64 without a hang, blank screen or skipped transition. The game-specific check in the table above is complete.
- [ ] Three phone runs are saved, each covering at least 600 fields **in motion** with steering. Each records guest speed, field time, p95/p99, CPU, GPU, waits and EE/VU interpreter call counts.
- [ ] The game record includes the build ID, route, gap to its budget and the first reproducible test of the main bottleneck.

**Ready for the next stage:**

- [ ] Zero
- [ ] Drift 2
- [ ] Drift
- [ ] Racer 3

**Next → 1 for the individual game** if it is still far from full speed, or directly to 6 if it meets the entry criteria. The other Tokyo games do not block this transition.

### Stage 6 race validation with steering and audio

**Entry criteria:** three consecutive runs with steering, each at least one minute long on `SurfaceView` with AAudio, achieve ≥98% of intended speed with game-clock drift <1% and no known defects in physics, rendering or mandatory GS reads. If any run fails, return to the profile of the slowest section.

Allow **1–2 weeks per game** to validate a candidate, assuming a second device is available and excluding time to fix newly discovered defects. Run three cold and three warm tests with steering, then drive continuously for **20 minutes** under normal cooling on `SurfaceView` with AAudio. For TOCA, qualify the long grid's first minute on the same APK before [running the full recording](toca_minute.py). The dedicated runner allows 3,600 seconds; the original short probe and `screen_run.py` limits are unsuitable. At full speed, expect 60,000 or 72,000 fields in 20 minutes. Compare the opening and closing minutes, tracking clock frequencies, memory, charging and [Android thermal status](https://developer.android.com/games/optimize/adpf/thermal).

Calculate `100 × Δfields / (f × Δseconds)` separately from the ratio of game time to real time, physics updates, unique images accounting for field parity, and actual presentations. Report the median, p95/p99 for individual fields, the worst rolling 100-field window and time below target. **98% speed and clock drift <1% are entry thresholds only.** Acceptance requires the intended 50/60 fields/s with no accumulating lag, matching trajectories and checkpoint times, no unexplained pauses >100 ms, no repeated audio starvation and no audible dropouts.

Check stream startup, short writes and errors from `AAudioStream_write`, audio frames accepted and played, and the change in xruns during the race only. At 48 kHz, the stream needs an average of 960/800 stereo frames per field. In WRC 195946 the counter rose by 512 over 200 fields. That is not a count of audible clicks. A larger buffer cannot compensate for a sustained shortfall ([audio code](game.cpp), [WRC control](android-wrc-native-geometry-2026-12-20.md)).

Check multiple camera views, weather, shadows, transparency, bodywork, collisions, a grid start and the finish. Test multitouch and a gamepad: verify partial pressure, full pressure, release and steering together with throttle, brake and button inputs at the guest protocol level. Then test pause, screen rotation, backgrounding, surface restoration, saving and loading from a cold start. Before claiming compatibility, repeat on another GPU family and a second executable for each game ([acceptance criteria](HANDOFF.md)).

#### Stage 6 checklist

This is the shared pilot checklist. For [TOCA release acceptance](toca-release-2026-12-26.md#the-acceptance-races), the owner replaced the run counts below on 26 December: one cold and one warm 20-minute race per game with its exact candidate library, then separate checks on the candidate APK. Both titles must pass before either ships.

Use one checklist per **game × executable × device × driver × build** combination. Use normal cooling and 1× game speed for the final measurements.

- [ ] Complete 3 cold and 3 warm runs with steering. At least one run in each condition reaches the finish. Time, position and checkpoint order match the reference within the recorded A/A variation.
- [ ] Complete 20 minutes of continuous driving. Speed is 99.9–100.1% of nominal over the full test and 99–101% in every complete minute. Game-clock drift over the test is ≤0.1%. No simulation steps are dropped and there are no unexplained pauses >100 ms.
- [ ] Save plots of field time, game clock, unique images and presentations, p95/p99, the worst 100 fields, clock frequencies, temperature and memory. The final five minutes meet the same thresholds as the first five.
- [ ] During the 20-minute race, the `AAudio` xrun count does not increase. There are no unhandled write errors or audible dropouts. Counter readings are available and verified.
- [ ] Check two camera views, shadows, bodywork, transparency, a collision, available weather modes and a start with opponents where supported. There are no new defects relative to the reference, and mandatory GS reads match.
- [ ] Test steering under throttle, braking and simultaneous button presses on the touchscreen and gamepad. Verify partial pressure, full pressure and release for analog axes in the guest protocol.
- [ ] Pause, rotation, backgrounding, resume, finish, save and load after a cold start all pass. Updating the test build preserves data and settings.
- [ ] Save a test record with the exact configuration, IDs for all seven runs, check results and links to measurements.

**Decision.** Accept the specific configuration when every item passes. On failure, save the first problematic interval, fix the cause and repeat acceptance on a new build.

**Separate gate before claiming game compatibility:**

- [ ] Attach passing Stage 6 records covering at least two GPU families and two game executables. List only combinations that actually passed as verified.

### When to stop

After the shared prototype and the first WRC class, recalculate the remaining time for each limiting resource. Stop that branch if eliminating every confirmed candidate at zero cost would still leave more than 20/16.67 ms, or if two successive extensions fail to beat A/A noise. If world preparation is expensive, assess extracting track sections as Precursor does. If simulation dominates, assess replacing specific EE functions.

If there is still no measurable path to the budget, limit support to verified devices and games and keep the rest experimental. Reducing the presentation rate is acceptable only if clocks, physics, GS reads and audio remain correct. One completed race on a phone will provide a basis for deciding which other games should adopt the result.

## Appendix. Eight detailed technical notes

| No. | Note | What to look for |
|---|---|---|
| 1 | WRC geometry and measurements (local reference) | VU/GIF mapping, tags and ABE, counters from 162407, replacement contract |
| 2 | Other local pilots (local reference) | Race windows, test rig discrepancies, the four Tokyo games |
| 3 | Android GPUs (local reference) | wgpu, Vulkan, Adreno and Mali, ordering, Z and microtests |
| 4 | Native PS2 projects (local reference) | Racing games, GTA, Jak and other titles, APKs, forks and limits of applicability |
| 5 | PS2 emulators and alternative GS implementations (local reference) | ARMSX2, Play!, paraLLEl-GS, GameDB, FIFO and licensing |
| 6 | Commercial releases of PS2-era games (local reference) | 19 games, original platforms, remasters and developer talks |
| 7 | PS1 on Android (local reference) | GT, Driver, CTR, wipEout, SDK and engine replacements |
| 8 | PS3 on Android (local reference) | MotorStorm, Ridge Racer 7, other recompilations and emulators |
