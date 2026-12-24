// Leave out whole pictures while the graphics chip is behind, so that the game and its sound keep their speed.
// Everything here runs on the drawing thread. Left out are draws into a buffer that the screen shows, and into
// a side picture (mirror, reflection, shadow) that the game has drawn anew for every one of its last pictures: the next
// picture draws it again before it uses it. Uploads, palettes and anything drawn only now and then always reach the chip. The guest never sees the difference
// as long as it does not read the picture back; a game that does must not turn this on.
#pragma once
#include <array>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>

namespace frame_drop {
inline unsigned behind = 2;                     // queued fields, with the one being shown, that count as behind
inline unsigned limit = 0;                       // pictures that may be left out in a row; 0 turns this off
constexpr int kFar = -20000;                     // so late that a second picture in a row may go
inline int slack = 1000;                         // microseconds the guest must be ahead of real time to draw everything
inline std::atomic<int> margin{0};               // how far ahead it is, set by the guest's pacing once per field
inline bool half = false;                        // every second picture only, evenly: less heat
inline bool log = false, active = false;
inline bool dropping = false;
inline unsigned row = 0, buffer = ~0u, last_mark = 0;
inline std::array<bool, 512> shown{}, stale{};   // by FBP
constexpr unsigned kRegular = 16;                // pictures in a row that must have drawn a side picture
inline std::array<bool, 512> touched{};
inline std::array<std::uint8_t, 512> regular{};
inline std::uint64_t pictures = 0, dropped = 0;
inline std::array<std::uint32_t, 512> drawn{};

inline void configure(unsigned most) {
    limit = most;
    if (const char *v = std::getenv("PS2_FRAME_DROP_BEHIND")) behind = unsigned(std::atoi(v));
    if (const char *v = std::getenv("PS2_FRAME_DROP_SLACK")) slack = std::atoi(v);
    if (const char *v = std::getenv("PS2_FRAME_DROP_HALF")) half = std::atoi(v) != 0;
    log = std::getenv("PS2_FRAME_DROP_LOG") != nullptr;
    active = limit || log;
}

// One primitive or strip is about to go to the chip. `frame` is FRAME of its context.
[[gnu::always_inline]] inline bool skip(std::uint64_t frame) {
    if (!active) [[likely]] return false;
    const unsigned fbp = frame & 511u;
    if (log) ++drawn[fbp];
    touched[fbp] = true;
    if (!shown[fbp]) return dropping && regular[fbp] >= kRegular;
    if (dropping) return stale[fbp] = true;
    stale[fbp] = false;
    return false;
}

// The guest hands over the picture in `fbp`; `waiting` fields are queued, with this one.
// False: this buffer misses its draws, keep the picture that is on the screen.
inline bool present(unsigned field, unsigned fbp, unsigned waiting) {
    if (!active) return true;
    fbp &= 511u;
    if (log && field % 100 < 6) {
        std::fprintf(stderr, "[drop] field %u shows %03X waiting %u:", field, fbp, waiting);
        for (unsigned i = 0; i < 512; ++i) if (drawn[i]) std::fprintf(stderr, " %03X=%u", i, drawn[i]);
        std::fprintf(stderr, "\n");
    }
    if (log) drawn = {};
    if (!limit) return true;
    shown[fbp] = true;
    const bool good = !stale[fbp];
    if (fbp != buffer) {                         // the game turned the page: a new picture starts now
        buffer = fbp;
        for (unsigned i = 0; i < 512; ++i) regular[i] = !touched[i] ? 0 : regular[i] < 255 ? regular[i] + 1 : 255;
        touched = {};
        ++pictures;
        dropped += dropping;
        row = dropping ? row + 1 : 0;
        // Half: one drawn, one left out. A second one in a row goes only under the usual rule.
        dropping = (half && !row) || (waiting >= behind && margin.load(std::memory_order_relaxed) < (row ? kFar : slack) && row < limit);
    }
    return good;
}
}
