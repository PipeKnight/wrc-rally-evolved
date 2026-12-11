# WRC: Rally Evolved acceptance plan

1. Establish a Windows baseline on a retail disc. Capture the farthest screen or stage reached and record driver and renderer details.
2. Verify the European original and Platinum discs separately, even where they share a boot executable. Use the boot serial and executable contents to select the build. Include the French `SCES-53680` edition when a copy is available.
3. Finish a special stage and check physical controls, timing, co-driver calls, commentary, engine audio, steering and damage against the original. Include a stage with hazards.
4. Save the result. Exit the process, restart and verify that the same profile and result load.
5. Check native Linux and document supported setups before packaging a playable build.
6. Sustain at least 40 successful presents per second at native rendering scale on the Intel UHD 770 without heavy background activity. Measure each complete one-second interval from stage start to finish, excluding loading and diagnostic capture. Check the lowest intervals and the 95th-percentile frame time, along with stage timing, audio continuity and car shadows.
   - Passed on Monte Carlo SS1 at 640×480 output, 1× rendering and Vulkan on Windows 11. The slowest of 1,014 complete intervals reached 42.06 FPS and there were no audio underruns. [Measurements](docs/windows-probe.md#native-bilinear-reads-from-decoded-textures)
   - In the later full run with heavier concurrent CPU load, 26 of 1,031 intervals fell below 40 FPS. Replaying the village on that same build at lower CPU load kept all measured intervals above 49.7 FPS. [Full-stage and checkpoint measurements](docs/windows-probe.md#full-stage-replay-with-native-lane-ordering)
7. Verify that a clean Easy Setup run prepares local EE and VU1 caches before play. Check both PAL DVD revisions, repeat setup, profile preservation, and first-stage timing on the UHD 770.
8. Check the classic and racing trigger layouts through the PS2 pad protocol, then verify partial throttle and braking in a stage.
