"""Private WRC A/C: keep native triangles and all GS submissions, vary pixel execution only."""
from pathlib import Path
import subprocess

from ordered_shader import native,four_taps,indexed_swizzle
from pilot_gs import alternate_wrc
from profile_frontend import once
import wrc_stage


INCLUDE='#include "wrc_pass.hpp"\n'


def shader(src,private=False,swizzle=False):
    # Native triangle entry, 1x, ordinary CT32/Z32 pages. Preserve the pinned
    # driver's alpha operations and the engine's exact car-shadow tie rule.
    code=four_taps(native(src,split=False))
    if swizzle: code=indexed_swizzle(code)
    a=code.index("fn in_snapshot(")
    b=code.index("\n}",a)
    code=code[:a]+"fn in_snapshot(word: u32) -> bool { return false;"+code[b:]
    a=code.index("        // One level (two when",code.index("fn plot("))
    b=code.index("        let tr = i32(t &",a)
    code=code[:a]+"        let t = sample(s,u,v,k);\n"+code[b:]
    if not private: return code
    a=code.index("fn read_frame(")
    b=code.index("\n}",a)
    code=code[:a]+"""var<private> scene_color: u32;
var<private> scene_z: u32;
fn read_frame(s: Setup, l: Loc, k: u32) -> u32 {
    return scene_color;"""+code[b:]
    a=code.index("fn write_frame(")
    b=code.index("\n}",a)
    code=code[:a]+"""fn write_frame(s: Setup, l: Loc, k: u32, c: u32, mask: u32) {
    scene_color = (c & ~mask) | (scene_color & mask);"""+code[b:]
    code=once(code,"let old = load_at(pix_zl, k) & select(s.zmax, 0xFFFFFFFFu, NATIVE32 != 0u);",
              "let old = scene_z;")
    code=once(code,"        store(zl, k, z);","        scene_z = z;")
    anchor="    let xy = u32(x) | (u32(y) << 16u);"
    code=once(code,anchor,anchor+"""
    let before_color = atomicLoad(&vram[pix_fl.word]);
    let before_z = atomicLoad(&vram[pix_zl.word]);
    scene_color = before_color;
    scene_z = before_z;""")
    anchor="        shade_at(p, setups, mips, x, y, k, px, py);\n    }"
    return once(code,anchor,anchor+"""
    if (scene_color != before_color) { atomicStore(&vram[pix_fl.word],scene_color); }
    if (scene_z != before_z) { atomicStore(&vram[pix_zl.word],scene_z); }""")


GUARD=r"""
// Just the native main-scene target. Restrict the entire batch, not the
// first material. Check whole texture regions before dropping snapshots.
bool ss1_safe(const Batch& b,unsigned snapshot,unsigned count){
    using namespace wrc_pass;
    ++batches;
    shapes+=count;
    if(b.fbp!=0x800 || b.fbw!=8 || b.zbp!=0x1800 || b.minx<0 || b.miny<0 ||
       b.maxx>=512 || b.maxy>=512){++bounds;return false;}
    const auto fb=pages(b.fbp,b.fbw,b.fpsm,b.minx,b.miny,b.maxx,b.maxy);
    const auto z=pages(b.zbp,b.fbw,b.zpsm,b.minx,b.miny,b.maxx,b.maxy);
    if(snapshot || fb.hi>kMemorySize || z.hi>kMemorySize || fb.overlaps(z.lo,z.hi)){
        ++alias;return false;
    }
    for(const auto& t:g_batch_reads)
        if(t.lo>=t.hi || t.hi>kMemorySize || t.overlaps(fb.lo,fb.hi) || t.overlaps(z.lo,z.hi)){
            ++texture;return false;
        }
    for(size_t i=0;i<b.setups.size();i+=kSetupWords){
        const auto* s=b.setups.data()+i;
        if(!(s[0]&2u))continue;
        if((s[14]>1 && s[14]!=0x13 && s[14]!=0x14) || s[22]>=kClutSlots ||
           (s[24]!=~0u && s[24]>=0x10000000u)){++wrc_pass::state;return false;}
        for(unsigned axis=0;axis<2;++axis){
            const auto m=(s[7]>>(24+axis*2))&3u, shift=(s[15]>>(8*axis))&255u;
            const auto lo=s[18+axis]&65535u, hi=s[18+axis]>>16;
            if(shift>10 || (m==2 && lo>hi) || (m==3 && (lo|hi)>std::max((1u<<shift)-1u,hi))){
                ++texture;return false;
            }
        }
    }
    ++eligible;
    prims+=count;
    return true;
}
"""


def gpu(code,src):
    code=once(code,"void flush_batch() {",GUARD+"\nvoid flush_batch() {")
    code=once(code,"WGPUComputePipeline g_raster_native_tri[2] = {};",
              "WGPUComputePipeline g_raster_native_tri[2] = {}, ss1_raster = nullptr;")
    # Three states: no triangle specialization / original / experimental.
    # The encoder must also switch when adjacent triangle batches differ.
    code=once(code,"    bool native_tri = false;","    std::uint8_t native_tri = 0;\n    unsigned scene=0,prims=0,setups=0;")
    anchor="bool current_native32 = false, current_native_tri = false;"
    if code.count(anchor)!=2: raise ValueError("review pipeline switching")
    code=code.replace(anchor,"bool current_native32 = false; unsigned current_native_tri = 0;")
    anchor="    if (c.native_tri) return g_raster_native_tri[c.strips];"
    code=once(code,anchor,"    if (c.native_tri==2) return ss1_raster;\n"+anchor)
    anchor="    g_commands.push_back({kRaster, std::min(groups, 1024u), (groups + 1023) / 1024, param, mip_offset != 0xFFFFFFFFu, lists.strips || g_split, native32, native_tri});"
    code=once(code,anchor,anchor+"""
    auto& scene_command=g_commands.back();
    const bool eligible=native_tri && !scene_command.strips && ss1_safe(b,snapshot,prims);
    if(wrc_pass::active()){
        scene_command.prims=prims;
        scene_command.setups=b.setups.size()/kSetupWords;
        scene_command.scene=(b.fbp==0x800 && b.fbw==8 && b.fpsm==PSMCT32 ? 1u:0u) |
            (eligible?4u:0u) | (b.fbp==0 && b.fbw==8 && b.fpsm==PSMCT16S ? 8u:0u) |
            (b.fbp==0x2800 && b.fbw==4 && b.fpsm==PSMCT32 ? 16u:0u);
        for(size_t i=0;i<b.setups.size();i+=kSetupWords){
            auto* s=b.setups.data()+i;
            if((s[0]&2u) && s[12]==0x800 && s[13]==8 && s[14]==PSMCT32)
                scene_command.scene|=2u;
        }
    }
    if(eligible && wrc_pass::mode>=2 && ss1_raster){
        scene_command.native_tri=2;
        ++wrc_pass::used;
    }""")
    anchor="    const int scale = static_cast<int>(g_scale), tile = g_tile;"
    code=once(code,anchor,anchor+"""
    if(scale!=1 || tile!=8 || g_strips || g_split || !shader_text.empty() || !mobile_point.empty() ||
       g_tex_overrides_enabled || g_tex_dump_enabled || hw::enabled() || g_live) return false;""")
    code=once(code,"bool native_tri = false) {","bool native_tri = false, WGPUShaderModule ss1 = nullptr) {")
    code=once(code,"        cd.compute.module = module;","        cd.compute.module = ss1 ? ss1 : module;")
    anchor='    std::fprintf(stderr, "[gpu] %d shaders compiled'
    code=once(code,anchor,"""    if(ss1_raster) wgpuComputePipelineRelease(ss1_raster);
    ss1_raster=nullptr;
    if(wrc_pass::mode){
        source.code=view(wrc_pass::mode==5 ? kGsShader : wrc_pass::mode==2 ? kSs1Taps :
                         wrc_pass::mode==4 ? kSs1Swizzle : kSs1Owned);
        auto ss1=wgpuDeviceCreateShaderModuleTrusted(g_device,&md,WGPUShaderRuntimeChecks_None);
        if(!ss1) return false;
        ss1_raster=make_pipeline(kRaster,false,false,true,true,ss1);
        wgpuShaderModuleRelease(ss1);
        if(!ss1_raster) return false;
    }
"""+anchor)
    return (INCLUDE+'static const char kSs1Taps[]=R"GSW('+shader(src)+')GSW";\n'
            'static const char kSs1Owned[]=R"GSW('+shader(src,True)+')GSW";\n'
            'static const char kSs1Swizzle[]=R"GSW('+shader(src,True,True)+')GSW";\n'+code)


def instrument(base,out):
    import wrc_pass_clock
    wrc_stage.instrument(out)
    source=(base/"gs/gpu/gs.wgsl").read_text()
    obj=subprocess.check_output(["llvm-ar","p","gpu-engine-wrc/libps2runtime.a","gs_wgsl.cpp.o"])
    if obj.count(source.encode()+b"\0")!=1: raise ValueError("unknown shader archive")
    p=out/"gpu.cpp"
    p.write_text(wrc_pass_clock.gpu(gpu(p.read_text(),source)))
    p=out/"gs_stream.hpp"
    code=once(p.read_text(),"        auto initial=load(\"/gs-begin.bin\",16<<20);","""
        wrc_pass::first=range.first==14300 ? 14320 : range.first;
        check(range.first<=wrc_pass::first && range.end>=wrc_pass::first+8,"incomplete clock interval");
        auto initial=load("/gs-begin.bin",16<<20);""")
    p.write_text(INCLUDE+once(code,"                marker=h.arg0;","                marker=h.arg0;\n                wrc_pass::field=marker;"))
    p=out/"game.cpp"
    code=once(p.read_text(),"!wrc_matrix::report(true)","(!wrc_matrix::report(true) || !wrc_pass::report())")
    anchor="    bool ok=gs_probe::replay(path,validate,stop) && wrc_matrix::report(false);"
    p.write_text(INCLUDE+once(code,anchor,anchor+"""
    ok=ok && wrc_pass::report() && (!wrc_pass::clocked || wrc_pass::finish(path));""")+"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_wrcPass(JNIEnv*,jobject,jint mode,jboolean clock){
    wrc_pass::mode=mode;
    wrc_pass::clocked=clock;
}
""")
    p=out/"Probe.java"
    java=alternate_wrc(p.read_text())
    anchor="    private native void placement(int core);"
    java=once(java,anchor,anchor+"\n    private native void wrcPass(int mode,boolean clock);")
    anchor="            wrcMatrix(matrix,verify);"
    java=once(java,anchor,anchor+"""
            int arm=Integer.parseInt(args.getString("wrcPass"));
            boolean clock="1".equals(args.getString("wrcClock"));
            if(arm<0 || arm>5 || verify || (clock && !"time".equals(args.getString("gsReplay"))))
                throw new IllegalArgumentException("bad SS1 raster controls");
            wrcPass(arm,clock);""")
    anchor="                boolean ok=gsReplay(dir.getPath(),"
    p.write_text(once(java,anchor,f'''                if(args.containsKey("ss1View")){{
                    String view=args.getString("ss1View");
                    if(!"0".equals(view) && !"1".equals(view)) throw new IllegalArgumentException("bad SS1 camera");
                    dir=new File(dir,"wrc-ss1-{wrc_stage.UNSEEN}-"+view);
                }}
'''+anchor))


def counters(log,mode,clock=False):
    line,=[v for v in log.splitlines() if v.startswith("[wrc-pass] ")]
    d={k:int(v) for k,v in (kv.split("=") for kv in line.split()[1:])}
    if (mode not in range(6) or d["mode"]!=mode or d["clock"]!=int(clock) or d["invalid"] or min(d.values())<0
            or not 0<d["eligible"]<=d["batches"] or not d["eligible"]*64<=d["prims"]<=d["shapes"]
            or d["batches"]!=sum(d[k] for k in ("bounds","alias","texture","state","eligible"))
            or d["used"]!=(d["eligible"] if mode>=2 else 0)):
        raise ValueError("invalid SS1 raster coverage")
    return d
