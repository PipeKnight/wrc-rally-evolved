"""Use the independently validated v2 cleanup object for VUC1 and both serial arms."""
import argparse
import hashlib
import json
from pathlib import Path

from device_slot import phone
from pilot_manifest import file_hash
from profile_frontend import once
import toca_leaf_device as leaf
import toca_mask as mask
import toca_normal_arm as arm


SHADOW={"dtm":"56b4519c1563547aa1cade61f3306d1056967296d3cc722fa1a0055f5b5589f7",
        "osc":"265334f764f18f4f996a9b9afe8f31ea020b98189dd99b227805c62097826cf0"}
ARM={"dtm":"7ccec1fc68f103f562abf5bb5f513ab5a589aaa468e6050167e767752ef98bbe",
     "osc":"c3fcf76c2f281ab88502792312c56f604dcf8e76290506f3e07675121c1f80cc"}
OBJECT={"dtm":"e41db72411cd8e45a3db39315afd753abc77f6b3a9efdb65d3394c7b7e5ba768",
        "osc":"5d8341de85416308d8b5e148aa2b348cce8474775300ea6ffc8a9e0d97cbf70f"}
LINKED={"dtm":"1bec50de843043746d0aa8585f9da22bd775076eb65c2379bb88a98910492f8e",
        "osc":"25e8707e76c638400d0bb821b5bb36013c780076c15f30d38619e02ded4feec0"}


def build(stage,key):
    _,archive,_=leaf.build(stage,key)
    arm.shadow(stage,key,SHADOW[key])
    folder=stage/"ordered-host"/f"{key}-normal-arm-v2"
    proof=folder/"audit-v1.json"
    if file_hash(proof)!=ARM[key]: raise ValueError("unmatched cleanup ARM proof")
    meta=json.loads(proof.read_bytes())
    code,table=mask.generate(stage,key)
    fixtures={k:hashlib.sha256(v.encode()).hexdigest() for k,v in arm.fixtures(key).items()}
    if (meta["key"]!=key or meta["parent"]!=leaf.ARM[key] or meta["shadow"]!=SHADOW[key] or
            meta["control"]!=file_hash(stage/archive) or meta["corpus"]!=leaf.CONFIG[key][4] or
            meta["inputs"]!=mask.inputs(stage,key) or meta["fixtures"]!=fixtures or
            meta["builder"]!=file_hash(arm.SRC/"toca_normal_arm.py") or
            meta["test"]!=file_hash(arm.SRC/"test_toca_normal.cpp") or
            meta["source"]!=hashlib.sha256((code+arm.WRAPPER+table).encode()).hexdigest() or
            meta["sanitized"]!=file_hash(folder.parent/f"{key}-normal-sanitized-v2.json") or
            meta["portable"]!=arm.expected(key) or meta["sweep"]!=arm.SWEEP or
            meta["files"]["leaf.o"]!=OBJECT[key] or any(file_hash(folder/n)!=h for n,h in meta["files"].items())):
        raise ValueError("changed cleanup object, sources or differential")
    return folder,archive,meta


def link(work,game):
    key=leaf.KEYS[game]
    folder,archive,meta=build(Path.cwd(),key)
    leaf.link_packet(work,key,folder,archive,meta["files"])
    path=work/"Probe.java"
    code=once(path.read_text(),"Invalid TOCA VU1 arm","Invalid TOCA cleanup arm")
    path.write_text(once(code,'args.containsKey("tocaUnpack") ||',
                         'args.containsKey("tocaUnpack") || args.containsKey("tocaPath1") ||\n'
                         '                       args.containsKey("tocaGroup") || args.containsKey("tocaHint") ||\n'
                         '                       args.containsKey("tocaRole") || args.containsKey("tocaRam") ||'))


def counters(game,enabled):
    if type(enabled)!=bool: raise ValueError("invalid cleanup arm")
    key=leaf.KEYS[game]
    return dict(object=OBJECT[key],visits={k:n*enabled for k,(_,_,n) in mask.base.PROGRAMS[key].items()})


def receipt(log,game,enabled):
    data=counters(game,enabled)
    tags=("[leaf-object]","[toca-normal]","[normal-program]","[normal-check]","[toca-recip]",
          "[recip-program]","[recip-check]","[toca-leaf]","[toca-box]","[toca-esum]")
    lines=[line for line in log.splitlines() if line.startswith(tags)]
    expected=[f'[leaf-object] {data["object"]}',f"[toca-normal] {int(enabled)}"]
    expected.extend(f"[normal-program] {k} {n}" for k,n in data["visits"].items())
    if lines!=expected: raise ValueError("wrong cleanup object, visits or mode")
    return data


def inputs(stage,key):
    folder,_,meta=build(stage,key)
    # Reuse the stock VUC1 manifest, device identity and joint archive checks.
    dest,_,cases,proof=leaf.inputs(stage,key)
    out=dest.parent/("normal-arm-"+ARM[key][:12])
    return out,folder/"check-leaf",cases,dict(proof,arm=ARM[key],files=meta["files"]),meta["portable"]


def audit(stage,key):
    folder,_,cases,proof,expected=inputs(stage,key)
    return leaf.verify_packet(folder,cases.name,proof,cases.parent/"run.json",expected)


def clearance(stage,minute):
    from toca_normal_link import verify
    import toca_split
    key=leaf.KEYS[minute.game]
    if minute.grid: raise ValueError("unmatched cleanup route")
    proof=audit(stage,key)
    shadow=arm.shadow(stage,key,SHADOW[key])
    if (shadow["game"]!=minute.game or shadow["geometry"]!=toca_split.clearance(stage,minute) or
            shadow["fast"]["visits"]!=counters(minute.game,True)["visits"] or
            verify(stage,minute.game)!=LINKED[key]):
        raise ValueError("unmatched cleanup geometry, visit counts or linkage")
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
