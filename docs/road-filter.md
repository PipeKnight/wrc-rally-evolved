# Road detail and temporal checks

The Windows disc picker offers **Reduce road shimmer**. This option is enabled by default. Uncheck it to restore original sampling and reduce GPU work. For a repeatable comparison use `--road-filter 2` or `--road-filter off`. For prepared scripts use `-RoadFilter 2` or `-RoadFilter off`. On other platforms the renderer accepts `PS2_ROAD_AF=0` (off) or `PS2_ROAD_AF=2` at process start.

The compute shader estimates the larger of the two screen-space texture gradients across a perspective triangle. It takes two bilinear samples along that gradient with a bounded offset when texels are smaller than a screen pixel. The taps follow the game's repeat addressing. The filter skips sprites, flat UVs, constant-depth geometry, alpha blends including the projected car shadow, and upscaled render sources. It can affect other opaque world textures. It costs extra texture fetches.

The second selector controls the mip chain with `--mip-filter guest|base|blend` (`-MipFilter` in the scripts, `PS2_MIP_FILTER` in the environment). Guest follows the game. Base uses the highest-detail level. Blend interpolates adjacent levels already supplied by the game. Monte Carlo SS1 reported zero mipmapped draws on the tested route. Changing only this selector cannot add missing levels there.

## Reproduce the check

Use a private PAL Monte Carlo SS1 replay with the Citroën in chase view. Collect native 512×510 PPM fields 5793–5806 with the same input, state and clock, once per setting. The fixed rectangles depend on the exact scene. Do not compare different cars, camera positions or input recordings.

~~~text
python tests/road_shimmer.py BASELINE_DIR FILTERED_DIR --check
~~~

For each pixel, measure the middle field's luma excursion beyond the range of its two neighbors. This proxy includes natural motion. The test requires at least a 10% reduction on both road patches. On the local RTX 4070, PAL 1× Vulkan run, the scores were 6.122 → 5.171 and 8.255 → 6.712. The shadow edge measured 2.090 → 2.088, underbody 1.199 → 1.199 and paint 1.349 → 1.349. Increasing the shadow depth tolerance from one to four units changed none of 16 sampled images with the filter active. The original one-unit rule stays in place. These results leave other shadow scenes open.

Measure throughput separately without frame dumps. The paired 529-interval clips returned 49.87 and 49.89 FPS with the filter, 49.87 and 49.92 FPS without it. No audio underruns occurred in those four runs. A separate earlier filtered run included a 277 ms stall. These short replays do not establish full-stage timing or performance on an integrated GPU.
