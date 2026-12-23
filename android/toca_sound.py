"""Add a fixed steering SurfaceView and measured AAudio endpoint to an ordered build."""
from pathlib import Path
import sys

import motegi
import pilot_ordered
from wrc_wire import surface
from profile_frontend import once


def native(code):
    a="    if(!probeEnv && AAudio_createStreamBuilder"
    code=once(code,a,"    if((!probeEnv || toca_sound::mode==3) && AAudio_createStreamBuilder")
    a="            if(AAudioStream_requestStart(audio)==AAUDIO_OK)"
    code=once(code,a,a+"""{
                if(toca_sound::mode==3) toca_sound::start(audio);""")
    a="                    if(active && !stop && !fastProbe()) AAudioStream_write(audio,samples,frames,5000000);\n                });"
    code=once(code,a,"""                    if(active && !stop && !fastProbe()){
                        if(toca_sound::mode==3) toca_sound::push(audio,samples,frames);
                        else AAudioStream_write(audio,samples,frames,5000000);
                    }
                });
            }""")
    a="    std::thread consumer,geometry;"
    code=once(code,a,"""    if(toca_sound::mode==3 && (!audio || !toca_sound::used || toca_sound::rate!=48000 ||
       toca_sound::channels!=2 || toca_sound::format!=AAUDIO_FORMAT_PCM_I16)){
        ps2::set_audio_sink({});
        if(audio) AAudioStream_close(audio);
        return "Invalid TOCA audio endpoint";
    }
"""+a)
    a="        rig::field(ps2::frames_run());"
    code=once(code,a,a+"""
        if(toca_sound::mode==3) toca_sound::field(audio,ps2::frames_run());""")
    a="    o.on_vblank={};\n    ps2::set_audio_sink({});"
    code=once(code,a,a+"""
    const bool audio_ok=toca_sound::mode!=3 || toca_sound::finish(audio,rig::folder);""")
    a="    return ps2::halt_reason();"
    code=once(code,a,'    if(!audio_ok) return "Incomplete TOCA sound journal";\n'+a)
    return '#include "toca_sound.hpp"\n'+code+"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_tocaSound(
        JNIEnv*,jobject,jint mode,jboolean detail){
    toca_sound::mode=mode;
    toca_sound::detail=detail;
}
"""


def probe(code,game,*,minute=False):
    limit,fast,control,optimized=(9700,7700,26,43) if game=="toca2" else (6400,4500,15,47)
    if minute:
        limit=11700 if game=="toca2" else 9000
        control=0
    a="    private native void timeline("
    code=once(code,a,"    private native void tocaSound(int mode,boolean detail);\n"+a)
    a='                HandlerThread thread=new HandlerThread("TestSurface");'
    code=once(code,a,f'''                if(args.containsKey("tocaSound")){{
                    int cell=Integer.parseInt(args.getString("tocaSound"));
                    boolean detail="1".equals(args.getString("soundDetail"));
                    if(!testing || !dtm || !direct || limit!={limit} || fast!={fast} || window!=0 ||
                       (path!={control} && path!={optimized}) || !"2".equals(args.getString("rigState")) ||
                       !"1".equals(args.getString("native32")) || !"1".equals(args.getString("worker")) ||
                       (cell!=2 && cell!=3) || (detail && (!clean || cell!=3))
                       {"|| (path==0 && (clean || cell!=2))" if minute else ""})
                        throw new IllegalArgumentException("bad TOCA sound trial");
                    tocaSound(cell,detail);
                    String token=args.getString("motegiLaunch");
                    Motegi stage=Motegi.launch(getTargetContext(),token);
                    result.putString("launch","foreground");
                    android.util.Log.i("PS2Pilot","Motegi ready "+cell+" 2 foreground");
                    try{{
                        Pilot.screen(stage.target());
                        result.putString("result",Pilot.boot(file.getFd(),card.getPath(),limit,true));
                    }}finally{{
                        try{{
                            stage.holdForSnapshots(token);
                            result.putString("motegiRelease",token);
                        }}finally{{
                            Pilot.screen(null);
                            boolean visible=stage.valid();
                            runOnMainSync(stage::finish);
                            if(!visible) throw new IllegalStateException("TOCA lost focus");
                        }}
                    }}
                    result.putInt("presented",0);
                    try(FileOutputStream images=new FileOutputStream(new File(dir,"rig-images.txt"))){{}}
                }}else{{
'''+a)
    a='            }\n            status="frame limit reached"'
    return once(code,a,'                }\n'+a)


def interruptible(out):
    """A fixed-size test cannot recover a missing picture. Drain instead of reconfiguring a lost surface."""
    path=out/"gpu.cpp"
    code=once(path.read_text(),"if (reconfigure) configure_surface();",
              "if (!toca_acquire_failed(unsigned(st.status)) && reconfigure) configure_surface();")
    path.write_text("extern bool toca_acquire_failed(unsigned);\n"+code)
    path=out/"game.cpp"
    code=once(path.read_text(),"            rig::before_present(f);",
              "            if(toca_sound::mode && stop) return;\n            rig::before_present(f);")
    code=once(code,"    if(probeEnv && !rig::finish())",'''    if(toca_sound::mode && stop){
        ps2::set_audio_sink({});
        if(audio) AAudioStream_close(audio);
        return "TOCA presentation interrupted";
    }
    if(probeEnv && !rig::finish())''')
    code=once(code,"jint mode,jboolean detail){","jint mode,jboolean detail,jboolean inject){")
    code=once(code,"    toca_sound::mode=mode;",'''    if(inject) setenv("PS2_PRESENT_FAKE","5:12",1);
    toca_sound::mode=mode;''')
    path.write_text(code+'''
bool toca_acquire_failed(unsigned status){
    if(!toca_sound::mode) return false;
    stop=true;
    __android_log_print(ANDROID_LOG_ERROR,"PS2Pilot","TOCA acquisition failed status=%u",status);
    return true;
}
''')
    path=out/"Probe.java"
    code=once(path.read_text(),"tocaSound(int mode,boolean detail);","tocaSound(int mode,boolean detail,boolean inject);")
    code=once(code,"                    tocaSound(cell,detail);",'''                    boolean inject="1".equals(args.getString("tocaLost"));
                    if(inject && path!=0) throw new IllegalArgumentException("Expected silent loss challenge");
                    tocaSound(cell,detail,inject);''')
    code=once(code,"                        Pilot.screen(stage.target());",'''                        stage.watch(()->Pilot.state(2));
                        if(!stage.valid()) throw new IllegalStateException("TOCA lost focus before boot");
                        Pilot.screen(stage.target());''')
    path.write_text(code)


def endurance(out,game):
    """Keep long-grid inputs, timer mirrors and length out of ordinary steering pilots."""
    clio=game=="toca3"
    first,hz,mode=(7700,60,47) if clio else (8700,50,43)
    short,last=first+60*hz,first+1200*hz
    macros="#define TOCA_ENDURANCE\n"+("#define TOCA_CLIO\n" if clio else "")
    for unit in ("gpu.cpp","gs.cpp","game.cpp"):
        path=out/unit
        code=path.read_text()
        if unit=="game.cpp":
            code=once(code,"jboolean detail,jboolean inject){","jboolean detail,jboolean inject,jint limit){")
            code=once(code,"    toca_sound::mode=mode;",
                      ("    ordered_strip::Ring::first=7100;\n" if clio else "")+
                      "    toca_sound::end_field=unsigned(limit);\n    toca_sound::mode=mode;")
        path.write_text(macros+code)
    path=out/"Probe.java"
    code=once(path.read_text(),"boolean detail,boolean inject);","boolean detail,boolean inject,int limit);")
    code=once(code,"tocaSound(cell,detail,inject);","tocaSound(cell,detail,inject,limit);")
    code=once(code,"limit<100 || limit>20000",f'''(limit!={short} && limit!={last}) ||
                !"1".equals(args.getString("tocaEndurance")) || !args.containsKey("tocaSound") ||
                !"0".equals(args.getString("drive")) || !"0".equals(args.getString("geometry")) ||
                (limit=={last} && (!"1".equals(args.getString("clean")) || !"0".equals(args.getString("waits")) ||
                    !"3".equals(args.getString("tocaSound")) || !"0".equals(args.getString("soundDetail")) || path!={mode}))''')
    code=once(code,"!direct || limit!="+("9000" if clio else "11700")+" || fast!=",
              f"!direct || (limit!={short} && limit!={last}) || fast!=")
    if clio:
        code=once(code,'if(dtm && !"1".equals(args.getString("osc")))','if(dtm)')
        code=once(code,'"rig-seed.ps2"','"rig-clio-seed.ps2"')
        code=once(code,'?5100:8000','?7100:8000')
    path.write_text(code)


def placement(out):
    """Same serial minute controls for default and prime-core placement."""
    path=out/"game.cpp"
    code=once(path.read_text(),'#include "toca_cpu.hpp"','#include "toca_place.hpp"')
    code=once(code,"jboolean detail,jboolean inject){","jboolean detail,jboolean inject,jboolean prime){")
    code=once(code,"    toca_sound::mode=mode;","    toca_place::prime=prime;\n    toca_sound::mode=mode;")
    code=once(code,"    PilotProfile metrics;","    toca_place::Producer placement;\n    PilotProfile metrics;")
    a="        toca_cpu::sample(toca_cpu::producer,ps2::frames_run());"
    code=once(code,a,a+"\n        placement.observe(ps2::frames_run());")
    a="    if(toca_sound::mode && stop){"
    code=once(code,a,"    const bool placement_ok=placement.finish();\n"+a)
    a="    if(!audio_ok)"
    path.write_text(once(code,a,'    if(!placement_ok) return "Invalid TOCA producer placement";\n'+a))
    path=out/"Probe.java"
    code=once(path.read_text(),"boolean detail,boolean inject);","boolean detail,boolean inject,boolean prime);")
    path.write_text(once(code,"                    tocaSound(cell,detail,inject);",'''                    String core=args.getString("tocaCore","");
                    boolean prime="7".equals(core);
                    if((!prime && !"auto".equals(core)) || !"0".equals(args.getString("geometry")) ||
                       (prime && (cell!=3 || path==0 || inject)))
                        throw new IllegalArgumentException("Invalid TOCA producer placement");
                    tocaSound(cell,detail,inject,prime);'''))


def generate(base,out,game,*,minute=False,clock=False,split=False,long_grid=False,place=False,unpack=False):
    if clock and not minute: raise ValueError("the clock probe requires the minute tape")
    if split and not clock: raise ValueError("use timed tapes for split VIF1")
    if long_grid and not split: raise ValueError("endurance requires the interruptible pilot")
    if place and (not split or long_grid): raise ValueError("placement requires a protected minute")
    if unpack and (not split or long_grid or place): raise ValueError("use a dedicated serial unpack comparison")
    pilot_ordered.generate(base,out,game)
    for name,edit in (("game.cpp",native),("Probe.java",lambda s:probe(s,game,minute=minute))):
        path=out/name
        path.write_text(edit(path.read_text()))
    capacity=1700 if game=="toca2" else 1300
    if minute:
        capacity=3700 if game=="toca2" else 3900
        path=out/"game.cpp"
        code=once(path.read_text(),'#include "toca_sound.hpp"','#define TOCA_MINUTE\n#include "toca_cpu.hpp"')
        for anchor,journal,f in (("rig::after_present(f);","renderer","f"),
                                 ("rig::field(ps2::frames_run());","producer","ps2::frames_run()")):
            code=once(code,anchor,anchor+f"\n        toca_cpu::sample(toca_cpu::{journal},{f});")
        a="    if(!audio_ok)"
        if clock:
            code=once(code,'#include "toca_cpu.hpp"','#include "toca_cpu.hpp"\n#include "toca_race_clock.hpp"')
            marker="        rig::field(ps2::frames_run());"
            code=once(code,marker,marker+"\n        toca_race_clock::observe(ps2::frames_run());")
            code=once(code,a,'    if(toca_sound::mode && !toca_race_clock::finish(rig::folder)) return "Incomplete TOCA race clock";\n'+a)
            java=out/"Probe.java"
            marker='                            result.putString("motegiRelease",token);'
            java.write_text(once(java.read_text(),marker,marker+'''
                            result.putString("tocaCallbacks",stage.launchTrace());'''))
        path.write_text(once(code,a,'    if(toca_sound::detail && !toca_cpu::finish(rig::folder)) return "Incomplete TOCA CPU journal";\n'+a))
    if long_grid: capacity=60700 if game=="toca2" else 72600
    surface(out,capacity,sound=True)
    if split: interruptible(out)
    if long_grid: endurance(out,game)
    if place: placement(out)
    if unpack:
        import toca_unpack
        toca_unpack.android(base,out)
    motegi.activity(out,'"$tmp/Probe.java"')


if __name__=="__main__":
    mode=sys.argv[4]
    protected=mode in ("split","endurance","place","unpack","stream","burst")
    generate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3],minute=protected or mode in ("minute","clock"),
             clock=protected or mode=="clock",split=protected,long_grid=mode=="endurance",place=mode=="place",
             unpack=mode in ("unpack","stream","burst"))
    if mode=="burst":
        import toca_burst
        toca_burst.generate(Path(sys.argv[1]),Path(sys.argv[2]))
    if mode=="stream":
        # Share the protected two-arm protocol. Build the new VIF1 unit
        # directly from the pinned runtime rather than stacking decoders.
        import toca_stream
        toca_stream.generate(Path(sys.argv[1]),Path(sys.argv[2]))
