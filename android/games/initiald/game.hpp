// Initial D: Special Stage for the shared app. See ../../app/README.md for what each entry means.
#pragma once
#include <array>
#include "app.hpp"

TRANSLATED(register_generated_code)

namespace mobile {
inline constexpr Program programs[] = {
    {"af2ae3185348cd6824f4f18e1c292f7a7cd51419e9ca897a2796799bb100f2c9", TRANSLATION(register_generated_code)},     // SLPM_652.68, version 1.01
};
inline constexpr char tried[] = "SLPM-65268";
inline constexpr const char *files[] = {"CDVD/DATA/MODEL/CAR.AFS", "CDVD/DATA/MANGAV/MG_KOMAS.AFS"};
inline constexpr Switch switches[] = {{"PS2_FRAME_DROP_SINGLE", "1"}};      // the finished picture is copied into the one buffer that is shown (frame_drop.hpp)
#ifdef ORDERED_RENDERER
inline constexpr auto drawing = ordered_strip::TourStack;
#endif
// The buttons of the desktop version's keys. L2, Triangle and Circle are not known to do anything in a race.
inline std::vector<gt3r::TouchBinding> buttons() {
    using B = gt3r::PadButton;
    return {{"drive.gas", B::Cross, "GAS"}, {"drive.brake", B::Square, "BRAKE"},
            {"drive.up", B::R1, "UP"}, {"drive.down", B::L1, "DOWN"},
            {"drive.handbrake", B::L2, "", true}, {"drive.camera", B::R2, "CAM"},
            {"drive.look", B::Triangle, "", true}, {"drive.reverse", B::Circle, "", true}};
}
inline void vectors() { VECTORS(register_mobile_vu); }
}
