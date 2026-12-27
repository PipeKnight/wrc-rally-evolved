// The setting "keep off the fastest core": the game's threads run on every core except the strongest ones, which need the most power.
// Call cool_cores::keep() in the game's thread before it starts the others: new threads take over the cores of the one that starts them.
// Off by default. Whether it helps is measured in android/toca-release-2026-12-26.md ("The heat").
#pragma once
#include <cstdio>
#include <sched.h>
#include <vector>

namespace cool_cores {
// The cores to use, one bit each; 0: leave everything to the system. `strength` holds what Linux says each core can do (cpu_capacity,
// 1024 for the strongest), 0 where it cannot be read. The clock would not do: the small cores of a Snapdragon 8 Gen 2 reach 63 % of the highest one.
// Without at least three other fast cores the game's three threads would share cores, so then nothing changes. Fast: at least half as strong as the strongest.
inline unsigned choose(const std::vector<int> &strength) {
    int top = 0;
    for (const int k : strength) {
        if (k <= 0) return 0;
        if (k > top) top = k;
    }
    unsigned mask = 0, fast = 0;
    for (size_t c = 0; c < strength.size() && c < 32; ++c)
        if (strength[c] < top) mask |= 1u << c, fast += strength[c] * 2 >= top;
    return fast >= 3 ? mask : 0;
}
// The mask that is set, or 0 when nothing was changed.
inline unsigned keep() {
    std::vector<int> strength;
    for (int c = 0; c < 32; ++c) {
        char name[80];
        std::snprintf(name, sizeof name, "/sys/devices/system/cpu/cpu%d/cpu_capacity", c);
        std::FILE *f = std::fopen(name, "r");
        if (!f) break;
        int k = 0;
        if (std::fscanf(f, "%d", &k) != 1) k = 0;
        std::fclose(f);
        strength.push_back(k);
    }
    const unsigned mask = choose(strength);
    if (!mask) return 0;
    cpu_set_t set;
    CPU_ZERO(&set);
    for (int c = 0; c < 32; ++c) if (mask >> c & 1u) CPU_SET(c, &set);
    return sched_setaffinity(0, sizeof set, &set) ? 0 : mask;
}
}
