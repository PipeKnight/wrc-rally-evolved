// What a game tells the shared app in its game.hpp (../games/NAME).
#pragma once
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>
#include "ps2/disc.hpp"
#include "touch/host.hpp"

#ifdef PERSONAL
#define TRANSLATED(name) void name();
#define TRANSLATION(name) name
#else
#define TRANSLATED(name)
#define TRANSLATION(name) nullptr       // the preview without game code interprets
#endif
#ifdef OFFLINE_VU
void register_mobile_vu();
void register_leaf_vu();
#define VECTORS(name) name()
#else
#define VECTORS(name) (void)0
#endif

namespace mobile {
// One boot program. Discs of several countries can hold the same one.
//
// A further program: translate its boot file like the first one, compile the result with -Dgen=gen_NAME
// -Dregister_generated_code=register_generated_code_NAME, put the archive beside the first as libps2game-NAME.a and add a row.
// Only the program of the chosen disc is registered, so the others cost storage and no work. The table of vector programs is found by
// content and serves them all.
struct Program {
    const char *sha256;                 // of the whole file
    void (*translation)();
    const char *starts = nullptr;       // a selector: the app goes on with this file of the disc, which has a row of its own
    const char *russian = nullptr;      // the file instead of it on a phone that speaks Russian
    const char *serial = nullptr;       // of the game behind a selector, if the disc's SYSTEM.CNF names another country's field rate
};
struct Switch { const char *name, *value; };        // of the runtime

inline bool present(const char *name) {
    const auto file = ps2::disc::find(name);
    return file && !file->directory && file->size;
}
template <std::size_t N> bool complete(const char *const (&names)[N]) {
    for (auto name : names) if (!present(name)) return false;
    return true;
}
// A whole file of the disc, or nothing.
inline std::vector<std::uint8_t> contents(const char *name, std::uint32_t most) {
    const auto file = ps2::disc::find(name);
    if (!file || file->directory || !file->size || file->size > most) return {};
    std::vector<std::uint8_t> bytes((file->size + ps2::disc::kSector - 1) / ps2::disc::kSector * ps2::disc::kSector);
    if (!ps2::disc::read(file->sector, std::uint32_t(bytes.size() / ps2::disc::kSector), bytes.data())) return {};
    bytes.resize(file->size);
    return bytes;
}
}
