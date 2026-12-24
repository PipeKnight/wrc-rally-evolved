// Reads a PS2 disc from a CHD file with libchdr, so that a player need not unpack it.
// Accepts CHD version 5 made by `chdman createdvd`, and by `createcd` from the same ISO, a frequent mix-up.
#pragma once

#include <libchdr/chd.h>

#include <algorithm>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace disc {

class Chd {
public:
    using Reader = std::function<size_t(uint64_t offset, void *out, size_t size)>;  // the file itself; any thread

    static bool matches(const Reader &file) {
        char magic[8] = {};
        return file(0, magic, sizeof magic) == sizeof magic && !std::memcmp(magic, "MComprHD", sizeof magic);
    }

    Chd() = default;
    Chd(const Chd &) = delete;
    ~Chd() {
        if (!worker.joinable()) return;
        {
            std::lock_guard guard(order);
            stop = true;
        }
        wake.notify_one();
        worker.join();
    }

    // Returns what is wrong, or nothing.
    std::string open(Reader reader, uint64_t bytes) {
        file.read = std::move(reader);
        file.size = bytes;
        chd_file *opened = nullptr;
        const auto error = chd_open_core_file_callbacks(&calls, &file, CHD_OPEN_READ, nullptr, &opened);
        image.reset(opened);
        if (error == CHDERR_REQUIRES_PARENT) return "This CHD needs a parent file. Make a CHD of the whole disc.";
        if (error == CHDERR_UNSUPPORTED_VERSION || error == CHDERR_UNSUPPORTED_FORMAT)
            return "Unsupported CHD version. Make it again with a current chdman.";
        if (error != CHDERR_NONE) return "Cannot open the CHD. The file may be damaged or incomplete.";
        const auto &header = *chd_get_header(image.get());
        unit = header.unitbytes;
        hunk = header.hunkbytes;
        if (header.version != 5 || (unit != sector && unit != frame) || !hunk || hunk > 1 << 20 || hunk % unit ||
            header.logicalbytes % unit || header.logicalbytes / unit > 4'500'000)
            return "This CHD does not hold a PS2 disc.";
        if (unit == frame) {
            // One data track of 2,048-byte sectors; the rest of each frame is empty.
            char text[256] = {}, second[256];
            if (chd_get_metadata(image.get(), CDROM_TRACK_METADATA2_TAG, 0, text, sizeof text - 1, nullptr, nullptr, nullptr) ||
                !std::strstr(text, " TYPE:MODE1 ") ||
                !chd_get_metadata(image.get(), CDROM_TRACK_METADATA2_TAG, 1, second, sizeof second, nullptr, nullptr, nullptr))
                return "This CHD holds a CD. Make it from the DVD image with chdman createdvd.";
        }
        sectors = header.logicalbytes / unit;
        slots.resize(std::max<size_t>(4, cache / hunk));
        return {};
    }

    uint64_t size() const { return sectors * sector; }

    // A read that will come soon: a worker unpacks it, so that the reader need not wait for that.
    void expect(uint64_t offset, size_t size) {
        if (!size || offset >= this->size()) return;
        size = size_t(std::min<uint64_t>({size, this->size() - offset, cache / 2}));
        {
            std::lock_guard guard(order);
            next = uint32_t(offset / sector * unit / hunk);
            end = uint32_t((offset + size - 1) / sector * unit / hunk) + 1;
            if (!worker.joinable()) worker = std::thread([this] { ahead(); });
        }
        wake.notify_one();
    }

    // Returns the bytes read; fewer when the file is damaged.
    size_t read(uint64_t offset, void *out, size_t size) {
        if (offset >= this->size()) return 0;
        size = size_t(std::min<uint64_t>(size, this->size() - offset));
        size_t done = 0;
        const auto from = std::chrono::steady_clock::now();
        std::lock_guard guard(lock);
        while (done < size) {
            const uint64_t at = (offset + done) / sector * unit;
            const auto within = size_t((offset + done) % sector);
            const uint8_t *data = find(uint32_t(at / hunk));
            if (!data) break;
            // A DVD's sectors follow each other, so the rest of the hunk goes in one piece.
            const size_t start = size_t(at % hunk) + within;
            const size_t n = std::min(size - done, unit == sector ? hunk - start : sector - within);
            std::memcpy(static_cast<char *>(out) + done, data + start, n);
            done += n;
        }
        const int64_t took = std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now() - from).count();
        busy += took;
        worst = std::max(worst, took);
        return done;
    }

    uint64_t decoded = 0, reused = 0;  // hunks
    int64_t busy = 0, worst = 0;       // ns that readers waited: all reads, the longest one

private:
    static constexpr size_t sector = 2048, frame = 2448, cache = 2 << 20;

    struct File {
        Reader read;
        uint64_t size = 0, at = 0;
    } file;
    static inline const core_file_callbacks calls{
        [](void *f) { return static_cast<File *>(f)->size; },
        [](void *out, size_t size, size_t count, void *f) {
            auto &file = *static_cast<File *>(f);
            const size_t got = file.read(file.at, out, size * count);
            file.at += got;
            return size ? got / size : 0;
        },
        [](void *) { return 0; },
        [](void *f, int64_t offset, int whence) {
            auto &file = *static_cast<File *>(f);
            const int64_t to = offset + (whence == SEEK_SET ? 0 : int64_t(whence == SEEK_CUR ? file.at : file.size));
            if (to < 0) return -1;
            file.at = uint64_t(to);
            return 0;
        },
    };

    struct Slot {
        uint32_t index = ~0u;
        uint64_t used = 0;
        std::vector<uint8_t> data;
    };
    void ahead() {
        std::unique_lock guard(order);
        for (;;) {
            wake.wait(guard, [this] { return stop || next < end; });
            if (stop) return;
            const uint32_t index = next++;
            guard.unlock();
            {
                std::lock_guard one(lock);
                find(index);
            }
            guard.lock();
        }
    }
    const uint8_t *find(uint32_t index) {
        Slot *oldest = &slots[0];
        for (auto &slot : slots) {
            if (slot.index == index) {
                slot.used = ++clock;
                ++reused;
                return slot.data.data();
            }
            if (slot.used < oldest->used) oldest = &slot;
        }
        oldest->index = ~0u;
        oldest->data.resize(hunk);
        if (chd_read(image.get(), index, oldest->data.data()) != CHDERR_NONE) return nullptr;
        ++decoded;
        oldest->index = index;
        oldest->used = ++clock;
        return oldest->data.data();
    }

    std::unique_ptr<chd_file, decltype(&chd_close)> image{nullptr, chd_close};
    std::vector<Slot> slots;
    std::mutex lock;   // the image and the slots
    std::mutex order;  // what the worker does next
    std::condition_variable wake;
    std::thread worker;
    uint32_t next = 0, end = 0;
    bool stop = false;
    size_t unit = 0, hunk = 0;
    uint64_t sectors = 0, clock = 0;
};

}  // namespace disc
