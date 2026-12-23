"""Verify the VU1 output conversion on native hosts, then inspect the shared NDK object."""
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
import toca_fixed as fixed
from toca_leaf_arm import BUILD,CONFIG,NDK,ROOT,SRC
import toca_leaf_device as leaf
import toca_normal_arm as common
from toca_recip_arm import CASES


WRAPPER="\nvoid toca_leaf_report(bool enabled){ toca_fixed::report(enabled); }\n"
TEST=SRC/"test_toca_fixed.cpp"
SWEEP="fixed sweep=4294967296 fractions=0,4"


def shadow(stage,key,digest):
    from sound_audit import check_vif1
    from toca_frontend import RECEIPTS
    root=stage/"ordered-host"
    binary=root/f"{key}-fixed-v1"
    folder=root/(binary.name+"-60s")
    control=root/f"{key}-frontend-v1-60s/audit-v1.json"
    if file_hash(folder/"audit-v1.json")!=digest or file_hash(control)!=RECEIPTS[key]:
        raise ValueError("unverified FTOI coverage")
    data=json.loads((folder/"audit-v1.json").read_bytes())
    base=json.loads(control.read_bytes())
    plan=json.loads((folder/"launch.json").read_bytes())
    log=(folder/"host.log").read_text(errors="replace")
    check_vif1(log,CONFIG[key][0])
    if (plan["fixed"]!=fixed.inputs(stage,key) or data["census"]!=RECEIPTS[key] or
            plan["census"]!=RECEIPTS[key] or plan["inputs"][binary.name]!=file_hash(binary) or
            any(file_hash(folder/n)!=h for n,h in data["sources"].items()) or
            any(data[k]!=base[k] for k in ("geometry","starts","unpacks","game")) or
            any(data["sources"][k]!=base["sources"][k] for k in ("geometry.txt","frontend.txt","spu2.txt","rig-gif.bin")) or
            data["fast"]!=fixed.coverage(log,key,base["blocks"])):
        raise ValueError("changed conversion sites, kicks or inputs")
    return data


def fixtures(key):
    source=SRC/"test_toca_normal.cpp"
    if (file_hash(source)!="98d6d3101f2d145416c91ff6b187490f1885c8b67cf4d33a4de5bf681dcef5fd" or
            file_hash(SRC/"toca_normal_arm.py")!="be28fa9400678e55204390e703b4f6adca861c15ddfff16ddc48ec3928bad86f"):
        raise ValueError("different case or kick checks")
    base=common.fixtures(key)
    main="int main(){"+source.read_text().split("int main(){")[1]
    return {"vu_case.hpp":once(base["vu_case.hpp"],"normal: %s","fixed: %s"),"targets.hpp":base["targets.hpp"],
            "vu_main.hpp":once(main,"normal vectors=275968 cases=","fixed cases=")}


def expected(key):
    return ["fixed lanes=274432 fractions=0,4",*[line.replace("normal vectors=275968","fixed").replace("normal","fixed")
                                                for line in common.expected(key)]]


def evidence(stage,key,opts,proof):
    return dict(key=key,inputs=fixed.inputs(stage,key),shadow=proof,parent=leaf.ARM[key],
                control=CONFIG[key][3],corpus=CONFIG[key][4],flags=opts,portable=expected(key),sweep=SWEEP,
                builder=file_hash(Path(__file__)),test=file_hash(TEST),
                fixtures={n:hashlib.sha256(v.encode()).hexdigest() for n,v in fixtures(key).items()})


def disassembly(text,key,stock):
    rows=common.disassembly(text,key,"toca_fixed")
    for ident,(zero,four) in zip(fixed.PROGRAMS[key],fixed.SITES[key],strict=True):
        for label in (ident,ident+"_c"):
            start,=re.finditer(r"^[0-9a-f]+ <toca_fixed::vu1_"+label+r"\(.*\)>:$",text,re.M)
            body=text[start.start():].split("\n\n")[0]
            conversions=re.findall(r"\bfcvtzs\s+v\d+\.4s, v\d+\.4s(?:, #(?:0x)?(\d+))?\s*$",body,re.M)
            counts=Counter(conversions)
            # Other VU operations also use FCVTZS. Stock has one FCMGT
            # per generic FTOI; the new sites each have one UMIN instead.
            prior=stock[label]["ops"]
            extra=prior["fcvtzs"]-zero-four
            ops=rows[label]["ops"]
            if (extra<0 or prior["fcmgt"]!=zero+four or prior.get("umin",0) or
                    counts!=Counter({"":zero+extra,"4":four}) or ops["fcvtzs"]!=prior["fcvtzs"] or
                    ops.get("fcmgt",0) or ops.get("umin")!=zero+four or ops["smin"]<zero+four):
                raise ValueError("different signed fixed-point opcodes "+label+" "+str(counts))
            rows[label].update(ftoi0=zero,ftoi4=four,other_fcvtzs=extra)
    return rows


def build(key,proof):
    game,stamp,_,_,corpus,_=CONFIG[key]
    prior,archive,_=leaf.build(ROOT,key)
    opts=json.loads((prior/"audit-v1.json").read_bytes())["flags"]
    lib=ROOT/archive
    cc=NDK/"aarch64-linux-android28-clang++"
    cases=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android"/("run-20261221-"+stamp)/"vu-cases.bin"
    for path in (SRC,BUILD,lib,cases,TEST,cc,NDK/"llvm-objdump",NDK/"llvm-ar",BUILD/"clang-rt-18",
                 *(Path(f[2:]) for f in opts if f.startswith("-I"))):
        if not path.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    if file_hash(cases)!=corpus or "-ffp-contract=off" not in opts or "/mnt/" in str(opts):
        raise ValueError("different flags or VUC1 capture")
    shadow(ROOT,key,proof)
    schedules,original=fixed.schedules(ROOT,key)
    code,table=fixed.generate(ROOT,key)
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
        (work/"portable.cpp").write_text(candidate+register("toca_fixed","leaf"))
        resource=Path(run("clang++-18","--print-resource-dir").decode().strip())
        sanitizer=["-mavx2","-O1","-fsanitize=address,undefined","-fno-sanitize-recover=all",
                   "-resource-dir="+str(BUILD/"clang-rt-18"),"-isystem",str(resource/"include")]
        portable=["-U__SSE2__","-U__SSE4_1__","-DPS2_VU_NO_DAZ","-DTOCA_FIXED_SWEEP"]
        includes=["-I"+str(SRC),"-I."]
        data=evidence(ROOT,key,opts,proof)
        for flags in (sanitizer,portable):
            run("clang++-18",*opts,*includes,*flags,f"-DPROGRAM_COUNT={len(schedules)}",
                TEST,"portable.cpp","stock.cpp","-o","portable")
            with cases.open("rb") as f:
                test=subprocess.run(["./portable"],cwd=work,stdin=f,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
            lines=test.stdout.decode(errors="replace").splitlines()
            print(key,flags[0],lines[:4],flush=True)
            test.check_returncode()
            if sorted(lines)!=sorted(data["portable"]+([SWEEP] if flags==portable else [])):
                raise ValueError("incomplete FTOI corpus or arithmetic sweep")
        (work/"vu1_table.cpp").write_text(original)
        run(cc,*opts,"-Dgen=mobile_gen","-Dregister_generated_vu=register_mobile_vu","-c","vu1_table.cpp","-o","stock.o")
        if run(NDK/"llvm-ar","p",lib,"vu1_table.o")!=(work/"stock.o").read_bytes():
            raise ValueError("different stock VU table")
        (work/"fixed.cpp").write_text(candidate+table)
        run(cc,*opts,*includes,"-Dgen=mobile_gen","-Dregister_generated_vu=register_leaf_vu",
            "-c","fixed.cpp","-o","leaf.o")
        asm={}
        for label,path in (("stock",lib),("fixed","leaf.o")):
            text=run(NDK/"llvm-objdump","-drC","--no-show-raw-insn",path).decode()
            asm[label]=disassembly(text,key,asm["stock"]) if label=="fixed" else common.disassembly(text,key,"mobile_gen")
            rows=list(asm[label].values())
            print(key,label,[sum(r.get(k,0) for r in rows) for k in ("instructions","stack","ftoi0","ftoi4")],flush=True)
        if any(v["kick_sites"]!=asm["stock"][n]["kick_sites"] for n,v in asm["fixed"].items()):
            raise ValueError("different kick sites")
        run(cc,*opts,*includes,"-DPROGRAM_COUNT=68","-static-libstdc++",TEST,"leaf.o",lib,"-o","check-leaf")
        out=BUILD/f"{key}-fixed-arm-v1"
        out.mkdir(exist_ok=True)
        files={k:file_hash(work/k) for k in ("leaf.o","check-leaf")}
        for name,h in files.items():
            path=out/name
            if not path.exists(): (work/name).replace(path)
            if file_hash(path)!=h: raise ValueError("different NDK output")
        receipt=out/"audit-v1.json"
        save_audit(receipt,dict(data,source=file_hash(work/"fixed.cpp"),files=files,
                                sanitizer=sanitizer,non_daz=portable,disassembly=asm))
        print(receipt,file_hash(receipt),files,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=CASES)
    p.add_argument("--shadow",required=True)
    args=p.parse_args()
    if not re.fullmatch("[0-9a-f]{64}",args.shadow): p.error("expected a reviewed drive SHA256")
    build(args.key,args.shadow)
