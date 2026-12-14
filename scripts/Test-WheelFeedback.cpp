// Standalone test. No SDL device or game image required.
#include "wheel_usb.hpp"
#include <cstdio>
#include <cstdlib>

int main() {
    using namespace ps2::wheel_usb;
    ps2::os::set_env("PS2_PAD_PROFILE", "wheel");
    ps2::os::set_env("PS2_WHEEL_FFB", "trace");
    int count = 0;
    auto check = [&](bool ok) {
        ++count;
        if (!ok) {
            std::fprintf(stderr, "wheel feedback check %d failed\n", count);
            std::exit(1);
        }
    };
    check(parse("trace") == -1);
    check(parse("1") == 1 && parse("20") == 20);
    for (auto invalid : {"", "-1", "0", "01", "21", "80", "100", "5%", " 5", "+5"})
        check(!parse(invalid));
    check(report(axes(511, 0, 0)) == Report{255, 1, 0, 255, 8, 255, 255});
    check(report(axes(1023, 128, 255)) == Report{255, 3, 0, 255, 8, 127, 0});
    Mixer mix;
    auto send = [&](Report packet) { return mix.apply(packet.data()); };
    check(send({0x11, 8, 246, 128}) == 118);
    check(send({0x11, 8, 6, 128}) == -121);
    check(send({0x11, 8, 127, 128}) == 0);
    check(send({0x11, 8, 128, 128}) == 0);
    check(send({0x40, 8, 0, 255}) == 0);
    check(send({0x42}) == 127);
    check(send({0x11, 0, 255}) == 127);
    check(send({0x1c, 8, 0}) == 0);
    check(send({0x43}) == -127);
    check(send({0x11, 0xff, 255}) == 0);
    check(send({0xf3}) == 0);
    auto s = sample(100, 127);
    check(demand(s, 100, 20, false) == 6553);
    check(demand(s, 100, 20, true) == -6553);
    check(demand(s, 99, 20, false) == 0);
    check(demand(s, 301, 20, false) == 0);
    check(demand(s, 100, -1, false) == 0);
    check(demand(0, 100, 20, false) == 0);
    check(demand(s, 100, 21, false) == 0);
    std::uint32_t regs[24]{};
    Byte ram[2048]{};
    Controller c{regs, ram, sizeof ram};
    check(!c.valid(0xffffffffu, 7) && !c.valid(2045, 4) && !c.valid(0, 8));
    regs[1] = 0x84;
    regs[6] = 0x100;
    c.frame = 99;
    c.tick(36864);
    check(c.read(21) == 0x10101);
    c.write(21, 16);
    c.put(0x200, 2 << 7 | 1 << 11);
    c.put(0x204, 0x310);
    c.put(0x208, 0x300);
    c.put(0x304, 0x400);
    c.put(0x308, 0x310);
    c.put(0x30c, 0x406);
    c.put(0x400, 0x80f60811);
    c.walk(0x200);
    check(c.done == 0x300 && c.get(0x304) == 0 && !output);
    c.frame += 10001;
    std::uint32_t len = 7;
    c.transfer(1, 2, ram + 0x500, len);
    check(ready && ram[0x505] == 255);
    c.transfer(2, 1, ram + 0x400, len);
    check((output.load() & 255) == 245);
    len = 8;
    ram[0x402] = 6;
    ram[0x407] = 255;
    c.transfer(2, 1, ram + 0x400, len);
    check((output.load() & 255) == 6);
    ram[0x400] = 0xf3;
    c.transfer(2, 1, ram + 0x400, len);
    check(!output && !ready);
    c.transfer(1, 2, ram + 0x500, len);
    check(!ready);
    c.frame += 10001;
    c.transfer(1, 2, ram + 0x500, len);
    check(ready);
    auto old = generation.load();
    c.write(2, 1);
    check(generation != old && !ready && !output);
    std::printf("%d wheel feedback checks passed\n", count);
}
