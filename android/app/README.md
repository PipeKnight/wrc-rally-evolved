# The shared Android app

One app for every PS2 game of these projects: start screen, disc choice, controls, saves, sound, report and the fast renderer. A game adds a small folder
in [`games`](../games). TOCA 2, TOCA 3 and WRC: Rally Evolved still have their own copies; this one started as a copy of TOCA's (`toca-race-driver-3`,
`5a1addb`), and they move here once their current versions are accepted.

| Game | Folder | State |
|---|---|---|
| Tokyo Xtreme Racer Zero | [`games/txrz`](../games/txrz) | on the phone, 28 December 2026: 20 minutes on the motorway at 100.0 %, no sound gap, 36 of 69,238 pictures left out. 29 December: all touch buttons pressed and a save kept after a restart, see [the notes](phone-2026-12-29.md) |
| Wangan Midnight | [`games/wangan`](../games/wangan) | on the phone, 28 December 2026: 12 minutes of races at 100.0 %, no sound gap, 58 of 42,439 pictures left out. 29 December: all touch buttons pressed and a save kept after a restart, see [the notes](phone-2026-12-29.md) |
| Rumble Racing | [`games/rumble`](../games/rumble) | on the phone, 29 December 2026: five minutes of a race with eight cars, driven by the autopilot, at 99.8 to 100.3 %, 7 short sound gaps in it, 45 % of the pictures of the whole run left out, which is too many for a release. All touch buttons pressed and a save kept after a restart, see [the notes](phone-2026-12-29.md). Not tried: a race to its end, the two item buttons with an item |
| Initial D: Special Stage | [`games/initiald`](../games/initiald) | on the phone, 31 December 2026: the first story race at 60 fields a second, see [the notes](phone-2026-12-31.md). Later: the same race won and saved on 2 January 2027, see [the notes of 2 January](phone-2027-01-02.md) |
| Tokyo Xtreme Racer Drift 2 | [`games/txrd2`](../games/txrd2) | on the phone, 31 December 2026: one course by day at 60 fields a second, under 1 % of the pictures left out, see [the notes](phone-2026-12-31.md) |
| Tokyo Xtreme Racer Drift | [`games/txrd`](../games/txrd) | on the phone, 31 December 2026: the first race at 60 fields a second, under 1 % of its pictures left out, see [the notes](phone-2026-12-31.md). Later: a Category Challenge finished and its replay saved on 2 January 2027, see [the notes of 2 January](phone-2027-01-02.md) |
| Racing Battle: C1 Grand Prix | [`games/rbattle`](../games/rbattle) | on the phone, 1 January 2027: a race on the C1 against five others at 60 fields a second, half of the pictures left out at its slowest place; a record kept after a restart, see [the notes](phone-2027-01-01.md). Later: the whole race won on 2 January 2027, 42 % of the pictures left out, see [the notes of 2 January](phone-2027-01-02.md) |
| Kaido Racer (Kaido Battle 2) | [`games/kaido2`](../games/kaido2) | on the phone, 1 January 2027: a battle at night in the rain at its 50 fields a second, see [the notes](phone-2027-01-01.md); the first race on 31 December 2026, see [the notes](phone-2026-12-31.md). Driven to its win on the server. Later: saved and continued on 2 January 2027, see [the notes of 2 January](phone-2027-01-02.md) |
| Bomberman Kart | [`games/bkart`](../games/bkart) | on the phone, 31 December 2026: a Grand Prix race at its 50 fields a second, see [the notes](phone-2026-12-31.md). One player only. No race driven to its end yet. Later: saved and read back on 2 January 2027, see [the notes of 2 January](phone-2027-01-02.md) |
| The Fast and the Furious | [`games/fastfurious`](../games/fastfurious) | on the phone, 1 January 2027: the first Career race at 57 to 60 fields a second, about half of its pictures left out; a profile kept after a restart, see [the notes](phone-2027-01-01.md). Later: the race won and saved on 2 January 2027, see [the notes of 2 January](phone-2027-01-02.md) |
| Enthusia Professional Racing | [`games/enthusia`](../games/enthusia) | on the phone: the American disc at 60 fields a second, 31 December 2026, see [the notes](phone-2026-12-31.md); the European one at its 50, 1 January 2027, see [the notes](phone-2027-01-01.md). Later: the American disc's race won and saved on 2 January 2027, see [the notes of 2 January](phone-2027-01-02.md) |

**Nothing here is published.** An APK with `--translations` holds compiled code of the game. Only TOCA 2 and TOCA 3 have the owner's permission for that.

## What a game brings

`game.env`, read by the build:

| Key | Meaning |
|---|---|
| `name`, `title`, `package`, `version`, `code` | Names and version of the package |
| `repo` | The game's repository beside this one. Its `patches`, `LICENSE` and icon (`store-art` or `packaging`) are used |
| `patches` | Patches of the backend from there, in order; one that is missing there is taken from this folder. Leave out what only the desktop's window, sound and setup need. `vu-xgkick-delay.patch` here is by ripsnort and exoteric33 (ps2-native-recomp `ae0af58a` and `97be0401`, MIT), fitted to our version |
| `frame24=1` | Only for a game that draws into a 24-bit frame: the fast drawing programs take it too, and the memory of a texture with mipmaps is worked out level by level. See `frame24()` in [`ordered_shader.py`](../ordered_shader.py) |
| `late_depth=1` | Only for a game that reads the depth of the sun back from the picture: [`late-depth.patch`](../interactive/late-depth.patch), so that it does not wait for the graphics chip. The translation needs the translator's `--late-depth` with the addresses in `game.env` |
| `wide=1` | Only for a game whose race the fast drawing programs refuse because of fog, a 16-bit depth buffer, other alpha tests or other texture formats: one more program that takes them. See `wide()` in [`ordered_shader.py`](../ordered_shader.py). `PS2_WIDE=0` turns it off, to compare. |
| `gather=1` | For a game that sends every texture through the same place in memory before it draws with it: textures and palettes go to the graphics chip in groups, and the shapes between them stay in one batch when the cache of decoded textures has what they need. See `gather()` in [`ordered_shader.py`](../ordered_shader.py). `PS2_GATHER=0` turns it off, to compare, `PS2_SETTLE=0` only the second half. |
| `archive` | A short name of the game |
| `boot`, `elf_sha` | The reference program and its SHA-256 |
| `half` | `true`: every second picture is left out unless the player changes it |
| `discs` | The editions tried with their own disc, for the start screen |

`game.hpp`, compiled into the app. The types are in [`app.hpp`](app.hpp):

| Entry | Meaning |
|---|---|
| `programs` | One row for each boot program: its SHA-256 and its translation. A row with a file name is a selector: the app goes on with that file. The last entry is the serial number of the game behind it, where the disc's `SYSTEM.CNF` names another country's field rate |
| `tried` | The same editions as `discs`, for the refusal of another disc |
| `files` | Files that only this game's disc has |
| `switches` | Switches of the runtime |
| `drawing` | The renderer's mode ([`ordered_strip.hpp`](../ordered_strip.hpp)) |
| `buttons` | What the touch controls press while driving, and their labels. A button that covers one of the game's displays gets another place in `clear_places()` of [`touch/host.hpp`](../touch/host.hpp) |
| `vectors` | Registers the translated vector programs |

`*.patch` in the folder comes on top of the shared renderer, for faults that only this game has.

**Every edition that the PC version accepts belongs in the app.** The boot program decides whether the app can run a disc, never the serial number. Name an edition in
`tried` and `discs` only after a test with its own image.

## Build

```bash
bash android/app/build.sh txrz                                   # without game code: it interprets, for the look of the app only
bash android/app/build.sh txrz --translations DIR                # private: libps2game.a, libps2vu.a and manifest.json with their SHA-256
```

`NATIVE_ONLY=1` stops after `libdriver.so`. `GAME_REPO` names another place for the game's repository.

- **The game's program:** the backend's `eerecomp`, compiled for the phone.
- **The vector programs:** [`vector_starts.py`](../interactive/vector_starts.py) lists them from the boot program, [`vectors.sh`](../wrc/vectors.sh) compiles them. Compare the list with
  recordings of a drive.
- **Without a phone:** [`bench/host.sh`](../interactive/bench/host.sh) with `GAME=android/games/txrz` builds the same app for Linux.
- **With the autopilot:** [`pilot/build.py`](../interactive/pilot/build.py) takes the game's folder and wraps the unchanged library of the APK.

## Tests

`edition_test.cpp` checks the rows of a game and the words for a wrong disc, `DiscTest.java` and `NewCardTest.java` run in every packaging, `pad_test.cpp` with `CHECK_PAD=1`.
