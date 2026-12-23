"""Use the tested World Tour VU0 object and register corpus on the phone."""
import argparse
import json
from pathlib import Path

from pilot_manifest import file_hash
from profile_frontend import once
from toca_box import KEY
from toca_box_arm import CALLS,CORPUS,EXPECTED,SHADOW,shadow
from toca_leaf import SRC
import toca_leaf_device as leaf


ARM="bff7381278431a2f8c9334bdeac87061d627d90cec77c2227f4ecfe8088ce4cb"
OBJECT="bf9aa589852d9196d4c28df827927f8e623ffa9015e39f79bb5b536c94654602"


def build(stage):
    _,archive,_=leaf.build(stage,"osc")
    folder=stage/"ordered-host/osc-box-arm-v1"
    proof=folder/"audit-v1.json"
    meta=json.loads(proof.read_bytes())
    if (file_hash(proof)!=ARM or meta["parent"]!=leaf.ARM["osc"] or meta["shadow"]!=SHADOW or
            meta["control"]!=file_hash(stage/archive) or meta["corpus"]!=CORPUS or meta["portable"]!=EXPECTED or
            meta["builder"]!=file_hash(SRC/"toca_box_arm.py") or meta["test"]!=file_hash(SRC/"test_toca_box.cpp") or
            meta["files"]["leaf.o"]!=OBJECT or any(file_hash(folder/k)!=v for k,v in meta["files"].items())):
        raise ValueError("changed VU0 registration, object or differential")
    return folder,archive,meta["files"]


def link(work):
    shadow(Path.cwd())
    leaf.link_packet(work,"osc",*build(Path.cwd()))
    path=work/"Probe.java"
    code=once(path.read_text(),"Invalid TOCA VU1 arm","Invalid TOCA VU0 arm")
    path.write_text(once(code,'args.containsKey("tocaUnpack") ||',
                         'args.containsKey("tocaUnpack") || args.containsKey("tocaPath1") ||'))


def inputs(stage):
    folder,archive,files=build(stage)
    corpus,_=shadow(stage)
    root=SRC.parents[1]/"toca-race-driver-3/local/android"
    reference=root/"run-20261221-063235/run.json"
    prior=json.loads(reference.read_bytes())
    if (prior["game"]!="toca3" or not prior["joint_vu"] or
            prior["inputs"]["staged_archives_sha256"][archive]!=leaf.CONFIG["osc"][3]):
        raise ValueError("wrong reference device or World Tour archive")
    dest=root/"private-controls"/("box-arm-"+ARM[:12])
    proof=dict(arm=ARM,files=files,corpus=CORPUS,shadow=SHADOW,manifest=file_hash(reference))
    return dest,folder/"check-leaf",corpus,proof,reference


def audit(stage):
    folder,_,cases,proof,reference=inputs(stage)
    return leaf.verify_packet(folder,cases.name,proof,reference,EXPECTED)


def counters(game,enabled):
    if game!="toca3" or type(enabled)!=bool: raise ValueError("wrong VU0 arm")
    return dict(object=OBJECT,key=KEY,calls=CALLS if enabled else 0,fallback=0)


def receipt(log,game,enabled):
    data=counters(game,enabled)
    lines=[line for line in log.splitlines() if line.startswith(("[leaf-object]","[toca-box]","[toca-leaf]"))]
    if lines!=[f"[leaf-object] {OBJECT}",f'[toca-box] {int(enabled)} {KEY} {data["calls"]} 0']:
        raise ValueError("wrong VU0 object, program, calls or fallback")
    return data


def host_control(stage,minute):
    from sound_audit import check_vif1
    from toca_frontend import RECEIPTS
    from toca_split import clearance
    if minute.game!="toca3" or minute.grid: raise ValueError("expected World Tour")
    corpus,info=shadow(stage)
    control=stage/"ordered-host/osc-frontend-v1-60s/audit-v1.json"
    base=json.loads(control.read_bytes())
    check_vif1((corpus.parent/"host.log").read_text(errors="replace"),minute.game)
    if (file_hash(control)!=RECEIPTS["osc"] or info["census"]!=RECEIPTS["osc"] or
            info["game"]!=minute.game or info["geometry"]!=clearance(stage,minute) or
            any(info[k]!=base[k] for k in ("game","geometry","starts","unpacks")) or
            any(info["sources"][k]!=base["sources"][k] for k in ("geometry.txt","frontend.txt","spu2.txt","rig-gif.bin"))):
        raise ValueError("different World Tour minute or producer traffic")
    return SHADOW


def clearance(stage,minute):
    from toca_box_link import verify
    host=host_control(stage,minute)
    linked=verify(stage)
    if linked!="9131522cae0c78b93f785ab91242b0abcd287b8c8608fba8077b6a733523b8db":
        raise ValueError("unmatched VU0 linkage")
    return dict(audit(stage),shadow=host,linked=linked)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("--audit",action="store_true")
    p.add_argument("--adb",default="adb")
    p.add_argument("--port",default="5038")
    args=p.parse_args()
    if not args.audit:
        from armsx2_run import connection
        leaf.run_packet(connection(args),*inputs(args.stage)[:4],EXPECTED)
    print(audit(args.stage))
