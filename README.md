# WRC: Rally Evolved Recomp

## Changes in v1.0.5

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v1.0.5)

On Windows at 3x and higher the game could freeze for good. I know of nobody who met it; it is repaired.

The reflection on the car on wet roads no longer flickers.

F1 has a page **Display settings**: full screen, window size, VSync, less input lag and the pictures a second.

No start of the game repeats a preparation that did not finish.

## Changes in v1.0.4

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v1.0.4)

Parts of the road no longer turn dark for a single picture, as they did in Monte Carlo ([issue 8](https://github.com/PipeKnight/wrc-rally-evolved/issues/8)).

On Windows the start window shows the folder for the game's files. You can choose another one, or move an existing installation with its memory card and quick saves.

The setup deletes what only the build needed, and when it fails, it says why.

With **Racing triggers** or a wheel, the whole travel of triggers and pedals counts.

## Changes in v1.0.3

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v1.0.3)

On Windows, when Direct3D 12 uses the older FXC shader compiler, startup now skips shaders for unused resolutions. Switching to another scale manually for the first time may take longer. Auto still prepares its fallback to 1×. DXC, Vulkan and Metal keep their existing behavior.

## Changes in v1.0.2

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v1.0.2)

A setup that was closed at the wrong moment works again. If 1.0.1 or an older version was closed while it unpacked the graphics library, half a file stayed behind and every later start of the setup failed. Now the setup unpacks each download aside and puts it in place only when it is complete. If you are stuck there, this version starts with a new folder, so nothing has to be deleted by hand.

The progress of the setup moves while it downloads and compiles, and says what it is doing. Before, it could stand still for minutes.

The setup compiles with as many jobs as the processor has threads, at most eight, and with one job for every 2 GB of memory. Before, it always took eight.

On some Windows PCs the game didn't start from RecompLauncher ("The request is not supported"). It does now.

Without a working sound driver the game starts without sound and keeps its normal speed. Before, it closed at once.

On Linux with an NVIDIA card, uploads to the card can become extremely slow. 1.0.1 already found a way around that for large uploads. Now the textures have it too.

## Changes in v1.0.1

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v1.0.1)

The window no longer stays black for a long time at the start. The game used to prepare the shaders of 1×, 2×, 3× and 4× before it drew anything. On Windows with Direct3D 12 a part of that work comes back at every start, and setup cannot do it in advance. Now the game waits only for the resolution you chose. If that takes a moment, the window says **Preparing the graphics card** and keeps answering. The other resolutions are prepared in the background while the game runs. If you switch to one of them before it is ready, a message says so.

On Windows the game compiles its shaders with Microsoft's DXC, which setup downloads. If that download failed, the game took the old compiler of Windows, which can need minutes at every start, and setup did not say so clearly. Now the game uses Vulkan then, and the old compiler only if nothing else works. Setup tries a second way to download DXC and tells you if it is still missing. A start from RecompLauncher tries again in the background, and the next start uses it.

Setup counts the preparation of the graphics card as done only when it worked. Otherwise it is tried again.

On a Mac, RecompLauncher can now prepare and start the game itself, with the ZIP beside the DMG. Memory cards then stay in the launcher's folder for the game, where it can back them up.

## Changes in v1.0.0

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v1.0.0)

The company logos before the language choice can run by quickly. The game shows them for about 20 seconds and takes no button there. Switch on **F1 → Fast opening**, which counts from the next start, or **Fast opening (logos)** in RecompLauncher, or start with `--fast-opening`. The game then runs as fast as your computer can until the language choice, without sound, and at normal speed from there. Nothing is cut out, and saves are the same. It is off unless you choose it.

The keyboard has new default keys, made for driving. The brake is no longer on the mouse.

| Keys | In a race | In the menus |
| --- | --- | --- |
| Arrow keys or W A S D | Throttle, brake, steering | Move |
| Space | Handbrake | |
| Q, E | Gear down, gear up | |
| C | Change view | Back |
| B | Look back | |
| R or Tab | Back to the road | |
| Enter | Throttle | Choose |
| Esc | Pause and go on | Back |

If you have changed keys, your `keys.ini` stays as it is. Otherwise the new keys replace the old ones at the next start. **F1 → Change keys** changes them. They expect the standard layout in the game's own controller menu.

**Wide race camera** also works when 16:9 is chosen in the game's own options. On screens that are not 16:9, such as 21:9 and 16:10, it switched itself off then and the picture was squeezed into 4:3. The choice now says what it does: it shows more of the road, and the speedometer and the other displays keep their shape. 16:9 in the game's own options stretches them, and so does the old choice **Request 16:9**, now called **16:9, stretched**. What you had chosen stays.

At the start the game says for five seconds how to leave it: **F1: menu and quit**.

The first start after setup no longer waits for the graphics driver. The driver compiles the game's shaders once and keeps them; setup now lets it do that, so the first picture came after about 2 seconds instead of 17 or more. That was measured on Linux with an NVIDIA card only. On Windows with Direct3D 12 the game compiles a part of its shaders at every start, which setup cannot do in advance, so the window could still stay black there; v1.0.1 changes that. Setup takes about 20 seconds longer for this, and goes on without it if no graphics card can be used. After an update of the graphics driver the driver may compile them again at the next start.

The game needs a graphics card with Direct3D 12 or Vulkan (on a Mac: Metal). Without one, Windows offers a stand-in called Microsoft Basic Render Driver, and the game could crash with it at the start. Now it starts there, says so for a few seconds, and lets the processor draw the picture. That is usually too slow to play. Intel graphics of the 4th Core generation (2013) and older are such a case on Windows.

Controllers that the game does not know by their model now work. Many get their button layout from the community's list. One that is not on the list joins when you press a button on it. If its buttons are in the wrong places, swap them under **F1 → Change keys → Gamepad buttons**.

A controller that comes back after an empty battery or a loose cable belongs to the same player as before. A message says whose controller is gone or back. The last line under Gamepad buttons, Controllers, lets the players swap.

On Windows, **2x + edge smoothing** and **3x + edge smoothing** in the start window, and `--edge-aa`, had no effect: the setting was lost before the game started. That is fixed.

On Linux without a window manager, full screen now fills the screen.

Setup builds each version in a folder of its own and removes the ones of older versions when the new one is ready. Updates no longer pile up on the disk, and an update can no longer fail over the files of the version before. If the new build fails, the old files are still there. Your disc and saves are not in these folders.

If a second of the game is too slow, the log says so, with the load of the processor and the waits for the graphics card. That helps me when you send a log about a slow stretch.

## Changes in v0.2.28

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.28)

On Linux, v0.2.26 and v0.2.27 could refuse to start the game from RecompLauncher after a complete setup, with the message "Linux tools are missing, outdated or damaged"; this is fixed, and the setup of this version repairs an affected folder.

The window follows the picture format you choose in the game. With 16:9 under aspect ratio in the game's options, the game squeezed its picture for a wide television and the window went on showing it at 4:3 with bars at the sides. Now the window shows 16:9 as soon as you change the option. A window that you have not resized grows wider. The launcher setting "Request 16:9" is no longer needed for this.

RecompLauncher now knows that Play opens the game at once. On Windows, no empty console window stays beside the game when a launcher starts it.

After a save, the memory card is copied in small steps instead of all at once, which can remove a short hitch on slower computers.

On Linux, setup also works on systems without `ar` and the other binutils programs. It clears away what a failed setup left behind, and the disc picker also works with kdialog. If you end the setup, the hidden game that it runs ends too.

Tested on Linux, and the Windows launcher under Wine. A real Windows PC and Apple Silicon are not tested with these changes.

## Changes in v0.2.27

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.27)

Races need less work from the processor. On the efficiency cores of an Intel Core i5-13500 with an NVIDIA RTX 4000 SFF Ada, the first seconds of Spain SS1 went from 62 to 89 pictures per second with four cores and from 44 to 54 with two, at native resolution on Linux without the speed limit. At 2x they went from 40 to 54 and from 35 to 44. The drawing path hands triangle strips to the graphics card as blocks, copies and decodes less, and still works with the wide camera on. The first vector unit and the calls into the second one run as compiled code instead of being interpreted.

Setup now takes the game's 699 vector programs from your disc and compiles them into the runner, so they need not be compiled during a race. For that it builds the runner a second time, which makes setup several minutes longer; it says so while it does it. On our test machine, busy with other work, a whole setup took between 10 and 24 minutes, against 9 for v0.2.26. It writes only to the setup folder: no program of the game is in this repository or in the packages. If the step fails, setup goes on and the programs are compiled while you play, as before.

The road is drawn more correctly, above all with the headlamps on. The vector units now add products as the console's adder does, dropping all but one bit of what falls off the end of the smaller number. This brings back a layer of road that was missing in some places beside the car. The headlamps' light no longer breaks up into dots: two of its passes may lie one depth unit behind the road, as the car's shadow already could.

The first setup after updating prepares the code caches again, because the older ones do not fit the new runner. Setup may now work for an hour on a slow PC before it gives up. The limit was 20 minutes.

On Linux, uploads to the graphics card go through ordinary memory if the usual way turns out to be slow on the machine.

The speed was measured on Linux with Vulkan. The Windows build ran under Wine only. A real Windows PC, Direct3D 12 and Apple Silicon are not tested with these changes.

## Changes in v0.2.26

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.26)

Windows now checks the installed build tools before use. If direct launch detects damage, run setup again to restore the affected tools from verified archives. The portable Linux SDK now checks installed files and compiler wrappers. Run `--prepare` once after updating to refresh an older SDK. Your disc and saves stay in place.

## Changes in v0.2.25

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.25)

The audio queue can now keep playing through a brief stall even when the game is already below full speed. This reduces short gaps in the sound. Sustained slowdowns can still interrupt playback.

Edge smoothing takes the output pixel footprint into account when reducing the image size.

## Changes in v0.2.24

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.24)

The runtime now handles common linear transfers and repeated row fills more efficiently. New optional audio diagnostics distinguish inactive voices from voices running at zero register volume. These changes do not guarantee higher frame rates. The standalone Windows disc picker now remembers fullscreen or windowed mode and the race camera, 16:9 request or original 4:3 setting. A standalone play launch with --disc uses these preferences, initially fullscreen with a wide race camera. Explicit display flags override the defaults. Managed and direct launches keep their own settings. Choose 2x or 3x with edge smoothing in the Windows graphics list, or use --edge-aa with a fixed scale. This starts the existing display filter for this session. It does not remove all texture shimmer. Use F2 to compare looks and reduce the scale if the game slows down.

## Changes in v0.2.23

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.23)

At 2× and higher, small indexed HUD sprites that shrink their source textures can keep fine strokes inside each pixel. This does not replace the original fonts. Native-scale GPU readback now shares a submission with preceding draws when possible. The desktop runtime also gains stereo voice diagnostics. Manual resolution changes can reuse shader pipelines at 1× through 4×.

## Changes in v0.2.22

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.22)

Choose 6× Ultra or 8× Extreme for higher internal resolution. The new road and mip filtering options help tune texture detail at a distance. The renderer checks GPU limits, warms up shaders and can return to 1× if a high scale fails. Windows setup also checks and repairs cached launcher files. Road filtering now follows matching texture seams and preserves distant road markings. Changes to the car shadow and smoke reduce flashing on Monte Carlo SS1. The Quality filter costs more GPU time. Some shimmer can still appear in motion. Eligible 6× scenes on discrete NVIDIA GPUs use a faster rendering path on Windows. The controls screen also shows driving hints.

## Changes in v0.2.21

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.21)

Windows launch reports now show brief drops in refresh rate and how long audio playback needed tempo correction. With optional hitch tracing enabled, the report separates event polling, graphics submission and presentation delays. Linux and macOS now prepare a separate copy of the runtime sources per revision so setup can reuse a previous installation without applying overlapping patches twice.

## Changes in v0.2.20

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.20)

Windows setup and direct play now restore a missing libwinpthread-1.dll from the local toolchain for runners built with RetroAchievements. The repair retries brief file locks. Diagnostic logs capture graphics stalls and audio interruptions. Keep your existing data folder and saves when updating. After a recognized NVIDIA Direct3D 12 driver failure, automatic graphics selection can retry with Vulkan on the next launch.

## Changes in v0.2.19

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.19)

Windows setup can now start the game when the player data path contains square brackets, such as `Games [PS2]`. Keep the existing data folder and saves. No folder rename is required.

## Changes in v0.2.18

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.18)

Press **F10** in the game window to sign in to RetroAchievements in Casual mode. **Shift+F10** signs out. Use an in-game memory card to continue. Loading a save state disables achievements until restart. The client is optional and requires a recognized disc and an active set. [Setup and limitations](https://github.com/PipeKnight/wrc-rally-evolved/blob/v0.2.18/docs/retroachievements.md).

Low Spec and state restores now finish mipmap shader compilation before the first frame to avoid an in-race stall. Startup can take longer.

## Changes in v0.2.17

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.17)

Windows setup now recognizes overlapping graphics patches on an existing installation. This fixes a repeated setup failure with code 3 at gs-decode-locality. Run setup in the same folder and keep your saves. Shorter temporary paths also allow support files to unpack in deeper folders.

## Changes in v0.2.16

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.16)

Open **F1 → Change keys → Gamepad buttons** to swap any two face buttons, shoulder buttons or stick clicks. The layout is saved across restarts. The quick menu keeps its original controls so you can always undo a swap. Classic and Racing Triggers both support the new layout. Analog pressure now rounds to the nearest byte. Full trigger travel now reaches 255 on the tested SDL controller.

Windows setup now recovers from interrupted extraction of the runtime sources.

## Perspective texture filtering

Use Auto for dynamic scaling or Low Spec for reduced GPU load. For a fixed scale, choose 1× through 4×, **6× Ultra** (--render-scale 6) or **8× Extreme** (--render-scale 8). The last two are session-only in the F1 menu. They reserve 576 MiB and 1024 MiB respectively for scale-dependent buffers, in addition to normal graphics memory. If the device rejects that reservation, the game starts at 1× or keeps the previous scale during play. A successful allocation does not guarantee full speed. Try 4× if the game clock slows down.

Starting at 6× or 8× prepares both high-scale shader sets and a return to 1× when the device supports them. Set `PS2_PREWARM_ULTRA=0` to prepare only the selected scale for a shorter startup. Set `PS2_PREWARM_ULTRA=1` to prepare both high scales when starting at a fixed 1×–4×. Live switches can still pause during graphics memory transfers.

If the graphics driver rejects a built-in shader during validation, the game skips further attempts at that scale until you restart. A failed memory allocation can be retried in the same session.

In builds made from this checkout, try `--road-filter 2` or `--road-filter 4` to sample distant road textures along their projected major axis. Use `--road-filter off` to restore original sampling. These options work independently of internal resolution. They can affect other perspective textures and increase GPU load. The default is two samples.

Use `--mip-filter guest` for the game's own mip settings, `base` for level zero or `blend` to interpolate existing levels. The last option has no effect on a surface with only a base texture.

The Windows picker also offers **Road filter: Quality**. For the same mode on the command line use `--road-filter quality`. This filters across both directions of the texture footprint. See [visual test instructions](docs/road-filter.md) for limitations.

## Changes in v0.2.15

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.15)

Choose **Low Spec (1x, fewer workers)** or **Low Spec (1x, single core)** under Internal resolution. On Windows and Linux you can also use `--render-scale low-spec` or `--render-scale low-spec-single`. Both limit background work and default to a 640 x 480 window unless you choose another size or fullscreen. Game effects and timing stay enabled. Compare with Native 1x on the same course. The Windows disc picker now offers both presets. On a short Monte Carlo test with two logical processors sharing one core, the single-core preset improved average throughput from 38.1 to 42.4 FPS. With two separate cores it was slower (41.8 vs 49.6 FPS).

## Changes in v0.2.14

Choose **Low Spec** in the Windows disc picker or **Internal resolution → Low Spec** in the launcher settings. The command line equivalent is `--render-scale low-spec` on Windows and Linux. It fixes the starting scale at 1x, uses a 640×480 window unless you select another size or fullscreen, runs VU work inline and limits compiler jobs. The game keeps its effects and timing. Switch back to Native PS2 (1x) for comparison. Low Spec targets CPU contention and may be slower on larger systems.

On Windows, setup paths with square brackets now use a separate build cache in `%LOCALAPPDATA%\WrcRecomp\build`. Saves stay in the original data folder. Run setup again if a previous build failed.

[Release files](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v0.2.14)

Download the Windows portable EXE or Easy Setup ZIP, Linux x64 AppImage or tarball, or the new macOS 15+ Apple Silicon DMG. Each package prepares the game from your own PS2 ISO.

Linux packages target x86-64. SteamOS gameplay is unverified. On macOS, install the Xcode command line tools and Homebrew under /opt/homebrew, then run `brew install bash coreutils gnu-sed cmake ninja sdl2 pkgconf python`. The app uses ad hoc signing without Apple notarization. CI checks the mounted app and launcher. A full race and save reload on a Mac still need testing.

## Changes in v0.2.13

Fix a VU1 compiler error in the previous release. Ordinary vector multiplies could emit two results with the same variable name, forcing the runtime to interpret the program. The exact SIMD path now runs only for instructions that request it. Install this build and let setup finish before playing.

## Changes in v0.2.12

The quick menu preserves buffered audio. The keyboard guide now shows the correct PS2 button labels. SDL presentation now overlaps drawing and downloads at high render scales. At 3x and 4x, eligible interlaced frames transfer half as many bytes while preserving every output row.

## Changes in v0.2.11

Windows setup retries a failed tar extraction of portable tools with .NET. A native build failure now saves the first detected error and up to 100 recent lines in logs/last-build-error.txt under your data folder. Remove personal paths before sharing it.

The window title now shows the guest refresh target. Windows launcher reports group measured refresh rates by internal render size. A refresh can repeat an animation frame.

## Checking FPS and internal resolution

In windowed mode, compare fixed 1x and 2x on the same stretch of road.
The title shows the measured guest refresh rate and its 50 or 60 Hz target.
A refresh can repeat a picture. Use the rendered dimensions to check internal
resolution separately from the window size.

After a Windows session, look for a `[report]` line in the launcher output.
For example, `refresh-2x=1024x896/59.9of60Hz/n=12` means a median of 59.9
refreshes per second across 12 samples at that render size. Sampling skips
startup, the F1 menu and scale transitions. For long logs only the beginning
and end are read. Missing samples do not imply a zero frame rate.

## Wide race camera

Choose **Picture format → Wide race camera: more road, nothing stretched** in RecompLauncher or run the EXE with `--wide-camera --fullscreen`. For a window try `--wide-camera --window-size 1680x720`. Run setup again before using `--direct`.

This option expands the horizontal field of view to fit the window up to 32:9. The original vertical framing is preserved. The HUD stays near the center. Render scale and frame timing are independent. The default 4:3 mode and the old `--widescreen` request are still available.

I compared a race camera at 21:9 with the same scene at 4:3 on Windows. Menus, replays, other cameras and other disc editions may differ. Objects near the edges can appear late if the game culls them. Use 4:3 to restore the original framing.

## Window presentation

If the first few frames stall on Windows, try **Window presentation → SDL compatibility** in RecompLauncher or launch with `--presentation sdl`. The GPU still renders the game. SDL handles the final window copy, which can add overhead. Compare the same section at 1× first. Choose **Standard** or `--presentation standard` to return to direct presentation.

Use `--vsync auto` for the default, `--vsync on` to request synchronization or `--vsync off` to request immediate output. The display driver may override the request. This setting preserves the original game speed.

## Other changes in v0.2.10

The runner now writes a snapshot of the memory card in the background after 50 quiet frames. Normal exit waits for pending saves. Existing card files and backups keep their format. Set `PS2_CARD_TIMING=1` to log validation, backup and replacement times.

**Display settings in F1** has full screen, window size, VSync, less input lag and the pictures a second. A change counts at once and is kept in `keys.ini`. "Less input lag" lets no picture wait to be drawn, which can cost speed on a slow PC.

Open **F1 → Reset picture filters** and confirm the reset to restore the default picture look and text filter. The picture look changes immediately. The text filter takes effect on restart. Launch overrides, resolution, fullscreen mode and controller bindings stay in place.

If loud sounds crackle, try **F1 → Mix headroom**. Start with 3 dB and raise it to 6, 9 or 12 dB if needed. Higher values make the whole mix quieter so peaks have more room before clipping. The change takes effect on resume and is saved as `mix_headroom_db` in `keys.ini`. Choose 0 dB for original volume. This setting cannot restore distortion in the original recording or prevent stalls.

## Changes in v0.2.9

**Wheel and pedals** is input only. For motor output choose **Wheel + force feedback (1%, F7 to arm)** and restart. In a stage, center the wheel, release both pedals and press F7 in the focused window. The title now distinguishes blocked arming, driver errors, no recent game effect, zero force and an active force request. See the [wheel guide](docs/wheel.md) before enabling the motor.

The audio player can slow down sooner when a frame blocks sound production. It shortens the search for matching audio samples when the buffer is nearly empty and reduces the extra latency after a stall. This helps with brief interruptions. A long graphics or disk stall can still cause silence.

Automatic Easy Setup on Windows can prepare the Monte Carlo code caches without drawing the hidden run. It still runs the stage, checks the generated libraries and waits for a successful exit before publishing them. An explicit graphics API or a previous Vulkan recovery keeps the rendered setup path. The change only applies to the private setup run. Normal races still render every requested frame.

## Changes in v0.2.8

Auto Scale can switch from 2x to 1x during play. After Easy Setup prepares Monte Carlo for SCES-53247, the runner reuses matching EE code and interprets missing entries to avoid lengthy compilation stops. On Windows, automatic setup can retry on Vulkan after an early NVIDIA driver fault.

## Changes in v0.2.7

Setup checks the cached libraries again after a failed repair, including empty files. A manual graphics backend choice also applies to the preparation run. Windows setup uses RemoteSigned and respects system policy. After a successful Vulkan retry for a Direct3D driver fault, Windows remembers Vulkan for that disc profile. An explicit `PS2_GPU_BACKEND` still takes priority. Motor output remains off by default. Virtual input and command tracing do not verify physical feedback.

This project builds a native runner for the PlayStation 2 game WRC: Rally Evolved from the user's own DVD image. It uses a pinned [ps2-native-recomp snapshot](https://github.com/exoteric33/ps2-native-recomp/tree/157e1781de61c1b338986a8f6350024838c048f1) to translate the boot ELF into C++ and provide the PS2 runtime.

The backend is by exoteric33, Samir Nuri and others, under the MIT licence up to 17 December 2026 ([text](patches/LICENSE)). The patches named `upstream` bring later MIT commits by ripsnort, exoteric33, Stilgear and AsuraSerph to the pinned version. Each names its commits. The `speed` patches are shared with my other PS2 ports; `speed-65` is from my TOCA Race Driver 3 port by way of WRC II Extreme, `speed-66` from my engine ps2nr.

The button layouts of controllers that SDL does not know come from the community's [SDL_GameControllerDB](https://github.com/mdqinc/SDL_GameControllerDB) at commit `70f82c2cf9390c3f0add552eb36b60d360c4f91d`, unchanged, under the [zlib licence](third_party/gamecontrollerdb/LICENSE).

Both tested European revisions finished Monte Carlo SS1 on Windows 11. After a full restart, both profiles retained the distance and points awarded for the finish. See the [verification record](docs/windows-probe.md) for the stage times, high-score coverage and remaining audio work.

## Steering wheel and pedals

Choose **Wheel and pedals** under Controller layout or launch with
`--controller-layout wheel`. Press **F6** in windowed mode and follow the title bar.
On Windows, double-click the EXE to pick a layout without typing commands.
For optional force feedback, first test **USB trace** with the motor off.
The 1% setting requires a separate F7 press. Hardware feedback is still
awaiting physical verification. See the [calibration guide](docs/wheel.md) for separate USB pedals, shared axes and testing.

## Windows release

Download `WrcRecomp-Windows-x64.exe` from [GitHub Releases](https://github.com/PipeKnight/wrc-rally-evolved/releases) and run it from a writable directory. Paste the path to your retail PS2 DVD ISO or select it with Browse, then choose a controller layout. On first setup, the launcher downloads a portable compiler toolchain and builds a runner on your machine. Allow at least 5 GB of free space for the toolchain and caches in addition to the ISO. Initial translation can pause during the first boot or when entering a stage. Subsequent runs reuse cached translations when possible.

`WrcRecompData` next to the executable stores the memory card, keys, quick saves, logs, the build tools and the compiled game. From 1.0.4 on, the start window shows this folder and the free space of the drive; **Change...** picks another one before the setup, or moves an existing installation with everything in it. A newer executable in another folder finds the installation through the small file `WrcRecompData.txt` in `%LOCALAPPDATA%`. `--move` moves the files too, `--where` lists all places, and `--data-dir` names a folder for one start. After a move the compiled game may have to be set up again; the memory card, keys and quick saves are copied and compared before the old folder is deleted. The Easy Setup ZIP contains the same executable and its `recomplauncher.json` profile.

Release packages are built on GitHub Actions without an executable packer. Use the accompanying `SHA256SUMS` to verify the downloads. Direct launch of an already prepared disc starts the native runner without PowerShell. First-time setup still uses PowerShell to provision the pinned toolchain and build the runner locally. RecompLauncher handles package updates when it manages the installation.

```powershell
.\WrcRecomp-Windows-x64.exe --disc 'C:\Discs\WRC Rally Evolved.iso' --window-size 3840x2160 --render-scale 1 --widescreen
.\WrcRecomp-Windows-x64.exe --window-size 3440x1440 --render-scale 4
```

`--window-size` changes the output window. `--render-scale` controls the internal render scale from 1 to 4. The window follows the picture format chosen in the game, 4:3 or 16:9; `--widescreen` shows 16:9 in any case. An ultrawide window adds side bars and retains that picture aspect. Use `--fullscreen` for desktop fullscreen or `--help` to list options.

For 4K output with a lighter graphics load, set **Display mode** to **4K window** and **Internal resolution** to **Native PS2 (1x)** in RecompLauncher. The equivalent standalone arguments are `--window-size 3840x2160 --render-scale 1`. Increasing the internal scale to 4x processes up to 16 times as many pixels in scaled draw targets.

For a smaller output on integrated graphics, choose **640x480 window** and **Native PS2 (1x)**, or launch with `--window-size 640x480 --render-scale 1`. This keeps the native PS2 render scale and reduces the number of pixels presented to the desktop.

When you explicitly select 3x or 4x on Windows, the launcher uses rendering helpers to build tile lists and submit GPU work on separate threads. For troubleshooting, set `PS2_TILE_THREAD=0` or `PS2_GPU_SUBMIT_THREAD=0` to disable the corresponding helper. The Linux backend already enables both by default. If engine audio breaks up during slow sections, compare 1x and 2x at the same output resolution. The log records how much audio was stretched and whether the output queue ran dry.

For the Intel integrated graphics path tested on Windows, use Vulkan, native PS2 rendering and a 640×480 output window. On hybrid systems `PS2_GPU_LOW_POWER=1` requests the integrated adapter. Check the `[gpu]` line in the runner log to see which adapter was selected. The native-scale triangle optimization uses the same depth and blending rules as the general renderer.

```powershell
$env:PS2_GPU_BACKEND = 'vulkan'
$env:PS2_GPU_LOW_POWER = '1'
$env:PS2_TILE_THREAD = '1'
$env:PS2_GPU_SUBMIT_THREAD = '1'
.\WrcRecomp-Windows-x64.exe --render-scale 1 --window-size 640x480
```

## Linux x64

The AppImage and tarball contain the same launcher and profile. Run the AppImage from a writable directory or extract the tarball and run `AppRun`. Both accept the same disc, display and portable data arguments as on Windows.

```bash
chmod +x WrcRecomp-v0.2.6-Linux-x64.AppImage
./WrcRecomp-v0.2.6-Linux-x64.AppImage --disc '/path/to/WRC Rally Evolved.iso'
./AppRun --disc '/path/to/WRC Rally Evolved.iso' --data-dir '/path/to/WrcRecompData'
```

Linux setup uses a network connection to download pinned tools into the data folder. It needs a regular x86-64 environment with Bash, Python 3, curl, unzip and flock. When a compatible host compiler and SDL2 development libraries are configured, Linux can build with those instead. The launcher remembers the last disc after successful setup. `zenity` is optional for the standalone file picker. In a FUSE-free environment, extract the tarball or run the AppImage with `APPIMAGE_EXTRACT_AND_RUN=1`.

For a first performance check on a laptop, start at 1080p output and native PS2 internal resolution (`--window-size 1920x1080 --render-scale 1`). On a Linux laptop configured for NVIDIA PRIME Render Offload, set `__NV_PRIME_RENDER_OFFLOAD=1` and `__VK_LAYER_NV_optimus=NVIDIA_only` in the launch environment to select the NVIDIA Vulkan adapter. The runner log in the data folder's `logs` directory prints the adapter actually selected on its `[gpu]` line. The `[audio]` lines identify the audio backend and report stretching and underruns. To compare the two adapters, run the same stage with and without PRIME offload and check these lines.

## Windows bring-up

Use Windows x64, PowerShell and Git. The script downloads the pinned backend and a portable toolchain into the project's ignored local directory. Extract the ISO from its archive first. The same script inspects the image, builds the native runner and starts it.

```powershell
.\scripts\Run-Windows.ps1 -Disc 'C:\Discs\WRC Rally Evolved.iso' -Mode Inspect
.\scripts\Run-Windows.ps1 -Disc 'C:\Discs\WRC Rally Evolved.iso'
```

Use `-Mode Prepare` to build without opening the game. The disc stays in its original location. By default, saves and settings go under `local/player/`. Set `-DataDirectory` to use another directory.

The runner starts with English as the emulated console language so the initial menus show their labels. Choose the game language on the game's language screen.

## Disc compatibility

The probe reads `SYSTEM.CNF`, checks that the boot executable is a PS2 ELF and checks the `WRC/DATA/DVD.BIN` and `WRC/DATA/DVD.DAT` entries. It recognizes the documented retail IDs `SCES-53247` and `SCES-53680`. It reuses a runner when the ELF matches byte for byte and creates a new cache slot for changed code. The running game always reads the selected image. No disc or executable checksum is needed.

Retail Original and Platinum discs can share `SCES-53247` while having different revision metadata. Identification of an edition and successful native gameplay are separate checks. See the [verification record](docs/windows-probe.md) and [disc list](https://wiki.pcsx2.net/index.php?title=WRC%3A_Rally_Evolved).

Keep disc images, extracted files, generated code, runners, saves, and test captures local.

## Controller layout

In RecompLauncher, choose **Controller layout → Racing triggers**, or launch with `--controller-layout racing-triggers`. The right trigger sends pressure to PS2 Cross and the left trigger sends pressure to PS2 Square. From version 1.0.4 the whole travel of the triggers counts: the game itself has full throttle at less than a third of the pressure and full braking at less than half. The original face buttons still work at full pressure. The game must use Cross and Square for acceleration and braking to use this preset. The classic layout maps the physical triggers to PS2 L2 and R2. With the racing layout, the keyboard can still send L2 and R2. This preset uses analog triggers on SDL-compatible controllers.

## Checking the render size

After rebuilding the Windows runner from this source, check the window title during gameplay. The GPU path shows the active multiplier and the size of the image it generates before fitting it to the window. For example, `2x 1024x896` means the game supplied a 512 by 448 picture. The title samples the renderer about once a second. A brief transition can occur between samples.

The window dimensions, the picture aspect ratio and the internal render scale are independent. Changing the output size alone cannot widen the camera view. When reporting a display issue, include the title reading, the scene and whether you used Auto. Remove personal paths before sharing logs.

## Auto Scale

Choose Auto under Internal resolution or pass `--render-scale auto` to the Windows executable or Linux AppImage. The game starts at 2x. When two consecutive one-second windows exceed the frame budget by more than 3% at the median, the renderer requests 1x once for the rest of that session. A gap above 100 ms resets the measurement. The next launch starts at 2x again. Manual scales 1 to 4 remain available. On Intel Vulkan the native program set includes the specialized raster and texture decode paths.

Auto Scale changes rendering cost. Initial EE translation and VU compilation still require Easy Setup. A saved state alone does not include that cache.

## EE compilation during play

Run Easy Setup after updating the runner. For SCES-53247 the launcher checks the Monte Carlo preparation marker for the detected disc version. Once the runner loads native EE modules, it reuses matching code and interprets uncached entries instead of waiting for another library build. The diagnostic log reports `using prepared EE code` and lists the first 16 fallback entries. VU compilation is independent. Prepared headless checks allow up to 90 seconds to finish the last VU compiler batch and report an error if it fails or times out. Windowed play keeps its existing exit behavior. On Windows, the headless runner flushes the card and log before leaving the process. Easy Setup waits for a successful exit before publishing the cache. If closing takes time, include the final compiler batch duration and the time until the setup process exits in your report.

If preparation failed or no EE modules loaded, the original compilation path remains available. To compare behavior for a bug report, set `PS2_EE_INTERACTIVE=0` for one run and include the runner log. This can cause long pauses.

## Low Spec settings

See [Low Spec and single-core settings](docs/low-spec.md) for the two optional CPU profiles and a comparison procedure.

## Gamepad button swaps

The driving hints in the next build assume the original WRC layout. Cross applies throttle, Square brakes or reverses and the left stick steers. The hints follow swapped PS2 buttons. They cannot detect changes you make inside the game's controller menu. Saved bindings still use the PS2 button names.

Open **F1 → Change keys → Gamepad buttons**. On a controller, hold Select (Back) and press Start to open the quick menu. Use the D-pad to highlight a physical button, press the bottom face button to select it, then do the same for the second button. The two PS2 actions trade places. For example, swapping Bottom and Right moves Cross to the right face button and Circle to the bottom one.

The right face button or Esc cancels an unfinished swap. **Restore gamepad buttons** asks for confirmation. The quick menu always uses the original controls, even if you swap Cross and Circle. The game's own menus use your swapped buttons.

The four face buttons, both shoulders and both stick clicks share one layout across both ports. The game stores the layout as `pad_buttons` in `keys.ini`. Keyboard bindings, wheel calibration, analog triggers, Start, Select, D-pad and stick axes stay independent. The classic and racing trigger presets still work. With racing triggers, pressing the newly assigned Cross or Square overrides the corresponding partial trigger until you release the digital button.

### Windows setup recovery

Setup checks the pinned backend archive before unpacking it in a temporary directory. If Windows tar fails, setup retries with .NET. A previously interrupted backend missing required files is moved aside as `incomplete-*` in the same setup folder once the replacement is ready. This recovery leaves your game image and saves in place.

The folder of the patched sources is named after the archive and all patches, `backend-` on Windows, `linux-backend-` and `mac-backend-` with twelve digits. Setup removes other folders with such a name once the new build is ready. Under a link it touches nothing.

[RetroAchievements sign-in and race startup](docs/retroachievements.md)
