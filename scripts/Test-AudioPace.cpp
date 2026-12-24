// Compile as C++17 with host/stretch.cpp and the host include directory.
// Simulate PAL producer and callback timing without opening an audio device.
#include "stretch.hpp"
#include <cstdint>
#include <cstdio>
#include <vector>

using namespace ps2sound;

static PipeStats replay(int interval, int block, int phase, bool stalls, bool automatic) {
    PipeConfig config;
    config.max_ratio = automatic ? 8.0 : 5.0;
    SoundPipe pipe(config);
    if (automatic) pipe.enable_scale_recovery();

    std::vector<int> events;
    int tick = 0;
    for (int i = 0; i < 211; ++i) {
        int delay = interval;
        if (stalls) {
            // The long frames from Hockenheim, rounded to milliseconds.
            if (i == 120) delay = 153;
            if (i == 121) delay = 273;
            if (i == 130) delay = 151;
        }
        tick += delay * (kRate / 1000);
        events.push_back(tick);
    }
    const std::int16_t silent[(kRate / 50) * 2] = {};
    std::int16_t output[1024 * 2] = {};
    std::size_t next = 0;
    for (int t = phase * block / 8; t < tick; t += block) {
        while (next < events.size() && events[next] <= t) {
            const double now = events[next++] / double(kRate);
            pipe.push(silent, kRate / 50, now);
            pipe.frame(now);
        }
        if (next >= 6) pipe.render(output, block, t / double(kRate));
    }
    return pipe.stats();
}

int main() {
    int passed = 0;
    for (int interval : {25, 30, 35}) {
        for (int block : {256, 512, 1024}) {
            for (int phase = 0; phase < 8; ++phase) {
                const auto run = replay(interval, block, phase, true, true);
                const auto fixed = replay(interval, block, phase, true, false);
                const auto smooth = replay(interval, block, phase, false, true);
                const auto baseline = replay(interval, block, phase, false, false);
                if (!run.played || run.dry || run.dropped || run.silence ||
                    run.slowest < 0.125 || fixed.slowest < 0.2 ||
                    smooth.played != baseline.played || smooth.stretched != baseline.stretched ||
                    smooth.dry || smooth.dropped) {
                    std::fprintf(stderr, "Failed %d ms, %d samples, phase %d\n", interval, block, phase);
                    return 1;
                }
                ++passed;
            }
        }
    }
    std::printf("%d callback schedules passed\n", passed);
}
