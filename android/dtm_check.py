"""Rebuild the untimed Hockenheim dispatch and full-render comparisons from private evidence."""
import argparse
from collections import Counter
from contextlib import redirect_stdout
import io
import json
import re

import dtm_host as host
from gs_series import palette_coverage
from ordered_live import PREFIX_COVERAGE
from pilot_manifest import file_hash
from rig_report import save_audit


MAP="dtm-v7"
DRAW="dtm-real-v7"
ARMS=(0,26,46,43)
TURN=range(9366,9413)
LATE=(9544,9546,9548,9549,9551,9552,9553,9556,9557,9558,9559,*range(9575,9581))
SPRITE="3a3a/89200/0/0/0/0/1/1"
TRIANGLES={"6b0b/5009206/0/1/0/80000010/0/0","6b0b/5009206/0/13/0/80000010/0/0",
           "6b0b/5044216/0/13/0/0/0/0","6b4b/5044216/0/13/0/0/0/0","6b4b/5044216/0/14/0/0/0/0"}


def prefix_join(base,trial):
    rows=[]
    counts=Counter()
    for a,b in zip(base["batches"],trial["batches"],strict=True):
        if a==b: continue
        if (a["path"]!="fallback" or dict(a,path="prefix")!=b or (a["fb"],a["z"])!=(0,49)
                or not 7900<=a["prims"]<=8100):
            raise ValueError("unexpected material or draw change")
        n=triangles=0
        for material,decoded,prims,area in a["materials"]:
            if material==SPRITE and decoded==1: n+=prims
            elif material in TRIANGLES: triangles+=prims
            else: raise ValueError("raw sprite, unsupported state or shape")
        if (n not in (12,13) or n+triangles!=a["prims"] or
                a["layout"]!=dict(prims=n+triangles,prefix=n,ct32=n,base=triangles,snapshot=0)):
            raise ValueError("the decoded sprites must precede all MODULATE triangles")
        rows.append([a["field"],a["serial"],a["index"],a["signature"],a["prims"],n])
        counts.update(batches=1,prims=a["prims"],sprites=n)
    if ([r[0] for r in rows]!=[*TURN,*LATE] or counts!=trial["coverage"]["prefix"]
            or counts!=PREFIX_COVERAGE["route"] or sum(r[4] for r in rows[:len(TURN)])!=375024
            or sum(r[5] for r in rows[:len(TURN)])!=574):
        raise ValueError("missing or misplaced mixed batch")
    return dict(rasters=len(base["batches"]),promotions=counts,rows=rows)


def census():
    with redirect_stdout(io.StringIO()):
        a,b=[host.checked(m,MAP) for m in (26,46)]
    palette_coverage({26:a["coverage"],46:b["coverage"]})
    if (file_hash(host.BUILD/f"{MAP}-26/raster.log")!=file_hash(host.BUILD/"dtm-host-26/raster.log")
            or any(file_hash(host.BUILD/f"{MAP}-{m}/spu2.txt")!=file_hash(host.BUILD/"dtm-host-26/spu2.txt")
                   for m in (26,46))):
        raise ValueError("different control draw or SPU2 stream")
    result=prefix_join(a,b)
    save_audit(host.BUILD/"dtm-prefix-v7.json",result)
    print(result["rasters"],result["promotions"])
    return result


def pictures(path,*,checkpoint=8000,limit=9700):
    lines=[line.split() for line in path.read_text().splitlines()]
    def digest(s): return re.fullmatch("[0-9a-f]{64}",s)
    if len(lines)!=limit-checkpoint+1: raise ValueError("missing picture or closing state")
    end,size,closing=lines.pop()
    if end!="E" or int(size)<=8393869 or not digest(closing): raise ValueError("invalid GS/GIF closing state")
    previous=0
    for f,line in enumerate(lines,checkpoint+1):
        if (len(line)!=7 or line[:2]!=["P",str(f)] or int(line[2])<=previous
                or not all(map(digest,line[3:]))):
            raise ValueError(f"{f}: bad display, registers, VRAM or palette receipt")
        previous=int(line[2])
    if len({r[5] for r in lines})<1000: raise ValueError("insufficient distinct VRAM states")
    return lines,dict(bytes=int(size),sha256=closing)


def differential():
    result=dict(binary=file_hash(host.BUILD/DRAW),runs={})
    controls={}
    for mode in ARMS:
        work=host.BUILD/f"{DRAW}-{mode}"
        coverage,rows,audio,wire,_=host.producer(work,mode)
        path=work/"pictures.txt"
        lines,closing=pictures(path)
        if any(s[2]!=30*(s[0]-8000) for s in audio): raise ValueError("inactive guest audio batch")
        if mode==0:
            ref,final,spu2=lines,closing,audio
        else:
            for f,(a,b) in enumerate(zip(ref,lines,strict=True),8001):
                if a!=b:
                    section=("picture","field","primitives","display","registers","VRAM","CLUT")
                    raise ValueError(f"{mode}/{f}: changed {[k for k,x,y in zip(section,a,b) if x!=y]}")
            if closing!=final or audio!=spu2: raise ValueError("different final GS/GIF state or mixer output counts")
            prefix="dtm-host" if mode==43 else MAP
            prior=host.BUILD/f"{prefix}-{mode}"
            expected=json.loads((prior/"turn.json").read_text())
            fields=[s.split() for s in (prior/"rig-fields.txt").read_text().splitlines()]
            if (coverage!=expected["coverage"] or [r[5] for r in rows]!=[r[5] for r in fields] or
                    file_hash(prior/"rig-fields.txt")!=expected["hashes"]["rig-fields.txt"]):
                raise ValueError("rendered work differs from census")
            controls[mode]=coverage
        result["runs"][mode]=dict(pictures=len(lines),sio2=len(wire),closing=closing,
                                  frames=audio[-1][1],active=audio[-1][2],coverage=coverage,
                                  hashes={p.name:file_hash(p) for p in (work/k for k in
                                          ("host.log","rig-fields.txt","rig-polls.txt","pictures.txt","spu2.txt"))})
        print(mode,len(lines),file_hash(path),closing)
    palette_coverage(controls)
    save_audit(host.BUILD/"dtm-real-v7.json",result)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-census",action="store_true")
    parser.add_argument("--render",action="store_true")
    parser.add_argument("--audit-render",action="store_true")
    args=parser.parse_args()
    if args.build_census:
        binary=host.build(MAP)
        for mode in (26,46): host.run(binary,mode)
    census()
    if args.render:
        binary=host.build(DRAW,render=True)
        for mode in ARMS: host.drive(binary,mode,render=True)
    if args.render or args.audit_render: differential()
