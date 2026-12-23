"""Compare serial and split VIF1 on the same minute, without timing the instrumented build."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile

import dtm_host as host
from gs_series import ordered_receipt
from pilot_manifest import file_hash
from rig_report import save_audit
from toca_distance import GAMES,digest,sources
from toca_minute import Minute


BINARIES={"dtm":"0c6247425365812b9f1c84a04939f1da917ee9f77fb17ea4489ad50066f6b059",
          "osc":"8b5d28fa35a72842e00be82ea198dc4c1f8a670c4ff6d05dc0005c2b10722f06"}


def packets(text,fields,worker):
    rows=text.splitlines()
    tag,enabled,interpreted,audio=rows.pop().split()
    if (tag!="end" or enabled!=str(int(worker)) or int(interpreted)<0 or not re.fullmatch("[0-9a-f]{64}",audio)
            or audio==hashlib.sha256().hexdigest()):
        raise ValueError("missing geometry worker or PCM evidence")
    total=[0]*4
    # kVblank follows kPresent. The restore has no opening marker, and the
    # final marker is the only message allowed after the last picture.
    tail=hashlib.sha256(struct.pack("<4I",5,0,max(fields),0)).hexdigest()
    for f,line in zip([*fields,0],rows,strict=True):
        i,blanks,a,b,c,n,sha=line.split()
        counts=list(map(int,(a,b,c,n)))
        if (int(i)!=f or int(blanks)!=int(f!=next(iter(fields))) or min(counts)<0 or int(n)%16 or
                not re.fullmatch("[0-9a-f]{64}",sha) or
                (f and (not int(a) or int(n)<16*sum(counts[:3]))) or
                (not f and (any(counts) or sha!=tail))):
            raise ValueError(f"{f}: bad render queue boundary")
        for j,value in enumerate(counts): total[j]+=value
    return dict(pictures=len(fields),paths=total[:3],bytes=total[-1],pcm=audio,
                queue=digest(rows),interpreted=int(interpreted))


def run(key,capture):
    binary=host.BUILD/f"{key}-geometry-v1"
    game,mode,ref,route,sample,_=GAMES[key]
    minute=Minute(game,host.BUILD.parent)
    m=minute.matched
    state,seed,_,raw,_,hashes=sources(key,binary)
    iso,=(host.SRC.parents[1]/"Disc-Images"/ref.parents[2].name).glob("*.iso")
    root=host.BUILD/(binary.name+"-60s")
    prior=json.loads((minute.tape.parents[1]/"fixed/launch.json").read_text())["inputs"]
    if (hashes[binary.name]!=BINARIES[key] or any(h!=prior[k] for k,h in hashes.items() if k!=binary.name)
            or not all(p.resolve().is_relative_to(Path.home()) for p in (binary,root,state,iso,raw,minute.tape,seed or root))):
        raise ValueError("unmatched or non-native geometry inputs")
    evidence={}
    for arm in ("serial","worker"):
        folder=root/arm
        command=[str(binary),str(iso),str(mode),"fixed",str(m["end"]),arm]
        plan=dict(command=command,route=route,inputs=hashes,minute=minute.source,tape=m["inputs"],rtc=1700000000)
        if capture and not folder.exists():
            folder.mkdir(parents=True)
            save_audit(folder/"launch.json",plan)
            env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
                     XDG_RUNTIME_DIR=str(host.BUILD),MESA_SHADER_CACHE_DIR=str(host.BUILD),LP_NUM_THREADS="6")
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                work=Path(tmp)
                (work/state.name).symlink_to(state)
                (work/"rig-input.txt").symlink_to(minute.tape)
                if seed: shutil.copyfile(seed,work/"probe.ps2")
                with (folder/"host.log").open("x") as log:
                    subprocess.run(command,env=env,cwd=work,stdout=subprocess.DEVNULL,stderr=log,check=True)
                for name in ("rig-fields.txt","rig-polls.txt","geometry.txt","spu2.txt"):
                    (work/name).replace(folder/name)
                if file_hash(work/"rig-gif.bin")!=sample or (work/"rig-recorded.txt").exists():
                    raise ValueError("wrong GIF sample or live driver")
                # The Windows auditor cannot follow Linux absolute symlinks over the WSL share.
                (folder/"rig-gif.bin").hardlink_to(raw)
        text=(folder/"host.log").read_text(errors="replace")
        if (json.loads((folder/"launch.json").read_text())!=plan or file_hash(folder/"rig-gif.bin")!=sample or
                file_hash(folder/"spu2.txt")!=m["spu2"] or "llvmpipe" not in text or
                text.splitlines().count("[host-stop] frame limit reached")!=1 or
                text.splitlines().count(f"[state] loaded frame {min(minute.host)-1}")!=1 or
                ordered_receipt(text,mode)!=m["coverage"]):
            raise ValueError("different geometry workload")
        for name in ("rig-fields.txt","rig-polls.txt"):
            ref_lines=(minute.tape.parents[1]/"fixed"/name).read_text().splitlines()
            for a,b in zip(ref_lines,(folder/name).read_text().splitlines(),strict=True):
                x,y=a.split(),b.split()
                if x[0]!=y[0] or x[4:]!=y[4:] or name=="rig-polls.txt" and x[2]!=y[2]:
                    raise ValueError(f"{x[0]}: different worker {name}")
        report=packets((folder/"geometry.txt").read_text(),minute.host,arm=="worker")
        names=("launch.json","host.log","rig-fields.txt","rig-polls.txt","spu2.txt","geometry.txt","rig-gif.bin")
        evidence[arm]={n:file_hash(folder/n) for n in names}
        print(arm,report,flush=True)
        if arm=="serial": control=report
        elif report!=control: raise ValueError("different queue packets, PCM or VU fallback count")
    receipt=root/"audit-v1.json"
    save_audit(receipt,dict(game=game,minute=minute.source,matched=report,sources=evidence))
    print(receipt,file_hash(receipt))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=BINARIES)
    p.add_argument("--capture",action="store_true")
    args=p.parse_args()
    run(args.key,args.capture)
