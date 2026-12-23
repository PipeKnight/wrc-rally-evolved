"""Exercise the reciprocal linkage verifier on in-memory copies of the four private ELFs."""
import argparse
from pathlib import Path
import struct
from unittest.mock import patch
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from sound_audit import RECIP_APKS
from sound_series import load
import toca_recip_link as link


def challenge(data,obj,meta,standalone,sizes,expected):
    elf=link.Elf(data)
    refs=link.references(elf,standalone)
    read=refs.at
    constants={}
    def observe(sec,pc,n):
        if sec==".rodata": constants.setdefault(n,pc)
        return read(sec,pc,n)
    refs.at=observe
    with patch.object(link,"references",return_value=refs):
        report=link.compare(data,obj,meta,standalone,sizes)
    if report!=expected: raise ValueError("unmatched linkage control")
    edits={}
    def change(label,section,pc,mask,why):
        sec=elf.section(section)
        if not sec.addr<=pc<sec.addr+sec.size: raise ValueError("mutation outside section")
        edits.setdefault(label,(sec.offset+pc-sec.addr,mask,why))

    for n,pc in constants.items():
        change(f"constant-{n}",".rodata",pc,1,"different VU constant or table")
    for fn in obj.symbols(obj.section(".symtab")):
        if not fn.name.startswith("_ZN10toca_recip20vu1_") or not fn.size: continue
        start=refs.defined[fn.name].addr
        section=obj.sections[fn.section]
        for pos,kind,s,_ in obj.relocations(obj.section(".rela"+section.name),section):
            if not fn.addr<=pos<fn.addr+fn.size: continue
            pc=start+pos-fn.addr
            if kind in (282,283) and s.name in (link.ORIGINAL,link.KICK):
                change("guard" if s.name==link.ORIGINAL else "kick",".text",pc,1,"wrong call to "+s.name)
            if kind==312:
                change("counter-load",".text",pc+1,4,"wrong reference to "+link.VISITS)

    # Standalone uses RELATIVE with an explicit target addend; the pilot uses
    # dynamic symbol relocations with a zero addend. Offset the target in both.
    rel=elf.section(".rela.dyn")
    for pos in range(0,rel.size,24):
        slot,=struct.unpack_from("<Q",data,rel.offset+pos)
        for name,base in report["tables"].items():
            if not base<=slot<base+68*24: continue
            key,=struct.unpack("<Q",read(".data.rel.ro",slot-8,8))
            if f"{key:016X}" in meta["inputs"]["selected"]:
                change(name+"-pointer",".rela.dyn",rel.addr+pos+16,4,"wrong reference to ")
        for name in (link.FALLBACK,link.VISITS):
            kind,s,add=refs.rel[slot]
            if (kind==1027 and add==refs.defined[name].addr if standalone else kind==1025 and s.name==name):
                change("got-"+name,".rela.dyn",rel.addr+pos+16,4,"wrong reference to "+name)
    if not {"guard","kick","counter-load","got-"+link.VISITS,"got-"+link.FALLBACK,
            "stock-pointer","recip-pointer","constant-16","constant-2"}<=edits.keys():
        raise ValueError(f"missing target {list(edits)}")
    failures={}
    image=bytearray(data)
    for label,(off,mask,why) in edits.items():
        image[off]^=mask
        try:
            link.compare(image,obj,meta,standalone,sizes)
        except ValueError as exc:
            if not str(exc).startswith(why): raise
            failures[label]=dict(offset=off,mask=mask,reason=str(exc))
        else:
            raise ValueError("accepted changed "+label)
        finally:
            image[off]^=mask
    if image!=data: raise ValueError("lost control image")
    return failures


def run(stage,game,key):
    folder,archive,meta=link.device.build(stage,key)
    sizes=link.stock_sizes(stage/archive,meta)
    obj=link.Elf((folder/"leaf.o").read_bytes())
    digest=RECIP_APKS[game]
    root=link.device.recip.SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android/private-controls"/digest[:12]
    apk=root/(game+"-ordered.apk")
    proof=root/"linked-recip-v1.json"
    if file_hash(apk)!=digest or file_hash(proof)!=link.device.LINKED[key]:
        raise ValueError("different pilot or linkage receipt")
    expected=load(proof)
    with zipfile.ZipFile(apk) as z:
        pilot=z.read("lib/arm64-v8a/libpilot.so")
    checks={}
    for label,data in (("differential",(folder/"check-leaf").read_bytes()),("pilot",pilot)):
        checks[label]=challenge(data,obj,meta,label=="differential",sizes,expected[label])
    target=stage/"ordered-host"/f"{key}-recip-mutations-v1.json"
    save_audit(target,dict(linked=file_hash(proof),tool=file_hash(Path(__file__)),
                           verifier=file_hash(Path(link.__file__)),checks=checks))
    print(target,file_hash(target),{k:len(v) for k,v in checks.items()})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    args=p.parse_args()
    for game,key in link.device.leaf.KEYS.items(): run(args.stage,game,key)
