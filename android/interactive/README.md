# Interactive TOCA renderer

The TOCA repositories pin this directory together with its parent `android/`. Pass the
parent as `--renderer PATH` to the corresponding Android build. Use a fresh Linux staging
directory, Python 3.11+ and the backend pinned by the game. The build prepares a disposable
runtime copy, applies the GS delta and calls the same strip, upload and shader generators as
the [ordered trials](../stage-3a-2026-12-21.md). Only the renderer and queue objects replace
their generic archive members. Vulkan uses a single consumer, FIFO and native resolution;
the software display remains synchronous. None of the measurement harness is linked.

The optional `--translations DIR` link uses the [validated input digests](prepare.py).
This directory is private, outside Git, and specific to the game:

| Disc | Offline EE | Offline VU | Override |
|---|---|---|---|
| SLES_526.38 | `libps2game.a` | `arm64-v8a-toca2-vu.a` | `leaf.o` from `dtm-normal-arm-v2` |
| SLUS_211.82 | `libps2game.a` | `arm64-v8a-toca3-vu-joint.a` | none |

Use the matching EE archive prepared from the local 1.02 boot program, the checked scalar
VU build and, for TOCA 2, the promoted normal object. See the [VU evidence](../stage-6-2026-12-22.md)
and [interactive results](../toca-mobile-2026-12-23.md). New or missing translations must
fail the private link. Game-free CI does not need these inputs. Never place private objects,
keys, APKs with translations, disc data, saves or captures in this tree.

## Speed

`Render(true)` runs the vector unit on its own thread. [frame_drop.hpp](frame_drop.hpp) leaves out whole pictures while the
graphics chip is behind; `prepare.py` puts its three calls into the graphics code and `frame_drop::configure(2)` turns it on; `frame_drop::half` draws every second picture for less heat.
[ordered_strip.hpp](../ordered_strip.hpp) has one combined mode per game (`TourStack`, `FeedbackStack`). [disc](../disc/README.md) opens ISO and CHD. See the
measurements ([first](../toca-mobile-2026-12-24.md), [second](../toca-races-2026-12-24.md)) and the [race bench](bench/README.md).

## Verification

* `py -3 -B touch-check.py N APK` installs a build over the previous one and checks starting, the touch controls, Home and return, a
  controller, quitting and a second start. With `--race` and a bench APK it also goes through the menus into a race by finger.

The tools below belong to the builds of 23 December and look for their old controls:


* `bash mobile-artifact.sh N RUN GAME_REPO` checks the downloaded preview APK and checksum
  under `local/android-build/ci-RUN/`. Set `ANDROID_BUILD_TOOLS` and `ANDROID_NDK_HOME`.
* On the prepared Windows QA host, use `py -3 -B mobile-device.py N personal APK --fields 500`
  with the original checksum sidecar and the private test disc in the sibling pilot app.
  `py -3 -B mobile-audit.py TEST_DIRECTORY` checks a single guest thread and, when split,
  a separate persistent render thread. AAudio and the second surface may resume in either order.
* `py -3 -B touch-route.py N APK` is for the 2400×1080 QA phone, a fresh disposable profile
  and the already installed personal build. It uses real touch events timed from field logs.
  Check captures for movement before reporting any race results. This is not a deterministic
  steering replay and does not qualify an endurance run.
* Use `py -3 -B touch-report.py DIRECTORY APK FIRST LAST` to reconcile private captures and
  PCM counters with a segment delimited by two actual field markers. The speed estimate
  uses guest fields over wall time. It does not count displayed frames or audible glitches.
