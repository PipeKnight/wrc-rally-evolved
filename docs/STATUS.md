# WRC: Rally Evolved — status

Older tests are in [windows-probe.md](windows-probe.md) and [slow-stages.md](slow-stages.md).

## 27 December 2026 · Version 1.0.0

What is new since v0.2.28, and what it was tested with:

| Change | Tested | Not tested |
| --- | --- | --- |
| Unknown controllers, the community's list of layouts, several controllers of one model | `ps2padtest` on Linux with virtual controllers, in three layouts and with every 8BitDo entry of the list | Real controllers |
| A controller that comes back gets its old port | The same test. In Spain SS1 the game stops with its own message when the controller is pulled out, and goes on afterwards | Real controllers |
| Full screen on Linux without a window manager | `ps2fullscreentest` | |
| Source folders named after their patches | Linux: setup with the disc over the folder of v0.2.28, two direct starts, a second setup. Windows PowerShell 5.1: `scripts/Test-WindowsUpdate.ps1`, without a disc | A whole update on Windows; a setup on a Mac |
| Setup fills the graphics driver's shader cache | Linux, NVIDIA card: first picture after 2.2 to 2.7 s instead of 17 s or more; the setup goes on without a card | Windows, Mac, AMD, Intel; an update of the driver |

**Fast opening** (F1, RecompLauncher, `--fast-opening`; off by default). The game shows logos for 985 frames and takes no button there. With the setting it
runs them without a speed limit and without sound. Measured on Linux with an NVIDIA card, four starts each: 3.3 to 4.7 s to the language choice instead of
19.6 to 19.8 s. A profile was then created on a new memory card: the state of the game and the card were byte for byte the same with and without it, and
the sound had its usual reserve three frames after the restart. `ps2padtest` checks the line in `keys.ini`. Not tested: Windows, Mac, the disc SCES-53680.

**Wide race camera with 16:9 chosen in the game.** The camera took only the game's value for 4:3. Compared in Spain SS1 at 21:9 and 16:10, drawn in software on
Linux: the old runner squeezed the picture into 4:3; the new one draws the same picture, byte for byte, whichever format is chosen in the game. `ps2formattest`
covers four window shapes. In a window as narrow as 4:3 there is nothing to widen. **Request 16:9** (`--widescreen`) alone only stretches the picture.

**Edge smoothing chosen in the EXE.** `Run-Windows.ps1` clears the environment and dropped `PS2_LOOK`. `scripts/test_launcher_profile.py` now compares what the
EXE sets with what the script keeps; without the fix it fails. Not started on Windows.

**New default keys.** The game's page for player 1 (options, controls, configurations) names throttle and brake on the right stick as well. Tried in the game: right
stick up speeds the car up and does nothing in a menu; Start and Triangle together pause, go on, and go back one page. `ps2padtest` presses the new keys and checks
that only untouched old defaults in `keys.ini` are replaced. Nobody has driven with them by hand yet.

**No usable graphics card.** `patches/speed-46-no-software-card.patch`, from the Enthusia port, where a player's computer crashed in the Basic Render Driver. Five
starts of 200 frames on Linux: without a driver, with a software driver, the same asked for by name (each time the software renderer draws and the player is
told), with `PS2_GPU_SOFTWARE_ADAPTER=1`, and with the NVIDIA card. The note was seen on a screen and was gone after 12 seconds; that is
Wangan Midnight's correction, the first form of the patch never took it away. The setup says it too. Not tried on Windows with this game.

**Names of the picture formats.** RecompLauncher remembers the position of a choice, not its name (read in its source on 2026-12-27), and the EXE saves the argument. So the names could change;
the order may not, and new choices go to the end. `scripts/test_launcher_profile.py` checks it. The F1 menu has no picture format. Not looked at in the launcher or on Windows.

**How to leave the game.** `patches/speed-47-start-hint.patch` shows "F1: menu and quit" once per start, for five seconds after about a second of pictures. Seen on a virtual screen at 1280x720
and 640x480: it stands above the text of the logos, and without a usable graphics card it comes after that note. It does not come when the menu was opened before.
`PS2_START_HINT=0` leaves it out. `ps2padtest` covers the rules.

**Slow seconds in the log.** `patches/speed-48-slow-seconds.patch`, made for the Enthusia port, in the form of Kaido Battle 2: one line for each second below 95 % of the speed, at most 600.

**The packaging on macOS** names the step that failed and tries the disk image three times. From the Tokyo Xtreme Racer 3 port; `scripts/test_macos_package.py`.

## What the release of 1.0.0 still needs

1. Done: the version in `scripts/WrcRecomp.cs` and the README, and the [release text](RELEASE-1.0.0.md). Nothing in the program or the packages compares versions.
2. Packages for Windows, Linux and macOS from GitHub, all of one commit, with their checksums checked.
3. **The full update on Windows over v0.2.28 with the disc**, under Wine as far as it goes: set up v0.2.28, put a memory card, changed keys and a quick
   save there, then run the setup of the new version. It passes when
   - the new source folder is built and the old one is gone,
   - the memory card, keys and settings are byte for byte the same, and the quick save still loads,
   - the game starts, also with `--direct`, and a second setup builds nothing again.

   Under Wine this shows nothing about real Windows drivers. If a part cannot run there, the release text says so.
4. **The finished EXE with the right disc and with a wrong one.** With the right disc it sets up and starts the game. A wrong or damaged image gets a clear
   message and leaves neither a half-built folder nor a changed card.
5. The new setup step on Windows: `easy-setup-card.log` says that a card drew the two pictures, or the setup goes on without it.
6. The finished AppImage on Linux: setup, start in a window, direct start, and the update over v0.2.28 once more with this very file.
7. After publishing: download the files again, compare the checksums, and check the page in RecompLauncher.
