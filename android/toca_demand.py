"""Join the fixed producer and raster journals to each verified minute's pressure windows."""
import argparse
from collections import Counter
import gzip
from pathlib import Path

from pilot_manifest import file_hash
from rig_report import save_audit
from sound_series import load
from toca_minute import HOST,Minute,PASSES
from toca_pressure import run as pressure,workload


RASTER={"dtm":"1cca026f826e3631fef3a1ad3202c73ad4d346fce5bdcbed8bd812a6ea4e70b9",
        "osc":"209e36e2ea4b75cf846a35dffd4b2388f43fb9f2b84f9640ead4f8c20247ec06"}


def physical(lines,checkpoint,last,tour):
    """A serial advances on submit, never on a new raster within the same pass."""
    fields={}
    previous=(0,-1)
    large=None
    shape=None
    for line in lines:
        tag,*values=line.split()
        if tag=="[tour-shapes]" and tour and shape is None:
            shape=tuple(map(int,values))
            continue
        if tag=="[large]" and not tour and large is None:
            large=tuple(map(int,values))
            continue
        if tag!="[batch-map]": raise ValueError("unexpected physical row")
        marker,serial,index,n,tiles,entries,longest,mobile,selector,fb,z,fp,zp,sig,promoted,*data=map(int,values)
        f=marker or checkpoint
        if (marker==checkpoint or not checkpoint<=f<last or (serial,index)<=previous or
                not previous[0]<=serial<=previous[0]+1 or serial<1 or index<0 or not 0<=sig<2**32 or
                not data or len(data)%11 or n!=sum(data[9::11]) or not 0<=promoted<=mobile<=1 or
                not 0<=selector<=2 or not 0<=longest<=n or bool(longest)!=bool(tiles) or
                not 0<=tiles<=entries<=tiles*longest or
                any(d not in (0,1) or not 0<p<=box for d,p,box in zip(data[8::11],data[9::11],data[10::11]))):
            raise ValueError("invalid physical submission")
        if tour:
            if not shape or len(shape)!=9 or shape[:3]!=(serial,index,sig):
                raise ValueError("missing or misplaced Tour shape")
            shape=None
        if f not in fields:
            if f!=checkpoint+len(fields) or serial==previous[0]:
                raise ValueError("missing field or shared submit")
            fields[f]=Counter()
        elif f!=checkpoint+len(fields)-1:
            raise ValueError("raster returned to a closed field")
        count=fields[f]
        count.update(batches=1,prims=n,entries=entries,tiles=tiles,boxes=sum(data[10::11]),mobile=mobile,
                     passes=int(serial!=previous[0]))
        previous=(serial,index)
        if (large is not None)!=(not tour and n>=1024):
            raise ValueError("missing or surplus large raster")
        if large is not None:
            m,s,i,p,prefix,ct32,base,snapshot=large
            triangles=sum(data[j+9] for j in range(0,len(data),11) if data[j+7]==0 and not data[j+6])
            sprites=sum(data[j+9] for j in range(0,len(data),11) if data[j+6]==1 and not data[j+3] and data[j+8])
            if ((m,s,i,p)!=(marker,serial,index,n) or not 0<=prefix==ct32==sprites<=n-base<=n or
                    base!=triangles or snapshot):
                raise ValueError("large raster and material partition disagree")
            count.update(large=1,large_sprites=sprites,large_triangles=triangles)
            large=None
        if mobile and not promoted and selector==1:
            # Do not assign a mixed batch's whole tile list to just one of its materials.
            if all(data[j+2]==0xff000000 and data[j+3] in (19,20) and not data[j+6] and
                   data[j+7:j+9]==[2,1] for j in range(0,len(data),11)):
                count.update(masked_batches=1,masked_prims=n,masked_entries=entries)
            if (len(data)==22 and data[:9]==[0x6b6b,0x5044206,0,19,0,0x80000010,0,2,1] and
                    data[11:20]==[0x6b6b,0x5048206,0xff000000,19,0,0x80000010,0,2,0]):
                count.update(mixed_batches=1,mixed_prims=n,mixed_entries=entries)
    if shape is not None or large is not None or len(fields)!=last-checkpoint:
        raise ValueError("incomplete physical interval")
    return fields


def join_queue(fields,lines,host):
    mobile=0
    for (f,count),line in zip(fields.items(),lines,strict=True):
        i,_,kicks,_,_,size,_=line.split()
        count.update(path1=int(kicks),queue_bytes=int(size))
        mobile+=count["mobile"]
        if int(i)!=f+1 or mobile!=host[f+1][1]:
            raise ValueError(f"{f}: present and consumer disagree")


def totals(fields,a,b):
    result=Counter()
    for f in range(a,b): result.update(fields[f])
    return result


def demand(stage,minute):
    game=minute.game
    key=HOST[game][0]
    root=stage/"ordered-host"
    folder=root/f"{key}-raster-v1-60s"
    proof=folder/"audit-v1.json"
    if file_hash(proof)!=RASTER[key]: raise ValueError("different raster receipt")
    info=load(proof)
    if (info["minute"]!=minute.source or info["game"]!=game or
            any(file_hash(folder/"fixed"/k)!=v for k,v in info["sources"].items())):
        raise ValueError("changed physical census or guest workload")
    checkpoint,first,last,_=minute.window
    with gzip.open(folder/"fixed/raster.log.gz","rt",encoding="ascii") as stream:
        fields=physical(stream,checkpoint,last,key=="osc")
    frontend,log=workload(stage,minute)
    epochs=[line for line in log.splitlines() if line.startswith("[ring-field] ")]
    for f,line in zip(range(5400,6400) if key=="osc" else (),epochs,strict=True):
        i,_,_,_,_,submits,batches,prims,_,_=map(int,line.split()[1:])
        if (i,submits,batches,prims)!=(f,fields[f]["passes"],fields[f]["batches"],fields[f]["prims"]):
            raise ValueError(f"{f}: different palette epoch")
    queue=root/f"{key}-frontend-v1-60s/geometry.txt"
    join_queue(fields,queue.read_text().splitlines()[:-2],minute.host)
    blocks=[]
    for a,r,v in zip(range(checkpoint,last,100),info["blocks"],frontend["blocks"],strict=True):
        count=totals(fields,a,a+100)
        if (not a==r["first"]==v["first"] or any(count[k]!=v[k] for k in ("path1","queue_bytes")) or
                any(count[k]!=sum(p[k] for p in r["paths"].values()) for k in ("batches","prims","entries","tiles","boxes"))):
            raise ValueError(f"{a}: inconsistent geometry or raster block")
        blocks.append(dict(first=a,dispatches=v["dispatches"],unpacks=v["unpacks"],**count))
    all_fields=totals(fields,checkpoint,last)
    if (all_fields["batches"]!=info["rasters"] or
            all_fields["passes"]!=last-checkpoint+minute.matched["coverage"].get("ring",{}).get("cuts",0) or
            [b["passes"] for b in blocks if b["first"]>=first]!=PASSES[game]):
        raise ValueError("unmatched submit boundaries")
    return fields,dict(game=game,host=minute.source,raster=RASTER[key],frontend=frontend["census"],
                       complete=all_fields,race=totals(fields,first,last),blocks=blocks)


def run(stage,game,folder):
    if folder:
        pressure(folder,stage)
        source=folder/"pressure-v1.json"
        phone=load(source)
        game=load(folder/"series.json")["game"]
    minute=Minute(game,stage)
    fields,receipt=demand(stage,minute)
    if folder:
        if phone["host"]!=minute.source or phone["workload"]["census"]!=receipt["frontend"]:
            raise ValueError("different pressure workload")
        receipt["pressure"]=file_hash(source)
        receipt["windows"]=[]
        for trial in phone["trials"]:
            for block in trial["blocks"]:
                count=totals(fields,block["first"],block["end"])
                if count["mobile"]!=block["mobile"] or count["passes"]!=block["timing"]["compute_passes"]:
                    raise ValueError("different phone pass or MOBILE32 counts")
            windows=trial.get("windows",[trial["worst"]])
            for w in windows:
                a,b=w["first"],w["end"]
                count=totals(fields,a,b)
                if count["mobile"]!=w["mobile"]: raise ValueError("different pressure window")
                receipt["windows"].append(dict(name=trial["name"],first=a,end=b,wall_ms=w["wall_ms"],demand=count))
    else:
        folder=stage/"ordered-host"/(HOST[game][0]+"-raster-v1-60s")
    target=folder/"demand-v1.json"
    save_audit(target,receipt)
    print(target,file_hash(target),receipt["race"])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--game",choices=HOST)
    mode.add_argument("--series",type=Path)
    p.add_argument("--stage",type=Path,required=True)
    args=p.parse_args()
    run(args.stage,args.game,args.series.resolve() if args.series else None)
