"""Find the first divergent GS write and verify it again with independent prefix runs."""
import argparse
from contextlib import ExitStack
import hashlib
import itertools
import json
from pathlib import Path
import struct
import time

import armsx2_run
from gs_audit import HEADER, RANGE, maps, messages
from gs_series import run as local_run
from gs_snapshot import VRAM
from pilot_manifest import file_hash
from verify_install import check


def decode(data):
    offset=0
    image=bytearray(VRAM)
    last=-1
    def word():
        nonlocal offset
        if offset+4>len(data): raise ValueError("short page index")
        offset+=4
        return struct.unpack_from("<I",data,offset-4)[0]
    while offset<len(data):
        command=word()
        if command<=last: raise ValueError("out-of-order prefix")
        prev=-4096
        while (at:=word())!=0xffffffff:
            if at>=VRAM or at%4096 or at<=prev or offset+4096>len(data):
                raise ValueError("bad delta page")
            if last<0 and at!=prev+4096: raise ValueError("incomplete initial memory")
            image[at:at+4096]=data[offset:offset+4096]
            offset+=4096
            prev=at
        if last<0 and prev+4096!=VRAM: raise ValueError("missing initial memory")
        last=command
        yield command,image


def compare(local,external,indices):
    with ExitStack() as stack:
        rows=[decode(maps(stack,d/"prefix.bin")) for d in (local,external)]
        delta=None
        for n,(a,x),(b,y) in zip(indices,*rows,strict=True):
            if n!=a or n!=b: raise ValueError("different prefix indices")
            if not delta and x!=y:
                pos=next(i for i,(l,r) in enumerate(zip(x,y)) if l!=r)
                counts=[0]*4
                plus_one=0
                for i,(l,r) in enumerate(zip(x,y)):
                    if l!=r:
                        counts[i%4]+=1
                        plus_one+=int(r==l+1)
                delta=dict(command=n,byte=pos,local=x[pos],external=y[pos],
                           different_bytes=sum(counts),lanes=counts,plus_one=plus_one)
        return delta


def evidence(ref,n):
    """Keep offsets into the immutable capture instead of duplicating game data."""
    audit=json.loads((ref/"stream-audit.json").read_text())
    needed={n}
    if audit["first_read"]: needed.add(audit["first_read"]["command"])
    if audit.get("z24"): needed.add(audit["z24"]["first"]["response"]+4)
    prefixes=[]
    with ExitStack() as stack:
        stream=maps(stack,ref/"gs-packets.bin")
        end=RANGE.size
        for i,(f,k,x,y,data) in enumerate(messages(stream),1):
            end+=HEADER.size+len(data)
            if i in needed:
                prefixes.append(dict(command=i,marker=f,kind=k,arg=x,size=len(data),
                                     end=end,sha256=hashlib.sha256(stream[:end]).hexdigest()))
                needed.remove(i)
                if not needed: break
    if needed: raise ValueError("missing replay prefix")
    return prefixes


def recheck_toca(adb,stage,ref,original):
    """Isolate initial target preservation, reusing verified local prefix images."""
    meta,_,_=armsx2_run.control(ref)
    if meta["game"] not in ("toca2","toca3") or original.resolve().parent!=ref.resolve().parent:
        raise ValueError("use this TOCA capture's original comparison")
    prior=json.loads((original/"divergence.json").read_text())
    if not prior["confirmed"]: raise ValueError("unconfirmed transition")
    with armsx2_run.prepare(adb,stage,ref) as setup:
        for preload in (False,True):
            folder,m=armsx2_run.run(adb,ref,setup,"verify",preload=preload)
            if m["config"]["preload"]!=int(preload) or m["config"]["inside"]!=1:
                raise ValueError("unexpected texture controls")
            checks={}
            for kind in ("before","at"):
                n=prior[kind]["stop"]
                local=ref.parent/prior[kind]["local"]
                receipt=json.loads((local/"run.json").read_text())
                if receipt["reference"]!=ref.name or receipt["prefix"]!=file_hash(local/"prefix.bin"):
                    raise ValueError("different source or changed image")
                p,_=armsx2_run.run(adb,ref,setup,"prefix",n,preload=preload)
                delta=compare(local,p,[n])
                checks[n]=dict(local=local.name,external=p.name,difference=delta)
                print(n,delta,flush=True)
            (folder/"recheck.json").write_text(json.dumps(checks,indent=2)+"\n")
        armsx2_run.run(adb,ref,setup,"time",renderer="nullhw")


def local_prefix(adb,ref,game,apk,stop):
    package="org.pipeknight."+game+".pilot"
    base="/sdcard/Android/data/"+package+"/files/"
    out=ref.parent/time.strftime("gs-prefix-%Y%m%d-%H%M%S")
    out.mkdir()
    cmd=["shell","am","instrument","-w","-e","gsReplay","prefix","-e","gsStop",str(stop),
         package+"/org.pipeknight.mobile.Probe"]
    result=adb(*cmd)
    (out/"result.txt").write_text(result)
    adb("pull",base+"gs-replay.txt",out/"gs-replay.txt")
    log=(out/"gs-replay.txt").read_text(errors="replace")
    if ("INSTRUMENTATION_CODE: 0" not in result.splitlines() or "[gs-error]" in log or
        armsx2_run.parse(log,"[gs-prefix]")["command"]!=abs(stop)):
        raise ValueError(log[-600:])
    adb("pull",base+"prefix.bin",out/"prefix.bin")
    info=dict(command=cmd,game=game,reference=ref.name,apk=file_hash(apk),prefix=file_hash(out/"prefix.bin"))
    (out/"run.json").write_text(json.dumps(info,indent=2)+"\n")
    return out


def investigate(adb,stage,ref,limit,ladder,nullhw):
    record,summary,_=armsx2_run.control(ref)
    game=record["game"]
    apk=ref.parent/f"{game}-gs-stream.apk"
    ids=[0]
    packets={}
    with ExitStack() as stack:
        stream=maps(stack,ref/"gs-packets.bin")
        for n,(f,k,x,y,data) in enumerate(itertools.islice(messages(stream),limit),1):
            if k in (1,6) or n==limit: ids.append(n)
            packets[n]=dict(marker=f,kind=k,arg=x,size=len(data))
    if len(ids)>2049: raise ValueError("limit sweep to 2048 readbacks")
    with armsx2_run.prepare(adb,stage,ref) as setup:
        folder,info=armsx2_run.run(adb,ref,setup,"verify")
        if ladder: armsx2_run.run(adb,ref,setup,"ladder")
        if nullhw and not summary["fifo"]: armsx2_run.run(adb,ref,setup,"time",renderer="nullhw")
        if info["exact"]: return
        if not info["result"]["mismatches"]: return
        try:
            if "Success" not in adb("install","-r",apk): raise RuntimeError("installation failed")
            local_run(adb,ref.parent,game,apk,ref,"verify",summary)
            def pair(stop,indices):
                a=local_prefix(adb,ref,game,apk,stop)
                b,_=armsx2_run.run(adb,ref,setup,"prefix",stop)
                delta=compare(a,b,indices)
                report=dict(stop=stop,local=a.name,external=b.name,delta=delta)
                print(report,flush=True)
                return report
            sweep=pair(-limit,ids)
            path=folder/"divergence.json"
            report=dict(sweep=sweep)
            path.write_text(json.dumps(report,indent=2)+"\n")
            if not sweep["delta"]: raise ValueError("increase sweep range")
            n=sweep["delta"]["command"]
            if n<2: raise ValueError("initial state mismatch")
            report["packet"]=packets[n]
            report["prefixes"]=evidence(ref,n)
            report["before"]=pair(n-1,[n-1])
            report["at"]=pair(n,[n])
            report["confirmed"]=not report["before"]["delta"] and bool(report["at"]["delta"])
            path.write_text(json.dumps(report,indent=2)+"\n")
            if not report["confirmed"]: raise ValueError("readback changed divergence; verify independent prefixes")
            print(game,"confirmed",report["packet"],report["at"]["delta"],flush=True)
        finally:
            check(adb,game,True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path,nargs="+")
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--sweep",type=int,default=80)
    parser.add_argument("--ladder",action="store_true")
    parser.add_argument("--nullhw",action="store_true")
    parser.add_argument("--preload-recheck",type=Path,help="Confirmed TOCA comparison folder; recheck preload off/on and NullHW")
    args=parser.parse_args()
    if not 2<=args.sweep<=20000: parser.error("choose a prefix of 2 to 20000 commands")
    if args.preload_recheck:
        if len(args.run)!=1: parser.error("recheck a single TOCA capture")
        recheck_toca(armsx2_run.connection(args),args.stage,args.run[0],args.preload_recheck)
    else:
        for path in args.run:
            investigate(armsx2_run.connection(args),args.stage,path,args.sweep,args.ladder,args.nullhw)
