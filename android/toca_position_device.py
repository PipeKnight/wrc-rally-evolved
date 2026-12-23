"""Bind the guarded affine schedules to the device differential and the short steering route."""
import argparse
import hashlib
import json
from pathlib import Path

from device_slot import phone
from pilot_manifest import file_hash
from profile_frontend import once
import toca_leaf_device as leaf
import toca_position_arm as arm


ARM={"dtm":"5e52c49133de6f7db92debd7bd28c8a6c9a9a8f2da57df45c13a90cb742e9fc2",
     "osc":"f8a817091c61f3a041436a1175375888b1d60d1d4bfc6cca42f349384ead74ef"}
OBJECT={"dtm":"0769bf0fb8100b0e1a448b51f16ff1e1c75e219e125f285684c8e764728f0185",
        "osc":"5e40fb89c3c644e8656978b46f63da15137a9e7905339291d6387f834160122a"}
LINKED={"dtm":"03d9de4224f07446f344a4fb869f1ce21f3789eb95822036579e7b881b0145e4",
        "osc":"e6a9abb5749cb0c9d94de40a09877c6385aa7f4add2dfce22996616e33bc86fe"}


def build(stage,key):
    prior,archive,_=leaf.build(stage,key)
    opts=json.loads((prior/"audit-v1.json").read_bytes())["flags"]
    arm.shadow(stage,key)
    folder=stage/"ordered-host"/f"{key}-position-arm-v1"
    proof=folder/"audit-v1.json"
    if file_hash(proof)!=ARM[key]: raise ValueError("unmatched affine ARM proof")
    meta=json.loads(proof.read_bytes())
    code,table=arm.position.generate(stage,key)
    expected=arm.evidence(stage,key,opts,meta["portable"])
    if (any(meta[k]!=v for k,v in expected.items()) or
            meta["source"]!=hashlib.sha256((code+arm.WRAPPER+table).encode()).hexdigest() or
            "-fsanitize=address,undefined" not in meta["sanitizer"] or "-DPS2_VU_NO_DAZ" not in meta["non_daz"] or
            meta["files"]["leaf.o"]!=OBJECT[key] or any(file_hash(folder/n)!=h for n,h in meta["files"].items())):
        raise ValueError("changed affine object, sources or differential")
    return folder,archive,meta


def link(work,game):
    key=leaf.KEYS[game]
    folder,archive,meta=build(Path.cwd(),key)
    leaf.link_packet(work,key,folder,archive,meta["files"])
    path=work/"Probe.java"
    code=once(path.read_text(),"Invalid TOCA VU1 arm","Invalid TOCA position arm")
    path.write_text(once(code,'args.containsKey("tocaUnpack") ||',
                         'args.containsKey("tocaUnpack") || args.containsKey("tocaPath1") ||\n'
                         '                       args.containsKey("tocaGroup") || args.containsKey("tocaHint") ||\n'
                         '                       args.containsKey("tocaRole") || args.containsKey("tocaRam") ||'))


def counters(game,enabled):
    if type(enabled)!=bool: raise ValueError("invalid affine arm")
    key=leaf.KEYS[game]
    return dict(object=OBJECT[key],visits={k:n*enabled for k,(_,_,n) in arm.position.PROGRAMS[key].items()})


def receipt(log,game,enabled):
    data=counters(game,enabled)
    tags=("[leaf-object]","[toca-position]","[position-","[toca-normal]","[normal-",
          "[toca-recip]","[recip-","[toca-leaf]","[toca-box]","[toca-esum]")
    lines=[line for line in log.splitlines() if line.startswith(tags)]
    expected=[f'[leaf-object] {data["object"]}',f"[toca-position] {int(enabled)}"]
    expected.extend(f"[position-program] {k} {n}" for k,n in data["visits"].items())
    if lines!=expected: raise ValueError("wrong affine object, visits or mode")
    return data


def inputs(stage,key):
    folder,_,meta=build(stage,key)
    dest,_,cases,proof=leaf.inputs(stage,key)
    out=dest.parent/("position-arm-"+ARM[key][:12])
    return out,folder/"check-leaf",cases,dict(proof,arm=ARM[key],files=meta["files"]),meta["portable"]


def audit(stage,key):
    folder,_,cases,proof,expected=inputs(stage,key)
    return leaf.verify_packet(folder,cases.name,proof,cases.parent/"run.json",expected)


def clearance(stage,minute):
    from toca_position_link import verify
    import toca_split
    key=leaf.KEYS[minute.game]
    if minute.grid: raise ValueError("unmatched affine route")
    proof=audit(stage,key)
    shadow=arm.shadow(stage,key)
    if (shadow["game"]!=minute.game or shadow["geometry"]!=toca_split.clearance(stage,minute) or
            shadow["fast"]["visits"]!=counters(minute.game,True)["visits"] or
            verify(stage,minute.game)!=LINKED[key]):
        raise ValueError("unmatched affine geometry, visit counts or linkage")
    return dict(proof,shadow=arm.SHADOW[key],linked=LINKED[key])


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
