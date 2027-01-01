// Racing Battle: C1 Grand Prix for the shared app. See ../../app/README.md for what each entry means.
#pragma once
#include <array>
#include "app.hpp"

TRANSLATED(register_generated_code)

namespace mobile {
inline constexpr Program programs[] = {
    {"b1ad3268c685d3c1a020506a1bf0009d886d7bc061c12a92b049e15d52befb87", TRANSLATION(register_generated_code)},     // SLPM_658.97, version 1.03
};
inline constexpr char tried[] = "SLPM-65897";
inline constexpr const char *files[] = {"BUILD.DAT", "MOV/MV1/00_OPMOV.PSS", "MOV/MV1/08_TTR02.PSS"};
// Where the game counts the free pixels of the sun: tools/disc.py of the desktop version (LATE_COUNT).
// It asks at the end of every picture and waits there for the drawing of the one before, so two fields never queue up: a picture is left out with one waiting.
inline constexpr Switch switches[] = {{"PS2_LATE_COUNT", "747190,747194,22AB34,22AAA0,229BF0,226910,226BF0"}, {"PS2_FRAME_DROP_BEHIND", "1"}};
#ifdef ORDERED_RENDERER
inline constexpr auto drawing = ordered_strip::TourStack;
#endif
// The buttons of the desktop version's keys. L2 is not known to do anything in a race.
inline std::vector<gt3r::TouchBinding> buttons() {
    using B = gt3r::PadButton;
    return {{"drive.gas", B::Cross, "GAS"}, {"drive.brake", B::Square, "BRAKE"},
            {"drive.up", B::R1, "UP"}, {"drive.down", B::L1, "DOWN"},
            {"drive.handbrake", B::R2, "HAND"}, {"drive.camera", B::R3, "CAM"},
            {"drive.look", B::Circle, "REAR"}, {"drive.reverse", B::L2, "", true}};
}
inline void vectors() { VECTORS(register_mobile_vu); }
}
