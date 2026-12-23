"""Join exact 100-field CPU samples, work and audio without treating profiles as timed pairs."""
import argparse
from collections import Counter
from pathlib import Path
import re
from statistics import mean

from pilot_manifest import file_hash
from rig_report import paired_noise,save_audit
from sound_series import load
import toca_demand
from toca_minute import PASSES


WINDOWS={
    "toca2":[(8700,11700),(8700,8900),(9000,9300),(10800,11300),(10900,11100)],
    "toca3":[(5400,9000),(5500,5900),(6100,6300),(7500,7800),(8000,8300),(8200,8700)],
}
THREADS=("main","render")


def family(symbol):
    """Classify the enclosing function only, never by a template argument or caller."""
    if symbol in ("external","unmapped"): return symbol
    if " | " in symbol: return "aliases"
    name=symbol.removeprefix("void ").removeprefix("bool ").replace("(anonymous namespace)::","")
    match=re.match(r"mobile_gen::vu1_([A-F0-9]{16})(?:_c)?\(",name)
    if match: return "vu1/"+match[1]
    for prefix,label in (
        ("mobile_gen::vu0_","vu0"),("gen::unit_","generated_ee"),
        ("ps2::vif::unpack","vif_unpack"),("ps2::vif::","vif_other"),
        ("ps2::vu::xgkick","xgkick"),("ps2::vu::kick(","xgkick"),("ps2::vu::","vu_runtime"),
        ("ps2::gif::scan(","gif_scan"),("ps2::gif::","gif_other"),
        ("ps2::gs::queue::","gs_queue"),("ps2::gs::gpu::","gs_gpu_cpu"),
        ("ps2::gs::","gs_other"),("ordered_","ordered"),("wgpu","wgpu_cpu"),
        ("ps2::iop::spu2::","spu2"),("ps2::iop::","iop_other"),
        ("ps2::ee::","ee_runtime"),("ps2::fp::ee::","ee_runtime"),("ps2::dmac::","dma"),
        ("toca_samples::","sampler"),("toca_sound::","audio_probe")):
        if name.startswith(prefix): return label
    return "other"


def keyed(blocks,first,last):
    """Pressure omits the first lead-in interval. Require one row per measured marker."""
    by_field={b["first"]:b for b in blocks}
    if len(by_field)!=len(blocks) or sorted(f for f in by_field if f>=first)!=list(range(first,last,100)):
        raise ValueError("duplicate or missing field window")
    return by_field


def samples_by_thread(data,profile,first,last):
    samples={}
    if set(data["totals"])!=set(THREADS) or len(data["blocks"])!=2*((last-first)//100):
        raise ValueError("unexpected sampling coverage")
    for thread in THREADS:
        selected=[b for b in data["blocks"] if b["thread"]==thread]
        rows=keyed(selected,first,last)
        total=Counter()
        for f,b in rows.items():
            hits=b["functions"]
            if (not first<=f<last or b["cpu_ms"]!=100*profile[f]["threads"][thread]["cpu_ms"] or
                    any(type(n)!=int or n<=0 for n in hits.values()) or sum(hits.values())!=b["count"]):
                raise ValueError("different field clock or PC counts")
            total.update(hits)
        if dict(total)!=data["totals"][thread]: raise ValueError("unaccounted function samples")
        samples[thread]=rows
    return samples


def cpu(rows,thread,samples):
    readings=[b["threads"][thread] for b in rows]
    result=dict(cpu_ms=mean(r["cpu_ms"] for r in readings))
    for k in ("cores","policy3","policy7"):
        counts=Counter()
        for r in readings: counts.update(r[k])
        result[k]=dict(sorted(counts.items()))
    if samples:
        hits=Counter()
        over=0
        for row in rows:
            data=samples[thread][row["first"]]
            for name,count in data["functions"].items(): hits[family(name)]+=count
            over+=data["overruns"]
        result.update(count=sum(hits.values()),overruns=over,hits=dict(hits.most_common()))
    return result


def window(start,end,blocks,work,demand,trials,samples):
    fields=range(start,end,100)
    count=Counter()
    programs=Counter()
    for f in fields:
        programs.update(work[f]["programs"])
        count.update({k:v for k,v in demand[f].items() if k!="first"})
    output=[]
    for trial,by_field in zip(trials,blocks,strict=True):
        rows=[by_field[f] for f in fields]
        data=dict(name=trial["name"],phase=trial["phase"],wall_ms=mean(r["wall_ms"] for r in rows),
                  xruns=sum(r["xruns"] for r in rows),pending=sum(r["previous_pending"] for r in rows))
        if trial["phase"]=="profile":
            for thread in THREADS: data[thread]=cpu(rows,thread,samples)
        else:
            for thread in THREADS:
                data[thread]=dict(cpu_ms=mean(r["timing"][thread+"_cpu_ms"] for r in rows))
        output.append(data)
    return dict(first=start,end=end,work=dict(count),programs=dict(programs.most_common()),runs=output)


def summarize(demand,pressure,sample=None):
    game=demand["game"]
    first,last=WINDOWS[game][0]
    work=keyed(pressure["workload"]["blocks"],first,last)
    raster=keyed(demand["blocks"],first,last)
    trials=pressure["trials"]
    groups=[keyed(t["blocks"],first,last) for t in trials]
    if not groups or len({t["name"] for t in trials})!=len(trials): raise ValueError("missing or repeated minute")
    for f,passes in zip(range(first,last,100),PASSES[game],strict=True):
        if (sum(work[f]["programs"].values())!=work[f]["dispatches"] or
                any(work[f][k]!=raster[f][k] for k in ("dispatches","unpacks","path1","queue_bytes")) or
                passes!=raster[f]["passes"] or any(
                    b[f]["end"]!=f+100 or b[f]["timing"]["compute_passes"]!=passes or
                    b[f]["mobile"]!=raster[f]["mobile"] for b in groups)):
            raise ValueError(f"{f}: different render or geometry workload")
    samples=None
    if sample is not None:
        if len(trials)!=1 or trials[0]["phase"]!="profile": raise ValueError("mixed sampling and timing runs")
        samples=samples_by_thread(sample,groups[0],first,last)
    def joined(a,b): return window(a,b,groups,work,raster,trials,samples)
    windows=[joined(a,b) for a,b in WINDOWS[game]]
    race=windows[0]
    physical={k:n for k,n in race["work"].items() if k not in ("dispatches","unpacks")}
    if (physical!=demand["race"] or
            any(t["queue"]["xruns"]!=r["xruns"] for t,r in zip(trials,race["runs"],strict=True))):
        raise ValueError("unaccounted race work or audio")
    return dict(game=game,windows=windows,blocks=[joined(f,f+100) for f in range(first,last,100)])


def producers(audit,pressure):
    """Keep the original arm order, including the reversed second clean pair."""
    comparison=audit.get("comparison")
    if comparison:
        from toca_split import PLAN,PLACE_PLAN
        control,candidate=comparison["xruns"]
        expected=PLAN if candidate=="worker" else PLACE_PLAN
        if [(r["phase"],r["cell"],r.get(candidate)) for r in audit["results"]]!=expected:
            raise ValueError("unexpected producer order")
        observed={control:[],candidate:[]}
    arms={}
    results=[r for r in audit["results"] if r["phase"] not in ("oracle","verify")]
    for r,t in zip(results,pressure["trials"],strict=True):
        if (r["name"] in arms or (r["name"],r["phase"])!=(t["name"],t["phase"]) or
                r["audio"]["race"]["xruns"]!=t["queue"]["xruns"] or r["minute"]["timer"]!=t["timer"]):
            raise ValueError("different producer trials, audio or clock")
        if comparison:
            label=candidate if r[candidate] else control
            if r["phase"]=="paired": observed[label].append(t["queue"]["xruns"])
        else:
            from sound_audit import SERIAL
            label=next((k for k in SERIAL if r.get(k) is True),"worker" if r["worker"] else "serial")
        arms[r["name"]]=dict(arm=label,phase=r["phase"],manifest=r["manifest"])
    if comparison and observed!=comparison["xruns"]: raise ValueError("different paired producer audio")
    return arms


def noise_arms(rejection,pressure,variant):
    """Keep the one candidate profile distinct from the six stock controls."""
    from toca_split import PLAN,PLACE_PLAN
    results=rejection["results"]
    expected=PLAN if variant=="worker" else PLACE_PLAN
    aa=[r["metrics"]["wall_ms"] for r in results[5:]]
    if (rejection["accepted"] is not False or rejection["reason"]!="noise" or "comparison" in rejection or
            pressure["diagnostic"] is not True or aa!=rejection["aa_ms"] or
            not paired_noise(aa,True)==rejection["noise_pct"]>=5 or
            [(r["phase"],r["cell"],r.get(variant)) for r in results]!=expected[:11] or
            any(type(r[variant])!=bool or variant!="worker" and r["worker"] for r in results) or
            [p["name"] for p in pressure["supply"]]!=[r["name"] for r in results if r["phase"]=="profile"]):
        raise ValueError("unmatched rejected pre-pair plan")
    arms=producers(rejection,pressure)
    control={"worker":"serial","prime":"auto"}.get(variant,"stock")
    for r in results:
        if r["name"] in arms: arms[r["name"]]["arm"]=variant if r[variant] else control
    return arms


def noise_spread(joined,aa):
    """Decompose elapsed A/A differences. CPU clocks overlap; never add them to wall time."""
    race=joined["windows"][0]
    n=race["end"]-race["first"]
    trials=race["runs"][2:]
    if len(trials)!=6 or any(r["phase"]!="aa" or abs(r["wall_ms"]-t)>1e-8
                             for r,t in zip(trials,aa,strict=True)):
        raise ValueError("A/A clocks disagree")
    pairs=[]
    for i in (0,2,4):
        a,b=trials[i:i+2]
        blocks=[]
        for w in joined["blocks"]:
            x,y=w["runs"][i+2:i+4]
            if (x["name"],y["name"])!=(a["name"],b["name"]): raise ValueError("changed A/A block order")
            blocks.append(dict(first=w["first"],elapsed_ms=100*(y["wall_ms"]-x["wall_ms"]),
                               main_ms=100*(y["main"]["cpu_ms"]-x["main"]["cpu_ms"]),
                               render_ms=100*(y["render"]["cpu_ms"]-x["render"]["cpu_ms"]),
                               xruns=y["xruns"]-x["xruns"],pending=[x["pending"],y["pending"]]))
        elapsed=(aa[i+1]-aa[i])*n
        if (abs(sum(b["elapsed_ms"] for b in blocks)-elapsed)>1e-5 or
                sum(b["xruns"] for b in blocks)!=b["xruns"]-a["xruns"]):
            raise ValueError("unaccounted control spread")
        pairs.append(dict(names=[a["name"],b["name"]],elapsed_ms=elapsed,
                          change_pct=100*(aa[i+1]-aa[i])/aa[i],blocks=blocks))
    return pairs


def rejected(folder,stage):
    from toca_pressure import run as pressure_run
    from toca_minute import Minute
    from sound_audit import SERIAL
    pressure_run(folder,stage,noise=True)
    state=load(folder/"series.json")
    game=state["game"]
    variant,=[k for k in SERIAL if k in state] or ["prime" if "placement" in state else "worker"]
    minute=Minute(game,stage)
    sources={k:file_hash(folder/(k+"-v1.json")) for k in ("rejected-noise","noise-diagnostic")}
    refusal=load(folder/"rejected-noise-v1.json")
    pressure=load(folder/"noise-diagnostic-v1.json")
    if (state["complete"] or pressure["rejection"]!=sources["rejected-noise"] or
            refusal["series"]!=file_hash(folder/"series.json") or refusal["game"]!=game or
            any(t["receipt"]!=file_hash(folder.parent/t["name"]/"minute-v1.json") for t in pressure["trials"])):
        raise ValueError("different pre-pair evidence")
    arms=noise_arms(refusal,pressure,variant)
    fields,demand=toca_demand.demand(stage,minute)
    if demand["frontend"]!=pressure["workload"]["census"]: raise ValueError("different producer census")
    for trial in pressure["trials"]:
        for w in trial.get("windows",[trial["worst"]]):
            if toca_demand.totals(fields,w["first"],w["end"])["mobile"]!=w["mobile"]:
                raise ValueError("different pre-pair raster window")
    report=summarize(demand,pressure)
    pairs=noise_spread(report,refusal["aa_ms"])
    target=folder/"noise-hotspots-v1.json"
    save_audit(target,dict(diagnostic=True,sources=sources,producers=arms,host=minute.source,raster=demand["raster"],
                           noise_pct=refusal["noise_pct"],controls=pairs,**report))
    print(target,file_hash(target))
    for pair in pairs:
        print(pair["names"],pair["change_pct"],pair["elapsed_ms"],
              max(pair["blocks"],key=lambda b:abs(b["elapsed_ms"])))


def run(folder,stage):
    # This reconstructs the minute, APK, symbol map, pressure and demand receipts.
    toca_demand.run(stage,None,folder)
    audit=load(folder/"audit-v1.json")
    sample=None
    sources={k:file_hash(folder/(k+"-v1.json")) for k in ("audit","pressure","demand")}
    if "diagnostic" in audit:
        path=folder/"samples-v1.json"
        sources["samples"]=file_hash(path)
        if sources["samples"]!=audit["diagnostic"]["samples"]: raise ValueError("changed PC receipt")
        sample=load(path)
        if sample["profile"]!=audit["results"][-1]["manifest"]:
            raise ValueError("different sampling profile")
        if "origins" in audit["diagnostic"]:
            path=folder/"origins-v1.json"
            sources["origins"]=file_hash(path)
            if sources["origins"]!=audit["diagnostic"]["origins"] or load(path)["samples"]!=sources["samples"]:
                raise ValueError("changed external hit journal")
    pressure=load(folder/"pressure-v1.json")
    demand=load(folder/"demand-v1.json")
    if (pressure["audit"]!=sources["audit"] or demand["pressure"]!=sources["pressure"] or
            any(t["receipt"]!=file_hash(folder.parent/t["name"]/"minute-v1.json") for t in pressure["trials"])):
        raise ValueError("different source for field-aligned measurements")
    report=summarize(demand,pressure,sample)
    target=folder/"hotspots-v1.json"
    save_audit(target,dict(sources=sources,producers=producers(audit,pressure),**report))
    print(target,file_hash(target))
    for window in report["windows"]:
        print(window["first"],window["end"],[(t["name"][-6:],round(t["wall_ms"],3),
              round(t["main"]["cpu_ms"],3),t["xruns"]) for t in window["runs"]])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--series",type=Path,required=True)
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("--noise",action="store_true",help="Reconstruct field-aligned A/A spread after a noise rejection")
    args=p.parse_args()
    (rejected if args.noise else run)(args.series.resolve(),args.stage)
