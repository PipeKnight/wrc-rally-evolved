// The app's own driver on Linux, for correctness checks and processor profiles without a phone. See ../host.sh.
#include "driver.cpp"
#include <csignal>
#include <sys/syscall.h>
#include <sys/time.h>
#include <ucontext.h>

// HOST_PROFILE=FROM,TO writes FOLDER/samples.txt: one line per millisecond of processor time in these fields, with the
// thread and the address. ../host-profile.py turns them into names.
namespace samples {
struct Sample { int thread; uint64_t pc; };
Sample *list;
std::atomic<unsigned> used{0};
constexpr unsigned most = 1u << 20;
unsigned from = ~0u, to = 0;
void take(int, siginfo_t *, void *context) {
    const auto field = ps2::frames_run();
    if (field < from || field >= to) return;
    const unsigned i = used++;
    if (i < most) list[i] = {int(syscall(SYS_gettid)), uint64_t(static_cast<ucontext_t *>(context)->uc_mcontext.gregs[REG_RIP])};
}
void start() {
    const char *range = std::getenv("HOST_PROFILE");
    if (!range || std::sscanf(range, "%u,%u", &from, &to) != 2) return;
    list = new Sample[most]{};
    struct sigaction action{};
    action.sa_sigaction = take;
    action.sa_flags = SA_SIGINFO | SA_RESTART;
    sigaction(SIGPROF, &action, nullptr);
    const itimerval every{{0, 1000}, {0, 1000}};
    setitimer(ITIMER_PROF, &every, nullptr);
}
void save(const std::string &folder) {
    if (!list) return;
    setitimer(ITIMER_PROF, std::array<itimerval, 1>{}.data(), nullptr);
    std::ofstream out(folder + "/samples.txt");
    std::ifstream maps("/proc/self/maps");
    std::string line;
    while (std::getline(maps, line)) if (line.find('/') != line.npos) out << "map " << line << "\n";
    out << std::hex;
    for (unsigned i = 0; i < std::min<unsigned>(used, most); ++i) out << list[i].thread << ' ' << list[i].pc << '\n';
}
}

int main(int argc, char **argv) {
    if (argc != 3) { std::fprintf(stderr, "usage: host DISC FOLDER   (FOLDER holds bench.txt)\n"); return 2; }
    setenv("BENCH_DIR", argv[2], 1);
    const int fd = ::open(argv[1], O_RDONLY);
    if (fd < 0) { std::perror(argv[1]); return 2; }
    active = true;
    samples::start();
    JNIEnv env;
    const auto reason = play(&env, nullptr, fd, std::string(argv[2]) + "/card.ps2", true, false, false, false);
    ordered_strip::report();
    std::fprintf(stderr, "[host] %s\n", reason.c_str());
    samples::save(argv[2]);
    std::fflush(nullptr);
    _exit(reason == "Bench complete" ? 0 : 1);      // the vector thread sleeps until the process ends
}
