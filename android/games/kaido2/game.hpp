// Kaido Racer (Kaido Battle 2) for the shared app. See ../../app/README.md for what each entry means.
#pragma once
#include <array>
#include "app.hpp"

TRANSLATED(register_generated_code)

namespace mobile {
inline constexpr Program programs[] = {
    {"1338416f75356e455a2add4e0712753695eb125f8fd8b7495a5dc8c32ad06094", TRANSLATION(register_generated_code)},     // SLES_531.91, version 1.02
};
inline constexpr char tried[] = "SLES-53191";
inline constexpr const char *files[] = {"BUILD.DAT", "MOV/MV1/OPMOV.PSS", "MOV/MV1/STAFF.PSS"};
inline constexpr std::array<Switch, 0> switches{};
#ifdef ORDERED_RENDERER
inline constexpr auto drawing = ordered_strip::TourStack;
#endif
// The buttons of the desktop version's keys. L2 is not known to do anything in a race.
inline std::vector<gt3r::TouchBinding> buttons() {
    using B = gt3r::PadButton;
    return {{"drive.gas", B::Cross, "GAS"}, {"drive.brake", B::Square, "BRAKE"},
            {"drive.up", B::R1, "UP"}, {"drive.down", B::L1, "DOWN"},
            {"drive.handbrake", B::R2, "HAND"}, {"drive.camera", B::Triangle, "CAM"},
            {"drive.look", B::R3, "REAR"}, {"drive.reverse", B::Circle, "REV"}};
}
inline void vectors() { VECTORS(register_mobile_vu); }
}
