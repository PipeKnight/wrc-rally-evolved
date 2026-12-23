"""Verify the staged, surfaceless Vulkan GS against a phone-verified private capture."""
import argparse
from contextlib import contextmanager, ExitStack
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import time

from armsx2_stage import REVISION
from gs_audit import ROW, PICTURE, GS_BYTES, GS_SIZE, VRAM, CLUT, maps, messages
from gs_convert import SERIAL, convert
from gs_series import receipt
from pilot_manifest import device, file_hash
from run_pilot import HERE, REPOS


def parse(text,tag):
    row,=[line.split(tag+" ",1)[1] for line in text.splitlines() if tag+" " in line]
    return {k:int(v) for k,v in (s.split("=") for s in row.split())}


def ladder(path,ref,pictures):
    """Check each rung's source command and compare the unswizzled 64x32 color page."""
    data=path.read_bytes()
    magic,version,n,size,_,frames,stalled,pad=struct.unpack_from("<8I",data)
    if ((magic,version,n,size,frames,stalled,pad)!=(0x4f525347,1,pictures+2,(pictures+2)*8192,pictures,0,0)
        or len(data)!=32+48*n+size):
        raise ValueError("invalid GSRO ladder")
    offsets=[4*((x&1)|((y&1)<<1)|((x&6)<<1)|((y&6)<<3)|((x&8)<<3)|((y&8)<<4)|
                ((x&16)<<4)|((y&16)<<5)|((x&32)<<5)) for y in range(32) for x in range(64)]
    changes=[]
    with (ref/"gs-pictures.bin").open("rb") as oracle:
        for i in range(n):
            desc=struct.unpack_from("<12I",data,32+48*i)
            if i==0:
                bp,tag,source=0,0,0
                at=GS_SIZE-CLUT-4-VRAM
                page=(ref/"gs-begin.bin").read_bytes()[at:at+8192]
            elif i==1:
                bp,tag,source=4096,0x20000,6
            else:
                oracle.seek((i-2)*ROW)
                field,command,_=PICTURE.unpack(oracle.read(24))
                bp,tag,source=0,i-1,command-1
                oracle.seek(GS_BYTES,1)
                page=oracle.read(8192)
            if desc!=(bp,8,0,0,0,64,32,tag,i*8192,8192,0,source):
                raise ValueError(f"unexpected ladder descriptor {i}: {desc}")
            if i==1: continue
            start=32+48*n+i*8192
            actual=data[start:start+8192]
            if actual!=b"".join(page[o:o+4] for o in offsets):
                if i==0: raise ValueError("post-restore ladder differs")
                changes.append(field)
    return dict(rungs=n,named_command=7,initial_match=True,different_pictures=changes)


def control(ref):
    record=json.loads((ref/"run.json").read_text())
    game=record["game"]
    if ref.resolve().parent!=(HERE.parents[1]/REPOS[game]/"local/android").resolve():
        raise ValueError("use a private run directory")
    summary=receipt((ref/"runtime-waits.txt").read_text(errors="replace"),"record")
    for path in sorted(ref.parent.glob("gs-verify-*/run.json"),reverse=True):
        test=json.loads(path.read_text())
        if (test.get("reference")==ref.name and test.get("summary")==summary and test.get("game")==game and
            test.get("scale")==1 and test["observed"]["driver"]==record["observed"]["driver"] and
            receipt((path.parent/"gs-replay.txt").read_text(errors="replace"),"verify")==summary):
            return record,summary,path.parent.name
    raise ValueError("missing exact local verification")


def compare_fifo(ref,path):
    """Audit the returned bytes and cumulative byte cursor outside the runner."""
    data=path.read_bytes()
    offset=count=bad=0
    expected=bytearray()
    actual=bytearray()
    first=None
    with ExitStack() as stack:
        for n,(f,k,x,y,p) in enumerate(messages(maps(stack,ref/"gs-packets.bin")),1):
            if k==36:
                cursor=struct.unpack_from("<Q",p,8)[0]
            if k!=37: continue
            if struct.unpack_from("<4I",data,offset)!=(n,f,len(p),cursor+len(p)):
                raise ValueError(f"{n}: external reply tag or cursor")
            offset+=16
            result=data[offset:offset+len(p)]
            offset+=len(p)
            if len(result)!=len(p): raise ValueError("short reply")
            expected.extend(p)
            actual.extend(result)
            count+=1
            if result!=p:
                bad+=1
                if not first:
                    i=next(i for i,v in enumerate(result) if v!=p[i])
                    first=dict(command=n,marker=f,byte=i,expected=p[i],actual=result[i])
    if offset!=len(data): raise ValueError("surplus FIFO data")
    return dict(count=count,bad=bad,first=first,bytes=len(expected),
                different=sum(a!=b for a,b in zip(actual,expected)),
                expected=hashlib.sha256(expected).hexdigest(),actual=hashlib.sha256(actual).hexdigest())


@contextmanager
def prepare(adb,stage,ref):
    record,summary,verified=control(ref)
    init=convert(ref)
    game=record["game"]
    info=dict(game=game,reference=ref.name,revision=REVISION,verified=verified,
              initial=file_hash(init),stream=record["stream"],scale=1,surface=None,audio=False,
              driver=record["observed"]["driver"].splitlines()[0].split("Driver Build: ")[1],
              sources=json.loads((stage/"armsx2-probe-sources.json").read_text()))
    paths=[stage/"gsrunner-pgs1",
           stage/"android-ndk-r29/toolchains/llvm/prebuilt/linux-x86_64/sysroot/usr/lib/aarch64-linux-android/libc++_shared.so",
           stage/"armsx2-ndk29/3rdparty/librashader/cargo/aarch64-linux-android/release/liblibrashader_capi.so"]
    # Keep a runnable comparison after the external build tree is retired.
    if not all(p.is_file() for p in paths):
        stored=stage/"runner-libs"
        hashes=json.loads((stored/"sha256.json").read_text())
        paths=[paths[0],*(stored/p.name for p in paths[1:])]
        if {p.name:file_hash(p) for p in paths}!=hashes:
            raise ValueError("archived runner runtime differs")
    remote=adb("shell","mktemp","-d","/data/local/tmp/pgs1.XXXXXXXX")
    if not re.fullmatch(r"/data/local/tmp/pgs1\.[a-zA-Z0-9]{8}",remote): raise RuntimeError(remote)
    try:
        with tempfile.TemporaryDirectory(dir=ref) as tmp:
            local=Path(tmp)/"run"
            local.mkdir()
            for f in [*paths,init]: shutil.copyfile(f,local/f.name)
            shutil.copytree(stage/"armsx2/bin/resources",local/"resources")
            (local/"portable.ini").touch()
            (local/"start.sh").write_bytes(b'cd "$(dirname "$0")" || exit 1\nexport HOME="$PWD" LD_LIBRARY_PATH="$PWD"\nexec ./gsrunner-pgs1 "$@" initial.gs\n')
            info["files"]={f.name:file_hash(local/f.name) for f in [*paths,init]}
            info["gamedb"]=file_hash(local/"resources/GameIndex.yaml")
            adb("push",local,remote+"/")
        dest=remote+"/run"
        adb("shell","chmod","700",dest+"/gsrunner-pgs1")
        for name,digest in {**info["files"],"resources/GameIndex.yaml":info["gamedb"]}.items():
            if adb("shell","sha256sum",dest+"/"+name).split()[0]!=digest:
                raise ValueError("wrong device file: "+name)
        for name in ("gs-packets.bin","gs-pictures.bin"):
            src="/sdcard/Android/data/org.pipeknight."+game+".pilot/files/"+name
            adb("shell","cp",src,dest+"/"+name)
            if adb("shell","sha256sum",dest+"/"+name).split()[0]!=record["stream"][name]:
                raise ValueError("wrong device stream: "+name)
        yield dest,info,summary
    finally:
        # The directory was exclusively created above for this run.
        adb("shell","rm","-rf",remote)


def run(adb,ref,setup,mode,stop=0,renderer="vulkan",preload=False):
    dest,source,summary=setup
    folder=ref.parent/time.strftime(f"arms-{mode}-%Y%m%d-%H%M%S")
    folder.mkdir()
    cmd=["shell","env","PILOT_GS="+mode,"PILOT_STOP="+str(stop),"sh",dest+"/start.sh",
         "-renderer",renderer,"-upscale","1","-surfaceless","-backthread","0",
         "-set","EmuCore/GS/HWDownloadMode=0"]
    if mode=="ladder":
        cmd.extend(["-vmhash-flush","-ladder","0,8,0,0,0,64,32","-ladder-at","6,4096,8,0,0,0,64,32",
                    "-ladder-out","rungs.bin"])
    if preload: cmd.extend(["-renderhacks","plf,tinrt"])
    info=dict(source,mode=mode,renderer=renderer,preload=preload,command=cmd,before=device(adb))
    def save():
        (folder/"run.json").write_text(json.dumps(info,indent=2)+"\n")
    save()
    try:
        text=adb(*cmd)
    except subprocess.CalledProcessError as e:
        (folder/"runner.txt").write_text(e.output,encoding="utf-8")
        print(folder.name,e.output[-1800:],flush=True)
        raise
    (folder/"runner.txt").write_text(text,encoding="utf-8")
    info["after"]=device(adb)
    save()
    print(folder.name,*[line for line in text.splitlines() if "[pgs-" in line][:4],sep="\n",flush=True)
    config=parse(text,"[pgs-config]")
    if ("[pgs-error]" in text or "[pgs-restore]" not in text or config["vk"]!=(renderer=="vulkan") or
        config["hwreads"]!=1 or config["scale"]!=1 or config["skip"] or config["back"]):
        raise ValueError("unverified renderer")
    info["config"]=config
    if "Serial: "+SERIAL[source["game"]] not in text or (config["vk"] and source["driver"] not in text):
        raise ValueError("unexpected GameDB serial or driver")
    if mode=="prefix":
        if parse(text,"[pgs-prefix]")["command"]!=abs(stop): raise ValueError("incorrect prefix")
        adb("pull",dest+"/prefix.bin",folder/"prefix.bin")
        info["prefix"]=file_hash(folder/"prefix.bin")
    else:
        result=parse(text,"[pgs-result]")
        if any(result[k]!=summary[k] for k in ("pictures","commands","gif","reads","fifo")):
            raise ValueError("incomplete replay")
        if result["mismatches"]!=text.count("[pgs-delta]"): raise ValueError("missing comparison data")
        info["result"]=result
        if mode=="verify":
            info["exact"]=not (result["mismatches"] or result["bad_reads"])
            if result["fifo"]:
                adb("pull",dest+"/pgs-fifo.bin",folder/"pgs-fifo.bin")
                audit=compare_fifo(ref,folder/"pgs-fifo.bin")
                if audit["count"]!=result["fifo"] or audit["bad"]>result["bad_reads"]:
                    raise ValueError("mismatched FIFO accounting")
                info["fifo_audit"]=audit
                print("external FIFO",audit,flush=True)
        if mode=="ladder":
            adb("pull",dest+"/rungs.bin",folder/"rungs.bin")
            info["rungs"]=file_hash(folder/"rungs.bin")
            info["ladder"]=ladder(folder/"rungs.bin",ref,result["pictures"])
            if text.count("GS local memory hash:")!=result["pictures"]:
                raise ValueError("incomplete vmhash-flush")
        if mode=="time":
            counter=parse(text,"[pgs-time]")
            if result["bad_reads"] or min(counter.values())<=0: raise ValueError("invalid timed run")
            n=summary["end"]-summary["first"]
            info["timing"]={k.replace("_ns","_ms"):round(v/n/1e6,5) if k.endswith("_ns") else v
                            for k,v in counter.items()}
        print(folder.name,result,info.get("timing",""),flush=True)
    save()
    return folder,info


def connection(args):
    def adb(*cmd):
        return subprocess.check_output([args.adb,"-P",args.port,"-d",*map(str,cmd)],
                text=True,errors="replace",stderr=subprocess.STDOUT,timeout=420).strip()
    return adb


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--ladder",action="store_true")
    parser.add_argument("--nullhw",action="store_true",help="CPU-only diagnostic for captures without downloads")
    parser.add_argument("--time",action="store_true")
    args=parser.parse_args()
    adb=connection(args)
    with prepare(adb,args.stage,args.run) as setup:
        _,info=run(adb,args.run,setup,"verify")
        if args.ladder: run(adb,args.run,setup,"ladder")
        if args.nullhw and not info["result"]["fifo"]: run(adb,args.run,setup,"time",renderer="nullhw")
        if not info["exact"]: raise SystemExit("Vulkan candidate rejected for this capture")
        if args.time: run(adb,args.run,setup,"time")


if __name__=="__main__":
    main()
