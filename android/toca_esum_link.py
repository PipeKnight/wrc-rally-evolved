"""Verify the World Tour ESUM bodies, constants and both 68-entry dispatch tables."""
import argparse
from pathlib import Path
import struct
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from toca_box_link import address,references,registrations
from toca_clip_link import bodies,compare as code_check
from toca_elf import Elf
from toca_esum import KEY,SRC
from toca_leaf_device import build,ESUM_ARM


def compare(native,obj,*,standalone):
    program=list(bodies(obj,KEY,"toca_esum"))
    result=code_check(native,program,standalone=standalone,kick_sites=1)
    refs=references(Elf(native),standalone)
    hot=program[0][0]
    stock=hot.replace("9toca_esum","10mobile_gen")
    result["tables"]=registrations(refs,obj,hot,stock,"esum")
    if refs.defined[hot].addr==refs.defined[stock].addr or refs.defined[stock].size!=4575*4:
        raise ValueError("wrong ESUM control")
    counters={}
    for (label,section,loads),(_,code,reloc) in zip(
            (("hot",".text",15),("cold",".text.unlikely.",26)),program,strict=True):
        pc=result[label]["pc"]
        linked=refs.at(".text",pc,len(code))
        raw=obj.section(section)
        pages={}
        unused=set()
        constants=[]
        for off,kind,s,add in obj.relocations(obj.section(".rela"+section),raw):
            if off>=len(code) or reloc[off]: continue  # CALL26/JUMP26 already checked.
            before,=struct.unpack_from("<I",code,off)
            after,=struct.unpack_from("<I",linked,off)
            ref=(s,add)
            if kind in (275,311):
                if (before^after)&0x9f00001f or ref in pages: raise ValueError("changed ESUM page load")
                pages[ref]=(address(after,pc+off,True),after&31,kind)
                unused.add(ref)
                continue
            if kind not in (299,312) or (before^after)&~0x3ffc00 or ref not in pages:
                raise ValueError("unexpected ESUM data relocation")
            page,reg,page_kind=pages[ref]
            if reg!=(after>>5&31) or (page_kind,kind) not in ((275,299),(311,312)):
                raise ValueError("changed ESUM load base")
            unused.discard(ref)  # A single page load can feed several vector loads.
            loc=page+(after>>10&4095)*(8 if kind==312 else 16)
            if kind==312:
                if label!="hot" or s.name in counters or add or refs.defined[s.name].size!=8:
                    raise ValueError("unexpected ESUM counter")
                refs.at(".got",loc,8)
                refs.pointer(loc,s.name,1025)
                counters[s.name]=loc
            else:
                if (obj.sections[s.section].name!=".rodata.cst16" or add%16 or
                        refs.at(".rodata",loc,16)!=obj.bytes(obj.sections[s.section])[add:add+16]):
                    raise ValueError("changed ESUM vector constant")
                constants.append(loc)
        if unused or len(constants)!=loads: raise ValueError("incomplete ESUM data references")
        result[label]["constants"]=constants
    if set(counters)!={"_ZN9toca_esum5callsE","_ZN9toca_esum8fallbackE"}:
        raise ValueError("missing ESUM counters")
    return dict(result,counters=counters)


def linked(stage,apk,*,save=True):
    from sound_audit import ESUM_APKS
    folder,_,files=build(stage,"osc",esum=True)
    digest=ESUM_APKS["toca3"]
    if file_hash(apk)!=digest: raise ValueError("wrong World Tour ESUM APK")
    with zipfile.ZipFile(apk) as z:
        native=z.read("lib/arm64-v8a/libpilot.so")
        dex=z.read("classes.dex")
    if (native.count(files["leaf.o"].encode())!=1 or b"[toca-leaf]" not in native or
            b"tocaLeaf" not in dex or b"Invalid World Tour ESUM arm" not in dex):
        raise ValueError("wrong ESUM object or selector")
    obj=Elf((folder/"leaf.o").read_bytes())
    report=dict(apk=digest,arm=ESUM_ARM["osc"],files=files,pilot=compare(native,obj,standalone=False),
                differential=compare((folder/"check-leaf").read_bytes(),obj,standalone=True))
    if not save: return report
    path=apk.parent/"linked-esum-v1.json"
    save_audit(path,report)
    return file_hash(path)


def verify(stage):
    from sound_audit import ESUM_APKS
    folder=SRC.parents[1]/"toca-race-driver-3/local/android/private-controls"/ESUM_APKS["toca3"][:12]
    digest=linked(stage,folder/"toca3-ordered.apk")
    if digest!="d6b88825316f6a31ea36dabcbaeb711c0159a6e4102cea0cf2c97c38770200b4":
        raise ValueError("unmatched ESUM linkage")
    return digest


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    print(verify(p.parse_args().stage))
