// Tokyo Xtreme Racer Drift for the shared app. See ../../app/README.md for what each entry means.
#pragma once
#include <array>
#include "app.hpp"

TRANSLATED(register_generated_code)

namespace mobile {
inline constexpr Program programs[] = {
    {"782fefdf1349a939d05345b7c1745d1a435fd2a3c7d9aea0205b94f0657edc1c", TRANSLATION(register_generated_code)},     // SLUS_212.36
};
inline constexpr char tried[] = "SLUS-21236";
inline constexpr const char *files[] = {"BUILD.DAT", "MOV/MV1/KAIDO_OP.PSS"};
inline constexpr std::array<Switch, 0> switches{};
#ifdef ORDERED_RENDERER
inline constexpr auto drawing = ordered_strip::TourStack;
#endif
// The buttons of the desktop version's keys (driving-keys.patch there). L2, the passing lights, and L3, the lights, have no button.
inline std::vector<gt3r::TouchBinding> buttons() {
    using B = gt3r::PadButton;
    return {{"drive.gas", B::Cross, "GAS"}, {"drive.brake", B::Square, "BRAKE"},
            {"drive.up", B::R1, "UP"}, {"drive.down", B::L1, "DOWN"},
            {"drive.handbrake", B::R2, "HAND"}, {"drive.camera", B::Triangle, "CAM"},
            {"drive.look", B::R3, "REAR"}, {"drive.reverse", B::Circle, "REV"}};
}
inline void vectors() { VECTORS(register_mobile_vu); }
}
