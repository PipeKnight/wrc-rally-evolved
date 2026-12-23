"""Reconstruct finished queue trials on the host without acquiring the phone lease."""
import argparse
from contextlib import redirect_stderr,redirect_stdout
from datetime import datetime
import json
from pathlib import Path
import re
import traceback

from pilot_manifest import file_hash
from rig_report import save_audit
from toca_resources import before_conditioning


class QueueStopped(RuntimeError):
    """A parent error ends the journal but cannot invalidate already closed leases."""
    def __init__(self,row,completed):
        super().__init__(f"queue stopped at {row['task']}: {row['error']}")
        self.completed=completed


def finished(raw):
    """Consume only complete lines. A new task may start while an audit runs."""
    completed=[]
    seen=set()
    current=None
    last=None
    failure=None
    for line in raw.splitlines(keepends=True):
        if failure is not None: raise ValueError("data after terminal error")
        if not line.endswith(b"\n"): break
        row=json.loads(line)
        stamp=datetime.fromisoformat(row["time"])
        if stamp.tzinfo is None or last is not None and stamp<last:
            raise ValueError("out-of-order queue records")
        last=stamp
        task=row["task"]
        if not re.fullmatch(r"toca[23]:[a-z0-9]+",task): raise ValueError("invalid task")
        if row["event"]=="start":
            if current or task in seen: raise ValueError("duplicate or overlapping lease")
            if row["retry"] is not None and not re.fullmatch("[0-9a-f]{64}",row["retry"]):
                raise ValueError("invalid retry binding")
            current=row
            seen.add(task)
        elif row["event"]=="exit":
            if not current or task!=current["task"] or type(row["code"])!=int:
                raise ValueError("unmatched exit")
            completed.append((current,row))
            current=None
        elif row["event"]=="error":
            if current and current["task"]!=task: raise ValueError("wrong failure record")
            failure=QueueStopped(row,completed)
        else:
            raise ValueError("unexpected queue record")
    if failure is not None: raise failure
    return completed


def locate(start,end):
    from run_pilot import HERE,REPOS
    from toca_queue import builds,ENTRIES,prefix as folder_prefix
    game,variant=start["task"].split(":")
    digest=builds()[variant][game]
    root=HERE.parents[1]/REPOS[game]/"local/android"
    archive=root/"private-controls"/digest[:12]
    prefix=folder_prefix(game,variant)
    entry=ENTRIES.get((game,variant))
    first=datetime.fromisoformat(start["time"]).astimezone().strftime("%Y%m%d-%H%M%S")
    last=datetime.fromisoformat(end["time"]).astimezone().strftime("%Y%m%d-%H%M%S")
    matches=[]
    for log in archive.glob(variant+"-*.log"):
        lines=log.read_text(errors="replace").splitlines()
        if not lines: continue
        if entry:
            # The qualifying comparison prints its own decision before the
            # entry runner prints the new directory on a line by itself.
            indices=[i for i,line in enumerate(lines) if line.startswith(str(root/("toca-"+prefix+"-")))
                     and re.fullmatch("toca-"+prefix+r"-\d{8}-\d{6}",Path(line).name)]
            if len(indices)!=1: raise ValueError("missing or ambiguous qualified entry")
            lines=lines[indices[0]:]
        folder=Path(lines[0])
        if (folder.parent==root and re.fullmatch("toca-"+prefix+r"-\d{8}-\d{6}",folder.name)
                and first<=folder.name[-15:]<=last):
            matches.append((folder,log,lines))
    (folder,log,lines),=matches
    state=json.loads((folder/"series.json").read_bytes())
    if entry:
        producer,name,decision=entry
        if (state.get("entry")!=producer or
                state.get("qualification")!=dict(producer=producer,name=name,decision=decision)):
            raise ValueError("different serial entry qualification")
    stock=file_hash(root/f"{game}-vk-arm64.apk")
    restored=f"{game} installed APK and original icon verified {stock}"
    restores=[i for i,line in enumerate(lines) if line==restored]
    markers=[(i,line.split()[0]) for i,line in enumerate(lines)
             if re.match(r"^run-\d{8}-\d{6} (oracle|verify|profile|aa|paired|clean) ",line)]
    if (state["game"]!=game or state["apk"]!=digest or file_hash(archive/f"{game}-ordered.apk")!=digest or
            len(restores)!=3 or not markers or [name for _,name in markers]!=state["runs"] or
            not restores[-2]<markers[0][0]<=markers[-1][0]<restores[-1]):
        raise ValueError("check series identity and final stock restoration")
    noise=lines[-1]=="ValueError: unstable serial VIF1 control"
    if (end["code"]!=0)!=noise or state["complete"] is not (not noise):
        raise ValueError("incomplete trial: inspect "+str(log))
    if start["retry"]:
        prior=[p for p in root.glob("toca-"+prefix+"-*/rejected-*-v1.json") if file_hash(p)==start["retry"]]
        if len(prior)!=1 or prior[0].parent.name>=folder.name: raise ValueError("missing reviewed refusal")
    return folder,variant,noise,dict(stock=stock,runner=file_hash(log),series=file_hash(folder/"series.json"))


def matched(folder,variant):
    from sound_audit import SERIAL
    if variant not in SERIAL: return []
    import toca_matched,toca_cohorts
    from toca_policy import OutsidePolicy
    try:
        toca_matched.run(folder)
    except OutsidePolicy as exc:
        print("Clock comparison unavailable:",exc)
        return []
    toca_cohorts.run(folder)
    return ["matched-profiles","stock-cohorts"]


def review(stage,start,end):
    from toca_queue import ENTRIES
    before_conditioning()
    folder,variant,noise,source=locate(start,end)
    if variant=="grid":
        from toca_minute import audit
        if noise: raise ValueError("grid has no A/A controls")
        result=audit(folder,stage)
        names=["audit"]
    else:
        import toca_backlog,toca_gaps,toca_hotspots,toca_latency,toca_plt,toca_supply
        if noise:
            toca_hotspots.rejected(folder,stage)
            names=["rejected-noise","noise-diagnostic","noise-hotspots"]
            result=dict(rejected="noise",noise_pct=json.loads((folder/"rejected-noise-v1.json").read_bytes())["noise_pct"])
        else:
            toca_hotspots.run(folder,stage)
            names=["audit","pressure","demand","hotspots","supply"]
            if variant in ("samples","origins"):
                toca_plt.run(folder)
                names.extend(["samples","plt"])
                if variant=="origins":
                    import toca_external
                    toca_external.run(folder)
                    names.extend(["origins","external"])
                result=json.loads((folder/"audit-v1.json").read_bytes())["diagnostic"]
            elif (start["task"].split(":")[0],variant) in ENTRIES:
                result=json.loads((folder/"audit-v1.json").read_bytes())["entry"]
            else:
                name={"place":"placement","split":"worker"}.get(variant,variant)+"-decision"
                names.append(name)
                result=json.loads((folder/(name+"-v1.json")).read_bytes())
            toca_supply.run(folder)
        before_conditioning()
        toca_latency.run(folder)
        toca_backlog.run(folder)
        toca_gaps.run(folder)
        names.extend(["latency","backlog","write-gaps"])
        names.extend(matched(folder,variant))
    return dict(start=start,exit=end,folder=folder.name,inputs=source,
                receipts={name:file_hash(folder/(name+"-v1.json")) for name in names},result=result)


def run(stage,journal):
    destination=journal.with_suffix(".reviews")
    destination.mkdir(exist_ok=True)
    failure=None
    try: closed=finished(journal.read_bytes())
    except QueueStopped as exc:
        failure=exc
        closed=exc.completed
    for start,end in closed:
        stem=start["task"].replace(":","-")
        log=destination/(stem+".log")
        path=destination/(stem+"-v1.json")
        if path.exists():
            saved=json.loads(path.read_bytes())
            if (saved["start"],saved["exit"],saved["log"])!=(start,end,file_hash(log)):
                raise ValueError("different review journal or transcript")
            continue
        if log.exists(): continue  # Preserve failed diagnostics for individual investigation.
        with log.open("x",buffering=1) as stream:
            with redirect_stdout(stream),redirect_stderr(stream):
                try: result=review(stage,start,end)
                except Exception:
                    traceback.print_exc()
                    result=None
        if result is None:
            print("Inspection required:",log,flush=True)
            continue
        save_audit(path,dict(result,log=file_hash(log)))
        print(path,file_hash(path),result["folder"],flush=True)
    if failure is not None: raise failure


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("--journal",type=Path,required=True)
    args=p.parse_args()
    run(args.stage,args.journal.resolve())
