"""Verify SS1 scene candidates, screen clean replays and time matched runs through scene consumers."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import struct
import time

from armsx2_run import connection,control
from device_slot import phone
from gs_screen_audit import replay
from gs_series import run
from ordered_series import ORDER,differences,settings
from pilot_manifest import file_hash
from rig_report import paired_noise
from verify_install import check
import wrc_pass
from wrc_series import equivalent
from wrc_stage import directory


HEADER=struct.Struct("<8Id")
ROW=struct.Struct("<12I")
MODES=(0,1,5,2,3,4)
SCREEN=(0,5,2,3,4,0)
WINDOW={14300:14320,14460:14460,14800:14800}


def decode(data,first,mode):
    """Keep pass-only measurements separate. Never assign them to individual draws."""
    magic,v,begin,size,arm,inside,n,words,tick=HEADER.unpack_from(data)
    if ((magic,v,begin,size,arm)!=(0x31435357,2,first,8,mode) or inside>1 or not n or
            not 0<words<=131072 or len(data)!=HEADER.size+ROW.size*n+8*words or
            not math.isclose(tick,52.083332062,abs_tol=1e-5)):
        raise ValueError("invalid SS1 clock header")
    stop=HEADER.size+ROW.size*n
    labels=data[HEADER.size:stop]
    samples=struct.unpack_from(f"<{words}Q",data,stop)
    fields=defaultdict(list)
    previous=serial=index=count=cursor=0
    last=first
    for row in ROW.iter_unpack(labels):
        f,s,i,total,kind,x,y,flags,prims,setups,scene,offset=row
        if (f not in (last,last+1) or not first<=f<first+8 or not s or not x*y or kind>8 or flags>7 or
                not 0<=i<total or scene>31 or (scene&25).bit_count()>1 or flags not in (0,1,3,4) or
                (kind!=5 and (prims or setups or scene or flags)) or
                (kind==5 and not 0<setups<=prims) or (scene&4 and (flags!=3 or not scene&1 or prims<64))):
            raise ValueError("invalid SS1 shape or dispatch")
        if not i:
            if (serial and s!=serial+1) or index!=count or cursor!=offset:
                raise ValueError("non-consecutive SS1 submits")
            length=total+1 if inside else 2
            if length>2048 or offset+length>words: raise ValueError("short query range")
            values=samples[offset:offset+length]
            if (not values[0] or values[0]<previous or values[-1]<=values[0]
                    or any(a>b for a,b in zip(values,values[1:]))):
                raise ValueError("overlapping or reversed SS1 clock")
            previous=values[-1]
            cursor=(offset+length+31)&~31
            index,serial,count,start=0,s,total,offset
        if s!=serial or i!=index or total!=count or offset!=start or (i and f!=last):
            raise ValueError("wrong order in SS1 pass")
        a,b=values[i:i+2] if inside else values
        fields[f].append((s,a,b,scene,prims,setups,kind))
        index+=1
        last=f
    if index!=count or cursor!=words or list(fields)!=list(range(first,first+8)):
        raise ValueError("incomplete SS1 clock")
    result={}
    for f,rows in fields.items():
        draws=[j for j,r in enumerate(rows) if r[3]&4]
        if not draws: raise ValueError("no selected main-scene trials")
        # SS1 first copies CT32 to page 320, then draws more scene geometry.
        # The visible CT16S conversion at the start consumes the previous
        # picture. Do not charge that conversion to the current run.
        consumers=[j for j,r in enumerate(rows) if j>draws[0] and r[3]&2]
        copies=[j for j in consumers if rows[j][3]&16]
        visible=[j for j,r in enumerate(rows) if r[3]&10==10]
        begin=rows[draws[0]][1]
        end=rows[-1][2]
        ms=tick/1e6
        out=dict(commands=len(rows),submits=len({r[0] for r in rows}),eligible=len(draws),
                 first=draws[0],last=draws[-1],consumers=consumers,ct32_copy=copies,scanout=visible,
                 raster_prims=sum(r[4] for r in rows),raster_batches=sum(r[6]==5 for r in rows),
                 prims=sum(rows[j][4] for j in draws),setups=sum(rows[j][5] for j in draws),
                 full_ms=(end-rows[0][1])*ms,tail_ms=(end-begin)*ms)
        if inside:
            out["draw_ms"]=sum(rows[j][2]-rows[j][1] for j in draws)*ms
            if copies and copies[0]==consumers[0]:
                out["consumer_ms"]=(rows[consumers[0]][2]-begin)*ms
                out["through_draws"]=sum(j<consumers[0] for j in draws)
        result[f]=out
    return dict(first=first,mode=mode,inside=inside,commands=n,words=words,tick=tick,
                descriptors=hashlib.sha256(labels).hexdigest(),fields=result)


def clock(path,m,first,mode,*,live=False):
    name=path/"wrc-clock.bin"
    if file_hash(name)!=m["clock_sha256"]: raise ValueError("changed clock journal")
    result=decode(name.read_bytes(),first,mode)
    log="runtime-waits.txt" if live else "gs-replay.txt"
    line,=[v for v in (path/log).read_text().splitlines() if v.startswith("[wrc-clock] ")]
    tag=dict(x.split("=") for x in line.split()[1:])
    if (not math.isclose(float(tag.pop("tick")),result["tick"]) or int(tag.pop("invalid")) or
            {k:int(v) for k,v in tag.items()}!={k:result[k] for k in ("first","inside","commands","words")}):
        raise ValueError("clock receipt mismatch")
    (path/"ss1-clock.json").write_text(json.dumps(result,indent=2)+"\n")
    return result


def span_comparison(trials):
    if (len(trials)!=6 or len({(t["inside"],t["descriptors"]) for t in trials})!=1 or
            [v["mode"] for v in trials]!=[trials[1]["mode"]*b for b in ORDER] or trials[1]["mode"]<2):
        raise ValueError("SS1 pass geometry or pipeline order changed")
    result={}
    for key in ("full_ms","tail_ms","draw_ms","consumer_ms"):
        if any(key not in row for t in trials for row in t["fields"].values()): continue
        values=[median(r[key] for r in t["fields"].values()) for t in trials]
        if min(values)<=0: raise ValueError("zero GPU span")
        saving=differences(values)
        result[key]=dict(ms=values,savings=saving,median=median(saving))
    return result


def reference(ref):
    m,summary,_=control(ref)
    first=summary["first"]
    if (m["game"]!="wrc" or first not in WINDOW or summary["fifo"] or
            summary["pictures"]!=summary["reads"] or summary["pictures"]!=(104 if first==14300 else 12)):
        raise ValueError("expected an SS1 oracle")
    where="/sdcard/Android/data/org.pipeknight.wrc.pilot/files/"
    if first==14460: where+="wrc-14460/"
    if first==14800: where+=directory(int(m["command"][m["command"].index("ss1View")+1]))
    if any(file_hash(ref/k)!=v for k,v in m["stream"].items()): raise ValueError("changed SS1 oracle")
    return m,summary,where


def coverage(m,base):
    if not equivalent(m["matrix"],base["matrix"]) or any(m["scene"][k]!=base["scene"][k]
            for k in base["scene"] if k not in ("used","clock","mode")):
        raise ValueError("A and C executed different work")


def decide(timed):
    noise=paired_noise([m["timing"]["wall_ms"] for m in timed[:6]],True)
    saving=differences([m["timing"]["wall_ms"] for m in timed[6:]])
    return dict(noise=noise,savings=saving,median=median(saving),
                improved=noise<5 and min(saving)>0 and median(saving)>noise)


def audit(out):
    root=out.parent
    state=json.loads((out/"series.json").read_text())
    digest=state["apk"]
    if file_hash(root/"wrc-pass.apk")!=digest: raise ValueError("different SS1 executable")
    pairs=state["paired"]
    sequence=[("verify",i,False) for i in ((0,1,pairs) if pairs else MODES)]
    if pairs:
        sequence.extend(("time",pairs*i,False) for i in (0,)*6+ORDER)
    elif not state["verify_only"]:
        sequence.extend(("time",i,False) for i in SCREEN)
    if state["clock"]:
        sequence.extend(("time",pairs*i,True) for i in ORDER)
    if (not state.get("complete") or [tuple(r[1:]) for r in state["runs"]]!=sequence or
            len({r[0] for r in state["runs"]})!=len(sequence)):
        raise ValueError("missing or reordered SS1 arm")
    ref=root/state["reference"]
    original,summary,_=reference(ref)
    trials=[]
    clean=[]
    stamps=[]
    timed=[]
    for name,kind,arm,probe in state["runs"]:
        path=root/name
        extra=("-e","wrcPass",str(arm),"-e","wrcClock",str(int(probe)))
        m,_=replay(path,ref,original,summary,digest,kind,3,extra=extra)
        log=(path/"gs-replay.txt").read_text(errors="replace")
        if m["scene"]!=wrc_pass.counters(log,arm,probe) or ("[wrc-clock]" in log)!=probe:
            raise ValueError("unverified SS1 raster or clock selection")
        trials.append(m)
        coverage(m,trials[0])
        if kind=="time":
            timed.append(m)
            if probe: stamps.append(clock(path,m,WINDOW[summary["first"]],arm))
            else: clean.append(m)
    result=dict(apk=digest,reference=ref.name,coverage=trials[0]["scene"])
    if timed: result["controls"]=settings(timed)
    if clean: result["times"]=[m["timing"] for m in clean]
    if pairs: result["paired"]=decide(clean)
    if stamps: result["spans"]=span_comparison(stamps)
    (out/"pass-audit.json").write_text(json.dumps(result,indent=2)+"\n")
    print(out.name,result,flush=True)
    return result


@phone()
def series(args):
    ref=args.capture.resolve()
    root=ref.parent
    apk=root/"wrc-pass.apk"
    original,summary,where=reference(ref)
    arm=args.paired
    if (file_hash(apk)!=args.archive or arm and args.verify_only or args.clock and not arm
            or not args.verify_only and summary["first"]!=14300):
        raise ValueError("use the pinned scene APK; time only the full SS1 capture")
    adb=connection(args)
    for k,v in original["stream"].items():
        if adb("shell","sha256sum",where+k).split()[0]!=v: raise ValueError("different phone stream")
    out=root/time.strftime("ss1-pass-%Y%m%d-%H%M%S")
    out.mkdir()
    state=dict(apk=args.archive,reference=ref.name,paired=arm,clock=args.clock,verify_only=args.verify_only,runs=[])
    trials=[]
    def save():
        (out/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    def trial(kind,i,probe=False):
        path,m=run(adb,root,"wrc",apk,ref,kind,summary,matrix=3,scene=i,clock=probe)
        state["runs"].append([path.name,kind,i,probe])
        save()
        if m["apk"]!=args.archive or m["observed"]["driver"]!=original["observed"]["driver"]:
            raise ValueError("changed build or driver")
        trials.append(m)
        coverage(m,trials[0])
        if probe: clock(path,m,WINDOW[summary["first"]],i)
        print(m["scene"],flush=True)
    print(out,state,flush=True)
    save()
    try:
        if "Success" not in adb("install","-r",apk): raise ValueError("installation failed")
        for i in ((0,1,arm) if arm else MODES): trial("verify",i)
        if arm:
            for _ in range(6): trial("time",0)
            settings(trials[-6:])
            if paired_noise([t["timing"]["wall_ms"] for t in trials[-6:]],True)>=5:
                raise ValueError("noisy headless SS1 control")
            for i in ORDER: trial("time",arm*i)
            if args.clock:
                for i in ORDER: trial("time",arm*i,True)
        elif not args.verify_only:
            for i in SCREEN: trial("time",i)
        state["complete"]=True
        save()
    finally:
        check(adb,"wrc",True)
    return out,audit(out)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture",type=Path)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--archive")
    parser.add_argument("--paired",type=int,choices=range(2,6))
    parser.add_argument("--clock",action="store_true")
    parser.add_argument("--verify-only",action="store_true")
    parser.add_argument("--audit",action="store_true")
    args=parser.parse_args()
    if args.audit: audit(args.capture.resolve())
    else: series(args)
