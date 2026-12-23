"""Recover the original Zero watchpoints as separate readbacks, preserving the failed collection."""
import argparse
from collections import Counter
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from armsx2_run import connection
from device_slot import phone
from ordered_live import check_condition,check_operating_range
from ordered_series import settings
from pilot_manifest import build_inputs,file_hash
from rig_report import save_audit
from run_pilot import HERE,REPOS
from tokyo_device import records
from tokyo_samples import FLOATS,ROW,raster,scanout,unpack
from tokyo_series import wire
from tokyo_trace import BASES,ZERO_APK,ZERO_TARGETS,compare,pixel,sample_counts
from verify_install import check


ROOT=HERE.parents[1]/REPOS["txrz"]/"local/android"
TRIAL=ROOT/"run-20261221-172500"
DEST=TRIAL/"sample-recovery-v1"
COUNTS={2700:9,4950:33,8650:25,9660:177,12600:184,12700:64,13000:82,13100:35,19900:22}
MANIFEST="2cbad7d7fd5dd7a7302d317cdd74bb12d37e80a8ed8813e9c6470da933b9a6bf"
SOURCE="0ed0fc98b078e8a8eb5cd9077a225bac79c0644e78dd35e5dda17debb3383080"
JOURNALS={"rig-fields.txt":"3f8050e7a6f1b419875b5d6087b87823a488dd44840a7572749fc113b7d953c1",
          "rig-polls.txt":"082ea10f4b5f02f51aa46aba4508f7041f3d423854c40062e67591413524cc2c",
          "rig-images.txt":"c58362ba80de8f4fdf58b9bc373f452d8aeeb45ab2c3c4cb712dd08c2e3229c4",
          "runtime-waits.txt":"c968eed8710d06e34894ed2077285a8c729b263df2c10149fe1f42c3d5d60ae7"}


def original():
    ref=ROOT/BASES["txrz"]
    m,rows,_,metrics=records(TRIAL)
    control,base,_,_=records(ref)
    apk=ROOT/"private-controls"/ZERO_APK[:12]/"txrz-tokyo.apk"
    launch=apk.parent/"pixel-device-2.log"
    sensor=apk.parent/"pixel-2.condition"
    check_condition(sensor.read_text(),require_status=False)
    check_operating_range(m)
    if (file_hash(TRIAL/"run.json")!=MANIFEST or file_hash(apk)!=ZERO_APK or
            file_hash(launch)!="823ff2ef02f64b237dfa5a50893682c32f496a92027aa5a7dfa1c3ee898b5a6b" or
            file_hash(sensor)!="618adcd47ab7bdeb2fbaeee180d37edb36300deaec013fa726f2932017859637" or
            m["tokyo_trace"]!=m["apk"] or m["apk"]!=ZERO_APK or
            m["inputs"]!=dict(control["inputs"],**build_inputs(apk,"txrz",None)) or
            file_hash(ROOT/"txrz-tokyo.apk")!=control["apk"] or "acquisition_error" in metrics or
            any(m[k]!=control[k] for k in ("observed","command","route","route_id","tokyo_media","tokyo_vu")) or
            list(rows)!=list(range(1,20001)) or wire(TRIAL,20000)!=wire(ref,20000) or
            any(r[4]!=base[f][4] or f>=12300 and r[5]!=base[f][5] for f,r in rows.items()) or
            any(file_hash(TRIAL/k)!=v for k,v in JOURNALS.items())):
        raise ValueError("unmatched Zero pixel trace")
    pictures={f"test-{f}.png" for f in m["route"]["shots"]}
    if ({p.name for p in TRIAL.glob("*.png")}!=pictures or len(pictures)!=33 or
            any(file_hash(TRIAL/k)!=file_hash(ref/k) for k in pictures)):
        raise ValueError("changed Zero picture")
    samples=sample_counts((TRIAL/"runtime-waits.txt").read_text(),COUNTS)
    if list(samples.values())!=list(COUNTS.values()): raise ValueError("different Zero readback lengths")
    return samples,dict(manifest=MANIFEST,control=file_hash(ref/"run.json"),stock=control["apk"],
                        probe=ZERO_APK,launch=file_hash(launch),sensor=file_hash(sensor),
                        device=settings([m,control]),journals=JOURNALS)


def inspect(folder,samples):
    if {p.name for p in folder.glob("sample-*.bin*")}!=set(samples):
        raise ValueError("missing or extra Zero readback")
    result={}
    for name,n in samples.items():
        path=folder/name
        rows=unpack(path.read_bytes(),n)
        if any(a[0] not in ZERO_TARGETS or a[1] not in (1,2) or not a[0]-3<=a[2]<=a[0] or
               not a[3] or a[4]>=2048 for a in rows):
            raise ValueError("unexpected Zero trace record")
        groups=Counter(a[:4] for a in rows)
        result[name]=dict(sha256=file_hash(path),records=n,groups=[[*k,v] for k,v in groups.items()])
    return result


def recover(adb,samples,proof):
    base="/sdcard/Android/data/org.pipeknight.txrz.pilot/files/"
    paths=[base+k for k in (*JOURNALS,*samples)]
    def remote():
        check(adb,"txrz",False)
        lines=adb("shell","sha256sum",*paths).splitlines()
        hashes={}
        for path,line in zip(paths,lines,strict=True):
            digest,name=line.split()
            if name!=path or not re.fullmatch("[0-9a-f]{64}",digest):
                raise ValueError("unmatched remote file")
            hashes[name.removeprefix(base)]=digest
        if any(hashes[k]!=v for k,v in JOURNALS.items()):
            raise ValueError("another Zero run replaced the phone journals")
        return {k:hashes[k] for k in samples}
    with phone(),TemporaryDirectory(dir=TRIAL) as tmp:
        if DEST.exists(): raise ValueError("use the saved recovery")
        before=remote()
        work=Path(tmp)/DEST.name
        work.mkdir()
        adb("pull",*(base+k for k in samples),work)
        after=remote()
        info=inspect(work,samples)
        if before!=after or after!={k:v["sha256"] for k,v in info.items()}:
            raise ValueError("changing or corrupt Zero readbacks")
        save_audit(work/"source.json",dict(**proof,before=before,after=after,files=info))
        work.rename(DEST)


def audit(samples,proof):
    info=inspect(DEST,samples)
    hashes={k:v["sha256"] for k,v in info.items()}
    if not (DEST/"source.json").is_file(): raise ValueError("missing recovery receipt")
    save_audit(DEST/"source.json",dict(**proof,before=hashes,after=hashes,files=info))
    for k,item in info.items(): print(k,item["groups"])
    print(DEST,file_hash(DEST/"source.json"))


def matched_rows(field,desktop,rows,display):
    """The phone's screenshot has its own submit, immediately after the final raster submit."""
    fast=field<12300
    labels=[field-3,field-2,field-1]+([field-1] if fast else [])
    serial=display[3]
    if display[:3]!=(field,2,field) or display[4] or serial<=len(labels):
        raise ValueError("missing standalone Zero scanout")
    groups=[(label,serial-len(labels)+i) for i,label in enumerate(labels)]
    if (list(dict.fromkeys(r[2:4] for r in rows))!=groups or
            any(a[3:5]>b[3:5] for a,b in zip(rows,rows[1:]))):
        raise ValueError("unexpected consumer markers or submit order")
    # Keep both markers in the receipt. Do not compare the following field's
    # raster records, even when their target tag still refers to this pixel.
    mapping={s:field+s-(serial-1) for _,s in groups}
    subset=[a for a in desktop if a[2]>=min(mapping.values())]
    view=[(*a[:2],mapping[a[3]],*a[3:]) for a in rows]
    changes=compare(field,subset,view)
    if {"primitive","setup","address"} & changes["different"].keys():
        raise ValueError("different physical primitive or setup")
    return subset,view,dict(markers=[[f,s,mapping[s]] for f,s in groups],
                            desktop_excluded=len(desktop)-len(subset),comparison=changes)


def recover_writers(desktop):
    """Only for the pinned failed Zero collection. Preserve every raw label and partial interval."""
    samples,proof=original()
    audit(samples,proof)
    if file_hash(DEST/"source.json")!=SOURCE: raise ValueError("different Zero recovery source")
    files={f:unpack((DEST/f"sample-{f}.bin").read_bytes(),n) for f,n in COUNTS.items()}
    shots={}
    for f,(x,y) in ZERO_TARGETS.items():
        *before,display=files[f]
        after=files.get(f+100,[])
        if any(a[:4]!=(f,1,f,display[3]+1) for a in after):
            raise ValueError("not a post-scanout raster")
        picture=pixel.phone_rgb(TRIAL/f"test-{f}.png",640,448)
        i=3*(y*640+x)
        rgb=picture[i:i+3]
        if rgb!=picture[i+1920:i+1923]: raise ValueError("different interlaced partner")
        addr=scanout(display,f,(x,y),rgb,"txrz")
        stats=Counter()
        pixels={}
        for a in before+after:
            if a[:2]!=(f,1) or not a[60]<=a[8]<65536: raise ValueError("invalid Zero raster")
            raster(a,x,{y//2,y,y+1},stats,zero=True)
            key=(*a[3:5],a[52])
            if key in pixels:
                prev=pixels[key]
                if a[8]<=prev[8] or a[5]!=prev[5] or a[6]!=prev[10]:
                    raise ValueError("broken Zero invocation order")
            pixels[key]=a
        left,right,details=matched_rows(f,desktop[f],before,display)
        writer=[a for a in right if a[5]==addr and a[49]][-1]
        if writer[2]!=f-1 or writer[10]!=display[7]:
            raise ValueError("missing interlaced Zero writer")
        def source(rows):
            r=[a for a in rows if a[2]==f-1 and a[5]==addr and a[18]][-1]
            b=FLOATS.unpack(ROW.pack(*r))
            return dict(index=r[4],primitive=r[8],psm=r[31],uv=list(b[45:47]),taps=list(r[32:36]),
                        texture=r[44],write=r[49],result=r[10])
        a,b=source(left),source(right)
        if (a["index"],a["primitive"])!=(b["index"],b["primitive"]) or b["result"]!=display[7]:
            raise ValueError("different terminal producer")
        if f in (2700,4950,8650,19900):
            if (a["psm"]!=20 or b["psm"]!=20 or a["write"] or not b["write"] or
                    int(a["uv"][0])!=1+int(b["uv"][0]) or int(a["uv"][1])!=int(b["uv"][1])):
                raise ValueError("not a T4 glyph boundary")
        elif a["taps"]!=b["taps"] or not any(a["taps"]):
            raise ValueError("changed bilinear footprint")
        shots[f]=dict(**details,scanout=display[3],rgb=rgb.hex(),word=addr,writer=list(writer[2:5]),
                      desktop=a,phone=b,post_scanout=len(after),checked=dict(stats))
        print(f,len(left),"matched rasters,",len(after),"post-scanout,",a["uv"],b["uv"])
    if sum(s["comparison"]["records"]+s["post_scanout"]+1 for s in shots.values())!=sum(COUNTS.values()):
        raise ValueError("unaccounted Zero readback")
    return dict(recovery=SOURCE,samples=shots)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--recover",action="store_true")
    p.add_argument("--port",default="5038")
    p.add_argument("--adb",default="adb")
    args=p.parse_args()
    samples,proof=original()
    if args.recover: recover(connection(args),samples,proof)
    audit(samples,proof)
