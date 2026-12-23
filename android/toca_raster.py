"""Reconcile the minute's physical raster demand with the short steering journal and fixed run."""
import argparse
from collections import Counter,defaultdict
import gzip
import hashlib
import shutil
import tempfile
from pathlib import Path

import dtm_host as host
from check_ordered_map import parse,tour_instrument,tour_map
from pilot_manifest import file_hash
from rig_report import save_audit
from sound_series import load
from toca_distance import GAMES,execute,inspect
from toca_minute import Minute


PREFIX={"dtm":("dtm-host-43","06926003d7419cd618381da676a51f0aa0256f74d074ac29e02fdefde1d69b9f",9700),
        "osc":("osc-map-v8-47","b88ca49ff7846e5bc50ab68fb0484d62ca6c195c14207ff2fe7e7330c1cd9675",6400)}
METRICS=("batches","prims","decoded","tiles","entries","boxes")


def panels(data,minute):
    """The first picture after restore has no opening vblank. All other markers name the opening field."""
    checkpoint,first,last,_=minute.window
    counts=Counter()
    panels=defaultdict(lambda:defaultdict(Counter))
    family=defaultdict(Counter)
    considered=Counter()
    details={}
    previous=(0,-1)
    for r in data["batches"]:
        f=r["field"] or checkpoint
        order=r["serial"],r["index"]
        # A completely culled group still contributes a physical record and can be MOBILE32.
        if (order<=previous or r["field"]==checkpoint or not checkpoint<=f<last or
                not 0<=r["tiles"]<=r["entries"]<=r["tiles"]*r["prims"] or
                bool(r["tiles"])!=bool(r["longest"]) or r["entries"]>r["tiles"]*r["longest"] or
                any(dec not in (0,1) or n<=0 or area<n for _,dec,n,area in r["materials"])):
            raise ValueError(f"{f}: invalid physical raster")
        previous=order
        counts[f]+=int(r["path"]!="fallback")
        a=f-f%100
        demand={k:r[k] for k in METRICS}
        panels[a][r["path"]].update(demand)
        if r["fb"]==0 and r["z"] in (48,49): considered.update(batches=1,prims=r["prims"])
        if f<first: continue
        # A family preserves the complete set of observed masks, mip controls and raw/decoded sources.
        key=(r["path"],r["fb"],r["z"],tuple((m,dec) for m,dec,n,area in r["materials"]))
        family[key].update(demand)
        if key not in details or r["entries"]>details[key]["entries"]:
            details[key]={k:r[k] for k in ("field","serial","index","signature","prims","tiles","entries","longest","materials")}
    if not considered or any(v!=minute.matched["coverage"]["batches"][k] for k,v in considered.items()):
        raise ValueError("different CT32 census")
    mobile=0
    for f,row in minute.host.items():
        mobile+=counts.pop(f-1)
        if mobile!=row[1]: raise ValueError(f"{f}: raster count and present disagree")
    if counts or list(panels)!=list(range(checkpoint,last,100)):
        raise ValueError("missing or extra raster blocks")
    blocks=[dict(first=a,paths=dict(paths)) for a,paths in panels.items()]
    top={}
    for k in ("entries","boxes","prims"):
        top[k]=[dict(path=key[0],fb=key[1],z=key[2],demand=family[key],peak=details[key])
                for key in sorted(family,key=lambda key:-family[key][k])[:12]]
    return dict(rasters=len(data["batches"]),groups=data["groups"],blocks=blocks,families=len(family),top=top)


def run(key,build,capture):
    game=GAMES[key][0]
    minute=Minute(game,host.BUILD.parent)
    prior,sha,short=PREFIX[key]
    prefix=host.BUILD/prior/"raster.log"
    binary=host.BUILD/f"{key}-raster-v1"
    folder=host.BUILD/(binary.name+"-60s")
    target=folder/"fixed/raster.log.gz"
    if file_hash(prefix)!=sha or not all(p.resolve().is_relative_to(Path.home()) for p in
            (prefix,binary,folder,minute.tape,host.SRC,host.ENGINE)):
        raise ValueError("different prefix or non-native raster input")
    if build:
        if binary.exists() or folder.exists(): raise FileExistsError(binary)
        if key=="dtm": host.build(binary.name)
        else: host.build(binary.name,osc=True,diagnostic=lambda work:tour_instrument(work,live=True))
    last=minute.window[2]
    if capture:
        folder.mkdir()
        with tempfile.TemporaryFile(dir=folder) as raster:
            execute(key,binary,folder,last,"fixed",fixed_tape=minute.tape,raster=raster)
            raster.seek(0)
            with gzip.GzipFile(target,"xb",compresslevel=3,mtime=0) as out: shutil.copyfileobj(raster,out)
            raster.seek(0)
            with gzip.open(target,"rb") as stream:
                if hashlib.file_digest(raster,"sha256").digest()!=hashlib.file_digest(stream,"sha256").digest():
                    raise ValueError("damaged raster journal")
    result,files=inspect(key,binary,folder,last,"fixed",fixed_tape=minute.tape)
    fixed=load(minute.tape.parents[1]/"fixed/launch.json")["inputs"]
    inputs=load(folder/"fixed/launch.json")["inputs"]
    if result!=minute.matched or any(v!=fixed[k] for k,v in inputs.items() if k!=binary.name):
        raise ValueError("different fixed steering workload")
    with gzip.open(target,"rb") as stream:
        raw=stream.read()
    if not raw.startswith(prefix.read_bytes()): raise ValueError("changed physical steering prefix")
    files[target.name]=file_hash(target)
    data=(parse if key=="dtm" else tour_map)(raw.decode("ascii"),result["coverage"])
    rows=data["batches"]
    n=sum(r["field"]<short for r in rows)
    if n!=prefix.read_bytes().count(b"[batch-map] ") or rows[n]["field"]!=short:
        raise ValueError("changed steering boundary")
    census=panels(data,minute)
    receipt=folder/"audit-v1.json"
    save_audit(receipt,dict(game=game,minute=minute.source,prefix=sha,matched=n,sources=files,**census))
    print(receipt,file_hash(receipt),n,census["rasters"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=GAMES)
    p.add_argument("--build",action="store_true")
    p.add_argument("--capture",action="store_true")
    args=p.parse_args()
    run(args.key,args.build,args.capture)
