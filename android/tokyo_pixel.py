"""Reproduce Drift 2 arithmetic challenges without changing either scanout oracle."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
from tokyo_audit import HEADER,desktop,package,phone_rgb,selection


ORACLE="pc-20261221-083237"
REPEAT="pc-20261221-083613"
DEVICE="run-20261221-142628"
SOURCE="a65a905e4de00c9397f3714ccb4090bdce237384f9d83a8f8a86f01a4249cd0c"
GPU="[gpu] NVIDIA GeForce RTX 4070 (621.47) on Vulkan"
ARITHMETIC=("android","fma","sprite-xy","stq","both")
ROUNDING=("sprite-round","filter-round","triangle-round","all-round")
WEIGHTS=("edge-split","edge-sum","edge-direct")


def read(path):
    return json.loads(path.read_text())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def shader(source,tag):
    if tag=="android": return source
    if tag=="edge-folded":
        # Reconstruct the complement observed on the desktop, without
        # changing either edge test or the first two interpolation weights.
        for i in (0,1):
            line,=[v for v in source.splitlines() if f"let s{i} = cross2(" in v]
            if not line.endswith(" * inv;"): raise ValueError("unexpected edge normalization")
            raw=line.removesuffix(" * inv;").replace(f"let s{i}",f"let edge{i}")
            source=once(source,line,raw+f";\n            let s{i} = edge{i} * inv;")
        return once(source,"let w2 = 1.0 - w0 - w1;","let w2 = fma(-(edge0 + edge1), inv, 1.0);")
    if tag in WEIGHTS:
        # All three edges passed edge_in(). Expose the rounded magnitudes
        # before forming the complement, or use the third edge itself.
        # Preserve a negative remainder for an edge rounded above one.
        expr={"edge-split":"select(abs(d), -abs(d), d < 0.0) - abs(w1)",
              "edge-sum":"1.0 - abs(abs(w0) + abs(w1))",
              "edge-direct":"c2"}[tag]
        first="let d = 1.0 - abs(w0);\n            " if tag=="edge-split" else ""
        return once(source,"let w2 = 1.0 - w0 - w1;",first+"let w2 = "+expr+";")
    if tag=="fma":
        return once(source,"override EXPLICIT_FMA: bool = false;","const EXPLICIT_FMA: bool = true;")
    if tag in ARITHMETIC:
        if tag in ("sprite-xy","both"):
            for axis in "xy":
                a=f"(u{axis} - {axis}0) / d{axis}"
                source=once(source,a,f"(u{axis} - {axis}0) * (1.0 / d{axis})")
        if tag in ("stq","both"):
            for axis in "st": source=once(source,f"at.{axis} / q;",f"at.{axis} * (1.0 / q);")
        return source
    if tag not in ROUNDING: raise ValueError(tag)
    # Make the product observable before addition. This tests sensitivity
    # to contraction, not whether the phone implements a particular opcode.
    if tag in ("sprite-round","all-round"):
        source=once(source,"    return a + (b - a) * t;\n}\n\nfn lerp4","""    let d = (b-a)*t;
    return a + select(abs(d),-abs(d),d < 0.0);
}

fn lerp4""")
    if tag in ("filter-round","all-round"):
        source=once(source,"    return a + (b - a) * t;\n}\n\nfn bary1","""    let d = (b-a)*t;
    return a + select(abs(d),-abs(d),d < vec4<f32>(0.0));
}

fn bary1""")
    if tag in ("triangle-round","all-round"):
        source=once(source,"    return a * w0 + b * w1 + c * w2;","""    let x = a*w0;
    let y = b*w1;
    let z = c*w2;
    let zero = vec4<f32>(0.0);
    return select(abs(x),-abs(x),x < zero) + select(abs(y),-abs(y),y < zero)
        + select(abs(z),-abs(z),z < zero);""")
    return source


def plan(pc,phone,folder,work,code,limit):
    original=read(pc/"plan.json")
    cmd=[s.replace(str(pc),str(work)) for s in original["command"]]
    cmd[cmd.index("--frames")+1]=str(limit)
    env={k:v.replace(str(pc),str(work)) for k,v in original["env"].items()}
    result=dict(command=cmd,env=env,runner=original["executable"],plan=file_hash(pc/"plan.json"),
                phone=file_hash(phone/"picture-audit.json"))
    if code is None:
        env.update(PS2_GPU_PROFILE="9396,10301,work.txt",PS2_BATCH_LOG="10000")
    else:
        env["PS2_GS_SHADER"]=str(folder/"source.wgsl")
        result["source"]=digest(code)
    return result


def check_log(text,code,folder,limit):
    lines=text.splitlines()
    used=[s for s in lines if s.startswith("[gpu] shader from ")]
    expected=[] if code is None else [f"[gpu] shader from {folder/'source.wgsl'} ({len(code)} bytes)"]
    stop,=re.findall(r"^\[ee\] stopped after (\d+) frames, (\d+) cycles: frame limit reached$",text,re.M)
    if (used!=expected or GPU not in lines or lines.count("[tokyo-vu] interpreted=0")!=1 or
            re.search(r"\[(?:ee-live|vu-live|interp)\]|missing code at|unmapped entry|bad entry",text) or
            int(stop[0])!=limit or limit==10301 and int(stop[1])!=50631539186 or
            limit==20000 and int(stop[1])!=117964890713 or
            limit==30000 and int(stop[1])!=147456071595):
        raise ValueError(f"{folder.name}: inconsistent shader, driver, endpoint or interpreter use")
    return int(stop[1])


def different(a,b):
    if not (a.startswith(HEADER) and b.startswith(HEADER) and len(a)==len(b)==len(HEADER)+640*448*3):
        raise ValueError("unexpected scanout")
    if a==b: return set()
    return {i for i in range(len(HEADER),len(a),3) if a[i:i+3]!=b[i:i+3]}


def pixels(pc,phone,frames):
    prior=read(phone/"picture-audit.json")["pictures"]
    for frame in frames:
        name=f"frames/frame_{frame:05}.ppm"
        png=phone/f"test-{frame}.png"
        ref=(pc/name).read_bytes()
        rgb=HEADER+phone_rgb(png,640,448)
        row=prior[str(frame)]
        before=different(ref,rgb)
        if (row["png"]!=file_hash(png) or row["rgb"]!=digest(rgb[len(HEADER):]) or row["ppm"]!=digest(ref) or
                row["different"]!=len(before)):
            raise ValueError(f"changed comparison at {frame}")
        yield frame,name,ref,rgb,before


def store(path,data):
    with path.open("xb") as out: out.write(gzip.compress(data,mtime=0))
    if gzip.decompress(path.read_bytes())!=data: raise ValueError("failed lossless readback")


def capture(pc,phone,tag,source,limit):
    dest=phone/f"desktop-round-{limit}"/tag
    dest.mkdir(parents=True)
    code=shader(source,tag).encode()
    path=dest/"source.wgsl"
    path.write_bytes(code)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        work=Path(tmp)
        for name in ("vu0","vu1","frames"): (work/name).mkdir()
        config=plan(pc,phone,dest,work,code,limit)
        save_audit(dest/"plan.json",config)
        env={k:v for k,v in os.environ.items() if not k.startswith("PS2_")}
        with (work/"run.log").open("xb") as out:
            p=subprocess.run(config["command"],cwd=work,env=dict(env,**config["env"]),stdout=out,
                             stderr=subprocess.STDOUT,timeout=600)
        log=(work/"run.log").read_bytes()
        store(dest/"run.log.gz",log)
        store(dest/"source.wgsl.gz",code)
        path.unlink()
        p.check_returncode()
        cycles=check_log(log.decode(errors="replace"),code,dest,limit)
        if any(work.glob("vu?/*.bin")): raise ValueError("new VU program")
        shots=[f for f in read(pc/"plan.json")["route"]["shots"] if f<limit]
        changes={}
        for frame,name,ref,rgb,before in pixels(pc,phone,shots):
            trial=(work/name).read_bytes()
            delta=different(ref,trial)
            after=different(rgb,trial)
            # Keep only sparse differences. Reconstruct the exact independent
            # PPM from the pinned PC original when rechecking this result.
            if delta:
                store(dest/f"{frame}.delta.gz",b"".join(i.to_bytes(4,"little")+trial[i:i+3] for i in sorted(delta)))
            changes[frame]=dict(pc=len(delta),phone=len(after),ppm=digest(trial),fixed=len(before-after),
                                added=len(after-before),different_again=len(before&after&delta))
        save_audit(dest/"results.json",changes)
        print(tag,cycles,len(shots),totals(changes),flush=True)


def totals(rows):
    return {k:sum(r.get(k,0) for r in rows.values()) for k in ("pc","phone","fixed","added","different_again")}


def gpu_counts(log,*,displays=(43,21043)):
    rows=[s for s in log.splitlines() if s.startswith(("[gif] path ","[gpu] mipmaps: ")) or
          s.startswith("[gs] ") and "primitives drawn, register writes:" in s]
    dispatch,=re.findall(r"^\[gpu\] \d+ submits, dispatches: (.+)$",log,re.M)
    words=dispatch.split()
    counts={k:int(n) for k,n in zip(words[::2],words[1::2],strict=True)}
    if len(rows)!=5 or counts.pop("display") not in displays: raise ValueError("incomplete GS statistics")
    return dict(rows=rows,dispatches=counts)


def profile(path):
    duration=Counter()
    formats=Counter()
    batches=Counter()
    signatures=Counter()
    fields=set()
    with gzip.open(path,"rt") as lines:
        for s in lines:
            f,i,label,ns,x,y,*extra=s.split()
            f=int(f)
            if not 9400<=f<10300: continue
            fields.add(f)
            duration[label]+=int(ns)
            if label!="raster": continue
            n,t,e,snap,kind,psm,flags,textured=map(int,extra)
            # The profile packs frame, texture and depth in ascending bytes.
            key=f"{psm&255:02x}/{psm>>16&255:02x}"
            formats[key]+=n
            batches[key]+=1
            signatures[f"{key}/{psm>>8&255:02x}/{flags:x}/{kind}/{snap}"]+=int(ns)
    if fields!=set(range(9400,10300)) or batches!={"00/3a":58884,"02/32":900}:
        raise ValueError("wrong raster profile")
    return dict(fields=len(fields),ns=duration,rasters=batches,prims=formats,top_ns=signatures.most_common(10))


def audit(pc,phone,source,round_limit=None,*,weights=False,folded=False):
    evidence={}
    keys=list(ARITHMETIC)+["profile"] if not round_limit else ROUNDING
    if weights: keys=WEIGHTS
    if folded: keys=("edge-folded",)
    limit=round_limit or 10301
    frames=[f for f in read(pc/"plan.json")["route"]["shots"] if f<limit]
    samples=list(pixels(pc,phone,frames))
    for tag in keys:
        folder=(phone/f"desktop-round-{limit}"/tag if round_limit else
                phone/"desktop-profile-v1" if tag=="profile" else phone/"desktop-shader-v1"/tag)
        code=None if tag=="profile" else shader(source,tag).encode()
        config=read(folder/"plan.json")
        work=Path(config["command"][config["command"].index("--game-dir")+1])
        if work.parent!=folder or config!=plan(pc,phone,folder,work,code,limit):
            raise ValueError("altered command, route, archive or environment")
        if (folder/"source.wgsl.gz").exists() and gzip.decompress((folder/"source.wgsl.gz").read_bytes())!=code:
            raise ValueError("unexpected diagnostic source")
        log=folder/"run.log"
        text=log.read_bytes() if log.exists() else gzip.decompress((folder/"run.log.gz").read_bytes())
        cycles=check_log(text.decode(errors="replace"),code,folder,limit)
        results=read(folder/("pictures.json" if code is None else "results.json"))
        if set(results)!=set(map(str,frames)): raise ValueError("different field selection")
        for f,name,ref,rgb,before in samples:
            row=results[str(f)]
            if code is None:
                if row!=digest(ref): raise ValueError("profile altered picture")
                continue
            trial=bytearray(ref)
            delta=folder/f"{f}.delta.gz"
            if round_limit and delta.exists():
                raw=gzip.decompress(delta.read_bytes())
                last=-1
                for j in range(0,len(raw),7):
                    i=int.from_bytes(raw[j:j+4],"little")
                    if not last<i<len(ref) or i<len(HEADER) or (i-len(HEADER))%3 or trial[i:i+3]==raw[j+4:j+7]:
                        raise ValueError("invalid sparse PPM")
                    trial[i:i+3]=raw[j+4:j+7]
                    last=i
            changed=different(ref,trial)
            after=different(rgb,trial) if changed else before
            expected=dict(pc=len(changed),phone=len(after),ppm=digest(trial))
            if tag not in ("android","fma"):
                expected.update(fixed=len(before-after),added=len(after-before),different_again=len(before&after&changed))
            if row!=expected: raise ValueError(f"{tag}: incorrect pixel comparison at {f}")
        info=profile(folder/"work.txt.gz") if code is None else totals(results)
        print(tag,info,flush=True)
        evidence[tag]=dict(cycles=cycles,fields=frames,results=info,
                           files={p.name:file_hash(p) for p in sorted(folder.iterdir()) if p.is_file()})
    if len({v["cycles"] for v in evidence.values()})!=1: raise ValueError("different cold endpoints")
    phone_stats=gpu_counts((phone/"runtime-waits.txt").read_text())
    if gpu_counts((pc/"run.log").read_text())!=phone_stats: raise ValueError("different GS producers")
    files={p.name:file_hash(p) for p in (phone/k for k in ("runtime-waits.txt","run.json","tokyo-audit.json","picture-audit.json"))}
    experiment="folded" if folded else "weights" if weights else "round"
    save_audit(phone/(f"{experiment}-{limit}-v1.json" if round_limit else "desktop-evidence-v1.json"),
               dict(controls=files,source=SOURCE,statistics=phone_stats,variants=evidence))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--round",type=int,choices=(2431,10301,30000))
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--weights",action="store_true",help="Challenge the third triangle weight in isolation")
    group.add_argument("--folded",action="store_true",help="Explicitly reconstruct the desktop complement")
    parser.add_argument("--capture",action="store_true")
    args=parser.parse_args()
    if (args.weights or args.folded) and not args.round: parser.error("select an endpoint with --round")
    core,_,stamp=selection("txrd2",args.stage)
    pc,phone=core.output/ORACLE,core.output/DEVICE
    if desktop(core,stamp,pc)!=desktop(core,stamp,core.output/REPEAT):
        raise ValueError("changed desktop pair")
    meta=read(phone/"run.json")
    if any(meta[k]!=v for k,v in package(core,args.stage,stamp).items()): raise ValueError("changed APK or game")
    src=(args.stage/"engine/runtime/src/gs/gpu/gs.wgsl").read_bytes()
    with zipfile.ZipFile(core.output/"txrd2-tokyo.apk") as z:
        if digest(src)!=SOURCE or src not in z.read("lib/arm64-v8a/libpilot.so"): raise ValueError("wrong shader")
    if args.capture:
        if not args.round: parser.error("select an independent roundoff challenge")
        keys=("edge-folded",) if args.folded else WEIGHTS if args.weights else ROUNDING
        for name in keys: capture(pc,phone,name,src.decode(),args.round)
    audit(pc,phone,src.decode(),args.round,weights=args.weights,folded=args.folded)
