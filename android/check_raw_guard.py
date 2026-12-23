"""Replay private RAW1 inputs through the actual C++ selector and challenge the v21 gates."""
import ctypes
from pathlib import Path
import subprocess
import tempfile

from dtm_raw import PGS,ROOT
from gs_series import ordered_receipt,raw_population
from pilot_manifest import file_hash
from rig_report import save_audit
import toca_raw as raw


SOURCE=Path(__file__).resolve().parent
WRAPPER=r'''
#include <span>
#include "ordered_strip.hpp"
struct Range { std::uint64_t lo,hi; };
extern "C" bool select_raw(const unsigned* p,unsigned n,const unsigned* s,unsigned count,
                           const unsigned* mip,const Range* ranges,unsigned nr){
    return ordered_strip::raw_prefix(p,n,s,count,mip,std::span(ranges,nr));
}
'''


def validate(lib):
    def select(prims,setups,mips,reads):
        def pack(fmt,rows): return b"".join(fmt.pack(*row) for row in rows)
        return lib.select_raw(pack(raw.PRIM,prims),len(prims),pack(raw.SETUP,setups),len(setups),
                              pack(raw.MIP,mips) if mips else None,pack(raw.READ,reads),len(reads))
    totals={}
    rejected=0
    for label,folder,count,wanted in (("dtm","dtm-raw-v1-26",1407,True),(8700,"toca-raw-pgs-v1-8700",104,True),
                                       ("osc","osc-raw-v1-15",600,False),(6100,"toca-raw-pgs-v1-6100",54,False)):
        path=ROOT/folder/"raster.log.gz"
        if file_hash(path)!=raw.JOURNALS[label]: raise ValueError("unexpected selector input")
        n=0
        for h,p,s,m,r,snap in raw.rows(path):
            if snap or select(p,s,m,r)!=wanted: raise ValueError(f"{label} {h[:3]}: wrong raw decision")
            n+=1
            if not wanted or not m or rejected: continue
            args=[p,s,m,r]
            suffix=next(i for i,row in enumerate(p) if row[0])
            # Move one edge or source, break order, permit a depth write,
            # alter FBA, force a decoded read or alias the draw/Z planes.
            mutations=[
                (0,0,15,p[0][15]+1),(0,1,2,p[0][2]),(0,0,3,p[0][3]+1),
                (0,0,24,0xffffff),(0,0,13,p[0][13]^0x1000000),(0,suffix,1,1),
                (0,suffix,0,0),(0,0,0,len(s)),(0,0,18,p[0][18]-1),
                (1,0,0,s[0][0]^32),(1,0,7,s[0][7]^0x80000),(1,0,12,4096-s[0][1]),
                (1,0,24,0),(1,0,25,s[0][25]+4),(1,1,12,8192),(1,1,22,2048),
                (1,1,30,s[1][30]+8192),(1,1,35,0),(1,1,39,0xffffffff),
                (2,0,0,0x80000010),(2,1,0,m[1][0]^1),
                (3,0,1,r[0][1]-4),(3,1,0,2<<20),(3,1,1,(4<<20)+4),
            ]
            for group,row,word,value in mutations:
                trial=args.copy()
                trial[group]=args[group].copy()
                item=list(trial[group][row])
                if item[word]==value: raise ValueError("ineffective fault")
                item[word]=value
                trial[group][row]=tuple(item)
                if select(*trial): raise ValueError(f"unsafe raw selection at {group}/{row}/{word}")
                rejected+=1
            for ranges in ([],r[:1],r+[(0,1<<20)]):
                if select(p,s,m,ranges): raise ValueError("unverified texture union")
                rejected+=1
        if n!=count: raise ValueError("missing raw journal rows")
        totals[label]=n
    if not rejected: raise ValueError("missing mixed suffix test")
    return totals,rejected


def check_receipts(path,mode,suite,tag,population):
    text=path.read_text()
    if ordered_receipt(text,mode,suite=suite)[tag]!=population("micro"): raise ValueError("wrong micro control")
    count=0
    for marker in (f"[{tag}-test]","[tile-test]",f"[ordered-{tag}]","[ordered-suite]"):
        line,=[s for s in text.splitlines() if s.startswith(marker)]
        damaged=["",line+"\n"+line]
        for token in line.split()[1:]:
            key,value=token.split("=")
            damaged.append(line.replace(token,f"{key}={int(value)+1}"))
        for replacement in damaged:
            try: ordered_receipt(text.replace(line,replacement),mode,suite=suite)
            except ValueError: count+=1
            else: raise ValueError(f"accepted corrupted {marker} receipt")
    return count


def selector(wrapper):
    with tempfile.TemporaryDirectory() as work:
        so=Path(work)/"selector.so"
        subprocess.run(["clang++-18","-std=c++20","-O2","-fsanitize=undefined","-fno-sanitize-recover=all",
                        "-Wall","-Werror","-fPIC","-shared","-I",SOURCE,"-x","c++","-","-o",so],
                        input=wrapper.encode(),check=True)
        ctypes.CDLL("libubsan.so.1",mode=ctypes.RTLD_GLOBAL)
        return ctypes.CDLL(str(so))


if __name__=="__main__":
    lib=selector(WRAPPER)
    lib.select_raw.restype=ctypes.c_bool
    counts,bad=validate(lib)
    corrupt=check_receipts(PGS/"0-62.txt",62,21,"raw",raw_population)
    result=dict(journals=counts,rejected=bad,corrupt_receipts=corrupt,header=file_hash(SOURCE/"ordered_strip.hpp"))
    save_audit(PGS/"guard-v21.json",result)
    print(result)
