# TOCA interactive Android builds · 23 December 2026

The two pull requests add interpreter previews to Actions. A local `--iso` build instead translates the player's EE executable. Both use the VU interpreter. The separate [steering pilots](stage-6-2026-12-22.md) have different native code, package IDs and instrumentation. Do not transfer a timing result or qualification between them.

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

## Release gate

Before either release, test real controller pressure, steering and progress save/reload across a signed update on the intended translated builds. Require the [three clean minutes, long grid and cold/warm 20-minute races](stage-6-2026-12-22.md#rechecks-and-exit-criteria) on each title. A returned card flush does not prove that the game saved any progress. Keep signing directories and player data local.
