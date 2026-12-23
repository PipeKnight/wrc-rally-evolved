"""Compare one candidate profile with same-clock stock intervals from the fixed drive."""
import argparse
from collections import Counter
from pathlib import Path
from statistics import median

from pilot_manifest import file_hash
from rig_report import save_audit
from sound_series import load
from toca_cores import POLICY,METRICS
from toca_hotspots import WINDOWS
from toca_policy import LOW,HIGH


def collect(profiles,hz):
    """Use one control median for each full eight-field candidate interval."""
    names=[p["name"] for p in profiles]
    if len(set(names))!=len(names) or len(names)<2: raise ValueError("duplicate or missing control")
    result=[]
    last=None
    for *controls,r in zip(*(p["slices"] for p in profiles),strict=True):
        a,b=r["first"],r["end"]
        if (not a<b<=a+8 or last is not None and a!=last or
                any((c["first"],c["end"])!=(a,b) for c in controls)):
            raise ValueError("non-contiguous intervals")
        last=b
        for sample in (*controls,r):
            tags=sample["observed"]
            if (len(tags)!=4 or b-a==8 and a%8 or
                    sample["khz"]!=(tags[0] if b-a==8 and tags[0]>0 and len(set(tags))==1 else None)):
                raise ValueError("different clock classification")
        if r["khz"] not in (LOW,HIGH): continue
        same={k:v for k,v in zip(names[:-1],controls,strict=True) if v["khz"]==r["khz"]}
        result.append(dict(first=a,end=b,khz=r["khz"],controls=list(same),
                           control={k:median(s[k] for s in same.values()) for k in METRICS} if same else None,
                           candidate={k:r[k] for k in METRICS},over=r["main_ns"]*hz>8*10**9))
    return result


def window(rows,a,b):
    output={}
    for khz in (LOW,HIGH):
        selected=[r for r in rows if r["khz"]==khz and a<=r["first"]<r["end"]<=b]
        matched=[r for r in selected if r["control"]]
        info=dict(observed=len(selected),matched=len(matched),over=sum(r["over"] for r in matched),
                  controls=dict(Counter(k for r in matched for k in r["controls"])))
        if matched:
            for k in METRICS:
                before,after=([r[arm][k] for r in matched] for arm in ("control","candidate"))
                info[k]=dict(control=sum(before),candidate=sum(after),lower=sum(x>y for x,y in zip(before,after)))
        output[str(khz)]=info
    return dict(first=a,end=b,clocks=output)


def run(folder):
    path=folder/"matched-profiles-v1.json"
    pair=load(path)
    game=pair["game"]
    source=folder.parent/"stock-policy3-20261223-v1.json"
    if file_hash(source)!=POLICY[game] or any(file_hash(folder/n)!=h for n,h in pair["sources"].items()):
        raise ValueError("changed stock or paired evidence")
    stock=load(source)
    identity=stock["identity"]
    hz=identity["hz"]
    state=load(folder/"series.json")
    a,b=pair["profiles"]
    if state["game"]!=game or pair["variant"] not in state or state["complete"] is not pair["complete"]:
        raise ValueError("different paired drive")
    for enabled,p in enumerate((a,b)):
        receipt=folder.parent/p["name"]/"minute-v1.json"
        r=load(receipt)
        if (file_hash(receipt)!=p["source"] or r["phase"]!="profile" or r[pair["variant"]] is not bool(enabled)
                or r["name"]!=p["name"] or p["name"] not in state["runs"] or
                identity!=dict(device=r["device"],hz=hz,**{k:r["minute"][k] for k in ("wire","route","host","passes")})):
            raise ValueError("wrong profile, input, workload or device")
    controls=list(stock["profiles"])
    if a["name"] not in {p["name"] for p in controls}: controls.append(a)
    rows=collect([*controls,b],hz)
    windows=[window(rows,w["first"],w["end"]) for w in pair["windows"]]
    if (windows[0]["first"],windows[0]["end"])!=WINDOWS[game][0]: raise ValueError("wrong measured window")
    target=folder/"stock-cohorts-v1.json"
    save_audit(target,dict(diagnostic=True,game=game,variant=pair["variant"],policy=POLICY[game],
                           pair=file_hash(path),candidate=b["name"],windows=windows,intervals=rows))
    print(target,file_hash(target))
    for w in windows:
        for khz,data in w["clocks"].items():
            if not data["matched"]: continue
            print(w["first"],w["end"],khz,data["matched"],data["main_ns"]["lower"],data["over"],
                  [round(data["main_ns"][k]/8e6/data["matched"],4) for k in ("control","candidate")],data["xruns"])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--series",type=Path,required=True)
    run(p.parse_args().series.resolve())
