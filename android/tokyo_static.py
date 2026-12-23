"""Rebuild only missing Tokyo EE entries that match the original executable on disc."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from pilot_manifest import file_hash
from tokyo import REPOS,ROOT,installed,select


def sources(directory):
    files={p.name:file_hash(p) for p in directory.iterdir() if p.suffix in (".hpp",".cpp")}
    if not {"units.hpp","table.cpp"}<=files.keys(): raise ValueError("Incomplete EE translation")
    return files


def registered(directory,entries):
    """The generator's rejected-seed total also includes its own speculative roots."""
    table=(directory/"table.cpp").read_text()
    units={int(base,16):name for base,name in re.findall(
        r"\{0x([0-9A-Fa-f]+)u, 16384u, &unit_([0-9A-F]+), entries_\2\}",table)}
    if not units or f"register_units(gen::kUnits, {len(units)}u)" not in table:
        raise ValueError("Unexpected EE unit table")
    cache={}
    for pc in entries:
        base=pc&~16383
        if base not in units or pc%4: raise ValueError(f"No unit for {pc:08X}")
        if base not in cache:
            name=units[base]
            source=(directory/f"unit_{name}.cpp").read_text()
            values=source.split(f" entries_{name}[4096] = {{",1)[1].split("};",1)[0]
            cache[base]=list(map(int,re.findall(r"\d+",values)))
        if len(cache[base])!=4096 or not cache[base][(pc-base)//4]:
            raise ValueError(f"Missing generated entry {pc:08X}")
    return len(units)


def seeds(core,folder):
    if folder.resolve().parent!=core.output or not folder.name.startswith("pc-"):
        raise ValueError("Expected this game's private PC replay")
    plan=json.loads((folder/"plan.json").read_text())
    report=json.loads((folder/"result.json").read_text())
    if (plan["core"]!=core.metadata or report["alerts"] or report["exit"]!=0 or
            len(report["stop"])!=1 or report["stop"][0][2]!="frame limit reached" or
            int(report["stop"][0][0])!=plan["limit"]):
        raise ValueError("Wrong selection or incomplete replay")
    entries=set()
    segments=core.code()
    for row in (folder/"entries.txt").read_text().splitlines():
        addr,_,_,_,page,word=row.split()
        pc=int(addr,16)
        base=pc&~16383
        image=(folder/f"ee/{base:08x}-{int(page)}.bin").read_bytes()
        if len(image)!=16384 or int.from_bytes(image[pc-base:pc-base+4],"little")!=int(word,16):
            raise ValueError("EE dispatch image mismatch")
        # Compare all file-backed bytes on each observed page. A changed image
        # needs independent module checks, not a new unconditional main entry.
        owner,=[a for a,data in segments.items() if a<=pc<=a+len(data)-4]
        start=max(owner,base)
        end=min(owner+len(segments[owner]),base+len(image))
        if image[start-base:end-base]!=segments[owner][start-owner:end-owner]:
            raise ValueError(f"{addr}: changed file-backed page; check for overlays")
        entries.add(pc)
    if len(entries)!=report["ee"]["unique"] or not entries: raise ValueError("Incorrect seed count")
    return sorted(entries)


def prepare(core,folder):
    folder=folder.resolve(strict=True)
    entries=seeds(core,folder)
    target=folder/"static"
    target.mkdir(exist_ok=True)
    tools=core.runner.parents[2]/"build/tools"
    manifest=dict(elf=core.metadata["elf_sha256"],tool=file_hash(tools/"eerecomp.exe"),entries=entries)
    (target/"seeds.txt").write_text("".join(f"{pc:08X}\n" for pc in entries))
    env=dict(os.environ,PATH=str(core.runner.parent)+os.pathsep+os.environ["PATH"])
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        translated=Path(tmp)/"generated"
        result=subprocess.run([tools/"eerecomp.exe",core.executable,"--entries",target/"seeds.txt",
                               "--out",translated],cwd=target,env=env,stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT,text=True,errors="replace")
        (target/"generator.log").write_text(result.stdout)
        print(result.stdout[-720:])
        result.check_returncode()
        manifest["sources"]=sources(translated)
        manifest["registered_units"]=registered(translated,entries)
        original=sources(core.generated)
        installed_dir=target/"units"
        installed_dir.mkdir(exist_ok=True)
        if any(f.name not in manifest["sources"] for f in installed_dir.iterdir()):
            raise ValueError("Mixed EE revisions")
        changed=[]
        for name,value in manifest["sources"].items():
            path=installed_dir/name
            if original.get(name)!=value: changed.append(name)
            if path.exists():
                if file_hash(path)!=value: raise ValueError(f"Different cached unit: {name}")
            elif name in changed: (translated/name).replace(path)
            else: path.hardlink_to(core.generated/name)
    (target/"translation.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(core.game,"seeds",len(entries),"files",len(manifest["sources"]),"changed",len(changed))
    return target


def reuse(core,ninja,directory,commands,cc):
    """Require the original compile rule, current dependencies and compatible declarations."""
    old=core.generated
    before=(old/"units.hpp").read_text().splitlines()
    after=(directory/"units.hpp").read_text().splitlines()
    additions=set(after)-set(before)
    if not all(re.fullmatch(r"void unit_[0-9A-F]{4}\(ps2::Cpu &c, std::uint32_t entry, std::uint32_t depth\);"
                            r"|extern const std::uint16_t entries_[0-9A-F]{4}\[\];",s) for s in additions):
        return {}
    if [s for s in after if s not in additions]!=before: return {}
    original=core.runner.parent
    objects=original/"CMakeFiles/ps2game.dir/generated"/old.name
    unchanged={p.name for p in directory.glob("*.cpp") if (old/p.name).exists()
               and file_hash(old/p.name)==file_hash(p)}
    names={Path(v.split(" -c ")[-1]).name for v in commands if v.endswith(".cpp")
           and v.split(" -MD ")[0].split()==cc and "CMakeFiles/ps2game.dir/generated/" in v}
    chosen={str((objects/(s+".obj")).relative_to(original).as_posix()):s for s in unchanged&names}
    if not chosen: return {}
    listing=subprocess.check_output([ninja,"-C",original,"-t","deps",*sorted(chosen)],text=True)
    stamps={}
    valid={}
    for record in listing.strip().split("\n\n"):
        row,*lines=record.splitlines()
        name,_,desc=row.partition(": #deps ")
        if name not in chosen or not desc.endswith("(VALID)"): continue
        obj=original/name
        deps={Path(line.strip()) for line in lines}
        if not {old/chosen[name],old/"units.hpp"}<=deps: continue
        for path in deps:
            if path not in stamps: stamps[path]=path.stat().st_mtime_ns
        if obj.stat().st_mtime_ns>max(stamps[path] for path in deps):
            valid[chosen[name]]=obj
    return valid


def recordings(folder):
    return {f.relative_to(folder).as_posix():file_hash(f) for d in ("vu0","vu1")
            for f in (folder/d).glob("*.bin")}


def extend(core,folder,more):
    """Escapes from generated code can expose new entries in an already known image."""
    roots=[folder,*[p.resolve(strict=True) for p in more]]
    files={}
    keys=set()
    for root in roots:
        if root.parent!=core.output: raise ValueError("Unrelated Tokyo recording")
        plan=json.loads((root/"plan.json").read_text())
        original_zero=(root==folder and core.game=="txrz" and plan.get("identity")==core.metadata["identity"]
                       and plan["command"][:5]==[str(core.runner),str(core.executable),"--disc",str(core.disc),"--pal"])
        if not original_zero and plan.get("core")!=core.metadata:
            raise ValueError("Unrelated Tokyo recording")
        if root!=folder:
            result=json.loads((root/"result.json").read_text())
            if (result["exit"] or result["alerts"] or len(result["stop"])!=1 or
                    result["stop"][0][2]!="frame limit reached" or not result.get("vu_registered")):
                raise ValueError("Use a completed static replay for the next round")
        for name,value in recordings(root).items():
            path=root/name
            if not re.fullmatch(r"vu[01]/[0-9A-F]{16}_[0-9A-F]{4}\.bin",name):
                raise ValueError(f"Bad recording name: {name}")
            key=name.split("_")[0]
            if key in keys:
                if files.get(name)!=value: raise ValueError(f"Ambiguous input: {name}")
                continue
            files[name]=value
            keys.add(key)
    if files==recordings(folder): raise ValueError("No new VU keys")
    manifest=dict(roots=[p.name for p in roots],files=files)
    digest=hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()
    target=folder/("round-"+digest[:12])
    target.mkdir(exist_ok=True)
    inputs=target/"inputs"
    for unit in ("vu0","vu1"): (inputs/unit).mkdir(parents=True,exist_ok=True)
    for name in files:
        if not (inputs/name).exists():
            (inputs/name).hardlink_to(next(root/name for root in roots if (root/name).is_file()))
    if recordings(inputs)!=files: raise ValueError("Changed VU input set")
    (target/"inputs.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print("Combined corpus",target,len(files),flush=True)
    return target


def location(path):
    if re.fullmatch(r"round-[0-9a-f]{12}",path.name):
        return path.parent,path,path/"inputs"
    return path,path/"static",path


def vector_table(folder,tmp):
    text=(tmp/"vu1_table.cpp").read_text()
    rows=re.findall(r"\{0x([0-9A-F]+)ull, vu([01])_\1, ([01])\}",text)
    if (not rows or f"register_programs(gen::kVuPrograms, {len(rows)}u)" not in text or
            any(a!=b for _,a,b in rows) or len(set(rows))!=len(rows)):
        raise ValueError("Unexpected VU registration")
    recorded=recordings(folder)
    registered={f"vu{unit}/{key}" for key,unit,_ in rows}
    missing=[name for name in recorded if name.split("_")[0] not in registered]
    if missing: raise ValueError(f"Unregistered VU keys: {missing}")
    return dict(recorded=recorded,sources={p.name:file_hash(p) for p in tmp.glob("vu1_*.cpp")},
                vu0=sum(unit=="0" for _,unit,_ in rows),vu1=sum(unit=="1" for _,unit,_ in rows))


def vectors(core,target,tmp,*,folder=None):
    if folder is None: folder=target.parent if target.name=="static" else target/"inputs"
    tool=core.runner.parents[2]/"build/tools/vurecomp.exe"
    args=[tool,folder/"vu1",tmp]
    if any((folder/"vu0").glob("*.bin")): args.extend(["--vu0-dir",folder/"vu0"])
    env=dict(os.environ,PATH=str(core.runner.parent)+os.pathsep+os.environ["PATH"])
    result=subprocess.run(args,env=env,check=True,capture_output=True,text=True)
    (target/"vectors.log").write_text(result.stdout+result.stderr)
    table=tmp/"vu1_table.cpp"
    text=table.read_text()
    receipt=dict(generator=file_hash(tool),**vector_table(folder,tmp))
    # Keep counters out of the measured dispatch path. This runner has no live compiler.
    table.write_text(text+'''
#include "ps2/system.hpp"
#include <cstdio>
namespace {
struct TokyoStats {
    ~TokyoStats() {
        std::fprintf(stderr,"[tokyo-vu] interpreted=%llu\\n",
                     (unsigned long long)ps2::vu1_interpreted_calls());
    }
} tokyo_stats;
}
''')
    print("recorded",len(receipt["recorded"]),"VU0",receipt["vu0"],"VU1",receipt["vu1"],flush=True)
    return receipt


def relink(core,target,jobs,vu=False,*,probe=None):
    ninja=ROOT/"wrc-rally-evolved/local/setup/portable/ninja/ninja.exe"
    original=core.runner.parent
    commands=subprocess.check_output([ninja,"-C",original,"-t","commands","ps2run"],text=True).splitlines()
    argv=commands[-1].split(" && ")[1].split()
    cc,=[row.split(" -MD ")[0].split() for row in commands if row.endswith("/table.cpp")]
    if cc[0]!=argv[0] or not cc[0].endswith("clang++.exe") or argv[argv.index("-o")+1]!="ps2run.exe":
        raise ValueError("Unexpected desktop compiler")
    if not {"-O3","-DNDEBUG","-mavx2","-ffp-contract=off","-std=gnu++20"}<=set(cc):
        raise ValueError("Unexpected EE compilation settings")
    # A probe can be nested in a VU extension round. Only the VU inputs
    # live there; the EE seeds and units still belong to the cold recording.
    recording=location(target.parent)[0] if probe else target.parent
    directory=core.generated if core.game=="txrz" else recording/"static/units"
    if directory!=core.generated:
        registered(directory,seeds(core,recording))
    reusable=reuse(core,ninja,directory,commands,cc)
    cc[cc.index("-I"+core.generated.as_posix())]="-I"+str(directory)
    updated=sources(directory)
    print("Verified cached objects",len(reusable),"of",len(updated)-1,flush=True)
    receipt=dict(core=core.metadata,sources=updated,reused={k:file_hash(v) for k,v in reusable.items()},
                 flags=cc[1:],compiler=file_hash(Path(cc[0])))
    env=dict(os.environ,PATH=str(Path(cc[0]).parent)+os.pathsep+os.environ["PATH"])
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        tmp=Path(tmp)
        if vu: receipt["vectors"]=vectors(core,target,tmp,folder=location(target.parent)[2] if probe else None)
        if probe:
            if target.name=="static" or (target/"ps2run.exe").exists():
                raise ValueError("use a fresh diagnostic directory")
            runtime,=[Path(s) for s in argv if s.endswith("/libps2runtime.a")]
            obj,receipt["probe"]=probe(ninja,runtime,tmp,env)
            argv.insert(argv.index(str(runtime.as_posix())),obj)
        def compile_one(name):
            if name in reusable: return reusable[name]
            obj=tmp/(name+".obj")
            source=(tmp if name.startswith("vu1_") else directory)/name
            subprocess.run([*cc,"-c",source,"-o",obj],env=env,cwd=original,check=True)
            return obj
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            objects=list(pool.map(compile_one,sorted(k for k in updated if k.endswith(".cpp"))))
            extra=list(pool.map(compile_one,sorted(receipt.get("vectors",{}).get("sources",{}))))
        archive=Path(tmp)/"libps2game.a"
        rsp=Path(tmp)/"objects.rsp"
        rsp.write_text("\n".join(f'"{p.as_posix()}"' for p in objects))
        subprocess.run([Path(cc[0]).with_name("llvm-ar.exe"),"rcs",archive,"@"+str(rsp)],check=True,env=env)
        i=argv.index("libps2game.a")
        argv[i:i+1]=[*extra,archive]
        argv[argv.index("-o")+1]=str(Path(tmp)/"ps2run.exe")
        argv=[a for a in argv if not str(a).startswith("-Wl,--out-implib,")]
        subprocess.run(argv,cwd=original,check=True,env=env)
        for dll in original.glob("*.dll"):
            path=target/dll.name
            if not path.exists(): path.hardlink_to(dll)
            if not path.samefile(dll): raise ValueError("Different desktop DLL")
        (Path(tmp)/"ps2run.exe").replace(target/"ps2run.exe")
    receipt["runner"]=file_hash(target/"ps2run.exe")
    (target/"build.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print("static runner",receipt["runner"])


def stage(core,tmp,pc):
    source=core.generated
    if pc:
        folder=core.output/pc
        entries=seeds(core,folder)
        receipt=json.loads((folder/"static/translation.json").read_text())
        source=folder/"static/units"
        registered(source,entries)
        if (receipt["entries"]!=entries or receipt["elf"]!=core.metadata["elf_sha256"]
                or sources(source)!=receipt["sources"]):
            raise ValueError("Static translation does not match the observed entries")
    elif core.game!="txrz":
        raise ValueError("Use the observed EE entries for this game")
    metadata=dict(core.metadata,sources=sources(source),coverage=pc or None)
    (tmp/"units").mkdir()
    for name in metadata["sources"]: shutil.copyfile(source/name,tmp/"units"/name)
    shutil.copyfile(core.executable,tmp/"core.elf")
    if sources(tmp/"units")!=metadata["sources"] or (tmp/"core.elf").read_bytes()!=core.executable.read_bytes():
        raise ValueError("Staging mismatch")
    (tmp/"selection.json").write_text(json.dumps(metadata,indent=2)+"\n")
    print(core.game,metadata["slot"],metadata["elf_sha256"],len(metadata["sources"]),"files")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("desktop","stage"))
    parser.add_argument("game",choices=REPOS)
    parser.add_argument("folder",type=Path)
    parser.add_argument("pc",nargs="?",default="")
    parser.add_argument("--jobs",type=int,default=5)
    parser.add_argument("--vu",action="store_true")
    parser.add_argument("--extend",type=Path,nargs="+",help="Include VU entry misses from static replay(s)")
    args=parser.parse_args()
    core=select(args.game,*installed(args.game))
    if args.action=="stage": stage(core,args.folder,args.pc)
    else:
        folder=args.folder.resolve(strict=True)
        if folder.parent!=core.output: raise ValueError("Use the selected game's recording")
        if args.extend:
            if not args.vu: parser.error("--extend requires --vu")
            from tokyo_desktop import static_build
            static_build(core,folder)
            target=extend(core,folder,args.extend)
        elif core.game=="txrz":
            target=folder/"static"
            target.mkdir(exist_ok=True)
        else: target=prepare(core,folder)
        relink(core,target,args.jobs,args.vu)
