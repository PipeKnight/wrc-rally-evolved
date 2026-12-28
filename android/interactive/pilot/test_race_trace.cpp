// Synthetic RAM only. Exercise the same writer as the Android TEST app.
#include "race_trace.hpp"
#include <cassert>
#include <filesystem>

int main(int argc, char **argv) {
    assert(argc == 2);
    std::vector<std::uint8_t> ram(32u << 20);
    const auto path = (std::filesystem::path(argv[1]) / "test-clock.bin").string();
    for (int race : {0, 50, 60}) {                          // DTM, or Clio at the field rate of the European or American disc
        const bool dtm = !race;
        const long checkpoint = dtm ? 8000 : 7100, car = dtm ? 0x005B2CE0 : 0x005A78E0;
        const long first = dtm ? 8700 : 7700, hz = dtm ? 50 : race, end = first + 60 * hz;
        RaceTrace bad;
        assert(!bad.start(checkpoint - 1, car, hz, 60, end));
        assert(!bad.start(checkpoint, car, hz, 60, end - 1));
        assert(!bad.start(checkpoint, car, hz, 15, end));
        assert(bad.start(checkpoint, car, hz, 60, end));
        bad.observe(first + 1, ram.data());
        assert(!bad.finish(path));
        RaceTrace trace;
        assert(trace.start(checkpoint, car, hz, 60, end + hz));
        const int timers[][3] = {{0x0055ae04, 0x0055d3a8, 0x0055d3f4}, {0x00510480, 0x005104b8, 0x0152be5c}};
        for (long f = first - 1; f <= end + 1; ++f) {
            const float t = float(f - first) / hz;
            for (auto address : timers[dtm ? 1 : 0]) std::memcpy(&ram[address], &t, 4);
            std::memcpy(&ram[car + 48], &t, 4);
            trace.observe(f, ram.data());
            trace.input(f, 140, 80);
        }
        const auto ns = trace.finish(path);
        assert(ns > 0 && std::filesystem::file_size(path) == 8 + 40u * std::size_t(end - first + 1));
        std::ifstream in(path, std::ios::binary);
        char magic[8];
        in.read(magic, 8);
        assert(!std::memcmp(magic, "TOCACLK1", 8));
        for (long f = first; f <= end; ++f) {
            std::int64_t wall;
            std::uint32_t field, input[2];
            float words[5];
            in.read(reinterpret_cast<char *>(&wall), 8);
            in.read(reinterpret_cast<char *>(&field), 4);
            in.read(reinterpret_cast<char *>(words), 20);
            in.read(reinterpret_cast<char *>(input), 8);
            assert(in && field == f && (f != end || wall == ns));
            for (int i = 0; i < 4; ++i) assert(words[i] == float(f - first) / hz);
            assert(words[4] == 0 && input[0] == (f == end ? 256u : 140u) && input[1] == (f == end ? 256u : 80u));
        }
        in.close();
        std::filesystem::remove(path);
    }
}
