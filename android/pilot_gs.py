"""Build a private GS recorder and a separate, disc-free replay entry point."""
from pathlib import Path
import sys

import native_kernel
import pilot_rig
from profile_frontend import once


HEADER='#include "gs_events.hpp"\n'
WINDOWS={"toca2":(8700,8800),"toca3":(5800,5900),"wrc":(14300,14400),"sega":(10800,10900),"rre":(6500,6600)}
SEGA_FIXED="5d6e7a1ba5540aa3bcdb92867fffd449b28b799a46f4171f2aae666ac16443f7"
DTM_TURN=9350
DTM_CLOCKS=(DTM_TURN,9384,9430)
TOUR_MIXED=5534
TOUR_OVERLAY=6115
DTM_ROUTE="300df9d25e93305ea59d22517dedb691a4674f879095b7885084807871067c71"
DTM_STATE="bd364578d576b192aef55bcdf74b903d2b259b482bbc2974e89cf424b4b6df41"


def window(meta):
    cmd=meta["command"]
    if "ss1View" in cmd:
        from wrc_stage import CHECKPOINT,UNSEEN
        if (meta["game"]!="wrc" or "gsFirst" in cmd or cmd[cmd.index("ss1View")+1] not in ("0","1")
                or meta["observed"]["state"]!="loaded frame 13900" or meta["inputs"]["initial_state_sha256"]!=CHECKPOINT
                or meta["route"]["limit"]!=14900 or "rig-input.txt" not in meta["route"]):
            raise ValueError("unverified SS1 view")
        return UNSEEN,UNSEEN+8
    if "gsFirst" not in cmd: return WINDOWS[meta["game"]]
    first=int(cmd[cmd.index("gsFirst")+1])
    if meta["game"]=="toca2":
        if (first!=DTM_TURN or cmd.count("gsFirst")!=1 or meta["route_id"]!=DTM_ROUTE or
                meta["observed"]["state"]!="loaded frame 8000" or meta["inputs"]["initial_state_sha256"]!=DTM_STATE or
                meta["route"]["limit"]!=9700 or "dtm" not in cmd or cmd[cmd.index("dtm")+1]!="1"):
            raise ValueError("unverified DTM turn capture")
        return first,first+100
    if (meta["game"]=="sega" and first in (10800,11020) and meta["observed"]["boot"]=="SLPM_662.12 boot 00100008"
            and meta["route_id"]==SEGA_FIXED and meta["route"]["rtc"]==1700000000
            and cmd.count("segaEpoch")==1 and cmd[cmd.index("segaEpoch")+1]=="1700000000"):
        return first,10900 if first==10800 else 11028
    if (meta["game"]=="sega" and first==11020 and meta["observed"]["boot"]=="SLPM_662.12 boot 00100008"
            and meta["route_id"]=="2335f37726dddc2a47f0d438fb655350521d6dd60025f0a649b07c18b30091b4"):
        return first,first+8
    if (meta["game"]=="wrc" and first==14460 and meta["observed"]["state"]=="loaded frame 13900"
            and meta["inputs"]["initial_state_sha256"]):
        return first,first+8
    if (meta["game"]!="toca3" or first not in (5480,6100) or "osc" not in cmd
            or meta["observed"]["state"]!="loaded frame 5100" or not meta["inputs"]["initial_state_sha256"]):
        raise ValueError("unverified World Tour capture window")
    return first,first+100


def gs(code):
    anchor="        switch (h.type) {\n        case queue::kGif:"
    code=once(code,anchor,"        gs_probe::packet(h,payload);\n"+anchor)
    code=once(code,"            on_present(regs);","            on_present(regs);\n            gs_probe::picture(h.arg0);")
    code=once(code,"    static std::uint32_t cbp0 = ~0u, cbp1 = ~0u;",
              "    using gs_probe::cbp0;\n    using gs_probe::cbp1;")
    code=once(code,"if (!queue::active() && !g_path1_drawing) signal(reg, value);",
              "if (!gs_probe::replaying && !queue::active() && !g_path1_drawing) signal(reg, value);")
    # The game-facing control and the replay both request the actual bytes,
    # never the preceding frame or a cached, coalesced or ticketed download.
    code=once(code,"&& trip::arm(key, data, qwords)","&& !gs_probe::recording && trip::arm(key, data, qwords)")
    anchor="void read_image(std::uint8_t *data, std::uint32_t qwords) {"
    code=once(code,anchor,"static void probe_read_image(std::uint8_t *data, std::uint32_t qwords) {")
    anchor="void render_read_image(std::uint8_t *data, std::uint32_t qwords) {"
    code=once(code,anchor,"""void read_image(std::uint8_t *data, std::uint32_t qwords) {
    gs_probe::event(gs_probe::FifoRequest,qwords,g_shadow.offset);
    probe_read_image(data,qwords);
    if(gs_probe::recording) queue::post(static_cast<queue::Type>(gs_probe::FifoResponse),
                                        qwords,frames_run(),data,16*qwords);
}

"""+anchor)
    anchor="std::uint64_t read_privileged(std::uint32_t address) {"
    code=once(code,anchor,"static std::uint64_t probe_read(std::uint32_t address) {")
    anchor="void write_privileged(std::uint32_t address, std::uint64_t value) {"
    code=once(code,anchor,"""std::uint64_t read_privileged(std::uint32_t address) {
    const auto value=probe_read(address);
    gs_probe::event(gs_probe::Read,address,value);
    return value;
}

"""+anchor)
    for anchor,kind,args in (("    switch (address & 0x1FF0u) {","Write","address,value"),
                             ("void signal(std::uint32_t reg, std::uint64_t value) {","Signal","reg,value"),
                             ("void raise_finish() {","Finish","0,0")):
        event=f"    gs_probe::event(gs_probe::{kind},{args});"
        code=once(code,anchor,event+"\n"+anchor if kind=="Write" else anchor+"\n"+event)
    return HEADER+code+'\n#include "gs_stream.hpp"\n'


def gif(code):
    # During validation reconstruct the scanner cursor, but keep the actual
    # delivery order from the emulation thread (especially delayed PATH1).
    code=once(code,"if (((p.regs >> (p.reg * 4)) & 0xFu) == 0xEu &&",
              "if (!gs_probe::replaying && ((p.regs >> (p.reg * 4)) & 0xFu) == 0xEu &&")
    for anchor in ("g_stat = (g_stat & ~1u) | (v & 1u);","g_stat = (g_stat & ~2u) | (masked ? 2u : 0u);"):
        code=once(code,anchor,"{ "+anchor+" gs_probe::event(gs_probe::GifStatus,g_stat,0); }")
    return HEADER+code+"\nnamespace ps2::gif { void probe_status(std::uint32_t v){ g_stat=v; } }\n"


GPU=r"""
namespace ps2::gs::gpu {
void probe_submit(){
    flush_all();
    submit();
}
void probe_cursor(ps2::state::Stream& s){
    auto& im=g_image;
    s.pod(im.active);
    s.pod(im.dbp); s.pod(im.dbw); s.pod(im.dpsm);
    s.pod(im.dsax); s.pod(im.dsay); s.pod(im.rrw);
    s.pod(im.total); s.pod(im.done); s.pod(im.bpp); s.pod(im.lead_bits);
    s.pod(im.id); s.pod(g_image_ids); s.vec(im.pending);
    if(im.done>im.total || im.lead_bits>7 || !im.bpp || im.bpp>32)
        throw std::runtime_error("invalid GPU upload cursor");
}
}
"""

JNI=r"""
extern "C" JNIEXPORT jboolean JNICALL Java_org_pipeknight_mobile_Probe_gsReplay(
        JNIEnv* env,jobject,jstring dir,jboolean validate,jint stop,jint core){
    gs_probe::replay_core=core;
    const auto chars=env->GetStringUTFChars(dir,nullptr);
    if(!chars) return false;
    std::string path(chars);
    env->ReleaseStringUTFChars(dir,chars);
    if(!std::freopen((path+"/gs-replay.txt").c_str(),"w",stderr)) return false;
    ps2::g_options.pal=PAL_DISC;
    ps2::g_options.rate_forced=true;
    bool ok=gs_probe::replay(path,validate,stop);
    return std::fflush(stderr)==0 && ok;
}
"""


def host(code,game):
    first,end=WINDOWS[game]
    if game=="rre":
        from motegi import producer
        code=producer(code)
    if game=="wrc":
        anchor='#include "pilot_profile.hpp"'
        code=once(code,anchor,anchor+'\n#include "pilot_rig.hpp"')
        code=once(code,"    ps2::boot(entry,{name});","    o.rtc_epoch=1700000000;\n    ps2::boot(entry,{name});")
        code=once(code,"present();\n        overhead","present();\n        rig::field(ps2::frames_run());\n        overhead")
        code=once(code,"if(env && (f%500==0 || f+1==ps2::g_options.max_frames))",
                  "if(env && rig::capture_frame(f,ps2::g_options.max_frames))")
        code=once(code,"if(probeEnv) std::fflush(nullptr);",
                  'if(probeEnv && !rig::finish()) return "Invalid rig output";\n    if(probeEnv) std::fflush(nullptr);')
    anchor="    ps2::read_switches();"
    setup=f"""    if(probeEnv){{
        gs_probe::configure(rig::folder,{first},{end});
        setenv("PS2_EXACT_GS_READS","1",1);
        setenv("PS2_ANDROID_FIFO","0",1);
"""
    if game=="wrc":
        setup+='        setenv("PILOT_STATE",(rig::folder+"/qa-wrc-benchmark-13900-v1.state").c_str(),1);\n'
    code=once(code,anchor,setup+"    }\n"+anchor)
    anchor="        rig::field(ps2::frames_run());"
    code=once(code,anchor,anchor+"\n        if(probeEnv) gs_probe::boundary(ps2::frames_run());")
    anchor='    if(probeEnv && !rig::finish()) return "Invalid rig output";'
    code=once(code,anchor,'    if(probeEnv && !gs_probe::complete()) return "Invalid GS capture";\n'+anchor)
    return HEADER+code+JNI


def alternate_wrc(probe):
    # Keep the second short stream separate from the 14300 oracle.
    anchor='                boolean ok=gsReplay(dir.getPath(),'
    return once(probe,anchor,'''                if("14460".equals(args.getString("gsFirst"))) dir=new File(dir,"wrc-14460");
'''+anchor)


def generate(base,out,game,short_wrc=False,*,dtm_turn=False):
    if game=="wrc":
        native_kernel.generate(base,out,game,"coverage")
        pilot_rig.controller(base,out)
    else:
        pilot_rig.generate(base,out)
    for name,edit in (("gs.cpp",gs),("game.cpp",lambda s:host(s,game))):
        file=out/name
        file.write_text(edit(file.read_text()))
    (out/"gif.cpp").write_text(gif((base/"gs/gif.cpp").read_text()))
    gpu=out/"gpu.cpp"
    gpu.write_text('#include "ps2/state.hpp"\n'+gpu.read_text()+GPU)
    probe=(Path(__file__).parent/"Probe.java").read_text()
    if game=="toca3":
        p=out/"game.cpp"
        app=once(p.read_text(),"gs_probe::configure(rig::folder,5800,5900);",
                 "gs_probe::configure(rig::folder,gs_first,gs_first+100);")
        p.write_text("static unsigned gs_first=5800;\n"+app+"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_gsFirst(JNIEnv*,jobject,jint first){
    gs_first=first;
}
""")
        anchor="    private native void placement(int core);"
        probe=once(probe,anchor,"    private native void gsFirst(int first);\n"+anchor)
        # Pilot's class initializer loads the JNI library.
        anchor='                int window=Integer.parseInt(args.getString("timeline","0"));'
        probe=once(probe,anchor,"""                if(args.containsKey("gsFirst")){
                    int first=Integer.parseInt(args.getString("gsFirst"));
                    if(!testing || !"1".equals(args.getString("osc")) || (first!=5480 && first!=6100))
                        throw new IllegalArgumentException("bad World Tour window");
                    gsFirst(first);
                }
"""+anchor)
    anchor="    private native void placement(int core);"
    probe=once(probe,anchor,anchor+"\n    private native boolean gsReplay(String dir,boolean validate,int stop,int core);")
    anchor='            int limit=Integer.parseInt(args.getString("limit","500"));'
    probe=once(probe,anchor,"""            if(args.containsKey("gsReplay")){
                String mode=args.getString("gsReplay");
                int stop=Integer.parseInt(args.getString("gsStop","0"));
                if(!"verify".equals(mode) && !"time".equals(mode) && !"prefix".equals(mode)) throw new IllegalArgumentException("bad replay mode");
                if("prefix".equals(mode)!=(stop!=0) || stop < -20000) throw new IllegalArgumentException("bad prefix");
                Pilot.state(1);
                int core=Integer.parseInt(args.getString("gsCore","-1"));
                if(core < -1 || core > 7 || (core>=0 && stop!=0)) throw new IllegalArgumentException("bad replay core");
                boolean ok=gsReplay(dir.getPath(),"verify".equals(mode),stop,core);
                result.putString("result",ok?"GS replay complete":"GS replay failed");
                finish(ok?0:1,result);
                return;
            }
"""+anchor)
    if game=="toca2":
        anchor='                boolean ok=gsReplay(dir.getPath(),'
        probe=once(probe,anchor,'''                if(args.containsKey("gsFirst")){
                    if(!"9350".equals(args.getString("gsFirst")) || stop!=0 || args.containsKey("gsProfile"))
                        throw new IllegalArgumentException("bad DTM replay window");
                    dir=new File(dir,"dtm-9350");
                }
'''+anchor)
    if dtm_turn:
        if game!="toca2": raise ValueError("use Hockenheim for the turn capture")
        f=out/"game.cpp"
        f.write_text(once(f.read_text(),"gs_probe::configure(rig::folder,8700,8800);",
                          'gs_probe::configure(rig::folder+"/dtm-9350",9350,9450);'))
        anchor='                int window=Integer.parseInt(args.getString("timeline","0"));'
        probe=once(probe,anchor,'''                if(!dtm || !clean || limit!=9700 || !"9350".equals(args.getString("gsFirst")) ||
                   !"2".equals(args.getString("rigState")) || !"7700".equals(args.getString("fastUntil")))
                    throw new IllegalArgumentException("bad DTM turn control");
'''+anchor)
    (out/"Probe.java").write_text(probe)
    if short_wrc:
        if game!="wrc": raise ValueError("use WRC for the short window")
        f=out/"game.cpp"
        f.write_text(once(f.read_text(),"gs_probe::configure(rig::folder,14300,14400);",
                          'gs_probe::configure(rig::folder+"/wrc-14460",14460,14468);'))
        (out/"Probe.java").write_text(alternate_wrc(probe))
    package=out/"package.sh"
    package.write_text(once(package.read_text(),'"$src/Probe.java"','"$tmp/Probe.java"'))


if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3],sys.argv[4:]==["wrc-window"],
             dtm_turn=sys.argv[4:]==["dtm-turn"])
