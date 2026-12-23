"""Reproduce the Zero menu hold on the exact desktop cold route, without a swap chain."""
import argparse
from functools import partial
import gzip
import os
from pathlib import Path
import subprocess
import tempfile

from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
from tokyo_audit import cold,desktop,package,selection
from tokyo_desktop import pictures
from tokyo_device import graphics_work,records
import tokyo_pixel as pixel
from tokyo_static import relink
from tokyo_trace import BACKENDS,BASES,PAIRS,check_build,compile_probe


FIELDS=range(18488,18516)
HELD=range(18492,18512)
SKIP="f09c0538ddedd7ac2f1130af7dbc250dd736d30390aee604f134526850c2b904"


def instrument(src):
    # Log the vblank registers even when neither circuit is enabled. Query
    # the runtime's actual key and work function before each extra scanout.
    key="    submit();\n    wt::frame();"
    src=once(src,key,key+r'''
    if(frame_count()>=18488 && frame_count()<18516){
        const auto r=ps2::gs::display_regs();
        std::fprintf(stderr,"[hold-regs] %u",unsigned(frame_count()));
        for(auto v:{r.pmode,r.smode2,r.dispfb[0],r.dispfb[1],r.display[0],r.display[1]})
            std::fprintf(stderr," %llu",(unsigned long long)v);
        std::fprintf(stderr,"\n");
    }''')
    key="    const std::uint32_t param = display_params(src, 0);\n    push_display(src, 0, param);\n    submit();"
    return '#include "../gs.hpp"\n'+once(src,key,r'''    if(frame_count()>=18488 && frame_count()<18516){
        std::uint32_t key[29];
        picture_key(src,key);
        std::fprintf(stderr,"[hold-key] %u %llu %u %u %u",unsigned(frame_count()),
                     (unsigned long long)picture_work(),unsigned(g_live),unsigned(kSkipSamePictures),kMaxSkipped);
        for(auto v:key) std::fprintf(stderr," %u",v);
        std::fprintf(stderr,"\n");
    }
'''+key)


def config(pc,base,dest,work,runner):
    plan=pixel.plan(pc,base,dest,work,None,20000)
    del plan["env"]["PS2_BATCH_LOG"]
    plan["env"]["PS2_GPU_PROFILE"]="18486,18518,work.txt"
    plan["runner"]=file_hash(runner)
    cmd=plan["command"]
    cmd[0]=str(runner)
    i=cmd.index("--press")
    cmd[i:i]=[v for f in FIELDS for v in ("--frame-at",str(f))]
    return plan


def capture(pc,base,dest,runner):
    dest.mkdir()
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        work=Path(tmp)
        for name in ("frames","vu0","vu1"): (work/name).mkdir()
        plan=config(pc,base,dest,work,runner)
        save_audit(dest/"plan.json",plan)
        env={k:v for k,v in os.environ.items() if not k.startswith("PS2_")}
        with (dest/"run.log").open("xb") as log:
            proc=subprocess.run(plan["command"],cwd=work,env=dict(env,**plan["env"]),
                                stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,timeout=900)
        proc.check_returncode()
        if any(work.glob("vu?/*.bin")): raise ValueError("new VU program")
        pixel.store(dest/"work.txt.gz",(work/"work.txt").read_bytes())
        shots=pictures(work)
        save_audit(dest/"pictures.json",shots)
        for digest,f in {v:f for f,v in shots.items() if f in FIELDS}.items():
            pixel.store(dest/(digest+".ppm.gz"),(work/f"frames/frame_{f:05}.ppm").read_bytes())


def desktop_hold(pc,base,dest,runner,ref):
    saved=pixel.read(dest/"plan.json")
    work=Path(saved["command"][saved["command"].index("--game-dir")+1])
    log=(dest/"run.log").read_text(errors="replace")
    shots={int(k):v for k,v in pixel.read(dest/"pictures.json").items()}
    if (work.parent!=dest or saved!=config(pc,base,dest,work,runner) or
            pixel.check_log(log,None,dest,20000)!=ref["cycles"] or
            {f:v for f,v in shots.items() if f not in FIELDS}!=ref["shots"]):
        raise ValueError("different Zero probe, route or endpoint")
    for digest in {v for f,v in shots.items() if f in FIELDS}:
        data=gzip.decompress((dest/(digest+".ppm.gz")).read_bytes())
        if pixel.digest(data)!=digest: raise ValueError("changed native readback")
    def rows(tag):
        raw=[list(map(int,s.split()[1:])) for s in log.splitlines() if s.startswith(tag+" ")]
        if [r[0] for r in raw]!=sorted({r[0] for r in raw}): raise ValueError("repeated or reordered field")
        return {r[0]:r[1:] for r in raw}
    registers=rows("[hold-regs]")
    keys=rows("[hold-key]")
    if list(registers)!=list(FIELDS) or list(keys)!=list(FIELDS) or not set(FIELDS)<=shots.keys():
        raise ValueError("incomplete Zero hold")
    return registers,keys,shots


def predict(registers,keys,shots,work):
    """Reconstruct the unchanged-picture branch without looking at the phone log."""
    groups={f:[] for f in range(FIELDS.start-2,FIELDS.stop+2)}
    for line in work:
        f,i,label,ns,x,y,*extra=line.split()
        group=groups[int(f)]
        if int(i)!=len(group) or min(map(int,(ns,x,y)))<=0 or len(extra)!=(8 if label=="raster" else 0):
            raise ValueError("incomplete or malformed Zero dispatch")
        group.append(label)
    if not all(groups.values()): raise ValueError("missing Zero work profile")
    prior=None
    skipped=[]
    consecutive=0
    for f in FIELDS:
        pmode,smode,d1,d2,out1,out2=registers[f]
        total,live,enabled,maximum,*key=keys[f]
        ops=groups[f]
        if ((pmode,smode,d1,out1,out2)!=(0x66,3,0,0,0x1bf9ff018642a0) or d2 not in (0x1400,0x1446) or
                (live,enabled,maximum)!=(0,1,30) or len(key)!=29 or key[:9]!=[(d2&511)*32,10,0,0,0,640,448,1,0] or
                ops[-1]!="display" or ops.count("display")!=1 or
                prior and total-prior[0]!=len(ops)-1):
            raise ValueError("different Zero display source, key or work counter")
        if prior==(total,key) and consecutive<maximum:
            consecutive+=1
            skipped.append(f)
            if shots[f]!=shots[f-1]: raise ValueError("unchanged key hid a different picture")
        else:
            consecutive=0
            prior=(total,key)
    if skipped!=list(HELD) or len({shots[f] for f in FIELDS})!=len(FIELDS)-len(HELD):
        raise ValueError("different menu hold or resumption")
    return skipped


def audit(core,stage,stamp,plan,pc,repeat,ref,base,dest,runner,trial):
    from ordered_live import check_operating_range
    from ordered_series import settings
    for src in (core.runner.parents[2]/"runtime/src/gs/gpu/gpu.cpp",stage/"engine/runtime/src/gs/gpu/gpu.cpp"):
        text=src.read_text()
        i=text.index("constexpr unsigned kMaxSkipped")
        if pixel.digest(text[i:text.index("    log.skipped(false);",i)].encode())!=SKIP:
            raise ValueError("changed skip logic")
    regs,keys,shots=desktop_hold(pc,base,dest,runner,ref)
    with gzip.open(dest/"work.txt.gz","rt") as work: skipped=predict(regs,keys,shots,work)
    expected=graphics_work((dest/"run.log").read_text(),len(shots))
    if any(graphics_work((p/"run.log").read_text(),len(ref["shots"]))!=expected for p in (pc,repeat)):
        raise ValueError("changed probe GS/GIF/VIF workload")
    if trial.parent!=core.output or file_hash(base/"run.json")!="25d60295d6289378e9e7f5c82754057bacc98f6f8ddd9d6b7d484de0ac5834e9":
        raise ValueError("wrong Zero phone source")
    meta,rows,pad,metrics=records(trial)
    route=meta["route"]
    reference=dict(ref,route=plan,desktop=[pc.name,repeat.name])
    cold(core,trial,reference,package(core,stage,stamp))
    check_operating_range(meta)
    settings([meta])
    first=route["start"]-300
    schedule=set(range(100,first,100))|set(range(first,route["limit"]+1))|set(route["shots"])
    attempts=[f for f,r in rows.items() if r[10]]
    if (attempts!=sorted(schedule-set(skipped)) or "acquisition_error" in metrics or
            any(not 0<rows[f][2]<=rows[f][10]<=rows[f][3] for f in attempts) or
            any(not 0<rows[f][2]<=rows[f][3] or rows[f][5]!=rows[f-1][5] for f in skipped) or
            any(rows[f][5]!=rows[f-1][5]+1 for f in FIELDS if f not in skipped) or
            len(pad)-metrics["poll_to_next_buffer_samples"]!=len(skipped) or
            graphics_work((trial/"runtime-waits.txt").read_text(),len(attempts)+len(ref["shots"]))!=expected):
        raise ValueError("phone schedule, FIFO or producer disagrees with desktop hold")
    data=dict(skip_source=SKIP,runner=file_hash(runner),screens=len(shots),controls=len(ref["shots"]),
              held=skipped,ppm=shots[HELD.start-1],last_key=keys[HELD.start-1],resumed_key=keys[HELD.stop],
              pc={n:file_hash(dest/n) for n in ("plan.json","pictures.json","work.txt.gz","run.log")},
              phone={n:file_hash(trial/n) for n in ("run.json","rig-fields.txt","rig-images.txt","rig-polls.txt",
                                                     "runtime-waits.txt","tokyo-audit.json")},
              attempts=len(attempts),polls=len(pad),buffers=metrics["poll_to_next_buffer_samples"])
    path=trial/"menu-hold-v2.json"
    save_audit(path,data)
    print(trial.name,"held",len(skipped),data["ppm"],"attempts",len(attempts),"receipt",file_hash(path))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--build",action="store_true")
    parser.add_argument("--capture",action="store_true")
    parser.add_argument("--trial",type=Path,help="Verify the same gap in a second stock Zero cold boot")
    args=parser.parse_args()
    core,plan,stamp=selection("txrz",args.stage)
    pc,repeat=[core.output/n for n in PAIRS["txrz"]]
    ref=desktop(core,stamp,pc)
    if ref!=desktop(core,stamp,repeat): raise ValueError("different desktop controls")
    folder=core.output/stamp["desktop"]/"hold-v2"
    if args.build:
        folder.mkdir(exist_ok=True)
        if any(folder.iterdir()): raise ValueError("use an empty hold build directory")
        relink(core,folder,5,vu=True,probe=partial(compile_probe,expected=BACKENDS["txrz"],transform=instrument))
    print("verified",check_build(core,folder,expected=BACKENDS["txrz"],transform=instrument),flush=True)
    runner=folder/"ps2run.exe"
    base=core.output/BASES["txrz"]
    dest=base/"desktop-hold-v2"
    if args.capture: capture(pc,base,dest,runner)
    audit(core,args.stage,stamp,plan,pc,repeat,ref,base,dest,runner,args.trial.resolve() if args.trial else base)
