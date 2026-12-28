// Wangan Midnight for the shared app. See ../../app/README.md for what each entry means.
#pragma once
#include "app.hpp"

TRANSLATED(register_generated_code)

namespace mobile {
inline constexpr Program programs[] = {
    {"83b38461cea7750f4fc9952cc72514d944319a342b8d70ec67caf28d6a8afe9c", TRANSLATION(register_generated_code)},     // the DVD copy that the tests use
    {"85803eb5a14fff3647745f7ffb61120743bbd68d55c1390ff6d71c5962ed3e4f", TRANSLATION(register_generated_code)},     // that copy with its two changed words of the disc library undone
};
inline constexpr char tried[] = "SLPS-20185";
inline constexpr const char *files[] = {"CDDATA.LOC", "CDDATA.000", "MOV/WAN.PSS"};
inline constexpr Switch switches[] = {{"PS2_DISC_TYPE", "cd"}};    // the game came on a CD and accepts nothing else (disc-type.patch)
#ifdef ORDERED_RENDERER
inline constexpr auto drawing = ordered_strip::TourStack;
#endif
// The names of the desktop version's keys. L2 and R2 do nothing in a battle.
inline std::vector<gt3r::TouchBinding> buttons() {
    using B = gt3r::PadButton;
    return {{"drive.gas", B::Cross, "GAS"}, {"drive.brake", B::Square, "BRAKE"},
            {"drive.up", B::R1, "UP"}, {"drive.down", B::L1, "DOWN"},
            {"drive.handbrake", B::R2, "", true}, {"drive.camera", B::Triangle, "CAM"},
            {"drive.look", B::L2, "", true}, {"drive.reverse", B::Circle, "REV"}};
}
inline void vectors() { VECTORS(register_mobile_vu); }
}
