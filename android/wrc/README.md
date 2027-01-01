# WRC: Rally Evolved for Android

The app of the TOCA games with this game's runtime patches. It shares the renderer, CHD reader and test bench of [`../interactive`](../interactive/README.md) and the controls of [`../touch`](../touch/README.md).

**Local builds only.** An APK with `--translations` contains translated disc code. It must not reach Git, CI artifacts or a release. `build.sh` refuses translations in GitHub Actions.

| File | Purpose |
|---|---|
| `prepare.py` | Pinned runtime, the desktop patches that matter on a phone, and this game's own changes |
| `build.sh` | `[--emulator] [--translations DIR]`; `BENCH=1` makes the separate `.bench` app |
| `vector-results.patch`, `in-place.patch` | Faster vector programs and less copying; sources and authors are named in the files |
| `vectors.sh` | Compiles recorded vector programs into an archive |
| `driver.cpp`, `Driver.java`, `pad.hpp` | The native side, the Activity and the pad |
| [`../new_card.hpp`](../new_card.hpp), `../new_card_test.cpp` | A formatted memory card where there is none, and its host test. The layout follows `mcformat.py` of ps2-native-recomp (MIT), which names mymc by Ross Ridge as its source |
| `window_answers_test.cpp` | Test of the kept answers for code windows in `in-place.patch`; its first lines say how to build it |
| `pad_test.cpp`, `verify.py` | Host test of the pad protocol and check of a finished APK |
| [`../interactive/bench/host.sh`](../interactive/bench/host.sh) | The same driver, renderer and translations on Linux, for checks without a phone |

Supported disc: SCES-53247. Discs 1.01 and 2.00 have the same boot program.
**Buttons** on the start screen changes the look of the touch buttons between icons, the default, and outlines ([touch/README.md](../touch/README.md)); the app remembers it.
The app remembers the chosen file: the next start offers **Play** with its name. The `.bench` app is called "TEST WRC: Rally Evolved" and has a TEST band on its icon.

The game asks whether to create a profile and starts on NO. Until the card has a profile, the start screen says so.

State and measurements: [25 December 2026](../wrc-mobile-2026-12-25.md).
