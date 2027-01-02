- **Windows: the setup ends well on every PC.** On a PC with the setting for PowerShell scripts that Windows comes with, the setup stopped with "VectorPrograms.ps1 cannot be loaded because running scripts is disabled on this system", and a second try stopped there too. A game started in spite of that ran without its prepared vector programs and compiled them during the races, which stutters. From the code, all versions since 0.2.27 have this fault, and I noticed it only now. If you changed that Windows setting because of it, you can set it back. I am sorry for the trouble.
- **Windows: a possible freeze at 3x and higher.** With **Internal resolution** set to 3x or more, the game could stop for good: the picture stands still and the window no longer answers. I know of nobody who met it, and I could only bring it about with a test made for it. It was possible in 1.0.4, and with this version the same test runs through. If your game ever froze like that, please tell me whether it still does.
- **The reflection on the car on wet roads is steady.** It went out for single pictures, and sometimes it covered the whole car.
- **F1 has a page "Display settings".** Full screen, window size, VSync, less input lag and the pictures a second in a corner, all while you play. What you set in RecompLauncher or the start window still wins, and its line is then locked.
- **"Auto" resolution no longer drops to 1x at the start.** While the game still prepared parts of itself, Auto took the slow pictures for a slow graphics card and stayed at 1x.
- **No start repeats a preparation that did not finish.** The EXE and the AppImage tried it again before every start, for many minutes. Now the game simply starts.
- **A window in the background lets go of the controller.** If you held the throttle and switched to another window, the car drove on.
- **Windows: a quicker start on some PCs.** With many PowerShell modules installed, Windows could look through all of them before the game started, for several seconds or longer.
- **A setup that was closed at the wrong moment catches up.** If it was closed while it built the game for the second time, at 60 to 74 %, the game stayed without its prepared vector programs and compiled them during the races, which stutters. It was so in all versions since 0.2.27. This update also repairs such an installation.
- **Slow computers get more time for the setup.** One step was ended after an hour, even if it was still working.
- **Mac: the setup's last two steps work with Apple's own Python.** They should have ended with an error there. I found it in the code and have no Mac to try it on.

### Start here

You need your own PlayStation 2 disc image as an ISO file, of the European edition `SCES-53247`. The program also recognizes the French edition `SCES-53680`, but I have not tried it.

Setup builds the game on your computer. On my test machine, busy with other work, that took 13 to 20 minutes; a slower PC needs longer.

- **Windows x64:** [download the portable EXE](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.5/WrcRecomp-Windows-x64.exe), run it and choose the disc image. The [Easy Setup ZIP](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.5/WrcRecomp-v1.0.5-Windows-x64.zip) is for RecompLauncher.
- **Linux x64:** [AppImage](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.5/WrcRecomp-v1.0.5-Linux-x64.AppImage) or [tar.gz](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.5/WrcRecomp-v1.0.5-Linux-x64.tar.gz).
- **Apple Silicon:** [DMG](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.5/WrcRecomp-v1.0.5-macOS-arm64.dmg), or the [ZIP](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.5/WrcRecomp-v1.0.5-macOS-arm64.zip) for RecompLauncher. Install the Xcode command line tools and Homebrew under `/opt/homebrew`, then run `brew install bash coreutils gnu-sed cmake ninja sdl2 pkgconf python`. The app is signed ad hoc, without Apple's notarization.

**Coming from an older version:** the setup builds the game once more, so keep the disc image at hand. Your memory card, keys and settings stay. On Windows it also fetches the build tools again, about 286 MB.

### Driving

| | Keyboard | Controller |
| --- | --- | --- |
| Throttle, brake | Up and Down, or W and S | Cross and Square, or the right stick |
| Steer | Left and Right, or A and D | Left stick or D-pad |
| Handbrake | Space | Circle or R2 |
| Gear down, gear up | Q, E | L1, R1 |
| Change view | C | Triangle |
| Look back | B | L2 |
| Back to the road | R or Tab | Select |
| Pause | Esc | Start |
| Menu of this program: picture, keys, quit | F1 | Hold Select, then press Start |

In the menus, Enter chooses and Esc goes back. This is the standard layout of the game's own controller menu.

### Known limits

- On a slow computer one large step of the setup can still take a few minutes, and the progress stands still for that time.
- Tried on one Windows 11 PC with an NVIDIA RTX 4070: the whole setup from an empty folder, twice (6 and 19 minutes), the first half minute of Monte Carlo at 1x, 3x and 4x at a steady 50 pictures a second, quick save and memory card, and three minutes of changing the window without a freeze. Not tried there: the update from an older version, and whole stages.
- Not tried: a Mac, a Steam Deck, AMD and Intel graphics cards, and a controller in a window that goes into the background.
- The other limits are those of [1.0.4](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v1.0.4).

If something is wrong, please [open an issue](https://github.com/PipeKnight/wrc-rally-evolved/issues) with your system, your graphics card and the log. Please do not post disc data.

I use AI coding tools to help implement and test the port.

[Setup and controls](https://github.com/PipeKnight/wrc-rally-evolved/blob/v1.0.5/README.md) · [What was tested](https://github.com/PipeKnight/wrc-rally-evolved/blob/v1.0.5/docs/STATUS.md) · [Checksums](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.5/SHA256SUMS)
