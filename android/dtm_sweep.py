"""Reconstruct DTM clears from original PGL1 records and audit the v10 Vulkan runs."""
import argparse
import json
import struct

import check_ordered_host as replay
from dtm_check import pictures
import dtm_host as host
from gs_series import ordered_receipt,palette_coverage,receipt,sweep_population
from ordered_clock_audit import decode,matched,verify
from ordered_live import sweep_steering
from pilot_manifest import file_hash
from rig_report import save_audit


ROOT=host.ROOT
STREAM=ROOT/"run-20261221-034607"
WORK=host.BUILD/"sweep"
DRAW=host.BUILD/"dtm-real-v10"


def original():
    """Derive issue order and the physical word map without using the new classifier."""
    profile=ROOT/"gs-profile-20261221-050750"
    path=profile/"ordered-passes.txt.bin"
    meta=json.loads((profile/"run.json").read_text())
    if (meta["reference"]!=STREAM.name or meta["ordered"]["counters"]["mode"]!=12 or
            file_hash(path)!=meta["profile"][path.name]):
        raise ValueError("wrong DTM raster profile")
    buf=path.read_bytes()
    offset=0
    hashes=[]
    while offset<len(buf):
        magic,f,i,n,ns,tiles,entries,words,mobile,mip,edge,snapshot=struct.unpack_from("<12I",buf,offset)
        start=offset+48
        setup=start+112*n
        table=setup+ns*(160+32*mip)
        offset=table+words*4
        if magic!=0x314c4750 or offset>len(buf): raise ValueError("bad PGL1 record")
        if i: continue
        if ((f,n,ns,tiles,entries,words,mobile,mip,edge,snapshot)!=
                (8700+len(hashes),16,16,4096,8192,12290,1,0,8,0)):
            raise ValueError("different first draw")
        for j in range(16):
            p=struct.unpack_from("<28I",buf,start+j*112)
            s=struct.unpack_from("<40I",buf,setup+j*160)
            x=(j%8)*64
            if (p[:4]!=(j,1,x,(511<<16)+x+63) or p[13]!=(0x80000000 if j<8 else 0) or p[24]!=1 or
                    s[:8]!=(0x6a00,4096 if f%2==0 else 0,8,0,0xffffffff if j<8 else 0,8192,49,0x5044100) or
                    s[10]!=x+((x+63)<<16) or s[11]!=(512<<16)):
                raise ValueError(f"{f}/{j}: unexpected scissored sprite or setup")
        data=struct.unpack_from("<12290I",buf,table)
        for j in range(4096):
            # The first sprite touching a tile creates its entry. Each 64-pixel
            # column therefore visits all 64 rows before the next one starts.
            column,inside=divmod(j,512)
            y,x=divmod(inside,8)
            if (data[j*2:j*2+2]!=(column*8+x+(y<<16),2*j) or
                    data[j*2+3]!=2*j+2 or data[8194+j]!=column+((column+8)<<16)):
                raise ValueError(f"{f}/{j}: incomplete or reordered tile list")
        signature=2166136261
        for (word,) in struct.iter_unpack("<I",buf[start:table]):
            signature=(signature^word)*16777619&0xffffffff
        hashes.append(signature)
    phone=ROOT/"gs-clock-20261221-105839"
    clock=phone/"ordered-clock.bin"
    if file_hash(clock)!=json.loads((phone/"run.json").read_text())["clock_sha256"]:
        raise ValueError("changed Adreno clock")
    control=decode(clock.read_bytes(),8700,26)
    draws=[r for r in control["draws"] if not r["index"]]
    if (len(hashes)!=8 or [r["signature"] for r in draws]!=hashes or
            any((r["field"],r["path"],r["table"])!=(8700+j,"general",0) for j,r in enumerate(draws))):
        raise ValueError("different Adreno clear")
    ms=sum(r["ticks"] for r in draws)*control["tick"]/8e6
    return dict(pgl=file_hash(path),clock=file_hash(clock),signatures=hashes,ms_per_field=ms)


def replays():
    prior=original()
    binary=WORK/"sweep-v10"
    files=[binary]
    micro={}
    for mode in (0,4,26,49):
        log=WORK/f"micro-{mode}.txt"
        files.append(log)
        micro[mode]=ordered_receipt(log.read_text(),mode,suite=10)
    palette_coverage(micro)
    stream=json.loads((STREAM/"run.json").read_text())["stream"]
    expected=receipt((STREAM/"runtime-waits.txt").read_text(),"record")
    if expected["first"]!=8700 or any(file_hash(STREAM/k)!=v for k,v in stream.items()):
        raise ValueError("unmatched DTM input")
    coverage={}
    clocks={}
    for mode in (0,26,49):
        path=WORK/f"8700-{mode}.txt"
        log=path.read_text()
        journal=replay.clock_file(binary,STREAM,mode,8700,8700)
        files.extend((path,journal))
        rows=[s.split() for s in log.splitlines() if s.startswith("[host-control] ")]
        if not mode: oracle=rows
        if ("llvmpipe" not in log or receipt(log,"verify")!=expected or rows!=oracle or len(rows)!=105 or
                any(r[1:3]!=["VRAM",str(f)] or r[4]!="4194304" for f,r in enumerate(rows[:-1],8696)) or
                rows[-1][1:4]!=["/gs-end.bin","8799",str(expected["commands"])]):
            raise ValueError("different DTM image or closing state")
        coverage[mode]=ordered_receipt(log,mode)
        clocks[mode]=verify(journal.read_bytes(),log,coverage[mode],8700,mode,period=1)
        if [r["signature"] for r in clocks[mode]["draws"] if not r["index"]]!=prior["signatures"]:
            raise ValueError("different DTM sweep input")
    palette_coverage(coverage)
    if coverage[49]["sweep"]!=sweep_population(104): raise ValueError("incomplete replay sweep coverage")
    matched(clocks[49],clocks[26])
    groups=matched(clocks[26],clocks[49])
    result=dict(original=prior,stream=stream,micro=micro,coverage=coverage,
                groups={k:[r["commands"],r["prims"]] for k,r in groups.items()},
                hashes={p.name:file_hash(p) for p in files})
    save_audit(WORK/"replay-v10.json",result)
    print(prior,result["groups"],coverage[49]["sweep"])


def rendered():
    census=host.BUILD/"dtm-v7-26/raster.log"
    prior=host.BUILD/"dtm-real-v7.json"
    reference=json.loads(prior.read_text())["runs"]
    if file_hash(census)!=json.loads(census.with_name("turn.json").read_text())["hashes"]["raster.log"]:
        raise ValueError("changed steering census")
    markers=[]
    with census.open() as src:
        for line in src:
            if not line.startswith("[batch-map] "): continue
            f,s,i,n,t,e,longest,mobile,key,fb,z,bp,zb,signature,promoted,*materials=map(int,line.split()[1:])
            if (n,t,e,longest)!=(16,4096,8192,2): continue
            expected=[w for mask in (0,0xffffffff) for w in (0x6a00,0x5044100,mask,19,0,0,1,1,0,8,262144)]
            if (materials!=expected or (mobile,key,fb,z,bp,zb,promoted)!=(1,1,0,49,4096 if s%2 else 0,8192,0)
                    or s!=len(markers)+1 or i!=(286 if s==1 else 0)):
                raise ValueError(f"{f}: different sweep geometry or materials")
            markers.append(f or 8000)
    if markers!=list(range(8000,9700)): raise ValueError("missing or duplicate clear marker")
    base=host.BUILD/"dtm-real-v7-0/pictures.txt"
    if file_hash(base)!=reference["0"]["hashes"]["pictures.txt"]: raise ValueError("changed Mesa reference")
    oracle=pictures(base)
    runs={}
    for mode in (26,49):
        work=DRAW.parent/f"{DRAW.name}-{mode}"
        coverage,rows,audio,wire,_=host.producer(work,mode)
        sweep_steering(coverage,[int(r[5]) for r in rows])
        hashes={k:file_hash(work/k) for k in (*reference["0"]["hashes"],"rig-gif.bin")}
        if (pictures(work/"pictures.txt")!=oracle or hashes["spu2.txt"]!=reference["0"]["hashes"]["spu2.txt"] or
                mode==26 and coverage!=reference["26"]["coverage"]):
            raise ValueError("changed picture, state, mixer or control work")
        runs[mode]=dict(coverage=coverage,frames=audio[-1][1],active=audio[-1][2],sio2=len(wire),hashes=hashes)
    palette_coverage({m:r["coverage"] for m,r in runs.items()})
    result=dict(binary=file_hash(DRAW),reference=file_hash(prior),census=file_hash(census),runs=runs,
                pictures=len(oracle[0]),closing=oracle[1])
    save_audit(host.BUILD/"dtm-real-v10.json",result)
    print(len(markers),runs[49]["coverage"]["sweep"],runs[49]["hashes"]["pictures.txt"],oracle[1])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-render",action="store_true")
    args=parser.parse_args()
    replays()
    if args.audit_render: rendered()
