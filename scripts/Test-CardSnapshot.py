"""Exercise the desktop SIO2 writer in a prepared backend without opening any real card.

Run python scripts/Test-CardSnapshot.py BACKEND [--compiler clang++] after setup.
BACKEND is the patched source directory containing runtime/src/iop/sio2.cpp.
"""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HARNESS = r"""
#include <algorithm>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <functional>
#include <future>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace os { struct FileLock {}; }
struct { std::function<void()> on_memcard_saved; } g_options;
namespace {
@card@
Card g_card;
std::vector<std::uint8_t> expected;
std::promise<void> entered, resume;
std::vector<int> writes;
bool fail_next = false, throw_next = false, block_first = true;
void test_hook(Card &) {}
bool write_card_file(Card &, const std::vector<std::uint8_t> &data, bool) {
    if (block_first) {
        block_first = false;
        entered.set_value();
        assert(resume.get_future().wait_for(std::chrono::seconds(10)) == std::future_status::ready);
        assert(std::all_of(data.begin(), data.end(), [](auto b) { return b == 1; }));
    } else {
        assert(data == expected);
    }
    if (throw_next) { throw_next = false; throw 1; }
    if (fail_next) { fail_next = false; return false; }
    writes.push_back(data.front());
    return true;
}
@writer@
void change(int seed) {
    auto &c = g_card;
    std::lock_guard<std::mutex> hold(c.lock);
    std::fill(c.data.begin(), c.data.end(), seed);
    c.quiet = 0;
    c.dirty = true;
    expected = c.data;
}
void frames(int n) { while (n--) flush_cards(); }
int main() {
    auto &c = g_card;
    c.present = true;
    c.file = "test.ps2";
    c.data.resize(8650752);
    const auto caller = std::this_thread::get_id();
    int callbacks = 0;
    g_options.on_memcard_saved = [&] {
        assert(std::this_thread::get_id() == caller);
        ++callbacks;
    };

    change(1);
    frames(50);
    assert(entered.get_future().wait_for(std::chrono::seconds(5)) == std::future_status::ready);
    change(2);
    frames(500);
    assert(c.dirty && c.pending && callbacks == 0);
    resume.set_value();
    flush_cards_now(false);
    assert((writes == std::vector<int>{1, 2}) && callbacks == 2);

    for (int f = 0; f < 50; ++f) {
        change(f);
        frames(f);
        assert(!c.pending && c.dirty);
        change(f + 100);
        frames(49);
        assert(!c.pending && c.dirty && c.staging.size() == 31 * 270336);
        frames(1);
        assert(c.pending && !c.dirty);
        c.writer.wait();
        frames(1);
        assert(!c.pending && c.staging.empty());
        frames(149);
        assert(c.staging.capacity() >= c.data.size());
        frames(1);
        assert(c.staging.capacity() == 0);

        change(f + 200);
        frames(f);
        change(f + 201);
        flush_cards_now(f % 2);
        assert(!c.dirty && !c.pending && callbacks == 4 + 2 * f);
    }
    for (int i = 0; i < 2; ++i) {
        change(17 + i);
        fail_next = i == 0;
        throw_next = i == 1;
        frames(50);
        c.writer.wait();
        frames(1);
        assert(!c.pending && c.dirty && callbacks == 102 + i);
        frames(50);
        flush_cards_now(false);
        assert(!c.dirty && !c.pending && callbacks == 103 + i);
    }
    change(8);
    frames(36);
    c.staging.clear();  // Incomplete staging must fall back to the full live image.
    frames(14);
    flush_cards_now(false);
    assert(callbacks == 105 && writes.size() == 105);
    puts("PASS interrupted snapshots, blocked writer, retry, shutdown, idle release and callbacks");
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", type=Path)
    parser.add_argument("--compiler", default=os.environ.get("CXX", "c++"))
    args = parser.parse_args()
    source = (args.backend / "runtime/src/iop/sio2.cpp").read_text(encoding="utf-8")
    card = source[source.index("struct Card {"):source.index("std::uint32_t g_send3")]
    writer = source[source.index("void card_result("):source.index("// After a crash.")]
    with tempfile.TemporaryDirectory() as temp:
        file = Path(temp) / "card.cpp"
        file.write_text(HARNESS.replace("@card@", card).replace("@writer@", writer), encoding="utf-8")
        exe = file.with_suffix(".exe" if os.name == "nt" else ".out")
        subprocess.run([args.compiler, "-std=c++20", "-pthread", "-O2", "-Wall", "-Wextra", "-Werror",
                        *(["-static"] if os.name == "nt" else []), str(file), "-o", str(exe)], check=True)
        result = subprocess.run([exe], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise SystemExit(result.stderr or f"Writer test failed with status {result.returncode}")
        print(result.stdout.strip())


if __name__ == "__main__":
    main()
