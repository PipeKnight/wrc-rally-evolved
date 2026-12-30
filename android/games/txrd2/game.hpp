// Tokyo Xtreme Racer Drift 2 for the shared app. See ../../app/README.md for what each entry means.
#pragma once
#include <array>
#include "app.hpp"

TRANSLATED(register_generated_code)

namespace mobile {
inline constexpr Program programs[] = {
    // This image starts with a language selector that is marked as 50 Hz. The app starts the game itself, which is the American one at 60 Hz.
    {"bae94fc00fcfb24c8f18e6cc5e49a6d84153a6a10523cc7eed3ce27c397d692e", nullptr, "ENG.00", nullptr, "SLUS-21394"},
    {"c559022a5370abb98d580f1526207b5fb75f1247f08b6d2b724a310d1fd50856", TRANSLATION(register_generated_code)},     // SLUS_213.94
};
inline constexpr char tried[] = "SLUS-21394";
inline constexpr const char *files[] = {"BUILD.DAT", "BUILD.TOC", "MOV/MV0/00_OP.PSS"};
inline constexpr Switch switches[] = {
    {"PS2_FRAME_DROP_BEHIND", "1"},             // the chip needs about 24 ms for a race picture: leave one out as soon as the drawing is late
    {"PS2_TXRD2_FOLIAGE_GUARD", "1"},           // as on the desktop (trees.patch): trees and rails that reach behind the camera would lie over the road and the car
};
#ifdef ORDERED_RENDERER
inline constexpr auto drawing = ordered_strip::TourStack;
#endif
// The buttons of the desktop version's keys (driving-keys.patch there). L2, the passing lights, and L3 have no button.
inline std::vector<gt3r::TouchBinding> buttons() {
    using B = gt3r::PadButton;
    return {{"drive.gas", B::Cross, "GAS"}, {"drive.brake", B::Square, "BRAKE"},
            {"drive.up", B::R1, "UP"}, {"drive.down", B::L1, "DOWN"},
            {"drive.handbrake", B::R2, "HAND"}, {"drive.camera", B::Triangle, "CAM"},
            {"drive.look", B::R3, "REAR"}, {"drive.reverse", B::Circle, "REV"}};
}
inline void vectors() { VECTORS(register_mobile_vu); }
}
