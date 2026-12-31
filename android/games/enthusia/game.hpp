// Enthusia Professional Racing for the shared app. See ../../app/README.md for what each entry means.
#pragma once
#include <array>
#include "app.hpp"

TRANSLATED(register_generated_code)
TRANSLATED(register_generated_code_europe)

namespace mobile {
inline constexpr Program programs[] = {
    {"e3496cc796be89e70b891a0e41a2351f4f59b77af273df35c4548a0cbd204815", TRANSLATION(register_generated_code)},             // SLUS_209.67, version 1.01
    {"4883a5d7828a0d9c7061eccaa71a102a69ea1fcf6824e593916670eba7a7bfea", TRANSLATION(register_generated_code_europe)},      // SLES_531.25, version 1.01
};
inline constexpr char tried[] = "SLUS-20967 and SLES-53125";
inline constexpr const char *files[] = {"IRX/IRX/LGDEVW.IRX", "IRX/IRX/USBHANDL.IRX", "IRX/IRX/SDDRVIOP.IRX"};       // the archive's folder differs from edition to edition
// The game looks at a depth value of an older picture in every picture (late-depth.patch), as Rumble Racing does.
// It copies the finished picture into the one buffer that is shown (frame_drop.hpp), so pictures can only be left out with the second switch.
inline constexpr std::array switches{Switch{"PS2_FRAME_DROP_BEHIND", "1"}, Switch{"PS2_FRAME_DROP_SINGLE", "1"}};
#ifdef ORDERED_RENDERER
inline constexpr auto drawing = ordered_strip::TourStack;
#endif
// The buttons of the desktop version's keys. L1 is the clutch and has no button; Circle changes the display.
inline std::vector<gt3r::TouchBinding> buttons() {
    using B = gt3r::PadButton;
    return {{"drive.gas", B::Cross, "GAS"}, {"drive.brake", B::Square, "BRAKE"},
            {"drive.up", B::R2, "UP"}, {"drive.down", B::L2, "DOWN"},
            {"drive.handbrake", B::R1, "HAND"}, {"drive.camera", B::Triangle, "CAM"},
            {"drive.look", B::Circle, "INFO"}, {"drive.reverse", B::L1, "", true}};
}
inline void vectors() { VECTORS(register_mobile_vu); }
}
