"""Replay verified CPU intervals against a finite 48 kHz queue at field boundaries."""
import argparse
from pathlib import Path

from audio_budget import NS,RATE,drought
from pilot_manifest import file_hash
from rig_report import records,save_audit
from sound_audit import Sample,endpoint
from sound_profile import depth
from sound_series import load
from toca_minute import HOST,threads
from toca_race_clock import MINUTE,minute_clock


def reserve(times,first,hz,initial,buffer,gain):
    """Uniform throughput gain relative to this clock, not the normalized mean.

    Credit each interval's entire game payload at the boundary. Ignore waits,
    device read granularity and intra-field starvation. Report the first worst
    interval after the last full queue, with no credit for earlier surplus.
    """
    if (hz not in (50,60) or len(times)<2 or any(b<=a for a,b in zip(times,times[1:])) or
            type(gain)!=int or gain<0 or not 0<=initial<=buffer or buffer<=0):
        raise ValueError("invalid clock, speed or queue")
    unit=NS*(100+gain)
    full=buffer*unit
    level=initial*unit
    peak=begin=end=left=0
    for i,(a,b) in enumerate(zip(times,times[1:]),1):
        level+=(RATE//hz)*unit-(b-a)*100*RATE
        if level>=full:
            level=full
            left=i
        if -level>peak:
            peak,begin,end=-level,left,i
    return dict(gain_pct=gain,first=first+begin,end=first+end,
                missing_frames_ceil=(peak+unit-1)//unit,missing_ms=peak*1000/(unit*RATE))


def model(times,first,hz,initial,buffer):
    def at(gain): return reserve(times,first,hz,initial,buffer,gain)
    actual=at(0)
    low,high=-1,0
    while at(high)["missing_frames_ceil"]:
        low,high=high,max(1,high*2)
    while low+1<high:
        mid=(low+high)//2
        if at(mid)["missing_frames_ceil"]: low=mid
        else: high=mid
    return dict(initial_frames=initial,actual=actual,min_whole_gain_pct=high,
                last_failure=at(low) if low>=0 else None)


def profile(path,game,result,trial):
    first,hz,*_=MINUTE[game]
    last=first+60*hz
    manifest,rows,_,_=records(path)
    sources={"run.json":result["manifest"],"minute-v1.json":trial["receipt"],
             "toca-cpu.txt":manifest["sound"]["cpu_sha256"],"toca-sound.txt":manifest["sound"]["sha256"],
             **result["minute"]["sources"]}
    if (manifest["game"]!=game or result["name"]!=path.name or trial["name"]!=path.name or
            result["phase"]!="profile" or trial["phase"]!="profile" or result["cell"]!=3 or
            result["minute"]["host"]!=HOST[game][2] or result!=load(path/"minute-v1.json") or
            any(file_hash(path/k)!=h for k,h in sources.items())):
        raise ValueError("different minute or source journals")
    timer=minute_clock(game,(path/"toca-race-clock.txt").read_text(),rows)
    sound=(path/"toca-sound.txt").read_text()
    cpu=(path/"toca-cpu.txt").read_text()
    data=endpoint(sound,rows,first,last,hz,True)
    levels=depth([s for s in (Sample(*map(int,l.split()[1:])) for l in sound.splitlines()[1:]) if s.phase==1],
                 detailed=True)
    race=data["race"]
    if (result["audio"]!=data or result["minute"]["timer"]!=timer or trial["timer"]!=timer or
            timer["wall_ns"]!=race["wall_ns"] or race["accepted"]!=60*RATE or race["active"]!=90000 or
            race["errors"] or race["shorts"] or levels!=trial["queue"] or
            result["minute"]["threads"]!=threads(cpu,rows,first,last,sound,hz)):
        raise ValueError("different profile timing or audio")
    buffer=data["config"]["buffer"]
    schedule={f:v for f,*v in (map(int,l.split()) for l in cpu.splitlines())}
    clocks={}
    fields=range(first,last+1)
    for name,times in (("wall",[rows[f][1] for f in fields]),("main",[schedule[f][1] for f in fields]),
                       ("render",[schedule[f][6] for f in fields])):
        peak=drought(times,first,hz)
        full=model(times,first,hz,buffer,buffer)
        if (full["actual"]["missing_frames_ceil"]!=max(0,peak["frames_ceil"]-buffer) or
                name=="wall" and peak!=race["guest_drought"]):
            raise ValueError("inconsistent peak demand")
        clocks[name]=dict(ns=times[-1]-times[0],peak=peak,full=full,
                          observed_start=model(times,first,hz,levels["start_frames"],buffer))
    return dict(name=path.name,sources=sources,hz=hz,first=first,last=last,buffer_frames=buffer,
                xruns=race["xruns"],write_ns=race["ns"],max_gap_ms=race["longest_gap_ms"],clocks=clocks)


def run(folder):
    state=load(folder/"series.json")
    audit=load(folder/"audit-v1.json")
    pressure=load(folder/"pressure-v1.json")
    sources={k:file_hash(folder/(k+"-v1.json")) for k in ("pressure","audit","demand")}
    if (not state["complete"] or "grid" in state or audit["series"]!=file_hash(folder/"series.json") or
            state["runs"]!=[r["name"] for r in audit["results"]] or len(set(state["runs"]))!=len(state["runs"]) or
            pressure["apk"]!=state["apk"] or pressure["audit"]!=sources["audit"] or
            load(folder/"demand-v1.json")["pressure"]!=sources["pressure"]):
        raise ValueError("use a complete audited short series with pressure and demand")
    trials=pressure["trials"]
    results=[r for r in audit["results"] if r["phase"] not in ("oracle","verify")]
    profiles=[]
    for r,t in zip(results,trials,strict=True):
        if r["name"]!=t["name"] or r["phase"]!=t["phase"]: raise ValueError("different trial order")
        if r["phase"]=="profile": profiles.append(profile(folder.parent/r["name"],state["game"],r,t))
    if not profiles: raise ValueError("no detailed audio trial")
    target=folder/"supply-v1.json"
    save_audit(target,dict(diagnostic=True,game=state["game"],sources=sources,profiles=profiles))
    print(target,file_hash(target))
    for p in profiles:
        print(p["name"],p["buffer_frames"],p["write_ns"],p["max_gap_ms"],p["xruns"])
        for name,c in p["clocks"].items():
            print(name,c["peak"],c["full"]["min_whole_gain_pct"],c["observed_start"]["min_whole_gain_pct"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series",type=Path,nargs="+",required=True)
    for path in parser.parse_args().series: run(path.resolve())
