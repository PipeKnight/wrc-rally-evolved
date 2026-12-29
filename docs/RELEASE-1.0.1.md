This version fixes the long black window at the start on Windows. Thank you to everyone who reported it!

- **The first picture comes sooner.** 1.0.0 prepared the graphics for all four resolutions before it showed anything, and on Windows a part of that came back at every start. On a slow computer that could take minutes. Now the game waits only for the resolution you chose and prepares the others in the background.
- **No silent black window.** If preparing the graphics card takes a moment, the window says so and keeps answering.
- **Setup says when a part is missing.** The game uses a shader compiler from Microsoft that setup downloads. If that failed, the game fell back to an old compiler that can need minutes at every start, and nothing told you. Now it uses Vulkan then. Setup tries the download again and says if the part is missing, and a start from RecompLauncher tries once more in the background.
- **Mac with RecompLauncher:** there is now a ZIP for the launcher, and your memory cards stay in the launcher's own folder for the game, where it can back them up.

I wrote about 1.0.0 that the first start no longer waits behind a black window. I had measured that on Linux only, and on Windows it was not enough. Sorry about that!

### Start here

You need your own PlayStation 2 disc image as an ISO file, of the European edition `SCES-53247`. The program also recognizes the French edition `SCES-53680`, but I have not tried it.

Setup builds the game on your computer. On my test machine, busy with other work, that took 13 to 20 minutes; a slower PC needs longer.

- **Windows x64:** [download the portable EXE](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.1/WrcRecomp-Windows-x64.exe), run it and choose the disc image. The [Easy Setup ZIP](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.1/WrcRecomp-v1.0.1-Windows-x64.zip) is for RecompLauncher.
- **Linux x64:** [AppImage](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.1/WrcRecomp-v1.0.1-Linux-x64.AppImage) or [tar.gz](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.1/WrcRecomp-v1.0.1-Linux-x64.tar.gz).
- **Apple Silicon:** [DMG](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.1/WrcRecomp-v1.0.1-macOS-arm64.dmg), or the [ZIP](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.1/WrcRecomp-v1.0.1-macOS-arm64.zip) for RecompLauncher. Install the Xcode command line tools and Homebrew under `/opt/homebrew`, then run `brew install bash coreutils gnu-sed cmake ninja sdl2 pkgconf python`. The app is signed ad hoc, without Apple's notarization.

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

- **Linux, NVIDIA card, nothing stored by the graphics driver yet:** the first picture came after about 9 seconds instead of 33, with the message on the screen until then. The computer was busy with other work. With everything stored it takes about 2 seconds, as before.
- **Another resolution chosen in the F1 menu,** once with the background work finished and once in the middle of it: the picture is the same as in 1.0.0.
- **The old Windows compiler:** I reproduced the wait of minutes in a Windows environment on Linux. After almost 5 minutes not even one of the four resolutions was ready. That is why the game now uses Vulkan if Microsoft's newer compiler is missing.
- **Real Direct3D 12:** on a Windows machine at GitHub without a graphics card, the start of the graphics part works with Microsoft's newer compiler and without it. This test does not run the game itself.
- **The setup:** a failed download, a second try and a failed preparation, with made-up files.

### Known limits

- If Microsoft's newer compiler is missing and the graphics card has no Vulkan either, only the old compiler is left. Then the window shows the note for about half a minute before the first picture, longer on a slow PC. Setup tells you when that part is missing; please run it again with an internet connection.
- Not tried: the game on a real Windows PC with this version, a Mac, a Steam Deck, AMD and Intel graphics cards.
- **Anisotropic filtering, "Quality", and 6× or 8×:** the first start with them takes longer, because setup prepares only the default. The window says so.
- The other limits are those of [1.0.0](https://github.com/PipeKnight/wrc-rally-evolved/releases/tag/v1.0.0).

If something is wrong, please [open an issue](https://github.com/PipeKnight/wrc-rally-evolved/issues) with your system, your graphics card and the log. Please do not post disc data.

I use AI coding tools to help implement and test the port.

[Setup and controls](https://github.com/PipeKnight/wrc-rally-evolved/blob/v1.0.1/README.md) · [What was tested](https://github.com/PipeKnight/wrc-rally-evolved/blob/v1.0.1/docs/STATUS.md) · [Checksums](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.1/SHA256SUMS)
