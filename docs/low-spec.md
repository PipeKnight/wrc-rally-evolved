# Low Spec

These options apply to builds that include this change. Check the executable's `--help` or the render scale choices in RecompLauncher before testing an older release.

* **Low Spec** (`--render-scale low-spec`) keeps the rendering and game threads separate. Start here if the computer has at least two available cores.
* **Low Spec (single core)** (`--render-scale low-spec-single`) puts game and drawing work on the same thread. Try it if both logical processors share a core, or frame times fluctuate under CPU contention. Separate physical cores can be faster with the first option.
* **Native 1x** (`--render-scale 1`) restores the usual threading policy. Use it as the baseline.

Both presets start at 1x, disable automatic scaling, process VU work inline and limit background compilation. They use a 640×480 window unless you request another size or fullscreen. They preserve the game's effects, audio, simulation rate and controller configuration. Neither option changes system power settings or CPU affinity.

## Compare the settings

Use the same car, course, camera, graphics API and window size for every run. Run the same section once to warm the cache. Compare two more passes in reverse order. Check for audio dropouts and long frames as well as average FPS. Leave the preset off if it makes the game slower.

The Windows disc picker also has a graphics dropdown. An explicit command-line scale takes precedence.

On Monte Carlo SS1 with two logical processors sharing a physical core, the single-core option reduced 99th-percentile frame time from 58–63 ms to 31–32 ms. With one logical processor on each of two physical cores, the regular Low Spec option averaged about 49.6 FPS and the single-core option about 41.8 FPS. These were short warm-cache runs on Intel UHD 770. They do not predict performance on a Vega 3.
