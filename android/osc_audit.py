"""Join both World Tour oracle windows to one phone control and renderer build."""
import argparse
import json
from pathlib import Path

from gs_audit import verify
from gs_series import receipt
from ordered_live import verify_gate
from osc_picture import picture
from pilot_manifest import file_hash
from rig_report import records,save_audit
from timing_report import report


def audit(control,road,finish,mode):
    root=control.parent
    base,poses,_,_=records(control)
    if (base["game"]!="toca3" or base["variant"]!="vu-probe" or
            base["observed"]["state"]!="loaded frame 5100" or base["route"]["rtc"]!=1700000000
            or list(poses)!=list(range(5101,6201))):
        raise ValueError("use the fixed control restored at 5100")
    digest=json.loads((finish/"series.json").read_text())["apk"]
    if file_hash(root/"private-controls"/digest[:12]/"toca3-ordered.apk")!=digest:
        raise ValueError("missing archived renderer")
    def wire(path):
        return [(int(f),data) for f,_,data in map(str.split,(path/"rig-polls.txt").read_text().splitlines())]
    def counts(path):
        lines=(path/"timing.log").read_text().splitlines()
        return [report(lines,n,n+100)["vu1_interpreted"] for n in range(5500,6200,100)]
    polls=wire(control)
    if [f for f,_ in polls]!=list(range(5100,6200)) or counts(control)!=[0,32,231,174,59,239,177]:
        raise ValueError("not the original World Tour control")
    result=dict(reference=control.name,apk=digest,mode=mode,route=base["route_id"],
                checkpoint=base["inputs"]["initial_state_sha256"],windows=[])
    for folder,field in ((road,5500),(finish,6199)):
        series=json.loads((folder/"series.json").read_text())
        meta=verify_gate(root,folder,digest,mode,"toca3",road_marking=field==5500)
        path=root/series["reference"]
        rows=records(path)[1]
        if (meta["variant"]!="gs-stream" or meta["route"]!=base["route"] or meta["route_id"]!=base["route_id"]
                or meta["observed"]!=base["observed"] or meta["inputs"]["initial_state_sha256"]!=result["checkpoint"]
                or meta["inputs"]["staged_archives_sha256"]!=base["inputs"]["staged_archives_sha256"]
                or wire(path)!=polls or counts(path)!=counts(control) or rows.keys()!=poses.keys()
                or any(r[4]!=poses[f][4] or r[6:10]!=poses[f][6:10] for f,r in rows.items())):
            raise ValueError(f"{path.name}: different game execution")
        raw=verify(path)
        classified=json.loads((path/"gs-runs.json").read_text())
        if (raw["measured_primitives"]!=classified["kicks"] or
                raw["finish"]["primitives"]-raw["begin"]["primitives"]!=sum(classified["all_picture_bounds"].values())):
            raise ValueError("incomplete GS primitive coverage")
        visible=picture(path,field,control)
        if visible["different_pixels"]: raise ValueError(f"scanout differs at {field}")
        candidate,=[root/name for name,kind,i in series["runs"] if kind=="verify" and i==mode]
        checked=json.loads((candidate/"run.json").read_text())
        summary=receipt((path/"runtime-waits.txt").read_text(errors="replace"),"record")
        data=dict(run=path.name,screen=folder.name,verify=candidate.name,stream=meta["stream"],
                  summary=summary,measured=classified["kicks"],bounds=classified["all_picture_bounds"],
                  gif_sha256=raw["gif_sha256"],visible=visible,coverage=checked["ordered"])
        print(path.name,folder.name,summary,visible,checked["ordered"]["batches"],flush=True)
        result["windows"].append(data)
    save_audit(finish/"osc-audit.json",result)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("control","road","finish"): parser.add_argument(name,type=Path)
    parser.add_argument("--mode",type=int,default=12)
    args=parser.parse_args()
    audit(args.control,args.road,args.finish,args.mode)
