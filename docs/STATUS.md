# WRC: Rally Evolved — status

Older tests are in [windows-probe.md](windows-probe.md) and [slow-stages.md](slow-stages.md).

## Since 1.0.4, not released yet

- **The setup ends on a Windows PC that refuses PowerShell scripts, which is how Windows comes.** The start program allows them for its own process only (`-ExecutionPolicy RemoteSigned`), and PowerShell notes that in the variable `PSExecutionPolicyPreference`.
  The engine's `env.ps1` clears all variables that are not on a list, and after it the setup loads `VectorPrograms.ps1`: refused. In every version since 0.2.27, read from the code; seen twice with a build of 1.0.5 on a Windows 11 PC with the default setting. What was left after that error:
  the EXE's own start ends with the same error, and `--direct`, the way RecompLauncher plays it, runs with 0 built-in vector programs. The variable is on the list now. `scripts/Test-ScriptPolicy.ps1` asks for the permission of the process, so it fails without the repair on every computer, whatever that one allows.
- **On that PC with the repair** (RTX 4070, Direct3D 12, the real disc): the whole setup from an empty folder in 6.1 minutes, 694 vector programs built in. A recorded start of Monte Carlo SS1 at 3x with the real sound device: 1,200 pictures at 50 a second, the longest 20.2 ms, sound without a gap.
  Without a limit 91 pictures a second with the two helper threads and 65 without, 12 of 12 pictures the same. F5 and F8 in a new start, a new memory card formatted, written and read, and four ends (the window's cross, Alt+F4's message, half a second after the window came, the start program ended by force) leave no program behind.
  180 changes of the window in three minutes at 3x: no freeze. Not done there: the update over an older version, whole stages, a real Alt+Tab.
- **The signed EXE of 1.0.5 on the same PC**, marked as downloaded, with the default setting for scripts: the whole setup from an empty folder, 694 vector programs built in, no script refused. The same start of Monte Carlo SS1 with the real sound device, 1,100 pictures each:
  50.0 a second at 1x and 49.9 at 4x, the longest 20.5 ms, sound without a gap, nothing compiled while playing. F5 and F8 after the start and while driving; the window's cross and the start program ended by force leave no program behind. That setup took 19.3 minutes and not 6:
  the unseen race of the setup alone took 8.4 minutes instead of less than 2, and was as slow when repeated. The reason is open; the virus scanner was at work, other programs were not. Saving pictures (`--frames-dir`) costs speed: 45 to 46 a second, so never measure with it.
- **The last two steps of the setup on a Mac with Apple's own Python.** That is 3.9, and `Warm-Card.py` and `Tidy-Build.py` used an option of `tempfile` from 3.10. In 1.0.4 and before, these steps end with an error there: the card is not prepared and
  the build's files are not deleted. That is read from the code, I have not run it on a Mac. `scripts/test_python39.py` looks for such calls in all packaged scripts.
- **A setup that is closed during its second build catches up.** The setup takes the vector programs out of the running game and builds the game once more with them. It noted "done" when it had taken them. Closed after that, the next setup left
  the game without them, and they were compiled while playing, until the next version. So in every version since 0.2.27. Now the note counts only when that build is finished, on Linux and macOS the next setup also brings back the runner of the first build. Seen with the real disc on Linux:
  a setup ended at 68 % went on with 0 built-in programs, and its unseen race compiled 222. `scripts/test_vector_programs.py` and, on Windows, `scripts/Test-VectorPrograms.ps1` have it; the scripts of before fail both. A folder that an older version left
  like this is noticed twice: every change to the patches gives the build another folder, and the note is the checksum of the older script, which no longer counts. **Open:** the same with the real disc and the repair.
- **No Windows start looks through all PowerShell modules.** The script that runs at every start loads the two modules it needs by name, as my engine ps2nr does (f8e0c26).
  `portable.ps1` is pinned by its checksum here, so the line stands in `Run-Windows.ps1`, which runs first. Measured on one Windows 11 PC with 300 made-up modules and a script of one command: the first start 7.3 s without the line, 1.8 s with it; later ones about the same. `scripts/test_module_names.py` watches the order.
- **Reflection on the car on wet roads.** It went out for single pictures, and in the others it covered the whole car instead of fading out. The game clears a small map with its depth buffer set beside it, and then draws over the whole
  screen without setting the depth buffer back: that depth ran over the mask of the reflection. `speed-63-depth16-beside-32.patch` leaves 16-bit depth beside a 32-bit picture unwritten, `PS2_DEPTH16_BESIDE_32=1` brings the old way back, `ps2depthbesidetest` tests
  the rule. Checked with every picture on an NVIDIA card, the same program with and without it: 1,100 pictures of Spain have 20 sudden changes instead of 60, and what I saw of the rest is the scene itself; Monte Carlo (8) and Sweden (7) stay the same. What a console does
  here is not proven; the mask of the game only makes sense this way. Not tested yet with a whole setup, on AMD, Intel or a Mac.

- **A slow computer no longer loses the first-stage step to a time limit.** `Warm-Stage.py` ended it after an hour in all, or after ten minutes without a new file or log line. Now only an hour without one ends it, and ten minutes once the unseen game has played
  to its end, because a display driver can hang there and the run is checked once more then. Found in Tourist Trophy. Tried with a made-up game (`scripts/test_warm_stage.py`). **Open:** a setup on a computer that really is this slow.
- **Auto waits for the compiler.** While vector programs are still being compiled, the game runs slowly, and Auto took that for a slow graphics card: it went to 1x and stayed there. Pictures with many programs still in the slow way no longer count, for a
  minute at most. `speed-65-auto-compiling.patch`, from my TOCA Race Driver 3 port (61414bf) by way of WRC II Extreme. `ps2autoscaletest` needs no game and passes on Linux. **Open:** the limit of 200 slow calls a picture was measured in TOCA Race Driver 3, not here.
- **A window in the background lets go of the controller.** Whoever held a trigger and switched to another window left the game going on with it. Now the game gets no button and no stick there, and what is still held on the way back counts only after it was
  let go. `speed-66-background-window.patch`, from my engine ps2nr (672bd3e), with its test in `ps2padtest`, which passes on Linux for all three layouts. **Open:** a real window with a real controller.
- **At 3x and more on Windows the game could stand still for ever.** From 3x on, chosen in the launcher or by `--render-scale`, a helper thread shows the picture. Showing a picture can send the window a message, and the
  sender waits for the answer, but the window's thread was waiting for the helper: [Microsoft names this deadlock](https://learn.microsoft.com/en-us/windows/win32/direct3darticles/dxgi-best-practices). 1.0.4 has it too.
  `speed-71-helper-wait.patch`, unchanged from my Rumble Racing port, answers such messages while it waits. `scripts/Test-HelperWait.py` shows 300 pictures in a real window on Direct3D 12 without a disc and sends the window a message before each:
  on an NVIDIA card the sources of 1.0.4 stop, with the patch all 300 come, also with a helper up to 3 ms late. `ps2tilelisttest` passes. **Nobody has met it as far as I know:** without the made-up message, 578 changes of the window (size,
  full screen, minimised, Alt+Enter) did not stop the old version, and neither Direct3D 12 nor that driver sent a message. That window was on a desktop nobody sees. **Open:** other drivers, overlays, and the real game with the patch.
- **A page "Display settings" in F1**: full screen, window size, VSync on or off, less input lag, and the pictures a second in a corner. Kept in `keys.ini`; what the launcher or a variable sets wins and locks its line; without a choice nothing changes.
  `speed-67-display-settings.patch` is Rumble Racing's, fitted to the line "Fast opening" of this menu, `speed-68-window-size-format.patch` Kaido Racer's, unchanged; `speed-69-window-size-game-wide.patch` is new.
  The window sizes follow the picture: when the game's own option switches to 16:9, a window of one of the offered sizes gets wider, also at the next start; one pulled by hand stays. `ps2displaysettingstest` needs no game; `ps2padtest` passes as before.
  **Open:** the page in a window of the real game. The start window on Windows opens the wide camera and 16:9 at 1280x720 and with that locks the line for the window size.
- **No start repeats a preparation that did not finish.** `Warm-Stage.py` and `Warm-Card.py` ran again before every start of the EXE or AppImage when they had failed or had been closed, the first one for many minutes. Now the attempt is noted before it begins, the game starts, and only a
  new setup or a new version tries again. RecompLauncher skips both steps, so its players never had this. Found in Tokyo Xtreme Racer Zero, and `scripts/test_one_attempt.py` comes from there; the scripts of 1.0.4 fail it three times. WRC 3 and WRC 4 do not have the fault.
- Esc presses Start and Triangle together. In the first WRC and WRC II Extreme that changed the view after a pause. Not here: from a saved drive, the view after the pause is the same with Start alone and with both, gone on with Esc or with "continue game" in
  the menu. Triangle alone does change it. So the keys stay as they are.

## 1 January 2027 · Version 1.0.4, published (from `d76b982`)

- **Folder of the game's files on Windows.** The start window says where they go or are, with the free space, and **Change...** picks another folder or moves an installation. `--move` and `--where` do the same without the window. `scripts/GameFolder.cs`
  is the shared file of my The Fast and the Furious port; `scripts/Check-FolderChoice.py` works the real windows with a stand-in for PowerShell. RecompLauncher and `--data-dir` decide alone, as before.
- **After a move**, files of CMake that name the old folder are deleted, so that an unfinished setup configures anew. By reading the code, nothing that a finished game checks depends on its folder. **Open:** nobody has seen a finished game start after
  a move on Windows. The window therefore says before moving that a new setup may follow. With square brackets in one of the two paths it always follows, because such a folder keeps its build in `%LOCALAPPDATA%`.

- **Less left behind.** After a finished setup `scripts/Tidy-Build.py` moves the build's own files aside, starts the game once without a window and deletes them only if it runs. On a build for Windows made on Linux these are about 157 of 263 MB; the
  downloads of the libraries stay. `scripts/test_tidy_build.py` checks it with a made-up build.
- **Fewer tools for playing, Windows.** Once nothing is left to build, CMake, Ninja, MinGit and the compiler's parts for other processors go: 605 of 973 MB. The compiler and Python stay, and BusyBox, whose site refuses some
  downloads. `ToolIntegrity.cs` accepts this set, by a second fixed checksum, only for the start of a finished game. A build asks for the full set and fetches the missing tools, about 286 MB; an update does so too. Version 1.0.3 does not know the
  small set and fetches the tools again. `scripts/test_tidied_tools.py` has made-up tools, `Test-WindowsLetters.ps1` the real ones.
- **The disc image had a second name.** On the same drive the build made a hard link to it in the setup's folder, so deleting the image freed nothing, and a move to another drive would have copied 4 GB. The link goes after the setup and
  before a move. An image without another name stays.

## 31 December 2026 · Version 1.0.3, published

1.0.3 is out since 31 December 2026, built from `4436a1b`. The published files were downloaded again and are the checked ones, byte for byte. What was checked is below.

- A second start while the game runs is refused, by the lock beside the memory card (after my Tokyo Xtreme Racer Zero port, 933658b). It used to open a game without a card. Setup and starts with `--no-save` are not affected. `scripts/test_second_start.py`.
- The setup on Windows works with an EXE that Windows marked as downloaded. Since 0.2.28 it takes its tool check out of the EXE, and .NET refuses to load
  a marked file by its path: "An attempt was made to load an assembly from a network location". The EXE is now read as bytes. Shown on Windows 11 with
  the finished EXE of 1.0.3, marked and not marked; `scripts/test_marked_exe.py` marks a program itself.
- `scripts/Check-FinishedExe.py` sets the game up with the finished EXE on a real Windows, marked as downloaded: as RecompLauncher starts it and as a
  double-click does, with a made-up disc and up to the first step of the compiler. The package run uses it. The site of BusyBox refuses GitHub's machines,
  so there it ends after five of the six build tools. `windows-setup.yml` does the same over folders of older versions, with or without the mark.
  There the marked EXE of 1.0.2 stopped before its first tool, as described above. The older versions have not been set up there yet.
- `windows-letters.yml` sets up on GitHub's Windows in two folders with letters such as Á, Ł and Ж, with a made-up disc. BusyBox is left out there, because its site
  refuses GitHub's machines; `scripts/Test-WindowsLetters.ps1` says what that leaves untested. Passed on 30 December 2026 in four folders, up to the
  finished build: a plain name, José Iñaki, José Iñaki Ángel Íñigo and Łukasz Иван Ж. So a user's name with such letters does not stop this setup there.
  One player's report that 1.0.2 does not set up stays open, its cause is not known.
- A freshly unpacked folder of build tools is moved into place with up to ten seconds of patience, as the sources already are. A virus scanner that held
  a file for a moment ended the setup before.
- `WrcRecomp.exe` ties everything it starts to itself (`TieTogether`, from my port of the first WRC). `scripts/test_ends_together.py` compiles that part on Windows and looks whether a program goes on after its parent was ended.
  When the setup or the game ends by itself, the EXE lets go of the rest first (after my R: Racing Evolution port, be22391). Otherwise Windows would
  close an editor that the player opened with `keys.ini` from the F1 menu, unsaved text included. The first 1.0.3 packages, never published, did that.
- The unseen drive of the setup counts its looks at the progress and not the clock, so a computer that slept does not end it. It gives up after thirty looks, ten minutes, without a new file or line of the log; before after four minutes.
- **Square brackets in the path, Linux.** With the downloaded build tools the setup stopped in a folder such as "Games [PS2]": the installer read the path as a list, CMake knew no compiler there, and the files of the achievements library were not found.
  Repaired in `LinuxPortableTools.sh` and `speed-58-brackets.patch`, both from my R: Racing Evolution port (bd5c6b7), where a whole setup in such a folder passed. `scripts/test_brackets.py` tests CMake and the library. Not run here yet: a whole setup of this game
  in such a folder on Linux. On Windows the build has been outside of such folders since long ago.
- **Old build tools on Linux** are deleted when the setup has installed them again, for example after the folder was moved: about 1.45 GB each time stayed before (`clear_old_linux_sdk`, from my R: Racing Evolution port, ee5108a). `scripts/test_linux_tools.py`
  ends the process after each of five steps; the next setup repairs the tools and leaves nothing of the old ones. Not run with the real tools of this game.
- **Compilers after the end, Linux and macOS.** The compilers that translate code while the game plays went on after the game was closed or had crashed, and slowed the computer until they were done. Now they end with it (`speed-59-exit-compilers.patch`, from ps2-native-recomp ad607f9 and 1c886f8,
  tested there with this game). `ps2exitcompilerstest` passes with the sources of this game. Seen in WRC 3 with software Vulkan: closed while it compiled, three compilers were left before and none now, and the game was gone 0.2 s after its last line; killed, two before and none now. Not tested: macOS, a real crash.
- **Dark shapes on the road** ([issue 8](https://github.com/PipeKnight/wrc-rally-evolved/issues/8)). Parts of the road went dark for a single picture. The game draws the road and then a bright layer on it with the same corners, but takes the
  perspective from two different units of the console: DIV for the road, ERCPR for the layer. Here the two differed in the last bit for about every second number, now and then a corner moved by a sixteenth of a pixel, and the layer fell behind the road.
  Now both give the same number here (`speed-60-reciprocal-as-divide.patch`; `ps2reciprocaltest` compares four million numbers and fails without it).
  That is not proof of what a console does: a recording made on one differs from the new number in the last digit of one result, so the words in the patch, that the two agree on the console, say too much. I keep the change because the visible fault is gone with it.
  First minute of Monte Carlo SS1 on an NVIDIA card with Vulkan, every picture, 1.0.3 beside the
  new build, at 1x and 2x: every such shape found in 1.0.3 is gone. What still changes from picture to picture is the exhaust smoke. Seen in the career with the real calendar and in a single stage alike: the calendar only sets the order of the rallies. Not tested: other stages, Windows, macOS.
- **Smaller things in the setup.** The game waits for the compiler of the vector programs as long as it gets on, and no longer 90 seconds in all (`speed-61-vu-progress.patch`, from my Kaido Battle 2 port). The build script goes on when it cannot
  read the compiler's date (`speed-62-compiler-stamp.patch`). The AppImage is made with AppImage's tools from fixed releases, and the check of `recomplauncher.json` no longer depends on one website (`scripts/check_schema.py`, from my Rumble Racing port).
- **A failed setup says why.** On Windows its last lines name the reason, the first error of the compiler and a program that Windows or a virus scanner stopped, in plain words; the same goes into `logs/setup-error.log`, the file that RecompLauncher sends with a
  report (`scripts/SetupError.cs`). `scripts/test_setup_error.py` runs it on made-up setups; `windows-places.yml` sets the finished EXE up in a folder with accents and on a full disk, on GitHub's Windows. Not seen: a real virus scanner that stops a program.
- **Travel of triggers and pedals.** The accelerator does nothing up to pressure 16 of 255 and is full at 80 (24 gives 9 %, 40 gives 46 %, 64 gives 91 %), the brake does nothing up to 16 and is full at 112 (24 gives 4 %, 48 gives 34 %, 80 gives 73 %).
  Up to 1.0.3 more than half of the travel of an analog trigger or pedal did nothing. `racing-triggers` and the wheel layouts now spread it over these two ranges (`speed-57-pad-pedal-range.patch`, from my Kaido Battle 2 port; `PS2_PAD_PEDAL_RANGE` sets
  others). The classic layout keeps its pressures. Measured with one car on one stage, Spain SS1, from a saved state, 21 pressures for each pedal. The controller test covers what the game receives. Not tried: a real trigger or pedal in a drive.
- After five seconds of silence every step of the compiler is named (`speed-56-setup-news.patch`, after my R: Racing Evolution port).
- The search for vector programs passes over data that looks like an upload code (after my WRC II Extreme port, e15b7bb). On this disc it changes nothing.
- The setup prepares vector programs for editions that are not in its table, such as the French disc `SCES-53680`. It searches the memory of the
  running game for them, after the way of `tools/vectors.py` in my Kaido Battle 2 Recomp. Measured with `SCES-53247` treated as an unknown
  edition: 444 of the 449 known starts of the second unit are found. The setup takes 1,091 programs instead of 454 and spent about seven minutes
  on them with one build slot of a busy machine. A drive in Spain from a quick save, 300 pictures long, then compiled no vector program while playing.
- Still missing for such an edition: the five programs of the first unit, which are interpreted, and the first stage, which needs a recorded
  route. I have no image of the French disc, so nothing of this has been seen on it.

## 29 December 2026 · 1.0.2 published, and the check of its files

1.0.2 is out since 29 December, built from `87e7767`. The change for the old FXC shader compiler came after it and is not in it. Before the release, the finished files went through a full check on Linux with the
real disc. No fault was found.

- **Files.** The Linux packages hold the same files as a build made separately from the same commit. The patches out of the EXE give the same sources as those of the Linux setup. The disc check takes the real disc and refuses the one of WRC 4.
- **Setup.** A whole setup from an empty folder took 948 s on a busy machine, then two starts. A setup closed while it unpacked the graphics library built the game at the next start, and so did an update over a 1.0.1 stuck at that point.
- **Update over 1.0.1.** Memory card, changed keys, wheel file and quick save stay the same byte for byte, the old build is removed and nothing is translated again. A quick save made while driving with 1.0.1 loads in both versions with the same pictures.
- **Same picture and sound as 1.0.1.** Three minutes in Spain: 90 of 90 pictures and every byte of the game's sound. The car drove for about 20 seconds and then stood against the rocks. From power-on through the menus into a stage in Great Britain, with an option
  changed and saved: 84 of 84 pictures, the sound and the written memory card. A new start loads the option.
- **On an NVIDIA card.** Every setting in RecompLauncher's list starts, and a short drive with the wide camera and with 4:3 looks right. The first start takes as long as in 1.0.1.

Not covered: the game on a real Windows PC, the way from RecompLauncher through the EXE into the game, a start on a Mac, AMD and Intel graphics, the French disc, and the test by hand.

## 29 December 2026 · Version 1.0.2

**A setup closed while it unpacks.** The backend's scripts took a half-unpacked wgpu-native for complete. The published Linux package of 1.0.1 was killed with everything it had
started while `libwgpu_native.a` was being written: both later starts stopped while linking, and the same after the library's folder alone had been deleted. With
`patches/speed-52-complete-downloads.patch` (from the Tokyo Xtreme Racer ports, adapted) each download is loaded, checked and unpacked in a folder of its own and moved into place at the end.

| Case, Linux, the real disc | Next start |
| --- | --- |
| 1.0.1, closed while unpacking | Fails, and again |
| 1.0.2, closed at the same moment | Builds the runner |
| 1.0.1, closed at that moment, then 1.0.2 over it | Builds the runner in a new folder |

`scripts/test_setup_steps.py` checks the same scripts without the internet. SDL2 and DXC on Windows have the same new way.

Windows, on GitHub's machines, without a disc (run 52421927072): the scripts of the published 1.0.1 do not link after they were closed while unpacking. Those of 1.0.2 end with
complete libraries in all eight cases, closed while loading, unpacking or copying each of the three. An update of a stuck 1.0.1 works too.

**Progress of the setup.** Each download and the compiler's own count of its steps move the bar (`patches/speed-53-setup-progress.patch`), as do the build tools and the preparation of the
first stage. **Compile jobs:** one for each thread and for every 2 GB of memory, at most eight.

**Slow textures.** `patches/speed-51-textures-ordinary-memory.patch` brings `host-uploads` to the form that WRC 3, WRC 4 and other ports already use. In 1.0.1 only the large
uploads change over to ordinary memory when an NVIDIA card on Linux becomes extremely slow; now the textures are watched and change over too. Tested with textures slowed on purpose,
on a busy machine with an NVIDIA card under Vulkan:

- In the race the log showed the changeover of the textures and of the other uploads. 1.0.1 does not notice slow textures alone.
- 15 pictures of the race with the changeover are the same as 15 of 1.0.1.
- The start takes about as long with slow textures as without them, in 1.0.1 too (27.5 and 26.5 s). At the start the delays stay below the limit, so nothing changes over there.

Not covered: the real fault of the slow uploads, which was only imitated, and textures much slower than the imitated ones.

**No sound driver.** One `SDL_Init` for picture, sound and controllers failed as a whole, so without a usable sound driver the game closed at once (seen with 1.0.1's code: a driver
name that SDL does not know, and ALSA where there is none). `patches/speed-54-sound-driver.patch` and `speed-55-silent-clock.patch` come from WRC 3 Recomp: the game starts without
sound and keeps its speed. The package check compiles and runs their two small tests.
Checked with a package of this version: 400 pictures from the start with a sound driver, with an unknown name and without ALSA. Thirty seconds of Spain in a window look and sound the
same as before the change, with and without a sound driver (30 pictures, the game's sound byte for byte).

**"The request is not supported" on Windows.** A launcher without a console can leave an input handle that Windows refuses to duplicate. Python does that as soon as the output of
a program is redirected and its input is not named, so the start of the game failed with error 50. Every start names its input now. `scripts/test_input_handle.py` starts a program
through the game's own start function with such a handle, with and without the correction; it needs Windows and passed
on GitHub's. A small program stood in for the game there; the whole way from RecompLauncher through the EXE was not tried.

## 28 December 2026 · Version 1.0.1

A player on Windows waited minutes behind a black window with 1.0.0. The game built the shaders of four resolutions before its first picture. Under
Direct3D 12 they first go through Microsoft's DXC or, without it, the old FXC of Windows. Nothing keeps that result, so the step of the setup
cannot save this part. In logs from players one resolution took 0.8 to 5.8 s with DXC and 12 to 14 s with FXC.

| Change | Tested | Not tested |
| --- | --- | --- |
| Only the chosen resolution is prepared before the first picture, the others in the background; a note in the window | Linux, NVIDIA card, Vulkan, a busy machine, eight starts each. Empty shader cache: first picture after 8.9 s (median) instead of 32.6 s, with the note on the screen. Filled cache: 1.9 s, before 2.1 s. In a paused stage a switch to 3× and back to 1×, with the background work finished and in the middle of it: the same picture as in 1.0.0 except for the pulsing mark of the menu. `ps2padtest` | A real Windows PC, a Mac |
| Without DXC, Vulkan comes before FXC | Under Wine with Microsoft's FXC, 1.0.0's order had not one of the four resolutions ready after 280 s. The new order is only compiled so far; its test on Windows is `scripts/Test-GraphicsStart.ps1` | A real Windows PC |
| DXC: a second way to download it, a clear message, once more in the background at a start | `scripts/test_shader_compiler.py` | A real failed download on Windows |
| The shader step of the setup counts as done only when it worked | `scripts/test_warm_card.py` | |

**Real Direct3D 12.** The workflow "Windows graphics start" passed on GitHub on 2026-12-28, with Microsoft's software card. With DXC the shaders of the chosen resolution were ready after 2.3 s. Without DXC the game asked for
Vulkan first, found none there and took Direct3D 12 with the old compiler: 29.4 s, of them 28.4 s for the draw program with mipmaps alone. A start without a usable card ends with an answer. The test covers the start of the graphics part, not the game.

**The published files.** 1.0.1 is out since 28 December, built from `4f4bdf2`. The same files went through a full check on Linux with the real disc SCES-53247, and no fault was found.

- The Linux packages hold the same files as a build made separately from the same commit. All patches from the EXE apply and give the same sources as the Linux package. The EXE (under Wine) and the Linux package take the real disc and refuse another game's.
- The whole setup from an empty folder (1,218 s on a busy machine), two starts and every launcher setting passed; the race was looked at with the normal and the wide camera.
- With an empty driver cache the shaders of the chosen resolution took 5.6 to 6.8 s, with the note on the screen. Half a minute of the opening was recorded with its sound, without gaps. Nobody listened to it.
- Update over 1.0.0: memory card, changed keys, the wheel's settings and the quick save stay the same byte for byte, and the pictures after the quick save are the same.

Not covered: a real Windows PC, a start on a Mac, AMD and Intel graphics, and the test by hand.

**From a player's computer.** The player on Windows who had reported the long starts wrote on 28 December that 1.0.1 takes "exactly 5 seconds to boot". Whether that was the first or a later start is not known.

## 27 December 2026 · Version 1.0.0

What is new since v0.2.28, and what it was tested with:

| Change | Tested | Not tested |
| --- | --- | --- |
| Unknown controllers, the community's list of layouts, several controllers of one model | `ps2padtest` on Linux with virtual controllers, in three layouts and with every 8BitDo entry of the list | Real controllers |
| A controller that comes back gets its old port | The same test. In Spain SS1 the game stops with its own message when the controller is pulled out, and goes on afterwards | Real controllers |
| Full screen on Linux without a window manager | `ps2fullscreentest` | |
| Source folders named after their patches | Linux: setup with the disc over the folder of v0.2.28, two direct starts, a second setup. Windows PowerShell 5.1: `scripts/Test-WindowsUpdate.ps1`, without a disc | A whole update on Windows; a setup on a Mac |
| Setup fills the graphics driver's shader cache | Linux, NVIDIA card: first picture after 2.2 to 2.7 s instead of 17 s or more; the setup goes on without a card. **Does not cover Direct3D 12's compiler, see 1.0.1** | Windows, Mac, AMD, Intel; an update of the driver |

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

## The check of the finished 1.0.0 files, 27 and 28 December 2026

On Linux, with the files that were published, built from `83f8349`:

- **Whole setup** from the tar.gz in an empty folder, 20 minutes on a busy machine; two starts after it translated nothing. The real disc is taken, the disc of WRC 4 refused.
- **Update** with the AppImage over v0.2.28, 13 minutes: memory card, changed keys, a wheel file, a quick save and the chosen disc were byte for byte the same, and only one build was left.
  Old keys that nobody had changed became the new ones. The quick save of v0.2.28 loads, and two pictures after it equal those of v0.2.28. The saved profile loads; with an empty card the game asks for a new one.
- **All 39 choices of the RecompLauncher settings** started. On an empty shader cache "Quality" took 25 to 37 seconds on the busy machine until its programs were compiled; setup prepares only the default.
- **Spain SS1 on an NVIDIA card,** with the wide camera and in 4:3: pictures looked at.
- **The files:** the AppImage equals a package built here from the same commit, the tar.gz holds the same. The 143 files in the Windows EXE equal the commit. Under Wine its disc check takes the
  right disc and refuses a wrong one, an empty file and a missing one. GitHub's Windows run tested the new source folders in Windows PowerShell.

**Not done:** building or starting the game with the Windows EXE of this version, not even under Wine; anything on a Mac beyond GitHub's build; the French edition.

