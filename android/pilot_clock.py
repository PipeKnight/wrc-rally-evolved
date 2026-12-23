"""Cold-boot World Tour diagnosis: vary RTC and GS download policy independently."""
from pathlib import Path
import sys

import pilot_vu
from profile_frontend import once


def generate(base,out):
    pilot_vu.generate(base,out,"toca3")
    src=Path(__file__).parent
    header=(src/"pilot_rig.hpp").read_text()
    (out/"pilot_rig.hpp").write_text(once(header,"if(dtm && f>=checkpoint_field){","if(f>=checkpoint_field){"))
    app=(out/"game.cpp").read_text()
    anchor="    ps2::read_switches();"
    app=once(app,anchor,"""    if(probeEnv && clock_exact){
        setenv("PS2_EXACT_GS_READS","1",1);
        setenv("PS2_ANDROID_FIFO","0",1);
    }
"""+anchor)
    app=once(app,"if(rig::dtm) o.rtc_epoch=1700000000;",r"""if(probeEnv){
        if(!clock_epoch || rig::dtm) return "Invalid clock control";
        o.rtc_epoch=clock_epoch;
        std::fprintf(stderr,"[vu-clock] epoch=%u exact=%u\n",clock_epoch,clock_exact);
    }""")
    (out/"game.cpp").write_text("static unsigned clock_epoch,clock_exact;\n"+app+r"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_vuClock(JNIEnv*,jobject,jint epoch,jboolean exact){
    clock_epoch=epoch;
    clock_exact=exact;
}
extern "C" std::uint64_t __real__ZN3ps211rtc_secondsEv();
extern "C" std::uint64_t __wrap__ZN3ps211rtc_secondsEv(){
    auto v=__real__ZN3ps211rtc_secondsEv();
    std::fprintf(stderr,"[vu-rtc] field=%u cycles=%llu returned=%llu\n",unsigned(ps2::frames_run()),
                 (unsigned long long)ps2::now(),(unsigned long long)v);
    return v;
}
""")
    link=out/"link.sh"
    link.write_text(once(link.read_text(),"-shared ","-shared -Wl,--wrap=_ZN3ps211rtc_secondsEv "))
    java=(src/"Probe.java").read_text()
    anchor="    private native void placement(int core);"
    java=once(java,anchor,anchor+"\n    private native void vuClock(int epoch,boolean exact);")
    anchor="                Pilot.state(1);"
    java=once(java,anchor,anchor+"""
                vuClock(Integer.parseInt(args.getString("vuClock","0")),"1".equals(args.getString("vuExact")));""")
    (out/"Probe.java").write_text(java)
    pack=out/"package.sh"
    pack.write_text(once(pack.read_text(),'"$src/Probe.java"','"$tmp/Probe.java"'))


if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]))
