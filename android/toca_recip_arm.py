"""Verify the sampled VU1 subset against the stock VUC1 corpus and build the Android differential."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from pilot_manifest import file_hash
from rig_report import save_audit
from toca_leaf_arm import BUILD,CONFIG,NDK,ROOT,SRC,inspect
import toca_leaf_device as device
import toca_recip as recip


CASES={"dtm":[846,640,211,86],"osc":[334,318,712,100,54,92,78,18]}
TIMED={"F2B7FD5E9106CC15","007ACDE9EEAA5056"}
WRAPPER="\nvoid toca_leaf_report(bool enabled){ toca_recip::report(enabled); }\n"


def shadow(stage,key,digest):
    from sound_audit import check_vif1
    from toca_frontend import RECEIPTS
    host=stage/"ordered-host"
    folder=host/f"{key}-recip-v1-60s"
    path=folder/"audit-v1.json"
    control=host/f"{key}-frontend-v1-60s/audit-v1.json"
    if file_hash(path)!=digest or file_hash(control)!=RECEIPTS[key]:
        raise ValueError("unreviewed reciprocal shadow or census")
    data=json.loads(path.read_bytes())
    base=json.loads(control.read_bytes())
    plan=json.loads((folder/"launch.json").read_bytes())
    log=(folder/"host.log").read_text(errors="replace")
    check_vif1(log,CONFIG[key][0])
    if (plan["recip"]!=recip.inputs(stage,key) or data["census"]!=RECEIPTS[key] or
            plan["census"]!=RECEIPTS[key] or any(file_hash(folder/k)!=v for k,v in data["sources"].items()) or
            any(data[k]!=base[k] for k in ("geometry","starts","unpacks","game")) or
            any(data["sources"][k]!=base["sources"][k] for k in ("geometry.txt","frontend.txt","spu2.txt","rig-gif.bin")) or
            data["fast"]!=recip.coverage(log,key,base["blocks"])):
        raise ValueError("changed reciprocal candidate or drive")
    return data


def targets(key):
    rows=[f"constexpr bool dtm={'true' if key=='dtm' else 'false'};","constexpr Target targets[]={"]
    for (ident,(pc,_,_)),n in zip(recip.PROGRAMS[key].items(),CASES[key],strict=True):
        rows.append(f"    {{0x{ident}ull,0x{pc},{n},{int(ident in TIMED)}}},")
    return "\n".join(rows+["};",""])


def checked_lines(key,lines):
    programs=recip.PROGRAMS[key]
    n=sum(CASES[key])
    head,=[s for s in lines if s.startswith("recip pairs=")]
    header=re.fullmatch(rf"recip pairs=28672 cases={n} variants={5*n} kicks=(\d+) multiple=(\d+)",head)
    fallback,=[s for s in lines if re.fullmatch(r"\[toca-recip\] 1 [1-9]\d*",s)]
    counts=[f"[recip-program] {k} {6*c}" for k,c in zip(programs,CASES[key],strict=True)]
    if (not header or not 0<2*int(header[2])<=int(header[1]) or
            sorted(lines)!=sorted([head,fallback,*counts])):
        raise ValueError("incomplete VUC1 differential")
    return [head,fallback,*counts]


def disassembly(text,key,ns):
    result={}
    for ident in recip.PROGRAMS[key]:
        for suffix in ("","_c"):
            label=ns+"::vu1_"+ident+suffix
            start,=re.finditer(r"^[0-9a-f]+ <"+re.escape(label)+r"\(.*\)>:$",text,re.M)
            body=text[start.start():].split("\n\n")[0]
            row=inspect(body+"\n\n",label)
            row["kick_sites"]=body.count("ps2::vu::kick(")
            row["guards"]=body.count("toca_recip::original(")
            if ns=="toca_recip" and (not row["ops"]["udiv"] or not row["guards"]):
                raise ValueError("missing guarded unit quotient in "+label)
            result[ident+suffix]=row
    return result


def build(key,proof):
    game,stamp,_,control,corpus,_=CONFIG[key]
    prior,archive,_=device.build(ROOT,key)
    opts=json.loads((prior/"audit-v1.json").read_bytes())["flags"]
    lib=ROOT/archive
    cc=NDK/"aarch64-linux-android28-clang++"
    cases=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android"/("run-20261221-"+stamp)/"vu-cases.bin"
    test=SRC/"test_toca_recip.cpp"
    for path in (SRC,BUILD,lib,cases,test,cc,NDK/"llvm-objdump",NDK/"llvm-ar",
                 *(Path(f[2:]) for f in opts if f.startswith("-I"))):
        if not path.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    if file_hash(cases)!=corpus or "-ffp-contract=off" not in opts or "/mnt/" in str(opts):
        raise ValueError("different flags or VUC1 capture")
    if proof: shadow(ROOT,key,proof)
    schedules,original=recip.schedules(ROOT,key)
    code,table=recip.generate(ROOT,key)
    candidate=code+WRAPPER
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work=Path(tmp)
        def run(*cmd,stdin=None):
            return subprocess.check_output(cmd,cwd=work,env=dict(os.environ,TMPDIR=tmp),stdin=stdin,
                                           stderr=subprocess.STDOUT if stdin else None,timeout=300)
        def register(ns,label):
            entries=",".join(f"{{0x{k}ull,{ns}::vu1_{k},1}}" for k in schedules)
            return (f"\nvoid register_{label}_vu(){{const ps2::vu::Program p[]={{{entries}}};"
                    f"ps2::vu::register_programs(p,{len(schedules)});}}\n")
        (work/"targets.hpp").write_text(targets(key))
        (work/"stock.cpp").write_text('#include "ps2/vu_ops.hpp"\nnamespace mobile_gen {\n'
            'using namespace ps2; using namespace ps2::vuops;\n'+"\n".join(schedules.values())+
            "\n}\n"+register("mobile_gen","mobile"))
        (work/"portable.cpp").write_text(candidate+register("toca_recip","leaf"))
        flags=(["-U__SSE2__","-U__SSE4_1__","-DPS2_VU_NO_DAZ"] if proof else
               ["-mavx2","-O1","-fsanitize=address,undefined","-fno-sanitize-recover=all"])
        if not proof and (BUILD/"clang-rt-18").exists():
            resource=Path(run("clang++-18","--print-resource-dir").decode().strip())
            flags.extend(["-resource-dir="+str(BUILD/"clang-rt-18"),"-isystem",str(resource/"include")])
        includes=["-I"+str(SRC),"-I."]
        run("clang++-18",*opts,*includes,*flags,f"-DPROGRAM_COUNT={len(schedules)}",
            test,"portable.cpp","stock.cpp","-o","portable")
        try:
            with cases.open("rb") as f: lines=run("./portable",stdin=f).decode().splitlines()
        except subprocess.CalledProcessError as e:
            print(e.output.decode(errors="replace")[-2000:])
            raise
        print(key,flags,lines,flush=True)
        expected=checked_lines(key,lines)
        evidence=dict(key=key,inputs=recip.inputs(ROOT,key),parent=device.ARM[key],corpus=corpus,
                      control=control,builder=file_hash(Path(__file__)),test=file_hash(test),
                      targets=file_hash(work/"targets.hpp"),portable=expected,flags=opts)
        sanitized=BUILD/(key+"-recip-sanitized-v1.json")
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
        (work/"recip.cpp").write_text(candidate+table)
        run(cc,*opts,*includes,"-Dgen=mobile_gen","-Dregister_generated_vu=register_leaf_vu","-c","recip.cpp","-o","leaf.o")
        run(cc,*opts,*includes,"-DPROGRAM_COUNT=68","-static-libstdc++",test,"leaf.o",lib,"-o","check-leaf")
        asm={}
        for arm,path,ns in (("stock",lib,"mobile_gen"),("recip","leaf.o","toca_recip")):
            text=run(NDK/"llvm-objdump","-drC","--no-show-raw-insn",path).decode()
            asm[arm]=disassembly(text,key,ns)
            print(arm,[(k,v["instructions"],v["ops"]["udiv"],v["guards"],v["kick_sites"]) for k,v in asm[arm].items()])
        out=BUILD/f"{key}-recip-arm-v1"
        out.mkdir(exist_ok=True)
        files={k:file_hash(work/k) for k in ("leaf.o","check-leaf")}
        for name,h in files.items():
            path=out/name
            if not path.exists(): (work/name).replace(path)
            if file_hash(path)!=h: raise ValueError("different NDK output")
        receipt=out/"audit-v1.json"
        save_audit(receipt,dict(evidence,shadow=proof,source=file_hash(work/"recip.cpp"),files=files,
                                sanitized=file_hash(sanitized),disassembly=asm))
        print(receipt,file_hash(receipt),files)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=CASES)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check",action="store_true",help="Run AVX2 with ASan and UBSan before the portable build")
    mode.add_argument("--shadow",metavar="SHA256",help="Require this reviewed Linux drive for the Android build")
    args=p.parse_args()
    if not args.check and not re.fullmatch("[0-9a-f]{64}",args.shadow): p.error("expected a drive SHA256")
    build(args.key,args.shadow)
