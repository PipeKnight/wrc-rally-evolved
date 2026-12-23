"""Bind the private VU1 leaf, mobile table, VUC1 test and disassembly to the same NDK object."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
from toca_leaf import SRC,LEAVES,generate,extract


ROOT=Path.cwd()
BUILD=ROOT/"ordered-host"
NDK=ROOT/"android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin"
CONFIG={
    "dtm":("toca2","053436",640,"4b9158d4a379756dd772a2a36ba4dd3df4930e4aa73e1c8160f0875d04e1df01",
           "5a2e74ade56debb78f1f00aeab6858f314c2d4ddb91b3768f0f0cda0262d9d36",
           "978dd540a75bb333fb7c6560ef4d026d08422a1ab4e449517a98ce1067d69dcb"),
    "osc":("toca3","063235",712,"93290fb55de7ae9d9dd010faff214c629151f8d842d4af61f33571dde771ce67",
           "749afd94cbf8674941d8dda70370c0898ec5d53c72ae1d803adc2bd4bc5b8610",
           "a9858302f6d7a840f5d9fd696bef90564e7b0cce03ef650819ebfd035cb46d1b"),
}


def expected(key):
    ident=LEAVES[key][0]
    n=CONFIG[key][2]
    return [f"leaf cases={n} variants={8*n} fallback={2*n}",f"[toca-leaf] 1 {ident} {9*n} {2*n}"]


def inspect(text,label):
    start=text.index("<"+label+"(")
    body=text[start:text.index("\n\n",start)]
    ops=Counter(re.findall(r"^ +[0-9a-f]+:\s+([a-z0-9.]+)\s",body,re.M))
    if not ops or "ps2::vu::kick(" not in body or ops["fmadd"] or ops["fmla"]:
        raise ValueError("unexpected arithmetic contraction or no packet")
    return dict(instructions=sum(ops.values()),stack=body.count("[sp"),ops=ops,
                sha256=hashlib.sha256(body.encode()).hexdigest())


def build(key):
    game,stamp,n,control,corpus,shadow=CONFIG[key]
    ident,pc,_,_=LEAVES[key]
    lib=ROOT/("arm64-v8a-"+game+"-vu"+("-joint" if key=="osc" else "")+".a")
    base=ROOT/"engine/runtime/src"
    vu=BUILD/(key+"-vu")
    unit=vu/"vu1_000.cpp"
    cases=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android"/("run-20261221-"+stamp)/"vu-cases.bin"
    proof=BUILD/(key+"-leaf-v1-60s")
    launch=json.loads((proof/"launch.json").read_text())
    if (file_hash(lib)!=control or file_hash(cases)!=corpus or file_hash(proof/"audit-v1.json")!=shadow or
            file_hash(unit)!=launch["unit"] or file_hash(SRC/"toca_leaf.py")!=launch["generator"] or
            file_hash(SRC/"toca_leaf.hpp")!=launch["helper"]):
        raise ValueError("different leaf, VUC1 corpus or control")
    for p in (lib,cases,unit,vu/"vu1_table.cpp",NDK,SRC,BUILD,base):
        if not p.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    table=(vu/"vu1_table.cpp").read_text()
    leaf=generate(base,unit,key)
    table_b=once(table,f"vu1_{ident}, 1}}",f"toca_leaf::vu1_{ident}, 1}}")
    report=r"""
#include <cstdio>
void toca_leaf_report(bool enabled){
    std::fprintf(stderr,"[toca-leaf] %u %016llX %llu %llu\n",unsigned(enabled),
                 (unsigned long long)toca_leaf::key,(unsigned long long)toca_leaf::calls,
                 (unsigned long long)toca_leaf::fallback);
}
"""
    out=BUILD/(key+"-leaf-arm-v1")
    cc=NDK/"aarch64-linux-android28-clang++"
    opts=["-std=c++20","-fPIC","-O3","-DNDEBUG","-ffp-contract=off","-I"+str(base.parent/"include"),"-I"+str(base)]
    defs=["-DLEAF_KEY=0x"+ident+"ull","-DLEAF_PC=0x"+pc,"-I"+str(SRC)]
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work=Path(tmp)
        def run(*cmd,stdin=None):
            return subprocess.check_output(cmd,cwd=work,env=dict(os.environ,TMPDIR=tmp),stdin=stdin,stderr=subprocess.STDOUT)
        try:
            (work/"vu1_table.cpp").write_text(table)
            run(cc,*opts,"-Dgen=mobile_gen","-Dregister_generated_vu=register_mobile_vu",
                "-c","vu1_table.cpp","-o","stock.o")
            if run(NDK/"llvm-ar","p",lib,"vu1_table.o")!=(work/"stock.o").read_bytes():
                raise ValueError("different registration table")
            (work/"leaf.cpp").write_text(leaf+report+table_b)
            run(cc,*opts,"-I"+str(SRC),"-Dgen=mobile_gen","-Dregister_generated_vu=register_leaf_vu",
                "-c","leaf.cpp","-o","leaf.o")
            run(cc,*opts,*defs,"-static-libstdc++",SRC/"test_toca_leaf.cpp","leaf.o",lib,"-o","check-leaf")
            # Exercise the portable (non-DAZ) translation independently of the AVX host drive.
            stock=extract(unit.read_text(),key)
            (work/"stock.cpp").write_text('#include "ps2/vu_ops.hpp"\nnamespace mobile_gen {\n'
                'using namespace ps2; using namespace ps2::vuops;\n'+stock+'\n}\n')
            def register(namespace,arm):
                return (f"void register_{arm}_vu(){{const ps2::vu::Program p={{LEAF_KEY,"
                        f"{namespace}::vu1_{ident},1}}; ps2::vu::register_programs(&p,1);}}\n")
            (work/"portable.cpp").write_text(leaf+report+register("mobile_gen","mobile")+register("toca_leaf","leaf"))
            run("clang++-18",*opts,*defs,"-U__SSE2__","-U__SSE4_1__","-DPS2_VU_NO_DAZ","-DLEAF_SWEEP",
                SRC/"test_toca_leaf.cpp","portable.cpp","stock.cpp","-o","portable")
            with cases.open("rb") as f: result=run("./portable",stdin=f).decode().splitlines()
            if sorted(result)!=sorted(expected(key)): raise ValueError(result)
            asm={}
            for arm,path,ns in (("control",lib,"mobile_gen"),("leaf","leaf.o","toca_leaf")):
                text=run(NDK/"llvm-objdump","-drC","--no-show-raw-insn",path).decode()
                asm[arm]=inspect(text,ns+"::vu1_"+ident)
            if not asm["leaf"]["ops"]["udiv"]: raise ValueError("missing unit-numerator specialization")
        except subprocess.CalledProcessError as e:
            print(e.output.decode(errors="replace")[-2400:])
            raise
        out.mkdir(exist_ok=True)
        files={k:file_hash(work/k) for k in ("leaf.o","check-leaf")}
        for name,h in files.items():
            path=out/name
            if not path.exists(): (work/name).replace(path)
            if file_hash(path)!=h: raise ValueError("different NDK output")
        receipt=out/"audit-v1.json"
        save_audit(receipt,dict(control=control,corpus=corpus,shadow=shadow,source=file_hash(work/"leaf.cpp"),
                                builder=file_hash(Path(__file__)),test=file_hash(SRC/"test_toca_leaf.cpp"),
                                flags=opts,files=files,portable=expected(key),disassembly=asm))
        print(receipt,file_hash(receipt),result,[(k,v["instructions"],v["stack"]) for k,v in asm.items()])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=CONFIG)
    build(p.parse_args().key)
