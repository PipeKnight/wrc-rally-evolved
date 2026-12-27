// Random PATH3 traffic through the runtime's gif.cpp, with the mask raised and dropped the way games do it: which bytes come out, in which
// order and in which messages, as one number. Build it once with the old gif.cpp and once with the new one; both must print the same.
// No game data. Linked without the rest of the runtime (vector-thread-test.sh): what is not called here stays unresolved.
#include "gs/gif.hpp"
#include "gs/queue.hpp"

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <vector>

namespace {
std::uint64_t g_sum = 1469598103934665603ull, g_messages = 0, g_bytes = 0;
void add(const void *data, std::size_t size) {
    for (std::size_t i = 0; i < size; ++i) g_sum = (g_sum ^ static_cast<const std::uint8_t *>(data)[i]) * 1099511628211ull;
}
}
namespace ps2::gs::queue {
Role g_test_role = Role::Vu;
Role &role() { return g_test_role; }
bool active() { return true; }
bool vu_active() { return true; }
void post(Type type, std::uint32_t arg0, std::uint32_t arg1, const void *data, std::uint32_t bytes) {
    const std::uint32_t head[4] = {static_cast<std::uint32_t>(type), arg0, arg1, bytes};
    add(head, sizeof head);
    if (bytes) add(data, bytes);
    ++g_messages, g_bytes += bytes;
}
}
namespace ps2::gs { struct TripTicket; bool trip_match(const std::uint8_t *, std::uint32_t, TripTicket &) { return false; } }
namespace ps2::vif { void flush(int) {} }

int main(int argc, char **argv) {
    std::mt19937_64 random(argc > 1 ? std::strtoull(argv[1], nullptr, 10) : 1);
    std::vector<std::uint8_t> stream;   // whole packets, cut anywhere when they are sent
    std::size_t sent = 0;
    unsigned held_steps = 0;
    for (int step = 0; step < 200000; ++step) {
        while (stream.size() - sent < 4096 * 16) {
            const std::uint64_t loops = random() % (random() % 8 ? 40 : 700), eop = random() % 3 != 0;
            const std::uint64_t tag[2] = {loops | (eop << 15) | (2ull << 58), random()};   // IMAGE data: NLOOP qwords
            stream.insert(stream.end(), reinterpret_cast<const std::uint8_t *>(tag), reinterpret_cast<const std::uint8_t *>(tag) + 16);
            for (std::uint64_t i = 0; i < loops * 2; ++i) {
                const std::uint64_t v = random();
                stream.insert(stream.end(), reinterpret_cast<const std::uint8_t *>(&v), reinterpret_cast<const std::uint8_t *>(&v) + 8);
            }
        }
        switch (random() % 10) {
        case 0: case 1: case 2: {
            const std::uint32_t qwc = 1 + random() % (random() % 4 ? 60 : 4000);
            ps2::gif::transfer(3, stream.data() + sent, qwc);
            sent += std::size_t(qwc) * 16;
            if (sent > (1u << 22)) stream.erase(stream.begin(), stream.begin() + static_cast<std::ptrdiff_t>(sent)), sent = 0;
            break;
        }
        case 3: case 4: case 5: case 6:   // the texture slot: down and up again at once lets one packet through
            ps2::gif::set_path3_masked(false);
            ps2::gif::set_path3_masked(true);
            ++held_steps;
            break;
        case 7: ps2::gif::set_path3_masked(random() % 4 != 0); break;
        case 8: { const std::uint64_t direct[2] = {0x8000, step & 0xFFu}; ps2::gif::transfer(2, reinterpret_cast<const std::uint8_t *>(direct), 1); break; }
        case 9: if (random() % 8 == 0) ps2::gif::vif1_idle(); break;
        }
    }
    ps2::gif::set_path3_masked(false);
    ps2::gif::vif1_idle();
    std::printf("%016llx: %llu messages, %llu bytes, %u single packets\n", (unsigned long long)g_sum, (unsigned long long)g_messages, (unsigned long long)g_bytes, held_steps);
}
