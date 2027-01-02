# TOCA 1.2.0 on Android: the candidates of 2 January 2027

Not published. Both games from the branch `ci/android-arm64` (TOCA 2 `1d5e6b3`, TOCA 3 `f5879e0`) and the shared sources `94e55ff`. New since 1.1.0: more disc editions and the touch controls
with a round stick, and brake and accelerator on opposite sides with tilt steering.

| | TOCA 2 | TOCA 3 |
|---|---|---|
| Discs | `SLES-52638`, `SLUS-21039` | `SLUS-21182`, `SLES-53087` |
| APK | 98.0 MB | 72.4 MB |
| `libdriver.so`, SHA-256 | `211562dd…` | `2c133cb5…` |

## Checked without a phone

- The renderer that the build prepares differs in one line from the one played on the phone on 28 December 2026: after a left-out picture the older one is no longer mixed into the new one. The code that
  leaves out pictures and the touch controls changed as well. The translated game code and vector programs are the same files.
- The hosted builds of both games passed, with the start on Android 11.
- TOCA 3, European disc, on Linux with the software Vulkan driver, every second picture left out against every picture drawn: 7 of 7 pictures of a race identical, 16 of 17 of the menus identical, guest cycles and
  memory of the race equal. TOCA 2 was not drawn.

**The one picture that differs is a loading screen.** The game draws its background once and then only turns the wheel in it. If that one picture is among those left out, the wheel turns over the menu before it, and the
loading text is missing until the next screen. Only with *Half the pictures*, which TOCA 3 has on by default. Whether 1.1.0 does the same was not compared; before the newer code such a screen could stand still altogether.

## Still to do on the phone

Races with all four discs, the touch controls, the update from 1.1.0, 1.1.0 and 1.2.0 in turns, 20 minutes with the clock.
