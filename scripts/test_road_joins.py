"""Compile the distributed road-edge matcher and exercise synthetic strips."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class RoadJoins(unittest.TestCase):
    def test_strip_pairing(self):
        patch, = (Path(__file__).resolve().parents[1] / "patches").glob("*-axis.patch")
        added = "\n".join(line[1:] for line in patch.read_text(encoding="utf-8").splitlines()
                          if line.startswith("+") and not line.startswith("+++"))
        first = added.index("static std::uint32_t road_joins(")
        guard = added[first:added.index("\n}", first) + 2]
        compiler = os.environ.get("CXX") or shutil.which("clang++") or shutil.which("g++")
        if not compiler:
            self.skipTest("C++ compiler unavailable")
        source = r"""
#include <cassert>
#include <cstdint>
#include <algorithm>
#include <string>
#include <vector>
namespace os { std::string env(const char*) { return ""; } }
namespace hw { bool enabled() { return false; } }
constexpr unsigned PSMCT32 = 0, PSMT8 = 19, kSetupWords = 40, kPrimWords = 28;
unsigned g_scale = 1;
bool g_live = false;
struct Batch { std::vector<unsigned> setups, prims; } g_batch;
struct Arena : std::vector<unsigned> {
    unsigned* grow(unsigned n) { auto i=size(); resize(i+n); return data()+i; }
} g_arena;
""" + guard + r"""
void strip(bool bottom, unsigned flags, unsigned addr) {
    auto base = g_batch.setups.size();
    g_batch.setups.resize(base + kSetupWords);
    auto* w = g_batch.setups.data() + base;
    w[0] = flags; w[2] = 8; w[7] = 4u << 24; w[14] = PSMT8;
    w[15] = 0x607; w[24] = 0x80000000u | addr;
    auto i = g_batch.prims.size();
    g_batch.prims.resize(i + kPrimWords);
    auto* p = g_batch.prims.data() + i;
    p[0] = base / kSetupWords;
    // Reverse winding on the matching edge. U and Q must match each end.
    p[4] = bottom ? 10 : 20; p[6] = bottom ? 20 : 10;
    p[5] = 30; p[7] = 30; p[8] = 40; p[9] = 80;
    p[15] = p[4]; p[18] = p[6]; p[17] = p[4]+1; p[20] = p[6]+1;
    p[16] = bottom ? p[17] : 0; p[19] = bottom ? p[20] : 0;
    p[22] = 1; p[23] = 2;
}
int main() {
    strip(false, 0x6A03, 0); strip(false, 0x4A4B, 16384);
    strip(true, 0x6A03, 32768); strip(true, 0x4A4B, 49152);
    auto original = g_batch;
    g_scale = 2; assert(!road_joins(4)); g_scale = 1;
    g_live = true; assert(!road_joins(4)); g_live = false;
    assert(!road_joins(2));
    assert(road_joins(4) == 1);
    assert(g_arena == std::vector<unsigned>({32768*4+1, 49152*4+1, 3, 16384*4+3}));
    assert(g_batch.prims == original.prims && g_batch.setups == original.setups);
    for (unsigned j : {1,4,5,6,7,15,16,17,18,19,20}) {
        g_batch = original;
        g_batch.prims[j] ^= 1;
        assert(!road_joins(3));
    }
    for (unsigned j : {0,2,3,7,14,15,24}) {
        g_batch = original;
        g_batch.setups[j] ^= (j == 24 ? 0x80000000u : j == 7 ? 1u<<24 : 1);
        assert(!road_joins(3));
    }
    g_batch = {};
    strip(true, 0x6A03, 0); strip(true, 0x6A03, 16384);
    assert(!road_joins(2));
    strip(false, 0x6A03, 32768);
    assert(road_joins(3) == 5);
    assert(g_arena[5] == 0 && g_arena[6] == 1);
}
"""
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / ("joins.exe" if os.name == "nt" else "joins")
            src = Path(folder) / "joins.cpp"
            src.write_text(source, encoding="utf-8")
            subprocess.run([compiler, "-std=c++17", str(src), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
