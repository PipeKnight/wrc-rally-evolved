"""Reconcile DTM's two T8 passes without assuming identical coverage or depth."""
import argparse
from collections import Counter,defaultdict,deque
from functools import partial
import os

from pilot_manifest import file_hash
from rig_report import save_audit
import toca_raw as raw


MAGIC=0x314c5544
JOURNALS={
    "dtm":"70bc980866469872bcf74a41d3ba333d945ade24c33942cc905399bed68cf919",
    8700:"cf00819be3b51a2bebab63db4dd93b57c15aa052e2b6542d2c243c2322885bd4",
    5480:"7b9775ba4e6e7ef1e852946bd6ca2b29ad7d674e83c94c662defbb526fbf3025",
    6100:"2125e514e0f0f039c42bcf1bfc2570440b47db1956107a4d089838475518fa78",
}
# Physical T8 sources, including the last mip's full region.
RANGES=[(3719168,3748864),(3743744,3926016),(3923968,4019200)]
STATES={
    0xf344206:((14528,2,19,0x707,0,0,127,63),(0x8fcc01b6,0xb900,0xb910,0xb914,0,0,0,0)),
    0x1344206:((14624,8,19,0x809,0,0,0,0),(0x8fbc01b8,0x13b20,0xbba0,0xbbc0,0xbbc8,0,0,0)),
    0x1044206:((15328,4,19,0x808,0,0,0,0),(0x8fc801b8,0xbce0,0xbd20,0xbd30,0xbd34,0,0,0)),
}


def rows(path):
    return raw.rows(path,tag=MAGIC,maximum=4096,want_mobile=1)


def geometry(t):
    return (*t[1:11],t[27])


def check(h,prims,states,mips,reads,snap):
    fb,z=h[-2:]
    first=h[:4]==(0,1,318,2980751485)
    if (snap or z!=8192 or fb not in (0,4096) or
            reads!=([(3244032,3424256),(3604480,3615232)] if first else [])+RANGES or
            any(t[1] for t in prims) or {t[0] for t in prims}!=set(range(len(states)))):
        raise ValueError(f"unmatched dual input {h}")
    for s,m in zip(states,mips,strict=True):
        if (s[1:4]!=(fb,8,0) or s[5:7]!=(z,49) or s[22]>=2048 or s[23]!=0xffffff or
                s[30:]!=(fb*256,8,0,86,raw.U32,z*256,8,2048,86,0xffffff)):
            raise ValueError("different color, depth or palette")
        if s[0]==0x6b43 and first: continue
        overlay=s[7]==0x1044206
        if ((s[12:20],m)!=STATES.get(s[7]) or s[0]!=(0x4b2b if overlay else 0x6b03)
                or s[4]!=(0xff000000 if overlay else 0) or s[10:12]!=(511<<16,511<<16)
                or s[25:30]!=(s[12]*256,s[13]//2,20480,871,255)
                or s[24]!=raw.U32 and s[24]+(1<<((s[15]&255)+(s[15]>>8)))>12<<20):
            raise ValueError("different T8 material, texture footprint or Z/alpha mask")
    flags=[states[p[0]][0] for p in prims]
    split=flags.index(0x4b2b)
    if not split or any(f!=0x4b2b for f in flags[split:]) or (0x6b43 in flags)!=first:
        raise ValueError("unexpected two-pass ordering")
    return split,not first


def compare(prims,states,split):
    # Pair by coverage, FIFO for ties. This is diagnostic only: a match
    # cannot authorize reuse of a depth test, interpolation, or texture.
    base=[t for t in prims[:split] if states[t[0]][7]==0x1344206]
    suffix=prims[split:]
    left=list(map(geometry,base))
    right=list(map(geometry,suffix))
    info=Counter(same_count=len(base)==len(suffix),same_sequence=left==right,
                 permutation=Counter(left)==Counter(right),base=len(base),suffix=len(suffix))
    hits=defaultdict(deque)
    for i,k in enumerate(left): hits[k].append(i)
    for i,(k,t) in enumerate(zip(right,suffix,strict=True)):
        zero=(t[12]|t[13]|t[14])>>24==0
        area=((t[3]&65535)-(t[2]&65535)+1)*((t[3]>>16)-(t[2]>>16)+1)
        if area<=0: raise ValueError("invalid box")
        info.update(zero=zero,zero_box=area if zero else 0,suffix_box=area)
        if not hits[k]:
            info["missing"]+=1
            continue
        j=hits[k].popleft()
        b=base[j]
        info.update(paired=1,same_index=j==i,same_depth=b[24:27]==t[24:27],
                    same_gradient=b[25:27]==t[25:27],same_q=b[17:24:3]==t[17:24:3],
                    same_rgb=all(not ((x^y)&0xffffff)
                                 for x,y in zip(b[12:15],t[12:15])))
    return info


def audit(first=None):
    game="dtm" if first in (None,8700) else "osc"
    work,path,draws=raw.source(game,first,tag="dual")
    journal=work/"raster.log.gz"
    digest=file_hash(journal)
    if digest!=JOURNALS[first or game]: raise ValueError("changed DUL1 capture")
    stats=Counter()
    comparisons=Counter()
    selected={}
    skipped=[]
    for draw,row in zip(draws,rows(journal),strict=True):
        h,prims,states,mips,reads,snap=row
        if draw!=(*h[:5],*h[6:]): raise ValueError("different physical DUL1 descriptor")
        split,eligible=check(*row)
        counts=compare(prims,states,split)
        comparisons.update(counts)
        if not eligible:
            skipped.append(h)
            continue
        stats.update(batches=1,prims=h[4],setups=h[5],tiles=h[6],entries=h[7],
                     suffix=len(prims)-split,zero=counts["zero"])
        if first and first<=h[0]<first+8:
            if h[:3] in selected: raise ValueError("duplicate DUL1 clock key")
            selected[h[:3]]=(*h[3:6],int(bool(mips)))
    if (len(draws),len(skipped))!=({None:(1700,1),8700:(104,0)}.get(first,(0,0))):
        raise ValueError("unexpected DUL1 population")
    cost=raw.phone_cost(first,path,selected,pipeline="general") if first else None
    data=dict(game=game,first=first,journal=digest,physical=file_hash(path),stats=stats,
              comparison=comparisons,skipped=skipped,adreno=cost)
    proof=work/"dual-order-v1.json"
    save_audit(proof,data)
    print(game,first,stats,comparisons,cost and cost["ms_per_field"],file_hash(proof),flush=True)
    return data


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("game",choices=("dtm","pgs"))
    cli.add_argument("--capture",action="store_true")
    args=cli.parse_args()
    os.umask(0o077)
    if args.capture:
        raw.capture(args.game,tag="dual",probe=partial(raw.instrument,predicate="s[0]==0x4b2b",magic=MAGIC))
    if args.game=="pgs":
        for first in raw.STREAMS: audit(first)
    else: audit()
