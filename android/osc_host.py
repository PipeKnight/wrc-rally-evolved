"""Recheck the corrected World Tour straight replays and the separate steering producer."""
import argparse
from collections import Counter
from contextlib import ExitStack,redirect_stdout
from functools import partial
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile

import check_ordered_host as replay
from check_ordered_map import tour_instrument,tour_join,tour_map
import dtm_host as host
from dtm_check import pictures
from dtm_turn import check_sample
import gs_audit as gs
from gs_series import ordered_receipt,palette_coverage,receipt
from ordered_clock_audit import clut_dispatch,tour_dispatch,verify
from ordered_live import TOUR_COVERAGE,clut_population,column_population,tour_steering
from pilot_gs import TOUR_MIXED,TOUR_OVERLAY
from pilot_manifest import file_hash
from rig_report import records,save_audit
from rig_route import messages,packets


ROOT=host.SRC.parents[1]/"toca-race-driver-3/local/android"
CHECK=ROOT/"run-20261221-051318/rig-osc-5100.state"
STEERING=ROOT/"run-20261221-063549"
LIVE=ROOT/"run-20261221-102742"
STREAMS={5480:ROOT/"run-20261221-063753",6100:ROOT/"run-20261221-064220"}
MAP=host.BUILD/"osc-map-v8"
STRAIGHT=host.BUILD/"osc-straight-v8"
RENDER=host.BUILD/"osc-real-v8"
TOUR=host.BUILD/"tour"
PALETTE=host.BUILD/"osc-palette"
PALETTE_RENDER=host.BUILD/"osc-real-v9"
COLUMNS=host.BUILD/"osc-columns-v11"
COLUMN_RENDER=host.BUILD/"osc-real-v11"
SAMPLES={False:"551650954a9943ada0817eae4efe4a436f8aad9fa76f5979929bb6ee20ba4399",
         True:"95273805d92de288779b4e7bfac5181cb6eb731bcd04c31cb4cb5ded189a64fe"}
ROUTES={False:"281a3d3ddb762621a82bc103430460972b55446ab0cff334f64919ecee26ea1e",
        True:"6cd0be6ac0d7a97d2ec35f49a427d80bfea4ff42d9f9c4ddb79de01bca9e6d33"}


def controls(ref,steering):
    meta,rows,_,_=records(ref)
    if (meta["route_id"]!=ROUTES[steering] or meta["route"]["rtc"]!=1700000000 or
            not meta.get("joint_vu") or meta["inputs"]["initial_state_sha256"]!=file_hash(CHECK) or
            meta["observed"]["boot"]!="SLUS_211.82 boot 00120008" or
            list(rows)!=list(range(5101,6401 if steering else 6201))):
        raise ValueError("unmatched World Tour tape, checkpoint or producer")
    return meta,rows


def sample(path,steering):
    data=packets(path,TOUR_MIXED)
    if data["sha256"]!=SAMPLES[steering]: raise ValueError("wrong World Tour GIF sample")
    if not steering:
        # Only the straight producer has an Android PGS1 at marker 5534.
        source=messages(path,TOUR_MIXED)
        with ExitStack() as stack:
            stream=gs.maps(stack,STREAMS[5480]/"gs-packets.bin")
            for n,(f,k,x,y,p) in enumerate(gs.messages(stream),1):
                if TOUR_MIXED<=f<TOUR_MIXED+8 and k in (1,5,6):
                    check_sample(source,n,f,k,x,y,p)
        if next(source,None): raise ValueError("short straight command stream")
    return data


def producer(work,mode,steering=True):
    ref=STEERING if steering else STREAMS[5480]
    meta,expected=controls(ref,steering)
    def read(path):
        return [s.split() for s in path.read_text().splitlines()]
    def wire(path):
        return [(int(f),data) for f,t,data in read(path/"rig-polls.txt")]
    log=(work/"host.log").read_text(errors="replace")
    rows=read(work/"rig-fields.txt")
    polls=wire(work)
    if ("llvmpipe" not in log or log.splitlines().count("[host-stop] frame limit reached")!=1 or
            [int(r[0]) for r in rows]!=list(range(5101,6401)) or
            [f for f,_ in polls]!=list(range(5100,6400)) or polls[:len(expected)]!=wire(ref)):
        raise ValueError("incomplete World Tour execution or SIO2 divergence")
    for r in rows[:len(expected)]:
        f=int(r[0])
        if len(r)!=11 or int(r[4])!=expected[f][4] or list(map(float,r[6:10]))!=expected[f][6:10]:
            raise ValueError(f"{f}: World Tour clock or pose divergence")
    gif=sample(work/"rig-gif.bin",steering)
    if not steering:
        # The producer runs to 6400. The final 200 neutral latches are outside
        # the straight control; never include them in the Android comparison.
        return dict(route=meta["route_id"],fields=len(expected),sio2=len(expected),sample=gif)
    audio=[list(map(int,r)) for r in read(work/"spu2.txt")]
    if audio!=[[f,800*(f-5100),25*(f-5100)] for f in expected]:
        raise ValueError("missing, silent or mistimed SPU2 batch")
    coverage=ordered_receipt(log,mode)
    if mode:
        mobile=[int(r[5]) for r in rows]
        tour_steering(coverage,mobile)
        clean,prior=controls(LIVE,True)
        if (clean["inputs"]["staged_archives_sha256"]!=meta["inputs"]["staged_archives_sha256"] or
                mode==15 and (mobile!=[r[5] for r in prior.values()] or
                any(coverage[k]!=v for k,v in clean["ordered"].items() if k!="device"))):
            raise ValueError("changed corrected Android control")
    files=[work/k for k in (*host.RAW,"rig-gif.bin") if k!="raster.log"]
    return dict(route=meta["route_id"],fields=len(rows),sio2=len(polls),sample=gif,
                frames=audio[-1][1],active=audio[-1][2],coverage=coverage,
                hashes={p.name:file_hash(p) for p in files})


def mapping(text,coverage):
    with redirect_stdout(io.StringIO()):
        return tour_map(text,coverage)


def census():
    arms={}
    maps={}
    for mode in (15,47):
        work=host.BUILD/f"{MAP.name}-{mode}"
        arms[mode]=producer(work,mode)
        path=work/"raster.log"
        arms[mode]["hashes"][path.name]=file_hash(path)
        maps[mode]=mapping(path.read_text(),arms[mode]["coverage"])
        counts=Counter()
        for r in maps[mode]["batches"]:
            counts[r["field"] or 5100]+=int(r["path"]!="fallback")
        n=0
        for line in (work/"rig-fields.txt").read_text().splitlines():
            fields=line.split()
            n+=counts.pop(int(fields[0])-1)
            if n!=int(fields[5]): raise ValueError("unexpected MOBILE32 increment at "+fields[0])
        if counts: raise ValueError("extra render marker")
    palette_coverage({k:v["coverage"] for k,v in arms.items()})
    joined=tour_join(maps[15],maps[47],arms[47]["coverage"])
    rows=joined.pop("changes")
    panels=[]
    for first,end in ((5400,6400),(5534,5542),(5670,6260),(6390,6400)):
        totals=Counter()
        for f,_,_,kind,n,sprites,_ in rows:
            if first<=f<end:
                totals.update({kind:1,kind+"_prims":n,"sprites":sprites})
        panels.append(dict(first=first,end=end,**totals))
    sources=[MAP,host.BUILD/"osc-ee/libps2game.a",host.BUILD/"osc-vu/mobile.a"]
    out=dict(arms=arms,panels=panels,changes_sha256=hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
             sources={str(p.relative_to(host.BUILD)):file_hash(p) for p in sources},**joined)
    save_audit(host.BUILD/"osc-census-v8.json",out)
    print("Steering",joined,panels,flush=True)
    return arms


def compare_replays():
    straight=producer(host.BUILD/f"{STRAIGHT.name}-15",15,False)
    checks={m:ordered_receipt((TOUR/f"micro-{m}.txt").read_text(),m,suite=8) for m in (15,47,45,0,4)}
    palette_coverage(checks)
    result=dict(straight=straight,windows={},micro=checks)
    files=[TOUR/"tour-v8",TOUR/"shapes-v8",*(TOUR/f"micro-{m}.txt" for m in checks)]
    for start,ref in STREAMS.items():
        meta,_=controls(ref,False)
        expected=receipt((ref/"runtime-waits.txt").read_text(),"record")
        if expected["first"]!=start or any(file_hash(ref/k)!=v for k,v in meta["stream"].items()):
            raise ValueError("different World Tour capture")
        maps={}
        coverage={}
        baseline=None
        def verify_log(path,mode):
            nonlocal baseline
            files.append(path)
            log=path.read_text()
            rows=[s for s in log.splitlines() if s.startswith("[host-control] ")]
            if baseline is None: baseline=rows
            c=ordered_receipt(log,mode)
            if (receipt(log,"verify")!=expected or len(rows)!=105 or rows!=baseline or
                    any(s.split()[1:3]!=["VRAM",str(f)] or s.split()[4]!="4194304"
                        for f,s in enumerate(rows[:-1],start-4)) or
                    rows[-1].split()[1:4]!=["/gs-end.bin",str(start+99),str(expected["commands"])] or
                    coverage.setdefault(mode,c)!=c):
                raise ValueError(f"unmatched replay, image or closing state in {path.name}")
            return log
        for mode in (0,15,47):
            log=verify_log(TOUR/f"shapes-{start}-{mode}.txt",mode)
            if mode: maps[mode]=mapping(log,coverage[mode])
        palette_coverage(coverage)
        joined=tour_join(maps[15],maps[47],coverage[47])
        if any(joined[k]!=v for k,v in TOUR_COVERAGE[start].items()):
            raise ValueError("different shape census")
        joined["changes_sha256"]=hashlib.sha256(json.dumps(joined.pop("changes")).encode()).hexdigest()
        joined.update(stream=meta["stream"],pictures_sha256=hashlib.sha256(json.dumps(baseline).encode()).hexdigest(),
                      clocks={})
        for first in (start,TOUR_MIXED) if start==5480 else (start,):
            clocks={}
            for mode in (0,15,47):
                log=verify_log(TOUR/f"{first}-{mode}.txt",mode)
                journal=replay.clock_file(TOUR/"tour-v8",ref,mode,first,start)
                files.append(journal)
                r=verify(journal.read_bytes(),log,coverage[mode],first,mode,period=1)
                clocks[mode]=r
                if not mode: continue
                draws=[b for b in maps[mode]["batches"] if first<=b["field"]<first+8]
                for a,b in zip(draws,r["draws"],strict=True):
                    if any(a[k]!=b[k] for k in ("field","serial","index","path","prims","setups","table","signature")):
                        raise ValueError(f"{first}/{mode}: map and physical clock differ")
            info=tour_dispatch(clocks,first)
            joined["clocks"][first]=dict(commands=r["commands"],rasters=len(r["draws"]),
                workload=info["workload"],descriptors=info["descriptors"],
                groups={k:[v["commands"],v["prims"]] for k,v in info["matched"].items()})
        result["windows"][start]=joined
        print("Straight",start,joined["rasters"],joined["prefix"],joined["tour"],joined["clocks"],flush=True)
    result["hashes"]={p.name:file_hash(p) for p in files}
    save_audit(TOUR/"replay-v8.json",result)


def differential(arms):
    result=dict(binary=file_hash(RENDER),runs={})
    for mode in (0,15,47):
        work=host.BUILD/f"{RENDER.name}-{mode}"
        entry=producer(work,mode)
        path=work/"pictures.txt"
        frames,closing=pictures(path,checkpoint=5100,limit=6400)
        if not mode:
            base,final=frames,closing
        else:
            for f,(a,b) in enumerate(zip(base,frames,strict=True),5101):
                if a!=b:
                    section=("picture","field","primitives","display","registers","VRAM","CLUT")
                    raise ValueError(f"{mode}/{f}: changed {[k for k,x,y in zip(section,a,b) if x!=y]}")
            if closing!=final or entry["coverage"]!=arms[mode]["coverage"]:
                raise ValueError("changed World Tour closing state or dispatch coverage")
        entry["hashes"][path.name]=file_hash(path)
        entry["closing"]=closing
        result["runs"][mode]=entry
        print("Rendered",mode,len(frames),file_hash(path),closing)
    save_audit(host.BUILD/"osc-real-v8.json",result)


def drive(binary,mode,*,render=False):
    straight=binary==STRAIGHT
    ref=STREAMS[5480] if straight else STEERING
    controls(ref,not straight)
    iso,=(host.SRC.parents[1]/"Disc-Images/toca-race-driver-3").glob("*.iso")
    raw=TOUR/"rig-gif.bin" if straight else host.BUILD/"osc-map-v8-15/rig-gif.bin"
    if binary==MAP and mode==15: raw=None
    elif file_hash(raw)!=SAMPLES[not straight]: raise ValueError("wrong sample for tape")
    if (host.BUILD/f"{binary.name}-{mode}/host.log").exists():
        raise ValueError("audit the archived producer instead of replacing its receipts")
    with tempfile.TemporaryDirectory(dir=host.BUILD) as tmp:
        tape=ref/"rig-input.txt"
        if straight:
            extra="".join(f"{i} 0 128 128 0 0\n" for i in range(6201,6401))
            p=Path(tmp)/tape.name
            p.write_bytes(tape.read_bytes()+extra.encode())
            tape=p
        host.execute(binary,mode,iso,CHECK,tape,sample=raw,render=render or binary in (RENDER,PALETTE_RENDER,COLUMN_RENDER))


def additional_replays(columns=False,*,runtime_height=False):
    """Verify clock and picture records against the independent v8 mode 0/15 controls."""
    from ordered_clock_audit import column_dispatch
    work,tag,version,trial=(COLUMNS,"columns",11,50) if columns else (PALETTE,"palette",9,48)
    if runtime_height:
        if not columns: raise ValueError("the runtime FST comparison requires Columns")
        work,version=host.BUILD/"osc-columns-v19",19
    binary=work/f"{tag}-v{version}"
    files=[binary]
    tests={}
    for mode in (0,4,15,trial):
        path=work/f"micro-{mode}.txt"
        files.append(path)
        tests[mode]=ordered_receipt(path.read_text(),mode,suite=version)
    palette_coverage(tests)
    out=dict(micro=tests,windows={})
    for first in (*STREAMS,TOUR_OVERLAY) if columns else STREAMS:
        start=6100 if first==TOUR_OVERLAY else first
        ref=STREAMS[start]
        meta,_=controls(ref,False)
        expected=receipt((ref/"runtime-waits.txt").read_text(),"record")
        if expected["first"]!=start or any(file_hash(ref/k)!=v for k,v in meta["stream"].items()):
            raise ValueError("unmatched World Tour stream")
        prior=TOUR/f"{start}-0.txt"
        prior_arm=TOUR/f"{start}-15.txt"
        files.extend((prior,prior_arm))
        def images(log):
            return [s for s in log.splitlines() if s.startswith("[host-control] ")]
        oracle=images(prior.read_text())
        coverage={}
        clocks={}
        for mode in (0,15,trial):
            path=work/f"{first}-{mode}.txt"
            journal=replay.clock_file(binary,ref,mode,first,start)
            files.extend((path,journal))
            log=path.read_text()
            if (len(oracle)!=105 or "llvmpipe" not in log or receipt(log,"verify")!=expected or
                    images(log)!=oracle or oracle[-1].split()[1]!="/gs-end.bin"):
                raise ValueError(f"{first}/{mode}: different World Tour picture or closing state")
            coverage[mode]=ordered_receipt(log,mode)
            clocks[mode]=verify(journal.read_bytes(),log,coverage[mode],first,mode,period=1)
            if clocks[mode]["version"]!=version: raise ValueError("unexpected World Tour clock suite")
        palette_coverage(coverage)
        if (coverage[15]!=ordered_receipt(prior_arm.read_text(),15) or
                coverage[trial][tag]!=(column_population if columns else clut_population)(start)):
            raise ValueError("changed World Tour decode, selection or shader coverage")
        join=(column_dispatch if columns else clut_dispatch)(clocks,first)
        key="signatures" if columns else "workgroups"
        out["windows"][first]=dict(stream=meta["stream"],coverage=coverage[trial],workload=join["workload"],
                                    descriptors=join["descriptors"],**{key:join[key]})
        print(tag,first,coverage[trial][tag],join[key],join["descriptors"])
    out["hashes"]={str(p.relative_to(host.BUILD)):file_hash(p) for p in files}
    save_audit(work/f"replay-v{version}.json",out)


def additional_render(columns=False,*,runtime_height=False):
    binary,trial,tag=(COLUMN_RENDER,50,"columns") if columns else (PALETTE_RENDER,48,"palette")
    if runtime_height:
        if not columns: raise ValueError("the runtime FST comparison requires Columns")
        binary=host.BUILD/"osc-real-v19"
    prior=json.loads((host.BUILD/"osc-real-v8.json").read_text())
    base=host.BUILD/f"{RENDER.name}-0/pictures.txt"
    if file_hash(base)!=prior["runs"]["0"]["hashes"]["pictures.txt"]:
        raise ValueError("changed World Tour reference")
    oracle=pictures(base,checkpoint=5100,limit=6400)
    out=dict(binary=file_hash(binary),reference=file_hash(host.BUILD/"osc-real-v8.json"),runs={})
    for mode in (15,trial):
        work=host.BUILD/f"{binary.name}-{mode}"
        entry=producer(work,mode)
        path=work/"pictures.txt"
        rendered=pictures(path,checkpoint=5100,limit=6400)
        if (rendered!=oracle or entry["hashes"]["spu2.txt"]!=prior["runs"]["0"]["hashes"]["spu2.txt"] or
                mode==15 and entry["coverage"]!=prior["runs"]["15"]["coverage"]):
            raise ValueError(f"{mode}: World Tour render or SPU2 mismatch")
        entry["hashes"][path.name]=file_hash(path)
        entry["closing"]=rendered[1]
        out["runs"][mode]=entry
        print(tag,"steering",mode,len(rendered[0]),file_hash(path),entry["coverage"].get(tag))
    palette_coverage({m:r["coverage"] for m,r in out["runs"].items()})
    save_audit(binary.with_suffix(".json"),out)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-census",action="store_true")
    parser.add_argument("--render",action="store_true")
    parser.add_argument("--audit-render",action="store_true")
    extra=parser.add_mutually_exclusive_group()
    extra.add_argument("--audit-palette",action="store_true",help="Recheck v9 captures; add --audit-render for steering")
    extra.add_argument("--audit-columns",action="store_true",help="Recheck v11 captures; add --audit-render for steering")
    extra.add_argument("--runtime-columns",action="store_true",help="Recheck the threaded v19 runtime FST comparison")
    args=parser.parse_args()
    os.umask(0o077)
    if args.audit_palette or args.audit_columns or args.runtime_columns:
        if args.build_census or args.render: parser.error("use the archived receipts")
        columns=args.audit_columns or args.runtime_columns
        additional_replays(columns,runtime_height=args.runtime_columns)
        if args.audit_render: additional_render(columns,runtime_height=args.runtime_columns)
        raise SystemExit
    if args.build_census:
        if MAP.exists() or STRAIGHT.exists(): raise ValueError("use the archived census")
        host.build(MAP.name,osc=True,diagnostic=partial(tour_instrument,live=True))
        STRAIGHT.symlink_to(MAP)
        for binary,mode in ((STRAIGHT,15),(MAP,15),(MAP,47)): drive(binary,mode)
    arms=census()
    compare_replays()
    if args.render:
        if RENDER.exists(): raise ValueError("use the archived rendered comparison")
        host.build(RENDER.name,osc=True,render=True)
        for mode in (0,15,47): drive(RENDER,mode)
    if args.render or args.audit_render: differential(arms)
