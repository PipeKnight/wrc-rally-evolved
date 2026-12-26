# Touch controls for the Android builds

One set of on-screen controls for every PS2 recompilation: menus, driving (thumb drag, tilt or buttons to steer) and
pedals with pressure for the guest's DualShock 2.

`gt3/` is the touch logic of [GT3 Revisited](https://github.com/matt-pulsipher/GT3-revisited) v0.9.7, commit
`41e11aece21f4a2fa6e38f6a68635cafe285e336`, by Matthew Pulsipher and the GT3 Revisited contributors, under the MIT licence
in `gt3/LICENSE`. The licence text goes into every APK's notices. Changes here are marked `PS2:` in the files:

| File | Change |
|---|---|
| `base/config.*` | file loading and saving left out |
| `input/touch_controls.*` | buttons and labels per game (`bind`); a tapped pedal is full for a moment; L2 and R2 under L1 and R1 in the menu buttons; the zero point of a drag follows the thumb past full lock |
| `tests/test_touch.cpp` | the 32 upstream tests that need only these files |

The other files are ours:

- `host.hpp` – the controls between the Activity's fingers and the guest's pad, the switch between menu and driving
  buttons, and each game's button table (`bindings`).
- `android.hpp`, `TouchView.java` – JNI and the view. The view draws in the manner of upstream's
  `src/app/screen_touch_overlay.cpp`.
- `test.cpp`, `test.sh` – host tests: `bash test.sh`.

Behaviour added to upstream's: a tap under 0.2 s on a pedal gives full force for 0.15 s; everything is released on cancel,
pause, lost focus and when a controller takes over; a small button wins over the steering area; pause brings up the menu
buttons.

The player chooses between two looks on the start screen, **Buttons: outlines / icons**, and the app keeps the choice. *Outlines* is
upstream's look. *Icons* (`TouchView.icons`), the default since the owner chose it on 26 December 2026, has translucent panes with a light edge, pedals that fill with their pressure, and icons
for gas, brake, handbrake, camera, look back and pause. Everything in it is drawn by our own code in `TouchView.java`: it follows the idea of the
touch buttons in DRIG, whose GPL code and icon files were not used. Places and sizes are the same in both looks, so the native code does not know of the choice.

`TouchView.clear` moves the buttons that cover a game's own instruments (`clear_places` in `host.hpp`). For TOCA 2 look back goes left of
the pause button and the handbrake up beside the brake. The owner chose it on 24 December 2026, so it is on;
a game without such places, like TOCA 3, keeps the usual ones. There is no layout editor yet, though
`TouchConfig` already reads placements.
