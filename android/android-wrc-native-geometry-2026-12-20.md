# Android native geometry pilot · 20 December 2026

On the Xiaomi 13 Ultra (Adreno 740), WRC PAL still misses its 20 ms field budget. This is a private experiment. Keep recordings, the generated oracle, checkpoint, game and test APK local.

## What was replaced

Run 193434 identified a frequent VU1 strip program. Its translator ID is 1235F1D42799E4F2. This identifies a program on the current VU dispatch path, independently of the disc release. The [build adapter](native_kernel.py) keeps the translated implementation available for fallback. The [WRC adapter](wrc_strip.hpp) handles a full call, including register state, pipeline drain, GIF memory at kick time and the following store. It does not choose inputs by looking at reference output.

The shared [mesh cache](native_strip.hpp) keeps up to 256 strips per VU producer. Three sampled words select a slot. Count and a byte comparison of **every** source vertex determine a hit. It caches the expansion of two signed fixed-point vectors and the ADC bit per vertex. A camera, lighting or animation change can therefore affect output on every frame. Transforms, colors, UV/Q, depth and state writes are recomputed. The code still uses the shared VU arithmetic helpers. The renderer still consumes GS packets. Other VU programs, lighting setup and game logic remain in place.

Only a verified adapter may register a program. Reject unhandled lengths, overlapping input/output, out-of-range speculative reads, unsafe flag state and allocation failure. Other titles need a verified register layout and program before enabling a replacement.

## Evidence

* Run 195004 rejected the first complete version despite matching packet memory. Vector registers 30/31 and integer registers 14/15 differed. Model both extra reads at loop exit. The first pair feeds the arithmetic drain and the second remains visible in the register file.
* The [host check](check_native_kernel.py) regenerates a private reference in a temporary directory. It compares all 16 KiB at kick and at return, kick destination, registers and next hop. The expanded run passed 12,288 comparisons across 405,411 vertices including changed camera, lighting, speculative input and same-slot attribute mutation. It also checks refusal of unsafe calls. The shared cache compiles against both pinned engines.
* Phone run 195226 executes both paths on copies without submission, then sends the reference to the real GS. The last periodic sample reports 2,000,000 comparisons, zero mismatches, 41,102,943 vertices and 1,988,131 hits. This is a lower bound on calls. The cache hit rate refers to **eligible calls of this program only**.
* Phone run 195356 uses the native adapter for live output, with the same counts and zero shadow calls. Both runs matched the reference 162551 at fields 14000, 14500 and 14599. This tests one route. More stages, weather and camera changes remain open.

## Timing

Use guest fields per second. The moving window is 14300–14500, before the car stops off-road. The checkpoint runner omits audio and starts a fresh process. Times overlap. A GPU sample describes one compute pass. Do not equate it with an entire field.

| Local run | Configuration | Fields/s | Wall ms/field |
|---|---|---:|---:|
| 163259 | Earlier translated baseline, VU worker | 13.46 | ~74.3 |
| 195356 | Full replacement, VU worker | 13.49 | 74.112 |
| 195651 | Translated, single producer | 13.62 | 73.405 |
| 195535 | Replacement, single producer | 13.59 | 73.602 |
| 195946 | Activity, Vulkan, AAudio, replacement and worker | 13.39 | 74.689 |

The earlier pixel-local experiment 194815 with a partial adapter regressed to 12.21 fields/s. Keep it disabled. There is no measurable speed win from this cache in isolation. The Activity run measured 512 AAudio xruns in the moving window and 3,594 over fields 14200–15800 (14.22 fields/s). No complete stage or playability claim.

## Reproduce

From the private Android WSL build directory with the local VU recordings, pinned runtimes and a previously verified QA checkpoint at field 13900, set SRC to the absolute path of this directory containing the scripts. Build and test one variant at a time. Both checkpoint builds write the same private filename. Use the existing ADB device and port arguments on the host.

```sh
python3 -B "$SRC/check_native_kernel.py"
bash "$SRC/build-pilot-variant.sh" wrc kernel audit
# Run the checkpoint command below and check the comparison counters before rebuilding.
bash "$SRC/build-pilot-variant.sh" wrc kernel fast
# Repeat the checkpoint command and compare the three images with the translated baseline.
bash "$SRC/build-pilot-variant.sh" wrc kernel interactive
```

```text
python run_pilot.py wrc --install --worker --waits --fast-until 12900 --end-at 14600 --replay --native32 --geometry --kernel
python screen_run.py wrc --install --geometry --native32 --mesh-play
python verify_install.py wrc --install
```

The last command restores the normal pilot via an in-place install. The QA runs do not use a player save. Keep the replacement out of the default build until it has a measured benefit.

## Final tests

The wave scheduling experiment 200853 gave 9.96 fields/s. The integer coverage and tighter tile bounds experiment 201338 gave 14.10. Both matched all three reference RGB images. The coverage test filtered 2,538,315 additional triangles at a matched counter boundary. See [the handoff](HANDOFF.md) for the final measurements and reproduction steps.
