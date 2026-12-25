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
| VU1 programs (`wrc/vector-results.patch`) | The desktop's finished results plus an AArch64 half: FPCR rounds toward zero and flushes to zero, so no result needs an integer clean-up. A test program on the phone (Xiaomi 13 Ultra): 39 million values without a difference, a chain of multiply-adds 5 to 7 times faster. That is arithmetic, not game speed. |
| Exact sums (same patch) | The console's adder drops all but one bit of the smaller number before it adds. The desktop's cut sum ignores that, and at field 14050 a triangle of road lost its gravel layer. MADD and MSUB now add exactly: that picture is byte-identical to the exact interpreter. Cost on x86-64, two pairs: vector thread 11.8 → 17.9 ms per field, still below the guest thread. |
| VU0 programs (same patch) | Four lanes at once, from upstream. Guest thread on x86-64, two pairs: 21.98 → 19.16 ms per field. RAM identical. |
| Less copying (`wrc/in-place.patch`) | `held-textures` and `vif-in-place` from The Fast and the Furious. RAM identical. The gain is within the noise here (11.75 and 12.05 ms, one run each); TOCA 3 gained 8 % on the phone. |
| Touch controls | From the game's controls screen: Circle handbrake, L2 look back, L1/R1 gears, Select RESET. With clear places no round button covers the time, stage or rev counter at 2400 × 1080. 41 host tests pass. |

Renderer mode 0 (reference) and mode 66 (fast) matched in all 20 pictures compared, one every 500 fields from 14000 to 23500. The fast run went on to the result screen. The reference run was stopped before that.

The complete stage with the new vector code ended with the same RAM hash as before it (`6a94af1d37ec8991`, field 29950).

The lookup change is general: it can help every game with code windows, on the desktop too, when addresses without a translation are called often. The gain on a desktop build has not been measured.

### The vector thread against 20 ms

PAL leaves 20 ms per field. CPU time of the vector thread per field over the complete stage, in blocks of 500 fields, one run each on a 3.5 GHz E-core of a loaded server:

| Sums | Lowest block | Mean | Highest block |
|---|---|---|---|
| Cut | 6.2 ms | 8.9 ms | 12.0 ms |
| Exact, first form | 8.6 ms | 12.8 ms | 16.6 ms |
| Exact, present form (`vkeep`) | 8.5 ms | 12.6 ms | 17.0 ms |

All three runs ended at field 29950 with the same RAM hash and without an interpreted vector program.

So the thread fits on that processor with either. The phone is open: on 21 December it took about 30 ms there, before any of these changes. One program (`1235F1D42799E4F2`) makes six exact sums per vertex and takes a quarter of the thread.

The present form treats both numbers alike and does not wait for a comparison. Its 18 million test cases agree with the console's adder. Fields 14100 to 14600 on the same server, compared in two series of three rounds with a middle version: 18.0 → 17.6 ms, then 18.4 → 17.9 ms. RAM identical. All 15 pictures compared (one every 100 fields from 14000) are byte-identical to the first form.

`llvm-mca` predicts for the longest loops of the five busiest programs, in cycles per pass, exact against cut: 1.4 to 2.3 times on the fastest core (first form: 1.7 to 2.9) and 1.7 to 2.2 times on the middle ones. That is a model without caches, not a measurement. It says that exact sums cost more on the phone than on x86-64.

## Known gaps

- **Interpreted vector programs.** The stage made 2,587,980 interpreted VU1 calls with the recording from December 21. With 32 more programs it makes none, from the start to the result screen. Other rallies need their own. The first stage of each of the fifteen entries has now been recorded for about its first minute of driving, which brought 14 more programs: 263 in all. The last seven recordings (entries 7, 8, 10 and 12 to 15) added none. Entries 10, 12 and 14 still made 76, 174,054 and 36,480 interpreted calls with a host that lacked the three newest programs. With all 263 they make none, and RAM, guest cycles and all 39 pictures compared are identical. The drives are rough: the autopilot did not find the car in entries 12 and 15, which drove without steering help, and several cars stood against an obstacle for a while. The rest of these stages, the other stages and the other cars are unknown. Android has no live compiler, so an unknown program stays in the interpreter.
- Three EE functions (`002F52D0`, `002FE1B0`, `002D5B10`) have no translation and run in the interpreter.
- The emulator has no usable Vulkan for this renderer. wgpu leaves its adapter out. With `PS2_GPU_ANY=1`, lavapipe reports buffer limits of zero, and the attempt with SwiftShader ended with WSL out of memory. App checks there have to use the software renderer.
- A new card is unformatted and the game's own prompt starts on NO. On Linux, YES formats the card and the main menu follows. Saving a result and loading it after a restart is still open.
- Still to do on the emulator: disc picker, CHD, a whole stage with its result, save and restart.

## To measure on a phone

1. Vector thread per field, exact against cut sums (`VU_FLAGS=-DPS2_VU_CUT_SUMS` for `vectors.sh`). Guest thread and GPU come out of the same runs.
2. Fields/s and pictures/s with sound: same route, repeated pairs.
3. Sound gaps, battery temperature and clocks over one whole stage.
4. Handbrake and pedals by hand.
