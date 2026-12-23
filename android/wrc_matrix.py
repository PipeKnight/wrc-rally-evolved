"""Vary strip culling, tile bounds and leaf registration in one private WRC APK."""
import hashlib
from pathlib import Path
import sys

import pilot_gs
from profile_frontend import once


HEADER='#include "wrc_matrix.hpp"\n'


def joined_stats(base,out,*,tag="ss1"):
    # run() returns with the last VU/render messages still in flight. Moving
    # the reads after both joins also removes the data race on the counters.
    p=out/"system.cpp"
    code=(p if p.exists() else base/"system.cpp").read_text()
    for name in ("gs","gif","vif"):
        code=once(code,f"    {name}::stats();\n","")
    if tag not in ("ss1","tokyo"): raise ValueError("unrecognized joined counter set")
    p.write_text(code+r"""
extern "C" void ss1_joined_stats(){
    std::fprintf(stderr,"[ss1-joined] begin\n");
    ps2::gs::stats();
    ps2::gif::stats();
    ps2::vif::stats();
    std::fprintf(stderr,"[ss1-joined] end\n");
}
""".replace("ss1",tag))
    p=out/"game.cpp"
    a="    finishRender();\n#else"
    p.write_text(f'extern "C" void {tag}_joined_stats();\n'+once(p.read_text(),a,
                 f"    finishRender();\n    {tag}_joined_stats();\n#else"))


def joined(log):
    lines=log.splitlines()
    begin,=[i for i,v in enumerate(lines) if v=="[ss1-joined] begin"]
    end,=[i for i,v in enumerate(lines) if v=="[ss1-joined] end"]
    stop,=[i for i,v in enumerate(lines) if v.startswith("[ee] stopped after ")]
    gs,=[i for i,v in enumerate(lines) if "primitives drawn," in v]
    matrix,=[i for i,v in enumerate(lines) if v.startswith("[wrc-matrix] ")]
    if not stop<begin<gs<end<matrix: raise ValueError("premature GS statistics")
    return [v for v in lines[begin+1:end] if v.startswith(("[gs]","[gif]","[vif"))]


def straight_totals(rows):
    # Floor 032030, draws[14599] = 109299508, draws[14600] = 109357601.
    # The PGS1 producer printed its stats at the former boundary. Anchor the
    # complete GS/GIF/VIF lines to the joined mode-7 oracle check 084558.
    digest=hashlib.sha256("\n".join(rows).encode()).hexdigest()
    if (not rows or not rows[0].startswith("[gs] 109357601 primitives drawn,") or
            digest!="20eeb39444e5669d4c73e3b7efa9ed1e73778ad820b139ccbe89c4b3b192e1b3"):
        raise ValueError("different post-join straight SS1 totals at 14600")


def counters(log,mode,*,live=False,verify=False):
    line,=[v for v in log.splitlines() if v.startswith("[wrc-matrix] ")]
    c={k:int(v) for k,v in (kv.split("=") for kv in line.split()[1:])}
    native=int(live and bool(mode&4))
    if (mode not in range(8 if live else 4) or
            [c[k] for k in ("mode","integer","bounds","native","verify","invalid")]!=
            [mode,mode&1,(mode>>1)&1,native,int(verify),0] or
            c["batches"]!=c["inline"]+c["helper"] or min(c.values())<0 or
            not all(c[k] for k in ("runs","batches","prims","shapes","entries","words","tiles")) or
            c["vertices"]<c["shapes"]+c["adc"] or c["rejected"]>=c["shapes"] or
            not c["calls"]>=c["eligible"]>=c["hits"] or
            any(bool(c[k])!=native for k in ("calls","eligible","hits","transformed")) or
            bool("[native-strip]" in log)!=native or "[native-diff]" in log or "[gs-error]" in log):
        raise ValueError("unexpected WRC coverage: "+line)
    return c


def stream(code):
    # Compare in place. Never reopen the phone's original PGS1 files for
    # writing; the live check is also a test of the geometry producer.
    code=once(code,"static std::ofstream packets,oracle;",r"""static std::ifstream packets,oracle;
static void check_state(const char*);
static void check_input(std::ifstream& in,const void* ptr,std::size_t n,const char* label);""")
    start=code.index("static void write(std::ostream&")
    end=code.index("static Bytes load(",start)
    code=code[:start]+r"""static void check_input(std::ifstream& in,const void* ptr,std::size_t n,const char* label){
    if(!n || invalid) return;
    static Bytes ref;
    ref.resize(n);
    if(!in.read(reinterpret_cast<char*>(ref.data()),n)){error("short-oracle",n);return;}
    if(!std::memcmp(ref.data(),ptr,n)) return;
    Bytes actual(static_cast<const Byte*>(ptr),static_cast<const Byte*>(ptr)+n);
    if(n==sizeof(gs::State) && !std::strcmp(label,"registers")){
        registers(ref.data());
        registers(actual.data());
    }
    const auto diff=std::mismatch(ref.begin(),ref.end(),actual.begin());
    if(diff.first!=ref.end()) error(label,diff.first-ref.begin());
}
"""+code[end:]
    code=once(code,"static void check_state(const char*);","static void registers(Byte*);\nstatic void check_state(const char*);")
    start=code.index("static void save(const char*")
    end=code.index("void configure(",start)
    code=code[:start]+code[end:]
    for name in ("begin","end"):
        code=once(code,f'save("/gs-{name}.bin");',f'check_state("/gs-{name}.bin");')
    code=once(code,"        packets.close();",'''        if(packets.peek()!=EOF || oracle.peek()!=EOF || packets.bad() || oracle.bad()) error("oracle-tail");
        packets.close();''')
    for args,why in (("packets,&range,sizeof range","range"),("packets,&h,sizeof h","header"),
                     ("packets,p,h.bytes","payload"),("oracle,ptr,size",None)):
        code=once(code,"write("+args+");","check_input("+args+","+(f'"{why}"' if why else "label")+");")
    return once(code,'return report("record");','return report("match");')


def host(code):
    code=once(code,"gs_probe::configure(rig::folder,14300,14400);",
              "if(wrc_matrix::check_stream) gs_probe::configure(rig::folder,14300,14400);")
    code=once(code,"if(probeEnv) install_mesh_kernel();",'''if(probeEnv && wrc_matrix::native()){
        install_mesh_kernel();
        wrc_matrix::registered=true;
    }''')
    code=once(code,"geometry=std::thread(ps2::run_vu_thread);",
              "geometry=std::thread([]{ps2::run_vu_thread(); wrc_leaf_totals();});")
    code=once(code,"if(probeEnv && !gs_probe::complete())",'''if(probeEnv && !wrc_matrix::report(true)) return "Invalid WRC matrix";
    if(probeEnv && wrc_matrix::check_stream && !gs_probe::complete())''')
    code=once(code,"    bool ok=gs_probe::replay(path,validate,stop);",
              "    bool ok=gs_probe::replay(path,validate,stop) && wrc_matrix::report(false);")
    code=once(code,"            ps2::gs::present(regs);",'''            rig::before_present(f);
            ps2::gs::present(regs);
            rig::after_present(f);''')
    return HEADER+"void wrc_leaf_totals();\n"+code+r"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_wrcMatrix(
        JNIEnv*,jobject,jint mode,jboolean verify){
    wrc_matrix::mode=mode;
    wrc_matrix::check_stream=verify;
}
"""


def gpu(code):
    anchor='g_native_tile_bounds = (g_intel_vulkan || os::env("PS2_PILOT_NATIVE32")=="1") && !hw::enabled() && os::env("PS2_GS_TILE_BOUNDS") != "0";'
    code=once(code,anchor,'''g_native_tile_bounds = wrc_matrix::bounds() && g_scale==1 && !hw::enabled();
    wrc_matrix::tile_bounds=g_native_tile_bounds;''')
    anchor="    const tiles::Lists &lists = job->result;"
    code=once(code,anchor,anchor+"\n    wrc_matrix::lists(lists,true);")
    anchor="    note_raster(prims, lists.tiles, lists.total, snapshot);"
    code=once(code,anchor,anchor+"""
    ++wrc_matrix::batches;
    wrc_matrix::prims+=prims;
    if(!job) wrc_matrix::lists(lists,false);""")
    anchor="    if(native32) {\n        static std::uint64_t batches = 0, triangles = 0;"
    code=once(code,anchor,anchor+"\n        ++rig_mobile_batches;")
    if code.count("wgpuSurfacePresent(g_surface);")!=3: raise ValueError("review surface")
    code=code.replace("wgpuSurfacePresent(g_surface);","""rig_surface_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(
                std::chrono::steady_clock::now().time_since_epoch()).count();
            wgpuSurfacePresent(g_surface);""")
    return HEADER+"extern long long rig_surface_ns;\nextern unsigned rig_mobile_batches;\n"+code


def generate(base,out,variant):
    upload=variant=="wrc-upload"
    if upload: variant="wrc-wire"
    pilot_gs.generate(base,out,"wrc")
    for name,edit in (("game.cpp",host),("gpu.cpp",gpu)):
        file=out/name
        file.write_text(edit(file.read_text()))
    src=Path(__file__).parent
    recorder=(src/"gs_stream.hpp").read_text()
    (out/"gs_stream.hpp").write_text(recorder if variant=="wrc-views" else stream(recorder))
    f=out/"gs.cpp"
    code=once(f.read_text(),"#define PS2_MOBILE_INTEGER_COVERAGE 1",
              "#define PS2_MOBILE_INTEGER_COVERAGE wrc_matrix::integer()")
    anchor="        g_primitives+=batch.shapes;"
    f.write_text(HEADER+once(code,anchor,anchor+"""
        ++wrc_matrix::runs;
        wrc_matrix::vertices+=batch.vertices;
        wrc_matrix::adc+=batch.adc;
        wrc_matrix::shapes+=batch.shapes;
        wrc_matrix::rejected+=batch.rejected;"""))
    f=out/"kernel.cpp"
    f.write_text(HEADER+f.read_text()+"""
void wrc_leaf_totals(){
    auto& s=native_strip::stats;
    wrc_matrix::calls=s.calls;
    wrc_matrix::eligible=s.eligible;
    wrc_matrix::hits=s.hits;
    wrc_matrix::transformed=s.vertices;
}
""")
    f=out/"Probe.java"
    anchor="    private native void placement(int core);"
    java=once(f.read_text(),anchor,anchor+"\n    private native void wrcMatrix(int mode,boolean verify);")
    anchor='            if(args.containsKey("gsReplay")){'
    f.write_text(once(java,anchor,'''            int matrix=Integer.parseInt(args.getString("wrcMatrix","-1"));
            boolean verify="1".equals(args.getString("wrcCheck"));
            if(matrix<0 || matrix>7 || (args.containsKey("gsReplay") && (verify || matrix>=4)))
                throw new IllegalArgumentException("bad WRC matrix settings");
            Pilot.state(1);
            wrcMatrix(matrix,verify);
'''+anchor))
    if variant in ("wrc-trace","wrc-views"):
        import wrc_trace
        wrc_trace.instrument(base,out)
    if variant=="wrc-views":
        import wrc_stage
        wrc_stage.views(out)
    if variant=="wrc-stage":
        import wrc_stage
        wrc_stage.instrument(out)
    if variant in ("wrc-marks","wrc-view-marks"):
        import wrc_stage
        import wrc_marks
        wrc_marks.instrument(base,out)
        p=out/"Probe.java"
        replay=wrc_stage.replay_view if variant=="wrc-view-marks" else pilot_gs.alternate_wrc
        p.write_text(replay(p.read_text()))
    if variant=="wrc-cost":
        import wrc_cost
        wrc_cost.instrument(out)
    if variant in ("wrc-pass","wrc-wire"):
        import wrc_pass
        wrc_pass.instrument(base,out)
    if variant=="wrc-wire":
        import wrc_wire
        (out/"vif.cpp").write_text((base/"vif.cpp").read_text())
        wrc_wire.instrument(base,out)
    if variant in ("wrc-matrix","wrc-pass","wrc-wire","wrc-trace","wrc-views","wrc-stage"):
        joined_stats(base,out)
    if upload:
        import wrc_upload
        wrc_upload.instrument(out)


if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[4])
