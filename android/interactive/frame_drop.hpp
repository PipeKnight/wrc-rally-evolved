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
// Fields the game may be ahead of the drawing thread before it has to wait. Two are right when the chip needs less than a field for a
// picture. When it needs nearly two, every picture that takes a little longer stops the game and with it the sound: then three. The third
// is used only while the drawing is late, and shows the player's input one field later.
inline unsigned ahead = 2;
inline unsigned behind = 2;                     // queued fields, with the one being shown, that count as behind
inline unsigned limit = 0;                       // pictures that may be left out in a row; 0 turns this off
constexpr int kFar = -20000;                     // so late that a second picture in a row may go
inline int slack = 1000;                         // microseconds the guest must be ahead of real time to draw everything
inline std::atomic<int> margin{0};               // how far ahead it is, set by the guest's pacing once per field
inline bool half = false;                        // every second picture only, evenly: less heat
inline bool log = false, active = false;
// Tests only: draw nothing before the field `blind`, and with `every` only the last fields before each multiple of it.
inline unsigned blind = 0, every = 0;
constexpr unsigned kLead = 6;
// A game that shows half-height fields gets the last two mixed on the screen, as a television did. With a picture left out between them they
// are too far apart and the older one lies over the newer as a ghost. Then the new one is shown alone, until nothing was left out for a second.
constexpr unsigned kAlone = 60;
inline unsigned alone = 0;
inline bool mix() { return !alone; }
inline bool hidden = false, mute = false;       // mute: uploads stay away as well (bench/host.sh)
inline bool dropping = false;
constexpr unsigned kStill = 8;                   // fields: a game that shows the same buffer for so long draws into it directly
inline unsigned still = 0;
// A loading screen is drawn once, and then only the turning wheel in it: were that one picture left out, the wheel would turn over the menu before it.
// Menus and loading screens are quick to draw, so nothing is gained there. A picture goes only after kBusy pictures in a row with at least `busy` draws.
constexpr unsigned kBusy = 8;
inline unsigned busy = 0;                        // primitives, strips or meshes, a number measured for each game; 0: every picture may go
inline unsigned work = 0, loaded = 0;            // draws of this picture, and pictures in a row that had enough of them
inline unsigned row = 0, buffer = ~0u, last_mark = 0;
inline std::array<bool, 512> shown{}, stale{};   // by FBP
constexpr unsigned kRegular = 16;                // pictures in a row that must have drawn a side picture
inline std::array<bool, 512> touched{};
inline std::array<std::uint8_t, 512> regular{};
inline std::uint64_t pictures = 0, dropped = 0;
// A game that shows one buffer all the time and copies every finished picture into it: the next picture starts with the
// first draw after that copy, somewhere inside a field. Otherwise a picture starts when the game shows another buffer.
// The copy may also clear the depth buffer (WRC: Rally Evolved), so it stays unless the whole scene goes with it.
inline bool single = false;
inline unsigned last = ~0u, queued = 0, scene = 0;      // scene: the buffer that is copied from
inline std::array<std::uint32_t, 512> drawn{};
// Leave out the vector programs of such a picture as well (picture_skip.hpp). The vector thread then decides and calls told().
inline std::atomic<bool> early{false};
inline std::atomic<bool> steady{false};          // everything the last picture drew is drawn anew in every picture
inline std::atomic<unsigned> page{~0u};          // the buffer that is shown
// Vector programs left out, programs that went on where one of those would have ended, and times that something was drawn after all.
inline std::uint64_t programs = 0, resumed = 0, made_up = 0;

inline void configure(unsigned most) {
    limit = most;
    if (const char *v = std::getenv("PS2_FRAME_DROP_BEHIND")) behind = unsigned(std::atoi(v));
    if (const char *v = std::getenv("PS2_FRAME_DROP_SLACK")) slack = std::atoi(v);
    if (const char *v = std::getenv("PS2_FRAME_DROP_HALF")) half = std::atoi(v) != 0;
    if (const char *v = std::getenv("PS2_FRAME_DROP_SINGLE")) single = std::atoi(v) != 0;
    if (const char *v = std::getenv("PS2_FRAME_DROP_BUSY")) busy = unsigned(std::atoi(v));
    log = std::getenv("PS2_FRAME_DROP_LOG") != nullptr;
    hidden = blind || every;
    active = limit || log || hidden;
}

// Half: one drawn, one left out. A second one in a row goes only under the usual rule.
inline bool leave_out(unsigned waiting, unsigned row) {
    return (half && !row) || (waiting >= behind && margin.load(std::memory_order_relaxed) < (row ? kFar : slack) && row < limit);
}

// Note what the last picture has drawn.
inline void note() {
    bool all = true;
    for (unsigned i = 0; i < 512; ++i) {
        regular[i] = !touched[i] ? 0 : regular[i] < 255 ? regular[i] + 1 : 255;
        if (touched[i] && !shown[i]) all &= regular[i] >= kRegular;
    }
    touched = {};
    steady.store(all && regular[scene] >= kRegular, std::memory_order_relaxed);
}

// The vector thread's word on the picture that starts now.
inline void told(bool out) {
    if (!dropping) note();                       // a picture without its programs says nothing about what the game draws
    ++pictures;
    dropped += dropping;
    dropping = out;
}

// A new picture starts. Decide whether it is drawn.
inline void turn(unsigned waiting) {
    note();
    ++pictures;
    dropped += dropping;
    row = dropping ? row + 1 : 0;
    loaded = work < busy ? 0 : loaded + 1;
    work = 0;
    dropping = (!busy || loaded >= kBusy) && (!single || regular[scene] >= kRegular) && leave_out(waiting, row);
}

// One primitive or strip is about to go to the chip. `frame` is FRAME of its context.
[[gnu::always_inline]] inline bool skip(std::uint64_t frame) {
    if (!active) [[likely]] return false;
    if (hidden) return true;
    const unsigned fbp = frame & 511u;
    if (single) {
        if (last != buffer && fbp == buffer) scene = last & 511u;
        if (last == buffer && fbp != buffer && limit && !early) turn(queued);
        last = fbp;
    }
    ++work;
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
    if (blind || every) {
        const bool was = hidden;
        hidden = field + 2 < blind || (every && (field + kLead) % every >= kLead);
        if (was) return false;
    }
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
    if (!good) alone = kAlone;
    else if (alone) --alone;
    queued = waiting;
    if (fbp != buffer) {                         // the game turned the page: a new picture starts now
        buffer = fbp;
        page.store(fbp, std::memory_order_relaxed);
        still = 0;
        if (!single) turn(waiting);
    } else if (!single && dropping && ++still >= kStill) {
        dropping = false;                        // no next picture comes that could end this: the screen would stand still
    }
    return good;
}
}
