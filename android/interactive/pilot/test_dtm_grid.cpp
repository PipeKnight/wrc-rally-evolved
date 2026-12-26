// Link against TOCA 2's prepared ps2runtime with vector-2.patch applied.
// Test the same in-memory loader as pilot.cpp, without running a game or writing a card.
#include "ps2/memory.hpp"
#include "ps2/system.hpp"
#include <cmath>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iterator>
#include <vector>

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    ps2::boot(0, {"SLES_526.38"});  // Register the IOP services before restoring the machine.
    ps2::set_pad_connected(0, true);
    for (int i = 1; i <= 2; ++i) {
        std::ifstream file(argv[i], std::ios::binary);
        std::vector<std::uint8_t> bytes((std::istreambuf_iterator<char>(file)), {});
        if (bytes.size() != (i == 1 ? 46245257u : 46244149u) || bytes[8] != 13 - i) return 3;
        if (ps2::load_state(bytes.data(), bytes.size()) != (i == 2)) return 4;
    }
    float pose[16];
    std::memcpy(pose, ps2::g_ram + 0x005B2CE0, sizeof pose);
    std::printf("DTM: field %llu, position %.3f %.3f, heading %.3f %.3f\n",
                static_cast<unsigned long long>(ps2::frames_run()), pose[12], pose[14], pose[8], pose[10]);
    // Independent field-8000 pose from the original Hockenheim run.
    return ps2::frames_run() == 8000 &&
           std::abs(pose[12] + 462.753906f) < .001f && std::abs(pose[14] + 281.67984f) < .001f &&
           std::abs(pose[8] + .430616319f) < .00001f && std::abs(pose[10] - .902524352f) < .00001f ? 0 : 5;
}
