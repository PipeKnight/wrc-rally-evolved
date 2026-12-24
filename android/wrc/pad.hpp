#pragma once
#include "ps2/system.hpp"
#include <algorithm>
#include <cstdint>

namespace mobile {
struct Pad {
    uint16_t buttons = 0;
    uint8_t steering = 128, left = 0, right = 0, brake = 0, gas = 0;

    // `touch`: the on-screen controls' pressure by button, 16 bytes.
    void publish(bool racing, const uint8_t *touch = nullptr) const {
        uint16_t pressed = buttons;
        if (touch) for (int bit = 0; bit < 16; ++bit) if (touch[bit]) pressed |= 1u << bit;
        auto pressure = [&](int bit, uint8_t analog) {
            if (touch) analog = std::max(analog, touch[bit]);
            if (buttons & (1u << bit)) analog = 255;
            if (analog) pressed |= 1u << bit;
            ps2::set_pad_pressure(bit, analog);
        };
        pressure(8, racing ? 0 : left);
        pressure(9, racing ? 0 : right);
        pressure(14, racing ? std::max(gas, right) : gas);
        pressure(15, racing ? std::max(brake, left) : brake);
        ps2::set_pad_buttons(pressed);
        ps2::set_pad_axis(2, steering);
    }
};
}
