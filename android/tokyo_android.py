"""Stage Tokyo-specific boot, desktop-timed inputs and cumulative interpreter counters."""
import json
from pathlib import Path
import re
import sys

import pilot_rig
import tokyo_vu
from pilot_manifest import file_hash
from profile_frontend import once
from tokyo import GUARDS,REPOS,installed,pilot,select,staged


def header(core,plan):
    info=core.metadata
    fields=",".join(map(str,plan["shots"]))
    archives=",".join(json.dumps(s) for s in info["archives"])
    axes=",".join("{"+",".join(map(str,row))+"}" for row in plan["axis"])
    return f'''#pragma once
namespace tokyo {{
constexpr const char* boot="{info['boot']}";
constexpr unsigned length={info['elf_bytes']};
constexpr const char* archives[]={{{archives}}};
constexpr unsigned shots[]={{{fields}}};
inline bool shot(unsigned f) {{
    return std::binary_search(std::begin(shots),std::end(shots),f);
}}
inline void configure(ps2::Options& o,const std::vector<jint>& pad) {{
    o.rtc_epoch={plan["rtc"]};
    for(std::size_t i=0;i+2<pad.size();i+=3)
        o.presses.push_back({{unsigned(pad[i]),unsigned(pad[i+1]),std::uint16_t(pad[i+2])}});
    o.axis_presses={{{axes}}};
}}
}}
'''


def guarded_gs(core,gs):
    """Use exactly the guarded desktop draw decision and leave strip history intact."""
    game=core.game
    if game not in GUARDS: return gs
    desktop=(core.runner.parents[2]/"runtime/src/gs/gs.cpp").read_text()
    signature={"txrz":"static Context *txrz_text_filter","txrd2":"static bool txrd2_overflow",
               "txr3":"static bool txr3_camera_overflow"}[game]
    first=desktop.index(signature)
    function=desktop[first:desktop.index("\n}\n",first)+3]
    if GUARDS[game] not in function: raise ValueError("Check desktop graphics override")
    key="[[gnu::always_inline]] static inline void kick(bool draw) {"
    gs=once(gs,key,function+"\n"+key)
    if game=="txrz":
        gs=once(gs,"            Vertex adjusted[3];",
                "            Context *hud = prim == 6 ? txrz_text_filter(s) : nullptr;\n            Vertex adjusted[3];")
        key="            if (clipped) { clipped->scissor = saved; ++g_setup_generation; }"
        return once(gs,key,key+"\n            if (hud) { hud->tex1 &= ~0x60ull; ++g_setup_generation; }")
    line,=[v for v in desktop.splitlines() if "_overflow(s)" in v and game in v]
    if game=="txr3":
        return once(gs,"    kick(draw);",line)
    key="    if (s.count < needed) return;\n"
    return once(gs,key+"    if (draw) {",key+line)


def generate(base,out,game):
    src=Path(__file__).parent
    core=select(game,*installed(game))
    stage=Path.cwd()
    selection=staged(core,stage)
    plan=pilot(core)
    app_id=selection["identity"]["program"]
    if not re.fullmatch(r"[A-Z0-9._]+",app_id): raise ValueError("Unexpected DVD program")
    vu=tokyo_vu.verify(core,stage)["archive"]
    ee=file_hash(stage/f"arm64-v8a-{game}/libps2game.a")
    pilot_rig.generate(base,out)
    (out/"tokyo_plan.hpp").write_text(header(core,plan))
    app=(out/"game.cpp").read_text()
    app=once(app,'#include "pilot_rig.hpp"', '''#include "tokyo_plan.hpp"
#include "tokyo_boot.hpp"
#include "pilot_rig.hpp"
extern "C" unsigned long long tokyo_ee_calls();
extern "C" unsigned long long tokyo_vu0_calls();''')
    app=once(app,"std::string play(int fd,", "std::string play(JNIEnv* env,jclass pilot,int fd,")
    app=once(app,"Pilot_boot(JNIEnv* e,jclass,jint fd","Pilot_boot(JNIEnv* e,jclass pilot,jint fd")
    app=once(app,"reason=play(fd,","reason=play(e,pilot,fd,")
    entry="    auto file=name.substr("
    app=once(app,entry,'''    auto matches=[&](std::vector<uint8_t>& bytes,bool loader) {
        auto method=env->GetStaticMethodID(pilot,"matchesCore","(Ljava/nio/ByteBuffer;Z)Z");
        if(!method) return false;
        auto data=env->NewDirectByteBuffer(bytes.data(),bytes.size());
        if(!data) return false;
        auto ok=env->CallStaticBooleanMethod(pilot,method,data,jboolean(loader));
        env->DeleteLocalRef(data);
        return !env->ExceptionCheck() && ok;
    };
    if(!tokyo::choose(fd,size,name,elf,tokyo::boot,DISC_ID,tokyo::length,tokyo::archives,matches))
        return "Choose the disc used to prepare this pilot.";
'''+entry)
    app=once(app,"    register_generated_code();",f'''    if(probeEnv) {{
        tokyo::configure(o,sequence);
        std::fprintf(stderr,"[tokyo] boot=%s program=%s pal=%d rtc=%llu buttons=%zu axes=%zu ee={ee} vu={vu}\\n",
            tokyo::boot,DISC_ID,PAL_DISC,(unsigned long long)o.rtc_epoch,o.presses.size(),o.axis_presses.size());
    }}
    register_generated_code();''')
    # QA uses the exact desktop apply_presses() before latch_pads(). Keep the
    # activity's touch and controller input independent of the test route.
    app=once(app,"    u8 p[]={axes[0],axes[1],axes[2]};","    if(!probeEnv){\n    u8 p[]={axes[0],axes[1],axes[2]};")
    app=once(app,"    rig::prepare(ps2::frames_run()+1);","    }")
    app=once(app,"if(env && rig::capture_frame(f,ps2::g_options.max_frames))",
             "if(env && !rig::clean && tokyo::shot(f))")
    app=once(app,"if(fastProbe() && ps2::frames_run()%",
             "if(fastProbe() && (rig::clean || !tokyo::shot(ps2::frames_run())) && ps2::frames_run()%")
    app=once(app,"        rig::field(ps2::frames_run());",'''        rig::field(ps2::frames_run());
        if(probeEnv && !(ps2::frames_run()%100))
            std::fprintf(stderr,"[tokyo-interp] f=%llu ee=%llu vu0=%llu vu1=%llu\\n",
                (unsigned long long)ps2::frames_run(),tokyo_ee_calls(),tokyo_vu0_calls(),
                (unsigned long long)ps2::vu1_interpreted_calls());''')
    guard=f'\n    setenv("{GUARDS[game]}","1",1);' if game in GUARDS else ""
    app=once(app,'    setenv("PS2_LANGUAGE","1",1);','''    setenv("PS2_LANGUAGE","1",1);
    setenv("PS2_INTERP_RANGE","0,0",1);'''+guard)
    (out/"game.cpp").write_text(app)
    for unit,func,value in (("interp","ee","ps2::g_entries"),("vu_micro","vu0","ps2::vu::g_vu0_interpreted")):
        code=(base/(unit+".cpp")).read_text()
        (out/(unit+".cpp")).write_text(code+f'\nextern "C" unsigned long long tokyo_{func}_calls(){{return {value};}}\n')
    (out/"gs.cpp").write_text(guarded_gs(core,(out/"gs.cpp").read_text()))
    java=(src/"Pilot.java").read_text()
    key='    static { System.loadLibrary("pilot"); }'
    def digest(field):
        return ",".join(str((n+128)%256-128) for n in bytes.fromhex(selection[field]))
    java=once(java,key,key+'''
    static boolean matchesCore(java.nio.ByteBuffer bytes,boolean loader) throws java.security.NoSuchAlgorithmException {
        java.security.MessageDigest md=java.security.MessageDigest.getInstance("SHA-256");
        md.update(bytes);
        byte[] expected=loader ? new byte[]{'''+digest("boot_sha256")+'''} : new byte[]{'''+digest("elf_sha256")+'''};
        return java.util.Arrays.equals(md.digest(),expected);
    }''')
    (out/"Pilot.java").write_text(java)
    probe=once((src/"Probe.java").read_text(),"limit>20000","limit>"+str(plan["limit"]))
    fields=",".join(map(str,plan["shots"]))
    probe=once(probe,"                clearFrame(limit-1);",
               "                for(int f:new int[]{"+fields+"}) if(f<=limit) clearFrame(f);")
    (out/"Probe.java").write_text(probe)
    link=(out/"link.sh").read_text()
    link=once(link,"rre) id=",f"{game}) id={app_id}; pal={int(plan['hz']==50)};;\nrre) id=")
    (out/"link.sh").write_text(once(link,'-I"$src" "$tmp/game.cpp"','-I"$src" -I"$tmp" "$tmp/game.cpp"'))
    label={"txrz":"Zero","txrd":"Drift","txrd2":"Drift 2","txr3":"3"}[game]
    package=(out/"package.sh").read_text()
    package=once(package,"rre) label=",f"{game}) label='Tokyo Xtreme Racer {label}'; id={app_id};;\nrre) label=")
    package=once(package,"rre) repo=",f"{game}) repo={REPOS[game]};;\nrre) repo=")
    package=once(package,'"$src/Pilot.java" "$src/Probe.java"','"$tmp/Pilot.java" "$tmp/Probe.java"')
    package=once(package,'"$src/pilot-routes.json"','"$tmp/route.json"')
    (out/"route.json").write_text(json.dumps({game:plan}))
    # Keep interactive autoplay limited to menu navigation.
    first={"txrz":12000,"txrd2":8600,"txrd":7550,"txr3":11400}[game]
    package=package[:package.index("# Hand control")]+f"""bench=[int(i) for row in steps for i in row]
steps=[row for row in steps if row[0]<{first}]
until={first-200}
"""+package[package.index('with open("Drive.java"'):]
    (out/"package.sh").write_text(package)


if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
