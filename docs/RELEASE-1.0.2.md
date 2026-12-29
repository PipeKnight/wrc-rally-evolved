This version repairs a setup that could get stuck for good.

- **A closed setup works again.** If setup was closed at the wrong moment, while it unpacked the graphics library, half a file stayed behind, and every later start of the setup failed. Now each download is put in place only when it is complete. **If you are stuck there, just start this version.** You do not have to delete anything.
- **The progress moves.** Setup now shows each download and each step of the compiler. Before, the bar could stand still for minutes, and it was hard to tell whether anything still happened.
- **Easier on small computers.** Setup compiles with as many jobs as your processor has threads and your memory can hold, at most eight. Before, it always took eight.
- **Starts from RecompLauncher.** On some Windows PCs the game didn't start from RecompLauncher ("The request is not supported"). It does now.
- **Starts without sound.** If your computer has no working sound driver, the game now starts without sound and keeps its normal speed. Before, it closed at once.
- **Linux with an NVIDIA card:** when uploads to the card become extremely slow, the game now sends the textures another way too. 1.0.1 did that only for the large uploads.

The game itself is the same as in 1.0.1.

### Start here

You need your own PlayStation 2 disc image as an ISO file, of the European edition `SCES-53247`. The program also recognizes the French edition `SCES-53680`, but I have not tried it.

Setup builds the game on your computer. On my test machine, busy with other work, that took 13 to 20 minutes; a slower PC needs longer.

- **Windows x64:** [download the portable EXE](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.2/WrcRecomp-Windows-x64.exe), run it and choose the disc image. The [Easy Setup ZIP](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.2/WrcRecomp-v1.0.2-Windows-x64.zip) is for RecompLauncher.
- **Linux x64:** [AppImage](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.2/WrcRecomp-v1.0.2-Linux-x64.AppImage) or [tar.gz](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.2/WrcRecomp-v1.0.2-Linux-x64.tar.gz).
- **Apple Silicon:** [DMG](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.2/WrcRecomp-v1.0.2-macOS-arm64.dmg), or the [ZIP](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.2/WrcRecomp-v1.0.2-macOS-arm64.zip) for RecompLauncher. Install the Xcode command line tools and Homebrew under `/opt/homebrew`, then run `brew install bash coreutils gnu-sed cmake ninja sdl2 pkgconf python`. The app is signed ad hoc, without Apple's notarization.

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

### What I tested

I tested with programs that press the buttons. **I have not played this version by hand.**

- **The closed setup, on Linux with the real disc:** I ended setup in the middle of unpacking, with 1.0.1 and with this version. 1.0.1 stayed stuck, this version went on. An update over a stuck 1.0.1 works as well.
- **The closed setup, on Windows:** on a Windows machine at GitHub I ended the download and unpacking of the libraries at eight different moments. Each time the next start put it right. That was without a disc; the whole setup and the game did not run there.
- **The start from RecompLauncher on Windows:** a small program stood in for the game. Without the correction it failed with "The request is not supported", with it the program ran. I have not tried the whole way from RecompLauncher into the game.
- **No sound driver, on Linux:** the game starts and drives without sound, at normal speed and with the same picture.
- **A whole setup** from an empty folder on Linux, with the real disc.
- Three minutes on a stage in Spain look and sound the same as in 1.0.1. My test program is a poor driver: the car drove for about 20 seconds and then stood against the rocks.
- A changed option is saved to the memory card and loads again after a restart.
- An update from 1.0.1 keeps the memory card, changed keys and a quick save.
- Every setting in RecompLauncher's list starts, on Linux with an NVIDIA card.

### Known limits

- On a slow computer one large step of the setup can still take a few minutes, and the progress stands still for that time.
- Not tried: the game on a real Windows PC with this version, a Mac, a Steam Deck, AMD and Intel graphics cards.
- The other limits are those of [1.0.1](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v1.0.1).

If something is wrong, please [open an issue](https://github.com/PipeKnight/wrc-rally-evolved/issues) with your system, your graphics card and the log. Please do not post disc data.

I use AI coding tools to help implement and test the port.

[Setup and controls](https://github.com/PipeKnight/wrc-rally-evolved/blob/v1.0.2/README.md) · [What was tested](https://github.com/PipeKnight/wrc-rally-evolved/blob/v1.0.2/docs/STATUS.md) · [Checksums](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.2/SHA256SUMS)
