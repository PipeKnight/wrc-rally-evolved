# Steering wheel and pedals

The optional **Wheel and pedals** layout reads raw SDL2 joystick axes on Windows and Linux.
It feeds a DualShock 2 on port 1. Steering uses the left stick. Gas and brake press Cross
and Square with pressure from 0 to 255. The game decides how it responds to pressure and
can apply its own steering assist. Keep the original in-game pad bindings for this mapping.

## First drive

1. Connect the wheel and any separate USB pedals before starting. Check that the OS sees
   them. If a pedal reports its position only after it moves, press and release it once.
2. Select **Controller layout → Wheel and pedals** in a launcher that exposes this option,
   or add `--controller-layout wheel` to the launch command. Use windowed mode for calibration.
   Press F11 to leave full screen. Use the keyboard to navigate menus.
3. At a quiet menu, press **F6**. Each instruction appears in the window title. Center the
   wheel, release both pedals and press F6 again. Keep unrelated devices still.
4. Hold the wheel at the left endpoint and press F6. Repeat at the right endpoint.
   Center the wheel again. Press only the accelerator fully and press F6. Release it and
   repeat for the brake. The wizard learns axis direction, endpoint and device for each.
5. Press one button for each prompt in order, or press F6 to skip that prompt.
   The targets are L1, R1, Circle, Cross and Start. The first two suit paddles if the
   game uses those buttons to shift. Esc cancels calibration and retains the old settings.
6. Release both pedals to enable driving. Reconnect any missing devices. If a device
   change interrupts calibration, start again with F6. Turn gradually and test light
   throttle, full throttle and braking before starting a race.

Wheel mode reserves SDL joystick input for the wheel profile. Use **Classic** or **Racing
triggers** to play with a normal gamepad. Keyboard buttons remain available. A digital
Cross or Square overrides partial pedal pressure while held. A combined pedal axis can
only represent one direction at a time. Independent axes allow simultaneous inputs.

## Calibration and compatibility

Settings are stored in `wheel.ini` next to `keys.ini`. Close the game before editing.
The first line defaults to `wheel-v1 3 100`. The two numbers set the dead zone (0–20
percent) and steering travel at full lock (25–100 percent). Try `wheel-v1 4 50` for
a small center dead zone and full lock halfway through the calibrated travel.
The remaining rows store the SDL GUID and occurrence number, axis or button index,
rest position and endpoint. Recalibrate after changing drivers or swapping the order
of identical devices. An invalid profile leaves the wheel inactive. If the title reports
a save error, check write access to the settings directory.

There is no native PS2 USB wheel, clutch, H-pattern shifter or force feedback in this mode.
Physical hardware compatibility still needs confirmation. When reporting results, include
the game and version, OS, wheel model, pedal connection, whether centering and both pedal
ranges work, and whether calibration survives a restart.

## Repeating the input test

Build the patched backend target `ps2padtest`. Run it three times with `PS2_PAD_PROFILE`
set to `classic`, `racing-triggers` and `wheel`. Keep physical gamepads idle.
The wheel suite attaches virtual SDL steering and pedal devices, steps through calibration
and reads the guest pad protocol. It checks inverted axes, dead zone, independent and
combined pedals, simultaneous digital input, release and disconnection. It uses a
temporary profile. This test does not measure real hardware latency or force feedback.
