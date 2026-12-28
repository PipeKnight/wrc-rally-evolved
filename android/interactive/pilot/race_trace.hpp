// Optional TEST-only capture for the two endurance grids in ../../toca_grid.py and the European Clio race (audit_clock.py).
// Collect in memory at pad latch. Do no file I/O until the driver stops.
#pragma once
#include <chrono>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>

class RaceTrace {
    // Little-endian Android arm64. The reader checks the layout, length and
    // every field against the independently measured HUD clock.
    struct Sample {
        std::int64_t ns;
        std::uint32_t field, timer[3];
        float x, z;
        std::uint32_t steer, gas;
    };
    static_assert(sizeof(Sample) == 40);
    std::vector<Sample> samples;
    long first = 0, end = 0, player = 0;
    bool invalid = false;

public:
    bool start(long checkpoint, long car, long hz, long seconds, long stop) {
        if (seconds != 60 && seconds != 1200) return false;
        if (checkpoint == 8000 && car == 0x005B2CE0 && hz == 50) first = 8700;
        else if (checkpoint == 7100 && car == 0x005A78E0 && (hz == 60 || hz == 50)) first = 7700;      // 50: the European disc
        else return false;
        if (stop < first + seconds * hz) return false;
        player = car;
        end = first + seconds * hz;
        samples.reserve(end - first + 1);
        return true;
    }

    void observe(long field, const std::uint8_t *ram) {
        if (field < first || field > end || !end || invalid) return;
        if (field != first + long(samples.size())) {
            invalid = true;
            return;
        }
        static constexpr unsigned dtm[] = {0x00510480, 0x005104b8, 0x0152be5c};
        static constexpr unsigned clio[] = {0x0055ae04, 0x0055d3a8, 0x0055d3f4};
        const auto *addresses = first == 8700 ? dtm : clio;
        auto &s = samples.emplace_back();
        const auto t = std::chrono::steady_clock::now().time_since_epoch();
        s.ns = std::chrono::duration_cast<std::chrono::nanoseconds>(t).count();
        s.field = std::uint32_t(field);
        for (int i = 0; i < 3; ++i) std::memcpy(&s.timer[i], ram + addresses[i], 4);
        std::memcpy(&s.x, ram + player + 48, 4);
        std::memcpy(&s.z, ram + player + 56, 4);
        s.steer = s.gas = 256; // The endpoint has no input in the measured interval.
    }

    void input(long field, unsigned steer, unsigned gas) {
        if (field < first || field >= end || invalid || samples.empty()) return;
        samples.back().steer = steer;
        samples.back().gas = gas;
    }

    // Include the last monotonic timestamp in logcat to detect stale files.
    long long finish(const std::string &path) const {
        if (!end || invalid || long(samples.size()) != end - first + 1) return 0;
        std::ofstream out(path, std::ios::binary);
        out.write("TOCACLK1", 8);
        out.write(reinterpret_cast<const char *>(samples.data()), samples.size() * sizeof(Sample));
        out.close();
        return out ? samples.back().ns : 0;
    }
};
