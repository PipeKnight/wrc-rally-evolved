"""Replay real SS1 packets with original and compact consumers on the same Linux Vulkan driver."""
import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

from check_ordered_host import runtime,link,local_oracle
from gs_audit import maps,messages
from gs_series import receipt
from pilot_manifest import file_hash
from profile_frontend import once
import wrc_lineage
import wrc_matrix
import wrc_pass
import wrc_pass_run
import wrc_wire_run
import wrc_upload


SRC=Path(__file__).resolve().parent
MAIN=r"""
#include "gs_events.hpp"
#include "wrc_matrix.hpp"
#include "wrc_pass.hpp"
#include "wrc_wire.hpp"
long long rig_surface_ns=0;
unsigned rig_mobile_batches=0;
int main(int argc,char** argv){
    if(argc!=4) return 2;
    wrc_matrix::mode=3;
    wrc_wire::mode=std::atoi(argv[1]);
    wrc_pass::mode=std::atoi(argv[2]);
    return gs_probe::replay(argv[3],true,0) && wrc_matrix::report(false) &&
           wrc_pass::report() && wrc_wire::report() ? 0 : 1;
}
"""


def build(wgpu,folder,*,upload=False):
    engine=Path("engine-wrc").resolve()
    runtime(engine,wgpu,folder,"wrc-consumer-host")
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        work=Path(temp)
        (work/"vu").mkdir()
        subprocess.run(["./vurecomp-engine-wrc",SRC.parent/"local/android/recorded-vu1",work/"vu"],check=True)
        tools=Path("android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin").resolve()
        old=os.environ["PATH"]
        try:
            os.environ["PATH"]=str(tools)+":"+old
            wrc_matrix.generate(engine/"runtime/src",work,"wrc-upload" if upload else "wrc-wire")
        finally:
            os.environ["PATH"]=old
        # Exercise the actual staged switch case, including the fallback,
        # without requiring an emulation thread or doing a second scan.
        gs=(work/"gs.cpp").read_text()
        start=gs.index("        case queue::kGif: {")
        end=gs.index("\n        }",start)+len("\n        }")
        case=gs[start:end]
        if case.count("gif::render_wire(view)")!=1 or not case.endswith("break;\n        }"):
            raise ValueError("review the staged PATH1 consumer")
        hook=once((SRC/"check_wrc_consumer.hpp").read_text(),"@wire_case@",case)
        gif=work/"gif.cpp"
        gif.write_text(gif.read_text()+"""
namespace ps2::gif {
void host_tags(ps2::state::Stream& stream){stream.pod(g_last_tag);}
}
""")
        file=work/"gs_stream.hpp"
        stream="namespace ps2::gif {void host_tags(ps2::state::Stream&);}\n"+local_oracle(file.read_text())
        anchor="bool replay(const std::string& path,bool validate,int stop){"
        stream=once(stream,anchor,hook+"\n"+anchor)
        stream=once(stream,"        Placement placement;","        open_wire();\n        Placement placement;")
        stream=once(stream,"                gif::render(h.arg0,p,h.arg1);","                inspect_wire(h,p);")
        file.write_text(once(stream,"        placement.finish();","        placement.finish();\n        close_wire();"))
        main=MAIN
        if upload:
            main='#include "wrc_upload.hpp"\n'+once(main,"    wrc_matrix::mode=3;",'''    wrc_matrix::mode=3;
    wrc_upload::fixed=std::atoi(std::getenv("SS1_UPLOAD"));''')
            main=once(main,"wrc_wire::report()","wrc_wire::report() && wrc_upload::report()")
        (work/"main.cpp").write_text(main)
        return link(engine,wgpu,folder,work,"upload" if upload else "consumer")


def recipe(path,ref,first,out):
    """Agree on every PATH1 payload before joining VU object bytes by ordinal."""
    meta=json.loads((path/"run.json").read_text())
    with ExitStack() as stack:
        gif=maps(stack,path/"wrc-path1.bin")
        raw=maps(stack,path/"wrc-lineage.bin")
        stats,t=wrc_lineage.decode(raw,(path/"runtime-waits.txt").read_text(),gif,unseen=first==14800)
        if any(file_hash(path/k)!=v for k,v in meta["wrc_trace"].items()):
            raise ValueError("changed SS1 trace")
        def rows():
            at=0
            for k,r in zip(t["kicks"],t["received"],strict=True):
                call=t["programs"].get(k[1])
                n=0
                src=b""
                if call[4]==wrc_lineage.LEAF:
                    end=at+16+32*call[11]
                    parent=t["programs"].get(call[1])
                    if parent[3:5]==(0x1810,0x5C820F12789286BC):
                        n=call[11]
                        if call[0]!=r[0] or call[12]!=2*n+1 or k[5]!=5+3*n or call[3]!=0xe90:
                            raise ValueError("unexpected deferred SS1 mesh")
                        src=t["leaf_bytes"][at:end]
                    at=end
                if first<=r[0]<first+8: yield r,n,src
            if at!=len(t["leaf_bytes"]): raise ValueError("unused SS1 inputs")
        stream=maps(stack,ref/"gs-packets.bin")
        packets=((f,q,p) for f,k,x,q,p in messages(stream) if k==1 and x==1 and first<=f<first+8)
        count=selected=0
        with out.open("wb") as file:
            for (r,n,src),(f,q,p) in zip(rows(),packets,strict=True):
                if (f,q)!=r[:2] or gif[r[2]:r[2]+16*q]!=p: raise ValueError("different PATH1 order or data")
                file.write(struct.pack("<3I",f,q,n))
                file.write(src)
                count+=1
                selected+=bool(n)
        if not 0<selected<=count<=stats["kicks"]: raise ValueError("empty PATH1 selection")
        return count,selected


def compare(binary,path,ref,expected,*,upload=False):
    _,summary,_=wrc_pass_run.reference(ref)
    first=wrc_pass_run.WINDOW[summary["first"]]
    env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
             XDG_RUNTIME_DIR=str(binary.parent),MESA_SHADER_CACHE_DIR=str(binary.parent),
             LP_NUM_THREADS="6",ORDERED_LOCAL_CONTROL="1")
    result=dict(trace=path.name,reference=ref.name,first=first,trials=[])
    with tempfile.TemporaryDirectory(dir=binary.parent) as temp:
        work=Path(temp)
        count,selected=recipe(path,ref,first,work/"plan.bin")
        if count!=expected["render_calls"] or selected!=expected["requested"]:
            raise ValueError("unmatched SS1 provenance")
        print(ref.name,first,count,selected,flush=True)
        arms=((0,0,0),(0,0,1),(2,4,1)) if upload else ((0,0,0),(2,0,0),(3,0,0),(2,4,0))
        for wire,scene,policy in arms:
            env["SS1_UPLOAD"]=str(policy)
            p=subprocess.run([binary,str(wire),str(scene),ref],cwd=work,env=env,stderr=subprocess.PIPE,
                             text=True,errors="replace")
            log=p.stderr
            if p.returncode: print(log[-2000:],flush=True)
            p.check_returncode()
            if ("llvmpipe" not in log.lower() or receipt(log,"verify")!=summary or
                    log.splitlines().count(f"[host-wire] first={first} paths={count}")!=1):
                raise ValueError("incomplete Linux Vulkan verification")
            trial=dict(matrix=wrc_matrix.counters(log,3),scene=wrc_pass.counters(log,scene))
            line,=[v for v in log.splitlines() if v.startswith("[ss1-wire] ")]
            d={k:int(v) for k,v in (s.split("=") for s in line.split()[1:])}
            line,=[v for v in log.splitlines() if v.startswith("[ss1-direct] ")]
            consumer={k:int(v) for k,v in (s.split("=") for s in line.split()[1:])}
            candidates=expected["candidates"] if wire else 0
            injected=candidates//5 if wire==3 else 0
            if (d["mode"]!=wire or d["invalid"] or d["full"] or d["incompatible"] or
                    d["issued"]!=d["delivered"] or d["delivered"]!=(selected if wire else 0) or
                    d["candidates"]!=candidates or d["injected"]!=injected or d["posted"]!=candidates-injected or
                    d["original"]!=(expected["original"] if wire else 0) or
                    wire==2 and (d["wire"]!=expected["wire"] or d["wire"]!=d["received"]) or
                    d["checked"]!=(candidates if wire==3 else 0) or consumer["direct"]!=d["posted"] or
                    consumer["expanded"] or consumer["oracle"]):
                raise ValueError("different compact selection or duplicate delivery")
            trial.update(wire=d,consumer=consumer)
            if upload:
                journal=wrc_upload.counters(log,policy,summary["from"],summary["end"])
                trial.update(policy=policy,journal=journal)
                print("upload",policy,"first",first,{k:sum(journal[f][k] for f in range(first,first+8))
                      for k in ("requests","hits","blocked","disjoint","submits")},flush=True)
            states=(work/"states.bin").read_bytes()
            if len(states)!=count*32: raise ValueError("missing per-packet states")
            blocks=re.findall(r"^\[host-control\] (\S+) (\d+) (\d+) (\d+) (\d+) (\d+) ([0-9a-f]{64})$",log,re.M)
            if (len(blocks)!=summary["pictures"]+1 or blocks[-1][0]!="/gs-end.bin" or
                    int(blocks[-1][2])!=summary["commands"] or
                    any(v[0]!="VRAM" or int(v[1])!=f or int(v[3])!=4194304
                        for f,v in enumerate(blocks[:-1],summary["from"]))):
                raise ValueError("incomplete SS1 graphics controls")
            if not result["trials"]:
                reference,baseline=states,blocks
                result.update(paths=count,states=hashlib.sha256(states).hexdigest(),
                              graphics=hashlib.sha256(json.dumps(blocks).encode()).hexdigest(),
                              android_picture_deltas=sum(int(v[4])>0 for v in blocks[:-1]),end_delta=int(blocks[-1][4]))
            else:
                if upload:
                    prior=result["trials"][-1]
                    if prior["policy"]==policy:
                        wrc_pass_run.coverage(trial,prior)
                        if journal!=prior["journal"]: raise ValueError("different upload execution")
                    elif (any(prior["matrix"][k]!=trial["matrix"][k] for k in
                              ("runs","vertices","adc","shapes","rejected","prims")) or
                          any(v[k]!=prior["journal"][f][k] for f,v in journal.items() for k in ("requests","bytes"))):
                        raise ValueError("different SS1 inputs or geometry")
                else:
                    wrc_pass_run.coverage(trial,result["trials"][0])
                if states!=reference:
                    at=next(i for i,(a,b) in enumerate(zip(states,reference,strict=True)) if a!=b)
                    raise ValueError(f"first different GS/GIF state after PATH1 ordinal {at//32+1}")
                if blocks!=baseline: raise ValueError("different SS1 VRAM or final snapshot")
            print("consumer",wire,scene,consumer,"pictures",len(blocks)-1,flush=True)
            result["trials"].append(trial)
    print({k:v for k,v in result.items() if k!="trials"},flush=True)
    suffix="-ring.json" if upload else "-consumer-tags.json"
    (binary.parent/(ref.name+suffix)).write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wgpu",type=Path)
    parser.add_argument("trace",type=Path)
    parser.add_argument("captures",nargs="+",type=Path)
    parser.add_argument("--upload",action="store_true",help="compare stock and overlap-only eviction before combining with D")
    args=parser.parse_args()
    trace=args.trace.resolve()
    refs=[r.resolve() for r in args.captures]
    sizes=wrc_wire_run.expected(trace,refs)
    binary=build(args.wgpu.resolve(),Path("wrc-consumer-host").resolve(),upload=args.upload)
    for key,ref in zip(sizes,refs,strict=True):
        compare(binary,trace,ref,sizes[key],upload=args.upload)
