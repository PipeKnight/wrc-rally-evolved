"""Verify the multi-kick schedules with VUC1 on portable, AVX and ARM64 targets."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
import toca_clip
from toca_leaf_arm import BUILD,CONFIG,NDK,ROOT,SRC,inspect
import toca_leaf_device


SHADOW={"dtm":"81043a0e069d720b4c5b6d216fe0810592545c46090f1b7ee325bcd7ba24d8a4",
        "osc":"16200d9c59abaa6db03b8109dd86257674b8974ba905dc5fd4f31ffff6a2777a"}
COVERAGE={"dtm":(10,14276,1181),"osc":(11,4962,105)}


def expected(key):
    ident,_,_,_,_,_,n,_=toca_clip.CLIPS[key]
    multi,kicks,total=COVERAGE[key]
    return [f"clip cases={n} variants={12*n} fallback={2*n} multi_cases={multi} kicks={kicks} multiple={total}",
            f"[toca-leaf] 1 {ident} {13*n} {2*n}"]


def shadow(root,key):
    folder=root/"ordered-host"/f"{key}-clip-v1-60s"
    proof=folder/"audit-v1.json"
    meta=json.loads(proof.read_bytes())
    launch=json.loads((folder/"launch.json").read_bytes())
    sources=dict(generator=SRC/"toca_clip.py",planes=SRC/"toca_clip.hpp",trace=SRC/"toca_clip_check.hpp",
                 helper=SRC/"toca_leaf.hpp",vu=root/"engine/runtime/src/vu_micro.cpp",
                 unit=root/"ordered-host"/f"{key}-vu/vu1_000.cpp")
    if (file_hash(proof)!=SHADOW[key] or any(file_hash(p)!=launch[k] for k,p in sources.items()) or
            any(file_hash(folder/k)!=h for k,h in meta["sources"].items())):
        raise ValueError("unverified multi-kick shadow or different source")


def build(key,check=False):
    game,stamp,_,control,corpus,_=CONFIG[key]
    ident,pc,*_=toca_clip.CLIPS[key]
    previous,archive,_=toca_leaf_device.build(ROOT,key)
    opts=json.loads((previous/"audit-v1.json").read_bytes())["flags"]
    base=ROOT/"engine/runtime/src"
    lib=ROOT/archive
    vu=BUILD/(key+"-vu")
    unit=vu/"vu1_000.cpp"
    cases=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android"/("run-20261221-"+stamp)/"vu-cases.bin"
    test=SRC/"test_toca_clip.cpp"
    for path in (SRC,BUILD,lib,base,NDK,unit,vu/"vu1_table.cpp",cases,test):
        if not path.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    if file_hash(cases)!=corpus or "-ffp-contract=off" not in opts or "/mnt/" in str(opts):
        raise ValueError("different clipping corpus or flags")
    if not check: shadow(ROOT,key)
    table=(vu/"vu1_table.cpp").read_text()
    candidate=toca_clip.generate(base,unit,key)+r"""
#include <cstdio>
void toca_leaf_report(bool enabled){
    std::fprintf(stderr,"[toca-leaf] %u %016llX %llu %llu\n",unsigned(enabled),
                 (unsigned long long)toca_clip::key,(unsigned long long)toca_clip::calls,
                 (unsigned long long)toca_clip::fallback);
}
"""
    out=BUILD/(key+"-clip-arm-v1")
    cc=NDK/"aarch64-linux-android28-clang++"
    defs=["-DCLIP_KEY=0x"+ident+"ull","-DCLIP_PC=0x"+pc,"-I"+str(SRC)]
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work=Path(tmp)
        def run(*cmd,stdin=None):
            return subprocess.check_output(cmd,cwd=work,env=dict(os.environ,TMPDIR=tmp),stdin=stdin,
                                           stderr=subprocess.STDOUT if stdin else None,timeout=120)
        stock=toca_clip.extract(unit.read_text(),key)
        (work/"stock.cpp").write_text('#include "ps2/vu_ops.hpp"\nnamespace mobile_gen {\n'
            'using namespace ps2; using namespace ps2::vuops;\n'+stock+'\n}\n')
        def register(namespace,arm):
            return (f"void register_{arm}_vu(){{const ps2::vu::Program p={{CLIP_KEY,"
                    f"{namespace}::vu1_{ident},1}}; ps2::vu::register_programs(&p,1);}}\n")
        (work/"portable.cpp").write_text(candidate+register("mobile_gen","mobile")+register("toca_clip","leaf"))
        flags=(["-mavx2","-O1","-fsanitize=address,undefined","-fno-sanitize-recover=all"] if check else
               ["-U__SSE2__","-U__SSE4_1__","-DPS2_VU_NO_DAZ"])
        if check and (BUILD/"clang-rt-18").exists():
            resource=Path(run("clang++-18","--print-resource-dir").decode().strip())
            flags.extend(["-resource-dir="+str(BUILD/"clang-rt-18"),"-isystem",str(resource/"include")])
        run("clang++-18",*opts,*defs,*flags,test,"portable.cpp","stock.cpp","-o","portable")
        try:
            with cases.open("rb") as f: result=run("./portable",stdin=f).decode().splitlines()
        except subprocess.CalledProcessError as e:
            print(e.output.decode(errors="replace")[-2400:])
            raise
        print(key,flags,result,flush=True)
        if sorted(result)!=sorted(expected(key)): raise ValueError(result)
        if check: return
        (work/"vu1_table.cpp").write_text(table)
        run(cc,*opts,"-Dgen=mobile_gen","-Dregister_generated_vu=register_mobile_vu","-c","vu1_table.cpp","-o","stock.o")
        if run(NDK/"llvm-ar","p",lib,"vu1_table.o")!=(work/"stock.o").read_bytes():
            raise ValueError("changed stock VU table")
        table=once(table,f"vu1_{ident}, 1}}",f"toca_clip::vu1_{ident}, 1}}")
        (work/"clip.cpp").write_text(candidate+table)
        run(cc,*opts,"-I"+str(SRC),"-Dgen=mobile_gen","-Dregister_generated_vu=register_leaf_vu",
            "-c","clip.cpp","-o","leaf.o")
        run(cc,*opts,*defs,"-static-libstdc++",test,"leaf.o",lib,"-o","check-leaf")
        asm={}
        for arm,path,ns in (("control",lib,"mobile_gen"),("clip","leaf.o","toca_clip")):
            # The cold body can end at EOF without a blank separator.
            text=run(NDK/"llvm-objdump","-drC","--no-show-raw-insn",path).decode()+"\n\n"
            label=ns+"::vu1_"+ident
            for suffix in ("","_c"):
                name=arm+suffix
                definition,=re.finditer(r"^[0-9a-f]+ <"+re.escape(label+suffix)+r"\(.*\)>:$",text,re.M)
                asm[name]=inspect(text[definition.start():],label+suffix)
                if arm=="clip" and not asm[name]["ops"]["udiv"]: raise ValueError("missing reciprocal")
        files={k:file_hash(work/k) for k in ("leaf.o","check-leaf")}
        out.mkdir(exist_ok=True)
        for name,h in files.items():
            path=out/name
            if not path.exists(): (work/name).replace(path)
            if file_hash(path)!=h: raise ValueError("different NDK output")
        receipt=out/"audit-v1.json"
        save_audit(receipt,dict(control=control,corpus=corpus,shadow=SHADOW[key],source=file_hash(work/"clip.cpp"),
                                builder=file_hash(Path(__file__)),test=file_hash(test),
                                parent=toca_leaf_device.ARM[key],flags=opts,files=files,portable=expected(key),disassembly=asm))
        print(receipt,file_hash(receipt),files,[(k,v["instructions"],v["stack"]) for k,v in asm.items()])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=CONFIG)
    p.add_argument("--check",action="store_true",help="Run the AVX2 differential under ASan and UBSan")
    args=p.parse_args()
    build(args.key,args.check)
