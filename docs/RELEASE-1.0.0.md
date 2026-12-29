**Happy New Year!** 🎄

This is version 1.0.0 of my independent port of WRC: Rally Evolved, one of the New Year releases of all my racing ports. Thank you to everyone who played, sent logs and told me what was broken. Many of the fixes in these games started with your reports.

1.0.0 doesn't mean finished. It's a new starting point, and I'll keep improving the games in the new year. Have a great 2027, and drive carefully, at least outside the game!

### What you asked for

- **A faster opening.** The game shows company logos for about 20 seconds and takes no button there. Switch on **F1 → Fast opening**, and from the next start they run by in a few seconds: 3.3 to 4.7 on my test machine. RecompLauncher has the same setting. Nothing is cut out, and your saves are the same. It is off unless you choose it.
- **A keyboard made for driving.** The arrow keys or W A S D now drive in a race and move through the menus. The brake is no longer on the mouse. If you have changed any keys, yours stay; otherwise the new ones replace the old ones at the next start. The table is below.
- **The wide race camera says what it does, and works with 16:9 chosen in the game.** It shows more of the road at the sides, and the speedometer and the other displays keep their shape. The game's own 16:9 stretches them. On screens such as 21:9 and 16:10 the camera switched itself off when 16:9 was chosen in the game, and the picture was squeezed into 4:3. In RecompLauncher it is under **Picture format**, in the Windows program in the start window. "Request 16:9" is now called "16:9, stretched". What you had chosen stays.
- **How to leave the game.** For five seconds at the start it says **F1: menu and quit**.

### Also new

- **The first start after setup no longer waits behind a black window.** Setup now lets the graphics driver prepare the game's shaders. On Linux with an NVIDIA card the first picture came after about 2 seconds instead of 17 or more. Setup takes about 20 seconds longer for this.
- **No usable graphics card:** the game needs Direct3D 12 or Vulkan, on a Mac Metal. Without them it could crash at the start on Windows. Now it starts, says so, and lets the processor draw the picture, which is usually too slow to play. Intel graphics of the 4th Core generation (2013) and older are such a case on Windows.
- **Controllers that the game does not know by their model** now work. Many get their layout from a list that players keep together. One that is not on it joins when you press a button. If its buttons are in the wrong places, swap them under **F1 → Change keys → Gamepad buttons**.
- **A controller that comes back** after an empty battery or a loose cable belongs to the same player as before, also with several controllers of one model.
- **Edge smoothing on Windows:** "2x + edge smoothing" and "3x + edge smoothing" in the start window had no effect. They do now.
- **Full screen on Linux** also fills the screen without a window manager.
- **Updates** no longer pile up on the disk, and one that fails leaves the old files in place.
- **For your reports:** when the game is too slow, the log now says how busy the processor was and how long the game waited for the graphics card.

### Start here

You need your own PlayStation 2 disc image as an ISO file, of the European edition `SCES-53247`. The program also recognizes the French edition `SCES-53680`, but I have not tried it.

Setup builds the game on your computer. On my test machine, busy with other work, that took 13 to 20 minutes; a slower PC needs longer.

- **Windows x64:** [download the portable EXE](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.0/WrcRecomp-Windows-x64.exe), run it and choose the disc image. The [Easy Setup ZIP](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.0/WrcRecomp-v1.0.0-Windows-x64.zip) is for RecompLauncher.
- **Linux x64:** [AppImage](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.0/WrcRecomp-v1.0.0-Linux-x64.AppImage) or [tar.gz](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.0/WrcRecomp-v1.0.0-Linux-x64.tar.gz).
- **Apple Silicon:** [DMG](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.0/WrcRecomp-v1.0.0-macOS-arm64.dmg). Install the Xcode command line tools and Homebrew under `/opt/homebrew`, then run `brew install bash coreutils gnu-sed cmake ninja sdl2 pkgconf python`. The app is signed ad hoc, without Apple's notarization.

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

I tested with programs that press the buttons and compare pictures, on Linux.

- The fast opening: a profile created with it and without it gave the same memory card, byte for byte.
- The wide camera in Spain SS1 at 16:9, 16:10 and 21:9, with 4:3 and with 16:9 chosen in the game.
- The throttle on the right stick, pause and the menus with the buttons that the new keys press.
- Starts with an NVIDIA card, without any graphics driver and with one that only imitates a card.
- Controllers: virtual ones, with every 8BitDo entry of the list.

### Known limits

- **Anisotropic filtering, "Quality":** the first start with it can show a black window for up to a minute while the graphics driver prepares it. Later starts are quick.
- **Nobody has driven with the new keys by hand yet.** Please tell me how they feel. F1, Change keys changes them.
- Not tried: the game on a real Windows PC with this version, a Mac, a Steam Deck, AMD and Intel graphics cards, real controllers and wheels.
- With the wide camera the displays stay near the middle of a wide screen. Things at the far edges can appear late.
- The buttons in the game's own texts are still those of the PlayStation controller.
- After an update of the graphics driver, the first start can show a black window for longer once.

If something is wrong, please [open an issue](https://github.com/PipeKnight/wrc-rally-evolved/issues) with your system, your graphics card and the log. Please do not post disc data.

I use AI coding tools to help implement and test the port.

[Setup and controls](https://github.com/PipeKnight/wrc-rally-evolved/blob/v1.0.0/README.md) · [What was tested](https://github.com/PipeKnight/wrc-rally-evolved/blob/v1.0.0/docs/STATUS.md) · [Checksums](https://github.com/PipeKnight/wrc-rally-evolved/releases/download/v1.0.0/SHA256SUMS)
