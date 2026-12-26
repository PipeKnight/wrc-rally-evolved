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

## Release v0.2.28

Published on 26 December 2026 from `ff45f6c`, built in [run 52002304552](https://github.com/PipeKnight/wrc-rally-evolved/actions/runs/52002304552).

- [x] v0.2.27 on Linux, a complete setup without a compiler of the computer's own: both starts with `--direct` refused. A second setup repaired it.
- [x] v0.2.28 over that folder and in an empty one: the setup and two starts with `--direct` each. A memory card in the folder stayed as it was.
- [x] The window follows the game's own 16:9: not resized, resized and in full screen with a window manager, on Linux.
- [x] The update of the patched sources from v0.2.27 in Windows PowerShell, on GitHub. The first candidate, `f92e073`, had changed a released patch; the update to it would have stopped with "Could not apply". It was found before publishing.
- [x] The finished EXE under Wine: its 127 files, and its disc check with the right disc, another game and a file of zeros. The AppImage from GitHub: its files, and a start up to the language menu.
- [ ] The whole setup and the game on a real Windows PC. Anything on a Mac.

## Launcher Features in RecompLauncher

RecompLauncher counts four features since December 2026. Results out of six in older notes use the previous scale.

On 26 December 2026 the Developer Hub showed 3 of 4 for this game with Easy Setup, Game Settings and Cloud Saves. Straight to Game was missing because the profile did not say what Play opens.

- [x] Start the released v0.2.27 packages with the launcher's own arguments and list every window. The Linux AppImage and the Windows EXE under Wine open the game without the disc picker. A small test window stood in for the compiled game. As a control, a normal start of the EXE showed the picker.
- [x] Add `"opens": "game"` to `start` in `recomplauncher.json` and cover it with a unit test.
- [x] Close the empty console window that stayed beside the game when RecompLauncher started the Windows EXE. It can still flash at the start. Messages and the exit code reach the launcher as before.
- [ ] Repeat the start in RecompLauncher on Windows and with the macOS package.
- [ ] Confirm 4 of 4 on the Hub card. RecompLauncher reads the profile inside the release, so this needs the next version.
