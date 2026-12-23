"""Join every desktop Tokyo raster to its actual setups and ordered primitive kinds."""
import argparse
from collections import Counter
from functools import partial
import gzip
import os
from pathlib import Path
import struct
import subprocess
import tempfile

from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
from tokyo_audit import desktop,selection
from tokyo_desktop import pictures
from tokyo_device import graphics_work
import tokyo_pixel as pixel
from tokyo_static import relink
from tokyo_trace import BACKENDS,check_build,compile_probe


CONTROLS={
    "txrd2":("083237","083613",BACKENDS["txrd2"]),
    "txrd":("082002","082313",BACKENDS["txrz"]),
    "txr3":("083721","084057","55e502ed652bf4dbea671189cf8cbb74f719542814ddb8e7c4813e6b1a911549"),
}
HEADER=struct.Struct("<16I")
SETUP=struct.Struct("<40I")
MIP=struct.Struct("<8I")
READ=struct.Struct("<QQ")


def instrument(src):
    # Record before commit(), after the real decode and snapshot decisions.
    # frame_count() can advance between the draw and submit. Join by serial
    # and physical command index, not by a guessed frame offset.
    key="    const std::uint32_t *first = b.setups.data();"
    src=once(src,key,key+r'''
    if(frame_count()+4>=g_profile_from && frame_count()<g_profile_to+4){
        using U=std::uint32_t;
        static_assert(kSetupWords==40 && kPrimWords==28 && kMipWords==8 && sizeof(Range)==16);
        static auto* out=std::fopen("materials.bin","wb");
        const auto write=[&](const void* data,std::size_t bytes){
            if(!out || (bytes && std::fwrite(data,1,bytes,out)!=bytes)) std::abort();
        };
        const U setups=U(b.setups.size()/40);
        const U table=b.any_mip && b.mips.size()==setups*8;
        U hash=2166136261u;
        std::vector<U> order(prims);
        for(U j=0;j<prims;++j){
            const auto* p=b.prims.data()+j*28;
            if(p[0]>=setups || p[1]>255) std::abort();
            for(U k=0;k<28;++k) hash=(hash^p[k])*16777619u;
            order[j]=(p[0]<<8)|p[1];
        }
        const U header[]={0x314d5854,U(frame_count()),U(g_serial),U(g_commands.size()),
            prims,tiles,entries,snapshot,setups,table,U(g_batch_reads.size()),hash,
            U(b.minx),U(b.miny),U(b.maxx),U(b.maxy)};
        write(header,sizeof header);
        write(b.setups.data(),setups*160);
        if(table) write(b.mips.data(),setups*32);
        write(g_batch_reads.data(),g_batch_reads.size()*16);
        write(order.data(),prims*4);
    }''')
    return once(src,r'            std::fprintf(g_profile_out, "\n");',
                r'            std::fprintf(g_profile_out, " %llu %zu\n", (unsigned long long)g_serial, g_commands.size());')


def config(pc,runner,work,window):
    original=pixel.read(pc/"plan.json")
    first,end=window
    cmd=[v.replace(str(pc),str(work)) for v in original["command"]]
    cmd[0]=str(runner)
    env={k:v.replace(str(pc),str(work)) for k,v in original["env"].items()}
    env["PS2_GPU_PROFILE"]=f"{first},{end},work.txt"
    return dict(command=cmd,env=env,runner=file_hash(runner),control=file_hash(pc/"plan.json"))


def capture(pc,folder,window):
    dest=folder/"capture"
    dest.mkdir()
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        work=Path(tmp)
        for name in ("frames","vu0","vu1"): (work/name).mkdir()
        plan=config(pc,folder/"ps2run.exe",work,window)
        save_audit(dest/"plan.json",plan)
        env={k:v for k,v in os.environ.items() if not k.startswith("PS2_")}
        with (work/"run.log").open("xb") as log:
            proc=subprocess.run(plan["command"],cwd=work,env=dict(env,**plan["env"]),
                                stdout=log,stderr=subprocess.STDOUT,timeout=900)
        pixel.store(dest/"run.log.gz",(work/"run.log").read_bytes())
        proc.check_returncode()
        if any(work.glob("vu?/*.bin")): raise ValueError("new VU program")
        save_audit(dest/"pictures.json",pictures(work))
        for name in ("work.txt","materials.bin"):
            src=work/name
            target=dest/(name+".gz")
            with src.open("rb") as raw, gzip.open(target,"xb",compresslevel=2) as compressed:
                while buf:=raw.read(1<<20): compressed.write(buf)
            import hashlib
            with gzip.open(target,"rb") as stream:
                if hashlib.file_digest(stream,"sha256").hexdigest()!=file_hash(src):
                    raise ValueError("corrupt material journal")
            print(name,src.stat().st_size,"->",target.stat().st_size,flush=True)


def materials(stream):
    last=(0,-1)
    while raw:=stream.read(HEADER.size):
        if len(raw)!=HEADER.size: raise ValueError("partial material header")
        magic,f,serial,i,n,tiles,entries,snapshot,count,table,ranges,signature,*box=HEADER.unpack(raw)
        if (magic!=0x314d5854 or (serial,i)<=last or not 0<count<=n<=65536 or
                table>1 or ranges>65536 or box[0]>box[2] or box[1]>box[3]):
            raise ValueError("invalid or reordered material records")
        last=(serial,i)
        def block(fmt,size):
            data=stream.read(fmt.size*size)
            if len(data)!=fmt.size*size: raise ValueError("partial material payload")
            return list(fmt.iter_unpack(data))
        setups=block(SETUP,count)
        mips=block(MIP,count*table)
        reads=block(READ,ranges)
        order=block(struct.Struct("<I"),n)
        if any(lo>=hi for lo,hi in reads) or any(v>>8>=count for v, in order):
            raise ValueError("bad texture extent or setup index")
        first=setups[0]
        kinds=Counter((v>>8,v&255) for v, in order)
        textured=sum(num for (j,_),num in kinds.items() if setups[j][0]&2)
        descriptor=(n,tiles,entries,snapshot,order[0][0]&255,first[3]|first[14]<<8|first[6]<<16,first[0],textured)
        yield last,descriptor,dict(field=f,signature=signature,box=box,setups=setups,mips=mips,reads=reads,kinds=kinds)


def rasters(work,stream,window,totals):
    records=materials(stream)
    record=next(records)
    start,end=window
    prev=None
    for line in work:
        f,i,label,ns,x,y,*extra,serial,count=line.split()
        f,i,ns,x,y,serial,count=map(int,(f,i,ns,x,y,serial,count))
        if not (start<=f<end and 0<=i<count and ns>=0 and min(serial,x,y)>0):
            raise ValueError("invalid desktop dispatch")
        if prev is None:
            if i or f!=start: raise ValueError("missing first command")
            while record[0][0]<serial: record=next(records)
        else:
            pf,ps,pi,pn=prev
            if (not pf<=f<=pf+1 or ((serial,i)!=(ps,pi+1) or count!=pn or pf!=f
                    if pi+1<pn else (serial,i)!=(ps+1,0))):
                raise ValueError("incomplete or reordered submission")
        prev=(f,serial,i,count)
        totals[label]+=ns
        if label!="raster":
            if extra: raise ValueError("unexpected command metadata")
            continue
        if record is None or record[:2]!=((serial,i),tuple(map(int,extra))):
            raise ValueError(f"unmatched raster at {f}/{serial}/{i}")
        yield f,ns,record
        record=next(records,None)
    if prev is None or prev[0]!=end-1 or prev[2]+1!=prev[3] or record and record[0][0]<=prev[1]:
        raise ValueError("partial final submission")
    for _ in records: pass


def audit(core,pc,repeat,folder,ref,plan):
    dest=folder/"capture"
    saved=pixel.read(dest/"plan.json")
    work=Path(saved["command"][saved["command"].index("--game-dir")+1])
    window=plan["moving"]
    if (work.parent!=dest or saved!=config(pc,folder/"ps2run.exe",work,window) or
            pixel.read(dest/"pictures.json")!={str(f):v for f,v in ref["shots"].items()}):
        raise ValueError("changed runner, route or native picture")
    log=gzip.decompress((dest/"run.log.gz").read_bytes()).decode(errors="replace")
    shots=len(ref["shots"])
    if (pixel.check_log(log,None,dest,plan["limit"])!=ref["cycles"] or
            any(graphics_work(log,shots)!=graphics_work((p/"run.log").read_text(),shots) for p in (pc,repeat))):
        raise ValueError("different EE, GS, GIF, VIF or compute work")
    totals,formats,counts,groups=Counter(),Counter(),Counter(),Counter()
    with gzip.open(dest/"work.txt.gz","rt") as work, gzip.open(dest/"materials.bin.gz","rb") as stream:
        for f,ns,(_,desc,info) in rasters(work,stream,window,totals):
            setups=info["setups"]
            keys={(kind,s[0],s[3],s[6],s[14]) for j,kind in info["kinds"] for s in [setups[j]]}
            label="+".join(f"{fp:02x}/{zp:02x}" for fp,zp in sorted({(s[3],s[6]) for s in setups}))
            group=label+":"+("+".join(f"{k}/{fl:x}/{tp:02x}" for k,fl,_,_,tp in sorted(keys)) if len(keys)<=4 else "mixed")
            formats[label]+=1
            groups[group]+=ns
            counts.update(batches=1,prims=desc[0],tiles=desc[1],entries=desc[2],mixed=int(len(keys)>1))
    data=dict(game=core.game,window=window,desktop=[pc.name,repeat.name],cycles=ref["cycles"],shots=shots,
              build=file_hash(folder/"build.json"),hashes={p.name:file_hash(p) for p in sorted(dest.iterdir())
              if p.name in ("plan.json","pictures.json","run.log.gz","work.txt.gz","materials.bin.gz")},
              formats=formats,counts=counts,desktop_ns=totals,groups_ns=dict(groups.most_common()))
    save_audit(dest/"materials-v1.json",data)
    print(core.game,shots,counts,formats,totals,groups.most_common(5),file_hash(dest/"materials-v1.json"))


def main(args):
    core,plan,stamp=selection(args.game,args.stage)
    a,b,source=CONTROLS[core.game]
    pc,repeat=[core.output/("pc-20261221-"+n) for n in (a,b)]
    ref=desktop(core,stamp,pc)
    if ref!=desktop(core,stamp,repeat): raise ValueError("different desktop controls")
    folder=core.output/stamp["desktop"]/"materials-v1"
    if args.build:
        folder.mkdir()
        relink(core,folder,5,vu=True,probe=partial(compile_probe,expected=source,transform=instrument))
    print("verified",check_build(core,folder,expected=source,transform=instrument),flush=True)
    if args.capture: capture(pc,folder,plan["moving"])
    audit(core,pc,repeat,folder,ref,plan)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",choices=CONTROLS)
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--build",action="store_true")
    parser.add_argument("--capture",action="store_true")
    main(parser.parse_args())
