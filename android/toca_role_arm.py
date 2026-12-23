"""Verify the NDK role checks, shared switch and stock fallbacks in both TOCA pilots."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from toca_box_link import address
from toca_elf import Elf,signed
from toca_role import ENGINE,SRC,generate
from toca_samples import executable


OBJECTS={"queue":"f9163523be6441f48785a9d5762eaaee1432773b72f87d9769cdec306e52b727",
         "vif":"294b24b686a5771948258600488db0aba01bb0e10364a56fdcd02c005f11c353"}
PREFIX="_ZN3ps22gs5queue"
DATA=PREFIX+"11serial_role"
FALLBACK={"__emutls_get_address",PREFIX+"4roleEv",PREFIX+"9vu_activeEv"}
NAME="arm-role-v2"


def build():
    root=Path.cwd()
    base=root/"engine/runtime/src"
    out=root/"ordered-host"
    ndk=root/"android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin"
    prior=out/"arm-unpack-v1.json"
    if file_hash(prior)!="4268821def637c2cab22e95075356285b870d8a3bac3d7570c82fdcba2764178":
        raise ValueError("unverified compile options")
    meta=json.loads(prior.read_bytes())
    cc,*flags=meta["command"][:-4]
    for path in (SRC,base,out,ndk/cc,*(Path(f[2:]) for f in flags if f.startswith("-I"))):
        if not path.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    if subprocess.check_output([ndk/cc,"--version"],text=True).splitlines()[0]!=meta["version"]:
        raise ValueError("changed NDK")
    units={}
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work=Path(tmp)
        generate(base,work)
        for unit,expected in OBJECTS.items():
            path=work/(unit+".cpp")
            obj=work/(path.name+".o")
            subprocess.run([ndk/cc,*flags,"-c",path.name,"-o",obj.name],cwd=work,check=True)
            if file_hash(obj)!=expected: raise ValueError("different serial role code")
            dest=out/(NAME+"-"+obj.name)
            if not dest.exists(): obj.replace(dest)
            if file_hash(dest)!=expected: raise ValueError("different archived object")
            units[unit]=file_hash(path)
    target=out/(NAME+".json")
    save_audit(target,dict(generator=file_hash(SRC/"toca_role.py"),helper=file_hash(SRC/"toca_role.hpp"),
                           prior=file_hash(prior),engine=ENGINE,units=units,objects=OBJECTS))
    print(target,file_hash(target))


def bodies(root):
    found={}
    for unit,digest in OBJECTS.items():
        data=(root/f"{NAME}-{unit}.cpp.o").read_bytes()
        if hashlib.sha256(data).hexdigest()!=digest: raise ValueError("different role object")
        obj=Elf(data)
        for s in obj.symbols(obj.section(".symtab")):
            if not s.section or s.info&15!=2: continue
            sec=obj.sections[s.section]
            table=next((x for x in obj.sections if x.name==".rela"+sec.name),None)
            if not table: continue
            rel={off:(k,sym.name or obj.sections[sym.section].name.removeprefix(".text."),a)
                 for off,k,sym,a in obj.relocations(table,sec)}
            if not any(n.startswith(DATA) for k,n,a in rel.values()) and s.name!=PREFIX+"4Ring5startEm": continue
            if (s.name in found or s.addr or not s.size or s.size%4 or s.size!=sec.size or not sec.flags&4 or
                    any(off%4 or off>=s.size for off in rel)):
                raise ValueError("unmatched role object function")
            found[s.name]=(obj.bytes(sec),rel)
    if len(found)!=16: raise ValueError("incomplete role call sites")
    return found


def locate(text,code,rel):
    """Local VIF1 routines are absent from .dynsym. Require a unique match of all fixed runs."""
    parts=[]
    start=0
    for end in [*sorted(rel),len(code)]:
        if end>start: parts.append((start,code[start:end]))
        start=end+4
    offset,pattern=max(parts,key=lambda p:len(p[1]))
    matches=[]
    i=text.find(pattern)
    while i>=0:
        pos=i-offset
        if (0<=pos<=len(text)-len(code) and not pos%4 and
                all(text[pos+j:pos+j+len(b)]==b for j,b in parts)):
            matches.append(pos)
        i=text.find(pattern,i+1)
    pos,=matches
    return pos


def compare(native,program):
    elf=Elf(native)
    segment=executable(native)
    text=elf.section(".text")
    code=elf.bytes(text)
    bss=elf.section(".bss")
    if not segment["lo"]<=text.addr<text.addr+text.size<=segment["hi"]: raise ValueError("wrong code extent")
    symbols={s.name:s for s in elf.symbols(elf.section(".dynsym")) if s.addr and s.info&15==2}
    stubs=elf.plt()
    pcs={}
    for name,(body,rel) in program.items():
        if name in symbols:
            sym=symbols[name]
            if (elf.sections[sym.section]!=text or sym.size!=len(body) or sym.addr%4 or
                    not text.addr<=sym.addr<=text.addr+text.size-sym.size):
                raise ValueError("wrong role symbol")
            pcs[name]=sym.addr
        else:
            pcs[name]=text.addr+locate(code,body,rel)
    variables={}
    report={}
    for name,(body,rel) in program.items():
        pc=pcs[name]
        pages={}
        branches=accesses=0
        for off in range(0,len(body),4):
            before,=struct.unpack_from("<I",body,off)
            word,=struct.unpack_from("<I",code,pc-text.addr+off)
            if off not in rel:
                if before!=word: raise ValueError(f"{name}: wrong role instruction at {off:#x}")
                continue
            kind,target,add=rel[off]
            if kind in (282,283) and (target in pcs or target in FALLBACK):
                dest=pc+off+4*signed(word&0x3ffffff,26)
                direct=pcs.get(target,symbols[target].addr if target in symbols else None)
                if (add or word>>26!=(37 if kind==283 else 5) or
                        dest!=direct and (dest not in stubs or stubs[dest].name!=target)):
                    raise ValueError("wrong VIF1 or TLS branch")
                branches+=1
            if not target.startswith(DATA): continue
            if add: raise ValueError("unexpected counter addend")
            if kind==275:
                if (word^before)&0x9f00001f: raise ValueError("different role address register")
                pages[target]=(address(word,pc+off,True),word&31)
            else:
                if kind not in (278,286) or (word^before)&~0x3ffc00 or target not in pages:
                    raise ValueError("different role load or store")
                base,reg=pages[target]
                size=1 if kind==278 else 8
                loc=base+size*(word>>10&4095)
                if (reg!=word>>5&31 or not bss.addr<=loc<=bss.addr+bss.size-size or
                        (size==1)!=(target==DATA+"7enabledE") or loc!=variables.setdefault(target,loc)):
                    raise ValueError("different shared switch or counter")
                accesses+=1
        report[name]=dict(pc=pc,fixed=len(body)//4-len(rel),branches=branches,accesses=accesses)
    if (set(variables)!={DATA+k for k in ("7enabledE","4gifsE","5wordsE","9transfersE")} or
            len({v//8 for v in variables.values()})!=4):
        raise ValueError("missing or overlapping role counters")
    return dict(segment=segment,variables=variables,functions=report)


def linked(stage,apk,digest,*,save=True):
    root=stage/"ordered-host"
    if file_hash(apk)!=digest: raise ValueError("different serial role APK")
    with zipfile.ZipFile(apk) as z:
        native=z.read("lib/arm64-v8a/libpilot.so")
        dex=z.read("classes.dex")
    if (b"tocaRole" not in dex or b"Invalid serial role arm" not in dex or native.count(b"[toca-role]")!=1 or
            b"[role-check]" in native or b"[toca-group]" in native):
        raise ValueError("wrong serial role adapter")
    result=dict(apk=digest,arm=file_hash(root/(NAME+".json")),**compare(native,bodies(root)))
    if not save: return result
    path=apk.parent/"linked-role-v2.json"
    save_audit(path,result)
    return file_hash(path)


if __name__=="__main__":
    build()
