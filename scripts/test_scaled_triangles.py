"""Exercise the primitive and batch guards from the pinned ps2nr SDK."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest


def renderer():
    return runpy.run_path(str(Path(__file__).with_name("test_road_joins.py")))["renderer"]()[:2]


class TriangleBatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code, cls.shader = renderer()

    def test_pipelines(self):
        self.assertIn('set(native32 != 0, "NATIVE32"', self.code)
        self.assertIn("std::swap(g_raster_native_tri, triangles);", self.code)
        self.assertIn("std::swap(a.triangles, b.triangles);", self.code)
        self.assertIn("optional(set.triangles, 2)", self.code)
        self.assertIn("return g_raster_native_tri[c.strips];", self.code)
        self.assertEqual(self.code.count("c.native_tri != current_native_tri"), 2)
        self.assertEqual(self.code.count("current_native_tri = c.native_tri;"), 2)
        self.assertIn("check_triangles(b, rec, flags, v);", self.code)
        self.assertIn("check_triangles(b, dst, flags, v + i);", self.code)
        self.assertIn("b.prims.clear();\n    b.only_triangles = true;", self.code)
        self.assertIn("kSelfTex = 0x200u, kStripCoverage = 0x400u", self.code)
        self.assertIn("override NATIVE32: u32 = 0u;", self.shader)
        self.assertIn("select(data[p + 1u] & 0xFFu, 0u, NATIVE32 == 2u)", self.shader)
        self.assertIn("let rect = NATIVE32 != 2u &&", self.shader)
        self.assertIn("let old = depth_at(k) & s.zmax;", self.shader)
        self.assertIn("self_tex = (data[p + 1u] & 0x200u)", self.shader)

    def test_scaled_triangle_selection(self):
        added = self.code
        first = added.index("    b.only_triangles &=")
        last = added.index("\n    }", first) + len("\n    }")
        guard = added[first:last]
        first = added.index("    const bool native_tri =")
        dispatch = added[first:added.index(";", first)+1]
        first = added.index("    bool native32 = g_raster_native32[0]")
        target = added[first:added.index("    const bool native_tri =", first)]
        compiler = os.environ.get("CXX") or shutil.which("clang++") or shutil.which("g++")
        if not compiler:
            self.skipTest("C++ compiler unavailable")
        source = r"""
#include <cassert>
#include <initializer_list>
#include <cstddef>
struct Vertex { unsigned x, y, z; };
struct Batch { bool only_triangles = true; };
constexpr unsigned kKindMask = 255, kUpscaledSource = 256, kSelfTex = 512, kStripCoverage = 1024;
constexpr unsigned PSMCT32 = 0, PSMZ32 = 0x30, kSetupWords = 40;
namespace hw { bool enabled() { return false; } }
bool target_ok(unsigned g_scale, unsigned color, unsigned depth, unsigned mask,
               unsigned mip_offset = 0xFFFFFFFFu, bool g_live = false) {
    struct Setups {
        unsigned data[2*kSetupWords]{};
        unsigned size() const { return 2*kSetupWords; }
        unsigned &operator[](std::size_t i) { return data[i]; }
    };
    struct { unsigned fpsm, zpsm; Setups setups; } b{color, depth, {}};
    b.setups[kSetupWords + 7] = mask << 28;
    const bool g_raster_native32[] = {true};
""" + target + r"""
    return native32;
}
bool eligible(unsigned g_scale, unsigned type, unsigned flags, const Vertex *v,
              unsigned prims = 1, bool prior = true, bool native32 = true,
              bool available = true) {
    Batch b{prior};
    const bool g_raster_native_tri[] = {available};
    const unsigned rec[] = {0, type};
""" + guard + "\n" + dispatch + r"""
    return native_tri;
}
int main() {
    assert(target_ok(1,0,0x30,0));
    assert(target_ok(6,0,0x30,1));
    assert(!target_ok(8,0,0x30,0));
    assert(!target_ok(6,1,0x30,0));
    assert(!target_ok(6,0,0x31,0));
    assert(!target_ok(6,0,0x30,2));
    assert(!target_ok(6,0,0x30,3));
    assert(!target_ok(6,0,0x30,0,0));
    assert(!target_ok(6,0,0x30,0,0xFFFFFFFFu,true));
    Vertex scene[] = {{0,0,1},{5,1,1},{2,4,1}};
    Vertex ui[] = {{0,0,1},{4,0,1},{0,4,1}};
    assert(eligible(6,0,2,scene));
    assert(eligible(6,kSelfTex,2,scene));
    assert(!eligible(6,0,2,ui));
    assert(eligible(6,0,0,ui));
    ui[0].z++;
    assert(eligible(6,0,2,ui));
    assert(!eligible(6,0,2,scene,100,false));
    assert(!eligible(6,0,2,scene,100,true,false));
    assert(!eligible(6,0,2,scene,100,true,true,false));
    for (unsigned kind : {1u,2u,3u,kUpscaledSource,kStripCoverage})
        assert(!eligible(6,kind,2,scene,100));
    assert(!eligible(1,0,2,scene,63));
    assert(eligible(1,0,2,scene,64));
    assert(!eligible(1,kStripCoverage,2,scene,64));
    // Keep the original skewed depths and also enumerate x, y and z independently.
    unsigned rejected = 0;
    for (unsigned shape = 0; shape < 4096 + 27*27*27; ++shape) {
        Vertex a[3] = {};
        unsigned value = shape >= 4096 ? shape - 4096 : 0;
        for (int i=0; i<3; ++i) {
            unsigned bits = shape < 4096 ? shape >> (4*i) : value % 27;
            value /= 27;
            a[i] = {bits % 3, (bits / 3) % 3, bits / 9};
        }
        bool flatZ = a[0].z == a[1].z && a[0].z == a[2].z;
        bool rectangle = false;
        for (int i=0; i<3; ++i)
            for (int j=0; j<3; ++j)
                rectangle |= a[i].x == a[(i+1)%3].x && a[j].y == a[(j+1)%3].y;
        const bool selected = eligible(6,0,2,a);
        assert(selected == !(flatZ && rectangle));
        if (shape >= 4096 && !selected) ++rejected;
    }
    assert(rejected == 1323);
}
"""
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / ("triangles.exe" if os.name == "nt" else "triangles")
            src = Path(folder) / "triangles.cpp"
            src.write_text(source, encoding="utf-8")
            subprocess.run([compiler, "-std=c++17", str(src), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
