// Exercise the actual SIO2 reply, including the active-low digital mask.
#include "pad.hpp"
#include "iop/sio2.hpp"
#include <cstdio>
#include <stdexcept>
#include <vector>

using Bytes = std::vector<uint8_t>;
Bytes exchange(Bytes command) {
    namespace sio = ps2::iop::sio2;
    const uint32_t n = command.size();
    sio::write(0x1F808268, 12);
    sio::write(0x1F808200, (n << 8) | (n << 18));
    for (auto byte : command) sio::write(0x1F808260, byte);
    for (auto &byte : command) byte = sio::read(0x1F808264);
    return command;
}

int main() {
    ps2::iop::sio2::reset();
    ps2::set_pad_connected(0, true);
    ps2::latch_pads_now();
    exchange({1, 0x43, 0, 1, 0, 0, 0, 0, 0});
    exchange({1, 0x44, 0, 1, 3, 0, 0, 0, 0});
    exchange({1, 0x4F, 0, 255, 255, 3, 0, 0, 0});
    exchange({1, 0x43, 0, 0, 90, 90, 90, 90, 90});
    for (bool racing : {false, true}) {
        auto check = [racing](mobile::Pad pad, uint16_t buttons, int cross, int square, int l2, int r2) {
            pad.publish(racing);
            ps2::latch_pads_now();
            Bytes query(21);
            query[0] = 1;
            query[1] = 0x42;
            auto a = exchange(query);
            if (a[1] != 0x79 || uint16_t(~(a[3] | (a[4] << 8))) != buttons || a[7] != pad.steering ||
                a[15] != cross || a[16] != square || a[19] != l2 || a[20] != r2)
                throw std::runtime_error("Android pad: unexpected SIO2 pressure reply");
        };
        check({0, 21, 64, 128}, racing ? 0xc000 : 0x300, racing ? 128 : 0, racing ? 64 : 0,
              racing ? 0 : 64, racing ? 0 : 128);
        check({0xc000, 245, 64, 128}, racing ? 0xc000 : 0xc300, 255, 255, racing ? 0 : 64, racing ? 0 : 128);
        check({0, 21, 255, 255}, racing ? 0xc000 : 0x300, racing ? 255 : 0, racing ? 255 : 0,
              racing ? 0 : 255, racing ? 0 : 255);
        check({0, 128, 0, 0, 41, 207}, 0xc000, 207, 41, 0, 0);
        check({}, 0, 0, 0, 0, 0);
        uint8_t touch[16]{};
        touch[4] = 255, touch[14] = 90, touch[15] = 7;
        mobile::Pad{}.publish(racing, touch);
        ps2::latch_pads_now();
        Bytes query(21);
        query[0] = 1;
        query[1] = 0x42;
        auto a = exchange(query);
        if (uint16_t(~(a[3] | (a[4] << 8))) != 0xc010 || a[15] != 90 || a[16] != 7)
            throw std::runtime_error("Android pad: unexpected touch reply");
        check({}, 0, 0, 0, 0, 0);
    }
    std::puts("SIO2: classic, racing triggers, touch, digital override and release passed");
}
