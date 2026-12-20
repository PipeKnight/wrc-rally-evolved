# Road detail and temporal checks

## Keeping distant paint and bends stable at 1×

With the default two-tap filter, a distant lane marking can disappear when
one texture sample covers most of the strip. At 1× the shader now splits each
tap into a pair on steep 128×64 indexed road layers, then moves up to one mip
level finer. The tap positions converge as the surface approaches the camera.
The base asphalt and the translucent overlay use the same gradient and
depth tests so that the filter stays active as the road turns across the
screen. The tap pairs stay separated through bends when one pixel still
spans several texels along the road. This only affects generated mip levels in the two matching draw states.
The base-only mip setting, other scales and explicit filter choices of
off, four taps and Quality keep their previous sampling.

The last bright pixel at the bend straddled two separate textures. Extra
samples clamped to the same edge could still pick up the wrong brightness.
At 1× the renderer looks back up to 32 edges for a matching road strip.
The screen endpoints, U and Q must match exactly, with opposite V boundaries
and compatible draw states. Only a tap crossing that edge can sample its
neighbour. A missing match keeps the normal clamp. On Intel Vulkan the same
strips get the usual decode budget even when they cover very few pixels.
Set `PS2_ROAD_JOINS=0` to isolate the edge lookup in a comparison run.

Compare the same 14 Monte Carlo PAL fields (5793–5806) per backend with
the centered, dense 8× capture. Use the same input and the same camera.
PREVIOUS is the two-tap build before splitting the taps (renderer revision 32).

~~~text
python tests/road_edges.py --layers 1 DENSE8 PREVIOUS CURRENT
~~~

The test separates a jump in the difference between images from a jump
in each original clip. For example, a white line crossing dark asphalt
can create a peak in the reference alone if the lower resolution loses it.
Count each pixel and middle field once. The threshold is 16 luma steps.

| Region | Before | After | Before with a reversal only at 1× | After with a reversal only at 1× |
|---|---:|---:|---:|---:|
| Distant straight | 24 | 0 | 2 | 0 |
| Bend | 46 | 0 | 15 | 0 |

Both Vulkan and Direct3D 12 produced these counts. On the distant straight,
19 of the original 24 errors coincided with a peak or dip only in the 8×
reference. The near asphalt, stripe,
paint, wheel and shadow crops stayed identical to their controls. The six
house crops also matched over 21 fields. A separate 11-field replay near
field 14100 showed small changes around the rear glass (up to 8 RGB channel steps
between revisions 33 and 34). UHD 770 on Vulkan matched the RTX 4070
sample for sample in both road crops. At a lower threshold of 8 steps,
26 events remain on the straight and 181 in the bend. These are counts
of pixel events in selected crops. The vegetation and fence still show
strong differences. The check cannot establish stability across a stage.

On the same SS1 replay without capture (528 intervals), renderer 35 → 36
averaged 49.87 → 49.89 FPS on RTX 4070 Vulkan and 49.90 → 49.84 on
Direct3D 12. UHD 770 Vulkan averaged 30.08 → 28.75 FPS with substantial
audio stretching in both runs. This cost on integrated graphics needs
further measurement.

The final revision 36 shader looks up the neighbour only when a tap goes
outside the strip. A second UHD 770 comparison in alternating order
(original, deferred, deferred, original) measured 26.79, 28.14, 28.51
and 27.51 FPS. Revision 35 then ran at 24.65 FPS under changing host load.
All 114 raw 1× pairs before and after deferring the lookup were identical
across the two RTX backends and Intel Vulkan.

## Lane markings across texture edges at 1×

Renderer 37 also handles a bilinear sample whose centre is inside the
texture but whose two rows straddle a verified edge. It uses the last row
of one strip and the first row of the next. The existing two-tap mode
uses this for the base road layer and matching overlay. The close-up
region under the car keeps the original sampling. Unmatched edges keep
the normal clamp. No frame history or screen coordinates are involved.

Compare against renderer 36 with the same replay and default two taps.
Use original PPM fields 5793–5806 for the bend and 54834–54854 for the
house. DENSE8 is the centered 8× Quality reference for the same scene.

~~~text
python tests/road_seams.py bend DENSE8_BEND PREVIOUS_BEND CURRENT_BEND
python tests/road_seams.py house DENSE8_HOUSE PREVIOUS_HOUSE CURRENT_HOUSE
~~~

| Adapter and API | Road at house | Near asphalt | Diagonal marking |
|---|---:|---:|---:|
| RTX 4070 Vulkan | 2 → 0 | 1 → 0 | 24 → 2 |
| RTX 4070 Direct3D 12 | 2 → 0 | 1 → 0 | 25 → 3 |
| UHD 770 Vulkan | 2 → 0 | 1 → 0 | 23 → 1 |

These are residual reversals at or above 16 luma steps. The test also
requires smaller brightness and motion errors relative to 8×. The
distant road, bend, shadow and paint crops stayed identical. One wheel
sample changed by one luma step. The visible road under translucent
smoke changed slightly. The peak change in average green over the smoke
patch between the two RTX Vulkan versions was 0.016 out of 255.
The earlier `--layers` test isolates the distant filter and expects
unchanged near pixels, so use it with revisions 32 and 36.

## 6× triangle rendering

The Windows 6× renderer can now use a shorter program for triangle batches
on discrete NVIDIA adapters using Direct3D 12 or Vulkan. This reuses the
32-bit color and depth checks. Mip tables, scan masks, sprites, scaled
texture feedback and textured rectangle halves still use the general
path. A rectangle can look like a pair of triangles, but its edge pixels
need different sampling to avoid seams. The shader cache keeps the extra
program with the other 6× shaders. Set `PS2_GS_NATIVE_TRIANGLES=0` before
launch to compare against the ordinary 32-bit path.

The 6× triangle shader now checks depth before loading texture and blend
state. One-unit differences in the shadow projection still go through the
full depth check. Another 72 raw pairs matched with this change, using two
taps at the bend and four at the house on both APIs. With capture off,
528 intervals on the RTX 4070 averaged 49.45 → 49.49 FPS on Vulkan and
47.01 → 47.69 on Direct3D 12. The longest interval was still 102.53 ms
on Direct3D 12 versus 26.33 ms on Vulkan. Audio stretching remained active
on both. A single short replay does not establish a sustained speedup.

On an RTX 4070, compare a Monte Carlo SS1 replay with the switch disabled
and enabled. Capture raw 3072×3060 PPMs from the same clock, state and
controller input. All 72 pairs matched byte for byte in these checks.

| API | Road taps | PAL fields | Scene |
|---|---|---|---|
| Direct3D 12 | 2 | 54834–54854 | House |
| Vulkan | 2 | 5793–5807 | Bend |
| Direct3D 12 | 4 | 5793–5807 | Bend |
| Vulkan | 4 | 54834–54854 | House |

For timing, disable frame capture. In two short two-tap comparisons the
mean rose from 24.41 to 29.74 FPS on Direct3D 12 and from 31.44 to 34.10
on Vulkan. Host load varied between runs. On Vulkan the slowest interval
increased from 142 to 229 ms. Both APIs still stretched audio to follow
game speed. Choose a lower scale if real-time driving is the priority.

## Roadside post shadows at native resolution

Monte Carlo uses narrow textured triangles for shadows beside roadside posts.
At 1× a triangle can slip between pixel centers. The built-in shader now
checks 16 positions inside the pixel for this specific 32×16, depth-masked
blend. It samples the material once at the centroid and weights its contribution
by the covered fraction. The GS alpha test still sees the original opacity.
The scissor stays active. Higher scales keep their original raster samples.
Use `PS2_ROAD_COVERAGE=0` before launch to isolate this change. Turning the
road filter off also disables coverage.

Use the PAL SS1 house replay at 16:32.20 in chase view. Keep the clock,
input and 4:3 viewport identical. Export fields 54834–54854 as raw PPM
files for an 8× Quality reference and two 1× two-tap runs with coverage
disabled and enabled.

~~~text
python tests/road_posts.py DENSE8_DIR BEFORE_DIR AFTER_DIR
~~~

The post crosses the test rectangle in the first seven fields. In local
Vulkan and Direct3D 12 runs the number of isolated luma errors of at least
eight dropped from 46 to zero. The peak fell from 20 to 7. Both builds
retained the moving shadow. Across the wider road rectangle over 21 fields,
errors of at least 16 fell from nine to two. The remaining two follow a bright
diagonal marking. The sampled hood, trunk, nearby pavement and vehicle
shadow matched the baseline. This test covers a single pass in front of
the house. It cannot certify the entire stage.

## Quality mode and acceptance

Run the same Monte Carlo input and clock with `--road-filter quality`. The WRC picker offers Off, 2, 4 and Quality. Two remains the default. Quality samples both principal directions of a perspective pixel's projected footprint. At 1× it uses 2 by 2 to 8 by 4 samples on active footprints. The minimum width tapers off as the surface approaches the camera. At 2× the grid is capped at 12 by 4 and at 3× through 8× it is capped at 8 by 4. These scales have no minimum width. The filter uses the current frame alone and can cost more GPU time on distant surfaces.

A lower reversal score alone cannot prove that a moving image is free of visible shimmer. Retain the same load state, clock, camera, scale, viewport and field numbers, and compare the following separately.

* Run `python tests/road_residual.py REFERENCE BASELINE QUALITY` against a synchronized denser texture reference. Keep the same footprint and exclusions, increase density to 2 samples per texel and raise caps to 32 by 16. This reference has the same geometric sampling limitations as the test shader.
* Run `python tests/road_supersample.py --centered RAW_4X BASELINE QUALITY` with 2048×2040 fields from a separate 4× run at the same camera pose. For perspective triangles the 1× sample lies on the integer pixel grid. The reference integrates one pixel around this coordinate with half weight at each endpoint. Without the flag the historical 4×4 block average is shifted by 0.375 native pixels along each axis. Sprites use a separate alignment rule. Never mix widescreen captures with 4:3.
* Check the luma change error between adjacent fields, its 99th percentile and maximum, and the spatial error. An image that loses texture detail can score well on reversal alone. Inspect the road near the bumper, the bend, distant foliage, boundary tape, shadow, paint, text and gauges during motion. Repeat on other stages and in a replay.
* Measure speed without saving fields. Verify 50 Hz game time, elapsed audio and recovery after pauses. Keep performance separate from visual acceptance.

The visual goal is **no visible shimmer during motion**. A short sequence with smaller numerical errors is a regression check only. No full-stage acceptance has been recorded.

### 6× color and depth specialization

On Windows with a discrete NVIDIA adapter running Vulkan or Direct3D 12, 6× can use the existing fixed 32-bit color and depth program for eligible batches. The guest still draws every sample. Eligibility requires PSMCT32 and PSMZ32, no mip table, no active scan mask, and the compute path without live hardware draws. A custom shader keeps the generic 6× path. Triangle-only shortcuts stay at 1×. To compare with the generic program, set `PS2_GS_NATIVE32=0` before launch. The other scales keep their prior selection rules.

On the test RTX 4070, a private build replayed the same GPU commands and restored initial video memory before each run. Each row used 12 alternating pairs. All 72 pairs were faster, with matching full video memory fingerprints on the verification repeats. The table shows median reductions in replay time, including the restore. These measurements do not predict the frame rate of a full stage.

| Monte Carlo field | Filter taps | Vulkan | Direct3D 12 |
|---|---:|---:|---:|
| 5788 | 4 | 8.93% | 6.48% |
| 5797 | 2 | 8.93% | 6.88% |
| 5801 | 4 | 9.30% | 6.79% |

For the final patch, compare all RGB bytes of fields 5797–5803 with four taps and 54841–54847 with two taps against a generic build on the **same API**. The first clip covers the bend and the second covers the smoke and projected shadow near the house. The 28 comparisons matched at 3072 × 3060. Compare APIs separately because rasterization can differ across drivers.

The no-capture Vulkan trials on 528 intervals averaged 42.47 → 44.39 FPS with two taps and 41.11 → 46.72 FPS with four taps. These are individual runs under varying host load. The faster four-tap run still needed 11.71 seconds for 10.94 seconds of sound. Full-speed 6× remains open.

### Generated road levels at 1× and 2×

The two-tap path at 1× and 2× and the four-tap path at 1× generate three smaller texture levels when decoding eligible 8-bit indexed textures. Each 8×8 tile is reduced in shared memory after palette lookup. This keeps the cache budget fixed, though entries with extra levels occupy more of it. The road shader blends levels according to the projected texture footprint and samples along the long axis. It fades the effect near the camera and on thin silhouettes. Textures with guest mip levels retain their original sampling. Use `PS2_ROAD_MIPS=0` for a matched control or `--mip-filter base` to disable mip filtering altogether.

Run `python tests/road_edges.py 1 DENSE8 CONTROL UPDATED` with synchronized Monte Carlo fields 5793–5806 and the centered 8× reference. Use the same API for each control and update. The table counts isolated excursions of at least 16 luma units in the error against that reference at 1× with two taps. A count is a pixel event, not a frame.

| Region | Before | After |
|---|---:|---:|
| Bend | 1113 | 85 |
| Distant road | 179 | 65 |
| Nearer asphalt | 33 | 1 |

Both Vulkan and Direct3D 12 produced these counts. Paint and shadow samples matched the control and the wheel changed by at most one luma unit. Disabling generated levels restored the original Vulkan samples. On the separate house approach (fields 54834–54854, Vulkan), the road count fell from 15 to 9 and the shadow samples stayed identical. Fence edges still show large deviations. These clips establish a reduction in shimmer, not its elimination.

Four Vulkan runs without capture over 528 intervals each averaged 43.08 and 49.89 FPS for the control and 46.58 and 45.11 FPS for the update, in control/update/update/control order. No underruns were logged, but audio stretching was active. The variability prevents attributing a speed gain to the filter.

At 1× with four taps and 2× with two taps the shader starts blending the levels farther from the camera. Run `python tests/road_edges.py SCALE DENSE8 CONTROL UPDATED --road-mips` on the same fields. The Vulkan runs produced the following results compared with a229bcb.

| Scale and taps | Bend ≥16 | Distant road ≥16 | Nearer asphalt ≥16 |
|---|---:|---:|---:|
| 1×, four | 514 → 96 | 104 → 31 | 0 → 0 |
| 2×, two | 60 → 18 | 1 → 0 | 0 → 0 |

The stripe, shadow and nearer asphalt samples were identical to the controls. Wheel and paint changed by at most one luma unit. The house approach retained identical road and shadow samples in these two modes, including the remaining 12 road excursions at 1× with four taps. At the bend the 1× two-tap and 2× four-tap controls remained unchanged.

### Distant road guard

The original guard rejected highly elongated texture footprints to protect nearby silhouettes. At 1× with two taps, receding roads can project to the same shape. Apply the guard progressively as depth increases toward the camera. The other scales and tap counts retain the original guard.

Run `python tests/road_edges.py 1 DENSE8 CONTROL UPDATED --distance` on fields 5793–5806 with 02448d8 as the control. Also retain the original mip acceptance test against the pre-mip shader. The distance test compares against an already filtered control and requires identical near asphalt, road stripe, paint, shadow and wheel samples. It also checks the trackside tape for increased error.

| Region | Events ≥8 | Events ≥16 | Peak |
|---|---:|---:|---:|
| Bend | 656 → 433 | 85 → 46 | 33 → 27 |
| Distant road | 288 → 102 | 65 → 24 | 53 → 31 |
| Trackside tape | 7243 → 7233 | 3446 → 3446 | 98 → 98 |

These are paired Vulkan shader trials on one clip. They do not establish that the trackside tape, thin shadows or the entire stage are free of shimmer.

### Four samples across the road surface

At 2× and above with `--road-filter 4`, the samples span both axes of a receding texture. Bilinear filtering covers the first texel of the shorter axis. Four symmetric offsets cover any remaining width without adding texture reads. Indexed blends with depth writes, bilinear filtering and no texture alpha gradually enter this path as the surface recedes. The two-tap option, 1× and Quality retain their previous sampling patterns.

Use the previous four-tap shader from 0e1520f as the control. Run `python tests/road_edges.py SCALE DENSE8 CONTROL UPDATED --four-taps` on PAL fields 5793–5806, using the same camera and inputs. The check compares both road patches against the centered reference, rejects any isolated luma error excursion of 16 or more on either patch, and checks shadow, wheel, paint and stripe detail.

| Scale | Bend excursions ≥8 | Bend excursions ≥16 | Peak excursion |
|---|---:|---:|---:|
| 2× | 195 → 122 | 3 → 0 | 23 → 15 |
| 3× | 17 → 0 | 0 → 0 | 13 → 7 |
| 4× | 6 → 0 | 0 → 0 | 11 → 7 |
| 6× | 0 → 0 | 0 → 0 | 6 → 6 |
| 8× | 0 → 0 | 0 → 0 | 4 → 3 |

These are sample counts from the Vulkan bend clip. At 2×, a separate patch of closer asphalt (267,161)–(311,200) had five excursions ≥8 compared with four previously, with a peak of nine in both runs. The 1× four-tap and 2× two-tap control crops matched exactly.

At the house in fields 54834–54854, use `road_supersample.series` with `centered=True` and `fields=range(54834,54855)`. The road (319,158)–(379,189) and shadow (76,371)–(116,407) had no excursions ≥16 at 2× or 4× in either build. The fence (65,121)–(124,170) still had 67 at 2× and zero at 4×. This test includes changes around silhouette edges. It cannot establish the cause of those changes.

### Four taps at texture boundaries

Run PAL fields 5793–5806 with `--road-filter 4` before and after the change. Use the dense 8× reference and `road_edges.py` command described below with the four-tap baseline from e93f270. Keep the two-tap control separate. The original filter disabled all taps when one side of the projected footprint reached a clamped texture boundary. Four-tap sampling now keeps the same kernel while the sampler clamps each neighbour.

The table covers the bend at x = 255–287, y = 131–152. The first column of measurements is the largest absolute change in luma error over a pair of fields. The next columns count single-field excursions of the signed error outside the range of its two neighbours. They include both bright and dark outliers. The two thresholds are diagnostic bins. Zero events in either bin cannot establish a flicker-free stage.

| Render scale | Peak change before → after | Excursions ≥ 8 | Excursions ≥ 16 |
|---|---:|---:|---:|
| 2× | 46 → 31 | 300 → 195 | 26 → 3 |
| 3× | 25 → 21 | 77 → 17 | 2 → 0 |
| 4× | 18 → 13 | 21 → 6 | 0 → 0 |
| 6× | 9 → 8 | 0 → 0 | 0 → 0 |
| 8× | 5 → 4 | 0 → 0 | 0 → 0 |

All five comparisons passed the detail and motion checks on the bend and far road. The shadow crop was unchanged. The two-tap trial at 2× raised the distant peak change from 22 to 23, so the two-tap path is unchanged. The rebuilt runner matched the four-tap trial in all eight measured crops and the old two-tap result at 2×.

In the 528-interval Vulkan replay without image capture on an RTX 4070, the revised four-tap mode averaged 49.87, 49.80 and 36.50 FPS at 2×, 4× and 6×. The 6× run stretched 10.94 seconds of game sound to 14.93 seconds. Keep 6× optional and verify sustained game speed separately.

### Quality at texture boundaries

The old scaled Quality path replaced its entire footprint with one sample whenever the footprint touched a clamped texture boundary. A moving road marking could switch filters from field to field. Each tap now observes the original texture clamp, including at the boundary. The 1× path already did this. The separate two-tap mode retains its earlier behaviour. See the four-tap measurements above.

Repeat fields 5793–5806 in the PAL 4:3 Monte Carlo chase replay. Use the same input, guest mip setting and clock in each run. For the dense reference at 8× start with commit 9e62e46 and set Quality density to 3.0 and the grid caps to 32 by 16, retaining the per-tap clamp. For the baseline use the pre-change Quality shader from commit 5024883. Run `python tests/road_edges.py 2 DENSE_8X OLD_2X NEW_2X` on raw PPM directories and repeat for each scale. Odd scales center on a whole sample. Even scales split the weight at the box edges.

The table gives absolute errors in the change in luma between consecutive fields on the bend, x = 255–287, y = 131–152. Lower is closer to the dense reference.

| Scale | Mean before → after | 99th percentile | Peak |
|---|---:|---:|---:|
| 2× | 2.92 → 2.41 | 16 → 10 | 42 → 19 |
| 3× | 1.51 → 1.08 | 10 → 5 | 29 → 10 |
| 4× | 1.28 → 1.06 | 7 → 4 | 17 → 9 |
| 6× | 0.70 → 0.58 | 4 → 2 | 10 → 5 |
| 8× | 0.33 → 0.26 | 2 → 1 | 4 → 2 |

The shadow crop stayed identical. The paint and wheel samples changed by at most one luma level. The 2× stripe peak rose from 10 to 11 while its mean fell slightly. The unfiltered 8× control is a separate reference. Against it the 2× bend peak fell from 43 to 21, but the 8× mean increased from 1.33 to 1.36 with the peak unchanged at 12. The denser reference shares the Quality model and cannot detect mistakes common to both shaders. The results describe these fields only.

### Monte Carlo SS1, fields 5793–5806

The table gives the mean absolute error in luma change between adjacent fields against the centered 4× reference. Lower is better. The previous Quality filter broadened the footprint to at least one texel. That reduced the reversal score near the car but lost detail there. The current version tapers this width and retains at least two samples per active axis at 1×.

| Patch | Off | Previous Quality | Current Quality |
|---|---:|---:|---:|
| Near asphalt | 3.140 | 3.594 | 2.653 |
| Road | 6.148 | 3.004 | 2.731 |
| Bend | 14.323 | 5.928 | 4.318 |
| Shadow edge | 2.877 | 2.315 | 2.274 |
| Paint | 1.084 | 0.843 | 0.849 |

Use `--locate` with `--centered` to print the field and location of each peak. The old filter rejected the entire footprint when it touched a clamp boundary. Quality at 1× now lets the sampler clamp each tap. At (276,141) on fields 5799 and 5800 the old luma values were 97 and 218. The new values are 152 and 151. The largest bend residual fell from 106 to 46 levels, now at (240,148) between fields 5803 and 5804. The shadow coverage test below measures a separate failure. The largest shadow-edge residual remains 62 at (170,462) between 5800 and 5801.

The embedded shader matched all 14 candidate fields byte for byte in each of the two tested modes. At native scale the two-tap filter also lets the sampler clamp each tap. The peak road residual fell from 50 to 33 there, but the bend peak stayed at 97. Use Quality for that scene if the GPU can sustain the workload.

The final native Vulkan runs on the RTX 4070 without field capture averaged 49.92 FPS (529 intervals, 20.11 ms p99, 20.49 ms peak) in Quality and 49.89 FPS (20.17 ms p99, 37.24 ms peak) with two taps. Neither run exhausted the audio queue.

## Separate the shadow from the road

The car shadow uses subtractive blending and a depth comparison. Some projected fragments sit one depth unit behind their receiver. Earlier builds tolerated this only at 1×. Apply the same one-unit allowance to the same draw signature at higher scales. Keep writes and unrelated depth tests unchanged.

1. Prepare three local copies of the patched GS shader. Leave one unchanged. In the old-behavior copy, add `SCALE == 1u &&` to the front of the `shadow_tie` expression. For the control, return from `plot` only for the projection identified by the same frame format, mask, texture format, addresses, blend mode and dimensions as `shadow_tie`. Copy the predicate starting at `s.fpsm` through the end of that expression. Omit the depth conditions. Use the control for measurement only.
2. Select each with `PS2_GS_SHADER`. Use the same tile size, camera, scale, filter and input. Record unmodified PPM fields 5793–5806 in the PAL Monte Carlo SS1 replay.
3. Run `python tests/road_shadow.py 4 NO_SHADOW OLD CURRENT`. The tool checks an unaffected area and measures darkening relative to the no-shadow control. A single light field between two dark ones counts as one event. Contour motion also contributes. Compare counts only at equal scale.

At 4× with two filter taps, the old behavior gave 42,763 events, including 17,884 in the worst field. The corrected test shader gave 6,719 and 753 respectively. At 1× disabling the original tolerance raised the total from 346 to 2,701. Disabling deinterlacing produced identical bytes across all 14 native fields in this scene. Recheck other cameras and stages before drawing a wider conclusion.

The interior check requires a full neighborhood of darkened samples extending one native pixel in each direction in both neighboring fields. On the rebuilt 4× runner, 24,328 interior events fell to 11. All 11 retained eight levels of green-channel darkening against the paired control. The count with no measurable darkening fell from 24,317 to zero. This test excludes moving boundaries and cannot prove that the entire stage has no visible shimmer.

Before the outline correction, paired runs measured zero complete interior dropouts at 1× Quality and 4× with two taps. At 1× the dark/light/dark counter including moving edges still recorded 373 events. At (170,462), the green channel went 48 → 16 → 64 over fields 5799–5801. With the projection removed, the same sample went 120 → 16 → 120. That transient survives removal of the shadow. Check geometry coverage there before changing depth tolerance again.

## Shadow outline at higher scales

The depth check above concerns holes inside the shadow. A separate problem made the outline crawl. During the in-place blur of the 128² or 256² mask, each scaled sprite used its own shifted texture coordinates. The final projection reads sample zero, so the offset accumulated through the blur. The fix evaluates only those mask sprites at native texel coordinates. It leaves the road, final projection, shadow depth test, HUD and other sprite coordinates alone.

Use the same PAL chase replay, two taps and fields 5793–5806. The original "shadow edge" crop includes the left rear wheel. For this test use the asphalt to its left at x = 60–147 and y = 368–489. At each scale, subtract the green channel with the shadow on from the channel with only the projection suppressed. Match the upper-left subsample of every native pixel. This measures the projection at the same position, before window scaling.

1. Prepare the native and upscaled control clips as described above. For the old scaled shader, remove only the assignment of the mask sprite coordinates to cx and cy. Leave the depth tie and smoke fixes enabled.
2. Verify that the entire projection-disabled captures match before and after the edit. The private runner checked 15 fields per scale including field 5807.
3. Run `python tests/road_projection.py 4 NATIVE_CLEAR NATIVE SCALED_CLEAR OLD FIXED` with unmodified PPM directories. Replace 4 with the tested scale. The positive control must reproduce a moving error. The corrected projection must match every native sample exactly.

| Scale | Peak error before | Peak change error before | Change errors above 24 before | Peak error after | Peak change error after |
|---|---:|---:|---:|---:|---:|
| 2× | 32 | 24 | 0 | 0 | 0 |
| 3×, 4×, 6× and 8×, each | 80 | 56 | 747 | 0 | 0 |

These are sample counts, not a count of visible flashes. In each of the five Windows Vulkan runs, 150,304 samples matched the strength of the native projection. At 4× a trial changing only sprite filtering left 43 change errors above 24. Correcting only coordinates matched all samples. The test does not establish temporal stability of the native mask or of the rest of the stage.

## A flash across the shadow and car at 16:32.20

The house and fence in Monte Carlo SS1 give a second reproducible case. Start from the private checkpoint at field 54812, brake in chase view and collect fields 54834 through 54854. Keep the driver's inputs and clock identical. The green channel in a patch of asphalt inside the projection dropped from 28.2 to 20.4 in a single field. With the projection disabled it still dropped from 77.1 to 71.7. Turning off fog or changing AF did not isolate the flash. Removing only the 64 by 64 indexed smoke layer did. At 54843 a faint sprite covered the road and trunk at once. It disappeared at 54844.

The WRC shader now fades the contribution of these translucent particles near the camera. It uses the game's increasing depth convention. The fade starts at 2²³ and ends at 7 × 2²² in GS depth units. It affects the source-over blend weight only. Strong particles, the subtractive car shadow and writes of the original alpha retain their guest values. This is a visual adjustment specific to WRC. Check other particle effects that can share this render state, particularly other cameras in rain or dust.

~~~text
python tests/road_smoke.py 1 BEFORE AFTER
python tests/road_shadow.py --fields 54834 54854 --roi 0 280 375 507 1 AFTER_WITHOUT_SHADOW AFTER
~~~

The first test requires a visible baseline flash and compares mean green levels per field on a shadow patch, the trunk and the plume over the hood. A missing plume fails. The second test uses an independent control from the same build with just the shadow projection suppressed.

| Vulkan | Peak shadow step | Peak trunk step | Mean plume level |
|---|---:|---:|---:|
| 1× two taps | 7.92 → 1.25 | 7.55 → 1.63 | 147.58 → 147.53 |
| 1× Quality | 7.86 → 1.26 | 7.57 → 1.68 | 147.36 → 147.30 |
| 4× two taps | 7.99 → 1.29 | 7.52 → 1.61 | 148.15 → 148.10 |
| 6× two taps | 8.00 → 1.29 | 7.51 → 1.63 | 148.25 → 148.20 |
| 8× two taps | 8.00 → 1.29 | 7.49 → 1.63 | 148.29 → 148.24 |

At 6× and 8× the controls used the same updated shader, with only the smoke fade or only the car shadow projection disabled. In the 21-field braking clip, 24 and 47 interior samples respectively crossed the ten-level threshold. All retained measurable darkening. These counts refer to individual high-resolution samples. They cannot be compared directly across scales or interpreted as visible flashes. Full-field readback on every frame stalls the GPU, so these captures are unsuitable for frame-rate comparisons.

Paired controls before and after the change found zero complete interior projection dropouts at 1× Quality and 4× two taps. Before the outline correction, five and eleven samples respectively still crossed the ten-level threshold after the smoke fix. The test measures this particular flash and cannot establish the absence of shimmering across the whole game. Two separate 1× Quality runs with capture disabled averaged 49.83 and 49.91 FPS over 545 and 855 intervals, with p99 frame times of 21.01 and 20.72 ms and zero audio underruns.

## Other sampling options

Use `--road-filter off` to restore guest sampling, or `--road-filter 2` and `--road-filter 4` for lighter modes. The renderer also accepts `PS2_ROAD_AF=0`, `2`, `4` or `quality`. The two fixed-count modes estimate the major axis from the screen-space texture gradients across a perspective triangle. They use bilinear samples along that axis with a bounded offset when texels are smaller than a screen pixel. They follow the game's repeat addressing and skip sprites, flat UVs, constant-depth geometry, alpha blends including the projected car shadow, and upscaled render sources. They can affect opaque world textures other than the road.

The second selector controls the mip chain with `--mip-filter guest|base|blend` (`-MipFilter` in the scripts, `PS2_MIP_FILTER` in the environment). Guest follows the game. Base uses the highest-detail level. Blend interpolates adjacent levels already supplied by the game. Monte Carlo SS1 reported zero mipmapped draws on the tested route. Changing only this selector cannot add missing levels there.

## Earlier two-sample baseline

Use a private PAL Monte Carlo SS1 replay with the Citroën in chase view. Collect native 512×510 PPM fields 5793–5806 with the same input, state and clock, once per setting. The fixed rectangles depend on the exact scene. Do not compare different cars, camera positions or input recordings.

~~~text
python tests/road_shimmer.py BASELINE_DIR FILTERED_DIR --check
~~~

For each pixel, measure the middle field's luma excursion beyond the range of its two neighbors. This proxy includes natural motion. The test requires at least a 10% reduction on both road patches. On the local RTX 4070, PAL 1× Vulkan run, the scores were 6.122 → 5.171 and 8.255 → 6.712. The shadow edge measured 2.090 → 2.088, underbody 1.199 → 1.199 and paint 1.349 → 1.349. Increasing the shadow depth tolerance from one to four units changed none of 16 sampled images with the filter active. The original one-unit rule stays in place. These results leave other shadow scenes open.

After the outline correction, repeat the house test with two taps. At 4× both projection-disabled controls matched across all 21 fields. At x = 32–149 and y = 292–444 the peak error in projected strength relative to 1× went from 56 to zero. The peak change error fell from 48 to zero and the count above 24 fell from 136 to zero. The full-resolution interior test now reports 100 weak crossings at 4×, up from 11. All 100 retain eight levels of darkening and none lose the projection. At 1× with two taps, six samples crossed the same threshold. The 4× test includes 16 subpixels per native pixel. The exact match only applies to corresponding sample positions.

Measure throughput separately without frame dumps. The paired 529-interval clips returned 49.87 and 49.89 FPS with the filter, 49.87 and 49.92 FPS without it. No audio underruns occurred in those four runs. A separate earlier filtered run included a 277 ms stall. These short replays do not establish full-stage timing or performance on an integrated GPU.
