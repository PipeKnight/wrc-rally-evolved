"""Use the two standalone VU archives in one private ordered TOCA build."""
from pathlib import Path
import sys

from pilot_manifest import file_hash
from profile_frontend import once


def names(game):
    if game not in ("toca2","toca3"): raise ValueError("unexpected game")
    suffix="-joint" if game=="toca3" else ""
    base="arm64-v8a-"+game+"-vu"+suffix
    return base+".a",base+"-neon.a","vu-pair-"+game+suffix


def archives(stage,game):
    a,b,exe=names(game)
    hashes={n:h for h,n in map(str.split,(stage/(exe+".sha256")).read_text().splitlines())}
    if set(hashes)!={a,b,exe,a[:-2]+"-arm.a"} or any(file_hash(stage/n)!=h for n,h in hashes.items()):
        raise ValueError("rebuild the matching standalone VU pair")
    return hashes


def receipt(game,hashes,arm):
    a,b,_=names(game)
    if arm not in (0,1): raise ValueError("invalid VU selection")
    return f"[vu-pair] arm={arm} control={hashes[a]} neon={hashes[b]}"


def link(work,game):
    a,b,_=names(game)
    hashes=archives(Path.cwd(),game)
    f=work/"link.sh"
    f.write_text(once(f.read_text(),'extra+=(-DPILOT_EXTRA_VU "$abi-$game-vu.a")',
                      f'extra+=(-DPILOT_EXTRA_VU "{a}" "{b}")'))
    f=work/"game.cpp"
    code=once(f.read_text(),"void register_mobile_vu();","""void register_mobile_vu();
void register_neon_vu();
static int vu_arm=-1;
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_vuArm(JNIEnv*,jobject,jint arm){
    vu_arm=arm;
}""")
    code=once(code,"    register_mobile_vu();",f'''    if(vu_arm==0){{
        register_mobile_vu();
        std::fprintf(stderr,"{receipt(game,hashes,0)}\\n");
    }}else if(vu_arm==1){{
        register_neon_vu();
        std::fprintf(stderr,"{receipt(game,hashes,1)}\\n");
    }}else return "Missing VU comparison arm";''')
    f.write_text(code)
    f=work/"Probe.java"
    code=once(f.read_text(),"    private native void ordered(","    private native void vuArm(int arm);\n    private native void ordered(")
    anchor="            ordered(path,profile);"
    f.write_text(once(code,anchor,anchor+'''
            if(!args.containsKey("gsReplay")) vuArm(Integer.parseInt(args.getString("vuArm","-1")));'''))


if __name__=="__main__":
    link(Path(sys.argv[1]),sys.argv[2])
