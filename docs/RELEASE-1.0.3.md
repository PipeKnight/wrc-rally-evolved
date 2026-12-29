This version prepares other editions of the disc and no longer opens a second game without a memory card.

- **Faster start with the older FXC shader compiler.** On Windows, when Direct3D 12 uses FXC, startup now skips shaders for unused resolutions. Switching to another scale manually for the first time may take longer. Auto still prepares its fallback to 1×. DXC, Vulkan and Metal keep their existing behavior.
- **Setup with an EXE from the browser.** Windows marks files that a browser saved. With such an EXE the setup stopped at the build tools with a message about a "network location". This affected 0.2.28 to 1.0.2. It works now; you do not need to unblock the file.
- **Other editions of the disc.** The setup now looks for the vector programs in every edition. Before, only `SCES-53247` was prepared; others, such as the French `SCES-53680`, compiled theirs while you drove. The setup takes several minutes longer for them. I do not have such a disc myself: the search was tried with `SCES-53247` treated as unknown.
- **No second game without a memory card.** While the game runs, another start ends with "The game is already running". Before, it opened a second game that could not save.
- **More patience in the setup.** A virus scanner that looks at the new build tools for a moment no longer ends it. The unseen drive no longer gives up because the computer slept or was slow. After five seconds of silence every step of the compiler is named.
- **Windows: nothing goes on unseen.** When only the program itself is ended, for example in the Task Manager, the setup or the game behind it now ends too. A save that the game is writing at that moment can be lost.

### Start here

You need your own PlayStation 2 disc image as an ISO file, of the European edition `SCES-53247`. The program also recognizes the French edition `SCES-53680`, but I have not tried it.

Setup builds the game on your computer. On my test machine, busy with other work, that took 13 to 20 minutes; a slower PC needs longer.

- **Windows x64:** [download the portable EXE](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.3/WrcRecomp-Windows-x64.exe), run it and choose the disc image. The [Easy Setup ZIP](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.3/WrcRecomp-v1.0.3-Windows-x64.zip) is for RecompLauncher.
- **Linux x64:** [AppImage](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.3/WrcRecomp-v1.0.3-Linux-x64.AppImage) or [tar.gz](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.3/WrcRecomp-v1.0.3-Linux-x64.tar.gz).
- **Apple Silicon:** [DMG](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.3/WrcRecomp-v1.0.3-macOS-arm64.dmg), or the [ZIP](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.3/WrcRecomp-v1.0.3-macOS-arm64.zip) for RecompLauncher. Install the Xcode command line tools and Homebrew under `/opt/homebrew`, then run `brew install bash coreutils gnu-sed cmake ninja sdl2 pkgconf python`. The app is signed ad hoc, without Apple's notarization.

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
- Not tried: the game on a real Windows PC with this version, a Mac, a Steam Deck, AMD and Intel graphics cards.
- The other limits are those of [1.0.1](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v1.0.1).

If something is wrong, please [open an issue](https://github.com/PipeKnight/wrc-rally-evolved/issues) with your system, your graphics card and the log. Please do not post disc data.

I use AI coding tools to help implement and test the port.

[Setup and controls](https://github.com/PipeKnight/wrc-rally-evolved/blob/v1.0.3/README.md) · [What was tested](https://github.com/PipeKnight/wrc-rally-evolved/blob/v1.0.3/docs/STATUS.md) · [Checksums](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.3/SHA256SUMS)
