"""Join SPU2 write gaps, observed queue levels and thread clocks on measured steering fields."""
import argparse
from math import gcd
from pathlib import Path
from statistics import median

from audio_budget import NS,RATE
from pilot_manifest import file_hash
from rig_report import quantile,records,save_audit
from sound_audit import Sample
from toca_hotspots import WINDOWS
from toca_latency import evidence
from toca_supply import profile


def shortage(spans,start,initial,capacity,gain):
    """Optimistic continuous drain with a finite reservoir and elastic write timing.

    Start at the latest possible initial read query. No PCM from the new
    field can arrive before first_write. Allow its whole payload to arrive
    anywhere up to last_write, including while the consumer is reading.
    Never bank more than capacity. Ignore callback granularity and latency.
    """
    if not 0<=initial<=capacity or capacity<=0 or type(gain)!=int or gain<0 or not spans:
        raise ValueError("invalid reservoir")
    scale=NS*(100+gain)
    level=initial*scale
    peak=0
    worst=None
    previous=start
    for i,(begin,end,frames) in enumerate(spans):
        if not previous<=begin<=end or frames<=0: raise ValueError("invalid write span")
        level-=(begin-previous)*RATE*100
        if -level>peak: peak,worst=-level,(i,"first")
        level=min(capacity*scale,level+frames*scale-(end-begin)*RATE*100)
        if -level>peak: peak,worst=-level,(i,"last")
        previous=end
    return (peak+scale-1)//scale,worst


def minimum(spans,sample,initial,capacity):
    def deficit(gain):
        n,worst=shortage(spans,sample.before,initial,capacity,gain)
        return dict(frames_ceil=n,after=sample.index+worst[0] if worst else None,
                    edge=worst[1] if worst else None)
    if not initial and spans and spans[0][0]>sample.before:
        # A positive wait cannot be covered by an empty queue at any finite speed.
        return dict(initial=initial,actual=deficit(0),min_whole_gain_pct=None,last_failure=None)
    low,high=-1,0
    while deficit(high)["frames_ceil"]:
        low,high=high,max(1,high*2)
    while low+1<high:
        mid=(low+high)//2
        if deficit(mid)["frames_ceil"]: low=mid
        else: high=mid
    return dict(initial=initial,actual=deficit(0),min_whole_gain_pct=high,
                last_failure=deficit(low) if low>=0 else None)


def intervals(samples,rows,cpu,hz):
    result={}
    for a,b in zip(samples,samples[1:]):
        f=a.index
        gap=b.first_write-a.last_write
        begin=b.first_write-a.before
        end=b.first_write-rows[f][1]
        span=b.last_write-b.first_write
        cost=b.ns-a.ns
        queued=a.written-a.read
        main=cpu[f+1][1]-cpu[f][1]
        render=cpu[f+1][6]-cpu[f][6]
        if (a.phase!=1 or b.phase!=1 or b.index!=f+1 or f in result or
                not 0<=begin<=end<=gap<=b.longest_gap or not 0<=cost<=span or
                b.longest_gap>gap and b.longest_gap>span-cost or
                min(main,render)<=0 or queued<0 or b.xruns<a.xruns or b.read<a.read or
                b.written-a.written!=RATE//hz):
            raise ValueError(f"{f}: inconsistent timing, queue or guest delivery")
        # getFramesRead is called after the producer stamp and before the
        # timestamp query. Keep ambiguous comparisons in their own bin.
        cover="over" if begin*RATE>queued*NS else "within" if end*RATE<=queued*NS else "uncertain"
        result[f]=dict(gap=gap,span=span,write=cost,inner=b.longest_gap>gap,queued=queued,
                       gap_over=gap*RATE>queued*NS,cover=cover,read=b.read-a.read,xruns=b.xruns-a.xruns,
                       main=main,render=render,wall=rows[f+1][1]-rows[f][1])
    return result


def summarize(data,first,last,hz,step):
    items=[data[f] for f in range(first,last)]
    def totals(group):
        return dict(fields=len(group),xruns=sum(r["xruns"] for r in group),
                    affected=sum(r["xruns"]>0 for r in group),
                    over_cpu=sum(r["main"]*hz>NS for r in group),
                    **{k+"_ns":sum(r[k] for r in group) for k in ("main","render","wall","write")})
    def group(key):
        bins={}
        for r in items: bins.setdefault(key(r),[]).append(r)
        return {name:totals(subset) for name,subset in sorted(bins.items())}
    out=dict(first=first,end=last,all=totals(items),median_frames=median(r["queued"] for r in items),
             gap_over=totals([r for r in items if r["gap_over"]]),
             larger_internal=totals([r for r in items if r["inner"]]),
             from_query=group(lambda r:r["cover"]),
             cpu=group(lambda r:"over" if r["main"]*hz>NS else "within"))
    if step:
        out["depth"]=group(lambda r:"below" if r["queued"]<step else "one" if r["queued"]==step else "above")
    for key in ("gap","span"):
        values=[r[key] for r in items]
        out[key]=dict(median_ms=median(values)/1e6,p95_ms=quantile(values,.95)/1e6,
                      peak_ms=max(values)/1e6,after=first+values.index(max(values)))
    return out


def analyze(path,state,result,trial):
    drive=profile(path,state["game"],result,trial)
    meta,rows,_,_=records(path)
    hz=drive["hz"]
    if meta["apk"]!=state["apk"] or trial["phase"]!="profile": raise ValueError("wrong profile arm")
    samples=[Sample(*map(int,l.split()[1:])) for l in (path/"toca-sound.txt").read_text().splitlines()[1:]]
    race=[s for s in samples if s.phase==1]
    cpu={f:v for f,*v in (map(int,l.split()) for l in (path/"toca-cpu.txt").read_text().splitlines())}
    data=intervals(race,rows,cpu,hz)
    # This is an empirical divisor of read deltas, not the advertised AAudio burst.
    step=gcd(*(r["read"] for r in data.values() if not r["xruns"]))
    windows=list(WINDOWS[state["game"]])
    if state["game"]=="toca2": windows.append((9400,9600))
    blocks=[summarize(data,a,b,hz,step) for a,b in windows]
    totals=blocks[0]["all"]
    if (list(data)!=list(range(drive["first"],drive["last"])) or totals["xruns"]!=drive["xruns"] or
            totals["write_ns"]!=drive["write_ns"] or
            any(totals[k+"_ns"]!=drive["clocks"][k]["ns"] for k in ("main","render","wall"))):
        raise ValueError("incomplete CPU or queue attribution")
    spans=[(s.first_write,s.last_write,RATE//hz) for s in race[1:]]
    first=race[0]
    cap=drive["buffer_frames"]
    return dict(name=path.name,sources=drive["sources"],hz=hz,buffer_frames=cap,
                burst=result["audio"]["config"]["burst"],no_xrun_read_gcd=step,
                observed=minimum(spans,first,first.written-first.read,cap),
                full=minimum(spans,first,cap,cap),windows=blocks)


def run(folder):
    state,hashes,pairs=evidence(folder)
    profiles=[analyze(folder.parent/r["name"],state,r,t) for r,t in pairs if r["phase"]=="profile"]
    if not profiles: raise ValueError("no detailed audio trial")
    path=folder/"write-gaps-v1.json"
    save_audit(path,dict(diagnostic=True,game=state["game"],complete=state["complete"],
                         sources=hashes,profiles=profiles))
    print(path,file_hash(path))
    for p in profiles:
        w=p["windows"][0]
        print(p["name"],p["no_xrun_read_gcd"],w["gap"]["median_ms"],w["gap_over"]["xruns"],
              w["all"]["xruns"],p["observed"]["min_whole_gain_pct"],p["full"]["min_whole_gain_pct"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series",type=Path,nargs="+",required=True)
    for folder in parser.parse_args().series: run(folder.resolve())
