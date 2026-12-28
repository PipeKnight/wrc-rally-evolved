// Tokyo Xtreme Racer Zero for the shared app. See ../README.md for what each entry means.
#pragma once
#include "app.hpp"

TRANSLATED(register_generated_code)

namespace mobile {
inline constexpr Program programs[] = {
    // This image starts with a language selector. The app starts the game itself, in Russian on a phone that speaks it.
    {"bae94fc00fcfb24c8f18e6cc5e49a6d84153a6a10523cc7eed3ce27c397d692e", nullptr, "BOMBAND.ENG", "BOMBAND.RUS"},
    {"c5f73596ad8e22522c23d2b17a66a1c2d1fe66026b0f84e612326b15756226b1", TRANSLATION(register_generated_code)},
    // The Russian program: other texts from 0x265E24 on, the same code before that. The translation ends at 0x260000 and serves both.
    {"74508490db6d370c099c8b9b656019d06d08014f81b66bdead96b7c89ace4183", TRANSLATION(register_generated_code)},
};
inline constexpr char tried[] = "SLES-50115";
inline constexpr const char *files[] = {"CDDATA.LOC", "CDDATA.000", "MOV/NIGHT.PSS"};
inline constexpr Switch switches[] = {{"PS2_TXRZ_HUD", "1"}};      // text.patch
#ifdef ORDERED_RENDERER
inline constexpr auto drawing = ordered_strip::TourStack;
#endif
// The game's own names, as in the desktop version's keys (driving-keys.patch there). The high beam challenges a rival.
inline std::vector<gt3r::TouchBinding> buttons() {
    using B = gt3r::PadButton;
    return {{"drive.gas", B::Cross, "GAS"}, {"drive.brake", B::Square, "BRAKE"},
            {"drive.up", B::R1, "UP"}, {"drive.down", B::L1, "DOWN"},
            {"drive.handbrake", B::R2, "BEAM"}, {"drive.camera", B::Triangle, "CAM"},
            {"drive.look", B::L2, "REAR"}, {"drive.reverse", B::Circle, "REV"}};
}
inline void vectors() { VECTORS(register_mobile_vu); }
}
