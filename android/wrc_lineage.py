"""Reconcile private WRC worker journals with VIF words, GIF bytes and the PGS1 oracle."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import struct

from armsx2_run import control
from gs_audit import maps,messages
from pilot_manifest import file_hash
from wrc_series import route
from wrc_stage import UNSEEN


FIELDS=(*range(14320,14328),*range(14460,14468))
LEAF=0x1235F1D42799E4F2
LAYOUT=dict(sources=11,starts=6,programs=15,inputs=5,kicks=7,received=5,tags=4,draws=19,
            batches=10,submits=7,vif_bytes=0,leaf_bytes=0)


class Table:
    def __init__(self,data,pos,size,n):
        self.data,self.pos,self.n=data,pos,n
        self.row=struct.Struct(f"<{size}Q")

    def __len__(self):
        return self.n

    def __getitem__(self,i):
        if not 0<=i<self.n: raise IndexError(i)
        return self.row.unpack_from(self.data,self.pos+i*self.row.size)

    def get(self,i):
        return self[i-1]  # engine references start at one


def decode(data,log,gif,*,unseen=False):
    line,=[v for v in log.splitlines() if v.startswith("[wrc-trace] ")]
    stats={k:int(v) for k,v in (kv.split("=") for kv in line.split()[1:])}
    windows=(UNSEEN,0) if unseen else (14320,14460)
    if (any(stats[k] for k in ("vu_error","gs_error","invalid")) or stats["gif_bytes"]!=len(gif)
            or struct.unpack_from("<8I",data)!=(0x31435257,1,*windows,8,len(LAYOUT),stats["checked"],0)):
        raise ValueError("invalid WRC1 header or worker receipt")
    tables={}
    pos=32
    for name,size in LAYOUT.items():
        count,stride=struct.unpack_from("<QQ",data,pos)
        pos+=16
        if (not count or count!=stats[name] or stride!=(size*8 or 1) or pos+count*stride>len(data)):
            raise ValueError("invalid WRC1 section: "+name)
        tables[name]=Table(data,pos,size,count) if size else data[pos:pos+count]
        pos+=count*stride
    if pos!=len(data): raise ValueError("unreferenced data after WRC1")
    return stats,tables


def unpack(row,raw):
    """Rebuild the direct qwords without using the producer's owner map."""
    f,cmd,addr,count,wl,cl,mode,mask,offset,words,tick=row
    n=((cmd>>26)&3)+1
    vl=(cmd>>24)&3
    bits=(32,16,8,16)[vl]
    packed=n==4 and vl==3
    stride=2 if packed else n*bits//8
    size=(count//wl*min(wl,cl)+min(count%wl,cl))*stride
    if (cmd&0x60000000!=0x60000000 or count!=((cmd>>16)&255 or 256) or not 1<=wl<=256
            or cl>256 or mode>3 or not tick or (size+3)//4!=words or offset+4*words>len(raw)):
        raise ValueError("invalid VIF1 UNPACK layout")
    fmt={8:"b",16:"h",32:"i"}[bits]
    read=struct.Struct("<"+str(n)+(fmt.upper() if cmd&0x4000 else fmt))
    for i in range(count):
        cycle=i%wl
        dest=(addr+i+i//wl*max(cl-wl,0))&1023
        data=None
        if cycle<cl:
            if not mode and not (cmd>>28&1 and mask>>(min(cycle,3)*8)&255):
                if packed:
                    v,=struct.unpack_from("<H",raw,offset)
                    lanes=[(v&31)<<3,((v>>5)&31)<<3,((v>>10)&31)<<3,(v>>15)<<7]
                else:
                    lanes=list(read.unpack_from(raw,offset))
                    lanes=lanes*(4//n) if n!=3 else lanes+[0]
                data=struct.pack("<4I",*[v&0xffffffff for v in lanes])
            offset+=stride
        yield dest,data


def check_inputs(t,totals):
    raw=t["vif_bytes"]
    leaf=t["leaf_bytes"]
    at=source=span=next_byte=group=launch=prev=0
    owner={}
    known={}
    for index,p in enumerate(t["programs"],1):
        f,first,start,pc,key,generation,kind,top,itop,base,dest,n,match,cursor,tick=p
        if (f not in totals or not key or not generation or kind>2 or pc&7 or pc>=16384
                or cursor!=span or not prev<=tick or not first<=index):
            raise ValueError(f"invalid program {index}")
        if f-1 not in totals and (index==1 or t["programs"][index-2][0]!=f): owner.clear()
        while source<len(t["sources"]) and t["sources"][source][10]<=tick:
            row=t["sources"][source]
            source+=1
            if row[8]!=next_byte or row[0]>f: raise ValueError("reordered VIF records")
            next_byte+=4*row[9]
            for q,v in unpack(row,raw): owner[q]=(source,v) if v is not None else (0,None)
        if first==index:
            field,entry,a,b,defer,seen=t["starts"].get(start)
            if (field,entry&16383,a,b)!=(f,pc,top,itop) or defer>1 or seen>source or start!=launch+1:
                raise ValueError(f"wrong logical launch at {index}")
            launch,group=start,first
            totals[f]["starts"]+=1
            totals[f]["deferred_starts"]+=defer
        if group!=first or start!=launch or known.setdefault((generation,pc),key)!=key:
            raise ValueError("wrong chain or changed key within a generation")
        prev=tick
        totals[f][("cached","slow","interpreted")[kind]]+=1
        if key!=LEAF:
            if n or match: raise ValueError("unexpected mesh input")
            continue
        if not 2<=n<=64 or base+2*n>=1024 or dest+5+3*n>1024: raise ValueError("unknown mesh layout")
        if struct.unpack_from("<H",leaf,at)[0]!=32768+n: raise ValueError("wrong mesh header")
        end=base+2*n+1
        q=base
        equal=0
        while q<end:
            call,oid,addr,length,same=t["inputs"][span]
            span+=1
            if call!=index or addr!=q or not 0<length<=end-q: raise ValueError("discontinuous mesh provenance")
            for _ in range(length):
                actual=leaf[at:at+16]
                sid,data=owner.get(q,(0,None))
                if len(actual)!=16 or oid!=sid or same!=int(data==actual):
                    raise ValueError(f"VIF provenance mismatch: program {index}, qword {q}")
                at+=16
                q+=1
                equal+=same
        if equal!=match: raise ValueError("incorrect VIF match count")
        totals[f].update(mesh_calls=1,mesh_vectors=2*n+1,direct_vectors=match,fully_direct=int(match==2*n+1))
    for i in range(source,len(t["sources"])):
        row=t["sources"][i]
        if row[8]!=next_byte: raise ValueError("wrong VIF tail")
        list(unpack(row,raw))
        next_byte+=4*row[9]
    if (next_byte,span,at,launch)!=(len(raw),len(t["inputs"]),len(leaf),len(t["starts"])):
        raise ValueError("incomplete VIF and chain coverage")


def packets(gif,offset,qwc):
    end=offset+16*qwc
    while offset<end:
        tag,regs=struct.unpack_from("<QQ",gif,offset)
        loops,nreg,fmt=tag&32767,tag>>60 or 16,(tag>>58)&3
        size=(loops*nreg,(loops*nreg+1)//2,loops,loops)[fmt]
        offset+=(1+size)*16
        if offset>end or (offset==end)!=bool(tag&32768):
            raise ValueError("incorrect PATH1 packet boundary")
        yield tag,regs


def check_gif(t,gif,streams,totals):
    refs={first:((f,p) for f,k,x,y,p in messages(stream) if f in totals and k==1 and x==1)
          for first,stream in streams.items()}
    oracles={f:ref for first,ref in refs.items() for f in range(first,first+8)}
    tags=at=previous=last_request=0
    classes=defaultdict(Counter)
    for i,(k,r) in enumerate(zip(t["kicks"],t["received"],strict=True),1):
        f,request,address,issue,sent,qwc,delivered=k
        call=t["programs"].get(request)
        last=t["programs"].get(sent)
        first=t["programs"].get(call[1])
        if ((f,qwc,at,tags)!=r[:4] or f!=call[0] or last[1]!=call[1] or not last_request<=request<=sent
                or not previous<=issue<=delivered<=r[4] or issue<call[14] or delivered<last[14] or not 1<=qwc<=1024):
            raise ValueError(f"kick {i}: issue/delivery mismatch")
        previous,last_request=delivered,request
        start=tags
        for a,b in packets(gif,at,qwc):
            if t["tags"][tags]!=(f,i,a,b): raise ValueError(f"kick {i}: tag mismatch")
            tags+=1
        if call[4]==LEAF:
            if address!=call[10] or qwc!=5+3*call[11] or a&32767!=call[11] or b&4095!=0x512:
                raise ValueError("native leaf tag or address mismatch")
            totals[f]["mesh_kicks"]+=1
        ref=oracles.get(f)
        if ref is not None:
            if next(ref,None)!=(f,gif[at:at+16*qwc]): raise ValueError(f"PGS1 packet differs at {i}")
            totals[f]["oracle_packets"]+=1
        label=f"{f//10*10}:{first[3]:04X}/{first[4]:016X}->{call[3]:04X}/{call[4]:016X}"
        classes[label].update(kicks=1,bytes=qwc*16,tags=tags-start,deferred_across_call=int(sent!=request))
        totals[f].update(kicks=1,gif_bytes=qwc*16,tags=tags-start,issue_to_delivery_ns=delivered-issue,
                         delivery_to_render_ns=r[4]-delivered)
        at+=qwc*16
    if any(next(ref,None) for ref in refs.values()) or at!=len(gif) or tags!=len(t["tags"]):
        raise ValueError("incomplete PATH1 coverage")
    return classes


def check_draws(t,totals,classes):
    counts=Counter()
    shapes=Counter()
    commands={}
    prior=(0,-1)
    for f,serial,cmd,prims,setups,flags,tiles,entries,words,strips in t["batches"]:
        if ((serial,cmd)<=prior or not 0<prims<=65536 or not setups or flags>=16 or strips or
                entries<tiles or words!=2*tiles+2+(entries+1)//2):
            raise ValueError("unfinished or out of order raster batch")
        prior=serial,cmd
        counts[serial]+=1
        shapes[serial]+=prims*28
        commands[serial]=(f,cmd)
        totals[f].update(batches=1,helper=flags&1,prims=prims,tiles=tiles,entries=entries,lists_bytes=words*4)
    prev=last_field=0
    for f,serial,n,raster,words,size,elapsed in t["submits"]:
        field,cmd=commands.get(serial,(f,-1))
        if (field!=f or cmd>=n or counts.pop(serial,0)!=raster or shapes.pop(serial,0)!=size or
                serial<=prev or (last_field and f-last_field<=1 and serial!=prev+1) or not elapsed):
            raise ValueError(f"wrong raster dispatch coverage for submission {serial}")
        totals[f].update(submits=1,commands=n,arena_bytes=4*words,shape_bytes=4*size,submit_host_ns=elapsed)
        prev,last_field=serial,f
    if counts or shapes: raise ValueError("unsubmitted batches")
    materials=Counter()
    last_tag=last_batch=tail=0
    for row in t["draws"]:
        f,j,b,index,n,setup,prim,prmode,ac,test,alpha,frame,zbuf,tex,tex1,clamp,pabe,scan,fba=row
        field,packet,a,regs=t["tags"].get(j)
        batch=t["batches"].get(b)
        if (f!=field or batch[0]!=f or j<last_tag or b<last_batch or (b==last_batch and index<tail)
                or not n or index+n>batch[3] or setup>=batch[4]):
            raise ValueError("broken draw to command reference")
        if a>>46&1 and not (a>>58&3) and regs&4095==0x512 and prim!=a>>47&2047:
            raise ValueError("effective PRIM differs from strip tag")
        last_tag,last_batch,tail=j,b,index+n
        p=t["programs"].get(t["kicks"].get(packet)[1])
        first=t["programs"].get(p[1])
        label=f"{f//10*10}:{first[3]:04X}/{first[4]:016X}->{p[3]:04X}/{p[4]:016X}"
        attr=prim if ac&1 else (prim&7)|(prmode&~7)
        classes[label].update(prims=n,abe=n*bool(attr&64),z_mask=n*(zbuf>>32&1))
        totals[f]["path1_prims"]+=n
        key=(label,attr,test,alpha if attr&64 else 0,frame>>32,zbuf>>32&1,
             (tex>>20)&63 if attr&16 else -1,tex1&0x1fd if attr&16 else 0,clamp&15,pabe,scan,fba)
        materials[key]+=n
    return [dict(chain=k[0],state=k[1:],prims=v) for k,v in materials.most_common()]


def audit(path,ref,second=None):
    original,summary,_=control(ref)
    meta=json.loads((path/"run.json").read_text())
    mode=meta["matrix"]["mode"]
    unseen=summary["first"]==UNSEEN
    if mode not in (3,7) or set(meta["wrc_trace"])!={"wrc-lineage.bin","wrc-path1.bin"}:
        raise ValueError("expected WRC trace with both coverage switches")
    if unseen:
        from wrc_route import read
        if (path.resolve()!=ref.resolve() or second or mode!=7 or meta["variant"]!="gs-stream"
                or not json.loads((path/"ss1-audit.json").read_text())["moving_turn"]
                or (summary["from"],summary["end"])!=(UNSEEN-4,UNSEEN+8)):
            raise ValueError("use the matched SS1 capture and trace")
        read(path)
    else:
        if meta["variant"]!="trace" or summary["first"]!=14300: raise ValueError("wrong WRC trace")
        route(path,ref,original,summary,mode,True)
    for name,digest in meta["wrc_trace"].items():
        if file_hash(path/name)!=digest: raise ValueError("worker journal changed")
    sources={UNSEEN if unseen else 14320:ref}
    if second is not None:
        extra,info,_=control(second)
        if (extra["game"]!="wrc" or (info["from"],info["first"],info["end"])!=(14456,14460,14468)
                or extra["route_id"]!=original["route_id"] or extra["observed"]["driver"]!=original["observed"]["driver"]
                or any(extra["inputs"][k]!=original["inputs"][k] for k in ("initial_state_sha256","staged_archives_sha256"))
                or not json.loads((second/"stream-audit.json").read_text())["floor_checked"]):
            raise ValueError("different or unverified second WRC capture")
        sources[14460]=second
    for folder in sources.values():
        if file_hash(folder/"gs-packets.bin")!=json.loads((folder/"run.json").read_text())["stream"]["gs-packets.bin"]:
            raise ValueError("reference packets changed")
    totals={f:Counter() for f in (range(UNSEEN,UNSEEN+8) if unseen else FIELDS)}
    with ExitStack() as stack:
        gif=maps(stack,path/"wrc-path1.bin")
        stats,t=decode(maps(stack,path/"wrc-lineage.bin"),(path/"runtime-waits.txt").read_text(),gif,unseen=unseen)
        check_inputs(t,totals)
        streams={first:maps(stack,folder/"gs-packets.bin") for first,folder in sources.items()}
        classes=check_gif(t,gif,streams,totals)
        materials=check_draws(t,totals,classes)
        for f,counts in totals.items():
            if (not all(counts[k] for k in ("starts","mesh_calls","kicks","path1_prims","submits"))
                    or counts["mesh_calls"]!=counts["mesh_kicks"] or counts["path1_prims"]>counts["prims"]
                    or (any(a<=f<a+8 for a in sources) and counts["oracle_packets"]!=counts["kicks"])):
                raise ValueError(f"incomplete field {f}")
        if stats["checked"]!=(sum(c["mesh_calls"] for c in totals.values()) if mode==7 else 0):
            raise ValueError("missing dual execution")
        # Compare different producers without including host clocks, helper
        # scheduling or the timing-dependent split between cached/slow lookups.
        signature=hashlib.sha256()
        for name,skip in dict(sources=(10,),starts=(),programs=(6,14),inputs=(),kicks=(3,6),
                              received=(4,),tags=(),draws=(),batches=(),submits=(6,)).items():
            for row in t[name]:
                values=list(row)
                for i in skip: values[i]=0
                if name=="batches": values[5]&=~1
                signature.update(struct.pack(f"<{len(values)}Q",*values))
        signature.update(t["vif_bytes"])
        signature.update(t["leaf_bytes"])
        signature.update(gif)
    result=dict(receipt=stats,fields=totals,chains=classes,materials=materials,semantic_sha256=signature.hexdigest(),
                oracles={f:p.name for f,p in sources.items()})
    (path/("lineage-both.json" if second else "lineage.json")).write_text(json.dumps(result,indent=2)+"\n")
    print(path.name,stats,signature.hexdigest(),flush=True)
    for f in ((UNSEEN,) if unseen else (14320,14460)):
        print(f,sum((totals[i] for i in range(f,f+8)),Counter()),flush=True)
        print(sorted(((k,v) for k,v in classes.items() if k.startswith(str(f))),key=lambda kv:-kv[1]["bytes"])[:4])
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference",type=Path)
    parser.add_argument("runs",type=Path,nargs="+")
    parser.add_argument("--second",type=Path,help="Also verify every packet in the second eight-field window")
    args=parser.parse_args()
    if len({audit(p,args.reference,args.second)["semantic_sha256"] for p in args.runs})!=1:
        raise ValueError("different producer results")
