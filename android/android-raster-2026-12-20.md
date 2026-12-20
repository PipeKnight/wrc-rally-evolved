# Android graphics experiments on Xiaomi 13 Ultra, second session

Local tests, 20 December 2026. See [first session](mobile-performance-2026-12-20.md) for the controls. All times use paced guest video fields. Frame-count-limited instrumentation sends a scripted accelerator press and does not steer. Runs use Vulkan at native internal scale on the Adreno 740. The Android ImageReader has no audio. The screen test is separate. This report does not certify race completion.

## Where the time goes

The original Sega capture (105811) measured 32.94 ms per field in raster commands out of 36.08 ms in recorded GPU operations. Three large groups accounted for 16.95, 6.53 and 3.29 ms per field. Each used a 32-bit framebuffer and 24-bit depth. The first primitive in the two largest groups was a sprite even though the scene is dominated by triangles. The classification uses the first setup in each command as a hint. It does not imply uniform material state. These timestamps come from a serialized eight-field trace. They cannot be treated as real-time frame durations. Reproduce with `python raster_report.py path/to/passes.txt`.

## Same Sega Rally recording, fields 10000–11200

| Run | Variant | Fields/s | Main CPU ms | Waiting on download ms | Worst ms |
|---|---|---:|---:|---:|---:|
| 135335 | Control | 17.94 | 21.97 | 33.77 | 120.62 |
| 135653 | Invocation-local framebuffer and Z | 19.00 | 21.99 | 30.57 | 112.19 |
| 140017 | Full material load only after depth and scissor checks | 18.81 | 22.20 | 30.89 | 114.24 |
| 140333 | Quarter rate, triangle-only, tile 16 | 18.40 | 22.28 | 31.91 | 118.95 |
| 140644 | Quarter rate for mixed scenes without mipmaps, tile 8 | 19.06 | 22.15 | 30.27 | 116.57 |
| 140951 | Quarter rate including mipmapped scenes, tile 16 | 19.19 | 22.48 | 29.65 | 123.17 |
| 142448 | Separate VU1 thread, full rate | 16.81 | 22.07 | 37.44 | 124.94 |

An earlier full-quality control (115258) already reached 19.02 fields/s. Temperatures, operating frequencies, guest scheduling and variant order vary. Do not claim a sustained gain from single runs. For the last variant, time per sampled compute pass dropped to 25.44 ms but the result still took 62.54 seconds for 20 seconds of gameplay. Hold back the reduced resolution path.

## Compatibility

* The pixel accumulator keeps the original packed-bit changes for separate color and depth targets. It still needs equivalence checks for overlapping Z and color, frame feedback and partial transfers. Keep it private.
* Quad shading uses one sample per 2×2 block on selected large depth-tested batches. It reuses the second compute pipeline only when strips are off. Small draws, snapshots and excluded batches still use per-pixel coverage. Replicating coverage and depth can leave a seam across geometry and can affect game readbacks. It softens the cars in both TOCAs. TOCA 3 shows a broken line across the road at 5500. Original filtering and full-rate pixels remain the default. Do not present quarter-rate results as a production performance improvement.
* The WRC overlay runtime already has dedicated 32-bit and triangle pipelines. The native32 experiment enables their existing runtime selection on Android. A compilation log only proves creation. It does not count routed triangles.
* Geometry mode starts the runtime VU1 queue only with the Vulkan render worker, fences the final guest commands and joins the geometry worker before draining the graphics queue. The normal single-thread geometry path is available. The separate submit test lets the backend hand off a single ordered frame for Vulkan submission and presentation. It keeps existing readback and acquire fences. Do not sum simultaneous waits measured on different threads.

## Other games

| Game | Previous control | New trial | Observation |
|---|---:|---:|---|
| TOCA 3 | 21.90 | 23.07 | 141253, quad. 21.03 ms ring wait. 912 VU1 interpreter calls in the window. |
| TOCA 2 | 22.04 | 23.30 | 141509, quad. 21.47 ms ring wait. 92 VU1 interpreter calls. |
| R: Racing Evolution | 20.17 | 20.28 | 141718, quad. 27.74 ms present wait. Last wgpu window spent 36.14 ms per field in present, measured on another thread. |
| WRC | 10.77 | 13.53 | 142005, native32. Moving section only. 46.06 ms main CPU. Identical PNG at 14500. |

The WRC script accelerates into trees. The moving window is just 200 fields and includes off-road driving. Compare this with the same window and recording. A menu, a parked vehicle and a full stage are different workloads.

## Pixel checks

Build `c++ -O2 compare_png.cpp -lpng -o compare_png` under Linux. Use `./compare_png reference.png candidate.png`. The output is RGB only. A difference above 16 in any channel is counted separately to distinguish larger visible changes from low-level noise. No automatic visual pass is inferred from a single screenshot.

| Game and checkpoint | Trial | Pixels with any channel more than 16 levels apart |
|---|---|---:|
| Sega 10500 | Control 135335 versus 115258 | 0.0000% |
| Sega 10500 | Pixel accumulator | 0.0016% |
| Sega 10500 | Late material | 0.0000% |
| Sega 10500 | Mixed quad with mipmaps | 5.2832% |
| Sega 10500 | Separate geometry | 0.0000% |
| TOCA 3 5500 | Mixed quad | 3.5580% |
| TOCA 2 6500 | Mixed quad | 6.5361% |
| RRE 6500 | Mixed quad | 0.0000% |
| WRC 14500 | Native32 | 0.0000% |


## Full-rate mobile pipeline

The main runtime specializes address calculation and 32-bit writes. Each invocation shares the page calculation between color and Z. The Z24 case still preserves the upper byte. Bilinear taps on decoded textures use a common pair of row addresses. The original compute shader handles packed 16-bit surfaces. The fast program is restricted to scale 1, CT32 targets and Z24 or Z32 with no hardware path or strip lists. Both non-mip and mip programs must be present. The overlay engine in WRC reuses its own CT32/Z32 and triangle programs. The test option is off at startup. No user save or disc is modified.

All 2048 word offsets of a 64 by 32 page matched the two reference tables for color and depth on the host. A packaging guard rejects a mismatched host and shader. Verify the [measurements](android-raster-2026-12-20.csv) with compare_mobile.py. Missing audio in a probe is expected.

* WRC 143059 and 143543 ran on the **same APK** with the switch off and on. Moving throughput rose from 10.77 to 13.50 fields/s (+25.3%). Wall time fell from 92.881 to 74.071 ms per field. Queue full waits dropped from 47.314 to 29.456 ms within 190 and 196 fully contained fields respectively. The main thread still consumed 46.053 ms of CPU per field against a 20 ms budget. The rendering thread separately consumed 37.134 ms. These threads overlap. The images at 14000, 14500 and 14599 matched exactly in RGB. A 400-field window including the end of the run reached 13.73 fields/s and had a 314 ms spike.
* RRE 142800 with a separate submission thread reached 20.30 fields/s, main CPU 20.405 ms, present wait 28.607 ms. The difference from the earlier 20.17 result does not justify switching.

### Timing variation across the route

[Per-block measurements](android-blocks-2026-12-20.csv) divide each paced segment into 100-field intervals. Reproduce with `python mobile_blocks.py sega=run-20261220-143907` using the local folders. Only fully contained wait windows are counted. The routing logger prints one marker for every 4096 eligible batches. A zero inside a short block means no marker was printed there. An empty field indicates missing evidence.

Sega 10800–10900 was the slowest block in 135335, 143907 and the earlier real screen run 115643, reaching just 14.16, 13.10 and 11.75 fields/s respectively. The two instrumented runs waited 48.414 and 47.587 ms per field for a single readback. The screen run counted 218 AAudio underruns in those 100 fields. Capture an eight-field diagnostic trace inside that window for the next depth transfer experiment. Main-thread work alone also exceeds the 16.67 ms budget.

Sega at 11000 varied even between controls (0.0326% over 16 channel levels apart). The mobile path was within that range (0.0090% versus run 135335). At 10000 and 11199 the RGB buffers matched. The test does not rule out temporal shimmer.

### Main backend results

The numbers below compare the same route at 1×. Control and candidate use different private builds unless marked otherwise. Do not rank differences of a few percent based on a single pair. Confirmed mobile batch markers in all four logs.

| Game | Control and trial | Fields/s before → after | Main CPU ms after | Main wait ms after | Real-time target |
|---|---|---:|---:|---|---:|
| Sega Rally 2006 | 135335 / 143907 | 17.94 → 16.86 | 27.01 | 31.98 readback | 60 |
| TOCA 2 | 114501 / 144446 | 22.04 → 22.66 | 19.76 | 23.29 full ring | 50 |
| TOCA 3 | 114724 / 144225 | 21.90 → 22.22 | 20.79 | 24.14 full ring | 60 |
| R: Racing Evolution | 114203 / 144707 | 20.17 → 20.28 | 21.81 | 27.22 present | 60 |

TOCA 2 and 3 reached the same on-screen time, position and speed at their last checkpoint as the matching controls. Both still have visible differences on car surfaces. Over-16 pixel rates were 3.20% at 7199 in TOCA 2 and 3.84% at 6199 in TOCA 3. The final TOCA 2 shot shows a stationary car. Its whole route timing is not a continuous moving lap. The TOCA 3 route goes onto the grass. VU1 interpretation still occurs in both games (92 and 912 calls in the timed segments).

All three RRE checkpoints, at 6000, 6500 and 6999, matched the reference in RGB. There was no meaningful improvement to present waits (27.229 to 27.222 ms). The slowest 100 fields with the optional pipeline enabled measured 18.82 fields/s at 6300 in RRE, 20.77 at 6500 in TOCA 2 and 18.42 at 6100 in TOCA 3.

A second TOCA 3 control with the same APK (145009) and the option off reached 21.78 fields/s, versus 22.22 with the option on. 5500 matched all three runs. At 6000 and 6199, even two controls differed on the car (3.8920% and 3.3702% over 16 levels, respectively). The same-APK off/on difference was 3.2156% and 3.9375%. The controls and trial emitted different shape counts (16,555,851 and 16,556,819). Treat these as timing comparisons with visible variation, not pixel-equivalence evidence.

### Foreground audio and performance limits

Screen run 145300 used the private WRC APK with parallel Vulkan, optimized 32-bit shading requested and a 640×480 SurfaceView. Activity uses its own automatic menu cutoff at 13650 and continues to 15800. It is a separate presentation and audio check. Only the instrumentation log includes per-batch routing. While driving (14300–14500), mean wall time was 72.186 ms, main thread CPU 54.012 ms and rendering thread CPU 43.637 ms per field. The device took 14.44 seconds to advance four seconds of guest time. The AAudio counter rose from 1738 to 2284 during those 200 fields, 546 underruns. This is a driver counter, not a count of audible glitches. Do not mask the problem by muting the game or presenting duplicate frames.

The WRC graphics worker still uploads 8–10 MiB and issues over 400 compute dispatches per field in heavy windows late in the probe. CPU time spent just encoding the dispatch calls is small. The work goes into preparing inputs and executing the commands. Test compact primitive records, retained texture data and fewer passes with the same game inputs. Keep any CPU optimization of translated code separately measurable. For Sega, the guest reads a 4×4 Z24 result (48 bytes) once per field during the slow window. The queue already combines three reads. Measure the producing draws and consider isolating their dependencies. Do not substitute stale depth data or assume the transfer bandwidth accounts for the stall.

All five local APKs and their launcher icons were verified against the installed copies. The reduced quality prototypes are not installed. No public release. The experiments did not meet real-time playback, audio continuity or full-race acceptance.
## Repeat the controlled measurements

Start with the unmodified staged backend for the selected game and [build instructions](VULKAN.md). The default raster variant is control. Use PILOT_RASTER=native32 for the full-rate main pipeline or late, pixel or quad only for a controlled experiment on the main runtime. The WRC overlay uses PILOT_OVERLAY_RASTER=native32. An existing modified staging tree must be restored before switching to a different variant. The staging guard rejects mixed transformations. Rebuild the runtime, relink with the matching disc and package in the same environment. Keep all APKs, game content and translated code private.

```text
python run_pilot.py sega --install --worker --waits --fast-until 9400
python run_pilot.py sega --install --worker --waits --fast-until 9400 --native32
python run_pilot.py toca2 --install --worker --waits --fast-until 5650 --native32
python run_pilot.py toca3 --install --worker --waits --fast-until 4500 --native32
python run_pilot.py rre --install --worker --waits --fast-until 5500 --native32
python run_pilot.py sega --install --worker --waits --fast-until 9400 --geometry
python screen_run.py sega --install --small --geometry
python run_pilot.py rre --install --worker --waits --fast-until 5500 --submit
python run_pilot.py wrc --install --worker --waits --fast-until 12900 --end-at 14600
python run_pilot.py wrc --install --worker --waits --fast-until 12900 --end-at 14600 --native32
python screen_run.py wrc --small --native32
```

For quad use a dedicated experimental build and add --quad --tile 8 or --quad --tile 16. The pixel accumulator is part of that build even with --quad omitted. Restore the control APK before ordinary play. All measurement switches apply only to the instrumentation run unless an Activity setting is explicitly selected. Keep the same phone, game disc and input timing. Record fields 14300–14500 for WRC, before the scripted car stops. --end-at 14600 truncates the accelerator hold after the measured interval. Do not mix in the end of the longer route. For timing comparisons inspect every run's checkpoints and confirm the worker and queue messages. Average FPS by itself cannot validate audio, geometry or speed.
