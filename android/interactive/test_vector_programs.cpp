// Compare the generated VU1 programs with the interpreter, without a game: every start that vector_starts.py lists, from random states.
// usage: test_vector_programs FOLDER STATES [SEED]      FOLDER: its NUMBER_ENTRY.bin files. Exit code 1: a program calculates differently.
//
// Two known differences are left out. The interpreter skips the flags when no program in the memory reads them. For MAX and MINI it puts
// -0 below +0, while the translations take the zeros as equal and keep the first operand (fp::vu_max): the test gives it their rule.
//
// The generator's sources call this file's register_added_vu(). Random registers and data are harsher than a game (NaNs, wild addresses)
// and seldom take the paths that need a real scene, so PS2_VU_CHECK=1 in the game stays necessary. A host build does not test ARM code.
#include <bit>
#include <cmath>
#include <cstdint>
#include <utility>
#define max hardware_max
#define min hardware_min
#include "ps2/fpu.hpp"
#undef max
#undef min
namespace ps2::fp {
inline std::uint32_t max(std::uint32_t a, std::uint32_t b) { return vu_max(a, b); }
inline std::uint32_t min(std::uint32_t a, std::uint32_t b) { return vu_min(a, b); }
}
#include "vu_micro.cpp"

#include <algorithm>
#include <map>
#include <random>
#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>

void register_added_vu();

namespace {
std::uint64_t g_sent = 0;                                                            // what the program gave to the GIF
}
namespace ps2 {
alignas(64) std::uint8_t g_vu0_code[4096], g_vu0_mem[4096], g_vu1_code[16384], g_vu1_mem[16384];
Cpu g_cpu;
Options g_options;
namespace gif {
void transfer(int, const std::uint8_t *data, std::uint32_t size) {
    for (std::uint32_t i = 0; i < size; ++i) g_sent = (g_sent ^ data[i]) * 1099511628211ull;
}
void end_runaway_kick(std::uint32_t at) { g_sent = (g_sent ^ at) * 1099511628211ull; }
}
namespace vif { std::uint32_t itop(int) { return vu::itop(); } void describe_vu1() {} }
bool halted() { return false; }
std::uint64_t frame_count() { return 0; }
namespace vu::live {
decltype(g_ready) g_ready{};
decltype(take()) take() { return {}; }
bool active() { return false; }
void note_call(std::uint64_t) {}
void unknown(std::uint64_t, std::uint32_t, const std::uint8_t *) {}
}
namespace gs::queue {
Ring &vu() { static Ring ring; return ring; }
Role &role() { static Role r = Role::Emulation; return r; }
bool vu_active() { return false; }
void Ring::post(Type, std::uint32_t, std::uint32_t, const void *, std::uint32_t) {}
}
}

using namespace ps2;

static void fill(Vu0Regs &r, std::mt19937_64 &random) {
    const unsigned kind = random() % 4;                                              // 0 ordinary numbers, 1 small counts, 2 a mixture, 3 any bits
    const auto word = [&]() -> std::uint32_t {
        const unsigned k = kind == 2 ? random() % 3 : kind;
        if (k == 1) return random() % 64;
        if (k == 0 || k == 2) return std::bit_cast<std::uint32_t>(float(std::int64_t(random() % 2000001) - 1000000) / 1000.f);
        return std::uint32_t(random());
    };
    r = Vu0Regs{};
    for (int i = 1; i < 32; ++i) for (auto &w : r.vf[i].w) w = word();
    r.vf[0].w[3] = 0x3F800000u;
    for (auto &w : r.acc.w) w = word();
    for (int i = 1; i < 16; ++i) r.vi[i] = random() % (random() % 3 ? 64 : 1024);
    r.q = std::bit_cast<decltype(r.q)>(word()), r.p = std::bit_cast<decltype(r.p)>(word()), r.i = std::bit_cast<decltype(r.i)>(word());
    for (std::uint32_t at = 0; at < 16384; at += 4) { const auto w = word(); std::memcpy(g_vu1_mem + at, &w, 4); }
    vu::set_tops(random() % 1024, random() % 1024);
}

static void drop_unused_flags(Vu0Regs &r) { if (!vu::g_flags_used[1]) r.mac = r.status = 0; }

// 'S' same, 'D' different, 'N' no translation, 'E' neither ends within the interpreter's limit, 'X' leaves for a place without a translation
static char compare(std::uint32_t entry, std::uint64_t seed) {
    static std::uint8_t before[16384], after[16384];
    std::mt19937_64 random(seed);
    Vu0Regs &r = vu::regs(1);
    fill(r, random);
    r.tpc = ~0u;
    const Vu0Regs start = r;
    std::memcpy(before, g_vu1_mem, sizeof before);
    const vu::ProgramFn program = vu::lookup(entry);
    if (!program) return 'N';
    g_sent = 0;
    vu::run_fast(1, entry);
    if (r.tpc == ~0u) return 'E';
    drop_unused_flags(r);
    const Vu0Regs want = r;
    const std::uint64_t sent = g_sent;
    std::memcpy(after, g_vu1_mem, sizeof after);
    r = start;
    std::memcpy(g_vu1_mem, before, sizeof before);
    std::int64_t escape = -1;
    g_sent = 0;
    vu::g_vu1_entry = entry;
    vu::g_capture = &escape;
    program(r, g_vu1_mem);
    vu::g_capture = nullptr;
    if (escape >= 0) return 'X';
    drop_unused_flags(r);
    if (!std::memcmp(&want, &r, sizeof r) && !std::memcmp(after, g_vu1_mem, sizeof after) && sent == g_sent) return 'S';
    return 'D';
}

static void explain(std::uint32_t entry, std::uint64_t seed, const char *name) {
    std::printf("  %s seed %llu:", name, (unsigned long long)seed);
    std::uint8_t want_mem[16384];
    std::mt19937_64 random(seed);
    Vu0Regs &r = vu::regs(1);
    fill(r, random);
    r.tpc = ~0u;
    vu::run_fast(1, entry);
    drop_unused_flags(r);
    const Vu0Regs want = r;
    std::memcpy(want_mem, g_vu1_mem, sizeof want_mem);
    std::mt19937_64 again(seed);
    fill(r, again);
    r.tpc = ~0u;
    std::int64_t escape = -1;
    vu::g_capture = &escape;
    vu::lookup(entry)(r, g_vu1_mem);
    vu::g_capture = nullptr;
    drop_unused_flags(r);
    for (int i = 0; i < 32; ++i) for (int k = 0; k < 4; ++k) if (want.vf[i].w[k] != r.vf[i].w[k]) std::printf(" vf%d.%c %08X not %08X", i, "xyzw"[k], r.vf[i].w[k], want.vf[i].w[k]);
    for (int i = 0; i < 16; ++i) if (want.vi[i] != r.vi[i]) std::printf(" vi%d %04X not %04X", i, r.vi[i], want.vi[i]);
    if (std::memcmp(&want.q, &r.q, sizeof r.q)) std::printf(" q");
    if (std::memcmp(&want.p, &r.p, sizeof r.p)) std::printf(" p");
    if (want.mac != r.mac || want.status != r.status || want.clip != r.clip) std::printf(" flags %X/%X/%X not %X/%X/%X", r.mac, r.status, r.clip, want.mac, want.status, want.clip);
    if (want.tpc != r.tpc) std::printf(" end %X not %X", r.tpc, want.tpc);
    for (int i = 0; i < 16384; i += 4) if (std::memcmp(want_mem + i, g_vu1_mem + i, 4)) { std::printf(" memory %X", i); break; }
    std::printf("\n");
}

int main(int argc, char **argv) {
    if (argc < 3) return 2;
    register_added_vu();
    const unsigned states = std::atoi(argv[2]);
    const std::uint64_t seed0 = argc > 3 ? std::strtoull(argv[3], nullptr, 0) : 1;
    std::vector<std::filesystem::path> files;
    for (const auto &e : std::filesystem::directory_iterator(argv[1])) if (e.path().extension() == ".bin") files.push_back(e.path());
    std::sort(files.begin(), files.end());
    std::map<char, std::uint64_t> total;
    unsigned bad = 0, stuck = 0, idle = 0;
    for (const auto &file : files) {
        const std::string name = file.stem().string();
        const std::uint32_t entry = std::stoul(name.substr(name.rfind('_') + 1), nullptr, 16);
        std::ifstream(file, std::ios::binary).read(reinterpret_cast<char *>(g_vu1_code), 16384);
        vu::code_changed(1);
        int out[2];
        if (pipe(out)) return 2;
        std::fflush(stdout);
        const pid_t child = fork();                                                  // a translation that never ends or crashes takes only its child along
        if (!child) {
            const rlimit limit{60, 60};                                              // processor time: a paused test server does not count
            setrlimit(RLIMIT_CPU, &limit);
            std::freopen("/dev/null", "w", stderr);
            std::string result;
            std::uint64_t first = ~0ull;
            for (unsigned i = 0; i < states; ++i) {
                const char c = compare(entry, seed0 + i);
                if (c == 'D' && first == ~0ull) first = seed0 + i;
                (void)!write(out[1], &c, 1);
                if (c == 'N') break;
            }
            if (first != ~0ull) explain(entry, first, name.c_str());
            std::fflush(stdout);
            _exit(0);
        }
        close(out[1]);
        std::map<char, unsigned> mine;
        for (char c; read(out[0], &c, 1) == 1;) ++mine[c];
        close(out[0]);
        int status = 0;
        waitpid(child, &status, 0);
        for (auto [c, n] : mine) total[c] += n;
        if (status) ++stuck, std::printf("  %s: %s after %u states\n", name.c_str(), WIFSIGNALED(status) && (WTERMSIG(status) == SIGXCPU || WTERMSIG(status) == SIGKILL) ? "out of time" : "crashed", mine['S'] + mine['D'] + mine['E'] + mine['X']);
        if (mine['D']) ++bad, std::printf("  %s: %u of %u states differ\n", name.c_str(), mine['D'], mine['D'] + mine['S']);
        if (!mine['S'] && !mine['D']) ++idle;
    }
    std::printf("%zu starts, %u different, %u out of time or crashed, %u never compared; states: %llu same, %llu different, %llu without an end, %llu left, %llu without a translation\n", files.size(), bad, stuck, idle,
                (unsigned long long)total['S'], (unsigned long long)total['D'], (unsigned long long)total['E'], (unsigned long long)total['X'], (unsigned long long)total['N']);
    return bad || stuck;
}
