"""Exercise the renderer in the same verified ps2nr archive as the launcher."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
import zipfile


def renderer():
    sdk = runpy.run_path(str(Path(__file__).with_name("ps2nr_sdk.py")))
    with tempfile.TemporaryDirectory() as folder:
        archive = sdk["obtain"](Path(folder) / "backend.zip")
        with zipfile.ZipFile(archive) as z:
            root = sdk["NAME"] + "/"
            if z.read(root + "PIPEKNIGHT").decode().splitlines() != [sdk["GAME"], sdk["REV"]]:
                raise ValueError("Wrong game or ps2nr revision")
            return tuple(z.read(root + name).decode("utf-8") for name in (
                "runtime/src/gs/gpu/gpu.cpp", "runtime/src/gs/gpu/gs.wgsl",
                "CMakeLists.txt", "tests/wrc_road.cpp"))


class RoadJoins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.host, cls.shader, cls.cmake, cls.readback = renderer()

    def test_shader_parameters(self):
        # Preserve the snapshot's partial-row decodes and deferred depth writes.
        self.assertIn("d.offset, d.words, d.v0, filtered}", self.host)
        self.assertIn("if (prm(4u) == 1u)", self.shader)
        self.assertIn("let y = prm(3u) + (i >> s.tw);", self.shader)
        self.assertIn("alias_list, alias_serial, alias_x, alias_y, alias_w, alias_h, joins}", self.host)
        self.assertIn("data[prm(16u) - 1u + (p - prm(1u)) / PRIM_WORDS]", self.shader)
        self.assertIn("let at = prm(10u) + (cy * prm(14u) + cx) * 2u;", self.shader)
        for key in ("AF_TAPS", "MIP_MODE"):
            self.assertIn(f'entry == kRaster, "{key}"', self.host)
            self.assertIn(f"override {key}:", self.shader)
        self.assertIn("max(AF_TAPS, 1u)", self.shader)
        self.assertIn("kSelfTex = 0x200u, kStripCoverage = 0x400u", self.host)
        self.assertIn("self_tex = (data[p + 1u] & 0x200u)", self.shader)
        self.assertIn("(data[p + 1u] & 0x400u)", self.shader)
        self.assertIn("!shadow_tie && !light_tie", self.shader)
        self.assertIn("ps2wrcroadtest EXCLUDE_FROM_ALL tests/wrc_road.cpp", self.cmake)
        self.assertIn("gpu::download(", self.readback)

    def test_decode_sizes(self):
        self.assertIn("if (!mip) rows_of(i, th, pv0, pv1);", self.host)
        self.assertIn("g_decoded_used += reserved;", self.host)
        self.assertIn("w[24] = o[24];", self.host)
        self.assertIn("e.order == order", self.host)
        self.assertIn("kept_room(order, offset)", self.host)
        for tw in range(5, 11):
            for th in range(5, 11):
                words = 1 << (tw + th)
                groups = words // 64
                self.assertEqual(min(groups, 1024) * ((groups + 1023) // 1024), groups)
                # The last 8x8 workgroup must end exactly at each level boundary.
                for n in range(4):
                    width, height = 1 << (tw - n), 1 << (th - n)
                    tile = 8 >> n
                    tx, ty = (groups - 1) % (1 << (tw - 3)), (groups - 1) >> (tw - 3)
                    self.assertEqual(((ty + 1) * tile - 1) * width + (tx + 1) * tile, width * height)
                self.assertLessEqual(sum(words >> (2 * n) for n in range(4)), 2 * words)

    def test_strip_pairing(self):
        first = self.host.index("static std::uint32_t road_joins(")
        guard = self.host[first:self.host.index("\n}", first) + 2]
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
