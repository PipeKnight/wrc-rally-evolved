// Host tests for chd.hpp, on small files that test.sh makes with chdman, and a whole-disc comparison:
//   test DIR            every *.chd case against DIR/disc.iso
//   test CHD ISO        all bytes of a real disc, then the speed of reads like a game's
#include "chd.hpp"

#include <chrono>
#include <cstdlib>
#include <random>
#include <thread>

#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#define CHECK(x) \
    do { if (!(x)) { std::fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #x); std::exit(1); } } while (0)

struct File {
    explicit File(const std::string &path) : fd(open(path.c_str(), O_RDONLY)) {
        CHECK(fd >= 0);
        struct stat s;
        CHECK(!fstat(fd, &s));
        size = uint64_t(s.st_size);
    }
    ~File() { close(fd); }
    disc::Chd::Reader reader() const {
        return [fd = fd](uint64_t at, void *out, size_t n) {
            size_t done = 0;
            while (done < n) {
                const auto got = pread(fd, static_cast<char *>(out) + done, n - done, off_t(at + done));
                if (got <= 0) break;
                done += size_t(got);
            }
            return done;
        };
    }
    int fd;
    uint64_t size;
};

static void same(disc::Chd &chd, const File &iso, uint64_t at, size_t n) {
    std::vector<char> a(n, 1), b(n, 2);
    const size_t want = at >= iso.size ? 0 : size_t(std::min<uint64_t>(n, iso.size - at));
    CHECK(chd.read(at, a.data(), n) == want);
    CHECK(iso.reader()(at, b.data(), n) == want);
    CHECK(!std::memcmp(a.data(), b.data(), want));
}

static void small(const std::string &dir) {
    const File iso(dir + "/disc.iso");
    CHECK(!disc::Chd::matches(iso.reader()));
    for (const char *name : {"dvd", "zlib", "zstd", "huff", "flac", "none", "large", "cd"}) {
        const File file(dir + "/" + name + ".chd");
        CHECK(disc::Chd::matches(file.reader()));
        disc::Chd chd;
        const auto why = chd.open(file.reader(), file.size);
        if (!why.empty()) std::fprintf(stderr, "%s: %s\n", name, why.c_str());
        CHECK(why.empty());
        CHECK(chd.size() == iso.size);
        same(chd, iso, 0, iso.size);
        same(chd, iso, iso.size - 100, 4096);  // across the end
        same(chd, iso, iso.size, 2048);
        std::mt19937 random(1);
        for (int i = 0; i < 300; ++i) same(chd, iso, random() % iso.size, 1 + random() % 70000);
        for (int i = 0; i < 300; ++i) {
            const uint64_t at = random() % (iso.size + 5000);
            chd.expect(at, 1 + random() % 70000);
            if (i % 3) same(chd, iso, at + random() % 3000, 1 + random() % 70000);
        }
        // The game may read on two threads.
        std::thread other([&] { for (int i = 0; i < 100; ++i) same(chd, iso, uint64_t(i) * 9000, 5000); });
        for (int i = 0; i < 100; ++i) same(chd, iso, iso.size / 2 + uint64_t(i) * 9000, 5000);
        other.join();
        std::printf("%s passed\n", name);
    }
    for (const char *name : {"hard-disk", "music", "child", "cut-head", "empty"}) {
        const File file(dir + "/" + name + ".chd");
        disc::Chd chd;
        const auto why = chd.open(file.reader(), file.size);
        CHECK(!why.empty());
        std::printf("%s refused: %s\n", name, why.c_str());
    }
    // Damage in the data: a short read, never wrong bytes.
    const File bad(dir + "/bad.chd");
    disc::Chd chd;
    if (chd.open(bad.reader(), bad.size).empty()) {
        std::vector<char> a(iso.size), b(iso.size);
        const size_t got = chd.read(0, a.data(), a.size());
        CHECK(iso.reader()(0, b.data(), b.size()) == iso.size);
        CHECK(got < iso.size && !std::memcmp(a.data(), b.data(), got));
    }
    std::puts("damage found");
}

int main(int argc, char **argv) {
    if (argc == 2) return small(argv[1]), 0;
    if (argc != 3) return 2;
    const File file(argv[1]), iso(argv[2]);
    disc::Chd chd;
    const auto why = chd.open(file.reader(), file.size);
    if (!why.empty()) return std::printf("%s\n", why.c_str()), 1;
    const auto now = [] { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); };
    CHECK(chd.size() == iso.size);
    std::vector<char> a(1 << 20), b(1 << 20);
    double time = 0, worst = 0;
    for (uint64_t at = 0; at < iso.size; at += a.size()) {
        const size_t n = size_t(std::min<uint64_t>(a.size(), iso.size - at));
        for (size_t part = 0; part < n; part += 65536) {
            const auto from = now();
            const size_t m = std::min<size_t>(65536, n - part);
            CHECK(chd.read(at + part, a.data() + part, m) == m);
            const double took = now() - from;
            time += took;
            worst = std::max(worst, took);
        }
        CHECK(iso.reader()(at, b.data(), n) == n && !std::memcmp(a.data(), b.data(), n));
    }
    std::printf("%llu bytes identical, %.1f MB/s, worst 64 KiB %.2f ms\n", (unsigned long long)iso.size, double(iso.size) / time / 1e6, worst * 1000);
}
