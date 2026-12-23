"""Verify Feedback increments against the original Hockenheim selections and uploads."""
import argparse
import hashlib
import json
import os

import check_ordered_host as replay
from dtm_bridge import match_increment
from dtm_check import pictures
import dtm_host as host
from dtm_turn import ORIGINAL,ROOT,source
from gs_series import FEEDBACK_V17,ordered_receipt,palette_coverage,receipt
from ordered_clock_audit import HEADER,ROW,INSET_ONLY,matched,verify
from ordered_live import feedback_coverage
from pilot_gs import DTM_CLOCKS,DTM_TURN
from pilot_manifest import file_hash
from rig_report import save_audit
import toca_tiles


PGS=host.BUILD/"feedback-v17"
RENDER=host.BUILD/"dtm-real-v17"
PLACEMENT=host.BUILD/"dtm-prefix-v17"
TURN=ROOT/"run-20261221-142300"
BRIDGE="85e3b99055e9bab9ea69900ac08a6a9e2a57b055c881393401c76b3b1dc657bd"


def pinned(path,digest):
    if file_hash(path)!=digest: raise ValueError(f"{path.name}: changed reference")
    return path


def placement(capture=False):
    """Reconstruct the physical selector-2 population after the last worker completes."""
    ref=pinned(host.BUILD/"dtm-prefix-v7.json","cf602157185e5c50cadde2acd52725faa94e98957f6acca409d84cc025f1d45d")
    work=host.BUILD/f"{PLACEMENT.name}-58"
    if capture:
        if PLACEMENT.exists() or work.exists(): raise ValueError("use the existing placement capture")
        host.build(PLACEMENT.name,diagnostic=toca_tiles.instrument,tile_worker=True)
        host.drive(PLACEMENT,58)
    coverage,rows,_,_,_=host.producer(work,58)
    feedback_coverage(coverage,"route",[int(r[5]) for r in rows])
    expected=json.loads(ref.read_text())
    actual=[list(map(int,r.split())) for r in (work/"raster.log").read_text().splitlines()]
    if (len(actual)!=64 or expected["promotions"]!=coverage["prefix"] or
            [r[:-1] for r in actual]!=[r[:-1] for r in expected["rows"]] or
            any(r[-1]!=1 for r in actual)):
        raise ValueError("wrong prefix placement, signature, primitive count or worker")
    pinned(PLACEMENT,"3df36bad1fa6fad8c5bbe77d5bf46338781a5a9247f76a3b50b82146792db3fc")
    files=[ref,PLACEMENT,*(work/name for name in (*host.RAW,"rig-gif.bin"))]
    save_audit(PLACEMENT.with_suffix(".json"),dict(hashes=toca_tiles.hashes(files),coverage=coverage,rows=actual))
    print("worker prefixes",len(actual),coverage["prefix"])
    return coverage


def inset_placement():
    """The combined path must select the exact threaded v15 jobs, including synchronous fallbacks."""
    binary=pinned(host.BUILD/"dtm-inset-v18","0c4ee35445c3bb7f48485cfd5409e35a0071dda4f764feda416f8d413507547d")
    prior=pinned(host.BUILD/"dtm-placement-v15-53/raster.log","1c8ca534e09f860fbcf0911014938b49bbaf9c3a402b639ed84647f29332066d")
    work=host.BUILD/"dtm-inset-v18-60"
    coverage,rows,_,_,_=host.producer(work,60)
    feedback_coverage(coverage,"route",[int(r[5]) for r in rows])
    log=work/"raster.log"
    workers=[int(line.split()[-1]) for line in log.read_text().splitlines()]
    if log.read_bytes()!=prior.read_bytes() or len(workers)!=10041 or sum(workers)!=9923:
        raise ValueError("different Inset worker selection or geometry")
    files=[binary,prior,*(work/name for name in (*host.RAW,"rig-gif.bin"))]
    save_audit(binary.with_suffix(".json"),dict(hashes=toca_tiles.hashes(files),coverage=coverage,workers=sum(workers)))
    print("Inset placements",len(workers),sum(workers),coverage["inset"])
    return coverage


def steering(inset=False):
    render=(pinned(host.BUILD/"dtm-real-v18","835ba6a7535cf81b0ca8992aa6cffc7d54de8f36a4acec38e43c20802da3fe98") if inset else
            pinned(RENDER,"233ba297d8b9536ddc1d575be738ce0b5dd7a889c160ca7113aa3883f63fffec"))
    ref=pinned(host.BUILD/"dtm-real-v7.json","9feaf9c5be06319330428d8afebb4955e0d4c6720f0aa4b36c270c04480ee98a")
    prior=json.loads(ref.read_text())["runs"]
    expected=inset_placement() if inset else placement()
    files=[ref,render,host.BUILD/"dtm-inset-v18.json" if inset else PLACEMENT.with_suffix(".json")]
    coverage={}
    for mode in (43,60) if inset else (43,*FEEDBACK_V17):
        work=host.BUILD/f"{render.name}-{mode}"
        info,rows,audio,wire,_=host.producer(work,mode)
        feedback_coverage(info,"route",[int(r[5]) for r in rows])
        frames,closing=pictures(work/"pictures.txt")
        if (len(frames)!=len(wire) or closing!=prior["0"]["closing"] or
                any(file_hash(work/name)!=prior["0"]["hashes"][name] for name in ("spu2.txt","pictures.txt")) or
                audio[-1]!=[9700,1632000,51000] or mode==43 and info!=prior["43"]["coverage"] or
                mode in (58,60) and info!=expected):
            raise ValueError(f"{mode}: changed Hockenheim workload, pictures or audio")
        files.extend(work/name for name in (*prior["0"]["hashes"],"rig-gif.bin"))
        coverage[mode]=info
        print(mode,len(frames),closing,info["upload"])
    palette_coverage(coverage)
    save_audit(render.with_suffix(".json"),dict(hashes=toca_tiles.hashes(files),coverage=coverage))


def inset_reference(marker,images,files,trial):
    """Join the v15 raw commands without extending its original device-clock contract."""
    if marker==8700:
        log=host.BUILD/"tiles-v15/8700-53.txt"
        stream=host.BUILD/"tiles-v15/run-20261221-034607-53-clock.bin"
    else:
        log=host.BUILD/f"inset-turn-v15/{marker}-53.txt"
        stream=log.with_suffix(".bin")
    files.extend((log,stream))
    text=log.read_text()
    raw=stream.read_bytes()
    magic,v,first,size,mode,inside,n,words,tick=HEADER.unpack_from(raw)
    end=HEADER.size+ROW.size*n
    labels=raw[HEADER.size:end]
    if ((magic,v,first,size,mode,inside,tick)!=(0x31434f54,15,marker,8,53,1,1) or
            [s for s in text.splitlines() if s.startswith("[host-control] ")]!=images or
            hashlib.sha256(labels+raw[end+8*words:]).hexdigest()!=INSET_ONLY[marker] or
            trial["feedback_workload"]!=INSET_ONLY[marker]):
        raise ValueError("changed independent Inset reference")
    rows=[row for row in ROW.iter_unpack(labels) if row[4]==5]
    for row,r in zip(rows,trial["draws"],strict=True):
        if (row[:3]!=(r["field"],r["serial"],r["index"]) or row[8:11]!=(r["prims"],r["setups"],r["signature"])
                or (row[7]==10)!=(r["path"]=="inset")):
            raise ValueError("different Inset addresses or selection")


def replays(inset=False):
    version=18 if inset else 17
    folder=host.BUILD/"inset-v18" if inset else PGS
    trials=(60,) if inset else FEEDBACK_V17
    binary=pinned(folder/"replay","79ed0dbeab879948913a247a919355e1e2e03af2317b0bec6468aa4e15c7ef25" if inset else
                  "228e785d8dfec6bbdcd8f80be2e84a47436dedd3696e46898862d080d117a29a")
    bridge=pinned(TURN/"dtm-bridge-v1.json",BRIDGE)
    baseline=json.loads(bridge.read_text())
    if source(TURN)["stream"]!=baseline["stream"]: raise ValueError("different turn capture")
    files=[binary]
    micro={}
    for mode in (0,4,43,*trials):
        path=folder/f"0-{mode}.txt"
        files.append(path)
        micro[mode]=ordered_receipt(path.read_text(),mode,suite=version)
    palette_coverage(micro)
    windows={}
    for ref,first,prior in (
            (ORIGINAL,8700,pinned(host.BUILD/"tiles-v15/8700-0.txt","df2e096923e8fcf0e60460bc9a6f3fa266d62e75c5654e771d45c7f86e0b03ed")),
            (TURN,DTM_TURN,pinned(host.BUILD/"bridge/9350-0.receipt","b3f4a2624d006cea1dd8ee0cc112b7131825a855e2a8cbd68ffe4d7d95db2650"))):
        files.append(prior)
        images=[s for s in prior.read_text().splitlines() if s.startswith("[host-control] ")]
        expected=receipt((ref/"runtime-waits.txt").read_text(),"record")
        stream=json.loads((ref/"run.json").read_text())["stream"]
        if expected["first"]!=first or any(file_hash(ref/k)!=v for k,v in stream.items()):
            raise ValueError("changed PGS1 input")
        coverage={}
        for marker in DTM_CLOCKS if ref==TURN else (first,):
            clocks={}
            for mode in (0,43,*trials):
                path=folder/f"{marker}-{mode}.txt"
                journal=path.with_suffix(".bin") if inset else replay.clock_file(binary,ref,mode,marker,first)
                files.extend((path,journal))
                text=path.read_text()
                info=ordered_receipt(text,mode)
                if (len(images)!=105 or "llvmpipe" not in text or receipt(text,"verify")!=expected or
                        [s for s in text.splitlines() if s.startswith("[host-control] ")]!=images or
                        coverage.setdefault(mode,info)!=info):
                    raise ValueError(f"{marker}/{mode}: changed pictures, state or workload")
                if mode: feedback_coverage(info,"turn" if ref==TURN else "original")
                clocks[mode]=verify(journal.read_bytes(),text,info,marker,mode,period=1)
                if clocks[mode]["version"]!=version: raise ValueError("wrong Feedback clock")
            palette_coverage(coverage)
            for mode in trials:
                matched(clocks[mode],clocks[43])
                pairs=matched(clocks[43],clocks[mode])
                if ref==TURN: match_increment(baseline["draws"],clocks[43],clocks[mode])
                if mode==59: uploads=pairs["upload -> upload"]
            if inset:
                inset_reference(marker,images,files,clocks[60])
                group=pairs["fallback -> inset"]
                windows[marker]=dict(descriptors={m:c["descriptors"] for m,c in clocks.items()},
                                     rasters=len(clocks[43]["draws"]),inset=coverage[60]["inset"],
                                     changed={k:group[k] for k in ("commands","prims")})
                print(marker,windows[marker])
                continue
            windows[marker]=dict(descriptors={m:c["descriptors"] for m,c in clocks.items()},
                                 rasters=len(clocks[43]["draws"]),joined=coverage[59]["upload"]["joined"],
                                 uploads={k:uploads[k] for k in ("commands","after_commands","records","pixels")})
            print(marker,windows[marker])
    save_audit(folder/f"replay-v{version}.json",dict(windows=windows,micro=micro,bridge=file_hash(bridge),
                                         hashes=toca_tiles.hashes(files)))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("check",choices=("pgs","placement","steering"))
    cli.add_argument("--capture",action="store_true")
    cli.add_argument("--inset",action="store_true",help="Audit the separate threaded v18 comparison")
    args=cli.parse_args()
    os.umask(0o077)
    if args.inset and args.capture: cli.error("audit the archived v18 probes")
    if args.check=="placement" and args.inset: inset_placement()
    elif args.check=="placement": placement(args.capture)
    elif args.capture: cli.error("capture is for the placement probe")
    elif args.check=="pgs": replays(args.inset)
    else: steering(args.inset)
