"""Reconstruct full-screen sprite columns from the private steering producers."""
import argparse
from collections import Counter
from functools import lru_cache
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess

import check_ordered_host as replay
import dtm_host as dtm
import osc_host as osc
from gs_series import ordered_receipt,palette_coverage,receipt
from pilot_manifest import file_hash,observed
from profile_frontend import once
from rig_report import save_audit


HEADER=struct.Struct("<16I")
PRIM=struct.Struct("<28I")
SETUP=struct.Struct("<40I")
CASES={"dtm":(26,8000,9700,512,dtm.BUILD/"dtm-v7-26"),"osc":(15,5100,6400,448,dtm.BUILD/"osc-map-v8-15")}


def instrument(work,marker="rig_render_field",*,lanes=False):
    p=work/"gpu.cpp"
    anchor="    g_shape_params.push_back(param);"
    body=r"""
    if(@SELECT@){
        static_assert(kSetupWords==40 && kPrimWords==28);
        if(job || g_split || lists.strips || g_tile!=8 || mip_offset!=~0u ||
           lists.table!=2*(lists.tiles+1)) std::abort();
        using U=std::uint32_t;
        const auto& c=g_commands.back();
        const U header[]={0x314c4f43,rig_render_field,U(g_serial),U(g_commands.size()-1),
            U(prims),U(b.setups.size()/kSetupWords),lists.tiles,lists.total,
            U(c.strips),U(c.mip),snapshot,snapshot_lo,snapshot_hi,snapshot_stride,snapshot_run,U(b.fbw)};
        auto output=[](const U* p,size_t words){
            if(std::fwrite(p,4,words,stdout)!=words) std::abort();
        };
        output(header,16);
        output(b.prims.data(),b.prims.size());
        output(b.setups.data(),b.setups.size());
        output(g_arena.data()+tile_offset,lists.table+(lists.total+1)/2);
    }
"""
    select="b.fpsm==2" if lanes else (
        "!b.fpsm && b.zpsm==49 && (prims==16 || prims==32) && "
        "(lists.tiles==4096 || lists.tiles==3584) && mip_offset==~0u")
    p.write_text(once(p.read_text(),anchor,body.replace("rig_render_field",marker).replace("@SELECT@",select)+anchor))


def compress(raw):
    packed=raw.with_name("columns.gz")
    with raw.open("rb") as src,gzip.open(packed,"xb",compresslevel=3) as dst:
        shutil.copyfileobj(src,dst)
    with gzip.open(packed,"rb") as src:
        if hashlib.file_digest(src,"sha256").hexdigest()!=file_hash(raw):
            raise ValueError("column compression mismatch")
    raw.unlink()
    return packed


def replay_capture(*,lanes=False):
    wgpu,=[Path(s.split("=",1)[1]) for s in (dtm.BUILD/"CMakeCache.txt").read_text().splitlines()
           if s.startswith("PS2_WGPU_DIR:PATH=")]
    name="toca-lanes-pgs-v1" if lanes else "osc-columns-pgs-v1"
    if (dtm.BUILD/name).exists(): raise ValueError("use archived PGS1 column probes")
    binary=replay.build(dtm.ENGINE,wgpu,dtm.BUILD,name=name,
                         diagnostic=lambda w:instrument(w,"ordered_strip::marker()",lanes=lanes))
    streams={8700:dtm.ROOT/"run-20261221-034607",**osc.STREAMS} if lanes else osc.STREAMS
    for first,stream in streams.items():
        work=dtm.BUILD/f"{name}-{first}"
        work.mkdir()
        meta=json.loads((stream/"run.json").read_text())
        if any(file_hash(stream/k)!=v for k,v in meta["stream"].items()): raise ValueError("different input")
        env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
                 XDG_RUNTIME_DIR=str(work),MESA_SHADER_CACHE_DIR=str(work),LP_NUM_THREADS="6",
                 ORDERED_LOCAL_CONTROL="1")
        raw=work/"raster.log"
        with raw.open("xb") as out,(work/"host.log").open("xb") as log:
            subprocess.run([binary,"26" if first==8700 else "15",stream],cwd=work,env=env,stdout=out,stderr=log,check=True)
        text=(work/"host.log").read_text()
        def oracle(s):
            return [r for r in s.splitlines() if r.startswith("[host-control] ")]
        prior=dtm.BUILD/"sweep" if first==8700 else osc.TOUR
        if (receipt(text,"verify")!=receipt((stream/"runtime-waits.txt").read_text(),"record") or
                len(oracle(text))!=105 or oracle(text)!=oracle((prior/f"{first}-0.txt").read_text())):
            raise ValueError("unexpected PGS1 replay")
        print(first,file_hash(binary),file_hash(compress(raw)),flush=True)


def capture(game,*,lanes=False):
    mode=CASES[game][0]
    binary=dtm.BUILD/(game+("-lanes-v1" if lanes else "-columns-v1"))
    target=dtm.BUILD/f"{binary.name}-{mode}"
    if binary.exists() or target.exists(): raise ValueError("use the archived column journal")
    dtm.build(binary.name,osc=game=="osc",diagnostic=lambda w:instrument(w,lanes=lanes))
    (osc if game=="osc" else dtm).drive(binary,mode)
    packed=compress(target/"raster.log")
    print(game,file_hash(binary),file_hash(packed),packed.stat().st_size,flush=True)


def columns(path,*,lanes=False):
    with gzip.open(path,"rb") as src:
        while raw:=src.read(HEADER.size):
            header=HEADER.unpack(raw)
            magic,f,s,i,n,ns,t,e,mobile,key,*tail=header
            shape=(n in (4,8,20,24,28,32,64) and 64<=t<=4096 and t==e if lanes
                   else n in (16,32) and t in (3584,4096))
            if magic!=0x314c4f43 or not shape or not 1<=ns<=n or not t<=e<=n*t:
                raise ValueError("invalid column header")
            data=src.read(n*PRIM.size+ns*SETUP.size)
            prims=list(PRIM.iter_unpack(data[:n*PRIM.size]))
            setups=list(SETUP.iter_unpack(data[n*PRIM.size:]))
            signature=2166136261
            for (v,) in struct.iter_unpack("<I",data):
                signature=(signature^v)*16777619&0xffffffff
            words=2*(t+1)+(e+1)//2
            table=struct.unpack(f"<{words}I",src.read(words*4))
            yield header,signature,prims,setups,table


@lru_cache(None)
def tile_words(width,height,passes):
    """Recreate first-touch order and the packed pair of shape IDs per word."""
    header=[]
    ids=[]
    for column in range(512//width):
        for y in range(height//8):
            for dx in range(width//8):
                header.extend((column*(width//8)+dx+(y<<16),len(ids)))
                ids.extend(column+j*(512//width) for j in range(passes))
    return (*header,0,len(ids),*(lo+(hi<<16) for lo,hi in zip(ids[::2],ids[1::2],strict=True)))


def bits(v):
    return struct.unpack("<I",struct.pack("<f",v))[0]


def world(prims,setups):
    fb=setups[0][1]
    if fb not in (0,3584): raise ValueError("unexpected World Tour page")
    for j,s in enumerate(setups):
        if (s[:8]!=((0x6a28 if j else 0x6a3a),fb,8,0,0,7168,49,(0x5029200 if j else 0x5011200)) or
                s[8] or (not 129<=s[9]<=145 if j else s[9]!=0) or
                s[10:20]!=(511<<16,447<<16,12544,8,0,0x909,0,0,0,0) or
                s[23:]!=(0xffffff,0xffffffff,0x310000,8,0,86,0xffffffff,fb*256,8,0,86,0xffffffff,
                        0x1c0000,8,2048,86,0xffffff)):
            raise ValueError("changed World Tour texture, mask, blend or formats")
    for j,p in enumerate(prims):
        x=j%16*32
        if (p[:8]!=(j//16,1,x,(447<<16)+x+31,bits(x),0,bits(32),bits(448)) or
                p[12]!=p[13] or p[24]!=(0xffffffff if j>=16 else 0x7fff) or
                (j<16 and (p[13]!=0x80808080 or p[15:21]!=(bits(8*x),0,bits(1),bits(8*x+256),bits(3584),bits(1)))) or
                (j>=16 and p[13] not in (0x80000000,0x80010101,0x80020202))):
            raise ValueError("changed sprite coverage, FST or source")
    return setups[-1][9]


def audit(game,first=None):
    mode,start,end,height,source=CASES[game]
    dt=game=="dtm"
    if first is None:
        work=dtm.BUILD/f"{game}-columns-v1-{mode}"
        path=source/"raster.log"
        if dt: dtm.producer(work,mode)
        else: osc.producer(work,mode)
    else:
        start,end=first-4,first+100
        work=dtm.BUILD/f"osc-columns-pgs-v1-{first}"
        path=osc.TOUR/f"map-{first}-15.txt"
    draws=[]
    for line in path.read_text().splitlines():
        if not line.startswith("[batch-map] "): continue
        f,serial,i,n,t,e,longest,mobile,key,fb,z,bp,zb,signature,marked,*m=map(int,line.split()[1:])
        if dt:
            if (n,t,e,longest)!=(16,4096,8192,2): continue
        elif 0x6a3a not in m[::11] or 0x5011200 not in m[1::11] or t!=3584: continue
        if (fb,z,marked,mobile,key)!=(0,49,0,int(dt),int(dt)): raise ValueError("wrong original shader")
        draws.append((f,serial,i,n,t,e,bp,zb,signature))
    if [r[0] or start for r in draws]!=list(range(start,end)): raise ValueError("missing column field")
    fills=Counter()
    pages=Counter()
    records=[]
    skipped=0
    for h,sig,p,s,table in columns(work/"columns.gz"):
        if not dt and s[0][0]==0x2a3a:
            skipped+=1
            continue
        _,f,serial,i,n,ns,t,e,*rest=h
        passes=2 if dt else ns
        if ((f,serial,i,n,t,e,s[0][1],s[0][5],sig)!=draws[len(records)] or
                rest!=[int(dt),int(dt),0,0,0,0,0,8] or t!=height*8 or e!=passes*t or
                ns!=(16 if dt else n//16) or table!=tile_words(64 if dt else 32,height,passes)):
            raise ValueError(f"{f}: different physical command, snapshot or tile")
        if dt:
            for j,(a,b) in enumerate(zip(p,s,strict=True)):
                x=j%8*64
                if (a[:4]!=(j,1,x,(511<<16)+x+63) or a[13]!=(0x80000000 if j<8 else 0) or a[24]!=1 or
                        b[:8]!=(0x6a00,s[0][1],8,0,0xffffffff if j<8 else 0,8192,49,0x5044100) or
                        b[10:12]!=(x+((x+63)<<16),512<<16)):
                    raise ValueError("different Hockenheim clear")
        else: fills[world(p,s)]+=1
        pages[s[0][1]]+=1
        records.append([f,serial,i,sig,n])
    expected=0 if dt or first==5480 else 85 if first==6100 else 485
    if (len(records)!=end-start or sum(r[-1]==32 for r in records)!=expected or
            sorted(pages.items())!=[(0,(end-start)//2),(height*8,(end-start)//2)]):
        raise ValueError("unexpected single/double pass or page counts")
    result=dict(draws=records,batches=len(records),prims=sum(r[-1] for r in records),double=expected,
                pages=pages,fix=fills,skipped=skipped,source=file_hash(path),
                hashes={p.name:file_hash(p) for p in (work/"columns.gz",work/"host.log")})
    save_audit(work/"columns-v1.json",result)
    print(game,first,{k:v for k,v in result.items() if k!="draws"})
    return result


def rejected_columns():
    """Bind the first Adreno mismatch to its PGS1 bytes and physical draw."""
    from gs_screen_audit import replay as check_run
    from ordered_series import driver_suite,settings
    from ordered_sprite import WORLD_TILES
    from tokyo_samples import f32,word32
    ref=osc.STREAMS[5480]
    root=ref.parent
    series=root/"osc-columns-20261221-155300"
    screen=root/"ordered-clock-20261221-155335"
    control=screen/"series.json"
    archive=root/"private-controls"/WORLD_TILES[:12]
    apk=archive/"toca3-ordered.apk"
    log=archive/"osc-50-device-1.log"
    state=json.loads(control.read_text())
    source,_=osc.controls(ref,False)
    expected=receipt((ref/"runtime-waits.txt").read_text(),"record")
    runs=[root/f"gs-verify-20261221-{stamp}" for stamp in ("155400","155410","155420","155429")]
    modes=(0,4,15,50)
    if (file_hash(series/"series.json")!="eb7763975d7106d4aba005c71c8c3fdbdc8d2bee210d3813058de49663685c65" or
            file_hash(control)!="4ddc3f06d416c17d7dd97ab7430a6cc15af397c09fb621de464c2bb9bf13d5ca" or
            state["runs"]!=[[p.name,"verify",m] for p,m in zip(runs,modes) if m!=50] or
            state["apk"]!=WORLD_TILES or file_hash(apk)!=WORLD_TILES or driver_suite(apk)!=15 or
            state["reference"]!=ref.name or any(file_hash(ref/k)!=v for k,v in source["stream"].items())):
        raise ValueError("different v15 failure, archive or reference")
    files=[series/"series.json",control,log,ref/"run.json",ref/"runtime-waits.txt"]
    micro={}
    trials=[]
    for path,mode in zip(runs,modes,strict=True):
        test=screen/f"micro-{mode}.txt"
        result=screen/f"result-{mode}.txt"
        files.extend((test,result,path/"run.json",path/"result.txt",path/"gs-replay.txt"))
        micro[mode]=ordered_receipt(test.read_text(),mode,suite=15)
        if (micro[mode]!=state["micro"][str(mode)] or "[micro-error]" in test.read_text() or
                "INSTRUMENTATION_CODE: 0" not in result.read_text().splitlines() or
                "INSTRUMENTATION_RESULT: result=GS replay complete" not in result.read_text().splitlines()):
            raise ValueError("incomplete v15 micro")
        if mode!=50: trials.append(check_run(path,ref,source,expected,WORLD_TILES,"verify",mode)[0])
    palette_coverage(micro)
    failed=json.loads((runs[-1]/"run.json").read_text())
    text=(runs[-1]/"gs-replay.txt").read_text()
    result=(runs[-1]/"result.txt").read_text().splitlines()
    command=trials[-1]["command"][:-2]+["50",trials[-1]["command"][-1]]
    errors=[s for s in text.splitlines() if s.startswith(("[gs-","[ordered-columns]"))]
    if (any(failed[k]!=trials[-1][k] for k in ("apk","stream","game","reference","mode","scale","surface","audio"))
            or failed["command"]!=command or observed("",text)!=failed["observed"] or
            failed["observed"]["driver"]!=source["observed"]["driver"] or
            "INSTRUMENTATION_RESULT: result=GS replay failed" not in result or "INSTRUMENTATION_CODE: 1" not in result or
            errors!=["[gs-delta] expected=7a got=7b","[gs-error] VRAM marker=5476 command=6585 index=932504",
                     "[gs-stream] mode=verify from=5476 first=5480 end=5580 pictures=0 commands=6585 gif=6161776 reads=0 fifo=0 invalid=1",
                     "[ordered-columns] batches=1 prims=16 double=0"]):
        raise ValueError("unexpected failure or graphics device")
    stock=file_hash(root/"toca3-vk-arm64.apk")
    restored=log.read_text().splitlines()
    if (stock!="c0f94e224a08d4657e5f2c01f4358aa5a2817453d17ebb15cb9089522b5143ff" or
            "toca3 installed APK and original icon verified "+stock not in restored or
            "Restored and verified "+osc.STREAMS[6100].name not in restored):
        raise ValueError("no stock or finish-stream restoration receipt")
    physical=audit("osc",5480)
    draw=physical["draws"][0]
    with (ref/"gs-pictures.bin").open("rb") as src:
        picture=struct.unpack("<3Q",src.read(24))
        src.seek(2536,1)
        raw=src.read(4194304)
    digest=hashlib.sha256(raw).hexdigest()
    dst=word32(3584,8,98,29)
    depth=word32(7168,8,98,29)^1536
    def rgba(i): return raw[i*4:i*4+4]
    taps=[rgba(word32(12544,8,x,y)) for y in (14,15) for x in (48,49)]
    if (picture!=(5477,6585,42103409) or draw!=[5476,2,65,4011535476,16] or
            digest!="136bb11fcafc45462000292e16d0d06fc7f8ab6b40df5f81c211b04155013537" or
            dst*4!=932504 or rgba(dst).hex()!="7aabdc00" or int.from_bytes(rgba(depth),"little")):
        raise ValueError("unmatched first-picture oracle")
    # These are sensitivity models, not a reconstruction of driver instructions.
    a,b=[(taps[i][0]+taps[i+1][0])/2 for i in (0,2)]
    models={}
    for name,q in (("divide",f32(29/448)),("reciprocal",f32(29*f32(1/448)))):
        v=f32(f32(q*224)-0.5)
        models[name]=dict(v=v,red=int(f32(f32(a+f32((b-a)*(v-14)))+0.5)))
    if [v["red"] for v in models.values()]!=[123,122]: raise ValueError("rounding challenge changed")
    out=dict(accepted=False,apk=WORLD_TILES,stock=stock,restored=osc.STREAMS[6100].name,
             controls=settings([*trials,failed]),verified=state["runs"],summary=expected,failure=runs[-1].name,
             errors=errors,stream=source["stream"],picture=picture,vram=digest,draw=draw,physical=physical["hashes"],
             xy=[98,29],color_word=dst,depth_word=depth,taps=[v.hex() for v in taps],models=models,
             hashes={str(p.relative_to(root)):file_hash(p) for p in files})
    save_audit(series/"rejected-v1.json",out)
    print("Rejected",series.name,models,file_hash(series/"rejected-v1.json"))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",choices=(*CASES,"pgs","reject-v15"))
    parser.add_argument("--capture",action="store_true")
    args=parser.parse_args()
    os.umask(0o077)
    if args.game=="reject-v15":
        if args.capture: parser.error("the failure audit uses archived evidence")
        rejected_columns()
        raise SystemExit
    if args.capture:
        if args.game=="pgs": replay_capture()
        else: capture(args.game)
    if args.game=="pgs":
        for first in osc.STREAMS: audit("osc",first)
    else: audit(args.game)
