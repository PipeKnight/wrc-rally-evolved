"""Recheck TourUpload or TourRing against the accepted Tour on the same inputs."""
import argparse
import hashlib
import json
import os

import check_ordered_host as replay
from dtm_check import pictures
import dtm_host as host
from gs_series import ordered_receipt,palette_coverage,receipt
from ordered_clock_audit import tour_upload_dispatch,verify
from ordered_live import TOUR_COVERAGE,tour_ring
import osc_host as osc
from pilot_gs import TOUR_MIXED
from pilot_manifest import file_hash
from rig_report import save_audit


ROOT=host.BUILD/"tour-join-v16"
RENDER=host.BUILD/"osc-real-v16"


def replays(*,ring=False):
    root,version,candidate=(host.BUILD/"tour-ring-v20",20,61) if ring else (ROOT,16,57)
    binary=root/"replay"
    prior=osc.TOUR/"replay-v8.json"
    if file_hash(prior)!="21c81c2d5a932c67c53c08b4baa7e4f15e4dfe0f3fdb7438f10a352b4fed4b8d":
        raise ValueError("different Tour replay reference")
    control=json.loads(prior.read_text())
    files=[binary,prior]
    micro={}
    for mode in (0,4,47,candidate):
        path=root/f"0-{mode}.txt"
        files.append(path)
        micro[mode]=ordered_receipt(path.read_text(),mode,suite=version)
    palette_coverage(micro)
    windows={}
    for first,ref in osc.STREAMS.items():
        base=control["windows"][str(first)]
        meta,_=osc.controls(ref,False)
        expected=receipt((ref/"runtime-waits.txt").read_text(),"record")
        if (expected["first"]!=first or base["stream"]!=meta["stream"] or
                any(file_hash(ref/k)!=v for k,v in base["stream"].items())):
            raise ValueError("different Tour capture")
        coverage={}
        for f in (first,TOUR_MIXED) if first==5480 and not ring else (first,):
            clocks={}
            for mode in (0,47,candidate):
                path=root/f"{f}-{mode}.txt"
                files.append(path)
                text=path.read_text()
                lines=[s for s in text.splitlines() if s.startswith("[host-control] ")]
                info=ordered_receipt(text,mode)
                if (len(lines)!=105 or "llvmpipe" not in text or receipt(text,"verify")!=expected or
                        hashlib.sha256(json.dumps(lines).encode()).hexdigest()!=base["pictures_sha256"] or
                        coverage.setdefault(mode,info)!=info):
                    raise ValueError(f"{f}/{mode}: changed pictures, closing state or commands")
                if ring:
                    if "[ordered-clock]" in text: raise ValueError("unexpected TourRing clock")
                    continue
                journal=replay.clock_file(binary,ref,mode,f,first)
                files.append(journal)
                clocks[mode]=verify(journal.read_bytes(),text,info,f,mode,period=1)
                if clocks[mode]["version"]!=16: raise ValueError("wrong TourUpload clock")
            palette_coverage(coverage)
            if any(coverage[47][k]!=v for k,v in TOUR_COVERAGE[first].items()):
                raise ValueError("wrong Tour replay coverage")
            if ring:
                tour_ring(coverage[candidate],first)
                windows[f]=dict(pictures_sha256=base["pictures_sha256"],stream=meta["stream"],coverage=coverage)
                print(f,"104 pictures and closing state",coverage[candidate]["ring"])
                continue
            joined=tour_upload_dispatch(clocks,f)
            row=joined["matched"]["upload -> upload"]
            windows[f]=dict(workload=joined["workload"],descriptors=joined["descriptors"],
                            rasters=len(clocks[57]["draws"]),uploads={k:row[k] for k in
                            ("commands","after_commands","removed","records","pixels")})
            print(f,windows[f])
    hashes={str(p.relative_to(host.BUILD)):file_hash(p) for p in files}
    save_audit(root/f"replay-v{version}.json",dict(windows=windows,micro=micro,hashes=hashes))


def steering(*,ring=False):
    render,candidate=(host.BUILD/"osc-real-v20",61) if ring else (RENDER,57)
    prior=host.BUILD/"osc-real-v8.json"
    if file_hash(prior)!="aeb4099860db43d0e5f12897b4c2be335fa513df8cdd1f4df48f337b0982dc3f":
        raise ValueError("different steering reference")
    control=json.loads(prior.read_text())["runs"]
    result={}
    for mode in (47,candidate):
        path=host.BUILD/f"{render.name}-{mode}"
        item=osc.producer(path,mode)
        item["sample"]["paths"]={str(k):v for k,v in item["sample"]["paths"].items()}
        frames,closing=pictures(path/"pictures.txt",checkpoint=5100,limit=6400)
        item["hashes"]["pictures.txt"]=file_hash(path/"pictures.txt")
        item["closing"]=closing
        if (len(frames)!=1300 or closing!=control["0"]["closing"] or
                any(item["hashes"][k]!=control["0"]["hashes"][k] for k in ("pictures.txt","spu2.txt","rig-gif.bin")) or
                any(item[k]!=v for k,v in control["47"].items() if k not in ("hashes","coverage")) or
                mode==47 and item["coverage"]!=control["47"]["coverage"]):
            raise ValueError(f"{mode}: changed steering production, rendering or audio")
        result[mode]=item
        print(mode,len(frames),closing,item["coverage"]["ring" if ring else "upload"])
    palette_coverage({k:v["coverage"] for k,v in result.items()})
    save_audit(render.with_suffix(".json"),dict(binary=file_hash(render),runs=result))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("check",choices=("pgs","steering"))
    cli.add_argument("--ring",action="store_true")
    args=cli.parse_args()
    os.umask(0o077)
    (replays if args.check=="pgs" else steering)(ring=args.ring)
