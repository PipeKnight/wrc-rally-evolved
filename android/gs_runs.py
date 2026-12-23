"""Classify geometry at the actual packed-run boundaries of an audited PGS1 capture."""
import argparse
from collections import Counter
from contextlib import ExitStack
from functools import lru_cache
import json
from pathlib import Path
import struct

from gs_audit import maps, messages, PICTURE, ROW
from pilot_gs import window
from pilot_manifest import file_hash


@lru_cache(maxsize=16384)
def texture_bound(tex,clamp):
    for axis in (0,1):
        wrap=(clamp>>(2*axis))&3
        lo=(clamp>>(4+20*axis))&1023
        hi=(clamp>>(14+20*axis))&1023
        size=1<<min(10,(tex>>(26+4*axis))&15)
        if (wrap==2 and lo>hi) or (wrap==3 and (lo|hi)>max(size-1,hi)):
            return False
    return True


def classify(path):
    meta=json.loads((path/"run.json").read_text())
    audit=json.loads((path/"stream-audit.json").read_text())
    if audit["begin"]["active_paths"] or audit["finish"]["active_paths"]:
        raise ValueError("use idle GIF boundaries")
    for name in ("gs-begin.bin","gs-packets.bin","gs-pictures.bin"):
        if file_hash(path/name)!=meta["stream"][name]: raise ValueError(name)
    first,end=window(meta)
    start=first-4
    initial=(path/"gs-begin.bin").read_bytes()
    state=struct.unpack_from("<45Q",initial,8)
    prim=state[0]&7
    queued=audit["begin"]["queued"]
    total=audit["begin"]["primitives"]
    required=(1,2,2,3,3,3,2,1)
    retained=(0,0,1,0,2,2,0,0)
    formats=Counter()
    spans=Counter()
    kicks=Counter()
    shapes=Counter()
    counts=Counter()
    registers=(9,11,12,0,1,2,8)
    contexts=[[state[at+i] for i in registers] for at in (19,32)]
    primreg,prmode,ac=state[:3]
    modes=Counter()
    shading=Counter()
    bounds=Counter()
    cbp=list(audit["begin"]["cbp"])
    palettes=Counter()
    repeats=Counter()
    previous=None
    def palette(tex):
        nonlocal previous
        cld=tex>>61
        if not 1<=cld<=5: return
        if cld>=2:
            i=cld&1
            old=cbp[i]
            cbp[i]=(tex>>37)&16383
            if cld>=4 and old==cbp[i]: return
        csm=(tex>>55)&1
        cpsm=(tex>>51)&15
        csa=(tex>>56)&31
        n=256 if (tex>>20)&63 in (0x13,0x1b) else 16
        start=csa*16 if csm else 0 if n==256 else (csa&15)*16
        key=(start,n)
        if f>=first:
            palettes[(start,n,cpsm,csm)]+=1
            repeats["same_interval" if previous==key else "new_interval"]+=1
        previous=key
    paths=[None]*4
    def unpack(data,off):
        return struct.unpack_from("<Q",data,off)[0]
    def write(reg,value,adc=False):
        nonlocal prim,queued,total,primreg,prmode,ac
        if reg==0:
            primreg=value
            prim=value&7
            queued=0
        elif reg in (4,5,12,13):
            queued+=1
            if queued>=required[prim]:
                queued=retained[prim]
                if not adc and reg<12:
                    total+=1
                    attrs=primreg if ac&1 else prmode
                    if attrs&16:
                        ctx=contexts[(attrs>>9)&1]
                        bounds["bounded" if texture_bound(ctx[3],ctx[4]) else "review"]+=1
                    else:
                        bounds["untextured"]+=1
        elif reg==0x1a: ac=value
        elif reg==0x1b: prmode=value
        elif reg in (0x47,0x48): contexts[reg-0x47][0]=value
        elif reg in (0x4c,0x4d): contexts[reg-0x4c][1]=value
        elif reg in (0x4e,0x4f): contexts[reg-0x4e][2]=value
        elif reg in (6,7):
            contexts[reg-6][3]=value
            palette(value)
        elif reg in (8,9): contexts[reg-8][4]=value
        elif reg in (0x14,0x15): contexts[reg-0x14][5]=value
        elif reg in (0x16,0x17):
            c=contexts[reg-0x16]
            mask=0xffffffe003f00000
            c[3]=(c[3]&~mask)|(value&mask)
            palette(c[3])
        elif reg in (0x42,0x43): contexts[reg-0x42][6]=value
    with ExitStack() as stack:
        stream=maps(stack,path/"gs-packets.bin")
        oracle=maps(stack,path/"gs-pictures.bin")
        for n,(f,k,x,y,data) in enumerate(messages(stream),1):
            if k==6:
                off=(f-start)*ROW
                field,command,expected=PICTURE.unpack_from(oracle,off)
                off+=PICTURE.size
                if (field,command,expected)!=(f+1,n,total) or queued!=struct.unpack_from("<I",oracle,off+484)[0]:
                    raise ValueError(f"{n}: GIF primitive or vertex count differs: {total} != {expected}")
                if struct.unpack_from("<3Q",oracle,off)!=(primreg,prmode,ac):
                    raise ValueError(f"{n}: drawing mode differs")
                for ctx,at in zip(contexts,(19,32)):
                    if ctx!=[unpack(oracle,off+8*(at+i)) for i in registers]:
                        raise ValueError(f"{n}: context mismatch")
            if k!=1: continue
            pos=0
            while pos<len(data):
                if not paths[x]:
                    tag,regs=struct.unpack_from("<QQ",data,pos)
                    pos+=16
                    loops,nr,fmt=tag&32767,(tag>>60) or 16,(tag>>58)&3
                    if not fmt and tag&(1<<46): write(0,(tag>>47)&2047)
                    if not loops: continue
                    desc=tuple((regs>>(4*i))&15 for i in range(nr))
                    paths[x]=(fmt,desc,0,loops if fmt>=2 else loops*nr)
                    continue
                fmt,desc,reg,left=paths[x]
                nr=len(desc)
                size=8 if fmt==1 else 16
                take=min(left,(len(data)-pos)//size)
                stop=pos+take*size
                paths[x]=(fmt,desc,(reg+take)%nr,left-take) if take<left else None
                old=total
                shape=prim
                queued_before=queued
                if fmt<2:
                    packed=fmt==0 and 14 not in desc and 11 not in desc
                    for at in range(pos,stop,size):
                        r=desc[reg]
                        if r==14 and fmt==0: write(data[at+8],unpack(data,at))
                        elif r in (4,5,12,13): write(r,0,not fmt and bool(data[at+13]&128))
                        elif r==0: write(0,unpack(data,at)&(2047 if not fmt else 0xffffffffffffffff))
                        elif r in (6,7,8,9): write(r,unpack(data,at))
                        reg+=1
                        if reg==nr: reg=0
                    produced=total-old
                    if f>=first and produced:
                        counts["kicks"]+=produced
                        if not packed or 0 in desc:
                            counts["other_kicks"]+=produced
                        else:
                            fmt_key="".join("%x"%d for d in desc)
                            key=f"{shape}:{fmt_key}"
                            formats[key]+=1
                            kicks[key]+=produced
                            shapes[shape]+=produced
                            spans[next(b for b in (1,4,8,16,32,64,128,256,512,1024,32768,524288) if produced<=b)]+=1
                            if produced>=16: counts["at_least_16"]+=produced
                            if produced>=32: counts["at_least_32"]+=produced
                            if (desc==(2,1,5) and not reg and not queued_before and shape==4 and
                                take>=9 and not take%3): counts["old_strip_eligible"]+=produced
                            attrs=primreg if ac&1 else prmode
                            test,frame,zbuf,tex,clamp,tex1,alpha=contexts[(attrs>>9)&1]
                            mode=(bool(attrs&64),bool(frame>>32),bool(test&1),bool(test&(1<<14)),
                                  ((test>>17)&3) if test&(1<<16) else -1, bool(zbuf&(1<<32)))
                            modes[mode]+=produced
                            # Count original kicks, not shaded fragments. An untextured
                            # draw must not inherit the previous sampler's classification.
                            texture=((tex>>20)&63,(tex>>34)&7,clamp&15,tex1&0x1fd) if attrs&16 else (-1,)*4
                            shading[(shape,(attrs>>3)&0x3f,*texture,alpha&255 if attrs&64 else -1,
                                     test&0x7ffff,frame>>32,(zbuf>>32)&1)]+=produced
                pos=(stop+15)&~15
    if any(paths) or counts["kicks"]!=audit["measured_primitives"]: raise ValueError("coverage")
    if cbp!=audit["finish"]["cbp"]: raise ValueError("CBP comparison history differs")
    if sum(bounds.values())!=total-audit["begin"]["primitives"]: raise ValueError("unaccounted kick")
    return dict(first=first,end=end,all_picture_bounds=dict(bounds),**counts,shapes=dict(shapes),spans_upper_bound=dict(sorted(spans.items())),
                palette_transitions=dict(repeats),
                palettes=[dict(start=s,entries=n,cpsm=c,csm=m,loads=v) for (s,n,c,m),v in palettes.most_common()],
                packed_formats={s:dict(runs=formats[s],kicks=k) for s,k in kicks.most_common()},
                shading=[dict(prim=p,attrs=a,tpsm=t,tfx_tcc=fn,clamp=cl,filter=flt,blend=blend,
                              test=test,mask=mask,zmask=zm,kicks=n)
                         for (p,a,t,fn,cl,flt,blend,test,mask,zm),n in shading.most_common()],
                dependencies=[dict(blend=b,fbmask=m,alpha=a,date=d,ztest=z,zmask=w,kicks=k)
                              for (b,m,a,d,z,w),k in modes.most_common()])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path,nargs="+")
    for run in parser.parse_args().run:
        info=classify(run)
        (run/"gs-runs.json").write_text(json.dumps(info,indent=2)+"\n")
        print(run.name,{**info,"dependencies":info["dependencies"][:4],"shading":info["shading"][:4]},flush=True)
