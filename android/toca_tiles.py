"""Reconcile TOCA tile-worker substitutions with serial PGS1 and steering oracles."""
import argparse
from contextlib import redirect_stdout
import json
import os
import re

import check_ordered_host as replay
from dtm_check import pictures
import dtm_host as dtm
from gs_series import MATCHED_SUITE,TILE_CONTROL,TILE_SUITE,ordered_receipt,palette_coverage,receipt
from ordered_clock_audit import column_dispatch,matched,verify
from ordered_live import sweep_steering
import osc_host as osc
from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
from toca_lanes import STREAMS


ROOT=dtm.BUILD
PGS=ROOT/"tiles-v15"
ARMS={"dtm":(26,55,51,53,49),"osc":(15,56,52,54,50)}
TAGS={49:"sweep",50:"columns",51:"lanes",52:"lanes",53:"inset",54:"inset",55:"overlay",56:"overlay"}


def instrument(work,*,stress=False,force_first=False):
    """Log the final selector at submit, after all worker jobs have been placed."""
    p=work/"gpu.cpp"
    anchor="std::vector<Command> g_commands;"
    code=once(p.read_text(),anchor,anchor+"""
struct TileProbe { unsigned field,index,prims,setups,worker; };
std::vector<TileProbe> probe_tiles;""")
    anchor="    g_shape_params.push_back(param);"
    code=once(code,anchor,"""    probe_tiles.push_back({rig_render_field,unsigned(g_commands.size()-1),prims,
                           unsigned(b.setups.size()/kSetupWords),unsigned(job!=nullptr)});
"""+anchor)
    if stress:
        # Exercise the real open/feed/close path on smaller materials. On
        # alternate fields hold completed jobs until submit and cap backlog
        # at one so the following draws must use the synchronous builder.
        code=once(code,"words % (kPrimWords * tiles::kStreamStep)",
                  "words % (kPrimWords * (rig_render_field%3==0 ? 8u : tiles::kStreamStep))")
        cap=0 if force_first else 1
        for key,replacement in (
                ("tiles::backlog() < tiles::kMaxBacklog",
                 f"tiles::backlog() < (rig_render_field%3==1 ? {cap}u : tiles::kMaxBacklog)"),
                ("    finish_tiles(false);","    if(rig_render_field%3==0) finish_tiles(false);")):
            if code.count(key)!=2: raise ValueError("review helper scheduling")
            code=code.replace(key,replacement)
        code=once(code,"unsigned(job!=nullptr)});",
                  "unsigned(streamed ? 2 : job ? 1 : prims>=tiles::kMinJob ? 3 : 0)});")
    anchor="    place_shapes();"
    p.write_text(once(code,anchor,r"""    for(const auto& row:probe_tiles){
        const auto& c=g_commands.at(row.index);
        if(c.pipeline!=kRaster || c.pending_setups) std::abort();
        if(c.mip!=2) continue;
        const auto& r=g_param_records.at(c.param);
        unsigned hash=2166136261u;
        auto mix=[&](auto& words,unsigned pos,size_t n){
            if(pos+n>words.size()) std::abort();
            for(size_t j=0;j<n;++j) hash=(hash^words.data()[pos+j])*16777619u;
        };
        mix(g_shapes.words,r[1],row.prims*kPrimWords);
        mix(g_arena,r[2],row.setups*kSetupWords);
        if(r[9]!=~0u) mix(g_arena,r[9],row.setups*kMipWords);
        std::fprintf(stdout,"%u %llu %u %u %u %u\n",row.field,(unsigned long long)g_serial,
                     row.index,hash,row.prims,row.worker);
    }
    probe_tiles.clear();
"""+anchor))


def build(game,trace,stress,force_first=False):
    binary=ROOT/f"{game}-{'first' if force_first else 'stress' if stress else 'placement' if trace else 'tiles'}-v15"
    if binary.exists() or any(ROOT.glob(binary.name+"-*")):
        raise ValueError("audit the existing worker runs")
    dtm.build(binary.name,osc=game=="osc",render=not trace,tile_worker=True,
              diagnostic=(lambda work:instrument(work,stress=stress,force_first=force_first)) if trace else None)
    modes=(49,) if force_first else ARMS[game][1:] if trace else ARMS[game]
    for mode in modes:
        (dtm if game=="dtm" else osc).drive(binary,mode,render=not trace)
        print(binary.name,mode,flush=True)


def hashes(paths):
    return {str(p.relative_to(ROOT)):file_hash(p) for p in paths}


def read(path):
    return json.loads(path.read_text())


def serial(game,mode):
    suite=MATCHED_SUITE[mode] if mode in TILE_CONTROL else 14
    src=ROOT/f"{game}-real-v{suite}.json"
    result=read(src)["runs"][str(mode)]
    base=ROOT/f"{src.stem}-{mode}"
    if any(file_hash(base/name)!=digest for name,digest in result["hashes"].items()):
        raise ValueError("different serial steering evidence")
    return src,result


def producer(game,work,mode):
    if game=="osc": return osc.producer(work,mode)["coverage"]
    coverage,rows,_,_,_=dtm.producer(work,mode)
    sweep_steering(coverage,[int(r[5]) for r in rows])
    return coverage


def placement(game,stress=False,force_first=False):
    """The negative control skipped every predicted job, including only part of Inset."""
    old=ROOT/f"{game}-tiles-old"
    binary=ROOT/f"{game}-{'first' if force_first else 'stress' if stress else 'placement'}-v15"
    files=[old,binary]
    results={}
    control,*modes=ARMS[game]
    if force_first: modes=[49]
    for mode in modes:
        tag=TAGS[mode]
        source="columns" if tag=="sweep" else tag
        census=ROOT/f"{game}-{source}-v1-{control}"/f"{source}-v1.json"
        ref=read(census)["draws"]
        before=ROOT/f"{old.name}-{mode}"
        after=ROOT/f"{binary.name}-{mode}"
        prior,expected=serial(game,mode)
        files.extend((census,prior,*(w/k for w in (before,after) for k in (*dtm.RAW,"rig-gif.bin"))))
        def table(path):
            return [list(map(int,s.split())) for s in (path/"raster.log").read_text().splitlines()]
        jobs=table(before)
        keys={tuple(j) for j in jobs}
        missed=sum((f,i,n) in keys for f,s,i,sig,n,*_ in ref)
        log=(before/"host.log").read_text()
        selected,=re.findall(rf"^\[ordered-{tag}\] batches=(\d+) ",log,re.M)
        if (len(jobs)!=len(keys) or len(jobs)!=(66082 if game=="dtm" else 47414) or
                missed!=sum(r[4]>=16 for r in ref) or int(selected)!=len(ref)-missed or not missed or
                log.splitlines().count("[host-stop] frame limit reached")!=1):
            raise ValueError("old worker exclusion does not explain the missing substitutions")
        for key in ("rig-fields.txt","rig-polls.txt"):
            def rows(folder):
                return [(s[0],*(s[4:10] if key=="rig-fields.txt" else s[2:]))
                        for line in (folder/key).read_text().splitlines() if (s:=line.split())]
            if rows(before)!=rows(after): raise ValueError("different guest or input stream")
        if any(file_hash(before/k)!=file_hash(after/k) for k in ("rig-gif.bin","spu2.txt")):
            raise ValueError("different GIF or SPU2 stream")
        actual=table(after)
        if ([r[:5] for r in actual]!=[r[:5] for r in ref] or any(len(r)!=6 for r in actual) or
                producer(game,after,mode)!=expected["coverage"]):
            raise ValueError(f"{game}/{mode}: wrong submit selector, physical draw or workload")
        if stress:
            paths=[r[5] for r in actual]
            # Sweep is the first draw. At a backlog cap of one it cannot
            # be displaced by an earlier job. Test cap zero independently.
            if mode==49:
                schedule=(2,3 if force_first else 1,1)
                if any(k!=schedule[f%3] or (f%3!=0 and i) for f,s,i,sig,n,k in actual):
                    raise ValueError("unexpected first-draw placement")
            elif (not {1,2,3}<=set(paths)<={0,1,2,3} or
                    any((key==0 and n>=16) or (key==2 and (f%3!=0 or n<8)) or
                        (key in (1,3) and n<16) for f,s,i,sig,n,key in actual)):
                raise ValueError("incomplete or inconsistent worker stress")
            results[mode]=dict(zip(("small","closed","streamed","backlog"),map(paths.count,range(4))))
        else:
            if any(r[5]!=int((r[0],r[2],r[4]) in keys) for r in actual):
                raise ValueError("worker population differs from the original failure")
            results[mode]=dict(before=int(selected),missing=missed,after=len(actual),worker=sum(r[5] for r in actual))
        print(game,mode,results[mode],flush=True)
    save_audit(binary.with_suffix(".json"),dict(runs=results,hashes=hashes(files)))


def steering(game):
    binary=ROOT/f"{game}-tiles-v15"
    base=ROOT/("dtm-real-v7" if game=="dtm" else "osc-real-v8")
    oracle=ROOT/f"{base.name}-0/pictures.txt"
    start,end=(8000,9700) if game=="dtm" else (5100,6400)
    if file_hash(oracle)!=read(base.with_suffix(".json"))["runs"]["0"]["hashes"]["pictures.txt"]:
        raise ValueError("changed original mode 0")
    images=pictures(oracle,checkpoint=start,limit=end)
    files=[binary,oracle]
    coverage={}
    for mode in ARMS[game]:
        prior,expected=serial(game,mode)
        work=ROOT/f"{binary.name}-{mode}"
        coverage[mode]=producer(game,work,mode)
        files.extend((prior,*(work/name for name in expected["hashes"])))
        if (pictures(work/"pictures.txt",checkpoint=start,limit=end)!=images or
                coverage[mode]!=expected["coverage"] or
                any(file_hash(work/k)!=expected["hashes"][k] for k in ("rig-gif.bin","spu2.txt","pictures.txt"))):
            raise ValueError("different worker output or altered serial coverage")
        print(game,mode,len(images[0]),images[1],flush=True)
    palette_coverage(coverage)
    save_audit(binary.with_suffix(".json"),dict(pictures=len(images[0]),closing=images[1],
               coverage=coverage,hashes=hashes(files)))


def replay_windows():
    for f in (8700,5480,6100,6115):
        first=6100 if f==6115 else f
        modes=[0,15,50] if f==6115 else [0,*ARMS["dtm" if f==8700 else "osc"]]
        yield f,first,modes


def captures():
    binary=PGS/PGS.name
    for f,first,modes in replay_windows():
        def keep(m,log,coverage):
            with (PGS/f"{f}-{m}.txt").open("x") as out: out.write(log)
        with (PGS/f"driver-{f}.txt").open("x") as out,redirect_stdout(out):
            replay.test(binary,modes,STREAMS[first],local=True,inspect=keep,clock=True,clock_first=f)


def replays():
    binary=PGS/PGS.name
    files=[binary]
    micro={}
    for mode in (0,4,26,15,*TAGS):
        path=PGS/f"micro-{mode}.txt"
        files.append(path)
        micro[mode]=ordered_receipt(path.read_text(),mode,suite=TILE_SUITE)
    palette_coverage(micro)
    windows={}
    for f,first,modes in replay_windows():
        stream=STREAMS[first]
        expected=receipt((stream/"runtime-waits.txt").read_text(),"record")
        if expected["first"]!=first or any(file_hash(stream/k)!=v for k,v in read(stream/"run.json")["stream"].items()):
            raise ValueError("changed replay input")
        base=ROOT/"overlay-v14"/f"{first}-0.txt"
        files.append(base)
        def oracle(log):
            return [r for r in log.splitlines() if r.startswith("[host-control] ")]
        images=oracle(base.read_text())
        clocks={}
        coverage={}
        for m in modes:
            path=PGS/f"{f}-{m}.txt"
            journal=replay.clock_file(binary,stream,m,f,first)
            files.extend((path,journal))
            log=path.read_text()
            if (len(images)!=105 or images[-1].split()[1]!="/gs-end.bin" or "llvmpipe" not in log or
                    oracle(log)!=images or receipt(log,"verify")!=expected):
                raise ValueError("different PGS1 pictures, closing state or commands")
            coverage[m]=ordered_receipt(log,m)
            clocks[m]=verify(journal.read_bytes(),log,coverage[m],f,m,period=1)
            if clocks[m]["version"]!=TILE_SUITE: raise ValueError("different clock version")
        palette_coverage(coverage)
        if 50 in modes: column_dispatch(clocks,f)
        for m in modes[2:]:
            a,b=clocks[modes[1]],clocks[m]
            matched(a,b)
            matched(b,a)
        windows[f]={m:c["descriptors"] for m,c in clocks.items()}
        print(f,modes,len(images)-1,"pictures and closing state",flush=True)
    save_audit(PGS/"replay-v15.json",dict(windows=windows,micro=micro,hashes=hashes(files)))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",choices=(*ARMS,"pgs"))
    parser.add_argument("--capture",action="store_true")
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--trace",action="store_true")
    group.add_argument("--stress",action="store_true")
    group.add_argument("--force-first",action="store_true",help="force synchronous placement of the first DTM draw")
    args=parser.parse_args()
    if args.force_first:
        if args.game!="dtm": parser.error("use the DTM sweep")
        args.stress=True
    os.umask(0o077)
    if args.game=="pgs":
        if args.trace or args.stress: parser.error("trace the live producer")
        if args.capture: captures()
        replays()
    else:
        trace=args.trace or args.stress
        if args.capture: build(args.game,trace,args.stress,args.force_first)
        if trace: placement(args.game,args.stress,args.force_first)
        else: steering(args.game)
