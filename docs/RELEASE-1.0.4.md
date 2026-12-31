**Draft. Version 1.0.4 is not finished, and nothing of it is released.**

- **Windows: choose where the game goes.** The start window shows the folder for the game's files and the free space of the drive. **Change...** picks another folder before the setup. Without a change everything goes beside the program, as before.
- **Move an existing installation.** The same button moves it, or start the program with `--move`. Memory card, keys, quick saves and logs are copied and compared first; only then the old folder is deleted. While the game or its setup runs, nothing is moved. `--where` lists where everything is.
- **A newer program finds your files.** An EXE of a later version in another folder uses the installation that you have, with its memory card.
- **Less left behind after the setup.** Files and tools that only the build needed are deleted, together about 750 MB on Windows. An update downloads those tools again, about 286 MB. On Windows the setup also kept a second name for your disc image, so if you deleted the image, its space stayed in use. That name goes too.
- **No more dark shapes flickering on the road.** Parts of the road went dark for a single picture, for example in Monte Carlo. Thanks to the player who reported it ([issue 8](https://github.com/PipeKnight/wrc-rally-evolved/issues/8)).
- **A failed setup says why.** On Windows the last lines now name the reason and, if Windows or a virus scanner stopped a program, which one. The same is in `logs\setup-error.log`, which RecompLauncher sends with a report.
- **The whole travel of triggers and pedals counts.** With **Racing triggers** or a wheel, a light press was already full throttle, and the rest did nothing. Now the travel is spread over the pressures that the car answers to. I tested this with virtual controllers, not yet with a real one.

### Start here

You need your own PlayStation 2 disc image as an ISO file, of the European edition `SCES-53247`. The program also recognizes the French edition `SCES-53680`, but I have not tried it.

Setup builds the game on your computer. On my test machine, busy with other work, that took 13 to 20 minutes; a slower PC needs longer.

- **Windows x64:** [download the portable EXE](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.4/WrcRecomp-Windows-x64.exe), run it and choose the disc image. The [Easy Setup ZIP](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.4/WrcRecomp-v1.0.4-Windows-x64.zip) is for RecompLauncher.
- **Linux x64:** [AppImage](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.4/WrcRecomp-v1.0.4-Linux-x64.AppImage) or [tar.gz](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.4/WrcRecomp-v1.0.4-Linux-x64.tar.gz).
- **Apple Silicon:** [DMG](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.4/WrcRecomp-v1.0.4-macOS-arm64.dmg), or the [ZIP](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.4/WrcRecomp-v1.0.4-macOS-arm64.zip) for RecompLauncher. Install the Xcode command line tools and Homebrew under `/opt/homebrew`, then run `brew install bash coreutils gnu-sed cmake ninja sdl2 pkgconf python`. The app is signed ad hoc, without Apple's notarization.

**Coming from an older version:** the setup builds the game once more, so keep the disc image at hand. Your memory card, keys and settings stay.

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
- Not tried: moving a finished game to another folder on Windows and starting it there. It should start at once, but it may ask for a new setup, so keep the disc image at hand. Your memory card, keys and quick saves move in any case. If you try it, please tell me how it went.
- Not tried: the game on a real Windows PC with this version, a Mac, a Steam Deck, AMD and Intel graphics cards.
- The other limits are those of [1.0.1](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v1.0.1).

If something is wrong, please [open an issue](https://github.com/PipeKnight/wrc-rally-evolved/issues) with your system, your graphics card and the log. Please do not post disc data.

I use AI coding tools to help implement and test the port.

[Setup and controls](https://github.com/PipeKnight/wrc-rally-evolved/blob/v1.0.4/README.md) · [What was tested](https://github.com/PipeKnight/wrc-rally-evolved/blob/v1.0.4/docs/STATUS.md) · [Checksums](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.4/SHA256SUMS)
