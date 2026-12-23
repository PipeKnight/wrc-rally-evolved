"""Isolate the VU producer change before comparing renderers on its new stream."""
import argparse
import json
from pathlib import Path

from osc_picture import phone_rgb
from pilot_manifest import file_hash
from rig_report import records
from vu_report import audit


def image_diff(a,b):
    if file_hash(a)==file_hash(b): return dict(changed=0,over16=0,max_channel=0)
    left,right=phone_rgb(a),phone_rgb(b)
    changed=over16=peak=0
    for i in range(0,len(left),3):
        if left[i:i+3]==right[i:i+3]: continue
        n=max(abs(left[j]-right[j]) for j in range(i,i+3))
        peak=max(n,peak)
        changed+=1
        over16+=n>16
    return dict(changed=changed,over16=over16,max_channel=peak)


def check(control,corrected):
    a,ra,_,_=records(control)
    b,rb,_,_=records(corrected)
    def wire(p):
        return [(int(f),raw) for f,_,raw in map(str.split,(p/"rig-polls.txt").read_text().splitlines())]
    aa,bb=[dict(m["inputs"]["staged_archives_sha256"]) for m in (a,b)]
    stock=aa.pop("arm64-v8a-toca3-vu.a")
    joint=bb.pop("arm64-v8a-toca3-vu-joint.a")
    if (aa!=bb or not aa or stock==joint or not b.get("joint_vu") or a.get("joint_vu")
            or a["game"]!="toca3" or a["variant"] not in ("rig","vu-probe")
            or a["observed"]["state"]!="loaded frame 5100" or a["route"]["rtc"]!=1700000000
            or a["inputs"]["initial_state_sha256"]!=b["inputs"]["initial_state_sha256"]
            or any(a[k]!=b[k] for k in ("game","variant","command","observed","route","route_id","surface","audio","scale"))
            or [f for f,_ in wire(control)]!=list(range(5100,a["route"]["limit"]))
            or wire(control)!=wire(corrected) or list(ra)!=list(rb)
            or any(x[4]!=rb[f][4] or x[6:10]!=rb[f][6:10] for f,x in ra.items())):
        raise ValueError("the VU correction changed more than rendering or the control is not comparable")
    tag="[vu-joint] sha256="+joint
    if (corrected/"runtime-waits.txt").read_text(errors="replace").splitlines().count(tag)!=1:
        raise ValueError("wrong archive in the process")
    end=a["route"]["limit"]
    shots={f"test-{n}.png" for n in [*range(5150,end,50),end-1]}
    if any({s.name for s in p.glob("test-*.png")}!=shots for p in (control,corrected)):
        raise ValueError("missing image")
    result=dict(control=control.name,corrected=corrected.name,stock=stock,joint=joint,fields=len(ra))
    if a["variant"]=="vu-probe":
        def counts(p):
            return [s.split()[:10] for s in (p/"vu-programs.txt").read_text().splitlines()]
        left,right=audit(control),audit(corrected)
        if (counts(control)!=counts(corrected) or left["images"]!=right["images"]
                or left["blocks"]!=right["blocks"] or left["totals"]!=right["totals"]):
            raise ValueError("different VU dispatch sequence or fallback images")
        result.update(counters=right["totals"],blocks=right["blocks"])
    result["images"]={name:image_diff(control/name,corrected/name) for name in sorted(shots)}
    for name,v in result["images"].items():
        if v["changed"] or name in ("test-5500.png","test-6199.png"): print(name,v,flush=True)
    (corrected/"joint-audit.json").write_text(json.dumps(result,indent=2)+"\n")
    print("Same guest clocks, poses, SIO2 and checkpoint:",len(ra),
          "fields; changed images:",sum(bool(v["changed"]) for v in result["images"].values()),"/",len(shots))
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control",type=Path)
    parser.add_argument("corrected",type=Path)
    args=parser.parse_args()
    check(args.control,args.corrected)
