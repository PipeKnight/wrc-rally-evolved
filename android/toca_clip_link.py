"""Check both VU1 bodies and their call targets in each clip APK and VUC1 executable."""
import argparse
from pathlib import Path
import struct
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from sound_audit import CLIP_APKS
from toca_clip import CLIPS,SRC
from toca_elf import Elf,signed
from toca_leaf_device import build,CLIP_ARM,KEYS
from toca_samples import executable


def bodies(obj,ident,namespace="toca_clip"):
    symbols=obj.symbols(obj.section(".symtab"))
    prefix=f"_ZN{len(namespace)}{namespace}"
    hot=prefix+"20vu1_"+ident+"ERN3ps27Vu0RegsEPh"
    cold=prefix+"L22vu1_"+ident+"_cERN3ps27Vu0RegsEPhRNS0_5vuops5VuDazERj"
    for label,name in ((".text",hot),(".text.unlikely.",cold)):
        section=obj.section(label)
        fn,=[s for s in symbols if s.name==name and s.info&15==2]
        if (obj.sections[fn.section]!=section or fn.addr or not fn.size or fn.size%4 or fn.size>section.size):
            raise ValueError("wrong VU1 body")
        reloc={}
        for off,kind,sym,add in obj.relocations(obj.section(".rela"+label),section):
            if off>=fn.size: continue
            if off%4 or off in reloc: raise ValueError("bad instruction relocation")
            if kind in (282,283):
                if add: raise ValueError("unexpected call offset")
                target=sym.name
                if not target and obj.sections[sym.section].name==".text.unlikely.": target=cold
                reloc[off]=(kind,target)
            else: reloc[off]=None
        yield name,obj.bytes(section)[:fn.size],reloc


def compare(native,program,*,standalone,kick_sites=3):
    elf=Elf(native)
    segment=executable(native)
    section=elf.section(".text")
    text=elf.bytes(section)
    if not segment["lo"]<=section.addr<section.addr+section.size<=segment["hi"]:
        raise ValueError("wrong code section")
    symbols=elf.symbols(elf.section(".symtab" if standalone else ".dynsym"))
    direct={s.addr:s.name for s in symbols if s.info&15==2 and s.addr}
    targets={**direct,**{pc:s.name for pc,s in elf.plt().items()}}
    (hot,_,_),(cold,_,_)=program
    pc,=[s.addr for s in symbols if s.name==hot and s.size==len(program[0][1])]
    result={}
    for label,(name,code,reloc) in zip(("hot","cold"),program,strict=True):
        start=pc-section.addr
        if start<0 or pc%4 or start+len(code)>len(text): raise ValueError("misplaced body")
        jumps=[]
        kicks=[]
        for i in range(0,len(code),4):
            word=text[start+i:start+i+4]
            if i not in reloc:
                if word!=code[i:i+4]: raise ValueError(f"{label}: different instruction at {i:#x}")
            elif reloc[i]:
                kind,target=reloc[i]
                op,=struct.unpack("<I",word)
                dest=pc+i+4*signed(op&0x3ffffff,26)
                if op>>26!=(37 if kind==283 else 5): raise ValueError("wrong branch opcode")
                if target==cold: jumps.append(dest)
                elif targets.get(dest)!=target: raise ValueError(f"unmatched call to {target}")
                if target=="_ZN3ps22vu4kickEij": kicks.append(pc+i)
        if len(kicks)!=kick_sites or len(jumps)!=(name==hot): raise ValueError("wrong kick or cold dispatch count")
        result[label]=dict(pc=pc,checked=len(code)//4-len(reloc),relocations=len(reloc),kicks=kicks)
        if jumps: pc,=jumps
    return dict(segment=segment,**result)


def linked(stage,game):
    key=KEYS[game]
    folder,_,files=build(stage,key,clip=True)
    digest=CLIP_APKS[game]
    root=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android/private-controls"/digest[:12]
    apk=root/(game+"-ordered.apk")
    if file_hash(apk)!=digest: raise ValueError("wrong clip archive")
    with zipfile.ZipFile(apk) as z: native=z.read("lib/arm64-v8a/libpilot.so")
    if native.count(files["leaf.o"].encode())!=1: raise ValueError("wrong VU1 object marker")
    program=list(bodies(Elf((folder/"leaf.o").read_bytes()),CLIPS[key][0]))
    result=dict(apk=digest,arm=CLIP_ARM[key],files=files,
                pilot=compare(native,program,standalone=False),
                differential=compare((folder/"check-leaf").read_bytes(),program,standalone=True))
    path=root/"linked-clip-v1.json"
    save_audit(path,result)
    return file_hash(path)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    args=p.parse_args()
    for game in CLIP_APKS: print(game,linked(args.stage,game))
