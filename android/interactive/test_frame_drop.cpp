// Which pictures may be left out, and when two half-height fields may be mixed. c++ -std=c++20 test_frame_drop.cpp && ./a.out
#include "frame_drop.hpp"

static int bad = 0;
#define CHECK(x) do { if (!(x)) { ++bad; std::printf("line %d: %s\n", __LINE__, #x); } } while (0)

int main() {
    using namespace frame_drop;
    margin = -5000;                                     // the game is late all the time
    // Two buffers in turn, 0 and 70; 2 draws in each picture.
    configure(1);
    unsigned out = 0;
    for (unsigned f = 0; f < 20; ++f) {
        const unsigned draws = f & 1 ? 0 : 70;
        const bool left = skip(draws) && skip(draws);
        out += left;
        const bool good = present(f, draws, 3);
        CHECK(good == !left);
        CHECK(!left || !mix());                         // the picture after a hole is shown alone
    }
    CHECK(out > 5 && dropped > 5);
    margin = 20000;                                     // on time again: a second later the fields are mixed as before
    unsigned alone_for = 0;
    for (unsigned f = 20; f < 120; ++f) {
        skip(f & 1 ? 0 : 70);
        present(f, f & 1 ? 0 : 70, 1);
        alone_for += !mix();
    }
    CHECK(mix() && alone_for >= 58 && alone_for <= 62);

    // One buffer that every finished picture is copied into (Initial D, WRC: Rally Evolved).
    for (const char *on : {"0", "1"}) {
        setenv("PS2_FRAME_DROP_SINGLE", on, 1);
        shown = stale = touched = {}, regular = {}, dropped = pictures = 0, dropping = false, buffer = last = ~0u, margin = -5000;
        configure(1);
        unsigned wrong = 0;
        for (unsigned f = 0; f < 100; ++f) {
            const bool a = skip(0x70), b = skip(0x152), c = skip(0x70), copy = skip(0);
            wrong += a != c || copy != a || (b && !a);
            present(f, 0, 3);
        }
        CHECK(*on == '1' ? dropped > 20 : dropped == 0);
        CHECK(*on == '1' ? !wrong : wrong <= kStill + 1);       // without the switch: a short stop at most, never a screen that stands still
        std::printf("one buffer, switch %s: left out %llu of %llu\n", on, (unsigned long long)dropped, (unsigned long long)pictures);
    }
    std::printf(bad ? "%d WRONG\n" : "frame drop: all right\n", bad);
    return bad != 0;
}
