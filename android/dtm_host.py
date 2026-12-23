"""Reproduce the DTM producer and inspect its batch choices without drawing or timing."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from check_ordered_map import MAP,feedback_join,parse
from dtm_turn import ROOT,SAMPLE,STEERING
from gs_series import ordered_receipt,palette_coverage
from pilot_gs import DTM_ROUTE,DTM_STATE
from pilot_manifest import file_hash
import pilot_ordered
from profile_frontend import once
from rig_report import records


SRC=Path(__file__).resolve().parent
BUILD=Path("ordered-host").resolve()
ENGINE=Path("engine").resolve()
BASE=ENGINE/"runtime/src"
EE=BUILD/"dtm-ee/libps2game.a"
VU=BUILD/"dtm-vu/mobile.a"
LIVE=ROOT/"run-20261221-101242"
RAW=("host.log","raster.log","rig-polls.txt","rig-fields.txt","spu2.txt")


def host_map():
    # The EE and DMA threads write diagnostics to stderr during rendering.
    # Keep multi-part material records on the render thread's own stream.
    body=once(MAP,"ordered_strip::marker()","rig_render_field").replace("stderr","stdout")
    anchor="        const auto* tiles=g_arena.data()+tile_offset;"
    return once(body,anchor,r"""        if(prims>=1024){
            U prefix=0,ct32=0,base=0;
            for(U j=0;j<prims;++j){
                const auto* p=b.prims.data()+j*kPrimWords;
                const auto* s=b.setups.data()+p[0]*kSetupWords;
                const U mip=mip_offset==~0u?0:b.mips[p[0]*kMipWords];
                if(p[1]==1 && !s[14] && ordered_strip::feedback_source(s,mip,kCachedWords+kDecodedWords)){
                    ++ct32;
                    if(prefix==j) ++prefix;
                }else if(!(p[1]&255) && ordered_strip::accepts_level_zero(s,mip,true)) ++base;
            }
            std::fprintf(stdout,"[large] %u %llu %zu %u %u %u %u %u\n",rig_render_field,
                (unsigned long long)g_serial,g_commands.size()-1,prims,prefix,ct32,base,snapshot);
        }
"""+anchor)


def build(name="dtm-host",*,render=False,diagnostic=None,osc=False,tile_worker=False,grid=False,clio=False,
          timer=False,geometry=False,clio_stop=False,frontend=None):
    if grid and (render or diagnostic or osc!=clio): raise ValueError("use a dedicated cold grid build")
    if clio and not osc: raise ValueError("Clio Cup requires the corrected TOCA 3 producer")
    if timer and (render or grid or diagnostic or clio): raise ValueError("use a standalone timer probe")
    if geometry and (render or grid or diagnostic or clio or timer or tile_worker):
        raise ValueError("use a separate VU worker differential")
    if frontend and not geometry: raise ValueError("frontend probes require the packet and PCM differential")
    if clio_stop and (not clio or grid or render or diagnostic or tile_worker):
        raise ValueError("use the dedicated Clio retirement diagnostic")
    wgpu,=[Path(s.split("=",1)[1]) for s in (BUILD/"CMakeCache.txt").read_text().splitlines()
           if s.startswith("PS2_WGPU_DIR:PATH=")]
    out=BUILD/name
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work=Path(tmp)
        pilot_ordered.generate(BASE,work,"toca3" if osc else "toca2")
        # A skipped GPU cannot supply any guest readback. Fail on the first request.
        path=work/"gs.cpp"
        anchor="void read_image(std::uint8_t *data, std::uint32_t qwords) {"
        if not grid: path.write_text(once(path.read_text(),anchor,anchor+'\n    std::abort();'))
        if geometry:
            anchor="        gs_probe::packet(h,payload);"
            path.write_text("extern void geometry_packet(unsigned,unsigned,unsigned,unsigned,const void*);\n"+
                            once(path.read_text(),anchor,anchor+"""
        geometry_packet(h.type,h.bytes,h.arg0,h.arg1,payload);"""))
        if render:
            path.write_text(path.read_text()+'\n#include "dtm_picture.hpp"\n')
        # Both runtime/src and runtime/src/iop provide a different hw.hpp.
        path=work/"sio2.cpp"
        path.write_text(once(path.read_text(),'#include "hw.hpp"','#include "iop/hw.hpp"'))
        path=work/"gpu.cpp"
        anchor="    g_shape_params.push_back(param);"
        if clio_stop:
            # Keep all texture writes. These late HUD pictures are for identifying
            # the reason for the stop, never for comparing graphics or speed.
            path.write_text(once(path.read_text(),"\n        if (skip & (1u << c.pipeline)) continue;",
                                 "\n        if (rig_render_field<36280 && c.pipeline!=kUpload && (skip & (1u << c.pipeline))) continue;"))
        elif diagnostic:
            diagnostic(work)
        elif not render and not grid and not timer and not geometry:
            path.write_text("#include <map>\n"+once(path.read_text(),anchor,host_map()+anchor))
        app=(work/"game.cpp").read_text()
        boot=app[app.index("    auto size=lseek("):app.index("    AAudioStreamBuilder* builder=")]
        main=once((SRC/"dtm_host.cpp").read_text(),"    // HOST_BOOT",boot)
        if tile_worker:
            main=once(main,'setenv("PS2_TILE_THREAD","0",1);','setenv("PS2_TILE_THREAD","1",1);')
        config=('#define DISC_ID "SLUS_211.82"\n#define PAL_DISC 0\n' if osc else
                '#define DISC_ID "SLES_526.38"\n#define PAL_DISC 1\n')
        (work/"main.cpp").write_text(config+'#define PILOT_EXTRA_VU\n#define __android_log_print(...) ((void)0)\n'
                                      'static constexpr bool probeEnv=true;\n'+main)
        (work/"host_rig.hpp").write_text((SRC/"pilot_rig.hpp").read_text().split('extern "C" JNIEXPORT')[0])
        extra=frontend(work) if frontend else []
        includes=[SRC,BASE,BASE/"iop",BASE/"gs",BASE/"gs/gpu",ENGINE/"recomp",ENGINE/"runtime/include",
                  wgpu/"include",BUILD]
        subprocess.run(["clang++-18","-std=gnu++20","-O2","-mavx2","-ffp-contract=off","-DNDEBUG","-DPS2_GPU",
                         *(["-DDTM_RENDER"] if render else []),*(["-DTOCA3"] if osc else []),
                         *(["-DDTM_GRID"] if grid else []),
                         *(["-DTOCA_CLIO"] if clio else []),
                         *(["-DTOCA_TIMER"] if timer else []),
                         *(["-DTOCA_GEOMETRY"] if geometry else []),
                         *(["-DCLIO_STOP"] if clio_stop else []),
                         *["-I"+str(d) for d in includes],
                         *[work/(unit+".cpp") for unit in ("gs","gpu","gif","sio2","main")],*extra,
                         BUILD/"osc-ee/libps2game.a" if osc else EE,BUILD/"osc-vu/mobile.a" if osc else VU,
                         BUILD/"libps2runtime.a",wgpu/"lib/libwgpu_native.a",
                        "-ldl","-lpthread","-lm","-lcrypto","-o",work/"host"],check=True)
        (work/"host").replace(out)
    return out


def producer(work,mode):
    log=(work/"host.log").read_text(errors="replace")
    if "llvmpipe" not in log or "[host-stop] frame limit reached" not in log:
        raise ValueError("incomplete host census")
    meta,reference,_,_=records(STEERING)
    live,clean,_,_=records(LIVE)
    if meta["route_id"]!=DTM_ROUTE or live["route_id"]!=DTM_ROUTE:
        raise ValueError("wrong steering control")
    def fields(p):
        return [s.split() for s in p.read_text().splitlines()]
    def wire(p):
        return [(f,data) for f,t,data in fields(p/"rig-polls.txt")]
    rows=fields(work/"rig-fields.txt")
    if [int(s[0]) for s in rows]!=list(range(8001,9701)): raise ValueError("missing field")
    for row in rows:
        f=int(row[0])
        if int(row[4])!=reference[f][4] or list(map(float,row[6:10]))!=reference[f][6:10]:
            raise ValueError(f"{f}: guest mismatch {row} vs {reference[f]}")
        if mode==26 and int(row[5])!=clean[f][5]:
            raise ValueError(f"{f}: MOBILE32 count mismatch {row[5]} vs {clean[f][5]}")
    if wire(work)!=wire(STEERING) or file_hash(work/"rig-gif.bin")!=SAMPLE:
        raise ValueError("different SIO2 or late GIF traffic")
    audio=[list(map(int,s)) for s in fields(work/"spu2.txt")]
    if ([s[0] for s in audio]!=list(reference) or any(b[1]-a[1]!=960 or not 0<=b[2]-a[2]<=30
            for a,b in zip([[8000,0,0]]+audio,audio)) or audio[-1][2]<=audio[-1001][2]):
        raise ValueError("unexpected SPU2 batches")
    coverage=ordered_receipt(log,mode)
    return coverage,rows,audio,wire(work),live


def audit(work,mode,*,full=False):
    coverage,rows,audio,wire,live=producer(work,mode)
    for key,value in live["ordered"].items():
        if key=="device" or mode!=26 and key=="batches": continue
        if key=="counters": value=dict(value,mode=mode)
        if coverage[key]!=value: raise ValueError(f"{key}: {coverage[key]} vs {value}")
    raster=(work/"raster.log").read_text()
    mapped=parse(raster,coverage)
    mobile=Counter()
    large={}
    for line in raster.splitlines():
        if not line.startswith("[large] "): continue
        f,s,i,n,prefix,count,base,snapshot=map(int,line.split()[1:])
        if (f,s,i) in large or not 0<=prefix<=count<=n-base<=n or n<1024:
            raise ValueError("invalid large batch")
        large[f,s,i]=dict(prims=n,prefix=prefix,ct32=count,base=base,snapshot=snapshot)
    considered=Counter()
    for b in mapped["batches"]:
        f=b["field"]
        mobile[f]+=b["path"]!="fallback"
        if b["fb"]==0 and b["z"] in (48,49): considered.update(batches=1,prims=b["prims"])
        if b["prims"]>=1024:
            info=large.pop((f,b["serial"],b["index"]))
            if info["prims"]!=b["prims"]: raise ValueError("changed large batch")
            b["layout"]=info
    if large or any(considered[k]!=coverage["batches"][k] for k in ("batches","prims")):
        raise ValueError("incomplete CT32 census")
    cumulative=0
    for row in rows:
        # The checkpoint's first draw precedes the first observed vblank.
        f=int(row[0])
        cumulative+=mobile.pop(0 if f==8001 else f-1)
        if cumulative!=int(row[5]): raise ValueError(f"{f}: raster journal and present disagree")
    if mobile: raise ValueError("raster records outside the drive")
    window=[b for b in mapped["batches"] if 9346<=b["field"]<9450]
    if {b["field"] for b in window}!=set(range(9346,9450)): raise ValueError("missing turn raster")
    panels=[]
    # Each kPresent closes the work after the previous kVblank marker.
    for first,last in ((9350,9366),(9366,9413),(9413,9450)):
        by_path={}
        for b in window:
            if first<=b["field"]<last:
                c=by_path.setdefault(b["path"],Counter())
                c.update({k:b[k] for k in ("batches","prims","decoded","tiles","entries","boxes")})
        panel={k:{m:round(v/(last-first),3) for m,v in metrics.items()} for k,metrics in by_path.items()}
        print(first,last,panel)
        panels.append(dict(first=first,last=last,mean=panel))
    return dict(coverage=coverage,route=DTM_ROUTE,fields=len(rows),sio2=len(wire),sample=SAMPLE,
                spu2_frames=audio[-1][1]-audio[-1001][1],active_batches=audio[-1][2]-audio[-1001][2],
                groups=mapped["groups"],panels=panels,batches=mapped["batches"] if full else window)


def checked(mode,name="dtm-host"):
    work=BUILD/f"{name}-{mode}"
    result=audit(work,mode,full=True)
    saved=json.loads((work/"turn.json").read_text())
    hashes=saved.pop("hashes")
    if (hashes!={p.name:file_hash(p) for p in (BUILD/name,EE,VU,*(work/k for k in RAW))} or
            saved!=dict(result,batches=[b for b in result["batches"] if 9346<=b["field"]<9450])):
        raise ValueError("changed host census or executable")
    return result


def pair():
    a,b=checked(26),checked(43)
    palette_coverage({26:a["coverage"],43:b["coverage"]})
    if (BUILD/"dtm-host-26/spu2.txt").read_bytes()!=(BUILD/"dtm-host-43/spu2.txt").read_bytes():
        raise ValueError("changed SPU2 production")
    result=feedback_join(a,b,b["coverage"])
    result["rasters"]=len(b["batches"])
    result["turn"]=[]
    for first,last in ((9346,9366),(9366,9413),(9413,9450)):
        rows=[r for r in b["batches"] if first<=r["field"]<last and r["prims"]>=7000]
        if [r["field"] for r in rows]!=list(range(first,last)):
            raise ValueError("ambiguous large turn batch")
        result["turn"].append(dict(first=first,last=last,paths=Counter(r["path"] for r in rows),
                                   **{k:[min(v),max(v)] for k in rows[0]["layout"]
                                      if (v:=[r["layout"][k] for r in rows])}))
    print(result["rasters"],result["promotions"],result["turn"])
    (BUILD/"dtm-host-pair.json").write_text(json.dumps(result,indent=2)+"\n")


def execute(binary,mode,iso,checkpoint,tape,*,render=False,seed=None,sample=None):
    target=BUILD/f"{binary.name}-{mode}"
    target.mkdir(exist_ok=True)
    env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
             XDG_RUNTIME_DIR=str(BUILD),MESA_SHADER_CACHE_DIR=str(BUILD),LP_NUM_THREADS="6")
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        work=Path(tmp)
        (work/checkpoint.name).symlink_to(checkpoint)
        shutil.copyfile(tape,work/tape.name)
        if seed: shutil.copyfile(seed,work/"probe.ps2")
        journal="pictures.txt" if render else "raster.log"
        with (work/"host.log").open("w") as log,(work/journal).open("w") as raster:
            subprocess.run([binary,iso,str(mode)],env=env,cwd=work,stderr=log,stdout=raster,check=True)
        if sample:
            if file_hash(work/"rig-gif.bin")!=file_hash(sample):
                raise ValueError("unmatched GIF traffic")
            # Keep the existing private tape only after hashing both independent recordings.
            (work/"rig-gif.bin").unlink()
            (work/"rig-gif.bin").symlink_to(sample.resolve())
        for name in (*RAW,"rig-gif.bin"):
            if name=="raster.log": name=journal
            (work/name).replace(target/name)
    return target


def drive(binary,mode,*,render=False):
    seed=ROOT.parent/"qa/scale-race/blank-profile.ps2"
    checkpoint=ROOT/"run-20261221-020726/rig-dtm-8000.state"
    tape=STEERING/"rig-input.txt"
    route=records(STEERING)[0]["route"]
    sample=STEERING/"rig-gif.bin"
    if (file_hash(checkpoint)!=DTM_STATE or file_hash(tape)!=route[tape.name] or
            file_hash(seed)!=route["rig-seed.ps2"] or file_hash(sample)!=SAMPLE):
        raise ValueError("wrong checkpoint, tape, card or GIF sample")
    iso,=(SRC.parents[1]/"Disc-Images/toca-race-driver-2").glob("*.iso")
    return execute(binary,mode,iso,checkpoint,tape,render=render,seed=seed,sample=sample)


def run(binary,mode):
    target=drive(binary,mode)
    result=audit(target,mode)
    result["hashes"]={p.name:file_hash(p) for p in (binary,EE,VU,*(target/name for name in RAW))}
    (target/"turn.json").write_text(json.dumps(result,separators=(",",":"))+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reuse",action="store_true")
    parser.add_argument("--audit-pair",action="store_true")
    parser.add_argument("--mode",type=int,choices=(26,43),default=26)
    args=parser.parse_args()
    if args.audit_pair: pair()
    else: run(BUILD/"dtm-host" if args.reuse else build(),args.mode)
