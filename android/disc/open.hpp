// Opens the player's disc image, an ISO or a CHD, for the runtime.
#pragma once

#include "disc/chd.hpp"
#include "ps2/disc.hpp"

#include <cerrno>
#include <unistd.h>

namespace disc {

inline Chd chd;  // one disc per process

// `fd` stays open while the game runs. Returns what is wrong, or nothing.
inline std::string open(int fd) {
    const auto size = lseek(fd, 0, SEEK_END);
    if (size <= 0) return "Choose an ISO or CHD in local storage.";
    const auto file = [fd](uint64_t at, void *out, size_t n) {
        size_t done = 0;
        while (done < n) {
            const auto got = pread(fd, static_cast<char *>(out) + done, n - done, off_t(at + done));
            if (got < 0 && errno == EINTR) continue;
            if (got <= 0) break;
            done += size_t(got);
        }
        return done;
    };
    if (!Chd::matches(file)) return ps2::disc::open("local.iso", uint64_t(size), file) ? "" : "Cannot read the PS2 boot program.";
    if (auto why = chd.open(file, uint64_t(size)); !why.empty()) return why;
    const auto read = [](uint64_t at, void *out, size_t n) { return chd.read(at, out, n); };
    // The runtime asks this when a read begins on the simulated drive. "Not ready" would change the game's timing.
    const auto expect = [](uint64_t at, size_t n) { chd.expect(at, n); return true; };
    return ps2::disc::open("local.iso", chd.size(), read, expect) ? """" : "Cannot read the PS2 boot program.";
}

}  // namespace disc
