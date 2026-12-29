# Touch controls for the Android builds

One set of on-screen controls for every PS2 recompilation: menus, driving (stick, tilt or buttons to steer) and
pedals with pressure for the guest's DualShock 2.

`gt3/` is the touch logic of [GT3 Revisited](https://github.com/matt-pulsipher/GT3-revisited) v0.9.7, commit
`41e11aece21f4a2fa6e38f6a68635cafe285e336`, by Matthew Pulsipher and the GT3 Revisited contributors, under the MIT licence
in `gt3/LICENSE`. The licence text goes into every APK's notices. Changes here are marked `PS2:` in the files:

| File | Change |
|---|---|
| `base/config.*` | file loading and saving left out |
| `input/touch_controls.*` | buttons and labels per game (`bind`); a tapped pedal is full for a moment; L2 and R2 under L1 and R1 in the menu buttons; the zero point of a drag follows the thumb past full lock; brake and accelerator on opposite sides, everything in the strips beside the picture (`apart`, `strip`); a stick that stays in its place (`stick`) |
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
a game without such places, like TOCA 3, keeps the usual ones. There is no layout editor yet.

## Accelerator right, brake left

The owner's wish of 29 December 2026: the pedals never side by side, and nothing on the picture while there are empty strips beside it. With **tilt** steering the brake
is at the lower left with the handbrake and reverse above it, MENU and look back at the top left, the accelerator at the lower right with the gears above it, pause and camera at the
top right. In narrow strips the buttons become smaller, never the pedals. Without strips (less than 54 of the 360 units of the height beside the picture) the pedals stay at the lower edges,
the gears beside the accelerator and the handbrake beside the brake.

The owner decided the same evening that the brake goes to the left for tilt only.

**Stick**, the default, has a round stick at the lower left that stays in its place, after a picture the owner sent: brake and accelerator side by side at the lower right, the gears above
them, the handbrake and reverse above those. The whole stick stands in the empty strip (radius up to 72 units, below the middle of the edge, where phones have their camera), so nothing
lies on the picture on 20:9, 19.5:9 and 18:9 screens. With less than 90 units beside the picture the stick has a radius of 60 and lies over it. Only the sideways way of the thumb counts,
6 % around the middle do nothing, and a thumb that comes down close beside the plate steers too.

With **buttons** everything keeps its older place. So does the older dragging from wherever the thumb comes down: `stick = off` in `touch.txt`. `brake = left` puts the brake on the
steering side for these two as well: a
thumb on the brake goes on steering as it moves sideways, or, with buttons, the brake lies on top of the two arrows and a thumb on their shared edge presses both. The handbrake and
reverse are on the right then.

`touch.txt` in the app's own folder (`Android/data/PACKAGE/files`) changes places without a new build. It is read when the game starts; the keys are described at the top of
`gt3/input/touch_controls.h`:

```ini
steering = tilt
drive.gas = right 45 bottom 70 size 1.2
drive.look = hidden
```
