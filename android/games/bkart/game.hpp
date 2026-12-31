// Bomberman Kart for the shared app. See ../../app/README.md for what each entry means.
#pragma once
#include <array>
#include "app.hpp"

TRANSLATED(register_generated_code)

namespace mobile {
inline constexpr Program programs[] = {
    {"39a5a12bde2be9f31588d10345495e6b2c409f9ec944b39aad95f8712986b09f", TRANSLATION(register_generated_code)},     // SLES_513.02, version 1.01
};
inline constexpr char tried[] = "SLES-51302";
inline constexpr const char *files[] = {"CDDATA0.DIG", "CDDATA1.DIG", "CDDATA2.DIG"};
inline constexpr std::array<Switch, 0> switches{};
#ifdef ORDERED_RENDERER
inline constexpr auto drawing = ordered_strip::TourStack;
#endif
// The game's Type A, as in the desktop version's README. It has no gears: their places take the item and the view.
inline std::vector<gt3r::TouchBinding> buttons() {
    using B = gt3r::PadButton;
    return {{"drive.gas", B::Cross, "GAS"}, {"drive.brake", B::Square, "BRAKE"},
            {"drive.up", B::L1, "ITEM"}, {"drive.down", B::R1, "", true},
            {"drive.handbrake", B::Circle, "DRIFT"}, {"drive.camera", B::Select, "CAM"},
            {"drive.look", B::L2, "REAR"}, {"drive.reverse", B::Triangle, "REV"}};
}
inline void vectors() { VECTORS(register_mobile_vu); }
}
