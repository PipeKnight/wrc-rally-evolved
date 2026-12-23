"""Verify the sampled affine schedules and create the standalone and APK object together."""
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
from rig_report import save_audit
from toca_leaf_arm import BUILD,CONFIG,NDK,ROOT,SRC
import toca_leaf_device as leaf
import toca_normal_arm as common
import toca_position as position
from toca_recip_arm import CASES


SHADOW={"dtm":"568109040cf6ea74c70522097db5840721f255ded53587c927e229e1879e40ce",
        "osc":"ab4bfbadf7c58c3ff7e36a13ff4e232b70b4cd9210e7a10b14ba12f413c4b9a5"}
WRAPPER="\nvoid toca_leaf_report(bool enabled){ toca_position::report(enabled); }\n"
TEST=SRC/"test_toca_position.cpp"


def shadow(stage,key):
    from sound_audit import check_vif1
    from toca_frontend import RECEIPTS
    host=stage/"ordered-host"
    folder=host/f"{key}-position-v1-60s"
    baseline=host/f"{key}-frontend-v1-60s/audit-v1.json"
    proof=folder/"audit-v1.json"
    if file_hash(proof)!=SHADOW[key] or file_hash(baseline)!=RECEIPTS[key]:
        raise ValueError("unreviewed drive or census")
    data=json.loads(proof.read_bytes())
    census=json.loads(baseline.read_bytes())
    plan=json.loads((folder/"launch.json").read_bytes())
    log=(folder/"host.log").read_text(errors="replace")
    check_vif1(log,CONFIG[key][0])
    binary=host/f"{key}-position-v1"
    if (plan["position"]!=position.inputs(stage,key) or data["census"]!=RECEIPTS[key] or
            plan["inputs"][binary.name]!=file_hash(binary) or plan["census"]!=RECEIPTS[key] or
            any(file_hash(folder/n)!=h for n,h in data["sources"].items()) or
            any(data[n]!=census[n] for n in ("geometry","starts","unpacks","game")) or
            any(data["sources"][n]!=census["sources"][n] for n in ("geometry.txt","frontend.txt","spu2.txt","rig-gif.bin")) or
            data["fast"]!=position.coverage(log,key,census["blocks"])):
        raise ValueError("changed position schedule, drive or fallback counts")
    return data


def fixtures(key):
    if file_hash(SRC/"toca_normal_arm.py")!="be28fa9400678e55204390e703b4f6adca861c15ddfff16ddc48ec3928bad86f":
        raise ValueError("different differential harness")
    data=common.fixtures(key)
    columns="inline U high_column(Key key){switch(key){\n"
    for ident,(high,_) in zip(position.PROGRAMS[key],position.GROUPS[key],strict=True):
        columns+=f"case 0x{ident}ull: return {high};\n"
    return {"vu_case.hpp":data["vu_case.hpp"].replace("normal: %s","position: %s"),
            "targets.hpp":data["targets.hpp"]+columns+"default: std::abort();}}\n"}


def checked_lines(key,lines):
    n=sum(CASES[key])
    head,=[s for s in lines if s.startswith("position steps=")]
    match=re.fullmatch(rf"position steps=240960 cases={n} variants={13*n} kicks=(\d+) multiple=(\d+)",head)
    counts=[f"[position-program] {k} {14*c}" for k,c in zip(position.PROGRAMS[key],CASES[key],strict=True)]
    result=[head,"[toca-position] 1",*counts]
    if (not match or not 0<2*int(match[2])<=int(match[1]) or sorted(lines)!=sorted(result)):
        raise ValueError("wrong affine differential coverage")
    return result


def evidence(stage,key,opts,lines):
    return dict(key=key,inputs=position.inputs(stage,key),shadow=SHADOW[key],parent=leaf.ARM[key],
                control=CONFIG[key][3],corpus=CONFIG[key][4],flags=opts,portable=checked_lines(key,lines),
                builder=file_hash(Path(__file__)),test=file_hash(TEST),
                fixtures={n:hashlib.sha256(v.encode()).hexdigest() for n,v in fixtures(key).items()})


def disassembly(text,key,arm):
    ns="toca_position" if arm else "mobile_gen"
    rows=common.disassembly(text,key,ns)
    if arm:
        for label,row in rows.items():
            body=text.split("<"+ns+"::vu1_"+label+"(",1)[1].split("\n\n")[0]
            row["guards"]=body.count("toca_matrix::Matrix::original(")
            if not row["guards"]: raise ValueError("missing guarded transform "+label)
    return rows


def build(key):
    game,stamp,_,_,corpus,_=CONFIG[key]
    prior,archive,_=leaf.build(ROOT,key)
    opts=json.loads((prior/"audit-v1.json").read_bytes())["flags"]
    lib=ROOT/archive
    cc=NDK/"aarch64-linux-android28-clang++"
    cases=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android"/("run-20261221-"+stamp)/"vu-cases.bin"
    for path in (SRC,BUILD,lib,cases,TEST,cc,NDK/"llvm-objdump",NDK/"llvm-ar",
                 *(Path(f[2:]) for f in opts if f.startswith("-I"))):
        if not path.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    if file_hash(cases)!=corpus or "-ffp-contract=off" not in opts or "/mnt/" in str(opts):
        raise ValueError("different flags or VUC1 capture")
    shadow(ROOT,key)
    schedules,original=position.schedules(ROOT,key)
    code,table=position.generate(ROOT,key)
    candidate=code+WRAPPER
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work=Path(tmp)
        def run(*cmd):
            return subprocess.check_output(cmd,cwd=work,env=dict(os.environ,TMPDIR=tmp),timeout=420)
        def register(ns,label):
            entries=",".join(f"{{0x{k}ull,{ns}::vu1_{k},1}}" for k in schedules)
            return (f"\nvoid register_{label}_vu(){{const ps2::vu::Program p[]={{{entries}}};"
                    f"ps2::vu::register_programs(p,{len(schedules)});}}\n")
        for name,value in fixtures(key).items(): (work/name).write_text(value)
        (work/"stock.cpp").write_text('#include "ps2/vu_ops.hpp"\nnamespace mobile_gen {\n'
            'using namespace ps2; using namespace ps2::vuops;\n'+"\n".join(schedules.values())+
            "\n}\n"+register("mobile_gen","mobile"))
        (work/"portable.cpp").write_text(candidate+register("toca_position","leaf"))
        resource=Path(run("clang++-18","--print-resource-dir").decode().strip())
        sanitizer=["-mavx2","-O1","-fsanitize=address,undefined","-fno-sanitize-recover=all",
                   "-resource-dir="+str(BUILD/"clang-rt-18"),"-isystem",str(resource/"include")]
        portable=["-U__SSE2__","-U__SSE4_1__","-DPS2_VU_NO_DAZ"]
        includes=["-I"+str(SRC),"-I."]
        runs=[]
        for flags in (sanitizer,portable):
            run("clang++-18",*opts,*includes,*flags,f"-DPROGRAM_COUNT={len(schedules)}",
                TEST,"portable.cpp","stock.cpp","-o","portable")
            with cases.open("rb") as f:
                test=subprocess.run(["./portable"],cwd=work,stdin=f,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=180)
            print(key,flags[0],test.stdout.decode(errors="replace")[-1800:],flush=True)
            test.check_returncode()
            runs.append(checked_lines(key,test.stdout.decode().splitlines()))
        if runs[0]!=runs[1]: raise ValueError("AVX2 and non-DAZ differentials differ")
        data=evidence(ROOT,key,opts,runs[0])
        (work/"vu1_table.cpp").write_text(original)
        run(cc,*opts,"-Dgen=mobile_gen","-Dregister_generated_vu=register_mobile_vu","-c","vu1_table.cpp","-o","stock.o")
        if run(NDK/"llvm-ar","p",lib,"vu1_table.o")!=(work/"stock.o").read_bytes():
            raise ValueError("different stock VU table")
        (work/"position.cpp").write_text(candidate+table)
        run(cc,*opts,*includes,"-Dgen=mobile_gen","-Dregister_generated_vu=register_leaf_vu",
            "-c","position.cpp","-o","leaf.o")
        asm={}
        for label,path in (("stock",lib),("position","leaf.o")):
            text=run(NDK/"llvm-objdump","-drC","--no-show-raw-insn",path).decode()
            asm[label]=disassembly(text,key,label=="position")
            totals=Counter()
            for row in asm[label].values(): totals.update(row["ops"])
            print(key,label,sum(totals.values()),sum(v["stack"] for v in asm[label].values()),
                  {op:totals[op] for op in ("fcmge","fadd","fmul","fdiv","bl")},flush=True)
        for label,row in asm["position"].items():
            if row["kick_sites"]!=asm["stock"][label]["kick_sites"]:
                raise ValueError("changed kick sites "+label)
        run(cc,*opts,*includes,"-DPROGRAM_COUNT=68","-static-libstdc++",TEST,"leaf.o",lib,"-o","check-leaf")
        out=BUILD/f"{key}-position-arm-v1"
        out.mkdir(exist_ok=True)
        files={k:file_hash(work/k) for k in ("leaf.o","check-leaf")}
        for name,h in files.items():
            path=out/name
            if not path.exists(): (work/name).replace(path)
            if file_hash(path)!=h: raise ValueError("different NDK output")
        receipt=out/"audit-v1.json"
        save_audit(receipt,dict(data,source=file_hash(work/"position.cpp"),files=files,
                                sanitizer=sanitizer,non_daz=portable,disassembly=asm))
        print(receipt,file_hash(receipt),files,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("keys",nargs="+",choices=CASES)
    for key in p.parse_args().keys: build(key)
