"""Run the staged Android GS and its microcases headlessly on Linux Vulkan."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from gs_series import LATEST_SUITE,MATCHED_CONTROL,ordered_receipt,palette_coverage,receipt
from pilot_manifest import file_hash
from profile_frontend import once
import pilot_ordered


MAIN=r"""
#include "ordered_strip.hpp"
#include "gs_events.hpp"
#include <cstdlib>
#include <string>
bool rig_sampling=false;
unsigned rig_mobile_batches=0,rig_render_field=0;
long long rig_surface_ns=0;
void rig_vblank(unsigned f){ rig_render_field=f; }
void rig_packet(unsigned,unsigned,unsigned,unsigned,const void*){ std::abort(); }
namespace ordered_strip { bool micro(); }
namespace ps2::gs::gpu { bool finish_ordered_clock(const std::string&); }
int main(int argc,char** argv){
    if(argc!=2 && argc!=3) return 2;
    ordered_strip::mode=static_cast<ordered_strip::Mode>(std::atoi(argv[1]));
    if(const char* window=std::getenv("ORDERED_CLOCK_FIRST")) ordered_strip::clock_first=std::atoi(window);
    const bool ok=argc==2 ? ordered_strip::micro() : gs_probe::replay(argv[2],true,0);
    ordered_strip::report();
    if(ok && ordered_strip::clock_first && !ps2::gs::gpu::finish_ordered_clock(".")) return 1;
    return ok ? 0 : 1;
}
"""


def local_oracle(source):
    """Keep mobile comparisons explicit. Only the Linux driver is the local speed-path control."""
    anchor="static void compare(const Byte* a,const Byte* b,std::size_t n,const char* label){"
    return '#include <openssl/sha.h>\n'+once(source,anchor,anchor+r"""
    if(std::getenv("ORDERED_LOCAL_CONTROL") &&
            (!std::strcmp(label,"VRAM") || !std::strcmp(label,"/gs-end.bin"))){
        // The entire masked final GS/GIF snapshot participates in the comparison.
        // Also report the direct Android mismatch, even on the control.
        unsigned char digest[SHA256_DIGEST_LENGTH];
        SHA256(b,n,digest);
        std::size_t different=0,first=n;
        if(std::memcmp(a,b,n)){
            for(std::size_t i=0;i<n;++i) if(a[i]!=b[i]){
                first=std::min(first,i);
                ++different;
            }
        }
        std::fprintf(stderr,"[host-control] %s %u %llu %zu %zu %zu ",label,marker,
                     (unsigned long long)commands,n,different,first);
        for(auto c:digest) std::fprintf(stderr,"%02x",unsigned(c));
        std::fputc('\n',stderr);
        return;
    }""")


def runtime(engine,wgpu,build,marker):
    """Cache only the engine objects. Recompile all generated GS units."""
    build.mkdir(exist_ok=True)
    if not (build/marker).exists() and any(build.iterdir()):
        raise ValueError("use a dedicated empty build directory")
    (build/marker).touch()
    # Redirect the Android timestamp-period log; no JNI, discs or guest code.
    stub=build/"android/log.h"
    stub.parent.mkdir(exist_ok=True)
    if not stub.exists():
        stub.write_text('#define __android_log_print(level,tag,...) std::fprintf(stderr,__VA_ARGS__)\n')
    for header in ("webgpu.h","wgpu.h"):
        if file_hash(wgpu/"include/webgpu"/header)!=file_hash(Path("wg/include/webgpu")/header):
            raise ValueError("different wgpu-native headers")
    subprocess.run(["cmake","-G","Ninja","-S",engine,"-B",build,"-DCMAKE_CXX_COMPILER=clang++-18",
                    "-DCMAKE_BUILD_TYPE=Release",f"-DPS2_WGPU_DIR={wgpu}",
                    f"-DCMAKE_CXX_FLAGS=-I{build} -ffp-contract=off -mavx2"],check=True)
    subprocess.run(["cmake","--build",build,"-j","6","--target","ps2runtime"],check=True)


def link(engine,wgpu,build,work,name):
    src=Path(__file__).resolve().parent
    base=engine/"runtime/src"
    binary=build/name
    includes=[src,base,base/"gs",base/"gs/gpu",engine/"recomp",engine/"runtime/include",wgpu/"include",build]
    subprocess.run(["clang++-18","-std=gnu++20","-O2","-mavx2","-ffp-contract=off","-DNDEBUG","-DPS2_GPU",
                    *["-I"+str(d) for d in includes],*[work/(unit+".cpp") for unit in ("gs","gpu","gif","main")],
                    build/"libps2runtime.a",wgpu/"lib/libwgpu_native.a","-ldl","-lpthread","-lm","-lcrypto","-o",binary],check=True)
    return binary


def build(engine,wgpu,build,*,diagnostic=None,name="ordered"):
    src=Path(__file__).resolve().parent
    base=engine/"runtime/src"
    runtime(engine,wgpu,build,"ordered-host")
    with tempfile.TemporaryDirectory(dir=build) as temp:
        work=Path(temp)
        pilot_ordered.generate(base,work,"toca2")
        (work/"gs_stream.hpp").write_text(local_oracle((src/"gs_stream.hpp").read_text()))
        (work/"main.cpp").write_text(MAIN)
        if diagnostic: diagnostic(work)
        modules=re.findall(r'kOrdered(\w+)\[\]=R"GSW\((.*?)\)GSW";',(work/"gpu.cpp").read_text(),re.S)
        if not {"Vector","Indexed","Unroll","Mixed","Solid","Sprite16","Prefix","Tour","Sweep","Columns","Lanes","Inset","Overlay","Raw","Dual"}.issubset(dict(modules)): raise ValueError("missing shaders")
        for module,source in modules:
            print(module,flush=True)
            subprocess.run(["./check-wgsl"],input=source.encode(),check=True)
        return link(engine,wgpu,build,work,name)


def clock_file(binary,stream,mode,first,window):
    suffix="" if first==window else f"-{first}"
    return binary.parent/f"{stream.name}-{mode}{suffix}-clock.bin"


def test(binary,modes,stream,local=False,*,inspect=None,clock=False,clock_first=None):
    env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
             XDG_RUNTIME_DIR=str(binary.parent),MESA_SHADER_CACHE_DIR=str(binary.parent),LP_NUM_THREADS="6")
    env.pop("ORDERED_LOCAL_CONTROL",None)
    env.pop("ORDERED_CLOCK_FIRST",None)
    if clock and not stream or clock_first is not None and not clock:
        raise ValueError("use a complete clock stream")
    if stream:
        stream=stream.resolve()
        meta=json.loads((stream/"run.json").read_text())
        if meta["game"] not in ("toca2","toca3") or any(file_hash(stream/k)!=v for k,v in meta["stream"].items()):
            raise ValueError("unverified TOCA capture")
        expected=receipt((stream/"runtime-waits.txt").read_text(),"record")
        if clock:
            from pilot_gs import DTM_CLOCKS,DTM_TURN,TOUR_MIXED,TOUR_OVERLAY
            first=expected["first"] if clock_first is None else clock_first
            if first!=expected["first"] and not (expected["first"]==DTM_TURN and first in DTM_CLOCKS or
                    expected["first"]==5480 and first==TOUR_MIXED and modes in ([0,15,47],[0,47,57]) or
                    expected["first"]==6100 and first==TOUR_OVERLAY and modes==[0,15,50]):
                raise ValueError("unexpected dispatch clock window")
            env["ORDERED_CLOCK_FIRST"]=str(first)
    if local:
        if not stream or modes[0]!=0 or len(modes)<2:
            raise ValueError("local comparisons require a stream and mode 0 first")
        env["ORDERED_LOCAL_CONTROL"]="1"
    reference=None
    clock_base={}
    verified={}
    for mode in modes:
        p=subprocess.run([binary,str(mode),*([stream] if stream else [])],env=env,stderr=subprocess.PIPE,
                         cwd=binary.parent if clock else None,
                         text=True,errors="replace")
        print("\n".join(s for s in p.stderr.splitlines() if not s.startswith(("[host-control]","[batch-map]","[bridge]"))),flush=True)
        p.check_returncode()
        if "llvmpipe" not in p.stderr.lower(): raise ValueError("expected Mesa software Vulkan")
        coverage=ordered_receipt(p.stderr,mode,suite=None if stream else LATEST_SUITE)
        if stream:
            if receipt(p.stderr,"verify")!=expected:
                raise ValueError("different GS coverage")
            if local:
                blocks=re.findall(r"^\[host-control\] (\S+) (\d+) (\d+) (\d+) (\d+) (\d+) ([0-9a-f]{64})$",p.stderr,re.M)
                if (len(blocks)!=expected["pictures"]+1 or blocks[-1][0]!="/gs-end.bin" or
                        int(blocks[-1][2])!=expected["commands"] or
                        any(v[0]!="VRAM" or int(v[1])!=f or int(v[3])!=4194304
                            for f,v in enumerate(blocks[:-1],expected["from"]))):
                    raise ValueError("incomplete Linux comparison")
                if reference is None: reference=blocks
                changes=[b for a,b in zip(reference,blocks,strict=True) if a!=b]
                print("Mesa vs Mesa 0",mode,"changed",len(changes),"vs Android: mismatched VRAM pictures",
                      sum(int(b[4])>0 for b in blocks[:-1]),"first",blocks[0],"end",blocks[-1],
                      "series",hashlib.sha256(json.dumps(blocks).encode()).hexdigest(),flush=True)
                if changes: raise ValueError(f"Different Linux results: {changes[0]}")
            if inspect: inspect(mode,p.stderr,coverage)
            verified[mode]=coverage
            if clock:
                import ordered_clock_audit as audit
                journal=binary.parent/"ordered-clock.bin"
                r=audit.verify(journal.read_bytes(),p.stderr,coverage,first,mode,period=1)
                prior=any(arm in modes and base==mode for arm,base in audit.INCREMENTS.items())
                if mode in audit.MATCHED_CONTROL and not (prior and audit.MATCHED_CONTROL[mode] not in modes):
                    base=clock_base[audit.MATCHED_CONTROL[mode]]
                    for a,b in ((base,r),(r,base)):
                        key=("feedback_workload" if mode in audit.PROMOTION_CONTROL else
                             "upload_workload" if mode in audit.UPLOAD_MODES else
                             "palette_workload" if mode in audit.CLUT_CONTROL else "workload")
                        print("Dispatch join",a["mode"],b["mode"],a[key],
                              {k:v["commands"] for k,v in audit.matched(a,b).items()},flush=True)
                elif mode in audit.INDEXED or mode in audit.PALETTE and not any(audit.MATCHED_CONTROL.get(i)==34 for i in modes):
                    family="palette" if mode in audit.PALETTE else "indexed"
                    base=clock_base.setdefault(family,r)
                    if family=="palette" and base["mode"]!=26:
                        raise ValueError("clock mode 26 before palette increments")
                    if base is not r:
                        matched=audit.matched(base,r)
                        print("Clock join",base["mode"],mode,r["palette_workload" if family=="palette" else "workload"],
                              {k:v["commands"] for k,v in matched.items()},flush=True)
                clock_base[mode]=r
                journal.replace(clock_file(binary,stream,mode,first,expected["first"]))
        elif "[micro] cases=43 comparisons=4 words=1048576 invalid=0" not in p.stderr or "lod" not in coverage:
            raise ValueError("incomplete microcase")
        elif inspect:
            inspect(mode,p.stderr,coverage)
    palette_coverage(verified)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wgpu",type=Path)
    parser.add_argument("--modes",type=int,choices=range(max(MATCHED_CONTROL)+1),nargs="+",default=[0,4,15,26,28,29,30,31,32,33,34,35])
    parser.add_argument("--clock",action="store_true",help="Save intact eight-field command clocks in the private stage")
    parser.add_argument("--clock-first",type=int,help="Select the eight-field interval inside the turn capture")
    parser.add_argument("--stream",type=Path)
    parser.add_argument("--local-control",action="store_true",help="Compare Mesa variants to Mesa 0; report Android differences separately")
    args=parser.parse_args()
    test(build(Path("engine").resolve(),args.wgpu.resolve(),Path("ordered-host").resolve(),
               name="ordered" if args.stream else "micro"),args.modes,args.stream,args.local_control,
         clock=args.clock,clock_first=args.clock_first)
