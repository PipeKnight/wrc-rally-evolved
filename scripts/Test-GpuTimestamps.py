"""Exercise the prepared GPU profiler with native and normalized timestamp periods."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile


TEST = r"""
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <limits>
@convert@
float period;
float wgpuQueueGetTimestampPeriod(int) { return period; }
void configure(float value) {
    period = value;
    int g_queue = 1;
    bool g_timestamps = true;
    @config@
}
int main() {
    configure(1.0f);
    assert(timestamp_ns(3, 10) == 7);
    assert(timestamp_ns(11, 10) == 0);
    assert(timestamp_ns(1, 1) == 0);
    configure(52.0833321f);
    assert(timestamp_ns(100, 19300) == 1000000);
    const auto near_end = UINT64_MAX - 100;
    assert(timestamp_ns(near_end, near_end + 12) == 625);
    configure(0.25f);
    assert(timestamp_ns(1, 41) == 10);
    for (float value : {0.0f, -1.0f, std::numeric_limits<float>::infinity(),
                        std::numeric_limits<float>::quiet_NaN()}) {
        configure(value);
        assert(timestamp_ns(0, 100) == 100);
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", type=Path)
    parser.add_argument("--compiler", default="clang++")
    args = parser.parse_args()
    src = (args.backend / "runtime/src/gs/gpu/gpu.cpp").read_text(encoding="utf-8")
    a = src.index("double g_timestamp_ns =")
    b = src.index("\n}", a) + 2
    c = src.index("#ifndef __EMSCRIPTEN__", src.index("g_queue = wgpuDeviceGetQueue(g_device);"))
    d = src.index("#endif", c) + 6
    assert src.count("timestamp_ns(t[") == 3
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "stamp.cpp"
        code = TEST.replace("@convert@", src[a:b]).replace("@config@", src[c:d])
        source.write_text("#include <initializer_list>\n" + code, encoding="utf-8")
        exe = source.with_suffix(".exe" if os.name == "nt" else ".out")
        subprocess.run([args.compiler, "-std=c++17", "-O2",
                        *(["-static"] if os.name == "nt" else []),
                        str(source), "-o", str(exe)], check=True)
        subprocess.run([exe], check=True, timeout=5)


if __name__ == "__main__":
    main()
