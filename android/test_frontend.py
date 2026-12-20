import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from frontend_summary import analyze
from profile_frontend import generate

class FrontendProbe(unittest.TestCase):
    def test_exact_reuse(self):
        cc=shutil.which("c++")
        if not cc:
            self.skipTest("C++ compiler required")
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp)
            (d/"ps2").mkdir()
            (d/"ps2/system.hpp").write_text("#pragma once\n")
            (d/"probe.cpp").write_text("""
#define PROBE_START 10
#define PROBE_END 12
#include "frontend_profile.hpp"
int main() {
    using namespace pilot_frontend;
    char a[128]{}, b[128]{};
    b[127]=1;
    auto& p=state();
    p.input(9,a,128);
    p.input(10,a,128);
    p.input(10,a,128);
    p.input(10,b,128);
    p.input(10,b,32);
    { Measure m(10); kick(7); m.identify(1,8); kick(1); }
    p.input(11,b,128);
    b[0]=1;
    p.input(11,b,128);
    { Measure m(11); m.identify(1,8); kick(2); }
    p.advance(12);
    p.advance(13);
}
""")
            subprocess.run([cc,"-std=c++20","-I",str(d),"-I",str(Path(__file__).parent),
                            str(d/"probe.cpp"),"-o",str(d/"probe")],check=True)
            s=analyze(subprocess.run([str(d/"probe")],check=True,capture_output=True,text=True).stderr)
            self.assertEqual([s[k] for k in ("unpack","bulk","unique","repeated","reused")],
                             [672,640,512,384,256])
            self.assertEqual(s["entries"][0]["calls"],2)
            self.assertEqual(s["entries"][0]["kick_bytes"],160)

    def test_summary(self):
        one = "[arch-vu] key=000000000000000A pc=0008 calls=5 cpu_ns=1000000 kick_qwords=64 kicks=1\n"
        two = "[arch-vu] key=000000000000000A pc=0010 calls=6 cpu_ns=3000000 kick_qwords=0 kicks=0\n"
        header = "[arch-summary] start=30 end=32 fields=2 unpack=1024 bulk=768 repeated=384 unique=512 reused=128 programs=2\n"
        data = one+two+header
        stats=analyze(data)
        self.assertEqual(stats["repeated_bulk_pct"],50.0)
        self.assertEqual(stats["reused_unique_pct"],25.0)
        self.assertEqual(stats["entries"][0]["pc"],"0010")
        self.assertEqual(stats["entries"][0]["cpu_pct"],75.0)
        self.assertEqual(stats["attributed_cpu_ms_per_field"],2.0)
        self.assertEqual(stats["output_kib_per_field"],0.5)
        for bad in (data+data, one+header, one+one+header, data.replace("fields=2","fields=0"),
                    data.replace("repeated=384","repeated=990"), one):
            with self.assertRaises(ValueError):
                analyze(bad)

    def test_stage(self):
        if not Path("engine/runtime/src/vu_micro.cpp").exists():
            self.skipTest("local pinned engine required")
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            for game in ["wrc","sega","rre","toca2","toca3"]:
                backend="engine-wrc" if game=="wrc" else "engine"
                generate(Path(backend)/"runtime/src",out,game)
                self.assertIn("pilot_frontend::kick(count)",(out/"vu_micro.cpp").read_text())
                vu=(out/"vu_micro.cpp").read_text()
                self.assertLess(vu.index("pilot_frontend::Measure scope"),vu.index("e.function(g_vu1, g_vu1_mem)"))
                self.assertLess(vu.index("e.function(g_vu1, g_vu1_mem)"),vu.index("scope.identify"))
                self.assertIn("unit == 1 && !dry",(out/"vif.cpp").read_text())
                self.assertIn('out=$tmp/packages/',(out/"link.sh").read_text())
                self.assertIn('cd $tmp/packages/',(out/"package.sh").read_text().replace('"',''))
