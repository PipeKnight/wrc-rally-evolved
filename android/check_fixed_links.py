"""Corrupt conversion operands, kick calls, counters and table keys in memory only."""
import argparse
from pathlib import Path
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
import toca_fixed_link as link


def mutate(original,report,obj,meta,standalone,sizes):
    data=bytearray(original)
    elf=link.Elf(data)
    edits={}
    def add(name,section,addr,bit,expected):
        area=elf.section(section)
        if not area.addr<=addr<area.addr+area.size or name in edits: raise ValueError("invalid mutation")
        edits[name]=(area.offset+addr-area.addr+bit//8,1<<(bit%8),expected)
    for label,row in report["bodies"].items():
        # Switch signed to unsigned, and change the fractional shift by one bit.
        if row["plain"]: add(label+"-sign",".text",row["plain"][0],29,"changed FTOI word")
        add(label+"-scale",".text",row["scaled"][0],16,"changed FTOI word")
        add(label+"-kick",".text",row["kicks"][0],0,"wrong FTOI call")
        if row["slots"]: add(label+"-counter",".text",row["slots"][0],10,"wrong reference")
        if row["efu"]: add(label+"-efu",".text",row["efu"][0],0,"wrong FTOI call")
        if row["constants"]: add(label+"-constant",".rodata",row["constants"][0],0,"changed FTOI constant")
    for arm,base in report["tables"].items():
        add(arm+"-key",".data.rel.ro",base,0,"wrong VU keys")
        add(arm+"-unit",".data.rel.ro",base+16,0,"wrong VU keys")
    checks={}
    for name,(offset,mask,expected) in edits.items():
        data[offset]^=mask
        try:
            link.compare(data,obj,meta,standalone,sizes)
        except ValueError as exc:
            if expected not in str(exc): raise
            checks[name]=dict(offset=offset,mask=mask,reason=str(exc))
        else:
            raise ValueError("accepted corruption: "+name)
        finally:
            data[offset]^=mask
    if data!=original or link.compare(data,obj,meta,standalone,sizes)!=report:
        raise ValueError("changed original FTOI report")
    return checks


def run(stage,game,digest):
    import toca_fixed_device as device
    key=device.leaf.KEYS[game]
    apk=link.archive(game,digest)
    report=link.linked(stage,game,digest,save=True)
    folder,lib,meta=device.build(stage,key)
    obj=link.Elf((folder/"leaf.o").read_bytes())
    sizes=link.stock_sizes(stage/lib,meta)
    with zipfile.ZipFile(apk) as z:
        native=z.read("lib/arm64-v8a/libpilot.so")
    checks={}
    for arm,data in (("differential",(folder/"check-leaf").read_bytes()),("pilot",native)):
        checks[arm]=mutate(data,report[arm],obj,meta,arm=="differential",sizes)
        bodies=list(report[arm]["bodies"].values())
        print(game,arm,len(checks[arm]),sum(r["words"] for r in bodies),
              {k:sum(len(r[k]) for r in bodies) for k in ("plain","scaled","kicks","efu")},flush=True)
    linked=file_hash(apk.parent/"linked-fixed-v1.json")
    target=apk.parent/"fixed-mutations-v1.json"
    save_audit(target,dict(apk=digest,linked=linked,tool=file_hash(Path(__file__)),checks=checks))
    print(game,linked,file_hash(target),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("game",choices=("toca2","toca3"))
    p.add_argument("digest")
    args=p.parse_args()
    run(args.stage,args.game,args.digest)
