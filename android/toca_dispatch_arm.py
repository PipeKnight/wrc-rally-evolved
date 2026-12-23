"""Reproduce the matrix v1 object and change only the cold helper's ARM64 calling convention."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import tempfile

from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
import toca_leaf
from toca_leaf_arm import ROOT,BUILD,CONFIG,NDK,SRC,inspect
import toca_leaf_device as device
import toca_matrix
import toca_matrix_arm


def differential(key):
    source=toca_matrix_arm.test_source(key)
    source=once(source,"table[2];","table[4];").replace("table[1]","table[arm]")
    source=once(source,"static int arm;","""static int arm;
static bool timed=false;
static std::vector<Case> cases;""")
    source=once(source,"void kick(int unit,U dest){","""void kick(int unit,U dest){
    if(timed){ ++kicks; return; }""")
    source=once(source,"""int main(){
    register_mobile_vu();
    arm=1;
    register_leaf_vu();""","static void verify(){")
    source=once(source,"        ++count;","        ++count;\n        if(arm==1) cases.push_back(c);")
    return once(source,"    toca_leaf_report(true);","")


def payload(path):
    """Include all loadable bytes, COMDAT groups and relocation records in the comparison."""
    data=path.read_bytes()
    if data[:6]!=b"\x7fELF\x02\x01" or struct.unpack_from("<HH",data,16)!=(1,183):
        raise ValueError("not a relocatable ARM64 object")
    start=struct.unpack_from("<Q",data,40)[0]
    stride,n=struct.unpack_from("<HH",data,58)
    if stride!=64 or not n or start+n*stride>len(data): raise ValueError("invalid sections")
    sections=[]
    for i in range(n):
        _,kind,flags,_,offset,size,link,info,align,_=struct.unpack_from("<IIQQQQIIQQ",data,start+i*stride)
        if kind in (0,2,3): continue
        if kind!=8 and offset+size>len(data): raise ValueError("truncated section")
        sections.append((i,kind,flags,size,link,info,align,b"" if kind==8 else data[offset:offset+size]))
    if not any(row[2]&4 for row in sections): raise ValueError("missing text")
    return sections


def namespace(path,out,label,run):
    """Do not let the linker coalesce two different ABIs of Matrix::original."""
    def definitions(obj):
        return {s.split()[-1] for s in run(NDK/"llvm-nm","--extern-only","--defined-only",obj).splitlines()}
    names=definitions(path)
    if (len(names)!=6 or not any("Matrix8original" in s for s in names)
            or not {"_Z16register_leaf_vuv","_Z16toca_leaf_reportb"}<=names):
        raise ValueError("unexpected external definitions")
    run(NDK/"llvm-objcopy",*["--redefine-sym="+s+"="+label+s for s in sorted(names)],path,out)
    if definitions(out)!={label+s for s in names} or payload(path)!=payload(out):
        raise ValueError("changed object code or relocations")


def build(key):
    leaf,lib,_=device.build(ROOT,key)
    matrix,_,_=device.build(ROOT,key,matrix=True)
    meta=json.loads((matrix/"audit-v1.json").read_bytes())
    ident,pc,_,_=toca_leaf.LEAVES[key]
    base=ROOT/"engine/runtime/src"
    vu=BUILD/(key+"-vu")
    opts=meta["flags"]
    cc=NDK/"aarch64-linux-android28-clang++"
    for p in (leaf,matrix,ROOT/lib,cc,base,vu/"vu1_000.cpp",vu/"vu1_table.cpp",SRC,BUILD,
              *(Path(f[2:]) for f in opts if f.startswith("-I"))):
        if not p.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native input")
    if "-ffp-contract=off" not in opts or "/mnt/" in str(opts): raise ValueError("different flags")
    table=once((vu/"vu1_table.cpp").read_text(),f"vu1_{ident}, 1}}",f"toca_leaf::vu1_{ident}, 1}}")
    candidate=toca_matrix.specialize(toca_leaf.generate(base,vu/"vu1_000.cpp",key),key)
    report=r"""
#include <cstdio>
void toca_leaf_report(bool enabled){
    std::fprintf(stderr,"[toca-leaf] %u %016llX %llu %llu\n",unsigned(enabled),
                 (unsigned long long)toca_leaf::key,(unsigned long long)toca_leaf::calls,
                 (unsigned long long)toca_leaf::fallback);
}
"""
    out=BUILD/f"{key}-dispatch-arm-v1"
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        work=Path(tmp)
        def run(*cmd):
            return subprocess.check_output(cmd,cwd=work,text=True)
        (work/"matrix.cpp").write_text(candidate+report+table)
        if file_hash(work/"matrix.cpp")!=meta["source"]: raise ValueError("different matrix translation")
        opts=[*opts,"-I"+str(SRC)]
        header=(SRC/"toca_matrix.hpp").read_text()
        asm={}
        for label,convention in (("matrix","noinline,cold"),("retained","noinline,cold,preserve_all")):
            (work/"toca_matrix.hpp").write_text(once(header,"noinline,cold",convention))
            run(cc,*opts,"-Werror=ignored-attributes","-Dgen=mobile_gen","-Dregister_generated_vu=register_leaf_vu",
                "-c","matrix.cpp","-o","leaf.o")
            text=run(NDK/"llvm-objdump","-drC","--no-show-raw-insn","leaf.o")
            symbol="toca_leaf::vu1_"+ident
            data=inspect(text,symbol)
            if label=="matrix" and (file_hash(work/"leaf.o")!=device.MATRIX_OBJECT[key] or
                                    data!=meta["disassembly"]["matrix"]):
                raise ValueError("matrix v1 did not reproduce")
            body=text.split("<"+symbol+"(",1)[1].split("\n\n")[0]
            if not data["ops"]["udiv"] or body.count("::original(")!=len(toca_matrix.GROUPS[key][1]):
                raise ValueError("missing integer division or cold branch")
            obj=work/(label+".o")
            namespace(work/"leaf.o",obj,label,run)
            asm[label]=dict(data,stack_before_kick=body.split("ps2::vu::kick(",1)[0].count("[sp"),
                            object=file_hash(work/"leaf.o"),renamed=file_hash(obj))
        (work/"dispatch_cases.hpp").write_text(differential(key))
        run(cc,*opts,"-I"+tmp,"-DLEAF_KEY=0x"+ident+"ull","-DLEAF_PC=0x"+pc,"-static-libstdc++",
            SRC/"toca_dispatch.cpp",leaf/"leaf.o","matrix.o","retained.o",ROOT/lib,"-o","dispatch")
        files={n:file_hash(work/n) for n in ("dispatch","leaf.o")}
        out.mkdir(exist_ok=True)
        for n,h in files.items():
            path=out/n
            if not path.exists(): (work/n).replace(path)
            if file_hash(path)!=h: raise ValueError("different diagnostic output")
        receipt=out/"audit-v1.json"
        save_audit(receipt,dict(control=meta["control"],corpus=meta["corpus"],source=meta["source"],
                   leaf=device.ARM[key],matrix=device.MATRIX_ARM[key],builder=file_hash(Path(__file__)),
                   driver=file_hash(SRC/"toca_dispatch.cpp"),test=file_hash(work/"dispatch_cases.hpp"),
                   retained_header=file_hash(work/"toca_matrix.hpp"),files=files,disassembly=asm))
        print(key,file_hash(receipt),files,[(k,v["instructions"],v["stack"],v["stack_before_kick"]) for k,v in asm.items()])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=CONFIG)
    build(p.parse_args().key)
