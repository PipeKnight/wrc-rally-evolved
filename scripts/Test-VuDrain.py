"""Compile the desktop VU1 worker and drain against a controlled build callback."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile


HARNESS = r"""
#include <algorithm>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <future>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>
using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;
struct Program {};
struct Timing { double generate{}, compile{}, link{}; };
namespace fs { using path = std::string; }
namespace ps2::os { std::string utf8(std::string p) { return p; } }
namespace crash {
enum class Thread { LiveVu };
void enter_thread(Thread) {}
void test_poll(Thread) {}
}
double seconds_since(Clock::time_point) { return 0.; }
std::string hex(std::uint64_t, int) { return {}; }
void say(const char*, ...) {}
@state@
State *g;
std::promise<void> started, release;
std::vector<std::uint64_t> seen;
bool fail = false;
bool build(const std::vector<Pending>& batch, const std::string&, Timing&, std::size_t&) {
    if (seen.empty()) {
        started.set_value();
        release.get_future().wait();
    }
    for (const auto& job : batch) seen.push_back(job.key);
    return !fail;
}
@worker@
@drain@
int main(int argc, char**) {
    State state;
    g = &state;
    fail = argc > 1;
    assert(!drain());
    g->worker = true;
    assert(drain());
    g->delay_ms = 4000;
    g->first_chunk = g->chunk = 1;
    g->pending.resize(2);
    g->pending[0].key = 1;
    g->pending[1].key = 2;
    g->calls[2] = 4;
    std::thread consumer(worker);
    auto building = started.get_future();
    // Neither ordinary notifications nor elapsed time this short should
    // skip collection until setup explicitly asks for a drain.
    g->wake.notify_one();
    assert(building.wait_for(50ms) == std::future_status::timeout);
    const auto t = Clock::now();
    auto finish = std::async(std::launch::async, drain);
    const bool prompt = building.wait_for(2s) == std::future_status::ready;
    building.wait();
    const auto delay = std::chrono::duration_cast<std::chrono::microseconds>(Clock::now()-t);
    assert(finish.wait_for(30ms) == std::future_status::timeout);
    release.set_value();
    assert(finish.get() == !fail);
    {
        std::lock_guard lock(g->mutex);
        g->stopping = true;
        g->wake.notify_one();
    }
    consumer.join();
    assert((seen == std::vector<std::uint64_t>{2,1}));
    std::printf("drain to first build %lld us, failure injection %d\n",
                static_cast<long long>(delay.count()), int(fail));
    return prompt ? 0 : 1;
}
"""

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", type=Path)
    parser.add_argument("--compiler", default="clang++")
    args = parser.parse_args()
    src = (args.backend / "runtime/src/vu_live.cpp").read_text(encoding="utf-8")
    state = src[src.index("struct Pending {"):src.index("State *g =")]
    worker = src[src.index("void worker() {"):src.index("void stop() {", src.index("void worker() {"))]
    drain = src[src.index("bool drain() {"):src.rindex("void note_call(")]
    with tempfile.TemporaryDirectory() as temp:
        cpp = Path(temp) / "worker.cpp"
        cpp.write_text(HARNESS.replace("@state@",state).replace("@worker@",worker)
                       .replace("@drain@",drain), encoding="utf-8")
        exe = cpp.with_suffix(".exe" if os.name == "nt" else ".out")
        subprocess.run([args.compiler,"-std=c++20","-pthread","-O2","-Wall","-Wextra","-Werror",
                        *(["-static"] if os.name == "nt" else []),str(cpp),"-o",str(exe)],check=True)
        for case in ([],["failure"]):
            subprocess.run([exe,*case],timeout=15,check=True)


if __name__ == "__main__":
    main()
