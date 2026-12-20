# Android Vulkan profiling on Xiaomi 13 Ultra, 20 December 2026

This is a private engineering test. Do not publish APKs built with staged game code. The runs used the Adreno 740, Vulkan and offline translations. A guest video field is one timing step, which can differ from a unique displayed picture. None of these short checks certifies uninterrupted race completion, saving or full-speed audio.

## What changed

* The Android activity can run the GS consumer on its own thread. The Parallel Vulkan rendering checkbox is enabled by default with a single-thread fallback. The render worker uses the current Android surface under the surface lifetime lock. The guest releases the lock before waiting on a queue. The original software option remains available.
* A repeated synchronous graphics transfer can start work sooner, at an existing batch boundary after a long readback stall. The common pilot now covers the older WRC runtime too. This keeps command order. A small depth probe that crosses a page boundary need not disable the scheduling hint.
* For a small Z24 transfer the first blocking request takes a snapshot of the remaining bytes from the same graphics download. The emulation thread can consume the tail without a second blocking round trip. Cursor advancement still runs on the render queue. New transfers invalidate the tail. No previous frame's depth is substituted. A host test covers split reads, packed 24-bit carry, mismatched registers and oversized fallbacks.
* At native scale the shader tests triangle coverage before fetching its material. It keeps the original Z comparison, texture filters and blend equations. The private mobile specialization assumes 1×. Revisit this before enabling any higher internal scale.
* The test tools distinguish waits on a full graphics queue, downloads and presentation. A separate foreground test reports the AAudio underrun counter at field boundaries. Deltas from the paced window exclude accelerated menus. Counts reflect the driver, not a listening test.

## Sega Rally 2006

Use the local Android folder in the Sega Rally 2006 repository. The scripted input hits the accelerator and runs off the road near the end. Visually check the 10500 and 11199 checkpoints. The time trial is 1200 fields from 10000 to 11200. The target is 60 fields per second.

| Local run ID | Path | Fields/s | Wall ms/field | Main CPU ms | Download waits/field | Wait ms/field |
|---|---|---:|---:|---:|---:|---:|
| 105314 | Original compute | 13.50 | 74.06 | 24.28 | 2.99 | 49.75 |
| 110252 | Experimental hardware draws | 13.95 | 71.69 | 22.98 | 2.99 | 48.73 |
| 111227 | Tile 4 | 10.22 | 97.87 | 24.59 | | |
| 111742 | Compact sampler, tile 8 | 13.36 | 74.84 | 24.62 | 2.99 | 50.13 |
| 112328 | Coalesced reads plus early submit | 18.85 | 53.05 | 23.39 | 1 | 29.49 |
| 112633 | Also delay material loads | 18.79 | 53.22 | 27.23 | 1 | 24.57 |
| 112953 | Also tile 16 | 17.11 | 58.46 | 26.55 | 1 | 30.42 |
| screen 113919 | SurfaceView 640×480 with AAudio, O3, wider early submit eligibility, tile 8 | 19.86 | 50.36 | 27.12 | | |
| 115008 | Point sampling test, O3 | 17.65 | 56.65 | 22.02 | 1 | 34.53 |
| 115258 | Original filtering, O3 | 19.02 | 52.58 | 22.02 | 1 | 30.48 |
| screen 115643 | SurfaceView 640×480, AAudio, O3, tile 8 | 20.84 | 47.98 | 28.23 | | |

In the final screen run, fields 10000–11200 alone recorded **2300 AAudio underruns** (2684 in the full session). CPU time on the render thread averaged 8.39 ms per field. The slowest field took 112.44 ms. The nominal 20 seconds took 57.57 seconds. This is not playable. Measure wall-time audio consumption against emulated samples generated before tuning buffer size. A larger buffer cannot sustain real-time playback from a source running at one third speed.

The final two probes used the same installed APK, the same control sequence and 1204 timestamp samples out of 3376 compute passes each. Sampled GPU time per pass was 32.34 ms with point filtering and 29.59 ms with the original filtering. This is a sample of selected passes, not total GPU time per field. The point filter makes the gravel visibly grainier at field 10500. It remains a probe-only option (--point). Default filtering is unchanged. The final normal run took 63.09 seconds to simulate 20 seconds of game time. Its slowest individual field took 117.26 ms.

Do not attribute all gains to a single change. This is a sequence of trials at varying temperatures. Windowed results include audio and differ from ImageReader. The 2728 total AAudio underruns in the first screen run cover the whole session including the transition out of fast-forward. They are unsuitable for grading audio during the race. The original raw GPU timing was invalid before timestamp calibration. The wall, CPU and wait clocks are independent.

## Other games

WRC ran on the Prunières SS1 route (113255). With the car accelerating, fields 14200 to 14500 measured 10.87/50 and 45.11 ms main CPU. Field 14500 shows 64 mph off the road. The old 14800–15800 interval (11.16/50) includes the car stopped against a tree. It shows a full graphics command queue for 44.44 ms per field and zero download wait. Its bottleneck differs from Sega. Use a steering recording for a longer test. The pilot now starts measurement at 14200. Compare the moving section separately.

R: Racing Evolution (114203) reached the pack on the main straight at 54 mph. It measured 20.17/60 over fields 6300–7000. The main thread spent 22.07 ms on CPU and blocked for 27.23 ms on presentation. No download wait.

TOCA 2 (114501) measured 22.04/50 over fields 6400–7200, with 19.39 ms main CPU and 24.76 ms blocked on the command ring. Field 6500 shows the test car riding the grass at 158 km/h. The scripted input does not steer.

TOCA 3 (114724) measured 21.90/60 over fields 5500–6200. It spent 20.49 ms on the main CPU thread and 25.41 ms waiting for command ring space. Field 5500 shows 143 mph on lap 3.

For WRC, both tools also print a separate moving segment from 14300 to 14500. Run 113255 measured 10.77/50, 92.85 ms per field, including 46.89 ms of main CPU time. The 190 fields covered by complete wait windows averaged 47.43 ms of backpressure on the ring. Avoid adding clocks from different windows. Even perfect queue overlap leaves more CPU work than the 20 ms budget. This short interval cannot stand in for a complete stage.

## Next experiments

* For Sega, isolate the native 1× raster passes with the calibrated trace. Compare opaque span coverage, depth and blend output on the same road and foliage checkpoints. Require equivalent depth probe bytes before attempting to move the wait earlier. Keep tile 8 and game-selected filtering.
* For WRC and TOCA measure which batches exhaust the ring and separate time spent assembling packets on the guest thread from worker CPU and Vulkan execution. Increasing queue depth alone can add control latency. Measure it alongside throughput. For R: Racing test presentation blocking independently.
* Validate audio with the Activity and the same recording at normal simulation speed. Record the underrun delta only in the paced section. The probes run without audio. A smooth slow-motion picture or a high display refresh rate cannot establish playability.

## Reproduce

Run from the private staging directory with the environment in [VULKAN.md](VULKAN.md). The optional EE build is for the main runtime only and uses the same translated input and disc. Rerun after changing either one. Do not mix the older WRC overlay or runtime ABI with it.

```bash
bash "$src/build-vulkan.sh"
bash "$src/build-ee-opt.sh" sega
export PILOT_WGPU="$PWD/wg"
PILOT_OPT_EE=1 bash "$src/link.sh" sega arm64-v8a
bash "$src/package.sh" sega
```

Copy the APK to its per-game local folder following the Vulkan instructions. Run one command at a time with the phone connected over USB. Use the same explicit ADB path and server port on each command if using a dedicated server.

```text
python run_pilot.py sega --install --worker --waits --fast-until 9400
python screen_run.py sega --small
python run_pilot.py wrc --install --worker --waits --fast-until 12900
python run_pilot.py rre --install --worker --waits --fast-until 5500
python run_pilot.py toca2 --install --worker --waits --fast-until 5650
python run_pilot.py toca3 --install --worker --waits --fast-until 4500
```

Recreate the [comparison CSV](mobile-comparison-2026-12-20.csv) with `python compare_mobile.py sega=run-20261220-105314 sega=run-20261220-115258 wrc=run-20261220-113255 rre=run-20261220-114203 toca2=run-20261220-114501 toca3=run-20261220-114724 sega=screen-20261220-115643`. Field and timing columns describe guest simulation. Only the WRC row uses the shorter moving segment. The speedup column is the ratio of measured wall time to the nominal budget. Empty metrics are unavailable. A missing audio measurement is never a zero.

The foreground test needs an unlocked display and opens the game with sound. It uses a disposable test card or no card for WRC, scripted input and a field limit. The small surface is 640×480 with Android scaling it to the view. Omit --small for a display-sized surface. Compare only like-for-like runs. Keep a log of temperature, CPU, display and renderer settings. Run at least three times per configuration before making broad performance claims.
