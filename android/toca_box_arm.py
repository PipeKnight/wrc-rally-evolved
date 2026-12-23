"""Reproduce the World Tour VU0 candidate on the exact Linux minute and corrected mobile table."""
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
import toca_box as box
from toca_leaf_arm import BUILD,CONFIG,NDK,ROOT,SRC
import toca_leaf_device as device


SHADOW="b296d1067bcf2e9ed4698e37317adb76eed10646097c13550c50a0b84b21896c"
CORPUS="65ab13cdc20d4383890dab5fda7d69480d1909361c8b9f77eaf123cb5030a393"
CALLS=2255575
RECORDS=3900
EXPECTED=[f"box pairs=4194304 states=8194 records={RECORDS}",
          f"[toca-box] 1 {box.KEY} {8193+RECORDS} 0"]


def shadow(stage):
    root=stage/"ordered-host"
    folder=root/"osc-box-v1-60s"
    receipt=folder/"audit-v1.json"
    info=json.loads(receipt.read_bytes())
    launch=json.loads((folder/"launch.json").read_bytes())
    corpus=folder/"box.bin"
    sources=dict(generator=SRC/"toca_box.py",helper=SRC/"toca_box.hpp",
                 unit=root/"osc-vu/vu1_002.cpp",vu=stage/"engine/runtime/src/vu_micro.cpp")
    if (file_hash(receipt)!=SHADOW or info["sources"]["box.bin"]!=CORPUS or
            any(file_hash(folder/k)!=v for k,v in info["sources"].items()) or
            any(file_hash(p)!=launch[k] for k,p in sources.items()) or
            info["fast"]!=box.receipt((folder/"host.log").read_text(errors="replace"),corpus) or
            info["fast"]["calls"]!=CALLS or info["fast"]["records"]!=RECORDS):
        raise ValueError("unmatched World Tour VU0 program, registers or call count")
    return corpus,info


def inspect(text,ns):
    start,=re.finditer(r"^[0-9a-f]+ <"+ns+"::"+box.NAME+r"\(.*\)>:$",text,re.M)
    body=text[start.start():].split("\n\n")[0]
    ops=Counter(re.findall(r"^ +[0-9a-f]+:\s+([a-z0-9.]+)(?:[ \t]|$)",body,re.M))
    # FMOV Xd, Dn copies 64 bits from a SIMD register; it does not round.
    transfers=re.findall(r"^\s*[0-9a-f]+:\s+fmov\s+x\d+, d\d+$",body,re.M)
    if (not ops or "ps2::vu::stopped()" not in body or ns=="toca_box" and
            (not ops["umull"] or not ops["clz"] or not ops["ushl"] or
             sum(n for op,n in ops.items() if op.startswith("f"))!=len(transfers) or ops["bl"]!=1)):
        raise ValueError("different VU0 stop check, widening or normalization")
    return dict(instructions=sum(ops.values()),stack=body.count("[sp"),ops=ops,
                sha256=hashlib.sha256(body.encode()).hexdigest())


def build(check=False):
    corpus,_=shadow(ROOT)
    prior,archive,_=device.build(ROOT,"osc")
    opts=json.loads((prior/"audit-v1.json").read_bytes())["flags"]
    lib=ROOT/archive
    base=ROOT/"engine/runtime/src"
    unit=BUILD/"osc-vu/vu1_002.cpp"
    table=unit.with_name("vu1_table.cpp")
    test=SRC/"test_toca_box.cpp"
    cc=NDK/"aarch64-linux-android28-clang++"
    for path in (corpus,lib,base,unit,table,test,cc,BUILD,*(Path(f[2:]) for f in opts if f.startswith("-I"))):
        if not path.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    if "-ffp-contract=off" not in opts or "/mnt/" in str(opts): raise ValueError("different flags")
    options=["-I"+str(SRC),"-DBOX_KEY=0x"+box.KEY+"ull",f"-DBOX_RECORDS={RECORDS}",f"-DBOX_CALLS={CALLS}"]
    candidate=box.generate(base,unit)+r'''
#include <cstdio>
void toca_leaf_report(bool enabled){
    std::fprintf(stderr,"[toca-box] %u %016llX %llu 0\n",unsigned(enabled),
                 (unsigned long long)toca_box::key,(unsigned long long)toca_box::calls);
}
'''
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work=Path(tmp)
        def run(*cmd,stdin=None):
            return subprocess.check_output(cmd,cwd=work,env=dict(os.environ,TMPDIR=tmp),stdin=stdin,
                                           stderr=subprocess.STDOUT if stdin else None,timeout=120)
        def register(namespace,label):
            return (f"void register_{label}_vu(){{const ps2::vu::Program p={{BOX_KEY,"
                    f"{namespace}::{box.NAME},0}}; ps2::vu::register_programs(&p,1);}}\n")
        (work/"portable.cpp").write_text(candidate+register("mobile_gen","mobile")+register("toca_box","leaf"))
        (work/"stock.cpp").write_text('#include "ps2/vu_ops.hpp"\n#include <cstdio>\nnamespace mobile_gen {\n'
            'using namespace ps2; using namespace ps2::vuops;\n'+box.extract(unit.read_text())+'\n}\n')
        flags=(["-mavx2","-O1","-fsanitize=address,undefined","-fno-sanitize-recover=all"] if check else
               ["-U__SSE2__","-U__SSE4_1__","-DPS2_VU_NO_DAZ"])
        if check and (BUILD/"clang-rt-18").exists():
            resource=Path(run("clang++-18","--print-resource-dir").decode().strip())
            flags.extend(["-resource-dir="+str(BUILD/"clang-rt-18"),"-isystem",str(resource/"include")])
        run("clang++-18",*opts,*options,*flags,"-DBOX_PROGRAMS=1",test,"portable.cpp","stock.cpp","-o","portable")
        try:
            with corpus.open("rb") as f: lines=run("./portable",stdin=f).decode().splitlines()
        except subprocess.CalledProcessError as e:
            print(e.output.decode(errors="replace")[-2000:])
            raise
        print(flags,lines,flush=True)
        if sorted(lines)!=sorted(EXPECTED): raise ValueError(lines)
        if check: return
        (work/"vu1_table.cpp").write_text(table.read_text())
        run(cc,*opts,"-Dgen=mobile_gen","-Dregister_generated_vu=register_mobile_vu","-c","vu1_table.cpp","-o","stock.o")
        if run(NDK/"llvm-ar","p",lib,"vu1_table.o")!=(work/"stock.o").read_bytes():
            raise ValueError("different reference registration")
        patched=once(table.read_text(),box.NAME+", 0}","toca_box::"+box.NAME+", 0}")
        (work/"box.cpp").write_text(candidate+patched)
        run(cc,*opts,"-I"+str(SRC),"-Dgen=mobile_gen","-Dregister_generated_vu=register_leaf_vu",
            "-c","box.cpp","-o","leaf.o")
        run(cc,*opts,*options,"-DBOX_PROGRAMS=68","-static-libstdc++",test,"leaf.o",lib,"-o","check-leaf")
        asm={}
        for label,path,ns in (("control",lib,"mobile_gen"),("box","leaf.o","toca_box")):
            asm[label]=inspect(run(NDK/"llvm-objdump","-drC","--no-show-raw-insn",path).decode(),ns)
        out=BUILD/"osc-box-arm-v1"
        out.mkdir(exist_ok=True)
        files={k:file_hash(work/k) for k in ("leaf.o","check-leaf")}
        for name,h in files.items():
            path=out/name
            if not path.exists(): (work/name).replace(path)
            if file_hash(path)!=h: raise ValueError("different NDK output")
        receipt=out/"audit-v1.json"
        save_audit(receipt,dict(control=CONFIG["osc"][3],corpus=CORPUS,shadow=SHADOW,source=file_hash(work/"box.cpp"),
                                builder=file_hash(Path(__file__)),test=file_hash(test),parent=device.ARM["osc"],
                                flags=opts,files=files,portable=EXPECTED,disassembly=asm))
        print(file_hash(receipt),files,[(k,v["instructions"],v["stack"]) for k,v in asm.items()])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check",action="store_true",help="Run the captured states with ASan and UBSan")
    build(p.parse_args().check)
