"""Private Android raster variants, staging and diagnostic tests."""
import unittest
from pathlib import Path
from raster_variant import prepare
from native_coverage import specialize
from mobile_geometry import integrate
from raster_report import groups

class AndroidVariants(unittest.TestCase):
    def test_wave(self):
        from native_wave import transform
        for backend in ("engine","engine-wrc"):
            path=Path("gpu-"+backend)/"gs_wgsl.cpp"
            if not path.is_file(): self.skipTest("local pinned GPU sources required")
            source=path.read_text()
            if "override MOBILE32: bool" in source and "fn shade_native_triangle(" not in source:
                # The older mixed pipeline can legally include sprites.
                with self.assertRaisesRegex(ValueError,"isolated 32-bit triangle"):
                    transform(source)
                continue
            result=transform(source)
            self.assertNotIn("shade_native_triangle(",result)
            self.assertEqual(source.count("plot(s,"),result.count("plot(s,"))
            # A miss must consume its triangle and each hit must be written
            # before the same lane tests its next triangle against depth.
            loop=result.split("while (h<end) {",1)[1]
            cursor=0
            for step in ("let p = prims","h += 1u","let lo =","edge_in(","!early(","hit=true","if (!hit)","plot(s,","return;"):
                cursor=loop.index(step,cursor)+len(step)
            with self.assertRaises(ValueError):
                transform(source.replace("    rt_copy = false;","    other = false;"))

    def test_geometry(self):
        sample="""void run_vu_thread() {
        out.flush();
        const auto start = std::chrono::steady_clock::now();
}
void post_present() {}
"""
        patched=integrate(sample)
        self.assertIn("std::memory_order_acquire) && in.empty()",patched)
        self.assertLess(patched.index("out.flush()"),patched.index("in.empty()"))
        self.assertEqual(patched,integrate(patched))
        with self.assertRaises(ValueError): integrate(sample.replace("out.flush()","out.clear()"))

    def test_quads(self):
        for size in (8,16):
            seen=set()
            for row in range(size//4):
                for col in range(size):
                    lane=row*size+col
                    x,y=lane%(size//2)*2,lane//(size//2)*2
                    for n in range(4):
                        p=x+(n&1),y+(n>>1)
                        self.assertNotIn(p,seen)
                        self.assertLess(max(p),size)
                        seen.add(p)
            self.assertEqual(len(seen),size*size)

    def test_variants(self):
        root=Path.cwd()
        refs=root/"control-1220"
        if not (refs/"control.cpp").is_file(): self.skipTest("local pinned GPU sources required")
        shader=specialize((root/"engine/runtime/src/gs/gpu/gs.wgsl.ref").read_text())
        cpp=(refs/"control.cpp").read_text()
        self.assertEqual(prepare(shader,cpp,"control"),(shader,cpp))
        for mode in ("late","pixel","quad"):
            result=prepare(shader,cpp,mode)
            self.assertEqual(prepare(*result,mode),result)
            with self.assertRaises(ValueError):prepare(*result,"control")
        late=prepare(shader,cpp,"late")[0]
        self.assertEqual(late.count("!early(base,"),4)
        self.assertLess(late.rindex("!early(base,"),late.rindex("covered_setup("))
        quad,host=prepare(shader,cpp,"quad")
        self.assertIn("!STRIPS && !SPLIT && ROWS * 4u == TILE",quad)
        self.assertIn("g_raster_strips_mip = make_pipeline(kRaster, true, false, true)",host)
        with self.assertRaises(ValueError):prepare(quad,cpp,"quad")
        fast=prepare(shader,cpp,"native32")
        self.assertIn("offset ^ 1536u",fast[0])
        self.assertIn("data[setups + 39u]",fast[0])
        self.assertIn("b.zpsm != PSMZ24 && b.zpsm != PSMZ32",fast[1])
        self.assertEqual(prepare(*fast,"native32"),fast)
        overlay=(refs/"wrc.cpp").read_text()
        other=specialize((root/"engine-wrc/runtime/src/gs/gpu/gs.wgsl.ref").read_text())
        with self.assertRaises(ValueError):prepare(other,overlay,"quad")
        result=prepare(other,overlay,"native32")
        self.assertEqual(prepare(*result,"native32"),result)
        self.assertIn('PS2_PILOT_NATIVE32',result[1])
        for sh,host in ((fast[0],cpp),(shader,fast[1]),(fast[0],result[1])):
            with self.assertRaises(ValueError): prepare(sh,host,"native32")

    def test_sparse_route_markers(self):
        from mobile_blocks import mobile_markers
        lines = ["[gpu] native-scale 32-bit color", "[mobile32] field=9900 batches=1 z=49",
                 "[mobile32] field=10000 batches=4097 z=48",
                 "[mobile32] field=10100 batches=8193 triangle_only=14328"]
        self.assertIsNone(mobile_markers(lines[:1],10000,10100))
        self.assertEqual(mobile_markers(lines,10000,10100),1)
        self.assertEqual(mobile_markers(lines,10100,10200),1)
        self.assertEqual(mobile_markers(lines,10200,10300),0)

    def test_mobile32_page(self):
        import re
        gs = Path("engine/runtime/src/gs")
        if not (gs/"gs.cpp").is_file():
            self.skipTest("local pinned GPU sources required")
        source = (gs/"gs.cpp").read_text()
        def table(name):
            definition = source.split("const int " + name + "[", 1)[1].split("=", 1)[1].split(";", 1)[0]
            return list(map(int, re.findall(r"[0-9]+", definition)))
        blocks, depth, cols = map(table, ("kBlock32", "kBlockZ32", "kColumn32"))
        for y in range(32):
            dy = ((y&1)<<1) | ((y&6)<<3) | ((y&8)<<4) | ((y&16)<<5)
            for x in range(64):
                dx = (x&1) | ((x&6)<<1) | ((x&8)<<3) | ((x&16)<<4) | ((x&32)<<5)
                block = (y//8)*8 + x//8
                word = (y%8//2)*16 + cols[(y%2)*8+x%8]
                self.assertEqual(dx | dy, blocks[block]*64 + word)
                self.assertEqual((dx | dy)^1536, depth[block]*64 + word)

    def test_short(self):
        from run_pilot import ROUTES,shortened
        route=ROUTES["wrc"]
        clipped=shortened(route,14600)
        self.assertEqual(clipped["limit"],14600)
        self.assertEqual(clipped["steps"][-1],[13600,1000,16384])
        self.assertEqual(route["limit"],15800)
        for end in (14501,14400,15900):
            with self.assertRaises(ValueError): shortened(route,end)

    def test_trace(self):
        rows=[f"{i} 3 raster 1500000 1024 4 800 3840 7000 0 1 3211520 18944 399" for i in range(8)]
        summary,details=groups(rows)
        self.assertEqual(summary["first"],0)
        self.assertEqual(details,[(("scene",1,0,49,18944),1.5,800.0)])
        with self.assertRaises(ValueError):groups(rows[:-1])
        with self.assertRaises(ValueError):groups([r.replace("399","901") for r in rows])
