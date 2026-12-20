# Android renderer architecture review • 20 December 2026

Follow-up with [WRC pipeline experiments, cache results and replay commands](android-wrc-pipeline-2026-12-20.md).

Scope: five private ARM64 pilots tested on a Xiaomi 13 Ultra (Adreno 740), with a design meant to extend to the other four PS2 projects. No native replacement renderer has passed gameplay acceptance yet. Keep game code, assets, traces with payloads and private APKs local.

## Decision

Stop tuning the existing compute rasterizer as the primary route to real time. Keep that implementation as a correctness reference. Build two independent paths to shorten the pipeline.

1. Replace complete, recognized geometry submissions before VU execution. Reuse an indexed mesh in GPU memory and change per-draw parameters. Unknown submissions use the reference until verified.
2. Provide a mobile hardware renderer for the remaining GS commands. Keep color and depth live across compatible operations, preserve guest ordering and define exactly when a CPU read is necessary. A standalone API swap cannot reduce the cost of building geometry on the main thread.

Use the same benchmark to reject an approach early. A 50 Hz game has 20.00 ms per guest field, 60 Hz has 16.67 ms and 40 Hz has 25.00 ms. Displayed frames and simulated fields are separate counters. An uncoupled 40 fps mode needs a verified time base for physics, input, video and audio. Rendering 40 out of 50 original fields in one second of wall time would otherwise run the game at 80% speed.

## Why this direction

[Previous phone results](android-raster-2026-12-20.md) include controls and a separate foreground run. The same WRC APK went from 10.77 to 13.50 fields/s with specialized shading. With the surface and audio enabled, 72.19 ms of wall time included 54.01 ms of guest-thread CPU and 43.64 ms of render-thread CPU. They overlap. Even infinite GPU throughput cannot fix the main thread at the present workload. Sega waited about 48 ms per field in its slow window for a 4×4 Z24 query. TOCA gets blocked filling a queue. RRE waits for presentation. None of these waits by itself identifies what the GPU was executing.

## Evidence from our own phone

The [frontend probe](frontend_profile.hpp) observes **raw VIF1 UNPACK payloads** before vector execution. It compares exact byte strings for blocks at least 128 bytes long against the immediately preceding guest field, using one field to warm up. It includes word padding. The same bytes can appear with different destination addresses, formats, row registers or transforms. Some blocks can be commands or constants. The percentages do not describe the fraction of vertices that can be skipped.

The second count deduplicates qualifying byte strings inside each field before looking at repeats in the previous one. XGKICK bytes cover the output packets observed during a logical VU entry. They are separate from host GPU buffer writes. Measured thread time includes lookup, chained calls, observed kicks and instrumentation within that scope. It excludes UNPACK and host GPU work on the separate graphics worker. An input block cannot yet be attributed to an individual mesh.

| Game and local probe | Guest fields | UNPACK MiB/field | ≥128 B blocks, repeated bytes | Repeat after deduplication | Confirmed matches / all UNPACK bytes | VU scope CPU ms/field | GIF KiB/field |
|---|---|---:|---:|---:|---:|---:|---:|
| WRC 152728 | [14320, 14360) | 2.250 | 96.76% | 93.7% | 72.6% | 14.91 | 7863.8 |
| Sega Rally 152405 | [10820, 10860) | 0.442 | 86.13% | 83.97% | 50.46% | 4.754 | 1092.7 |

| Game | Entry + program ID | Calls | CPU share inside probe | GIF output share |
|---|---|---:|---:|---:|
| WRC | 1810 / 5C820F12789286BC | 134636 | 41.85% | 47.91% |
| WRC | 19A0 / F66C9F3024A1F622 | 8543 | 10.6% | 10.17% |
| WRC | 1D10 / FA6B6F1C36270A17 | 2292 | 2.87% | 5.01% |
| WRC | 0228 / B62D789B4019CE18 | 7040 | 11.17% | 3.43% |
| WRC | 1540 / 325118FA449A4794 | 1080 | 1.6% | 2.44% |
| Sega Rally | 3070 / 6E8313406B60471C | 12340 | 13.43% | 33.55% |
| Sega Rally | 3050 / B073E44FBA777FFD | 31300 | 23.99% | 31.34% |
| Sega Rally | 3070 / 384BCFDC9741F2A7 | 3145 | 4.15% | 14.56% |
| Sega Rally | 3040 / A9F67F9C6F9A3310 | 2711 | 4.01% | 5.91% |
| Sega Rally | 3090 / E15B6FFA1F4E4734 | 5106 | 3.64% | 4% |

WRC executed 321912 logical entries across 143 (program, entry) pairs. The top three by output produced 63.08% of observed GIF bytes and accounted for 55.32% of the measured VU scope CPU time. The three most CPU-intensive entries accounted for 63.63% of that time.

Sega Rally executed 89948 logical entries across 22 (program, entry) pairs. The top three by output produced 79.45% of observed GIF bytes and accounted for 41.57% of the measured VU scope CPU time. The three most CPU-intensive entries accounted for 51.43% of that time.

**First target: WRC 1810 / 5C820F12789286BC.** This entry accounts for 47.91% of observed GIF bytes. Determine what it draws using source spans and a pass-level visibility comparison before naming it terrain. Its 41.85% CPU figure is a share of the measured VU scope, not the full game or an attainable speedup. The probe itself times each call, so short calls can look disproportionately expensive. A replacement needs to eliminate downstream setup and draw work too. For Sega compare two different programs at 3070 before selecting a handler. The address by itself is insufficient.

The first WRC capture 151909 included only the slow lookup path for VU execution. Discard its program counts and timings. The independent UNPACK counts were identical on the repeated capture 152728. These short excerpts include scripted off-road travel, no AAudio, and no complete lap. Standard APKs were restored with data retained and their identity and launcher icons verified.

## What other projects actually did

| Project | Evidence | Transfer and limitation |
|---|---|---|
| GTA San Andreas PS2 Recompiled, game-specific high-level rendering | [Android report](https://github.com/batinium/gta-sa-ps2-recompiled/blob/main/docs/ANDROID.md#speed-on-phones), [mesh dispatch](https://github.com/batinium/gta-sa-ps2-recompiled/blob/main/src/game/sa_hle_world.cpp#L881-L932), [vertex cache](https://github.com/batinium/gta-sa-ps2-recompiled/blob/main/src/game/sa_hle_world.cpp#L997-L1174), [measurements](https://github.com/batinium/gta-sa-ps2-recompiled/blob/main/docs/PERFORMANCE.md#L692-L765) | Recognize the VU program and start of a mesh, move work to a vertex shader and reuse immutable buffers. Author measured 2.59 to 1.92 µs of worker time per draw across nine PC routes. On phones the report still mentions 20–40 fps in heavy scenes. No extrapolation to this device. |
| Jak 1, Precursor / OpenGOAL | [Android status](https://github.com/thebardockgames/Precursor#estado-actual), [Tfrag analysis](https://opengoal.dev/docs/porting-info/drawable_and_tfrag/porting_tfrag/), [asset extraction](https://github.com/thebardockgames/Precursor/blob/master/decompiler/level_extractor/extract_tfrag.cpp#L1971-L2005), [runtime](https://github.com/thebardockgames/Precursor/blob/master/game/graphics/opengl_renderer/background/TFragment.cpp#L403-L520) | Process static terrain on disc preparation, retain visibility IDs, upload vertex buffers once. The fork reports about 60 fps for early Jak 1 gameplay only. Level formats and code are game-specific. |
| GT3 Revisited, replacement racing engine | [Scope](https://github.com/matt-pulsipher/GT3-revisited#what-is-this), [model staging](https://github.com/matt-pulsipher/GT3-revisited/blob/master/src/render/gpu_model.cpp#L237-L344), [detail budget](https://github.com/matt-pulsipher/GT3-revisited/blob/master/src/render/detail_budget.cpp#L32-L148), [independent Android test](https://www.androidauthority.com/gran-turismo-3-android-port-recompilation-3726051/) | Prepare meshes and textures, stage uploads and budget optional effects separately from physics. A replacement engine is a larger project than a renderer. The device review is qualitative. |
| Crash Team Racing, PS1 static recompilation | [Android build](https://github.com/LorenzoAlfaro/CTRStaticRecompAndroid), [author measurements](https://github.com/LorenzoAlfaro/CTRStaticRecomp/blob/main/docs/RECOMP_LESSONS.md#L265-L355), [feedback handling](https://github.com/LorenzoAlfaro/CTRStaticRecomp/blob/main/runtime/gpu_gl.cpp#L741-L790) | Profile actual ARM64 instructions including interpreted fallbacks. The reported TV workload went from 44 to 21 ms before GLES. Separate game buffer swaps from refreshes. Preserve ordering when sampling an active target. PS1 costs differ from PS2. |
| OpenLara, new engine | [Android entry](https://github.com/XProger/OpenLara/blob/master/src/platform/android/app/src/main/cpp/main.cpp#L152-L188), [meshes](https://github.com/XProger/OpenLara/blob/master/src/mesh.h#L322-L382), [texture atlas](https://github.com/XProger/OpenLara/blob/master/src/level.h#L1644-L1707) | Turn level data into reusable buffers and atlases at load. Handle wrap, palette changes, mip borders and dynamic environments explicitly. No verified mobile speedup ratio. |
| Burnout 3 Takedawn, Xbox recompilation | [Android experiments](https://github.com/xenophobentx/takedawn/blob/main/docs/android.md#the-dips-in-traffic-a-poll-that-waits-for-the-gpu-2026-10-11-night) | On a Turnip/KGSL configuration, a status poll blocked until GPU completion. Reusing fences only at slot acquisition reduced reported p95 present from 6.94 to 0.20 ms at 2× across different runs. Check for serialization on the actual driver before changing fences. |

### Relevant backends and emulators

* [Play! mobile Vulkan](https://github.com/jpd002/Play-/blob/master/Source/gs/GSH_Vulkan/GSH_VulkanDrawMobile.cpp#L469-L589) uses three subpasses to unpack, rasterize and repack GS surfaces. It provides an example of a shared fallback for unknown draws. Review [Qualcomm's comparison](https://github.com/SnapdragonGameStudios/adreno-gpu-vulkan-code-sample-framework/blob/main/samples/sub_pass/README.md) and [Khronos measurements](https://github.khronos.org/Vulkan-Site/samples/latest/samples/performance/subpasses/README.html). Confirm tile locality through GPU counters. A Vulkan subpass does not guarantee a GMEM-only operation.
* [PPSSPP](https://www.ppsspp.org/docs/settings/graphics/#lens-flare-occlusion) uses selective CPU depth rasterization for games requiring feedback. Its [SIMD code](https://github.com/hrydgard/ppsspp/blob/master/GPU/Common/DepthRaster.cpp#L104-L269) is a design reference. PSP depth precision and conventions differ. [Dolphin's cache](https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/VideoCommon/FramebufferManager.cpp) suggests prefetching regions that are likely to be requested again, with strict invalidation.
* The [upstream backend](https://github.com/exoteric33/ps2-native-recomp#two-ways-to-draw) has an alternative PCSX2 GS. Its reported desktop results do not establish mobile performance. The [window contract](https://github.com/exoteric33/ps2-native-recomp/blob/main/runtime/src/gs/pcsx2/pcsx2_gs.hpp#L11-L19) lacks Android and the headless option reads images back. Evaluate an NDK/ANativeWindow implementation with the [existing FIFO bridge](https://github.com/exoteric33/ps2-native-recomp/blob/main/runtime/src/gs/pcsx2/wire.cpp#L451-L527). [God Hand Android](https://github.com/owaissseeee/godhand-android-port/blob/master/app/src/main/cpp/thirdparty/psx2_android_ref/pcsx2/GS/Renderers/Vulkan/VKSwapChain.cpp#L156-L177) has a working example of Android surface creation but its [ReadFifo implementation](https://github.com/owaissseeee/godhand-android-port/blob/master/app/src/main/cpp/thirdparty/pcsx2-gs-android/compat/Bridge.cpp#L465-L476) does nothing under Android. That is incompatible with Sega. Check licensing and dependency scope separately before reusing any code.

## Implementation sequence

1. **Identify a whole mesh and its lifetime.** On each pinned engine capture the originating EE call site and VIF chain, MSCAL entry, subsequent MSCNTs, vertex layout, TOP/ITOP changes, register and memory writes, texture, state and draw order. A program identity can span sky, HUD, world and reflections. Classify using a pass and resource signature. Start with one opaque, non-feedback track segment. Do not select by a disc hash or one absolute address.
2. **Shadow the reference on the same packet.** Keep the original result on screen. Prepare an immutable vertex/index buffer using object-space positions, indices, UVs, winding and per-vertex inputs. Reuse across instances with transforms and lighting supplied separately. Key the cache by decoded layout, source ranges and generation, and verify exact data on uncertain hits. Invalidate on writes, streaming, state load, device loss and format changes. Bound memory and evict only after a fence. Keep VU register, scratch, signaling and DMA effects. Compare generated vertices, clip flags, depth, command order, and all guest-visible outputs. Switching paths midway through a mesh is invalid.
3. **Move a verified pass to the hardware.** On a hit, skip the matched VU work, GIF expansion, per-primitive CPU setup, tile list generation and compute rasterization together. Keep the compatible render target live. Flush only for true hazards, and handle feedback and masks exactly. Prefer one shared Android backend and small per-game decoders. Compare against the alternate PCSX2 GS path before committing to an entire new GS. Measure upload bytes, host CPU per thread, time waiting on the queue, device GPU time per pass, GMEM traffic if available, and battery temperature.
4. **Separate Sega's dependency.** Trace the requested rectangle, Z state, last clear, every potential writer, and first consumer. If coordinates are known early, do conservative coverage and Z tests for those 16 samples on the CPU. Include scissor, partial clears, alpha rejection, depth masks, format reinterpretation, overlap and copies. If any dependency is unknown, fall back to the original read. In shadow mode compare all 48 bytes for every query, including motion, weather, menu transitions and camera changes. A predicted rectangle only schedules work. An older frame is never an answer.
5. **Account for remaining CPU work.** Obtain a symbolized host profile of the same paced window. In WRC measure the explicit interpreter range `0x00257220..0x00257600` and VIF decode outside program bodies. Preserve the compatibility override until register, cycles and memory effects are proven. In RRE distinguish present backpressure, implicit queue drains and WSI waits. In the TOCAs measure queue pressure and remaining VU fallback calls separately.
6. **Accept only verified gains.** Compare three alternating matched runs against the original on the same phone, disc, script, camera, scale and similar thermal state. Recheck after a sustained run with SurfaceView and audio. Count distinct images, guest fields per second, wall/game time ratio, worst 100-field interval, p95/p99 frame times, input response and AAudio underruns. Include steering and a finish, saving where available, and a cold restart. Use PCSX2-family emulator comparisons only at matched settings. Do not claim a CPU timing percentage as FPS. No default change on a single clip.

## Local diagnostic procedure

Use the privately staged native32 runtime, existing signing identity, local disc and installed pilot from [Vulkan setup](VULKAN.md). The [probe builder](build-frontend.sh) makes two temporary objects from the pinned runtime sources and a temporary copy of the archive. It never writes to the original engine. Use one test at a time on the authorized phone. The diagnostic APK replaces the installed pilot for the test only. Restore the standard APK even after failure. The cached microprogram path, chained entries and deferred kicks are included. The profile assumes one VU producer, no geometry thread, no live compilation and the ordinary offline path.

```bash
# From the private WSL staging directory, with src pointing at ps2-qa/android
bash "$src/build-frontend.sh" wrc
bash "$src/build-frontend.sh" sega
```

```text
python run_pilot.py wrc --install --worker --waits --frontend --native32 --fast-until 12900 --end-at 14600
python verify_install.py wrc --install
python run_pilot.py sega --install --worker --waits --frontend --fast-until 9400 --end-at 11000
python verify_install.py sega --install
python frontend_summary.py path/to/run-YYYYMMDD-HHMMSS/runtime-waits.txt
```

Add the same explicit `--adb` path and `--port` to each phone command as needed. Measurements are for this private environment. A profile run counts data and attributes CPU costs. Its timing overhead disqualifies it from speed claims. Keep reports aggregate. No external code or game assets were imported from the referenced projects.
