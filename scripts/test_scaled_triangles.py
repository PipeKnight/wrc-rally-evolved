"""Exercise the actual primitive and batch guards in the distributed GPU patch."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class TriangleBatchTests(unittest.TestCase):
    def test_scaled_triangle_selection(self):
        patches = Path(__file__).resolve().parents[1] / "patches"
        patch, = patches.glob("*-axis.patch")
        added = "\n".join(line[1:] for line in patch.read_text(encoding="utf-8").splitlines()
                          if line.startswith("+") and not line.startswith("+++"))
        first = added.index("    b.only_triangles &=")
        last = added.index("\n    }", first) + len("\n    }")
        guard = added[first:last]
        first = added.index("    const bool native_tri =")
        dispatch = added[first:added.index(";", first)+1]
        compiler = os.environ.get("CXX") or shutil.which("clang++") or shutil.which("g++")
        if not compiler:
            self.skipTest("C++ compiler unavailable")
        source = r"""
#include <cassert>
#include <initializer_list>
struct Vertex { unsigned x, y, z; };
struct Batch { bool only_triangles = true; };
constexpr unsigned kKindMask = 255, kUpscaledSource = 256, kStripCoverage = 512;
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
    Vertex scene[] = {{0,0,1},{5,1,1},{2,4,1}};
    Vertex ui[] = {{0,0,1},{4,0,1},{0,4,1}};
    assert(eligible(6,0,2,scene));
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
    for (unsigned shape = 0; shape < 4096; ++shape) {
        Vertex a[3] = {};
        for (int i=0; i<3; ++i) {
            unsigned bits = shape >> (4*i);
            a[i] = {bits % 3, (bits / 3) % 3, bits / 9};
        }
        bool flatZ = a[0].z == a[1].z && a[0].z == a[2].z;
        bool rectangle = false;
        for (int i=0; i<3; ++i)
            for (int j=0; j<3; ++j)
                rectangle |= a[i].x == a[(i+1)%3].x && a[j].y == a[(j+1)%3].y;
        assert(eligible(6,0,2,a) == !(flatZ && rectangle));
    }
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
