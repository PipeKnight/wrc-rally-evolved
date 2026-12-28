// The driver of the acceptance races. It sits beside an unchanged libdriver.so, the very file of the release candidate.
// Android resolves the calls of libdriver.so through this library first, because this one is loaded first (Pilot.java). So two functions
// of the runtime pass through here: one before the game starts, for the saved state, and one per field, for the pad.
// The plan is pilot.txt beside the TEST app's disc: "state FILE", "tape FILE", "road FILE", "player ADDRESS", "drive FIELD", "grip", "top",
// "brakes", "scale", "mirrored", "backwards", "rescue" (see ../bench/README.md), "wait SECONDS" before the race is loaded, "half true|false" for the checkbox (read by Pilot.java) and
// "last FIELD", where the session ends as if the player had left.
// Every write of the memory card is logged, and what the card holds at the start and at the end.
// "record 1" writes every vector program that has no translation into the folder vu1, "check 1" compares
// the translated ones with the interpreter (stderr.txt), "slow MS" names the
// threads that were busy in every field longer than that, "cores MASK" keeps the game's own threads on these cores (0x78: 3 to 6), which the
// player's app does not do, "profile FIELDS" samples the vector thread from the field "drive" on and writes where it was, as offsets into
// libdriver.so, to profile.bin, "log 1" keeps every word of the runtime in stderr.txt (the
// app's report leaves out the memory card), "env NAME=VALUE;..." sets switches of the runtime,
// "ram FIELD" writes the game's memory to ram.bin, "poke FIELD:ADDRESS=VALUE;..." changes words of it, for example the number of laps. None of them is for a race that counts.
#include "../bench/drive.hpp"
#include <algorithm>
#include <atomic>
#include <android/log.h>
#include <cstdlib>
#include <cstring>
#include <dirent.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <jni.h>
#include <map>
#include <sched.h>
#include <signal.h>
#include <sys/syscall.h>
#include <ucontext.h>
#include <sstream>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define SAY(...) __android_log_print(ANDROID_LOG_INFO, "Pilot", __VA_ARGS__)
#include "race_trace.hpp"
namespace ps2 {
std::uint64_t frames_run();
bool load_state(const std::uint8_t *data, std::size_t size);
void set_pad_buttons(std::uint16_t mask, int port);
void set_pad_pressure(int bit, std::uint8_t value, int port);
void set_pad_axis(int axis, std::uint8_t value, int port);
}
namespace frame_drop {        // what the app has really switched on
extern bool half, active;
extern unsigned limit;
extern std::uint64_t pictures, dropped;
}
extern "C" void Java_org_pipeknight_mobile_Driver_state(JNIEnv *, jclass, jint);

namespace {
std::string folder;
std::map<std::string, std::string> plan;
std::vector<bench::Row> tape;
bench::Drive drive;
RaceTrace trace;

long number(const char *key, long other) { return plan.count(key) ? std::strtol(plan[key].c_str(), nullptr, 0) : other; }
float metres(const char *key, float other) { return plan.count(key) ? std::strtof(plan[key].c_str(), nullptr) : other; }

template <class F> F real(const char *name) {
    static void *driver = dlopen("libdriver.so", RTLD_NOW | RTLD_NOLOAD);
    auto f = reinterpret_cast<F>(dlsym(driver, name));
    if (!f) SAY("no %s", name), std::abort();
    return f;
}

int megahertz(int policy) {
    int khz = 0;
    if (std::FILE *f = std::fopen(("/sys/devices/system/cpu/cpufreq/policy" + std::to_string(policy) + "/scaling_cur_freq").c_str(), "r")) {
        if (std::fscanf(f, "%d", &khz) != 1) khz = 0;
        std::fclose(f);
    }
    return khz / 1000;
}

// Milliseconds of processor time per field since the last call, for the busiest threads.
std::string busy(long fields) {
    static std::map<int, double> before;
    std::vector<std::pair<double, std::string>> all;
    if (DIR *dir = opendir("/proc/self/task")) {
        while (const dirent *e = readdir(dir)) {
            const int id = std::atoi(e->d_name);
            unsigned long long ran = 0, waited = 0;
            char name[32] = {};
            const std::string base = std::string("/proc/self/task/") + e->d_name;
            if (!id) continue;
            if (std::FILE *f = std::fopen((base + "/schedstat").c_str(), "r")) (void)!std::fscanf(f, "%llu %llu", &ran, &waited), std::fclose(f);
            if (std::FILE *f = std::fopen((base + "/comm").c_str(), "r")) (void)!std::fscanf(f, "%31[^\n]", name), std::fclose(f);
            const double now = double(ran) / 1e6;
            all.push_back({(now - std::exchange(before[id], now)) / double(fields), name + std::string(":") + e->d_name});
        }
        closedir(dir);
    }
    std::sort(all.rbegin(), all.rend());
    std::string out;
    char part[64];
    for (size_t i = 0; i < std::min<size_t>(6, all.size()); ++i) std::snprintf(part, sizeof part, " %.1f %s", all[i].first, all[i].second.c_str()), out += part;
    return out;
}

// Only the threads that do the work of the game: the ones of Android and of the sound stay where the system wants them.
void keep_on(unsigned mask) {
    cpu_set_t set;
    CPU_ZERO(&set);
    for (int c = 0; c < 32; ++c) if (mask >> c & 1u) CPU_SET(c, &set);
    if (DIR *dir = opendir("/proc/self/task")) {
        while (const dirent *e = readdir(dir)) {
            const int id = std::atoi(e->d_name);
            char name[32] = {};
            if (std::FILE *f = id ? std::fopen((std::string("/proc/self/task/") + e->d_name + "/comm").c_str(), "r") : nullptr) (void)!std::fscanf(f, "%31[^\n]", name), std::fclose(f);
            static std::map<int, bool> done;
            if ((!std::strncmp(name, "ps2 ", 4) || !std::strcmp(name, "Guest")) && !done[id]) done[id] = true, SAY("cores %#x for %s: %s", mask, name, sched_setaffinity(id, sizeof set, &set) ? "refused" : "set");
        }
        closedir(dir);
    }
}

// Where a thread spends its time: a timer that runs on the thread's own processor time interrupts it, and the handler notes the address.
// The kernel looks at such timers at its tick, so there is about one sample per tick, whatever the timer asks for.
struct Profile {
    static constexpr unsigned kMost = 1u << 18;
    static inline std::atomic<unsigned> count{0};
    static inline std::uintptr_t at[kMost], from[kMost];                             // the address, and the link register for time in a library's leaf
    timer_t timer{};
    bool on = false;
    static void note(int, siginfo_t *, void *context) {
        const auto &m = static_cast<ucontext_t *>(context)->uc_mcontext;
        if (const unsigned i = count.fetch_add(1, std::memory_order_relaxed); i < kMost) at[i] = m.pc, from[i] = m.regs[30];
    }
    void start(const char *thread) {
        int id = 0;
        if (DIR *dir = opendir("/proc/self/task")) {
            while (const dirent *e = readdir(dir)) {
                char name[32] = {};
                if (std::FILE *f = std::fopen((std::string("/proc/self/task/") + e->d_name + "/comm").c_str(), "r")) (void)!std::fscanf(f, "%31[^\n]", name), std::fclose(f);
                if (!std::strcmp(name, thread)) id = std::atoi(e->d_name);
            }
            closedir(dir);
        }
        struct sigaction act{};
        act.sa_sigaction = note, act.sa_flags = SA_SIGINFO | SA_RESTART | SA_ONSTACK;
        sigaction(SIGPROF, &act, nullptr);
        sigevent event{};
        event.sigev_notify = SIGEV_THREAD_ID, event.sigev_signo = SIGPROF, event.sigev_notify_thread_id = id;
        const clockid_t clock = clockid_t(~unsigned(id) << 3 | 6u);                  // the processor time of that thread, as pthread_getcpuclockid makes it
        const itimerspec every{{0, 1'000'000}, {0, 1'000'000}};
        on = id && !timer_create(clock, &event, &timer) && !timer_settime(timer, 0, &every, nullptr);
        SAY("profile of %s:%d %s", thread, id, on ? "started" : "refused");
    }
    void finish(const std::string &file) {
        if (!std::exchange(on, false)) return;
        timer_delete(timer);
        Dl_info driver{};
        dladdr(real<void *>("_ZN3ps214latch_pads_nowEv"), &driver);
        const auto base = reinterpret_cast<std::uintptr_t>(driver.dli_fbase);
        const unsigned n = std::min<unsigned>(count, kMost);
        std::ofstream out(file, std::ios::binary);
        for (unsigned i = 0; i < n; ++i) { const std::int64_t pair[2] = {std::int64_t(at[i] - base), std::int64_t(from[i] - base)}; out.write(reinterpret_cast<const char *>(pair), 16); }
        SAY("profile: %u samples of %u", n, count.load());
    }
};
Profile profile;

// What a card holds, in one line: FNV-1a of all bytes, the pages in use and the names of the saves.
std::string card_words(const std::uint8_t *data, std::size_t size) {
    std::uint32_t hash = 2166136261u, used = 0;
    for (std::size_t i = 0; i < size; ++i) hash = (hash ^ data[i]) * 16777619u;
    for (std::size_t page = 0; page + 512 <= size; page += 528) used += !std::all_of(data + page, data + page + 512, [](std::uint8_t b) { return b == 0xFF; });
    std::map<std::string, int> names;
    for (std::size_t i = 0; i + 32 < size; ++i) {                                    // BESLES-52638..., a directory entry's name
        const auto *t = reinterpret_cast<const char *>(data + i);
        if (t[0] != 'B' || t[2] != 'S' || (t[3] != 'L' && t[3] != 'C') || t[6] != '-') continue;
        std::string name;
        while (name.size() < 32 && t[name.size()] > ' ' && t[name.size()] < 127) name += t[name.size()];
        if (name.size() >= 12) ++names[name];
    }
    char text[80];
    std::snprintf(text, sizeof text, "%zu bytes, sum %08X, %u pages in use, saves:", size, hash, used);
    std::string out = text;
    for (const auto &[name, times] : names) out += " " + name;
    return out + (names.empty() ? " none" : "");
}
void card_now(const char *when) {
    std::vector<std::uint8_t> image;
    if (real<bool (*)(std::vector<std::uint8_t> &, bool)>("_ZN3ps217memory_card_imageERNSt6__ndk16vectorIhNS0_9allocatorIhEEEEb")(image, true))
        SAY("card %s: %s", when, card_words(image.data(), image.size()).c_str());
    else SAY("card %s: none in slot 1", when);
}

void read_plan() {
    char package[200] = {};
    if (std::FILE *f = std::fopen("/proc/self/cmdline", "r")) std::fread(package, 1, sizeof package - 1, f), std::fclose(f);
    folder = std::string("/storage/emulated/0/Android/data/") + package + "/files/";
    std::ifstream in(folder + "pilot.txt");
    for (std::string line; std::getline(in, line);) {
        std::istringstream words(line);
        std::string key, value;
        if (words >> key >> value) plan[key] = value;
    }
    drive.load(folder + plan["road"], uint32_t(number("player", 0)), int(number("rate", 50)));
    drive.scale(metres("scale", 1));
    drive.turn(number("backwards", 0), number("mirrored", 0));
    drive.help(unsigned(number("rescue", 0)));
    drive.race(metres("grip", 0), metres("top", 60), metres("brakes", .55f * metres("grip", 0)));
    std::ifstream rows(folder + plan["tape"]);
    for (std::string line; std::getline(rows, line);) {
        unsigned f;
        bench::Row r;
        std::istringstream words(line);
        if (!(words >> f >> r.mask >> r.lx >> r.ly >> r.gas >> r.brake) || f > 200000) continue;
        if (tape.size() <= f) tape.resize(f + 1, tape.empty() ? bench::Row{} : tape.back());
        tape[f] = r;
    }
    SAY("plan with %zu entries, %zu rows of tape", plan.size(), tape.size());
}
}

// "env" has to be there before the game's library starts: this library is loaded first.
static std::map<std::string, std::string> &planned() {
    static std::map<std::string, std::string> all;
    return all;
}
// The app sets some switches itself. This library's functions come first in the search, so the plan's value stays.
extern "C" [[gnu::visibility("default")]] int setenv(const char *name, const char *value, int overwrite) {
    static const auto libc = reinterpret_cast<int (*)(const char *, const char *, int)>(dlsym(dlopen("libc.so", RTLD_NOW), "setenv"));
    if (const auto mine = planned().find(name); mine != planned().end()) return libc(name, mine->second.c_str(), 1);
    return libc(name, value, overwrite);
}
[[gnu::constructor]] static void switches() {
    std::string app;
    std::getline(std::ifstream("/proc/self/cmdline"), app, '\0');
    std::ifstream in("/storage/emulated/0/Android/data/" + app + "/files/pilot.txt");
    for (std::string key, value; in >> key >> value;) {
        if (key != "env") continue;
        std::istringstream words(value);
        for (std::string one; std::getline(words, one, ';');)
            if (const auto at = one.find('='); at != one.npos) planned()[one.substr(0, at)] = one.substr(at + 1), setenv(one.substr(0, at).c_str(), "", 1);
    }
}

namespace ps2 {
// The app calls this once, after the boot and before the first field.
[[gnu::visibility("default")]] void set_pad_connected(int port, bool on) {
    real<void (*)(int, bool)>("_ZN3ps217set_pad_connectedEib")(port, on);
    read_plan();
    card_now("at the start");
    if (plan.count("skip")) frame_drop::limit = unsigned(number("skip", 0)), frame_drop::active = true;      // for a build that forgot to
    sleep(unsigned(number("wait", 0)));
    if (plan.count("record")) mkdir((folder + "vu1").c_str(), 0770), setenv("PS2_VU_RECORD", (folder + "vu1").c_str(), 1);   // vector programs without a translation
    if (plan.count("check") || plan.count("log"))
        if (const int f = open((folder + "stderr.txt").c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0660); f >= 0) dup2(f, STDERR_FILENO), close(f);
    if (plan.count("check")) setenv("PS2_VU_CHECK", "1", 1);        // every 64th call of a translated program is compared with the interpreter; the words go to stderr.txt
    if (!plan.count("state")) return;
    std::ifstream in(folder + plan["state"], std::ios::binary);
    std::vector<char> bytes((std::istreambuf_iterator<char>(in)), {});
    if (!load_state(reinterpret_cast<const std::uint8_t *>(bytes.data()), bytes.size())) SAY("cannot load the state"), std::abort();
    SAY("state at field %llu", (unsigned long long)frames_run());
    // "clock 60" or "clock 1200": trace the guest timer on an endurance grid.
    if (plan.count("clock") && (plan.count("record") || plan.count("check") ||
        !trace.start(long(frames_run()), number("player", 0), number("rate", 0),
                     number("clock", 0), number("last", 0)))) {
        SAY("invalid race clock plan");
        std::abort();
    }
}
// Every file the runtime replaces: the memory card and the copies of it.
namespace os {
[[gnu::visibility("default")]] bool replace_file(const std::string &target, const void *data, std::size_t size, std::string *why) {
    static const auto replace = real<bool (*)(const std::string &, const void *, std::size_t, std::string *)>(
        "_ZN3ps22os12replace_fileERKNSt6__ndk112basic_stringIcNS1_11char_traitsIcEENS1_9allocatorIcEEEEPKvmPS7_");
    static std::atomic<unsigned> count{0};
    const unsigned n = ++count;
    const std::string name = target.substr(target.rfind('/') + 1);
    SAY("write %u starts at field %llu: %s, %s", n, (unsigned long long)frames_run(), name.c_str(), card_words(static_cast<const std::uint8_t *>(data), size).c_str());
    timespec a{}, b{};
    clock_gettime(CLOCK_MONOTONIC, &a);
    std::string own;
    const bool ok = replace(target, data, size, why ? why : &own);
    clock_gettime(CLOCK_MONOTONIC, &b);
    struct stat file{};
    const long long there = stat(target.c_str(), &file) ? -1 : (long long)file.st_size;
    SAY("write %u ends at field %llu: %s after %.0f ms, %lld bytes in the file%s%s", n, (unsigned long long)frames_run(), ok ? "ok" : "FAILED",
        double(b.tv_sec - a.tv_sec) * 1e3 + double(b.tv_nsec - a.tv_nsec) / 1e6, there, ok ? "" : ", ", ok ? "" : (why ? *why : own).c_str());
    return ok;
}
}
// The app calls this in every field, after it has passed on the touches and the controller.
[[gnu::visibility("default")]] void latch_pads_now() {
    static const auto latch = real<void (*)()>("_ZN3ps214latch_pads_nowEv");
    const long f = long(frames_run());
    static const long from = number("drive", 1L << 30), last = number("last", 0);
    if (static const long slow = number("slow", 0); slow) {
        timespec t{};
        clock_gettime(CLOCK_MONOTONIC, &t);
        const double now = t.tv_sec * 1e3 + t.tv_nsec / 1e6;
        static double before = now;
        const double took = now - std::exchange(before, now);
        const std::string who = busy(1);
        if (took > double(slow)) SAY("long field %ld, %.0f ms, pictures %llu, ms of the threads:%s", f, took, (unsigned long long)frame_drop::pictures, who.c_str());
    }
    if (static const unsigned cores = unsigned(number("cores", 0)); cores && f % 50 == 0) keep_on(cores);
    if (static const long fields = number("profile", 0); fields) {
        if (f == from + 300) profile.start("ps2 vu1");
        if (f == from + 300 + fields) profile.finish(folder + "profile.bin");
    }
    if (static const long at = number("ram", 0); at && f == at)
        std::ofstream(folder + "ram.bin", std::ios::binary).write(reinterpret_cast<const char *>(g_ram), 32 << 20);
    if (static const long at = number("poke", 0); at && f == at) {      // "poke FIELD:ADDRESS=VALUE;ADDRESS=VALUE"
        std::istringstream words(plan["poke"].substr(plan["poke"].find(':') + 1));
        for (std::string one; std::getline(words, one, ';');) {
            char *end = nullptr;
            const std::uint32_t where = std::uint32_t(std::strtoul(one.c_str(), &end, 0)), what = std::uint32_t(std::strtoul(*end ? end + 1 : end, nullptr, 0));
            std::uint32_t was = 0;
            std::memcpy(&was, g_ram + (where & 0x1FFFFFC), 4);
            std::memcpy(g_ram + (where & 0x1FFFFFC), &what, 4);
            SAY("word %#x: %u is now %u", where, was, what);
        }
    }
    static const long seconds = number("clock", 0);
    if (seconds) trace.observe(f, g_ram);
    if (last && f >= last) {
        static bool told = false;
        if (!told && seconds) SAY("race clock %ld s: end ns %lld", seconds, trace.finish(folder + "race-clock.bin"));
        if (!told) card_now("at the end");
        if (!told) told = true, SAY("end at field %ld after %.0f m", f, drive.moved()), Java_org_pipeknight_mobile_Driver_state(nullptr, nullptr, 2);
    } else if (f >= from && drive.ready() || size_t(f) < tape.size()) {
        const bench::Row r = f >= from && drive.ready() ? drive() : tape[size_t(f)];
        if (seconds) trace.input(f, r.lx, r.gas);
        unsigned mask = r.mask;
        const auto pressure = [&](int bit, unsigned v) {
            if (v) mask |= 1u << bit;
            set_pad_pressure(bit, uint8_t(v), 0);
        };
        pressure(14, r.gas);
        pressure(15, r.brake);
        set_pad_buttons(uint16_t(mask), 0);
        set_pad_axis(2, uint8_t(r.lx), 0);
        set_pad_axis(3, uint8_t(r.ly), 0);
        if (f % 250 == 0 && !plan.count("slow")) SAY("field %ld, %.0f m, %.1f m/s, cores %d %d %d MHz", f, drive.moved(), drive.pace(), megahertz(0), megahertz(3), megahertz(7)), SAY("ms per field:%s", busy(250).c_str()),
            SAY("half %d, limit %u, left out %llu of %llu", frame_drop::half, frame_drop::limit, (unsigned long long)frame_drop::dropped, (unsigned long long)frame_drop::pictures);
    }
    latch();
}
}
