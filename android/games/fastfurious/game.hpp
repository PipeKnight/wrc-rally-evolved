// The Fast and the Furious for the shared app. See ../../app/README.md for what each entry means.
#pragma once
#include <array>
#include "app.hpp"

TRANSLATED(register_generated_code)

namespace mobile {
inline constexpr Program programs[] = {
    // This image starts with a loader that somebody added. The app starts the game itself, in Russian on a phone that speaks it.
    {"92442c71fd8331cecea9f31829ea5f834087a1eb324153d0199f7af3fd81ab92", nullptr, "NORG_ENG.00", "NORG_RUS.00"},
    {"a912805cf6a113d837e521aeaabc0a545d60fba2153e5eab3427044040ed807d", TRANSLATION(register_generated_code)},
    // Two other letters, both in the name of the index file: the same code. The original American disc is said to have this program; not tried.
    {"8ccd621cf9a4349e984f0d93a3350f06cccd5aa24eb63e245ecf3f708478b8a2", TRANSLATION(register_generated_code)},
};
inline constexpr char tried[] = "SLUS-21449";
inline constexpr const char *files[] = {"ARCHIVE.AR"};
// It shows one buffer only, as Enthusia does. The chip needs 30 ms and more for a race picture: leave one out as soon as the drawing is late.
inline constexpr std::array switches{Switch{"PS2_FRAME_DROP_BEHIND", "1"}, Switch{"PS2_FRAME_DROP_SINGLE", "1"}};
#ifdef ORDERED_RENDERER
inline constexpr auto drawing = ordered_strip::TourStack;
#endif
// The buttons of the desktop version's keys (driving-keys.patch there). Nobody has seen the gears change yet.
inline std::vector<gt3r::TouchBinding> buttons() {
    using B = gt3r::PadButton;
    return {{"drive.gas", B::Cross, "GAS"}, {"drive.brake", B::Square, "BRAKE"},
            {"drive.up", B::L2, "UP"}, {"drive.down", B::R2, "DOWN"},
            {"drive.handbrake", B::Circle, "HAND"}, {"drive.camera", B::L3, "CAM"},
            {"drive.look", B::Triangle, "REAR"}, {"drive.reverse", B::R1, "NOS"}};
}
inline void vectors() { VECTORS(register_mobile_vu); }
}
