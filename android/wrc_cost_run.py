"""Join WRC CPU packet costs and serialized device dispatches to frozen marker classes."""
import argparse
from collections import Counter,defaultdict
from contextlib import ExitStack
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import struct
import time

from armsx2_run import connection,control
from gs_audit import maps,messages
from gs_series import run,receipt
from pilot_manifest import file_hash
from verify_install import check
from wrc_mark_run import HEADER,PACKET
from wrc_matrix import counters
from wrc_series import equivalent


CPU=struct.Struct("<8Q")
NAMES=("wrc-cpu.bin","wrc-gpu.txt")


def packets(src,first,stream,plan):
    magic,v,begin,n,count,shapes,submits,samples=HEADER.unpack_from(src)
    if ((magic,v,begin,n,samples)!=(0x31435057,1,first,8,4096)
            or len(src)!=32+8*samples+CPU.size*count or not shapes or not submits):
        raise ValueError("invalid CPU journal")
    overhead=struct.unpack_from(f"<{samples}Q",src,32)
    if max(overhead)>10**9: raise ValueError("invalid CPU clock")
    logs=CPU.iter_unpack(memoryview(src)[32+8*samples:])
    rows=PACKET.iter_unpack(plan)
    totals=defaultdict(Counter)
    assigned={f:bytearray() for f in range(first,first+8)}
    at=0
    for f,k,x,y,payload in messages(stream):
        if f not in assigned or k!=1: continue
        field,path,qwc,offset,prims,flush,cpu,wall=next(logs)
        if ((field,path,qwc,offset)!=(f,x,y,at) or wall==0 or max(cpu,wall)>10**10
                or offset+prims>shapes or flush>submits):
            raise ValueError("packet or timing differs from reference")
        bit=0
        if path==1:
            marker,length,draws,bit=next(rows)
            if (marker,length,draws)!=(f,y,prims) or bit>128 or bit&(bit-1):
                raise ValueError("packet differs from frozen classifier")
        assigned[f].extend(bytes([bit])*prims)
        totals[bit].update(packets=1,bytes=len(payload),prims=prims,wall_ns=wall,cpu_ns=cpu,
                           with_submit=int(bool(flush)),cpu_no_submit_ns=cpu if not flush else 0)
        at+=prims
    if next(logs,None) or next(rows,None) or at!=shapes or not all(assigned.values()):
        raise ValueError("incomplete CPU attribution")
    return dict(clock_median_ns=median(overhead),submits=submits,shapes=shapes,packets=count,classes=totals),assigned


def dispatches(lines,tick,assigned):
    if not math.isfinite(tick) or tick<=0: raise ValueError("missing timestamp calibration")
    last=serial=stop=index=0
    prev=None
    by_kind=defaultdict(Counter)
    spans=defaultdict(Counter)
    groups=defaultdict(Counter)
    offsets=Counter()
    rows=[]
    resets=[]
    for line in lines:
        p=line.split()
        f,s,n,start,end,native,tri,mip,guest,i=map(int,p[:10])
        name=p[10]
        ns,x,y,*extra=map(int,p[11:])
        if (f not in assigned or not 0<start<end or (i and start<last) or abs(ns-(end-start)*tick)>.501 or
                s<=0 or guest or n>2048 or not 0<=i<n or min(x,y)<=0 or
                not 0<=tri<=native<=1 or not 0<=mip<=1 or
                name not in ("upload","copy_read","copy_write","load_clut","display","raster","resolve","snapshot","decode")):
            raise ValueError("invalid GPU command: "+line)
        if s!=serial:
            if index!=stop or (serial and s!=serial+1) or (prev and not 0<=f-prev["field"]<=1):
                raise ValueError("missing submission or field")
            # Each submission resolves and maps its own query buffer synchronously.
            # The driver can restart its clock between submissions. Reject a global
            # timeline in that case; never bridge the boundary or invent a wrap.
            if start<last:
                resets.append(dict(field=f,serial=s,prior_end=last,begin=start))
            serial,stop,index=s,n,0
        if i!=index or n!=stop or (i and prev["field"]!=f): raise ValueError("broken submission")
        last,index=end,i+1
        pipeline=(name,native,tri,mip)
        gap=round((start-prev["end"])*tick) if i else None
        switch=bool(i and prev["pipeline"]!=pipeline)
        by_kind[name].update(commands=1,ns=ns)
        if i:
            spans["switch" if switch else "same"].update(count=1,gap_ns=gap)
        row=dict(field=f,serial=s,index=i,pipeline=pipeline,begin=start,end=end,ns=ns,gap_ns=gap,switch=switch)
        if name=="raster":
            prims,tiles,entries,snapshot,kind,formats,flags,textured=extra
            a=offsets[f]
            b=a+prims
            if (not prims or b>len(assigned[f]) or not 0<=textured<=prims or entries<tiles
                    or (x,y)!=(min(tiles,1024),(tiles+1023)//1024)):
                raise ValueError("invalid raster range")
            counts=Counter(assigned[f][a:b])
            offsets[f]=b
            row.update(offset=a,classes=counts,tiles=tiles,entries=entries,textured=textured,
                       snapshot=snapshot,first_kind=kind,formats=formats,flags=flags)
            for bit,num in counts.items():
                # Never apportion a mixed dispatch's cost in proportion to triangles.
                g=groups[bit]
                g.update(prims=num,touched=1,touched_ns=ns)
                if num==prims: g.update(exclusive=1,exclusive_ns=ns)
                if bit and switch: g.update(enter_switch=1,enter_gap_ns=gap)
        elif extra or native or tri or mip: raise ValueError("raster metadata on transfer")
        if switch and prev.get("classes"):
            for bit in prev["classes"]:
                if bit: groups[bit].update(exit_switch=1,exit_gap_ns=gap)
        rows.append(row)
        prev=row
    if index!=stop or any(offsets[f]!=len(shapes) for f,shapes in assigned.items()):
        raise ValueError("missing GPU work")
    return dict(tick_ns=tick,commands=len(rows),kinds=by_kind,transitions=spans,classes=groups,
                clock_discontinuities=resets,continuous=not resets),rows


def analyze(out):
    state=json.loads((out/"series.json").read_text())
    root=out.parent
    marks=root/state["marks"]
    m=json.loads((marks/"series.json").read_text())
    first=m["first"]
    ref=root/m["capture"]
    meta,summary,_=control(ref)
    raw=(marks/"wrc-mark-plan.bin").read_bytes()
    h=HEADER.unpack_from(raw)
    body=raw[32:]
    if (not m.get("complete") or h[:4]!=(0x31524b4d,1,first,first+8) or len(body)!=h[6]*16 or
            hashlib.sha256(body).hexdigest()!=m["plan"] or file_hash(ref/"gs-packets.bin")!=meta["stream"]["gs-packets.bin"]
            or first!={14300:14320,14460:14460}[summary["first"]]):
        raise ValueError("inconsistent attribution data")
    logs=[]
    baseline=None
    for mode,name in enumerate(NAMES,1):
        path=root/state["arms"][name]["run"]
        log=(path/"gs-replay.txt").read_text(errors="replace")
        record=json.loads((path/"run.json").read_text())
        cmd=record["command"]
        if (file_hash(path/name)!=state["arms"][name]["sha256"] or str(mode)!=cmd[cmd.index("wrcCost")+1]
                or record["apk"]!=state["apk"] or record["stream"]!=meta["stream"] or record["reference"]!=ref.name
                or record["observed"]["driver"]!=meta["observed"]["driver"] or record.get("timing")
                or receipt(log,"verify")!=summary or counters(log,3)!=record["matrix"]):
            raise ValueError("unverified profile")
        if baseline is None: baseline=record["matrix"]
        if not equivalent(baseline,record["matrix"]): raise ValueError("profile changed the command workload")
        logs.append((path/name,log.splitlines()))
    (cpu,cpu_log),(gpu,gpu_log)=logs
    with ExitStack() as stack:
        a,assigned=packets(cpu.read_bytes(),first,maps(stack,ref/"gs-packets.bin"),body)
    if cpu_log.count(f"[wrc-cpu] first={first} packets={a['packets']} shapes={a['shapes']} submits={a['submits']} samples=4096")!=1:
        raise ValueError("missing packet timing receipt")
    tick,=[float(line.split("tick=")[1]) for line in gpu_log if line.startswith(f"[wrc-gpu] first={first} tick=")]
    b,rows=dispatches(gpu.read_text().splitlines(),tick,assigned)
    if b["clock_discontinuities"]:
        print("Discontinuous GPU clock; within-submission durations only",b["clock_discontinuities"])
    for c in m["classes"]:
        bit=c["bit"]
        if (a["classes"][bit]["bytes"]!=c["bytes"] or a["classes"][bit]["prims"]!=c["draws"]
                or b["classes"][bit]["prims"]!=c["draws"]):
            raise ValueError("unmatched packet and raster attribution")
    result=dict(first=first,plan=m["plan"],apk=state["apk"],cpu=a,gpu=b)
    (out/"commands.json").write_text(json.dumps(rows,separators=(",",":"))+"\n")
    (out/"audit.json").write_text(json.dumps(result,indent=2)+"\n")
    print(out.name,first,a["clock_median_ns"],b["kinds"],b["transitions"],flush=True)
    for c in m["classes"]: print(c["bit"],a["classes"][c["bit"]],b["classes"][c["bit"]],flush=True)
    return result


def series(args):
    marks=args.marks.resolve()
    root=marks.parent
    m=json.loads((marks/"series.json").read_text())
    if not m.get("complete"): raise ValueError("verify the classifier first")
    ref=root/m["capture"]
    meta,summary,_=control(ref)
    first={14300:14320,14460:14460}[summary["first"]]
    if meta["game"]!="wrc" or first!=m["first"]: raise ValueError("use WRC marker data")
    adb=connection(args)
    base="/sdcard/Android/data/org.pipeknight.wrc.pilot/files/"+("wrc-14460/" if first==14460 else "")
    for name,value in meta["stream"].items():
        if file_hash(ref/name)!=value or adb("shell","sha256sum",base+name).split()[0]!=value:
            raise ValueError("wrong oracle on phone")
    apk=root/"wrc-cost.apk"
    out=root/time.strftime("wrc-cost-%Y%m%d-%H%M%S")
    out.mkdir()
    state=dict(marks=marks.name,apk=file_hash(apk),arms={})
    print(out,state["apk"],flush=True)
    try:
        if "Success" not in adb("install","-r",apk): raise RuntimeError("installation failed")
        for mode,name in enumerate(NAMES,1):
            folder,_=run(adb,root,"wrc",apk,ref,"verify",summary,matrix=3,cost=mode)
            adb("pull",base+name,folder/name)
            digest=file_hash(folder/name)
            if adb("shell","sha256sum",base+name).split()[0]!=digest: raise ValueError("profile transfer")
            state["arms"][name]=dict(run=folder.name,sha256=digest)
            (out/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    finally:
        check(adb,"wrc",True)
    return analyze(out)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("marks",type=Path)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--audit",action="store_true",help="Pass a completed cost folder instead of marker data")
    args=parser.parse_args()
    if args.audit: analyze(args.marks)
    else: series(args)
