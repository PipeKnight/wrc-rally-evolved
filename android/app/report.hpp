// A plain text report of one session for support: which graphics driver and cores it got, and how fast the game ran.
// The player reads it on the start screen and decides whether to send it. It holds no names, accounts, file names or times of day.
// Driver.java writes the first lines (phone, display, options); this adds the driver's own messages and one row every ten seconds.
#pragma once
#include <algorithm>
#include <array>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <pthread.h>
#include <sched.h>
#include <string>
#include <thread>
#include <time.h>
#include <unistd.h>
#include <utility>

namespace report {
inline std::mutex guard;
inline std::FILE *file = nullptr;
inline size_t room = 200000;                    // bytes; about four hours of rows
inline std::string phone;                       // the latest word of Driver.java: battery, heat, refresh rate

inline void line(const char *text) {
    std::lock_guard lock(guard);
    const size_t n = std::strlen(text) + 1;
    if (!file || n > room) return;
    room -= n;
    std::fprintf(file, "%s\n", text);
    std::fflush(file);                          // a crash must not take the report along
}
[[gnu::format(printf, 1, 2)]] inline void say(const char *format, ...) {
    char text[600];
    va_list args;
    va_start(args, format);
    std::vsnprintf(text, sizeof text, format, args);
    va_end(args);
    line(text);
}
inline void note(const char *text) {
    std::lock_guard lock(guard);
    phone = text;
}
// Android drops stderr, and with it every word of the renderer on what went wrong. Keep the renderer's lines.
inline bool wanted(const std::string &text) {
    for (const char *start : {"[gpu]", "[gs]", "[ordered-device]", "[wgpu]"}) if (text.rfind(start, 0) == 0) return true;
    return text.find("panicked") != std::string::npos || text.find("rror") != std::string::npos;
}
inline void listen() {
    int ends[2];
    if (pipe(ends)) return;
    dup2(ends[1], STDERR_FILENO);
    close(ends[1]);
    std::setvbuf(stderr, nullptr, _IOLBF, 4096);
    std::thread([in = ends[0]] {
        std::string text;
        char part[4096];
        unsigned kept = 0, more = 0;            // more: a panic explains itself in the next line, a driver gives its date there
        for (ssize_t n; (n = read(in, part, sizeof part)) > 0 || (n < 0 && errno == EINTR);) {
            for (ssize_t i = 0; i < n; ++i) {
                if (part[i] != '\n') { if (text.size() < 400) text += part[i]; continue; }
                const bool take = wanted(text) || more;
                more = text.find("panicked") != std::string::npos ? 2 : text.find("Driver Build") != std::string::npos ? 3 : more ? more - 1 : 0;
                if (take && kept < 80) ++kept, line(text.c_str());
                text.clear();
            }
        }
    }).detach();
}
inline void open(const std::string &path) {
    file = std::fopen(path.c_str(), "a");
    if (file) listen();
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
// Clocks of the core clusters in MHz, "-" where the phone does not tell.
inline std::string clocks(const char *what) {
    std::string all;
    for (int i = 0; i < 16; ++i) {
        char name[96];
        std::snprintf(name, sizeof name, "/sys/devices/system/cpu/cpufreq/policy%d/%s", i, what);
        int khz = 0;
        if (std::FILE *f = std::fopen(name, "r")) {
            if (std::fscanf(f, "%d", &khz) == 1) all += (all.empty() ? "" : "/") + std::to_string(khz / 1000);
            std::fclose(f);
        }
    }
    return all.empty() ? "-" : all;
}
// The core a thread of this app ran on last.
inline char core(pid_t thread) {
    char name[64], text[512];
    std::snprintf(name, sizeof name, "/proc/self/task/%d/stat", int(thread));
    int where = -1;
    if (std::FILE *f = thread ? std::fopen(name, "r") : nullptr) {
        text[std::fread(text, 1, sizeof text - 1, f)] = 0;
        std::fclose(f);
        const char *at = std::strrchr(text, ')');   // field 2 is the name; the core is field 39
        for (int i = 2; at && i < 39; ++i) at = std::strchr(at + 1, ' ');
        if (at) where = std::atoi(at + 1);
    }
    return where < 0 ? '-' : where < 10 ? char('0' + where) : char('a' + where - 10);
}

// mobile-fast.hpp tells each of its threads apart by name.
inline std::atomic<int> vectors_id{0}, drawing_id{0};
inline void thread(const char *name) { (*name == 'v' ? vectors_id : drawing_id) = gettid(); }

inline void header() {
    say("Page %ld bytes, %ld cores, highest clocks %s MHz", sysconf(_SC_PAGESIZE), sysconf(_SC_NPROCESSORS_CONF),
        clocks("cpuinfo_max_freq").c_str());
}

struct Counts {
    uint64_t frames = 0, missed = 0, xruns = 0, left = 0, pictures = 0, vu1 = 0, vu0 = 0, ee = 0;
};
struct Session {
    const unsigned rate;                        // fields per second of the console
    pthread_t vectors{}, drawing{};
    bool threads = false;
    const pid_t own = gettid();
    Counts last{};
    std::array<double, 4> times{};              // wall, then CPU of the three threads
    std::array<std::string, 3> cores;
    unsigned fields = 0, late = 0;
    double before = 0, worst = 0, played = 0, all_fields = 0, busy = 0;

    explicit Session(unsigned rate) : rate(rate) {
        say("Rows: seconds played, speed, longest field in ms and how many took over 100 ms, sound gaps, sound pieces lost, "
            "pictures left out of all, CPU ms per field of game/vectors/drawing, ms per field the game held back, "
            "cores of the three threads once a second, clocks in MHz, interpreted VU1/VU0/EE calls, phone");
    }
    std::array<double, 4> clock() const {
        return {ms(CLOCK_MONOTONIC), ms(CLOCK_THREAD_CPUTIME_ID), threads ? cpu(vectors) : 0, threads ? cpu(drawing) : 0};
    }
    // The game was paused: start the row again.
    void reset(const Counts &now) {
        times = clock();
        before = times[0];
        last = now;
        fields = late = 0;
        worst = busy = 0;
        for (auto &c : cores) c.clear();
    }
    void field(const Counts &now, double waited) {   // waited: ms the pacing slept
        const double t = ms(CLOCK_MONOTONIC);
        if (!before) return reset(now);
        const double took = t - before;
        before = t;
        worst = std::max(worst, took);
        late += took > 100;
        busy += waited;
        if (++fields % rate == 0) {
            cores[0] += core(own);
            cores[1] += core(vectors_id);
            cores[2] += core(drawing_id);
        }
        if (fields < 10 * rate) return;
        const auto c = clock();
        const double wall = c[0] - times[0];
        played += wall / 1e3;
        all_fields += fields;
        std::string said;
        { std::lock_guard lock(guard); said = phone; }
        say("%5.0f %6.2f%% %4.0f/%u gaps %llu lost %llu left %llu/%llu cpu %.1f/%.1f/%.1f free %.1f cores %s/%s/%s MHz %s int %llu/%llu/%llu %s",
            played, fields * 1e5 / rate / wall, worst, late, (unsigned long long)(now.xruns - last.xruns),
            (unsigned long long)(now.missed - last.missed), (unsigned long long)(now.left - last.left),
            (unsigned long long)(now.pictures - last.pictures), (c[1] - times[1]) / fields, (c[2] - times[2]) / fields,
            (c[3] - times[3]) / fields, busy / fields, cores[0].c_str(), cores[1].c_str(), cores[2].c_str(),
            clocks("scaling_cur_freq").c_str(), (unsigned long long)(now.vu1 - last.vu1), (unsigned long long)(now.vu0 - last.vu0),
            (unsigned long long)(now.ee - last.ee), said.c_str());
        reset(now);
    }
    void end(const Counts &now, const std::string &why) {
        say("End: %.0f s in full rows at %.3f%%, %llu sound gaps, %.3f s of sound for %.3f s of game; %s", played,
            played ? all_fields * 100 / rate / played : 0., (unsigned long long)now.xruns, now.frames / 48000.,
            double(all_fields) / rate, why.c_str());
    }
};
}
