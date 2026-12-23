"""Use the same guarded reciprocal object in the Android VUC1 test and the serial comparison."""
import argparse
import hashlib
import json
from pathlib import Path

from device_slot import phone
from pilot_manifest import file_hash
from profile_frontend import once
import toca_leaf_device as leaf
import toca_recip as recip
import toca_recip_arm as arm


SHADOW={"dtm":"363d05281884448ff391a88d68e4b0c3dcc9cac19385dadb0ce0aa02894a4add",
        "osc":"06dc23d1b6d3d40f9832530ac5eeaa295fced6004907aaf64f8e326563dbd064"}
ARM={"dtm":"08fa813c8477d8377e947d31b80142fb9edc05250c158d000a581fbf2ec3e143",
     "osc":"39d9e96c7308e0542e5922cd3f75f09ed51e17206a4ff643d9fbb8fb9faad00d"}
OBJECT={"dtm":"8658d75fdfc2315facf23dc4a735e31ecd00b569eb9e66d6676959d452bd6326",
        "osc":"8cdc2d17dc17a073e9edd33852c580bb0965b9a5e391d1130e07be318db87ae4"}
LINKED={"dtm":"2e3a0a591adaac55ca7411e4f84f3076c3055e4064e02fb9cefd67eeffc70f6a",
        "osc":"36f638c5ecd3bfd1c17d590f414ec7d3bf3934f445d57198be295901422cd788"}


def build(stage,key):
    _,archive,_=leaf.build(stage,key)
    arm.shadow(stage,key,SHADOW[key])
    folder=stage/"ordered-host"/f"{key}-recip-arm-v1"
    proof=folder/"audit-v1.json"
    if file_hash(proof)!=ARM[key]: raise ValueError("unmatched reciprocal ARM proof")
    meta=json.loads(proof.read_bytes())
    code,table=recip.generate(stage,key)
    if (meta["key"]!=key or meta["shadow"]!=SHADOW[key] or meta["parent"]!=leaf.ARM[key] or
            meta["control"]!=file_hash(stage/archive) or meta["corpus"]!=leaf.CONFIG[key][4] or
            meta["builder"]!=file_hash(recip.SRC/"toca_recip_arm.py") or meta["inputs"]!=recip.inputs(stage,key) or
            meta["test"]!=file_hash(recip.SRC/"test_toca_recip.cpp") or
            meta["targets"]!=hashlib.sha256(arm.targets(key).encode()).hexdigest() or
            meta["source"]!=hashlib.sha256((code+arm.WRAPPER+table).encode()).hexdigest() or
            meta["sanitized"]!=file_hash(folder.parent/f"{key}-recip-sanitized-v1.json") or
            meta["portable"]!=arm.checked_lines(key,meta["portable"]) or meta["files"]["leaf.o"]!=OBJECT[key] or
            any(file_hash(folder/k)!=sha for k,sha in meta["files"].items())):
        raise ValueError("changed reciprocal object, corpus or sources")
    return folder,archive,meta


def link(work,game):
    key=leaf.KEYS[game]
    folder,archive,meta=build(Path.cwd(),key)
    leaf.link_packet(work,key,folder,archive,meta["files"])
    path=work/"Probe.java"
    code=once(path.read_text(),"Invalid TOCA VU1 arm","Invalid TOCA reciprocal arm")
    path.write_text(once(code,'args.containsKey("tocaUnpack") ||',
                         'args.containsKey("tocaUnpack") || args.containsKey("tocaPath1") ||\n'
                         '                       args.containsKey("tocaGroup") || args.containsKey("tocaHint") ||\n'
                         '                       args.containsKey("tocaRole") || args.containsKey("tocaRam") ||'))


def counters(game,enabled):
    if type(enabled)!=bool: raise ValueError("invalid reciprocal arm")
    key=leaf.KEYS[game]
    return dict(object=OBJECT[key],visits={k:n*enabled for k,(_,_,n) in recip.PROGRAMS[key].items()},fallback=0)


def receipt(log,game,enabled):
    data=counters(game,enabled)
    tags=("[leaf-object]","[toca-recip]","[recip-program]","[recip-check]","[toca-leaf]","[toca-box]","[toca-esum]")
    lines=[line for line in log.splitlines() if line.startswith(tags)]
    expected=[f'[leaf-object] {data["object"]}',f"[toca-recip] {int(enabled)} 0"]
    expected.extend(f"[recip-program] {k} {n}" for k,n in data["visits"].items())
    if lines!=expected: raise ValueError("wrong reciprocal object, visits or fallback")
    return data


def inputs(stage,key):
    folder,archive,meta=build(stage,key)
    game,stamp,_,control,corpus,_=leaf.CONFIG[key]
    root=recip.SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android"
    source=root/("run-20261221-"+stamp)
    reference=source/"run.json"
    data=json.loads(reference.read_bytes())
    if (data["game"]!=game or data.get("joint_vu",False)!=(key=="osc") or
            data["inputs"]["staged_archives_sha256"][archive]!=control or
            data["vu_probe"]["vu-cases.bin"]!=corpus or file_hash(source/"vu-cases.bin")!=corpus):
        raise ValueError("unmatched mobile VUC1 file")
    dest=root/"private-controls"/("recip-arm-"+ARM[key][:12])
    proof=dict(arm=ARM[key],files=meta["files"],corpus=corpus,manifest=file_hash(reference))
    return dest,folder/"check-leaf",source/"vu-cases.bin",proof,meta["portable"]


def audit(stage,key):
    folder,_,cases,proof,expected=inputs(stage,key)
    return leaf.verify_packet(folder,cases.name,proof,cases.parent/"run.json",expected)


def clearance(stage,minute):
    from toca_recip_link import verify
    import toca_split
    key=leaf.KEYS[minute.game]
    if minute.grid: raise ValueError("unmatched reciprocal route")
    proof=audit(stage,key)
    shadow=arm.shadow(stage,key,SHADOW[key])
    if (shadow["game"]!=minute.game or shadow["geometry"]!=toca_split.clearance(stage,minute) or
            shadow["fast"]["visits"]!=counters(minute.game,True)["visits"] or shadow["fast"]["fallback"] or
            verify(stage,minute.game)!=LINKED[key]):
        raise ValueError("unmatched reciprocal geometry, visit counts or linkage")
    return dict(proof,shadow=SHADOW[key],linked=LINKED[key])


@phone()
def replay(args):
    from armsx2_run import connection
    adb=connection(args)
    for key in args.keys:
        leaf.run_packet(adb,*inputs(args.stage,key))
        print(key,audit(args.stage,key),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("keys",nargs="+",choices=ARM)
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("--audit",action="store_true")
    p.add_argument("--port",default="5038")
    p.add_argument("--adb",default="adb")
    args=p.parse_args()
    if args.audit:
        for key in args.keys: print(key,audit(args.stage,key))
    else: replay(args)
