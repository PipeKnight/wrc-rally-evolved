"""Reconcile private mobile startup records. This does not qualify a driving run."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/"wrc-rally-evolved/android"))
from pilot_manifest import file_hash
from rig_report import save_audit

DISCS={
    2:("SLES_526.38",4687331328,"98b1b77992f7b091b99129060e35e515903ed91fa5ed68007d51038f8af43bdc"),
    3:("SLUS_211.82",4697882624,"08c1f20904bb99067588f0aff8637f0e97cbd46d2570f4a0247245e32e5ddf29"),
}

def verify(folder):
    p=folder.resolve()
    check=json.loads((p/"check.json").read_bytes())
    package=check["package"]
    m=re.fullmatch(r"org\.pipeknight\.toca([23])\.(personal|preview)",package)
    if not m or not check.get("passed"): raise ValueError("unverified session")
    game=int(m[1])
    repo=root/f"toca-race-driver-{game}"
    boot,size,disc=DISCS[game]
    if p.parent!=repo/"local/android-build" or (check["disc_bytes"],check["disc_sha256"])!=(size,disc):
        raise ValueError("mismatched staged disc")
    apk,=[a for a in p.parent.glob(f"*/*-arm64-v8a-{m[2]}.apk") if file_hash(a)==check["apk"]]
    if apk.with_suffix(".apk.sha256").read_text().split()!=[check["apk"],apk.name]:
        raise ValueError("bad APK sidecar")
    with zipfile.ZipFile(apk) as z:
        if z.read("res/mipmap-nodpi-v4/driver.png")!=(repo/"store-art/icon.png").read_bytes():
            raise ValueError("changed launcher image")
        if boot.encode() not in z.read("classes.dex"): raise ValueError("wrong disc selector")
    for label in ("menu","reinstall","restart"):
        nodes=json.loads((p/(label+".json")).read_bytes())
        if ("choose iso" not in nodes or label!="menu" and "play installed disc" not in nodes or
                not any(boot.lower() in text for text in nodes)):
            raise ValueError("unexpected startup UI")
    nodes=json.loads((p/"controls.json").read_bytes())
    if not {"drag to steer","start","cross","gas ↑","brake ↑"}<=nodes.keys():
        raise ValueError("missing touch control")
    screens=[file_hash(p/f) for f in ("before-pause.png","resumed.png")]
    if screens!=[check["screen"],check["resumed"]] or len(set(screens))!=2:
        raise ValueError("unmatched or identical captures")
    events=[]
    ids=set()
    renderer=set()
    for line in check["session"].splitlines():
        if line.startswith("--------- "): continue
        stamp,pid,tid,label=re.fullmatch(r"(\d\d-\d\d \d\d:\d\d:\d\d\.\d+)\s+(\d+)\s+(\d+) I Driver\s*: (.*)",line).groups()
        (renderer if label=="Attached Vulkan surface" else ids).add((pid,tid))
        events.append(label)
    if len(ids)!=1 or int(next(iter(ids))[0])==check["restart"]:
        raise ValueError("expected one guest thread followed by a fresh process")
    if len(renderer)>1 or len({pid for pid,tid in ids|renderer})!=1:
        raise ValueError("expected at most one render thread in the guest process")
    split=bool(renderer-ids)
    if events[0]!=f"Boot {boot} Vulkan={int(not check['software'])} audio=1":
        raise ValueError("wrong runtime mode")
    final=int(re.fullmatch(r"Session ended after (\d+) fields; card flush returned: Stopped",events[-1])[1])
    attached=[i for i,line in enumerate(events) if line=="Attached Vulkan surface"]
    if len(attached)!=(0 if check["software"] else 2): raise ValueError("unmatched surface count")
    rows=[(i,*map(int,re.fullmatch(r"Field (\d+) audio=(\d+) missed=(\d+) xruns=(-?\d+)",line).groups()))
          for i,line in enumerate(events) if line.startswith("Field ")]
    if ([r[1] for r in rows]!=list(range(250,final+1,250)) or not rows or rows[0][2]<=0 or
            any(a[2]>=b[2] or a[3]>b[3] or a[4]>b[4] for a,b in zip(rows,rows[1:]))):
        raise ValueError("nonmonotonic progress")
    audio=[(i,*re.fullmatch(r"Audio (started|paused) at (\d+) frames; xruns=(-?\d+)",line).groups())
           for i,line in enumerate(events) if line.startswith("Audio ")]
    if not audio: raise ValueError("missing AAudio lifecycle")
    if audio:
        if ([a[1] for a in audio]!=["started","paused","started"] or
                not 0<int(audio[0][2])<int(audio[1][2])<int(audio[2][2]) or
                not rows[0][0]<audio[1][0]<audio[2][0]<rows[-1][0] or
                attached and not attached[0]<audio[1][0]<attached[1]<rows[-1][0]):
            raise ValueError("unmatched audio lifecycle")
        if check["next_after_home"]!=next(r[1] for r in rows if r[0]>audio[2][0]):
            raise ValueError("wrong resumed marker")
    result=dict(package=package,apk=check["apk"],record=file_hash(p/"check.json"),screens=screens,fields=final,
                progress=rows,events=audio,software=check["software"],restart=check["restart"],
                observed_zero_loss=all(r[3:]==(0,0) for r in rows) and all(a[3]=="0" for a in audio))
    result["separate_worker"]=split
    path=p/"startup-v2.json"
    save_audit(path,result)
    print(p.name,file_hash(path),result["fields"],result["progress"],audio,result["observed_zero_loss"])

if __name__=="__main__":
    for p in sys.argv[1:]: verify(Path(p))
