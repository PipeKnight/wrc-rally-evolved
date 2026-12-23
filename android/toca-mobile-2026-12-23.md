# TOCA interactive Android builds · 23 December 2026

The first two pull request builds added interpreter previews to Actions. A local `--iso` build instead translates the player's EE executable. Both use the VU interpreter. The [accelerated personal builds](#accelerated-personal-builds) also link checked vector programs. The separate [steering pilots](stage-6-2026-12-22.md) have different native code, package IDs and instrumentation. Do not transfer a timing result or qualification between them.

## CI evidence

| Game | PR and head | Android job | Desktop job | Preview artifact |
|---|---|---|---|---|
| TOCA 2 | [#4](https://github.com/PipeKnight/toca-race-driver-2/pull/4) `1b6e54fd5a18b6f88075df5c31f09ddf6204e846` | [51281225688](https://github.com/PipeKnight/toca-race-driver-2/actions/runs/51281225688) · 4m46s | [51281225710](https://github.com/PipeKnight/toca-race-driver-2/actions/runs/51281225710) | `17639629863` |
| TOCA 3 | [#8](https://github.com/PipeKnight/toca-race-driver-3/pull/8) `54e2af25c9f53bb07fb0a1ad0b9820e750e1f380` | [51281226473](https://github.com/PipeKnight/toca-race-driver-3/actions/runs/51281226473) · 5m11s | [51281226352](https://github.com/PipeKnight/toca-race-driver-3/actions/runs/51281226352) | `17639614886` |

Both desktop jobs passed Ubuntu and Windows; macOS and attestation were skipped for these PRs. Each Android job built the host SIO2 test (classic, racing triggers, partial and full pressure, touch, digital override and release), then x86-64 on Android 11, then ARM64. The first pair of artifacts from `51275789274` / `51275790256` were withdrawn after reproducing the duplicate CheckBox parent exception. Discard those builds.

On a clean Android 11 system image the shell could not populate another application's external folder. The test now uses the real document picker and `Download/invalid.iso`. A tap on the visible title could leave DocumentsUI open. Switch to list view, send Down, check that the focused `item_root` contains the exact document title, then press Enter. The local disposable emulator recorded the returned Downloads URI at 07:57:14 UTC. Both CI logs then confirmed cold launch, Back and reopen, signed reinstall, picker, native rejection, Close, process exit and restart.

Use `gh run download RUN -R PipeKnight/toca-race-driver-N -n android-arm64-preview -D DEST` with a fresh `local/android-build/ci-RUN` and the matching PR head. Run the synchronized `bash mobile-artifact.sh N RUN` from the native mobile workspace. Both downloaded APKs passed v3 signature verification, manifest checks (min 28, target 35, no requested permissions), `zipalign -P 16`, the exact six-entry archive and icon check, ELF machine 183, four 16 KiB LOADs, four JNI exports, boot revision and interpreter checks. `llvm-nm -D --defined-only` found no generated code registration. The APK digests below are for the unwrapped files, not Actions ZIPs.

| Game | APK SHA-256 | Temporary signer certificate SHA-256 |
|---|---|---|
| TOCA 2 | `bacef794ae399b3c7c3886b5da2b23d559447d09dba77d47112bd45745c4d640` | `03cb856c34f8468f2f6e37f3de3cc644b23bc6906679f0e93d6ab26f2c521866` |
| TOCA 3 | `9f49a69918961ec29144ca45dc5c275dffcee560f679f8b0be1137071d024bba` | `09228e28b657af55ff1719a23644b8f96d6b1987f337c320cea66ebe2c1f314b` |

## USB startup and audio lifecycle

Xiaomi 13 Ultra, Android 15, private USB port 5038. Under the exclusive phone lease, `py -3 -B -u mobile-device.py N FLAVOR APK` checks the installed file, external disc copy, reinstall, game boot, on-screen controls, Start, Home and resume in the same process, a later field, Back and return from card flush, then a different process at restart. `py -3 -B mobile-audit.py TEST_DIRECTORY` checks the original captures, menu, APK, icon, disc digest, PID/TID, timestamps in log order, field and audio counters and surface attachments. Retain `check.json`, `driver.log`, captures and `startup-v1.json` in the game's ignored `local/android-build/test-FLAVOR-20261223-HHMMSS`. Test the `.pilot` package and icon before and after each run.

### Local translated builds

`bash android/build.sh --iso FILE` uses SLES_526.38 / SLUS_211.82 revision 1.02. The first TOCA 3 Vulkan check `094709` recorded zero xruns at field 750 and one at 1000 after Home. Changes `c0fb96216deaa8c1117da2f7a587581aebe60320` / `201d64a4337d986d65fdda9b5071f4546ddcd427` now prime AAudio with guest PCM only, request pause while inactive, wait for the paused state and retain queued frames across resume. Both corrected APKs started playback after 1,920 frames. The following observations cover startup, not audible race continuity.

* TOCA 2 APK `71c0ed51b21747f6cea8abbd6e7d8f5a618c3d7c49f260f36017e740653d3375`.
* TOCA 3 APK `00941209b8c13702bc2a21b18220a73a047a438e12727a0ce37ee97b2f21ae79`.

| Game / renderer | Test | Final field | Pause → resume frames | Field 1000 frames / missed / xruns | Startup receipt SHA-256 |
|---|---|---:|---:|---:|---|
| TOCA 2 Vulkan | `095433` | 1,096 | 744,224 → 744,256 | 942,944 / 0 / 0 | `456d44cc8d6db63f226bb1b4e12eea203150c632b3855c7355fdb2c5b9492079` |
| TOCA 3 Vulkan | `095233` | 1,103 | 648,800 → 649,920 | 788,000 / 0 / 0 | `9dbcff373c7523be9fe3164fbd5c8a9e19b400ddfd81ff1d9fda63b4ea240a3c` |
| TOCA 2 software | `095805` | 1,162 | 859,424 → 859,648 | 942,944 / 0 / 715 | `a90265aecbcb0e27187b5c4b505cb96f8229a8dba88d0b072d233ef47ad63082` |
| TOCA 3 software | `095958` | 1,055 | 636,800 → 638,720 | 788,000 / 0 / 265 | `cc29c8a66be64f435a85a5d4fdc5b60a59595b2c88ab7d3ea2cb0443745300b9` |

Vulkan reattached once per return. Software (`--software --fields 500`) had 709 / 9 xruns at pause and the same counts at restart, then accumulated further underruns during foreground execution. Zero missed writes is insufficient evidence of real-time playback.

## Accelerated personal builds

The local ARM64 packages below keep the same `.personal` IDs and signing keys. The on-screen
mode label in these first builds still reads `Local EE translation`. Both link offline EE
and VU code, with interpreter fallback, and the 1x ordered GS on a separate Vulkan worker.
TOCA 2 uses ReuseFeedback (43) and the DTM normal v2 override. TOCA 3 uses TapsTour (47)
and the corrected joint scalar VU archive without the unqualified normal override.

| Game | Signed APK SHA-256 | `libdriver.so` SHA-256 |
|---|---|---|
| TOCA 2 | `ffc5abefd035c9fbe096612d70bfb8d77dda5d8ccba548aeed4a9399b6cc41e7` | `6296e34c0b19a1e364e06271e7d77e2dac4c1017607b35b1ae7c851183178030` |
| TOCA 3 | `6b94c4823c9c727cb34f3593afecd13b09e0b566bf82b1f77c9b6c1e48d8db5d` | `f6e20f64aecae62a6760c3277331b17aa8a66183aa15ebaa8e34c0e1e4a0461f` |

Both passed v3 signing, ABI, 16 KiB alignment, JNI and archive checks. The installed bytes
matched the Windows copies after reinstall. Each title resumed in the same process, reattached
on its original render thread, returned from card flush on Back and restarted with a new PID.
Startup v2 allows surface attachment to follow the first resumed audio write, since they are
on separate threads. Both first started with 1,920 frames of guest PCM.

| Game | Test | Final field | Pause → resume frames | Field 1000 frames / missed / xruns | Startup v2 receipt SHA-256 |
|---|---|---:|---:|---:|---|
| TOCA 2 | `101119` | 1,114 | 879,584 → 879,616 | 942,944 / 0 / 0 | `d75cf66cff74c36d0a93e906e24b4a4bdb7a99790a050aff4cb36e979ad28296` |
| TOCA 3 | `101320` | 1,097 | 636,800 → 637,440 | 788,000 / 0 / 0 | `81f3076945fa0bb273d7c273bba206b10bd7f855fe19e578c4a77e4ce8918b0d` |

Keep the earlier TOCA 2 interpreter preview `100352` out of this comparison. It reached
503 fields, but had no guest audio at field 500 and identical captures on either side of
Home. Its device audit failed and the paired preview check stopped before TOCA 3.

### Short touch routes on the delivered APKs

These are real game sessions on the Xiaomi 13 Ultra, using the installed APKs above,
Vulkan and AAudio. The [touch driver](interactive/touch-route.py) pressed the menu buttons
and held the accelerator. Captures confirm moving cars and changing HUD values in both
games. The cars subsequently ran off track without steering. The first TOCA 2 tap from
the launcher sometimes left the picker visible. Retry only after checking the focused UI.

The [counter check](interactive/touch-report.py) covers 1,000 guest fields starting at
the first 250-field marker after the scheduled accelerator press. It verifies all four
private capture digests, the supplied APK, the field sequence, monotonic counters and the
expected number of guest PCM frames. The rate is a fraction of 50 or 60 fields per second,
not presented FPS. These short intervals include off-track driving and capture overhead.

| Game / local run | Fields | Wall time | Fields/s | Speed | PCM frames / missed | Additional AAudio xruns |
|---|---|---:|---:|---:|---:|---:|
| TOCA 2 `101749` | 6250–7250 | 21.529 s | 46.449 | 92.898% PAL | 960,000 / 0 | 169 |
| TOCA 3 `102046` | 5250–6250 | 22.642 s | 44.166 | 73.610% NTSC | 800,000 / 0 | 1,032 |

TOCA 2's short-route log lacks its initial `Audio started` line; its separate startup
record does contain that line. Both race logs show real PCM progress and buffer starvation.
The xrun counter measures underruns, not the number of audible glitches. Neither game
qualifies for a release. The receipt SHA-256 values are
`b60d51c52c6cab71c3ce9a1eed628c92571fbe6711d09688068b88cddbab441f` and
`9c336293c17253cc258aa15b94936ec40ab3951d33ae45ac861cca219314e478`.

The [100.09295% PAL result](stage-3a-2026-12-21.md#feedback-steering-decision) was a
silent Hockenheim steering test over `[8700,9700)` with an ImageReader endpoint. The
interactive build includes that same mode 43 optimization. The [audible steering pilot](stage-6-2026-12-22.md#dtm-cleanup-decision)
reached a median 96.628% over three separate 3,000-field runs, with a best of 97.032%.
The best run still had 282 underruns. The interactive touch route uses a different race
segment, input, display and pacing. The difference between the results does not isolate
the cost of sound or show that the renderer regressed.

### Accelerated build workflow

TOCA 2 `a594e72b1d97299ebfd5e6e0937fa3947962a48d` and TOCA 3
`98a15ee9a7382873eea422e2c78997b64be3a8bd` pin the
[shared renderer](https://github.com/PipeKnight/wrc-rally-evolved/tree/1217d8e8ce670a583e5d6c1c519431f87859ff0e/android/interactive).
The portable generator reproduced the five selected GS and VU compilation units for each
personal build after line ending normalization. Hosted previews only use the graphics
acceleration. The optional `translated` job needs an isolated Linux runner, the reviewed
local objects and the persistent personal signing directory. No runner was registered
for either repository during these checks. On both projects, hosted, PR and x86-64
attempts to use the private input path failed before compilation as intended.

| Hosted build | Android job | Artifact | Downloaded APK SHA-256 |
|---|---|---:|---|
| TOCA 2 | [51285407555](https://github.com/PipeKnight/toca-race-driver-2/actions/runs/51285407555) · 5m59s | `17643305712` | `642aa74e4816f0767958bfc4068bb512d203e275ee963eff982216f8d45e7420` |
| TOCA 3 | [51285406621](https://github.com/PipeKnight/toca-race-driver-3/actions/runs/51285406621) · 4m34s | `17641964801` | `686c7994f5104949699c4324278cfbc9f900e2e03397508e9258eb41c32f2c01` |

Both hosted jobs passed the pad and Android 11 emulator checks, built the ordered ARM64 APK
and skipped the private job on the PR. Independent download verification found the ordered
renderer, interpreter mode, signed six-entry archive and four aligned native LOADs in each.
Desktop packaging runs `51285407471` and `51285406695` also passed. No release was published.

A local WSL rehearsal used the owner-dispatch environment and two jobs per build, one
game at a time. Both signed packages passed v3, 16 KiB, four JNI exports, ordered renderer,
offline EE and title-specific VU verification. This exercised the job's build command, not
the GitHub runner service. The new packages have the same signer as the corresponding
phone build. Only `classes.dex` and `libdriver.so` differed inside the archives. The
workflow adds an explicit mode label and a synchronous fallback in the presenter. Treat
these packages as separate builds without phone qualification.

| Private rehearsal | APK SHA-256 | `libdriver.so` SHA-256 |
|---|---|---|
| TOCA 2 | `e19217c5a6fce5e6c92653f77638c618dece7ec27f61f6949af73f98c86b27d2` | `e6ea2028bf41ea132b641ffd044236416fdfda2ea408b175d417e148e2ea55ba` |
| TOCA 3 | `f42b08691ba296f7f23ed52a87049a769de91c4bb41b7cd96af5245fdb6202a4` | `07c7544fe59a7494af42dbb6aa5f40111784d2773d85018b40ff7c9185e00bb2` |

## Release gate

Before either release, test real controller pressure, steering and progress save/reload across a signed update on the intended translated builds. Require the [three clean minutes, long grid and cold/warm 20-minute races](stage-6-2026-12-22.md#rechecks-and-exit-criteria) on each title. A returned card flush does not prove that the game saved any progress. Keep signing directories and player data local.
