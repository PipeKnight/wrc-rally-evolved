// Repeatable race trials for the interactive TOCA app. Only the .bench package links this.
// The host writes bench.txt (one "key value" per line) beside the installed disc; see bench.py.
#pragma once
#include <array>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <fcntl.h>
#include <fstream>
#include <map>
#include <sched.h>
#include <sstream>
#include <string>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>
#include <vector>
#include "drive.hpp"
#include <functional>
#include "ps2/memory.hpp"
#ifdef FRAME_DROP
#include "frame_drop.hpp"
#endif

namespace ps2::vu { extern std::uint64_t g_vu0_compiled, g_vu0_interpreted; }

namespace bench {
inline std::string folder;
inline std::map<std::string, std::string> keys;
inline std::vector<Row> tape;
inline Drive drive;              // "road FILE", "player ADDRESS": from field "drive" to "tape_again" it takes the tape's place
                                 // "track ADDRESS", "track_count N", "track_stride BYTES": the points are the game's own

inline long value(const char *key, long fallback) {
    auto i = keys.find(key);
    return i == keys.end() ? fallback : std::strtol(i->second.c_str(), nullptr, 0);
}
inline std::string path(const char *key) {
    auto i = keys.find(key);
    return i == keys.end() ? std::string() : folder + "/" + i->second;
}
inline std::vector<std::pair<std::string, std::string>> switches;
inline std::function<void()> limits;
// Reads the plan. A key "disc" names another disc image to use, such as a CHD; returns its descriptor or `fd`.
inline int read(const std::string &card, int fd) {
    // The card is /data/user/0/PACKAGE/files/card.ps2. adb can write only to the external folder.
    auto end = card.rfind("/files/");
    auto start = card.rfind('/', end - 1);
    if (const char *own = std::getenv("BENCH_DIR")) folder = own;      // on Linux, see host/
    else folder = "/storage/emulated/0/Android/data/" + card.substr(start + 1, end - start - 1) + "/files";
    const std::string &dir = folder;
    std::ifstream in(dir + "/bench.txt");
    for (std::string line; std::getline(in, line);) {
        std::istringstream words(line);
        std::string key, a, b;
        words >> key >> a >> b;
        if (key == "env") switches.emplace_back(a, b);
        else if (!key.empty()) keys[key] = a;
    }
    const auto disc = path("disc");
    return disc.empty() ? fd : open(disc.c_str(), O_RDONLY);
}
// Every "env NAME VALUE" line reaches the runtime before it reads its switches.
inline void load(int fields) {
    // The runtime reports to stderr, which Android drops.
    if (value("log", 0)) {
        std::freopen((folder + "/runtime.txt").c_str(), "w", stderr);
        std::setvbuf(stderr, nullptr, _IOLBF, 1 << 16);
    }
    for (auto &[name, text] : switches) setenv(name.c_str(), text.c_str(), 1);
    if (value("software", 0)) setenv("PS2_GS", "software", 1);
    if (keys.count("mode")) ordered_strip::mode = ordered_strip::Mode(value("mode", 0));   // see ../../ordered_strip.hpp
    if (keys.count("parts")) ordered_strip::parts = unsigned(value("parts", 0));
    ps2::g_options.rtc_epoch = value("clock", 0);   // seconds since 1970 for the console's clock; 0 is the phone's, which differs in every cold start
    drive.load(path("road"), uint32_t(value("player", 0)), fields);
    drive.turn(value("backwards", 0), value("mirrored", 0));
    const auto metres = [](const char *key, float other) { return keys.count(key) ? std::strtof(keys[key].c_str(), nullptr) : other; };
    drive.scale(metres("scale", 1));
    limits = [=] { drive.race(metres("grip", 0), metres("top", 60), metres("brakes", .55f * metres("grip", 0))); };
    limits();
    drive.help(unsigned(value("rescue", 0)));       // the pad's bits: 1 is SELECT
    std::ifstream rows(path("tape"));
    for (std::string line; std::getline(rows, line);) {
        unsigned f;
        Row r;
        std::istringstream words(line);
        if (!(words >> f >> r.mask >> r.lx >> r.ly >> r.gas >> r.brake) || f > 200000) continue;
        if (tape.size() <= f) tape.resize(f + 1, tape.empty() ? Row{} : tape.back());
        tape[f] = r;
    }
}

inline double ms(clockid_t clock) {
    timespec t{};
    clock_gettime(clock, &t);
    return t.tv_sec * 1e3 + t.tv_nsec / 1e6;
}
inline double cpu(pthread_t thread) {
    clockid_t clock;
    return pthread_getcpuclockid(thread, &clock) ? 0 : ms(clock);
}
inline void pin(const char *key, const char *who) {
    long mask = value(key, 0);
    if (!mask) return;
    cpu_set_t set;
    CPU_ZERO(&set);
    for (int i = 0; i < 8; ++i) if (mask & (1 << i)) CPU_SET(i, &set);
    int failed = sched_setaffinity(0, sizeof set, &set) ? errno : 0;
    __android_log_print(ANDROID_LOG_INFO, "Driver", "Bench pin %s mask=%lx errno=%d", who, mask, failed);
}
inline void nice(const char *key) {
    if (keys.count(key)) setpriority(PRIO_PROCESS, gettid(), int(value(key, 0)));
}
// How long this thread was ready to run and got no core, in milliseconds since it began.
inline double unserved() {
    unsigned long long ran = 0, waited = 0;
    if (FILE *file = std::fopen("/proc/thread-self/schedstat", "r")) {
        if (std::fscanf(file, "%llu %llu", &ran, &waited) != 2) waited = 0;
        std::fclose(file);
    }
    return waited / 1e6;
}
inline int khz(int policy) {
    static std::array<FILE *, 8> files{};
    char name[80];
    std::snprintf(name, sizeof name, "/sys/devices/system/cpu/cpufreq/policy%d/scaling_cur_freq", policy);
    if (!files[policy] && !(files[policy] = std::fopen(name, "r"))) return 0;
    int n = 0;
    std::rewind(files[policy]);
    std::fflush(files[policy]);
    return std::fscanf(files[policy], "%d", &n) == 1 ? n : 0;
}
// The guest state at the end of a trial. Settings of the host must never change it.
inline uint64_t memory() {
    uint64_t hash = 1469598103934665603ull;
    for (uint32_t i = 0; i + 8 <= ps2::kRamSize; i += 8) {
        uint64_t word;
        std::memcpy(&word, ps2::g_ram + i, 8);
        hash = (hash ^ word) * 1099511628211ull;
        hash ^= hash >> 29;
    }
    return hash;
}

inline void tune(const char *thread) {
    pin((std::string("pin_") + thread).c_str(), thread);
    nice((std::string("nice_") + thread).c_str());
}

// A row takes effect in the field it is numbered with. The vblank callback runs before that field.
inline bool pad() {
    if (tape.empty()) return false;
    const size_t f = ps2::frames_run();
    static const size_t from = size_t(value("drive", 0)), again = size_t(value("tape_again", 1L << 30));
    static const uint32_t track = uint32_t(value("track", 0));
    if (track && f == from) drive.take(track, unsigned(value("track_count", 0)), unsigned(value("track_stride", 16))), limits();
    // "track_gap METRES" instead of an address: find the line by the distance of its points.
    static const float gap = float(value("track_gap", 0));
    if (gap > 0 && f == from && drive.find(unsigned(value("track_stride", 16)), gap)) limits();
    const bool seek = gap > 0 && f >= from && drive.lined() && !drive.ready();     // no "player": find the car too
    const bool driven = drive.ready();
    const Row r = seek ? drive.seek() : drive.ready() && f >= from && f < again ? drive() : tape[std::min(f, tape.size() - 1)];
    if (seek && !driven && drive.ready()) limits();         // the line under the car
    // "write FILE": the rows of a driven race as a tape, to repeat it without the driver.
    static std::ofstream record(keys.count("write") ? path("write") : std::string());
    static Row was;
    if (record.is_open() && (r.mask != was.mask || r.lx != was.lx || r.ly != was.ly || r.gas != was.gas || r.brake != was.brake))
        record << f << ' ' << r.mask << ' ' << r.lx << ' ' << r.ly << ' ' << r.gas << ' ' << r.brake << '\n', record.flush(), was = r;
    unsigned mask = r.mask;
    auto pressure = [&](int bit, unsigned v) {
        if (v) mask |= 1u << bit;
        ps2::set_pad_pressure(bit, uint8_t(v));
    };
    pressure(14, r.gas);
    pressure(15, r.brake);
    ps2::set_pad_buttons(uint16_t(mask));
    ps2::set_pad_axis(2, uint8_t(r.lx));
    ps2::set_pad_axis(3, uint8_t(r.ly));
    ps2::latch_pads_now();
    return true;
}
// Run unpaced and unheard until the lead-in.
inline bool silent() {
    static const long lead = value("lead", 0), free = value("free", 0);
    return free || long(ps2::frames_run()) < lead;
}
inline std::FILE *out = nullptr;
inline std::string begin() {
    if (auto state = path("state"); !state.empty()) {
        if (!ps2::load_state(state)) return "Cannot load the trial's state.";
        __android_log_print(ANDROID_LOG_INFO, "Driver", "Bench state at %llu", (unsigned long long)ps2::frames_run());
    }
    if (auto state = path("save"); !state.empty()) {
        ps2::g_options.save_state_path = state;
        ps2::g_options.save_state_frame = value("save_at", 0);
    }
    out = std::fopen((folder + "/result.txt").c_str(), "w");
    if (!out) return "Cannot write the trial's result.";
    tune("main");
#ifdef FRAME_DROP
    frame_drop::mute = value("mute", 0);
    frame_drop::every = unsigned(value("every", 0));
    frame_drop::blind = unsigned(value("blind", 0));      // no picture before this field: a quick way to a race on a slow machine
    if (keys.count("ahead")) frame_drop::ahead = unsigned(value("ahead", 2));
    frame_drop::half = value("half", 0);
    frame_drop::early = value("early", frame_drop::early);
    frame_drop::configure(unsigned(value("drop", 0)));
#endif
    return {};
}
inline bool hidden() { static const bool on = value("hide", 0); return on; }   // draw, but show nothing
inline double sleeping = 0, slept_at = 0;
inline void slept() { if (slept_at) sleeping += ms(CLOCK_MONOTONIC) - slept_at; slept_at = 0; }

// Rows: field, wall ms, slept ms, CPU ms of the guest, vector and render threads and the process,
// audio frames written, dropped frames, xruns, guest cores (one digit per 10 fields), clocks of the three clusters, pictures left out,
// pictures, milliseconds the guest thread waited for a core.
template <class Render, class Audio>
bool field(Render &render, Audio &audio) {
    static const long first = value("first", 0), last = value("last", 0), step = value("step", 100);
    static double prev[6]{}, idle = 0;
    static std::string cores, clocks;
    const long f = long(ps2::frames_run());
#ifdef FRAME_DROP
    // "swap N": every N fields change between "ahead" and "other", and between "early" and "early_other". Two runs with the two values the
    // other way round compare them on the same road and at the same heat.
    static const long swap = value("swap", 0), ahead = value("ahead", frame_drop::ahead), other = value("other", ahead);
    static const long early = value("early", frame_drop::early), early_other = value("early_other", early);
    if (swap) {
        frame_drop::ahead = unsigned(f / swap & 1 ? other : ahead);
        frame_drop::early = f / swap & 1 ? early_other : early;
    }
#endif
    if (f >= first && f % 10 == 0) cores += char('0' + sched_getcpu());
    if (f >= first && f % 25 == 0) {
        char text[64];
        std::snprintf(text, sizeof text, "%d/%d/%d,", khz(0) / 1000, khz(3) / 1000, khz(7) / 1000);
        clocks += text;
    }
    if (f == first) disc::chd.busy = disc::chd.worst = 0;
    if (f >= first && f % step == 0) {
        if (value("log", 0) && drive.ready())
            std::fprintf(stderr, "[drive] field %ld metres %.0f point %u speed %.1f rescues %u\n", f, drive.moved(), drive.point(), drive.pace(), drive.rescues());
        double now[6] = {ms(CLOCK_MONOTONIC), sleeping, ms(CLOCK_THREAD_CPUTIME_ID),
                         render.vectors.joinable() ? cpu(render.vectors.native_handle()) : 0,
                         render.worker.joinable() ? cpu(render.worker.native_handle()) : 0, ms(CLOCK_PROCESS_CPUTIME_ID)};
        if (f > first) {
            std::fprintf(out, "%ld", f);
            for (int i = 0; i < 6; ++i) std::fprintf(out, " %.3f", now[i] - prev[i]);
            std::fprintf(out, " %llu %llu %d %s %s %llu %llu %.1f\n", (unsigned long long)audio.frames, (unsigned long long)audio.missed,
                         AAudioStream_getXRunCount(audio.stream), cores.c_str(), clocks.c_str(),
                         (unsigned long long)frame_drop::dropped, (unsigned long long)frame_drop::pictures, unserved() - idle);
        }
        idle = unserved();
        cores.clear();
        clocks.clear();
        std::copy(now, now + 6, prev);
    }
    if (last && f >= last) {
        std::fprintf(out, "end %ld metres=%.1f cycles=%llu ram=%016llx vu1i=%llu buffer=%d burst=%d capacity=%d\n", f, drive.moved(),
                     (unsigned long long)ps2::now(), (unsigned long long)memory(), (unsigned long long)ps2::vu1_interpreted_calls(),
                     AAudioStream_getBufferSizeInFrames(audio.stream), AAudioStream_getFramesPerBurst(audio.stream),
                     AAudioStream_getBufferCapacityInFrames(audio.stream));
        std::fprintf(out, "vu0 compiled %llu interpreted %llu\n", (unsigned long long)ps2::vu::g_vu0_compiled,
                     (unsigned long long)ps2::vu::g_vu0_interpreted);
        std::fprintf(out, "disc decoded %llu reused %llu ms %.1f worst %.2f\n", (unsigned long long)disc::chd.decoded,
                     (unsigned long long)disc::chd.reused, disc::chd.busy / 1e6, disc::chd.worst / 1e6);
#ifdef FRAME_DROP
        std::fprintf(out, "drop %llu of %llu\n", (unsigned long long)frame_drop::dropped, (unsigned long long)frame_drop::pictures);
        if (frame_drop::programs) std::fprintf(out, "programs left out %llu resumed %llu made up %llu\n", (unsigned long long)frame_drop::programs,
                                                (unsigned long long)frame_drop::resumed, (unsigned long long)frame_drop::made_up);
#endif
        std::fclose(out);
        ps2::halt("Bench complete");
        return false;
    }
    if (silent()) return false;
    slept_at = ms(CLOCK_MONOTONIC);
    return true;
}
// Raw pictures of every Nth field, for comparisons. Never time a trial that takes them.
inline void shot(const ps2::gs::DisplayRegs &regs) {
    static const long every = value("shots", 0);
    const auto f = ps2::gs::present_frame();
    if (!every || f % every) return;
    std::vector<uint32_t> rgba;
    uint32_t w = 0, h = 0;
    if (!ps2::gs::display(regs, rgba, w, h) || rgba.size() < size_t(w) * h) return;
    char name[64];
    std::snprintf(name, sizeof name, "/shot-%06u-%ux%u.rgba", unsigned(f), w, h);
    if (std::FILE *file = std::fopen((folder + name).c_str(), "wb")) {
        std::fwrite(rgba.data(), 4, size_t(w) * h, file);
        std::fclose(file);
    }
}
}
