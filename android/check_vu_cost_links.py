"""Challenge all four tables in the joint VU1 diagnostic, including cross-arm swaps."""
import argparse
from pathlib import Path
import struct

from pilot_manifest import file_hash
from rig_report import save_audit
from toca_elf import Elf
import toca_vu_cost as cost


def mutations(data,proof,objects):
    elf=Elf(data)
    tables={}
    edits={}
    for arm,report in proof["linked"].items():
        tables.update(report["tables"])
        obj=Elf((objects[arm][0]/"leaf.o").read_bytes())
        functions=[s for s in obj.symbols(obj.section(".symtab")) if s.info&15==2 and s.section]
        for label,row in report["bodies"].items():
            if label=="fallback":
                fn,=[s for s in functions if s.name==cost.arm.recip.ORIGINAL]
            else:
                fn,=[s for s in functions if "vu1_"+label+"ERN" in s.name]
            source=obj.sections[fn.section]
            reloc={off for off,*_ in obj.relocations(obj.section(".rela"+source.name),source)}
            fixed=next(i for i in range(0,fn.size,4) if fn.addr+i not in reloc)
            sec=elf.section(".text")
            pos=sec.offset+row["pc"]-sec.addr+fixed
            edits[arm+"-"+label]=(pos,bytes([data[pos]^1]),"word")
    if set(tables)!=set(cost.NAMES) or len(set(tables.values()))!=4:
        raise ValueError("unmatched tables")
    keys=[int(t["key"],16) for t in proof["portable"]]
    dyn=elf.section(".rela.dyn")
    offsets={struct.unpack_from("<Q",data,i)[0]:i+16 for i in range(dyn.offset,dyn.offset+dyn.size,24)}
    sec=elf.section(".data.rel.ro")
    for arm,base in tables.items():
        start=sec.offset+base-sec.addr
        rows=list(struct.iter_unpack("<QQQ",data[start:start+68*24]))
        index,=[i for i,(k,_,unit) in enumerate(rows) if k==keys[0] and unit==1]
        pos=start+24*index
        edits[arm+"-key"]=(pos,struct.pack("<Q",keys[1]),"wrong VU keys")
        edits[arm+"-unit"]=(pos+16,b"\0","wrong VU keys")
        for other,addr in tables.items():
            if other==arm: continue
            slot=index*24+8
            src=offsets[addr+slot]
            edits[f"{arm}-from-{other}"]=(offsets[base+slot],data[src:src+8],"wrong reference")
    return edits


def run(stage,key):
    exe,proof=cost.check(stage,key)
    objects,_=cost.arm.sources(stage,key)
    data=exe.read_bytes()
    report={}
    for name,(offset,patch,reason) in mutations(data,proof,objects).items():
        if patch==data[offset:offset+len(patch)]: raise ValueError("unchanged mutation")
        changed=data[:offset]+patch+data[offset+len(patch):]
        try:
            cost.arm.linked(changed,stage,key,objects)
        except ValueError as exc:
            if reason not in str(exc): raise
            report[name]=dict(offset=offset,patch=patch.hex(),reason=str(exc))
        else:
            raise ValueError("accepted "+name)
    if len(report)!=21+6*len(proof["portable"]) or file_hash(exe)!=proof["dispatch"]:
        raise ValueError("incomplete coverage or changed control")
    out=exe.parent/"mutations-v1.json"
    save_audit(out,dict(build=cost.PROOFS[key],tool=file_hash(Path(__file__)),checks=report))
    print(out,file_hash(out),len(report),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    args=p.parse_args()
    for key in cost.PROOFS: run(args.stage,key)
