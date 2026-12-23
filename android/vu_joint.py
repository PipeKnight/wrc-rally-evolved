"""Rebuild the VU generator in private staging and audit every emitted TOCA unit."""
from pathlib import Path
import subprocess
import sys

from profile_frontend import once
from pilot_manifest import file_hash


def fixed(source):
    # Match run_fast: resolve a pending P operation before reading Q, even
    # when both halves of a single instruction have synchronization work.
    for kind,op in (("New","flush"),("Dynamic","sync")):
        anchor=f'if (kind == ps2::vu::kQ{kind}) qread = "fl.{op}_q(r); ";'
        source=once(source,anchor,anchor.replace("qread =","qread +="))
    return once(source,'"vurecomp 19 toca-efu"','"vurecomp 20 toca-efu-pq"')


def compare(src,work,game):
    inputs=src.parents[1]/("toca-race-driver-"+game[-1])/"local/android"
    outputs=[]
    for name,tool in (("before",Path("./vurecomp-engine").resolve()),("after",work/"vurecomp-joint")):
        out=work/game/name
        out.mkdir(parents=True)
        subprocess.run([tool,inputs/"recorded-vu1",out,"--vu0-dir",inputs/"recorded-vu0"],check=True)
        outputs.append({f.name:f.read_text().splitlines() for f in out.glob("vu1_*.cpp")})
    a,b=outputs
    if "vu1_table.cpp" not in a or a.keys()!=b.keys() or a["vu1_table.cpp"]!=b["vu1_table.cpp"]:
        raise ValueError(f"{game}: different registration or unit set")
    changes=[]
    for unit in sorted(a):
        for old,new in zip(a[unit],b[unit],strict=True):
            if old==new: continue
            if (not old.startswith("L_1EA8: ") or "ep.issue(" not in old or "ep.wait(" in old
                    or new!=once(old,"fl.flush_q(r);","ep.wait(r, fl.t); fl.flush_q(r);")):
                raise ValueError(f"{game}: review additional generated change in {unit}")
            changes.append(unit)
    if len(changes)!={"toca2":0,"toca3":2}[game]:
        raise ValueError(f"{game}: unexpected number of joint issue sites")
    print(game,len(a),"units, joint wait sites",changes,flush=True)


def link(work):
    # Bind the actual archive digest into the APK so that a stock binary
    # cannot be mistaken for the joint P/Q build in a comparison.
    lib=Path("arm64-v8a-toca3-vu-joint.a")
    f=work/"link.sh"
    f.write_text(once(f.read_text(),'extra+=(-DPILOT_EXTRA_VU "$abi-$game-vu.a")',
                      f'extra+=(-DPILOT_EXTRA_VU "{lib}")'))
    f=work/"game.cpp"
    f.write_text(once(f.read_text(),"    register_mobile_vu();",
                      '    std::fprintf(stderr,"[vu-joint] sha256='+file_hash(lib)+'\\n");\n    register_mobile_vu();'))


if __name__=="__main__":
    if sys.argv[1]=="--link":
        link(Path(sys.argv[2]))
        sys.exit(0)
    work=Path(sys.argv[1])
    source=Path("engine/recomp/vurecomp_gen.cpp")
    copy=work/source.name
    copy.write_text(fixed(source.read_text()))
    subprocess.run(["clang++","-std=c++20","-O2","-Iengine/runtime/include","-Iengine/runtime/src",
                    "-Iengine/recomp","engine/recomp/vurecomp.cpp",copy,"-o",work/"vurecomp-joint"],check=True)
    for game in ("toca2","toca3"):
        compare(Path(__file__).resolve().parent,work,game)
