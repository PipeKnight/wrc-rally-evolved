import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from frontend_summary import analyze
from profile_frontend import generate

class FrontendProbe(unittest.TestCase):
    def test_ram_reads_watches_scratchpad_and_single_mmio_access(self):
        import toca_ram
        from pilot_manifest import file_hash
        base=Path("engine/runtime").resolve()
        cc=shutil.which("clang++") or shutil.which("c++")
        path=base/"src/memory.cpp"
        if not cc or not path.exists(): self.skipTest("staged runtime required")
        self.assertEqual(file_hash(path),toca_ram.MEMORY)
        code=path.read_text()
        start=code.index("namespace {\n\ninline bool scratchpad(")
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/"store_paths.hpp").write_text(code[start:code.index("void watch_span(",start)])
            for kind in ("live","shadow"):
                subprocess.run([cc,"-std=c++20","-O2","-fsanitize=address,undefined","-fno-sanitize-recover=all",
                                *(["-DTOCA_RAM_SHADOW"] if kind=="shadow" else []),"-I",d,"-I",base/"include",
                                toca_ram.SRC/"test_toca_ram.cpp","-o",d/kind],check=True)
                subprocess.run([d/kind],check=True)

    def test_ram_clone_preserves_merge_and_disc_calls(self):
        from toca_ram import clone,coverage
        source=('#include "units.hpp"\n#include "ps2/wide.hpp"\n#include "ps2/disc.hpp"\n\n'
                'namespace gen {\n\nusing namespace ps2;\n\nconst std::uint16_t entries_0002[4096] = {};\n'
                'void unit_0002(){ if(disc::road_america_enabled()) st32(a,ld32(b)); ldl(rt,a); '
                'unit_0002(); unit_0001(); }\n}\n')
        body,sites=clone(source,"0002")
        self.assertEqual(sites,dict(ld32=1,st32=1))
        self.assertIn('#include "ps2/disc.hpp"',body)
        self.assertIn("disc::road_america_enabled()) toca_ram::st32(a,toca_ram::ld32(b)); ldl(rt,a); ram_0002(); unit_0001();",body)
        self.assertNotIn("entries_",body)
        with self.assertRaises(ValueError): clone(source.replace("ld32","ps2::ld32"),"0002")
        blocks=[dict(first=8000),dict(first=8100)]
        raw="[ram-check] 8100 201 1 32 0\n[ram-check] 8200 204 2 33 9\n[toca-ram] 1"+" 4"*32
        self.assertEqual(coverage(raw,blocks)["blocks"][1]["reads"],3)
        for bad in (raw+" 1",raw[:-2],raw[:-1]+"0",raw.replace("8200","8201"),raw.replace("204","200"),
                    raw.replace("33","32"),raw.replace("33 9","33 0"),raw.replace("ram] 1","ram] 0")):
            with self.assertRaises(ValueError): coverage(bad,blocks)

    def test_role_coverage_needs_exact_dma_gif_and_worker_checks(self):
        from toca_role import coverage,receipt
        log=("[role-check] 8100 100 900 110 750 150 309\n"
             "[role-check] 8200 240 1900 210 1570 300 609\n[toca-role] 1 240 1900 210")
        blocks=[dict(first=8000),dict(first=8100)]
        geometry="1 1 1 0 1\n"*10+"1 1 1 0 0\n"*190+"tail\nend\n"
        data=coverage(log,blocks,geometry)
        self.assertEqual(data["blocks"][1]["roles"],820)
        self.assertEqual(receipt("[toca-role] 0 0 0 0",False,(240,1900,210))["words"],0)
        for bad in (log.replace("8100","8000"),log.replace("110","111"),log.replace("750","22"),
                    log.replace("300","210"),log.replace("609","610"),log[:-1]+"1",log+"\n"+log):
            with self.assertRaises(ValueError): coverage(bad,blocks,geometry)

    def test_role_serial_dma_worker_fallback_and_ring_lifetime(self):
        import os,toca_role
        from profile_frontend import once
        base=Path("engine/runtime/src").resolve()
        cc=shutil.which("clang++") or shutil.which("c++")
        if not cc or not (base/"gs/queue.cpp").exists(): self.skipTest("staged runtime required")
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            unit=toca_role.generate(base,d)
            flags=[cc,"-std=c++20","-O2","-fsanitize=address,undefined","-fno-sanitize-recover=all",
                   "-ffunction-sections","-Wl,--gc-sections","-pthread","-I",d,"-I",base,"-I",base/"gs",
                   "-I",base.parent/"include","-I",toca_role.SRC]
            subprocess.run([*flags,unit,toca_role.SRC/"test_toca_role.cpp","-o",d/"ring"],check=True)
            for mode in range(6):
                result=subprocess.run([d/"ring",str(mode)],capture_output=True,timeout=10)
                self.assertEqual(result.returncode,77 if mode else 0,result.stderr)
            # Reuse the stock fragment/IRQ snapshots and replace only the
            # stream-specific counters. Worker and shadow keep the real role.
            code=(toca_role.SRC/"test_toca_stream.cpp").read_text()
            code=once(code,code[code.index("    serial_nops=0;"):code.index("    transfer_words(unit,tape")],
                      "    serial::enabled=fast && !worker;\n    serial::transfers=serial::words=0;\n")
            code=once(code,code[code.index("    assert((serial_nops"):code.index("    return trace;")],"""
    assert(serial::transfers==(fast && !worker && unit==1 ? 2 : 0));
    assert(serial::words==(serial::transfers ? tape.size() : 0));
    serial::enabled=false;
""")
            (d/"dma.cpp").write_text(code)
            subprocess.run([*flags,d/"dma.cpp","-o",d/"dma"],check=True)
            for value in ("0","1"):
                subprocess.run([d/"dma"],check=True,env=dict(os.environ,PS2_VIF_DEFER=value))

    def test_external_hits_filter_addresses_and_unstable_mappings(self):
        import sys
        cc=shutil.which("clang++") or shutil.which("c++")
        if not cc or not sys.platform.startswith("linux"): self.skipTest("Linux C++ toolchain required")
        with tempfile.TemporaryDirectory() as tmp:
            exe=Path(tmp)/"origins"
            subprocess.run([cc,"-std=c++20","-O2","-fsanitize=address,undefined","-fno-sanitize-recover=all",
                            Path(__file__).with_name("test_toca_origins.cpp"),"-ldl","-o",exe],check=True)
            p=subprocess.run([exe],check=True,capture_output=True,text=True)
            self.assertEqual(p.stderr,"[outside] 1 77 - - 100\n")

    def test_affinity_first_error_and_restore_on_the_producer(self):
        import sys,toca_affinity
        cc=shutil.which("clang++") or shutil.which("c++")
        if not cc or not sys.platform.startswith("linux"): self.skipTest("Linux C++ toolchain required")
        with tempfile.TemporaryDirectory() as tmp:
            exe=Path(tmp)/"affinity"
            subprocess.run([cc,"-std=c++20","-O2","-fsanitize=address,undefined","-fno-sanitize-recover=all",
                            Path(__file__).with_name("test_toca_affinity.cpp"),"-o",exe],check=True)
            lines=subprocess.check_output([exe],text=True).splitlines()
        self.assertEqual(len(lines),22)
        for i,line in enumerate(lines):
            tid=int(line.split()[1].split("=")[1])
            pid=tid+1
            start=f"12-23 06:06:21.789 {pid} {tid} I PS2Pilot: "
            end=("frame limit reached" if i<2 else "TOCA presentation interrupted" if i==2 else
                 "Invalid TOCA producer placement")
            text="\n".join(start+v for v in ("Vulkan render worker online",line,"halt "+end))
            core="auto" if "request=-1 " in line else "7"
            def verify(raw):
                return toca_affinity.receipt(raw,pid,core,mask=255,stopped=i==2,failed=i>2)
            self.assertEqual(verify(text)["tid"],tid)
            for bad in (text+text,text.replace(f" {tid} I",f" {tid+10} I",1),text.replace("halt ","exit ")):
                with self.assertRaises(ValueError): verify(bad)
            if i==0:
                for src,dst in (("request=7","request=-1"),("next=11701","next=11700"),("128:1","255:8"),
                                ("restored=255:8","restored=255:9"),("errno=0","errno=1"),("cause=ok","cause=set")):
                    with self.assertRaises(ValueError): verify(text.replace(src,dst))

    def test_performance_hint_excludes_sleep_and_closes_on_failure(self):
        import sys
        cc=shutil.which("clang++") or shutil.which("c++")
        if not cc or not sys.platform.startswith("linux"): self.skipTest("Linux C++ toolchain required")
        with tempfile.TemporaryDirectory() as tmp:
            exe=Path(tmp)/"hint"
            subprocess.run([cc,"-std=c++20","-O2","-fsanitize=address,undefined","-fno-sanitize-recover=all",
                            Path(__file__).with_name("test_toca_hint.cpp"),"-ldl","-o",exe],check=True)
            subprocess.run([exe],check=True)

    def test_grouped_render_ring_fences_wrap_spill_and_forced_wake(self):
        import re,toca_group
        base=Path("engine/runtime/src").resolve()
        cc=shutil.which("clang++") or shutil.which("c++")
        if not cc or not (base/"gs/queue.cpp").exists(): self.skipTest("staged render ring required")
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            unit=toca_group.generate(base,d)
            subprocess.run([cc,"-std=c++20","-O2","-fsanitize=address,undefined","-fno-sanitize-recover=all",
                            "-ffunction-sections","-Wl,--gc-sections","-pthread","-I",base,"-I",base/"gs",
                            "-I",base.parent/"include",unit,toca_group.SRC/"test_toca_group.cpp","-o",d/"check"],check=True)
            for mode in range(3):
                result=subprocess.run([d/"check",str(mode)],capture_output=True,timeout=30,text=True)
                self.assertEqual(result.returncode,0,result.stderr)
                row,=re.findall(r"^\[toca-group\] (.*)$",result.stderr,re.M)
                enabled,batch,wake,n,size,pubs,forced,owed=map(int,row.split())
                self.assertEqual((enabled,batch,wake),(int(mode!=0),16384,65536))
                if mode==1:
                    self.assertGreater(forced,0)
                    self.assertEqual((n,size),(40000,20800000))
                else:
                    proof=toca_group.receipt(result.stderr,bool(mode),(40034,20816432))
                    if not mode: self.assertEqual((n,size,pubs,forced,owed),(0,0,0,0,0))
                    if mode:
                        self.assertGreaterEqual(proof["publications"],16)
                        for bad in (row.replace("16384","4096"),row.replace("40034","40033"),row.replace("20816432","0")):
                            with self.assertRaises(ValueError): toca_group.receipt("[toca-group] "+bad,True,(n,size))

    def test_clip_detects_wrong_kicks_and_exit(self):
        base=Path("engine/runtime").resolve()
        cc=shutil.which("clang++-18") or shutil.which("clang++")
        if not cc or not (base/"include/ps2/vu_ops.hpp").exists(): self.skipTest("staged VU engine required")
        with tempfile.TemporaryDirectory() as tmp:
            exe=Path(tmp)/"trace"
            src=Path(__file__).parent.resolve()
            comparison=(src/"test_toca_clip.cpp").read_text().split("static void boundaries(){")[0]
            (exe.parent/"comparison.hpp").write_text(comparison)
            subprocess.run([cc,"-std=c++20","-O2","-I",exe.parent,"-I",src,
                            "-I",base/"include","-I",base/"src",Path(__file__).with_name("test_toca_trace.cpp"),
                            "-o",exe],check=True)
            for i,expected in enumerate([0,3,3,3,3,3,3,2,2]):
                r=subprocess.run([exe,str(i)],capture_output=True)
                self.assertEqual(r.returncode,expected,(i,r.stderr))
                if expected==2: self.assertIn(b"final state",r.stderr)

    def test_toca_path1_packet_splits_callbacks_and_replay(self):
        import pilot_gs,toca_path1
        base=Path("engine/runtime/src").resolve()
        cc=shutil.which("clang++") or shutil.which("c++")
        if not cc or not (base/"gs/gif.cpp").exists(): self.skipTest("staged GIF engine required")
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            code=pilot_gs.gif((base/"gs/gif.cpp").read_text())
            for shadow in (False,True):
                (d/"gif.cpp").write_text(toca_path1.patch(code,shadow=shadow))
                subprocess.run([cc,"-std=c++20","-O2","-fsanitize=address,undefined","-fno-sanitize-recover=all",
                                "-ffunction-sections","-Wl,--gc-sections","-I",d,"-I",toca_path1.SRC,"-I",base,
                                "-I",base/"gs","-I",base.parent/"include",toca_path1.SRC/"test_toca_path1.cpp",
                                "-o",d/"check"],check=True)
                subprocess.run([d/"check"],check=True)

    def test_toca_path1_kicks_and_words(self):
        from toca_path1 import receipt
        blocks=[dict(first=8000,programs={"x":[5,4,50],"y":[4,3,111]})]
        text="[path1-scan] 8100 7 161 6 115"
        self.assertEqual(receipt(text,blocks)["fast_words"],115)
        for bad in ("",text+"\n"+text,text.replace("8100","8000"),text.replace(" 7 "," 8 "),
                    text.replace("161","160"),text.replace("6 115","7 115"),text.replace("115","162")):
            with self.assertRaises(ValueError): receipt(bad,blocks)

    def test_toca_matrix_bounds_cancellation_and_original_path(self):
        base=Path("engine/runtime").resolve()
        cc=shutil.which("clang++-18") or shutil.which("clang++")
        if not cc or not (base/"include/ps2/vu_ops.hpp").exists(): self.skipTest("staged VU engine required")
        with tempfile.TemporaryDirectory() as tmp:
            for mode in (["-mavx2"],["-U__SSE2__","-U__SSE4_1__","-DPS2_VU_NO_DAZ"]):
                exe=Path(tmp)/"matrix"
                subprocess.run([cc,"-std=c++20","-O3","-ffp-contract=off",*mode,"-I",base/"include","-I",base/"src",
                                Path(__file__).with_name("test_toca_matrix.cpp"),"-o",exe],check=True)
                subprocess.run([exe],check=True)

    def check_dma(self,decoder,*,burst=False):
        base=Path("engine/runtime/src").resolve()
        cc=shutil.which("clang++") or shutil.which("c++")
        if not cc or not (base/"vif.cpp").exists(): self.skipTest("staged VIF1 engine required")
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            decoder.generate(base,d)
            subprocess.run([cc,"-std=c++20","-O2","-fsanitize=address,undefined","-fno-sanitize-recover=all",
                            "-ffunction-sections","-Wl,--gc-sections","-I",d,"-I",base,"-I",base.parent/"include",
                            *(["-DTEST_BURST"] if burst else []),
                            Path(__file__).with_name("test_toca_stream.cpp"),"-o",d/"check"],check=True)
            import os
            for value in (("1","0") if burst else ("1",)):
                subprocess.run([d/"check"],env=dict(os.environ,PS2_VIF_DEFER=value),check=True)

    def test_toca_stream_matches_stock_at_every_dma_split(self):
        import toca_stream
        self.check_dma(toca_stream)

    def test_toca_burst_matches_stock_at_every_dma_split(self):
        import toca_burst
        self.check_dma(toca_burst,burst=True)

    def test_toca_unpack_tail_sign_mask_and_fallback(self):
        cc=shutil.which("clang++") or shutil.which("c++")
        if not cc: self.skipTest("C++ compiler required")
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp)
            (d/"check.cpp").write_text(r"""
#include "toca_unpack.hpp"
#include <array>
#include <cassert>
#include <vector>
int main(){
    using namespace toca_unpack;
    const U row[]={0,1,0xdeadbeef,0x01234567};
    constexpr U mask=0xffffff50;
    std::array<Byte,16384> mem,expected;
    for(U op:{0x6C,0x68,0x6E,0x74}) for(U cl:{1,3}) for(bool usn:{true,false})
    for(U n:{1,2,3,4,5,7,31,255,256}){
        const U words=op==0x6C?4:op==0x68?3:op==0x6E?1:2;
        std::vector<U> input(words*n);
        for(U j=0;j<input.size();++j) input[j]=0x80ff7f01u+j*0x3f57b103u;
        const U addr=1023-(n-1)*cl;
        mem.fill(0xa5);
        expected=mem;
        const bool ok=op==0x68 || (op==0x6C?(cl==1 || n==1):cl==3);
        if(ok) for(U j=0;j<n;++j){
            for(U k=0;k<4;++k){
                U v;
                if(op==0x6E){
                    v=(input[j]>>(k*8))&255;
                    if(!usn && v>=128) v|=0xffffff00u;
                }else if(op==0x68 && k==3) v=0;
                else if(op==0x74 && k>=2) v=row[k];
                else v=input[words*j+k];
                std::memcpy(expected.data()+16*(addr+j*cl)+4*k,&v,4);
            }
        }
        assert(write(mem.data(),addr,op,n,cl,usn,mask,row,input.data())==ok);
        assert(mem==expected);
        mem.fill(0xa5);
        expected=mem;
        assert(!write(mem.data(),addr+1,op,n,cl,usn,mask,row,input.data()));
        assert(!write(mem.data(),addr,op,0,cl,usn,mask,row,input.data()));
        assert(!write(mem.data(),0,op,257,cl,usn,mask,row,input.data()));
        assert(!write(mem.data(),0,op,n,2,usn,mask,row,input.data()));
        assert(!write(mem.data(),0,0x74,n,3,usn,mask^1,row,input.data()));
        assert(!write(mem.data(),0,0x64,n,1,usn,mask,row,input.data()));
        assert(mem==expected);
    }
}
""")
            subprocess.run([cc,"-std=c++20","-O2","-fsanitize=address,undefined","-fno-sanitize-recover=all",
                            "-I",Path(__file__).resolve().parent,d/"check.cpp","-o",d/"check"],check=True)
            subprocess.run([d/"check"],check=True)

    def test_toca_unpack_coverage(self):
        from toca_unpack import receipt,OPS,COUNTS
        for game,counts in COUNTS.items():
            log="[vif1] "+" ".join(f"{op}:{n}" for op,n in zip(OPS,counts))+"\n"
            for enabled in (False,True):
                hits=counts if enabled else [0]*4
                line="[toca-unpack] "+str(int(enabled))+" "+" ".join(map(str,hits))+"\n"
                self.assertEqual(receipt(log+line,game,enabled),dict(zip(OPS,hits)))
                for bad in (log,line,log+line*2,log*2+line,log.replace("74:","64:")+line,
                            log+line.rstrip()+"1",log.replace("6C:","6C:1 6C:")+line):
                    with self.assertRaises(ValueError): receipt(bad,game,enabled)
                with self.assertRaises(ValueError): receipt(log+line,game,not enabled)

    def test_toca_dispatch_boundaries_and_masked_unpack(self):
        from toca_frontend import census
        queue="".join(f"{f} 1 3 2 0 96 hash\n" for f in range(101,201))+"tail\nend\n"
        log="[vif1] 14:100 17:100 6C:100 74:200\n[vif1] 200 programs started on VU1, 200 held back\n"
        fields="".join(f"F {f} 2 3\n" for f in range(101,201))
        shapes="U 108 0 0 1 1 2 1 100 800 0\nU 116 0 240 1 3 2 0 200 800 1\n"
        programs="V 1 40 0 0 200 299 500\nV 2 64 1 1 1 1 1\n"
        raw=fields+shapes+programs
        def verify(text): return census(text,queue,log,100,200,1)
        self.assertEqual(verify(raw)["unpacks"],300)
        for bad in (raw[10:],raw+programs,raw.replace("F 181 2 3","F 181 2 4").replace("F 182 2 3","F 182 2 2"),
                    raw.replace("200 800","200 799"),raw.replace("299 500","299 298"),
                    raw.replace("64 1 1","64 0 1"),raw.replace("64 1 1","64 1 0"),
                    raw.replace("1 100 800","1 99 792"),raw.replace("2 1 100 800 0","2 1 100 800 101")):
            with self.assertRaises(ValueError): verify(bad)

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
