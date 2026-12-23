"""Rebuild private WRC class assignments and contribution counts from raw GPU output."""
import argparse
from collections import Counter
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import zlib

from armsx2_run import control
from gs_audit import maps
from gs_screen_audit import replay
from pilot_manifest import file_hash
from wrc_lineage import decode
from wrc_mark_run import HEADER,PLANE,STRIDE,inspect,plan,scanout_order
from wrc_series import equivalent
from wrc_stage import UNSEEN


def load(folder):
    data=json.loads((folder/"series.json").read_text())
    if not data.get("complete"): raise ValueError(f"{folder.name}: incomplete marker series")
    return data


def xor_bytes(raw,base):
    if len(raw)!=len(base): raise ValueError("different marker lengths")
    return (int.from_bytes(raw,"little")^int.from_bytes(base,"little")).to_bytes(len(raw),"little")


def expand(path,digest,base=None):
    delta=path.suffixes[-2:]==[".xor",".zlib"]
    if not path.exists() and base is not None:
        path=path.with_suffix(".xor.zlib")
        delta=True
    decoder=zlib.decompressobj()
    raw=decoder.decompress(path.read_bytes(),8*STRIDE+1)
    if delta:
        if base is None: raise ValueError("missing original marker target")
        raw=xor_bytes(raw,base)
    if (len(raw)!=8*STRIDE or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
            or hashlib.sha256(raw).hexdigest()!=digest):
        raise ValueError(f"{path.parent.name}: damaged marker evidence")
    return raw


def compact(folder):
    """Keep the original standalone. Replace each sibling only after a byte-exact round trip."""
    data=load(folder)
    audited=json.loads((folder/"marker-audit.json").read_text())
    if audited["plan"]!=data["plan"] or audited["signature"]!=data["signature"]:
        raise ValueError("unaudited markers")
    saved=0
    base=None
    for arm in data["arms"]:
        if Path(arm["name"]).name!=arm["name"] or not arm["name"].startswith("gs-"):
            raise ValueError("invalid arm directory")
        path=folder.parent/arm["name"]/"wrc-marks.bin.zlib"
        raw=expand(path,arm["sha256"],base)
        if not arm["arm"]:
            base=raw
            continue
        if not path.exists(): continue
        dest=path.with_suffix(".xor.zlib")
        if not dest.exists():
            with dest.open("xb") as stream: stream.write(zlib.compress(xor_bytes(raw,base),3))
        if expand(dest,arm["sha256"],base)!=raw: raise ValueError("marker reconstruction failed")
        size=path.stat().st_size-dest.stat().st_size
        if size>0:
            path.unlink()
            saved+=size
    print(folder.name,"lossless marker bytes saved",saved,flush=True)
    return saved


def contribution(original,raw,order):
    # Count the actual RGB changes in ten equal PAL scanline bands. Do not
    # infer that a changed pixel is a direct write or that it depicts a road.
    by_row=[0]*10
    by_field=[]
    for j in range(8):
        offset=j*STRIDE+HEADER.size+PLANE
        x,y=(memoryview(v)[offset:offset+PLANE//2].cast("H") for v in (original,raw))
        before=sum(by_row)
        for n,i in enumerate(order):
            if (x[i]^y[i])&32767: by_row[n//(512*51)]+=1
        by_field.append(sum(by_row)-before)
    return by_row,by_field


def audit(folder,frozen=None):
    folder=folder.resolve()
    root=folder.parent
    data=load(folder)
    first=data["first"]
    unseen=first==UNSEEN
    ref=root/data["capture"]
    trace=root/data["trace"]
    meta,summary,_=control(ref)
    source=json.loads((trace/"run.json").read_text())
    apk=root/("wrc-view-marks.apk" if unseen else "wrc-marks.apk")
    journal=json.loads((trace/("lineage-both.json" if first==14460 else "lineage.json")).read_text())
    if (file_hash(apk)!=data["apk"] or meta["game"]!="wrc" or source["matrix"]["mode"]!=7
            or source["route_id"]!=meta["route_id"] or data["signature"]!=journal["semantic_sha256"]
            or journal["oracles"][str(first)]!=ref.name or (first==14320)!=(frozen is None)
            or first!={14300:14320,14460:14460,UNSEEN:UNSEEN}[summary["first"]]):
        raise ValueError("unmatched control, trace or classifier")
    for path,files in ((ref,meta["stream"]),(trace,source["wrc_trace"])):
        if any(file_hash(path/name)!=value for name,value in files.items()): raise ValueError("different raw input")
    keys=None
    if frozen:
        training=load(frozen)
        if (training["first"]!=14320 or frozen.resolve().parent!=root or
                data.get("frozen_from",frozen.name)!=frozen.name or
                not unseen and (training["signature"]!=data["signature"] or training["trace"]!=trace.name)):
            raise ValueError("classifier source changed")
        keys=[tuple(c["key"]) for c in training["classes"]]
    with ExitStack() as stack:
        gif=maps(stack,trace/"wrc-path1.bin")
        stats,t=decode(maps(stack,trace/"wrc-lineage.bin"),(trace/"runtime-waits.txt").read_text(),gif,unseen=unseen)
        body,classes,totals=plan(t,gif,maps(stack,ref/"gs-packets.bin"),first,keys)
    if (stats!=journal["receipt"] or json.loads(json.dumps(classes))!=data["classes"] or totals!=data["totals"]
            or hashlib.sha256(body).hexdigest()!=data["plan"]):
        raise ValueError("reconstructed plan differs")
    expected=[(0,0),(1,0),*((2,c["bit"]) for c in classes if c["draws"])]
    arms=data["arms"]
    if [(r["arm"],r["drop"]) for r in arms]!=expected or len({r["name"] for r in arms})!=len(expected):
        raise ValueError("missing, repeated or reordered marker arm")
    if (folder/"wrc-mark-plan.bin").read_bytes()!=HEADER.pack(0x31524b4d,1,first,first+8,*expected[-1],totals["packets"],0)+body:
        raise ValueError("wrong retained marker plan")
    original=baseline=None
    order=list(scanout_order())
    results={c["bit"]:dict(c) for c in classes}
    with ExitStack() as stack:
        oracle=maps(stack,ref/"gs-pictures.bin")
        for row in arms:
            path=root/row["name"]
            arm,drop=row["arm"],row["drop"]
            _,counters=replay(path,ref,meta,summary,data["apk"],"verify",3,marker=("verify","restore","omit")[arm])
            if baseline is None: baseline=counters
            if not equivalent(baseline,counters): raise ValueError("unequal GS workload")
            raw=expand(path/"wrc-marks.bin.zlib",row["sha256"],original)
            rows,counts=inspect(raw,oracle,summary,first,arm,drop,classes,totals,folder,order,original)
            if list(counts)!=row["counts"] or json.loads(json.dumps(rows))!=row["rows"]:
                raise ValueError(f"{path.name}: inconsistent picture accounting")
            tag=(f"[wrc-marks] first={first} end={first+8} arm={arm} drop={drop} packets={counts[0]} "
                 f"draws={counts[1]} selected={counts[2]} other={counts[3]} invalid=0")
            if [s for s in (path/"gs-replay.txt").read_text().splitlines() if s.startswith("[wrc-marks] ")]!=[tag]:
                raise ValueError("unmatched marker receipt")
            if not arm:
                original=raw
                for bit,item in results.items():
                    item["planes"]=sum((r["planes"].get(bit,Counter()) for r in rows),Counter())
            elif arm==2:
                bands,fields=contribution(original,raw,order)
                if fields!=[r["difference"]["rgb"] for r in rows]: raise ValueError("wrong scanout attribution")
                results[drop].update(visible_per_field=fields,bands=bands,
                                     omitted=sum((Counter(r["difference"]) for r in rows),Counter()))
                results[drop]["omitted"]["peak"]=max(r["difference"]["peak"] for r in rows)
    result=dict(first=first,trace=trace.name,signature=data["signature"],plan=data["plan"],
                classes=list(results.values()),totals=totals,selected=counts[2],other=counts[3])
    (folder/"marker-audit.json").write_text(json.dumps(result,indent=2)+"\n")
    print(folder.name,first,totals,"selected",counts[2],"other",counts[3],flush=True)
    for bit,c in results.items():
        print(bit,f"{c['key'][0]:04X}->{c['key'][2]:04X}",c["draws"],c["bytes"],dict(c["planes"]),
              dict(c.get("omitted",{})),c.get("bands"),flush=True)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("training",type=Path)
    parser.add_argument("validation",type=Path,nargs="*")
    parser.add_argument("--compact",action="store_true")
    args=parser.parse_args()
    audit(args.training)
    for folder in args.validation: audit(folder,args.training)
    if args.compact:
        for folder in (args.training,*args.validation): compact(folder)
