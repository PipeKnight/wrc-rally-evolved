"""Reproduce the selected stock EE objects and build matched ARM64 RAM variants."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

from pilot_manifest import file_hash
from rig_report import save_audit
from toca_elf import Elf
import toca_ram as ram


ARCHIVES={"dtm":"6a4663138dba53e34a0bf6b2529289a40c42f4d1bd84beb089374765581bbbaf",
          "osc":"7b6dcdad0a8910bf203ba4ce69d6e3f53ab13ce94597554ba1bbcd931df5d5a8"}
COMMANDS="025735edef8ea6a8174008b0b5f375c67407e52d7b585c4ff490a880feb26199"
TOOLS={"clang++":"a871130d810536f7bb924c8aeaff57c66de27bed9b13d0ccafba25fdcc8bd02d",
       "llvm-objcopy":"31a3cb87fbf7c040aa82e853458cc6dc6dd95526123fc33c88ee8116a0c91c32",
       "llvm-ar":"cbbb7e88fc319eea5e52f8b5bc7cdff8b0a36a38fff70f7ad96e2f2dd6b71f7a"}


def directory(stage,key):
    return stage/"ordered-host"/(key+"-ram-arm-v1")


def function(obj,name):
    fn,=[s for s in obj.symbols(obj.section(".symtab")) if s.name==name and s.section]
    section=obj.sections[fn.section]
    if (fn.info!=18 or fn.addr or fn.size!=section.size or not fn.size or fn.size%4 or not section.flags&4):
        raise ValueError("unmatched EE function")
    rel={}
    for pos,k,s,add in obj.relocations(obj.section(".rela"+section.name),section):
        if pos in rel or pos%4 or pos>=fn.size: raise ValueError("invalid EE relocation")
        rel[pos]=(k,s.name or obj.sections[s.section].name,add)
    return obj.bytes(section),rel


def stats(body,rel):
    calls=Counter(name for k,name,_ in rel.values() if k==283)
    data=Counter(name for k,name,_ in rel.values() if k==311)
    direct={n:v for n,v in calls.items() if re.match(r"_ZN3ps2[345](ld|st)(8|16|32|64|128)E",n)}
    return dict(words=len(body)//4,relocs=len(rel),calls=sum(calls.values()),
                loads=sum(v for n,v in direct.items() if "ld" in n),
                stores=sum(v for n,v in direct.items() if "st" in n),
                ram=data["_ZN3ps25g_ramE"],watch=data["_ZN3ps215g_store_ram_endE"])


def inspect(stock,clone,u):
    s,c=Elf(stock.read_bytes()),Elf(clone.read_bytes())
    entry="_ZN3gen12entries_"+u+"E"
    values,=[v for v in s.symbols(s.section(".symtab")) if v.name==entry]
    if (values.addr or values.size!=8192 or s.sections[values.section].size!=8192 or
            any(v.section and v.name==entry for v in c.symbols(c.section(".symtab")))):
        raise ValueError("unshared EE entry table")
    a,b=[stats(*function(o,ram.symbol(u,label))) for o,label in ((s,"orig"),(c,"ram"))]
    return dict(entries=hashlib.sha256(s.bytes(s.sections[values.section])).hexdigest(),stock=a,ram=b)


def check(stage,key):
    folder=directory(stage,key)
    path=folder/"audit-v1.json"
    meta=json.loads(path.read_bytes())
    proof=ram.inputs(stage,key)
    units=proof["units"]
    expected={"ee_select.o",*(f"{label}_{u}.o" for label in ("orig","ram") for u in units)}
    if (proof!=meta["inputs"] or file_hash(Path(__file__))!=meta["builder"] or
            meta["archive"]!=ARCHIVES[key] or file_hash(stage/("arm64-v8a-"+proof["game"])/"libps2game.a")!=ARCHIVES[key] or
            meta["tools"]!=TOOLS or meta["commands"]!=COMMANDS or set(meta["files"])!=expected or
            set(meta["objects"])!=set(units) or any(file_hash(folder/n)!=h for n,h in meta["files"].items())):
        raise ValueError("different ARM64 EE objects or source")
    sums={k:Counter() for k in ("stock","ram")}
    selector=Elf((folder/"ee_select.o").read_bytes())
    for u in units:
        info=meta["objects"][u]
        body,rel=function(selector,ram.symbol(u))
        if sorted((k,n,a) for k,n,a in rel.values() if k in (282,283))!=[
                (282,ram.symbol(u,label),0) for label in ("ram","orig")]:
            raise ValueError("wrong EE selector tail branches")
        actual=inspect(folder/f"orig_{u}.o",folder/f"ram_{u}.o",u)
        if any(info[k]!=v for k,v in actual.items()): raise ValueError("changed EE assembly")
        for label in sums: sums[label].update(info[label])
    if not (sums["stock"]["stores"]>0 and sums["ram"]["stores"]<sums["stock"]["stores"] and
            sums["ram"]["ram"]>0 and sums["ram"]["watch"]>0):
        raise ValueError("no inline EE store change")
    print(path,file_hash(path),sums,flush=True)
    return meta


def build(stage,key):
    proof=ram.inputs(stage,key)
    game=proof["game"]
    folder=directory(stage,key)
    if folder.exists(): raise FileExistsError(folder)
    archive=stage/("arm64-v8a-"+game)/"libps2game.a"
    commands=stage/"ee-O1-toca2/ee-commands.txt"
    ndk=stage/"android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin"
    if (file_hash(commands)!=COMMANDS or file_hash(archive)!=ARCHIVES[key] or
            any(file_hash(ndk/k)!=v for k,v in TOOLS.items())):
        raise ValueError("wrong archived EE compilation")
    flags=[s.replace("/toca2","/"+game) for s in shlex.split(commands.read_text().splitlines()[0].split(" -MD ")[0])]
    paths=[stage,folder.parent,archive,commands,ram.SRC,*(ndk/k for k in TOOLS),
           Path(flags[2].split("=")[1]),*(Path(s[2:]) for s in flags if s.startswith("-I"))]
    if (flags[0]!=str(ndk/"clang++") or [x for x in flags if x.startswith("-O")]!=["-O3","-O1"] or
            "/mnt/" in str(flags) or any(not p.resolve(strict=True).is_relative_to(Path.home()) for p in paths)):
        raise ValueError("non-native EE flags")
    debug=[f"-fdebug-prefix-map={stage}=/root/ps2-android",f"-fdebug-compilation-dir=/root/ps2-android/arm64-v8a-{game}"]
    # Keep optimization, ABI and FP options identical; omit only debug info in the extra code.
    opts=[x for x in flags if x!="-g"]+["-I"+str(ram.SRC)]
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        work=Path(tmp)
        out=work/"objects"
        out.mkdir()
        def compile_one(u):
            source,stock,info=ram.prepare(work,stage/game,u,archive,ndk/"llvm-ar",ndk/"llvm-objcopy")
            copy=work/f"rebuilt_{u}.o"
            original=work/f"unit_{u}.o"
            subprocess.run([*flags,*debug,"-c",stage/game/f"unit_{u}.cpp","-o",copy],cwd=work,check=True)
            if copy.read_bytes()!=original.read_bytes(): raise ValueError("stock reproduction failed: "+u)
            copy.unlink()
            obj=out/stock.name
            subprocess.run([ndk/"llvm-objcopy","--strip-debug",stock,obj],check=True)
            before,rel=function(Elf(original.read_bytes()),ram.symbol(u))
            after,new=function(Elf(obj.read_bytes()),ram.symbol(u,"orig"))
            mapped={p:(k,ram.symbol(u,"orig") if n==ram.symbol(u) else n,a) for p,(k,n,a) in rel.items()}
            if before!=after or mapped!=new: raise ValueError("changed original EE body: "+u)
            original.unlink()
            stock.unlink()
            candidate=out/f"ram_{u}.o"
            subprocess.run([*opts,"-c",source.name,"-o",candidate],cwd=work,check=True)
            return u,dict(info,**inspect(obj,candidate,u))
        bridge=work/"ee_select.cpp"
        bridge.write_text(ram.selectors(proof["units"]))
        subprocess.run([*opts,"-c",bridge.name,"-o",out/"ee_select.o"],cwd=work,check=True)
        with ThreadPoolExecutor(max_workers=5) as pool:
            objects=dict(pool.map(compile_one,proof["units"]))
        files={p.name:file_hash(p) for p in sorted(out.iterdir())}
        save_audit(out/"audit-v1.json",dict(inputs=proof,builder=file_hash(Path(__file__)),archive=ARCHIVES[key],
                   commands=COMMANDS,tools=TOOLS,flags=flags,selector=file_hash(bridge),objects=objects,files=files))
        out.rename(folder)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=ram.CONFIG)
    p.add_argument("--check",action="store_true")
    args=p.parse_args()
    if not args.check: build(Path.cwd(),args.key)
    check(Path.cwd(),args.key)
