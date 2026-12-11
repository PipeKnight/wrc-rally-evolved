# Windows 11 probe

## Disc matrix

| Disc | Setup | Native run |
| --- | --- | --- |
| `SCES-53247` v2.00, PAL | ISO inspection and Windows x64 build passed | Finished Monte Carlo SS1 in 12:44.72 on Direct3D 12. The post-race profile loaded after a full restart. |
| `SCES-53247` v1.01, PAL | ISO inspection selected the same Windows runner by exact ELF comparison | Finished Monte Carlo SS1 in 12:50.86 on Direct3D 12. The post-race profile loaded after a full restart. |
| `SCES-53680`, French retail edition | Inspector accepts the retail serial | Requires a complete image for a real test. |

The ZIP and 7z each contained the same 3,691,479,040-byte v2.00 ISO. The separately supplied v1.01 ISO is 3,670,540,288 bytes. Both European discs have the same boot ELF and a 57-file directory listing. `SYSTEM.CNF`, the `DVD.BIN` index and the length of the `DVD.DAT` archive differ. Each launch keeps using the selected disc for assets. Four synthetic tests cover cache reuse across revisions, separate slots for different code of the same size, incomplete builds and reuse of previously prepared runners by exact ELF comparison.

## Baseline with ps2-native-recomp v0.0.5

The pinned backend translated the disc's boot ELF to one C++ unit. The entry point is in the packed loader at `0x00642848`, and the first load segment declares an empty executable region starting at `0x00100000`. The loader populated that region during startup. The runtime first compiled the newly loaded code at `0x00100008` on frame 22 and compiled additional code windows as the game initialized.

On the RTX 4070, the Windows x64 runner opened a Direct3D 12 window and ran 4,600 PAL guest frames. The disc was read and the game initialized its IOP and GS. The renderer reported only 17 primitives and produced no menu capture. The run stopped at the requested frame limit. See the local log under `local/qa/boot-001/logs/`.

A headless run with the software renderer and IOP tracing read the game's packed data, including interface resources and localization, and reached a controller RPC. The last observed RPC was sent to the IOP endpoint at `0x0004477C` and returned. That finding locates current startup activity but does not establish a cause for the blank window. The trace is under `local/qa/software-002/`.

A second windowed run used the software renderer, reused the translated code cache and started with an isolated memory card path. It reported the same 17 primitives and 302 SIF call commands before reaching the 1,350-frame limit. No frame or memory card was created. The title screen has not been reached with either renderer.

The v1.01 run also reached its 1,350-frame limit with 17 GS primitives. A short software run with the fast-forwarding of wait loops disabled reached 850 frames and reported the same GS primitive count. Both v1.01 runs ended with the main thread around the same SIF wait path seen in v2.00.

## GIF path status

The newer backend snapshot reported an unfinished VIF1 interrupt handler on both discs. The handler started GIF channel 2 in chain mode, then waited for `GIF_STAT.OPH` and `GIF_STAT.APATH`. The runtime consumed the DMA payload synchronously and never exposed the path ownership bits. The [PCSX2 GIF implementation](https://github.com/PCSX2/pcsx2/blob/master/pcsx2/Gif_Unit.h) provides a reference for when those bits are asserted.

The local backend patch exposes Path 3 ownership for an estimated duration when an unmasked transfer submits data. After the patch, v2.00 drew 249,495 GS primitives in a 2,000-frame software run and reached language selection. The v1.01 Direct3D 12 run reached the same screen and handled scripted controller input through the profile name screen in 3,050 frames. A v2.00 software run with a formatted scratch card and scripted input also reached the profile name screen. Runtime logs and captures are local under `local/qa/snapshot-005/`.

Both revisions initially logged failed IOP allocations after loading the sound modules and continued into the user interface. The v2.00 software capture showed vertical streaking in the intro video. In a 3,930-frame follow-up, the profile keyboard responded to direction buttons and character selection, while labels such as the Enter key were hidden.

## Intro, IOP memory and profile reload

The intro expands video fields by drawing from a texture into the same GS surface. The software renderer now snapshots the source texels for the consecutive expansion sprites and invalidates the snapshot on a texture flush, transfer, state load or the end of the sprite group. Changing IPU DMA completion timing produced identical frames. The software fix removed the widespread vertical streaking on both PAL discs. Captures are under `local/qa/media-v1-sw-feedback/` and `local/qa/media-v2-sw-feedback/`.

The IOP runtime now frees the stack of a temporary module start thread when it returns. A synthetic module test checks both removal of the thread and recovery of the stack memory. The `0x2FE00` allocation from `IOP_SNDM` subsequently succeeded on both discs. Requests for `0xBA200` and `0x86300` still fell back to a smaller `0x8000` buffer. Both revisions supplied nonzero PCM at startup and during the test runs. The logs and chip output are under `local/qa/audio-alloc-v1/` and `local/qa/audio-alloc-v2/`. Full audio parity remains open.

The English console setting restored the menu labels. Each disc wrote a new profile to its own formatted test memory card. A fresh process read each card and reached the main menu without entering a name again. Finland SS1 Parkkola ran on both discs, with a running stage timer, controller response and active SPU2 voices. Both editions also started Germany SS1 Bosenberg. The original retail discs and primary player data were untouched.

## Stage rendering and live translation

A Monte Carlo SS1 trace showed that VU1 sometimes reused the previous triangle strip's final vertex while already sending texture coordinates for the current strip. The runtime now reads the pending XGKICK packet at the next kick or at the end of the VU1 program. On the same Monte Carlo frame, the software trace drew 23,985 triangles before and after the change. The number of triangles with an edge longer than 500 pixels dropped from 22 to zero. The compiled VU1 path also drew zero such triangles in Direct3D 12 on that frame. Both PAL discs were driven on the stage with the fix enabled.

The engine can reload EE code at the same address during a stage. An earlier test spent approximately 47 to 53 seconds on each successive translation at `0x00257220`. The launcher now enables an entry-specific fallback. When native code is still unavailable after a second miss at the same entry, execution there proceeds in the interpreter for the rest of the run. In a v2.00 run with the stage translations removed from the cache, the first compile took 55 seconds. The next miss at that entry logged the interpreter fallback and the game advanced by 1,090 frames. Existing translations continue to run natively.

## Monte Carlo finish and save reload

Both revisions completed all five sectors of Prunières in Single Stage. The local test driver supplied ordinary controller inputs and used the game's Select reset after going off course. The long runs resumed from test checkpoints and used an additional interpreter range for the known live translation site. A separate cache test above exercises the shipped automatic fallback.

The v1.01 run finished in 12:50.86 and the v2.00 run finished in 12:44.72. Each displayed the first-finish Ford Focus RS WRC reward. Accepting the reward through the regular runner wrote the respective test memory card. A new process then booted each revision with the saved card and no emulator state loaded. The Unlocks screen showed three miles driven, 20 total points and 20 unspent points on both cards. The original v2.00 profile showed zero miles and points in the same screen. The Ford Focus RS WRC was available in the car selection menu on both cold boots. The times were slower than the entries in the stage high-score table. These runs verified persistence of completion progress and rewards. Reload of a qualifying stage time remains open.

## Windows package and display

The Easy Setup profile passed validation against the RecompLauncher JSON schema.

The preview contains a portable Windows x64 launcher and an Easy Setup ZIP. The ZIP was extracted into a separate directory and its setup arguments were used to download the toolchain and build the runner from a retail ISO. The launcher inspected both tested ISOs from a path with spaces. On an RTX 4070, the Direct3D 12 launcher created windows at 3840×2160 and 3440×1440 with 4× internal scaling and a 16:9 picture. The output also supports 4:3. Ultrawide windows preserve the configured picture aspect.

## v0.2.0 audio and shadow report

The December 7 check used the PAL v2.00 DVD, Windows 11, and an RTX 4070 with Direct3D 12. The matched runs resumed Monte Carlo SS1 (Prunières) at guest frame 5410, held Cross through frame 5949, and ended at frame 6810. Both kept a 1600×900 window and the same widescreen setting. Nine frames were captured in a separate pass at each scale. The player's exact stage and camera were unavailable.

### Audio delivery

The 2× and 4× runs produced identical 28-second SPU2 WAVs. The Windows audio queue still ran dry at both scales. The longest gaps in the serial runs began during synchronous live translation at EE entry `0x00257220`.

| Internal scale | Serial run, estimated queue silence | Control with the existing interpreter range |
| --- | ---: | ---: |
| 2× | 34.14 s (1 underrun) | 0.06 s (1 underrun) |
| 4× | 46.65 s (2 underruns) | 0.00 s (0 underruns) |

The control used `PS2_INTERP_RANGE=00257220,00257600` and produced the same SPU2 samples as the serial runs. This isolates a cause of audible gaps for this route. The recording is a stereo mix, so it leaves individual pace-note playback unverified. Starting in v0.2.1, the launchers default to interpreting this small guest range on `SCES-53247`. An explicit `PS2_INTERP_RANGE` still takes precedence.

### IOP sound allocations

The allocator probe attributed both failures to the same `IOP_SOUND` call site. The v0.2.0 runner had `0x84D00` bytes free across the IOP heap and a largest contiguous region of `0x71900` bytes. Those limits were below both requests.

The game looked up `USB_driver`, the name declared in the IRX header. File-based module loads registered `USBD` from the filename. The lookup therefore missed and the game loaded a second copy. The module-name patch uses the declared name for both disc and buffer loads and keeps the filename as the fallback for an absent or empty name.

With the patch, both PAL revisions initialized using one USB-driver load. Free IOP memory at the first large request rose to `0xA5400`, with a largest contiguous region of `0x92000`. The `0xBA200` request still fell back to `0x8000`. The later `0x86300` request succeeded on both disc revisions. The v0.2.1 launcher rebuilds existing runners to apply the updated patches.

### Shadows

At stage times 00:08.72 and 00:17.32, Direct3D 12 drew a harder outline on the car shadow at both 2× and 4×. The outline at Direct3D 12 1× resembled the softer shadow in the native-scale software renderer. Disabling `PS2_SCALE_EDGES` at 4× left the hard outline visible in the same captures. The matched 2× and 4× runs also recorded the same 10,199 invalid GIF Path 2 register writes. The checks do not establish that the GIF warning explains the shadow edge or that this is the player's specific artifact.

The GS draw trace showed a small render target filtered in place and then projected onto the road with subtractive alpha blending. The v0.2.1 shader filters those mask texels on the original grid. At 4×, the mean absolute channel error against the software reference in the two shadow crops fell from 6.09 to 5.07 and from 2.12 to 1.84 on an 8-bit scale. The full scene stays upscaled. The 1× comparison remains the closest reference, and the GIF warnings are still present.

The local captures, allocator logs, and audio traces are under `local/qa/report-184977/`.

## v0.2.1 Linux co-driver and 4K report

A 16-second Monte Carlo SS1 run from the same diagnostic state produced byte-identical SPU2 WAVs on Windows and Ubuntu 24.04 in WSL with SDL X11 and PulseAudio. The co-driver bank and lookup table were present. The worker waited on a semaphore with playback still marked active. During a fresh stage load in Finland, WRC terminated that worker while it was waiting, then restarted and signaled it for the first phrase. The runtime left a stale waiter behind, so the signal was spent on a thread that had no pending wait. The runtime now removes the old waiter on termination, skips stale semaphore entries from older states, and rejects duplicate starts of active threads. The synthetic thread-manager test covers both start APIs and the terminate, restart, and signal sequence. [PS2SDK thread manager](https://github.com/ps2dev/ps2sdk/blob/master/iop/system/threadman/src/thbase.c)

In the matched Monte Carlo test, temporarily waking the affected worker allowed the old runner to start one channel-23 buffer, then it stalled again. With the start check in place, the worker started seven buffers across both SPU2 addresses and reached key-off. The temporary diagnostic wakeup applies only to the test state.

On the v2.00 DVD, a Finland SS1 course load from the stage-selection menu reproduced the missing voice. With the launch and terminate fixes together, the same route started 13 voice buffers by the end of the run. This test entered the stage with a newly initialized co-driver bank.

On Windows 11 with Vulkan and an RTX 4070, a 4K window averaged 20.00 ms per frame at native internal resolution and 22.53 ms at 4x over matched frames 5500–6010. At native resolution the test maintained the game's 50 Hz cadence. The experimental hardware rasterizer did not improve the native run. RecompLauncher now exposes native resolution as an explicit setting. The WSL installation exposes software Vulkan, so these measurements leave the reported RTX 3050/Xorg setup unverified.

## v0.2.2 release retest

The v0.2.2 Windows runner cold-booted both retail DVDs (v1.01 and v2.00) using copies of their existing memory cards. Both runs reached the Unlocks screen and displayed the previously earned 3 miles and 20 points. These runs verified loading existing progress. They did not write new race results.

Over the same 4K benchmark interval, v0.2.2 averaged 20.34 ms per frame at 2× internal resolution on the RTX 4070 under Windows. The published v0.2.2 AppImage upgraded the cached Linux runner and started the v1.01 retail DVD for 120 guest frames on Ubuntu 24.04 under WSL. Native Linux graphics performance on the player's hardware remains unverified.

A separate WSL run with the v0.2.2 runner, the v2.00 DVD, X11, software rendering and PulseAudio resumed a Finland SS1 checkpoint before the start. The co-driver voice started twice on the expected SPU2 channel and PulseAudio received the stereo mix. The SPU2 WAV was byte-identical to the Windows Direct3D 12 run from the same checkpoint and input. The device queue ran dry repeatedly during the WSL diagnostic run, so uninterrupted playback on an accelerated Linux desktop still needs verification.

## Rendering throughput and engine audio

On an i7-12700 and RTX 4070 under Windows 11, identical Monte Carlo SS1 input was replayed from the same checkpoint with Vulkan. Timing covers guest frames 5500–6010 with the runtime's speed limit disabled. The PAL game's normal budget is 20 ms per frame.

| Output | Internal scale | Rendering helpers | Mean frame time | p95 frame time | Mean wait for window thread |
| --- | ---: | --- | ---: | ---: | ---: |
| 3840×2160 | 1× | Off | 14.65 ms | 20.21 ms | 0.13 ms |
| 3840×2160 | 2× | Off | 18.60 ms | 23.91 ms | 3.64 ms |
| 3840×2160 | 3× | Off | 19.36 ms | 23.23 ms | 6.17 ms |
| 3840×2160 | 4× | Off, initial and repeat | 21.19–25.41 ms | 25.44–31.36 ms | 9.26–11.13 ms |
| 1920×1080 | 4× | Off | 23.01 ms | 34.20 ms | 9.89 ms |
| 3840×2160 | 4× | Tile lists and GPU submission | 13.23 ms | 15.13 ms | 0.23 ms |

The renderer already has separate threads for emulation, vector processing and drawing. The pinned backend also has optional helpers for building tile lists and sending command buffers to WebGPU. The two helpers together reduced the measured window wait at 4×. The smaller output window still had substantial wait at the same internal scale. These measurements cover the whole rendering pipeline, including CPU preparation and submission.

A separate ten-frame Vulkan timestamp capture at 3840×2160 measured a median of 1.74 ms in rasterization at 1× and 8.46 ms at 4×. The final presentation pass took about 1 ms at both scales. Two matching 4× framebuffer captures, at guest frames 5600 and 5800, were byte-identical with and without the helpers in the threaded capture runner.

Separate runs kept the normal speed limit and recorded the SPU2 mix before host playback, plus the samples sent to the audio device. The Monte Carlo 1× and 4× runs produced byte-identical SPU2 WAVs with and without the helpers. At 4× on Vulkan, the baseline turned 11.97 seconds of game sound into 16.77 seconds at the device and stretched 14.72 seconds of that output. With both helpers, the output was 12.16 seconds, of which 0.75 seconds was stretched, with zero underruns. Direct3D 12 at 4× went from 12.93 seconds of stretched output and one underrun to 1.92 seconds and zero underruns. On Finland SS1 both Vulkan 4× runs already averaged about 20 ms per frame and produced matching SPU2 WAVs. The optimized run used more aggregate CPU time in that lighter scene. The result isolates host playback timing as a cause of distorted audio during slow frames and leaves the player's exact audio report open.

The local Windows candidate passed two normal launches against the same prepared runtime and a direct launch at 4×. A normal launch at 3× respected an explicit `PS2_GPU_SUBMIT_THREAD=0`. The patch check recognizes the loader-stack patch after the later thread-start patch has changed its context, so a normal launch can reuse the prepared source tree. Under WSL, the Linux patch loop applied all eight patches to a fresh copy of the backend and skipped all eight on the second pass.

## Native-scale performance on integrated graphics

The same Monte Carlo SS1 interval was measured at 1× on Windows 11 with the i7-12700. `PS2_GPU_LOW_POWER=1` selected the physical Intel UHD 770, as confirmed by the runner log. The 1080p RTX 4070 control used the same disc, checkpoint, input and translation cache.

| GPU and backend | Output | Mean frame time | p95 frame time |
| --- | ---: | ---: | ---: |
| RTX 4070, Vulkan | 1920×1080 | 12.21 ms | 14.49 ms |
| UHD 770, Vulkan | 1920×1080 | 38.74 ms | 43.79 ms |
| UHD 770, Vulkan with both rendering helpers | 1920×1080 | 38.82 ms | 44.02 ms |
| UHD 770, Vulkan | 1280×720 | 33.87 ms | 39.21 ms |
| UHD 770, Direct3D 12 | 1920×1080 | 34.70 ms | 46.51 ms |

The speed-limited 1080p RTX run held 20.05 ms per frame on average with zero audio underruns. On the UHD 770, the 1080p and 720p Vulkan runs averaged 38.75 and 33.70 ms respectively. The 720p run stretched 11.97 seconds of source audio to 20.60 seconds and still recorded one underrun. Lowering output resolution helped the integrated GPU, while enabling the two preparation helpers at native scale provided no measurable benefit in this case. These are desktop Windows runs. The reported Zorin/Xorg laptop, its selected graphics adapter, laptop power limits and native Vulkan driver remain unverified.

A short native-scale UHD 770 timestamp trace at 1080p put the median raster dispatch total at 19.7 ms and the presentation pass at 7.0 ms. Texture decoding and palette loading each took about 5.4 ms. Multiply this backend's raw Vulkan timestamp deltas by the adapter period from `vulkaninfo` before converting to milliseconds. The UHD 770 reported 52.0833 ns per tick, compared with 1 ns on the RTX 4070. The pass totals identify GPU work to investigate. The uninstrumented frame times above measure gameplay throughput.

At 1080p on the UHD 770, the existing strip-list layout and disabling split tiles both averaged about 39 ms. The experimental fixed-function rasterizer averaged 58 ms. These variants leave the renderer defaults in place. The SPU2 WAVs from the paced RTX and UHD runs were byte-identical across output resolutions and backends.

## Palette loading on the UHD 770

The GS palette shader now shares the search for the last writer among all 16 entries in a palette bank. Both supported palette widths start on bank boundaries, including when a load wraps across the end of the palette. The first chunk has no preceding loads and skips the shared lookup. Subsequent chunks reconstruct their initial values directly from the preceding source record, as before.

On the UHD 770 at 720p and 1×, the same Monte Carlo frames 5500–5780 improved from 35.94 to 34.20 ms on average, with p95 falling from 39.01 to 36.99 ms. The rebuilt Windows runner used the embedded shader. Two matching guest framebuffer captures were byte-identical before and after the patch on Intel. The same two frames matched in separate Vulkan runs on the RTX 4070 using the candidate as a shader override. The Windows package rebuilt an existing runner from the new patch set and launched both retail ISO revisions on Intel Vulkan. The WSL patch check applied all nine patches to an original backend and skipped all nine on its second pass.

With the lighter Crisp presentation filter and normal game timing, the UHD 770 averaged 30.31 ms on Monte Carlo SS1 and 27.20 ms on Finland SS1 at 720p and 1×. Both runs still had audio underruns. The PAL performance target remains 20 ms per frame on the integrated GPU, with continuous audio on a completed stage and confirmation on the reported Linux laptop.

A separate opaque-triangle depth experiment first picked the visible triangle for each pixel, then shaded it once. It was limited to batches with disjoint colour, depth and texture ranges and opaque depth-writing triangles. The off/on comparison measured 32.25 and 32.49 ms on the same interval. A separate shader experiment switched nonmipmapped triangles to point filtering and averaged 29.60 ms, compared with 31.59 ms for the same Crisp output and normal texture filtering. The renderer keeps normal filtering and the existing depth path.

## Lower-cost raster and texture experiments

Measured the same Monte Carlo segment on the UHD 770 using Vulkan, native GS scale and 720p Crisp output. Two raster prototypes shade selected depth-tested triangle batches once per 2×2 block and expand the sample into the original GS buffers. Sprites and HUD draws still run at full resolution. The second version also launches workgroups with one invocation per 2×2 block. The matching capture at frame 5800 retains the car, HUD and scenery, with visibly coarser terrain and foliage. At normal game speed it averaged 29.45 ms over the longer frames 5500–6010 interval, with one audio underrun and 18.19 seconds of stretched output from about 12 seconds of game sound.

| Experiment on frames 5500–5780 | Control | Enabled |
| --- | ---: | ---: |
| Coarse shading with idle lanes | 32.19 ms | 31.09 ms |
| Coarse shading with compact workgroups | 32.58 ms | 30.33 ms |
| Batched texture decode dispatches | 31.64 ms | 32.43 ms |
| Skip proven identical cached VRAM uploads | 32.11 ms | 32.02 ms |
| Keep colour and depth in shader registers between shapes | 32.21 ms | 31.72 ms |

Batching texture decodes reduced dispatches from 32,247 to 2,944. Tracking exact cache identities skipped 12,308 of 130,053 checked uploads (64.2 MB of cached source data) during the short run. Captured frames 5600 and 5800 matched the control byte for byte in the decode, upload and register-cache experiments. The timing differences did not establish a repeatable frame-rate gain.

Combining compact coarse shading with point filtering on the affected triangles averaged 28.93 ms. A separate variant that allowed large render-target sprites to use the same path averaged 29.75 ms and selected the same 3,200 batches in this sample. The sprite restrictions kept those effects on the original path in this scene.

A threaded offscreen control removed presentation while keeping the same Vulkan adapter and emulation interval. It averaged 29.94 ms per frame with the current runner, 28.56 ms with compact coarse shading, and 30.47 ms with batched decoding. Diagnostic runs that deliberately discarded the corresponding compute work took 16.09 ms without rasterization and 29.11 ms without texture decoding. The diagnostic frames are incomplete and serve only to locate the cost. The performance target remains 20 ms with the full frame and uninterrupted audio.

## Comparing Vulkan rasterizers on the same scene

Captured the ordered GIF transfers and GS memory for Monte Carlo fields 5601–5612 from the native runner. The v8 GS dump includes a PAL mode tag for scanout and contains game data, so it remains local. The runtime depth round-trip shortcut was disabled for the capture and matched native controls. Built [paraLLEl-GS at `cc6184a`](https://github.com/Arntzen-Software/parallel-gs/commit/cc6184a) in standalone mode and measured the native-resolution replay after shader warmup. Each pass produced all 12 scanouts and waited for the Vulkan device to finish. The final Intel scanout and native capture showed the same car, HUD and in-game timer, with differences in shading and scanout.

| Renderer and adapter | Mean time per field across two passes |
| --- | ---: |
| Native runner, Intel UHD 770, emulation and offscreen rendering | 30.67–31.27 ms |
| paraLLEl-GS, Intel UHD 770, offscreen GS replay | 76.04–77.38 ms |
| paraLLEl-GS, NVIDIA RTX 4070, offscreen GS replay | 28.16–30.72 ms |

This compares replay of one race segment with a native run over the same fields. It does not measure a fully integrated alternate renderer or test audio. The standalone replay numbers include reading and decoding the dump. Wider routing through the existing fixed-function rasterizer also ran slower on the UHD 770, at 54.64 ms per frame versus the 31.55 ms Vulkan control over frames 5500–5780 at 720p. The current Vulkan renderer remains the default. The 50 Hz target and the reported Zorin/Xorg laptop remain open for validation.

A shader experiment skipped texture coordinate interpolation on untextured triangles and sprites. Frames 5600 and 5800 remained byte-identical to the control, but average frame times of 31.76 and 32.35 ms overlapped the 31.55 and 32.58 ms control runs. The shader change stays local.

## Rendering cost by primitive and depth format

Replayed native GPU work on the UHD 770 at internal scale 1×. The Monte Carlo capture at game frame 5752 took 28.96 ms, of which the raster-only replay took 19.14 ms. Skipping sprite-only runs reduced the complete replay to 20.76 ms. The Finland capture at frame 9782 took 33.74 ms, with 17.67 ms for raster alone and 13.97 ms for decode alone. These are isolated replay timings with memory restored every iteration. They identify work to optimize and do not represent the live frame rate.

The main depth-writing triangles used the 32-bit GS depth format and `GEQUAL`. All 61,084 such triangles in Monte Carlo and all 35,616 in Finland had vertex depth within 24 bits. Other draws set or tested higher values. The hardware prototype therefore routed low-depth batches through fixed-function rasterization and used a reserved value for imported depth outside their range. It kept the original 32-bit word for that reserved value on writeback. On Monte Carlo this routed 15.2 million shapes through fixed-function rasterization over 370 frames, but required 3.9 million draw calls to preserve ordering. It averaged 41.21 ms per frame, compared with 54.95 ms for the same hybrid rasterizer without the low-depth route and 31.68 ms for the current compute renderer. The hardware capture also introduced a visible stippled pattern around the car's shadow at frame 5800. The prototype stays local.

Separate compute pipelines for triangle-only and sprite-only batches averaged 30.98 ms and 31.78 ms respectively, versus 31.68 ms for the general pipeline over matched Monte Carlo frames 5500–5780. Enabling both averaged 31.13 ms and yielded byte-identical captures at frames 5600 and 5800. The paced run still had one audio underrun and stretched about 12 seconds of game sound to 18.1 seconds. These prototype gains leave the 50 Hz target open.

## Native-scale texture decoding on Intel Vulkan

On integrated Intel Vulkan adapters at 1× on Windows, the runtime decodes textures in 8×8 tiles and skips full-texture decoding when a batch is expected to sample little of the texture. Tiled traversal changes where adjacent shader invocations read, then stores the decoded pixels in the original row-major layout. The integrated change reduced the paced UHD 770 frame time in Finland SS1 from 26.73–27.32 ms to 22.84 ms at 720p. Monte Carlo SS1 improved from 30.31 to 26.00 ms at the same settings. The Finland run had no audio underruns, although about 12.8 seconds of game sound still played over 15 seconds. Monte Carlo had two underruns totaling about 0.43 seconds.

The compiled Windows candidate matched both native control frames in Finland (9650 and 9800) and Monte Carlo (5600 and 5800) byte for byte on Intel. The matched Monte Carlo frame at 5800 retains the original shadow under the car without the stippled pattern from the hardware prototype. The Finland SPU2 PCM matched the control. Two RTX 4070 captures matched the earlier controls as well. A packaged Windows build prepared and launched both PAL DVD revisions (1.01 and 2.00) at 1× on the UHD 770. All ten runtime patches applied to the pinned source and passed the reverse check in launcher order. The pace, audio and full-stage target remain open on the UHD 770 and the reported Linux laptop.

## Palette loading with a CPU prefix table

The GS emits long sequences of palette loads. The CPU now records the last load for each 16-entry bank at the start of each chunk in one forward scan. The shader reads those indices directly and still reconstructs entries from the same immutable texture records. A synthetic comparison covered both palette widths, wrapping banks and boundaries up to the runtime's maximum command size.

On the UHD 770, the same native-scale replay of Monte Carlo frame 5752 reduced palette work from 3.716 to 0.623 ms and total replay time from 24.467 to 21.432 ms. The final GS VRAM fingerprint matched. The paced 720p runs averaged 24.51 ms in Monte Carlo and 21.65 ms in Finland, versus 26.00 and 22.84 ms in the prior build. Monte Carlo had zero audio underruns during this matched sample. Finland had one of about 10 ms. Audio still stretched in both. On the longer Monte Carlo interval through frame 6810, the new average was 21.75 ms and p95 was 27.02 ms, versus 22.13 and 28.35 ms previously. The longer run had one underrun of about 20 ms.

The Intel captures at Monte Carlo frames 5600 and 5800 and Finland frames 9650 and 9800 matched the prior renderer byte for byte, including the car shadow at frame 5800. Both stages also produced identical SPU2 PCM in the matched capture runs. The two Monte Carlo frames also matched on the RTX 4070.

The same build prepared and directly launched both PAL DVD revisions through the portable Windows executable. Windows and AppRun recognize the earlier palette patch after its history scan has been replaced, so repeated setup reuses the prepared source tree. AppRun's patch loop applied all eleven patches to pinned files and left those files byte-identical on a second pass.

In separate Monte Carlo probes, retaining only effective taps when a bilinear weight is zero saved about 0.7 ms and kept both test captures byte-identical. Testing destination alpha before interpolation and rejecting triangles that cover no native samples also kept the captures identical. Their run times fell within the current variation, so these changes remain local.

## Native bilinear sampling experiments

Compared the 4-bit and 8-bit texture address calculations against the GS layout tables. All 663,552 test cases matched, including complete pages, different row widths, page crossings and the VRAM wrap. The shader prototype shares the address calculation across the four taps of a bilinear sample and omits taps with zero weight.

On the UHD 770 at 1× and 720p, the prototype averaged 23.28–24.11 ms over Monte Carlo frames 5500–5780 without a frame-rate cap. Controls averaged 24.80–25.13 ms. Replaying the same GPU work at frame 5752 reduced raster time from 19.342 to 18.772 ms and total replay time from 21.355 to 20.772 ms. Both replays produced the same final GS VRAM fingerprint.

The paced Monte Carlo run averaged 22.72 ms versus 22.88 ms for its control. Finland averaged 21.18 ms versus 21.05 ms. Both tests still had audio underruns and time stretching. Frames 5600 and 5800 in Monte Carlo and 9650 and 9800 in Finland matched the controls byte for byte, including the shadow under the car. The paired SPU2 captures matched on both stages. The prototype stays local while the paced tests show little change.

A separate prototype stored the bounding boxes for large batches in a contiguous array so the shader could test coverage before reading a full primitive record. The same GPU replay averaged 21.528 ms with the array versus 21.411 ms without it, with matching final VRAM fingerprints. The live replay averaged 24.52–24.76 ms versus 24.12–24.15 ms. The prototype stays local.

## Presentation and large sprite dispatch

On the UHD 770 at 1× and 720p with Crisp output, the median across ten instrumented Monte Carlo frames was 19.728 ms for GS raster dispatches and 0.543 ms for presentation. Reusing the address calculations in the presentation shader gave 0.544 ms and matched every window pixel in those ten frames. Omitting zero-weight reads in the presentation pass took 0.656 ms and changed up to four pixels per frame by a single channel level. Both variants stay local.

A separate compute entry point rendered large standalone sprites directly to their native rectangles without building or walking tile lists. The replay produced the same final VRAM fingerprint and the two native Monte Carlo frames and paired SPU2 audio were byte-identical to their controls. Total GPU replay time was 21.413 ms versus 21.377 ms. The windowed probe averaged 24.00 ms versus 24.12 ms. These timings leave the normal tile renderer in use for sprites.

A shader specialization for batches with one indexed texture format covered about 6.4 million shapes in the short Monte Carlo run. It averaged 24.17 ms versus 24.19 ms in the same runner with the specialization disabled. The two native control frames and SPU2 PCM matched. The specialization stays local.

## Native triangle masks and lower-cost scene rendering

A CPU mask recorded native coverage for triangles with at most four pixels on each side. The raster shader could reject uncovered samples before loading GS setup. It marked 7.28 million triangles in the short Monte Carlo run, including 1.44 million with no covered samples. Frame time rose from 23.83 ms to 25.61 ms. Restricting the probe to 2×2 boxes averaged 26.07 ms. The GPU replay matched the final VRAM fingerprint, and Monte Carlo frames 5600 and 5800 and their SPU2 PCM matched the control. The mask stays out of the default shader.

Rebuilt the coarse shading prototype on the current palette and decode code. Horizontal pairs averaged 25.52 ms and 2×2 blocks averaged 25.60 ms versus 26.12 ms in their 720p control. At 960×540 with point filtering on the selected coarse batches, the paced Monte Carlo run averaged 23.34 ms versus 24.16 ms, and the paced Finland run averaged 20.87 ms. Monte Carlo had one audio underrun and Finland had two. Both stretched the audio. The car shadow at frame 5800 kept its overall shape, while the roadside and foliage became visibly blockier. These variants remain local. The full-quality frame and normal-speed audio still exceed the 20 ms budget on the integrated GPU in the measured sections.

## Native 32-bit color and depth specialization

The native-scale Intel Vulkan renderer on Windows now selects a specialized compute pipeline for 32-bit color and depth batches with scissor-clipped primitive bounds and no active scan mask. It shares the GS page calculation between both targets and uses the fixed 32-bit layouts for framebuffer operations. The CPU tables and the new address calculation agreed on 110,592 color and depth cases, including page crossings and the VRAM wrap.

On the UHD 770, Monte Carlo frame 5752 took 20.307 ms to replay on the GPU, down from 21.424 ms. Raster work went from 19.396 to 18.242 ms, and the final VRAM fingerprint matched. The paired paced probes at 720p went from 23.07 to 22.34 ms in Monte Carlo and from 21.20 to 20.33 ms in Finland. A stage recording was running on the RTX 4070 during those comparisons. The control and specialized captures and SPU2 audio matched on both stages. The matched Monte Carlo capture at frame 5800 retains the car shadow. The paced runs still stretched audio and had underruns.

A local input recorder drove the opening of Monte Carlo SS1 and recorded the pad state at each input change. The same 300 frames replayed on the UHD 770 with all 20 game-state checkpoints matching, both on the baseline and with the specialized pipeline. Excluding startup frames, the baseline replay averaged 23.55 ms per field at 720p. The portable Windows package prepared and launched both PAL DVD revisions using the specialized pipeline on the UHD 770. Test recordings and captures are local.

## Longer input replay and raster follow-up

Recorded Monte Carlo SS1 from frame 5410 through frame 31831. The QA driver stopped after repeated recoveries and the run yielded a partial stage recording. Replaying its prefix restored the game at frame 25020. From there, the updated QA driver held Select across successive input intervals, returned the car to the road and reached 31 mph by frame 25520. The long performance replay uses the ordinary runner and the original 1,308 game-state checks through frame 25020.

At 1× and 720p on the UHD 770, the windowed replay matched all 1,308 checks. Across frames 5500–25020, the mean was 22.47 ms and p95 was 26.66 ms. The presentation log counted 19,563 pictures in 440.07 seconds, or 44.45 presents per second. Fixed 500-field intervals ranged from 37.87 to 50.00 fields per second. The slowest began at frame 14000. The audio device received 392.20 seconds of game sound over 441.36 seconds, with one underrun of about 290 ms and 297.65 seconds of stretched output. An RTX 4070 stage recording was active on the same host. This run covers about six and a half minutes of game time before the saved recovery point.

The corrected QA recording continued from frame 25020 to the stage results at frame 56290. The result screen listed all five splits and a total of 16:50.00. The recovery and finish were recorded on the RTX 4070, and the earlier Intel performance trace ends at the recovered checkpoint. The two recordings provide a route from the stage start to the finish.

On the current 32-bit raster path, three variants of indexed bilinear sampling took 20.443–20.622 ms in a replay of Monte Carlo frame 5752, compared with 20.290 ms for the control. Compacting empty strip workgroups skipped 81,936 of 124,205,484 examined workgroups and left the total GPU replay essentially unchanged at 20.693 ms versus 20.650 ms. Both probes produced the same final VRAM fingerprint as their controls.

A triangle-only shader tested edges before loading GS setup and reduced the isolated raster time from 18.427 to 17.829 ms. The corresponding unpaced window run showed no improvement. The GPU tests ran alongside a stage recording on the RTX 4070. Matched guard frames and SPU2 audio were byte-identical with the triangle and strip prototypes. Neither has been enabled in the portable runner.

A paced replay from frame 13980 repeated the slowest section on the UHD 770. Across frames 14000–14499, the control averaged 23.87 ms after the concurrent RTX recording ended. Using the submit helper alone averaged 22.76 ms, the tile helper alone averaged 22.79 ms, and both together averaged 22.70 ms. Tracking triangle-only batches as shapes were appended and using both helpers averaged 22.14 ms, with a p95 of 22.86 ms. Caching native depth within disjoint batches and using both helpers averaged 22.85 ms. All sample runs produced byte-identical SPU2 audio before host playback. The best run still missed the 20 ms real-time budget. These modes remain disabled in the default configuration.

Compared the RGB pixels in the two supplied shadow captures at Monte Carlo frame 5800. The portable runner's native 32-bit compute path, the tracked-triangle prototype and the depth-cache prototype each matched every pixel in the 512 × 510 Intel CLUT reference with the smooth car shadow. The fixed-function hardware prototype produced the pattern beneath the car and stays disabled.

Windowed captures and timed runs use separate replays of the same input. The window host disables its threaded emulation path whenever `--frames-dir` is set, even when only one frame is requested. The performance runs leave that option unset and verify the run against the recorded game-state checkpoints.

The separate Intel capture replay matched all 2,084 checks from the recovery checkpoint through frame 56291. Its finish screen at frame 56290 showed the same 16:50.00 and five splits as the RTX 4070 recording. Together with the 1,308 checks before recovery, this covers stage start to finish on both adapters with the recorded input.

The threaded replay also matched all 2,084 checks. After the other test processes exited, the last 19,486 gameplay fields averaged 25.64 ms (39.0 fields per second), with a p95 of 29.91 ms. This sample covers frames 36800–56285. Earlier fields in that run overlapped the capture and layout probes and were excluded from the timing. The audio device recorded zero underruns over the threaded replay. Stretching was still active during slow scenes. During three one-second samples late in the stage, Windows attributed 75–77% of the Intel 3D engine to the runner.

A separate threaded replay of frames 25020–36800 ran alone and matched all 785 checks. After the first 80 fields, it averaged 23.99 ms with a p95 of 29.17 ms. Combining the isolated intervals from the two runs gives 39.96 fields per second and 29.71 ms p95 over 31,186 fields after recovery. The recovery replay logged one startup audio underrun of about 300 ms.

A checkpoint from the recovery segment matched the original recording through frame 33995 on the RTX 4070. A matched UHD 770 replay of frames 34000–34499 averaged 24.81 ms on Vulkan with 28.07 ms p95, and 24.49 ms on Direct3D 12 with 37.27 ms p95. Deferring the material load until after the native depth test in the triangle shader averaged 23.58 ms versus 23.74 ms for its shader-override control, with p95 of 26.21 and 26.08 ms. All four runs captured identical SPU2 audio before host playback.

On frames 14000–14499, switching from the default split 8-pixel tile layout to lists per 8-pixel strip moved the mean from 22.18 to 22.53 ms with the triangle prototype and both helpers enabled. The 4-pixel split and strip layouts took 28.07 and 29.37 ms, and the 16-pixel layout took 32.29 ms. The repeated default layout took 22.44 ms. The SPU2 captures matched across the layout runs. The paced renderer retains the default tile layout.

A local diagnostic counted successful surface presents in both the ordinary path and the submit helper. The table uses complete reporting intervals from each 620-field replay. The measured fields exclude the startup and shutdown portions.

| UHD 770 mode | Frames 14000–14499 | Presents/s | Frames 34000–34499 | Presents/s |
| --- | ---: | ---: | ---: | ---: |
| Both helpers disabled | 24.58 ms | 40.08 | 24.38 ms | 39.97 |
| Both helpers enabled | 22.87 ms | 42.96 | 23.65 ms | 41.15 |
| Both helpers and triangle-only batches | 22.20 ms | 44.14 | 22.98 ms | 42.16 |

No surface present failed in the sampled intervals. The three modes produced identical SPU2 captures within each replay. All modes still stretched host playback on these sections.

The triangle and helper prototype subsequently replayed the full recovery segment and matched all 2,084 checks. At 1× on the UHD 770, the same 31,186-field interval improved from 39.96 to 44.51 fields per second, with p95 changing from 29.71 to 26.28 ms. The prototype also averaged 44.51 successful surface presents per second and recorded no failed presents. The audio device logged one startup underrun of about 320 ms and stretched playback during slow sections. A live review reported car-shadow flicker around stage time 16:32.20 in this run. The screenshot comparison at frame 5800 covers a separate rendering case. The prototype remains local while the temporal shadow report is investigated.

## Native car-shadow flicker at 16:32.20

Captured 19 consecutive fields at Monte Carlo SS1 around the supplied screenshot. The native Vulkan controls matched byte for byte with the prototype, with field blending disabled and with the depth transfer cache disabled. Direct3D 12 showed the same stripes along the shadow edge. Independently replaying the recorded GIF transfers through paraLLEl-GS also showed the stripes at 16:32.22.

The raster trace identified a subtractive textured shadow drawn against 32-bit depth with GEQUAL. On the affected pixels, the shadow projection can fall one depth unit behind the road. The shader accepts that one-unit tie at 1× only for the matching colour and depth formats, alpha blend, framebuffer mask and shadow texture. The stored depth still comes from the original projection. The compiled fix changed seven of the 19 fields and removed the stippled edge in the reported scene. Earlier Monte Carlo frames 5600 and 5800 and Finland frames 9650 and 9800 retained byte-identical images.

## Stable 40 FPS target on integrated graphics

The full UHD 770 prototype replay averaged 44.51 successful presents per second after recovery. Of its 694 complete one-second reporting intervals, 86 fell below 40. The lowest reached 33.24 presents per second around the village at guest frame 51200. This replay preceded the native shadow fix. It identifies sections for retesting and leaves the stable 40 FPS target open.

Rebuilt the prototype with the shadow fix and compared exact shader operations for source-over blending, blend operand selection and alpha testing. At frame 14250, the combined shader override reduced isolated GPU replay time from 20.639 to 19.871 ms with the same VRAM fingerprint. In separate paced runs using embedded shaders, the combined variant improved frames 14000–14499 from 22.39 to 22.03 ms and frames 34000–34499 from 23.40 to 23.04 ms. The latter improved p95 from 25.40 to 24.99 ms. Both pairs produced identical SPU2 audio. The live replay still needs to pass the lowest-throughput village section and the full stage.

A short replay from frame 50780 covered the village where the earlier long run fell below 40. After the first 70 fields, the lowest measured one-second intervals were 46.21 FPS for the control, 46.58 for the combined shader, 46.31 for pretransfer grouping and 46.39 for the repeated control. Mean frame times in the matched 830-field window were 21.11, 20.83, 21.08 and 21.14 ms. SPU2 samples and the isolated frame 51220 VRAM fingerprints matched. Pretransfer grouping moved 115,486 independent uploads and lowered command counts, with essentially the same paced times as the control. These short runs establish local headroom and do not account for the stalls seen in the full replay.

A continuous Monte Carlo SS1 replay on the UHD 770 used Vulkan at 1× and 720p, both rendering helpers, the corrected shadow shader and the combined pixel operations. It matched all 3,392 checkpoints through the results screen with on-device audio playback and no picture or audio capture. Before frame 25020, all 398 complete one-second intervals after warmup cleared 40 FPS. The mean was 48.41 successful presents per second, the minimum was 41.29, and the 95th-percentile field time was 22.61 ms.

Over the full stage, the mean was 39.13 presents per second and 575 out of 1,278 complete intervals missed 40. The lowest reached 9.15 FPS and p95 was 42.56 ms. No surface presents failed. Windows samples during the largest stalls measured 98–100% host CPU utilization from concurrent race tests and compilation, with WRC using only 28–40% of the Intel 3D engine in those samples. The village averaged 39.39 FPS across 22 complete intervals in this run. The available system samples establish contention during the middle of the stage. They do not cover every slow interval.

The device received 1,017.62 seconds of game sound in 1,300.39 wall-clock seconds, with two underruns totaling about 0.34 seconds. Audio stretching preserved pitch and extended the output during the slowdown. The uninterrupted replay confirms the stage result and leaves the full-stage 40 FPS acceptance criterion open. Repeat the performance run with the CPU idle before starting the game and log concurrent host activity throughout.

Integrated the triangle and pixel optimizations into the portable Windows runner. The launcher prepared the retail disc, then direct launch selected the UHD 770 on Vulkan, activated the triangle path and ran 750 fields. The new build matched the corrected shadow reference pixel for pixel at Monte Carlo frame 54844 on Vulkan at 1×, 2× and 4× and on Direct3D 12 at 1×. These captures used the single-threaded host and serve as image comparisons. Verified the pinned patch sequence and the upgrade from the previous runner revision for Windows and AppRun.

A paced control, portable build and repeated control averaged 23.81, 23.61 and 24.29 ms over the same 830 village fields, with p95 of 29.00, 28.17 and 31.11 ms. Other compilation activity continued on the host. The short A/B run confirms that the packaged runner activates the tested path and shows that the stage still needs a repeat under controlled load.

The follow-up full replay used the v0.2.3 renderer with a diagnostic counter for successful surface presents. It ran Monte Carlo SS1 at 1× and 720p on the UHD 770 with Vulkan and both rendering helpers. All 3,392 game-state checkpoints matched. The runner averaged 45.85 FPS over 1,094 complete one-second intervals. Of those intervals, 90 fell below 40, the lowest measured 30.95 FPS, and field time p95 was 25.75 ms. No surface presents failed.

Windows sampled total host CPU utilization every twelve seconds. In the 223 intervals bracketed by readings at or below 40% total CPU, the mean was 46.62 FPS. Six intervals fell below 40 FPS and the minimum was 38.93. Other activity continued on the host, and the sampling cannot resolve short bursts between readings. The audio queue recorded zero underruns and zero dropped samples. It played 1,017.62 seconds of game sound over 1,109.72 seconds of wall time with time stretching. The test verifies a completed stage with continuous audio and leaves strict 40 FPS pacing open.

## Repeat of the slow Monte Carlo sections

Replayed two sections of the full recording where the release build fell below 40 FPS. Both sections used 1× internal resolution on the UHD 770. The table shows the measured wall time per field after warmup and the lowest complete one-second interval. Two passes bracket the alternatives at 720p.

| Graphics setup | Frames 14080–15249 mean / p95 | Lowest FPS | Frames 37880–38999 mean / p95 | Lowest FPS |
| --- | ---: | ---: | ---: | ---: |
| Vulkan, 1280×720 | 22.23 / 23.00 ms | 44.03 | 24.25 / 26.98 ms | 35.83 |
| Vulkan, writes on the rendering thread | 23.82 / 30.19 ms | 32.73 | 31.96 / 51.27 ms | 13.51 |
| Direct3D 12, 1280×720 | 27.81 / 32.97 ms | 34.30 | 28.65 / 39.59 ms | 32.08 |
| Vulkan, 640×480 | 21.35 / 22.27 ms | 45.75 | 22.77 / 24.90 ms | 40.09 |
| Vulkan, 1280×720 repeat | 22.17 / 23.00 ms | 44.10 | 23.37 / 25.65 ms | 38.88 |

The 640×480 window cleared 40 FPS in all 48 complete intervals across the two sections. The later section had zero audio underruns with that window size. The smaller output retains the native GS raster resolution. All variants replayed the same input and executed the same number of guest cycles within each section.

Also compared a backport of upstream [tile binning](https://github.com/exoteric33/ps2-native-recomp/commit/99c285a62bd88a5b88bc6c30c1735f5f96a0c99c), [primitive records](https://github.com/exoteric33/ps2-native-recomp/commit/30b9aaf4a9fcde15572e2457a3666b8fba54c171), [GIF register triplets](https://github.com/exoteric33/ps2-native-recomp/commit/89ac149dd286d3e5f8925843a7faaa50d002547d) and [presentation shader](https://github.com/exoteric33/ps2-native-recomp/commit/df87b0537a25232190c810b3f6ae56fdb6b7b868) changes. At 720p the control runs averaged 22.09–22.37 ms in the first section and 23.44–24.22 ms in the second. The backport averaged 22.29–22.37 and 23.94–24.12 ms. It matched every pixel in 19 shadow guard frames at native scale. The timings leave the release renderer in place.

A full stage replay at 640×480 output and 1× internal resolution used the same release renderer, Intel Vulkan adapter, and recorded input. It matched all 3,392 game-state checkpoints and averaged 47.68 FPS over 1,053 complete one-second intervals. Of those intervals, 31 fell below 40. The lowest reached 35.30 FPS and field time p95 was 24.25 ms. There were zero surface present failures, audio underruns, or dropped samples. The device played 1,017.62 seconds of game sound over 1,067.80 seconds of wall time with time stretching. The earlier 720p run averaged 45.85 FPS and had 90 intervals below 40. Background load differed between the full runs. Both matched short comparisons favored the smaller window.

Of the 341 complete intervals bracketed by total host CPU samples at or below 40%, three fell below 40 FPS. This subset averaged 47.74 FPS, with a minimum of 39.40. The packaged Windows launcher accepted `--window-size 640x480 --render-scale 1`, selected the UHD 770 on Vulkan and completed its 180-field startup check. The new choice is appended to the display setting so existing choice indices keep their values.

An isolated GPU replay around stage frame 38744 spent 21.478 of 24.133 ms on raster work. Two of its largest mixed batches contained 10,662 triangles and 6 lines, and 7,473 triangles and 42 lines. An alternate shader used the native triangle routine for such batches and kept the existing path for other shapes. With the same external shader validation settings on both runs, the original and alternate shaders took 24.302 and 24.228 ms for the GPU replay. They agreed on the resulting VRAM fingerprint. The small timing difference leaves this variant in local QA.

## Native-scale 16-bit sprites

Compared two changes in the embedded renderer on Intel Vulkan. One specializes native bilinear sampling of packed PSMCT16 texels and skips redundant taps. The other lets a single large bilinear PSMCT16 sprite use the existing transient texture decoder. In an isolated replay of Monte Carlo SS1 frame 38744, those changes reduced GPU time from 23.824 ms to 23.176 ms and 22.314 ms respectively. Enabling both took 22.544 ms. A repeated control took 23.823 ms. All five replays agreed on the complete GS memory fingerprint.

Separate paced runs used 640×480 output at 1× and the same input over fields 37880–38999. The figures come from successful surface presents and exclude either GPU profiling or picture capture.

| Variant | Mean FPS | Lowest complete interval | Intervals below 40 FPS | Field time p95 |
| --- | ---: | ---: | ---: | ---: |
| Control | 43.87 | 39.70 | 1 of 24 | 25.04 ms |
| Transient decode | 46.70 | 42.60 | 0 of 22 | 23.55 ms |
| Packed sampler | 45.11 | 40.95 | 0 of 23 | 24.43 ms |
| Repeated control | 43.80 | 39.70 | 2 of 24 | 25.12 ms |

All four paced runs completed the same number of guest cycles with zero failed presents, audio underruns, or dropped samples. Separate native captures with each change matched the control pixel for pixel in all 19 fields around the reported car-shadow flicker.

With transient sprite decode enabled, the full Monte Carlo SS1 replay on the UHD 770 at 640×480 and 1× averaged 49.10 successful presents per second. All 1,023 complete one-second intervals cleared 40 FPS. The lowest reached 40.99 FPS and field time p95 was 22.69 ms. The replay matched 3,392 game-state checkpoints and the final cycle count. Audio played 1,017.62 seconds of game sound in 1,036.33 seconds of wall time with time stretching, zero underruns and zero dropped samples. The previous full replay used the same route and display settings and averaged 47.68 FPS, with 31 intervals below 40. Host load differed between the full runs. The paced A/B runs bound the renderer's gain on the repeated section.

The portable runner enables transient decode for single large bilinear PSMCT16 sprites at 1× on Windows Intel integrated Vulkan adapters. It retains the existing decode coverage and texture bounds checks. `PS2_GS_DECODE_SPRITE=0` disables the new path for comparison. The packed sampler remains in local QA. The packaged launcher prepared a PAL 2.00 disc, rebuilt the runner cache, and completed a 180-field direct launch on the UHD 770. The pinned Windows and AppRun patch sequences accepted both the upgrade and a repeated installation check.

## Native triangle tile bounds

Profiling after the sprite change identified the largest remaining dispatch at Monte Carlo frame 38744. It spent about 3 ms on a batch of 10,662 bilinear triangles and six lines. The tile builder now narrows triangle bounds to the native pixel grid when the vertex-to-sample range keeps the shader's edge products exact. It also checks the bounds of triangles spanning two tile columns. The path is enabled at 1× on Intel integrated Vulkan adapters on Windows and uses the existing raster shader. `PS2_GS_TILE_BOUNDS=0` restores the previous bounds.

| Isolated GPU replay at frame 38744 | Total GPU time | Largest batch entries |
| --- | ---: | ---: |
| Default tiles, control and repeat | 22.260–22.345 ms | 93,296 |
| Tighter tile bounds | 21.933 ms | 84,423 |
| Tighter bounds including two-column triangles | 21.834 ms | 80,026 |
| Two-row lists, control and repeat | 22.476 ms | 315,995 |
| Tighter bounds per two-row list | 21.747 ms | 233,953 |

All replays produced the same final GS memory fingerprint. At 1× and 640×480 in the paced comparison, the two-column variant reached 47.45 FPS with a 43.23 FPS minimum and 23.11 ms field time p95. The controls averaged 46.88–47.11 FPS, with minima of 42.67–42.75 FPS and p95 of 23.40–23.49 ms. The two-row variant reached 47.81 FPS and a 43.43 FPS minimum. The early Monte Carlo and Finland measurements stayed near their 50 Hz pacing limit with both variants. Each variant matched all 19 Monte Carlo shadow fields and both Finland captures. A synthetic bounds check preserved all 675,605 covered native samples across 18,000 triangles for both layouts. The runner keeps its current list layout and applies the two-column bounds improvement. The separate two-row lists remain in local QA. The slowest sections stayed below the PAL cadence.

The portable Windows launcher prepared and directly launched the PAL 2.00 disc. Its generated runner used the tightened bounds by default, repeated the 80,026-entry batch, and matched the reference GS memory fingerprint. Both launcher patch sequences passed the upgrade and repeated installation checks.

## Native bilinear reads from decoded textures

The native 32-bit raster pipeline now shares two row addresses across the four taps when sampling a standard decoded texture. It uses the same integer buffer bounds and bilinear interpolation as the general sampler. Native textures supplied by the existing cache and transient sprite decoder qualify. HD texture overrides continue through their existing path.

At Monte Carlo frame 38744 the isolated GPU replay took 21.518 ms with the scoped shader override, down from 22.245–22.332 ms for the controls with the same validation settings. The unscoped shader took 21.468 ms. Combining the wrap calculations for both coordinates took 21.404 ms. Skipping redundant decoded taps, extracting colour channels through shader built-ins, and skipping interpolation for constant texels failed to improve on the shared row addresses. All variants produced the reference VRAM fingerprint.

Four paced runs with embedded shaders used the UHD 770, Vulkan, 1× and 640×480 on fields 37880–38999. The controls averaged 47.46–47.56 FPS with minimums of 43.07–43.14 FPS and p95 of 23.10–23.12 ms. The candidate averaged 48.50–48.53 FPS with minimums of 44.58–44.77 FPS and p95 of 22.21–22.30 ms. The first candidate run had a 0.32-second audio underrun during a graphics wait immediately after loading the mid-stage state, before the measured interval. The repeat recorded no underruns. The candidate matched all 19 Monte Carlo shadow fields and both Finland captures.

With the same sampler, using 8×4 groups inside 8-pixel tiles took 21.028 ms in the isolated replay against 21.053 ms for 8×2 groups. Four-pixel tiles took 29.050 ms and sixteen-pixel tiles took at least 31.844 ms across the tested group heights. The portable runner keeps its 8-pixel tiles and two-row groups. Both pinned launcher patch sequences passed the upgrade and repeated installation checks. The Windows EXE prepared and directly launched the PAL 2.00 disc on Intel Vulkan.

The complete Monte Carlo SS1 replay with the decoded filter and the tighter tile bounds averaged 49.54 FPS, with a 42.06 FPS minimum and a 21.90 ms field time p95. All 1,014 complete one-second intervals cleared 40 FPS. All 3,392 checkpoints and the final cycle count matched. The audio device received 1,017.62 seconds of game sound in 1,027.15 seconds of wall time, with zero underruns and zero dropped samples. The previous full run, before the tile and filter changes, averaged 49.10 FPS with a 40.99 FPS minimum and a 22.69 ms p95. Both full runs used the UHD 770 at 1× and 640×480. Host load varied between runs. The slowest interval of the new run covered fields 51647–51690 in the late village section.

## GPU submission on the slowest Monte Carlo intervals

The full native-filter run identified two different timing profiles. Around frames 36069–36111, a field took 23.48 ms with 10.70 ms of emulation-thread window wait. Around frames 51647–51689 in the village it took 23.73 ms with 8.99 ms of window wait. The short village replay from a checkpoint averaged 49.96 FPS over all 16 complete one-second intervals. In the corresponding 43-field slice its window wait averaged 0.01 ms. Windows recorded five concurrent compiler or race-test processes in two samples near the village interval in the full run. The counters establish that the isolated village replay has headroom, without assigning the full-run slowdown to a single process or cause.

| Relative texture decoding coverage | GPU replay at field 36092 | GPU replay around field 51663 |
| --- | ---: | ---: |
| 2, control and repeat | 21.591–21.630 ms | 16.312–16.383 ms |
| 1 | 22.367 ms | 16.457 ms |
| 3 | | 16.929 ms |
| 4 | 21.746 ms | 17.455 ms |
| 8 | | 16.918 ms |

All coverage variants matched their respective control's final GS memory fingerprint. The isolated replay measures GPU work with VRAM restored before each iteration. The standard coverage remains 2.

The slower middle section reproduced with diagnostics. The window thread was busy throughout the slow interval, with three submissions per field. In the submit worker, `wgpuQueueSubmit` and command-buffer release took 15.99–16.59 ms per field in the three slow reporting blocks. Buffer writes took 2.38–2.71 ms. Acquiring and presenting the window took under 0.04 ms per field each. Moving the CPU tile preparation ahead of the submit wait and turning off the runtime timestamp queries left the paced mean at 21.22 ms and 21.14 ms, respectively, versus 21.18 ms for the control. These diagnostic options remain local.

A diagnostic that merged adjacent vertical blank and present work found no eligible pair carrying pending graphics work in this replay. The paced control, merge candidate, and swapchain latency of three averaged 21.21, 21.16, and 21.16 ms per field, respectively. Their final 4 MiB GS memory dumps matched byte for byte. The latency-three run logged one 20 ms audio underrun. The release settings are unchanged.

The detailed GPU replay of field 36092 measured 21.559 ms for all GPU work, 19.075 ms for rasterization alone, and 0.871 ms for decoding alone. The five longest raster runs totaled 10.48 ms. Each was dominated by bilinear-filtered indexed triangles with depth tests, using PSMT8 or PSMT4 textures. The final GS memory fingerprint matched the other runs at `29bfd5c34f325c49`.

## Native 32-bit lane order

At 1× on Intel Vulkan, 8-by-2 raster workgroups now map adjacent lanes to consecutive GS words. The mapping is a permutation of the original 16 sample locations. The generic renderer and the higher internal scales use their existing coordinates. A layout check covered all 8,192 addresses over four GS pages. The color and depth offsets agreed with the original swizzle, including its depth block XOR.

The field 36092 replay exercised six local shader changes with validation enabled. Vector color modulation, common blend equations, and sequential triangle edge rejection took 22.094, 21.867, and 21.930 ms, respectively, against controls of 22.001–22.059 ms. Loading texture setup after the depth test and reusing the destination color during a masked write took 22.415 and 22.484 ms against controls of 22.261–22.311 ms from a closer checkpoint. The closer checkpoint rebuilt more cached textures. Comparisons use the same checkpoint and command sequence within each pair.

Reordering the lanes took 22.001–22.012 ms from the closer checkpoint. Calculating the contiguous word offset directly reduced that to 21.970–21.975 ms. Both reached 20.76–20.78 ms across 520 paced fields, within 0.02 ms of each other. The launcher patch uses the smaller lane permutation. The isolated variants produced the reference GS memory fingerprint.

With the shaders embedded in fresh builds, two controls on fields 35980–36499 presented 46.34 and 47.11 FPS, with p95 field times of 24.39 and 23.95 ms. The candidate runs presented 48.10 and 48.61 FPS, with p95s of 23.89 and 23.15 ms. The slowest measured complete one-second intervals reached 42.96 FPS for both controls and 43.25 and 44.04 FPS for the candidates. All four ended with identical guest cycles and byte-identical 4 MiB GS memory. None failed a present. Each run loaded a mid-stage checkpoint and recorded one audio underrun. The controls reported 20–40 ms of silence and candidates reported 30–260 ms. Separate paced shader-override comparisons recorded no underruns.

A second Monte Carlo section, fields 37880–38999, ran at 48.48 presents per second with the new lane order versus 48.26 and 48.32 FPS across the controls. Minimum one-second rates were 44.79 FPS versus 44.32–44.33 FPS. The three runs matched final GS memory and guest cycles, with zero failed presents. The candidate and one control recorded a single 10 ms audio underrun each.

The embedded binaries matched all 19 consecutive Monte Carlo shadow captures and both Finland captures pixel for pixel. The Windows portable executable rebuilt the PAL 2.00 runner and reached the 180-field limit on the UHD 770 in both initial and repeated launches. A matching startup comparison recorded one brief audio gap in each run, 0.29–0.30 seconds in the controls and 0.29–0.33 seconds in the candidates. In the four matched runs the audio underrun was logged at field 159. The last logged translation pause was at field 81, and the mipmap pipeline had already compiled. The startup audio issue stays open. The Linux patch sequence applied on the pinned clean source and passed a second invocation.

## Full-stage replay with native lane ordering

The complete Monte Carlo SS1 replay on Windows 11 used the UHD 770, Vulkan, 1× internal rendering and 640×480 output. The new build averaged 48.73 actual presents per second across 1,031 complete one-second intervals. The lowest reached 35.51 FPS, 26 intervals fell below 40 FPS, and field time p95 was 23.56 ms. No present failed. All 3,392 recorded checkpoints and the final guest cycle count matched. The audio device received 1,017.62 seconds of game sound in 1,044.18 seconds of wall time, with zero underruns and zero dropped samples.

The earlier complete run averaged 49.54 FPS, with a 42.06 FPS minimum and all 1,014 intervals above 40. Overall host CPU samples averaged 32.7% in that run and 44.5% in the new run. The new run began at 11% host CPU load. Samples around its worst interval showed 63–77% host CPU load, and the same fields took 21.68 ms on average in the reference versus 28.03 ms in the new run. Both CPU contention and renderer time can affect the complete replay. These observations cannot isolate the effect of the lane order across the full stage.

Replaying the village on the new build from the checkpoint at field 50780 averaged 49.93 FPS across 16 complete one-second intervals. Its lowest interval reached 49.74 FPS, with zero failed presents or audio underruns. The run covered the first village dips in the full replay, whose nearby CPU samples measured 65–69%, while samples during the checkpoint replay ranged from 31% to 48%. The earlier full-stage result meets the 40 FPS baseline on this machine. The later full run fell below the 40 FPS baseline during heavier concurrent workload.

## Cold code cache and internal resolution

The Windows v0.2.4 runner loaded the PAL v2.00 retail DVD with empty EE and VU1 caches and an existing QA memory card. On the UHD 770 with Vulkan and 640×480 output at 1×, seven synchronous EE translations before Monte Carlo SS1 took 104.6 seconds in total. The longest took 29.9 seconds. The second launch reused the EE cache and still compiled one window in 4.7 seconds at field 80.

The cold run averaged 49.95 FPS during fields 5500–6399 of Monte Carlo SS1. The slowest rolling 50-field interval was 48.82 FPS, field time p95 was 20.05 ms, and the maximum was 24.40 ms. The VU1 interpreter executed 231,738 calls during the interval and no VU1 cache library had been written by the test cutoff. The repeat averaged 45.13 FPS with a 90.78 ms maximum that included 86.70 ms of window-thread wait. It executed 224,206 interpreted VU1 calls. These two runs establish a cold EE startup cost. Their differing window waits make them unsuitable for isolating the cost of VU1.

A separate comparison resumed the same stage checkpoint at 1× with the EE cache populated throughout. With detailed hitch logging disabled, the two runs with an existing VU1 cache averaged 49.51 and 49.57 FPS around a run with an empty VU1 cache at 41.98 FPS. The latter had a 36.03 FPS minimum over a rolling 50-field window, executed 216,222 interpreted VU1 calls and began loading newly compiled programs near the end. An earlier empty-cache diagnostic with detailed logging enabled averaged 24.70 FPS. The controls and the cold run reached the same final guest cycle count. These runs reproduce lower throughput with cold VU1 when resuming the stage. They do not predict the size of the drop at first boot, which also changes when the compiler starts working.

The internal-scale tests resumed the same Monte Carlo checkpoint with identical input, a populated EE cache and 474 compiled VU1 programs. All four passed field 6400 with the same final guest cycle count. Timing covers fields 5560–6399. The 3× and 4× runs used the release settings for the tile-list and GPU-submission helpers.

| Internal scale | Mean FPS | Lowest rolling 50-field rate | Field time p95 |
| --- | ---: | ---: | ---: |
| 1× | 50.07 | 49.99 | 20.04 ms |
| 2× | 19.73 | 18.19 | 60.41 ms |
| 3× | 12.99 | 11.48 | 85.61 ms |
| 4× | 6.22 | 5.21 | 193.81 ms |

No VU1 interpreter calls occurred in the four scale runs. Slow fields at higher scales spent most of their time waiting for the window thread. On this UHD 770, only native internal resolution met the 40 FPS target in this test. Earlier RTX 4070 measurements in this document show that higher scales are viable on a faster GPU. Internal-scale choices are unchanged.

## Easy Setup code warm-up and complete-stage check

The Windows Easy Setup check used the PAL v2.00 DVD and an empty player cache, with the toolchain already installed. Setup entered Monte Carlo SS1 from a temporary profile with no memory card attached. It produced eight EE libraries and ten VU1 libraries. The game loaded 197 compiled vector programs. Setup compiled optimized EE libraries and waited for the pending VU1 work before publishing a completion marker.

A separate normal launch copied only the files on that completion marker into a fresh player directory. It loaded the eight EE libraries and 197 vector programs and reached field 2000 with no synchronous EE translation. Repeating Easy Setup detected the existing caches and skipped the warm-up.

The first windowed stage replay used only that generated cache. It ran on the UHD 770 with Vulkan, 1× rendering, 640×480 output, and both rendering helpers. The run started at the recorded Monte Carlo checkpoint at field 5410, reached field 56291 and displayed the results for all five sectors. The first replay mismatch was at field 25035. The runner continued the recorded inputs to the results screen. No synchronous EE compilation pause or audio underrun was logged during the replay.

Across fields 5500–56280, throughput averaged 37.91 guest frames per second with a 40.29 ms p95. Of the 1,339 complete one-second intervals, 760 fell below 40 FPS. The lowest reached 16 FPS. The worst intervals had no VU1 interpreter calls. Background compilation was active on the host. The 57 total CPU samples averaged 47.75%, and 102 of the 179 intervals bracketed by readings at or below 40% still fell below 40 FPS. The sampling cannot resolve other activity within those intervals. This run fails the full-stage performance target. The warm-up removes the observed EE compilation pauses from the replay, and renderer throughput remains a separate acceptance check.

Nine fields exceeded 100 ms. Field 38862 was the only one above 250 ms, at 452.79 ms, and recorded zero interpreted VU1 calls. No field exceeded 500 ms. The full-stage result distinguishes the observed short hitches from the original multi-second compilation stalls.

A separate replay resumed just before the 453 ms spike and used the Windows candidate with both runtime caches populated. On the same UHD 770, fields 38700–39000 averaged 45.87 FPS, the slowest rolling 50-field interval reached 42.85 FPS, and every field took at most 26.36 ms. The spike did not recur in this test.

## Racing trigger layout

The WRC backend passed 62 classic-layout and 64 racing-layout controller protocol checks on Windows. The racing tests exercise partial pressure, release and precedence when the matching digital face button is also held. In Monte Carlo SS1, a virtual pad drove the car with the right trigger and slowed it with the left. The saved input retained Cross pressure values of 63, 127 and 254 and Square pressures of 127 and 254. Replaying that recording completed with the same final guest cycle count.
