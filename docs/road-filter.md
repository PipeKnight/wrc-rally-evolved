# Road detail and temporal checks

## Quality mode and acceptance

Run the same Monte Carlo input and clock with `--road-filter quality`. The WRC picker offers Off, 2, 4 and Quality. Two remains the default. Quality samples both principal directions of a perspective pixel's projected footprint. At 1× it uses at least one texel of width on each active axis and up to 8 by 4 samples. At higher scales the cap is 16 by 8 with no minimum width. The filter uses the current frame alone and can cost more GPU time on distant surfaces.

A lower reversal score alone cannot prove that a moving image is free of visible shimmer. Retain the same load state, clock, camera, scale, viewport and field numbers, and compare the following separately.

* Run `python tests/road_residual.py REFERENCE BASELINE QUALITY` against a synchronized denser texture reference. Keep the same footprint and exclusions, increase density to 2 samples per texel and raise caps to 32 by 16. This reference has the same geometric sampling limitations as the test shader.
* Run `python tests/road_supersample.py RAW_4X BASELINE QUALITY` with 2048×2040 fields from a separate 4× run at the same camera pose. The script compares a 4×4 block average with the 512×510 fields. Treat geometry coverage and subpixel alignment differences as part of this comparison. Never mix widescreen captures with 4:3.
* Check the luma change error between adjacent fields, its 99th percentile and maximum, and the spatial error. An image that loses texture detail can score well on reversal alone. Inspect the road near the bumper, the bend, distant foliage, boundary tape, shadow, paint, text and gauges during motion. Repeat on other stages and in a replay.
* Measure speed without saving fields. Verify 50 Hz game time, elapsed audio and recovery after pauses. Keep performance separate from visual acceptance.

The visual goal is **no visible shimmer during motion**. A short sequence with smaller numerical errors is a regression check only. No full-stage acceptance has been recorded.

## Separate the shadow from the road

The car shadow uses subtractive blending and a depth comparison. Some projected fragments sit one depth unit behind their receiver. Earlier builds tolerated this only at 1×. Apply the same one-unit allowance to the same draw signature at higher scales. Keep writes and unrelated depth tests unchanged.

1. Prepare three local copies of the patched GS shader. Leave one unchanged. In the old-behavior copy, add `SCALE == 1u &&` to the front of the `shadow_tie` expression. For the control, return from `plot` only for the projection identified by the same frame format, mask, texture format, addresses, blend mode and dimensions as `shadow_tie`. Copy the predicate starting at `s.fpsm` through the end of that expression. Omit the depth conditions. Use the control for measurement only.
2. Select each with `PS2_GS_SHADER`. Use the same tile size, camera, scale, filter and input. Record unmodified PPM fields 5793–5806 in the PAL Monte Carlo SS1 replay.
3. Run `python tests/road_shadow.py 4 NO_SHADOW OLD CURRENT`. The tool checks an unaffected area and measures darkening relative to the no-shadow control. A single light field between two dark ones counts as one event. Contour motion also contributes. Compare counts only at equal scale.

At 4× with two filter taps, the old behavior gave 42,763 events, including 17,884 in the worst field. The corrected test shader gave 6,719 and 753 respectively. At 1× disabling the original tolerance raised the total from 346 to 2,701. Disabling deinterlacing produced identical bytes across all 14 native fields in this scene. Recheck other cameras and stages before drawing a wider conclusion.

The interior check requires a full neighborhood of darkened samples extending one native pixel in each direction in both neighboring fields. On the rebuilt 4× runner, 24,328 interior events fell to 11. All 11 retained eight levels of green-channel darkening against the paired control. The count with no measurable darkening fell from 24,317 to zero. This test excludes moving boundaries and cannot prove that the entire stage has no visible shimmer.

## Other sampling options

Use `--road-filter off` to restore guest sampling, or `--road-filter 2` and `--road-filter 4` for lighter modes. The renderer also accepts `PS2_ROAD_AF=0`, `2`, `4` or `quality`. The two fixed-count modes estimate the major axis from the screen-space texture gradients across a perspective triangle. They use bilinear samples along that axis with a bounded offset when texels are smaller than a screen pixel. They follow the game's repeat addressing and skip sprites, flat UVs, constant-depth geometry, alpha blends including the projected car shadow, and upscaled render sources. They can affect opaque world textures other than the road.

The second selector controls the mip chain with `--mip-filter guest|base|blend` (`-MipFilter` in the scripts, `PS2_MIP_FILTER` in the environment). Guest follows the game. Base uses the highest-detail level. Blend interpolates adjacent levels already supplied by the game. Monte Carlo SS1 reported zero mipmapped draws on the tested route. Changing only this selector cannot add missing levels there.

## Earlier two-sample baseline

Use a private PAL Monte Carlo SS1 replay with the Citroën in chase view. Collect native 512×510 PPM fields 5793–5806 with the same input, state and clock, once per setting. The fixed rectangles depend on the exact scene. Do not compare different cars, camera positions or input recordings.

~~~text
python tests/road_shimmer.py BASELINE_DIR FILTERED_DIR --check
~~~

For each pixel, measure the middle field's luma excursion beyond the range of its two neighbors. This proxy includes natural motion. The test requires at least a 10% reduction on both road patches. On the local RTX 4070, PAL 1× Vulkan run, the scores were 6.122 → 5.171 and 8.255 → 6.712. The shadow edge measured 2.090 → 2.088, underbody 1.199 → 1.199 and paint 1.349 → 1.349. Increasing the shadow depth tolerance from one to four units changed none of 16 sampled images with the filter active. The original one-unit rule stays in place. These results leave other shadow scenes open.

Measure throughput separately without frame dumps. The paired 529-interval clips returned 49.87 and 49.89 FPS with the filter, 49.87 and 49.92 FPS without it. No audio underruns occurred in those four runs. A separate earlier filtered run included a 277 ms stall. These short replays do not establish full-stage timing or performance on an integrated GPU.
