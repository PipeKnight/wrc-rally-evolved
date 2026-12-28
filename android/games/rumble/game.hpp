// Rumble Racing for the shared app. See ../../app/README.md for what each entry means.
#pragma once
#include <array>
#include "app.hpp"

TRANSLATED(register_generated_code)

namespace mobile {
inline constexpr Program programs[] = {
    {"e3c2c19b5fdeeac9fb1f5a9b893346e7892e564796fa2f74fc40ae17a8ade594", TRANSLATION(register_generated_code)},     // SLUS_201.74, version 1.00
};
inline constexpr char tried[] = "SLUS-20174";
inline constexpr const char *files[] = {"GLBLDATA.PS2"};
inline constexpr std::array<Switch, 0> switches{};
#ifdef ORDERED_RENDERER
inline constexpr auto drawing = ordered_strip::TourStack;
#endif
// The desktop version's layout; RESET puts the car back on the track.
inline std::vector<gt3r::TouchBinding> buttons() {
    using B = gt3r::PadButton;
    return {{"drive.gas", B::Cross, "GAS"}, {"drive.brake", B::Square, "BRAKE"},
            {"drive.up", B::L1, "ITEM 1"}, {"drive.down", B::L2, "ITEM 2"},
            {"drive.handbrake", B::R2, "STUNT"}, {"drive.camera", B::Triangle, "CAM"},
            {"drive.look", B::R1, "BACK"}, {"drive.reverse", B::Select, "RESET"}};
}
inline void vectors() { VECTORS(register_mobile_vu); }
}
