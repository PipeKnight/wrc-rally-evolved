"""Price whole DTM raster dispatches from the original mode 43 Adreno queries."""
import argparse
from collections import Counter,defaultdict
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess

import check_ordered_host as replay
from check_ordered_map import MAP,parse
import dtm_host as host
from gs_series import ordered_receipt,receipt
from ordered_clock_audit import FEEDBACK_DESCRIPTORS,HEADER,ROW,read,verify
from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit


WORK=host.BUILD/"dtm-material-v1"
BINARY=WORK/"replay"
INPUT=host.BUILD/"dtm-material-input"
CONTROL="ddd2bff4cd2a085eaf518843c78510d06463b7b3a3ba79bb449d9dc2ae0800ab"
CAPTURES={
    8700:("034607","3b58d5f295308f6bb3d4959dae12e02a0813d7076a4052b87bbc1bec9476d4a8",
          "a0f0159acd021e5b9cc6e41873f03d885a1e8f673826e9e981b64e6c33d4a93d"),
    9350:("142300","31b4f42be25195e53a60f7d17a5a824b595a8bda55ea8922ecc7a095d91d7304",
          "d420a6f14b744acba63fab4bd2f4e9162c1519f29ca743ab18d0c9ff0580656c"),
}
PHONE={
    8700:("144504","cbd76c6a55a881b50de10fdccf826eb9a4481a40990639c17368a3dbca9ea575"),
    9350:("184640","2886df66e163159751812ec635f0eb0b79a64dba9322f3908dfc141bb8080689"),
    9384:("184940","54079ff35265f6414b6185eac4e0832e396715409cb0f26b089b38c0a3c6291f"),
    9430:("185311","0f2ba06298bceddfe42580b2f71b5702be67074e2cb671264bbc19f3dc8d0269"),
}


def instrument(work):
    p=work/"gpu.cpp"
    anchor="    g_shape_params.push_back(param);"
    mark='        std::fprintf(stderr,"[batch-map]'
    code=once(MAP,mark,r"""        std::fprintf(stderr,"[draw-key] %u %llu %zu %u %u %zu %u\n",
                     ordered_strip::marker(),(unsigned long long)g_serial,g_commands.size()-1,
                     U(c.x),U(c.y),b.setups.size()/kSetupWords,U(mip_offset!=~0u));
"""+mark)
    p.write_text("#include <map>\n"+once(p.read_text(),anchor,code+anchor))


def build():
    wgpu,=[Path(s.split("=",1)[1]) for s in (host.BUILD/"CMakeCache.txt").read_text().splitlines()
           if s.startswith("PS2_WGPU_DIR:PATH=")]
    if not all(p.resolve(strict=True).is_relative_to(Path.home()) for p in (wgpu,host.BUILD,host.ENGINE,host.SRC)):
        raise ValueError("use a native build")
    WORK.mkdir()
    replay.build(host.ENGINE,wgpu,host.BUILD,diagnostic=instrument,name=BINARY)


def capture(first):
    stamp,manifest,raw=CAPTURES[first]
    ref=INPUT/("run-20261221-"+stamp)
    if file_hash(ref/"run.json")!=manifest or file_hash(ref/"runtime-waits.txt")!=raw:
        raise ValueError("changed DTM source")
    meta=json.loads((ref/"run.json").read_text())
    summary=receipt((ref/"runtime-waits.txt").read_text(),"record")
    if (summary["first"]!=first or summary["pictures"]!=104 or
            any(not (ref/k).resolve(strict=True).is_relative_to(Path.home()) or file_hash(ref/k)!=v
                for k,v in meta["stream"].items())):
        raise ValueError("different or non-native PGS1")
    env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
             XDG_RUNTIME_DIR=str(WORK),MESA_SHADER_CACHE_DIR=str(host.BUILD),
             LP_NUM_THREADS="6",PS2_TILE_THREAD="0",ORDERED_LOCAL_CONTROL="1")
    env.pop("ORDERED_CLOCK_FIRST",None)
    with (WORK/f"{first}.log").open("xb") as log:
        subprocess.run([BINARY,"43",ref],env=env,cwd=WORK,stderr=log,check=True)
    save_audit(WORK/f"{first}-input.json",dict(source=manifest,record=raw,stream=meta["stream"],
                                               summary=summary,binary=file_hash(BINARY)))


def keyed(text,coverage):
    """Include flags and physical mip table presence even for fallback paths."""
    with redirect_stdout(io.StringIO()):
        data=parse(text,coverage)["batches"]
    rows=[s for s in text.splitlines() if s.startswith(("[draw-key]","[batch-map]"))]
    for r,key,row in zip(data,rows[::2],rows[1::2],strict=True):
        if not key.startswith("[draw-key] ") or not row.startswith("[batch-map] "):
            raise ValueError("missing physical key")
        f,s,i,x,y,n,table=map(int,key.split()[1:])
        mobile,selector,_,_,_,_,signature,promoted=map(int,row.split()[8:16])
        if ((f,s,i,signature)!=(r["field"],r["serial"],r["index"],r["signature"]) or
                not 0<n<=r["prims"] or min(x,y)<=0 or table not in (0,1) or selector>1 or
                not 0<=signature<2**32 or not 0<=r["tiles"]<=r["entries"]<=r["tiles"]*r["longest"] or
                any(d not in (0,1) or not 0<p<=a for _,d,p,a in r["materials"])):
            raise ValueError("displaced raster, setup or table")
        r["physical"]=(f,s,i,x,y,mobile+2*table+4*selector+16*promoted,r["prims"],n,signature)
    return data


def masked(r):
    return r["path"]=="other" and all(d and m.split("/")[2:4] in (["ff000000","13"],["ff000000","14"])
                                      and m.endswith("/0/2") for m,d,_,_ in r["materials"])


def costs(records,raw,clock):
    """Do not transfer timings between cache histories or divide mixed draws by primitive count."""
    first=clock["first"]
    count=HEADER.unpack_from(raw)[6]
    rows=[v for v in ROW.iter_unpack(raw[HEADER.size:HEADER.size+count*ROW.size]) if v[4]==5]
    records=[r for r in records if first<=r["field"]<first+8]
    groups=defaultdict(Counter)
    families=defaultdict(Counter)
    for r,row,d in zip(records,rows,clock["draws"],strict=True):
        if (row[:3]+row[5:11]!=r["physical"] or
                (d["field"],d["serial"],d["index"],d["prims"],d["setups"],d["signature"],d["table"],d["key"])!=
                (*row[:3],*row[8:11],(row[7]>>1)&1,(row[7]>>2)&3) or
                d["path"]!={"other":"general"}.get(r["path"],r["path"])):
            raise ValueError("unmatched physical raster")
        tag="masked" if masked(r) else d["path"]
        materials=tuple((m,dec) for m,dec,n,area in r["materials"])
        work=dict(draws=1,ticks=d["ticks"],prims=d["prims"],entries=r["entries"],tiles=r["tiles"])
        groups[tag].update(work)
        families[tag,r["fb"],r["z"],materials].update(work)
    def price(v): return dict(v,ms_per_field=v["ticks"]*clock["tick"]/8e6)
    ranked=sorted(families.items(),key=lambda item:-item[1]["ticks"])
    return dict(first=first,descriptors=clock["descriptors"],rasters=len(rows),gpu_ms=clock["ms_per_field"],
                groups={k:price(v) for k,v in groups.items()},
                families=[dict(tag=t,fb=fb,z=z,materials=m,**price(v)) for (t,fb,z,m),v in ranked])


def audit(first):
    stamp,manifest,raw=CAPTURES[first]
    ref="run-20261221-"+stamp
    src=WORK/f"{first}-input.json"
    source=json.loads(src.read_text())
    log=WORK/f"{first}.log"
    text=log.read_text()
    baseline=host.BUILD/"feedback-v17/replay-v17.json"
    if (file_hash(baseline)!=CONTROL or source["source"]!=manifest or source["record"]!=raw or
            source["binary"]!=file_hash(BINARY) or "llvmpipe" not in text or receipt(text,"verify")!=source["summary"]):
        raise ValueError("changed DTM replay")
    hashes=json.loads(baseline.read_text())["hashes"]
    coverage=ordered_receipt(text,43)
    records=keyed(text,coverage)
    if {r["field"] for r in records}!=set(range(first-4,first+100)):
        raise ValueError("incomplete replay")
    def images(t): return [s for s in t.splitlines() if s.startswith("[host-control] ")]
    def pinned(p):
        if file_hash(p)!=hashes[str(p.relative_to(host.BUILD))]: raise ValueError("different Mesa control")
        return p
    windows=[]
    for f,(run,digest) in PHONE.items():
        if not first<=f<first+100: continue
        path=host.ROOT/("gs-clock-20261221-"+run)
        if file_hash(path/"run.json")!=digest: raise ValueError("different phone capture")
        meta=json.loads((path/"run.json").read_text())
        phone=read(path,meta,f,43)
        control=pinned(baseline.parent/f"{f}-43.txt").read_text()
        binary=pinned(replay.clock_file(baseline.parent/"replay",Path(ref),43,f,first))
        mesa=verify(binary.read_bytes(),control,coverage,f,43,period=1)
        if (meta["reference"]!=ref or source["stream"]!=meta["stream"] or source["summary"]!=meta["summary"] or
                meta["ordered"]!=dict(coverage,device=meta["ordered"]["device"]) or
                coverage!=ordered_receipt(control,43) or len(images(text))!=105 or images(text)!=images(control) or
                phone["descriptors"]!=FEEDBACK_DESCRIPTORS[f] or mesa["descriptors"]!=phone["descriptors"]):
            raise ValueError("different cache history, pictures or workload")
        result=costs(records,(path/"ordered-clock.bin").read_bytes(),phone)
        windows.append(dict(phone=digest,clock=meta["clock_sha256"],**result))
        print(f,result["rasters"],{k:round(v["ms_per_field"],4) for k,v in result["groups"].items()})
    target=WORK/f"{first}-cost-v1.json"
    save_audit(target,dict(control=CONTROL,source=file_hash(src),log=file_hash(log),windows=windows))
    print(target,file_hash(target))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("first",type=int,choices=CAPTURES)
    cli.add_argument("--build",action="store_true")
    cli.add_argument("--capture",action="store_true")
    args=cli.parse_args()
    if args.build: build()
    if args.capture: capture(args.first)
    audit(args.first)
