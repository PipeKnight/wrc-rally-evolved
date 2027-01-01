// The kept answers for code windows in in-place.patch (runtime/src/dispatch.cpp). No game needed. From the session that works on ps2nr.
// Build: prepare.py WORK CACHE, the target ps2runtime of WORK/engine, then this file with -I WORK/engine/runtime/{include,src} against libps2runtime.a.
// Before 1 January 2027 the line "one changed word is found" failed: the old translation kept running.
// Made-up modules for one window: each is the translation of one content. Every step asks often before the change, so that an answer is kept.
#include <cstdio>
#include <cstring>

#include "ps2/ee_live.hpp"
#include "ps2/generated.hpp"
#include "ps2/system.hpp"
#include "dispatch_cache.hpp"
#include "interp.hpp"

namespace {
constexpr std::uint32_t kBase = 0x00400000, kSize = 0x10000, kEntry = 0x40, kFar = kEntry + 4096 * 4;  // kFar shares kEntry's place in the table
constexpr std::uint32_t kWords = 8;
int g_ran = 0;      // which module ran last; 0: none
std::uint32_t g_number = 0;
template <int N> void unit_fn(ps2::Cpu &c, std::uint32_t entry, std::uint32_t) {
    g_ran = N;
    g_number = entry;
    c.pc = ps2::kUnwind;
}
std::uint16_t g_entries[kSize / 4];
struct Made {
    std::uint32_t checks[2 * kWords];
    ps2::UnitInfo unit;
    ps2::ModuleInfo module;
};
void make(Made &m, const char *name, std::uint32_t content, void (*fn)(ps2::Cpu &, std::uint32_t, std::uint32_t)) {
    for (std::uint32_t k = 0; k < kWords; ++k) m.checks[2 * k] = 0x100 + 4 * k, m.checks[2 * k + 1] = content + k;
    m.unit = {0, kSize, fn, g_entries};
    m.module = {name, kBase, kSize, m.checks, kWords, &m.unit, 1};
}
void fill(std::uint32_t content) {
    for (std::uint32_t k = 0; k < kWords; ++k) {
        const std::uint32_t word = content + k;
        std::memcpy(ps2::g_ram + kBase + 0x100 + 4 * k, &word, 4);
    }
}
int run(std::uint32_t pc, bool quiet = false) {
    ps2::Cpu c{};
    c.pc = pc;
    c.r[31].w[0] = ps2::kUnwind;
    const std::uint32_t back[2] = {0x03E00008, 0};  // jr ra: the app interprets what no module serves
    std::memcpy(ps2::g_ram + kBase + kEntry, back, 8);
    g_ran = 0;
    if (quiet) ps2::call_quiet(c, pc, 0);
    else ps2::dispatch(c, 0, 0);
    return g_ran;
}
int g_failed = 0;
void expect(const char *what, int got, int want) {
    std::printf("%s  %s\n", got == want ? "ok  " : "FAIL", what);
    if (got != want) std::printf("      %d instead of %d\n", got, want), ++g_failed;
}
int often(std::uint32_t pc, int want) {  // how often of 50 another module than `want` ran
    int other = 0;
    for (int i = 0; i < 50; ++i) other += run(pc, i & 1) != want;
    return other;
}
}

int main() {
    static Made one, two, better;
    g_entries[kEntry / 4] = 3;
    g_entries[kFar / 4] = 5;
    make(one, "one", 0x11110000, unit_fn<1>);
    make(two, "two", 0x22220000, unit_fn<2>);
    make(better, "better", 0x11110000, unit_fn<3>);
    const ps2::ModuleInfo both[] = {one.module, two.module};
    const ps2::UnitInfo none{};
    ps2::register_units(&none, 0);
    ps2::register_modules(both, 2);
    fill(0x11110000);
    expect("the module of the content runs", often(kBase + kEntry, 1), 0);
    expect("with its entry", static_cast<int>(g_number), 3);
    expect("another address with the same place in the table", often(kBase + kFar, 1), 0);
    expect("has its own entry", static_cast<int>(g_number), 5);
    run(kBase + kEntry);
    expect("and the first one still its own", static_cast<int>(g_number), 3);
    fill(0x22220000);
    expect("another content: its module runs at once", often(kBase + kEntry, 2), 0);
    fill(0x11110000);
    expect("and back", often(kBase + kEntry, 1), 0);
    const std::uint32_t wrong = 0xDEADBEEF;
    std::memcpy(ps2::g_ram + kBase + 0x100 + 4 * 5, &wrong, 4);
    int calls = 0;
    while (run(kBase + kEntry) && calls < 100) ++calls;
    expect("one changed word is found within as many calls as there are words", calls < static_cast<int>(kWords), 1);
    fill(0x11110000);
    ps2::register_modules(both, 2);
    expect("again after new modules", often(kBase + kEntry, 1), 0);
    ps2::add_modules_ranked(&better.module, 1, 1);
    expect("a better translation of the same content takes over at once", often(kBase + kEntry, 3), 0);
    ps2::invalidate_window_instances();
    expect("and stays after the windows were forgotten", often(kBase + kEntry, 3), 0);
    // An entry that only a guess found is served only while its own words are the translated ones
    static const std::uint32_t soft_words[] = {kEntry, 1, 0x200, 0x77777777};
    const ps2::SoftChecks soft{soft_words, 4};
    std::uint32_t own = 0x77777777;
    std::memcpy(ps2::g_ram + kBase + 0x200, &own, 4);
    ps2::register_modules(nullptr, 0);
    ps2::add_modules_ranked(&one.module, 1, 1, &soft);
    expect("a guessed entry runs", often(kBase + kEntry, 1), 0);
    own = 0;
    std::memcpy(ps2::g_ram + kBase + 0x200, &own, 4);
    expect("and no longer when its words changed", run(kBase + kEntry), 0);
    return g_failed != 0;
}
