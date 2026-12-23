"""Exercise the bundle linkage check against in-memory changes to each linked decoder."""
import argparse
from pathlib import Path
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
import toca_bundle_arm as arm


def mutations(stage,apk,digest):
    root=stage/"ordered-host"
    program=arm.bodies(root)
    linked=arm.linked(stage,apk,digest,save=False)
    with zipfile.ZipFile(apk) as z:
        native=bytearray(z.read("lib/arm64-v8a/libpilot.so"))
    text=arm.Elf(native).section(".text")
    changes=[]
    for name,(body,rel) in program.items():
        pc=linked["functions"][name]["pc"]
        fixed=[i for i in range(0,len(body),4) if i not in rel]
        for offset in (fixed[0],fixed[len(fixed)//2],fixed[-1]):
            changes.append((pc+offset,0,"fixed"))
        for off,(kind,target,_) in rel.items():
            if target in arm.DATA:
                changes.append((pc+off,29 if kind==311 else 10,"state"))
            if kind in (282,283) and (target in program or not target.startswith(arm.PREFIX)):
                changes.append((pc+off,0,"call"))
    for addr,bit,label in changes:
        i=text.offset+addr-text.addr+bit//8
        native[i]^=1<<(bit%8)
        try:
            arm.compare(native,program)
        except ValueError:
            pass
        else:
            raise ValueError(f"{label} corruption accepted at {addr:#x}")
        finally:
            native[i]^=1<<(bit%8)
    if arm.compare(native,program)!=linked_without_manifest(linked): raise ValueError("control no longer matches")
    proof=arm.linked(stage,apk,digest)
    path=apk.parent/"bundle-mutations-v2.json"
    save_audit(path,dict(linked=proof,apk=digest,changes=changes))
    print(apk.name,proof,len(changes),file_hash(path),flush=True)


def linked_without_manifest(result):
    return {k:v for k,v in result.items() if k not in ("apk","arm")}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("apk",type=Path)
    p.add_argument("digest")
    args=p.parse_args()
    mutations(args.stage,args.apk,args.digest)
