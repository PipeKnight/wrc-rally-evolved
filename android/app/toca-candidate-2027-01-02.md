# TOCA 1.2.0 on Android: the candidates of 2 January 2027

Not published. Both games from the branch `ci/android-arm64` (TOCA 2 `4ff8694`, TOCA 3 `8115a81`) and the shared sources `b6f1e6d`. New since 1.1.0: more disc editions and the touch controls
with a round stick, and brake and accelerator on opposite sides with tilt steering.

| | TOCA 2 | TOCA 3 |
|---|---|---|
| Discs | `SLES-52638`, `SLUS-21039` | `SLUS-21182`, `SLES-53087` |
| APK | 98.0 MB | 72.4 MB |
| `libdriver.so`, SHA-256 | `e882e76c…` | `ca04e497…` |

## Checked without a phone

- The renderer that the build prepares differs in one line from the one played on the phone on 28 December 2026: after a left-out picture the older one is no longer mixed into the new one. The code that
  leaves out pictures and the touch controls changed as well. The translated game code and vector programs are the same files.
- The hosted builds of both games passed, with the start on Android 11.
- **The loading screen keeps its background.** The game draws it once and then only turns the wheel in it. With every second picture left out, which is the default of TOCA 3, that one picture could be among those left out:
  the wheel then turned over the menu before it and the text was missing. Now a picture is left out only after eight pictures in a row with at least 2000 draws (`frame_drop::busy`).

| On Linux, software Vulkan driver | Most draws in a picture, menus and loading | Race |
|---|---|---|
| TOCA 3, `SLES-53087` | 288 | 12,848 to 16,618 |
| TOCA 2, `SLES-52638` | 81 | 12,166 |

| Every second picture left out against every picture drawn, TOCA 3 | Identical | Left out |
|---|---|---|
| Boot to the main menu, a picture every 74 fields | 29 of 29 | 0 |
| The same way, every 7 fields | 284 of 284 | 0 |
| A race, every 21 fields | 8 of 8 | 155 of 318 |

Guest cycles and memory are equal in all of them. The rule of 1.1.0 showed no wrong picture on the same way (142 of 142 identical), but nothing in it prevents the fault.

**Not closed:** the first light picture right after a race can still be left out, because the choice falls before the game draws it.

## Still to do on the phone

20 minutes of a race with the clock, in both games. Races with all four discs, the touch controls, the update from 1.1.0 and the comparison with it are done: see [the notes of 2 January](phone-2027-01-02.md).
