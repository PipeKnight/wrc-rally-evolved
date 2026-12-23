"""Bind the sampled VU1 conversion object to a VUC1 replay and a short serial drive."""
import argparse
import hashlib
import json
from pathlib import Path

from device_slot import phone
from pilot_manifest import file_hash
from profile_frontend import once
import toca_fixed_arm as arm
import toca_leaf_device as leaf


SHADOW={"dtm":"c8a3d9f99dfee05a5895249a755b5d53e069cf05f1c9632cb26d2a80d4756ce4",
        "osc":"ae782050c9b0ed8c7380591edb7efe127269f511385f41ad8052bc440696aabd"}
ARM={"dtm":"36e5e38ce5c77b56291c9741fe483c5885f614591f78fc8a9dfc8a837e517744",
     "osc":"47bf0de0f0be7a40c340c6744cf66733e210c8c549cbc5a6a80d955346e017c2"}
OBJECT={"dtm":"3c79749da16deac30afb517f1c082068e9b911d1adbd68c64e8226bb97bec099",
        "osc":"4d9620b8529f823e8de12489fd6cf0ecb284b66eb93add8d01e4367c6ff7341d"}
LINKED={"dtm":"f5bc81ff61f131a25956c3d18f7b3ca3516ff78bcd6b7c714f5e87c717d727b9",
        "osc":"7a6c48f291e5b48908e4694d3c735324c0fed32ec1d8e00fa6e2be0be46c4e93"}


def build(stage,key):
    prior,archive,_=leaf.build(stage,key)
    opts=json.loads((prior/"audit-v1.json").read_bytes())["flags"]
    arm.shadow(stage,key,SHADOW[key])
    folder=stage/"ordered-host"/f"{key}-fixed-arm-v1"
    proof=folder/"audit-v1.json"
    if file_hash(proof)!=ARM[key]: raise ValueError("unmatched FTOI ARM proof")
    meta=json.loads(proof.read_bytes())
    code,table=arm.fixed.generate(stage,key)
    evidence=arm.evidence(stage,key,opts,SHADOW[key])
    if (any(meta[k]!=v for k,v in evidence.items()) or
            meta["source"]!=hashlib.sha256((code+arm.WRAPPER+table).encode()).hexdigest() or
            meta["files"]["leaf.o"]!=OBJECT[key] or set(meta["files"])!={"leaf.o","check-leaf"} or
            any(file_hash(folder/n)!=h for n,h in meta["files"].items())):
        raise ValueError("changed FTOI object, sources or differential")
    return folder,archive,meta


def link(work,game):
    key=leaf.KEYS[game]
    folder,archive,meta=build(Path.cwd(),key)
    leaf.link_packet(work,key,folder,archive,meta["files"])
    path=work/"Probe.java"
    code=once(path.read_text(),"Invalid TOCA VU1 arm","Invalid TOCA fixed arm")
    path.write_text(once(code,'args.containsKey("tocaUnpack") ||',
                         'args.containsKey("tocaUnpack") || args.containsKey("tocaPath1") ||\n'
                         '                       args.containsKey("tocaGroup") || args.containsKey("tocaHint") ||\n'
                         '                       args.containsKey("tocaRole") || args.containsKey("tocaRam") ||\n'
                         '                       args.containsKey("tocaBundle") ||'))


def counters(game,enabled):
    if type(enabled)!=bool: raise ValueError("invalid FTOI arm")
    key=leaf.KEYS[game]
    return dict(object=OBJECT[key],visits={k:n*enabled for k,(_,_,n) in arm.fixed.PROGRAMS[key].items()})


def receipt(log,game,enabled):
    data=counters(game,enabled)
    tags=("[leaf-object]","[toca-fixed]","[fixed-","[toca-normal]","[normal-","[toca-recip]","[recip-",
          "[toca-position]","[position-","[toca-leaf]","[toca-box]","[toca-esum]","[toca-bundle]")
    lines=[line for line in log.splitlines() if line.startswith(tags)]
    expected=[f'[leaf-object] {data["object"]}',f"[toca-fixed] {int(enabled)}"]
    expected.extend(f"[fixed-program] {k} {n}" for k,n in data["visits"].items())
    if lines!=expected: raise ValueError("wrong FTOI object, visits or mode")
    return data


def inputs(stage,key):
    folder,_,meta=build(stage,key)
    dest,_,cases,proof=leaf.inputs(stage,key)
    out=dest.parent/("fixed-arm-"+ARM[key][:12])
    return out,folder/"check-leaf",cases,dict(proof,arm=ARM[key],files=meta["files"]),meta["portable"]


def audit(stage,key):
    folder,_,cases,proof,expected=inputs(stage,key)
    return leaf.verify_packet(folder,cases.name,proof,cases.parent/"run.json",expected)


def verify(stage,game):
    from sound_audit import FIXED_APKS
    import toca_fixed_link as link
    digest=FIXED_APKS[game]
    path=link.archive(game,digest).parent/"linked-fixed-v1.json"
    if (file_hash(path)!=LINKED[leaf.KEYS[game]] or
            json.loads(path.read_bytes())!=link.linked(stage,game,digest)):
        raise ValueError("unmatched linked FTOI programs")
    return file_hash(path)


def clearance(stage,minute):
    import toca_split
    key=leaf.KEYS[minute.game]
    if minute.grid: raise ValueError("unmatched FTOI route")
    proof=audit(stage,key)
    shadow=arm.shadow(stage,key,SHADOW[key])
    if (shadow["game"]!=minute.game or shadow["geometry"]!=toca_split.clearance(stage,minute) or
            shadow["fast"]["visits"]!=counters(minute.game,True)["visits"]):
        raise ValueError("unmatched FTOI geometry or visits")
    return dict(proof,shadow=SHADOW[key],linked=verify(stage,minute.game))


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
