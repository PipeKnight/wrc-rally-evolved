"""Reproduce the grouped ARM64 ring and match its publication and waiting paths in the signed APK."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from toca_elf import Elf,signed
from toca_group import QUEUE,SRC,generate
from toca_samples import executable


OBJECT="587aa39c0b60e2d0f06deb65437977fc00a8918c66ca823afe98034d4379b8a9"
PREFIX="_ZN3ps22gs5queue"
NAMES={"post":"4Ring4postENS1_4TypeEjjPKvj","publish":"4Ring7publishEb","space":"4Ring14wait_for_spaceEm",
       "work":"4Ring13wait_for_workEi","begin":"5group5beginEb","flush":"5group5flushEv","end":"5group6finishEv"}


def bodies(data):
    if hashlib.sha256(data).hexdigest()!=OBJECT: raise ValueError("unmatched render ring")
    obj=Elf(data)
    symbols=obj.symbols(obj.section(".symtab"))
    for label,tail in NAMES.items():
        name=PREFIX+tail
        fn,=[s for s in symbols if s.name==name and s.info&15==2]
        sec=obj.sections[fn.section]
        if not fn.size or fn.size%4 or fn.addr or fn.size!=sec.size or not sec.flags&4:
            raise ValueError("incomplete ring body")
        rel={}
        for off,kind,s,add in obj.relocations(obj.section(".rela"+sec.name),sec):
            if off>=fn.size or off%4 or off in rel: raise ValueError("invalid ring relocation")
            rel[off]=(kind,s.name) if kind in (282,283) and s.name.startswith(PREFIX) and not add else None
        yield label,name,obj.bytes(sec),rel


def build():
    root=Path.cwd()
    out=root/"ordered-host"
    base=root/"engine/runtime/src"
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
    command=[cc,*flags,"-c","queue.cpp","-o","queue.cpp.o"]
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work=Path(tmp)
        path=generate(base,work)
        subprocess.run([ndk/cc,*command[1:]],cwd=work,check=True)
        code=(work/"queue.cpp.o").read_bytes()
        asm=subprocess.check_output([ndk/"llvm-objdump","-drC","--no-show-raw-insn","queue.cpp.o"],cwd=work,text=True)
        stats={}
        for label,name,body,rel in bodies(code):
            listing=asm.split("Disassembly of section .text."+name+":")[1].split("\n\nDisassembly")[0]
            stats[label]=dict(words=len(body)//4,relocated=len(rel),stlr=listing.count("\tstlr\t"),
                              ldar=listing.count("\tldar\t"),calls=[s for k,s in filter(None,rel.values())])
            if (label in ("publish","work") and not (stats[label]["stlr"] and stats[label]["ldar"]) or
                    label in ("post","space","flush") and PREFIX+NAMES["publish"] not in stats[label]["calls"] or
                    label=="post" and "=0x4000" not in listing or label=="begin" and "=65536" not in listing):
                raise ValueError("different handoff thresholds, barriers or forced publish")
        artifact=out/"arm-group-v1.o"
        if not artifact.exists(): (work/"queue.cpp.o").replace(artifact)
        if file_hash(artifact)!=OBJECT: raise ValueError("different archived ring")
        target=out/"arm-group-v1.json"
        save_audit(target,dict(command=command,version=meta["version"],queue=QUEUE,unit=file_hash(path),
                               generator=file_hash(SRC/"toca_group.py"),object=OBJECT,functions=stats))
    print(file_hash(target),stats)


def compare(native,code):
    elf=Elf(native)
    segment=executable(native)
    text=elf.section(".text")
    if not segment["lo"]<=text.addr<text.addr+text.size<=segment["hi"]: raise ValueError("wrong ring segment")
    symbols={s.name:s for s in elf.symbols(elf.section(".dynsym")) if s.info&15==2 and s.addr}
    stubs=elf.plt()
    report={}
    for label,name,body,rel in bodies(code):
        fn=symbols[name]
        if (fn.size!=len(body) or fn.addr%4 or elf.sections[fn.section]!=text or
                not text.addr<=fn.addr<=text.addr+text.size-fn.size):
            raise ValueError("unmatched ring function")
        start=text.offset+fn.addr-text.addr
        for i in range(0,fn.size,4):
            ins=native[start+i:start+i+4]
            if i not in rel:
                if ins!=body[i:i+4]: raise ValueError(f"{label}: different instruction at {i:#x}")
            elif rel[i]:
                kind,dest=rel[i]
                word=int.from_bytes(ins,"little")
                pc=fn.addr+i+4*signed(word&0x3ffffff,26)
                if word>>26!=(37 if kind==283 else 5) or not (
                        pc==symbols[dest].addr or pc in stubs and stubs[pc].name==dest):
                    raise ValueError(f"{label}: changed branch to {dest}")
        report[label]=dict(pc=fn.addr,fixed=len(body)//4-len(rel),calls=sum(bool(v) for v in rel.values()))
    return dict(segment=segment,functions=report)


def linked(stage,apk,digest):
    obj=stage/"ordered-host/arm-group-v1.o"
    proof=obj.with_suffix(".json")
    meta=json.loads(proof.read_bytes())
    if (file_hash(apk)!=digest or meta["object"]!=OBJECT or meta["queue"]!=QUEUE or
            meta["generator"]!=file_hash(SRC/"toca_group.py")):
        raise ValueError("wrong grouped APK or generator")
    with zipfile.ZipFile(apk) as z: native=z.read("lib/arm64-v8a/libpilot.so")
    if native.count(b"[toca-group]")!=1: raise ValueError("wrong group marker")
    report=compare(native,obj.read_bytes())
    path=apk.parent/"linked-group-v1.json"
    save_audit(path,dict(apk=digest,arm=file_hash(proof),**report))
    return file_hash(path)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--linked",type=Path,metavar="STAGE")
    args=p.parse_args()
    if args.linked:
        from sound_audit import GROUP_APKS
        for game,digest in GROUP_APKS.items():
            path=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android/private-controls"/digest[:12]
            print(game,linked(args.linked,path/(game+"-ordered.apk"),digest))
    else: build()
