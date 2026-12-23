"""Replay DUL1 through the v22 C++ predicate, including the mixed checkpoint and mask faults."""
import ctypes
import os

from check_raw_guard import SOURCE,check_receipts,selector
from dtm_dual import MIXED,PGS,ROOT
from gs_series import dual_population
from pilot_manifest import file_hash
from rig_report import save_audit
import toca_dual
from toca_raw import SETUP


WRAPPER=r'''
#include <span>
#include "ordered_strip.hpp"
extern "C" bool select_dual(const unsigned* s,unsigned count){
    return ordered_strip::dual_material(s,count);
}
'''


def validate():
    lib=selector(WRAPPER)
    lib.select_dual.argtypes=(ctypes.c_char_p,ctypes.c_uint)
    lib.select_dual.restype=ctypes.c_bool
    def selected(states):
        return lib.select_dual(b"".join(SETUP.pack(*row) for row in states),len(states))
    totals={}
    faults=0
    for label,folder,count in (("dtm","dtm-dual-v1-26",1699),(8700,"toca-dual-pgs-v1-8700",104)):
        path=ROOT/folder/"raster.log.gz"
        if file_hash(path)!=toca_dual.JOURNALS[label]: raise ValueError("wrong DUL1 journal")
        good=skipped=0
        for h,_,states,*_ in toca_dual.rows(path):
            if selected(states)!=(h!=MIXED): raise ValueError(f"wrong T8 decision at {h[:4]}")
            if h==MIXED:
                skipped+=1
                continue
            good+=1
            if faults: continue
            pair=[next(s for s in states if s[0]==flag) for flag in (0x6b03,0x4b2b)]
            if not selected(pair): raise ValueError("missing positive control")
            for bad in ([],pair[:1],pair[1:],pair[:1]*2,pair[1:]*2):
                if selected(bad): raise ValueError("accepted incomplete passes")
                faults+=1
            for i,s in enumerate(pair):
                for word,mask in ((0,1),(0,8),(0,32),(0,64),(0,512),(0,8192),(4,1),(4,0xff000000),
                                  (6,1),(7,0x100),(7,0x1000),(7,0x100000),(7,1<<28),(14,7),(16,1)):
                    broken=pair.copy()
                    broken[i]=(*s[:word],s[word]^mask,*s[word+1:])
                    if selected(broken) or selected(states+[broken[i]]):
                        raise ValueError(f"accepted changed pass {i} word {word} bitmask {mask}")
                    faults+=2
        if (good,skipped)!=(count,int(label=="dtm")): raise ValueError("missing T8 draws")
        totals[label]=dict(selected=good,skipped=skipped)
    return dict(journals=totals,rejected=faults,header=file_hash(SOURCE/"ordered_strip.hpp"),
                corrupt_receipts=check_receipts(PGS/"0-63.txt",63,22,"dual",dual_population))


if __name__=="__main__":
    os.umask(0o077)
    result=validate()
    save_audit(PGS/"guard-v22.json",result)
    print(result)
