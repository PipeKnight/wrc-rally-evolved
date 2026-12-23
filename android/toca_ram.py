"""Specialize direct RAM accesses in the 32 most sampled generated EE units per game."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess

from pilot_manifest import file_hash
from profile_frontend import once


SRC=Path(__file__).resolve().parent
CONFIG={
    "dtm":("toca2","035801","f62c3568abc3d4d4288658b86a610ca676e91dc55a7fd3aacd7365ec62221303",
           "4607cee1b6f9351781409a94bdcebd942dd46d406d294722d45781ff2d2518a6",207,2673,1863),
    "osc":("toca3","041244","44f1068afdc3d4381988422ee81430922e4212bb2167244d7f147829838cc618",
           "46e5f2f4061ec7da62bc821a37efd8256769eab0e72a9d6253908d47e99b7238",224,3303,2033),
}
HEADERS="27ecfe14c719c541b9ab669fd5594176e53234c75f70dd4dda3284f0b79552b1"
MEMORY="8d1cc7320352e791898479f1b97bde4b65bedf58b31c9bc2d02766bec9a0bbc7"
DIRECT=re.compile(r"\b(?:ld|st)(?:8|16|32|64|128)(?=\()")


def selection(key):
    game,stamp,sha,_,_,total,selected=CONFIG[key]
    root=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android"
    path=root/("toca-samples-20261223-"+stamp)/"samples-v1.json"
    if file_hash(path)!=sha: raise ValueError("different producer samples")
    hits=Counter()
    for name,n in json.loads(path.read_bytes())["totals"]["main"].items():
        match=re.fullmatch(r"gen::unit_([0-9A-F]{4})\(ps2::Cpu&, unsigned int, unsigned int\)",name)
        if match: hits[match[1]]+=n
    keys=sorted(hits,key=lambda k:(-hits[k],k))[:32]
    if len(keys)!=32 or sum(hits.values())!=total or sum(hits[k] for k in keys)!=selected:
        raise ValueError("different generated EE workload")
    return keys


def tree(paths):
    return hashlib.sha256("".join(p.name+" "+file_hash(p)+"\n" for p in sorted(paths)).encode()).hexdigest()


def inputs(root,key):
    game,_,samples,sources,count,*_=CONFIG[key]
    folder=root/game
    include=root/"engine/runtime/include/ps2"
    memory=root/"engine/runtime/src/memory.cpp"
    files=list(folder.iterdir())
    headers=list(include.glob("*.hpp"))
    if (len(files)!=count+2 or tree(files)!=sources or tree(headers)!=HEADERS or file_hash(memory)!=MEMORY or
            any(not p.resolve(strict=True).is_relative_to(Path.home()) for p in (*files,*headers,memory,SRC))):
        raise ValueError("different or non-native EE translation")
    return dict(game=game,units=selection(key),samples=samples,sources=sources,headers=HEADERS,memory=MEMORY,
                generator=file_hash(SRC/"toca_ram.py"),helper=file_hash(SRC/"toca_ram.hpp"))


def symbol(unit,kind="unit"):
    name=kind+"_"+unit
    return f"_ZN3gen{len(name)}{name}ERN3ps23CpuEjj"


def clone(text,u):
    """Keep the original table and in-unit recursion. Cross-unit calls use the shared selectors."""
    begin=text.index("void unit_"+u+"(")
    header,sep,_=text[:begin].partition("const std::uint16_t entries_"+u+"[4096]")
    if (not sep or not re.fullmatch(r'#include "units.hpp"\n#include "ps2/wide.hpp"\n'
                                    r'(?:#include "ps2/disc.hpp"\n)?\nnamespace gen \{\n\nusing namespace ps2;\n\n',header) or
            text.count("void unit_")!=1 or not text.endswith("\n}\n")):
        raise ValueError("unexpected generated EE format")
    body=text[begin:].replace("unit_"+u+"(","ram_"+u+"(")
    if re.search(r"[:.](?:ld|st)(?:8|16|32|64|128)\(",body): raise ValueError("qualified EE access")
    matches=Counter(DIRECT.findall(body))
    if not matches: raise ValueError("no EE memory operations")
    body=DIRECT.sub(lambda m:"toca_ram::"+m[0],body)
    return '#include "toca_ram.hpp"\n'+header+body,dict(sorted(matches.items()))


def selectors(units):
    if len(set(units))!=32 or len(units)!=32: raise ValueError("wrong EE selection")
    code='#include "units.hpp"\n#include "toca_ram.hpp"\nnamespace gen {\n'
    for i,u in enumerate(units):
        args="ps2::Cpu& c,std::uint32_t e,std::uint32_t d"
        code+=f"""void orig_{u}({args});
void ram_{u}({args});
void unit_{u}({args}){{
    ++toca_ram::visits[{i}];
    if(toca_ram::enabled) {{ [[clang::musttail]] return ram_{u}(c,e,d); }}
    [[clang::musttail]] return orig_{u}(c,e,d);
}}
"""
    return code+"}\n"


def prepare(work,folder,u,archive,ar,objcopy):
    """Rename only the object's own entry. Data, jump tables and all other symbols stay shared."""
    name=f"unit_{u}.cpp"
    old=work/("unit_"+u+".o")
    old.write_bytes(subprocess.check_output([ar,"p",archive,name+".o"]))
    original=file_hash(old)
    stock=work/("orig_"+u+".o")
    subprocess.run([objcopy,"--redefine-sym",symbol(u)+"="+symbol(u,"orig"),old,stock],check=True)
    source,counts=clone((folder/name).read_text(),u)
    path=work/("ram_"+u+".cpp")
    path.write_text(source)
    return path,stock,dict(original=original,sites=counts,clone=file_hash(path))


def shadow(work,key):
    from toca_frontend import host,instrument
    paths=instrument(work)
    proof=inputs(host.BUILD.parent,key)
    folder=host.BUILD.parent/proof["game"]
    archive=host.BUILD/f"{key}-ee/libps2game.a"
    main=work/"main.cpp"
    code=once(main.read_text(),"    ps2::run();","    if(geometry::enabled) std::abort();\n    toca_ram::enabled=true;\n    ps2::run();")
    code=once(code,"    render.join();","    render.join();\n    toca_ram::report();")
    a="        toca_frontend::boundary(f);"
    code=once(code,a,a+"\n        toca_ram::boundary(f);")
    main.write_text('#define TOCA_RAM_SHADOW\n#include "toca_ram.hpp"\n'+code)
    def build(u):
        source,stock,_=prepare(work,folder,u,archive,"ar","objcopy")
        obj=source.with_suffix(".o")
        subprocess.run(["clang++-18","-std=gnu++20","-O1","-mavx2","-ffp-contract=off","-DNDEBUG","-DTOCA_RAM_SHADOW",
                        "-I",folder,"-I",host.ENGINE/"runtime/include","-I",SRC,"-c",source,"-o",obj],check=True)
        return stock,obj
    with ThreadPoolExecutor(max_workers=5) as pool:
        for pair in pool.map(build,proof["units"]): paths.extend(pair)
    bridge=work/"ee_select.cpp"
    bridge.write_text("#define TOCA_RAM_SHADOW\n"+selectors(proof["units"]))
    return [*paths,"-I"+str(folder),bridge]


def receipt(log,enabled):
    row,=[s for s in log.splitlines() if s.startswith("[toca-ram]")]
    tag,on,*values=row.split()
    visits=list(map(int,values))
    if (type(enabled)!=bool or tag!="[toca-ram]" or on!=str(int(enabled)) or len(visits)!=32 or min(visits)<=0):
        raise ValueError("wrong generated EE arm or unit count")
    return visits


def coverage(log,blocks):
    lines=[s for s in log.splitlines() if s.startswith("[ram-check]")]
    names=("reads","other_reads","writes","other_writes")
    prior=[0]*4
    checks=[]
    for line,block in zip(lines,blocks,strict=True):
        tag,end,*raw=line.split()
        totals=list(map(int,raw))
        delta=[a-b for a,b in zip(totals,prior,strict=True)]
        if tag!="[ram-check]" or int(end)!=block["first"]+100 or min(delta)<0 or min(delta[::2])==0:
            raise ValueError("wrong EE block boundary or coverage")
        checks.append(dict(first=block["first"],**dict(zip(names,delta))))
        prior=totals
    if not checks or min(prior)<=0: raise ValueError("missing EE memory paths")
    return dict(blocks=checks,visits=receipt(log,True),**dict(zip(names,prior)))
