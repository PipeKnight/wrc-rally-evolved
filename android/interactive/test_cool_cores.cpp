// clang++ -std=c++20 test_cool_cores.cpp -lpthread && ./a.out        (Linux: reads and sets the cores of this process)
#include "cool_cores.hpp"
#include <thread>

int main() {
    int bad = 0;
    const auto is = [&](const char *what, std::vector<int> strength, unsigned want) {
        const unsigned got = cool_cores::choose(strength);
        if (got != want) ++bad, std::printf("%s: %#x, not %#x\n", what, got, want);
    };
    is("one strongest, four strong, three small", {325, 325, 325, 800, 800, 800, 800, 1024}, 0x7F);      // the shape of a Snapdragon 8 Gen 2
    is("two strongest, six strong", {760, 760, 760, 760, 760, 760, 1024, 1024}, 0x3F);                   // of a Snapdragon 8 Elite
    is("four small, four strong", {380, 380, 380, 380, 1024, 1024, 1024, 1024}, 0);
    is("six small, two strong", {380, 380, 380, 380, 380, 380, 1024, 1024}, 0);
    is("two strong ones are not enough", {380, 380, 380, 380, 380, 800, 800, 1024}, 0);
    is("all the same", {1024, 1024, 1024, 1024}, 0);
    is("a core that cannot be read", {325, 0, 800, 800, 800, 1024}, 0);
    is("nothing known", {}, 0);
    if (const unsigned mask = cool_cores::keep()) {
        cpu_set_t set;
        std::thread([&] { sched_getaffinity(0, sizeof set, &set); }).join();
        for (int c = 0; c < 32; ++c) if (bool(CPU_ISSET(c, &set)) && !(mask >> c & 1u)) ++bad, std::printf("a new thread may use core %d\n", c);
        std::printf("this machine: %#x, a new thread keeps to it\n", mask);
    } else std::printf("this machine: nothing to change\n");
    std::printf(bad ? "%d faults\n" : "all right\n", bad);
    return bad != 0;
}
