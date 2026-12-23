"""Verify exact sign/exponent cleanup on VUC1, price both masks, and emit the v2 NDK packet."""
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
from toca_leaf_arm import BUILD,CONFIG,NDK,ROOT,SRC
import toca_leaf_device as device
import toca_normal as base
import toca_mask as mask
from toca_recip_arm import CASES,targets


FIRST={"dtm":"2127a95f6cae9f51d4d37505cedd0a0cb182c1c85b28f674a7773775f75f95c8",
       "osc":"25172117312911963c1f70538ebd0baac17ba43ceedb3bdaee7b2cdb454dd55f"}
WRAPPER="\nvoid toca_leaf_report(bool enabled){ toca_normal::report(enabled); }\n"
SWEEP="normal sweep=4294967296"


def shadow(stage,key,digest):
    from sound_audit import check_vif1
    from toca_frontend import RECEIPTS
    host=stage/"ordered-host"
    control=host/f"{key}-frontend-v1-60s/audit-v1.json"
    if file_hash(control)!=RECEIPTS[key]: raise ValueError("unreviewed frontend census")
    census=json.loads(control.read_bytes())
    counts=None
    for version,source,sha in ((1,base,FIRST[key]),(2,mask,digest)):
        folder=host/f"{key}-normal-v{version}-60s"
        path=folder/"audit-v1.json"
        if file_hash(path)!=sha: raise ValueError("unreviewed cleanup drive")
        data=json.loads(path.read_bytes())
        plan=json.loads((folder/"launch.json").read_bytes())
        log=(folder/"host.log").read_text(errors="replace")
        check_vif1(log,CONFIG[key][0])
        if (plan["normal"]!=source.inputs(stage,key) or data["census"]!=RECEIPTS[key] or
                plan["census"]!=RECEIPTS[key] or any(file_hash(folder/k)!=v for k,v in data["sources"].items()) or
                any(data[k]!=census[k] for k in ("geometry","starts","unpacks","game")) or
                any(data["sources"][k]!=census["sources"][k] for k in ("geometry.txt","frontend.txt","spu2.txt","rig-gif.bin")) or
                data["fast"]!=base.coverage(log,key,census["blocks"]) or counts is not None and counts!=data["fast"]):
            raise ValueError("changed cleanup program, kick, drive or vector count")
        counts=data["fast"]
    return data


def fixtures(key):
    path=SRC/"test_toca_recip.cpp"
    if file_hash(path)!="8819e4fbbb668d935dcfc0e869577d21a4c09d47c5bcb91292be71cd3e6fc9b4":
        raise ValueError("different VUC1 harness")
    # Share only the immutable case, registration and kick/exit checks.
    head=path.read_text().split("static void division(")[0]
    head=once(head,'#include "toca_recip.hpp"',"")
    head=once(head,"recip: %s","normal: %s")
    return {"vu_case.hpp":head,"targets.hpp":targets(key),"mask.hpp":mask.specialize('#include "toca_normal.hpp"')}


def expected(key):
    n=sum(CASES[key])
    kicks,multi={"dtm":(10860,60),"osc":(10463,81)}[key]
    return [f"normal vectors=275968 cases={n} variants={5*n} kicks={kicks} multiple={multi}","[toca-normal] 1",
            *[f"[normal-program] {k} {6*c}" for k,c in zip(base.PROGRAMS[key],CASES[key],strict=True)]]


def disassembly(text,key,ns):
    result={}
    for ident in base.PROGRAMS[key]:
        for suffix in ("","_c"):
            label=ns+"::vu1_"+ident+suffix
            start,=re.finditer(r"^[0-9a-f]+ <"+re.escape(label)+r"\(.*\)>:$",text,re.M)
            body=text[start.start():].split("\n\n")[0]
            ops=Counter(re.findall(r"^ +[0-9a-f]+:\s+([a-z0-9.]+)(?=\s|$)",body,re.M))
            kicks=body.count("ps2::vu::kick(")
            if not kicks or not ops["fmul"] or not ops["fadd"] or "fpcr" in body.lower() or any(
                    ops[o] for o in ("fmadd","fmla","fmsub","fmls","fnmadd","fnmsub")):
                raise ValueError("changed rounding, missing vector ops or kick")
            result[ident+suffix]=dict(instructions=sum(ops.values()),stack=body.count("[sp"),ops=ops,
                                      kick_sites=kicks,sha256=hashlib.sha256(body.encode()).hexdigest())
    return result


def build(key,proof):
    game,stamp,_,control,corpus,_=CONFIG[key]
    prior,archive,_=device.build(ROOT,key)
    opts=json.loads((prior/"audit-v1.json").read_bytes())["flags"]
    lib=ROOT/archive
    cc=NDK/"aarch64-linux-android28-clang++"
    cases=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android"/("run-20261221-"+stamp)/"vu-cases.bin"
    test=SRC/"test_toca_normal.cpp"
    for path in (SRC,BUILD,lib,cases,test,cc,NDK/"llvm-objdump",NDK/"llvm-ar",
                 *(Path(f[2:]) for f in opts if f.startswith("-I"))):
        if not path.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    if file_hash(cases)!=corpus or "-ffp-contract=off" not in opts or "/mnt/" in str(opts):
        raise ValueError("different flags or VUC1 capture")
    if proof: shadow(ROOT,key,proof)
    schedules,original=base.schedules(ROOT,key)
    code,table=mask.generate(ROOT,key)
    candidate=code+WRAPPER
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work=Path(tmp)
        def run(*cmd,stdin=None):
            return subprocess.check_output(cmd,cwd=work,env=dict(os.environ,TMPDIR=tmp),stdin=stdin,timeout=420)
        def register(ns,label):
            entries=",".join(f"{{0x{k}ull,{ns}::vu1_{k},1}}" for k in schedules)
            return (f"\nvoid register_{label}_vu(){{const ps2::vu::Program p[]={{{entries}}};"
                    f"ps2::vu::register_programs(p,{len(schedules)});}}\n")
        fixture=fixtures(key)
        for name,value in fixture.items(): (work/name).write_text(value)
        (work/"stock.cpp").write_text('#include "ps2/vu_ops.hpp"\nnamespace mobile_gen {\n'
            'using namespace ps2; using namespace ps2::vuops;\n'+"\n".join(schedules.values())+
            "\n}\n"+register("mobile_gen","mobile"))
        (work/"portable.cpp").write_text(candidate+register("toca_normal","leaf"))
        flags=(["-U__SSE2__","-U__SSE4_1__","-DPS2_VU_NO_DAZ","-DTOCA_NORMAL_SWEEP"] if proof else
               ["-mavx2","-O1","-fsanitize=address,undefined","-fno-sanitize-recover=all"])
        if not proof and (BUILD/"clang-rt-18").exists():
            resource=Path(run("clang++-18","--print-resource-dir").decode().strip())
            flags.extend(["-resource-dir="+str(BUILD/"clang-rt-18"),"-isystem",str(resource/"include")])
        includes=["-I"+str(SRC),"-I."]
        run("clang++-18",*opts,*includes,*flags,f"-DPROGRAM_COUNT={len(schedules)}",
            test,"portable.cpp","stock.cpp","-o","portable")
        with cases.open("rb") as f:
            test_run=subprocess.run(["./portable"],cwd=work,stdin=f,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=180)
        if test_run.returncode:
            print(test_run.stdout.decode(errors="replace")[-2000:])
            test_run.check_returncode()
        lines=test_run.stdout.decode().splitlines()
        print(key,flags,lines,flush=True)
        if sorted(lines)!=sorted(expected(key)+([SWEEP] if proof else [])): raise ValueError("different VUC1 results")
        evidence=dict(key=key,inputs=mask.inputs(ROOT,key),parent=device.ARM[key],corpus=corpus,
                      control=control,builder=file_hash(Path(__file__)),test=file_hash(test),
                      fixtures={p:file_hash(work/p) for p in fixture},portable=expected(key),flags=opts)
        sanitized=BUILD/(key+"-normal-sanitized-v2.json")
        if not proof:
            save_audit(sanitized,dict(evidence,sanitizer=flags))
            print(sanitized,file_hash(sanitized))
            return
        prior=json.loads(sanitized.read_bytes())
        if "-fsanitize=address,undefined" not in prior.pop("sanitizer") or prior!=evidence:
            raise ValueError("portable result differs from the AVX2 sanitizer")
        (work/"vu1_table.cpp").write_text(original)
        run(cc,*opts,"-Dgen=mobile_gen","-Dregister_generated_vu=register_mobile_vu","-c","vu1_table.cpp","-o","stock.o")
        if run(NDK/"llvm-ar","p",lib,"vu1_table.o")!=(work/"stock.o").read_bytes():
            raise ValueError("different VU registration")
        asm={}
        for arm,source in (("stock",None),("or",base.generate(ROOT,key)[0]+WRAPPER),("mask",candidate)):
            path=lib
            if source:
                (work/"normal.cpp").write_text(source+table)
                path="leaf.o"
                run(cc,*opts,*includes,"-Dgen=mobile_gen","-Dregister_generated_vu=register_leaf_vu","-c","normal.cpp","-o",path)
            text=run(NDK/"llvm-objdump","-drC","--no-show-raw-insn",path).decode()
            asm[arm]=disassembly(text,key,"toca_normal" if source else "mobile_gen")
            totals=Counter()
            for row in asm[arm].values(): totals.update(row["ops"])
            print(arm,sum(totals.values()),sum(v["stack"] for v in asm[arm].values()),
                  {op:totals[op] for op in ("fcmge","cmtst","umin","umax","orn")})
        for label,row in asm["mask"].items():
            if (not all(row["ops"][op] for op in ("cmtst","umin","umax")) or
                    row["ops"]["fcmge"]>=asm["stock"][label]["ops"]["fcmge"] or
                    any(v[label]["kick_sites"]!=row["kick_sites"] for v in asm.values())):
                raise ValueError("missing integer cleanup or changed kick sites: "+label)
        run(cc,*opts,*includes,"-DPROGRAM_COUNT=68","-static-libstdc++",test,"leaf.o",lib,"-o","check-leaf")
        out=BUILD/f"{key}-normal-arm-v2"
        out.mkdir(exist_ok=True)
        files={k:file_hash(work/k) for k in ("leaf.o","check-leaf")}
        for name,h in files.items():
            path=out/name
            if not path.exists(): (work/name).replace(path)
            if file_hash(path)!=h: raise ValueError("different NDK output")
        receipt=out/"audit-v1.json"
        save_audit(receipt,dict(evidence,shadow=proof,source=file_hash(work/"normal.cpp"),files=files,
                                sanitized=file_hash(sanitized),disassembly=asm,sweep=SWEEP))
        print(receipt,file_hash(receipt),files)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=CASES)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check",action="store_true")
    mode.add_argument("--shadow",metavar="SHA256")
    args=p.parse_args()
    if not args.check and not re.fullmatch("[0-9a-f]{64}",args.shadow): p.error("expected a drive SHA256")
    build(args.key,args.shadow)
