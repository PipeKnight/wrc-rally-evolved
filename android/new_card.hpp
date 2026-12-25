// A new, formatted memory card. Without it the game offers to format a blank card with NO as the default, and a
// player who just confirms has no saves.
//
// The layout is the one a console writes to an 8 MB card, after make_card() in scripts/mcformat.py of ps2-native-recomp
// (MIT, the runtime of this port), which follows mymc by Ross Ridge (public domain). No game data is in it.
#pragma once
#include <algorithm>
#include <array>
#include <bit>
#include <cstdint>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <string>
#include <string_view>
#include <system_error>
#include <vector>

namespace new_card {
constexpr size_t Page = 512, Raw = Page + 16, Pages = 16384, Cluster = 1024;

// Three check bytes for 128 bytes: column parity and the two line parities.
inline std::array<uint8_t, 3> ecc(const uint8_t *data) {
    constexpr uint8_t masks[] = {0x55, 0x33, 0x0F, 0, 0xAA, 0xCC, 0xF0};
    uint8_t column = 0x77, line0 = 0x7F, line1 = 0x7F;
    for (int i = 0; i < 128; ++i) {
        for (int bit = 0; bit < 7; ++bit) column ^= (std::popcount(unsigned(data[i] & masks[bit])) & 1) << bit;
        if (std::popcount(unsigned(data[i])) & 1) line0 ^= uint8_t(~i), line1 ^= uint8_t(i);
    }
    return {column, uint8_t(line0 & 0x7F), uint8_t(line1 & 0x7F)};
}

// `now` goes into the top folder's two entries. The console's clock runs on Japan time.
inline std::vector<uint8_t> image(std::time_t now) {
    constexpr uint32_t Clusters = 8192, Indirect = 8, Fat = 9, FatClusters = 32, First = 41, Backup = 1023, Spare = 1022,
                       End = Spare * 8 - First, Used = 0xFFFFFFFF, Free = 0x7FFFFFFF;
    std::vector<uint8_t> card(Raw * Pages, 0xFF);          // an erased page is all ones
    std::array<uint8_t, Cluster> block{};
    const auto put = [&](size_t at, uint32_t value, int bytes) {
        for (int i = 0; i < bytes; ++i) block[at + i] = uint8_t(value >> (8 * i));
    };
    const auto text = [&](size_t at, std::string_view s) { std::copy(s.begin(), s.end(), block.begin() + at); };
    const auto write = [&](uint32_t cluster, int pages = 2) {
        for (int page = 0; page < pages; ++page) {
            const auto from = block.begin() + page * Page;
            const auto to = card.begin() + (cluster * 2 + page) * Raw;
            std::copy(from, from + Page, to);
            std::fill(to + Page, to + Raw, 0);
            for (int i = 0; i < 4; ++i) {
                const auto sum = ecc(&from[i * 128]);
                std::copy(sum.begin(), sum.end(), to + Page + i * 3);
            }
        }
        block.fill(0);
    };

    text(0, "Sony PS2 Memory Card Format 1.2.0.0");
    put(40, Page, 2), put(42, 2, 2), put(44, 16, 2), put(46, 0xFF00, 2);
    put(48, Clusters, 4), put(52, First, 4), put(56, End, 4), put(60, 0, 4), put(64, Backup, 4), put(68, Spare, 4);
    put(80, Indirect, 4);
    for (int i = 0; i < 32; ++i) put(208 + i * 4, Used, 4);   // no bad blocks
    put(336, 2, 1), put(337, 0x2B, 1);
    write(0, 1);

    for (uint32_t i = 0; i < 256; ++i) put(i * 4, i < FatClusters ? Fat + i : Used, 4);
    write(Indirect);
    for (uint32_t c = 0; c < FatClusters; ++c) {
        for (uint32_t i = 0; i < 256; ++i) {
            const uint32_t n = c * 256 + i;
            put(i * 4, n == 0 || n >= End ? Used : Free, 4);   // cluster 0 is the top folder
        }
        write(Fat + c);
    }

    now += 9 * 60 * 60;
    std::tm t{};
#ifdef _WIN32
    gmtime_s(&t, &now);
#else
    gmtime_r(&now, &t);
#endif
    for (int entry = 0; entry < 2; ++entry) {
        const size_t at = entry * Page;
        put(at, entry ? 0xA426 : 0x8427, 2), put(at + 4, entry ? 0 : 2, 4);
        for (size_t date : {at + 8, at + 24}) {
            put(date + 1, t.tm_sec, 1), put(date + 2, t.tm_min, 1), put(date + 3, t.tm_hour, 1), put(date + 4, t.tm_mday, 1);
            put(date + 5, t.tm_mon + 1, 1), put(date + 6, t.tm_year + 1900, 2);
        }
        text(at + 64, entry ? ".." : ".");
    }
    write(First);
    return card;
}

// Only where no card has ever been: a file of any size, its backups or a card made beside it stay for the runtime to judge.
// Returns whether a card was made. Without one the game asks as before.
inline bool make(const std::string &file, std::time_t now = std::time(nullptr)) {
    namespace fs = std::filesystem;
    std::error_code error;
    const fs::path path(file), folder = path.parent_path();
    const auto beside = [&](const char *end) { return folder / (path.stem().string() + end); };
    for (const fs::path &p : {path, beside(".backups"), beside(".fresh.ps2"), beside(".crash.ps2")})
        if (fs::symlink_status(p, error).type() != fs::file_type::not_found) return false;
    const fs::path part = file + ".new";
    const auto card = image(now);
    {
        std::ofstream out(part, std::ios::binary | std::ios::trunc);
        out.write(reinterpret_cast<const char *>(card.data()), std::streamsize(card.size()));
        out.flush();
        if (!out) { out.close(); fs::remove(part, error); return false; }
    }
    fs::rename(part, path, error);
    if (error) { fs::remove(part, error); return false; }
    return true;
}
}
