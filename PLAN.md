# WRC: Rally Evolved acceptance plan

1. Establish a Windows baseline on a retail disc. Capture the farthest screen or stage reached and record driver and renderer details.
2. Verify the European original and Platinum discs separately, even where they share a boot executable. Use the boot serial and executable contents to select the build. Include the French `SCES-53680` edition when a copy is available.
3. Finish a special stage and check physical controls, timing, co-driver calls, commentary, engine audio, steering and damage against the original. Include a stage with hazards.
4. Save the result. Exit the process, restart and verify that the same profile and result load.
5. Check native Linux and document supported setups before packaging a playable build.
6. Reach a stable 40 FPS at native rendering scale on the Intel UHD 770. Measure successful presents in one-second intervals from stage start to finish, excluding loading and diagnostic capture. Check the lowest intervals and the 95th-percentile frame time, along with stage timing, audio continuity and car shadows.
   - Passed on Monte Carlo SS1 at 640×480 output, 1× rendering and Vulkan on Windows 11. The slowest of 1,023 complete intervals was 40.99 FPS. [Measurements](docs/windows-probe.md#native-scale-16-bit-sprites)
   - A later full run with higher concurrent CPU load dropped below 40 FPS. A checkpoint replay of the village at lower CPU load stayed above 49.7 FPS. [Full-stage and checkpoint measurements](docs/windows-probe.md#full-stage-replay-with-native-lane-ordering)
   - Track sustained 50 FPS at native rendering scale on low-end hardware as a separate performance target. Use the complete-stage measurements above on the UHD 770 and repeat on other available low-end configurations. Compare dips below the PAL cadence alongside host load, and retain the stage timing, audio and image checks.
