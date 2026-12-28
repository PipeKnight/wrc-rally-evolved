"""Check the Win32 frame timer with simulated wake, timeout and failure paths."""
from pathlib import Path
import argparse
import os
import subprocess
import tempfile


HARNESS = r"""
// Exercise the exact Win32 helper from the shared patch with a fake clock.
#include <cassert>
#include <cstdio>
#include <string>

using HANDLE = void *;
using DWORD = unsigned;
using LONGLONG = long long;
struct LARGE_INTEGER { LONGLONG QuadPart; };
constexpr DWORD TIMER_MODIFY_STATE = 2, SYNCHRONIZE = 0x100000;
constexpr DWORD CREATE_WAITABLE_TIMER_HIGH_RESOLUTION = 2;
constexpr DWORD WAIT_OBJECT_0 = 0, WAIT_TIMEOUT = 258;
constexpr bool FALSE = false;
static std::string mode;
static unsigned creates, arms, waits, closes;
static double remaining;
static unsigned pauses;
void YieldProcessor() { ++pauses; }

namespace ps2::os {
std::string env(const char *key) {
    assert(std::string(key) == "PS2_FRAME_TIMER");
    return mode == "disabled" ? "0" : "";
}
}

HANDLE CreateWaitableTimerExW(void *security, void *name, DWORD flags, DWORD access) {
    assert(!security && !name);
    assert(flags == CREATE_WAITABLE_TIMER_HIGH_RESOLUTION);
    assert(access == (TIMER_MODIFY_STATE | SYNCHRONIZE));
    ++creates;
    return mode == "unavailable" ? nullptr : &creates;
}

bool SetWaitableTimer(HANDLE h, LARGE_INTEGER *t, long period, void *callback, void *arg, bool resume) {
    assert(h == &creates && !period && !callback && !arg && !resume);
    assert(t->QuadPart < 0);
    const double lead = remaining + t->QuadPart / 10000.0;
    assert(lead >= 0.199 && lead <= 0.201);
    ++arms;
    return mode != "arm-failure";
}

DWORD WaitForSingleObject(HANDLE h, DWORD timeout) {
    assert(h == &creates && timeout > remaining && timeout <= remaining + 2.0);
    ++waits;
    if (mode == "timeout" || (mode == "recover" && waits % 3 != 0)) return WAIT_TIMEOUT;
    if (mode == "wait-failure") return ~0u;
    return WAIT_OBJECT_0;
}

void CloseHandle(HANDLE h) {
    assert(h == &creates && !closes);
    ++closes;
}

@clock@

int main(int argc, char **argv) {
    assert(argc == 2);
    mode = argv[1];
    for (double t : {-1.0, 0.0, 25.1, 99999.0})
        assert(!wait_for_frame_timer(t));
    assert(!creates);
    remaining = 1.05;
    const bool recheck = wait_for_frame_timer(remaining);
    if (mode == "success" || mode == "recover") {
        assert(recheck);
        for (double t : {1.5, 2.0, 16.666, 20.0, 25.0}) {
            remaining = t;
            assert(wait_for_frame_timer(t));
        }
        assert(creates == 1 && arms == 6 && waits == 6 && !closes);
        for (double t : {0.0001, 0.125, 0.25}) {
            remaining = t;
            assert(wait_for_frame_timer(t));
        }
        assert(pauses == 3 && arms == 6);
        for (double t : {0.2501, 0.75, 1.0}) {
            remaining = t;
            assert(wait_for_frame_timer(t));
        }
        assert(pauses == 3 && arms == 9 && waits == 9);
    } else if (mode == "timeout") {
        assert(recheck);
        assert(wait_for_frame_timer(remaining));
        assert(wait_for_frame_timer(remaining));
        assert(!wait_for_frame_timer(remaining));
        assert(creates == 1 && arms == 3 && waits == 3 && closes == 1);
    } else {
        const bool waited = mode == "wait-failure";
        assert(recheck == waited);
        assert(!wait_for_frame_timer(remaining));
        assert(creates == (mode == "disabled" ? 0u : 1u));
        assert(arms == (mode == "arm-failure" || waited ? 1u : 0u));
        assert(waits == (waited ? 1u : 0u));
        assert(closes == arms);
        assert(!wait_for_frame_timer(0.125) && !pauses);
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", type=Path)
    parser.add_argument("--compiler", default="clang++")
    args = parser.parse_args()
    window = (args.backend / "host/window.cpp").read_text(encoding="utf-8")
    start = window.index("static bool wait_for_frame_timer(")
    end = window.index("\n}", start) + 2
    assert window.count("if (wait_for_frame_timer(left_ms)) continue;") == 1
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "clock.cpp"
        source.write_text(HARNESS.replace("@clock@", window[start:end]), encoding="utf-8")
        binary = source.with_suffix(".exe" if os.name == "nt" else ".out")
        subprocess.run([args.compiler, "-std=c++17", "-O2",
                        *(["-static"] if os.name == "nt" else []),
                        str(source), "-o", str(binary)], check=True)
        for mode in ("success", "disabled", "unavailable", "arm-failure",
                     "timeout", "wait-failure", "recover"):
            subprocess.run([binary, mode], check=True, timeout=5)


if __name__ == "__main__":
    main()
