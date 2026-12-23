"""Link the existing serial objects together, renaming only their two public wrappers."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
from toca_dispatch_arm import payload
from toca_elf import Elf
from toca_leaf_arm import ROOT,BUILD,CONFIG,NDK,SRC
import toca_mask
import toca_normal_link as normal
import toca_position_link as position
import toca_recip_link as recip
from toca_recip_arm import CASES,targets


ARMS={"normal":("norm",normal,toca_mask),"recip":("quot",recip,recip.device.recip),
      "position":("affn",position,position.device.arm.position)}
WRAPPERS=("_Z16register_leaf_vuv","_Z16toca_leaf_reportb")
DRIVER=SRC/"toca_vu_cost.cpp"


def fixtures(key):
    head=normal.device.arm.fixtures(key)["vu_case.hpp"]
    head=once(head,"normal: %s","cost: %s")
    head=once(head,"tables[2];","tables[4];")
    head=once(head,"void kick(int unit,U dest){","""}
static bool timed=false;
static Key timed_kicks=0;
namespace ps2::vu {
void kick(int unit,U dest){
    if(timed){ ++timed_kicks; return; }""")
    head=once(head,"compare(const Case& input)","compare(const Case& input,unsigned candidate)")
    head=once(head,"for(arm=0;arm<2;++arm){","for(unsigned i=0;i<2;++i){\n        arm=i?candidate:0;")
    head=once(head,"current=&result[arm];","current=&result[i];")
    return {"cost_cases.hpp":head,"targets.hpp":targets(key)}


def rename(source,destination,label):
    names={s:s.replace("leaf",label) for s in WRAPPERS}
    subprocess.run([NDK/"llvm-objcopy",*["--redefine-sym="+s+"="+t for s,t in names.items()],
                    source,destination],check=True)
    def symbols(path):
        obj=Elf(path.read_bytes())
        return obj.symbols(obj.section(".symtab"))
    before=symbols(source)
    if (any(sum(s.name==n and s.info==18 and bool(s.section) for s in before)!=1 for n in names)
            or symbols(destination)!=[s._replace(name=names.get(s.name,s.name)) for s in before]
            or payload(source)!=payload(destination)):
        raise ValueError("wrapper rename changed symbols, code, COMDATs or relocations")


def linked(data,stage,key,objects):
    """Present a private symbol-name view to each unmodified single-arm verifier."""
    elf=Elf(data)
    strings=elf.section(".strtab")
    if strings.flags&2: raise ValueError("loadable symbol strings")
    names=elf.bytes(strings)
    symbols=elf.symbols(elf.section(".symtab"))
    result={}
    for arm,(label,module,_) in ARMS.items():
        src,lib,meta=objects[arm]
        view=names
        for name in WRAPPERS:
            target=name.replace("leaf",label)
            found,=[s for s in symbols if s.name==target]
            if found.info!=18 or not found.addr or any(s.name==name for s in symbols):
                raise ValueError("unmatched registration or report")
            old=target.encode()+b"\0"
            if view.count(old)!=1: raise ValueError("ambiguous wrapper names")
            view=view.replace(old,name.encode()+b"\0")
        if len(view)!=len(names): raise ValueError("changed symbol string extent")
        private=data[:strings.offset]+view+data[strings.offset+strings.size:]
        obj=Elf((src/"leaf.o").read_bytes())
        sizes=recip.stock_sizes(stage/lib,meta)
        result[arm]=module.compare(private,obj,meta,True,sizes)
    tables=[row["tables"] for row in result.values()]
    if len({t["stock"] for t in tables})!=1 or len({p for t in tables for p in t.values()})!=4:
        raise ValueError("unmatched joint dispatch tables")
    return result


def sources(stage,key):
    objects={name:link.device.build(stage,key) for name,(_,link,_) in ARMS.items()}
    flags=objects["normal"][2]["flags"]
    if ("-ffp-contract=off" not in flags or "/mnt/" in str(flags) or
            len({lib for _,lib,_ in objects.values()})!=1 or
            any(m["control"]!=CONFIG[key][3] or m["flags"]!=flags or m["corpus"]!=CONFIG[key][4]
                for _,_,m in objects.values())):
        raise ValueError("different flags, archive or corpus")
    return objects,dict(key=key,control=CONFIG[key][3],corpus=CONFIG[key][4],flags=flags,
        arms={n:dict(arm=m.device.ARM[key],object=m.device.OBJECT[key],verifier=file_hash(Path(m.__file__)))
              for n,(_,m,_) in ARMS.items()},builder=file_hash(Path(__file__)),driver=file_hash(DRIVER),
        fixtures={n:hashlib.sha256(v.encode()).hexdigest() for n,v in fixtures(key).items()})


def portable(work,key,cases,flags):
    # One combined differential also supplies independent kick counts per key.
    programs,_=recip.device.recip.schedules(ROOT,key)
    stock='#include "ps2/vu_ops.hpp"\nnamespace mobile_gen {\nusing namespace ps2; using namespace ps2::vuops;\n'
    stock+="\n".join(programs.values())+"\n}\n"
    files=[]
    for name in ("stock",*ARMS):
        if name=="stock":
            ns,label,code="mobile_gen","mobile",stock
        else:
            label,_,source=ARMS[name]
            ns="toca_"+name
            code=source.generate(ROOT,key)[0]+f"\nvoid toca_{label}_report(bool b){{ {ns}::report(b); }}\n"
        entries=",".join(f"{{0x{k}ull,{ns}::vu1_{k},1}}" for k in programs)
        code+=f"\nvoid register_{label}_vu(){{const ps2::vu::Program p[]={{{entries}}};"
        code+=f"ps2::vu::register_programs(p,{len(programs)});}}\n"
        files.append(name+".cpp")
        (work/files[-1]).write_text(code)
    subprocess.run(["clang++-18",*flags,"-O1","-U__SSE2__","-U__SSE4_1__","-DPS2_VU_NO_DAZ",
                    f"-DPROGRAM_COUNT={len(programs)}",DRIVER,*files,"-o","portable"],cwd=work,check=True)
    with cases.open("rb") as f:
        lines=subprocess.check_output(["./portable"],cwd=work,stdin=f,stderr=subprocess.STDOUT).decode().splitlines()
    expected=[]
    for (ident,n),line in zip(zip(programs,CASES[key],strict=True),lines[:len(programs)],strict=True):
        tag,actual,count,kicks,multi=line.split()
        if ((tag,actual,int(count))!=("verified",ident,n) or not 0<=int(multi)<=n or int(kicks)<2*int(multi)):
            raise ValueError("unmatched joint VUC1 coverage")
        expected.append(dict(key=ident,count=n,kicks=int(kicks),multiple=int(multi)))
    if (not sum(t["multiple"] for t in expected) or lines[len(programs):]!=reports(key,1)):
        raise ValueError("unmatched joint visits, kicks or fallbacks")
    return expected


def reports(key,visits):
    lines=[]
    for arm in ARMS:
        lines.append(f"[toca-{arm}] 1"+(" 0" if arm=="recip" else ""))
        for ident,n in zip(recip.device.recip.PROGRAMS[key],CASES[key],strict=True):
            lines.append(f"[{arm}-program] {ident} {visits*n}")
    return lines


def build(key):
    objects,info=sources(ROOT,key)
    _,lib,_=objects["normal"]
    _,_,cases,_=normal.device.leaf.inputs(ROOT,key)
    cc=NDK/"aarch64-linux-android28-clang++"
    for p in (cases,cc,NDK/"llvm-objcopy",BUILD,DRIVER,ROOT/lib,*(v[0]/"leaf.o" for v in objects.values()),
              *(Path(f[2:]) for f in info["flags"] if f.startswith("-I"))):
        if not p.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work=Path(tmp)
        flags=[*info["flags"],"-I"+str(SRC),"-I."]
        for n,v in fixtures(key).items(): (work/n).write_text(v)
        counts=portable(work,key,cases,flags)
        print(key,counts,flush=True)
        renamed={}
        for name,(label,_,_) in ARMS.items():
            path=work/(name+".o")
            rename(objects[name][0]/"leaf.o",path,label)
            renamed[path.name]=file_hash(path)
        # Stock first: the previous layout placed a CF97 vector load in
        # an LLD 843419 island. Keep the NDK mitigation and require all
        # candidate loads to remain in the bodies checked by the APK audits.
        order=[ROOT/lib,*renamed]
        subprocess.run([cc,*flags,"-DPROGRAM_COUNT=68","-static-libstdc++",DRIVER,*order,
                        "-o","dispatch"],cwd=work,check=True)
        data=(work/"dispatch").read_bytes()
        proof=linked(data,ROOT,key,objects)
        out=BUILD/f"{key}-vu-cost-arm-v1"
        out.mkdir(exist_ok=True)
        exe=out/"dispatch"
        if not exe.exists(): (work/"dispatch").replace(exe)
        if exe.read_bytes()!=data: raise ValueError("different joint executable")
        target=out/"audit-v1.json"
        save_audit(target,dict(info,order=[lib,*renamed],portable=counts,renamed=renamed,linked=proof,dispatch=file_hash(exe)))
        print(target,file_hash(target),file_hash(exe),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("keys",nargs="+",choices=CASES)
    for key in p.parse_args().keys: build(key)
