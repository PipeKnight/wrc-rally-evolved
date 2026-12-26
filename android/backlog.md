# Android racing backlog

Reviewed 23 December 2026 against the 19 December feasibility study for the nine PS2 racing games.
Work resumed on 24 December. These tasks are separate from the [performance experiments](racing-performance.md)
and the [offline restart plan](serial-restart-20261223.ps1). Check a box only with a linked
result for the relevant build. Record the game, executable, APK digest, device, driver and route.

## High priority: port GT3 Revisited touch controls

**State on 24 December: in both TOCA games** through the shared [touch directory](touch/README.md). Done: source and licence, the shared
gesture code with upstream's and our own host tests, dragging, tilt and buttons, pedals with pressure, menu buttons with a manual switch,
hand-over to a controller, Back twice to quit. Open: the layout editor, a virtual stick, a check of tilt and of two real
thumbs on the phone, the shift buttons with manual gears, automatic switching per game, the other seven games, and the look that the owner chooses.

**Approved for direct code reuse on 23 December.** Port the racing
controls once and supply per-game bindings. Start with TOCA 2 and 3. RetroTouch is not a
dependency of this plan.

The [current phone runs](toca-mobile-2026-12-23.md#short-touch-routes-on-the-delivered-apks)
used fixed zones and a row of menu buttons. In both
[TOCA 2](https://github.com/PipeKnight/toca-race-driver-2/blob/a594e72b1d97299ebfd5e6e0937fa3947962a48d/android/Driver.java#L79-L145)
and [TOCA 3](https://github.com/PipeKnight/toca-race-driver-3/blob/98a15ee9a7382873eea422e2c78997b64be3a8bd/android/Driver.java#L79-L145),
the initial contact assigns a pedal until release. Sliding sideways cannot transfer it.
The [pilot input tests](test_mobile.py) exercise a separate [C implementation](touch.c).

- [x] **Source and license.** Pin [GT3 Revisited v0.9.7](https://github.com/matt-pulsipher/GT3-revisited/tree/41e11aece21f4a2fa6e38f6a68635cafe285e336)
  (`41e11aece21f4a2fa6e38f6a68635cafe285e336`). Import and adapt `src/input/touch_controls.{h,cpp}`
  and relevant cases from `tests/test_platform_touch.cpp`. Record upstream paths, changes
  and any additional dependencies. Include the [full MIT notice](https://github.com/matt-pulsipher/GT3-revisited/blob/41e11aece21f4a2fa6e38f6a68635cafe285e336/LICENSE)
  (copyright 2026 Matthew Pulsipher and the GT3 Revisited contributors) in source and
  distributed APK notices. Verify it in the packaged app. Exclude game data and artwork.
- [ ] **Shared implementation.** Keep the C++ gesture logic independent of rendering. Adapt
  the virtual pad, coordinates and configuration to the Android host. GT3's overlay and
  editor use its UI and SDL3; adapt the drawing and editor to our `SurfaceView` host.
  Keep the existing PS2 pressure and button protocol, one merged sample per guest poll,
  one steering owner and the stronger pressure per pedal. Test each pinned backend.
- [ ] **Driving.** Support drag from the initial contact, left/right buttons, a virtual
  stick and calibrated tilt with manual override. Provide independent gas and brake,
  tap for full pressure or slide vertically for variable pressure, and one-thumb transfer
  between pedals without a stuck input. Keep two-finger overlap. Require a deliberate press
  for reverse. Map shifts, handbrake, view, rear view and pause per title. Evaluate optional
  throttle lock separately; cancel it on pause, focus loss or disconnect.
- [ ] **Menus and editor.** Provide a D-pad, four face buttons, shoulders, Start, Select,
  regional confirm/cancel labels and a quick menu on Back with an explicit exit and card flush.
  Start with a manual menu/driving switch. Enable automatic switching and replay fade
  per game only after verifying pause, results, replay and restart. The wake-up tap must
  not press a button. Persist normalized positions, size, opacity, handedness, steering
  dead zone and sensitivity. Test cutouts, aspect ratios, resizing, reset and updates.
- [ ] **Controller handoff.** Keep Classic and Racing Triggers, face buttons and remapping.
  Hide controls on actual pad use and restore them on touch or disconnect. Test duplicate
  analog/digital trigger events, rapid pointer replacement, cancellation, surface loss,
  pause, unplug with a held brake and reconnect. Verify neutral state and no stale presses.
  Track optional phone haptics and controller rumble separately from wheel force feedback.
- [ ] **Acceptance per game.** Exercise 0, 64, 128, 191 and 255, full release, digital
  override, slide in both directions and steer + throttle + shift through Android and SIO2.
  Check pressure curves including GT3's configurable pedal minimum. Preserve the existing
  [protocol tests](https://github.com/PipeKnight/toca-race-driver-2/blob/a594e72b1d97299ebfd5e6e0937fa3947962a48d/android/pad_test.cpp).
  Finish with touch alone, then with a physical pad in each layout. Verify actual steering,
  acceleration and braking in game, including partial travel where supported. Compare input
  latency and frame times on the same route. Update the [touch route](interactive/touch-route.py)
  and [startup audit](interactive/mobile-audit.py) for the new UI; retain old receipts.

## Other open work from the feasibility study

The references below use the original study's sections. Its delivery stages 0–5 and the
later performance stages 0–6 have different exit tests. A performance milestone cannot
close a delivery task. Priorities below are proposed engineering order.

### Player data, audio and installation

- [ ] **Disc access and recovery** (implementation 5). The picker and local `Disc.iso`
  work for seekable images. Persist URI grants when offered. Test a valid image above
  4 GiB through the picker after process death, revoked permission, a non-seekable
  provider, wrong revision and truncated data. Offer a cancellable, space-checked copy
  with verification and atomic replacement. Inject a full disk and interruption; keep the
  last good disc and card usable. Track CHD and extracted folders separately under the
  game projects' disc requirements; the original Android study targeted images.
- [ ] **Save and upgrade** (implementation 4–5; delivery 2 and 5). Demonstrate progress
  after finish, save, exit, cold load, card export/import and an upgrade with a higher
  `versionCode` and the same signer. Back up the key separately. Verify settings and
  controls survive and reject a corrupt import without overwriting progress. Current
  [reinstall and flush checks](toca-mobile-2026-12-23.md#release-gate) cover only part of this.
- [ ] **Audio continuity** (rendering and audio). Current [AAudio writes](https://github.com/PipeKnight/toca-race-driver-2/blob/a594e72b1d97299ebfd5e6e0937fa3947962a48d/android/driver.cpp#L115-L152)
  halt on disconnection. Test speakers, wired and Bluetooth outputs, unplug, route change,
  audio focus interruptions, sleep and resume. Reopen safely and verify game clock, accepted
  and played frames, short writes, xruns, latency and audible continuity. Compare Oboe only
  if a measured output problem remains; retain the [CPU supply analysis](stage-6-2026-12-22.md#spu2-write-gaps-and-queue-depth).
- [ ] **Preparation and distribution** (implementation 1–4, 6; delivery 5). Keep a shared
  host and pinned toolchain with versioned game profiles, separate app IDs and saves.
  Check clean PC-assisted preparation, elapsed time, peak disk use, interruption recovery,
  offline use, diagnostics, update cost and release contents. Reassess the need for a
  player-facing setup tool per title. Review Android distribution and developer verification
  requirements before release. Keep desktop packaging and RecompLauncher checks separate.

### Device and graphics coverage

- [ ] **Game-free diagnostics** (delivery 1). [CI](toca-mobile-2026-12-23.md#ci-evidence)
  covers the Android 11 x86-64 picker, reinstall, SIO2 and ARM64 package checks. Add an
  on-device synthetic Vulkan scene (road, sprites, transparency, depth, destination alpha,
  feedback and HUD), audio tone, controller monitor, disposable save round trip, resize
  and lifecycle faults. Test real 4 KiB and 16 KiB page environments separately from
  package alignment. Report adapter absence, limits, pixel formats and memory failures.
- [ ] **Display and device matrix** (pilot gate). Record Adreno and Mali results, a
  constrained-memory case, thermal headroom where available, charge state and clocks.
  Compare cold and warm caches, first and repeated races, shader/translation stalls,
  guest fields, unique images and actual presentations at 60/90/120 Hz where supported.
  Check PAL 50 Hz cadence and judder separately. Never advance physics to match the panel.
  Consider Swappy only with suitable swapchain hooks and a single frame limiter.
- [ ] **Graphics options** (rendering profiles). Keep 1× original-aspect Compatibility as
  the reference. Measure Low Spec worker and queue changes separately. Test fixed 2× and
  filtering for Quality, then GPU-driven 1×/2× Balanced with cooldown and preallocation
  only if both scales pass. Verify HUD, mirrors, rain and side geometry before wide FOV.
  Report actual internal resolution. Preserve feedback and blending checks; the
  [WRC road-only classification failed](stage-4-2026-12-21.md#visible-contribution).
  Revisit hardware rasterization only for a proven eligible pass. GLES remains exploratory.

### Per-game delivery checks

For each entry, trace boot, menu, loading, race, finish, replay, restart and a second course
without live compilation. Record missing EE targets, overlays, VU fallback time and actual
ELF identity. Repeat from clean inputs. Keep each game open until its own evidence is linked.

- [ ] **R: Racing Evolution** (delivery 0 and 2): restore the original Motegi → second
  course check. Verify trackside display flicker, scaling, HUD, mirrors, clock and cold
  progress reload. [Motegi presentation diagnostics](stage-5a-2026-12-21.md) cover one route.
- [ ] **WRC Rally Evolved** (3): SS1 and a second stage; verify co-driver, uninterrupted
  engine sound, shadow motion, lighting and transitions. Retain the [overlay checks](HANDOFF.md#wrc-rally-evolved).
- [ ] **Sega Rally 2006** (3): changing light, moving shadows, loading and a repeat race
  with audio alongside the [Z24 checks](stage-5b-2026-12-21.md).
- [ ] **Tokyo Xtreme Racer 3** (3): night traffic, shader stalls and return from replay.
  Repeat both cold routes after joining the renderer; reconcile every acquisition.
- [ ] **Tokyo Xtreme Racer Zero** (4): keep the language selector check; repeat the night battle and HUD checks.
- [ ] **Tokyo Xtreme Racer Drift** (4): repeat the cold Category Challenge route through replay and return.
  [All 25 recovered pictures passed](stage-5c-2026-12-21.md#first-phone-routes).
- [ ] **Tokyo Xtreme Racer Drift 2** (4): retain `LOADER.00` → `ENG.00` checks; repeat foliage, road edges and transitions.
  For each Tokyo title preserve the [wrong-disc checks and desktop repeats](stage-5c-2026-12-21.md#what-the-controls-establish).
  Repeat garage → race → replay → menu on ARM64 with audio. Single silent traces remain partial.
- [ ] **TOCA Race Driver 2** (4): PAL multi-lap traffic, results, replay, restart and save reload.
- [ ] **TOCA Race Driver 3** (4): NTSC multi-lap traffic, results, replay, restart and save reload.

## Decisions that changed since 19 December

- The team moved performance work to the two TOCA titles before finishing the original
  RRE delivery gate. All nine reached driving; none has completed Android acceptance.
- The interactive host uses Android views, JNI, AAudio, API 28+, NDK r27c and direct
  packaging tools. SDL2, Gradle, SDL audio, API 29 and r28+ were initial suggestions.
  Keep the measured implementation unless a separate comparison warrants a change.
- Hosted builds use interpreters with ordered Vulkan. Private translated builds were
  rehearsed locally. A real self-hosted run remains unverified. Only the two TOCA titles
  have approval for compiled translations in release APKs. Players supply disc data.
  Keep disc images, original executables, generated sources, keys, saves and captures private.
- **TOCA release evidence:** require three consecutive clean, steered one-minute runs
  with audio at ≥98% speed, <1% clock drift and zero additional xruns, then qualify the
  independent long grid. The [26 December decision](toca-release-2026-12-26.md#the-acceptance-races)
  requires **one cold and one warm 20-minute race per game** with the candidate's exact
  library, each meeting the [Stage 6 limits](racing-performance.md#stage-6-checklist).
  Verify the candidate itself separately for input, saves, updates and the owner's review.
  The shared pilot checklist alone cannot qualify a TOCA release. Neither title may
  ship until both pass. Keep device, revision and distribution claims separate.
