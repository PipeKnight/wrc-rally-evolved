# Android Vulkan pilot tests

See [mobile profiling results and reproduction steps](mobile-performance-2026-12-20.md) for the later scheduling, shader and foreground tests.

These are private, disc-specific engineering builds. Each APK embeds locally translated game code. Keep the APK, ISO, recordings, generated sources and signing material local. Do not upload them to a public release or player report.

## Mobile pipeline tests

Read the [raster and geometry report](android-raster-2026-12-20.md) before selecting a variant. By default PILOT_RASTER and PILOT_OVERLAY_RASTER are both control. On a freshly prepared runtime, set PILOT_RASTER=native32 for the main runtime and PILOT_OVERLAY_RASTER=native32 for WRC to build the optional optimized shader checkbox. Keep the same environment for repackaging. An old staged runtime with a different experiment is rejected. Restore its original sources before switching. The diagnostic flags --geometry and --submit are independent. Confirm their activation and compare checkpoint images. Keep all private probes separate from regular gameplay.

## Build inputs

Prepare the staging tree in the [pilot instructions](README.md) first. Use the same WRC runtime revision as the offline windows. Stage each game's original Developer Hub **icon** PNG as `local/android/launcher-icon.png` under that repository. The selector on the visible My Games card is `span.hv-ic`. The hero, store cover and SVG artwork are different assets. The release-independent local build requires that file and compares the Android resource in the signed APK byte for byte with the source. It uses both the normal and round icon declarations.

Run from the private Linux staging directory with an Android NDK, JDK, SDK tools, CMake, Ninja, unzip and curl. Set `src` to the absolute path of this directory. The Vulkan build verifies the pinned Android ARM64 wgpu-native archive, patches the private rendering runtime and links the Vulkan and fallback paths. Reuse the same local signing key to keep user data through updates.

```bash
bash "$src/build-vulkan.sh"
# Optional private optimization after a recorded probe. Use one matching disc per staging directory.
bash "$src/mobile-vu.sh" sega /private/recorded-vu1 /private/recorded-vu0
bash "$src/build-vulkan.sh"
```

Copy each private `packages/GAME/GAME.apk` to the corresponding repository's `local/android/GAME-vk-arm64.apk`. Always regenerate VU libraries when changing discs or runtime ABIs. The WRC stage overlay retains a fallback for aligned guest RAM entry points absent from the eight offline translation windows. The first 128 distinct misses are logged. This permits testing the stage without running a compiler on the phone.

## Measure

Use a single USB test phone with its own Disc.iso under the app-specific external files directory. Start one game at a time. The probe uses an isolated disposable card, or no card for WRC. It renders to a 640 by 480 Android ImageReader without AAudio. The interactive activity uses a SurfaceView and audio. Parallel Vulkan rendering is enabled by default in the 0.0.4 pilot when a surface is ready. Confirm that the real screen, input, audio and saving work separately.

```text
python run_pilot.py sega --install --fast-until 9400 --worker
python run_pilot.py sega --fast-until 9400
python timing_report.py path/to/timing.log 10000 11000
```

The runner verifies the installed APK hash against the private local build, checks direct rendering and a normal halt, and stores the command, timing log and checkpoints in the game's local Android folder. Review the pictures every time. A menu can also report full speed. `--fast-until` removes pacing and skips most presentations only during navigation. Keep this boundary identical between comparisons and well before the measured interval. `--record` captures missing VU programs for later offline compilation. `--worker` selects the benchmark's separate graphics thread. `--raster` requests an experimental hardware raster path. Both switches are opt-in. The default Vulkan path uses compute shaders.

## Interpret the counters

Each sample block spans 100 guest video fields. Wall time includes waits, pacing, checkpoint overhead and driver stalls. CPU measurements are per-field deltas of process and thread CPU clocks. Process time includes all threads, and render time is a subset of other CPU time. Concurrent times cannot be added to wall time. Inline rendering charges its work to the game thread. The highest p95 across blocks is not the p95 of the whole race.

The Vulkan timestamps cover sampled compute passes. A pass is not a frame. The report weights the duration by the number of completed samples and prints both sample and pass counts. A missing measurement is null. The asynchronous query can cross a block boundary. Presentation, transfer, hardware raster and driver costs are not fully covered. Avoid deriving GPU utilization or a complete GPU frame time from those samples. The separate display_ms timer measures the host presentation or queue call. Timing logs from before these counters cannot be retroactively profiled.


## Profile the bottleneck on the USB phone

The **Test drive** button uses automatic menu input and an isolated card. Take over the driving once the menus are done. The foreground activity needs its own interactive test. The benchmark uses scripted driving. Do not mix the two populations.

```text
python verify_install.py sega wrc rre toca2 toca3
python run_pilot.py sega --fast-until 9400 --worker --waits
python wait_report.py path/to/runtime-waits.txt 10000 11200
python run_pilot.py sega --fast-until 9400 --worker --waits --trace 10310
python pass_report.py path/to/passes.txt
```

Keep timing.log next to passes.txt. The probe saves wait counters only with --waits. The wait report weights complete windows inside the selected range by field count. Use it after accelerated navigation. A download wait means the guest is blocked on graphics data. It can include pending rendering, transfers and synchronization. It does not measure pure transfer cost. Compare it to the separate wgpu-time read-back counter, never add them.

--trace serializes the passes for eight fields starting at the requested field number. Keep those runs out of normal throughput comparisons. Both timestamp paths convert raw ticks to nanoseconds with wgpuQueueGetTimestampPeriod on the active queue. Older pilot logs without gpu_tick_ns are uncalibrated. Their CPU and wall times still work. Do not use their GPU durations. Keep logs private.

## Xiaomi 13 Ultra observations, 2026-12-20

All five direct Vulkan probes reached gameplay with the current disc routes. Visual checkpoints confirmed driving. These are engineering checkpoints, with no claim about full races or audio. A successful launch does not imply full speed.

* Sega Rally 2006, run-20261220-105314, worker and wait counters. Fields 10000–11200 took 88.866 seconds, 13.50 fields/s against a target of 60. The mean wall interval was 74.055 ms, main thread CPU 24.281 ms, render thread CPU 10.218 ms, total process CPU 37.224 ms. The slowest interval was 146.932 ms. No VU1 fallback was counted. Across 1198 fields in 85 complete wait windows the main thread spent 49.747 ms per field waiting on graphics downloads, with 2.994 waits per field. Presentation waits rounded to zero.
* TOCA 2, run-20261220-104941, worker and offline VU. Fields 6400–7200 showed 21.06 fields/s out of 50, 19.496 ms main CPU and 13.423 ms render CPU. VU1 interpreter count fell from 4,081,556 to 92. The earlier baseline shared the phone with another workload, so rerun the baseline in isolation before attributing the throughput difference.
* Sega Rally 2006, run-20261220-105811, separate calibrated profile. The device reported 52.0833321 ns per tick. The eight-field trace from 10310 through 10317 had no zero durations. It measured 36.081 ms per field across recorded GPU operations. Raster accounted for 32.9446 ms, uploads 1.2238 ms, palette loading 0.5928 ms, presentation 0.5859 ms, display 0.5209 ms, decoding 0.2035 ms and snapshots 0.0092 ms. The graphics download wait on the CPU overlaps pending GPU work. Time each side independently. No claim about total GPU utilization or exclusive transfer cost follows from this trace.

* Sega Rally 2006, run-20261220-110252, worker, --waits and --raster. The Adreno 740 enabled live hardware drawing. 13.95 fields/s, 71.685 ms wall, 48.731 ms blocked on downloads, 17.839 ms render CPU and 52.596 ms process CPU. No GPU time samples on this path. At 10500 and 11199 the checkpoint views, race times and speeds visually agree with the reference, including the scripted excursion into the grass. One pair of runs with a 3.3% throughput difference and higher CPU cost is insufficient to change defaults. The input did not cover a full lap.

Next instrument the source, address and size of each guest graphics read and its first consumer. Look for redundant reads with no intervening writes. Preserve ordering, including overlapping depth and color regions. Test any reuse against the same pictures and an untraced control. Main thread CPU alone is already above the 16.67 ms target.
