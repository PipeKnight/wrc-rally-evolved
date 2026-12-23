"""Verify the bounded position schedule against stock, in a separate NDK object."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
import toca_leaf
import toca_leaf_device
from toca_leaf_arm import BUILD,CONFIG,NDK,ROOT,SRC,inspect
import toca_matrix


SHADOW={"dtm":"485edb53c13ef045d9e80a94ddb74e461b857b44c5520277a90ac45399a40eb9",
        "osc":"45bb650e5959ea491e99cdd4da5b30dac94c5ead885f6c4275e2757a9035712b"}
TRANSFORMS={"dtm":75752574,"osc":62724194}


def expected(key):
    n=CONFIG[key][2]
    ident=toca_leaf.LEAVES[key][0]
    return [f"leaf cases={n} variants={16*n} fallback={2*n}",f"[toca-leaf] 1 {ident} {17*n} {2*n}"]


def test_source(key):
    # Force each column through both sides of the exponent guard. Keep
    # the VUC1 memory, other lanes, kick and reference program untouched.
    column=toca_matrix.GROUPS[key][0]
    return once((SRC/"test_toca_leaf.cpp").read_text(),"        ++count;",f"""        ++count;
        unsigned slot=0;
        for(U bits:{{0x80000000u,1u,0xa5ffffffu,0x26000000u,0x58ffffffu,0xd9000000u,0x7f800000u,0xffffffffu}}){{
            Case v;
            std::memcpy(&v,&c,sizeof c);
            v.r.vf[{column}-((count+slot)&3)].w[(count/4+slot)&3]=bits;
            v.r.status=slot&1 ? 0u : 0xfffu;
            compare(v);
            ++slot;
            ++variants;
        }}""")


def build(key):
    game,stamp,_,control,corpus,_=CONFIG[key]
    ident,pc,_,_=toca_leaf.LEAVES[key]
    previous,archive,_=toca_leaf_device.build(ROOT,key)
    original=json.loads((previous/"audit-v1.json").read_bytes())
    opts=original["flags"]
    base=ROOT/"engine/runtime/src"
    lib=ROOT/archive
    vu=BUILD/(key+"-vu")
    unit=vu/"vu1_000.cpp"
    cases=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android"/("run-20261221-"+stamp)/"vu-cases.bin"
    shadow=BUILD/f"{key}-matrix-v1-60s"
    proof=json.loads((shadow/"audit-v1.json").read_bytes())
    launch=json.loads((shadow/"launch.json").read_bytes())
    if (file_hash(shadow/"audit-v1.json")!=SHADOW[key] or file_hash(cases)!=corpus or
            any(file_hash(shadow/k)!=h for k,h in proof["sources"].items()) or
            proof["fast"]["transforms"]!=TRANSFORMS[key] or proof["fast"]["original"] or
            launch["matrix"]!=file_hash(SRC/"toca_matrix.py") or launch["transform"]!=file_hash(SRC/"toca_matrix.hpp") or
            launch["unit"]!=file_hash(unit) or "-ffp-contract=off" not in opts or "/mnt/" in str(opts)):
        raise ValueError("unverified position schedule or controls")
    for path in (SRC,BUILD,lib,base,NDK,unit,vu/"vu1_table.cpp",cases,shadow):
        if not path.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    table=(vu/"vu1_table.cpp").read_text()
    candidate=toca_matrix.specialize(toca_leaf.generate(base,unit,key),key)
    report=r"""
#include <cstdio>
void toca_leaf_report(bool enabled){
    std::fprintf(stderr,"[toca-leaf] %u %016llX %llu %llu\n",unsigned(enabled),
                 (unsigned long long)toca_leaf::key,(unsigned long long)toca_leaf::calls,
                 (unsigned long long)toca_leaf::fallback);
}
"""
    out=BUILD/(key+"-matrix-arm-v1")
    cc=NDK/"aarch64-linux-android28-clang++"
    defs=["-DLEAF_KEY=0x"+ident+"ull","-DLEAF_PC=0x"+pc,"-I"+str(SRC)]
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work=Path(tmp)
        def run(*cmd,stdin=None):
            return subprocess.check_output(cmd,cwd=work,env=dict(os.environ,TMPDIR=tmp),stdin=stdin,
                                           stderr=subprocess.STDOUT if stdin else None)
        (work/"vu1_table.cpp").write_text(table)
        run(cc,*opts,"-Dgen=mobile_gen","-Dregister_generated_vu=register_mobile_vu","-c","vu1_table.cpp","-o","stock.o")
        if run(NDK/"llvm-ar","p",lib,"vu1_table.o")!=(work/"stock.o").read_bytes():
            raise ValueError("changed stock VU table")
        table=once(table,f"vu1_{ident}, 1}}",f"toca_leaf::vu1_{ident}, 1}}")
        (work/"matrix.cpp").write_text(candidate+report+table)
        (work/"test.cpp").write_text(test_source(key))
        run(cc,*opts,"-I"+str(SRC),"-Dgen=mobile_gen","-Dregister_generated_vu=register_leaf_vu",
            "-c","matrix.cpp","-o","leaf.o")
        run(cc,*opts,*defs,"-static-libstdc++","test.cpp","leaf.o",lib,"-o","check-leaf")
        stock=toca_leaf.extract(unit.read_text(),key)
        (work/"stock.cpp").write_text('#include "ps2/vu_ops.hpp"\nnamespace mobile_gen {\n'
            'using namespace ps2; using namespace ps2::vuops;\n'+stock+'\n}\n')
        def register(namespace,arm):
            return (f"void register_{arm}_vu(){{const ps2::vu::Program p={{LEAF_KEY,"
                    f"{namespace}::vu1_{ident},1}}; ps2::vu::register_programs(&p,1);}}\n")
        (work/"portable.cpp").write_text(candidate+report+register("mobile_gen","mobile")+register("toca_leaf","leaf"))
        run("clang++-18",*opts,*defs,"-U__SSE2__","-U__SSE4_1__","-DPS2_VU_NO_DAZ","test.cpp",
            "portable.cpp","stock.cpp","-o","portable")
        with cases.open("rb") as f: result=run("./portable",stdin=f).decode().splitlines()
        if sorted(result)!=sorted(expected(key)): raise ValueError(result)
        text=run(NDK/"llvm-objdump","-drC","--no-show-raw-insn","leaf.o").decode()
        asm=original["disassembly"]
        asm["matrix"]=inspect(text,"toca_leaf::vu1_"+ident)
        if not asm["matrix"]["ops"]["udiv"] or "toca_matrix::Matrix::original(" not in text:
            raise ValueError("missing reciprocal or unbounded fallback")
        files={k:file_hash(work/k) for k in ("leaf.o","check-leaf")}
        out.mkdir(exist_ok=True)
        for name,h in files.items():
            path=out/name
            if not path.exists(): (work/name).replace(path)
            if file_hash(path)!=h: raise ValueError("different NDK output")
        receipt=out/"audit-v1.json"
        save_audit(receipt,dict(control=control,corpus=corpus,shadow=SHADOW[key],source=file_hash(work/"matrix.cpp"),
                                builder=file_hash(Path(__file__)),test=file_hash(work/"test.cpp"),
                                parent=toca_leaf_device.ARM[key],flags=opts,files=files,portable=expected(key),disassembly=asm))
        print(receipt,file_hash(receipt),files,result,[(k,v["instructions"],v["stack"]) for k,v in asm.items()])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=CONFIG)
    build(p.parse_args().key)
