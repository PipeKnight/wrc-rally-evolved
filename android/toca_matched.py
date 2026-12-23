"""Reconcile both serial CPU profiles at identical eight-field boundaries."""
import argparse
from collections import Counter
from pathlib import Path
from statistics import median

from pilot_manifest import file_hash
from rig_report import save_audit
from sound_audit import Sample,SERIAL
from sound_series import load
from toca_cores import samples
from toca_hotspots import WINDOWS
from toca_latency import evidence,observe
from toca_policy import HIGH,slices
from toca_supply import profile


def aligned(first,end,control,candidate):
    """Keep clock and core filters nested. Counts overlap across rows, never within one."""
    groups={k:[] for k in ("full","clock","high","producer_group","producer_core","both_groups")}
    for a,b in zip(control,candidate,strict=True):
        i,j=a["first"],a["end"]
        if (b["first"],b["end"])!=(i,j): raise ValueError("different field boundaries")
        if not first<=i<j<=end or j-i!=8: continue
        pair=(a,b)
        groups["full"].append(pair)
        if not a["khz"] or a["khz"]!=b["khz"]: continue
        groups["clock"].append(pair)
        if a["khz"]!=HIGH: continue
        groups["high"].append(pair)
        if a["main_group"] is None or a["main_group"]!=b["main_group"]: continue
        groups["producer_group"].append(pair)
        if a["core"] is not None and a["core"]==b["core"]: groups["producer_core"].append(pair)
        if a["render_group"] is not None and a["render_group"]==b["render_group"]:
            groups["both_groups"].append(pair)
    stats={}
    for label,pairs in groups.items():
        if not pairs: continue
        result=dict(fields=8*len(pairs),starts=[a["first"] for a,_ in pairs])
        for key in ("main_ns","render_ns","wall_ns","pending","xruns"):
            x,y=([pair[i][key] for pair in pairs] for i in range(2))
            entry=dict(control=sum(x),candidate=sum(y),lower=sum(a>b for a,b in zip(x,y)))
            if key.endswith("_ns"):
                entry.update(gain_pct=100*(sum(x)/sum(y)-1),median_saved_ns=median(
                    (a-b)/8 for a,b in zip(x,y)))
            result[key]=entry
        stats[label]=result
    return dict(first=first,end=end,groups=stats)


def group(cpu,a,b,index):
    tags={cpu[i][index] for i in range(a,b+1)}
    if tags<={3,4}: return "3-4"
    if tags<={5,6}: return "5-6"
    return None


def collect(folder,state,result,trial,source):
    game=state["game"]
    first,end=WINDOWS[game][0]
    path=folder.parent/result["name"]
    files,rows,_,_,latency=observe(path,state,result,trial)
    drive=profile(path,game,result,trial)
    cpu={i:v for i,*v in (map(int,l.split()) for l in (path/"toca-cpu.txt").read_text().splitlines())}
    journal=(path/"toca-sound.txt").read_text().splitlines()[1:]
    audio={s.index:s.xruns for s in (Sample(*map(int,l.split()[1:])) for l in journal) if s.phase==1}
    intervals=slices(first,end,cpu,rows,audio,latency)
    for r in intervals:
        a,b=r["first"],r["end"]
        r.update(core=samples(cpu,r),main_group=group(cpu,a,b,2),render_group=group(cpu,a,b,7))
    summary=source["windows"][0]
    if (files!=source["sources"] or path.name!=source["name"] or (summary["first"],summary["end"])!=(first,end)
            or sum(r["pending"] for r in intervals)!=summary["pending"]["fields"]
            or sum(r["xruns"] for r in intervals)!=drive["xruns"]
            or any(sum(r[k+"_ns"] for r in intervals)!=v["ns"] for k,v in drive["clocks"].items())):
        raise ValueError("different measured profile")
    return dict(name=path.name,source=trial["receipt"],slices=intervals,
                clocks=dict(Counter(str(r["khz"]) for r in intervals)))


def run(folder):
    state,hashes,pairs=evidence(folder)
    game=state["game"]
    variant,=set(SERIAL).intersection(state)
    path=folder/"backlog-v1.json"
    backlog=load(path)
    hashes["latency-v1.json"]=file_hash(folder/"latency-v1.json")
    if (state["apk"]!=SERIAL[variant][game] or backlog["game"]!=game or backlog["sources"]!=hashes or
            backlog["complete"] is not state["complete"]):
        raise ValueError("different serial comparison")
    hashes[path.name]=file_hash(path)
    data=[]
    identity=None
    profiles=[pair for pair in pairs if pair[0]["phase"]=="profile"]
    for flag,(r,t),source in zip((False,True),profiles,backlog["profiles"],strict=True):
        proof=[r["device"],*(r["minute"][k] for k in ("wire","host","route","passes"))]
        if r[variant] is not flag or r["worker"] is not False or identity and proof!=identity:
            raise ValueError("wrong order, device or workload")
        identity=proof
        data.append(collect(folder,state,r,t,source))
    windows=[aligned(a,b,*(p["slices"] for p in data)) for a,b in
             (*WINDOWS[game],(9400,9600) if game=="toca2" else (6100,7800))]
    target=folder/"matched-profiles-v1.json"
    save_audit(target,dict(diagnostic=True,game=game,variant=variant,complete=state["complete"],
                           sources=hashes,high_khz=HIGH,profiles=data,windows=windows))
    print(target,file_hash(target))
    for w in windows:
        print(w["first"],w["end"],{k:(v["fields"]//8,round(v["main_ns"]["gain_pct"],3),
              v["main_ns"]["lower"],v["xruns"]["control"],v["xruns"]["candidate"])
              for k,v in w["groups"].items()})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--series",type=Path,nargs="+",required=True)
    for folder in p.parse_args().series: run(folder.resolve())
