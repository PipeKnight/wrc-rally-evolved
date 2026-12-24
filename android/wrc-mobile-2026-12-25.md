# WRC: Rally Evolved on Android, 25 December 2026

Nothing here was measured on a phone. The Linux bench ran on a shared desktop PC with other load, so its times show direction only. The last phone measurement is from 21 December: 14.1 of 50 fields/s.

## Test route

The bench drives stage SS1 (Monte Carlo) along the game's own centreline (`track 0x00F04F90`, 1,095 points) and records the drive as a tape. The first complete drive finished in 05:00.26 with the result screen. All runs use a fixed clock. Runs are comparable only with the same RAM hash.

## What changed

| Change | Result |
|---|---|
| Code window lookup (`known_modules_first`) | One window has 838,250 check words. Three untranslated functions sent the search past it nine times per field, and each time all words were compared. Guest CPU per field, two pairs over fields 14100–14300: 24.2–27.6 → 11.9–13.1 ms. RAM identical. |
| Fast shader (`materials`) | Accepts the alpha tests NEVER/RGB_ONLY and NOTEQUAL, and gives lines a batch of their own. Primitives in the fast shader: 38.8 → 99.2 %. 50 of 50 pictures byte-identical. Software Vulkan, three pairs: 186–190 → 167–170 ms per field. |
| Leaving out pictures (`frame_drop::single`) | The game always shows one buffer and copies each finished picture into it, so a picture begins after that copy. The copy also clears depth: it may go only together with the whole scene. In a 50-field test all 33 pictures shown matched the full run, and RAM was identical. |
| Vector programs (`wrc/vector-results.patch`) | The desktop's finished results plus an AArch64 half. FPCR rounds toward zero and flushes to zero, so a multiply-add takes two instructions with no integer clean-up. x86-64, fields 14100–14600: vector thread 13.28 → 11.75 ms per field, one run each. RAM identical. Pictures differ from the old build, because results are now cut as on the console: up to 23 % of the pixels by one step of 5-bit colour, at most 0.4 % by more than 8 of 255 (seven pictures, fields 13950–14250). That is inside the project's rule. The AArch64 gain is not measured. The programs must be compiled again. |
| Less copying (`wrc/in-place.patch`) | `held-textures` and `vif-in-place` from The Fast and the Furious. RAM identical. The gain is within the noise here (11.75 and 12.05 ms, one run each); TOCA 3 gained 8 % on the phone. |
| Touch controls | From the game's controls screen: Circle handbrake, L2 look back, L1/R1 gears, Select RESET. With clear places no round button covers the time, stage or rev counter at 2400 × 1080. 41 host tests pass. |

Renderer mode 0 (reference) and mode 66 (fast) matched in all 20 pictures compared, one every 500 fields from 14000 to 23500. The fast run went on to the result screen. The reference run was stopped before that.

The lookup change is general: it can help every game with code windows, on the desktop too, when addresses without a translation are called often. The gain on a desktop build has not been measured.

## Known gaps

- **Interpreted vector programs.** The stage made 2,587,980 interpreted VU1 calls. The recording from December 21 lacks many programs of the stage. Another 32 were recorded up to about field 26000. With them, fields 13900–14600 had none left in the interpreter. Other rallies and cars may need more. Android has no live compiler, so an unknown program stays in the interpreter.
- Three EE functions (`002F52D0`, `002FE1B0`, `002D5B10`) have no translation and run in the interpreter.
- The emulator has no usable Vulkan for this renderer. wgpu leaves its adapter out. With `PS2_GPU_ANY=1`, lavapipe reports buffer limits of zero, and the attempt with SwiftShader ended with WSL out of memory. App checks there have to use the software renderer.
- A new card is unformatted and the game's own prompt starts on NO. On Linux, YES formats the card and the main menu follows. Saving a result and loading it after a restart is still open.
- Still to do on the emulator: disc picker, CHD, a whole stage with its result, save and restart.

## To measure on a phone

1. Vector thread, guest thread and GPU per field at the start and along the stage, with and without the 32 programs.
2. Fields/s and pictures/s with sound: same route, repeated pairs.
3. Sound gaps, battery temperature and clocks over one whole stage.
4. Handbrake and pedals by hand.
