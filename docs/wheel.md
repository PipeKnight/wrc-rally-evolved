# Steering wheel and pedals

The optional **Wheel and pedals** layout reads raw SDL2 joystick axes on Windows and Linux.
It feeds a DualShock 2 on port 1. Steering uses the left stick. Gas and brake press Cross
and Square with pressure. The car answers to 16 to 80 of 255 on the accelerator and 16 to 112
on the brake, so the travel of the pedals is spread over that part. The game can apply its own steering assist. Keep the original in-game pad bindings for this mapping.

## Windows portable launcher

Double-click the EXE without arguments. Paste the full ISO path or click
**Browse**, then select **Wheel and pedals** and press F6 in the game.
The previous ISO is offered on later launches. For a diagnostic run, choose **Wheel and
pedals + USB trace (no force)**. Both choices keep the motor off. Calibration
is saved separately from the launch choice. The classic layout is the
default button. Explicit command-line options, an existing PS2_PAD_PROFILE
override and Easy Setup skip this dialog.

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

For optional USB force feedback in v0.2.6, see the section below.
Physical hardware compatibility still needs confirmation. When reporting results, include
the game and version, OS, wheel model, pedal connection, whether centering and both pedal
ranges work, and whether calibration survives a restart.

## Repeating the input test

Build the patched backend target `ps2padtest`. Run it three times with `PS2_PAD_PROFILE`
set to `classic`, `racing-triggers` and `wheel`, and the last two again with `PS2_PAD_PEDAL_RANGE=16-80,16-112`. Keep physical gamepads idle.
The wheel suite attaches virtual SDL steering and pedal devices, steps through calibration
and reads the guest pad protocol. It checks inverted axes, dead zone, independent and
combined pedals, simultaneous digital input, release and disconnection. It uses a
temporary profile. This test does not measure real hardware latency or force feedback.

## Optional force feedback

The normal wheel layout still works without USB emulation. No force is sent by default. This is a first
implementation for physical testing. I have not verified direction or strength on a
real wheel base.

In RecompLauncher use **Controller layout**. The portable Windows launcher
has the same choices. **USB trace** sets the diagnostic mode for one run.
Only after completing the checks below, select **Wheel + force feedback**
to allow F7 to arm the motor at 1%. The command-line equivalents are
`--controller-layout wheel-trace` and `--controller-layout wheel-ffb`.
These options also work on Linux. Changing modes requires a restart.

1. Calibrate steering and both pedals with F6 as described above. Verify the input-only
   layout first. Use the keyboard in menus and keep the wheel centered.
2. Start the new build with the same wheel profile and `PS2_WHEEL_FFB=trace`. This
   connects a virtual Logitech Driving Force on PS2 USB port 1. It logs game output
   without opening a haptic device. Check the game log for `[wheel-usb]` and `FX`.
   The startup sweep should read `blocked`. During a stage, turn left and right and
   look for new signed levels. If nothing follows the sweep, report the log first.
3. To try the motor, exit the game. Limit torque in the wheel manufacturer's software,
   keep the emergency stop accessible and start at the lowest setting. The percentage
   controls the requested effect level. It does not specify torque in Nm.
4. Set `PS2_WHEEL_FFB=1` before restarting. In a stage, center the wheel, release both
   pedals, focus the window and press **F7**. The title shows the requested level.
   Turn slightly. If the wheel pulls away from center, press F7 to disarm and stop
   testing. Set `PS2_WHEEL_FFB_INVERT=1` before restarting to reverse the sign.
   Never change direction while the motor is active.
5. Press **F7** again to stop output. Loss of focus, calibration, device changes,
   Start, quick load and USB reset also disarm the motor. Resume with F7. A driver
   failure leaves the pad path available. Check the log for `[wheel]`.

For the portable Windows executable, run both commands in the same PowerShell window.

```powershell
$env:PS2_WHEEL_FFB = 'trace'
.\WrcRecomp-Windows-x64.exe --controller-layout wheel
```

On Linux, prefix the existing launch command with `PS2_WHEEL_FFB=trace` and pass
`--controller-layout wheel`. Only `trace` and integer percentages from 1 to 20
are accepted. Clear the variable or set it to `0` to restore input-only operation.
Keep this setting local to the game session.

### What the game controls

The pad path stays active for driving and menus. The USB device also receives steering
and pedal positions. The IOP processes the game's own USB transfer lists and decodes
the signed level of constant and variable Logitech forces, including slot play and
stop commands. The SDL host sends a short constant effect only to the calibrated
steering device. Separate pedals cannot be selected as the force target by pedal
movement. The driver must support SDL2 constant force. No vibration fallback,
automatic spring, friction, damper, clutch or H-pattern shifter is implemented.

The first ten seconds of USB polling after reset or stop-all are muted. Arming
ignores earlier commands. An effect lasts 80 ms and the host stops refreshing
a command after 200 ms without a new one. Games that only send changes may lose
sustained force. Test results on real hardware are still needed.

Design references include the [GT5 Recomp wheel command and host split](https://github.com/MormonFTP-hub/gt5-recomp/blob/main/GT5/patches/ps3recomp.patch)
and the [PCSX2 Driving Force protocol](https://github.com/PCSX2/pcsx2/blob/master/pcsx2/USB/usb-pad/usb-pad-ff.cpp).
The PS2 transfer handling and SDL2 output here are specific to this backend.

### WRC test results

On SCES-53247, a trace with simulated steering on SS1 recorded 39 startup
packets and 27 subsequent variable-force commands. The values included -84,
0 and +87 on a scale of -127 to +127. The initial sweep requested +118 and
-121. All startup packets were blocked. WRC sends seven command bytes in an
eight-byte transfer. The host accepts both lengths. The virtual wheel changed
the direction of force at the start line and with the pad accelerator held.
USB throttle alone left the car stationary. Keep the pad bindings enabled.

The result confirms steering-dependent commands. It does not establish road
texture, impact effects, physical direction, device latency or a particular
wheel model. The real-device check should cover those separately. A short
run of the final build rechecked the muted startup sequence.

### Repeating the feedback tests

With a patched backend in `$b`, a C++20 compiler and the project root as the
working directory, run the following in PowerShell. Adjust the SDL2 header directory
if using a system installation. Neither test sends force to hardware.

```powershell
clang++ -std=c++20 "-I$b/runtime/include" "-I$b/runtime/src/iop" scripts/Test-WheelFeedback.cpp -o local/test-feedback.exe
.\local\test-feedback.exe
clang++ -std=c++20 "-I$b/runtime/include" "-I$b/host" "-I$b/third_party/sdl2/include/SDL2" scripts/Test-WheelMotor.cpp -o local/test-motor.exe
.\local\test-motor.exe
.\local\test-motor.exe 1
```

The second motor run checks the launcher's 1% setting. It tests a simulated
driver, including the F7 safety checks, a stale packet, zero demand and a fresh
effect. At this setting full positive demand sends 327 on the SDL signed
16-bit scale. The test cannot measure physical torque at the rim.

### Virtual driving check

Monte Carlo SS1 received steering samples 511, 551, 467 and 511. The
game requested levels +87, -84 and zero for the three changes. The test
also sent partial and full throttle, braking and release. A recovery
occurred during braking, so that run cannot measure stopping distance.
An earlier braking test stayed on the road and slowed from 40 to 11 mph
with visible brake lights. That second SS1 trace recorded +27, -28 and
zero after the 39 muted startup packets.

### If the wheel steers but has no resistance

A player confirmed steering, calibration and pedal input on a MOZA R12 with Simagic DC2 pedals. Physical force output remains unconfirmed. Keep the driver at a low torque limit. F6 calibrates input. F7 toggles output only in the force feedback layout. A fresh F7 press is required after focus loss, device changes or pausing.

| Window title in v0.2.9 | What to check |
| --- | --- |
| Input only or USB trace only | Exit and choose the force feedback layout. |
| Waiting for game | Enter a stage and wait for the startup sweep to end before pressing F7. |
| Center wheel or release pedals | Return controls to neutral and retry F7. If this persists, recalibrate with F6. |
| Driver error | Look for the first `[wheel] Force feedback unavailable` line in the latest runner stderr log under `logs`. Share just that line with personal paths removed. |
| Waiting for effect or zero force | The motor is armed. The game has no recent effect or is requesting zero. Check while moving through a turn. |
| Sending force | The host is requesting an effect. This cannot verify physical torque. If the wheel stays limp, report the title and driver version. |

### Scope of the virtual tests

The Windows QA runner attached a virtual SDL2 steering device and a separate
two-axis pedal device inside the test process. The test supplied calibration,
substituted focus for the hidden window and used trace mode. No system
wheel driver was installed and the host motor stayed off. The signed levels
are game commands, not physical torque or a vendor compatibility rating.
A physical test must confirm discovery, calibration, direction, force level,
loss of focus and reconnect behavior on the actual driver.

### Windows startup diagnostics

The first setup runs up to 15,000 guest frames on supported Monte Carlo
profiles. Keep the setup window open. The launcher reports progress while
it waits for compiler jobs. If setup cannot warm both caches it leaves live
compilation available and retries the warm-up on a later launch.

A failed Windows setup or regular play invocation writes the most recent
error to `logs/last-launch-error.txt` under the selected data directory.
The default is `WrcRecompData` beside the portable EXE. The warm-up log
is `easy-setup-warmup.log` under the game's cache directory. If launch
fails, record the version, whether you used Easy Setup or the portable
EXE, and whether the same ISO starts in classic mode. Remove personal
paths before sharing logs. Direct launch expects a prepared runner.
