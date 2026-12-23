"""Inject changes in private copies of both linked affine objects and their original path."""
import argparse
from pathlib import Path
import struct
from unittest.mock import patch
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from sound_audit import POSITION_APKS
from sound_series import load
import toca_position_link as link


def challenge(data,obj,meta,standalone,sizes,expected):
    elf=link.Elf(data)
    refs=link.references(elf,standalone)
    original=refs.at
    edits={}

    def edit(key,section,pc,mask,why):
        sec=elf.section(section)
        if not sec.addr<=pc<sec.addr+sec.size: raise ValueError("outside mutation target")
        edits.setdefault(key,(sec.offset+pc-sec.addr,mask,why))

    def observe(sec,pc,n):
        if sec==".rodata": edit("constant-"+str(n),sec,pc,1,"changed affine constant or table")
        return original(sec,pc,n)

    refs.at=observe
    with patch.object(link,"references",return_value=refs):
        report=link.compare(data,obj,meta,standalone,sizes)
    if report!=expected: raise ValueError("different affine control")
    edit("original",".text",report["original"]+308,1,"changed original transform")
    for fn in obj.symbols(obj.section(".symtab")):
        if fn.info&15!=2 or not fn.name.startswith(("_ZN13toca_position20vu1_","_ZN13toca_positionL22vu1_")):
            continue
        label=fn.name.split("vu1_")[1].split("ERN")[0]
        start=report["bodies"][label]["pc"]
        sec=obj.sections[fn.section]
        offsets=set()
        for pos,kind,s,_ in obj.relocations(obj.section(".rela"+sec.name),sec):
            if not fn.addr<=pos<fn.addr+fn.size: continue
            offsets.add(pos-fn.addr)
            pc=start+pos-fn.addr
            if kind==283 and s.name in (link.KICK,link.EFU,link.ORIGINAL):
                name=label+"-guard" if s.name==link.ORIGINAL else s.name
                edit(name,".text",pc,1,"wrong call to "+s.name)
            elif kind==312: edit("load",".text",pc+1,4,"wrong reference to "+link.VISITS)
            elif kind==311: edit("register",".text",pc,1,"changed page register")
            elif kind==282 and not s.name: edit("sticky",".text",pc+3,128,"changed branch opcode")
        off=next(i for i in range(0,fn.size,4) if i not in offsets)
        edit(label,".text",start+off,1,"changed affine word")
    dyn=elf.section(".rela.dyn")
    for pos in range(0,dyn.size,24):
        slot,=struct.unpack_from("<Q",data,dyn.offset+pos)
        kind,s,add=refs.rel[slot]
        if (kind==1027 and add==refs.defined[link.VISITS].addr if standalone else kind==1025 and s.name==link.VISITS):
            edit("got",".rela.dyn",dyn.addr+pos+16,4,"wrong reference to "+link.VISITS)
        for name,base in report["tables"].items():
            if not base<=slot<base+68*24: continue
            ident,=struct.unpack("<Q",original(".data.rel.ro",slot-8,8))
            if f"{ident:016X}" in meta["inputs"]["selected"]:
                edit(name+"-key",".data.rel.ro",slot-8,1,"wrong VU keys")
                edit(name+"-target",".rela.dyn",dyn.addr+pos+16,4,"wrong reference to ")
    required={"constant-2","constant-8","constant-16","got","load","register","sticky",link.KICK,"original",
              "stock-key","position-key","stock-target","position-target",*report["bodies"]}
    required.update(label+"-guard" for label in report["bodies"])
    if meta["key"]=="osc": required.add(link.EFU)
    if set(edits)!=required: raise ValueError(f"unmatched targets {required^set(edits)}")
    image=bytearray(data)
    results={}
    for name,(offset,mask,why) in edits.items():
        image[offset]^=mask
        try:
            link.compare(image,obj,meta,standalone,sizes)
        except ValueError as exc:
            if not str(exc).startswith(why): raise
            results[name]=dict(offset=offset,mask=mask,reason=str(exc))
        else:
            raise ValueError("accepted mutation "+name)
        finally:
            image[offset]^=mask
    if image!=data: raise ValueError("changed control")
    return results


def run(stage,game,key):
    folder,lib,meta=link.device.build(stage,key)
    sizes=link.stock_sizes(stage/lib,meta)
    obj=link.Elf((folder/"leaf.o").read_bytes())
    digest=POSITION_APKS[game]
    apk=link.archive(game,digest)
    proof=apk.parent/"linked-position-v1.json"
    if file_hash(apk)!=digest or file_hash(proof)!=link.device.LINKED[key]:
        raise ValueError("unverified affine pilot")
    expected=load(proof)
    with zipfile.ZipFile(apk) as z:
        pilot=z.read("lib/arm64-v8a/libpilot.so")
    checks={}
    for label,data in (("differential",(folder/"check-leaf").read_bytes()),("pilot",pilot)):
        checks[label]=challenge(data,obj,meta,label=="differential",sizes,expected[label])
    target=stage/"ordered-host"/f"{key}-position-mutations-v1.json"
    save_audit(target,dict(linked=file_hash(proof),tool=file_hash(Path(__file__)),
                           verifier=file_hash(Path(link.__file__)),checks=checks))
    print(target,file_hash(target),{k:len(v) for k,v in checks.items()})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    args=p.parse_args()
    for game,key in link.device.leaf.KEYS.items(): run(args.stage,game,key)
