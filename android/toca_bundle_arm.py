"""Reproduce the serial NDK decoder; check both the stock and bundled code after linking."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from toca_box_link import address,references
from toca_bundle import generate,sources,SRC,NAMES
from toca_elf import Elf,signed
from toca_role_arm import locate
from toca_samples import executable


NAME="arm-bundle-v2"
OBJECT="b706d2ba34659dc8cd3733e150d1be90ae4620b88ec44b994e24f986588ccf40"
PRIOR="4268821def637c2cab22e95075356285b870d8a3bac3d7570c82fdcba2764178"
PREFIX="_ZN3ps23vif12_GLOBAL__N_1"
RUN=PREFIX+"3runEiPKjmm"
HOT=PREFIX+"7bundledEPKjmm"
WORDS=PREFIX+"10data_wordsEjRKNS1_4UnitE"
EXECUTE=PREFIX+"7executeEijPKjRKNS1_3CtxEPKNS1_4TailE"
STATS="_ZN3ps23vif5statsEv"
DATA={"_ZN11toca_bundle"+str(len(n))+n+"E":n for n in ("enabled",*NAMES)}


def build():
    stage=Path.cwd()
    base=stage/"engine/runtime/src"
    out=stage/"ordered-host"
    ndk=stage/"android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin"
    prior=out/"arm-unpack-v1.json"
    if file_hash(prior)!=PRIOR: raise ValueError("unverified compiler options")
    meta=json.loads(prior.read_bytes())
    cc,*flags=meta["command"]
    for path in (SRC,base,out,ndk/cc,*(Path(f[2:]) for f in flags if f.startswith("-I"))):
        if not path.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    if subprocess.check_output([ndk/cc,"--version"],text=True).splitlines()[0]!=meta["version"]:
        raise ValueError("wrong NDK")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work=Path(tmp)
        unit=generate(base,work)
        subprocess.run([ndk/cc,*flags],cwd=work,check=True)
        obj=work/"vif.cpp.o"
        if file_hash(obj)!=OBJECT: raise ValueError("different bundle object")
        dest=out/(NAME+"-vif.cpp.o")
        if not dest.exists(): obj.replace(dest)
        program=bodies(out)
        report={name:dict(bytes=len(body),relocations=len(rel)) for name,(body,rel) in program.items()}
        target=out/(NAME+".json")
        save_audit(target,dict(prior=PRIOR,sources=sources(base),unit=file_hash(unit),object=OBJECT,functions=report))
        print(target,file_hash(target),report)


def bodies(root):
    data=(root/(NAME+"-vif.cpp.o")).read_bytes()
    if hashlib.sha256(data).hexdigest()!=OBJECT: raise ValueError("unverified VIF1 object")
    obj=Elf(data)
    result={}
    for sym in obj.symbols(obj.section(".symtab")):
        if sym.name not in (RUN,HOT,WORDS,EXECUTE,STATS): continue
        sec=obj.sections[sym.section]
        if (sym.info&15!=2 or not sec.flags&4 or not sym.size or sym.addr or sym.size%4 or
                sym.size!=sec.size or sym.name in result):
            raise ValueError("wrong VIF function")
        table=next((x for x in obj.sections if x.name==".rela"+sec.name),None)
        rel={}
        if table:
            for off,k,s,add in obj.relocations(table,sec):
                if off%4 or off>=sym.size or off in rel: raise ValueError("wrong VIF relocation")
                rel[off]=(k,s.name or obj.sections[s.section].name.removeprefix(".text."),add)
        result[sym.name]=(obj.bytes(sec),rel)
    if set(result)!={RUN,HOT,WORDS,EXECUTE,STATS}: raise ValueError("missing decoder")
    return result


def compare(native,program):
    elf=Elf(native)
    segment=executable(native)
    text=elf.section(".text")
    if not segment["lo"]<=text.addr<text.addr+text.size<=segment["hi"]: raise ValueError("wrong text")
    code=elf.bytes(text)
    refs=references(elf,False)
    stubs=elf.plt()
    pcs={n:text.addr+locate(code,*v) for n,v in program.items()}
    if len(set(pcs.values()))!=5 or refs.defined[STATS].addr!=pcs[STATS]: raise ValueError("aliased VIF code")
    variables={}
    bss=elf.section(".bss")
    for target,label in DATA.items():
        sym=refs.defined[target]
        if (elf.sections[sym.section]!=bss or sym.size!=(1 if label=="enabled" else 8) or sym.addr%sym.size or
                not bss.addr<=sym.addr<=bss.addr+bss.size-sym.size):
            raise ValueError("wrong bundle state")
        variables[label]=sym.addr
    if len({v//8 for v in variables.values()})!=len(DATA): raise ValueError("aliased bundle state")
    result={}
    for name,(body,rel) in program.items():
        pc=pcs[name]
        pages={}
        slots={}
        branches=[]
        for off,(kind,target,add) in sorted(rel.items()):
            before,=struct.unpack_from("<I",body,off)
            word,=struct.unpack_from("<I",code,pc+off-text.addr)
            if kind in (282,283):
                if add or word>>26!=(37 if kind==283 else 5): raise ValueError("wrong branch kind")
                dest=pc+off+4*signed(word&0x3ffffff,26)
                if target in pcs:
                    if dest!=pcs[target]: raise ValueError("wrong local decoder call")
                elif not target.startswith(PREFIX):
                    if not (dest in stubs and stubs[dest].name==target or
                            target in refs.defined and refs.defined[target].addr==dest):
                        raise ValueError("wrong external decoder call: "+target)
                else: continue
                branches.append(target)
            if target not in DATA: continue
            if add: raise ValueError("unexpected counter addend")
            if kind==311 and not (before^word)&0x9f00001f:
                pages[target]=(address(word,pc+off,True),word&31)
            elif kind==312 and not (before^word)&~0x3ffc00 and target in pages:
                page,reg=pages.pop(target)
                slot=page+8*(word>>10&4095)
                if (word>>5)&31!=reg: raise ValueError("wrong counter base")
                refs.pointer(slot,target,1025)
                slots[DATA[target]]=slot
            else: raise ValueError("wrong bundle state access")
        required={"enabled"} if name==RUN else set(NAMES) if name==HOT else set(variables) if name==STATS else set()
        if (pages or set(slots)!=required or name==RUN and branches.count(HOT)!=1 or
                name in (RUN,HOT) and not {EXECUTE,WORDS}<=set(branches)):
            raise ValueError("missing stock fallback or state")
        result[name]=dict(pc=pc,fixed=len(body)//4-len(rel),branches=branches,slots=slots)
    return dict(segment=segment,variables=variables,functions=result)


def linked(stage,apk,digest,*,save=True):
    root=stage/"ordered-host"
    if file_hash(apk)!=digest: raise ValueError("different bundle APK")
    with zipfile.ZipFile(apk) as z:
        native=z.read("lib/arm64-v8a/libpilot.so")
        dex=z.read("classes.dex")
    if (b"tocaBundle" not in dex or b"Invalid serial bundle arm" not in dex or
            native.count(b"[toca-bundle]")!=1 or native.count(OBJECT.encode())!=1 or
            any(t in native for t in (b"[bundle-check]",b"[toca-burst]",b"[toca-unpack]",b"[leaf-object]"))):
        raise ValueError("wrong bundle adapter")
    result=dict(apk=digest,arm=file_hash(root/(NAME+".json")),**compare(native,bodies(root)))
    if not save: return result
    path=apk.parent/"linked-bundle-v2.json"
    save_audit(path,result)
    return file_hash(path)


if __name__=="__main__":
    build()
