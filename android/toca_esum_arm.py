"""Reproduce the World Tour ESUM differential with the corrected archive and VUC1 corpus."""
import argparse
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
import toca_esum as esum
from toca_leaf_arm import BUILD,CONFIG,NDK,ROOT,SRC,inspect
import toca_leaf_device as device


SHADOW="0318392f115bb170b95ddcf0a56c89117eb83655a129dbc4cba81db1ae169f61"
EXPECTED=["esum sums=2097200 cases=334 variants=5678 fallback=1002",
          f"[toca-leaf] 1 {esum.KEY} 6012 1002"]


def shadow(root):
    from sound_audit import check_vif1
    from toca_frontend import RECEIPTS
    host=root/"ordered-host"
    folder=host/"osc-esum-v1-60s"
    proof=folder/"audit-v1.json"
    prior=host/"osc-frontend-v1-60s/audit-v1.json"
    info=json.loads(proof.read_bytes())
    base=json.loads(prior.read_bytes())
    launch=json.loads((folder/"launch.json").read_bytes())
    sources=dict(generator=SRC/"toca_esum.py",helper=SRC/"toca_esum.hpp",trace=SRC/"toca_leaf.py",
                 planes=SRC/"toca_clip.hpp",divide=SRC/"toca_leaf.hpp",vu=root/"engine/runtime/src/vu_micro.cpp",
                 unit=host/"osc-vu/vu1_000.cpp")
    log=(folder/"host.log").read_text(errors="replace")
    check_vif1(log,"toca3")
    if (file_hash(proof)!=SHADOW or file_hash(prior)!=RECEIPTS["osc"] or info["census"]!=RECEIPTS["osc"] or
            any(file_hash(path)!=launch[k] for k,path in sources.items()) or
            any(file_hash(folder/k)!=h for k,h in info["sources"].items()) or
            any(info[k]!=base[k] for k in ("geometry","starts","unpacks","game")) or
            any(info["sources"][k]!=base["sources"][k] for k in ("geometry.txt","frontend.txt","spu2.txt","rig-gif.bin")) or
            info["fast"]!=esum.receipt(log,base["blocks"]) or info["fast"]["issued"]!=50719827 or info["fast"]["other_z"]):
        raise ValueError("unverified ESUM shadow, program or packet stream")
    return info


def test_source():
    base=(SRC/"test_toca_leaf.cpp").read_text().split("static void division(")[0]
    return once(base,"return LEAF_PC==0x3048;","return current->efu==1;")+(SRC/"test_toca_esum.hpp").read_text()


def build(check=False):
    game,stamp,_,control,corpus,_=CONFIG["osc"]
    prior,archive,_=device.build(ROOT,"osc")
    opts=json.loads((prior/"audit-v1.json").read_bytes())["flags"]
    lib=ROOT/archive
    base=ROOT/"engine/runtime/src"
    unit=BUILD/"osc-vu/vu1_000.cpp"
    table=unit.with_name("vu1_table.cpp")
    cases=SRC.parents[1]/"toca-race-driver-3/local/android"/("run-20261221-"+stamp)/"vu-cases.bin"
    cc=NDK/"aarch64-linux-android28-clang++"
    for p in (SRC,BUILD,lib,base,unit,table,cases,cc,*(Path(f[2:]) for f in opts if f.startswith("-I"))):
        if not p.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    if file_hash(cases)!=corpus or "-ffp-contract=off" not in opts or "/mnt/" in str(opts):
        raise ValueError("different flags or VUC1 capture")
    shadow(ROOT)
    options=["-I"+str(SRC),"-DESUM_KEY=0x"+esum.KEY+"ull"]
    candidate=esum.generate(base,unit)+r'''
#include <cstdio>
void toca_leaf_report(bool enabled){
    std::fprintf(stderr,"[toca-leaf] %u %016llX %llu %llu\n",unsigned(enabled),
                 (unsigned long long)toca_esum::key,(unsigned long long)toca_esum::calls,
                 (unsigned long long)toca_esum::fallback);
}
'''
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work=Path(tmp)
        def run(*cmd,stdin=None):
            return subprocess.check_output(cmd,cwd=work,env=dict(os.environ,TMPDIR=tmp),stdin=stdin,
                                           stderr=subprocess.STDOUT if stdin else None,timeout=120)
        def register(namespace,label):
            return (f"void register_{label}_vu(){{const ps2::vu::Program p={{ESUM_KEY,"
                    f"{namespace}::{esum.NAME},1}}; ps2::vu::register_programs(&p,1);}}\n")
        (work/"test.cpp").write_text(test_source())
        (work/"portable.cpp").write_text(candidate+register("mobile_gen","mobile")+register("toca_esum","leaf"))
        (work/"stock.cpp").write_text('#include "ps2/vu_ops.hpp"\nnamespace mobile_gen {\n'
            'using namespace ps2; using namespace ps2::vuops;\n'+esum.extract(unit.read_text())+'\n}\n')
        flags=(["-mavx2","-O1","-fsanitize=address,undefined","-fno-sanitize-recover=all"] if check else
               ["-U__SSE2__","-U__SSE4_1__","-DPS2_VU_NO_DAZ"])
        if check and (BUILD/"clang-rt-18").exists():
            resource=Path(run("clang++-18","--print-resource-dir").decode().strip())
            flags.extend(["-resource-dir="+str(BUILD/"clang-rt-18"),"-isystem",str(resource/"include")])
        run("clang++-18",*opts,*options,*flags,"-DESUM_PROGRAMS=1","test.cpp","portable.cpp","stock.cpp","-o","portable")
        try:
            with cases.open("rb") as f: lines=run("./portable",stdin=f).decode().splitlines()
        except subprocess.CalledProcessError as e:
            print(e.output.decode(errors="replace")[-2000:])
            raise
        print(flags,lines,flush=True)
        if sorted(lines)!=sorted(EXPECTED): raise ValueError(lines)
        if check: return
        (work/"vu1_table.cpp").write_text(table.read_text())
        run(cc,*opts,"-Dgen=mobile_gen","-Dregister_generated_vu=register_mobile_vu","-c","vu1_table.cpp","-o","stock.o")
        if run(NDK/"llvm-ar","p",lib,"vu1_table.o")!=(work/"stock.o").read_bytes():
            raise ValueError("changed reference registration")
        patched=once(table.read_text(),esum.NAME+", 1}","toca_esum::"+esum.NAME+", 1}")
        (work/"esum.cpp").write_text(candidate+patched)
        run(cc,*opts,"-I"+str(SRC),"-Dgen=mobile_gen","-Dregister_generated_vu=register_leaf_vu",
            "-c","esum.cpp","-o","leaf.o")
        run(cc,*opts,*options,"-DESUM_PROGRAMS=68","-static-libstdc++","test.cpp","leaf.o",lib,"-o","check-leaf")
        asm={}
        for arm,path,ns in (("control",lib,"mobile_gen"),("esum","leaf.o","toca_esum")):
            text=run(NDK/"llvm-objdump","-drC","--no-show-raw-insn",path).decode()+"\n\n"
            for suffix in ("","_c"):
                name=ns+"::"+esum.NAME+suffix
                definition,=re.finditer(r"^[0-9a-f]+ <"+re.escape(name)+r"\(.*\)>:$",text,re.M)
                body=text[definition.start():].split("\n\n")[0]
                info=inspect(body+"\n\n",name)
                info["efu"]=body.count("ps2::vuops::efu(")
                if arm=="esum" and (info["efu"] or not info["ops"]["udiv"] or not info["ops"]["clz"]):
                    raise ValueError("wrong ESUM arithmetic")
                asm[arm+suffix]=info
        out=BUILD/"osc-esum-arm-v1"
        out.mkdir(exist_ok=True)
        files={k:file_hash(work/k) for k in ("leaf.o","check-leaf")}
        for name,h in files.items():
            path=out/name
            if not path.exists(): (work/name).replace(path)
            if file_hash(path)!=h: raise ValueError("different NDK output")
        receipt=out/"audit-v1.json"
        save_audit(receipt,dict(control=control,corpus=corpus,shadow=SHADOW,source=file_hash(work/"esum.cpp"),
                                builder=file_hash(Path(__file__)),test=hashlib.sha256(test_source().encode()).hexdigest(),
                                parent=device.ARM["osc"],flags=opts,files=files,portable=EXPECTED,disassembly=asm))
        print(file_hash(receipt),files,[(k,v["instructions"],v["stack"],v["efu"]) for k,v in asm.items()])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check",action="store_true",help="Run AVX2 under ASan and UBSan")
    build(p.parse_args().check)
